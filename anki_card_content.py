"""Resolve the media and type-answer markers left in Anki's rendered HTML."""
from dataclasses import replace
import html
import re


PLAY = re.compile(r'\[anki:play:([qa]):(\d+)\]')
SOUND = re.compile(r'\[sound:([^\]\n]+)\]')
TYPE = re.compile(r'\[\[type:([^\]]+)\]\]')


def field_audio(fields, template):
    sounds = []
    for marker in re.findall(r'{{([^{}]+)}}', template):
        field = marker.strip().rsplit(':', 1)[-1]
        if field in fields:
            sounds.extend(SOUND.findall(fields[field]))
    return sounds


def fill_markers(card, fields, templates=()):
    """Keep AV indices on their original side, including FrontSide on the back."""
    tracks = {side: field_audio(fields, template) for side, template in zip('qa', templates)}
    all_files = [name for value in fields.values() for name in SOUND.findall(value)]

    def play(match):
        side, index = match.groups()
        files = tracks.get(side) or (all_files if len(all_files) == 1 else [])
        return '[sound:' + files[int(index)] + ']' if int(index) < len(files) else ''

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
        return (f'<div id="typeans"><div id="typedResponse"></div><div>{expected}</div></div>'
                f'<script>document.getElementById("typedResponse").textContent='
                f'sessionStorage.getItem("{key}")||"";sessionStorage.removeItem("{key}");</script>')

    return replace(card,
                   front=TYPE.sub(lambda m: typed(m, True), PLAY.sub(play, card.front)),
                   back=TYPE.sub(lambda m: typed(m, False), PLAY.sub(play, card.back)))
