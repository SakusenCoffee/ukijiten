"""Launch official Anki for one Ukijiten learner, with an in-process review add-on.

This runs in a separate interpreter. Anki owns the profile, the scheduler, the
sign-in dialog, full-sync confirmations, backups and all network communication.
The only connection to Ukijiten is a pair of inherited pipes.
"""
from __future__ import annotations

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
    # Only native dialogs are visible in this instance. Keep a second
    # accelerated WebEngine renderer off the desktop GPU.
    manager.set_video_driver(VideoDriver.Software)
    # Sync only when requested, including when the dictionary closes.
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
        self.closing = False
        self.syncing = self.started = self.media_started = self.pinned = False
        self.login_idle = 0
        gui_hooks.reviewer_did_init.append(self.setup)
        gui_hooks.profile_did_open.append(self.opened)
        gui_hooks.sync_will_start.append(self.started_sync)
        gui_hooks.sync_did_finish.append(self.finished_sync)
        gui_hooks.media_sync_did_start_or_stop.append(self.media_changed)
        gui_hooks.media_sync_did_progress.append(self.media_progress)

    def setup(self, _reviewer):
        import aqt
        from aqt.qt import QDialog, QEvent, QMessageBox, QObject, QTimer, Qt
        from aqt.utils import tr

        self.window = aqt.mw
        # Ukijiten supplies the collection view. Native dialogs, including
        # login and sync choices, still belong to this Anki instance.
        self.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.window.app.setQuitOnLastWindowClosed(False)
        companion = self

        class SyncDialogs(QObject):
            def dismiss(self, dialog):
                # Anki wires these callbacks to button clicks. Simply closing
                # the message box can otherwise leave a sync waiting forever.
                if not isinstance(dialog, QMessageBox) or dialog.clickedButton() is not None:
                    return False
                cancel = dialog.button(QMessageBox.StandardButton.No)
                if cancel is None:
                    cancel = next((button for button in dialog.buttons()
                                   if button.text() == tr.sync_cancel_button()), None)
                if cancel is None:
                    return False
                QTimer.singleShot(0, lambda: cancel.click() if dialog.isVisible() else None)
                return True

            def eventFilter(self, widget, event):
                if not companion.syncing or not isinstance(widget, QDialog) or not widget.isWindow():
                    return False
                kind = event.type()
                if companion.pinned and kind == QEvent.Type.Polish:
                    # The dialog belongs to this process, so it cannot inherit
                    # an always-on-top flag from the dictionary window.
                    widget.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
                if kind == QEvent.Type.Show and companion.closing:
                    self.dismiss(widget)
                if kind == QEvent.Type.Close or (
                        kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape):
                    if self.dismiss(widget):
                        if kind == QEvent.Type.Close:
                            event.ignore()
                        else:
                            event.accept()
                        return True
                return False

        self.dialogs = SyncDialogs(self.window)
        self.window.app.installEventFilter(self.dialogs)

    def opened(self):
        from aqt.qt import QTimer
        from anki_session import ReviewSession

        mw = self.window
        if Path(mw.col.path).resolve() != self.base / PROFILE / 'collection.anki2':
            raise RuntimeError('Unexpected Anki profile.')
        self.session = ReviewSession(mw.col)
        self.poll = QTimer(mw)
        self.poll.setInterval(200)
        self.poll.timeout.connect(self.check_login)
        QTimer.singleShot(0, self.ready)

    def ready(self):
        self.send(ready=True)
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
        self.send(result=result, error=error, connected=bool(self.window.pm.sync_auth()))

    def dispatch(self, request):
        if self.closing:
            return
        method = request['method']
        params = request.get('args', [])
        try:
            if method == 'sync':
                self.sync(*params)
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
                'rate': session.rate, 'search': session.search, 'browse': session.browse,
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

    def sync(self, pinned=False):
        mw = self.window
        if self.syncing or mw.media_syncer.is_syncing():
            self.reply(error='Wait for the current sync to finish.')
            return
        self.session.clear()
        self.pinned = pinned
        self.syncing = True
        self.started = self.media_started = False
        self.login_idle = 0
        self.poll.start()
        # This is the Sync action of the dedicated, running Anki application.
        # No credentials or sync protocol requests go through Ukijiten.
        try:
            mw.on_sync_button_clicked()
        except Exception:
            self.poll.stop()
            self.syncing = False
            raise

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
            self.reply(error='Sign-in was not completed.')

    def started_sync(self):
        self.poll.stop()
        self.started = True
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
            self.reply(error='Sync did not finish. Check Anki’s message and try again.')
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
            self.send(media='')
        else:
            self.send(media='', notice='Media sync was interrupted. Sync again to finish.')

    def shutdown(self):
        self.closing = True
        if self.syncing and self.started:
            # Decline any pending replacement. If a transfer already started,
            # let Anki reopen the collection before asking it to close.
            for dialog in self.window.app.topLevelWidgets():
                if dialog.isVisible():
                    self.dialogs.dismiss(dialog)
            return
        self.poll.stop()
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
