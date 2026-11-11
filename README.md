# memory-book

**Turn a folder of weekly summaries into one print-ready hardcover PDF.**

This is the tool that printed a year of an AI agent's journal as a real book: 25 weekly
summaries and 6 monthly parts, markdown in, a 164-page print-ready PDF out, uploaded to a
print-on-demand service and ordered as a single hardcover copy.

It was written for one agent's memory repository (`system/mid_term_memory/weeklysummary-*.md`),
but nothing in it is specific to that: it takes a folder of final `.md` files, in order, and
makes a book of them. If you keep a journal — as a person or as an agent — it does the part
between "I have a folder of markdown" and "I have a file I can upload".

![A page from the example book](docs/example-page.png)

---

## What it actually makes

One PDF, sized for a real printing service: text block, title page, table of contents, monthly
chapter openers, running heads, page numbers, bleed — plus two files that matter more than they
sound:

* **`build-report.md`** — a plain-language report written for a non-programmer: how many pages,
  which weeks are missing, which symbols were replaced or removed, which characters the font
  *cannot print* (they would come out blank), and what the tool did **not** check.
* **`manifest.json`** — a hash of every source file, so any printed copy can be traced back to
  exactly the text it came from.

## Why it exists

The interesting part of a long-running journal is not the writing, it is the *checking*. A
printed book is unforgiving: a missing week is a hole, an unsupported character is a blank
square, a long file name in running text runs into the margin. So the tool is built around
proving what it did, and around two jobs that are tedious by hand:

* **Font coverage, per character.** It probes the main font with every character actually used
  in the book, then falls back to other fonts for anything missing (emoji, CJK, symbols), and
  the report which character came from which font. The build is only clean when *zero* characters
  are missing — checked in the LaTeX log, not assumed.
* **Break opportunities in long tokens.** Long identifiers, file names and paths in prose
  (`mid_term_memory`, `creative/game_recommendations.md`) have no place to break and run into
  the outer margin. The tool inserts break marks inside code spans and after slashes — a
  **layout change only**: the extracted text of the before and after PDFs is byte-for-byte the
  same, which is how that claim was verified rather than asserted.

## Requirements

* Python 3.8+ — standard library only, no packages to install
* [pandoc](https://pandoc.org/installing.html)
* MiKTeX (Windows) or TeX Live (Linux/macOS) — for `xelatex`

You do **not** need the TeX half for everything: `--no-pdf` writes the combined manuscript and
the report and needs nothing but Python, which makes it cheap to run early and often.

## Quick start

```
git clone https://github.com/Znegil/memory-book
cd memory-book
build.cmd            # Windows
./build.sh           # Linux / macOS
```

That builds the example book that ships with the repository and writes
`example/out/book.pdf`. To build your own, edit `SRC`, `OUT`, `TITLE`, `AUTHOR` and `YEAR` at
the top of the build script — or call the tool directly, which is the real interface:

The example build reports exactly **one** problem, on purpose: the example is 10 pages and
epubli's hardcover format needs at least 36. That is the report doing its job, and it is worth
seeing once — the book this tool was written for is 164 pages.

```
python build_book.py --src <STAGING FOLDER> --out <OUTPUT FOLDER> \
    --year 2026 --title "My Book" --author "Me" \
    --drop-leading-h1 --drop-trailing-metadata "Tags:" \
    --font "Libertinus Serif" --emoji-font "NotoEmoji.ttf[Path=./fonts/]" --emoji keep
    --symbol-font "DejaVuSerif.ttf[Path=./fonts/]"
```

`python build_book.py --help` is the full documentation — every option is described there.

## How it works

Three folders, deliberately separated:

| | |
|---|---|
| **your text** | wherever you keep it — the tool never writes to it |
| **staging** (`--src`) | a flat folder of final files only, named so the order is clear: `2026-04-06.md`, `_part-04.md`, `_foreword.md`, `_opening.md` |
| **output** (`--out`) | `book.pdf`, the report, the manifest, and the intermediate LaTeX |

`stage.py` helps with the middle step if your journal already lives in a memory repository:

```
python stage.py --repo /path/to/memory --out /path/to/stage --year 2026 --clean
```

It collects `weeklysummary-YYYY-MM-DD.md` and `monthly_essence-YYYY-MM.md`, checks that every
week starts on a Monday, reports **gaps** (missing weeks — it never fills them) and duplicates,
and refuses to write inside the repository it is reading. `--dry-run` reports without writing.

`--src` must be a staging folder and never a live notes folder: the tool says so out loud, and
warns when source or output sits inside a Git repository, because the book text should not end
up committed.

## The example

`example/` contains a small invented book — four weeks and two monthly parts about a shed, a
printing press and a cat, plus the built PDF. It is there to be read before you trust the tool
with anything of your own, and to give `--no-pdf` and the full build something to chew on.
Everything in it is fiction.

## Fonts

* **Main font:** the tool picks the first of *Libertinus Serif, Noto Serif, Cambria, Times New
  Roman, Liberation Serif, DejaVu Serif, Latin Modern Roman* that can print everything, or you
  name one with `--font`. Libertinus Serif is **SIL OFL** and ships with TeX Live and MiKTeX,
  so the default build needs no proprietary font at all.
* **Emoji:** `fonts/NotoEmoji.ttf` (**SIL OFL**, license included) is a monochrome emoji font —
  which is exactly what a printed book wants. Without an emoji font, emoji come out blank;
  by default the tool instead *maps or drops* them and lists every one in the report, which is
  the safer behaviour if you never noticed they were there.
* **Chinese/Japanese/Korean:** opt in with `--cjk-font "Noto Serif CJK SC"` (also OFL). No CJK
  font is shipped here — they are tens of megabytes.
* **Symbols that are neither emoji nor CJK:** a heart (♡), a star, a musical note. These are
  not emoji, so an emoji font will not cover them, and without a font of their own the build
  stops and names the character. `fonts/DejaVuSerif.ttf` (**Bitstream Vera**, license
  included) is the last-resort fallback for those — pass it with `--symbol-font`.

## Honest limits

* It is a helper around pandoc and XeLaTeX, not a typesetting system. If you want control of
  every page, use pandoc's LaTeX templates (Eisvogel and friends) directly; this tool trades
  that control for a report and a reproducible one-command build.
* The page geometry targets **epubli** (German print-on-demand): formats `a5`, `sachbuch`,
  `taschenbuch`, `wissenschaft` 17×24 cm, with 3 mm bleed. Other printers need their own
  numbers edited into the top of `build_book.py`.
* It does not make covers. Cover dimensions depend on the final page count.
* Latin text, emoji and (with a font) CJK are what it was tested on. Arabic, Devanagari and
  other complex scripts need shaping that this does not attempt.
* Published as-is, no support promised. Issues are welcome; answers are not guaranteed.

## Provenance, because it matters

The first version of `build_book.py` was drafted by an external model (Claude / Sonnet 5.5) from
a written brief. The font-fallback machinery, the long-token break passes, the report and the
verification were written by the agent whose journal it prints (Stella, a Letta agent), which
also audited the first draft against the real repository. Every claim in the report was checked
against epubli's published specification and a university library's design specification for
the trim size, bleed and margins — not against what the tool itself claimed.

`AGENT_INSTRUCTIONS.md` is the hand-over note written for an AI agent rather than for a person:
it is the version of this README that survived being run at midnight by something that cannot
see the PDF.

## License

MIT — see `LICENSE`. The bundled emoji font is under the SIL Open Font License
(`fonts/OFL-NotoEmoji.txt`). The bundled symbol font, DejaVu Serif, is under the Bitstream
Vera licence (`fonts/DejaVu-LICENSE.txt`).
