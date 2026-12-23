"""Desktop capabilities and optional integrations, independent of distro names."""
from dataclasses import asdict, dataclass
import ctypes
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import sys


def application_icon():
    """Prefer the desktop's dictionary icon and fall back to the bundled book."""
    from PySide6.QtGui import QIcon
    fallback = Path(__file__).resolve().parent / 'assets' / 'ukijiten.svg'
    return QIcon.fromTheme('accessories-dictionary', QIcon(str(fallback)))


def native_capture_python():
    """Use distro GStreamer bindings when Qt runs inside an isolated venv."""
    if override := os.environ.get("UKIJITEN_CAPTURE_PYTHON"):
        return os.path.expanduser(override)
    if find_spec("gi") is not None:
        return sys.executable
    return shutil.which("python3", path=os.defpath) or sys.executable


@dataclass(frozen=True)
class DesktopSupport:
    platform: str
    desktop: str
    kwin: bool
    blur: bool
    tray: bool
    pin: str
    shortcuts: str

    def public(self):
        return asdict(self)


def classify(platform, desktop, kwin=False, blur=False, tray=False,
             kglobalaccel=False, portal=False):
    native = platform in ('wayland', 'wayland-egl', 'xcb')
    return DesktopSupport(platform, desktop or 'Unknown', bool(kwin and native),
                          bool(native and blur), bool(tray),
                          'kwin' if kwin and native else 'qt' if platform == 'xcb' else 'manual',
                          'kde' if kglobalaccel else 'portal' if portal else 'manual')


def service_present(name):
    try:
        from PySide6.QtDBus import QDBusConnection
        bus = QDBusConnection.sessionBus()
        return bool(bus.isConnected() and bus.interface().isServiceRegistered(name).value())
    except (ImportError, RuntimeError, AttributeError):
        return False


def portal_available():
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface
        interface = QDBusInterface('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
                                  'org.freedesktop.DBus.Properties', QDBusConnection.sessionBus())
        interface.setTimeout(1000)
        reply = interface.call('Get', 'org.freedesktop.portal.GlobalShortcuts', 'version')
        return reply.type() != reply.MessageType.ErrorMessage and bool(reply.arguments())
    except (ImportError, RuntimeError, AttributeError):
        return False


def blur_available():
    try:
        library = ctypes.CDLL('libKF6WindowSystem.so.6')
        available = library._ZN14KWindowEffects17isEffectAvailableENS_6EffectE
        available.argtypes = (ctypes.c_int,)
        available.restype = ctypes.c_bool
        return bool(available(7))  # KWindowEffects::BlurBehind
    except (OSError, AttributeError):
        return False


def detect_desktop():
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QSystemTrayIcon
    platform = QGuiApplication.platformName()
    kwin = service_present('org.kde.KWin')
    return classify(platform, os.environ.get('XDG_CURRENT_DESKTOP', ''), kwin,
                    blur_available() if platform in ('xcb', 'wayland', 'wayland-egl') else False, QSystemTrayIcon.isSystemTrayAvailable(),
                    service_present('org.kde.kglobalaccel'), portal_available() if not kwin else False)
