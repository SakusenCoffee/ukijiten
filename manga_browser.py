"""Connect to dedicated reading windows using the browser's local automation protocol."""
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, Signal
from PySide6.QtWebSockets import QWebSocket


BROWSERS = {
    'brave': ('Brave', ('brave-browser', 'brave', 'brave-browser-stable')),
    'firefox': ('Firefox', ('firefox',)),
}
START_URL = re.compile(rb'listening on (ws://127\.0\.0\.1:\d+(?:/devtools/browser/[\w-]+)?)\s')


def browser_path(browser):
    return next((path for name in BROWSERS[browser][1] if (path := shutil.which(name))), None)


def readable_tab(url):
    return urlsplit(url).scheme in ('http', 'https', 'file')


class MangaBrowser(QObject):
    changed = Signal()
    failed = Signal(str)

    def __init__(self, directory, parent):
        super().__init__(parent)
        self.directory = Path(directory) / 'manga-browser'
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.browser_output)
        self.process.finished.connect(self.browser_exited)
        self.process.errorOccurred.connect(self.process_error)
        self.socket = QWebSocket(parent=self)
        # Full-size manga images can be larger than Qt's default per-frame limit.
        self.socket.setMaxAllowedIncomingFrameSize(32 * 1024 * 1024)
        self.socket.setMaxAllowedIncomingMessageSize(32 * 1024 * 1024)
        self.socket.connected.connect(self.socket_connected)
        self.socket.disconnected.connect(self.socket_disconnected)
        self.socket.textMessageReceived.connect(self.message_received)
        self.timeout = QTimer(self, singleShot=True)
        self.timeout.timeout.connect(self.timed_out)
        self.kind = ''
        self.state = 'closed'
        self.buffer = b''
        self.endpoint_seen = False
        self.pending = None
        self.serial = 0
        self.sessions = {}

    def start(self, kind):
        if self.state != 'closed':
            return
        executable = browser_path(kind)
        if not executable:
            self.failed.emit(f'{BROWSERS[kind][0]} was not found on this computer.')
            return
        profile = self.directory / kind
        try:
            profile.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as error:
            self.failed.emit(str(error))
            return
        if kind == 'firefox':
            args = ['--remote-debugging-port', '0', '--no-remote', '--profile', str(profile), '--new-window']
        else:
            args = ['--remote-debugging-port=0', f'--user-data-dir={profile}', '--remote-debugging-address=127.0.0.1',
                    '--no-first-run', '--no-default-browser-check', '--new-window']
        self.kind = kind
        self.state = 'opening'
        self.buffer = b''
        self.endpoint_seen = False
        self.sessions.clear()
        self.changed.emit()
        self.timeout.start(20000)
        self.process.start(executable, [*args, 'about:blank'])

    def browser_output(self):
        output = bytes(self.process.readAllStandardOutput())
        if self.state != 'opening' or self.endpoint_seen:
            return
        self.buffer = (self.buffer + output)[-8192:]
        match = START_URL.search(self.buffer)
        if match:
            self.endpoint_seen = True
            endpoint = match[1].decode()
            if self.kind == 'firefox':
                endpoint += '/session'
            self.socket.open(QUrl(endpoint))

    def socket_connected(self):
        if self.kind == 'firefox':
            self.request('session.new', {'capabilities': {}}, self.ready)
        else:
            self.ready({}, '')

    def ready(self, _result, error):
        if error:
            self.fail(error)
            return
        self.timeout.stop()
        self.state = 'ready'
        self.changed.emit()

    def request(self, method, params, callback, session=None):
        if self.pending:
            callback(None, 'The browser is busy.')
            return
        self.serial += 1
        message = {'id': self.serial, 'method': method, 'params': params}
        if session:
            message['sessionId'] = session
        self.pending = callback
        self.timeout.start(12000)
        self.socket.sendTextMessage(json.dumps(message))

    def message_received(self, data):
        try:
            message = json.loads(data)
        except ValueError:
            return
        if message.get('id') != self.serial or not self.pending:
            if message.get('method') == 'Target.detachedFromTarget':
                session = message['params']['sessionId']
                self.sessions = {target: value for target, value in self.sessions.items() if value != session}
            return
        self.timeout.stop()
        callback, self.pending = self.pending, None
        error = message.get('error', '')
        callback(message.get('result'), error.get('message', '') if isinstance(error, dict) else message.get('message', error))

    def list_tabs(self, callback):
        def received(result, error):
            if error:
                callback([], error)
                return
            items = (result['contexts'] if self.kind == 'firefox' else
                     [item for item in result['targetInfos'] if item['type'] == 'page'])
            tabs = [{'id': item.get('context') or item['targetId'], 'url': item['url'],
                     'title': item.get('title') or ''}
                    for item in items if readable_tab(item['url'])]
            self.sessions = {tab['id']: self.sessions[tab['id']] for tab in tabs if tab['id'] in self.sessions}
            callback(tabs, '')

        if self.kind == 'firefox':
            self.request('browsingContext.getTree', {'maxDepth': 0}, received)
        else:
            self.request('Target.getTargets', {}, received)

    def chromium_request(self, tab, method, params, callback):
        def attached(result, error):
            if error:
                callback(None, error)
                return
            self.sessions[tab] = result['sessionId']
            self.request(method, params, callback, self.sessions[tab])

        if tab in self.sessions:
            self.request(method, params, callback, self.sessions[tab])
        else:
            self.request('Target.attachToTarget', {'targetId': tab, 'flatten': True}, attached)

    def evaluate(self, tab, expression, callback):
        def received(result, error):
            if error:
                callback(None, error)
            elif result.get('type') == 'exception' or result.get('exceptionDetails'):
                callback(None, 'The selected page changed or could not be read.')
            else:
                value = result.get('result', {}).get('value')
                callback(json.loads(value) if isinstance(value, str) else None, '')

        if self.kind == 'firefox':
            self.request('script.evaluate', {'expression': expression, 'target': {'context': tab},
                         'awaitPromise': False}, received)
        else:
            self.chromium_request(tab, 'Runtime.evaluate', {'expression': expression, 'returnByValue': True}, received)

    def screenshot(self, tab, box, callback):
        def received(result, error):
            callback(result.get('data') if result else None, error)

        x, y, width, height = box
        if self.kind == 'firefox':
            self.request('browsingContext.captureScreenshot', {'context': tab, 'origin': 'document',
                         'format': {'type': 'image/jpeg', 'quality': .92},
                         'clip': {'type': 'box', 'x': x, 'y': y, 'width': width, 'height': height}}, received)
        else:
            self.chromium_request(tab, 'Page.captureScreenshot', {'format': 'jpeg', 'quality': 92,
                                  'captureBeyondViewport': True, 'clip': {'x': x, 'y': y, 'width': width,
                                  'height': height, 'scale': 1}}, received)

    def timed_out(self):
        error = 'The reading window did not respond.'
        if self.state == 'ready' and self.pending:
            callback, self.pending = self.pending, None
            callback(None, error)
        else:
            self.fail(error)

    def fail(self, error):
        self.stop()
        self.failed.emit(error)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.fail(self.process.errorString())

    def socket_disconnected(self):
        if self.state in ('ready', 'opening'):
            self.fail('The browser connection closed.')

    def browser_exited(self, *_):
        self.state = 'closed'
        self.pending = None
        self.timeout.stop()
        self.socket.abort()
        self.changed.emit()

    def stop(self):
        if self.state == 'closed':
            return
        if self.state == 'ready':
            self.serial += 1
            method = 'browser.close' if self.kind == 'firefox' else 'Browser.close'
            self.socket.sendTextMessage(json.dumps({'id': self.serial, 'method': method, 'params': {}}))
        self.state = 'closing'
        self.pending = None
        self.timeout.stop()
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.browser_exited()
        else:
            QTimer.singleShot(2000, self, self.terminate_if_closing)
            QTimer.singleShot(3500, self, self.kill_if_closing)
            self.changed.emit()

    def terminate_if_closing(self):
        if self.state == 'closing':
            self.process.terminate()

    def kill_if_closing(self):
        if self.state == 'closing':
            self.process.kill()

    def close(self):
        self.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.socket.flush()
        if not self.process.waitForFinished(500):
            self.terminate_if_closing()
        if not self.process.waitForFinished(500):
            self.kill_if_closing()
            self.process.waitForFinished(500)
