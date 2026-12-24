"""Small, shared folder index: never decode thousands of images just to list them."""
import os
from pathlib import Path
from time import time_ns
from PySide6.QtGui import QImageReader


# Covers coarse timestamps on removable media as well as subsecond OS ticks.
STAMP_WINDOW_NS = 2_000_000_000


class MediaCatalog:
    def __init__(self):
        self.extensions = {'.' + bytes(fmt).decode().lower() for fmt in QImageReader.supportedImageFormats()}
        self._cache = {}

    def files(self, folder):
        folder = str(Path(folder).expanduser().resolve())
        try:
            stat = os.stat(folder)
            stamp = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            cached = self._cache.get(folder)
            if cached and cached[0] == stamp:
                return list(cached[1])
            # A second change made in the same filesystem tick can have an
            # identical stamp. Cache only scans started after that tick.
            settled = time_ns() - max(stat.st_mtime_ns, stat.st_ctime_ns) >= STAMP_WINDOW_NS
            with os.scandir(folder) as entries:
                files = sorted((entry.path for entry in entries
                    if Path(entry.name).suffix.lower() in self.extensions and entry.is_file()), key=str.casefold)
            self._cache.pop(folder, None)
            if not settled:
                return files
            # Bound memory when switching between many different folders.
            if len(self._cache) >= 8:
                self._cache.pop(next(iter(self._cache)))
            self._cache[folder] = (stamp, tuple(files))
            return files
        except OSError:
            return []

    @staticmethod
    def readable(path):
        return QImageReader(path).canRead()
