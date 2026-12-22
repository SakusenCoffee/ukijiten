import unittest
from unittest.mock import patch
from desktop_support import classify,service_present


class DesktopTests(unittest.TestCase):
    def test_kde_wayland(self):
        support=classify('wayland','KDE',kwin=True,blur=True,tray=True,kglobalaccel=True)
        self.assertTrue(support.blur)
        self.assertEqual((support.pin,support.shortcuts),('kwin','kde'))

    def test_gnome_without_extensions(self):
        support=classify('wayland','GNOME',portal=True)
        self.assertFalse(support.blur)
        self.assertFalse(support.tray)
        self.assertEqual((support.pin,support.shortcuts),('manual','portal'))

    def test_x11_uses_standard_window_hints(self):
        for desktop in ('GNOME','XFCE','MATE','Cinnamon','LXQt',''):
            support=classify('xcb',desktop)
            self.assertEqual(support.pin,'qt')
            self.assertEqual(support.shortcuts,'manual')

    def test_compositor_features_override_desktop_name(self):
        self.assertFalse(classify('wayland','KDE',blur=False).blur)
        self.assertTrue(classify('xcb','XFCE',blur=True).blur)
        self.assertEqual(classify('wayland','GNOME',kwin=True).pin,'kwin')
        self.assertFalse(classify('offscreen','KDE',kwin=True,blur=True).blur)

    def test_disconnected_dbus_is_optional(self):
        with patch('PySide6.QtDBus.QDBusConnection.sessionBus',side_effect=RuntimeError):
            self.assertFalse(service_present('org.kde.KWin'))

    def test_standard_pin_persists_without_kde_files(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from ukijiten import FloatingDictionary
        window=SimpleNamespace(desktop_support=classify('xcb','XFCE'),keep_above_enabled=False,
                               settings={},setWindowFlag=MagicMock(),save_preferences=MagicMock(),
                               show_and_raise=MagicMock())
        with patch('ukijiten.write_keep_above_rule') as write:
            self.assertTrue(FloatingDictionary.toggle_keep_above(window))
            self.assertTrue(window.settings['keep_above'])
            write.assert_not_called()
            window.save_preferences.assert_called_once()
            self.assertFalse(FloatingDictionary.toggle_keep_above(window))

    def test_restricted_pin_does_not_modify_preferences(self):
        from types import SimpleNamespace
        from ukijiten import FloatingDictionary
        window=SimpleNamespace(desktop_support=classify('wayland','GNOME'),keep_above_enabled=False,settings={})
        self.assertFalse(FloatingDictionary.toggle_keep_above(window))
        self.assertEqual(window.settings,{})

    def test_new_kwin_rule_preserves_other_rules(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import MagicMock
        from PySide6.QtDBus import QDBusMessage
        import ukijiten
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'kwinrulesrc'
            path.write_text('[General]\nrules=other\ncount=1\n\n[other]\ntitle=Existing\n')
            interface=MagicMock()
            interface.call.return_value.type.return_value=QDBusMessage.MessageType.ReplyMessage
            with patch.object(ukijiten,'KWIN_RULES_FILE',path),patch('PySide6.QtDBus.QDBusInterface',return_value=interface):
                ukijiten.write_keep_above_rule(True)
                contents=path.read_text()
                self.assertIn('rules=other,yomitan-floating-tray',contents)
                self.assertIn('title=Existing',contents)
                self.assertTrue(ukijiten.read_keep_above_rule())
                ukijiten.write_keep_above_rule(False)
                self.assertFalse(ukijiten.read_keep_above_rule())

    def test_delayed_wayland_blur_probe_updates_capability(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from ukijiten import FloatingDictionary
        window=SimpleNamespace(desktop_support=classify('wayland','KDE',kwin=True),
                               page_loaded=False,apply_background_blur=MagicMock())
        with patch('ukijiten.blur_available',return_value=True):
            FloatingDictionary.refresh_desktop_support(window)
        self.assertTrue(window.desktop_support.blur)
        window.apply_background_blur.assert_called_once()
