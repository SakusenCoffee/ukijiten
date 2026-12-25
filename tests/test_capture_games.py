"""Game selection, capture handoff and read-only GSM catalogue tests."""
import os
from pathlib import Path
import sqlite3
import tempfile
from time import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from capture_games import CaptureGames, gsm_gallery, profile_source
from reading_stats import ReadingStats
from screen_ocr import ScreenOcr

APP = QApplication.instance() or QApplication([])


class GameSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = ReadingStats(self.root/'stats.db')
        self.addCleanup(self.store.db.close)
        self.ocr = ScreenOcr(self.root)
        self.addCleanup(self.ocr.close)
        self.ocr.reading.connect(self.store.record_game_ocr)
        self.ocr.settings = {**self.ocr.settings, 'source':'obs', 'obs_source':'Mountain'}
        self.games = CaptureGames(self.root, self.store, self.ocr)
        self.addCleanup(self.games.close)
        self.games.profiles = {'one': {'title':'Mountain'}, 'two': {'title':'River'}}

    def select(self, identifier):
        self.games.command({'action':'select', 'id':identifier})

    def test_live_switch_flushes_previous_game_and_keeps_manual_pause(self):
        self.select('one')
        self.ocr.state = 'running'
        old_epoch = self.ocr.scan_epoch
        self.ocr.pending_sample = ('日本語', old_epoch, self.ocr.reading_id)
        self.ocr.reading_sample.start()
        self.ocr.pending_seconds = 24
        self.ocr.pending_at = time()
        self.select('two')
        self.assertFalse(self.ocr.stats_paused)
        self.assertGreater(self.ocr.scan_epoch, old_epoch)
        self.ocr.record_after_popup_check('古い文字', old_epoch)
        self.ocr.record_after_popup_check('漢字', self.ocr.scan_epoch)
        first = self.games.local_history()[profile_source('one')][0]
        self.assertEqual(first['characters'], 3)
        self.assertGreaterEqual(first['seconds'], 24)
        self.assertEqual(self.games.local_history()[profile_source('two')][0]['characters'], 2)
        self.ocr.set_stats_paused(True)
        self.select('one')
        self.assertTrue(self.ocr.stats_paused)
        self.ocr.record_recognized_lines('読み物')
        self.assertEqual(self.games.local_history()[profile_source('one')][0]['characters'], 3)
        self.assertEqual(self.store.preference('capture_games', {})['choice'], 'one')

    def test_catalogue_refresh_and_delayed_obs_match_do_not_override_manual_game(self):
        self.games.gsm_profile_path = ''
        self.games.detected_title('Mountain')
        self.assertEqual((self.games.choice, self.games.active), ('auto','one'))
        self.select('two')
        self.games.match_obs_profile()
        self.assertEqual(self.games.active, 'two')
        self.assertEqual(self.ocr.game_source, profile_source('two'))
        self.select('auto')
        self.assertEqual((self.games.choice, self.games.active), ('auto','one'))
        self.ocr.settings['obs_source'] = 'Missing'
        with patch.object(self.games, 'background') as lookup:
            self.games.detected_title('Unlisted')
            complete = lookup.call_args.args[1]
        self.select('two')
        complete({'title':'Late match'}, '')
        self.assertEqual((self.games.choice,self.games.active), ('two','two'))
        self.assertEqual(len(self.games.profiles), 2)
        self.select('')
        self.games.match_obs_profile()
        self.assertEqual(self.games.active, '')

    def test_gsm_game_without_history_can_be_chosen_before_catalogue_finishes(self):
        path = self.root/'gsm.db'
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE games (id, title_original, title_romaji, title_english, obs_scene_name);
            CREATE TABLE game_lines (game_id, game_name, timestamp, line_text);
            INSERT INTO games VALUES ('7', '海', 'Umi', 'Sea', 'Game 7');
        """)
        db.close()
        games = self.games.library(gsm_gallery(path))
        sea = next(game for game in games if game['id']=='gsm:7')
        self.assertIn('Sea', sea['aliases'])
        self.assertEqual(sea['reports'][0]['days'], [])
        self.select(sea['id'])
        identifier = self.games.active
        self.assertEqual(self.games.profiles[identifier]['title'], '海')
        self.select(sea['id'])
        self.assertEqual(self.games.active, identifier)
        self.assertEqual(len(self.games.profiles), 3)
        self.assertEqual(self.ocr.game_source, profile_source(identifier))
        self.assertFalse(self.games.local_history())
