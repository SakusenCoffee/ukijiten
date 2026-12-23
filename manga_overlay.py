"""Place Manga OCR text over a shared Plasma browser window using the Yomitan helper."""
import json
import shutil
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QCursor
from PySide6.QtNetwork import QLocalSocket

from screen_ocr import packet, screen_bounds


class MangaOverlay(QObject):
    changed = Signal()

    def __init__(self, mining, parent):
        super().__init__(parent)
        self.mining = mining
        self.supported = mining.kwin_picker and bool(shutil.which('busctl'))
        self.enabled = False
        self.monitors = []
        self.desktop_results = {}
        self.window_id = ''
        self.status = ''
        self.result = None
        self.placement = None
        self.sent = None
        self.started = False
        self.popup = False
        self.reply = b''
        self.gestures = None
        self.query = QProcess(self)
        self.query.finished.connect(self.read_window)
        self.socket = QLocalSocket(self)
        self.socket.connected.connect(self.connected)
        self.socket.readyRead.connect(self.read_reply)
        self.socket.disconnected.connect(self.disconnected)
        self.timer = QTimer(self, interval=650)
        self.timer.timeout.connect(self.tick)

    def set_status(self, status):
        if self.status != status:
            self.status = status
            self.changed.emit()

    def set_enabled(self, enabled):
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if enabled:
            self.timer.start()
            self.tick()
        else:
            self.timer.stop()
            self.release()
            self.set_status('')
            self.mining.stop_unused_overlay()
        self.changed.emit()

    def needed(self):
        return bool(self.enabled and self.placement and self.result and self.result.get('data'))

    def set_monitors(self, monitors):
        self.monitors = monitors
        self.desktop_results.clear()
        self.timer.setInterval(120 if len(monitors) > 1 else 650)

    def update_display(self, index, result):
        self.desktop_results[index] = result
        self.tick()

    def reset_window(self):
        self.set_enabled(False)
        self.set_monitors([])
        self.window_id = ''
        self.placement = self.result = None
        if self.query.state() != QProcess.ProcessState.NotRunning:
            self.query.kill()

    def align(self):
        if not self.enabled or not self.supported or self.query.state() != QProcess.ProcessState.NotRunning:
            return
        self.window_id = ''
        self.placement = None
        self.release()
        self.set_status('Click the browser window you shared.')
        self.query.start('busctl', ['--user', '--timeout=60s', '--json=short', 'call',
                         'org.kde.KWin', '/KWin', 'org.kde.KWin', 'queryWindowInfo'])

    def tick(self):
        if not self.enabled:
            return
        if self.monitors:
            # The lookup helper owns one interactive surface. Switch it to the
            # display under the pointer, retaining the other displays' boxes.
            pos = QCursor.pos()
            index = next((i for i, m in enumerate(self.monitors)
                          if m['x'] <= pos.x() < m['x'] + m['width'] and
                          m['y'] <= pos.y() < m['y'] + m['height']), 0)
            display = self.monitors[index]
            if self.placement and self.placement[0] != display:
                self.release()
            self.placement = (display, (0, 0, 1, 1))
            self.result = self.desktop_results.get(index)
            self.publish()
            return
        if not self.supported:
            self.set_status('On-screen placement requires KDE Plasma.')
            return
        if self.mining.wants_overlay() or self.mining.overlay_started:
            self.release()
            self.set_status('Mining is using the Yomitan overlay.')
            return
        if not self.window_id:
            if self.query.state() == QProcess.ProcessState.NotRunning:
                self.set_status('Align the overlay with your shared browser window.')
            return
        if self.query.state() == QProcess.ProcessState.NotRunning:
            self.query.start('busctl', ['--user', '--timeout=1s', '--json=short', 'call',
                             'org.kde.KWin', '/KWin', 'org.kde.KWin', 'getWindowInfo', 's', self.window_id])

    def read_window(self, code, _status):
        raw = bytes(self.query.readAllStandardOutput())
        if not self.enabled or self.monitors:
            return
        try:
            info = {key: item['data'] for key, item in json.loads(raw)['data'][0].items()} if not code else {}
        except (ValueError, TypeError, KeyError, IndexError):
            info = {}
        if not self.window_id:
            app = info.get('resourceClass', '').lower()
            if not any(browser in app for browser in ('brave', 'firefox', 'chromium', 'chrome', 'vivaldi')):
                self.set_status('Align the overlay by clicking the shared browser window.')
                return
            self.window_id = info.get('uuid', '')
        if info.get('minimized') or not all(key in info for key in ('x', 'y', 'width', 'height')):
            self.placement = None
            self.release()
            self.set_status('The shared browser window is unavailable.')
            return
        x, y, width, height = (info[key] for key in ('x', 'y', 'width', 'height'))
        screen = next((screen for screen in QGuiApplication.screens() if
                       screen.geometry().contains(int(x + width / 2), int(y + height / 2))), None)
        if not screen or width <= 0 or height <= 0:
            self.placement = None
            self.release()
            return
        display = screen_bounds(screen)
        region = ((x - display['x']) / display['width'], (y - display['y']) / display['height'],
                  width / display['width'], height / display['height'])
        if self.placement and self.placement[0] != display:
            self.release()
        self.placement = (display, region)
        self.publish()

    def update(self, result):
        self.result = result
        if self.enabled:
            self.publish()

    def publish(self):
        if (not self.enabled or not self.placement or self.mining.wants_overlay() or self.mining.overlay_started):
            return
        if not self.result or not self.result.get('data'):
            if self.started and self.sent is not None:
                if self.mining.local_overlay:
                    self.mining.local_overlay.stop()
                else:
                    self.socket.write(packet({'type': 'overlay_clear'}))
                self.sent = None
            self.set_status('Ready for scanned text.')
            return
        display, region = self.placement
        x, y, width, height = region
        if frame := self.result.get('frame_size'):
            window_ratio = width * display['width'] / (height * display['height'])
            if abs(window_ratio * frame[1] / frame[0] - 1) > .04:
                self.release()
                self.set_status('Scan again if you resized the browser, or align the overlay again.')
                return
        local = self.mining.local_overlay
        if local:
            self.started = True
        elif self.socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            if self.mining.socket_path.is_socket():
                self.socket.connectToServer(str(self.mining.socket_path))
            else:
                try:
                    self.mining.launch_overlay()
                except (OSError, RuntimeError) as error:
                    self.set_status(str(error))
            return
        if not self.started or self.popup:
            return
        gestures = self.mining.overlay_gestures()
        if not local and gestures != self.gestures:
            self.gestures = gestures
            self.socket.write(packet({'type': 'gestures', **gestures}))
        identity = (id(self.result), region, display)
        if identity == self.sent:
            return
        self.sent = identity
        lines = []
        def place(item):
            box = {key: (x + value * width if key.startswith('x') else y + value * height)
                   for key, value in item['bounding_rect'].items()}
            return {**item, 'bounding_rect': box}

        for original in self.result['data']:
            lines.append({**place(original), 'words': [place(word) for word in original.get('words', [])]})
        context = uuid4().hex
        contexts = self.mining.overlay_contexts
        contexts[context] = ('Screen OCR' if self.monitors else 'Manga OCR', '\n'.join(line['text'] for line in lines))
        if len(contexts) > 128:
            contexts.popitem(last=False)
        if local:
            local.update(display, lines, context)
            self.set_status('Hold Shift over text to look it up in Ukijiten.')
        else:
            self.socket.write(packet({'type': 'word_coordinates', 'data': lines, 'line_id': context, 'is_final': True,
                                      'screenshot': self.result.get('screenshot'), 'miningContext': context}))
            self.set_status('Yomitan overlay running.')

    def connected(self):
        if not self.placement or not self.enabled or self.mining.wants_overlay():
            self.release()
            return
        self.socket.write(packet({'type': 'start', 'display': self.placement[0], **self.mining.overlay_gestures()}))

    def read_reply(self):
        self.reply += bytes(self.socket.readAll())
        while b'\n' in self.reply:
            line, self.reply = self.reply.split(b'\n', 1)
            if not self.started:
                if line != b'ok':
                    self.release()
                    self.set_status('The Yomitan overlay is busy.')
                    return
                self.started = True
                self.publish()
            else:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if 'mined' in message:
                    self.mining.record_mined_word(message['mined'])
                if 'popup' in message:
                    self.popup = bool(message['popup'])
                    if not self.popup:
                        self.publish()

    def disconnected(self):
        self.started = self.popup = False
        self.sent = None
        self.gestures = None
        self.reply = b''

    def release(self):
        if self.started and self.mining.local_overlay:
            self.mining.local_overlay.stop()
        connected = self.socket.state() != QLocalSocket.LocalSocketState.UnconnectedState
        self.socket.abort()
        self.disconnected()
        return connected

    def close(self):
        self.reset_window()
        if self.query.state() != QProcess.ProcessState.NotRunning:
            self.query.waitForFinished(300)
