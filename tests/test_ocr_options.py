"""Exercise capture configuration without sharing a user's screen or using model credentials."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import threading
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import screen_ocr_engine as engine
from screen_ocr import ScreenOcr, validated_settings
from screen_ocr_worker import match_monitors
import vision_ocr


class OptionsTests(unittest.TestCase):
    def test_portal_matches_positions_even_with_identical_sizes_and_reverse_order(self):
        displays = [dict(x=x, y=0, width=1280, height=720) for x in (-1280, 0)]
        streams = [(1, {"position": (0, 0)}), (2, {"position": (-1280, 0)})]
        self.assertEqual([m for _, _, m in match_monitors(streams, displays)], displays[::-1])
        for missing in (streams[:1], [(1, {}), (2, {})], streams[:1]*2):
            with self.assertRaises(RuntimeError):
                match_monitors(missing, displays)

    def test_overlay_toggle_and_hold_leave_capture_running(self):
        for toggle in (False, True):
            app = Mock(gamepad_overlay_running=True, passthrough_disabled=False,
                       settings={"passthrough_toggle": toggle}, state="running")
            ScreenOcr.passthrough_changed(app, True)
            app.local_overlay.stop.assert_called_once()
            self.assertIsNone(app.gamepad.region)
            self.assertTrue(app.passthrough_disabled)
            ScreenOcr.passthrough_changed(app, False)
            self.assertEqual(app.passthrough_disabled, toggle)
            if toggle:
                ScreenOcr.passthrough_changed(app, True)
            app.publish_overlay_result.assert_called_once()
            self.assertEqual(app.state, "running")
            self.assertFalse(app.passthrough_disabled)

    def test_reject_external_or_credentialed_servers(self):
        for url in ("http://localhost.invalid", "http://192.0.2.1", "http://example.org@localhost",
                    "file:///tmp", "https://example.org"):
            with self.assertRaises(ValueError):
                vision_ocr.model_names("compatible", url)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional OCR environment")
    def test_model_catalog_and_both_vision_protocols_with_cropping(self):
        posted = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, value):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())

            def do_GET(self):
                self.reply({"/api/tags": {"models": [{"name": "test"}]},
                            "/v1/models": {"data": [{"id": "test"}]}}[self.path])

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                posted.append(payload)
                lines = [{"text": "日本語", "box": [100, 200, 900, 500]},
                         {"text": "English", "box": [100, 600, 900, 800]}]
                message = {"content": json.dumps({"lines": lines})}
                self.reply({"/api/chat": {"message": message}, "/v1/chat/completions":
                            {"choices": [{"message": message}]}}[self.path])

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for provider in ("ollama", "lmstudio", "compatible"):
                    url = f"http://127.0.0.1:{server.server_port}" + ("" if provider == "ollama" else "/v1")
                    self.assertEqual(vision_ocr.model_names(provider, url), ["test"])
                    command = validated_settings(dict(ocr_model="vision", vision_provider=provider, vision_url=url,
                                                       vision_model="test", ocr_script="ja", ocr_scan_scale=50,
                                                       ocr_preprocess="sharp", overlay=False))
                    command["force"] = True
                    with patch.object(engine, "ocr_engine", side_effect=AssertionError):
                        result = engine.ScreenRecognition().scan(Image.new("RGB", (800, 400)), (100, 50),
                                                                 (1000, 500), [], command)
                    line, = result["data"]
                    self.assertEqual(line["text"], "日本語")
                    self.assertAlmostEqual(line["bounding_rect"]["x1"], .18)
                    self.assertAlmostEqual(line["bounding_rect"]["y1"], .26)
                    self.assertEqual(posted[-1]["model"], "test")
                    self.assertIn("iVBOR", json.dumps(posted[-1]))
            finally:
                server.shutdown()
                thread.join(2)

    def test_invalid_coordinates_fail_closed(self):
        with patch.object(vision_ocr, 'request', return_value={
                'message': {'content': '{"lines":[{"text":"日本語","box":[10,0,3,4]}]}'}}):
            with self.assertRaisesRegex(ValueError, "coordinates"):
                vision_ocr.recognize(Image.new("RGB", (200, 100)), dict(engine.OCR_DEFAULTS, vision_model="test"), 0)
