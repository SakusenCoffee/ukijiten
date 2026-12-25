"""Exercise the real gallery, profile card and capture configuration in Qt."""
from unittest.mock import patch


def check_game_library(window, js, wait_until):
    def wait(code):
        wait_until(lambda:js(code))

    def click(selector):
        js(f"document.querySelector('{selector}').click()")

    games = window.capture_games
    games.profiles.update({
        'river':{'title':'川', 'match_aliases':['River'], 'manual_metadata':True},
        'mountain':{'title':'Mountain', 'manual_metadata':True},
    })
    games.save()
    js("window.previousControls = document.getElementById('capture-configuration-tab-window')")
    with patch('capture_games.lookup_game_details',return_value={}):
        click('#capture-change-game')
        wait("document.querySelectorAll('.game-library-choose').length===2")
        assert js("!document.getElementById('capture-pane-ocr').getClientRects().length")
        assert js("!!document.getElementById('capture-game').getClientRects().length")
        js("""(()=>{const s=document.querySelector('.game-library-filters input');
            s.value='river';s.dispatchEvent(new Event('input'));})()""")
        assert js("document.querySelectorAll('.game-library-choose').length===1")
        click('.game-library-details')
        wait("document.querySelector('.game-hero h2')?.textContent==='川'")
        assert not games.active
        click('.game-detail-navigation button')
        click('.game-library-choose')
        wait("document.getElementById('capture-pane-games').hidden && document.querySelector('.capture-game-title a').textContent==='川'")
        assert games.active == 'river' and window.screen_ocr.game_source == 'Screen OCR · river'
        assert js("previousControls === document.getElementById('capture-configuration-tab-window')")
        js("delete window.previousControls")
        click('#capture-change-game')
        wait("document.querySelector('.game-library-choose[aria-current=true]')?.dataset.gameId==='river'")
        click('[data-choice=auto]')
        wait("document.getElementById('capture-pane-games').hidden")
        assert games.choice == 'auto'
        games.profiles.clear()
        games.save()
        click('#capture-change-game')
        wait("document.querySelector('.game-library [role=status]')?.textContent.startsWith('No games')")
