# Vocab desktop: data build (Phase 1)

`build_db.py` turns the BHSA (via Text-Fabric) into one read-only SQLite file,
`data/bhsa_vocab.sqlite`, which the desktop app will ship with. End users never need
Text-Fabric, Jupyter or an internet connection.

## Build

Requires `text-fabric` and the BHSA 2021 data in `~/text-fabric-data`
(download once with `from tf.app import use; use('ETCBC/bhsa')`).

```
python build_db.py
python -m pytest tests
```

The build takes about 15 seconds and produces a file of about 64 MB. Every `*_glosses.csv`
in the repository root (for example `Danish_glosses.csv`) is imported automatically.
The database is generated, so it isn't committed.

## Contents

| Table | Contents |
|---|---|
| `lexemes` | 9,230 lexemes. `lex_id` = `hbo:<lex>` or `arc:<lex>` (stable across BHSA versions), with frequency, `rank_lex` (0 = most frequent), part of speech and Hebrew forms |
| `lexeme_stems` | occurrences per lexeme and verbal stem |
| `words` | all 426,590 occurrences: pointed form, trailer, qere, stem, tense, person/number/gender, state and pronominal suffix, with the clause and verse each belongs to |
| `clauses`, `verses` | context. A clause's text is `form_utf8 + trailer_utf8` of its words, ordered by `node` |
| `glosses` | per gloss language, lexeme and stem (`default` or a stem such as `piel`) |
| `translations`, `translation_links` | the Berean Standard Bible per clause (Hebrew) or verse (Greek), and which characters of it render each word |
| `plans`, `plan_items` | predefined study orders: Hebrew by frequency (with or without proper nouns) and Aramaic by frequency |
| `meta` | schema version, BHSA version, build time, licence |

Data: BHSA by the ETCBC, licensed CC BY-NC 4.0, so the app must stay non-commercial and credit the ETCBC.

# Phase 2: the engine (`vocab/`)

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

| Module | Purpose |
|---|---|
| `store.py` | The user database (`%APPDATA%\Vocab\user.sqlite`) with the BHSA database attached read-only as `bhsa` |
| `decks.py` | Deck definitions (`DeckConfig`): a predefined plan or filters, and the SQL that turns them into cards and occurrences |
| `occurrences.py` | Chooses which attested form to show: forms not seen yet first, weighted by frequency |
| `answers.py` | Answer checking (several glosses, parentheses, a leading "to", typos) and mapping to FSRS ratings using correctness and response time |
| `session.py` | The daily queue (learning → due reviews → new cards, with daily limits; the day starts at 04:00) and FSRS scheduling. A deck's *maximum interval* caps new intervals and brings back words scheduled further ahead, without changing their stored schedule (`_limit_reached`; `decks.interval_limits` for the reminder and the forecast) |
| `cli.py` | A command-line study loop for trying it out: `python -m vocab --help` |

**Verb glosses.** A verb form is asked with its stem's own gloss, else the General gloss. A verb with
glosses per stem only, like all verbs in `Danish_glosses.csv`, gets its General meaning from the first
stem that has a gloss: qal, piel, hifil, hitpael, nifal, pual, hofal, then the rarer and Aramaic stems
(`glosses.FALLBACK_ORDER`). It is worked out when needed, so it follows the user's own edits. With
`general_gloss`, a deck setting, all stems are asked with the General meaning.

**Cards.** A card is a lexeme (stem `*`) or, with `split_stems`, a lexeme plus a verbal stem. The
review state is shared by all decks, so a word learned in one deck counts in every other deck.
Each review shows a different attested occurrence in its clause.

**Ratings.** Wrong → Again; correct with a typo, or slower than 2 × your usual time → Hard;
faster than 0.6 × your usual time → Easy (never on a word's first showing); otherwise Good.
Your usual time depends on the length of the answer, since a long one takes longer to type. It comes
from your last 200 right answers of the same kind (`reference_time` in `answers.py`).
Self-grading (`study --self`) works like Anki's "show answer" mode.

**Not yet done.** Fitting FSRS parameters to a user's own history (the `fsrs_parameters` meta
key is read but nothing writes it yet) and statistics.

# Phase 3: the desktop interface (`vocab/gui/`)

```
.venv\Scripts\python -m vocab.gui
```

| Module | Purpose |
|---|---|
| `app.py` | The main window, menus (import old score files, About with the BHSA credit) and the entry point |
| `home.py` | The front page: a bar with streak, words learned, reviews and a 7-day chart (`ProgressBarStrip`), and a card per deck (`DeckCard`) with a corpus label, progress, today's new / learning / due counts, *Study* (disabled when there is nothing to study) and a ⋯ menu to edit, export or delete; a dashed *New deck…* card (`NewDeckCard`) and *Import deck…* next to the title. Arrow keys move the selection, Enter studies |
| `study.py` | The study screen: the clause in large pointed Hebrew with the word highlighted, then the answer (typed, or Anki-style with the four rating buttons and their intervals), the gloss, the dictionary form and facts about the word |
| `deck_editor.py` | Creating and editing decks: a plan or your own selection (language, part of speech, frequency rank), forms (stem, tense, suffix, books and chapters) and study settings, with a live word count |

**Keyboard.** Enter submits, shows the answer and moves on; 1–4 rate in self-graded mode; Esc returns
to the deck list.

**Fonts.** The first installed font is used from: SBL Hebrew, Ezra SIL, Taamey Frank CLM,
Noto Serif Hebrew, Times New Roman. The installer should bundle a font with an open licence
(Ezra SIL, under the SIL Open Font License) so that cantillation displays well for everyone.

**Occurrences that are never asked.** Qere/ketiv cases are left out, and so are words with no
written form (BHSA records an article elided after a preposition, as in לַמֶּלֶךְ, as an empty
word). 112 rare lexemes occur only in qere/ketiv cases, so they're in no deck; this is why the
Hebrew plan decks have 8,439 words rather than 8,522.

**Anaconda.** Under Anaconda's Python, PySide6 6.10+ fails with "DLL load failed", because
Anaconda loads an older Microsoft C++ runtime. That's why PySide6 is pinned to 6.9.2. For the
installer build (Phase 5), a python.org Python is the safer choice.

# Phase 4: statistics, personal scheduling and glosses

| Module | Purpose |
|---|---|
| `stats.py` / `gui/stats_page.py` | The **Statistics** screen (*Statistics ›* on the front page): a card per corpus (`CorpusCard`) and overall reviews over the last 30 days and words due over the next 30; *Details* opens `CorpusStatsPage` for one corpus: words learned, in learning, retention, **how much of the text you know**, overall and per book, progress per deck and charts. *Personal scheduling* (`SchedulingSection`) is at the bottom. The functions in `stats.py` take `corpus=` (`None` = all) |
| `optimize.py` | **Fit to my answers**: fits the FSRS parameters to your own review history with fsrs-rs, the Rust implementation Anki uses, via `fsrs-rs-python` (0.4 MB, no PyTorch). Needs 400 reviews, and the fitted parameters are only kept if they predict your answers better than the current ones. Words imported from the notebook version are left out of the fitting |
| `glosses.py` / `gui/gloss_dialog.py` | **Edit gloss…** on the study screen, after the answer: your own glosses (general and per stem) override the built-in ones. Each field holds the gloss in use, ready to revise or add to; *Reset* (or an empty field) goes back to the built-in gloss. **File → Import gloss file…** adds a `<Language>_glosses.csv` (the notebook layout), so a new gloss language needs no rebuild; **File → Export glosses…** writes all glosses in a language, yours included, in the same layout |
| `gui/charts.py` | A small column chart drawn with QPainter, with the exact value on hover; `WeekBars`, the 7-day chart on the front page |

A word counts as *learned* once it has graduated from learning. "How much of the text you know"
counts word occurrences in the Bible whose word is learned.

# Phase 5: the Windows installer

The installer is `VocabSetup-<version>.exe`: about 27 MB, no Python needed, and no
administrator rights needed (it installs for the current user). Updating or uninstalling never
touches the user's progress in `%APPDATA%\Vocab`.

## Building it locally

Requires [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`).

```
python build_db.py                                   # if data\bhsa_vocab.sqlite is missing
.venv\Scripts\pyinstaller packaging\vocab.spec --noconfirm
dist\Vocab\Vocab.exe --self-test selftest.txt        # writes OK or the error
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging\vocab.iss
```

This gives `dist\Vocab\` (the app folder, about 130 MB) and `dist\VocabSetup-0.1.0.exe`.
Set `VOCAB_CONSOLE=1` before running PyInstaller to get a build that shows errors in a console.

| File | Purpose |
|---|---|
| `vocab_app.py` | The launcher script that PyInstaller freezes |
| `packaging/vocab.spec` | PyInstaller build: bundles the BHSA database, the font and the icon; leaves out unused Qt parts |
| `packaging/vocab.iss` | Inno Setup script: per-user install, Start menu entry, optional desktop icon, English/Danish |
| `packaging/LICENSES.txt` | Licences shown during installation (BHSA CC BY-NC, Ezra SIL OFL, LGPL Qt, …) |
| `packaging/make_icon.py` | Draws `vocab.ico` (an aleph in Ezra SIL on the app's amber) |
| `fonts/` | Ezra SIL (SIL Open Font License), used when SBL Hebrew is not installed |

`--self-test REPORT` runs a study round, the statistics and the optimizer without showing a
window and writes the result to `REPORT`. It's used to check a build, locally and in CI.

## Releases on GitHub

`.github/workflows/desktop-release.yml` builds the installer on Windows with a python.org Python:
it downloads BHSA 2021 with Text-Fabric (cached between runs), builds the database, runs the
tests, builds and self-tests the app, and builds the installer.

* Every push to `main` that changes `desktop/` produces the installer as a build artifact (kept 14 days).
* A tag such as `desktop-v0.2.0` also publishes a GitHub release with `VocabSetup-0.2.0.exe`:

  ```
  git tag desktop-v0.2.0
  git push origin desktop-v0.2.0
  ```

Raise `__version__` in `vocab/__init__.py` before each release; that is the only place the version is kept. The build writes the Windows version information of `Vocab.exe` and the macOS bundle version from it, and the release workflow names the installer and disk images after the tag.

**Code signing.** The installer isn't signed, so Windows SmartScreen warns about an unknown
publisher ("More info" → "Run anyway"). Signing needs a code-signing certificate, for example via
Azure Trusted Signing; it can be added to the workflow later.

# Later additions

**Chapters and verses per book.** In the deck editor's *Forms* tab, every book has its own field:
chapters (`1-3; 11`), verses (`45:1-10`, `11:5`) or a range across chapters (`2:4-3:24`),
separated by semicolons, or empty for the whole book. A book name at the start (`Genesis 1-3`) is
ignored, and `12.1-3` works as `12:1-3`. Parts are sorted and merged; a range from verse 1 or to a
chapter's last verse is kept as whole chapters. Typing ticks the book; invalid input (a chapter
or verse the book doesn't have) is marked in red and explained. A deck can combine passages from
several books. `DeckConfig.passages` holds one `Passage` per range (book, chapters, and
`verse_from`/`verse_to` when it starts or ends inside a chapter); `parse_passages` and
`format_passages` in `decks.py` convert to and from the text form, and `passage_nodes` turns a
passage into a range of word nodes. The verse fields are saved only when used, so decks with
whole chapters stay readable by versions of Vocab from before verses.

**Exporting and importing decks** (`deckfile.py`). *Export…* in a deck card's ⋯ menu and *Import deck…* on the
front page (both also in the File menu) save and load a deck as a `.vocabdeck` file: JSON with the deck's settings, the BHSA
version, and the user's own glosses for the deck's words in its gloss language. Learning progress is
not included. On import, the user's own glosses are never overwritten, a name already in use gets a
number, and files from a newer app version, unknown plans or unknown books are refused with a
message. The installer registers `.vocabdeck`, so double-clicking a file starts Vocab and imports it
(`Vocab.exe deck.vocabdeck`).

# macOS

The same app runs on macOS; GitHub Actions builds it on Apple's runners, so no Mac is needed to
release it. Each release has two disk images: `Vocab-<version>-macos-apple-silicon.dmg` (M1 and
newer, built on `macos-15`) and `Vocab-<version>-macos-intel.dmg` (built on `macos-15-intel`). The
disk image holds `Vocab.app` and a link to *Applications* to drag it onto.

| What | Where |
|---|---|
| `Vocab.app` bundle, icon, Info.plist (version, `.vocabdeck` file type) | the `MAC` branch of `packaging/vocab.spec` |
| Mac icon | `packaging/vocab.icns`, written by `packaging/make_icon.py` (with the margin macOS icons have) |
| Progress | `~/Library/Application Support/Vocab/user.sqlite` (`store.user_data_dir`) |
| Opening `.vocabdeck` files from the Finder | `VocabApplication` in `gui/app.py` handles Qt's `FileOpen` event, also while the app runs |
| Disk image | `hdiutil` in the `macos` job of the workflow |

To build on a Mac yourself (Python 3.12 from python.org or Homebrew):

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pyinstaller pytest
python3 build_db.py                                  # needs text-fabric and the BHSA data
.venv/bin/pyinstaller packaging/vocab.spec --noconfirm
dist/Vocab.app/Contents/MacOS/Vocab --self-test selftest.txt
```

**Light and dark mode** (`gui/theme.py`). Vocab follows the system's setting, also when it changes
while the app is open, or the user's choice in *View → Appearance* (System, Light, Dark; kept with
`QSettings`). Every colour is named once in `LIGHT` and `DARK`; code asks for `C.muted`, never a
hex value, and the style sheet is a template filled from the colours in use. When the mode
changes, `theme.apply` sets the palette and style sheet and swaps the colours already written
into open labels and widgets (the `INLINE` colours, which must stay distinct in each mode), so
the study screen keeps its state. Charts read their colours when they paint.

**Not notarized.** PyInstaller signs the app ad hoc (required on Apple Silicon), but it isn't signed
with an Apple Developer ID or notarized, so Gatekeeper asks for confirmation the first time (System
Settings → Privacy & Security → *Open Anyway*). Notarization needs an Apple Developer account
($99/year) and can be added to the workflow later.

**Not yet tested on a real Mac.** The workflow builds, tests and self-tests the app on Apple's
runners, but the app hasn't been opened by hand on a Mac yet.

# English translation

`make_translation.py` links the Berean Standard Bible (BSB, public domain) to the words of both
corpora and writes `sources/translation/bsb_*.tsv.gz`, which are committed, so `build_db.py` needs
nothing else. Run it again only for new sources or another version of the corpora (the files are
keyed to the nodes of BHSA 2021 and N1904 1.0.0; `build_db.py` stops if they don't fit).

* **Hebrew:** [Open Hebrew Bible Project](https://github.com/eliranwong/OpenHebrewBible) by Eliran Wong
  (CC BY-NC 4.0) links an edition of the BSB to BHSA 4c; word numbers go 4c → 2017 → 2021. The text is
  shown per clause; *…* marks words of another clause in between. 98% of the clauses have a text.
* **Greek:** [Clear Bible's alignments](https://github.com/Clear-Bible/Alignments) (CC BY 4.0) link the BSB to
  the SBLGNT; MACULA Greek's table maps Nestle 1904 to the SBLGNT. The text is shown per verse.
* **Highlighting:** 80% of the Hebrew and 88% of the Greek words have a counterpart; for nouns, verbs
  and adjectives it is 92–98%. The object marker has none, and *w-* and the article only when the
  translation has *and*, *the* etc. at that place.

# Greek New Testament

The database (schema 3) holds two corpora, built by `build_db.py`:

| Corpus | Source | Licence |
|---|---|---|
| `bhsa` | BHSA 2021 (ETCBC), Hebrew and Aramaic | CC BY-NC 4.0 |
| `n1904` | Nestle 1904 Greek NT, Text-Fabric edition [N1904](https://github.com/CenterBLC/N1904) 1.0.0 (CBLC/ETCBC), based on [MACULA Greek](https://github.com/Clear-Bible/macula-greek) | MIT; MACULA CC BY 4.0 |

* **Glosses** for Greek come from [Bible Online Learner](https://github.com/EzerIT/BibleOL)
  (Ezer IT Consulting), used with permission. The files are kept unchanged in `sources/bibleol/`
  (commit in `SOURCE.txt`) and linked to N1904 by Strong's number, preferring the entry whose lexeme
  is the lemma: every Greek lemma gets a gloss in Danish, English and Dutch, nearly all in Portuguese
  and Swahili, and the frequent ones in Spanish (Amharic is empty in the source and left out).
* **Corrections** to glosses from the sources go in `sources/gloss_corrections.csv` (with a note
  why), applied after the sources.
* **Numbering:** Greek words, verses and sentences get node ids from 10,000,000 and books
  `book_order` from 101, so the two corpora never collide and every book is still one contiguous
  range of words. Lexemes are `grc:<lemma>` (NFC).
* **Context:** each Greek word records the range of words shown with it (`ctx_from`, `ctx_to`): the
  smallest clause with 4–30 words, otherwise the sentence or a 30-word window of it.
* **Statistics** are per corpus: a card each on the statistics page, with coverage per book on
  its *Details* page. Deck cards show the corpus as a label (`CORPUS_LABELS` in `decks.py`).
* **Worked out in advance:** the grammatical forms (`word_forms`, see `forms.py`) and the cards and
  examples of the reading decks (`script_units`, see `script.py`) take seconds to work out, so they
  are stored. After a change to those rules, build the database again (the tests say so).
* **Decks** have a `corpus` (`bhsa` or `n1904`). Greek decks filter by tense, voice and mood (verbs
  only); Hebrew decks by stem, tense and suffix. Proper nouns get `sp = 'nmpr'` as in the BHSA.

To rebuild, Text-Fabric needs N1904 once: `from tf.app import use; use('CenterBLC/N1904')`.
`python build_db.py --no-n1904` builds the Hebrew Bible only.

# Daily reminder (`reminder.py`, `gui/reminder_dialog.py`)

*File → Daily reminder…* registers a daily check with the operating system, for the current user
and without administrator rights. At the chosen time, and by default every 3 hours after it up to
21:00 (`check_times`: 08:00 gives 08:00, 11:00, 14:00, 17:00 and 20:00), the system starts
`Vocab --check-due`, which counts the cards to review now (`reminder.due_words`: learned or
learning cards whose due time has passed, in at least one deck, each card once), shows a
notification if there are any, and quits. Cards in no deck, e.g. from a deleted deck or stems
from a deck that no longer splits stems, are never shown, so they are not counted.

| | Windows | macOS |
|---|---|---|
| Registration | Task Scheduler task *Vocab review reminder* (`schtasks /XML`), a daily trigger per check, with *run as soon as possible after a missed start*. Windows doesn't reliably catch up after sleep, so the task also runs a minute after waking (System event Power-Troubleshooter 1), logging on and unlocking (for the current user) | LaunchAgent `~/Library/LaunchAgents/io.github.ch-jensen.vocab.reminder.plist` (`launchctl bootstrap`), a `StartCalendarInterval` entry per check; launchd runs a missed check on wake |
| Notification | a tray icon's message (a toast on Windows 10/11); clicking it opens Vocab | `osascript … display notification` (macOS shows it as from Script Editor) |
| Removal | turning it off, and the uninstaller (`[UninstallRun]` in `vocab.iss`) | turning it off; dragging the app to the Bin leaves the agent, which then fails silently |

A check with nothing due shows nothing, so the repeated reminders stop once the day's words are
done. `should_notify` keeps the extra checks (wake, log-on, unlock) quiet outside the reminder
hours (the chosen time to an hour after the last check) and within an hour of the last
notification (`reminder_last_shown`). `LAYOUT` in `reminder.py` is raised when the task changes,
so an updated app registers it again. The setting is the meta keys `reminder_time` (`HH:MM`) and `reminder_repeat` (`1`/`0`). The registered command is kept in
`reminder_command`, and at start-up the app registers again if it has moved (e.g. a new install
folder). From source, the task runs `pythonw -m vocab.gui --check-due` in the `desktop` folder.

**Not yet tested on a real Mac.**
