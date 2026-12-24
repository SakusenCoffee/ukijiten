"""One Anki session shared between the full page and its split-pane view."""
from concurrent.futures import ThreadPoolExecutor
import json

from PySide6.QtCore import QObject, QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import QFileDialog

from anki_card_view import CardView
from anki_review import Card, Reviewer


class AnkiPane(QObject):
    completed = Signal(object)
    message = Signal(str)
    media_changed = Signal(dict)

    def __init__(self, window, directory):
        super().__init__(window)
        self.window = window
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anki-review')
        self.reviewer = Reviewer(directory, self.message.emit, self.media_changed.emit)
        self.completed.connect(self.finish)
        self.message.connect(self.show_status)
        self.media_changed.connect(self.media_progress)
        self.idle = QTimer(self, singleShot=True, interval=60000)
        self.idle.timeout.connect(self.release_hidden)
        self.token = ''
        self.revision = self.deck_version = 0
        self.mode = 'home'
        self.busy = self.syncing = self.finished = self.pending_sync = False
        self.status = self.media = self.deck = self.query = ''
        self.decks = []
        self.counts = {}
        self.pending_note = None
        self.appearance = {}
        self.index = self.total = 0
        self.back = self.card_ready = self.composing = False
        self.card = self.view = None
        self.positioned = self.on_page = self.active = self.want_focus = False

    def emit_state(self):
        if not self.token or self.reviewer.closed.is_set():
            return
        self.revision += 1
        state = dict(
            token=self.token, revision=self.revision, mode=self.mode, busy=self.busy,
            status=self.status, media=self.media, connected=self.reviewer.connected,
            deck=self.deck, finished=self.finished, pendingSync=self.pending_sync,
            query=self.query, index=self.index, total=self.total, audio=bool(self.audio_files()),
            back=self.back, reviewed=self.reviewer.reviewed, ready=self.card_ready,
            cardDeck=self.card.deck if self.card else '', typing=self.typing_answer(),
            ratings=self.card.ratings if self.card and self.back and self.mode == 'study' else [],
        )
        if self.mode == 'home':
            state.update(decks=self.decks, deckCounts=self.counts, deckVersion=self.deck_version)
        self.window.bridge.anki_state.emit(json.dumps(state, ensure_ascii=False))

    def show_status(self, message):
        self.status = message
        self.emit_state()

    def media_progress(self, event):
        # Large collections can continue transferring media during study.
        # A progress update must never invalidate an in-flight rating.
        self.media = event['media']
        if 'notice' in event:
            self.status = event['notice']
        if self.token:
            self.window.bridge.anki_state.emit(json.dumps(dict(
                token=self.token, mediaUpdate=self.media, notice=event.get('notice'))))

    def attach(self, token):
        if self.token and self.token != token:
            self.detach()
        self.idle.stop()
        self.token = token
        self.want_focus = self.typing_answer()
        if self.syncing:
            self.window.sync_focus()
        if (self.pending_note or self.mode in ('home', 'offline')) and not self.busy:
            self.refresh(self.status, finished=self.finished)
        elif self.card and self.view is None:
            self.render()
        else:
            self.emit_state()

    def detach(self):
        self.token = ''
        if self.syncing:
            self.window.sync_focus()
        self.positioned = self.on_page = self.active = False
        if self.view:
            self.view.set_present(False)
        self.idle.start()

    def release_hidden(self):
        if self.busy or self.media:
            self.idle.start()
            return
        if not self.token and not self.card and not self.reviewer.stop_if_idle():
            self.idle.start()
        if not self.card or (not self.token and not self.typing_answer()):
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
        self.reviewer.close()
        self.token = ''
        if self.syncing:
            self.syncing = False
            self.window.sync_focus()
        self.idle.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.release_view()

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
        if self.busy:
            return
        if action == 'home':
            self.refresh()
        elif action == 'sync' and not self.media and self.mode != 'offline':
            self.sync()
        elif action == 'logout' and self.mode == 'home' and not self.media and self.reviewer.connected:
            self.run(lambda: self.reviewer.request('logout'),
                     lambda _: self.refresh('Signed out. Your decks are still on this device.'))
        elif action == 'import' and self.mode == 'home' and not self.media:
            path, _ = QFileDialog.getOpenFileName(self.window, 'Import deck', '', 'Anki decks (*.apkg)')
            if path:
                self.finished = False
                self.run(lambda: self.reviewer.request('import', path),
                         lambda result: self.loaded(result, 'Deck imported.'), 'Importing…')
        elif action in ('select', 'study', 'browse') and self.mode == 'home':
            deck = data.get('deck')
            if deck not in self.decks:
                return
            self.deck = deck
            self.finished = False
            if action == 'study':
                self.run(lambda: self.reviewer.start(deck), self.study_card, 'Opening deck…')
            elif action == 'browse':
                self.browse('')
            else:
                self.show_status('')
        elif action == 'search' and self.mode in ('browse', 'empty'):
            query = data.get('query')
            if isinstance(query, str):
                self.browse(query)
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
        """Fit the card surface to the visible pane without covering menus."""
        if not self.view or not self.card:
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
        visible = bool(self.positioned and self.token and self.card and self.window.panel_visible)
        duration = self.window.settings['fade_in_ms' if visible else 'fade_out_ms'] if animate else 0
        self.view.set_present(visible, duration)
        if visible:
            self.view.raise_()
            self.focus_field()

    def run(self, work, callback, message=''):
        if self.busy or self.reviewer.closed.is_set():
            return
        self.busy = True
        self.show_status(message)

        def done(task):
            if not self.reviewer.closed.is_set():
                try:
                    self.completed.emit((task, callback))
                except RuntimeError:
                    pass  # The owning page closed while a request was finishing.

        self.pool.submit(work).add_done_callback(done)

    def finish(self, result):
        if self.reviewer.closed.is_set():
            return
        self.busy = False
        if self.syncing:
            self.syncing = False
            self.window.sync_focus()
        task, callback = result
        self.status = ''
        try:
            value = task.result()
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'Unable to open this Anki collection.'
            if callback == self.loaded or not self.reviewer.process:
                self.mode = 'offline'
                self.media = ''
                self.clear_card()
                self.show_status(message)
            else:
                # The collection may have changed even if a reply was lost.
                # Read it back. In particular, never retry a rating here.
                self.refresh(message)
            return
        # A note link may arrive via the OCR feed while a request is still
        # finishing. Let that operation commit before navigating to the note.
        if self.pending_note and callback != self.loaded:
            self.refresh()
        else:
            callback(value)

    def clear_card(self):
        self.card = None
        self.card_ready = self.back = self.positioned = self.on_page = self.want_focus = False
        if self.view:
            self.view.set_present(False)
            self.view.reset()
            self.idle.start()

    def refresh(self, message='', finished=False):
        self.mode = 'home'
        self.clear_card()
        self.finished = finished
        self.home_notice = message
        self.run(lambda: self.reviewer.request('home'), self.loaded,
                 '' if self.decks else 'Opening decks…')

    def note_added(self):
        self.pending_sync = True
        if self.token and self.mode == 'home' and not self.busy:
            self.refresh()

    def loaded(self, result, message=None):
        self.counts = result['decks']
        self.decks = list(self.counts)
        if self.deck not in self.decks:
            self.deck = result['selected'] if result['selected'] in self.decks else next(iter(self.decks), '')
        self.pending_sync = result['pending']
        self.deck_version += 1
        if self.pending_note:
            note, self.pending_note = self.pending_note, None
            self.browse(f'nid:{note}', across_decks=True)
            return
        self.show_status(self.home_notice if message is None else message)

    def sync(self):
        self.syncing = True
        self.window.sync_focus()
        self.mode = 'home'
        self.finished = False
        self.clear_card()
        message = 'Syncing…' if self.reviewer.connected else 'Sign in to AnkiWeb in the Anki dialog.'
        pinned = self.window.keep_above_enabled
        self.run(lambda: self.reviewer.request('sync', pinned), self.refresh, message)

    def study_card(self, card):
        if not card:
            count = self.reviewer.reviewed
            self.refresh(f'{count} reviewed' if count else '', finished=True)
            return
        self.show_card(card, 'study')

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
            if self.mode == 'study' and self.card.autoplay and self.view.present:
                self.play(automatic=True)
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
        if not self.card_ready:
            return False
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
            card = self.card
            self.run(lambda: self.reviewer.request('reveal', card.serial),
                     lambda _: self.show_card(card, 'study', True))

    def rate(self, index):
        if (self.mode != 'study' or not self.back or type(index) is not int or
                not 0 <= index < len(self.card.ratings)):
            return
        serial = self.card.serial

        def answered(card):
            self.pending_sync = True
            self.study_card(card)

        self.run(lambda: self.reviewer.rate(serial, index), answered)

    def audio_files(self, automatic=False):
        if not self.card:
            return ()
        if not self.back:
            return self.card.front_audio
        if not automatic and self.card.replay_question:
            return self.card.front_audio + self.card.back_audio
        return self.card.back_audio

    def play(self, automatic=False):
        files = self.audio_files(automatic)
        if self.view and files:
            self.view.play_audio(files)

    def browse(self, query, across_decks=False):
        deck = '' if across_decks else self.deck
        self.query = query
        self.run(lambda: self.reviewer.request('search', deck, query), self.browse_card, 'Searching…')

    def move(self, offset):
        index = self.index + offset
        if self.mode == 'browse' and 0 <= index < self.total:
            self.run(lambda: self.reviewer.request('browse', index), self.browse_card)

    def browse_card(self, result):
        if result:
            self.index, self.total = result['index'], result['total']
            if self.query.startswith('nid:'):
                self.deck = result['card']['deck']
            self.show_card(Card.from_anki(result['card']), 'browse')
        else:
            self.index = self.total = 0
            self.mode = 'empty'
            self.clear_card()
            self.emit_state()
