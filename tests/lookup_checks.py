"""Exercise the native dictionary menu and clipboard in the offscreen WebEngine window."""
import json
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QApplication, QMenu


def check_image_paste_and_menu(window, js, wait_until):
    # Avoid touching the user's clipboard if this fixture is run interactively.
    if QApplication.platformName() != 'offscreen':
        return

    def wait(expression):
        wait_until(lambda:js(expression))

    def menu_at(target):
        x, y = json.loads(js(f"""(() => {{
            const r = ({target}).getBoundingClientRect();
            return JSON.stringify([r.x+r.width/2, r.y+r.height/2]);
        }})()"""))
        zoom = window.web.zoomFactor()
        QTest.mouseClick(window.web.focusProxy(), Qt.MouseButton.RightButton,
                         pos=QPoint(round(x*zoom), round(y*zoom)))
        wait_until(lambda:isinstance(QApplication.activePopupWidget(), QMenu))
        menu = QApplication.activePopupWidget()
        return menu, {action.text():action for action in menu.actions()}

    def menu_click(target, label):
        menu, actions = menu_at(target)
        assert ('Close all splits' in actions) == js('motion.lookup_split')
        assert all(not actions[text].icon().isNull() for text in ('Split right','Split down',label))
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(actions[label]).center())
        wait_until(lambda:QApplication.activePopupWidget() is None)

    js("""closeSettings(); closeExtraLookups(); motion.auto_fade=false; showPanel();
        motion.lookup_slot_views={}; motion.lookup_slot_queries={}; scannerConfig.enabled=false;
        query.value='first'; submitLookup(0); query.focus()""")
    window.activateWindow()
    window.web.setFocus()
    wait_until(lambda:window.query == 'first')
    menu_click('query', 'Split right')
    wait_until(lambda:window.settings['lookup_grid'] == [[0,1]])
    # Target the right pane, even though the left input had focus.
    menu_click('secondaryResults', 'Split down')
    wait_until(lambda:window.settings['lookup_grid'] == [[0,1],[0,2]])
    js("secondaryQuery.value=''; lookupCells.get(2).input.value=''; query.focus()")

    picture = QImage(32, 20, QImage.Format.Format_RGB32)
    picture.fill(Qt.GlobalColor.white)
    png = window.qimage_png_bytes(picture)
    clipboard = QApplication.clipboard()

    def paste():
        QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)

    def finish(text):
        window.image_ocr.finished.emit({'data':[{'text':text}]}, '')

    try:
        with patch.object(window.image_ocr,'run') as scan:
            mime = QMimeData()
            mime.setData('image/png', png)
            clipboard.setMimeData(mime)
            paste()
            wait_until(lambda:scan.called)
            scan.assert_called_once_with(png)
            wait("!document.getElementById('ocr-status').hidden")
            finish('second')
            wait_until(lambda:window.secondary_query == 'second')
            assert js("activeLookup===1 && query.value==='first' && !lookupCells.get(1).clear.hidden")

            clipboard.setImage(picture)
            js("setLookupPaneView(0,'settings')")
            wait("!!lookupCells.get(0).frame?.contentDocument?.getElementById('inline-settings')")
            menu, actions = menu_at('lookupCells.get(0).frame')
            assert 'Split right' not in actions and 'Close all splits' not in actions
            menu.close()
            js("lookupCells.get(0).frame.focus(); activateLookupCell(0)")
            paste()
            wait_until(lambda:scan.call_count == 2)
            finish('third')
            wait_until(lambda:window.extra_queries.get(2) == 'third')
            assert js("activeLookup===2 && lookupCells.get(2).input===document.activeElement")

            # All fields are full. A later click must not redirect the scan.
            paste()
            wait_until(lambda:scan.call_count == 3)
            js('secondaryQuery.focus()')
            finish('replacement')
            wait_until(lambda:window.extra_queries.get(2) == 'replacement')
            assert window.secondary_query == 'second' and window.settings['lookup_grid'] == [[0,1],[0,2]]

            # A non-dictionary splits only on success. Ignore any view or
            # query remembered for the destination of this particular split.
            js("""motion.lookup_slot_views['1x2']='translation';
                lookupCells.get(0).frame.focus(); activateLookupCell(0)""")
            paste()
            wait_until(lambda:scan.call_count == 4)
            finish('')
            wait("document.getElementById('ocr-status').textContent==='No text was recognized.'")
            assert window.settings['lookup_grid'] == [[0,1],[0,2]]
            paste()
            wait_until(lambda:scan.call_count == 5)
            finish('fourth')
            wait_until(lambda:window.extra_queries.get(3) == 'fourth')
            assert window.settings['lookup_grid'] == [[0,3,1],[0,3,2]]
            assert js("lookupPaneView(lookupCells.get(0))==='settings' && activeLookup===3")
            assert js("motion.lookup_slot_queries['1x2']==='fourth' && !lookupCells.get(3).frame")
            assert window.secondary_query == 'second' and window.extra_queries[2] == 'replacement'
            js("setLookupPaneView(0,'dictionary')")
            menu_click('lookupCells.get(3).input','Close all splits')
            wait_until(lambda:window.settings['lookup_grid'] == [[0]])
            wait("!motion.lookup_split && query.value==='first'")

            # Pasting from a full-page view keeps that page beside the result.
            window.open_settings()
            wait("!!document.getElementById('appearance-settings-tabs')")
            paste()
            wait_until(lambda:scan.call_count == 6)
            finish('new scan')
            wait_until(lambda:window.secondary_query == 'new scan')
            wait("!!lookupCells.get(0).frame?.contentDocument?.getElementById('appearance-settings-tabs')")
            assert js("activeLookup===1 && !document.getElementById('inline-settings')")
            clipboard.setText('plain text')
            js("secondaryQuery.focus(); secondaryQuery.select()")
            paste()
            wait("secondaryQuery.value==='plain text'")
            assert scan.call_count == 6

            # Native menu paste also needs to recognize raw image data
            # without first replacing the selected text with an empty string.
            mime = QMimeData()
            mime.setData('image/png', png)
            clipboard.setMimeData(mime)
            js("secondaryQuery.select()")
            menu, actions = menu_at('secondaryQuery')
            action = actions[window.web.pageAction(QWebEnginePage.WebAction.Paste).text()]
            QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
            wait_until(lambda:scan.call_count == 7)
            assert js("secondaryQuery.value==='plain text'")
            finish('menu scan')
            wait_until(lambda:window.secondary_query == 'menu scan')

            js("setLookupPaneView(0,'dictionary'); closeExtraLookups()")
            window.open_translation()
            wait("!!document.getElementById('translation-input')")
            js("""(()=>{
                const draft = document.getElementById('translation-input');
                draft.focus();
                draft.value='Keep this text';
                draft.dispatchEvent(new Event('input'));
            })()""")
            paste()
            wait_until(lambda:scan.call_count == 8)
            finish('beside translation')
            wait_until(lambda:window.secondary_query == 'beside translation')
            wait("lookupCells.get(0).frame?.contentDocument?.getElementById('translation-input')?.value==='Keep this text'")
    finally:
        clipboard.clear()
