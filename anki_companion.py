"""Launch official Anki for one Ukijiten learner, with an in-process review add-on.

This runs in a separate interpreter. Anki owns the profile, the scheduler, the
sign-in dialog, full-sync confirmations, backups and all network communication.
The only connection to Ukijiten is a pair of inherited pipes.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import sys
import threading
import time
from uuid import uuid4


PROFILE = 'Ukijiten'


def prepare_profile(base):
    """Use Anki's profile manager. Never read another installation's preferences."""
    from anki.lang import set_lang
    from aqt.profiles import ProfileManager, VideoDriver

    set_lang('en_US')
    manager = ProfileManager(base)
    result = manager.setupMeta()
    if result.loadError:
        raise RuntimeError('Could not open the Ukijiten profile.')
    if result.firstTime or not manager.meta.get('defaultLang'):
        manager.setLang('en_US')
    manager.create(PROFILE)
    manager.load(PROFILE)
    if result.firstTime:
        # Seed private defaults once. Reopening the pane must preserve any
        # changes made in Preferences, including the chosen renderer.
        manager.set_video_driver(VideoDriver.Software)
        manager.profile['autoSync'] = False
        manager.set_periodic_sync_media_minutes(0)
        manager.set_update_check(False)
        manager.set_check_for_addon_updates(False)
    manager.save()
    manager.db.close()


class Companion:
    def __init__(self, base, stream):
        from aqt import gui_hooks

        self.base = base
        self.stream = stream
        self.window = None
        self.session = None
        self.new_collection = not (base / PROFILE / 'collection.anki2').exists()
        self.hub = False
        self.update_notices = {}
        self.closing = False
        self.syncing = self.started = self.media_started = False
        self.login_idle = 0
        gui_hooks.reviewer_did_init.append(self.setup)
        gui_hooks.profile_did_open.append(self.opened)
        gui_hooks.sync_will_start.append(self.started_sync)
        gui_hooks.sync_did_finish.append(self.finished_sync)
        gui_hooks.media_sync_did_start_or_stop.append(self.media_changed)
        gui_hooks.media_sync_did_progress.append(self.media_progress)

    def setup(self, _reviewer):
        import aqt
        from aqt.qt import QDialog, QEvent, QLineEdit, QMessageBox, QObject, QTimer, Qt, QTextDocument
        from aqt.utils import tr

        self.window = aqt.mw
        self.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.window.app.setQuitOnLastWindowClosed(False)
        self.route_update_notices()
        companion = self

        class SyncDialogs(QObject):
            """Keep Anki's own decisions and callbacks, including full-sync consent."""
            current = None
            key = ''
            cancel = -1

            @staticmethod
            def cancel_button(box):
                for standard in (QMessageBox.StandardButton.No, QMessageBox.StandardButton.Cancel,
                                 QMessageBox.StandardButton.Close, QMessageBox.StandardButton.Ok):
                    if button := box.button(standard):
                        return button
                return next((b for b in box.buttons() if b.text() == tr.sync_cancel_button()), None)

            def dismiss(self, dialog):
                if isinstance(dialog, QMessageBox) and dialog.clickedButton() is None:
                    # Anki attaches completion callbacks to clicks. Closing the
                    # Qt message box alone can leave the sync blocked.
                    button = self.cancel_button(dialog)
                    if button is None:
                        return False
                    QTimer.singleShot(0, lambda: button.click() if dialog.isVisible() else None)
                    return True
                return False

            def present(self, dialog):
                if isinstance(dialog, QMessageBox):
                    # One-button sync notices need no decision. Keep the
                    # message available, even if the completion hook ran first.
                    buttons = [b for b in dialog.buttons()
                               if dialog.standardButton(b) != QMessageBox.StandardButton.Help]
                    text = dialog.text()
                    if dialog.textFormat() == Qt.TextFormat.MarkdownText:
                        doc = QTextDocument()
                        doc.setMarkdown(text)
                        text = doc.toPlainText()
                    if len(buttons) == 1 and buttons[0] is self.cancel_button(dialog):
                        companion.notice = text
                        companion.send(progress=text)
                        self.dismiss(dialog)
                        return
                    cancel = self.cancel_button(dialog)
                    if cancel is None or cancel not in buttons:
                        return
                    self.choices = buttons
                    self.cancel = buttons.index(cancel)
                    spec = dict(kind='confirm', title=dialog.windowTitle(), text=text,
                                buttons=[button.text().replace('&', '') for button in buttons])
                else:
                    inputs = dialog.findChildren(QLineEdit)
                    if len(inputs) != 2 or inputs[1].echoMode() != QLineEdit.EchoMode.Password:
                        return
                    self.choices = []
                    self.cancel = 0
                    service = 'AnkiHub' if companion.hub else 'AnkiWeb'
                    info = companion.notice
                    if not companion.hub and (server := companion.window.pm.custom_sync_url()):
                        info = (server + '\n' + info).strip()
                        service = 'sync server'
                    spec = dict(kind='login', title='Log in to ' + service, text=info,
                                service=service)
                self.current = dialog
                self.key = uuid4().hex
                companion.send(prompt=dict(id=self.key, cancel=self.cancel, **spec))

            def respond(self, data):
                dialog = self.current
                if not dialog or data.get('id') != self.key or not dialog.isVisible():
                    return
                index = data.get('choice')
                if self.choices:
                    if type(index) is not int or not 0 <= index < len(self.choices):
                        index = self.cancel
                    self.choices[index].click()
                elif index == 1 and data.get('email') and data.get('password'):
                    user, password = dialog.findChildren(QLineEdit)
                    user.setText(data['email'])
                    password.setText(data['password'])
                    companion.notice = ''
                    dialog.accept()
                else:
                    dialog.reject()

            def eventFilter(self, widget, event):
                kind = event.type()
                # If the collection can't open, Anki returns to its profile
                # picker instead of reaching ready(). Close that picker via
                # Anki's normal exit path so the next attempt gets the lock.
                if companion.session is None and kind == QEvent.Type.Show:
                    if isinstance(widget, companion.window.ProfileManager):
                        companion.send(error='Anki could not open this profile. Check the collection and try again.')
                        QTimer.singleShot(0, widget.close)
                    elif (isinstance(widget, QMessageBox) and widget.icon() in
                          (QMessageBox.Icon.Warning, QMessageBox.Icon.Critical)):
                        QTimer.singleShot(0, widget.reject)
                    return False
                if not isinstance(widget, QDialog) or not widget.isWindow():
                    return False
                if widget is self.current and kind == QEvent.Type.Hide:
                    self.current = None
                    self.choices = []
                    companion.send(prompt=None)
                if not companion.syncing and not companion.closing:
                    return False
                if kind == QEvent.Type.Show:
                    if companion.closing:
                        if not self.dismiss(widget) and widget.findChildren(QLineEdit):
                            QTimer.singleShot(0, widget, widget.reject)
                    else:
                        self.present(widget)
                if kind == QEvent.Type.Close and self.dismiss(widget):
                    event.ignore()
                    return True
                return False

        self.dialogs = SyncDialogs(self.window)
        self.window.app.installEventFilter(self.dialogs)

    def route_update_notices(self):
        """Keep the optional Anki update checks, with no hidden desktop prompts."""
        import aqt.addons
        import aqt.update

        def program(mw, ver):
            notice = f'Anki {ver} is available.'
            self.update_notices['program'] = notice
            self.send(progress=notice)

        def addons(parent, mgr, updated_addons, on_done, requested_by_user=True):
            names = [mgr.addon_meta(str(item.id)) for item in updated_addons]
            names = [meta.human_name() for meta in names if requested_by_user or meta.update_enabled]
            if names:
                notice = 'Anki add-on updates available for ' + ', '.join(names) + '.'
                self.update_notices['addons'] = notice
                self.send(progress=notice)
            on_done([])

        # This interpreter hosts just the private profile. Do not launch
        # a browser, open a desktop updater, or install code during a check.
        aqt.update.prompt_to_update = program
        aqt.addons.prompt_to_update = addons

    def opened(self):
        from aqt.qt import QTimer
        from anki_deck_options import DeckOptions
        from anki_session import ReviewSession

        mw = self.window
        if Path(mw.col.path).resolve() != self.base / PROFILE / 'collection.anki2':
            raise RuntimeError('Unexpected Anki profile.')
        if self.new_collection:
            # A subsequent AnkiWeb download replaces this with the learner's
            # actual day start. Never reseed on an existing collection.
            from anki_preferences import update_collection
            update_collection(mw.col, {'rollover': 0})
            self.new_collection = False
        # On open, defer automatic sync until the pane can show the user's
        # decisions. On close Anki may sync unattended, with dialogs declined.
        can_auto_sync = mw.can_auto_sync
        self.sync_on_open = can_auto_sync()
        mw.can_auto_sync = lambda: (self.closing and not self.syncing and can_auto_sync()
                                    and not mw.pm.profile.get('ukijitenForceFullSync'))
        self.session = ReviewSession(mw.col, mw.pm)
        self.editor = DeckOptions(mw.col)
        self.editing = False
        self.poll = QTimer(mw)
        self.poll.setInterval(200)
        self.poll.timeout.connect(self.check_login)
        QTimer.singleShot(0, self.ready)

    def ready(self):
        from aqt.utils import aqt_data_path
        self.send(ready=True, deckAssets=str(aqt_data_path() / 'web' / 'sveltekit'),
                  autoSync=self.sync_on_open)
        threading.Thread(target=self.read, name='ukijiten-input', daemon=True).start()

    def read(self):
        # Only this process' parent has the write end. Qt and the collection
        # always run on the Anki main thread, including when stdin closes.
        try:
            for line in sys.stdin.buffer:
                command = json.loads(line)
                self.window.taskman.run_on_main(lambda cmd=command: self.dispatch(cmd))
        finally:
            self.window.taskman.run_on_main(self.shutdown)

    def send(self, **data):
        if self.closing:
            return
        try:
            self.stream.write(json.dumps(data, ensure_ascii=False).encode('utf-8') + b'\n')
            self.stream.flush()
        except BrokenPipeError:
            self.shutdown()

    def reply(self, result=None, error=''):
        self.send(result=result, error=error, connected=bool(self.window.pm.sync_auth()),
                  history=self.session.history())

    def dispatch(self, request):
        if self.closing:
            return
        method = request['method']
        params = request.get('args', [])
        if method == 'respond':
            self.dialogs.respond(*params)
            return
        if method == 'deck_progress':
            self.deck_progress(*params)
            return
        try:
            if method == 'deck_rpc':
                self.editing = True
                # The scheduler may run a multi-minute FSRS optimization.
                # Allow the editor to poll progress and cancel it during that time.
                self.window.taskman.run_in_background(
                    lambda: self.editor.request(*params), self.done_editing)
                return
            if method == 'sync':
                self.sync(*params)
                return
            if method == 'ankihub':
                self.ankihub(*params)
                return
            if method == 'settings':
                from anki_preferences import apply_changes, reset_window_sizes, settings_page
                if params:
                    if params[0] == 'resetWindows':
                        reset_window_sizes(self.window.pm)
                    elif params[0] == 'abortMedia':
                        self.window.media_syncer.abort()
                    else:
                        apply_changes(self.window, params[0])
                page = settings_page(self.window)
                page['updateNotices'] = list(self.update_notices.values())
                self.reply(page)
                return
            if method == 'logout':
                if self.window.media_syncer.is_syncing():
                    raise ValueError('Wait for media to finish syncing before signing out.')
                self.window.pm.clear_sync_auth()
                self.window.pm.save()
                self.reply()
                return
            session = self.session
            operations = {
                'home': session.home, 'start': session.start, 'reveal': session.reveal,
                'preference': session.set_preference, 'overview': session.overview,
                'options': self.editor.open, 'filtered': self.editor.update_filtered,
                'rate': session.rate, 'bury': session.bury, 'search': session.search, 'browse': session.browse,
                'change_review': session.change_review,
                'import': session.import_deck,
                'choices': session.choices, 'fields': session.fields,
                'check_note': session.check_note, 'add_note': session.add_note,
            }
            if method == 'import':
                self.window.create_backup_now()
            self.reply(operations[method](*params))
        except ValueError as exc:
            self.reply(error=str(exc))
        except Exception:
            self.reply(error='Anki could not complete this action. Refresh the deck list.')

    def done_editing(self, task):
        self.editing = False
        try:
            result = task.result()
        except Exception as exc:
            self.reply(error=str(exc) or 'Anki could not complete the deck operation.')
        else:
            self.reply(result)
        if self.closing:
            self.shutdown()

    def deck_progress(self, method):
        payload = b''
        try:
            if self.editing:
                backend = self.window.col._backend
                if method == 'setWantsAbort':
                    backend.set_wants_abort()
                elif method == 'latestProgress':
                    payload = backend.latest_progress_raw(b'')
        finally:
            self.send(deckProgress=base64.b64encode(payload).decode('ascii'))

    def sync(self):
        mw = self.window
        if self.syncing or mw.media_syncer.is_syncing():
            self.reply(error='Wait for the current sync to finish.')
            return
        self.session.clear()
        self.session.reset_history()
        self.notice = ''
        self.syncing = True
        self.started = self.media_started = False
        self.login_idle = 0
        self.poll.start()
        # This is the Sync action of the dedicated, running Anki application.
        # The Anki application handles authentication, transport and state.
        try:
            mw.on_sync_button_clicked()
        except Exception:
            self.poll.stop()
            self.syncing = False
            raise

    def ankihub(self, login):
        """Use Anki's sign-in dialog and API. Credentials never enter WebEngine."""
        from aqt.ankihub import get_id_and_pass_from_user

        mw = self.window
        if self.syncing or bool(mw.pm.ankihub_token()) == login:
            raise ValueError('Refresh UkiAnki settings and try again.')
        self.hub = self.syncing = True
        self.notice = ''

        def finish(error=''):
            self.hub = self.syncing = False
            mw.pm.save()
            self.reply(error=error)

        def sign_in(user, password):
            if not user or not password:
                finish()
                return

            def logged_in(future):
                if future.exception() or not (token := future.result()):
                    finish('Could not sign in to AnkiHub. Check your credentials and connection.')
                    return
                mw.pm.set_ankihub_token(token)
                mw.pm.set_ankihub_username(user)
                finish()

            mw.taskman.run_in_background(
                lambda: mw.col.ankihub_login(id=user, password=password), logged_in)

        def logged_out(future):
            if future.exception():
                finish('Could not sign out of AnkiHub. Check your connection and try again.')
                return
            mw.pm.set_ankihub_token(None)
            mw.pm.set_ankihub_username(None)
            finish()

        if login:
            get_id_and_pass_from_user(mw, sign_in)
        else:
            token = mw.pm.ankihub_token()
            mw.taskman.run_in_background(lambda: mw.col.ankihub_logout(token=token), logged_out)

    def check_login(self):
        # Anki has no sync hook when the user dismisses the login prompt.
        from aqt.qt import QDialog
        mw = self.window
        if mw.progress.busy() or any(isinstance(w, QDialog) and w.isVisible()
                                     for w in mw.app.topLevelWidgets()):
            self.login_idle = 0
        else:
            self.login_idle += 1
        if self.login_idle >= 3:
            self.poll.stop()
            self.syncing = False
            self.reply(error='Sign-in was not completed.' + (' ' + self.notice if self.notice else ''))

    def started_sync(self):
        self.poll.stop()
        self.started = True
        if self.window.pm.profile.get('ukijitenForceFullSync') and not self.closing:
            # Anki will ask which direction to use. Never choose for the user.
            self.window.col.mod_schema(check=False)
            # mod_schema updates only scm. On an otherwise clean collection
            # Anki checks the matching modification time first and can skip
            # negotiation entirely. Advertise the schema change in that case.
            self.window.col.db.execute('UPDATE col SET mod=scm WHERE mod<=ls AND scm>ls')
            self.window.pm.profile.pop('ukijitenForceFullSync')
            self.window.pm.save()
        self.send(progress='Syncing…')

    def finished_sync(self):
        from aqt.qt import QTimer
        # Anki sends sync_did_finish even if the user declined a full sync.
        # A completed transfer starts media monitoring. Confirm the local
        # collection is clean too, before reporting success.
        if not self.syncing:
            return
        self.window.pm.save()
        self.syncing = False
        self.session.clear()
        clean = self.window.col.db.scalar('SELECT ls>0 AND ls>=mod AND ls>=scm FROM col')
        if self.media_started and clean and self.window.pm.sync_auth():
            self.reply(result='Synced')
        else:
            self.reply(error='Sync did not finish.' + (' ' + self.notice if self.notice else ''))
        if self.closing:
            QTimer.singleShot(0, self.shutdown)

    def media_changed(self, active):
        if active:
            self.media_started = True
            self.send(media='Syncing media…')

    def media_progress(self, text):
        from aqt.utils import tr
        if self.window.media_syncer.is_syncing():
            self.send(media=str(text))
        elif text == tr.sync_media_complete():
            self.send(media='', mediaLog=str(text))
        else:
            self.send(media='', mediaLog=str(text), notice='Media sync was interrupted. Sync again to finish.')

    def shutdown(self):
        self.closing = True
        if self.session is None:
            self.window.app.quit()
            return
        if self.editing:
            # Let Anki finish a save before releasing the collection.
            return
        if self.syncing and self.started:
            # Decline any pending replacement. If a transfer already started,
            # let Anki reopen the collection before asking it to close.
            for dialog in self.window.app.topLevelWidgets():
                if dialog.isVisible():
                    self.dialogs.dismiss(dialog)
            return
        self.poll.stop()
        self.session.clear()
        self.window.close()


def run():
    # Set the instance key BEFORE importing aqt. A separate -b directory
    # alone does not prevent Anki from contacting the regular desktop app.
    base = Path(sys.argv[1]).resolve()
    if base.name != 'anki' or not base.is_dir():
        raise RuntimeError('Expected a dedicated Anki data directory.')
    os.umask(0o077)
    os.environ['ANKI_SINGLE_INSTANCE_KEY'] = 'ukijiten-' + uuid4().hex
    os.environ['ANKI_BASE'] = str(base)
    os.environ['XDG_DATA_HOME'] = str(base / 'data')
    os.environ['XDG_CONFIG_HOME'] = str(base / 'config')
    os.environ['XDG_CACHE_HOME'] = str(base / 'cache')
    # Keep stdout private even if Qt, a library or a template prints a line.
    stream = os.fdopen(os.dup(sys.stdout.fileno()), 'wb')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    import fcntl
    with (base / '.review.lock').open('a') as lock:
        # A recently hidden page may still be closing its database and
        # writing Anki's backup. Never open that profile twice.
        deadline = time.monotonic() + 3
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    stream.write(b'{"error":"This Ukijiten profile is already open. Try again shortly."}\n')
                    stream.flush()
                    return
                time.sleep(.1)
        import aqt
        if aqt.AnkiApp.KEY != os.environ['ANKI_SINGLE_INSTANCE_KEY']:
            raise RuntimeError('This Anki version does not support isolated instances.')
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        prepare_profile(base)
        Companion(base, stream)
        sys.argv = ['anki', '-b', str(base), '-p', PROFILE]
        aqt.run()


if __name__ == '__main__':
    run()
