import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app_paths import anki_collections, config_path, data_path, gsm_directory, mokuro_history
from stats_settings import StatsSettings
from word_audio import installed_library


class DesktopPathTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.env = dict(HOME=directory.name, XDG_CONFIG_HOME=str(self.home/'config'),
                        XDG_DATA_HOME=str(self.home/'data'), GSM_DATA_DIR='')
        environment = patch.dict(os.environ, self.env)
        environment.start()
        self.addCleanup(environment.stop)

    def test_paths_follow_xdg_and_keep_legacy_directories(self):
        self.assertEqual(config_path('yomitan-floating'), self.home/'config/yomitan-floating')
        self.assertEqual(data_path('yomitan-goldendict'), self.home/'data/yomitan-goldendict')
        for directory in ('.config/yomitan-floating', '.local/share/yomitan-goldendict'):
            (self.home/directory).mkdir(parents=True)
        self.assertEqual(config_path('yomitan-floating'), self.home/'.config/yomitan-floating')
        self.assertEqual(data_path('yomitan-goldendict'), self.home/'.local/share/yomitan-goldendict')
        (self.home/'config/yomitan-floating').mkdir(parents=True)
        self.assertEqual(config_path('yomitan-floating'), self.home/'config/yomitan-floating')
        with patch.dict(os.environ, XDG_CONFIG_HOME='relative', XDG_DATA_HOME=''):
            self.assertEqual(config_path('test'), self.home/'.config/test')
            self.assertEqual(data_path('test'), self.home/'.local/share/test')
        self.assertEqual(gsm_directory(), self.home/'config/GameSentenceMiner')
        with patch.dict(os.environ, GSM_DATA_DIR='~/games'):
            self.assertEqual(gsm_directory(), self.home/'games')

    def test_stats_and_audio_discover_the_same_profiles(self):
        history = self.home/'data/mokuro-browser/reading-history.sqlite3'
        library = self.home/'data/Anki2/addons21/1045800357/user_files'
        paths = [self.home/'data/Anki2/1/collection.anki2',
                 self.home/'.var/app/net.ankiweb.Anki/data/Anki2/2/collection.anki2']
        for path in [*paths, history, library/'entries.db']:
            path.parent.mkdir(parents=True)
            path.touch()
        self.assertEqual(anki_collections(), sorted(map(str, paths)))
        self.assertEqual(installed_library(), library)
        self.assertEqual(mokuro_history(), history)
        settings = StatsSettings(self.home/'profile').public()
        self.assertTrue(settings['mokuro_browser']['enabled'])
        self.assertEqual(settings['anki']['paths'], anki_collections())
