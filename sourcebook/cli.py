"""Source code to a book.

  sourcebook new LINK_OR_PATH     fetch, design chapters, label, plan; prints the outline and what writing will cost
  sourcebook make BOOK            write what has no draft yet, check it, render every format

Single steps, for tuning: extract, classify, evaluate, plan, write, art, check, render, status, list"""
import argparse
import sys

import httpx

from .model import Book, book_keys, read_jsonl

STEPS = ["new", "make", "extract", "classify", "evaluate", "plan", "write", "art", "check", "render", "status", "list"]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sourcebook", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=STEPS, metavar="STEP")
    p.add_argument("target", nargs="?", help="new: a git link or a folder; otherwise the book's name")
    p.add_argument("--name", help="new: name for the book (default: from the link or folder)")
    p.add_argument("--make", action="store_true", help="new: go straight on to make, without stopping at the outline")
    p.add_argument("--yes", action="store_true", help="new: accept a labeling cost above $1")
    p.add_argument("--model", help="classify, evaluate: decision model")
    p.add_argument("--force", action="store_true", help="plan: overwrite plan.yaml; write: replace existing drafts; art: redraw")
    p.add_argument("--missing", action="store_true", help="write: only planned sections absent from existing drafts")
    p.add_argument("--chapters", nargs="+", metavar="KEY", help="write, art: only these chapters")
    p.add_argument("--vault", help="render, make: also write the notes into this Obsidian vault")
    return p


def pick(name: str | None) -> Book:
    keys = book_keys()
    if name is None and len(keys) != 1:
        raise ValueError(f"which book? {', '.join(keys) or 'none yet: sourcebook new LINK_OR_PATH'}")
    return Book(name or keys[0])


def status(book: Book) -> None:
    planned = book.plan()["chapters"] if book.plan_path.exists() else []
    drafts = book.chapters()
    print(f"functions {len(book.units())}")
    print(f"labels    {len({r['unit'] for r in read_jsonl(book.labels_path)})}")
    print(f"planned   {sum(len(c['sections']) for c in planned)} sections")
    print(f"drafts    {len(drafts)} chapters")
    print(f"usd       {sum(c['meta'].get('usd', 0) for c in drafts):.4f}")


def write_step(book: Book, chapters=None, force=False, missing=False) -> bool:
    """-> False when every chapter already has a draft."""
    from . import write
    have = {c["key"] for c in book.chapters()}
    planned = [c["key"] for c in book.plan()["chapters"]]
    if bad := set(chapters or []) - set(planned):
        raise ValueError(f"not in the plan: {', '.join(sorted(bad))}")
    keys = [k for k in planned if (not chapters or k in chapters) and (force or missing or k not in have)]
    if not keys:
        return False
    print(f"writing {', '.join(keys)} with {book.cfg['models']['writer']}", flush=True)
    for k, v in (write.write_missing if missing else write.write_book)(book, only=keys).items():
        print(f"  {k}: {v if missing else '$%.2f, %d redrafted, %d dropped' % (v['usd'], v['redrafted'], v['dropped'])}")
    return True


def art_step(book: Book, chapters=None, force=False) -> None:
    from . import figures
    if bad := set(chapters or []) - {c["key"] for c in book.chapters()}:
        raise ValueError(f"no draft for: {', '.join(sorted(bad))}")
    for k, caption in figures.draw_book(book, chapters, force).items():
        print(f"  art, {k}: {caption}")


def check_step(book: Book) -> None:
    from . import gate
    found = gate.check_drafts(book)
    for key, heading, why, text in found:
        print(f"{key} / {heading}: {why}\n    {text[:300]}")
    print(f"{len(found)} paragraphs to review")


def render_step(book: Book, vault=None) -> None:
    from . import render
    for p in render.render_all(book, vault):
        print(p)


def make(book: Book, vault=None) -> None:
    write_step(book)
    if book.cfg["figures"]["art"]:
        art_step(book)
    check_step(book)
    render_step(book, vault)


def run(a: argparse.Namespace) -> None:
    if a.step == "list":
        print("\n".join(book_keys()))
        return
    if a.step == "new":
        from . import design
        if not a.target:
            raise ValueError("new needs a git link or a folder")
        print("Source code is sent to the model providers in sourcebook/defaults.yaml.", flush=True)
        book = design.new_book(a.target, a.name, a.yes, say=lambda s: print(s, flush=True))
        print("\n" + design.outline(book))
        if a.make:
            return make(book, a.vault)
        print(f"\nEdit {book.plan_path} if you like, then: sourcebook make {book.key}")
        return
    book = pick(a.target)
    if a.step == "make":
        make(book, a.vault)
    elif a.step == "extract":
        from . import extract
        print(f"{len(extract.extract(book))} functions")
    elif a.step == "classify":
        from . import classify
        r = classify.classify(book, model=a.model)
        print(f"sent {r['sent']}, skipped {r['skipped']}, failed {len(r['failed'])}, cost ${r['cost']:.4f}")
    elif a.step == "evaluate":
        from . import classify
        for m in [a.model] if a.model else dict.fromkeys(r["model"] for r in read_jsonl(book.labels_path)):
            r = classify.evaluate(book, model=m)
            print(f"{m:28} {r['right']}/{r['n']}")
    elif a.step == "plan":
        from . import design
        design.make_plan(book, force=a.force)
        print(design.outline(book))
    elif a.step == "write":
        if not write_step(book, a.chapters, a.force, a.missing):
            raise ValueError("every chapter has a draft; --missing fills gaps, --force replaces drafts")
    elif a.step == "art":
        art_step(book, a.chapters, a.force)
    elif a.step == "check":
        check_step(book)
    elif a.step == "render":
        render_step(book, a.vault)
    elif a.step == "status":
        status(book)


def main(argv=None) -> None:
    a = parser().parse_args(argv)
    try:
        run(a)
    except (ValueError, RuntimeError, OSError, KeyError, httpx.HTTPError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
