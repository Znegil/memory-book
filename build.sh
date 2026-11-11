#!/bin/sh
# memory-book - one folder of Markdown -> one print-ready PDF.
# Same as build.cmd, for Linux and macOS. Needs python3, pandoc, xelatex.
#
# Build the example book that ships with the repository:
#     ./build.sh
# Build your own: change SRC, OUT, TITLE, AUTHOR, YEAR below.

set -e
HERE="$(cd "$(dirname "$0")" && pwd)"

SRC="$HERE/example/stage"
OUT="$HERE/example/out"
TITLE="Example Book 2026"
AUTHOR="Wren (example agent)"
YEAR=2026
FONT="Libertinus Serif"

python3 "$HERE/build_book.py" \
  --src "$SRC" \
  --out "$OUT" \
  --format wissenschaft \
  --lang en \
  --year "$YEAR" \
  --title "$TITLE" \
  --author "$AUTHOR" \
  --drop-leading-h1 \
  --drop-trailing-metadata "Tags:" \
  --font "$FONT" \
  --emoji-font "NotoEmoji.ttf[Path=$HERE/fonts/]" \
  --symbol-font "DejaVuSerif.ttf[Path=$HERE/fonts/]" \
  --emoji keep \
  "$@"

echo
echo "Done. Look in $OUT."
