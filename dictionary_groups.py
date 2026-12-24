"""Presets for the main dictionary catalog and its entry metadata sources."""

import json
import sqlite3


METADATA_KINDS = ('frequency', 'pitch')
METADATA_KEYS = frozenset(f'main_{kind}_{field}' for kind in METADATA_KINDS for field in ('order', 'paths'))


def dictionary_snapshot(dictionaries, preferences):
    snapshot = {'catalog': [[row['path'], row['enabled']] for row in dictionaries]}
    for kind in METADATA_KINDS:
        selected = preferences[f'main_{kind}_paths']
        order = preferences[f'main_{kind}_order'] or selected
        paths = [row['path'] for row in dictionaries if row[kind]]
        ordered = ordered_members(order, paths)
        snapshot[kind] = {'order': ordered, 'paths': [path for path in ordered if path in selected]}
    return snapshot


def ordered_members(order, available):
    """Keep the user's order together, underneath any newly installed sources."""
    present = set(available)
    ranked = set(order)
    return [path for path in available if path not in ranked] + [path for path in order if path in present]


def resolve_group(saved, current):
    """Merge a saved preset with the installed catalog without changing global settings."""
    enabled = dict(saved['catalog'])
    order = ordered_members(enabled, [row[0] for row in current['catalog']])
    resolved = {'catalog': [[path, enabled.get(path, False)] for path in order]}
    for kind in METADATA_KINDS:
        previous, live = saved[kind], current[kind]
        paths = ordered_members(previous['order'], live['order'])
        selected = set(previous['paths'])
        resolved[kind] = {'order': paths, 'paths': [path for path in paths if path in selected]}
    return resolved


def lookup_sources(group, catalog):
    ids = {row['path']: row['id'] for row in catalog if row['terms']}
    enabled = tuple(ids[path] for path, active in group['catalog'] if active and path in ids)
    return enabled, tuple(tuple(group[kind]['paths']) for kind in METADATA_KINDS)


class DictionaryGroups:
    def __init__(self, db):
        self.db = db

    def load(self):
        row = self.db.execute("SELECT value FROM settings WHERE key='dictionary_groups'").fetchone()
        return json.loads(row[0]) if row else {'selected': '', 'groups': {}}

    def store(self, data):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES ('dictionary_groups', ?)",
                        (json.dumps(data, ensure_ascii=False),))

    def ensure_selected(self, current):
        """Migrate an unnamed setup once. The live catalog is the editable copy."""
        data = self.load()
        groups = data['groups']
        if data['selected'] in groups:
            return
        selected = next((name for name, group in groups.items()
                         if resolve_group(group, current) == current), None)
        if not selected:
            taken = {name.casefold() for name in groups}
            selected = 'Main'
            number = 1
            while selected.casefold() in taken:
                number += 1
                selected = f'Main {number}'
            groups[selected] = current
        data['selected'] = selected
        self.store(data)

    def summary(self, current=None):
        data = self.load()
        active = data['selected']
        result = {'selected': active, 'names': list(data['groups'])}
        if current is not None:
            saved = data['groups'].get(active)
            result['dirty'] = saved is not None and resolve_group(saved, current) != current
        return result

    @staticmethod
    def checked_name(name, groups, previous=None):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError('Enter a preset name of up to 80 characters.')
        name = name.strip()
        if any(key != previous and key.casefold() == name.casefold() for key in groups):
            raise ValueError('A preset with this name already exists.')
        return name

    def save(self, name, current, *, overwrite=False):
        data = self.load()
        if overwrite:
            if name != data['selected'] or name not in data['groups']:
                raise ValueError('The selected preset changed. Choose it again before saving.')
        else:
            name = self.checked_name(name, data['groups'])
        data['groups'][name] = current
        data['selected'] = name
        with self.db:
            self.store(data)

    def rename(self, previous, name):
        data = self.load()
        if not isinstance(previous, str) or previous not in data['groups']:
            raise ValueError('This dictionary preset is unavailable.')
        name = self.checked_name(name, data['groups'], previous)
        data['groups'] = {name if key == previous else key: value for key, value in data['groups'].items()}
        if data['selected'] == previous:
            data['selected'] = name
        with self.db:
            self.store(data)
        return name

    def remove(self, name, current, popup_settings):
        data = self.load()
        if not isinstance(name, str) or name not in data['groups']:
            raise ValueError('This dictionary preset is unavailable.')
        if len(data['groups']) == 1:
            raise ValueError('Keep at least one dictionary preset.')
        del data['groups'][name]
        if data['selected'] == name:
            data['selected'] = next(iter(data['groups']))
            self._apply(data, current, popup_settings)
        else:
            with self.db:
                self.store(data)
        return data['selected']

    def apply(self, name, current, popup_settings):
        data = self.load()
        if not isinstance(name, str) or name not in data['groups']:
            raise ValueError('This dictionary preset is unavailable.')
        data['selected'] = name
        self._apply(data, current, popup_settings)

    def _apply(self, data, current, popup_settings):
        resolved = resolve_group(data['groups'][data['selected']], current)
        metadata = {f'main_{kind}_{field}': resolved[kind][field]
                    for kind in METADATA_KINDS for field in ('paths', 'order')}

        originals = {key: popup_settings.values[key] for key in METADATA_KEYS}
        preferences_written = False
        try:
            with self.db:
                self.db.executemany('UPDATE dictionaries SET sort_order=?, enabled=? WHERE path=?',
                                    [(i, int(active), path) for i, (path, active) in enumerate(resolved['catalog'])])
                self.store(data)
                popup_settings.values.update(metadata)
                popup_settings.save()
                preferences_written = True
        except (OSError, sqlite3.Error):
            popup_settings.values.update(originals)
            if preferences_written:
                popup_settings.save()
            raise
