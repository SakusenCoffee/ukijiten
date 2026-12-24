import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from import_assets import ingest
from learning_profiles import LearningProfiles, widget_layout
from reading_stats import ReadingStats
from stats_settings import StatsSettings


class LearningProfileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.profiles = LearningProfiles(self.root)

    def change(self, action, **fields):
        request = dict(action=action, active=self.profiles.active, **fields)
        self.profiles.commit(*self.profiles.plan(request))
        return self.profiles.active

    def test_original_database_stays_in_place_and_switching_survives_restart(self):
        self.assertEqual(self.profiles.public(), {'active':'main', 'names':{'main':'Main'}})
        self.assertEqual(self.profiles.directory('main'), self.root)
        self.change('rename',name='日本語')
        other = self.change('create',name=' 中文 ')
        directory = self.profiles.directory(other)
        self.assertEqual(directory.parent,self.root/'profiles')
        self.assertEqual(self.profiles.names[other],'中文')
        self.change('rename',name='Chinese / Mandarin')
        loaded = LearningProfiles(self.root)
        self.assertEqual(loaded.public(), self.profiles.public())
        self.assertEqual(loaded.directory(loaded.active),directory)
        self.change('switch',id='main')
        self.assertEqual(LearningProfiles(self.root).active,'main')
        self.assertEqual(self.profiles.names['main'],'日本語')

    def test_new_profile_has_no_active_local_feeds_or_copied_secrets(self):
        other = self.change('create',name='Chinese')
        first = StatsSettings(self.root)
        first.save({'anki':{'key':'private'},'renshuu':{'key':'private'}})
        second = StatsSettings(self.profiles.directory(other),auto_connect=False,cutoff_hour=4)
        self.assertEqual(second.values['day']['cutoff_hour'],4)
        for key in ('gsm','mokuro_browser','anki','ttsu','jpdb','renshuu'):
            self.assertFalse(second.values[key]['enabled'])
        self.assertFalse(second.values['anki']['key'])
        self.assertFalse(second.values['renshuu']['key'])
        self.assertEqual(StatsSettings(self.root).values['anki']['key'],'private')

    def test_invalid_duplicate_names_and_stale_requests_leave_registry_alone(self):
        self.change('rename',name='café')
        saved = self.profiles.path.read_bytes()
        for name in (None, ' ', 'CAFE\u0301', 'a'*49,'two\nlines'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.change('create',name=name)
        with self.assertRaises(ValueError):
            self.change('switch',id='../wrong')
        with self.assertRaises(ValueError):
            self.profiles.plan({'action':'rename','active':'stale','name':'Changed'})
        self.assertEqual(self.profiles.path.read_bytes(),saved)

    def test_broken_registry_is_never_replaced(self):
        for broken in ('bad json', 'null', '{"active":"main","names":{"main":"Old","../x":"X"}}'):
            self.profiles.path.write_text(broken)
            self.profiles = LearningProfiles(self.root)
            with self.assertRaises(ValueError):
                self.change('create',name='New')
            self.assertEqual(self.profiles.path.read_text(),broken)

    def test_failed_atomic_update_keeps_selection_and_files(self):
        self.change('rename',name='Japanese')
        old = self.profiles.public()
        with patch.object(Path,'replace',side_effect=OSError('no space')), self.assertRaises(OSError):
            self.change('create',name='Chinese')
        self.assertEqual(json.loads(self.profiles.path.read_text()), old)
        self.assertEqual(self.profiles.public(),old)
        self.assertEqual(list(self.root.iterdir()),[self.profiles.path])

    def test_layout_storage_distinguishes_default_empty_and_custom(self):
        self.assertIsNone(widget_layout(None))
        self.assertEqual(widget_layout([]),[])
        cards = [{'id':'readingTime','width':1},{'id':'google_drive','width':2},{'id':'anki','width':4}]
        self.assertEqual(widget_layout(cards),cards)
        for invalid in (True,{},['reading'],cards*2,[{'id':'manual','width':True}],
                        [{'id':'bad"markup','width':4}],[{'id':'unknown','width':3}]):
            with self.subTest(layout=invalid), self.assertRaises(ValueError):
                widget_layout(invalid)

    def test_service_widgets_partition_effort_and_apply_metric_preferences(self):
        store = ReadingStats(self.root/'reading-stats.sqlite3')
        self.addCleanup(store.db.close)
        store.record_game_ocr('game','学習中文',0,characters=4)
        store.record_game_ocr('game','',30)
        store.add_manual_entry(10,0,5,'Novel')
        store.record('gsm:1:1','新年','Live')
        row = ['gsm:2:1','2026-01-03','Imported',12,100,'import',0,0]
        ingest(store,'first','One','','gsm_history',[row])
        ingest(store,'second','Two','','gsm_history',[row])
        self.assertFalse(store.summary()['service_totals'])
        layout = [{'id':'ocr','width':2},{'id':'manual','width':2}]
        summary = store.summary(widgets=layout)
        services = summary['service_totals']
        self.assertEqual(services['gsm_history']['characters'],12)
        self.assertEqual(services['gsm']['characters'],2)
        self.assertEqual(services['manual']['seconds'],300)
        self.assertEqual(services['ocr']['seconds'],30)
        self.assertEqual(sum(row['characters'] for row in services.values()),summary['total'])
        store.set_preference('source_metrics',{'gsm':{'include_characters':False}})
        services = store.summary(widgets=layout)['service_totals']
        self.assertNotIn('gsm',services)
        self.assertEqual(services['gsm_history']['characters'],0)
        self.assertEqual(services['gsm_history']['seconds'],100)
