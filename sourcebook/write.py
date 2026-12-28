"""LLM drafts -> drafts/<chapter>.json. Code blocks are line numbers; the text is copied from source.

Any OpenAI-compatible endpoint with strict json_schema output: models.writer_url, writer_key, writer.
Checked against docs and live 2026-12-28:
  https://docs.deepinfra.com/chat/structured-outputs.md  (usage.estimated_cost)
  https://openrouter.ai/docs/features/structured-outputs.md  (usage.cost; errors can arrive in a 200 body)
"""
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import clients, gate
from .config import env
from .model import Book, Unit, write_text

BLOCK_SCHEMA = {
    "type": "object",
    "properties": {"blocks": {"type": "array", "items": {
        "type": "object",
        "properties": {"type": {"type": "string", "enum": ["prose", "code"]}, "text": {"type": "string"},
                       "start": {"type": "integer"}, "end": {"type": "integer"}},
        "required": ["type", "text", "start", "end"],
        "additionalProperties": False}}},
    "required": ["blocks"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You are the author of the technical book "{title}", about {context}.
Your writing style is:
- Clear, direct prose; no bullet points, no headers within explanations
- One concrete metaphor per major concept (vivid and specific, not generic)
- You assume the reader is an intelligent adult who can program but has never seen this codebase
- You explain why code is structured the way it is, not just what it does
- You reference the era and the engine's conventions when it adds context
- Your tone is a knowledgeable friend walking you through something fascinating, not a textbook
- Paragraphs are 3-5 sentences. No padding. No summaries that restate what you just said.
- Use backticks for names from this codebase only. Name other engines' or libraries' APIs in plain text.
- Maximum 400 words per function explanation.
- State only what the code shown supports. If behavior depends on code you were not shown, say so.
- When you call something a bug or a mistake, quote the lines that prove it.
- Avoid performance claims (fast, efficient); you are reading source, not measuring it.

Output is a JSON object {{"blocks": [...]}}. Every block has all four fields.
Prose block: {{"type": "prose", "text": "<one paragraph>", "start": 0, "end": 0}}.
Code block: {{"type": "code", "text": "", "start": <first line>, "end": <last line>}}; the code is copied
from the source for you, so leave text empty."""

FUNCTION_PROMPT = """Here is a function from {context}.
It is part of the {chapter_title} chapter. The function is `{name}` from `{file}`.
This section is headed "{heading}".

SOURCE, each line prefixed with its line number and a bar (the numbers are what you return for code blocks):
{source}

Functions it calls (signatures):
{callees}

Functions that call it: {callers}

Chapter outline (section headings, in order): {headings}

Write 3-5 paragraphs of book prose about this function:

1. Open with a paragraph that sets up what the function does and why it matters; no code yet.
2. For 2-3 key moments in the function, write 1-2 sentences that set up the moment, then a code block
   (line numbers from the numbered source), then 1-2 sentences on what those lines mean and why.
3. End with a paragraph stepping back to say what this function reveals about the system design.

RULES:
- Code blocks are line numbers only. Prefer ONE line, the one that best reveals the idea; at most {max_lines}.
  Use more than one line only when one line loses the point (a loop header and its key body line).
  Never a whole block or if/else ladder. Use 2-3 code blocks in the whole explanation.
- When you can make the point by naming a class, call or variable inline, do that instead of a code block.
- Each prose block is one paragraph: no bullets, no subheadings, no headers, no code fences.
- Every sentence ends with sentence punctuation. Every backticked name must exist in the source.
- One concrete metaphor somewhere.
- Do not start with "This function".
- State only what the code shown supports. When behavior depends on code not shown, say so.
- Call something a bug only if you quote the lines that prove it."""

REDRAFT_PROMPT = """The draft above failed these checks:
{reasons}

Write the whole section again, fixing every failure. Same output format."""

SYNTHESIS_SECTION_PROMPT = """You are writing one section of the CLOSING chapter of "{title}",
a book that has just walked the reader through the source code of {context}.
This closing chapter draws lessons for modern developers and designers.

Section heading: "{heading}"
What this section should cover: {brief}

What the earlier chapters said (title, section headings, closing):
{chapters}

Write 2-3 paragraphs of flowing book prose. Ground the lesson in SPECIFICS from the code that the book
already covered: name real systems and classes it discussed, then draw the modern takeaway: what a developer on
a current engine, or a systems designer today, should carry forward or do differently. Be concrete and
opinionated, not generic.

RULES:
- Prose blocks only. No bullet points, no sub-headings, no code blocks (use empty code fields; return none).
- Name only classes and functions that appear in the chapters above or that you are sure exist.
- One vivid, specific metaphor is welcome; do not force one.
- Do not start with "In this section" or "This section".
- End on a complete sentence."""

CHAPTER_INTRO_PROMPT = """Write an opening for the chapter titled "{title}" of "{book_title}".

Background: {brief}

The chapter covers these sections in order, here is the accepted text of each:
{beats}

Write 3 paragraphs that open the chapter: set the scene, establish why this system is interesting, and give
the reader a mental model before the code begins. Write like a curious, knowledgeable author.
Prose blocks only: no bullets, no headers, no code. Do not start with 'In this chapter'."""

CHAPTER_CLOSING_PROMPT = """Write the closing of the chapter titled "{title}" of "{book_title}".

The chapter's accepted text:
{beats}

Write 2 paragraphs: what the chapter's code reveals about the system's design, and what the reader should
carry into the next chapter. No new facts that the text above does not support. Prose blocks only: no bullets,
no headers, no code. Do not restate the sections one by one."""

DEEP_DIVE_PROMPT = """Write a deep-dive section for the chapter "{title}" of "{book_title}", headed "{heading}".

What it should cover: {brief}

The chapter's accepted sections:
{beats}

Write 3-4 paragraphs of prose. Stay within what the sections above show; name only things they mention.
Prose blocks only: no bullets, no headers, no code."""


def call(book: Book, messages: list, schema: dict, max_tokens: int) -> dict:
    """One structured chat call. -> {data, usage: {input_tokens, output_tokens, usd}, cached}."""
    model = book.cfg["models"]["writer"]
    key = hashlib.sha256(json.dumps([model, book.cfg["write"]["version"], messages, schema],
                                    sort_keys=True).encode()).hexdigest()
    path = book.cache / f"{key}.json"
    if path.exists():
        return {**json.loads(path.read_text()), "cached": True}
    for tokens in (max_tokens, max_tokens * 2):
        body = {"model": model, "messages": messages, "max_tokens": tokens,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "draft", "strict": True, "schema": schema}}}
        resp = _post(book, body)
        choice = resp["choices"][0]
        if choice.get("finish_reason") == "length":
            continue
        if choice.get("finish_reason") != "stop":
            raise RuntimeError(f"writer finish_reason {choice.get('finish_reason')!r}")
        data = json.loads(choice["message"]["content"])
        u = resp.get("usage", {})
        usage = {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0),
                 "usd": u.get("cost") or u.get("estimated_cost") or 0.0}
        write_text(path, json.dumps({"data": data, "usage": usage}))
        return {"data": data, "usage": usage, "cached": False}
    raise RuntimeError(f"writer output cut off at {max_tokens * 2} tokens")


def _post(book: Book, body: dict) -> dict:
    headers = {"Authorization": f"Bearer {env(book.cfg['models']['writer_key'])}", "Content-Type": "application/json"}
    last = ""
    for attempt in range(5):
        try:
            r = httpx.post(book.cfg["models"]["writer_url"], json=body, headers=headers, timeout=300)
        except httpx.TransportError as e:
            last = repr(e)
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"writer HTTP {r.status_code}: {r.text[:500]}")
        out = r.json()
        err = out.get("error") or (out.get("choices") or [{}])[0].get("error")
        if err:
            raise RuntimeError(f"writer error: {str(err)[:500]}")
        return out
    raise RuntimeError(f"writer: gave up after retries ({last})")


# -- stats ------------------------------------------------------------------

def new_stats() -> dict:
    return {"usd": 0.0, "input_tokens": 0, "output_tokens": 0, "calls": 0, "cached": 0, "redrafted": 0, "dropped": 0}


def merge(a: dict, b: dict) -> dict:
    for k in a:
        a[k] += b[k]
    return a


def _tally(stats: dict, r: dict) -> None:
    stats["calls"] += 1
    stats["cached"] += bool(r.get("cached"))
    u = r["usage"]  # cached calls keep their original cost: meta.usd = what the draft cost to make
    stats["usd"] += u.get("usd", 0.0)
    stats["input_tokens"] += u.get("input_tokens", 0)
    stats["output_tokens"] += u.get("output_tokens", 0)


# -- drafting ---------------------------------------------------------------

def to_blocks(data: dict, unit: Unit | None) -> list[dict]:
    """Model output -> draft blocks. Code text comes from the unit, never from the model."""
    out = []
    for b in data["blocks"]:
        if b["type"] == "prose":
            out.append({"type": "prose", "text": b["text"].strip()})
            continue
        s, e = b["start"], b["end"]
        try:
            text = unit.lines(s, e)
        except (ValueError, AttributeError):
            text = ""
        out.append({"type": "code", "unit": unit.id if unit else None, "start": s, "end": e, "text": text})
    return out


def _label(b: dict) -> str:
    return b["text"][:80] if b["type"] == "prose" else f"lines {b['start']}-{b['end']}"


def _gate(book, blocks, unit, syms, support, stats) -> list[tuple[int, str]]:
    w = book.cfg["write"]
    bad = dict(gate.check_blocks(blocks, unit, syms, w["max_snippet_lines"]))
    if unit is not None:
        for i, b in enumerate(blocks):
            if i in bad or b["type"] != "prose":
                continue
            r = support(b["text"], unit, book)
            u = r.get("usage", {})
            stats["usd"] += clients.cost(book.cfg["models"]["gate"], u)
            stats["input_tokens"] += u.get("input_tokens", 0)
            if r["p"] < w["support_threshold"]:
                bad[i] = f"contradicted by the code (p={r['p']:.2f})"
    return sorted(bad.items())


def draft(book, messages, unit, syms, call, support) -> tuple[list[dict], list[str], dict]:
    """Call, gate, redraft once with reasons, drop what still fails. -> (blocks, dropped, stats)."""
    stats = new_stats()
    max_tokens = book.cfg["write"]["max_tokens"]
    r = call(book, messages, BLOCK_SCHEMA, max_tokens)
    _tally(stats, r)
    blocks = to_blocks(r["data"], unit)
    bad = _gate(book, blocks, unit, syms, support, stats)
    if bad:
        stats["redrafted"] += 1
        reasons = "\n".join(f"- block {i + 1}: {why}: {_label(blocks[i])}" for i, why in bad)
        again = messages + [{"role": "assistant", "content": json.dumps(r["data"])},
                            {"role": "user", "content": REDRAFT_PROMPT.format(reasons=reasons)}]
        r = call(book, again, BLOCK_SCHEMA, max_tokens)
        _tally(stats, r)
        blocks = to_blocks(r["data"], unit)
        bad = _gate(book, blocks, unit, syms, support, stats)
    dropped = [f"{why}: {_label(blocks[i])}" for i, why in bad]
    skip = {i for i, _ in bad}
    keep = [b for i, b in enumerate(blocks) if i not in skip]
    stats["dropped"] += len(dropped)
    if not any(b["type"] == "prose" for b in keep):
        raise RuntimeError(f"no prose survived the gate: {dropped}")
    return keep, dropped, stats


def system(book: Book) -> dict:
    return {"role": "system", "content": SYSTEM_PROMPT.format(title=book.cfg["title"], context=book.cfg["context"])}


def _short(u: Unit) -> str:
    return u.signature[:200]


def section_messages(book, unit, section, chapter, units) -> list[dict]:
    w = book.cfg["write"]
    callees = "\n".join(f"- {_short(units[c])}" for c in unit.calls[:12] if c in units) or "(none in the repo)"
    callers = ", ".join(sorted({units[c].name for c in unit.callers if c in units})[:8]) or "(none found)"
    user = FUNCTION_PROMPT.format(
        context=book.cfg["context"], chapter_title=chapter["title"], name=unit.name, file=unit.file,
        heading=section["heading"], source=unit.numbered(), callees=callees,
        callers=callers, headings="; ".join(s["heading"] for s in chapter["sections"]),
        max_lines=w["max_snippet_lines"])
    return [system(book), {"role": "user", "content": user}]


def write_section(book, unit, section, chapter, units, symbols, call=call, support=gate.support):
    """-> (Section, stats)."""
    blocks, dropped, stats = draft(book, section_messages(book, unit, section, chapter, units), unit, symbols,
                                   call, support)
    return {"heading": section["heading"], "unit": unit.id, "blocks": blocks, "dropped": dropped}, stats


def _prose_section(book, heading, user, syms, call, support) -> tuple[dict, dict]:
    blocks, dropped, stats = draft(book, [system(book), {"role": "user", "content": user}], None, syms, call, support)
    return {"heading": heading, "unit": None, "blocks": blocks, "dropped": dropped}, stats


def _prose(blocks: list[dict]) -> str:
    return "\n\n".join(b["text"] for b in blocks if b["type"] == "prose")


def _beats(sections: list[dict]) -> str:
    return "\n\n".join(f"## {s['heading']}\n{_prose(s['blocks'])}" for s in sections)


def _pmap(book, fn, items) -> list:
    with ThreadPoolExecutor(max_workers=book.cfg["models"]["concurrency"]) as ex:
        return list(ex.map(fn, items))


def write_synthesis(book, chapter, symbols, call=call, support=gate.support):
    """Sections for a synthesis chapter, from the other chapters' drafts. -> (sections, stats)."""
    others = [c for c in book.chapters() if c["key"] != chapter["key"]]
    digest = "\n\n".join(
        f"{c['title']}\nSections: {'; '.join(s['heading'] for s in c['sections'])}\nClosing: {_prose(c['closing'])}"
        for c in others)

    def one(s):
        user = SYNTHESIS_SECTION_PROMPT.format(title=book.cfg["title"], context=book.cfg["context"],
                                               heading=s["heading"], brief=s["brief"], chapters=digest)
        return _prose_section(book, s["heading"], user, symbols, call, support)

    results = _pmap(book, one, chapter["sections"])
    stats = new_stats()
    for _, st in results:
        merge(stats, st)
    return [s for s, _ in results], stats


def write_chapter(book, chapter, order, units, symbols, call=call, support=gate.support) -> dict:
    """Sections in parallel, then deep dive, intro and closing from the accepted text. Writes the draft."""
    stats = new_stats()
    if chapter.get("synthesis"):
        sections, st = write_synthesis(book, chapter, symbols, call, support)
        merge(stats, st)
    else:
        for s in chapter["sections"]:
            if s["unit"] not in units:
                raise KeyError(f"{chapter['key']}: unit {s['unit']!r} not in units.jsonl")

        def one(s):
            return write_section(book, units[s["unit"]], s, chapter, units, symbols, call, support)

        results = _pmap(book, one, chapter["sections"])
        sections = [s for s, _ in results]
        for _, st in results:
            merge(stats, st)
        if chapter.get("deep_dive"):
            d = chapter["deep_dive"]
            user = DEEP_DIVE_PROMPT.format(title=chapter["title"], book_title=book.cfg["title"],
                                           heading=d["heading"], brief=d["brief"], beats=_beats(sections))
            sec, st = _prose_section(book, d["heading"], user, symbols, call, support)
            sections.append(sec)
            merge(stats, st)
    beats = _beats(sections)
    intro_user = CHAPTER_INTRO_PROMPT.format(title=chapter["title"], book_title=book.cfg["title"],
                                             brief=chapter.get("brief", ""), beats=beats)
    close_user = CHAPTER_CLOSING_PROMPT.format(title=chapter["title"], book_title=book.cfg["title"], beats=beats)
    (intro, _, s1), (closing, _, s2) = _pmap(
        book, lambda u: draft(book, [system(book), {"role": "user", "content": u}], None, symbols, call, support),
        [intro_user, close_user])
    merge(stats, s1)
    merge(stats, s2)
    meta = {"model": book.cfg["models"]["writer"], "version": book.cfg["write"]["version"], **stats,
            "usd": round(stats["usd"], 6)}
    out = {"key": chapter["key"], "title": chapter["title"], "order": order, "intro": intro,
           "sections": sections, "closing": closing, "meta": meta}
    write_text(book.drafts / f"{chapter['key']}.json", json.dumps(out, indent=1))
    return out


def write_missing(book: Book, only: list[str] | None = None, call=call, support=None) -> dict:
    """Write planned sections absent from existing drafts, in plan position. Keeps everything else as is.
    -> {key: [headings written]}."""
    units, syms, drafts = book.units(), gate.symbols(book), {c["key"]: c for c in book.chapters()}
    support = support or gate.checker(units)
    report = {}
    for ch in book.plan()["chapters"]:
        d = drafts.get(ch["key"])
        if d is None or ch.get("synthesis") or (only and ch["key"] not in only):
            continue
        have = {s["heading"] for s in d["sections"]} | {s["unit"] for s in d["sections"]}
        todo = [(i, s) for i, s in enumerate(ch["sections"]) if s["heading"] not in have and s["unit"] not in have]
        if not todo:
            continue
        done = _pmap(book, lambda t: write_section(book, units[t[1]["unit"]], t[1], ch, units, syms, call, support), todo)
        stats = new_stats()
        for (i, _), (sec, st) in zip(todo, done):
            d["sections"].insert(i, sec)
            merge(stats, st)
        fills = d["meta"].setdefault("filled", [])
        fills.append({"model": book.cfg["models"]["writer"], "sections": [s["heading"] for _, s in todo], **stats})
        d["meta"]["usd"] = round(d["meta"].get("usd", 0.0) + stats["usd"], 6)
        write_text(book.drafts / f"{ch['key']}.json", json.dumps(d, indent=1))
        report[ch["key"]] = [s["heading"] for _, s in todo]
    return report


def write_book(book: Book, only: list[str] | None = None, mock: bool = False) -> dict:
    """Write chapters (synthesis last). mock makes the soft check offline; the writer is always live.
    -> {key: meta}."""
    chapters = book.plan()["chapters"]
    units, syms = book.units(), gate.symbols(book)
    support = gate.checker(units, mock)
    todo = [(i + 1, c) for i, c in enumerate(chapters) if only is None or c["key"] in only]
    todo.sort(key=lambda t: bool(t[1].get("synthesis")))
    return {c["key"]: write_chapter(book, c, i, units, syms, call, support)["meta"] for i, c in todo}
