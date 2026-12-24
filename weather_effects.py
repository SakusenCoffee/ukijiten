"""Procedural decorations for the dictionary. All coordinates are logical pixels."""
from math import cos, pi, sin
from random import Random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)


def _sprite(width, height, draw):
    # Only small, reusable pieces are rasterized. A large window does not
    # need a second full-size buffer or an image per particle.
    result = QPixmap(width * 2, height * 2)
    result.setDevicePixelRatio(2)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        draw(painter)
    finally:
        painter.end()
    return result


def _snowflake(p, radius):
    p.translate(9, 9)
    glow = QRadialGradient(0, 0, radius * 1.6)
    glow.setColorAt(0, QColor('#deefff'))
    glow.setColorAt(.43, QColor('#ade7f3ff'))
    glow.setColorAt(.70, QColor('#546a9bc8'))
    glow.setColorAt(1, QColor('#00356493'))
    p.setBrush(glow)
    p.drawEllipse(QPointF(), radius*1.6, radius*1.6)
    if radius < 4:
        p.setBrush(QColor('#e0ffffff'))
        p.drawEllipse(QPointF(), radius*.64, radius*.64)
    else:
        p.rotate(12)
        p.setPen(QPen(QColor('#f9fdff'), .95, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for _ in range(6):
            p.drawLine(QPointF(), QPointF(0, -radius))
            for sign in (-1, 1):
                p.drawLine(QPointF(0, -radius*.52), QPointF(sign*1.45, -radius*.76))
            p.rotate(60)


def _petal(p, scale=1):
    # The cleft at the tip distinguishes cherry petals from leaves.
    p.scale(scale, scale)
    p.translate(5, 6)
    petal = QPainterPath(QPointF(0, 5))
    petal.cubicTo(-4.7, 1.2, -3.9, -4.9, -1, -5)
    petal.lineTo(0, -3.5)
    petal.lineTo(1, -5)
    petal.cubicTo(4.5, -3.9, 4.2, 1.8, 0, 5)
    gradient = QLinearGradient(-1, -5, 1, 5)
    gradient.setColorAt(0, QColor('#fff1f4'))
    gradient.setColorAt(.5, QColor('#ffc6d8'))
    gradient.setColorAt(1, QColor('#ee759b'))
    p.fillPath(petal, gradient)


def _drift(p, petal, w, h, t):
    # One petal occasionally tumbles closer, with quiet gaps between passes.
    cycle, elapsed = divmod(t + .28, 15)
    phase = cycle * 2.4
    age = elapsed / (3.55 + .25*cos(phase))
    if not 0 < age < 1:
        return
    u = age*age*(3-2*age)
    x = w*(.66+.19*cos(phase)-.35*age+.045*sin(11*age+phase))
    y = h*(-.02+.62*age+.58*age*age+.016*sin(16*age+phase))
    scale = min(1, w/600, h/600)*(.16+.84*u)
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setOpacity(p.opacity() * min(.84, 6*age, 10*(1-age)))
    p.translate(x, y)
    p.rotate(phase*40+age*190+43*sin(phase+age*7))
    p.scale(scale*(.62+.38*sin(phase+age*13)), scale)
    p.drawPixmap(-30, -36, petal)
    p.restore()


def _raindrop(p, length):
    head = QPointF(1.5, length+1)
    tail = QPointF(1.5 + length*.23, 1)
    trail = QLinearGradient(tail, head)
    trail.setColorAt(0, QColor('#00476f9e'))
    trail.setColorAt(.52, QColor('#9476a9d1'))
    trail.setColorAt(1, QColor('#e7f3ff'))
    p.setPen(QPen(trail, .7 + length/49))
    p.drawLine(tail, head)


def _strike_paths(w, h, seed):
    """One descending channel, sometimes with one or two shorter offshoots."""
    rand = Random(seed)
    hit_y = rand.uniform(.31, .97)*h
    start_y = hit_y*rand.uniform(.08, .57)
    origin = rand.random()
    if origin < .25:
        # A flash can come in at an angle from either side.
        edge = rand.choice((0, w))
        start = QPointF(edge, start_y)
        dx = min(w*.4, hit_y-start_y)*rand.uniform(.38, .95)
        hit = QPointF(abs(edge-dx), hit_y)
    else:
        if origin < .5:
            start_y = 0
        hit = QPointF(rand.uniform(.09,.91)*w, hit_y)
        dx = min(w*.37, hit_y-start_y)*rand.uniform(-.58, .58)
        start = QPointF(max(w*.04, min(w*.96, hit.x()+dx)), start_y)

    def channel(a, b, steps):
        # Uneven subdivisions keep long oblique runs among the fine kinks.
        points = [a, b]
        for _ in range(steps):
            result = [a]
            for first, last in zip(points, points[1:]):
                delta = last-first
                bend = QPointF(-delta.y(), delta.x()) * rand.uniform(-.21, .21)
                result.extend((first + delta*rand.uniform(.29,.71) + bend, last))
            points = result
        path = QPainterPath(a)
        for point in points[1:]:
            path.lineTo(point)
        return path, points

    main, points = channel(start, hit, 6)
    paths = [main]
    delta = hit-start
    normal = QPointF(-delta.y(), delta.x())
    side = rand.choice((-1, 1))
    for i in range(rand.choices((0, 1, 2), (6, 3, 1))[0]):
        fork = points[rand.randint(12, 27) + 13*i]
        tip = fork + delta*rand.uniform(.09, .30) + normal*(side*rand.uniform(.1, .23))
        tip.setY(min(tip.y(), hit.y() - .05*delta.y()))
        paths.append(channel(fork, tip, 4)[0])
        side = -side
    return paths


def _glow(p, center, radius, alpha):
    light = QRadialGradient(center, radius)
    light.setColorAt(0, QColor(255, 255, 255, alpha))
    light.setColorAt(.37, QColor(255, 255, 255, alpha//3))
    light.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(center.x()-radius, center.y()-radius, radius*2, radius*2), light)


def _storm_flash(p, w, h, elapsed, paths):
    # The channel appears at full length immediately. The sky and point of
    # impact retain a little light after the channel has disappeared.
    start, hit = paths[0].pointAtPercent(0), paths[0].currentPosition()
    opacity = p.opacity()
    scale = min(1.5, max(.65, min(w,h)/800))
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setOpacity(opacity*min(1, ((.30-elapsed)/.26)**2))
    p.fillRect(QRectF(0, 0, w, h), QColor(255, 255, 255, 7))
    _glow(p, start, max(w,h)*.62, 26)
    if elapsed < .14:
        p.setOpacity(opacity*min(1, ((.14-elapsed)/.09)**2))
        for i, path in enumerate(paths):
            ink = QLinearGradient(path.pointAtPercent(0), path.currentPosition())
            pen = QPen()
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            for width, alpha in ((19, 6), (8, 14), (3.6, 25), (1.4, 72)):
                ink.setColorAt(0, QColor(255, 255, 255, alpha//2 if i else 0))
                ink.setColorAt(.32, QColor(255, 255, 255, alpha//2 if i else alpha))
                ink.setColorAt(1, QColor(255, 255, 255, 0 if i else alpha))
                pen.setBrush(ink)
                pen.setWidthF(width*scale*(.70 if i else 1))
                p.strokePath(path, pen)
    if elapsed < .22:
        p.setOpacity(opacity*min(1, ((.22-elapsed)/.16)**2))
        _glow(p, hit, 115*scale, 26)
        _glow(p, hit, 28*scale, 46)
    p.restore()


MAX_PETALS = 22


class Weather:
    def __init__(self, effect):
        self.effect = effect
        rand = Random(123)
        self.particles = [(rand.random(), rand.random(), rand.random(), rand.random()*2*pi)
                          for _ in range(MAX_PETALS if effect == 'sakura' else 240)]
        if effect == 'snow':
            self.sprites = [_sprite(18, 18, lambda p: _snowflake(p, r)) for r in (1.1, 1.8, 2.6, 4.8)]
        elif effect == 'sakura':
            self.petal = _sprite(10, 12, _petal)
            self.near_petal = _sprite(60, 72, lambda p: _petal(p, 6))
        else:
            if effect == 'storm':
                self.storm_seed = Random().getrandbits(32)
                self.strike_key = None
                self.strike_paths = ()
            self.sprites = [_sprite(12, 36, lambda p: _raindrop(p, length)) for length in (13, 22, 31)]

    def paint(self, painter, bounds, seconds):
        painter.save()
        painter.translate(bounds.topLeft())
        w, h = bounds.width(), bounds.height()
        area = w*h
        t = seconds
        if self.effect == 'snow':
            for x, y, z, phase in self.particles[:min(180, 14+int(area/9800))]:
                px = (x*w + t*(9+z*9) + (14+17*z)*sin(.65*t + phase)) % (w+18)
                py = (y*h + t*(26+60*z)) % (h+18)
                painter.drawPixmap(QPointF(px-18, py-18), self.sprites[int(z**1.22*3.3)])
        elif self.effect == 'sakura':
            for x, y, z, phase in self.particles[:min(MAX_PETALS, 3+int(area/72000))]:
                px = (x*w - t*(14+z*15) + 25*sin(t*.91 + phase)) % (w+22)
                py = (y*h + t*(26+z*38) + 7*sin(t*1.1+phase)) % (h+22)
                painter.save()
                painter.translate(px-11, py-11)
                painter.rotate(30*sin(t+phase) + t*(31+z*45))
                painter.scale((.38+z)*(.17+.83*abs(sin(t*1.9+phase))), .56+.65*z)
                painter.drawPixmap(-5, -6, self.petal)
                painter.restore()
            _drift(painter, self.near_petal, w, h, t)
        else:
            storm = self.effect == 'storm'
            if storm:
                cycle, elapsed = divmod(t, 11)
                elapsed -= 2.7 + 1.7*sin(cycle*2.4)
                if 0 <= elapsed < .30 and w > 0 and h > 0:
                    key = (w, h, cycle)
                    if self.strike_key != key:
                        self.strike_paths = _strike_paths(w, h, self.storm_seed+int(cycle))
                        self.strike_key = key
                    _storm_flash(painter, w, h, elapsed, self.strike_paths)
            for x, y, z, phase in self.particles[:min(240, 24+int(area/(6100 if storm else 9800)))]:
                distance = t * (390+405*z) * (1.36 if storm else 1)
                px = (x*w - distance*.23) % (w+14)
                py = (y*h + distance) % (h+36)
                painter.drawPixmap(QPointF(px-14, py-36), self.sprites[int(z*3)])
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for x, y, z, phase in self.particles[:min(35, 2+int(w/60))]:
                age = (phase+t*1.6) % 1
                if age < .6:
                    painter.setPen(QPen(QColor(167, 209, 243, int(132*(1-age/.6))), .85))
                    painter.drawEllipse(QPointF(x*w, h-3-y*16), 15*age, 3.8*age)
        painter.restore()
