# Desktop support

Ukijiten uses one codebase for Linux desktops. Detection uses Qt's active platform,
D-Bus services and compositor feature probes, rather than distribution names.
Python 3.11+, PySide6 WebEngine and Pillow are required. Search, imports, statistics,
translation, image processing and appearance settings share the same implementation.

| Feature | KDE Plasma | GNOME Wayland | Other Wayland | X11 desktops |
| --- | --- | --- | --- | --- |
| Desktop blur | When compositor reports support | Unavailable through the current backend | When compositor reports the supported blur protocol | When KWindowSystem reports compositor support |
| Image blur and opacity | Available | Available | Available | Available |
| Pin above other apps | KWin rule | Desktop window menu | Desktop/compositor configuration | Qt window-manager hint |
| Global shortcuts | KGlobalAccel | Portal if provided; otherwise desktop shortcuts | Portal if provided; otherwise desktop shortcuts | Portal or desktop shortcuts |
| Tray | If available | Depends on tray support/extensions | If available | If available |
| Move and resize | Qt system requests, pointer fallback | Qt system requests | Qt system requests | Qt system requests, pointer fallback |

Unavailability does not erase preferences. Blur switches are disabled with an
explanation when the current compositor cannot supply the effect. Pinning is
left to the desktop menu on non-KWin Wayland sessions. Image controls remain usable.
Closing without a system tray exits, instead of leaving an inaccessible process.

## Taskbar and tray

The main dictionary is a regular taskbar window. Minimizing it keeps its taskbar entry. On desktops with a system tray, closing it hides it in the tray. Click the tray icon to restore it or use **Quit Ukijiten** to exit. Lookup prompts and hover popups are transient windows.

Run `.venv/bin/python tools/install_launcher.py` from the project directory to install the per-user app menu entry. It uses the interpreter that ran the command. If you move the project or change Python environments, run it again with `--replace`. The launcher is stored in `$XDG_DATA_HOME/applications/ukijiten.desktop`, usually `~/.local/share/applications/ukijiten.desktop`.

On Plasma, if a previous installation is still hidden, check **System Settings → Window Rules** for a **Skip taskbar** rule that matches the main Ukijiten window. Keep the **Keep above** rule if you use the pin button.

## Shortcuts

Run `python shortcut_daemon.py` to register shortcuts. Automatic registration
requires dbus-python and PyGObject from the system packages. KDE uses the existing
KGlobalAccel bindings. Other desktops use the GlobalShortcuts portal, which may
ask for permission and allow the bindings to be changed. Denial does not change
system configuration. The helper must remain running for its session.

If the helper or portal is unavailable, assign these commands in the desktop's
keyboard-shortcut settings (replace the directory with the installation path):

```sh
python /path/to/ukijiten/ukijiten.py --popup
python /path/to/ukijiten/focus_dictionary.py
```

The focus helper works without KDE or dbus-python; KWin activation is an optional
additional step. Portal activation tokens are passed to launched processes.
Compositors may still refuse forced activation or absolute window placement.
Restore geometry is best-effort where these operations are restricted.

## Click-through and popups

Click-through uses Qt's window input masks. Their behavior depends on the Qt
platform plugin and compositor. Global outside-click detection is optional and
never requests elevated input-device access. Without it, in-app outside clicks
dismiss the popup; X always closes it. Detecting clicks in other applications may
be unavailable in restricted sessions. Focus changes alone keep the popup open.

## Validation

Unit coverage includes simulated KDE, GNOME, Xfce, MATE, Cinnamon, LXQt and headless
sessions; absent D-Bus; and portal request, denial, activation and cleanup paths.
These are capability/backend tests, not live compositor sessions. The floating UI
smoke test runs headlessly. The local desktop is KDE Wayland. GNOME, other
compositors and BSD desktops still need live testing before claiming parity.
CI is configured for Ubuntu 22.04/24.04 and Python 3.11/3.13; these jobs run on push.

References: [Qt window hints](https://doc.qt.io/qt-6/qt.html),
[KWindowEffects](https://api.kde.org/kwindoweffects.html),
[GlobalShortcuts portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.GlobalShortcuts.html).
