"""Capture lifecycle tests independent of an OBS server, GPU, or downloaded models."""
from contextlib import ExitStack, contextmanager
import importlib.util
import io
import json
from queue import SimpleQueue
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from PySide6.QtCore import QPoint

import screen_ocr_engine as engine
import screen_ocr_worker as worker
from local_overlay import adjacent, area_rect, nearest, targets, word_targets
from screen_ocr import DEFAULT_SETTINGS, ScreenOcr


class PipelineTests(unittest.TestCase):
    def test_area_preview_releases_idle_worker_without_interrupting_games_or_portal_grants(self):
        for source, wayland, preview_only, stop in (
                ("obs", True, True, True), ("obs", False, True, True),
                ("screen", False, True, True), ("screen", True, True, False),
                ("obs", True, False, False), ("screen", False, False, False)):
            with self.subTest(source=source, wayland=wayland, preview=preview_only):
                owner = Mock(settings={"source":source}, wayland=wayland,
                             preview_only=preview_only, selecting=True)
                ScreenOcr.finish_selection(owner)
                owner.preview_timeout.stop.assert_called_once()
                if stop:
                    owner.stop.assert_called_once()
                    owner.send.assert_not_called()
                else:
                    owner.stop.assert_not_called()
                    owner.send.assert_called_once_with("preview_done")
                    self.assertFalse(owner.selecting)

    def test_timed_out_preview_drops_worker_unless_already_capturing(self):
        owner = Mock(selecting=True, preview_only=True)
        ScreenOcr.preview_timed_out(owner)
        owner.stop_worker.assert_called_once()
        owner.finish_selection.assert_not_called()
        owner = Mock(selecting=True, preview_only=False)
        ScreenOcr.preview_timed_out(owner)
        owner.finish_selection.assert_called_once()
        owner.stop_worker.assert_not_called()

    def drive(self, steps, responses, automatic=True):
        queue = SimpleQueue()
        queue.put({'action': 'start'})
        messages, calls, events = [], [], []
        steps, responses = iter(steps), iter(responses)

        @contextmanager
        def session(python):
            events.append('start')
            stream = io.StringIO()
            def read():
                request = json.loads(stream.getvalue())
                calls.append(request)
                stream.seek(0)
                stream.truncate()
                return json.dumps(next(responses))
            try:
                yield SimpleNamespace(stdin=stream, stdout=SimpleNamespace(readline=read))
            finally:
                events.append('close')

        def pull(requested):
            # Queue commands for the next iteration, just as the reader thread does.
            image, command = next(steps)
            if command:
                queue.put(command)
            return (lambda: image) if requested and image else None

        settings = DEFAULT_SETTINGS | {'automatic': automatic, 'source': 'obs', 'interval': 0,
                                       'obs_region': [.25, .5, .5, .5]}
        options = {'settings': settings, 'python': 'unused'}
        with patch.object(worker, 'start_engine', session), patch.object(worker, 'send', messages.append), ExitStack() as stack:
            worker.scan(options, pull, queue, stack, lambda: (lambda: 'A'), False,
                        {'width': 1024, 'height': 768}, (.25, 0, .5, 1))
        self.assertEqual(events, ['start', 'close'] * (len(events) // 2))
        return calls, [m for m in messages if 'result' in m], events

    def test_skip_identical_frame_but_finish_two_pass_and_scan_new_frame(self):
        calls, sent, _ = self.drive([('A', None), ('A', None), ('B', {'action': 'stop'})],
                                    [{'pending': True}, {'type': 'overlay_clear'}, {'type': 'overlay_clear'}])
        self.assertEqual([event['image'] for event in calls], ['A','A','B'])
        self.assertEqual([event['same_frame'] for event in calls], [False,True,False])
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0]['result']['navigation_region'], (.375, .5, .25, .5))

    def test_pause_closes_engine_and_resume_scans_the_same_frame(self):
        calls, sent, events = self.drive([
            ('A', {'action': 'set_paused', 'paused': True, 'epoch': 1}),
            ('B', {'action': 'set_paused', 'paused': False, 'epoch': 2}),
            ('A', {'action': 'stop'})], [{'type': 'overlay_clear'}] * 2)
        self.assertEqual(events, ['start', 'close'] * 2)
        self.assertTrue(all(c['force'] for c in calls))
        self.assertEqual([m['epoch'] for m in sent], [0, 2])

    def test_model_change_releases_previous_model(self):
        calls, _, events = self.drive([
            ('A', {'action': 'settings', 'settings': {'ocr_model': 'screenai'}, 'epoch': 1}),
            ('A', {'action': 'stop'})], [{'type': 'overlay_clear'}] * 2)
        self.assertEqual(events, ['start', 'close'] * 2)
        self.assertEqual([c['ocr_model'] for c in calls], ['meiki', 'screenai'])

    def test_manual_mode_releases_model_between_user_requests(self):
        calls, _, events = self.drive([('A', {'action': 'scan'}), ('A', {'action': 'stop'})],
                                      [{'type': 'overlay_clear'}] * 2, automatic=False)
        self.assertEqual(events, ['start', 'close'] * 2)
        self.assertTrue(all(c['manual'] for c in calls))

    def test_x11_and_pipewire_inputs_are_not_obscured_by_other_obs_items(self):
        def item(kind):
            return {'sceneItemEnabled': True, 'inputKind': kind,
                    'sceneItemTransform': {'sourceWidth': 1280, 'sourceHeight': 720}}
        for kind in ('xcomposite_input', 'xshm_input', 'pipewire-screen-capture-source'):
            with self.subTest(kind):
                capture = item(kind)
                self.assertIs(worker.obs_scene_capture_item([item('image_source'), capture]), capture)
                self.assertIsNone(worker.obs_scene_capture_item([item('xshm_input'), capture]))

    def test_normalized_character_boxes_and_exclusions_after_crop(self):
        row = {'text': '先生', 'chars': [{'char':'先', 'bbox':[2,4,22,26]},
                                     {'char':'生', 'bbox':[23,4,43,26]}]}
        item, = engine.meiki_lines([row], 0)
        self.assertEqual(list(engine.meiki_lines([row], 22)), [])
        crop = engine.frame_crop((641, 481), (.25, .5, .75, .5))
        self.assertEqual(crop, (160, 240, 641, 481))
        kept = engine.omit_excluded_words(item, [(0,0,22,30)])
        self.assertEqual(kept['text'], '生')
        result = engine.normalize_boxes([kept], (641, 481), crop[:2])
        self.assertAlmostEqual(result[0]['bounding_rect']['x1'], 183/641)

    def test_stable_text_tracks_small_position_changes_after_recognition(self):
        def row(y):
            return [{'text': '学校', 'bounding_rect': engine.rectangle(.1,.8,.2,.9),
                     'words': [{'text':'学', 'bounding_rect':engine.rectangle(.1,y,.15,y+.05)}]}]
        frame = (1280, 720)
        self.assertTrue(engine.same_overlay(row(.82), row(.825), frame, stabilizing=True))
        self.assertFalse(engine.same_overlay(row(.82), row(.825), frame))
        self.assertTrue(engine.same_overlay(row(.82), row(.8201), frame))

    def test_line_only_model_provides_independent_box_for_helper(self):
        row = {'text':'first word','bounding_rect':engine.rectangle(40,60,240,95),'words':[]}
        engine.normalize_boxes([row], (500,200), (0,0))
        self.assertEqual(row['words'][0]['text'],row['text'])
        worker.place_region_result({'data':[row]}, (.2,.3,.5,.4))
        self.assertEqual(row['words'][0]['bounding_rect'],row['bounding_rect'])
        self.assertAlmostEqual(row['bounding_rect']['x1'], .24)

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'Optional OCR environment')
    def test_unmodified_two_pass_input_reuses_first_pass(self):
        scan = engine.ScreenRecognition()
        frame = Image.new('RGB', (480, 240))
        command = {'force': False, 'furigana': 0, 'overlay': False, 'ocr_two_pass': True,
                   'ocr_stability_seconds': .35, 'ocr_crop_second_pass': False}
        lines = [{'text': '先生', 'bounding_rect': engine.rectangle(.1,.1,.3,.2)}]
        with patch.object(scan,'recognize', return_value=lines) as recognize, \
                patch.object(engine,'monotonic', side_effect=[0, .1, .5]):
            first = scan.scan(frame,(0,0),frame.size,[],command)
            self.assertTrue(first['pending'])
            command['same_frame'] = True
            self.assertTrue(scan.scan(frame,(0,0),frame.size,[],command)['pending'])
            self.assertEqual(scan.scan(frame,(0,0),frame.size,[],command)['data'], lines)
            self.assertEqual(recognize.call_count,2)
            self.assertTrue(scan.scan(frame,(0,0),frame.size,[],command)['unchanged'])


class LocalOverlayTests(unittest.TestCase):
    display = {'x': -1280, 'y': 100, 'width': 1280, 'height': 720}

    def test_controller_groups_actual_ink_and_skips_punctuation_without_losing_mouse_targets(self):
        row = {'text': '日本語、学校', 'bounding_rect':engine.rectangle(.02,.90,.20,.96)}
        row['words'] = [{'text': char, 'bounding_rect':engine.rectangle(.02+i*.03,.9+(i%2)*.01,.05+i*.03,.96)}
                        for i, char in enumerate(row['text'])]
        glyphs = list(targets(self.display, [row]))
        words = list(word_targets(glyphs, [[(0,3),(4,6)]]))
        self.assertEqual([word.text for word in words], ['日本語、学校', '学校'])
        self.assertEqual(words[0].rect, area_rect(self.display,(.02,.9,.09,.06)))
        self.assertEqual(words[1].offset, 4)
        self.assertEqual(glyphs[1].text, '本語、学校')
        self.assertIs(adjacent(words, glyphs[0].rect.center(), words[0], 'right'), words[1])
        self.assertIs(adjacent(words, glyphs[4].rect.center(), words[1], 'left'), words[0])
        self.assertIs(nearest(words, QPoint(-1000,760)), words[1])

    def test_vertical_words_share_rounded_edges_on_a_fractional_grid(self):
        row = {'text': '日本語学校', 'bounding_rect':engine.rectangle(.2,.05,.24,.82)}
        words = list(word_targets(targets(self.display, [row]), [[(0,3),(3,5)]]))
        self.assertTrue(words[0].vertical)
        self.assertEqual(words[0].rect.bottom()+1, words[1].rect.top())
        self.assertIs(adjacent(words,words[0].rect.center(),words[0],'down'), words[1])

    def test_mixed_width_single_box_uses_full_and_half_cells(self):
        row = {'text':'第2話', 'bounding_rect':engine.rectangle(.1,.5,.35,.55)}
        first, digit, last = targets(self.display, [row])
        self.assertEqual(first.rect.width(), 128)
        self.assertEqual(digit.rect.width(), 64)
        self.assertEqual(last.rect, area_rect(self.display,(.25,.5,.1,.05)))

    def test_spaces_in_text_without_their_own_boxes_still_separate_words(self):
        row = {'text':'a moon', 'bounding_rect':engine.rectangle(.2,.05,.5,.13),
               'words':[{'text':'a', 'bounding_rect':engine.rectangle(.2,.05,.25,.13)},
                        {'text':'moon', 'bounding_rect':engine.rectangle(.3,.05,.5,.13)}]}
        words = list(word_targets(targets(self.display, [row]), [[(0,1),(2,6)]]))
        self.assertEqual([item.text for item in words], ['a moon','moon'])
        self.assertEqual(words[1].rect, area_rect(self.display,(.3,.05,.2,.08)))

    def test_relative_target_lookup_and_directional_navigation(self):
        rows = [{'text': line,'bounding_rect': engine.rectangle(.25, y, .35, y+.05)}
                for line,y in [('先生',.2), ('読む',.4)]]
        items = list(targets(self.display, rows))
        self.assertEqual([i.text for i in items], ['先生','生','読む','む'])
        self.assertTrue(items[0].rect.contains(QPoint(-940, 262)))
        self.assertEqual(area_rect(self.display,(.25,.2,.5,.6)).topLeft(), QPoint(-960,244))
        for index, direction, wanted in ((0,'right',1),(1,'right',0),(0,'down',2),(3,'up',1)):
            self.assertEqual(adjacent(items,items[index].rect.center(),items[index],direction),items[wanted])

    def test_vertical_and_clipped_targets(self):
        rows = [{'text': '「先生」', 'bounding_rect': engine.rectangle(.8,.1,.83,.7)},
                {'text': '別', 'bounding_rect':engine.rectangle(-.2,.1,-.1,.2)}]
        first, last = targets(self.display, rows)
        self.assertEqual(first.text,'先生」')
        self.assertTrue(first.vertical)
        self.assertEqual(adjacent([first,last],first.rect.center(),first,'down'),last)

    def test_each_word_has_an_offset_in_the_whole_scanned_line(self):
        words = [{'text': word,'bounding_rect':engine.rectangle(x,.3,x+.2,.35)}
                 for word,x in [('猫。',.1),('次の',.3),('猫。',.5)]]
        rows = [{'words':words,'bounding_rect':engine.rectangle(.1,.3,.7,.35)}]
        cats = [item for item in targets(self.display, rows) if item.text.startswith('猫')]
        self.assertEqual([(item.line_text,item.offset) for item in cats], [('猫。次の猫。',0),('猫。次の猫。',4)])


if __name__ == '__main__':
    unittest.main()
