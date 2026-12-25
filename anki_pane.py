"""One Anki session shared between the full page and its split-pane view."""
from concurrent.futures import ThreadPoolExecutor
import json

from PySide6.QtCore import QObject, QEvent, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QRegion
from anki_card_view import CardView
from anki_inline import InlinePrompt, PackagePicker
from anki_options_view import DeckOptionsView
from anki_review import Card, Reviewer, Timebox


class AnkiPane(QObject):
    completed = Signal(object)
    message = Signal(str)
    media_changed = Signal(dict)
    question = Signal(object)

    def __init__(self, window, directory):
        super().__init__(window)
        self.window = window
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anki-review')
        self.reviewer = Reviewer(directory, self.message.emit, self.media_changed.emit, self.question.emit)
        self.question.connect(self.show_prompt)
        self.completed.connect(self.finish)
        self.message.connect(self.show_status)
        self.media_changed.connect(self.media_progress)
        self.idle = QTimer(self, singleShot=True, interval=8000)
        self.idle.timeout.connect(self.release_hidden)
        self.auto_advance = False
        self.advance_timer = QTimer(self, singleShot=True)
        self.advance_timer.timeout.connect(self.advance)
        self.token = ''
        self.revision = self.deck_version = self.surface_version = 0
        self.mode = 'home'
        self.busy = self.syncing = self.finished = self.pending_sync = False
        self.status = self.media = self.deck = self.query = ''
        self.decks = []
        self.counts = {}
        self.preferences = {}
        self.settings_page = None
        self.preference_queue = {}
        self.preference_write = None
        self.after_preferences = None
        self.sync_service = ''
        self.overview = self.options = None
        self.timebox = None
        self.after_options = None
        self.discard_prompt = ''
        self.return_to = 'home'
        self.suspended = self.obscured = self.saving_input = False
        self.typed_answer = ''
        self.pending_note = None
        self.appearance = {}
        self.index = self.total = 0
        self.back = self.card_ready = self.composing = False
        self.card = self.view = None
        self.positioned = self.on_page = self.active = self.want_focus = False
        window.installEventFilter(self)

    def emit_state(self):
        if not self.token or self.reviewer.closed.is_set():
            return
        self.revision += 1
        state = dict(
            token=self.token, revision=self.revision, mode=self.mode, busy=self.busy,
            fullscreen=self.window.isFullScreen(),
            status=self.status, media=self.media, connected=self.reviewer.connected,
            deck=self.deck, finished=self.finished, pendingSync=self.pending_sync,
            query=self.query, index=self.index, total=self.total, audio=bool(self.audio_files()),
            back=self.back, reviewed=self.reviewer.reviewed, ready=self.card_ready,
            history=self.review_history(),
            cardDeck=self.card.deck if self.card else '', typing=self.typing_answer(),
            preferences=self.preferences, overview=self.overview, options=self.options,
            discardPrompt=self.discard_prompt,
            timebox=self.timebox,
            prompt=isinstance(self.view, (InlinePrompt, PackagePicker)),
            # Resume sends progress before the replacement view exists. Its
            # first real frame needs a fresh layout even at identical bounds.
            surfaceVersion=self.surface_version if self.view is not None else None,
            remaining=self.card.remaining if self.card and self.mode == 'study' else [],
            timing=self.card.timing if self.card and self.mode == 'study' else {},
            serial=self.card.serial if self.card else 0, autoAdvance=self.auto_advance,
            ratings=self.card.ratings if self.card and self.back and self.mode == 'study' else [],
        )
        if self.mode in ('home', 'options', 'overview'):
            state.update(decks=self.decks, deckCounts=self.counts, deckVersion=self.deck_version)
        elif self.mode == 'settings' and self.settings_page:
            # Keep rapid edits visible until their own write is acknowledged.
            values = dict(self.settings_page['values'])
            if isinstance(self.preference_write, dict):
                values.update(self.preference_write)
            values.update(self.preference_queue)
            state.update(settingsPage={**self.settings_page, 'values': values},
                         saving=self.preference_write is not None)
        self.window.bridge.anki_state.emit(json.dumps(state, ensure_ascii=False))

    def show_status(self, message):
        self.status = message
        self.emit_state()

    def show_prompt(self, spec):
        if not self.syncing or self.reviewer.closed.is_set():
            return
        self.release_view()
        if spec:
            self.view = InlinePrompt(self.window.web, spec, self.appearance)
            self.view.answered.connect(self.answer_prompt)
            self.view.installEventFilter(self)
        self.show_status('' if spec else 'Connecting to AnkiHub…' if self.sync_service == 'hub' else 'Syncing…')

    def answer_prompt(self, answer):
        if self.syncing:
            try:
                self.reviewer.respond(answer)
            except ValueError as error:
                self.show_status(str(error))

    def choose_package(self):
        self.release_view()
        self.view = PackagePicker(self.window.web, self.appearance)
        self.view.chosen.connect(self.import_package)
        self.view.installEventFilter(self)
        self.emit_state()

    def import_package(self, path):
        self.release_view()
        if not path:
            self.emit_state()
            return
        self.finished = False
        self.run(lambda: self.reviewer.request('import', path),
                 lambda result: self.loaded(result, 'Deck imported.'), 'Importing…')

    def media_progress(self, event):
        # Large collections can continue transferring media during study.
        # A progress update must never invalidate an in-flight rating.
        self.media = event['media']
        log = event.get('mediaLog') or self.media
        if self.settings_page and log:
            self.settings_page['mediaLog'] = log
        if 'notice' in event:
            self.status = event['notice']
        if not self.media and self.away():
            self.idle.start()
        if self.token:
            self.window.bridge.anki_state.emit(json.dumps(dict(
                token=self.token, mediaUpdate=self.media, mediaLog=log, notice=event.get('notice'))))

    def attach(self, token):
        if self.token and self.token != token:
            self.detach()
        self.idle.stop()
        self.token = token
        self.obscured = False
        self.want_focus = self.typing_answer()
        if self.syncing:
            self.window.sync_focus()
        if self.suspended and not self.busy:
            self.resume()
        elif isinstance(self.view, PackagePicker):
            self.emit_state()
        elif (self.pending_note or self.mode in ('home', 'offline')) and not self.busy:
            self.refresh(self.status, finished=self.finished)
        elif self.card and self.view is None:
            self.render()
        else:
            self.emit_state()

    def detach(self):
        self.token = ''
        self.after_options = None
        self.discard_prompt = ''
        self.stop_advancing()
        if self.syncing:
            self.window.sync_focus()
        self.positioned = self.on_page = self.active = False
        if self.view:
            self.view.set_present(False)
        self.idle.start()

    def release_hidden(self):
        if not self.away():
            if isinstance(self.view, CardView) and not self.card:
                self.release_view()
            return
        # A transparent dictionary still has an open review. Reopening the
        # collection here would lose Anki's undo log, reshuffle some queues
        # and reset interactive templates. Leaving the pane still unloads it.
        if (self.token and not self.obscured and not self.window.panel_visible
                and self.window.isVisible() and not self.window.isMinimized()
                and (self.mode == 'study' or self.review_history())):
            return
        if self.syncing and isinstance(self.view, InlinePrompt) and not self.token:
            self.view.answer(self.view.spec['cancel'])
        if self.busy or self.media or (isinstance(self.view, DeckOptionsView)
                                       and (self.view.saving or self.view.handler.pending)):
            self.idle.start()
            return
        if self.saving_input:
            return
        if self.card and 'id="typeans"' in self.card.front and self.view and self.card_ready:
            # Keep only the typed text while the learner is away. Restore it
            # after the scheduler has checked the question is still current.
            self.saving_input = True
            view = self.view

            def saved(value):
                self.saving_input = False
                if view is self.view and self.away() and not self.busy and not self.reviewer.closed.is_set():
                    self.typed_answer = value or ''
                    self.card_ready = False
                    self.release_hidden()

            view.page().runJavaScript("document.querySelector('input#typeans')?.value ?? "
                                      "document.querySelector('#typedResponse')?.textContent", saved)
            return
        if not self.reviewer.stop_if_idle():
            self.idle.start()
            return
        self.suspended = True
        if isinstance(self.view, DeckOptionsView):
            # Leave a modified form intact. A clean editor can be discarded.
            self.view.suspend()
        else:
            self.release_view()

    def away(self):
        return (not self.token or self.obscured or not self.window.panel_visible
                or self.window.isMinimized() or not self.window.isVisible())

    def visibility_changed(self):
        if self.reviewer.closed.is_set():
            return
        if self.away():
            if not self.suspended and not self.idle.isActive():
                self.idle.start()
        elif self.suspended and not self.busy:
            self.resume()

    def resume(self):
        self.suspended = False
        self.idle.stop()
        if self.pending_note or self.mode in ('home', 'offline'):
            self.refresh(self.status, finished=self.finished)
            return
        mode, deck, old, back = self.mode, self.deck, self.card, self.back
        query, index, typed = self.query, self.index, self.typed_answer
        request = self.reviewer.request
        notice = ''

        def load_profile(message=''):
            nonlocal notice
            notice = message
            self.run(lambda: request('home'), profile_loaded, 'Opening UkiAnki…')

        def profile_loaded(home):
            self.update_home(home)
            # A second device may have answered the very card we left open.
            # Finish sync before asking Anki for a queue. Keep a deck preset
            # draft intact until its editor closes and returns to the list.
            if mode != 'options' and self.take_open_sync():
                self.sync(load_profile)
            elif mode == 'settings':
                self.open_settings(notice)
            elif mode == 'timebox':
                self.mode = mode
                self.show_status(notice)
            else:
                self.run(reopen, resumed, notice)

        def reopen():
            if mode == 'study':
                card = Card.from_anki(request('start', deck))
                if back and card and (card.id, card.front, card.back) == (old.id, old.front, old.back):
                    request('reveal', card.serial)
                return card
            if mode == 'browse':
                result = request('search', '' if query.startswith('nid:') else deck, query)
                if result and index:
                    result = request('browse', min(index, result['total']-1))
                return result
            if mode == 'overview':
                return request('overview', deck)
            if mode == 'options':
                return request('options', deck)

        def resumed(data):
            self.status = notice
            if mode in ('study', 'browse') and data:
                if mode == 'browse':
                    self.index, self.total = data['index'], data['total']
                    card = Card.from_anki(data['card'])
                else:
                    card = data
                same = (card.id, card.front, card.back) == (old.id, old.front, old.back)
                self.typed_answer = typed if same else ''
                self.show_card(card, mode, same and back)
            elif mode == 'overview':
                self.show_overview(data)
            elif mode == 'options' and data['id'] == self.options['id']:
                if isinstance(self.view, DeckOptionsView):
                    self.view.resume()
                    self.update_visibility()
                    self.emit_state()
                else:
                    self.show_options(data)
            else:
                self.refresh(notice)

        load_profile()

    def release_view(self):
        self.discard_prompt = ''
        self.card_ready = self.positioned = self.on_page = self.want_focus = False
        if self.view:
            self.surface_version += 1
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
        self.stop_advancing()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.release_view()

    def set_appearance(self, data):
        if not isinstance(data, dict) or data == self.appearance:
            return
        self.appearance = data
        if self.view:
            self.view.set_appearance(self.card_appearance() if isinstance(self.view, CardView) else data)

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
        if self.mode == 'settings' and not self.suspended:
            if self.syncing or (self.busy and self.preference_write is None):
                return
            if action == 'preference' and isinstance(data.get('name'), str):
                self.preference_queue[data['name']] = data.get('value')
                self.write_preferences()
            elif action in ('home', 'resetWindows', 'abortMedia', 'sync', 'logout', 'ankihub'):
                if self.preference_write is not None:
                    self.after_preferences = action
                else:
                    self.settings_action(action)
            return
        if self.busy or self.suspended or isinstance(self.view, PackagePicker):
            return
        if self.mode == 'options':
            if self.discard_prompt:
                if action == 'discardOptions':
                    self.options_closed(False)
                elif action in ('keepOptions', 'home'):
                    self.discard_prompt = ''
                    self.after_options = None
                    self.update_visibility()
                    self.emit_state()
                return
            if action == 'saveFiltered' and self.options.get('filtered'):
                self.run(lambda: self.reviewer.request('filtered', data), self.filtered_saved, 'Rebuilding…')
                return
            if action not in ('home', 'options', 'select', 'overview', 'study', 'browse'):
                return
            if isinstance(self.view, DeckOptionsView) and (self.view.checking_close or self.view.saving):
                return
            self.after_options = (action, data)
            if isinstance(self.view, DeckOptionsView):
                self.view.request_close()
            else:
                self.options_closed(False)
            return
        if action == 'home':
            self.refresh()
        elif action in ('undo', 'redo') and data.get('revision') == self.revision:
            self.change_review(action)
        elif action == 'continue' and self.mode == 'timebox':
            self.timebox = None
            self.run(lambda: Card.from_anki(self.reviewer.request('start', self.deck)), self.study_card)
        elif action == 'settings' and self.mode == 'home':
            self.open_settings()
        elif action == 'sync' and not self.media and self.mode != 'offline':
            self.sync()
        elif action == 'logout' and self.mode == 'home' and not self.media and self.reviewer.connected:
            self.run(lambda: self.reviewer.request('logout'),
                     lambda _: self.refresh('Signed out. Your decks are still on this device.'))
        elif action == 'import' and self.mode == 'home' and not self.media:
            self.choose_package()
        elif action in ('select', 'study', 'browse', 'overview', 'options') and self.mode in ('home', 'overview'):
            deck = data.get('deck')
            if deck not in self.decks:
                return
            self.deck = deck
            self.finished = False
            if action == 'study':
                self.run(lambda: self.reviewer.start(deck), self.study_card, 'Opening deck…')
            elif action == 'browse':
                self.browse(self.preferences.get('defaultSearch', ''))
            elif action == 'overview':
                self.run(lambda: self.reviewer.request('overview', deck), self.show_overview)
            elif action == 'options':
                self.return_to = self.mode
                self.run(lambda: self.reviewer.request('options', deck), self.show_options)
            else:
                self.show_status('')
        elif action in ('unbury', 'rebuild', 'empty') and self.mode == 'overview':
            deck = self.deck
            self.run(lambda: self.reviewer.request('overview', deck, action), self.show_overview)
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
            elif action == 'autoAdvance':
                self.toggle_advance()
            elif action in ('previous', 'next'):
                self.move(-1 if action == 'previous' else 1)

    def open_settings(self, message=''):
        self.mode = 'settings'
        self.clear_card()
        self.finished = False

        def load():
            if not self.reviewer.process:
                self.reviewer.request('home')
            return self.reviewer.request('settings')

        self.run(load, lambda page: self.settings_loaded(page, message))

    def settings_loaded(self, page, message=''):
        self.settings_page = page
        values = page['values']
        self.preferences.update({k: values[k] for k in self.preferences.keys() & values.keys()})
        self.preferences['answerKeys'] = [values['answer' + str(i)] for i in range(1, 5)]
        self.show_status(message)

    def write_preferences(self, command=None):
        if self.busy:
            return
        change = command or self.preference_queue
        self.preference_queue = {}
        self.preference_write = change
        self.run(lambda: self.reviewer.request('settings', change), self.preferences_saved)

    def preferences_saved(self, page):
        action = self.preference_write
        self.preference_write = None
        self.settings_loaded(page, 'Window sizes reset.' if action == 'resetWindows' else '')
        if self.preference_queue:
            self.write_preferences()
        elif self.after_preferences:
            action, self.after_preferences = self.after_preferences, None
            self.settings_action(action)

    def settings_action(self, action):
        if action == 'home':
            self.refresh()
        elif action in ('resetWindows', 'abortMedia'):
            self.write_preferences(action)
        elif action == 'ankihub':
            login = not self.settings_page['hubConnected']
            self.syncing = True
            self.sync_service = 'hub'
            self.window.sync_focus()
            self.run(lambda: self.reviewer.request('ankihub', login), lambda _: self.open_settings(),
                     'Connecting to AnkiHub…' if login else 'Signing out of AnkiHub…')
        elif not self.media and action == 'sync':
            self.sync()
        elif not self.media and action == 'logout' and self.reviewer.connected:
            self.run(lambda: self.reviewer.request('logout'),
                     lambda _: self.open_settings('Signed out. Your decks are still on this device.'))

    def show_overview(self, info):
        self.mode = 'overview'
        self.overview = info
        self.emit_state()

    def show_options(self, info):
        self.release_view()
        self.mode = 'options'
        self.options = info
        self.after_options = None
        if not info.get('filtered'):
            if not self.reviewer.deck_assets or not (self.reviewer.deck_assets / 'index.html').is_file():
                self.refresh('Deck options are missing from the installed Anki runtime.')
                return
            self.view = DeckOptionsView(self.reviewer, info['id'], self.appearance, self.window.web)
            self.view.setZoomFactor(self.preferences.get('uiScale', 100) / 100)
            self.view.hide()
            self.view.installEventFilter(self)
            self.view.handler.closed.connect(self.options_closed)
            self.view.handler.failed.connect(self.show_status)
            self.view.handler.ready.connect(self.update_visibility)
            self.view.handler.busy.connect(self.editor_busy)
            self.view.discard_requested.connect(self.confirm_discard)
        self.emit_state()

    def confirm_discard(self, message):
        if self.sender() is not self.view or not self.after_options or self.away():
            self.after_options = None
            return
        self.discard_prompt = message or 'Discard changes?'
        self.view.set_present(False)
        self.emit_state()

    def editor_busy(self, busy):
        self.show_status('Saving deck options…' if busy else '')

    def filtered_saved(self, deck):
        self.deck = deck
        self.options_closed(True)

    def options_closed(self, saved):
        if self.mode != 'options':
            return
        self.release_view()
        if self.suspended:
            return
        self.options = None
        self.mode = 'home'
        action, data = self.after_options or ('home', {})
        self.after_options = None
        if saved or action == 'home':
            if self.return_to == 'overview':
                self.action(self.token, 'overview', {'deck': self.deck})
            else:
                self.refresh('Deck options saved.' if saved else '')
        else:
            self.action(self.token, action, data)

    def place(self, data):
        """Fit each private surface to the visible pane without covering menus."""
        self.obscured = not data.get('paneVisible', True)
        self.visibility_changed()
        if not self.view:
            return
        area = data.get('rect')
        self.on_page = bool(area)
        self.active = bool(data.get('active'))
        if self.auto_advance and not self.active:
            self.stop_advancing()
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
        self.visibility_changed()
        if self.auto_advance and self.away():
            self.stop_advancing()
        if not self.view:
            return
        visible = bool(self.positioned and not self.away() and not self.suspended
                       and (self.card or self.mode == 'options' or isinstance(self.view, (InlinePrompt, PackagePicker))))
        if isinstance(self.view, DeckOptionsView):
            visible = visible and self.view.ready and not self.view.suspended and not self.discard_prompt
        # Qt moves focus to the first toolbar button when a focused card
        # fades out. Remember the card only if it owned keyboard input.
        if (animate and not visible and self.card and self.view.present and self.active
                and self.window.focusWidget() in (self.view, self.view.focusProxy())):
            self.want_focus = True
        duration = self.window.settings['fade_in_ms' if visible else 'fade_out_ms'] if animate else 0
        self.view.set_present(visible, duration)
        if visible:
            self.view.raise_()
            self.focus_field()

    def run(self, work, callback, message=''):
        if self.busy or self.reviewer.closed.is_set():
            return
        self.advance_timer.stop()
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
        was_syncing = self.syncing
        if was_syncing:
            self.syncing = False
            self.sync_service = ''
            self.release_view()
            self.window.sync_focus()
        task, callback = result
        self.status = ''
        try:
            value = task.result()
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else 'Unable to open this Anki collection.'
            if callback == self.filtered_saved and self.reviewer.process:
                self.show_status(message)
            elif callback == self.loaded or not self.reviewer.process:
                self.mode = 'offline'
                self.media = ''
                self.clear_settings()
                self.clear_card()
                self.show_status(message)
            elif self.mode == 'settings' and self.settings_page:
                self.preference_write = self.after_preferences = None
                if was_syncing:
                    # Signing in can succeed even if a subsequent full
                    # transfer is cancelled. Reread account and sync state.
                    self.open_settings(message)
                elif self.preference_queue:
                    self.write_preferences()
                else:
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
        self.stop_advancing()
        self.card = None
        self.typed_answer = ''
        self.card_ready = self.back = self.positioned = self.on_page = self.want_focus = False
        if isinstance(self.view, CardView):
            self.view.set_present(False)
            self.view.reset()
            self.idle.start()
        elif self.view:
            self.release_view()

    def refresh(self, message='', finished=False):
        self.suspended = False
        self.clear_settings()
        self.overview = self.options = None
        self.timebox = None
        self.mode = 'home'
        self.clear_card()
        self.finished = finished
        self.home_notice = message
        self.run(lambda: self.reviewer.request('home'), self.loaded,
                 '' if self.decks else 'Opening decks…')

    def clear_settings(self):
        self.settings_page = self.preference_write = self.after_preferences = None
        self.preference_queue = {}

    def note_added(self):
        self.pending_sync = True
        if self.token and self.mode == 'home' and not self.busy:
            self.refresh()
        else:
            self.emit_state()

    def update_home(self, result):
        self.counts = result['decks']
        self.preferences = result.get('preferences', {})
        self.decks = list(self.counts)
        if self.deck not in self.decks:
            self.deck = result['selected'] if result['selected'] in self.decks else next(iter(self.decks), '')
        self.pending_sync = result['pending']
        self.deck_version += 1

    def take_open_sync(self):
        sync, self.reviewer.sync_on_open = self.reviewer.sync_on_open, False
        return sync and self.reviewer.connected and not self.media and not self.away() and not self.pending_note

    def loaded(self, result, message=None):
        self.update_home(result)
        if self.take_open_sync():
            self.sync()
            return
        if self.pending_note:
            note, self.pending_note = self.pending_note, None
            self.browse(f'nid:{note}', across_decks=True)
            return
        self.show_status(self.home_notice if message is None else message)

    def sync(self, on_done=None):
        self.syncing = True
        self.sync_service = 'web'
        self.window.sync_focus()
        in_settings = self.mode == 'settings'
        if not in_settings:
            self.mode = 'home'
        self.finished = False
        self.clear_card()
        message = 'Syncing…' if self.reviewer.connected else 'Connecting to AnkiWeb…'

        def perform():
            try:
                return self.reviewer.request('sync')
            except ValueError as error:
                # The local collection remains usable offline. Restore the
                # previous view with the error visible instead of losing it.
                if not self.reviewer.process:
                    raise
                return str(error)

        self.run(perform, on_done or (self.open_settings if in_settings else self.refresh), message)

    def study_card(self, card):
        if isinstance(card, Timebox):
            self.mode = 'timebox'
            self.timebox = dict(cards=card.cards, minutes=card.minutes)
            self.clear_card()
            self.emit_state()
            return
        if not card:
            count = self.reviewer.reviewed
            self.refresh(f'{count} reviewed' if count else '', finished=True)
            return
        self.show_card(card, 'study')

    def show_card(self, card, mode, back=False):
        self.advance_timer.stop()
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
        self.view.setZoomFactor(self.preferences.get('uiScale', 100) / 100)
        self.view.show_card(self.card, self.back, self.card_appearance(), self.typed_answer,
                            play_buttons=self.preferences.get('playButtons', True))

    def card_appearance(self):
        # Explicit Anki light/dark controls the template's night-mode classes.
        # Keep Ukijiten's own dictionary palette and transparent background.
        theme = self.preferences.get('theme')
        return dict(self.appearance, night=theme == 2) if theme else self.appearance

    def typing_answer(self):
        return self.card is not None and not self.back and 'id="typeans"' in self.card.front

    def focus_field(self):
        if not self.want_focus or not self.card_ready or not self.view.present or not self.view.isVisible():
            return
        self.want_focus = False
        if not self.active:
            return
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        if self.typing_answer():
            self.view.page().runJavaScript("document.querySelector('input#typeans')?.focus()")

    def card_rendered(self, success):
        if not self.card or self.sender() is not self.view:
            return
        self.card_ready = success
        if not success:
            self.status = 'Unable to display this card. Reopen the deck to continue.'
        else:
            self.composing = False
            self.typed_answer = ''
            (self.view.focusProxy() or self.view).installEventFilter(self)
            self.focus_field()
            if self.mode == 'study' and self.card.autoplay and self.view.present:
                self.play(automatic=True)
            self.schedule_advance()
        self.emit_state()

    def eventFilter(self, target, event):
        if target is self.window:
            if self.auto_advance and event.type() == QEvent.Type.WindowDeactivate:
                self.stop_advancing()
            if event.type() in (QEvent.Type.Hide, QEvent.Type.Show, QEvent.Type.WindowStateChange):
                QTimer.singleShot(0, self, self.update_visibility)
            if event.type() == QEvent.Type.WindowStateChange and self.mode == 'study':
                QTimer.singleShot(0, self, self.emit_state)
            return False
        if target is self.view:
            if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.Hide):
                inside = 'true' if event.type() == QEvent.Type.Enter else 'false'
                self.window.web.page().runJavaScript('dictionaryHover(' + inside + ')')
        if (not self.token or not self.view or not self.view.isVisible()
                or not self.window.panel_visible):
            return False
        if not self.active and event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn):
            self.window.web.page().runJavaScript('activateAnkiPane()')
        if not self.card_ready or not self.card:
            return False
        if event.type() == QEvent.Type.InputMethod:
            self.composing = bool(event.preeditString())
        if (event.type() == QEvent.Type.KeyPress and self.mode == 'study'
                and event.key() == Qt.Key.Key_Z and event.modifiers() in (
                    Qt.KeyboardModifier.ControlModifier,
                    Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
            # Let Chromium undo typing in the answer box and in custom fields.
            if self.composing or self.typing_answer() or target.inputMethodQuery(Qt.InputMethodQuery.ImEnabled):
                return False
            if not event.isAutoRepeat():
                self.change_review('redo' if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 'undo')
            return True
        if (event.type() == QEvent.Type.KeyPress and self.back and self.mode == 'study'
                and not self.busy and not self.composing):
            shortcut = QKeySequence(event.keyCombination()).toString().removeprefix('Num+')
            keys = self.preferences.get('answerKeys', ['1', '2', '3', '4'])
            for index, value in enumerate(keys):
                if not value or QKeySequence.fromString(value).toString() != shortcut:
                    continue
                if not self.preferences.get('fourButtons'):
                    if index == 1 and value == '2' and keys[2] == '3':
                        index = 2
                    elif index not in (0, 2):
                        continue
                if not event.isAutoRepeat():
                    self.rate(index)
                return True
        if (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_A
                and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
                and not self.typing_answer() and not self.busy and not self.composing):
            if not event.isAutoRepeat():
                self.toggle_advance()
            return True
        if (event.type() != QEvent.Type.KeyPress or self.busy or self.composing or
                event.modifiers() not in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)):
            return False
        key = event.key()
        if self.typing_answer():
            if key not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return False
            action = self.show_answer
        elif self.mode == 'browse' and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            action = lambda: self.move(-1 if key == Qt.Key.Key_Left else 1)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.mode == 'study' and self.back and self.preferences.get('spaceRates'):
                action = lambda: self.rate(2)
            else:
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

    def toggle_advance(self):
        if not self.card or self.mode != 'study' or not self.active or self.away():
            return
        if self.auto_advance:
            self.stop_advancing()
        elif self.card.timing.get('secondsToShowQuestion') or self.card.timing.get('secondsToShowAnswer'):
            self.auto_advance = True
            self.status = ''
            self.schedule_advance()
            self.emit_state()

    def stop_advancing(self):
        self.advance_timer.stop()
        if self.auto_advance:
            self.auto_advance = False
            self.emit_state()

    def schedule_advance(self):
        if not self.auto_advance or not self.card or self.mode != 'study':
            return
        if not (self.card.timing.get('secondsToShowQuestion') or self.card.timing.get('secondsToShowAnswer')):
            self.stop_advancing()
            return
        key = 'secondsToShowAnswer' if self.back else 'secondsToShowQuestion'
        if seconds := self.card.timing.get(key):
            self.advance_timer.start(min(2**31-1, max(1, int(seconds * 1000))))

    def advance(self):
        # Only an explicitly enabled, visible, focused review can auto-grade.
        if (not self.auto_advance or self.mode != 'study' or self.busy or self.composing or
                not self.card_ready or not self.positioned or not self.active or self.away() or
                not self.window.isActiveWindow() or self.window.has_owned_popup()):
            self.stop_advancing()
            return
        conf = self.card.timing
        if conf.get('waitForAudio') and self.view.audio_active():
            self.advance_timer.start(250)
            return
        if not self.back:
            if conf.get('questionAction') == 0:
                self.show_answer()
            else:
                self.show_status('Question time elapsed.')
            return
        # Anki's AnswerAction order differs from the scheduler's ratings.
        action = conf.get('answerAction')
        if action == 0:
            serial = self.card.serial
            self.run(lambda: Card.from_anki(self.reviewer.request('bury', serial)), self.review_changed)
        elif action in (1, 2, 3):
            self.rate({1: 0, 2: 2, 3: 1}[action], automatic=True)
        else:
            self.show_status('Answer time elapsed.')

    def review_history(self):
        history = self.reviewer.history
        if self.mode in ('study', 'home', 'timebox') and history.get('deck') == self.deck:
            return history
        return {}

    def change_review(self, action):
        history = self.review_history()
        if self.busy or self.suspended or self.away() or not history.get(action):
            return
        self.stop_advancing()
        self.finished = False
        self.timebox = None
        self.typed_answer = ''
        self.run(lambda: self.reviewer.change_review(action, history['step']), self.review_changed)

    def review_changed(self, card):
        self.pending_sync = True
        self.study_card(card)

    def rate(self, index, automatic=False):
        if (self.mode != 'study' or not self.back or type(index) is not int or
                (not automatic and not self.preferences.get('fourButtons') and index not in (0, 2)) or
                not 0 <= index < len(self.card.ratings)):
            return
        serial = self.card.serial
        self.run(lambda: self.reviewer.rate(serial, index), self.review_changed)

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
            self.view.play_audio(files, interrupt=self.preferences.get('interrupt', True))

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
