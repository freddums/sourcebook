"""Chapter pictures. Diagrams are drawn from the source, with no model. ASCII art is drawn by the writer model
from the chapter's own text, then checked; art that fails twice is left out."""
import json
import re
import textwrap
from collections import defaultdict
from html import escape

from . import assets, write
from .model import Book, Unit, write_text

# ---------------------------------------------------------------- diagram

MAX_VALUES, MIN_LINKS = 8, 3
_NOISE = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)
_MEMBER = re.compile(r"(?<![\w.>:])(?:this->)?(m_\w+|g_\w+|[A-Za-z]\w*_)(?!\w)")
_FIELD = re.compile(r"(?<![\w.>:])([A-Za-z]\w*)(?:\.|->)([A-Za-z]\w*)")
_TAIL = re.compile(r"(?:\.\w+|\[[^\[\]]*\])*\s*")
_ASSIGN = re.compile(r"(?:[-+*/%|&^]|<<|>>)?=(?!=)|\+\+|--")


def _declared(name: str, code: str) -> bool:
    """Is name a parameter or local of this function?"""
    for m in re.finditer(rf"([\w>\]]|[\w>]\s*[*&]+)\s*\b{re.escape(name)}\b\s*(?=[=;,)\[({{:])", code):
        word = re.search(r"\w+$", code[:m.start() + 1])
        if code[m.start()].isalnum() and word and word[0] in ("return", "else", "case", "sizeof", "delete", "throw"):
            continue
        return True
    return False


def uses(u: Unit, shared: set[str]) -> dict[tuple, bool]:
    """(scope, name) -> changed here? Members are scoped to the class; `shared` names global structs."""
    code, out = _NOISE.sub(" ", u.source), {}

    def add(key, m):
        end = _TAIL.match(code, m.end()).end()
        if code[end:end + 1] == "(":
            return
        changed = bool(_ASSIGN.match(code, end)) or code[:m.start()].rstrip().endswith(("++", "--"))
        out[key] = out.get(key, False) or changed

    for m in _MEMBER.finditer(code):
        n = m[1]
        if n.startswith("g_"):
            add(("", n), m)
        elif u.cls:
            add((u.cls, n), m)
    for m in _FIELD.finditer(code):
        if m[1] in shared:
            add(("", f"{m[1]}.{m[2]}"), m)
    return out


def links(chapter: dict, units: dict[str, Unit]) -> tuple[list, list, list]:
    """-> (sections [(heading, unit)], values [(name, {section index: changed})], calls [(from, to)])."""
    secs, seen = [], set()
    for s in chapter["sections"]:
        if s.get("unit") in units and s["unit"] not in seen:
            seen.add(s["unit"])
            secs.append((s["heading"], units[s["unit"]]))
    codes = [_NOISE.sub(" ", u.source) for _, u in secs]
    bases = [{m[1] for m in _FIELD.finditer(c)} for c in codes]
    shared = {b for b in set().union(*bases) if sum(b in x for x in bases) > 1
              and not b.startswith(("m_", "g_")) and not b.endswith("_") and b != "this"
              and not any(_declared(b, c) for c in codes)}
    by = defaultdict(dict)
    for i, (_, u) in enumerate(secs):
        for key, changed in uses(u, shared).items():
            by[key][i] = changed
    values = sorted(((k[1], v) for k, v in by.items() if len(v) > 1 and any(v.values())),
                    key=lambda kv: (-len(kv[1]), kv[0]))[:MAX_VALUES]
    values.sort(key=lambda kv: sum(kv[1]) / len(kv[1]))
    at = {u.id: i for i, (_, u) in enumerate(secs)}
    calls = [(i, at[t]) for i, (_, u) in enumerate(secs) for t in dict.fromkeys(u.calls) if t in at and at[t] != i]
    return secs, values, calls


def describe(secs, values, calls) -> str:
    """The diagram in words, for alt text."""
    out = []
    for i, (_, u) in enumerate(secs):
        parts = [("calls ", [secs[b][1].name for a, b in calls if a == i]),
                 ("changes ", [n for n, v in values if v.get(i)]),
                 ("uses ", [n for n, v in values if i in v and not v[i]])]
        said = "; ".join(p + ", ".join(x) for p, x in parts if x)
        if said:
            out.append(f"{u.name} {said}.")
    return " ".join(out)


def _fit(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n - 1] + "\u2026"


def colors(theme: str | None) -> dict:
    """Palette for a theme; None gives the web page's css variables, which follow its light/dark switch."""
    if theme is None:
        return {k: f"var(--{v})" for k, v in dict(paper="paper", ink="ink", soft="ink-soft", line="accent", box="code-bg",
                                                  edge="code-bd", warm="warm").items()}
    t = assets.THEMES[theme]
    return dict(paper=t["paper"], ink=t["ink"], soft=t["ink_soft"], line=t["blue"], box=t["code_bg"], edge=t["code_bd"],
                warm=assets.WARM[theme])


def diagram(chapter: dict, units: dict[str, Unit], theme: str | None = "light") -> tuple[str, str] | None:
    """-> (svg, description), or None when the chapter's functions have too few links to be worth a picture."""
    secs, values, calls = links(chapter, units)
    if len(values) + len(calls) < MIN_LINKS:
        return None
    c, left = colors(theme), 64 if calls else 8
    right, wide = left + 300, 690 if values else 390
    rows = max(len(secs), len(values) * 0.75)
    top, bottom = 34 if values else 10, 10 + 66 * rows + (34 if values else 10)
    fy = [top + (i + .5) * 66 * rows / len(secs) for i in range(len(secs))]
    vy = [top + (j + .5) * 66 * rows / len(values) for j in range(len(values))]
    height = round(bottom + 40)
    pid = write_id(chapter["key"])
    text = describe(secs, values, calls)

    def marker(name, color):
        return (f'<marker id="{pid}{name}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" '
                f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="{color}"/></marker>')

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide} {height}" width="{wide}" height="{height}" '
         f'font-family="sans-serif" role="img" aria-label="{escape(text)}">',
         f'<defs>{marker("w", c["warm"])}{marker("c", c["line"])}</defs>',
         f'<rect width="{wide}" height="{height}" fill="{c["paper"]}"/>']
    if values:
        o.append(f'<text x="{left}" y="20" font-size="14" fill="{c["soft"]}">Functions</text>'
                 f'<text x="480" y="20" font-size="14" fill="{c["soft"]}">Values they share</text>')
    for j, (_, v) in enumerate(values):
        for i, changed in v.items():
            path = f'M{right} {fy[i]:.0f}C{right + 60} {fy[i]:.0f} 415 {vy[j]:.0f} 477 {vy[j]:.0f}'
            o.append(f'<path d="{path}" fill="none" ' + (
                f'stroke="{c["warm"]}" stroke-width="2" marker-end="url(#{pid}w)"/>' if changed else
                f'stroke="{c["soft"]}" stroke-width="1.3" stroke-dasharray="5 4"/>'))
    for a, b in calls:
        s = 1 if b > a else -1
        reach = left - 14 - min(46, 16 * abs(b - a))
        o.append(f'<path d="M{left} {fy[a] + 9 * s:.0f}C{reach} {fy[a] + 9 * s:.0f} {reach} {fy[b] - 9 * s:.0f} '
                 f'{left - 3} {fy[b] - 9 * s:.0f}" fill="none" stroke="{c["line"]}" stroke-width="2" marker-end="url(#{pid}c)"/>')
    for i, (h, u) in enumerate(secs):
        name = u.name if len(u.name) <= 34 else u.name.split("::")[-1]
        o.append(f'<rect x="{left}" y="{fy[i] - 24:.0f}" width="300" height="48" rx="6" fill="{c["box"]}" stroke="{c["edge"]}"/>'
                 f'<text x="{left + 12}" y="{fy[i] - 4:.0f}" font-size="15" font-weight="bold" fill="{c["ink"]}">{escape(_fit(h, 34))}</text>'
                 f'<text x="{left + 12}" y="{fy[i] + 15:.0f}" font-size="13" font-family="monospace" fill="{c["soft"]}">{escape(_fit(name, 34))}</text>')
    for j, (n, _) in enumerate(values):
        size = max(10, min(13, 180 / (.61 * len(n))))
        o.append(f'<rect x="480" y="{vy[j] - 16:.0f}" width="202" height="32" rx="16" fill="{c["paper"]}" stroke="{c["warm"]}"/>'
                 f'<text x="581" y="{vy[j] + 5:.0f}" text-anchor="middle" font-size="{size:.1f}" font-family="monospace" fill="{c["ink"]}">'
                 f'{escape(_fit(n, 29))}</text>')
    x, y = 8, height - 14
    for on, label, color, dash, end in (
            (calls, "calls", c["line"], "", "c"), (values, "changes", c["warm"], "", "w"),
            (any(not all(v.values()) for _, v in values), "uses", c["soft"], ' stroke-dasharray="5 4"', "")):
        if on:
            o.append(f'<path d="M{x} {y}H{x + 36}" stroke="{color}" stroke-width="2"{dash}'
                     + (f' marker-end="url(#{pid}{end})"' if end else "") + '/>'
                     f'<text x="{x + 44}" y="{y + 5}" font-size="14" fill="{c["ink"]}">{label}</text>')
            x += 130
    return "".join(o) + "</svg>", text


def write_id(key: str) -> str:
    return "fig-" + re.sub(r"[^a-z0-9]+", "-", key.lower())


DIAGRAM_CAPTION = "How this chapter's functions connect. Drawn from the source: direct calls and uses only."

# ---------------------------------------------------------------- ascii art

WIDTH, LINES = 56, (4, 16)
ART_SCHEMA = {"type": "object", "properties": {
    "subject": {"type": "string"}, "lines": {"type": "array", "items": {"type": "string"}}, "caption": {"type": "string"}},
    "required": ["subject", "lines", "caption"], "additionalProperties": False}

ART_PROMPT = '''Draw the ASCII art that opens a chapter of "{book}", a book about {context}.

Chapter: {title}
What the chapter says:
{text}

First choose ONE concrete thing or moment this chapter actually describes, something a reader would recognise after
reading it. Draw the thing itself, never a metaphor or comparison the text makes. A reader should understand the picture
in a few seconds without knowing the code.

Rules:
- lines: the drawing, 6 to 14 lines, each at most 56 characters. Printable ASCII only, spaces for alignment, no tabs.
- It is a picture first. At most 3 short labels, and only if they help. A label that is a code name must appear in the
  chapter text exactly. No invented names, numbers or features.
- Simple and well aligned beats detailed and crooked. Prefer straight lines, boxes, repeated small figures and clear
  silhouettes. Check every line's column positions.
- caption: one plain sentence, at most 20 words, saying what the picture shows. Only facts from the chapter text.'''


def chapter_text(chapter: dict) -> str:
    def prose(blocks):
        return " ".join(b["text"].strip() for b in blocks if b["type"] == "prose")
    return "\n\n".join([prose(chapter["intro"])] + [f"[{s['heading']}] {prose(s['blocks'])}" for s in chapter["sections"]])


def clean_art(data: dict, text: str) -> tuple[dict, list[str]]:
    """-> (art, problems)."""
    lines = textwrap.dedent("\n".join(x.rstrip() for x in data["lines"])).strip("\n").split("\n")
    art = {"subject": " ".join(data["subject"].split()), "lines": lines, "caption": " ".join(data["caption"].split())}
    drawn, bad = "\n".join(lines), []
    if not LINES[0] <= len(lines) <= LINES[1]:
        bad.append(f"the drawing has {len(lines)} lines; use 6 to 14")
    if max(map(len, lines)) > WIDTH:
        bad.append(f"a line is {max(map(len, lines))} characters wide; the limit is {WIDTH}")
    if not re.fullmatch(r"[\x20-\x7e\n]*", drawn):
        bad.append("only printable ASCII is allowed in lines")
    if not art["caption"] or len(art["caption"].split()) > 28:
        bad.append("caption must be one sentence of at most 20 words")
    said = drawn + " " + art["caption"]
    known = set(re.findall(r"\w+", text))
    names = {w for w in re.findall(r"[A-Za-z_]\w{2,}", said) if re.search(r"[a-z][A-Z]|[A-Za-z]_[A-Za-z]", w)}
    names |= set(re.findall(r"(?<![\w.])\d+(?![\w.])", said))
    if unknown := sorted(names - known):
        bad.append("not in the chapter text: " + ", ".join(unknown))
    return art, bad


def draw(book: Book, chapter: dict, avoid: str | None = None, call=write.call) -> tuple[dict | None, float]:
    """-> (art, usd). One redraw with the reasons, then None."""
    text = chapter_text(chapter)
    ask = ART_PROMPT.format(book=book.cfg["title"], context=book.cfg["context"], title=chapter["title"], text=text)
    if avoid:
        ask += f"\n\nPick a different subject from this earlier drawing: {avoid}"
    messages, usd = [{"role": "user", "content": ask}], 0.0
    for _ in range(2):
        r = call(book, messages, ART_SCHEMA, book.cfg["write"]["max_tokens"])
        usd += 0 if r["cached"] else r["usage"]["usd"]
        art, bad = clean_art(r["data"], text)
        if not bad:
            return art, usd
        messages = messages + [{"role": "assistant", "content": json.dumps(r["data"])},
                               {"role": "user", "content": "Redraw it. Problems: " + "; ".join(bad)}]
    return None, usd


def draw_book(book: Book, only=None, force: bool = False, call=write.call) -> dict[str, str]:
    """Add art to drafts that have none. -> {chapter key: caption or failure}."""
    todo = [c for c in book.chapters() if (not only or c["key"] in only) and (force or not c.get("art"))]

    def one(c):
        art, usd = draw(book, c, (c.get("art") or {}).get("subject"), call)
        if art:
            path = book.drafts / f"{c['key']}.json"
            d = json.loads(path.read_text())
            d["art"] = art
            d["meta"]["usd"] = round(d["meta"].get("usd", 0.0) + usd, 6)
            write_text(path, json.dumps(d, indent=1))
        return c["key"], art["caption"] if art else "no usable drawing"
    return dict(write._pmap(book, one, todo))
