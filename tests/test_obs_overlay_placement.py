import unittest
from unittest.mock import patch

from screen_ocr_worker import obs_overlay_location, obs_scene_capture_item, obs_scene_region, use_kwin_display_scales
from screen_ocr import window_scan_area


class ScreenShareWindowAreaTest(unittest.TestCase):
    def test_clips_to_the_shared_monitor_in_logical_coordinates(self):
        display = {"x": -1600, "y": 0, "width": 1600, "height": 900}
        window = {"x": -800, "y": 90, "width": 1200, "height": 450}
        self.assertEqual(window_scan_area(window, display), [0.5, 0.1, 0.5, 0.5])

    def test_window_on_another_monitor_is_rejected(self):
        display = {"x": 0, "y": 0, "width": 1600, "height": 900}
        window = {"x": 1800, "y": 200, "width": 800, "height": 500}
        with self.assertRaises(ValueError):
            window_scan_area(window, display)


class ObsOverlayPlacementTest(unittest.TestCase):
    def setUp(self):
        self.display = {"x": 0, "y": 0, "width": 1600, "height": 900}
        self.options = {
            "display": self.display, "capture_bounds": self.display,
            "displays": [self.display], "display_scales": [1.25],
            "settings": {"obs_align": False}, "wayland": True,
        }
        self.item = {
            "inputKind": "pipewire-screen-capture-source",
            "sceneItemTransform": {
                "sourceWidth": 1000, "sourceHeight": 750, "positionX": 100, "positionY": -50,
                "scaleX": 0.8, "scaleY": 0.8, "alignment": 5, "rotation": 0,
                "cropLeft": 0, "cropRight": 0, "cropTop": 0, "cropBottom": 0,
                "boundsType": "OBS_BOUNDS_NONE",
            },
        }

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"})
    @patch("screen_ocr_worker.kwin_call")
    def test_scene_maps_capture_scale_and_offset_into_the_window(self, call):
        window = {"x": 200, "y": 120, "width": 800, "height": 600, "resourceClass": "game"}
        call.side_effect = [
            [["0_game", "Game"], ["1_game", "Game"]],
            {key: {"data": value} for key, value in window.items()},
        ]
        display, region = obs_overlay_location(self.options, self.item, "Game", (1280, 720))
        self.assertEqual(display, self.display)
        for actual, expected in zip(region, (100 / 1600, 170 / 900, 1280 / 1600, 720 / 900)):
            self.assertAlmostEqual(actual, expected)

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "Xfce"})
    @patch("screen_ocr_worker.matching_x11_window", return_value=None)
    def test_width_alone_does_not_match_a_monitor(self, _):
        self.options["wayland"] = False
        self.item["sceneItemTransform"]["sourceWidth"] = 1600
        self.assertEqual(obs_overlay_location(self.options, self.item), (None, None))

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"})
    @patch("screen_ocr_worker.subprocess.check_output")
    @patch("screen_ocr_worker.kwin_call")
    def test_uses_plasma_fractional_scale_instead_of_qt_buffer_scale(self, call, output):
        self.options.update(display_names=["HDMI-A-1"], display_scales=[2])
        output.return_value = b'{"outputs":[{"name":"HDMI-A-1","scale":1.25,"enabled":true}]}'
        window = {"x": 200, "y": 120, "width": 800, "height": 600, "resourceClass": "game"}
        call.side_effect = [
            [["0_game", "Ｇａｍｅ"]],
            {key: {"data": value} for key, value in window.items()},
        ]
        use_kwin_display_scales(self.options)
        display, region = obs_overlay_location(self.options, self.item, "Game")
        self.assertEqual(display, self.display)
        self.assertEqual(self.options["capture_bounds"]["width"], 2000)
        self.assertEqual(region, (200 / 1600, 120 / 900, 800 / 1600, 600 / 900))

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"})
    @patch("screen_ocr_worker.kwin_call")
    def test_gamescope_window_with_fractional_scale_and_fit_to_canvas(self, call):
        transform = self.item["sceneItemTransform"]
        transform.update(sourceWidth=2301, sourceHeight=1281, scaleX=1, scaleY=1,
                         positionX=0, positionY=0, boundsType="OBS_BOUNDS_SCALE_INNER",
                         boundsWidth=1920, boundsHeight=1080, boundsAlignment=0)
        self.display.update(width=3072, height=1728)
        window = {"x": 1221.12, "y": 35.91, "width": 1840.8, "height": 1024.8, "caption": "PUKEY GODDESS SHOT TRICK"}
        call.side_effect = [[['0_game', window['caption']]], {key: {"data": value} for key, value in window.items()}]
        display, region = obs_overlay_location(self.options, self.item, "Drunken Goddess Reflux", (1920, 1080))
        self.assertEqual(display, self.display)
        inset = int((1080 - 1281 * 1920 / 2301) / 2)
        self.assertAlmostEqual(region[0], window['x'] / 3072)
        self.assertAlmostEqual(region[1] + inset / 1080 * region[3], window['y'] / 1728)

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"})
    @patch("screen_ocr_worker.kwin_call")
    def test_exact_window_title_can_match_a_resized_capture(self, call):
        window = {"x": 200, "y": 120, "width": 1280, "height": 720, "caption": "FINAL FANTASY VII REBIRTH"}
        call.side_effect = [[['0_game', window['caption']]], {key: {"data": value} for key, value in window.items()}]
        display, region = obs_overlay_location(self.options, self.item, "Final Fantasy 7: Rebirth")
        self.assertEqual(display, self.display)
        self.assertEqual(region, (200 / 1600, 120 / 900, 1280 / 1600, 720 / 900))

    @patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "Xfce"})
    @patch("screen_ocr_worker.matching_x11_window", return_value=(100, 50, 800, 600))
    def test_explicit_x11_window_takes_precedence_over_monitor_size(self, match):
        self.options.update(wayland=False, display_scales=[1])
        self.item["sceneItemTransform"].update(sourceWidth=1600, sourceHeight=900)
        display, region = obs_overlay_location(self.options, self.item, selected_window="x11:42")
        match.assert_called_once_with(1600, 900, "", "42")
        self.assertEqual(display, self.display)
        self.assertEqual(region, (100 / 1600, 50 / 900, 800 / 1600, 600 / 900))

    def test_stretch_and_crop_map_the_canvas_to_the_original_source(self):
        transform = self.item['sceneItemTransform'] | {
            'boundsType': 'OBS_BOUNDS_STRETCH', 'boundsWidth': 800, 'boundsHeight': 300,
            'positionX': 0, 'positionY': 0, 'cropLeft': 100, 'cropRight': 100,
        }
        self.assertEqual(obs_scene_region((0, 0, 1, 1), transform, (800, 300)), (0.1, 0, 0.8, 1))

    def test_scene_uses_obs_integer_alignment_on_both_axes(self):
        transform = self.item['sceneItemTransform'] | {
            'sourceWidth':2532, 'sourceHeight':1882, 'scaleX':1, 'scaleY':1,
            'positionX':-367, 'positionY':-207, 'boundsType':'OBS_BOUNDS_SCALE_INNER',
            'boundsWidth':2713, 'boundsHeight':1464, 'boundsAlignment':0,
        }
        x, y, w, h = obs_scene_region((0, 0, 1, 1), transform, (1920, 1080))
        self.assertAlmostEqual(-x * 1920 / w, 4)
        self.assertAlmostEqual(-y * 1080 / h, -207)
        # Center a 101x101 source scaled to 151.5x151.5 without a bounds box.
        transform.update(sourceWidth=101, sourceHeight=101, scaleX=1.5, scaleY=1.5,
                         alignment=0, positionX=75, positionY=75, boundsType='OBS_BOUNDS_NONE')
        self.assertEqual(obs_scene_region((0, 0, 1, 1), transform, (800, 600))[:2], (0, 0))

    def test_scene_overlays_do_not_prevent_identifying_the_capture(self):
        capture = self.item | {'sceneItemEnabled': True}
        decoration = capture | {'inputKind': 'image_source'}
        self.assertIs(obs_scene_capture_item([decoration, capture]), capture)
        self.assertIsNone(obs_scene_capture_item([decoration, capture, capture.copy()]))
