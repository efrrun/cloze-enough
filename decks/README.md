# Cloze Enough deck pipeline

Build with the "Build decks" GitHub workflow (language codes, e.g. `yue tgl vie`). Each build is published to the
Google Drive folder "Cloze Enough/Deck builds" (`out_noaudio/<code>/` first, then `out/<code>/` with audio),
uploaded through the Apps Script web app in `scripts/drive_upload.gs` (secrets `DRIVE_UPLOAD_URL` and
`DRIVE_UPLOAD_KEY`). Builds are never committed or uploaded as Actions artifacts; without those secrets the
workflow builds but publishes nothing.

To set up the web app: at script.google.com make a new project, paste in `drive_upload.gs` with a long random
`KEY` and the Drive folder's ID as `ROOT`, then Deploy > New deployment > Web app, execute as Me, access Anyone. Save the web app URL as the
`DRIVE_UPLOAD_URL` secret and the key as `DRIVE_UPLOAD_KEY`. Run one build at a time.

Word files that hold most of a deck are not in this repo. They live in the Drive folder "Cloze Enough/Deck
builds/word_files/<code>/", and `scripts/word_files.py` copies them into `pipeline/overrides/` at the start of a build.

## Languages

| Code | Deck | Builder | Words and frequency | Meanings and readings | Audio |
|---|---|---|---|---|---|
| yue | Cantonese - Spoken 2000 | `lang_yue.py` | HKCanCor + CTCPC (PyCantonese) | CC-Canto, CC-CEDICT; Jyutping from rime-cantonese | Tatoeba sentences |
| tgl | Tagalog - Core 2000 | `lang_wikt.py` | Tatoeba | English Wiktionary (kaikki.org) | none openly licensed |
| vie | Vietnamese - Core 2000 | `lang_wikt.py` | Tatoeba (syllables grouped by dictionary) | English Wiktionary | Wikimedia Commons words |
| spa, fra, deu | Spanish / French / German - Core 2000 | `lang_wikt.py` | Tatoeba (French elisions split) | English Wiktionary | Tatoeba sentences, Commons words |
| cmn | Mandarin - Core 2000 (Simplified) | `lang_cmn.py` | Tatoeba, jieba segmentation | CC-CEDICT, pinyin | Tatoeba sentences |
| jpn | Japanese - Core 2000 | `lang_jpn.py` | Tatoeba, SudachiPy | JMdict (jmdict-simplified) | Tatoeba sentences |
| kor | Korean - Core 2000 | `lang_kor.py` | Tatoeba, Kiwi | English Wiktionary | Tatoeba sentences, Commons words |
| pes | Persian - Core 2000 | `lang_wikt.py` with `persian.py` (spelling, half-spaces, verb and noun forms) | Tatoeba | English Wiktionary, romanisation | Tatoeba sentences, Commons words |
| hin | Hindi - Core 2000 | `lang_wikt.py` (Indic: combining marks are part of a word, nukta and nasal-mark spellings merged) | Tatoeba | English Wiktionary, romanisation | Tatoeba sentences, Commons words |
| swh | Swahili - Core 2000 | `lang_swh.py` (verb analyser: prefixed forms count as their stem, shown as -penda) | Tatoeba, African Storybook, Global Voices, MASSIVE, weighted by kind of text (`fetch_swh.py`) | English Wiktionary | Commons words |
| ron | Romanian - Core 2000 | `lang_wikt.py` with `romanian.py` (hyphenated short forms split and counted as their full words, participles counted as their verb) | Tatoeba, leaving out sentences typed without ă â î ș ț | English Wiktionary | Commons words |
| hun | Hungarian - Core 2000 | `lang_wikt.py` with `hungarian.py` (case, possessive and verb endings linked to their base word, verbs with a prefix kept as their own words) | Tatoeba, counting only sentences with an English translation | English Wiktionary | Commons words |
| ces | Czech - Core 2000 | `lang_wikt.py` with `czech.py` (negated verbs and joined short forms counted as their full words, aspect partners kept as words of their own) | Tatoeba, leaving out sentences typed without háčky and čárky | English Wiktionary | Commons words |
| ben | Bengali - Core 2000 | `lang_ben.py` (endings stripped and verb forms generated, so inflected forms count as their base word) | Tatoeba, Global Voices, MASSIVE, weighted by kind of text (`fetch_ben.py`) | English Wiktionary, romanisation from IPA or spelling | Commons words, Tatoeba sentences |
| arz | Egyptian Arabic - Core 2000 | `lang_arz.py` with `arabic.py` (spelling, shared by the Arabic decks); verb and noun forms generated, so inflected forms count as their base word | Tatoeba, SMOL, OLDI Seed, weighted by kind of text (`fetch_arz.py`); sentences with Standard Arabic words or endings are left out | hand-written (`overrides/arz.tsv` and `arz_forms.tsv`, which hold most of the deck and are not in the repo), checked against English Wiktionary and GATITOS | Tatoeba sentences, Commons words |
| tha | Thai - Core 2000 | `lang_tha.py` (sentences without spaces split into dictionary words, never inside a character cluster) | Tatoeba, and dialogues, read-aloud sentences, reviews and Wikipedia from SCB-MT EN-TH 2020, weighted by kind of text (`fetch_tha.py`) | English Wiktionary, romanisation with tone marks | Tatoeba sentences, Commons words |
| tam | Tamil - Core 2000 | `lang_tam.py` (case endings and joined particles stripped, verb forms generated, so inflected forms count as their base word) | Tatoeba, Pratham Books stories, Wikipedia translations (OPUS), MWTT treebank, MASSIVE, with film subtitles for frequency only (`fetch_tam.py`) | English Wiktionary, romanisation from spelling | Commons words, Tatoeba sentences |
| ara | Standard Arabic - Core 2000 | `lang_ara.py` with `arabic.py` (spelling); words keep their vowel marks, and every form in Wiktionary's inflection tables counts as its base word; the hand-checked `overrides/ara.tsv` and `ara_forms.tsv` cover most of the deck and are not in the repo | Tatoeba, Global Voices, weighted by kind of text (`fetch_ara.py`) | English Wiktionary, hand-edited; romanisation | Tatoeba sentences, Commons words |
| pan | Punjabi (Gurmukhi) - Core 2000 | `lang_pan.py` (hand-checked word file `overrides/pan_words.tsv`, which holds the whole deck and is not in the repo) | Common Voice, SMOL, Global Voices, FLEURS, NTREX-128, Tatoeba, weighted by kind of text | hand-written, checked against English Wiktionary; romanisation from spelling | Commons words |
| zsm | Malay - Core 2000 | `lang_zsm.py` (joined endings and verb prefixes undone, so membaca and dibaca count as baca and the commoner form is shown; meanings from `overrides/zsm.tsv`, which covers most of the deck and is not in the repo) | Tatoeba, Wikipedia translations (OPUS), MASSIVE, TICO-19, with film subtitles for frequency only, weighted by kind of text (`fetch_zsm.py`) | English Wiktionary | Commons words, Tatoeba sentences |
| afr | Afrikaans - Core 2000 | `lang_afr.py` (endings stripped with spelling changes undone, ge- participles counted as their verb; the reviewed meanings `overrides/afr.tsv` cover most of the deck and are not in the repo) | Tatoeba, film subtitles, Common Voice, African Storybook, SMOL, Wikipedia translations (OPUS), MASSIVE, NTREX-128, weighted by kind of text (`fetch_afr.py`) | English Wiktionary and hand-written | Commons words |
| apc | Levantine Arabic - Core 2000 | `lang_apc.py` with `arabic.py` (hand-checked word file `overrides/apc_words.tsv`, which holds the whole deck and is not in the repo; urban Palestinian and Jordanian pronunciation) | Maknuune, Tatoeba, English Wiktionary (`fetch_apc.py`) | hand-written, checked against English Wiktionary and Maknuune | Commons words |

Persian builds also write `unmatched.tsv` (the commonest sentence words with no dictionary match). For another
Arabic-script language, add a module like `persian.py` (`clean`, `fold`, `span_pattern`, `verb_forms`, `bases`, `roman`,
`phrase`) and point the language's `"morph"` setting at it; the "Right-to-left" template needs no changes.

Unvowelled Arabic spellings are often several words (علم: to know, science, flag). `lang_ara.py` picks one per sentence
from the English translation, and `ara_forms.tsv` settles the spellings it gets wrong. A word gets a recording only when
Wiktionary lists it under that very word, its file name has the word's vowels, or its spelling is no other word's.

## Quality checks built into every deck

- Meanings: the dictionary sense that best matches how the word is translated in real sentences; hand-written
  meanings in `overrides/<code>.tsv` (tagged `meaning_edited`); "X form of Y" glosses map to the base word; glosses that only name another word ("active of beri", "dative of ben", "synonym of tidak") show that word's meaning instead, keeping the card.
  A second sense is shown only if the translations support it, and Wiktionary senses tagged slang, vulgar, humorous,
  derogatory, dialectal and the like are skipped (no "pregnant woman" for Polish ciężarówka 'truck').
- Names: in `lang_wikt.py` languages (not German or Vietnamese), tokens capitalised in at least 60% of their
  mid-sentence uses are treated as names and never counted (Tatoeba's Sami, Ziri, Skura; China, San Diego). Each
  build lists them in `out/<code>/names.txt`; keep a word by adding it to `overrides/<code>.tsv` or `<code>_forms.tsv`.
- Example sentences: prefer ones whose English uses the card's meaning, then easy, short sentences, then ones with a
  recording. Skipped: profanity (`common.RUDE_EN`, `common.RUDE`), words inside a longer dictionary word, sentence IDs
  in `overrides/bad_sentences.tsv`.
- Each build writes `qa_report.json`, `word_list.csv` and `native_review_sample.csv` (50 cards for a native speaker).

## Script cards

A language with its own script gets a subdeck "00 Script - <title>" when `pipeline/script_cards/<code>.tsv` exists: one
card per letter or sign, in file order, with its name, sound and an example word (see `common.load_script_cards`).

## Audio downloads

Tatoeba clips are slow (7-12 s each). Wikimedia rate-limits transcoded files, so originals are downloaded one at a
time and converted to MP3 with ffmpeg. All audio shares a 240-minute limit per run; unfinished downloads resume next run.
