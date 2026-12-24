"""Focus and stationary-pointer regression checks in the temporary WebEngine window."""
import json
from time import monotonic

from PySide6.QtCore import QEvent, QPointF
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest


def check_screenshot_return(window, js, wait_until):
    saved = {key: window.settings[key] for key in ('auto_fade','fade_out_ms','fade_delay_ms','avatar_reveal_hover')}
    window.focus_timer.stop()
    window.settings.update(auto_fade=True,fade_out_ms=30,fade_delay_ms=30,avatar_reveal_hover=False)
    js("""motion.auto_fade=true;motion.fade_out_ms=30;motion.fade_delay_ms=30;motion.avatar_reveal_hover=false;
          nativePanelHovered=panelHovered=imageHovered=fadePaused=ownedPopupOpen=false;
          setWindowActive(false,false);showPanel();mainPaneHover(true)""")
    point = QPointF(15,15)

    def enter():
        window.eventFilter(window.web, QEnterEvent(point,point,point))

    def leave():
        window.eventFilter(window.web, QEvent(QEvent.Type.Leave))

    try:
        # The capture helper temporarily takes focus and the pointer. Waiting
        # longer than both timers should leave the original view in place.
        leave()
        window.screenshot_started('org.kde.Spectacle')
        wait_until(lambda:js('screenshotOpen'))
        QTest.qWait(135)
        assert window.panel_visible
        enter()
        window.screenshot_finished('')
        QTest.qWait(135)
        assert js("!screenshotOpen && panelHovered && !windowActive && !panel.classList.contains('faded')")
        # If Spectacle was already running or an ordinary leave races the
        # transition, a native Enter is enough even with pointer-events:none.
        leave()
        wait_until(lambda:not window.panel_visible)
        enter()
        wait_until(lambda:window.panel_visible)
        assert js("panelHovered && !motion.avatar_reveal_hover")
        leave()
        wait_until(lambda:window._panel_input_masked)
        window.screenshot_finished('example.png')
        assert not window._panel_input_masked
        enter()
        QTest.qWait(230)
        assert window.panel_visible and not window._panel_input_masked
        # No pointer at release means click-through must be restored.
        leave()
        wait_until(lambda:window._panel_input_masked)
        window.screenshot_finished('example.png')
        wait_until(lambda:window._panel_input_masked)
        assert not window.panel_visible
        window._last_pane_leave = monotonic() - 125
        window.screenshot_finished('unrelated.png')
        assert window._panel_input_masked
        js('avatarHover(true)')
        assert not window.panel_visible
        # Explicitly hiding via the avatar always wins over cursor re-entry.
        js('showPanel();togglePanelFromAvatar()')
        wait_until(lambda:window.panel_hidden_by_avatar)
        enter()
        window.screenshot_finished('example.png')
        assert js("panelHiddenByAvatar && panel.classList.contains('faded')")
        # A fresh keyboard/task-switcher activation still reveals it.
        window.last_active = True
        window._avatar_activation_until = monotonic() - 1
        window.send_window_focus()
        wait_until(lambda:window.panel_visible)
        assert not window.panel_hidden_by_avatar
    finally:
        window.settings.update(saved)
        window._screenshot_timer.stop()
        window._input_mask_timer.stop()
        window.last_active = None
        window.sync_focus()
        js("Object.assign(motion,"+json.dumps(saved)+");setScreenshotOpen(false);mainPaneHover(false);avatarHover(false);setWindowActive(true);showPanel()")
        window.focus_timer.start()
