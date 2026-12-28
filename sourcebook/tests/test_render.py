"""Render tests on a small synthetic book with hostile content. Needs pandoc."""
import json
import re
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from sourcebook import assets, render
from sourcebook.model import Unit

TITLE = 'Tom & Jerry: <T> "quoted" snake_case'
FENCE_CODE = "\t\tint x = 1;\n\t\tconst char* s = \"```\";\n\t\t\treturn x;"


def unit(uid, name, cls, src, calls=(), callers=(), start=10, file="a.cpp"):
    n = src.count("\n") + 1
    return Unit(id=uid, name=name, cls=cls, file=file, start=start, end=start + n - 1, source=src,
                hash="h" + uid[-3:], signature=name + "()", calls=list(calls), callers=list(callers))


def prose(t):
    return {"type": "prose", "text": t}


def code(uid, start, text):
    return {"type": "code", "unit": uid, "start": start, "end": None if start is None else start + 1, "text": text}


def make_book(out: Path):
    units = {
        "a.cpp::Foo::Bar": unit("a.cpp::Foo::Bar", "Foo::Bar", "Foo", "void Foo::Bar() {\n\t// ```\n\tBaz();\n}",
                                calls=["a.cpp::Foo::Baz", "x.h::missing"], callers=["a.cpp::Foo::Baz"]),
        "a.cpp::Foo::Baz": unit("a.cpp::Foo::Baz", "Foo::Baz", "Foo", "void Foo::Baz() { Bar(); }",
                                calls=["a.cpp::Foo::Bar", "util.cpp::Helper"], callers=["a.cpp::Foo::Bar"], start=40),
        "a.cpp::Foo::Bar#2": unit("a.cpp::Foo::Bar#2", "Foo::Bar", "Foo", "void Foo::Bar(int) {}", start=60),
        "util.cpp::Helper": unit("util.cpp::Helper", "Helper", None, "int Helper() { return 1; }", file="util.cpp"),
        "b.cpp::foo::go": unit("b.cpp::foo::go", "foo::go", "foo", "void foo::go() {}", file="b.cpp"),
        "b.cpp::Foo::other": unit("b.cpp::Foo::other", "Foo::other", "Foo", "void Foo::other() {}", file="b.cpp"),
    }
    labels = {"a.cpp::Foo::Bar": {"unit": "a.cpp::Foo::Bar", "answers": {
        "subsystem": {"choice": "ai", "confidence": 0.9}, "role": {"choice": "logic"}, "teach": {"score": 4.0}}}}
    ch1 = {"key": "alpha", "title": TITLE, "order": 1,
           "intro": [prose("Intro with `Foo::Bar` and `Foo` & <b>raw</b> underscores snake_case_name.")],
           "sections": [
               {"heading": "The Setup", "unit": "a.cpp::Foo::Bar", "dropped": [], "blocks": [
                   prose("`Foo::Bar` first, then `Foo::Bar()` again, and `Foo`. Uses `std::vector<T>` & \"quotes\"."),
                   code("a.cpp::Foo::Bar", 11, FENCE_CODE),
                   code("a.cpp::Foo::Bar", None, "int y;")]},
               {"heading": "No unit: <T> & more", "unit": None, "dropped": [], "blocks": [prose("Plain text.")]},
               {"heading": "Bar twice", "unit": "a.cpp::Foo::Bar#2", "dropped": [], "blocks": [prose("Overload.")]}],
           "closing": [prose("Closing words.")], "meta": {}}
    ch2 = {"key": "beta", "title": "Second: Chapter?", "order": 2, "intro": [prose("Second intro.")],
           "sections": [
               {"heading": "The Setup", "unit": "a.cpp::Foo::Baz", "dropped": [], "blocks": [
                   prose("See `Foo::Baz`, and `Helper`."), code("a.cpp::Foo::Baz", 41, "Bar();")]},
               {"heading": "Free function", "unit": "util.cpp::Helper", "dropped": [], "blocks": [prose("Helper.")]},
               {"heading": "Case clash", "unit": "b.cpp::foo::go", "dropped": [], "blocks": [prose("Lower.")]}],
           "closing": [], "meta": {}}
    cfg = {"title": TITLE, "subtitle": "Sub & <title>", "author": "A. Author", "lang": "en",
           "colophon": "Generated & reproduced. Not <affiliated>."}
    return SimpleNamespace(key="syn", cfg=cfg, out=out, units=lambda: units, labels=lambda: labels,
                           chapters=lambda: [ch1, ch2])


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    book = make_book(tmp_path_factory.mktemp("out"))
    return book, render.render_all(book)


def test_markdown_fence_and_ids():
    book = make_book(Path("."))
    md = render.to_markdown(book.chapters()[0], book.units())
    assert "````\nint x = 1;\nconst char* s" in md          # fence longer than the ``` in code, dedented
    assert "\n\t\t" not in md.split("````")[1]
    assert "{#alpha-the-setup}" in md and "{#ch-alpha}" in md
    assert "# Tom \\& Jerry: \\<T\\>" in md
    b2 = render.to_markdown(book.chapters()[1])
    assert "{#beta-the-setup}" in b2


def test_epub(built):
    book, paths = built
    light, dark = paths[0], paths[1]
    assert light.name == "TomJerryTSnakeCase.epub" or light.suffix == ".epub"
    assert dark.name.endswith("_dark.epub")
    for p in (light, dark):
        z = zipfile.ZipFile(p)
        assert z.testzip() is None
        names = z.namelist()
        chs = [n for n in names if re.fullmatch(r"EPUB/text/ch\d+\.xhtml", n)]
        assert len(chs) == 3                                  # two chapters + colophon
        nav = z.read("EPUB/nav.xhtml").decode()
        toc = nav.split('epub:type="toc"')[1].split("</nav>")[0]
        assert len(re.findall(r"<a ", toc)) == 2              # chapters only
        assert "Tom &amp; Jerry" in toc and "Colophon" not in toc and "The Setup" not in toc
    assert "#14181d" in zipfile.ZipFile(dark).read("EPUB/styles/stylesheet1.css").decode()


def test_html(built):
    book, paths = built
    text = paths[2].read_text()
    assert not re.search(r'(?:src|href|action)\s*=\s*"(?:https?:)?//', text)
    assert "@import" not in text and "url(http" not in text
    ids = re.findall(r'\sid="([^"]+)"', text)
    assert len(ids) == len(set(ids))
    for href in re.findall(r'href="#([^"]+)"', text):
        assert href in ids, href
    assert "<figcaption>a.cpp:11</figcaption>" in text
    assert text.count("<figcaption>") == 2                    # block with start None has no caption
    for tag in ("<nav", "<main", "<article", "<details", "prefers-color-scheme", "localStorage"):
        assert tag in text
    assert "try {" in text and "&lt;T&gt;" in text


def links(text: str) -> list[str]:
    text = re.sub(r"^(`{3,}).*?^\1\s*$", "", text, flags=re.S | re.M)   # not inside code fences
    return [m.split("|")[0] for m in re.findall(r"\[\[([^\]]+)\]\]", text)]


def test_obsidian(built):
    book, paths = built
    folder = paths[3]
    assert folder.name == "Tom Jerry T quoted snake_case" or folder.is_dir()
    notes = list(folder.rglob("*.md"))
    parent = folder.parent
    assert (folder / render.MANIFEST).exists()
    for n in notes:
        for target in links(n.read_text()):
            assert (parent / (target + ".md")).is_file(), (n.name, target)
    rel = {str(n.relative_to(folder)) for n in notes}
    assert len({r.lower() for r in rel}) == len(rel)
    fn = sorted(r for r in rel if r.startswith("Functions/"))
    assert len(fn) == 6 - 1                                   # Foo::other is not featured
    assert any(r.startswith("Functions/Foo.Bar") for r in fn) and "Functions/Foo.Bar 2.md" in fn
    classes = sorted(r for r in rel if r.startswith("Classes/"))
    assert len(classes) == 2 and {c.lower() for c in classes} == {"classes/foo.md", "classes/foo 2.md"}
    chap = [r for r in rel if r.startswith("Chapters/")]
    assert sorted(chap)[0].startswith("Chapters/01 ") and not re.search(r'[:?"<>]', "".join(chap))
    bar = (folder / "Functions/Foo.Bar.md").read_text()
    assert bar.startswith("---\n") and 'type: "function"' in bar and 'class: "Foo"' in bar
    assert 'subsystem: "ai"' in bar and "teach: 4.0" in bar and 'lines: "10-13"' in bar
    assert "````cpp\nvoid Foo::Bar() {\n\t// ```\n\tBaz();\n}\n````" in bar
    assert "[[" in bar.split("## Calls")[1] and "`x.h::missing`" in bar and "## Called by" in bar
    ch1 = next(folder.glob("Chapters/01 *.md")).read_text()
    sec = ch1.split("## The Setup")[1].split("## ")[0].split("\n\n", 2)[2]   # after the Function: line
    assert sec.count("|Foo::Bar]]") == 1 and sec.count("|Foo]]") == 1   # first mention only
    assert "`Foo::Bar()`" in sec
    assert "Next: [[" in ch1
    cls = (folder / "Classes/Foo.md").read_text()
    assert "`Foo::other`" in cls and "[[" in cls


def test_rendering_twice_is_stable(tmp_path):
    book = make_book(tmp_path)
    f1 = render.obsidian(book)
    before = {p: p.read_bytes() for p in f1.rglob("*") if p.is_file()}
    render.obsidian(book)
    assert before == {p: p.read_bytes() for p in f1.rglob("*") if p.is_file()}


def test_vault_rules(tmp_path, capsys):
    book = make_book(tmp_path / "out")
    with pytest.raises(ValueError, match="does not exist"):
        render.obsidian(book, tmp_path / "nope")
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "mine.md").write_text("keep")
    # title folder without manifest: refuse
    stranger = vault / render.fname(book.cfg["title"])
    stranger.mkdir()
    (stranger / "x.md").write_text("not ours")
    with pytest.raises(ValueError, match="manifest"):
        render.obsidian(book, vault)
    (stranger / "x.md").unlink()
    folder = render.obsidian(book, vault)
    assert folder == stranger
    # user edits one note, adds one, and a stale generated note exists
    edited = folder / "Functions/Foo.Baz.md"
    edited.write_text(edited.read_text() + "\nmy notes\n")
    (folder / "mine.md").write_text("user file")
    (folder / "Functions/Foo.Bar.md").unlink()                # we may recreate deleted files
    stale = folder / "Functions/Old.md"
    stale.write_text("old")
    m = json.loads((folder / render.MANIFEST).read_text())
    m["files"]["Functions/Old.md"] = render._sha(b"old")
    (folder / render.MANIFEST).write_text(json.dumps(m))
    render.obsidian(book, vault)
    err = capsys.readouterr().err
    assert "my notes" in edited.read_text() and "Foo.Baz.md" in err
    assert (folder / "mine.md").read_text() == "user file"
    assert not stale.exists()
    assert (folder / "Functions/Foo.Bar.md").exists()
    assert (vault / "mine.md").read_text() == "keep"
    # a stale file the user edited survives
    stale.write_text("old")
    m = json.loads((folder / render.MANIFEST).read_text())
    m["files"]["Functions/Old.md"] = render._sha(b"old")
    (folder / render.MANIFEST).write_text(json.dumps(m))
    stale.write_text("old, edited")
    render.obsidian(book, vault)
    assert stale.read_text() == "old, edited"
    assert {p.name for p in vault.iterdir()} == {"mine.md", folder.name}


def test_names():
    assert render.fname('A::b: c/d?*"<>|#^[]') == "A.b cd"
    n = render.Names()
    assert [n.take("F", "Foo"), n.take("F", "foo"), n.take("G", "foo")] == ["Foo", "foo 2", "foo"]


def test_pandoc_error_raised():
    with pytest.raises(RuntimeError, match="pandoc failed"):
        render.pandoc(["-f", "nosuchformat"], "x")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for p in render.render_all(make_book(out)):
        print(p)


def test_cover_uses_the_books_words():
    import xml.dom.minidom
    svg = assets.cover_svg({"title": "How <Tiny> & Friends Work, at Considerable Length", "cover": {"tagline": "a < b"}})
    xml.dom.minidom.parseString(svg)
    assert "SHOGO" not in svg.upper() and "@" not in svg and "HOW &lt;TINY&gt;" in svg


def test_credit_in_every_format_and_removable(tmp_path):
    line = "Made with X, https://x.test/y_z"
    for credit, want in ((line, True), ("", False)):
        book = make_book(tmp_path / str(want))
        book.cfg["credit"] = credit
        light, _, html, notes = render.render_all(book)
        z = zipfile.ZipFile(light)
        texts = ["".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml")), html.read_text(),
                 "".join(p.read_text() for p in notes.glob("*.md"))]
        assert [line in t for t in texts] == [want] * 3
