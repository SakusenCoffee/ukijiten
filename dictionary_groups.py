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

    def summary(self, current):
        data = self.load()
        selected = data['selected']
        saved = data['groups'].get(selected)
        return {'selected': selected, 'names': list(data['groups']),
                'changed': bool(saved and resolve_group(saved, current) != current)}

    def save(self, name, current, overwrite=False):
        data = self.load()
        if overwrite:
            if name != data['selected'] or name not in data['groups']:
                raise ValueError('Select the group to overwrite.')
        elif not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError('Enter a group name of up to 80 characters.')
        else:
            name = name.strip()
            if any(existing.casefold() == name.casefold() for existing in data['groups']):
                raise ValueError('A group with this name already exists.')
        data['groups'][name] = current
        data['selected'] = name
        with self.db:
            self.store(data)

    def apply(self, name, current, popup_settings):
        data = self.load()
        if not isinstance(name, str) or (name and name not in data['groups']):
            raise ValueError('This dictionary group is unavailable.')
        data['selected'] = name
        if not name:
            with self.db:
                self.store(data)
            return

        resolved = resolve_group(data['groups'][name], current)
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
