"""Explicit imports of anime watch time. No titles, reading days or manga data are stored."""
import gzip
from html.parser import HTMLParser
import json
from math import isfinite
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree.ElementTree import ParseError, XMLPullParser


SERVICES = {'myanimelist': 'MyAnimeList', 'anilist': 'AniList'}
PROFILE = {'myanimelist': ('myanimelist.net', 'profile'), 'anilist': ('anilist.co', 'user')}
MAX_FILE = 8 * 1024 * 1024
MAX_RESPONSE = 2 * 1024 * 1024


def username(service, value):
    """Accept a handle or profile link, but never request an arbitrary supplied URL."""
    if service not in SERVICES or not isinstance(value, str):
        raise ValueError('Choose an anime service and enter a username.')
    name = value.strip()
    if '/' in name:
        domain, prefix = PROFILE[service]
        url = urlsplit(name if '://' in name else 'https://' + name)
        parts = url.path.strip('/').split('/')
        if (url.scheme not in ('http', 'https') or url.netloc.lower() not in (domain, 'www.' + domain)
                or len(parts) != 2 or parts[0] != prefix):
            raise ValueError('Enter a ' + SERVICES[service] + ' username or profile URL.')
        name = parts[1]
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', name):
        raise ValueError('Enter a valid ' + SERVICES[service] + ' username.')
    return name


def seconds(value, unit):
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('No anime watch time found.') from None
    if isinstance(value, bool) or not isfinite(amount) or not 0 <= amount <= 36600 * 86400 / unit:
        raise ValueError('Invalid anime watch time.')
    return round(amount * unit)


class _AnimeDays(HTMLParser):
    """Read the public profile's Anime Stats box, never the Manga or About boxes."""
    def __init__(self):
        super().__init__()
        self.depth = self.section = self.score = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag != 'div':
            return
        self.depth += 1
        classes = set((dict(attrs).get('class') or '').split())
        if {'stats', 'anime'} <= classes:
            self.section = self.depth
        elif self.section and 'stat-score' in classes:
            self.score = self.depth

    def handle_endtag(self, tag):
        if tag != 'div':
            return
        if self.depth == self.score:
            self.score = 0
        if self.depth == self.section:
            self.section = 0
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.score:
            self.parts.append(data.strip())

    def read(self, raw):
        self.feed(raw.decode('utf-8', 'replace'))
        self.close()
        match = re.search(r'\bDays:\s*(\d+(?:,\d{3})*(?:\.\d+)?)\b', ' '.join(self.parts))
        if not match:
            raise ValueError('No public Anime Stats found. Check the profile or import a stats file.')
        return seconds(match.group(1).replace(',', ''), 86400)


def json_seconds(service, data):
    if not isinstance(data, dict) or data.get('errors'):
        raise ValueError('No anime statistics found. Check the profile or statistics file.')
    # Accept the service responses with or without the outer API wrapper.
    data = data.get('data', data)
    paths = {
        'anilist': [('User', 'statistics', 'anime', 'minutesWatched'),
                    ('Viewer', 'statistics', 'anime', 'minutesWatched'),
                    ('statistics', 'anime', 'minutesWatched'), ('anime', 'minutesWatched'),
                    ('minutesWatched',)],
        'myanimelist': [('anime_statistics', 'num_days_watched'), ('anime', 'days_watched'),
                        ('num_days_watched',), ('days_watched',)],
    }
    for path in paths[service]:
        node = data
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        if node is not None:
            return seconds(node, 60 if service == 'anilist' else 86400)
    raise ValueError('No anime watch time found in the ' + SERVICES[service] + ' statistics.')


def fetch_seconds(service, name):
    name = username(service, name)
    headers = {'User-Agent': 'Ukijiten/1.0'}
    if service == 'anilist':
        query = 'query ($name: String!) { User(name: $name) { statistics { anime { minutesWatched } } } }'
        body = json.dumps({'query': query, 'variables': {'name': name}}).encode()
        request = Request('https://graphql.anilist.co', data=body,
                          headers={**headers, 'Content-Type': 'application/json', 'Accept': 'application/json'})
    else:
        request = Request('https://myanimelist.net/profile/' + name, headers=headers)
    try:
        with urlopen(request, timeout=12) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except HTTPError as exc:
        exc.close()
        if exc.code == 429:
            raise ValueError('Too many requests. Try again later.') from None
        if exc.code in (401, 403, 404):
            raise ValueError('Profile unavailable. Check the username and profile visibility.') from None
        raise ValueError(SERVICES[service] + ' is unavailable. Try again later.') from None
    except (URLError, OSError):
        raise ValueError('Could not reach ' + SERVICES[service] + '. Check the connection.') from None
    if len(raw) > MAX_RESPONSE:
        raise ValueError('Profile response too large.')
    if service == 'myanimelist':
        return _AnimeDays().read(raw)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError('Unexpected response from AniList.') from None
    return json_seconds(service, data)


def read_stats_file(service, filename):
    """Local files never initiate a network request.

    Standard MAL XML has episode counts but no runtimes. Only read the account
    header so the user can choose whether to fetch the actual profile total.
    """
    path = Path(filename)
    if path.suffix.lower() == '.json':
        with path.open('rb') as stream:
            raw = stream.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError('Choose a statistics JSON file of at most 8 MB.')
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError('Choose a valid statistics JSON file.') from None
        return {'seconds': json_seconds(service, data), 'label': path.name}
    opener = gzip.open if path.suffix.lower() == '.gz' else open
    try:
        with opener(path, 'rb') as stream:
            header = stream.read(65536)
        if b'\0' in header or b'<!DOCTYPE' in header.upper() or b'<!ENTITY' in header.upper():
            raise ValueError('Unsupported export format.')
        parser = XMLPullParser(events=['end'])
        parser.feed(header)
        for _, element in parser.read_events():
            if element.tag != 'myinfo':
                continue
            if element.find('user_total_manga') is not None or element.findtext('user_export_type') == '2':
                raise ValueError('Choose an anime export. Manga time is excluded.')
            return {'suggestion': username(service, element.findtext('user_name', ''))}
    except (EOFError, gzip.BadGzipFile, ParseError):
        pass
    raise ValueError('Choose an anime list XML or statistics JSON file.')


def import_watch_time(store, service, *, profile=None, filename=None):
    if service not in SERVICES:
        raise ValueError('Unknown anime service.')
    if filename:
        item = read_stats_file(service, filename)
        if 'suggestion' in item:
            return item
        handle = ''
    else:
        handle = username(service, profile)
        item = {'label': handle, 'seconds': fetch_seconds(service, handle)}
    # One lifetime snapshot per tracker. Only replace a previous successful
    # import after the whole response has been validated.
    with store.db:
        store.db.execute('''INSERT OR REPLACE INTO anime_watch_time
                            (service, profile, label, seconds, updated) VALUES (?, ?, ?, ?, ?)''',
                         (service, handle, item['label'], item['seconds'], int(time.time())))
    return item
