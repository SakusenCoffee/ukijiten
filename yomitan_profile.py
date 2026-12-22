"""Read Ukijiten's overlay profile without launching Electron or opening its database for writes.

Chrome extension settings are serialized JSON in LevelDB. Only the 'options' key in
the overlay's dedicated extension store is of interest. Never open a user's browser
profile, acquire the writer's lock or touch the overlay's journal. Exported Yomitan
options files work independently of this adapter.
"""
from pathlib import Path
import json
import os
import struct

LIMIT = 16 * 1024 * 1024


def _number(data, offset):
    value = 0
    for shift in range(0, 64, 7):
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if not byte & 128:
            return value, offset
    raise ValueError('Bad length')


def _string(data, offset):
    size, start = _number(data, offset)
    end = start + size
    if end > len(data):
        raise ValueError('Truncated value')
    return data[start:end], end


def _journal(data):
    # Reassemble fragmented records at 32 KiB journal block boundaries.
    partial = bytearray()
    for offset in range(0, len(data), 32768):
        end = min(offset + 32768, len(data))
        while offset + 7 <= end:
            size, kind = struct.unpack_from('<HB', data, offset + 4)
            offset += 7
            if not kind or offset + size > end:
                break
            if kind in (1, 2):
                partial.clear()
            partial.extend(data[offset:offset + size])
            offset += size
            if kind in (1, 4) and len(partial) >= 12:
                seq, count = struct.unpack_from('<QI', partial)
                pos = 12
                for index in range(count):
                    flag = partial[pos]
                    key, pos = _string(partial, pos + 1)
                    value = None
                    if flag == 1:
                        value, pos = _string(partial, pos)
                    elif flag:
                        raise ValueError('Bad record')
                    if key == b'options':
                        yield seq + index, value
                partial.clear()


def _block(data, handle):
    offset, pos = _number(handle, 0)
    size, _ = _number(handle, pos)
    if offset + size + 5 > len(data):
        raise ValueError('Truncated table')
    block = data[offset:offset + size]
    if data[offset + size] == 1:
        import ctypes
        from ctypes.util import find_library
        name = find_library('snappy')
        if not name:
            raise ValueError('No Snappy support')
        library = ctypes.CDLL(name)
        length = ctypes.c_size_t()
        if library.snappy_uncompressed_length(block, ctypes.c_size_t(size), ctypes.byref(length)) or length.value > LIMIT:
            raise ValueError('Bad compressed block')
        output = ctypes.create_string_buffer(length.value)
        if library.snappy_uncompress(block, ctypes.c_size_t(size), output, ctypes.byref(length)):
            raise ValueError('Invalid compressed block')
        block = output.raw
    elif data[offset + size]:
        raise ValueError('Unknown compression')
    pos, previous = 0, b''
    end = len(block) - 4 * (1 + struct.unpack_from('<I', block, len(block) - 4)[0])
    while pos < end:
        shared, pos = _number(block, pos)
        suffix, pos = _number(block, pos)
        length, pos = _number(block, pos)
        if pos + suffix + length > end or shared > len(previous):
            raise ValueError('Bad block length')
        key = previous[:shared] + block[pos:pos + suffix]
        pos += suffix
        yield key, block[pos:pos + length]
        previous = key
        pos += length


def _table(data):
    if len(data) < 48 or data[-8:] != bytes.fromhex('57fb808b247547db'):
        return
    _, pos = _number(data, len(data) - 48)
    _, pos = _number(data, pos)
    for key, handle in _block(data, data[pos:]):
        if key[:-8] < b'options':
            continue
        for k, value in _block(data, handle):
            if k[:-8] == b'options':
                tag, = struct.unpack('<Q', k[-8:])
                yield tag >> 8, value if tag & 255 else None
        if key[:-8] > b'options':
            break


def profile_in(directory):
    best = (-1, None)
    for suffix, read in (('log', _journal), ('ldb', _table)):
        for path in directory.glob('*.' + suffix):
            try:
                with path.open('rb') as stream:
                    data = stream.read(LIMIT + 1)
                if len(data) > LIMIT:
                    continue
                for record in read(data):
                    if record[0] > best[0]:
                        best = record
            except (OSError, ValueError, IndexError, struct.error, AttributeError):
                continue
        # The current journal contains only unflushed writes, newer than tables.
        if best[0] >= 0:
            break
    if not best[1]:
        return None
    return parse_profile(best[1])


def parse_profile(data):
    options = json.loads(data)
    if isinstance(options, str):
        options = json.loads(options)
    if not isinstance(options, dict) or not options.get('profiles'):
        return None
    profile = options['profiles'][options.get('profileCurrent', 0)]
    return profile.get('options', {})


def overlay_profile():
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')
    for folder in ('ukijiten-overlay', 'gsm_overlay'):
        directory = config/folder/'Local Extension Settings'
        for store in directory.glob('*'):
            try:
                profile = profile_in(store)
                if profile and 'anki' in profile:
                    return profile
            except (ValueError, TypeError, KeyError, AttributeError, IndexError, OSError):
                continue
    return None


def term_formats(profile):
    anki = (profile or {}).get('anki') or {}
    formats = []
    for item in anki.get('cardFormats') or [anki.get('terms')]:
        if not item or item.get('type', 'term') != 'term' or not item.get('deck') or not item.get('model'):
            continue
        fields = {name: str(data.get('value', '') if isinstance(data, dict) else data)
                  for name, data in (item.get('fields') or {}).items()}
        if fields:
            formats.append({'name': item.get('name') or item['model'], 'deck': item['deck'],
                            'model': item['model'], 'fields': fields, 'tags': ' '.join(anki.get('tags') or [])})
    return formats
