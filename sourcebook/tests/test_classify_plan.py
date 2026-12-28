import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from sourcebook import classify as C
from sourcebook.classify import classify, evaluate, questions
from sourcebook.model import Unit, read_jsonl, write_jsonl
from sourcebook.plan import make_plan

CFG = {
    "source": {"extensions": [".cpp"], "encoding": "cp1252"},
    "models": {"decision": "nemotron-3.5-decision", "concurrency": 3},
    "classify": {"version": 1, "min_loc": 3, "max_code_chars": 60, "questions": {
        "subsystem": {"type": "choice", "instructions": "s", "criteria": {"weapons": "w", "ai": "", "None of these": "n"}},
        "role": {"type": "choice", "instructions": "r", "criteria": {"logic": "l", "setup": "s"}},
        "teach": {"type": "score", "instructions": "t", "criteria": ["a", "b", "c"]},
        "period": {"type": "noul", "instructions": "p"}}},
    "plan": {"sections_per_chapter": 3, "min_confidence": 0.5, "max_per_class": 1, "alternates": 2},
    "chapters": [
        {"key": "weapons", "title": "W", "brief": "wb", "pins": [{"heading": "Fire it", "unit": "CWeapon::Fire"}],
         "deep_dive": {"heading": "dd", "brief": "ddb"}},
        {"key": "ai", "title": "A", "brief": "ab", "pins": [{"heading": "Think", "unit": "Think"}]},
        {"key": "end", "title": "E", "brief": "eb", "synthesis": True, "sections": [{"heading": "h", "brief": "b"}]},
    ],
}


def U(name, file="a.cpp", n=5, start=1):
    cls = name.rsplit("::", 1)[0] if "::" in name else None
    src = "\n".join(f"line{i} {name}" for i in range(n))
    return Unit(id=f"{file}::{name}", name=name, cls=cls, file=file, start=start, end=start + n - 1,
                source=src, hash=name[:8].ljust(8, "_"), signature="", calls=[])


def make_book(tmp_path, units, cfg=CFG):
    build = tmp_path / "build"
    b = SimpleNamespace(cfg=cfg, build=build, units_path=build / "units.jsonl", labels_path=build / "labels.jsonl",
                        plan_path=tmp_path / "plan.yaml", dir=tmp_path)
    write_jsonl(b.units_path, units)
    b.units = lambda: {r["id"]: Unit(**r) for r in read_jsonl(b.units_path)}
    b.labels = lambda: {r["unit"]: r for r in read_jsonl(b.labels_path)}
    return b


def row(uid, sub, conf=0.9, role="logic", teach=2.0, model="nemotron-3.5-decision"):
    return {"unit": uid, "hash": "h", "model": model, "version": 1, "usage": {},
            "answers": {"subsystem": {"choice": sub, "confidence": conf}, "role": {"choice": role},
                        "teach": {"choice": "2", "score": teach}}}


def test_questions_shape():
    q = questions(CFG)
    assert q["subsystem"] == {"type": "choice", "instructions": "s",
                              "criteria": {"weapons": "w", "ai": "ai", "None of these": "n"}}
    assert q["teach"]["criteria"] == ["a", "b", "c"] and q["period"] == {"type": "noul", "instructions": "p"}


def test_classify_mock_resume_and_skip(tmp_path):
    us = [U("CWeapon::Fire"), U("Tiny", n=2), U("Think", n=40)]
    b = make_book(tmp_path, us)
    r = classify(b, mock=True, progress=lambda *_: None)
    assert (r["sent"], r["skipped"], r["failed"]) == (2, 1, []) and r["cost"] > 0
    rows = read_jsonl(b.labels_path)
    assert {x["unit"] for x in rows} == {"a.cpp::CWeapon::Fire", "a.cpp::Think"}
    assert rows[0]["model"] == "nemotron-3.5-decision" and set(rows[0]["answers"]) == {"subsystem", "role", "teach", "period"}
    r2 = classify(b, mock=True, progress=lambda *_: None)
    assert r2["sent"] == 0 and len(read_jsonl(b.labels_path)) == 2
    r3 = classify(b, model="mammoth-1", mock=True, only=["a.cpp::Think"], progress=lambda *_: None)
    assert r3["sent"] == 1


def test_state_clip_and_calls():
    u = U("Think", n=40)
    u.calls = [f"a.cpp::f{i}" for i in range(30)]
    units = {c: U(f"f{i}") for i, c in enumerate(u.calls)}
    s = C.state(u, units, 60)
    assert len(s["calls"]) == 20 and s["code"].endswith("\n[clipped]") and len(s["code"]) < 80
    assert set(s) == {"file", "class", "name", "calls", "code"}


def test_all_fail_stops(tmp_path, monkeypatch):
    b = make_book(tmp_path, [U(f"F{i}", n=5) for i in range(20)])

    def boom(*a, **k):
        raise RuntimeError("HTTP 401")
    monkeypatch.setattr(C, "decide", boom)
    with pytest.raises(RuntimeError, match="401"):
        classify(b, progress=lambda *_: None)
    assert read_jsonl(b.labels_path) == []


def test_partial_failure_counted_not_written(tmp_path, monkeypatch):
    b = make_book(tmp_path, [U(f"F{i}") for i in range(10)])
    real = C.decide

    def flaky(m, state, qs, mock=False):
        if state["name"] == "F3":
            raise RuntimeError("bad")
        return real(m, state, qs, mock=True)
    monkeypatch.setattr(C, "decide", flaky)
    r = classify(b, progress=lambda *_: None)
    assert r["sent"] == 9 and [f[0] for f in r["failed"]] == ["a.cpp::F3"]


def test_evaluate(tmp_path):
    us = [U("CWeapon::Fire"), U("Think")]
    b = make_book(tmp_path, us)
    write_jsonl(b.labels_path, [row("a.cpp::CWeapon::Fire", "weapons"), row("a.cpp::Think", "weapons", 0.7),
                                row("a.cpp::Think", "ai", 0.9, model="other")])
    (b.dir / "labels_check.json").write_text('{"a.cpp::CWeapon::Fire": ["weapons"], "a.cpp::Think": ["ai", "player"]}')
    r = evaluate(b)
    assert r["n"] == 2 and r["right"] == 1 and r["wrong"] == [("Think", ["ai", "player"], "weapons", 0.7)]
    assert evaluate(b, model="other") == {"n": 1, "right": 1, "wrong": []}


def test_plan_pins_only(tmp_path):
    b = make_book(tmp_path, [U("CWeapon::Fire"), U("Think")])
    p = make_plan(b)
    ch = {c["key"]: c for c in p["chapters"]}
    assert ch["weapons"]["sections"] == [{"heading": "Fire it", "unit": "a.cpp::CWeapon::Fire", "why": "pinned"}]
    assert ch["weapons"]["deep_dive"] == {"heading": "dd", "brief": "ddb"}
    assert ch["end"]["synthesis"] and ch["end"]["sections"] == [{"heading": "h", "brief": "b"}]
    assert "alternates" not in ch["end"]
    assert yaml.safe_load(b.plan_path.read_text()) == p
    with pytest.raises(FileExistsError):
        make_plan(b)
    make_plan(b, force=True)


def test_plan_auto_fill(tmp_path):
    us = [U("CWeapon::Fire"), U("Think"), U("CGun::A"), U("CGun::B"), U("CGun::C"), U("Free1"), U("Low"), U("Taken")]
    b = make_book(tmp_path, us)
    P = "a.cpp::"
    write_jsonl(b.labels_path, [
        row(P + "CGun::A", "weapons", 0.9, "logic", 3.0), row(P + "CGun::B", "weapons", 0.9, "logic", 4.0),
        row(P + "CGun::C", "weapons", 0.9, "setup", 1.0), row(P + "Free1", "weapons", 0.8, "messages", 2.0),
        row(P + "Low", "weapons", 0.3, "logic", 4.0), row(P + "Taken", "ai", 0.9, "logic", 1.0),
        row(P + "Think", "weapons", 0.99, "logic", 4.0)])  # pinned in ai: never auto
    ch = {c["key"]: c for c in make_plan(b)["chapters"]}
    w = ch["weapons"]["sections"]
    assert [s["unit"] for s in w] == [P + "CWeapon::Fire", P + "CGun::B", P + "Free1"]  # max 1 per class, pin counts
    assert w[1]["why"] == "auto: teach 4.0, logic, 0.90" and w[1]["heading"] == "CGun::B"
    assert [a["unit"] for a in ch["weapons"]["alternates"]] == [P + "CGun::A", P + "CGun::C"]
    assert [s["unit"] for s in ch["ai"]["sections"]] == [P + "Think", P + "Taken"]
    used = [s["unit"] for c in ch.values() for s in c["sections"] if s.get("why", "").startswith("auto")]
    assert len(used) == len(set(used))


def test_plan_unresolved_collected(tmp_path):
    b = make_book(tmp_path, [U("CWeapon::Fyre")])
    with pytest.raises(ValueError) as e:
        make_plan(b)
    msg = str(e.value)
    assert "CWeapon::Fire" in msg and "Think" in msg and "CWeapon::Fyre" in msg
    assert not b.plan_path.exists()


def test_subsystem_question_comes_from_chapters():
    q = questions({"classify": {"questions": {}}, "chapters": [
        {"key": "io", "covers": "reads files"}, {"key": "end", "synthesis": True}]})
    assert list(q["subsystem"]["criteria"]) == ["io", "None of these"]
    assert q["subsystem"]["criteria"]["io"] == "reads files"


def test_thin_unpinned_chapter_is_left_out(tmp_path):
    cfg = dict(CFG, plan={**CFG["plan"], "min_sections": 2},
               chapters=[{"key": "ai", "title": "", "brief": ""}, CFG["chapters"][0]])
    b = make_book(tmp_path, [U("CWeapon::Fire"), U("Think")], cfg)
    write_jsonl(b.labels_path, [row("a.cpp::Think", "ai")])
    assert [c["key"] for c in make_plan(b)["chapters"]] == ["weapons"]
