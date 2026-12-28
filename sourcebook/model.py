"""Shared contract: records, draft format, paths, book config. No model calls here."""
import json
import os
from dataclasses import asdict, dataclass, field
from fnmatch import fnmatch
from pathlib import Path

import yaml

PKG = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SOURCEBOOK_HOME") or PKG.parent).expanduser().resolve()  # holds books/ and build/


def settings(book_cfg: dict) -> dict:
    """book.yaml over defaults.yaml. Sections merge key by key; deeper values are replaced whole."""
    out = yaml.safe_load((PKG / "defaults.yaml").read_text())
    for k, v in book_cfg.items():
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def source_files(src: Path, extensions, exclude=(), exclude_dirs=()) -> list[Path]:
    """Matching files under src, sorted. Symlinks are skipped: a cloned repo could point one at a private file."""
    exts, dirs = {e.lower() for e in extensions}, {d.lower() for d in exclude_dirs}
    out = []
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        if (p.suffix.lower() in exts and p.is_file() and p.resolve() == src.resolve() / rel
                and not dirs & {part.lower() for part in rel.parts[:-1]}
                and not any(fnmatch(rel.as_posix(), g) for g in exclude)):
            out.append(p)
    return sorted(out)


@dataclass
class Unit:
    """One function definition, exactly as in the source."""
    id: str            # "ObjectDLL/Weapon.cpp::CWeapon::Fire"; overloads get "#2", "#3"
    name: str          # qualified: "CWeapon::Fire"
    cls: str | None    # "CWeapon"
    file: str          # posix path relative to the source root
    start: int         # 1-based, inclusive file line numbers
    end: int
    source: str        # full lines start..end, decoded cp1252, newline-normalized to \n
    hash: str          # sha1(source)[:12]
    signature: str     # text before the body, whitespace collapsed
    calls: list[str] = field(default_factory=list)    # unit ids, resolved within the repo
    callers: list[str] = field(default_factory=list)  # unit ids

    @property
    def loc(self) -> int:
        return self.end - self.start + 1

    def lines(self, start: int, end: int) -> str:
        """File lines start..end (absolute, inclusive)."""
        if not self.start <= start <= end <= self.end:
            raise ValueError(f"{self.id}: lines {start}-{end} outside {self.start}-{self.end}")
        return "\n".join(self.source.split("\n")[start - self.start:end - self.start + 1])

    def numbered(self) -> str:
        return "\n".join(f"{self.start + i}| {l}" for i, l in enumerate(self.source.split("\n")))


# Draft format (drafts/<chapter key>.json), plain dicts:
#   Chapter: {key, title, order, intro: [Block], sections: [Section], closing: [Block], meta: {...}}
#   Section: {heading, unit: unit id | None, blocks: [Block], dropped: [str]}
#   Block:   {"type": "prose", "text": markdown paragraph}
#          | {"type": "code", "unit": unit id | None, "start": int | None, "end": int | None, "text": exact code}


class Book:
    """books/<key>/book.yaml plus derived paths."""

    def __init__(self, key: str, build: Path | None = None):
        self.key = key
        self.dir = ROOT / "books" / key
        if not (self.dir / "book.yaml").exists():
            raise ValueError(f"no book {key!r}; have: {', '.join(book_keys()) or 'none'}")
        self.cfg = settings(yaml.safe_load((self.dir / "book.yaml").read_text()))
        self.src = ROOT / Path(self.cfg["source"]["path"]).expanduser()  # relative = inside this repo
        self.build = build or ROOT / "build" / key
        self.units_path = self.build / "units.jsonl"
        self.labels_path = self.build / "labels.jsonl"
        self.plan_path = self.dir / "plan.yaml"
        self.drafts = self.build / "drafts"
        self.cache = self.build / "cache"
        self.out = self.build / "out"

    def units(self) -> dict[str, Unit]:
        return {r["id"]: Unit(**r) for r in read_jsonl(self.units_path)}

    def labels(self) -> dict[str, dict]:
        """unit id -> latest row {unit, hash, model, version, answers: {key: normalized answer}}."""
        return {r["unit"]: r for r in read_jsonl(self.labels_path)}

    def plan(self) -> dict:
        return yaml.safe_load(self.plan_path.read_text())

    def chapters(self) -> list[dict]:
        """Drafts in book.yaml order; a chapter added there later slots in without touching the others."""
        found = {d["key"]: d for d in (json.loads(p.read_text()) for p in self.drafts.glob("*.json"))}
        keys = [c["key"] for c in self.cfg["chapters"] if c["key"] in found]
        return [{**found[k], "order": i} for i, k in enumerate(keys, 1)]

    def files(self) -> list[Path]:
        s = self.cfg["source"]
        return source_files(self.src, s["extensions"], s.get("exclude", ()), s.get("exclude_dirs", ()))


def book_keys() -> list[str]:
    return sorted(p.parent.name for p in (ROOT / "books").glob("*/book.yaml"))


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def write_jsonl(path: Path, rows) -> None:
    write_text(path, "".join(json.dumps(asdict(r) if hasattr(r, "__dataclass_fields__") else r) + "\n" for r in rows))


def write_text(path: Path, text: str) -> None:
    """Atomic, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)
