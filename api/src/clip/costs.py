"""Coût des appels à Claude dans Proto Cut : un relevé par appel (PROTO_CUT_DIR/costs.jsonl), rattaché à son projet et à
sa personne (`user_id` : celle de la requête, sinon le propriétaire du projet).

Prix publics de l'API Anthropic en dollars par million de jetons (entrée, sortie) ; lecture du cache = 5 % du prix
d'entrée, écriture dans le cache (5 min) = 125 %. Claude Haiku 5.5 coûte plus cher au-delà de 100 000 jetons d'entrée.
Un modèle inconnu (repli du serveur vers un autre modèle, par ex.) est compté au prix d'Opus 5.5, par prudence.
"""
from __future__ import annotations

import json
import secrets
import time
from typing import Optional

from . import config, store

PRICES = {   # (entrée, sortie) en $ / million de jetons
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5": (2.0, 10.0),
}
HAIKU_LONG = (0.50, 2.50)   # Haiku 5.5 au-delà de 100 000 jetons d'entrée
TOOLS = {"selection": "Sélection des moments", "idees": "Idées de consignes", "montage": "Montage par calques",
         "reglages": "Réglages choisis par l'IA", "relecture": "Relecture des clips", "textes": "Textes par plateforme",
         "miniature": "Miniature", "derush": "Dérush"}


def _file():
    return config.ROOT / "costs.jsonl"


def price(model: str, prompt_tokens: int) -> tuple[float, float]:
    base = next((p for m, p in PRICES.items() if model == m or model.startswith(m + "-")), PRICES["claude-opus-5-5"])
    if model.startswith("claude-haiku-5-5") and prompt_tokens > 100_000:
        return HAIKU_LONG
    return base


def usd(model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    pin, pout = price(model, input_tokens + cache_read + cache_write)
    total = (input_tokens * pin + cache_write * pin * 1.25 + cache_read * pin * 0.05 + output_tokens * pout) / 1e6
    return round(total, 6)


def usage_of(resp) -> dict:
    u = resp.usage
    d = {"model": getattr(resp, "model", None) or "inconnu", "input_tokens": u.input_tokens or 0,
         "output_tokens": u.output_tokens or 0, "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
         "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
    d["usd"] = usd(d["model"], d["input_tokens"], d["output_tokens"], d["cache_read"], d["cache_write"])
    return d


def record(tool: str, usage: dict, job_id: Optional[str] = None, user_id: Optional[int] = None) -> dict:
    config.ensure_dirs()
    if user_id is None and job_id:
        user_id = (store.raw_job(job_id) or {}).get("owner_user_id")
    entry = {"id": secrets.token_hex(6), "at": round(time.time(), 1), "tool": tool, "job_id": job_id,
             "user_id": user_id, **usage}
    with store.locked(_file()):
        with open(_file(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def entries() -> list[dict]:
    try:
        lines = _file().read_text("utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def attach(ids: list[str], job_id: str, user_id: Optional[int] = None) -> None:
    """Rattache à un projet des appels faits avant sa création (idées de consignes de la fiche de lancement), seulement
    ceux de la même personne : un id de coût d'une autre ne change rien."""
    ids = set(i for i in ids if i)
    if not ids:
        return
    with store.locked(_file()):
        rows = entries()
        for r in rows:
            if r.get("id") in ids and not r.get("job_id") and r.get("user_id") == user_id:
                r["job_id"] = job_id
        tmp = _file().with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
        tmp.replace(_file())


def summarize(rows: list[dict]) -> dict:
    """{usd, calls, by_model: {modèle: {usd, calls, input, output}}, by_tool: {outil: {usd, calls}}}."""
    s: dict = {"usd": 0.0, "calls": 0, "by_model": {}, "by_tool": {}}
    for r in rows:
        s["usd"] += r.get("usd") or 0
        s["calls"] += 1
        m = s["by_model"].setdefault(r.get("model") or "inconnu", {"usd": 0.0, "calls": 0, "input": 0, "output": 0})
        m["usd"] += r.get("usd") or 0
        m["calls"] += 1
        m["input"] += (r.get("input_tokens") or 0) + (r.get("cache_read") or 0) + (r.get("cache_write") or 0)
        m["output"] += r.get("output_tokens") or 0
        t = s["by_tool"].setdefault(r.get("tool") or "?", {"usd": 0.0, "calls": 0})
        t["usd"] += r.get("usd") or 0
        t["calls"] += 1
    s["usd"] = round(s["usd"], 6)
    for group in (s["by_model"], s["by_tool"]):
        for v in group.values():
            v["usd"] = round(v["usd"], 6)
    return s


def by_user(rows: list[dict]) -> list[dict]:
    """[{user_id, usd, calls}] du plus cher au moins cher ; `user_id` None : appels sans personne connue."""
    out: dict = {}
    for r in rows:
        u = out.setdefault(r.get("user_id"), {"user_id": r.get("user_id"), "usd": 0.0, "calls": 0})
        u["usd"] += r.get("usd") or 0
        u["calls"] += 1
    for u in out.values():
        u["usd"] = round(u["usd"], 6)
    return sorted(out.values(), key=lambda u: u["usd"], reverse=True)


def of_job(job_id: str) -> dict:
    return summarize([r for r in entries() if r.get("job_id") == job_id])
