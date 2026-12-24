"""Saved lookup layouts with stable pane IDs and rectangular spans."""
import math
import re


def valid_grid(value):
    if not isinstance(value, list) or not value or not isinstance(value[0], list) or not value[0]:
        return False
    width = len(value[0])
    if any(not isinstance(row, list) or len(row) != width for row in value):
        return False
    if len(value) == width == 1:
        return type(value[0][0]) is int and value[0][0] >= 0
    spans = {}
    for r, row in enumerate(value):
        for c, cell in enumerate(row):
            if cell is None:
                continue
            if type(cell) is not int:
                return False
            top, left, bottom, right, count = spans.get(cell, (r, c, r, c, 0))
            spans[cell] = (top, min(left, c), r, max(right, c), count + 1)
    return all(count == (bottom - top + 1) * (right - left + 1) and count < len(value) * width
               for top, left, bottom, right, count in spans.values())


def weights(value, count):
    if (not isinstance(value, list) or len(value) != count or any(
            type(item) not in (int, float) or not math.isfinite(item) or item <= 0 for item in value)):
        return [1 / count] * count
    total = sum(value)
    return [item / total for item in value]


def pane_views(value, grid):
    if not isinstance(value, dict):
        return {}
    slots = {}
    for row, cells in enumerate(grid):
        for column, cell in enumerate(cells):
            if cell is not None and cell >= 0:
                slots.setdefault(str(cell), (row + column, column))
    return unique_views(value, slots)


def unique_views(values, slots):
    kept = {}
    seen = {'dictionary'}
    for key in sorted(slots, key=slots.get):
        view = values.get(key)
        if view == 'manga':
            view = 'capture'
        if isinstance(view, str) and view not in seen and re.fullmatch(r'[a-z][a-z0-9-]{0,39}', view):
            kept[key] = view
            seen.add(view)
    return kept


def slot_views(value):
    if not isinstance(value, dict):
        return {}
    slots = {}
    for position in value:
        if isinstance(position, str) and re.fullmatch(r'[1-9][0-9]{0,8}x[1-9][0-9]{0,8}', position):
            row, column = map(int, position.split('x'))
            slots[position] = (row + column, column)
    return unique_views(value, slots)


def slot_sizes(value, views):
    if not isinstance(value, dict):
        return {}
    return {position: {axis: size for axis, size in sizes.items()
                       if axis in ('column', 'row') and type(size) in (int, float) and 0 < size <= 1}
            for position, sizes in value.items() if position in views and isinstance(sizes, dict)}


def slot_queries(value):
    if not isinstance(value, dict):
        return {}
    return {position: query for position, query in value.items()
            if isinstance(position, str) and re.fullmatch(r'[1-9][0-9]{0,8}x[1-9][0-9]{0,8}', position)
            and isinstance(query, str) and query.strip()}


def pane_groups(value, grid):
    if not isinstance(value, dict) or (len(grid) == 1 and len(grid[0]) == 1):
        return {}
    active = {str(pid) for row in grid for pid in row if pid is not None and pid >= 0}
    return {key: name for key, name in value.items()
            if key in active and isinstance(name, str) and 0 < len(name) <= 80}


def layout_settings(data):
    grid = data.get('lookup_grid')
    if not valid_grid(grid):
        grid = [[0, 1]] if data.get('lookup_split') else [[0]]
    views = pane_views(data.get('lookup_pane_views'), grid)
    remembered = slot_views(data.get('lookup_slot_views'))
    if data.get('lookup_collapsed') is True:
        seen = set()
        for row, cells in enumerate(grid, 1):
            for column, pane in enumerate(cells, 1):
                if pane is None or pane < 0 or pane in seen:
                    continue
                seen.add(pane)
                position = f'{row}x{column}'
                view = views.get(str(pane))
                if view and view != 'dictionary':
                    remembered[position] = view
                else:
                    remembered.pop(position, None)
        grid = [[0]]
        views = {'0': remembered['1x1']} if '1x1' in remembered else {}
    columns, rows = len(grid[0]), len(grid)
    column_weights = data.get('lookup_column_weights')
    if column_weights is None and columns == 2:
        try:
            ratio = max(.15, min(.85, float(data.get('lookup_ratio', .5))))
        except (ValueError, TypeError):
            ratio = .5
        column_weights = [ratio, 1 - ratio]
    return dict(lookup_grid=grid, lookup_pane_views=views, lookup_slot_views=remembered,
                lookup_pane_groups=pane_groups(data.get('lookup_pane_groups'), grid),
                lookup_slot_sizes=slot_sizes(data.get('lookup_slot_sizes'), remembered),
                lookup_slot_queries=slot_queries(data.get('lookup_slot_queries')),
                lookup_column_weights=weights(column_weights, columns),
                lookup_row_weights=weights(data.get('lookup_row_weights'), rows),
                lookup_split=columns * rows > 1)
