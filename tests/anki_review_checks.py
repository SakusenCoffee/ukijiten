"""Exercise the navbar and real card renderer with an in-memory AnkiConnect fixture."""
import base64
import json
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def check_anki_review(window, js, wait_until):
    state = {'side': '', 'reviews': [], 'syncs': 0, 'online': True}
    reveal = Event()
    data = dict(id='17', noteId='9', deck={'name': 'JP'}, templateIndex=1)
    markup = dict(cardId='17', questionHtml=(
        '<ruby>水<rt>みず</rt></ruby><img src="絵 1.gif">'
        '<script>localStorage.setItem("my-mode","vertical")</script>'),
        answerHtml='<b>water</b>', css='.card2 #qa { color: rgb(10, 145, 84); }')

    def mock_rpc(config, method, **params):
        if method == 'collection.get':
            if not state['online']:
                raise ValueError('AnkiConnect unavailable')
            return {'session': 'test', 'profile': 'Fixture', 'scheduler': 'fsrs'}
        if method == 'decks.list':
            return [{'name': 'JP'}]
        if method == 'decks.getCounts':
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
        assert card_js('[typeof qt,document.images[0].naturalWidth,getComputedStyle(document.querySelector("#qa")).color]') == [
            'undefined', 1, 'rgb(10, 145, 84)']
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
            wait_until(lambda: ready() and enabled('anki-night'))
            night = review.night
            click('anki-night')
            wait_until(lambda: card_js('document.body.classList.contains("nightMode")') != night)
            assert card_js('document.querySelector("#typeans").value') == 'water r123'
            QTest.keyClick(field, Qt.Key.Key_Return)
            wait_until(lambda: ready() and review.back)
            assert card_js('document.querySelector("#typedResponse").textContent') == 'water r123'
            assert card_js('document.querySelector("#typedResponse .typeBad").textContent') == ' r123'
            assert card_js('document.querySelector("#typedCorrection").textContent') == 'water'
            wait_until(lambda: enabled('anki-night'))
            click('anki-night')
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
        state['online'] = True
        click('anki-reconnect')
        wait_until(lambda: review.mode == 'home' and enabled('anki-study'))
        click('dictionary-home')
        wait_until(lambda: not review.token)
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'false'
        window.release_anki_pane()
