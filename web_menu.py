"""The browser menu is opaque even when the host window is translucent."""
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView


MENU_STYLE = """
    QMenu { background: #1f2229; color: #f1f2f6; border: 1px solid #525764; padding: 5px; }
    QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
    QMenu::item:disabled { color: #969ba8; }
    QMenu::item:selected { background: #394c69; color: white; }
    QMenu::separator { background: #424751; height: 1px; margin: 4px 6px; }
"""


PANE_ACTIONS = (
    ('Split right', 'M12 4v16', "addLookupDimension('column')"),
    ('Split down', 'M3 12h18', "addLookupDimension('row')"),
    ('Close all splits', 'M9 4v16m4-11 5 6m0-6-5 6', 'closeExtraLookups()'),
)


def pane_icon(path):
    svg = f'''<svg viewBox="0 0 24 24" fill="none" stroke="#f1f2f6" stroke-width="1.6"
        stroke-linecap="round" stroke-linejoin="round">
        <rect x="3" y="4" width="18" height="16" rx="2"/><path d="{path}"/></svg>'''
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        QSvgRenderer(svg.encode()).render(painter)
    return QIcon(pixmap)


class DictionaryView(QWebEngineView):
    def contextMenuEvent(self, event):
        # Keep the system's editing commands and keyboard shortcuts. Dedicated
        # menus (audio, navbar, etc.) already cancel the DOM contextmenu event.
        menu = self.createStandardContextMenu()
        menu.setStyleSheet(MENU_STYLE)
        menu.aboutToHide.connect(menu.deleteLater)
        event.accept()
        self.show_menu(menu, event.pos(), event.globalPos())

    def show_menu(self, menu, point, position):
        menu.popup(position)


class LookupView(DictionaryView):
    """The main document hosts the dictionary grid as well as full-page views."""

    def __init__(self, paste_image):
        super().__init__()
        self.paste_image = paste_image

    def show_menu(self, menu, point, position):
        # For encoded PNGs Chromium can paste an empty string, losing any
        # selected text. Use the same clipboard reader as the keyboard first.
        paste = self.pageAction(QWebEnginePage.WebAction.Paste)
        if paste in menu.actions():
            action = QAction(paste.icon(), paste.text(), menu)
            action.setEnabled(paste.isEnabled())
            action.triggered.connect(lambda: self.paste_image() or paste.trigger())
            menu.insertAction(paste, action)
            menu.removeAction(paste)

        def show(target):
            if not shiboken6.isValid(menu) or not shiboken6.isValid(self):
                return
            if target in ('single', 'split'):
                before = next(iter(menu.actions()), None)
                for label, path, command in (PANE_ACTIONS if target == 'split' else PANE_ACTIONS[:2]):
                    action = QAction(pane_icon(path), label, menu)
                    action.setIconVisibleInMenu(True)
                    action.triggered.connect(lambda checked=False, js=command: self.page().runJavaScript(js))
                    menu.insertAction(before, action)
                if before:
                    menu.insertSeparator(before)
            menu.popup(position)

        # The web view also hosts settings and embedded pages. Hit-test in
        # document coordinates so only a dictionary gets the pane commands.
        point = point / self.zoomFactor()
        self.page().runJavaScript(f'window.lookupMenuAt?.({point.x()},{point.y()})', show)
