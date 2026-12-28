"""labels + pins -> plan.yaml (hand-edited afterwards)."""
import yaml

from .extract import resolve
from .model import Book, write_text


def teach_score(row: dict, cfg: dict) -> float:
    a = row["answers"].get("teach", {})
    if isinstance(a.get("score"), (int, float)):
        return float(a["score"])
    choice = a.get("choice")
    try:
        return float(choice)
    except (TypeError, ValueError):
        levels = cfg["classify"]["questions"]["teach"]["criteria"]
        return float(levels.index(choice)) if choice in levels else 0.0


def make_plan(book: Book, force: bool = False) -> dict:
    if book.plan_path.exists() and not force:
        raise FileExistsError(f"{book.plan_path} exists (hand-edited); pass force=True to overwrite")
    cfg, p = book.cfg, book.cfg["plan"]
    units, labels = book.units(), book.labels()
    chapters, errors, pinned = [], [], set()
    resolved: dict[tuple, str] = {}
    for ch in cfg["chapters"]:
        for pin in ch.get("pins", []):
            try:
                resolved[(ch["key"], pin["unit"])] = resolve(units, pin["unit"]).id
            except ValueError as e:
                errors.append(f"{ch['key']}: {e}")
    if errors:
        raise ValueError("unresolved pins:\n" + "\n".join(errors))
    pinned.update(resolved.values())

    used: set[str] = set()
    for ch in cfg["chapters"]:
        out = {"key": ch["key"], "title": ch["title"], "brief": ch["brief"]}
        if ch.get("synthesis"):
            out["synthesis"] = True
            out["sections"] = [{"heading": s["heading"], "brief": s["brief"]} for s in ch.get("sections", [])]
            chapters.append(out)
            continue
        secs = [{"heading": pin["heading"], "unit": resolved[(ch["key"], pin["unit"])], "why": "pinned"}
                for pin in ch.get("pins", [])]
        here = {s["unit"] for s in secs}
        ranked = []
        for uid, row in labels.items():
            if uid not in units or uid in pinned or uid in used:
                continue
            sub = row["answers"].get("subsystem", {})
            if sub.get("choice") != ch["key"] or (sub.get("confidence") or 0) < p["min_confidence"]:
                continue
            role = row["answers"].get("role", {}).get("choice", "")
            t = teach_score(row, cfg)
            bonus = 1.0 if role in ("logic", "messages") else 0.0
            ranked.append((-(t + bonus), -sub["confidence"], uid, t, role, sub["confidence"]))
        ranked.sort()
        per_class: dict = {}
        for uid in here:
            if units[uid].cls:
                per_class[units[uid].cls] = per_class.get(units[uid].cls, 0) + 1
        alts = []
        for _, _, uid, t, role, conf in ranked:
            why = f"auto: teach {t:.1f}, {role}, {conf:.2f}"
            cls = units[uid].cls
            if len(secs) < p["sections_per_chapter"] and (not cls or per_class.get(cls, 0) < p["max_per_class"]):
                if cls:
                    per_class[cls] = per_class.get(cls, 0) + 1
                secs.append({"heading": units[uid].name, "unit": uid, "why": why})
                used.add(uid)
            elif len(alts) < p["alternates"]:
                alts.append({"unit": uid, "why": why})
        out["sections"] = secs
        out["alternates"] = alts
        if not ch.get("pins") and len(secs) < p.get("min_sections", 1):
            continue  # too little code to carry a chapter
        if ch.get("deep_dive"):
            out["deep_dive"] = ch["deep_dive"]
        chapters.append(out)
    plan = {"chapters": chapters}
    write_text(book.plan_path, yaml.safe_dump(plan, sort_keys=False, allow_unicode=True, width=100))
    return plan
