"""Native WebEngine surfaces placed inside the Anki pane."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
)

from web_menu import DictionaryView


class PaneSurface(DictionaryView):
    def __init__(self, parent):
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

    def set_present(self, visible, duration=0):
        """Fade the embedded browser along with the outer dictionary."""
        if self.present == visible:
            return
        self.present = visible
        self.page().setAudioMuted(not visible)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
        self.fade.stop()
        layer = self.focusProxy()
        if self.quick_type and isinstance(layer, self.quick_type) and layer.quickWindow():
            item = layer.quickWindow().contentItem()
            layer.setClearColor(QColor('transparent'))
            if duration:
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

    def shutdown(self):
        self.fade.stop()
        self.stop()


ANKIWEB_URL = 'https://ankiweb.net/decks'
# Anki deliberately serves the study and editing pages on a different
# origin from account / login. See https://github.com/ankitects/anki/security
_SITES = ('ankiweb.net', 'ankiuser.net')


def _official_url(url, *, resources=False):
    if (not url.isValid() or url.scheme() != 'https' or url.port(443) != 443
            or url.userInfo()):
        return False
    host = url.host()
    return host in _SITES or (resources and any(host.endswith('.' + site) for site in _SITES))


class _WebRequests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        # Web cards can include remote resources. Keep local media, local
        # services (including AnkiConnect), and the dictionary out of reach.
        url = info.requestUrl()
        if url.scheme() in ('data', 'blob', 'about'):
            return
        if not _official_url(url, resources=True):
            info.block(True)


class AnkiWebProfile(QWebEngineProfile):
    """A private browser session separated from local cards and the app."""

    def __init__(self, parent):
        super().__init__(parent)
        self.guard = _WebRequests(self)
        self.setUrlRequestInterceptor(self.guard)
        self.downloadRequested.connect(lambda download: download.cancel())


class _Website(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, isMainFrame):
        return _official_url(url) and (isMainFrame or url.host() == 'ankiuser.net')

    def createWindow(self, kind):
        return None

    def chooseFiles(self, *args):
        return []

    def javaScriptConsoleMessage(self, *args):
        pass


class AnkiWebView(PaneSurface):
    """Show the official site directly. No injected scripts, app bridge or form handling."""

    def __init__(self, profile, parent):
        super().__init__(parent)
        page = _Website(profile, self)
        self.setPage(page)
        self.setAcceptDrops(False)
        attributes = QWebEngineSettings.WebAttribute
        for name in ('JavascriptCanOpenWindows', 'JavascriptCanAccessClipboard', 'JavascriptCanPaste',
                     'LocalContentCanAccessFileUrls', 'NavigateOnDropEnabled', 'FocusOnNavigationEnabled',
                     'HyperlinkAuditingEnabled', 'DnsPrefetchEnabled'):
            if hasattr(attributes, name):
                page.settings().setAttribute(getattr(attributes, name), False)
        page.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)

    def open_decks(self):
        self.setUrl(QUrl(ANKIWEB_URL))
