"""Avatar and background painting, animation, and pointer handling."""
from PySide6.QtCore import Property, QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImageReader, QLinearGradient, QMovie, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QSizePolicy, QWidget
from image_editor import avatar_rect
from image_effects import blur_pixmap, corner_path
from theme_library import BOOK_ASSETS


def facing_page_rect(size, frame):
    """Use the same page margins for paint, image positioning and hit testing."""
    w, h = size.width(), max(0, size.height() - 19)
    right = frame['facing'] == 'right'

    def edge(i, limit):
        if frame['sides'][i] == '0':
            return 0
        return min(frame['width'] if frame['match'] else frame['widths'][i], limit)

    top, bottom = edge(0, h * 15 // 100), edge(2, h * 15 // 100)
    outer = edge(3 if right else 1, w // 5)
    gutter = edge(1 if right else 3, w // 4)
    return QRect(gutter if right else outer, 7 + top, w - gutter - outer, h - top - bottom)


def paint_facing_page(painter, bounds, frame, opacity):
    """Continue the web pane's book across the splitter, behind the side image."""
    painter.save()
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        right = frame['facing'] == 'right'
        painter.translate(bounds.width() if right else 0, 7)
        if right:
            painter.scale(-1, 1)
        w, h = bounds.width(), bounds.height() - 19
        if w <= 0 or h <= 0:
            return
        painter.setClipPath(corner_path(QRect(0, 0, w, h), frame['radius'], 'left'))
        rect = facing_page_rect(bounds.size(), frame)
        top, bottom = rect.top() - 7, h + 6 - rect.bottom()
        outer = w - rect.right() - 1 if right else rect.x()
        gutter = w - rect.width() - outer
        page = QLinearGradient(0, 0, w, 0)
        sheet = QColor(frame['tint'])
        sheet.setAlphaF(opacity)
        for t, color in [(0, sheet.darker(108)), (.15, sheet), (.82, sheet.lighter(102)), (1, sheet.darker(109))]:
            page.setColorAt(t, color)
        if top:
            painter.fillRect(0, 0, w, top, QColor(frame['color']))
        painter.fillRect(0, top, w, rect.height(), page)
        cover = round(bottom * .26)
        if bottom:
            painter.fillRect(0, h-bottom, w, bottom, QColor(frame['color']))
            for row in range(bottom-cover):
                color = ('#bd9668','#fff3d6','#e5cda4','#a37e53')[row % 4]
                painter.fillRect(4, h-bottom+row, w-4, 1, QColor(color))
        if outer:
            pix = QPixmap(str(BOOK_ASSETS['cover']))
            painter.drawPixmap(QRect(0, 0, outer, h-cover), pix, QRect(0, 0, round(pix.width()/3.25), pix.height()))
        if gutter:
            pix = QPixmap(str(BOOK_ASSETS['binding']))
            fold = QPainterPath()
            fold.moveTo(w-gutter, 0)
            fold.lineTo(w, 0)
            fold.lineTo(w, h-cover)
            fold.lineTo(w-.08*gutter, h-cover)
            fold.lineTo(w-gutter, h-bottom)
            fold.closeSubpath()
            painter.setClipPath(fold, Qt.ClipOperation.IntersectClip)
            painter.drawPixmap(QRect(w-gutter, 0, gutter, h-cover), pix, QRect(0, 0, pix.width()//2, pix.height()))
    finally:
        painter.restore()


class AvatarPane(QLabel):
    image_geometry_changed = Signal()

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.book_page = None
        self.css_values = {}
        self.base_image_path = ''
        self.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
        self.setMinimumWidth(145)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        self.setStyleSheet('background: transparent;')
        self.setMouseTracking(True)
        self.original = QPixmap()
        self._render_key=None;self._rendered_pixmap=QPixmap();self._rendered_rect=QRect()
        self.movie = None
        self._image_hovered = False
        self.drag_offset = None
        self.reveal_press = None
        self._image_opacity = 1.0
        self.pane_opacity = 1.0
        self._pane_render_size = None
        self._opacity_target = 1.0
        self.opacity_animation = QPropertyAnimation(self, b'imageOpacity', self)
        self.previous_avatar = QPixmap()
        self.previous_avatar_rect = QRect()
        self._avatar_progress = 1.0
        self.avatar_transition = QPropertyAnimation(self, b'avatarProgress', self)
        self.avatar_transition.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.avatar_transition.finished.connect(self.finish_avatar_transition)

    def get_image_opacity(self):
        return self._image_opacity

    def set_image_opacity(self, value):
        self._image_opacity = value
        self.update()

    imageOpacity = Property(float, get_image_opacity, set_image_opacity)

    def fade_to(self, opacity, duration):
        if self._opacity_target == opacity and self.opacity_animation.state() == QPropertyAnimation.State.Running:
            return
        if self._opacity_target == opacity and abs(self._image_opacity - opacity) < 0.001:
            return
        self._opacity_target = opacity
        self.opacity_animation.stop()
        self.opacity_animation.setStartValue(self._image_opacity)
        self.opacity_animation.setEndValue(opacity)
        self.opacity_animation.setDuration(duration)
        self.opacity_animation.start()

    def get_avatar_progress(self):
        return self._avatar_progress

    def set_avatar_progress(self, value):
        self._avatar_progress = value
        self.update()

    avatarProgress = Property(float, get_avatar_progress, set_avatar_progress)

    def finish_avatar_transition(self):
        self.avatar_transition.stop()
        self._avatar_progress = 1.0
        self.previous_avatar = QPixmap()
        self.previous_avatar_rect = QRect()
        self.update()
        self.image_geometry_changed.emit()

    def clear_image(self):
        self.avatar_transition.stop()
        self.opacity_animation.stop()
        if self.movie:self.movie.stop();self.movie.deleteLater();self.movie=None
        self.original=QPixmap();self.setPixmap(QPixmap())
        self._render_key=None;self._rendered_pixmap=QPixmap();self._rendered_rect=QRect()
        self.previous_avatar=QPixmap();self.previous_avatar_rect=QRect();self._avatar_progress=1.0
        self.update();self.image_geometry_changed.emit()

    def paint_settings(self):
        if not self.css_values:
            return self.owner.settings
        return {**self.owner.settings, **self.css_values}

    def set_css_values(self, values):
        if self.css_values == values:
            return
        was_overridden = self.css_values.get('avatar')
        self.css_values = values
        if values.get('avatar') != was_overridden and not self.owner.settings.get('avatar_hidden'):
            self.set_image(self.base_image_path or self.owner.settings.get('avatar', ''))
        else:
            self.scale_image()

    def set_image(self, path):
        self.base_image_path = path
        if not self.owner.settings.get('avatar_enabled', True):
            # The pane still needs its last frame during the slide out.
            if not self.isVisible():
                self.clear_image()
            return
        path = self.css_values.get('avatar', path)
        previous = QPixmap()
        previous_rect = self.image_rect()
        current = self.display_pixmap()
        if (self.owner.settings.get('avatar_crossfade', False) and current and not current.isNull()
                and self.isVisible() and self.width() > 0 and self.height() > 0):
            previous = QPixmap(self.size())
            previous.fill(Qt.GlobalColor.transparent)
            painter = QPainter(previous)
            self.paint_avatar(painter)
            painter.end()
        self.avatar_transition.stop()
        self.previous_avatar = previous
        self.previous_avatar_rect = previous_rect if not previous.isNull() else QRect()
        self._avatar_progress = 0.0 if not previous.isNull() else 1.0
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        if QImageReader(str(path)).supportsAnimation():
            movie = QMovie(str(path), parent=self)
            if movie.isValid():
                self.original = QPixmap()
                self.setPixmap(QPixmap())
                self.movie = movie
                self.movie.frameChanged.connect(lambda _frame: self.scale_image())
                movie.start()
                self.scale_image()
                return
            movie.deleteLater()
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            self.original = pixmap
            self.scale_image()

    def scale_image(self):
        self._render_key=None
        self.update()
        # The faded window's mask also clips painting. Refresh it in the same
        # turn as the pixmap/frame, rather than waiting for focus or a resize.
        if not self.previous_avatar.isNull() and self.avatar_transition.state() != QPropertyAnimation.State.Running:
            self.avatar_transition.setStartValue(self._avatar_progress)
            self.avatar_transition.setEndValue(1.0)
            self.avatar_transition.setDuration(min(self.owner.settings.get('avatar_fade_ms', 600),
                                                 self.owner.settings.get('avatar_seconds', 30) * 1000))
            self.avatar_transition.start()
        self.image_geometry_changed.emit()

    def page_rect(self, size):
        return facing_page_rect(size, self.book_page) if self.book_page else QRect(QPoint(), size)

    def placed_avatar(self, image_size, size):
        page = self.page_rect(size)
        return avatar_rect(image_size, page.size(), self.paint_settings()).translated(page.topLeft())

    def display_pixmap(self):
        pixmap=self.movie.currentPixmap() if self.movie else self.original
        render_size = self._pane_render_size if self._pane_render_size is not None else self.size()
        if not pixmap or pixmap.isNull() or render_size.isEmpty():return QPixmap()
        settings=self.paint_settings()
        mirror_x=settings.get('avatar_mirror_x',False);mirror_y=settings.get('avatar_mirror_y',False)
        rect=self.placed_avatar(pixmap.size(),render_size)
        blur=settings.get('avatar_image_blur',0)
        opacity=settings.get('avatar_image_opacity',100)
        key=(pixmap.cacheKey(),rect.x(),rect.y(),rect.width(),rect.height(),mirror_x,mirror_y,blur,opacity)
        if key!=self._render_key:
            if mirror_x or mirror_y:pixmap=QPixmap.fromImage(pixmap.toImage().mirrored(mirror_x,mirror_y))
            self._rendered_pixmap=pixmap.scaled(rect.size(),Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation)
            self._rendered_pixmap=blur_pixmap(self._rendered_pixmap,blur)
            if opacity < 100:
                faded=QPixmap(self._rendered_pixmap.size());faded.fill(Qt.GlobalColor.transparent)
                painter=QPainter(faded);painter.setOpacity(opacity/100)
                painter.drawPixmap(0,0,self._rendered_pixmap);painter.end()
                self._rendered_pixmap=faded
            self._rendered_rect=rect;self._render_key=key
        return self._rendered_pixmap

    def begin_pane_resize(self, full_size):
        self._pane_render_size = full_size
        self.display_pixmap()

    def end_pane_resize(self):
        self._pane_render_size = None
        self.update()
        self.image_geometry_changed.emit()

    def set_pane_opacity(self, opacity):
        self.pane_opacity = opacity
        self.update()

    def paint_avatar(self, painter):
        if not self.previous_avatar.isNull():
            painter.save()
            painter.setOpacity(painter.opacity() * (1.0 - self._avatar_progress))
            painter.drawPixmap(0, 0, self.previous_avatar)
            painter.restore()
        pixmap = self.display_pixmap()
        if pixmap and not pixmap.isNull():
            painter.save()
            painter.setOpacity(painter.opacity() * self._avatar_progress)
            if self._pane_render_size is None:
                painter.drawPixmap(self._rendered_rect.topLeft(), pixmap)
            else:
                source = self.movie.currentPixmap() if self.movie else self.original
                rect = self.placed_avatar(source.size(), self.size())
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawPixmap(rect, pixmap, pixmap.rect())
            painter.restore()

    def paintEvent(self, event):
        if self.owner.settings.get('avatar_hidden',False):return
        opacity = self._image_opacity * self.pane_opacity
        if opacity > 0:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            settings = self.paint_settings()
            if self.book_page:
                painter.setOpacity(opacity)
                paint_facing_page(painter, self.rect(), self.book_page, settings['panel_darkness'] / 100)
            painter.setClipPath(corner_path(self.page_rect(self.size()),settings.get('avatar_corner_radius',23),settings.get('avatar_corner_mode','all')))
            painter.setOpacity(opacity)
            background_opacity = settings['avatar_background_opacity']
            background_color=settings.get('avatar_background_color','#000000')
            if background_opacity and background_color:
                tint = QColor(background_color)
                tint.setAlphaF(background_opacity / 100)
                painter.fillRect(self.rect(), tint)
            self.paint_avatar(painter)

    def image_rect(self):
        if self.owner.settings.get('avatar_hidden',False):return QRect()
        return self.current_image_rect().united(self.previous_avatar_rect).intersected(self.page_rect(self.size()))

    def current_image_rect(self):
        if self._pane_render_size is not None:
            source = self.movie.currentPixmap() if self.movie else self.original
            return self.placed_avatar(source.size(), self.size())
        pixmap = self.display_pixmap()
        if not pixmap or pixmap.isNull():
            return QRect()
        return QRect(self._rendered_rect)

    def update_image_hover(self, position):
        hovered = self.image_rect().contains(position)
        if hovered == self._image_hovered:
            return
        self._image_hovered = hovered
        if self.owner.page_loaded:
            self.owner.web.page().runJavaScript(f'avatarHover({str(hovered).lower()})')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pane_render_size is not None:
            self.update()
            return
        self.finish_avatar_transition()
        self.scale_image()

    def begin_window_drag(self, global_position):
        self.drag_offset = global_position.toPoint() - self.owner.pos()
        handle = self.window().windowHandle()
        if handle and handle.startSystemMove():
            self.drag_offset = None

    def tabletEvent(self, event):
        # Handle the pen directly: mouse-event synthesis varies across Qt apps
        # and Wayland, and may not preserve a usable window-move input serial.
        if event.type() == QEvent.Type.TabletPress and event.button() == Qt.MouseButton.LeftButton:
            self.begin_window_drag(event.globalPosition())
        elif event.type() == QEvent.Type.TabletMove:
            self.update_image_hover(event.position().toPoint())
            if self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
                self.owner.move(event.globalPosition().toPoint() - self.drag_offset)
        elif event.type() == QEvent.Type.TabletRelease:
            self.drag_offset = None
        else:
            event.ignore()
            return
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if (self.owner.settings.get('avatar_reveal_click', 'off') != 'off'
                    and self.image_rect().contains(event.position().toPoint())):
                self.reveal_press = event.globalPosition()
                event.accept()
                return
            self.begin_window_drag(event.globalPosition())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self.update_image_hover(event.position().toPoint())
        if (self.reveal_press is not None and
                (event.globalPosition() - self.reveal_press).manhattanLength() >= QApplication.startDragDistance()):
            self.begin_window_drag(self.reveal_press)
            self.reveal_press = None
        if self.drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.owner.move(event.globalPosition().toPoint() - self.drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.reveal_press is not None:
            self.reveal_press = None
            if (self.owner.settings.get('avatar_reveal_click') == 'click'
                    and self.image_rect().contains(event.position().toPoint())):
                self.reveal_dictionary()
        self.drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton and self.owner.settings.get('avatar_reveal_click') == 'double'
                and self.image_rect().contains(event.position().toPoint())):
            self.reveal_press = None
            self.reveal_dictionary()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def reveal_dictionary(self):
        if self.owner.page_loaded:
            self.owner.web.page().runJavaScript('showPanel()')

    def enterEvent(self, event):
        self.update_image_hover(event.position().toPoint())
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update_image_hover(QPoint(-1, -1))
        super().leaveEvent(event)


class PaneBackground(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.movie = None
        self.image_path = None
        self.pixmap = QPixmap()
        self.darkness = 0
        self.tint = QColor('#000000')
        self.mirror_x=False;self.mirror_y=False
        self.image_blur=0;self.image_opacity=100;self.corner_radius=23;self.corner_mode='all'
        self.scaled_key = None
        self.scaled_frame = QPixmap()
        self.previous_frame = QPixmap()
        self.previous_scaled = QPixmap()
        self.previous_size = None
        self.fade_progress = 1.0
        self.transition = QPropertyAnimation(self, b'fadeProgress', self)
        self.transition.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.transition.finished.connect(self.finish_transition)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def get_fade_progress(self):
        return self.fade_progress

    def set_fade_progress(self, value):
        self.fade_progress = value
        self.update()

    fadeProgress = Property(float, get_fade_progress, set_fade_progress)

    def finish_transition(self):
        self.transition.stop()
        self.previous_frame = QPixmap()
        self.previous_scaled = QPixmap()
        self.previous_size = None
        self.fade_progress = 1.0
        self.update()

    def set_image(self, path, crossfade=False, duration=600):
        if path == self.image_path:
            return
        previous = self.movie.currentPixmap() if self.movie else self.pixmap
        self.finish_transition()
        self.image_path = path
        self.scaled_frame = QPixmap()
        self.scaled_key = None
        self.pixmap = QPixmap()
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        if not path:
            self.update()
            return
        reader = QImageReader(path)
        if reader.supportsAnimation():
            self.movie = QMovie(path)
            self.movie.frameChanged.connect(lambda *_: self.update())
            self.movie.start()
            if not self.isVisible():
                self.movie.setPaused(True)
        else:
            self.pixmap = QPixmap(path)
        current = self.movie.currentPixmap() if self.movie else self.pixmap
        if crossfade and self.isVisible() and not previous.isNull() and not current.isNull():
            self.previous_frame = previous
            self.transition.setDuration(duration)
            self.transition.setStartValue(0.0)
            self.transition.setEndValue(1.0)
            self.transition.start()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.movie:
            self.movie.setPaused(False)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.finish_transition()
        self.scaled_key = None
        self.scaled_frame = QPixmap()
        if self.movie:
            self.movie.setPaused(True)

    def paintEvent(self, event):
        pixmap = self.movie.currentPixmap() if self.movie else self.pixmap
        if pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(corner_path(self.rect(),self.corner_radius,self.corner_mode))
        if self.mirror_x or self.mirror_y:
            painter.translate(self.width() if self.mirror_x else 0,self.height() if self.mirror_y else 0)
            painter.scale(-1 if self.mirror_x else 1,-1 if self.mirror_y else 1)
        if not self.previous_frame.isNull():
            if self.previous_size != (self.size(),self.image_blur):
                self.previous_scaled = self.previous_frame.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                self.previous_scaled=blur_pixmap(self.previous_scaled,self.image_blur)
                self.previous_size = (self.size(),self.image_blur)
            previous = self.previous_scaled
            painter.setOpacity((1.0 - self.fade_progress)*self.image_opacity/100)
            painter.drawPixmap((self.width()-previous.width())//2, (self.height()-previous.height())//2, previous)
        painter.setOpacity(self.fade_progress*self.image_opacity/100)
        key = (pixmap.cacheKey(), self.width(), self.height(),self.image_blur)
        if key != self.scaled_key:
            self.scaled_frame = pixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            self.scaled_frame=blur_pixmap(self.scaled_frame,self.image_blur)
            self.scaled_key = key
        scaled = self.scaled_frame
        painter.drawPixmap((self.width()-scaled.width())//2, (self.height()-scaled.height())//2, scaled)
        painter.setOpacity(1.0)
        tint=QColor(self.tint);tint.setAlpha(round(self.darkness * 2.55))
        painter.fillRect(self.rect(),tint)


