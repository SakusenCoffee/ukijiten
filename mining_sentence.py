"""Keep a mined note tied to the sentence under the OCR cursor."""

from typing import NamedTuple


DEFAULT_STOPS = '。！？.!?．…︒︕︖︙'


def sentence_stops(profile):
    parsing = (profile or {}).get('sentenceParsing') or {}
    mode = parsing.get('terminationCharacterMode', 'custom')
    if mode not in ('custom', 'custom-no-newlines'):
        return ''
    if not isinstance(parsing.get('terminationCharacters'), list):
        return DEFAULT_STOPS
    chars = (item['character1'] for item in parsing['terminationCharacters']
             if isinstance(item, dict) and item.get('enabled') and not item.get('character2')
             and isinstance(item.get('character1'), str) and len(item['character1']) == 1
             and item['character1'].isprintable())
    return ''.join(dict.fromkeys(chars))[:512]


class MiningContext(NamedTuple):
    source: str
    text: str
    offset: int = -1

    def sentence(self, term, reading='', stops=DEFAULT_STOPS):
        """Use the actual glyph offset when available, even for a repeated word."""
        text = self.text
        offset = self.offset
        if not 0 <= offset < len(text):
            offset = text.find(term) if term else -1
            if offset < 0 and reading:
                offset = text.find(reading)
            if offset < 0:
                # A dictionary headword may differ from its inflected surface.
                # Don't substitute a whole unrelated paragraph.
                return term, 0
        boundary = stops + '\r\n'
        start = offset
        while start and text[start-1] not in boundary:
            start -= 1
        while start < offset and text[start].isspace():
            start += 1
        end = offset + next((len(t) for t in (term, reading) if t and text.startswith(t, offset)), 1)
        while end < len(text) and text[end] not in boundary:
            end += 1
        while end < len(text) and text[end] in stops:
            end += 1
        return text[start:end].rstrip(), offset - start
