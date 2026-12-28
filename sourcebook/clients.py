"""decide(): one interface for both decision models.

Sources (read 2026-12-20):
  mammoth-1  POST https://inference.baseten.co/v1/systemone
             docs.baseten.co/reference/inference-api/system-one.md
             model "decision-models/baseten-mammoth-27b-latest"; 16,000-token limit per question prompt.
             Auth: docs say "Bearer"; library example says "Api-Key". We try Bearer, fall back on 401.
  Nemotron   POST https://api.deepinfra.com/v1/decisions
             deepinfra.com/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4/api
             model "nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4"; instructions required on every question.

Request: {"model", "state", "questions"}. Response: {"model", "answers", "usage": {input_tokens, output_tokens}}.
  choice -> {"choice", "confidence", "probabilities"}; score -> {"score", "confidence", "probabilities", "legend"};
  noul -> {"noul": P(yes)} (DeepInfra example shows a bare number).
The API's "confidence" is distribution concentration (0 uniform, 1 one-hot), not P(chosen).
Our "confidence" = P(chosen answer) = probabilities[choice];
the API field is kept as "concentration".
Observed 2026-12-26: Baseten's confidence is concentration; DeepInfra's confidence equals P(chosen).
Normalizing from probabilities keeps both models on the same footing.
"""
import hashlib
import math
import random
import time

import httpx

from .config import env

MODELS = {
    "mammoth-1": {
        "url": "https://inference.baseten.co/v1/systemone",
        "model": "decision-models/baseten-mammoth-27b-latest",
        "key": "BASETEN_API_KEY",
        # USD per 1M tokens. Input from baseten.co/library/mammoth-1; output price not published there.
        "price_in": 0.10,
        "price_out": 0.0,
    },
    "nemotron-3.5-decision": {
        "url": "https://api.deepinfra.com/v1/decisions",
        "model": "nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4",
        "key": "DEEPINFRA_API_KEY",
        "price_in": 0.042,  # single rate on the DeepInfra model page
        "price_out": 0.0,
    },
}

_auth_scheme = {"mammoth-1": "Bearer", "nemotron-3.5-decision": "Bearer"}


def _post(name: str, body: dict) -> dict:
    cfg = MODELS[name]
    key = env(cfg["key"])
    for attempt in range(5):
        headers = {"Authorization": f"{_auth_scheme[name]} {key}", "Content-Type": "application/json"}
        try:
            r = httpx.post(cfg["url"], json=body, headers=headers, timeout=120)
        except httpx.TransportError:  # dropped connection, DNS, timeout
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (401, 403) and name == "mammoth-1" and _auth_scheme[name] == "Bearer":
            _auth_scheme[name] = "Api-Key"
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"{name} HTTP {r.status_code}: {r.text[:500]}")
        return r.json()
    raise RuntimeError(f"{name}: gave up after retries ({r.status_code}: {r.text[:200]})")


def normalize(qtype: str, ans) -> dict:
    """-> {"type", "choice", "confidence", "concentration", "probabilities"}.

    confidence = P(chosen answer). noul: max(P(yes), P(no)). score: P(most likely level).
    concentration = the API's own "confidence" field (diagnostic only)."""
    if qtype == "noul":
        p = ans if isinstance(ans, (int, float)) else ans["noul"]
        return {"type": "noul", "choice": "yes" if p >= 0.5 else "no", "p_yes": p,
                "confidence": max(p, 1 - p), "concentration": abs(2 * p - 1), "probabilities": {"yes": p, "no": 1 - p}}
    probs = ans.get("probabilities", {})
    if qtype == "choice":
        choice = ans["choice"]
    else:  # score: report the most likely level
        choice = max(probs, key=probs.get) if probs else str(round(ans["score"]))
    return {"type": qtype, "choice": choice, "score": ans.get("score"),
            "confidence": probs.get(choice), "concentration": ans.get("confidence"),
            "probabilities": probs}


def decide(name: str, state: dict, questions: dict, mock: bool = False) -> dict:
    """-> {"answers": {key: normalized}, "usage": {...}, "raw": response}."""
    raw = _mock_response(name, state, questions) if mock else _post(
        name, {"model": MODELS[name]["model"], "state": state, "questions": questions})
    answers = {k: normalize(questions[k]["type"], raw["answers"][k]) for k in questions}
    return {"answers": answers, "usage": raw.get("usage", {}), "raw": raw}


def cost(name: str, usage: dict) -> float:
    cfg = MODELS[name]
    return (usage.get("input_tokens", 0) * cfg["price_in"] + usage.get("output_tokens", 0) * cfg["price_out"]) / 1e6


def _mock_response(name: str, state: dict, questions: dict) -> dict:
    """Offline stand-in with the documented response shape. For format tests only."""
    rng = random.Random(hashlib.sha256(repr((name, state, sorted(questions))).encode()).hexdigest())
    answers = {}
    for k, q in questions.items():
        if q["type"] == "noul":
            answers[k] = {"noul": rng.random()}
            continue
        opts = list(q["criteria"]) if q["type"] == "choice" else [str(i) for i in range(len(q["criteria"]))]
        w = [rng.random() ** 3 for _ in opts]
        probs = {o: x / sum(w) for o, x in zip(opts, w)}
        top = max(probs, key=probs.get)
        h = -sum(x * math.log(x) for x in probs.values() if x > 0) / math.log(len(probs))
        a = {"probabilities": probs, "confidence": 1 - h}  # concentration: 0 uniform, 1 one-hot
        a.update({"choice": top} if q["type"] == "choice" else {"score": float(top)})
        answers[k] = a
    return {"answers": answers, "usage": {"input_tokens": 300, "output_tokens": 0}}
