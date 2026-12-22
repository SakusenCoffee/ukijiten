"""Time repeated UI searches against a read-only dictionary using a temporary profile."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
from statistics import median
import sys
import tempfile
import time


def pss(pid):
    try:
        lines = Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines()
        return round(int(next(line for line in lines if line.startswith('Pss:')).split()[1]) / 1024, 1)
    except (OSError, StopIteration):
        return 'n/a'


def run(args, profile):
    # Set HOME before importing the application so even module-level defaults are isolated.
    os.environ.update(HOME=str(profile), XDG_CONFIG_HOME=str(profile/'.config'),
                      XDG_DATA_HOME=str(profile/'.local/share'), XDG_CACHE_HOME=str(profile/'.cache'))
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import dictionary_database
    dictionary_database.DB_PATH = args.database
    import ukijiten

    app = QApplication([])
    ukijiten.initialize_webengine()
    ukijiten.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    ukijiten.CONFIG_FILE.write_text('{"auto_fade":false}')
    ukijiten.StatsSettings(ukijiten.CONFIG_DIR).save({'gsm': {'enabled': False}})
    ukijiten.connect = lambda: sqlite3.connect(args.database.as_uri() + '?mode=ro', uri=True)
    ukijiten.SOCKET_NAME = f'ukijiten-benchmark-{os.getpid()}'
    ukijiten.FloatingDictionary.apply_background_blur = lambda self: None
    window = ukijiten.FloatingDictionary()
    window.resize(1430, 900)
    window.show()

    def wait(condition):
        end = time.monotonic() + 15
        while not condition():
            if time.monotonic() > end:
                raise TimeoutError('No result. Check that the query matches an enabled dictionary.')
            app.processEvents()
            time.sleep(.01)

    def js(code):
        result = []
        window.web.page().runJavaScript(code, result.append)
        wait(lambda: result)
        return result[0]

    def usage(stage):
        QTest.qWait(350)
        print(stage, 'PSS MiB: Qt', pss(os.getpid()), 'renderer', pss(window.web.page().renderProcessPid()),
              'DOM nodes', int(js('document.querySelectorAll("*").length')), flush=True)

    try:
        wait(lambda: window.page_loaded and js("typeof app !== 'undefined' && !!app"))
        js("""
            window.runTimedSearch = word => {
              window.elapsed = null;
              const start = performance.now();
              const watcher = new MutationObserver(changes => {
                if (!changes.some(c => c.target === results && c.addedNodes.length) ||
                    !results.querySelector('.entry')) return;
                watcher.disconnect();
                const mounted = performance.now() - start;
                requestAnimationFrame(() => requestAnimationFrame(() =>
                  window.elapsed = JSON.stringify([mounted, performance.now()-start])));
              });
              watcher.observe(results, {childList:true});
              setQuery(word);
              app.search(query.value);
            };
        """)
        usage('Startup')
        timings = {word: [] for word in args.queries}
        for cycle in range(args.repeats + 1):
            for word, samples in timings.items():
                js('runTimedSearch(' + json.dumps(word) + ')')
                wait(lambda: js('Boolean(window.elapsed)'))
                samples.append(json.loads(js('window.elapsed')))
            usage('Round ' + str(cycle+1))
        print('query\tfirst DOM ms\twarm DOM ms\twarm second frame ms')
        for word, samples in timings.items():
            dom, frame = zip(*samples[1:])
            print(f'{word}\t{samples[0][0]:.1f}\t{median(dom):.1f}\t{median(frame):.1f}')
        js('setQuery("");app.search("")')
        QTest.qWait(8800)
        usage('Idle')
    finally:
        window.quitting = True
        window.close()
        app.aboutToQuit.emit()
        app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('--repeats', type=int, default=5, help='warm rounds after the first pass')
    parser.add_argument('--queries', nargs='+', default=['先生', '読む', '瞬く', 'あ', 'せ', 'そう'])
    args = parser.parse_args()
    args.database = args.database.expanduser().resolve()
    if not args.database.is_file() or args.repeats < 1:
        parser.error('Supply an existing dictionary database and a positive repeat count.')
    with tempfile.TemporaryDirectory() as profile:
        run(args, Path(profile))


if __name__ == '__main__':
    main()
