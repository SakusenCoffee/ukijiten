"""Dexie collection export fixtures, including Typeson-wrapped rows and media."""
import base64
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from yomitan_collection import convert, preview


def write_collection(path):
    png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lK0AAAAASUVORK5CYII='
    def wrap(value):
        return {'$':[1,value],'$types':{'$':{'':'arrayNonindexKeys'}}}

    dictionaries = [wrap(dict(title=title, revision='1.0', version=3))
                    for title in ('国語', 'English', 'Frequency', 'Pitch', 'Kanji')]
    dictionaries.append(wrap(dict(title='Partial', importing=True)))
    term = dict(expression='玉ねぎ', reading='たまねぎ', glossary=['野菜'], dictionary='国語')
    media = dict(dictionary='国語', path='images/onion.png', content=png)
    tables = {
        'terms':[term, dict(term, dictionary='English', glossary=['onion'])],
        'tagMeta':[wrap(dict(dictionary='国語', name='food', category='pos', order=1))],
        'dictionaries':dictionaries,
        'kanji':[[1,dict(dictionary='Kanji',character='玉',meanings=['ball'])]],
        'termMeta':[wrap(dict(dictionary='Frequency',expression='玉ねぎ',mode='freq',data=42)),
                    wrap(dict(dictionary='Pitch',expression='玉ねぎ',mode='pitch',
                              data={'reading':'たまねぎ','pitches':[{'position':3}]}))],
        'kanjiMeta':[[1,dict(dictionary='Kanji', character='玉', mode='freq', data=1)]],
        'media':[wrap(media),wrap(dict(media,path='../bad.png')),wrap(dict(media,path='bad.jpg',content='!'))]
    }
    data = [dict(tableName=name,inbound=name=='terms',rows=rows) for name,rows in tables.items()]
    path.write_text(json.dumps(dict(formatName='dexie',formatVersion=1,
                    data={'databaseName':'dictionaries','databaseVersion':64,'data':data}),
                    ensure_ascii=False), encoding='utf-8')
    return base64.b64decode(png)


class CollectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root/'collection.json'
        self.media = write_collection(self.path)

    def test_preview_and_selection_stream_through_split_records(self):
        with patch('yomitan_collection.CHUNK', 51):
            names = preview(self.path)
            self.assertEqual(list(names),['国語','English','Frequency','Pitch','Kanji'])
            del names['English']
            archives, skipped = convert(self.path, names, self.root, Event(), lambda message: None)
        self.assertEqual(set(archives), set(names))
        self.assertEqual(skipped,2)
        with ZipFile(archives['国語']) as z:
            self.assertEqual(z.read('images/onion.png'), self.media)
            self.assertEqual(json.loads(z.read('index.json'))['title'], '国語')
            self.assertEqual(json.loads(z.read('term_bank_1.json'))[0][5], ['野菜'])
            self.assertEqual(json.loads(z.read('tag_bank_1.json'))[0][0],'food')
        with ZipFile(archives['Kanji']) as z:
            self.assertEqual(json.loads(z.read('kanji_bank_1.json'))[0][4],['ball'])
            self.assertIn('kanji_meta_bank_1.json',z.namelist())
        with ZipFile(archives['Pitch']) as z:
            self.assertEqual(json.loads(z.read('term_meta_bank_1.json'))[0][2]['pitches'],[{'position':3}])

    def test_cancel_and_wrong_files(self):
        stop = Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            preview(self.path,stop)
        with self.assertRaises(InterruptedError):
            convert(self.path,{'国語':'1'},self.root,stop,lambda message:None)
        self.path.write_text('{"profiles":[]}')
        with self.assertRaises(ValueError):
            preview(self.path)
        write_collection(self.path)
        self.path.write_bytes(self.path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            convert(self.path,{'国語':'1'},self.root,Event(),lambda message:None)

    def test_catalog_must_match_selection(self):
        with self.assertRaisesRegex(ValueError,'changed'):
            convert(self.path, {'Missing':'2'}, self.root, Event(), lambda message:None)
