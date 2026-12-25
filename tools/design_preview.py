"""Standalone layout comparison using sample data and the app's actual themes."""
import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from theme_library import THEMES, controls_css


def document():
    def read(path):
        return (ROOT / path).read_text(encoding='utf-8')

    themes = {name: controls_css(key) for key, name in THEMES.items()}
    return (read('tools/design_preview.html')
            .replace('/* XP_CSS */', read('xp_chrome.css'))
            .replace('/* STATS_CSS */', read('reading_stats.css'))
            .replace('/* STATS_JS */', '\n'.join(read(name) for name in ('stats_services.js', 'reading_stats.js', 'profile_page.js')))
            .replace('/* THEME_MAP */', json.dumps(themes).replace('</', '<\\/')))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export', metavar='FILE', type=Path,
                        help='write a standalone HTML preview without launching Qt')
    args = parser.parse_args()
    page = document()
    if args.export:
        args.export.write_text(page, encoding='utf-8')
        return 0

    from desktop_support import application_icon
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineWidgets import QWebEngineView

    app = QApplication([sys.argv[0]])
    app.setApplicationName('Ukijiten Preview')
    app.setDesktopFileName('ukijiten-preview')
    view = QWebEngineView()
    view.setWindowTitle('Ukijiten · Settings and statistics')
    view.setWindowIcon(application_icon())
    screen = app.primaryScreen().availableGeometry()
    view.resize(min(1330, round(screen.width() * .9)), min(900, round(screen.height() * .9)))
    view.setHtml(page)
    view.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
