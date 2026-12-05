"""Réglages et projets de Proto Cut, en fichiers JSON (pas de table : prototype isolé).

- Réglages : PROTO_CUT_DIR/settings.json. La clé Anthropic, les cookies et le proxy sont chiffrés (Fernet,
  ENCRYPTION_KEY, comme les clés BYOK) et ne ressortent jamais : l'API ne rend qu'un indice (« sk-ant-…a1b2 »).
- Projets : PROTO_CUT_DIR/jobs/<id>/job.json (+ fichiers du projet à côté). Écritures sous verrou (fcntl) : l'API
  (plusieurs workers) et le processus de travail écrivent le même fichier.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import config

DEFAULTS: dict[str, Any] = {
    "model": "claude-opus-5-5",          # sélection des meilleurs moments (la qualité compte)
    "model_suggest": "claude-haiku-5-5",  # idées de consignes (simple : le moins cher suffit)
    "model_montage": "claude-sonnet-5-5", # montage par calques (regarde des images : vision, bon rapport prix / qualité)
    "model_review": "claude-sonnet-5-5",  # réglages choisis par l'IA et relecture des clips rendus (images)
    "montage_auto": True,                 # chaque moment arrive déjà monté par l'IA (avec une clé Anthropic)
    "effort": "medium",
    "whisper_model": "base",
    "language": "auto",
    "max_source_min": config.MAX_SOURCE_MIN_DEFAULT,
    "clips": 0,          # 0 = Auto (selon la durée de la vidéo)
    "min_sec": 20,
    "max_sec": 60,
    "style": "karaoke",
    "layout": "auto",
    "instructions": "",
    "review": True,      # « Je valide avant » : s'arrêter sur l'éditeur avant le rendu (sinon tout automatique)
    "derush": "none",    # dérush des clips au lancement : none | light | normal | nervous (cuts.RHYTHMS)
    "sub_bottom": 0.71,  # bas des sous-titres, en part de la hauteur depuis le haut (au-dessus des boutons des applis)
    "sub_side": 0.14,    # marge gauche et droite des sous-titres, en part de la largeur (hors des boutons à droite)
    "hook_top": 0.13,    # haut de l'accroche, en part de la hauteur
    "pc_url": "",        # relais par le PC (scripts/relais_video.py de claude-cloud), ex. https://msi.tail99f7c7.ts.net
    "pc_always": False,  # vrai : toujours télécharger par le PC ; faux : seulement quand YouTube refuse le serveur
}
SECRET_FIELDS = ("anthropic_key", "cookies", "proxy", "pc_token")
STALE_AFTER = 120   # s sans signe de vie : projet « interrompu »


def now() -> float:
    return round(time.time(), 3)


@contextlib.contextmanager
def locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{path}.lock", "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- réglages

def _enc(v: str) -> str:
    from src.services.crypto import encrypt_secret
    return encrypt_secret(v) or ""


def _dec(v: Optional[str]) -> Optional[str]:
    if not v:
        return None
    from src.services.crypto import decrypt_secret
    return decrypt_secret(v)


def raw_settings() -> dict:
    return {**DEFAULTS, **_read(config.SETTINGS_FILE, {})}


def secret(name: str) -> Optional[str]:
    """Valeur en clair d'un secret (clé, cookies, proxy), pour le processus de travail seulement."""
    return _dec(raw_settings().get(name))


def hint(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return f"{value[:7]}…{value[-4:]}" if len(value) > 14 else "…"


def public_settings() -> dict:
    s = raw_settings()
    out = {k: s[k] for k in DEFAULTS}
    key = _dec(s.get("anthropic_key"))
    out.update({
        "has_key": bool(key), "key_hint": hint(key),
        "has_cookies": bool(s.get("cookies")), "has_proxy": bool(s.get("proxy")), "has_pc_token": bool(s.get("pc_token")),
        "models": config.MODELS_CLAUDE, "whisper_models": config.MODELS_WHISPER,
    })
    return out


def save_settings(patch: dict) -> dict:
    config.ensure_dirs()
    with locked(config.SETTINGS_FILE):
        s = _read(config.SETTINGS_FILE, {})
        for k, v in patch.items():
            if v is None:
                continue
            if k in SECRET_FIELDS:
                s[k] = _enc(v.strip()) if v.strip() else ""
            elif k in DEFAULTS:
                s[k] = v
        _write(config.SETTINGS_FILE, s)
    return public_settings()


# --------------------------------------------------------------------------- projets

def job_dir(job_id: str) -> Path:
    if not job_id or not all(c.isalnum() or c == "-" for c in job_id):
        raise KeyError(job_id)
    return config.JOBS / job_id


def job_file(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


STEPS = ["source", "download", "transcribe", "analyze", "render"]


def new_job(source: dict, options: dict) -> dict:
    config.ensure_dirs()
    job_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    d = job_dir(job_id)
    d.mkdir(parents=True)
    job = {
        "id": job_id, "created_at": now(), "updated_at": now(), "heartbeat": now(),
        "status": "queued", "step": "source", "error": None, "message": "En file d'attente",
        "steps": {s: {"status": "todo", "progress": 0.0} for s in STEPS},
        "source": source, "options": options, "clips": [], "analysis": None, "usage": None,
    }
    _write(job_file(job_id), job)
    _prune()
    return job


def read_job(job_id: str) -> Optional[dict]:
    try:
        job = _read(job_file(job_id), None)
    except KeyError:
        return None
    if job and job["status"] in ("running", "queued") and now() - job.get("heartbeat", 0) > STALE_AFTER:
        job["status"] = "interrupted"
        job["message"] = "Serveur redémarré : le projet reprend tout seul dans un instant."
    return job


def raw_job(job_id: str) -> Optional[dict]:
    """job.json tel qu'il est écrit (sans le statut « interrompu » calculé à la lecture)."""
    try:
        return _read(job_file(job_id), None)
    except KeyError:
        return None


def update_job(job_id: str, fn: Callable[[dict], None]) -> dict:
    path = job_file(job_id)
    with locked(path):
        job = _read(path, None)
        if job is None:
            raise KeyError(job_id)
        fn(job)
        job["updated_at"] = now()
        _write(path, job)
        return job


def patch_job(job_id: str, **fields) -> dict:
    return update_job(job_id, lambda j: j.update(fields))


def list_jobs() -> list[dict]:
    if not config.JOBS.exists():
        return []
    out = []
    for d in config.JOBS.iterdir():
        if d.is_dir() and (d / "job.json").exists():
            j = read_job(d.name)
            if j:
                out.append(j)
    return sorted(out, key=lambda j: j["created_at"], reverse=True)


def delete_job(job_id: str) -> None:
    d = job_dir(job_id)
    if d.exists():
        shutil.rmtree(d)
    for extra in config.JOBS.glob(f"{job_id}/job.json.lock"):
        extra.unlink(missing_ok=True)


def _prune() -> None:
    """Garde les KEEP_JOBS projets les plus récents (les vidéos prennent de la place)."""
    jobs = sorted((d for d in config.JOBS.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True)
    for d in jobs[config.KEEP_JOBS:]:
        shutil.rmtree(d, ignore_errors=True)


def read_json(job_id: str, name: str, default: Any = None) -> Any:
    return _read(job_dir(job_id) / name, default)


def write_json(job_id: str, name: str, data: Any) -> None:
    _write(job_dir(job_id) / name, data)
