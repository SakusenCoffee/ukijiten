"""Check disclosure layout motion, including interrupted transitions."""
from pathlib import Path
import time

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView


def wait_until(condition, message):
    deadline = time.monotonic() + 10
    while not condition():
        if time.monotonic() >= deadline:
            raise AssertionError(message)
        QTest.qWait(10)


def run():
    root = Path(__file__).resolve().parents[1]
    app = QApplication([])
    view = QWebEngineView()
    view.resize(600, 600)
    loaded = []
    view.loadFinished.connect(loaded.append)

    def js(code):
        output = []
        view.page().runJavaScript(code, output.append)
        wait_until(lambda: output, 'No reply from WebEngine')
        return output[0]

    def click_and_pause(milliseconds):
        # Sample an actual animation deterministically even on a busy runner.
        assert js(f"""(() => {{
          document.querySelector('summary').click();
          const animation = section.getAnimations()[0];
          if (!animation) return false;
          animation.pause();
          animation.currentTime = {milliseconds};
          return true;
        }})()"""), 'Expected disclosure animation'

    def finish():
        js("section.getAnimations()[0].play()")
        wait_until(lambda: js("section.getAnimations().length === 0"),
                   'Disclosure animation did not complete')

    try:
        view.show()
        view.setHtml(
            '<style>*{box-sizing:border-box}details{border:1px solid}summary{height:30px}</style>'
            '<details open id="section"><summary>Section</summary><div id="content" '
            'style="height:220px">Content</div></details><div id="after">After</div><script>'
            + (root / 'disclosures.js').read_text(encoding='utf-8')
            + "const section = document.getElementById('section');</script>"
        )
        wait_until(lambda: loaded, 'Disclosure page failed to load')
        assert loaded == [True]
        after = "document.getElementById('after').getBoundingClientRect().top"
        start = js(after)
        click_and_pause(80)
        assert js('section.open')
        middle = js(after)
        assert 40 < middle < start, (middle, start)
        assert js("document.getElementById('content').getBoundingClientRect().height") == 220
        finish()
        assert not js('section.open')

        click_and_pause(60)
        click_and_pause(80)
        finish()
        assert not js('section.open')
        assert js('section.style.height') == ''

        js("section.className='dictionary';document.getElementById('content').style.height='3000px'")
        click_and_pause(90)
        assert 32 < js('section.getBoundingClientRect().height') < 3002
        assert 0 < float(js('getComputedStyle(section).opacity')) < 1
        finish()
        assert js('section.getBoundingClientRect().height') == 3032
        assert js('getComputedStyle(section).opacity') == '1'
        print('Disclosure flow, dictionary expansion and interrupted transitions passed.')
    finally:
        view.close()
        app.processEvents()


if __name__ == '__main__':
    run()
