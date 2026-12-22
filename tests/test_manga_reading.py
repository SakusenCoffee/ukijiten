import unittest

from manga_reading import MangaReadingHistory


class MangaReadingHistoryTests(unittest.TestCase):
    def setUp(self):
        self.history = MangaReadingHistory()

    def test_scrolling_only_records_new_dialogue(self):
        top = 'スカートの長さが気になる'
        middle = 'なんでタイツを履くんだよ'
        bottom = '今から学校に行くところです'
        self.assertEqual(self.history.new_text(top + '\n' + middle), top + '\n' + middle)
        self.assertEqual(self.history.new_text(middle + '？\n' + bottom), bottom)
        self.assertEqual(self.history.new_text(top + '\n' + middle), '')

    def test_clipped_dialogue_counts_only_newly_visible_characters(self):
        self.assertEqual(self.history.new_text('今から学校に行く'), '今から学校に行く')
        self.assertEqual(self.history.new_text('今から学校に行くところです'), 'ところです')
        self.assertEqual(self.history.new_text('学校に行くところ'), '')

    def test_shifted_crop_ignores_overlap(self):
        self.history.new_text('おはようございます')
        self.assertEqual(self.history.new_text('ございます先生'), '先生')

    def test_ocr_noise_and_reflow(self):
        self.history.new_text('この本を最後まで読む\n昨日はとても忙しかった')
        self.assertEqual(self.history.new_text('この本を最語まで読む'), '')
        self.assertEqual(self.history.new_text('この本を最後まで読む昨日はとても忙しかった'), '')

    def test_different_dialogue_still_counts(self):
        self.history.new_text('学校に行く')
        self.assertEqual(self.history.new_text('学校で勉強する'), '学校で勉強する')
