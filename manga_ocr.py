"""Tab-scoped manga capture with a local OCR worker."""
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from manga_browser import BROWSERS, MangaBrowser
from desktop_support import native_capture_python
from image_ocr import ImageOcr


ROOT = Path(__file__).resolve().parent
PAGE_SCRIPT = (ROOT / 'manga_browser_page.js').read_text(encoding='utf-8')
SHORTCUT = re.compile(r'(Ctrl\+)?(Alt\+)?(Shift\+)?(Meta\+)?(?:Key[A-Z]|Digit\d|F(?:[1-9]|1\d|2[0-4])|Arrow(?:Left|Right|Up|Down)|Space|Enter|Backquote|BracketLeft|BracketRight|Comma|Period|Slash|Semicolon|Quote|Minus|Equal|Backslash|Numpad\w+)')
JAPANESE = re.compile(r'[\u3041-\u309f\u30a0-\u30ff\u3400-\u9fff\uf900-\ufaff]')
DEFAULTS = {'source': 'desktop', 'monitor': 'all', 'desktop_overlay': True, 'browser': 'brave', 'mode': 'image', 'auto': False, 'overlay': True,
            'yomitan': False, 'hotkey': 'Alt+Shift+KeyM', 'areas': ()}
MODIFIERS = {'CTRL': 'Ctrl', 'ALT': 'Alt', 'SHIFT': 'Shift', 'META': 'Meta'}
NATIVE_KEYS = {'LEFT': 'ArrowLeft', 'RIGHT': 'ArrowRight', 'UP': 'ArrowUp', 'DOWN': 'ArrowDown',
               'GRAVE': 'Backquote', 'LEFTBRACE': 'BracketLeft', 'RIGHTBRACE': 'BracketRight',
               'DOT': 'Period', 'APOSTROPHE': 'Quote', 'KPENTER': 'NumpadEnter', 'KPDOT': 'NumpadDecimal',
               'KPSLASH': 'NumpadDivide', 'KPASTERISK': 'NumpadMultiply', 'KPMINUS': 'NumpadSubtract',
               'KPPLUS': 'NumpadAdd'}


class MangaOcr(QObject):
    changed = Signal()
    recognized = Signal(str, str)
    preview = Signal(str)

    def __init__(self, directory, python_path, hotkey_available, parent, observe_keyboard=None, overlay=None):
        super().__init__(parent)
        self.path = Path(directory) / 'manga-ocr.json'
        self.python_path = python_path
        self.hotkey_available = hotkey_available
        self.can_start = lambda: True
        self.observe_keyboard = observe_keyboard
        self.overlay = overlay
        if overlay:
            overlay.changed.connect(self.changed)
        self.modifiers = set()
        self.settings = DEFAULTS.copy()
        try:
            saved = json.loads(self.path.read_text())
            for key in DEFAULTS:
                self.save_option(key, saved.get(key), persist=False)
        except (OSError, ValueError, AttributeError):
            pass
        self.browser = MangaBrowser(directory, self)
        self.browser.changed.connect(self.browser_changed)
        self.browser.failed.connect(self.set_status)
        self.network = QNetworkAccessManager(self)
        self.image_request = None
        self.window = QProcess(self)
        self.window.readyReadStandardOutput.connect(self.read_window)
        self.window.readyReadStandardError.connect(self.window.readAllStandardError)
        self.window.finished.connect(self.window_finished)
        self.window.errorOccurred.connect(self.window_error)
        self.window_state = 'closed'
        self.window_buffer = b''
        self.frame_pending = False
        self.window_id = 0
        self.timer = QTimer(self, interval=600)
        self.timer.timeout.connect(self.tick)
        self.worker = QProcess(self)
        self.worker.readyReadStandardOutput.connect(self.read_worker)
        self.worker.readyReadStandardError.connect(self.worker.readAllStandardError)
        self.worker.finished.connect(self.worker_finished)
        self.worker.errorOccurred.connect(self.worker_error)
        self.worker_timeout = QTimer(self, singleShot=True)
        self.worker_timeout.timeout.connect(self.ocr_timed_out)
        self.clipboard_ocr = ImageOcr(self)
        self.clipboard_ocr.finished.connect(self.clipboard_finished)
        self.job = None
        self.worker_stopping = False
        self.area_revision = 0
        self.worker_buffer = b''
        self.reset_tab()
        self.tabs = []
        self.tab = ''
        self.enabled = False
        self.status = ''
        application = QGuiApplication.instance()
        if isinstance(application, QGuiApplication):
            application.screenAdded.connect(self.changed)
            application.screenRemoved.connect(self.changed)

    def reset_tab(self):
        self.desktop_lines = {}
        self.display_count = self.remaining = self.monitor_index = 0
        self.page_id = ''
        self.last_scan = ''
        self.last_hash = ''
        self.last_probe = 0
        self.next_catalog = 0
        self.queued = False
        self.result = None
        self.overlay_pending = False
        self.area_revision += 1

    @property
    def desktop(self):
        return self.settings['source'] == 'desktop'

    @property
    def shared(self):
        return self.settings['source'] in ('window', 'desktop')

    def payload(self):
        screens = QGuiApplication.screens() if isinstance(QGuiApplication.instance(), QGuiApplication) else []
        monitors = [
            {'id': screen.name(), 'label': screen.model().strip() or screen.manufacturer().strip() or screen.name()}
            for screen in screens if screen.name()
        ]
        return {'settings': self.settings, 'browser_state': self.source_state,
                   'monitors': monitors, 'enabled': self.enabled,
                   'busy': bool(self.job or self.image_request or self.worker_stopping), 'status': self.status,
                   'overlay_status': self.overlay.status if self.overlay else '',
                   'local_overlay': bool(self.overlay and self.overlay.mining.local_overlay),
                   'can_align': bool(self.overlay and self.overlay.supported),
                   'result_id': self.result['id'] if self.result else ''}

    @property
    def in_use(self):
        return (self.window_state == 'opening' or (self.settings['source'] != 'url' and self.enabled)
                or bool(self.job or self.image_request or self.worker_stopping))

    @property
    def source_state(self):
        return {'desktop': self.window_state, 'window': self.window_state, 'browser': self.browser.state}.get(self.settings['source'], 'closed')

    def set_status(self, status):
        if self.status != status:
            self.status = status
            self.changed.emit()

    def browser_changed(self):
        if self.browser.state == 'ready':
            self.status = 'Open a manga page in the reading window.'
            self.timer.start()
            self.tick()
        else:
            self.timer.stop()
            self.tabs = []
            self.select_tab('')
            self.stop_ocr_worker()
        self.changed.emit()

    def save_option(self, key, value, persist=True):
        changes = {}
        if key == 'source' and isinstance(value, str):
            if value.startswith('display:') and 8 < len(value) <= 208:
                changes['monitor'] = value.removeprefix('display:')
                value = 'desktop'
            if value == 'browser' and not persist:
                value = 'window'
            if value not in ('desktop', 'window', 'url'):
                return
        elif key == 'monitor' and isinstance(value, str) and 0 < len(value) <= 200:
            pass
        elif key == 'browser' and isinstance(value, str) and value in BROWSERS:
            pass
        elif key == 'mode' and value in ('image', 'area'):
            pass
        elif key in ('auto', 'overlay', 'yomitan', 'desktop_overlay') and type(value) is bool:
            pass
        elif key == 'areas' and isinstance(value, list) and len(value) <= 8 and all(
                isinstance(area, list) and len(area) == 4 and
                all(type(number) in (float, int) and 0 <= number <= 1 for number in area) and
                area[2] >= .01 and area[3] >= .01 and area[0] + area[2] <= 1.000001 and area[1] + area[3] <= 1.000001
                for area in value):
            pass
        elif key == 'hotkey' and isinstance(value, str) and (not value or SHORTCUT.fullmatch(value)):
            pass
        else:
            return
        changes[key] = value
        settings = self.settings | changes
        if persist:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(settings), encoding='utf-8')
            temp.replace(self.path)
        self.settings.update(changes)

    def command(self, request):
        action = request.get('action')
        if (action in ('open', 'scan', 'shortcut', 'areas_preview') or
                (action == 'enable' and request.get('value') is True)) and not self.can_start():
            self.set_status('Stop Game OCR before starting Screen OCR.')
            return
        if action == 'scan_url' and self.settings['source'] == 'url':
            self.scan_url(request.get('url'))
        elif action == 'open' and self.shared:
            self.status = ''
            self.share_window()
        elif action == 'close' and self.shared:
            self.status = ''
            self.stop_window()
        elif action == 'areas_preview' and self.window_state == 'ready' and self.window.isWritable():
            self.window.write(b'{"action":"preview"}\n')
        elif action == 'align_overlay' and self.overlay:
            self.overlay.align()
        elif action == 'enable' and self.source_state == 'ready' and (self.tab or self.shared):
            self.enabled = request.get('value') is True
            self.queued = False
            if not self.enabled:
                self.clear_browser_overlay()
                self.stop_ocr_worker()
                self.status = ''
            else:
                self.status = 'Ready to scan.'
                self.last_scan = ''
                self.overlay_pending = bool(self.result)
            if self.shared:
                self.update_keyboard_observer()
                self.update_overlay()
                self.queued = self.enabled and (self.desktop or self.settings['auto'] and not self.result)
            self.changed.emit()
            self.tick()
        elif action in ('scan', 'shortcut') and self.enabled:
            if self.settings['source'] == 'window' and not self.settings['areas']:
                self.set_status('Draw a scan area on the browser preview first.')
                return
            if action == 'shortcut' and not self.hotkey_available(self.settings['hotkey']):
                self.set_status('This shortcut is in use by the active Mining overlay.')
                return
            if action == 'shortcut' and self.frame_pending:
                return
            self.queued = True
            self.tick()
        elif action == 'refresh':
            self.next_catalog = 0
            self.tick()
        elif action == 'setting':
            key = request.get('key')
            if key in ('source', 'browser', 'monitor') and self.source_state != 'closed':
                return
            if key == 'source' and (self.job or self.image_request or self.worker_stopping):
                return
            try:
                self.save_option(key, request.get('value'))
            except OSError as error:
                self.set_status(f'Could not save Screen OCR settings. {error}')
                return
            if key in ('mode', 'source'):
                self.clear_browser_overlay()
                self.reset_tab()
                if key == 'source':
                    self.enabled = False
                    self.stop_ocr_worker()
                    if self.image_request:
                        self.image_request.abort()
                    self.status = ''
            elif key == 'auto' and self.desktop and not self.settings['auto'] and not (self.job or self.remaining):
                self.stop_ocr_worker()
            elif key == 'overlay':
                self.overlay_pending = bool(self.result and self.settings['overlay'])
            elif key == 'hotkey' and self.shared:
                self.update_keyboard_observer()
            elif key in ('yomitan', 'desktop_overlay'):
                self.update_overlay()
            elif key == 'areas':
                self.area_revision += 1
                self.result = None
                self.last_hash = ''
                if self.overlay:
                    self.overlay.update(None)
                self.queued = bool(self.settings['areas'])
                self.status = 'Ready to scan.' if self.settings['areas'] else 'Draw a scan area on the browser preview.'
            self.changed.emit()
            self.tick()

    def select_tab(self, identifier):
        if self.tab == identifier:
            return
        self.clear_browser_overlay()
        self.tab = identifier
        self.enabled = False
        self.stop_ocr_worker()
        self.reset_tab()
        self.status = ''
        self.changed.emit()

    def clear_browser_overlay(self):
        if self.tab and self.browser.state == 'ready' and not self.browser.pending:
            self.evaluate('clear', lambda *_: None)

    def evaluate(self, action, callback, **options):
        shortcut = self.settings['hotkey']
        options |= {'mode': self.settings['mode'], 'overlay': self.settings['overlay'],
                    'hotkey': shortcut if self.enabled and self.hotkey_available(shortcut) else ''}
        expression = f'{PAGE_SCRIPT}({json.dumps(action)},{json.dumps(options)})'
        self.browser.evaluate(self.tab, expression, callback)

    def tick(self):
        if self.settings['source'] == 'url':
            return
        if self.shared:
            if self.overlay and self.overlay.popup:
                return
            if (self.enabled and self.window_state == 'ready' and self.window.isWritable() and not self.frame_pending
                    and (self.desktop or self.settings['areas']) and not (self.job or self.worker_stopping)
                    and (self.queued or self.remaining or self.settings['auto'])):
                if self.desktop and self.queued:
                    self.remaining = self.display_count
                request = {'action': 'frame', 'force': bool(self.queued or self.remaining),
                           'areas': self.settings['areas']}
                if self.window.write((json.dumps(request) + '\n').encode()) < 0:
                    return
                self.frame_pending = True
                self.frame_revision = self.area_revision
                self.remaining = max(0, self.remaining - 1)
                self.queued = False
            return
        if self.browser.state != 'ready' or self.browser.pending or self.image_request:
            return
        now = monotonic()
        if now >= self.next_catalog:
            self.next_catalog = now + 3
            self.browser.list_tabs(self.update_tabs)
        elif self.enabled and self.tab:
            identifier = self.tab
            self.evaluate('probe', lambda page, error: self.probed(page, error) if self.tab == identifier else None)

    def update_tabs(self, tabs, error):
        if error:
            self.set_status(error)
            return
        if self.tab and not any(tab['id'] == self.tab for tab in tabs):
            self.select_tab('')
        for tab in tabs:
            old = next((item for item in self.tabs if item['id'] == tab['id']), None)
            if old and not tab['title'] and old['url'] == tab['url']:
                tab['title'] = old['title']
        changed = self.tabs != tabs
        self.tabs = tabs
        if not self.tab and len(tabs) == 1:
            self.select_tab(tabs[0]['id'])
        elif changed:
            self.changed.emit()
        if self.enabled:
            self.tick()

    def probed(self, page, error):
        if not self.enabled:
            return
        if error or not page:
            self.set_status(error or 'Open a manga webpage in the selected tab.')
            return
        for tab in self.tabs:
            if tab['id'] == self.tab and page['title'] != tab['title'] and page['title']:
                tab['title'] = page['title']
                self.changed.emit()
        page_id = page['id']
        if page_id != self.page_id:
            self.page_id = page_id
            self.last_probe = monotonic()
            self.last_scan = ''
            self.result = None
            self.overlay_pending = False
            if not self.job:
                self.status = 'Ready to scan.' if page_id else 'No visible manga image. Try Visible tab area.'
            self.changed.emit()
        self.queued |= page['requested'] and self.hotkey_available(self.settings['hotkey'])
        if not page_id:
            if self.queued:
                self.queued = False
                self.set_status('No visible manga image. Try Visible tab area.')
            return
        auto = (self.settings['auto'] and page['visible'] and page_id != self.last_scan
                and monotonic() - self.last_probe >= .45)
        if (self.queued or auto) and not (self.job or self.image_request or self.worker_stopping):
            self.queued = False
            self.last_scan = page_id
            tab = self.tab
            self.evaluate('capture', lambda capture, error: self.captured(tab, page_id, capture, error), id=page_id)
        elif self.overlay_pending and self.result:
            self.overlay_pending = False
            self.evaluate('overlay', lambda *_: None, id=page_id, geometry=self.result['geometry'],
                          lines=self.result['lines'])

    def captured(self, tab, page_id, capture, error):
        if not self.enabled or self.tab != tab or self.page_id != page_id:
            return
        if error or not capture:
            self.set_status(error or 'The page changed before it could be captured.')
            return
        def received(image, error, *, full_image=False, geometry=capture['geometry']):
            if self.enabled and self.tab == tab and self.page_id == page_id:
                if error or not image:
                    self.set_status(error or 'Could not capture the manga image.')
                else:
                    self.scan(tab, page_id, image, geometry, full_image=full_image)

        if 'image' in capture:
            received(capture['image'], '', full_image=True)
        elif capture.get('url'):
            def downloaded(image, error):
                if not self.enabled or self.tab != tab or self.page_id != page_id:
                    return
                if image:
                    received(image, '', full_image=True, geometry=capture['image_geometry'])
                elif self.browser.pending:
                    self.last_scan = ''
                else:
                    self.browser.screenshot(tab, capture['clip'], received)
            self.fetch_image(capture['url'], downloaded)
        else:
            self.browser.screenshot(tab, capture['clip'], received)

    def fetch_image(self, url, callback):
        source = QUrl(url, QUrl.ParsingMode.StrictMode)
        if not source.isValid() or source.scheme() not in ('http', 'https') or not source.host() or source.userInfo():
            callback(None, 'Enter an HTTP or HTTPS image address.')
            return
        request = QNetworkRequest(source)
        request.setTransferTimeout(15000)
        request.setMaximumRedirectsAllowed(5)
        request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.LoadControl.Manual)
        request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, QNetworkRequest.LoadControl.Manual)
        reply = self.network.get(request)
        self.image_request = reply
        data = bytearray()
        limit = 18 * 1024 * 1024
        too_large = False

        def read():
            nonlocal too_large
            if len(data) + reply.bytesAvailable() > limit:
                too_large = True
                reply.abort()
            else:
                data.extend(reply.readAll().data())

        def finished():
            self.image_request = None
            error = ''
            if too_large:
                error = 'The linked image exceeds 18 MB.'
            elif reply.error() != QNetworkReply.NetworkError.NoError:
                error = 'Could not download that image. For a signed-in reader, try Copy image in the browser.'
            elif not str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader)).lower().startswith(('image/', 'application/octet-stream')):
                error = 'That address did not return an image. Use Copy image address in the browser.'
            reply.deleteLater()
            callback(base64.b64encode(data).decode('ascii') if data and not error else None, error)
            self.changed.emit()

        reply.readyRead.connect(read)
        reply.finished.connect(finished)
        self.set_status('Downloading manga image…')
        self.changed.emit()

    def scan_url(self, url):
        if not self.can_start():
            self.set_status('Stop Game OCR before starting Screen OCR.')
            return
        if (not isinstance(url, str) or not url.strip() or len(url) > 8000
                or self.job or self.image_request or self.worker_stopping):
            return
        revision = self.area_revision

        def downloaded(image, error):
            if revision != self.area_revision:
                return
            if image:
                self.scan_original(image)
            else:
                self.set_status(error or 'Could not read the linked image.')

        self.fetch_image(url.strip(), downloaded)

    def scan_original(self, image):
        if not self.can_start() or self.settings['source'] != 'url' or self.job or self.image_request or self.worker_stopping:
            return
        self.enabled = True
        self.result = None
        self.page_id = 'direct-image'
        self.scan('', self.page_id, image, [0, 0, 1, 1], full_image=True)

    def scan_clipboard_image(self, data):
        if not self.can_start():
            self.set_status('Stop Game OCR before starting Screen OCR.')
            return
        if self.settings['source'] != 'url' or self.job or self.image_request or self.worker_stopping:
            return
        self.enabled = True
        self.result = None
        self.page_id = 'direct-image'
        self.job = ('', self.page_id, hashlib.sha256(data).hexdigest(), [0, 0, 1, 1], self.area_revision)
        self.set_status('Reading clipboard image…')
        self.clipboard_ocr.run(data, preview=True)

    def clipboard_finished(self, result, error):
        if self.job:
            self.finish_scan({'error': error} if error else result)

    def scan(self, tab, page_id, image, geometry, *, full_image=False):
        if not self.can_start():
            return
        if len(image) > 24 * 1024 * 1024:
            self.set_status('The image is too large. Zoom out or scan a smaller area.')
            return
        digest = hashlib.sha256(image.encode('ascii')).hexdigest()
        if not self.desktop and self.result and self.last_hash == digest:
            self.overlay_pending = self.settings['overlay']
            return
        python = self.python_path()
        if not python.is_file():
            self.set_status('The local OCR runtime is missing. Install the Ukijiten OCR runtime to scan.')
            return
        self.job = (tab, page_id, digest, geometry, self.area_revision)
        if not self.shared or not self.settings['auto']:
            self.set_status('Scanning Japanese text…')
        if self.worker.state() == QProcess.ProcessState.NotRunning:
            self.worker_buffer = b''
            self.worker.start(str(python), ['-u', str(ROOT / 'screen_ocr_engine.py'), str(os.getpid())])
        self.worker_timeout.start(90000)
        command = {'image': image, 'region': [0, 0, 1, 1], 'force': True, 'manual': True, 'overlay': True, 'furigana': 0}
        if self.desktop:
            command['overlay'] = False
        if self.settings['source'] == 'window':
            command['regions'] = self.settings['areas']
            command['viewport'] = [self.window_id, self.area_revision]
        elif full_image:
            command['manga_image'] = True
        self.worker.write((json.dumps(command) + '\n').encode())

    def read_worker(self):
        self.worker_buffer += bytes(self.worker.readAllStandardOutput())
        while b'\n' in self.worker_buffer:
            raw, self.worker_buffer = self.worker_buffer.split(b'\n', 1)
            result = json.loads(raw)
            if self.job and not result.get('ready'):
                self.finish_scan(result)

    def finish_scan(self, response):
        self.worker_timeout.stop()
        (tab, page_id, digest, geometry, revision), self.job = self.job, None
        if self.settings['source'] == 'url' or (self.desktop and not self.settings['auto'] and not self.remaining):
            self.stop_ocr_worker()
        if not self.enabled or tab != self.tab or page_id != self.page_id or revision != self.area_revision:
            self.status = 'Ready to scan.' if self.enabled else ''
            self.changed.emit()
            return
        if 'error' in response:
            self.status = response['error']
        else:
            lines = []
            japanese = []
            for line in response.get('data', []):
                text = line['text']
                if not JAPANESE.search(text):
                    continue
                japanese.append(line)
                box = line['bounding_rect']
                x, y, w, h = box['x1'], box['y1'], box['x3'] - box['x1'], box['y3'] - box['y1']
                lines.append({'text': text, 'box': [x, y, w, h], 'vertical': h > w * 1.5})
            self.last_hash = digest
            self.result = {'id': digest, 'lines': lines, 'geometry': geometry,
                           'image': response.get('screenshot', '')}
            if self.desktop:
                self.desktop_lines[self.monitor_index] = lines
                self.result['lines'] = [line for i in sorted(self.desktop_lines) for line in self.desktop_lines[i]]
                self.result['id'] = hashlib.sha256(json.dumps(self.result['lines']).encode()).hexdigest()
                if self.overlay:
                    self.overlay.update_display(self.monitor_index, {'data': japanese})
                if self.settings['auto']:
                    self.status = ''
                elif self.display_count > 1:
                    self.status = f"{len(self.result['lines'])} lines across {self.display_count} displays."
                else:
                    self.status = f'{len(lines)} lines found.'
                self.changed.emit()
                if self.remaining:
                    self.tick()
                return
            self.overlay_pending = self.settings['overlay']
            if self.overlay and self.settings['source'] == 'window':
                self.overlay.update({**response, 'data': japanese})
            self.status = '' if self.shared and self.settings['auto'] else (
                f'{len(lines)} lines found.' if lines else 'No Japanese text found.')
            raw = response.get('data', [])
            statistics = (raw[index]['text'] for index in response.get('stat_lines', range(len(raw))))
            text = '\n'.join(line for line in statistics if JAPANESE.search(line))
            if text:
                digest = ('image:' + response['page_digest'] if response.get('page_digest') else
                          hashlib.sha256(''.join(text.split()).encode()).hexdigest())
                self.recognized.emit(digest, text)
        self.changed.emit()

    def ocr_timed_out(self):
        if self.job:
            self.finish_scan({'error': 'Screen OCR timed out.'})
        self.worker.kill()

    def worker_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.worker_finished()

    def worker_finished(self, *_):
        self.worker_stopping = False
        if self.job:
            self.finish_scan({'error': 'The local manga OCR worker stopped.'})
        else:
            self.changed.emit()

    def stop_ocr_worker(self):
        self.worker_timeout.stop()
        self.job = None
        if self.worker.state() != QProcess.ProcessState.NotRunning and not self.worker_stopping:
            self.worker_stopping = True
            self.worker.kill()

    def share_window(self):
        if self.window_state != 'closed':
            return
        options = {'manga_window': True}
        if self.desktop:
            from screen_ocr import screen_bounds
            selected = self.settings['monitor']
            screens = [s for s in QGuiApplication.screens() if selected == 'all' or s.name() == selected]
            if not screens:
                self.set_status('Choose a connected display.')
                return
            wayland = self.overlay.mining.wayland if self.overlay else 'wayland' in QGuiApplication.platformName()
            options = {'desktop': True, 'wayland': wayland,
                       'displays': [screen_bounds(s) for s in screens],
                       'bounds': [{k: round(v * s.devicePixelRatio()) for k, v in screen_bounds(s).items()}
                                  for s in screens]}
        self.window_id += 1
        self.window_buffer = b''
        self.frame_pending = False
        self.window_state = 'opening'
        self.changed.emit()
        self.window.start(native_capture_python(), ['-u', str(ROOT / 'screen_ocr_worker.py'), json.dumps(options)])

    def read_window(self):
        self.window_buffer += bytes(self.window.readAllStandardOutput())
        while b'\n' in self.window_buffer:
            line, self.window_buffer = self.window_buffer.split(b'\n', 1)
            message = json.loads(line)
            if self.window_state == 'closing':
                continue
            if 'error' in message:
                self.set_status(message['error'])
            elif message.get('state') == 'ready':
                self.window_state = 'ready'
                self.page_id = f'window:{self.window_id}'
                self.enabled = True
                if self.desktop:
                    self.display_count = len(message['displays'])
                    self.queued = True
                    if self.overlay:
                        self.overlay.set_monitors(message['displays'])
                self.update_keyboard_observer()
                self.update_overlay()
                self.set_status('Display sharing started.' if self.desktop else 'Browser window shared.' if self.settings['areas'] else 'Draw a scan area on the browser preview.')
                self.timer.start()
                self.tick()
            elif 'image' in message or message.get('unchanged'):
                self.frame_pending = False
                if self.enabled and 'image' in message and self.frame_revision == self.area_revision:
                    self.monitor_index = message.get('monitor', 0)
                    self.scan('', self.page_id, message['image'], [0, 0, 1, 1])
            elif 'preview' in message:
                self.preview.emit(message['preview'])
            elif message.get('status'):
                self.set_status(message['status'])

    def update_keyboard_observer(self):
        self.modifiers.clear()
        if self.observe_keyboard:
            self.observe_keyboard(self.window_key if self.enabled and self.settings['hotkey'] else None)

    def update_overlay(self):
        if self.overlay:
            self.overlay.set_enabled(self.window_state == 'ready' and self.enabled and self.settings['desktop_overlay' if self.desktop else 'yomitan'])

    def window_key(self, code, pressed):
        key = code.removeprefix('KEY_')
        if key.removeprefix('LEFT').removeprefix('RIGHT') in MODIFIERS:
            (self.modifiers.add if pressed else self.modifiers.discard)(key)
            return
        if not pressed:
            return
        if re.fullmatch('[A-Z]', key):
            name = 'Key' + key
        elif key.isdigit():
            name = 'Digit' + key
        elif re.fullmatch(r'KP\d', key):
            name = 'Numpad' + key[-1]
        else:
            name = NATIVE_KEYS.get(key, key if re.fullmatch(r'F\d+', key) else key.title())
        modifiers = {value for item in self.modifiers if (value := MODIFIERS.get(item.removeprefix('LEFT').removeprefix('RIGHT')))}
        shortcut = '+'.join([*(value for value in MODIFIERS.values() if value in modifiers), name])
        if shortcut == self.settings['hotkey']:
            self.command({'action': 'shortcut'})

    def stop_window(self):
        if self.window_state != 'closed':
            self.window_state = 'closing'
            self.stop_ocr_worker()
            self.update_overlay()
            self.window.terminate()
            QTimer.singleShot(1800, self, self.kill_closing_window)
            self.changed.emit()

    def kill_closing_window(self):
        if self.window_state == 'closing':
            self.window.kill()

    def window_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.set_status(self.window.errorString())
            self.window_finished()

    def window_finished(self, *_):
        self.window_state = 'closed'
        self.enabled = False
        self.stop_ocr_worker()
        self.timer.stop()
        self.frame_pending = False
        self.update_keyboard_observer()
        if self.overlay:
            self.overlay.reset_window()
        self.reset_tab()
        self.changed.emit()

    def close(self):
        self.timer.stop()
        if self.image_request:
            self.image_request.abort()
        if self.overlay:
            self.overlay.close()
        self.stop_window()
        if self.window.state() != QProcess.ProcessState.NotRunning and not self.window.waitForFinished(500):
            self.window.kill()
            self.window.waitForFinished(500)
        self.browser.close()
        self.clipboard_ocr.close()
        if self.worker.state() != QProcess.ProcessState.NotRunning:
            self.worker.closeWriteChannel()
            if not self.worker.waitForFinished(400):
                self.worker.kill()
                self.worker.waitForFinished(500)
