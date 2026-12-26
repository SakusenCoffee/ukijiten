"""On-demand catalog of open Yomitan dictionaries. Only catalog IDs reach the UI."""
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
import tempfile
from threading import Event, Thread
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile

from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices

SOURCES = {
    'JMdict': ('yomidevs/jmdict-yomitan', {
        'JMdict_english': 'JMdict',
        'JMdict_english_with_examples': 'JMdict with examples',
        'JMdict_english_without_proper_names': 'JMdict without proper names',
        'JMnedict': 'JMnedict · Proper names',
        'KANJIDIC_english': 'KANJIDIC · Kanji',
    }),
    'Jitendex': ('stephenmk/stephenmk.github.io', {'jitendex-yomitan': 'Jitendex'}),
}
CREDITS = {
    'JMdict': ('J. W. Breen & EDRDG', 'https://www.edrdg.org/edrdg/newlic.html'),
    'Jitendex': ('Stephen Kraus', 'https://jitendex.org/pages/legal.html'),
    'Wiktionary': ('Wiktionary contributors · WTY', 'https://huggingface.co/datasets/daxida/wty-release'),
}
WTY = 'https://yomidevs.github.io/wiktionary-to-yomitan/release_metadata_yomitan.json'
LANGUAGE = re.compile('[a-z]{2,8}(?:-[a-z]{2,8}){0,2}')
MIB = 1024 * 1024


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith('https://'):
            raise ValueError('The download requires HTTPS.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url):
    return build_opener(SecureRedirect).open(Request(url, headers={'User-Agent': 'Ukijiten/1.0'}), timeout=20)


@dataclass(frozen=True)
class Release:
    key: str
    name: str
    provider: str
    source: str
    target: str
    version: str
    size: str
    url: str
    checksum: str = ''


def releases(provider, data):
    if provider == 'Wiktionary':
        version = data['date']
        for kind, suffix in [('main', ''), ('glossary', '-gloss')]:
            name = 'Wiktionary' if not suffix else 'Wiktionary · Short translations'
            for src, row in data['dicts'][kind]['sources'].items():
                for dst, size in row['targets'].items():
                    if LANGUAGE.fullmatch(src) and LANGUAGE.fullmatch(dst):
                        key = f'wty-{src}-{dst}{suffix}'
                        url = f'https://huggingface.co/datasets/daxida/wty-release/resolve/main/latest/dict/{src}/{dst}/{key}.zip'
                        yield Release(key, name, provider, src, dst, version, size, url)
        return
    repo, names = SOURCES[provider]
    version = data['tag_name']
    if not re.fullmatch(r'[0-9][0-9.-]{1,30}', version):
        raise ValueError('Unexpected release tag')
    assets = {item['name']: item for item in data['assets']}
    for key, name in names.items():
        asset = assets.get(key + '.zip')
        if asset:
            url = f'https://github.com/{repo}/releases/download/{version}/{key}.zip'
            yield Release(key, name, provider, 'ja', 'en', version,
                          f"{asset['size']/MIB:.1f} MiB", url, asset.get('digest') or '')


def catalog():
    items, unavailable = {}, []
    urls = {k: f'https://api.github.com/repos/{repo}/releases/latest' for k, (repo, _) in SOURCES.items()}
    urls['Wiktionary'] = WTY
    for provider, url in urls.items():
        try:
            with open_url(url) as response:
                data = json.loads(response.read(2 * MIB))
            found = {item.key: item for item in releases(provider, data)}
            if not found:
                raise ValueError('No releases')
            items.update(found)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, HTTPException):
            unavailable.append(provider)
    return items, unavailable


def download(item, directory, cancel, progress):
    directory.mkdir(parents=True, exist_ok=True)
    digest = sha256()
    path = None
    try:
        with open_url(item.url) as response, tempfile.NamedTemporaryFile(
                dir=directory, suffix='.part', delete=False) as output:
            path = Path(output.name)
            total = int(response.headers.get('Content-Length', 0))
            last = 0
            while block := response.read(256 * 1024):
                if cancel.is_set():
                    raise InterruptedError('Download cancelled.')
                if max(total, output.tell() + len(block)) > 512 * MIB:
                    raise ValueError('Download exceeds 512 MiB.')
                output.write(block)
                digest.update(block)
                if time.monotonic() - last > .2:
                    last = time.monotonic()
                    progress(f'{output.tell()/MIB:.1f} MiB / {item.size}')
            if total and output.tell() != total:
                raise ValueError('Incomplete download.')
        if item.checksum and item.checksum != 'sha256:' + digest.hexdigest():
            raise ValueError('Download checksum mismatch.')
        with zipfile.ZipFile(path) as archive:
            sizes = [f.file_size for f in archive.infolist()]
            if sum(sizes) > 3072 * MIB or max(sizes, default=0) > 128 * MIB:
                raise ValueError('Dictionary exceeds the import size limit.')
            if archive.getinfo('index.json').file_size > MIB or not json.loads(archive.read('index.json')).get('title'):
                raise ValueError('Invalid dictionary index.')
            if not any(re.fullmatch(r'(term|kanji)_bank_\d+\.json', name) for name in archive.namelist()):
                raise ValueError('No dictionary entries found.')
        return path
    except Exception:
        if path:
            path.unlink(missing_ok=True)
        raise


class DownloadManager(QObject):
    changed = Signal()
    completed = Signal(object)
    progress = Signal(str)

    def __init__(self, manager, directory):
        super().__init__(manager)
        self.manager = manager
        self.directory = directory
        self.items = {}
        self.unavailable = []
        self.phase = self.message = ''
        self.current = None
        self.cancel = Event()
        self.completed.connect(self._finish)
        self.progress.connect(self._progress)
        manager.import_finished.connect(self._imported)

    def state(self, source, target):
        sources = sorted({i.source for i in self.items.values()})
        if sources and source not in sources:
            source = 'ja' if 'ja' in sources else sources[0]
        options = [i for i in self.items.values() if i.source == source]
        targets = sorted({i.target for i in options})
        if targets and target not in targets:
            target = 'en' if 'en' in targets else targets[0]
        installed = dict(self.manager.db.execute('SELECT path,stamp FROM dictionaries'))
        rows = []
        for item in options:
            if item.target != target:
                continue
            path = str(self.directory / (item.key + '.zip'))
            stamp = installed.get(path) or ''
            rows.append(dict(key=item.key, name=item.name, size=item.size, version=item.version,
                             credit=CREDITS[item.provider][0], installed=path in installed,
                             latest=stamp.endswith(':release:' + item.version)))
        return dict(source=source, target=target, sources=sources, targets=targets, rows=rows,
                    phase=self.phase, message=self.message, unavailable=self.unavailable)

    def action(self, action, key):
        if action == 'credits' and key in self.items:
            QDesktopServices.openUrl(QUrl(CREDITS[self.items[key].provider][1]))
            return
        if action == 'cancel' and self.phase == 'downloading':
            self.cancel.set()
            self._progress('Cancelling…')
            return
        if self.phase:
            return
        if action == 'refresh':
            self.phase = 'loading'
            self._progress('Checking for new releases…' if self.items else 'Loading…')
            self._start(catalog)
        elif action == 'install' and key in self.items:
            self.current = item = self.items[key]
            self.cancel.clear()
            self.phase = 'downloading'
            self._progress('Connecting…')
            self._start(lambda: download(item, self.directory, self.cancel, self.progress.emit))

    def _start(self, task):
        def run():
            try:
                result = task()
            except Exception as error:
                result = error
            self.completed.emit(result)
        Thread(target=run, daemon=True).start()

    @Slot(str)
    def _progress(self, message):
        self.message = f'{self.current.name} · {message}' if self.current else message
        self.changed.emit()

    @Slot(object)
    def _finish(self, result):
        phase, self.phase = self.phase, ''
        if isinstance(result, Exception):
            self.message = 'Download cancelled.' if isinstance(result, InterruptedError) else f'{result}. Try again.'
        elif phase == 'loading':
            items, self.unavailable = result
            if items:
                self.items = items
            self.message = '' if items else 'Could not refresh the catalog. Check your connection.'
        elif self.cancel.is_set() or self.manager.import_thread is not None:
            result.unlink(missing_ok=True)
            self.message = 'Download cancelled.' if self.cancel.is_set() else 'Another import is running. Try again shortly.'
        else:
            self.phase = 'indexing'
            self._progress('Indexing…')
            self.manager.import_paths([result], destination=self.directory / (self.current.key + '.zip'),
                                      revision=self.current.version)
            return
        self.current = None
        self.changed.emit()

    @Slot()
    def _imported(self):
        if self.phase == 'indexing':
            self.phase = ''
            self.message = self.manager.worker.error or f'{self.current.name} installed.'
            self.current = None
        self.changed.emit()
