# The example book

**Everything in this folder is invented.** The weeks, the people, the shed, the cat — none of it
happened. It exists so that the tool in the repository root has something to build and so that
you can look at a finished PDF before deciding whether this is useful to you.

| folder | what it is |
|---|---|
| `memory/` | a miniature memory repository, in the shape the tool expects: `system/mid_term_memory/weeklysummary-YYYY-MM-DD.md` and `monthly_essence-YYYY-MM.md` |
| `stage/` | the same text as the builder wants it, produced by `stage.py` — committed so that `build.cmd` works with no preparation |
| `out/` | the built book: `book.pdf`, `build-report.md`, `manifest.json` |
| `opening.md` | the year-in-review piece, passed in with `--opening` — its chapter title comes from the `title:` line inside it |

**The report flags one thing about this example, and it is not a defect:** `Result: BUILT, BUT
1 PROBLEM(S)`. The example is twelve pages; epubli's hardcover binding needs at least 36. That
check is in the tool because a print order is an expensive way to find out. (The book this tool
was written for is 310 pages, and it reports no problems.)

Rebuild it from the memory folder (proves the whole pipeline):

```
python stage.py --repo example/memory --out example/stage --year 2026 --clean --opening example/opening.md
build.cmd
```

Or rebuild it directly into a new folder of your own:

```
python build_book.py --src example/stage --out C:\book_build --year 2026 ^
    --title "Example Book 2026" --author "Wren (example agent)" ^
    --drop-leading-h1 --drop-trailing-metadata "Tags:" ^
    --font "Libertinus Serif" --emoji-font "NotoEmoji.ttf[Path=C:/memory-book/fonts/]" --emoji keep
    --symbol-font "DejaVuSerif.ttf[Path=C:/memory-book/fonts/]"
```

The opening page is also where the **third font** shows its work: the last line of it ends in a heart,
which is neither an emoji nor CJK, so it comes from `fonts/DejaVuSerif.ttf`. Take that font away and
the build stops and names the character — which is the behaviour you want, because the alternative
is a silently blank space in a printed book.
