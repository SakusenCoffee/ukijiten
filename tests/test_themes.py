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

    def test_builtins_do_not_reposition_controls_or_set_user_images(self):
        self.assertEqual(self.library.styles(), {'base': '', 'main': '', 'popup': ''})
        for name in THEMES:
            css = controls_css(name)
            self.assertNotRegex(css, r'(?m)(?:^|[;{\s])(?:position|width|height|padding|margin|transform|display|--avatar-[\w-]+|--dictionary-image)\s*:')
            self.assertNotIn('url(', css)
            if name != 'main':
                self.assertIn('--ui-control:', css)

    def test_layered_presets_reset_preserves_custom_css(self):
        values = {'selected': 'manga', 'main': '.panel{color:#777}', 'popup': 'article{color:red}', 'enabled': True}
        self.library.change('save', {'name': '夜', 'values': values})
        self.assertEqual(self.library.styles()['base'], controls_css('manga'))
        self.library.change('apply', {'values': dict(values, override=True)})
        self.assertEqual(self.library.styles()['base'], '')
        self.assertEqual(self.library.styles()['popup'], values['popup'])
        self.library.change('reset', {})
        self.assertEqual(self.library.styles()['main'], '')
        self.assertEqual(self.library.current['main'], values['main'])
        restored = ThemeLibrary(self.path, self.legacy)
        restored.change('load', {'name': '夜'})
        self.assertEqual(restored.styles()['main'], values['main'])
        self.assertEqual(restored.styles()['base'], controls_css('manga'))
        restored.change('remove', {'name': '夜'})
        self.assertEqual(restored.presets, {})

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
