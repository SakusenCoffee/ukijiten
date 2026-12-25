"""Validation and migration of the saved toolbar."""
import re

NAVBAR_DIVIDERS = tuple(f'navbar-divider-{number}' for number in range(1, 6))
NAVBAR_TITLE = 'dictionary-home'
NAVBAR_SEARCH = 'navbar-search'
DEFAULT_NAVBAR_LAYOUT = {
    'left': (NAVBAR_TITLE, 'reading-stats-button', 'translation-button', 'screen-ocr-button', 'anki-button'),
    'right': ('pin', 'pane-stay-visible', 'navbar-hide', 'avatar-toggle', 'rotate-panes', 'swap',
              'avatar-position', 'toolbar-tools-toggle', 'lookup-split', 'lookup-add-row',
              'lookup-close-extras', NAVBAR_DIVIDERS[0], 'dictionaries', 'settings'),
    'disabled': (*NAVBAR_DIVIDERS[1:], NAVBAR_SEARCH),
}
NAVBAR_ACTIONS = {
    NAVBAR_TITLE: 'Dictionary search',
    'reading-stats-button': 'Profile',
    'translation-button': 'Translation',
    'screen-ocr-button': 'Screen OCR',
    'anki-button': 'UkiAnki',
    'manga-ocr-button': 'Screen tab',
    'pin': 'Toggle keep above',
    'pane-stay-visible': 'Toggle dictionary fade',
    'navbar-hide': 'Toggle navbar fade',
    'avatar-toggle': 'Toggle side pane',
    'rotate-panes': 'Rotate pane layout',
    'swap': 'Swap sides',
    'avatar-position': 'Toggle avatar position',
    'toolbar-tools-toggle': 'More tools',
    'lookup-split': 'Split pane right',
    'lookup-add-row': 'Split pane down',
    'lookup-close-extras': 'Close extra panes',
    'dictionaries': 'Dictionaries',
    'settings': 'Settings',
}


def highlight_settings(style):
    result = {}
    if style.get('ignore_color') is True:
        result['ignore_color'] = True
    if isinstance(style.get('highlight'), bool):
        result['highlight'] = style['highlight']
    if style.get('highlight_style') in ('full', 'border', 'bottom'):
        result['highlight_style'] = style['highlight_style']
    return result


def navbar_styles(value, layout):
    """Only labels can be reassigned. Images on native controls are decoration."""
    designs = value.get('designs')
    mounted = set(layout['left'] + layout['right'])
    result = {}
    for key, style in (designs.items() if isinstance(designs, dict) else ()):
        if key not in mounted and key not in layout['disabled']:
            continue
        if key in layout['icons'] or not isinstance(style, dict):
            continue
        clean = {flag: True for flag in ('mirror', 'flipped') if style.get(flag) is True}
        clean.update(highlight_settings(style))
        variant = style.get('variant')
        if type(variant) is int and 0 < variant <= 6:
            clean['variant'] = variant
        image = style.get('image')
        if isinstance(image, str) and image in layout['icons']:
            clean['image'] = image
        if key.startswith('navbar-label-'):
            action = style.get('action')
            if isinstance(action, str) and (action in NAVBAR_ACTIONS or action == 'command'):
                clean['action'] = action
        if (key == 'toolbar-tools-toggle' or key.startswith('navbar-more-')
                or clean.get('action') == 'toolbar-tools-toggle') and style.get('direction') == 'right':
            clean['direction'] = 'right'
        if clean:
            result[key] = clean
    return result


def navbar_palette(raw):
    raw = raw if isinstance(raw, dict) else {}
    divisions = raw.get('divisions')
    if type(divisions) is not int or not 1 <= divisions <= 4:
        divisions = 1
    bands = []
    if isinstance(raw.get('bands'), list):
        for band in raw['bands']:
            if not isinstance(band, list) or len(band) != 3:
                continue
            start, end, color = band
            if (type(start) in (int, float) and type(end) in (int, float)
                    and 0 <= start < end <= 1 and (not bands or start >= bands[-1][1])
                    and isinstance(color, str) and re.fullmatch('#[a-fA-F0-9]{6}', color)):
                bands.append([start, end, color])
    # Older palettes had a single switch for the entire strip.
    ranges = raw.get('blends', [[0, 1]] if raw.get('blend') is True else [])
    blends = []
    for pair in ranges if isinstance(ranges, list) else ():
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        start, end = pair
        if (type(start) in (int, float) and type(end) in (int, float)
                and 0 <= start < end <= 1 and (not blends or start >= blends[-1][1])):
            blends.append([start, end])
    palette = {'divisions': divisions, 'blends': blends, 'bands': bands}
    # Pixel widths of the reference strip and the two fixed groups at its ends.
    span = raw.get('strip_widths')
    if ((bands or blends) and isinstance(span, list) and len(span) == 3
            and all(type(n) in (int, float) and 0 <= n <= 100000 for n in span)
            and span[1] + span[2] < span[0]):
        palette['strip_widths'] = span
    color = raw.get('highlight_color')
    if isinstance(color, str) and re.fullmatch('#[a-fA-F0-9]{6}', color):
        palette['highlight_color'] = color
    if raw.get('highlight_style') in ('border', 'full', 'bottom'):
        palette['highlight_style'] = raw['highlight_style']
    return palette


def navbar_color_history(raw):
    """Keep only previous palettes and the overrides cleared by a bulk style edit."""
    history = []
    if not isinstance(raw, list):
        return history
    for step in raw[-60:]:
        if not isinstance(step, dict) or not isinstance(step.get('palette'), dict):
            continue
        item = {'palette': navbar_palette(step['palette'])}
        if isinstance(step.get('styles'), dict):
            item['styles'] = {key: style for key, style in step['styles'].items()
                              if isinstance(key, str) and re.fullmatch('[a-z0-9-]+', key)
                              and style in ('full', 'border', 'bottom')}
        history.append(item)
    return history


def menu_owners(value, layout):
    owners = value.get('menu_owners')
    main = 'toolbar-tools-toggle'
    if not isinstance(owners, dict):
        # Carry over only the original tools from the stock menu. Previous
        # layouts did not record whether a neighbour was deliberately hidden.
        owners = {}
        right = layout['right']
        if main in right and layout['designs'].get(main, {}).get('direction') != 'right':
            defaults = DEFAULT_NAVBAR_LAYOUT['right']
            stock_tools = defaults[:defaults.index(main)]
            for key in reversed(right[:right.index(main)]):
                if key not in stock_tools or key in layout.get('positions', {}):
                    break
                owners[key] = main

    def is_menu(key):
        style = layout['icons'].get(key) or layout['designs'].get(key, {})
        return key == main or key.startswith('navbar-more-') or style.get('action') == main

    return {key: owners[key] for side in ('left', 'right') for key in layout[side]
            if owners.get(key) in layout[side] and is_menu(owners[key])
            and not is_menu(key) and not key.startswith('navbar-divider-')}


def navbar_layout(value):
    value = value if isinstance(value, dict) else {}
    available = {button for buttons in DEFAULT_NAVBAR_LAYOUT.values() for button in buttons}
    for side in ('left', 'right'):
        if isinstance(value.get(side), list):
            available.update(key for key in value[side] if isinstance(key, str)
                             and re.fullmatch(r'navbar-(?:more|divider)-[1-9][0-9]*', key))
    saved_labels = value.get('labels')
    labels = {}
    if isinstance(saved_labels, dict):
        for key, label in saved_labels.items():
            if (key == NAVBAR_TITLE or re.fullmatch(r'navbar-label-[1-9][0-9]*', key)) and isinstance(label, str):
                if label := label.strip():
                    labels[key] = label
    available.update(labels)
    icons = {}
    saved_icons = value.get('icons')
    if isinstance(saved_icons, dict):
        for key, icon in saved_icons.items():
            if not re.fullmatch(r'navbar-icon-[0-9a-f]{32}', key) or not isinstance(icon, dict):
                continue
            filename = icon.get('file')
            if not isinstance(filename, str) or not re.fullmatch(r'[0-9a-f]{32}\.png', filename):
                continue
            action = icon.get('action')
            mirrored = bool(icon.get('mirror'))
            right = value.get('right')
            was_flipped = mirrored and isinstance(right, list) and key in right
            icons[key] = {'file': filename, 'action': action if isinstance(action, str) and (action in NAVBAR_ACTIONS or action == 'command') else '',
                          'mirror': mirrored, 'flipped': bool(icon.get('flipped', was_flipped))}
            icons[key].update(highlight_settings(icon))
            if action == 'toolbar-tools-toggle' and icon.get('direction') == 'right':
                icons[key]['direction'] = 'right'
    available.update(icons)
    layout = {side: [] for side in DEFAULT_NAVBAR_LAYOUT}
    for side, buttons in layout.items():
        saved = value.get(side)
        saved = saved if isinstance(saved, list) else []
        if side == 'left' and isinstance(value.get('middle'), list):
            saved = [*saved, *value['middle']]
        for button in saved:
            if side == 'disabled' and isinstance(button, str) and (button.startswith('navbar-label-') or button in icons):
                continue
            if isinstance(button, str) and button in available:
                buttons.append(button)
                available.remove(button)
    layout['labels'] = {key: label for key, label in labels.items() if key == NAVBAR_TITLE or key not in available}
    layout['icons'] = icons
    icon_order = value.get('icon_order')
    icon_order = icon_order if isinstance(icon_order, list) else []
    layout['icon_order'] = list(dict.fromkeys([key for key in icon_order if isinstance(key, str) and key in icons] + list(icons)))
    for side, defaults in DEFAULT_NAVBAR_LAYOUT.items():
        layout[side].extend(button for button in defaults if button in available)
    if NAVBAR_TITLE in available:
        layout['left'].remove(NAVBAR_TITLE)
        layout['left'].insert(0, NAVBAR_TITLE)
    coordinates = value.get('positions')
    if isinstance(coordinates, dict):
        mounted = set(layout['left'] + layout['right'])
        layout['positions'] = {key: round(x, 6) for key, x in coordinates.items()
                               if key in mounted and type(x) in (int, float) and 0 <= x <= 1}
    layout['designs'] = navbar_styles(value, layout)
    layout['menu_owners'] = menu_owners(value, layout)
    layout['palette'] = navbar_palette(value.get('palette'))
    if NAVBAR_DIVIDERS[0] in available:
        # Preserve the old separator's placement when upgrading a saved toolbar.
        right = layout['right']
        right.remove(NAVBAR_DIVIDERS[0])
        if 'dictionaries' in right:
            index = right.index('dictionaries')
            if (index and right[index - 1] in ('lookup-add-row', 'lookup-close-extras')
                    and 'toolbar-tools-toggle' not in right[index + 1:]):
                right.insert(index, NAVBAR_DIVIDERS[0])
                return layout
        layout['disabled'].append(NAVBAR_DIVIDERS[0])
    return layout
