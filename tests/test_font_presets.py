import json
import unittest
from font_presets import edit_presets,load_presets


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
