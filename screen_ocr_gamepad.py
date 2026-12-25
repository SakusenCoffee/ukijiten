"""Local controller bindings and cursor persistence for the OCR overlay."""
import hashlib
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QIODevice, QObject, QSaveFile, QTimer, Signal
from ocr_cursor import STYLES, as_url, builtin_cursor, image_cursor

try:
    import evdev
except ImportError:
    evdev = None

DIRECTIONS = ("left", "right", "up", "down")
ACTIONS = ("activate", *DIRECTIONS, "lookup")
DEFAULT_BINDINGS = {
    "controller": dict(zip(ACTIONS, ("BTN_TL", "DPAD_LEFT", "DPAD_RIGHT", "DPAD_UP", "DPAD_DOWN", "BTN_SOUTH"))),
    "keyboard": dict(zip(ACTIONS, ("KEY_F8", "KEY_A", "KEY_D", "KEY_W", "KEY_S", "KEY_SPACE"))),
}
DEFAULT_SETTINGS = {"device": "auto", "activation_mode": "hold", "lookup_mode": "toggle",
                    "auto_hide": False, "hide_seconds": 3, "auto_lookup": False, "stick": "left",
                    "show_boxes": True, "box_color": "#88d7bc", "cursor_style": "ring", "cursor_size": 16}
BUTTON_ALIASES = {"BTN_DPAD_LEFT": "DPAD_LEFT", "BTN_DPAD_RIGHT": "DPAD_RIGHT",
                  "BTN_DPAD_UP": "DPAD_UP", "BTN_DPAD_DOWN": "DPAD_DOWN"}
BUTTON_LABELS = {"BTN_SOUTH": "A / Cross", "BTN_EAST": "B / Circle", "BTN_NORTH": "X / Square",
                 "BTN_WEST": "Y / Triangle", "BTN_TL": "LB / L1", "BTN_TR": "RB / R1",
                 "BTN_TL2": "LT / L2", "BTN_TR2": "RT / R2", "BTN_START": "Start", "BTN_SELECT": "Select",
                 "BTN_THUMBL": "L-stick click", "BTN_THUMBR": "R-stick click"}


def button_label(code):
    return BUTTON_LABELS.get(code, code.removeprefix("KEY_").removeprefix("BTN_").replace("_", " "))


def valid_binding(value):
    return (isinstance(value, list) and bool(value) and
            all(isinstance(key, str) and key.isascii() and key.replace("_", "").isalnum() and len(key) <= 32 for key in value))


def read_json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def scan_devices(known):
    aliases = {str(link.resolve()): link.name for link in sorted(Path('/dev/input/by-id').glob('*-event-joystick'))}
    signatures, found = {}, {}
    for path in sorted(evdev.list_devices()):
        device = None
        try:
            stat = Path(path).stat()
            signature = (stat.st_ino, stat.st_rdev)
            if known.get(path) == signature:
                signatures[path] = signature
                continue
            device = evdev.InputDevice(path)
            codes = set(device.capabilities(absinfo=False).get(evdev.ecodes.EV_KEY, []))
            kind = ('touchpad' if device.info.vendor == 0x054c and 'touchpad' in device.name.lower()
                    and evdev.ecodes.BTN_TOUCH in codes
                    else 'controller' if {evdev.ecodes.BTN_SOUTH, evdev.ecodes.BTN_TRIGGER} & codes
                    else 'keyboard' if {evdev.ecodes.KEY_A, evdev.ecodes.KEY_SPACE} <= codes
                    else 'mouse' if evdev.ecodes.BTN_LEFT in codes else '')
            if kind:
                identity = aliases.get(path) or '|'.join((device.name or '', device.uniq or '', device.phys or path))
                found[path] = (device, (hashlib.sha256(identity.encode()).hexdigest()[:20], kind))
                device = None
            signatures[path] = signature
        except OSError:
            continue
        finally:
            if device is not None:
                device.close()
    return signatures, found


class OverlayGamepad(QObject):
    changed = Signal()
    shortcut_changed = Signal(bool)

    def __init__(self, directory, send, parent=None):
        super().__init__(parent)
        self.path = Path(directory) / "ocr-gamepad.json"
        self.image_path = self.path.with_name("ocr-gamepad-cursor.png")
        self.custom_cursor = ""
        if self.image_path.is_file():
            try:
                self.custom_cursor = as_url(image_cursor(self.image_path))
            except (OSError, ValueError):
                pass
        saved = read_json(self.path)
        self.settings = DEFAULT_SETTINGS.copy()
        self.bindings = {kind: {action: [key] for action, key in defaults.items()}
                         for kind, defaults in DEFAULT_BINDINGS.items()}
        for key, value in (saved.get("settings") or {}).items():
            self.set_option(key, value)
        for kind, bindings in self.bindings.items():
            for action, keys in saved.get("bindings", {}).get(kind, {}).items():
                if action in bindings and valid_binding(keys):
                    bindings[action] = keys
        self.positions = saved.get("positions", {})
        if not isinstance(self.positions, dict):
            self.positions = {}
        self.send = send
        self.devices = {}
        self.device_signatures = {}
        self.closed = False
        self.discovery = None
        self.discovery_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ocr-input')
        self.discovery_timer = QTimer(self, interval=16)
        self.discovery_timer.timeout.connect(self.finish_discovery)
        self.shortcut = ""
        self.shortcut_groups = []
        self.shortcut_down = set()
        self.selected = []
        self.touchpad = None
        self.touch = {}
        self.down = set()
        self.held_chords = set()
        self.axes = {}
        self.axis_buttons = {}
        self.active = False
        self.connected = False
        self.suspended = False
        self.keyboard_observer = None
        self.listening = ""
        self.chord = []
        self.pending = False
        self.grabbed = None
        self.repeats = {}
        self.scope = ""
        self.region = None
        self.error = ""
        self.lookup_held = False
        self.refresh_at = 0
        self.record_until = 0
        self.last_tick = monotonic()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.poll)
        self.save_timer = QTimer(self, singleShot=True, interval=450)
        self.save_timer.timeout.connect(self.save)

    @property
    def kind(self):
        return "keyboard" if self.settings["device"] == "keyboard" else "controller"

    def save(self):
        self.save_timer.stop()
        temporary = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps({"settings": self.settings, "bindings": self.bindings, "positions": self.positions}))
            temporary.replace(self.path)
        except OSError:
            self.error = "Could not save the input settings."
            self.changed.emit()

    def payload(self):
        controllers = [{"id": identifier, "name": device.name} for device, (identifier, kind) in self.devices.values()
                       if kind == "controller"]
        return {"settings": self.settings, "available": evdev is not None,
                "devices": controllers, "bindings": {action: " + ".join(map(button_label, keys))
                                                   for action, keys in self.bindings[self.kind].items()},
                "selected": next((self.devices[p][0].name for p in self.selected), ""),
                "has_touchpad": self.touchpad is not None, "cursor_src": self.cursor_src,
                "has_image": bool(self.custom_cursor),
                "active": self.active, "listening": self.listening, "error": self.error,
                "chord": " + ".join(map(button_label, self.chord)),
                "pending": self.pending,
                "waiting": bool(self.listening and not self.selected)}

    def set_option(self, key, value):
        choices = {"activation_mode": ("toggle", "hold"), "lookup_mode": ("toggle", "hold"),
                   "stick": ("left", "right", "touchpad"),
                   "cursor_style": (*STYLES, "image") if self.custom_cursor else STYLES}
        if key in choices and value in choices[key]:
            self.settings[key] = value
        elif key == "device" and isinstance(value, str) and len(value) <= 128:
            self.settings[key] = value
        elif key in ("auto_hide", "auto_lookup", "show_boxes") and type(value) is bool:
            self.settings[key] = value
        elif key == "box_color" and isinstance(value, str) and re.fullmatch("#[0-9a-fA-F]{6}", value):
            self.settings[key] = value.lower()
        elif key == "cursor_size" and type(value) is int:
            self.settings[key] = max(8, min(72, value))
        elif key == "hide_seconds" and type(value) in (int, float) and math.isfinite(value):
            self.settings[key] = max(1, min(120, value))

    @property
    def cursor_src(self):
        style = self.settings["cursor_style"]
        return self.custom_cursor if style == "image" else builtin_cursor(style)

    def choose_image(self, path):
        try:
            data = image_cursor(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            file = QSaveFile(str(self.image_path))
            if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(data) != len(data) or not file.commit():
                raise OSError
        except (OSError, ValueError) as error:
            self.error = str(error) if isinstance(error, ValueError) else "Could not save that cursor image."
            self.changed.emit()
            return
        self.custom_cursor = as_url(data)
        self.command({"action": "configure", "key": "cursor_style", "value": "image"})

    def command(self, request):
        action = request.get("action")
        if action == "refresh":
            self.discover()
            if request.get("silent"):
                return
        elif action == "remove_image":
            try:
                self.image_path.unlink(missing_ok=True)
            except OSError:
                self.error = "Could not remove the cursor image."
                self.changed.emit()
                return
            self.custom_cursor = ""
            if self.settings["cursor_style"] == "image":
                self.settings["cursor_style"] = "ring"
                self.send_options()
            self.save()
        elif action == "configure":
            old_device = self.settings["device"]
            if request.get("key") in ("device", "activation_mode", "lookup_mode", "auto_lookup"):
                if self.listening:
                    self.finish_recording()
                self.set_active(False)
            self.set_option(request.get("key"), request.get("value"))
            if request.get("key") == "stick":
                self.axes.clear()
                self.reset_touch()
            self.error = ""
            self.save_timer.start()
            if old_device != self.settings["device"]:
                self.select_devices()
                self.discover()
            self.send_options()
        elif action == "listen" and evdev is not None and request.get("binding") in ACTIONS:
            self.set_active(False)
            self.error = ""
            self.listening = request["binding"]
            self.chord = []
            self.pending = False
            self.record_until = monotonic() + 12
            self.discover()
            if self.selected:
                self.drain_inputs()
            self.down.clear()
            self.held_chords.clear()
            self.axis_buttons.clear()
            self.timer.start()
        elif action == "accept":
            if not self.pending or request.get("binding") != self.listening:
                return
            self.bindings[self.kind][self.listening] = self.chord
            self.finish_recording()
            self.save()
        elif action == "cancel":
            self.finish_recording()
        self.changed.emit()

    def finish_recording(self):
        # No input pressed during review should be replayed into the overlay.
        if self.connected and self.pending:
            self.drain_inputs()
        self.listening = ""
        self.chord = []
        self.pending = False
        self.down.clear()
        self.held_chords.clear()
        self.axes.clear()
        self.axis_buttons.clear()
        if not self.connected and not self.keyboard_observer:
            self.timer.stop()

    def discover(self):
        if self.closed or evdev is None or self.discovery is not None:
            return
        self.refresh_at = monotonic() + 1
        self.discovery = self.discovery_pool.submit(scan_devices, self.device_signatures.copy())
        self.discovery_timer.start()

    def finish_discovery(self):
        if self.discovery is None or not self.discovery.done():
            return
        self.discovery_timer.stop()
        discovery, self.discovery = self.discovery, None
        try:
            signatures, devices = discovery.result()
        except OSError:
            if self.listening and not self.selected:
                self.error = "Could not find input devices."
                self.command({"action": "cancel"})
            return
        removed = [path for path in self.devices if signatures.get(path) != self.device_signatures.get(path)]
        selected_removed = any(path in self.selected for path in removed)
        if selected_removed:
            self.set_active(False)
            if self.listening and not self.pending:
                self.finish_recording()
                self.error = "The input device disconnected."
        for path in removed:
            self.devices.pop(path)[0].close()
        if removed and self.shortcut_down:
            self.shortcut_down.clear()
            self.shortcut_changed.emit(False)
        self.device_signatures = signatures
        self.devices.update(devices)
        changed = self.select_devices(reset=selected_removed) or bool(removed or devices)
        if self.listening and not self.pending and not self.selected:
            self.error = 'Connect a controller or choose Keyboard.' if self.kind == 'controller' else 'No readable keyboard was found.'
            self.command({'action': 'cancel'})
        elif changed:
            self.changed.emit()

    def select_devices(self, *, reset=False):
        choice = self.settings["device"]
        selected = [path for path, (_, (identifier, kind)) in self.devices.items()
                    if kind == self.kind and (choice in ("auto", "keyboard") or identifier == choice)]
        if self.kind == "controller":
            selected = selected[:1]
        touchpad = None
        if selected and self.kind == "controller":
            # hid-playstation exposes the pad and its touch surface separately.
            # Match their hardware identifiers, never the system's mouse.
            controller = self.devices[selected[0]][0]
            for path, (device, (_, kind)) in self.devices.items():
                if kind != "touchpad":
                    continue
                if ((controller.uniq and controller.uniq == device.uniq) or
                        (not controller.uniq and controller.phys and controller.phys == device.phys)):
                    touchpad = path
                    break
        pad_changed = touchpad != self.touchpad
        if pad_changed:
            self.touchpad = touchpad
            self.reset_touch()
        if reset or self.selected != selected:
            self.set_active(False)
            self.selected = selected
            self.down.clear()
            self.held_chords.clear()
            self.axes.clear()
            self.axis_buttons.clear()
            return True
        return pad_changed

    def reset_touch(self):
        self.touch.clear()
        if self.active and self.touchpad in self.devices and self.settings["stick"] == "touchpad":
            try:
                device = self.devices[self.touchpad][0]
                # A contact at the same X or Y as the previous one can omit
                # that axis. Keep the current absolute coordinates as a base.
                tuple(device.read())
            except BlockingIOError:
                pass
            except OSError:
                return
            try:
                for axis, code in (("x", evdev.ecodes.ABS_X), ("y", evdev.ecodes.ABS_Y)):
                    info = device.absinfo(code)
                    if info and info.max > info.min:
                        self.touch[code] = info
                        self.touch[axis] = (info.value - info.min) / (info.max - info.min)
            except OSError:
                pass

    def read_touch(self, device, event):
        """Emit one normalized point per finger report. Lifting never moves the cursor."""
        codes = evdev.ecodes
        touch = self.touch
        if event.type == codes.EV_KEY and event.code == codes.BTN_TOUCH:
            touch["down"] = bool(event.value)
            touch["dirty"] = True
        elif event.type == codes.EV_ABS:
            if event.code == codes.ABS_MT_SLOT:
                touch["slot"] = event.value
                return
            if event.code in (codes.ABS_MT_POSITION_X, codes.ABS_MT_POSITION_Y) and touch.get("slot", 0):
                return
            if event.code in (codes.ABS_X, codes.ABS_Y, codes.ABS_MT_POSITION_X, codes.ABS_MT_POSITION_Y):
                axis = "x" if event.code in (codes.ABS_X, codes.ABS_MT_POSITION_X) else "y"
                if event.code not in touch:
                    touch[event.code] = device.absinfo(event.code)
                limits = touch[event.code]
                if limits and limits.max > limits.min:
                    touch[axis] = max(0, min(1, (event.value - limits.min) / (limits.max - limits.min)))
                    touch["dirty"] = True
        elif event.type == codes.EV_SYN and event.code == codes.SYN_REPORT:
            if touch.pop("dirty", False) and touch.get("down") and "x" in touch and "y" in touch:
                self.send({"action": "touch", "x": touch["x"], "y": touch["y"]})

    def configure_shortcut(self, shortcut):
        if self.shortcut == shortcut:
            return
        self.shortcut = shortcut
        self.shortcut_down.clear()
        self.shortcut_groups = []
        if not shortcut or not evdev:
            return
        codes = evdev.ecodes
        aliases = {"ESCAPE": "ESC", "ARROWUP": "UP", "ARROWDOWN": "DOWN",
                   "ARROWLEFT": "LEFT", "ARROWRIGHT": "RIGHT", "CONTROL": "CTRL"}
        mouse = {f"MOUSE{i}": getattr(codes, "BTN_" + key) for i, key in
                 enumerate(("LEFT", "RIGHT", "MIDDLE", "SIDE", "EXTRA"), 1)}
        for part in shortcut.upper().split("+"):
            key = aliases.get(part, part)
            if key in ("CTRL", "SHIFT", "ALT", "META"):
                group = {getattr(codes, "KEY_" + side + key) for side in ("LEFT", "RIGHT")}
            else:
                group = {mouse.get(key, getattr(codes, "KEY_" + key, None))}
            self.shortcut_groups.append(group)
        # Do not replay events queued while the overlay was off.
        for device, (_, kind) in self.devices.values():
            if kind in ("keyboard", "mouse"):
                try:
                    tuple(device.read())
                except OSError:
                    pass

    def shortcut_event(self, code, pressed):
        if not any(code in group for group in self.shortcut_groups):
            return
        before = all(group & self.shortcut_down for group in self.shortcut_groups)
        (self.shortcut_down.add if pressed else self.shortcut_down.discard)(code)
        after = all(group & self.shortcut_down for group in self.shortcut_groups)
        if before != after:
            self.shortcut_changed.emit(after)

    def drain_inputs(self):
        for path in self.selected:
            try:
                tuple(self.devices[path][0].read())
            except OSError:
                pass

    def observe_keyboard(self, observer):
        if observer == self.keyboard_observer:
            return
        self.keyboard_observer = observer
        if observer:
            self.discover()
            self.timer.start()
        elif not self.connected and not self.listening:
            self.timer.stop()

    def set_session(self, connected):
        if connected == self.connected:
            return
        self.connected = connected
        self.set_active(False)
        if not self.listening:
            self.down.clear()
            self.held_chords.clear()
            self.axes.clear()
            self.axis_buttons.clear()
        if connected:
            self.discover()
            if not self.listening:
                self.drain_inputs()
            self.send_options()
            self.timer.start()
        else:
            self.scope, self.region = "", None
            if not self.listening and not self.keyboard_observer:
                self.timer.stop()

    def send_options(self):
        if self.connected:
            self.send({"action": "options", "cursor_src": self.cursor_src, **{key: self.settings[key] for key in
                       ("auto_lookup", "auto_hide", "hide_seconds", "lookup_mode",
                        "show_boxes", "box_color", "cursor_style", "cursor_size")}})

    def set_geometry(self, scope, region):
        if (scope, region) == (self.scope, self.region):
            return
        new_scope = scope != self.scope
        self.scope, self.region = scope, region
        self.send({"action": "geometry", "scope": scope, "region": region,
                   "position": self.positions.get(scope), "new_scope": new_scope})

    def remember(self, value):
        if not isinstance(value, dict) or value.get("scope") != self.scope or not self.scope:
            return
        point = value.get("position")
        if (not isinstance(point, list) or len(point) != 2 or
                any(type(p) not in (float, int) or not math.isfinite(p) or abs(p) > 32768 for p in point)):
            return
        self.positions.pop(self.scope, None)
        self.positions[self.scope] = point
        if len(self.positions) > 256:
            self.positions.pop(next(iter(self.positions)))
        self.save_timer.start()

    def set_active(self, active):
        if self.active == active:
            return
        self.active = active
        self.reset_touch()
        self.repeats.clear()
        self.lookup_held = False
        if active and self.kind == "controller" and self.selected:
            device = self.devices[self.selected[0]][0]
            try:
                device.grab()
                self.grabbed = device
            except OSError:
                self.error = "This controller is shared with the game while overlay controls are active."
        elif self.grabbed is not None:
            try:
                self.grabbed.ungrab()
            except OSError:
                pass
            self.grabbed = None
        if self.connected:
            self.send({"action": "activate", "active": active})
        self.changed.emit()

    def button(self, code, pressed):
        if self.pending:
            return
        if pressed == (code in self.down):
            return
        if pressed:
            self.down.add(code)
        else:
            self.down.discard(code)
        if self.listening:
            if pressed and code not in self.chord:
                self.chord.append(code)
                self.changed.emit()
            if not self.down and self.chord:
                self.pending = True
                if not self.connected and not self.keyboard_observer:
                    self.timer.stop()
                self.changed.emit()
            return
        if not self.connected or self.suspended:
            return
        bindings = self.bindings[self.kind]
        previous = self.held_chords
        current = {action for action, keys in bindings.items() if set(keys) <= self.down}
        self.held_chords = current
        if self.settings["activation_mode"] == "hold":
            if ("activate" in current) != ("activate" in previous):
                self.set_active("activate" in current)
                return
        elif "activate" in current - previous:
            self.set_active(not self.active)
            return
        if not self.active:
            return
        if self.lookup_held and "lookup" not in current:
            self.lookup_held = False
            self.send({"action": "lookup_release"})
        for action in current - previous:
            if action == "activate" or any(set(bindings[action]) < set(bindings[other]) for other in current):
                continue
            if action in DIRECTIONS:
                self.send({"action": "move", "direction": action})
                self.repeats[action] = monotonic() + .35
            elif action == "lookup" and not self.settings["auto_lookup"]:
                self.lookup_held = self.settings["lookup_mode"] == "hold"
                self.send({"action": "lookup"})

    def read_input(self, device, event, *, mining=True, keyboard=False):
        codes = evdev.ecodes
        if event.type == codes.EV_KEY and event.value in (0, 1):
            name = codes.KEY.get(event.code) or codes.BTN.get(event.code, "")
            if isinstance(name, (list, tuple)):
                name = next((item for item in name if item in BUTTON_LABELS), name[0])
            if keyboard and self.keyboard_observer and name.startswith("KEY_"):
                self.keyboard_observer(name, bool(event.value))
            if mining and name.startswith("KEY_" if self.kind == "keyboard" else "BTN_"):
                self.button(BUTTON_ALIASES.get(name, name), bool(event.value))
        elif mining and event.type == codes.EV_ABS and self.kind == "controller":
            hats = {codes.ABS_HAT0X: ("DPAD_LEFT", "DPAD_RIGHT"), codes.ABS_HAT0Y: ("DPAD_UP", "DPAD_DOWN")}
            if event.code in hats:
                negative, positive = hats[event.code]
                before = self.axis_buttons.get(event.code, 0)
                if before != event.value:
                    self.axis_buttons[event.code] = event.value
                    if before:
                        self.button(negative if before < 0 else positive, False)
                    if event.value:
                        self.button(negative if event.value < 0 else positive, True)
                return
            axis = codes.ABS.get(event.code)
            if axis not in ("ABS_X", "ABS_Y", "ABS_RX", "ABS_RY", "ABS_Z", "ABS_RZ"):
                return
            info = device.absinfo(event.code)
            if info.max > info.min:
                fraction = (event.value - info.min) / (info.max - info.min)
                if axis in ("ABS_Z", "ABS_RZ"):
                    self.button("BTN_TL2" if axis == "ABS_Z" else "BTN_TR2", fraction >= .65)
                else:
                    self.axes[axis] = fraction * 2 - 1

    def poll(self):
        if evdev is None:
            return
        now = monotonic()
        if now >= self.refresh_at:
            self.discover()
        if self.listening and not self.chord and now >= self.record_until:
            self.command({"action": "cancel"})
        mining = set(self.selected) if self.connected or self.listening else set()
        keyboards = {path for path, (_, (_, kind)) in self.devices.items()
                     if self.keyboard_observer and kind == "keyboard"}
        shortcuts = {path for path, (_, (_, kind)) in self.devices.items()
                     if self.connected and self.shortcut_groups and kind in ("keyboard", "mouse")}
        touch = {self.touchpad} if self.active and self.settings["stick"] == "touchpad" and self.touchpad else set()
        for path in mining | keyboards | shortcuts | touch:
            device = self.devices[path][0]
            try:
                for event in device.read():
                    if path in touch:
                        if self.active:
                            self.read_touch(device, event)
                        continue
                    if path in shortcuts and event.type == evdev.ecodes.EV_KEY and event.value in (0, 1):
                        self.shortcut_event(event.code, bool(event.value))
                    self.read_input(device, event, mining=path in mining and not self.pending, keyboard=path in keyboards)
            except BlockingIOError:
                pass
            except OSError:
                self.refresh_at = 0
                self.set_active(False)
        if self.active:
            for action, due in list(self.repeats.items()):
                if action not in self.held_chords:
                    del self.repeats[action]
                elif now >= due:
                    self.send({"action": "move", "direction": action})
                    self.repeats[action] = now + .13
        if self.active and self.kind == "controller" and self.settings["stick"] != "touchpad":
            pair = ("ABS_X", "ABS_Y") if self.settings["stick"] == "left" else ("ABS_RX", "ABS_RY")
            x, y = (self.axes.get(axis, 0) for axis in pair)
            strength = min(1, math.hypot(x, y))
            if strength > .22:
                scale = 600 * min(.05, now - self.last_tick) * (strength - .22) / (.78 * math.hypot(x, y))
                self.send({"action": "stick", "x": x * scale, "y": y * scale})
        self.last_tick = now

    def close(self):
        self.closed = True
        self.listening = ""
        self.keyboard_observer = None
        self.set_session(False)
        self.timer.stop()
        self.discovery_timer.stop()
        if self.discovery is not None and not self.discovery.cancel():
            def close_discovered(result):
                if result.exception() is not None:
                    return
                _, devices = result.result()
                for device, _ in devices.values():
                    device.close()
            self.discovery.add_done_callback(close_discovered)
        self.discovery = None
        self.discovery_pool.shutdown(wait=False, cancel_futures=True)
        if self.save_timer.isActive():
            self.save()
        for device, _ in self.devices.values():
            device.close()
        self.devices.clear()
