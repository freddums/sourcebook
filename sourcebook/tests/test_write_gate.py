import json
from pathlib import Path

import httpx
import pytest

from sourcebook import gate, write
from sourcebook.model import Book, Unit, write_jsonl, write_text

SRC = "void Fire()\n{\n    int ammo = 3;\n    m_nAmmo--;\n\n    return;\n}"


def unit(id="a.cpp::CWeapon::Fire", name="CWeapon::Fire", start=10, source=SRC):
    n = source.count("\n") + 1
    return Unit(id=id, name=name, cls="CWeapon", file="a.cpp", start=start, end=start + n - 1, source=source,
                hash="h", signature="void Fire()", calls=[], callers=[])


@pytest.fixture
def book(tmp_path):
    b = Book("shogo", build=tmp_path / "build")
    b.src = tmp_path / "src"
    b.src.mkdir()
    (b.src / "a.cpp").write_text("void CWeapon::Fire() { m_nAmmo--; nullptr; }\n", encoding="cp1252")
    (b.src / "notes.txt").write_text("ignored_token", encoding="cp1252")
    return b


SYMS = {"Fire", "m_nAmmo", "CWeapon"}
P = lambda t: {"type": "prose", "text": t}  # noqa: E731
C = lambda s, e: {"type": "code", "start": s, "end": e}  # noqa: E731


def bad(blocks, u=None, max_lines=3):
    return [i for i, _ in gate.check_blocks(blocks, u, SYMS, max_lines)]


def test_prose_rules():
    ok = [P("It fires."), P('He said "stop."'), P("Calls `Fire`."), P("Is it `Fire`?"), P("See (`m_nAmmo`.)")]
    assert bad(ok) == []
    for t in ["", "  ", "# Head", "- item", "* item", "1. item", "ok.\n- item", "has ``` fence.", "no end", "ends,"]:
        assert bad([P(t)]) == [0], t
    assert bad([P("Uses `Missing`.")]) == [0]
    assert bad([P("The `ab` var.")]) == []  # under 3 chars is ignored


def test_code_rules():
    u = unit()
    assert bad([C(12, 12)], u) == []
    assert bad([C(12, 14)], u) == []
    assert bad([C(12, 15)], u) == [0]  # 4 lines
    assert bad([C(9, 10)], u) == [0]
    assert bad([C(15, 17)], u) == [0]  # past end (end is 16)
    assert bad([C(14, 14)], u) == [0]  # blank line
    assert bad([C(13, 12)], u) == [0]
    assert bad([C(None, None)], u) == [0]
    assert bad([C(12, 12)], None) == [0]
    assert bad([{"type": "other"}], u) == [0]


def test_symbols(book):
    s = gate.symbols(book)
    assert {"CWeapon", "Fire", "m_nAmmo", "nullptr", "std"} <= s
    assert "ignored_token" not in s


def test_support_uses_decision_model(book, monkeypatch):
    seen = {}

    def fake(name, state, questions, mock=False):
        seen.update(name=name, state=state, q=questions)
        return {"answers": {"contradicted": {"p_yes": 0.25}}, "usage": {"input_tokens": 5}}

    monkeypatch.setattr(gate.clients, "decide", fake)
    monkeypatch.setattr(gate, "MAX_CODE", 16)
    r = gate.support("para.", unit(), book)
    assert r == {"p": 0.75, "usage": {"input_tokens": 5}}
    assert seen["name"] == book.cfg["models"]["gate"]
    assert seen["state"]["code"] == "10| void Fire()"  # clipped on a line boundary
    assert seen["q"]["contradicted"]["type"] == "noul"


# -- call -------------------------------------------------------------------

def resp(content, finish="stop", status=200, **extra):
    body = {"choices": [{"finish_reason": finish, "message": {"content": json.dumps(content)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "cost": 0.01}, **extra}
    return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x.test"))


@pytest.fixture
def post(monkeypatch, book):
    monkeypatch.setenv(book.cfg["models"]["writer_key"], "k")
    monkeypatch.setattr(write.time, "sleep", lambda s: None)
    q = {"queue": [], "bodies": []}

    def fake(url, json=None, headers=None, timeout=None):
        q["bodies"].append(json)
        return q["queue"].pop(0)

    monkeypatch.setattr(write.httpx, "post", fake)
    return q


MSG = [{"role": "user", "content": "hi"}]


def test_call_request_shape_and_cache(book, post):
    post["queue"] = [resp({"blocks": []})]
    r = write.call(book, MSG, write.BLOCK_SCHEMA, 100)
    assert r == {"data": {"blocks": []}, "usage": {"input_tokens": 10, "output_tokens": 20, "usd": 0.01},
                 "cached": False}
    body = post["bodies"][0]
    assert body["model"] == book.cfg["models"]["writer"] and body["max_tokens"] == 100
    assert body["response_format"]["json_schema"]["strict"] is True
    assert "usage" not in body
    again = write.call(book, MSG, write.BLOCK_SCHEMA, 100)  # queue is empty: a request would raise
    assert again["cached"] is True and again["data"] == {"blocks": []}
    assert len(post["bodies"]) == 1
    assert len(list(book.cache.glob("*.json"))) == 1


def test_call_length_retry_doubles_then_raises(book, post):
    post["queue"] = [resp({}, "length"), resp({"blocks": []})]
    assert write.call(book, MSG, write.BLOCK_SCHEMA, 100)["data"] == {"blocks": []}
    assert [b["max_tokens"] for b in post["bodies"]] == [100, 200]
    post["queue"] = [resp({}, "length"), resp({}, "length")]
    with pytest.raises(RuntimeError, match="cut off"):
        write.call(book, [{"role": "user", "content": "other"}], write.BLOCK_SCHEMA, 100)


def test_call_retries_5xx_then_ok(book, post):
    post["queue"] = [httpx.Response(503, text="x"), httpx.Response(429, text="x"), resp({"blocks": []})]
    assert write.call(book, MSG, write.BLOCK_SCHEMA, 100)["data"] == {"blocks": []}


@pytest.mark.parametrize("r", [
    httpx.Response(400, text="bad"),
    resp({}, "content_filter"),
    resp({}, "stop", error={"code": 500, "message": "boom"}),
    httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "not json"}}]}),
])
def test_call_errors_raise_and_are_not_cached(book, post, r):
    post["queue"] = [r]
    with pytest.raises(Exception):
        write.call(book, MSG, write.BLOCK_SCHEMA, 100)
    assert not list(book.cache.glob("*.json"))


def test_call_gives_up_after_retries(book, post):
    post["queue"] = [httpx.Response(500, text="x")] * 5
    with pytest.raises(RuntimeError, match="gave up"):
        write.call(book, MSG, write.BLOCK_SCHEMA, 100)


# -- blocks, sections -------------------------------------------------------

def mb(type, text="", start=0, end=0):
    return {"type": type, "text": text, "start": start, "end": end}


def test_to_blocks_copies_code_from_source():
    u = unit()
    out = write.to_blocks({"blocks": [mb("prose", " Hi. "), mb("code", "MODEL TEXT", 12, 13), mb("code", "", 99, 99)]}, u)
    assert out[0] == {"type": "prose", "text": "Hi."}
    assert out[1] == {"type": "code", "unit": u.id, "start": 12, "end": 13,
                      "text": "    int ammo = 3;\n    m_nAmmo--;"}
    assert out[2]["text"] == ""  # out of range: kept for the gate to fail


def fake_call(responses, seen=None):
    it = iter(responses)

    def call(book, messages, schema, max_tokens):
        if seen is not None:
            seen.append(messages)
        return {"data": {"blocks": next(it)}, "usage": {"input_tokens": 1, "output_tokens": 2, "usd": 0.5},
                "cached": False}

    return call


OK = lambda p: {"p": p, "usage": {}}  # noqa: E731
chapter = {"key": "weapons", "title": "Weapons", "sections": [{"heading": "Fire", "unit": "x"}]}
section = {"heading": "Fire", "unit": "x", "why": "w"}


def test_redraft_once_then_drop(book):
    u = unit()
    seen = []
    first = [mb("prose", "Good one."), mb("prose", "- bad"), mb("code", "", 12, 12)]
    second = [mb("prose", "Good one."), mb("prose", "Still no end"), mb("code", "", 12, 20)]
    call = fake_call([first, second], seen)
    sec, st = write.write_section(book, u, section, chapter, {u.id: u}, SYMS, call, lambda *a: OK(0.9))
    assert [b["type"] for b in sec["blocks"]] == ["prose"]
    assert sec["dropped"] == ["does not end in sentence punctuation: Still no end", "lines 12-20 outside 10-16: lines 12-20"]
    assert st["redrafted"] == 1 and st["calls"] == 2 and st["dropped"] == 2 and st["usd"] == 1.0
    assert len(seen) == 2 and "failed these checks" in seen[1][-1]["content"]
    assert "list or heading marker" in seen[1][-1]["content"]
    assert "11| void Fire()" not in seen[0][1]["content"] and "10| void Fire()" in seen[0][1]["content"]


def test_clean_draft_not_redrafted(book):
    u = unit()
    call = fake_call([[mb("prose", "Fine."), mb("code", "", 12, 12)]])
    sec, st = write.write_section(book, u, section, chapter, {u.id: u}, SYMS, call, lambda *a: OK(0.9))
    assert st["redrafted"] == 0 and st["calls"] == 1 and sec["dropped"] == []
    assert sec["blocks"][1]["text"] == "    int ammo = 3;"


def test_soft_check_failure_drops_paragraph(book):
    u = unit()
    blocks = [mb("prose", "Supported."), mb("prose", "Invented.")]
    sup = lambda text, *a: OK(0.9 if text == "Supported." else 0.1)  # noqa: E731
    sec, st = write.write_section(book, u, section, chapter, {u.id: u}, SYMS, fake_call([blocks, blocks]), sup)
    assert [b["text"] for b in sec["blocks"]] == ["Supported."]
    assert sec["dropped"][0].startswith("contradicted by the code (p=0.10): Invented.")


def test_no_prose_survives_raises(book):
    u = unit()
    blocks = [mb("prose", "- bad")]
    with pytest.raises(RuntimeError, match="no prose"):
        write.write_section(book, u, section, chapter, {u.id: u}, SYMS, fake_call([blocks, blocks]), lambda *a: OK(1))


def test_failed_call_propagates(book):
    def boom(*a):
        raise RuntimeError("writer HTTP 400")
    u = unit()
    with pytest.raises(RuntimeError, match="HTTP 400"):
        write.write_section(book, u, section, chapter, {u.id: u}, SYMS, boom, lambda *a: OK(1))


def test_write_chapter_end_to_end(book):
    u = unit(id="x")
    ch = {"key": "weapons", "title": "Weapons", "brief": "b", "sections": [{"heading": "Fire", "unit": "x"}],
          "deep_dive": {"heading": "Deeper", "brief": "bb"}}

    def call(book, messages, schema, max_tokens):
        text = messages[-1]["content"]
        blocks = [mb("prose", "A paragraph about `Fire`.")]
        if "SOURCE" in text:
            blocks.append(mb("code", "", 12, 12))
        return {"data": {"blocks": blocks}, "usage": {"input_tokens": 1, "output_tokens": 1, "usd": 0.1},
                "cached": False}

    out = write.write_chapter(book, ch, 3, {"x": u}, SYMS, call, lambda *a: OK(0.9))
    assert [s["heading"] for s in out["sections"]] == ["Fire", "Deeper"]
    assert out["sections"][1]["unit"] is None and len(out["intro"]) == 1
    assert out["meta"]["calls"] == 4 and out["meta"]["model"] == book.cfg["models"]["writer"]
    saved = json.loads((book.drafts / "weapons.json").read_text())
    assert saved["order"] == 3 and saved["sections"][0]["blocks"][1]["text"] == "    int ammo = 3;"


def test_missing_unit_raises(book):
    ch = {"key": "k", "title": "T", "sections": [{"heading": "h", "unit": "nope"}]}
    with pytest.raises(KeyError, match="nope"):
        write.write_chapter(book, ch, 1, {}, SYMS, fake_call([]), lambda *a: OK(1))


def test_synthesis_reads_other_chapters(book):
    other = {"key": "weapons", "title": "Weapons", "order": 1, "intro": [], "closing": [{"type": "prose", "text": "Closed."}],
             "sections": [{"heading": "Fire", "unit": None, "blocks": [], "dropped": []}], "meta": {}}
    book.drafts.mkdir(parents=True)
    (book.drafts / "weapons.json").write_text(json.dumps(other))
    seen = []
    ch = {"key": "learn", "title": "Lessons", "synthesis": True, "sections": [{"heading": "H", "brief": "B"}]}
    call = fake_call([[mb("prose", "Lesson.")]] * 3, seen)
    out = write.write_chapter(book, ch, 2, {}, SYMS, call, lambda *a: OK(1))
    assert out["sections"][0]["unit"] is None
    assert "Weapons" in seen[0][1]["content"] and "Closed." in seen[0][1]["content"]


def test_write_missing_fills_only_gaps(book):
    u = unit()
    write_jsonl(book.units_path, [u])
    book.plan = lambda: {"chapters": [{"key": "weapons", "title": "W", "brief": "", "sections": [
        {"heading": "Kept", "unit": "gone::X"}, {"heading": "New", "unit": u.id}]}]}
    kept = {"heading": "Kept", "unit": None, "blocks": [{"type": "prose", "text": "Old."}], "dropped": []}
    write_text(book.drafts / "weapons.json", json.dumps(
        {"key": "weapons", "title": "W", "order": 1, "intro": [], "sections": [kept], "closing": [], "meta": {}}))
    fake = lambda b, m, s, t: {"data": {"blocks": [{"type": "prose", "text": "It fires.", "start": 0, "end": 0}]},
                               "usage": {"input_tokens": 1, "output_tokens": 1, "usd": 0.5}, "cached": False}
    ok = lambda p, u, b: {"p": 1.0, "usage": {}}
    assert write.write_missing(book, call=fake, support=ok) == {"weapons": ["New"]}
    d = book.chapters()[0]
    assert d["sections"][0] == kept and d["sections"][1]["heading"] == "New" and d["meta"]["usd"] == 0.5
    assert write.write_missing(book, call=fake, support=ok) == {}


def test_check_drafts(book):
    u = unit()
    write_jsonl(book.units_path, [u])
    code = {"type": "code", "unit": u.id, "start": 12, "end": 12, "text": "    int ammo = 3;"}
    write_text(book.drafts / "weapons.json", json.dumps({
        "key": "weapons", "title": "W", "order": 1, "intro": [P("Uses `Madeup`.")], "closing": [], "meta": {},
        "sections": [{"heading": "H", "unit": u.id, "dropped": [], "blocks": [P("Wrong."), code, {**code, "text": "x"}]}]}))
    found = gate.check_drafts(book, support=lambda p, u, b: {"p": 0.1})
    assert [(h, why) for _, h, why, _ in found] == [
        ("(intro)", "identifier not in source: Madeup"), ("H", "code does not match the source"),
        ("H", "contradicted by the code (p=0.10)")]
