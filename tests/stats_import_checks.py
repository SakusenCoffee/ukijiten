"""Exercise the profile and file routes through the actual Qt bridge."""
from unittest.mock import patch


def check_anime_imports(window, js, wait_until, root, floating):
    original = window.stats_store.summary()
    js("document.querySelector('[data-add-source=anilist]').click()")
    assert js("!document.querySelector('#stats-source-picker').open && document.querySelector('[data-source=anilist]').open")
    with patch('anime_watch.fetch_seconds', return_value=12300) as fetch:
        js("""(()=>{
          const box=document.querySelector('[data-source=anilist] .stats-profile-actions input');
          box.value='https://anilist.co/user/reader';
          box.dispatchEvent(new Event('input'));box.nextElementSibling.click();
        })()""")
        wait_until(lambda: js("readingStats.anime_sources?.anilist?.seconds===12300 && !readingStats.importing"))
        fetch.assert_called_once_with('anilist', 'reader')
    assert js("document.querySelector('[data-source=anilist] .stats-source-caption').textContent.includes('3h 25m')")
    assert window.stats_store.summary()['seconds'] == original['seconds'] + 12300
    path = root / 'mal.json'
    path.write_text('{"anime_statistics":{"num_days_watched": 0.25}}')
    with patch.object(floating.QFileDialog, 'getOpenFileName', return_value=(str(path),'')):
        js("document.querySelector('[data-add-source=myanimelist]').click();document.querySelector('[data-source=myanimelist] .stats-profile-actions button:last-child').click()")
        wait_until(lambda: js("readingStats.anime_seconds===33900"))
    assert window.stats_store.summary()['days'] == original['days']
    js("document.querySelector('[data-source=anilist] [data-metric=include_time]').click()")
    wait_until(lambda: js("readingStats.anime_seconds===21600"))
    js("document.querySelector('.stats-options-heading .dictionary-back-icon').click()")
    assert js("document.querySelector('#stats-anime-time .stats-section-head span').textContent==='6h 0m'")
    assert js("document.querySelectorAll('.stats-anime-row').length===2 && document.querySelector('.stats-card-total').textContent.includes('anime')")
    js("document.getElementById('stats-settings').click()")
    js("document.querySelector('[data-source=anilist] [data-metric=include_time]').click()")
    wait_until(lambda: js("readingStats.anime_seconds===33900"))
    for key in ('anilist','myanimelist'):
        js(f"document.querySelector('[data-source={key}] .stats-source-setup > button').click()")
        wait_until(lambda: js(f"!document.querySelector('[data-source={key}]')"))
    wait_until(lambda:js("readingStats.anime_seconds===0"))
    assert window.stats_store.summary()['seconds'] == original['seconds']
