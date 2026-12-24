"""Exercise the navbar and real card renderer with an in-memory AnkiConnect fixture."""
import base64
import json
from threading import Event
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from anki_surface import ANKIWEB_URL, AnkiWebView


def check_anki_review(window, js, wait_until):
    state = {'side': '', 'reviews': [], 'syncs': 0, 'online': True}
    reveal = Event()
    data = dict(id='17', noteId='9', deck={'name': 'JP'}, templateIndex=1)
    markup = dict(cardId='17', questionHtml=(
        '<div class="lapis-card"><div id="click" class="tappable">'
        '<div class="front-vocab"><ruby>水<rt>みず</rt></ruby></div>'
        '<div class="front-sentence" hidden>水を飲む。</div></div></div><img src="絵 1.gif">'
        '<script>localStorage.setItem("my-mode","vertical");'
        'document.getElementById("click").addEventListener("click",()=>{'
        'for (const el of document.querySelectorAll("#click > div")) el.hidden = !el.hidden;'
        '});</script>'),
        answerHtml='<b>water</b>', css=(
            'body.card,html,#qa,.lapis-card {background:#2c2c2c!important;color:#fff!important}'
            '.card2 #qa ruby { color: rgb(10, 145, 84); }'))

    def mock_rpc(config, method, **params):
        if method == 'collection.get':
            if state.get('slow'):
                assert state['slow'].wait(10)
            if not state['online']:
                raise ValueError('AnkiConnect unavailable')
            return {'session': 'test', 'profile': 'Fixture', 'scheduler': 'fsrs'}
        if method == 'decks.list':
            return [{'name': name} for name in ['JP::Words', 'JP', 'Z & <test>']]
        if method == 'decks.getCounts':
            if params['deck']['name'] == 'JP::Words':
                return {'new': 5, 'learning': 2, 'review': 117}
            if params['deck']['name'].startswith('Z'):
                return {'new': 0, 'learning': 0, 'review': 0}
            return {'new': int(not state['reviews']), 'learning': 0, 'review': 0}
        if method == 'cards.search':
            return {'ids': ['17'] if 'absent' not in params['query'] else [], 'nextCursor': None}
        if method == 'cards.get':
            return data
        if method == 'cards.render':
            return markup
        if method == 'notes.get':
            return {'fields': {'Meaning': 'water'}, 'noteType': {'name': 'Typed'}}
        if method == 'media.get':
            assert params['filename'] == '絵 1.gif'
            gif = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x01D\x00;'
            return {'data': base64.b64encode(gif).decode()}
        if method == 'reviewer.get':
            if not state['side']:
                return {'active': False}
            return dict(card=data, rendered=markup, stateToken='token', active=True, side=state['side'],
                        answers=[{'rating': rating, 'label': '5d'} for rating in ('again', 'hard', 'good', 'easy')])
        if method == 'application.navigate':
            state['side'] = 'question'
            return {'changed': True}
        if method == 'reviewer.showAnswer':
            assert reveal.wait(12)
            state['side'] = 'answer'
            return {'changed': True}
        if method == 'reviewer.answer':
            state['side'] = ''
            state['reviews'].append(params['rating'])
            return {'cardId': '17', 'reviewId': '19'}
        if method == 'collection.sync':
            state['syncs'] += 1
            return {'collectionComplete': True}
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

    with (patch('anki_review.rpc', side_effect=mock_rpc),
          patch('anki_review.anki_request', side_effect=AssertionError('unexpected legacy request')),
          patch('yomitan_profile.overlay_profile', return_value=None)):
        assert js("!!document.querySelector('#anki-button svg')")
        click('anki-button')
        wait_until(lambda: enabled('anki-study'))
        review = window.anki_reviewer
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

        with patch.dict(markup, questionHtml='水 [[type:Meaning]]', answerHtml='[[type:Meaning]]'):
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
        wait_until(lambda: state['syncs'] == 1 and review.status == 'Synced' and enabled('anki-refresh'))
        state['online'] = False
        click('anki-refresh')
        wait_until(lambda: review.mode == 'offline' and enabled('anki-reconnect'))
        assert 'Open Anki' in review.status
        assert js("document.getElementById('anki-login').offsetWidth>125")
        # No network or credentials. Exercise both entry points, the separate
        # browser session, and return from AnkiWeb without a desktop connection.
        with patch.object(AnkiWebView, 'open_decks') as navigate:
            click('anki-login')
            wait_until(lambda: review.website and review.positioned and review.view.isVisible())
            profile = review.view.page().profile()
            assert profile.isOffTheRecord() and profile != window.web.page().profile()
            assert review.view.page().webChannel() is None and navigate.call_count == 1
            allow = review.view.page().acceptNavigationRequest

            def blocked(url):
                info = Mock()
                info.requestUrl.return_value = QUrl(url)
                profile.guard.interceptRequest(info)
                return info.block.called

            # AnkiWeb moves between two origins during an ordinary review.
            # A working sign-in page alone does not guarantee access to cards.
            for url in ['https://ankiweb.net/account/login', ANKIWEB_URL,
                        'https://ankiuser.net/study', 'https://ankiuser.net/add']:
                assert allow(QUrl(url), None, True) and not blocked(url)
            assert allow(QUrl('https://ankiuser.net/study'), None, False)
            assert not allow(QUrl(ANKIWEB_URL), None, False)
            assert not blocked('https://media.ankiuser.net/example.jpg')
            assert not allow(QUrl('https://media.ankiuser.net/'), None, True)
            for url in ['file:///tmp/deck', 'ukicard://view/', 'http://127.0.0.1:8765/',
                        'https://ankiuser.net.example.org/', 'https://exampleankiuser.net/',
                        'https://ankiweb.net@example.org/', 'https://example.org@ankiuser.net/',
                        'https://ankiweb.net.example.org/', 'http://ankiweb.net/', 'https://ankiweb.net:8443/']:
                assert not allow(QUrl(url), None, True) and blocked(url)
            with patch.object(AnkiWebView, 'url', return_value=QUrl('https://ankiuser.net/study?secret=test')):
                review.view.urlChanged.emit(review.view.url())
                wait_until(lambda: js("document.getElementById('anki-web-host').textContent") == 'ankiuser.net')
                assert not js("document.getElementById('uki-anki').innerText.includes('secret')")
            assert not enabled('anki-sync') and not js("document.querySelector('.anki-controls').checkVisibility()")
            with patch('anki_pane.QDesktopServices.openUrl') as external:
                click('anki-external')
                wait_until(lambda: external.called)
                assert external.call_args.args[0].toString() == ANKIWEB_URL
            click('dictionary-home')
            wait_until(lambda: not review.token and not review.view.isVisible())
            click('anki-button')
            wait_until(lambda: review.website and review.view.isVisible())
            assert navigate.call_count == 1
            click('anki-home')
            wait_until(lambda: not review.website and enabled('anki-reconnect'))
            state['online'] = True
            click('anki-reconnect')
            wait_until(lambda: enabled('anki-web') and enabled('anki-study'))
            # A slow/failed desktop connection must not delay the web button or
            # subsequently replace the user's login form with the offline page.
            state['slow'] = Event()
            state['online'] = False
            try:
                click('anki-refresh')
                wait_until(lambda: review.connecting and enabled('anki-web'))
                click('anki-web')
                wait_until(lambda: review.website and review.view.isVisible())
            finally:
                state['slow'].set()
            wait_until(lambda: not review.connecting)
            assert review.website and review.view.isVisible()
            assert profile == review.view.page().profile()
            state['online'] = True
            click('anki-home')
        wait_until(lambda: review.mode == 'home' and enabled('anki-study'))
        assert state['reviews'] == ['good'] and state['syncs'] == 1
        click('dictionary-home')
        wait_until(lambda: not review.token)
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'false'
        window.release_anki_pane()
