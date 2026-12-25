"""Exercise the overlay with real Qt paints, decoders, and input hit testing."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

from pane_animation import PaneAnimation, animation_settings
from ukijiten import FloatingDictionary
from weather_effects import Weather, _strike_paths


APP = QApplication.instance() or QApplication([])


class Window(QWidget):
    pane_clip_path = FloatingDictionary.pane_clip_path

    def __init__(self):
        super().__init__()
        self.resize(640, 360)
        self.settings = {'animation': animation_settings({}), 'fade_avatar': False,
                         'fade_in_ms': 0, 'fade_out_ms': 0, 'dictionary_corner_radius': 20,
                         'dictionary_corner_mode': 'all', 'avatar_corner_radius': 20,
                         'avatar_corner_mode': 'all'}
        self.panel_visible = True
        self.avatar = QWidget(self)
        self.avatar.css_values = {}
        self.avatar.setGeometry(420, 0, 220, 360)
        self.web = QWidget(self)
        self.web.setGeometry(0, 0, 412, 360)
        self.layer = PaneAnimation(self)
        self.saved = []
        self.show()
        APP.processEvents()

    def save_preferences(self):
        self.saved.append(self.settings['animation'])


class AnimationTests(unittest.TestCase):
    def setUp(self):
        self.window = Window()
        self.layer = self.window.layer
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / '画像 1'
        self.folder.mkdir()
        self.image = self.folder / '雪.png'
        Image.new('RGBA', (16, 8), 'red').save(self.image)

    def tearDown(self):
        self.layer.change('effect', 'off')
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()

    def pick(self, path):
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
            self.layer.change('choose', 'image')

    def test_off_by_default_safe_values_and_no_paths_from_web_content(self):
        state = self.layer.settings
        self.assertEqual(state['effect'], 'off')
        self.assertTrue(state['side'] and state['except_faded'])
        self.assertIsNone(self.layer.catalog)
        self.assertIsNone(self.layer.source)
        self.assertFalse(self.layer.clock.isActive() or self.layer.rotate.isActive())
        self.assertEqual(animation_settings(None), state)
        self.assertEqual(animation_settings({'image':42,'effect':[],'opacity':'bad'}), state)
        self.assertEqual(animation_settings({'effect':'image'})['effect'], 'off')
        self.assertEqual(animation_settings({'effect':'folder','folder':'bad\0'})['effect'], 'off')
        self.assertEqual(animation_settings({'opacity':200,'seconds':0})['opacity'], 100)
        self.assertEqual(animation_settings({'seconds':0})['seconds'], 1)
        with self.assertRaises(ValueError):
            self.layer.change('image',str(self.image))
        self.assertEqual(self.window.saved, [])

    def test_custom_overlay_covers_both_panes_keeps_corners_and_passes_input(self):
        self.pick(self.image)
        self.assertEqual(self.layer.current_file, str(self.image))
        self.assertFalse(self.layer.clock.isActive() or self.layer.rotate.isActive())
        self.assertTrue(self.layer.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertIs(self.window.childAt(145, 45), self.window.web)
        self.assertIs(self.window.childAt(490, 45), self.window.avatar)
        self.assertEqual(animation_settings(self.window.saved[-1]), self.layer.settings)
        normal = self.window.grab().toImage()
        self.assertEqual(normal.pixelColor(100,100),normal.pixelColor(510,100))
        self.assertGreater(normal.pixelColor(100,100).red(),normal.pixelColor(100,100).green())
        self.layer.change('side',False)
        main_only = self.window.grab().toImage()
        self.assertEqual(normal.pixelColor(100,100),main_only.pixelColor(100,100))
        self.assertNotEqual(normal.pixelColor(510,100),main_only.pixelColor(510,100))
        self.layer.change('effect','off')
        bare = self.window.grab().toImage()
        self.assertEqual(normal.pixelColor(4,7),bare.pixelColor(4,7))
        self.assertEqual(normal.pixelColor(416,100),bare.pixelColor(416,100))
        self.assertNotEqual(normal.pixelColor(100,100),bare.pixelColor(100,100))
        self.assertTrue(self.image.is_file())

    def test_fade_stops_animation_or_keeps_only_the_visible_side(self):
        self.layer.change('effect','snow')
        self.assertTrue(self.layer.clock.isActive())
        self.window.panel_visible = False
        self.layer.panel_changed()
        self.assertFalse(self.layer.clock.isActive() or self.layer.isVisible())
        self.assertIsNone(self.layer.weather)
        self.layer.change('except_faded',False)
        self.assertTrue(self.layer.clock.isActive())
        self.assertEqual((self.layer.strength,self.layer.side_strength()),(0,1))
        self.window.settings['fade_avatar'] = True
        self.layer.sync()
        self.assertFalse(self.layer.clock.isActive())
        self.window.settings['fade_avatar'] = False
        self.layer.change('side',False)
        self.assertFalse(self.layer.clock.isActive())
        self.window.panel_visible = True
        self.layer.panel_changed()
        self.assertTrue(self.layer.clock.isActive())
        self.layer.change('opacity',0)
        self.assertFalse(self.layer.clock.isActive())

    def test_switching_sources_rotates_skips_bad_files_and_releases_decoder(self):
        gif = self.folder / '02.gif'
        Image.new('RGB',(8,8),'red').save(gif, save_all=True, loop=0, duration=50,
            append_images=[Image.new('RGB',(8,8),'blue')])
        (self.folder / '01.png').write_bytes(b'broken')
        self.pick(self.image)
        with patch.object(QFileDialog,'getExistingDirectory',return_value=str(self.folder)):
            self.layer.change('choose','folder')
        self.assertEqual(self.layer.current_file,str(gif))
        self.assertTrue(self.layer.rotate.isActive())
        frames = set()
        self.layer.movie.frameChanged.connect(frames.add)
        QTest.qWait(250)
        self.assertEqual(frames,{0,1})
        self.layer.change('seconds',12)
        self.assertEqual(self.layer.rotate.interval(),12000)
        self.layer.next_file()
        self.assertEqual(self.layer.current_file,str(self.image))
        self.assertIsNone(self.layer.movie)
        self.window.panel_visible = False
        self.layer.panel_changed()
        self.assertFalse(self.layer.rotate.isActive())
        self.assertIsNone(self.layer.still)
        self.window.panel_visible = True
        self.layer.panel_changed()
        self.assertEqual(self.layer.current_file,str(self.image))
        self.assertTrue(self.layer.rotate.isActive())
        self.layer.change('effect','sakura')
        self.assertIsNone(self.layer.still)
        self.assertFalse(self.layer.rotate.isActive())
        self.layer.change('clear','folder')
        self.assertEqual(self.layer.settings['effect'],'sakura')
        self.layer.change('effect','image')
        self.assertIsNotNone(self.layer.still)
        self.layer.change('clear','image')
        self.assertIsNone(self.layer.still)
        self.assertEqual(self.layer.settings['effect'],'off')
        self.assertTrue(gif.exists() and self.image.exists())

    def test_cancelling_or_selecting_unreadable_media_preserves_active_effect(self):
        self.layer.change('effect','rain')
        state = self.layer.settings
        self.pick('')
        with patch.object(QFileDialog,'getExistingDirectory',return_value=''):
            self.layer.change('choose','folder')
        self.image.unlink()
        with self.assertRaises(ValueError):
            self.pick(self.image)
        with patch.object(QFileDialog,'getExistingDirectory',return_value=str(self.folder)):
            with self.assertRaises(ValueError):
                self.layer.change('choose','folder')
        self.assertEqual(self.layer.settings,state)
        self.assertTrue(self.layer.clock.isActive())

    def test_animated_png_skips_its_cover_and_preserves_transparency(self):
        png = self.folder / '透明.apng'
        Image.new('RGBA', (8,8), 'green').save(
            png, format='PNG', save_all=True, default_image=True, duration=60,
            append_images=[Image.new('RGBA',(8,8),(255,0,0,80)), Image.new('RGBA',(8,8),(0,0,255,160))])
        self.pick(png)
        def color():
            frame = self.layer.movie.currentPixmap() if self.layer.movie else self.layer.still
            return frame.toImage().pixelColor(2,2).getRgb()
        colors = {color()}
        for _ in range(18):
            QTest.qWait(15)
            colors.add(color())
        self.assertEqual(colors, {(255,0,0,80), (0,0,255,160)})
        self.layer.change('effect','off')
        self.assertIsNone(self.layer.png)
        self.assertFalse(self.layer.png_timer.isActive())

    def test_sakura_has_no_static_decoration_with_or_without_the_avatar(self):
        self.layer.change('effect', 'sakura')
        self.assertLessEqual(len(self.layer.weather.particles), 22)
        self.layer.weather.particles = []
        with patch('pane_animation.monotonic', return_value=self.layer.started+10):
            both = self.window.grab().toImage()
            self.layer.change('side', False)
            main_only = self.window.grab().toImage()
        self.layer.change('effect', 'off')
        bare = self.window.grab().toImage()
        self.assertEqual(both, bare)
        self.assertEqual(main_only, bare)

    def test_sakura_tracks_frame_deadlines_and_repaints_both_petal_locations(self):
        with patch('pane_animation.monotonic', return_value=10.0):
            self.layer.change('effect', 'sakura')
        self.assertEqual(self.layer.clock.timerType(), Qt.TimerType.PreciseTimer)
        bounds = self.layer.pane_shapes()[2]
        previous = self.layer.weather.petal_region(bounds, 0)
        with patch.object(self.layer, 'update') as repaint:
            for elapsed in (.017, .033, .05, .35):
                with patch('pane_animation.monotonic', return_value=10+elapsed):
                    self.layer.advance_weather()
                self.assertAlmostEqual(self.layer.petal_time, elapsed)
                self.assertIn(self.layer.clock.interval(), (16, 17))
                current = self.layer.weather.petal_region(bounds, elapsed)
                damage = repaint.call_args.args[0]
                self.assertEqual(damage, previous | current)
                self.assertFalse((QRegion(self.window.rect()) - damage).isEmpty())
                previous = current
        self.layer.change('effect','off')
        self.assertFalse(self.layer.clock.isActive())

    def test_sakura_only_draws_small_petals_at_all_times(self):
        weather = Weather('sakura')
        # A single particle makes bounding any extra foreground decoration unambiguous.
        weather.particles = [(.65, .13, .96, 1.15)]

        def frame(w, h, t):
            image = QImage(w, h, QImage.Format.Format_RGBA8888)
            image.fill(Qt.GlobalColor.transparent)
            with QPainter(image) as painter:
                painter.setOpacity(.65)
                weather.paint(painter, QRectF(image.rect()), t)
                self.assertAlmostEqual(painter.opacity(), .65)
            return Image.frombytes('RGBA', (w, h), bytes(image.constBits())).getchannel('A')

        for w, h in ((1400, 850), (375, 235), (245, 410)):
            visible = 0
            for time in (.12, 1, 2.5, 3.8, 10, 16, 17.2, 32):
                with self.subTest(window=(w, h), time=time):
                    alpha = frame(w, h, time)
                    self.assertLessEqual(alpha.getextrema()[1], 166)
                    if alpha.getbbox():
                        visible += 1
                        x, y, right, bottom = alpha.getbbox()
                        self.assertLessEqual(max(right-x, bottom-y), 19)
            self.assertGreaterEqual(visible, 5)

    def test_storm_varies_origin_height_and_number_of_streaks(self):
        strikes = [_strike_paths(1200, 760, seed) for seed in range(80)]
        self.assertEqual({len(paths) for paths in strikes}, {1, 2, 3})
        self.assertGreater(sum(len(paths) == 1 for paths in strikes), len(strikes)//2)
        starts = [paths[0].pointAtPercent(0) for paths in strikes]
        hits = [paths[0].currentPosition() for paths in strikes]
        self.assertTrue(any(p.y() == 0 for p in starts))
        self.assertTrue(any(p.y() > 120 for p in starts))
        self.assertTrue(any(p.x() in (0, 1200) for p in starts))
        self.assertTrue(all(start.y() < hit.y() < 760 for start, hit in zip(starts, hits)))
        self.assertGreater(max(p.y() for p in hits) - min(p.y() for p in hits), 380)

    def test_thunderstorm_has_one_quick_soft_white_flash_between_long_gaps(self):
        weather = Weather('storm')
        weather.storm_seed = 4
        weather.particles = []  # Isolate the light from the falling rain.

        def flash(t, opacity=1):
            image = QImage(240, 140, QImage.Format.Format_RGBA8888)
            image.fill(Qt.GlobalColor.transparent)
            with QPainter(image) as painter:
                painter.setOpacity(opacity)
                weather.paint(painter, QRectF(image.rect()), t)
            return Image.frombytes('RGBA', (240, 140), bytes(image.constBits()))

        self.assertIsNone(flash(2.69).getbbox())
        peak = flash(2.701)
        self.assertEqual(peak, flash(2.73))
        for channel in 'RGB':
            self.assertEqual(peak.getchannel(channel).getextrema(), (255,255))
        alpha = peak.getchannel('A')
        low, high = alpha.getextrema()
        self.assertGreater(low, 0)
        # The tip is already bright on the first frame. Most of the pane
        # gets only the diffuse white light.
        hit = weather.strike_paths[0].currentPosition().toPoint()
        self.assertGreater(alpha.getpixel((hit.x(),hit.y())), 65)
        self.assertLess(sum(alpha.histogram()[39:]), 240*140*.05)
        self.assertLess(flash(2.71, .5).getchannel('A').getextrema()[1], high*.7)
        self.assertLess(flash(2.86).getchannel('A').getextrema()[1], high*.15)
        self.assertIsNone(flash(3.03).getbbox())
        self.assertIsNone(flash(9).getbbox())

    def test_every_effect_moves_and_paints_only_its_foreground(self):
        def frame(weather, t):
            image = QImage(920,500,QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            with QPainter(image) as painter:
                weather.paint(painter,QRectF(image.rect()),t)
            return image
        for name in ('snow','sakura','rain','storm'):
            with self.subTest(name=name):
                weather = Weather(name)
                first = frame(weather,3.4)
                second = frame(weather,4.2)
                self.assertNotEqual(first,second)
                self.assertEqual(first.pixelColor(0,499).alpha(),0)
