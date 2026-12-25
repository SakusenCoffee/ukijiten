"""Anki's bundled deck editor, backed by the isolated learner collection.

Only imported in the Anki runtime. The options page receives its own small
subset of Anki's protobuf interface, never a connection to Anki's web server.
"""
import base64

from anki import decks_pb2, generic_pb2
from anki.deck_config_pb2 import UpdateDeckConfigsRequest, UpdateDeckConfigsMode


# No arbitrary backend method dispatch. In particular the editor cannot
# read profile storage, log in, run a sync, or change the open collection.
READS = {
    'i18nResources': 'i18n_resources_raw',
    'getDeckNames': 'get_deck_names_raw',
    'getConfigBool': 'get_config_bool_raw',
    'getIgnoredBeforeCount': 'get_ignored_before_count_raw',
    'getRetentionWorkload': 'get_retention_workload_raw',
    'computeFsrsParams': 'compute_fsrs_params_raw',
    'computeOptimalRetention': 'compute_optimal_retention_raw',
    'evaluateParamsLegacy': 'evaluate_params_legacy_raw',
    'getOptimalRetentionParameters': 'get_optimal_retention_parameters_raw',
    'simulateFsrsReview': 'simulate_fsrs_review_raw',
    'simulateFsrsWorkload': 'simulate_fsrs_workload_raw',
}
COMPUTE_ALL = UpdateDeckConfigsMode.UPDATE_DECK_CONFIGS_MODE_COMPUTE_ALL_PARAMS


class DeckOptions:
    def __init__(self, collection):
        self.col = collection
        self.did = 0

    def open(self, name):
        deck = self.col.decks.by_name(name)
        if not deck:
            raise ValueError('This deck is no longer available.')
        self.did = deck['id']
        if deck.get('dyn'):
            return self.filtered()
        return {'id': str(self.did)}

    def request(self, did, method, encoded):
        if not self.did or did != str(self.did):
            raise ValueError('Reopen the options for this deck.')
        data = base64.b64decode(encoded, validate=True)
        reply = b''
        saved = close = False
        if method == 'getDeckConfigsForUpdate':
            if decks_pb2.DeckId.FromString(data).did != self.did:
                raise ValueError('Wrong deck selected.')
            reply = self.col.decks.get_deck_configs_for_update(self.did).SerializeToString()
        elif method == 'updateDeckConfigs':
            request = UpdateDeckConfigsRequest.FromString(data)
            if request.target_deck_id != self.did:
                raise ValueError('Wrong deck selected.')
            # Includes preset creation/removal, per-deck and today-only limits,
            # all subdeck modes, FSRS rescheduling and custom scheduling.
            self.col.decks.update_deck_configs(request)
            saved = True
            close = request.mode != COMPUTE_ALL
        elif method in READS:
            reply = getattr(self.col._backend, READS[method])(data)
        elif method == 'openLink':
            url = generic_pb2.String.FromString(data).val
            if url.startswith('https://'):
                return {'link': url}
        else:
            raise ValueError('Unsupported deck editor action.')
        return dict(body=base64.b64encode(reply).decode('ascii'), close=close, saved=saved)

    def orders(self):
        order = decks_pb2.Deck.Filtered.SearchTerm.Order
        hidden = set() if self.col.get_config('fsrs') else {
            order.RETRIEVABILITY_ASCENDING, order.RETRIEVABILITY_DESCENDING}
        return [(i, label) for i, label in enumerate(self.col.sched.filtered_deck_order_labels())
                if i not in hidden]

    def filtered(self):
        deck = self.col.sched.get_or_create_filtered_deck(self.did)
        config = deck.config
        return dict(id=str(self.did), filtered=True, name=deck.name, orders=self.orders(),
                    terms=[dict(search=t.search, limit=t.limit, order=t.order)
                           for t in config.search_terms],
                    reschedule=config.reschedule,
                    preview=[config.preview_again_secs, config.preview_hard_secs, config.preview_good_secs])

    def update_filtered(self, data):
        current = self.col.decks.get(self.did, default=False)
        if not current or not current.get('dyn') or data.get('id') != str(self.did):
            raise ValueError('Reopen the filtered deck.')
        deck = self.col.sched.get_or_create_filtered_deck(self.did)
        config = deck.config
        orders = dict(self.orders())
        terms = data.get('terms', [])
        preview = data.get('preview', [])
        name = data.get('name', '').strip()
        if (not name or not 1 <= len(terms) <= 2 or type(data.get('reschedule')) is not bool
                or len(preview) != 3 or any(type(s) is not int or not 0 <= s <= 99999 for s in preview)):
            raise ValueError('Check the deck name, filters and preview delays.')
        other = self.col.decks.by_name(name)
        if other and other['id'] != self.did:
            raise ValueError('That deck name is already in use.')
        deck.name = name
        config.reschedule = data['reschedule']
        del config.delays[:]
        del config.search_terms[:]
        for term in terms:
            if (term.get('order') not in orders or not isinstance(term.get('search'), str)
                    or type(term.get('limit')) is not int or not 1 <= term['limit'] <= 99999):
                raise ValueError('Choose an order and a card limit between 1 and 99999.')
            config.search_terms.add(search=term['search'], limit=term['limit'], order=term['order'])
        config.preview_again_secs, config.preview_hard_secs, config.preview_good_secs = preview
        self.col.sched.add_or_update_filtered_deck(deck)
        return self.col.decks.name(self.did)
