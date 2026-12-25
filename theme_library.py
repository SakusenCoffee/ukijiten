"""Visual styles are data, never changes to the user's layout or image preferences."""
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit, unquote

ROOT = Path(__file__).resolve().parent/'themes'
THEMES = {'main': 'Default', 'library': 'Tavern', 'book': 'Book',
          'parchment': 'Parchment', 'evergreen': 'Evergreen', 'midnight': 'Midnight',
          'xp': 'Windows XP'}
MAX_CSS = 1024 * 1024
VIEWS = ('dictionary', 'popup')
PANE_STYLES = {
    # Tint, frame color and width in logical pixels. Tint opacity belongs to the pane.
    'main': ('', '#858ca3', 1),
    'library': ('#221813', '#bf9055', 3),
    'parchment': ('#f1ddba', '#94603d', 2),
    'midnight': ('#131932', '#7888c2', 2),
    'evergreen': ('#0e2420', '#639e89', 2),
    'book': ('#f4e7c8', '#5c281a', 24),
    'xp': ('#ece9d8', '#0054e3', 3),
}


BOOK_ASSETS = {name: ROOT.parent/'assets'/'book'/f'{name}.webp' for name in ('cover', 'binding')}


def frame_preferences(data):
    result = {}
    if isinstance(data, dict):
        if isinstance(data.get('enabled'), bool):
            result['enabled'] = data['enabled']
        if isinstance(data.get('match'), bool):
            result['match'] = data['match']
        if isinstance(data.get('images'), dict):
            images = {}
            for side, item in data['images'].items():
                if side not in ('top','right','bottom','left') or not isinstance(item, dict):
                    continue
                path = item.get('path')
                if isinstance(item.get('asset'), str) and item['asset'] in BOOK_ASSETS:
                    path = str(BOOK_ASSETS[item['asset']])
                if not isinstance(path, str) or not Path(path).is_absolute() or '\0' in path:
                    continue
                if Path(path).suffix.lower() not in ('.png','.jpg','.jpeg','.bmp','.webp','.gif'):
                    continue
                fit = item.get('fit')
                images[side] = dict(path=path, hidden=item.get('hidden') is True,
                                    fit=fit if fit in ('cover','stretch','tile') else 'cover')
                for asset, source in BOOK_ASSETS.items():
                    if path == str(source):
                        images[side] = dict(asset=asset, hidden=images[side]['hidden'], fit=images[side]['fit'])
            result['images'] = images
        if type(data.get('width')) is int:
            result['width'] = max(1, min(128, data['width']))
        widths = data.get('widths')
        if isinstance(widths, list) and len(widths) == 4 and all(type(w) is int for w in widths):
            result['widths'] = [max(1, min(128, w)) for w in widths]
        if isinstance(data.get('glow'), bool):
            result['glow'] = data['glow']
        if type(data.get('glow_intensity')) is int:
            result['glow_intensity'] = max(0, min(100, data['glow_intensity']))
        if data.get('glow_direction') in ('inward', 'outward', 'both'):
            result['glow_direction'] = data['glow_direction']
        if isinstance(data.get('sides'), str) and re.fullmatch('[01]{4}', data['sides']):
            result['sides'] = data['sides']
        for key in ('color', 'tint'):
            if re.fullmatch('#[0-9a-fA-F]{6}', str(data.get(key, ''))):
                result[key] = data[key]
    return result


def controls_css(name):
    if name not in THEMES:
        raise ValueError('Unknown theme.')
    if name == 'main':
        return ''
    return (ROOT/f'{name}.css').read_text(encoding='utf8') + '\n' + (ROOT/'controls.css').read_text(encoding='utf8')


def editor_source(name):
    # Default uses the app stylesheet. Offer its editable palette without
    # duplicating the entire page layout into the editor or lookup popup.
    if name == 'main':
        return (ROOT/'main.css').read_text(encoding='utf8')
    return controls_css(name)


def css_text(text):
    if not isinstance(text, str) or len(text.encode('utf8')) > MAX_CSS:
        raise ValueError('Each CSS editor supports up to 1 MiB.')
    return text


def view_theme(data):
    selected = data.get('selected')
    if selected == 'manga':
        selected = 'main'
    if selected not in THEMES:
        raise ValueError('Unknown view theme.')
    view = {'selected': selected}
    if isinstance(data.get('preset'), str):
        view['preset'] = data['preset']
    if data.get('source') is not None:
        source = css_text(data['source'])
        if source != editor_source(selected):
            view['source'] = source
    return view


def view_css(view, editing=False):
    if 'source' in view:
        return view['source']
    return (editor_source if editing else controls_css)(view['selected'])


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
    views = data.get('views', {})
    if isinstance(views, dict) and views:
        result['views'] = {key: view_theme(views[key]) for key in VIEWS if isinstance(views.get(key), dict)}
    return result


class ThemeLibrary:
    def __init__(self, directory, legacy):
        self.path = directory/'themes.json'
        self.presets = {}
        self.frames = {}
        self.facing_page = None
        self.current = validated({})
        self.active = ''
        self.previous = None
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
            self.current = validated(data['current'])
            self.presets = {name: validated(values) for name, values in data.get('presets', {}).items()}
            frames = data.get('frames')
            if isinstance(frames, dict):
                self.frames = {key: frame_preferences(values) for key, values in frames.items()
                               if key in THEMES or (key.startswith('user/') and key[5:] in self.presets)}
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

    def has_entry_palette(self):
        current = self.current
        if current['enabled'] and current['override']:
            return False
        for key in VIEWS:
            view = current.get('views', {}).get(key, current)
            if 'source' in view:
                if '--ui-entry-headword' in view['source']:
                    return True
            elif view['selected'] != 'main':
                return True
        return False

    def frame(self, scope='main'):
        view = self.current.get('views', {}).get(scope)
        if scope == 'popup' and view is None:
            return self.frame('dictionary')
        theme = (view or self.current)['selected']
        preset = view.get('preset') if view else self.active
        key = 'user/' + preset if preset else theme
        tint, color, width = PANE_STYLES[theme]
        result = dict(key=key, name=preset or THEMES[theme], theme=theme, tint=tint,
                      color=color, width=width, sides='1111', enabled=theme != 'main' or bool(preset),
                      match=True, images={}, glow=False, glow_intensity=50, glow_direction='inward')
        if theme == 'book':
            facing = self.facing_page if scope == 'main' else None
            reverse = facing == 'left'
            result.update(sides='0111', widths=[6, 34, 18, 56] if reverse else [6, 56, 18, 34],
                          match=False, facing=facing,
                          images={('right' if reverse else 'left'): dict(asset='cover', fit='stretch', hidden=False),
                                  ('left' if reverse else 'right'): dict(asset='binding', fit='stretch', hidden=False)})
        result.update(self.frames.get(key, {}))
        images = {}
        for side, image in result['images'].items():
            path = BOOK_ASSETS[image['asset']] if 'asset' in image else Path(image['path'])
            images[side] = dict(image, path=str(path), url=path.as_uri())
        result['images'] = images
        return result

    def appearance(self):
        return {scope: self.frame(scope) for scope in ('main', *VIEWS)}

    def styles(self):
        values = self.current
        enabled = values['enabled']
        replace = enabled and values['override']
        result = {'base': '' if replace else view_css(values),
                  'main': values['main'] if enabled else '', 'popup': values['popup'] if enabled else ''}
        if not replace:
            for key, view in values.get('views', {}).items():
                result['popupBase' if key == 'popup' else key] = view_css(view)
            if 'dictionary' in result and 'popupBase' not in result:
                result['popupBase'] = result['dictionary']
        if not replace and (values['selected'] != 'main' or self.active or values.get('views') or 'main' in self.frames):
            result['appearance'] = self.appearance()
        return result

    def choices(self):
        """Only send the selector metadata to settings, even for large saved themes."""
        current = {'selected': self.current['selected'], 'views': {
            key: {field: view[field] for field in ('selected', 'preset') if field in view}
            for key, view in self.current.get('views', {}).items()}}
        return {'current': current, 'active': self.active, 'presets': list(self.presets), 'themes': THEMES}

    def state(self):
        current = self.current.copy()
        if 'source' not in current:
            current['source'] = editor_source(current['selected'])
        if 'views' in current:
            current['views'] = {key: dict(view, source=view_css(view, editing=True))
                                for key, view in current['views'].items()}
        return {'current': current, 'active': self.active, 'presets': list(self.presets), 'frame': self.frame(),
                'themes': THEMES}

    def change(self, action, payload, *, choices_only=False):
        presets = self.presets.copy()
        frames = self.frames.copy()
        current = self.current.copy()
        active, previous = self.active, self.previous
        name = str(payload.get('name', '')).strip()
        scope = payload.get('scope')
        if action == 'source':
            return {'css': editor_source(name)}
        if action == 'frame':
            key = self.frame()['key']
            if payload.get('key') != key:
                raise ValueError('The active theme changed. Try again.')
            if payload.get('reset'):
                frames[key] = {k: v for k, v in frames.get(key, {}).items() if k == 'tint'}
            else:
                frames[key] = {**frames.get(key, {}), **frame_preferences(payload)}
                if payload.get('resetTint'):
                    frames[key].pop('tint', None)
        elif action in ('save', 'apply'):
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
                if name not in presets:
                    frames['user/' + name] = frame_preferences(self.frame())
                active = name
                presets[name] = current.copy()
        elif action == 'select' and scope in VIEWS:
            views = current.get('views', {}).copy()
            if name == 'follow':
                views.pop(scope, None)
            elif name in THEMES:
                views[scope] = {'selected': name}
            elif name.startswith('user/') and name[5:] in presets:
                preset = presets[name[5:]]
                source = preset.get('views', {}).get(scope, preset)
                css = view_css(source, editing=True)
                if preset['enabled']:
                    extra = preset['popup' if scope == 'popup' else 'main']
                    css = extra if preset['override'] else '\n'.join(filter(None, [css, extra]))
                views[scope] = view_theme(dict(selected=source['selected'], source=css, preset=name[5:]))
            else:
                raise ValueError('Choose an existing theme.')
            if views:
                current['views'] = views
            else:
                current.pop('views', None)
        elif action == 'select' and name in THEMES:
            # Restore the user's extra CSS, keeping the current view choices
            # independent of a change to the main dropdown.
            if previous is not None:
                for key in ('main', 'popup', 'enabled', 'override'):
                    current[key] = previous[key]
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
            frames.pop('user/' + name, None)
            if name == active:
                current = previous if previous is not None else validated({})
                active, previous = '', None
        elif action == 'reset':
            # Rescue a hidden or unreadable editor without losing anyone's work.
            active, previous = '', None
            current.pop('source', None)
            current.pop('views', None)
            current.update(enabled=False, override=False, selected='main')
        else:
            raise ValueError('Choose an existing theme.')
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=self.path.parent, delete=False, encoding='utf8') as stream:
            json.dump({'current': current, 'presets': presets, 'active': active, 'previous': previous, 'frames': frames},
                      stream, ensure_ascii=False, indent=2)
        os.replace(stream.name, self.path)
        self.current, self.presets, self.frames = current, presets, frames
        self.active, self.previous = active, previous
        if action == 'frame':
            return self.appearance()
        return self.choices() if choices_only else self.state()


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
