"""Checks on drafted blocks. Hard checks are code; the soft check asks the decision model."""
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from . import clients
from .model import Book, Unit

IDENT = re.compile(r"[A-Za-z_]\w{2,}")
SPAN = re.compile(r"`([^`\n]+)`")
LIST_MARKER = re.compile(r"^\s*(#|[-*+]\s|\d+\.\s)")
CLOSERS = "\"')]}*_`\u201d\u2019"
ALLOWED = {
    "nullptr", "std", "true", "false", "this", "sizeof", "const", "static", "virtual", "void", "int", "bool",
    "char", "float", "double", "long", "short", "unsigned", "signed", "struct", "class", "enum", "union",
    "typedef", "namespace", "template", "operator", "new", "delete", "inline", "extern", "volatile",
    "if", "else", "for", "while", "do", "switch", "case", "default", "break", "continue", "return", "goto",
    "NULL", "TRUE", "FALSE", "size_t", "BOOL", "DWORD", "WORD", "BYTE", "main", "int32_t", "uint32_t",
}


@lru_cache(maxsize=None)
def _scan(src: str, exts: tuple, encoding: str) -> frozenset:
    found = set()
    for p in Path(src).rglob("*"):
        if p.is_file() and p.suffix.lower() in exts:
            found.update(IDENT.findall(p.read_text(encoding=encoding, errors="replace")))
    return frozenset(found)


def symbols(book: Book) -> set[str]:
    """Identifiers in every source file, plus a few keywords prose may use."""
    s = book.cfg["source"]
    return set(_scan(str(book.src), tuple(e.lower() for e in s["extensions"]), s["encoding"])) | ALLOWED


def known(ident: str, syms: set[str]) -> bool:
    """In the source, or a fragment prose quotes from it: `PlrName1` (from "PlrName%i"), `NUM_CACHED_`, `Dlg`."""
    if ident in syms or ident.rstrip("0123456789") in syms:
        return True
    return (len(ident) <= 4 or "_" in (ident[0], ident[-1])) and any(ident in s for s in syms)


def check_prose(text: str, syms: set[str], before_code: bool = False) -> str | None:
    if not text.strip():
        return "empty prose"
    for line in text.split("\n"):
        if LIST_MARKER.match(line):
            return f"list or heading marker: {line.strip()[:30]}"
    if "```" in text:
        return "code fence in prose"
    if text.rstrip().rstrip(CLOSERS)[-1:] not in (".", "!", "?", "\u2026", ":" if before_code else "."):
        return "does not end in sentence punctuation"
    for span in SPAN.findall(text):
        for ident in IDENT.findall(span):
            if not known(ident, syms):
                return f"identifier not in source: {ident}"
    return None


def check_code(b: dict, unit: Unit | None, max_lines: int) -> str | None:
    if unit is None:
        return "code block without a unit"
    s, e = b.get("start"), b.get("end")
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in (s, e)):
        return "line numbers missing"
    if not unit.start <= s <= e <= unit.end:
        return f"lines {s}-{e} outside {unit.start}-{unit.end}"
    if e - s + 1 > max_lines:
        return f"{e - s + 1} lines, max {max_lines}"
    if not unit.lines(s, e).strip():
        return "blank code"
    return None


def _next_is_code(blocks: list[dict], i: int) -> bool:
    return i + 1 < len(blocks) and blocks[i + 1].get("type") == "code"


def check_blocks(blocks: list[dict], unit: Unit | None, syms: set[str], max_lines: int) -> list[tuple[int, str]]:
    """-> [(block index, reason)] for each failing block."""
    bad = []
    for i, b in enumerate(blocks):
        why = check_prose(b.get("text", ""), syms, _next_is_code(blocks, i)) if b.get("type") == "prose" else (
            check_code(b, unit, max_lines) if b.get("type") == "code" else "unknown block type")
        if why:
            bad.append((i, why))
    return bad


def clip(code: str, limit: int) -> str:
    """Cut at a line boundary at or under limit characters."""
    if len(code) <= limit:
        return code
    return code[:limit].rsplit("\n", 1)[0]


MAX_CODE = 40_000  # whole function in practice; the models take 16k tokens per question
# Wording chosen 2026-12-28 on Nemotron: 37/37 accurate paragraphs pass, 9/10 with one altered fact fail at 0.5.
# Asking "is it consistent with the code shown?" failed 12 of 13 sound paragraphs for mentioning callers.
QUESTION = {"type": "noul", "instructions": (
    "Does the paragraph state something about this code that the code, callers or called functions shown "
    "prove false? Metaphor, opinion, background, and statements about code not shown do not count.")}


def support(paragraph: str, unit: Unit, book: Book, units: dict[str, Unit] | None = None, mock: bool = False) -> dict:
    """Soft check. -> {"p": P(nothing contradicted by the code), "usage": {...}}."""
    units = units or {}
    state = {"function": unit.name,
             "callers": [units[c].name for c in unit.callers if c in units][:8],
             "called_functions": [units[c].signature[:160] for c in unit.calls if c in units][:15],
             "code": clip(unit.numbered(), MAX_CODE), "paragraph": paragraph}
    r = clients.decide(book.cfg["models"]["gate"], state, {"contradicted": QUESTION}, mock=mock)
    return {"p": 1 - r["answers"]["contradicted"]["p_yes"], "usage": r["usage"]}


def checker(units: dict[str, Unit], mock: bool = False):
    """support() with the repo's units bound: fn(paragraph, unit, book)."""
    return lambda p, u, b: support(p, u, b, units, mock)


def check_drafts(book: Book, support=None) -> list[tuple[str, str, str, str]]:
    """Every check over the current drafts, whoever wrote them. -> [(chapter, heading, reason, paragraph)]."""
    units, syms, w = book.units(), symbols(book), book.cfg["write"]
    support = support or checker(units)
    out, soft = [], []
    for c in book.chapters():
        parts = [("(intro)", None, c["intro"]), *((s["heading"], s["unit"], s["blocks"]) for s in c["sections"]),
                 ("(closing)", None, c["closing"])]
        for heading, uid, blocks in parts:
            unit = units.get(uid)
            bad = {}
            for i, b in enumerate(blocks):
                if b["type"] == "code":
                    home = units.get(b["unit"])
                    ok = home and b["start"] and home.lines(b["start"], b["end"]) == b["text"]
                    bad[i] = None if ok else "code does not match the source"
                else:
                    bad[i] = check_prose(b["text"], syms, _next_is_code(blocks, i))
                    if unit and not bad[i]:
                        soft.append((c["key"], heading, unit, b["text"]))
            out += [(c["key"], heading, why, blocks[i]["text"]) for i, why in bad.items() if why]
    with ThreadPoolExecutor(book.cfg["models"]["concurrency"]) as ex:
        ps = list(ex.map(lambda j: support(j[3], j[2], book)["p"], soft))
    out += [(k, h, f"contradicted by the code (p={p:.2f})", t)
            for p, (k, h, _, t) in sorted(zip(ps, soft), key=lambda x: x[0]) if p < w["support_threshold"]]
    return out
