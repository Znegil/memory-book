"""Checks the two line-break passes of build_book.py.

Run it from this folder:   python test-line-breaks.py
It writes a small throw-away LaTeX file, lets both passes work on it and compares the
result with what the passes are supposed to do. Nothing is compiled, nothing is touched
except that one temporary file (breaktest.tex, next to this script).

What it guards against, in the order the mistakes actually happened on 2026-11-08:
  * a break marker inside a url or a link target (would print or corrupt the link)
  * a marker landing in the preamble
  * a command prefix emitted twice (\texttt{\texttt{...}})
  * the second pass reading the original span instead of the result of the previous one
  * a single backslash in a replacement string, which re.sub turns into a bell character
  * a second run of the passes changing the file again (they must change nothing)
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
TOOL = HERE / "build_book.py"
TEX = HERE / "breaktest.tex"

if not TOOL.exists():
    sys.exit("build_book.py is not next to this script - put them in the same folder.")

spec = importlib.util.spec_from_file_location("build_book", TOOL)
bb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bb)

BS = chr(92)
TEX.write_text(
    BS + "documentclass{book}\n"
    + BS + "usepackage{foo/bar_baz}\n"
    + BS + "begin{document}\n"
    "See " + BS + "texttt{reference/ironmouse-project.md} and "
    + BS + "texttt{weekly" + BS + "_summary" + BS + "_in" + BS + "_progress.md} here.\n"
    "Plain text: weekly" + BS + "_summary" + BS + "_in" + BS + "_progress and mid"
    + BS + "_term" + BS + "_memory stay readable.\n"
    "Slash pair: consciousness/qualia/AI-specific needs a break.\n"
        "Link: " + BS + "href{https://github.com/example-org/example-repo}"
        "{example-org/example-repo} plus " + BS + "url{http://example.com/a_b/c}.\n"
    + BS + "end{document}\n", encoding="utf-8")

code_spans = bb.make_code_breakable(TEX)
prose = bb.make_prose_breakable(TEX)
out = TEX.read_text(encoding="utf-8")
print("code spans changed:", code_spans, "| prose:", prose)

checks = [
    (BS + "usepackage{foo/bar_baz}", True, "the preamble is untouched"),
    (BS + "texttt{reference/" + BS + "allowbreak{}ironmouse-" + BS + "allowbreak{}project.md}", True,
     "a path in a code span breaks after the slash and after the hyphen"),
    (BS + "texttt{weekly" + BS + "_" + BS + "allowbreak{}summary", True,
     "underscores in a code span break"),
    ("weekly" + BS + "_" + BS + "allowbreak{}summary" + BS + "_" + BS + "allowbreak{}in"
     + BS + "_" + BS + "allowbreak{}progress and mid" + BS + "_" + BS + "allowbreak{}term"
     + BS + "_" + BS + "allowbreak{}memory", True, "a file name in running text breaks"),
    ("consciousness/" + BS + "allowbreak{}qualia/" + BS + "allowbreak{}AI-specific", True,
     "slashes in running text break"),
        (BS + "href{https://github.com/example-org/example-repo}", True, "the link target is untouched"),
        ("{example-org/" + BS + "allowbreak{}example-repo}", True, "the visible link text may break"),
    (BS + "url{http://example.com/a_b/c}", True, "a url argument is untouched"),
    ("example.com/" + BS + "allowbreak{}a_b", False, "no marker inside a url argument"),
    (chr(7), False, "no bell character anywhere"),
]

bad = 0
for needle, want, why in checks:
    got = needle in out
    if got != want:
        bad += 1
        print("FAIL:", why)
    else:
        print("ok  :", why)

bb.make_code_breakable(TEX)
bb.make_prose_breakable(TEX)
if TEX.read_text(encoding="utf-8") == out:
    print("ok  : a second run changes nothing")
else:
    bad += 1
    print("FAIL: the passes are not idempotent")

TEX.unlink()
print()
print("ALL CHECKS PASSED" if not bad else str(bad) + " CHECK(S) FAILED")
sys.exit(1 if bad else 0)
