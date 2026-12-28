"""Source tree -> units.jsonl. Every function definition with a body, no cap."""
import difflib
import hashlib
import re

import tree_sitter_cpp
from tree_sitter import Language, Parser

from .model import Book, Unit, write_jsonl

_parser = Parser(Language(tree_sitter_cpp.language()))
_NAME_NODES = {"identifier", "field_identifier", "qualified_identifier", "destructor_name", "operator_name",
               "operator_cast", "template_function", "template_method"}
_KEYWORDS = {"if", "for", "while", "switch", "return", "sizeof", "catch", "else", "do", "case", "defined"}
_WRAPPERS = {"pointer_declarator", "reference_declarator", "parenthesized_declarator", "attributed_declarator"}


SUPPORTED = {".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx", ".inl"}  # one grammar: C++


def clean_name(text: str) -> str:
    """Drop all whitespace except between two word characters (`operator new`)."""
    text = re.sub(r"(?<=\w)\s+(?=\w)", "\0", text)
    return re.sub(r"\s+", "", text).replace("\0", " ")


def read_text(path, encoding: str) -> str:
    text = path.read_bytes().decode(encoding, errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _txt(node) -> str:
    return node.text.decode("utf-8")


def _func_declarator(node):
    d = node.child_by_field_name("declarator")
    while d is not None and d.type in _WRAPPERS:  # reference_declarator has no field name
        d = d.child_by_field_name("declarator") or next(
            (c for c in d.named_children if c.type in _WRAPPERS | {"function_declarator"}), None)
    if d is None or d.type != "function_declarator":
        return None
    return d


def _name(node) -> str | None:
    """Function name from a function_declarator's declarator field, or None for junk."""
    fd = _func_declarator(node)
    if fd is None:
        return None
    n = fd.child_by_field_name("declarator")
    if n is None or n.type not in _NAME_NODES:
        return None
    if n.type in ("template_function", "template_method"):
        n = n.child_by_field_name("name") or n
    name = clean_name(_txt(n))
    if name.split("::")[-1] in _KEYWORDS or not re.search(r"\w|operator", name):
        return None
    return name


def _call_names(node, out: list) -> None:
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type == "call_expression":
            f = n.child_by_field_name("function")
            if f is not None:
                if f.type == "field_expression":
                    f = f.child_by_field_name("field")
                elif f.type == "template_function":
                    f = f.child_by_field_name("name")
                if f is not None and f.type in ("identifier", "field_identifier", "qualified_identifier"):
                    out.append(clean_name(_txt(f)))
        stack.extend(n.children)


def _walk(node, classes: list, found: list) -> None:
    for c in node.children:
        if c.type == "function_definition":
            body = c.child_by_field_name("body")
            name = _name(c)
            if body is not None and name:
                found.append((c, body, name, list(classes)))
            continue
        if c.type in ("class_specifier", "struct_specifier", "union_specifier"):
            n = c.child_by_field_name("name")
            if n is not None and c.child_by_field_name("body") is not None:
                _walk(c, classes + [clean_name(_txt(n))], found)
                continue
        _walk(c, classes, found)


def _parse_file(rel: str, text: str) -> list[tuple[Unit, list[str]]]:
    lines = text.split("\n")
    tree = _parser.parse(text.encode("utf-8"))
    found: list = []
    _walk(tree.root_node, [], found)
    found.sort(key=lambda f: f[0].start_byte)
    out = []
    for node, body, name, classes in found:
        if "::" not in name and classes:
            name = "::".join(classes) + "::" + name
        cls = name.rsplit("::", 1)[0] if "::" in name else None
        start = node.start_point[0] + 1
        end = node.end_point[0] + (1 if node.end_point[1] > 0 else 0)
        source = "\n".join(lines[start - 1:end])
        sig = " ".join(text.encode("utf-8")[node.start_byte:body.start_byte].decode("utf-8", "replace").split())
        u = Unit(id="", name=name, cls=cls, file=rel, start=start, end=end, source=source,
                 hash=hashlib.sha1(source.encode("utf-8")).hexdigest()[:12], signature=sig)
        calls: list[str] = []
        _call_names(body, calls)
        out.append((u, calls))
    return out


def extract(book: Book) -> dict[str, Unit]:
    enc = book.cfg["source"]["encoding"]
    other = {e.lower() for e in book.cfg["source"]["extensions"]} - SUPPORTED
    if other:
        raise ValueError(f"only C and C++ are supported, not {', '.join(sorted(other))}")
    files = book.files()
    if not files:
        raise ValueError(f"no C or C++ source files found under {book.src} (only C and C++ are supported)")
    parsed, seen = [], {}
    for p in files:
        rel = p.relative_to(book.src).as_posix()
        for u, calls in _parse_file(rel, read_text(p, enc)):
            if seen.setdefault(u.hash, u.file) != u.file:
                continue  # copied source in another file
            parsed.append((u, calls))
    units: dict[str, Unit] = {}
    raw: dict[str, list[str]] = {}
    count: dict[tuple, int] = {}
    for u, calls in parsed:
        k = (u.file, u.name)
        count[k] = count.get(k, 0) + 1
        u.id = f"{u.file}::{u.name}" + (f"#{count[k]}" if count[k] > 1 else "")
        units[u.id] = u
        raw[u.id] = calls
    _link(units, raw)
    write_jsonl(book.units_path, units.values())
    return units


def _link(units: dict[str, Unit], raw: dict[str, list[str]]) -> None:
    by_name: dict[str, list[str]] = {}
    by_last: dict[str, list[str]] = {}
    for uid, u in units.items():
        by_name.setdefault(u.name, []).append(uid)
        by_last.setdefault(u.name.rsplit("::", 1)[-1], []).append(uid)

    def pick(ids):
        """All overloads if they sit in one file; else ambiguous."""
        return ids if ids and len({units[i].file for i in ids}) == 1 else []

    for uid, names in raw.items():
        u, out = units[uid], set()
        for n in names:
            ids = pick(by_name.get(n, []))
            if not ids and "::" not in n and u.cls:
                ids = pick(by_name.get(f"{u.cls}::{n}", []))
            if not ids and "::" not in n and len(by_last.get(n, [])) == 1:
                ids = by_last[n]
            out.update(ids)
        out.discard(uid)
        u.calls = sorted(out)
    for uid, u in units.items():
        for c in u.calls:
            units[c].callers.append(uid)
    for u in units.values():
        u.callers = sorted(set(u.callers))


def _close(units: dict[str, Unit], name: str) -> list[str]:
    names = sorted({u.name for u in units.values()})
    last = name.rsplit("::", 1)[-1]
    same = [n for n in names if n.rsplit("::", 1)[-1] == last]
    close = [n for n in difflib.get_close_matches(name, names, n=5, cutoff=0.6) if n not in same]
    return (same + close)[:5]


def resolve(units: dict[str, Unit], name: str) -> Unit:
    """Unit by exact id or qualified name; of several overloads, the longest."""
    if name in units:
        return units[name]
    hits = [u for u in units.values() if u.name == name]
    if hits:
        return max(hits, key=lambda u: (u.loc, u.id))
    raise ValueError(f"no unit {name!r}; close: {', '.join(_close(units, name)) or 'none'}")
