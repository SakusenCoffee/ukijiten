"""Exercise the real profile bridge, widget grid and game summaries in the Qt fixture."""
import json

from PySide6.QtTest import QTest


def check_profiles(window, root, js, wait_until):
    def wait(code):
        wait_until(lambda: js(code))

    def click(selector):
        assert js(f"!!document.querySelector({json.dumps(selector)})"), selector
        js(f"document.querySelector({json.dumps(selector)}).click()")

    def submit(name):
        js(f"""(()=>{{
          const f=document.querySelector('.profile-form form');
          f.querySelector('input').value={json.dumps(name)};
          f.requestSubmit();
        }})()""")

    wait("readingStats?.profiles?.active==='main' && !!document.querySelector('#profile-switch')")
    assert js("document.querySelector('.profile-heading h2').textContent==='Profile' && !document.querySelector('.stats-index,.stats-jump,.stats-status')")
    main_total = window.stats_store.summary()['total']
    main_config = window.source_settings.public()
    shared = js('JSON.stringify([motion.navbar_layout,motion.avatar_enabled,motion.panel_color,paneTheme().key])')
    dictionary_state = list(window.db.execute('SELECT id,enabled FROM dictionaries ORDER BY id'))
    wait_until(lambda: not window.stats_refresh_future and not window.stats_import_future)
    click('#profile-switch')
    click('#profile-create')
    submit('main')
    wait("document.querySelector('.profile-error')?.textContent.includes('already exists')")
    assert window.learning_profiles.active == 'main'
    submit('中文')
    wait("readingStats.profiles.active!=='main' && document.querySelector('#profile-switch')?.title==='中文'")
    second = window.learning_profiles.active
    assert window.stats_dir == root / 'profiles' / second
    assert window.stats_store.summary()['total'] == 0
    assert not window.source_settings.values['gsm']['enabled']
    assert not window.source_settings.values['mokuro_browser']['enabled']
    assert not window.source_settings.values['anki']['enabled']
    assert window.dictionary_sources.public() == main_config
    assert window.profile_gsm_path() is False
    wait("document.querySelector('.widget-game-count')?.textContent==='0 games'")
    assert js("document.querySelector('.stats-card-characters strong').textContent==='0'")
    assert js('JSON.stringify([motion.navbar_layout,motion.avatar_enabled,motion.panel_color,paneTheme().key])') == shared
    assert list(window.db.execute('SELECT id,enabled FROM dictionaries ORDER BY id')) == dictionary_state

    click('#profile-switch')
    click('#profile-rename')
    submit('Chinese')
    wait("document.querySelector('#profile-switch').title==='Chinese' && document.querySelector('.profile-panel').hidden")
    click('#stats-add-widget')
    assert js("document.querySelectorAll('[data-add-widget] .stats-service-icon').length>=30")
    QTest.qWait(235)
    window.web.grab().save('/tmp/uki-widgets.png')
    click('[data-add-widget=anilist]')
    wait("!!document.querySelector('[data-widget=anilist] [data-connect=anilist]') && !widgetSavePending")
    click('[data-widget=anilist] [data-connect=anilist]')
    wait("document.querySelector('[data-source=anilist]')?.open")
    click('.stats-options-heading .dictionary-back-icon')
    wait("!!document.querySelector('[data-widget=anilist] [data-connect=anilist]')")
    click('#stats-add-widget')
    click('[data-add-widget=readingTime]')
    wait("!!document.querySelector('[data-widget=readingTime]') && !widgetSavePending")
    click('#stats-edit-widgets')
    click('[data-widget=readingTime] .widget-width')
    wait("document.querySelector('[data-widget=readingTime]').dataset.width==='2' && !widgetSavePending")
    click('[data-widget=readingTime] [aria-label="Move earlier"]')
    wait("document.querySelector('[data-widget=readingTime]').nextElementSibling?.dataset.widget==='anilist' && !widgetSavePending")
    click('[data-widget=anilist] .widget-remove')
    wait("!document.querySelector('[data-widget=anilist]') && !widgetSavePending")
    click('#stats-edit-widgets')
    saved = window.stats_store.preference('stats_widgets',None)
    assert saved[-1] == {'id':'readingTime', 'width':2}
    assert 'error' in json.loads(window.bridge.stats_save_widgets(json.dumps({'active':'main','widgets':[]})))
    assert 'error' in json.loads(window.bridge.stats_add_entry(json.dumps(
        {'learner':'main','characters':100,'hours':0,'minutes':1})))
    assert not window.stats_store.summary()['total']

    # A single game has one character record and one timer record for the day.
    game = 'fixture'
    window.capture_games.profiles[game] = {'title':'遊戲 Testing'}
    window.stats_store.save_capture_games(window.capture_games.profiles,'auto')
    source = 'Screen OCR · ' + game
    window.stats_store.record_game_ocr('test','學習中文',0,characters=4,source=source)
    window.stats_store.record_game_ocr('test','',120,source=source)
    window.refresh_reading_stats()
    wait("readingStats.total===4 && document.querySelector('[data-widget=readingTime] strong').textContent==='2m'")
    wait("document.querySelector('.game-quick-row')?.textContent.includes('4 chars · 2m')")
    js("window.originalGameRow=document.querySelector('.game-quick-row')")
    window.stats_store.record_game_ocr('test','',60,source=source)
    window.refresh_reading_stats()
    wait("document.querySelector('.game-quick-row')?.textContent.includes('4 chars · 3m')")
    assert js("originalGameRow===document.querySelector('.game-quick-row')")
    js("delete window.originalGameRow")
    click('.game-quick-row')
    wait("!!document.querySelector('#profile-game-detail .game-charts') && document.querySelector('.stats-dashboard').hidden")
    assert js("document.querySelector('#profile-game-detail h2').textContent") == '遊戲 Testing'
    click('#profile-game-detail .stats-top button')
    wait("!document.querySelector('#profile-game-detail') && !document.querySelector('.stats-dashboard').hidden")
    click('#profile-switch')
    click('[data-learner=main]')
    wait("readingStats.profiles.active==='main' && document.querySelector('#profile-switch')?.title==='Main'")
    assert window.stats_store.summary()['total'] == main_total
    assert window.stats_dir == root and window.source_settings.public() == main_config
    assert window.stats_store.preference('stats_widgets',None) is None
    assert not js("!!document.querySelector('[data-widget=readingTime]')")
    click('#profile-switch')
    click('[data-learner="'+second+'"]')
    wait("readingStats.total===4 && document.querySelector('#profile-switch')?.title==='Chinese'")
    assert window.stats_store.preference('stats_widgets',None) == saved
    wait("document.querySelector('.game-quick-row')?.textContent.includes('遊戲 Testing')")
    click('#stats-edit-widgets')
    click('#stats-restore')
    wait("!document.querySelector('[data-widget=readingTime]') && !widgetSavePending")
    assert window.stats_store.preference('stats_widgets','missing') is None
    click('#stats-edit-widgets')
    click('#profile-switch')
    click('[data-learner=main]')
    wait("readingStats.profiles.active==='main'")
    QTest.qWait(50)
    assert window.stats_store.summary()['total'] == main_total
