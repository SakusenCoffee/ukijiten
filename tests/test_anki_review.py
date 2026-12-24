"""Use Anki's actual scheduler and private test files. Never open desktop data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from anki.collection import Collection
from anki.import_export_pb2 import ExportAnkiPackageOptions, ExportLimit

from anki_card_content import fill_markers
from anki_review import Card, Reviewer, client_command, client_environment
from anki_session import ReviewSession


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / 'collection.anki2'
        self.col = Collection(str(self.path))
        self.addCleanup(self.col.close)
        self.session = ReviewSession(self.col)

    def add(self, front='浮く', back='float', deck='JP', model='Basic'):
        note = self.col.new_note(self.col.models.by_name(model))
        note.fields[0] = front
        note.fields[1] = back
        self.col.add_note(note, self.col.decks.id(deck))
        return note.cards()[0]

    def test_real_fsrs_states_and_exactly_one_review(self):
        self.col.set_config('fsrs', True)
        card = self.add()
        active = self.session.start('JP')
        self.assertEqual(str(card.id), active['id'])
        self.assertEqual([r for r, t in active['ratings']], ['again', 'hard', 'good', 'easy'])
        self.assertTrue(all(t for r, t in active['ratings']))
        serial = active['serial']
        with self.assertRaises(ValueError):
            self.session.rate(serial, 2)
        self.session.reveal(serial)
        for invalid in (-1, 4, True, '3'):
            with self.assertRaises(ValueError):
                self.session.rate(serial, invalid)
        self.assertIsNone(self.session.rate(serial, 3))
        with self.assertRaises(ValueError):
            self.session.rate(serial, 3)
        self.assertEqual(self.col.db.list('SELECT ease FROM revlog'), [4])
        self.assertGreater(self.col.get_card(card.id).memory_state.stability, 0)
        self.assertTrue(self.session.home()['pending'])
        self.assertEqual(self.session.home()['decks']['JP'], (0, 0, 0))

    def test_mine_to_collection_without_ankiconnect_and_honor_duplicate_scope(self):
        from word_audio import add_word, card_choices
        private = SimpleNamespace(request=lambda action, *args: getattr(self.session, action)(*args))
        entry = dict(term='浮く', reading='うく', dictionary='Test', glossary='float')
        prefs = dict(deck='Default', model='Basic', tags='test',
                     fields={'Front': '{expression}', 'Back': '{glossary}{audio}'})
        with patch('word_audio.anki_request', side_effect=AssertionError('Unexpected AnkiConnect')):
            self.assertEqual(card_choices({}, None, {}, private=private)['deck'], 'Default')
            self.assertEqual(self.session.fields('Basic'), ['Front', 'Back'])
            added = add_word({}, prefs, entry, lambda: (b'clip', '.ogg'), private=private)
            self.assertEqual(self.session.choices(added['note'])['model'], 'Basic')
            self.assertTrue(added['audio'])
            self.col.decks.id('Other')
            prefs['deck'] = 'Other'
            with self.assertRaisesRegex(ValueError, 'already'):
                add_word({}, prefs, entry, self.fail, private=private)
            prefs['duplicate_scope'] = 'deck'
            add_word({}, prefs, entry, lambda: None, private=private)
            with self.assertRaisesRegex(ValueError, 'already'):
                add_word({}, prefs, entry, self.fail, private=private)
            self.assertEqual(len(self.col.find_notes('tag:test')), 2)
            self.assertTrue(self.session.home()['pending'])

    def test_stats_read_the_current_learners_database_only(self):
        from anki_stats import available_decks, collection_reviews, collection_paths
        from stats_settings import StatsSettings

        self.add()
        active = self.session.start('JP')
        self.session.reveal(active['serial'])
        self.session.rate(active['serial'], 2)
        settings = StatsSettings(self.root, auto_connect=False, private_collection=self.path)
        self.assertFalse(settings.values['anki']['enabled'])
        self.assertEqual(settings.public()['anki']['backend'], 'private')
        settings.save({'anki': {'enabled': True, 'decks': ['JP'], 'private_path': '/wrong/path'}})
        config = settings.values['anki']
        self.assertEqual(collection_paths(config), [str(self.path)])
        self.assertIn('JP', available_decks(config))
        self.assertEqual(len(collection_reviews(self.path, config['decks'])), 1)
        self.assertNotIn('private_path', settings.public()['anki'])
        self.assertNotIn('private_path', settings.path.read_text())
        other = self.root / 'other.anki2'
        settings = StatsSettings(self.root, auto_connect=False, private_collection=other)
        config = settings.anki_connection({'private_path': str(self.path)})
        self.assertEqual(collection_paths(config), [str(other)])
        with self.assertRaisesRegex(ValueError, 'sync or import'):
            available_decks(config)
        self.assertFalse(other.exists())

    def test_learning_card_can_be_shown_again_without_accepting_stale_grades(self):
        self.add()
        first = self.session.start('JP')
        self.session.reveal(first['serial'])
        second = self.session.rate(first['serial'], 0)
        self.assertEqual(first['id'], second['id'])
        self.assertNotEqual(first['serial'], second['serial'])
        self.session.reveal(second['serial'])
        with self.assertRaises(ValueError):
            self.session.rate(first['serial'], 3)
        time.sleep(1.1)  # Anki's elapsed learning time has changed.
        self.assertIsNone(self.session.rate(second['serial'], 3))
        self.assertEqual(self.col.db.list('SELECT ease FROM revlog ORDER BY id'), [1, 4])

    def test_changed_or_abandoned_queue_is_never_rated(self):
        card = self.add()
        for abandon in (self.session.home, lambda: self.session.search('JP', ''), self.session.clear,
                        lambda: self.col.sched.suspend_cards([card.id])):
            current = self.session.start('JP')
            self.session.reveal(current['serial'])
            abandon()
            with self.assertRaises(ValueError):
                self.session.rate(current['serial'], 1)
        self.assertEqual(self.col.db.scalar('SELECT count(*) FROM revlog'), 0)

    def test_search_scopes_anki_syntax_to_deck_and_never_grades(self):
        self.add('猫', 'cat')
        self.add('子猫', 'kitten', 'JP::Words')
        self.add('猫', 'cat', 'CH')
        first = self.session.search('JP', '猫')
        self.assertEqual((first['index'], first['total']), (0, 2))
        self.assertNotEqual(first['card']['id'], self.session.browse(1)['card']['id'])
        with self.assertRaises(ValueError):
            self.session.browse(-1)
        self.assertEqual(self.session.search('CH', '猫')['total'], 1)
        self.assertIsNone(self.session.search('JP', 'absent'))
        self.assertEqual(self.col.db.scalar('SELECT count(*) FROM revlog'), 0)
        with self.assertRaises(ValueError):
            self.session.start('Missing')
        self.assertIsNone(self.col.decks.by_name('Missing'))

    def test_deck_hierarchy_and_hidden_empty_default(self):
        self.assertEqual(self.session.home()['decks'], {})
        self.add(deck='JP::Words')
        self.add(deck='JP::Sentences')
        counts = self.session.home()['decks']
        self.assertEqual(counts, {'JP': (2, 0, 0), 'JP::Words': (1, 0, 0), 'JP::Sentences': (1, 0, 0)})
        first = self.session.start('JP::Words')
        self.session.reveal(first['serial'])
        self.session.rate(first['serial'], 0)
        self.assertEqual(self.session.home()['decks']['JP::Words'], (0, 1, 0))
        self.add(deck='Default')
        self.assertIn('Default', self.session.home()['decks'])

    def test_template_scripts_css_and_media_use_ankis_render_order(self):
        model = self.col.models.by_name('Basic')
        model['css'] = '.word {font-weight:bold}'
        model['tmpls'][0]['qfmt'] = '<b class="word">{{Front}}</b><script>showSentence()</script>'
        self.col.models.update_dict(model)
        original = self.add('表[sound:front.mp3]', '裏[sound:back.ogg]')
        card = Card.from_anki(self.session.render(original))
        self.assertIn(model['css'], card.front)
        self.assertIn('showSentence()', card.front)
        self.assertIn('[sound:front.mp3]', card.front)
        self.assertIn('[sound:back.ogg]', card.back)
        self.assertNotIn('[anki:play:', card.front + card.back)
        self.assertEqual(card.front_audio, ('front.mp3',))
        self.assertEqual(card.back_audio, ('back.ogg',))

    def test_anki_typed_answer_and_cloze(self):
        typed = self.add('猫', 'cat', model='Basic (type in the answer)')
        rendered = Card.from_anki(self.session.render(typed))
        self.assertIn('input id="typeans"', rendered.front)
        self.assertIn('id="typedCorrection">cat', rendered.back)
        cloze = Card('12', 'JP', '[[type:cloze:Text]]', '[[type:cloze:Text]]', 1)
        ready = fill_markers(cloze, {'Text': '{{c1::hello}} {{c2::world::hint}}'})
        self.assertIn('world', ready.back)
        self.assertNotIn('hello', ready.back)

    def test_deck_package_import_and_invalid_files(self):
        self.add()
        package = self.root / 'example.apkg'
        self.col.export_anki_package(out_path=str(package), options=ExportAnkiPackageOptions(with_media=True),
                                     limit=ExportLimit(whole_collection={}))
        target = Collection(str(self.root / 'target.anki2'))
        self.addCleanup(target.close)
        session = ReviewSession(target)
        self.assertEqual(session.import_deck(str(package))['decks']['JP'], (1, 0, 0))
        with self.assertRaises(ValueError):
            session.import_deck(str(self.path))
        package.write_bytes(b'invalid')
        with self.assertRaises(ValueError):
            session.import_deck(str(package))
        self.assertIn('浮く', session.start('JP')['front'])


class PrivateClientTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.review = Reviewer(self.root)
        self.addCleanup(self.review.close)

    def test_only_a_new_deck_list_can_start_the_app(self):
        with patch('anki_review.subprocess.Popen') as launch:
            for method in ('rate', 'sync', 'start', 'reveal'):
                with self.assertRaises(ValueError):
                    self.review.request(method)
            launch.assert_not_called()
            self.review.close()
            with self.assertRaises(ValueError):
                self.review.request('home')
            launch.assert_not_called()

    def test_does_not_inherit_another_clients_profile_or_socket(self):
        with patch.dict(os.environ, ANKI_BASE='/other', ANKI_SINGLE_INSTANCE_KEY='anki',
                        QT_PLUGIN_PATH='/bad', PYTHONPATH='/other', QTWEBENGINE_CHROMIUM_FLAGS='old'):
            env = client_environment()
            for name in ('ANKI_BASE', 'ANKI_SINGLE_INSTANCE_KEY', 'QT_PLUGIN_PATH',
                         'PYTHONPATH', 'QTWEBENGINE_CHROMIUM_FLAGS'):
                self.assertNotIn(name, env)
        cmd = client_command(self.review.base)
        self.assertEqual(cmd[1], '-I')
        self.assertTrue(cmd[-2].endswith('anki_companion.py'))
        self.assertEqual(cmd[-1], str(self.root / 'anki'))

    def test_refuses_linked_profile_and_collection(self):
        base = self.review.base
        base.mkdir()
        (base / 'Ukijiten').symlink_to(self.root)
        with patch('anki_review.subprocess.Popen') as launch, self.assertRaises(ValueError):
            self.review.request('home')
        launch.assert_not_called()

    def test_media_only_reads_regular_files_in_this_private_collection(self):
        media = self.review.base / 'Ukijiten' / 'collection.media'
        media.mkdir(parents=True)
        for name in ('', '..', '/tmp/a', '../a', r'..\a', 'http://example.com', 'a\x00b'):
            with self.assertRaises(ValueError):
                self.review.media(name)
        (media / '字 体.otf').write_bytes(b'font')
        self.assertEqual(self.review.media('字 体.otf'), b'font')
        (media / 'link.png').symlink_to(self.root / 'secret')
        with self.assertRaises(OSError):
            self.review.media('link.png')
        os.mkfifo(media / 'pipe.mp3')
        with self.assertRaises(ValueError):
            self.review.media('pipe.mp3')
