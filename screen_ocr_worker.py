"""Capture a monitor and run OCR only on the selected area."""
import base64
from contextlib import contextmanager, ExitStack
import ctypes as C
import io
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import signal
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
import unicodedata
from uuid import uuid4
from screen_ocr_engine import OCR_DEFAULTS, frame_crop


ROOT = Path(__file__).resolve().parent
PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
DISPLAY_KEYS = ("x", "y", "width", "height")
WINDOW_TITLE_NUMERALS = {name: str(number) for number, name in enumerate(
    "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx".split(), 1) if len(name) > 1}


def send(message):
    print(json.dumps(message, ensure_ascii=False), flush=True)


def kwin_region(node, properties, displays):
    # KWin publishes the logical rectangle as the name of the portal-approved stream.
    try:
        nodes = json.loads(subprocess.check_output(
            ["pw-dump", str(node)], timeout=2, stderr=subprocess.DEVNULL,
        ))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None
    for item in nodes:
        if item.get("id") != node or item.get("type") != "PipeWire:Interface:Node":
            continue
        props = item.get("info", {}).get("props", {})
        serial = properties.get("pipewire-serial")
        if serial is not None and str(props.get("object.serial")) != str(serial):
            continue
        if props.get("media.class") != "Stream/Output/Video":
            continue
        match = re.fullmatch(r"kwin-screencast-(-?\d+),(-?\d+) (\d+)x(\d+)", props.get("media.name", ""))
        if not match:
            continue
        x, y, width, height = map(int, match.groups())
        if [width, height] != list(properties["size"]):
            continue
        for display in displays:
            left, top, w, h = (display[key] for key in DISPLAY_KEYS)
            if left <= x and top <= y and x + width <= left + w and y + height <= top + h:
                return display, ((x - left) / w, (y - top) / h, width / w, height / h)
    return None, None


def place_region_result(result, region):
    x, y, width, height = region
    for line in result.get("data", []):
        for item in (line, *line.get("words", [])):
            box = item.get("bounding_rect", {})
            for key, value in box.items():
                box[key] = x + value * width if key.startswith("x") else y + value * height


def portal_capture(Gio, GLib, displays, token_path=None, choose_new=False, source_type=1, monitors=None):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    sender = bus.get_unique_name().lstrip(":").replace(".", "_")
    flags = Gio.DBusCallFlags.NONE

    def request(method, signature, args, options):
        token = "ukijiten_" + uuid4().hex
        options["handle_token"] = GLib.Variant("s", token)
        loop = GLib.MainLoop()
        response = []

        def received(*event):
            response.extend(event[5].unpack())
            loop.quit()

        subscription = bus.signal_subscribe(
            PORTAL, "org.freedesktop.portal.Request", "Response",
            f"{PORTAL_PATH}/request/{sender}/{token}", None,
            Gio.DBusSignalFlags.NONE, received,
        )
        timer = GLib.timeout_add_seconds(120, lambda: (loop.quit(), False)[1])
        try:
            bus.call_sync(PORTAL, PORTAL_PATH, SCREENCAST, method,
                          GLib.Variant(signature, (*args, options)), None, flags, 8000, None)
            loop.run()
        finally:
            bus.signal_unsubscribe(subscription)
            if GLib.MainContext.default().find_source_by_id(timer):
                GLib.source_remove(timer)
        if not response or response[0]:
            raise RuntimeError("Screen sharing was cancelled or unavailable.")
        return response[1]

    session = request("CreateSession", "(a{sv})", (), {
        "session_handle_token": GLib.Variant("s", "ukijiten_" + uuid4().hex),
    })["session_handle"]
    if token_path:
        try:
            version, = bus.call_sync(PORTAL, PORTAL_PATH, "org.freedesktop.DBus.Properties", "Get",
                                     GLib.Variant("(ss)", (SCREENCAST, "version")), None, flags, 2000, None).unpack()
            if version < 4:
                token_path = None
        except GLib.Error:
            token_path = None
    options = {"types": GLib.Variant("u", source_type)}
    if monitors and len(monitors) > 1:
        options["multiple"] = GLib.Variant("b", True)
    if token_path:
        options["persist_mode"] = GLib.Variant("u", 2)
        if not choose_new:
            try:
                token = token_path.read_text().strip()
                if token:
                    options["restore_token"] = GLib.Variant("s", token)
            except OSError:
                pass
    request("SelectSources", "(oa{sv})", (session,), options)
    send({"status": "Waiting for screen sharing approval."})
    started = request("Start", "(osa{sv})", (session, ""), {})
    if token_path:
        try:
            if started.get("restore_token"):
                token_path.unlink(missing_ok=True)
                fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as saved:
                    saved.write(started["restore_token"])
            else:
                token_path.unlink(missing_ok=True)
        except OSError:
            pass
    streams = started["streams"]
    send({"stage": "connecting", "status": "Connecting to the shared screen…"})
    if monitors:
        return bus, [(open_portal_stream(bus, GLib, flags, session, node, props), display)
                     for node, props, display in match_monitors(streams, monitors)]
    node, properties = streams[0]
    source, fd = open_portal_stream(bus, GLib, flags, session, node, properties)
    position = properties.get("position")
    size = properties.get("size")
    display = dict(zip(DISPLAY_KEYS, (*position, *size))) if position and size else None
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    shared_region = "KDE" in desktop and position is None and size is not None and properties.get("source_type") == 1
    overlay_region = None
    if shared_region:
        display, overlay_region = kwin_region(node, properties, displays)
    return source, display, shared_region, overlay_region, (bus, fd)


def match_monitors(streams, monitors):
    """Use portal desktop coordinates, never assume PipeWire and Qt share an order."""
    unmatched = monitors.copy()
    matches = []
    for node, props in streams:
        position, size = props.get("position"), props.get("size")
        candidates = [m for m in unmatched if position is None or tuple(position) == (m["x"], m["y"])]
        if len(candidates) > 1 and size:
            candidates = [m for m in candidates if tuple(size) == (m["width"], m["height"])]
        if len(candidates) != 1:
            raise RuntimeError("Could not match the shared displays. Select one monitor and share that full display.")
        display = candidates[0]
        unmatched.remove(display)
        matches.append((node, props, display))
    if unmatched:
        raise RuntimeError("Share each selected display in the system picker, or select one display in Screen.")
    return matches


def open_portal_stream(bus, GLib, flags, session, node, properties):
    reply, fds = bus.call_with_unix_fd_list_sync(
        PORTAL, PORTAL_PATH, SCREENCAST, "OpenPipeWireRemote",
        GLib.Variant("(oa{sv})", (session, {})), GLib.VariantType.new("(h)"),
        flags, 8000, None, None,
    )
    fd = fds.get(reply.unpack()[0])
    target = (f'target-object={properties["pipewire-serial"]}'
              if properties.get("pipewire-serial") is not None else f"path={node}")
    # Keep the portal connection and descriptor alive for the duration of the stream.
    return f"pipewiresrc fd={fd} {target} always-copy=true", fd


def capture_pipeline(Gst, source, rate=12):
    # Keep one raw frame. No encoding while idle, paused or viewing a popup.
    return Gst.parse_launch(
        source +
        f" ! videorate drop-only=true ! video/x-raw,framerate={rate}/1"
        " ! videoconvert ! video/x-raw,format=(string){ BGRx, RGBx, BGRA, RGBA, RGB, BGR }"
        " ! appsink name=frames max-buffers=1 drop=true sync=false enable-last-sample=false"
    )


@contextmanager
def start_engine(python):
    send({"status": "Loading OCR…"})
    engine = subprocess.Popen(
        [python, str(ROOT / "screen_ocr_engine.py"), str(os.getpid())],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    )
    try:
        readiness = engine.stdout.readline()
        if not readiness or not json.loads(readiness).get("ready"):
            raise RuntimeError("OCR could not start. See the screen-ocr.log file.")
        yield engine
    finally:
        if engine.poll() is None:
            engine.terminate()
            try:
                engine.wait(timeout=1)
            except subprocess.TimeoutExpired:
                engine.kill()
                engine.wait()
        engine.stdin.close()
        engine.stdout.close()


def read_commands(commands):
    for raw in sys.stdin:
        try:
            commands.put(json.loads(raw))
        except ValueError:
            continue
    commands.put({"action": "stop"})


def capture_frame(Gst, pipeline, frames):
    message = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
    if message:
        if message.type == Gst.MessageType.ERROR:
            raise RuntimeError(str(message.parse_error()[0]))
        raise RuntimeError("Screen sharing ended.")
    return frames.emit("try-pull-sample", 90 * Gst.MSECOND)


def first_frame(Gst, pipeline, frames):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        sample = capture_frame(Gst, pipeline, frames)
        if sample is not None:
            return sample
    raise RuntimeError("The shared screen did not deliver any frames. Try sharing again.")


def encode_frame(image):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return base64.b64encode(out.getbuffer()).decode("ascii")


class NativeFrame:
    """Decode only the requested rows, accounting for padded PipeWire buffers."""
    def __init__(self, sample):
        self.sample = sample
        caps = sample.get_caps().get_structure(0)
        self.size = caps.get_value("width"), caps.get_value("height")
        self.mode = caps.get_value("format").upper().replace("A", "X")

    def pixels(self, region=None):
        from gi.repository import Gst, GstVideo
        from PIL import Image

        buffer = self.sample.get_buffer()
        meta = GstVideo.buffer_get_video_meta(buffer)
        bpp = len(self.mode)
        stride = meta.stride[0] if meta else (self.size[0] * bpp + 3) & ~3
        start = meta.offset[0] if meta else 0
        left, top, right, bottom = frame_crop(self.size, region or (0, 0, 1, 1))
        offset = start + top * stride + left * bpp
        success, mapped = buffer.map(Gst.MapFlags.READ)
        if not success:
            raise RuntimeError("Could not read the shared screen buffer.")
        try:
            return Image.frombytes("RGB", (right - left, bottom - top), memoryview(mapped.data)[offset:],
                                   "raw", self.mode, stride, 1)
        finally:
            buffer.unmap(mapped)

    def __call__(self, region=None):
        return encode_frame(self.pixels(region))


def run_capture(options, pull, first_frame_source, display, shared_region=False, overlay_region=None, placement=None):
    with ExitStack() as cleanup:
        commands = SimpleQueue()
        action = options["action"]
        if action != "ready" and not (shared_region and action == "preview"):
            commands.put({"action": action})
        Thread(target=read_commands, args=(commands,), daemon=True).start()
        scan(options, pull, commands, cleanup, first_frame_source, shared_region, display, overlay_region, placement)


def scan(options, pull, commands, cleanup, first_frame_source, shared_region, display, overlay_region, placement=None):
    last_image = first_frame_source()
    if placement:
        display, overlay_region = placement()
    send({"display": display, "shared_region": shared_region, "state": "ready",
          "status": "Scan area selected." if shared_region else "Capture source ready."})
    settings = options["settings"]
    obs = settings["source"] == "obs"
    region_key = "obs_region" if obs else "region"
    exclusions_key = "shared_exclusions" if shared_region else "obs_exclusions" if obs else "exclusions"
    engine = None
    running = False
    paused = False
    epoch = 0
    popup_open = False
    popup_closed_at = None
    selecting = False
    next_scan = 0
    force, manual, preview, pending = False, False, False, False
    refresh = True
    frame_pending = True
    previous_frame = None
    first = True
    source_id = options.get("navigation_source")
    while True:
        try:
            while True:
                command = commands.get_nowait()
                action = command.get("action")
                if action == "stop":
                    return
                if action == "set_paused":
                    paused = command["paused"]
                    epoch = command["epoch"]
                    refresh = not paused
                    force = not paused and running and settings["automatic"]
                    manual = pending = False
                    if paused and engine is not None:
                        cleanup.close()
                        engine = None
                    continue
                if action == "yomitan_popup":
                    popup_open = command["opened"]
                    epoch = command["epoch"]
                    popup_closed_at = None if popup_open else monotonic()
                    force = manual = refresh = frame_pending = pending = False
                    previous_frame = None
                    continue
                if action == "settings":
                    if obs and settings["obs_align"] != command["settings"].get("obs_align", settings["obs_align"]):
                        options["obs_placement_changed"] = True
                        force = True
                    models = ("ocr_model", "ocr_two_pass", "ocr_stability_model")
                    reload_model = any(settings.get(key) != command["settings"].get(key, settings.get(key))
                                       for key in models)
                    settings.update(command["settings"])
                    if (reload_model or not settings["automatic"]) and engine is not None:
                        cleanup.close()
                        engine = None
                    epoch = command.get("epoch", epoch)
                    next_scan = 0
                    refresh = True
                    pending = False
                elif action == "start":
                    running = True
                    force = manual = not settings["automatic"]
                    next_scan = 0
                    refresh = True
                    send({"state": "running", "status": "Capture is running."})
                elif action == "scan":
                    force = manual = True
                elif action == "preview":
                    selecting = True
                    if obs:
                        preview = True
                    else:
                        send({"preview_waiting": True})
                elif action == "preview_frame":
                    preview = selecting
                elif action == "overlay_window" and obs:
                    options["obs_window"] = (command["source"], command["identifier"])
                    force = True
                elif action == "preview_done":
                    preview = selecting = False
                    refresh = True
        except Empty:
            pass

        eligible = not paused and not popup_open and not selecting
        settled = popup_closed_at is None or monotonic() - popup_closed_at >= 0.35
        due = eligible and settled and (force or running and settings["automatic"] and monotonic() >= next_scan)
        image_source = last_image if first and (preview or due) else pull(preview or due)
        first = False
        if placement:
            if source_id != options.get("navigation_source"):
                source_id = options.get("navigation_source")
                refresh = True
            new_display, new_region = placement()
            if (new_display, new_region) != (display, overlay_region):
                display, overlay_region = new_display, new_region
                send({"display": display})
                refresh = True
        if image_source is not None and not popup_open:
            last_image = image_source
            frame_pending = True
        should_scan = due and (frame_pending or refresh or pending or force and popup_closed_at is None)
        if not (preview or should_scan):
            continue

        if preview:
            send({"preview": last_image()})
            preview = False
        if should_scan:
            region = [0, 0, 1, 1] if shared_region else settings[region_key]
            native = isinstance(last_image, NativeFrame)
            image = last_image(region) if native else last_image()
            size = last_image.size if native else None
            same = previous_frame == (image, size)
            if same and not (force or refresh or pending):
                frame_pending = False
                next_scan = monotonic() + settings["interval"]
                popup_closed_at = None
                continue
            previous_frame = (image, size)
            if engine is None:
                engine = cleanup.enter_context(start_engine(options["python"]))
            engine.stdin.write(json.dumps({
                "image": image, "force": force or refresh, "manual": manual,
                "region": region, "same_frame": same,
                **({"uncropped_size": size} if native else {}),
                "exclusions": settings[exclusions_key], "furigana": settings["furigana"],
                "overlay": settings["overlay"],
                **{key: settings.get(key, default) for key, default in OCR_DEFAULTS.items()},
            }) + "\n")
            engine.stdin.flush()
            response = engine.stdout.readline()
            if not response:
                raise RuntimeError("OCR stopped. See the screen-ocr.log file.")
            result = json.loads(response)
            if result.get("error"):
                if "vision" not in (settings["ocr_model"], settings["ocr_stability_model"] if settings["ocr_two_pass"] else ""):
                    raise RuntimeError(result["error"])
                # Keep the grant while the user corrects a vision server or model.
                send({"status": result["error"]})
                cleanup.close()
                engine = None
                force = manual = refresh = frame_pending = pending = False
                previous_frame = None
                next_scan = monotonic() + max(5, settings["interval"])
                continue
            pending = bool(result.get("pending"))
            if not pending and not result.get("unchanged"):
                left, top, width, height = overlay_region or (0, 0, 1, 1)
                x, y, w, h = [0, 0, 1, 1] if shared_region else settings[region_key]
                result["navigation_region"] = (left + x * width, top + y * height, w * width, h * height)
                result["navigation_source"] = options.get("navigation_source", settings.get("monitor", ""))
                if overlay_region:
                    place_region_result(result, overlay_region)
                send({"result": result, "epoch": epoch})
            if force or refresh:
                send({"status": "Capture is running." if running else "Scan complete. Capture is stopped."})
            delay = min(settings["interval"], max(0.15, settings.get("ocr_stability_seconds", 0.35))) if pending else settings["interval"]
            next_scan = monotonic() + delay
            force = manual = refresh = frame_pending = False
            popup_closed_at = None
            if not running or not settings["automatic"]:
                cleanup.close()
                engine = None


def obs_game_title(client, scene, source, transform, selected_source=""):
    if source != scene and transform:
        try:
            settings = client.get_input_settings(source).input_settings
        except Exception:
            settings = {}
        # OBS's XComposite capture stores the target as id, title, and class.
        fields = str(settings.get("capture_window") or "").splitlines()
        if len(fields) >= 2 and fields[1].strip():
            return clean_game_title(fields[1])
        if str(settings.get("window_title") or "").strip():
            return clean_game_title(settings["window_title"])
        if transform.get("sourceWidth") and transform.get("sourceHeight"):
            try:
                windows = subprocess.check_output(["wmctrl", "-lG"], text=True, errors="replace",
                                                  timeout=0.8, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                windows = ""
            candidates = []
            for row in windows.splitlines():
                fields = row.split(None, 7)
                if len(fields) == 8 and fields[4].isdigit() and fields[5].isdigit():
                    title = fields[7]
                    if (abs(int(fields[4]) - transform["sourceWidth"]) <= 3 and
                            abs(int(fields[5]) - transform["sourceHeight"]) <= 60 and
                            re.match(r"(?:Ryujinx|Yuzu|Sudachi|Eden|RPCS3|PCSX2|Dolphin)\b", title, re.I)):
                        candidates.append(clean_game_title(title))
            if len(set(candidates)) == 1:
                return candidates[0]
    name = selected_source or scene
    if re.fullmatch(r"(?:scene|scène|シーン|untitled|GSM(?: Helper)?)(?:\s*[-#]?\s*\d+)?", name, re.I) or name.startswith("GSM Helper"):
        return ""
    return clean_game_title(name)


def clean_game_title(value):
    title = str(value).strip()
    title = re.sub(r"^(?:Ryujinx|Yuzu|Sudachi|Eden|RPCS3|PCSX2|Dolphin)\b[^–—]*?\s+[-–—|]\s+", "", title, flags=re.I)
    title = re.sub(r"\s+v?\d+\.\d+(?:\.\d+)*\s+\([0-9a-f]{8,}\).*$", "", title, flags=re.I)
    return title.strip()[:150]


def obs_video_item(item):
    transform = item["sceneItemTransform"]
    return transform["sourceWidth"] > 0 and transform["sourceHeight"] > 0


def obs_enabled_video(items):
    return [item for item in items if item["sceneItemEnabled"] and obs_video_item(item)]


def window_match(width, height, sizes, title, caption, title_bar=0):
    def key(value):
        words = re.findall(r"[^\W_]+", unicodedata.normalize('NFKC', value).casefold())
        return ''.join(WINDOW_TITLE_NUMERALS.get(word, word) for word in words)

    expected, actual = key(title), key(caption)
    name_score = 2 if expected and expected == actual else 1 if len(expected) >= 4 and expected in actual else 0
    same_size = any(abs(w - width) <= 3 and abs(h - height) <= max(3, title_bar) for w, h in sizes)
    if same_size or name_score == 2 or (name_score and any(
            abs(w * height - h * width) <= 0.08 * h * width for w, h in sizes)):
        return name_score, same_size
    return None


def unique_window_match(candidates):
    if candidates:
        best = max(score for score, _ in candidates.values())
        matches = [value for score, value in candidates.values() if score == best]
        if len(matches) == 1:
            return matches[0]
    return None


def matching_x11_window(width, height, title="", selected_window=""):
    """Locate an OBS source in X11 screen pixels."""
    try:
        windows = subprocess.check_output(["wmctrl", "-lG"], text=True, errors="replace",
                                          timeout=0.8, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    candidates = {}
    for row in windows.splitlines():
        fields = row.split(None, 7)
        if len(fields) == 8 and fields[4].isdigit() and fields[5].isdigit():
            w, h = map(int, fields[4:6])
            window = int(fields[0], 16)
            if selected_window and str(window) != selected_window:
                continue
            score = (3, True) if selected_window else window_match(width, height, [(w, h)], title, fields[7], 54)
            if score is not None:
                candidates[window] = (score, (window, w, h, score[1] and height > h and not selected_window))
    match = unique_window_match(candidates)
    if match is None:
        return None
    window, w, h, include_title_bar = match
    try:
        x11 = C.CDLL("libX11.so.6")
    except OSError:
        return None
    x11.XOpenDisplay.argtypes = [C.c_char_p]
    x11.XOpenDisplay.restype = C.c_void_p
    x11.XDefaultRootWindow.argtypes = [C.c_void_p]
    x11.XDefaultRootWindow.restype = C.c_ulong
    x11.XTranslateCoordinates.argtypes = [C.c_void_p, C.c_ulong, C.c_ulong, C.c_int, C.c_int,
                                        C.POINTER(C.c_int), C.POINTER(C.c_int), C.POINTER(C.c_ulong)]
    x11.XCloseDisplay.argtypes = [C.c_void_p]
    error_handler = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda *_: 0)
    x11.XSetErrorHandler.argtypes = [C.c_void_p]
    x11.XSetErrorHandler.restype = C.c_void_p
    display = x11.XOpenDisplay(None)
    if not display:
        return None
    previous_handler = x11.XSetErrorHandler(error_handler)
    try:
        x, y, child = C.c_int(), C.c_int(), C.c_ulong()
        root = x11.XDefaultRootWindow(display)
        if x11.XTranslateCoordinates(display, window, root, 0, 0, C.byref(x), C.byref(y), C.byref(child)):
            # A window capture can include the title bar above the X11 client.
            if include_title_bar:
                return x.value, y.value - (height - h), w, height
            return x.value, y.value, w, h
    finally:
        x11.XCloseDisplay(display)
        x11.XSetErrorHandler(previous_handler)
    return None


def kwin_call(path, interface, method, signature, value):
    raw = subprocess.check_output(
        ["busctl", "--user", "--json=short", "call", "org.kde.KWin", path, interface, method, signature, value],
        timeout=0.6, stderr=subprocess.DEVNULL,
    )
    return json.loads(raw)["data"][0]


def use_kwin_display_scales(options):
    if not options.get("wayland") or "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":"):
        return
    try:
        raw = subprocess.check_output(["kscreen-doctor", "-j"], timeout=2, stderr=subprocess.DEVNULL)
        scales = {output["name"]: float(output["scale"]) for output in json.loads(raw)["outputs"]
                  if output.get("enabled") and output.get("scale")}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return
    # Qt can report an integer buffer scale on a fractional Plasma output.
    displays = options["displays"]
    options["display_scales"] = [scales.get(name, fallback) for name, fallback in
                                 zip(options["display_names"], options["display_scales"])]
    scale = options["display_scales"][displays.index(options["display"])]
    options["capture_bounds"] = {key: round(value * scale) for key, value in options["display"].items()}


def matching_kwin_window(width, height, displays, scales, title="", selected_window=""):
    """Find a native Plasma window in logical desktop coordinates."""
    try:
        windows = [] if selected_window else kwin_call("/WindowsRunner", "org.kde.krunner1", "Match", "s", "")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    identifiers = {selected_window: ""} if selected_window else {row[0].split("_", 1)[-1]: row[1] for row in windows}
    candidates = {}
    for identifier, caption in identifiers.items():
        try:
            info = kwin_call("/KWin", "org.kde.KWin", "getWindowInfo", "s", identifier)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if not info:
            continue
        info = {key: value["data"] for key, value in info.items()}
        if (info.get("minimized") or info.get("resourceClass", "").lower() in {"ukijiten", "com.obsproject.studio"}
                or info.get("caption") in {"GSM Overlay", "Ukijiten Overlay"}):
            continue
        if not all(key in info for key in DISPLAY_KEYS):
            continue
        x, y, w, h = (info[key] for key in DISPLAY_KEYS)
        if w <= 0 or h <= 0:
            continue
        for display, scale in zip(displays, scales):
            left, top, span, depth = (display[key] for key in DISPLAY_KEYS)
            if not (left <= x + w / 2 < left + span and top <= y + h / 2 < top + depth):
                continue
            sizes = [(w * factor, h * factor) for factor in {1, scale}]
            score = (3, True) if selected_window else window_match(width, height, sizes, title, info.get("caption") or caption)
            if score is not None:
                candidates[identifier] = (score, (display, (x, y, w, h)))
    return unique_window_match(candidates)


def obs_scene_region(region, transform, canvas):
    """Translate a scene screenshot through its single unrotated capture item."""
    if transform.get("rotation", 0) % 360:
        return None
    x, y, width, height = region
    sw, sh = transform["sourceWidth"], transform["sourceHeight"]
    scale_x, scale_y = transform["scaleX"], transform["scaleY"]
    if scale_x <= 0 or scale_y <= 0:
        return None
    crop_l, crop_t = transform["cropLeft"], transform["cropTop"]
    content_w, content_h = sw - crop_l - transform["cropRight"], sh - crop_t - transform["cropBottom"]
    if min(content_w, content_h) <= 0:
        return None
    scaled_w, scaled_h = content_w * scale_x, content_h * scale_y
    box_w, box_h = scaled_w, scaled_h

    def aligned(align, size_x, size_y):
        # libobs add_alignment uses integer extents and integer division,
        # including for negative insets when content overflows the bounds.
        return (int(size_x * (1 if align & 2 else 0 if align & 1 else 0.5)),
                int(size_y * (1 if align & 8 else 0 if align & 4 else 0.5)))

    inset_x = inset_y = 0
    bounds_type = transform.get("boundsType", "OBS_BOUNDS_NONE")
    if bounds_type != "OBS_BOUNDS_NONE":
        box_w, box_h = transform["boundsWidth"], transform["boundsHeight"]
        if min(box_w, box_h) <= 0:
            return None
        ratio_x, ratio_y = box_w / scaled_w, box_h / scaled_h
        scales = {"OBS_BOUNDS_STRETCH": (ratio_x, ratio_y),
                  "OBS_BOUNDS_SCALE_INNER": (min(ratio_x, ratio_y),) * 2,
                  "OBS_BOUNDS_SCALE_OUTER": (max(ratio_x, ratio_y),) * 2,
                  "OBS_BOUNDS_SCALE_TO_WIDTH": (ratio_x, ratio_x),
                  "OBS_BOUNDS_SCALE_TO_HEIGHT": (ratio_y, ratio_y),
                  "OBS_BOUNDS_MAX_ONLY": (min(1, ratio_x, ratio_y),) * 2}
        if bounds_type not in scales:
            return None
        fit_x, fit_y = scales[bounds_type]
        scale_x, scale_y = scale_x * fit_x, scale_y * fit_y
        inset_x, inset_y = aligned(transform.get("boundsAlignment", 0), box_w - content_w * scale_x,
                                    box_h - content_h * scale_y)

    anchor_x, anchor_y = aligned(transform["alignment"], box_w, box_h)
    offset_x = transform["positionX"] - anchor_x + inset_x
    offset_y = transform["positionY"] - anchor_y + inset_y
    return (x + width * (crop_l - offset_x / scale_x) / sw,
            y + height * (crop_t - offset_y / scale_y) / sh,
            width * canvas[0] / (sw * scale_x), height * canvas[1] / (sh * scale_y))


def obs_overlay_location(options, source_item, title="", canvas=None, selected_window=""):
    display = options["display"]
    if options["settings"]["obs_align"]:
        return display, None
    if not source_item or (not selected_window and not obs_capture_item(source_item)):
        return None, None
    transform = source_item["sceneItemTransform"]
    width, height = transform["sourceWidth"], transform["sourceHeight"]
    bounds = options["capture_bounds"]
    displays = options.get("displays", [display])
    scales = options.get("display_scales", [1] * len(displays))
    screens = [screen for screen, scale in zip(displays, scales)
               if any(abs(width - screen["width"] * factor) <= 2 and abs(height - screen["height"] * factor) <= 2
                      for factor in {1, scale})]
    located = None
    x11_window = selected_window.removeprefix("x11:") if selected_window.startswith("x11:") else ""
    if not x11_window and "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":"):
        located = matching_kwin_window(width, height, displays, scales, title, selected_window)
    if located:
        display, (x, y, w, h) = located
        left, top, span, depth = (display[key] for key in DISPLAY_KEYS)
        region = ((x - left) / span, (y - top) / depth, w / span, h / depth)
    elif screens and not selected_window:
        display = next((screen for screen in screens if screen == display), screens[0])
        region = (0, 0, 1, 1)
    else:
        window = matching_x11_window(width, height, title, x11_window) if not selected_window or x11_window else None
        if not window:
            return None, None
        x, y, w, h = window
        if not options.get("wayland"):
            for screen, scale in zip(displays, scales):
                screen_bounds = {key: round(screen[key] * scale) for key in DISPLAY_KEYS}
                if (screen_bounds["x"] <= x + w / 2 < screen_bounds["x"] + screen_bounds["width"] and
                        screen_bounds["y"] <= y + h / 2 < screen_bounds["y"] + screen_bounds["height"]):
                    display, bounds = screen, screen_bounds
                    break
        left, top, span, depth = (bounds[key] for key in DISPLAY_KEYS)
        if not (x < left + span and x + w > left and y < top + depth and y + h > top):
            return None, None
        region = ((x - left) / span, (y - top) / depth, w / span, h / depth)
    if canvas:
        region = obs_scene_region(region, transform, canvas)
        if region is None:
            return None, None
    return display, region


def obs_capture_item(item):
    kind = (item.get("inputKind") or "").lower()
    return "capture" in kind or kind in {"xcomposite_input", "xshm_input"}


def obs_scene_capture_item(items):
    video = obs_enabled_video(items)
    captures = [item for item in video if obs_capture_item(item)]
    return captures[0] if len(captures) == 1 else video[0] if len(video) == 1 else None


def obs_other_scenes(client, active_scene):
    try:
        scenes = client.get_scene_list().scenes
    except Exception:
        return {}
    result = {}
    for scene in scenes:
        name = scene["sceneName"]
        if name == active_scene:
            continue
        try:
            result[name] = client.get_scene_item_list(name).scene_items
        except Exception:
            result[name] = []
    return result


def run_obs(options):
    try:
        import obsws_python
    except ImportError as error:
        raise RuntimeError("Install obsws-python from requirements-ocr.txt to use OBS.") from error

    settings = options["settings"]
    if not options.get("probe_game"):
        use_kwin_display_scales(options)
    send({"stage": "connecting", "status": "Connecting to OBS…"})
    try:
        client = obsws_python.ReqClient(host="127.0.0.1", port=settings["obs_port"],
                                       password=os.environ.pop("UKIJITEN_OBS_PASSWORD", ""), timeout=3)
    except Exception as error:
        raise RuntimeError("Could not connect to OBS. Check the WebSocket server, port, and password.") from error
    try:
        active_scene = None
        active_source = None
        check_source_at = 0
        announced_title = None
        check_game_at = 0
        announced_catalog = None
        other_scenes = {}
        selected_item = None
        canvas = None
        placement = (None, None)
        matched_window = ""
        check_placement_at = 0

        def source_name():
            nonlocal active_scene, active_source, check_source_at, announced_title, check_game_at
            nonlocal announced_catalog, other_scenes, selected_item, canvas, check_placement_at
            scene = client.get_current_program_scene().current_program_scene_name
            now = monotonic()
            if scene != active_scene or now >= check_source_at:
                if scene != active_scene:
                    other_scenes = obs_other_scenes(client, scene)
                elif settings["obs_source"] in other_scenes:
                    selected_scene = settings["obs_source"]
                    other_scenes[selected_scene] = client.get_scene_item_list(selected_scene).scene_items
                items = client.get_scene_item_list(scene).scene_items
                video = obs_enabled_video(items)
                auto_source = video[0]["sourceName"] if len(video) == 1 else scene
                active_source = settings["obs_source"] or auto_source
                scenes = {scene: items, **other_scenes}
                sources = {name: (name, {}) for name in scenes}
                for name, scene_items in scenes.items():
                    for item in scene_items:
                        if obs_video_item(item):
                            sources.setdefault(item["sourceName"], (name, item["sceneItemTransform"]))
                capture_item = next((item for scene_items in scenes.values() for item in scene_items
                                     if item["sourceName"] == active_source and obs_video_item(item)), None)
                new_canvas = None
                if active_source in scenes:
                    capture_item = obs_scene_capture_item(scenes[active_source])
                    if capture_item:
                        if canvas is None:
                            video_settings = client.get_video_settings()
                            new_canvas = (video_settings.base_width, video_settings.base_height)
                        else:
                            new_canvas = canvas
                options["navigation_source"] = [active_source, capture_item["sourceName"] if capture_item else ""]
                if not settings["obs_source"]:
                    options["navigation_source"].insert(0, scene)
                if selected_item != capture_item or canvas != new_canvas:
                    selected_item, canvas = capture_item, new_canvas
                    check_placement_at = 0
                catalog = (auto_source, list(sources))
                if catalog != announced_catalog:
                    send({"obs_auto_source": auto_source, "obs_sources": catalog[1]})
                if scene != active_scene or catalog != announced_catalog or now >= check_game_at:
                    scope, transform = sources.get(active_source, (scene, {}))
                    target = active_source
                    if active_source in scenes and capture_item:
                        target = capture_item["sourceName"]
                        transform = capture_item["sceneItemTransform"]
                    title = obs_game_title(client, scope, target, transform, settings["obs_source"])
                    if title != announced_title:
                        send({"game_title": title})
                        announced_title = title
                    check_game_at = now + 5
                announced_catalog = catalog
                active_scene = scene
                check_source_at = now + 1
            return active_source

        def pull(requested):
            nonlocal placement, check_placement_at, matched_window
            if not requested:
                sleep(0.05)
                return None
            response = client.send("GetSourceScreenshot", {
                "sourceName": source_name(), "imageFormat": "jpg", "imageWidth": 1920,
                "imageCompressionQuality": 90,
            })
            matched_source, identifier = options.get("obs_window", ("", ""))
            selected_window = identifier if matched_source == active_source else ""
            if settings["overlay"] and (options.pop("obs_placement_changed", False) or
                                        selected_window != matched_window or monotonic() >= check_placement_at):
                matched_window = selected_window
                placement = obs_overlay_location(options, selected_item, announced_title or "", canvas, selected_window)
                check_placement_at = monotonic() + 1
            image = response.image_data.split(",", 1)[1]
            return lambda: image

        if options.get("probe_game"):
            source_name()
            return
        run_capture(options, pull, lambda: pull(True), None, placement=lambda: placement)
    finally:
        client.disconnect()


def main(options):
    manga_window = options.get("manga_window")
    if not manga_window and not options.get("desktop") and options["settings"]["source"] == "obs":
        run_obs(options)
        return
    try:
        import gi
        gi.require_version("Gst", "1.0")
        gi.require_version("GstVideo", "1.0")
        from gi.repository import Gio, GLib, Gst, GstVideo
    except (ImportError, ValueError) as error:
        raise RuntimeError("Screen OCR needs Python GObject and GStreamer.") from error

    Gst.init(None)
    use_portal = manga_window or options["wayland"]
    capture_element = "pipewiresrc" if use_portal else "ximagesrc"
    for element in (capture_element, "videorate", "videoconvert", "appsink"):
        if Gst.ElementFactory.find(element) is None:
            raise RuntimeError(f"The GStreamer {element} plugin is missing.")
    if options.get("desktop"):
        return run_desktop(options, Gst, Gio, GLib)
    if use_portal:
        token_path = Path(options["portal_token"]) if options.get("portal_token") else None
        source, display, shared_region, overlay_region, portal = portal_capture(
            Gio, GLib, options.get("displays", []), token_path, options.get("choose_new_portal_source", False),
            source_type=2 if manga_window else 1)
        if not shared_region and not manga_window:
            display = display or options["display"]
    else:
        portal = None
        shared_region = False
        overlay_region = None
        display = options["display"]
        bounds = options["capture_bounds"]
        x, y, width, height = (bounds[key] for key in ("x", "y", "width", "height"))
        source = (f"ximagesrc use-damage=false show-pointer=false startx={x} starty={y}"
                  f" endx={x + width - 1} endy={y + height - 1}")
    pipeline = capture_pipeline(Gst, source, rate=4 if manga_window else 12)
    try:
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("Could not start the screen capture.")
        frames = pipeline.get_by_name("frames")
        if manga_window:
            run_manga_window(Gst, pipeline, frames, first_frame(Gst, pipeline, frames))
            return

        def pull(_requested):
            sample = capture_frame(Gst, pipeline, frames)
            return NativeFrame(sample) if sample is not None else None

        run_capture(options, pull, lambda: NativeFrame(first_frame(Gst, pipeline, frames)),
                    display, shared_region, overlay_region)
    except Exception as error:
        # Report before asking the pipeline to stop. PipeWire can hang during teardown.
        send({"error": str(error)})
        raise SystemExit(1)
    finally:
        pipeline.set_state(Gst.State.NULL)
        if portal:
            os.close(portal[1])


def run_desktop(options, Gst, Gio, GLib):
    from PIL import ImageChops

    commands = SimpleQueue()
    Thread(target=read_commands, args=(commands,), daemon=True).start()
    with ExitStack() as cleanup:
        streams = []
        if options["wayland"]:
            _bus, sources = portal_capture(Gio, GLib, [], monitors=options["displays"])
            for (_, fd), _ in sources:
                cleanup.callback(os.close, fd)
        else:
            sources = []
            for rect, display in zip(options["bounds"], options["displays"]):
                x, y, w, h = (rect[k] for k in DISPLAY_KEYS)
                source = (f"ximagesrc use-damage=false show-pointer=false startx={x} starty={y}"
                          f" endx={x+w-1} endy={y+h-1}")
                sources.append(((source, None), display))
        for (source, _), display in sources:
            pipeline = capture_pipeline(Gst, source, rate=4)
            cleanup.callback(pipeline.set_state, Gst.State.NULL)
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("Could not start screen capture.")
            streams.append((pipeline, pipeline.get_by_name("frames")))
        samples = [first_frame(Gst, *stream) for stream in streams]
        previous = [None] * len(streams)
        send({"state": "ready", "displays": [display for _, display in sources]})
        index = -1
        while True:
            try:
                command = commands.get(timeout=.25)
            except Empty:
                # Detect revoked portal grants even during manual scanning.
                for pipeline, _ in streams:
                    if pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS):
                        raise RuntimeError("Screen sharing ended.")
                continue
            if command["action"] == "stop":
                return
            if command["action"] != "frame":
                continue
            # Keep a single OCR model and at most one image in flight across monitors.
            index = (index + 1) % len(streams)
            samples[index] = capture_frame(Gst, *streams[index]) or samples[index]
            image = NativeFrame(samples[index]).pixels()
            thumb = image.convert("L").resize((480, 270))
            if (not command.get("force") and previous[index] is not None and
                    sum(ImageChops.difference(previous[index], thumb).histogram()[8:]) < 8):
                send({"unchanged": True, "monitor": index})
            else:
                previous[index] = thumb
                send({"image": encode_frame(image), "monitor": index})
            del image


def run_manga_window(Gst, pipeline, frames, sample):
    from PIL import ImageChops

    commands = SimpleQueue()
    Thread(target=read_commands, args=(commands,), daemon=True).start()
    previous = None
    send({"state": "ready"})
    while True:
        sample = capture_frame(Gst, pipeline, frames) or sample
        try:
            command = commands.get(timeout=.1)
        except Empty:
            continue
        if command["action"] == "stop":
            return
        if command["action"] not in ("frame", "preview"):
            continue
        frame = NativeFrame(sample)
        if command["action"] == "preview":
            preview = frame.pixels()
            preview.thumbnail((1600, 1200))
            send({"preview": encode_frame(preview)})
            del preview, frame
            continue
        thumb = [frame.pixels(area).convert("L").resize((96, 72)) for area in command.get("areas", [])]
        unchanged = previous is not None and len(previous) == len(thumb) and all(
            sum(ImageChops.difference(crop, old).histogram()[12:]) < 36 for crop, old in zip(thumb, previous))
        if unchanged and not command.get("force"):
            send({"unchanged": True})
            del frame
            continue
        previous = thumb
        send({"image": frame()})
        del frame


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        main(json.loads(sys.argv[1]))
    except Exception as error:
        send({"error": str(error)})
        raise SystemExit(1)
