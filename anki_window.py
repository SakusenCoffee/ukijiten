"""Modeless ukiAnki window. All AnkiConnect calls run off the GUI thread."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

from PySide6.QtCore import Qt, QSize, Signal, QSignalBlocker, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QShortcut
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from anki_card_view import CardView
from anki_review import Reviewer


ROOT = Path(__file__).resolve().parent
STAR = (ROOT / 'assets/stats/anki.svg').read_text()
SYMBOLS = {
    'refresh': 'M20 11a8 8 0 0 0-14-4L3 10m0-6v6h6m-5 3a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
    'sync': 'M7 20V4L2 9m5-5 5 5m5-5v16l-5-5m5 5 5-5',
    'moon': 'M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z',
    'back': 'M20 12H4m7-7-7 7 7 7',
    'next': 'M4 12h16m-7-7 7 7-7 7',
    'audio': 'M3 9v6h4l5 4V5L7 9H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
    'deck': 'M3 9h18v12H3zM5 6h14M7 3h10',
}


def icon(name, color, size=20):
    svg = (STAR.replace('<path ', f'<path fill="{color}" ') if name == 'star' else
           f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="{SYMBOLS[name]}"/></svg>')
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def colors(theme, highlight):
    css = (ROOT / 'themes' / f'{theme}.css').read_text()
    colors = dict(re.findall(r'--ui-([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;', css))
    colors = dict({'panel': '#14161b', 'fg': '#f4eff6', 'quiet': '#adb5ca', 'stroke': '#45444e',
                   'active': '#dba6d9'}, **colors)
    if highlight:
        colors['active'] = highlight
    colors['on'] = '#18161e' if QColor(colors['active']).lightness() >= 148 else '#ffffff'
    colors['light'] = QColor(colors['panel']).lightness() > 128
    color = QColor(colors['panel'])
    colors['surface'] = (color.darker(105) if colors['light'] else color.lighter(132)).name()
    return colors


def stylesheet(c):
    return f"""
    QDialog#ukiAnki {{ background:{c['panel']}; }}
    QLabel,QPushButton,QLineEdit,QAbstractItemView {{color:{c['fg']};font-size:15px}}
    QLabel#muted {{color:{c['quiet']}; font-size:14px}}
    QLabel#title {{font-size:20px;font-weight:650}}
    QLabel#heading {{font-size:24px;font-weight:600}}
    QLabel#count {{font-size:32px;font-weight:650}}
    QFrame#overview {{background:{c['surface']};border:1px solid {c['stroke']};border-radius:15px}}
    QFrame#line {{background:{c['stroke']};max-height:1px}}
    QPushButton,QLineEdit {{
        background:{c['surface']};padding:7px 13px;min-height:22px;
        border-radius:7px;border:1px solid {c['stroke']};
        selection-background-color:{c['active']};selection-color:{c['on']};
    }}
    QListWidget {{background:{c['panel']};border-radius:9px;border:1px solid {c['stroke']};
        padding:5px;outline:none;}}
    QListWidget::item {{padding:9px 12px;border-radius:6px}}
    QListWidget::item:hover {{background:{c['surface']}}}
    QListWidget::item:selected {{background:{c['active']};color:{c['on']};font-weight:600}}
    QPushButton#icon {{padding:7px;min-width:22px}}
    QPushButton:hover,QLineEdit:focus,QPushButton:focus {{border-color:{c['active']}}}
    QPushButton#primary,QPushButton:pressed,QPushButton:checked {{
        background:{c['active']};color:{c['on']};border-color:{c['active']};font-weight:600
    }}
    QPushButton#primary:hover {{border-color:{c['fg']}}}
    QPushButton:disabled {{color:{c['quiet']};border-color:{c['surface']}}}
    """


def label(text='', style=''):
    node = QLabel(text)
    node.setTextFormat(Qt.TextFormat.PlainText)
    node.setObjectName(style)
    return node


def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


def button(text, callback, style=''):
    node = QPushButton(text)
    node.setAutoDefault(False)
    node.setCursor(Qt.CursorShape.PointingHandCursor)
    node.setObjectName(style)
    node.clicked.connect(lambda: callback())
    return node


class DeckList(QListWidget):
    def currentText(self):
        item = self.currentItem()
        return item.text() if item and not item.isHidden() else ''

    def populate(self, names, selected, colors):
        symbol = icon('deck', colors['quiet'], 17)
        symbol.addPixmap(icon('deck', colors['on'], 17).pixmap(17, 17), QIcon.Mode.Selected)
        with QSignalBlocker(self):
            self.clear()
            for name in names:
                item = QListWidgetItem(symbol, name, self)
                item.setToolTip(name)
                if name == selected:
                    self.setCurrentItem(item)
        self.setMaximumHeight(min(330, max(112, len(names)*43+14)))

    def filter(self, text):
        first = None
        for i in range(self.count()):
            item = self.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())
            if not item.isHidden() and not first:
                first = item
        if not self.currentText():
            self.setCurrentItem(first)


class ReviewWindow(QDialog):
    completed = Signal(object)
    counts_ready = Signal(str, object)
    message = Signal(str)

    def __init__(self, parent, config, preferred='', theme='main', highlight=None, *, directory=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName('ukiAnki')
        self.setWindowTitle('ukiAnki')
        self.palette_colors = c = colors(theme, highlight)
        self.setStyleSheet(stylesheet(c))
        self.setWindowIcon(icon('star', c['active'], 48))
        area = self.screen().availableGeometry()
        self.resize(min(1140, int(area.width() * .86)), min(810, int(area.height() * .86)))
        self.setMinimumSize(min(540, area.width()), min(400, area.height()))
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ukianki')
        self.config = config
        self.directory = directory
        self.reviewer = Reviewer(config, self.message.emit)
        self.preferred = preferred
        self.busy = False
        self.mode = 'home'
        self.card = self.view = None
        self.index = self.total = 0
        self.back = False
        self.more = False
        self.pending_sync = False
        self.card_ready = False
        self.count_timer = QTimer(self)
        self.count_timer.setSingleShot(True)
        self.count_timer.timeout.connect(self.load_counts)
        self.completed.connect(self.finish)
        self.counts_ready.connect(self.update_counts)
        self.message.connect(self.show_status)
        self.finished.connect(self.shutdown)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        self.build()
        self.refresh()

    def tool(self, symbol, tip, callback):
        node = button('', callback, 'icon')
        node.setIcon(icon(symbol, self.palette_colors['fg']))
        node.setIconSize(QSize(19, 19))
        node.setToolTip(tip)
        node.setAccessibleName(tip)
        return node

    def build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(13)
        self.home = self.tool('back', 'Decks', self.refresh)
        star = label()
        star.setPixmap(self.windowIcon().pixmap(26, 26))
        self.account = label('', 'muted')
        self.account.setMinimumWidth(0)
        self.account.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.night = self.tool('moon', 'Night mode for cards', self.toggle_night)
        self.night.setCheckable(True)
        self.night.setChecked(not self.palette_colors['light'])
        self.night.setStyleSheet('QPushButton:checked{background:' + self.palette_colors['surface']
                                 + ';border-color:' + self.palette_colors['active'] + '}')
        self.reload = self.tool('refresh', 'Refresh decks', self.refresh)
        self.sync_button = button(' Sync', self.sync)
        self.sync_button.setIcon(icon('sync', self.palette_colors['fg']))
        header = row(self.home, star, label('ukiAnki', 'title'), self.account, self.night, self.reload, self.sync_button)
        header.setStretch(3, 1)
        root.addLayout(header)
        line = QFrame()
        line.setObjectName('line')
        line.setFixedHeight(1)
        root.addWidget(line)
        self.status = label('', 'muted')
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.status)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search cards')
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self.browse)
        self.search_button = button('Search', self.browse)
        self.deck_title = label('', 'muted')
        self.deck_title.setMinimumWidth(0)
        self.deck_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.position = label('', 'muted')
        subhead = row(self.deck_title, self.search, self.search_button, self.position)
        subhead.setStretch(0, 1)
        subhead.setStretch(1, 2)
        root.addLayout(subhead)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        overview = QWidget()
        center = QVBoxLayout(overview)
        box = QFrame()
        box.setObjectName('overview')
        box.setMaximumWidth(680)
        box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        content = QVBoxLayout(box)
        content.setContentsMargins(28, 26, 28, 28)
        content.setSpacing(16)
        self.heading = label('Decks', 'heading')
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText('Filter decks')
        self.filter.setMaximumWidth(240)
        content.addLayout(row(self.heading, None, self.filter))
        self.decks = DeckList()
        self.decks.setAccessibleName('Anki deck')
        self.decks.setIconSize(QSize(18, 18))
        self.decks.setUniformItemSizes(True)
        self.decks.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.decks.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.decks.currentRowChanged.connect(self.selection_changed)
        self.decks.itemActivated.connect(self.start_review)
        self.filter.textChanged.connect(self.decks.filter)
        content.addWidget(self.decks)
        self.counters = QWidget()
        counts = row()
        counts.setContentsMargins(0, 0, 0, 0)
        self.counts = []
        for title in ('New', 'Learning', 'Review'):
            column = QVBoxLayout()
            number = label('–', 'count')
            column.addWidget(number)
            column.addWidget(label(title, 'muted'))
            self.counts.append(number)
            counts.addLayout(column, 1)
        self.counters.setLayout(counts)
        content.addWidget(self.counters)
        self.study = button('Study now', self.start_review, 'primary')
        self.open_browser = button('Browse', self.open_browse)
        self.resume = button('Resume', self.resume_review)
        self.finish_sync = button('Sync now', self.sync, 'primary')
        content.addLayout(row(self.open_browser, self.resume, self.study, self.finish_sync))
        self.retry = button('Reconnect', self.refresh)
        content.addWidget(self.retry)
        center.addStretch()
        centered = row(None, box, None)
        centered.setStretch(1, 1)
        center.addLayout(centered)
        center.addStretch()
        self.pages.addWidget(overview)
        self.empty = label('No matching cards', 'heading')
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pages.addWidget(self.empty)

        self.previous = self.tool('back', 'Previous card', lambda: self.move(-1))
        self.next = self.tool('next', 'Next card', lambda: self.move(1))
        self.replay = self.tool('audio', 'Replay audio (R)', self.play)
        self.flip = button('Show answer', self.show_answer, 'primary')
        self.flip.setMinimumWidth(148)
        self.ratings = []
        for n in range(4):
            node = button('', lambda i=n: self.rate(i))
            node.setMinimumWidth(68)
            self.ratings.append(node)
        root.addLayout(row(None, self.previous, self.replay, self.flip, *self.ratings, self.next, None))
        self.shortcuts = []
        for key, fn in [('Space', self.show_answer), ('R', self.play), ('Left', lambda: self.move(-1)),
                        ('Right', lambda: self.move(1)), *[(str(i+1), lambda i=i: self.rate(i)) for i in range(4)]]:
            shortcut = QShortcut(key, self)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(fn)
            self.shortcuts.append(shortcut)
        self.set_mode('home')

    def shutdown(self):
        if self.reviewer.closed.is_set():
            return
        self.reviewer.closed.set()
        self.count_timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.view:
            self.view.shutdown()

    def show_status(self, message):
        self.status.setText(message)
        self.status.setVisible(bool(message))

    def run(self, work, callback, message=''):
        if self.busy or self.reviewer.closed.is_set():
            return
        self.busy = True
        self.set_controls()
        self.show_status(message)
        self.submit(work, lambda task: self.completed.emit((task, callback)))

    def submit(self, work, callback):
        def done(task):
            if not self.reviewer.closed.is_set():
                try:
                    callback(task)
                except RuntimeError:
                    pass  # Window destroyed while the worker was finishing.
        self.pool.submit(work).add_done_callback(done)

    def finish(self, result):
        self.busy = False
        task, callback = result
        if self.reviewer.closed.is_set():
            return
        try:
            value = task.result()
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'Unexpected response from AnkiConnect.'
            if message == 'AnkiConnect unavailable':
                message = 'Open Anki with AnkiConnect enabled, then reconnect.'
            self.set_mode('offline')
            self.show_status(message)
            return
        self.show_status('')
        callback(value)
        self.set_controls()

    def set_mode(self, mode):
        self.mode = mode
        home = mode in ('home', 'offline')
        if home or mode == 'empty':
            self.card = None
            self.card_ready = False
            self.pages.setCurrentIndex(0 if home else 1)
            if self.view:
                self.view.reset()
        else:
            if self.view is None:
                self.view = CardView(self.reviewer, self.pages)
                self.view.rendered.connect(self.card_rendered)
                self.pages.addWidget(self.view)
            self.pages.setCurrentWidget(self.view)
        self.home.setVisible(not home)
        self.reload.setVisible(home)
        self.night.setVisible(not home)
        self.retry.setVisible(mode == 'offline')
        self.finish_sync.hide()
        self.filter.setVisible(mode == 'home' and self.decks.count() > 5)
        for widget in (self.decks, self.counters, self.open_browser, self.study):
            widget.setVisible(mode == 'home')
        if mode == 'offline':
            self.heading.setText('AnkiConnect')
            self.resume.hide()
        for widget in (self.deck_title, self.position):
            widget.setVisible(not home)
        for widget in (self.search, self.search_button, self.previous, self.next):
            widget.setVisible(mode in ('browse', 'empty'))
        self.set_controls()

    def set_controls(self):
        for widget in (self.home, self.retry, self.reload, self.resume, self.decks,
                       self.search, self.search_button, self.replay, self.flip, self.night):
            widget.setEnabled(not self.busy)
        self.study.setEnabled(not self.busy and bool(self.decks.currentText()))
        self.open_browser.setEnabled(self.study.isEnabled())
        self.filter.setEnabled(not self.busy)
        self.sync_button.setEnabled(not self.busy and self.mode != 'offline')
        self.finish_sync.setEnabled(self.sync_button.isEnabled())
        self.sync_button.setToolTip('Sync with Anki' if not self.pending_sync else 'Sync your latest reviews')
        self.previous.setEnabled(not self.busy and self.index > 0)
        self.next.setEnabled(not self.busy and (self.index + 1 < self.total or self.more))
        for shortcut in self.shortcuts:
            shortcut.setEnabled(self.mode in ('browse', 'study') and self.card_ready and
                                (self.back or 'id="typeans"' not in self.card.front))
        self.flip.setEnabled(self.card_ready and not self.busy)
        self.flip.setVisible(self.mode == 'browse' or (self.mode == 'study' and not self.back))
        self.flip.setText('Show question' if self.mode == 'browse' and self.back else 'Show answer')
        self.replay.setVisible(self.mode == 'study')
        ratings = self.card.ratings if self.mode == 'study' and self.back and self.card else ()
        for i, node in enumerate(self.ratings):
            node.setVisible(i < len(ratings))
            node.setEnabled(self.card_ready and not self.busy)
            if i < len(ratings):
                name, interval = ratings[i]
                node.setText(name.title() + ('\n' + interval if interval else ''))
                node.setToolTip(f'{name.title()} ({i+1})')

    def refresh(self, message='', finished=False):
        if self.busy:
            return
        self.set_mode('home')
        self.resume.hide()
        self.heading.setText('Decks')
        self.count_timer.stop()
        preferred = self.decks.currentText() or self.preferred

        def load():
            default = preferred
            if self.directory:
                from word_audio import resolved_settings
                from yomitan_profile import overlay_profile, with_pending_import
                profile = with_pending_import(self.directory, overlay_profile())
                values, _, target = resolved_settings(self.directory, self.config, profile)
                if not (self.config['enabled'] and self.config['backend'] == 'connect'):
                    self.reviewer.config = target
                default = default or values.get('deck')
            names = self.reviewer.connect()
            deck = default if default in names else names[0]
            return names, deck, self.reviewer.counts(deck), self.reviewer.current(content=False)

        def loaded(result):
            names, deck, counts, active = result
            with QSignalBlocker(self.filter):
                self.filter.clear()
            self.filter.setVisible(len(names) > 5)
            self.decks.populate(names, deck, self.palette_colors)
            r = self.reviewer
            self.account.setText('  ·  '.join(x for x in (r.profile, r.scheduler.upper()) if x))
            self.resume.setVisible(bool(active))
            if active:
                self.resume.setToolTip('Continue in ' + active.deck)
            self.show_counts(counts)
            if finished:
                self.heading.setText('No cards due' if not counts or not sum(counts) else 'Session finished')
                if self.pending_sync:
                    self.study.hide()
                    self.finish_sync.show()
            self.show_status(message)

        self.run(load, loaded, 'Connecting to Anki…')

    def selection_changed(self):
        self.finish_sync.hide()
        self.study.show()
        self.show_counts(None)
        self.set_controls()
        self.heading.setText('Decks')
        self.count_timer.start(150)

    def load_counts(self):
        deck = self.decks.currentText()
        if deck and self.mode == 'home' and not self.busy:
            self.submit(lambda: self.reviewer.counts(deck), lambda task: self.counts_ready.emit(deck, task))

    def update_counts(self, deck, task):
        if self.mode == 'home' and not self.busy and deck == self.decks.currentText():
            self.show_counts(None if task.exception() else task.result())

    def show_counts(self, counts):
        for node, value in zip(self.counts, counts or ('–',) * 3):
            node.setText(str(value))

    def start_review(self):
        deck = self.decks.currentText()
        self.run(lambda: self.reviewer.start(deck), self.study_card, 'Opening deck…')

    def resume_review(self):
        self.run(self.reviewer.resume, self.study_card)

    def study_card(self, card):
        if not card:
            count = self.reviewer.reviewed
            notice = f'{count} reviewed' if count else ''
            if self.pending_sync:
                notice = (notice + '  ·  ' if notice else '') + 'Sync to update your other devices.'
            self.refresh(notice, finished=True)
            return
        self.position.setText(f'{self.reviewer.reviewed} reviewed')
        self.show_card(card, 'study', card.revealed)

    def show_card(self, card, mode, back=False):
        self.card, self.back = card, back
        self.deck_title.setText(card.deck)
        self.deck_title.setToolTip(card.deck)
        self.set_mode(mode)
        self.render()

    def render(self):
        if self.card and self.view:
            self.card_ready = False
            self.set_controls()
            self.view.show_card(self.card, self.back, self.night.isChecked())

    def card_rendered(self, success):
        if self.card:
            self.card_ready = success
            if not success:
                self.show_status('Unable to display this card. Reopen the deck to continue.')
            self.set_controls()

    def toggle_night(self):
        self.render()

    def show_answer(self):
        if self.busy or self.search.hasFocus() or not self.card or not self.card_ready:
            return
        if self.mode == 'browse':
            self.back = not self.back
            self.render()
            self.set_controls()
        elif self.mode == 'study' and not self.back:
            self.run(self.reviewer.reveal, self.study_card)

    def rate(self, index):
        if (self.busy or not self.card_ready or self.mode != 'study' or not self.back or not self.card
                or index >= len(self.card.ratings)):
            return
        rating = self.card.ratings[index][0]

        def answered(card):
            self.pending_sync = True
            self.study_card(card)

        self.run(lambda: self.reviewer.rate(rating), answered)

    def play(self):
        if self.mode == 'study' and not self.busy:
            self.run(self.reviewer.replay, lambda _: None)

    def sync(self):
        def synced(message):
            self.pending_sync = False
            self.refresh(message)
        self.run(self.reviewer.sync, synced, 'Syncing…')

    def open_browse(self):
        self.search.clear()
        self.browse()

    def browse(self):
        if self.busy:
            return
        deck, query = self.decks.currentText(), self.search.text()

        def find():
            total = self.reviewer.search(deck, query)
            return total, self.reviewer.browse(0) if total else None

        def found(result):
            self.total, card = result
            self.more = bool(self.reviewer.cursor)
            self.index = 0
            self.search.clearFocus()
            if not card:
                self.deck_title.setText(deck)
                self.position.setText('0 cards')
                self.set_mode('empty')
            else:
                self.browse_card(card)
        self.run(find, found, 'Searching…')

    def move(self, offset):
        if self.busy or self.mode != 'browse' or self.search.hasFocus():
            return
        index = self.index + offset
        if 0 <= index < self.total or (index == self.total and self.more):
            self.index = index
            self.run(lambda: self.reviewer.browse(index), self.browse_card)

    def browse_card(self, card):
        self.total = len(self.reviewer.browse_ids)
        self.more = bool(self.reviewer.cursor)
        self.position.setText(f'{self.index + 1} / {self.total}' + ('+' if self.more else ''))
        self.show_card(card, 'browse')
