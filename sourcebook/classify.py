"""Units -> labels.jsonl via the decision model; agreement check against hand labels."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from .clients import cost as _cost
from .clients import decide
from .model import Book, Unit, read_jsonl

def subsystem_question(chapters: list[dict]) -> dict:
    """One option per chapter."""
    return {"type": "choice",
            "instructions": "Which part of the program does this function belong to? Judge by what the code does, "
                            "not by words in its name.",
            "criteria": {**{c["key"]: c["covers"] for c in chapters if not c.get("synthesis")},
                         "None of these": "utility, container, platform glue, or no option fits"}}


def questions(cfg: dict) -> dict:
    """Question dicts as the API wants them."""
    out, asked = {}, cfg["classify"]["questions"]
    if "subsystem" not in asked:
        asked = {"subsystem": subsystem_question(cfg["chapters"]), **asked}
    for key, q in asked.items():
        p = {"type": q["type"], "instructions": q["instructions"]}
        if q["type"] == "choice":
            p["criteria"] = {o: (d or o) for o, d in q["criteria"].items()}
        elif q["type"] == "score":
            p["criteria"] = list(q["criteria"])
        out[key] = p
    return out


def _code(source: str, limit: int) -> str:
    if len(source) <= limit:
        return source
    kept, n = [], 0
    for line in source.split("\n"):
        if n + len(line) + 1 > limit:
            break
        kept.append(line)
        n += len(line) + 1
    return "\n".join(kept + ["[clipped]"])


def state(u: Unit, units: dict[str, Unit], limit: int) -> dict:
    names = list(dict.fromkeys(units[c].name for c in u.calls if c in units))[:20]
    return {"file": u.file, "class": u.cls or "", "name": u.name, "calls": names, "code": _code(u.source, limit)}


def classify(book: Book, model: str | None = None, mock: bool = False, only=None, progress=print) -> dict:
    cfg = book.cfg
    model = model or cfg["models"]["decision"]
    c = cfg["classify"]
    version = c["version"]
    qs = questions(cfg)
    units = book.units()
    ids = set(only) if only is not None else None
    done = {(r["unit"], r["hash"]) for r in read_jsonl(book.labels_path)
            if r.get("model") == model and r.get("version") == version}
    todo, skipped = [], 0
    for uid, u in units.items():
        if (ids is not None and uid not in ids) or u.loc < c["min_loc"] or (uid, u.hash) in done:
            skipped += 1
            continue
        todo.append(u)
    result = {"sent": 0, "skipped": skipped, "cost": 0.0, "failed": []}
    lock = threading.Lock()
    book.build.mkdir(parents=True, exist_ok=True)

    def work(u: Unit):
        r = decide(model, state(u, units, c["max_code_chars"]), qs, mock=mock)
        return {"unit": u.id, "hash": u.hash, "model": model, "version": version,
                "answers": r["answers"], "usage": r["usage"]}

    pool = ThreadPoolExecutor(cfg["models"]["concurrency"])
    try:
        futs = {pool.submit(work, u): u for u in todo}
        finished = 0
        for f in as_completed(futs):
            u, finished = futs[f], finished + 1
            try:
                row = f.result()
            except Exception as e:
                result["failed"].append((u.id, str(e)))
                progress(f"failed {u.id}: {e}")
                if finished == 5 and len(result["failed"]) == 5:
                    raise RuntimeError(f"first 5 calls failed; last error: {e}") from e
                continue
            with lock, book.labels_path.open("a") as fh:
                fh.write(json.dumps(row) + "\n")
                fh.flush()
            result["sent"] += 1
            result["cost"] += _cost(model, row["usage"])
            if result["sent"] % 50 == 0:
                progress(f"{result['sent']}/{len(todo)}")
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return result


def evaluate(book: Book, model: str | None = None) -> dict:
    """Subsystem label vs labels_check.json (hand-labeled sample; several answers may be acceptable).
    -> {n, right, wrong: [(unit, accepted, label, confidence)]}."""
    model = model or book.cfg["models"]["decision"]
    units = book.units()
    path = book.dir / "labels_check.json"
    if not path.exists():
        raise ValueError(f"{path} not found: hand-label a sample as {{unit id: [accepted subsystems]}}")
    rows = {r["unit"]: r for r in read_jsonl(book.labels_path) if r.get("model") == model}
    n, right, wrong = 0, 0, []
    for uid, accepted in json.loads(path.read_text()).items():
        if uid not in units or uid not in rows:
            continue
        a = rows[uid]["answers"]["subsystem"]
        n += 1
        if a["choice"] in accepted:
            right += 1
        else:
            wrong.append((units[uid].name, accepted, a["choice"], a["confidence"]))
    return {"n": n, "right": right, "wrong": wrong}
