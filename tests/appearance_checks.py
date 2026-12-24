"""Run these checks inside the isolated Qt floating-window fixture."""
import json
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog

from image_editor import ImageEditDialog

from dictionary_groups import dictionary_snapshot
from test_yomitan_collection import write_collection


def check_appearance(window, root, js, wait_until):
    def wait(code):
        wait_until(lambda: js(code))

    def theme(name, scope='main'):
        params = {'name': name}
        if scope != 'main':
            params['scope'] = scope
        result = json.loads(window.bridge.theme_command('select', json.dumps(params)))
        assert 'error' not in result, result.get('error')

    # A dark parent color scheme must never give the transparent iframe its
    # own white canvas in Chromium. Check both load and live changes.
    window.resize(1500, 800)
    window.update_preference('panel_darkness', 73)
    theme('follow', 'dictionary')
    theme('follow', 'popup')
    theme('midnight')
    wait("document.documentElement.dataset.paneFrame==='midnight'")
    js("setLookupPaneView(1,'settings')")
    wait("!!lookupCells.get(1).frame?.contentDocument?.querySelector('.settings-section-tabs')")
    frame_check = """(()=>{
      const f=lookupCells.get(1).frame, d=f.contentDocument;
      return getComputedStyle(f).colorScheme===getComputedStyle(d.documentElement).colorScheme &&
        [f,d.documentElement,d.body,d.querySelector('.panel'),d.querySelector('#inline-settings')]
        .every(e=>getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)');
    })()"""
    assert js(frame_check)
    theme('parchment', 'dictionary')
    wait("paneTheme('dictionary').theme==='parchment' && lookupCells.get(1).frame.contentWindow.effectivePaneColor()===effectivePaneColor()")
    assert js(frame_check)
    theme('follow', 'dictionary')
    theme('book')
    wait("document.documentElement.dataset.paneFrame==='book'")
    assert js(frame_check)
    js("setLookupPaneView(1,'dictionary');resetLookupGrid()")
    wait("!lookupCells.get(1)?.frame")
    window.open_settings()
    wait("!!document.querySelector('.border-controls')")
    assert not js("!!document.querySelector('.theme-help')")
    assert window.settings['panel_darkness']==73
    js("document.querySelector('.border-controls').closest('details').open=true")
    assert js("getComputedStyle(panel).borderTopWidth==='0px' && parseFloat(getComputedStyle(panel).borderBottomWidth)>0")
    # Even the Book binding belongs to the main pane only.
    avatar = window.avatar.grab().toImage()
    for edge, other in [('Left', 'Right'), ('Right', 'Left')]:
        click = f"""document.querySelector('.frame-sides [aria-label="{edge} border"]').click()"""
        width = f'getComputedStyle(panel).border{edge}Width'
        opposite = f'getComputedStyle(panel).border{other}Width'
        original, fixed = js(width), js(opposite)
        assert original != '0px' and fixed != '0px'
        js(click)
        wait(width+"==='0px'")
        assert js(opposite) == fixed
        assert window.avatar.grab().toImage() == avatar
        js(click)
        wait(width+"==="+json.dumps(original))
        assert js(opposite) == fixed
    js("document.querySelector('.border-controls input[type=number]').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}))")
    assert js("document.querySelector(window.ukijitenMenuStyle.selector)===document.querySelector('.border-controls input[type=number]')")
    assert js("window.ukijitenMenuStyle.rule.includes('font-size:')")
    js("document.querySelector('.border-controls [data-show]').click()")
    wait("document.documentElement.dataset.paneFrame==='none' && getComputedStyle(panel).borderBottomWidth==='0px'")
    theme('midnight')
    wait("document.documentElement.dataset.paneFrame==='midnight'")
    theme('book')
    wait("document.documentElement.dataset.paneFrame==='none' && !document.querySelector('.border-controls [data-show]').checked")
    js("document.querySelector('.border-controls [data-show]').click()")
    wait("document.documentElement.dataset.paneFrame==='book'")
    # Replace a stock Book edge with a local file, hide it, and reset it.
    with patch.object(QFileDialog,'getOpenFileName',return_value=(str(root/'background.gif'),'')), \
            patch.object(ImageEditDialog,'exec',return_value=QDialog.DialogCode.Accepted):
        js("document.querySelector('.frame-images [data-side=left] [data-choose]').click()")
        wait("paneTheme().images.left.path.endsWith('background.gif')")
    assert 'asset' not in window.themes.frame()['images']['left']
    js("document.querySelector('.frame-images [data-side=left] .image-visibility').click()")
    wait("document.querySelector('#window-frame [data-edge=left]').hidden")
    js("document.querySelector('.border-controls [data-default]').click()")
    wait("!!paneTheme().images.left.asset && !document.querySelector('#window-frame [data-edge=left]').hidden")
    window.update_preference('panel_darkness',0)
    theme('parchment')
    wait("paneTheme().theme==='parchment' && getComputedStyle(panel,'::after').opacity==='0'")
    assert window.settings['panel_darkness']==0
    window.update_preference('panel_darkness',73)
    theme('book')
    wait("paneTheme().theme==='book'")
    js('closeSettings()')
    window.bridge.popup_preference('match_pane','true')
    window.hover_position=QPoint(260,180)
    window.show_hover_results('',[('先生','せんせい','["Teacher"]',1,'Example')],'')
    wait_until(lambda:window.popup_ready and window.hover_popup.isVisible())

    def popup(code):
        value=[]
        window.hover_popup.page().runJavaScript(code,value.append)
        wait_until(lambda:bool(value))
        return value[0]

    wait_until(lambda:popup("document.documentElement.dataset.paneFrame==='book'"))
    assert popup("getComputedStyle(document.documentElement).getPropertyValue('--popup-sheet').trim()")==window.themes.frame('dictionary')['tint']
    assert popup("getComputedStyle(document.documentElement).getPropertyValue('--popup-strength').trim()")=='0.73'
    window.hide_hover_popup()

    # This runs against the fixture's database only, never a browser profile.
    export = root/'yomitan-dictionaries-test.json'
    write_collection(export)
    window.open_manager()
    wait("!!document.getElementById('dictionary-import')")
    js("document.getElementById('dictionary-import').click()")
    wait("!!document.getElementById('dictionary-collection')")
    with patch.object(QFileDialog,'getOpenFileName',return_value=(str(export),'')):
        js("document.querySelector('#dictionary-collection [data-choose]').click()")
        wait("document.querySelectorAll('.collection-list input:checked').length===5")
    js('dismissTransientPopups()')
    assert js("!!document.querySelector('#dictionary-collection[open]')")
    js("""document.querySelector('#dictionary-collection [data-none]').click();
          document.querySelector('.collection-list input[value="国語"]').click();
          document.querySelector('#dictionary-collection [data-import]').click()""")
    wait_until(lambda:window.db.execute("SELECT 1 FROM dictionaries WHERE title='国語'").fetchone())
    wait_until(lambda:window.manager.import_thread is None)
    assert not window.db.execute("SELECT 1 FROM dictionaries WHERE title='English'").fetchone()
    js("document.querySelector('#dictionary-collection [data-close]').click();closeSettings()")

    # Pin the right pane only. Its selection must survive a query and leave
    # the shared catalog untouched, including metadata and disabled sources.
    catalog = window.dictionary_catalog()
    assert catalog[0]['title'] == '国語' and not catalog[0]['enabled']
    assert catalog[0]['path'] in window.popup_config.values['disabled_paths']
    assert js("lookupCells.get(0).preset.hidden")
    snapshot = dictionary_snapshot(catalog, window.popup_config.values)
    source = window.db.execute("SELECT path FROM dictionaries WHERE title='国語'").fetchone()[0]
    group = dict(snapshot,catalog=[[path,path==source] for path,_ in snapshot['catalog']])
    window.dictionary_groups.save('Japanese definitions',group)
    window.publish_dictionary_group_state()
    js("resetLookupGrid();document.getElementById('lookup-split').click()")
    js("setLookupPaneView(1,'dictionary')")
    wait("!!lookupCells.get(1)?.preset?.querySelector('option[value=\"Japanese definitions\"]')")
    assert js("""[0,1].every(id=>{
        const cell=lookupCells.get(id), rect=cell.preset.getBoundingClientRect();
        return rect.height > 0 && rect.height<=18 && rect.right<=cell.pick.getBoundingClientRect().left;
    })""")
    assert 'modified' not in js("lookupCells.get(1).preset.textContent")
    if js("CSS.supports('appearance','base-select') && CSS.supports('selector(::picker(select))')"):
        QTest.qWait(270)
        coords = json.loads(js("""(()=>{const r=lookupCells.get(1).preset.getBoundingClientRect();
            return JSON.stringify([Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)])})()"""))
        opened = "lookupCells.get(1).preset.querySelector('select').matches(':open')"
        for _ in range(2):
            QTest.mouseClick(window.web.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(*coords))
            wait(opened)
            js('setWindowActive(true)')
            QTest.qWait(100)
            assert js(opened)
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Escape)
            wait('!'+opened)
    js("""(()=>{
      const select=lookupCells.get(1).preset.querySelector('select');
      select.value='Japanese definitions';select.dispatchEvent(new Event('change'));
    })()""")
    wait_until(lambda:window.settings['lookup_pane_groups'].get('1')=='Japanese definitions')
    wait("lookupCells.get(1).preset.querySelector('span').textContent==='Japanese definitions'")
    js("lookupCells.get(1).input.value='玉ねぎ';submitLookup(1)")
    wait("lookupCells.get(1).output.textContent.includes('野菜')")
    assert '0' not in window.settings['lookup_pane_groups']
    assert window.dictionary_catalog()==catalog

    # The first pane can also be pinned, but never carries that override
    # into a one-pane layout.
    js("""(()=>{
      const select=lookupCells.get(0).preset.querySelector('select');
      select.value='Japanese definitions';select.dispatchEvent(new Event('change'));
    })()""")
    wait_until(lambda:window.settings['lookup_pane_groups'].get('0')=='Japanese definitions')
    js("lookupCells.get(0).input.value='玉ねぎ';submitLookup(0)")
    wait("lookupCells.get(0).output.textContent.includes('野菜')")
    js("closeExtraLookups()")
    wait_until(lambda:not window.settings['lookup_pane_groups'] and not window.pane_presets)
    wait("lookupCells.get(0).preset.hidden")
    assert window.dictionary_catalog()==catalog

    # A browser backup contains an options wrapper, unlike the live extension store.
    from yomitan_profile import PENDING_IMPORT
    export = root/'browser-settings.json'
    profile = {'anki':{'cardFormats':[{'name':'Expression','type':'term','deck':'OCR Test',
        'model':'Test note','fields':{'Word':'{expression}','Sentence':'{sentence}'}}]}}
    export.write_text(json.dumps({'version':1,'options':{'profiles':[{'options':profile}]}}))
    window.open_manager()
    wait("!!document.querySelector('.audio-settings:not([inert]) .audio-import')")
    with patch.object(window.screen_ocr,'yomitan_resources',return_value=root), \
            patch.object(QFileDialog,'getOpenFileName',return_value=(str(export),'')):
        js("document.querySelector('.audio-import').click()")
        wait("document.querySelector('.audio-deck').value==='OCR Test' && document.querySelector('.audio-follow').checked")
    assert js("document.querySelector('.audio-model').value")== 'Test note'
    pending = window.screen_ocr.config.parent/PENDING_IMPORT
    assert pending.is_relative_to(root)
    mapping = json.loads(pending.read_text())['anki']['cardFormats'][0]
    assert mapping['fields']['Sentence']['value']=='{sentence}'
    assert mapping['deck']=='OCR Test'
    js("closeSettings()")
