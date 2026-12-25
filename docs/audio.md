# Pronunciation and Anki

## Play a recording

Click the speaker beside a headword. Right-click the speaker to see recordings grouped by source. Click a recording to hear it or use its star to select it for playback and Anki. Click the star again to return to the first available recording. The choice is temporary and specific to the word and reading in that view.

Open **Dictionaries → Audio & UkiAnki** to configure the following sources. The up and down arrows set the order of additional sources.

| Control | What it uses | Requires Anki running |
| --- | --- | --- |
| Local collection | The audio folder detected automatically on this computer | No |
| Add folder… | Another folder of local recordings that you select | No |
| Add URL… | A direct audio link or a Yomitan JSON service | Only if Anki hosts that service |
| Local Audio Server for Yomitan | The server provided by the Anki add-on | Yes |

### Local Audio Server for Yomitan

Ukijiten supports the collection format used by [Local Audio Server for Yomitan](https://github.com/yomidevs/local-audio-yomichan), including Forvo speaker folders. Recordings are supplied separately.

**Offline playback** works directly from the collection. Use **Add folder…** and select the directory containing `entries.db` and its audio folders. Keep the original folder names. On first setup Ukijiten checks common desktop and Flatpak Anki locations for this collection.

```text
user_files/
  entries.db
  forvo_files/
  nhk16_files/
  shinmeikai8_files/
  jpod_files/
```

**Server playback** uses the running Anki add-on. Enable **Local Audio Server for Yomitan** and check the server URL. If Stats already uses AnkiConnect when you first set up Audio, this switch defaults to on. Ukijiten can read a local custom JSON source URL from the overlay's Yomitan profile. **Reset** restores automatic URL selection.

With the switch on, the server is tried first, then the other enabled sources. To play directly from local files, switch off the server and leave the local collection enabled.

### Your own audio folders

Choose **Add folder…** and select a directory. Speaker subdirectories are supported. For `読む` with the reading `よむ`, any of these names can match.

```text
speaker-a/読む [よむ].opus
speaker-b/読む_よむ.mp3
読む.wav
よむ.ogg
```

Including the spelling and reading in the filename helps distinguish homophones. Click the refresh arrow after adding or renaming recordings. The local index stores file paths. Audio bytes load on demand.

### Audio URLs

Choose **Add URL…**, name the source and choose **Yomitan JSON** or **Audio file**. Use `{term}` or `{expression}` for the spelling and `{reading}` for the kana. The values are URL encoded.

An example local JSON endpoint is `http://127.0.0.1:5050/?term={term}&reading={reading}`. A JSON response can contain several recordings.

```json
{
  "type": "audioSourceList",
  "audioSources": [
    {"name": "Speaker A", "url": "/audio/001.opus"},
    {"name": "Speaker B", "url": "/audio/002.opus"}
  ]
}
```

An **Audio file** URL should return audio bytes directly. The selected endpoint receives the requested term or reading. Responses are limited to 1 MiB for lists and 12 MiB per recording. Playback depends on the codecs in your Qt WebEngine build.

## Add a note in one click

In **Dictionaries → Audio & UkiAnki → UkiAnki**, check **Add to**, deck, note type and fields. Clicking **+** checks whether Anki accepts the note, then adds it immediately. The resulting book icon opens the note in Ukijiten's **Browse** view.

- **UkiAnki** is the initial destination. Ukijiten saves changes to **Add to** immediately and keeps your choice after a restart. To use your existing decks, [sign in and sync](../README.md#review-cards-in-ukianki) first. Notes and their audio are saved locally in the current learner's collection. Click **Sync** on the UkiAnki page to send them to AnkiWeb.
- **AnkiConnect** sends new notes to a separate running Anki application with the add-on installed. To review those notes in Ukijiten, sync that collection to AnkiWeb and then sync here. The book icon always opens the local reviewer.

### Note settings

- **Use Yomitan settings** follows the active compatible overlay profile. If it has multiple term formats, select the one to use. Ukijiten can read the local overlay settings without opening a browser.
- **Load settings file…** uses the active profile in a browser Yomitan settings export. With the compatible OCR helper, the overlay imports term formats, tags, supported Anki options and sentence rules when it is running or next starts. Imported term formats replace formats of the same name. Other formats and kanji cards are preserved. Your local server address, API key and custom templates stay unchanged. With the built-in overlay, the imported fields are saved locally.
- **Load decks and note types** lists choices from the selected destination. Selecting a new note type suggests mappings based on the field names. Check **Fields** before adding a word.
- Changes to deck, note type, tags or fields become local overrides. Re-enable **Use Yomitan settings** to follow the overlay again. Audio source changes are independent.
- With no configured format, Ukijiten can suggest the most recently mined note's deck and note type, or a deck named `Mining` and the `Basic` note type when available. If no usable target exists, set one explicitly.

The live Yomitan format supplies its duplicate policy. If you choose **AnkiConnect**, the overlay's configured address and key are used when available. You can also configure the connection in the original Main profile under **Profile settings → Anki**. Its default address is `http://127.0.0.1:8765`. Automatic profile detection supports the overlay's local extension store. Compressed stores may require the system Snappy library.

### Field markers

| Content | Examples |
| --- | --- |
| Word | `{expression}`, `{reading}`, `{furigana}`, `{furigana-plain}` |
| Definition | `{glossary}`, `{dictionary}`, `{single-glossary-jmdict}` |
| Context | `{selection-text}`, `{sentence}`, `{cloze-prefix}`, `{cloze-body}`, `{cloze-suffix}` |
| Pronunciation | `{audio}`, `{pitch-positions}`, `{pitch-accent-categories}`, `{pitch-accent-graphs}` |
| Frequency | `{frequencies}`, `{frequency-average-rank}`, `{frequency-harmonic-rank}` |

Map the first field to a nonempty value, typically `{expression}`. Use `{audio}` in a field that accepts Anki sound attachments. If no recording matches, the note can still be added without audio.

Dictionary-specific markers such as `{single-glossary-jmdict}` and `{single-frequency-number-jpdb}` use installed dictionaries even when they are turned off for search. Import the edition named in the marker under **Dictionaries**. The word and reading must match. If all requested glossaries are empty, a main definition field falls back to the definition you clicked.

The field renderer supports common markers and literal formatting. Browser-only data such as page URLs, screenshots and clipboard images can be empty. A dictionary lookup without an OCR sentence uses the word as context. Full Yomitan Handlebars templates and browser-specific scripts are outside the standalone renderer.
