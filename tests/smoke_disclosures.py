"""Check disclosure layout motion, including interrupted transitions."""
import json
from pathlib import Path
import sys
import time
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView

root=Path(__file__).resolve().parents[1]
app=QApplication([]);view=QWebEngineView();view.resize(600,600);view.show()
view.setHtml('<style>*{box-sizing:border-box}details{border:1px solid}summary{height:30px}</style><details open id="section"><summary>Section</summary><div id="content" style="height:220px">Content</div></details><div id="after">After</div><script>'+ (root/'disclosures.js').read_text()+'</script>')
QTest.qWait(150)
def js(code):
    output=[];view.page().runJavaScript(code,output.append)
    deadline=time.monotonic()+3
    while not output and time.monotonic()<deadline:app.processEvents();time.sleep(.005)
    return output[0]
start=js("document.getElementById('after').getBoundingClientRect().top")
js("document.querySelector('summary').click()")
assert js("document.querySelector('details').open")
QTest.qWait(80)
middle=js("document.getElementById('after').getBoundingClientRect().top")
assert 40<middle<start,(middle,start)
assert js("document.getElementById('content').getBoundingClientRect().height")==220
QTest.qWait(250)
assert not js("document.querySelector('details').open")
js("document.querySelector('summary').click()")
QTest.qWait(60)
js("document.querySelector('summary').click()")
QTest.qWait(300)
assert not js("document.querySelector('details').open")
assert js("document.querySelector('details').style.height")==''
js("document.querySelector('details').className='dictionary';document.getElementById('content').style.height='3000px';document.querySelector('summary').click()")
QTest.qWait(90)
assert 32<js("document.querySelector('details').getBoundingClientRect().height")<3002
assert 0<float(js("getComputedStyle(document.querySelector('details')).opacity"))<1
QTest.qWait(350)
assert js("document.querySelector('details').getBoundingClientRect().height")==3032
assert js("getComputedStyle(document.querySelector('details')).opacity")=='1'
print('Disclosure flow, dictionary expansion and interrupted transitions passed.')
view.close()
