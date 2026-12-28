import json
import shutil
from pathlib import Path

import pytest

from sourcebook import legacy
from sourcebook.model import Book, Unit, write_jsonl

SRC = "void Fire()\n{\n    int ammo = 3;\n\tm_nAmmo--;\n\n    return;\n}"

SAMPLE = """# How Things Fire

Intro one.

Intro two.


## The weapon fires

[CWeapon::Fire]{.sub}

Para about `Fire`.

```
	int  ammo=3;
```

After the code.

```
	not in the source();
```

Tail.


## Lost

[PolyGrid::Setup]{.sub}

Cannot do it.

```
// PolyGrid::Setup — source not extracted
```

Sorry.


## Overview

Prose only section.

---

Closing para.
"""


def make_unit(id, name, source=SRC, start=10):
    n = source.count("\n") + 1
    return Unit(id=id, name=name, cls=None, file="a.cpp", start=start, end=start + n - 1, source=source, hash="h",
                signature="s")


@pytest.fixture
def book(tmp_path):
    b = Book("shogo", build=tmp_path)
    write_jsonl(b.units_path, [
        make_unit("a.cpp::CWeapon::Fire", "CWeapon::Fire"),
        make_unit("b.cpp::CWeapon::Fire#2", "CWeapon::Fire", source="void Fire(int x) {\n    a;\n    b;\n    c;\n}"),
    ])
    return b


def test_round_trip(book, tmp_path):
    f = tmp_path / "shogo_ch_weapons.md"
    f.write_text(SAMPLE)
    rep = legacy.import_legacy(book, [f])
    assert rep == {"chapters": 1, "sections": 2, "code_matched": 1,
                   "code_unmatched": ["weapons: The weapon fires: not in the source();"],
                   "skipped_sections": ["weapons: Lost (PolyGrid::Setup, source not extracted)"], "relabeled": []}
    d = json.loads((book.drafts / "weapons.json").read_text())
    assert d["title"] == "How Things Fire" and d["order"] == 8
    assert d["meta"] == {"model": "legacy", "source": "shogo_ch_weapons.md"}
    assert [b["text"] for b in d["intro"]] == ["Intro one.", "Intro two."]
    assert [b["text"] for b in d["closing"]] == ["Closing para."]
    fire, over = d["sections"]
    assert fire["unit"] == "a.cpp::CWeapon::Fire"  # the longest overload
    assert [b["type"] for b in fire["blocks"]] == ["prose", "code", "prose", "code", "prose"]
    assert fire["blocks"][0]["text"] == "Para about `Fire`."
    assert fire["blocks"][1] == {"type": "code", "unit": "a.cpp::CWeapon::Fire", "start": 12, "end": 12,
                                 "text": "    int ammo = 3;"}
    assert fire["blocks"][3] == {"type": "code", "unit": None, "start": None, "end": None,
                                 "text": "\tnot in the source();"}
    assert over["unit"] is None and over["blocks"] == [{"type": "prose", "text": "Prose only section."}]
    assert not (book.drafts / "lost.json").exists()


def test_locate_ignores_whitespace_and_blank_lines():
    u = make_unit("u", "X")
    assert legacy.locate("int ammo = 3;\nm_nAmmo--;\nreturn;", u) == (12, 15)  # spans the blank line
    assert legacy.locate("int ammo = 4;", u) is None


def test_unknown_func_gives_null_unit_and_unmatched(book, tmp_path):
    f = tmp_path / "shogo_ch_ai.md"
    f.write_text("# T\n\nI.\n\n## S\n\n[Nope::Gone]{.sub}\n\nP.\n\n```\nx = 1;\n```\n")
    rep = legacy.import_legacy(book, [f])
    d = json.loads((book.drafts / "ai.json").read_text())
    assert d["sections"][0]["unit"] is None and d["closing"] == []
    assert d["sections"][0]["blocks"][1] == {"type": "code", "unit": None, "start": None, "end": None, "text": "x = 1;"}
    assert rep["code_matched"] == 0 and len(rep["code_unmatched"]) == 1


def test_rejects_unknown_chapter(book, tmp_path):
    f = tmp_path / "shogo_ch_zzz.md"
    f.write_text("# T\n")
    with pytest.raises(ValueError):
        legacy.import_legacy(book, [f])


def test_real_files(tmp_path):
    real = Path(__file__).resolve().parent.parent / "build/shogo/units.jsonl"
    files = sorted(Path("~/Downloads").expanduser().glob("shogo_ch_*.md"))
    if not real.exists() or not files:
        pytest.skip("no units.jsonl or legacy files")
    shutil.copy(real, tmp_path / "units.jsonl")
    rep = legacy.import_legacy(Book("shogo", build=tmp_path), files)
    print({k: (v if isinstance(v, int) else len(v)) for k, v in rep.items()})
    assert rep["chapters"] == len(files)


def test_subject_follows_quoted_code(book):
    """A section labeled Fire but quoting Update is about Update."""
    def u(name, body):
        return Unit(id=name, name=name, cls=None, file="a.cpp", start=1, end=3, source=body, hash="x", signature=name)
    units = {"Fire": u("Fire", "a\nshoot();\nb"), "Update": u("Update", "a\ntick();\nb")}
    pins = {"Firing": "Fire", "Ticking": "Update"}
    unit, heading = legacy.subject("Fire", "Firing", ["tick();"], pins, units)
    assert (unit.name, heading) == ("Update", "Ticking")
    assert legacy.subject(None, "Essay", [], pins, units) == (None, "Essay")
