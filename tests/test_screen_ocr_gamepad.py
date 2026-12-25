import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QColor, QImage

from screen_ocr_gamepad import OverlayGamepad, evdev


class OverlayGamepadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.messages = []
        self.pad = OverlayGamepad(Path(self.directory.name), self.messages.append)
        self.pad.settings['device'] = 'keyboard'

    def tearDown(self):
        self.pad.close()
        self.directory.cleanup()

    @unittest.skipUnless(evdev, "Linux input backend")
    def test_mouse4_and_modified_key_emit_one_edge_per_press_and_release(self):
        codes = evdev.ecodes
        changes = []
        self.pad.shortcut_changed.connect(changes.append)
        self.pad.configure_shortcut('Mouse4')
        for value in (True, True, False, False):
            self.pad.shortcut_event(codes.BTN_SIDE, value)
        self.assertEqual(changes, [True, False])
        self.pad.configure_shortcut('Ctrl+F10')
        self.pad.shortcut_event(codes.KEY_RIGHTCTRL, True)
        self.pad.shortcut_event(codes.KEY_F10, True)
        self.pad.shortcut_event(codes.KEY_LEFTCTRL, True)
        self.pad.shortcut_event(codes.KEY_RIGHTCTRL, False)
        self.pad.shortcut_event(codes.KEY_F10, False)
        self.assertEqual(changes, [True, False, True, False])

    def test_keyboard_hold_gates_movement_and_lookup(self):
        self.pad.set_session(True)
        self.messages.clear()
        self.pad.button('KEY_D', True)
        self.pad.button('KEY_D', False)
        self.assertEqual(self.messages, [])
        self.pad.button('KEY_F8', True)
        self.pad.button('KEY_D', True)
        self.pad.button('KEY_SPACE', True)
        self.pad.button('KEY_F8', False)
        self.assertEqual([item['action'] for item in self.messages], ['activate', 'move', 'lookup', 'activate'])
        self.assertFalse(self.pad.active)

    def test_chord_recording_waits_until_all_buttons_are_released(self):
        self.pad.listening = 'activate'
        self.pad.button('KEY_LEFTCTRL', True)
        self.pad.button('KEY_G', True)
        self.assertEqual(self.pad.payload()['chord'], 'LEFTCTRL + G')
        self.assertEqual(self.pad.payload()['bindings']['activate'], 'F8')
        self.pad.button('KEY_LEFTCTRL', False)
        self.assertEqual(self.pad.listening, 'activate')
        self.pad.button('KEY_G', False)
        self.assertTrue(self.pad.payload()['pending'])
        self.assertEqual(self.pad.bindings['keyboard']['activate'], ['KEY_F8'])
        self.pad.command({'action': 'accept', 'binding': 'activate'})
        self.assertEqual(self.pad.bindings['keyboard']['activate'], ['KEY_LEFTCTRL', 'KEY_G'])
        self.assertFalse(self.pad.listening)
        self.pad.settings['activation_mode'] = 'toggle'
        self.pad.set_session(True)
        self.pad.button('KEY_LEFTCTRL', True)
        self.assertFalse(self.pad.active)
        self.pad.button('KEY_G', True)
        self.pad.button('KEY_G', False)
        self.assertTrue(self.pad.active)

    def test_long_controller_binding_requires_release_and_confirmation(self):
        self.pad.settings['device'] = 'auto'
        self.pad.listening = 'left'
        keys = [f'BTN_{n}' for n in range(10)]
        for key in keys:
            self.pad.button(key, True)
        self.pad.command({'action':'accept', 'binding':'left'})
        self.assertFalse(self.pad.pending)
        for key in keys:
            self.pad.button(key, False)
        self.pad.button('BTN_START', True)
        self.assertEqual(self.pad.chord, keys)
        self.pad.command({'action':'accept', 'binding':'left'})
        restored = OverlayGamepad(Path(self.directory.name), self.messages.append)
        try:
            self.assertEqual(restored.bindings['controller']['left'], keys)
        finally:
            restored.close()

    def test_cancel_does_not_replace_binding(self):
        self.pad.listening = 'lookup'
        self.pad.button('KEY_R', True)
        self.pad.button('KEY_R', False)
        self.pad.command({'action':'cancel'})
        self.assertFalse(self.pad.pending)
        self.assertEqual(self.pad.bindings['keyboard']['lookup'], ['KEY_SPACE'])

    def test_overlay_connection_does_not_discard_an_in_progress_chord(self):
        self.pad.listening = 'right'
        self.pad.button('KEY_LEFTALT', True)
        with patch.object(self.pad, 'discover'), patch.object(self.pad, 'drain_inputs') as drain:
            self.pad.set_session(True)
            self.pad.button('KEY_TAB', True)
            self.pad.button('KEY_TAB', False)
            self.assertFalse(self.pad.pending)
            self.pad.button('KEY_LEFTALT', False)
            self.assertTrue(self.pad.pending)
            drain.assert_not_called()
            self.pad.command({'action': 'accept', 'binding': 'right'})
            drain.assert_called_once()
        self.assertEqual(self.pad.bindings['keyboard']['right'], ['KEY_LEFTALT', 'KEY_TAB'])

    @unittest.skipIf(evdev is None, 'requires Linux input support')
    def test_binding_can_start_while_input_discovery_is_running(self):
        started, release = Event(), Event()

        def slow_scan(_):
            started.set()
            release.wait(2)
            return {}, {}

        with patch('screen_ocr_gamepad.scan_devices', slow_scan):
            try:
                self.pad.command({'action': 'listen', 'binding': 'left'})
                self.assertTrue(started.wait(1))
                self.assertFalse(self.pad.discovery.done())
                self.assertEqual(self.pad.payload()['listening'], 'left')
                self.pad.command({'action': 'cancel'})
                self.assertFalse(self.pad.payload()['listening'])
            finally:
                release.set()

    def test_cursor_memory_is_scoped_and_reloaded(self):
        self.pad.set_geometry('scene-one', [0, 0, 1, 1])
        self.pad.remember({'scope': 'scene-two', 'position': [100, 200]})
        self.pad.remember({'scope': 'scene-one', 'position': [25, 25]})
        self.pad.save()
        restored = OverlayGamepad(Path(self.directory.name), self.messages.append)
        try:
            restored.set_geometry('scene-one', [.15, .2, .5, .5])
            self.assertEqual(self.messages[-1]['position'], [25, 25])
            restored.set_geometry('scene-two', [.15, .2, .5, .5])
            self.assertIsNone(self.messages[-1]['position'])
        finally:
            restored.close()

    def test_cursor_and_word_outline_settings_persist_without_deactivating_controls(self):
        self.assertTrue(self.pad.settings['show_boxes'])
        self.pad.connected = True
        self.pad.set_active(True)
        for key, value in (('box_color','#A3b497'), ('show_boxes',False), ('cursor_size',53),
                           ('cursor_style','crosshair'), ('stick','touchpad')):
            self.pad.command({'action':'configure','key':key,'value':value})
        self.assertTrue(self.pad.active)
        self.assertTrue(all(message['action']=='options' for message in self.messages[1:]))
        self.assertEqual(self.messages[-1]['cursor_src'],self.pad.payload()['cursor_src'])
        self.pad.save()
        restored = OverlayGamepad(Path(self.directory.name), self.messages.append)
        try:
            self.assertEqual(restored.settings, self.pad.settings)
            self.assertEqual(restored.settings['box_color'],'#a3b497')
            self.assertEqual(restored.settings['stick'],'touchpad')
            self.assertFalse(restored.settings['show_boxes'])
            self.assertEqual(restored.settings['cursor_size'],53)
            restored.set_option('cursor_size',999)
            restored.set_option('box_color','transparent')
            self.assertEqual(restored.settings['cursor_size'],72)
            self.assertEqual(restored.settings['box_color'],'#a3b497')
        finally:
            restored.close()

    def test_cursor_image_is_a_private_resized_copy_and_can_be_removed(self):
        path = Path(self.directory.name) / 'cursor.png'
        original = QImage(400,200,QImage.Format.Format_ARGB32)
        original.fill(QColor(127,123,64,111))
        self.assertTrue(original.save(str(path)))
        self.pad.choose_image(path)
        self.assertEqual(self.pad.settings['cursor_style'],'image')
        self.assertTrue(self.pad.payload()['has_image'])
        image = QImage(str(self.pad.image_path))
        self.assertEqual((image.width(),image.height()),(96,48))
        self.assertEqual(image.pixelColor(0,0).alpha(),111)
        path.unlink()
        self.pad.choose_image(path)
        self.assertTrue(self.pad.error)
        self.pad.save()
        restored = OverlayGamepad(Path(self.directory.name), self.messages.append)
        try:
            self.assertEqual(restored.cursor_src, self.pad.cursor_src)
            restored.command({'action':'remove_image'})
            self.assertEqual(restored.settings['cursor_style'],'ring')
            self.assertFalse(restored.image_path.exists())
            self.assertFalse(restored.payload()['has_image'])
        finally:
            restored.close()

    def test_very_thin_cursor_is_still_visible(self):
        path = Path(self.directory.name) / 'line.png'
        original = QImage(1, 640, QImage.Format.Format_ARGB32)
        original.fill(QColor('#ffffff'))
        self.assertTrue(original.save(str(path)))
        self.pad.choose_image(path)
        image = QImage(str(self.pad.image_path))
        self.assertEqual((image.width(), image.height()), (1, 96))

    @unittest.skipIf(evdev is None, 'requires Linux input support')
    def test_paired_dualsense_touch_reports_are_word_selection_only(self):
        codes = evdev.ecodes
        controller = Mock(uniq='gamepad', phys='')
        touchpad = Mock(uniq='gamepad', phys='')
        touchpad.read.return_value = []
        touchpad.absinfo.side_effect = lambda code: SimpleNamespace(min=0, max=1000, value=100)
        self.pad.devices = {
            'a': (controller, ('a','controller')),
            'b': (Mock(uniq='other',phys=''), ('b','touchpad')),
            'c': (touchpad, ('c','touchpad')),
            'd': (Mock(uniq='gamepad',phys=''), ('d','mouse')),
        }
        self.pad.settings.update(device='a',stick='touchpad')
        self.pad.select_devices()
        self.assertEqual(self.pad.selected, ['a'])
        self.assertEqual(self.pad.touchpad,'c')
        self.pad.connected = True
        self.pad.set_active(True)
        self.pad.axes = {'ABS_X':1,'ABS_Y':1}
        self.pad.refresh_at = float('inf')
        def event(kind, code, value=0):
            return SimpleNamespace(type=kind, code=code, value=value)
        sync = event(codes.EV_SYN,codes.SYN_REPORT)
        controller.read.return_value = []
        touchpad.read.return_value = [
            event(codes.EV_KEY,codes.BTN_TOUCH,1), event(codes.EV_ABS,codes.ABS_X,600), sync,
            event(codes.EV_ABS,codes.ABS_Y,900), sync,
            event(codes.EV_KEY,codes.BTN_TOUCH,0), sync,
            event(codes.EV_ABS,codes.ABS_X,0),sync,
        ]
        self.pad.poll()
        self.assertEqual(self.messages[1:], [{'action':'touch','x':.6,'y':.1}, {'action':'touch','x':.6,'y':.9}])
        self.pad.set_active(False)
        self.pad.poll()
        self.assertEqual(self.messages[-1],{'action':'activate','active':False})
        touchpad.grab.assert_not_called()
        self.pad.devices['d'][0].grab.assert_not_called()

    @unittest.skipIf(evdev is None, 'requires Linux input constants')
    def test_controller_aliases_and_dpad_hat(self):
        self.pad.settings['device'] = 'auto'
        codes = evdev.ecodes
        with patch.object(self.pad, 'button') as button:
            self.pad.read_input(None, SimpleNamespace(type=codes.EV_KEY, code=codes.BTN_SOUTH, value=1))
            self.pad.read_input(None, SimpleNamespace(type=codes.EV_ABS, code=codes.ABS_HAT0Y, value=-1))
            self.pad.read_input(None, SimpleNamespace(type=codes.EV_ABS, code=codes.ABS_HAT0Y, value=0))
        self.assertEqual([call.args for call in button.call_args_list],
                         [('BTN_SOUTH', True), ('DPAD_UP', True), ('DPAD_UP', False)])
