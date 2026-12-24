# Dictionary downloads

Open **Dictionaries → Download**. Choose the word language and the language of the definitions. For a Japanese monolingual dictionary choose **日本語 (Japanese)** in both menus. Available pairs depend on the current releases. A short translation list generally has less detail than a full Wiktionary dictionary.

For Chinese words with English definitions, choose **中文 (Chinese)** and **English**, then install the full **Wiktionary** dictionary. **官话 (Mandarin Chinese)** is a separate, smaller collection. In **Dictionaries**, select each preset that should use the new dictionary and switch it on. Select **Save** to keep those changes in the preset. **New preset…** saves them under a different name.

Ukijiten checks the release catalogs when you open the dialog and when you click **Refresh**. Open it regularly and choose **Update** for the dictionaries you use. Updates replace the same catalog archive and preserve its order and enabled state. A separate ZIP you imported yourself remains independent. Choose one JMdict edition to avoid repeated entries. If you also use JMnedict, choose the edition without proper names.

Downloads go directly from GitHub or Hugging Face to `~/.local/share/yomitan-goldendict/downloads/`. Ukijiten checks GitHub release digests when available and indexes the selected Yomitan ZIP locally. Removing a dictionary from the index leaves its ZIP on disk. Searches work offline.

## Japanese data

Ukijiten can use the Japanese and English portions of JMdict, JMnedict for proper names, and KANJIDIC for kanji. Copyright © James William Breen and the Electronic Dictionary Research and Development Group (EDRDG). These files are used under the [EDRDG General Dictionary Licence](https://www.edrdg.org/edrdg/newlic.html) and [Creative Commons Attribution-ShareAlike 4.0 International](CC-BY-SA-4.0.txt). The [Yomitan project](https://github.com/yomidevs/jmdict-yomitan) converts them to downloadable ZIPs. Ukijiten indexes the archives without changing their contents.

- [JMdict and EDICT documentation](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project)
- [JMnedict and ENAMDICT documentation](https://www.edrdg.org/wiki/index.php/JMnedict-ENAMDICT_Dictionary_Project)
- [KANJIDIC documentation](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project)
- The SKIP system and codes are © Jack Halpern, [Kanji Dictionary Publishing Society](https://www.kanji.org/). See [SKIP terms](https://www.kanji.org/dictionaries/skip_permission.htm).

[Jitendex](https://jitendex.org/) is © Stephen Kraus, licensed under CC BY-SA 4.0. It incorporates JMdict and material from JmdictFurigana, Kanji alive and Tatoeba. See [Jitendex credits and component licenses](https://jitendex.org/pages/legal.html). Example sentences from [Tatoeba](https://tatoeba.org/) have separate attribution requirements.

## Wiktionary

The [Wiktionary for Yomitan catalog](https://yomidevs.github.io/wiktionary-to-yomitan/download/) provides full dictionaries and short translations from Wiktionary contributors, extracted by [Kaikki](https://kaikki.org/) and converted by [wiktionary-to-yomitan](https://github.com/yomidevs/wiktionary-to-yomitan). See the [release dataset](https://huggingface.co/datasets/daxida/wty-release) and the [CC BY-SA 4.0 license](CC-BY-SA-4.0.txt). The source page history for each Wiktionary entry identifies its contributors.
