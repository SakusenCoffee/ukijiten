import tempfile
from pathlib import Path
import unittest

from theme_library import ThemeLibrary, THEMES, controls_css, avatar_style


class ThemesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.legacy = self.path/'style.css'
        self.library = ThemeLibrary(self.path, self.legacy)

    def test_default_name_keeps_the_existing_theme_id_and_frame(self):
        self.library.change('frame', {'key':'main', 'width':8})
        restored = ThemeLibrary(self.path, self.legacy)
        self.assertEqual(restored.choices()['themes']['main'], 'Default')
        self.assertEqual(restored.frame()['name'], 'Default')
        self.assertEqual(restored.frame()['width'], 8)

    def test_border_preferences_are_per_theme_and_preserve_disabled_sides(self):
        self.assertFalse(self.library.frame()['enabled'])
        self.library.change('select', {'name':'midnight'})
        self.assertTrue(self.library.frame()['enabled'])
        self.library.change('frame', {'key':'midnight','enabled':False,'match':False,
            'glow':True, 'glow_intensity':175, 'glow_direction':'both', 'radius':5,
            'sides':'1010','mode':'corners:1001','widths':[200,25,12,-1],'tint':'#314159'})
        self.library.change('select', {'name':'book'})
        self.library.facing_page = 'right'
        right = self.library.frame()
        self.assertEqual(right['sides'], '0111')
        self.assertGreater(right['widths'][1],right['widths'][2])
        self.assertEqual(right['images']['right']['asset'], 'binding')
        self.assertTrue(Path(right['images']['left']['path']).is_file())
        self.library.facing_page = 'left'
        self.assertEqual(self.library.frame()['images']['left']['asset'], 'binding')
        self.assertIsNone(self.library.frame('popup')['facing'])
        self.library.change('select', {'name':'midnight'})
        restored = ThemeLibrary(self.path, self.legacy)
        frame = restored.frame()
        self.assertFalse(frame['enabled'])
        self.assertEqual(frame['widths'], [128,25,12,1])
        self.assertNotIn('radius',frame)
        self.assertNotIn('mode',frame)
        self.assertTrue(frame['glow'])
        self.assertEqual(frame['glow_intensity'],100)
        self.assertEqual(frame['glow_direction'],'both')
        restored.change('frame', {'key':'midnight','reset':True})
        self.assertTrue(restored.frame()['enabled'])
        self.assertFalse(restored.frame()['glow'])
        self.assertEqual(restored.frame()['glow_direction'],'inward')
        self.assertEqual(restored.frame()['tint'], '#314159')
        restored.change('select', {'name':'main'})
        self.assertFalse(restored.frame()['enabled'])

    def test_builtins_do_not_reposition_controls_or_set_user_images(self):
        self.assertEqual(self.library.styles(), {'base': '', 'main': '', 'popup': ''})
        for name in THEMES:
            css = controls_css(name)
            self.assertNotRegex(css, r'(?m)(?:^|[;{\s])(?:position|width|height|padding|margin|transform|display|--avatar-[\w-]+|--dictionary-image)\s*:')
            self.assertNotIn('url(', css)
            if name != 'main':
                self.assertIn('--ui-control:', css)

    def test_palette_tracks_both_reading_views(self):
        self.assertFalse(self.library.has_entry_palette())
        self.library.change('select', {'name': 'library'})
        self.assertTrue(self.library.has_entry_palette())
        for key in ('dictionary', 'popup'):
            self.library.change('select', {'scope': key, 'name': 'main'})
        self.assertFalse(self.library.has_entry_palette())
        self.library.change('select', {'scope': 'dictionary', 'name': 'midnight'})
        self.assertTrue(self.library.has_entry_palette())
        self.assertIn('.search-history-headword', self.library.styles()['dictionary'])

    def test_layered_presets_reset_preserves_custom_css(self):
        values = {'selected': 'midnight', 'main': '.panel{color:#777}', 'popup': 'article{color:red}', 'enabled': True}
        self.library.change('save', {'name': '夜', 'values': values})
        self.assertEqual(self.library.styles()['base'], controls_css('midnight'))
        self.library.change('apply', {'values': dict(values, override=True)})
        self.assertEqual(self.library.styles()['base'], '')
        self.assertEqual(self.library.styles()['popup'], values['popup'])
        self.library.change('reset', {})
        self.assertEqual(self.library.styles()['main'], '')
        self.assertEqual(self.library.current['main'], values['main'])
        restored = ThemeLibrary(self.path, self.legacy)
        restored.change('load', {'name': '夜'})
        self.assertEqual(restored.styles()['main'], values['main'])
        self.assertEqual(restored.styles()['base'], controls_css('midnight'))
        restored.change('remove', {'name': '夜'})
        self.assertEqual(restored.presets, {})

    def test_each_view_loads_edits_and_restores_its_own_css(self):
        self.assertNotIn('manga', THEMES)
        self.library.change('select', {'name': 'library'})
        self.library.change('select', {'name': 'parchment', 'scope': 'dictionary'})
        state = self.library.change('select', {'name': 'midnight', 'scope': 'popup'})
        self.assertEqual(self.library.styles()['base'], controls_css('library'))
        self.assertEqual(self.library.styles()['dictionary'], controls_css('parchment'))
        self.assertEqual(self.library.styles()['popupBase'], controls_css('midnight'))
        state['current']['views']['dictionary']['source'] += '\n.entry { color: green; }'
        self.library.change('save', {'name': 'Test mix', 'values': state['current']})
        restored = ThemeLibrary(self.path, self.legacy)
        self.assertEqual(restored.state()['current'], state['current'])
        restored.change('select', {'scope': 'popup', 'name': 'evergreen'})
        restored.change('select', {'scope': 'source', 'name': 'main'})
        self.assertEqual(restored.styles()['popupBase'], controls_css('evergreen'))
        self.assertIn('.entry { color: green; }', restored.styles()['dictionary'])
        restored.change('reset', {})
        restored.change('select', {'name': 'user/Test mix', 'scope': 'dictionary'})
        self.assertIn('.entry { color: green; }', restored.styles()['dictionary'])
        self.assertEqual(restored.styles()['popupBase'], restored.styles()['dictionary'])
        restored.change('select', {'scope':'dictionary', 'name':'follow'})
        self.assertEqual(restored.styles(), {'base': '', 'main': '', 'popup': ''})

    def test_theme_picker_loads_source_and_keeps_the_builtin_intact(self):
        self.assertIn('--text:', self.library.state()['current']['source'])
        original = self.library.change('select', {'name': 'library'})
        self.assertEqual(original['themes']['library'], 'Tavern')
        self.assertEqual(original['current']['source'], controls_css('library'))
        custom = dict(original['current'], source=':root{--ui-fg:#abcdef}', enabled=True,
                      main='#toolbar{opacity:.9}', popup='article{color:blue}')
        saved = self.library.change('save', {'name': 'Garden', 'values': custom})
        self.assertEqual(saved['active'], 'Garden')
        restored = ThemeLibrary(self.path, self.legacy)
        self.assertEqual(restored.state(), saved)
        self.assertEqual(restored.styles(), dict(base=custom['source'], main=custom['main'], popup=custom['popup'], appearance=restored.appearance()))
        restored.change('select', {'name': 'main'})
        self.assertEqual(restored.styles(), dict(base='', main='', popup=''))
        restored.change('load', {'name': 'Garden'})
        self.assertEqual(restored.state()['current'], custom)
        restored.change('select', {'name': 'library'})
        self.assertEqual(restored.state()['current'], original['current'])
        restored.change('load', {'name': 'Garden'})
        restored.change('remove', {'name': 'Garden'})
        self.assertEqual(restored.state(), original)

    def test_legacy_saved_styles_and_active_library_are_kept(self):
        import json
        self.library.path.write_text(json.dumps({
            'current': {'selected': 'library', 'main': '.day{}', 'enabled': True},
            'presets': {'Night': {'selected': 'main', 'popup': '.moon{}', 'enabled': True}},
        }))
        library = ThemeLibrary(self.path, self.legacy)
        self.assertEqual(library.styles()['base'], controls_css('library'))
        self.assertEqual(library.state()['presets'], ['Night'])
        library.change('load', {'name': 'Night'})
        self.assertEqual(library.styles()['popup'], '.moon{}')
        library.change('select', {'name': 'main'})
        self.assertEqual(library.styles()['main'], '.day{}')

    def test_bad_theme_names_and_css_do_not_change_the_current_style(self):
        original = self.library.state()
        for title in ('', '   ', 'a'*81, 'default', 'Tavern'):
            self.assertRaises(ValueError, self.library.change, 'save', {'name': title, 'values': original['current']})
        for source in (False, 'x' * 1048577):
            self.assertRaises(ValueError, self.library.change, 'apply', {'values': {'source':source}})
        self.assertEqual(original, self.library.state())

    def test_custom_css_is_plain_data_including_html_like_content(self):
        source = 'a::before{content:"</style><script>test</script>"}'
        self.legacy.write_text(source)
        self.assertEqual(ThemeLibrary(self.path, self.legacy).styles()['main'], source)
        self.assertRaises(ValueError, self.library.change, 'source', {'name': '../elsewhere'})

    def test_native_paint_properties_are_clamped(self):
        file = self.path/'picture of a cat.png'
        file.touch()
        values = avatar_style({'image': file.as_uri(), 'opacity': '0.5', 'blur': '999px',
                               'x': '110%', 'mirror-y': 'true', 'fit': 'cover', 'background-color': '#123456'})
        self.assertEqual(values, {'avatar': str(file), 'avatar_image_opacity': 50, 'avatar_image_blur': 40,
                                  'avatar_offset_x': 100, 'avatar_mirror_y': True, 'avatar_fill_pane': True,
                                  'avatar_background_color': '#123456'})
        self.assertEqual(avatar_style({'image': 'file:///tmp/file.py', 'opacity': 'oops'}), {})


if __name__ == '__main__':
    unittest.main()
