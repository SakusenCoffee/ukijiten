"""Run Japanese OCR on a single pasted or dropped image."""
import base64
from collections import defaultdict
import io
import shutil

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QImage


def image_bytes(image, format='PNG'):
    data = QByteArray()
    buffer = QBuffer(data)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, format):
        return b''
    return bytes(data)


class ImageOcr(QObject):
    finished = Signal(object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.finished.connect(self.read_result)
        self.process.errorOccurred.connect(self.process_failed)
        self.timeout = QTimer(self, singleShot=True, interval=30000)
        self.timeout.timeout.connect(self.timed_out)
        self.size = ()
        self.preview = ''
        self.error = ''
        self.digest = ''

    def run(self, data, *, preview=False):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return False
        executable = shutil.which('tesseract')
        if not executable:
            self.finished.emit({}, 'Install Tesseract with Japanese language data to scan pasted images.')
            return False
        image = QImage.fromData(data)
        if image.isNull():
            self.finished.emit({}, 'Could not read the image.')
            return False
        if max(image.width(), image.height()) > 2400:
            image = image.scaled(2400, 2400, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.size = (image.width(), image.height())
        self.preview = base64.b64encode(image_bytes(image, 'JPEG')).decode('ascii') if preview else ''
        self.digest = ''
        if preview:
            from PIL import Image
            from screen_ocr_engine import manga_image_digest

            try:
                with Image.open(io.BytesIO(data)) as original:
                    self.digest = manga_image_digest(original)
            except (OSError, ValueError, Image.DecompressionBombError):
                pass
        payload = image_bytes(image)
        if not payload:
            self.finished.emit({}, 'Could not prepare the image.')
            return False
        self.error = ''
        self.process.start(executable, ['stdin', 'stdout', '-l', 'jpn+jpn_vert', '--psm', '3', 'tsv'])
        self.process.write(payload)
        self.process.closeWriteChannel()
        self.timeout.start()
        return True

    def timed_out(self):
        self.error = 'Image OCR timed out.'
        self.process.kill()

    def process_failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timeout.stop()
            self.preview = ''
            self.finished.emit({}, self.process.errorString())

    def read_result(self, code, _status):
        self.timeout.stop()
        text = bytes(self.process.readAllStandardOutput()).decode('utf-8', 'replace')
        error = bytes(self.process.readAllStandardError()).decode('utf-8', 'replace')
        result = {'data': text_lines(text, self.size), 'screenshot': self.preview, 'page_digest': self.digest}
        self.preview = ''
        self.finished.emit(result, self.error or ('Japanese OCR could not run. Check the Tesseract Japanese language data.'
                                                 if code or 'Failed loading language' in error and not result['data'] else ''))

    def close(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(500)


def text_lines(output, size):
    if not size:
        return []
    width, height = size
    lines = defaultdict(list)
    for row in output.splitlines():
        fields = row.split('\t', 11)
        if len(fields) != 12 or fields[0] != '5' or not fields[11].strip():
            continue
        try:
            x, y, w, h = map(int, fields[6:10])
        except ValueError:
            continue
        lines[tuple(fields[1:5])].append((x, y, x + w, y + h, fields[11].strip()))
    results = []
    for words in lines.values():
        x0 = min(word[0] for word in words) / width
        y0 = min(word[1] for word in words) / height
        x1 = max(word[2] for word in words) / width
        y1 = max(word[3] for word in words) / height
        box = dict(zip(('x1', 'y1', 'x2', 'y2', 'x3', 'y3', 'x4', 'y4'), (x0, y0, x1, y0, x1, y1, x0, y1)))
        results.append({'text': ''.join(word[4] for word in words), 'bounding_rect': box})
    return results
