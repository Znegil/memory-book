#!/usr/bin/env python3
"""Stage the finished weekly summaries and monthly essences for build_book.py.

Reads the memory repository, writes a flat folder of files named the way
build_book.py expects. It never modifies the repository, and refuses to write
inside it, so the book text is never duplicated into the size-limited repo.

    python3 stage.py --repo "$MEMORY_DIR" --out /tmp/book_stage --year 2026

Output names:  YYYY-MM-DD.md   (the Monday that starts the week)
               _part-NN.md     (a monthly essence, NN = 01..12)
               _foreword.md    (only if --foreword is given)
               _opening.md     (only if --opening is given)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

WEEK_RE = re.compile(r"weeklysummary-(\d{4})-(\d{2})-(\d{2})\.md$")
ESSENCE_RE = re.compile(r"monthly_essence-(\d{4})-(\d{2})\.md$")
EST_WORDS_PER_PAGE = 500          # Wissenschaft 17x24, 11 pt, our margins - rough only
FOLDERS = (("system", "mid_term_memory"), ("journal", "weekly_summaries"))


def collect(repo: Path, year):
    weeks, essences, ignored = [], [], []
    for parts in FOLDERS:
        d = repo.joinpath(*parts)
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            m = WEEK_RE.search(p.name)
            if m:
                try:
                    weeks.append((date(int(m[1]), int(m[2]), int(m[3])), p))
                except ValueError:
                    ignored.append(f"{p.name} (impossible date)")
                continue
            m = ESSENCE_RE.search(p.name)
            if m:
                essences.append(((int(m[1]), int(m[2])), p))
                continue
            ignored.append(p.name)
    if year:
        weeks = [(d, p) for d, p in weeks if d.isocalendar()[0] == year]
        essences = [(k, p) for k, p in essences if k[0] == year]
    return weeks, essences, sorted(set(ignored))


def check(weeks):
    problems, seen = [], {}
    for d, p in sorted(weeks):
        iso = d.isocalendar()[:2]
        if iso in seen:
            problems.append(f"two files for {iso[0]}-W{iso[1]:02d}: {seen[iso].name} and {p.name}")
        seen[iso] = p
        # A week normally starts on a Monday. The one legitimate exception is the single
        # file that opens an ISO year mid-week (the year's first partial week, e.g. the
        # Thursday of Jan 1): it is the only file for that ISO week and cannot collide.
        opening_partial = iso[1] == 1 and d.day <= 7 and 1 <= d.month <= 1
        if d.isoweekday() != 1 and not opening_partial:
            problems.append(f"{p.name}: not a Monday (belongs to {iso[0]}-W{iso[1]:02d})")
    gaps = []
    if seen:
        cur, last = date.fromisocalendar(*min(seen), 1), date.fromisocalendar(*max(seen), 1)
        while cur <= last:
            if cur.isocalendar()[:2] not in seen:
                gaps.append(cur.isocalendar()[:2])
            cur += timedelta(days=7)
    return problems, gaps


def main():
    ap = argparse.ArgumentParser(description="Stage weeklies + essences for build_book.py")
    ap.add_argument("--repo", default=os.environ.get("MEMORY_DIR"),
                    help="memory repository root (default: $MEMORY_DIR)")
    ap.add_argument("--out", required=True, help="staging folder - must be OUTSIDE the repository")
    ap.add_argument("--year", type=int, help="only weeks/essences of this ISO year")
    ap.add_argument("--foreword", help="a foreword file to copy in as _foreword.md")
    ap.add_argument("--opening",
                    help="an overview / year-in-review piece to copy in as _opening.md")
    ap.add_argument("--clean", action="store_true", help="empty the staging folder first")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--force", action="store_true", help="carry on even if a week has two files")
    args = ap.parse_args()

    if not args.repo:
        sys.exit("give --repo or set $MEMORY_DIR")
    repo, out = Path(args.repo).resolve(), Path(args.out).resolve()
    if not repo.is_dir():
        sys.exit(f"repository not found: {repo}")
    if out == repo or repo in out.parents:
        sys.exit(f"refusing to stage inside the repository ({out}) - the book text must not be committed")

    weeks, essences, ignored = collect(repo, args.year)
    problems, gaps = check(weeks)
    dupes = [p for p in problems if p.startswith("two files")]

    plan = [(f"_part-{mo:02d}.md", p) for (_y, mo), p in sorted(essences)]
    plan += [(f"{d.isoformat()}.md", p) for d, p in sorted(weeks)]
    words = 0
    for _name, p in plan:
        words += len(re.findall(r"\w+", p.read_text(encoding="utf-8", errors="replace")))

    print(f"repository : {repo}")
    print(f"staging    : {out}{'   (dry run)' if args.dry_run else ''}")
    print(f"weeks      : {len(weeks)}" + (f"  {min(d for d, _ in weeks)} .. {max(d for d, _ in weeks)}" if weeks else ""))
    print(f"essences   : {len(essences)}")
    print(f"words      : {words:,}   (~{words / EST_WORDS_PER_PAGE:.0f} pages at {EST_WORDS_PER_PAGE} words/page, estimate only)")
    if ignored:
        print("ignored    : " + ", ".join(ignored))
    if gaps:
        print("gaps       : " + ", ".join(f"{y}-W{w:02d}" for y, w in gaps))
    if problems:
        print("problems   :")
        for x in problems:
            print("  - " + x)
    if dupes and not args.force:
        print("\nRefusing to stage: a week has two files. Decide which is final, then re-run.")
        print("(or pass --force to stage the later file anyway)")
        sys.exit(2)
    if not plan:
        print("\nNothing to stage.")
        sys.exit(1)

    extra = "".join(" + " + n for n, f in (("_foreword.md", args.foreword),
                                                   ("_opening.md", args.opening)) if f)
    if args.dry_run:
        print(f"\nwould write {len(plan)} files" + extra)
        return
    if args.clean and out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, src in plan:
        shutil.copy2(src, out / name)
    if args.foreword:
        fw = Path(args.foreword)
        if not fw.is_file():
            sys.exit(f"foreword not found: {fw}")
        shutil.copy2(fw, out / "_foreword.md")
    if args.opening:
        op = Path(args.opening)
        if not op.is_file():
            sys.exit(f"opening not found: {op}")
        shutil.copy2(op, out / "_opening.md")
    print(f"\nwrote {len(plan)} files" + extra + f" to {out}")
    print("next: copy this folder to the build machine and run build_book.py --format wissenschaft")


if __name__ == "__main__":
    main()
