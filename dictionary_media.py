"""Read image members from registered dictionaries without extracting ZIP files."""
import base64
import io
from pathlib import Path
import zipfile
import zlib

from PIL import Image

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 24_000_000


def image_data(archive, member):
    if (not member or len(member) > 1024 or '\\' in member or ':' in member or '\x00' in member
            or member.startswith('/') or '..' in member.split('/')):
        return ''
    name = member.removeprefix('./')
    info = archive.getinfo(name)
    if info.is_dir() or not 0 < info.file_size <= MAX_BYTES or info.compress_size > MAX_BYTES:
        return ''
    data = archive.read(info)
    if name.lower().endswith('.svg'):
        # Browser image context only. Never put dictionary SVG markup into the DOM.
        if b'<svg' not in data[:4096]:
            return ''
        mime = 'image/svg+xml'
    else:
        with Image.open(io.BytesIO(data), formats=['PNG', 'JPEG', 'GIF', 'WEBP', 'BMP']) as image:
            if image.width * image.height > MAX_PIXELS:
                return ''
            mime = Image.MIME.get(image.format)
            if not mime:
                return ''
    return f'data:{mime};base64,' + base64.b64encode(data).decode('ascii')


class DictionaryImages:
    """Single-worker reader. Reuse one ZIP directory during a burst of lookups."""
    def __init__(self):
        self.archive = self.identity = None

    def read(self, path, member):
        try:
            file = Path(path)
            stat = file.stat()
            identity = (file, stat.st_ino, stat.st_size, stat.st_mtime_ns)
            if self.identity != identity:
                self.close()
                self.archive = zipfile.ZipFile(file)
                self.identity = identity
            return image_data(self.archive, member)
        except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile, EOFError,
                zlib.error, Image.DecompressionBombError):
            return ''

    def close(self):
        if self.archive:
            self.archive.close()
        self.archive = self.identity = None
