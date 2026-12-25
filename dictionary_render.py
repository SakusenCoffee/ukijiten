"""Render Yomitan structured definitions with a restricted HTML vocabulary."""
import html
import re
import json
import sys
from lookup_cache import ByteCache
from urllib.parse import parse_qs, urlsplit

_definitions = ByteCache(max_bytes=8 * 1024 * 1024, max_entries=512)
_VERTICAL_ALIGN = ('baseline', 'sub', 'super', 'text-top', 'text-bottom', 'middle', 'top', 'bottom')


def render_definition(glossary):
    cached = _definitions.get(glossary)
    if cached is not None:
        return cached
    parts = json.loads(glossary)
    # A bank of plain glossary strings represents separate senses. Lists inside
    # structured content are adjacent text nodes and must keep their spacing.
    if isinstance(parts, list) and len(parts) > 1 and all(isinstance(p, str) for p in parts):
        output = '<br>'.join(render(p) for p in parts)
    else:
        output = render(parts)
    _definitions.put(glossary, output, sys.getsizeof(glossary) + sys.getsizeof(output))
    return output


def _image_size(node, unit):
    # ZIP entries give display dimensions directly. Yomitan collection exports
    # keep the original pixel dimensions there and move the display size to
    # preferredWidth/Height. Never mix the two pairs, even for a single side.
    if 'preferredWidth' in node or 'preferredHeight' in node:
        width, height = node.get('preferredWidth'), node.get('preferredHeight')
    else:
        width, height = node.get('width'), node.get('height')
    styles = [
        f'{side}:{value}{unit}' for side, value in (('width', width), ('height', height))
        if type(value) in (float, int) and 0 < value <= 8192
    ]
    if not styles and unit == 'em' and node.get('appearance') == 'monochrome':
        styles.append('height:1em')
    return styles


def image_markup(node):
    path = node.get('path')
    if not isinstance(path, str) or not path or len(path) > 1024:
        return ''
    title = str(node.get('title') or node.get('description') or '')
    if title == path:
        title = ''
    unit = 'em' if node.get('sizeUnits') == 'em' else 'px'
    styles = _image_size(node, unit)
    align = node.get('verticalAlign')
    if align in _VERTICAL_ALIGN:
        styles.append(f'vertical-align:{align}')
    rendering = node.get('imageRendering')
    if rendering in ('pixelated', 'crisp-edges'):
        styles.append(f'image-rendering:{rendering}')
    classes = ['dict-image']
    if node.get('appearance') == 'monochrome':
        classes.append('dict-glyph')
    elif node.get('background') is True:
        classes.append('dict-paper')
    # A span inside a link uses the link's action. JS adds image controls elsewhere.
    attrs = ' data-collapsible' if node.get('collapsible', True) and unit != 'em' else ''
    if unit != 'em' and 'dict-glyph' not in classes:
        attrs += ' data-illustration'
    if node.get('collapsible', True) and unit != 'em' and node.get('collapsed'):
        attrs += ' data-folded'
    description = html.escape(str(node.get('description') or ''))
    return (f'<span class="dict-media"{attrs}><img class="{" ".join(classes)}"'
            f' data-member="{html.escape(path, quote=True)}" style="{";".join(styles)}"'
            f' alt="{html.escape(title or "Image", quote=True)}" decoding="async">'
            + (f'<span class="dict-caption">{description}</span>' if description else '') + '</span>')


def link_attrs(href):
    if not isinstance(href, str) or not href or len(href) > 8192:
        return ''
    if href.startswith('?'):
        query = parse_qs(href[1:]).get('query', [''])[0].strip()
        if query:
            return f' data-entry-query="{html.escape(query, quote=True)}"'
    try:
        url = urlsplit(href)
        if url.scheme in ('http', 'https') and url.hostname and url.username is None:
            return f' data-entry-url="{html.escape(href, quote=True)}"'
    except ValueError:
        pass
    return ''


def render(node):
    if isinstance(node, str):
        return html.escape(node).replace('\n', '<br>')
    if isinstance(node, list):
        return ''.join(render(item) for item in node)
    if not isinstance(node, dict):
        return html.escape(str(node))
    if node.get('type') == 'structured-content':
        return render(node.get('content', ''))
    if node.get('type') == 'image' or node.get('tag') == 'img':
        return image_markup(node)
    if node.get('type') in ('audio', 'pronunciation'):
        return '<span class="media">[audio]</span>'
    tag = node.get('tag', 'span')
    if tag not in {'div','span','p','br','b','strong','i','em','ul','ol','li','ruby','rt','rp','table','thead','tbody','tr','td','th','a','sup','sub','small','blockquote'}:
        tag = 'span'
    if tag == 'br':
        return '<br>'
    styles = node.get('style', {})
    safe = []
    if isinstance(styles, dict):
        # A label's spacing may be on a surrounding span. Apply it to the
        # media itself so hiding images also removes the gaps between them.
        child = node.get('content')
        if tag == 'span' and isinstance(child, dict) and child.get('tag') == 'img':
            align = styles.get('verticalAlign')
            if align in _VERTICAL_ALIGN:
                safe.append(f'--dict-image-align:{align}')
            for key, edge in (('marginLeft', 'start'), ('marginRight', 'end')):
                value = styles.get(key)
                if type(value) in (int, float) and 0 <= value <= 8:
                    safe.append(f'--dict-image-{edge}:{value}em')
        for key, val in styles.items():
            if key in {'fontWeight','fontStyle','textDecoration','color','backgroundColor','fontSize','textAlign'} and re.fullmatch(r'[\w#().,%\s-]{1,60}', str(val)):
                css_key = re.sub(r'([A-Z])', lambda m: '-' + m[1].lower(), key)
                safe.append(f'{css_key}:{val}')
    attrs = ' style="' + ';'.join(safe) + '"' if safe else ''
    data=node.get('data',{})
    if isinstance(data,dict) and any('example' in str(key).lower() or 'example' in str(value).lower() for key,value in data.items()):attrs+=' class="example-sentence"'
    if tag == 'a':
        link = link_attrs(node.get('href'))
        if not link:
            tag = 'span'
        attrs += link
    return f'<{tag}{attrs}>' + render(node.get('content', '')) + f'</{tag}>'


