"""Keep local card rendering and dictionary fades in sync."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QColor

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
