"""Shared desktop locations for Ukijiten, its workers and optional data sources."""
import os
from pathlib import Path


def _root(variable, default):
    value = Path(os.environ.get(variable, ''))
    return value if value.is_absolute() else Path.home() / default


def _resolve(root, legacy, name):
    # Keep an existing install usable after a desktop/session change. A path
    # in the preferred root always wins, including an intentionally empty one.
    candidate, old = root / name, Path.home() / legacy / name
    return old if old != candidate and not candidate.exists() and old.exists() else candidate


def config_path(name):
    return _resolve(_root('XDG_CONFIG_HOME', '.config'), '.config', name)


def data_path(name):
    return _resolve(_root('XDG_DATA_HOME', '.local/share'), '.local/share', name)


def gsm_directory():
    if value := os.environ.get('GSM_DATA_DIR'):
        return Path(value).expanduser()
    return config_path('GameSentenceMiner')


def mokuro_history():
    return data_path('mokuro-browser/reading-history.sqlite3')


def anki_roots():
    home = Path.home()
    return tuple(dict.fromkeys((
        _root('XDG_DATA_HOME', '.local/share') / 'Anki2',
        home / '.local/share/Anki2',
        home / '.var/app/net.ankiweb.Anki/data/Anki2',
        home / 'Library/Application Support/Anki2',
        home / 'snap/anki-woodrow/common/.local/share/Anki2',
    )))


def anki_collections():
    roots = (*anki_roots(), data_path('anki-sync-server/data'))
    return sorted({str(path) for root in roots for path in root.glob('*/collection.anki2') if path.is_file()})
