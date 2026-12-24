import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from threading import Event
from unittest.mock import patch
import zipfile

import dictionary_downloads as dd
import yomitan_goldendict as reader


def archive(term):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w') as z:
        z.writestr('index.json', '{"title":"Demo"}')
        z.writestr('term_bank_1.json', json.dumps([[term, '', '', '', 0, ['ami']]]) if term else 'bad')
    return result.getvalue()


def response(data):
    stream = io.BytesIO(data)
    stream.headers = {'Content-Length': str(len(data))}
    return stream


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        local = patch.object(reader, 'DB_PATH', self.root / 'dict.sqlite')
        local.start()
        self.addCleanup(local.stop)

    def test_catalog_allows_only_supported_releases_and_languages(self):
        fake_github = {'tag_name':'2026-01-01','assets':[
            {'name':'JMdict_english.zip','size':123,'digest':'sha256:abc','browser_download_url':'https://bad.invalid/'},
            {'name':'another.zip','size':123}]}
        fake_wty = {'date':'2026-01-02','dicts':{
            'main':{'sources':{'ja':{'targets':{'ja':'12 MB','../en':'1 MB'}}}},
            'glossary':{'sources':{'fr':{'targets':{'en':'550 KB'}}}}}}
        with patch.object(dd, 'open_url', side_effect=[
                response(json.dumps(fake_github).encode()), OSError(), response(json.dumps(fake_wty).encode())]):
            items, errors = dd.catalog()
        self.assertEqual(errors, ['Jitendex'])
        self.assertEqual(set(items), {'JMdict_english','wty-ja-ja','wty-fr-en-gloss'})
        self.assertTrue(items['JMdict_english'].url.startswith('https://github.com/yomidevs/'))
        self.assertEqual(items['JMdict_english'].checksum,'sha256:abc')
        self.assertTrue(items['wty-fr-en-gloss'].url.endswith('/fr/en/wty-fr-en-gloss.zip'))

    def fetch(self, data, checksum='', cancelled=False):
        item = dd.Release('test','Test','JMdict','ja','en','1','1 MB','',checksum)
        event = Event()
        if cancelled:
            event.set()
        with patch.object(dd, 'open_url', return_value=response(data)):
            return dd.download(item,self.root,event,lambda _:None)

    def test_checks_and_cancellation_clean_up(self):
        with self.assertRaises(ValueError):
            self.fetch(archive('a'),'sha256:bad')
        with self.assertRaises(InterruptedError):
            self.fetch(archive('a'),cancelled=True)
        with self.assertRaises(zipfile.BadZipFile):
            self.fetch(b'bad')
        self.assertFalse(list(self.root.iterdir()))

    def test_managed_update_preserves_preferences_and_rolls_back_bad_data(self):
        dest = self.root / 'test.zip'

        def install(term, version):
            data = archive(term)
            tmp = self.fetch(data,'sha256:' + hashlib.sha256(data).hexdigest())
            importer = reader.Importer([tmp], destination=dest, revision=version)
            importer.run()
            self.assertFalse(tmp.exists())
            return importer.error

        self.assertFalse(install('friend','1'))
        db = reader.connect()
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT enabled FROM dictionaries').fetchone(), (0,))
        db.execute('UPDATE dictionaries SET sort_order=17,enabled=1')
        db.commit()
        self.assertFalse(install('pal','2'))
        good = dest.read_bytes()
        self.assertTrue(install(None,'3'))
        self.assertEqual(dest.read_bytes(),good)
        self.assertEqual(db.execute('SELECT term FROM entries').fetchall(),[('pal',)])
        self.assertEqual(db.execute('SELECT id,sort_order,enabled FROM dictionaries').fetchall(),[(1,17,1)])
        self.assertTrue(db.execute('SELECT stamp FROM dictionaries').fetchone()[0].endswith(':release:2'))
