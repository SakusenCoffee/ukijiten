"""One input-transparent animation layer for the dictionary and its optional side pane."""
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QEasingCurve, QEvent, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PIL import Image
from PySide6.QtGui import QImage, QImageReader, QMovie, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QWidget

from media_catalog import MediaCatalog


EFFECTS = ('off', 'snow', 'sakura', 'rain', 'storm', 'image', 'folder')
MEDIA = ('image', 'folder')


def animation_settings(raw):
    raw = raw if isinstance(raw, dict) else {}

    def number(name, default, minimum, maximum):
        try:
            return min(maximum, max(minimum, int(raw.get(name, default))))
        except (TypeError, ValueError, OverflowError):
            return default

    result = {'effect': raw.get('effect'), 'opacity': number('opacity', 65, 0, 100),
              'seconds': number('seconds', 30, 1, 86400)}
    for key in ('side', 'except_faded'):
        result[key] = raw.get(key) is not False
    for key in MEDIA:
        path = raw.get(key)
        result[key] = path if isinstance(path, str) and '\0' not in path else ''
    if result['effect'] not in EFFECTS or (result['effect'] in MEDIA and not result[result['effect']]):
        result['effect'] = 'off'
    return result


class PaneAnimation(QWidget):
    """A sibling above the splitter, including all the native and WebEngine content."""
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()
        self.source = None
        self.resume = None
        self.preview_opacity = None
        self.weather = self.movie = self.still = None
        self.png = None
        self.png_timer = QTimer(self, singleShot=True)
        self.png_timer.timeout.connect(self.next_png_frame)
        self.catalog = None
        self.current_file = ''
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.advance_weather)
        self.rotate = QTimer(self, singleShot=True)
        self.rotate.timeout.connect(self.next_file)
        self.strength = float(owner.panel_visible)
        self.fade = QVariantAnimation(self)
        self.fade.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade.valueChanged.connect(self.set_strength)

    @property
    def settings(self):
        return self.owner.settings['animation']

    def media(self):
        if self.catalog is None:
            self.catalog = MediaCatalog()
            self.catalog.extensions &= {
                '.gif', '.webp', '.png', '.jpg', '.jpeg', '.bmp', '.avif', '.avifs',
                '.svg', '.tif', '.tiff', '.jxl', '.mng',
            }
            self.catalog.extensions.add('.apng')
        return self.catalog

    def change(self, action, value):
        self.preview_opacity = None
        state = self.settings.copy()
        if action == 'choose' and value in MEDIA:
            media = self.media()
            if value == 'image':
                patterns = ' '.join('*'+s for s in sorted(media.extensions))
                path, _ = QFileDialog.getOpenFileName(
                    self.owner, 'Choose animation image', state['image'] or state['folder'],
                    'Images (' + patterns + ')')
                if path and not media.readable(path):
                    raise ValueError('The selected animation image could not be read.')
            else:
                path = QFileDialog.getExistingDirectory(self.owner, 'Choose animation folder', state['folder'])
                if path and not any(media.readable(p) for p in media.files(path)):
                    raise ValueError('No supported images were found in this folder.')
            if not path:
                return
            state[value] = path
            state['effect'] = value
        elif action == 'clear' and value in MEDIA:
            state[value] = ''
            if state['effect'] == value:
                state['effect'] = 'off'
        elif action == 'effect' and value in EFFECTS:
            state['effect'] = value
        elif action in ('side', 'except_faded') and isinstance(value, bool):
            state[action] = value
        elif action in ('seconds', 'opacity'):
            state[action] = value
        else:
            raise ValueError('Unknown animation setting.')
        state = animation_settings(state)
        if state['seconds'] != self.settings['seconds'] and self.rotate.isActive():
            self.rotate.start(state['seconds'] * 1000)
        if state != self.settings:
            self.owner.settings['animation'] = state
            self.owner.save_preferences()
        self.sync(reload=action == 'choose')

    def panel_changed(self):
        self.fade.stop()
        visible = self.owner.panel_visible
        target = float(visible)
        duration = self.owner.settings['fade_in_ms' if visible else 'fade_out_ms']
        if self.settings['effect'] == 'off' or not duration or self.strength == target:
            self.set_strength(target)
            return
        self.fade.setDuration(round(duration*abs(target-self.strength)))
        self.fade.setStartValue(self.strength)
        self.fade.setEndValue(target)
        self.fade.start()

    def set_strength(self, value):
        self.strength = value
        self.sync()

    def side_strength(self):
        if not self.settings['side'] or not self.owner.avatar.isVisible():
            return 0
        if self.settings['except_faded'] or self.owner.settings['fade_avatar']:
            return self.strength
        return 1

    def opacity(self):
        return self.settings['opacity'] if self.preview_opacity is None else self.preview_opacity

    def eventFilter(self, watched, event):
        # Wayland can clear WindowMinimized while the compositor still has
        # the surface hidden. Exposure tracks actual visibility in that case.
        if event.type() == QEvent.Type.Expose and self.settings['effect'] != 'off':
            self.sync()
        return False

    def sync(self, reload=False):
        effect = self.settings['effect']
        key = (effect, self.settings.get(effect))
        if reload or (self.resume and key != self.resume[0]):
            self.resume = None
        handle = self.owner.windowHandle()
        if (effect == 'off' or not self.opacity() or not self.owner.isVisible() or not handle or not handle.isExposed()
                or self.owner.isMinimized() or not (self.strength or self.side_strength())):
            if self.source is not None:
                if key == self.source and not reload:
                    elapsed = monotonic() - self.started if self.weather else 0
                    self.resume = (key, self.current_file, self.rotate.remainingTime(), elapsed)
                self.release()
                self.hide()
            if effect == 'off':
                self.catalog = None
            return
        if reload or key != self.source:
            self.release()
            self.source = key
            _, previous, remaining, elapsed = self.resume or (key, '', -1, 0)
            self.resume = None
            if effect in MEDIA:
                self.next_file(previous, remaining)
            else:
                from weather_effects import Weather
                self.weather = Weather(effect)
                self.started = monotonic() - elapsed
                if effect == 'sakura':
                    self.petal_time = elapsed
                    self.next_petal = monotonic() + 1/60
                    self.clock.setTimerType(Qt.TimerType.PreciseTimer)
                    self.clock.start(17)
                else:
                    self.clock.setTimerType(Qt.TimerType.CoarseTimer)
                    self.clock.start(40 if effect == 'snow' else 33)
        self.setGeometry(self.owner.rect())
        if self.isHidden():
            self.show()
            self.raise_()
        self.update()

    def advance_weather(self):
        if not self.weather or self.weather.effect != 'sakura':
            self.update()
            return
        now = monotonic()
        # Keep a steady cadence even on a busy UI thread. Skip missed frames.
        self.next_petal += 1/60
        if self.next_petal <= now:
            self.next_petal = now + 1/60
        self.clock.start(max(1, round(1000 * (self.next_petal - now))))
        # Redraw only the previous and current petals over the web view. Use
        # the same time for damage and painting, even if Qt merges updates.
        bounds = self.pane_shapes()[2]
        old = self.weather.petal_region(bounds, self.petal_time)
        self.petal_time = now - self.started
        self.update(old | self.weather.petal_region(bounds, self.petal_time))

    def stop_image(self):
        self.png_timer.stop()
        if self.png:
            self.png.close()
            self.png = None
        if self.movie:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None
        self.still = None

    def release(self):
        self.clock.stop()
        self.rotate.stop()
        self.stop_image()
        self.source = self.weather = None
        self.current_file = ''

    def next_file(self, previous='', remaining=-1):
        if self.source is None or self.source[0] not in MEDIA:
            return
        effect, path = self.source
        files = self.media().files(path) if effect == 'folder' else [path]
        start = files.index(self.current_file)+1 if self.current_file in files else 0
        if previous in files:
            start = files.index(previous)
        self.rotate.stop()
        self.stop_image()
        self.current_file = ''
        for i in range(len(files)):
            candidate = files[(start+i) % len(files)]
            if self.load_file(candidate):
                self.current_file = candidate
                if len(files) > 1:
                    duration = self.settings['seconds'] * 1000
                    if candidate == previous and remaining > 0:
                        duration = min(duration, remaining)
                    self.rotate.start(duration)
                break
        self.update()

    def repeat_movie(self):
        if self.movie and self.movie.currentFrameNumber() > 0:
            self.movie.start()

    def next_png_frame(self):
        # Qt's PNG reader normally only shows the cover frame of an APNG.
        # Advance the existing decoder instead of keeping an array of frames.
        if self.png is None:
            return
        try:
            start = monotonic()
            rgba = self.png.convert('RGBA')
            pixels = rgba.tobytes()
            self.still = QPixmap.fromImage(QImage(pixels, rgba.width, rgba.height, QImage.Format.Format_RGBA8888))
            duration = self.png.info.get('duration', 100)
            index = self.png.tell()+1
            if index >= self.png.n_frames:
                index = int(bool(self.png.info.get('default_image')))
            self.png.seek(index)
            self.png_timer.start(max(10, round(duration - 1000*(monotonic()-start))))
            self.update()
        except (OSError, EOFError, ValueError, SyntaxError):
            self.stop_image()

    def load_file(self, path):
        if not Path(path).is_file():
            return False
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        if not reader.canRead():
            return False
        size = reader.size()
        # Downscale large sources before painting, never expand small files in memory.
        limit = self.owner.size() * self.devicePixelRatioF()
        scaled = size.scaled(limit, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        if not size.isValid() or scaled.width() >= size.width():
            scaled = QSize()
        if reader.supportsAnimation():
            movie = QMovie(path, parent=self)
            if not movie.isValid():
                movie.deleteLater()
                return False
            if scaled.isValid():
                movie.setScaledSize(scaled)
            movie.frameChanged.connect(self.update)
            # Counting every frame up front is expensive on large files.
            movie.finished.connect(self.repeat_movie)
            self.movie = movie
            movie.start()
            return True
        if reader.format() == b'png' and size.isValid():
            limit_mb = reader.allocationLimit()
            if limit_mb and size.width()*size.height()*4 > limit_mb*1024**2:
                return False
            try:
                png = Image.open(path, formats=['PNG'])
                if png.is_animated:
                    self.png = png
                    if png.info.get('default_image'):
                        png.seek(1)
                    self.next_png_frame()
                    return self.still is not None
                png.close()
            except (Image.DecompressionBombError, OSError, EOFError, ValueError, SyntaxError):
                self.stop_image()
                return False
        if scaled.isValid():
            reader.setScaledSize(scaled)
        pixmap = QPixmap.fromImage(reader.read())
        if pixmap.isNull():
            return False
        self.still = pixmap
        return True

    def pane_shapes(self):
        main = self.owner.pane_clip_path(self.owner.web)
        side = self.owner.pane_clip_path(self.owner.avatar) if self.settings['side'] and self.owner.avatar.isVisible() else None
        bounds = main.boundingRect()
        if side:
            bounds = bounds.united(side.boundingRect())
        return main, side, bounds

    def paintEvent(self, event):
        if self.source is None:
            return
        main, side, bounds = self.pane_shapes()
        painter = QPainter(self)
        try:
            # Keep one coordinate system when the panes fade independently.
            side_alpha = self.side_strength()
            if side and self.strength == side_alpha:
                main.addPath(side)
            elif side and side_alpha:
                self.draw(painter, bounds, side, side_alpha)
            if self.strength:
                self.draw(painter, bounds, main, self.strength)
        finally:
            painter.end()

    def draw(self, painter, bounds, shape, strength):
        painter.setClipPath(shape)
        painter.setOpacity(strength*self.opacity()/100)
        if self.weather:
            t = self.petal_time if self.weather.effect == 'sakura' else monotonic()-self.started
            self.weather.paint(painter, bounds, t)
        else:
            frame = self.movie.currentPixmap() if self.movie else self.still
            if not frame or frame.isNull() or bounds.isEmpty():
                return
            scale = max(bounds.width()/frame.width(), bounds.height()/frame.height())
            crop = QRectF(0, 0, bounds.width()/scale, bounds.height()/scale)
            crop.moveCenter(QRectF(frame.rect()).center())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(bounds, frame, crop)
