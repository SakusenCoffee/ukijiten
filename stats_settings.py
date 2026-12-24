"""Portable source configuration, separate from the reading ledger."""
import copy
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from app_paths import anki_collections, mokuro_history


def validate_url(value, schemes, label):
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise ValueError(f'Invalid {label} address.') from None
    if url.scheme not in schemes or not url.hostname or url.username or url.password:
        raise ValueError(f'Invalid {label} address.')
    return value.rstrip('/')


def _origin(address):
    url = urlsplit(address)
    return url.scheme, url.hostname, url.port or (443 if url.scheme == 'https' else 80)


def source_metrics(values):
    return {name: {key: value for key, value in fields.items() if key.startswith('include_')}
            for name, fields in values.items()}


class StatsSettings:
    def __init__(self, directory, *, auto_connect=True, cutoff_hour=0, private_collection=None):
        self.directory = Path(directory)
        self.private_collection = str(private_collection) if private_collection else ''
        self.path = self.directory / 'stats-sources.json'
        paths = anki_collections()
        history = mokuro_history()
        defaults = {
            'day': {'cutoff_hour': cutoff_hour},
            'gsm': {'enabled': auto_connect, 'url': 'ws://127.0.0.1:55000/ws/texthooker'},
            'gsm_history': {'enabled': False, 'path': ''},
            'mokuro_browser': {'enabled': auto_connect and history.is_file(), 'path': str(history)},
            'anki': {'enabled': False, 'backend': 'private' if self.private_collection else 'connect',
                     'url': 'http://127.0.0.1:8765', 'key': '', 'decks': [], 'paths': paths},
            'mokuro': {'enabled': False, 'paths': [],
                'webdav': {'enabled': False, 'webdav_server_url': '', 'webdav_username': '',
                           'webdav_password': '', 'webdav_token': ''},
                'google_drive': {'enabled': False, 'path': 'mokuro-reader/volume-data.json'},
                'mega': {'enabled': False, 'path': 'mokuro-reader/volume-data.json'},
                'onedrive': {'enabled': False, 'path': 'mokuro-reader/volume-data.json'},
                'local_folder': {'enabled': False, 'path': ''}},
            'files': {'enabled': True, 'paths': []},
            'ttsu': {'enabled': False, 'paths': [],'folder':''},
            'jpdb': {'enabled': False, 'paths': [],'include_activity':True,'include_anki_reviews':False},
            'renshuu': {'enabled': False, 'paths': [],'key':'','include_activity':True},
            'myanimelist': {'enabled': True, 'include_time': True},
            'anilist': {'enabled': True, 'include_time': True},
        }
        for name in ('gsm','mokuro','mokuro_browser','files','ttsu'):defaults[name].update(include_time=True,include_characters=True)
        defaults['anki']['include_time']=True
        legacy = self.directory / 'import-sources/mangaseedbox-connection.json'
        if legacy.exists():
            try:
                defaults['mokuro']['webdav'].update(json.loads(legacy.read_text()))
                defaults['mokuro']['webdav']['enabled'] = True
                defaults['mokuro']['enabled'] = True
            except (OSError, ValueError):
                pass
        try:
            saved = json.loads(self.path.read_text())
        except (OSError, ValueError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        saved = {name: value for name, value in saved.items() if isinstance(value, dict)}
        old_webdav = saved.pop('manga', None)
        mokuro = saved.get('mokuro', {})
        if old_webdav:
            mokuro['webdav'] = old_webdav
            mokuro['enabled'] = bool(mokuro.get('enabled') or old_webdav.get('enabled'))
            saved['mokuro'] = mokuro
        self.values = {name: dict(value, **saved.get(name, {})) for name, value in defaults.items()}
        for provider in ('webdav','google_drive','mega','onedrive','local_folder'):
            self.values['mokuro'][provider] = dict(defaults['mokuro'][provider], **mokuro.get(provider, {}))
        if not self.path.exists():
            # Preserve the existing personal deck selection during migration only.
            if (self.directory / 'reading-stats.sqlite3').exists() and paths:
                import sqlite3
                try:
                    from contextlib import closing
                    with closing(sqlite3.connect(self.directory / 'reading-stats.sqlite3')) as db:
                        decks = [row[0] for row in db.execute('SELECT deck FROM anki_deck_totals')]
                    self.values['anki']['decks'] = decks
                    self.values['anki']['enabled'] = bool(decks)
                    if decks:
                        self.values['anki']['backend'] = 'collection'
                except sqlite3.Error:
                    pass
            self.save(self.values)
        elif old_webdav:
            self.save(self.values)
        self._bind_private_collection(self.values['anki'])

    def _bind_private_collection(self, config):
        # Derived from the active learner. Neither a saved path nor a form
        # submission should be able to point this option at another profile.
        config.pop('private_path', None)
        if config.get('backend') == 'private':
            config['private_path'] = self.private_collection

    def public(self):
        values = copy.deepcopy(self.values)
        values['anki'].pop('private_path', None)
        values['anki']['key_saved'] = bool(values['anki'].pop('key', ''))
        values['renshuu']['key_saved']=bool(values['renshuu'].pop('key',''))
        for field in ('webdav_password', 'webdav_token'):
            values['mokuro']['webdav'][field+'_saved'] = bool(values['mokuro']['webdav'].pop(field, ''))
        return values

    def webdav_connection(self, draft, required=True):
        if not isinstance(draft, dict):
            raise ValueError('Invalid WebDAV connection.')
        saved = self.values['mokuro']['webdav']
        conf = {key: draft.get(key, old) for key, old in saved.items()}
        if not all(isinstance(value, str) for key, value in conf.items() if key != 'enabled'):
            raise ValueError('Invalid WebDAV connection.')
        address = conf['webdav_server_url'].strip().rstrip('/')
        if address:
            address = validate_url(address, ('http', 'https'), 'WebDAV')
            url = urlsplit(address)
            if url.scheme != 'https' and url.hostname not in ('localhost', '127.0.0.1', '::1'):
                raise ValueError('Use HTTPS for WebDAV.')
            if url.query or url.fragment:
                raise ValueError('Enter the WebDAV folder address without a query or fragment.')
        conf['webdav_server_url'] = address
        if _origin(saved['webdav_server_url']) != _origin(address):
            for key in ('webdav_password', 'webdav_token'):
                conf[key] = draft.get(key, '')
        if draft.get('webdav_token') and not draft.get('webdav_password'):
            conf['webdav_password'] = ''
        elif draft.get('webdav_password'):
            conf['webdav_token'] = ''
        if required and (not address or not (conf['webdav_password'] or conf['webdav_token'])):
            raise ValueError('Enter the WebDAV address and login.')
        return conf

    def anki_connection(self, draft):
        saved = self.values['anki']
        conf = dict(saved, **draft)
        self._bind_private_collection(conf)
        conf['url'] = validate_url(str(conf['url']), ('http', 'https'), 'AnkiConnect')
        if _origin(conf['url']) != _origin(saved['url']):
            conf['key'] = draft.get('key', '')
        return conf

    def save(self, incoming):
        values = copy.deepcopy(self.values)
        if not isinstance(incoming, dict):
            raise ValueError('Invalid source settings.')
        for name, fields in values.items():
            supplied = incoming.get(name, {})
            if not isinstance(supplied, dict):
                raise ValueError('Invalid source settings.')
            for field in fields:
                if field in supplied:
                    if isinstance(fields[field], dict):
                        if not isinstance(supplied[field], dict):
                            raise ValueError('Invalid connection settings.')
                        fields[field].update({key:value for key,value in supplied[field].items() if key in fields[field]})
                    else:
                        fields[field] = supplied[field]
            if name=='day':
                from study_day import validate_cutoff
                validate_cutoff(fields['cutoff_hour'])
                continue
            if type(fields['enabled']) is not bool:
                raise ValueError('Invalid source switch.')
            if any(type(value) is not bool for field,value in fields.items() if field.startswith('include_')):raise ValueError('Invalid data selection.')
        values['gsm']['url'] = validate_url(str(values['gsm']['url']), ('ws','wss'), 'GSM')
        anki_draft = self.anki_connection(incoming.get('anki', {}))
        values['anki'].update(url=anki_draft['url'], key=anki_draft['key'])
        if values['anki']['backend'] not in ('connect', 'collection', 'private'):
            raise ValueError('Choose an Anki connection type.')
        for source in ('anki','renshuu'):
            if not isinstance(values[source]['key'],str):raise ValueError('Invalid API key.')
        if not isinstance(values['ttsu']['folder'],str):raise ValueError('Invalid Ttsu export folder.')
        if not isinstance(values['mokuro_browser']['path'],str) or not values['mokuro_browser']['path'].strip():raise ValueError('Enter the Mokuro Browser history database path.')
        for source, field in [('anki', 'decks'), ('anki', 'paths'), ('mokuro', 'paths'), ('files', 'paths'),('ttsu','paths'),('jpdb','paths'),('renshuu','paths')]:
            items = values[source][field]
            if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
                raise ValueError('Invalid deck or file list.')
            values[source][field] = list(dict.fromkeys(item.strip() for item in items if item.strip()))
        anki = values['anki']
        anki.pop('private_path', None)
        if anki['enabled'] and not anki['decks']:
            raise ValueError('Select at least one Anki deck.')
        if anki['enabled'] and anki['backend'] == 'collection' and not anki['paths']:
            raise ValueError('Choose an Anki collection file.')
        if values['gsm_history']['enabled'] and not values['gsm_history']['path']:
            raise ValueError('Choose a GSM database.')
        mokuro = values['mokuro']
        for provider in ('webdav','google_drive','mega','onedrive','local_folder'):
            if type(mokuro[provider]['enabled']) is not bool:
                raise ValueError('Invalid Mokuro source switch.')
        mokuro['webdav'] = self.webdav_connection(incoming.get('mokuro', {}).get('webdav', {}),
                                                   mokuro['enabled'] and mokuro['webdav']['enabled'])
        if mokuro['enabled'] and mokuro['local_folder']['enabled'] and not mokuro['local_folder']['path']:
            raise ValueError('Choose the local Mokuro folder.')
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        with open(temporary, 'w', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            json.dump(values, stream, ensure_ascii=False, indent=2)
        os.chmod(temporary, 0o600)
        temporary.replace(self.path)
        self._bind_private_collection(anki)
        self.values = values
