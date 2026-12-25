"""One transparent cursor image for the preview and both OCR overlays."""
import base64
from functools import lru_cache

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter, QPen, QPolygonF

STYLES = ('ring', 'dot', 'crosshair', 'arrow')
SIZE = 96


def png(image):
    data = QByteArray()
    output = QBuffer(data)
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(output, 'PNG'):
        raise ValueError("Could not prepare the cursor.")
    return bytes(data)


def as_url(data):
    return 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')


def image_cursor(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 32_000_000:
        raise ValueError("Choose an image up to 32 megapixels.")
    reader.setScaledSize(size.scaled(SIZE, SIZE, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
    image = reader.read()
    if image.isNull():
        raise ValueError("Could not read that cursor image.")
    return png(image)


@lru_cache(maxsize=len(STYLES))
def builtin_cursor(style):
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.scale(SIZE / 24, SIZE / 24)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    dark = QColor('#10161b')
    light = QColor('#88d7bc')
    if style == 'dot':
        painter.setPen(QPen(dark, 2))
        painter.setBrush(light)
        painter.drawEllipse(5, 5, 14, 14)
    elif style == 'arrow':
        painter.setPen(QPen(dark, 1.5))
        painter.setBrush(light)
        painter.drawPolygon(QPolygonF([QPointF(x,y) for x,y in
                             ((2,2),(20,10),(13,12),(18,20),(14,22),(9,14),(4,19))]))
    else:
        for color, width in ((dark, 5), (light, 2.5)):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if style == 'crosshair':
                for x,y in ((1,0),(-1,0),(0,1),(0,-1)):
                    painter.drawLine(12+4*x,12+4*y,12+9*x,12+9*y)
            else:
                painter.drawEllipse(4, 4, 16, 16)
    painter.end()
    return as_url(png(image))
