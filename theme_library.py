"""Visual styles are data, never changes to the user's layout or image preferences."""
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parent/'themes'
THEMES = {'main': 'Main', 'library': 'Tavern', 'manga': 'Manga',
          'parchment': 'Parchment', 'evergreen': 'Evergreen', 'midnight': 'Midnight'}
SAMPLES = {'focus': 'Focus rings', 'ink': 'Ink underlines', 'frost': 'Frosted images',
           'rounded': 'Round controls'}
MAX_CSS = 1024 * 1024


def controls_css(name):
    if name not in THEMES:
        raise ValueError('Unknown theme.')
    if name == 'main':
        return ''
    return (ROOT/f'{name}.css').read_text(encoding='utf8') + '\n' + (ROOT/'controls.css').read_text(encoding='utf8')


def editor_source(name):
    # Main uses the app stylesheet. Offer its editable palette without
    # duplicating the entire page layout into the editor or lookup popup.
    if name == 'main':
        return (ROOT/'main.css').read_text(encoding='utf8')
    return controls_css(name)


def css_text(text):
    if not isinstance(text, str) or len(text.encode('utf8')) > MAX_CSS:
        raise ValueError('Each CSS editor supports up to 1 MiB.')
    return text


def validated(data):
    if not isinstance(data, dict):
        raise ValueError('Invalid theme.')
    result = {
        'selected': data.get('selected') if data.get('selected') in THEMES else 'main',
        'enabled': bool(data.get('enabled', False)),
        'override': bool(data.get('override', False)),
        'main': css_text(data.get('main', '')),
        'popup': css_text(data.get('popup', ''))
    }
    if data.get('source') is not None:
        result['source'] = css_text(data['source'])
    return result


class ThemeLibrary:
    def __init__(self, directory, legacy):
        self.path = directory/'themes.json'
        self.presets = {}
        self.current = validated({})
        self.active = ''
        self.previous = None
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
            self.current = validated(data['current'])
            self.presets = {name: validated(values) for name, values in data.get('presets', {}).items()}
            if data.get('active') in self.presets:
                self.active = data['active']
                self.previous = validated(data.get('previous') or {})
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            # Keep an existing hand-written style.css effective on first launch.
            try:
                css = legacy.read_text(encoding='utf8')
                self.current = validated({'main': css, 'enabled': bool(css.strip())})
            except (ValueError, OSError):
                pass

    def styles(self):
        values = self.current
        enabled = values['enabled']
        base = values['source'] if 'source' in values else controls_css(values['selected'])
        return {'base': '' if enabled and values['override'] else base,
                'main': values['main'] if enabled else '', 'popup': values['popup'] if enabled else ''}

    def state(self):
        current = self.current.copy()
        if 'source' not in current:
            current['source'] = editor_source(current['selected'])
        return {'current': current, 'active': self.active, 'presets': list(self.presets),
                'themes': THEMES, 'samples': SAMPLES}

    def change(self, action, payload):
        presets = self.presets.copy()
        current = self.current.copy()
        active, previous = self.active, self.previous
        name = str(payload.get('name', '')).strip()
        if action == 'source':
            return {'css': editor_source(name)}
        if action == 'sample':
            if name not in SAMPLES:
                raise ValueError('Unknown CSS sample.')
            return {'css': (ROOT/'presets'/f'{name}.css').read_text(encoding='utf8')}
        if action in ('save', 'apply'):
            current = validated(payload['values'])
            if current.get('source') == editor_source(current['selected']):
                current.pop('source', None)
            if action == 'save':
                if not name or len(name) > 80:
                    raise ValueError('Choose a theme name of up to 80 characters.')
                if name.casefold() in {title.casefold() for title in THEMES.values()} and name not in presets:
                    raise ValueError('Choose a name other than a built-in theme.')
                if not active:
                    previous = self.current.copy()
                active = name
                presets[name] = current.copy()
        elif action == 'select' and name in THEMES:
            # A saved theme owns its own extra styles. Restore the user's
            # previous layers on returning to the built-in themes.
            if previous is not None:
                current = previous.copy()
            active, previous = '', None
            current.update(selected=name)
            current.pop('source', None)
        elif action == 'load' and name in presets:
            if not active:
                previous = current
            active = name
            current = presets[name].copy()
        elif action == 'remove' and name in presets:
            del presets[name]
            if name == active:
                current = previous if previous is not None else validated({})
                active, previous = '', None
        elif action == 'reset':
            # Rescue a hidden or unreadable editor without losing anyone's work.
            active, previous = '', None
            current.pop('source', None)
            current.update(enabled=False, override=False, selected='main')
        else:
            raise ValueError('Choose an existing theme.')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=self.path.parent, delete=False, encoding='utf8') as stream:
            json.dump({'current': current, 'presets': presets, 'active': active, 'previous': previous},
                      stream, ensure_ascii=False, indent=2)
        os.replace(stream.name, self.path)
        self.current, self.presets = current, presets
        self.active, self.previous = active, previous
        return self.state()


def avatar_style(properties):
    """Translate a small set of computed CSS variables into temporary native paint values."""
    output = {}
    for prop, key, low, high in (
            ('opacity', 'avatar_image_opacity', 0, 100), ('blur', 'avatar_image_blur', 0, 40),
            ('radius', 'avatar_corner_radius', 0, 500), ('x', 'avatar_offset_x', -100, 100),
            ('y', 'avatar_offset_y', -100, 100), ('background-opacity', 'avatar_background_opacity', 0, 100)):
        raw = properties.get(prop, '')
        if not isinstance(raw, str) or not re.fullmatch(r'-?(?:\d+\.?\d*|\.\d+)(?:px|%)?', raw):
            continue
        number = float(raw.rstrip('px%'))
        if 'opacity' in prop and number <= 1 and not raw.endswith('%'):
            number *= 100
        output[key] = round(min(high, max(low, number)))
    color = properties.get('background-color', '')
    if isinstance(color, str) and re.fullmatch(r'#[a-fA-F0-9]{6}', color):
        output['avatar_background_color'] = color
    if properties.get('fit') in ('cover', 'contain'):
        output['avatar_fill_pane'] = properties['fit'] == 'cover'
    for axis in ('x', 'y'):
        value = properties.get('mirror-' + axis)
        if value in ('1', '0', 'true', 'false'):
            output['avatar_mirror_' + axis] = value in ('1', 'true')
    image = properties.get('image', '')
    if isinstance(image, str) and image:
        parsed = urlsplit(image)
        path = Path(unquote(parsed.path))
        if (parsed.scheme in ('', 'file') and not parsed.netloc and path.is_absolute()
                and path.suffix.lower() in ('.png', '.jpeg', '.jpg', '.gif', '.webp', '.bmp') and path.is_file()):
            output['avatar'] = str(path)
    return output
