"""Local pipe to the dedicated official Anki instance. No AnkiConnect or HTTP."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from queue import Empty, Queue
import stat
import subprocess
import sys
from threading import Event, Lock, Thread

from anki_card_content import fill_markers


ROOT = Path(__file__).resolve().parent
CLOSED = 'The Anki session closed. Refresh the deck list to reconnect.'
UNAVAILABLE = 'Unable to start the private Anki app. Install the dependencies from requirements.txt.'


@dataclass(frozen=True)
class Timebox:
    minutes: int
    cards: int


@dataclass(frozen=True)
class Card:
    id: str
    deck: str
    front: str
    back: str
    ordinal: int
    serial: int = 0
    ratings: tuple = ()
    autoplay: bool = False
    replay_question: bool = True
    front_audio: tuple = ()
    back_audio: tuple = ()
    remaining: tuple = ()
    timing: dict = field(default_factory=dict)

    @classmethod
    def from_anki(cls, content):
        if not content:
            return None
        card = cls(content['id'], content['deck'], content['front'], content['back'],
                   content['ordinal'], content.get('serial', 0), tuple(content.get('ratings', ())),
                   content['autoplay'], content['replay_question'],
                   tuple(content['audio']['q']), tuple(content['audio']['a']),
                   tuple(content.get('remaining', ())), content.get('timing', {}))
        return fill_markers(card, content['fields']) if content['fields'] else card


def client_command(base):
    # Source installs use their own venv. A standalone distribution can put
    # the official Anki application in an isolated Python alongside Ukijiten.
    runtime = ROOT / 'anki-runtime' / 'bin' / 'python'
    python = str(runtime) if runtime.is_file() else sys.executable
    return [python, '-I', str(ROOT / 'anki_companion.py'), str(base)]


def client_environment():
    # Do not inject the dictionary's PySide/Chromium settings into Anki's PyQt.
    stripped = {'QT_PLUGIN_PATH', 'QML2_IMPORT_PATH', 'QML_IMPORT_PATH', 'PYTHONPATH',
                'PYTHONHOME', 'QT_QPA_PLATFORM_PLUGIN_PATH', 'ANKIDEV'}
    env = {key: value for key, value in os.environ.items()
           if key not in stripped and not key.startswith(('ANKI_', 'QTWEBENGINE_'))}
    # Nothing in the private Qt instance should ever claim focus or appear
    # on the desktop. Anki's questions are presented in the dictionary pane.
    env['QT_QPA_PLATFORM'] = 'offscreen'
    return env


class Reviewer:
    def __init__(self, directory, progress=lambda _: None, media_progress=lambda _: None, prompt=None):
        self.base = Path(directory).absolute() / 'anki'
        self.progress = progress
        self.media_progress = media_progress
        self.prompt = prompt
        self.closed = Event()
        self.lock = Lock()
        self.commands = Lock()
        self.progress_lock = Lock()
        self.process = None
        self.inbox = None
        self.deck_assets = None
        self.connected = False
        self.sync_on_open = False
        self.reviewed = 0
        self.history = {}

    def _listen(self, process, inbox, deck_progress):
        try:
            with process.stdout as stream:
                for line in stream:
                    event = json.loads(line)
                    if process is not self.process:
                        continue
                    if 'progress' in event:
                        self.progress(event['progress'])
                    elif 'media' in event:
                        self.media_progress(event)
                    elif 'deckProgress' in event:
                        deck_progress.put(event['deckProgress'])
                    elif 'prompt' in event:
                        if self.prompt:
                            self.prompt(event['prompt'])
                        elif spec := event['prompt']:
                            self.respond({'id': spec['id'], 'choice': spec['cancel']})
                    else:
                        inbox.put(event)
        except (OSError, ValueError, RuntimeError):
            pass
        finally:
            inbox.put(None)
            deck_progress.put(None)
            process.stdin.close()
            process.wait()

    def _start(self):
        self.base.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.base.is_symlink() or any((self.base / child).is_symlink() for child in (
                'prefs21.db', 'Ukijiten', 'Ukijiten/collection.anki2', 'Ukijiten/collection.media')):
            raise ValueError('The Anki profile must have its own directory.')
        with self.lock:
            if self.closed.is_set():
                raise ValueError(CLOSED)
            inbox = self.inbox = Queue()
            deck_progress = self.deck_progress = Queue()
            try:
                process = self.process = subprocess.Popen(
                    client_command(self.base), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, env=client_environment(), cwd=self.base,
                    bufsize=-1, start_new_session=True)
            except OSError as exc:
                raise ValueError(UNAVAILABLE) from exc
            Thread(target=self._listen, args=(process, inbox, deck_progress),
                   daemon=True, name='anki-pipe').start()
        try:
            message = inbox.get(timeout=45)
        except Empty:
            self.stop()
            raise ValueError('Anki took too long to open. Refresh to try again.') from None
        if not message or not message.get('ready'):
            self.stop()
            raise ValueError((message or {}).get('error') or UNAVAILABLE)
        self.deck_assets = Path(message['deckAssets']) if message.get('deckAssets') else None
        self.sync_on_open = bool(message.get('autoSync'))

    def editor_progress(self, method):
        # Anki supports concurrent progress/abort during FSRS calculations.
        # Never let one of these messages consume a regular command's reply.
        with self.progress_lock:
            with self.lock:
                inbox = self.deck_progress
                self._write('deck_progress', [method])
            result = inbox.get()
            if result is None:
                raise ValueError(CLOSED)
            return {'body': result}

    def _write(self, method, args):
        if not self.process or self.closed.is_set():
            raise ValueError(CLOSED)
        try:
            line = json.dumps({'method': method, 'args': args}, ensure_ascii=False).encode()
            self.process.stdin.write(line + b'\n')
            self.process.stdin.flush()
        except (ValueError, OSError):
            raise ValueError(CLOSED) from None

    def respond(self, answer):
        # The command queue is waiting for the sync to complete. This
        # answer goes directly to the corresponding Anki dialog.
        with self.lock:
            self._write('respond', [answer])

    def request(self, method, *args):
        # Serialize reviewer and dictionary requests over the same pipe.
        # A dictionary click must not silently wait for a login or full sync.
        mining = method in ('choices', 'fields', 'check_note', 'add_note')
        if not self.commands.acquire(timeout=2 if mining else -1):
            raise ValueError('Anki is busy. Try again when the current operation finishes.')
        try:
            return self._exchange(method, args, start=method == 'home' or mining)
        finally:
            self.commands.release()

    def _exchange(self, method, args, start):
        # Never reconnect to replay a rating. A new review session must
        # fetch the deck list and present the card again.
        if start and (not self.process or self.process.poll() is not None):
            self._start()
        with self.lock:
            inbox = self.inbox
            self._write(method, args)
        message = inbox.get()
        if message is None:
            self.stop()
            raise ValueError(CLOSED)
        self.connected = message['connected']
        self.history = message.get('history', {})
        if message.get('error'):
            raise ValueError(message['error'])
        return message['result']

    def stop_if_idle(self):
        if not self.commands.acquire(blocking=False):
            return False
        try:
            self.stop()
            return True
        finally:
            self.commands.release()

    def stop(self):
        with self.lock:
            process = self.process
            self.process = None
            self.history = {}
            if self.inbox is not None:
                self.inbox.put(None)
                self.deck_progress.put(None)
            if process:
                try:
                    process.stdin.close()
                except OSError:
                    pass

    def close(self):
        self.closed.set()
        self.stop()

    def start(self, deck):
        self.reviewed = 0
        return Card.from_anki(self.request('start', deck))

    def rate(self, serial, index):
        result = self.request('rate', serial, index)
        self.reviewed += 1
        if result and 'timebox' in result:
            return Timebox(**result['timebox'])
        return Card.from_anki(result)

    def change_review(self, action, step):
        result = self.request('change_review', action, step)
        self.reviewed += result['delta']
        return Card.from_anki(result['card'])

    def media(self, filename):
        if (not filename or filename in ('.', '..') or len(filename) > 255
                or any(char in filename for char in ('/', '\\', '\0', ':'))):
            raise ValueError('Invalid media filename.')
        folder = self.base / 'Ukijiten' / 'collection.media'
        if folder.is_symlink():
            raise ValueError('Invalid media directory.')
        # A card cannot follow a link out of its collection, or block on a FIFO.
        fd = os.open(folder / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_size > 32 * 1024 * 1024:
                raise ValueError('Media unavailable or too large.')
            return stream.read(meta.st_size)
