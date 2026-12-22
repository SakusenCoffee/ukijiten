"""Keep overlapping Manga OCR scans from recording the same characters twice."""
from collections import OrderedDict
from difflib import SequenceMatcher
from itertools import islice, pairwise

from reading_stats import japanese_characters


class MangaReadingHistory:
    def __init__(self):
        self.lines = OrderedDict()
        self.joins = OrderedDict()

    def remember(self, lines):
        for line in lines:
            self.lines[line] = None
            self.lines.move_to_end(line)
        for first, second in pairwise(lines):
            key = first + second
            if len(key) >= 8:
                self.joins[key] = None
                self.joins.move_to_end(key)
        while len(self.lines) > 4096:
            self.lines.popitem(last=False)
        while len(self.joins) > 2048:
            self.joins.popitem(last=False)

    def new_text(self, text):
        lines = [(raw, japanese_characters(raw)) for raw in text.splitlines()]
        lines = [(raw, key) for raw, key in lines if key]
        exact = set()
        fresh = []
        for raw, key in lines:
            if key in exact or key in self.lines or key in self.joins:
                continue
            exact.add(key)
            unread = self.unread(key)
            if unread:
                fresh.append(raw if unread == key else unread)
        self.remember([key for _, key in lines])
        return '\n'.join(fresh)

    def unread(self, line):
        if len(line) < 4:
            return line

        # A clipped bubble can be a substring of a line from anywhere in the share.
        if any(line in previous for previous in self.lines):
            return ''

        best = (0, 0)
        for previous in islice(reversed(self.lines), 512):
            if len(previous) < 4:
                continue
            if len(line) >= 8 and abs(len(previous) - len(line)) <= 2:
                # Skip the more expensive comparison when the strings share no nearby anchors.
                middle = len(line) // 2
                if (line[:3] in previous or line[middle:middle + 3] in previous or line[-3:] in previous):
                    if SequenceMatcher(None, line, previous, autojunk=False).ratio() >= .88:
                        # A clean extension has new text even when its edit distance is small.
                        if previous not in line:
                            return ''
            start = line.find(previous)
            if start >= 0 and (len(previous) * 2 >= len(line) or len(previous) >= 8 and
                               (start == 0 or start + len(previous) == len(line))):
                match = (start, start + len(previous))
            else:
                match = self.edge_overlap(line, previous)
            if match[1] - match[0] > best[1] - best[0]:
                best = match
        start, end = best
        return line if start == end else '\n'.join(part for part in (line[:start], line[end:]) if part)

    @staticmethod
    def edge_overlap(line, previous):
        shortest = min(len(line), len(previous))
        # An edge clipped by scrolling may share only part of either OCR line.
        minimum = max(5, min(9, (shortest * 2 + 2) // 3))
        for size in range(shortest - 1, minimum - 1, -1):
            if line.startswith(previous[-size:]):
                return (0, size)
            if line.endswith(previous[:size]):
                return (len(line) - size, len(line))
        return (0, 0)
