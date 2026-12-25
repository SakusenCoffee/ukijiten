"""Run Anki's optional custom scheduling hook in the private Anki process.

A fresh worker sees only the scheduler's states, custom data and context. It
has neither the card DOM nor Anki's web bridge. The ordinary review path
never imports this module or allocates another WebEngine page.
"""
import json

from aqt.qt import (
    QCoreApplication, QEventLoop, QTimer, QWebEnginePage, QWebEngineProfile,
    QWebEngineUrlRequestInterceptor,
)
from google.protobuf.json_format import MessageToDict, Parse, ParseError


class _Offline(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        if info.requestUrl().scheme() not in ('data', 'blob'):
            info.block(True)


# Match Anki's mutateNextCardStates interface. In particular each answer gets
# its own copy of the previous custom data and the seed is a 64-bit integer.
WORKER = """
onmessage = async ({data: {states, ctx}}) => {
    const data = {};
    const grades = ['again','hard','good','easy'];
    for (const name of grades) {
        try { data[name] = JSON.parse(states.current.customData); }
        catch { data[name] = {}; }
    }
    ctx.seed = BigInt(ctx.seed);
    try {
        await customize(states, data, ctx);
        for (const name of grades) states[name].customData = JSON.stringify(data[name]);
        postMessage(JSON.stringify(states));
    } catch { postMessage(''); }
};
async function customize(states, customData, ctx) {
"""

START = """
((source, payload) => {
    window.result = null;
    const url = URL.createObjectURL(new Blob([source], {type:'text/javascript'}));
    const worker = window.worker = new Worker(url);
    URL.revokeObjectURL(url);
    worker.onerror = () => { window.result = ''; };
    worker.onmessage = ({data}) => {
        window.result = typeof data === 'string' && data.length < 1048576 ? data : '';
    };
    worker.postMessage(payload);
})
"""


class CustomScheduling:
    def __init__(self):
        # Let Qt retain the profile (and interceptor) through deferred page deletion.
        app = QCoreApplication.instance()
        if app is None:
            raise ValueError('Custom scheduling requires a running Anki session.')
        profile = QWebEngineProfile(app)
        self.guard = _Offline(profile)
        profile.setUrlRequestInterceptor(self.guard)
        self.page = QWebEnginePage(profile, app)
        self.page.destroyed.connect(profile.deleteLater)
        self.page.setAudioMuted(True)
        loop = QEventLoop()
        self.page.loadFinished.connect(lambda ok: loop.exit(int(ok)))
        self.page.setHtml("""<meta http-equiv="Content-Security-Policy"
            content="default-src 'none'; worker-src blob:; connect-src 'none'">""")
        QTimer.singleShot(5000, loop.quit)
        if not loop.exec():
            self.close()
            raise ValueError("Could not start Anki's custom scheduler.")

    def close(self):
        self.page.deleteLater()

    def apply(self, source, top):
        payload = dict(states=MessageToDict(top.states, always_print_fields_with_no_presence=True),
                       ctx=MessageToDict(top.context, always_print_fields_with_no_presence=True))
        code = json.dumps(WORKER + source + '\n}')
        loop = QEventLoop()
        result = None

        def received(value):
            nonlocal result
            if value is not None:
                result = value
                loop.quit()

        page = self.page
        page.runJavaScript(f'{START}({code}, {json.dumps(payload)})')
        poll = QTimer(loop)
        poll.timeout.connect(lambda: page.runJavaScript('window.result', received))
        poll.start(10)
        QTimer.singleShot(2000, loop.quit)
        loop.exec()
        poll.stop()
        page.runJavaScript('window.worker?.terminate(); window.worker = window.result = null')
        if result is None:
            raise ValueError('Custom scheduling timed out. Check the script in Deck Options → Advanced.')
        try:
            updated = Parse(result, type(top.states)())
            if any(not updated.HasField(grade) for grade in ('current', 'again', 'hard', 'good', 'easy')):
                raise ValueError()
        except (ParseError, ValueError, TypeError, RecursionError) as exc:
            raise ValueError('Check the custom scheduling script in Deck Options → Advanced.') from exc
        top.states.CopyFrom(updated)
