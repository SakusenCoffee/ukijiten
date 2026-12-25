"""Run these checks inside the isolated Qt floating-window fixture."""
import json
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QFileDialog, QWidget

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
    # A positioned navbar normally paints during layout, which embedded panes
    # skip. Their controls still inherit both initial and live highlight edits.
    js("""window.savedTestLayout = motion.navbar_layout;
        updateNavbarLayout({...motion.navbar_layout,palette:{...motion.navbar_layout.palette,
          bands:[[0,.03,'#506070']],highlight_color:'#6870cf'}});
        setLookupPaneView(1,'settings')""")
    wait("!!lookupCells.get(1).frame?.contentDocument?.querySelector('.settings-section-tabs')")
    frame_check = """(()=>{
      const f=lookupCells.get(1).frame, d=f.contentDocument;
      return getComputedStyle(f).colorScheme===getComputedStyle(d.documentElement).colorScheme &&
        [f,d.documentElement,d.body,d.querySelector('.panel'),d.querySelector('#inline-settings')]
        .every(e=>getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)');
    })()"""
    assert js(frame_check)
    accent = """getComputedStyle(lookupCells.get(1).frame.contentDocument.querySelector('#inline-settings input[role=switch]'))
        .getPropertyValue('--accent').trim()"""
    assert js(accent) == '#6870cf'
    js("updateLookupViews('updateNavbarLayout',window.savedTestLayout);delete window.savedTestLayout")
    assert js(accent) != '#6870cf'
    # A settings pane controls the same animation as the main window.
    js("""(()=>{
        const view=lookupCells.get(1).frame.contentWindow;
        const sel=view.document.querySelector('.animation-controls select');
        sel.value='sakura';sel.dispatchEvent(new view.Event('change'));
    })()""")
    wait("motion.animation.effect==='sakura' && "
         "lookupCells.get(1).frame.contentWindow.lookupPanePreferences().animation.effect==='sakura'")
    assert window.pane_animation.clock.isActive()
    # QWidget.grab() uses software stacking, even when the desktop compositor
    # is drawing the transparent WebEngine surface on top of native siblings.
    for surface in window.web.findChildren(QWidget):
        if surface.inherits('QQuickWidget'):
            assert not surface.testAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
    theme('parchment', 'dictionary')
    wait("paneTheme('dictionary').theme==='parchment' && lookupCells.get(1).frame.contentWindow.effectivePaneColor()===effectivePaneColor()")
    assert js(frame_check)
    # The caption belongs to the whole window. Embedded views follow the
    # selected controls without nesting a second draggable window.
    theme('xp')
    wait("caption.offsetHeight>0 && document.documentElement.dataset.dictionaryTheme==='parchment'")
    assert js("""(()=>{
      const doc=lookupCells.get(1).frame.contentDocument;
      return !doc.getElementById('xp-caption').offsetHeight &&
        doc.documentElement.dataset.paneTheme==='xp' &&
        doc.querySelector('#inline-settings input[role=switch]').offsetWidth===13;
    })()""")
    assert js(frame_check)
    theme('follow', 'dictionary')
    wait("document.documentElement.dataset.dictionaryTheme==='xp'")
    assert js("""(()=>{
      const cell = lookupCells.get(0);
      const tools = cell.root.querySelector('.lookup-pane-actions').getBoundingClientRect();
      return tools.height > 0 && cell.search.getBoundingClientRect().top >= tools.bottom;
    })()""")
    theme('book')
    wait("document.documentElement.dataset.paneFrame==='book'")
    assert js("caption.offsetHeight===0")
    assert js(frame_check)
    js("setLookupPaneView(1,'dictionary');resetLookupGrid()")
    wait("!lookupCells.get(1)?.frame")
    window.open_settings()
    wait("!!document.querySelector('.border-controls')")
    theme('xp')
    wait("caption.offsetHeight>0 && getComputedStyle(panel).borderBottomLeftRadius==='0px'")
    wait("Math.abs(navbar.getBoundingClientRect().bottom-document.getElementById('inline-settings').getBoundingClientRect().top)<1")
    size = window.size()
    js("caption.querySelector('[data-window=maximize]').click()")
    wait_until(window.isMaximized)
    wait("!!caption.querySelector('[data-restore][aria-label=Restore]')")
    js("caption.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))")
    wait_until(lambda:not window.isMaximized())
    wait("!caption.querySelector('[data-restore]')")
    wait_until(lambda:window.size() == size)
    js("caption.querySelector('[data-window=minimize]').click()")
    wait_until(window.isMinimized)
    window.showNormal()
    wait_until(lambda:not window.isMinimized())
    with patch.object(window,'close',return_value=True) as close:
        js("caption.querySelector('[data-window=close]').click()")
        wait_until(lambda:close.called)
        close.assert_called_once()
    theme('book')
    wait("document.documentElement.dataset.paneFrame==='book'")
    assert not js("!!document.querySelector('.theme-help')")
    assert window.settings['panel_darkness']==73
    js("document.querySelector('.border-controls').closest('details').open=true")
    assert js("getComputedStyle(panel).borderTopWidth==='0px' && parseFloat(getComputedStyle(panel).borderBottomWidth)>0")
    assert js("!document.querySelector('.border-controls .pane-corner-controls')")
    js("""(()=>{
        const radius=document.querySelector('[aria-label="dictionary corner radius"]');
        radius.value=37;radius.dispatchEvent(new Event('input'));
    })()""")
    wait("getComputedStyle(panel).borderRadius.includes('37px') && getComputedStyle(panel).borderRadius===getComputedStyle(document.querySelector('#window-frame')).borderRadius")
    js("document.querySelector('.border-controls [data-glow]').click()")
    wait("!!document.querySelector('#frame-glow')")
    js("""(()=>{
        const slider=document.querySelector('.frame-glow-intensity input');
        slider.value=82;slider.dispatchEvent(new Event('input'));slider.dispatchEvent(new Event('change'));
    })()""")
    wait("paneTheme().glow_intensity===82 && getComputedStyle(document.querySelector('#frame-glow'),'::before').borderTopWidth==='0px'")
    for direction in ('outward','both'):
        js(f"""(()=>{{
          const mode=document.querySelector('[data-glow-direction]');
          mode.value='{direction}';mode.dispatchEvent(new Event('change'));
        }})()""")
        wait(f"document.getElementById('frame-glow')?.dataset.direction==='{direction}'")
        assert js("""(()=>{
          const frame=document.getElementById('window-frame').getBoundingClientRect(),rect=panel.getBoundingClientRect();
          return rect.left>4 && frame.top===rect.top && frame.right===rect.right &&
            frame.left===rect.left && frame.bottom===rect.bottom && frame.top===7 &&
            getComputedStyle(document.querySelector('#frame-glow')).pointerEvents==='none';
        })()""")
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
        assert js(f"getComputedStyle(document.querySelector('#frame-glow'),'::before').border{edge}Width==='0px'")
        assert js(opposite) == fixed
        assert window.avatar.grab().toImage() == avatar
        js(click)
        wait(width+"==="+json.dumps(original))
        assert js(opposite) == fixed
    assert js("!window.ukijitenMenuStyle && !document.querySelector('.theme-editor,.theme-layers,.theme-code')")
    js("document.querySelector('.border-controls [data-show]').click()")
    wait("document.documentElement.dataset.paneFrame==='none' && getComputedStyle(panel).borderBottomWidth==='0px'")
    assert js("!document.querySelector('#frame-glow')")
    assert js("!document.documentElement.hasAttribute('data-outer-glow')")
    theme('midnight')
    wait("document.documentElement.dataset.paneFrame==='midnight'")
    theme('book')
    wait("document.documentElement.dataset.paneFrame==='none' && !document.querySelector('.border-controls [data-show]').checked")
    # Effects aren't part of the border, and switching themes leaves them alone.
    assert js("""(()=>{
        const section=document.querySelector('.animation-controls');
        return section.closest('details').dataset.section==='main-themes' &&
          section.nextElementSibling.classList.contains('border-controls') &&
          !!(section.compareDocumentPosition(document.querySelector('.settings-font-grid')) & Node.DOCUMENT_POSITION_FOLLOWING) &&
          section.querySelector('select').value==='sakura' && section.querySelector('[data-side]').checked &&
          section.querySelector('[data-faded]').checked && section.querySelector('select').offsetHeight>0;
    })()""")
    js("document.querySelector('.animation-controls [data-side]').click()")
    wait("!motion.animation.side && document.querySelector('.animation-controls [data-faded]').disabled")
    js("document.querySelector('.animation-controls [data-side]').click()")
    wait("motion.animation.side")
    js("document.querySelector('.animation-controls [data-faded]').click()")
    wait("!motion.animation.except_faded")
    js("""(()=>{
        const opacity=document.querySelector('.animation-controls input[type=range]');
        opacity.value=35;opacity.dispatchEvent(new Event('input'));opacity.dispatchEvent(new Event('change'));
    })()""")
    wait("motion.animation.opacity===35 && document.querySelector('.animation-controls output').textContent==='35%'")
    with patch.object(QFileDialog,'getOpenFileName',return_value=(str(root/'background.gif'),'')):
        js("document.querySelector('[data-animation=image] button').click()")
        wait("motion.animation.effect==='image'")
    assert window.pane_animation.movie and not window.pane_animation.clock.isActive()
    with patch.object(QFileDialog,'getExistingDirectory',return_value=str(root)):
        js("document.querySelector('[data-animation=folder] button').click()")
        wait("motion.animation.effect==='folder' && !document.querySelector('.animation-controls [data-interval]').hidden")
    js("document.querySelector('[data-animation=folder] .image-visibility').click()")
    wait("motion.animation.effect==='off' && !!motion.animation.folder")
    assert not window.pane_animation.isVisible() and window.pane_animation.movie is None
    js("document.querySelector('[data-animation=image] .image-visibility').click()")
    wait("motion.animation.effect==='image'")
    window.reset_appearance()
    wait("motion.animation.effect==='off' && !!motion.animation.image && paneTheme().theme==='main'")
    js("document.querySelector('[data-animation=image] .image-visibility').click()")
    wait("motion.animation.effect==='image'")
    js("document.querySelector('[data-animation=image] .image-remove').click()")
    js("document.querySelector('[data-animation=folder] .image-remove').click()")
    wait("!motion.animation.image && !motion.animation.folder && motion.animation.effect==='off'")
    assert (root/'background.gif').is_file() and not window.pane_animation.rotate.isActive()
    theme('book')
    wait("paneTheme().theme==='book' && document.documentElement.dataset.paneFrame==='none'")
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
    theme('xp','popup')
    wait_until(lambda:popup("document.documentElement.dataset.paneTheme==='xp'"))
    assert popup("document.querySelector('header #close').offsetWidth===21 && document.querySelector('#popup-title').textContent==='UkiYomi'")
    assert js("!caption.offsetHeight && paneTheme('dictionary').theme==='book'")
    theme('follow','popup')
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
    initial_preset = window.dictionary_groups.summary()['selected']
    # Make the fixture's current catalog the baseline for the split-pane
    # test. New imports and earlier edits no longer overwrite it on their own.
    window.dictionary_groups.save(initial_preset,snapshot,overwrite=True)
    window.dictionary_groups.save('Japanese definitions',group)
    window.dictionary_groups.apply(initial_preset,snapshot,window.popup_config)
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
    assert window.settings['lookup_pane_groups']['0'] == initial_preset
    assert js("[0,1].every(id=>[...lookupCells.get(id).preset.querySelectorAll('option')].every(option=>option.value))")
    assert window.dictionary_catalog()==catalog
    window.dictionary_action('toggle',{'id':catalog[0]['id'],'enabled':True})
    wait("lookupCells.get(0).preset.querySelector('span').textContent.endsWith('(unsaved changes)')")
    assert js("lookupCells.get(1).preset.querySelector('span').textContent==='Japanese definitions'")
    assert catalog[0]['id'] in window.pane_presets[0][0]
    assert window.dictionary_groups.load()['groups'][initial_preset] == snapshot
    window.dictionary_action('group_select',initial_preset)
    wait("!lookupCells.get(0).preset.querySelector('span').textContent.includes('(unsaved changes)')")
    window.dictionary_action('group_rename',{'previous':'Japanese definitions','name':'Japanese'})
    wait("lookupCells.get(1).preset.querySelector('span').textContent==='Japanese'")
    assert window.settings['lookup_pane_groups']['1']=='Japanese'
    window.dictionary_action('group_rename',{'previous':'Japanese','name':'Japanese definitions'})
    wait("lookupCells.get(1).preset.querySelector('span').textContent==='Japanese definitions'")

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
    wait("!!document.getElementById('dictionary-audio')")
    js("document.getElementById('dictionary-audio').click()")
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
