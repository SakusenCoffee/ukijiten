"""Isolated local renderer for the editor shipped with this Anki runtime."""
import base64
from concurrent.futures import ThreadPoolExecutor
import mimetypes

from PySide6.QtCore import QBuffer, QCoreApplication, QIODevice, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob, QWebEngineUrlSchemeHandler,
)
import shiboken6

from anki_card_view import theme_script
from anki_inline import editor_confirmation
from anki_surface import PaneSurface


# Some packaged PySide 6.11 builds crash inside QWebEngineUrlRequestJob.requestBody().
# Carry the same serialized Anki message in a private scheme header instead. Keep
# it out of the URL, history, and logs, without exposing a Qt channel to the page.
LOCAL_FETCH = b"""
{
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const request = new Request(input, init);
    if (request.method !== 'POST' || !request.url.startsWith('ukideck://options/_anki/')) {
      return nativeFetch(request);
    }
    const bytes = new Uint8Array(await request.arrayBuffer());
    let payload = '';
    for (let i=0; i<bytes.length; i+=0x6000) {
      payload += btoa(String.fromCharCode(...bytes.subarray(i, i+0x6000)));
    }
    return nativeFetch(request.url, {
      method: 'POST', signal: request.signal, headers: {'X-Uki-Anki': 'b64.' + payload}
    });
  };
}
"""


# Preserve Anki's components, validation, help, and responsive layout. Give the
# surrounding page, headings, and section dividers the dictionary's typography.
STYLE = """
html:root, html:root body {
  background:transparent !important;
  color:var(--uki-definition) !important;
  font:15px/1.45 var(--uki-font, sans-serif) !important;
  scrollbar-width:thin;
}
html:root .deck-options-page .row-columns > .container {
  background:transparent !important;
  box-shadow:none !important;
  border:0 !important;
  border-bottom:1px solid color-mix(in srgb,currentColor 20%,transparent) !important;
  border-radius:0 !important;
  margin-block:0 !important;
  padding:1.2em .35em !important;
}
html:root .deck-options-page h1 {
  font:600 1.16em/1.5 var(--uki-font, sans-serif) !important;
  color:var(--uki-headword) !important;
}
html:root .sticky-container {
  background:var(--uki-panel) !important;
  border-color:color-mix(in srgb,currentColor 20%,transparent) !important;
}
html:root .container-sm {max-width:none !important}
html:root .deck-options-page .container-columns {padding-inline:.75rem !important}
html:root .deck-options-page input, html:root .deck-options-page select {
  font-family:inherit !important;
}
html:root .deck-options-page .btn {font-family:inherit}
html:root :is(.label-button.primary,.btn-primary) {
  background:var(--uki-accent) !important;
  color:var(--uki-on) !important;
  border-color:var(--uki-accent) !important;
}
html:root :is(.label-button.primary,.btn-primary):hover {filter:brightness(1.08)}
html:root :is(.form-switch input:checked,.form-switch input:focus:checked) {
  background-color:var(--uki-accent) !important;
  border-color:var(--uki-accent) !important;
}
html:root .deck-options-page li.active, html:root .deck-options-page li.active button {
  border-color:var(--uki-accent) !important;
}
html:root .deck-options-page :is(input[type=number],input[type=text],textarea),
html:root :is(.select-container, button.chevron) {
  background-color:color-mix(in srgb,var(--uki-panel) 89%,var(--uki-definition)) !important;
  color:var(--uki-definition) !important;
}
html:root .deck-options-page :is(input,textarea)::placeholder {
  opacity:1 !important;
  color:color-mix(in srgb,var(--uki-definition) 66%,transparent) !important;
}
html:root .deck-options-page :is(input,textarea,select):focus-visible {
  outline:1px solid var(--uki-accent) !important;
}
html:root .deck-options-page input[type=range] {accent-color:var(--uki-accent)}
/* This editor lives in its own origin. Only style the editor controls.
   Card templates and Anki's own events never pass through this stylesheet. */
html:root[data-xp] {
  --uki-font:Tahoma,"Microsoft Sans Serif","Liberation Sans",sans-serif !important;
  --uki-panel:#ece9d8 !important;
  --uki-definition:#000 !important;
  --uki-headword:#003399 !important;
}
html:root[data-xp],html:root[data-xp] body {font-size:12px !important}
html:root[data-xp] :is(.deck-options-page,.sticky-container) :is(.btn,.label-button,button.chevron) {
  color:black !important;background:linear-gradient(#fff,#f6f6f2,#dedbc9) !important;
  border:1px solid #003c74 !important;border-radius:3px;
  box-shadow:inset 1px 1px white,inset -1px -1px #c9c5b3,0 1px 1px #0002;
}
html:root[data-xp] :is(.deck-options-page,.sticky-container) :is(.btn,.label-button,button.chevron):hover {box-shadow:inset 0 0 0 2px #ffca64}
html:root[data-xp] :is(.deck-options-page,.sticky-container) :is(input[type=text],input[type=number],textarea,.select-container) {
  background:white !important;border:1px solid #7f9db9 !important;border-radius:0;
}
html:root[data-xp] .form-switch input[type=checkbox] {
  position:relative;appearance:none;border:1px solid #1c5180 !important;border-radius:0;
  background:linear-gradient(140deg,#dcdcd7,#fff 60%) !important;width:13px;height:13px;
  padding:0;margin:0;box-shadow:none;
}
html:root[data-xp] .form-switch input:checked::after {
  content:"";position:absolute;inset:1px;background:#21a121;
  clip-path:polygon(0 35%,35% 63%,100% 0,100% 36%,35% 100%,0 70%);
}
"""


def allowed(url):
    return url.scheme() == 'ukideck' and url.host() == 'options'


class _LocalOnly(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        if not allowed(url) and url.scheme() not in ('data', 'blob'):
            info.block(True)


class _Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, isMainFrame):
        return isMainFrame and allowed(url) and url.path() == self.route

    def createWindow(self, kind):
        return None

    def chooseFiles(self, *args):
        return []

    def javaScriptAlert(self, origin, message):
        editor_confirmation(self.parent(), message, False)

    def javaScriptConfirm(self, origin, message):
        view = self.parent()
        if view.checking_close:
            # Anki calls confirm() from deckOptionsPendingChanges(). Do not
            # wait in a nested event loop here. It prevents WebChannel from
            # detaching the editor when the learner returns to the dictionary.
            # Keep the draft until an explicit discard in the outer pane.
            view.checking_close = False
            QTimer.singleShot(0, view, lambda: view.ask_discard(message))
            return False
        if view.suspended or view.stopped:
            return False
        return editor_confirmation(view, message, True)

    def javaScriptPrompt(self, *args):
        return False, ''

    def javaScriptConsoleMessage(self, *args):
        pass


class _EditorFiles(QWebEngineUrlSchemeHandler):
    ready = Signal()
    closed = Signal(bool)
    failed = Signal(str)
    busy = Signal(bool)

    def __init__(self, reviewer, did, profile):
        super().__init__(profile)
        self.reviewer = reviewer
        self.did = did
        self.root = reviewer.deck_assets.resolve()
        self.route = '/deck-options/' + did
        self.pending = []
        self.saved = self.stopped = False
        self.workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix='deck-options')
        self.control = ThreadPoolExecutor(max_workers=1, thread_name_prefix='deck-progress')
        self.poll = QTimer(self, interval=12)
        self.poll.timeout.connect(self.finish)

    @staticmethod
    def reply(job, data=b'', mime='application/binary'):
        buffer = QBuffer(job)
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(mime.encode('ascii'), buffer)

    def serve(self, job, path):
        if path == self.route:
            page = (self.root / 'index.html').read_bytes()
            # Assets are loaded from the same installed aqt distribution as
            # the Python scheduler, so their protobuf versions always agree.
            extra = b'<script src="/local-fetch.js"></script><style>' + STYLE.encode() + b'</style>'
            self.reply(job, page.replace(b'</head>', extra + b'</head>'), 'text/html')
            return
        if path == '/local-fetch.js':
            self.reply(job, LOCAL_FETCH, 'application/javascript')
            return
        if path.startswith('/_app/immutable/'):
            file = (self.root / path[1:]).resolve()
            if file.is_relative_to(self.root / '_app' / 'immutable') and file.is_file():
                mime = {'.mjs': 'application/javascript', '.css': 'text/css', '.woff2': 'font/woff2'}
                self.reply(job, file.read_bytes(),
                           mime.get(file.suffix) or mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
                return
        job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)

    def requestStarted(self, job):
        url = job.requestUrl()
        path = url.path()
        if self.stopped or not allowed(url) or self.reviewer.closed.is_set():
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        if job.requestMethod() == b'GET':
            try:
                self.serve(job, path)
            except (ValueError, OSError):
                job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        if (job.requestMethod() != b'POST' or not path.startswith('/_anki/')
                or not allowed(job.initiator()) or len(self.pending) >= 64):
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        method = path[len('/_anki/'):]
        if method == 'deckOptionsReady':
            self.reply(job)
            self.ready.emit()
            return
        if method == 'deckOptionsRequireClose':
            self.reply(job)
            self.closed.emit(self.saved)
            return
        if method in ('latestProgress', 'setWantsAbort'):
            task = self.control.submit(self.reviewer.editor_progress, method)
        else:
            body = next((bytes(value) for name, value in job.requestHeaders().items()
                         if bytes(name).lower() == b'x-uki-anki'), b'')
            if not body.startswith(b'b64.') or not body.isascii():
                job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
                self.failed.emit('Could not read the Anki settings request.')
                return
            task = self.workers.submit(self.reviewer.request, 'deck_rpc', self.did, method,
                                       body[4:].decode('ascii'))
            if method == 'updateDeckConfigs':
                self.busy.emit(True)
        self.pending.append((job, task, method))
        self.poll.start()

    def finish(self):
        for item in self.pending[:]:
            job, task, method = item
            if self.stopped:
                return
            if not task.done():
                continue
            self.pending.remove(item)
            if method == 'updateDeckConfigs':
                self.busy.emit(False)
            if task.exception():
                if shiboken6.isValid(job):
                    job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
                self.failed.emit(str(task.exception()))
                continue
            result = task.result()
            self.saved |= result.get('saved', False)
            if shiboken6.isValid(job):
                self.reply(job, base64.b64decode(result.get('body', '')))
            if result.get('link'):
                self.failed.emit(result['link'])
            if result.get('close'):
                self.closed.emit(True)
                return
        if not self.pending:
            self.poll.stop()

    def shutdown(self):
        self.stopped = True
        self.poll.stop()
        for job, task, _ in self.pending:
            if shiboken6.isValid(job):
                job.fail(QWebEngineUrlRequestJob.Error.RequestAborted)
        self.pending.clear()
        self.control.shutdown(wait=False, cancel_futures=True)
        self.workers.shutdown(wait=False, cancel_futures=True)


class DeckOptionsView(PaneSurface):
    discard_requested = Signal(str)

    def __init__(self, reviewer, did, appearance, parent):
        super().__init__(parent)
        self.appearance = appearance
        self.question = None
        self.checking_close = False
        self.stopped = self.ready = self.saving = self.suspended = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet('QWebEngineView {background:transparent}')
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        profile = self.profile_private = QWebEngineProfile(QCoreApplication.instance())
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.guard = _LocalOnly(profile)
        profile.setUrlRequestInterceptor(self.guard)
        profile.downloadRequested.connect(lambda download: download.cancel())
        self.handler = _EditorFiles(reviewer, did, profile)
        profile.installUrlSchemeHandler(b'ukideck', self.handler)
        page = _Page(profile, self)
        page.route = self.handler.route
        page.setBackgroundColor(QColor('transparent'))
        page.destroyed.connect(profile.deleteLater)
        self.setPage(page)
        attrs = QWebEngineSettings.WebAttribute
        for attr in ('JavascriptCanOpenWindows', 'JavascriptCanAccessClipboard',
                     'LocalContentCanAccessRemoteUrls', 'LocalContentCanAccessFileUrls',
                     'AutoLoadIconsForPage', 'FocusOnNavigationEnabled', 'NavigateOnDropEnabled',
                     'HyperlinkAuditingEnabled', 'DnsPrefetchEnabled'):
            if hasattr(attrs, attr):
                page.settings().setAttribute(getattr(attrs, attr), False)
        self.setAcceptDrops(False)
        self.handler.ready.connect(self.loaded)
        self.handler.busy.connect(self.saving_changed)
        self.timer = QTimer(self, interval=15000, singleShot=True)
        self.timer.timeout.connect(lambda: self.handler.failed.emit('The deck options did not finish loading.'))
        self.timer.start()
        self.setUrl(QUrl('ukideck://options' + page.route + ('#night' if appearance.get('night') else '')))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, 'question', None):
            self.question.setGeometry(self.rect())

    def loaded(self):
        self.ready = True
        self.timer.stop()
        self.set_appearance(self.appearance)

    def saving_changed(self, saving):
        self.saving = saving

    def set_appearance(self, appearance):
        self.appearance = appearance
        xp = 'true' if appearance.get('xp') else 'false'
        self.page().runJavaScript(theme_script(appearance) +
                                  f"document.documentElement.toggleAttribute('data-xp', {xp})")

    def request_close(self):
        if self.stopped or self.saving or self.question or self.checking_close:
            return
        if not self.ready:
            self.handler.closed.emit(self.handler.saved)
        else:
            # Let Anki distinguish unsaved edits from a reverted form.
            self.checking_close = True
            self.page().runJavaScript('anki.deckOptionsPendingChanges()')

    def ask_discard(self, message):
        if self.stopped:
            return
        if self.suspended:
            self.freeze()
        else:
            self.discard_requested.emit(message)

    def suspend(self):
        self.suspended = True
        if not self.question:
            self.request_close()

    def freeze(self):
        if self.suspended and not self.isVisible():
            self.page().setLifecycleState(QWebEnginePage.LifecycleState.Frozen)

    def resume(self):
        self.suspended = False
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Active)

    def shutdown(self):
        self.stopped = True
        if self.question:
            self.question.answer(0)
        self.timer.stop()
        self.handler.shutdown()
        super().shutdown()
