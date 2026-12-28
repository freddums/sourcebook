"""Shared contract: records, draft format, paths, book config. No model calls here."""
import json
from dataclasses import asdict, dataclass, field
from fnmatch import fnmatch
from pathlib import Path

import yaml

PKG = Path(__file__).resolve().parent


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
        self.dir = PKG / "books" / key
        self.cfg = yaml.safe_load((self.dir / "book.yaml").read_text())
        self.src = PKG / Path(self.cfg["source"]["path"]).expanduser()  # relative = inside this package
        self.build = build or PKG / "build" / key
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
        """Source files: configured extensions, minus source.exclude globs (relative paths; `*` crosses folders)."""
        s = self.cfg["source"]
        exts, skip = {e.lower() for e in s["extensions"]}, s.get("exclude", [])
        return sorted(p for p in self.src.rglob("*") if p.is_file() and p.suffix.lower() in exts
                      and not any(fnmatch(p.relative_to(self.src).as_posix(), g) for g in skip))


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
