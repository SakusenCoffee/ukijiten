"""Recognize Japanese text in a disposable worker using local OCR models."""
import base64
import contextlib
import hashlib
import io
import json
import math
import re
import sys
from time import monotonic
import unicodedata
from uuid import uuid4

OCR_MODELS = {"meiki": "MeikiOCR", "screenai": "ScreenAI", "vision": "Local vision model"}
OCR_SCRIPTS = {"auto": "", "ja": "[ぁ-ゖァ-ヺ一-鿿]", "zh": "[一-鿿]", "ko": "[가-힣ㄱ-ㅎ]",
               "latin": "[A-Za-zÀ-ɏ]", "cyrillic": "[Ѐ-ӿ]", "arabic": "[؀-ۿ]", "devanagari": "[ऀ-ॿ]"}
OCR_DEFAULTS = {
    "vision_provider": "ollama", "vision_url": "http://127.0.0.1:11434", "vision_model": "",
    "ocr_preprocess": "off", "ocr_script": "auto",
    "ocr_model": "meiki", "ocr_two_pass": False, "ocr_stability_model": "meiki",
    "ocr_stability_seconds": 0.35, "ocr_crop_second_pass": True, "ocr_scan_scale": 100,
}


def normalize_boxes(lines, frame_size, offset, scale=(1, 1)):
    width, height = frame_size
    left, top = offset
    for line in lines:
        for item in [line, *line.get("words", [])]:
            normalized = {}
            for key, value in item.get("bounding_rect", {}).items():
                origin, length, factor = (left, width, scale[0]) if key.startswith("x") else (top, height, scale[1])
                normalized[key] = max(0.0, min(1.0, (float(value) / factor + origin) / length))
            item["bounding_rect"] = normalized
        # Some models return only a line. The Yomitan renderer needs at least
        # one source box to subdivide. Keep it independent for scene projection.
        if not line.get("words") and line.get("text"):
            line["words"] = [{"text": line["text"], "bounding_rect": line["bounding_rect"].copy()}]
    return lines


def is_zero_artifact(line):
    text = "".join(unicodedata.normalize("NFKC", line["text"]).split())
    return re.fullmatch(r"[0O][=二ー―−-]*", text) is not None


def is_advance_marker(pixels, box):
    import cv2
    import numpy as np

    left, right = (round(box[key]) for key in ("x1", "x3"))
    top, bottom = (round(box[key]) for key in ("y1", "y3"))
    glyph = pixels[max(0, top):bottom, max(0, left):right]
    if min(glyph.shape) < 6:
        return False
    for mask in (glyph >= 210, glyph <= 45):
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            _, _, width, height = cv2.boundingRect(contour)
            if not (6 <= width <= height * 2 and 6 <= height <= width * 2):
                continue
            if not 0.38 <= cv2.contourArea(contour) / (width * height) <= 0.62:
                continue
            triangle = cv2.approxPolyDP(contour, 0.06 * cv2.arcLength(contour, True), True).reshape(-1, 2)
            if len(triangle) != 3:
                continue
            base_a, base_b, tip = sorted(triangle, key=lambda point: point[0])
            if (abs(base_a[0] - base_b[0]) <= width * 0.16 and
                    min(base_a[1], base_b[1]) + height * 0.2 < tip[1] < max(base_a[1], base_b[1]) - height * 0.2 and
                    tip[0] - max(base_a[0], base_b[0]) >= width * 0.7):
                return True
    return False


def strip_advance_marker(line, pixels):
    words = line.get("words") or []
    if not words:
        return line
    last = words[-1]
    text = line["text"].rstrip()
    if len(last["text"]) != 1 or not text.endswith(last["text"]):
        return line
    if not is_advance_marker(pixels, last["bounding_rect"]):
        return line
    if len(words) == 1:
        return None
    box = line["bounding_rect"].copy()
    for key in ("x2", "x3"):
        box[key] = words[-2]["bounding_rect"][key]
    return {**line, "text": text[:-1].rstrip(), "bounding_rect": box, "words": words[:-1]}


def same_overlay(before, after, frame_size, *, stabilizing=False):
    if before is None or len(before) != len(after):
        return False
    width, height = frame_size
    for old, new in zip(before, after):
        old_items = [old, *old.get("words", [])]
        new_items = [new, *new.get("words", [])]
        if len(old_items) != len(new_items):
            return False
        for first, second in zip(old_items, new_items):
            if first["text"] != second["text"]:
                return False
            a, b = first["bounding_rect"], second["bounding_rect"]
            # A noisy first pass can still be stable enough to recognize. Once
            # displayed, move the hit boxes even when only their position changed.
            if not stabilizing:
                if any(abs(a[key] - b[key]) * scale >= .5 for key, scale in
                       (("x1", width), ("x3", width), ("y1", height), ("y3", height))):
                    return False
                continue
            tolerance = max(2, (a["y3"] - a["y1"]) * height * 0.20)
            shift_x = abs((a["x1"] + a["x3"]) - (b["x1"] + b["x3"])) * width / 2
            resize_x = abs((a["x3"] - a["x1"]) - (b["x3"] - b["x1"])) * width
            shift_y = max(abs(a[key] - b[key]) for key in ("y1", "y3")) * height
            if shift_x > tolerance or shift_y > tolerance or resize_x > 2 * tolerance:
                return False
    return True


def cropped_exclusions(regions, frame_size, crop):
    width, height = frame_size
    left, top, right, bottom = crop
    for x, y, w, h in regions:
        x1, y1 = max(left, int(x * width)), max(top, int(y * height))
        x2, y2 = min(right, math.ceil((x + w) * width)), min(bottom, math.ceil((y + h) * height))
        if x1 < x2 and y1 < y2:
            yield x1 - left, y1 - top, x2 - left, y2 - top


def frame_crop(size, region):
    width, height = size
    x, y, w, h = region
    left, top = int(x * width), int(y * height)
    return (left, top, min(width, max(left + 1, math.ceil((x + w) * width))),
            min(height, max(top + 1, math.ceil((y + h) * height))))


def omit_excluded_words(line, masks):
    def inside_mask(item):
        box = item["bounding_rect"]
        return any(box["x1"] < right and left < box["x3"] and box["y1"] < bottom and top < box["y3"]
                   for left, top, right, bottom in masks)

    words = line.get("words") or []
    if not words:
        return None if inside_mask(line) else line
    kept = [word for word in words if not inside_mask(word)]
    if len(kept) == len(words):
        return line
    if not kept:
        return None
    x1, y1, x3, y3 = (fn(word["bounding_rect"][key] for word in kept)
                      for key, fn in (("x1", min), ("y1", min), ("x3", max), ("y3", max)))
    box = dict(zip(("x1", "y1", "x2", "y2", "x3", "y3", "x4", "y4"), (x1, y1, x3, y1, x3, y3, x1, y3)))
    return {**line, "text": "".join(word["text"] for word in kept), "words": kept, "bounding_rect": box}


def rectangle(x1, y1, x2, y2):
    return dict(x1=x1, y1=y1, x2=x2, y2=y1, x3=x2, y3=y2, x4=x1, y4=y2)


def meiki_lines(results, minimum):
    for row in results:
        text = row["text"]
        if not row["chars"] or not re.search(r"[ぁ-ゖァ-ヺ一-鿿]", text):
            continue
        xs, ys, ends_x, ends_y = zip(*(char["bbox"] for char in row["chars"]))
        left, top, right, bottom = min(xs), min(ys), max(ends_x), max(ends_y)
        if min(right - left, bottom - top) <= minimum:
            continue
        words = [{"text": item["char"], "bounding_rect": rectangle(*item["bbox"])}
                 for item in row["chars"]]
        yield {"text": text, "bounding_rect": rectangle(left, top, right, bottom), "words": words}


def load_meiki():
    try:
        from meikiocr import ocr
        from huggingface_hub import constants, try_to_load_from_cache
    except ImportError as error:
        raise RuntimeError("Install the optional OCR packages from requirements-ocr.txt.") from error

    # A new worker should not make network requests for each cached weight file.
    # Only this single-threaded inference process imports the model.
    files = [(ocr.DET_MODEL_REPO, ocr.DET_MODEL_NAME), (ocr.REC_MODEL_REPO, ocr.REC_MODEL_NAME),
             (ocr.REC_MODEL_REPO, ocr.VREC_MODEL_NAME)]
    offline = constants.HF_HUB_OFFLINE
    try:
        if all(isinstance(try_to_load_from_cache(repo, name), str) for repo, name in files):
            constants.HF_HUB_OFFLINE = True
        return ocr.MeikiOCR()
    finally:
        constants.HF_HUB_OFFLINE = offline


def ocr_engine(model):
    if model == "meiki":
        return load_meiki()
    try:
        from GameSentenceMiner.owocr.owocr.ocr import ScreenAIOCR
    except ImportError as error:
        raise RuntimeError("ScreenAI needs a compatible GameSentenceMiner OCR runtime. Try MeikiOCR.") from error
    engine = ScreenAIOCR()
    if not engine.available:
        raise RuntimeError(f"{OCR_MODELS[model]} could not load. Check your OCR runtime.")
    return engine


def second_pass_crop(lines, image_size):
    width, height = image_size
    boxes = [line["bounding_rect"] for line in lines]
    xs = [box[f"x{i}"] * width for box in boxes for i in range(1, 5)]
    ys = [box[f"y{i}"] * height for box in boxes for i in range(1, 5)]
    padding = max(8, math.ceil(max(abs(box["y3"] - box["y1"]) for box in boxes) * height / 3))
    return (max(0, math.floor(min(xs)) - padding), max(0, math.floor(min(ys)) - padding),
            min(width, math.ceil(max(xs)) + padding), min(height, math.ceil(max(ys)) + padding))


def screenai_reading_order(lines):
    metrics = []
    for line in lines:
        box = line["bounding_rect"]
        width = abs(box["x3"] - box["x1"])
        height = abs(box["y3"] - box["y1"])
        if len(line["text"]) > 1 and height > width:
            return lines
        metrics.append(((box["y1"] + box["y3"]) / 2, box["x1"], height, line))
    rows = []
    for entry in sorted(metrics, key=lambda item: item[0]):
        if not rows or abs(entry[0] - rows[-1][0][0]) > max(entry[2], rows[-1][0][2]) * 0.5:
            rows.append([])
        rows[-1].append(entry)
    return [entry[3] for row in rows for entry in sorted(row, key=lambda item: item[1])]


class ScreenRecognition:
    def __init__(self):
        self.engines = {}
        self.options = OCR_DEFAULTS
        self.key = None
        self.reset()

    def reset(self):
        self.known_frames = []
        self.previous_lines = None
        self.stable_lines = None
        self.candidate = None

    def recognize(self, model, image, furigana, frame_size, origin, masks, scale=100, crop=None):
        import numpy as np
        from PIL import Image

        if model != "vision" and model not in self.engines:
            self.engines[model] = ocr_engine(model)
        left, top = origin
        if crop:
            image = image.crop(crop)
            left += crop[0]
            top += crop[1]
            masks = [(x1 - crop[0], y1 - crop[1], x2 - crop[0], y2 - crop[1]) for x1,y1,x2,y2 in masks]
        if scale < 100:
            size = tuple(max(1, round(length * scale / 100)) for length in image.size)
            image_scale = tuple(scaled / original for scaled, original in zip(size, image.size))
            masks = [(x1 * image_scale[0], y1 * image_scale[1], x2 * image_scale[0], y2 * image_scale[1])
                     for x1,y1,x2,y2 in masks]
            image = image.resize(size, Image.Resampling.LANCZOS)
        else:
            image_scale = (1, 1)
        minimum = round(furigana * image_scale[1])
        if model == "vision":
            from vision_ocr import recognize
            found = recognize(image, self.options, minimum)
        elif model == "meiki":
            detected = self.engines[model].run_ocr(np.asarray(image), punct_conf_factor=0.2)
            found = meiki_lines(detected, minimum)
        else:
            result = self.engines[model](image, furigana_filter_sensitivity=minimum, return_coords=True)
            if not result[0]:
                raise RuntimeError(result[1])
            found = result[2] or []
        pixels = np.asarray(image.convert("L"))
        lines = []
        script = OCR_SCRIPTS[self.options["ocr_script"]]
        for line in found:
            if script and not re.search(script, line["text"]):
                continue
            line = omit_excluded_words(line, masks) if masks else line
            if line:
                line = strip_advance_marker(line, pixels)
            if line and not is_zero_artifact(line):
                lines.append(line)
        if model == "screenai":
            lines = screenai_reading_order(lines)
        return normalize_boxes(lines, frame_size, (left, top), image_scale)

    def scan(self, image, region_origin, frame_size, masks, command):
        import numpy as np

        options = OCR_DEFAULTS | {key: command[key] for key in OCR_DEFAULTS if key in command}
        self.options = options
        force = command["force"]
        manual = command.get("manual", False)
        scan_image = image.copy() if masks else image
        for mask in masks:
            scan_image.paste((0, 0, 0), mask)
        fingerprint = np.asarray(scan_image.convert("L").resize(
            (min(image.width, 480), min(image.height, 270))), dtype=np.int16)
        key = (frame_size, region_origin, image.size, masks, command["furigana"], tuple(options.items()))
        if key != self.key or force:
            self.reset()
            self.key = key
        if not force and self.candidate is None:
            threshold = max(3, fingerprint.size * 0.00015)
            if any(np.count_nonzero(np.abs(fingerprint - frame) >= 8) < threshold for frame in self.known_frames):
                return {"unchanged": True}

        if options["ocr_preprocess"] != "off":
            from PIL import ImageFilter, ImageOps
            scan_image = scan_image.convert("L")
            if options["ocr_preprocess"] == "sharp":
                scan_image = ImageOps.autocontrast(scan_image).filter(ImageFilter.UnsharpMask())
            scan_image = scan_image.convert("RGB")
            for mask in masks:
                scan_image.paste((0, 0, 0), mask)
        model = options["ocr_model"]
        scale = options["ocr_scan_scale"]
        furigana = command["furigana"]
        if options["ocr_two_pass"] and not manual:
            # An exact repeat while waiting for stability already has first-pass
            # boxes. A changed image must still pass recognition before we commit.
            if self.candidate is not None and command.get("same_frame"):
                first = self.candidate[0]
            else:
                first = self.recognize(options["ocr_stability_model"], scan_image, furigana,
                                       image.size, (0, 0), masks, scale=scale)
            if not force and same_overlay(self.stable_lines, first, image.size):
                self.candidate = None
                self.known_frames = [*self.known_frames[-1:], fingerprint]
                return {"unchanged": True}
            if first:
                now = monotonic()
                if self.candidate is None or not same_overlay(self.candidate[0], first, image.size, stabilizing=True):
                    self.candidate = (first, now)
                    return {"pending": True}
                if now - self.candidate[1] < options["ocr_stability_seconds"]:
                    return {"pending": True}
                crop = second_pass_crop(first, image.size) if options["ocr_crop_second_pass"] else None
                lines = self.recognize(model, scan_image, furigana, frame_size, region_origin, masks, crop=crop)
                if not lines and crop:
                    lines = self.recognize(model, scan_image, furigana, frame_size, region_origin, masks)
            else:
                lines = []
            self.stable_lines = first
        else:
            lines = self.recognize(model, scan_image, furigana, frame_size, region_origin, masks, scale=scale)
            self.stable_lines = None
        self.candidate = None

        if not force and same_overlay(self.previous_lines, lines, frame_size):
            self.known_frames = [*self.known_frames[-1:], fingerprint]
            return {"unchanged": True}
        self.previous_lines = lines
        self.known_frames = [fingerprint]
        if not lines:
            return {"type": "overlay_clear"}
        response = {"type": "word_coordinates", "data": lines, "line_id": uuid4().hex, "is_final": True}
        if command["overlay"]:
            image.thumbnail((1920, 1920))
            capture = io.BytesIO()
            image.save(capture, format="JPEG", quality=90)
            response["screenshot"] = base64.b64encode(capture.getvalue()).decode("ascii")
        return response


def main():
    output = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        from PIL import Image
        from manga_viewport import MangaViewportHistory

        scanner = ScreenRecognition()
        viewport = None
        viewport_key = None
        print('{"ready":true}', file=output, flush=True)
        for raw in sys.stdin:
            try:
                command = json.loads(raw)
                with Image.open(io.BytesIO(base64.b64decode(command["image"]))) as frame:
                    if regions := command.get("regions"):
                        key = (command.get("viewport"), frame.size)
                        if key != viewport_key:
                            viewport_key = key
                            viewport = MangaViewportHistory()
                        response = scan_manga_areas(scanner, frame, regions, viewport)
                        print(json.dumps(response, ensure_ascii=False), file=output, flush=True)
                        continue
                    width, height = command.get("uncropped_size", frame.size)
                    left, top, right, bottom = frame_crop((width, height), command["region"])
                    if "uncropped_size" in command:
                        if frame.size != (right - left, bottom - top):
                            raise ValueError("Scan area changed during capture.")
                        image = frame.convert("RGB")
                    else:
                        image = frame.crop((left, top, right, bottom)).convert("RGB")
                masks = tuple(cropped_exclusions(command.get("exclusions", []), (width, height), (left, top, right, bottom)))
                response = scanner.scan(image, (left, top), (width, height), masks, command)
                if command.get("manga_image"):
                    response["page_digest"] = manga_image_digest(image)
            except Exception as error:
                response = {"error": str(error)}
            print(json.dumps(response, ensure_ascii=False), file=output, flush=True)


def manga_image_digest(image):
    pixels = image.convert("L").resize((192, 192))
    return hashlib.sha256(pixels.tobytes()).hexdigest()


def scan_manga_areas(scanner, frame, regions, viewport):
    from manga_viewport import line_was_visible

    width, height = frame.size
    lines = []
    stat_lines = []
    for area, (x, y, w, h) in enumerate(regions):
        left, top = int(x * width), int(y * height)
        right, bottom = min(width, math.ceil((x + w) * width)), min(height, math.ceil((y + h) * height))
        if right <= left or bottom <= top:
            continue
        crop = frame.crop((left, top, right, bottom)).convert("RGB")
        covered, snapshot = viewport.covered_rows(area, len(regions), crop)
        found = scanner.recognize("meiki", crop, 0, frame.size, (left, top), ())
        viewport.remember(area, snapshot)
        for line in found:
            box = line["bounding_rect"]
            start = min(box[f"y{i}"] for i in range(1, 5)) * height - top
            end = max(box[f"y{i}"] for i in range(1, 5)) * height - top
            line_left = min(box[f"x{i}"] for i in range(1, 5)) * width - left
            line_right = max(box[f"x{i}"] for i in range(1, 5)) * width - left
            padding = max(3, (end - start) * .08)
            if start >= padding and end <= crop.height - padding and not line_was_visible(
                    covered, snapshot, crop.size, (line_left, start, line_right, end), padding):
                stat_lines.append(len(lines))
            lines.append(line)
    frame = frame.convert("RGB")
    frame.thumbnail((1920, 1920))
    preview = io.BytesIO()
    frame.save(preview, format="JPEG", quality=90)
    return {"data": lines, "stat_lines": stat_lines, "frame_size": [width, height],
            "screenshot": base64.b64encode(preview.getvalue()).decode("ascii")}


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.platform.startswith("linux"):
        import ctypes
        import os
        import signal

        parent = int(sys.argv[1])
        libc = ctypes.CDLL(None)
        # Stop even if a stalled capture worker has to be killed during inference.
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0 or os.getppid() != parent:
            sys.exit(1)
    main()
