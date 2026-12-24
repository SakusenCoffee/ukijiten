import sqlite3
import unittest
from types import SimpleNamespace

from dictionary_groups import DictionaryGroups, lookup_sources, resolve_group


class DictionaryGroupTests(unittest.TestCase):
    def test_edits_are_live_but_only_explicit_save_replaces_a_preset(self):
        database = sqlite3.connect(':memory:')
        self.addCleanup(database.close)
        database.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)')
        database.execute('CREATE TABLE dictionaries(path TEXT PRIMARY KEY, enabled INTEGER, sort_order INTEGER)')
        database.execute("INSERT INTO dictionaries VALUES ('a',1,0)")
        full = {'catalog': [['a', True]], 'frequency': {'order':['a'], 'paths':['a']},
                'pitch': {'order':[], 'paths':[]}}
        empty = dict(full, catalog=[['a', False]], frequency={'order':['a'], 'paths':[]})
        popup = SimpleNamespace(values={'main_'+k+'_'+f:full[k][f] for k in ('pitch','frequency')
                                        for f in ('paths','order')}, save=lambda:None)
        groups = DictionaryGroups(database)
        groups.ensure_selected(full)
        self.assertEqual(groups.summary(), {'names':['Main'], 'selected':'Main'})
        groups.save('CH', full)
        groups.apply('Main', full, popup)
        database.execute("UPDATE dictionaries SET enabled=0")
        groups = DictionaryGroups(database)
        groups.ensure_selected(empty)
        self.assertTrue(groups.summary(empty)['dirty'])
        self.assertEqual(database.execute('SELECT enabled FROM dictionaries').fetchone()[0], 0)
        self.assertEqual(groups.load()['groups']['Main'], full)
        groups.save('Empty', empty)
        self.assertEqual(groups.load()['groups']['Main'], full)
        self.assertFalse(groups.summary(empty)['dirty'])
        with self.assertRaises(ValueError):
            groups.save('Main',empty,overwrite=True)
        groups.apply('Main',empty,popup)
        groups.save('Main',empty,overwrite=True)
        groups.apply('CH', empty, popup)
        self.assertEqual(popup.values['main_frequency_paths'], ['a'])
        groups = DictionaryGroups(database)
        groups.apply('Main', full, popup)
        self.assertEqual(database.execute('SELECT enabled FROM dictionaries').fetchone()[0], 0)
        self.assertEqual(popup.values['main_frequency_paths'], [])
        self.assertEqual(groups.load()['groups'], {'Main':empty, 'CH':full, 'Empty':empty})
        groups.rename('Main', 'JP')
        self.assertEqual(groups.summary()['names'], ['JP','CH','Empty'])
        self.assertEqual(groups.summary()['selected'], 'JP')
        with self.assertRaises(ValueError):
            groups.rename('CH', 'jp')
        self.assertTrue(groups.summary(full)['dirty'])
        groups.remove('Empty',full,popup)
        self.assertEqual(groups.load()['groups']['JP'],empty)
        groups.remove('JP',empty,popup)
        self.assertEqual(groups.summary()['selected'],'CH')
        self.assertEqual(database.execute('SELECT enabled FROM dictionaries').fetchone()[0],1)
        with self.assertRaises(ValueError):
            groups.remove('CH',full,popup)
        with self.assertRaises(ValueError):
            groups.apply('', empty, popup)

    def test_migrate_unnamed_setup_without_replacing_saved_presets(self):
        database = sqlite3.connect(':memory:')
        self.addCleanup(database.close)
        database.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)')
        groups = DictionaryGroups(database)
        full = {'catalog': [['a', True]], 'frequency': {'order':[], 'paths':[]},
                'pitch': {'order':[], 'paths':[]}}
        groups.store({'selected':'', 'groups':{'Main':full}})
        empty = dict(full,catalog=[['a',False]])
        groups.ensure_selected(empty)
        self.assertEqual(groups.summary(), {'names':['Main','Main 2'], 'selected':'Main 2'})
        self.assertEqual(groups.load()['groups']['Main'], full)
        groups.ensure_selected(empty)
        self.assertEqual(len(groups.summary()['names']), 2)

    def test_new_sources_are_first_but_opt_in_for_each_preset(self):
        database = sqlite3.connect(':memory:')
        self.addCleanup(database.close)
        database.execute('CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT)')
        groups = DictionaryGroups(database)
        saved = {'catalog': [['a', True], ['b', False]],
                 'frequency': {'order': ['a'], 'paths': ['a']},
                 'pitch': {'order': ['b'], 'paths': []}}
        groups.save('Study', saved)
        current = {'catalog': [['c', False], ['a', True], ['b', False]],
                   'frequency': {'order': ['c','a'], 'paths': ['a']},
                   'pitch': {'order': ['c','b'], 'paths': []}}
        self.assertEqual(groups.summary(), {'names': ['Study'], 'selected': 'Study'})
        self.assertFalse(groups.summary(current)['dirty'])
        current['catalog'][0][1] = True
        current['frequency']['paths'].insert(0,'c')
        current['pitch']['paths'].append('c')
        study = resolve_group(groups.load()['groups']['Study'],current)
        self.assertEqual(study['catalog'][0],['c',False])
        self.assertEqual(study['frequency']['order'],['c','a'])
        self.assertEqual(study['pitch']['order'],['c','b'])
        catalog = [dict(path=name,terms=True,id=i) for i,name in enumerate('abc',1)]
        self.assertEqual(lookup_sources(study,catalog),((1,), (('a',), ())))
        self.assertEqual(lookup_sources(current,catalog),((3,1), (('c','a'), ('c',))))
