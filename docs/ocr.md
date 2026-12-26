# OCR setup and troubleshooting

## Choose a capture source

| Task | Source | Additional requirements |
| --- | --- | --- |
| Read an area of an X11 desktop | Game → desktop capture | GStreamer with `ximagesrc` and a compositor for transparent overlays |
| Read an area of a Wayland monitor | Game → screen share | A working ScreenCast portal, PipeWire and GStreamer with `pipewiresrc` |
| Capture a running game through OBS | Game → OBS | OBS WebSocket server on the same computer |
| Read one or all displays | Screen → display name or All displays | X11 capture or a Wayland ScreenCast portal with monitor sharing |
| Read an existing browser session | Screen → Existing browser window | Window sharing through the ScreenCast portal, PipeWire and GStreamer |
| Read a complete page from its image URL | Screen → Image link or clipboard | An accessible HTTP or HTTPS image |
| Paste or drop an image | Dictionary search | Tesseract and Japanese horizontal and vertical language data |

### Scan without recording reading stats

Use the play/pause button next to **Stats**, or choose **Pause stat collection** under **Game**, before or during capture. OCR, the lookup overlay and **Scanned text** still work. Ukijiten stops adding characters, reading time and lines to reading history for both OBS and desktop capture. This choice stays in effect across restarts. Choose **Resume stat collection** to count new text again. Scans from the paused period stay excluded.

### Python environments

Install the [core application and OCR environment](../README.md#screen-ocr). The UI and inference workers are separate processes. To use an existing OCR environment, point `UKIJITEN_OCR_PYTHON` at its Python executable before launching the application. Otherwise Ukijiten checks `ocr-runtime/python/bin/python`, a compatible legacy installation and finally the Python running the app.

The standard OCR environment provides **MeikiOCR**. The first scan needs access to the model files on Hugging Face or a populated local cache. **ScreenAI** is an optional alternative requiring an existing compatible GameSentenceMiner OCR runtime. It is separate from the standard install.

### Native capture dependencies

Install PyGObject, Pillow, GStreamer 1.0, GStreamer base and video introspection bindings, and the capture plugins for your desktop through your distribution's package manager. On Wayland, install the desktop portal backend for your compositor. For X11 window selection and automatic matching, make `xwininfo` and `wmctrl` available. KDE Plasma window selection uses KWin and `busctl`.

The capture worker uses Python with access to system GStreamer bindings. If the application runs in a virtual environment without those bindings, it tries the system Python. To select another interpreter, set `UKIJITEN_CAPTURE_PYTHON`.

Check the native capture interpreter and plugins with the following commands. Use the interpreter that will run the capture worker.

```sh
/usr/bin/python3 -c 'import gi, PIL; gi.require_version("Gst", "1.0"); gi.require_version("GstVideo", "1.0"); from gi.repository import Gst, GstVideo, Gio'
gst-inspect-1.0 videoconvert videorate appsink
gst-inspect-1.0 pipewiresrc  # Screen share and shared browser windows
gst-inspect-1.0 ximagesrc    # X11 desktop capture
```

### Paste a screenshot

Copy an image and press **Ctrl+V** (**⌘V** on macOS), right-click a search box and choose **Paste**, or drop the image onto the dictionary. A single scan searches the recognized text. You can leave continuous capture off.

An empty dictionary search box gets the result first. If several are empty, the selected one takes priority. When all are filled, pasting in a dictionary replaces just that search. Pasting from another view opens a dictionary to its right. A failed scan leaves the layout and searches unchanged.

Use `tesseract --list-langs` to check for `jpn` and `jpn_vert`. Pasted images go through a one-shot Tesseract process. A clipboard image in Screen uses this same path. A direct image URL uses the OCR model and releases the worker once the scan finishes.

## Game capture

Use **Change game** to search the library by title or alias, sort by recent activity, title, characters or reading time, or add a game. The details button opens game information without switching. Selecting a game finishes recording the previous game’s activity first. A manual pause stays in effect.

1. Open **Screen OCR → Game**. In **Game profile**, select **Change game**. Choose a cover to return to the capture controls, **Auto detect** to follow a window or OBS source, or **Unassigned** to record without a game.
2. For desktop capture, select the monitor containing the game and grant screen sharing when prompted. For OBS, enable the OBS WebSocket server, enter its port and password, and choose the input that contains the game. The default port is `4455`.
3. Use **Draw area…** to include the dialogue box. Exclude menus and animated UI where practical.
4. Start capture. Check **Scanned text** for the recognized lines. Adjust **Scan scale** and **Ignore small text** if small kana disappear.
5. Enable the overlay to look up the recognized text. For the built-in overlay, hold **Shift** while pointing at a character. You can also select text in **Scanned text** and choose **Look up selection**.

**Auto** checks for changed frames at the selected scan interval. Two-pass recognition waits for stable text before the final scan. The stability model, delay and second-pass crop are configurable. For a slowly animated dialogue box, try a slightly longer stability delay. For static text, one pass has lower latency.

**Pause** suspends scanning and releases the inference process while keeping the capture session available. **Stop capture** closes the session. Moving to another page in Ukijiten leaves an active capture running.

### Game OCR models

Choose **MeikiOCR** for Japanese or **ScreenAI** with a compatible runtime. For a local model server choose **Local vision model**, then select Ollama, LM Studio or a local OpenAI-compatible server. Enter the server address and click **Load models** or type the model ID. Use the Ollama root URL or the compatible API base ending in `/v1`. The list may include text-only models.

The server receives a PNG of the scan area for each recognition request. Only local HTTP loopback addresses are accepted. Use a trusted server and a local model. The model must accept images and return JSON with a `lines` array. Each item needs `text` and a `box` of left, top, right and bottom coordinates from 0 to 1000. Accuracy and placement depend on the model. Server memory and unloading are managed separately from the built-in OCR worker.

**Advanced OCR** includes text-speed presets for the scan interval, grayscale or contrast and sharpening, a script filter for detected lines, the similarity threshold for duplicate reading lines and optional clipboard output. Changing the filter cannot add languages to a model. **Scan now** runs one pass with the main model during capture.

Click **Hold to disable** to switch to **Toggle to disable**. The button beside it records the shortcut. Hold temporarily disables lookups. Toggle disables them until the next press. Both keep OCR running. The built-in shortcut listener requires read access to the corresponding Linux input device.

### When OCR works but lookups are missing

Frame capture and overlay placement are separate. The game can produce a valid picture in OBS even when the desktop does not expose the window's location.

- Prefer the game input itself over a scene containing several sources. Check that the game and the selected OBS source show the same image.
- Choose **Match game window…** when available. Select the visible game window, including a Gamescope window if it contains the game. Repeat after changing resolution, moving to another display or switching fullscreen mode if placement is off.
- Use **Match monitor** only when the OBS picture occupies that entire monitor. Black bars, cropped sources, scene transforms and mixed display scaling affect coordinates.
- If the game prevents other windows appearing above it, try borderless windowed mode. For a nested compositor, Ukijiten needs access to the desktop containing the visible game surface.
- Pure Wayland sessions may restrict global modifier detection, absolute placement and click-through. X11 and XWayland depend on the window manager and compositor. **Scanned text** remains usable if the desktop cannot place an overlay.

### Overlay selection

With the standard install Ukijiten uses its own dictionary popup, imported ZIPs and **UkiYomi**. This mode does not require a second browser. An existing compatible Yomitan helper provides the external overlay and its own gesture settings. The helper is a separate installation. Use **Yomitan options** in that mode to manage the extension.

To use your browser's Anki fields, open **Dictionaries → Audio & UkiAnki → Load settings file…** and select the Yomitan settings export. The compatible helper applies the import to its active profile. Check the deck and fields under **Yomitan options → Anki**. See [UkiAnki settings](audio.md) for the import scope.

For a note containing just the sentence around the selected word, use `{sentence}` or the `{cloze-prefix}`, `{cloze-body}` and `{cloze-suffix}` fields. The helper follows the profile's enabled punctuation when it separates OCR sentences. The full scan stays visible in **Scanned text**.

To select a particular implementation for a session, start the app with one of these commands.

```sh
UKIJITEN_LOOKUP_OVERLAY=local .venv/bin/python ukijiten.py
UKIJITEN_LOOKUP_OVERLAY=yomitan .venv/bin/python ukijiten.py
```

Without an override the app checks for a compatible local helper or running overlay socket at startup. An existing helper AppDir can be specified with `UKIJITEN_GSM_APPDIR`. It must implement the expected overlay socket protocol. A standalone Yomitan browser extension does not provide this socket.

## Controller and keyboard

Choose **Gamepad → Input device**. The Linux input backend uses `evdev` and requires read access to the selected input device. If it is missing, check the desktop session's device permissions and reconnect the controller. Ukijiten does not need to run as root.

| Action | Keyboard default | Controller default |
| --- | --- | --- |
| Activate overlay controls | Hold F8 | Hold LB / L1 |
| Move left, right, up, down | A, D, W, S | D-pad |
| Look up current word | Space | A / Cross |
| Move the pointer freely | — | Left stick, switchable to right |

Click any binding and hold the keys or buttons together. Release all inputs, review the combination and click the checkmark. Cancel to keep the previous binding. Activation and lookup support hold and toggle modes.

**Outline scanned words** is on by default. The outlines appear only while overlay controls are active. Click the color square to change them or uncheck the box to keep just the cursor. Normal mouse scanning remains available. With Ukijiten's built-in overlay, hold **Shift** over a character. With the Yomitan helper, use your configured scan input.

The D-pad and keyboard move by word. The left and right sticks move freely. Under **Cursor**, choose **DualSense touchpad** to select the nearest word by touching the corresponding spot on the pad. This requires a controller with a matching touchpad device that Ukijiten can read.

Click the cursor preview to choose a ring, dot, crosshair or arrow, or use **Choose image…** for a custom pointer. Resize it from 8 to 72 pixels. Ukijiten stores a small copy of the custom image with the input settings.

Movement normally hides the lookup. **Auto-hide** keeps it open until the chosen time expires or another lookup replaces it. Automatic lookup opens the selected word as you move and takes precedence over manual lookup and the timer. The last position is saved relative to the scan area. Game controls apply only to an active, unpaused overlay. The Screen scan shortcut is separate.

## Screen and manga

Choose a display by name or select **All displays**, then click **Share screen…**. On Wayland, approve the same full displays in the system picker. If the picker supports only one monitor or omits the positions of identical displays, choose a single monitor. A manual scan reads each selected display once. **Auto scan** cycles through them with a single MeikiOCR worker. The interactive lookup overlay follows the pointer between displays.

Whole-display capture can see every visible window. Keep the Ukijiten transcript outside the capture area to avoid rescanning it. Desktop scans do not add to reading statistics. Choose **Stop sharing** to end capture.

For an existing browser session, choose **Share browser window…**, select the window, then **Draw scan areas…**. The app sees the visible pixels. When available, **Align overlay…** links a shared window to the display coordinates of the browser.

The reader compares overlapping scans and tracks full-image digests to limit duplicate counts when scrolling. Recognition errors and changes in scale or cropping can still change the detected text. Use a full image URL or the original clipboard image for the most consistent page identity.

## Native capture test

Install Xvfb, `xvfb-run`, the X11 GStreamer plugin and Noto Sans CJK JP. After the model files are cached, run this from the project directory.

```sh
QT_QPA_PLATFORM=xcb UKIJITEN_OCR_PYTHON="$PWD/ocr-runtime/python/bin/python" \
  xvfb-run -a -s "-screen 0 1280x720x24" .venv/bin/python tests/smoke_screen_capture.py
```

The test creates a private X11 display with Japanese text. It checks two-pass OCR, coordinates after cropping, pause and resume, model process cleanup, preview, manual scanning and shutdown. It does not require an OBS password or access to the current desktop.
