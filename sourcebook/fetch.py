"""A link or a path -> a source tree on disk. Nothing in the tree is ever built or run."""
import os
import re
import shutil
import subprocess
from pathlib import Path

from .model import ROOT

TREE = re.compile(r"^(https://[^/]+/[^/]+/[^/]+?)(?:\.git)?/(?:-/)?tree/([^/]+)(?:/(.+?))?/?$")


def is_link(source: str) -> bool:
    return bool(re.match(r"^(https?://|ssh://|git@)", source))


def parse_link(link: str) -> tuple[str, str | None, str | None]:
    """-> (clone url, branch or tag, folder). Accepts a repo link or a GitHub/GitLab link to a folder in it."""
    link = link.split("#")[0].split("?")[0]
    m = TREE.match(link)
    return (m[1], m[2], m[3]) if m else (link.rstrip("/"), None, None)


def slug(source: str) -> str:
    """Book key from a link or path."""
    if is_link(source):
        url, _, sub = parse_link(source)
        source = sub or url
    name = re.split(r"[/:\\]", source.rstrip("/"))[-1]
    key = re.sub(r"[^a-z0-9]+", "-", re.sub(r"\.git$", "", name).lower()).strip("-")
    if not key:
        raise ValueError(f"cannot name a book after {source!r}; pass --name")
    return key


def _git(*args: str) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def fetch(source: str, key: str) -> dict:
    """-> the book.yaml `source` entry. Links are cloned (latest commit only) to build/<key>/src."""
    if not is_link(source):
        p = Path(source).expanduser().resolve()
        if not p.is_dir():
            raise ValueError(f"not a folder or a link: {source}")
        return {"path": str(p)}
    url, ref, sub = parse_link(source)
    dest = ROOT / "build" / key / "src"
    if not dest.exists():
        tmp = dest.with_name("src.tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", "--depth", "1", *(["--branch", ref] if ref else []), "--", url, str(tmp))
        tmp.rename(dest)
    folder = (dest / sub).resolve() if sub else dest
    if not folder.is_dir() or not folder.is_relative_to(dest.resolve()):
        raise ValueError(f"no folder {sub!r} in {url}")
    return {"path": folder.relative_to(ROOT.resolve()).as_posix() if sub else f"build/{key}/src",
            "url": url, "commit": _git("-C", str(dest), "rev-parse", "HEAD")}
