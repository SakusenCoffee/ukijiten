"""Small Qt adapter for asynchronous pronunciation and dictionary mining."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import json
import base64
import sqlite3
from threading import Lock

from PySide6.QtCore import QObject, Signal, Slot

import word_audio as audio
from yomitan_profile import overlay_profile, with_pending_import


class WordActions(QObject):
    finished = Signal(str, str, object)

    def __init__(self, owner, directory):
        super().__init__(owner)
        self.owner = owner
        self.directory = directory
        self.cache = directory/'audio-index'
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='word')
        self.finished.connect(self.deliver)
        self.clips = OrderedDict()
        self.lock = Lock()
        self.closed = False

    def close(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)

    def request(self, token, action, raw):
        if self.closed:
            return
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError()
        except ValueError:
            return
        if action == 'browse':
            try:
                note = int(payload.get('note'))
                if not 0 < note < 2**53:
                    raise ValueError()
                self.owner.browse_anki_note(note)
                result = {}
            except (TypeError, ValueError) as exc:
                result = {'error': str(exc) or 'Invalid note.'}
            self.owner.bridge.word_reply.emit(token, json.dumps(result))
            return
        reviewer = None
        if action in ('choices', 'fields', 'add'):
            pane = self.owner.anki_pane()
            reviewer = pane.reviewer
            if pane.away():
                pane.idle.start()
        recent = None
        if action in ('choices', 'add'):
            row = self.owner.stats_store.db.execute(
                'SELECT note_id FROM ocr_mined_words ORDER BY captured DESC LIMIT 1').fetchone()
            recent = row[0] if row else None
        if action == 'add':
            context = payload.get('context')
            if isinstance(context, str) and context in self.owner.screen_ocr.overlay_contexts:
                selected = self.owner.screen_ocr.overlay_contexts[context]
                payload['sentence'], payload['sentence_offset'] = selected.sentence(
                    str(payload.get('term') or ''), str(payload.get('reading') or ''))
            else:
                payload.pop('context', None)
        config = dict(self.owner.dictionary_sources.values['anki'])
        future = self.pool.submit(self.execute, action, payload, config, recent,
                                  self.owner.detail_database_path, reviewer)
        def done(task):
            if not self.closed and not task.cancelled():
                try:
                    self.finished.emit(token, action, task)
                except RuntimeError:
                    pass  # Window closed while the request was finishing.
        future.add_done_callback(done)

    def execute(self, action, payload, config, recent, database, reviewer=None):
        if action == 'index':
            return {'message': audio.index_directory(self.cache, payload['path'])}
        profile = with_pending_import(self.directory, overlay_profile())
        values, formats, anki = audio.resolved_settings(self.directory, config, profile)
        if action == 'settings':
            return {'values': values, 'formats': formats}
        private = reviewer if values['anki_target'] == 'private' else None
        if action in ('choices', 'fields', 'add') and values['anki_target'] == 'private' and not private:
            raise ValueError('The UkiAnki collection is unavailable.')

        def model_fields(model):
            if private:
                return private.request('fields', model)
            return audio.anki_request(anki, 'modelFieldNames', modelName=model)

        if action == 'choices':
            return audio.card_choices(anki, recent, values, private=private)
        if action == 'fields':
            return {'fields': audio.suggest_fields(model_fields(payload['model']))}
        term = payload['term'].strip()
        reading = payload.get('reading', '').strip()
        if not term:
            raise ValueError('Select a word.')
        if action == 'list':
            clips, warnings = audio.find_clips(values, self.cache, term, reading)
            with self.lock:
                for clip in clips:
                    self.clips[clip.key] = (term, reading, clip)
                    self.clips.move_to_end(clip.key)
                while len(self.clips) > 500:
                    self.clips.popitem(last=False)
            return {'clips': [clip.public() for clip in clips], 'warnings': warnings}

        def recording():
            wanted = payload.get('clip')
            if wanted:
                with self.lock:
                    choice = self.clips.get(wanted)
                if choice and choice[:2] == (term, reading):
                    return audio.clip_data(choice[2])
            clips, _ = audio.find_clips(values, self.cache, term, reading, first_only=not wanted)
            if wanted:
                clips = [clip for clip in clips if clip.key == wanted]
                if not clips:
                    raise ValueError('This recording is unavailable. Choose another recording.')
            if not clips:
                return None
            try:
                return audio.clip_data(clips[0])
            except (OSError, ValueError):
                if not wanted:
                    alternatives, _ = audio.find_clips(values, self.cache, term, reading)
                    for clip in alternatives[1:]:
                        try:
                            return audio.clip_data(clip)
                        except (OSError, ValueError):
                            continue
                raise ValueError('Could not load this recording.') from None

        if action == 'play':
            data = recording()
            if not data:
                raise ValueError('No recording found. Check Audio in Dictionaries.')
            raw, ext = data
            mime = {'.opus': 'ogg', '.mp3': 'mpeg', '.m4a': 'mp4'}.get(ext, ext[1:])
            return {'src': 'data:audio/' + mime + ';base64,' + base64.b64encode(raw).decode('ascii')}
        if action == 'add':
            if not (values['deck'] and values['model'] and values['fields']):
                choices = audio.card_choices(anki, recent, values, private=private)
                if not (choices['deck'] and choices['model']):
                    raise ValueError('Choose a deck and note type in Dictionaries → Audio & UkiAnki.')
                fields = model_fields(choices['model'])
                values.update(model=choices['model'], deck=choices['deck'], fields=audio.suggest_fields(fields))
            payload.update(audio.note_metadata(database, term, reading, values['fields']))
            result = audio.add_word(anki, values, payload, recording, private=private)
            result['target'] = values['anki_target']
            if private:
                result['reviewer'] = private
            if payload.get('context'):
                result['mined'] = {'context': payload['context'], 'term': term, 'reading': reading,
                                   'noteId': int(result['note'])}
            return result
        raise ValueError('Unknown word action.')

    @Slot(str, str, object)
    def deliver(self, token, action, task):
        if self.closed:
            return
        try:
            result = task.result()
            reviewer = result.pop('reviewer', None)
            if reviewer:
                pane = self.owner.anki_reviewer
                if not pane or pane.reviewer is not reviewer:
                    raise ValueError('The learner changed. Check the previous collection.')
                pane.note_added()
            if result.get('mined'):
                self.owner.screen_ocr.record_mined_word(result.pop('mined'))
        except ValueError as exc:
            result = {'error': str(exc)[:300]}
        except (OSError, ImportError, RuntimeError, sqlite3.Error):
            result = {'error': 'Audio or Anki is unavailable. Check Audio & UkiAnki in Dictionaries.'}
        except (IndexError, TypeError, KeyError, AttributeError):
            result = {'error': 'Check the source and field settings in Dictionaries → Audio & UkiAnki.'}
        self.owner.bridge.word_reply.emit(token, json.dumps(result, ensure_ascii=False))
