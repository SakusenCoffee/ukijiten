import unittest

from navbar_preferences import navbar_layout, navbar_palette


class NavbarSettings(unittest.TestCase):
    def test_custom_menu_direction_and_transparent_background(self):
        icon = 'navbar-icon-' + 'a' * 32
        data = navbar_layout({'icons': {icon: {'file': 'b' * 32 + '.png',
            'action': 'toolbar-tools-toggle', 'direction': 'right', 'ignore_color': True}},
            'left': [icon, 'pin', 'swap'], 'designs': {'pin': {'ignore_color': True}},
            'menu_owners': {'pin': icon, 'swap': 'missing', icon: icon}})
        self.assertEqual(data['menu_owners'], {'pin': icon})
        self.assertEqual(data, navbar_layout(data))
        self.assertTrue(data['icons'][icon]['ignore_color'])
        self.assertTrue(data['designs']['pin']['ignore_color'])
        self.assertEqual(data['icons'][icon]['direction'], 'right')

    def test_menu_does_not_capture_nearby_items(self):
        data = navbar_layout({'left':['reading-stats-button','navbar-more-1','translation-button']})
        self.assertNotIn('reading-stats-button', data['menu_owners'])
        self.assertNotIn('translation-button', data['menu_owners'])
        self.assertEqual(data['menu_owners']['pin'], 'toolbar-tools-toggle')
        data['menu_owners'] = {}
        self.assertEqual(navbar_layout(data)['menu_owners'], {})

    def test_designs_survive_restart_without_remapping_builtin_actions(self):
        icon = 'navbar-icon-' + 'a' * 32
        data = navbar_layout({
            'icons': {icon: {'file': 'b' * 32 + '.png', 'action': 'pin', 'highlight': True, 'highlight_style': 'border'}},
            'left': ['navbar-label-1', 'navbar-divider-6', 'navbar-more-1', 'swap'],
            'labels': {'navbar-label-1': '戻る'},
            'designs': {
                'navbar-label-1': {'action': 'dictionaries', 'highlight': False, 'highlight_style': 'bottom'},
                'navbar-more-1': {'direction': 'right', 'variant': 2},
                'navbar-divider-6': {'variant': 5},
                'swap': {'image': icon, 'variant': 1, 'action': 'command', 'mirror': True},
                'pin': {'image': 'missing', 'direction': 'right', 'highlight_style': 'invalid'},
                'missing': {'variant': 1},
            },
            'palette': {'divisions': 4, 'blend': True, 'bands': [[0.1, 0.25, '#11aa33']]},
        })
        self.assertEqual(data, navbar_layout(data))
        self.assertEqual(data['designs']['swap'], {'image': icon, 'variant': 1, 'mirror': True})
        self.assertEqual(data['designs']['navbar-label-1']['action'], 'dictionaries')
        self.assertFalse(data['designs']['navbar-label-1']['highlight'])
        self.assertTrue(data['icons'][icon]['highlight'])
        self.assertEqual(data['icons'][icon]['highlight_style'], 'border')
        self.assertEqual(data['designs']['navbar-label-1']['highlight_style'], 'bottom')
        self.assertEqual(data['designs']['navbar-more-1']['direction'], 'right')
        self.assertEqual(data['designs']['navbar-divider-6']['variant'], 5)
        self.assertNotIn('pin', data['designs'])
        self.assertNotIn('missing', data['designs'])
        self.assertEqual(data['palette']['bands'], [[0.1, 0.25, '#11aa33']])
        self.assertEqual(data['palette']['blends'], [[0, 1]])
        data['icons'].clear()
        self.assertEqual(navbar_layout(data)['designs']['swap'], {'variant': 1, 'mirror': True})

    def test_invalid_colors_and_overlaps_are_ignored(self):
        bands = [[-1, 1, '#556677'], [0, 0.25, '#112233'], [0.2, 1, '#223344'],
                 [0.25, 0.5, 'url(example)'], [0.5, 1, '#ffffff'], [False, 'bad', 0]]
        blends = [[-1, 2], [0, .25], [.2, .6], [.25, .5], [True, 1], [.8], None]
        self.assertEqual(navbar_palette({'divisions': 9, 'bands': bands, 'blends': blends}),
                         {'divisions': 1, 'blends': [[0, .25], [.25, .5]], 'bands': [bands[1], bands[4]]})

    def test_highlight_palette(self):
        for style in ('full', 'border', 'bottom'):
            palette = navbar_palette({'highlight_style':style, 'highlight_color':'#aba112'})
            self.assertEqual(palette['highlight_style'], style)
            self.assertEqual(palette['highlight_color'], '#aba112')
            self.assertEqual(navbar_palette(palette), palette)
        self.assertEqual(navbar_palette({'highlight_style':'x', 'highlight_color':'url(test)'}), navbar_palette({}))

    def test_legacy_layout(self):
        data = navbar_layout({'middle': ['settings'], 'disabled': ['navbar-search']})
        self.assertIn('settings', data['left'])
        self.assertEqual(data['palette'], {'divisions': 1, 'blends': [], 'bands': []})
        self.assertEqual(data['designs'], {})
        self.assertEqual(data, navbar_layout(data))
