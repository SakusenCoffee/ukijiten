"""Exercise the navbar and real card renderer with an in-memory AnkiConnect fixture."""
import base64
import json
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def check_anki_review(window, js, wait_until):
    state = {'side': '', 'reviews': [], 'syncs': 0, 'online': True}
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

    def open_window():
        js("document.getElementById('anki-button').click()")
        wait_until(lambda: getattr(window, 'anki_reviewer', None) is not None)
        review = window.anki_reviewer
        wait_until(lambda: not review.busy)
        return review

    def close_window(review):
        review.close()
        wait_until(lambda: not window.anki_reviewer)
        wait_until(lambda: js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'false')

    def ready():
        return not review.busy and review.card_ready

    def card_js(script):
        values = []
        review.view.page().runJavaScript('JSON.stringify(' + script + ')', values.append)
        wait_until(lambda: bool(values))
        return json.loads(values[0])

    with (patch('anki_review.rpc', side_effect=mock_rpc),
          patch('anki_review.anki_request', side_effect=AssertionError('unexpected legacy request')),
          patch('yomitan_profile.overlay_profile', return_value=None)):
        assert js("!!document.querySelector('#anki-button svg')")
        review = open_window()
        assert review.mode == 'home', review.status.text()
        assert window.has_owned_popup()
        assert js("document.getElementById('anki-button').getAttribute('aria-pressed')") == 'true'
        assert open_window() is review
        review.open_browser.click()
        wait_until(ready)
        assert review.mode == 'browse'
        assert review.view.profile_private.isOffTheRecord()
        assert card_js('[typeof qt,document.images[0].naturalWidth,getComputedStyle(document.querySelector("#qa")).color]') == [
            'undefined', 1, 'rgb(10, 145, 84)']
        review.flip.click()
        wait_until(ready)
        assert card_js('document.querySelector("#qa").textContent') == 'water'
        assert card_js('localStorage.getItem("my-mode")') == 'vertical'
        assert not state['reviews']
        review.search.setText('absent')
        review.search_button.click()
        wait_until(lambda: not review.busy and review.mode == 'empty')
        review.home.click()
        wait_until(lambda: not review.busy)
        review.study.click()
        wait_until(ready)
        QTest.keyClick(review, Qt.Key.Key_Space)
        wait_until(lambda: ready() and review.back)
        assert review.ratings[2].text() == 'Good\n5d'
        QTest.keyClick(review, Qt.Key.Key_3)
        review.rate(2)
        wait_until(lambda: not review.busy and review.mode == 'home')
        assert state['reviews'] == ['good']
        assert review.finish_sync.isVisible()
        review.finish_sync.click()
        wait_until(lambda: not review.busy)
        assert state['syncs'] == 1 and review.status.text() == 'Synced'
        close_window(review)
        state['online'] = False
        review = open_window()
        assert review.mode == 'offline' and 'Open Anki' in review.status.text()
        state['online'] = True
        review.retry.click()
        wait_until(lambda: not review.busy)
        assert review.mode == 'home'
        close_window(review)

    # The offscreen platform can leave no active window after a dialog closes.
    # A scripted click won't restore focus like a real click. Wait for both Qt
    # and the page to finish the handoff before opening the next navbar menu.
    window.activateWindow()
    wait_until(lambda: window.isActiveWindow() and js('windowActive && !ownedPopupOpen'))
