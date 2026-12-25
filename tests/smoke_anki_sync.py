"""Exercise real Anki sign-in, full and incremental sync using only loopback.

Run in an isolated Qt session, e.g. QT_QPA_PLATFORM=offscreen. No personal
profile, AnkiConnect, AnkiWeb account, or production server is used.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run_client():
    """Point the real Anki application at an isolated loopback server."""
    import anki_companion

    root = Path(os.environ['TEST_SYNC_ROOT']).resolve()
    if not (root / '.test-only').is_file() or not Path(sys.argv[1]).resolve().is_relative_to(root):
        raise RuntimeError('Missing temporary test profile')
    endpoint = f"http://127.0.0.1:{int(os.environ['TEST_SYNC_PORT'])}/"
    action = os.environ['TEST_SYNC_ACTION']
    original = anki_companion.Companion.ready

    def ready(self):
        assert self.window.app.platformName() == 'offscreen'
        mw = self.window
        if action == 'offline':
            # Reserve a local port without listening. No external host can
            # receive this test's sync request even if the service is down.
            self.refused = socket.socket()
            self.refused.bind(('127.0.0.1', 0))
            mw.pm.set_custom_sync_url(f'http://127.0.0.1:{self.refused.getsockname()[1]}/')
        else:
            mw.pm.set_custom_sync_url(endpoint)
        mw.pm.save()
        assert action == 'offline' or mw.pm.sync_endpoint() == endpoint
        original(self)

    anki_companion.Companion.ready = ready
    anki_companion.run()


@contextmanager
def sync_server(root):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    password = secrets.token_hex(16)
    base = {key: val for key, val in os.environ.items() if not key.startswith('SYNC_')}
    base.update(SYNC_HOST='127.0.0.1', SYNC_PORT=str(port), SYNC_BASE=str(root / 'server'),
                SYNC_USER1='fixture:' + password)
    (root / '.test-only').touch()
    with open(root / 'server.log', 'w') as log:
        server = subprocess.Popen([sys.executable, '-I', '-m', 'anki.syncserver'],
                                  env=base, stdout=log, stderr=log)
        try:
            for _ in range(100):
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=.2):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError('Test server exited')
                    time.sleep(.1)
            else:
                raise TimeoutError('Local test server failed to start')
            with patch.dict(os.environ, TEST_SYNC_ROOT=str(root), TEST_SYNC_PORT=str(port),
                            TEST_SYNC_PASSWORD=password):
                yield
        finally:
            server.terminate()
            server.wait(timeout=10)


@contextmanager
def client_driver(action):
    from anki_review import client_command

    def command(base):
        actual = client_command(base)
        actual[-2] = str(Path(__file__).resolve())
        return actual

    with (patch.dict(os.environ, TEST_SYNC_ACTION=action),
          patch('anki_review.client_command', side_effect=command)):
        yield


def answer_prompts(reviewer, action, waiting=None):
    """Exercise the exact in-pane sign-in and full-sync response path."""
    attempted = False

    def prompt(spec):
        nonlocal attempted
        if not spec:
            return
        answer = dict(id=spec['id'], choice=spec['cancel'])
        if spec['kind'] == 'login':
            if action != 'cancel' and not attempted:
                assert action in ('upload', 'download', 'decline', 'close', 'quit', 'invalid')
                password = 'incorrect' if action == 'invalid' else os.environ['TEST_SYNC_PASSWORD']
                answer.update(choice=1, email='fixture', password=password)
                attempted = True
        else:
            expected = 'Replace it with local collection' if action == 'upload' else 'Download from AnkiWeb'
            assert expected in spec['text'], spec
            if action == 'quit':
                waiting.set()
                return
            if action in ('upload', 'download'):
                assert len(spec['buttons']) == 2
                answer['choice'] = 1 - spec['cancel']
        reviewer.respond(answer)
    reviewer.prompt = prompt


@contextmanager
def device(root, action):
    from anki_review import Reviewer

    finished = Event()
    events = []

    def progress(event):
        events.append(event)
        if not event['media']:
            finished.set()

    with client_driver(action):
        reviewer = Reviewer(root, media_progress=progress)
        answer_prompts(reviewer, action)
        try:
            before = reviewer.request('home')
            yield reviewer, before
            if action in ('cancel', 'invalid', 'decline', 'close', 'logout', 'reopen', 'offline'):
                assert not events
            else:
                assert finished.wait(15) and not any(event.get('notice') for event in events), events
        finally:
            process = reviewer.process
            reviewer.close()
            if process:
                assert process.wait(timeout=15) == 0


def seed(path):
    from anki.collection import Collection

    path.mkdir(parents=True)
    col = Collection(str(path / 'collection.anki2'))
    try:
        col.set_config('fsrs', True)
        col.set_config('cardStateCustomizer', """
            if (ctx.deckName === 'Practice' && typeof ctx.seed === 'bigint') {
                await Promise.resolve();
                states.easy.normal.review.scheduledDays = 42;
                customData.easy.n = (customData.easy.n || 0) + 1;
            } // an asynchronous scheduler with a trailing comment""")
        deck = col.decks.id('Practice')
        for word, definition in [('浮く', 'float'), ('猫', 'cat'), ('本', 'book')]:
            note = col.new_note(col.models.by_name('Basic'))
            note['Front'] = word
            note['Back'] = definition
            col.add_note(note, deck)
        col.media.write_data('test.txt', b'collection media')
    finally:
        col.close()


def quit_during_confirmation(root):
    from anki_review import Reviewer

    waiting = Event()
    with client_driver('quit'), ThreadPoolExecutor(max_workers=1) as pool:
        client = Reviewer(root)
        answer_prompts(client, 'quit', waiting)
        try:
            assert not client.request('home')['decks']
            process = client.process
            sync = pool.submit(client.request, 'sync')
            assert waiting.wait(12)
        finally:
            client.close()
        assert process.wait(timeout=12) == 0
        assert isinstance(sync.exception(timeout=3), ValueError)
    with device(root, 'reopen') as (client, before):
        assert not before['decks']


def check_sync(root):
    from anki.collection import Collection
    from word_audio import add_word

    a, b = root / 'device-a', root / 'device-b'
    seed(a / 'anki' / 'Ukijiten')
    with device(a, 'upload') as (first, before):
        assert not first.connected and before['decks']['Practice'] == [3, 0, 0]
        assert before['preferences']['fourButtons'] is False
        assert first.request('preference', 'fourButtons', True)['preferences']['fourButtons']
        assert first.request('preference', 'rollover', 2)['preferences']['rollover'] == 2
        assert first.request('sync') == 'Synced' and first.connected
    for action, msg in [('cancel', 'Sign-in was not completed'), ('invalid', 'Sign-in was not completed'),
                        ('decline', 'Sync did not finish'), ('close', 'Sync did not finish')]:
        with device(root / action, action) as (unused, before):
            assert not before['decks']
            try:
                unused.request('sync')
            except ValueError as err:
                assert msg in str(err), err
            else:
                raise AssertionError('Cancellation reported as a successful sync')
            if action in ('cancel', 'invalid'):
                assert not unused.connected
            assert not unused.request('home')['decks']
    quit_during_confirmation(root / 'quit')
    with device(b, 'download') as (second, before):
        assert not before['decks'] and not second.connected
        assert second.request('sync') == 'Synced' and second.connected
        after = second.request('home')
        assert after['decks']['Practice'] == [3, 0, 0]
        assert after['preferences']['rollover'] == 2
        assert after['preferences']['fourButtons'] is False
    with device(b, 'offline') as (second, before):
        assert second.connected and not before['pending']
        assert second.request('preference', 'rollover', 5)['pending']
        assert second.media('test.txt') == b'collection media'
        card = second.start('Practice')
        assert len(card.ratings) == 4 and '<style>' in card.front
        second.request('reveal', card.serial)
        assert second.rate(card.serial, 3).id != card.id
        assert second.request('home')['pending']
        try:
            second.request('sync')
        except ValueError as err:
            assert 'Sync did not finish' in str(err), err
        else:
            raise AssertionError('A failed connection was reported as a successful sync')
        assert second.connected and second.request('home')['pending']
    with device(b, 'review') as (second, before):
        assert second.connected and before['pending']
        assert second.request('sync') == 'Synced'
        assert not second.request('home')['pending']
    with device(a, 'pull') as (first, before):
        assert first.connected and before['decks']['Practice'] == [3, 0, 0]
        assert first.request('sync') == 'Synced'
        after = first.request('home')
        assert after['decks']['Practice'] == [2, 0, 0]
        assert after['preferences']['rollover'] == 5
        assert after['preferences']['fourButtons'] is True
    with device(b, 'add') as (second, before):
        settings = dict(deck='Practice', model='Basic', fields={'Front': '{expression}', 'Back': '{glossary}{audio}'},
                        tags='ukijiten')
        entry = dict(term='空', reading='そら', glossary='sky', dictionary='Test')
        with patch('word_audio.anki_request', side_effect=AssertionError('Unexpected AnkiConnect request')):
            added = add_word({}, settings, entry, lambda: (b'attachment', '.ogg'), private=second)
        assert added['audio'] and second.request('home')['pending']
        assert second.request('sync') == 'Synced'
    with device(a, 'pull') as (first, before):
        assert first.request('sync') == 'Synced'
        result = first.request('search', '', 'nid:' + added['note'])
        card_data = result['card']
        assert '空' in card_data['front'] and 'sky' in card_data['back']
        media_name = card_data['audio']['a'][0]
    with device(a, 'unchanged') as (first, before):
        assert first.request('sync') == 'Synced'
        assert first.request('home')['decks'] == before['decks']
    with device(a, 'logout') as (first, before):
        assert first.connected
        first.request('logout')
        assert not first.connected
    with device(a, 'reopen') as (first, before):
        assert not first.connected and before['decks']['Practice'] == [3, 0, 0]
    for folder in (a, b):
        assert (folder / 'anki' / 'Ukijiten' / 'collection.media' / media_name).read_bytes() == b'attachment'
        col = Collection(str(folder / 'anki' / 'Ukijiten' / 'collection.anki2'))
        try:
            assert col.db.first('SELECT count(),max(ease) FROM revlog') == [1, 4]
            reviewed = col.get_card(int(card.id))
            assert reviewed.memory_state.stability > 0
            assert reviewed.ivl == 42 and reviewed.custom_data == '{"n":1}'
            assert col.sched.deck_due_tree().new_count == 3
        finally:
            col.close()
    print('Private Anki sync passed with two devices, cancellation, media, FSRS and one review.')


if __name__ == '__main__':
    if len(sys.argv) == 2:
        run_client()
    else:
        with TemporaryDirectory() as folder, sync_server(Path(folder)):
            check_sync(Path(folder))
