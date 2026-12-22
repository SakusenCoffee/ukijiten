"""Run in an isolated Xvfb display with Japanese fonts and the optional local OCR runtime."""
import base64
import io
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_support import native_capture_python
from screen_ocr import DEFAULT_SETTINGS


def run():
    app = QApplication([])
    assert app.platformName() == "xcb", "Use QT_QPA_PLATFORM=xcb with xvfb-run"
    label = QLabel("今日はいい天気ですね。")
    label.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    label.setStyleSheet("background: #101528; color: white; padding-bottom: 85px")
    label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
    font = QFont("Noto Sans CJK JP")
    font.setPixelSize(42)
    label.setFont(font)
    label.setGeometry(app.primaryScreen().geometry())
    label.show()
    QTest.qWait(200)
    bounds = dict(x=0, y=0, width=label.width(), height=label.height())
    settings = DEFAULT_SETTINGS | dict(region=[.125, .5, .75, .5], ocr_two_pass=True, interval=.2)
    options = dict(settings=settings, display=bounds, capture_bounds=bounds, wayland=False,
                   python=os.environ.get("UKIJITEN_OCR_PYTHON", sys.executable), action="start")
    worker = subprocess.Popen([native_capture_python(), "-u", str(ROOT / "screen_ocr_worker.py"),
                               json.dumps(options)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    received = queue.Queue()

    def read():
        for line in worker.stdout:
            received.put(json.loads(line))
        received.put({"error": "Worker exited"})

    def send(action, **kwargs):
        worker.stdin.write(json.dumps(dict(action=action, **kwargs)) + "\n")
        worker.stdin.flush()

    def wait(key, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            message = received.get(timeout=max(.1, deadline - time.monotonic()))
            if "error" in message:
                raise RuntimeError(message["error"])
            if key in message:
                return message
        raise AssertionError(f"Missing {key}")

    def check_result(text, epoch):
        packet = wait("result")
        result = packet["result"]
        assert epoch == packet["epoch"]
        row = result["data"][0]
        assert text in row["text"], row["text"]
        assert .5 < row["bounding_rect"]["y1"] < .95 and row["words"]
        assert .12 < row["words"][0]["bounding_rect"]["x1"] < .49
        assert result["navigation_region"] == settings["region"]
        with Image.open(io.BytesIO(base64.b64decode(result["screenshot"]))) as image:
            assert image.size == (int(label.width() * .75), int(label.height() * .5))

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    try:
        check_result("天気", 0)
        send("set_paused", paused=True, epoch=1)
        QTest.qWait(550)
        child_file = Path(f"/proc/{worker.pid}/task/{worker.pid}/children")
        if child_file.is_file():
            assert not child_file.read_text().strip(), "OCR engine still alive during pause"
        label.setText("日本語の辞書を開いてください。")
        QTest.qWait(300)
        send("set_paused", paused=False, epoch=2)
        check_result("辞書", 2)
        send("preview")
        wait("preview_waiting")
        send("preview_frame")
        preview = wait("preview")["preview"]
        with Image.open(io.BytesIO(base64.b64decode(preview))) as image:
            assert image.size == (label.width(), label.height())
        send("preview_done")
        send("scan")
        check_result("辞書", 2)
        send("stop")
        assert worker.wait(5) == 0
    finally:
        if worker.poll() is None:
            worker.terminate()
            worker.wait(5)
        thread.join(2)
        worker.stdout.close()
        worker.stdin.close()
        label.close()
    print("Native capture, two-pass OCR, regions, pause, resume, preview and manual scan passed.")


if __name__ == "__main__":
    run()
