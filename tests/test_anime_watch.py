import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from anime_watch import fetch_seconds, import_watch_time, read_stats_file, username
from reading_stats import ReadingStats
from stats_refresh import refresh_configured
from stats_settings import StatsSettings


class AnimeTimeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / 'stats.sqlite3'
        self.store = ReadingStats(self.db)
        self.addCleanup(self.store.db.close)

    def test_profile_names_and_destinations(self):
        self.assertEqual(username('anilist','https://anilist.co/user/a-b_2/'),'a-b_2')
        self.assertEqual(username('myanimelist','myanimelist.net/profile/Test'),'Test')
        for bad in ('http://other.test/profile/x', 'https://myanimelist.net@other.test/profile/a',
                    'https://myanimelist.net/profile/a/b', 'https://anilist.co/user/a/', 'a?b', ' ', '', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                username('myanimelist', bad)

    def test_public_mal_uses_anime_only(self):
        profile=b'''<div class="about">Days: 44</div>
                    <div class="stats manga"><div class="stat-score">Days: 9.9</div></div>
                    <div class="stats anime"><div class="other">Days: 13</div>
                    <div class="stat-score"><div><b>Days:</b> 1,200.5</div>Mean Score: 7</div></div>'''
        with patch('anime_watch.urlopen',return_value=io.BytesIO(profile)) as request:
            self.assertEqual(fetch_seconds('myanimelist','Test'), 1200.5*86400)
            self.assertEqual(request.call_args.args[0].full_url, 'https://myanimelist.net/profile/Test')
        with patch('anime_watch.urlopen',return_value=io.BytesIO(profile.split(b'stats anime')[0])):
            with self.assertRaises(ValueError):
                fetch_seconds('myanimelist','Test')

    def test_anilist_query_and_snapshot(self):
        raw = b'{"data":{"User":{"statistics":{"anime":{"minutesWatched":321},"manga":{"chaptersRead":9999}}}}}'
        with patch('anime_watch.urlopen',return_value=io.BytesIO(raw)) as request:
            self.assertEqual(fetch_seconds('anilist','Test'),321*60)
            api=request.call_args.args[0]
            self.assertEqual(api.full_url,'https://graphql.anilist.co')
            body=json.loads(api.data)
            self.assertEqual(body['variables'],{'name':'Test'})
            self.assertNotIn('manga',body['query'])
        path=self.root/'activity.json'
        path.write_bytes(raw)
        with patch('anime_watch.urlopen') as request:
            import_watch_time(self.store,'anilist',filename=path)
            self.assertEqual(self.store.summary()['anime_seconds'], 321*60)
            request.assert_not_called()

    def test_watch_time_changes_only_lifetime_totals(self):
        self.store.add_manual_entry(245,0,24,'Test reading')
        with self.store.db:
            self.store.db.execute("INSERT INTO anki_daily VALUES ('2026-01-01',15000,5)")
        before=self.store.summary()
        path=self.root/'mal.json'
        path.write_text('{"anime_statistics":{"num_days_watched":0.25}}')
        import_watch_time(self.store,'myanimelist',filename=path)
        with patch('anime_watch.fetch_seconds',side_effect=[100,125]):
            import_watch_time(self.store,'anilist',profile='Example')
            import_watch_time(self.store,'anilist',profile='Example')
        after=self.store.summary()
        self.assertEqual(after['seconds'],before['seconds']+21600+125)
        self.assertEqual(after['anime_seconds'],21725)
        self.assertEqual(len(after['anime_sources']),2)
        self.assertEqual(after['anime_sources']['myanimelist']['profile'],'')
        self.assertEqual(after['anime_sources']['anilist']['label'],'Example')
        for key in before.keys()-{'seconds','anime_seconds','anime_sources'}:
            self.assertEqual(after[key],before[key],key)
        self.store.set_preference('source_metrics',{'myanimelist':{'include_time':False}})
        self.assertEqual(self.store.summary()['seconds'],before['seconds']+125)
        self.assertFalse(self.store.summary()['anime_sources']['myanimelist']['included'])

    def test_bad_input_does_not_overwrite_last_success(self):
        with patch('anime_watch.fetch_seconds',return_value=123):
            import_watch_time(self.store,'anilist',profile='Saved')
        path=self.root/'bad.json'
        for bad in (b'{}',b'{',b'{"minutesWatched": null}',b'{"minutesWatched":-2}',b'{"minutesWatched":true}',
                    b'{"minutesWatched":1e500}',b'{"data":{"manga":{"minutesWatched":234}}}'):
            path.write_bytes(bad)
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                import_watch_time(self.store,'anilist',filename=path)
        with patch('anime_watch.urlopen',side_effect=URLError('offline')),self.assertRaises(ValueError):
            import_watch_time(self.store,'anilist',profile='Unreachable')
        with patch('anime_watch.urlopen',return_value=io.BytesIO(b'{"data":{"User":null}}')),self.assertRaises(ValueError):
            import_watch_time(self.store,'anilist',profile='Private')
        item=self.store.summary()['anime_sources']['anilist']
        self.assertEqual((item['seconds'],item['profile']),(123,'Saved'))

    def test_mal_xml_never_invents_durations_or_sends_files(self):
        path=self.root/'list.xml.gz'
        xml=b'<myanimelist><myinfo><user_name>Example</user_name><user_export_type>1</user_export_type></myinfo></myanimelist>'
        path.write_bytes(gzip.compress(xml))
        with patch('anime_watch.urlopen') as request:
            result=import_watch_time(self.store,'myanimelist',filename=path)
            self.assertEqual(result,{'suggestion':'Example'})
            self.assertEqual(self.store.summary()['anime_sources'],{})
            request.assert_not_called()
        for bad in (xml.replace(b'>1<',b'>2<'), b'<!DOCTYPE x>'+xml,b'not an export'):
            path.write_bytes(gzip.compress(bad))
            with self.assertRaises(ValueError):
                read_stats_file('myanimelist',path)

    def test_refresh_respects_switches_and_leaves_files_offline(self):
        config=StatsSettings(self.root)
        config.save({'mokuro_browser':{'enabled':False},'anki':{'enabled':False},'mokuro':{'enabled':False},
                     'anilist':{'enabled':False}})
        with patch('anime_watch.fetch_seconds',return_value=100):
            import_watch_time(self.store,'anilist',profile='Example')
        path=self.root/'test.json'
        path.write_text('{"data":{"anime":{"days_watched":1.5}}}')
        import_watch_time(self.store,'myanimelist',filename=path)
        with patch('anime_watch.fetch_seconds',return_value=200) as fetch:
            refresh_configured(self.db,config.values,self.root/'import-sources')
            fetch.assert_not_called()
            config.save({'anilist':{'enabled':True}})
            result=refresh_configured(self.db,config.values,self.root/'import-sources')
            fetch.assert_called_once_with('anilist','Example')
            self.assertIn('AniList updated',result)
        self.assertEqual(self.store.summary()['anime_seconds'],129800)
        self.assertEqual(StatsSettings(self.root).values['anilist'],{'enabled':True,'include_time':True})
