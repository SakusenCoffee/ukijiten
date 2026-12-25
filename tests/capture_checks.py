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


def check_gamepad_settings(window, js, wait_until):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QFileDialog

    pad = window.screen_ocr.gamepad
    def change(key, value):
        js(f"""(() => {{
            const field = document.querySelector('#capture-gamepad-settings [data-setting={key}]');
            field.value = '{value}';
            field.dispatchEvent(new Event('change'));
        }})()""")
        wait_until(lambda: pad.settings[key] == value)

    assert js("""[...document.querySelectorAll('.capture-gamepad-bindings > div > span')]
        .map(node=>node.textContent.replace(/.* lookup$/,'lookup')).join('|')===
        'Overlay controls|lookup|Cursor|Move left|Move right|Move up|Move down'""")
    assert js("document.querySelector('[data-setting=show_boxes]').checked")
    assert js("document.querySelector('[data-setting=stick] option[value=touchpad]').textContent==='DualSense touchpad'")
    js("document.querySelector('.capture-cursor-preview').click()")
    assert js("!document.getElementById('capture-cursor-settings').hidden")
    change('cursor_size',42)
    change('cursor_style','arrow')
    wait_until(lambda: js("document.querySelector('#capture-cursor-settings output').textContent==='42 px'"))
    change('box_color','#994400')
    # Exercise both the selected controller and keyboard layout without grabbing a physical device.
    change('stick','touchpad')
    change('device','keyboard')
    wait_until(lambda: js("document.querySelector('[data-setting=stick]').hidden"))
    image = QImage(64,32,QImage.Format.Format_ARGB32)
    image.fill(QColor('#52a4e9'))
    file = str(pad.path.with_name('sample-pointer.png'))
    assert image.save(file)
    with patch.object(QFileDialog, 'getOpenFileName', return_value=(file,'')):
        js("document.querySelector('.capture-cursor-choose').click()")
        wait_until(lambda: pad.settings['cursor_style']=='image')
    wait_until(lambda: js("document.querySelector('.capture-cursor-sample img').naturalHeight===48"))
    js("document.querySelector('.capture-cursor-remove').click()")
    wait_until(lambda: pad.settings['cursor_style']=='ring' and not pad.image_path.exists())
