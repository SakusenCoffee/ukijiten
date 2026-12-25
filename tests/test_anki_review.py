"""Use Anki's actual scheduler and private test files. Never open desktop data."""
import base64
from datetime import date, datetime, timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from anki.collection import Collection
from anki import deck_config_pb2, decks_pb2
from anki.import_export_pb2 import ExportAnkiPackageOptions, ExportLimit

from anki_deck_options import DeckOptions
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

    def test_undo_and_redo_use_anki_history_even_after_the_last_card(self):
        self.col.set_config('fsrs', True)
        first, second = self.add(), self.add('水')
        card = self.session.start('JP')
        self.assertFalse(self.session.history())
        serials = []
        for expected in (first, second):
            self.assertEqual(card['id'], str(expected.id))
            serials.append(card['serial'])
            self.session.reveal(card['serial'])
            card = self.session.rate(card['serial'], 3)
        self.assertIsNone(card)
        self.assertEqual(self.session.home()['decks']['JP'], (0, 0, 0))
        log = self.col.db.all('select * from revlog order by id')
        stability = self.col.get_card(second.id).memory_state.stability
        for expected, left in ((second, 1), (first, 0)):
            step = self.session.history()['step']
            change = self.session.change_review('undo', step)
            self.assertEqual(change['delta'], -1)
            self.assertEqual(change['card']['id'], str(expected.id))
            self.assertNotIn(change['card']['serial'], serials)
            self.assertFalse(self.session.revealed)
            self.assertEqual(self.col.db.all('select * from revlog order by id'), log[:left])
            with self.assertRaises(ValueError):
                self.session.change_review('undo', step)
        status = self.session.history()
        self.assertFalse(status['undo'])
        self.assertTrue(status['redo'])
        # The next native undo would change the selected deck or delete a note.
        with self.assertRaises(ValueError):
            self.session.change_review('undo', status['step'])
        self.assertEqual(self.col.note_count(), 2)
        redone = self.session.change_review('redo', status['step'])
        self.assertEqual(redone['delta'], 1)
        self.assertEqual(redone['card']['id'], str(second.id))
        self.assertIsNone(self.session.change_review('redo', self.session.history()['step'])['card'])
        self.assertFalse(self.session.history()['redo'])
        self.assertEqual(self.col.db.all('select * from revlog order by id'), log)
        self.assertEqual(self.col.get_card(second.id).memory_state.stability, stability)

    def test_review_undo_invalidates_stale_grades_and_leaves_mining_alone(self):
        self.add()
        original = self.session.start('JP')
        self.session.reveal(original['serial'])
        again = self.session.rate(original['serial'], 0)
        self.session.reveal(again['serial'])
        retry = self.session.change_review('undo', self.session.history()['step'])['card']
        self.session.reveal(retry['serial'])
        with self.assertRaises(ValueError):
            self.session.rate(again['serial'], 3)
        self.session.rate(retry['serial'], 3)
        self.assertFalse(self.session.history()['redo'])
        step = self.session.history()['step']
        self.add('塩', 'salt')
        with self.assertRaises(ValueError):
            self.session.change_review('undo', step)
        self.assertFalse(self.session.history())
        self.assertEqual(self.col.note_count(), 2)
        self.assertEqual(self.col.db.list('select ease from revlog'), [4])

    def test_undoing_auto_bury_does_not_count_as_a_review(self):
        self.add()
        shown = self.session.start('JP')
        self.session.reveal(shown['serial'])
        self.assertIsNone(self.session.bury(shown['serial']))
        restored = self.session.change_review('undo', self.session.history()['step'])
        self.assertEqual(restored['delta'], 0)
        self.assertEqual(restored['card']['id'], shown['id'])
        self.assertEqual(self.session.change_review('redo', self.session.history()['step']),
                         {'card': None, 'delta': 0})
        self.assertFalse(self.col.db.list('select ease from revlog'))

    def test_card_timer_and_bury_use_current_preset_without_grading(self):
        first = self.add()
        second = self.add('水')
        conf = self.col.decks.get_config(1)
        conf.update(timer=1, stopTimerOnAnswer=True, maxTaken=12, secondsToShowQuestion=3.5,
                    secondsToShowAnswer=4, questionAction=0, answerAction=0, waitForAudio=True)
        self.col.decks.update_config(conf)
        card = self.session.start('JP')
        self.assertEqual(card['id'], str(first.id))
        self.assertEqual(card['timing'], {key: conf[key] for key in (
            'maxTaken', 'timer', 'stopTimerOnAnswer', 'secondsToShowQuestion',
            'secondsToShowAnswer', 'waitForAudio', 'questionAction', 'answerAction')})
        with self.assertRaises(ValueError):
            self.session.bury(card['serial'])
        self.session.reveal(card['serial'])
        self.assertEqual(self.session.bury(card['serial'])['id'], str(second.id))
        with self.assertRaises(ValueError):
            self.session.bury(card['serial'])
        self.assertFalse(self.col.db.list('SELECT ease FROM revlog'))
        self.assertTrue(self.session.overview('JP')['buried'])
        self.assertEqual(self.session.overview('JP', 'unbury')['counts'], [2, 0, 0])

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

    def test_summary_matches_native_queue_without_grading(self):
        self.add(deck='JP::Words')
        self.add('水', 'water', deck='JP::Words')
        info = self.session.overview('JP')
        self.assertEqual(info['counts'], [2, 0, 0])
        self.assertTrue(info['available'])
        self.assertFalse(info['filtered'])
        self.assertEqual(info['counts'], list(self.col.sched.counts()))
        report = info['summary']
        self.assertEqual(report['rows']['new'], [2, '100%', '100%'])
        self.assertEqual(report['rows']['unseen'], [2, '100%', '100%'])
        self.assertEqual(report['days'], 1)
        self.assertEqual(report['finish'], (date.today() + timedelta(days=1)).strftime('%d.%m.%Y'))
        self.assertEqual(self.col.db.scalar('select count(*) from revlog'), 0)
        with self.assertRaises(ValueError):
            self.session.overview('Missing')

    def test_summary_counts_card_states_and_review_time_in_this_deck_tree_only(self):
        # 21 days separates mature from young. Include both learning queues
        # and both kinds of buried card in a subdeck.
        cards = []
        for i, (queue, interval) in enumerate([(2, 21), (2, 20), (1, 0), (3, 1),
                                               (0, 0), (-2, 0), (-3, 0), (-1, 0)]):
            card = self.add(str(i), deck='JP::Words' if i else 'JP')
            card.type = 2 if queue == 2 else 1 if queue in (1, 3) else 0
            card.queue, card.ivl = queue, interval
            cards.append(card)
        self.col.update_cards(cards)
        other = self.add(deck='Another')
        today = datetime.fromtimestamp(self.col.sched.day_cutoff) - timedelta(days=1)
        monday = int((today - timedelta(days=today.weekday())).timestamp() * 1000)
        for when, cid, ms, kind in [(monday-1, cards[0].id, 1000, 1), (monday, cards[1].id, 2100, 2),
                                    (monday+1, other.id, 8000, 1), (monday+2, cards[1].id, 4000, 4)]:
            self.col.db.execute("""INSERT INTO revlog(id, cid, usn, ease, ivl, lastIvl, factor, time, type)
                                   VALUES (?, ?, -1, 3, 12, 8, 2000, ?, ?)""", when, cid, ms, kind)
        before = self.col.db.all('select * from cards order by id')
        report = self.session.overview('JP')['summary']
        rows = report['rows']
        self.assertEqual(rows['total'], [8, '100%', '100%'])
        self.assertEqual(rows['mature'], [1, '12%', '14%'])
        self.assertEqual(rows['young'], [3, '38%', '43%'])
        self.assertEqual(rows['learned'], [4, '50%', '57%'])
        self.assertEqual(rows['unseen'], [1, '12%', '14%'])
        self.assertEqual(rows['buried'], [2, '25%', '29%'])
        self.assertEqual(rows['suspended'], [1, '12%', 'ignored'])
        self.assertEqual((report['totalMs'], report['weekMs']), (3100, 2100))
        self.assertEqual(self.col.db.all('select * from cards order by id'), before)
        self.assertEqual(self.col.db.scalar('select count(*) from revlog'), 4)

    def test_summary_respects_limits_and_handles_empty_or_suspended_decks(self):
        did = self.col.decks.id('JP')
        empty = self.session.overview('JP')
        self.assertFalse(empty['available'])
        self.assertEqual(empty['summary']['rows']['total'][0], 0)
        card = self.add()
        self.col.sched.suspend_cards([card.id])
        rows = self.session.overview('JP')['summary']['rows']
        self.assertEqual(rows['suspended'], [1, '100%', 'ignored'])
        self.assertEqual(rows['learned'], [0, '0%', '0%'])
        deck = self.col.decks.get(did)
        self.assertEqual(self.session.completion_estimate(deck, 1158)[0], 58)
        deck['newLimit'] = 10
        deck['newLimitToday'] = {'today': self.col.sched.today - 1, 'limit': 5}
        self.assertEqual(self.session.completion_estimate(deck, 25)[0], 3)
        deck['newLimitToday']['today'] = self.col.sched.today
        self.assertEqual(self.session.completion_estimate(deck, 25)[0], 5)
        deck['newLimitToday']['limit'] = 0
        self.assertEqual(self.session.completion_estimate(deck, 25), (None, None))

    def test_settings_change_only_the_requested_preference(self):
        from unittest.mock import Mock
        pm = Mock(profile={})
        pm.uiScale.return_value = 1
        pm.theme.return_value = pm.top_bar_hide_mode.return_value = pm.bottom_bar_hide_mode.return_value = 0
        pm.get_answer_key.side_effect = str
        session = ReviewSession(self.col, pm)
        before = session.preferences()
        self.assertFalse(before['fourButtons'])
        native = self.col.get_preferences()
        self.assertEqual(session.set_preference('fourButtons', True)['preferences'],
                         {**before, 'fourButtons': True})
        pm.save.assert_called_once()
        self.assertEqual(self.col.get_preferences(), native)
        session.set_preference('rollover', 2)
        session.set_preference('intervals', False)
        session.set_preference('learnAhead', 15)
        session.set_preference('remaining', False)
        session.set_preference('timeLimit', 20)
        session.set_preference('playButtons', False)
        session.set_preference('interrupt', False)
        prefs = self.col.get_preferences()
        self.assertEqual(prefs.scheduling.rollover, 2)
        self.assertEqual(prefs.scheduling.learn_ahead_secs, 900)
        self.assertFalse(prefs.reviewing.show_intervals_on_buttons)
        self.assertFalse(prefs.reviewing.show_remaining_due_counts)
        self.assertEqual(prefs.reviewing.time_limit_secs, 1200)
        self.assertTrue(prefs.reviewing.hide_audio_play_buttons)
        self.assertFalse(prefs.reviewing.interrupt_audio_when_answering)
        self.assertEqual(prefs.backups, native.backups)
        for name, value in [('rollover', True), ('rollover', -1), ('rollover', 24),
                            ('timeLimit', 10000), ('interrupt', 0), ('playButtons', None),
                            ('learnAhead', 1000), ('fourButtons', 'yes'), ('unknown', 1)]:
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                session.set_preference(name, value)
        self.assertEqual(self.col.get_preferences(), prefs)

    def test_timebox_pauses_after_recording_the_grade(self):
        self.add()
        self.add('本')
        self.session.set_preference('timeLimit', 5)
        question = self.session.start('JP')
        self.session.reveal(question['serial'])
        self.col._startTime -= 301
        result = self.session.rate(question['serial'], 3)
        self.assertEqual(result, {'timebox': {'minutes': 5, 'cards': 1}})
        self.assertEqual(self.col.db.list('SELECT ease FROM revlog'), [4])
        self.assertNotEqual(self.session.start('JP')['id'], question['id'])

    def test_editor_round_trip_and_deck_isolation(self):
        self.add()
        other = self.col.decks.id('Separate')
        editor = DeckOptions(self.col)
        did = editor.open('JP')['id']

        def rpc(method, request):
            return editor.request(did, method, base64.b64encode(request.SerializeToString()))

        read = decks_pb2.DeckId(did=int(did))
        reply = rpc('getDeckConfigsForUpdate', read)
        content = deck_config_pb2.DeckConfigsForUpdate.FromString(base64.b64decode(reply['body']))
        self.assertEqual(content.current_deck.name, 'JP')
        config = content.all_config[0].config
        config.id = 0
        config.name = 'Languages'
        config.config.new_per_day = 47
        config.config.reviews_per_day = 310
        config.config.desired_retention = .93
        config.config.learn_steps[:] = [2, 15]
        config.config.bury_new = True
        config.config.disable_autoplay = True
        config.config.show_timer = True
        config.config.stop_timer_on_answer = True
        config.config.cap_answer_time_to_secs = 25
        content.current_deck.limits.new = 9
        update = deck_config_pb2.UpdateDeckConfigsRequest(
            target_deck_id=int(did), configs=[config], fsrs=True,
            limits=content.current_deck.limits, card_state_customizer='// custom')
        result = rpc('updateDeckConfigs', update)
        self.assertTrue(result['saved'] and result['close'])
        deck = self.col.decks.get_deck_configs_for_update(int(did))
        self.assertEqual(deck.current_deck.limits.new, 9)
        self.assertEqual(deck.card_state_customizer, '// custom')
        self.assertTrue(deck.fsrs)
        current = self.col.decks.config_dict_for_deck_id(int(did))
        self.assertEqual(current['name'], 'Languages')
        self.assertEqual(current['new']['perDay'], 47)
        self.assertEqual(current['rev']['perDay'], 310)
        self.assertEqual(current['new']['delays'], [2, 15])
        self.assertAlmostEqual(current['desiredRetention'], .93, places=5)
        self.assertEqual(self.col.decks.config_dict_for_deck_id(other)['name'], 'Default')
        self.assertFalse(self.session.search('JP', '')['card']['autoplay'])
        with self.assertRaises(ValueError):
            rpc('getDeckConfigsForUpdate', decks_pb2.DeckId(did=other))
        update.target_deck_id = other
        with self.assertRaises(ValueError):
            rpc('updateDeckConfigs', update)
        for name in ('sync', 'getProfileConfigJson', 'setConfigJson', 'addNote'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                editor.request(did, name, '')
        editor.open('Separate')
        with self.assertRaises(ValueError):
            rpc('getDeckConfigsForUpdate', read)

    def test_filtered_deck_options_use_anki_rebuild(self):
        self.add()
        self.add('本', 'book')
        self.add('水', 'water', deck='Other')
        deck = self.col.sched.get_or_create_filtered_deck(0)
        deck.name = 'Practice'
        deck.config.search_terms[0].search = 'deck:JP is:new'
        del deck.config.search_terms[1:]
        self.col.sched.add_or_update_filtered_deck(deck)
        editor = DeckOptions(self.col)
        data = editor.open('Practice')
        self.assertTrue(data['filtered'])
        self.assertTrue(self.session.overview('Practice')['filtered'])
        self.assertNotIn(8, dict(data['orders']))
        self.col.set_config('fsrs', True)
        self.assertIn(8, dict(editor.orders()))
        data.update(name='Drill', reschedule=False, preview=[90, 720, 120])
        data['terms'][0]['limit'] = 1
        data['terms'].append(dict(search='deck:Other is:new', limit=5, order=1))
        self.assertEqual(editor.update_filtered(data), 'Drill')
        updated = editor.open('Drill')
        self.assertEqual(updated['terms'], data['terms'])
        self.assertEqual(updated['preview'], data['preview'])
        self.assertFalse(updated['reschedule'])
        self.assertTrue(self.session.overview('Drill')['available'])
        self.assertFalse(self.session.overview('Drill', 'empty')['available'])
        self.assertTrue(self.session.overview('Drill', 'rebuild')['available'])
        for name, value in [('id', '1'), ('preview', [-1, 0, 0]), ('terms', []), ('name', 'Other')]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                editor.update_filtered({**data, name: value})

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
