"""Review and sync contract checks. No live Anki connection is used."""
import base64
from dataclasses import replace
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch

from anki_card_content import fill_markers
from anki_review import Card, Reviewer, rpc


def state(cid='11', side='question'):
    return {'active': True, 'side': side, 'stateToken': f'{cid}-{side}',
            'card': {'id': cid, 'deck': {'name': 'JP'}, 'templateIndex': 0, 'noteId': '10'},
            'rendered': {'cardId': cid, 'questionHtml': '火', 'answerHtml': 'fire',
                         'css': '.card {color: red}'},
            'answers': [{'rating': rating, 'label': label}
                        for rating, label in [('again', '1m'), ('hard', '6m'), ('good', '10m'), ('easy', '8d')]]}


def operation(method, status, **values):
    return {'method': method, 'operationId': 'operation-1', 'state': status, **values}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.progress = []
        self.review = Reviewer({'url': 'http://127.0.0.1:8765'}, self.progress.append)
        self.review.session = 'desktop'
        self.review.decks = ['JP']
        self.review.closed.wait = Mock()
        self.remote = self.enterContext(patch('anki_review.rpc'))
        self.legacy = self.enterContext(patch('anki_review.anki_request'))

    def test_native_scheduling_uses_offered_intervals_and_the_current_answer_token(self):
        self.remote.side_effect = [
            {'changed': True}, state(), {'changed': True}, state(side='answer'),
            operation('reviewer.answer', 'queued'),
            operation('reviewer.answer', 'succeeded', result={'cardId': '11', 'reviewId': '31'}),
            state('12')]
        front = self.review.start('JP')
        self.assertEqual(front.front, '火')
        self.assertEqual(front.ratings[-1], ('easy', '8d'))
        self.assertIn('red', front.css)
        with self.assertRaises(ValueError):
            self.review.rate('easy')
        answer = self.review.reveal()
        self.assertTrue(answer.revealed)
        with self.assertRaises(ValueError):
            self.review.rate('unavailable')
        self.assertEqual(self.review.rate('easy').id, '12')
        with self.assertRaises(ValueError):
            self.review.rate('easy')
        self.assertEqual(self.review.reviewed, 1)
        ratings = [c for c in self.remote.call_args_list if c.args[1] == 'reviewer.answer']
        self.assertEqual(len(ratings), 1)
        self.assertEqual(ratings[0].kwargs, {'rating': 'easy', 'stateToken': '11-answer', 'session': 'desktop'})
        self.legacy.assert_not_called()

    def test_ambiguous_submission_is_never_automatically_retried(self):
        self.review.card = Card.native(state(side='answer'))
        self.remote.side_effect = ValueError('disconnected')
        with self.assertRaisesRegex(ValueError, 'disconnected'):
            self.review.rate('again')
        with self.assertRaises(ValueError):
            self.review.rate('again')
        self.remote.assert_called_once()
        self.assertEqual(self.review.reviewed, 0)

    def test_switching_cards_in_anki_during_reveal_does_not_enable_a_rating(self):
        self.review.card = Card.native(state())
        self.remote.side_effect = [{'changed': True}, state('12', 'answer')]
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.review.reveal()
        self.assertIsNone(self.review.card)

    def test_sync_waits_for_a_confirmed_collection_and_never_chooses_full_upload(self):
        method = 'collection.sync'
        self.remote.side_effect = [operation(method, 'queued'), operation(method, 'waitingForUser'),
                                   operation(method, 'running'),
                                   operation(method, 'succeeded', result={'collectionComplete': True})]
        self.assertEqual(self.review.sync(), 'Synced')
        self.assertIn('Continue in Anki', self.progress[0])
        self.assertEqual([c.args[1] for c in self.remote.call_args_list],
                         ['collection.sync', 'operations.get', 'operations.get', 'operations.get'])
        self.assertTrue(self.remote.call_args_list[0].kwargs['includeMedia'])

    def test_sync_failure_and_cancellation_are_reported(self):
        method = 'collection.sync'
        for result in (operation(method, 'failed', error={'message': 'Unable to sync'}),
                       operation(method, 'cancelled', error={'message': 'Cancelled'}),
                       operation(method, 'succeeded', result={'collectionComplete': False})):
            self.remote.side_effect = [operation(method, 'queued'), result]
            with self.assertRaises(ValueError):
                self.review.sync()

    def test_browsing_fetches_only_one_page_and_rendered_card_at_a_time(self):
        self.remote.side_effect = [{'ids': ['11'], 'nextCursor': 'more'}, state()['card'], state()['rendered'],
                                   {'ids': ['12'], 'nextCursor': None}, state('12')['card'], state('12')['rendered']]
        self.assertEqual(self.review.search('JP', 'fire or ash'), 1)
        self.assertEqual(self.review.browse(0).back, 'fire')
        self.assertEqual(self.review.browse(1).id, '12')
        self.assertEqual(self.remote.call_args_list[0].kwargs['query'], 'deck:"JP" (fire or ash)')
        self.assertEqual(self.remote.call_args_list[3].kwargs['cursor'], 'more')
        self.assertIsNone(self.review.card)
        self.assertFalse(self.review.cursor)
        self.assertFalse(any('reviewer' in c.args[1] for c in self.remote.call_args_list))

    def test_classic_uses_the_actual_offered_button_numbers_and_checks_card(self):
        self.review.session = ''
        old = {'cardId': 10, 'ord': 1, 'reps': 0, 'question': 'a', 'answer': 'A',
               'buttons': [1, 3, 4], 'nextReviews': ['1m', '10m', '5d']}
        self.legacy.side_effect = [old, old, True, old, True, dict(old, cardId=11)]
        self.assertEqual(self.review.resume().ratings[1], ('good', '10m'))
        self.review.reveal()
        self.assertEqual(self.review.rate('good').id, '11')
        self.assertEqual(self.legacy.call_args_list[4].kwargs, {'ease': 3})
        self.review.card = replace(self.review.card, revealed=True)
        self.legacy.side_effect = [old]
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.review.rate('again')
        self.assertEqual([c.args[1] for c in self.legacy.call_args_list].count('guiAnswerCard'), 1)

    def test_classic_again_can_return_the_same_card_after_the_review_is_committed(self):
        self.review.session = ''
        gui = {'cardId': 10, 'question': 'a', 'answer': 'A', 'buttons': [1, 2, 3, 4]}
        before = [{'cardId': 10, 'ord': 1, 'reps': 0}]
        after = [{'cardId': 10, 'ord': 1, 'reps': 1}]
        self.legacy.side_effect = [
            gui, before, gui, before, True, gui, before, True,
            gui, before, gui, after,
        ]
        first = self.review.resume()
        self.assertEqual(first.ordinal, 1)
        self.review.reveal()
        repeated = self.review.rate('again')
        self.assertEqual(repeated.id, first.id)
        self.assertFalse(repeated.revealed)
        self.assertEqual(repeated.repetitions, 1)
        self.assertEqual(self.review.reviewed, 1)
        with self.assertRaises(ValueError):
            self.review.rate('again')
        # Another reviewer advanced this exact same card before our reveal.
        self.legacy.side_effect = [gui, [{'cardId': 10, 'ord': 1, 'reps': 2}]]
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.review.reveal()
        self.assertEqual([c.args[1] for c in self.legacy.call_args_list].count('guiAnswerCard'), 1)

    def test_classic_sync_acknowledgement_does_not_claim_completion(self):
        self.remote.return_value = None
        self.legacy.side_effect = [['JP'], 'test', 'test', None]
        self.assertEqual(self.review.connect(), ['JP'])
        self.assertIn('requested', self.review.sync())
        self.assertEqual(self.legacy.call_args.args[1], 'sync')

    def test_deck_list_matches_ankis_hidden_unused_default(self):
        meta = {'session': 'desktop', 'scheduler': 'fsrs', 'profile': 'Test'}
        default = {'id': '1', 'name': 'デフォルト'}
        other = {'id': '22', 'name': 'JP'}
        for records, ids, expected in (
            ([other, default], [], ['JP']),
            ([other, default], ['54'], ['JP', 'デフォルト']),
            ([default], [], ['デフォルト']),
            ([default, {'id': '23', 'name': 'デフォルト::Words'}], [], ['デフォルト', 'デフォルト::Words']),
        ):
            with self.subTest(decks=records, ids=ids):
                self.remote.side_effect = [meta, records, {'ids': ids}]
                self.assertEqual(self.review.connect(), expected)

    def test_counts_keep_learning_and_due_distinct_in_both_protocols(self):
        self.remote.return_value = {'new': 0, 'learning': 3, 'review': 12, 'total': 500}
        self.assertEqual(self.review.counts('JP'), (0, 3, 12))
        self.assertEqual(self.remote.call_args.kwargs['deck'], {'name': 'JP'})
        self.review.session = ''
        self.legacy.return_value = {'1': {'new_count': 1, 'learn_count': 2, 'review_count': 13}}
        self.assertEqual(self.review.counts('JP'), (1, 2, 13))
        self.legacy.return_value = {}
        self.assertIsNone(self.review.counts('JP'))

    def test_classic_unadvanced_card_cannot_be_rated_twice(self):
        self.review.session = ''
        gui = {'cardId': 11, 'question': 'a', 'answer': 'A', 'buttons': [1, 2, 3, 4], 'reps': 0}
        self.legacy.side_effect = lambda config, action, **params: gui if action == 'guiCurrentCard' else True
        self.review.resume()
        self.review.reveal()
        with self.assertRaisesRegex(ValueError, 'previous card'):
            self.review.rate('good')
        with self.assertRaises(ValueError):
            self.review.rate('good')
        self.assertEqual([c.args[1] for c in self.legacy.call_args_list].count('guiAnswerCard'), 1)

    def test_media_rejects_non_collection_paths(self):
        for name in ('', '..', '/tmp/a', '../a', r'..\a', 'http://example.com', 'a\x00b'):
            with self.assertRaises(ValueError):
                self.review.media(name)
        self.remote.assert_not_called()
        self.remote.return_value = {'data': base64.b64encode(b'font').decode()}
        self.assertEqual(self.review.media('字 体.otf'), b'font')

    def test_markers_follow_template_order_and_cloze_number(self):
        card = Card('12', 'JP', '[anki:play:q:0][[type:cloze:Text]]',
                    '[anki:play:a:0][anki:play:q:0][[type:cloze:Text]]', '', 1)
        fields = {'Audio': '[sound:back.ogg]', 'Word': '[sound:front.mp3]',
                  'Text': '{{c1::hello}} {{c2::world::hint}}'}
        ready = fill_markers(card, fields, ['{{Word}}', '{{FrontSide}}{{Audio}}'])
        self.assertTrue(ready.front.startswith('[sound:front.mp3]'))
        self.assertIn('input id="typeans"', ready.front)
        self.assertIn('[sound:back.ogg][sound:front.mp3]', ready.back)
        self.assertIn('world', ready.back)
        self.assertNotIn('hello', ready.back)


class TransportTests(unittest.TestCase):
    @patch('anki_review.request.build_opener')
    def test_rpc_credentials_and_body(self, client):
        client.return_value.open.return_value = BytesIO(b'{"jsonrpc":"2.0","id":1,"result":{"scheduler":"fsrs"}}')
        result = rpc({'url': 'http://localhost:8765/', 'key': 'test-only'}, 'collection.get')
        self.assertEqual(result['scheduler'], 'fsrs')
        req = client.return_value.open.call_args.args[0]
        self.assertEqual(req.full_url, 'http://localhost:8765/api/v1')
        self.assertEqual(req.get_header('Authorization'), 'Bearer test-only')
        self.assertNotIn('test-only', json.dumps(json.loads(req.data)))

    @patch('anki_review.request.build_opener')
    def test_only_initial_probe_can_fall_back_to_classic(self, client):
        client.return_value.open.side_effect = [BytesIO(b'{"error":"unsupported"}'), BytesIO(b'{}')]
        config = {'url': 'http://localhost:8765'}
        self.assertIsNone(rpc(config, 'collection.get'))
        with self.assertRaises(ValueError):
            rpc(config, 'reviewer.answer')
