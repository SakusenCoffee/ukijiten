"""Isolated Anki card renderer. Collection media is read through AnkiConnect."""
from concurrent.futures import ThreadPoolExecutor
import html
import mimetypes
import sys
from urllib.parse import quote

from PySide6.QtCore import QBuffer, QCoreApplication, QEasingCurve, QIODevice, QPropertyAnimation, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
import shiboken6
from anki_card_content import COMPARE_TYPED, SOUND


def register_card_scheme():
    """Qt requires scheme registration before the application is constructed."""
    if not QWebEngineUrlScheme.schemeByName(b'ukicard').name():
        scheme = QWebEngineUrlScheme(b'ukicard')
        scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme)
        QWebEngineUrlScheme.registerScheme(scheme)


def card_document(card, back, night):
    markup = card.back if back else card.front
    # card.question() usually includes the note type's stylesheet already.
    css = '' if card.css in markup else card.css
    mode = 'nightMode night_mode' if night else ''
    platform = {'darwin': 'mac', 'win32': 'win'}.get(sys.platform, 'linux')

    def sound(match):
        name = html.unescape(match[1])
        src = quote(name, safe='')
        if name.lower().endswith(('.mp4', '.webm', '.ogv')):
            return f'<video src="{src}" controls preload="none"></video>'
        return (f'<a class="replay-button soundLink" href="#" aria-label="Replay audio" '
                f'onclick="const a=this.querySelector(\'audio\');a.currentTime=0;a.play();return false">'
                f'<svg class="playImage" viewBox="0 0 32 32"><circle cx="16" cy="16" r="14"/>'
                f'<path d="M13 9v14l10-7Z"/></svg><audio src="{src}" preload="none"></audio></a>')

    markup = SOUND.sub(sound, markup)
    compare = COMPARE_TYPED if 'id="typedResponse"' in markup else ''
    return f"""<!doctype html>
<html class="{platform} {mode}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self' 'unsafe-inline';
script-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:;
font-src 'self' data:; base-uri 'none'; form-action 'none'; frame-src 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body {{color:#222;background:white;margin:16px;overflow-wrap:anywhere}}
body.nightMode {{color:#eee;background-color:#202124;color-scheme:dark}}
img, video, audio {{max-width:100%}}
img, video {{height:auto}} #qa {{min-height:1em}}
.replay-button svg {{width:32px;height:32px;vertical-align:middle}}
.replay-button circle {{fill:#f6f6f6;stroke:#777}} .replay-button path {{fill:#444}}
#typeans {{font:inherit;max-width:100%;box-sizing:border-box;line-height:1.75}}
input#typeans {{width:100%}} code#typeans {{white-space:pre-wrap;font-variant-ligatures:none}}
.typeGood {{background:#afa;color:#000}} .typeBad {{background:#faa;color:#000}}
.typeMissed {{background:#ccc;color:#000}}
{css}</style>
<script>var onUpdateHook=[],onShownHook=[];{compare}</script></head>
<body class="card card{int(card.ordinal)+1} {mode}"><div id="qa">{markup}</div>
<script>for (const fn of [...onUpdateHook,...onShownHook]) {{try {{fn()}} catch (_) {{}}}}</script>
</body></html>""".encode()


def card_url(url):
    return url.scheme() == 'ukicard' and url.host() == 'view'


class _OfflineOnly(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        if not card_url(url) and url.scheme() not in ('data', 'blob'):
            info.block(True)


class _CardPage(QWebEnginePage):
    """No dictionary bridge, navigation, file picker or permission dialogs."""

    def acceptNavigationRequest(self, url, kind, isMainFrame):
        return isMainFrame and card_url(url) and url.path() == '/' and url.query() == self.revision

    def createWindow(self, kind):
        return None

    def chooseFiles(self, *args):
        return []

    def javaScriptAlert(self, *args):
        pass

    def javaScriptConfirm(self, *args):
        return False

    def javaScriptPrompt(self, *args):
        return False, ''

    def javaScriptConsoleMessage(self, *args):
        pass


class _CollectionMedia(QWebEngineUrlSchemeHandler):
    def __init__(self, reviewer, profile):
        super().__init__(profile)
        self.reviewer = reviewer
        self.document = b''
        self.revision = ''
        self.pending = []
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix='anki-media')
        self.poll = QTimer(self)
        self.poll.setInterval(20)
        self.poll.timeout.connect(self.finish)

    def clear(self):
        self.document = b''
        for job, _, task in self.pending:
            task.cancel()
            if shiboken6.isValid(job):
                job.fail(QWebEngineUrlRequestJob.Error.RequestAborted)
        self.pending.clear()
        self.poll.stop()

    def shutdown(self):
        self.clear()
        self.workers.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def reply(job, mime, data):
        buffer = QBuffer(job)
        buffer.setData(data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(mime.encode('ascii'), buffer)

    def requestStarted(self, job):
        url = job.requestUrl()
        if not card_url(url) or job.requestMethod() != b'GET' or self.reviewer.closed.is_set():
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        if url.path() == '/' and url.query() == self.revision and self.document:
            self.reply(job, 'text/html', self.document)
            return
        name = url.path(QUrl.ComponentFormattingOption.FullyDecoded)[1:]
        mime = mimetypes.guess_type(name)[0] or ''
        if (not mime.startswith(('image/', 'audio/', 'video/', 'font/'))
                and mime not in ('text/css', 'application/javascript', 'text/javascript')):
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        if len(self.pending) >= 64:
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        self.pending.append((job, mime, self.workers.submit(self.reviewer.media, name)))
        self.poll.start()

    def finish(self):
        for item in self.pending[:]:
            job, mime, task = item
            if not shiboken6.isValid(job):
                self.pending.remove(item)
                task.cancel()
            elif task.done():
                self.pending.remove(item)
                if task.cancelled() or task.exception():
                    job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
                else:
                    self.reply(job, mime, task.result())
        if not self.pending:
            self.poll.stop()


class CardView(QWebEngineView):
    rendered = Signal(bool)

    def __init__(self, reviewer, parent):
        # Load the optional widget binding before WebEngine creates its
        # rendering surface. A plain QWidget backend still works without it.
        try:
            from PySide6.QtQuickWidgets import QQuickWidget
        except ImportError:
            QQuickWidget = None
        super().__init__(parent)
        self.quick_type = QQuickWidget
        self.present = False
        self.fade = QPropertyAnimation(self)
        self.fade.setPropertyName(b'opacity')
        self.fade.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade.finished.connect(self.fade_finished)
        # Keep the private profile alive until the last page has been retired.
        profile = self.profile_private = QWebEngineProfile(QCoreApplication.instance())
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.guard = _OfflineOnly(profile)
        profile.setUrlRequestInterceptor(self.guard)
        profile.downloadRequested.connect(lambda download: download.cancel())
        self.handler = _CollectionMedia(reviewer, profile)
        profile.installUrlSchemeHandler(b'ukicard', self.handler)
        page = _CardPage(profile, self)
        page.destroyed.connect(profile.deleteLater)
        page.revision = ''
        self.setPage(page)
        attributes = QWebEngineSettings.WebAttribute
        # Templates can keep display options while this window is open. The
        # profile is off the record and is never shared with the dictionary.
        page.settings().setAttribute(attributes.LocalStorageEnabled, True)
        for name in ('JavascriptCanOpenWindows', 'JavascriptCanAccessClipboard',
                     'LocalContentCanAccessRemoteUrls', 'LocalContentCanAccessFileUrls', 'AutoLoadIconsForPage',
                     'FocusOnNavigationEnabled', 'NavigateOnDropEnabled', 'DnsPrefetchEnabled',
                     'JavascriptCanPaste', 'HyperlinkAuditingEnabled', 'BackForwardCacheEnabled'):
            if hasattr(attributes, name):
                page.settings().setAttribute(getattr(attributes, name), False)
        self.setAcceptDrops(False)
        self.revision = 0
        self.loadFinished.connect(self.loaded)

    def set_present(self, visible, duration=0):
        """Fade the card's actual surface along with the outer dictionary."""
        if self.present == visible:
            return
        self.present = visible
        self.page().setAudioMuted(not visible)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
        self.fade.stop()
        layer = self.focusProxy()
        if self.quick_type and isinstance(layer, self.quick_type) and layer.quickWindow():
            item = layer.quickWindow().contentItem()
            if duration:
                layer.setClearColor(QColor('transparent'))
                self.fade.setTargetObject(item)
                self.fade.setDuration(duration)
                self.fade.setStartValue(item.opacity())
                self.fade.setEndValue(float(visible))
                self.show()
                self.fade.start()
                return
            item.setOpacity(float(visible))
        self.setVisible(visible)

    def fade_finished(self):
        if not self.present:
            self.hide()

    def loaded(self, ok):
        revision = self.revision
        if self.url().query() != self.handler.revision or self.page().isLoading():
            return
        self.history().clear()
        # A cancelled navigation may finish after its replacement started.
        # Only allow ratings once the new answer has actually been painted.
        if not ok:
            self.rendered.emit(False)
            return
        def ready(value):
            if shiboken6.isValid(self) and revision == self.revision and value == self.handler.revision:
                QTimer.singleShot(50, self, lambda: self.rendered.emit(True) if revision == self.revision else None)
        self.page().runJavaScript("location.search.slice(1)", ready)

    def navigate(self, data, night):
        self.stop()
        self.handler.clear()
        self.revision += 1
        self.handler.revision = self.page().revision = f'v={self.revision}'
        self.handler.document = data
        self.page().setBackgroundColor(QColor('#202124' if night else '#ffffff'))
        self.setUrl(QUrl('ukicard://view/?' + self.handler.revision))

    def show_card(self, card, back, night):
        self.navigate(card_document(card, back, night), night)

    def set_night(self, night):
        # Reloading loses the typed response, playback position and scroll.
        self.page().setBackgroundColor(QColor('#202124' if night else '#ffffff'))
        self.page().runJavaScript("""
            for (const node of [document.documentElement, document.body]) {
                for (const mode of ['nightMode', 'night_mode']) node.classList.toggle(mode, %s);
            }
        """ % ('true' if night else 'false'))

    def reset(self):
        if self.handler.document:
            self.navigate(b'<!doctype html><title></title>', False)

    def shutdown(self):
        self.fade.stop()
        self.stop()
        self.handler.shutdown()
