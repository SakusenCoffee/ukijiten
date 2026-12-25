import base64
import json
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
from unittest.mock import patch

import word_audio as audio
import yomitan_profile as profiles
from mining_sentence import MiningContext, sentence_stops


def varint(value):
    if value < 128:
        return bytes([value])
    return bytes([128 | (value & 127)]) + varint(value >> 7)


def journal(payload, sequence=1):
    data = json.dumps(json.dumps({'profileCurrent': 0, 'profiles': [{'options': payload}]})).encode()
    raw = struct.pack('<QI', sequence, 1) + b'\x01\x07options' + varint(len(data)) + data
    parts = []
    while raw:
        kind = (3 if parts else 2) if len(raw) > 32761 else (4 if parts else 1)
        part, raw = raw[:32761], raw[32761:]
        parts.append(struct.pack('<IHB', 0, len(part), kind) + part)
    return b''.join(parts)


class WordAudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root/'index'
        self.bank = self.root/'collection'
        self.bank.mkdir()
        self.config = {'enabled': True, 'backend': 'connect', 'key': 'sample-key', 'url': 'http://localhost:8765'}
        self.profile = {'anki': {'cardFormats': [{'deck': 'Words', 'type': 'term', 'name': 'Expression',
            'model': 'Terms', 'fields': {'Word': {'value': '{expression}'}, 'Sound': {'value': '{audio}'},
            'Reading': '{reading}', 'Definition': '{single-glossary-other}', 'Sentence': '{cloze-prefix}<b>{cloze-body}</b>{cloze-suffix}'}}]}}
        self.entry = {'term': '読む', 'reading': 'よむ', 'glossary': '<read>\nto read'}
        self.prefs = audio.resolved_settings(self.root, self.config, self.profile)[0]
        self.prefs['sources'] = [{'name': 'Local', 'type': 'folder', 'path': str(self.bank), 'enabled': True}]

    def test_preferences_inherit_and_override(self):
        self.assertTrue(self.prefs['addon'])
        self.assertEqual(self.prefs['model'], 'Terms')
        self.assertNotIn('sample-key', json.dumps(self.prefs))
        self.prefs.update(addon=False, follow=False, deck='Override')
        audio.save_preferences(self.root, self.prefs)
        saved, formats, _ = audio.resolved_settings(self.root, self.config, self.profile)
        self.assertEqual(saved['deck'], 'Override')
        self.assertEqual(formats[0]['deck'], 'Words')
        self.assertFalse(saved['addon'])
        self.assertNotIn('sample-key', (self.root/'word-audio.json').read_text())

    def test_destination_survives_other_settings_profile_changes_and_reloads(self):
        self.assertEqual(self.prefs.pop('anki_target'), 'private')
        for choice in ('connect', 'private', 'connect'):
            audio.update_preferences(self.root, {'anki_target': choice}, self.config)
            audio.update_preferences(self.root, self.prefs, self.config)
            saved = audio.resolved_settings(self.root, {'backend':'private'}, self.profile)[0]
            self.assertEqual(saved['anki_target'], choice)
            self.assertEqual(saved['deck'], 'Words')
            self.assertEqual(saved['sources'], self.prefs['sources'])
        with self.assertRaises(ValueError):
            audio.update_preferences(self.root, {'anki_target': 'unknown'}, self.config)
        self.assertEqual(audio.load_preferences(self.root, False)['anki_target'], 'connect')

    def test_fragmented_settings_and_incomplete_last_record(self):
        path = self.root/'0001.log'
        data = journal({**self.profile, 'large': 'x'*98000}) + journal({'anki': {}}, 2)[:-20]
        path.write_bytes(data)
        profile = profiles.profile_in(self.root)
        self.assertEqual(profile['anki'], self.profile['anki'])
        self.assertEqual(path.read_bytes(), data)

    def test_overriding_one_field_keeps_the_original_connection_and_duplicate_policy(self):
        self.profile['anki'].update(server='http://localhost:8888/', apiKey='test',
                                    duplicateScope='deck', checkForDuplicates=True)
        inherited, _, _ = audio.resolved_settings(self.root, self.config, self.profile)
        inherited.update(follow=False, tags='edited', fields={
            'Word': '{expression}', 'Pitch': '{pitch-accent-categories}',
            'Frequency': '{frequency-harmonic-rank}', 'Other': '{extension-only}'})
        audio.save_preferences(self.root, inherited)
        settings, _, connection = audio.resolved_settings(self.root, self.config, self.profile)
        self.assertEqual(connection['url'], 'http://localhost:8888')
        self.assertEqual(connection['key'], 'test')
        self.assertNotIn('test', (self.root/'word-audio.json').read_text())
        entry = dict(self.entry, frequencies={'A': '100', 'B': '300㋕'},
                     pitches=[(0, '<svg></svg>'), (1, '<svg></svg>'), (2, '<svg></svg>')])
        note = audio.make_note(settings, entry)
        self.assertEqual(note['options'], {'allowDuplicate': False, 'duplicateScope': 'deck'})
        self.assertEqual(note['tags'], ['edited'])
        self.assertEqual(note['fields']['Frequency'], '150')
        self.assertEqual(note['fields']['Pitch'], 'heiban,atamadaka,odaka')
        self.assertEqual(note['fields']['Other'], '')

    def test_legacy_format_and_export(self):
        settings = {'profiles': [{'options': {'anki': {'terms': {'deck': 'Test', 'model': 'Basic',
                    'fields': {'Front': '{expression}', 'Back': '{glossary}'}}}}}]}
        fmt = profiles.term_formats(profiles.parse_profile(json.dumps(settings)))[0]
        self.assertEqual(fmt['model'], 'Basic')
        self.assertEqual(fmt['fields']['Back'], '{glossary}')

    def test_browser_export_shares_active_anki_mapping_and_sentence_rules_only(self):
        self.profile['anki'].update(tags=['from-browser'], enable=True, server='http://example.invalid',
                                    apiKey='test-secret', fieldTemplates='custom template')
        self.profile['sentenceParsing'] = {
            'scanExtent': 180, 'terminationCharacterMode': 'custom',
            'terminationCharacters': [{'character1':'。'}, {'character1':';', 'enabled':False},
                                      {'character1':'「','character2':'」'}, {'character1':'\x00'}]}
        options = {'profiles': [{'options': {}}, {'options': self.profile}], 'profileCurrent': 1}
        for export in (options, json.dumps(options), {'version': 1, 'options': options}):
            profile = profiles.parse_profile(json.dumps(export))
            self.assertEqual(profile,self.profile)
        imported = profiles.imported_settings(profile)
        self.assertEqual(sentence_stops(imported), '。')
        self.assertEqual(imported['sentenceParsing']['scanExtent'], 180)
        self.assertEqual(set(imported['anki']), {'cardFormats','tags','enable'})
        profiles.queue_import(self.root,imported)
        pending = self.root/profiles.PENDING_IMPORT
        self.assertFalse(pending.stat().st_mode & 0o077)
        self.assertNotIn('test-secret',pending.read_text())
        base = {'anki': {'server':'http://localhost:8765', 'apiKey':'local'}, 'other': 4}
        result = profiles.with_pending_import(self.root,base)
        self.assertEqual(result['anki']['apiKey'],'local')
        self.assertEqual(result['anki']['server'],base['anki']['server'])
        self.assertEqual(result['other'],4)
        self.assertEqual(profiles.term_formats(result),profiles.term_formats(profile))
        self.assertNotIn('cardFormats',base['anki'])
        pending.unlink()
        self.assertEqual(profiles.with_pending_import(self.root,base),base)

    def test_mining_selects_clicked_occurrence_and_keeps_terminal_punctuation(self):
        text = '昨日は猫を見た。今日は猫と猫を見た！？明日は晴れる。'
        selected = MiningContext('sample',text,text.rindex('猫'))
        sentence, offset = selected.sentence('猫')
        self.assertEqual((sentence,offset),('今日は猫と猫を見た！？',5))
        entry = dict(term='猫', reading='ねこ', sentence=sentence, sentence_offset=offset)
        note = audio.make_note(self.prefs,entry)
        self.assertEqual(note['fields']['Sentence'],'今日は猫と<b>猫</b>を見た！？')
        sentence, offset = MiningContext('sample','昨日。ねこがいた。明日。',3).sentence('猫','ねこ')
        note = audio.make_note(self.prefs,dict(entry,sentence=sentence,sentence_offset=offset))
        self.assertEqual(note['fields']['Sentence'],'<b>ねこ</b>がいた。')
        self.assertEqual(MiningContext('sample','別の文。次の文。').sentence('猫'),('猫',0))

    def test_directory_index_per_speaker_and_no_escaping_symlinks(self):
        (self.bank/'speaker').mkdir()
        (self.bank/'speaker/読む [よむ].opus').write_bytes(b'audio 1')
        (self.bank/'よむ.mp3').write_bytes(b'audio 2')
        (self.root/'outside.mp3').write_bytes(b'private')
        (self.bank/'読む.mp3').symlink_to(self.root/'outside.mp3')
        self.prefs['addon'] = False
        audio.index_directory(self.cache, self.bank)
        with patch('os.walk', side_effect=AssertionError('Index was ignored')):
            clips, warnings = audio.find_clips(self.prefs, self.cache, '読む', 'よむ')
        self.assertEqual(warnings, [])
        self.assertEqual([audio.clip_data(clip)[0] for clip in clips], [b'audio 1', b'audio 2'])

    def test_offline_database_and_server_deduplication(self):
        db = sqlite3.connect(self.bank/'entries.db')
        db.execute('CREATE TABLE entries(expression, reading, source, speaker, display, file)')
        db.execute("INSERT INTO entries VALUES('読む',null,'forvo','speaker',null,'speaker/read.opus')")
        db.execute("INSERT INTO entries VALUES('読む','different','forvo','other',null,'speaker/read.opus')")
        db.commit()
        db.close()
        folder = self.bank/'forvo_files/speaker'
        folder.mkdir(parents=True)
        (folder/'read.opus').write_bytes(b'voice')
        with patch.object(audio, 'fetch', side_effect=OSError()):
            clips, warnings = audio.find_clips(self.prefs, self.cache, '読む', 'よむ')
            self.assertEqual(len(clips), 1)
            self.assertEqual(audio.clip_data(clips[0]), (b'voice', '.opus'))
            self.assertTrue(warnings)
        response = {'audioSources': [{'name': 'Test', 'url': '/forvo/speaker/read.opus'},
                                    {'name': 'Invalid', 'url': 'file:///outside'}]}
        with patch.object(audio, 'fetch', return_value=(json.dumps(response), 'application/json')):
            clips, warnings = audio.find_clips(self.prefs, self.cache, '読む', 'よむ')
            self.assertEqual([clip.name for clip in clips], ['Test'])
            self.assertFalse(warnings)

    def test_anki_add_single_action_uses_selected_audio(self):
        with patch.object(audio, 'anki_request', side_effect=[[True], 321]) as api:
            result = audio.add_word(self.config, self.prefs, self.entry, lambda: (b'voice', '.opus'))
        self.assertEqual(result['note'], '321')
        self.assertEqual([call.args[1] for call in api.call_args_list], ['canAddNotes', 'addNote'])
        note = api.call_args.kwargs['note']
        self.assertEqual(note['fields']['Word'], '読む')
        self.assertEqual(note['fields']['Sentence'], '<b>読む</b>')
        self.assertEqual(note['fields']['Definition'], '&lt;read&gt;<br>to read')
        self.assertEqual(note['audio'][0]['fields'], ['Sound'])
        self.assertEqual(base64.b64decode(note['audio'][0]['data']), b'voice')

    def test_add_uses_named_disabled_dictionaries_outside_lookup_results(self):
        from dictionary_database import connect_database
        path = self.root/'test.sqlite3'
        db = connect_database(path)
        self.addCleanup(db.close)
        with db:
            db.executemany('INSERT INTO dictionaries(id,title,sort_order,enabled) VALUES(?,?,?,?)', [
                (1, 'Search', 1, 1), (2, '国語辞典　第二版', 2, 0), (3, 'Other', 3, 0),
                (4, 'Other [2026]', 4, 0), (5, 'Rank', 5, 0)])
            db.executemany('INSERT INTO entries VALUES (?,?,?,?)', [(1, '読む', 'よむ', '["visible"]')]*85 + [
                (2, '読む', 'ヨム', '["第一義"]'), (2, '読む', 'よむ', '["第二義"]'),
                (2, '読む', 'よんだ', '["wrong reading"]'), (2, '読み', 'よみ', '["wrong term"]'),
                (3, '読む', '', '["to <read>"]'), (4, '読む', 'よむ', '["different edition"]')])
            db.execute('INSERT INTO term_metadata VALUES (5,?,?,?)', ('読む', 'freq', '{"frequency":123}'))
        fields = {'Word': '{expression}', 'Meaning': '{single-glossary-国語辞典-第二版}',
                  'Extra': '{single-glossary-other-brief}', 'Rank': '{single-frequency-number-rank}'}
        metadata = audio.note_metadata(path, '読む', 'よむ', fields)
        self.assertEqual(set(metadata['glossaries']), {'国語辞典-第二版', 'other'})
        with patch.object(audio, 'anki_request', side_effect=[[True], 321]) as api:
            audio.add_word(self.config, {**self.prefs, 'fields': fields}, {**self.entry, **metadata}, lambda: None)
        self.assertEqual(api.call_args.kwargs['note']['fields'], {
            'Word': '読む', 'Meaning': '第一義<br>第二義', 'Extra': 'to &lt;read&gt;', 'Rank': '123'})
        self.assertEqual(db.execute('SELECT id FROM dictionaries WHERE enabled=1').fetchall(), [(1,)])
        self.assertEqual(audio.note_metadata(path, '読む', 'よむ', {'Definition': '{glossary}'})['glossaries'], {})

    def test_reject_duplicate_before_fetching_audio(self):
        with patch.object(audio, 'anki_request', return_value=[False]) as api:
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                audio.add_word(self.config, self.prefs, self.entry, lambda: self.fail('Unexpected fetch'))
            self.assertEqual(api.call_count, 1)

    def test_template_and_remote_url_validation(self):
        self.assertIn('a%2Fb', audio.source_url('http://test/?q={term}', 'a/b', ''))
        self.assertRaises(ValueError, audio.validate_endpoint, 'file:///etc/hosts')
        self.assertEqual(audio.dictionary_key('JPDBv2㋕'), 'jpdbv2')


if __name__ == '__main__':
    unittest.main()
