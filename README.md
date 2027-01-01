<p align="center">
  <img src="desktop/packaging/vocab-256.png" width="128" alt="Vocab logo: an aleph on an amber tile">
</p>

<h1 align="center">Vocab</h1>

<p align="center">
  Learn the vocabulary of the Hebrew Bible and the Greek New Testament from the words as they
  actually occur in the text.
</p>

<p align="center">
  <a href="https://github.com/ch-jensen/Vocab/releases/latest"><b>Download for Windows and Mac</b></a>
  · <a href="#licence">Licence</a>
  · <a href="desktop/README.md">For developers</a>
</p>

<p align="center">
  <img src="images/Vocab%20desktop.png" width="800" alt="The study screen: a clause from Jeremiah 25:13 with the word being asked highlighted, and the feedback after a correct answer">
</p>

Vocab is a vocabulary trainer for Biblical Hebrew, Aramaic and New Testament Greek. Instead of
drilling dictionary forms,
it shows you a word **as it is written in a real verse**, with its prefixes, suffixes and vowels,
in its clause. You give the meaning, and Vocab works out when you should see the word again.

## The idea

**Knowing a word is not a yes-or-no matter.** A word is *active* when you have met it recently and
recognised it quickly and reliably; it becomes *inactive* when you haven't. Vocabulary practice is
therefore never finished, and the useful question is which words need your attention today.

Vocab answers that with three principles:

1. **Attested forms, not dictionary entries.** Every review shows a different occurrence of the
   word from the Hebrew Bible, so you learn to recognise וַיֹּאמֶר, לֵאמֹר and אָמַרְתָּ, not only
   the dictionary form אמר. Forms you haven't seen yet come first. That is the skill you need for
   reading the text.
2. **The most useful words first.** The predefined plan introduces words from the most to the least
   frequent. A few hundred words already cover most of the text: Vocab shows you how much of each
   book you can read with the words you know.
3. **Spaced repetition.** Words come back just before you would forget them. Vocab uses FSRS, the
   scheduling algorithm of [Anki](https://apps.ankiweb.net), and can fit it to your own memory.

The Hebrew Bible comes from the [BHSA](https://github.com/ETCBC/bhsa) (Biblia Hebraica Stuttgartensia
Amstelodamensis, version 2021), the linguistic database of the Hebrew Bible made by the ETCBC. The
Greek New Testament is the Nestle 1904 text from [N1904](https://github.com/CenterBLC/N1904), made by
the Center of Biblical Languages and Computing and the ETCBC, with Greek glosses from
[Bible Online Learner](https://learner.bible).

## Getting started

1. **[Download Vocab from the latest release](https://github.com/ch-jensen/Vocab/releases/latest).**
   No Python or other software is needed, nor administrator rights.
   * **Windows:** run `VocabSetup-….exe`. Windows may warn that the publisher is unknown, because
     the installer isn't code-signed: choose *More info* → *Run anyway*.
   * **Mac:** take the `.dmg` for your Mac: `apple-silicon` for M1 and newer, `intel` for older
     Macs (see Apple menu → *About This Mac*). Open it and drag Vocab to *Applications*. The app
     isn't notarized by Apple, so the first time macOS says it can't verify it: open
     *System Settings → Privacy & Security*, scroll down and click *Open Anyway*.
2. Click the **New deck…** card, choose the text (Hebrew Bible or Greek New Testament) and
   *Vocabulary*, and save: the deck starts with the most common words. Or click *Next* to make your
   own selection.
3. Click **Study** on the deck's card. Type the meaning and press Enter, or switch the deck to
   *show the answer and rate yourself*, as in Anki.

The front page shows a card for each deck, with its text, your progress and today's new, learning
and due words. *Study* is faded when a deck has nothing left for today. The **⋯** button on a card
(or a right-click) edits, exports or deletes the deck. Drag a card to put your decks in the order
you like; new decks come last. A bar at the top shows your study streak,
the words you have learned, your reviews in total and over the last week, and a link to the
statistics.

Your progress is saved automatically (Windows: `%APPDATA%\Vocab`; Mac:
`~/Library/Application Support/Vocab`). It is kept when you update or remove the app. To update,
install a newer version over the old one.

## How studying works

Each word is in one of three groups, shown at the top of the study screen (hover over them for an
explanation):

| | |
|---|---|
| **New** | Words you haven't seen yet, up to the deck's daily limit (10 by default). |
| **Learning** | Words you have just met or just forgotten. They come back after short steps (1 minute, then 10 minutes) until they *graduate*. The number in parentheses counts those coming back later today. |
| **Due** | Learned words whose interval (days, weeks, months) has run out, so they are up for review today. Forget one and it goes back to learning. |

When nothing is due, the session ends with *Finished for now*. Words still in learning come back
later the same day, and the app tells you when.

**Typed answers** accept any of the listed glosses, ignore text in parentheses and a leading "to",
and forgive small typos. They are rated by correctness and speed: a wrong answer counts as *Again*,
a slow or misspelt one as *Hard*, a quick one as *Easy* (long answers get more time). In **self-graded mode** you show the answer
and choose Again, Hard, Good or Easy yourself (keys 1–4); the next word follows at once.

## Features

* **Hebrew, Aramaic and Greek.** Decks from the Hebrew Bible or the Greek New Testament (Nestle
  1904), each shown in its own direction and font. Greek decks can select by tense, voice and mood.
* **Decks.** Predefined plans for Hebrew, Aramaic and New Testament Greek, ordered by frequency, or your own selection
  by part of speech, frequency rank, verbal stem, tense, pronominal suffix, and books with their own
  chapters and verses (for example Genesis 1–11 and 37–50 together with Jonah, Genesis 2:4–3:24,
  Exodus 20:1–17, or the verbs in the piel).
  Optionally, each verbal stem can be learned as a separate word, or one general meaning can be
  used for all stems of a verb. Progress is shared between decks.
* **Learning to read.** A *Reading* deck (choose *Reading* in a new deck) teaches the
  Hebrew or Greek script in stages, each card shown in a real word from the text with the part
  asked about coloured. Type its name (stage 1) or its transliteration (stages 2–4); the
  sound is shown with the answer.
  1. *Letters*: Hebrew words without vowels (shin and sin keep their dot); final forms are
     named as such (*final mem*).
  2. *Simple syllables*: a letter and a vowel (Hebrew: patah, qamets, … hireq yod, holem vav,
     shureq, shewa, the hatefs; Greek: rough and smooth breathing, iota subscript, αι, ει, οι,
     ου, αυ, ευ, ηυ, υι), to transliterate: לָ *lā*,
     מִי *mî*, רוּ *rû*, ὁ *ho*, τοῦ *tou*. No reading rule applies to them yet: no dagesh, no
     בגדכפת (the final forms are always soft: ךָ *ḵā*), and no word with a qamets that is or might be
     qamets hatuf, a mappiq, or a patah under a final ח or ע (furtive patah).
  3. *Advanced syllables*: for each reading rule, a syllable in which it applies,
     coloured in its word, to transliterate in the academic (SBL) style: כָּל־ *kol*, וַיֹּא
     *wayyōʾ*, רוּחַ *rûaḥ*, ἄγγε *ange*, Μωϋ *Mōÿ*. Only the exact transliteration counts (ḇ is not
     b, ā is not a; but ī and ū are accepted for i and u); buttons below the answer box type the special letters, and so does
     the plain letter followed by a sign key: `-` for a line (`a-` ā, `b-` ḇ), `.` for a dot (`h.` ḥ),
     `+` for a circumflex or háček (`o+` ô, `s+` š), `,` for the hatefs (`a,` ă, `e,` ĕ), vocal shewa (`u,` ə),
     ś (`s,`) and iota subscript (`o-,` ǭ), `:` for diaeresis (`i:` ï); `'` is ʾ and `c` is ʿ.
     The keys are shown when the mouse is over a button, and under *Help → Keyboard shortcuts*. SBL marks no Greek
     accents, so for Greek this is nasal gamma, diaeresis and elision. The Hebrew rules are
     dagesh lene and forte, mappiq, vocal and silent shewa, qamets hatuf and furtive patah, asked
     only where it is certain how the word is read. The card for qamets hatuf asks for both kinds of
     qamets: long before a meteg and shewa (הָֽיְתָה *hāyə*), or hatuf (חָכְמָה *ḥoḵ*, וַיָּקָם *qom*, כָּל־ *kol*).
  4. *Words*: 300 frequent words of the Hebrew Bible or the New Testament, prefixes included and
     without near-identical forms, to transliterate whole: וַיֹּאמֶר *wayyōʾmer*, הָאָרֶץ *hāʾāreṣ*, αὐτοῦ *autou*.
     (Hebrew: only words whose transliteration the points settle.)

  Letters come in the order of the alphabet, other cards in order of frequency. A stage opens once everything in the stage before it is
  learned, i.e. has left learning, and the earlier cards keep coming back for review; students
  who know a stage can start at a later one.

  [The guide to the four stages](docs/reading.md) explains what each stage asks and the grammar it
  requires, for Hebrew and Greek.
* **Making a deck** starts with three questions: the text, what to train (*Reading*, *Vocabulary* or
  *Grammar*) and the name. Then come the steps: *Words* (which words, and where in the Bible), *Forms*, *Test* (grammar
  decks) and *Study*. Each step only offers what fits the choices before it: a deck of nouns has no
  tenses to choose or to test, and a step with nothing to choose is left out. The number of words in
  the deck is shown all the time, and you can save at any step.
* **Learning grammar.** A *Grammar* deck trains parsing in Hebrew, Aramaic and
  Greek.
  * *Which forms*: choose language, part of speech and frequency rank (all by default), and then verbal
    stem, tense, verb class (I-nun, II-waw, III-he, …), state, pronominal suffix and passages; for Greek
    tense, voice, mood and verb class.
    *Common forms only* makes a smaller deck: the most frequent forms that together make up 90% of the
    words chosen (counted for each part of speech), e.g. 66 instead of 168 forms of III-he verbs without suffix.
  * *What is tested*: choose the features to ask, e.g. part of speech, person, gender, number, stem, tense, verb class,
    lexeme, state, case, or the person, gender and number of the suffix. A noun is not asked its tense, and words with
    nothing to parse, such as conjunctions, are only in decks that test the part of speech.
    There you mark the part of speech first, and then the boxes for the one you chose appear.
  * *Answering*: click the right box for each feature (1st, 2nd, 3rd, unknown), or show the answer and rate yourself as in Anki.
    *Unknown* is right when the form doesn't show the feature, e.g. the person of an infinitive. With
    boxes to mark, everything must be right; otherwise the card counts as forgotten, and you see what was wrong.
  * *Forms with several parsings*: תִּקְטֹל can be 2nd masculine or 3rd feminine singular. Vocab then says
    which features the context decides. If the clause isn't enough, *Give a hint* marks one feature that
    settles it (e.g. masculine), so that you can work out the rest. There is no hint if it would be the whole answer, e.g. absolute or construct. After the
    answer you see what else the form can be, and whether your answer would fit it elsewhere.
  * A card is a grammatical form, e.g. qal wayyiqtol 3rd person masculine singular of a III-he verb, and
    each review shows it in another word from the text. The answer says how often the form occurs, in
    any word, in the texts chosen. New forms come in a mixed order that you can't predict: common
    forms are likelier, but 1st, 2nd and 3rd person, for example, come about equally often. Decks that
    test the same features share their progress.

  Verb classes follow the letters of the root (הלך and לקח are not treated as I-yod or I-nun, though they
  are inflected like them); a verb can have several, e.g. נטה I-nun and III-he. A deck has only the
  verbs that belong to the chosen classes completely: with III-he alone you get בנה, but not נטה, which needs
  both I-nun and III-he. A word with a pronominal suffix has the state *with
  suffix*. Nouns whose gender the BHSA leaves open, like many cases of אֶרֶץ, are left out when the
  gender is tested.
* **Explain this card.** After each answer, *Explain this card* (the light bulb) asks an AI: in a Reading deck what was wrong in
  your transliteration, otherwise how the form comes from its lexeme. The arrow on the button chooses
  where:
  * *Chat in Vocab*: a chat beside the card, where you can ask further questions. It needs your own API
    key from Anthropic (Claude) or OpenAI (ChatGPT), who charge your account a small amount per question;
    choose the AI and the model, and enter the key, under *File → AI chat settings…*. The key is kept in
    the computer's password store.
  * *In the browser*: copies the question and opens Claude, ChatGPT, Gemini or Copilot, where you paste
    it. This needs no key.

  The correct answer and the parsing come from Vocab's data, but the explanations can contain mistakes.
  Nothing is sent until you ask, and then only the card, your answer and your questions.
* **Sharing decks.** Export a deck to a `.vocabdeck` file and import it on another computer, or give
  it to your students (double-clicking the file imports it). The file contains the deck's settings
  and your own glosses for its words, but not your learning progress; on import, the recipient's
  own glosses are kept.
* **Statistics.** Your overall progress (study streak, reviews over the last 30 days and those
  due in the next 30), and a card for each language you study (Hebrew, Greek) with a bar for
  *Reading*, one for *Grammar* (the average progress of your grammar decks) and one for
  *Vocabulary* (how much of the text you know). *Details* has these
  blocks: *Reading*, with the cards learned in each of the four stages, over all reading decks;
  *Grammar*, with your progress in each grammar deck, where common forms count for more than rare
  ones;
  *Vocabulary*, with how much you know of each book and your progress per deck; and the
  language's reviews over the last and next 30 days. As in Anki, learned
  words are split into *young* and *mature* (an interval of 21 days or more), with retention
  for each. Reading and grammar reviews count towards the streak and the overall charts; letters,
  syllables and forms are not counted as words learned.
* **Daily reminder.** *File → Daily reminder…* shows a notification at a time you choose when
  you have words to review, even when Vocab is closed, and again every 3 hours (until 21:00)
  while words are still waiting; once you have studied, the reminders stop. If the computer is
  off or asleep at a check, the reminder comes when it wakes up or you log on (within the
  reminder hours, and at most once an hour). It is kept in Task Scheduler (Windows) or as a
  LaunchAgent (Mac) for your user only, and is removed when you turn it off (on Windows also when
  you uninstall Vocab).
* **Personal scheduling.** At the bottom of the statistics page: after 400 reviews, FSRS can be fitted to your own answers, so intervals
  match how quickly *you* forget. The fit is only used if it predicts your answers better.
* **Glosses.** Hebrew: English (from the BHSA) and Danish. Greek: Danish, English, Dutch,
  Portuguese, Swahili and (partly) Spanish, from Bible Online Learner. Edit any gloss while
  studying, or import a `[Language]_glosses.csv` file to study with glosses in another language.
* **English translation.** With the answer you see the clause (Hebrew) or verse (Greek) in the
  Berean Standard Bible, with the word you are learning highlighted where it has a counterpart.
  It can be turned off for each deck.
* **Light and dark mode.** Vocab follows your system's setting, or choose *View → Appearance*.

Qere/ketiv cases are not asked about. The program runs on Windows 10 and 11 (64-bit) and on
macOS 11 or newer (Apple Silicon and Intel). The source
code and build instructions are in [`desktop/`](desktop/README.md).

## Licence

Vocab is © 2020–2026 Christian Canu Højgaard and licensed under the
**[Creative Commons Attribution-NonCommercial 4.0 International licence (CC BY-NC 4.0)](https://creativecommons.org/licenses/by-nc/4.0/)**,
the licence of the BHSA 2021 data it is built on. See [LICENSE](LICENSE).

This means you may use, share and adapt Vocab freely, **but not commercially**, and you must give
appropriate credit, including to the BHSA:

> Greek New Testament: Nestle 1904, Text-Fabric edition N1904 by the Center of Biblical Languages
> and Computing and the ETCBC (MIT), based on MACULA Greek by Clear Bible (CC BY 4.0). Greek
> glosses: Bible Online Learner, Ezer IT Consulting.

> English translation: Berean Standard Bible (public domain). Links to the BHSA:
> [Open Hebrew Bible Project](https://github.com/eliranwong/OpenHebrewBible) by Eliran Wong
> (CC BY-NC 4.0); links to the Greek text: [Clear Bible](https://github.com/Clear-Bible/Alignments)
> (CC BY 4.0); adapted for Vocab.

> Data: BHSA (Biblia Hebraica Stuttgartensia Amstelodamensis), version 2021, by the Eep Talstra
> Centre for Bible and Computer (ETCBC), Vrije Universiteit Amsterdam, licensed under CC BY-NC 4.0.
> https://github.com/ETCBC/bhsa

The desktop app also includes the following components under their own licences:

| Component | Licence |
|---|---|
| [Ezra SIL](https://software.sil.org/ezra/) font, © SIL International | [SIL Open Font License 1.1](https://openfontlicense.org) |
| [py-fsrs](https://github.com/open-spaced-repetition/py-fsrs) and [fsrs-rs-python](https://github.com/open-spaced-repetition/fsrs-rs-python) | MIT |
| [Qt for Python (PySide6)](https://doc.qt.io/qtforpython/) | LGPL v3 |
| [Python](https://www.python.org) | Python Software Foundation License |

## The original notebook version

Vocab started in 2020 as a Jupyter notebook (`Vocabulary training.ipynb` with `Vocab.py`), using
[Text-Fabric](https://github.com/annotation/text-fabric) and its own spacing algorithm based on
response time, mistakes and time since the last answer. It is still in this repository and
works as before; the desktop app grew out of it. A user manual is in
`User manual Vocab 30.10.25.docx`.

<img src="images/Vocab%20training.png" width="600" alt="The notebook version">

To run it, install the requirements and open the notebook in Jupyter, with `Vocab.py` in the same
folder:

```
pip install text-fabric jupyter ipywidgets ipython
```

To practise with glosses other than the default English ones, add a file named
`[Language]_glosses.csv` (for example `German_glosses.csv`) in the layout of
[Danish_glosses.csv](Danish_glosses.csv) to the same folder. The same files can be imported into the
desktop app.

**History**

* Dec. 21 2020: First version, with English glosses and an algorithm that tracks learning and picks the words to practise.
* Feb. 11 2022: Glosses in other languages, and widgets for choosing the words to learn (e.g. verbal stem, tense).
* Oct. 31 2025: Small fixes.
* Jan. 5 2026: Average time added to the statistics; requirements file.
* Nov. 26 2026: Desktop app for Windows (version 0.1.0) with FSRS scheduling, decks, statistics and an installer.
* Nov. 28 2026: Greek New Testament (Nestle 1904) with glosses from Bible Online Learner; statistics per text; deck cards on the front page.
