import json
from pathlib import Path
import tempfile
import unittest
from font_presets import PARTS, color_preset, edit_presets, entry_colors, load_presets


class ColorPresetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def test_only_colors_and_switches_are_loaded(self):
        settings = dict(font_headword=25, vertical_entries=True, avatar='unused.png')
        for index, part in enumerate(PARTS):
            settings['entry_color_' + part] = f'#12345{index}'
            settings['entry_override_' + part] = index % 2 == 0
        expected = entry_colors(settings)
        self.assertEqual(len(expected), 12)
        saved = color_preset(self.directory, settings, 'save')
        settings['entry_color_headword'] = '#fff222'
        result = color_preset(self.directory, settings, 'load', saved['id'])
        self.assertEqual(result['values'], expected)
        self.assertEqual(settings['entry_color_headword'], '#fff222')
        self.assertFalse(set(result['values']) & {'font_headword', 'vertical_entries', 'avatar'})

    def test_append_order_and_delete_persist_between_calls(self):
        def edit(action, *args):
            return color_preset(self.directory, {}, action, *args)
        def order():
            return [item['id'] for item in edit('list')['items']]
        self.assertEqual(order(), [])
        ids = [edit('save')['id'] for _ in range(14)]
        self.assertEqual(order(), ids)
        edit('move', ids[-1], ids[0])
        self.assertEqual(order(), ids[-1:] + ids[:-1])
        edit('move', ids[-1])
        edit('move', ids[0], ids[3])
        self.assertEqual(order(), ids[1:3] + ids[:1] + ids[3:])
        edit('delete', ids[0])
        self.assertEqual(order(), ids[1:])
        self.assertRaises(ValueError, edit, 'move', ids[2], ids[0])
        self.assertRaises(ValueError, edit, 'load', ids[0])
        self.assertEqual(order(), ids[1:])

    def test_bad_data_cannot_inject_styles_or_overwrite_saved_presets(self):
        self.assertEqual(entry_colors({'entry_color_reading': 'url(bad)'})['entry_color_reading'], '#ffffff')
        file = self.directory / 'entry-colors.json'
        original = '[{"id":"malformed", "values":{}}]'
        file.write_text(original)
        self.assertRaises(ValueError, color_preset, self.directory, {}, 'save')
        self.assertEqual(file.read_text(), original)


class FontPresetTests(unittest.TestCase):
    def test_save_apply_overwrite_delete_and_independent_live_settings(self):
        live={'font_headword':42,'font_family':'Noto Sans CJK JP','entry_color_headword':'#123456','entry_override_headword':True,'entry_order':['reading','headword','frequency','pitch','definition','example']}
        presets,applied=edit_presets([],live,'save');self.assertIsNone(applied)
        identifier=presets[0]['id']
        live['entry_color_headword']='#abcdef';live['font_headword']=30
        self.assertEqual(load_presets(json.loads(json.dumps(presets)))[0]['values']['entry_color_headword'],'#123456')
        self.assertEqual(live['entry_color_headword'],'#abcdef')
        _,applied=edit_presets(presets,live,'apply',identifier)
        self.assertEqual(applied['entry_color_headword'],'#123456');self.assertTrue(applied['entry_override_headword']);self.assertEqual(applied['font_headword'],42)
        self.assertEqual(live['font_headword'],30)
        self.assertEqual(applied['entry_order'],live['entry_order'])
        presets,_=edit_presets(presets,live,'overwrite',identifier)
        self.assertEqual(presets[0]['values']['font_headword'],30)
        presets,_=edit_presets(presets,live,'delete',identifier);self.assertEqual(presets,[])
        self.assertEqual(live['entry_color_headword'],'#abcdef')

    def test_limit_and_reuse_number(self):
        presets=[]
        for _ in range(10):presets,_=edit_presets(presets,{},'save')
        with self.assertRaises(ValueError):edit_presets(presets,{},'save')
        presets,_=edit_presets(presets,{},'delete',presets[1]['id'])
        presets,_=edit_presets(presets,{},'save');self.assertEqual(presets[-1]['label'],'Preset 2')

    def test_validation_and_missing_presets(self):
        self.assertEqual(load_presets(None),[])
        presets,_=edit_presets([],{'font_headword':999,'entry_color_reading':'bad'},'save')
        self.assertEqual(presets[0]['values']['font_headword'],72)
        self.assertEqual(presets[0]['values']['entry_color_reading'],'#ffffff')
        with self.assertRaises(ValueError):edit_presets(presets,{},'apply','missing')

    def test_selected_categories_leave_other_settings_untouched(self):
        live={'avatar':'/tmp/avatar.png','background_image':'/tmp/background.png','entry_color_headword':'#123456'}
        for groups in (['color'],['avatar'],['background'],['color','avatar','background']):
            presets,_=edit_presets([],live,'save',groups=groups)
            presets=load_presets(json.loads(json.dumps(presets)))
            _,saved=edit_presets(presets,live,'apply',presets[0]['id'])
            self.assertEqual('avatar' in saved,'avatar' in groups)
            self.assertEqual('background_image' in saved,'background' in groups)
            self.assertEqual('entry_color_headword' in saved,'color' in groups)
            updated,_=edit_presets(presets,live,'overwrite',presets[0]['id'])
            self.assertEqual(updated[0]['groups'],groups)
        with self.assertRaises(ValueError):edit_presets([],live,'save',groups=[])
