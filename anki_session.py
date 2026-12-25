"""Anki collection operations used only inside the dedicated Anki application."""
import base64
from datetime import date, datetime, timedelta
from pathlib import Path
import re

from anki.consts import REVLOG_RESCHED
from anki.import_export_pb2 import ImportAnkiPackageOptions, ImportAnkiPackageRequest
from anki.scheduler_pb2 import CardAnswer
from anki.search_pb2 import SearchNode
from anki.utils import ids2str

from anki_card_content import PLAY
from anki_preferences import collection_values, review_values, update_collection


class ReviewSession:
    """One queue, owned and scheduled by the currently open private Anki profile."""

    def __init__(self, collection, profile_manager=None):
        self.col = collection
        self.pm = profile_manager
        self.serial = 0
        self.custom = None
        self.study_deck = ''
        self.reset_history()
        self.clear()

    def clear(self):
        if self.custom:
            self.custom.close()
            self.custom = None
        self.clear_card()

    def clear_card(self):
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
        # A full download can preserve -1 on configuration rows. Anki's
        # collection timestamps reflect whether anything has changed since
        # that sync and avoid scanning the complete review history.
        dirty = bool(self.col.db.scalar("""
            SELECT CASE WHEN ls > 0 THEN mod > ls OR scm > ls
                        ELSE EXISTS(SELECT 1 FROM notes) OR EXISTS(SELECT 1 FROM revlog)
                   END FROM col
        """))
        return dict(decks=decks, selected=self.col.decks.current()['name'], pending=dirty,
                    preferences=self.preferences())

    def preferences(self):
        values = collection_values(self.col)
        if self.pm:
            values.update(review_values(self.pm))
        return values

    def set_preference(self, name, value):
        if name == 'fourButtons' and type(value) is bool and self.pm:
            self.pm.profile['ukijitenFourButtons'] = value
            self.pm.save()
        else:
            update_collection(self.col, {name: value})
        return self.home()

    def select(self, deck):
        self.clear()
        self.reset_history()
        selected = self.col.decks.by_name(deck)
        if not selected:
            raise ValueError('Refresh the deck list and try again.')
        self.col.decks.select(selected['id'])
        return selected

    def overview(self, deck, action=''):
        from anki.collection import StripHtmlMode

        selected = self.select(deck)
        sched = self.col.sched
        if action == 'unbury':
            sched.unbury_deck(selected['id'])
        elif action == 'rebuild' and selected.get('dyn'):
            sched.rebuild_filtered_deck(selected['id'])
        elif action == 'empty' and selected.get('dyn'):
            sched.empty_filtered_deck(selected['id'])
        queue = sched.get_queued_cards()
        info = sched.congratulations_info()
        description = self.col._backend.strip_html(text=info.deck_description, mode=StripHtmlMode.NORMAL)
        counts = [queue.new_count, queue.learning_count, queue.review_count]
        return dict(counts=counts, summary=self.deck_summary(selected, counts),
                    description=description, available=bool(queue.cards),
                    buried=info.have_sched_buried or info.have_user_buried,
                    filtered=info.is_filtered_deck, limit=info.new_remaining or info.review_remaining,
                    nextLearn=info.secs_until_next_learn if info.learn_remaining else None)

    def deck_summary(self, deck, counts):
        """Read the overview only when opened. The scheduler owns today's queue."""
        ids = ids2str(self.col.decks.deck_and_child_ids(deck['id']))
        total, mature, young, unseen, buried, suspended = self.col.db.first(f"""
            SELECT count(*),
                   count(*) FILTER (WHERE queue = 2 AND ivl >= 21),
                   count(*) FILTER (WHERE queue IN (1, 3) OR (queue = 2 AND ivl < 21)),
                   count(*) FILTER (WHERE queue = 0),
                   count(*) FILTER (WHERE queue IN (-2, -3)),
                   count(*) FILTER (WHERE queue = -1)
              FROM cards WHERE did IN {ids}
        """)
        values = dict(new=counts[0], learning=counts[1], review=counts[2],
                      mature=mature, young=young, learned=mature + young,
                      unseen=unseen, buried=buried, suspended=suspended, total=total)
        # The two percentage columns include and exclude suspended cards.
        active = total - suspended
        rows = {key: [value, f'{value / total:.0%}' if total else '0%',
                      f'{value / active:.0%}' if active else '0%']
                for key, value in values.items()}
        rows['suspended'][2] = 'ignored'
        rows['total'][1:] = ['100%', '100%']

        # Use Anki's study-day boundary, including the hours after midnight
        # that still belong to the previous day. Revlog IDs are milliseconds.
        cutoff = datetime.fromtimestamp(self.col.sched.day_cutoff)
        today = cutoff - timedelta(days=1)
        monday = today - timedelta(days=today.weekday())
        elapsed, week = self.col.db.first(f"""
            SELECT coalesce(sum(r.time), 0),
                   coalesce(sum(r.time) FILTER (WHERE r.id >= ?), 0)
              FROM cards c JOIN revlog r ON r.cid = c.id
             WHERE c.did IN {ids} AND r.type < ? AND r.id < ?
        """, int(monday.timestamp() * 1000), REVLOG_RESCHED, int(cutoff.timestamp() * 1000))
        days, finish = self.completion_estimate(deck, unseen)
        return dict(rows=rows, days=days, finish=finish, totalMs=elapsed, weekMs=week)

    def completion_estimate(self, deck, unseen):
        """Estimate when the last new card will be introduced, without rescheduling."""
        limit = deck.get('newLimit')
        override = deck.get('newLimitToday')
        if override and override['today'] == self.col.sched.today:
            limit = override['limit']
        if limit is None:
            preset = self.col.decks.config_dict_for_deck_id(deck['id'])
            limit = preset.get('new', {}).get('perDay', 0)
        if unseen and not limit:
            return None, None
        days = (unseen + limit - 1) // limit if unseen else 0
        today = date.today()
        if days > (date.max - today).days:
            return days, None
        return days, (today + timedelta(days=days)).strftime('%d.%m.%Y')

    def start(self, deck):
        self.select(deck)
        self.study_deck = deck
        self.col.startTimebox()
        return self.next_card()

    def reset_history(self):
        # Anki owns the undo log, including FSRS, siblings and review times.
        # We only track which consecutive steps belong to this study session
        # and whether they contributed to the on-screen review count.
        self.history_step = None
        self.undoable = []
        self.redoable = []

    def history(self):
        if self.history_step is None:
            return {}
        status = self.col.undo_status()
        if status.last_step != self.history_step:
            # For example, a dictionary lookup may have added a note.
            self.reset_history()
            return {}
        return dict(deck=self.study_deck, step=self.history_step,
                    undo=bool(self.undoable and status.undo), redo=bool(self.redoable and status.redo))

    def record_review(self, operation, *, rated):
        before = self.col.undo_status().last_step
        if before != self.history_step:
            self.reset_history()
        operation()
        status = self.col.undo_status()
        if status.undo and status.last_step != before:
            self.history_step = status.last_step
            self.undoable.append(rated)
            self.redoable.clear()

    def change_review(self, action, step):
        history = self.history()
        if (action not in ('undo', 'redo') or not history.get(action)
                or type(step) is not int or step != self.history_step):
            raise ValueError('This review is no longer available.')
        self.clear_card()
        if action == 'undo':
            result = self.col.undo()
            self.redoable.append(self.undoable.pop())
            delta = -int(self.redoable[-1])
        else:
            result = self.col.redo()
            self.undoable.append(self.redoable.pop())
            delta = int(self.undoable[-1])
        self.history_step = result.new_status.last_step
        return dict(delta=delta, card=self.next_card())

    def next_card(self):
        from anki.cards import Card
        queue = self.col.sched.get_queued_cards()
        if not queue.cards:
            return None
        top = queue.cards[0]
        card = Card(self.col, backend_card=top.card)
        top.states.current.custom_data = top.card.custom_data
        if script := self.col.get_config('cardStateCustomizer'):
            if self.custom is None:
                from anki_scheduling import CustomScheduling
                self.custom = CustomScheduling()
            self.custom.apply(script, top)
        self.serial += 1
        self.current, self.presentation = card, top
        self.revealed = False
        labels = self.col.sched.describe_next_states(top.states)
        data = self.render(card)
        data['serial'] = self.serial
        data['remaining'] = [queue.new_count, queue.learning_count, queue.review_count]
        conf = self.col.decks.config_dict_for_deck_id(card.current_deck_id())
        data['timing'] = {key: conf.get(key) for key in (
            'maxTaken', 'timer', 'stopTimerOnAnswer', 'secondsToShowQuestion',
            'secondsToShowAnswer', 'waitForAudio', 'questionAction', 'answerAction')}
        data['ratings'] = list(zip(('again', 'hard', 'good', 'easy'), labels))
        card.start_timer()
        return data

    def reveal(self, serial):
        if self.current is None or serial != self.serial:
            raise ValueError('This card is no longer active.')
        self.revealed = True

    def rate(self, serial, rating):
        grades = (CardAnswer.AGAIN, CardAnswer.HARD, CardAnswer.GOOD, CardAnswer.EASY)
        if type(rating) is not int or not 0 <= rating < len(grades):
            raise ValueError('Choose one of the four ratings.')
        card, shown = self.take_answer(serial)
        answer = self.col.sched.build_answer(card=card, states=shown.states, rating=grades[rating])
        self.record_review(lambda: self.col.sched.answer_card(answer), rated=True)
        if elapsed := self.col.timeboxReached():
            return dict(timebox=dict(minutes=round(elapsed[0] / 60), cards=elapsed[1]))
        return self.next_card()

    def bury(self, serial):
        card, _ = self.take_answer(serial)
        self.record_review(lambda: self.col.sched.bury_cards([card.id]), rated=False)
        return self.next_card()

    def take_answer(self, serial):
        if not self.revealed or self.current is None or serial != self.serial:
            raise ValueError('This card is no longer active.')
        card, shown = self.current, self.presentation
        # Retire the presentation before committing the grade. A lost reply or
        # a failed render of the next card must never trigger a second review.
        self.clear_card()
        queue = self.col.sched.get_queued_cards()
        # Scheduling states include elapsed learning time. Compare the card
        # itself and grade with the exact intervals shown by Anki.
        if not queue.cards or queue.cards[0].card != shown.card:
            raise ValueError('The review queue changed. Reopen the deck.')
        return card, shown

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
            raise ValueError('Choose a note type in this collection under Dictionaries → Audio & UkiAnki.')
        return self.col.models.field_names(model)

    def make_note(self, data):
        from anki.notes import NoteFieldsCheckResult

        deck = self.col.decks.by_name(data['deckName'])
        if not deck or deck.get('dyn'):
            raise ValueError('Choose a regular deck in this collection under Dictionaries → Audio & UkiAnki.')
        fields = self.fields(data['modelName'])
        if not data['fields'].keys() <= set(fields):
            raise ValueError('Check the field mapping in Dictionaries → Audio & UkiAnki.')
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
                    raise ValueError('This note is already in UkiAnki.')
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
