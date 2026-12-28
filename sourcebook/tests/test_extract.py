from pathlib import Path
from types import SimpleNamespace

import pytest

from sourcebook.extract import extract, resolve
from sourcebook.model import Book, Unit, read_jsonl


def stub(tmp_path: Path, files: dict[str, bytes], exts=(".cpp", ".h")):
    src = tmp_path / "src"
    for rel, data in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    build = tmp_path / "build"
    b = SimpleNamespace(
        cfg={"source": {"extensions": list(exts), "encoding": "cp1252"}}, src=src, build=build,
        units_path=build / "units.jsonl")
    b.files = lambda: Book.files(b)
    return b


CPP = b"""#include <x.h>
class CWeapon {
public:
    CWeapon() { Init(); }
    ~CWeapon() {}
    int* Ptr() { return 0; }
    void Fire() { Reload(); Helper(); }
    bool operator==(const CWeapon& o) { return true; }
    void* operator new(size_t n) { return 0; }
};
namespace ns { void inNs() {} }
extern "C" { void cfunc() { inNs(); } }
void CWeapon::Reload() { Fire(); }
#ifdef WIN
int& Ref() { static int x; return x; }
#endif
void Helper() { if (x) { y(); } }
void Over(int a) { Helper(); }
void Over(int a, int b) { Helper(); }
"""


def test_extract_basics(tmp_path):
    b = stub(tmp_path, {"a.cpp": CPP})
    us = extract(b)
    names = {u.name for u in us.values()}
    assert {"CWeapon::CWeapon", "CWeapon::~CWeapon", "CWeapon::Ptr", "CWeapon::Fire", "CWeapon::operator==",
            "CWeapon::operator new", "inNs", "cfunc", "CWeapon::Reload", "Ref", "Helper", "Over"} <= names
    assert not {"if", "x", "y"} & names
    assert "a.cpp::Over" in us and "a.cpp::Over#2" in us
    fire = us["a.cpp::CWeapon::Fire"]
    assert fire.cls == "CWeapon" and fire.start == 7 and fire.source == CPP.decode().split("\n")[6]
    assert fire.signature == "void Fire()"
    assert read_jsonl(b.units_path) and len(read_jsonl(b.units_path)) == len(us)


def test_calls_resolution(tmp_path):
    us = extract(stub(tmp_path, {"a.cpp": CPP}))
    fire, rel = us["a.cpp::CWeapon::Fire"], us["a.cpp::CWeapon::Reload"]
    assert fire.calls == ["a.cpp::CWeapon::Reload", "a.cpp::Helper"]
    assert rel.calls == ["a.cpp::CWeapon::Fire"]  # no self edge for Reload
    assert us["a.cpp::CWeapon::Fire"].callers == ["a.cpp::CWeapon::Reload"]
    assert us["a.cpp::cfunc"].calls == ["a.cpp::inNs"]
    assert us["a.cpp::Over"].calls == ["a.cpp::Helper"]
    assert us["a.cpp::Helper"].callers == sorted(us["a.cpp::Helper"].callers)


def test_ambiguous_call_left_out_and_same_class_preferred(tmp_path):
    files = {
        "a.cpp": b"void Dup() { int a; }\nvoid A::Work() { Dup(); Only(); }\nvoid A::Dup() { }\n",
        "b.cpp": b"void Dup() { int b; }\nvoid Only() { int c; }\n",
    }
    us = extract(stub(tmp_path, files))
    work = us["a.cpp::A::Work"]
    # Dup: exact name "Dup" exists in two files -> ambiguous, not same class either... exact wins only if unique
    assert "b.cpp::Only" in work.calls
    assert not any(c.startswith("b.cpp::Dup") for c in work.calls)


def test_crlf_cp1252_and_line_numbers(tmp_path):
    data = b"// caf\xe9 \r\n\r\nint f() {\r\n  return 1;\r\n}\r\n//old\rint g() { return 2; }\r"
    us = extract(stub(tmp_path, {"w.CPP": data}))
    f, g = us["w.CPP::f"], us["w.CPP::g"]
    assert (f.start, f.end) == (3, 5) and f.source == "int f() {\n  return 1;\n}"
    assert g.start == 7 and g.source == "int g() { return 2; }"
    assert "\r" not in f.source


def test_non_ascii_does_not_shift_lines(tmp_path):
    data = "// \u00e9\u00e9\u00e9\u00e9\n// \u00fc\nvoid h() { }\n".encode("cp1252")
    us = extract(stub(tmp_path, {"n.cpp": data}))
    assert us["n.cpp::h"].start == 3


def test_junk_rejected(tmp_path):
    src = b"int nIndex = 5;\nDECLARE_THING(x);\nint arr[3] = {1,2};\nvoid ok() { }\n"
    us = extract(stub(tmp_path, {"j.cpp": src}))
    assert [u.name for u in us.values()] == ["ok"]


def test_whitespace_in_qualified_name(tmp_path):
    src = b"void PolyGrid::\tSetup(int a) { }\nvoid  Foo :: Bar () { }\nvoid* operator  new(size_t n) { return 0; }\n"
    us = extract(stub(tmp_path, {"p.cpp": src}))
    assert {u.name for u in us.values()} == {"PolyGrid::Setup", "Foo::Bar", "operator new"}
    assert resolve(us, "PolyGrid::Setup").signature.startswith("void PolyGrid::")


def test_identical_copies_dropped(tmp_path):
    files = {"a.cpp": b"void Same() { return; }\n", "b.cpp": b"void Same() { return; }\n",
             "c.cpp": b"void Same() { return; /* x */ }\n"}
    us = extract(stub(tmp_path, files))
    assert sorted(us) == ["a.cpp::Same", "c.cpp::Same"]


def test_extensions_case_insensitive_sorted(tmp_path):
    us = extract(stub(tmp_path, {"z.H": b"void z() {}\n", "a.CPP": b"void a() {}\n", "n.txt": b"void n() {}\n"}))
    assert list(us) == ["a.CPP::a", "z.H::z"]


def test_resolve(tmp_path):
    us = extract(stub(tmp_path, {"a.cpp": CPP}))
    assert resolve(us, "a.cpp::Helper").name == "Helper"
    assert resolve(us, "Over").name == "Over"
    with pytest.raises(ValueError) as e:
        resolve(us, "CWeapon::Fyre")
    assert "CWeapon::Fire" in str(e.value)
    with pytest.raises(ValueError) as e:
        resolve(us, "Other::Fire")
    assert "CWeapon::Fire" in str(e.value)


def test_resolve_longest_overload():
    mk = lambda i, end: Unit(id=i, name="F", cls=None, file="a", start=1, end=end, source="", hash="", signature="")
    us = {"a::F": mk("a::F", 2), "a::F#2": mk("a::F#2", 9)}
    assert resolve(us, "F").id == "a::F#2"


def test_real_shogo():
    b = Book("shogo")
    if not b.src.exists():
        pytest.skip("no shogosrc")
    us = extract(b)
    assert len(us) > 3000
    lines_cache = {}
    for u in list(us.values())[::400]:
        if u.file not in lines_cache:
            t = (b.src / u.file).read_bytes().decode("cp1252", "replace").replace("\r\n", "\n").replace("\r", "\n")
            lines_cache[u.file] = t.split("\n")
        assert u.source == "\n".join(lines_cache[u.file][u.start - 1:u.end])
    assert resolve(us, "PolyGrid::Setup").file.endswith("PolyGrid.cpp")


def test_exclude_globs_and_no_files(tmp_path):
    b = stub(tmp_path, {"a.cpp": b"void keep()\n{\n}\n", "tests/deep/t.cpp": b"void drop()\n{\n}\n"})
    b.cfg["source"]["exclude"] = ["tests/*"]
    assert [u.name for u in extract(b).values()] == ["keep"]
    b.cfg["source"]["extensions"] = [".py"]
    with pytest.raises(ValueError, match="only C and C"):
        extract(b)
    b.cfg["source"]["extensions"] = [".cxx"]
    with pytest.raises(ValueError, match="no source files"):
        extract(b)
