"""Stream a Yomitan dictionary collection export into local dictionary archives.

Dexie stores a row at a time, with external (outbound) keys wrapped in pairs.
Do not deserialize Typeson objects, extract members, or open browser databases.
"""
import base64
import binascii
from contextlib import ExitStack
import json
from pathlib import Path
import re
import zipfile

from dictionary_media import MAX_BYTES

CHUNK = 256 * 1024
ROW_LIMIT = 32 * 1024 * 1024
INVALID = 'Choose a Yomitan dictionary collection JSON, exported from Backup → Export Dictionary Collection.'


class _Reader:
    """Incrementally decode a JSON object, array or one bounded row."""
    def __init__(self, stream, cancelled):
        self.stream = stream
        self.cancelled = cancelled
        self.decoder = json.JSONDecoder()
        self.buffer = ''
        self.pos = 0

    def read(self):
        if self.cancelled and self.cancelled.is_set():
            raise InterruptedError()
        self.buffer = self.buffer[self.pos:]
        self.pos = 0
        if len(self.buffer) > ROW_LIMIT:
            raise ValueError('A record in this collection is too large.')
        more = self.stream.read(max(CHUNK, len(self.buffer)))
        if not more:
            raise ValueError('Incomplete dictionary collection.')
        self.buffer += more

    def peek(self):
        while True:
            if self.pos == len(self.buffer):
                self.read()
            if self.buffer[self.pos] not in ' \n\r\t':
                return self.buffer[self.pos]
            self.pos += 1

    def take(self, char):
        if self.peek() != char:
            raise ValueError(INVALID)
        self.pos += 1

    def value(self):
        self.peek()
        while True:
            try:
                item, end = self.decoder.raw_decode(self.buffer, self.pos)
            except json.JSONDecodeError:
                self.read()
                continue
            if end == len(self.buffer) and isinstance(item, (float, int)):
                self.read()
                continue
            self.pos = end
            return item

    def items(self, obj=False):
        close = '}' if obj else ']'
        self.take('{' if obj else '[')
        first = True
        while self.peek() != close:
            if not first:
                self.take(',')
            first = False
            if obj:
                key = self.value()
                self.take(':')
                yield key
            else:
                yield None
        self.take(close)

    def rows(self):
        for _ in self.items():
            row = self.value()
            if isinstance(row, dict) and '$types' in row and '$' in row:
                row = row['$']
            if isinstance(row, list) and len(row) == 2:
                row = row[1]
            if not isinstance(row, dict):
                raise ValueError('Invalid dictionary record.')
            yield row

    def tables(self):
        valid = False
        for key in self.items(True):
            if key == 'formatName':
                valid = self.value() == 'dexie'
            elif key == 'formatVersion':
                if self.value() != 1:
                    raise ValueError('Unsupported dictionary collection version.')
            elif key == 'data' and valid:
                for field in self.items(True):
                    if field != 'data':
                        self.value()
                        continue
                    for _ in self.items():
                        name = ''
                        for prop in self.items(True):
                            if prop == 'tableName':
                                name = self.value()
                            elif prop == 'rows' and isinstance(name, str) and name:
                                for row in self.rows():
                                    yield name, row
                            else:
                                self.value()
            else:
                if not valid and key in ('options', 'profiles', 'data'):
                    raise ValueError(INVALID)
                self.value()
        if not valid or self.buffer[self.pos:].strip() or self.stream.read(1024).strip():
            raise ValueError(INVALID)


def _catalog_offset(stream, cancelled):
    # The title table can follow millions of term records. Locate the Dexie
    # table header in bytes for preview only. Import validates the whole file.
    pattern = re.compile(rb'"tableName"\s*:\s*"dictionaries"\s*,\s*(?:"inbound"\s*:\s*(?:true|false)\s*,\s*)?"rows"\s*:\s*\[')
    tail = b''
    while chunk := stream.read(CHUNK):
        if cancelled and cancelled.is_set():
            raise InterruptedError()
        if stream.tell() == len(chunk) and not re.search(rb'"formatName"\s*:\s*"dexie"', chunk[:4096]):
            raise ValueError(INVALID)
        data = tail + chunk
        match = pattern.search(data)
        if match:
            return stream.tell() - len(data) + match.end() - 1
        tail = data[-256:]
    raise ValueError(INVALID)


def preview(path, cancelled=None):
    with path.open('rb') as stream:
        offset = _catalog_offset(stream, cancelled)
    with path.open(encoding='utf-8') as stream:
        stream.seek(offset)
        titles = {}
        for row in _Reader(stream, cancelled).rows():
            title = row.get('title')
            if not isinstance(title, str) or not title.strip() or len(title) > 1024:
                raise ValueError('Invalid dictionary name in collection.')
            if row.get('importing'):
                continue
            titles[title] = str(row.get('revision', ''))[:120]
            if len(titles) > 10000:
                raise ValueError('Too many dictionaries in collection.')
    if not titles:
        raise ValueError('No dictionaries found in this collection.')
    return titles


BANKS = {
    'terms': ('term', ('expression','reading','definitionTags','rules','score','glossary','sequence','termTags'),
              ('','','','',0,[],-1,'')),
    'termMeta': ('term_meta', ('expression','mode','data'), ('','',None)),
    'kanji': ('kanji', ('character','onyomi','kunyomi','tags','meanings','stats'), ('','','','',[],{})),
    'kanjiMeta': ('kanji_meta', ('character','mode','data'), ('','',None)),
    'tagMeta': ('tag', ('name','category','order','notes','score'), ('','',0,'',0)),
}


def _media(archive, row):
    name = row.get('path')
    value = row.get('content')
    if not isinstance(name, str) or not isinstance(value, str):
        return False
    name = name.removeprefix('./')
    if (not name or len(name) > 1024 or name.startswith('/') or '\\' in name or ':' in name or '\0' in name
            or '..' in name.split('/') or name in archive.NameToInfo
            or Path(name).suffix.lower() not in ('.jpeg','.jpg','.png','.webp','.gif','.svg','.bmp')
            or len(value) > (MAX_BYTES + 2) // 3 * 4):
        return False
    try:
        content = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        return False
    if not 0 < len(content) <= MAX_BYTES:
        return False
    archive.writestr(name, content, compress_type=zipfile.ZIP_STORED)
    return True


def convert(path, selection, staging, cancel, progress):
    """Build only selected archives. Keep at most one batch of pending bank data."""
    installed, seen, counters = {}, set(), {}
    row_count = skipped_images = 0
    with ExitStack() as stack:
        streams = {}
        pending, last_key, batch_bytes = [], None, 0

        def archive(title):
            if title not in streams:
                target = staging / f'{len(streams)}.zip'
                installed[title] = target
                out = stack.enter_context(zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED, compresslevel=1))
                index = dict(title=title, revision=selection[title], format=3)
                out.writestr('index.json', json.dumps(index, ensure_ascii=False))
                streams[title] = out
            return streams[title]

        def flush():
            nonlocal batch_bytes
            if not pending:
                return
            title, bank = last_key
            counters[last_key] = number = counters.get(last_key, 0) + 1
            archive(title).writestr(f'{bank}_bank_{number}.json', b'[' + b','.join(pending) + b']')
            pending.clear()
            batch_bytes = 0

        stream = stack.enter_context(path.open(encoding='utf-8-sig'))
        for table, row in _Reader(stream, cancel).tables():
            if table == 'dictionaries':
                if isinstance(row.get('title'), str):
                    seen.add(row['title'])
                continue
            title = row.get('dictionary')
            if not isinstance(title, str) or title not in selection:
                continue
            if table == 'media':
                if not _media(archive(title), row):
                    skipped_images += 1
                continue
            if table not in BANKS:
                continue
            bank, keys, defaults = BANKS[table]
            if table == 'termMeta' and row.get('mode') not in ('freq','pitch'):
                continue
            if table == 'kanjiMeta' and row.get('mode') != 'freq':
                continue
            if not isinstance(row.get(keys[0]), str):
                raise ValueError(f'Invalid {table} record in {title}.')
            if last_key != (title, bank) or len(pending) >= 2048 or batch_bytes >= 1024 * 1024:
                flush()
            last_key = (title, bank)
            values = [row.get(key, fallback) for key, fallback in zip(keys, defaults)]
            raw = json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
            pending.append(raw)
            batch_bytes += len(raw)
            row_count += 1
            if row_count % 50000 == 0:
                progress(f'Reading {title} · {row_count:,} records')
        flush()
    if not seen.issuperset(selection):
        raise ValueError('The collection has changed. Choose it again.')
    return {title: installed[title] for title in selection
            if any(name == title and bank != 'tag' for name, bank in counters)}, skipped_images
