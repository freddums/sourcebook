"""python -m sourcebook <step> --book shogo"""
import argparse
import sys

import httpx

from .model import Book, read_jsonl

STEPS = ["extract", "classify", "evaluate", "plan", "write", "import-legacy", "check", "render", "status"]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sourcebook", description="Source tree to EPUB, HTML and Obsidian notes.")
    p.add_argument("step", choices=STEPS)
    p.add_argument("paths", nargs="*", help="import-legacy: old chapter .md files")
    p.add_argument("--book", default="shogo")
    p.add_argument("--model", help="classify, evaluate: decision model key")
    p.add_argument("--limit", type=int, help="classify: first N eligible units")
    p.add_argument("--mock", action="store_true", help="classify: offline fake answers")
    p.add_argument("--force", action="store_true", help="plan: overwrite plan.yaml; write, import-legacy: replace existing drafts")
    p.add_argument("--missing", action="store_true", help="write: only planned sections absent from existing drafts")
    p.add_argument("--chapters", nargs="+", metavar="KEY", help="write: only these chapters")
    p.add_argument("--vault", help="render: write obsidian notes into this vault")
    return p


def status(book: Book) -> None:
    units = book.units()
    plan = (book.plan() if book.plan_path.exists() else None) or {}
    drafts = book.chapters()
    usd = sum(c.get("meta", {}).get("usd", 0) or 0 for c in drafts)
    print(f"units     {len(units)}")
    print(f"labels    {len(read_jsonl(book.labels_path))}")
    print(f"planned   {sum(len(c.get('sections', [])) for c in plan.get('chapters', []))} sections")
    print(f"drafts    {len(drafts)} chapters")
    print(f"usd       {usd:.4f}")


def run(a: argparse.Namespace) -> None:
    book = Book(a.book)
    if a.step == "extract":
        from . import extract
        print(f"{len(extract.extract(book))} units")
    elif a.step == "classify":
        from . import classify
        only = None
        if a.limit is not None:
            min_loc = book.cfg["classify"]["min_loc"]
            only = [uid for uid, u in book.units().items() if u.loc >= min_loc][:a.limit]
        r = classify.classify(book, model=a.model, mock=a.mock, only=only)
        print(f"sent {r['sent']}, skipped {r['skipped']}, failed {len(r['failed'])}, cost ${r['cost']:.4f}")
    elif a.step == "evaluate":
        from . import classify
        models = list(dict.fromkeys(r["model"] for r in read_jsonl(book.labels_path)))
        for m in ["keyword", *models]:
            r = classify.evaluate(book, model=m)
            pct = 100 * r["right"] / r["n"] if r["n"] else 0
            print(f"{m:28} {r['right']}/{r['n']}  {pct:.1f}%")
    elif a.step == "plan":
        from . import plan
        r = plan.make_plan(book, force=a.force)
        print(f"planned {sum(len(c.get('sections', [])) for c in r.get('chapters', []))} sections -> {book.plan_path}")
    elif a.step == "write":
        from . import write
        have = {c["key"] for c in book.chapters()}
        planned = [c["key"] for c in book.plan()["chapters"]]
        if bad := set(a.chapters or []) - set(planned):
            raise ValueError(f"not in the plan: {', '.join(sorted(bad))}")
        keys = [k for k in planned if (not a.chapters or k in a.chapters) and (a.force or a.missing or k not in have)]
        if not keys:
            raise ValueError("every chapter has a draft; use --missing to fill gaps or --force to replace drafts")
        print(f"chapters: {', '.join(keys)}")
        print(f"writer:   {book.cfg['models']['writer']}")
        report = (write.write_missing if a.missing else write.write_book)(book, only=keys)
        for k, v in report.items():
            print(f"{k}: {v}")
    elif a.step == "import-legacy":
        from . import legacy
        if not a.paths:
            raise ValueError("import-legacy needs one or more PATHS")
        if book.chapters() and not a.force:
            raise ValueError("drafts exist and may hold edits; use --force to replace them")
        for k, v in legacy.import_legacy(book, a.paths).items():
            print(f"{k}: {v}")
    elif a.step == "check":
        from . import gate
        found = gate.check_drafts(book)
        for key, heading, why, text in found:
            print(f"{key} / {heading}: {why}\n    {text[:300]}")
        print(f"{len(found)} to review")
    elif a.step == "render":
        from . import render
        for p in render.render_all(book, a.vault):
            print(p)
    elif a.step == "status":
        status(book)


def main(argv=None) -> None:
    a = parser().parse_args(argv)
    try:
        run(a)
    except (ValueError, RuntimeError, OSError, KeyError, httpx.HTTPError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
