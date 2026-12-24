"""One Anki session shared between the full page and its split-pane view."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json

from PySide6.QtCore import QObject, QEvent, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QRegion

from anki_card_view import CardView
from anki_review import Reviewer
from anki_surface import ANKIWEB_URL, AnkiWebProfile, AnkiWebView


class AnkiPane(QObject):
    completed = Signal(object)
    counts_ready = Signal(int, str, object)
    message = Signal(str)

    def __init__(self, window, directory, config):
        super().__init__(window)
        self.window = window
        self.directory = directory
        self.config = config
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anki-review')
        self.reviewer = Reviewer(config, self.message.emit)
        self.completed.connect(self.finish)
        self.counts_ready.connect(self.update_counts)
        self.message.connect(self.show_status)
        self.idle = QTimer(self, singleShot=True, interval=60000)
        self.idle.timeout.connect(self.release_hidden)
        self.token = ''
        self.revision = 0
        self.mode = 'home'
        self.busy = False
        self.connecting = False
        self.web_profile = None
        self.status = ''
        self.deck = next(iter(config.get('decks', [])), '')
        self.decks = []
        self.counts = {}
        self.count_queue = deque()
        self.resume_deck = ''
        self.finished = False
        self.pending_sync = False
        self.appearance = {}
        self.query = ''
        self.index = self.total = 0
        self.more = self.back = self.card_ready = self.composing = False
        self.card = self.view = None
        self.positioned = self.on_page = self.active = self.want_focus = False
        self.deck_version = 0

    @property
    def website(self):
        return isinstance(self.view, AnkiWebView)

    def emit_state(self):
        if not self.token or self.reviewer.closed.is_set():
            return
        self.revision += 1
        state = dict(
            token=self.token, revision=self.revision, mode=self.mode, busy=self.busy,
            status=self.status, connecting=self.connecting,
            deck=self.deck, resume=self.resume_deck,
            finished=self.finished, pendingSync=self.pending_sync,
            query=self.query, index=self.index, total=self.total, more=self.more,
            back=self.back, reviewed=self.reviewer.reviewed, ready=self.card_ready,
            cardDeck=self.card.deck if self.card else '', typing=self.typing_answer(),
            ratings=self.card.ratings if self.card and self.back and self.mode == 'study' else [],
        )
        if self.website:
            # Only the browser's current host belongs in the header. Keep the
            # full URL, including login redirects, inside the browser.
            state.update(mode='web', busy=False, status='', webHost=self.view.url().host())
        elif self.mode == 'home':
            state.update(decks=self.decks, deckCounts=self.counts, deckVersion=self.deck_version)
        self.window.bridge.anki_state.emit(json.dumps(state, ensure_ascii=False))

    def show_status(self, message):
        self.status = message
        self.emit_state()

    def attach(self, token):
        if self.token and self.token != token:
            self.detach()
        self.idle.stop()
        self.token = token
        self.want_focus = self.typing_answer()
        if self.website:
            self.emit_state()
        elif self.mode in ('home', 'offline') and not self.busy:
            self.refresh(self.status if self.finished else '', finished=self.finished)
        elif self.card and self.view is None:
            self.render()
        else:
            self.emit_state()

    def detach(self):
        self.token = ''
        self.positioned = self.on_page = self.active = False
        self.count_queue.clear()
        if self.view:
            self.view.set_present(False)
        self.idle.start()

    def release_hidden(self):
        # Keep browser sessions and typed responses intact when switching pages.
        if self.website or (self.card and 'id="typeans"' in self.card.front):
            return
        if not self.token or not self.card:
            self.release_view()

    def release_view(self):
        self.card_ready = self.positioned = self.on_page = self.want_focus = False
        if self.view:
            self.view.hide()
            self.view.shutdown()
            self.view.deleteLater()
            self.view = None

    def shutdown(self):
        if self.reviewer.closed.is_set():
            return
        self.reviewer.closed.set()
        self.token = ''
        self.count_queue.clear()
        self.idle.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.release_view()
        if self.web_profile:
            self.web_profile.deleteLater()
            self.web_profile = None

    def open_website(self):
        self.idle.stop()
        self.count_queue.clear()
        self.release_view()
        if self.web_profile is None:
            self.web_profile = AnkiWebProfile(self.window)
        self.view = AnkiWebView(self.web_profile, self.window.web)
        self.view.hide()
        self.view.installEventFilter(self)
        self.view.urlChanged.connect(self.emit_state)
        self.view.loadFinished.connect(self.website_loaded)
        self.emit_state()
        self.view.open_decks()

    def website_loaded(self, _success):
        if self.sender() is self.view and self.website and self.view.focusProxy():
            self.view.focusProxy().installEventFilter(self)

    def set_appearance(self, data):
        if not isinstance(data, dict) or data == self.appearance:
            return
        self.appearance = data
        if self.card and isinstance(self.view, CardView):
            self.view.set_appearance(data)

    def action(self, token, action, data):
        if self.reviewer.closed.is_set():
            return
        if action == 'attach':
            self.set_appearance(data.get('appearance'))
            self.attach(token)
            return
        if not self.token or token != self.token:
            return
        if action == 'detach':
            self.detach()
            return
        if action == 'layout':
            self.place(data)
            return
        if action == 'appearance':
            self.set_appearance(data)
            return
        if self.website:
            if action == 'desktop':
                self.release_view()
                if self.busy:
                    self.emit_state()
                else:
                    self.refresh()
            elif action == 'reload':
                self.view.open_decks()
            elif action == 'external':
                QDesktopServices.openUrl(QUrl(ANKIWEB_URL))
            return
        if action == 'web' and self.mode in ('home', 'offline') and (not self.busy or self.connecting):
            self.open_website()
            return
        if self.busy:
            return
        if action == 'select' and self.mode == 'home':
            self.select(data.get('deck'))
        elif action in ('study', 'browse') and self.mode == 'home':
            self.select(data.get('deck'))
            if self.deck and self.deck in self.decks:
                if action == 'study':
                    self.start_review()
                else:
                    self.browse('')
        elif action == 'resume' and self.mode == 'home' and self.resume_deck:
            self.run(self.reviewer.resume, self.study_card)
        elif action == 'search' and self.mode in ('browse', 'empty'):
            query = data.get('query')
            if isinstance(query, str):
                self.browse(query)
        elif action == 'home':
            self.refresh()
        elif action == 'sync' and self.mode != 'offline':
            self.sync()
        elif (data.get('revision') == self.revision and self.on_page and
              self.window.panel_visible and self.card_ready):
            if action == 'rate':
                self.rate(data.get('index'))
            elif action == 'flip':
                self.show_answer()
            elif action == 'play':
                self.play()
            elif action in ('previous', 'next'):
                self.move(-1 if action == 'previous' else 1)

    def place(self, data):
        """Fit the native browser to the visible pane without covering menus."""
        if not self.view or not (self.card or self.website):
            return
        area = data.get('rect')
        self.on_page = bool(area)
        self.active = bool(data.get('active'))
        self.positioned = False
        if area:
            scale = self.window.web.zoomFactor()

            def bounds(coords):
                left, top, right, bottom = (round(c * scale) for c in coords)
                return QRect(left, top, right - left, bottom - top)

            rect = bounds(area)
            visible = bounds(data['clip']).intersected(self.window.web.rect()).intersected(rect)
            mask = QRegion(visible)
            for hole in data.get('holes', ()):
                mask -= QRegion(bounds(hole))
            if not mask.isEmpty():
                self.view.setGeometry(rect)
                if mask == QRegion(rect):
                    self.view.clearMask()
                else:
                    self.view.setMask(mask.translated(-rect.topLeft()))
                self.positioned = True
        self.update_visibility()

    def update_visibility(self, *, animate=False):
        if not self.view:
            return
        visible = bool(self.positioned and self.token and (self.card or self.website) and self.window.panel_visible)
        duration = self.window.settings['fade_in_ms' if visible else 'fade_out_ms'] if animate else 0
        self.view.set_present(visible, duration)
        if visible:
            self.view.raise_()
            self.focus_field()

    def submit(self, work, callback):
        def done(task):
            if not self.reviewer.closed.is_set():
                try:
                    callback(task)
                except RuntimeError:
                    pass  # The owning page closed while a request was finishing.
        self.pool.submit(work).add_done_callback(done)

    def run(self, work, callback, message=''):
        if self.busy or self.reviewer.closed.is_set():
            return
        self.busy = True
        self.show_status(message)
        self.submit(work, lambda task: self.completed.emit((task, callback)))

    def finish(self, result):
        self.busy = False
        self.connecting = False
        task, callback = result
        if self.reviewer.closed.is_set():
            return
        self.status = ''
        try:
            value = task.result()
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'Unexpected response from AnkiConnect.'
            if message == 'AnkiConnect unavailable':
                message = 'Open Anki Desktop with AnkiConnect for local decks, or review online.'
            self.mode = 'offline'
            self.clear_card()
            self.show_status(message)
            return
        callback(value)

    def clear_card(self):
        self.card = None
        if self.website:
            return  # A pending desktop connection can finish after opening AnkiWeb.
        self.card_ready = self.back = self.positioned = self.on_page = self.want_focus = False
        if self.view:
            self.view.set_present(False)
            self.view.reset()
            self.idle.start()

    def refresh(self, message='', finished=False):
        self.mode = 'home'
        self.clear_card()
        self.finished = finished
        self.resume_deck = ''
        self.count_queue.clear()
        self.connecting = True
        preferred = self.deck

        def load():
            from word_audio import resolved_settings
            from yomitan_profile import overlay_profile, with_pending_import
            profile = with_pending_import(self.directory, overlay_profile())
            values, _, target = resolved_settings(self.directory, self.config, profile)
            if not (self.config['enabled'] and self.config['backend'] == 'connect'):
                self.reviewer.config = target
            names = self.reviewer.connect()
            default = preferred or values.get('deck')
            deck = default if default in names else names[0]
            return names, deck, self.reviewer.current(content=False)

        def loaded(result):
            self.decks, self.deck, active = result
            self.counts = {}
            self.deck_version += 1
            self.resume_deck = active.deck if active else ''
            self.show_status(message)
            if self.token and not self.website:
                self.count_queue.extend([self.deck, *(d for d in self.decks if d != self.deck)])
                self.load_counts()

        self.run(load, loaded, 'Connecting to Anki…')

    def select(self, name):
        if name == self.deck or name not in self.decks:
            return
        self.deck = name
        self.finished = False
        self.status = ''
        if name in self.count_queue:
            self.count_queue.remove(name)
            self.count_queue.appendleft(name)
        self.emit_state()

    def load_counts(self):
        # Only queue one read at a time. Opening a deck never waits for the
        # rest of a large collection and no work is queued on hidden pages.
        if self.count_queue and self.token and not self.busy and not self.website and self.mode == 'home':
            deck = self.count_queue.popleft()
            version = self.deck_version
            self.submit(lambda: self.reviewer.counts(deck),
                        lambda task: self.counts_ready.emit(version, deck, task))

    def update_counts(self, version, deck, task):
        if (self.busy or not self.token or self.mode != 'home' or self.website or
                self.reviewer.closed.is_set() or version != self.deck_version):
            return
        error = task.exception()
        self.counts[deck] = None if error else task.result()
        # Send just this row, without replacing the list or moving focus.
        change = dict(token=self.token, deckVersion=version, row=deck, counts=self.counts[deck])
        self.window.bridge.anki_state.emit(json.dumps(change, ensure_ascii=False))
        if error and str(error) == 'AnkiConnect unavailable':
            self.count_queue.clear()
            self.show_status('Connection lost. Refresh to reconnect.')
        self.load_counts()

    def start_review(self):
        deck = self.deck
        self.run(lambda: self.reviewer.start(deck), self.study_card, 'Opening deck…')

    def study_card(self, card):
        if not card:
            count = self.reviewer.reviewed
            notice = f'{count} reviewed' if count else ''
            if self.pending_sync:
                notice = (notice + '  ·  ' if notice else '') + 'Sync to update your other devices.'
            self.refresh(notice, finished=True)
            return
        self.show_card(card, 'study', card.revealed)

    def show_card(self, card, mode, back=False):
        self.mode = mode
        self.card, self.back = card, back
        self.render()

    def render(self):
        self.card_ready = False
        self.want_focus = self.typing_answer()
        # A request can finish after navigation. Keep a retained view current
        # even while it is hidden, or rebuild it when the page is reopened.
        if not self.token and self.view is None:
            return
        if self.view is None:
            self.view = CardView(self.reviewer, self.window.web)
            self.view.hide()
            self.view.installEventFilter(self)
            self.view.rendered.connect(self.card_rendered)
        self.emit_state()
        self.view.show_card(self.card, self.back, self.appearance)

    def typing_answer(self):
        return self.card is not None and not self.back and 'id="typeans"' in self.card.front

    def focus_field(self):
        if not self.want_focus or not self.card_ready or not self.view.isVisible():
            return
        self.want_focus = False
        if not self.active:
            return
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        self.view.page().runJavaScript("document.querySelector('input#typeans')?.focus()")

    def card_rendered(self, success):
        if not self.card or self.sender() is not self.view:
            return
        self.card_ready = success
        if not success:
            self.status = 'Unable to display this card. Reopen the deck to continue.'
        else:
            self.composing = False
            (self.view.focusProxy() or self.view).installEventFilter(self)
            self.focus_field()
        self.emit_state()

    def eventFilter(self, target, event):
        if target is self.view:
            if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.Hide):
                inside = 'true' if event.type() == QEvent.Type.Enter else 'false'
                self.window.web.page().runJavaScript('dictionaryHover(' + inside + ')')
        if (not self.token or not self.view or not self.view.isVisible()
                or not self.window.panel_visible):
            return False
        if not self.active and event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn):
            self.window.web.page().runJavaScript('activateAnkiPane()')
        if self.website or not self.card_ready:
            return False  # The browser handles all input on the official site.
        if event.type() == QEvent.Type.InputMethod:
            self.composing = bool(event.preeditString())
        if (event.type() != QEvent.Type.KeyPress or self.busy or self.composing or
                event.modifiers() not in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)):
            return False
        key = event.key()
        if self.typing_answer():
            if key not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return False
            action = self.show_answer
        elif self.mode == 'study' and self.back and Qt.Key.Key_1 <= key <= Qt.Key.Key_4:
            action = lambda: self.rate(key - Qt.Key.Key_1)
        elif self.mode == 'browse' and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            action = lambda: self.move(-1 if key == Qt.Key.Key_Left else 1)
        elif key == Qt.Key.Key_Space:
            action = self.show_answer
        elif key == Qt.Key.Key_R and self.mode == 'study':
            action = self.play
        else:
            return False
        if not event.isAutoRepeat():
            action()
        return True

    def show_answer(self):
        if self.mode == 'browse':
            self.back = not self.back
            self.render()
        elif self.mode == 'study' and not self.back:
            self.run(self.reviewer.reveal, self.study_card)

    def rate(self, index):
        if (self.mode != 'study' or not self.back or type(index) is not int or
                not 0 <= index < len(self.card.ratings)):
            return
        rating = self.card.ratings[index][0]

        def answered(card):
            self.pending_sync = True
            self.study_card(card)
            if card is None:
                self.window.anki_stats_feed.update()

        self.run(lambda: self.reviewer.rate(rating), answered)

    def play(self):
        if self.mode == 'study':
            self.run(self.reviewer.replay, lambda _: self.emit_state())

    def sync(self):
        def synced(message):
            self.pending_sync = False
            self.window.anki_stats_feed.update()
            self.refresh(message)
        self.run(self.reviewer.sync, synced, 'Syncing…')

    def browse(self, query):
        deck = self.deck
        self.query = query

        def find():
            total = self.reviewer.search(deck, query)
            return self.reviewer.browse(0) if total else None

        def found(card):
            self.index = 0
            if not card:
                self.mode = 'empty'
                self.clear_card()
                self.emit_state()
            else:
                self.browse_card(card)
        self.run(find, found, 'Searching…')

    def move(self, offset):
        if self.mode != 'browse':
            return
        index = self.index + offset
        if 0 <= index < self.total or (index == self.total and self.more):
            self.index = index
            self.run(lambda: self.reviewer.browse(index), self.browse_card)

    def browse_card(self, card):
        self.total = len(self.reviewer.browse_ids)
        self.more = bool(self.reviewer.cursor)
        self.show_card(card, 'browse')
