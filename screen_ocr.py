"""Manage desktop capture and the optional GSM Yomitan overlay."""
import json
from collections import OrderedDict, deque
from datetime import datetime, time as wall_time
from difflib import SequenceMatcher
import os
from pathlib import Path
from app_paths import config_path, gsm_directory
import re
import shutil
import signal
import socket
import sys
from time import monotonic, time
import unicodedata
from uuid import uuid4

import regex
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalSocket
from desktop_support import application_icon, native_capture_python
from reading_stats import japanese_characters
from screen_ocr_engine import OCR_DEFAULTS, OCR_MODELS, OCR_SCRIPTS
from vision_ocr import PROVIDERS as VISION_PROVIDERS
from screen_ocr_gamepad import OverlayGamepad
from study_day import study_date
from mining_sentence import MiningContext, sentence_stops
from yomitan_profile import PENDING_IMPORT, overlay_profile, with_pending_import


ROOT = Path(__file__).resolve().parent
FULL_MONITOR = [0, 0, 1, 1]
AFK_SECONDS = 90
OBS_PROBE_FIELDS = ("source", "obs_port", "obs_password", "obs_source")
DICTIONARY_UI = re.compile(r"JPDB[^\w\s]*[VY][²2]|CC100\s*\d|三省堂国語辞典|新明解国語辞典|大辞林第[四4]版|日本語文型辞典|浮き辞典|sankoku8|NHK[-－]pitch", re.I)
TAGGED_NAMES = r"^\s*(?:【[^】\n]{1,24}】|\[[^\]\n]{1,24}\]|〈[^〉\n]{1,24}〉|<[^>\n]{1,24}>)\s*"
DIALOGUE_SPEAKER = r"^[^\S\r\n]*[\p{Han}\p{Hiragana}\p{Katakana}々ー・]{1,8}[^\S\r\n]*\r?\n(?=[^\S\r\n]*[「『（(])"
DEFAULT_FILTERS = [
    {"id": "names", "name": "Tagged speaker names", "enabled": True,
     "pattern": TAGGED_NAMES},
    {"id": "dialogue-speaker", "name": "Speaker before quoted dialogue", "enabled": True,
     "pattern": DIALOGUE_SPEAKER},
    {"id": "special", "name": "Special characters", "enabled": True, "pattern": r"[\p{P}\p{S}]"},
]
DEFAULT_SETTINGS = {
    **OCR_DEFAULTS, "copy_ocr": False, "copy_lines": True, "repeat_similarity": 88,
    "automatic": True, "interval": 0.25, "furigana": 0,
    "region": FULL_MONITOR, "monitor": "", "overlay": True,
    "exclusions": [], "shared_exclusions": [], "obs_region": FULL_MONITOR, "obs_exclusions": [],
    "source": "screen", "obs_source": "", "obs_port": 4455, "obs_password": "", "obs_align": False,
    "filters": DEFAULT_FILTERS,
    "afk_seconds": AFK_SECONDS, "pause_stats": False,
    "passthrough_toggle": False, "double_click_lookup": True, "triple_click_passthrough": True,
}
OVERLAY_GESTURES = ("double_click_lookup", "triple_click_passthrough")
PASSTHROUGH_CONFIG = config_path('gsm_overlay/settings.json')


def scan_rectangle(values, minimum):
    x, y, w, h = map(float, values)
    if not (0 <= x < 1 and 0 <= y < 1 and minimum <= w <= 1.000001 - x and minimum <= h <= 1.000001 - y):
        raise ValueError("Select a larger scan area.")
    return [x, y, min(w, 1 - x), min(h, 1 - y)]


def validated_settings(values):
    settings = DEFAULT_SETTINGS | {key: values[key] for key in DEFAULT_SETTINGS if key in values}
    settings["automatic"] = bool(settings["automatic"])
    settings["pause_stats"] = bool(settings["pause_stats"])
    settings["overlay"] = bool(settings["overlay"])
    for key in ("ocr_model", "ocr_stability_model"):
        if not isinstance(settings[key], str) or settings[key] not in OCR_MODELS:
            settings[key] = OCR_DEFAULTS[key]
    if settings["vision_provider"] not in tuple(VISION_PROVIDERS):
        settings["vision_provider"] = "ollama"
    for key in ("vision_url", "vision_model"):
        settings[key] = str(settings[key]).strip()[:300]
    if settings["ocr_preprocess"] not in ("off", "gray", "sharp"):
        settings["ocr_preprocess"] = "off"
    if settings["ocr_script"] not in tuple(OCR_SCRIPTS):
        settings["ocr_script"] = "auto"
    settings["repeat_similarity"] = min(100, max(50, int(settings["repeat_similarity"])))
    for key in ("copy_ocr", "copy_lines", "passthrough_toggle", "ocr_two_pass", "ocr_crop_second_pass"):
        settings[key] = bool(settings[key])
    settings["ocr_stability_seconds"] = max(0, min(3, float(settings["ocr_stability_seconds"])))
    settings["ocr_scan_scale"] = max(50, min(100, int(settings["ocr_scan_scale"])))
    for key in OVERLAY_GESTURES:
        settings[key] = bool(settings[key])
    settings["monitor"] = str(settings["monitor"])[:200]
    settings["interval"] = max(0.15, min(10, float(settings["interval"])))
    settings["furigana"] = max(0, min(100, int(settings["furigana"])))
    settings["source"] = "obs" if settings["source"] == "obs" else "screen"
    settings["obs_port"] = max(1, min(65535, int(settings["obs_port"])))
    settings["obs_source"] = str(settings["obs_source"])
    settings["obs_password"] = str(settings["obs_password"])
    settings["obs_align"] = bool(settings["obs_align"])
    settings["afk_seconds"] = max(1, min(86400, int(settings["afk_seconds"])))
    for key in ("region", "obs_region"):
        settings[key] = scan_rectangle(settings[key], 0.01)
    for key in ("exclusions", "shared_exclusions", "obs_exclusions"):
        settings[key] = [scan_rectangle(rect, 0.005) for rect in settings[key][:12]]
    filters = []
    if len(settings["filters"]) > 24:
        raise ValueError("You can save up to 24 filters.")
    for item in settings["filters"]:
        pattern = str(item["pattern"])
        if not pattern or len(pattern) > 256:
            raise ValueError("Use a regex between 1 and 256 characters.")
        try:
            regex.compile(pattern)
        except regex.error as error:
            raise ValueError(f"Invalid regex: {error}") from error
        filters.append({"id": str(item["id"]), "name": str(item.get("name", ""))[:80],
                        "pattern": pattern, "enabled": bool(item["enabled"])})
    # Add the dialogue filter once for settings saved before it existed.
    if not values.get("dialogue_filter_added") and not any(item["id"] == "dialogue-speaker" for item in filters):
        old_names = next((item for item in filters if item["id"] == "names"), None)
        if old_names and len(filters) < 24:
            filters.insert(filters.index(old_names) + 1, {**DEFAULT_FILTERS[1], "enabled": old_names["enabled"]})
    settings["filters"] = filters
    settings["dialogue_filter_added"] = True
    return settings


def packet(message):
    return (json.dumps(message, ensure_ascii=False) + "\n").encode()


def repeated_ocr_line(line, previous, similarity=88):
    if len(line) >= 6 and len(previous) >= len(line) + 3:
        return line in previous or line[:-1] == previous[:len(line) - 1]
    return len(line) >= 8 and abs(len(line) - len(previous)) <= 2 and (
        SequenceMatcher(None, line, previous, autojunk=False).ratio() >= similarity / 100)


def socket_available(path):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(0.1)
        try:
            client.connect(str(path))
        except OSError:
            return False
    return True


def screen_bounds(screen):
    rect = screen.geometry()
    return dict(zip(("x", "y", "width", "height"), (rect.x(), rect.y(), rect.width(), rect.height())))

def window_scan_area(window, display):
    left = max(window["x"], display["x"])
    top = max(window["y"], display["y"])
    right = min(window["x"] + window["width"], display["x"] + display["width"])
    bottom = min(window["y"] + window["height"], display["y"] + display["height"])
    width, height = display["width"], display["height"]
    return scan_rectangle([(left - display["x"]) / width, (top - display["y"]) / height,
                           (right - left) / width, (bottom - top) / height], 0.01)


class ScreenOcr(QObject):
    changed = Signal(str)
    preview = Signal(str)
    preview_waiting = Signal()
    reading = Signal(str, str, float, int, str, float)
    game_detected = Signal(str)
    transcript_changed = Signal(str)
    word_mined = Signal(object, str, str, str, str)

    def __init__(self, config_dir, parent=None):
        super().__init__(parent)
        self.can_start = lambda: True
        self.config = config_dir / "screen-ocr.json"
        try:
            self.settings = validated_settings(json.loads(self.config.read_text()))
        except (OSError, ValueError, OverflowError, TypeError, KeyError):
            self.settings = dict(DEFAULT_SETTINGS)
        self.filter_error = ""
        from PySide6.QtCore import QStandardPaths
        runtime = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)
                       or f"/run/user/{os.getuid()}")
        self.socket_path = runtime / "ukijiten-screen-ocr.sock"
        self.legacy_socket = runtime / "gsm-overlay-input.sock"
        self.wayland = ("wayland" in QGuiApplication.platformName()
                        or os.environ.get("XDG_SESSION_TYPE") == "wayland")
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
        if not self.wayland:
            self.native_source_label = "X11 Capture"
        elif "KDE" in desktop:
            self.native_source_label = "KDE Screen Share"
        elif "GNOME" in desktop:
            self.native_source_label = "GNOME Screen Share"
        else:
            self.native_source_label = "Desktop Portal"
        self.state = "idle"
        self.status = ""
        self.selecting = False
        self.preview_only = False
        self.shared_region = False
        self.reselecting_source = False
        self.choose_new_portal_source = False
        self.recognized = ""
        self.display = None
        self.latest_result = None
        self.buffer = b""
        self.paused = False
        self.stats_paused = self.settings["pause_stats"]
        self.popup_open = False
        self.scan_epoch = 0
        self.reading_id = ""
        self.game_source = "Screen OCR"
        self.transcript = deque(maxlen=150)
        self.pending_seconds = 0.0
        self.pending_at = 0.0
        self.study_cutoff = 0
        self.study_day = study_date()
        self.daily_seconds = lambda start: 0.0
        self.reading_until = None
        self.counted_until = 0.0
        self.pause_remaining = 0.0
        self.last_lines = set()
        self.seen_lines = OrderedDict()
        self.recent_lines = deque(maxlen=32)
        self.recent_speakers = deque(maxlen=16)
        self.reading_timer = QTimer(self, interval=1000)
        self.reading_timer.timeout.connect(self.reading_tick)
        self.reading_timer.start()
        self.reading_sample = QTimer(self, singleShot=True, interval=420)
        self.reading_sample.timeout.connect(self.commit_reading_sample)
        self.pending_sample = None

        self.process = QProcess(self)
        self.obs_sources = []
        self.obs_auto_source = ""
        self.game_probe_settings = ()
        self.game_probe = QProcess(self)
        self.game_probe.setStandardErrorFile(QProcess.nullDevice())
        self.game_probe.finished.connect(self.game_probe_done)
        self.kwin_picker = "KDE" in desktop and bool(shutil.which("busctl"))
        self.x11_picker = shutil.which("xwininfo") if not self.wayland else None
        self.pick_after_sharing = False
        self.window_picker = QProcess(self)
        self.window_picker.setStandardErrorFile(QProcess.nullDevice())
        self.window_picker.finished.connect(self.window_picked)
        self.window_picker_timeout = QTimer(self, singleShot=True, interval=60_000)
        self.window_picker_timeout.timeout.connect(self.window_picker.kill)
        self.process.readyReadStandardOutput.connect(self.read_worker)
        self.process.readyReadStandardError.connect(self.read_log)
        self.process.started.connect(self.send_settings)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.start_timeout = QTimer(self)
        self.start_timeout.setSingleShot(True)
        self.start_timeout.timeout.connect(self.capture_start_timed_out)
        self.stop_timeout = QTimer(self)
        self.stop_timeout.setSingleShot(True)
        self.stop_timeout.timeout.connect(self.kill_stalled_capture)
        self.preview_timeout = QTimer(self)
        self.preview_timeout.setSingleShot(True)
        self.preview_timeout.timeout.connect(self.preview_timed_out)

        self.overlay_status = ""
        self.overlay_tool = False
        self.overlay_failed = False
        self.overlay_restarted = False
        self.overlay_started = False
        self.overlay_reply = b""
        self.yield_manga_overlay = lambda: False
        self.manga_overlay_needed = lambda: False
        self.overlay_contexts = OrderedDict()
        self.overlay_attempts = 0
        self.overlay_process = QProcess(self)
        self.overlay_process.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        self.overlay_group = 0
        self.overlay_stopping = False
        self.overlay_process.started.connect(self.overlay_helper_started)
        self.overlay_process.finished.connect(self.overlay_process_finished)
        self.overlay_idle_timer = QTimer(self, interval=1200)
        self.overlay_idle_timer.timeout.connect(self.stop_unused_overlay)
        self.overlay_aux_until = 0
        self.yomitan_options_opened = False
        self.overlay_window_probe = QProcess(self)
        self.overlay_window_probe.finished.connect(self.overlay_windows_checked)
        self.overlay_socket = QLocalSocket(self)
        self.overlay_socket.connected.connect(self.begin_overlay)
        self.overlay_socket.readyRead.connect(self.read_overlay)
        self.overlay_socket.disconnected.connect(self.overlay_disconnected)
        self.model_probe = QProcess(self)
        self.model_probe.finished.connect(self.models_loaded)
        self.model_probe.errorOccurred.connect(self.model_probe_error)
        self.vision_catalog = {}
        self.gamepad = OverlayGamepad(config_dir, self.send_overlay_gamepad, self)
        self.shortcut_mode = None
        self.passthrough_disabled = False
        self.gamepad.shortcut_changed.connect(self.passthrough_changed)
        self.local_overlay = None
        preference = os.environ.get("UKIJITEN_LOOKUP_OVERLAY", "auto")
        if preference == "local" or (preference != "yomitan" and
                                     not (self.overlay_appdir() / "gamesentenceminer").is_file() and
                                     not self.socket_path.is_socket()):
            from local_overlay import LocalOverlay
            self.local_overlay = LocalOverlay(self.gamepad, self)
        self.overlay_timer = QTimer(self)
        self.overlay_timer.setInterval(250)
        self.overlay_timer.timeout.connect(self.connect_overlay)
        self._hotkey_stamp = None
        self._hotkey = "F10"

    def passthrough_hotkey(self):
        try:
            info = PASSTHROUGH_CONFIG.stat()
            stamp = (info.st_ino, info.st_mtime_ns, info.st_size)
            if self._hotkey_stamp != stamp:
                self._hotkey = json.loads(PASSTHROUGH_CONFIG.read_text()).get("showHotkey", "F10")
                self._hotkey_stamp = stamp
        except (OSError, ValueError, AttributeError):
            self._hotkey_stamp = None
            self._hotkey = "F10"
        return self._hotkey if isinstance(self._hotkey, str) else 'F10'

    def payload(self):
        return json.dumps({
            "settings": {**self.worker_settings(), "filters": self.settings["filters"]},
            "ocr_models": OCR_MODELS, "vision_servers": VISION_PROVIDERS, "vision_catalog": self.vision_catalog,
            "obs_password_saved": bool(self.settings["obs_password"]), "filter_error": self.filter_error,
            "obs_sources": self.obs_sources, "obs_auto_source": self.obs_auto_source,
            "state": self.state, "status": self.status,
            "overlay_status": self.overlay_status, "selecting": self.selecting,
            "shared_region": self.shared_region, "overlay_active": self.overlay_started,
            "local_overlay": self.local_overlay is not None,
            "overlay_failed": self.overlay_failed,
            "overlay_located": self.display is not None,
            "passthrough_disabled": self.passthrough_disabled,
            "passthrough_hotkey": self.passthrough_hotkey(),
            "can_pick_window": self.can_pick_window,
            "picking_window": self.window_picker.state() != QProcess.ProcessState.NotRunning,
            "gamepad": self.gamepad.payload(),
            "paused": self.paused, "stats_paused": self.stats_paused,
            "profile_pause": self.stats_paused and not self.settings["pause_stats"],
            "native_source_label": self.native_source_label,
            "popup_open": self.popup_open, "elapsed": int(self.today_seconds()),
            "afk": self.reading_until is not None and self.counted_until >= self.reading_until,
            "reading_active": self.reading_until is not None and monotonic() < self.reading_until,
            # The transcript is delivered separately. Status needs just a flag.
            "recognized": bool(self.recognized),
            "wayland": self.wayland, "monitors": [screen.name() for screen in QGuiApplication.screens()],
        })

    def passthrough_changed(self, pressed):
        if not self.gamepad_overlay_running or (self.settings["passthrough_toggle"] and not pressed):
            return
        self.passthrough_disabled = not self.passthrough_disabled if self.settings["passthrough_toggle"] else pressed
        if self.passthrough_disabled:
            self.gamepad.set_active(False)
            if self.local_overlay:
                self.local_overlay.stop()
                # Stop releases the local pointer. Resend its saved position
                # on resume even if we're still scanning the same region.
                self.gamepad.region = None
            else:
                self.overlay_socket.write(packet({"type": "overlay_clear"}))
        else:
            self.publish_overlay_result()
        self.notify()

    def notify(self):
        running = self.gamepad_overlay_running
        self.gamepad.suspended = self.passthrough_disabled
        self.gamepad.set_session(running)
        toggle = self.settings["passthrough_toggle"]
        # The external overlay already handles held keys.
        shortcut = self.passthrough_hotkey() if running and (toggle or self.local_overlay) else ""
        if self.shortcut_mode != (shortcut, toggle):
            self.shortcut_mode = (shortcut, toggle)
            self.gamepad.configure_shortcut(shortcut)
            if self.passthrough_disabled:
                self.passthrough_disabled = False
                self.gamepad.suspended = False
                if running:
                    self.publish_overlay_result()
        self.changed.emit(self.payload())

    @property
    def gamepad_overlay_running(self):
        return self.overlay_started and self.state == "running" and self.wants_overlay()

    @property
    def in_use(self):
        return self.state in ('starting', 'ready', 'running', 'stopping') or self.process.state() != QProcess.ProcessState.NotRunning

    @property
    def capture_active(self):
        return self.state in ("ready", "running") and not (self.paused or self.selecting)

    @property
    def collecting_stats(self):
        return self.state == "running" and self.capture_active and not self.stats_paused

    def worker_settings(self):
        return {key: value for key, value in self.settings.items() if key not in ("obs_password", "filters", "pause_stats")}

    @property
    def can_pick_window(self):
        return (self.kwin_picker and (self.wayland or self.settings["source"] == "obs") or
                self.settings["source"] == "obs" and self.x11_picker is not None)

    def send_settings(self):
        self.send("settings", settings=self.worker_settings(), epoch=self.scan_epoch)

    def update_state(self, state, status):
        self.state, self.status = state, status
        self.notify()

    def transcript_payload(self):
        return json.dumps(list(self.transcript), ensure_ascii=False)

    def add_transcript(self, text):
        if text and (not self.transcript or self.transcript[-1]["text"] != text):
            self.transcript.append({"text": text, "time": datetime.now().strftime("%H:%M:%S")})
            self.transcript_changed.emit(self.transcript_payload())

    def reset_reading(self):
        self.reading_id = uuid4().hex
        self.pending_seconds = 0.0
        self.reading_until = None
        self.reading_sample.stop()
        self.pending_sample = None
        self.counted_until = self.pause_remaining = 0.0
        self.last_lines.clear()
        self.seen_lines.clear()
        self.recent_lines.clear()
        self.recent_speakers.clear()
        self.transcript.clear()
        self.transcript_changed.emit(self.transcript_payload())

    def set_game_source(self, source, *, manual=False):
        if source != self.game_source:
            # A confirmed choice is enough to continue recording. Finish pending
            # text and time on the old profile, then ignore frames still in flight.
            if manual and self.reading_sample.isActive():
                self.reading_sample.stop()
                self.commit_reading_sample()
            if manual or not self.pause_stats_for_profile_change():
                self.count_reading_time(monotonic())
                self.save_reading_time()
            if manual and self.state in ('ready', 'running'):
                self.scan_epoch += 1
                self.send_settings()
            self.game_source = source
            self.reset_reading()
            self.notify()

    def pause_stats_for_profile_change(self):
        if self.state != "running" or self.stats_paused:
            return False
        self.set_stats_paused(True)
        return True

    def set_stats_paused(self, paused):
        if paused == self.stats_paused:
            return
        if paused:
            self.count_reading_time(monotonic())
            self.save_reading_time()
            self.reading_until = None
            self.pause_remaining = 0.0
        elif self.reading_sample.isActive():
            # Finish debouncing under the old flag. A frame seen during the
            # pause belongs in Scanned text, never in the resumed totals.
            self.reading_sample.stop()
            self.commit_reading_sample()
        self.stats_paused = paused

    def today_seconds(self):
        day = study_date(cutoff=self.study_cutoff)
        start = datetime.combine(day, wall_time(self.study_cutoff)).timestamp()
        return self.daily_seconds(start) + (self.pending_seconds if self.pending_at >= start else 0)

    def set_study_cutoff(self, cutoff):
        if cutoff != self.study_cutoff:
            self.count_reading_time(monotonic())
            self.save_reading_time()
            self.study_cutoff = cutoff
            self.study_day = study_date(cutoff=cutoff)
            self.notify()

    def count_reading_time(self, now):
        if self.paused or self.stats_paused or self.reading_until is None:
            return
        until = min(now, self.reading_until)
        seconds = max(0, until - self.counted_until)
        self.counted_until = until
        if not seconds:
            return
        end = time() - (now - until)
        day = study_date(datetime.fromtimestamp(end), self.study_cutoff)
        boundary = datetime.combine(day, wall_time(self.study_cutoff)).timestamp()
        if end - seconds < boundary <= end:
            self.pending_seconds += boundary - (end - seconds)
            self.pending_at = boundary - 0.001
            self.save_reading_time()
            seconds = end - boundary
        elif self.pending_seconds and self.pending_at < boundary:
            self.save_reading_time()
        self.pending_seconds += seconds
        self.pending_at = end

    def save_reading_time(self):
        if self.pending_seconds:
            self.reading.emit(self.reading_id, "", self.pending_seconds, 0, self.game_source, self.pending_at)
            self.pending_seconds = 0.0

    def reading_tick(self):
        day = study_date(cutoff=self.study_cutoff)
        rollover = day != self.study_day
        self.study_day = day
        if self.state not in ("ready", "running") and not rollover:
            return
        self.count_reading_time(monotonic())
        if self.pending_seconds >= 5 or self.counted_until == self.reading_until:
            self.save_reading_time()
        self.notify()

    def record_recognized_lines(self, recognized=None):
        raw = self.recognized if recognized is None else recognized
        text = raw
        if DICTIONARY_UI.search(text):
            return
        self.filter_error = ""
        filter_speakers = False
        for item in self.settings["filters"]:
            if not item["enabled"]:
                continue
            try:
                if item["id"] == "dialogue-speaker" and item["pattern"] == DIALOGUE_SPEAKER:
                    filter_speakers = True
                    matches = list(regex.finditer(DIALOGUE_SPEAKER, text, flags=regex.MULTILINE, timeout=0.012))
                    for match in matches:
                        self.recent_speakers.append(japanese_characters(match.group()))
                    text = regex.sub(DIALOGUE_SPEAKER, "", text, flags=regex.MULTILINE, timeout=0.012)
                    opening = text.lstrip()[:1]
                    closing = {"「": "」", "『": "』", "（": "）", "(": ")"}.get(opening)
                    if matches and closing and closing not in text:
                        return
                    continue
                text = regex.sub(item["pattern"], "", text, flags=regex.MULTILINE, timeout=0.012)
            except TimeoutError:
                self.filter_error = "A reading filter took too long. Shorten the pattern or disable it."
                self.notify()
                return
        lines = {}
        for line in text.splitlines():
            normalized = unicodedata.normalize("NFKC", line.strip())
            japanese = japanese_characters(normalized)
            special = "".join(char for char in normalized if unicodedata.category(char)[0] in "PS")
            if (japanese or special) and not (filter_speakers and japanese in self.recent_speakers and not special):
                lines[japanese or special] = (line.strip(), len(japanese) + len(special))
        if not lines:
            if self.settings["ocr_model"] != "meiki" and any(ch.isalpha() for ch in text):
                self.add_transcript(raw)
            return
        now = monotonic()
        new_text = []
        for key, sample in lines.items():
            if key in self.seen_lines or key in self.last_lines:
                continue
            if any(repeated_ocr_line(key, other, self.settings["repeat_similarity"]) for other in self.recent_lines):
                continue
            new_text.append(sample)
            self.recent_lines.append(key)
        for key in lines:
            self.seen_lines[key] = None
            self.seen_lines.move_to_end(key)
        while len(self.seen_lines) > 8192:
            self.seen_lines.popitem(last=False)
        self.last_lines = set(lines)
        if new_text:
            self.add_transcript(raw)
            if not self.collecting_stats:
                return
            self.count_reading_time(now)
            self.save_reading_time()
            self.reading.emit(self.reading_id, "\n".join(line for line, count in new_text), 0.0,
                              sum(count for line, count in new_text), self.game_source, time())
            self.counted_until = now
            self.reading_until = now + self.settings["afk_seconds"]

    def toggle_pause(self):
        now = monotonic()
        if self.paused:
            if self.pause_remaining:
                self.counted_until = now
                self.reading_until = now + self.pause_remaining
        else:
            self.count_reading_time(now)
            self.save_reading_time()
            self.pause_remaining = max(0, (self.reading_until or now) - now)
            self.latest_result = None
            self.release_overlay()
        self.paused = not self.paused
        if self.paused:
            self.stop_unused_overlay()
        self.scan_epoch += 1
        self.send("set_paused", paused=self.paused, epoch=self.scan_epoch)
        self.notify()

    def save(self, values):
        patch = {}
        try:
            previous = self.settings
            patch = json.loads(values)
            settings = validated_settings(previous | patch)
            self.config.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.config.with_suffix(".tmp")
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as stream:
                json.dump(settings, stream)
            temporary.replace(self.config)
            if "pause_stats" in patch:
                self.set_stats_paused(settings["pause_stats"])
            self.settings = settings
            self.filter_error = ""
            if settings["afk_seconds"] != previous["afk_seconds"]:
                change = settings["afk_seconds"] - previous["afk_seconds"]
                now = monotonic()
                if self.paused and self.pause_remaining:
                    self.pause_remaining = max(0, self.pause_remaining + change)
                    if not self.pause_remaining:
                        self.reading_until = self.counted_until
                elif self.reading_until is not None and now < self.reading_until:
                    self.count_reading_time(now)
                    self.reading_until = max(now, self.reading_until + change)
            if any(settings[key] != previous[key] for key in ("overlay", "obs_align")):
                self.overlay_failed = False
                self.overlay_restarted = False
                if not settings["overlay"]:
                    self.release_overlay()
                    self.stop_unused_overlay()
            if self.overlay_started and not self.local_overlay and any(settings[key] != previous[key] for key in OVERLAY_GESTURES):
                self.overlay_socket.write(packet({"type": "gestures", **self.overlay_gestures()}))
            area_fields = ("region", "exclusions", "shared_exclusions", "obs_region", "obs_exclusions")
            if any(settings[key] != previous[key] for key in ("vision_provider", "vision_url")):
                self.vision_catalog = {}
            recognition_changed = any(settings[key] != previous[key] for key in (*area_fields, "furigana", *OCR_DEFAULTS))
            if recognition_changed:
                self.scan_epoch += 1
                self.latest_result = None
                if self.local_overlay and self.overlay_started:
                    self.local_overlay.stop()
                    self.gamepad.set_session(False)
                    self.overlay_started = False
                elif self.overlay_started:
                    self.overlay_socket.write(packet({"type": "overlay_clear"}))
            if recognition_changed or any(settings[key] != previous[key] for key in ("interval", "automatic", "overlay", "obs_align")):
                self.send_settings()
            self.sync_overlay()
            self.notify()
            if self.state == "idle" and any(settings[key] != previous[key] for key in OBS_PROBE_FIELDS):
                self.probe_game()
        except (OSError, ValueError, OverflowError, TypeError, KeyError) as error:
            if isinstance(patch, dict) and "filters" in patch:
                self.filter_error = str(error)
                self.notify()
            else:
                self.update_state(self.state, str(error))

    def model_probe_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.vision_catalog = {"error": self.model_probe.errorString()}
            self.notify()

    def models_loaded(self, *_):
        if self.model_probe.arguments()[1:] != [self.settings["vision_provider"], self.settings["vision_url"]]:
            self.model_probe.readAllStandardOutput()
            return
        try:
            self.vision_catalog = json.loads(bytes(self.model_probe.readAllStandardOutput()))
        except ValueError:
            self.vision_catalog = {"error": "Could not read the model list."}
        self.notify()

    def next_action(self, action):
        if action == "vision_models":
            if self.model_probe.state() == QProcess.ProcessState.NotRunning:
                self.vision_catalog = {"loading": True}
                self.notify()
                self.model_probe.start(sys.executable, [str(ROOT / "vision_ocr.py"),
                                       self.settings["vision_provider"], self.settings["vision_url"]])
            return
        if action in ("start", "scan") and (self.settings["ocr_model"] == "vision" or
                 self.settings["ocr_two_pass"] and self.settings["ocr_stability_model"] == "vision"):
            if not self.settings["vision_model"]:
                self.update_state(self.state, "Choose a local vision model in OCR settings.")
                return
        if action in ('start', 'scan', 'preview', 'pick_scan_window') and not self.can_start():
            self.update_state(self.state, 'Stop Screen OCR before starting Game OCR.')
            return
        if action.startswith("gamepad:"):
            try:
                request = json.loads(action.partition(":")[2])
                if isinstance(request, dict):
                    self.gamepad.command(request)
            except (ValueError, TypeError):
                pass
        elif action.startswith("passthrough_key:"):
            shortcut = action.partition(":")[2]
            try:
                if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+){0,4}", shortcut):
                    raise ValueError("Unsupported shortcut.")
                try:
                    config = json.loads(PASSTHROUGH_CONFIG.read_text())
                except FileNotFoundError:
                    config = {}
                config["showHotkey"] = shortcut
                PASSTHROUGH_CONFIG.parent.mkdir(parents=True, exist_ok=True)
                temporary = PASSTHROUGH_CONFIG.with_suffix(".ukijiten.tmp")
                temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2))
                temporary.replace(PASSTHROUGH_CONFIG)
                self.notify()
            except (OSError, ValueError, TypeError) as error:
                self.update_state(self.state, str(error))
        elif action == "stop":
            self.stop()
        elif action == "refresh_obs_sources" and self.settings["source"] == "obs":
            self.probe_game()
        elif action in ("pause_stats", "resume_stats"):
            # Only an explicit pause persists. Profile changes pause this session.
            self.save(json.dumps({"pause_stats": action == "pause_stats"}))
        elif action == "match_obs_window" and self.can_pick_window and self.settings["source"] == "obs" and self.capture_active:
            self.open_window_picker()
        elif action == "pick_scan_window" and self.can_pick_window and self.settings["source"] == "screen":
            if self.state == "idle":
                self.pick_after_sharing = True
                self.start_worker("ready")
            elif self.capture_active:
                self.open_window_picker()
        elif action == "pause" and self.state == "running" and not self.selecting:
            self.toggle_pause()
        elif action == "preview_done":
            if self.selecting:
                if self.preview_only:
                    self.stop()
                else:
                    self.finish_selection()
        elif action == "region_saved":
            if self.selecting:
                self.finish_selection()
        elif action == "leave":
            self.reselecting_source = False
            self.pick_after_sharing = False
            if self.state in ("starting", "ready") and self.latest_result is None:
                self.stop()
            elif self.selecting:
                self.finish_selection()
        elif action == "yomitan":
            self.overlay_tool = True
            self.overlay_failed = False
            self.sync_overlay()
        elif (action == "reselect_source" and self.wayland and self.settings["source"] == "screen"
              and self.state in ("ready", "running") and not self.selecting):
            self.reselecting_source = True
            self.stop()
        elif action in ("start", "scan", "preview") and self.state in ("idle", "ready", "running"):
            if self.paused or self.selecting or self.popup_open:
                return
            if action == "preview":
                self.selecting = True
                self.preview_only = self.state == "idle"
                self.release_overlay()
                self.notify()
                if not self.preview_only:
                    self.preview_timeout.start(5000)
            if self.state == "idle":
                self.start_worker(action)
            else:
                if action == "start" and self.state == "ready":
                    self.reset_reading()
                self.send(action)

    def finish_selection(self):
        self.preview_timeout.stop()
        # Only a portal grant needs to outlive a stand-alone area preview.
        # A new OBS or X11 connection can be opened on Start capture.
        if self.preview_only and (self.settings["source"] == "obs" or not self.wayland):
            self.stop()
            return
        self.selecting = False
        self.preview_only = False
        self.send("preview_done")
        self.sync_overlay()
        self.notify()

    def request_preview_frame(self):
        if self.selecting:
            self.send("preview_frame")

    def open_window_picker(self):
        if self.window_picker.state() != QProcess.ProcessState.NotRunning:
            return
        if self.settings["source"] == "screen" and (self.shared_region or self.display is None):
            self.update_state(self.state, "Share the monitor containing the game to pick a window.")
            return
        self.picker_session = self.reading_id
        if self.kwin_picker:
            self.window_picker.start("busctl", ["--user", "--timeout=60s", "--json=short", "call",
                                               "org.kde.KWin", "/KWin", "org.kde.KWin", "queryWindowInfo"])
        else:
            self.window_picker.start(self.x11_picker, ["-int"])
            self.window_picker_timeout.start()
        self.update_state(self.state, "Click a game window, or press Esc to cancel.")

    def window_picked(self, code, _status):
        self.window_picker_timeout.stop()
        if not self.capture_active or self.picker_session != self.reading_id:
            self.notify()
            return
        if code:
            self.update_state(self.state, "Window selection cancelled.")
            return
        raw = bytes(self.window_picker.readAllStandardOutput())
        if self.kwin_picker:
            try:
                fields = json.loads(raw)["data"][0]
                info = {key: value["data"] for key, value in fields.items()}
            except (ValueError, KeyError, IndexError, TypeError):
                info = {}
        else:
            match = re.search(rb"Window id:\s+(\d+)", raw)
            info = {"uuid": "x11:" + match[1].decode()} if match else {}
        if not info:
            self.update_state(self.state, "No window selected.")
            return
        if info.get("resourceClass", "").lower() == "ukijiten":
            self.update_state(self.state, "Choose the game window.")
            return
        if self.settings["source"] == "obs":
            if identifier := info.get("uuid"):
                self.overlay_failed = self.overlay_restarted = False
                if self.settings["obs_align"]:
                    self.save(json.dumps({"obs_align": False}))
                self.send("overlay_window", identifier=identifier,
                          source=self.settings["obs_source"] or self.obs_auto_source)
            self.update_state(self.state, "Checking overlay placement…")
            return
        try:
            region = window_scan_area(info, self.display)
        except (ValueError, KeyError, TypeError):
            self.update_state(self.state, "The selected window is outside the shared monitor. Share the monitor containing the game.")
            return
        self.save(json.dumps({"region": region}))
        self.update_state(self.state, "Scan area set to the selected window.")

    def python_path(self):
        if override := os.environ.get("UKIJITEN_OCR_PYTHON"):
            return Path(override).expanduser()
        bundled = ROOT / 'ocr-runtime/python/bin/python'
        if bundled.is_file():
            return bundled
        gsm_data = gsm_directory()
        legacy = gsm_data / "python_venv/bin/python"
        return legacy if legacy.is_file() else Path(sys.executable)

    def worker_environment(self, obs):
        environment = QProcessEnvironment.systemEnvironment()
        if obs:
            environment.insert("UKIJITEN_OBS_PASSWORD", self.settings["obs_password"])
        return environment

    def probe_game(self):
        if self.state != "idle":
            return
        if self.settings["source"] != "obs":
            self.game_detected.emit("")
            if self.obs_sources or self.obs_auto_source:
                self.obs_sources, self.obs_auto_source = [], ""
                self.notify()
        elif self.game_probe.state() == QProcess.ProcessState.NotRunning and self.python_path().is_file():
            self.game_probe_settings = tuple(self.settings[key] for key in OBS_PROBE_FIELDS)
            self.game_probe.setProcessEnvironment(self.worker_environment(True))
            self.game_probe.start(str(self.python_path()), ["-u", str(ROOT / "screen_ocr_worker.py"),
                json.dumps({"settings": self.worker_settings(), "probe_game": True})])
        elif self.game_probe.state() == QProcess.ProcessState.NotRunning and self.settings["obs_source"]:
            self.game_detected.emit("")

    def game_probe_done(self, _code, _status):
        messages = bytes(self.game_probe.readAllStandardOutput()).splitlines()
        if self.state != "idle" or self.settings["source"] != "obs":
            return
        if self.game_probe_settings != tuple(self.settings[key] for key in OBS_PROBE_FIELDS):
            self.probe_game()
            return
        self.obs_sources, self.obs_auto_source = [], ""
        detected = False
        for line in messages:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            self.update_obs_metadata(message)
            detected |= "game_title" in message
        if not detected and self.settings["obs_source"]:
            self.game_detected.emit("")
        self.notify()

    def update_obs_metadata(self, message):
        if "obs_sources" in message:
            self.obs_sources = message["obs_sources"]
            self.obs_auto_source = message["obs_auto_source"]
        if "game_title" in message:
            self.game_detected.emit(message["game_title"])

    def start_worker(self, action):
        screens = QGuiApplication.screens()
        screen = next((s for s in screens if s.name() == self.settings["monitor"]), QGuiApplication.primaryScreen())
        if screen is None:
            self.selecting = False
            self.update_state("idle", "No screen is available.")
            return
        display = screen_bounds(screen)
        bounds = {key: round(value * screen.devicePixelRatio()) for key, value in display.items()}
        obs = self.settings["source"] == "obs"
        if not obs:
            self.game_detected.emit("")
        args = {"settings": self.worker_settings(), "display": display, "capture_bounds": bounds,
                "displays": [screen_bounds(item) for item in screens],
                "display_names": [item.name() for item in screens],
                "display_scales": [item.devicePixelRatio() for item in screens],
                "wayland": self.wayland, "python": str(self.python_path()), "action": action}
        if self.wayland and not obs:
            args["portal_token"] = str(self.config.with_name("screen-ocr-portal-token"))
            args["choose_new_portal_source"] = self.choose_new_portal_source
        self.choose_new_portal_source = False
        self.buffer = b""
        self.display = None
        self.shared_region = False
        self.recognized = ""
        self.paused = False
        self.stats_paused = self.settings["pause_stats"]
        self.scan_epoch = 0
        self.reset_reading()
        self.overlay_failed = False
        self.overlay_restarted = False
        self.update_state("starting", "Preparing screen capture…")
        self.start_timeout.start(130_000 if self.wayland and not obs else 12_000)
        self.process.setProcessEnvironment(self.worker_environment(obs))
        python = str(self.python_path()) if obs else native_capture_python()
        self.process.start(python, ["-u", str(ROOT / "screen_ocr_worker.py"), json.dumps(args)])

    def send(self, action, **values):
        if self.process.state() == QProcess.ProcessState.Running:
            self.process.write(packet({"action": action, **values}))

    def read_worker(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if self.state == "stopping":
                continue
            if message.get("preview_waiting"):
                if self.selecting:
                    self.preview_waiting.emit()
            elif "preview" in message:
                if self.selecting:
                    self.preview_timeout.stop()
                    self.preview.emit(message["preview"])
            elif "result" in message:
                if self.paused or self.popup_open or self.selecting or message.get("epoch", 0) != self.scan_epoch:
                    continue
                self.latest_result = message["result"]
                self.recognized = "\n".join(line["text"] for line in self.latest_result.get("data", []))
                if self.settings["copy_ocr"] and self.recognized:
                    QGuiApplication.clipboard().setText(self.recognized if self.settings["copy_lines"]
                                                       else self.recognized.replace("\n", ""))
                sample = (self.recognized, self.scan_epoch, self.reading_id)
                if self.pending_sample != sample:
                    self.pending_sample = sample
                    self.reading_sample.start(max(450, round(1000 * self.settings["interval"]) + 100)
                                              if self.settings["automatic"] else 320)
                self.publish_overlay_result()
                self.sync_overlay()
                self.notify()
            elif message.get("error"):
                self.start_timeout.stop()
                self.selecting = False
                self.update_state("error", message["error"])
                self.stop_timeout.start(1200)
            else:
                self.update_obs_metadata(message)
                if message.get("stage") == "connecting":
                    self.start_timeout.start(15_000)
                if "display" in message:
                    if self.display != message["display"]:
                        self.release_overlay()
                        self.latest_result = None
                    self.display = message["display"]
                if message.get("state") == "ready":
                    self.start_timeout.stop()
                    self.shared_region = message.get("shared_region", False)
                    if self.shared_region:
                        self.selecting = self.preview_only = False
                    elif self.selecting:
                        self.preview_timeout.start(5000)
                self.update_state(message.get("state", self.state), message.get("status", self.status))
                if message.get("state") == "ready" and self.pick_after_sharing:
                    self.pick_after_sharing = False
                    self.open_window_picker()

    def record_after_popup_check(self, text, epoch, session=None):
        if ((session is None or session == self.reading_id) and epoch == self.scan_epoch
                and not self.popup_open and not self.paused and not self.selecting
                and self.state in ("ready", "running")):
            self.record_recognized_lines(text)

    def commit_reading_sample(self):
        if self.pending_sample:
            self.record_after_popup_check(*self.pending_sample)

    def read_log(self):
        data = bytes(self.process.readAllStandardError())
        if data:
            try:
                with (self.config.parent / "screen-ocr.log").open("ab") as log:
                    log.write(data)
            except OSError:
                pass

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.start_timeout.stop()
            self.selecting = False
            self.update_state("idle", self.process.errorString())

    def finished(self, code, _status):
        self.read_worker()
        self.finish_reading()
        self.stats_paused = self.settings["pause_stats"]
        self.start_timeout.stop()
        self.stop_timeout.stop()
        self.preview_timeout.stop()
        self.selecting = False
        self.preview_only = False
        self.pick_after_sharing = False
        self.shared_region = False
        self.display = None
        self.latest_result = None
        self.release_overlay()
        self.stop_unused_overlay()
        if self.reselecting_source:
            self.reselecting_source = False
            self.state = "idle"
            self.choose_new_portal_source = True
            self.next_action("preview")
            return
        self.update_state("idle", self.status if self.state == "error"
                          else ("Capture stopped." if self.settings["source"] == "obs" else "Screen sharing stopped.")
                          if code == 0 or self.state == "stopping"
                          else "Screen OCR ended unexpectedly. See the screen-ocr.log file.")

    def stop(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.finish_reading()
            self.selecting = False
            self.update_state("stopping", "Stopping capture…" if self.settings["source"] == "obs" else "Stopping screen sharing…")
            self.release_overlay()
            self.stop_unused_overlay()
            self.stop_worker()

    def stop_worker(self):
        self.start_timeout.stop()
        self.preview_timeout.stop()
        self.stop_timeout.start(1200)
        self.process.terminate()

    def capture_start_timed_out(self):
        self.selecting = False
        self.update_state("error", "Screen sharing stalled. Try sharing again.")
        self.stop_worker()

    def kill_stalled_capture(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()

    def preview_timed_out(self):
        if self.selecting:
            if self.preview_only:
                self.selecting = False
                self.update_state("error", "The scan area preview timed out. Try again.")
                self.stop_worker()
                return
            self.finish_selection()
            self.update_state(self.state, "The scan area preview timed out. Try again.")

    # Capture stays usable when the overlay is disabled or unavailable.
    def wants_overlay(self):
        return (self.settings["overlay"] and not self.paused and not self.selecting and self.display is not None
                and self.state == "running" and bool(self.latest_result))

    def sync_overlay(self):
        if self.local_overlay:
            if not self.overlay_started and self.wants_overlay() and self.latest_result.get("data"):
                self.yield_manga_overlay()
                self.overlay_started = True
                self.publish_overlay_result()
                self.notify()
            return
        if self.overlay_started and not self.overlay_tool:
            return
        if self.overlay_timer.isActive() or self.overlay_failed:
            return
        if not self.overlay_tool and (not self.wants_overlay() or not (self.latest_result or {}).get("data")):
            return
        self.overlay_attempts = 0
        self.overlay_timer.start()
        self.connect_overlay()

    def connect_overlay(self):
        if not self.overlay_tool and not self.wants_overlay():
            self.overlay_timer.stop()
            return
        if self.overlay_stopping:
            return
        if socket_available(self.socket_path):
            if (self.overlay_tool and self.overlay_attempts < 20 and self.overlay_process.processId()
                    and (self.config.parent / PENDING_IMPORT).exists()):
                # Open options after the newly imported settings are available.
                self.overlay_attempts += 1
                return
            if self.overlay_tool:
                self.overlay_tool = False
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(0.1)
                    try:
                        client.connect(str(self.socket_path))
                        client.sendall(packet({"type": "yomitan"}))
                        self.yomitan_options_opened = True
                        self.overlay_aux_until = max(self.overlay_aux_until, monotonic() + 8)
                    except OSError:
                        self.overlay_error("Could not open Yomitan options.")
            if not self.overlay_failed and self.wants_overlay() and (self.latest_result or {}).get("data"):
                if self.yield_manga_overlay():
                    return
                if self.overlay_socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                    self.overlay_socket.connectToServer(str(self.socket_path))
                if not self.overlay_started:
                    return self.count_overlay_attempt()
            self.overlay_timer.stop()
            self.overlay_status = ""
            self.notify()
            return
        if not self.overlay_attempts:
            if (self.overlay_process.state() == QProcess.ProcessState.NotRunning
                    and socket_available(self.legacy_socket)):
                return self.overlay_error("Close the standalone overlay to use on-screen Yomitan.")
            try:
                self.launch_overlay()
            except (OSError, RuntimeError) as error:
                return self.overlay_error(str(error))
            self.overlay_status = "Opening Yomitan…"
            self.notify()
        self.count_overlay_attempt()

    def count_overlay_attempt(self):
        self.overlay_attempts += 1
        if self.overlay_attempts >= 120:
            self.overlay_error("Yomitan did not become ready.")

    @staticmethod
    def overlay_appdir():
        bundled = ROOT / 'ocr-runtime/overlay'
        return Path(os.environ.get("UKIJITEN_GSM_APPDIR") or (
            bundled if (bundled / 'gamesentenceminer').is_file() else Path.home() / "gsm-controller-capture/AppDir"))

    def yomitan_resources(self):
        if self.local_overlay:
            return None
        root = self.overlay_appdir() / 'resources/GSM_Overlay'
        return next((folder for folder in root.glob('gsm_overlay-linux-*/resources')
                     if (folder / 'app.asar').is_file() and (folder / 'yomitan/manifest.json').is_file()), None)

    def launch_overlay(self):
        appdir = self.overlay_appdir()
        executable = appdir / "gamesentenceminer"
        if not executable.is_file():
            raise RuntimeError("The Ukijiten overlay runtime could not be found.")
        if self.overlay_process.state() != QProcess.ProcessState.NotRunning:
            return
        self.config.parent.mkdir(parents=True, exist_ok=True)
        environment = QProcessEnvironment.systemEnvironment()
        environment.remove("ELECTRON_RUN_AS_NODE")
        environment.insert("GSM_OVERLAY_CHILD", "1")
        environment.insert("UKIJITEN_OVERLAY_HELPER", "1")
        environment.insert("UKIJITEN_GAMEPAD_JS", str(ROOT / 'overlay_gamepad.js'))
        resources = self.yomitan_resources()
        if resources:
            environment.insert("GSM_OVERLAY_RESOURCES_PATH", str(ROOT / 'overlay_host'))
            environment.insert("UKIJITEN_OVERLAY_RESOURCES", str(resources))
            environment.insert("UKIJITEN_YOMITAN_IMPORT", str(self.config.parent / PENDING_IMPORT))
            profile = with_pending_import(self.config.parent, overlay_profile())
            environment.insert("UKIJITEN_SENTENCE_STOPS", sentence_stops(profile))
        icon = self.config.with_name('ukijiten-overlay.png')
        if application_icon().pixmap(64, 64).save(str(icon)):
            environment.insert('UKIJITEN_OVERLAY_ICON', str(icon))
        environment.insert("APPDIR", str(appdir))
        self.overlay_process.setProcessEnvironment(environment)
        self.overlay_process.setStandardOutputFile(QProcess.nullDevice())
        self.overlay_process.setStandardErrorFile(str(self.config.parent / "screen-ocr-overlay.log"))
        self.overlay_process.start(str(executable), ["--ozone-platform=x11"])

    def begin_overlay(self):
        if not self.wants_overlay():
            self.overlay_socket.abort()
            return
        self.overlay_reply = b""
        self.overlay_socket.write(packet({"type": "start", "display": self.display, **self.overlay_gestures()}))

    def overlay_gestures(self):
        return {key: self.settings[key] for key in OVERLAY_GESTURES}

    def read_overlay(self):
        self.overlay_reply += bytes(self.overlay_socket.readAll())
        while b"\n" in self.overlay_reply:
            line, self.overlay_reply = self.overlay_reply.split(b"\n", 1)
            if not self.overlay_started:
                if line != b"ok":
                    self.overlay_error("The on-screen overlay is busy.")
                    return
                self.overlay_started = True
                self.overlay_timer.stop()
                self.overlay_status = ""
                self.publish_overlay_result()
                self.notify()
            else:
                try:
                    message = json.loads(line)
                    if "mined" in message:
                        self.record_mined_word(message["mined"])
                        continue
                    if "gamepad_cursor" in message:
                        self.gamepad.remember(message["gamepad_cursor"])
                        continue
                    self.set_popup_open(message["popup"])
                except (ValueError, KeyError, TypeError):
                    continue
                self.notify()

    def set_popup_open(self, opened):
        if opened != self.popup_open:
            self.popup_open = opened
            self.scan_epoch += 1
            self.send("yomitan_popup", opened=opened, epoch=self.scan_epoch)
            if not opened and self.passthrough_disabled and self.overlay_started and not self.local_overlay:
                self.overlay_socket.write(packet({"type": "overlay_clear"}))

    def remember_context(self, source, text, offset=-1):
        context = uuid4().hex
        self.overlay_contexts[context] = MiningContext(source, text, offset)
        if len(self.overlay_contexts) > 128:
            self.overlay_contexts.popitem(last=False)
        return context

    def publish_overlay_result(self):
        if self.passthrough_disabled:
            return
        if self.latest_result is not None and self.overlay_started and self.wants_overlay():
            region = self.latest_result.get("navigation_region", FULL_MONITOR)
            source = self.latest_result.get("navigation_source", "")
            scan_area = self.settings["obs_region" if self.settings["source"] == "obs" else "region"]
            scope = json.dumps([self.settings["source"], source, self.game_source, scan_area,
                                None if source else self.settings["monitor"]])
            self.gamepad.set_geometry(scope, region)
            context = self.remember_context(self.game_source, self.recognized)
            if self.local_overlay:
                self.local_overlay.update(self.display, self.latest_result.get("data", []), context)
            else:
                self.overlay_socket.write(packet({**self.latest_result, "miningContext": context}))

    def send_overlay_gamepad(self, message):
        if self.overlay_started:
            if self.local_overlay:
                self.local_overlay.command(message)
            else:
                self.overlay_socket.write(packet({"type": "gamepad_navigation", **message}))

    def record_mined_word(self, event):
        if not isinstance(event, dict) or not isinstance(event.get("context"), str):
            return
        context = self.overlay_contexts.get(event["context"])
        note = event.get("noteId")
        term = event.get("term")
        if not context or type(note) is not int or not 0 < note < 2**53 or not isinstance(term, str):
            return
        term = term.strip()[:300]
        if not term:
            return
        reading = str(event.get("reading") or "").strip()[:300]
        sentence, _ = context.sentence(term, reading)
        self.word_mined.emit(note, context.source, term, reading, sentence[:1500])

    def overlay_disconnected(self):
        self.gamepad.set_session(False)
        if self.overlay_started:
            self.overlay_started = False
            self.set_popup_open(False)
            if not self.overlay_restarted and self.wants_overlay():
                self.overlay_restarted = True
                QTimer.singleShot(500, self, self.sync_overlay)
                self.notify()
            else:
                self.overlay_error("Yomitan overlay disconnected.")

    def overlay_helper_started(self):
        self.overlay_group = self.overlay_process.processId()
        self.overlay_idle_timer.start()

    def overlay_process_finished(self, _code, _status):
        self.kill_overlay_group()
        self.overlay_group = 0
        self.overlay_idle_timer.stop()
        self.overlay_stopping = self.yomitan_options_opened = False
        if self.wants_overlay() and not self.overlay_failed:
            QTimer.singleShot(250, self, self.sync_overlay)

    def overlay_needed(self):
        return (self.overlay_tool or (self.wants_overlay() and not self.overlay_failed) or self.manga_overlay_needed()
                or monotonic() < self.overlay_aux_until)

    def stop_unused_overlay(self):
        if (self.overlay_process.state() != QProcess.ProcessState.Running
                or self.overlay_stopping or self.overlay_needed()):
            return
        if self.yomitan_options_opened:
            if shutil.which("wmctrl") and self.overlay_window_probe.state() == QProcess.ProcessState.NotRunning:
                self.overlay_window_probe.start("wmctrl", ["-lp"])
            return
        self.stop_overlay_helper()

    def overlay_windows_checked(self, code, _status):
        output = bytes(self.overlay_window_probe.readAllStandardOutput()).decode("utf-8", "replace")
        if code or self.overlay_needed():
            return
        pid = str(self.overlay_process.processId())
        for line in output.splitlines():
            fields = line.split(None, 4)
            if len(fields) == 5 and fields[2] == pid and "yomitan" in fields[4].lower():
                return
        self.yomitan_options_opened = False
        self.stop_unused_overlay()

    def stop_overlay_helper(self):
        if self.overlay_process.state() == QProcess.ProcessState.NotRunning or self.overlay_stopping:
            return
        self.overlay_stopping = True
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(0.15)
            try:
                client.connect(str(self.socket_path))
                client.sendall(packet({"type": "quit-helper"}))
            except OSError:
                self.overlay_process.terminate()
        QTimer.singleShot(1800, self, self.kill_stalled_overlay)

    def kill_stalled_overlay(self):
        if self.overlay_stopping:
            self.kill_overlay_group()
            if self.overlay_process.state() != QProcess.ProcessState.NotRunning:
                self.overlay_process.kill()

    def kill_overlay_group(self):
        if self.overlay_group > 0:
            try:
                os.killpg(self.overlay_group, signal.SIGKILL)
            except (OSError, AttributeError):
                pass

    def release_overlay(self):
        self.set_popup_open(False)
        if self.local_overlay and self.overlay_started:
            self.local_overlay.stop()
        self.overlay_started = False
        self.gamepad.set_session(False)
        self.overlay_socket.abort()
        if not self.overlay_tool:
            self.overlay_timer.stop()
        self.overlay_status = ""

    def overlay_error(self, message):
        self.overlay_tool = False
        self.overlay_failed = True
        self.release_overlay()
        self.stop_unused_overlay()
        self.overlay_status = message
        self.notify()

    def finish_reading(self):
        self.count_reading_time(monotonic())
        self.save_reading_time()
        self.reading_until = None
        self.reading_sample.stop()
        self.pending_sample = None
        self.paused = False

    def close(self):
        if self.model_probe.state() != QProcess.ProcessState.NotRunning:
            self.model_probe.kill()
            self.model_probe.waitForFinished(300)
        self.finish_reading()
        self.state = "stopping"
        self.overlay_idle_timer.stop()
        if self.overlay_window_probe.state() != QProcess.ProcessState.NotRunning:
            self.overlay_window_probe.kill()
            self.overlay_window_probe.waitForFinished(200)
        if self.window_picker.state() != QProcess.ProcessState.NotRunning:
            self.window_picker.kill()
            self.window_picker.waitForFinished(200)
        if self.game_probe.state() != QProcess.ProcessState.NotRunning:
            self.game_probe.kill()
            self.game_probe.waitForFinished(200)
        self.overlay_tool = False
        self.release_overlay()
        if self.local_overlay:
            self.local_overlay.stop()
        self.gamepad.close()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(1200):
                self.process.kill()
                self.process.waitForFinished(200)
        if self.overlay_process.state() != QProcess.ProcessState.NotRunning:
            self.stop_overlay_helper()
            if not self.overlay_process.waitForFinished(1000):
                self.overlay_process.terminate()
                if not self.overlay_process.waitForFinished(300):
                    self.kill_stalled_overlay()
                    self.overlay_process.waitForFinished(200)
