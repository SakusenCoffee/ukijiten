"""Run separately with QT_QPA_PLATFORM=offscreen QTWEBENGINE_DISABLE_SANDBOX=1."""
import base64
import json
import os
from pathlib import Path
from PIL import Image
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QInputDialog, QPushButton, QApplication, QWidget, QStyle, QStyleOptionViewItem, QSystemTrayIcon
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QEvent, QPointF, QPoint, QPropertyAnimation
from PySide6.QtCore import QTimer, qInstallMessageHandler
from PySide6.QtGui import QColor, QImage, QEnterEvent
from unittest.mock import patch
from PySide6.QtNetwork import QHostAddress
from PySide6.QtWebSockets import QWebSocketServer
import floating_dictionary as floating
from test_performance import database
import async_lookup
import hover_lookup
import yomitan_goldendict as manager_module
import word_audio

app=QApplication([])
floating.initialize_webengine()
js_errors = []
def check_messages(kind, context, message):
    if context.category == 'js' and 'Uncaught' in message:
        js_errors.append(message)
    if previous_handler:
        previous_handler(kind, context, message)
    else:
        print(message, file=sys.stderr)
previous_handler = qInstallMessageHandler(check_messages)

def wait_until(condition, seconds=10):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
        if condition():return
    raise AssertionError('Timed out')

def js(code):
    result=[]
    window.web.page().runJavaScript(code,lambda value:result.append(value))
    wait_until(lambda:bool(result))
    return result[0]

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    path=root/'test.sqlite3';fixture=database(path)
    fixture.execute("ALTER TABLE dictionaries ADD COLUMN path TEXT DEFAULT 'test.zip'")
    fixture.execute("ALTER TABLE dictionaries ADD COLUMN count INTEGER DEFAULT 1")
    fixture.execute("ALTER TABLE dictionaries ADD COLUMN stamp TEXT")
    fixture.execute("UPDATE dictionaries SET path='dict-' || id || '.zip'")
    fixture.commit();fixture.close()
    manager_module.DB_PATH=path
    manager_module.APP_DIR=root
    migrated=manager_module.connect();migrated.close()
    gif=root/'background.gif';gif.write_bytes(base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'))
    floating.CONFIG_DIR=root
    floating.CONFIG_FILE=root/'settings.json'
    floating.STYLE_FILE=root/'style.css'
    floating.CONFIG_FILE.write_text(json.dumps({'auto_fade':False,'background_image':str(gif),'avatar_folder':str(root),'avatar_seconds':3,'background_folder':str(root)}))
    floating.SOCKET_NAME='yomitan-test-'+str(os.getpid())
    floating.connect=lambda:sqlite3.connect(path)
    # Prevent display-service calls from this isolated headless test.
    floating.FloatingDictionary.apply_background_blur=lambda self:None
    # Use an isolated GSM fixture rather than subscribing to the user's live reading.
    feed_server=QWebSocketServer('GSM fixture',QWebSocketServer.SslMode.NonSecureMode)
    assert feed_server.listen(QHostAddress('127.0.0.1'),0)
    feed_clients=[]
    def feed_connected():
        client=feed_server.nextPendingConnection();feed_clients.append(client)
        client.textMessageReceived.connect(lambda _:client.sendTextMessage(json.dumps({'event':'text_v2_snapshot','lines':[
            {'id':'stats-1','session_id':'test','text':'日本語123！','revision':0,'scene':'Test book'}]})))
    feed_server.newConnection.connect(feed_connected)
    real_anki_feed=floating.AnkiStatsFeed
    floating.AnkiStatsFeed=lambda database,paths,changed,parent:real_anki_feed(database,[],changed,parent)
    real_feed=floating.StatsFeed
    floating.StatsFeed=lambda store,changed,parent,**kwargs:real_feed(store,changed,parent,url=f'ws://127.0.0.1:{feed_server.serverPort()}/ws/texthooker')
    original_lookup=async_lookup.lookup
    async_lookup.lookup=lambda query,cancelled,**kwargs:original_lookup(query,cancelled,path,**kwargs)
    original_hover=hover_lookup.hover_lookup
    hover_lookup.hover_lookup=lambda payload,cancelled,**kwargs:original_hover(payload,cancelled,path,**kwargs)
    # Keep game tests isolated from any local GSM collection.
    game_fixture=patch('capture_games.gsm_directory',return_value=root/'gsm')
    game_fixture.start()
    sources=floating.StatsSettings(root)
    sources.save({'mokuro_browser':{'path':str(root/'mokuro-browser.sqlite3')}})
    with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True):
        window=floating.FloatingDictionary()
    assert window.desktop_support.tray
    assert window.windowType() == Qt.WindowType.Window
    assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert not window.windowIcon().pixmap(32, 32).isNull()
    assert window.tray.icon().cacheKey() == window.windowIcon().cacheKey()
    window.show()
    shortcut_client=None
    try:
        wait_until(lambda:window.page_loaded)
        from anki_review_checks import check_anki_review, check_deck_options, check_review_resume_sync
        check_anki_review(window, js, wait_until)
        check_deck_options(window, js, wait_until)
        check_review_resume_sync(window, js, wait_until)
        # Run the same preload code against the helper's per-glyph DOM.
        preload = Path(__file__).resolve().parents[1].joinpath('overlay_gamepad.js').read_text()
        overlay_checks = Path(__file__).with_name('overlay_interactions.js').read_text()
        result = js("(()=>{const module={};\n"+preload+"\n"+overlay_checks+"\n})()")
        assert result=='ok', result
        assert js("(()=>{const module={};\n"+preload+r"""
            const d=document.implementation.createHTMLDocument();
            for (const text of ['昨日は雨。','今日は猫を見た！？明日も晴れ。']) {
                const block=d.createElement('div');
                block.className='text-block-container';
                d.body.append(block);
                for (const ch of text) {
                    const glyph=d.createElement('span');
                    glyph.className='text-box';
                    glyph.dataset.lineIndex='0';
                    glyph.textContent=ch;
                    block.append(glyph);
                }
            }
            const original=d.body.innerHTML;
            for (let i=0; i<2; ++i) {
                module.exports.separateSentences(d,'。！？');
                if (d.body.textContent!=='昨日は雨。\n今日は猫を見た！？\n明日も晴れ。') return false;
            }
            module.exports.separateSentences(d,'');
            return original===d.body.innerHTML;
        })()""")
        assert js("getComputedStyle(document.getElementById('clear-query')).display")=='none'
        assert js("getComputedStyle(document.getElementById('secondary-clear')).display")=='none'
        assert js("""[...lookupCells.values()].every(cell =>
            cell.input.placeholder==='/word for definition search')""")
        assert js("!!document.getElementById('toolbar-tools-toggle')")
        js("document.getElementById('toolbar-tools-toggle').click()")
        assert js("tools.matches(':popover-open')")
        assert js("document.getElementById('lookup-split').parentElement.classList.contains('toolbar-right')")
        js("document.getElementById('navbar-hide').click();document.getElementById('navbar-hide').click()")
        assert js("tools.matches(':popover-open')")
        js("moveNavbar(0,true)")
        assert js("tools.matches(':popover-open')")
        js("dismissNavbarTools();moveNavbar(1,true);document.getElementById('toolbar-tools-toggle').click()")
        assert js("getComputedStyle(document.getElementById('toolbar-tool-items')).visibility")=='visible'
        assert js("document.getElementById('reading-stats-button').parentElement.classList.contains('toolbar-left')")
        assert js("document.getElementById('dictionaries').parentElement.classList.contains('toolbar-right')")
        assert js("!!document.querySelector('#pin svg') && !pin.classList.contains('active')")
        js('updateKeepAbove(true)');pinned_transform=js("getComputedStyle(pin.querySelector('svg')).transform")
        js('updateKeepAbove(false)');assert js("getComputedStyle(pin.querySelector('svg')).transform")!=pinned_transform
        assert js("getComputedStyle(pin).backgroundColor")=='rgba(0, 0, 0, 0)'
        assert js("""(()=>{const toggle=document.getElementById('avatar-toggle');
            return !toggle.classList.contains('navbar-highlighted') ||
                toggle.dataset.highlightStyle==='border' && getComputedStyle(toggle).boxShadow!=='none';
        })()""")
        assert not js("document.querySelector('.navbar-tool-caption')")
        assert js("document.getElementById('pane-stay-visible').getAttribute('aria-pressed')")=='true'
        js("document.getElementById('pane-stay-visible').click()")
        wait_until(lambda:window.settings['auto_fade'])
        assert floating.load_settings()['auto_fade']
        js("document.getElementById('pane-stay-visible').click()")
        wait_until(lambda:not window.settings['auto_fade'])
        assert not floating.load_settings()['auto_fade']
        js('panelHovered=false;nativePanelHovered=false;imageHovered=false;setWindowActive(false);scheduleFade()')
        QTest.qWait(1200)
        assert js("!panel.classList.contains('faded')") and window.panel_visible
        js('setWindowActive(true)')
        js("document.getElementById('lookup-split').click()")
        wait_until(lambda:window.settings['lookup_split'])
        js("setQuery('先生');app.search(query.value);secondaryQuery.value='先制';secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        wait_until(lambda:js("document.querySelector('#results .entry h3')?.textContent==='先生' && document.querySelector('#secondary-results .entry h3')?.textContent==='先制'"))
        assert window.query=='先生' and window.secondary_query=='先制'
        assert js("""(() => {
            const group = document.querySelector('#results .dictionary[open]');
            const entries = [...group.querySelectorAll('.entry')].slice(0,2);
            applyEntryPosition({entry_position_horizontal: 20});
            const widths = entries.map(e => e.getBoundingClientRect().width);
            const starts = entries.map(e => e.querySelector('h3').getBoundingClientRect().left);
            applyEntryPosition(motion);
            return widths.length === 2 && widths[0] === widths[1] && starts[0] === starts[1];
        })()""")
        divider_center=json.loads(js("(()=>{const r=document.getElementById('lookup-divider').getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+30]);})()"))
        QTest.mousePress(window.web.focusProxy(),Qt.MouseButton.LeftButton,pos=QPoint(round(divider_center[0]),round(divider_center[1])))
        QTest.mouseMove(window.web.focusProxy(),QPoint(round(divider_center[0]-50),round(divider_center[1])))
        QTest.mouseRelease(window.web.focusProxy(),Qt.MouseButton.LeftButton,pos=QPoint(round(divider_center[0]-50),round(divider_center[1])))
        wait_until(lambda:window.settings['lookup_column_weights'][0]<.48)
        assert floating.load_settings()['lookup_column_weights']==window.settings['lookup_column_weights']
        js("divider.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))")
        wait_until(lambda:window.settings['lookup_column_weights'][0]==.5)

        js("secondaryQuery.dispatchEvent(new CompositionEvent('compositionstart'));secondaryQuery.value='せ';secondaryQuery.dispatchEvent(new InputEvent('input',{isComposing:true}))")
        QTest.qWait(250)
        assert window.secondary_query=='先制'
        js("secondaryQuery.value='せんせい';secondaryQuery.dispatchEvent(new CompositionEvent('compositionend'))")
        wait_until(lambda:window.secondary_query=='せんせい')
        js("secondaryQuery.value='先?';secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        QTest.qWait(250)
        assert window.secondary_query=='せんせい'
        js("secondaryQuery.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
        wait_until(lambda:window.secondary_query=='先?')
        assert window.query=='先生'
        js("secondaryQuery.value='先制';secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        wait_until(lambda:window.secondary_query=='先制' and window.secondary_worker.pending is None)

        # Repeated splits add panes without replacing old searches.
        assert js("getComputedStyle(document.getElementById('lookup-split')).backgroundColor")=='rgba(0, 0, 0, 0)'
        js("for(let i=0;i<9;i++)document.getElementById('lookup-split').click()")
        wait_until(lambda:len(window.settings['lookup_grid'][0])==11)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==11
        assert js("motion.lookup_grid[0].filter(id=>lookupCells.get(id).input.value==='先制').join(',')")=='1'
        assert js("lookupCells.get(1).position")=='1x11'
        wait_until(lambda:window.settings['lookup_slot_queries'].get('1x11')=='先制')
        assert '1x2' not in window.settings['lookup_slot_queries']
        js("const third=lookupCells.get(2).input;third.value='先';third.dispatchEvent(new Event('input',{bubbles:true}))")
        wait_until(lambda:js("lookupCells.get(2).output.querySelector('.entry h3')?.textContent==='先'"))
        assert window.extra_queries[2]=='先' and window.query=='先生' and window.secondary_query=='先制'
        assert {row['query'] for row in window.search_history.entries()} >= {'先生','先制','先'}
        js("lookupCells.get(2).root.querySelector('.search-icon').click()")
        wait_until(lambda:js("document.querySelectorAll('.search-history-entry').length>=3"))
        assert js("(()=>{const cell=lookupCells.get(2),history=document.querySelector('.search-history-popup'),h=history.getBoundingClientRect(),r=cell.output.getBoundingClientRect(),c=cell.content.getBoundingClientRect();return history.parentElement===cell.content&&Math.abs(h.top-c.top)<1&&Math.abs(h.bottom-c.bottom)<1&&h.right<=r.left;})()")
        assert js("getComputedStyle(document.querySelector('.search-history-list')).overflowY")=='auto'
        js("window.dispatchEvent(new Event('resize'))")
        assert js("!!document.querySelector('.search-history-popup')")
        assert js("document.querySelector('.search-history-sort').textContent")=='↓ Newest first'
        js("document.querySelector('.search-history-sort').click()")
        wait_until(lambda:js("document.querySelector('.search-history-sort').textContent==='↑ Oldest first'"))
        js("[...document.querySelectorAll('.search-history-entry')].find(row=>row.querySelector('.search-history-headword').textContent==='先生').click()")
        wait_until(lambda:window.extra_queries[2]=='先生')
        assert not js("!!document.querySelector('.search-history-popup')")
        assert js("lookupCells.get(2).input.value")=='先生'
        js("lookupCells.get(2).root.querySelector('.search-icon').click()")
        wait_until(lambda:js("!!document.querySelector('.search-history-popup')"))
        js("lookupCells.get(2).input.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))")
        assert not js("!!document.querySelector('.search-history-popup')")
        js("lookupCells.get(2).input.value='先';submitLookup(2)")
        wait_until(lambda:window.extra_queries[2]=='先')
        assert window.extra_workers[2].executor is window.secondary_worker.executor
        js("document.getElementById('lookup-add-row').click();document.getElementById('lookup-add-row').click()")
        wait_until(lambda:len(window.settings['lookup_grid'])==3)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==13
        assert js("lookupCells.get(2).input.value")=='先'
        assert floating.load_settings()['lookup_grid']==window.settings['lookup_grid']
        js("resetLookupGrid();for(let i=0;i<4;i++)document.getElementById('lookup-split').click();document.getElementById('lookup-add-row').click()")
        wait_until(lambda:len(window.settings['lookup_grid'])==2 and len(window.settings['lookup_grid'][0])==5)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==6
        js("document.getElementById('lookup-add-row').click()")
        wait_until(lambda:len(window.settings['lookup_grid'])==3)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==7
        old_row_weight=window.settings['lookup_row_weights'][0]
        js("document.querySelector('.lookup-grid-divider[data-axis=row]').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))")
        wait_until(lambda:window.settings['lookup_row_weights'][0]>old_row_weight)
        assert floating.load_settings()['lookup_row_weights']==window.settings['lookup_row_weights']
        js("document.getElementById('lookup-split').click()")
        wait_until(lambda:len(window.settings['lookup_grid'][0])==6)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==8
        QTest.qWait(100);window.web.grab().save('/tmp/ukijiten-lookup-grid.png')
        js("resetLookupGrid();for(let i=0;i<10;i++)document.getElementById('lookup-add-row').click()")
        wait_until(lambda:len(window.settings['lookup_grid'])==11)
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==11
        js("resetLookupGrid();document.getElementById('lookup-split').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,1]])

        # The handle swaps complete panes and persists the primary pane's new position.
        assert not js("lookupArea.textContent.includes('Type a word to look it up')")
        assert js("[lookupCells.get(0).pick, lookupCells.get(0).handle].every(button=>button.offsetWidth===14)")
        source, target = json.loads(js("""JSON.stringify([
            lookupCells.get(0).handle, lookupCells.get(1).root
        ].map(node=>{const r=node.getBoundingClientRect();return [Math.round(r.left+r.width/2),Math.round(r.top+r.height/2)];}))"""))
        web_input = window.web.focusProxy()
        QTest.mouseClick(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*source))
        assert js("JSON.stringify(motion.lookup_grid)")=='[[0,1]]'
        QTest.mousePress(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*source))
        intermediate = (source[0] + 16, source[1] + 12)
        QTest.mouseMove(web_input, QPoint(*intermediate))
        wait_until(lambda:js("lookupCells.get(0).root.style.translate === '16px 12px'"))
        QTest.mouseMove(web_input, QPoint(*target))
        wait_until(lambda:js("lookupCells.get(1).root.classList.contains('lookup-swap-target')"))
        QTest.mouseRelease(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*target))
        wait_until(lambda:window.settings['lookup_grid']==[[1,0]])
        assert floating.load_settings()['lookup_grid']==[[1,0]]
        assert js("lookupCells.get(0).position==='1x2'&&query.value==='先生'&&secondaryQuery.value==='先制'")
        assert not js("document.querySelector('.lookup-swap-target,.lookup-pane-dragging,.lookup-drag-active')")
        js("document.getElementById('lookup-add-row').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[1,0],[1,2]])
        assert js("""(() => {
            const [left, top, bottom]=[1,0,2].map(id=>lookupCells.get(id).root.getBoundingClientRect());
            return left.top===top.top&&left.bottom===bottom.bottom&&top.left===bottom.left&&top.bottom<bottom.top;
        })()""")
        js("document.getElementById('lookup-close-extras').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0]])
        assert floating.load_settings()['lookup_grid']==[[0]]
        assert js("query.value")=='先制'
        assert js("lookupCells.get(0).handle.getClientRects().length") == 0
        assert js("document.getElementById('lookup-close-extras').hidden")
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==1
        js("document.getElementById('lookup-split').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,1]])
        assert js("document.querySelectorAll('.lookup-pane:not([hidden])').length")==2
        assert js("secondaryQuery.value")=='先生'
        js("lookupCells.get(1).root.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));document.getElementById('lookup-add-row').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,1],[0,2]])
        js("lookupCells.get(1).root.querySelector('.lookup-pane-close').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,2]])
        js("activateLookupCell(0);document.getElementById('lookup-add-row').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,2],[3,2]])
        js("lookupCells.get(2).root.querySelector('.lookup-pane-close').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0],[3]])
        js("lookupCells.get(3).root.querySelector('.lookup-pane-close').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0]])
        assert js("!document.querySelector('.lookup-empty-slot') && query.value==='先制'")
        js("resetLookupGrid()")
        js("document.getElementById('lookup-split').click();query.value='先生';app.search(query.value);secondaryQuery.value='先制';secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        wait_until(lambda:window.settings['lookup_grid']==[[0,1]] and window.secondary_query=='先制')
        wait_until(lambda:js("results.querySelector('.entry h3')?.textContent==='先生'"))
        assert not js("lookupArea.querySelector('.dictionary-nav-wrap')")

        assert js("document.getElementById('secondary-lookup').getBoundingClientRect().x > document.getElementById('primary-lookup').getBoundingClientRect().x")
        QTest.qWait(200)
        window.web.grab().save('/tmp/ukijiten-split-lookups.png')
        js("secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        js("document.getElementById('navbar-hide').click()")
        wait_until(lambda:window.settings['navbar_auto_hide'])
        assert floating.load_settings()['navbar_auto_hide'] and floating.load_settings()['lookup_split']
        search_y=js("document.querySelector('.searchbar').getBoundingClientRect().y")
        js("navbar.dispatchEvent(new PointerEvent('pointerleave'))")
        QTest.qWait(400)
        assert not js("panel.classList.contains('navbar-hidden')")
        js("navbar.dispatchEvent(new PointerEvent('pointerenter'))")
        QTest.qWait(500)
        assert not js("panel.classList.contains('navbar-hidden')")
        js("navbar.dispatchEvent(new PointerEvent('pointerleave'))")
        wait_until(lambda:js("panel.classList.contains('navbar-hidden')"),seconds=2)
        wait_until(lambda:js("getComputedStyle(navbar).opacity")=='0')
        assert js("getComputedStyle(navbar).display")!='none'
        hidden_search_y=js("document.querySelector('.searchbar').getBoundingClientRect().y")
        assert hidden_search_y<search_y-5
        # Crossing the lower search field must not reveal navigation.
        js("panel.dispatchEvent(new PointerEvent('pointermove',{clientY:document.querySelector('.searchbar').getBoundingClientRect().bottom,pointerType:'mouse',bubbles:true}));panel.dispatchEvent(new PointerEvent('pointermove',{clientY:panel.getBoundingClientRect().top+navbarRevealStart+2,pointerType:'mouse',bubbles:true}))")
        QTest.qWait(200)
        assert js("getComputedStyle(navbar).opacity")=='0'
        # Reveal begins near the magnifier's ink, below the search field's top edge.
        assert js("panel.getBoundingClientRect().top+navbarRevealStart>document.querySelector('.searchbar').getBoundingClientRect().top+5")
        # One crossing starts the whole reveal, even if the pointer then stops.
        js("panel.dispatchEvent(new PointerEvent('pointermove',{clientY:panel.getBoundingClientRect().top+navbarRevealStart-1,pointerType:'mouse',bubbles:true}))")
        wait_until(lambda:js("getComputedStyle(navbar).opacity")=='1')
        assert abs(js("document.querySelector('.searchbar').getBoundingClientRect().y")-search_y)<1
        # Move down onto the projector without relying on a native hover-entry event.
        js("(()=>{const r=document.getElementById('toolbar-tools-toggle').getBoundingClientRect();panel.dispatchEvent(new PointerEvent('pointermove',{clientX:r.left+r.width/2,clientY:r.top+r.height/2,pointerType:'mouse',bubbles:true}));})()")
        QTest.qWait(900)
        assert js("getComputedStyle(navbar).opacity")=='1'
        # A layout-generated leave while still over a control must not hide it.
        js("(()=>{const r=document.getElementById('toolbar-tools-toggle').getBoundingClientRect();navbar.dispatchEvent(new PointerEvent('pointerleave',{clientX:r.left+r.width/2,clientY:r.top+r.height/2,pointerType:'mouse'}));})()")
        QTest.qWait(900)
        assert js("getComputedStyle(navbar).opacity")=='1'
        js("panel.dispatchEvent(new PointerEvent('pointermove',{clientY:document.querySelector('.searchbar').getBoundingClientRect().bottom,pointerType:'mouse',bubbles:true}))")
        QTest.qWait(400)
        assert js("getComputedStyle(navbar).opacity")=='1'
        wait_until(lambda:js("getComputedStyle(navbar).opacity")=='0')
        js("document.getElementById('navbar-hide').click();resetLookupGrid();setWindowActive(false)")
        wait_until(lambda:not window.settings['lookup_split'] and not window.settings['navbar_auto_hide'])
        assert js("document.getElementById('secondary-lookup').hidden")
        js("setWindowActive(true);setQuery('');app.search('')")
        initial_button_color=js("getComputedStyle(document.documentElement).getPropertyValue('--settings-button-bg')")
        js("applyPanelColor('#e5eecc')")
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--settings-button-bg')")!=initial_button_color
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--settings-button-text')").strip()=='#101719'
        js('applyPanelColor(motion.panel_color)')

        wait_until(lambda:js("!!document.getElementById('pane-background')?.complete"))
        wait_until(lambda:window.stats_store.summary()['total']==3)
        js("document.getElementById('reading-stats-button').click()")
        wait_until(lambda:js("!!document.getElementById('reading-stats')"))
        assert js("document.querySelector('.profile-metric strong').textContent")=='3'
        assert js("getComputedStyle(document.getElementById('inline-settings')).position")=='absolute'
        assert js("document.querySelectorAll('.stats-heatmap i').length")>=365
        feed_clients[0].sendTextMessage(json.dumps({'event':'text_v2_update','data':{'id':'stats-1','session_id':'test','text':'日本語を読む123','revision':1,'scene':'Test book'}}))
        wait_until(lambda:js("document.querySelector('.profile-metric strong').textContent==='6'"))
        # Full history expands saved text, multi-selects lines and deletes only
        # after confirmation through the actual bridge, without feed replay.
        window.stats_store.record('history-ui:1','先生です','History fixture','2026-11-18T12:00:00-06:00')
        window.stats_store.record('history-ui:2','明日です','History fixture','2026-11-18T12:00:20-06:00')
        window.refresh_reading_stats();wait_until(lambda:js("document.querySelector('.profile-metric strong').textContent==='14'"))
        js("document.getElementById('stats-history').click()")
        wait_until(lambda:js("!!document.getElementById('history-source')"))
        wait_until(lambda:js("[...document.querySelectorAll('#history-source option')].some(option=>option.value==='History fixture')"))
        js("document.getElementById('history-source').value='History fixture';document.getElementById('history-source').dispatchEvent(new Event('change'))")
        wait_until(lambda:js("document.querySelectorAll('.history-group').length===1&&document.getElementById('history-summary').textContent.startsWith('2 records')"))
        js("document.querySelector('.history-group>summary').click()")
        wait_until(lambda:js("document.querySelectorAll('.history-group .history-entry').length===2"))
        js("document.querySelector('.history-group .history-entry>summary').click()")
        wait_until(lambda:js("document.querySelector('.history-saved-text')?.textContent==='明日です'"))
        js("document.querySelector('.history-group .history-entry>summary').click()")
        wait_until(lambda:js("!document.querySelector('.history-saved-text')"))
        js("document.querySelector('.history-group .history-entry>summary').click()")
        wait_until(lambda:js("document.querySelector('.history-saved-text')?.textContent==='明日です'"))
        window.web.grab().save('/tmp/ukijiten-reading-history.png')
        js("document.querySelectorAll('.history-group .history-entry>summary input').forEach(input=>input.click());window.originalConfirm=window.confirm;window.confirm=()=>false;document.getElementById('history-delete').click()")
        assert window.stats_store.db.execute("SELECT COUNT(*) FROM readings WHERE source='History fixture'").fetchone()[0]==2
        js("window.confirm=()=>true;document.getElementById('history-delete').click()")
        wait_until(lambda:window.stats_store.db.execute("SELECT COUNT(*) FROM readings WHERE source='History fixture'").fetchone()[0]==0)
        wait_until(lambda:js("document.querySelector('#history-results .stats-empty')?.textContent==='No reading records.'"))
        assert not window.stats_store.record('history-ui:1','先生です','History fixture',revision=50)
        js("window.confirm=window.originalConfirm;document.getElementById('history-back').click()")
        wait_until(lambda:js("document.querySelector('.profile-metric strong')?.textContent==='6'"))
        js("document.getElementById('stats-history').click();returnToLookup()")
        assert js("readingStats===null && readingHistoryState===null && ankiInsightsData===null")
        window.refresh_reading_stats()
        assert js("readingStats===null")
        js("document.getElementById('reading-stats-button').click()")
        wait_until(lambda:js("document.querySelector('.profile-metric strong')?.textContent==='6'"))
        # Refresh includes a responsive label and uses the actual bridge and worker.
        assert js("!!document.querySelector('#stats-refresh svg')")
        assert js("document.getElementById('stats-refresh').textContent.trim()") == 'Refresh'
        original_refresh=floating.refresh_configured
        floating.refresh_configured=lambda *args:'Anki updated · Mokuro WebDAV updated'
        # Qt can dispatch both the start and the completion before the next
        # poll. Observe submission to the real worker and its finished state.
        pool=window.stats_import_pool
        with patch.object(pool,'submit',wraps=pool.submit) as submit:
            js("document.getElementById('stats-refresh').click()")
            wait_until(lambda:submit.called and window.stats_refresh_future is None)
        wait_until(lambda:js("document.querySelector('.stats-import-notice')?.textContent.includes('Mokuro WebDAV updated')"))
        assert not js("document.getElementById('stats-refresh').disabled")
        assert not js("!!document.querySelector('.stats-heading h2')")
        assert window.stats_notice_timer.isActive()
        window.stats_notice_timer.start(50)
        wait_until(lambda:not window.stats_refresh_notice)
        wait_until(lambda:not js("!!document.querySelector('.stats-import-notice')"))
        window.stats_notice_timer.setInterval(5000)
        floating.refresh_configured=original_refresh
        # Source settings stay editable during background updates and save through Qt.
        js("document.getElementById('stats-settings').click()")
        assert js("!document.querySelector('.stats-options-save') && document.querySelectorAll('#stats-source-picker [data-add-source]').length===16")
        assert js("[...document.querySelectorAll('[data-add-source]')].every(item=>item.firstElementChild.matches('.stats-service-icon'))")
        assert js("document.querySelectorAll('.stats-source-setting').length<9 && !document.querySelector('[data-source=anilist]')")
        js("document.querySelector('#stats-source-picker summary').click()")
        assert js("document.querySelector('#stats-source-picker').open")
        from stats_import_checks import check_anime_imports
        check_anime_imports(window, js, wait_until, root, floating)
        js("document.querySelector('[data-add-source=mokuro]').click();document.querySelector('[data-source=mokuro]').open=false")
        assert js("[...document.querySelectorAll('.stats-source-setting')].every(card=>!card.open)")
        assert js("[...document.querySelectorAll('.stats-source-setting > summary input')].every(toggle=>toggle.getBoundingClientRect().width>0)")
        original_capture=window.source_settings.values['gsm']['enabled']
        js("document.querySelector('[data-source=gsm] > summary input').click()")
        assert not js("document.querySelector('[data-source=gsm]').open")
        assert js("statsSettingsDraft.gsm.enabled")!=original_capture
        js("document.querySelector('[data-source=gsm] > summary input').click();document.querySelector('[data-source=gsm] > summary').click()")
        assert js("document.querySelector('[data-source=gsm]').open && document.querySelector('[data-source=gsm] .stats-source-setup').getBoundingClientRect().height>0")
        from mokuro_cloud import connection_update
        cloudconf=root/'mokuro-cloud.conf';cloudconf.write_text('[mokuro_google_drive]\ntype=drive\ntoken={"access_token":"test"}\n')
        connection_update(root,'google_drive',state='connected',account='reader@example.org')
        window.refresh_reading_stats()
        wait_until(lambda:js("document.querySelector('[data-cloud-account=google_drive]').textContent.includes('reader@example.org')"))
        assert js("document.querySelector('[data-cloud-status=google_drive]').textContent")=='Connected'
        assert not js("document.querySelector('[data-cloud-disconnect=google_drive]').hidden")
        js("document.querySelector('[data-cloud-disconnect=google_drive]').click()")
        wait_until(lambda:js("document.querySelector('[data-cloud-status=google_drive]').textContent==='Not connected'"))
        assert 'access_token' not in cloudconf.read_text()
        # Simulate a saved account in the test profile. Autosave refreshes the
        # status from that profile, including between WebEngine callbacks.
        cloudconf.write_text('[mokuro_onedrive]\ntype=onedrive\ntoken={"refresh_token":"fixture"}\n')
        connection_update(root,'onedrive',state='needs_auth')
        window.refresh_reading_stats()
        wait_until(lambda:js("readingStats.cloud_connections.onedrive.state==='needs_auth'"))
        assert js("document.querySelector('[data-cloud-status=onedrive]').hidden")
        js("document.querySelector('[data-provider=onedrive] > summary input').click()")
        wait_until(lambda:window.source_settings.values['mokuro']['onedrive']['enabled'])
        wait_until(lambda:js("readingStats.source_settings.mokuro.onedrive.enabled"))
        assert js("!document.querySelector('[data-cloud-status=onedrive]').hidden && document.querySelector('[data-cloud-status=onedrive]').textContent==='Sign-in required'")
        connection_update(root,'onedrive',state='error')
        window.refresh_reading_stats()
        wait_until(lambda:js("document.querySelector('[data-cloud-status=onedrive]').textContent==='Could not refresh'"))
        js("document.querySelector('[data-provider=onedrive] > summary input').click()")
        wait_until(lambda:not window.source_settings.values['mokuro']['onedrive']['enabled'])
        assert js("document.querySelector('[data-cloud-status=onedrive]').hidden && !document.querySelector('[data-cloud-status=onedrive]').textContent")
        js("document.querySelector('[data-cloud-disconnect=onedrive]').click()")
        wait_until(lambda:js("document.querySelector('[data-cloud-status=onedrive]').textContent==='Not connected'"))
        js("document.querySelector('[data-source=mokuro] > summary input').click()")
        wait_until(lambda:not window.source_settings.values['mokuro']['enabled'])
        original_decks=floating.available_decks
        floating.available_decks=lambda config:['Book','Book::Subdeck']
        js("document.querySelector('[data-add-source=anki]').click();document.querySelector('[data-source=anki] input[role=switch]').click();document.getElementById('stats-load-decks').click()")
        wait_until(lambda:js("document.querySelectorAll('#stats-deck-list label').length===2"))
        js("document.querySelector('#stats-deck-list input').click()")
        assert js("statsSettingsDraft.anki.decks.includes('Book')")
        js("document.querySelector('[data-source=anki] input[role=switch]').click()")
        floating.available_decks=original_decks
        window.resize(510,750);app.processEvents()
        assert js("document.getElementById('reading-stats').scrollWidth<=document.getElementById('inline-settings').clientWidth")
        window.web.grab().save('/tmp/floating-stats-source-settings.png')
        assert js("document.querySelector('[data-source=gsm] input[type=text]').value").endswith('/ws/texthooker')
        js("document.querySelector('[data-source=gsm] input[type=text]').value='ws://localhost:55123/ws/texthooker';document.querySelector('[data-source=gsm] input[type=text]').dispatchEvent(new Event('input'))")
        window.refresh_reading_stats();app.processEvents()
        assert js("document.querySelector('[data-source=gsm] input[type=text]').value").startswith('ws://localhost:55123')
        # Saving a disabled source must retain existing ledger entries.
        js("document.querySelector('[data-add-source=files]').click();document.querySelector('[data-source=files] input[role=switch]').click()")
        wait_until(lambda:not window.source_settings.values['files']['enabled'])
        assert js("!!document.getElementById('stats-connections')")
        js("document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
        wait_until(lambda:js("!!document.getElementById('stats-settings')"))
        assert not js("document.getElementById('stats-add').disabled")
        assert not js("!!document.querySelector('[data-source=manual]')")
        js("document.getElementById('stats-settings').click();document.querySelector('[data-add-source=files]').click();document.querySelector('[data-source=files] input[role=switch]').click();document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
        wait_until(lambda:window.source_settings.values['files']['enabled'])
        wait_until(lambda:js("!!document.getElementById('stats-settings')"))
        window.resize(1500,920);app.processEvents();pump_deadline=time.monotonic()+.3
        while time.monotonic()<pump_deadline:app.processEvents();time.sleep(.01)
        window.web.grab().save('/tmp/floating-reading-stats-desktop.png')
        window.resize(510,750);app.processEvents();pump_deadline=time.monotonic()+.3
        while time.monotonic()<pump_deadline:app.processEvents();time.sleep(.01)
        assert js("document.getElementById('reading-stats').scrollWidth<=document.getElementById('inline-settings').clientWidth")
        assert js("(()=>{const buttons=['stats-refresh','stats-settings','stats-add'].map(id=>document.getElementById(id).getBoundingClientRect());const area=document.getElementById('inline-settings').getBoundingClientRect();return buttons.every(r=>r.width>0&&r.right<=area.right)&&buttons[0].right<=buttons[1].left&&buttons[1].right<=buttons[2].left;})()")
        window.web.grab().save('/tmp/floating-reading-stats-phone.png')
        assert not js("!!document.getElementById('stats-import')")
        assert not js("!!document.getElementById('stats-capture')")
        assert js("document.querySelector('.stats-card-streak span').textContent")=='Streak'
        assert js("(()=>{const c=document.querySelector('.profile-metric').getBoundingClientRect(),t=document.querySelector('.stats-card-total').getBoundingClientRect();return Math.abs(c.x-t.x)<2 && t.y>c.y;})()")
        js("document.getElementById('stats-settings').click();document.querySelector('[data-source=gsm] input[role=switch]').click();document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
        wait_until(lambda:not window.stats_store.preference('capture',True))
        assert window.stats_feed.status=='Paused'
        history=root/'history.csv'
        history.write_text('Date,Log Name,Language,Characters,Duration\n2026-11-01,Imported book,Japanese,100,5\n')
        original_picker=floating.QFileDialog.getOpenFileNames
        floating.QFileDialog.getOpenFileNames=lambda *args:([str(history)],'')
        js("document.getElementById('stats-settings').click();document.querySelector('[data-add-source=files]').click()")
        wait_until(lambda:js("!!document.querySelector('#stats-source-import:enabled')"))
        with patch.object(pool,'submit',wraps=pool.submit) as submit:
            js("document.querySelector('.stats-track-files input').click();document.getElementById('stats-source-import').click()")
            wait_until(lambda:submit.called and window.stats_import_future is None)
        wait_until(lambda:js("readingStats.total===106"))
        wait_until(lambda:str(history) in window.source_settings.values['files']['paths'])
        js("document.querySelector('.stats-top button').click()")
        wait_until(lambda:js("document.querySelector('.profile-metric strong').textContent==='106'"))
        assert window.stats_store.summary()['seconds']==300
        assert 'Imported 1 record' in js("document.querySelector('.stats-import-notice').textContent")
        floating.QFileDialog.getOpenFileNames=original_picker
        js("document.getElementById('stats-settings').click()")
        assert js("document.querySelector('[data-asset-source=files]').textContent.includes('history.csv')")
        assert not js("document.querySelector('.stats-source-settings').textContent.includes('Mangaseedbox')")
        js("document.querySelector('[data-add-source=webdav]').click()")
        assert js("document.querySelectorAll('[data-source=mokuro] details.mokuro-provider').length")==5
        js("document.querySelector('[data-source=mokuro] input[role=switch]').click();document.querySelector('[data-provider=webdav]').open=true")
        assert js("document.querySelector('[data-provider=webdav]').textContent.includes('WebDAV URL')")
        js("document.querySelector('[data-source=mokuro]').open=true")
        # WebDAV can save its own connection, retaining the open cards and
        # leaving unrelated edits in this form unsaved.
        saved_gsm_url=window.source_settings.values['gsm']['url']
        with patch.object(floating,'fetch_webdav',return_value={'volumes':{}}) as fetch:
            js("Object.assign(statsSettingsDraft.mokuro.webdav,{webdav_server_url:'https://reader.example',webdav_username:'reader',webdav_password:'draft-only'});renderStatsSourceSettings()")
            assert js("document.querySelector('[data-provider=webdav] input[type=password]').value")=='draft-only'
            js("document.getElementById('stats-webdav-check').click()")
            wait_until(lambda:js("document.getElementById('stats-webdav-status').textContent.includes('Connected')"))
            assert fetch.call_args.args[0]['webdav_password']=='draft-only'
            assert not window.source_settings.values['mokuro']['webdav'].get('webdav_password')
        js("statsSettingsDraft.gsm.url='ws://unsaved.example:55000/ws/texthooker';const dav=document.querySelector('[data-provider=webdav]');const fields=dav.querySelectorAll('.stats-source-field input');for(const [index,value] of [[0,'https://reader.example'],[1,'reader'],[2,'first-password']]){fields[index].value=value;fields[index].dispatchEvent(new Event('input'));}document.getElementById('stats-webdav-save').click()")
        wait_until(lambda:window.source_settings.values['mokuro']['webdav']['webdav_password']=='first-password')
        wait_until(lambda:js("document.getElementById('stats-webdav-status').textContent.includes('Connection saved')"))
        assert window.source_settings.values['gsm']['url']==saved_gsm_url
        assert js("statsSettingsDraft.gsm.url")=='ws://unsaved.example:55000/ws/texthooker'
        assert js("document.querySelector('[data-source=mokuro]').open && document.querySelector('[data-provider=webdav]').open")
        assert js("document.getElementById('stats-webdav-save').textContent")=='Update connection'
        js("const password=document.querySelector('[data-provider=webdav] input[type=password]');password.value='changed-password';password.dispatchEvent(new Event('input'));document.getElementById('stats-webdav-save').click()")
        wait_until(lambda:window.source_settings.values['mokuro']['webdav']['webdav_password']=='changed-password')
        wait_until(lambda:js("document.getElementById('stats-webdav-status').textContent.includes('Connection saved')"))
        assert 'webdav_password' not in window.source_settings.public()['mokuro']['webdav']
        # Leave no enabled network provider for later fixture refreshes.
        result=json.loads(window.bridge.stats_cloud_disconnect('webdav'))
        assert not result.get('error')
        js("statsSettingsDraft.mokuro.webdav=JSON.parse("+json.dumps(json.dumps(result['settings']['mokuro']['webdav']))+");statsSettingsDraft.gsm.url="+json.dumps(saved_gsm_url)+";renderStatsSourceSettings()")
        window.web.grab().save('/tmp/floating-mokuro-settings.png')
        js("document.querySelector('[data-asset-source=files] button').click()")
        wait_until(lambda:window.stats_store.summary()['total']==6)
        assert str(history) not in window.source_settings.values['files']['paths']
        wait_until(lambda:not js("document.querySelector('[data-asset-source=files]')?.textContent.includes('history.csv')"))
        # Reimport the same file to keep the later dashboard fixture unchanged.
        store=floating.ReadingStats(root/'reading-stats.sqlite3')
        floating.import_path(store,history);store.db.close()
        js('closeSettings()');window.resize(990,670)

        assert js("document.getElementById('settings') !== null")
        window.open_settings()
        assert js("!!document.getElementById('inline-settings')")
        assert not js("document.querySelector('[data-background-fade]').disabled")
        assert js("[...document.querySelectorAll('#inline-settings .settings-preview-group:not(.settings-permanent) > .settings-section')].every(section=>!section.open)")
        assert not js("!!document.getElementById('image-pane-options')")
        assert js("document.querySelectorAll('.image-picker-control[data-image-kind]').length")==4
        assert js("!!document.querySelector('#toolbar #avatar-toggle')&&!document.querySelector('#inline-settings #avatar-toggle')")
        assert js("document.querySelector('#avatar-settings').parentElement.querySelector('.settings-preview-heading').textContent")=='Side pane'
        assert js("document.querySelector('#background-settings').parentElement.querySelector('.settings-preview-heading').textContent")=='Main pane'
        assert js("[...document.querySelectorAll('.settings-permanent > .settings-preview-heading')].every(heading=>heading.tagName==='H3'&&getComputedStyle(heading,'::after').content==='none')")
        assert js("document.querySelector('[data-section=main-entry-text-size]').parentElement.querySelector('.settings-preview-heading').textContent")=='Dictionary entry'
        assert js("document.getElementById('edit-avatar-image').closest('.settings-image-tools')!==null&&document.getElementById('edit-background-image').closest('.settings-image-tools')!==null")
        assert js("document.querySelector('.settings-font-example h3').textContent")=='浮く'
        js("document.querySelector('.avatar-position-menu').previousElementSibling.click()")
        assert js("document.querySelector('.avatar-position-menu').matches(':popover-open')")
        js("const offset=document.querySelector('.avatar-position-menu input');offset.value=-12;offset.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.settings['avatar_offset_x']==-12)
        js("document.querySelector('.avatar-position-menu button').click()")
        wait_until(lambda:window.settings['avatar_offset_x']==0)
        js("document.querySelector('.avatar-position-menu').hidePopover()")
        assert js("document.querySelectorAll('.entry-color-toggle:checked').length")==0
        assert js("document.querySelectorAll('[data-entry-color]:disabled').length")==6
        assert js("""[...document.querySelectorAll('[data-entry-color]')].every(input=>{
            const part = input.dataset.entryColor;
            const sample = document.querySelector('.settings-font-example '+entryColorSamples[part]);
            const rgb = input.value.slice(1).match(/../g).map(pair=>parseInt(pair,16));
            return getComputedStyle(input).opacity==='1' && getComputedStyle(sample).color==='rgb('+rgb.join(', ')+')';
        })""")
        assert js("""(()=>{const sample=document.querySelector('.settings-font-example .entry'),copy=sample.cloneNode(true);copy.style.position='fixed';copy.style.left='-10000px';panel.append(copy);
          const properties=['fontFamily','fontSize','fontWeight','lineHeight','color','marginTop','marginBottom'];
          const same=['h3','.reading','.definition','.frequency-row','.pitch-row'].every(selector=>{const a=getComputedStyle(sample.querySelector(selector)),b=getComputedStyle(copy.querySelector(selector));return properties.every(key=>a[key]===b[key]);});copy.remove();return same;})()""")
        assert js("[...document.querySelectorAll('.settings-preview-group:not(.expanded) > .settings-image-actions,.settings-preview-group:not(.expanded) > .settings-image-rotation')].every(row=>getComputedStyle(row).display==='none')")
        assert js("document.querySelector('.settings-font-example .frequency-value').textContent")=='1,234'
        assert js("!!document.querySelector('.settings-font-example .pitch-graph')")
        assert not js("document.querySelector('[data-section=desktop-integration]')")
        assert js("[...document.querySelectorAll('.settings-image-mirrors')].every(group=>group.closest('.settings-preview-group')&&group.firstChild.textContent==='Mirror')")
        assert js("""(()=>{
          for(const group of document.querySelectorAll('.settings-image-rotation')){
            if(!group.children[0].dataset.setting.endsWith('_seconds')||!group.children[1].dataset.setting.endsWith('_fade_ms'))return false;
            for(const row of group.children)if(getComputedStyle(row).height!=='36px')return false;
          }
          return document.querySelectorAll('.settings-image-color').length===2&&
            [...document.querySelectorAll('.settings-image-mirrors')].every(group=>group.querySelectorAll('input[type=checkbox]').length===2);
        })()""")
        js('applyLookupLayout();applyPreferences(motion)')
        assert js("[...document.querySelectorAll('.image-picker-control')].every(group=>group.children.length===3&&group.querySelector('.image-visibility svg'))")
        assert js("[...document.querySelectorAll('.settings-preview-group')].every(group=>group.children[2].getBoundingClientRect().height>0)")
        # Image visibility follows each pane and its related settings pages.
        assert js("document.querySelectorAll('.background-pane-options input:not(.settings-preview-ghost *)').length")==5
        js("document.getElementById('background-settings').open=true;document.querySelector('input[data-background-pane=settings]').click()")
        wait_until(lambda:window.settings['background_show_settings'] is False)
        wait_until(lambda:js("panel.dataset.backgroundPane==='settings'&&getComputedStyle(document.getElementById('pane-background')).visibility==='hidden'"))
        js('closeSettings()')
        wait_until(lambda:js("panel.dataset.backgroundPane==='dictionary'&&getComputedStyle(document.getElementById('pane-background')).visibility==='visible'"))
        for group,open_pane in [('dictionary',window.open_manager),('popup',window.open_popup_settings),('stats',window.open_reading_stats),('translation',window.open_translation)]:
            window.update_preference('background_show_'+group,False);open_pane()
            wait_until(lambda group=group:js('panel.dataset.backgroundPane')==group and js("panel.classList.contains('background-image-disabled')"))
            if group=='stats':
                js("document.getElementById('stats-settings').click()")
                assert js("panel.dataset.backgroundPane==='stats'&&panel.classList.contains('background-image-disabled')")
            window.update_preference('background_show_'+group,True)
            wait_until(lambda:not js("panel.classList.contains('background-image-disabled')"))
            js('closeSettings()')
        window.update_preference('background_show_settings',True);window.open_settings()
        wait_until(lambda:js("panel.dataset.backgroundPane==='settings'&&!panel.classList.contains('background-image-disabled')"))
        assert all(floating.load_settings()['background_show_'+group] for group in ('dictionary','popup','stats','translation','settings'))
        # Independent image blur and edge pairs for selectively rounded corners.
        js("document.getElementById('avatar-settings').open=true;document.getElementById('background-settings').open=true")
        for key in ('avatar_image_blur','dictionary_image_blur'):
            js("(()=>{const input=document.querySelector('[data-setting="+key+"] input[type=range]');input.value=8;input.dispatchEvent(new Event('input'));})()")
            wait_until(lambda key=key:window.settings[key]==8)
        assert js("getComputedStyle(document.getElementById('pane-background')).filter")=='blur(8px) opacity(1)'
        js("const imageOpacity=document.querySelector('[data-setting=dictionary_image_opacity] input');imageOpacity.value=45;imageOpacity.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.settings['dictionary_image_opacity']==45)
        assert floating.load_settings()['dictionary_image_opacity']==45
        assert js("getComputedStyle(document.getElementById('pane-background')).filter")=='blur(8px) opacity(0.45)'
        js("const radius=document.querySelector('[aria-label=\"dictionary corner radius\"]');radius.value=0;radius.dispatchEvent(new Event('input'))")
        wait_until(lambda:js("getComputedStyle(panel).borderRadius")=='0px')
        for corner in ('top left','top right','bottom right','bottom left'):
            assert js("document.querySelector('[aria-label=\"dictionary round "+corner+"\"]').getAttribute('aria-pressed')")=='true'
        js("document.querySelector('[aria-label=\"dictionary round top left\"]').click()")
        wait_until(lambda:window.settings['dictionary_corner_mode']=='corners:0111')
        js("document.querySelector('[aria-label=\"dictionary round bottom right\"]').click()")
        wait_until(lambda:window.settings['dictionary_corner_mode']=='corners:0101')
        assert floating.load_settings()['dictionary_corner_mode']=='corners:0101'
        assert js("[...document.querySelectorAll('.background-pane-options input,.pane-corner-controls input[type=checkbox]')].every(input=>getComputedStyle(input,'::after').content==='none')")
        assert js("(()=>{const clear=document.querySelector('.settings-clear-color').getBoundingClientRect(),color=document.querySelector('[data-setting=avatar_background_color] input').getBoundingClientRect();return clear.right<=color.left&&Math.abs((clear.top+clear.bottom)-(color.top+color.bottom))<2;})()")
        retained_color=window.settings['avatar_background_color']
        window.update_preference('avatar_background_opacity',56)
        js("document.querySelector('[aria-label=\"Make avatar background transparent\"]').click()")
        wait_until(lambda:window.settings['avatar_background_opacity']==0)
        assert window.settings['avatar_background_color']==retained_color
        assert js("document.querySelector('[data-setting=avatar_background_opacity] input').value")=='0'
        assert js("document.querySelector('[data-setting=avatar_background_opacity] > span:last-child').textContent")=='0%'
        js("document.querySelector('[data-setting=avatar_background_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#89abcd'))
        wait_until(lambda:window.settings['avatar_background_color']=='#89abcd')
        wait_until(lambda:js("document.querySelector('[data-setting=avatar_background_opacity] input').value")=='50')
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None)
        assert window.settings['avatar_background_opacity']==0
        js("document.querySelector('[aria-label=\"Make dictionary background transparent\"]').click()")
        wait_until(lambda:window.settings['panel_darkness']==0)
        js("document.querySelector('[data-setting=panel_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#567890'))
        window.color_dialog.accept()
        wait_until(lambda:window.color_dialog is None and floating.load_settings()['panel_darkness']==50)
        assert js("document.querySelector('[data-setting=panel_darkness] input').value")=='50'
        for key,value in [('avatar_image_blur',0),('dictionary_image_blur',0),('dictionary_image_opacity',100),('dictionary_corner_radius',23),('dictionary_corner_mode','all')]:window.update_preference(key,value)
        js("document.getElementById('avatar-settings').open=false;document.getElementById('background-settings').open=false")
        js("document.querySelector('[data-section=main-entry-text-size] > summary').click()")
        assert js("document.querySelector('[data-section=main-entry-text-size]').open")
        wait_until(lambda:window.popup_config.values['section_states'].get('main-entry-text-size') is True)
        assert js("document.querySelector('[data-section=main-entry-text-size]').open")

        assert js("getComputedStyle(document.querySelector('[data-setting=font_headword] input[type=number]')).fontSize")=='13px'
        assert js("document.querySelector('[data-setting=font_headword] input[type=number]').getBoundingClientRect().height")<=32
        assert js("getComputedStyle(document.querySelector('[data-setting=font_headword] input[type=number]')).backgroundColor")=='rgba(0, 0, 0, 0)'

        js("document.querySelector('[data-section=main-entry-text-size] > summary').click()")

        assert not js("document.querySelector('[data-setting=background_crossfade],[data-setting=avatar_crossfade],[data-setting=avatar_fill_pane]')")
        for kind in ('avatar','background'):
            assert js("document.querySelector('[data-setting="+kind+"_fade_ms]').closest('.settings-image-rotation').parentElement.classList.contains('settings-preview-group')")
        js("const zeroFade=document.querySelector('[data-avatar-fade]');zeroFade.value='0';zeroFade.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.settings['avatar_fade_ms']==0 and not window.settings['avatar_crossfade'])
        js("const avatarFade=document.querySelector('[data-avatar-fade]');avatarFade.value='600';avatarFade.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.settings['avatar_crossfade'])
        js("const fadeDuration=document.querySelector('[data-background-fade]');fadeDuration.value='800';fadeDuration.dispatchEvent(new Event('input'))")
        wait_until(lambda:floating.load_settings()['background_fade_ms']==800 and floating.load_settings()['background_crossfade'])
        assert floating.load_settings()['background_crossfade']
        assert floating.load_settings()['background_fade_ms']==800
        js("const color=document.querySelector('[data-setting=panel_color] input');color.value='#234567';color.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.settings['panel_color']=='#234567')
        wait_until(lambda:floating.load_settings()['panel_color']=='#234567')
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--panel-color-rgb').trim()")=='35,69,103'
        # Text color modes persist, follow previews, and recalculate on Automatic.
        assert window.settings['text_color_mode']=='automatic'
        assert js("!!document.querySelector('[data-setting=text_color_mode]').closest('.settings-image-actions')")
        assert js("[...document.querySelector('[data-setting=text_color_mode] select').options].map(option=>option.textContent).join(',')")=='Black,White,Auto'
        contrast_darkness=window.settings['panel_darkness']
        window.update_preference('panel_darkness',100)
        wait_until(lambda:js('motion.panel_darkness')==100)
        js("document.querySelector('[data-setting=panel_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#ffffff'))
        wait_until(lambda:js("document.documentElement.dataset.contrastScheme==='light'"))
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#17202a'
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None and js("document.documentElement.dataset.contrastScheme==='dark'"))
        def text_mode(mode):
            window.update_preference('text_color_mode',mode)
            wait_until(lambda:window.settings['text_color_mode']==mode and floating.load_settings()['text_color_mode']==mode)
        text_mode('white')
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#ffffff'
        js("document.querySelector('[data-setting=panel_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#ffffff'))
        wait_until(lambda:js("motion.panel_color==='#ffffff'"))
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#ffffff'
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None)
        text_mode('black')
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#000000'
        window.update_preference('panel_color','#ffffff')
        wait_until(lambda:js("motion.panel_color==='#ffffff'"))
        text_mode('white')
        assert js("document.querySelector('.settings-text-color select').value")==window.settings['text_color_mode']
        js("const modeSelect=document.querySelector('.settings-text-color select');modeSelect.value='black';modeSelect.dispatchEvent(new Event('change'))")
        wait_until(lambda:window.settings['text_color_mode']=='black')
        js("const autoSelect=document.querySelector('.settings-text-color select');autoSelect.value='automatic';autoSelect.dispatchEvent(new Event('change'))")
        wait_until(lambda:window.settings['text_color_mode']=='automatic')
        js("const customText=document.querySelector('.settings-text-color input');customText.value='#12ab34';customText.dispatchEvent(new Event('input'))")
        wait_until(lambda:floating.load_settings()['text_color_mode']=='custom' and floating.load_settings()['custom_text_color']=='#12ab34')
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#12ab34'
        js("document.querySelector('.settings-text-color input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#654321'))
        wait_until(lambda:js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#654321')
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None and window.settings['custom_text_color']=='#12ab34')
        text_mode('automatic')
        wait_until(lambda:js("document.documentElement.dataset.contrastScheme==='light'"))
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--text').trim()")=='#17202a'
        window.update_preference('panel_color','#234567')
        wait_until(lambda:js("document.documentElement.dataset.contrastScheme==='dark'"))
        window.update_preference('panel_darkness',contrast_darkness)
        wait_until(lambda:js('motion.panel_darkness')==contrast_darkness)
        # Non-modal color selection previews during dragging and restores fade on close.
        saved_fade=window.settings['auto_fade'];window.focus_timer.stop()
        js("document.querySelector('[data-setting=panel_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        assert window.color_dialog.windowModality()==Qt.WindowModality.NonModal
        window.color_dialog.setCurrentColor(QColor('#8ab2cd'))
        wait_until(lambda:js("getComputedStyle(document.documentElement).getPropertyValue('--panel-color-rgb').trim()")=='138,178,205')
        wait_until(lambda:floating.load_settings()['panel_color']=='#234567')
        js('motion.auto_fade=true;motion.fade_delay_ms=50;imageHovered=false;panelHovered=false;nativePanelHovered=false;setWindowActive(false);scheduleFade()')
        QTest.qWait(180)
        assert js("colorPreviewOpen&&!panel.classList.contains('faded')")
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None and not js('colorPreviewOpen'))
        assert window.settings['panel_color']=='#234567' and window.settings['auto_fade']==saved_fade
        wait_until(lambda:floating.load_settings()['panel_color']=='#234567')
        js('motion.auto_fade=true;motion.fade_delay_ms=50;motion.fade_out_ms=0;imageHovered=false;panelHovered=false;nativePanelHovered=false;setWindowActive(false);scheduleFade()')
        wait_until(lambda:js("panel.classList.contains('faded')"))
        js('applyPreferences('+json.dumps(window.settings)+');setWindowActive(true);showPanel()')
        js("document.querySelector('[data-setting=panel_color] input').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#456789'));window.color_dialog.accept()
        wait_until(lambda:floating.load_settings()['panel_color']=='#456789' and not js('colorPreviewOpen'))
        window.update_preference('panel_color','#234567');window.focus_timer.start()
        js("document.querySelector('[data-setting=background_fade_ms]').scrollIntoView({block:'center'})")
        window.web.grab().save('/tmp/floating-background-crossfade.png')
        window.background_timer.stop()
        second=root/'second.png'
        image=QImage(4,4,QImage.Format.Format_RGB32);image.fill(QColor('red'));image.save(str(second))
        window.update_preference('blur_px',1)
        wait_until(lambda:js("document.querySelector('[data-setting=blur_px] input').checked"))
        window.set_background(str(second))
        assert window.settings['blur_px']==0
        wait_until(lambda:not js("document.querySelector('[data-setting=blur_px] input').checked"))
        wait_until(lambda:js("document.querySelectorAll('.pane-background-layer').length===2"))
        assert js("document.getElementById('pane-background').getAnimations()[0].effect.getTiming().duration")==800
        assert js("document.querySelector('.pane-background-previous').nextElementSibling.id==='pane-background'")
        assert js("getComputedStyle(document.getElementById('pane-background')).mixBlendMode")=='plus-lighter'
        wait_until(lambda:js("!document.querySelector('.pane-background-previous')"))
        assert js("document.getElementById('pane-background').style.opacity")=='1'
        assert js("getComputedStyle(document.getElementById('pane-background')).mixBlendMode")=='normal'
        # Returning to the displayed image cancels a pending decode.
        assert js("""(() => {
            const original = document.getElementById('pane-background').dataset.source;
            setPaneBackground(original + '?discard');
            const pending = pendingBackground;
            setPaneBackground(original);
            return !!pending && !pending.hasAttribute('src') && !pendingBackground;
        })()""")
        sizes=window.splitter.sizes()
        window.update_preference('avatar_seconds',4)
        assert window.avatar_timer.interval()==4000
        window.open_native_manager()
        app.processEvents()
        assert window.dictionary_overlay.isVisible()
        assert window.manager_background.tint.name()=='#234567'
        assert window.manager.dictionary_list.count()==3
        # Checkbox clicks apply immediately, including on a row that is not selected.
        dictionaries=window.manager.dictionary_list
        original_enabled=dict(window.manager.db.execute('SELECT id,enabled FROM dictionaries'))
        item=dictionaries.item(0)
        did=item.data(Qt.ItemDataRole.UserRole)
        option=QStyleOptionViewItem();option.initFrom(dictionaries)
        option.rect=dictionaries.visualItemRect(item);option.widget=dictionaries
        dictionaries.itemDelegate().initStyleOption(option,dictionaries.indexFromItem(item))
        checkbox=dictionaries.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator,option,dictionaries)
        assert not checkbox.isEmpty()
        for enabled in [not bool(original_enabled[did]),bool(original_enabled[did])]:
            QTest.mouseClick(dictionaries.viewport(),Qt.MouseButton.LeftButton,pos=checkbox.center())
            assert window.db.execute('SELECT enabled FROM dictionaries WHERE id=?',(did,)).fetchone()[0]==int(enabled)
        assert window.manager.select_all_button.menu() is None
        window.manager.select_all_button.click()
        assert all(value for _,value in window.manager.db.execute('SELECT id,enabled FROM dictionaries'))
        window.manager.unselect_all_button.click()
        assert not any(value for _,value in window.manager.db.execute('SELECT id,enabled FROM dictionaries'))
        # Modifier clicks still select only one row, for reorder/removal.
        for index,modifier in [(0,Qt.KeyboardModifier.NoModifier),(1,Qt.KeyboardModifier.ControlModifier),(2,Qt.KeyboardModifier.ShiftModifier)]:
            QTest.mouseClick(dictionaries.viewport(),Qt.MouseButton.LeftButton,modifier,pos=dictionaries.visualItemRect(dictionaries.item(index)).center())
            assert len(dictionaries.selectedItems())==1
        for index in range(dictionaries.count()):
            item=dictionaries.item(index)
            item.setCheckState(Qt.CheckState.Checked if original_enabled[item.data(Qt.ItemDataRole.UserRole)] else Qt.CheckState.Unchecked)
        assert dict(window.manager.db.execute('SELECT id,enabled FROM dictionaries'))==original_enabled
        assert window.manager_background.size()==window.dictionary_overlay.size()
        # Hovering the native manager keeps it visible without window activation.
        # A pointerleave from the WebEngine pane underneath must not override it.
        window.focus_timer.stop()
        original_fade_out=window.settings['fade_out_ms']
        window.settings['fade_out_ms']=0
        js('motion.auto_fade=true;motion.fade_delay_ms=40;motion.fade_out_ms=0;fadePaused=true;imageHovered=false;panelHovered=false;setWindowActive(false);showPanel()')
        QApplication.sendEvent(window.dictionary_overlay,QEnterEvent(QPointF(20,20),QPointF(20,20),QPointF(window.dictionary_overlay.mapToGlobal(window.dictionary_overlay.rect().center()))))
        wait_until(lambda:js('nativePanelHovered'))
        js("resumeFade();panel.dispatchEvent(new PointerEvent('pointerleave'))")
        QTest.qWait(160)
        assert not js('windowActive')
        assert window.panel_visible and window.dictionary_overlay.isVisible()
        assert not js("panel.classList.contains('faded')")
        QApplication.sendEvent(window.dictionary_overlay,QEvent(QEvent.Type.Leave))
        wait_until(lambda:not window.panel_visible and not window.dictionary_overlay.isVisible())
        # Keeping the pointer on the avatar also survives losing keyboard focus.
        js('avatarHover(true);setWindowActive(false)')
        QTest.qWait(160)
        assert window.panel_visible
        js('avatarHover(false)')
        wait_until(lambda:not window.panel_visible)
        window.settings['fade_out_ms']=original_fade_out
        js('motion.auto_fade=false;setWindowActive(true);dictionaryHover(false)')
        wait_until(lambda:window.panel_visible and window.dictionary_overlay.isVisible())
        window.focus_timer.start()
        assert all(abs(a-b)<3 for a,b in zip(sizes,window.splitter.sizes()))
        window.set_background(str(gif))
        assert window.manager_background.transition.duration()==800
        assert not window.manager_background.previous_frame.isNull()
        assert window.manager_background.fade_progress<1
        wait_until(lambda:window.manager_background.previous_frame.isNull())
        assert window.manager_background.fade_progress==1
        window.set_background(str(second))
        assert not window.manager_background.previous_frame.isNull()
        window.update_preference('background_crossfade',False)
        assert window.manager_background.previous_frame.isNull()
        wait_until(lambda:js("!document.querySelector('.pane-background-previous')"))
        window.set_background(str(gif))
        wait_until(lambda:js("document.getElementById('pane-background').dataset.source.endsWith('background.gif')"))
        assert js("document.getElementById('pane-background').getAnimations().length")==0
        assert js("getComputedStyle(document.getElementById('pane-background')).visibility")=='hidden'
        # Drain initial hover/activation notifications before forcing fade state.
        js('clearTimeout(fadeTimer); panelHovered=false; imageHovered=false;')
        for _ in range(15):app.processEvents();time.sleep(.01)
        window.settings['fade_out_ms']=0
        window.panel_visible=False
        window.fade_dictionary_overlay(False)
        window.finish_dictionary_fade()
        assert not window.dictionary_overlay.isVisible()
        window.panel_visible=True
        window.fade_dictionary_overlay(True)
        assert window.dictionary_overlay.isVisible()
        window.close_dictionary_manager()
        assert not window.dictionary_overlay.isVisible()
        assert window.manager_background.movie is None
        assert window.manager_background.pixmap.isNull() and window.manager_background.scaled_frame.isNull()
        for _ in range(4):window.rotate_panes();app.processEvents()
        js("setQuery('先生')")
        window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        wait_until(lambda:bool(js("!!document.querySelector('.entry')")))
        assert not window.dictionary_overlay.isVisible()
        assert js("!document.getElementById('inline-settings')")
        # Exercise real DOM input events and the QWebChannel debounce/IME path.
        requests=[]
        original_submit=window.lookup_worker.submit
        def record_submit(query):
            requests.append(query);original_submit(query)
        window.lookup_worker.submit=record_submit
        js("query.value='先'; query.dispatchEvent(new Event('input')); query.value='先生'; query.dispatchEvent(new Event('input'));")
        wait_until(lambda:bool(requests))
        assert requests==['先生'],requests
        def pump_for(seconds):
            until=time.monotonic()+seconds
            while time.monotonic()<until:app.processEvents();time.sleep(.005)
        requests.clear()
        js("query.dispatchEvent(new CompositionEvent('compositionstart')); query.value='せ'; query.dispatchEvent(new InputEvent('input',{isComposing:true}));")
        pump_for(.25)
        assert requests==[]
        js("query.value='先生'; query.dispatchEvent(new CompositionEvent('compositionend'))")
        wait_until(lambda:bool(requests))
        assert requests==['先生']
        requests.clear()
        js("query.value='先?'; query.dispatchEvent(new Event('input'))")
        pump_for(.25)
        assert requests==[]
        js("query.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
        wait_until(lambda:bool(requests))
        assert requests==['先?']
        payload=json.dumps([{'text':'先生','length':2}])
        window.hover_position=window.web.mapToGlobal(window.web.rect().bottomRight())
        window.hover_worker.submit(payload)
        wait_until(lambda:window.hover_popup is not None and window.hover_popup.isVisible())
        assert window.hover_popup.isWindow()
        window.hide_hover_popup()
        assert not window.hover_popup.isVisible()
        window.update_preference('background_crossfade',True)
        window.set_background(str(second))
        wait_until(lambda:js("!!document.querySelector('.pane-background-previous')"))
        # Removing a source mid-transition must clear both layers and cancel the pending fade.
        window.bridge.remove_background()
        assert window.settings['background_folder']==''
        assert window.settings['background_image']==''
        assert not window.background_timer.isActive()
        assert js("document.getElementById('pane-background').hidden")
        assert js("document.querySelectorAll('.pane-background-previous').length")==0
        window.open_popup_settings()
        assert js("document.querySelector('#inline-settings h2').textContent")=='UkiYomi'
        assert js("getComputedStyle(document.getElementById('inline-settings')).position")=='absolute'
        assert js("document.querySelectorAll('#inline-settings .dictionary-settings-columns > .stats-surface').length")==2
        assert js("!!document.querySelector('[data-section=popup-scanning][open] .popup-scan-grid')")
        window.web.grab().save('/tmp/native-popup-settings.png')
        assert js("getComputedStyle(document.getElementById('popup-dictionary-list')).display")!='none'
        assert js("document.getElementById('popup-dictionary-list').closest('details').open")
        original_disabled=set(window.popup_config.values['disabled_paths'])
        js("document.getElementById('dictionary-popup-terms-unselect-all').click()")
        wait_until(lambda:all(path in window.popup_config.values['disabled_paths'] for path in window.popup_config.values['dictionary_order']))
        assert not js("!!document.querySelector('#popup-dictionary-list input:checked')")
        js("document.getElementById('dictionary-popup-terms-select-all').click()")
        wait_until(lambda:not window.popup_config.values['disabled_paths'])
        if original_disabled:
            window.popup_config.update('dictionary',{'paths':list(original_disabled),'enabled':False})
        original_order=window.db.execute('SELECT id,sort_order,enabled FROM dictionaries ORDER BY id').fetchall()
        expected=window.popup_config.values['dictionary_order'][1]
        js("document.querySelector('#popup-dictionary-list .popup-order-buttons button:last-child').click()")
        wait_until(lambda:window.popup_config.values['dictionary_order'][0]==expected)
        assert window.db.execute('SELECT id,sort_order,enabled FROM dictionaries ORDER BY id').fetchall()==original_order
        js("document.getElementById('popup-hotkey-record').click();document.dispatchEvent(new MouseEvent('mousedown',{button:2,buttons:2,bubbles:true}))")
        wait_until(lambda:window.popup_config.values['scan_hotkey']==['Mouse2'])
        assert 'Right mouse' in js("document.getElementById('popup-hotkey-record').textContent")
        js("document.getElementById('popup-hotkey-record').click();document.dispatchEvent(new KeyboardEvent('keydown',{key:'Control',code:'ControlLeft',ctrlKey:true,bubbles:true}));document.dispatchEvent(new KeyboardEvent('keydown',{key:'d',code:'KeyD',ctrlKey:true,bubbles:true}));")
        wait_until(lambda:window.popup_config.values['scan_hotkey']==['Control','KeyD'])
        assert not js('scanHotkeyListening')
        js("closeSettings()")
        window.popup_config.update('scan_hotkey',['Mouse2'])
        window.web.page().runJavaScript('setPopupPreferences('+json.dumps(window.popup_config.values)+')')
        js("renderResults('<article class=entry><h3>先生</h3><p>先生</p></article>')")
        js("(()=>{const e=document.querySelector('.entry h3');const r=e.getBoundingClientRect();e.dispatchEvent(new PointerEvent('pointerdown',{clientX:r.left+2,clientY:r.top+r.height/2,button:2,buttons:2,pointerType:'mouse',bubbles:true}));})()")
        wait_until(lambda:window.hover_popup.isVisible())
        assert window.hover_popup.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        popup_identity=id(window.hover_popup)
        window.bridge.hover_lookup(json.dumps([{'text':'先制','length':2}]),80,80)
        wait_until(lambda:window.hover_worker.pending is None)
        assert id(window.hover_popup)==popup_identity and window.hover_popup.isVisible()
        popup_text=[]
        window.hover_popup.page().runJavaScript('document.getElementById("content").innerText',lambda value:popup_text.append(value))
        wait_until(lambda:bool(popup_text))
        assert '先制' in popup_text[0],popup_text
        window.hover_popup.grab().save('/tmp/native-popup.png')
        # Keep updating while the forward mouse button stays held, even across blur.
        window.popup_config.update('scan_hotkey',['Mouse4'])
        window.web.page().runJavaScript('setPopupPreferences('+json.dumps(window.popup_config.values)+')')
        js("renderResults('<article class=entry><h3>先生</h3></article><article class=entry><h3>先制</h3></article>')")
        js("(()=>{const e=document.querySelectorAll('.entry h3')[0],r=e.getBoundingClientRect();e.dispatchEvent(new PointerEvent('pointerdown',{clientX:r.left+2,clientY:r.top+r.height/2,button:4,buttons:16,pointerType:'mouse',bubbles:true}));})()")
        wait_until(lambda:'先生' in window.popup_markup)
        js("window.dispatchEvent(new Event('blur'));(()=>{const e=document.querySelectorAll('.entry h3')[1],r=e.getBoundingClientRect();e.dispatchEvent(new PointerEvent('pointermove',{clientX:r.left+2,clientY:r.top+r.height/2,buttons:16,pointerType:'mouse',bubbles:true}));})()")
        wait_until(lambda:'先制' in window.popup_markup)
        assert id(window.hover_popup)==popup_identity
        # Both halves of a glyph must start at that glyph, not the next caret.
        window.hide_hover_popup()
        pump_for(.1)
        scan_requests=[]
        original_hover_submit=window.hover_worker.submit
        window.hover_worker.submit=lambda payload:scan_requests.append(json.loads(payload))
        for markup in ['一二三','<span>一</span><span>二三</span>','𠮷二三']:
            js("renderResults("+json.dumps('<article class=entry><h3>'+markup+'</h3></article>')+")")
            expected='𠮷二三' if '𠮷' in markup else '一二三'
            for fraction in [.2,.75,.95]:
                scan_requests.clear()
                js("window.resetPopupScan();(()=>{const e=document.querySelector('.entry h3'),n=e.firstChild.nodeType===3?e.firstChild:e.firstChild.firstChild;const r=document.createRange();r.setStart(n,0);r.setEnd(n,n.data.codePointAt(0)>65535?2:1);const b=r.getBoundingClientRect();e.dispatchEvent(new PointerEvent('pointermove',{clientX:b.left+b.width*"+str(fraction)+",clientY:b.top+b.height/2,buttons:16,pointerType:'mouse',bubbles:true}));})()")
                wait_until(lambda:bool(scan_requests))
                assert scan_requests[0][0]['text']==expected,scan_requests
        window.hover_worker.submit=original_hover_submit
        # Real Qt outside-click event must immediately dismiss the popup.
        from PySide6.QtTest import QTest
        QTest.mouseClick(window.avatar,Qt.MouseButton.LeftButton)
        assert not window.hover_popup.isVisible()
        window.open_popup_settings()
        assert not window.hover_popup.isVisible()
        assert not hasattr(window,'full_yomitan')
        # Native controls must stay below active resize edges.
        window.open_native_manager();window.update_resize_edges()
        assert len(window.resize_edges)==8
        # The shortcut's prompt belongs to this process, and Enter returns focus to lookup.
        window.open_settings()
        window.settings.update(auto_fade=True, fade_delay_ms=100, fade_out_ms=0)
        js("Object.assign(motion,{auto_fade:true,fade_delay_ms:100,fade_out_ms:0}); panelHovered=false; imageHovered=false")
        shortcut_client=subprocess.Popen([sys.executable,'-c',
            f"import sys;sys.path.insert(0,{str(floating.ROOT)!r});import floating_dictionary as f;f.SOCKET_NAME={floating.SOCKET_NAME!r};sys.exit(f.main(['--popup']))"],
            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        wait_until(lambda:window.lookup_prompt is not None)
        wait_until(lambda:shortcut_client.poll() is not None)
        assert shortcut_client.returncode==0,shortcut_client.stderr.read().decode()
        prompt=window.lookup_prompt
        assert prompt.parentWidget() is window
        assert floating.send_to_instance('',prompt=True)
        pump_for(.1)
        assert window.lookup_prompt is prompt
        prompt.setTextValue('先生')
        prompt.accept()
        wait_until(lambda:window.lookup_prompt is None and window.isActiveWindow())
        wait_until(lambda:js("windowActive && document.activeElement===query && query.value==='先生'"))
        pump_for(.4)
        assert window.panel_visible
        assert not js("panel.classList.contains('faded')")
        assert not js("!!document.getElementById('inline-settings')")
        ordinary_dialog = QInputDialog(window)
        js('setPanelVisible(false)')
        ordinary_dialog.show()
        ordinary_dialog.activateWindow()
        wait_until(lambda:js("ownedPopupOpen && !panel.classList.contains('faded')"))
        js('panelHovered=false; imageHovered=false; nativePanelHovered=false; setWindowActive(false)')
        pump_for(.3)
        assert not js("panel.classList.contains('faded')")
        ordinary_dialog.close()
        wait_until(lambda:js("!ownedPopupOpen"))
        # A real focus change still allows the configured fade after clicking away.
        outside=QWidget();outside.resize(100,100);outside.show();outside.raise_();outside.activateWindow()
        QTest.mouseClick(outside,Qt.MouseButton.LeftButton)
        wait_until(lambda:outside.isActiveWindow())
        js('panelHovered=false; imageHovered=false; scheduleFade()')
        wait_until(lambda:not window.panel_visible)
        outside.close()
        window.show_and_raise()
        wait_until(lambda:window.isActiveWindow())
        # Cancel also restores the dictionary without losing the previous query.
        window.open_lookup_prompt()
        window.lookup_prompt.reject()
        wait_until(lambda:window.isActiveWindow() and window.lookup_prompt is None)
        assert window.query=='先生'
        # Reading and Anki heatmaps have distinct activity data and independent year controls.
        with window.stats_store.db:
            window.stats_store.db.execute("INSERT OR REPLACE INTO anki_daily VALUES ('2020-11-12',42000,7)")
            window.stats_store.db.execute("INSERT OR REPLACE INTO anki_deck_totals VALUES ('Kaishi 1.5k',12000,2)")
            window.stats_store.db.execute("INSERT OR REPLACE INTO anki_deck_totals VALUES ('Mining',30000,5)")
        window.open_reading_stats()
        wait_until(lambda:js("!!document.getElementById('anki-consistency')"))
        assert js("document.getElementById('anki-time-summary').nextElementSibling.id")=='anki-consistency'
        assert js("document.getElementById('reading-consistency').textContent.includes('active')")
        assert js("[...document.querySelector('#anki-consistency select').options].some(o=>o.value==='2020')")
        assert not js("[...document.querySelector('#reading-consistency select').options].some(o=>o.value==='2020')")
        js("const ankiYear=document.querySelector('#anki-consistency select');ankiYear.value='2020';ankiYear.dispatchEvent(new Event('change'))")
        assert '7 reviews' in js("document.querySelector('#anki-consistency [data-day=\"2020-11-12\"]').title")
        assert js("document.querySelector('#reading-consistency select').value")=='2026'
        # Graph and kanji buttons switch views directly and reuse cached data.
        original_insights=floating.load_insights
        insight_calls=[]
        def insight_group(name,characters):
            return dict(deck=name,cards=2,days={'2026-11-12':dict(reviews=3,seconds=60,retention_total=2,retention_pass=1,first=1)},answers=[1,0,2,0],hourly=[0]*12+[3]+[0]*11,stages=[1,0,1,0,0],intervals=[0,1,0,0,0,0],fields=['Expression'],kanji=[dict(char=char,seen=1,unseen=0,interval=30,strength=.4) for char in characters])
        insight_fixture=dict(catalog=floating.load_insights.__globals__['kanji_catalog'](),available_fields=['Expression','Definition'],combined=insight_group('Combined','日本語'),decks=[insight_group('Kaishi 1.5k','日本'),insight_group('Mining','語')],date='2026-11-16',interval=180)
        def fake_insights(config,**kwargs):
            insight_calls.append(config['decks']);return insight_fixture
        floating.load_insights=fake_insights
        assert not insight_calls and js("document.getElementById('anki-insights').hidden")
        assert js("document.getElementById('anki-graphs-toggle').nextElementSibling.id")=='anki-kanji-toggle'
        js("document.getElementById('anki-graphs-toggle').click()")
        wait_until(lambda:js("document.querySelectorAll('#anki-graphs .anki-graph').length===8"))
        assert len(insight_calls)==1
        assert js("document.querySelector('#anki-graphs').closest('.stats-surface').id")=='anki-consistency'
        assert not js("!!document.getElementById('anki-kanji-maps')")
        js("(()=>{const deck=document.getElementById('anki-graph-deck');deck.value='Mining';deck.dispatchEvent(new Event('change'));})()")
        assert js("document.getElementById('anki-graph-deck').value")=='Mining'
        js("document.getElementById('anki-kanji-toggle').click()")
        assert not js("!!document.getElementById('anki-graphs')")
        assert js("document.querySelectorAll('.anki-kanji-deck').length")==1
        assert js("document.querySelectorAll('.anki-kanji-deck[data-deck=Combined] [data-kanji-set=joyo] .anki-kanji-cell').length")==2136
        assert js("document.querySelectorAll('.anki-kanji-deck[data-deck=Combined] [data-status=missing]').length")==2133
        assert js("document.querySelector('#anki-kanji-maps').closest('.stats-surface').id")=='anki-consistency'
        js("window.savedKanjiGrid=document.querySelector('.anki-kanji-grid');updateReadingStats(readingStats)")
        assert js("window.savedKanjiGrid===document.querySelector('.anki-kanji-grid')")
        assert len(insight_calls)==1
        js("document.querySelector('#kanji-grid-options summary').click()")
        wait_until(lambda:window.stats_store.preference('kanji_grid_options',{}).get('options_open'))
        def grid_option(key,value):
            js("(()=>{const input=document.querySelector('[data-kanji-option="+key+"]');if(input.type==='checkbox')input.checked="+json.dumps(value)+";else input.value="+json.dumps(value)+";input.dispatchEvent(new Event('change'));})()")
            wait_until(lambda:window.stats_store.preference('kanji_grid_options',{}).get(key)==value)
        assert js("document.getElementById('kanji-grid-deck').value")=='combined'
        assert js("document.querySelector('[data-kanji-option=group]').options.length")==4
        def grid_deck(value):
            js("(()=>{const select=document.getElementById('kanji-grid-deck');select.value="+json.dumps(value)+";select.dispatchEvent(new Event('change'));})()")
            wait_until(lambda:window.stats_store.preference('kanji_grid_options',{}).get('deck')==value)
        for grouping in ('none','grade','jlpt'):
            grid_option('group',grouping)
            wait_until(lambda:js("document.querySelectorAll('.anki-kanji-deck').length")==1)
            assert js("document.querySelector('.anki-kanji-deck').dataset.deck")=='Combined'
            grid_deck('deck:Mining')
            wait_until(lambda:js("document.querySelector('.anki-kanji-deck').dataset.deck")=='Mining')
            assert js("document.querySelectorAll('.anki-kanji-deck').length")==1
            grid_deck('combined')
            wait_until(lambda:js("document.querySelector('.anki-kanji-deck').dataset.deck")=='Combined')
        assert not js("!!document.querySelector('[data-kanji-option=tooltips]')")
        assert js("document.querySelector('#kanji-grid-deck option[value=combined]').textContent")=='All decks'
        grid_option('group','decks')
        wait_until(lambda:js("document.querySelectorAll('.anki-kanji-deck').length")==1)
        assert js("document.querySelector('[data-kanji-option=group] option:checked').textContent")=='Selected deck'
        assert js("document.querySelectorAll('.anki-kanji-deck[data-deck=Combined] .anki-kanji-cell').length")==3
        grid_deck('deck:Mining')
        wait_until(lambda:js("document.querySelectorAll('.anki-kanji-deck').length")==1)
        assert js("document.querySelector('.anki-kanji-deck').dataset.deck")=='Mining'
        assert js("document.querySelectorAll('.anki-kanji-cell').length")==1
        grid_deck('combined');grid_option('group','none')
        wait_until(lambda:js("document.querySelector('.anki-kanji-deck').dataset.deck")=='Combined')
        assert len(insight_calls)==1
        grid_option('show_missing',False)
        wait_until(lambda:js("document.querySelectorAll('.anki-kanji-cell[data-status=missing]').length")==0)
        grid_option('show_missing',True)
        wait_until(lambda:js("document.querySelectorAll('.anki-kanji-cell[data-status=missing]').length")>0)
        grid_option('group','grade')
        wait_until(lambda:js("document.getElementById('anki-kanji-maps').textContent.includes('Grade 1 Kanji')"))
        grid_option('sort','unicode');grid_option('tile_size',40);grid_option('palette','kanjigrid')
        wait_until(lambda:js("getComputedStyle(document.querySelector('.anki-kanji-cell')).width")=='40px')
        js("document.getElementById('kanji-grid-fields').value='Expression';document.getElementById('kanji-grid-fields').dispatchEvent(new Event('change'))")
        wait_until(lambda:len(insight_calls)==2 and js("!!document.getElementById('anki-kanji-maps')"))
        assert window.stats_store.preference('kanji_grid_options',{})['fields']==['expression']
        js("document.getElementById('inline-settings').scrollTop=900")
        wait_until(lambda:not js("document.getElementById('stats-back-to-top').hidden"))
        js("document.getElementById('stats-back-to-top').click()")
        wait_until(lambda:js("document.getElementById('inline-settings').scrollTop")<2)
        wait_until(lambda:js("document.getElementById('stats-back-to-top').hidden"))
        js("document.getElementById('inline-settings').scrollTop=document.getElementById('anki-consistency').offsetTop")
        window.web.grab().save('/tmp/ukijiten-joyo-grid-options.png')
        js("document.getElementById('anki-graphs-toggle').click()")
        assert js("document.querySelectorAll('#anki-graphs .anki-graph').length")==8
        assert not js("!!document.getElementById('anki-kanji-maps')")
        assert js("document.getElementById('anki-graph-deck').value")=='Mining'
        js("document.getElementById('anki-kanji-toggle').click()")
        assert js("!!document.getElementById('anki-kanji-maps')") and not js("!!document.getElementById('anki-graphs')")
        js("document.getElementById('anki-kanji-toggle').click()")
        assert js("document.getElementById('anki-insights').hidden")
        assert js("!document.getElementById('anki-insights').childElementCount")
        floating.load_insights=original_insights
        js("document.getElementById('stats-settings').click()")
        assert js("document.querySelector('.stats-top .settings-navigation').children.length")==1
        assert js("document.querySelector('.stats-top .settings-navigation button').title")=='Back to Profile'
        assert js("""[...navbar.querySelectorAll('button')].filter(button=>button.getClientRects().length && !button.closest('#toolbar-tools')).every(button=>{
          const {x,y,width,height}=button.getBoundingClientRect();
          return document.elementFromPoint(x+width/2,y+height/2)?.closest('button')===button;
        })""")
        js("document.getElementById('settings').click()")
        wait_until(lambda:js("!!document.getElementById('appearance-settings-tabs')"))
        assert not js("!!document.getElementById('manga-ocr-button')")
        for tab in ('window', 'manga', 'mining', 'scanned', 'gamepad', 'games'):
            js("document.getElementById('screen-ocr-button').click()")
            wait_until(lambda:js("!!document.querySelector('#inline-settings .capture-page')"))
            assert not js("!!document.querySelector('.capture-tabs,#capture-tab-games,#capture-tab-ocr')")
            if tab == 'games':
                from capture_checks import check_game_library
                check_game_library(window, js, wait_until)
            else:
                tab_id = f'capture-configuration-tab-{tab}'
                js(f"document.getElementById('{tab_id}').click()")
                assert js(f"document.getElementById('{tab_id}').getAttribute('aria-selected')") == 'true'
            if tab == 'mining':
                assert js("document.getElementById('capture-configuration-tab-mining').textContent") == 'Mined'
                assert js("!document.getElementById('capture-configuration-mining').querySelector('textarea')")
            if tab == 'gamepad':
                from capture_checks import check_gamepad_settings
                check_gamepad_settings(window, js, wait_until)
            gear = json.loads(js("""(() => {
                const {x,y,width,height}=document.getElementById('settings').getBoundingClientRect();
                return JSON.stringify([Math.round(x+width/2),Math.round(y+height/2)]);
            })()"""))
            QTest.mouseClick(window.web.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(*gear))
            wait_until(lambda:js("!!document.getElementById('appearance-settings-tabs')"))
            assert not js("!!document.querySelector('#inline-settings .capture-page')")
        js("document.getElementById('screen-ocr-button').click()")
        wait_until(lambda:js("!!document.getElementById('capture-configuration-tab-window')"))
        js("document.getElementById('capture-configuration-tab-window').click()")
        assert js("""[...document.querySelectorAll('.capture-configuration-tabs button')]
            .slice(0,2).map(tab=>tab.textContent).join(',')==='Game,Screen'""")
        # Stats can be disabled before capture. Text and overlay lookups still work.
        ocr = window.screen_ocr
        assert not js("document.querySelector('.capture-controls').textContent.includes('Game window')")
        assert js("""[...document.querySelectorAll('.capture-area-actions :is(select,button)')]
            .slice(0,3).map(node=>node.id).join(',')==='capture-source,capture-preview-button,capture-reset-area'""")
        ocr.settings['source'] = 'obs'
        ocr.obs_sources = ['Example']
        ocr.notify()
        wait_until(lambda:js("document.getElementById('capture-obs-source').options.length===2"))
        assert js("""(()=>{
            const rows=document.querySelector('.capture-source-fields');
            const port=rows.querySelector('[data-capture-setting=obs_port]');
            const secret=rows.querySelector('[data-capture-setting=obs_password]');
            return rows.children[1].querySelector('#capture-obs-source') &&
              rows.lastElementChild.contains(port) && rows.lastElementChild.contains(secret) &&
              port.closest('label').textContent==='WebSocket port' && !secret.closest('label').textContent &&
              secret.getAttribute('aria-label').includes('password') && secret.type==='password' &&
              !secret.value && secret.placeholder==='Password';
        })()""")
        js("window.firstObsExample=document.getElementById('capture-obs-source').options[1]")
        ocr.obs_sources.append('Second')
        ocr.state = 'running'
        ocr.notify()
        wait_until(lambda:js("document.getElementById('capture-obs-source').options.length===3"))
        assert js("""firstObsExample===document.getElementById('capture-obs-source').options[1] &&
            [...document.querySelectorAll('.capture-obs-field :is(input,select)')].every(el=>el.disabled)""")
        ocr.state = 'idle'
        ocr.settings['source'] = 'screen'
        ocr.obs_sources = []
        ocr.notify()
        wait_until(lambda:js("""[...document.querySelectorAll('.capture-obs-field')].every(el=>el.hidden) &&
            document.getElementById('capture-source').value==='screen'"""))
        mode = "document.getElementById('capture-passthrough-mode')"
        assert js(mode+'.textContent') == 'Hold to disable'
        js(mode+'.click()')
        wait_until(lambda:ocr.settings['passthrough_toggle'] and js(mode+'.textContent')=='Toggle to disable')
        js(mode+'.click()')
        wait_until(lambda:not ocr.settings['passthrough_toggle'])
        def set_ocr_field(field, value):
            js(f"""(()=>{{const item=document.querySelector('[data-capture-setting={field}]');
                item.value='{value}';item.dispatchEvent(new Event('change'))}})()""")
            wait_until(lambda:ocr.settings[field]==value)
        set_ocr_field('ocr_model','vision')
        wait_until(lambda:js("!document.getElementById('capture-vision').hidden"))
        set_ocr_field('vision_provider','lmstudio')
        assert ocr.settings['vision_url']=='http://127.0.0.1:1234/v1'
        set_ocr_field('vision_model','test-model')
        set_ocr_field('ocr_model','meiki')
        wait_until(lambda:js("document.getElementById('capture-vision').hidden"))
        toggle = "document.getElementById('capture-toggle-stats')"
        assert js(toggle+'.textContent') == 'Pause stat collection'
        quick_stats = "document.getElementById('capture-quick-stats')"
        assert js(quick_stats+'.textContent') == '❚❚'
        js(quick_stats+'.click()')
        wait_until(lambda:ocr.stats_paused and js(toggle+'.textContent')=='Resume stat collection')
        assert json.loads(ocr.config.read_text())['pause_stats']
        assert js(quick_stats+'.textContent') == '▶'
        with patch.object(window.stats_store,'record_game_ocr') as record:
            ocr.state = 'running'
            ocr.reset_reading()
            ocr.notify()
            wait_until(lambda:js("document.querySelector('#capture-stats-activity strong').textContent==='Paused'"))
            assert ocr.capture_active and not ocr.collecting_stats
            ocr.record_recognized_lines('青い空')
            assert ocr.transcript[-1]['text']=='青い空'
            ocr.pending_sample = ('赤い花',ocr.scan_epoch,ocr.reading_id)
            ocr.reading_sample.start(5000)
            js(toggle+'.click()')
            wait_until(lambda:not ocr.stats_paused and js(toggle+'.textContent')=='Pause stat collection')
            assert ocr.collecting_stats and ocr.transcript[-1]['text']=='赤い花'
            ocr.record_recognized_lines('赤い花')
            record.assert_not_called()
            ocr.record_recognized_lines('日本語の本')
            assert record.call_args.args[1:4]==('日本語の本',0.0,5)
            js(toggle+'.click()')
            wait_until(lambda:ocr.stats_paused)
            assert ocr.capture_active and ocr.reading_until is None and ocr.pending_seconds==0
            record.reset_mock()
            ocr.record_recognized_lines('山の向こう')
            ocr.reading_tick()
            record.assert_not_called()
            js(toggle+'.click()')
            wait_until(lambda:ocr.collecting_stats)
            assert not json.loads(ocr.config.read_text())['pause_stats']
            ocr.reset_reading()
        js("document.getElementById('capture-configuration-tab-manga').click()")
        window.screen_ocr.state = 'running'
        window.screen_ocr.paused = True
        window.screen_ocr.notify()
        wait_until(lambda:js("document.querySelector('#manga-ocr [data-action=open]').disabled"))
        with patch.object(window.manga_ocr,'share_window') as share, patch.object(window.manga_ocr,'fetch_image') as fetch:
            window.bridge.manga_ocr_action('{"action":"open"}')
            window.manga_ocr.scan_url('https://example.invalid/manga.png')
            share.assert_not_called()
            fetch.assert_not_called()
        window.screen_ocr.state = 'idle'
        window.screen_ocr.paused = False
        window.screen_ocr.notify()
        wait_until(lambda:js("!document.querySelector('#manga-ocr [data-action=open]').disabled"))
        assert js("document.querySelector('#manga-ocr [data-key=source]').value==='display:all'")
        manga_payload = window.manga_ocr.payload
        with patch.object(window.manga_ocr, 'payload') as payload:
            payload.side_effect = lambda: manga_payload() | {'monitors': [
                {'id':'HDMI-A-1','label':'Living Room TV'}, {'id':'DP-1','label':'Studio Monitor'}]}
            window.manga_ocr.changed.emit()
            wait_until(lambda:js("!!document.querySelector('#manga-ocr option[value=\"display:HDMI-A-1\"]')"))
            assert js("Array.from(document.querySelector('#manga-ocr [data-key=source]').options).map(o=>o.textContent).join('|')") == (
                'Living Room TV|Studio Monitor|All displays|Existing browser window|Image link or clipboard')
            js('''document.querySelector('#manga-ocr [data-key=source]').value='display:DP-1';
                document.querySelector('#manga-ocr [data-key=source]').onchange()''')
            wait_until(lambda:window.manga_ocr.settings['monitor']=='DP-1')
            assert window.manga_ocr.settings['source']=='desktop'

        assert js("document.querySelector('#manga-ocr [data-action=areas_preview]').hidden")
        js("""(()=>{const source=document.querySelector('#manga-ocr [data-key=source]');
            source.value='window';source.onchange()})()""")
        wait_until(lambda:js("!document.querySelector('#manga-ocr [data-action=areas_preview]').hidden"))
        window.manga_ocr.enabled = True
        window.manga_ocr.window_state = 'ready'
        window.manga_ocr.changed.emit()
        scan_now = "document.querySelector('#manga-ocr [data-action=scan]')"
        window.manga_ocr.command({'action': 'setting', 'key': 'areas', 'value': [[0, 0, 1, 1]]})
        # This fixture reports a ready source with a closed capture pipe.
        # A failed request must not leave future frames blocked.
        assert not window.manga_ocr.frame_pending
        wait_until(lambda:js('!'+scan_now+'.disabled'))
        js("""
            (() => {
                const page = document.getElementById('manga-ocr');
                const first = {text:'同じ文章', box:[0, 0, .4, .1], vertical:false};
                page.setResult({id:'first', lines:[first]});
                const paragraph = page.querySelector('[data-lines] p');
                page.setResult({id:'second', lines:[{...first, box:[.2, 0, .4, .1]}]});
                window.screenTranscriptStable = paragraph === page.querySelector('[data-lines] p');
            })()
        """)
        assert js('window.screenTranscriptStable')
        with patch.object(window.manga_ocr, 'job', object()):
            window.manga_ocr.changed.emit()
            wait_until(lambda:js("document.querySelector('#manga-ocr [data-scan-url]').disabled"))
            assert js('!'+scan_now+'.disabled')
        js("document.getElementById('capture-configuration-tab-window').click()")
        wait_until(lambda:js("document.getElementById('capture-start').disabled"))
        with patch.object(window.screen_ocr,'start_worker') as start_worker:
            window.bridge.screen_ocr_action('start')
            start_worker.assert_not_called()
            window.manga_ocr.enabled = False
            window.manga_ocr.window_state = 'closed'
            window.manga_ocr.changed.emit()
            wait_until(lambda:js("!document.getElementById('capture-start').disabled"))
            window.bridge.screen_ocr_action('start')
            start_worker.assert_called_once_with('start')
        js("document.getElementById('settings').click()")
        wait_until(lambda:js("!!document.getElementById('appearance-settings-tabs')"))
        js("document.getElementById('dictionary-home').click()")
        assert not js("!!document.getElementById('inline-settings')")
        window.open_reading_stats()
        wait_until(lambda:js("!!document.getElementById('stats-add')"))
        # The day cutoff is a saved stats setting and applies immediately.
        window.source_settings.values['gsm']['url']=f'ws://127.0.0.1:{feed_server.serverPort()}/ws/texthooker'
        js("document.getElementById('stats-settings').click()")
        assert js("!!document.getElementById('stats-day-boundary')")
        assert js("document.getElementById('stats-day-cutoff').value")=='0'
        js("document.getElementById('stats-day-cutoff').value='4';document.getElementById('stats-day-cutoff').dispatchEvent(new Event('change'));document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
        wait_until(lambda:window.stats_store.day_cutoff_hour()==4)
        wait_until(lambda:js("!document.querySelector('.stats-source-settings')"))
        assert json.loads((root/'stats-sources.json').read_text())['day']['cutoff_hour']==4
        js("document.getElementById('stats-settings').click()")
        assert js("document.getElementById('stats-day-cutoff').value")=='4'
        js("document.getElementById('stats-day-cutoff').value='0';document.getElementById('stats-day-cutoff').dispatchEvent(new Event('change'));document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
        wait_until(lambda:window.stats_store.day_cutoff_hour()==0)
        wait_until(lambda:js("!document.querySelector('.stats-source-settings')"))
        before_entry=window.stats_store.summary()
        js("document.getElementById('stats-add').click()")
        wait_until(lambda:js("!!document.getElementById('stats-entry-form')"))
        js("const entryForm=document.getElementById('stats-entry-form');entryForm.elements.characters.value='123';entryForm.elements.hours.value='1';entryForm.elements.minutes.value='15';entryForm.elements.description.value='Manual reading test';entryForm.elements.day.value='2020-11-13';updateReadingStats(readingStats)")
        assert js("document.getElementById('stats-entry-form').elements.description.value")=='Manual reading test'
        js("document.getElementById('stats-entry-form').requestSubmit()")
        wait_until(lambda:window.stats_store.summary()['total']==before_entry['total']+123)
        wait_until(lambda:js("!document.getElementById('stats-entry-form')"))
        assert window.stats_store.summary()['reading_seconds']==before_entry['reading_seconds']+4500
        assert window.stats_store.summary()['consistency_days']['2020-11-13']['characters']==123
        assert js("document.querySelector('#reading-consistency h3').textContent")=='Reading'
        assert js("!!(document.getElementById('reading-consistency').compareDocumentPosition(document.querySelector('.stats-sources')) & Node.DOCUMENT_POSITION_FOLLOWING)")
        js("document.getElementById('stats-settings').click()")
        assert js("document.getElementById('stats-manual-entries').textContent.includes('Manual reading test')")
        assert not js("!!document.querySelector('[data-source=manual]')")
        js("document.querySelector('.stats-top button').click()")
        js('closeSettings()');window.open_settings()
        avatar_before=window.settings['avatar']
        assert not js("document.getElementById('remove-avatar-folder').disabled")
        js("document.getElementById('remove-avatar-folder').click()")
        wait_until(lambda:window.settings['avatar_folder']=='')
        assert not window.avatar_timer.isActive()
        assert window.settings['avatar']==avatar_before
        assert Path(avatar_before).exists()
        assert js("document.getElementById('remove-avatar-folder').disabled")
        assert js("[...document.querySelectorAll('[data-folder-control=avatar]')].length===3&&[...document.querySelectorAll('[data-folder-control=avatar]')].every(input=>input.disabled)")
        assert window.settings['avatar_hidden'] and window.avatar.isVisible()
        assert window.avatar.movie is None and window.avatar.pixmap().isNull()
        assert window.avatar.image_rect().isEmpty()
        js("document.getElementById('avatar-image-toggle').click()")
        wait_until(lambda:not window.settings['avatar_hidden'])
        assert not window.avatar.display_pixmap().isNull()

        js('closeSettings()')
        # Import a metadata-only frequency ZIP through the real Add dictionaries action.
        assert js("document.querySelector('.brand').textContent").strip()=='浮き辞典'
        window.open_native_manager()
        app.processEvents()
        frequency_zip=root/'frequency.zip'
        with zipfile.ZipFile(frequency_zip,'w') as archive:
            archive.writestr('index.json',json.dumps({'title':'Test frequency','format':3}))
            archive.writestr('term_meta_bank_1.json',json.dumps([['先生','freq',{'reading':'せんせい','frequency':42}]]))
        original_picker=manager_module.QFileDialog.getOpenFileNames
        manager_module.QFileDialog.getOpenFileNames=lambda *args:([str(frequency_zip)],'')
        try:window.manager.add_dictionary_button.click()
        finally:manager_module.QFileDialog.getOpenFileNames=original_picker
        wait_until(lambda:window.manager.import_thread is None)
        assert '1 imported' in window.manager.dictionary_status.text(),window.manager.dictionary_status.text()
        assert window.manager.dictionary_list.count()==4
        assert window.manager.dictionary_list.horizontalScrollBar().maximum()==0
        window.dictionary_overlay.grab().save('/tmp/ukijiten-dictionaries.png')
        window.close_dictionary_manager()
        # Disabled NHK provides metadata in both views without becoming a definition result.
        pitch_definition=json.dumps([{'type':'structured-content','content':{'tag':'span','data':{'pitchAccentText':'true','accentSig':'センセ＼ー'}}}])
        with window.db:
            window.db.execute("INSERT INTO dictionaries(id,title,path,enabled,sort_order,has_pitch) VALUES(99,'NHK-pitch','nhk.zip',0,99,1)")
            window.db.execute('INSERT INTO entries VALUES(?,?,?,?)',(99,'先生','せんせい',pitch_definition))
        window.open_manager()
        wait_until(lambda:js("!!document.getElementById('dictionary-popup-settings')"))
        assert not js("!!document.getElementById('popup-settings')")
        js("document.getElementById('dictionary-popup-settings').click()")
        wait_until(lambda:js("document.querySelectorAll('#inline-settings[data-page=popup] .metadata-selector[data-kind]').length>=2"))
        assert js("document.querySelectorAll('#popup-dictionary-list > div').length")==3
        assert not js("document.getElementById('popup-dictionary-list').textContent.includes('NHK-pitch')")
        js("document.querySelector('[data-metadata-key=frequency_paths]').click();document.querySelector('[data-metadata-key=pitch_paths]').click()")
        wait_until(lambda:window.popup_config.values['frequency_paths']==[str(frequency_zip)] and window.popup_config.values['pitch_paths']==['nhk.zip'])
        pump_for(.25)
        assert js("!!document.getElementById('inline-settings')")
        window.web.grab().save('/tmp/ukijiten-metadata-settings.png')
        js('closeSettings()')
        # Main metadata controls are independent from the popup's controls.
        assert window.metadata_selection()==((),())
        window.open_manager()
        wait_until(lambda:js("!!document.querySelector('#inline-settings[data-page=dictionaries]')"))
        assert js("document.querySelectorAll('#main-dictionary-list > div').length")==3
        assert js("document.querySelectorAll('#dictionary-group-controls .dictionary-tools [role=group] button').length")==6
        assert js("document.querySelector('#dictionary-add').parentNode.contains(document.getElementById('dictionary-import'))")
        assert js("document.querySelector('#dictionary-popup-settings').parentNode.contains(document.getElementById('dictionary-audio'))")
        from dictionary_downloads import Release
        from threading import Event
        catalog = {code: Release(code, 'Wiktionary', 'Wiktionary', 'ja', code, '2026-01-01', '1 MB', '')
                   for code in ('ja','en')}
        release_catalog = Event()

        def slow_catalog():
            release_catalog.wait(10)
            return catalog, []

        with patch('dictionary_downloads.catalog', side_effect=slow_catalog) as fetch:
            try:
                assert js("""document.getElementById('dictionary-download').click();
                    document.querySelector('#dictionary-downloads[open] [role=status]').textContent""") == 'Loading…'
                wait_until(lambda:fetch.called)
                assert js("""document.querySelector('#dictionary-downloads [role=status]').textContent === 'Loading…'
                    && document.querySelectorAll('#dictionary-downloads select:disabled').length === 2
                    && document.querySelector('#dictionary-downloads [data-refresh]').disabled""")
                js("document.querySelector('#dictionary-downloads [data-close]').click()")
                wait_until(lambda:js("!document.getElementById('dictionary-downloads')"))
                with patch.object(window.downloads, 'state', wraps=window.downloads.state) as state:
                    js("document.getElementById('dictionary-download').click()")
                    wait_until(lambda:state.called)
                    assert fetch.call_count == 1
            finally:
                release_catalog.set()
            wait_until(lambda:js("!!document.querySelector('#dictionary-downloads [data-install=en]')"))
            assert js("!document.querySelector('#dictionary-downloads [role=status]').textContent")
            js("""const language = document.querySelector('#dictionary-downloads [data-target]');
                language.value='ja';language.dispatchEvent(new Event('change'))""")
            wait_until(lambda:js("!!document.querySelector('#dictionary-downloads [data-install=ja]')"))
            js("document.querySelector('#dictionary-downloads [data-close]').click()")
            wait_until(lambda:js("!document.getElementById('dictionary-downloads')"))

        js("document.querySelector('[data-metadata-key=main_frequency_paths]').click();document.querySelector('[data-metadata-key=main_pitch_paths]').click()")
        wait_until(lambda:window.metadata_selection()==window.popup_metadata_selection())
        QTest.qWait(200)
        assert js("!!document.querySelector('#inline-settings[data-page=dictionaries]')")
        window.web.grab().save('/tmp/ukijiten-new-dictionary-settings.png')
        # Row switches persist immediately and leave popup definition choices alone.
        original_ids=[row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]
        js("document.querySelector('#main-dictionary-list > div .popup-order-buttons button:nth-child(2)').click()")
        wait_until(lambda:[row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]!=original_ids)
        reordered=[row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]
        assert reordered[3:]==original_ids[3:]
        js("document.querySelector('#main-dictionary-list > div:nth-child(2) .popup-order-buttons button').click()")
        wait_until(lambda:[row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]==original_ids)
        popup_disabled=list(window.popup_config.values['disabled_paths'])
        before=window.db.execute('SELECT enabled FROM dictionaries WHERE id=1').fetchone()[0]
        js("document.querySelector('#main-dictionary-list [data-id=\"1\"] input').click()")
        wait_until(lambda:window.db.execute('SELECT enabled FROM dictionaries WHERE id=1').fetchone()[0]!=before)
        assert window.popup_config.values['disabled_paths']==popup_disabled
        js("document.querySelector('#main-dictionary-list [data-id=\"1\"] input').click()")
        wait_until(lambda:window.db.execute('SELECT enabled FROM dictionaries WHERE id=1').fetchone()[0]==before)
        js("""document.querySelector('#dictionary-group-controls [data-new]').click();
           document.querySelector('#dictionary-group-controls input').value='Original';
           document.querySelector('#dictionary-group-controls form').requestSubmit()""")
        wait_until(lambda:js("document.getElementById('dictionary-group').value")=='Original')
        assert js("[...document.querySelectorAll('#dictionary-presets [data-preset]')].every(option=>option.value)")
        assert js("document.querySelector('#dictionary-group-controls [data-save]').disabled")
        js("""document.querySelector('#dictionary-group-controls [data-new]').click();
           document.querySelector('#dictionary-group-controls input').value='No frequency';
           document.querySelector('#dictionary-group-controls form').requestSubmit()""")
        wait_until(lambda:js("document.getElementById('dictionary-group').value")=='No frequency')
        js("document.querySelector('#main-dictionary-list > div .popup-order-buttons button:nth-child(2)').click()")
        wait_until(lambda:[row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]!=original_ids)
        js("document.querySelector('[data-metadata-key=main_frequency_paths]').click()")
        wait_until(lambda:not window.metadata_selection()[0])
        assert window.dictionary_groups.load()['groups']['No frequency']['frequency']['paths']
        wait_until(lambda:js("document.getElementById('dictionary-group').textContent.includes('(unsaved changes)')"))
        js("closeSettings()")
        window.open_manager()
        wait_until(lambda:js("document.getElementById('dictionary-group')?.textContent.includes('(unsaved changes)')"))
        assert not window.metadata_selection()[0]
        js("document.querySelector('#dictionary-group-controls [data-save]').click()")
        wait_until(lambda:not window.dictionary_groups.load()['groups']['No frequency']['frequency']['paths'])
        wait_until(lambda:js("document.querySelector('#dictionary-group-controls [data-save]').disabled"))
        js("document.getElementById('dictionary-group').click();document.querySelector('[data-rename=\"No frequency\"]').click()")
        js("""document.querySelector('#dictionary-group-controls input').value='New name';
           document.querySelector('#dictionary-group-controls form').requestSubmit()""")
        wait_until(lambda:js("document.getElementById('dictionary-group').value==='New name'"))
        js("document.getElementById('dictionary-group').click();document.querySelector('#dictionary-presets [data-preset=Original]').click()")
        wait_until(lambda:window.dictionary_groups.load()['selected']=='Original')
        wait_until(lambda:js("document.getElementById('dictionary-group').value==='Original'"))
        js("""document.getElementById('dictionary-group').click();
           document.querySelector('#dictionary-presets [data-remove="New name"]').click();
           document.querySelector('#dictionary-group-controls form').requestSubmit()""")
        wait_until(lambda:'New name' not in window.dictionary_groups.summary()['names'])
        assert [row[0] for row in window.db.execute('SELECT id FROM dictionaries ORDER BY sort_order,id')]==original_ids
        assert window.metadata_selection()==window.popup_metadata_selection()
        assert window.popup_config.values['disabled_paths']==popup_disabled
        js('closeSettings()')
        ui_queries=[]
        window.db.set_trace_callback(ui_queries.append)
        js("setQuery('先生')");window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        wait_until(lambda:js("!!document.querySelector('.entry .pitch-graph')"))
        window.db.set_trace_callback(None)
        assert not any('term_metadata' in sql or 'FROM entries' in sql for sql in ui_queries),ui_queries
        assert js("document.querySelector('.entry .frequency-value').textContent")=='42'
        js("document.getElementById('lookup-split').click();secondaryQuery.value='先生';secondaryQuery.dispatchEvent(new Event('input',{bubbles:true}))")
        wait_until(lambda:js("!!secondaryResults.querySelector('.pitch-graph') && secondaryResults.querySelector('.frequency-value')?.textContent==='42'"))

        assert not js("!!document.getElementById('dict-99')")
        # A heading folds its full dictionary; defaults persist and apply to both lookups.
        collapse_path=js("results.querySelector('details.dictionary').dataset.dictionaryPath")
        js("results.querySelector('details.dictionary > summary').click()")
        wait_until(lambda:not js("results.querySelector('details.dictionary').open"))
        assert js("[...results.querySelectorAll('details.dictionary')].slice(1).every(group=>group.open)")
        window.web.setFocus()
        js("results.querySelector('details.dictionary > summary').focus()")
        assert js("document.activeElement.tagName")=='SUMMARY'
        QTest.keyClick(window.web.focusProxy(),Qt.Key.Key_Return)
        wait_until(lambda:js("results.querySelector('details.dictionary').open"))
        assert js("results.querySelector('details.dictionary').open")
        window.open_collapse_settings()
        wait_until(lambda:js("document.getElementById('inline-settings').dataset.page==='collapse-defaults'"))
        assert js("document.querySelector('.settings-navigation').children[0].textContent")=='← Dictionaries'
        assert js("document.querySelector('.settings-navigation').children.length")==1
        js("document.querySelector('.settings-navigation button').click()")
        wait_until(lambda:js("document.getElementById('inline-settings').dataset.page==='dictionaries'"))
        js("document.getElementById('dictionary-collapse-settings').click()")
        wait_until(lambda:js("document.getElementById('inline-settings').dataset.page==='collapse-defaults'"))
        # Collapse defaults are independent of whether a dictionary is in use.
        assert js("document.querySelector('[data-collapse-group=in-use] h3').textContent")=='In use'
        expected_in_use=[row['path'] for row in json.loads(window.dictionary_payload()) if row['enabled'] and not row['frequency'] and not row['pitch']]
        actual_in_use=js("JSON.stringify([...document.querySelectorAll('[data-collapse-group=in-use] [data-collapse-path]')].map(row=>row.dataset.collapsePath))")
        assert json.loads(actual_in_use)==expected_in_use,(actual_in_use,expected_in_use)
        inactive_row="document.querySelector('[data-collapse-path=\"dict-3.zip\"]')"
        assert js(inactive_row+".closest('[data-collapse-group]').dataset.collapseGroup")=='other'
        js(inactive_row+".querySelector('input').click()")
        wait_until(lambda:'dict-3.zip' in window.popup_config.values['main_collapsed_paths'])
        assert window.db.execute('SELECT enabled FROM dictionaries WHERE id=3').fetchone()[0]==0
        js("document.querySelector('.settings-navigation button').click()")
        wait_until(lambda:js("document.getElementById('inline-settings').dataset.page==='dictionaries'"))
        js("document.querySelector('#main-dictionary-list [data-id=\"3\"] input').click()")
        wait_until(lambda:window.db.execute('SELECT enabled FROM dictionaries WHERE id=3').fetchone()[0]==1)
        js("document.getElementById('dictionary-collapse-settings').click()")
        wait_until(lambda:js("document.getElementById('inline-settings').dataset.page==='collapse-defaults'"))
        assert js(inactive_row+".closest('[data-collapse-group]').dataset.collapseGroup")=='in-use'
        assert js(inactive_row+".querySelector('input').checked")
        assert js("document.querySelectorAll('[data-collapse-path=\"dict-3.zip\"]').length")==1
        # A catalog update also regroups an already open page without toggling it.
        window.dictionary_action('toggle',{'id':3,'enabled':False})
        wait_until(lambda:js(inactive_row+".closest('[data-collapse-group]').dataset.collapseGroup")== 'other')
        assert js(inactive_row+".querySelector('input').checked")
        js(inactive_row+".querySelector('input').click()")
        wait_until(lambda:'dict-3.zip' not in window.popup_config.values['main_collapsed_paths'])
        js("[...document.querySelectorAll('[data-collapse-path]')].find(row=>row.dataset.collapsePath==="+json.dumps(collapse_path)+").querySelector('input').click()")
        wait_until(lambda:collapse_path in window.popup_config.values['main_collapsed_paths'])
        window.web.grab().save('/tmp/ukijiten-collapse-defaults.png')
        from popup_settings import PopupSettings
        assert collapse_path in PopupSettings(window.popup_config.path,[]).values['main_collapsed_paths']
        wait_until(lambda:not js("results.querySelector('details.dictionary').open"))
        wait_until(lambda:js("secondaryResults.querySelector('details.dictionary')?.open===false"))
        js('closeSettings()');window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        wait_until(lambda:not js("results.querySelector('details.dictionary').open"))
        js("results.querySelector('details.dictionary > summary').click()")
        assert js("results.querySelector('details.dictionary').open")
        assert js("secondaryResults.querySelector('details.dictionary')?.open===false")
        js("resetLookupGrid()")
        window.open_collapse_settings()
        wait_until(lambda:js("!!document.querySelector('[data-collapse-path] input')"))
        assert js("[...document.querySelectorAll('[data-collapse-path]')].find(row=>row.dataset.collapsePath==="+json.dumps(collapse_path)+").querySelector('input').checked")
        js("[...document.querySelectorAll('[data-collapse-path]')].find(row=>row.dataset.collapsePath==="+json.dumps(collapse_path)+").querySelector('input').click()")
        wait_until(lambda:not window.popup_config.values['main_collapsed_paths'])
        js('closeSettings()')
        assert window.db.execute('SELECT enabled FROM dictionaries WHERE id=99').fetchone()[0]==0
        window.hover_worker.submit(json.dumps([{'text':'先生','length':2}]))
        wait_until(lambda:window.hover_worker.pending is None)
        assert 'pitch-graph' in window.popup_markup and '[3]' in window.popup_markup
        assert 'Test frequency' in window.popup_markup and '>42<' in window.popup_markup
        window.web.grab().save('/tmp/ukijiten-search-metadata.png')
        # Popup switches affect only the nested view, including its pitch accents.
        main_selection=window.metadata_selection()
        window.open_popup_settings()
        js("document.querySelector('[data-metadata-key=frequency_paths]').click();document.querySelector('[data-metadata-key=pitch_paths]').click()")
        wait_until(lambda:window.popup_metadata_selection()==((),()))
        assert window.metadata_selection()==main_selection
        js('closeSettings()');pump_for(.15)
        previous_popup_generation=window.popup_generation
        window.hover_worker.submit(json.dumps([{'text':'先生','length':2}]))
        wait_until(lambda:window.popup_generation>previous_popup_generation)
        assert 'pitch-graph' not in window.popup_markup and 'frequency-value' not in window.popup_markup
        window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        wait_until(lambda:js("!!document.querySelector('.entry .pitch-graph') && !!document.querySelector('.entry .frequency-value')"))
        pump_for(.15)
        window.hover_popup.grab().save('/tmp/nhk-pitch-popup.png')
        with window.db:
            window.db.execute("INSERT INTO dictionaries(id,title,path,enabled,sort_order,has_frequency,has_pitch) VALUES(100,'Extra source','extra.zip',0,100,1,1)")
            window.db.execute('INSERT INTO term_metadata VALUES(?,?,?,?)',(100,'先生','freq','84'))
            window.db.execute('INSERT INTO term_metadata VALUES(?,?,?,?)',(100,'先生','pitch',json.dumps({'reading':'せんせい','pitches':[{'position':0}]})))
        window.open_manager()
        wait_until(lambda:js("!!document.getElementById('dictionary-popup-settings')"))
        assert not js("document.getElementById('inline-settings').textContent.includes('Entry metadata')")
        js("document.getElementById('dictionary-audio').click()")
        wait_until(lambda:js("!document.querySelector('.audio-folder').disabled"))
        assert js("""(() => {
            const headers = [...document.querySelectorAll('.dictionary-word-settings > details[open] > summary')];
            return headers.map(el => el.textContent).join(',') === 'Audio,UkiAnki' &&
                getComputedStyle(headers[0]).font === getComputedStyle(headers[1]).font &&
                !!document.querySelector('.dictionary-word-settings .audio-fields');
        })()""")
        js("document.querySelector('.metadata-selector[data-kind=frequency]').open=true")
        assert js("document.querySelector('.metadata-selector[data-kind=frequency] .popup-order-buttons button').getBoundingClientRect().width")<=30

        assert not js("!!document.querySelector('#inline-settings .dictionary-back-icon')")
        js("document.querySelector('[data-metadata-key=main_frequency_paths][data-path=\"extra.zip\"]').click();document.querySelector('[data-metadata-key=main_pitch_paths][data-path=\"extra.zip\"]').click();for(const kind of ['frequency','pitch'])document.querySelector('.metadata-selector[data-kind='+kind+'] .metadata-source-row[data-path=\"extra.zip\"] button').click()")
        wait_until(lambda:window.metadata_selection()[0][0]=='extra.zip' and window.metadata_selection()[1][0]=='extra.zip')
        js('closeSettings()');window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        wait_until(lambda:js("document.querySelectorAll('.entry .pitch-row .pitch-source').length>=2"))
        assert js("document.querySelector('.entry .frequency-value').textContent")=='84'
        assert js("(()=>{const rows=document.querySelector('.entry .pitch-row').children;return rows.length===2&&Math.abs(rows[0].getBoundingClientRect().y-rows[1].getBoundingClientRect().y)<2;})()")
        assert js("""(()=>{
          for(const selector of ['.frequency-row','.pitch-row']){
            const row=document.querySelector('.entry '+selector),saved=row.style.cssText;
            row.style.width='180px';
            const children=[...row.children],style=getComputedStyle(row);
            const wraps=children.some(child=>child.getBoundingClientRect().top>children[0].getBoundingClientRect().top+5);
            const fits=row.scrollWidth<=row.clientWidth+1;
            row.style.cssText=saved;
            if(style.flexWrap!=='wrap'||!wraps||!fits)return false;
          }
          return true;
        })()""")
        js('motion.auto_fade=false;setWindowActive(true);showPanel()')
        QTest.qWait(600);window.web.repaint();window.web.grab().save('/tmp/ukijiten-ordered-pitch-row.png')
        window.open_popup_settings()
        wait_until(lambda:js("!!document.querySelector('.popup-heading')"))
        assert js("document.querySelector('.popup-heading button').title")=='Back to Dictionaries'
        assert js("document.querySelector('[data-section=popup-scanning] > summary').textContent")=='Scanning'
        js("for(const input of document.querySelectorAll('[data-metadata-key]'))if(!input.checked)input.click();for(const kind of ['frequency','pitch'])document.querySelector('.metadata-selector[data-kind='+kind+'] .metadata-source-row[data-path=\"extra.zip\"] button').click()")
        wait_until(lambda:window.popup_metadata_selection()[0][0]=='extra.zip' and window.popup_metadata_selection()[1][0]=='extra.zip')
        js('closeSettings()');window.hover_worker.submit(json.dumps([{'text':'先生','length':2}]))
        wait_until(lambda:window.hover_worker.pending is None)
        assert window.popup_markup.index('Extra source pitch accent')<window.popup_markup.index('NHK-pitch pitch accent')
        # Main settings expose independent entry sizes, persisted and applied to both views.
        window.open_settings()
        wait_until(lambda:js("!!document.querySelector('[data-setting=font_headword] input[type=number]')"))
        assert js("getComputedStyle(document.getElementById('toolbar')).opacity") == '1'
        assert js("!!(document.querySelector('.settings-source-buttons').compareDocumentPosition(document.querySelector('[data-setting=font_headword]'))&Node.DOCUMENT_POSITION_FOLLOWING)")
        assert js("!!(document.querySelector('[data-setting=font_frequency]').compareDocumentPosition(document.querySelector('[data-setting=font_pitch]'))&Node.DOCUMENT_POSITION_FOLLOWING)")
        assert not js("document.getElementById('inline-settings').textContent.includes('Manage dictionaries')")
        js("document.querySelector('[data-section=main-entry-text-size]').open=true")
        # At either writing direction's left limit the sample must meet the
        # controls, including the text inside the vertical definition.
        assert js("""(() => {
            const preview=document.querySelector('.settings-font-example');
            const entry=preview.querySelector('.entry'), grid=preview.previousElementSibling;
            const section=preview.closest('.settings-section'), oldWidth=section.style.width;
            try {
                section.style.width='940px';
                const guide=preview.getBoundingClientRect();
                const bounds=grid.getBoundingClientRect();
                if (Math.abs(bounds.right-guide.left)>1 || Math.abs(bounds.top-guide.top)>1 ||
                    Math.abs(bounds.bottom-guide.bottom)>1 ||
                    !parseFloat(getComputedStyle(preview,'::before').borderLeftWidth)) return false;
                for (const vertical_entries of [false,true]) {
                    const settings={...motion,vertical_entries,entry_column_characters:18,
                        entry_position_vertical:0,entry_position_horizontal:0};
                    applyEntryFonts(settings);
                    fitVerticalEntries();
                    const text=document.createRange();
                    text.selectNodeContents(entry.querySelector(vertical_entries ? 'blockquote' : 'h3'));
                    if (Math.abs(text.getBoundingClientRect().left-guide.left)>30) return false;
                    applyEntryPosition({...settings,entry_position_vertical:100,entry_position_horizontal:100});
                    if (Math.abs(entry.getBoundingClientRect().right-guide.right)>1) return false;
                }
                section.style.width='460px';
                const narrow=preview.getBoundingClientRect(), controls=grid.getBoundingClientRect();
                return narrow.top>=controls.bottom && Math.abs(narrow.left-controls.left)<1;
            } finally {
                section.style.width=oldWidth;
                applyEntryFonts(motion);
            }
        })()""")
        assert js("document.querySelector('[data-section=main-entry-text-size]').parentElement.querySelector('[data-setting]').dataset.setting")=='font_family'
        assert js("document.querySelector('[data-setting=font_headword] span').textContent.endsWith('Headword (px)')")
        assert js("[...document.querySelectorAll('[data-setting=font_family] optgroup')].some(group=>group.label==='Chinese · Simplified')")
        js("const entryFont=document.querySelector('[data-setting=font_family] select');entryFont.value='Yomogi';entryFont.dispatchEvent(new Event('change',{bubbles:true}))")
        wait_until(lambda:window.settings['font_family']=='Yomogi')
        assert floating.load_settings()['font_family']=='Yomogi'
        js("document.fonts.load('16px Yomogi','日本語').then(()=>window.entryFontLoaded=true)")
        wait_until(lambda:js('!!window.entryFontLoaded'))
        assert js("document.fonts.check('16px Yomogi','日本語')")
        QTest.qWait(150);window.web.grab().save('/tmp/ukijiten-compact-settings.png')


        for key,value in [('font_headword',34),('font_definition',19),('font_example',17),('font_frequency',16),('font_pitch',18)]:
            js("(()=>{const input=document.querySelector('[data-setting="+key+"] input[type=number]');input.value="+str(value)+";input.dispatchEvent(new Event('input',{bubbles:true}));})()")
            wait_until(lambda key=key,value=value:window.settings[key]==value)
        assert js("getComputedStyle(document.querySelector('.settings-font-example h3')).fontSize")=='34px'
        assert js("getComputedStyle(document.querySelector('.settings-font-example .frequency-row')).fontSize")=='16px'
        assert js("getComputedStyle(document.querySelector('.settings-font-example .pitch-row')).fontSize")=='18px'
        for part,selector in [('headword','h3'),('reading','.reading'),('definition','.definition'),('example','.example-sentence'),('frequency','.frequency-value'),('pitch','.pitch-word')]:
            js("(()=>{const row=document.querySelector('[data-setting=font_"+part+"]');row.querySelector('input[type=checkbox]').click();const picker=row.querySelector('input[type=color]');picker.value='#34ab56';picker.dispatchEvent(new Event('input'));})()")
            wait_until(lambda part=part:window.settings['entry_override_'+part] and floating.load_settings()['entry_color_'+part]=='#34ab56')
            assert js("getComputedStyle(document.querySelector('.settings-font-example "+selector+"')).color")=='rgb(52, 171, 86)'
        js("document.querySelector('[data-entry-color=headword]').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#bb3344'))
        wait_until(lambda:js("getComputedStyle(document.querySelector('.settings-font-example h3')).color")=='rgb(187, 51, 68)')
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None)
        assert window.settings['entry_color_headword']=='#34ab56'
        for part in ('headword','reading','definition','example','frequency','pitch'):
            js("document.querySelector('[data-setting=font_"+part+"] input[type=checkbox]').click()")
            wait_until(lambda part=part:not window.settings['entry_override_'+part])
        assert js("getComputedStyle(document.querySelector('.settings-font-example h3')).color")!='rgb(52, 171, 86)'
        assert not js("!!document.querySelector('.font-presets')")
        # Entry color presets are separate from the old layout snapshots.
        js("document.querySelector('.palette-save').click()")
        wait_until(lambda:js("document.querySelectorAll('[data-font-preset]').length") == 1)
        initial = js("document.querySelector('[data-font-preset]').dataset.fontPreset")
        js("""(() => {
            const picker = document.querySelector('[data-entry-color=headword]');
            picker.parentElement.querySelector('.entry-color-toggle').click();
            picker.value = '#ee3322';
            picker.dispatchEvent(new Event('input'));
            document.querySelector('.palette-save').click();
        })()""")
        wait_until(lambda:js("document.querySelectorAll('[data-font-preset]').length") == 2)
        assert js("""(() => {
            const buttons = document.querySelectorAll('[data-font-preset]');
            const background = getComputedStyle(buttons[1]).backgroundImage;
            return background.includes('linear-gradient') && background.includes('238, 51, 34') && background.includes('52, 171, 86');
        })()""")
        js("document.querySelector('.palette-strip').scrollIntoView({block:'center',behavior:'instant'})")
        QTest.qWait(120)
        points = json.loads(js("""JSON.stringify(Array.from(document.querySelectorAll('[data-font-preset]'), b=>{
            const r=b.getBoundingClientRect();return [Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)];
        }))"""))
        target = window.web.focusProxy()
        QTest.mouseMove(target,QPoint(*points[0]))
        QTest.mousePress(target,Qt.MouseButton.LeftButton,pos=QPoint(*points[0]))
        QTest.mouseMove(target,QPoint(*points[1]),60)
        QTest.mouseRelease(target,Qt.MouseButton.LeftButton,pos=QPoint(*points[1]))
        wait_until(lambda:js("document.querySelector('.palette-strip button:last-child').dataset.fontPreset") == initial)
        assert not js("!!document.querySelector('.palette-menu:popover-open')")
        assert json.loads((root/'entry-colors.json').read_text())[1]['id'] == initial
        js("document.querySelector('.palette-strip button:last-child').click();document.querySelector('.palette-menu [data-command=load]').click()")
        wait_until(lambda:not window.settings['entry_override_headword'] and window.settings['entry_color_headword']=='#34ab56')
        assert window.settings['font_headword'] == 34
        wait_until(lambda:js("document.querySelector('[data-entry-color=headword]').disabled"))
        js("document.querySelector('.palette-strip button').click();document.querySelector('.palette-menu [data-command=delete]').click()")
        wait_until(lambda:js("document.querySelectorAll('[data-font-preset]').length") == 1)
        assert js("document.querySelector('[data-font-preset]').dataset.fontPreset") == initial
        js('closeSettings()');window.search('先生')
        wait_until(lambda:window.lookup_worker.pending is None)
        assert js("getComputedStyle(document.querySelector('.entry h3')).fontSize")=='34px'
        assert js("getComputedStyle(document.querySelector('.entry .definition')).fontSize")=='19px'
        assert js("getComputedStyle(document.querySelector('.entry .frequency-row')).fontSize")=='16px'
        assert js("getComputedStyle(document.querySelector('.entry .pitch-row')).fontSize")=='18px'
        assert js("getComputedStyle(document.querySelector('.entry h3')).fontFamily").startswith('Yomogi')
        assert not js("getComputedStyle(document.querySelector('#toolbar')).fontFamily").startswith('Yomogi')
        window.open_popup_settings()
        wait_until(lambda:js("!!document.getElementById('popup-background_color')"))
        js("document.querySelector('[data-section=popup-popup]').open=true")
        wait_until(lambda:js("!!document.querySelector('.popup-sample iframe')?.contentDocument?.querySelector('#popup-background')"))
        js("document.getElementById('popup-match_pane').click()")
        wait_until(lambda:not window.popup_config.values['match_pane'])
        js("const dimmer=document.getElementById('popup-image_dim');dimmer.value=75;dimmer.dispatchEvent(new Event('input'))")
        wait_until(lambda:window.popup_config.values['image_dim']==75)
        assert js("Number(document.querySelector('.popup-sample iframe').contentDocument.querySelector('#popup-background').style.opacity)<=.25")
        js("const popupColor=document.getElementById('popup-background_color');popupColor.value='#d9efd8';popupColor.dispatchEvent(new Event('change'))")
        wait_until(lambda:window.popup_config.values['background_color']=='#d9efd8')
        js("document.getElementById('popup-background_color').click()")
        wait_until(lambda:window.color_dialog is not None)
        window.color_dialog.setCurrentColor(QColor('#314159'))
        wait_until(lambda:window.popup_config.values['background_color']=='#314159')
        window.color_dialog.reject()
        wait_until(lambda:window.color_dialog is None and window.popup_config.values['background_color']=='#d9efd8')
        js('closeSettings()');window.hover_worker.submit(json.dumps([{'text':'先生','length':2}]))
        wait_until(lambda:window.hover_worker.pending is None)
        popup_appearance=[]
        window.hover_popup.page().runJavaScript("JSON.stringify([getComputedStyle(document.body).backgroundColor,getComputedStyle(document.querySelector('article h2')).fontSize,getComputedStyle(document.querySelector('article h2')).fontFamily])",popup_appearance.append)
        wait_until(lambda:bool(popup_appearance))
        appearance=json.loads(popup_appearance[0])
        assert appearance[:2]==['rgb(217, 239, 216)','34px'] and appearance[2].startswith('Yomogi'),popup_appearance
        window.update_preference('font_family','Noto Sans CJK SC')
        assert floating.load_settings()['font_family']=='Noto Sans CJK SC'
        window.update_preference('font_family','')
        wait_until(lambda:js("!document.documentElement.style.getPropertyValue('--entry-font-family')"))
        # Moving between Ukijiten's windows leaves the popup available for dragging.
        js("document.getElementById('lookup-area').dispatchEvent(new PointerEvent('pointerleave'));window.dispatchEvent(new Event('blur'))")
        QApplication.sendEvent(window.hover_popup,QEvent(QEvent.Type.Leave));window.bridge.hide_hover()
        QTest.qWait(800)
        assert window.hover_popup.isVisible()
        position=window.hover_popup.pos()
        window.bridge.popup_drag_start(100,100);window.popup_system_move=False
        window.bridge.popup_drag_move(140,130);window.bridge.popup_drag_end()
        assert window.hover_popup.pos()==position+QPoint(40,30)
        window.update_popup_content()
        assert window.hover_popup.pos()==position+QPoint(40,30)
        window.open_popup_settings()
        wait_until(lambda:js("!!document.getElementById('popup-opacity')"))
        js("document.getElementById('popup-opacity').value=45;document.getElementById('popup-opacity').dispatchEvent(new Event('input'))")
        wait_until(lambda:window.popup_config.values['opacity']==45)
        opacity=[];window.hover_popup.page().runJavaScript('getComputedStyle(document.body).backgroundColor',opacity.append)
        wait_until(lambda:bool(opacity))
        assert opacity[0]=='rgba(217, 239, 216, 0.45)',opacity
        from time import monotonic
        window.last_popup_press=monotonic();window.global_popup_click(window.last_popup_press)
        QTest.qWait(250);assert window.hover_popup.isVisible()
        QTest.qWait(80);window.global_popup_click(monotonic())
        QTest.qWait(250);assert not window.hover_popup.isVisible()
        window.show_hover_results('',[('先生','せんせい','["Teacher"]',1,'Word fixture')],'')
        wait_until(lambda:window.hover_popup.isVisible())
        window.popup_application_state(Qt.ApplicationState.ApplicationInactive)
        assert not window.hover_popup.isVisible()
        js('closeSettings()')
        # Preserve the user's chosen avatar share across orientation, images, saves and window sizes.
        window.resize(1000,800);QTest.qWait(100)
        avatar_index=window.splitter.indexOf(window.avatar)
        window.splitter.setSizes([400,600] if avatar_index==0 else [600,400]);window.splitter_moved()
        ratio=window.settings['splitter_ratio']
        for _ in range(4):
            window.rotate_panes();QTest.qWait(80)
            assert abs(window.settings['splitter_ratio']-ratio)<.001
            sizes=window.splitter.sizes()
            assert abs(sizes[window.splitter.indexOf(window.avatar)]/sum(sizes)-ratio)<.015
        window.flip_horizontal();QTest.qWait(100)
        assert js("document.getElementById('avatar-toggle').dataset.side")==('right' if window.settings['avatar_right'] else 'left')
        window.avatar.set_image(str(second));QTest.qWait(100);window.save_preferences()
        assert abs(window.settings['splitter_ratio']-ratio)<.001
        assert abs(floating.load_settings()['splitter_ratio']-ratio)<.001
        window.open_settings()
        wait_until(lambda:js("!!document.getElementById('avatar-toggle')"))
        assert js("document.getElementById('remove-avatar-folder').parentElement.classList.contains('folder-picker-control')")
        assert js("document.getElementById('lookup-add-row').nextElementSibling.id==='lookup-close-extras'")
        assert js("document.getElementById('avatar-toggle').textContent")==''
        old_sizes=window.splitter.sizes()
        js("document.getElementById('avatar-image-toggle').click()")
        wait_until(lambda:window.settings['avatar_hidden'])
        QTest.qWait(80)
        assert window.avatar.isVisible() and window.avatar.pixmap().isNull()
        assert window.splitter.sizes()==old_sizes
        js("document.getElementById('avatar-image-toggle').click()")
        wait_until(lambda:not window.settings['avatar_hidden'])
        assert not window.avatar.display_pixmap().isNull()

        before_close=window.splitter.sizes()[window.splitter.indexOf(window.avatar)]
        js("document.getElementById('avatar-toggle').click()")
        wait_until(lambda:not window.settings['avatar_enabled'])
        animation=window.side_pane_animation
        animation.pause()
        animation.setCurrentTime(animation.duration()//2)
        assert 0<window.splitter.sizes()[window.splitter.indexOf(window.avatar)]<before_close
        assert .45<window.avatar.pane_opacity<.55
        animation.resume()
        wait_until(lambda:not window.settings['avatar_enabled'] and not window.avatar.isVisible())
        assert window.avatar.movie is None and window.avatar.original.isNull()
        assert window.avatar.display_pixmap().isNull() and not window.avatar_timer.isActive()
        QTest.qWait(150)
        assert window.web.width()>=window.splitter.width()-2
        window.settings['auto_fade']=True;window.panel_visible=False
        window.apply_panel_input_mask()
        mask=window.windowHandle().mask()
        assert mask.contains(QPoint(window.width()-1,window.height()//2))
        assert not mask.contains(QPoint(window.width()//2,window.height()//2))
        window.focus_timer.stop()
        js("motion.auto_fade=true;panelHovered=false;imageHovered=false;windowActive=false;setPanelVisible(false)")
        wait_until(lambda:not window.panel_visible)
        center=QPoint(window.width()//2,window.height()//2)
        QApplication.sendEvent(window,QEnterEvent(QPointF(center),QPointF(center),QPointF(window.mapToGlobal(center))))
        QTest.qWait(80)
        assert not window.panel_visible
        edge=QPoint(window.width()-1,window.height()//2)
        QApplication.sendEvent(window,QEnterEvent(QPointF(edge),QPointF(edge),QPointF(window.mapToGlobal(edge))))
        wait_until(lambda:window.panel_visible)
        assert window.windowHandle().mask().isEmpty()
        window.focus_timer.start()

        window.settings['auto_fade']=False;window.apply_panel_input_mask()
        assert window.windowHandle().mask().isEmpty()
        window.panel_visible=True;window.settings['auto_fade']=False
        js('motion.auto_fade=false;showPanel()')

        assert abs(window.settings['splitter_ratio']-ratio)<.001
        js("document.getElementById('avatar-toggle').click()")
        wait_until(lambda:window.settings['avatar_enabled'] and window.avatar.isVisible())
        animation=window.side_pane_animation
        animation.pause()
        animation.setCurrentTime(animation.duration()//3)
        opacity=window.avatar.pane_opacity
        assert 0<opacity<.5
        assert not window.avatar.display_pixmap().isNull()
        pixmap_key=window.avatar.display_pixmap().cacheKey()
        animation.setCurrentTime(animation.duration()//2)
        assert opacity<window.avatar.pane_opacity<1
        if window.avatar.movie is None:
            assert window.avatar.display_pixmap().cacheKey()==pixmap_key
        opacity=window.avatar.pane_opacity
        window.update_preference('avatar_enabled',False)
        assert window.avatar.pane_opacity==opacity
        window.update_preference('avatar_enabled',True)
        assert window.avatar.pane_opacity==opacity
        wait_until(lambda:window.side_pane_animation.state()!=QPropertyAnimation.State.Running)
        assert window.avatar.pane_opacity==1
        sizes=window.splitter.sizes()
        assert abs(sizes[window.splitter.indexOf(window.avatar)]/sum(sizes)-ratio)<.015

        # The shared native editor exports copies, keeps the splitter share,
        # and gives avatar/background independent automatic mirror settings.
        edit_source=root/'editable.png';editable=QImage(80,160,QImage.Format.Format_RGBA8888);editable.fill(QColor(70,140,220,110));editable.save(str(edit_source));original_bytes=edit_source.read_bytes()
        def apply_image_dialog(dialog):
            dialog.transform_image('horizontal');dialog.output_width.setValue(160)
            dialog.fill.setChecked(True);dialog.auto_sides.setChecked(True);dialog.auto_vertical.setChecked(True)
            return floating.QDialog.DialogCode.Accepted
        saved_ratio=window.settings['splitter_ratio']
        with patch.object(floating.ImageEditDialog,'exec',apply_image_dialog):
            window.edit_image(str(edit_source),'avatar');window.edit_image(str(edit_source),'background')
        assert edit_source.read_bytes()==original_bytes
        assert window.settings['avatar_fill_pane'] and window.settings['background_auto_mirror_sides']
        assert abs(window.settings['splitter_ratio']-saved_ratio)<.001
        assert QImage(window.settings['avatar']).pixelColor(0,0).alpha()==110
        window.flip_horizontal();QTest.qWait(60)
        assert window.settings['avatar_mirror_x'] and window.settings['background_mirror_x']
        assert js("getComputedStyle(document.documentElement).getPropertyValue('--background-scale-x').trim()")=='-1'
        window.toggle_avatar_vertical_position();QTest.qWait(60)
        assert not window.settings['avatar_mirror_x'] and not window.settings['background_mirror_x']
        assert abs(window.settings['splitter_ratio']-saved_ratio)<.001
        window.settings['background_auto_mirror_sides']=False
        window.flip_horizontal();QTest.qWait(60)
        assert window.settings['avatar_mirror_x'] and not window.settings['background_mirror_x']

        # Editing the displayed folder image must preserve the cycle and remember
        # the original -> edited association across removal, restart and selection.
        avatar_folder=root/'avatar-cycle';avatar_folder.mkdir()
        for name,color in [('a.png','red'),('b.png','blue')]:
            image=QImage(80,160,QImage.Format.Format_RGBA8888);image.fill(QColor(color));image.save(str(avatar_folder/name))
        window.update_preference('avatar_folder',str(avatar_folder))
        source=str(avatar_folder/'a.png');assert window.settings['avatar']==source
        cycle_index=window.avatar_index
        def crop_cycle_image(dialog):
            from PySide6.QtCore import QRectF
            assert not window.avatar_timer.isActive()
            dialog.canvas.crop=QRectF(10,20,40,80);dialog.crop_check.setChecked(True);dialog.crop_changed()
            return floating.QDialog.DialogCode.Accepted
        with patch.object(floating.ImageEditDialog,'exec',crop_cycle_image):window.bridge.edit_current_image('avatar')
        edited=window.settings['avatar']
        assert edited!=source and (QImage(edited).width(),QImage(edited).height())==(40,80)
        assert window.settings['avatar_folder']==str(avatar_folder) and window.avatar_timer.isActive()
        assert window.avatar_index==cycle_index
        window.next_avatar();assert window.settings['avatar']==str(avatar_folder/'b.png')
        window.configure_avatar_rotation()
        assert window.settings['avatar']==str(avatar_folder/'b.png')
        window.next_avatar();assert window.settings['avatar']==edited
        window.update_preference('avatar_folder','')
        window.image_edits=floating.ImageEditLibrary(root)
        window.update_preference('avatar_folder',str(avatar_folder))
        assert window.settings['avatar']==edited and window.avatar_timer.isActive()
        def cancel_saved_crop(dialog):
            assert dialog.specification()['crop']==[10,20,40,80]
            assert not window.avatar_timer.isActive()
            return floating.QDialog.DialogCode.Rejected
        with patch.object(floating.ImageEditDialog,'exec',cancel_saved_crop):window.bridge.edit_current_image('avatar')
        assert window.avatar_timer.isActive() and window.settings['avatar']==edited
        window.update_preference('avatar_folder','')
        with patch.object(floating.ImageEditDialog,'exec',cancel_saved_crop):window.edit_image(source,'avatar')
        assert window.settings['avatar_hidden']
        def accept_saved_crop(dialog):
            cancel_saved_crop(dialog)
            return floating.QDialog.DialogCode.Accepted
        with patch.object(floating.QFileDialog,'getOpenFileName',return_value=(source,'')),patch.object(floating.ImageEditDialog,'exec',accept_saved_crop):window.bridge.choose_image()
        assert window.settings['avatar']==edited and not window.avatar_timer.isActive()

        # Translation uses the same pane and keeps local detection/network work
        # off the UI thread. Stub model generation to avoid external charges.
        original_translate=floating.translate;original_models=floating.load_models
        translation_calls=[]
        floating.translate=lambda settings,text,target,cancelled:translation_calls.append((text,target)) or {'translation':'This is a translation test.','source_language':'Japanese'}
        floating.load_models=lambda provider,profile:['test-model']
        window.resize(1600,820);app.processEvents()
        assert js("document.getElementById('reading-stats-button').nextElementSibling.id")=='translation-button'
        js("document.getElementById('translation-button').click()")
        wait_until(lambda:js("!!document.querySelector('.translation-pane')"))
        assert not js("document.querySelector('.translation-connection').open")
        assert js("document.querySelectorAll('.translation-editor textarea').length")==2
        assert js("document.getElementById('translation-run').textContent")=='Translate (Ctrl+Enter)'
        assert js("parseFloat(getComputedStyle(document.querySelector('.translation-shortcut')).fontSize)<parseFloat(getComputedStyle(document.getElementById('translation-run')).fontSize)*.75")
        js("const translationInput=document.getElementById('translation-input');translationInput.value='これは翻訳のテストです。';translationInput.dispatchEvent(new Event('input'));document.getElementById('translation-load-models').click()")
        wait_until(lambda:js("document.getElementById('translation-source-language').textContent==='Japanese'"))
        wait_until(lambda:js("document.getElementById('translation-model').value==='test-model'"))
        js("document.getElementById('translation-model').value='edited-model';document.getElementById('translation-model').dispatchEvent(new Event('input'));document.getElementById('translation-input').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',ctrlKey:true,bubbles:true}))")
        wait_until(lambda:js("document.getElementById('translation-output').value==='This is a translation test.'"))
        assert len(translation_calls)==1
        js("document.getElementById('translation-output').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',ctrlKey:true,bubbles:true}))")
        wait_until(lambda:len(translation_calls)==2 and not js('translationState.busy'))
        assert window.translator.settings.profile()[1]['model']=='edited-model'
        assert js("(()=>{const boxes=[...document.querySelectorAll('.translation-editor')].map(e=>e.getBoundingClientRect());return Math.abs(boxes[0].top-boxes[1].top)<1&&boxes[1].left>boxes[0].right;})()")
        js("document.getElementById('translation-copy').click()")
        wait_until(lambda:QApplication.clipboard().text()=='This is a translation test.')
        window.web.grab().save('/tmp/ukijiten-translation-wide.png')
        window.resize(510,820);QTest.qWait(120)
        assert js("(()=>{const boxes=[...document.querySelectorAll('.translation-editor')].map(e=>e.getBoundingClientRect());return Math.abs(boxes[0].top-boxes[1].top)<1;})()")
        js("document.getElementById('translation-layout').click()")
        wait_until(lambda:window.translator.settings.values['layout']=='rows')
        assert js("(()=>{const boxes=[...document.querySelectorAll('.translation-editor')].map(e=>e.getBoundingClientRect());return boxes[1].top>boxes[0].bottom&&Math.abs(boxes[0].left-boxes[1].left)<1;})()")
        window.web.grab().save('/tmp/ukijiten-translation-narrow.png')
        js("closeSettings();document.getElementById('translation-button').click()")
        wait_until(lambda:js("document.getElementById('translation-input')?.value==='これは翻訳のテストです。'"))
        assert js("document.querySelector('.translation-editors').dataset.layout")=='rows'
        assert js("document.getElementById('translation-output').value")=='This is a translation test.'
        js('closeSettings()');window.resize(990,670)
        floating.translate=original_translate;floating.load_models=original_models

        # Native character banks support main and nested headword clicks without
        # replacing the underlying word search, including supplementary hanzi.
        character_zip=root/'characters.zip'
        with zipfile.ZipFile(character_zip,'w') as archive:
            archive.writestr('index.json',json.dumps({'title':'Character fixture','format':3}))
            archive.writestr('kanji_bank_1.json',json.dumps([
                ['先','セン','さき','',['precede'],{'strokes':'6'}],
                ['𠮟','chì','','',['Supplementary hanzi'],{}]],ensure_ascii=False))
            archive.writestr('kanji_meta_bank_1.json',json.dumps([['先','freq',25]]))
        manager_module.Importer([character_zip]).run()
        with window.db:window.db.execute('UPDATE dictionaries SET enabled=1')
        js("closeSettings();query.value='先生';app.search(query.value)")
        wait_until(lambda:js("!!results.querySelector('h3 [data-character=先]')"))
        js("results.querySelector('h3 [data-character=先]').click()")
        wait_until(lambda:js("!!results.querySelector('.character-page')"))
        assert window.query=='先生' and js("results.textContent.includes('precede') && results.textContent.includes('25')")
        assert not window.hover_popup or not window.hover_popup.isVisible()
        js("results.querySelector('.lookup-detail-back').click()")
        assert js("!!results.querySelector('h3 [data-character=先]')") and window.query=='先生'
        assert not js("!!results.querySelector('a[data-source-id]')")
        window.show_hover_results('',[('先生','せんせい','["Teacher"]',1,'Word fixture')],'')
        wait_until(lambda:window.popup_ready and window.hover_popup.isVisible())
        def popup_js(code):
            value=[];window.hover_popup.page().runJavaScript(code,value.append)
            wait_until(lambda:bool(value));return value[0]
        wait_until(lambda:popup_js("!!document.querySelector('h2 [data-character=先]')"))
        assert popup_js("!!document.querySelector('h2 .word-audio') && !!document.querySelector('h2 .word-add')")
        compact_actions = """Array.from(document.querySelectorAll('.word-buttons button.word-button'),
            button => button.offsetWidth === 24 && button.offsetHeight === 24).filter(Boolean).length >= 2"""
        assert popup_js(compact_actions)
        assert window.hover_popup.close()
        assert not window.hover_popup.isVisible() and not window.popup_requested
        assert popup_js("!document.getElementById('content').childElementCount")
        window.show_hover_results('',[('先生','せんせい','["Teacher"]',1,'Word fixture')],'')
        wait_until(lambda:popup_js("!!document.querySelector('h2 [data-character=先]')"))
        popup_js("document.querySelector('h2 [data-character=先]').click()")
        wait_until(lambda:js("!!results.querySelector('.character-page')"))
        assert not window.hover_popup.isVisible()
        assert not window.popup_markup and not window.popup_history
        assert popup_js("!document.getElementById('content').childElementCount")
        js("results.querySelector('.lookup-detail-back').click()")
        window.bridge.kanji_lookup('𠮟',100,100,False)
        wait_until(lambda:js("results.textContent.includes('Supplementary hanzi')"))
        js("results.querySelector('.lookup-detail-back').click()")
        assert js("!!results.querySelector('h3 [data-character=先]')")

        # Drive the entry controls through the real WebChannel without writing to Anki.
        assert js(compact_actions)
        voices = root/'voices'
        voices.mkdir()
        (voices/'先生.opus').write_bytes(b'test recording')
        word_audio.save_preferences(root, {'addon': False, 'follow': True, 'anki_target': 'connect',
            'sources': [{'type': 'folder', 'path': str(voices), 'name': 'Sample'}]})
        profile = {'anki': {'cardFormats': [{'name': 'Default', 'type': 'term',
            'deck': 'Test deck', 'model': 'Test note', 'fields': {
            'Expression': '{expression}', 'Sound': '{audio}'}}]}}
        with patch('word_actions.overlay_profile',return_value=profile), \
                patch('word_audio.anki_request',side_effect=[[True],321]) as anki, \
                patch.object(window,'browse_anki_note') as browse_note:
            js("""results.querySelector('h3 .word-audio').dispatchEvent(
                new MouseEvent('contextmenu',{bubbles:true,cancelable:true}))""")
            wait_until(lambda:js("!!document.querySelector('.recording-menu .word-pin')"))
            js("document.querySelector('.recording-menu .word-pin').click();closeWordMenu()")
            js("results.querySelector('h3 .word-add').click()")
            wait_until(lambda:js("!!results.querySelector('h3 .word-browse')"))
            note = anki.call_args.kwargs['note']
            assert note['deckName']=='Test deck' and note['modelName']=='Test note'
            assert note['fields']['Expression']=='先生'
            assert base64.b64decode(note['audio'][0]['data'])==b'test recording'
            js("results.querySelector('h3 .word-browse').click()")
            wait_until(lambda:browse_note.called)
            browse_note.assert_called_once_with(321)
            assert [call.args[1] for call in anki.call_args_list]==['canAddNotes','addNote']

        window.open_manager()
        wait_until(lambda:js("document.querySelectorAll('[data-character-source]').length") == 2)
        for previous, target in [('connect', 'private'), ('private', 'connect')]:
            js("document.getElementById('dictionary-audio').click()")
            wait_until(lambda:js("!!document.querySelector('.audio-anki-target:enabled')"))
            assert js("document.querySelector('.audio-anki-target').value")==previous
            assert js("document.querySelector('.audio-anki-target option').textContent")=='UkiAnki'
            js(f"(()=>{{const s=document.querySelector('.audio-anki-target');s.value='{target}';s.dispatchEvent(new Event('change'));}})()")
            wait_until(lambda:word_audio.load_preferences(root,False)['anki_target']==target)
            js("closeSettings()")
            window.open_manager()
            wait_until(lambda:js("!!document.getElementById('dictionary-audio')"))
        assert js("!!document.getElementById('dictionary-import-status').previousElementSibling.querySelector('#dictionary-add')")
        assert not js("!!document.querySelector('#main-dictionary-list [data-id=\"'+"+str(window.db.execute('SELECT id FROM dictionaries WHERE path=?',(str(character_zip),)).fetchone()[0])+"+'\"]')")
        js("closeSettings();resetLookupGrid()")
        assert js("lookupCells.get(0).pick.getClientRects().length") == 0
        js("document.getElementById('lookup-split').click();document.getElementById('lookup-add-row').click()")
        wait_until(lambda:js("!!document.querySelector('.lookup-grid-divider[data-axis=row]')"))
        assert js("(()=>{const d=document.querySelector('.lookup-grid-divider[data-axis=column]'),s=getComputedStyle(d,'::after');return Math.abs(parseFloat(s.height)/d.getBoundingClientRect().height-.75)<.01;})()")
        assert js("[...lookupCells.values()].filter(cell=>!cell.root.hidden).every(cell=>cell.top.parentElement===cell.root&&cell.top.getBoundingClientRect().width<=24)")
        assert js("(()=>{const segments=[...document.querySelector('.lookup-grid-divider[data-axis=row]').children];const line=segments[0].getBoundingClientRect(),search=lookupCells.get(0).root.getBoundingClientRect();return segments.length===1&&Math.abs(line.left-search.left)<1&&Math.abs(line.right-search.right)<1;})()")
        window.web.grab().save('/tmp/ukijiten-character-dividers.png')

        # Changing the top-left view must leave other searches and pane coordinates intact.
        assert js("lookupCells.get(0).position") == '1x1'
        assert js("!!lookupCells.get(0).pick.getClientRects().length && !lookupCells.get(0).pick.textContent && !!lookupCells.get(0).pick.querySelector('svg')")
        js("lookupCells.get(0).pick.click();lookupCells.get(0).viewOptions.querySelector('[data-view=stats]').click()")
        wait_until(lambda:js("!!lookupCells.get(0).frame?.contentDocument?.getElementById('reading-stats')"))
        assert js("getComputedStyle(navbar).visibility") == 'visible'
        assert not js("!!lookupCells.get(0).frame.contentDocument.getElementById('stats-back')")
        assert not js("!!lookupCells.get(0).frame.contentDocument.getElementById('pane-background')")
        assert not js("lookupCells.get(1).search.hidden")
        js("window.savedStatsPane=lookupCells.get(0).frame.contentDocument.getElementById('reading-stats');document.getElementById('lookup-split').click()")
        wait_until(lambda:len(window.settings['lookup_grid'][0])==3)
        assert js("window.savedStatsPane===lookupCells.get(0).frame.contentDocument.getElementById('reading-stats')")
        assert js("lookupCells.get(1).position") == '1x3'
        assert floating.load_settings()['lookup_pane_views']['0'] == 'stats'
        js("lookupCells.get(0).handle.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}))")
        wait_until(lambda:window.settings['lookup_grid'][1][0]==0)
        assert js("window.savedStatsPane===lookupCells.get(0).frame.contentDocument.getElementById('reading-stats')")
        source, target, outside = json.loads(js("""JSON.stringify([
            lookupCells.get(2).handle, lookupCells.get(0).frame, navbar
        ].map(node=>{const r=node.getBoundingClientRect();return [Math.round(r.left+r.width/2),Math.round(r.top+r.height/2)];}))"""))
        QTest.mousePress(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*source))
        QTest.mouseMove(web_input, QPoint(*target))
        wait_until(lambda:js("lookupCells.get(0).root.classList.contains('lookup-swap-target')"))
        QTest.mouseRelease(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*outside))
        wait_until(lambda:js("!document.querySelector('.lookup-swap-target,.lookup-pane-dragging,.lookup-drag-active')"))
        assert js("lookupCells.get(2).root.style.translate === ''")
        assert window.settings['lookup_grid'][1][0]==0
        QTest.mousePress(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*source))
        QTest.mouseMove(web_input, QPoint(*target))
        QTest.mouseRelease(web_input, Qt.MouseButton.LeftButton, pos=QPoint(*target))
        wait_until(lambda:window.settings['lookup_grid'][0][0]==0)
        js("setLookupPaneView(3,'translation');setLookupPaneView(2,'settings');document.getElementById('lookup-close-extras').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0]])
        assert floating.load_settings()['lookup_slot_views']=={'1x1':'stats','1x2':'translation','2x1':'settings'}
        js("document.getElementById('lookup-add-row').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0],[1]])
        wait_until(lambda:js("!!lookupCells.get(1).frame?.contentDocument?.querySelector('.settings-section-tabs')"))
        js("activateLookupCell(0);document.getElementById('lookup-split').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0,2],[1,1]])
        wait_until(lambda:js("!!lookupCells.get(2).frame?.contentDocument?.querySelector('.translation-pane')"))
        assert js("window.savedStatsPane===lookupCells.get(0).frame.contentDocument.getElementById('reading-stats')")
        for button, content in (
            ('settings', '#appearance-settings-tabs'), ('dictionaries', '#main-dictionary-list'),
            ('translation-button', '.translation-pane'), ('screen-ocr-button', '.capture-page'),
            ('reading-stats-button', '#reading-stats'),
        ):
            js(f"document.getElementById('{button}').click()")
            wait_until(lambda:js(f"!!document.querySelector('#inline-settings {content}')"))
            assert js("""(() => {
                const page = document.getElementById('inline-settings');
                return getComputedStyle(lookupArea).visibility === 'hidden'
                    && getComputedStyle(navbar).visibility === 'visible'
                    && page.offsetWidth === panel.clientWidth
                    && window.savedStatsPane === lookupCells.get(0).frame.contentDocument.getElementById('reading-stats');
            })()""")
        js("document.getElementById('dictionary-home').click()")
        wait_until(lambda:js("getComputedStyle(lookupArea).visibility==='visible'"))
        assert js("window.savedStatsPane===lookupCells.get(0).frame.contentDocument.getElementById('reading-stats')")
        js("lookupCells.get(0).pick.click();lookupCells.get(0).viewOptions.querySelector('[data-view=dictionary]').click()")
        wait_until(lambda:js("!lookupCells.get(0).frame && !lookupCells.get(0).search.hidden"))

        window.open_settings()
        wait_until(lambda:js("!!document.querySelector('[data-section]')"))
        assert not js("!!document.getElementById('game-library-button')")
        assert not js("!!document.querySelector('[data-setting=game_launcher_enabled]')")
        # Image controls hide without deleting sources; removal clears them without merging panes.
        window.set_background(str(gif));window.open_settings()
        wait_until(lambda:js("!!document.getElementById('background-image-toggle')"))
        saved_background=window.settings['background_image']
        js("document.getElementById('background-image-toggle').click()")
        wait_until(lambda:window.settings['background_hidden'])
        assert window.settings['background_image']==saved_background and window.background_url()==''
        assert floating.load_settings()['background_hidden']
        assert js("panel.classList.contains('background-image-disabled')")
        js("document.getElementById('background-image-toggle').click()")
        wait_until(lambda:not window.settings['background_hidden'])
        assert window.background_url()
        saved_color=window.settings['panel_color']
        js("document.getElementById('remove-background-image').click()")
        wait_until(lambda:window.settings['background_image']=='')
        assert window.settings['background_folder']=='' and window.settings['panel_color']==saved_color
        assert js("[...document.querySelectorAll('[data-folder-control=background]')].length===3&&[...document.querySelectorAll('[data-folder-control=background]')].every(input=>input.disabled)")
        window.update_preference('avatar',str(gif));window.update_preference('avatar_enabled',True)
        old_sizes=window.splitter.sizes()
        js("document.getElementById('remove-avatar-image').click()")
        wait_until(lambda:window.settings['avatar']=='')
        assert window.settings['avatar_folder']=='' and window.settings['avatar_hidden']
        assert window.settings['avatar_enabled'] and window.avatar.isVisible()
        assert window.splitter.sizes()==old_sizes
        window.update_preference('avatar_folder',str(avatar_folder))
        window.update_preference('avatar_seconds',60)
        saved_avatar=window.settings['avatar']
        assert window.avatar_timer.isActive() and not window.avatar.display_pixmap().isNull()
        window.set_background(str(second))
        window.background_files=[str(second)]
        window.background_timer.start(60000)
        window.open_manga_ocr()
        wait_until(lambda:js("!!document.getElementById('manga-ocr')"))
        renderer=window.web.page().renderProcessPid()
        with patch.object(QSystemTrayIcon,'isSystemTrayAvailable',return_value=True):
            window.renderer_idle.setInterval(25)
            window.update_preference('avatar_enabled',False)
            window.update_preference('avatar_enabled',True)
            assert window.side_pane_animation.state()==QPropertyAnimation.State.Running
            # A busy renderer can respond after the first idle timeout.
            remember = window.remember_closed_view
            def delayed_snapshot(deadline, data):
                QTimer.singleShot(100, lambda: remember(deadline, data))
            with patch.object(window, 'remember_closed_view', new=delayed_snapshot):
                window.close()
                assert window.side_pane_animation.state()==QPropertyAnimation.State.Stopped
                assert not hasattr(window,'_side_pane_minimum')
                assert not window.avatar_timer.isActive() and not window.background_timer.isActive()
                wait_until(lambda:window.renderer_released)
            assert window.closed_view.get('view') == 'manga-ocr'
            assert not window.page_loaded
            assert window.avatar.movie is None and window.avatar.original.isNull()
            window.show_and_raise()
            wait_until(lambda:window.page_loaded)
            assert window.avatar_timer.isActive() and window.background_timer.isActive()
            assert window.settings['avatar']==saved_avatar and not window.avatar.display_pixmap().isNull()
            wait_until(lambda:js("!!document.getElementById('manga-ocr')"))
            assert window.web.page().renderProcessPid()!=renderer
            for surface in window.web.findChildren(QWidget):
                if surface.inherits('QQuickWidget'):
                    assert not surface.testAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        # Closing a pane can shift a live search to the left. Clearing it at
        # its new position must also leave the old position empty on expansion.
        js("""closeSettings();resetLookupGrid();
            motion.lookup_slot_queries={};motion.lookup_slot_views={};motion.lookup_slot_sizes={};
            document.getElementById('clear-query').click();
            for(let i=0;i<6;i++)document.getElementById('lookup-split').click();
            window.lastLookupId=motion.lookup_grid[0].at(-1);
            lookupCells.get(lastLookupId).input.value='先制';submitLookup(lastLookupId);
        """)
        wait_until(lambda:window.settings['lookup_slot_queries'].get('1x7')=='先制')
        js("closeLookupPane(lookupCells.get(motion.lookup_grid[0][1]))")
        wait_until(lambda:len(window.settings['lookup_grid'][0])==6)
        assert window.settings['lookup_slot_queries']=={'1x6':'先制'}
        js("lookupCells.get(lastLookupId).clear.click();document.getElementById('lookup-close-extras').click()")
        wait_until(lambda:window.settings['lookup_grid']==[[0]])
        assert not floating.load_settings()['lookup_slot_queries']
        js("for(let i=0;i<6;i++)document.getElementById('lookup-split').click()")
        assert js("[...lookupCells.values()].filter(cell=>!cell.root.hidden).every(cell=>!cell.input.value&&!cell.output.childElementCount)")
        window.open_settings()
        wait_until(lambda:js("!!document.getElementById('appearance-settings-tabs')"))
        assert js("!!document.querySelector('.navbar-editor') && motion.lookup_split")
        js("document.getElementById('lookup-split').click()")
        # The frame's script also contains "Modify navbar" before the button mounts.
        wait_until(lambda:js("""[...lookupCells.values()].some(cell => {
            const button = [...(cell.frame?.contentDocument?.querySelectorAll('button') || [])]
                .find(item => item.textContent === 'Modify navbar');
            if (!button?.isConnected) return false;
            button.click();
            return true;
        })"""))
        wait_until(lambda:js("!!document.querySelector('.navbar-editor') && motion.lookup_split"))
        js("closeSettings();closeExtraLookups();document.getElementById('settings').click()")
        wait_until(lambda:js("!!document.querySelector('#inline-settings > .navbar-editor:first-child')"))
        assert js("""(() => {
            const before=JSON.stringify(motion.navbar_layout);
            navbarEditToggle.click();
            const wheel=new WheelEvent('wheel',{deltaY:60,bubbles:true,cancelable:true});
            navbar.dispatchEvent(wheel);
            if(!wheel.defaultPrevented||!navbarEditAttention||navbarEditCancel.hidden)return false;
            moveNavbarItem('pin','left');
            navbarEditCancel.click();
            return !navbarEditing&&JSON.stringify(motion.navbar_layout)===before;
        })()""")
        assert not js("!!document.querySelector('[data-section=main-navbar],.navbar-editor-preview,#inline-settings > h2')")
        assert js("document.getElementById('appearance-settings-tabs').firstElementChild.textContent") == "App behavior"
        assert js("!navbarDisabled.hidden && navbarDividerTool.inert && navbarDisabled.parentElement===navbarEditor")
        wait_until(lambda:js("Math.abs(navbar.getBoundingClientRect().bottom-navbarEditor.getBoundingClientRect().top)<2"))
        assert js("getComputedStyle(document.getElementById('reading-stats-button')).boxShadow==='none'")
        assert js("document.getElementById('settings').dataset.highlightStyle==='border' && getComputedStyle(document.getElementById('settings')).boxShadow.includes('inset')")
        js("document.querySelector('.navbar-edit-toggle').click()")
        assert js("navbar.classList.contains('navbar-editing') && !toolItems.childElementCount && Object.keys(navbarGroups).join(',')==='left,right'")
        assert js("getComputedStyle(document.getElementById('reading-stats-button')).boxShadow!=='none'")
        assert js("""(() => {
            const move = app.start_move;
            let windowDrags = 0;
            app.start_move = () => windowDrags++;
            const pointerDown = node => node.dispatchEvent(new PointerEvent('pointerdown',{button:0,bubbles:true}));
            try {
                const divider = navbar.querySelector('.toolbar-divider');
                pointerDown(divider);
                pointerDown(navbarGroups.left);
                if (windowDrags || divider.getBoundingClientRect().width < 22 || !divider.draggable) return false;
                setNavbarEditing(false);
                pointerDown(navbarGroups.left);
                setNavbarEditing(true);
                return windowDrags === 1;
            } finally { app.start_move = move; }
        })()""")
        assert js("""(() => {
            const top = document.getElementById('settings').getBoundingClientRect().top;
            return [...navbarGroups.right.querySelectorAll('button')].every(button =>
                Math.abs(button.getBoundingClientRect().top-top)<2);
        })()""")
        assert js("navbarDisabled.contains(navbarDividerTool)&&navbarDisabled.contains(navbarLabelTool)")
        js("""window.navbarTestDrag = (item, zone, after=false) => {
            item.scrollIntoView({block:'nearest',inline:'nearest'});
            const source=item.getBoundingClientRect();
            const x=source.left+source.width/2, y=source.top+source.height/2;
            const pointer=(node,type,clientX,clientY)=>node.dispatchEvent(new PointerEvent(type,
                {bubbles:true,pointerId:1,button:0,clientX,clientY}));
            pointer(item,'pointerdown',x,y);
            pointer(document,'pointermove',x,y+5);
            if(!document.querySelector('.navbar-drag-preview'))throw Error('Missing drag preview');
            zone.scrollIntoView({block:'nearest',inline:'end'});
            const target=zone.getBoundingClientRect();
            const toX=Math.min(innerWidth-2,zone.dataset.navbarButton && !after ? target.left+2 : target.right-4);
            const toY=target.top+target.height/2;
            pointer(document,'pointermove',toX,toY);
            pointer(document,'pointerup',toX,toY);
        };
        // Drop onto the marked members on both sides of their midpoints.
        navbarTestDrag(document.getElementById('pin'),navbarGroups.left);
        navbarTestDrag(document.getElementById('pin'),document.getElementById('swap'));
        """)
        assert js("""pin.dataset.menuOwner===navbarMoreId && pin.nextElementSibling.id==='swap'""")
        js("navbarTestDrag(pin,navbarGroups.left);navbarTestDrag(pin,document.getElementById('swap'),true)")
        assert js("pin.dataset.menuOwner===navbarMoreId && pin.previousElementSibling.id==='swap'")
        js("""navbarTestDrag(pin,navbarGroups.left);
        navbarTestDrag(navbarDividerTool,navbarGroups.left);
        navbarTestDrag(navbarLabelTool,navbarGroups.left);
        """)
        wait_until(lambda:window.settings['navbar_layout']['left'][-3:]==['pin','navbar-divider-2','navbar-label-1'])
        js("""window.renameNavbarForTest = text => {
            const input=document.querySelector('.navbar-label-item input');
            input.value=text;input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
        };
        renameNavbarForTest('</script>日本語');
        """)
        wait_until(lambda:floating.load_settings()['navbar_layout']['labels']=={'navbar-label-1':'</script>日本語'})
        assert js("!document.getElementById('dictionary-home').closest('.navbar-label-item')")
        js("""navbarTestDrag(document.getElementById('navbar-label-1'),navbarDisabled);
            navbarTestDrag(document.getElementById('dictionary-home'),navbarDisabled);
            navbarTestDrag(document.getElementById('navbar-search'),navbarGroups.left);
            navbarTestDrag(navbarLabelTool,navbarGroups.left);
            renameNavbarForTest('Search');
            navbarTestDrag(document.getElementById('pin'),navbarDisabled);
        """)
        wait_until(lambda:window.settings['navbar_layout']['labels']=={'navbar-label-1':'Search'} and
                   'dictionary-home' in window.settings['navbar_layout']['disabled'])
        image_path = root/'custom-icon.png'
        icon_source = QImage(200, 100, QImage.Format.Format_ARGB32)
        icon_source.fill(QColor('#884455'))
        assert icon_source.save(str(image_path))

        def accept_icon(editor):
            assert editor.kind=='navbar-icon'
            assert not editor.findChild(QPushButton,'image-vertical')
            assert editor.auto_sides.text()=='Auto-mirror when swapping sides (⇄)'
            action = editor.findChild(QComboBox)
            assert not action.itemIcon(action.findData('settings')).isNull()
            action.setCurrentIndex(action.findData('settings'))
            editor.auto_sides.setChecked(True)
            return QDialog.DialogCode.Accepted

        with patch.object(QFileDialog,'getOpenFileName',return_value=(str(image_path),'')), patch.object(floating.ImageEditDialog,'exec',accept_icon):
            js("navbarEditToggle.click()")
            for count in (1,2):
                js("navbarIconAdd.click()")
                wait_until(lambda:len(window.settings['navbar_layout']['icons'])==count)
                wait_until(lambda:js("!navbarIconAdd.disabled"))
                assert not js("navbarEditing")
            js("navbarEditToggle.click()")
        first, second = window.settings['navbar_layout']['icon_order']
        assert QImage(str(root/'navbar-icons'/window.settings['navbar_layout']['icons'][first]['file'])).size().toTuple()==(96,48)
        js(f"""window.iconTile = id => navbarDisabled.querySelector('[data-navbar-button="'+id+'"]');
            navbarTestDrag(iconTile('{first}'),navbarGroups.right);
            navbarTestDrag(iconTile('{second}'),iconTile('{first}'));
        """)
        wait_until(lambda:window.settings['navbar_layout']['icon_order']==[second,first])
        assert js("new Set(Array.from(navbarDisabled.querySelectorAll('.navbar-custom-icon'),el=>el.style.getPropertyValue('--navbar-icon-hue'))).size===2")
        assert js(f"navbarDisabled.lastElementChild===navbarIconAdd && !!iconTile('{first}')")
        js(f"""navbarEditToggle.click();
            iconTile('{first}').parentElement.querySelector('.navbar-icon-options').click();
        """)
        assert js("!document.querySelector('.navbar-icon-actions').hidden")
        assert js("document.querySelector('.navbar-icon-menu [data-action=settings]').getAttribute('aria-pressed')==='true'")
        assert js("document.querySelector('.navbar-icon-menu .navbar-icon-mirror input').checked")
        js("document.querySelector('.navbar-icon-menu [data-action=translation-button]').click()")
        wait_until(lambda:window.settings['navbar_layout']['icons'][first]['action']=='translation-button')
        js("document.querySelector('.navbar-icon-menu [data-action=settings]').click()")
        wait_until(lambda:window.settings['navbar_layout']['icons'][first]['action']=='settings')
        with patch.object(QFileDialog,'getOpenFileName',return_value=('','')) as picker:
            # Left-click still opens the full settings. Right-clicking the same
            # tile replaces that dialog with just the two image commands.
            js(f"iconTile('{second}').click()")
            assert js("!!navbarIconMenu.querySelector('.navbar-icon-mirror')")
            js("""window.iconContext = id => iconTile(id).dispatchEvent(
                new MouseEvent('contextmenu',{button:2,bubbles:true,cancelable:true}))""")
            assert js(f"!iconContext('{second}')")
            assert js("""navbarIconMenu.matches('[role=menu]:popover-open') &&
                [...navbarIconMenu.querySelectorAll('[role=menuitem]')].map(b=>b.textContent).join() === 'Change,Remove'""")
            js("navbarIconMenu.querySelector('.navbar-icon-remove').click()")
            picker.assert_not_called()
        wait_until(lambda:second not in window.settings['navbar_layout']['icons'])
        assert image_path.exists() and first in window.settings['navbar_layout']['icons']
        navbar_checks = js(Path(__file__).with_name('navbar_interactions.js').read_text())
        assert navbar_checks == 'passed', navbar_checks
        # Save through the real preference bridge, then change the layout and
        # reload WebEngine before undoing. The color stack belongs to the strip.
        js("""paletteToggle.click();
            colorStep.value=2;colorStep.dispatchEvent(new Event('change'));
            colorControl('highlight').click();setChooserColor('#113355');
            navbarEditCancel.click()""")
        wait_until(lambda:len(window.settings['navbar_color_history'])==2)
        saved = floating.load_settings()
        assert saved['navbar_layout']['palette']['highlight_color']=='#113355'
        assert [item['palette']['divisions'] for item in saved['navbar_color_history']]==[1,2]
        js("document.getElementById('navbar-search').click()")
        assert js("!document.getElementById('inline-settings')")
        assert js(f"""document.getElementById('{first}').dispatchEvent(new MouseEvent('contextmenu',{{bubbles:true,cancelable:true}}));
            document.querySelector('.navbar-icon-actions').hidden && !document.querySelector('.navbar-icon-remove')""")
        previous_icon_file = window.settings['navbar_layout']['icons'][first]['file']
        moving_icon = root/'custom-icon.gif'
        Image.new('RGB',(40,30),'red').save(moving_icon, save_all=True, duration=[100,150], loop=0,
                                             append_images=[Image.new('RGB',(40,30),'blue')])
        with patch.object(QFileDialog,'getOpenFileName',return_value=(str(moving_icon),'')) as picker, patch.object(floating.ImageEditDialog,'exec',accept_icon):
            js(f"document.getElementById('settings').click()")
            wait_until(lambda:js("!!document.querySelector('.navbar-editor')"))
            js("navbarEditToggle.click()")
            assert js(f"!iconContext('{first}') && !navbarIconAdd.disabled && !!navbarIconMenu")
            picker.assert_not_called()
            js("navbarIconMenu.querySelector('.navbar-icon-change').click()")
            wait_until(lambda:window.settings['navbar_layout']['icons'][first]['file']!=previous_icon_file)
            picker.assert_called_once()
        assert not (root/'navbar-icons'/previous_icon_file).exists()
        replacement = window.settings['navbar_layout']['icons'][first]['file']
        with Image.open(root/'navbar-icons'/replacement) as stored:
            assert stored.n_frames == 2 and stored.info['loop'] == 0
        wait_until(lambda:js(f"document.querySelector('#{first} img')?.naturalWidth===40 && iconTile('{first}').querySelector('img').naturalWidth===40"))
        assert first in window.settings['navbar_layout']['right']
        js('closeSettings()')
        js(f"document.getElementById('{first}').click()")
        wait_until(lambda:js("!!document.getElementById('appearance-settings-tabs')"))
        js("closeSettings();document.getElementById('lookup-split').click();document.getElementById('settings').click()")
        wait_until(lambda:js("motion.lookup_split && !!document.getElementById('appearance-settings-tabs')"))
        js("document.getElementById('navbar-label-1').click()")
        assert js("motion.lookup_split && !document.getElementById('inline-settings')")
        window.load_page()
        wait_until(lambda:window.page_loaded)
        wait_until(lambda:js(f"document.getElementById('{first}') && document.getElementById('navbar-label-1')?.textContent==='Search'"))
        window.flip_horizontal()
        wait_until(lambda:js(f"document.querySelector('#{first} img').classList.contains('mirrored')"))
        window.open_settings()
        wait_until(lambda:js("!!document.querySelector('.settings-reveal')"))
        assert js("""paletteToggle.click();
            colorControl('undo').click();
            !motion.navbar_layout.palette.highlight_color && colorStep.value==='2' && !colorControl('undo').disabled""")
        assert js("""colorControl('undo').click();
            colorStep.value==='1' && colorControl('undo').disabled &&
            colorTrack.querySelectorAll('[data-for="screen-ocr-button"]').length===1""")
        js("navbarEditToggle.click()")
        wait_until(lambda:not floating.load_settings()['navbar_color_history'])
        assert window.settings['navbar_layout']['icons'][first]['file']!=previous_icon_file
        assert js("document.querySelector('.settings-reveal [value=hover]').checked && document.querySelectorAll('.settings-reveal input:checked').length===1")
        assert not js("!!document.querySelector('.settings-reveal select')")
        js("document.querySelector('.settings-reveal [value=hover]').closest('label').click()")
        wait_until(lambda:not window.settings['avatar_reveal_hover'])
        for mode in ('click', 'double', 'click', 'off', 'double'):
            click_switch = 'click' if mode == 'off' else mode
            js(f"document.querySelector('.settings-reveal [value={click_switch}]').closest('label').click()")
            wait_until(lambda:window.settings['avatar_reveal_click']==mode)
            assert js(f"""(() => {{
                const selected = [...document.querySelectorAll('.settings-reveal input:checked')];
                return selected.map(input => input.value).join() === ({json.dumps(mode)} === 'off' ? '' : {json.dumps(mode)});
            }})()""")
        wait_until(lambda:window.settings['avatar_reveal_click']=='double' and not window.settings['avatar_reveal_hover'])
        assert floating.load_settings()['avatar_reveal_click']=='double'
        assert not js("avatarHover(true);imageHovered")
        original_avatar = window.avatar.base_image_path
        window.avatar.set_image(str(floating.DEFAULT_AVATAR))
        point = window.avatar.image_rect().center()
        assert window.avatar.image_rect().contains(point)
        QTest.mouseClick(window.avatar, Qt.MouseButton.LeftButton, pos=point)
        QTest.qWait(80)
        assert window.panel_visible
        QTest.mouseDClick(window.avatar, Qt.MouseButton.LeftButton, pos=point)
        wait_until(lambda:window.panel_hidden_by_avatar and not window.panel_visible)
        assert js("setWindowActive(false);setWindowActive(true,false,true);panel.classList.contains('faded')")
        assert js("setWindowActive(false);setWindowActive(true);!panel.classList.contains('faded')")
        wait_until(lambda:window.panel_visible and not window.panel_hidden_by_avatar)
        js("setWindowActive(false);setPanelVisible(false);avatarHover(true)")
        wait_until(lambda:not window.panel_visible)
        js("setWindowActive(true)")
        wait_until(lambda:window.panel_visible)
        QTest.mouseDClick(window.avatar, Qt.MouseButton.LeftButton, pos=point)
        wait_until(lambda:window.panel_hidden_by_avatar and not window.panel_visible)
        QTest.mouseDClick(window.avatar, Qt.MouseButton.LeftButton, pos=point)
        wait_until(lambda:window.panel_visible and not window.panel_hidden_by_avatar)
        from reveal_checks import check_screenshot_return
        check_screenshot_return(window,js,wait_until)
        window.avatar.set_image(original_avatar)
        marker = root/'navbar-command-ran'
        with patch.object(QInputDialog,'getMultiLineText',return_value=(f'printf ok > "{marker}"',True)):
            js(f"navbarDisabled.querySelector('[data-navbar-button={first}]').click();document.querySelector('.navbar-icon-actions [data-action=command]').click()")
            wait_until(lambda:window.settings['navbar_layout']['icons'][first]['action']=='command')
        assert not marker.exists()
        js(f"document.getElementById('{first}').click()")
        wait_until(marker.exists)
        assert marker.read_text()=='ok'
        with patch.object(window, 'navbar_commands',return_value={first:'bash'}), \
             patch.object(floating.shutil,'which', side_effect=lambda name: '/usr/bin/'+name if name in ('bash','konsole') else None), \
             patch.object(floating.QProcess,'startDetached',return_value=(True,123)) as launch:
            js(f"document.getElementById('{first}').click()")
            wait_until(lambda:launch.called)
            launch.assert_called_once_with('/usr/bin/konsole',['-e','/usr/bin/bash'],str(Path.home()))
        wait_until(lambda:js("!!document.querySelector('.theme-picker option')"))
        def select_theme(key):
            js("""(() => {
                const select=document.querySelector('.theme-picker select');
                select.value=%s;
                select.dispatchEvent(new Event('change'));
            })()""" % json.dumps(key))

        assert not js("!!document.querySelector('.theme-presets')")
        assert js("!document.querySelector('.theme-code,.theme-actions,.theme-layers,.theme-extra')")
        assert js("Array.from(document.querySelectorAll('#appearance-settings-tabs button')).slice(-2).map(el=>el.textContent).join('|')==='Themes|Dictionary entry'")
        select_theme('library')
        wait_until(lambda:js("paneTheme().theme==='library' && !document.querySelector('.theme-quick').inert"))
        QTest.qWait(180)
        tavern_checks = json.loads(js("""(() => {
            const mining = document.getElementById('screen-ocr-button');
            const stats = document.getElementById('reading-stats-button');
            const color = el => getComputedStyle(el).backgroundImage;
            const inactive = [color(mining),color(stats),color(document.getElementById('translation-button'))];
            mining.classList.add('active');
            stats.classList.add('active');
            const unchanged = inactive[0]===color(mining) && inactive[1]===color(stats);
            mining.classList.remove('active');
            stats.classList.remove('active');
            const custom = Array.from(navbarDisabled.querySelectorAll('.navbar-custom-icon'),color);
            const selected = [...document.querySelectorAll('.corner-icons button[aria-pressed=true],.image-visibility:not(:disabled)[aria-pressed=true]')];
            return JSON.stringify({
                stable:unchanged, distinct:new Set(inactive).size===3,
                custom:custom.length===1 && !inactive.includes(custom[0]) && custom[0].startsWith('linear-gradient'),
                contrast:selected.length>0 && selected.every(b=>color(b).startsWith('linear-gradient'))
            });
        })()"""))
        assert all(tavern_checks.values()),tavern_checks
        assert js("""[...document.querySelectorAll('.searchbar')].every(bar => {
            const clear=getComputedStyle(bar.querySelector('.search-clear'));
            return clear.backgroundImage==='none' && clear.backgroundColor==='rgba(0, 0, 0, 0)' &&
                clear.boxShadow==='none' && clear.borderWidth==='0px' &&
                getComputedStyle(bar.querySelector('.search-icon')).backgroundImage!=='none';
        })""")
        assert js("document.querySelector('.entry-writing-mode').textContent") == 'Vertical'
        assert js("getComputedStyle(document.querySelector('#appearance-settings-tabs button')).color===getComputedStyle(document.querySelector('button.settings-preview-heading')).color")
        js("setPersonalColors(false)")
        wait_until(lambda:not window.settings['entry_override_theme'])
        entry_colors = """JSON.stringify(['h3','.reading','.definition','.example-sentence','.frequency-value','.pitch-row'].map(s=>getComputedStyle(document.querySelector('.settings-font-example '+s)).color))"""
        tavern_palette = json.loads(js(entry_colors))
        assert len(set(tavern_palette)) == 6, tavern_palette
        def check_theme_swatches():
            samples = json.loads(js(entry_colors))
            expected = [QColor(*map(int, color[4:-1].split(','))).name() for color in samples]
            actual = json.loads(js("""JSON.stringify(['headword','reading','definition','example','frequency','pitch'].map(part=>{
                const s=document.querySelector('[data-entry-color='+part+']');
                return getComputedStyle(s).opacity==='1' && s.value;
            }))"""))
            assert expected == actual, (expected, actual)
            return actual
        swatches = check_theme_swatches()
        # Open and cancel a themed color. This must not replace a stored
        # personal color, even while the dialog is previewing an edit.
        personal = window.settings['entry_color_headword']
        original_switch = window.settings['entry_override_headword']
        window.update_preference('entry_override_headword', True)
        wait_until(lambda: js("!document.querySelector('[data-entry-color=headword]').disabled"))
        js("document.querySelector('[data-entry-color=headword]').click()")
        wait_until(lambda: window.color_dialog is not None)
        assert window.color_dialog.currentColor().name() == swatches[0]
        window.color_dialog.setCurrentColor(QColor('#542371'))
        wait_until(lambda: js("document.querySelector('[data-entry-color=headword]').value==='#542371'"))
        window.color_dialog.reject()
        wait_until(lambda: js("document.querySelector('[data-entry-color=headword]').value") == swatches[0])
        assert window.settings['entry_color_headword'] == personal
        window.update_preference('entry_override_headword', original_switch)
        saved = js("document.querySelectorAll('[data-font-preset]').length")
        js("document.querySelector('.palette-save').click()")
        wait_until(lambda: js("document.querySelectorAll('[data-font-preset]').length") == saved+1)
        snapshot = json.loads((root/'entry-colors.json').read_text())[-1]['values']
        assert snapshot['entry_color_headword'] == swatches[0] and snapshot['entry_override_headword']
        assert window.settings['entry_color_headword'] == personal
        js("navbarEditToggle.click();paletteToggle.click()")
        assert js("""(() => {
            const colors = [...colorSamples.children].map(b=>b.title);
            for (const [id,hex] of [['navbar-search','#42201d'],['reading-stats-button','#233731'],
                                   ['translation-button','#243041'],['screen-ocr-button','#4d2849']]) {
                const cell = colorTrack.querySelector('[data-for="'+id+'"]');
                cell.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
                if (colorText.value!==hex || !colors.includes(hex)) return false;
            }
            return ['#62302a','#321917','#346b6f','#204446','#162b2d'].every(c=>colors.includes(c));
        })()""")
        js("navbarEditCancel.click()")
        assert not js("!!document.querySelector('.theme-images')")
        def select_view(scope, key):
            js("""(() => {
                const select=document.querySelector('select[data-scope="%s"]');
                select.value='%s';select.dispatchEvent(new Event('change'));
            })()""" % (scope, key))
            wait_until(lambda:js("!document.querySelector('.theme-quick').inert && document.querySelector('select[data-scope=%s]').value==='%s'" % (scope,key)))
        js("setPersonalColors(true)")
        wait_until(lambda:window.settings['entry_override_theme'])
        select_view('dictionary','parchment')
        wait_until(lambda:js("paneTheme('dictionary').theme==='parchment'"))
        assert not window.settings['entry_override_theme']
        parchment = check_theme_swatches()
        assert all(a!=b for a,b in zip(tavern_palette, json.loads(js(entry_colors))))
        select_view('popup','midnight')
        wait_until(lambda:js("paneTheme('popup').theme==='midnight'"))
        assert check_theme_swatches() == parchment
        assert js("getComputedStyle(document.querySelector('.searchbar')).getPropertyValue('--ui-panel').trim()==='#f0e1c2'")
        assert js("getComputedStyle(document.getElementById('settings')).backgroundImage.includes('115, 66, 101')")
        window.show_hover_results('',[('先生','せんせい','[\"Teacher\"]',1,'Word fixture')],'')
        wait_until(lambda:window.popup_ready and window.hover_popup.isVisible())
        wait_until(lambda:popup_js("getComputedStyle(document.querySelector('#close')).backgroundImage.includes('48, 57, 91')"))
        assert popup_js("getComputedStyle(document.querySelector('#content article h2')).color") not in tavern_palette
        window.hide_hover_popup()
        select_view('dictionary','follow')
        select_view('popup','follow')
        # Saved themes from earlier versions remain selectable without a CSS editor.
        values = window.themes.state()['current']
        values['source'] += '\n:root { --avatar-opacity: 63%; --avatar-image: url("' + image_path.as_uri() + '"); }'
        window.themes.change('save', {'name':'Fixture', 'values':values})
        window.bridge.theme_command('reset','{}')
        wait_until(lambda:js("!!document.querySelector('.theme-picker option[value=\"user/Fixture\"]') && !document.querySelector('.theme-quick').inert"))
        select_theme('user/Fixture')
        wait_until(lambda:window.avatar.css_values.get('avatar_image_opacity')==63)
        assert window.avatar.css_values['avatar']==str(image_path)
        assert window.settings['avatar']!=str(image_path)
        wait_until(lambda:js("document.querySelector('.theme-picker select').value==='user/Fixture'"))
        assert window.themes.active == 'Fixture'
        js("document.querySelector('.theme-reset').click()")
        wait_until(lambda:not window.themes.current['enabled'] and not window.avatar.css_values)
        assert 'Fixture' in window.themes.presets
        select_theme('user/Fixture')
        wait_until(lambda:window.avatar.css_values.get('avatar_image_opacity')==63)
        wait_until(lambda:js("!document.querySelector('.theme-quick').inert && document.querySelector('.theme-picker select').value==='user/Fixture'"))
        js("document.querySelector('.theme-quick [data-do=remove]').click()")
        assert 'Fixture' in window.themes.presets
        js("document.querySelector('.theme-quick [data-do=remove]').click()")
        wait_until(lambda:not window.themes.presets and not window.avatar.css_values)
        window.open_reading_stats()
        wait_until(lambda:js("!!document.querySelector('.stats-heatmap i')"))
        assert js("""(() => {
            const cells = [...document.querySelectorAll('.stats-heatmap i')];
            document.querySelector('#reading-consistency .stats-section-toggle').click();
            updateReadingStats(readingStats);
            const panel = document.getElementById('reading-consistency');
            if (!panel.classList.contains('stats-folded') || !cells.every(c=>c.isConnected)) return false;
            if (document.querySelector('.stats-index,.stats-jump')) return false;
            panel.querySelector('.stats-section-toggle').click();
            return !panel.classList.contains('stats-folded');
        })()""")
        from profile_checks import check_profiles
        check_profiles(window,root,js,wait_until)
        # With metadata left enabled, guide empty searches to the manager.
        window.open_manager()
        wait_until(lambda:js("!!document.getElementById('dictionary-unselect-all')"))
        js("document.getElementById('dictionary-unselect-all').click()")
        wait_until(lambda:js("lookupArea.classList.contains('no-dictionaries')"))
        js("closeSettings();closeExtraLookups()")
        assert js("document.querySelector('#primary-lookup .dictionary-setup').offsetHeight>0")
        js("document.querySelector('.dictionary-setup button').click()")
        wait_until(lambda:js("!!document.getElementById('dictionary-add')"))
        js("closeSettings()")
        from PySide6.QtCore import QMimeData, QUrl
        from PySide6.QtGui import QDragEnterEvent, QDropEvent
        # Raw ZIP glyphs, exported labels and a full illustration share one definition.
        label = {'tag':'img','path':'gaiji/label.svg','appearance':'monochrome','sizeUnits':'em',
                 'width':128,'height':128,'preferredWidth':1,'preferredHeight':1}
        raw=json.dumps([{'type':'structured-content','content':[
            {'tag':'img','path':'gaiji/example.gif','appearance':'monochrome','height':1,'sizeUnits':'em'},
            'オウ',{'tag':'span','style':{'verticalAlign':'text-bottom','marginLeft':.25},'content':label},
            {'tag':'img','path':'gaiji/wide.svg','appearance':'monochrome','sizeUnits':'em',
             'width':256,'height':128,'preferredHeight':1},
            {'tag':'a','href':'?query=%E7%8E%89%E3%81%AD%E3%81%8E&wildcards=off','content':'See onion'},
            {'tag':'a','href':'https://example.org/gloss','content':'Source'},
            {'tag':'img','path':'絵/例.svg','collapsed':True,'collapsible':True},
            {'tag':'a','href':'https://example.org/diagram','content':['Diagram',{'tag':'img','path':'絵/例.svg'}]}]}])
        archive_path = root/'onion.ZIP'
        with zipfile.ZipFile(archive_path,'w') as archive:
            archive.writestr('index.json',json.dumps({'title':'Food','format':3}))
            archive.writestr('絵/例.svg','<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="240"><rect width="1600" height="240" fill="green"/></svg>')
            for name, width in [('label',128), ('wide',256)]:
                archive.writestr(f'gaiji/{name}.svg', f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="128"><rect width="100%" height="100%"/></svg>')
            archive.write(gif,'gaiji/example.gif')
            archive.writestr('term_bank_1.json',json.dumps([['玉ねぎ','たまねぎ','','',0,['onion (Allium cepa)']],
                                                            ['絵','え','','',0,json.loads(raw)]]))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(archive_path))])
        args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        for event in (QDragEnterEvent(QPoint(15,15), *args), QDropEvent(QPointF(15,15), *args)):
            QApplication.sendEvent(window.web, event)
            assert event.isAccepted()
        wait_until(lambda:window.manager.import_thread is None and js(
            "document.getElementById('dictionary-import-status')?.textContent.includes('1 imported')"))
        first_dictionary = "document.querySelector('#main-dictionary-list .popup-dictionary-row input')"
        wait_until(lambda:js(first_dictionary+"?.getAttribute('aria-label')==='Enable Food'"))
        assert js("lookupArea.classList.contains('no-dictionaries') && !"+first_dictionary+".checked")
        js(first_dictionary+".click()")
        wait_until(lambda:js("!lookupArea.classList.contains('no-dictionaries')"))
        js("closeSettings();setQuery('/')")
        window.search('/')
        wait_until(lambda:js("results.textContent.includes('No matches')"))
        assert js("query.placeholder==='/word for definition search'")
        js("setQuery('/onion')")
        window.search('/onion')
        wait_until(lambda:js("results.querySelector('h3')?.textContent.includes('玉ねぎ')"))
        assert floating.load_settings()['definition_search_used']
        js("setQuery('絵');app.search(query.value)")
        labels_fit = """['label','wide'].every((name,i)=>{
            const image=document.querySelector('.definition img.loaded[data-member="gaiji/'+name+'.svg"]');
            if(!image || image.naturalHeight!==128) return false;
            const em=parseFloat(getComputedStyle(image).fontSize), rect=image.getBoundingClientRect();
            return Math.abs(rect.width-em*(i+1))<.6 && Math.abs(rect.height-em)<.6;
        })"""
        wait_until(lambda:js(labels_fit))
        wait_until(lambda:js("!!results.querySelector('img.dict-glyph.loaded[data-member=\"gaiji/example.gif\"]')"))
        assert js("!results.querySelector('[data-folded] img').src")
        js("results.querySelector('.dict-image-fold').click()")
        wait_until(lambda:js("results.querySelector('[data-illustration] img')?.naturalWidth===1600"))
        js("motion.vertical_entries=true;applyEntryFonts(motion)")
        wait_until(lambda:js("!!results.querySelector('.dict-gallery img.loaded')"))
        QTest.qWait(100)
        assert js(labels_fit)
        assert js("results.querySelector('.definition').offsetHeight<1200 && results.scrollWidth<=results.clientWidth+2")
        js("results.querySelector('.dict-gallery img').click()")
        assert js("!!document.querySelector('.dict-zoom[open]')")
        js("document.querySelector('.dict-zoom button').click()")
        with patch.object(floating.QDesktopServices,'openUrl') as launch:
            js("results.querySelector('.dict-gallery a img').click()")
            wait_until(lambda:launch.called)
            assert launch.call_args.args[0].toString()=='https://example.org/diagram'
        js("motion.vertical_entries=false;applyEntryFonts(motion)")
        assert js("!!results.querySelector('.definition [data-illustration]')")
        with patch.object(floating.QDesktopServices,'openUrl') as launch:
            js("results.querySelector('[data-entry-url]').click()")
            wait_until(lambda:launch.called)
            assert launch.call_args.args[0].toString()=='https://example.org/gloss'
            window.bridge.entry_website('file:///tmp/forbidden')
            assert launch.call_count==1
        js("app.dictionaries()")
        wait_until(lambda:js("!!document.getElementById('dictionary-entry_images')"))
        for key in ('entry_images','entry_links','web_links'):
            js(f"document.getElementById('dictionary-{key}').click()")
            wait_until(lambda:not window.popup_config.values[key])
        js('closeSettings()')
        wait_until(lambda:js("results.querySelector('.dict-media')?.hidden && !results.querySelector('a[role=link]')"))
        assert js("results.textContent.includes('See onion') && !results.querySelector('img[src]')")
        window.hover_position=QPoint(260,180)
        did=window.db.execute("SELECT id FROM dictionaries WHERE title='Food'").fetchone()[0]
        window.show_hover_results('',[('絵','え',raw,did,'Food')],'')
        wait_until(lambda:window.popup_ready and window.hover_popup.isVisible())
        def media_popup_js(code):
            value=[];window.hover_popup.page().runJavaScript(code,value.append)
            wait_until(lambda:bool(value));return value[0]
        wait_until(lambda:media_popup_js("document.querySelector('.dict-media')?.hidden"))
        for key in ('entry_images','entry_links','web_links'):
            window.bridge.popup_preference(key,'true')
        wait_until(lambda:media_popup_js(labels_fit))
        media_popup_js("document.querySelector('[data-entry-query]').click()")
        wait_until(lambda:js("query.value==='玉ねぎ' && results.textContent.includes('onion')"))
        js("document.getElementById('clear-query').click();document.getElementById('lookup-split').click()")
        assert js("[...lookupCells.values()].every(cell=>!cell.input.placeholder)")
        from appearance_checks import check_appearance
        check_appearance(window,root,js,wait_until)
        from lookup_checks import check_image_paste_and_menu
        check_image_paste_and_menu(window,js,wait_until)
        assert not js_errors,js_errors
        print('Floating UI smoke passed, including statistics, dictionary and settings.')
    finally:
        game_fixture.stop()
        qInstallMessageHandler(previous_handler)
        window.word_actions.close()
        window.anki_stats_feed.close()
        window.stats_feed.close()
        window.stats_import_pool.shutdown(wait=True)
        feed_server.close()
        if shortcut_client is not None and shortcut_client.poll() is None:
            shortcut_client.terminate();shortcut_client.wait(timeout=5)
        window.secondary_worker.shutdown()
        window.close_extra_lookups()
        window.lookup_worker.shutdown()
        window.hover_worker.shutdown()
        window.character_worker.shutdown()
        window.translator.close()
        window.server.close()
        window.quitting=True
        window.close()
