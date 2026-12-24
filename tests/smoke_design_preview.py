"""Check the standalone preview in a real WebEngine with no application profile."""
from pathlib import Path
import sys
import time

from PySide6.QtTest import QTest
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.design_preview import document, THEMES


def run():
    app = QApplication([])
    view = QWebEngineView()
    view.resize(1280, 795)

    def js(script):
        values = []
        view.page().runJavaScript(script, values.append)
        timeout = time.monotonic() + 4
        while not values and time.monotonic() < timeout:
            QTest.qWait(10)
        assert values, 'WebEngine did not respond'
        return values[0]

    loaded = []
    view.loadFinished.connect(loaded.append)
    view.setHtml(document())
    view.show()
    try:
        for _ in range(200):
            if loaded:
                break
            QTest.qWait(25)
        assert loaded == [True]
        assert js('document.querySelectorAll("#picker .choices button").length') == 5
        js("""(() => {
            const picker = document.querySelector('#pref-theme');
            picker.selectedIndex = 1;
            picker.dispatchEvent(new Event('change'));
        })()""")
        assert js("themeSelect.selectedIndex === 1 && document.querySelector('#theme').textContent === themes[themeSelect.value]")
        for narrow in (False, True):
            if narrow:
                js('document.getElementById("width").click()')
            for index, theme in enumerate(THEMES.values()):
                page, layout = divmod(index % 6, 3)
                js(f'display({page},{layout});setTheme({theme!r})')
                QTest.qWait(350)
                assert js("document.querySelector('#pref-theme')?.value") == theme
                assert js("themeSelect.value") == theme
                assert js('main.scrollWidth <= main.clientWidth + 1'), (narrow, page, layout)
                assert js('main.clientHeight > 0')
                if page:
                    assert js('stats.querySelectorAll(".stats-heatmap i").length') > 700
                else:
                    assert js('prefs.textContent.includes("App behavior")')
        print("Settings and Stats previews passed in wide and narrow layouts.")
    finally:
        view.close()
        app.processEvents()


if __name__ == '__main__':
    run()
