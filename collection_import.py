"""User-selected Yomitan export previews and background collection imports."""
import hashlib
from pathlib import Path
import tempfile
from threading import Event

from PySide6.QtCore import QObject, QStandardPaths, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from yomitan_collection import convert, preview
from yomitan_goldendict import Importer


def identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class CollectionImporter(QObject):
    progress = Signal(str)
    finished = Signal(str)

    def __init__(self, path, stamp, selection, directory, cancel):
        super().__init__()
        self.path, self.stamp, self.selection = path, stamp, selection
        self.directory, self.cancel = directory, cancel
        self.error = ''

    def run(self):
        count = 0
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.directory) as folder:
                if identity(self.path) != self.stamp:
                    raise ValueError('Collection changed. Choose the file again.')
                archives, skipped = convert(self.path, self.selection, Path(folder), self.cancel, self.progress.emit)
                if identity(self.path) != self.stamp:
                    raise ValueError('Collection changed. Choose the file again.')
                errors = []
                for title, path in archives.items():
                    if self.cancel.is_set():
                        raise InterruptedError()
                    # Keep generated names independent of the title supplied by the file.
                    target = self.directory / (hashlib.sha256(title.encode()).hexdigest() + '.zip')
                    self.progress.emit(f'Indexing {title}… ({count + 1}/{len(archives)})')
                    worker = Importer([path], destination=target, revision=self.selection[title])
                    worker.run()
                    if worker.error:
                        errors.append(f'{title}: {worker.error}')
                    else:
                        count += 1
                message = f'Imported {count} of {len(self.selection)} dictionaries.'
                if skipped:
                    message += f' Skipped {skipped} unsupported images.'
                if len(archives) < len(self.selection):
                    message += ' Some dictionaries contained no supported records.'
                if errors:
                    self.error = errors[0]
                    message += ' ' + self.error
        except InterruptedError:
            message = f'Cancelled. {count} dictionaries imported.'
        except Exception as error:
            self.error = str(error)
            message = f'Import stopped. {count} dictionaries imported. {error}'
        self.finished.emit(message)


class CollectionImport(QObject):
    changed = Signal()
    inspected = Signal(object)

    def __init__(self, manager, directory):
        super().__init__(manager)
        self.manager = manager
        self.directory = directory
        self.phase = self.message = ''
        self.path = self.stamp = None
        self.items = {}
        self.cancel = Event()
        self.inspected.connect(self._inspected)
        manager.import_finished.connect(self._finished)
        manager.statusBar().messageChanged.connect(self._progress)
        self.downloads = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
                              or Path.home() / 'Downloads')
        self.latest = None

    def installed(self):
        return {name for name, in self.manager.db.execute('SELECT title FROM dictionaries')}

    def state(self):
        existing = self.installed()
        return dict(phase=self.phase, message=self.message, latest=self.latest.name if self.latest else '',
                    file=self.path.name if self.path else '',
                    rows=[dict(title=title, version=revision, installed=title in existing)
                          for title, revision in self.items.items()])

    def action(self, parent, action, selected):
        if action == 'cancel':
            self.cancel.set()
            return
        if self.phase:
            return
        if action == 'open':
            try:
                self.latest = max((p for p in self.downloads.glob('yomitan-dictionaries-*.json')
                                   if p.is_file() and not p.is_symlink()),
                                  key=lambda p: p.stat().st_mtime_ns, default=None)
            except OSError:
                self.latest = None
            self.changed.emit()
            return
        if action in ('choose', 'latest'):
            if action == 'choose':
                name, _ = QFileDialog.getOpenFileName(parent, 'Choose Yomitan dictionary collection',
                                                     str(self.downloads), 'Dictionary collection (*.json)')
                if not name:
                    return
                path = Path(name)
            elif self.latest:
                path = self.latest
            else:
                return
            self.cancel.clear()
            self.phase, self.message = 'reading', 'Reading dictionary names…'
            self.path, self.items = path, {}
            self.changed.emit()

            def read_names():
                try:
                    result = identity(path), preview(path, self.cancel)
                except Exception as error:
                    result = error
                self.inspected.emit(result)
            QThreadPool.globalInstance().start(read_names)
        elif action == 'import' and self.path and isinstance(selected, list):
            chosen = {name for name in selected if isinstance(name, str)} - self.installed()
            selection = {k: v for k, v in self.items.items() if k in chosen}
            if not selection:
                self.message = 'No new dictionaries selected.'
            elif self.manager.import_thread is not None:
                self.message = 'Another import is running. Try again when it finishes.'
            else:
                self.cancel.clear()
                self.phase, self.message = 'indexing', 'Reading dictionary records…'
                worker = CollectionImporter(self.path, self.stamp, selection, self.directory, self.cancel)
                self.manager.start_import(worker)
            self.changed.emit()

    @Slot(object)
    def _inspected(self, result):
        self.phase = self.message = ''
        if isinstance(result, Exception):
            self.message = 'Cancelled.' if isinstance(result, InterruptedError) else str(result)
        else:
            self.stamp, self.items = result
        self.changed.emit()

    @Slot(str)
    def _progress(self, message):
        if self.phase == 'indexing':
            self.message = message
            self.changed.emit()

    @Slot()
    def _finished(self):
        if self.phase == 'indexing':
            self.phase = ''
        self.changed.emit()
