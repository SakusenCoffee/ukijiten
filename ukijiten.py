#!/usr/bin/env python3
"""Transparent, always-on-top avatar dictionary using the existing Yomitan index."""
import html
from navbar_preferences import NAVBAR_ACTIONS, highlight_settings, navbar_color_history, navbar_layout
from entry_metadata import sources as metadata_sources, MetadataCache
from concurrent.futures import ThreadPoolExecutor
from reading_stats import ReadingStats, japanese_characters
from search_history import SearchHistory
from dictionary_detail import lookup_detail
from dictionary_groups import DictionaryGroups, METADATA_KEYS, dictionary_snapshot, lookup_sources, resolve_group
from dictionary_render import render_definition
from dictionary_media import DictionaryImages
from mokuro_browser_feed import MokuroBrowserFeed
from reading_history import query_history,delete_history,history_text
from stats_feed import StatsFeed
from anki_stats_feed import AnkiStatsFeed
from anki_insights import load_insights, kanji_options, clean_kanji_preferences
from stats_refresh import fetch_webdav, refresh_configured
from anime_watch import SERVICES as ANIME_SERVICES, import_watch_time
from stats_settings import StatsSettings, source_metrics
from learning_profiles import LearningProfiles
from anki_stats import available_decks, config_version
import copy
from import_assets import list_assets, import_path, remove as remove_import_asset
from browser_cloud import BrowserCloudConnection
from mokuro_cloud import connection_summary, disconnect_account, reset_interrupted_connections
import json
import os
import ctypes
import base64
from pathlib import Path
import re
import random
from media_catalog import MediaCatalog
from async_lookup import AsyncLookup
from hover_lookup import HoverLookup
from character_lookup import CharacterLookup, headword_markup, is_character
from translation import Translator, detect_language, load_models, connect_codex, translate
from image_editor import ImageEditDialog, export_edit, source_and_edit
from image_panes import AvatarPane, PaneBackground
from pane_animation import PaneAnimation, animation_settings
from image_ocr import ImageOcr
from manga_ocr import MangaOcr
from manga_overlay import MangaOverlay
from manga_reading import MangaReadingHistory
from screen_ocr import ScreenOcr
from capture_games import CaptureGames, profile_source
from image_edit_library import ImageEditLibrary
from popup_settings import PopupSettings, CONTENT_KEYS
from word_actions import WordActions
from word_audio import update_preferences as update_audio_preferences
from theme_library import ThemeLibrary, avatar_style
from PySide6.QtGui import QShortcut, QKeySequence
from entry_fonts import font_choices, normalize_font, normalize_entry_order
from lookup_layout import layout_settings, pane_groups, pane_views, slot_queries, slot_sizes, slot_views, valid_grid, weights
import subprocess
import shutil
import sqlite3
import sys
from uuid import uuid4
from time import monotonic
from font_presets import PARTS as ENTRY_COLOR_PARTS, color_preset, load_presets, edit_presets
from popup_clicks import PopupClicks
from desktop_support import application_icon, detect_desktop, blur_available
from dataclasses import replace

import shiboken6
from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QProcess, QPropertyAnimation, QVariantAnimation, QEasingCurve, QRect, QSaveFile, QSize, Qt, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QKeyEvent, QPainter, QPixmap, QRegion, QDesktopServices
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QColorDialog, QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QMenu, QPushButton, QSizeGrip, QGraphicsOpacityEffect, QSplitter, QSystemTrayIcon, QVBoxLayout, QWidget
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from anki_card_view import register_card_scheme
from web_menu import DictionaryView, LookupView
from app_paths import config_path, data_path, gsm_directory

from yomitan_goldendict import Window as DictionaryManager, connect, DB_PATH

if QApplication.instance() is None:
    register_card_scheme()

ROOT = Path(__file__).resolve().parent
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tif', '.tiff'}
IMAGE_MIME_TYPES = {'image/' + suffix[1:] for suffix in IMAGE_EXTENSIONS}
MAX_IMAGE_BYTES = 32 * 1024 * 1024
CONFIG_DIR = config_path('yomitan-floating')
CONFIG_FILE = CONFIG_DIR / 'settings.json'
STYLE_FILE = CONFIG_DIR / 'style.css'
DEFAULT_AVATAR = ROOT / 'assets/avatar.svg'
DEFAULT_CSS = (ROOT / 'floating_style.css').read_text(encoding='utf-8')
SOCKET_NAME = f'yomitan-floating-{os.getuid()}'
KWIN_RULES_FILE = config_path('kwinrulesrc')


def read_keep_above_rule():
    try:
        contents = KWIN_RULES_FILE.read_text(encoding='utf-8')
    except OSError:
        return False
    section = re.search(r'(?ms)^\[yomitan-floating-tray\]\s*\n(.*?)(?=^\[|\Z)', contents)
    if not section:
        return False
    values = dict(re.findall(r'(?m)^([^=\n]+)=(.*)$', section.group(1)))
    return values.get('above', '').strip().lower() == 'true'


def write_keep_above_rule(enabled):
    try:
        contents = KWIN_RULES_FILE.read_text(encoding='utf-8')
    except FileNotFoundError:
        contents = ''
    section = re.search(r'(?ms)^\[yomitan-floating-tray\]\s*\n(.*?)(?=^\[|\Z)', contents)
    if not section:
        import configparser
        rules = configparser.ConfigParser(interpolation=None, strict=False)
        rules.optionxform = str
        try: rules.read_string(contents)
        except configparser.Error as error: raise RuntimeError('Unable to read KWin window rules.') from error
        if not rules.has_section('General'): rules.add_section('General')
        ids = [item for item in rules.get('General','rules',fallback='').split(',') if item]
        if 'yomitan-floating-tray' not in ids: ids.append('yomitan-floating-tray')
        rules.set('General','rules',','.join(ids));rules.set('General','count',str(len(ids)))
        rules['yomitan-floating-tray'] = {'Description':'Ukijiten','title':'Ukijiten','titlematch':'1'}
        import io
        stream=io.StringIO();rules.write(stream,space_around_delimiters=False);contents=stream.getvalue()
        section = re.search(r'(?ms)^\[yomitan-floating-tray\]\s*\n(.*?)(?=^\[|\Z)', contents)
    body = section.group(1)
    above = f'above={str(enabled).lower()}'
    if re.search(r'(?m)^above=.*$', body):
        body = re.sub(r'(?m)^above=.*$', above, body, count=1)
    else:
        body = above + '\n' + body
    if not re.search(r'(?m)^aboverule=.*$', body):
        body = body.rstrip('\n') + '\naboverule=2\n'
    updated = contents[:section.start(1)] + body + contents[section.end(1):]
    KWIN_RULES_FILE.write_text(updated, encoding='utf-8')
    from PySide6.QtDBus import QDBusConnection,QDBusInterface,QDBusMessage
    interface=QDBusInterface('org.kde.KWin','/KWin','org.kde.KWin',QDBusConnection.sessionBus())
    interface.setTimeout(1000)
    reply=interface.call('reconfigure')
    if reply.type()==QDBusMessage.MessageType.ErrorMessage:
        raise RuntimeError(reply.errorMessage() or 'KWin did not reload its window rules.')


def kde_blur_function():
    """Use KDE's compositor to blur the desktop behind selected window regions."""
    try:
        library = ctypes.CDLL('libKF6WindowSystem.so.6')
        function = library._ZN14KWindowEffects16enableBlurBehindEP7QWindowbRK7QRegion
        function.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p)
        function.restype = None
        return function
    except (OSError, AttributeError):
        return None


KDE_BLUR = kde_blur_function()


def load_settings():
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    geometry = data.get('window_geometry')
    try:
        geometry = {key: int(geometry[key]) for key in ('x', 'y', 'width', 'height')}
        if geometry['width'] < 1 or geometry['height'] < 1:
            geometry = None
    except (TypeError, KeyError, ValueError):
        geometry = None
    avatar_right = bool(data.get('avatar_right', False))
    avatar_top = bool(data.get('avatar_top', False))
    split_orientation = data.get('split_orientation', 'horizontal')
    if split_orientation not in ('horizontal', 'vertical'):
        split_orientation = 'horizontal'
    try:
        splitter_ratio = max(0.1, min(0.9, float(data.get('splitter_ratio', 350 / 990))))
    except (TypeError, ValueError):
        splitter_ratio = 350 / 990
    if 'splitter_ratio' in data and data.get('splitter_ratio_mode') != 'avatar':
        avatar_is_second = (split_orientation == 'horizontal' and avatar_right) or (
            split_orientation == 'vertical' and not avatar_top)
        if avatar_is_second:
            splitter_ratio = 1 - splitter_ratio
    return {'avatar': data.get('avatar', str(DEFAULT_AVATAR)),
            'animation': animation_settings(data.get('animation')),
            'background_image': data.get('background_image', ''),
            'background_folder': data.get('background_folder', ''),
            'background_crossfade': bool(data.get('background_crossfade', False)) and int(data.get('background_fade_ms',600)) > 0,
            'background_fade_ms': max(0, min(10000, int(data.get('background_fade_ms', 600)))) if data.get('background_crossfade', False) else 0,
            'background_order': data.get('background_order', 'default') if data.get('background_order') in ('default', 'reverse', 'random') else 'default',
            'avatar_crossfade': bool(data.get('avatar_crossfade', True)) and int(data.get('avatar_fade_ms',600)) > 0,
            'avatar_fade_ms': max(0, min(10000, int(data.get('avatar_fade_ms', 600)))) if data.get('avatar_crossfade', True) else 0,
            'avatar_folder': data.get('avatar_folder', ''),
            'avatar_seconds': max(1, min(86400, int(data.get('avatar_seconds', int(data.get('avatar_seconds', 5)) * 60)))),
            'background_seconds': max(1, min(86400, int(data.get('background_seconds', 300)))),
            'avatar_order': data.get('avatar_order', 'default') if data.get('avatar_order', 'default') in ('default', 'reverse', 'random') else 'default',
            'avatar_right': avatar_right,
            'avatar_enabled':bool(data.get('avatar_enabled',True)),
            'avatar_hidden':bool(data.get('avatar_hidden',False)),
            **{key:max(-100,min(100,int(data.get(key,0)))) for key in ('avatar_offset_x','avatar_offset_y')},
            'background_hidden':bool(data.get('background_hidden',False)),
            **{key:bool(data.get(key,False)) for key in ('avatar_fill_pane','avatar_mirror_x','avatar_mirror_y','avatar_auto_mirror_sides','avatar_auto_mirror_vertical','background_mirror_x','background_mirror_y','background_auto_mirror_sides','background_auto_mirror_vertical')},
            'avatar_top': avatar_top,
            'split_orientation': split_orientation,
            'avatar_vertical_position': data.get('avatar_vertical_position', 'bottom')
            if data.get('avatar_vertical_position', 'bottom') in ('top', 'bottom') else 'bottom',
            'panel_opacity': max(0, min(100, int(data.get('panel_opacity', 0)))),
            'panel_darkness': max(0, min(100, int(data.get('panel_darkness', 0)))),
            'custom_text_color':data.get('custom_text_color','#ffffff') if re.fullmatch(r'#[0-9a-fA-F]{6}',str(data.get('custom_text_color','#ffffff'))) else '#ffffff',
            'text_color_mode': data.get('text_color_mode') if data.get('text_color_mode') in ('automatic','black','white','custom') else ('automatic' if data.get('auto_text_contrast',True) else 'white'),
            'panel_color': data.get('panel_color','#000000') if re.fullmatch(r'#[0-9a-fA-F]{6}',str(data.get('panel_color','#000000'))) else '#000000',
            'blur_px': max(0,min(40,int(data.get('blur_px',0)))),
            'keep_above':bool(data.get('keep_above',False)),
            'avatar_blur': bool(data.get('avatar_blur', False)),
            'avatar_background_opacity': max(0, min(100, int(data.get(
                'avatar_background_opacity', data.get('avatar_opacity', 0))))),
            'avatar_background_color':data.get('avatar_background_color','#000000') if re.fullmatch(r'(?:#[0-9a-fA-F]{6})?',str(data.get('avatar_background_color','#000000'))) else '#000000',
            **{key:max(0,min(40,int(data.get(key,0)))) for key in ('dictionary_image_blur','avatar_image_blur')},
            'dictionary_image_opacity':max(0,min(100,int(data.get('dictionary_image_opacity',100)))),
            'avatar_image_opacity':max(0,min(100,int(data.get('avatar_image_opacity',100)))),
            **{key:max(0,min(120,int(data.get(key,23)))) for key in ('avatar_corner_radius','dictionary_corner_radius')},
            **{key:data.get(key,'all') if data.get(key,'all') in ('all','top','bottom','left','right','sides','none') or re.fullmatch(r'corners:[01]{4}',str(data.get(key,''))) else 'all' for key in ('avatar_corner_mode','dictionary_corner_mode')},
            **{'background_show_'+pane:bool(data.get('background_show_'+pane,True)) for pane in ('dictionary','popup','stats','translation','settings')},
            'search_as_you_type': True,
            'definition_search_used': bool(data.get('definition_search_used', False)),
            'navbar_auto_hide': bool(data.get('navbar_auto_hide',False)),
            'navbar_layout': navbar_layout(data.get('navbar_layout')),
            'navbar_color_history': navbar_color_history(data.get('navbar_color_history')),
            **layout_settings(data),
            'lookup_ratio': max(.15,min(.85,float(data.get('lookup_ratio',.5)))),
            'entry_override_theme':bool(data.get('entry_override_theme',False)),
            **{'entry_override_'+part:bool(data.get('entry_override_'+part,False)) for part in ENTRY_COLOR_PARTS},
            **{'entry_color_'+part:data.get('entry_color_'+part,'#ffffff') if re.fullmatch(r'#[0-9a-fA-F]{6}',str(data.get('entry_color_'+part,'#ffffff'))) else '#ffffff' for part in ENTRY_COLOR_PARTS},
            'vertical_entries':bool(data.get('vertical_entries',False)),
            'entry_column_characters':max(4,min(80,int(data.get('entry_column_characters',24)))),
            **{key:max(0,min(100,float(data.get(key,default)))) for key,default in (('entry_position_horizontal',0),('entry_position_vertical',100))},
            'font_family': normalize_font(data.get('font_family', '')),
            'font_presets':load_presets(data.get('font_presets',[])),
            'entry_order':normalize_entry_order(data.get('entry_order_vertical' if data.get('vertical_entries',False) else 'entry_order_horizontal',data.get('entry_order'))),
            'entry_order_horizontal':normalize_entry_order(data.get('entry_order_horizontal',data.get('entry_order') if not data.get('vertical_entries',False) else None)),
            'entry_order_vertical':normalize_entry_order(data.get('entry_order_vertical',data.get('entry_order') if data.get('vertical_entries',False) else None)),
            **{key:max(8,min(72,int(data.get(key,default)))) for key,default in {'font_headword':28,'font_reading':14,'font_definition':15,'font_example':15,'font_frequency':12,'font_pitch':14}.items()},
            'window_geometry': geometry,
            'splitter_ratio': splitter_ratio,
            'splitter_ratio_mode': 'avatar',
            'auto_fade': bool(data.get('auto_fade', True)),
            'fade_avatar': bool(data.get('fade_avatar', False)),
            'fade_only_when_inactive': True,
            'fade_delay_ms': max(100, min(30000, int(data.get('fade_delay_ms', 1000)))),
            'avatar_reveal_hover': bool(data.get('avatar_reveal_hover', True)),
            'avatar_reveal_click': data['avatar_reveal_click'] if data.get('avatar_reveal_click') in ('off', 'click', 'double') else 'off',
            'fade_in_ms': max(0, min(10000, int(data.get('fade_in_ms', 400)))),
            'fade_out_ms': max(0, min(10000, int(data.get('fade_out_ms', 420))))}


def send_to_instance(query, prompt=False):
    socket = QLocalSocket()
    socket.connectToServer(SOCKET_NAME)
    if not socket.waitForConnected(200):
        return False
    socket.write((json.dumps({'query': query, 'prompt': prompt}, ensure_ascii=False) + '\n').encode('utf-8'))
    socket.waitForBytesWritten(1000)
    socket.disconnectFromServer()
    return True


def load_css():
    try:
        return STYLE_FILE.read_text(encoding='utf-8')
    except OSError:
        return ''


class ResizeEdge(QWidget):
    def __init__(self, owner, edges, cursor):
        super().__init__(owner)
        self.owner = owner
        self.edges = edges
        self.setCursor(cursor)
        self.setStyleSheet('background: transparent;')

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.owner.isActiveWindow():
            handle = self.owner.windowHandle()
            if handle and handle.startSystemResize(self.edges):
                event.accept()
                return
        event.ignore()


class Bridge(QObject):
    lookup_results = Signal(int, str, str)
    lookup_detail_ready = Signal(int, int, str)
    stats_opened = Signal(str, str)
    stats_updated = Signal(str)
    anki_state = Signal(str)
    webdav_checked = Signal(str, str)
    stats_insights = Signal(str, str)
    manga_area_preview = Signal(str)
    capture_opened = Signal(str)
    capture_updated = Signal(str, str)
    word_reply = Signal(str, str)
    word_target_changed = Signal(str)
    theme_changed = Signal(str)
    frame_changed = Signal(str)
    popup_content = Signal(str, str, bool, str)
    popup_appearance = Signal(str)
    entry_image_ready = Signal(str, str)

    @Slot(str, int, str)
    def entry_image(self, ticket, dictionary_id, member):
        if not self.owner.popup_config.values['entry_images'] or len(member) > 1024:
            self.entry_image_ready.emit(ticket, '')
            return
        row = self.owner.db.execute('SELECT path FROM dictionaries WHERE id=?', (dictionary_id,)).fetchone()
        if not row or not row[0]:
            self.entry_image_ready.emit(ticket, '')
            return
        self.image_idle.start()
        task = self.image_pool.submit(self.images.read, row[0], member)

        def reply(result):
            try:
                if not result.cancelled():
                    self.entry_image_ready.emit(ticket, result.result() if not result.exception() else '')
            except RuntimeError:
                pass  # The application has already closed.

        task.add_done_callback(reply)

    @Slot(str)
    def entry_website(self, href):
        url = QUrl(href, QUrl.ParsingMode.StrictMode)
        if (self.owner.popup_config.values['web_links'] and len(href) <= 8192 and url.isValid()
                and url.scheme() in ('https', 'http') and url.host() and not url.userInfo()):
            QDesktopServices.openUrl(url)

    @Slot(str)
    def popup_entry_link(self, word):
        if self.owner.popup_config.values['entry_links'] and word and len(word) <= 8192:
            self.owner.hide_hover_popup()
            self.owner.web.page().runJavaScript('followEntryLink(' + json.dumps(word) + ')')

    @Slot()
    def popup_connected(self):
        if self.owner.hover_popup is not None:
            self.owner.popup_ready = True
            self.owner.update_popup_content()

    @Slot(int)
    def preview_animation_opacity(self, value):
        self.owner.pane_animation.preview_opacity = max(0, min(100, value))
        self.owner.pane_animation.sync()

    @Slot(str, str, result=str)
    def animation_command(self, action, raw):
        animation = self.owner.pane_animation
        try:
            animation.change(action, json.loads(raw))
            return json.dumps({'state': animation.settings})
        except (ValueError, OSError, TypeError) as error:
            return json.dumps({'state': animation.settings, 'error': str(error)})

    @Slot(str, str, result=str)
    def theme_command(self, action, raw):
        library = self.owner.themes
        try:
            if action == 'state':
                return json.dumps(library.choices())
            if action == 'styles':
                return json.dumps(library.styles())
            if action not in ('frame', 'load', 'select', 'remove', 'reset'):
                raise ValueError('Unknown theme action.')
            previous = library.frame('dictionary')['key'] if action in ('select', 'load') else None
            result = library.change(action, json.loads(raw), choices_only=True)
            if action == 'frame':
                self.frame_changed.emit(json.dumps(result))
            else:
                styles = library.styles()
                if (previous and previous != library.frame('dictionary')['key']
                        and self.owner.settings['entry_override_theme']
                        and '--ui-entry-headword' in styles.get('dictionary', styles['base'])):
                    # Choosing a new dictionary palette activates it. Keep all
                    # saved swatches and switches for the Theme colors toggle.
                    self.owner.update_preference('entry_override_theme', False)
                self.theme_changed.emit(json.dumps(styles))
            return json.dumps(result)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            return json.dumps({'error': str(error)})

    @Slot(str)
    def panel_shape(self, raw):
        values = json.loads(raw)
        if (isinstance(values, list) and len(values) == 7 and
                all(type(v) in (int, float) and 0 <= v <= 4096 for v in values[:6]) and
                re.fullmatch('corners:[01]{4}', str(values[6]))):
            values[4] = self.owner.web.zoomFactor()
            self.owner.panel_shape = values
            self.owner.apply_background_blur()

    @Slot(str)
    def avatar_css(self, raw):
        try:
            properties = json.loads(raw)
            if isinstance(properties, dict):
                self.owner.avatar.set_css_values(avatar_style(properties))
        except (OSError, TypeError, ValueError):
            return

    @Slot(str, str, str)
    def word_action(self, token, action, payload):
        self.owner.word_actions.request(token, action, payload)

    @Slot(str, result=str)
    def save_word_preferences(self, raw):
        try:
            changes = json.loads(raw)
            saved = update_audio_preferences(CONFIG_DIR, changes, self.owner.dictionary_sources.values['anki'])
            if 'anki_target' in changes:
                self.word_target_changed.emit(saved['anki_target'])
        except (ValueError, TypeError, OSError) as error:
            return str(error)
        return ''

    @Slot(result=str)
    def choose_audio_directory(self):
        return QFileDialog.getExistingDirectory(self.owner, 'Choose a recording folder or user_files collection')

    @Slot(result=str)
    def import_yomitan_format(self):
        from yomitan_profile import LIMIT, imported_settings, parse_profile, queue_import, term_formats
        path, _ = QFileDialog.getOpenFileName(self.owner, 'Load Yomitan settings', '', 'Yomitan settings (*.json)')
        if not path:
            return ''
        try:
            with Path(path).open('rb') as stream:
                raw = stream.read(LIMIT + 1)
            if len(raw) > LIMIT:
                return json.dumps({'error': 'The Yomitan settings file is too large.'})
            profile = parse_profile(raw)
            if not term_formats(profile):
                return json.dumps({'error': 'No term card formats found in this file.'})
            settings = imported_settings(profile)
            sync = self.owner.screen_ocr.yomitan_resources() is not None
            if sync:
                queue_import(CONFIG_DIR, settings)
            return json.dumps({'formats': term_formats(settings), 'sync': sync})
        except OSError:
            return json.dumps({'error': 'Could not read or save the Yomitan settings.'})
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            return json.dumps({'error': 'Choose a valid Yomitan settings export.'})

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.images = DictionaryImages()
        self.image_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='dictionary-images')
        self.image_idle = QTimer(self, singleShot=True, interval=15000)
        self.image_idle.timeout.connect(lambda: self.image_pool.submit(self.images.close))
        QApplication.instance().aboutToQuit.connect(self.close_images)

    def close_images(self):
        self.image_idle.stop()
        self.image_pool.submit(self.images.close)
        self.image_pool.shutdown(wait=False)

    @Slot(str)
    def search(self, query):
        self.owner.history_requests[0]=query.strip()
        self.owner.search(query)

    @Slot(str)
    def ocr_image(self, image_data):
        self.owner.handle_ocr_data_url(image_data)

    @Slot(str)
    def search_secondary(self,query):
        self.owner.history_requests[1]=query.strip()
        self.owner.secondary_query=query.strip()
        self.owner.secondary_worker.submit(self.owner.secondary_query)

    @Slot(int, str)
    def search_pane(self, pane_id, query):
        self.owner.history_requests[pane_id]=query.strip()
        self.owner.search_extra_pane(pane_id, query)

    @Slot(bool, int, result=str)
    def search_history(self, oldest, offset):
        return json.dumps(self.owner.search_history.page(oldest, offset), ensure_ascii=False)

    @Slot()
    def settings(self):
        self.owner.open_settings()

    @Slot(str, str, result=str)
    def lookup_view(self, view, identifier):
        try:
            return json.dumps({'args': self.owner.lookup_view_arguments(view, identifier)}, ensure_ascii=False)
        except ValueError as error:
            return json.dumps({'error': str(error)})

    @Slot(str, str)
    def choose_color(self, scope, displayed=''):
        self.owner.choose_color(scope, displayed)

    @Slot()
    def reading_stats(self):
        self.owner.open_reading_stats()

    @Slot()
    def open_anki_reviewer(self):
        self.owner.open_anki_reviewer()

    @Slot(str, str, str)
    def anki_review(self, token, action, raw):
        try:
            data = json.loads(raw)
            if token and isinstance(data, dict):
                self.owner.anki_action(token, action, data)
        except (TypeError, ValueError, KeyError, OverflowError):
            return

    @Slot()
    def translation(self):
        self.owner.open_translation()

    @Slot()
    def screen_ocr_open(self):
        self.owner.open_screen_ocr()

    @Slot(str)
    def screen_ocr_action(self, action):
        if action == 'choose_cursor':
            path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose cursor image', '',
                                                  'Images (*.png *.webp *.jpg *.jpeg *.gif *.bmp *.ico)')
            if path:
                self.owner.screen_ocr.gamepad.choose_image(path)
            return
        if action == 'yomitan' and self.owner.screen_ocr.local_overlay:
            self.owner.open_popup_settings()
            return
        self.owner.screen_ocr.next_action(action)

    @Slot(str)
    def screen_ocr_save(self, settings):
        self.owner.screen_ocr.save(settings)

    @Slot()
    def manga_ocr_open(self):
        self.owner.open_manga_ocr()

    @Slot(str, result=str)
    def manga_ocr_result(self, identifier):
        result = self.owner.manga_ocr.result
        return json.dumps(result if result and result['id'] == identifier else None)

    @Slot(str)
    def manga_ocr_action(self, payload):
        try:
            request = json.loads(payload)
        except ValueError:
            return
        if isinstance(request, dict):
            if request.get('action') == 'scan_clipboard':
                self.owner.scan_manga_clipboard()
                return
            self.owner.manga_ocr.command(request)

    @Slot(str)
    def capture_game_action(self, payload):
        request = {}
        try:
            request = json.loads(payload)
            if 'learner' in request:
                self.owner.require_profile(request['learner'])
            if request['action'] in ('library', 'profile_catalog', 'delete_library', 'stats_games'):
                request['gsm_path'] = self.owner.profile_gsm_path()
            elif request['action'] == 'metadata_link':
                url = QUrl(request.get('url', ''))
                if url.scheme() == 'https' and url.host() in ('vndb.org', 'jiten.moe', 'store.steampowered.com') and not url.userInfo():
                    QDesktopServices.openUrl(url)
                return
            elif request['action'] == 'cover':
                path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose game cover', '', 'Images (*.png *.jpg *.jpeg *.webp *.bmp)')
                if not path:
                    self.owner.capture_games.respond(request.get('token'))
                    return
                request['path'] = path
            elif request['action'] == 'preview_cover_file':
                self.owner.capture_cover_picker = True
                try:
                    path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose a game cover', '',
                        'Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.avif *.tif *.tiff);;All files (*)',
                        options=QFileDialog.Option.DontUseNativeDialog)
                finally:
                    self.owner.capture_cover_picker = False
                if not path:
                    self.owner.capture_games.respond(request.get('token'))
                    return
                request['path'] = path
            self.owner.capture_games.command(request)
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
            self.owner.capture_games.respond(request.get('token'), error=str(error))

    @Slot(str)
    def capture_game_history(self, identifier):
        if not identifier or identifier not in self.owner.capture_games.profiles:
            return
        self.owner.open_reading_stats(profile_source(identifier))

    @Slot(str, result=str)
    def translation_save(self, payload):
        try:return json.dumps(self.owner.translator.settings.save(json.loads(payload)))
        except (ValueError,TypeError,KeyError) as error:return json.dumps({'error':str(error)})

    @Slot(str,str)
    def translation_detect(self, identifier, text):
        self.owner.translator.submit(self.translation_job('detect', identifier),identifier,detect_language,text[:6000])

    @Slot(str)
    def translation_models(self, identifier):
        provider,profile=self.owner.translator.settings.profile()
        self.owner.translator.submit(self.translation_job('models', identifier),identifier,lambda:{'models':load_models(provider,profile)})

    @Slot(str,str,str)
    def translation_run(self, identifier, text, target):
        self.owner.translator.submit(self.translation_job('translate', identifier),identifier,translate,self.owner.translator.settings,text,target,cancellable=True)

    @staticmethod
    def translation_job(kind, identifier):
        match = re.fullmatch(r'(\d+)-\d+-\d+', identifier)
        return f'{kind}:{match[1]}' if match else kind

    @Slot()
    def translation_cancel(self):
        self.owner.translator.cancel()

    @Slot(str)
    def translation_cancel_pane(self, pane):
        if pane.isdecimal():
            self.owner.translator.cancel('translate:' + pane)

    @Slot(str)
    def translation_codex_connect(self, identifier):
        self.owner.translator.submit('account',identifier,connect_codex,self.owner.translator.settings,cancellable=True)

    @Slot(result=str)
    def translation_codex_disconnect(self):
        self.owner.translator.settings.set_codex(False)
        return json.dumps(self.owner.translator.settings.public())

    @Slot(str)
    def translation_copy(self, text):
        QApplication.clipboard().setText(text)

    @Slot(str, result=str)
    def stats_profile(self, payload):
        try:
            self.owner.change_learning_profile(json.loads(payload))
            return json.dumps({'ok': True})
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
            return json.dumps({'error': str(error)})

    @Slot(str, result=str)
    def stats_add_entry(self, payload):
        try:
            entry = json.loads(payload)
            if 'learner' in entry:
                self.owner.require_profile(entry['learner'])
            self.owner.stats_store.add_manual_entry(entry['characters'], entry['hours'], entry['minutes'],
                entry.get('description', ''), entry.get('day'), entry.get('identifier'))
            self.owner.stats_refresh_notice = ''
            self.owner.refresh_reading_stats()
            return json.dumps({'ok': True})
        except (ValueError, KeyError, TypeError) as error:
            return json.dumps({'error': str(error)})

    @Slot()
    def stats_refresh(self):
        self.owner.refresh_external_stats()

    @Slot(str,result=str)
    def stats_history_query(self,payload):
        try:
            request=json.loads(payload)
            if not isinstance(request,dict):raise ValueError('Invalid history request.')
            return json.dumps(query_history(self.owner.stats_store,request),ensure_ascii=False)
        except (ValueError,TypeError,OverflowError) as error:return json.dumps({'error':str(error)})

    @Slot(str,result=str)
    def stats_history_text(self,key):
        try:
            configured=self.owner.source_settings.values['gsm_history']['path']
            paths=[configured] if configured else []
            if self.owner.learning_profiles.active == 'main':
                root=gsm_directory()
                paths.extend(str(path) for pattern in ('*.db','*.sqlite3','data/*.db') for path in root.glob(pattern))
            return json.dumps(history_text(self.owner.stats_store,key,paths),ensure_ascii=False)
        except (ValueError,TypeError,OSError) as error:return json.dumps({'error':str(error)})

    @Slot(str,result=str)
    def stats_history_delete(self,payload):
        if self.owner.stats_import_future or self.owner.stats_refresh_future:return json.dumps({'error':'Wait for the current import to finish.'})
        try:
            selection=json.loads(payload)
            if not isinstance(selection,dict):raise ValueError('Invalid history selection.')
            result=delete_history(self.owner.stats_store,selection);self.owner.refresh_reading_stats()
            return json.dumps(dict(ok=True,**result))
        except (ValueError,TypeError,KeyError) as error:return json.dumps({'error':str(error)})

    @Slot(str)
    def stats_anki_insights(self, request_id):
        self.owner.load_anki_insights(request_id)

    @Slot(str, result=str)
    def stats_kanji_preferences(self, payload):
        try:
            values=clean_kanji_preferences(json.loads(payload),self.owner.kanji_grid_preferences())
            self.owner.stats_store.set_preference('kanji_grid_options',values)
            return json.dumps({'ok':True})
        except (ValueError,TypeError) as error:return json.dumps({'error':str(error)})

    @Slot()
    def stats_import(self):
        self.owner.import_reading_stats()

    @Slot(str, str, result=str)
    def stats_import_anime(self, service, profile):
        if service not in ANIME_SERVICES:
            return json.dumps({'error': 'Unknown anime service.'})
        if self.owner.stats_import_future or self.owner.stats_refresh_future:
            return json.dumps({'error': 'Wait for the current import to finish.'})
        filename = None
        if not profile:
            filters = 'Anime statistics (*.json *.xml *.xml.gz)' if service == 'myanimelist' else 'AniList statistics (*.json)'
            filename, _ = QFileDialog.getOpenFileName(self.owner, 'Import ' + ANIME_SERVICES[service], '', filters)
            if not filename:
                return json.dumps({'cancelled': True})
        started = self.owner.start_stats_import(
            lambda store: import_watch_time(store, service, profile=profile, filename=filename), service)
        return json.dumps({'started': True} if started else {'error': 'Wait for the current import to finish.'})

    @Slot(str, result=str)
    def stats_remove_anime(self, service):
        if service not in ANIME_SERVICES:
            return json.dumps({'error': 'Unknown anime service.'})
        if self.owner.stats_import_future or self.owner.stats_refresh_future:
            return json.dumps({'error': 'Wait for the current import to finish.'})
        with self.owner.stats_store.db:
            self.owner.stats_store.db.execute('DELETE FROM anime_watch_time WHERE service=?', (service,))
        self.owner.refresh_reading_stats()
        return json.dumps({'ok': True})

    @Slot(bool)
    def stats_capture(self, enabled):
        values = copy.deepcopy(self.owner.source_settings.values)
        values['gsm']['enabled'] = enabled
        self.owner.source_settings.save(values)
        self.owner.stats_feed.toggle(enabled)

    @Slot(str, result=str)
    def stats_save_sources(self, payload):
        try:
            values = json.loads(payload)
            if 'learner' in values:
                self.owner.require_profile(values.pop('learner'))
            previous = self.owner.source_settings.values
            self.owner.source_settings.save(values)
            self.owner.configure_stats_sources(previous)
            return json.dumps({'ok': True, 'settings': self.owner.source_settings.public()})
        except (ValueError, TypeError, KeyError, OSError) as error:
            return json.dumps({'error': str(error)})

    @Slot(str, str)
    def check_webdav(self, request_id, payload):
        # Read the same file Refresh uses without changing settings or the ledger.
        from PySide6.QtCore import QThreadPool
        try:
            config = self.owner.source_settings.webdav_connection(json.loads(payload))
        except (ValueError, TypeError, KeyError) as error:
            self.webdav_checked.emit(request_id, str(error))
            return

        def check():
            try:
                fetch_webdav(config)
                message = 'Connected. Reading history is accessible.'
            except ValueError as error:
                message = str(error)
            except Exception:
                message = 'Could not read WebDAV history.'
            try:
                self.webdav_checked.emit(request_id, message)
            except RuntimeError:
                pass  # The window closed while the request was in progress.
        QThreadPool.globalInstance().start(check)

    @Slot(str)
    def stats_load_decks(self, payload):
        self.owner.load_stats_decks(payload)

    @Slot(str, result=str)
    def stats_pick_files(self, source):
        if source not in ('anki', 'gsm_history', 'mokuro', 'files','ttsu','jpdb','renshuu'):
            return '[]'
        filters = {'anki': 'Anki collections (*.anki2)', 'gsm_history': 'GSM database (*.db *.sqlite3)',
                   'mokuro': 'Mokuro history (*.json)', 'files': 'Reading history (*.csv *.json *.txt *.zip)',
                   'ttsu':'Ttsu statistics (*.json *.zip)','jpdb':'JPDB reviews (*.json)','renshuu':'Renshuu heatmap (*.json)'}
        if source != 'anki' and (self.owner.stats_import_future or self.owner.stats_refresh_future):
            return json.dumps({'error': 'Wait for the current import to finish.'})
        if source == 'gsm_history':
            path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose GSM database', '', filters[source])
            paths = [path] if path else []
        else:
            paths, _ = QFileDialog.getOpenFileNames(self.owner, 'Choose source files', '', filters[source])
        if paths and source != 'anki':
            if not self.owner.start_stats_import(lambda store: sum(import_path(store, p, source) for p in paths)):
                return json.dumps({'error': 'Wait for the current import to finish.'})
        return json.dumps(paths)

    @Slot(str,result=str)
    def stats_pick_import_folder(self,source):
        if source!='ttsu':return ''
        return QFileDialog.getExistingDirectory(self.owner,'Choose Ttsu export folder')

    @Slot(str)
    def stats_open_site(self,source):
        urls={'ttsu':'https://reader.ttsu.app/manage','jpdb':'https://jpdb.io/settings','renshuu':'https://www.renshuu.org/settings'}
        if source in urls:QDesktopServices.openUrl(QUrl(urls[source]))

    @Slot(str, result=str)
    def stats_remove_manual(self, identifier):
        if not identifier.startswith('manual:'):
            return json.dumps({'error':'Manual entry not found.'})
        with self.owner.stats_store.db:
            self.owner.stats_store.db.execute("DELETE FROM readings WHERE key=? AND kind='manual'",(identifier,))
        self.owner.refresh_reading_stats()
        return json.dumps({'ok':True})

    @Slot(str, result=str)
    def stats_remove_file(self, identifier):
        if self.owner.stats_import_future or self.owner.stats_refresh_future:
            return json.dumps({'error':'Wait for the current import to finish.'})
        try:
            asset=remove_import_asset(self.owner.stats_store,identifier)
            values=copy.deepcopy(self.owner.source_settings.values)
            kind,path=asset['kind'],asset['path']
            if kind in ('files','mokuro','ttsu','jpdb','renshuu'):
                for source in ('files','mokuro','ttsu','jpdb','renshuu'):
                    values[source]['paths']=[item for item in values[source]['paths'] if str(Path(item).expanduser().resolve())!=path]
            if kind=='gsm_history' and values[kind]['path']==path:
                values[kind].update(enabled=False, path='')
            if kind=='mokuro' and path:
                folder=values['mokuro']['local_folder']['path']
                if folder and Path(path) in (Path(folder).expanduser()/'volume-data.json',Path(folder).expanduser()/'mokuro-reader/volume-data.json'):
                    values['mokuro']['local_folder']['enabled']=False
            if identifier.startswith('cloud:'):
                provider=identifier.split(':',1)[1]
                if provider in values['mokuro']:values['mokuro'][provider]['enabled']=False
            self.owner.source_settings.save(values)
            self.owner.refresh_reading_stats()
            return json.dumps({'ok':True,'files':list_assets(self.owner.stats_store),'settings':self.owner.source_settings.public()})
        except (ValueError,OSError) as error:
            return json.dumps({'error':str(error)})

    @Slot(str)
    def stats_cloud_connect(self, provider):
        self.owner.start_cloud_connection(provider)

    @Slot(str, result=str)
    def stats_cloud_disconnect(self, provider):
        if provider not in ('google_drive','mega','onedrive','webdav'):
            return json.dumps({'error':'Unknown provider.'})
        if self.owner.stats_refresh_future:
            return json.dumps({'error':'Wait for Refresh to finish, then disconnect.'})
        active=self.owner.cloud_connections.pop(provider,None)
        if active:active.close()
        self.owner.refresh_auth_queue=[]
        self.owner.refresh_auth_succeeded=False
        values=copy.deepcopy(self.owner.source_settings.values)
        if provider=='webdav':
            values['mokuro']['webdav']={'enabled':False,'webdav_server_url':'','webdav_username':'','webdav_password':'','webdav_token':''}
        else:
            disconnect_account(self.owner.stats_dir,provider)
            values['mokuro'][provider]['enabled']=False
        self.owner.source_settings.save(values)
        self.owner.refresh_reading_stats()
        return json.dumps({'connections':connection_summary(self.owner.stats_dir),'settings':self.owner.source_settings.public()})

    @Slot(result=str)
    def stats_pick_folder(self):
        return QFileDialog.getExistingDirectory(self.owner,'Choose Mokuro folder')

    @Slot(str, str, str, str, result=str)
    def entry_color_preset(self, action, identifier, before, displayed='{}'):
        try:
            settings = self.owner.settings
            if action == 'save':
                # A theme may resolve different colors for light and dark
                # panes. Snapshot the swatches without changing preferences.
                colors = json.loads(displayed)
                if not isinstance(colors, dict):
                    raise ValueError('Invalid entry colors.')
                settings = settings.copy()
                for part in ENTRY_COLOR_PARTS:
                    color = colors.get(part)
                    if isinstance(color, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                        settings['entry_color_'+part] = color
                        settings['entry_override_'+part] = True
            result = color_preset(CONFIG_DIR, settings, action, identifier, before)
            if 'values' in result:
                if self.owner.themes.has_entry_palette():
                    result['values']['entry_override_theme'] = True
                self.owner.settings.update(result['values'])
                self.owner.save_preferences()
                self.owner.update_popup_appearance()
            return json.dumps(result)
        except (OSError, ValueError) as error:
            return json.dumps({'error': str(error)})

    @Slot(str,str,result=str)
    @Slot(str,str,str,result=str)
    def font_preset(self,action,identifier,groups_payload='["color"]'):
        try:
            groups=json.loads(groups_payload)
            if not isinstance(groups,list):raise ValueError('Invalid preset selection.')
            presets,values=edit_presets(self.owner.settings.get('font_presets',[]),self.owner.settings,action,identifier,groups)
            self.owner.settings['font_presets']=presets
            if values:self.owner.apply_preset_values(values)
            self.owner.save_preferences()
            if values:self.owner.update_popup_appearance()
            return json.dumps({'presets':presets,'values':self.owner.settings if values else None})
        except ValueError as error:
            return json.dumps({'error':str(error)})

    @Slot(str, str)
    def preference(self, key, value):
        self.owner.update_preference(key, json.loads(value))

    @Slot()
    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose avatar image',
            source_and_edit(self.owner.settings['avatar'])[0], 'Images (*.png *.gif *.webp *.jpg *.jpeg)')
        if path:
            self.owner.edit_image(path,'avatar')

    @Slot(str)
    def edit_current_image(self,kind):
        if kind not in ('avatar','background'):return
        path=self.owner.settings['avatar' if kind=='avatar' else 'background_image']
        if path and Path(path).is_file():self.owner.edit_image(path,kind,keep_folder=True)

    @Slot(str, bool)
    def edit_border_image(self, side, choose):
        self.owner.edit_border_image(side, choose)

    @Slot(str, str, bool, result=str)
    def edit_navbar_icon(self, identifier, icons, replace_image):
        return json.dumps(self.owner.edit_navbar_icon(identifier, json.loads(icons), replace_image))

    @Slot(str, result=bool)
    def configure_navbar_command(self, identifier):
        return self.owner.configure_navbar_command(identifier)

    @Slot(str)
    def run_navbar_command(self, identifier):
        self.owner.run_navbar_command(identifier)

    @Slot()
    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self.owner, 'Choose avatar folder',
            self.owner.settings['avatar_folder'])
        if folder:
            self.owner.update_preference('avatar_folder', folder)

    @Slot()
    def remove_background(self):
        self.owner.background_timer.stop()
        self.owner.background_files = []
        self.owner.background_index = -1
        self.owner.settings['background_folder'] = ''
        self.owner.set_background('')

    @Slot(str)
    def remove_image(self, kind):
        if kind == 'background':
            self.remove_background()
        elif kind == 'avatar':
            self.owner.avatar_timer.stop()
            self.owner.avatar_files=[]
            self.owner.avatar_index=-1
            self.owner.settings['avatar']=''
            self.owner.settings['avatar_folder']=''
            self.owner.update_preference('avatar_hidden',True)

    @Slot(bool)
    def choose_background(self, folder):
        if folder:
            path = QFileDialog.getExistingDirectory(self.owner, 'Choose pane background folder', self.owner.settings['background_folder'])
            if path:
                files = self.owner.media_catalog.files(path)
                if not files:
                    QMessageBox.information(self.owner, 'No images', 'This folder contains no supported images.')
                    return
                self.owner.settings['background_folder'] = path
                self.owner.background_files = files
                self.owner.order_background_files()
                self.owner.background_index = -1
                self.owner.settings['background_hidden']=False
                self.owner.next_background()
                self.owner.background_timer.start(self.owner.settings['background_seconds'] * 1000)
        else:
            initial=source_and_edit(self.owner.settings['background_image'])[0] if self.owner.settings['background_image'] else ''
            path, _ = QFileDialog.getOpenFileName(self.owner, 'Choose pane background', initial, 'Images (*.png *.gif *.webp *.jpg *.jpeg *.bmp)')
            if path and QImageReader(path).canRead():
                self.owner.edit_image(path,'background')

    @Slot()
    def popup_settings(self):
        self.owner.open_popup_settings()

    @Slot(result=str)
    def popup_sample(self):
        # Share the popup's styles without starting a second Qt WebChannel or lookup worker.
        head = (ROOT / 'popup_page.html').read_text().split('</style>', 1)[0]
        return head + popup_styles() + """</style></head><body>
          <div id="popup-background"></div><header><span id="popup-title">UkiYomi</span>
          <button type="button" id="close" tabindex="-1" aria-hidden="true">×</button></header>
          <main id="content"><article><small>JMdict</small><h2>読む</h2>
          <div class="reading">よむ</div><div class="definition">to read<blockquote>本を読む。</blockquote></div>
          </article></main></body></html>"""

    @Slot()
    def collapse_settings(self):
        self.owner.open_collapse_settings()

    @Slot(str,bool)
    def section_preference(self,key,opened):
        if len(key)>120:return
        states=dict(self.owner.popup_config.values['section_states']);states[key]=opened
        self.owner.popup_config.update('section_states',states)

    @Slot(str, str)
    def popup_preference(self, key, value):
        self.owner.popup_config.update(key, json.loads(value))
        if key in ('popup_width', 'popup_height') and self.owner.popup_requested and self.owner.hover_popup:
            self.owner.update_popup_content()
        self.owner.update_popup_appearance()
        self.owner.web.page().runJavaScript('updateLookupViews("setPopupPreferences",' + json.dumps(self.owner.popup_config.values) + ')')
        if key == 'main_collapsed_paths':
            self.owner.web.page().runJavaScript('applyDictionaryCollapseDefaults(' + json.dumps(self.owner.popup_config.values[key]) + ')')
        if key in ('main_frequency_paths','main_pitch_paths','main_frequency_order','main_pitch_order') and self.owner.query:
            self.owner.lookup_worker.submit(self.owner.query)
        if key in ('main_frequency_paths','main_pitch_paths','main_frequency_order','main_pitch_order') and self.owner.secondary_query and self.owner.settings['lookup_split']:
            self.owner.secondary_worker.submit(self.owner.secondary_query)
        if key in METADATA_KEYS:
            self.owner.refresh_extra_lookups()
            self.owner.publish_dictionary_group_state()

    @Slot(str, int, int)
    def hover_lookup(self, payload, x, y):
        if len(payload)>100000 or not self.owner.popup_config.values['enabled']:
            return
        self.owner.detach_overlay_popup()
        self.owner.hover_position=self.owner.web.mapToGlobal(QPoint(x,y))
        self.owner.hover_close_timer.stop()
        self.owner.popup_requested=True
        self.owner.hover_worker.submit(payload)

    @Slot(str, int, int, bool)
    def kanji_lookup(self, character, x, y, from_popup):
        self.owner.open_character(character, x, y, from_popup)

    @Slot(str,str,int,int)
    def lookup_detail(self,kind,payload,pane,token):
        try:data=json.loads(payload)
        except ValueError:return
        if kind != 'character' or not isinstance(data,dict):return
        future=self.owner.grid_lookup_pool.submit(lookup_detail,self.owner.detail_database_path,kind,data)
        self.owner.detail_jobs.append((pane,token,future));self.owner.detail_timer.start()

    @Slot(str,str)
    def detail_from_popup(self,kind,payload):
        if kind != 'character':return
        try:data=json.loads(payload)
        except ValueError:return
        self.owner.hide_hover_popup()
        self.owner.web.page().runJavaScript('openLookupDetail(0,'+json.dumps(kind)+','+json.dumps(data)+')')

    @Slot()
    def popup_back(self):
        self.owner.character_worker.cancel()
        if self.owner.popup_history:
            markup, title = self.owner.popup_history.pop()
            self.owner.show_popup_markup(markup, title)

    @Slot()
    def hide_hover(self):
        self.owner.hover_worker.cancel()
        self.owner.hover_close_timer.stop()

    @Slot(str)
    def release_scan_key(self, key):
        self.owner.web.page().runJavaScript('window.releasePopupScanKey?.('+json.dumps(key)+')')

    @Slot()
    def outside_popup_click(self):
        self.owner.hide_hover_popup(reset_scan=False)

    @Slot()
    def popup_pointer_press(self):
        self.owner.last_popup_press=monotonic()

    @Slot(int,int)
    def popup_drag_start(self,x,y):
        popup=self.owner.hover_popup
        if not popup:return
        self.owner.popup_user_position=True
        self.owner.popup_drag_origin=(QPoint(x,y),popup.pos())
        handle=popup.windowHandle()
        self.owner.popup_system_move=bool(handle and handle.startSystemMove())

    @Slot(int,int)
    def popup_drag_move(self,x,y):
        origin=getattr(self.owner,'popup_drag_origin',None)
        if origin and not getattr(self.owner,'popup_system_move',False):self.owner.hover_popup.move(origin[1]+QPoint(x,y)-origin[0])

    @Slot()
    def popup_drag_end(self):
        self.owner.popup_drag_origin=None

    @Slot()
    def dismiss_popup(self):
        self.owner.hide_hover_popup()

    @Slot()
    def quit_application(self):
        self.owner.quit_app()

    @Slot()
    def dictionaries(self):
        self.owner.open_manager()

    @Slot(str,str,result=str)
    def download_catalog(self,source,target):
        return json.dumps(self.owner.dictionary_downloads().state(source,target))

    @Slot(str,str)
    def download_action(self,action,key):
        self.owner.dictionary_downloads().action(action,key)

    @Slot(str,str)
    def dictionary_action(self,action,payload):
        self.owner.dictionary_action(action,json.loads(payload))

    @Slot(result=str)
    def collection_state(self):
        return json.dumps(self.owner.collection_import().state())

    @Slot(str, str)
    def collection_action(self, action, payload):
        self.owner.collection_import().action(self.owner, action, json.loads(payload))

    @Slot()
    def swap(self):
        self.owner.flip_horizontal()

    @Slot(result=bool)
    def toggle_avatar_position(self):
        return self.owner.toggle_avatar_vertical_position()

    @Slot(result=bool)
    def rotate_panes(self):
        return self.owner.rotate_panes()

    @Slot()
    def close_window(self):
        self.owner.hide()

    @Slot(str, result=bool)
    def caption_action(self, action):
        window = self.owner
        if action == 'minimize':
            window.showMinimized()
        elif action == 'maximize':
            if window.isMaximized():
                window.showNormal()
            else:
                window.showMaximized()
        elif action == 'close':
            window.close()
        return window.isMaximized()

    @Slot(result=bool)
    def keep_above(self):
        return self.owner.toggle_keep_above()

    @Slot()
    def start_move(self):
        if self.owner.windowHandle():
            self.owner.windowHandle().startSystemMove()

    @Slot(bool, bool)
    def panel_visible(self, visible, hidden_by_avatar):
        changed = self.owner.panel_visible != visible
        self.owner.panel_visible = visible
        self.owner.panel_hidden_by_avatar = hidden_by_avatar
        if changed:
            self.owner.fade_dictionary_overlay(visible)
            if self.owner.anki_reviewer:
                self.owner.anki_reviewer.update_visibility(animate=True)
            self.owner.pane_animation.panel_changed()
        self.owner.update_panel_input_mask(visible)
        self.owner.set_splitter_handle_visible(visible)
        self.owner.update_avatar_fade()
        self.owner.apply_background_blur()


class FloatingDictionary(QWidget):
    def __init__(self, query=''):
        super().__init__()
        self.db = connect()
        self.dictionary_groups = DictionaryGroups(self.db)
        self.secondary_query = ''
        self.grid_lookup_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='lookup-grid')
        self.extra_queries = {}
        self.extra_workers = {}
        self.pane_presets = {}
        self.secondary_worker = AsyncLookup(self, executor=self.grid_lookup_pool)
        self.secondary_worker.ready.connect(lambda q,entries,error:self.display_search_results(q,entries,error,True))
        QApplication.instance().aboutToQuit.connect(self.secondary_worker.shutdown)
        QApplication.instance().aboutToQuit.connect(self.close_extra_lookups)
        self.lookup_worker = AsyncLookup(self)
        self.lookup_worker.ready.connect(self.display_search_results)
        QApplication.instance().aboutToQuit.connect(self.lookup_worker.shutdown)
        self.query = query
        self.settings = load_settings()
        self.themes = ThemeLibrary(CONFIG_DIR, STYLE_FILE)
        self.image_ocr = ImageOcr(self)
        self.ocr_busy = False
        self.image_ocr.finished.connect(self.finish_image_ocr)
        QApplication.instance().aboutToQuit.connect(self.image_ocr.close)
        self.screen_ocr = ScreenOcr(CONFIG_DIR, self)
        self.screen_ocr_preview_hidden = False
        self.screen_ocr.changed.connect(self.update_screen_ocr)
        self.screen_ocr.gamepad.changed.connect(self.update_ocr_gamepad)
        self.screen_ocr.preview.connect(self.show_screen_ocr_preview)
        self.screen_ocr.preview_waiting.connect(self.prepare_screen_ocr_preview)
        QApplication.instance().aboutToQuit.connect(self.screen_ocr.close)
        manga_overlay = MangaOverlay(self.screen_ocr, self)
        self.screen_ocr.yield_manga_overlay = manga_overlay.release
        self.screen_ocr.manga_overlay_needed = manga_overlay.needed
        self.manga_ocr = MangaOcr(CONFIG_DIR, self.screen_ocr.python_path, self.manga_shortcut_available, self,
                                  observe_keyboard=self.screen_ocr.gamepad.observe_keyboard, overlay=manga_overlay)
        self.screen_ocr.can_start = lambda: not self.manga_ocr.in_use
        self.manga_ocr.can_start = lambda: not self.screen_ocr.in_use
        self._capture_locks = None
        self.manga_ocr.preview.connect(self.show_manga_preview)
        self.manga_ocr.changed.connect(self.update_manga_ocr)
        self.manga_ocr.recognized.connect(self.record_manga_ocr)
        self.manga_reading_scope = None
        self.manga_reading_history = None
        QApplication.instance().aboutToQuit.connect(self.manga_ocr.close)
        self.image_edits=ImageEditLibrary(CONFIG_DIR)
        for kind,key in [('avatar','avatar'),('background','background_image')]:
            self.image_edits.adopt(self.settings[key],kind)
            self.settings[key]=self.image_edits.resolve(self.settings[key],kind)
        self.translator=Translator(CONFIG_DIR,self)
        self.translator.ready.connect(lambda kind,identifier,result:self.web.page().runJavaScript('updateLookupViews("translationResult",'+json.dumps(kind.split(':', 1)[0])+','+json.dumps(identifier)+','+result+')'))
        QApplication.instance().aboutToQuit.connect(self.translator.close)
        self.color_dialog = None
        self.image_editor = None
        self.color_dialog_scope = None
        self.media_catalog = MediaCatalog()
        self.hover_worker = HoverLookup(self)
        self.overlay_context = ''
        if self.screen_ocr.local_overlay:
            self.screen_ocr.local_overlay.segment = self.segment_overlay_words
            self.screen_ocr.local_overlay.lookup.connect(self.scan_overlay_text)
            self.screen_ocr.local_overlay.dismiss.connect(self.hide_hover_popup)
        self.hover_worker.ready.connect(self.show_hover_results)
        QApplication.instance().aboutToQuit.connect(self.hover_worker.shutdown)
        self.popup_config = PopupSettings(CONFIG_DIR / 'popup-settings.json', self.scanner_dictionaries(),
            CONFIG_DIR / 'yomitan-settings.json', data_path('floating-yomitan-browser/yomitan-options.json'))
        self.popup_config.save()
        with self.db:
            self.dictionary_groups.ensure_selected(dictionary_snapshot(self.dictionary_catalog(), self.popup_config.values))
        database_path=Path(self.db.execute('PRAGMA database_list').fetchone()[2])
        self.detail_database_path=database_path
        self.detail_jobs=[]
        self.detail_timer=QTimer(self);self.detail_timer.setInterval(25);self.detail_timer.timeout.connect(self.poll_detail_jobs)
        self.character_worker=CharacterLookup(self,database_path)
        self.character_worker.ready.connect(self.show_character_results)
        QApplication.instance().aboutToQuit.connect(self.character_worker.shutdown)
        self.popup_history=[]
        self.popup_title='UkiYomi'
        self.metadata_cache=MetadataCache(database_path)
        for worker in (self.lookup_worker,self.secondary_worker,self.hover_worker):
            worker.metadata_cache=self.metadata_cache
            worker.metadata_selection_provider=self.metadata_selection if worker is not self.hover_worker else self.popup_metadata_selection
        self.hover_worker.enabled_ids_provider = lambda: self.popup_config.enabled_ids(self.scanner_dictionaries())
        self.hover_entries = []
        self.hover_popup = None
        self.popup_generation=0
        self.last_popup_press=0.0
        self.popup_clicks=PopupClicks(self,enabled=os.environ.get('QT_QPA_PLATFORM')!='offscreen')
        self.popup_clicks.pressed.connect(self.global_popup_click)
        QApplication.instance().aboutToQuit.connect(self.popup_clicks.close)
        self.popup_requested = False
        self.hover_close_timer = QTimer(self)
        self.hover_close_timer.setInterval(500)
        self.hover_close_timer.timeout.connect(self.close_hover_if_outside)

        self.desktop_support = detect_desktop()
        QTimer.singleShot(700,self.refresh_desktop_support)
        QTimer.singleShot(2500,self.refresh_desktop_support)
        self.keep_above_enabled = read_keep_above_rule() if self.desktop_support.kwin else bool(self.settings.get('keep_above',False))
        self.panel_visible = True
        self.panel_hidden_by_avatar = False
        self._last_pane_leave = float('-inf')
        self.lookup_prompt = None
        self.lookup_prompt_requested = False
        self.manager = None
        self.setAcceptDrops(True)
        self.quitting = False
        self.setWindowTitle('Ukijiten')
        # The main dictionary belongs in the taskbar even with a tray present.
        # Only transient lookup windows should use Qt.Tool.
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowIcon(application_icon())
        if self.desktop_support.pin == 'qt':
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.keep_above_enabled)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._panel_input_masked = False
        self.setMinimumSize(510, 360)
        self.resize(990, 670)

        self.avatar = AvatarPane(self)
        self.avatar.setAcceptDrops(True)
        self.avatar.image_geometry_changed.connect(self.refresh_avatar_mask)
        if self.settings['avatar_hidden']:self.avatar.clear_image()
        else:self.avatar.set_image(self.settings['avatar'])
        self.avatar_timer = QTimer(self)
        self.avatar_timer.timeout.connect(self.next_avatar)
        self.tray_media = None
        self.avatar_files = []
        self.configure_avatar_rotation()
        self.web = LookupView(self.paste_image)
        self.web.setAcceptDrops(True)
        self.web.installEventFilter(self)
        self.installEventFilter(self)
        self.avatar.installEventFilter(self)
        QApplication.instance().focusChanged.connect(self.watch_paste_target)
        QApplication.instance().applicationStateChanged.connect(self.popup_application_state)
        web_policy = self.web.sizePolicy()
        web_policy.setRetainSizeWhenHidden(True)
        self.web.setSizePolicy(web_policy)
        self.web.setMinimumWidth(300)
        self.web.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.web.setStyleSheet('QWebEngineView { background: transparent; }')
        self.bridge = Bridge(self)
        self.anki_reviewer = None
        QApplication.instance().aboutToQuit.connect(self.release_anki_pane)
        self.reset_style_shortcut = QShortcut(QKeySequence('Ctrl+Alt+0'), self)
        self.reset_style_shortcut.activated.connect(self.reset_appearance)
        self.connect_web_page()
        self.renderer_released = False
        self.closed_view = {}
        self.view_snapshot_deadline = 0
        self.pending_frontend_query = ''
        self.renderer_idle = QTimer(self, singleShot=True, interval=10000)
        self.renderer_idle.timeout.connect(self.release_closed_renderer)
        self.background_files = []
        self.background_index = -1
        self.background_timer = QTimer(self)
        self.background_timer.timeout.connect(self.next_background)
        folder = Path(self.settings['background_folder']) if self.settings['background_folder'] else None
        if folder and folder.is_dir():
            self.background_files = self.media_catalog.files(folder)
            self.order_background_files()
            if self.background_files and not self.settings.get('background_hidden',False):
                self.background_timer.start(self.settings['background_seconds'] * 1000)
        self.page_loaded = False
        self.web.loadFinished.connect(self.page_ready)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.installEventFilter(self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)
        self.splitter.setStyleSheet('QSplitter { background: transparent; }'
                                    'QSplitter::handle { background: rgba(255,255,255,35); border-radius: 3px; margin: 85px 2px; }'
                                    'QSplitter::handle:hover { background: rgba(149,176,255,130); }')
        self.splitter.addWidget(self.avatar)
        self.web.setMinimumWidth(300);self.splitter.addWidget(self.web)
        self.splitter.setSizes([350, 640])
        self.splitter.splitterMoved.connect(self.splitter_moved)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.splitter)
        self.pane_animation = PaneAnimation(self)
        self._input_mask_timer = QTimer(self)
        self._input_mask_timer.setSingleShot(True)
        self._input_mask_timer.timeout.connect(self.apply_panel_input_mask)
        self._screenshot_timer = QTimer(self, singleShot=True, interval=120000)
        self._screenshot_timer.timeout.connect(lambda: self.screenshot_finished(''))
        if self.desktop_support.kwin:
            self.watch_screenshot_return()
        grip = QSizeGrip(self)
        grip.setFixedSize(17, 17)
        grip.setStyleSheet('background: transparent;')
        self.grip = grip
        self.grip.hide()
        E = Qt.Edge
        C = Qt.CursorShape
        self.resize_edges = [ResizeEdge(self, edges, cursor) for edges, cursor in [
            (E.LeftEdge, C.SizeHorCursor), (E.RightEdge, C.SizeHorCursor),
            (E.TopEdge, C.SizeVerCursor), (E.BottomEdge, C.SizeVerCursor),
            (E.LeftEdge | E.TopEdge, C.SizeFDiagCursor),
            (E.RightEdge | E.TopEdge, C.SizeBDiagCursor),
            (E.LeftEdge | E.BottomEdge, C.SizeBDiagCursor),
            (E.RightEdge | E.BottomEdge, C.SizeFDiagCursor)]]
        self.update_resize_edges()
        self.apply_side()
        self.load_page()
        self.server = QLocalServer(self)
        QLocalServer.removeServer(SOCKET_NAME)
        if not self.server.listen(SOCKET_NAME):
            raise RuntimeError(f'Cannot register floating dictionary socket: {self.server.errorString()}')
        self.server.newConnection.connect(self.accept_connection)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(self)
        menu.addAction('Show dictionary', self.show_and_raise)
        menu.addAction('Settings…', self.open_settings)
        menu.addSeparator()
        menu.addAction('Quit Ukijiten', self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip('Ukijiten')
        self.tray.activated.connect(lambda reason: self.show_and_raise()
                            if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()
        self.learning_profiles = LearningProfiles(CONFIG_DIR)
        self.word_actions = WordActions(self, CONFIG_DIR)
        QApplication.instance().aboutToQuit.connect(self.word_actions.close)
        self.search_history = SearchHistory(CONFIG_DIR/'search-history.sqlite3')
        self.history_requests = {}
        QApplication.instance().aboutToQuit.connect(self.search_history.close)
        self.screen_ocr.reading.connect(self.record_screen_ocr_reading)
        self.screen_ocr.word_mined.connect(self.record_mined_word)
        self.screen_ocr.transcript_changed.connect(self.update_ocr_transcript)
        self.screen_ocr.game_detected.connect(lambda title: self.capture_games.detected_title(
            title, self.profile_gsm_path()))
        self.stats_import_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='stats-import')
        self.stats_import_future = None
        self.stats_anime_service = ''
        self.stats_refresh_future = None
        self.cloud_connections = {}
        self.refresh_auth_attempted = set()
        self.refresh_auth_queue = []
        self.refresh_auth_succeeded = False
        self.stats_decks_future = None
        self.anki_insights_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='anki-insights')
        self.anki_insights_jobs=[]
        self.anki_insights_poll=QTimer(self)
        self.anki_insights_poll.setInterval(100)
        self.anki_insights_poll.timeout.connect(self.finish_anki_insights)
        QApplication.instance().aboutToQuit.connect(lambda:self.anki_insights_pool.shutdown(wait=False,cancel_futures=True))
        self.stats_refresh_notice = ''
        self.stats_notice_timer = QTimer(self)
        self.stats_notice_timer.setSingleShot(True)
        self.stats_notice_timer.setInterval(5000)
        self.stats_notice_timer.timeout.connect(self.clear_stats_refresh_notice)
        self.stats_day_timer=QTimer(self)
        self.stats_day_timer.setInterval(60000)
        self.stats_day_timer.timeout.connect(self.refresh_reading_stats)
        self.stats_day_timer.start()
        self.stats_import_poll = QTimer(self)
        self.stats_import_poll.setInterval(100)
        self.stats_import_poll.timeout.connect(self.finish_stats_import)
        self.stats_import_poll.timeout.connect(self.finish_stats_refresh)
        self.stats_decks_poll = QTimer(self)
        self.stats_decks_poll.setInterval(100)
        self.stats_decks_poll.timeout.connect(self.finish_stats_decks)
        QApplication.instance().aboutToQuit.connect(self.close_cloud_connections)
        self.start_learning_profile(self.prepare_learning_profile(self.learning_profiles.active))
        QApplication.instance().aboutToQuit.connect(self.close_learning_profile)
        QApplication.instance().aboutToQuit.connect(lambda: self.stats_import_pool.shutdown(wait=False))
        self.focus_timer = QTimer(self)
        self.focus_timer.setInterval(200)
        self.focus_timer.timeout.connect(self.sync_focus)
        self.focus_timer.start()
        self.last_active = None
        self.last_owned_popup_open = False
        self._avatar_activation_until = 0.0
        self._activation_timer = QTimer(self, singleShot=True, interval=35)
        self._activation_timer.timeout.connect(self.send_window_focus)
        QApplication.instance().focusWindowChanged.connect(self.schedule_focus_sync)
        self._geometry_save_timer = QTimer(self)
        self._geometry_save_timer.setSingleShot(True)
        self._geometry_save_timer.setInterval(500)
        self._geometry_save_timer.timeout.connect(self.save_window_state)
        if self.screen_ocr.settings['source'] == 'obs' and self.screen_ocr.settings['obs_source']:
            QTimer.singleShot(0, self.screen_ocr.probe_game)

    def reset_appearance(self):
        # An opaque custom image can cover the controls needed to remove it.
        if self.settings['animation']['effect'] != 'off':
            self.pane_animation.change('effect', 'off')
            self.web.page().runJavaScript(
                "updateLookupViews('setPaneAnimation'," + json.dumps(self.settings['animation']) + ")")
        self.bridge.theme_command('reset', '{}')

    def update_resize_edges(self):
        if not hasattr(self, 'resize_edges'):
            return
        if self.pane_animation.isVisible():
            self.pane_animation.raise_()
        w, h, b = self.width(), self.height(), 7
        rects = [(0,b,b,h-2*b), (w-b,b,b,h-2*b), (b,0,w-2*b,b), (b,h-b,w-2*b,b),
                 (0,0,b,b), (w-b,0,b,b), (0,h-b,b,b), (w-b,h-b,b,b)]
        for edge, rect in zip(self.resize_edges, rects):
            edge.setGeometry(*rect)
            edge.setVisible(self.isActiveWindow())
            edge.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.pane_animation.sync()
        self.grip.move(self.width() - self.grip.width(), self.height() - self.grip.height())
        self.update_resize_edges()
        if getattr(self, 'dictionary_overlay', None):
            QTimer.singleShot(0, lambda: self.position_dictionary_overlay())
        if self._panel_input_masked:
            self.apply_panel_input_mask()
        self.schedule_window_state_save()
        QTimer.singleShot(0,self.restore_splitter_ratio)
        QTimer.singleShot(0, self.apply_background_blur)

    def moveEvent(self, event):
        super().moveEvent(event)
        self.schedule_window_state_save()

    def splitter_moved(self, *_):
        if getattr(self,'_applying_splitter',False):return
        sizes=self.splitter.sizes();total=sum(sizes)
        if total and self.settings.get('avatar_enabled',True):self.settings['splitter_ratio']=sizes[self.splitter.indexOf(self.avatar)]/total
        self.settings['splitter_ratio_mode']='avatar'
        self.apply_background_blur()
        self.schedule_window_state_save()

    def schedule_window_state_save(self):
        timer = getattr(self, '_geometry_save_timer', None)
        if timer and not getattr(self, '_restoring_window_state', False):
            timer.start()

    def remember_window_state(self):
        if self.isMaximized() or self.isMinimized():
            normal = self.normalGeometry()
            if normal.isValid():
                self.settings['window_geometry'] = dict(x=normal.x(), y=normal.y(),
                                                        width=normal.width(), height=normal.height())
                return
        self.settings['window_geometry'] = {
            'x': self.x(), 'y': self.y(),
            'width': self.width(), 'height': self.height()}

    def save_window_state(self):
        self.remember_window_state()
        self.save_preferences()

    def restore_window_state(self):
        geometry = self.settings['window_geometry']
        if not geometry:
            return False
        point = QPoint(geometry['x'], geometry['y'])
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        if not screen:
            return False
        bounds = screen.availableGeometry()
        width = max(self.minimumWidth(), min(geometry['width'], bounds.width()))
        height = max(self.minimumHeight(), min(geometry['height'], bounds.height()))
        x = max(bounds.left(), min(geometry['x'], bounds.right() - width + 1))
        y = max(bounds.top(), min(geometry['y'], bounds.bottom() - height + 1))
        self._restoring_window_state = True
        self.setGeometry(x, y, width, height)
        ratio = self.settings['splitter_ratio']
        QTimer.singleShot(0, lambda: self.restore_splitter_ratio(ratio))
        self._restoring_window_state = False
        return True

    def avatar_target_size(self,available,ratio=None):
        vertical=self.splitter.orientation()==Qt.Orientation.Vertical
        minimum=getattr(self,'_side_pane_minimum',self.avatar.minimumSize())
        avatar_min=minimum.height() if vertical else minimum.width()
        other_min=self.web.minimumHeight() if vertical else self.web.minimumWidth()
        requested=round(max(1,available)*(self.settings['splitter_ratio'] if ratio is None else ratio))
        return max(avatar_min,min(requested,max(avatar_min,available-other_min)))

    def animate_side_pane(self,enabled):
        if self.page_loaded:
            self.web.page().runJavaScript('setEntryLayoutResizing(true)')
        previous=getattr(self,'side_pane_animation',None)
        if previous:
            previous.stop();previous.deleteLater()
        if not hasattr(self,'_side_pane_minimum'):
            self._side_pane_minimum=self.avatar.minimumSize()
            self._side_pane_handle_width=self.splitter.handleWidth()
            self._side_pane_collapsible=self.splitter.isCollapsible(self.splitter.indexOf(self.avatar))
        index=self.splitter.indexOf(self.avatar)
        was_visible = self.avatar.isVisible()
        start = self.splitter.sizes()[index] if was_visible else 0
        start_handle = self.splitter.handleWidth() if was_visible else 0
        start_opacity = self.avatar.pane_opacity if was_visible else 0.0
        end_opacity = float(enabled)
        full_size = self.splitter.contentsRect().size()
        vertical = self.splitter.orientation() == Qt.Orientation.Vertical
        extent = full_size.height() if vertical else full_size.width()
        full_extent = self.avatar_target_size(extent - self._side_pane_handle_width)
        if vertical:
            full_size.setHeight(full_extent)
        else:
            full_size.setWidth(full_extent)
        self.avatar.set_pane_opacity(start_opacity)
        self.avatar.begin_pane_resize(full_size)
        self.avatar.setMinimumSize(0,0);self.splitter.setCollapsible(index,True)
        self.avatar.show()
        def resize(value):
            self.avatar.set_pane_opacity(start_opacity + (end_opacity - start_opacity) * value)
            if enabled and value>=1:self.avatar.setMinimumSize(self._side_pane_minimum)
            handle=self._side_pane_handle_width if enabled else 0
            handle_width=round(start_handle+(handle-start_handle)*value)
            if self.splitter.handleWidth()!=handle_width:self.splitter.setHandleWidth(handle_width)
            vertical=self.splitter.orientation()==Qt.Orientation.Vertical
            available=max(1,(self.splitter.height() if vertical else self.splitter.width())-self.splitter.handleWidth())
            target=self.avatar_target_size(available) if enabled else 0
            size=round(start+(target-start)*value)
            current_index=self.splitter.indexOf(self.avatar)
            self._applying_splitter=True
            sizes=[size,max(1,available-size)] if current_index==0 else [max(1,available-size),size]
            try:
                if self.splitter.sizes()!=sizes:self.splitter.setSizes(sizes)
            finally:self._applying_splitter=False
        resize(0)
        animation=QVariantAnimation(self);self.side_pane_animation=animation
        animation.setStartValue(0.0);animation.setEndValue(1.0);animation.setDuration(300)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.valueChanged.connect(resize)
        def finish():
            self.avatar.setVisible(enabled)
            if not enabled:
                self.avatar.clear_image()
            self.splitter.setHandleWidth(self._side_pane_handle_width)
            self.avatar.setMinimumSize(self._side_pane_minimum)
            self.splitter.setCollapsible(self.splitter.indexOf(self.avatar),self._side_pane_collapsible)
            del self._side_pane_minimum
            self.restore_splitter_ratio()
            self.avatar.end_pane_resize()
            self.apply_background_blur()
            if self.page_loaded:
                self.web.page().runJavaScript('setEntryLayoutResizing(false)')
        animation.finished.connect(finish);animation.start()

    def restore_splitter_ratio(self, ratio=None):
        if hasattr(self, '_side_pane_minimum') or not self.settings.get('avatar_enabled',True):return
        ratio = self.settings['splitter_ratio'] if ratio is None else ratio
        is_vertical = self.settings['split_orientation'] == 'vertical'
        available = (self.splitter.height() if is_vertical else self.splitter.width()) - self.splitter.handleWidth()
        avatar_size = self.avatar_target_size(available,ratio)
        other_size = max(1, available - avatar_size)
        avatar_index = self.splitter.indexOf(self.avatar)
        self._applying_splitter=True
        try:self.splitter.setSizes([avatar_size, other_size] if avatar_index == 0 else [other_size, avatar_size])
        finally:self._applying_splitter=False

    def watch_screenshot_return(self):
        # On Wayland a screenshot tool temporarily owns the pointer. A fully
        # faded input-masked window cannot receive Enter when it lets go.
        try:
            from PySide6.QtCore import SLOT
            from PySide6.QtDBus import QDBusConnection, QDBusServiceWatcher
            bus = QDBusConnection.sessionBus()
            service = 'org.kde.Spectacle'
            watcher = QDBusServiceWatcher(service, bus,
                QDBusServiceWatcher.WatchModeFlag.WatchForOwnerChange, self)
            watcher.serviceRegistered.connect(self.screenshot_started)
            watcher.serviceUnregistered.connect(self.screenshot_finished)
            self._screenshot_watcher = watcher
            for signal in ('ScreenshotTaken', 'ScreenshotFailed'):
                bus.connect(service, '/', service, signal, self, SLOT('screenshot_finished(QString)'))
        except (ImportError, RuntimeError, TypeError, ValueError):
            pass  # Ordinary focus and native pointer events work without D-Bus.

    @Slot(str)
    def screenshot_started(self, _service):
        if (not self.page_loaded or not self.isVisible() or self.isMinimized()
                or self.panel_hidden_by_avatar or not self.panel_visible
                or not (self.web.underMouse() or monotonic() - self._last_pane_leave < .5)):
            return
        self._screenshot_timer.start()
        self.web.page().runJavaScript('setScreenshotOpen(true)')

    @Slot(str)
    def screenshot_finished(self, _unused):
        if self._screenshot_timer.isActive() or not _unused:
            self._screenshot_timer.stop()
            if self.page_loaded:
                self.web.page().runJavaScript('setScreenshotOpen(false)')
        if (self.panel_hidden_by_avatar or self.panel_visible or not self.isVisible()
                or self.isMinimized() or not self.page_loaded or monotonic() - self._last_pane_leave > 120):
            return
        # Spectacle may already have been running. Briefly restore hit testing
        # so the compositor can send Enter at the stationary pointer. If no
        # Enter arrives, resume click-through without taking keyboard focus.
        self.update_panel_input_mask(True)
        self._input_mask_timer.start(160)

    def update_panel_input_mask(self, visible):
        self._input_mask_timer.stop()
        if visible or not (self.panel_hidden_by_avatar or self.settings.get('auto_fade', True)):
            if self._panel_input_masked:
                if self.windowHandle():
                    self.windowHandle().setMask(QRegion())
                self._panel_input_masked = False
            return
        self._input_mask_timer.start(max(0, self.settings['fade_out_ms']))

    def refresh_avatar_mask(self):
        if self._panel_input_masked:
            self.apply_panel_input_mask()

    def apply_panel_input_mask(self):
        if self.panel_visible or not (self.panel_hidden_by_avatar or self.settings.get('auto_fade', True)):
            if self._panel_input_masked and self.windowHandle():self.windowHandle().setMask(QRegion());self._panel_input_masked=False
            return
        if not self.settings.get('avatar_enabled',True):
            if self.windowHandle():
                self.windowHandle().setMask(QRegion(QRect(self.width()-3,0,3,self.height())))
                self._panel_input_masked=True
            return
        image_rect = self.avatar.image_rect()
        if image_rect.isEmpty():
            if self.settings.get('avatar_hidden',False) and self.windowHandle():
                self.windowHandle().setMask(QRegion(QRect(self.web.mapTo(self,QPoint(0,0)),self.web.size())))
                self._panel_input_masked=True
            return
        image_rect.moveTopLeft(self.avatar.mapTo(self, image_rect.topLeft()))
        handle = self.windowHandle()
        if handle is None:
            return
        # QWidget.setMask also clips backing-store damage: when the avatar
        # shrinks, pixels outside the new mask are never cleared on Wayland.
        # Restrict native input only, leaving the translucent widget unmasked
        # so Qt can erase the previous image across the entire avatar pane.
        handle.setMask(QRegion(image_rect))
        self._panel_input_masked = True

    def sync_facing_page(self):
        facing = None
        if (self.settings['split_orientation'] == 'horizontal' and self.settings['avatar_enabled']
                and not self.settings['avatar_hidden']):
            facing = 'right' if self.settings['avatar_right'] else 'left'
        if self.themes.facing_page != facing:
            self.themes.facing_page = facing
            if self.page_loaded and self.themes.current['selected'] == 'book':
                self.bridge.frame_changed.emit(json.dumps(self.themes.styles().get('appearance', {})))

    def set_splitter_handle_visible(self, visible):
        is_vertical = self.settings['split_orientation'] == 'vertical'
        margin = '2px' if is_vertical else '85px 2px'
        self.splitter.setHandleWidth(3 if is_vertical else 8)
        handle = self.splitter.handle(1)
        if handle:
            handle.setEnabled(visible)
        if visible:
            self.splitter.setStyleSheet(
                'QSplitter { background: transparent; }'
                f'QSplitter::handle {{ background: rgba(255,255,255,35); border-radius: 3px; margin: {margin}; }}'
                'QSplitter::handle:hover { background: rgba(149,176,255,130); }')
        else:
            self.splitter.setStyleSheet(
                'QSplitter { background: transparent; }'
                f'QSplitter::handle {{ background: transparent; border: 0px; image: none; margin: {margin}; }}'
                'QSplitter::handle:hover { background: transparent; }')

    def refresh_desktop_support(self):
        self.desktop_support=replace(self.desktop_support,blur=blur_available())
        if getattr(self,'page_loaded',False):
            self.web.page().runJavaScript('applyDesktopSupport('+json.dumps(self.desktop_support.public())+')')
        self.apply_background_blur()

    def pane_clip_path(self, widget):
        from image_effects import corner_path
        rect = QRect(widget.mapTo(self, QPoint(0, 0)), widget.size())
        if widget is self.web:
            left, top, right, bottom, scale, radius, mode = getattr(
                self, 'panel_shape', (4, 7, 8, 12, 1, self.settings['dictionary_corner_radius'],
                                      self.settings['dictionary_corner_mode']))
            rect.adjust(round(left*scale), round(top*scale), -round(right*scale), -round(bottom*scale))
            radius *= scale
        else:
            values = self.settings | self.avatar.css_values
            radius, mode = values['avatar_corner_radius'], values['avatar_corner_mode']
        return corner_path(rect, radius, mode)

    def apply_background_blur(self):
        if hasattr(self, 'pane_animation') and self.settings['animation']['effect'] != 'off':
            self.pane_animation.sync()
        if not KDE_BLUR or not self.windowHandle() or not self.desktop_support.blur:
            return
        region = QRegion()
        panes = ((self.web, self.settings['blur_px'] > 0 and self.panel_visible),
                 (self.avatar, self.settings['avatar_blur'] and self.settings.get('avatar_enabled',True) and not self.settings.get('avatar_hidden',False)))
        for widget, enabled in panes:
            if not enabled or not widget.isVisible():
                continue
            region = region.united(QRegion(self.pane_clip_path(widget).toFillPolygon().toPolygon()))
        KDE_BLUR(shiboken6.getCppPointer(self.windowHandle())[0], not region.isEmpty(),
                 shiboken6.getCppPointer(region)[0])

    def update_avatar_fade(self):
        hidden = self.settings['fade_avatar'] and not self.panel_visible and not self.panel_hidden_by_avatar
        duration = self.settings['fade_out_ms'] if hidden else self.settings['fade_in_ms']
        self.avatar.fade_to(0.0 if hidden else 1.0, duration)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, 'pane_animation'):
            self.pane_animation.sync()
            if getattr(self, 'page_loaded', False):
                self.web.page().runJavaScript(f'setWindowMaximized({json.dumps(self.isMaximized())})')
        if event.type() in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate) and getattr(self, 'page_loaded', False):
            self.update_resize_edges()
            if (self.isActiveWindow() and not QApplication.activePopupWidget() and not self.has_owned_popup()
                    and not (getattr(self, 'dictionary_overlay', None) and self.dictionary_overlay.isVisible())):
                self.web.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
            self.sync_focus()

    def schedule_focus_sync(self, _window):
        QTimer.singleShot(0, self, self.sync_focus)

    def has_owned_popup(self):
        reviewer = getattr(self, 'anki_reviewer', None)
        if reviewer and reviewer.token and reviewer.syncing:
            # Keep the in-pane login and sync choices visible while Anki waits.
            return True
        for widget in QApplication.topLevelWidgets():
            if not widget.isVisible() or not (
                isinstance(widget, QDialog) or widget.windowType() == Qt.WindowType.Popup
            ):
                continue
            parent = widget.parentWidget()
            while parent is not None:
                if parent is self:
                    return True
                parent = parent.parentWidget()
        return False

    def sync_focus(self):
        owned_popup_open = self.isVisible() and (
            getattr(self, 'capture_cover_picker', False) or self.has_owned_popup()
        )
        active = (self.isVisible() and (((self.isActiveWindow() or owned_popup_open) and
                  QApplication.applicationState() == Qt.ApplicationState.ApplicationActive) or (self.hover_popup is not None and self.hover_popup.isVisible() and self.hover_popup.isActiveWindow())))
        if active != self.last_active or owned_popup_open != self.last_owned_popup_open:
            self.last_active = active
            self.last_owned_popup_open = owned_popup_open
            self.update_resize_edges()
            self._activation_timer.stop()
            if not active:
                self._avatar_activation_until = 0.0
            if active and not self.panel_visible and not owned_popup_open:
                # Some compositors activate a window just before delivering the
                # avatar press. Let that gesture own the reveal in either order.
                self._activation_timer.start()
            else:
                self.send_window_focus()

    def send_window_focus(self):
        if self.page_loaded:
            self.web.page().runJavaScript(
                f'setWindowActive({json.dumps(bool(self.last_active))}, '
                f'{json.dumps(self.last_owned_popup_open)}, {json.dumps(monotonic() < self._avatar_activation_until)})'
            )
        self._avatar_activation_until = 0.0

    def page_ready(self, loaded):
        if loaded:
            # A translucent Qt WebEngine page marks its internal render surface
            # as always on top, bypassing the QWidget sibling order during
            # desktop composition. Restore normal stacking for each new page,
            # including the replacement created after a tray idle release.
            for surface in self.web.findChildren(QWidget):
                if surface.inherits('QQuickWidget'):
                    surface.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, False)
            self.update()
            self.page_loaded = True
            self.update_dictionary_availability()
            if self.pending_frontend_query:
                query, self.pending_frontend_query = self.pending_frontend_query, ''
                self.web.page().runJavaScript('setQuery(' + json.dumps(query, ensure_ascii=False) + ')')
                self.search(query)
            self.last_active = None
            self.sync_focus()
            if self.lookup_prompt_requested:
                self.lookup_prompt_requested = False
                self.open_lookup_prompt()

    def accept_connection(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda sock=socket: self.read_connection(sock))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self.read_connection(socket)

    def read_connection(self, socket):
        try:
            payload = json.loads(bytes(socket.readAll()).decode('utf-8'))
            query = str(payload.get('query', '')).strip()
        except (UnicodeDecodeError, ValueError, AttributeError):
            return
        if payload.get('prompt'):
            self.open_lookup_prompt()
            return
        if query:
            self.query = query
            if not self.page_loaded:
                self.closed_view = {}
                self.pending_frontend_query = query
                self.show_and_raise()
                return
            self.web.page().runJavaScript('setQuery(' + json.dumps(query, ensure_ascii=False) + ')')
            self.search(query)
        self.show_and_raise()

    def open_lookup_prompt(self):
        self.show_and_raise()
        if not self.page_loaded:
            self.lookup_prompt_requested = True
            return
        if self.lookup_prompt is not None:
            self.lookup_prompt.raise_()
            self.lookup_prompt.activateWindow()
            return
        self.hover_worker.cancel()
        prompt = QInputDialog(self, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.lookup_prompt = prompt
        prompt.setWindowTitle('Japanese Lookup')
        prompt.setLabelText('Enter word:')
        prompt.setInputMode(QInputDialog.InputMode.TextInput)
        prompt.setModal(True)
        prompt.finished.connect(self.finish_lookup_prompt)
        prompt.show()
        prompt.raise_()
        prompt.activateWindow()

    def finish_lookup_prompt(self, result):
        prompt = self.lookup_prompt
        self.lookup_prompt = None
        query = prompt.textValue().strip()
        prompt.deleteLater()
        if result == QDialog.DialogCode.Accepted and query:
            self.web.page().runJavaScript('setQuery(' + json.dumps(query, ensure_ascii=False) + ')')
            self.search(query)
        # Let the dialog finish closing before restoring keyboard focus to its owner.
        QTimer.singleShot(0, self.show_and_raise)

    def show_and_raise(self):
        if self.isMinimized(): self.showNormal()
        else: self.show()
        self.raise_()
        self.activateWindow()
        if not (getattr(self, 'dictionary_overlay', None) and self.dictionary_overlay.isVisible()):
            self.web.setFocus(Qt.FocusReason.ShortcutFocusReason)
        if self.page_loaded:
            self.web.page().runJavaScript('setWindowActive(true); showPanel()')
        self.apply_background_blur()
        self.last_active = None
        QTimer.singleShot(350, self.sync_focus)

    def connect_web_page(self):
        page = self.web.page()
        page.setBackgroundColor(QColor(0, 0, 0, 0))
        self.channel = QWebChannel(page)
        self.channel.registerObject('app', self.bridge)
        page.setWebChannel(self.channel)

    def release_closed_renderer(self):
        if self.isVisible() or self.quitting or self.renderer_released:
            return
        # The renderer owns the current view until its asynchronous snapshot
        # arrives. Give a busy page time to reply, without retaining a hung one.
        if self.ocr_busy or monotonic() < self.view_snapshot_deadline:
            self.renderer_idle.start()
            return
        self.view_snapshot_deadline = 0
        self.avatar.clear_image()
        self.hide_hover_popup()
        if self.hover_popup is not None:
            self.hover_popup.deleteLater()
            self.hover_popup = self.popup_channel = None
            self.popup_ready = False
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        self.page_loaded = False
        self.renderer_released = True
        self.release_anki_pane()
        if isinstance(self.closed_view.get('query'), str):
            self.query = self.closed_view['query']
        previous = self.web.page()
        self.web.setPage(QWebEnginePage(self.web))
        if shiboken6.isValid(previous):
            previous.deleteLater()
        self.connect_web_page()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.pane_animation.sync()

    def showEvent(self, event):
        super().showEvent(event)
        if self.windowHandle():
            self.windowHandle().installEventFilter(self.pane_animation)
        self.pane_animation.sync()
        self.renderer_idle.stop()
        self.view_snapshot_deadline = 0
        if self.tray_media is not None:
            rotate_avatar, rotate_background = self.tray_media
            self.tray_media = None
            if self.settings['avatar_enabled'] and not self.settings['avatar_hidden']:
                if self.renderer_released:
                    self.avatar.set_image(self.settings['avatar'])
                elif self.avatar.movie:
                    self.avatar.movie.setPaused(False)
                if rotate_avatar:
                    self.avatar_timer.start()
            if rotate_background and not self.settings['background_hidden']:
                self.background_timer.start()
        if self.renderer_released:
            self.renderer_released = False
            self.load_page()

    def toggle_keep_above(self):
        enabled = not self.keep_above_enabled
        previous = self.keep_above_enabled
        if self.desktop_support.pin == 'manual':
            return previous
        if self.desktop_support.pin == 'qt':
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
            self.keep_above_enabled = enabled
            self.settings['keep_above'] = enabled
            self.save_preferences()
            self.show_and_raise()
            return enabled
        try:
            write_keep_above_rule(enabled)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            try:
                write_keep_above_rule(previous)
            except (OSError, RuntimeError, subprocess.SubprocessError):
                pass
            QMessageBox.warning(self, 'Keep above windows', str(error))
            return previous
        self.keep_above_enabled = enabled
        if enabled:
            self.raise_()
            self.activateWindow()
        return enabled

    def toggle_avatar_vertical_position(self):
        self.mirror_for_layout('vertical')
        if self.settings['split_orientation'] == 'vertical':
            self.settings['avatar_top'] = not self.settings['avatar_top']
            self.apply_side()
            self.restore_splitter_ratio()
            self.save_preferences()
            return self.settings['avatar_top']
        is_top = self.settings['avatar_vertical_position'] != 'top'
        self.settings['avatar_vertical_position'] = 'top' if is_top else 'bottom'
        self.avatar.update()
        if self._panel_input_masked:
            self.apply_panel_input_mask()
        self.save_preferences()
        return is_top

    def quit_app(self):
        self.quitting = True
        self.hide_hover_popup(reset_scan=False)
        self.save_window_state()
        self.tray.hide()
        self.server.close()
        self.db.close()
        QApplication.instance().quit()

    def apply_side(self):
        is_vertical = self.settings['split_orientation'] == 'vertical'
        self.splitter.setOrientation(Qt.Orientation.Vertical if is_vertical else Qt.Orientation.Horizontal)
        self.set_splitter_handle_visible(self.panel_visible)
        self.sync_facing_page()
        avatar_index = ((0 if self.settings['avatar_top'] else 1) if is_vertical
                        else (1 if self.settings['avatar_right'] else 0))
        self.splitter.insertWidget(avatar_index, self.avatar)
        self.avatar.setVisible(self.settings.get('avatar_enabled',True))
        if self._panel_input_masked:
            QTimer.singleShot(0, self.apply_panel_input_mask)
        QTimer.singleShot(0, self.apply_background_blur)

    def flip_horizontal(self):
        self.mirror_for_layout('sides')
        self.settings['avatar_right'] = not self.settings['avatar_right']
        if self.settings['split_orientation'] == 'horizontal':
            self.apply_side()
            self.restore_splitter_ratio()
        self.avatar.update()
        if self._panel_input_masked:
            self.apply_panel_input_mask()
        self.save_preferences()
        self.web.page().runJavaScript('paneOrderChanged(' + json.dumps(self.settings) + ')')

    def swap_panes(self):
        vertical = self.settings['split_orientation'] == 'vertical'
        current = ((3 if self.settings['avatar_top'] else 1) if vertical
                   else (0 if self.settings['avatar_right'] else 2))
        position = (current + 1) % 4
        self.settings['split_orientation'] = 'vertical' if position % 2 else 'horizontal'
        if position % 2:
            self.settings['avatar_top'] = position == 3
        else:
            self.settings['avatar_right'] = position == 0
        self.apply_side()
        self.restore_splitter_ratio()
        self.avatar.update()
        self.save_preferences()
        self.web.page().runJavaScript('paneOrderChanged(' + json.dumps(self.settings) + ')')

    def rotate_panes(self):
        self.swap_panes()
        return self.settings['split_orientation'] == 'vertical'

    def mirror_for_layout(self,action):
        if action == 'sides':
            layout = self.settings['navbar_layout']
            for icon in (*layout['icons'].values(), *layout['designs'].values()):
                if icon.get('mirror'):
                    icon['flipped'] = not icon.get('flipped', False)
        for kind in ('avatar','background'):
            if self.settings.get(kind+'_auto_mirror_'+action,False):
                key=kind+'_mirror_x';self.settings[key]=not self.settings.get(key,False)
        self.avatar.scale_image()
        if getattr(self,'manager_background',None):self.update_manager_background_color()
        if self.page_loaded:self.web.page().runJavaScript('applyPreferences('+json.dumps(self.settings)+')')

    def save_preferences(self):
        self.remember_window_state()
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        # Keep the previous settings intact if shutdown interrupts an autosave.
        data = json.dumps(self.settings, ensure_ascii=False, indent=2).encode('utf-8')
        output = QSaveFile(str(CONFIG_FILE))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
            raise OSError(output.errorString())

    def load_page(self):
        self.page_loaded = False
        custom = '\n'.join((ROOT / name).read_text(encoding='utf8') for name in
                           ('theme_editor.css', 'pane_frame.css', 'xp_chrome.css'))
        markup = (ROOT / 'floating_page.html').read_text(encoding='utf-8')
        anki_icon = (ROOT / 'assets/stats/anki.svg').read_text().replace(
            '<svg ', '<svg width="19" height="19" fill="currentColor" aria-hidden="true" ')
        markup = markup.replace('<!-- ANKI_ICON -->', anki_icon)
        markup = markup.replace('/* DISCLOSURE_JS */',(ROOT/'disclosures.js').read_text())
        markup = markup.replace('/* CONTRAST_JS */', (ROOT / 'appearance_contrast.js').read_text())
        markup = markup.replace('/* ENTRY_FONT_JS */', entry_scripts())
        markup = markup.replace('/* LOOKUP_GRID_JS */', (ROOT/'search_history.js').read_text()+'\n'+(ROOT / 'lookup_grid.js').read_text())
        markup = markup.replace('/* NAVBAR_LAYOUT_JS */', '\n'.join(
            (ROOT / script).read_text() for script in ('navbar_layout.js', 'navbar_designs.js', 'navbar_colors.js', 'navbar_tools.js')))
        markup = markup.replace('/* BASE_CSS */', DEFAULT_CSS + (ROOT / 'reading_stats.css').read_text() + (ROOT / 'pitch_accent.css').read_text()+(ROOT/'entry_style.css').read_text()+(ROOT/'translation.css').read_text()+(ROOT/'screen_ocr.css').read_text()+(ROOT/'manga_ocr.css').read_text()).replace('/* CUSTOM_CSS */', custom)
        markup = markup.replace('INITIAL_QUERY', html.escape(self.query, quote=True))
        page_settings = {
            key: self.settings[key] for key in ('panel_opacity', 'panel_darkness', 'panel_color', 'text_color_mode', 'custom_text_color', 'blur_px', 'auto_fade',
                'fade_only_when_inactive',
                'fade_delay_ms', 'fade_in_ms', 'fade_out_ms', 'avatar_reveal_hover', 'avatar_reveal_click',
                'search_as_you_type', 'navbar_auto_hide', 'lookup_split', 'lookup_ratio', 'avatar_enabled', 'avatar_hidden', 'background_hidden', 'font_headword', 'font_reading', 'font_definition', 'font_example', 'font_frequency', 'font_pitch', 'background_crossfade', 'background_fade_ms', 'background_seconds')}
        page_settings['background_url'] = self.background_url()
        page_settings['definition_search_used'] = self.settings['definition_search_used']
        page_settings['resume_view'] = self.closed_view.get('view', '')
        self.closed_view = {}
        page_settings['navbar_layout'] = self.settings['navbar_layout']
        page_settings['navbar_icon_directory'] = QUrl.fromLocalFile(str(CONFIG_DIR / 'navbar-icons') + '/').toString()
        page_settings.update({key:value for key,value in self.settings.items() if key.startswith(('avatar_auto_mirror_','background_auto_mirror_','background_mirror_')) or key=='avatar_fill_pane'})
        page_settings.update({key:self.settings[key] for key in ('dictionary_image_blur','dictionary_image_opacity','avatar_image_opacity','avatar_image_blur','avatar_background_color','avatar_corner_radius','avatar_corner_mode','dictionary_corner_radius','dictionary_corner_mode')})
        page_settings.update({key:value for key,value in self.settings.items() if key.startswith('background_show_')})
        page_settings.update({key:self.settings[key] for key in ('lookup_grid','lookup_pane_views','lookup_pane_groups','lookup_slot_views','lookup_slot_sizes','lookup_slot_queries','lookup_column_weights','lookup_row_weights')})
        page_settings.update({key:value for key,value in self.settings.items() if key.startswith(('entry_color_','entry_override_'))})
        page_settings['font_family'] = self.settings['font_family']
        page_settings['entry_order'] = self.settings['entry_order']
        page_settings['entry_order_horizontal'] = self.settings['entry_order_horizontal']
        page_settings['entry_order_vertical'] = self.settings['entry_order_vertical']
        page_settings['vertical_entries'] = self.settings['vertical_entries']
        page_settings['entry_column_characters'] = self.settings['entry_column_characters']
        page_settings.update({key:self.settings[key] for key in ('entry_position_horizontal','entry_position_vertical')})
        page_settings['font_choices'] = font_choices()
        page_settings['keep_above'] = self.keep_above_enabled
        page_settings['desktop_support'] = self.desktop_support.public()
        page_settings['avatar_vertical_position'] = self.settings['avatar_vertical_position']
        page_settings['avatar_top'] = self.settings['avatar_top']
        page_settings['avatar_right'] = self.settings['avatar_right']
        page_settings['split_orientation'] = self.settings['split_orientation']
        page_settings['animation'] = self.settings['animation']
        markup = markup.replace('INITIAL_SETTINGS', json.dumps(page_settings).replace('<', '\\u003c'))
        scripts = (ROOT / 'translation.js').read_text() + '\n' + (ROOT / 'stats_services.js').read_text() + '\n' + (ROOT / 'stats_source_settings.js').read_text() + '\n' + (ROOT / 'reading_stats.js').read_text() + '\n' + (ROOT / 'profile_page.js').read_text() + '\n' + (ROOT / 'reading_history.js').read_text() + '\n' + (ROOT / 'kanji_grid.js').read_text() + '\n' + (ROOT / 'anki_insights.js').read_text() + '\n' + (ROOT / 'dictionary_downloads.js').read_text() + '\n' + (ROOT / 'popup_settings.js').read_text() + '\nsetPopupPreferences(' + json.dumps(self.popup_config.values) + ');\n' + (ROOT / 'popup_scanner.js').read_text() + '\n' + (ROOT / 'character_links.js').read_text() + '\nbindCharacterLinks(document.getElementById("lookup-area"));'
        scripts += '\n' + (ROOT / 'ocr_words.js').read_text()
        scripts += '\n' + (ROOT / 'capture_games.js').read_text() + '\n' + (ROOT / 'screen_ocr.js').read_text()
        scripts += '\n' + (ROOT / 'manga_ocr.js').read_text()
        scripts += '\n' + (ROOT / 'word_actions.js').read_text()
        scripts += '\n' + (ROOT / 'anki_preferences.js').read_text()
        scripts += '\n' + (ROOT / 'anki_pane.js').read_text()
        scripts += '\n' + (ROOT / 'theme_editor.js').read_text()
        scripts += '\n' + (ROOT / 'font_presets.js').read_text()
        scripts += '\n' + (ROOT / 'pane_animation.js').read_text()
        markup = markup.replace('</style>', (ROOT / 'word_actions.css').read_text() +
                                (ROOT / 'anki_pane.css').read_text() +
                                (ROOT / 'anki_preferences.css').read_text() + '</style>', 1)
        markup = markup.replace('</body>', '<script>' + scripts + '</script></body>')
        self.web.setHtml(markup, QUrl.fromLocalFile(str(ROOT) + '/'))

    def prepare_learning_profile(self, identifier):
        directory = self.learning_profiles.directory(identifier)
        # The original profile owns the existing ledger. Additional profiles
        # start with no subscriptions, even on a machine running GSM or Mokuro.
        initial_cutoff = self.source_settings.values['day']['cutoff_hour'] if hasattr(self, 'source_settings') else 0
        collection = self.anki_directory(identifier) / 'anki' / 'Ukijiten' / 'collection.anki2'
        settings = StatsSettings(directory, auto_connect=identifier == 'main', cutoff_hour=initial_cutoff,
                                 private_collection=collection)
        reset_interrupted_connections(directory)
        store = ReadingStats(directory / 'reading-stats.sqlite3')
        values = settings.values
        try:
            store.set_preference('day_cutoff_hour', values['day']['cutoff_hour'])
            store.set_preference('source_metrics', source_metrics(values))
            store.set_preference('anki_config_version', config_version(values['anki']))
            store.set_preference('capture', values['gsm']['enabled'])
        except Exception:
            store.db.close()
            raise
        return directory, settings, store

    def start_learning_profile(self, prepared):
        self.stats_dir, self.source_settings, self.stats_store = prepared
        values = self.source_settings.values
        if self.learning_profiles.active == 'main':
            self.dictionary_sources = self.source_settings
        elif not hasattr(self, 'dictionary_sources'):
            self.dictionary_sources = StatsSettings(CONFIG_DIR)
        self.screen_ocr.daily_seconds = self.stats_store.ocr_reading_seconds
        self.screen_ocr.set_study_cutoff(values['day']['cutoff_hour'])
        self.capture_games = CaptureGames(self.stats_dir, self.stats_store, self.screen_ocr, self)
        self.capture_games.note_requested.connect(self.browse_anki_note)
        self.capture_games.changed.connect(self.update_capture_games)
        self.capture_games.stats_deleted.connect(self.refresh_reading_stats)
        self.capture_games.reply.connect(self.capture_game_reply)
        self.stats_feed = StatsFeed(self.stats_store, self.refresh_reading_stats, self, url=values['gsm']['url'])
        database = self.stats_dir / 'reading-stats.sqlite3'
        self.mokuro_browser_feed = MokuroBrowserFeed(database, values['mokuro_browser'], self.refresh_reading_stats, self)
        self.anki_stats_feed = AnkiStatsFeed(database, values['anki']['paths'], self.refresh_reading_stats, self)
        self.anki_stats_feed.config = copy.deepcopy(values['anki'])

    def close_learning_profile(self):
        for source in (self.stats_feed, self.mokuro_browser_feed, self.anki_stats_feed, self.capture_games):
            source.close()
            source.deleteLater()
        self.stats_store.db.close()

    def profile_gsm_path(self):
        path = self.source_settings.values['gsm_history']['path']
        return path or ('' if self.learning_profiles.active == 'main' else False)

    def change_learning_profile(self, request):
        profiles = self.learning_profiles
        identifier, names = profiles.plan(request)
        if identifier != profiles.active:
            if self.stats_refresh_future or self.stats_import_future:
                raise ValueError('Wait for the current import or refresh to finish.')
            if any(item.future and not item.future.done() for item in self.cloud_connections.values()):
                raise ValueError('Finish connecting the service before switching profiles.')
            prepared = self.prepare_learning_profile(identifier)
            ocr = self.screen_ocr
            try:
                # Attribute the last visible frame and any fractional reading
                # time to the outgoing learner before changing the receiver.
                if ocr.reading_sample.isActive():
                    ocr.reading_sample.stop()
                    ocr.commit_reading_sample()
                ocr.count_reading_time(monotonic())
                ocr.save_reading_time()
                profiles.commit(identifier, names)
            except Exception:
                prepared[2].db.close()
                raise
            self.stats_notice_timer.stop()
            self.stats_refresh_notice = ''
            self.stats_decks_poll.stop()
            if self.stats_decks_future:
                self.stats_decks_future.cancel()
                self.stats_decks_future = None
            self.anki_insights_poll.stop()
            for _, _, future in self.anki_insights_jobs:
                future.cancel()
            self.anki_insights_jobs.clear()
            self.refresh_auth_queue.clear()
            self.refresh_auth_attempted.clear()
            self.refresh_auth_succeeded = False
            self.close_cloud_connections()
            self.cloud_connections.clear()
            self.manga_reading_history = self.manga_reading_scope = None
            self.manga_ocr.reset_tab()
            self.update_manga_ocr()
            ocr.overlay_contexts.clear()
            ocr.reset_reading()
            ocr.recognized = ''
            if ocr.in_use:
                ocr.scan_epoch += 1
                ocr.send_settings()
            paused = ocr.stats_paused
            self.close_learning_profile()
            self.start_learning_profile(prepared)
            self.reset_anki_connection()
            ocr.set_stats_paused(paused)
            ocr.notify()
            if self.page_loaded:
                self.bridge.capture_updated.emit('resetProfileGames', json.dumps(self.capture_game_snapshot()))
            if ocr.in_use:
                ocr.probe_game()
        else:
            profiles.commit(identifier, names)
        self.bridge.stats_updated.emit(self.reading_stats_payload())

    def require_profile(self, identifier):
        if identifier != self.learning_profiles.active:
            raise ValueError('The active profile changed. Reopen Profile and try again.')

    def reading_stats_payload(self):
        data = self.stats_store.summary()
        data['profiles'] = self.learning_profiles.public()
        data['profile_games'] = {key: game['title'] for key, game in self.capture_games.profiles.items()}
        data['source_settings'] = self.source_settings.public()
        data['kanji_grid_options'] = self.kanji_grid_preferences()
        data['cloud_connections'] = connection_summary(self.stats_dir)
        data['imported_files'] = list_assets(self.stats_store)
        data['manual_entries'] = [dict(zip(('id','day','description','characters','seconds'),row)) for row in self.stats_store.db.execute("SELECT key,day,source,characters,seconds FROM readings WHERE kind='manual' ORDER BY day DESC,key DESC")]
        data['refreshing'] = bool(self.stats_refresh_future)
        data['importing'] = bool(self.stats_import_future)
        data['anime_importing'] = self.stats_anime_service
        data['refresh_notice'] = self.stats_refresh_notice
        data['anki_status'] = self.anki_stats_feed.status
        data['texthooker_status'] = self.stats_feed.status
        data['browser_status'] = self.mokuro_browser_feed.status
        active_sources = []
        if self.screen_ocr.collecting_stats:
            active_sources.append('Screen OCR (OBS)' if self.screen_ocr.settings['source'] == 'obs' else 'Screen OCR')
        if self.stats_feed.status.startswith('Live'):
            active_sources.append('GSM texthooker')
        if self.mokuro_browser_feed.is_live:
            active_sources.append('Mokuro Browser')
        data['active_reading_sources'] = active_sources
        data['status'] = ' · '.join(active_sources) if active_sources else 'No active reading source'
        if self.stats_import_future:
            data['status'] += ' · Importing…'
        return json.dumps(data, ensure_ascii=False)

    def refresh_reading_stats(self):
        if self.page_loaded:
            self.web.page().runJavaScript('hasStatsPane()', self.refresh_visible_reading_stats)

    def record_screen_ocr_reading(self, session, text, seconds, characters, source, captured):
        self.stats_store.record_game_ocr(session, text, seconds, characters, source, captured)
        self.refresh_reading_stats()

    def refresh_visible_reading_stats(self, visible):
        if visible and self.page_loaded:
            self.bridge.stats_updated.emit(self.reading_stats_payload())

    def lookup_view_arguments(self, view, identifier=''):
        if view == 'anki':
            return []
        if view == 'settings':
            return [self.settings]
        if view == 'stats':
            return [json.loads(self.reading_stats_payload())]
        if view == 'translation':
            return [self.translator.settings.public()]
        if view == 'capture':
            self.screen_ocr.probe_game()
            return self.capture_view_arguments()
        if view == 'capture-history' and identifier in self.capture_games.profiles:
            return [json.loads(self.reading_stats_payload()), {'source': profile_source(identifier)}]
        if view == 'popup':
            return [self.popup_config.values, metadata_sources(self.db)]
        if view in ('dictionaries', 'collapse-defaults'):
            self.ensure_dictionary_manager()
            if view == 'dictionaries':
                return self.dictionary_settings_view()
            return [self.popup_config.values, json.loads(self.dictionary_payload())]
        raise ValueError('This pane view is unavailable.')

    def open_reading_stats(self, history_source=''):
        self.hide_hover_popup()
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        if getattr(self, 'dictionary_overlay', None):
            self.close_dictionary_manager()
        self.bridge.stats_opened.emit(self.reading_stats_payload(), history_source)

    def open_anki_reviewer(self):
        self.hide_hover_popup()
        if getattr(self, 'dictionary_overlay', None):
            self.close_dictionary_manager()
        self.web.page().runJavaScript('openAnkiPage()')

    def anki_directory(self, identifier=None):
        return data_path('ukijiten/anki-profiles') / (identifier or self.learning_profiles.active)

    def anki_pane(self):
        if self.anki_reviewer is None:
            from anki_pane import AnkiPane
            self.anki_reviewer = AnkiPane(self, self.anki_directory())
        return self.anki_reviewer

    def browse_anki_note(self, note):
        pane = self.anki_pane()
        pane.pending_note = note
        self.open_anki_reviewer()
        if pane.token and not pane.busy:
            pane.refresh()

    def anki_action(self, token, action, data):
        if action == 'attach':
            self.anki_pane()
        if self.anki_reviewer:
            self.anki_reviewer.action(token, action, data)

    def release_anki_pane(self):
        if self.anki_reviewer:
            self.anki_reviewer.shutdown()
            self.anki_reviewer.deleteLater()
            self.anki_reviewer = None

    def reset_anki_connection(self):
        if self.anki_reviewer:
            self.release_anki_pane()
            if self.page_loaded:
                self.web.page().runJavaScript('updateLookupViews("reconnectAnkiPane")')

    def open_translation(self):
        self.hover_worker.cancel();self.lookup_worker.cancel();self.cancel_additional_lookups()
        self.hide_hover_popup()
        self.web.page().runJavaScript('openTranslation('+json.dumps(self.translator.settings.public())+')')

    def capture_game_snapshot(self):
        return dict(self.capture_games.snapshot(), learner=self.learning_profiles.active)

    def capture_view_arguments(self):
        return [json.loads(self.screen_ocr.payload()), self.capture_game_snapshot(),
                json.loads(self.screen_ocr.transcript_payload()), self.manga_ocr.payload(),
                {'game': self.screen_ocr.in_use, 'manga': self.manga_ocr.in_use}]

    def open_screen_ocr(self, initial=None):
        self.hover_worker.cancel()
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        self.hide_hover_popup()
        if getattr(self, 'dictionary_manager_open', False):
            self.close_dictionary_manager()
        args = [*self.capture_view_arguments(), initial]
        self.bridge.capture_opened.emit(json.dumps(args, ensure_ascii=False))
        self.screen_ocr.probe_game()

    def open_manga_ocr(self):
        self.open_screen_ocr({'tab': 'ocr', 'section': 'manga'})

    def update_capture_locks(self):
        locks = {'game': self.screen_ocr.in_use, 'manga': self.manga_ocr.in_use}
        if locks != self._capture_locks:
            self._capture_locks = locks
            self.bridge.capture_updated.emit('updateCaptureLocks', json.dumps(locks))

    def manga_shortcut_available(self, shortcut):
        pad = self.screen_ocr.gamepad
        if not self.screen_ocr.gamepad_overlay_running or pad.kind != 'keyboard':
            return True
        aliases = {'Ctrl': 'CTRL', 'Alt': 'ALT', 'Shift': 'SHIFT', 'Meta': 'META',
                   'ArrowLeft': 'LEFT', 'ArrowRight': 'RIGHT', 'ArrowUp': 'UP', 'ArrowDown': 'DOWN',
                   'Backquote': 'GRAVE', 'Backslash': 'BACKSLASH', 'BracketLeft': 'LEFTBRACE',
                   'BracketRight': 'RIGHTBRACE', 'Equal': 'EQUAL', 'Quote': 'APOSTROPHE', 'Period': 'DOT'}
        keys = {aliases.get(key, key.removeprefix('Key').removeprefix('Digit').upper())
                for key in shortcut.split('+')}
        bindings = pad.bindings['keyboard']
        reserved = bindings.values() if pad.active else (bindings['activate'],)
        modifiers = {'LEFTCTRL': 'CTRL', 'RIGHTCTRL': 'CTRL', 'LEFTALT': 'ALT', 'RIGHTALT': 'ALT',
                     'LEFTSHIFT': 'SHIFT', 'RIGHTSHIFT': 'SHIFT', 'LEFTMETA': 'META', 'RIGHTMETA': 'META'}
        return not any({modifiers.get(key, key) for code in binding if (key := code.removeprefix('KEY_'))} <= keys
                       for binding in reserved)

    @Slot()
    def update_manga_ocr(self):
        if not self.page_loaded:
            return
        state = self.manga_ocr.payload()
        self.bridge.capture_updated.emit('updateMangaOcr', json.dumps(state, ensure_ascii=False))
        self.update_capture_locks()

    @Slot(str, str)
    def record_manga_ocr(self, digest, text):
        if digest.startswith('image:'):
            key = 'manga-ocr:' + digest
            if self.stats_store.db.execute('SELECT 1 FROM readings WHERE key=?', (key,)).fetchone() is None:
                if self.stats_store.record(key, text, source='Manga OCR'):
                    self.refresh_reading_stats()
            return
        settings = self.manga_ocr.settings
        scope = (settings['source'], self.manga_ocr.window_id if settings['source'] == 'window' else self.manga_ocr.tab)
        if self.manga_reading_scope != scope:
            history = MangaReadingHistory()
            if self.manga_reading_scope is None:
                # Continue an interrupted share using recent Manga OCR history.
                recent = self.stats_store.db.execute("""
                    SELECT reading_texts.text FROM readings JOIN reading_texts USING (key)
                    WHERE readings.source = 'Manga OCR' AND readings.key GLOB 'manga-ocr:*'
                        AND readings.captured >= unixepoch() - 2700
                    ORDER BY readings.captured DESC LIMIT 160
                """).fetchall()
                for (sample,) in reversed(recent):
                    history.remember([key for line in sample.splitlines() if (key := japanese_characters(line))])
            self.manga_reading_scope = scope
            self.manga_reading_history = history
        fresh = self.manga_reading_history.new_text(text)
        key = 'manga-ocr:' + digest
        if fresh and self.stats_store.db.execute('SELECT 1 FROM readings WHERE key=?', (key,)).fetchone() is None:
            if self.stats_store.record(key, fresh, source='Manga OCR'):
                self.refresh_reading_stats()

    def scan_manga_clipboard(self):
        manga = self.manga_ocr
        if manga.settings['source'] != 'url':
            return
        image = self.clipboard_image_bytes()
        if image:
            manga.scan_clipboard_image(image)
            return
        address = QApplication.clipboard().text().strip()
        if address:
            manga.scan_url(address)
        else:
            manga.set_status('Copy an image or its address from the browser first.')

    @Slot(str)
    def show_manga_preview(self, image):
        if self.page_loaded:
            self.bridge.manga_area_preview.emit(image)

    @Slot(str)
    def update_capture_games(self, payload):
        if self.page_loaded:
            self.bridge.capture_updated.emit('updateCaptureGames', payload)

    def record_mined_word(self, note, source, term, reading, sentence):
        self.stats_store.record_ocr_word(note, source, term, reading, sentence)
        if self.page_loaded:
            self.web.page().runJavaScript('updateLookupViews("refreshGameWords",' + json.dumps(source) + ')')

    @Slot(str)
    def capture_game_reply(self, payload):
        if self.page_loaded:
            self.bridge.capture_updated.emit('captureGameReply', payload)

    @Slot(str)
    def update_ocr_transcript(self, payload):
        if self.page_loaded:
            self.bridge.capture_updated.emit('updateOcrTranscript', payload)

    @Slot()
    def update_ocr_gamepad(self):
        if self.page_loaded:
            payload = json.dumps(self.screen_ocr.gamepad.payload())
            self.bridge.capture_updated.emit('updateOcrGamepad', payload)

    @Slot(str)
    def update_screen_ocr(self, payload):
        if self.screen_ocr_preview_hidden and not self.screen_ocr.selecting:
            self.restore_screen_ocr_preview_window()
        if self.page_loaded:
            self.bridge.capture_updated.emit('updateScreenOcr', payload)
            self.update_capture_locks()
            source = self.screen_ocr.settings['source'] if self.screen_ocr.collecting_stats else None
            if getattr(self, '_active_ocr_stats_source', None) != source:
                self._active_ocr_stats_source = source
                self.refresh_reading_stats()

    def prepare_screen_ocr_preview(self):
        self.screen_ocr_preview_hidden = self.isVisible()
        if self.screen_ocr_preview_hidden:
            self.hide()
        QTimer.singleShot(250, self.screen_ocr.request_preview_frame)
        QTimer.singleShot(1200, self.restore_screen_ocr_preview_window)

    def restore_screen_ocr_preview_window(self):
        if self.screen_ocr_preview_hidden:
            self.screen_ocr_preview_hidden = False
            self.show_and_raise()

    @Slot(str)
    def show_screen_ocr_preview(self, image):
        self.restore_screen_ocr_preview_window()
        if self.page_loaded:
            self.web.page().runJavaScript('showLookupOcrPreview(' + json.dumps(image) + ')')

    def close_cloud_connections(self):
        for connection in self.cloud_connections.values():connection.close()

    def start_cloud_connection(self, provider, for_refresh=False):
        if provider not in ('google_drive','mega','onedrive'):return
        if self.stats_refresh_future and not for_refresh:return
        previous=self.cloud_connections.get(provider)
        if previous and not previous.future.done():return
        if previous:previous.close()
        connection=BrowserCloudConnection(self.stats_dir,provider,self)
        self.cloud_connections[provider]=connection
        connection.finished.connect(lambda name, success: self.finish_cloud_connection(name, success, for_refresh)
                                    if self.cloud_connections.get(name) is connection else None)
        connection.start()
        self.refresh_reading_stats()

    def finish_cloud_connection(self,provider,success,for_refresh):
        self.refresh_reading_stats()
        if for_refresh:
            self.refresh_auth_succeeded |= success
            self.continue_refresh_authentication()

    def continue_refresh_authentication(self):
        if self.refresh_auth_queue:
            provider=self.refresh_auth_queue.pop(0)
            self.start_cloud_connection(provider,for_refresh=True)
        elif self.refresh_auth_succeeded:
            self.refresh_auth_succeeded=False
            self.refresh_external_stats(auth_retry=True)

    def refresh_external_stats(self, auth_retry=False):
        if self.stats_refresh_future or self.stats_import_future:
            return
        if any(connection.future and not connection.future.done() for connection in self.cloud_connections.values()):
            self.stats_refresh_notice='Sign-in is in progress.'
            self.stats_notice_timer.start()
            self.refresh_reading_stats()
            return
        if not auth_retry:
            self.refresh_auth_attempted=set()
            self.refresh_auth_queue=[]
            self.refresh_auth_succeeded=False
        self.stats_refresh_notice = ''
        self.stats_notice_timer.stop()
        self.stats_refresh_future = self.stats_import_pool.submit(refresh_configured,
            self.stats_dir / 'reading-stats.sqlite3', copy.deepcopy(self.source_settings.values),
            self.stats_dir / 'import-sources')
        self.stats_import_poll.start()
        self.refresh_reading_stats()

    def finish_stats_refresh(self):
        if not self.stats_refresh_future or not self.stats_refresh_future.done():
            return
        self.stats_import_poll.stop()
        future, self.stats_refresh_future = self.stats_refresh_future, None
        try:
            self.stats_refresh_notice = future.result()
        except Exception:
            self.stats_refresh_notice = 'Refresh failed; existing stats were kept.'
        if self.page_loaded:self.web.page().runJavaScript('updateLookupViews("resetAnkiInsights")')
        self.stats_notice_timer.start()
        self.refresh_reading_stats()
        # This completion is only reached from an explicit Refresh action, never
        # from app startup, timers, or opening settings. Prompt at most once per
        # provider for this action, even if its new credentials still fail.
        connections=connection_summary(self.stats_dir)
        mokuro=self.source_settings.values['mokuro']
        if mokuro['enabled']:
            self.refresh_auth_queue=[provider for provider in ('google_drive','mega','onedrive')
                if mokuro[provider]['enabled'] and connections[provider]['state']=='needs_auth'
                and provider not in self.refresh_auth_attempted]
            self.refresh_auth_attempted.update(self.refresh_auth_queue)
            self.continue_refresh_authentication()

    def kanji_grid_preferences(self):
        if not hasattr(self,'_kanji_grid_defaults'):self._kanji_grid_defaults=kanji_options()
        saved=self.stats_store.preference('kanji_grid_options',{})
        try:return clean_kanji_preferences(saved,self._kanji_grid_defaults)
        except ValueError:return dict(self._kanji_grid_defaults)

    def load_anki_insights(self, request_id):
        config=copy.deepcopy(self.source_settings.values['anki'])
        for _,_,future in self.anki_insights_jobs:
            future.cancel()
        self.anki_insights_jobs.append((request_id,config_version(config),self.anki_insights_pool.submit(load_insights,config,options=self.kanji_grid_preferences(),cutoff_hour=self.stats_store.day_cutoff_hour())))
        self.anki_insights_poll.start()

    def finish_anki_insights(self):
        for job in list(self.anki_insights_jobs):
            request_id,version,future=job
            if not future.done():continue
            self.anki_insights_jobs.remove(job)
            if future.cancelled():continue
            if version!=config_version(self.source_settings.values['anki']):continue
            try:payload={'data':future.result()}
            except Exception as error:
                payload={'error':str(error) if isinstance(error,ValueError) else 'Cannot load Anki graphs. Check the connection and selected decks.'}
            if self.page_loaded:
                self.bridge.stats_insights.emit(request_id, json.dumps(payload, ensure_ascii=False))
        if not self.anki_insights_jobs:self.anki_insights_poll.stop()

    def clear_stats_refresh_notice(self):
        self.stats_refresh_notice = ''
        self.refresh_reading_stats()

    def configure_stats_sources(self, previous=None):
        self.stats_refresh_notice = ''
        previous = previous or {}
        values = self.source_settings.values
        if previous.get('day') != values['day']:
            self.screen_ocr.set_study_cutoff(values['day']['cutoff_hour'])
            self.stats_store.set_preference('day_cutoff_hour',values['day']['cutoff_hour'])
        self.stats_store.set_preference('source_metrics', source_metrics(values))
        if any(previous.get('gsm', {}).get(key) != values['gsm'][key] for key in ('url', 'enabled')):
            self.stats_feed.configure(values['gsm']['url'], values['gsm']['enabled'])
        if any(previous.get('mokuro_browser', {}).get(key) != values['mokuro_browser'][key] for key in ('path', 'enabled')):
            self.mokuro_browser_feed.configure(values['mokuro_browser'])
        if self.page_loaded and any(previous.get(key) != values[key] for key in ('day','anki')):
            self.web.page().runJavaScript('updateLookupViews("resetAnkiInsights")')
        if previous.get('anki') != values['anki']:
            self.stats_store.set_preference('anki_config_version', config_version(values['anki']))
            self.anki_stats_feed.config = copy.deepcopy(values['anki'])
            self.anki_stats_feed.paths = values['anki']['paths']
            self.anki_stats_feed.fingerprint = None
            self.anki_stats_feed.update()
        self.refresh_reading_stats()

    def load_stats_decks(self, payload):
        if self.stats_decks_future:
            return
        try:
            draft = json.loads(payload)
            config = self.source_settings.anki_connection(draft)
            self.stats_decks_future = self.stats_import_pool.submit(available_decks, config)
            self.stats_decks_poll.start()
        except (ValueError, TypeError):
            self.web.page().runJavaScript('updateLookupViews("statsDecksLoaded",{error:"Invalid Anki settings."})')

    def finish_stats_decks(self):
        if not self.stats_decks_future or not self.stats_decks_future.done():
            return
        self.stats_decks_poll.stop()
        future, self.stats_decks_future = self.stats_decks_future, None
        try:
            payload = {'decks': future.result()}
        except Exception as error:
            payload = {'error': str(error) if isinstance(error, ValueError) else 'Cannot read Anki decks. Check the connection.'}
        self.web.page().runJavaScript('updateLookupViews("statsDecksLoaded",' + json.dumps(payload) + ')')

    def import_reading_stats(self):
        if not self.source_settings.values['files']['enabled']:
            QMessageBox.information(self, 'Reading history', 'Enable file imports in Profile settings.')
            return
        if self.stats_import_future or self.stats_refresh_future:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, 'Import reading history', '',
            'Reading history (*.csv *.json *.txt *.zip);;All files (*)')
        if paths:
            self.start_stats_import(lambda store: sum(import_path(store,path) for path in paths))

    def start_stats_import(self, operation, anime_service=''):
        if self.stats_import_future or self.stats_refresh_future:
            return False
        self.stats_refresh_notice = ''
        database = self.stats_dir / 'reading-stats.sqlite3'
        def import_files():
            store = ReadingStats(database)
            try:
                return operation(store)
            finally:
                store.db.close()
        self.stats_anime_service = anime_service
        self.stats_import_future = self.stats_import_pool.submit(import_files)
        self.stats_import_poll.start()
        self.refresh_reading_stats()
        return True

    def finish_stats_import(self):
        if not self.stats_import_future or not self.stats_import_future.done():
            return
        self.stats_import_poll.stop()
        future, self.stats_import_future = self.stats_import_future, None
        service, self.stats_anime_service = self.stats_anime_service, ''
        if service:
            try:
                result = future.result()
            except ValueError as error:
                result = {'error': str(error)}
            except Exception:
                result = {'error': 'Could not read anime watch time. Previous totals were kept.'}
            self.web.page().runJavaScript('updateLookupViews("statsAnimeResult",' +
                                         json.dumps(service) + ',' + json.dumps(result) + ')')
            self.refresh_reading_stats()
            return
        try:
            imported = future.result()
            self.web.page().runJavaScript('updateLookupViews("statsImportNotice",' + json.dumps(f'Imported {imported} record' + ('' if imported == 1 else 's')) + ')')
        except Exception as error:
            message = str(error) if isinstance(error, (ValueError, OSError, sqlite3.Error)) else 'Could not import reading history.'
            self.web.page().runJavaScript('updateLookupViews("statsImportNotice",' + json.dumps(message) + ')')
        self.refresh_reading_stats()

    def scanner_dictionaries(self):
        return self.db.execute('SELECT id,title,path,enabled FROM dictionaries ORDER BY sort_order,id').fetchall()

    def open_popup_settings(self):
        self.hover_worker.cancel()
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        if getattr(self, 'dictionary_overlay', None):
            self.close_dictionary_manager()
        dictionaries=metadata_sources(self.db)
        self.web.page().runJavaScript('showPopupSettings(' + json.dumps(self.popup_config.values) + ',' + json.dumps(dictionaries) + ')')

    def open_collapse_settings(self):
        self.hover_worker.cancel();self.lookup_worker.cancel();self.cancel_additional_lookups()
        self.web.page().runJavaScript('showCollapseSettings(' + json.dumps(self.popup_config.values) + ',' + self.dictionary_payload() + ')')

    def popup_application_state(self, state):
        if state != Qt.ApplicationState.ApplicationActive:
            if getattr(self,'page_loaded',False):
                self.web.page().runJavaScript('window.clearPopupScanKeys?.();updateLookupViews("dismissTransientPopups")')
                self.hide_hover_popup()
            if getattr(self,'color_dialog',None):
                self.color_dialog.reject()

    def close_hover_if_outside(self):
        from PySide6.QtGui import QCursor
        if self.hover_popup and not self.hover_popup.geometry().contains(QCursor.pos()):
            self.hover_worker.cancel()
            self.hover_close_timer.stop()

    def segment_overlay_words(self, texts, ready):
        # Reuse the dictionary's Chromium word breaker, including its Japanese
        # dictionary. No second browser or network request is needed.
        if not self.page_loaded:
            ready(None)
            return
        self.web.page().runJavaScript(f'JSON.stringify({json.dumps(texts)}.map(ocrWordRanges))',
                                      lambda result: ready(json.loads(result) if result else None))

    @Slot(str, QPoint, str)
    def scan_overlay_text(self, text, position, context):
        if context not in self.screen_ocr.overlay_contexts:
            return
        target = self.screen_ocr.local_overlay.opened
        if target:
            source = self.screen_ocr.overlay_contexts[context].source
            context = self.screen_ocr.remember_context(source, target.line_text, target.offset)
        self.overlay_context = context
        self.hover_position = position
        self.hover_close_timer.stop()
        self.popup_requested = True
        self.popup_user_position = False
        candidates = [{'text': text[:size], 'length': size} for size in range(len(text), 0, -1)]
        self.hover_worker.submit(json.dumps(candidates, ensure_ascii=False))

    def detach_overlay_popup(self):
        if self.overlay_context:
            self.overlay_context = ''
            self.screen_ocr.local_overlay.popup_closed()
            if self.screen_ocr.overlay_started:
                self.screen_ocr.set_popup_open(False)

    def hide_hover_popup(self, reset_scan=True):
        self.detach_overlay_popup()
        if reset_scan and getattr(self,'page_loaded',False):self.web.page().runJavaScript('window.resetPopupScan?.()')
        self.popup_requested=False
        self.popup_user_position=False
        self.hover_close_timer.stop()
        self.hover_worker.cancel()
        self.character_worker.cancel()
        self.popup_history.clear()
        self.popup_markup = ''
        if self.hover_popup:
            self.hover_popup.hide()
            if self.popup_ready:
                self.bridge.popup_content.emit('', '', False, '')

    def global_popup_click(self,when):
        if not self.hover_popup or not self.hover_popup.isVisible():return
        # WebEngine forwards inside presses asynchronously; allow that message
        # to arrive before deciding that a system-wide press was outside.
        generation=self.popup_generation
        def dismiss_if_outside():
            if generation==self.popup_generation and self.last_popup_press<when-.06 and self.hover_popup and self.hover_popup.isVisible():self.hide_hover_popup()
        QTimer.singleShot(200,dismiss_if_outside)

    def selected_entry_metadata(self, entries):
        return getattr(entries,'metadata',{})

    def metadata_selection(self):
        return self.popup_config.metadata_selection('main_')

    def popup_metadata_selection(self):
        return self.popup_config.metadata_selection()

    def poll_detail_jobs(self):
        pending=[]
        for pane,token,future in self.detail_jobs:
            if not future.done():pending.append((pane,token,future));continue
            try:markup=future.result()
            except Exception:markup='<p class="empty">Unable to load this entry.</p>'
            if self.page_loaded:
                self.bridge.lookup_detail_ready.emit(pane, token, markup)
        self.detail_jobs=pending
        if not pending:self.detail_timer.stop()

    def open_character(self, character, x, y, from_popup=False):
        if not is_character(character):return
        self.hide_hover_popup()
        self.web.page().runJavaScript('openLookupDetail(0,"character",'+json.dumps({'character':character})+')')

    def show_character_results(self, character, markup, error):
        if not self.popup_requested:return
        if error:markup='<p class="empty">'+html.escape(error)+'</p>'
        if markup:self.show_popup_markup(markup,'Character lookup')

    def show_hover_results(self, payload, entries, error):
        if error or not entries:
            if self.overlay_context:
                self.hide_hover_popup()
                return
            self.hover_worker.cancel()
            return
        if self.overlay_context and self.screen_ocr.overlay_started:
            self.screen_ocr.set_popup_open(True)
        self.popup_history=[]
        pitches=self.selected_entry_metadata(entries)
        chunks=[]
        for term,reading,glossary,did,title in entries:
            prepared = getattr(entries, 'definitions', {})
            try: definition = prepared[glossary] if glossary in prepared else render_definition(glossary)
            except (ValueError, TypeError): continue
            if definition is None: continue
            chunks.append(f'<article data-dictionary-id="{did}"><small>{html.escape(title)}</small><h2 data-headword="{html.escape(term,quote=True)}">{headword_markup(term)}</h2><div class="reading">{html.escape(reading)}</div>{pitches.get((term,reading), "")}<div class="definition">{definition}</div></article>')
        self.show_popup_markup(''.join(chunks),'UkiYomi')

    def show_popup_markup(self, markup, title):
        self.popup_requested=True
        self.popup_generation+=1
        self.popup_markup=markup
        self.popup_title=title
        if self.hover_popup is None:
            self.hover_popup=DictionaryView(self)
            self.hover_popup.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
            self.hover_popup.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.hover_popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.hover_popup.page().setBackgroundColor(QColor(Qt.GlobalColor.transparent))
            self.hover_popup.installEventFilter(self)
            self.popup_channel=QWebChannel(self.hover_popup.page());self.popup_channel.registerObject('app',self.bridge)
            self.hover_popup.page().setWebChannel(self.popup_channel)
            self.popup_ready=False
            self._popup_style = None
            markup = (ROOT/'popup_page.html').read_text().replace('/* ENTRY_FONT_JS */', entry_scripts())
            scripts = '\n'.join((ROOT/file).read_text() for file in ('character_links.js', 'word_actions.js', 'theme_editor.js'))
            styles = popup_styles()
            markup = markup.replace('/* CHARACTER_LINKS_JS */', scripts).replace('</style>', styles + '</style>', 1)
            self.hover_popup.setHtml(markup, QUrl.fromLocalFile(str(ROOT)+'/'))
        else:
            self.update_popup_content()

    def update_popup_appearance(self, preview=None):
        if not self.hover_popup or not getattr(self,'popup_ready',False):return
        values={key:value for key,value in self.settings.items() if key.startswith(('font_','entry_color_','entry_override_'))}
        if preview:
            values.update(preview)
        values.update({key:self.popup_config.values[key] for key in CONTENT_KEYS})
        values['highlight_color']=self.settings['navbar_layout']['palette'].get('highlight_color')
        values['background_color']=self.popup_config.values['background_color']
        values.update({key: self.settings[key] for key in ('panel_color', 'panel_darkness', 'panel_opacity',
                       'dictionary_corner_radius', 'dictionary_corner_mode', 'background_hidden')})
        for key in ('match_pane', 'opacity', 'image_dim', 'image_blur'):
            values[key] = self.popup_config.values[key]
        values.update(background_url=self.background_url(),background_show_popup=self.settings.get('background_show_popup',True),dictionary_image_blur=self.settings.get('dictionary_image_blur',0),dictionary_image_opacity=self.settings.get('dictionary_image_opacity',100),background_mirror_x=self.settings.get('background_mirror_x',False),background_mirror_y=self.settings.get('background_mirror_y',False))
        if self._popup_style != values:
            self._popup_style = values
            self.bridge.popup_appearance.emit(json.dumps(values))

    def update_popup_content(self):
        if not self.popup_ready or not self.popup_requested:return
        self.update_popup_appearance()
        self.bridge.popup_content.emit(self.popup_markup, self.popup_title, bool(self.popup_history), self.overlay_context)
        screen=QApplication.screenAt(self.hover_position) or QApplication.primaryScreen();bounds=screen.availableGeometry()
        width=min(self.popup_config.values['popup_width'],bounds.width());height=min(self.popup_config.values['popup_height'],bounds.height())
        self.hover_popup.resize(width,height)
        x=max(bounds.left(),min(self.hover_position.x()+18,bounds.right()-width+1))
        y=self.hover_position.y()+20
        if y+height>bounds.bottom():y=self.hover_position.y()-height-12
        if not getattr(self,'popup_user_position',False):self.hover_popup.move(x,max(bounds.top(),y))
        self.hover_popup.show();self.hover_popup.raise_()

    def search(self, query):
        self.hover_worker.cancel()
        self.web.page().runJavaScript('closeSettings()')
        self.hide_native_manager()
        self.query = query.strip()
        self.lookup_worker.submit(self.query)
        if not self.query:
            self.web.page().runJavaScript('renderResults("")')
            return

    def search_extra_pane(self, pane_id, query):
        if pane_id < 2 or pane_id not in {cell for row in self.settings['lookup_grid'] for cell in row}:
            return
        self.extra_queries[pane_id] = query.strip()
        if pane_id not in self.extra_workers:
            worker = AsyncLookup(self, executor=self.grid_lookup_pool)
            worker.metadata_cache = self.metadata_cache
            worker.metadata_selection_provider = self.metadata_selection
            worker.preset = self.pane_presets.get(pane_id)
            worker.ready.connect(lambda q, entries, error, pid=pane_id:self.display_search_results(q, entries, error, pane_id=pid))
            self.extra_workers[pane_id] = worker
        self.extra_workers[pane_id].submit(self.extra_queries[pane_id])

    def cancel_additional_lookups(self):
        self.secondary_worker.cancel()
        for worker in self.extra_workers.values():worker.cancel()

    def refresh_extra_lookups(self):
        active = {cell for row in self.settings['lookup_grid'] for cell in row}
        for pid, worker in self.extra_workers.items():
            if pid in active and self.extra_queries.get(pid):worker.submit(self.extra_queries[pid])

    def close_extra_lookups(self):
        for worker in self.extra_workers.values():worker.shutdown()
        self.grid_lookup_pool.shutdown(wait=False, cancel_futures=True)

    def display_search_results(self, query, entries, error, secondary=False, pane_id=None):
        if not self.page_loaded:
            return
        if pane_id is not None:
            if pane_id not in {cell for row in self.settings['lookup_grid'] for cell in row}:return
            expected = self.extra_queries.get(pane_id, '')
        else:
            expected=self.secondary_query if secondary else self.query
        if query != expected:
            return
        if not error and query.startswith('/') and query[1:].strip() and not self.settings['definition_search_used']:
            self.settings['definition_search_used'] = True
            self.web.page().runJavaScript('dismissDefinitionHint()')
            self.save_preferences()
        history_pane=pane_id if pane_id is not None else 1 if secondary else 0
        if self.history_requests.get(history_pane)==query:
            self.history_requests.pop(history_pane,None)
            if entries and not error:self.search_history.add(query,entries[0][0])
        if error:
            self.bridge.lookup_results.emit(history_pane, '<div class="empty">' + html.escape(error) + '</div>', query)
            return
        if not entries:
            output = '<div class="empty">No matches in the enabled dictionaries.</div>' if query else ''
        else:
            pitches = self.selected_entry_metadata(entries)
            paths = dict(self.db.execute('SELECT id,path FROM dictionaries'))
            collapsed = set(self.popup_config.values['main_collapsed_paths'])
            chunks = []
            current = None
            for term, reading, glossary, did, title in entries:
                if did != current:
                    if current is not None:
                        chunks.append('</details>')
                    current = did
                    path = paths.get(did, '')
                    expanded = '' if path in collapsed else ' open'
                    chunks.append(f'<details id="dict-{did}" class="dictionary" data-dictionary-id="{did}" data-dictionary-path="{html.escape(path,quote=True)}"{expanded}><summary><h2>{html.escape(title)}</h2></summary><button type="button" class="dictionary-collapse-rail" title="Collapse dictionary" aria-label="Collapse dictionary"></button>')
                chunks.append('<article class="entry">')
                chunks.append(f'<h3 data-headword="{html.escape(term,quote=True)}">{headword_markup(term)}</h3>')
                if reading:
                    chunks.append(f'<div class="reading">{html.escape(reading)}</div>')
                chunks.append(pitches.get((term, reading), ''))
                prepared = getattr(entries, 'definitions', {})
                try: definition = prepared[glossary] if glossary in prepared else render_definition(glossary)
                except (ValueError, TypeError): definition = None
                if definition is None: definition = 'Unable to display this entry.'
                chunks.append(f'<div class="definition">{definition}</div>')
                chunks.append('</article>')
            chunks.append('</details>')
            output = ''.join(chunks)
        self.bridge.lookup_results.emit(history_pane, output, query)

    def order_background_files(self):
        self.background_files.sort(key=str.casefold)
        if self.settings['background_order'] == 'reverse':
            self.background_files.reverse()
        elif self.settings['background_order'] == 'random':
            random.shuffle(self.background_files)

    def next_background(self):
        if self.settings.get('background_hidden',False):return
        if self.background_files:
            self.background_index = (self.background_index + 1) % len(self.background_files)
            if self.background_index == 0 and self.settings['background_order'] == 'random':
                previous = self.image_edits.source(self.settings['background_image'])
                random.shuffle(self.background_files)
                if len(self.background_files) > 1 and self.background_files[0] == previous:
                    self.background_files[0], self.background_files[1] = self.background_files[1], self.background_files[0]
            path = self.background_files[self.background_index]
            if self.media_catalog.readable(path):
                self.set_background(path)
            else:
                self.background_files.pop(self.background_index)
                self.background_index -= 1
                QTimer.singleShot(0, self.next_background)

    def background_url(self):
        if self.settings.get('background_hidden',False):return ''
        path = Path(self.settings['background_image'])
        if not path.is_file():
            return ''
        return QUrl.fromLocalFile(str(path.resolve())).toString()

    def set_background(self, path):
        path=self.image_edits.resolve(path,'background')
        self.settings['background_image'] = path
        if path:self.settings['background_hidden']=False
        if path and Path(path).is_file():
            self.settings['blur_px']=0
            self.apply_background_blur()
        self.save_preferences()
        self.web.page().runJavaScript('applyPreferences(' + json.dumps(self.settings) + ')')
        self.update_popup_appearance()
        self.web.page().runJavaScript('setPaneBackground(' + json.dumps(self.background_url()) + ')')
        if getattr(self, 'dictionary_manager_open', False) and getattr(self, 'manager_background', None):
            self.manager_background.set_image(
                path, self.settings['background_crossfade'],
                min(self.settings['background_fade_ms'], self.settings['background_seconds'] * 1000))

    def open_settings(self):
        self.hover_worker.cancel()
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        self.hide_native_manager()
        self.web.page().runJavaScript('openAppearanceSettings(' + json.dumps(self.settings) + ')')

    def preview_color(self, scope, value, opacity=None):
        if scope.startswith('entry:') and scope[6:] in ENTRY_COLOR_PARTS:
            if not re.fullmatch(r'#[0-9a-fA-F]{6}',value):return
            self.update_popup_appearance({'entry_color_'+scope[6:]:value, 'entry_override_theme':True})
        elif scope=='avatar':
            self.settings['avatar_background_color']=value
            opacity = (self.settings['avatar_background_opacity'] or 50) if opacity is None else opacity
            self.settings['avatar_background_opacity'] = opacity
            self.avatar.update()
        elif not re.fullmatch(r'#[0-9a-fA-F]{6}', value):return
        elif scope == 'text':
            self.settings['custom_text_color']=value
            self.settings['text_color_mode']='custom'
        elif scope == 'dictionary':
            if self.themes.frame()['key'] == 'main':
                self.settings['panel_color'] = value
            opacity = (self.settings['panel_darkness'] or 50) if opacity is None else opacity
            self.settings['panel_darkness'] = opacity
            if getattr(self, 'manager_background', None):self.update_manager_background_color()
        else:
            self.popup_config.values['background_color'] = value
            self.update_popup_appearance()
        self.web.page().runJavaScript('updateLookupViews("applyColorPreview",'+json.dumps(scope)+','+json.dumps(value)+','+json.dumps(opacity)+')')

    def choose_color(self, scope, displayed=''):
        if scope not in ('dictionary', 'popup','avatar','text') and scope not in {'entry:'+part for part in ENTRY_COLOR_PARTS}:return
        if self.color_dialog:
            if self.color_dialog_scope == scope:
                self.color_dialog.raise_();self.color_dialog.activateWindow();return
            self.color_dialog.reject()
        original_mode=self.settings['text_color_mode']
        original = self.settings['entry_color_'+scope[6:]] if scope.startswith('entry:') else self.settings['custom_text_color'] if scope=='text' else self.settings['avatar_background_color'] if scope=='avatar' else self.settings['panel_color'] if scope == 'dictionary' else self.popup_config.values['background_color']
        frame = self.themes.frame()
        if scope == 'dictionary':
            original = frame['tint'] or original
        opacity_key = {'avatar': 'avatar_background_opacity', 'dictionary': 'panel_darkness'}.get(scope)
        original_opacity = self.settings.get(opacity_key)
        initial = displayed if scope.startswith('entry:') and re.fullmatch(r'#[0-9a-fA-F]{6}', displayed) else original
        dialog = QColorDialog(QColor(initial or '#000000'), self)
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.setWindowTitle(scope[6:].capitalize()+' color' if scope.startswith('entry:') else 'Text color' if scope=='text' else 'Avatar background color' if scope=='avatar' else 'Dictionary background color' if scope == 'dictionary' else 'Popup background color')
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.color_dialog, self.color_dialog_scope = dialog, scope
        preview = QTimer(dialog);preview.setSingleShot(True);preview.setInterval(16)
        preview.timeout.connect(lambda:self.preview_color(scope, dialog.currentColor().name()))
        dialog.currentColorChanged.connect(lambda color:preview.start() if not preview.isActive() else None)
        def finished(result):
            preview.stop()
            value = dialog.currentColor().name() if result == QDialog.DialogCode.Accepted else original
            if not scope.startswith('entry:'):
                self.preview_color(scope, value, original_opacity if result != QDialog.DialogCode.Accepted else None)
            if scope.startswith('entry:'):
                if result == QDialog.DialogCode.Accepted and value != initial:
                    if self.themes.has_entry_palette():
                        self.settings['entry_override_theme'] = True
                    self.update_preference('entry_color_'+scope[6:],value)
                else:
                    self.web.page().runJavaScript('applyPreferences(' + json.dumps(self.settings) + ')')
                    self.update_popup_appearance()
            elif scope=='text':
                self.settings['text_color_mode']=original_mode if result!=QDialog.DialogCode.Accepted else 'custom'
                self.update_preference('custom_text_color',value)
            elif scope == 'dictionary':
                if frame['key'] == 'main':
                    self.update_preference('panel_color', value)
                else:
                    if result == QDialog.DialogCode.Accepted and value != original:
                        try:
                            state = self.themes.change('frame', {'key': frame['key'], 'tint': value})
                            self.bridge.frame_changed.emit(json.dumps(state))
                        except (OSError, ValueError) as error:
                            QMessageBox.warning(self, 'Dictionary background color', str(error))
                    self.update_preference('panel_darkness', self.settings['panel_darkness'])
            elif scope=='avatar':
                self.update_preference('avatar_background_color',value)
            else:
                self.popup_config.update('background_color', value)
                self.web.page().runJavaScript('updateLookupViews("setPopupPreferences",'+json.dumps(self.popup_config.values)+')')
            self.color_dialog = None;self.color_dialog_scope = None
            self.web.page().runJavaScript('updateLookupViews("endColorPreview")')
            self.last_active = None;self.sync_focus()
        dialog.finished.connect(finished)
        self.web.page().runJavaScript('updateLookupViews("beginColorPreview")')
        dialog.show()

    def edit_image(self,path,kind,keep_folder=False):
        if self.image_editor:
            self.image_editor.raise_();self.image_editor.activateWindow();return
        path=self.image_edits.resolve(path,kind)
        current=self.settings['avatar' if kind=='avatar' else 'background_image']
        original,_=source_and_edit(current)
        if str(Path(path).resolve())==str(Path(original).resolve()) and Path(current).is_file():path=current
        try:editor=ImageEditDialog(path,self.settings,kind,self)
        except ValueError as error:
            QMessageBox.information(self,'Edit image',str(error));return
        self.image_editor=editor
        timer=self.avatar_timer if kind=='avatar' else self.background_timer
        was_cycling=timer.isActive();timer.stop()
        try:
            while editor.exec()==QDialog.DialogCode.Accepted:
                try:
                    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                    edited=export_edit(editor.source,editor.specification(),CONFIG_DIR/'edited-images')
                    self.image_edits.remember(editor.source,kind,editor.specification(),edited)
                except (OSError,ValueError) as error:
                    editor.notice.setText(str(error));continue
                finally:QApplication.restoreOverrideCursor()
                ratio=self.settings['splitter_ratio']
                self.settings.update(editor.options())
                self.settings[kind+'_mirror_x']=False;self.settings[kind+'_mirror_y']=False
                if kind=='avatar':self.update_preference('avatar',edited,keep_folder=keep_folder)
                else:
                    if not keep_folder:self.settings['background_folder']=''
                    self.set_background(edited)
                self.avatar.scale_image();self.restore_splitter_ratio(ratio);self.save_preferences()
                self.web.page().runJavaScript('applyPreferences('+json.dumps(self.settings)+')')
                break
        finally:
            folder=self.settings['avatar_folder' if kind=='avatar' else 'background_folder']
            if folder and (was_cycling or keep_folder) and not self.settings.get('avatar_hidden' if kind=='avatar' else 'background_hidden',False):
                timer.start(self.settings['avatar_seconds' if kind=='avatar' else 'background_seconds']*1000)
            self.image_editor=None;editor.deleteLater();self.last_active=None;QTimer.singleShot(0,self.sync_focus)

    def edit_border_image(self, side, choose):
        frame = self.themes.frame()
        if self.image_editor or frame['match'] or side not in ('top','right','bottom','left'):
            return
        images = frame['images']
        path = images.get(side, {}).get('path', '')
        if choose:
            path, _ = QFileDialog.getOpenFileName(self, 'Choose ' + side + ' border image', path,
                                                  'Images (*.png *.gif *.webp *.jpg *.jpeg *.bmp)')
        if not path:
            return
        try:
            editor = ImageEditDialog(path, self.settings, 'border', self)
        except (OSError, ValueError) as error:
            QMessageBox.information(self, 'Edit border image', str(error))
            return
        self.image_editor = editor
        try:
            while editor.exec() == QDialog.DialogCode.Accepted:
                try:
                    path = export_edit(editor.source, editor.specification(), CONFIG_DIR / 'edited-images')
                    # A replacement must drop the stock Book asset ID. Otherwise
                    # reloading the theme would resolve the built-in image again.
                    images[side] = dict(path=path, hidden=False, fit=images.get(side, {}).get('fit','cover'))
                    state = self.themes.change('frame', {'key': frame['key'], 'images': images})
                    self.bridge.frame_changed.emit(json.dumps(state))
                    break
                except (OSError, ValueError) as error:
                    editor.notice.setText(str(error))
        finally:
            self.image_editor = None
            editor.deleteLater()
            self.last_active = None
            QTimer.singleShot(0, self.sync_focus)

    def edit_navbar_icon(self, identifier, action_icons, replace_image=False):
        if self.image_editor:
            self.image_editor.raise_()
            return {}
        directory = CONFIG_DIR / 'navbar-icons'
        previous = self.settings['navbar_layout']
        if identifier:
            icon = previous['icons'].get(identifier)
            if not icon:
                return {}
            path = str(directory / icon['file'])
        else:
            identifier = 'navbar-icon-' + uuid4().hex
            icon = {}
        if replace_image or not icon:
            path, _ = QFileDialog.getOpenFileName(self, 'Choose navbar icon', '',
                'Images (*.png *.webp *.jpg *.jpeg *.gif *.bmp *.avif *.svg)')
            if not path:
                return {}
        try:
            editor = ImageEditDialog(path, {**self.settings, 'navbar-icon_auto_mirror_sides': icon.get('mirror', False)},
                                     'navbar-icon', self)
        except ValueError as error:
            QMessageBox.information(self, 'Edit navbar icon', str(error))
            return {}
        action = QComboBox(editor)
        action.addItem('Image only', '')
        if icon.get('action') == 'command':
            action.addItem('Run command', 'command')
        for key, title in NAVBAR_ACTIONS.items():
            symbol = action_icons.get(key) if isinstance(action_icons, dict) else None
            if not isinstance(symbol, str) or len(symbol) > 4096:
                action.addItem(title, key)
                continue
            pixmap = QPixmap(20, 20)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            if symbol.startswith('<svg'):
                renderer = QSvgRenderer(QByteArray(symbol.replace('currentColor', '#aeb8c6').encode()))
                renderer.render(painter)
            else:
                painter.setPen(QColor('#aeb8c6'))
                painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, symbol)
            painter.end()
            action.addItem(QIcon(pixmap), title, key)
        action.setCurrentIndex(max(0, action.findData(icon.get('action', ''))))
        action.setAccessibleName('Navbar action')
        row = QHBoxLayout()
        row.addWidget(QLabel('Action', editor))
        row.addWidget(action, 1)
        editor.layout().insertLayout(editor.layout().count() - 2, row)
        self.image_editor = editor
        try:
            while editor.exec() == QDialog.DialogCode.Accepted:
                try:
                    directory.mkdir(parents=True, exist_ok=True)
                except OSError:
                    editor.notice.setText('Could not open the navbar icon folder.')
                    continue
                filename = uuid4().hex + '.png'
                target = directory / filename
                image = editor.canvas.image.copy(editor.crop_rect())
                size = QSize(editor.output_width.value(), editor.output_height.value())
                if max(size.width(), size.height()) > 96:
                    size.scale(QSize(96, 96), Qt.AspectRatioMode.KeepAspectRatio)
                size = size.expandedTo(QSize(1, 1))
                image = image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                output = QSaveFile(str(target))
                if not output.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(output, 'PNG') or not output.commit():
                    editor.notice.setText('Could not save the navbar icon.')
                    continue
                layout = copy.deepcopy(previous)
                layout['icons'][identifier] = {'file': filename, 'action': action.currentData(),
                                               'mirror': editor.auto_sides.isChecked(), 'flipped': icon.get('flipped', False)}
                layout['icons'][identifier].update(highlight_settings(icon))
                if icon.get('direction') == 'right':
                    layout['icons'][identifier]['direction'] = 'right'
                self.settings['navbar_layout'] = navbar_layout(layout)
                try:
                    self.save_preferences()
                except OSError:
                    self.settings['navbar_layout'] = previous
                    target.unlink(missing_ok=True)
                    editor.notice.setText('Could not save the navbar layout.')
                    continue
                if icon:
                    (directory / icon['file']).unlink(missing_ok=True)
                return self.settings['navbar_layout']
        finally:
            self.image_editor = None
            editor.deleteLater()
            self.last_active = None
            QTimer.singleShot(0, self.sync_focus)
        return {}

    def apply_preset_values(self,values):
        values=dict(values)
        for key in ('avatar','background_image'):
            if values.get(key) and not Path(values[key]).is_file():values.pop(key)
        for key in ('avatar_folder','background_folder'):
            if values.get(key) and not Path(values[key]).is_dir():values.pop(key)
        self.settings.update(values)
        order_key='entry_order_vertical' if self.settings['vertical_entries'] else 'entry_order_horizontal'
        if 'entry_order' in values and not any(key in values for key in ('entry_order_horizontal','entry_order_vertical')):
            self.settings[order_key]=normalize_entry_order(values['entry_order'])
        self.settings['entry_order']=list(self.settings[order_key])
        if any(key.startswith('avatar') for key in values):
            self.avatar_timer.stop()
            if not self.settings['avatar_hidden'] and self.settings['avatar'] and Path(self.settings['avatar']).is_file():self.avatar.set_image(self.settings['avatar'])
            else:self.avatar.clear_image()
            self.avatar.setVisible(self.settings['avatar_enabled']);self.avatar.scale_image();self.configure_avatar_rotation()
            self.apply_side();self.restore_splitter_ratio()
        if any(key.startswith(('background','dictionary_','panel_')) for key in values):
            self.background_timer.stop()
            self.background_files=self.media_catalog.files(self.settings['background_folder']) if self.settings['background_folder'] else []
            self.order_background_files();self.background_index=-1
            if self.background_files and not self.settings['background_hidden']:self.background_timer.start(self.settings['background_seconds']*1000)
            self.web.page().runJavaScript('setPaneBackground('+json.dumps(self.background_url())+')')
            if getattr(self,'dictionary_manager_open',False) and getattr(self,'manager_background',None):
                self.manager_background.set_image('' if self.settings['background_hidden'] else self.settings['background_image'],self.settings['background_crossfade'],min(self.settings['background_fade_ms'],self.settings['background_seconds']*1000))
                self.update_manager_background_color()
        self.apply_background_blur();self.update_avatar_fade()

    def configure_avatar_rotation(self):
        self.avatar_timer.stop()
        folder = self.settings['avatar_folder']
        self.avatar_files = []
        if folder and Path(folder).is_dir():
            self.avatar_files = self.media_catalog.files(folder)
        if self.settings['avatar_order'] == 'reverse':
            self.avatar_files.reverse()
        elif self.settings['avatar_order'] == 'random':
            random.shuffle(self.avatar_files)
        self.avatar_index = -1
        if self.avatar_files and self.settings['avatar_enabled'] and not self.settings['avatar_hidden']:
            current=self.image_edits.source(self.settings['avatar'])
            self.avatar_index=next((index for index,path in enumerate(self.avatar_files)
                                    if str(Path(path).resolve())==current),-1)
            if self.avatar_index<0:self.next_avatar()
            else:
                self.settings['avatar']=self.image_edits.resolve(self.avatar_files[self.avatar_index],'avatar')
                self.avatar.set_image(self.settings['avatar'])
            self.avatar_timer.start(self.settings['avatar_seconds'] * 1000)

    def next_avatar(self):
        if not self.settings['avatar_enabled'] or self.settings.get('avatar_hidden',False) or not self.avatar_files:
            return
        self.avatar_index = (self.avatar_index + 1) % len(self.avatar_files)
        if self.avatar_index == 0 and self.settings['avatar_order'] == 'random':
            previous = self.image_edits.source(self.settings['avatar'])
            random.shuffle(self.avatar_files)
            if len(self.avatar_files) > 1 and self.avatar_files[0] == previous:
                self.avatar_files[0], self.avatar_files[1] = self.avatar_files[1], self.avatar_files[0]
        path = self.avatar_files[self.avatar_index]
        if not self.media_catalog.readable(path):
            self.avatar_files.pop(self.avatar_index)
            self.avatar_index -= 1
            QTimer.singleShot(0, self.next_avatar)
            return
        self.settings['avatar'] = self.image_edits.resolve(path,'avatar')
        self.avatar.set_image(self.settings['avatar'])
        self.avatar.update()

    def navbar_commands(self):
        try:
            commands = json.loads((CONFIG_DIR / 'navbar-commands.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return commands if isinstance(commands, dict) else {}

    def configure_navbar_command(self, identifier):
        layout = self.settings['navbar_layout']
        if identifier not in layout['icons'] and not (identifier.startswith('navbar-label-') and identifier in layout['labels']):
            return False
        commands = self.navbar_commands()
        previous = commands.get(identifier, '')
        command, accepted = QInputDialog.getMultiLineText(self, 'Navbar command', 'Shell command',
                                                          previous if isinstance(previous, str) else '')
        if not accepted or not command.strip():
            return False
        commands[identifier] = command.strip()
        output = QSaveFile(str(CONFIG_DIR / 'navbar-commands.json'))
        data = json.dumps(commands, ensure_ascii=False).encode()
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(data) != len(data) or not output.commit():
            QMessageBox.warning(self, 'Navbar command', 'Could not save the command.')
            return False
        return True

    def run_navbar_command(self, identifier):
        layout = self.settings['navbar_layout']
        icon = layout['icons'].get(identifier) or layout['designs'].get(identifier)
        if not icon or icon.get('action') != 'command':
            return
        command = self.navbar_commands().get(identifier)
        if not isinstance(command, str) or not command.strip():
            return
        shell = os.environ.get('COMSPEC', 'cmd.exe') if os.name == 'nt' else '/bin/sh'
        arguments = ['/d', '/c', command] if os.name == 'nt' else ['-c', command]
        # A bare interactive shell has no input in a detached desktop process.
        # Keep scripts and commands with arguments on the original /bin/sh path.
        if os.name == 'posix' and re.fullmatch(r'(?:/(?:usr/)?bin/)?(?:bash|sh|zsh|fish|dash|ksh)', command):
            program = shutil.which(command)
            if not program:
                QMessageBox.warning(self, 'Navbar command', 'The selected shell is not installed.')
                return
            for terminal, option in [('xdg-terminal-exec', '--'), ('x-terminal-emulator', '-e'),
                                     ('konsole', '-e'), ('gnome-terminal', '--'), ('xfce4-terminal', '-x'),
                                     ('kitty', ''), ('alacritty', '-e'), ('foot', ''), ('xterm', '-e')]:
                executable = shutil.which(terminal)
                if executable and QProcess.startDetached(executable, [option, program] if option else [program], str(Path.home()))[0]:
                    return
            QMessageBox.warning(self, 'Navbar command', 'Could not open a terminal. Enter a terminal command such as konsole -e bash.')
            return
        started, _ = QProcess.startDetached(shell, arguments, str(Path.home()))
        if not started:
            QMessageBox.warning(self, 'Navbar command', 'Could not start the shell.')

    def update_preference(self, key, value,keep_folder=False):
        if key == 'navbar_layout':
            previous = self.settings[key]['icons']
            self.settings[key] = navbar_layout(value)
            if isinstance(value, dict) and 'color_history' in value:
                self.settings['navbar_color_history'] = navbar_color_history(value['color_history'])
            self.save_preferences()
            self.update_popup_appearance()
            for identifier in previous.keys() - self.settings[key]['icons'].keys():
                (CONFIG_DIR / 'navbar-icons' / previous[identifier]['file']).unlink(missing_ok=True)
            return
        allowed = {'avatar_crossfade', 'avatar_fade_ms', 'background_crossfade', 'background_fade_ms', 'background_order', 'background_seconds', 'avatar_folder', 'avatar_seconds', 'avatar_order', 'avatar', 'avatar_vertical_position', 'avatar_right', 'search_as_you_type', 'navbar_auto_hide', 'lookup_split', 'lookup_ratio', 'avatar_enabled', 'avatar_hidden', 'background_hidden', 'font_headword', 'font_reading', 'font_definition', 'font_example', 'font_frequency', 'font_pitch',
            'blur_px', 'avatar_blur', 'panel_darkness', 'panel_color', 'text_color_mode', 'avatar_background_opacity',
            'auto_fade', 'fade_avatar', 'fade_delay_ms',
            'fade_in_ms', 'fade_out_ms','avatar_reveal_hover','avatar_reveal_click'}
        if key == 'avatar_reveal_click' and value not in ('off','click','double'):return
        if key == 'avatar_reveal_hover':value=bool(value)
        allowed.update(('font_family','lookup_grid','lookup_pane_views','lookup_pane_groups','lookup_slot_views','lookup_column_weights','lookup_row_weights'))
        allowed.update(('avatar_fill_pane','avatar_auto_mirror_sides','avatar_auto_mirror_vertical','background_auto_mirror_sides','background_auto_mirror_vertical'))
        allowed.add('entry_override_theme')
        allowed.update('entry_'+kind+'_'+part for kind in ('color','override') for part in ENTRY_COLOR_PARTS)
        if key.startswith('entry_color_') and not re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)):return
        if key.startswith('entry_override_'):value=bool(value)
        allowed.update(('avatar_offset_x','avatar_offset_y'))
        if key in ('avatar_offset_x','avatar_offset_y'):value=max(-100,min(100,int(value)));self.avatar.scale_image()
        allowed.update(('entry_position_horizontal','entry_position_vertical'))
        if key in ('entry_position_horizontal','entry_position_vertical'):value=max(0,min(100,float(value)))
        allowed.add('entry_column_characters')
        if key=='entry_column_characters':value=max(4,min(80,int(value)))
        allowed.add('vertical_entries')
        if key=='vertical_entries':
            value=bool(value);self.settings['entry_order']=list(self.settings['entry_order_vertical' if value else 'entry_order_horizontal'])
        allowed.add('entry_order')
        if key=='entry_order' and (not isinstance(value,list) or len(value)!=6 or not all(isinstance(part,str) for part in value) or set(value)!={'headword','reading','frequency','pitch','definition','example'}):return
        if key=='entry_order':self.settings['entry_order_vertical' if self.settings['vertical_entries'] else 'entry_order_horizontal']=list(value)
        allowed.add('custom_text_color')
        if key=='custom_text_color' and not re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)):return
        allowed.update(('dictionary_image_blur','dictionary_image_opacity','avatar_image_opacity','avatar_image_blur','avatar_background_color','avatar_corner_radius','dictionary_corner_radius','avatar_corner_mode','dictionary_corner_mode'))
        allowed.add('background_hidden')
        allowed.update('background_show_'+pane for pane in ('dictionary','popup','stats','translation','settings'))
        if key not in allowed:
            return
        if key in ('dictionary_image_blur','avatar_image_blur'):value=max(0,min(40,int(value)))
        if key in ('dictionary_image_opacity','avatar_image_opacity'):value=max(0,min(100,int(value)))
        if key in ('avatar_corner_radius','dictionary_corner_radius'):value=max(0,min(120,int(value)))
        if key in ('avatar_corner_mode','dictionary_corner_mode') and value not in ('all','top','bottom','left','right','sides','none') and not re.fullmatch(r'corners:[01]{4}',str(value)):return
        if key=='avatar_background_color' and not re.fullmatch(r'(?:#[0-9a-fA-F]{6})?',str(value)):return
        if key == 'text_color_mode' and value not in ('automatic','black','white','custom'):return
        if key == 'lookup_grid':
            grid = value.get('grid') if isinstance(value, dict) else value
            if not valid_grid(grid):
                return
            if isinstance(value, dict):
                self.settings['lookup_pane_views'] = pane_views(value.get('views'), grid)
                if 'groups' in value:
                    self.settings['lookup_pane_groups'] = pane_groups(value['groups'], grid)
                if 'columns' in value:
                    self.settings['lookup_column_weights'] = weights(value['columns'], len(grid[0]))
                if 'rows' in value:
                    self.settings['lookup_row_weights'] = weights(value['rows'], len(grid))
            value = grid
        if key == 'lookup_pane_groups':
            self.settings[key] = pane_groups(value, self.settings['lookup_grid'])
            self.update_dictionary_availability()
            self.save_preferences()
            return
        if key == 'lookup_pane_views':
            value = pane_views(value, self.settings['lookup_grid'])
            self.settings[key] = value
            self.save_preferences()
            return
        if key == 'lookup_slot_views':
            views = slot_views(value.get('views')) if isinstance(value, dict) and 'views' in value else slot_views(value)
            sizes = value.get('sizes') if isinstance(value, dict) and 'views' in value else self.settings['lookup_slot_sizes']
            self.settings[key] = views
            self.settings['lookup_slot_sizes'] = slot_sizes(sizes, views)
            if isinstance(value, dict) and 'queries' in value:
                self.settings['lookup_slot_queries'] = slot_queries(value['queries'])
            self.save_preferences()
            return
        if key == 'font_family' and (not isinstance(value, str) or value not in {
                '', *(family for group in font_choices() for family in group['families'])}):
            return
        if key in ('avatar_fade_ms', 'background_fade_ms'):
            value = max(0, min(10000, int(value)))
            self.settings[key.replace('_fade_ms','_crossfade')] = value > 0
        if key in {'avatar_seconds', 'background_seconds'}:
            value = max(1, min(86400, int(value)))
        if key in {'avatar_order', 'background_order'} and value not in ('default', 'reverse', 'random'):
            return
        if key == 'panel_color' and not re.fullmatch(r'#[0-9a-fA-F]{6}',str(value)):
            return
        if key == 'avatar_folder' and value:
            folder = Path(value)
            if not self.media_catalog.files(folder):
                QMessageBox.information(self, 'No images', 'Choose a folder containing supported images or GIFs.')
                return
        if key == 'avatar':
            value=self.image_edits.resolve(value,'avatar')
            if not Path(value).is_file() or QPixmap(value).isNull():
                return
            self.settings['avatar_hidden']=False
            self.avatar.set_image(value)
            if not keep_folder:
                self.settings['avatar_folder'] = ''
                self.avatar_timer.stop()
        if key=='avatar_folder' and value:self.settings['avatar_hidden']=False
        self.settings[key] = value
        if key in ('avatar_fill_pane','avatar_image_blur','avatar_image_opacity'):self.avatar.scale_image()
        if key in ('dictionary_image_blur','dictionary_image_opacity','dictionary_corner_radius','dictionary_corner_mode') and getattr(self,'manager_background',None):self.update_manager_background_color()
        if key == 'lookup_grid':
            self.settings.update(layout_settings(self.settings))
            active = {cell for row in value for cell in row}
            for pid in list(self.extra_workers):
                if pid not in active:
                    worker=self.extra_workers.pop(pid);worker.shutdown();worker.deleteLater();self.extra_queries.pop(pid,None)
            if 1 not in active:self.secondary_worker.cancel()
        if key == 'lookup_split':
            self.settings['lookup_grid'] = [[0,1]] if value else [[0]]
            layout = layout_settings(self.settings)
            self.settings.update(layout)
            if not value:self.cancel_additional_lookups()
            self.update_dictionary_availability()
            self.web.page().runJavaScript('Object.assign(motion,' + json.dumps(layout) + ');applyLookupLayout()')
        if key in ('lookup_column_weights','lookup_row_weights'):
            count=len(self.settings['lookup_grid'][0]) if key=='lookup_column_weights' else len(self.settings['lookup_grid'])
            self.settings[key]=weights(value,count)
        if key in ('lookup_grid','lookup_column_weights','lookup_row_weights'):
            if key == 'lookup_grid':
                self.update_dictionary_availability()
            self.save_preferences()
            return
        if key=='avatar_hidden' or (key=='avatar_folder' and not value):
            hidden=bool(value) if key=='avatar_hidden' else True
            self.settings['avatar_hidden']=hidden
            if hidden:self.avatar_timer.stop();self.avatar.clear_image()
            else:
                self.avatar.set_image(self.settings['avatar'])
                if self.settings['avatar_enabled'] and self.settings['avatar_folder'] and self.avatar_files:
                    try:self.avatar_index=self.avatar_files.index(self.image_edits.source(self.settings['avatar']))
                    except ValueError:self.avatar_index=-1
                    self.avatar_timer.start(self.settings['avatar_seconds']*1000)

        if key == 'auto_fade' and not value and not self.panel_hidden_by_avatar:
            self.update_panel_input_mask(True)
        if key=='avatar_enabled':
            if not value:
                self.avatar_timer.stop()
            elif not self.settings['avatar_hidden']:
                if self.settings['avatar_folder'] and self.avatar_files and self.avatar_index < 0:
                    self.next_avatar()
                if self.avatar.original.isNull() and not self.avatar.movie:
                    self.avatar.set_image(self.settings['avatar'])
                if self.settings['avatar_folder'] and self.avatar_files:
                    self.avatar_timer.start(self.settings['avatar_seconds'] * 1000)
            self.animate_side_pane(bool(value))
            if not value:self._panel_input_masked=False;self.windowHandle().setMask(QRegion()) if self.windowHandle() else None
            self.update_avatar_fade()
            self.save_preferences()
            self.web.page().runJavaScript(f'motion.avatar_enabled={json.dumps(bool(value))};updateSidePaneButton()')
            return
        if key.startswith('font_') and key != 'font_family':value=max(8,min(72,int(value)));self.settings[key]=value
        if key == 'lookup_ratio':value=max(.15,min(.85,float(value)));self.settings[key]=value
        if key == 'lookup_split' and not value:self.cancel_additional_lookups()
        if key in ('avatar_crossfade', 'avatar_fade_ms') and not value:
            self.avatar.finish_avatar_transition()
        if key in ('background_crossfade', 'background_fade_ms') and not value and getattr(self, 'manager_background', None):
            self.manager_background.finish_transition()
        if key in ('panel_darkness','panel_color') and getattr(self,'manager_background',None):
            self.update_manager_background_color()
        if key == 'background_hidden':
            if value:self.background_timer.stop()
            elif self.background_files:self.background_timer.start(self.settings['background_seconds']*1000)
            if getattr(self,'dictionary_manager_open',False) and getattr(self,'manager_background',None):self.manager_background.set_image('' if value else self.settings['background_image'])
        if key == 'background_order':
            self.order_background_files()
            self.background_index = -1
            self.next_background()
        if key == 'background_seconds' and self.settings['background_folder'] and not self.settings.get('background_hidden',False):
            self.background_timer.start(value * 1000)
        if key in {'avatar_folder', 'avatar_order'}:
            self.configure_avatar_rotation()
        elif key == 'avatar_seconds' and self.avatar_files and self.settings['avatar_enabled'] and not self.settings['avatar_hidden']:
            self.avatar_timer.start(value * 1000)
        self.avatar.update()
        if key in {'avatar_right', 'avatar_vertical_position'}:
            self.apply_side()
        if key in {'avatar_enabled','avatar_hidden'}:
            self.sync_facing_page()
        self.update_avatar_fade()
        self.apply_background_blur()
        self.save_preferences()
        self.web.page().runJavaScript('applyPreferences(' + json.dumps(self.settings) + ')')
        self.update_popup_appearance()

    def choose_avatar(self, field, parent):
        path, _ = QFileDialog.getOpenFileName(parent, 'Choose avatar image', field.text(),
                                              'Images (*.png *.gif *.webp *.jpg *.jpeg)')
        if path:
            field.setText(path)

    def fade_dictionary_overlay(self, visible):
        overlay = getattr(self, 'dictionary_overlay', None)
        if overlay and getattr(self, 'dictionary_manager_open', False):
            if visible:
                overlay.show()
            self.dictionary_fade.stop()
            self.dictionary_fade.setStartValue(self.dictionary_opacity.opacity())
            self.dictionary_fade.setEndValue(1.0 if visible else 0.0)
            self.dictionary_fade.setDuration(self.settings['fade_in_ms' if visible else 'fade_out_ms'])
            self.dictionary_fade.start()
            overlay.raise_()
            self.update_resize_edges()

    def finish_dictionary_fade(self):
        if not self.panel_visible and getattr(self, 'dictionary_overlay', None):
            self.dictionary_overlay.hide()

    def position_dictionary_overlay(self):
        overlay = getattr(self, 'dictionary_overlay', None)
        if overlay:
            origin = self.web.mapTo(self, QPoint(0, 0))
            overlay.setGeometry(QRect(origin, self.web.size()))
            if getattr(self, 'manager_background', None):
                self.manager_background.setGeometry(overlay.rect())
                self.manager_background.lower()
            overlay.raise_()
            self.update_resize_edges()

    def watch_paste_target(self, _previous, widget):
        # WebEngine sends paste to a render widget, which can be replaced on
        # reload. Include the embedded card surface, but leave other apps and
        # native dialogs alone.
        if (widget is not None and isinstance(widget.parentWidget(), DictionaryView)
                and self.web.isAncestorOf(widget)):
            widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if (watched is getattr(self, 'avatar', None) and event.type() in
                (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.TabletPress)
                and (not self.last_active or self._activation_timer.isActive())):
            self._avatar_activation_until = monotonic() + .25
        if (event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and isinstance(event, QKeyEvent)
                and (event.matches(QKeySequence.StandardKey.Paste)
                     or event.key() == Qt.Key.Key_V and event.modifiers() == Qt.KeyboardModifier.MetaModifier)
                and (watched in (self.avatar, self.web) or self.web.isAncestorOf(watched))):
            # Chromium can dispatch its own paste during ShortcutOverride,
            # before the native KeyPress. Claim only image pastes here.
            if event.type() == QEvent.Type.ShortcutOverride:
                mime = QApplication.clipboard().mimeData()
                if mime and self.mime_may_contain_image(mime):
                    event.accept()
                    return True
            elif self.paste_image():
                event.accept()
                return True
        if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            archives = [Path(url.toLocalFile()) for url in event.mimeData().urls()
                        if url.isLocalFile() and url.toLocalFile().lower().endswith('.zip')]
            if archives and event.possibleActions() & Qt.DropAction.CopyAction:
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
                if event.type() == QEvent.Type.Drop:
                    self.open_manager()
                    self.manager.import_paths(list(dict.fromkeys(archives)))
                return True
        if watched in (getattr(self, 'avatar', None), getattr(self, 'web', None)):
            if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if self.mime_may_contain_image(event.mimeData()):
                    event.acceptProposedAction()
                    return True
            elif event.type() == QEvent.Type.Drop:
                image_bytes = self.image_bytes_from_mime(event.mimeData())
                if image_bytes:
                    event.acceptProposedAction()
                    self.start_image_ocr(image_bytes)
                    return True
        popup=getattr(self,'hover_popup',None)
        if event.type()==QEvent.Type.MouseButtonPress and popup and popup.isVisible():
            if not popup.geometry().contains(event.globalPosition().toPoint()):
                self.hide_hover_popup(reset_scan=False)
        if popup is not None and watched is popup:
            if event.type() == QEvent.Type.Close:
                # Use the same dismissal as the popup's X. QWebEngineView.closeEvent
                # discards the page and may release GL textures after its surface closes.
                self.hide_hover_popup(reset_scan=False)
                event.accept()
                return True
            if event.type()==QEvent.Type.Enter:self.hover_close_timer.stop()
            elif event.type()==QEvent.Type.Leave:self.hover_close_timer.stop()
        if (watched is getattr(self, 'web', None) and getattr(self, 'page_loaded', False)
                and event.type() in (QEvent.Type.Enter, QEvent.Type.Leave)):
            # The HTML panel ignores pointer events as soon as a fade begins.
            # A native re-entry still counts even with avatar hover disabled.
            inside = event.type() == QEvent.Type.Enter
            if not inside:
                self._last_pane_leave = monotonic()
            self.web.page().runJavaScript(f'mainPaneHover({json.dumps(inside)})')
        if watched is getattr(self, 'dictionary_overlay', None):
            if event.type() == QEvent.Type.Enter:
                self.web.page().runJavaScript('dictionaryHover(true)')
            elif event.type() in (QEvent.Type.Leave, QEvent.Type.Hide):
                self.web.page().runJavaScript('dictionaryHover(false)')
        if watched in (self,getattr(self,'web',None)) and event.type()==QEvent.Type.Enter and getattr(self,'page_loaded',False):
            if not self.settings.get('avatar_enabled',True) and self.settings.get('auto_fade',True):
                position=event.globalPosition().toPoint() if hasattr(event,'globalPosition') else None
                local=self.mapFromGlobal(position) if position is not None else QPoint(-1,-1)
                if local.x()>=self.width()-4:self.web.page().runJavaScript('showPanel()')
            elif self.settings.get('avatar_hidden',False):self.web.page().runJavaScript('showPanel()')
        if watched is getattr(self, 'web', None) and event.type() == QEvent.Type.Resize:
            overlay = getattr(self, 'dictionary_overlay', None)
            if overlay:
                self.position_dictionary_overlay()
        return super().eventFilter(watched, event)

    def hide_native_manager(self):
        if getattr(self, 'dictionary_overlay', None):
            self.dictionary_manager_open = False
            self.dictionary_overlay.hide()
            self.manager_background.set_image('')
            self.web.show()
            self.web.page().runJavaScript("document.querySelector('.panel').classList.remove('dictionary-manager-open')")

    def close_dictionary_manager(self):
        self.hide_native_manager()
        if self.query:
            self.lookup_worker.submit(self.query)
        self.web.page().runJavaScript("showPanel(); animatePaneContent()")

    def update_manager_background_color(self):
        if not getattr(self,'manager_background',None):return
        color=QColor(self.settings['panel_color'])
        self.manager_background.tint=color
        self.manager_background.darkness=self.settings['panel_darkness']
        self.manager_background.mirror_x=self.settings.get('background_mirror_x',False)
        self.manager_background.mirror_y=self.settings.get('background_mirror_y',False)
        self.manager_background.image_blur=self.settings.get('dictionary_image_blur',0)
        self.manager_background.image_opacity=self.settings.get('dictionary_image_opacity',100)
        self.manager_background.corner_radius=self.settings.get('dictionary_corner_radius',23)
        self.manager_background.corner_mode=self.settings.get('dictionary_corner_mode','all')
        self.manager_background.update()
        css=re.sub(r'QWidget#dictionaryOverlay\s*\{\s*background-color:[^}]*\}', '',self.dictionary_overlay.styleSheet())
        alpha=round(self.settings['panel_darkness']*2.55)
        self.dictionary_overlay.setStyleSheet(css+f'\nQWidget#dictionaryOverlay {{ background-color: rgba({color.red()},{color.green()},{color.blue()},{alpha}); border-radius: 23px; }}')

    def dictionary_payload(self):
        return json.dumps(self.dictionary_catalog(),ensure_ascii=False)

    def dictionary_catalog(self):
        dictionaries=metadata_sources(self.db)
        states={did:(bool(enabled),count) for did,enabled,count in self.db.execute('SELECT id,enabled,count FROM dictionaries')}
        for row in dictionaries:row.update(enabled=states[row['id']][0],count=states[row['id']][1])
        return dictionaries

    def dictionary_settings_view(self):
        catalog = self.dictionary_catalog()
        current = dictionary_snapshot(catalog, self.popup_config.values)
        return [self.popup_config.values, catalog, self.manager.statusBar().currentMessage(),
                self.dictionary_groups.summary(current)]

    def publish_dictionary_group_state(self, error=''):
        current = self.update_dictionary_availability()
        state = self.dictionary_groups.summary(current)
        self.web.page().runJavaScript('updateLookupViews("updateDictionaryGroupControls",'
                                      +json.dumps(state)+','+json.dumps(error)+')')

    def update_dictionary_availability(self):
        # Snapshot the chosen sources once per settings change. Search workers never
        # write a pane's selection to the shared dictionary catalog.
        catalog = self.dictionary_catalog()
        current = dictionary_snapshot(catalog, self.popup_config.values)
        data = self.dictionary_groups.load()
        saved = data['groups']
        active = {pid for row in self.settings['lookup_grid'] for pid in row if pid is not None and pid >= 0}
        # Every split pane owns the displayed preset, including the initial one.
        # Changing the preset being edited must not silently switch a different pane.
        previous = self.settings['lookup_pane_groups']
        groups = {}
        if len(active) > 1:
            for pid in active:
                name = previous.get(str(pid))
                groups[str(pid)] = name if name in saved else data['selected']
        self.settings['lookup_pane_groups'] = groups
        # Only panes showing the active preset follow its unsaved edits.
        presets = {name: lookup_sources(current if name == data['selected'] else resolve_group(saved[name], current),
                                        catalog) for name in set(groups.values())}
        self.pane_presets = {int(pid): presets[name] for pid, name in groups.items()}
        workers = {0: self.lookup_worker, 1: self.secondary_worker, **self.extra_workers}
        for pid, worker in workers.items():
            selection = self.pane_presets.get(pid)
            if worker.preset != selection:
                worker.preset = selection
                if pid in active and getattr(worker, 'query', ''):
                    worker.submit(worker.query)
        state = dict(names=list(saved), selected=data['selected'],
                     dirty=resolve_group(saved[data['selected']], current) != current,
                     groups=groups, empty=not lookup_sources(current, catalog)[0],
                     emptyGroups=[name for name, (ids, _) in presets.items() if not ids])
        self.web.page().runJavaScript('updateLookupPresets(' + json.dumps(state) + ')')
        return current

    def refresh_dictionary_settings(self,*_):
        if self.page_loaded:
            self.update_dictionary_availability()
            args = ','.join(json.dumps(value) for value in self.dictionary_settings_view())
            self.web.page().runJavaScript('updateLookupViews("updateDictionarySettings",'+args+')')

    def ensure_dictionary_manager(self):
        if self.manager is None:
            self.manager=DictionaryManager()
        if not getattr(self,'manager_web_connected',False):
            self.manager.statusBar().messageChanged.connect(self.refresh_dictionary_settings)
            self.manager.import_finished.connect(self.dictionary_import_finished)
            self.manager_web_connected=True

    def dictionary_import_finished(self):
        if self.popup_config.include_new_dictionaries(self.scanner_dictionaries()):
            try:
                self.popup_config.save()
            except OSError as error:
                self.manager.statusBar().showMessage(f'Could not save popup settings. {error}')
            self.web.page().runJavaScript('updateLookupViews("setPopupPreferences",'
                                          +json.dumps(self.popup_config.values)+')')
        self.refresh_dictionary_searches()

    def dictionary_downloads(self):
        self.ensure_dictionary_manager()
        if not hasattr(self, 'downloads'):
            from dictionary_downloads import DownloadManager
            path = self.manager.db.execute('PRAGMA database_list').fetchone()[2]
            self.downloads = DownloadManager(self.manager, Path(path).parent / 'downloads')
            self.downloads.changed.connect(lambda: self.web.page().runJavaScript(
                'updateLookupViews("updateDownloadDialog")'))
        return self.downloads

    def collection_import(self):
        self.ensure_dictionary_manager()
        if not hasattr(self, 'collection_loader'):
            from collection_import import CollectionImport
            path = self.manager.db.execute('PRAGMA database_list').fetchone()[2]
            self.collection_loader = CollectionImport(self.manager, Path(path).parent / 'yomitan-collections')
            self.collection_loader.changed.connect(lambda: self.web.page().runJavaScript(
                'updateLookupViews("updateCollectionDialog")'))
        return self.collection_loader

    def open_manager(self):
        self.hover_worker.cancel();self.lookup_worker.cancel()
        self.ensure_dictionary_manager()
        if getattr(self,'dictionary_overlay',None):self.close_dictionary_manager()
        args = ','.join(json.dumps(value) for value in self.dictionary_settings_view())
        self.web.page().runJavaScript('showDictionarySettings('+args+')')

    def dictionary_action(self,action,data):
        if action=='add':
            paths,_=QFileDialog.getOpenFileNames(self,'Add dictionaries','','ZIP archives (*.zip)')
            self.manager.import_paths([Path(path) for path in paths]);return
        if self.manager.import_thread is not None and self.manager.import_thread.isRunning():return
        if action in ('group_select', 'group_save', 'group_overwrite', 'group_rename', 'group_remove'):
            snapshot = dictionary_snapshot(self.dictionary_catalog(), self.popup_config.values)
            try:
                if action == 'group_select':
                    self.dictionary_groups.apply(data, snapshot, self.popup_config)
                elif action in ('group_rename', 'group_remove'):
                    if action == 'group_rename':
                        if not isinstance(data, dict):
                            raise ValueError('Enter a preset name.')
                        previous = data.get('previous')
                        replacement = self.dictionary_groups.rename(previous, data.get('name'))
                    else:
                        previous = data
                        replacement = self.dictionary_groups.remove(previous, snapshot, self.popup_config)
                    for pid, name in self.settings['lookup_pane_groups'].items():
                        if name == previous:
                            self.settings['lookup_pane_groups'][pid] = replacement
                    self.save_preferences()
                    if action == 'group_rename':
                        self.publish_dictionary_group_state()
                        return
                else:
                    self.dictionary_groups.save(data, snapshot, overwrite=action=='group_overwrite')
                    self.publish_dictionary_group_state()
                    return
            except (OSError, ValueError, sqlite3.Error) as error:
                self.publish_dictionary_group_state(str(error))
                return
            self.web.page().runJavaScript('updateLookupViews("setPopupPreferences",'+json.dumps(self.popup_config.values)+')')
        elif action=='toggle':
            with self.db:
                self.db.execute('UPDATE dictionaries SET enabled=? WHERE id=?',(int(bool(data['enabled'])),int(data['id'])))
        elif action=='all':
            kind, enabled = (data.get('kind'), data.get('enabled')) if isinstance(data, dict) else ('terms', data)
            if kind not in ('terms', 'kanji', 'kanji_frequency') or not isinstance(enabled, bool):
                return
            ids = [(int(enabled), row['id']) for row in self.dictionary_catalog() if row[kind]]
            with self.db:
                self.db.executemany('UPDATE dictionaries SET enabled=? WHERE id=?', ids)
        elif action=='order':
            with self.db:
                self.db.executemany('UPDATE dictionaries SET sort_order=? WHERE id=?',[(i,int(did)) for i,did in enumerate(data)])
        elif action=='remove':
            row=self.db.execute('SELECT title FROM dictionaries WHERE id=?',(int(data),)).fetchone()
            if not row:return
            if QMessageBox.question(self,'Remove dictionary','Remove '+row[0]+'?\nThe ZIP file will be kept.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            with self.db:
                for table in ('entries','term_metadata','kanji_entries','kanji_metadata','dictionary_tags','dictionaries'):
                    self.db.execute('DELETE FROM '+table+' WHERE '+('id' if table=='dictionaries' else 'dictionary_id')+'=?',(int(data),))
        self.manager.refresh_dictionaries()
        self.refresh_dictionary_settings()
        self.refresh_dictionary_searches()

    def refresh_dictionary_searches(self):
        if self.query:self.lookup_worker.submit(self.query)
        if self.secondary_query and self.settings['lookup_split']:self.secondary_worker.submit(self.secondary_query)
        self.refresh_extra_lookups()

    def open_native_manager(self):
        self.hover_worker.cancel()
        self.lookup_worker.cancel()
        self.cancel_additional_lookups()
        self.web.page().runJavaScript('clearTimeout(timer); closeSettings(); showPanel()')
        if self.manager is None:
            self.manager = DictionaryManager()
        if not getattr(self,'dictionary_overlay',None):
            # Keep the existing import worker and database owner alive without showing its window.
            self.dictionary_overlay = QWidget(self)
            self.dictionary_overlay.installEventFilter(self)
            self.dictionary_overlay.setObjectName('dictionaryOverlay')
            self.dictionary_opacity = QGraphicsOpacityEffect(self.dictionary_overlay)
            self.dictionary_opacity.setOpacity(1.0)
            self.dictionary_overlay.setGraphicsEffect(self.dictionary_opacity)
            self.dictionary_fade = QPropertyAnimation(self.dictionary_opacity, b'opacity', self)
            self.dictionary_fade.finished.connect(self.finish_dictionary_fade)

            self.dictionary_overlay.setAutoFillBackground(False)
            self.dictionary_overlay.setStyleSheet("""
                QWidget#dictionaryOverlay { background: transparent; color: #eee; }
                QWidget { background: transparent; color: #eee; font-size: 13px; }
                QListWidget { background: rgba(13,18,20,170); border: 1px solid rgba(255,255,255,28); border-radius: 14px; padding: 5px; outline: none; }
                QListWidget::item { border-radius: 8px; }
                QListWidget::item:selected { background: rgba(102,160,193,60); }
                QListWidget::item:hover { background: rgba(255,255,255,14); }
                QListWidget::indicator { width: 17px; height: 17px; border: 1px solid #627781; border-radius: 4px; background: #172126; }
                QListWidget::indicator:checked { background: #457d98; border-color: #70b5d4; image: url("CHECK_ICON"); }
                QLabel#dictionaryHint, QLabel#dictionaryStatus { color: #a4b3bd; font-size: 12px; }
                QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
                QScrollBar::handle:vertical { background: #60747e; min-height: 25px; border-radius: 3px; }
                QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
                QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
                QMenu { background: #192127; padding: 5px; border: 1px solid #49535b; border-radius: 8px; }
                QMenu::item { padding: 7px 15px; }
                QMenu::item:selected { background: #34557b; }
                QPushButton { background: #242424; border: 1px solid #444; border-radius: 7px; padding: 8px; }
                QPushButton:hover { background: #333; }
            """.replace('CHECK_ICON',(ROOT/'assets/checkmark.svg').as_posix()))
            self.manager_background = PaneBackground(self.dictionary_overlay)
            self.manager_background.darkness = self.settings['panel_darkness']
            self.manager_background.tint = QColor(self.settings['panel_color'])
            self.manager_background.set_image('' if self.settings.get('background_hidden',False) else self.settings['background_image'])
            self.manager_background.lower()
            layout = QVBoxLayout(self.dictionary_overlay)
            layout.setContentsMargins(18, 18, 18, 18)
            back = QPushButton('← Back')
            back.setMaximumWidth(115)
            back.clicked.connect(self.close_dictionary_manager)
            header=QHBoxLayout();header.addWidget(back);header.addStretch();title=QLabel('Dictionaries');title.setStyleSheet('font-size: 20px; font-weight: 600;');header.addWidget(title);layout.addLayout(header)

            tab = self.manager.tabs.widget(1)
            self.manager.tabs.removeTab(1)
            tab.setParent(self.dictionary_overlay)
            layout.addWidget(tab, 1)
            tab.show()
            # refresh_dictionaries updates this tab label, even while embedded.
            self.manager.tabs.insertTab(1, QWidget(), 'Dictionaries')
        self.manager_background.set_image('' if self.settings.get('background_hidden',False) else self.settings['background_image'])
        self.update_manager_background_color()
        self.position_dictionary_overlay()
        self.web.page().runJavaScript("document.querySelector('.panel').classList.add('dictionary-manager-open')")
        self.dictionary_manager_open = True
        self.panel_visible = True
        self.pane_animation.panel_changed()
        self.dictionary_fade.stop()
        self.dictionary_opacity.setOpacity(1.0)
        self.web.page().runJavaScript("matchMedia('(prefers-reduced-motion: reduce)').matches", self.animate_dictionary_page)
        self.dictionary_overlay.show()
        self.dictionary_overlay.raise_()
        self.update_resize_edges()
        self.restore_splitter_ratio()
        QTimer.singleShot(0, self.position_dictionary_overlay)

    def animate_dictionary_page(self, reduced_motion):
        if reduced_motion or not self.dictionary_manager_open or not self.panel_visible:
            return
        self.dictionary_fade.stop()
        self.dictionary_fade.setDuration(90)
        self.dictionary_fade.setStartValue(0.55)
        self.dictionary_fade.setEndValue(1.0)
        self.dictionary_fade.start()

    @staticmethod
    def qimage_png_bytes(image):
        if isinstance(image, QPixmap):
            image = image.toImage()
        if not isinstance(image, QImage) or image.isNull():
            return None
        data = QByteArray()
        buffer = QBuffer(data)
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly):
            return None
        saved = image.save(buffer, 'PNG')
        buffer.close()
        return bytes(data) if saved else None

    @staticmethod
    def mime_may_contain_image(mime):
        if mime.hasImage() or not IMAGE_MIME_TYPES.isdisjoint(mime.formats()):
            return True
        return any(url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTENSIONS
                   for url in mime.urls())

    @classmethod
    def image_bytes_from_mime(cls, mime):
        if mime.hasImage():
            payload = cls.qimage_png_bytes(mime.imageData())
            if payload:
                return payload
        # Some screenshot tools offer encoded image bytes without a Qt image.
        for fmt in mime.formats():
            if fmt in IMAGE_MIME_TYPES:
                data = mime.data(fmt)
                if 0 < data.size() <= MAX_IMAGE_BYTES:
                    return bytes(data)
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            try:
                if path.stat().st_size <= MAX_IMAGE_BYTES:
                    return path.read_bytes()
            except OSError:
                continue
        return None

    def clipboard_image_bytes(self):
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData()
        if mime and self.mime_may_contain_image(mime):
            payload = self.image_bytes_from_mime(mime)
            if payload:
                return payload
        return self.qimage_png_bytes(clipboard.image())

    def paste_image(self):
        image_bytes = self.clipboard_image_bytes()
        if not image_bytes:
            return False
        self.start_image_ocr(image_bytes)
        return True

    def handle_ocr_data_url(self, image_data):
        try:
            header, separator, encoded = image_data.partition(',')
            if not separator or not header.startswith('data:image/') or ';base64' not in header:
                raise ValueError('The dropped item is not an image.')
            payload = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error):
            self.show_ocr_status('Could not read the dropped image.')
            return
        self.start_image_ocr(payload)

    def start_image_ocr(self, image_bytes):
        if self.ocr_busy:
            self.show_ocr_status('OCR is already processing an image.')
            return
        if not image_bytes:
            self.show_ocr_status('Could not read the image.')
            return
        self.ocr_busy = True
        self.web.page().runJavaScript('beginOcrSearch()')
        self.image_ocr.run(image_bytes)

    @Slot(str)
    def show_ocr_status(self, message):
        if getattr(self, 'page_loaded', False):
            self.web.page().runJavaScript('setOcrStatus(' + json.dumps(message, ensure_ascii=False) + ')')

    @Slot(object, str)
    def finish_image_ocr(self, result, error):
        self.ocr_busy = False
        if not getattr(self, 'page_loaded', False):
            return
        text = ' '.join(line['text'] for line in result['data']) if not error else ''
        self.web.page().runJavaScript('applyOcrSearchText(...' + json.dumps([text, error], ensure_ascii=False) + ')')

    def closeEvent(self, event):
        # Settle the splitter before saving its ratio or retiring the web page.
        slide = getattr(self, 'side_pane_animation', None)
        if slide and slide.state() != QVariantAnimation.State.Stopped:
            slide.setCurrentTime(slide.duration())
        if self.quitting or not QSystemTrayIcon.isSystemTrayAvailable():
            self.release_anki_pane()
            self.save_window_state()
            super().closeEvent(event)
            QApplication.instance().quit()
        else:
            self.save_window_state()
            if self.tray_media is None:
                self.tray_media = (self.avatar_timer.isActive(), self.background_timer.isActive())
                self.avatar_timer.stop()
                self.background_timer.stop()
                if self.avatar.movie:
                    self.avatar.movie.setPaused(True)
            self.closed_view = {}
            if self.page_loaded:
                deadline = self.view_snapshot_deadline = monotonic() + 2
                self.web.page().runJavaScript(
                    "(() => { const area = document.getElementById('inline-settings');"
                    "const manga=area?.dataset.page==='screen-ocr'&&screenOcrTab==='ocr'&&captureSection==='manga';"
                    "return JSON.stringify({query:query.value, view:(manga?'manga-ocr':area?.dataset.page) ||"
                    "(document.getElementById('reading-stats') ? 'stats' : area ? 'settings' : '')}); })()",
                    lambda data: self.remember_closed_view(deadline, data),
                )
            self.hide()
            self.renderer_idle.start()
            event.ignore()

    def remember_closed_view(self, deadline, encoded):
        # A quick reopen and second close can leave the first reply in flight.
        if deadline != self.view_snapshot_deadline:
            return
        self.view_snapshot_deadline = 0
        if isinstance(encoded, str):
            self.closed_view = json.loads(encoded)


def popup_styles():
    return '\n'.join((ROOT/file).read_text() for file in (
        'pitch_accent.css', 'entry_style.css', 'word_actions.css', 'pane_frame.css', 'xp_chrome.css'))


def entry_scripts():
    return '\n'.join((ROOT / name).read_text(encoding='utf-8') for name in
                     ('renderer_memory.js', 'entry_fonts.js', 'entry_media.js', 'pane_frame.js'))


def initialize_webengine():
    """Enable optional idle collection for our local WebEngine views only."""
    key = 'QTWEBENGINE_CHROMIUM_FLAGS'
    original = os.environ.get(key)
    if '--js-flags' in (original or '') or os.environ.get('UKIJITEN_IDLE_GC') == '0':
        return
    try:
        os.environ[key] = ((original or '') + ' --js-flags=--expose-gc-as=ukijitenCollect').strip()
        QWebEngineProfile.defaultProfile()
    finally:
        if original is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = original


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    app = QApplication(sys.argv)
    app.setApplicationName('Ukijiten')
    app.setDesktopFileName('ukijiten')
    app.setQuitOnLastWindowClosed(False)
    prompt = '--popup' in args
    if send_to_instance('', prompt=prompt):
        return 0
    initialize_webengine()
    window = FloatingDictionary('')
    window.lookup_prompt_requested = prompt
    window.show()
    if not window.restore_window_state():
        screen = app.primaryScreen().availableGeometry()
        window.move(screen.right() - window.width() - 55,
                    screen.center().y() - window.height() // 2)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
