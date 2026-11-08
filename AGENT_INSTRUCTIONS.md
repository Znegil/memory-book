# Task: Prepare the year-end book (weekly summaries + monthly parts -> one print PDF)

The script `build_book.py` (same folder) turns a folder of final Markdown files into one
print-ready PDF for epubli (hardcover, text only, one private copy). The agent prepares the
files and reads the report. **The agent does not write or change any book text.**

## How the work is split

| Step | Where | When |
|---|---|---|
| **Staging**: copy final files into a staging folder | the agent's side | continuously, as weeks are finished |
| **Early check** (`--no-pdf`): gaps, duplicates, symbols | anywhere, needs only Python | any time; cheap, no TeX |
| **Render**: PDF | the user's Windows PC (MiKTeX + pandoc) | once, at year end (and for test runs) |

There is no weekly PDF build and no PDF in Git.

## Golden rules

1. **Never change the text.** The only automatic changes are the ones the report lists:
   the symbol table (emoji-like symbols) and the one trailing line named with
   `--drop-trailing-metadata`. Nothing is shortened, polished or re-summarised.
2. **Never invent anything**: no foreword, no titles, no missing weeks. A foreword or
   afterword exists only if the user wrote or approved it.
3. **Report problems, don't repair them.** If the script aborts or warns, tell the user.
   Never rename, merge or delete source files on your own.
4. **`--src` is a staging folder**, never the live memory folder. The script warns if the
   source or output folder sits inside a Git repository.
5. **Private stays private.** Never upload or send the PDF. The user uploads it to epubli
   personally, using "print book" (private print), not "publish book".
6. **Commit only `build-report.md` and `manifest.json`.** `manuscript.md` and the PDF stay
   outside the repository (the report says where they are).

## The staging folder

Only final files, nothing else. Names the script understands:

| File | Meaning |
|---|---|
| `2026-11-09.md` (or `weeklysummary-2026-11-09.md`, `2026-W45.md`) | one weekly summary. The week is read from front matter (`year:`+`week:` or `date:`), else from `--name-pattern`, else from a date in the file name. Any day of the week works; a non-Monday date is reported. |
| `_part-05.md` or `_part-2026-05.md` | monthly part (chapter opener) for May. `05` is the **calendar month**. Without a year in the name the year comes from `--year` or the weeks in the folder; if that is unclear the script aborts and says so. |
| `_foreword.md`, `_afterword.md` | optional |
| any other `_something.md` | **not included**, and named in the report |

Optional front matter: `title:`, `status:` (anything but a final-type status is skipped with
`--only-final`), `reconstructed: true` (the week was rebuilt from other records).
Exactly one file per week and per month; duplicates abort the build.

A monthly part's title is its front-matter `title:`, else its first `# Heading`
(for example "Monthly Essence - May 2026"), else the month name. It starts a new page, appears
in the contents, and the weeks of that month follow it.

## Early check (any time, no TeX needed)

```bash
python build_book.py --src <STAGING> --out <OUT_OUTSIDE_REPO> --year 2026 --only-final \
    --drop-leading-h1 --drop-trailing-metadata "Tags:" --no-pdf
```

Read `build-report.md` and tell the user in 2-3 lines: weeks included, gaps, warnings.

## Year-end render (Windows PC)

```powershell
python build_book.py --src D:\book_src --out D:\book_build --year 2026 `
    --title "<BOOK TITLE>" --author "<NAME>" --only-final `
    --drop-leading-h1 --drop-trailing-metadata "Tags:" `
    --colophon-file D:\colophon.txt --source-commit <GIT HASH OF THE MEMORY REPO>
```

Defaults: format `wissenschaft` (17 x 24 cm), 10 pt, line spacing 1.06, 3 mm bleed on every side,
English book, font picked automatically. Useful options: `--fontsize 10|11|12`,
`--font-scale 0.95` (5% smaller), `--linespread 1.0|1.15`, `--layout page` (each week on a new
page), `--bleed 0`, `--char-map file.json`, `--strict`, `--strict-chars`, `--font "Name"`.

Colophon file example (printed on the last page; `{files} {weeks} {parts} {reconstructed}
{words} {first_week} {last_week} {commit} {date}` are filled in):

```
Built from {files} files ({weeks} weeks, {parts} monthly parts; {reconstructed} reconstructed
from other records). Source commit {commit}. Built {date}.
```

`--source-commit` is needed because a staging folder has no Git history; without it the
colophon prints "not recorded" and the report warns.

### First run on MiKTeX

- MiKTeX may ask to install packages the first time. Use `--miktex-auto-install` once, or
  answer the prompts. If a run seems to hang, this is the usual reason (the script stops it
  after 30 minutes and says so).
- Fonts: the script tests Libertinus Serif, Noto Serif, Cambria, Times New Roman, Liberation
  Serif, DejaVu Serif and Latin Modern Roman (in this order) with a one-page sample of every special character in the book, and uses
  the first one that has them all. The report's "Font test" section shows what was tried.
  If nothing but Latin Modern works, install the MiKTeX package for Libertinus fonts
  (search "libertinus" in the MiKTeX Console).
- `pdfinfo`/`pdffonts` are probably missing on Windows. The script then reads page size and font
  embedding from the PDF itself and says in the report that this is a simpler check.

## Reading the report

The report is for a non-programmer. Sections: **Summary** - **Problems to fix** (the build is not
good for printing while this is not "None") - **Things to be aware of** - **Symbols replaced or
removed** (table) - **Reconstructed weeks** - **Not checked by this tool** - **Where the files are**
- **Font test**.

| Message | What to do |
|---|---|
| No file for these weeks | Normal if a week was skipped. Report it, never fill it. |
| Not a Monday | Information only; the week containing that date was used. |
| NOT included (name starts with `_`) | A stray file. Ask the user. |
| Symbols not in the table were removed | Ask the user whether one carries meaning; a replacement goes into `--char-map`. |
| The font cannot print these characters | They would be blank. Name file and character; the user decides on a replacement. |
| Page size / fonts / page count problems | Do not upload. Report. |
| "Not checked by this tool" | Always pass these on: the user must look at the PDF and use epubli's upload preview. |

Symbol table defaults: warning sign -> `!`, check mark -> `OK`, cross mark -> `X`;
sparkles, hearts, cloud, scales, anchor -> removed; any other emoji-like symbol -> removed and
listed. Arrows, maths signs and punctuation are real typography and are never touched.

## What to expect (measured, with fake text of similar length)

The font and line spacing decide how many pages the book gets. Same text (60,500 words =
25 weeks + 7 monthly parts), format 17 x 24 cm:

| Font | Size | Line spacing | Pages | Words per page* |
|---|---|---|---|---|
| Liberation Serif (Times-like) | 10 pt | 1.0 | 156 | ~390 |
| Liberation Serif | 10 pt | 1.06 (default) | 162 | ~375 |
| Liberation Serif | 10 pt | 1.15 | 174 | ~350 |
| Liberation Serif | 11 pt | 1.0 | 186 | ~325 |
| DejaVu Serif (very wide) | 10 pt | 1.06 | 196 | ~310 |
| DejaVu Serif | 11 pt | 1.12 (old default) | 258 | ~235 |

*Total words divided by total pages, so title pages, contents and part openers are included;
a full text page holds roughly 350-420 words.

A full year at this density is roughly 300-350 pages (Times-like, 10 pt). Tell the user the real
figure before the final decision on size and price. Libertinus Serif and Noto Serif were not
available for the measurement and will differ somewhat. At 10 pt a line holds about 75
characters, which is on the long side; `--linespread 1.12` or `--fontsize 11` buys readability
at the cost of pages. epubli hardcover allows 36 to 980 pages.

## Year-end checklist

1. Early check: all weeks present? Show gaps to the user.
2. Render; report page count and the "Not checked" list.
3. The user reads the PDF (title page, contents, a month opening, a normal week, last page).
4. Upload to epubli and use its preview. If the page size is rejected or rescaled, try the other
   variant: `--bleed 0` (exactly 17 x 24 cm) versus the default (3 mm bleed, 17.6 x 24.6 cm).
   epubli's pages are not clear on which one hardcover wants.
5. Commit `build-report.md` and `manifest.json`; tag, e.g. `book-2026-v1`.
6. The cover last: its dimensions depend on the final page count (epubli cover calculator).

## Technical notes

- Python 3.8+, standard library only. `--no-pdf` needs nothing else. The PDF needs `pandoc` and
  `xelatex`.
- Output files: `manuscript.md`, `header.tex`, `book.tex`, `book.pdf`,
  `weekly-journal_<format>_<year>.pdf`, `manifest.json`, `build-report.md`.
- Exit codes: `0` built, `1` built with problems, `2` not built because source files are unclear.
- The same input always gives the same `manuscript.md` (the manifest records its hash).

## Added 2026-11-08: fonts and line breaks

- `--emoji-font SPEC` / `--cjk-font NAME`: fonts for characters the main font cannot print
  (emoji, Chinese/Japanese). Without them those characters would be **blank** in the book.
  The report names which fallback font was used for which character.
- **Break opportunities in long tokens** (on by default): the tool inserts invisible break
  marks inside code spans, inside file names in running text and after slashes, so that a long
  path cannot run into the outer margin. This is a **layout change only** - the text stays
  character-for-character the same (checked by comparing the extracted text of the two PDFs).
  `--no-code-breaks` switches it off; the report says how many spans were touched.
- The **Font test** section tests the main font *alone*. A line such as
  "Cambria: missing 75 character(s)" is therefore expected and not a problem as long as the
  build itself reports 0 missing characters - the missing ones come from the fallback fonts.
- `\url{...}` arguments and the link target of `\href{...}` are never touched by the break pass.
