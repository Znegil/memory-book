#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_book.py - builds one print-ready PDF for the epubli upload (hardcover, text only)
from a folder of weekly summaries and monthly essays (Markdown files).

Flow: collect files -> work out each week -> sort chronologically -> report gaps and
duplicates -> replace emoji-like symbols by a visible table -> pick a font that covers every
character -> build one manuscript -> pandoc + xelatex -> check the PDF -> write
build-report.md and manifest.json.

IMPORTANT: The script never rewrites your sentences. It only (1) sorts, (2) adds headings and
page layout, (3) replaces emoji-like symbols according to a printed table, and (4) drops the
single trailing line you name with --drop-trailing-metadata. Everything else comes unchanged
from the source files, and the report lists every change.

Two halves, so the first one can run anywhere (Linux, no TeX):
  * "staging half" - everything up to and including manuscript.md   (use --no-pdf)
  * "render half"  - pandoc + XeLaTeX, needs both installed          (e.g. the Windows PC)

Requires: Python 3.8+. For the PDF: pandoc and xelatex (TeX Live or MiKTeX).
Optional: pdfinfo/pdffonts (poppler) for stricter PDF checks. Standard library only.

--src must be a STAGING folder that contains only final files, never a live memory folder.

File types in the staging folder
--------------------------------
Weekly file     one per week. The week is read, in this order, from
                  1. front matter  year: + week:   (or  date: YYYY-MM-DD)
                  2. --name-pattern  (your own regular expression, see --help)
                  3. a date anywhere in the file name:  2026-11-09.md,
                     weeklysummary-2026-11-09.md, 2026-W45.md ...
                Optional front matter:  title:, status: (final), reconstructed: true
Monthly part    _part-MM.md or _part-YYYY-MM.md. A chapter opener placed before the weeks
                of that month. Title = front matter title:, else a leading "# Heading",
                else the month name. MM is the calendar month (01-12). Without YYYY the
                year is taken from --year or from the weeks in the folder.
Foreword        _foreword.md      Afterword   _afterword.md
Opening         _opening.md       (a year-in-review piece: after the foreword, before the
                                  first month. Heading = its own title: front matter.)
(German names _vorwort/_nachwort and keys jahr/kw/titel/datum are accepted as well.)
Any other file starting with "_" is NOT included and is named in the report.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

# ----------------------------------------------------------------------------- settings
# Final size in mm (width, height) as at epubli, font size in pt and margins in mm,
# measured from the edge of the FINAL format: (inner, outer, top, bottom).
# epubli's own guidance for paperbacks is roughly 15 mm inside and 14-20 mm outside;
# the values below are more generous, especially on the inner (binding) side.
FORMATS = {
    "wissenschaft": dict(size=(170, 240), pt=10, ls=1.06, margins=(28, 24, 24, 26)),  # academic
    "a5": dict(size=(148, 210), pt=10, ls=1.06, margins=(25, 20, 22, 24)),
    "sachbuch": dict(size=(135, 205), pt=10, ls=1.06, margins=(25, 20, 20, 22)),      # non-fiction
    "taschenbuch": dict(size=(125, 190), pt=10, ls=1.06, margins=(25, 20, 20, 22)),   # paperback
}
DEFAULT_FORMAT = "wissenschaft"
HARDCOVER_MIN_PAGES = 36      # epubli.com "Buchausstattung": hardcover 36 to 980 pages
HARDCOVER_MAX_PAGES = 980

# Tried in this order; the first one that covers every character used in the book wins.
FONT_CANDIDATES = ["Libertinus Serif", "Noto Serif", "Cambria", "Times New Roman",
                   "Liberation Serif", "DejaVu Serif", "Latin Modern Roman"]

# Language of the BOOK (headings, week labels, hyphenation). Default: English.
LANGS = {
    "en": dict(
        babel="en-US", week="Week", foreword="Foreword", afterword="Afterword",
        opening="The Year in Review",
        imprint="Private print. Not available in bookstores.",
        months=["January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December"],
        months_abbr=["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                     "Nov", "Dec"]),
    "de": dict(
        babel="de-DE", week="KW", foreword="Vorwort", afterword="Nachwort",
        opening="Das Jahr im Rückblick",
        imprint="Privatdruck. Nicht im Handel erhältlich.",
        months=["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
                "September", "Oktober", "November", "Dezember"],
        months_abbr=["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sept.",
                     "Okt.", "Nov.", "Dez."]),
}
FINAL_STATES = {"final", "done", "complete", "completed", "finished", "revised", "reviewed",
                "fertig", "abgeschlossen", "ueberarbeitet", "überarbeitet"}
SPECIAL_NAMES = {"_foreword": "foreword", "_afterword": "afterword",
                 "_vorwort": "foreword", "_nachwort": "afterword",
                 "_opening": "opening", "_overview": "opening"}
PART_RE = re.compile(r"^_part[-_ ]?(?:(?P<y>\d{4})[-_])?(?P<m>\d{1,2})(?!\d)", re.I)
NBSP = "\u00a0"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Symbols that are replaced before printing. "" means: removed. Add or change entries
# with --char-map file.json  (JSON object, e.g. {"\u2705": "done", "U+2728": ""}).
DEFAULT_CHAR_MAP = {
    "\u26A0": "!",      # warning sign
    "\u2705": "OK",     # white heavy check mark
    "\u274C": "X",      # cross mark
    "\u2728": "",       # sparkles
    "\u2661": "",       # white heart suit
    "\u2665": "",       # black heart suit
    "\u2601": "",       # cloud
    "\u2696": "",       # scales
    "\u2693": "",       # anchor
}
# Everything in these ranges is treated as an emoji-like symbol and goes through the table.
# Unlisted symbols are removed AND listed in the report. Arrows (U+2190-21FF), maths
# (U+2200-22FF) and ordinary punctuation are deliberately NOT in here: they are real
# typography and are handled by choosing a font that has them.
PICTO_CLASS = ("\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u231A\u231B\u2328\u23CF"
               "\u23E9-\u23F3\u23F8-\u23FA\u203C\u2049\u2139\u24C2\u3030\u303D\u3297\u3299")
INVISIBLE_CLASS = "\uFE00-\uFE0F\u200D\u20E3\U000E0000-\U000E007F"
STRUCT_CHARS = "\u00b7\u2013\u2014\u2018\u2019\u201c\u201d\u2026\u00a9\u2022" + NBSP
# Invisible formatting (variation selectors, joiners, keycaps) and skin-tone modifiers:
# they carry no glyph, so they are dropped whatever the emoji policy is.
STRIP_RE = re.compile("[\uFE00-\uFE0F\u200D\u20E3\U000E0000-\U000E007F"
                      "\U0001F3FB-\U0001F3FF]")


def strip_invisible(text: str) -> str:
    return STRIP_RE.sub("", text)

PANDOC_FROM = ("markdown+smart+raw_attribute-raw_tex-raw_html-tex_math_dollars"
               "-tex_math_single_backslash-yaml_metadata_block-pandoc_title_block"
               "-implicit_figures-citations")
FM_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)

HEADER_TEX = r"""
\usepackage[paperwidth=@@PW@@mm,paperheight=@@PH@@mm,inner=@@IN@@mm,outer=@@OUT@@mm,top=@@TOP@@mm,bottom=@@BOT@@mm,includehead,includefoot,headsep=5mm,footskip=9mm]{geometry}
\usepackage{microtype}
\usepackage{fancyhdr}
\usepackage{titlesec}
\usepackage{needspace}
\linespread{@@LS@@}
\emergencystretch=3em
\clubpenalty=10000
\widowpenalty=10000
\displaywidowpenalty=10000
\raggedbottom
\setcounter{tocdepth}{1}
\titleformat{\section}{\normalfont\large\bfseries\raggedright}{}{0pt}{}
\titlespacing*{\section}{0pt}{2.4ex plus .6ex minus .2ex}{1.2ex plus .2ex}
\titleformat{\subsection}{\normalfont\normalsize\bfseries\raggedright}{}{0pt}{}
\titlespacing*{\subsection}{0pt}{1.8ex plus .4ex}{.8ex}
\titleformat{\subsubsection}{\normalfont\normalsize\itshape\raggedright}{}{0pt}{}
\titlespacing*{\subsubsection}{0pt}{1.4ex plus .3ex}{.6ex}
\pagestyle{fancy}
\fancyhf{}
\renewcommand{\headrulewidth}{0pt}
\renewcommand{\sectionmark}[1]{}
\renewcommand{\subsectionmark}[1]{}
\renewcommand{\subsubsectionmark}[1]{}
\fancyfoot[LE,RO]{\small\thepage}
\fancyhead[CE]{\footnotesize\itshape @@HEADTITLE@@}
\fancypagestyle{plain}{\fancyhf{}\fancyfoot[LE,RO]{\small\thepage}\renewcommand{\headrulewidth}{0pt}}
@@FONTFALLBACK@@
"""


# ----------------------------------------------------------------------------- helpers
def tex_escape(s: str) -> str:
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
           "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
           "^": r"\textasciicircum{}"}
    return "".join(rep.get(c, c) for c in s)


def md_escape(s: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#])", r"\\\1", s)


def raw(tex: str) -> str:
    return "```{=latex}\n" + tex.strip() + "\n```\n"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def write_text(path: Path, text: str) -> None:
    # Always "\n" line endings, so the manuscript hash is the same on Linux and Windows.
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run(cmd, cwd=None, timeout=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def find_git_root(path: Path):
    for p in [path] + list(path.parents):
        if (p / ".git").exists():
            return p
    return None


def uplus(ch: str) -> str:
    return f"U+{ord(ch):04X}"


def describe_char(ch: str) -> str:
    try:
        return unicodedata.name(ch).capitalize()
    except ValueError:
        return "unnamed character"


def date_label(d: dt.date) -> str:
    return f"{LANGS['en']['months_abbr'][d.month - 1]} {d.day}"


def parse_file(path: Path):
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    meta, body = {}, text
    m = FM_RE.match(text)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.lstrip().startswith("#"):
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.split(" #")[0].strip().strip("\"'")
        body = text[m.end():]
    return meta, body.strip()


def is_true(v) -> bool:
    return str(v or "").strip().lower() in ("true", "yes", "1")


def week_from_date(d: dt.date):
    iso = d.isocalendar()
    return iso[0], iso[1]


def compile_name_pattern(pattern: str):
    try:
        rx = re.compile(pattern)
    except re.error as e:
        sys.exit(f"--name-pattern is not a valid regular expression: {e}")
    names = set(rx.groupindex)
    if not ({"date"} <= names or {"year", "week"} <= names or {"year", "month", "day"} <= names):
        sys.exit("--name-pattern needs named groups: (?P<year>..)(?P<week>..)  or  "
                 "(?P<year>..)(?P<month>..)(?P<day>..)  or  (?P<date>YYYY-MM-DD)")
    return rx


def iso_week(meta: dict, path: Path, name_rx=None):
    """Returns ((iso_year, iso_week) or None, note or None)."""
    y = meta.get("year") or meta.get("jahr")
    w = meta.get("week") or meta.get("kw") or meta.get("woche")
    if y and w:
        try:
            y, w = int(re.sub(r"\D", "", y)), int(re.sub(r"\D", "", w))
            dt.date.fromisocalendar(y, w, 1)
            return (y, w), None
        except ValueError:
            return None, None

    def from_date(d, source):
        note = None
        if d.weekday() != 0:
            note = (f"{path.name}: the {source} {d.isoformat()} is a {WEEKDAYS[d.weekday()]}, "
                    f"not a Monday. It was placed in the week that contains that day "
                    f"(week {week_from_date(d)[1]}).")
        return week_from_date(d), note

    for key in ("date", "datum", "start", "von"):
        if meta.get(key):
            try:
                return from_date(dt.date.fromisoformat(meta[key][:10]), "date in the front matter")
            except ValueError:
                pass
    stem = path.stem
    if name_rx is not None:
        m = name_rx.search(stem)
        if m:
            g = m.groupdict()
            try:
                if g.get("year") and g.get("week"):
                    y, w = int(g["year"]), int(g["week"])
                    dt.date.fromisocalendar(y, w, 1)
                    return (y, w), None
                if g.get("date"):
                    return from_date(dt.date.fromisoformat(g["date"][:10]), "date in the file name")
                return from_date(dt.date(int(g["year"]), int(g["month"]), int(g["day"])),
                                 "date in the file name")
            except (ValueError, TypeError, KeyError):
                return None, None
        return None, None
    m = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", stem)
    if m:
        try:
            return from_date(dt.date(int(m[1]), int(m[2]), int(m[3])), "date in the file name")
        except ValueError:
            return None, None
    m = re.search(r"(?<!\d)(\d{4})[-_ ]?(?:W|KW)[-_ ]?(\d{1,2})(?!\d)", stem, re.I)
    if m:
        try:
            dt.date.fromisocalendar(int(m[1]), int(m[2]), 1)
            return (int(m[1]), int(m[2])), None
        except ValueError:
            return None, None
    return None, None


def part_key(meta: dict, path: Path):
    """Returns (year or None, month) or None."""
    y, mo = meta.get("year"), meta.get("month")
    try:
        if mo and re.match(r"^\d{4}-\d{1,2}$", mo):
            y, mo = mo.split("-")
        if mo:
            mo = int(mo)
            if 1 <= mo <= 12:
                return (int(y) if y else None), mo
            return None
    except ValueError:
        return None
    m = PART_RE.match(path.stem)
    if m and 1 <= int(m["m"]) <= 12:
        return (int(m["y"]) if m["y"] else None), int(m["m"])
    return None


def week_label(y: int, w: int, with_year: bool, lang: str = "en") -> str:
    L = LANGS[lang]
    mon = dt.date.fromisocalendar(y, w, 1)
    sun = mon + dt.timedelta(days=6)
    M, MA = L["months"], L["months_abbr"]
    if lang == "de":
        if mon.year != sun.year:  # year change: abbreviate months, otherwise the line gets too long
            rng = f"{mon.day}. {MA[mon.month - 1]} {mon.year} – {sun.day}. {MA[sun.month - 1]} {sun.year}"
        elif mon.month != sun.month:
            rng = f"{mon.day}. {M[mon.month - 1]} – {sun.day}. {M[sun.month - 1]}"
        else:
            rng = f"{mon.day}.–{sun.day}. {M[mon.month - 1]}"
        if with_year and mon.year == sun.year:
            rng += f" {mon.year}"
    else:
        if mon.year != sun.year:
            rng = f"{MA[mon.month - 1]} {mon.day}, {mon.year} – {MA[sun.month - 1]} {sun.day}, {sun.year}"
        elif mon.month != sun.month:
            rng = f"{M[mon.month - 1]} {mon.day} – {M[sun.month - 1]} {sun.day}"
        else:
            rng = f"{M[mon.month - 1]} {mon.day}–{sun.day}"
        if with_year and mon.year == sun.year:
            rng += f", {mon.year}"
    return f"{L['week']}{NBSP}{w} · " + rng.replace(" ", NBSP)


def shift_headings(body: str, by: int = 1) -> str:
    out, fence = [], False
    for line in body.splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            fence = not fence
        elif not fence:
            m = re.match(r"^(#{1,6})(\s+.*)$", line)
            if m:
                line = "#" * min(6, len(m.group(1)) + by) + m.group(2)
        out.append(line)
    return "\n".join(out)


def split_leading_h1(body: str):
    """Returns (text of the first line if it is an H1, rest) - or (None, body)."""
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if line.strip():
            m = re.match(r"^#\s+(\S.*?)\s*#*\s*$", line)
            if m:
                return m.group(1), "\n".join(lines[i + 1:]).strip()
            break
    return None, body


def drop_trailing_metadata(body: str, prefixes):
    """Removes the LAST non-empty line if it starts with one of the prefixes."""
    lines = body.rstrip().splitlines()
    if lines and any(lines[-1].lstrip().startswith(p) for p in prefixes):
        removed = lines.pop()
        return "\n".join(lines).rstrip(), removed
    return body, None


# ----------------------------------------------------------------------------- symbols
def load_char_map(path):
    cmap = dict(DEFAULT_CHAR_MAP)
    if path:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("the file must contain one JSON object")
            for k, v in data.items():
                key = chr(int(k[2:], 16)) if re.match(r"^U\+[0-9A-Fa-f]+$", k) else k
                if len(key) != 1:
                    raise ValueError(f"key {k!r} must be one character or a code like U+2705")
                if not isinstance(v, str):
                    raise ValueError(f"value for {k!r} must be text")
                cmap[key] = v
        except (OSError, ValueError) as e:
            sys.exit(f"--char-map could not be used: {e}")
    return cmap


class CharStats:
    def __init__(self):
        self.rows = {}        # char -> {"to": str, "count": int, "files": set}
        self.invisible = 0

    def add(self, ch, to, rel):
        r = self.rows.setdefault(ch, dict(to=to, count=0, files=set()))
        r["count"] += 1
        r["files"].add(rel)


INVIS_RE = re.compile("[" + INVISIBLE_CLASS + "]")


def make_symbol_regex(cmap):
    extra = "".join(re.escape(c) for c in cmap)
    cls = "[" + PICTO_CLASS + INVISIBLE_CLASS + extra + "]"
    return re.compile("([ \t]?)(" + cls + "+)([ \t]?)")


def map_symbols(text: str, rel: str, cmap, rx, stats: CharStats) -> str:
    def repl(m):
        pre, run_, post = m.group(1), m.group(2), m.group(3)
        out = []
        for ch in run_:
            if INVIS_RE.match(ch):
                stats.invisible += 1
                continue
            to = cmap.get(ch, "")
            stats.add(ch, to, rel)
            out.append(to)
        joined = "".join(out)
        if joined:
            return pre + joined + post
        if pre and post:      # "a ✨ b" -> "a b"
            return pre
        return ""             # "✨ Title" -> "Title",  "word ✨" -> "word"
    return rx.sub(repl, text)


# ----------------------------------------------------------------------------- collect
def collect(src: Path, out: Path, only_final: bool, name_rx):
    weeks, parts, special = {}, {}, {}
    problems = {"unparseable": [], "duplicates": [], "skipped": [], "empty": [],
                "unknown_special": [], "bad_parts": [], "duplicate_parts": [], "notes": []}
    for p in sorted(src.rglob("*.md")):
        rel = p.relative_to(src)
        if any(part.startswith(".") for part in rel.parts[:-1]) or out in p.resolve().parents:
            continue
        if p.name.lower() == "readme.md":
            continue
        meta, body = parse_file(p)
        status = meta.get("status", "").lower()
        rec = dict(path=p, rel=str(rel), meta=meta, body=body,
                   reconstructed=is_true(meta.get("reconstructed")))
        if p.name.startswith("_"):
            low = p.stem.lower()
            if low in SPECIAL_NAMES:
                special[SPECIAL_NAMES[low]] = rec
            elif low.startswith("_part"):
                pk = part_key(meta, p)
                if pk is None:
                    problems["bad_parts"].append(str(rel))
                elif not body:
                    problems["empty"].append(str(rel))
                elif only_final and status and status not in FINAL_STATES:
                    problems["skipped"].append(f"{rel} (status: {status})")
                else:
                    rec["pk"] = pk
                    parts.setdefault(pk, []).append(rec)
            else:
                problems["unknown_special"].append(str(rel))
            continue
        key, note = iso_week(meta, p, name_rx)
        if key is None:
            problems["unparseable"].append(str(rel))
            continue
        if note:
            problems["notes"].append(note)
        if not body:
            problems["empty"].append(str(rel))
            continue
        if only_final and status and status not in FINAL_STATES:
            problems["skipped"].append(f"{rel} (status: {status})")
            continue
        weeks.setdefault(key, []).append(rec)
    for key, lst in list(weeks.items()):
        if len(lst) > 1:
            problems["duplicates"].append(f"{key[0]}-W{key[1]:02d}: " + ", ".join(e["rel"] for e in lst))
    return weeks, parts, special, problems


def find_gaps(keys):
    keys = sorted(keys)
    if not keys:
        return []
    cur = dt.date.fromisocalendar(*keys[0], 1)
    end = dt.date.fromisocalendar(*keys[-1], 1)
    present, gaps = set(keys), []
    while cur <= end:
        iso = cur.isocalendar()
        if (iso[0], iso[1]) not in present:
            gaps.append((iso[0], iso[1]))
        cur += dt.timedelta(days=7)
    return gaps


# ----------------------------------------------------------------------------- manuscript
def fill_placeholders(text: str, values: dict):
    unknown = set()

    def r(m):
        k = m.group(1)
        if k in values:
            return str(values[k])
        unknown.add(k)
        return m.group(0)
    return re.sub(r"\{([a-z_]+)\}", r, text), unknown


def build_manuscript(weeks, parts, special, args, multi_year, colophon):
    P = []
    lang = LANGS[args.lang]
    title, sub, author = args.title, args.subtitle, args.author
    tp = [r"\thispagestyle{empty}", r"\begin{center}", r"\vspace*{0.22\textheight}",
          r"{\Huge\bfseries " + tex_escape(title) + r"\par}"]
    if sub:
        tp += [r"\vspace{1.2em}", r"{\large " + tex_escape(sub) + r"\par}"]
    tp += [r"\vfill"]
    if author:
        tp += [r"{\large " + tex_escape(author) + r"\par}"]
    tp += [r"\end{center}", r"\clearpage"]
    P.append(raw("\n".join(tp)))

    imprint = args.imprint or (lang["imprint"] +
                               (f"\n\n© {dt.date.today().year} {author}" if author else ""))
    imp = [r"\thispagestyle{empty}", r"\vspace*{\fill}", r"\begin{flushleft}\footnotesize"]
    imp.append(r"\par ".join(tex_escape(x) for x in imprint.split("\n\n")))
    imp += [r"\end{flushleft}", r"\clearpage"]
    P.append(raw("\n".join(imp)))
    # The plain style clears the running head/foot fields globally, so set them again afterwards.
    P.append(raw(r"\pagestyle{plain}" "\n" r"\tableofcontents" "\n" r"\clearpage" "\n"
                 r"\pagestyle{fancy}\fancyhf{}\fancyfoot[LE,RO]{\small\thepage}" "\n"
                 r"\fancyhead[CE]{\footnotesize\itshape " + tex_escape(title) + "}"))

    if "foreword" in special:
        P.append(f"# {lang['foreword']}\n\n" + shift_headings(special["foreword"]["body"]) + "\n")
        P.append(raw(r"\clearpage"))

    # The opening piece (a year in review, an overview essay) sits after the foreword and
    # before the first month. Its heading comes from the file's own title: front matter, so the
    # slot stays language- and purpose-neutral; the language table only supplies a fallback.
    if "opening" in special:
        head = (special["opening"]["meta"].get("title") or special["opening"]["meta"].get("titel")
                or lang["opening"])
        head = re.sub(r"[*`]", "", head)
        P.append("# " + md_escape(head) + "\n\n"
                 + shift_headings(special["opening"]["body"]) + "\n")
        P.append(raw(r"\clearpage"))

    # One ordered list: a month's part (0) comes right before that month's weeks (1).
    seq = []
    for (y, w), e in weeks.items():
        thu = dt.date.fromisocalendar(y, w, 4)       # ISO rule: a week belongs to its Thursday's month
        seq.append(((thu.year, thu.month, 1, y, w), "week", (y, w), e))
    for (y, m), e in parts.items():
        seq.append(((y, m, 0, 0, 0), "part", (y, m), e))
    seq.sort(key=lambda t: t[0])
    part_months = set(parts)

    prev_month = None
    for k, kind, ident, e in seq:
        if kind == "part":
            y, m = ident
            h1, body = split_leading_h1(e["body"])
            t = (e["meta"].get("title") or e["meta"].get("titel") or h1
                 or f"{lang['months'][m - 1]} {y}")
            t = re.sub(r"[*`]", "", t)
            P.append(raw(r"\clearpage" "\n"
                         r"\addcontentsline{toc}{part}{" + tex_escape(t) + "}\n"
                         r"{\raggedright\LARGE\bfseries " + tex_escape(t) + r"\par}\vspace{1.4em}"))
            P.append(shift_headings(body) + "\n")
            P.append(raw(r"\clearpage"))
            prev_month = (y, m)
            continue
        y, w = ident
        month = (k[0], k[1])
        if args.month_dividers and month != prev_month and month not in part_months:
            name = lang["months"][month[1] - 1] + (f" {month[0]}" if multi_year else "")
            P.append(raw(r"\clearpage\thispagestyle{empty}\vspace*{\fill}" "\n"
                         r"\begin{center}{\Huge " + tex_escape(name) + r"}\end{center}" "\n"
                         r"\addcontentsline{toc}{part}{" + tex_escape(name) + "}\n"
                         r"\vspace*{\fill}\clearpage"))
        prev_month = month
        if args.layout == "page":
            P.append(raw(r"\clearpage"))
        else:
            P.append(raw(r"\Needspace{8\baselineskip}"))
        body = e["body"]
        if args.drop_leading_h1:
            body = split_leading_h1(body)[1]
        head = "# " + week_label(y, w, multi_year, args.lang) + "\n"
        t = e["meta"].get("title") or e["meta"].get("titel")
        if t:
            head += "\n*" + md_escape(t) + "*\n"
        P.append(head + "\n" + shift_headings(body) + "\n")

    if "afterword" in special:
        P.append(raw(r"\clearpage"))
        P.append(f"# {lang['afterword']}\n\n" + shift_headings(special["afterword"]["body"]) + "\n")
    if colophon:
        paras = [r"\\ ".join(tex_escape(line) for line in para.split("\n"))
                 for para in colophon.strip().split("\n\n")]
        P.append(raw(r"\clearpage\thispagestyle{empty}\vspace*{\fill}" "\n"
                     r"\begin{flushleft}\footnotesize" "\n" + r"\par ".join(paras) + "\n"
                     r"\end{flushleft}" "\n" r"\vspace*{2cm}"))
    # Even page count: a book block consists of sheets (front and back side).
    P.append(raw(r"\clearpage" "\n" r"\ifodd\value{page}\else\thispagestyle{empty}\null\clearpage\fi"))
    return "\n".join(P)


def build_header(args, fmt, fallback=""):
    w, h = fmt["size"]
    b = args.bleed
    inner, outer, top, bot = fmt["margins"]
    num = lambda x: f"{x:.1f}"
    head = HEADER_TEX
    for k, v in {"PW": num(w + 2 * b), "PH": num(h + 2 * b),
                 "IN": num(inner + b), "OUT": num(outer + b),
                 "TOP": num(top + b), "BOT": num(bot + b),
                 "HEADTITLE": tex_escape(args.title),
                 "LS": f"{args.linespread if args.linespread else fmt['ls']:g}"}.items():
        head = head.replace(f"@@{k}@@", v)
    head = head.replace("@@FONTFALLBACK@@", fallback)
    return head


# ----------------------------------------------------------------------------- fonts + PDF
MISSING_RE = re.compile(r"Missing character: There is no (.+?)(?: \(U\+([0-9A-Fa-f]+)\))? in font")


def xelatex_base(miktex_auto: bool):
    cmd = ["xelatex"]
    if miktex_auto:
        cmd.append("--enable-installer")
    return cmd + ["-interaction=nonstopmode", "-halt-on-error"]


def probe_font(workdir: Path, name: str, chars, xe):
    """Compiles a tiny test page with the font. Returns (status, set_of_missing_chars)."""
    d = workdir / "_fontprobe"
    d.mkdir(exist_ok=True)
    sample = "".join(sorted(chars)) or "a"
    tex = ("\\documentclass{article}\n\\usepackage{fontspec}\n"
           "\\setmainfont[Ligatures=TeX]{" + name + "}\n\\begin{document}\n"
           + sample + "\\par\n{\\bfseries " + sample + "}\\par\n{\\itshape " + sample
           + "}\\par\n{\\bfseries\\itshape " + sample + "}\\par\n\\end{document}\n")
    write_text(d / "probe.tex", tex)
    try:
        r = run(xe + ["probe.tex"], cwd=d, timeout=180)
    except subprocess.TimeoutExpired:
        return "timeout", set()
    except OSError as e:
        return f"error: {e}", set()
    log_path = d / "probe.log"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else r.stdout
    if r.returncode != 0:
        if "cannot be found" in log or "font-not-found" in log:
            return "not installed", set()
        return "error", set()
    return "ok", {m.group(1) for m in MISSING_RE.finditer(log)}


def choose_font(out: Path, chars, xe, given):
    """Returns (font_name or None, info dict for the report)."""
    info = dict(how="chosen by you (--font)" if given else "picked automatically",
                tried=[], missing=set(), checked=True)
    if given:
        status, missing = probe_font(out, given, chars, xe)
        info["tried"].append((given, status, sorted(missing)))
        shutil.rmtree(out / "_fontprobe", ignore_errors=True)
        if status == "ok":
            info["missing"] = missing
        else:
            info["checked"] = False
            info["status"] = status
        return given, info
    best = None
    for name in FONT_CANDIDATES:
        status, missing = probe_font(out, name, chars, xe)
        info["tried"].append((name, status, sorted(missing)))
        if status == "timeout":
            info["checked"] = False
            return None, info
        if status == "ok":
            if not missing:
                info["missing"] = set()
                shutil.rmtree(out / "_fontprobe", ignore_errors=True)
                return name, info
            if best is None or len(missing) < len(best[1]):
                best = (name, missing)
    shutil.rmtree(out / "_fontprobe", ignore_errors=True)
    if best:
        info["missing"] = set(best[1])
        return best[0], info
    return None, info


# ----------------------------------------------------------------------------- fallback fonts
# Characters the text font cannot print are routed to a second family instead of being
# deleted. Give the families with --emoji-font / --cjk-font (complete fontspec specs).
CJK_RANGES = [(0x2E80, 0x9FFF), (0x3000, 0x303F), (0x3040, 0x30FF), (0xAC00, 0xD7AF),
              (0xFF00, 0xFFEF), (0x20000, 0x3FFFF)]
# Symbols the text font usually has but a mono font does not: printed in the text font
# even inside code spans, so that long technical lines stay readable.
MONO_GAP = {0x2190, 0x2192, 0x2194, 0x2248, 0x2264, 0x2265, 0x2260, 0x2212, 0x221E}


def parse_ranges(spec: str):
    out, i = [], 0
    while i < len(spec):
        a = spec[i]
        i += 1
        if i + 1 < len(spec) and spec[i] == "-":
            i += 1
            out.append((ord(a), ord(spec[i])))
            i += 1
        else:
            out.append((ord(a), ord(a)))
    return out


PICTO_RANGES = parse_ranges(PICTO_CLASS)


def is_picto(c: str) -> bool:
    cp = ord(c)
    return any(a <= cp <= b for a, b in PICTO_RANGES)


def is_cjk(c: str) -> bool:
    cp = ord(c)
    return any(a <= cp <= b for a, b in CJK_RANGES)


def split_spec(spec: str):
    """'NotoEmoji.ttf[Path=C:/fonts]' -> ('NotoEmoji.ttf', '[Path=C:/fonts]')."""
    if "[" in spec:
        name, opts = spec.split("[", 1)
        return name.strip(), "[" + opts.strip()
    return spec.strip(), ""


def probe_family(out: Path, spec: str, fam: str, chars, xe, main_font: str):
    d = out / "_fontprobe_fb"
    d.mkdir(exist_ok=True)
    sample = "".join(sorted(chars))
    fname, fopts = split_spec(spec)
    tex = ("\\documentclass{article}\n\\usepackage{fontspec}\n"
           "\\setmainfont{" + main_font + "}\n"
           "\\newfontfamily\\" + fam + "{" + fname + "}" + fopts + "\n"
           "\\begin{document}\n{\\" + fam + " " + sample + "}\\par\n\\end{document}\n")
    write_text(d / "probe.tex", tex)
    try:
        r = run(xe + ["probe.tex"], cwd=d, timeout=180)
    except subprocess.TimeoutExpired:
        return set(), "timeout"
    except OSError as e:
        return set(), "error: " + str(e)
    lp = d / "probe.log"
    log = lp.read_text(encoding="utf-8", errors="replace") if lp.exists() else r.stdout
    if r.returncode != 0:
        if "cannot be found" in log or "font-not-found" in log:
            return set(), "not installed"
        return set(), "error"
    missing = {m.group(1) for m in MISSING_RE.finditer(log)}
    return {c for c in chars if c not in missing}, "ok"


def build_fallback_block(out: Path, xe, chars, main_font, main_missing, emoji_spec, cjk_spec,
                         symbol_spec=None):
    notes = []
    covered_emoji, covered_cjk = set(), set()
    if emoji_spec:
        covered_emoji, st = probe_family(out, emoji_spec, "emojifont", chars, xe, main_font)
        if st != "ok":
            notes.append("The emoji fallback font could not be used (" + st + "): " + str(emoji_spec))
            emoji_spec = None
    if cjk_spec:
        covered_cjk, st = probe_family(out, cjk_spec, "cjkfont", chars, xe, main_font)
        if st != "ok":
            notes.append("The CJK fallback font could not be used (" + st + "): " + str(cjk_spec))
            cjk_spec = None
    covered_sym = set()
    if symbol_spec:
        covered_sym, st = probe_family(out, symbol_spec, "symfont", chars, xe, main_font)
        if st != "ok":
            notes.append("The symbol fallback font could not be used (" + st + "): " + str(symbol_spec))
            symbol_spec = None
    shutil.rmtree(out / "_fontprobe_fb", ignore_errors=True)
    if not (emoji_spec or cjk_spec or symbol_spec):
        return "", set(), notes
    head = ["", "% --- fallback fonts: characters the main font cannot print ---",
            "\\usepackage{newunicodechar}"]
    if emoji_spec:
        en, eo = split_spec(emoji_spec)
        head += ["\\newfontfamily\\emojifont{" + en + "}" + eo,
                 "\\newcommand{\\emj}[1]{{\\emojifont\\char\"#1\\relax}}"]
    if cjk_spec:
        cn, co = split_spec(cjk_spec)
        head += ["\\newfontfamily\\cjkfont{" + cn + "}" + co,
                 "\\newcommand{\\cjn}[1]{{\\cjkfont\\char\"#1\\relax}}"]
    if symbol_spec:
        sn, so = split_spec(symbol_spec)
        head += ["\\newfontfamily\\symfont{" + sn + "}" + so,
                 "\\newcommand{\\symf}[1]{{\\symfont\\char\"#1\\relax}}"]
    lines, unprintable = [], set()
    for c in sorted(chars, key=ord):
        cp = ord(c)
        if cp < 0x80 or c in STRUCT_CHARS:
            continue
        if is_picto(c):
            if c in covered_emoji:
                lines.append("\\newunicodechar{" + c + "}{\\emj{" + format(cp, "04X") + "}}")
            elif c in covered_sym:
                lines.append("\\newunicodechar{" + c + "}{\\symf{" + format(cp, "04X") + "}}")
            elif c in main_missing:
                unprintable.add(c)
        elif is_cjk(c):
            if c in covered_cjk:
                lines.append("\\newunicodechar{" + c + "}{\\cjn{" + format(cp, "04X") + "}}")
            elif c in covered_sym:
                lines.append("\\newunicodechar{" + c + "}{\\symf{" + format(cp, "04X") + "}}")
            elif c in main_missing:
                unprintable.add(c)
        elif c in main_missing:
            if c in covered_emoji:
                lines.append("\\newunicodechar{" + c + "}{\\emj{" + format(cp, "04X") + "}}")
            elif c in covered_cjk:
                lines.append("\\newunicodechar{" + c + "}{\\cjn{" + format(cp, "04X") + "}}")
            elif c in covered_sym:
                lines.append("\\newunicodechar{" + c + "}{\\symf{" + format(cp, "04X") + "}}")
            else:
                unprintable.add(c)
        elif cp in MONO_GAP:
            lines.append("\\newunicodechar{" + c + "}{{\\normalfont\\char\"" + format(cp, "04X")
                         + "\\relax}}")
    if not lines:
        return "", unprintable, notes
    return "\n".join(head + lines) + "\n", unprintable, notes


def make_code_breakable(tex_path: Path) -> int:
    """Inserts break opportunities inside code spans only - the monospaced
    spans that pandoc makes for inline code.

    A blanket substitution over the whole document is NOT safe: it lands inside
    arguments that pandoc generates for its own tables and figures (minipage
    widths) and breaks the compile. Doing it inside the code spans is what the
    long paths and hyphenated slugs actually need. Returns the number of spans
    that were changed.
    """
    s = tex_path.read_text(encoding="utf-8")
    marker = "\\texttt{"
    out, i, touched = [], 0, 0
    while True:
        j = s.find(marker, i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j + len(marker)])
        k, depth = j + len(marker), 1
        while k < len(s) and depth:
            if s[k] == "{" and s[k - 1] != "\\":
                depth += 1
            elif s[k] == "}" and s[k - 1] != "\\":
                depth -= 1
            k += 1
        inner = s[j + len(marker):k - 1]
        new = re.sub(r"(?<!-)-(?!-)(?!\\allowbreak)", r"-\\allowbreak{}", inner)
        new = re.sub(r"/(?!\\allowbreak)", r"/\\allowbreak{}", new)
        new = re.sub(r"\\_(?!\\allowbreak)", r"\\_\\allowbreak{}", new)
        if new != inner:
            touched += 1
        out.append(new + s[k - 1:k])
        i = k
    if touched:
        tex_path.write_text("".join(out), encoding="utf-8")
    return touched


def make_prose_breakable(tex_path: Path) -> dict:
    """Second, narrower pass: long tokens in running prose.

    Some names in the running text have no place to break at all: a snake_case
    identifier, a folder/file_name.md path. TeX cannot break them and the line runs into
    the outer margin. This adds a break opportunity after the underscores of
    snake_case identifiers and after slashes between word characters.

    What is deliberately left alone: everything before the document body, code
    spans (handled by the first pass), url command arguments, and the link target
    of the href command - a break marker inside those would be printed or would
    corrupt the link. The visible text of href is normal text and is treated
    normally.
    """
    s = tex_path.read_text(encoding="utf-8")
    cut = s.find("\\begin{document}")
    if cut < 0:
        return {"ident": 0, "slash": 0}
    head, body = s[:cut], s[cut:]

    vault: list = []

    def stash(text: str) -> str:
        vault.append(text)
        return "\x01" + str(len(vault) - 1) + "\x02"

    out, i = [], 0
    while i < len(body):
        best = None
        for name in ("\\texttt{", "\\url{", "\\href{"):
            j = body.find(name, i)
            if j >= 0 and (best is None or j < best[0]):
                best = (j, name)
        if best is None:
            out.append(body[i:])
            break
        j, name = best
        out.append(body[i:j])
        k, depth = j + len(name), 1
        while k < len(body) and depth:
            if body[k] == "{" and body[k - 1] != "\\":
                depth += 1
            elif body[k] == "}" and body[k - 1] != "\\":
                depth -= 1
            k += 1
        arg = body[j + len(name):k - 1]
        if name == "\\href{":
            out.append(stash("\\href{" + arg + "}"))
        else:
            out.append(stash(name + arg + "}"))
        i = k

    text = "".join(out)
    idents = re.findall(r"(?<![\\\w])([A-Za-z0-9]+(?:\\_(?!\\allowbreak)[A-Za-z0-9]+)+)", text)
    text = re.sub(r"(?<![\\\w])([A-Za-z0-9]+(?:\\_(?!\\allowbreak)[A-Za-z0-9]+)+)",
                  lambda m: m.group(1).replace("\\_", "\\_\\allowbreak{}"), text)
    text, n_slash = re.subn(r"(?<=[A-Za-z0-9])/(?!\\allowbreak)(?=[A-Za-z0-9])", r"/\\allowbreak{}", text)
    for n, chunk in enumerate(vault):
        text = text.replace("\x01" + str(n) + "\x02", chunk)
    if idents or n_slash:
        tex_path.write_text(head + text, encoding="utf-8")
    return {"ident": len(idents), "slash": n_slash}


def render_pdf(out: Path, args, fmt, font, xe):
    log = {"warn": [], "err": [], "log": ""}
    tex = out / "book.tex"
    pt = args.fontsize or fmt["pt"]
    cmd = ["pandoc", str(out / "manuscript.md"), "-f", PANDOC_FROM, "-t", "latex", "-s",
           "-o", str(tex), "-H", str(out / "header.tex"),
           "-V", "documentclass=article", "-V", "classoption=twoside",
           "-V", f"fontsize={pt}pt", "-V", "lang=" + LANGS[args.lang]["babel"],
           "-V", "csquotes=true", "-V", "indent=true", "-V", f"mainfont={font}",
           "-V", f"title-meta={args.title}"]
    if args.author:
        cmd += ["-V", f"author-meta={args.author}"]
    if abs(args.font_scale - 1.0) > 1e-9:
        cmd += ["-V", f"mainfontoptions=Scale={args.font_scale:g}"]
    try:
        r = run(cmd, timeout=600)
    except subprocess.TimeoutExpired:
        log["err"].append("pandoc did not finish within 10 minutes and was stopped.")
        return None, log
    if r.returncode != 0:
        log["err"].append("pandoc failed: " + r.stderr.strip()[-800:])
        return None, log
    if r.stderr.strip():
        log["warn"].append("pandoc said: " + r.stderr.strip()[:400])
    if not args.no_code_breaks:
        n = make_code_breakable(tex)
        log["code_breaks"] = n
        if n:
            log["warn"].append("Line-break opportunities were added inside " + str(n)
                               + " code span(s) so that long paths and slugs cannot run past "
                               "the trim edge.")
        p = make_prose_breakable(tex)
        log["prose_breaks"] = p
        if p["ident"] or p["slash"]:
            log["warn"].append("Break opportunities were added inside " + str(p["ident"])
                               + " file name(s) and after " + str(p["slash"])
                               + " slash(es) in the running text, so they cannot run into the "
                               "outer margin. No character was added or removed; only the "
                               "place where a line may end changed.")
    text = ""
    for n in range(4):
        try:
            r = run(xe + [tex.name], cwd=out, timeout=1800)
        except subprocess.TimeoutExpired:
            log["err"].append("xelatex did not finish within 30 minutes and was stopped. On MiKTeX "
                              "this usually means it is waiting for you to confirm a package "
                              "installation - run once with --miktex-auto-install.")
            return None, log
        lp = out / "book.log"
        text = lp.read_text(encoding="utf-8", errors="replace") if lp.exists() else r.stdout
        if r.returncode != 0:
            if "cannot be found" in text:
                log["err"].append(f"The font '{font}' is not installed (xelatex cannot find it). "
                                  "Leave out --font to pick one automatically, or install the font.")
            else:
                tail = "\n".join(text.splitlines()[-25:])
                log["err"].append("xelatex failed (details in book.log):\n" + tail)
            return None, log
        if n >= 1 and "Rerun to get" not in text and "may have changed" not in text:
            break
    log["log"] = text
    pdf = out / "book.pdf"
    return (pdf if pdf.exists() else None), log


def pdf_blobs(data: bytes, limit: int = 400):
    """Yields the raw PDF bytes plus the unpacked content of its compressed streams, so simple
    questions (page size, embedded fonts) can be answered without any PDF tool."""
    yield data
    n = 0
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            yield zlib.decompress(m.group(1))
        except zlib.error:
            continue
        n += 1
        if n >= limit:
            break


def inspect_pdf(pdf: Path, log_text: str, use_poppler: bool):
    info = dict(pages=None, size_mm=None, size_source=None, fonts_ok=None, fonts=[],
                notes=[])
    pdfinfo = shutil.which("pdfinfo") if use_poppler else None
    pdffonts = shutil.which("pdffonts") if use_poppler else None
    if pdfinfo:
        o = run([pdfinfo, str(pdf)]).stdout
        m = re.search(r"^Pages:\s+(\d+)", o, re.M)
        info["pages"] = int(m[1]) if m else None
        m = re.search(r"^Page size:\s+([\d.]+) x ([\d.]+) pts", o, re.M)
        if m:
            info["size_mm"] = (float(m[1]) * 25.4 / 72, float(m[2]) * 25.4 / 72)
            info["size_source"] = "pdfinfo"
    if info["pages"] is None:
        m = re.search(r"Output written on .*?\((\d+) pages?", log_text)
        info["pages"] = int(m[1]) if m else None
    data = None
    if info["size_mm"] is None:
        data = pdf.read_bytes()
        for blob in pdf_blobs(data):
            m = re.search(rb"/MediaBox\s*\[\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s*\]", blob)
            if m:
                x1, y1, x2, y2 = (float(v) for v in m.groups())
                info["size_mm"] = ((x2 - x1) * 25.4 / 72, (y2 - y1) * 25.4 / 72)
                info["size_source"] = "read directly from the PDF file"
                break
    if pdffonts:
        rows = run([pdffonts, str(pdf)]).stdout.splitlines()[2:]
        ok = True
        for row in rows:
            m = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", row)
            if m:
                info["fonts"].append((row.split()[0], m[1] == "yes"))
                ok = ok and m[1] == "yes"
        info["fonts_ok"] = ok if rows else None
    else:
        data = data if data is not None else pdf.read_bytes()
        n_desc = n_file = 0
        for blob in pdf_blobs(data):
            n_desc += len(re.findall(rb"/Type\s*/FontDescriptor", blob))
            n_file += len(re.findall(rb"/FontFile[23]?\b", blob))
        if n_desc:
            info["fonts_ok"] = n_file >= n_desc
            info["notes"].append("font embedding read directly from the PDF file")
    return info


def miktex_in_use(xe_name="xelatex") -> bool:
    try:
        return "miktex" in run([xe_name, "--version"], timeout=60).stdout.lower()
    except Exception:
        return False


# ----------------------------------------------------------------------------- main
def main():
    for stream in (sys.stdout, sys.stderr):      # Windows consoles default to a legacy code page
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="Weekly summaries (+ monthly parts) -> epubli print PDF. "
                    "--src must be a staging folder with final files only.")
    ap.add_argument("--src", required=True,
                    help="STAGING folder with the final .md files (never a live memory folder)")
    ap.add_argument("--out", default="build",
                    help="output folder (default: ./build). Keep it outside any Git repository.")
    ap.add_argument("--format", choices=sorted(FORMATS), default=DEFAULT_FORMAT,
                    help="epubli format: wissenschaft 17x24 (default), a5 14.8x21, "
                         "sachbuch 13.5x20.5, taschenbuch 12.5x19 cm")
    ap.add_argument("--lang", choices=sorted(LANGS), default="en",
                    help="language of the book (headings, week labels, hyphenation)")
    ap.add_argument("--year", type=int, help="only this ISO year")
    ap.add_argument("--title", default="Weekly Journal")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--author", default="")
    ap.add_argument("--imprint", default="", help="imprint page text (paragraphs separated by a blank line)")
    ap.add_argument("--colophon", default="",
                    help="text for a last page at the back. Placeholders: {weeks} {parts} {files} "
                         "{words} {first_week} {last_week} {reconstructed} {commit} {date}")
    ap.add_argument("--colophon-file", help="same as --colophon, read from a UTF-8 text file")
    ap.add_argument("--source-commit", default="",
                    help="Git commit the staged files came from (used for {commit} and the manifest)")
    ap.add_argument("--name-pattern",
                    help="regular expression applied to the file name (without .md) with named "
                         "groups, e.g. 'weeklysummary-(?P<date>\\d{4}-\\d{2}-\\d{2})' or "
                         "'(?P<year>\\d{4})-W(?P<week>\\d+)' or (?P<year>)(?P<month>)(?P<day>)")
    ap.add_argument("--bleed", type=float, default=3.0,
                    help="bleed in mm added on every side (epubli: 3). 0 = file at exactly the "
                         "final format")
    ap.add_argument("--layout", choices=["flow", "page"], default="flow",
                    help="flow: weeks run on continuously; page: each week starts on a new page")
    ap.add_argument("--month-dividers", action="store_true",
                    help="divider page per month (not used for months that have a part file)")
    ap.add_argument("--only-final", action="store_true",
                    help="skip files whose status is not final (no status field = final)")
    ap.add_argument("--strict", action="store_true", help="treat missing weeks as errors")
    ap.add_argument("--emoji", choices=["map", "drop", "keep"], default="map",
                    help="map (default; 'drop' is the same): replace emoji-like symbols using the "
                         "table; keep: leave them untouched (the font must have them)")
    ap.add_argument("--char-map", help="JSON file that adds to / overrides the symbol table")
    ap.add_argument("--strict-chars", action="store_true",
                    help="a character that the font cannot print is an error, not a warning")
    ap.add_argument("--font", help="font name; default: pick automatically from "
                                   + ", ".join(FONT_CANDIDATES))
    ap.add_argument("--emoji-font", help="fallback font for emoji-like symbols, given as a "
                    "complete fontspec spec, e.g. 'NotoEmoji.ttf[Path=C:/fonts]' (default: none)")
    ap.add_argument("--cjk-font", help="fallback font for Chinese/Japanese/Korean characters, "
                    "e.g. 'SimSun' (default: none)")
    ap.add_argument("--symbol-font", help="last-resort fallback font for symbols that are "
                    "neither emoji nor CJK, given as a complete fontspec spec, "
                    "e.g. 'DejaVuSerif.ttf[Path=C:/fonts]' (default: none)")
    ap.add_argument("--fontsize", type=int, choices=[10, 11, 12],
                    help="base size in pt (default 10)")
    ap.add_argument("--font-scale", type=float, default=1.0,
                    help="fine adjustment of the font size, e.g. 0.95 = 5%% smaller (default 1.0)")
    ap.add_argument("--linespread", type=float,
                    help="line spacing factor (default 1.06; 1.0 = tight, 1.15 = airy)")
    ap.add_argument("--drop-leading-h1", action="store_true",
                    help="drop the first '# heading' of each weekly file (when it only repeats "
                         "the week range). Monthly parts use theirs as chapter title instead.")
    ap.add_argument("--drop-trailing-metadata", action="append", default=[], metavar="PREFIX",
                    help="drop the LAST line of each file if it starts with PREFIX, e.g. 'Tags:'. "
                         "Can be used more than once. Every removal is counted in the report.")
    ap.add_argument("--no-code-breaks", action="store_true",
                    help="do not insert break opportunities into long tokens (code spans, file "
                         "names in running text, slashes); they can then run into the outer "
                         "margin")
    ap.add_argument("--no-pdf", action="store_true",
                    help="only build manuscript.md (needs no pandoc or TeX)")
    ap.add_argument("--miktex-auto-install", action="store_true",
                    help="MiKTeX only: let xelatex install missing packages without asking")
    ap.add_argument("--skip-poppler", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    src, out = Path(args.src).resolve(), Path(args.out).resolve()
    if not src.is_dir():
        sys.exit(f"Source folder not found: {src}")
    name_rx = compile_name_pattern(args.name_pattern) if args.name_pattern else None
    cmap = load_char_map(args.char_map)
    colophon_text = args.colophon
    if args.colophon_file:
        try:
            colophon_text = Path(args.colophon_file).read_text(encoding="utf-8-sig")
        except OSError as e:
            sys.exit(f"--colophon-file could not be read: {e}")
    if not args.no_pdf:
        miss = [t for t in ("pandoc", "xelatex") if not shutil.which(t)]
        if miss:
            sys.exit("Missing: " + ", ".join(miss) + ". Install pandoc and TeX (MiKTeX or TeX Live), "
                     "or use --no-pdf to build only manuscript.md.")
    out.mkdir(parents=True, exist_ok=True)
    fmt = FORMATS[args.format]
    errors, warnings, not_checked = [], [], []

    g = find_git_root(src)
    if g:
        warnings.append(f"The source folder is inside a Git repository ({g}). It should be a "
                        "staging copy that holds only the final files, not a live memory folder.")
    g = find_git_root(out)
    if g:
        warnings.append(f"The output folder is inside a Git repository ({g}). manuscript.md and "
                        "the PDF would end up in version control - use an --out folder outside it.")

    weeks_all, parts_all, special, problems = collect(src, out, args.only_final, name_rx)
    if args.year:
        weeks_all = {k: v for k, v in weeks_all.items() if k[0] == args.year}
    years_in_weeks = {y for y, _ in weeks_all}

    # Resolve the year of each part (_part-05.md has no year in its name).
    parts = {}
    for (y, m), lst in parts_all.items():
        if y is None:
            y = args.year or (next(iter(years_in_weeks)) if len(years_in_weeks) == 1 else None)
            if y is None:
                problems["bad_parts"].extend(
                    e["rel"] + " (year unclear: name it _part-YYYY-MM.md or use --year)" for e in lst)
                continue
        if args.year and y != args.year:
            continue
        parts.setdefault((y, m), []).extend(lst)
    for key, lst in parts.items():
        if len(lst) > 1:
            problems["duplicate_parts"].append(f"{key[0]}-{key[1]:02d}: " + ", ".join(e["rel"] for e in lst))

    if problems["unparseable"]:
        errors.append("These files could not be placed in a week (no year/week, no date in the "
                      "front matter or in the file name): " + ", ".join(problems["unparseable"])
                      + ". Rename them to YYYY-MM-DD.md or give --name-pattern.")
    if problems["duplicates"]:
        errors.append("Several files belong to the same week: " + "; ".join(problems["duplicates"])
                      + ". Keep one file per week in the staging folder.")
    if problems["bad_parts"]:
        errors.append("These monthly part files have no usable month: "
                      + ", ".join(problems["bad_parts"]) + ". Use _part-MM.md or _part-YYYY-MM.md.")
    if problems["duplicate_parts"]:
        errors.append("Several part files for the same month: " + "; ".join(problems["duplicate_parts"]))
    if not weeks_all:
        errors.append("No weekly files found in the source folder.")
    if errors:
        write_report_abort(out, errors, problems)
        sys.exit(2)

    weeks = {k: v[0] for k, v in weeks_all.items()}
    parts = {k: v[0] for k, v in parts.items()}
    keys = sorted(weeks)
    multi_year = len({y for y, _ in keys}) > 1

    # --- text preparation: trailing line, symbol table
    stats = CharStats()
    rx = make_symbol_regex(cmap)
    prefixes = args.drop_trailing_metadata
    dropped, not_dropped = [], []
    items = ([("week", k, e) for k, e in weeks.items()] + [("part", k, e) for k, e in parts.items()]
             + [("special", k, e) for k, e in special.items()])
    for kind, k, e in items:
        body = e["body"]
        if prefixes and kind != "special":
            body, removed = drop_trailing_metadata(body, prefixes)
            (dropped if removed else not_dropped).append(e["rel"])
        if args.emoji == "keep":
            body = strip_invisible(body)
        if args.emoji != "keep":
            body = map_symbols(body, e["rel"], cmap, rx, stats)
            for fld in ("title", "titel"):
                if e["meta"].get(fld):
                    e["meta"][fld] = map_symbols(e["meta"][fld], e["rel"], cmap, rx, stats)
        e["body"] = body
    if args.emoji != "keep":
        args.title = map_symbols(args.title, "--title", cmap, rx, stats)
        args.subtitle = map_symbols(args.subtitle, "--subtitle", cmap, rx, stats)
    if prefixes and not_dropped:
        warnings.append("The trailing line starting with " + " / ".join(repr(p) for p in prefixes)
                        + " was NOT found in: " + ", ".join(not_dropped)
                        + f" (it was removed from {len(dropped)} file(s)).")

    gaps = find_gaps(keys)
    if gaps:
        txt = ", ".join(f"{y}-W{w:02d} (week of {date_label(dt.date.fromisocalendar(y, w, 1))})"
                        for y, w in gaps)
        (errors if args.strict else warnings).append(
            "No file for these weeks between the first and the last week: " + txt
            + ". Nothing was added for them.")
    if problems["empty"]:
        warnings.append("Files with no text were left out: " + ", ".join(problems["empty"]))
    if problems["skipped"]:
        warnings.append("Left out because their status is not final: " + "; ".join(problems["skipped"]))
    if problems["unknown_special"]:
        warnings.append("NOT included (the name starts with '_' but is not _foreword, _afterword "
                        "or _part-MM): " + ", ".join(problems["unknown_special"]))
    warnings.extend(problems["notes"])
    for (y, m) in sorted(parts):
        if not any(dt.date.fromisocalendar(wy, ww, 4).month == m and
                   dt.date.fromisocalendar(wy, ww, 4).year == y for wy, ww in keys):
            warnings.append(f"The monthly part for {LANGS[args.lang]['months'][m - 1]} {y} "
                            f"({parts[(y, m)]['rel']}) has no weeks in that month; it was placed "
                            "in date order anyway.")
    unlisted = sorted(c for c in stats.rows if c not in cmap)
    if unlisted:
        warnings.append("Symbols that were not in the table were removed: "
                        + ", ".join(f"{c} ({uplus(c)})" for c in unlisted)
                        + ". If one of them carries meaning, give it a replacement with --char-map.")

    # --- statistics and colophon
    words = (sum(len(re.findall(r"\w+", e["body"])) for e in weeks.values())
             + sum(len(re.findall(r"\w+", e["body"])) for e in parts.values()))
    recon = [(k, e) for k, e in sorted(weeks.items()) if e["reconstructed"]]
    recon += [(k, e) for k, e in sorted(parts.items()) if e["reconstructed"]]
    commit = args.source_commit.strip()
    if not commit:
        gr = find_git_root(src)
        if gr:
            r = run(["git", "rev-parse", "HEAD"], cwd=src)
            commit = r.stdout.strip() if r.returncode == 0 else ""
    n_files = len(weeks) + len(parts) + len(special)
    colophon = ""
    if colophon_text.strip():
        values = dict(weeks=len(weeks), parts=len(parts), files=n_files, words=f"{words:,}",
                      first_week=dt.date.fromisocalendar(*keys[0], 1).isoformat(),
                      last_week=dt.date.fromisocalendar(*keys[-1], 1).isoformat(),
                      reconstructed=len(recon), commit=commit or "not recorded",
                      date=dt.date.today().isoformat())
        colophon, unknown = fill_placeholders(colophon_text, values)
        if unknown:
            warnings.append("Unknown placeholder(s) in the colophon text, printed as written: "
                            + ", ".join("{" + u + "}" for u in sorted(unknown)))
        if "{commit}" in colophon_text and not commit:
            warnings.append("The colophon uses {commit} but no commit is known; it prints 'not "
                            "recorded'. Pass --source-commit <hash> from the staging step.")

    manuscript = build_manuscript(weeks, parts, special, args, multi_year, colophon)
    write_text(out / "manuscript.md", manuscript)
    write_text(out / "header.tex", build_header(args, fmt))

    # --- font choice, PDF
    font, font_info, info, pdf_name, pages = None, None, None, None, None
    if args.no_pdf:
        not_checked.append("No PDF was built (--no-pdf), so page count, page size, fonts and the "
                           "characters in the font were not checked.")
    else:
        miktex = miktex_in_use()
        xe = xelatex_base(args.miktex_auto_install and miktex)
        if args.miktex_auto_install and not miktex:
            not_checked.append("--miktex-auto-install was ignored because this xelatex is not MiKTeX.")
        chars = {c for c in manuscript if ord(c) > 127} | set(STRUCT_CHARS)
        font, font_info = choose_font(out, chars, xe, args.font)
        if font is None:
            if not font_info["checked"]:
                errors.append("Testing the fonts did not finish (xelatex waited too long). On MiKTeX "
                              "this usually means it wants to install a package - run once with "
                              "--miktex-auto-install, or install the 'libertinus-fonts' package "
                              "in the MiKTeX console.")
            else:
                errors.append("None of the fonts " + ", ".join(FONT_CANDIDATES) + " could be used. "
                              "Install one of them (on MiKTeX: package 'libertinus-fonts') or "
                              "name a font with --font.")
        else:
            if font_info["missing"] and not (args.emoji_font or args.cjk_font or args.symbol_font):
                warnings.append(f"No installed font has every character in the book; {font} comes "
                                "closest. Missing: " + ", ".join(f"{c} ({uplus(c)})"
                                                                 for c in sorted(font_info["missing"])))
            fb, unprintable, fb_notes = build_fallback_block(
                out, xe, chars, font, font_info["missing"], args.emoji_font, args.cjk_font,
                args.symbol_font)
            for n in fb_notes:
                warnings.append(n)
            if unprintable:
                errors.append("Neither the main font nor a fallback font can print: "
                              + ", ".join(f"{c} ({uplus(c)})" for c in sorted(unprintable)))
            if fb:
                write_text(out / "header.tex", build_header(args, fmt, fb))
            pdf, log = render_pdf(out, args, fmt, font, xe)
            errors += log["err"]
            warnings += log["warn"]
            if pdf:
                txt = log["log"]
                missing = sorted(set(MISSING_RE.findall(txt)))
                if missing:
                    where = {}
                    for kind, k, e in items:
                        for c, _ in missing:
                            if c in e["body"]:
                                where.setdefault(c, []).append(e["rel"])
                    msg = ("The font cannot print these characters, so they would be BLANK in the "
                           "book: " + "; ".join(
                               f"{c} ({uplus(c)}) in " + (", ".join(where[c][:4]) +
                                                          (" ..." if len(where.get(c, [])) > 4 else "")
                                                          if c in where else "the title pages")
                               for c, _ in missing)
                           + ". Add a replacement with --char-map or choose another --font.")
                    (errors if args.strict_chars else warnings).append(msg)
                if "No hyphenation patterns" in txt:
                    warnings.append("No hyphenation patterns were loaded - lines may break unattractively.")
                big = [float(x) for x in re.findall(r"Overfull \\hbox \(([\d.]+)pt too wide", txt)
                       if float(x) > 5]
                if big:
                    warnings.append(f"{len(big)} line(s) stick out more than 5 pt into the margin.")
                info = inspect_pdf(pdf, txt, not args.skip_poppler)
                pdf_name = (f"weekly-journal_{args.format}_" + (str(args.year) if args.year else "all")
                            + ".pdf")
                shutil.copyfile(pdf, out / pdf_name)
                pages = info["pages"]
                exp_w, exp_h = fmt["size"][0] + 2 * args.bleed, fmt["size"][1] + 2 * args.bleed
                if info["size_mm"]:
                    dw, dh = abs(info["size_mm"][0] - exp_w), abs(info["size_mm"][1] - exp_h)
                    if dw > 0.6 or dh > 0.6:
                        errors.append(f"The PDF page is {info['size_mm'][0]:.1f} x "
                                      f"{info['size_mm'][1]:.1f} mm but {exp_w:.1f} x {exp_h:.1f} mm "
                                      "was expected.")
                else:
                    not_checked.append("The page size of the PDF could not be read.")
                if info["fonts_ok"] is False:
                    errors.append("Not all fonts are embedded in the PDF"
                                  + (": " + ", ".join(n for n, ok in info["fonts"] if not ok)
                                     if info["fonts"] else "") + ".")
                elif info["fonts_ok"] is None:
                    not_checked.append("Whether all fonts are embedded in the PDF could not be "
                                       "checked (pdffonts is not installed). XeLaTeX normally embeds them.")
                elif info["notes"]:
                    not_checked.append("The PDF tools pdfinfo/pdffonts were not found, so page size and "
                                       "font embedding were read directly from the PDF file. That "
                                       "is a simpler check than the usual one.")
                if pages is not None:
                    if pages < HARDCOVER_MIN_PAGES:
                        errors.append(f"The book has only {pages} pages; epubli hardcover needs at "
                                      f"least {HARDCOVER_MIN_PAGES}.")
                    if pages > HARDCOVER_MAX_PAGES:
                        errors.append(f"The book has {pages} pages; epubli hardcover allows at most "
                                      f"{HARDCOVER_MAX_PAGES}.")
                    if pages % 2:
                        errors.append("The page count is odd (it should be even).")
                else:
                    not_checked.append("The page count could not be read.")
    shutil.rmtree(out / "_fontprobe", ignore_errors=True)

    not_checked.append("How the pages look. Open the PDF and look at the title page, the contents, "
                       "the opening of a month, a normal week page and the last page.")
    not_checked.append("Whether epubli accepts the file. Their upload preview is the real test, "
                       "especially the page size (with or without the 3 mm bleed) and the margins.")

    # --- manifest
    def entry(e, **extra):
        d = dict(file=e["rel"], sha256=sha256(e["path"]))
        if e["reconstructed"]:
            d["reconstructed"] = True
        d.update(extra)
        return d
    manifest = dict(
        created=dt.datetime.now().isoformat(timespec="seconds"),
        format=args.format, language=args.lang, font=font, bleed_mm=args.bleed, layout=args.layout,
        source_commit=commit or None,
        weeks=[entry(weeks[k], year=k[0], week=k[1],
                     monday=dt.date.fromisocalendar(k[0], k[1], 1).isoformat()) for k in keys],
        parts=[entry(parts[k], year=k[0], month=k[1]) for k in sorted(parts)],
        foreword=entry(special["foreword"]) if "foreword" in special else None,
        afterword=entry(special["afterword"]) if "afterword" in special else None,
        symbols_replaced=[dict(char=c, code=uplus(c), printed_as=r["to"], times=r["count"],
                               files=sorted(r["files"])) for c, r in sorted(stats.rows.items())],
        pages=pages, manuscript_sha256=hashlib.sha256(manuscript.encode("utf-8")).hexdigest())
    write_text(out / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    report = make_report(args, fmt, keys, weeks, parts, special, words, font, font_info, info,
                         pages, pdf_name, errors, warnings, not_checked, stats, cmap, recon,
                         dropped, prefixes, out, colophon)
    write_text(out / "build-report.md", report)
    print(report)
    sys.exit(1 if errors else 0)


# ----------------------------------------------------------------------------- report
def write_report_abort(out: Path, errors, problems):
    L = ["# Build report", "", "**Result: NOT BUILT. The source files need attention first.**", "",
         "## Problems to fix"] + [f"- {e}" for e in errors]
    if problems["unknown_special"]:
        L += ["", "## Also noticed", "- Not included (name starts with '_' but is not a foreword, "
              "afterword or part file): " + ", ".join(problems["unknown_special"])]
    L += ["", "Nothing was built. Fix the files above and run the build again."]
    report = "\n".join(L) + "\n"
    write_text(out / "build-report.md", report)
    print(report)


def make_report(args, fmt, keys, weeks, parts, special, words, font, font_info, info, pages,
                pdf_name, errors, warnings, not_checked, stats, cmap, recon, dropped, prefixes,
                out, colophon):
    M = LANGS[args.lang]["months"]
    first = dt.date.fromisocalendar(*keys[0], 1)
    last = dt.date.fromisocalendar(*keys[-1], 1)
    if errors:
        result = f"BUILT, BUT {len(errors)} PROBLEM(S) MUST BE FIXED BEFORE PRINTING." \
            if (pdf_name or args.no_pdf) else "NOT FINISHED. See the problems below."
    elif args.no_pdf:
        result = "MANUSCRIPT BUILT (no PDF was requested)."
    elif warnings:
        result = f"BUILT. No problems, but {len(warnings)} thing(s) to read below."
    else:
        result = "BUILT. Nothing needs attention."
    L = [f"# Build report - {args.title}", "", f"**Result: {result}**", "", "## Summary", "",
         f"- Weeks in the book: **{len(keys)}**, from the week of {first.isoformat()} "
         f"(week {keys[0][1]}) to the week of {last.isoformat()} (week {keys[-1][1]})"]
    if parts:
        L.append(f"- Monthly parts (chapter openers): **{len(parts)}** - "
                 + ", ".join(f"{M[m - 1]} {y}" for (y, m) in sorted(parts)))
    else:
        L.append("- Monthly parts: none")
    L.append("- Foreword: " + ("yes" if "foreword" in special else "no")
             + ", afterword: " + ("yes" if "afterword" in special else "no")
             + ", colophon page: " + ("yes" if colophon else "no"))
    L.append(f"- Words in the book text: {words:,}")
    if pages is not None:
        L.append(f"- Pages: **{pages}** (epubli hardcover: {HARDCOVER_MIN_PAGES} to {HARDCOVER_MAX_PAGES})")
    w, h = fmt["size"]
    L.append(f"- Format: {args.format} {w / 10:g} x {h / 10:g} cm; PDF page "
             f"{w + 2 * args.bleed:g} x {h + 2 * args.bleed:g} mm "
             + (f"(includes {args.bleed:g} mm bleed on every side)" if args.bleed else "(no bleed)")
             + f"; book language {args.lang}")
    if font:
        L.append(f"- Font: **{font}** ({font_info['how']}"
                 + ("; every character used in the book was tested and is available)"
                    if font_info["checked"] and not font_info["missing"] else ")"))
    if info and info["size_mm"]:
        L.append(f"- Page size of the finished PDF: {info['size_mm'][0]:.1f} x "
                 f"{info['size_mm'][1]:.1f} mm ({info['size_source']})")

    L += ["", "## Problems to fix before printing"] + ([f"- {e}" for e in errors] or ["- None."])
    L += ["", "## Things to be aware of"] + ([f"- {x}" for x in warnings] or ["- None."])

    L += ["", "## Symbols that were replaced or removed", ""]
    if args.emoji == "keep":
        L.append("Symbol replacement was switched off (--emoji keep); nothing was changed.")
    if args.emoji_font or args.cjk_font or args.symbol_font:
        L.append("Fallback fonts: " + "; ".join(
            [t for t in ["emoji = " + args.emoji_font if args.emoji_font else "",
                         "cjk = " + args.cjk_font if args.cjk_font else "",
                         "symbol = " + args.symbol_font if args.symbol_font else ""] if t]) + ".")
    elif not stats.rows and not stats.invisible:
        L.append("No emoji-like symbols were found. Nothing was changed.")
    else:
        L += ["The text itself is never rewritten, except for the symbols in this table. "
              "Unlisted symbols are removed; add your own wishes with --char-map.", "",
              "| Symbol | Code | Name | Printed as | Times | Files |", "|---|---|---|---|---|---|"]
        for c, r in sorted(stats.rows.items(), key=lambda kv: -kv[1]["count"]):
            shown = f"`{r['to']}`" if r["to"] else "(removed)"
            src_note = "" if c in cmap else " (not in table)"
            L.append(f"| {c} | {uplus(c)} | {describe_char(c)} | {shown}{src_note} | "
                     f"{r['count']} | {len(r['files'])} |")
        if stats.invisible:
            L += ["", f"Also removed: {stats.invisible} invisible emoji marks (variation selectors, "
                      "joiners). They print nothing."]
    if prefixes:
        L += ["", f"Trailing line starting with " + " / ".join(repr(p) for p in prefixes)
              + f" removed from {len(dropped)} file(s)."]

    L += ["", "## Weeks that were reconstructed (not original)", ""]
    if recon:
        L.append("These files are marked `reconstructed: true`:")
        for k, e in recon:
            if len(k) == 2 and k in weeks and weeks[k] is e:
                L.append(f"- Week {k[1]} of {k[0]} (week of "
                         f"{dt.date.fromisocalendar(k[0], k[1], 1).isoformat()}) - {e['rel']}")
            else:
                L.append(f"- Monthly part {M[k[1] - 1]} {k[0]} - {e['rel']}")
    else:
        L.append("None are marked as reconstructed.")

    L += ["", "## Not checked by this tool"] + [f"- {x}" for x in not_checked]

    L += ["", "## Where the files are", "",
          f"- Output folder: `{out}`",
          "- `build-report.md` and `manifest.json`: small; these two belong in the memory repository.",
          "- `manuscript.md`" + (f" and `{pdf_name}`" if pdf_name else "")
          + ": the full book text. Keep them OUTSIDE the repository."]
    if font_info and font_info["tried"]:
        L += ["", "## Font test", "", "Each font was tried with a one-page test containing every "
              "special character of this book (regular, bold, italic):", ""]
        for name, status, missing in font_info["tried"]:
            res = ("complete" if status == "ok" and not missing else
                   f"missing {len(missing)} character(s)" if status == "ok" else status)
            L.append(f"- {name}: {res}")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
