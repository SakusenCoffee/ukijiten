"""Review through Anki Desktop, which owns scheduling and the collection."""
import base64
from dataclasses import dataclass, replace
import json
from threading import Event
import time
from urllib import request
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit

from anki_stats import anki_request
from anki_card_content import fill_markers, PLAY, TYPE
from stats_settings import validate_url


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        # The AnkiConnect bearer key belongs to one endpoint.
        return None


def rpc(config, method, **params):
    address = urlsplit(validate_url(config['url'], ('http', 'https'), 'AnkiConnect'))
    url = urlunsplit(address._replace(path=address.path.rstrip('/') + '/api/v1', fragment=''))
    headers = {'Content-Type': 'application/json'}
    if config.get('key'):
        headers['Authorization'] = 'Bearer ' + config['key']
    body = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}
    req = request.Request(url, json.dumps(body).encode(), headers)
    try:
        with request.build_opener(_NoRedirect).open(req, timeout=15) as reply:
            data = json.load(reply)
    except HTTPError as error:
        if error.code in (401, 403):
            raise ValueError('Check the AnkiConnect key in Anki settings.') from None
        if error.code in (400, 404, 405) and method == 'collection.get':
            return None  # Original AnkiConnect only understands the action protocol.
        raise ValueError('AnkiConnect unavailable') from None
    except (OSError, ValueError):
        raise ValueError('AnkiConnect unavailable') from None
    if not isinstance(data, dict) or data.get('jsonrpc') != '2.0':
        if method == 'collection.get':
            return None
        raise ValueError('Invalid AnkiConnect response.')
    if data.get('error'):
        if method == 'collection.get' and data['error'].get('code') == -32601:
            return None
        raise ValueError(error_message(data['error']))
    if data.get('id') != 1 or 'result' not in data:
        raise ValueError('Invalid AnkiConnect response.')
    return data['result']


def error_message(error):
    message = error.get('message') if isinstance(error, dict) else str(error)
    if isinstance(error, dict) and (error.get('data') or {}).get('type') == 'authenticationRequired':
        return 'Sign in to sync in Anki, then reconnect.'
    return 'AnkiConnect: ' + str(message or 'Operation failed.')


@dataclass(frozen=True)
class Card:
    id: str
    deck: str
    front: str
    back: str
    css: str
    ordinal: int
    ratings: tuple = ()
    token: str = ''
    revealed: bool = False
    eases: tuple = ()
    repetitions: int | None = None

    @classmethod
    def native(cls, state):
        if not state.get('active') or state.get('side') not in ('question', 'answer'):
            return None
        card = state['card']
        html = state['rendered']
        if not state.get('stateToken') or html['cardId'] != card['id']:
            raise ValueError('Anki changed cards. Refresh to continue.')
        ratings = tuple((item['rating'], item['label']) for item in state['answers'])
        return cls(card['id'], card['deck']['name'], html['questionHtml'], html['answerHtml'],
                   html['css'], card['templateIndex'], ratings, state['stateToken'],
                   state['side'] == 'answer')

    @classmethod
    def classic(cls, data):
        buttons = data.get('buttons', [])
        labels = data.get('nextReviews') or []
        names = {2: ('again', 'good'), 3: ('again', 'good', 'easy'),
                 4: ('again', 'hard', 'good', 'easy')}.get(len(buttons), ())
        ratings = tuple((name, labels[i] if i < len(labels) else '') for i, name in enumerate(names))
        return cls(str(data['cardId']), data.get('deckName', ''), data['question'], data['answer'],
                   data.get('css', ''), data.get('ord', 0), ratings, eases=tuple(buttons),
                   repetitions=data.get('reps'))


class Reviewer:
    """Serialize UI operations on a worker. Only read-only operations can be retried."""

    def __init__(self, config, progress=lambda message: None):
        self.config = config
        self.progress = progress
        self.closed = Event()
        self.session = ''
        self.profile = ''
        self.decks = []
        self.card = None
        self.browse_ids = []
        self.cursor = None
        self.templates = {}
        self.reviewed = 0

    def classic(self, action, **params):
        return anki_request(self.config, action, **params)

    def call(self, method, **params):
        """Wait for completion, including Anki's own full-sync choice when needed."""
        result = rpc(self.config, method, session=self.session, **params)
        if not isinstance(result, dict) or not result.get('operationId'):
            return result
        operation = result['operationId']
        sync = method == 'collection.sync'
        deadline = time.monotonic() + (900 if sync else 45)
        last_state = None
        while time.monotonic() < deadline and not self.closed.is_set():
            status = rpc(self.config, 'operations.get', operationId=operation)
            if status.get('method') != method or status.get('operationId') != operation:
                raise ValueError('Unexpected AnkiConnect operation.')
            state = status['state']
            if state == 'succeeded':
                return status['result']
            if state in ('cancelled', 'failed'):
                raise ValueError(error_message(status.get('error')))
            if state != last_state and sync:
                self.progress('Continue in Anki to finish syncing.' if state == 'waitingForUser' else 'Syncing…')
            last_state = state
            self.closed.wait(.35 if sync else .045)
        raise ValueError('Check the result in Anki before trying again.')

    def connect(self):
        self.card = None
        self.browse_ids.clear()
        self.cursor = None
        self.templates.clear()
        self.profile = ''
        meta = rpc(self.config, 'collection.get')
        if meta is None:
            self.session = ''
            self.decks = self.classic('deckNames')
            try:
                self.profile = self.classic('getActiveProfile') or ''
            except ValueError:
                pass  # Older add-ons do not expose the profile name.
        else:
            self.session = meta['session']
            records = self.call('decks.list')
            self.decks = [deck['name'] for deck in records]
            # The scheduler omits an unused default deck when others exist.
            # Match by Anki's stable ID so localized names work as well.
            default = next((d['name'] for d in records if str(d.get('id')) == '1'), None)
            if (default and len(records) > 1 and
                    not any(name.startswith(default + '::') for name in self.decks)):
                try:
                    unused = not self.call('cards.search', query='did:1', limit=1)['ids']
                except ValueError:
                    unused = False
                if unused:
                    self.decks.remove(default)
        if not self.decks:
            raise ValueError('Open a collection in Anki and refresh.')
        return sorted(self.decks, key=str.casefold)

    def counts(self, deck):
        if self.session:
            data = self.call('decks.getCounts', deck={'name': deck})
            return data['new'], data['learning'], data['review']
        if deck not in self.decks:
            raise ValueError('Choose an Anki deck.')
        try:
            stats = self.classic('getDeckStats', decks=[deck])
            data = next(iter(stats.values()))
            return data['new_count'], data['learn_count'], data['review_count']
        except (StopIteration, KeyError, ValueError):
            # The older interface does not always provide deck counts.
            return None

    def _content(self, card, data):
        if not card or not any(pattern.search(side) for pattern in (PLAY, TYPE)
                               for side in (card.front, card.back)):
            return card
        if self.session:
            note = self.call('notes.get', id=data['noteId'])
            fields = note['fields']
            model = note['noteType']['name']
        else:
            fields = {key: value.get('value', '') for key, value in data.get('fields', {}).items()}
            model = data.get('modelName')
        if model and model not in self.templates and (PLAY.search(card.front) or PLAY.search(card.back)):
            if self.session:
                types = self.call('noteTypes.get', noteType={'name': model})['templates']
                self.templates[model] = [(t['questionHtml'], t['answerHtml']) for t in types]
            else:
                types = self.classic('modelTemplates', modelName=model)
                self.templates[model] = [(t['Front'], t['Back']) for t in types.values()]
        variants = self.templates.get(model) or [()]
        return fill_markers(card, fields, variants[min(card.ordinal, len(variants)-1)])

    def current(self, *, content=True):
        if self.session:
            state = self.call('reviewer.get')
            card = Card.native(state)
            return self._content(card, state.get('card')) if content else card
        try:
            data = self.classic('guiCurrentCard')
        except ValueError as error:
            if any(text in str(error).lower() for text in ('review is not currently active',
                                                          'reviewer is not available', 'not reviewing')):
                return None
            raise
        if not data:
            return None
        # guiCurrentCard often omits both the repetition count and the template
        # ordinal. A single-card read lets us distinguish consecutive reviews
        # of the same learning card, and render the correct cloze or reverse.
        if 'reps' not in data:
            info = self.classic('cardsInfo', cards=[data['cardId']])
            if not info or not info[0] or str(info[0].get('cardId')) != str(data['cardId']):
                raise ValueError('The card in Anki changed. Refresh to continue.')
            data = {**info[0], **data}
        card = Card.classic(data)
        return self._content(card, data) if content else card

    def _wait_for_card(self, previous=None):
        self.card = None
        # The GUI can still be moving to the next card after the scheduler committed.
        # Operation-aware servers confirm completion after the scheduler has
        # advanced. Legacy add-ons can acknowledge the request before that.
        attempts = 3 if self.session else 12
        for attempt in range(attempts):
            if self.closed.is_set():
                return None
            current = self.current()
            if current and (not previous or current.id != previous.id or
                            (self.session and not current.revealed) or
                            (previous.repetitions is not None and current.repetitions == previous.repetitions + 1)):
                self.card = current
                return current
            if attempt + 1 < attempts:
                self.closed.wait(.075)
        if current:
            raise ValueError('Anki is still showing the previous card. Refresh to continue.')
        return None

    def start(self, deck):
        if deck not in self.decks:
            raise ValueError('Choose an Anki deck.')
        self.reviewed = 0
        self.browse_ids.clear()
        self.card = None
        # Enter the requested queue explicitly. The caller offers a separate Resume
        # action so a user can also continue the precise queue open on the desktop.
        if self.session:
            self.call('application.navigate', view='review', deck={'name': deck})
        elif not self.classic('guiDeckReview', name=deck):
            raise ValueError('Unable to open this deck in Anki.')
        return self._wait_for_card()

    def resume(self):
        self.reviewed = 0
        self.browse_ids.clear()
        self.card = self.current()
        return self.card

    def _check_classic(self, card):
        if self.profile and self.classic('getActiveProfile') != self.profile:
            raise ValueError('The Anki profile changed. Refresh to continue.')
        current = self.current(content=False)
        if (not current or current.id != card.id or current.eases != card.eases
                or current.repetitions != card.repetitions):
            raise ValueError('The card in Anki changed. Refresh to continue.')

    def reveal(self):
        card = self.card
        if not card or card.revealed:
            raise ValueError('Show a question first.')
        self.card = None
        if self.session:
            self.call('reviewer.showAnswer', stateToken=card.token)
            shown = self.current()
            if not shown or not shown.revealed or shown.id != card.id:
                raise ValueError('The card in Anki changed. Refresh to continue.')
            self.card = shown
        else:
            self._check_classic(card)
            if not self.classic('guiShowAnswer'):
                raise ValueError('Unable to reveal the answer in Anki.')
            self.card = replace(card, revealed=True)
        return self.card

    def rate(self, rating):
        card = self.card
        if not card or not card.revealed or rating not in dict(card.ratings):
            raise ValueError('Show the answer and choose one of the available ratings.')
        # Never retry an answer after a transport failure, even if the result is unknown.
        self.card = None
        if self.session:
            result = self.call('reviewer.answer', stateToken=card.token, rating=rating)
            if result.get('cardId') != card.id:
                raise ValueError('Check the review in Anki before continuing.')
        else:
            self._check_classic(card)
            ease = card.eases[list(dict(card.ratings)).index(rating)]
            if not self.classic('guiAnswerCard', ease=ease):
                raise ValueError('Anki did not accept that rating. Refresh to continue.')
        self.reviewed += 1
        return self._wait_for_card(card)

    def replay(self):
        if not self.card:
            return
        if self.session:
            self.call('reviewer.playAudio', stateToken=self.card.token)
        else:
            self._check_classic(self.card)
            self.classic('guiPlayAudio')

    def sync(self):
        self.card = None
        self.browse_ids.clear()
        if self.session:
            result = self.call('collection.sync', includeMedia=True)
            if not result.get('collectionComplete'):
                raise ValueError('Check the sync status in Anki.')
            return 'Synced'
        if self.profile and self.classic('getActiveProfile') != self.profile:
            raise ValueError('The Anki profile changed. Refresh to continue.')
        if self.classic('sync') is False:
            raise ValueError('Anki did not start syncing.')
        # Legacy AnkiConnect acknowledges submission, not necessarily completion.
        return 'Sync requested. Check Anki for completion.'

    def search(self, deck, query):
        self.card = None
        if deck not in self.decks:
            raise ValueError('Choose an Anki deck.')
        name = deck.replace('\\', '\\\\').replace('"', '\\"')
        query = query.strip()
        self.query = f'deck:"{name}"' + (f' ({query})' if query else '')
        if self.session:
            self.browse_ids.clear()
            self.cursor = None
            self._more()
        else:
            self.browse_ids = self.classic('findCards', query=self.query)
        return len(self.browse_ids)

    def _more(self):
        params = {'cursor': self.cursor} if self.cursor else {}
        page = self.call('cards.search', query=self.query, limit=256, **params)
        self.browse_ids.extend(page['ids'])
        self.cursor = page['nextCursor']

    def browse(self, index):
        if index == len(self.browse_ids) and self.cursor:
            self._more()
        if not 0 <= index < len(self.browse_ids):
            raise ValueError('Select a card.')
        if self.session:
            cid = self.browse_ids[index]
            data = self.call('cards.get', id=cid)
            html = self.call('cards.render', id=cid)
            card = Card(cid, data['deck']['name'], html['questionHtml'], html['answerHtml'],
                        html['css'], data['templateIndex'])
            return self._content(card, data)
        info = self.classic('cardsInfo', cards=[self.browse_ids[index]])
        if not info or not info[0]:
            raise ValueError('This card is unavailable. Refresh to continue.')
        return self._content(Card.classic(info[0]), info[0])

    def media(self, filename):
        if (not filename or filename in ('.', '..') or len(filename) > 255
                or any(char in filename for char in ('/', '\\', '\0', ':'))):
            raise ValueError('Invalid media filename.')
        if self.session:
            value = self.call('media.get', filename=filename)['data']
        else:
            value = self.classic('retrieveMediaFile', filename=filename)
        if not isinstance(value, str) or len(value) > 32 * 1024 * 1024:
            raise ValueError('Media unavailable or too large.')
        return base64.b64decode(value, validate=True)
