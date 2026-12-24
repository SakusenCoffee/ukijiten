"""Exercise the themed review UI with a temporary private collection and fake pipe."""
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
        assert js("document.querySelector('#uki-anki h2').textContent") == 'Anki'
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
        assert card_js('getComputedStyle(document.querySelector(".front-vocab")).color') == review.appearance['headword']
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
        js("setPanelVisible(false,true)")
        wait_until(lambda: not review.view.isVisible())
        js("showPanel()")
        wait_until(ready)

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
            wait_until(lambda: review.appearance['headword'] != before['headword'])
            wait_until(lambda: card_js('getComputedStyle(document.body).color') == review.appearance['definition'])
            assert card_js('document.querySelector("#typeans").value') == 'water r123'
            QTest.keyClick(field, Qt.Key.Key_Return)
            wait_until(lambda: ready() and review.back)
            assert card_js('document.querySelector("#typedResponse").textContent') == 'water r123'
            assert card_js('document.querySelector("#typedResponse .typeBad").textContent') == ' r123'
            assert card_js('document.querySelector("#typedCorrection").textContent') == 'water'
            window.bridge.theme_command('select',json.dumps({'name':'main'}))
            wait_until(lambda: review.appearance['headword'] == before['headword'])
            assert not state['reviews']
        js("document.getElementById('anki-query').value='absent';document.querySelector('.anki-search').requestSubmit()")
        wait_until(lambda: review.mode == 'empty' and enabled('anki-home'))
        click('anki-home')
        wait_until(lambda: enabled('anki-study'))
        click('anki-study')
        wait_until(lambda: ready() and review.mode == 'study' and enabled('anki-flip'))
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
        assert js("document.querySelector('[data-rating=good]').textContent") == 'Good5d'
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
        with patch('anki_pane.QFileDialog.getOpenFileName', return_value=(str(Path(root) / 'test.apkg'), '')):
            click('anki-import')
            wait_until(lambda: 'Import' in review.decks and not review.busy)
        click('dictionary-home')
        wait_until(lambda: not review.token)
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'false'
        window.release_anki_pane()
