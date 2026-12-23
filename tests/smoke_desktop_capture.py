"""Two monitor regions in one isolated Xvfb desktop, using real GStreamer and MeikiOCR."""
import os
from pathlib import Path
import sys
import tempfile
from time import monotonic
from unittest.mock import Mock, patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manga_ocr import MangaOcr
from manga_overlay import MangaOverlay


def run():
    app = QApplication([])
    assert app.platformName() == 'xcb'
    labels, screens = [], []
    for index, text in enumerate(('今日はいい天気ですね。', '日本語の辞書を開く。')):
        rect = QRect(index * 640, 0, 640, 720)
        screen = Mock()
        screen.name.return_value = str(index)
        screen.geometry.return_value = rect
        screen.devicePixelRatio.return_value = 1
        screens.append(screen)
        label = QLabel(text)
        label.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        label.setStyleSheet("background:#101528;color:white;font:42px 'Noto Sans CJK JP'")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setGeometry(rect)
        label.show()
        labels.append(label)
    QCursor.setPos(100, 200)
    QTest.qWait(250)
    mining = Mock(kwin_picker=False, wayland=False, overlay_started=False, overlay_contexts={})
    mining.wants_overlay.return_value = False
    overlay = MangaOverlay(mining, None)
    runtime = Path(os.environ['UKIJITEN_OCR_PYTHON'])
    with tempfile.TemporaryDirectory() as temp:
        capture = MangaOcr(temp, lambda: runtime, lambda shortcut: True, app, overlay=overlay)
        readings = []
        capture.recognized.connect(lambda *args: readings.append(args))
        statuses = []
        capture.changed.connect(lambda: statuses.append(capture.status))

        def wait(test):
            deadline = monotonic() + 20
            while not test():
                assert monotonic() < deadline, (capture.status, capture.result)
                QTest.qWait(25)

        def contains(text):
            return capture.result and any(text in line['text'] for line in capture.result['lines'])

        try:
            capture.save_option('source', 'desktop')
            for choice in ('all', '1'):
                capture.save_option('monitor', choice)
                with patch('manga_ocr.QGuiApplication.screens', return_value=screens):
                    capture.command({'action': 'open'})
                wait(lambda: contains('辞書'))
                assert bool(contains('天気')) == (choice == 'all')
                assert capture.result['image'] == ''
                if choice == 'all':
                    assert overlay.placement[0]['x'] == 0
                    QCursor.setPos(920, 200)
                    wait(lambda: overlay.placement[0]['x'] == 640)
                    labels[0].setText('明日は晴れです。')
                    QTest.qWait(350)
                    capture.command({'action': 'scan'})
                    wait(lambda: contains('晴れ') and not capture.remaining and not capture.job)
                    assert contains('辞書') and not contains('天気')
                    statuses.clear()
                    capture.command({'action': 'setting', 'key': 'auto', 'value': True})
                    labels[0].setText('明日は雨です。')
                    wait(lambda: contains('雨'))
                    assert 'Scanning Japanese text…' not in statuses
                    assert capture.status == ''
                    capture.command({'action': 'setting', 'key': 'auto', 'value': False})
                assert not readings
                capture.command({'action': 'close'})
                wait(lambda: capture.window_state == 'closed' and not capture.worker_stopping)
                assert not overlay.monitors and not overlay.enabled
        finally:
            capture.close()
            for label in labels:
                label.close()
    print('Single and dual display OCR, monitor switch, manual refresh and shutdown passed.')


if __name__ == '__main__':
    run()
