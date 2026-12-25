"""Game profiles and metadata for Screen OCR."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from difflib import SequenceMatcher
from html import unescape
import io
import json
from app_paths import gsm_directory
from pathlib import Path
import re
import sqlite3
from time import time
import unicodedata
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, Signal
from history_import import gsm_game_library
from reading_history import day_expression, delete_history
from reading_stats import gsm_line_key


def game_key(title):
    return ''.join(char for char in unicodedata.normalize('NFKC', title).casefold() if char.isalnum())


def profile_source(identifier):
    return f'Screen OCR · {identifier}' if identifier else 'Screen OCR'


def get_json(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data=data, headers={'Content-Type': 'application/json', 'User-Agent': 'Ukijiten'})
    with urlopen(request, timeout=6) as response:
        return json.loads(response.read(3_000_000))


def jiten_games(query):
    url = 'https://api.jiten.moe/api/media-deck/get-media-decks?' + urlencode({'titleFilter': query})
    for item in get_json(url).get('data', []):
        if item.get('mediaType') not in (6, 7):
            continue
        title = item.get('originalTitle') or item.get('englishTitle')
        if title:
            yield dict(title=title, aliases=[item.get('englishTitle'), item.get('romajiTitle'), *(item.get('aliases') or [])],
                       description=item.get('description') or '', cover=item.get('coverName') or '',
                       release=str(item.get('releaseDate') or '')[:10], provider='Jiten',
                       url=f"https://jiten.moe/decks/media/{item['deckId']}")


def vndb_games(query, identifier=''):
    response = get_json('https://api.vndb.org/kana/vn', {
        'filters': ['id', '=', identifier] if identifier else ['search', '=', query],
        'fields': 'title,alttitle,titles{title,latin},description,image.url,released,developers.name',
        'sort': 'id' if identifier else 'searchrank', 'results': 1 if identifier else 12,
    })
    for item in response.get('results', []):
        aliases = [item.get('alttitle'), *(name for title in item.get('titles', []) for name in (title['title'], title['latin']))]
        yield dict(title=item['title'], aliases=aliases, description=game_description(item.get('description') or ''),
                   cover=(item.get('image') or {}).get('url') or '', release=item.get('released') or '',
                   developer=', '.join(producer['name'] for producer in item.get('developers', [])),
                   provider='VNDB', url='https://vndb.org/' + item['id'])


def steam_games(query):
    url = 'https://store.steampowered.com/api/storesearch/?' + urlencode({'term': query, 'l': 'english', 'cc': 'us'})
    for item in get_json(url).get('items', []):
        title = item['name']
        if item.get('type') != 'app' or re.search(r'\b(demo|soundtrack|artbook|upgrade|dlc)\b', title, re.I):
            continue
        app_id = int(item['id'])
        yield dict(title=title, aliases=[], description='', release='', provider='Steam',
                   url=f'https://store.steampowered.com/app/{app_id}/',
                   cover=f'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{app_id}/library_600x900.jpg',
                   fallback_cover=item.get('tiny_image') or '')

def steam_details(url):
    link = urlsplit(url)
    match = re.fullmatch(r'/app/(\d+)/?', link.path)
    if link.hostname != 'store.steampowered.com' or not match:
        raise ValueError('Invalid Steam game.')
    app_id = match[1]
    response = get_json('https://store.steampowered.com/api/appdetails?'+urlencode({'appids': app_id, 'l': 'english'}))
    data = response.get(app_id, {}).get('data') or {}
    return {'description': game_description(data.get('short_description') or ''),
            'release': (data.get('release_date') or {}).get('date', '')}


def game_queries(title):
    simpler = re.sub(r'\s*(?:\([^)]*\)|\[[^\]]*\]|[:：].+)$', '', title).strip()
    cleaned = re.sub(r'\b(?:Console Arcs|Complete Edition|Definitive Edition)\b$', '', simpler, flags=re.I).strip()
    return list(dict.fromkeys(query for query in (title, simpler, cleaned) if len(query) >= 2))


def game_names(candidate):
    return [name for name in [candidate['title'], *candidate.get('aliases', [])] if isinstance(name, str)]


def obs_profile_names(source, title):
    generic = r'(?:scene|scène|シーン|untitled|gsm(?: helper)?|(?:game|window|display|screen) capture|(?:画面|スクリーン|ウィンドウ)キャプチャ)(?:\s*[-#]?\s*\d+|\s*\([^)]*\))?'
    return list(dict.fromkeys(name.strip() for name in (source, title)
                              if game_key(name) and not re.fullmatch(generic, name.strip(), re.I)))


def obs_profile_score(query, title):
    score = max(loose_title_score(query, title), loose_title_score(title, query))
    if score:
        return score
    left, right = game_key(query), game_key(title)
    if min(len(left), len(right)) < 7 or re.findall(r'\d+|\b[ivx]+\b', query.casefold()) != re.findall(r'\d+|\b[ivx]+\b', title.casefold()):
        return 0
    similarity = SequenceMatcher(None, left, right, autojunk=False).ratio()
    return similarity if similarity >= 0.9 else 0


def game_description(text):
    text = re.sub(r'\[spoiler\].*?\[/spoiler\]', '', text, flags=re.I | re.S)
    text = re.sub(r'\[/?(?:url|quote|i|b|u|code)(?:=[^\]]*)?\]', '', text, flags=re.I)
    return unescape(re.sub(r'<[^>]+>', '', text)).strip()[:6000]


GAME_SEARCH_SOURCES = {'library': 'Game library', 'jiten': 'Jiten', 'vndb': 'VNDB', 'steam': 'Steam'}


def selected_game_sources(values):
    if not isinstance(values, list):
        return list(GAME_SEARCH_SOURCES)
    return [source for source in GAME_SEARCH_SOURCES if source in values]


def find_games(query, sources=None):
    candidates = []
    failures = 0
    enabled = selected_game_sources(sources)
    providers = [provider for name, provider in (('jiten', jiten_games), ('vndb', vndb_games), ('steam', steam_games))
                 if name in enabled]
    for provider in providers:
        try:
            for term in game_queries(query):
                found = list(provider(term))
                if found:
                    candidates.extend(found)
                    break
        except (OSError, ValueError, KeyError, TypeError):
            failures += 1
    if providers and failures == len(providers):
        raise ValueError('The game databases could not be reached.')
    key = game_key(query)
    for candidate in candidates:
        candidate['exact'] = any(game_key(name) == key for name in game_names(candidate))
        candidate['description'] = game_description(candidate['description'])
    return sorted(candidates, key=lambda item: not item['exact'])[:20]


def cover_image(url='', path=''):
    if path:
        with open(path, 'rb') as stream:
            data = stream.read(12_000_001)
    else:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Cover URLs must use HTTPS.')
        with urlopen(Request(url, headers={'User-Agent': 'Ukijiten'}), timeout=8) as response:
            data = response.read(12_000_001)
    return resize_game_image(data, (480, 640))


def resize_game_image(data, size):
    if len(data) > 12_000_000:
        raise ValueError('Cover images must be smaller than 12 MB.')
    with Image.open(io.BytesIO(data)) as original:
        if original.width * original.height > 20_000_000:
            raise ValueError('Cover image is too large.')
        image = ImageOps.exif_transpose(original).convert('RGB')
        image.thumbnail(size)
        buffer = io.BytesIO()
        image.save(buffer, 'JPEG', quality=86)
        return buffer.getvalue()


def jpeg_url(data):
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode()


def gsm_database_path(path):
    return Path(path).expanduser() if path else gsm_directory() / 'gsm.db'


def gsm_gallery(path, include_images=True):
    if path is False:  # A new learning profile has no implicit GSM history.
        return []
    database = gsm_database_path(path)
    if not database.is_file():
        if path:
            raise ValueError('The GSM database could not be found.')
        return []
    games = gsm_game_library(database, include_images=include_images)
    if not include_images:
        return games
    for game in games:
        image = game['image']
        game['image'] = ''
        if image.startswith(('data:image/png;base64,', 'data:image/jpeg;base64,', 'data:image/webp;base64,')):
            try:
                game['image'] = jpeg_url(resize_game_image(base64.b64decode(image.split(',', 1)[1]), (176, 248)))
            except (OSError, ValueError, Image.DecompressionBombError):
                pass
    return games


def lookup_game_details(title, aliases, identifier, *, prefer_exact=False):
    names = [name for name in [title, *aliases] if isinstance(name, str) and name.strip()]
    keys = {game_key(name) for name in names}
    queries = list(dict.fromkeys(query for name in names[:4] for query in game_queries(name)))[:4]
    exact = {}
    loose = {}
    for provider in (vndb_games, jiten_games, steam_games):
        try:
            for query in queries:
                results = provider(query, identifier) if provider is vndb_games else provider(query)
                for result in results:
                    if (identifier and provider is vndb_games) or any(game_key(name) in keys for name in game_names(result)):
                        if result.get('cover'):
                            return result
                        exact = exact or result
                    elif result.get('cover'):
                        score = max((loose_title_score(name, candidate) for name in names for candidate in game_names(result)), default=0)
                        if score:
                            loose.setdefault(result['url'], (score, result))
                if identifier and provider is vndb_games:
                    break
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if prefer_exact and exact:
        return exact
    # Overlapping aliases may describe the same title in different languages.
    best = max((score for score,_ in loose.values()), default=0)
    candidates = [candidate for score,candidate in loose.values() if score == best]
    corroborated = [candidate for candidate in candidates if any(
        other['provider'] != candidate['provider'] and
        set(map(game_key,game_names(candidate))).intersection(map(game_key,game_names(other)))
        for other in candidates)]
    candidates = corroborated or candidates
    titles = [set(map(game_key,game_names(candidate))) for candidate in candidates]
    if titles and set.intersection(*titles):
        return candidates[0]
    return exact


def loose_title_score(query, title):
    if len(query) < 6:
        return 0
    if re.fullmatch(re.escape(query)+r'\s+\d{2,4}', title, re.I):
        return 3
    words = re.findall(r'\w+', query.casefold())
    candidate = re.findall(r'\w+', title.casefold())
    if len(words) >= 3 and len(candidate) > len(words) and candidate[0] == words[0] and candidate[-len(words)+1:] == words[1:]:
        return 2
    return int(bool(re.fullmatch(re.escape(query)+r'\s*[:：].+', title, re.I)))


def combine_gsm_games(games):
    if not games:
        return {}
    days = {}
    for game in games:
        for day in game['days']:
            total = days.setdefault(day['day'], {'day': day['day'], 'characters': 0, 'seconds': None})
            total['characters'] += day['characters']
            if day['seconds'] is not None:
                total['seconds'] = (total['seconds'] or 0) + day['seconds']
    return {**games[0], 'ids': [game['id'] for game in games],
            'aliases': list(dict.fromkeys(alias for game in games for alias in game['aliases'])),
            'image': next((game['image'] for game in games if game['image']), ''),
            'days': [days[day] for day in sorted(days, reverse=True)]}


class CaptureGames(QObject):
    changed = Signal(str)
    reply = Signal(str)
    completed = Signal(object)
    stats_deleted = Signal()
    note_requested = Signal(object)

    def __init__(self, directory, store, ocr, parent=None):
        super().__init__(parent)
        self.directory = Path(directory) / 'capture-covers'
        self.store = store
        self.ocr = ocr
        saved = store.preference('capture_games', {})
        self.profiles = saved.get('profiles', {})
        self.choice = saved.get('choice', 'auto')
        self.active = self.choice if self.choice in self.profiles else ''
        self.detected = ''
        self.library_details = {}
        self.gsm_profiles = {}
        self.gsm_profile_request = 0
        self.gsm_profile_path = None
        self.gsm_profile_loading = False
        self.obs_detection = None
        self.obs_lookup = None
        self.metadata_cache = store.preference('capture_game_metadata', {})
        self.search_sources = selected_game_sources(store.preference('capture_game_search_sources', None))
        self.checked_profile_covers = set()
        self.hidden_gsm = set(store.preference('capture_hidden_gsm', []))
        self.pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix='capture-game')
        self.closed = False
        self.completed.connect(lambda call: None if self.closed else call())
        self.ocr.set_game_source(profile_source(self.active))

    def close(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)

    def snapshot(self):
        profile = self.profiles.get(self.active, {}).copy()
        if profile:
            profile['image'] = self.profile_image(self.active) or self.cached_cover(
                self.active, [game['id'] for game in self.profile_gsm(profile)] or profile.get('gsm_ids', []))
        names = {value for item in self.profiles.values()
                 for value in (item.get('match'), game_key(item['title'])) if value}
        profiles = [{'id': key, 'title': item['title']} for key, item in self.profiles.items()]
        profiles.extend({'id': key, 'title': game['title']} for key, game in self.gsm_profiles.items()
                        if game['id'] not in self.hidden_gsm and
                        not names.intersection(game_key(name) for name in [game['title'], *game['aliases']] if name))
        return {
            'choice': self.choice, 'active': self.active, 'detected': self.detected, 'profile': profile,
            'profiles': sorted(profiles, key=lambda item: item['title'].casefold()),
            'source': profile_source(self.active),
            'reports': self.profile_reports(),
            'game_search_sources': GAME_SEARCH_SOURCES, 'enabled_game_search_sources': self.search_sources,
        }

    def profile_reports(self):
        profile = self.profiles.get(self.active)
        if not profile:
            return []
        days = self.local_history(profile_source(self.active))
        reports = [{'name': 'Ukijiten', 'days': days.get(profile_source(self.active), [])}]
        gsm = combine_gsm_games(self.profile_gsm(profile))
        if gsm:
            reports.append({'name': 'GSM', 'days': gsm['days']})
        return [report for report in reports if report['days']]

    def local_history(self, source=None):
        day_sql = day_expression(self.store)
        condition, parameters = ('source=?', (source,)) if source else ("source LIKE 'Screen OCR · %'", ())
        rows = self.store.db.execute(f'''SELECT source, {day_sql}, SUM(characters), SUM(seconds) FROM readings r
            WHERE {condition} AND (characters > 0 OR seconds > 0) GROUP BY 1, 2 ORDER BY 2 DESC''', parameters)
        by_source = {}
        for name, day, characters, seconds in rows:
            by_source.setdefault(name, []).append({'day': day, 'characters': characters, 'seconds': seconds})
        return by_source

    def linked_gsm(self, profile, games):
        linked = [game for game in games if game['id'] in profile.get('gsm_ids', [])]
        if linked:
            return linked
        keys = {profile.get('match'), game_key(profile['title']), *profile.get('match_aliases', [])}
        match = next((game for game in games if any(alias and game_key(alias) in keys for alias in game['aliases'])), None)
        return [match] if match else []

    def profile_gsm(self, profile):
        return self.linked_gsm(profile, [game for game in self.gsm_profiles.values()
                                         if game['id'] not in self.hidden_gsm])

    def image_path(self, identifier):
        return self.directory / (identifier + '.jpg')

    def profile_image(self, identifier, size=None):
        try:
            image = self.image_path(identifier).read_bytes()
            return jpeg_url(resize_game_image(image, size) if size else image)
        except (OSError, ValueError, Image.DecompressionBombError):
            return ''

    def cached_cover(self, identifier, gsm_ids=()):
        for prefix in (identifier + ':', *(f'gsm:{key}:' for key in gsm_ids)):
            for key, cached in reversed(self.metadata_cache.items()):
                if key.startswith(prefix) and (image := cached.get('info', {}).get('image')):
                    return image
        return ''

    def ensure_profile_cover(self):
        identifier = self.active
        profile = self.profiles.get(identifier)
        if not profile or identifier in self.checked_profile_covers or self.image_path(identifier).is_file():
            return
        linked = self.profile_gsm(profile)
        if not linked or self.cached_cover(identifier, [game['id'] for game in linked]):
            return
        self.checked_profile_covers.add(identifier)
        path = self.gsm_profile_path
        gsm_ids = {game['id'] for game in linked}

        def copy_cover():
            return next((game['image'] for game in gsm_gallery(path)
                         if game['id'] in gsm_ids and game['image']), '')

        def loaded(image, error):
            if not error and image and self.profiles.get(identifier) is profile and not self.image_path(identifier).is_file():
                self.directory.mkdir(parents=True, exist_ok=True)
                self.image_path(identifier).write_bytes(base64.b64decode(image.split(',', 1)[1]))
                if identifier == self.active:
                    self.notify()

        self.background(copy_cover, loaded)

    def metadata_identity(self, identifier):
        gsm = self.library_details[identifier]
        profile = self.profiles.get(identifier, {})
        title = profile.get('title') or gsm['title']
        vndb = next((match.group() for value in (gsm.get('vndb_id'), profile.get('url'))
                     if (match := re.search(r'\bv\d+\b', value or ''))), '')
        return title, vndb, f'{identifier}:{game_key(title)}:{vndb}'

    def library(self, gsm_games, *, summaries=False):
        gsm_games = [game for game in gsm_games if game['id'] not in self.hidden_gsm]
        by_source = self.local_history()
        games = []
        details = {}
        for identifier, profile in self.profiles.items():
            linked = self.linked_gsm(profile, gsm_games)
            match = combine_gsm_games(linked)
            reports = [{'name': 'Ukijiten', 'days': by_source.get(profile_source(identifier), [])}]
            image = '' if summaries else self.profile_image(identifier, (176, 248))
            if match:
                for item in linked:
                    gsm_games.remove(item)
                image = image or match['image']
                reports.append({'name': 'GSM', 'days': match['days']})
            games.append({'id': identifier, 'title': profile['title'], 'image': image,
                          'aliases': match.get('aliases', []) or profile.get('match_aliases', []),
                          'local_id': identifier, 'reports': reports})
            details[identifier] = match or {}
        for game in gsm_games:
            games.append({'id': 'gsm:' + game['id'], 'title': game['title'], 'image': game['image'],
                          'aliases': game['aliases'],
                          'reports': [{'name': 'GSM', 'days': game['days']}]})
            details['gsm:' + game['id']] = game
        # Profile needs only activity. A request from a split pane
        # must not disturb the open Games editor or load covers and metadata.
        if not summaries:
            self.library_details = details
            for game in games:
                if not game['image']:
                    linked = details[game['id']]
                    game['image'] = self.cached_cover(game['id'], linked.get('ids', []))
        games.sort(key=lambda game: game['title'].casefold())
        return sorted(games, key=lambda game: max((report['days'][0]['day'] for report in game['reports']
                                                   if report['days']), default=''), reverse=True)

    def game_details(self, identifier, token, needs_cover):
        gsm = self.library_details[identifier]
        profile = self.profiles.get(identifier, {})
        title, vndb, key = self.metadata_identity(identifier)
        aliases = gsm.get('aliases', [])
        cached = self.metadata_cache.get(key, {})
        saved_image = self.cached_cover(identifier, gsm.get('ids', []))

        def deliver(metadata):
            fallback = {'description': game_description(gsm.get('description', '')), 'release': gsm.get('release', '')}
            info = {**fallback, **{field: value for field, value in (metadata or {}).items() if value}}
            fields = ('description', 'release', 'developer', 'url', 'provider', 'cover')
            for field in fields if profile.get('manual_metadata') else fields[:3] + ('cover',):
                if profile.get('manual_metadata') or profile.get(field):
                    info[field] = profile.get(field, '')
            if profile.get('url') and profile.get('provider') and not info.get('url') and not profile.get('manual_metadata'):
                info.update(url=profile['url'], provider=profile['provider'])
            if saved_image and not info.get('image'):
                info['image'] = saved_image
            self.respond(token, info=info)

        if profile.get('manual_metadata') and not needs_cover:
            deliver({})
            return

        saved = cached.get('info') or {}
        lifetime = 1800 if not saved or (needs_cover and not saved.get('image')) else 604800
        fresh = cached.get('version') == 3 and time() - cached.get('at', 0) < lifetime
        if fresh and (not needs_cover or saved_image or 'image' in cached['info']):
            deliver(cached['info'])
            return

        def load():
            info = dict(cached['info']) if fresh else lookup_game_details(title, aliases, vndb)
            if saved_image:
                info['image'] = saved_image
            elif needs_cover:
                info['image'] = ''
                for cover in (info.get('cover'), info.get('fallback_cover')):
                    if cover:
                        try:
                            info['image'] = jpeg_url(cover_image(cover))
                            info['cover'] = cover
                            break
                        except (OSError, ValueError, Image.DecompressionBombError):
                            continue
            return info

        def loaded(metadata, error):
            if not error:
                self.metadata_cache[key] = {'at': time(), 'info': metadata, 'version': 3}
                self.store.set_preference('capture_game_metadata', self.metadata_cache)
                if self.active == identifier and metadata.get('image') and not saved_image:
                    self.notify()
            deliver(metadata)

        self.background(load, loaded)

    def game_words(self, identifier, offset=0):
        source = profile_source(identifier)
        cursor = self.store.db.execute('''SELECT note_id, term, reading, sentence, captured FROM ocr_mined_words
            WHERE source=? ORDER BY captured DESC, note_id DESC LIMIT 40 OFFSET ?''', (source, offset))
        words = [dict(zip(('note', 'term', 'reading', 'sentence', 'at'), row)) for row in cursor]
        cutoff = self.store.day_cutoff_hour()
        days = dict(self.store.db.execute('''SELECT date(captured,'unixepoch','localtime',?), COUNT(*)
            FROM ocr_mined_words WHERE source=? GROUP BY 1 ORDER BY 1''', (f'-{cutoff} hours', source)))
        return {'words': words, 'word_days': days}

    def notify(self):
        self.ensure_profile_cover()
        self.changed.emit(json.dumps(self.snapshot(), ensure_ascii=False))

    def save(self):
        self.store.save_capture_games(self.profiles, self.choice)
        self.notify()

    def activate(self, identifier, *, manual=False):
        self.active = identifier
        self.ocr.set_game_source(profile_source(identifier), manual=manual)

    def detected_title(self, title, gsm_path=''):
        source = self.ocr.settings['obs_source'] if self.ocr.settings['source'] == 'obs' else ''
        if source:
            detection = (source, title)
            if detection == self.obs_detection:
                return
            self.obs_detection = detection
            self.detected = next(iter(obs_profile_names(source, title)), '')
            if self.gsm_profile_path != gsm_path:
                self.load_gsm_profiles(gsm_path)
            if not self.gsm_profile_loading:
                self.match_obs_profile()
            return
        self.obs_detection = None
        if self.detected == title:
            return
        self.detected = title
        if self.choice == 'auto':
            self.use_detected()
        else:
            self.notify()

    def find_obs_profile(self, names, loose=False):
        gsm = [game for game in self.gsm_profiles.values() if game['id'] not in self.hidden_gsm]
        claimed = set()
        candidates = {}
        for identifier, profile in self.profiles.items():
            linked = self.linked_gsm(profile, gsm)
            claimed.update(game['id'] for game in linked)
            candidates[identifier] = [profile['title'], profile.get('match', ''), *profile.get('match_aliases', []),
                                      *(alias for game in linked for alias in game_names(game))]
        candidates.update(('gsm:' + game['id'], game_names(game)) for game in gsm if game['id'] not in claimed)
        for name in names:
            key = game_key(name)
            matches = [identifier for identifier, aliases in candidates.items()
                       if key in map(game_key, aliases)]
            if self.active in matches:
                return self.active
            if len(matches) == 1:
                return matches[0]
        if loose:
            scores = {identifier: max((obs_profile_score(name, alias) for name in names for alias in aliases), default=0)
                      for identifier, aliases in candidates.items()}
            best = max(scores.values(), default=0)
            matches = [identifier for identifier, score in scores.items() if score > 0 and best - score < 0.05]
            if len(matches) == 1:
                return matches[0]
        return ''

    def apply_obs_profile(self, identifier):
        if identifier in self.gsm_profiles:
            self.select_gsm_profile(identifier, manual=False)
        elif self.active != identifier:
            self.activate(identifier)
            self.save()
        else:
            self.notify()

    def match_obs_profile(self):
        detection = self.obs_detection
        if (self.choice != 'auto' or not detection or self.ocr.settings['source'] != 'obs'
                or self.ocr.settings['obs_source'] != detection[0]):
            self.notify()
            return
        names = obs_profile_names(*detection)
        if not names:
            self.notify()
            return
        matched = self.find_obs_profile(names, loose=True)
        self.apply_obs_profile(matched)
        if matched or self.obs_lookup is detection:
            return
        self.obs_lookup = detection

        def resolved(info, error):
            if self.obs_lookup is detection:
                self.obs_lookup = None
            if (not info or error or self.obs_detection is not detection or self.choice != 'auto' or self.active
                    or self.ocr.settings['source'] != 'obs' or self.ocr.settings['obs_source'] != detection[0]):
                return
            existing = self.find_obs_profile(game_names(info))
            if existing:
                self.apply_obs_profile(existing)
                return
            identifier = uuid4().hex
            metadata = {**info, 'description': game_description(info.get('description', ''))}
            try:
                values = self.prepare_profile({}, metadata)
            except ValueError:
                values = self.prepare_profile({}, {**metadata, 'cover': ''})
            values['match_aliases'] = list(dict.fromkeys(map(game_key, [*names, *game_names(info)])))
            self.profiles[identifier] = values
            self.apply_obs_profile(identifier)
            if values['cover']:
                self.set_cover(identifier, values, values['cover'], '', None, info.get('fallback_cover'))

        self.background(lambda: lookup_game_details(names[0], names[1:], '', prefer_exact=True), resolved)

    def use_detected(self):
        key = game_key(self.detected)
        matched = next((identifier for identifier, item in self.profiles.items()
                        if key and key in (item.get('match'), game_key(item['title']), *item.get('match_aliases', []))), '')
        if not key or matched:
            self.activate(matched)
            self.save()
            return
        identifier = uuid4().hex
        profile = dict(title=self.detected, description='', release='', provider='', url='', cover='', match=key)
        self.profiles[identifier] = profile
        self.activate(identifier)
        self.save()
        self.background(lambda: find_games(profile['title']), lambda results, error:
                        self.enrich(identifier, profile, results) if not error else None)

    def enrich(self, identifier, original, results):
        # An automatic lookup should never overwrite a profile edited while it ran.
        if self.profiles.get(identifier) is not original:
            return
        match = next((item for item in results if item['exact']), None)
        if match:
            self.update_profile(identifier, match, automatic=True)

    def background(self, work, done):
        future = self.pool.submit(work)
        def finish(future):
            if self.closed or future.cancelled():
                return
            try:
                value, error = future.result(), ''
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, Image.DecompressionBombError) as failure:
                value, error = None, str(failure)
            self.completed.emit(lambda: done(value, error))
        future.add_done_callback(finish)

    def respond(self, token, **values):
        if token:
            self.reply.emit(json.dumps({'token': token, **values}, ensure_ascii=False))

    def load_gsm_profiles(self, path):
        if self.gsm_profile_loading and path == self.gsm_profile_path:
            return
        if path != self.gsm_profile_path:
            self.gsm_profiles = {}
        self.gsm_profile_request += 1
        revision = self.gsm_profile_request
        self.gsm_profile_path = path
        self.gsm_profile_loading = True
        def loaded(games, error):
            if revision != self.gsm_profile_request:
                return
            self.gsm_profile_loading = False
            if not error:
                self.gsm_profiles = {'gsm:' + game['id']: game for game in games}
            if self.obs_detection:
                self.match_obs_profile()
            else:
                self.notify()
        self.background(lambda: gsm_gallery(path, include_images=False), loaded)

    def select_gsm_profile(self, choice, *, manual=True):
        # The gallery and the lightweight catalogue can finish in either order.
        game = self.gsm_profiles.get(choice) or self.library_details.get(choice)
        if not game or game['id'] in self.hidden_gsm:
            raise ValueError('Game profile not found.')
        identifier = next((key for key, profile in self.profiles.items()
                           if game['id'] in profile.get('gsm_ids', [])), None)
        if not identifier:
            identifier = uuid4().hex
            self.profiles[identifier] = {
                'title': game['title'], 'description': game_description(game.get('description', '')),
                'release': game.get('release', ''), 'provider': 'GSM', 'url': '', 'cover': '',
                'match': game_key(game['title']), 'gsm_ids': [game['id']]}
        if manual:
            self.choice = identifier
        self.activate(identifier, manual=manual)
        self.save()

    def delete_library_game(self, identifier, delete_stats, path, token):
        gsm = self.library_details[identifier]
        local = identifier in self.profiles
        if not local and not gsm:
            raise ValueError('Game not found.')

        def gsm_keys():
            if not gsm:
                return []
            database = gsm_database_path(path)
            with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as source:
                keys = []
                for game_id in gsm.get('ids', [gsm['id']]):
                    if game_id.startswith('name:'):
                        rows = source.execute("SELECT id, game_name FROM game_lines WHERE COALESCE(game_id, '') = ''")
                        keys.extend(gsm_line_key(key) for key,name in rows if (name or '').strip().casefold() == game_id[5:])
                    else:
                        keys.extend(gsm_line_key(key) for key, in source.execute("SELECT id FROM game_lines WHERE game_id=?", (game_id,)))
                return keys

        def finish(keys, error):
            if error:
                self.respond(token, error=error)
                return
            try:
                if local and self.active == identifier:
                    self.choice = ''
                    self.activate('')
                if delete_stats:
                    source = profile_source(identifier)
                    selection = {'all_matching': True, 'filter': {'source': source}} if local else {}
                    if selection or keys:
                        delete_history(self.store, selection, extra_keys=keys)
                    if local:
                        with self.store.db:
                            self.store.db.execute('DELETE FROM ocr_mined_words WHERE source=?', (source,))
                    self.stats_deleted.emit()
                if local:
                    self.image_path(identifier).unlink(missing_ok=True)
                    self.profiles.pop(identifier, None)
                if gsm:
                    self.hidden_gsm.update(gsm.get('ids', [gsm['id']]))
                    self.store.set_preference('capture_hidden_gsm', sorted(self.hidden_gsm))
                self.library_details.pop(identifier, None)
                self.save()
                self.respond(token)
            except (OSError, ValueError, sqlite3.Error) as failure:
                self.respond(token, error=str(failure))

        if delete_stats and gsm:
            self.background(gsm_keys, finish)
        else:
            finish([], '')

    def library_search(self, query, editing, results, include_library=True):
        candidates = []
        for identifier, gsm in self.library_details.items():
            if identifier == editing:
                continue
            profile = self.profiles.get(identifier, {})
            title = profile.get('title') or gsm['title']
            url = profile.get('url') or ('https://vndb.org/' + gsm['vndb_id'] if re.fullmatch(r'v\d+', gsm.get('vndb_id') or '') else '')
            names = {game_key(name) for name in [title, *gsm.get('aliases', [])] if name}
            info = dict(title=title, url=url, provider=profile.get('provider') or 'Game library',
                        description=profile.get('description') or gsm.get('description', ''),
                        release=profile.get('release') or gsm.get('release', ''), cover=profile.get('cover', ''),
                        merge_id=identifier)
            for result in results:
                if (url and result['url'].rstrip('/') == url.rstrip('/')) or names.intersection(map(game_key,game_names(result))):
                    result.setdefault('merge_id', identifier)
                    result.setdefault('merge_title', title)
            if include_library and game_key(query) and any(game_key(query) in name for name in names):
                candidates.append(info)
        return candidates + results

    def update_library_game(self, source, target, values, token):
        if source not in self.library_details or (target and target not in self.library_details):
            raise ValueError('The game is no longer in the library.')
        involved = list(dict.fromkeys([source, target] if target else [source]))
        destination = target if target in self.profiles else source if source in self.profiles else uuid4().hex
        linked = []
        aliases = []
        for identifier in involved:
            gsm = self.library_details[identifier]
            profile = self.profiles.get(identifier, {})
            linked.extend(profile.get('gsm_ids', []))
            aliases.extend([profile.get('match'), game_key(profile['title']) if profile.get('title') else '',
                            *profile.get('match_aliases', [])])
            if gsm:
                linked.extend(gsm.get('ids', [gsm['id']]))
                aliases.extend(game_key(name) for name in [gsm['title'], *gsm['aliases']] if name)
        existing = self.profiles.get(destination, {})
        game = self.prepare_profile(existing, values)
        image = None
        if preview := values.get('cover_image'):
            header, _, encoded = preview.partition(',')
            if header != 'data:image/jpeg;base64' or len(encoded) > 1_000_000:
                raise ValueError('Choose a valid cover image.')
            image = resize_game_image(base64.b64decode(encoded, validate=True), (480, 640))
        game['gsm_ids'] = list(dict.fromkeys(linked))
        game['match_aliases'] = list(dict.fromkeys(alias for alias in aliases if alias))
        removed = [identifier for identifier in involved if identifier != destination and identifier in self.profiles]
        profiles = {key: value for key, value in self.profiles.items() if key not in removed}
        profiles[destination] = game
        choice = destination if self.choice in removed else self.choice
        previous_active = self.active
        if previous_active in removed:
            self.activate(destination)
        try:
            self.store.save_capture_games(profiles, choice, [(profile_source(key), profile_source(destination)) for key in removed])
        except sqlite3.Error:
            self.activate(previous_active)
            raise
        self.profiles, self.choice = profiles, choice
        if image:
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary = self.image_path(destination).with_suffix('.tmp')
            temporary.write_bytes(image)
            temporary.replace(self.image_path(destination))
        elif game['cover'] and (game['cover'] != existing.get('cover') or not self.image_path(destination).exists()):
            self.set_cover(destination, game, game['cover'], '', None, values.get('fallback_cover'))
        self.notify()
        self.stats_deleted.emit()
        self.respond(token, id=destination)

    def command(self, request):
        token = request.get('token')
        action = request['action']
        if action == 'profile_catalog':
            self.load_gsm_profiles(request.get('gsm_path'))
        elif action == 'profile_reports':
            self.respond(token, active=self.active, reports=self.profile_reports())
        elif action == 'delete_library':
            self.delete_library_game(request['id'], request.get('delete_stats') is True, request.get('gsm_path'), token)
        elif action == 'stats_game_days':
            self.respond(token, days=self.local_history())
        elif action == 'stats_games':
            path = request.get('gsm_path')
            self.background(lambda: gsm_gallery(path, include_images=False), lambda games, error: self.respond(
                token, games=self.library(games or [], summaries=True),
                error='Could not load the GSM library.' if error else ''))
        elif action == 'library':
            path = request.get('gsm_path')
            self.background(lambda: gsm_gallery(path), lambda games, error: self.respond(
                token, games=self.library(games or []), error='Could not load the GSM library.' if error else ''))
        elif action == 'details':
            self.game_details(request['id'], token, bool(request.get('needs_cover')))
        elif action == 'words':
            identifier = request['id']
            if identifier not in self.profiles and identifier not in self.library_details:
                raise ValueError('Game profile not found.')
            offset = max(0, int(request.get('offset', 0)))
            self.respond(token, **self.game_words(identifier, offset))
        elif action == 'browse_mined_word':
            note = request.get('note')
            if type(note) is not int or not 0 < note < 2**53 or not self.store.db.execute(
                    'SELECT 1 FROM ocr_mined_words WHERE note_id=?', (note,)).fetchone():
                raise ValueError('The mined note could not be found.')
            self.note_requested.emit(note)
            self.respond(token)
        elif action == 'search':
            query = request['query'].strip()[:200]
            if not query:
                raise ValueError('Enter a game title.')
            editing = request.get('editing')
            sources = selected_game_sources(request.get('sources', self.search_sources))
            def found(value, error):
                results = self.library_search(query, editing, value or [], 'library' in sources) if editing else value
                self.respond(token, results=results, error='' if results else error)
            self.background(lambda: find_games(query, sources), found)
        elif action == 'search_sources':
            self.search_sources = selected_game_sources(request.get('sources'))
            self.store.set_preference('capture_game_search_sources', self.search_sources)
            self.notify()
        elif action == 'update_library':
            self.update_library_game(request['id'], request.get('merge_id'), request['profile'], token)
        elif action == 'update_library_cover':
            identifier = request['id']
            gsm = self.library_details[identifier]
            title, _, key = self.metadata_identity(identifier)
            metadata = self.metadata_cache.get(key, {}).get('info', {})
            values = {'description': gsm.get('description', ''), 'release': gsm.get('release', ''),
                      **metadata, 'title': title, **self.profiles.get(identifier, {}),
                      'cover': request.get('cover', ''), 'cover_image': request['cover_image']}
            self.update_library_game(identifier, None, values, token)
        elif action in ('preview_cover', 'preview_cover_file'):
            def load_preview():
                if action == 'preview_cover_file':
                    return jpeg_url(cover_image(path=request['path']))
                try:
                    return jpeg_url(cover_image(request['url']))
                except (OSError, ValueError):
                    if request.get('fallback'):
                        return jpeg_url(cover_image(request['fallback']))
                    raise
            self.background(load_preview, lambda value,error: self.respond(token, image=value, error=error))
        elif action == 'steam_details':
            self.background(lambda: steam_details(request['url']), lambda value, error: self.respond(token, info=value, error=error))
        elif action == 'select':
            choice = request['id']
            if not isinstance(choice, str):
                raise ValueError('Invalid game profile.')
            if choice.startswith('gsm:'):
                self.select_gsm_profile(choice)
                self.respond(token)
                return
            if choice not in ('auto', '') and choice not in self.profiles:
                raise ValueError('Game profile not found.')
            self.choice = choice
            if choice == 'auto' and self.obs_detection:
                self.store.save_capture_games(self.profiles, self.choice)
                self.match_obs_profile()
            elif choice == 'auto':
                self.use_detected()
            else:
                self.activate(choice, manual=True)
                self.save()
            self.respond(token)
        elif action == 'delete':
            identifier = request['id']
            if identifier not in self.profiles:
                raise ValueError('Game profile not found.')
            self.image_path(identifier).unlink(missing_ok=True)
            del self.profiles[identifier]
            if self.active == identifier:
                self.choice = ''
                self.activate('')
            self.save()
            self.respond(token)
        elif action == 'save':
            identifier = request.get('id')
            if identifier and identifier not in self.profiles:
                raise ValueError('Game profile not found.')
            values = request['profile']
            if not identifier:
                url = values.get('url')
                identifier = next((key for key, item in self.profiles.items() if url and item.get('url') == url), '')
            self.update_profile(identifier or uuid4().hex, values, token=token)
        elif action == 'cover':
            identifier = request['id']
            if identifier not in self.profiles:
                raise ValueError('Save a game profile before choosing a cover.')
            self.set_cover(identifier, self.profiles[identifier], '', request['path'], token)
        elif action == 'remove_cover':
            identifier = request['id']
            if identifier not in self.profiles:
                raise ValueError('Game profile not found.')
            self.image_path(identifier).unlink(missing_ok=True)
            self.profiles[identifier] = {**self.profiles[identifier], 'cover': ''}
            self.save()
            self.respond(token)

    def prepare_profile(self, existing, values):
        title = str(values.get('title', '')).strip()[:150]
        if not title:
            raise ValueError('Enter a game title.')
        item = {field: str(values.get(field, existing.get(field, '')))[:limit]
                for field, limit in (('description', 6000), ('release', 20), ('developer', 150),
                                     ('provider', 40), ('url', 500), ('cover', 1000))}
        item['manual_metadata'] = values.get('manual_metadata', existing.get('manual_metadata')) is True
        item.update(title=title, match=existing.get('match', ''), gsm_ids=existing.get('gsm_ids', []),
                    match_aliases=existing.get('match_aliases', []))
        if item['cover']:
            parsed = urlsplit(item['cover'])
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('Cover URLs must use HTTPS.')
        return item

    def update_profile(self, identifier, values, token=None, automatic=False):
        existing = self.profiles.get(identifier, {})
        item = self.prepare_profile(existing, values)
        self.profiles[identifier] = item
        if not automatic:
            if identifier != self.active:
                self.choice = identifier
                self.activate(identifier, manual=True)
            elif self.choice == 'auto' and not item['match']:
                item['match'] = game_key(self.detected)
        self.save()
        if item['cover'] and (item['cover'] != existing.get('cover') or not self.image_path(identifier).exists()):
            self.set_cover(identifier, item, item['cover'], '', token, values.get('fallback_cover'))
            return
        if not item['cover'] and existing.get('cover'):
            self.image_path(identifier).unlink(missing_ok=True)
            self.notify()
        self.respond(token)

    def set_cover(self, identifier, profile, url, path, token, fallback=None):
        def finish(image, error):
            if self.profiles.get(identifier) is profile and image:
                self.directory.mkdir(parents=True, exist_ok=True)
                self.image_path(identifier).write_bytes(image)
                if path:
                    profile['cover'] = ''
                    self.save()
                else:
                    self.notify()
            self.respond(token, error=error)
        def load():
            try:
                return cover_image(url, path)
            except (OSError, ValueError):
                if fallback and not path:
                    return cover_image(fallback)
                raise
        self.background(load, finish)
