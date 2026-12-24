"""Use the dictionary's own popup on desktops without the optional Yomitan helper.

No extra browser, network service or full-screen input window. Only the small
controller cursor is painted, and it never receives mouse or keyboard events.
"""
from dataclasses import dataclass
from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget


@dataclass(frozen=True)
class Target:
    line: int
    text: str
    rect: QRect
    vertical: bool
    line_text: str
    offset: int


def area_rect(display, region):
    x, y, w, h = region
    return QRect(round(display['x'] + x * display['width']), round(display['y'] + y * display['height']),
                 max(1, round(w * display['width'])), max(1, round(h * display['height'])))


def targets(display, lines):
    """Each position has a bounded lookahead on the same line for longest-match lookup."""
    for line_no, line in enumerate(lines):
        outer = line['bounding_rect']
        vertical = (outer['y3'] - outer['y1']) * display['height'] > (outer['x3'] - outer['x1']) * display['width']
        words = line.get('words') or [line]
        line_text = ''.join(word.get('text') or '' for word in words)
        offset = len(line_text)
        following = ''
        found = []
        for word in reversed(words):
            text = word.get('text') or ''
            box = word['bounding_rect']
            count = len(text)
            offset -= count
            for index in reversed(range(count)):
                following = text[index] + following[:31]
                if not text[index].isalnum():
                    continue
                w, h = box['x3'] - box['x1'], box['y3'] - box['y1']
                x, y = box['x1'], box['y1']
                if vertical:
                    h /= count
                    y += h * index
                else:
                    w /= count
                    x += w * index
                if w > 0 and h > 0 and 0 <= x+w/2 <= 1 and 0 <= y+h/2 <= 1:
                    found.append(Target(line_no, following, area_rect(display, (x,y,w,h)), vertical,
                                        line_text, offset + index))
        yield from reversed(found)


def adjacent(items, point, current, direction):
    """Prefer the current text line. Wrap when the requested edge is reached."""
    horizontal = direction in ('left', 'right')
    sign = -1 if direction in ('left', 'up') else 1
    along = current and horizontal != current.vertical
    choices = []
    for item in items:
        if current and not along and item.line == current.line:
            continue
        delta = item.rect.center() - point
        forward, across = (delta.x(), delta.y()) if horizontal else (delta.y(), delta.x())
        forward *= sign
        if abs(forward) <= 2:
            continue
        same = along and item.line == current.line
        score = forward * (1 if forward > 0 else .25) + 4 * abs(across)
        choices.append(((forward < 0, not same, score), item))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


class Pointer(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus |
                         Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(16, 16)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for shade, width in (('#161821', 4), ('#88d7bc', 2)):
            painter.setPen(QPen(QColor(shade), width))
            painter.drawEllipse(3, 3, 10, 10)
        painter.end()


class LocalOverlay(QObject):
    lookup = Signal(str, QPoint, str)
    dismiss = Signal()

    def __init__(self, gamepad, parent):
        super().__init__(parent)
        self.pad = gamepad
        self.poll = QTimer(self, interval=35)
        self.poll.timeout.connect(self.scan_pointer)
        self.hide_timer = QTimer(self, singleShot=True)
        self.hide_timer.timeout.connect(self.hide_popup)
        self.pointer = None
        self.context = ''
        self.items = []
        self.current = self.opened = self.last_mouse = self.point = None
        self.active = False
        self.region = (0, 0, 1, 1)
        self.display = None
        self.scope = ''
        self.options = {}

    def update(self, display, lines, context):
        self.display = display
        self.context = context
        self.items = list(targets(display, lines))
        self.current = self.last_mouse = None
        if not self.items:
            self.hide_popup()
        if self.items and not self.active:
            self.poll.start()
        else:
            self.poll.stop()
        if self.active:
            self.render()

    def scan_pointer(self):
        # Poll only during an active scan. Never register a global shortcut or grab a mouse.
        if not QGuiApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.last_mouse = None
            return
        target = self.target_at(QCursor.pos())
        if target and target != self.last_mouse:
            self.show_lookup(target)
        self.last_mouse = target

    def target_at(self, point):
        return next((item for item in self.items if item.rect.contains(point)), None)

    def show_lookup(self, target):
        if target is None:
            return
        self.hide_timer.stop()
        self.opened = target
        self.lookup.emit(target.text, target.rect.center(), self.context)
        if self.active and self.options.get('auto_hide') and not self.options.get('auto_lookup'):
            self.hide_timer.start(round(self.options.get('hide_seconds', 3) * 1000))

    def popup_closed(self):
        self.opened = None
        self.hide_timer.stop()

    def hide_popup(self):
        if self.opened:
            self.popup_closed()
            self.dismiss.emit()

    def render(self, moved=False):
        if not self.display or not self.active:
            return
        bounds = area_rect(self.display, self.region)
        if self.point is None:
            if not self.items:
                return
            self.point = self.items[0].rect.center() - bounds.topLeft()
        point = bounds.topLeft() + self.point
        clipped = bounds.intersected(area_rect(self.display, (0,0,1,1)))
        if clipped.isEmpty():
            return
        point.setX(min(clipped.right(), max(clipped.left(), point.x())))
        point.setY(min(clipped.bottom(), max(clipped.top(), point.y())))
        self.point = point - bounds.topLeft()
        if not self.pointer:
            self.pointer = Pointer()
        self.pointer.move(point - QPoint(8,8))
        self.pointer.show()
        previous = self.current
        self.current = self.target_at(point)
        if moved:
            self.pad.remember({'scope': self.scope, 'position': [self.point.x(), self.point.y()]})
            if not self.options.get('auto_hide'):
                self.hide_popup()
        if self.options.get('auto_lookup') and previous != self.current:
            if self.current:
                self.show_lookup(self.current)
            else:
                self.hide_popup()

    def command(self, message):
        action = message['action']
        if action == 'geometry':
            self.region = message['region']
            if self.scope != message['scope']:
                self.scope = message['scope']
                position = message.get('position')
                self.point = QPoint(*map(round, position)) if position else None
        elif action == 'options':
            self.options = message
            self.current = None
            self.render()
        elif action == 'activate':
            self.active = message['active']
            self.hide_popup()
            self.current = None
            if self.active:
                self.poll.stop()
                self.render()
            else:
                if self.pointer:
                    self.pointer.hide()
                if self.items:
                    self.poll.start()
        elif self.active and action == 'lookup' and not self.options.get('auto_lookup'):
            if self.opened and self.options.get('lookup_mode') == 'toggle' and (
                    not self.options.get('auto_hide') or self.opened == self.current):
                self.hide_popup()
            else:
                self.show_lookup(self.current)
        elif self.active and action == 'lookup_release' and not self.options.get('auto_hide'):
            self.hide_popup()
        elif self.active and self.point is not None and action in ('move', 'stick'):
            origin = area_rect(self.display, self.region).topLeft()
            if action == 'move':
                word = adjacent(self.items, self.point + origin, self.current, message['direction'])
                if not word:
                    return
                self.point = word.rect.center() - origin
            else:
                self.point += QPoint(round(message['x']), round(message['y']))
            self.render(moved=True)

    def stop(self):
        self.poll.stop()
        self.hide_popup()
        if self.pointer:
            self.pointer.hide()
            self.pointer.deleteLater()
            self.pointer = None
        self.context = self.scope = ''
        self.display = self.point = self.current = self.last_mouse = None
        self.active = False
        self.items = []
