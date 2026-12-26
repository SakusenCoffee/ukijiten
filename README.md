# Ukijiten · 浮き辞典

Ukijiten is a floating Japanese dictionary for Linux. It imports **Yomitan dictionary ZIP files** and searches them locally. **Screen OCR** reads Japanese text from games, OBS sources and manga so you can look up words, play pronunciations and add notes to Anki.

![Two dictionary panes showing Japanese and English entries for 木漏れ日 and 日差し, with audio and Anki buttons](docs/screenshots/dictionary.png)

## Install

Use Python 3.11 or newer on a Linux desktop. Install a Japanese font such as Noto Sans CJK JP if your system lacks one. The application uses Qt 6 and Qt WebEngine through PySide6.

```sh
git clone https://github.com/SakusenCoffee/ukijiten.git
cd ukijiten
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python ukijiten.py
```

For subsequent launches, run `.venv/bin/python ukijiten.py` from the repository. When upgrading, run `.venv/bin/python -m pip install -r requirements.txt` again. The dependencies include the [official Anki desktop application](https://pypi.org/project/aqt/26.11/) for the reviewer. You can use it without a separate Anki installation or AnkiConnect.

To add Ukijiten to your desktop's app menu and associate its icon with the open window, run `.venv/bin/python tools/install_launcher.py` once. If the window is hard to see over a light desktop, open **Settings → Main pane** and adjust its background and opacity.

### Add dictionaries

1. Open **Dictionaries** using the book icon.
2. Select **Download** to browse by word language and definition language. For ZIPs you already have, choose **Add ZIPs** and leave them compressed. If you use Yomitan in a browser, see [Import a Yomitan collection](#import-a-yomitan-collection).
3. New dictionaries appear at the top, switched off. Enable the ones you want and set their order. Frequency, pitch accent and kanji dictionaries supply additional information. Changes take effect immediately and stay active when you leave the page. **Save** updates the selected preset. **New preset…** saves the current selection separately. **Revert** reloads the saved selection.
4. Click **浮き辞典** to return to search. Try `読む`, `よむ` or `yomu`.

You can also drop one or more ZIPs onto the window. Ukijiten opens **Dictionaries** and displays import progress. When no word dictionaries are enabled, the search pane links directly to **Dictionaries**.

Each ZIP needs an `index.json` and supported term, term metadata, kanji or kanji metadata banks at its root. Ukijiten builds a local SQLite index. You can use the dictionary offline after import. Open **Download** again and select **Update** to get newer releases.

Keep the original ZIP in place for illustrations and character images. Ukijiten loads them from the archive as you scroll. Inline labels such as 漢 and 呉 scale with the definition text when the dictionary specifies their size in em. Click an illustration to enlarge it. In vertical view, large illustrations appear below the text. Links to other entries open in the current pane, and web links open in your default browser.

Under **Dictionaries → Entry content**, toggle **Images**, **Links to entries** and **Web links** independently. These settings apply to dictionary panes and lookup popups. Turning links off keeps their text visible.

The catalog includes JMdict, JMnedict and KANJIDIC from James William Breen and the Electronic Dictionary Research and Development Group, Jitendex, and multilingual Wiktionary downloads. See [dictionary sources, licenses and updates](docs/dictionary-sources.md).

### Import a Yomitan collection

1. In your browser, open **Yomitan settings → Backup → Export Dictionary Collection**.
2. In Ukijiten, choose **Dictionaries → Import from Yomitan**. Choose **Latest export** for a recent collection in Downloads or **Choose JSON…** to locate the export.
3. Review the list. All new dictionaries start selected. Uncheck any you want to skip, then choose **Import selected**. Existing titles are kept.

Ukijiten reads the collection locally and stores the selected dictionaries in its data directory. You can keep using Yomitan independently. For deck and note settings, use the separate [Yomitan settings import](#audio-and-anki).

### Search and compare entries

| Action | How |
| --- | --- |
| Search definitions | Type `/onion` to find entries such as 玉ねぎ. Results follow your dictionary order. Within each dictionary, direct definitions rank ahead of examples. This also works in monolingual dictionaries, e.g. `/水面`. |
| Match any number of characters | Use `*`, as in `*方`. A leading wildcard can take longer. |
| Match one character | Use `?`, as in `先?`. |
| Look up a kanji | Click the character in a headword. |
| Reopen a search | Click the magnifying glass beside the input and select a history entry. |
| Compare searches | Right-click inside a dictionary and choose **Split right** or **Split down**, or use the navbar buttons. Drag a divider to resize. |
| Return to one pane | Right-click a dictionary and choose **Close all splits** to keep the top-left pane. |
| Search from a screenshot | Paste an image with **Ctrl+V** or drop it on the dictionary. [Image OCR](docs/ocr.md#paste-a-screenshot) uses an empty search box first. |
| Use different dictionaries side by side | Choose a named preset at the top right of each split pane. A single pane uses the preset selected in **Dictionaries**. |
| Change or move a pane | Use the pane menu to switch views or drag the handle to swap two panes. |
| Return from a full-page view | Click **浮き辞典** or a button assigned to **Dictionary search**. |

An edited preset shows **(unsaved changes)** until you save, revert or switch presets. In the **Dictionary preset** dropdown, use the pencil to rename a preset or **×** to remove it. Removing a preset leaves installed dictionaries in place.

Configure nested lookups separately under **Dictionaries → UkiYomi**. **Collapse defaults** controls which dictionary groups start closed.

## Screen OCR

Install the optional recognition packages once. The following commands use a separate Python 3.13 environment so the dictionary and OCR can use different Python versions.

```sh
python3.13 -m venv ocr-runtime/python
ocr-runtime/python/bin/python -m pip install -r requirements-ocr.txt
.venv/bin/python ukijiten.py
```

MeikiOCR downloads model files on first use. Recognition runs locally. Native screen capture also requires the system packages listed in [OCR setup and troubleshooting](docs/ocr.md). OBS can provide frames directly through its WebSocket server.

![Game capture controls with scan area selection, overlay, MeikiOCR, two-pass recognition and reading filters](docs/screenshots/ocr.png)

### Games and OBS

Open **Screen OCR → Game**. Select **Change game** in **Game profile** and click a cover to send new reading activity to that game. Choose the desktop capture source or **OBS**, then **Draw area…** around the dialogue and **Start capture**. For OBS, enter the local WebSocket port and password and select the source containing the game.

- Hold **Shift** over recognized text for a dictionary lookup with the built-in overlay. An existing compatible Yomitan overlay can also be used.
- If **Scanned text** updates but the overlay is misplaced, use **Match game window…** to associate the source with the visible window. Cropped, scaled and composite OBS scenes may require adjustment.
- Turn on **Two-pass OCR** for text that appears gradually. Use a smaller scan area to reduce recognition work.
- Open **Gamepad** to bind a controller or keyboard. Press all the buttons in a combination, release them, then click the checkmark to save.
- **Mined** lists words added from the game. Click a word to open the matching note in Anki Browse.
- The **Stats** play/pause control keeps OCR and dictionary lookups available without logging reading time or characters.
- Choose **Local vision model** under **Model** to use Ollama, LM Studio or another compatible local server. See [OCR settings](docs/ocr.md#game-ocr-models) for requirements.

### Displays, manga and images

Open **Screen OCR → Screen**. Game and Screen capture run one at a time.

| Source | What Ukijiten reads |
| --- | --- |
| Display name or All displays | One monitor or all displays. Choose the displays to share in the desktop picker on Wayland. The lookup overlay follows the pointer between shared displays. |
| Existing browser window | The visible portion of a window you share through the desktop picker. Use **Draw scan areas…** to exclude browser controls and margins. Your current browser session stays open. |
| Image link or clipboard | A full image supplied directly or fetched from its image URL. A link requiring browser cookies may fail. |

Use **Scan now**, a scan shortcut or **Auto scan**. No browser extension is required. Pasting or dropping an image directly into dictionary search uses a separate, short-lived Tesseract process with the `jpn` and `jpn_vert` language packs.

## Audio and Anki

The speaker and plus buttons appear beside words in dictionary results and lookup popups.

- **Speaker** plays the first available recording. Right-click it to choose a speaker or source. Star a recording to use it for playback and the next note for that word.
- **Dictionaries → Audio & UkiAnki** accepts local folders, a Local Audio Server collection, direct audio URLs and Yomitan JSON audio sources. Local folders work independently of Anki.
- **+** adds a note to the destination selected under **Dictionaries → Audio & UkiAnki → Add to**. Choose **UkiAnki** for the current learner’s collection or **AnkiConnect** for Anki Desktop. The app remembers this choice when you reopen it. Click the book icon to open **Browse** in UkiAnki.

Ukijiten reads the active overlay's Yomitan term card format when available. Dictionary-specific Anki fields can use installed dictionaries even when they are disabled for search. Use **Load settings file…** to import the active profile from a Yomitan settings export. With the [compatible OCR helper](docs/ocr.md#overlay-selection), this also loads the Anki term formats and sentence rules into the overlay. Editing fields, tags, deck or note type saves a local override. Turn **Use Yomitan settings** back on to follow the overlay again.

See [Audio sources and Anki fields](docs/audio.md) for the folder structure, add-on setup and supported field markers.

### Review cards in UkiAnki

Select the **UkiAnki** stars in the navbar. To review beside a dictionary, split the page or choose **UkiAnki** from the view menu at the top right of a split pane.

Each Ukijiten learner has a private Anki profile. The review pane starts the official Anki runtime on demand. You can keep Anki Desktop open independently. Both programs need to sync to exchange changes.

1. If you have unsynced reviews on another device, sync that device first.
2. Select **Log in to AnkiWeb** and enter your account details in the pane. Anki handles authentication and remembers the account in this profile. A previous browser login does not carry over.
3. To bring existing decks into an empty profile, choose **Download from AnkiWeb** if prompted. A **full upload replaces the collection on AnkiWeb**. A full download replaces the local collection. If both copies have changes you need, cancel and check [Anki's sync guide](https://docs.ankiweb.net/manual/syncing) before proceeding.
4. Click a deck to select it. Click the selected deck again or press **Enter** to see its summary. **Study now** starts the selected deck directly. Media may continue downloading while you study.
5. Choose **Sync** before and after studying, or **Sync now** after finishing a deck. Wait for **Synced** and for any media transfer to finish. Sync your phone with the same account to pick up reviews and new notes.

You can also use **Import deck…** to open an `.apkg` package. Once your cards are local, you can review offline. Signing out keeps the collection on this device. Use a different Ukijiten profile for a different collection.

![Anki deck list with Mining selected and the pointer over Kanji. Both rows show a gear.](docs/screenshots/anki-decks.png)

The [deck overview](docs/screenshots/anki-overview.png) includes subdecks. The first percentage column counts all cards. The second excludes suspended cards. **Done in** estimates when you will see the last new card at the current daily limit. **Total** and **Past Total** both show all-time study time. **Past Week** starts at Monday's study-day rollover.

Select the sliders above the deck list to open **UkiAnki settings**. The seven tabs cover Appearance, Review, Editing, Syncing, Backups, Third-Party Services and Experiments. Changes save as you go. Choose **?** for help with the current tab.

Under **Review**, **Next day starts at** defaults to midnight (00:00) for a new Ukijiten collection. Existing collections keep their own hour. If your AnkiWeb collection uses 02:00, that time carries over when you download it. Changes to the hour sync with the collection. Answer keys and the choice of two or four buttons belong to this local profile.

![Review preferences for a new collection, with the study day starting at midnight](docs/screenshots/anki-settings.png)

To open **Deck options**, hover over a deck or select it, then click the gear that appears on its row. The list slides left to make room for Anki's [deck editor](https://docs.ankiweb.net/manual/deck-options). On narrow panes the editor fills the pane. Editing a shared preset affects every deck using it. Clone the preset for separate settings, or choose **This deck** or **Today only** for a daily limit. Choose **Save** to apply deck edits. At the discard prompt, press **Escape** to return to your edits.

![Anki deck options beside the selected deck in the Tavern theme](docs/screenshots/anki-options.png)

Anki chooses the next card, calculates intervals and records each rating. The scheduler uses FSRS when enabled in the collection.

- In the overview, **Space** starts studying and **Escape** returns to the selected deck.
- On a card, **Space** shows the answer. For a typed answer, enter your response and press **Enter**. With **Spacebar (or enter) also answers card** enabled, pressing either key again rates the card Good. **R** replays audio.
- By default, **1** is **Fail** (Again) and **2** is **Pass** (Good). Turn on **Four answer buttons** to use **1–4** for Again, Hard, Good and Easy.
- Choose **Undo** or press **Ctrl+Z** to return to the previous question, even after finishing the deck. **Redo** or **Ctrl+Shift+Z** restores that review. On Mac, use **Command** in place of **Ctrl**. While typing, the shortcuts edit your text. Use the toolbar buttons to change a review instead.
- After setting question or answer times in Deck options, use **Auto Advance** or **Shift+A** during review. Leaving the pane stops Auto Advance.
- **Browse** searches the selected deck using Anki's search syntax. Flip cards or move with the arrow keys without recording any reviews.

If the dictionary fades while you're studying, the question or answer, typed text and review history stay in place. Leaving the Anki pane or hiding the app for about eight seconds releases the idle Anki process. Active transfers and saves can finish. Undo is available for consecutive reviews in the open session. Syncing, closing the session or editing the collection can clear that history.

To sync automatically when this profile opens and closes, enable the option under **UkiAnki settings → Syncing**. When you return to a review after the session closes, Ukijiten then checks for changes from other devices before restoring your answer. If you already reviewed that card elsewhere, Anki selects the next card. You can keep studying offline if the server is unavailable.

![Reviewing a sample card for 浮く beside Japanese and English dictionary entries in the Tavern theme](docs/screenshots/anki.png)

Cards use Anki's rendered HTML, styles, template interactions and collection media. UkiAnki uses the app background and controls, with field colors from the card template. Changing dictionary entry colors leaves UkiAnki alone. The card view is isolated from dictionary commands, the AnkiWeb login and external web resources. Templates that depend on desktop-only add-ons or remote scripts can behave differently.

## Profile

Select the profile name to switch learners, create a **New profile** or rename the current one. The **Main** profile keeps your existing progress. Each profile has its own reading history, game library and study sources. Profiles are local and require no sign-in. Dictionary presets, card creation settings, themes and images stay the same when you switch.

The summary below your name shows characters read, today’s count, total time and your streak. Open a section for more detail. **Games** appears once you have recorded game activity. Select a game to view its reading history. Use **Refresh** to update enabled sources or **Add entry** to log a reading session manually.

Open **Profile settings → Add source** to import a file or connect a service. **Day starts at** sets the local hour when a new study day begins. Settings save automatically. Uploaded history keeps its original dates.

- Reading sources include OCR, a Texthooker WebSocket, GSM databases, Mokuro, Mokuro Browser, Ttsu Reader and local files. For Mokuro WebDAV, **Test connection** checks access without saving the login or importing records.
- For review statistics, add **Anki**, choose **UkiAnki (this profile)**, then **Load decks** and select the decks to count. AnkiConnect and other local collection files are optional sources. JPDB and Renshuu provide study activity. Reading speed excludes review time.
- Select **MyAnimeList** or **AniList** and enter a public username or profile URL to add anime watch time to **Total time**. Each refresh replaces that profile's previous total. Watch time stays separate from reading, reviews and streaks. If both accounts track the same shows, turn off **Include watch time in total** on one card.

For an offline snapshot, **Choose file** accepts MyAnimeList statistics JSON with `anime_statistics.num_days_watched` or AniList JSON with `statistics.anime.minutesWatched`. List exports with episode counts alone lack runtimes. A MyAnimeList XML or XML.GZ export can fill in the username for a profile lookup. Click **Import** to request the watch time.

## Appearance and navigation

- In full-page **Settings**, use the pencil above **App behavior** to move navbar items. The checkmark saves their positions relative to the window. **×** cancels the layout edit. In a split Settings pane, choose **Modify navbar** first.
- The palette beside the pencil opens the [navbar color strip](docs/appearance.md#navbar-colors). Changes save automatically, and **Undo** remembers the last 60 changes across restarts. **Highlight color** changes the accent for active buttons, switches and selections. **Clear color** restores the theme color.
- **Side pane** and **Main pane** control images, position and opacity. **Main pane → Radius** sets the corners of the pane and border together. Under **Themes → Border**, choose the edges, widths and glow direction. Turn off **Match sides** to give each edge a different image.
- **Themes → Animation** adds falling snow, cherry blossom petals, rain, a thunderstorm or a local image over the dictionary. The animation is off by default. You can include the avatar and hide the effect when the main pane fades. See [animation settings](docs/appearance.md#animation).
- In **Dictionary entry**, choose **Save color preset** to save the six entry colors. Drag a swatch to reorder it or click it to load or delete it.
- **Themes** includes Default, Tavern, Book, Parchment, Evergreen, Midnight and Windows XP. App, Dictionary and UkiYomi can use separate themes. **Ctrl+Alt+0** restores Default and disables animation while keeping saved themes. See the [appearance guide](docs/appearance.md).

![Book theme with side-by-side English and Japanese definitions for 先生](docs/screenshots/book.png)

To compare three Settings layouts and three Profile layouts with sample data, run the independent preview. The second command exports it as an offline HTML file.

```sh
.venv/bin/python tools/design_preview.py
.venv/bin/python tools/design_preview.py --export ukijiten-preview.html
```

## Desktop integration and data

See [Desktop support](docs/desktop-support.md) for global shortcuts, window positioning, compositor features and tray behavior. Optional integrations include `rclone` for cloud imports and a configured local model server or API for translation.

Ukijiten uses the desktop's `XDG_DATA_HOME` and `XDG_CONFIG_HOME` when set. The default locations are below. If you change either directory, Ukijiten still looks for your existing files in the default location.

| Location | Contents |
| --- | --- |
| `~/.local/share/yomitan-goldendict/` | Dictionary index, downloads and archives imported from Yomitan collections |
| `~/.local/share/ukijiten/anki-profiles/<learner>/anki/` | Private Anki profile, account session, collection, media and backups |
| `~/.config/yomitan-floating/` | Settings, presets, custom icons, audio indexes, reading statistics and search history |
| `ocr-runtime/python/` | Optional OCR environment in the application directory |

Quit Ukijiten before copying its data directories for backup. Keep configuration files private. They can include service credentials, local paths, reading history and custom commands. The [kanji source list](assets/KANJI-SOURCES.md) documents the bundled character references.

## Development

```sh
. .venv/bin/activate
export QT_QPA_PLATFORM=offscreen
python -m unittest discover -s tests -p 'test_*.py'
python tests/smoke_anki_sync.py
python tests/smoke_floating.py
python tests/smoke_disclosures.py
python tests/smoke_design_preview.py
```

The sync test runs two temporary Anki profiles against Anki's local sync server on loopback. It uses disposable credentials and test decks. The [performance review](docs/performance-review.md) covers renderer memory, lookup timings and the commands to repeat the measurements. The [OCR guide](docs/ocr.md) includes a separate native capture test.
