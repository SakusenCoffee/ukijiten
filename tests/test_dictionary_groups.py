import sqlite3
import unittest

from dictionary_groups import DictionaryGroups, lookup_sources, resolve_group


class DictionaryGroupTests(unittest.TestCase):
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
        self.assertFalse(groups.summary(current)['changed'])
        current['catalog'][0][1] = True
        current['frequency']['paths'].insert(0,'c')
        current['pitch']['paths'].append('c')
        self.assertTrue(groups.summary(current)['changed'])
        study = resolve_group(groups.load()['groups']['Study'],current)
        self.assertEqual(study['catalog'][0],['c',False])
        self.assertEqual(study['frequency']['order'],['c','a'])
        self.assertEqual(study['pitch']['order'],['c','b'])
        catalog = [dict(path=name,terms=True,id=i) for i,name in enumerate('abc',1)]
        self.assertEqual(lookup_sources(study,catalog),((1,), (('a',), ())))
        self.assertEqual(lookup_sources(current,catalog),((3,1), (('c','a'), ('c',))))
