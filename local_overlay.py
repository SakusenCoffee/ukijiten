"""Use the dictionary's own popup on desktops without the optional Yomitan helper.

Cursor and word outlines are click-through. Mouse lookup keeps the original
glyph targets even when the controller is navigating whole words.
"""
import base64
from dataclasses import dataclass, replace
from itertools import groupby
import re
from unicodedata import east_asian_width
from PySide6.QtCore import QObject, QPoint, QRect, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget
from ocr_cursor import builtin_cursor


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
    left, top = round(x * display['width']), round(y * display['height'])
    right, bottom = round((x + w) * display['width']), round((y + h) * display['height'])
    return QRect(display['x'] + left, display['y'] + top, max(1, right - left), max(1, bottom - top))


def targets(display, lines):
    """Each position has a bounded lookahead on the same line for longest-match lookup."""
    for line_no, line in enumerate(lines):
        outer = line['bounding_rect']
        vertical = (outer['y3'] - outer['y1']) * display['height'] > (outer['x3'] - outer['x1']) * display['width']
        words = line.get('words') or [line]
        # ScreenAI may leave spaces out of the boxes but keep them in the line.
        joined = ''.join(word.get('text') or '' for word in words)
        line_text = line.get('text') or joined
        if ''.join(line_text.split()) != ''.join(joined.split()):
            line_text = joined
        offset = 0
        for word in words:
            text = word.get('text') or ''
            box = word['bounding_rect']
            # Only estimate advances within a single multi-glyph OCR box.
            # A half-width digit occupies less space than a full-width kanji.
            widths = [2 if east_asian_width(char) in ('W', 'F') else 1 for char in text]
            total = sum(widths)
            advance = 0
            for char, width in zip(text, widths):
                previous = advance
                advance += width
                if char.isspace():
                    continue
                while offset < len(line_text) and line_text[offset].isspace():
                    offset += 1
                start = offset
                offset += 1
                if not char.isalnum():
                    continue
                w, h = box['x3'] - box['x1'], box['y3'] - box['y1']
                x, y = box['x1'], box['y1']
                if vertical:
                    y += h * previous / total
                    h *= width / total
                else:
                    x += w * previous / total
                    w *= width / total
                if w > 0 and h > 0 and 0 <= x+w/2 <= 1 and 0 <= y+h/2 <= 1:
                    yield Target(line_no, line_text[start:start+32], area_rect(display, (x,y,w,h)),
                                 vertical, line_text, start)


def word_targets(glyphs, ranges):
    """Use the whole ink rectangle for movement and the first glyph for lookup."""
    for line, group in groupby(glyphs, key=lambda item: item.line):
        items = list(group)
        index = 0
        for start, end in ranges[line]:
            while index < len(items) and items[index].offset < start:
                index += 1
            if index == len(items):
                break
            first = items[index]
            if first.offset >= end:
                continue
            rect = first.rect
            while index < len(items) and items[index].offset < end:
                rect = rect.united(items[index].rect)
                index += 1
            yield replace(first, rect=rect)


def nearest(items, point):
    def distance(item):
        rect = item.rect
        dx = max(0, rect.left() - point.x(), point.x() - rect.right())
        dy = max(0, rect.top() - point.y(), point.y() - rect.bottom())
        return dx * dx + dy * dy
    return min(items, key=distance, default=None)


def adjacent(items, point, current, direction):
    """Prefer the current text line. Wrap when the requested edge is reached."""
    horizontal = direction in ('left', 'right')
    sign = -1 if direction in ('left', 'up') else 1
    along = current and horizontal != current.vertical
    if current:
        point = current.rect.center()
    choices = []
    for item in items:
        if item is current or current and not along and item.line == current.line:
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


class Guide(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus |
                         Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class Pointer(Guide):
    def configure(self, options):
        size = options.get('cursor_size', 16)
        self.setFixedSize(size, size)
        source = options.get('cursor_src') or builtin_cursor('ring')
        self.image = QImage.fromData(base64.b64decode(source.split(',', 1)[1]), 'PNG')
        offset = round(size / 12) if options.get('cursor_style') == 'arrow' else size // 2
        self.hotspot = QPoint(offset, offset)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(QPoint(), size.expandedTo(QSize(1, 1)))
        target.moveCenter(self.rect().center())
        painter.drawImage(target, self.image)
        painter.end()


class WordOutlines(Guide):
    def configure(self, items, color):
        bounds = QRect()
        for item in items:
            bounds = bounds.united(item.rect)
        self.rectangles = [item.rect.translated(-bounds.topLeft()).adjusted(0, 0, -1, -1)
                           for item in items]
        self.color = QColor(color)
        self.setGeometry(bounds)
        self.show()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(self.color, 1))
        painter.drawRects(self.rectangles)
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
        self.pointer = self.outlines = None
        self.context = ''
        self.segment = None
        self.texts = self.segmented = ()
        self.ranges = []
        self.glyphs = []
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
        self.glyphs = list(targets(display, lines))
        texts = [''] * len(lines)
        for glyph in self.glyphs:
            texts[glyph.line] = glyph.line_text
        self.texts = tuple(texts)
        self.current = self.last_mouse = None
        if self.glyphs:
            self.poll.start()
        else:
            self.poll.stop()
            self.hide_popup()
        if self.active:
            self.prepare_words()

    def prepare_words(self):
        texts = self.texts
        if texts == self.segmented:
            self.set_ranges(texts, self.ranges)
        elif self.segment and self.glyphs:
            self.items = []
            self.hide_guides()
            self.segment(texts, lambda ranges: self.set_ranges(texts, ranges))
        else:
            self.set_ranges(texts, None)

    def set_ranges(self, texts, ranges):
        if texts != self.texts or not self.active:
            return
        if not ranges:
            ranges = [[match.span() for match in re.finditer(r'[^\W_]+', text)] for text in texts]
        self.segmented, self.ranges = texts, ranges
        self.items = list(word_targets(self.glyphs, ranges))
        self.draw_outlines()
        self.render()

    def draw_outlines(self):
        if self.active and self.items and self.options.get('show_boxes', True):
            if not self.outlines:
                self.outlines = WordOutlines()
            self.outlines.configure(self.items, self.options.get('box_color', '#88d7bc'))
        elif self.outlines:
            self.outlines.hide()

    def hide_guides(self):
        for widget in (self.pointer, self.outlines):
            if widget:
                widget.hide()

    def scan_pointer(self):
        # Poll only during an active scan. Never register a global shortcut or grab a mouse.
        if not QGuiApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.last_mouse = None
            return
        point = QCursor.pos()
        target = next((item for item in self.glyphs if item.rect.contains(point)), None)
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
        if not self.items:
            self.hide_guides()
            return
        bounds = area_rect(self.display, self.region)
        if self.point is None:
            self.point = self.items[0].rect.center() - bounds.topLeft()
        point = bounds.topLeft() + self.point
        clipped = bounds.intersected(area_rect(self.display, (0,0,1,1)))
        if clipped.isEmpty():
            self.hide_guides()
            return
        point.setX(min(clipped.right(), max(clipped.left(), point.x())))
        point.setY(min(clipped.bottom(), max(clipped.top(), point.y())))
        self.point = point - bounds.topLeft()
        if not self.pointer:
            self.pointer = Pointer()
            self.pointer.configure(self.options)
        self.pointer.move(point - self.pointer.hotspot)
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
            if self.options.get('auto_lookup') != message.get('auto_lookup'):
                self.hide_popup()
                self.current = None
            self.options = message
            if self.pointer:
                self.pointer.configure(message)
            self.draw_outlines()
            self.render()
        elif action in ('activate', 'reset'):
            self.active = message.get('active', False)
            self.hide_popup()
            self.current = None
            if self.active:
                self.prepare_words()
            else:
                self.hide_guides()
        elif self.active and action == 'lookup' and not self.options.get('auto_lookup'):
            if self.opened and self.options.get('lookup_mode') == 'toggle' and (
                    not self.options.get('auto_hide') or self.opened == self.current):
                self.hide_popup()
            else:
                self.show_lookup(self.current)
        elif self.active and action == 'lookup_release' and not self.options.get('auto_hide'):
            self.hide_popup()
        elif self.active and self.point is not None and self.items and action in ('move', 'stick', 'touch'):
            bounds = area_rect(self.display, self.region)
            origin = bounds.topLeft()
            if action != 'stick':
                if action == 'touch':
                    point = origin + QPoint(round(message['x'] * (bounds.width() - 1)),
                                           round(message['y'] * (bounds.height() - 1)))
                    word = nearest(self.items, point)
                else:
                    word = adjacent(self.items, self.point + origin, self.current, message['direction'])
                if not word or word.rect.center() == self.point + origin:
                    return
                self.point = word.rect.center() - origin
            else:
                self.point += QPoint(round(message['x']), round(message['y']))
            self.render(moved=True)

    def stop(self):
        self.poll.stop()
        self.hide_popup()
        self.hide_guides()
        for widget in (self.pointer, self.outlines):
            if widget:
                widget.deleteLater()
        self.pointer = self.outlines = None
        self.context = self.scope = ''
        self.display = self.point = self.current = self.last_mouse = None
        self.active = False
        self.items, self.glyphs, self.ranges = [], [], []
        self.texts = self.segmented = ()
