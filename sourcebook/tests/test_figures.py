import json
import re
import xml.etree.ElementTree as ET
from types import SimpleNamespace

from sourcebook import figures, render
from sourcebook.tests.test_render import make_book, prose, unit


def chapter(*units):
    return {"key": "c", "title": "C", "intro": [prose("Intro about `waitFlag` and 55 aliens.")], "closing": [], "meta": {},
            "sections": [{"heading": u.name, "unit": u.id, "blocks": [prose("Text.")], "dropped": []} for u in units]}


def found(*units):
    secs, values, calls = figures.links(chapter(*units), {u.id: u for u in units})
    return dict(values), calls


def test_members_changed_and_used():
    a = unit("a", "K::A", "K", "void K::A() { m_n = 1; m_list[i].x += 2; if (m_seen == 3) return; ++m_count; } // m_ghost = 1", calls=["b"])
    b = unit("b", "K::B", "K", 'void K::B() { use(m_n, m_list, m_seen, m_count, "m_ghost"); m_Go(); }')
    values, calls = found(a, b)
    assert values == {"m_n": {0: True, 1: False}, "m_list": {0: True, 1: False}, "m_count": {0: True, 1: False}}
    assert calls == [(0, 1)]


def test_same_member_name_in_two_classes_is_not_shared():
    assert found(unit("a", "K::A", "K", "{ m_n = 1; }"), unit("b", "J::B", "J", "{ m_n = 2; }"))[0] == {}


def test_global_struct_but_not_locals():
    a = unit("a", "A", None, "void A(Item *p) { m.flag = 0; p->x = 1; }")
    b = unit("b", "B", None, "void B(Item *p) { Item q; if (m.flag) return; p->x = 2; q.y = 1; }")
    assert found(a, b)[0] == {"m.flag": {0: True, 1: False}}


def test_diagram_needs_enough_links_and_is_valid_svg():
    a = unit("a", "K::A<T>", "K", "{ m_a = 1; m_b = 1; m_c = 1; }")
    b = unit("b", "K::B", "K", "{ f(m_a, m_b, m_c); }")
    units = {"a": a, "b": b}
    svg, text = figures.diagram(chapter(a, b), units)
    ET.fromstring(svg)
    assert "K::A<T> changes m_a, m_b, m_c." in text and "K::B uses m_a, m_b, m_c." in text
    assert "var(--" not in svg and "var(--" in figures.diagram(chapter(a, b), units, None)[0]
    assert figures.diagram(chapter(b), units) is None


def art(lines, caption="Aliens march."):
    return {"subject": "s", "lines": lines, "caption": caption}


def test_art_checks():
    ok = ["    <o>  <o>", "", "     waitFlag", "      55"]
    clean, bad = figures.clean_art(art(ok), "`waitFlag` 55")
    assert not bad and clean["lines"][0] == "<o>  <o>"
    for lines, caption, why in ((["x"], "c", "lines"), (["x" * 57] * 6, "c", "wide"), (["\u2588"] * 6, "c", "ASCII"),
                                (["madeUp"] * 6, "c", "madeUp"), (["x"] * 6, "All 99 of them.", "99")):
        assert any(why in b for b in figures.clean_art(art(lines, caption), "text")[1])


def test_draw_retries_once_then_gives_up(tmp_path):
    good, junk = art(["<o>"] * 6), art(["madeUp"] * 6)
    c = chapter(unit("a", "A", None, "{}"))
    book = SimpleNamespace(cfg={"title": "T", "context": "c", "write": {"max_tokens": 9}, "models": {"concurrency": 1}},
                           drafts=tmp_path, chapters=lambda: [json.loads((tmp_path / "c.json").read_text())])
    (tmp_path / "c.json").write_text(json.dumps(c))

    def caller(*answers):
        left = list(answers)
        return lambda *a: {"data": left.pop(0), "usage": {"usd": 0.01}, "cached": False}
    assert figures.draw_book(book, call=caller(junk, junk)) == {"c": "no usable drawing"}
    assert figures.draw_book(book, call=caller(junk, good)) == {"c": "Aliens march."}
    d = book.chapters()[0]
    assert d["art"]["lines"] == ["<o>"] * 6 and d["meta"]["usd"] == 0.02
    assert figures.draw_book(book, call=caller()) == {}  # already drawn


def test_figures_in_every_format(tmp_path):
    import zipfile
    a = unit("a", "K::A", "K", "{ m_a = 1; m_b = 1; m_c = 1; }")
    b = unit("b", "K::B", "K", "{ f(m_a, m_b, m_c); }")
    c = {**chapter(a, b), "art": art(["/\\ ``` <o>", "\\/ *_*"], 'A "quoted" <caption>.')}
    for on in (True, False):
        book = make_book(tmp_path / str(on))
        book.units, book.chapters = lambda: {"a": a, "b": b}, lambda: [c]
        book.cfg["figures"] = {"art": on, "diagrams": on}
        light, dark, page, notes = render.render_all(book)
        z = zipfile.ZipFile(light)
        text = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))
        assert ("/\\ ``` &lt;o&gt;" in text) is on and any(n.endswith(".svg") and "cover" not in n and b"m_a" in z.read(n) for n in z.namelist()) is on
        html = page.read_text()
        assert ("&lt;caption&gt;" in html) is on and ("aria-label=\"K::A changes" in html) is on and "diagram.svg" not in html
        note = next((notes / "Chapters").glob("*.md")).read_text()
        embed = re.search(r"!\[\[[^/]+/(Images/.*?)\]\]", note)
        assert bool(embed) is on and ("/\\ ``` <o>" in note) is on
        if on:
            assert (notes / embed[1]).exists()
