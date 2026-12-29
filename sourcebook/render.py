"""Drafts -> epub (light, dark), one-file html, obsidian notes. No model calls."""
import hashlib
import html as htmllib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import assets, figures
from .model import write_text

MANIFEST = ".sourcebook-manifest.json"
# Literal prose: no raw html/tex, no math, no yaml blocks, no citations.
PANDOC_FROM = "markdown-raw_html-raw_tex-yaml_metadata_block-tex_math_dollars-citations-implicit_figures"
ILLEGAL = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')


# ---------------------------------------------------------------- markdown

def esc(text: str) -> str:
    """Backslash-escape pandoc markdown punctuation (titles, headings, names)."""
    return re.sub(r"([\\`*_\[\]<>&#$^~|{}@])", r"\\\1", text)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def book_slug(book) -> str:
    words = re.findall(r"[A-Za-z0-9]+", book.cfg["title"])
    return "".join(w[:1].upper() + w[1:] for w in words) or book.key


def chapter_id(chapter: dict) -> str:
    return "ch-" + slug(chapter["key"])


def section_ids(chapter: dict) -> list[str]:
    """Explicit heading ids, unique within the chapter and prefixed by its key."""
    seen, out = set(), []
    for s in chapter["sections"]:
        base = f"{slug(chapter['key'])}-{slug(s['heading'])}"
        i, sid = 1, base
        while sid in seen:
            i += 1
            sid = f"{base}-{i}"
        seen.add(sid)
        out.append(sid)
    return out


def fence(code: str) -> str:
    """Backtick fence longer than any backtick run in the code."""
    longest = max((len(m) for m in re.findall(r"`+", code)), default=0)
    return "`" * max(3, longest + 1)


def dedent(code: str) -> str:
    return textwrap.dedent(code.replace("\t", "    ")).strip("\n")


def _caption(block: dict, units: dict | None) -> str:
    u = (units or {}).get(block.get("unit"))
    if u is None or block.get("start") is None:
        return ""
    return re.sub(r'["\\]', "", f"{u.file}:{block['start']}")


def _blocks(blocks: list[dict], units, captions: bool) -> list[str]:
    out = []
    for b in blocks:
        if b["type"] == "prose":
            out.append(b["text"].strip())
            continue
        code = dedent(b["text"])
        f = fence(code)
        text = f"{f}\n{code}\n{f}"
        cap = _caption(b, units) if captions else ""
        if cap:
            text = f'::: {{.codeblock data-src="{cap}"}}\n{text}\n:::'
        out.append(text)
    return out


def show(book, what: str) -> bool:
    return (book.cfg.get("figures") or {}).get(what, True)


def _art(chapter: dict) -> list[str]:
    a = chapter.get("art")
    if not a:
        return []
    drawing = "\n".join(a["lines"])
    f = fence(drawing)
    label = re.sub(r'["\\]', "", a["caption"])
    return [f'::: {{.art role="img" aria-label="{label}"}}\n{f}\n{drawing}\n{f}\n\n{esc(a["caption"])}\n:::']


def to_markdown(chapter: dict, units: dict | None = None, captions: bool = False,
                image: tuple[str, str] | None = None) -> str:
    """One chapter as pandoc markdown. captions wraps code in a div carrying file:start (html only).
    image is the diagram: (path, description)."""
    parts = [f"# {esc(chapter['title'])} {{#{chapter_id(chapter)}}}", "---"]
    parts += _art(chapter)
    parts += _blocks(chapter["intro"], units, captions)
    if image:
        parts.append(f"::: {{.diagram}}\n![{esc(image[1])}]({image[0]})\n\n{esc(figures.DIAGRAM_CAPTION)}\n:::")
    for sec, sid in zip(chapter["sections"], section_ids(chapter)):
        parts.append(f"## {esc(sec['heading'])} {{#{sid}}}")
        u = (units or {}).get(sec.get("unit"))
        if u is not None:
            parts.append(f"[{esc(u.name)}]{{.sub}}")
        parts += _blocks(sec["blocks"], units, captions)
    if chapter["closing"]:
        parts.append("---")
        parts += _blocks(chapter["closing"], units, captions)
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------- pandoc

def pandoc(args: list[str], text: str | None = None) -> str:
    exe = shutil.which("pandoc")
    if not exe:
        raise RuntimeError("pandoc not found on PATH")
    r = subprocess.run([exe, *args], input=text, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"pandoc failed ({r.returncode}): {r.stderr.strip()}")
    return r.stdout


@lru_cache
def _no_highlight() -> str:
    """pandoc 3.8 renamed the flag."""
    v = subprocess.run(["pandoc", "--version"], capture_output=True, text=True).stdout.split()[1]
    return "--syntax-highlighting=none" if tuple(map(int, v.split(".")[:2])) >= (3, 8) else "--no-highlight"


def _back_page(cfg: dict) -> list[str]:
    """Colophon and tool credit, whichever are set."""
    return [t.strip() for t in (cfg.get("colophon"), cfg.get("credit")) if t and t.strip()]


def _meta(cfg: dict) -> dict:
    meta = {"title": esc(cfg["title"]), "author": esc(cfg.get("author", "")),
            "lang": cfg.get("lang", "en"), "date": date.today().isoformat()}
    if cfg.get("subtitle"):
        meta["subtitle"] = esc(cfg["subtitle"])
    return meta


def _chapters(book) -> list[dict]:
    """Drafts, without art when it is switched off."""
    return book.chapters() if show(book, "art") else [{**c, "art": None} for c in book.chapters()]


def epub(book, theme: str = "light") -> Path:
    """out/<Slug>.epub (light) or out/<Slug>_dark.epub. Chapters-only ToC, no highlighting."""
    cfg = book.cfg
    out = book.out / (book_slug(book) + ("" if theme == "light" else f"_{theme}") + ".epub")
    colophon = "# Colophon {.unnumbered .unlisted}\n\n" + "\n\n".join(map(esc, _back_page(cfg))) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        tmp, parts = Path(tmp), []
        for c in _chapters(book):
            fig = figures.diagram(c, book.units(), theme) if show(book, "diagrams") else None
            if fig:
                name = f"{figures.write_id(c['key'])}.svg"
                (tmp / name).write_text(fig[0], encoding="utf-8")
            parts.append(to_markdown(c, image=(name, fig[1]) if fig else None))
        md = "\n\n".join(parts + [colophon])
        (tmp / "cover.svg").write_text(assets.cover_svg(book.cfg), encoding="utf-8")
        (tmp / "book.css").write_text(assets.build_css(theme), encoding="utf-8")
        (tmp / "meta.json").write_text(json.dumps(_meta(cfg)), encoding="utf-8")
        (tmp / "book.md").write_text(md, encoding="utf-8")
        pandoc(["-f", PANDOC_FROM, "-t", "epub3", "-o", str(tmp / "book.epub"),
                "--metadata-file", str(tmp / "meta.json"), "--css", str(tmp / "book.css"),
                "--epub-cover-image", str(tmp / "cover.svg"), "--toc", "--toc-depth=1",
                "--resource-path", str(tmp), _no_highlight(), str(tmp / "book.md")])
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(tmp / "book.epub", out)
    return out


# ---------------------------------------------------------------- html

_CODEBLOCK = re.compile(r'<div class="codeblock" data-src="([^"]*)">\s*(<pre.*?</pre>)\s*</div>', re.S)

_SCRIPT = """\
(function () {
  var root = document.documentElement, btn = document.getElementById("sb-theme");
  function cur() {
    return root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  }
  btn.addEventListener("click", function () {
    var t = cur() === "dark" ? "light" : "dark";
    root.dataset.theme = t;
    try { localStorage.setItem("sb-theme", t); } catch (e) {}
  });
  var d = document.getElementById("sb-toc"), mq = matchMedia("(min-width: 62rem)");
  function sync() { d.open = mq.matches; }
  sync();
  mq.addEventListener("change", sync);
})();
"""

_HEAD_SCRIPT = ('try { var t = localStorage.getItem("sb-theme"); '
                'if (t === "dark" || t === "light") document.documentElement.dataset.theme = t; } catch (e) {}')


def _toc(chapters: list[dict]) -> str:
    items = []
    for c in chapters:
        secs = "".join(f'<li><a href="#{sid}">{htmllib.escape(s["heading"])}</a></li>'
                       for s, sid in zip(c["sections"], section_ids(c)))
        items.append(f'<li><a href="#{chapter_id(c)}">{htmllib.escape(c["title"])}</a>'
                     f'{"<ul>" + secs + "</ul>" if secs else ""}</li>')
    return "<ol>" + "".join(items) + "</ol>"


def _article(chapter: dict, units: dict, diagrams: bool = True) -> str:
    fig = figures.diagram(chapter, units, None) if diagrams else None
    frag = pandoc(["-f", PANDOC_FROM, "-t", "html5", _no_highlight(), "--wrap=none"],
                  to_markdown(chapter, units, captions=True, image=("diagram.svg", "diagram") if fig else None))
    if fig:
        frag = re.sub(r'<p><img src="diagram\.svg"[^>]*></p>', lambda _: fig[0], frag, count=1)
    frag = _CODEBLOCK.sub(lambda m: f'<figure class="code"><figcaption>{m[1]}</figcaption>{m[2]}</figure>', frag)
    return f'<article class="chapter">\n{frag}</article>'


def html(book) -> Path:
    """out/<Slug>.html: one file, inline css and js, no external requests."""
    cfg, units, chapters = book.cfg, book.units(), _chapters(book)
    e = htmllib.escape
    sub = f'<p>{e(cfg["subtitle"])}</p>' if cfg.get("subtitle") else ""
    colophon = "".join(f"<p><em>{e(t)}</em></p>" for t in _back_page(cfg))
    colophon = f"<footer><hr>{colophon}</footer>" if colophon else ""
    page = f"""<!DOCTYPE html>
<html lang="{e(cfg.get("lang", "en"))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(cfg["title"])}</title>
<script>{_HEAD_SCRIPT}</script>
<style>
{assets.html_css()}</style>
</head>
<body>
<nav class="toc" aria-label="Contents"><details id="sb-toc"><summary>Contents</summary>{_toc(chapters)}</details></nav>
<div class="bar"><button id="sb-theme" type="button">Light / dark</button></div>
<main>
<header class="book"><h1>{e(cfg["title"])}</h1>{sub}</header>
{chr(10).join(_article(c, units, show(book, "diagrams")) for c in chapters)}
{colophon}
</main>
<script>
{_SCRIPT}</script>
</body>
</html>
"""
    out = book.out / (book_slug(book) + ".html")
    write_text(out, page)
    return out


# ---------------------------------------------------------------- obsidian

def fname(text: str, limit: int = 80) -> str:
    """Safe note name: '::' -> '.', drop characters illegal in Obsidian links and macOS names."""
    text = ILLEGAL.sub("", text.replace("::", "."))
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:limit].strip(" .") or "untitled"


class Names:
    """Unique note names per folder, case-insensitive."""

    def __init__(self):
        self.used = set()

    def take(self, folder: str, stem: str) -> str:
        n, cand = 1, stem
        while (folder, cand.lower()) in self.used:
            n += 1
            cand = f"{stem} {n}"
        self.used.add((folder, cand.lower()))
        return cand


def _fm(kv: dict) -> str:
    rows = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in kv.items() if v is not None]
    return "\n".join(["---", *rows, "---", ""])


def _answer(a):
    """Label value: the chosen option or score; plain values pass through."""
    if isinstance(a, dict):
        return a.get("choice", a.get("score"))
    return a


def _code(text: str) -> str:
    f = fence(text)
    return f"{f}cpp\n{text.rstrip(chr(10))}\n{f}"


def _obsidian_files(book) -> dict[str, str]:
    """relative path -> text for the whole title folder."""
    cfg, units, labels, chapters = book.cfg, book.units(), book.labels(), _chapters(book)
    title = fname(cfg["title"])
    names = Names()
    names.take("", title)

    def link(folder: str, stem: str, alias: str) -> str:
        alias = re.sub(r"[|\[\]\n]", "", alias)
        return f"[[{title}/{folder}/{stem}|{alias}]]" if folder else f"[[{title}/{stem}|{alias}]]"

    # featured functions in book order, and where they appear
    where: dict[str, list[tuple[int, str]]] = {}
    for ci, c in enumerate(chapters):
        for s in c["sections"]:
            if s.get("unit") in units:
                where.setdefault(s["unit"], []).append((ci, s["heading"]))
    chap_stem = [names.take("Chapters", f"{ci + 1:02d} {fname(c['title'])}") for ci, c in enumerate(chapters)]
    fn_stem = {uid: names.take("Functions", fname(units[uid].name)) for uid in where}
    classes = list(dict.fromkeys(units[uid].cls for uid in where if units[uid].cls))
    cls_stem = {c: names.take("Classes", fname(c)) for c in classes}

    def fn_link(uid): return link("Functions", fn_stem[uid], units[uid].name)
    def cls_link(c): return link("Classes", cls_stem[c], c)

    def code_ref(uid: str) -> str:
        if uid in fn_stem:
            return fn_link(uid)
        return f"`{units[uid].name if uid in units else uid}`"

    by_name: dict[str, str] = {}
    for uid in where:
        by_name.setdefault(units[uid].name, fn_link(uid))
    for c in classes:
        by_name.setdefault(c, cls_link(c))

    def linkify(text: str, seen: set) -> str:
        def sub(m):
            code = m[1].strip()
            key = code[:-2] if code.endswith("()") else code
            if key in by_name and key not in seen:
                seen.add(key)
                return re.sub(r"\|[^\]]*\]\]$", f"|{code}]]", by_name[key])
            return m[0]
        return re.sub(r"(?<!`)`([^`\n]+)`(?!`)", sub, text)

    def body(blocks, seen):
        out = []
        for b in blocks:
            out.append(linkify(b["text"].strip(), seen) if b["type"] == "prose" else _code(dedent(b["text"])))
        return out

    files: dict[str, str] = {}
    index_link = link("", title, "Contents")

    for ci, c in enumerate(chapters):
        parts = [_fm({"type": "chapter", "title": c["title"], "order": ci + 1}), f"# {c['title']}", ""]
        body_parts = body(c["intro"], set())
        if a := c.get("art"):
            f = fence("\n".join(a["lines"]))
            body_parts[:0] = ["\n".join([f + "text", *a["lines"], f]), f"*{a['caption']}*"]
        fig = figures.diagram(c, units) if show(book, "diagrams") else None
        if fig:
            image = f"Images/{chap_stem[ci]}.svg"
            files[image] = fig[0] + "\n"
            body_parts += [f"![[{title}/{image}]]", f"*{figures.DIAGRAM_CAPTION}*"]
        for s in c["sections"]:
            body_parts.append(f"## {s['heading']}")
            if s.get("unit") in fn_stem:
                body_parts.append("Function: " + fn_link(s["unit"]))
            body_parts += body(s["blocks"], set())
        if c["closing"]:
            body_parts += ["---"] + body(c["closing"], set())
        nav = []
        if ci > 0:
            nav.append("Previous: " + link("Chapters", chap_stem[ci - 1], chapters[ci - 1]["title"]))
        nav.append(index_link)
        if ci + 1 < len(chapters):
            nav.append("Next: " + link("Chapters", chap_stem[ci + 1], chapters[ci + 1]["title"]))
        body_parts += ["---", " | ".join(nav)]
        files[f"Chapters/{chap_stem[ci]}.md"] = "\n".join(parts) + "\n" + "\n\n".join(body_parts) + "\n"

    for uid, stem in fn_stem.items():
        u = units[uid]
        ans = (labels.get(uid) or {}).get("answers") or {}
        meta = {"type": "function", "file": u.file, "lines": f"{u.start}-{u.end}", "class": u.cls}
        meta.update({k: _answer(ans.get(k)) for k in ("subsystem", "role", "teach")})
        fm = _fm(meta)
        lines = [fm, f"# {u.name}", "", f"`{u.file}` lines {u.start}-{u.end}"]
        if u.cls:
            lines.append(f"Class: {cls_link(u.cls)}")
        lines += ["", "## In the book"]
        lines += [f"- {link('Chapters', chap_stem[ci], chapters[ci]['title'])}: {h}" for ci, h in where[uid]]
        lines += ["", "## Calls"] + ([f"- {code_ref(x)}" for x in dict.fromkeys(u.calls)] or ["None"])
        lines += ["", "## Called by"] + ([f"- {code_ref(x)}" for x in u.callers] or ["None"])
        lines += ["", "## Source", _code(u.source)]
        files[f"Functions/{stem}.md"] = "\n".join(lines) + "\n"

    for cname, stem in cls_stem.items():
        feat = [uid for uid in where if units[uid].cls == cname]
        others = sorted((u for uid, u in units.items() if u.cls == cname and uid not in where),
                        key=lambda u: (u.file, u.start))
        lines = [_fm({"type": "class", "name": cname}), f"# {cname}", "", "## Featured in the book"]
        lines += [f"- {fn_link(uid)}" for uid in feat]
        if others:
            lines += ["", "## Other functions"] + [f"- `{u.name}`" for u in others]
        files[f"Classes/{stem}.md"] = "\n".join(lines) + "\n"

    idx = [_fm({"type": "book", "title": cfg["title"], "author": cfg.get("author")}), f"# {cfg['title']}", ""]
    if cfg.get("subtitle"):
        idx += [cfg["subtitle"], ""]
    idx += ["## Chapters"] + [f"- {link('Chapters', chap_stem[i], c['title'])}" for i, c in enumerate(chapters)]
    idx += ["", "## Functions"] + [f"- {fn_link(u)}" for u in fn_stem]
    idx += ["", "## Classes"] + [f"- {cls_link(c)}" for c in cls_stem]
    idx += [x for t in _back_page(cfg) for x in ("", f"*{t}*")]
    files[f"{title}.md"] = "\n".join(idx) + "\n"
    return files


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_tree(folder: Path, files: dict[str, str]) -> list[str]:
    """Write files under folder, tracked by a manifest. Returns relative paths left alone.

    Only files listed in the previous manifest and unchanged since are replaced or deleted.
    Edited or untracked files are kept, never overwritten."""
    mpath = folder / MANIFEST
    old: dict[str, str] = {}
    if folder.exists():
        if mpath.exists():
            old = json.loads(mpath.read_text())["files"]
        elif any(folder.iterdir()):
            raise ValueError(f"{folder} exists without {MANIFEST}; refusing to write into it")
    root = folder.resolve()

    def safe(rel: str) -> Path | None:
        p = (folder / rel).resolve()
        return p if root in p.parents else None

    kept: list[str] = []
    new: dict[str, str] = {}
    for rel, hashed in old.items():
        p = safe(rel)
        if p is None or not p.is_file():
            continue
        if _sha(p.read_bytes()) != hashed:
            kept.append(rel)
            new[rel] = hashed
        elif rel not in files:
            p.unlink()
    for rel, text in files.items():
        if rel in kept:
            continue
        p = safe(rel)
        if p is None:
            raise ValueError(f"unsafe path {rel}")
        if p.exists() and rel not in old:
            kept.append(rel)
            continue
        write_text(p, text)
        new[rel] = _sha(text.encode("utf-8"))
    for d in sorted((x for x in folder.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)):
        if not any(d.iterdir()):
            d.rmdir()
    write_text(mpath, json.dumps({"files": new}, indent=1, sort_keys=True))
    for rel in kept:
        print(f"kept (edited or not ours): {folder / rel}", file=sys.stderr)
    return kept


def _vault(vault) -> Path:
    root = Path(vault).expanduser()
    if not root.is_dir():
        raise ValueError(f"vault path does not exist: {root}")
    return root


def obsidian(book, vault: str | Path | None = None) -> Path:
    """Notes under out/obsidian/<Title>/ or <vault>/<Title>/."""
    root = _vault(vault) if vault is not None else book.out / "obsidian"
    folder = root / fname(book.cfg["title"])
    if folder.is_symlink():
        raise ValueError(f"{folder} is a symlink")
    write_tree(folder, _obsidian_files(book))
    return folder


def render_all(book, vault: str | Path | None = None) -> list[Path]:
    if vault is not None:
        _vault(vault)
    return [epub(book, "light"), epub(book, "dark"), html(book), obsidian(book, vault)]
