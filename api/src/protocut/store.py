"""Réglages et projets de Proto Cut, en fichiers JSON (pas de table : prototype isolé).

- Réglages : PROTO_CUT_DIR/settings.json. La clé Anthropic, les cookies et le proxy sont chiffrés (Fernet,
  ENCRYPTION_KEY, comme les clés BYOK) et ne ressortent jamais : l'API ne rend qu'un indice (« sk-ant-…a1b2 »).
- Interrupteur de récupération des streams de chaque chaîne Twitch (`twitch_fetch_off` : chaînes éteintes) dans les
  mêmes réglages, jamais rendu par `public_settings`.
- Projets : PROTO_CUT_DIR/jobs/<id>/job.json (+ fichiers du projet à côté). Écritures sous verrou (fcntl) : l'API
  (plusieurs workers) et le processus de travail écrivent le même fichier. Chaque projet a sa personne
  (`owner_user_id`) ; chacune garde ses N derniers projets, jamais élagués par ceux d'une autre.
- Limites des personnes qui ne sont pas admins de CM (réglages `guest_*`) : relevé PROTO_CUT_DIR/usage.jsonl (projets
  lancés, minutes de vidéo, appels de Claude à la demande, par personne et par jour de Paris), jamais effacé par la
  suppression d'un projet. Contrôle et écriture du relevé se font sous un seul verrou de fichier : deux requêtes
  simultanées (deux workers, ou deux requêtes d'un même worker) ne passent pas toutes les deux. Jamais d'`await` sous
  ce verrou : flock bloque le fil, une autre coroutine du même worker qui l'attendrait bloquerait la boucle.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import secrets
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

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
    "guest_projects_day": 3,     # limites des personnes qui ne sont pas admins de CM (« Limites des invités »)
    "guest_active": 1,
    "guest_minutes_day": 120,
    "guest_minutes_video": 60,
    "guest_claude_day": 20,
    "guest_keep": 10,
}
GUEST_LIMITS = ("guest_projects_day", "guest_active", "guest_minutes_day", "guest_minutes_video", "guest_claude_day",
                "guest_keep")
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


# --------------------------------------------------------------------------- Twitch : récupération des streams

def twitch_fetch_on(account_id: int) -> bool:
    """Récupération automatique des streams d'une chaîne Twitch : allumée tant que sa personne ne l'a pas éteinte."""
    return str(account_id) not in (raw_settings().get("twitch_fetch_off") or [])


def set_twitch_fetch(account_id: int, on: bool) -> None:
    config.ensure_dirs()
    with locked(config.SETTINGS_FILE):
        s = _read(config.SETTINGS_FILE, {})
        off = [x for x in s.get("twitch_fetch_off") or [] if x != str(account_id)]
        s["twitch_fetch_off"] = off if on else [*off, str(account_id)]
        _write(config.SETTINGS_FILE, s)


def forget_twitch_account(account_id: int) -> None:
    """Chaîne déconnectée : son interrupteur retiré. Rien n'est créé sur le disque s'il n'y a pas de réglages."""
    if not config.SETTINGS_FILE.exists():
        return
    with locked(config.SETTINGS_FILE):
        s = _read(config.SETTINGS_FILE, {})
        off = s.get("twitch_fetch_off") or []
        if str(account_id) in off:
            s["twitch_fetch_off"] = [x for x in off if x != str(account_id)]
            _write(config.SETTINGS_FILE, s)


# --------------------------------------------------------------------------- projets

def job_dir(job_id: str) -> Path:
    if not job_id or not all(c.isalnum() or c == "-" for c in job_id):
        raise KeyError(job_id)
    return config.JOBS / job_id


def job_file(job_id: str) -> Path:
    return job_dir(job_id) / "job.json"


STEPS = ["source", "download", "transcribe", "analyze", "render"]
BUSY = ("queued", "running")


def new_job(source: dict, options: dict, owner_user_id: Optional[int] = None, limits: Optional[dict] = None,
            duration: Optional[float] = None, chain: Optional[dict] = None) -> dict:
    """Crée le projet de `owner_user_id`. `limits` (personne qui n'est pas admin de CM, voir `limits()`) : projets du
    jour, projets en cours et minutes (`duration` en secondes, si connue) contrôlés et relevés sous le même verrou que
    la création ; QuotaError sinon, sans rien créer. `chain` : projet lancé par une automatisation (jobs.py)."""
    config.ensure_dirs()
    if limits is None:
        return _create(source, options, owner_user_id, config.KEEP_JOBS, chain=chain)
    with locked(_usage_file()):
        day = paris_day()
        used = usage(owner_user_id, day)
        if used["projects"] >= limits["projects_day"]:
            n = limits["projects_day"]
            raise QuotaError(f"Limite du jour atteinte : {n} projet{'s' if n > 1 else ''} par jour. De nouveau "
                             "possible demain.", "projects_day", next_midnight())
        if busy_count(owner_user_id) >= limits["active"]:
            raise QuotaError(_active_message(limits["active"]), "active")
        if duration:
            _check_minutes(used["by_job"], limits, duration)
        job = _create(source, options, owner_user_id, limits["keep"], limited=True, chain=chain)
        rows = [{"day": day, "user_id": owner_user_id, "kind": "project", "job_id": job["id"], "at": now()}]
        if duration:
            rows.append(_minutes_row(owner_user_id, day, job["id"], duration))
        _ledger_add(rows)
    return job


def _create(source: dict, options: dict, owner_user_id: Optional[int], keep: int, limited: bool = False,
            chain: Optional[dict] = None) -> dict:
    job_id = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    d = job_dir(job_id)
    d.mkdir(parents=True)
    job = {
        "id": job_id, "created_at": now(), "updated_at": now(), "heartbeat": now(),
        "status": "queued", "step": "source", "error": None, "message": "En file d'attente",
        "steps": {s: {"status": "todo", "progress": 0.0} for s in STEPS},
        "source": source, "options": options, "clips": [], "analysis": None, "usage": None,
        "owner_user_id": owner_user_id,
    }
    if limited:
        job["limited"] = True
    if chain:
        job["chain"] = chain
    _write(job_file(job_id), job)
    _prune(owner_user_id, config.KEEP_CHAIN_JOBS if chain else keep, bool(chain))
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


def _raw_jobs() -> list[dict]:
    if not config.JOBS.exists():
        return []
    out = []
    for d in config.JOBS.iterdir():
        if d.is_dir():
            j = _read(d / "job.json", None)
            if j:
                out.append(j)
    return out


def list_jobs(owner_user_id: Optional[int] = None, with_ownerless: bool = False) -> list[dict]:
    """Projets de `owner_user_id` (plus ceux sans propriétaire si `with_ownerless`), tous si `owner_user_id` est None,
    du plus récent au plus ancien."""
    out = []
    for raw in _raw_jobs():
        owner = raw.get("owner_user_id")
        if owner_user_id is not None and owner != owner_user_id and not (with_ownerless and owner is None):
            continue
        j = read_job(raw["id"])
        if j:
            out.append(j)
    return sorted(out, key=lambda j: j["created_at"], reverse=True)


def busy_count(owner_user_id: int, exclude: Optional[str] = None) -> int:
    """Projets en file ou en cours, dont ceux qui rendent leurs clips validés sans quitter l'éditeur (`render_active`
    avec un signe de vie récent : sinon le rendu est mort, la reprise le relancera)."""
    return sum(1 for j in _raw_jobs() if j.get("owner_user_id") == owner_user_id and j["id"] != exclude
               and (j.get("status") in BUSY or (j.get("status") == "review" and j.get("render_active")
                                                and now() - j.get("heartbeat", 0) <= STALE_AFTER)))


def delete_job(job_id: str) -> None:
    d = job_dir(job_id)
    if d.exists():
        shutil.rmtree(d)
    for extra in config.JOBS.glob(f"{job_id}/job.json.lock"):
        extra.unlink(missing_ok=True)


def _prune(owner_user_id: Optional[int], keep: int, chain: bool = False) -> None:
    """Garde les `keep` projets les plus récents de cette personne (les vidéos prennent de la place), comptés à part
    pour ceux faits à la main et ceux lancés par une automatisation (`chain`) ; un projet en file ou en cours n'est
    jamais effacé (son processus écrit dans le dossier)."""
    mine = sorted((j for j in _raw_jobs() if j.get("owner_user_id") == owner_user_id and bool(j.get("chain")) == chain),
                  key=lambda j: j.get("created_at", 0), reverse=True)
    for j in mine[keep:]:
        if j.get("status") not in BUSY:
            shutil.rmtree(job_dir(j["id"]), ignore_errors=True)


def read_json(job_id: str, name: str, default: Any = None) -> Any:
    return _read(job_dir(job_id) / name, default)


def write_json(job_id: str, name: str, data: Any) -> None:
    _write(job_dir(job_id) / name, data)


PARIS = ZoneInfo("Europe/Paris")


class QuotaError(Exception):
    """Limite atteinte : `message` en clair (la limite, et quand elle se libère), `limit` (clé de `limits()`),
    `retry_at` (secondes epoch de la libération ; None si elle dépend de la fin d'un projet ou ne se libère pas)."""

    def __init__(self, message: str, limit: str, retry_at: Optional[float] = None):
        super().__init__(message)
        self.message, self.limit, self.retry_at = message, limit, retry_at


def limits() -> dict:
    """{projects_day, active, minutes_day, minutes_video, claude_day, keep}, relus à chaque appel."""
    s = raw_settings()
    return {k[len("guest_"):]: int(s[k]) for k in GUEST_LIMITS}


def paris_day(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, PARIS).date().isoformat()


def next_midnight() -> float:
    d = datetime.now(PARIS).date() + timedelta(days=1)
    return datetime(d.year, d.month, d.day, tzinfo=PARIS).timestamp()


def _usage_file() -> Path:
    return config.ROOT / "usage.jsonl"


def _ledger() -> list[dict]:
    try:
        lines = _usage_file().read_text("utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _ledger_add(rows: list[dict]) -> None:
    """Sous le verrou du relevé. Les jours de plus de deux jours sont retirés (ils ne servent plus à aucune limite)."""
    oldest = paris_day(time.time() - 2 * 86400)
    keep = [r for r in _ledger() if r.get("day", "") >= oldest] + rows
    tmp = _usage_file().with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), "utf-8")
    os.replace(tmp, _usage_file())


def usage(user_id: int, day: Optional[str] = None) -> dict:
    """Relevé d'une personne pour un jour de Paris : {projects, minutes, claude, by_job: {projet: minutes}}. Les
    minutes d'un projet sont celles de son dernier relevé (durée lue au lancement, puis vérifiée au téléchargement)."""
    day = day or paris_day()
    projects = claude = 0
    by_job: dict[str, float] = {}
    for r in _ledger():
        if r.get("user_id") != user_id or r.get("day") != day:
            continue
        if r.get("kind") == "project":
            projects += 1
        elif r.get("kind") == "claude":
            claude += int(r.get("n") or 0)
        elif r.get("kind") == "minutes" and r.get("job_id"):
            by_job[r["job_id"]] = float(r.get("min") or 0)
    return {"projects": projects, "minutes": round(sum(by_job.values()), 1), "claude": max(claude, 0), "by_job": by_job}


def quota(user_id: int) -> dict:
    """Ce qui reste aujourd'hui à cette personne (écran Nouveau du site et de l'app)."""
    lim, u, busy = limits(), usage(user_id), busy_count(user_id)
    return {"limits": lim,
            "used": {"projects": u["projects"], "minutes": u["minutes"], "claude": u["claude"], "active": busy},
            "left": {"projects": max(0, lim["projects_day"] - u["projects"]),
                     "minutes": max(0.0, round(lim["minutes_day"] - u["minutes"], 1)),
                     "claude": max(0, lim["claude_day"] - u["claude"]), "active": max(0, lim["active"] - busy)},
            "resets_at": datetime.fromtimestamp(next_midnight(), PARIS).isoformat()}


def _active_message(n: int) -> str:
    return (f"Limite atteinte : {n} projet{'s' if n > 1 else ''} en file ou en cours à la fois. De nouveau possible "
            "dès la fin du projet en cours.")


def _minutes_row(user_id: int, day: str, job_id: str, seconds: float) -> dict:
    return {"day": day, "user_id": user_id, "kind": "minutes", "job_id": job_id, "min": round(seconds / 60, 1),
            "at": now()}


def _check_minutes(by_job: dict, lim: dict, seconds: float, exclude: Optional[str] = None) -> None:
    mins = round(seconds / 60, 1)
    if mins > lim["minutes_video"]:
        raise QuotaError(f"Vidéo trop longue ({mins:.0f} min) : {lim['minutes_video']} min au plus par vidéo.",
                         "minutes_video")
    used = sum(v for k, v in by_job.items() if k != exclude)
    if used + mins > lim["minutes_day"]:
        left = max(0.0, lim["minutes_day"] - used)
        raise QuotaError(f"Limite du jour atteinte : {lim['minutes_day']} min de vidéo par jour (il reste "
                         f"{left:.0f} min, cette vidéo en fait {mins:.0f}). De nouveau possible demain.",
                         "minutes_day", next_midnight())


def check_minutes(job_id: str, seconds: float) -> None:
    """Durée de la vidéo d'un projet limité (processus de travail) : 60 min au plus par vidéo et 120 min par jour
    (valeurs des réglages), comptées sur le jour du contrôle (un projet relancé un autre jour compte ce jour-là).
    Refus : QuotaError, et les minutes du projet sont relevées à 0 (une vidéo refusée ne compte pas). Projet d'un
    admin : rien."""
    j = raw_job(job_id)
    if not j or not j.get("limited") or not j.get("owner_user_id"):
        return
    owner, day, lim = j["owner_user_id"], paris_day(), limits()
    with locked(_usage_file()):
        try:
            _check_minutes(usage(owner, day)["by_job"], lim, seconds, exclude=job_id)
        except QuotaError:
            _ledger_add([_minutes_row(owner, day, job_id, 0)])
            raise
        _ledger_add([_minutes_row(owner, day, job_id, seconds)])


def download_cap(job_id: str) -> Optional[float]:
    """Durée (s) au-delà de laquelle le téléchargement d'un projet limité est refusé : minutes par vidéo, et ce qui
    reste des minutes du jour (sans celles déjà relevées pour ce projet). None pour le projet d'un admin."""
    j = raw_job(job_id)
    if not j or not j.get("limited") or not j.get("owner_user_id"):
        return None
    lim = limits()
    used = sum(v for k, v in usage(j["owner_user_id"])["by_job"].items() if k != job_id)
    return max(0.0, min(lim["minutes_video"], lim["minutes_day"] - used)) * 60


def _take_claude(user_id: int, lim: dict, calls: int = 1) -> None:
    n = lim["claude_day"]
    if usage(user_id)["claude"] + calls > n:
        raise QuotaError(f"Limite du jour atteinte : {n} appel{'s' if n > 1 else ''} de Claude par jour. De nouveau "
                         "possible demain.", "claude_day", next_midnight())
    _ledger_add([{"day": paris_day(), "user_id": user_id, "kind": "claude", "n": calls, "at": now()}])


def take_claude(user_id: int, lim: dict) -> None:
    """Un appel de Claude à la demande (idées de consignes, montage proposé, dérush d'une plage), relevé avant
    l'appel ; QuotaError au-delà de la limite du jour."""
    with locked(_usage_file()):
        _take_claude(user_id, lim)


def give_back_claude(user_id: int) -> None:
    """Appel relevé par `take_claude` mais raté : il ne compte pas."""
    with locked(_usage_file()):
        _ledger_add([{"day": paris_day(), "user_id": user_id, "kind": "claude", "n": -1, "at": now()}])


def start_limited(user_id: int, lim: dict, job_id: str, start: Callable[[], None], claude: int = 0) -> None:
    """Relance du projet `job_id` d'une personne limitée : refus si un autre de ses projets est en file ou en cours
    (et `claude` appels de Claude relevés, refus s'ils dépassent la limite du jour) ; `start()` est appelé sous le
    verrou, pour que le projet soit « en file » avant qu'une autre requête ne compte."""
    with locked(_usage_file()):
        if busy_count(user_id, exclude=job_id) >= lim["active"]:
            raise QuotaError(_active_message(lim["active"]), "active")
        if claude:
            _take_claude(user_id, lim, claude)
        try:
            start()
        except Exception:
            if claude:
                _ledger_add([{"day": paris_day(), "user_id": user_id, "kind": "claude", "n": -claude, "at": now()}])
            raise
