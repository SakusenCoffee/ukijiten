"""The browser menu is opaque even when the host window is translucent."""
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication


MENU_STYLE = """
    QMenu { background: #1f2229; color: #f1f2f6; border: 1px solid #525764; padding: 5px; }
    QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
    QMenu::item:disabled { color: #969ba8; }
    QMenu::item:selected { background: #394c69; color: white; }
    QMenu::separator { background: #424751; height: 1px; margin: 4px 6px; }
"""


class DictionaryView(QWebEngineView):
    def contextMenuEvent(self, event):
        # Keep the system's editing commands and keyboard shortcuts. Dedicated
        # menus (audio, navbar, etc.) already cancel the DOM contextmenu event.
        menu = self.createStandardContextMenu()
        menu.setStyleSheet(MENU_STYLE)
        if menu.actions():
            menu.addSeparator()
        menu.addAction('Copy CSS selector', lambda: self.copy_style('selector'))
        menu.addAction('Copy CSS rule', lambda: self.copy_style('rule'))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(event.globalPos())
        event.accept()

    def copy_style(self, field):
        def copy(value):
            if isinstance(value, str) and value:
                QApplication.clipboard().setText(value)
        expression = 'window.ukijitenMenuStyle?.' + ('rule' if field == 'rule' else 'selector')
        self.page().runJavaScript(expression, copy)
