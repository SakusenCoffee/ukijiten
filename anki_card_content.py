"""Resolve the media and type-answer markers left in Anki's rendered HTML."""
from dataclasses import replace
import html
import re


PLAY = re.compile(r'\[anki:play:([qa]):(\d+)\]')
SOUND = re.compile(r'\[sound:([^\]\n]+)\]')
TYPE = re.compile(r'\[\[type:([^\]]+)\]\]')


# Use text nodes throughout. Typed answers belong to the card's private
# session, and never need to cross the dictionary bridge. Keep graphemes
# together and bound the comparison work for long cloze fields.
COMPARE_TYPED = r"""
function compareTypedAnswer(key) {
    const answer = document.getElementById('typedResponse');
    const correction = document.getElementById('typedCorrection');
    const input = (sessionStorage.getItem(key) || '').trim().normalize();
    sessionStorage.removeItem(key);
    const expected = correction.textContent.normalize();
    if (!input) return;
    if (input === expected) {
        answer.className = 'typeGood';
        answer.textContent = input;
        correction.remove();
        return;
    }
    const part = value => typeof Intl.Segmenter === 'function'
        ? Array.from(new Intl.Segmenter().segment(value), s => s.segment) : Array.from(value);
    const a = part(input), b = part(expected);
    const width = b.length + 1, length = (a.length + 1) * width;
    const matches = length <= 65536 ? new Uint16Array(length) : null;
    if (matches) {
        for (let i = a.length - 1; i >= 0; --i) {
            for (let j = b.length - 1; j >= 0; --j) {
                const p = i * width + j;
                matches[p] = a[i] === b[j] ? matches[p + width + 1] + 1 :
                    Math.max(matches[p + width], matches[p + 1]);
            }
        }
    }
    const mark = (node, text, name) => {
        if (node.lastChild?.className !== name) {
            const span = document.createElement('span');
            span.className = name;
            node.append(span);
        }
        node.lastChild.append(text);
    };
    correction.replaceChildren();
    if (!matches) {
        mark(answer, input, 'typeBad');
        mark(correction, expected, 'typeMissed');
    } else {
        let i = 0, j = 0;
        while (i < a.length || j < b.length) {
            const p = i * width + j;
            if (a[i] === b[j]) {
                mark(answer, a[i++], 'typeGood');
                mark(correction, b[j++], 'typeGood');
            } else if (j === b.length || (i < a.length && matches[p + width] >= matches[p + 1])) {
                mark(answer, a[i++], 'typeBad');
            } else {
                mark(correction, b[j++], 'typeMissed');
            }
        }
    }
    answer.after(document.createElement('br'), '↓', document.createElement('br'));
}
"""


def fill_markers(card, fields):
    """Turn a typed field into an input and its matching correction."""
    key = 'ukiAnswer' + str(int(card.id))

    def typed(match, question):
        spec = match[1]
        field = spec.split(':')[-1]
        target = fields.get(field) or ''
        if spec.startswith('cloze:'):
            values = re.findall(r'{{c' + str(card.ordinal + 1) + r'::(.*?)}}', target, re.S)
            target = ', '.join(value.split('::', 1)[0] for value in values)
        if not target:
            return ''
        if question:
            return (f'<input id="typeans" aria-label="Type the answer" autocomplete="off" '
                    f'spellcheck="false" oninput="sessionStorage.setItem(\'{key}\',this.value)">'
                    f'<script>sessionStorage.removeItem("{key}");</script>')
        expected = html.escape(html.unescape(re.sub(r'<[^>]*>', '', SOUND.sub('', target)))).strip()
        return (f'<code id="typeans"><span id="typedResponse"></span>'
                f'<span id="typedCorrection">{expected}</span></code>'
                f'<script>compareTypedAnswer("{key}")</script>')

    return replace(card,
                   front=TYPE.sub(lambda m: typed(m, True), card.front),
                   back=TYPE.sub(lambda m: typed(m, False), card.back))
