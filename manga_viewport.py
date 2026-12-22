"""Find page pixels shared by two manga views after a vertical scroll."""
from collections import deque


class MangaViewportHistory:
    def __init__(self):
        self.regions = ()

    def covered_rows(self, area, region_count, crop):
        import numpy as np

        if len(self.regions) != region_count:
            self.regions = tuple(deque(maxlen=32) for _ in range(region_count))
        previous = self.regions[area]
        width, height = crop.size
        # Keep page contrast and horizontal detail, but leave room for long shares.
        scale = min(1, 192 / width, 640 / height)
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        current = np.asarray(crop.convert('L').resize(size))
        matches = []
        for image in reversed(previous):
            if image.shape == current.shape and (overlap := vertical_overlap(current, image)):
                matches.append((*overlap, image))
                if overlap == (0, size[1], 0):
                    break
        return matches, current

    def remember(self, area, image):
        self.regions[area].append(image)


def line_was_visible(matches, current, crop_size, bounds, padding):
    import cv2
    import math

    width, height = crop_size
    x, y, right, bottom = bounds
    sx, sy = current.shape[1] / width, current.shape[0] / height
    left, top = max(0, int(x * sx)), max(0, int(y * sy))
    right, bottom = min(current.shape[1], math.ceil(right * sx)), min(current.shape[0], math.ceil(bottom * sy))
    sample = current[top:bottom, left:right]
    if not sample.size:
        return False
    for start, end, offset, previous in matches:
        if start + padding * sy > top or bottom > end - padding * sy:
            continue
        for shift in (offset, offset - 1, offset + 1):
            if top + shift < 0 or bottom + shift > current.shape[0]:
                continue
            old = previous[top + shift:bottom + shift, left:right]
            difference = cv2.norm(sample, old, cv2.NORM_L1) / sample.size
            if difference < 15 or difference < 34 and cv2.matchTemplate(
                    old, sample, cv2.TM_CCOEFF_NORMED).item() >= .87:
                return True
    return False


def vertical_overlap(current, previous):
    import cv2

    height, width = current.shape
    if width < 42 or height < 40:
        return None
    # Ignore thin scrollbar/side gutter changes when identifying the offset.
    margin = width // 12
    current = current[:, margin:width - margin]
    previous = previous[:, margin:width - margin]
    if cv2.norm(current, previous, cv2.NORM_L1) / current.size < 1.8:
        return (0, height, 0)

    offsets = set()
    band = min(28, max(14, height // 14))
    for middle in (height // 5, height * 2 // 5, height * 3 // 5, height * 4 // 5, height // 12, height * 11 // 12):
        row = min(height - band, max(0, middle - band // 2))
        template = current[row:row + band]
        if template.std() < 12:
            continue
        similarity = cv2.matchTemplate(previous, template, cv2.TM_CCOEFF_NORMED)
        _, score, _, (_, matched) = cv2.minMaxLoc(similarity)
        if score >= .88:
            offsets.add(matched - row)

    best = (0, 0, 0)
    for offset in offsets:
        start, end = max(0, -offset), min(height, height - offset)
        if end - start < max(28, height // 9):
            continue
        sample = current[start:end]
        old = previous[start + offset:end + offset]
        if sample.std() < 14:
            continue
        # Confirm the entire proposed overlap so repeated panel borders do not establish a match.
        error = cv2.norm(sample, old, cv2.NORM_L1) / sample.size
        if error < 11 and end - start > best[1] - best[0]:
            best = start, end, offset
    return best if best[1] else None
