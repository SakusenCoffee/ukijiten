"""Local learning profiles. Existing installations keep their original ledger in place."""
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
from uuid import uuid4


def profile_name(value):
    if not isinstance(value, str):
        raise ValueError('Enter a profile name.')
    name = unicodedata.normalize('NFC', value.strip())
    if not name or len(name) > 48 or any(unicodedata.category(c) in ('Cc', 'Cs') for c in name):
        raise ValueError('Enter a name with 1 to 48 characters.')
    return name


class LearningProfiles:
    """Names are display text only. An immutable ID locates each private directory."""

    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / 'learning-profiles.json'
        self.names = {'main': 'Main'}
        self.active = 'main'
        self.invalid = False
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            names = saved['names']
            if not isinstance(names, dict) or 'main' not in names or saved['active'] not in names:
                raise ValueError
            if any(key != 'main' and not re.fullmatch('[a-f0-9]{32}', key) for key in names):
                raise ValueError
            self.names = {key: profile_name(value) for key, value in names.items()}
            self.active = saved['active']
        except FileNotFoundError:
            pass
        except (KeyError, TypeError, ValueError, OSError):
            # A broken registry must never cause the next edit to erase profile names.
            self.invalid = True

    def directory(self, identifier):
        if identifier == 'main':
            return self.root
        if not isinstance(identifier, str) or not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('Unknown profile.')
        return self.root / 'profiles' / identifier

    def public(self):
        return {'active': self.active, 'names': dict(self.names)}

    def plan(self, request):
        if self.invalid:
            raise ValueError('Could not read learning-profiles.json. Your profiles were kept.')
        if not isinstance(request, dict) or request.get('active') != self.active:
            raise ValueError('The active profile changed. Reopen Profile and try again.')
        action = request.get('action')
        names = dict(self.names)
        if action == 'switch':
            identifier = request.get('id')
            if not isinstance(identifier, str) or identifier not in names:
                raise ValueError('Unknown profile.')
        elif action in ('create', 'rename'):
            identifier = uuid4().hex if action == 'create' else self.active
            name = profile_name(request.get('name'))
            if any(name.casefold() == other.casefold() for key, other in names.items() if key != identifier):
                raise ValueError('A profile with that name already exists.')
            names[identifier] = name
        else:
            raise ValueError('Unknown profile action.')
        return identifier, names

    def commit(self, active, names):
        self.root.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(dir=self.root, mode='w', encoding='utf-8', delete=False)
        temporary = Path(stream.name)
        try:
            with stream:
                json.dump({'active': active, 'names': names}, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
        self.active, self.names = active, names


def widget_layout(value):
    """None follows available services. An explicitly empty layout stays empty."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 64:
        raise ValueError('Invalid widget layout.')
    result, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError('Invalid widget.')
        key, width = item.get('id'), item.get('width')
        if (not isinstance(key, str) or not re.fullmatch(r'[a-z][a-zA-Z0-9_-]{0,48}', key)
                or key in seen or type(width) is not int or width not in (1, 2, 4)):
            raise ValueError('Invalid widget layout.')
        result.append({'id': key, 'width': width})
        seen.add(key)
    return result
