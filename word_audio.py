"""On-demand dictionary audio and Anki notes. No OCR or UI dependencies."""
import base64
import hashlib
import html
import json
import math
import os
from pathlib import Path
from app_paths import anki_roots
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
import unicodedata
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import Request, urlopen

from anki_stats import anki_request


ADDON_NAME = 'Local Audio Server for Yomitan'
ADDON_URL = 'http://127.0.0.1:5050/?term={term}&reading={reading}'
FORMATS = {'.mp3', '.opus', '.ogg', '.m4a', '.flac', '.wav', '.aac', '.webm'}
MAX_CLIP = 12 * 1024 * 1024
MAX_LIST = 1024 * 1024


@dataclass(frozen=True)
class Clip:
    name: str
    location: str
    group: str

    @property
    def key(self):
        return hashlib.sha256(self.location.encode()).hexdigest()[:24]

    def public(self):
        return {'name': self.name, 'id': self.key, 'group': self.group}


def installed_library():
    """Detect the collection shipped separately from the add-on on Unix desktops."""
    for root in anki_roots():
        directory = root/'addons21/1045800357/user_files'
        if (directory/'entries.db').is_file():
            return directory
    return None


def load_preferences(directory, anki_enabled):
    try:
        data = json.loads((directory/'word-audio.json').read_text(encoding='utf8'))
        if isinstance(data, dict):
            return validate_preferences(data)
    except (OSError, ValueError, TypeError):
        pass
    collection = installed_library()
    return {
        'addon': bool(anki_enabled), 'server': ADDON_URL,
        'sources': [{'type': 'folder', 'name': 'Local collection', 'path': str(collection),
                     'enabled': True}] if collection else [],
        'deck': '', 'model': '', 'fields': {}, 'tags': 'ukijiten', 'follow': True,
        'format': '', 'inherit_server': True, 'anki_target': 'private'
    }


def validate_preferences(data):
    if not isinstance(data, dict) or not isinstance(data.get('sources'), list):
        raise ValueError('Invalid audio settings.')
    server = str(data.get('server') or ADDON_URL).strip()
    validate_endpoint(server)
    values = {'addon': bool(data.get('addon')), 'server': server, 'sources': [],
              'anki_target': 'connect' if data.get('anki_target') == 'connect' else 'private',
              'follow': bool(data.get('follow', True)), 'format': str(data.get('format', '')),
              'inherit_server': bool(data.get('inherit_server', True)),
              'check_duplicates': bool(data.get('check_duplicates', True)),
              'duplicate_scope': 'deck' if data.get('duplicate_scope') == 'deck' else 'collection'}
    for source in data['sources']:
        if not isinstance(source, dict) or source.get('type') not in ('folder', 'json', 'url'):
            raise ValueError('Choose an audio source type.')
        path = str(source.get('path', '')).strip()
        if source['type'] != 'folder':
            validate_endpoint(path)
        elif not path or not Path(path).expanduser().is_absolute():
            raise ValueError('Choose a local audio folder.')
        values['sources'].append({'name': str(source.get('name') or 'Audio').strip() or 'Audio',
                                  'type': source['type'], 'path': path,
                                  'enabled': bool(source.get('enabled', True))})
    for prop in ('deck', 'model', 'tags'):
        values[prop] = str(data.get(prop, '')).strip()
    if not isinstance(data.get('fields', {}), dict):
        raise ValueError('Invalid field mapping.')
    values['fields'] = {str(field): str(value) for field, value in data.get('fields', {}).items()}
    return values


def save_preferences(directory, data):
    values = validate_preferences(data)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=directory, delete=False, encoding='utf8') as stream:
        json.dump(values, stream, ensure_ascii=False, indent=2)
    os.replace(stream.name, directory/'word-audio.json')
    return values


def update_preferences(directory, changes, connection):
    """Merge on the UI thread so a stale audio form cannot change the destination."""
    if not isinstance(changes, dict) or ('anki_target' in changes and changes['anki_target'] not in ('private', 'connect')):
        raise ValueError('Invalid audio or card destination settings.')
    addon = connection.get('enabled') and connection.get('backend') == 'connect'
    current = load_preferences(directory, addon)
    return save_preferences(directory, {**current, **changes})


def validate_endpoint(url):
    location = urlsplit(url)
    if location.scheme not in ('http', 'https') or not location.hostname:
        raise ValueError('Enter an HTTP or HTTPS audio URL.')
    return url


def fetch(url, limit):
    request = Request(validate_endpoint(url), headers={'User-Agent': 'Ukijiten/1'})
    with urlopen(request, timeout=4) as response:
        data = response.read(limit + 1)
        if not data or len(data) > limit:
            raise ValueError('Empty or oversized audio response.')
        return data, response.headers.get_content_type()


def source_url(template, term, reading):
    return (template.replace('{term}', quote(term, safe=''))
            .replace('{expression}', quote(term, safe=''))
            .replace('{reading}', quote(reading or term, safe='')))


def remote_clips(source, term, reading):
    query = source_url(source['path'], term, reading)
    if source['type'] == 'url':
        yield Clip(source['name'], query, source['name'])
        return
    response, _ = fetch(query, MAX_LIST)
    data = json.loads(response)
    if not isinstance(data, dict) or not isinstance(data.get('audioSources'), list):
        raise ValueError('Expected a Yomitan audioSourceList.')
    for item in data['audioSources'][:300]:
        if not isinstance(item, dict) or not isinstance(item.get('url'), str):
            continue
        url = urljoin(query, item['url'])
        if urlsplit(url).scheme in ('http', 'https'):
            yield Clip(str(item.get('name') or source['name']), url, source['name'])


def safe_recording(root, candidate):
    if candidate.suffix.lower() not in FORMATS:
        return False
    return candidate.resolve().is_relative_to(root) and candidate.is_file()


def collection_clips(folder, group, term, reading):
    """Read a Local Audio Server user_files database directly, including Forvo speaker paths."""
    database = folder/'entries.db'
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        sql = """SELECT source, speaker, display, file FROM entries WHERE expression=?
                 AND (reading IS NULL OR reading='' OR reading=? OR ?='')
                 ORDER BY CASE source WHEN 'nhk16' THEN 1 WHEN 'shinmeikai8' THEN 2
                   WHEN 'forvo' THEN 3 WHEN 'jpod' THEN 4 ELSE 5 END, speaker LIMIT 300"""
        names = {'nhk16': 'NHK16', 'shinmeikai8': 'SMK8', 'forvo': 'Forvo', 'jpod': 'Jpod101'}
        for source, speaker, display, filename in db.execute(sql, (term, reading, reading)):
            path = folder/(str(source) + '_files')/str(filename)
            if safe_recording(folder, path):
                label = ' '.join(filter(None, (names.get(source, str(source)), str(display or speaker or ''))))
                yield Clip(label, str(path), group)


def normalized(text):
    return unicodedata.normalize('NFC', text).casefold()


def index_name(cache, folder):
    return cache/(hashlib.sha256(os.fsencode(folder)).hexdigest() + '.sqlite3')


def index_directory(cache, folder):
    """Scan once on import or refresh. Never traverse a library during a dictionary search."""
    folder = Path(folder).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError('Audio folder unavailable.')
    if (folder/'entries.db').is_file():
        with closing(sqlite3.connect((folder/'entries.db').as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('SELECT expression, reading, file, source, speaker, display FROM entries LIMIT 1')
        return 'Collection ready'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = index_name(cache, folder)
    def files():
        for parent, _, names in os.walk(folder):
            for name in names:
                path = Path(parent)/name
                if path.suffix.lower() in FORMATS:
                    yield normalized(path.stem), str(path.relative_to(folder))
    with tempfile.TemporaryDirectory(dir=cache) as workdir:
        temp = Path(workdir)/'index.sqlite3'
        with closing(sqlite3.connect(temp)) as db:
            db.execute('CREATE TABLE sounds (word TEXT, path TEXT)')
            db.executemany('INSERT INTO sounds VALUES (?,?)', files())
            db.execute('CREATE INDEX by_word ON sounds(word)')
            count = db.execute('SELECT COUNT(*) FROM sounds').fetchone()[0]
            db.commit()
        # Keep the previous index readable until the entire new one is ready.
        os.replace(temp, target)
    return f'{count:,} recordings'


def directory_clips(cache, source, term, reading):
    folder = Path(source['path']).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError('Folder unavailable')
    if (folder/'entries.db').is_file():
        yield from collection_clips(folder, source['name'], term, reading)
        return
    index = index_name(cache, folder)
    if not index.exists():
        index_directory(cache, folder)
    names = [term]
    if reading and reading != term:
        names = [f'{term} [{reading}]', f'{term}[{reading}]', f'{term}_{reading}',
                 f'{term}-{reading}', f'{term} ({reading})', f'{reading} - {term}', term, reading]
    with closing(sqlite3.connect(index.as_uri() + '?mode=ro', uri=True)) as db:
        for word in names:
            paths = db.execute('SELECT path FROM sounds WHERE word=? ORDER BY path LIMIT 100', (normalized(word),))
            for (relative,) in paths:
                path = folder/relative
                if safe_recording(folder, path):
                    yield Clip(str(Path(relative).with_suffix('')), str(path), source['name'])


def find_clips(settings, cache, term, reading, first_only=False):
    sources = [source for source in settings['sources'] if source['enabled']]
    if settings['addon']:
        sources.insert(0, {'type': 'json', 'path': settings['server'], 'name': ADDON_NAME})
    clips, warnings, seen = [], [], set()
    # A server and its own on-disk collection usually return the same files.
    # Avoid duplicate menu entries while retaining the direct offline fallback.
    addon_paths = set()
    for source in sources:
        try:
            local = source['type'] == 'folder'
            results = directory_clips(cache, source, term, reading) if local else remote_clips(source, term, reading)
            for clip in results:
                if clip.location in seen:
                    continue
                if source['name'] == ADDON_NAME:
                    from urllib.parse import unquote
                    addon_paths.add(unquote(urlsplit(clip.location).path).lstrip('/'))
                elif local and addon_paths and (Path(source['path'])/'entries.db').is_file():
                    relative = Path(clip.location).relative_to(Path(source['path']).expanduser().resolve())
                    if str(relative).replace('_files/', '/', 1) in addon_paths:
                        continue
                seen.add(clip.location)
                clips.append(clip)
                if first_only:
                    return clips, warnings
        except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
            warnings.append(source['name'] + ' unavailable')
    return clips, warnings


def clip_data(clip):
    extension = Path(urlsplit(clip.location).path).suffix.lower()
    if clip.location.startswith(('http://', 'https://')):
        data, mime = fetch(clip.location, MAX_CLIP)
        if mime.startswith(('text/', 'application/json')):
            raise ValueError('Audio URL returned text.')
        if extension not in FORMATS:
            extension = {'audio/ogg': '.ogg', 'audio/opus': '.opus', 'audio/wav': '.wav',
                         'audio/flac': '.flac', 'audio/mp4': '.m4a', 'audio/webm': '.webm'}.get(mime, '.mp3')
    else:
        with open(clip.location, 'rb') as handle:
            data = handle.read(MAX_CLIP + 1)
        if not 0 < len(data) <= MAX_CLIP:
            raise ValueError('Invalid recording size.')
    return data, extension


def suggest_fields(fields):
    common = {
        'expression': 'expression', 'word': 'expression', 'vocabulary': 'expression', 'front': 'expression',
        'term': 'expression', 'kanji': 'expression', 'reading': 'reading', 'kana': 'reading',
        'expressionreading': 'reading', 'wordreading': 'reading', 'furigana': 'furigana',
        'expressionfurigana': 'furigana', 'audio': 'audio', 'expressionaudio': 'audio',
        'wordaudio': 'audio', 'meaning': 'glossary', 'definition': 'glossary',
        'maindefinition': 'glossary', 'glossary': 'glossary', 'back': 'glossary',
        'dictionary': 'dictionary', 'selectiontext': 'selection-text', 'sentence': 'sentence',
        'pitchposition': 'pitch-positions', 'frequency': 'frequencies'
    }
    result = {}
    for field in fields:
        marker = common.get(re.sub('[^a-z]', '', field.lower()))
        result[field] = '{' + marker + '}' if marker else ''
    if fields and not result[fields[0]]:
        result[fields[0]] = '{expression}'
    return result


def card_choices(anki, latest_note, saved, *, private=None):
    deck, model = saved.get('deck', ''), saved.get('model', '')
    if private:
        choices = private.request('choices', latest_note)
        decks, models = choices['decks'], choices['models']
        if not (deck and model) and choices['deck']:
            deck, model = choices['deck'], choices['model']
    else:
        decks = anki_request(anki, 'deckNames') or []
        models = anki_request(anki, 'modelNames') or []
    if not private and latest_note and not (deck and model):
        try:
            info = anki_request(anki, 'notesInfo', notes=[int(latest_note)])[0]
            if info.get('modelName') in models and info.get('cards'):
                card = anki_request(anki, 'cardsInfo', cards=[info['cards'][0]])[0]
                deck, model = card['deckName'], info['modelName']
        except (ValueError, IndexError, AttributeError, KeyError, TypeError):
            pass
    if deck not in decks:
        deck = next((name for name in decks if name.lower() == 'mining'), '')
        if private and not deck and len(decks) == 1:
            deck = decks[0]
    if model not in models:
        model = next((name for name in models if name.lower() == 'basic'), '')
    return {'decks': decks, 'models': models, 'deck': deck, 'model': model}


def dictionary_key(name):
    return re.sub('-+', '-', re.sub(r'[^\w-]', '', re.sub(r'[\s_]', '-', name))).strip('-').lower()


def glossary_key(marker):
    return marker.removeprefix('single-glossary-').removesuffix('-no-dictionary').removesuffix('-brief')


def note_metadata(database, term, reading, fields=None):
    """Resolve explicit Anki sources independently of the visible lookup group."""
    from dictionary_render import render_definition
    from pitch_accent import hiragana, morae, render_variant
    glossaries, frequencies, pitches = {}, {}, []
    requested = None if fields is None else {
        glossary_key(marker) for template in fields.values()
        for marker in re.findall(r'\{(single-glossary-[\w-]+)\}', template)
    }
    kana = hiragana(reading or '')
    with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        # A global result limit can exclude a requested dictionary when earlier
        # dictionaries contain many senses. Only render definitions used by the note.
        if requested is None or requested:
            for name, source, raw in db.execute('''SELECT d.title,e.reading,e.glossary
                    FROM entries e JOIN dictionaries d ON d.id=e.dictionary_id
                    WHERE e.term=? ORDER BY d.sort_order,e.rowid''', (term,)):
                key = dictionary_key(name)
                if requested is not None and key not in requested:
                    continue
                if kana and source and hiragana(source) != kana:
                    continue
                try:
                    text = render_definition(raw)
                except (ValueError, TypeError):
                    continue
                if text:
                    glossaries.setdefault(key, []).append(text)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='term_metadata'").fetchone():
            for name, mode, raw in db.execute('''SELECT d.title,m.mode,m.data FROM term_metadata m
                    JOIN dictionaries d ON d.id=m.dictionary_id WHERE m.term=? ORDER BY d.sort_order''', (term,)):
                try:
                    data = json.loads(raw)
                except ValueError:
                    continue
                source = data.get('reading') if isinstance(data, dict) else ''
                if source and reading and (not isinstance(source, str) or hiragana(source) != hiragana(reading)):
                    continue
                if mode == 'freq':
                    value = data.get('frequency', data) if isinstance(data, dict) else data
                    if isinstance(value, dict):
                        value = value.get('value', value.get('displayValue'))
                    if isinstance(value, (int, float, str)):
                        frequencies.setdefault(dictionary_key(name), str(value))
                if mode == 'pitch' and isinstance(data, dict) and isinstance(data.get('pitches'), list):
                    parts = morae(source or reading or term)
                    for item in data['pitches']:
                        n = item.get('position') if isinstance(item, dict) else None
                        if type(n) is int and 0 <= n <= len(parts):
                            item = (n, render_variant(parts, n))
                            if item not in pitches:
                                pitches.append(item)
    return {'glossaries': glossaries, 'frequencies': frequencies, 'pitches': pitches}


def frequency_rank(entry, harmonic):
    ranks = []
    for value in entry.get('frequencies', {}).values():
        found = re.match(r'\d+', str(value))
        if found and (rank := int(found[0])) > 0:
            ranks.append(rank)
    if not ranks:
        return '9999999'
    if harmonic:
        return str(math.floor(len(ranks) / sum(1 / rank for rank in ranks)))
    return str(sum(ranks) // len(ranks))


def pitch_categories(entry):
    from pitch_accent import morae
    length = len(morae(entry.get('reading') or entry['term']))
    categories = []
    for position, _ in entry.get('pitches', []):
        if position == 0:
            category = 'heiban'
        elif position == 1:
            category = 'atamadaka'
        else:
            category = 'odaka' if position >= length else 'nakadaka'
        if category not in categories:
            categories.append(category)
    return ','.join(categories)


def make_note(settings, entry):
    if not settings['deck'] or not settings['model'] or not settings['fields']:
        raise ValueError('Choose an Anki deck and note type in Dictionaries → Audio & UkiAnki.')
    expression = html.escape(entry['term'])
    reading = html.escape(entry.get('reading') or entry['term'])
    glossary = html.escape(entry.get('glossary', '')).replace('\n', '<br>')
    different = expression != reading
    selection = html.escape(entry.get('selection', ''))
    sentence = entry.get('sentence') or entry['term']
    offset = entry.get('sentence_offset', 0)
    if not isinstance(offset, int) or not 0 <= offset < len(sentence):
        offset = 0
    surface = entry['term']
    if ('sentence_offset' in entry and not sentence.startswith(surface, offset)
            and entry.get('reading') and sentence.startswith(entry['reading'], offset)):
        surface = entry['reading']
    prefix, body, suffix = sentence[offset:].partition(surface)
    prefix = sentence[:offset] + prefix
    if not body:
        prefix, body, suffix = '', entry['term'], ''
    pitches = entry.get('pitches', [])
    positions = ', '.join(str(n) for n, _ in pitches) or html.escape(entry.get('pitch', ''))
    substitutions = {
        'expression': expression, 'reading': reading,
        'furigana': f'<ruby>{expression}<rt>{reading}</rt></ruby>' if different else expression,
        'furigana-plain': f'{expression}[{reading}]' if different else expression,
        'glossary': glossary, 'glossary-brief': glossary, 'glossary-no-dictionary': glossary,
        'selection-text': selection, 'popup-selection-text': selection,
        'sentence': html.escape(sentence), 'dictionary': html.escape(entry.get('dictionary', '')),
        'cloze-prefix': html.escape(prefix), 'cloze-body': html.escape(body), 'cloze-suffix': html.escape(suffix),
        'pitch-positions': positions, 'pitch-accent-positions': positions,
        'pitch-accent-categories': pitch_categories(entry),
        'frequency-harmonic-rank': frequency_rank(entry, True),
        'frequency-average-rank': frequency_rank(entry, False),
        'pitch-accent-graphs': ''.join(graph[graph.find('<svg'):graph.index('</svg>')+6] for _, graph in pitches),
        'pitch-accents': ''.join(graph for _, graph in pitches),
        'frequencies': html.escape(entry.get('frequency', '')),
        'audio': '', 'document-title': 'Ukijiten', 'url': '', 'screenshot': '', 'clipboard-text': '',
        'clipboard-image': '', 'sentence-furigana': html.escape(sentence),
        'sentence-furigana-plain': html.escape(sentence)
    }
    fields = {}
    def replace(match):
        name = match.group(1)
        if name.startswith('single-glossary-'):
            key = glossary_key(name)
            return '<br>'.join(entry.get('glossaries', {}).get(key, []))
        if name.startswith('single-frequency-'):
            key = name.removeprefix('single-frequency-').removeprefix('number-')
            return html.escape(entry.get('frequencies', {}).get(key, ''))
        if name not in substitutions:
            # Extension-only markers have no value in a standalone dictionary.
            if settings.get('follow') or settings.get('format'):
                return ''
            raise ValueError('Unknown field marker ' + match.group(0))
        return substitutions[name]
    for field, template in settings['fields'].items():
        fields[field] = re.sub(r'\{([\w-]+)\}', replace, template)
        if not fields[field].strip() and '{single-glossary-' in template and field.lower().replace(' ', '') in ('maindefinition', 'meaning', 'definition', 'back'):
            fields[field] = glossary
    if not next(iter(fields.values()), '').strip():
        raise ValueError('Map the first Anki field to {expression} in Audio.')
    options = {'allowDuplicate': not settings.get('check_duplicates', True),
               'duplicateScope': settings.get('duplicate_scope', 'collection')}
    return {'deckName': settings['deck'], 'modelName': settings['model'],
            'fields': fields, 'options': options, 'tags': settings['tags'].split()}


def add_word(anki, settings, entry, recording, *, private=None):
    note = make_note(settings, entry)
    if private:
        private.request('check_note', note)
    elif anki_request(anki, 'canAddNotes', notes=[note]) != [True]:
        raise ValueError('Anki rejected this note. Check for a duplicate or a missing field.')
    targets = [field for field, value in settings['fields'].items() if '{audio}' in value]
    if targets:
        audio = recording()
        if audio:
            data, extension = audio
            name = hashlib.sha256(data).hexdigest()[:24]
            note['audio'] = [{'filename': 'ukijiten-' + name + extension, 'fields': targets,
                              'data': base64.b64encode(data).decode('ascii')}]
    note_id = private.request('add_note', note) if private else anki_request(anki, 'addNote', note=note)
    if not note_id:
        raise ValueError('No note was added.')
    return {'note': str(note_id), 'audio': bool(note.get('audio'))}


def resolved_settings(directory, connection, profile):
    from yomitan_profile import term_formats
    values = load_preferences(directory, connection.get('enabled') and connection.get('backend') == 'connect')
    formats = term_formats(profile)
    anki = (profile or {}).get('anki') or {}
    if values['follow'] and formats:
        selected = next((f for f in formats if f['name'] == values['format']), formats[0])
        values.update(selected, format=selected['name'], check_duplicates=anki.get('checkForDuplicates', True),
                      duplicate_scope=anki.get('duplicateScope', 'collection'))
    if values['inherit_server']:
        for item in (profile or {}).get('audio', {}).get('sources', []):
            if (item.get('type') == 'custom-json' and isinstance(item.get('url'), str) and
                    urlsplit(item['url']).hostname in ('127.0.0.1', 'localhost', '::1')):
                values['server'] = item['url']
                break
    # Keep API keys out of the WebChannel, logs, and audio preference files.
    target = dict(connection)
    # Editing an inherited deck or field must not silently switch Anki servers.
    if (values['follow'] or values.get('format')) and anki.get('server'):
        server = anki['server'].rstrip('/')
        same = server == target.get('url', '').rstrip('/')
        target.update(url=server, key=anki.get('apiKey') or (target.get('key', '') if same else ''))
    return values, formats, target
