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
    cycle, elapsed = divmod(t + .65, 15)
    phase = cycle * 2.4
    age = elapsed / (7.5 + .55*cos(phase))
    if not 0 < age < 1:
        return
    u = age*age*(3-2*age)
    x = w*(.66+.19*cos(phase)-.35*age+.045*sin(11*age+phase))
    y = h*(-.02+.66*age+.45*age*age+.021*sin(16*age+phase))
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
            self.sprites = [_sprite(12, 36, lambda p: _raindrop(p, length)) for length in (13, 22, 31)]
            self.bolt = None
            self.cycle = -1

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
