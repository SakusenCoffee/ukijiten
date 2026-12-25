"""Exercise the themed review UI with isolated fixtures and a local sync server."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from anki_review import Reviewer


def check_anki_review(window, js, wait_until):
    state = {'reviews': [], 'syncs': 0, 'online': True, 'decks': {}}
    reveal = Event()
    login = Event()
    markup = dict(id='17', deck='JP', ordinal=1, serial=1, autoplay=False, replay_question=True,
                  audio={'q': [], 'a': []}, fields={'Meaning': 'water'},
                  ratings=[[r, '5d'] for r in ('again', 'hard', 'good', 'easy')])
    markup['front'] = (
        '<style>body.card,html,#qa,.lapis-card {background:#2c2c2c!important;color:#fff!important}'
        '.front-vocab {color:#efba73} .front-sentence {color:#de9ac2}'
        '.card2 #qa ruby { color: rgb(10, 145, 84); }</style>'
        '<div class="lapis-card"><div id="click" class="tappable">'
        '<div class="front-vocab"><ruby>水<rt>みず</rt></ruby></div>'
        '<div class="front-sentence" hidden>水を飲む。</div></div></div><img src="絵 1.gif">'
        '<script>localStorage.setItem("my-mode","vertical");'
        'document.getElementById("click").addEventListener("click",()=>{'
        'for (const el of document.querySelectorAll("#click > div")) el.hidden = !el.hidden;'
        '});</script>')
    markup['back'] = '<b>water</b>'

    def request(reviewer, method, *args):
        if method == 'home':
            if not state['online']:
                raise ValueError('Private Anki session closed.')
            return dict(decks=state['decks'], selected='JP', pending=state['syncs'] == 1 and bool(state['reviews']))
        if method == 'sync':
            if not reviewer.connected:
                assert login.wait(10)
                reviewer.connected = True
                state['decks'] = {'JP': [1, 0, 0], 'JP::Words': [5, 2, 117], 'Z & <test>': [0, 0, 0]}
            state['syncs'] += 1
            return 'Synced'
        if method == 'search':
            assert args[0] == 'JP'
            if 'absent' not in args[1]:
                return dict(index=0, total=1, card=markup)
            return None
        if method == 'start':
            assert args == ('JP',)
            return markup
        if method == 'reveal':
            assert args == (1,) and reveal.wait(12)
            return None
        if method == 'rate':
            assert args == (1, 2)
            state['reviews'].append('good')
            state['decks']['JP'] = [0, 0, 0]
            return None
        if method == 'logout':
            reviewer.connected = False
            return None
        if method == 'import':
            assert args[0].endswith('test.apkg')
            state['decks']['Import'] = [1, 0, 0]
            return request(reviewer, 'home')
        raise AssertionError(method)

    def click(identifier):
        js(f'document.getElementById("{identifier}").click()')

    def enabled(identifier):
        return js(f'!!document.querySelector("#{identifier}:enabled:not([hidden])")')

    def ready():
        return (not review.busy and review.card_ready and review.positioned and
                review.view and review.view.isVisible())

    def card_js(script):
        values = []
        review.view.page().runJavaScript('JSON.stringify(' + script + ')', values.append)
        wait_until(lambda: bool(values))
        return json.loads(values[0])

    def fade_and_restore():
        # Keep the same page and bounds. A resize or a new token would mask
        # a missed placement when the idle timer releases the browser.
        token, geometry = review.token, review.view.geometry()
        js("setPanelVisible(false,true)")
        wait_until(lambda: not window.panel_visible and not review.view.isVisible())
        review.release_hidden()
        assert review.view is None and review.suspended
        js("showPanel()")
        wait_until(ready)
        assert review.token == token and review.view.geometry() == geometry
        assert review.back and card_js('document.querySelector("#qa").textContent') == 'water'

    def fade_review():
        view = review.view
        js("setPanelVisible(false,true)")
        wait_until(lambda: not window.panel_visible and not view.isVisible())
        review.release_hidden()
        js("showPanel()")
        wait_until(ready)
        assert review.view is view

    with (TemporaryDirectory() as root, patch.object(window, 'anki_directory', return_value=Path(root)),
          patch.object(Reviewer, 'request', request)):
        media = Path(root) / 'anki' / 'Ukijiten' / 'collection.media'
        media.mkdir(parents=True)
        (media / '絵 1.gif').write_bytes(b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x01D\x00;')
        assert js("!!document.querySelector('#anki-button svg')")
        click('anki-button')
        wait_until(lambda: enabled('anki-login'))
        review = window.anki_reviewer
        assert js("document.getElementById('anki-login').offsetWidth>125")
        assert not js("document.querySelector('#uki-anki iframe, #anki-external, #anki-web')")
        try:
            click('anki-login')
            wait_until(lambda: review.syncing and window.has_owned_popup())
            assert review.view is None and review.mode == 'home'
        finally:
            login.set()
        wait_until(lambda: enabled('anki-study') and enabled('anki-sync'))
        assert review.mode == 'home' and not window.has_owned_popup()
        assert js("document.getElementById('inline-settings')?.dataset.page==='anki'")
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'true'
        assert js("document.querySelector('#uki-anki h2').textContent") == 'UkiAnki'
        assert js("!document.querySelector('#uki-anki :is(.anki-account,.stats-surface,#anki-filter)')")
        assert js("!document.querySelector('#uki-anki').innerText.includes('Fixture')")
        wait_until(lambda: js("document.querySelectorAll('#anki-decks .anki-due.anki-zero').length===2"))
        assert js("Array.from(document.querySelectorAll('.anki-option')).every(row=>row.offsetHeight<=45)")
        assert js("Array.from(document.querySelectorAll('.anki-columns span'),s=>s.textContent).join()") == 'Deck,New,Learn,Due'
        assert js("Array.from(document.querySelectorAll('.anki-option:nth-child(2) span'),s=>s.textContent).join()") == 'JP::Words,5,2,117'
        assert js("document.querySelector('.anki-option:last-child').firstChild.textContent") == 'Z & <test>'
        assert js("!document.querySelector('.anki-option test')")
        js("document.querySelector('.anki-option:nth-child(2) .anki-new').click()")
        wait_until(lambda: review.deck == 'JP::Words')
        js("document.querySelector('.anki-option[aria-selected=true]').dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))")
        wait_until(lambda: review.deck == 'JP')
        assert js("getComputedStyle(document.querySelector('#anki-decks')).backgroundColor") == 'rgba(0, 0, 0, 0)'
        click('anki-browse')
        wait_until(lambda: ready() and enabled('anki-flip'))
        assert review.mode == 'browse' and not review.view.isWindow()
        assert review.view.window() is window and review.view.y() > 50
        assert review.view.profile_private.isOffTheRecord()
        js("""{
            const menu = document.createElement('div');
            menu.id='anki-check-menu';
            menu.popover='manual';
            menu.style.cssText='width:44px;height:44px;position:fixed;inset:0;margin:auto';
            document.body.append(menu);
            menu.showPopover();
        }""")
        wait_until(lambda: not review.view.mask().isEmpty())
        js("document.getElementById('anki-check-menu').remove()")
        wait_until(lambda: review.view.mask().isEmpty())
        assert card_js('[typeof qt,document.images[0].naturalWidth,getComputedStyle(document.querySelector("ruby")).color]') == [
            'undefined', 1, 'rgb(10, 145, 84)']
        assert review.view.page().backgroundColor().alpha() == 0
        assert card_js('Array.from(document.querySelectorAll("html,body,#qa,.lapis-card"),n=>getComputedStyle(n).backgroundColor)') == [
            'rgba(0, 0, 0, 0)'] * 4
        fields = """['.front-vocab','.front-sentence','ruby'].map(s=>getComputedStyle(document.querySelector(s)).color)"""
        template_colors = ['rgb(239, 186, 115)', 'rgb(222, 154, 194)', 'rgb(10, 145, 84)']
        assert card_js(fields) == template_colors
        # A dictionary-only theme and personal entry overrides leave both
        # the card and the app's deck controls alone.
        previous = review.appearance.copy()
        window.bridge.theme_command('select',json.dumps({'scope':'dictionary','name':'parchment'}))
        wait_until(lambda: js("paneTheme('dictionary').theme==='parchment'"))
        js("""applyEntryFonts({...motion, entry_override_theme:true, entry_override_headword:true,
                              entry_color_headword:'#ffaa00', entry_override_definition:true,
                              entry_color_definition:'#aabbcc'})""")
        assert json.loads(js("JSON.stringify(ankiCardAppearance(document.querySelector('#uki-anki')))")) == previous
        assert card_js(fields) == template_colors
        js("applyEntryFonts(motion)")
        window.bridge.theme_command('select',json.dumps({'scope':'dictionary','name':'follow'}))
        wait_until(lambda: js("paneTheme('dictionary').theme===paneTheme().theme"))
        assert card_js("""(()=>{
            const box = document.querySelector('.lapis-card');
            box.style.setProperty('--font-serif','monospace');
            return getComputedStyle(box.querySelector('.front-vocab')).fontFamily.startsWith('monospace');
        })()""")
        assert card_js('(document.querySelector(".front-vocab").click(),document.body.innerText.trim())') == '水を飲む。'
        assert not review.back and not state['reviews']
        click('anki-flip')
        wait_until(lambda: ready() and review.back)
        assert card_js('document.querySelector("#qa").textContent') == 'water'
        assert card_js('localStorage.getItem("my-mode")') == 'vertical'
        assert not state['reviews']

        # The same session follows the built-in page through a split, another
        # app page, closing the split, and hiding the dictionary via the avatar.
        token = review.token
        click('lookup-split')
        wait_until(lambda: review.token != token and ready() and
                   review.view.width() < window.web.width()*.65 and
                   js("!!ankiCell()?.frame?.contentDocument.getElementById('uki-anki')"))
        assert review.back and card_js('document.querySelector("#qa").textContent') == 'water'
        fade_and_restore()
        click('settings')
        wait_until(lambda: not review.view.isVisible())
        click('anki-button')
        wait_until(ready)
        js("setLookupPaneView(ankiCell().id,'dictionary');closeExtraLookups()")
        wait_until(lambda: not review.token and not review.view.isVisible() and not js('motion.lookup_split'))
        review.release_hidden()
        assert review.view is None
        click('anki-button')
        wait_until(lambda: ready() and enabled('anki-flip'))
        assert review.back and review.view.width() > window.web.width()*.70
        fade_and_restore()

        with patch.dict(markup, front='水 [[type:Meaning]]', back='[[type:Meaning]]'):
            js("document.querySelector('.anki-search').requestSubmit()")
            wait_until(lambda: ready() and review.typing_answer())
            wait_until(lambda: card_js('document.activeElement.id') == 'typeans')
            field = review.view.focusProxy() or review.view
            QTest.keyClicks(field, 'water r123')
            wait_until(lambda: card_js('document.querySelector("#typeans").value') == 'water r123')
            click('dictionary-home')
            wait_until(lambda: not review.token)
            review.release_hidden()
            click('anki-button')
            wait_until(lambda: ready() and enabled('anki-flip'))
            before = review.appearance.copy()
            window.bridge.theme_command('select',json.dumps({'name':'library'}))
            wait_until(lambda: review.appearance['heading'] != before['heading'])
            wait_until(lambda: card_js('getComputedStyle(document.body).color') == review.appearance['text'])
            assert card_js('document.querySelector("#typeans").value') == 'water r123'
            QTest.keyClick(review.view.focusProxy() or review.view, Qt.Key.Key_Return)
            wait_until(lambda: ready() and review.back)
            assert card_js('document.querySelector("#typedResponse").textContent') == 'water r123'
            assert card_js('document.querySelector("#typedResponse .typeBad").textContent') == ' r123'
            assert card_js('document.querySelector("#typedCorrection").textContent') == 'water'
            window.bridge.theme_command('select',json.dumps({'name':'main'}))
            wait_until(lambda: review.appearance['heading'] == before['heading'])
            assert not state['reviews']
        js("document.getElementById('anki-query').value='absent';document.querySelector('.anki-search').requestSubmit()")
        wait_until(lambda: review.mode == 'empty' and enabled('anki-home'))
        click('anki-home')
        wait_until(lambda: enabled('anki-study'))
        with patch.dict(markup, front='水 [[type:Meaning]]', back='[[type:Meaning]]'):
            click('anki-study')
            wait_until(lambda: ready() and review.typing_answer())
            field = review.view.focusProxy() or review.view
            wait_until(lambda: window.focusWidget() is field and card_js('document.activeElement.id') == 'typeans')
            QTest.keyClicks(field, 'wat')
            wait_until(lambda: card_js('document.querySelector("#typeans").value') == 'wat')
            fade_review()
            wait_until(lambda: window.focusWidget() is field)
            QTest.keyClicks(window.focusWidget(), 'er')
            wait_until(lambda: card_js('document.querySelector("#typeans").value') == 'water')
            click('anki-home')
            wait_until(lambda: enabled('anki-study'))
        click('anki-study')
        wait_until(lambda: ready() and review.mode == 'study' and enabled('anki-flip'))
        assert card_js('(document.getElementById("click").click(),document.body.innerText.trim())') == '水を飲む。'
        fade_review()
        assert card_js('document.body.innerText.trim()') == '水を飲む。'
        # Anki can still be revealing the answer when the user switches back
        # to the dictionary. Keep the result without showing a stray card.
        try:
            QTest.keyClick(review.view.focusProxy() or review.view, Qt.Key.Key_Space)
            wait_until(lambda: review.busy)
            click('dictionary-home')
            wait_until(lambda: not review.token and not review.view.isVisible())
        finally:
            reveal.set()
        wait_until(lambda: not review.busy and review.back)
        assert not review.view.isVisible() and not state['reviews']
        click('anki-button')
        wait_until(lambda: ready() and review.back and js("!!document.querySelector('[data-rating=good]:enabled')"))
        assert card_js('document.querySelector("#qa").textContent') == 'water'
        assert js("document.querySelector('[data-rating=good]').textContent") == 'Pass5d'
        js("for(let i=0;i<2;i++)document.querySelector('[data-rating=good]').click()")
        wait_until(lambda: enabled('anki-finish-sync') and review.mode == 'home')
        assert state['reviews'] == ['good']
        click('dictionary-home')
        wait_until(lambda: not review.token)
        click('anki-button')
        wait_until(lambda: enabled('anki-finish-sync'))
        click('anki-finish-sync')
        wait_until(lambda: state['syncs'] == 2 and review.status == 'Synced' and enabled('anki-refresh'))
        assert state['reviews'] == ['good'] and not review.pending_sync
        click('anki-logout')
        assert enabled('anki-confirm-logout') and review.reviewer.connected
        click('anki-cancel-logout')
        assert js("document.querySelector('#anki-signout').hidden") and review.reviewer.connected
        click('anki-logout')
        click('anki-confirm-logout')
        wait_until(lambda: not review.reviewer.connected and enabled('anki-login'))
        assert enabled('anki-study')
        state['online'] = False
        click('anki-refresh')
        wait_until(lambda: review.mode == 'offline' and enabled('anki-reconnect'))
        assert 'Private Anki session closed.' in review.status
        state['online'] = True
        click('anki-reconnect')
        wait_until(lambda: enabled('anki-study') and review.mode == 'home')
        package = Path(root) / 'test.apkg'
        package.touch()
        click('anki-import')
        wait_until(lambda: review.view and review.view.isVisible())
        assert not review.view.isWindow() and review.view.window() is window
        review.view.path.setText(str(package))
        review.view.submit()
        wait_until(lambda: 'Import' in review.decks and not review.busy)
        click('dictionary-home')
        wait_until(lambda: not review.token)
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'false'
        window.release_anki_pane()


def check_deck_options(window, js, wait_until):
    """Use the bundled editor and Anki scheduler, never a desktop collection."""
    from anki.collection import Collection
    from anki_options_view import DeckOptionsView
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    def click(selector):
        js(f'document.querySelector({json.dumps(selector)}).click()')

    def hover(selector):
        # Wayland does not allow QTest to warp the desktop cursor.
        x, y = json.loads(js("""JSON.stringify((element=>{
            const r=element.getBoundingClientRect();
            return [r.left+r.width/2, r.top+r.height/2];
        })(document.querySelector(%s)))""" % json.dumps(selector)))
        target = window.web.focusProxy()
        point = QPointF(x, y) * window.web.zoomFactor()
        QCoreApplication.sendEvent(target, QMouseEvent(
            QEvent.Type.MouseMove, point, target.mapToGlobal(point),
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))

    def gears():
        return js("""[...document.querySelectorAll('.anki-gear')].filter(
            g=>getComputedStyle(g).visibility==='visible').map(g=>g.parentElement.title).join()""")

    def editor(script):
        value = []
        pane.view.page().runJavaScript(script, value.append)
        wait_until(lambda: bool(value))
        return value[0]

    def loaded():
        return (isinstance(pane.view, DeckOptionsView) and pane.view.ready and
                pane.view.isVisible() and not pane.busy)

    with TemporaryDirectory() as root, patch.object(window, 'anki_directory', return_value=Path(root)):
        folder = Path(root) / 'anki' / 'Ukijiten'
        folder.mkdir(parents=True)
        col = Collection(str(folder / 'collection.anki2'))
        col.set_config('fsrs', True)
        existing = col.get_preferences()
        existing.scheduling.rollover = 6
        col.set_preferences(existing)
        preset = col.decks.get_config(1)
        preset['autoplay'] = False
        col.decks.update_config(preset)
        for name in ['Grammar', 'Words']:
            note = col.new_note(col.models.by_name('Basic'))
            note['Front'] = name
            note['Back'] = 'Test'
            col.add_note(note, col.decks.id(name))
        col.close()
        original = window.size()
        window.resize(1510, 820)
        click('#anki-button')
        wait_until(lambda: window.anki_reviewer and window.anki_reviewer.decks, 30)
        pane = window.anki_reviewer
        try:
            wait_until(lambda: js('document.querySelectorAll(".anki-gear").length===2'))
            selected = 'Grammar' if pane.deck == 'Words' else 'Words'
            row = f'.anki-option[title="{selected}"]'
            click(row)
            wait_until(lambda: pane.deck == selected and pane.mode == 'home')
            QTest.qWait(250)
            hover('.anki-head h2')
            wait_until(lambda: gears() == selected)
            position = "document.querySelector('.anki-option .anki-due').getBoundingClientRect().right"
            right = js(position)
            hover('.anki-option[aria-selected=false]')
            wait_until(lambda: gears() == 'Grammar,Words')
            assert js(position) == right
            hover('.anki-head h2')
            wait_until(lambda: gears() == selected)
            click(row)
            wait_until(lambda: pane.mode == 'overview' and not pane.busy)
            assert pane.overview['counts'] == [1, 0, 0]
            wait_until(lambda: js("document.getElementById('anki-overview-title').innerText") == selected)
            assert js("document.querySelector('.anki-breakdown [data-stat=unseen]').innerText.split(/\\s+/).join()") == 'Unseen:,1,100%,100%'
            assert js("document.querySelector('.anki-estimate td').textContent") == '1 day'
            assert js("document.querySelector('.anki-study-times strong').textContent") == '0 min'
            assert js("document.getElementById('anki-overview-study').innerText") == 'Study Now'
            assert not pane.card and not pane.reviewer.reviewed
            assert js("document.activeElement.id") == 'anki-overview-study'
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Escape)
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            wait_until(lambda: js("document.activeElement.title") == selected)
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Return)
            wait_until(lambda: js("document.activeElement.id") == 'anki-overview-study')
            click('#anki-overview-options')
            wait_until(loaded, 18)
            assert not pane.view.isWindow() and pane.view.profile_private.isOffTheRecord()
            assert pane.view.page().webChannel() is None
            assert pane.view.url().scheme() == 'ukideck'
            assert editor("document.body.innerText.includes('FSRS parameters')")
            assert editor("document.body.innerText.includes('Daily Limits')")
            # This deck's limit must leave its shared preset intact.
            editor("""[...document.querySelectorAll('button')].find(
                b=>b.innerText.trim()==='This deck' && b.offsetWidth).click()""")
            QTest.qWait(130)
            editor("""(()=>{const e=document.querySelector('input[type=number]');
                e.focus(); e.value='7'; e.dispatchEvent(new Event('input',{bubbles:true}));
                e.dispatchEvent(new Event('change',{bubbles:true}));e.blur()})()""")
            QTest.qWait(120)
            editor("document.querySelector('button .save').click()")
            wait_until(lambda: pane.mode == 'overview' and not pane.busy)
            click('#anki-home')
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            click(row+' .anki-gear')
            wait_until(loaded)
            assert editor("document.querySelector('input[type=number]').value") == '7'
            # Turning off "Don't play audio automatically" edits the preset.
            # Closing it must not block navigation on the dictionary's channel.
            audio = """[...document.querySelectorAll('input[type=checkbox]')].find(
                i=>i.closest('.container')?.querySelector('h1')?.innerText.trim()==='Audio')"""
            assert editor(audio+'.checked')
            editor(audio+'.click()')
            click('#anki-options-close')
            wait_until(lambda: js("document.activeElement.id==='anki-keep-options'"))
            assert pane.discard_prompt and not pane.view.isVisible()
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Escape)
            wait_until(loaded)
            assert not editor(audio+'.checked')
            click('#anki-options-close')
            wait_until(lambda: pane.discard_prompt)
            click('#dictionary-home')
            wait_until(lambda: not pane.token and not pane.view.isVisible())
            old = pane.reviewer.process
            pane.release_hidden()
            wait_until(lambda: old.poll() is not None, 12)
            click('#anki-button')
            wait_until(loaded, 20)
            assert not pane.discard_prompt and not editor(audio+'.checked')
            editor("document.querySelector('button .save').click()")
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            click(row+' .anki-gear')
            wait_until(loaded)
            assert not editor(audio+'.checked')
            editor(audio+'.click()')
            click('#anki-options-close')
            wait_until(lambda: js("document.getElementById('anki-discard-options')?.offsetWidth"))
            click('#anki-discard-options')
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            click(row+' .anki-gear')
            wait_until(loaded)
            assert not editor(audio+'.checked')
            click('#anki-options-close')
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            click('#anki-settings')
            wait_until(lambda: pane.mode == 'settings' and not pane.busy and
                       js("document.querySelectorAll('#anki-preferences [role=tab]').length") == 7)
            assert not js("document.querySelector('.anki-workspace').offsetWidth")
            assert js("""[...document.querySelectorAll('#anki-preferences [role=tab]')]
                    .map(b=>b.innerText).join('|')""") == (
                        'Appearance|Review|Editing|Syncing|Backups|Third-Party Services|Experiments')
            assert set(json.loads(js("""JSON.stringify([...document.querySelectorAll('[data-pref]')]
                    .map(el=>el.dataset.pref))"""))) == set(pane.settings_page['values'])
            for tab, control in [('appearance','language'), ('editing','pastePng'),
                                 ('syncing','syncMedia'), ('backups','dailyBackups'),
                                 ('services',None), ('experiments','svelteEditor'), ('review','rollover')]:
                click('#anki-pref-tab-' + tab)
                selector = '[data-pref=' + control + ']' if control else '#anki-pref-hub'
                assert js(f"document.querySelector('{selector}').offsetWidth>0")
            assert not js("document.querySelector('#anki-pref-panel-appearance').offsetWidth")
            assert js("document.querySelector('[data-pref=fourButtons]').checked") is False
            assert js("document.querySelector('[data-pref=rollover]').selectedOptions[0].text") == '06:00'
            # Changes committed in a single event loop turn must all survive.
            js("""for (const name of ['fourButtons','spaceRates','remaining']) {
                document.querySelector('[data-pref='+name+']').click();
            }""")
            wait_until(lambda: pane.preferences['fourButtons'] and not pane.preferences['spaceRates']
                       and not pane.preferences['remaining'] and not pane.busy)
            js("""for (const [key,value] of [['rollover','2'],['answer3','Shift+G']]) {
                const f=document.querySelector('[data-pref='+key+']');
                f.value=value;f.dispatchEvent(new Event('change',{bubbles:true}));
            }""")
            wait_until(lambda: pane.preferences['rollover'] == 2 and not pane.busy
                       and pane.preferences['answerKeys'][2] == 'Shift+G')
            click('#anki-pref-tab-services')
            click('#anki-pref-hub')
            wait_until(lambda: pane.view and pane.view.isVisible())
            assert pane.view.login and pane.view.spec['service'] == 'AnkiHub' and not pane.view.isWindow()
            pane.view.answer(0)
            wait_until(lambda: not pane.busy and not pane.view)
            assert pane.mode == 'settings'
            click('#anki-pref-tab-syncing')
            pane.media_progress({'media': 'Transferring attachments…'})
            wait_until(lambda: js("document.getElementById('anki-pref-progress').textContent") == 'Transferring attachments…')
            pane.media_progress({'media': '', 'mediaLog': 'Complete.'})
            wait_until(lambda: js("document.getElementById('anki-pref-progress').textContent") == 'Complete.')
            assert js("document.getElementById('anki-pref-abort').hidden")
            click('#anki-pref-tab-editing')
            js("document.querySelector('[data-pref=defaultSearch]').focus()")
            wait_until(lambda: js("document.activeElement.dataset.pref") == 'defaultSearch')
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_X)
            wait_until(lambda: js("document.activeElement.value") == 'x')
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Escape)
            wait_until(lambda: pane.mode == 'home' and not pane.busy)
            assert pane.preferences['defaultSearch'] == 'x'
            click(row)
            wait_until(lambda: js("document.activeElement.id") == 'anki-overview-study')
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Space)
            wait_until(lambda: pane.card_ready and pane.positioned)
            assert not pane.back and not pane.reviewer.reviewed
            click('#anki-flip')
            wait_until(lambda: pane.back and pane.card_ready)
            assert js("document.querySelectorAll('.anki-ratings button').length") == 4
            QTest.keyClick(pane.view.focusProxy() or pane.view, Qt.Key.Key_Space)
            QTest.qWait(100)
            assert not pane.reviewer.reviewed and pane.back and pane.card_ready
            old, identity = pane.reviewer.process, pane.card.id
            click('#dictionary-home')
            wait_until(lambda: not pane.token)
            pane.release_hidden()
            wait_until(lambda: old.poll() is not None, 12)
            assert pane.suspended and pane.view is None and pane.reviewer.process is None
            click('#anki-button')
            wait_until(lambda: pane.back and pane.card_ready and not pane.busy
                       and pane.positioned and pane.view.isVisible(), 25)
            assert pane.card.id == identity and pane.reviewer.reviewed == 0
            assert pane.preferences['fourButtons'] and pane.preferences['rollover'] == 2
            # Both focus targets must honor the profile's new shortcut, even
            # after the private process restarts.
            with patch.object(pane, 'rate') as rate:
                target = pane.view.focusProxy() or pane.view
                QTest.keyClick(target, Qt.Key.Key_3)
                rate.assert_not_called()
                QTest.keyClick(target, Qt.Key.Key_G, Qt.KeyboardModifier.ShiftModifier)
                rate.assert_called_once_with(2)
                rate.reset_mock()
                js("""document.getElementById('uki-anki').dispatchEvent(
                    new KeyboardEvent('keydown',{key:'G',shiftKey:true,bubbles:true}))""")
                wait_until(lambda: rate.called)
                rate.assert_called_once_with(2)
            # Rate the only card in this fixture, then use the same shortcuts
            # as Anki from the finished deck and the isolated question.
            assert js("document.getElementById('anki-undo').disabled")
            click('button[data-rating=easy]')
            wait_until(lambda: pane.finished and not pane.busy and
                       js("!!document.querySelector('#anki-undo:enabled:not([hidden])')"))
            assert pane.reviewer.reviewed == 1
            ctrl = Qt.KeyboardModifier.ControlModifier
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Z, ctrl)
            wait_until(lambda: pane.card_ready and pane.positioned and not pane.busy)
            assert pane.card.id == identity and not pane.back and not pane.reviewer.reviewed
            QTest.keyClick(pane.view.focusProxy() or pane.view, Qt.Key.Key_Z,
                           ctrl | Qt.KeyboardModifier.ShiftModifier)
            wait_until(lambda: pane.finished and not pane.busy and pane.reviewer.reviewed == 1)
            click('#anki-undo')
            wait_until(lambda: pane.card_ready and pane.positioned and not pane.busy)
            click('#anki-redo')
            wait_until(lambda: pane.finished and not pane.busy and pane.reviewer.reviewed == 1)
            click('#anki-undo')
            wait_until(lambda: pane.card_ready and pane.positioned and not pane.busy)
            assert pane.card.id == identity and not pane.reviewer.reviewed
            # With a split, closing the native view must return keyboard
            # focus to Anki so Ctrl+Z still works from the finished list.
            token = pane.token
            click('#lookup-split')
            wait_until(lambda: pane.token != token and pane.card_ready and pane.positioned and
                       js("!!ankiCell()?.frame?.contentDocument.getElementById('uki-anki')"))
            pane.view.setFocus()
            QTest.keyClick(pane.view.focusProxy() or pane.view, Qt.Key.Key_Z,
                           ctrl | Qt.KeyboardModifier.ShiftModifier)
            wait_until(lambda: pane.finished and not pane.busy and
                       js("ankiCell().frame.contentDocument.activeElement.id === 'uki-anki'"))
            QTest.keyClick(window.web.focusProxy(), Qt.Key.Key_Z, ctrl)
            wait_until(lambda: pane.card_ready and pane.positioned and not pane.busy)
            assert pane.card.id == identity and not pane.reviewer.reviewed
            js("setLookupPaneView(ankiCell().id,'dictionary');closeExtraLookups()")
            wait_until(lambda: not pane.token and not js('motion.lookup_split'))
        finally:
            process = pane.reviewer.process
            window.release_anki_pane()
            if process:
                process.wait(timeout=15)
            window.resize(original)
        col = Collection(str(folder / 'collection.anki2'))
        try:
            selected_config = col.decks.get_deck_configs_for_update(col.decks.id(selected))
            assert selected_config.current_deck.limits.new == 7
            assert selected_config.all_config[0].config.config.new_per_day == 20
            assert not col.db.scalar('select count(*) from revlog')
        finally:
            col.close()


def check_review_resume_sync(window, js, wait_until):
    """A card reviewed elsewhere during sleep must not be graded twice."""
    from smoke_anki_sync import client_driver, device, seed, sync_server

    def click(key):
        js(f'document.getElementById("{key}").click()')

    def ready():
        return pane.card_ready and pane.positioned and not pane.busy and not pane.media

    def leave():
        process = pane.reviewer.process
        click('dictionary-home')
        wait_until(lambda: not pane.token)
        pane.release_hidden()
        wait_until(lambda: pane.suspended and process.poll() is not None, 25)
        assert process.returncode == 0

    with TemporaryDirectory() as folder, sync_server(Path(folder)):
        local, phone = Path(folder) / 'local', Path(folder) / 'phone'
        seed(local / 'anki' / 'Ukijiten')
        with device(local, 'upload') as (client, _):
            assert client.request('sync') == 'Synced'
            client.request('settings', {'autoSync': True, 'rollover': 2})
        with patch.object(window, 'anki_directory', return_value=local), client_driver('pull'):
            click('anki-button')
            wait_until(lambda: window.anki_reviewer is not None)
            pane = window.anki_reviewer
            try:
                wait_until(lambda: pane.status == 'Synced' and not pane.busy and not pane.media, 30)
                click('anki-study')
                wait_until(ready)
                original = pane.card.id
                click('anki-flip')
                wait_until(lambda: ready() and pane.back)
                leave()
                with device(phone, 'download') as (client, _):
                    assert client.request('sync') == 'Synced'
                with device(phone, 'review') as (client, _):
                    card = client.start('Practice')
                    assert card.id == original
                    client.request('reveal', card.serial)
                    expected = client.rate(card.serial, 3).id
                    client.request('settings', {'rollover': 8})
                    assert client.request('sync') == 'Synced'
                click('anki-button')
                wait_until(ready, 30)
                assert pane.card.id == expected != original and not pane.back
                assert pane.preferences['rollover'] == 8 and not pane.reviewer.sync_on_open
                click('anki-flip')
                wait_until(lambda: ready() and pane.back)
                leave()
                # Unavailable sync server. Keep the same answer usable offline.
                with client_driver('offline'):
                    click('anki-button')
                    wait_until(ready, 30)
                    assert pane.card.id == expected and pane.back
                    assert 'Sync did not finish' in pane.status
                    leave()
            finally:
                process = pane.reviewer.process
                window.release_anki_pane()
                if process:
                    process.wait(timeout=15)
