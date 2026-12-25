"""Isolated Anki card renderer. Only the private collection supplies media."""
from concurrent.futures import ThreadPoolExecutor
import html
import json
import mimetypes
import sys
from urllib.parse import quote

from PySide6.QtCore import QBuffer, QCoreApplication, QIODevice, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
import shiboken6
from anki_card_content import COMPARE_TYPED, SOUND
from anki_surface import PaneSurface


def register_card_scheme():
    """Qt requires scheme registration before the application is constructed."""
    if not QWebEngineUrlScheme.schemeByName(b'ukicard').name():
        scheme = QWebEngineUrlScheme(b'ukicard')
        scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme)
        QWebEngineUrlScheme.registerScheme(scheme)
    if not QWebEngineUrlScheme.schemeByName(b'ukideck').name():
        scheme = QWebEngineUrlScheme(b'ukideck')
        scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        flags = QWebEngineUrlScheme.Flag
        scheme.setFlags(flags.SecureScheme | flags.CorsEnabled | flags.FetchApiAllowed)
        QWebEngineUrlScheme.registerScheme(scheme)


# The note supplies layout, interactions and media. Keep the dictionary
# visible through the page, including templates with !important night styles.
# Limit the overrides to the page and text roles. In particular, image
# occlusions, answer comparisons and hints need their own paint and visibility.
CARD_STYLE = """
@layer dictionary {
  html:root, body.card, body.card #qa, #qa .lapis-card, #qa .lapis-card :is(.main-def,.dh-left) {
    background:transparent !important;
    box-shadow:none !important;
    backdrop-filter:none !important;
  }
  body.card, body.card #qa {
    color:var(--uki-definition) !important;
    --fg-color:var(--uki-definition) !important;
    --fg-subtle:var(--uki-muted) !important;
    --bg-color:var(--uki-panel) !important;
    --bold:var(--uki-headword) !important;
  }
  #qa :is(.front-vocab,.vocab,.headword,.expression) {
    color:var(--uki-headword) !important;
    font-family:var(--font-serif,var(--uki-font)),var(--uki-font) !important;
  }
  #qa :is(.front-sentence,.sentence,.sentence-vertical,.sentence-mobile,.example-sentence,.hint) {
    color:var(--uki-example) !important;
    font-family:var(--sentence-font,var(--uki-font)),var(--uki-font) !important;
  }
  #qa :is(.reading,.vocab rt,.front-vocab rt) { color:var(--uki-reading) !important }
  #qa .pitch { color:var(--uki-pitch) !important }
  #qa .lapis-card .main-def { font-family:var(--dictionary-font,var(--uki-font)),var(--uki-font) !important }
  #qa #settings-menu #settings-button { min-width:28px; min-height:28px; color:var(--uki-muted) !important }
  #qa #settings-panel { background:var(--uki-panel) !important;color:var(--uki-definition) !important }
}
body {font:20px/1.6 var(--uki-font);margin:12px;overflow-wrap:anywhere;text-align:center}
body.nightMode {color-scheme:dark}
hr {border:0;border-top:1px solid color-mix(in srgb,currentColor 26%,transparent)}
a {color:var(--uki-reading)}
input#typeans {color:inherit;background:transparent;border:1px solid var(--uki-muted);border-radius:5px}
input#typeans:focus-visible {outline:2px solid var(--uki-accent)}
"""


def theme_script(appearance):
    # Install the same computed colors at first paint and on live theme
    # changes. CSS values never become executable markup or selectors.
    values = {key: appearance[key] for key in (
        'font', 'headword', 'reading', 'definition', 'example', 'pitch', 'panel', 'muted', 'accent', 'on'
    ) if isinstance(appearance.get(key), str)}
    encoded = json.dumps(values).replace('<', r'\u003c')
    night = 'true' if appearance.get('night') else 'false'
    return f"""
    (() => {{
        const root = document.documentElement;
        for (const [name, value] of Object.entries({encoded}))
            root.style.setProperty('--uki-' + name, value);
        for (const node of [root, document.body]) {{
            if (!node) continue;
            for (const mode of ['nightMode','night_mode']) node.classList.toggle(mode, {night});
        }}
    }})();"""


def card_document(card, back, appearance, typed_answer='', play_buttons=True):
    markup = card.back if back else card.front
    mode = 'nightMode night_mode' if appearance.get('night') else ''
    platform = {'darwin': 'mac', 'win32': 'win'}.get(sys.platform, 'linux')

    def sound(match):
        name = html.unescape(match[1])
        src = quote(name, safe='')
        if name.lower().endswith(('.mp4', '.webm', '.ogv')):
            return f'<video src="{src}" controls preload="none"></video>'
        if not play_buttons:
            return ''
        return (f'<a class="replay-button soundLink" href="#" aria-label="Replay audio" '
                f'onclick="const a=this.querySelector(\'audio\');a.currentTime=0;a.play();return false">'
                f'<svg class="playImage" viewBox="0 0 32 32"><circle cx="16" cy="16" r="14"/>'
                f'<path d="M13 9v14l10-7Z"/></svg><audio src="{src}" preload="none"></audio></a>')

    markup = SOUND.sub(sound, markup)
    compare = COMPARE_TYPED if 'id="typedResponse"' in markup else ''
    if typed_answer:
        value = json.dumps(typed_answer).replace('<', r'\u003c')
        if back:
            compare += f'sessionStorage.setItem("ukiAnswer{int(card.id)}",{value});'
        else:
            markup += (f'<script>{{const field=document.querySelector("input#typeans");'
                       f'if(field){{field.value={value};field.dispatchEvent(new Event("input"))}}}}</script>')
    return f"""<!doctype html>
<html class="{platform} {mode}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self' 'unsafe-inline';
script-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob:;
font-src 'self' data:; base-uri 'none'; form-action 'none'; frame-src 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>{CARD_STYLE}
img, video, audio {{max-width:100%}}
img, video {{height:auto}} #qa {{min-height:1em}}
.replay-button svg {{width:32px;height:32px;vertical-align:middle}}
.replay-button circle {{fill:transparent;stroke:currentColor}} .replay-button path {{fill:currentColor}}
#typeans {{font:inherit;max-width:100%;box-sizing:border-box;line-height:1.75}}
input#typeans {{width:100%}} code#typeans {{white-space:pre-wrap;font-variant-ligatures:none}}
.typeGood {{background:#afa;color:#000}} .typeBad {{background:#faa;color:#000}}
.typeMissed {{background:#ccc;color:#000}}
</style>
<script>{theme_script(appearance)}
var onUpdateHook=[],onShownHook=[];{compare}</script></head>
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
        if url.path() == '/' and url.query() == 'audio':
            self.reply(job, 'text/html', b'<!doctype html><title>Audio</title>')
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


class CardView(PaneSurface):
    rendered = Signal(bool)

    def __init__(self, reviewer, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet('QWebEngineView {background:transparent}')
        # Keep the private profile alive until the last page has been retired.
        profile = self.profile_private = QWebEngineProfile(QCoreApplication.instance())
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.guard = _OfflineOnly(profile)
        profile.setUrlRequestInterceptor(self.guard)
        profile.downloadRequested.connect(lambda download: download.cancel())
        self.handler = _CollectionMedia(reviewer, profile)
        profile.installUrlSchemeHandler(b'ukicard', self.handler)
        page = _CardPage(profile, self)
        page.setBackgroundColor(QColor('transparent'))
        page.destroyed.connect(profile.deleteLater)
        page.revision = ''
        self.setPage(page)
        attributes = QWebEngineSettings.WebAttribute
        # Templates can keep display options while this window is open. The
        # profile is off the record and is never shared with the dictionary.
        page.settings().setAttribute(attributes.LocalStorageEnabled, True)
        page.settings().setAttribute(attributes.PlaybackRequiresUserGesture, False)
        for name in ('JavascriptCanOpenWindows', 'JavascriptCanAccessClipboard',
                     'LocalContentCanAccessRemoteUrls', 'LocalContentCanAccessFileUrls', 'AutoLoadIconsForPage',
                     'FocusOnNavigationEnabled', 'NavigateOnDropEnabled', 'DnsPrefetchEnabled',
                     'JavascriptCanPaste', 'HyperlinkAuditingEnabled', 'BackForwardCacheEnabled'):
            if hasattr(attributes, name):
                page.settings().setAttribute(getattr(attributes, name), False)
        self.setAcceptDrops(False)
        self.revision = 0
        self.pending_appearance = None
        self.audio_page = None
        self.pending_audio = ()
        self.loadFinished.connect(self.loaded)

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
        if self.pending_appearance is not None:
            self.page().runJavaScript(theme_script(self.pending_appearance))
            self.pending_appearance = None
        def ready(value):
            if shiboken6.isValid(self) and revision == self.revision and value == self.handler.revision:
                QTimer.singleShot(50, self, lambda: self.rendered.emit(True) if revision == self.revision else None)
        self.page().runJavaScript("location.search.slice(1)", ready)

    def navigate(self, data):
        self.stop()
        self.handler.clear()
        self.pending_appearance = None
        self.revision += 1
        self.handler.revision = self.page().revision = f'v={self.revision}'
        self.handler.document = data
        self.setUrl(QUrl('ukicard://view/?' + self.handler.revision))

    def show_card(self, card, back, appearance, typed_answer='', play_buttons=True):
        self.navigate(card_document(card, back, appearance, typed_answer, play_buttons))

    def play_audio(self, filenames, interrupt=True):
        page = self.page()
        if not interrupt:
            # Only this preference needs an audio context that survives
            # turning over the card. Keep it on the private media origin.
            if not self.audio_page:
                self.audio_page = _CardPage(self.profile_private, self)
                self.audio_page.revision = 'audio'
                self.audio_page.settings().setAttribute(
                    QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
                self.audio_page.loadFinished.connect(self.audio_ready)
                self.pending_audio = filenames
                self.audio_page.setUrl(QUrl('ukicard://view/?audio'))
                return
            if self.audio_page.isLoading():
                self.pending_audio = filenames
                return
            page = self.audio_page
        sources = json.dumps([quote(name, safe='') for name in filenames])
        page.runJavaScript("""
        (sources => {
            const previous = window.ukiPlayback;
            const audio = window.ukiPlayback ??= new Audio();
            const playNext = () => {
                if (audio.onended !== playNext || !sources.length) return;
                audio.src = sources.shift();
                audio.play().catch(playNext);
            };
            audio.onended = playNext;
            if (!previous || audio.paused || location.search !== '?audio') playNext();
        })(""" + sources + ")")

    def audio_ready(self, ok):
        if self.sender() is self.audio_page and ok and self.present and self.pending_audio:
            self.play_audio(self.pending_audio, interrupt=False)
            self.pending_audio = ()

    def audio_active(self):
        return self.page().recentlyAudible() or bool(
            self.audio_page and (self.audio_page.isLoading() or self.audio_page.recentlyAudible()))

    def set_present(self, visible, duration=0):
        if not visible and self.audio_page:
            self.audio_page.setAudioMuted(True)
            self.audio_page.deleteLater()
            self.audio_page = None
            self.pending_audio = ()
        super().set_present(visible, duration)

    def set_appearance(self, appearance):
        # Reloading loses the typed response, playback position and scroll.
        if self.page().isLoading():
            self.pending_appearance = appearance
        else:
            self.page().runJavaScript(theme_script(appearance))

    def reset(self):
        if self.handler.document:
            self.navigate(b'<!doctype html><title></title>')

    def shutdown(self):
        self.set_present(False)
        super().shutdown()
        self.handler.shutdown()
