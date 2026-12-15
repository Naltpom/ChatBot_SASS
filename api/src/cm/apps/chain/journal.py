"""Valeurs gardées par le journal de Chain Maker (entrées et sorties d'étapes, variables d'une exécution, essais) :
bornées en taille, clés qui nomment un secret masquées. Contrat : docs/CM_CHAIN.md."""
from __future__ import annotations

import json
from typing import Any

VARS_MAX = 20_000
TEXT_MAX = 500
LIST_MAX = 50
SECRET_WORDS = ("token", "secret", "password", "passwd", "authorization", "bearer", "api_key", "signature", "cookie",
                "credential", "private_key")
TRUNCATED = {"truncated": True}


def _clip(value: Any) -> Any:
    if isinstance(value, str):
        return value[:TEXT_MAX]
    if isinstance(value, list):
        return [_clip(v) for v in value[:LIST_MAX]]
    if isinstance(value, dict):
        return {str(k)[:TEXT_MAX]: _clip(v) for k, v in list(value.items())[:LIST_MAX]}
    return value


def bounded(value: Any) -> Any:
    """Valeur JSON de VARS_MAX caractères au plus : textes et listes coupés, sinon TRUNCATED."""
    data = json.loads(json.dumps(value, default=str))
    if len(json.dumps(data)) <= VARS_MAX:
        return data
    data = _clip(data)
    return data if len(json.dumps(data)) <= VARS_MAX else dict(TRUNCATED)


def redact(value: Any) -> Any:
    """Valeur à montrer dans un journal ou un essai : toute clé qui nomme un secret (SECRET_WORDS) masquée."""
    if isinstance(value, dict):
        return {k: "***" if any(w in str(k).lower() for w in SECRET_WORDS) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
