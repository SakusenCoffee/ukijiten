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


def _petal(p, color):
    # The cleft at the tip distinguishes cherry petals from leaves.
    petal = QPainterPath(QPointF(0, 5))
    petal.cubicTo(-4.7, 1.2, -3.9, -4.9, -1, -5)
    petal.lineTo(0, -3.5)
    petal.lineTo(1, -5)
    petal.cubicTo(4.5, -3.9, 4.2, 1.8, 0, 5)
    gradient = QLinearGradient(0, -5, 0, 5)
    gradient.setColorAt(0, QColor(color))
    gradient.setColorAt(1, QColor('#ee759b'))
    p.fillPath(petal, gradient)


def _sakura_branch(p):
    """A bough entering from the upper right with twigs, buds and flower clusters."""
    rand = Random(49)
    clusters = []

    def limb(points, thickness):
        a, b, c, d = [QPointF(*v) for v in points]
        path = QPainterPath(a)
        path.cubicTo(b, c, d)
        # A tapered outline and a fine ridge of reflected light.
        for offset, ink, factor in [(0, '#55323d', 1), (-thickness*.22, '#96616a', .19)]:
            p.save()
            p.translate(0, offset)
            previous = a
            for i in range(1, 16):
                end = path.pointAtPercent(i/15)
                pen = QPen(QColor(ink), max(.4, thickness*factor*(1-i/17)))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(previous, end)
                previous = end
            p.restore()
        for i in range(3, 15, 2):
            at = path.pointAtPercent(i/15)
            tip = at + QPointF(-rand.uniform(6, 26), rand.uniform(-20, 19))
            p.setPen(QPen(QColor('#6f4547'), 1.35))
            p.drawLine(at, tip)
            clusters.append(tip)
        clusters.append(d)

    limb([(432,139), (347,57), (266,104), (133,24)], 17)
    limb([(365,97), (295,99), (283,170), (193,153)], 8)
    limb([(384,113), (365,25), (310,34), (282,-7)], 9)
    limb([(257,76), (194,68), (141,125), (74,84)], 5)
    limb([(170,47), (121,15), (74,57), (22,15)], 3)
    limb([(400,124), (354,132), (340,184), (295,207)], 6)
    p.setPen(Qt.PenStyle.NoPen)
    for at in clusters:
        for j in range(rand.randint(3, 7)):
            p.save()
            p.translate(at + QPointF(rand.gauss(0, 10), rand.gauss(0, 8)))
            p.rotate(rand.random()*360)
            size = rand.uniform(.42, .95)
            p.scale(size, size * rand.uniform(.65, 1))
            if j == 0:
                p.setBrush(QColor('#d45b84'))
                p.drawEllipse(QPointF(), 3.4, 5.9)
            else:
                tint = rand.choice(('#ffc1d7', '#fff1f0', '#ffdee9', '#fff9f6'))
                for _ in range(5):
                    p.rotate(72)
                    p.save()
                    p.translate(0, -4.2)
                    _petal(p, tint)
                    p.restore()
                p.setBrush(QColor('#c34e72'))
                p.drawEllipse(QPointF(), 2.3, 2.3)
                p.setBrush(QColor('#ffdd9c'))
                for _ in range(5):
                    p.rotate(72)
                    p.drawEllipse(QPointF(0, 2.4), .82, .82)
            p.restore()


def _blossom(p):
    """One full flower for the nearer part of the drift."""
    p.translate(48, 48)
    petal = QPainterPath(QPointF(0, 0))
    petal.cubicTo(-12, -6, -30, -34, -6, -42)
    petal.quadTo(-3, -43, 0, -36)
    petal.quadTo(3, -43, 7, -41)
    petal.cubicTo(30, -34, 15, -5, 0, 0)
    for tint in ('#ffe7ed', '#fff8ef', '#ffcbde', '#fff0f6', '#ffdfe9'):
        p.rotate(72)
        gradient = QRadialGradient(1, -4, 40)
        gradient.setColorAt(0, QColor('#af365e'))
        gradient.setColorAt(.38, QColor('#ee80a0'))
        gradient.setColorAt(.92, QColor(tint))
        gradient.setColorAt(1, QColor('#ffbbcd'))
        p.fillPath(petal, gradient)
        p.strokePath(petal, QPen(QColor('#99f69ab7'), .9))
        for x in (-10, -3, 5, 12):
            vein = QPainterPath(QPointF(0, -6))
            vein.quadTo(x*.8, -16, x, -32+abs(x)*.5)
            p.strokePath(vein, QPen(QColor('#48b93662'), .8))
    for i in range(19):
        p.rotate(360/19)
        tip = QPointF(1, -10-5*sin(7.3*i))
        p.setPen(QPen(QColor('#fff4c7'), .75))
        p.drawLine(QPointF(0, -1), tip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#ffc05f'))
        p.drawEllipse(tip, 1.45, 1.45)


def _drift(p, flower, w, h, left, t, branch_scale, branch_top):
    # Each gust starts with small, distant flowers. The lead blossom swings
    # into the foreground while its slower companion stays farther away.
    cycle, elapsed = divmod(t + .65, 11)
    phase = cycle * 2.4
    # Measure from the outside edge of the branch, even on a narrow avatar.
    for delay, depth, twig_x, twig_y in ((0, 1, 285, 24), (1.8, .46, 161, 76)):
        age = (elapsed-delay) / (7.9-.7*depth+.55*cos(phase))
        if not 0 < age < 1:
            continue
        u = age*age*(3-2*age)
        sway = min(1, age*4)
        reach = .62+.17*cos(phase+depth)
        x = (1-age)*twig_x*branch_scale + w*(reach*age+.045*sway*sin(11*age+phase))
        y = (1-age)*(branch_top+twig_y*branch_scale) + h*(
            .61*age+.48*age*age+.025*sway*sin(16*age+phase+depth))
        size = min(96, w*.15, h*.15)*(.17+.83*u)*depth
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(p.opacity() * min(.86, 6*age, 10*(1-age)))
        p.translate(x if left else w-x, y)
        p.rotate(-29+60*sin(phase+age*7))
        p.scale(size/96, size/96*(.76+.24*sin(phase+age*13)))
        p.rotate(phase*40+age*172)
        p.drawPixmap(-48, -48, flower)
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


def _lightning(p, seed):
    rand = Random(seed)

    def bolt(x, y, length, direction, size):
        path = QPainterPath(QPointF(x, y))
        bottom = y + length
        while y < bottom:
            x += rand.uniform(-8, 8) + direction
            y += rand.uniform(2, 9)
            path.lineTo(x, y)
            if size > 1 and rand.random() < .11:
                bolt(x, y, (bottom-y)*.5, rand.choice((-4, 4)), .72)
        for width, color in [(10, '#166c99ee'), (4, '#436991ff'), (1, '#ecf7ff')]:
            p.setPen(QPen(QColor(color), size*width))
            p.drawPath(path)

    light = QRadialGradient(170, 0, 160)
    light.setColorAt(0, QColor('#99b5c7ff'))
    light.setColorAt(1, QColor('#006b78ff'))
    p.fillRect(0, 0, 340, 200, light)
    bolt(177, 0, 176, -.75, 1.32)


class Weather:
    def __init__(self, effect):
        self.effect = effect
        rand = Random(123)
        self.particles = [(rand.random(), rand.random(), rand.random(), rand.random()*2*pi)
                          for _ in range(240)]
        if effect == 'snow':
            self.sprites = [_sprite(18, 18, lambda p: _snowflake(p, r)) for r in (1.1, 1.8, 2.6, 4.8)]
        elif effect == 'sakura':
            self.branch = _sprite(418, 227, _sakura_branch)
            self.blossom = _sprite(96, 96, _blossom)

            def petal(p):
                p.translate(5, 6)
                _petal(p, '#ffdae3')
            self.petal = _sprite(10, 12, petal)
        else:
            self.sprites = [_sprite(12, 36, lambda p: _raindrop(p, length)) for length in (13, 22, 31)]
            self.bolt = None
            self.cycle = -1

    def paint(self, painter, bounds, seconds, avatar=None):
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
            # Anchor the bough to the outer edge of the side pane. The
            # drifting petals always use the entire selected area.
            tree = avatar or bounds
            left = tree.right() < bounds.right()
            scale = min(1.23, w/780, h/550, tree.width()/418, tree.height()/227)
            branch_top = tree.top()-bounds.top()
            painter.save()
            if not avatar:
                painter.setOpacity(painter.opacity()*.48)
            painter.translate(0 if left else w, branch_top)
            painter.scale(-scale if left else scale, scale)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(-418, 0, self.branch)
            painter.restore()
            for x, y, z, phase in self.particles[:min(66, 7+int(area/23500))]:
                px = (x*w - t*(14+z*15) + 25*sin(t*.91 + phase)) % (w+22)
                py = (y*h + t*(26+z*38) + 7*sin(t*1.1+phase)) % (h+22)
                painter.save()
                painter.translate(px-11, py-11)
                painter.rotate(30*sin(t+phase) + t*(31+z*45))
                painter.scale((.38+z)*(.17+.83*abs(sin(t*1.9+phase))), .56+.65*z)
                painter.drawPixmap(-5, -6, self.petal)
                painter.restore()
            _drift(painter, self.blossom, w, h, left, t, scale, branch_top)
        else:
            storm = self.effect == 'storm'
            if storm:
                # Slow, local glow. Never flash the whole window.
                cycle, elapsed = divmod(t+6.8, 9.5)
                if elapsed < 1.45:
                    if cycle != self.cycle:
                        self.cycle = cycle
                        self.bolt = _sprite(340, 200, lambda p: _lightning(p, int(cycle)+43))
                    painter.save()
                    painter.setOpacity(painter.opacity() * sin(pi*elapsed/1.45)**2)
                    painter.translate(w*(.24+.52*((cycle*.618+.8) % 1)), 0)
                    scale = min(w/580, h/380, 1.9)
                    painter.scale(scale, scale)
                    painter.drawPixmap(-170, 0, self.bolt)
                    painter.restore()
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
