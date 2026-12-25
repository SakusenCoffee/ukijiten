import base64
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from dictionary_media import DictionaryImages
from dictionary_render import render_definition
from popup_settings import PopupSettings


class DictionaryMediaTests(unittest.TestCase):
    def test_plain_glosses_are_separate_but_structured_fragments_stay_inline(self):
        self.assertEqual(render_definition('["teacher","instructor"]'), 'teacher<br>instructor')
        rich = [{'type':'structured-content','content':['教', {'tag':'b','content':'師'}, '。']}]
        self.assertEqual(render_definition(json.dumps(rich)), '教<b>師</b>。')

    def test_popup_inherits_pane_without_losing_previous_custom_background(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'popup-settings.json'
            path.write_text(json.dumps({'background_color':'#185f2d','image_dim':47}))
            popup = PopupSettings(path, [])
            self.assertTrue(popup.values['match_pane'])
            popup.update('match_pane', False)
            popup.save()
            restored = PopupSettings(path, []).values
            self.assertFalse(restored['match_pane'])
            self.assertEqual(restored['background_color'], '#185f2d')
            self.assertEqual(restored['image_dim'], 47)

    def test_registered_zip_only_and_dictionary_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            reader = DictionaryImages()
            try:
                for stamp in ('first', 'second'):
                    path = Path(folder) / 'sample.zip'
                    new = path.with_suffix('.new')
                    svg = f'<svg xmlns="http://www.w3.org/2000/svg"><title>{stamp}</title></svg>'
                    with zipfile.ZipFile(new, 'w') as archive:
                        archive.writestr('images/絵.svg', svg)
                        archive.writestr('../outside.svg', svg)
                        archive.writestr('bad.png', b'<script></script>')
                    new.replace(path)
                    result = reader.read(path, 'images/絵.svg')
                    self.assertTrue(result.startswith('data:image/svg+xml;base64,'))
                    self.assertEqual(base64.b64decode(result.split(',')[1]).decode(), svg)
                    for invalid in ('bad.png', '../outside.svg', 'missing.png', 'file:///tmp/a.png',
                                    'https://example.org/picture.png', '/images/絵.svg'):
                        self.assertEqual(reader.read(path, invalid), '')
            finally:
                reader.close()

    def test_image_types_and_safe_markup(self):
        markup = render_definition(json.dumps([
            {'type': 'image', 'path': 'fig.webp', 'collapsed': True, 'description': 'A <figure>'},
            {'type': 'structured-content', 'content': {'tag': 'img', 'sizeUnits': 'em', 'width': 1.2,
              'path': 'word" name.png', 'appearance': 'monochrome', 'height': 1, 'onload': 'bad'}}]))
        self.assertIn('data-illustration data-folded', markup)
        self.assertIn('A &lt;figure&gt;', markup)
        self.assertIn('dict-glyph', markup)
        self.assertIn('width:1.2em;height:1em', markup)
        self.assertIn('word&quot; name.png', markup)
        self.assertNotIn('onload', markup)

    def test_exported_labels_use_display_dimensions_and_inline_spacing(self):
        for chars in (1, 2):
            with self.subTest(chars=chars):
                image = {'tag': 'img', 'path': 'label.svg', 'appearance': 'monochrome',
                         'sizeUnits': 'em', 'width': 128 * chars, 'height': 128,
                         'preferredWidth': chars, 'preferredHeight': 1}
                markup = render_definition(json.dumps([{'type': 'structured-content', 'content': [
                    'オウ', {'tag': 'span', 'style': {'verticalAlign': 'text-bottom', 'marginLeft': .25},
                           'content': image}]}]))
                self.assertIn(f'style="width:{chars}em;height:1em"', markup)
                self.assertIn('--dict-image-start:0.25em', markup)
                self.assertIn('--dict-image-align:text-bottom', markup)
                self.assertNotIn('data-illustration', markup)
                self.assertNotIn('data-collapsible', markup)

    def test_single_preferred_side_keeps_the_other_side_automatic(self):
        for sizing, expected in [
            ({'preferredHeight': 1, 'sizeUnits': 'em'}, 'height:1em'),
            ({'preferredWidth': 2, 'sizeUnits': 'em'}, 'width:2em'),
            ({'preferredWidth': 56}, 'width:56px'),
            ({}, 'width:256px;height:128px'),
        ]:
            with self.subTest(sizing=sizing):
                image = {'type': 'image', 'path': 'figure.svg', 'width': 256, 'height': 128, **sizing}
                markup = render_definition(json.dumps([image]))
                self.assertIn(f'style="{expected}"', markup)
                if 'sizeUnits' not in sizing:
                    self.assertIn('data-illustration', markup)

    def test_malformed_label_sizes_never_turn_pixels_into_ems(self):
        label = {'tag': 'img', 'path': 'label.svg', 'appearance': 'monochrome',
                 'width': 128, 'height': 128, 'sizeUnits': 'em'}
        for width, height in [(None, None), (True, '1;position:fixed'), (0, -1)]:
            with self.subTest(width=width, height=height):
                label.update(preferredWidth=width, preferredHeight=height)
                markup = render_definition(json.dumps({
                    'tag': 'span', 'content': label,
                    'style': {'marginRight': -1, 'marginLeft': '2;position:fixed', 'verticalAlign': 'bad'}
                }))
                self.assertIn('style="height:1em"', markup)
                self.assertNotIn('--dict-image-', markup)
                self.assertNotIn('position', markup)

    def test_link_targets_and_preferences(self):
        def link(url):
            return render_definition(json.dumps({'tag':'a', 'content':'Visible', 'href':url}))
        self.assertIn('data-entry-query="羽"', link('?query=%E7%BE%BD&wildcards=off'))
        self.assertIn('data-entry-url="https://example.org/羽"', link('https://example.org/羽'))
        for url in ('javascript:test()', 'file:///tmp', 'data:text/html,test', 'http://[', 'https://foo@example.org/'):
            self.assertEqual(link(url), '<span>Visible</span>')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'settings.json'
            settings = PopupSettings(path, [])
            settings.update('entry_images', False)
            settings.update('web_links', False)
            saved = PopupSettings(path, []).values
            self.assertFalse(saved['entry_images'])
            self.assertFalse(saved['web_links'])
            self.assertTrue(saved['entry_links'])
