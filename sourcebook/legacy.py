"""Old shogo_ch_<key>.md chapters -> drafts/<key>.json, so prose already paid for is kept.

Format: "# title"; intro prose; "## label" + "[Func]{.sub}" per section; fenced code; "---"; closing prose.
"""
import json
import re
from pathlib import Path

from .model import Book, Unit, write_text

SUB = re.compile(r"^\[(.+?)\]\{\.sub\}\s*$")
PLACEHOLDER = "source not extracted"
REFUSAL = re.compile(r"source for .{0,80}wasn't actually extracted|there's only a placeholder", re.S)


def _norm(line: str) -> str:
    return "".join(line.split())


def parse_body(lines: list[str]) -> list[dict]:
    """Paragraphs and fenced code, in order: [{"type": "prose"|"code", "text": ...}]."""
    blocks, para, code = [], [], None

    def flush():
        if para:
            blocks.append({"type": "prose", "text": "\n".join(para).strip()})
            para.clear()

    for line in lines:
        if line.startswith("```"):
            if code is None:
                flush()
                code = []
            else:
                blocks.append({"type": "code", "text": "\n".join(code)})
                code = None
        elif code is not None:
            code.append(line)
        elif line.strip():
            para.append(line)
        else:
            flush()
    flush()
    # The old writer sometimes echoed a title as its own "# ..." line; those split EPUB chapters.
    return [b for b in blocks if b["text"].strip() and not (b["type"] == "prose" and re.match(r"#+ .*$", b["text"]))]


def locate(code: str, unit: Unit) -> tuple[int, int] | None:
    """Find quoted code in the unit, ignoring whitespace; partial lines count. -> (start, end) file lines."""
    want = _norm(code)
    have, owner = "", []
    for i, l in enumerate(unit.source.split("\n")):
        n = _norm(l)
        have += n
        owner += [unit.start + i] * len(n)
    at = have.find(want) if want else -1
    return None if at < 0 else (owner[at], owner[at + len(want) - 1])


def subject(func: str | None, heading: str, codes: list[str], pins: dict[str, str],
            units: dict[str, Unit]) -> tuple[Unit | None, str]:
    """The function a section explains = the one containing most of its quoted code.

    The old generator paired headings and functions by position and got some wrong, so the label only breaks ties.
    pins: heading -> function name. -> (unit, corrected heading)."""
    def named(name):
        return [u for u in units.values() if u.name == name]

    labeled = named(func) or named(pins.get(heading))
    if not codes:
        return max(labeled, key=lambda u: u.loc, default=None), heading
    pool = labeled + [u for name in pins.values() for u in named(name) if u not in labeled]
    if not pool:
        return None, heading
    hits = {u.id: sum(locate(c, u) is not None for c in codes) for u in pool}
    best = max(pool, key=lambda u: (hits[u.id], u in labeled, u.loc))
    if best.name in {u.name for u in labeled}:
        return best, heading
    return best, next((h for h, name in pins.items() if name == best.name), best.name)


def convert(key: str, text: str, units: dict[str, Unit], order: int, source: str, report: dict,
            pins: dict[str, str] | None = None) -> dict:
    lines = text.split("\n")
    title = lines[0].lstrip("# ").strip()
    rule = max((i for i, l in enumerate(lines) if l.strip() == "---"), default=None)
    body, tail = (lines[:rule], lines[rule + 1:]) if rule is not None else (lines, [])
    h2 = [i for i, l in enumerate(body) if l.startswith("## ")]
    intro = parse_body(body[1:h2[0] if h2 else len(body)])
    sections = []
    for n, i in enumerate(h2):
        part = body[i + 1:h2[n + 1] if n + 1 < len(h2) else len(body)]
        heading = body[i][3:].strip()
        func = None
        for j, l in enumerate(part):
            if l.strip():
                m = SUB.match(l)
                if m:
                    func, part = m.group(1), part[j + 1:]
                break
        blocks = parse_body(part)
        codes = [b for b in blocks if b["type"] == "code"]
        if (codes and all(PLACEHOLDER in b["text"] for b in codes)) or any(REFUSAL.search(b["text"]) for b in blocks):
            report["skipped_sections"].append(f"{key}: {heading} ({func}, source not extracted)")
            continue
        unit, new = subject(func, heading, [b["text"] for b in codes], pins or {}, units)
        if new != heading:
            report["relabeled"].append(f"{key}: {heading!r} -> {new!r} ({unit.name})")
            heading = new
        for b in codes:
            home, span = unit, locate(b["text"], unit) if unit else None
            if span is None:  # quoted from a neighbouring function: accept only a unique home
                hits = [(u, s) for u in units.values() if (s := locate(b["text"], u))]
                home, span = hits[0] if len(hits) == 1 else (None, None)
            b["unit"] = home.id if home else None
            if span:
                b["start"], b["end"] = span
                b["text"] = home.lines(*span)
                report["code_matched"] += 1
            else:
                b["start"] = b["end"] = None
                report["code_unmatched"].append(f"{key}: {heading}: {b['text'].strip().split(chr(10))[0][:60]}")
        sections.append({"heading": heading, "unit": unit.id if unit else None, "blocks": blocks, "dropped": []})
    report["sections"] += len(sections)
    return {"key": key, "title": title, "order": order, "intro": intro, "sections": sections,
            "closing": parse_body(tail), "meta": {"model": "legacy", "source": source}}


def import_legacy(book: Book, paths: list) -> dict:
    """-> {chapters, sections, code_matched, code_unmatched, skipped_sections, relabeled}. Writes drafts/<key>.json."""
    order = {c["key"]: i + 1 for i, c in enumerate(book.cfg["chapters"])}
    units = book.units()
    pins = {c["key"]: {p["heading"]: p["unit"] for p in c.get("pins", [])} for c in book.cfg["chapters"]}
    report = {"chapters": 0, "sections": 0, "code_matched": 0, "code_unmatched": [], "skipped_sections": [], "relabeled": []}
    for p in map(Path, paths):
        key = re.fullmatch(r".*_ch_(\w+)\.md", p.name)
        if not key or key.group(1) not in order:
            raise ValueError(f"{p.name}: not a chapter file of this book")
        k = key.group(1)
        ch = convert(k, p.read_text(), units, order[k], p.name, report, pins[k])
        write_text(book.drafts / f"{k}.json", json.dumps(ch, indent=1))
        report["chapters"] += 1
    return report
