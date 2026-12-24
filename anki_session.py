"""Anki collection operations used only inside the dedicated Anki application."""
import base64
from pathlib import Path
import re

from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest
from anki.scheduler_pb2 import CardAnswer
from anki.search_pb2 import SearchNode

from anki_card_content import PLAY


class ReviewSession:
    """One queue, owned and scheduled by the currently open private Anki profile."""

    def __init__(self, collection):
        self.col = collection
        self.serial = 0
        self.clear()

    def clear(self):
        self.ids = []
        self.current = self.presentation = None
        self.revealed = False

    def home(self):
        self.clear()
        tree = self.col.sched.deck_due_tree()
        decks = {}

        def add(node, prefix=''):
            name = prefix + node.name
            decks[name] = (node.new_count, node.learn_count, node.review_count)
            for child in node.children:
                add(child, name + '::')

        for deck in tree.children:
            if deck.deck_id == 1 and not deck.total_including_children and not deck.children:
                continue
            add(deck)
        dirty = bool(self.col.db.scalar(
            'SELECT EXISTS(SELECT 1 FROM revlog WHERE usn=-1) OR EXISTS(SELECT 1 FROM notes WHERE usn=-1)'))
        return dict(decks=decks, selected=self.col.decks.current()['name'], pending=dirty)

    def start(self, deck):
        self.clear()
        selected = self.col.decks.by_name(deck)
        if not selected:
            raise ValueError('Refresh the deck list and try again.')
        self.col.decks.select(selected['id'])
        return self.next_card()

    def next_card(self):
        from anki.cards import Card
        queue = self.col.sched.get_queued_cards()
        if not queue.cards:
            return None
        top = queue.cards[0]
        card = Card(self.col, backend_card=top.card)
        self.serial += 1
        self.current, self.presentation = card, top
        self.revealed = False
        labels = self.col.sched.describe_next_states(top.states)
        data = self.render(card)
        data['serial'] = self.serial
        data['ratings'] = list(zip(('again', 'hard', 'good', 'easy'), labels))
        card.start_timer()
        return data

    def reveal(self, serial):
        if self.current is None or serial != self.serial:
            raise ValueError('This card is no longer active.')
        self.revealed = True

    def rate(self, serial, rating):
        if not self.revealed or self.current is None or serial != self.serial:
            raise ValueError('This card is no longer active.')
        grades = (CardAnswer.AGAIN, CardAnswer.HARD, CardAnswer.GOOD, CardAnswer.EASY)
        if type(rating) is not int or not 0 <= rating < len(grades):
            raise ValueError('Choose one of the four ratings.')
        card, shown = self.current, self.presentation
        # Retire the presentation before committing the grade. A lost reply or
        # a failed render of the next card must never trigger a second review.
        self.clear()
        queue = self.col.sched.get_queued_cards()
        # Scheduling states include elapsed learning time. Compare the card
        # itself and grade with the exact intervals shown by Anki.
        if not queue.cards or queue.cards[0].card != shown.card:
            raise ValueError('The review queue changed. Reopen the deck.')
        answer = self.col.sched.build_answer(card=card, states=shown.states, rating=grades[rating])
        self.col.sched.answer_card(answer)
        return self.next_card()

    def search(self, deck, query):
        self.clear()
        if not deck and re.fullmatch(r'nid:[0-9]+', query):
            self.ids = self.col.find_cards(query)
            return self.browse(0) if self.ids else None
        if not self.col.decks.by_name(deck):
            raise ValueError('Refresh the deck list and try again.')
        try:
            filters = [SearchNode(deck=deck)]
            if query.strip():
                filters.append(query.strip())
            self.ids = self.col.find_cards(self.col.build_search_string(*filters))
        except Exception as exc:
            raise ValueError('Check your Anki search and try again.') from exc
        return self.browse(0) if self.ids else None

    def browse(self, index):
        if type(index) is not int or not 0 <= index < len(self.ids):
            raise ValueError('This card is no longer available.')
        return dict(index=index, total=len(self.ids),
                    card=self.render(self.col.get_card(self.ids[index])))

    def render(self, card):
        front, back = card.question(), card.answer()
        audio = {'q': card.question_av_tags(), 'a': card.answer_av_tags()}

        def media(match):
            side, i = match.groups()
            tags = audio[side]
            name = getattr(tags[int(i)], 'filename', '') if int(i) < len(tags) else ''
            return f'[sound:{name}]' if name else ''

        return dict(id=str(card.id), deck=self.col.decks.name(card.did), ordinal=card.ord,
                    front=PLAY.sub(media, front), back=PLAY.sub(media, back),
                    fields=dict(card.note().items()) if '[[type:' in front + back else {},
                    autoplay=card.autoplay(), replay_question=card.replay_question_audio_on_answer_side(),
                    audio={side: [tag.filename for tag in tags if hasattr(tag, 'filename')]
                           for side, tags in audio.items()})

    def import_deck(self, path):
        self.clear()
        path = Path(path)
        if not path.is_absolute() or path.suffix.lower() != '.apkg' or not path.is_file():
            raise ValueError('Choose an Anki deck package (.apkg).')
        request = ImportAnkiPackageRequest(
            package_path=str(path),
            options=ImportAnkiPackageOptions(with_scheduling=True, with_deck_configs=True))
        try:
            self.col.import_anki_package(request)
        except Exception as exc:
            raise ValueError('Unable to import this deck. Check that it is a valid .apkg file.') from exc
        return self.home()

    def choices(self, recent):
        decks = [d.name for d in self.col.decks.all_names_and_ids()]
        models = [m.name for m in self.col.models.all_names_and_ids()]
        deck = model = ''
        if recent:
            cards = self.col.card_ids_of_note(int(recent))
            if cards:
                card = self.col.get_card(cards[0])
                deck = self.col.decks.name(card.odid or card.did)
                model = card.note().note_type()['name']
        return dict(decks=decks, models=models, deck=deck, model=model)

    def fields(self, name):
        model = self.col.models.by_name(name)
        if not model:
            raise ValueError('Choose a note type in this collection under Dictionaries → Audio & Anki.')
        return self.col.models.field_names(model)

    def make_note(self, data):
        from anki.notes import NoteFieldsCheckResult

        deck = self.col.decks.by_name(data['deckName'])
        if not deck or deck.get('dyn'):
            raise ValueError('Choose a regular deck in this collection under Dictionaries → Audio & Anki.')
        fields = self.fields(data['modelName'])
        if not data['fields'].keys() <= set(fields):
            raise ValueError('Check the field mapping in Dictionaries → Audio & Anki.')
        note = self.col.new_note(self.col.models.by_name(data['modelName']))
        for name, value in data['fields'].items():
            note[name] = value
        note.tags = data['tags']
        check = note.fields_check()
        if check == NoteFieldsCheckResult.DUPLICATE:
            options = data['options']
            if not options['allowDuplicate']:
                scope = options['duplicateScope']
                if scope != 'deck' or self.col.find_notes(self.col.build_search_string(
                        SearchNode(deck=deck['name']),
                        SearchNode(dupe=dict(notetype_id=note.mid, first_field=note.fields[0])))):
                    raise ValueError('This note is already in Anki.')
        elif check != NoteFieldsCheckResult.NORMAL:
            raise ValueError('Check the first field and any cloze deletions in this note.')
        return note, deck['id']

    def check_note(self, data):
        self.make_note(data)

    def add_note(self, data):
        # Recheck after the optional recording was fetched. Another request
        # could have added the same expression in the meantime.
        note, deck_id = self.make_note(data)
        for clip in data.get('audio', []):
            if not re.fullmatch(r'ukijiten-[a-f0-9]{24}\.[a-z0-9]{2,5}', clip['filename']):
                raise ValueError('Invalid recording name.')
            audio = base64.b64decode(clip['data'], validate=True)
            name = self.col.media.write_data(clip['filename'], audio)
            for field in clip['fields']:
                note[field] += f'[sound:{name}]'
        self.col.add_note(note, deck_id)
        return str(note.id)
