"""API de Proto Cut (Clip Maker) : /api/cm/admin/proto-cut/…

Accès (docs/PROTO_CUT.md « Accès et limites ») : toute route demande l'app Clip (`app_clip`, session cm normale, sans la
re-vérification de l'administration ; 403 `clip_off`). La recherche, les tendances, la fiche d'un lien et tout
téléchargement d'internet demandent aussi « recherche et liens » (`clip_relay`, 403 `clip_relay_off`). Les réglages,
leurs essais et les dépenses sont réservés aux admins de CM (403 `admin_only`, 2FA de l'administration comprise).
Chacun ne voit que ses projets et ses imports (ceux d'un autre : 404 comme un id inexistant) ; les projets sans
propriétaire, aux seuls admins. Les personnes qui ne sont pas admins de CM ont des limites (429 `clip_quota`,
store.QuotaError) et ne donnent que des liens publics en https (422 sinon).

- `GET  /status`                        : outils présents (ffmpeg, yt-dlp, Whisper, OpenCV, SDK Anthropic).
- `GET  /settings` · `PUT /settings`    : réglages ; la clé Anthropic, les cookies et le proxy ne ressortent jamais.
- `POST /settings/test-key`             : vérifie la clé Anthropic enregistrée.
- `POST /settings/test-pc`              : le relais du PC répond-il (claude-cloud scripts/relais_video.py) ?
- `GET  /search?q=&sort=&cc=&duration=&upload=` : recherche YouTube (Creative Commons par défaut, triée par vues).
- `GET  /trending?region=FR&category=0&long_only=` : vidéos populaires du moment (API YouTube, chaîne connectée dans cm).
- `POST /probe {url}`                   : fiche d'une vidéo (vues, licence, moments les plus revus) sans la télécharger.
- `POST /suggestions {source, job_id?}` : idées de consignes pour Claude (titre, description, chapitres, miniature).
- `GET  /costs`                         : dépenses de Claude (total, par modèle, outil, jour, projet et personne).
- `POST /uploads {name,size}` → `PUT /uploads/{id}?offset=` (morceaux de 9 Mo au plus) : import d'un fichier.
- `POST /jobs {url | upload_id, …options}` : nouveau projet, lancé tout de suite.
- `GET  /jobs` · `GET /jobs/{id}` · `GET /jobs/{id}/transcript` · `DELETE /jobs/{id}`.
- `POST /jobs/{id}/retry` (reprend où il s'est arrêté) · `POST /jobs/{id}/analyze {…options}` (nouvelle sélection).
- `POST /jobs/{id}/clips {start,end,…}` (clip choisi à la main) · `PATCH /jobs/{id}/clips/{cid}` (re-rendu) ·
  `DELETE /jobs/{id}/clips/{cid}`.
- `POST /jobs/{id}/derush {start,end,derush,cuts?,title?,hook?}` : coupes du dérush d'une plage (clip créé ou non).
- `GET  /jobs/{id}/thumb.jpg` · `GET /jobs/{id}/clips/{cid}/{clip.mp4|poster.jpg|cover.jpg|hyperframes.zip}` (lecture
  par plages ; `cover.jpg` : miniature de la programmation automatique).
- `/twitch/*` : clips et streams d'une chaîne Twitch connectée, projets qui en partent (twitch_router.py).
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import importlib.util
import os
import secrets
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from src.core.database import get_db
from src.core.security import get_current_user
from src.models.cm_mobile import CmUserIdentity
from src.models.user import User
from src.services import cm_features, cm_identity, cm_launch, memberships, safe_fetch

from . import config, cuts, publications, render, store

router = APIRouter(prefix="/api/cm/admin/proto-cut", tags=["proto-cut"], dependencies=[Depends(cm_launch.gate)])


def _start_resumer() -> None:
    from . import pipeline
    pipeline.start_resumer()   # projets interrompus par un déploiement : repris tout seuls


_start_resumer()


class Person:
    """Personne qui a Clip. `admin` : admin de CM (réglages, aucune limite, projets sans propriétaire) ; `relay` :
    « recherche et liens »."""

    def __init__(self, user: User, admin: bool, relay: bool):
        self.user, self.admin, self.relay = user, admin, relay

    @property
    def id(self) -> int:
        return self.user.id

    def limits(self) -> Optional[dict]:
        return None if self.admin else store.limits()

    def owns(self, owner_user_id: Optional[int]) -> bool:
        return owner_user_id == self.user.id or (self.admin and owner_user_id is None)


def _refused(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


async def clip_person(user: User = Depends(get_current_user), db=Depends(get_db)) -> Person:
    """Un admin de CM a toujours Clip : l'app éteinte pour lui ne règle que son lanceur."""
    if await memberships.is_admin_db(db, user, "cm"):
        return Person(user, admin=True, relay=True)
    if cm_identity.blocked_until(await db.get(CmUserIdentity, user.id)) is not None:
        raise HTTPException(403, "age_blocked")
    cache: dict = {}
    if not await cm_features.has(db, user, "app_clip", cache):
        raise _refused(403, "clip_off", "Clip Maker n'est pas ouvert pour votre compte.")
    return Person(user, admin=False, relay=await cm_features.has(db, user, "clip_relay", cache))


def _relay_off() -> HTTPException:
    return _refused(403, "clip_relay_off", "La recherche et les liens ne sont pas ouverts pour votre compte : "
                                           "importez un fichier vidéo.")


async def relay_person(p: Person = Depends(clip_person)) -> Person:
    if not p.relay:
        raise _relay_off()
    return p


async def admin_person(request: Request, p: Person = Depends(clip_person), db=Depends(get_db)) -> Person:
    """Clip vérifié d'abord : une personne sans Clip reçoit `clip_off` partout, réglages compris. Puis admin de CM
    (403 `admin_only`) et 2FA de l'administration, comme `memberships.require_admin`."""
    if not p.admin:
        raise _refused(403, "admin_only", "Réservé aux admins de CM.")
    await memberships.enforce_admin_2fa(request, db, p.user)
    return p


Who = Depends(clip_person)
Relay = Depends(relay_person)
Admin = Depends(admin_person)

Style = Literal["karaoke", "pop", "sobre"]
Layout = Literal["auto", "center", "left", "right", "blur", "fixed", "track", "compose", "speaker"]
Rhythm = Literal["none", "light", "normal", "nervous"]   # dérush au lancement (cuts.RHYTHMS)


def _err(status: int, msg: str) -> HTTPException:
    return HTTPException(status, msg)


def _job_or_404(job_id: str, p: Person) -> dict:
    """Projet d'une autre personne : même réponse qu'un id inexistant."""
    try:
        job = store.read_job(job_id)
    except KeyError:
        job = None
    if not job or not p.owns(job.get("owner_user_id")):
        raise _err(404, "Projet introuvable.")
    return job


def _own_job_id(job_id: Optional[str], p: Person) -> Optional[str]:
    """Projet de la personne, sinon None (inexistant ou d'une autre : le coût n'est rattaché à rien)."""
    try:
        job = store.read_job(job_id) if job_id else None
    except KeyError:
        job = None
    return job["id"] if job and p.owns(job.get("owner_user_id")) else None


def _quota(e: store.QuotaError) -> HTTPException:
    at = datetime.fromtimestamp(e.retry_at, store.PARIS).isoformat() if e.retry_at else None
    return _refused(429, "clip_quota", e.message, limit=e.limit, retry_at=at)


def _busy(job: dict) -> bool:
    return job["status"] in ("queued", "running")


# --------------------------------------------------------------------------- état et réglages

@router.get("/status")
async def status(p: Person = Who):
    """Outils présents ; place sur le disque et dossier pour les admins seulement."""
    def has(mod: str) -> bool:
        return importlib.util.find_spec(mod) is not None
    tools = {"ffmpeg": shutil.which("ffmpeg") is not None, "yt_dlp": has("yt_dlp"), "deno": shutil.which("deno") is not None,
             "whisper": has("faster_whisper"), "opencv": has("cv2"), "anthropic": has("anthropic")}
    ready = all(v for k, v in tools.items() if k != "deno")
    if not p.admin:
        return {"tools": tools, "ready": ready}
    disk = None
    try:
        config.ensure_dirs()
        du = shutil.disk_usage(config.ROOT)
        disk = {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1)}
    except OSError:
        pass
    return {"tools": tools, "ready": ready, "disk": disk, "dir": str(config.ROOT)}


class SettingsIn(BaseModel):
    anthropic_key: Optional[str] = Field(None, max_length=300)
    cookies: Optional[str] = Field(None, max_length=200_000)
    proxy: Optional[str] = Field(None, max_length=500)
    model: Optional[str] = None
    model_suggest: Optional[str] = None
    model_montage: Optional[str] = None
    model_review: Optional[str] = None
    montage_auto: Optional[bool] = None
    effort: Optional[Literal["low", "medium", "high", "xhigh", "max"]] = None
    whisper_model: Optional[str] = None
    language: Optional[str] = Field(None, max_length=8)
    max_source_min: Optional[int] = Field(None, ge=1, le=240)
    clips: Optional[int] = Field(None, ge=0, le=15)   # 0 = Auto
    min_sec: Optional[int] = Field(None, ge=5, le=170)
    max_sec: Optional[int] = Field(None, ge=10, le=180)
    style: Optional[Style] = None
    layout: Optional[Layout] = None
    review: Optional[bool] = None
    derush: Optional[Rhythm] = None
    sub_bottom: Optional[float] = Field(None, ge=0.2, le=0.98)
    sub_side: Optional[float] = Field(None, ge=0, le=0.3)
    hook_top: Optional[float] = Field(None, ge=0, le=0.6)
    pc_url: Optional[str] = Field(None, max_length=300)
    pc_token: Optional[str] = Field(None, max_length=200)
    pc_always: Optional[bool] = None
    guest_projects_day: Optional[int] = Field(None, ge=1, le=50)
    guest_active: Optional[int] = Field(None, ge=1, le=5)
    guest_minutes_day: Optional[int] = Field(None, ge=1, le=1440)
    guest_minutes_video: Optional[int] = Field(None, ge=1, le=240)
    guest_claude_day: Optional[int] = Field(None, ge=0, le=500)
    guest_keep: Optional[int] = Field(None, ge=1, le=40)


# Réglages rendus à une personne qui n'est pas admin de CM : valeurs par défaut du lancement, rien sur les clés, les
# modèles, le relais du PC ni les limites (elles sont dans `quota`).
GUEST_SETTINGS = ("clips", "min_sec", "max_sec", "style", "layout", "language", "whisper_model", "review", "derush",
                  "montage_auto", "instructions", "sub_bottom", "sub_side", "hook_top", "max_source_min")


def _settings_out(p: Person) -> dict:
    if p.admin:
        out = store.public_settings()
    else:
        s = store.raw_settings()
        out = {k: s[k] for k in GUEST_SETTINGS}
        out["whisper_models"] = config.MODELS_WHISPER
    out["access"] = {"admin": p.admin, "relay": p.relay}
    out["quota"] = None if p.admin else store.quota(p.id)
    return out


@router.get("/settings")
async def get_settings(p: Person = Who):
    return _settings_out(p)


@router.put("/settings")
async def put_settings(body: SettingsIn, p: Person = Admin):
    patch = body.model_dump(exclude_none=True)
    for k in ("model", "model_suggest", "model_montage", "model_review"):
        if k in patch and patch[k] not in config.MODELS_CLAUDE:
            raise _err(422, "Modèle Claude inconnu.")
    if "whisper_model" in patch and patch["whisper_model"] not in config.MODELS_WHISPER:
        raise _err(422, "Modèle Whisper inconnu.")
    if patch.get("pc_url"):
        patch["pc_url"] = patch["pc_url"].strip().rstrip("/")
        if not patch["pc_url"].startswith("https://"):
            raise _err(422, "L'adresse du PC commence par https:// (tunnel du serveur de voix).")
    key = (patch.get("anthropic_key") or "").strip()
    if key and not key.startswith("sk-ant-"):
        raise _err(422, "Une clé Anthropic commence par « sk-ant- ».")
    store.save_settings(patch)
    return _settings_out(p)


@router.post("/settings/test-key")
async def test_key(p: Person = Admin):
    key = store.secret("anthropic_key")
    if not key:
        return {"ok": False, "error": "Aucune clé enregistrée."}
    from . import analyze
    return await asyncio.to_thread(analyze.test_key, key, store.raw_settings().get("model") or "claude-opus-5-5")


@router.post("/settings/test-pc")
async def test_pc(p: Person = Admin):
    """Le PC répond-il, avec yt-dlp, ffmpeg et Deno ?"""
    from . import source
    try:
        r = await asyncio.to_thread(source.pc_ping)
    except source.SourceError as e:
        return {"ok": False, "error": str(e)}
    missing = [n for n, k in (("yt-dlp", "yt_dlp"), ("ffmpeg", "ffmpeg"), ("Deno", "deno")) if not r.get(k)]
    return {"ok": not missing or missing == ["Deno"], "yt_dlp": r.get("yt_dlp"), "missing": missing}


# --------------------------------------------------------------------------- recherche et fiche

@router.get("/search")
async def search(q: str = Query(..., min_length=1, max_length=200),
                 sort: Literal["views", "relevance", "date"] = "views", cc: bool = True,
                 duration: Literal["any", "short", "medium", "long"] = "any",
                 upload: Literal["any", "today", "week", "month", "year"] = "any",
                 p: Person = Relay):
    from . import source
    try:
        return {"items": await asyncio.to_thread(source.search, q, sort, cc, duration, upload)}
    except source.SourceError as e:
        raise _err(502, str(e))


_TRENDING_CACHE: dict[tuple, tuple[float, list]] = {}


@router.get("/trending")
async def trending(region: str = Query("FR", pattern="^[A-Z]{2}$"), category: str = Query("0", pattern="^[0-9]{1,3}$"),
                   long_only: bool = True, p: Person = Relay, db=Depends(get_db)):
    """Vidéos populaires du moment sur YouTube (classement « mostPopular » de l'API YouTube Data, 1 unité de quota),
    lues avec la connexion d'une chaîne YouTube de la personne dans cm. Gardées 30 min."""
    import time as _time
    from sqlalchemy import select
    from src.models.youtube import YouTubeAccount
    from src.services import youtube_service as yt
    key = (region, category, long_only)
    hit = _TRENDING_CACHE.get(key)
    if hit and _time.time() - hit[0] < 1800:
        return {"items": hit[1]}
    accs = (await db.execute(select(YouTubeAccount).where(
        YouTubeAccount.owner_user_id == p.id, YouTubeAccount.revoked_at.is_(None),
        YouTubeAccount.needs_reconnect.is_(False)))).scalars().all()
    if not accs:
        raise _err(409, "Connectez une chaîne YouTube dans cm (Comptes) pour voir les tendances.")
    try:
        token = await yt.valid_access_token(db, accs[0])
        items = await yt.most_popular(token, region, category)
    except yt.ReconnectRequired:
        raise _err(409, "La connexion de votre chaîne YouTube a expiré : reconnectez-la dans Comptes.")
    except yt.YouTubeError as e:
        raise _err(502, e.describe())
    if long_only:
        items = [i for i in items if (i.get("duration") or 0) >= 240]
    _TRENDING_CACHE[key] = (_time.time(), items)
    return {"items": items}


class ProbeIn(BaseModel):
    url: str = Field(..., min_length=8, max_length=1000)


@router.post("/probe")
async def probe(body: ProbeIn, p: Person = Relay):
    from . import source
    await _public_url(body.url.strip(), p)
    try:
        return await asyncio.to_thread(source.probe, body.url.strip(), not p.admin)
    except source.SourceError as e:
        raise _err(422, str(e))


async def _public_url(url: str, p: Person) -> None:
    """Lien donné par une personne qui n'est pas admin de CM : refusé (422) avant tout appel à yt-dlp ou au relais du
    PC s'il n'est pas en https ou ne mène pas qu'à des adresses publiques (réseau du serveur, métadonnées du cloud)."""
    if p.admin:
        return
    try:
        await safe_fetch.resolve_public_ip(url)
    except safe_fetch.FetchError:
        raise _err(422, "Lien refusé : collez l'adresse publique d'une vidéo, en https://.")


class SuggestIn(BaseModel):
    source: dict
    job_id: Optional[str] = Field(None, max_length=40)   # « Nouvelle sélection » d'un projet : coût rattaché au projet


@router.post("/suggestions")
async def suggestions(body: SuggestIn, p: Person = Who):
    """Idées de consignes pour Claude, d'après le titre, la description, les chapitres et la miniature de la vidéo."""
    from . import analyze
    key = store.secret("anthropic_key")
    if not key:
        raise _err(409, "Ajoutez une clé Anthropic dans les réglages pour avoir des idées de consignes.")
    job_id = _own_job_id(body.job_id, p)
    src = {k: body.source.get(k) for k in ("title", "channel", "duration", "views", "tags", "chapters", "description", "thumbnail")}
    from . import costs
    model = store.raw_settings().get("model_suggest") or "claude-haiku-5-5"
    async with _claude_call(p):
        try:
            items, usage = await asyncio.to_thread(analyze.suggest_instructions, key, model, src)
        except analyze.AnalyzeError as e:
            raise _err(502, str(e))
    entry = costs.record("idees", usage, job_id, p.id)
    return {"items": items, "cost": _cost_out(entry, p)}


def _cost_out(entry: dict, p: Person) -> dict:
    """L'id sert à rattacher le coût au projet lancé ensuite (`cost_ids`) ; le montant n'est montré qu'aux admins."""
    if not p.admin:
        return {"id": entry["id"]}
    return {"id": entry["id"], "usd": entry["usd"], "model": entry["model"]}


@contextlib.asynccontextmanager
async def _claude_call(p: Person):
    """Appel de Claude à la demande d'une personne limitée : relevé avant l'appel (429 au-delà de la limite du jour,
    Claude jamais appelé), rendu s'il échoue."""
    lim = p.limits()
    if lim is None:
        yield
        return
    try:
        store.take_claude(p.id, lim)
    except store.QuotaError as e:
        raise _quota(e)
    try:
        yield
    except Exception:
        store.give_back_claude(p.id)
        raise


@router.get("/costs")
async def get_costs(p: Person = Admin, db=Depends(get_db)):
    """Dépenses de Claude : total, par modèle, par outil, par jour (30 derniers jours), par projet et par personne."""
    import time as _time
    from . import costs
    rows = costs.entries()
    titles = {j["id"]: j["source"].get("title") or j["source"].get("url") for j in store.list_jobs()}
    by_job: dict = {}
    for r in rows:
        if r.get("job_id"):
            by_job.setdefault(r["job_id"], []).append(r)
    days: dict = {}
    for r in rows:
        if r.get("at", 0) > _time.time() - 30 * 86400:
            d = _time.strftime("%Y-%m-%d", _time.localtime(r["at"]))
            days[d] = round(days.get(d, 0) + (r.get("usd") or 0), 6)
    users = costs.by_user(rows)
    ids = [u["user_id"] for u in users if u["user_id"] is not None]
    names = {}
    if ids:
        names = {i: (n, e) for i, n, e in (await db.execute(select(User.id, User.name, User.email)
                                                            .where(User.id.in_(ids)))).all()}
    for u in users:
        u["name"], u["email"] = names.get(u["user_id"], (None, None))
    return {"total": costs.summarize(rows), "tools": costs.TOOLS, "days": days,
            "jobs": sorted(({"id": k, "title": titles.get(k), **costs.summarize(v)} for k, v in by_job.items()),
                           key=lambda x: x["id"], reverse=True)[:50],
            "users": users}


# --------------------------------------------------------------------------- import de fichier

class UploadIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    size: int = Field(..., gt=0)


def _upload_dir(uid: str, p: Person) -> Path:
    """Import d'une autre personne : même réponse qu'un id inexistant. Import sans propriétaire : admins seulement."""
    d = config.UPLOADS / uid
    if not uid.isalnum() or not (d / "meta").exists():
        raise _err(404, "Import introuvable.")
    owner = (d / "owner").read_text("utf-8").strip() if (d / "owner").exists() else ""
    if not p.owns(int(owner) if owner.isdigit() else None):
        raise _err(404, "Import introuvable.")
    return d


OPEN_UPLOADS = 2     # imports pas finis à la fois, pour une personne qui n'est pas admin de CM
UPLOAD_TTL = 86400   # s sans morceau reçu : import (fini ou non) qu'aucun projet n'utilise, effacé


def _prune_uploads() -> None:
    """Sous le verrou des imports. Un import lancé reste là jusqu'au téléchargement de son projet (qui le déplace)."""
    used = {j["source"].get("upload_id") for j in store.list_jobs()}
    for d in config.UPLOADS.iterdir():
        try:
            idle = time.time() - (d / "data").stat().st_mtime
        except OSError:
            continue
        if idle > UPLOAD_TTL and d.name not in used:
            shutil.rmtree(d, ignore_errors=True)


def _open_uploads(user_id: int) -> int:
    n = 0
    for d in config.UPLOADS.iterdir():
        try:
            if (d / "owner").read_text("utf-8").strip() != str(user_id):
                continue
            size = int((d / "meta").read_text("utf-8").split("\n")[0])
            done = (d / "data").stat().st_size >= size
        except (OSError, ValueError):
            continue
        n += not done
    return n


@router.post("/uploads")
async def new_upload(body: UploadIn, p: Person = Who):
    if body.size > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise _err(413, f"Fichier trop lourd ({config.MAX_UPLOAD_MB} Mo au plus).")
    config.ensure_dirs()
    with store.locked(config.UPLOADS / ".new"):
        _prune_uploads()
        if not p.admin and _open_uploads(p.id) >= OPEN_UPLOADS:
            raise _refused(429, "clip_quota", f"Limite atteinte : {OPEN_UPLOADS} imports en cours à la fois. Finissez-en un "
                                              "(un import sans envoi depuis un jour est effacé) avant d'en commencer un autre.",
                           limit="uploads", retry_at=None)
        uid = secrets.token_hex(8)
        d = config.UPLOADS / uid
        d.mkdir()
        (d / "data").touch()
        (d / "meta").write_text(f"{body.size}\n{os.path.basename(body.name)}", "utf-8")
        (d / "owner").write_text(str(p.id), "utf-8")
    return {"upload_id": uid, "chunk": config.CHUNK_MAX_BYTES}


@router.get("/uploads/{uid}")
async def upload_state(uid: str, p: Person = Who):
    """Octets déjà reçus : le téléphone reprend l'import là, après une coupure (redémarrage du serveur)."""
    d = _upload_dir(uid, p)
    size = int((d / "meta").read_text("utf-8").split("\n")[0])
    return {"received": (d / "data").stat().st_size, "size": size}


@router.put("/uploads/{uid}")
async def put_chunk(uid: str, request: Request, offset: int = Query(..., ge=0), p: Person = Who):
    d = _upload_dir(uid, p)
    size = int((d / "meta").read_text("utf-8").split("\n")[0])
    body = await request.body()
    if len(body) > config.CHUNK_MAX_BYTES:
        raise _err(413, "Morceau trop gros.")
    path = d / "data"
    cur = path.stat().st_size
    if offset > cur:
        raise _err(409, f"Morceau manquant (reçu {cur} octets).")
    received = offset + len(body)
    if received > size:
        raise _err(413, "Plus d'octets que prévu.")
    with open(path, "r+b") as fh:   # renvoi d'un morceau déjà reçu : on réécrit à partir de son début
        fh.truncate(offset)
        fh.seek(offset)
        fh.write(body)
    return {"received": received, "complete": received == size}


# --------------------------------------------------------------------------- projets

class Options(BaseModel):
    review: Optional[bool] = None                    # s'arrêter sur l'éditeur avant le rendu
    clips: Optional[int] = Field(None, ge=0, le=15)   # 0 = Auto
    min_sec: Optional[int] = Field(None, ge=5, le=170)
    max_sec: Optional[int] = Field(None, ge=10, le=180)
    style: Optional[Style] = None
    layout: Optional[Layout] = None
    language: Optional[str] = Field(None, max_length=8)
    whisper_model: Optional[str] = None
    model: Optional[str] = None
    instructions: Optional[str] = Field(None, max_length=1000)
    montage: Optional[Literal["ai", "simple"]] = None          # « Clips + montage par l'IA » ou « Clips seulement »
    montage_instructions: Optional[str] = Field(None, max_length=800)
    auto_settings: Optional[bool] = None   # réglages de chaque clip choisis par l'IA (avec « Clips + montage »)
    auto_schedule: Optional[dict] = None   # programmation automatique (autoschedule.check), avec auto_settings
    derush: Optional[Rhythm] = None        # dérush de chaque moment trouvé


class JobIn(Options):
    cost_ids: Optional[list[str]] = Field(None, max_length=20)   # idées de consignes demandées sur la fiche de lancement
    url: Optional[str] = Field(None, max_length=1000)
    upload_id: Optional[str] = Field(None, max_length=40)
    source: Optional[dict] = None   # fiche déjà lue par /probe (évite une seconde lecture)


def _options(o: Options, p: Person) -> dict:
    s = store.raw_settings()
    out = {k: s.get(k) for k in ("clips", "min_sec", "max_sec", "style", "layout", "language", "whisper_model", "instructions", "review",
                                 "derush")}
    out["model"] = s.get("model")
    out["montage"] = "ai" if s.get("montage_auto") else "simple"
    out.update(o.model_dump(exclude_none=True, exclude={"url", "upload_id", "source", "cost_ids", "auto_schedule"}))
    if not p.admin:
        out["model"] = s.get("model")   # le modèle de Claude (son coût) reste celui des réglages
    _auto_settings(out, o.montage)
    if out["min_sec"] >= out["max_sec"]:
        raise _err(422, "La durée minimale doit être plus petite que la durée maximale.")
    if out.get("whisper_model") not in config.MODELS_WHISPER:
        out["whisper_model"] = "base"
    if out.get("model") not in config.MODELS_CLAUDE:
        out["model"] = "claude-opus-5-5"
    return out


async def _auto_schedule(db, user: User, opts: dict, raw: Optional[dict]) -> None:
    """Programmation automatique vérifiée (422 avec le message), seulement avec les réglages choisis par l'IA. Comptes
    et espace contrôlés pour `user` comme POST /posts : Clip Maker n'ajoute aucun droit de publier."""
    from . import autoschedule
    if raw is None:
        return
    if not opts.get("auto_settings"):
        raise _err(422, "La programmation automatique va avec « Clips + montage » (réglages choisis par l'IA).")
    try:
        opts["auto_schedule"] = await autoschedule.check(db, user, raw)
    except autoschedule.Invalid as e:
        raise _err(422, str(e))


def _auto_settings(opts: dict, montage: Optional[str]) -> None:
    """Réglages choisis par l'IA : il faut une clé Anthropic et le mode « Clips + montage ». Nombre de clips et durées
    laissés à l'IA (analyze.AUTO_MIN_SEC à AUTO_MAX_SEC) ; style et cadrage des options ne servent plus que de repli."""
    if not opts.get("auto_settings"):
        opts.pop("auto_settings", None)
        return
    if not store.secret("anthropic_key"):
        raise _err(422, "Ajoutez une clé Anthropic dans les réglages pour que l'IA choisisse les réglages.")
    if montage == "simple":
        raise _err(422, "Les réglages choisis par l'IA vont avec « Clips + montage ».")
    from . import analyze
    opts.update(montage="ai", clips=0, min_sec=analyze.AUTO_MIN_SEC, max_sec=analyze.AUTO_MAX_SEC)


SOURCE_KEYS = ("url", "id", "extractor", "title", "channel", "duration", "views", "likes", "comments", "upload_date",
               "license", "language", "thumbnail", "heatmap", "peaks", "chapters", "description", "tags")


def _upload_duration(path: Path) -> Optional[float]:
    """Durée d'un fichier importé (ffprobe), None si illisible : le téléchargement la vérifiera."""
    try:
        return render.probe_media(path)["duration"] or None
    except (render.RenderError, OSError, ValueError):
        return None


@router.post("/jobs")
async def create_job(body: JobIn, p: Person = Who, db=Depends(get_db)):
    from . import pipeline
    if body.url and not p.relay:
        raise _relay_off()
    if body.url:
        await _public_url(body.url.strip(), p)
    opts = _options(body, p)
    await _auto_schedule(db, p.user, opts, body.auto_schedule)
    upload = None
    duration = None
    if body.upload_id:
        d = _upload_dir(body.upload_id, p)
        size, name = (d / "meta").read_text("utf-8").split("\n", 1)
        if (d / "data").stat().st_size != int(size):
            raise _err(409, "Import incomplet.")
        upload = {"upload_id": body.upload_id, "file_name": name}
        if not p.admin:
            duration = await asyncio.to_thread(_upload_duration, d / "data")
    if body.url:
        # Lien (fiche YouTube : vues, courbe d'audience…) ; avec un fichier importé, c'est lui qui sert de vidéo.
        source = {"kind": "url", "url": body.url.strip(), **(upload or {})}
        if body.source and body.source.get("url") == body.url.strip():
            sheet = {k: body.source.get(k) for k in SOURCE_KEYS if k in body.source}
            if not p.admin:
                # Durée d'une personne limitée lue par le serveur seulement : fiche relue à l'étape « source »
                # (yt-dlp ou relais), ou fichier importé (ffprobe ci-dessus).
                sheet.pop("duration", None)
            source.update(sheet, probed=p.admin or bool(upload))
    elif upload:
        source = {"kind": "upload", **upload, "title": os.path.splitext(upload["file_name"])[0], "license": "Fichier importé"}
    else:
        raise _err(422, "Donnez un lien ou un fichier.")
    try:
        job = store.new_job(source, opts, owner_user_id=p.id, limits=p.limits(), duration=duration)
    except store.QuotaError as e:
        raise _quota(e)
    # Repères de vues (médianes des comptes connectés à cm) : pour les vues estimées de chaque clip (kpis.py).
    from . import kpis
    store.patch_job(job["id"], baselines=await kpis.baselines(db, user_id=p.id))
    if body.cost_ids:
        from . import costs
        costs.attach(body.cost_ids, job["id"], p.id)
    pipeline.launch(job["id"])
    from . import notify
    notify.send(store.raw_job(job["id"]) or {}, "started")
    return await _job_out(db, store.read_job(job["id"]), p)


def _summary(j: dict) -> dict:
    s = j["source"]
    return {"id": j["id"], "created_at": j["created_at"], "status": j["status"], "step": j["step"], "message": j.get("message"),
            "title": s.get("title") or s.get("url"), "channel": s.get("channel"), "duration": s.get("duration"),
            "url": s.get("url"), "video_id": s.get("id"),   # pour relier les résultats de recherche à leur projet
            "thumbnail": s.get("thumbnail"), "has_thumb": (store.job_dir(j["id"]) / "thumb.jpg").exists(),
            "clips": len(j.get("clips") or []), "done": sum(1 for c in j.get("clips") or [] if c.get("status") == "done"),
            "progress": _progress(j), "publications": publications.summary_counts(j)}


async def _job_out(db, job: dict, p: Person) -> dict:
    """Projet rendu par l'API : état de publication de chaque clip ajouté à la réponse, jamais au fichier. Les coûts
    (en $, jetons) ne sont rendus qu'aux admins."""
    await publications.attach(db, [job])
    if not p.admin:
        job.pop("usage", None)
        job.pop("costs", None)
    return job


def _progress(j: dict) -> float:
    w = {"source": 0.03, "download": 0.17, "transcribe": 0.4, "analyze": 0.1, "render": 0.3}
    return round(sum(w[k] * (1.0 if v["status"] == "done" else v.get("progress", 0.0) if v["status"] == "running" else 0.0)
                     for k, v in j["steps"].items()), 3)


@router.get("/jobs")
async def list_jobs(p: Person = Who, db=Depends(get_db)):
    jobs = store.list_jobs(p.id, with_ownerless=p.admin)
    await publications.attach(db, jobs)
    return {"items": [_summary(j) for j in jobs]}


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, p: Person = Who, db=Depends(get_db)):
    from . import kpis
    j = _job_or_404(job_id, p)
    if "baselines" not in j and j.get("clips"):
        # Projet d'avant les vues estimées : repères lus une fois, gardés dans le projet.
        b = await kpis.baselines(db, user_id=j.get("owner_user_id") or p.id)
        store.patch_job(job_id, baselines=b)
        j["baselines"] = b
    if any("kpis" not in c or "montage_kpi" not in c for c in j.get("clips") or []):
        kpis.attach(j, j.get("baselines"))     # anciens projets : notes calculées à la lecture
    j["progress"] = _progress(j)
    j["has_thumb"] = (store.job_dir(job_id) / "thumb.jpg").exists()
    from . import costs
    j["costs"] = costs.of_job(job_id)
    return await _job_out(db, j, p)


@router.get("/jobs/{job_id}/transcript")
async def get_transcript(job_id: str, p: Person = Who):
    _job_or_404(job_id, p)
    tr = store.read_json(job_id, "transcript.json", None)
    if not tr:
        raise _err(404, "Pas encore de transcription.")
    return {"language": tr.get("language"), "duration": tr.get("duration"), "model": tr.get("model"), "segments": tr["segments"]}


@router.delete("/jobs/{job_id}")
async def delete_job(job_id: str, p: Person = Who):
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet en cours : attendez la fin ou qu'il soit interrompu.")
    store.delete_job(job_id)
    return {"ok": True}


def _start(p: Person, job_id: str, start, claude: int = 0) -> None:
    """Relance ou rendu d'un projet : pour une personne limitée, refus si un autre de ses projets est en file ou en
    cours, ou si les `claude` appels de Claude qu'il fera dépassent la limite du jour."""
    lim = p.limits()
    if lim is None:
        start()
        return
    try:
        store.start_limited(p.id, lim, job_id, start, claude=claude)
    except store.QuotaError as e:
        raise _quota(e)


@router.post("/jobs/{job_id}/retry")
async def retry(job_id: str, p: Person = Who, db=Depends(get_db)):
    """Le téléchargement d'un lien pas encore fini passe par internet : « recherche et liens » demandée."""
    from . import pipeline
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet déjà en cours.")
    if j["source"].get("kind") == "url" and j["steps"]["download"]["status"] != "done":
        if not p.relay:
            raise _relay_off()
        await _public_url(j["source"]["url"], p)
    _start(p, job_id, lambda: pipeline.launch(job_id, "full"))
    return await _job_out(db, store.read_job(job_id), p)


@router.post("/jobs/{job_id}/analyze")
async def reanalyze(job_id: str, body: Options, p: Person = Who, db=Depends(get_db)):
    """Nouvelle sélection : compte comme un appel de Claude à la demande pour une personne limitée."""
    from . import pipeline
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet déjà en cours.")
    if j["steps"]["transcribe"]["status"] != "done":
        raise _err(409, "La transcription n'est pas finie.")
    opts = {**j["options"], **body.model_dump(exclude_none=True, exclude={"auto_schedule"})}
    if not p.admin:
        opts["model"] = j["options"].get("model")
    _auto_settings(opts, body.montage or (None if body.auto_settings else opts.get("montage")))
    if opts["min_sec"] >= opts["max_sec"]:
        raise _err(422, "La durée minimale doit être plus petite que la durée maximale.")
    # Une fiche qui envoie auto_settings envoie aussi la case de programmation (absente = décochée) ; sans
    # auto_settings, la programmation du projet est gardée.
    if body.auto_settings is not None:
        opts.pop("auto_schedule", None)
    await _auto_schedule(db, p.user, opts, body.auto_schedule)
    if not opts.get("auto_settings"):
        opts.pop("auto_schedule", None)

    def start() -> None:
        store.patch_job(job_id, options=opts)
        pipeline.launch(job_id, "analyze")
    _start(p, job_id, start, claude=1 if store.secret("anthropic_key") else 0)
    return await _job_out(db, store.read_job(job_id), p)


class Target(BaseModel):
    t: float = Field(..., ge=0)
    x: float = Field(..., ge=0, le=1)
    y: float = Field(..., ge=0, le=1)
    w: float = Field(0.18, gt=0, le=1)
    h: float = Field(0.3, gt=0, le=1)


class DerushIn(BaseModel):
    rhythm: Literal["none", "light", "normal", "nervous", "custom"]
    silence_min: Optional[float] = Field(None, ge=cuts.SILENCE_RANGE[0], le=cuts.SILENCE_RANGE[1])
    breath: Optional[float] = Field(None, ge=cuts.BREATH_RANGE[0], le=cuts.BREATH_RANGE[1])
    fillers: Optional[bool] = None
    false_starts: Optional[bool] = None
    off_topic: Optional[bool] = None
    keep_reactions: Optional[bool] = None


class CutIn(BaseModel):
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)
    kind: Literal["silence", "filler", "false_start", "off_topic"]
    reason: str = Field("", max_length=300)
    active: bool = True


class ClipIn(BaseModel):
    start: Optional[float] = Field(None, ge=0)
    end: Optional[float] = Field(None, gt=0)
    title: Optional[str] = Field(None, max_length=120)
    hook: Optional[str] = Field(None, max_length=90)
    caption: Optional[str] = Field(None, max_length=2200)
    hashtags: Optional[list[str]] = Field(None, max_length=10)
    style: Optional[Style] = None
    layout: Optional[Layout] = None
    crop_x: Optional[float] = Field(None, ge=0, le=1)        # cadrage « fixed »
    target: Optional[Target] = None                           # cadrage « track »
    sub_bottom: Optional[float] = Field(None, ge=0.2, le=0.98)
    hook_top: Optional[float] = Field(None, ge=0, le=0.6)
    composition: Optional[dict] = None                        # mise en page par calques (compose.py), cadrage « compose »
    derush: Optional[DerushIn] = None                         # absent : celui du serveur est gardé
    cuts: Optional[list[CutIn]] = Field(None, max_length=cuts.MAX_CUTS)   # absent : gardées ; [] : effacées


def _check_bounds(j: dict, start: float, end: float) -> None:
    dur = j["source"].get("duration") or (j.get("media") or {}).get("duration") or 0
    if end - start < 3 or end - start > 180:
        raise _err(422, "Un clip dure entre 3 secondes et 3 minutes.")
    if dur and end > dur + 0.5:
        raise _err(422, "La fin dépasse la durée de la vidéo.")


def _check_cuts(clip: dict) -> None:
    try:
        cuts.normalize_clip(clip)
    except cuts.CutsError as e:
        raise _err(422, str(e))


@router.post("/jobs/{job_id}/clips")
async def add_clip(job_id: str, body: ClipIn, p: Person = Who, db=Depends(get_db)):
    from . import pipeline
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet déjà en cours.")
    if body.start is None or body.end is None:
        raise _err(422, "Donnez le début et la fin.")
    if j["steps"]["transcribe"]["status"] != "done":
        raise _err(409, "La transcription n'est pas finie.")
    _check_bounds(j, body.start, body.end)
    ids = [int(c["id"][1:]) for c in j.get("clips") or [] if c["id"][1:].isdigit()]
    cid = f"c{max(ids, default=0) + 1}"
    clip = {"id": cid, "start": round(body.start, 2), "end": round(body.end, 2), "title": body.title or "Clip à la main",
            "hook": body.hook or "", "reason": "Choisi à la main", "score": None, "caption": body.caption or "",
            "hashtags": [], "status": "todo", "manual": True,
            "style": body.style or j["options"].get("style") or "karaoke", "layout": body.layout or j["options"].get("layout") or "auto",
            "created_at": store.now()}

    def start() -> None:
        store.update_job(job_id, lambda jj: jj["clips"].append(clip))
        pipeline.launch(job_id, f"render:{cid}")
    _start(p, job_id, start)
    return await _job_out(db, store.read_job(job_id), p)


@router.patch("/jobs/{job_id}/clips/{cid}")
async def edit_clip(job_id: str, cid: str, body: ClipIn, p: Person = Who, db=Depends(get_db)):
    from . import pipeline
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet déjà en cours.")
    clip = next((c for c in j.get("clips") or [] if c["id"] == cid), None)
    if not clip:
        raise _err(404, "Clip introuvable.")
    patch = body.model_dump(exclude_none=True)
    start, end = patch.get("start", clip["start"]), patch.get("end", clip["end"])
    _check_bounds(j, start, end)
    if "composition" in patch:
        patch["composition"] = _check_composition(patch["composition"])
    merged = {**clip, **patch}
    _check_cuts(merged)
    patch.update({k: merged[k] for k in ("derush", "cuts") if k in merged})   # coupes ramenées aux nouvelles bornes
    visual = any(k in patch and patch[k] != clip.get(k) for k in VISUAL)

    def fn(jj: dict) -> None:
        for c in jj["clips"]:
            if c["id"] == cid:
                c.update(patch)
                if visual:
                    c["status"] = "todo"

    def apply() -> None:
        store.update_job(job_id, fn)
        if visual:
            pipeline.launch(job_id, f"render:{cid}")
    if visual:
        _start(p, job_id, apply)
    else:
        apply()
    return await _job_out(db, store.read_job(job_id), p)


@router.delete("/jobs/{job_id}/clips/{cid}")
async def delete_clip(job_id: str, cid: str, p: Person = Who, db=Depends(get_db)):
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet en cours.")
    store.update_job(job_id, lambda jj: jj.update(clips=[c for c in jj["clips"] if c["id"] != cid]))
    shutil.rmtree(store.job_dir(job_id) / "clips" / cid, ignore_errors=True)
    return await _job_out(db, store.read_job(job_id), p)


# --------------------------------------------------------------------------- éditeur (mode « Je valide avant »)

class DraftClip(ClipIn):
    id: Optional[str] = Field(None, max_length=10)
    reason: Optional[str] = Field(None, max_length=500)
    score: Optional[int] = None


class DraftIn(BaseModel):
    clips: list[DraftClip] = Field(..., max_length=30)


VISUAL = ("start", "end", "hook", "style", "layout", "crop_x", "target", "sub_bottom", "hook_top", "composition", "derush", "cuts")
LOCKED = ("todo", "running")      # clip validé, en file ou en rendu : l'éditeur ne peut plus le changer


def _merge_clip(j: dict, old: Optional[dict], c: DraftClip, cid: str, strict: bool) -> dict:
    """Clip de l'éditeur fusionné avec celui du serveur (notes, KPIs, rendu gardés). Statut décidé par le serveur :
    rendu et inchangé → « done » (le rendu reste) ; sinon « draft » (à valider)."""
    if c.start is None or c.end is None:
        raise _err(422, "Chaque moment a un début et une fin.")
    _check_bounds(j, c.start, c.end)
    data = c.model_dump(exclude_none=True)
    data.pop("id", None)
    base = {k: v for k, v in (old or {}).items() if k not in ("crop_x", "target", "sub_bottom", "hook_top", "composition")}
    if "composition" in data:
        data["composition"] = _check_composition(data["composition"])
    clip = {"title": "Clip", "hook": "", "reason": "Choisi à la main", "score": None, "caption": "", "hashtags": [],
            "style": j["options"].get("style") or "karaoke", "layout": j["options"].get("layout") or "auto",
            **base, **data, "id": cid, "start": round(c.start, 2), "end": round(c.end, 2), "status": "draft"}
    _check_cuts(clip)
    if strict and clip.get("layout") == "track" and not clip.get("target"):
        raise _err(422, "Cadrage « suivre une cible » : touchez la cible sur l'image.")
    if strict and clip.get("layout") == "compose" and not (clip.get("composition") or {}).get("layers"):
        raise _err(422, "Mise en page par calques : ajoutez au moins un calque (ou choisissez un modèle).")
    if old and old.get("status") == "done" and all(old.get(k) == clip.get(k) for k in VISUAL):
        clip["status"] = "done"
        clip.update({k: old[k] for k in ("file", "size", "rendered_at") if k in old})
    return clip


def _save_draft(job_id: str, j: dict, clips: list[DraftClip], strict: bool = False, validate: Optional[set] | bool = None) -> dict:
    """Remplace les moments du projet par ceux de l'éditeur (bornes vérifiées) ; ids gardés, nouveaux numérotés.
    Fait sous le verrou du projet : le rendu clip par clip écrit les statuts en même temps. Un clip validé (en file ou
    en rendu) n'est jamais modifié ni retiré par l'éditeur. `validate` : ids (de l'éditeur) à passer « à rendre »."""
    removed: list[str] = []
    store.update_job(job_id, lambda jj: _apply_draft(jj, clips, strict, validate, removed))
    for cid in removed:
        shutil.rmtree(store.job_dir(job_id) / "clips" / cid, ignore_errors=True)
    return store.read_job(job_id)


def _apply_draft(jj: dict, clips: list[DraftClip], strict: bool, validate: Optional[set] | bool, removed: list[str]) -> None:
    old = {c["id"]: c for c in jj.get("clips") or []}
    used = {int(k[1:]) for k in old if k[1:].isdigit()}
    out, seen = [], set()
    for c in clips:
        cid = c.id if c.id in old else None
        if cid is None:
            want = c.id if c.id and c.id[:1] == "c" and c.id[1:].isdigit() and int(c.id[1:]) not in used else None
            n = int(want[1:]) if want else max(used, default=0) + 1
            used.add(n)
            cid = f"c{n}"
        seen.add(cid)
        if cid in old and old[cid].get("status") in LOCKED:
            out.append(old[cid])
            continue
        go = validate is True or bool(validate and c.id in validate)
        clip = _merge_clip(jj, old.get(cid), c, cid, strict or go)
        if cid not in old:
            clip["created_at"] = store.now()
        if go and clip["status"] != "done":
            clip.update(status="todo", error=None, validated_at=store.now())
        out.append(clip)
    out += [c for k, c in old.items() if k not in seen and c.get("status") in LOCKED]
    out.sort(key=lambda c: c["start"])
    removed.extend(k for k in old if k not in {c["id"] for c in out})
    jj["clips"] = out
    from . import kpis
    kpis.attach(jj, jj.get("baselines"))   # notes du montage et vues estimées à jour après chaque retouche


def _reviews(j: dict, clips: list[DraftClip], strict: bool, validate: Optional[set] | bool) -> int:
    """Appels de Claude que la validation fera faire (réglages choisis par l'IA, avec une clé) : deux par clip qui passe
    « à rendre » (relecture, puis seconde relecture après une correction), comptés sur une copie du projet avant toute
    écriture."""
    if not (j["options"].get("auto_settings") and store.secret("anthropic_key")):
        return 0
    preview = copy.deepcopy(j)
    _apply_draft(preview, clips, strict, validate, [])
    todo = sum(1 for c in preview["clips"] if c.get("status") == "todo")
    return 2 * max(0, todo - sum(1 for c in j.get("clips") or [] if c.get("status") == "todo"))


@router.put("/jobs/{job_id}/draft")
async def save_draft(job_id: str, body: DraftIn, p: Person = Who, db=Depends(get_db)):
    """Enregistre les moments ajustés dans l'éditeur, sans rien rendre."""
    j = _job_or_404(job_id, p)
    if j["status"] != "review":
        raise _err(409, "Ce projet n'attend pas de validation.")
    return await _job_out(db, _save_draft(job_id, j, body.clips), p)


@router.post("/jobs/{job_id}/finalize")
async def finalize(job_id: str, body: DraftIn, p: Person = Who, db=Depends(get_db)):
    """Valide tous les moments restants de l'éditeur : chacun est créé à son tour (le projet reste ouvert dans l'éditeur
    jusqu'au dernier clip)."""
    j = _job_or_404(job_id, p)
    if j["status"] != "review":
        raise _err(409, "Ce projet n'attend pas de validation.")
    if not body.clips:
        raise _err(422, "Gardez au moins un moment.")

    def start() -> None:
        _save_draft(job_id, j, body.clips, strict=True, validate=True)
        _start_review_render(job_id)
    _start(p, job_id, start, claude=_reviews(j, body.clips, True, True) if p.limits() else 0)
    return await _job_out(db, store.read_job(job_id), p)


class ValidateIn(BaseModel):
    clip: DraftClip
    clips: Optional[list[DraftClip]] = Field(None, max_length=30)   # état complet de l'éditeur (enregistré avec)


@router.post("/jobs/{job_id}/clips/{cid}/validate")
async def validate_clip(job_id: str, cid: str, body: ValidateIn, p: Person = Who, db=Depends(get_db)):
    """Valide UN clip de l'éditeur : enregistré, vérifié, puis créé tout de suite (rendu en arrière-plan, l'éditeur reste
    ouvert ; les clips validés passent les uns après les autres)."""
    j = _job_or_404(job_id, p)
    if j["status"] != "review":
        raise _err(409, "Ce projet n'attend pas de validation.")
    clip = body.clip.model_copy(update={"id": cid})
    clips = [c for c in (body.clips or []) if c.id != cid] + [clip]
    if not body.clips:
        clips = [DraftClip(**{k: v for k, v in c.items() if k in DraftClip.model_fields}) for c in j["clips"] if c["id"] != cid] + [clip]

    def start() -> None:
        _save_draft(job_id, j, clips, validate={cid})
        _start_review_render(job_id)
    _start(p, job_id, start, claude=_reviews(j, clips, False, {cid}) if p.limits() else 0)
    return await _job_out(db, store.read_job(job_id), p)


def _start_review_render(job_id: str) -> None:
    """Lance le rendu des clips validés, sauf si un rendu de ce projet tourne déjà (il prendra les nouveaux)."""
    from . import pipeline
    go = {}

    def fn(jj: dict) -> None:
        alive = jj.get("render_active") and store.now() - jj.get("heartbeat", 0) <= store.STALE_AFTER
        if not alive and any(c.get("status") == "todo" for c in jj["clips"]):
            jj.update(render_active=True, heartbeat=store.now())
            go["yes"] = True
    store.update_job(job_id, fn)
    if go:
        pipeline.launch_review(job_id)


@router.post("/jobs/{job_id}/review")
async def reopen_review(job_id: str, p: Person = Who, db=Depends(get_db)):
    """Rouvre l'éditeur sur un projet fini (ajouter, retirer, ajuster des moments) : seuls les clips changés seront rendus."""
    j = _job_or_404(job_id, p)
    if _busy(j):
        raise _err(409, "Projet en cours.")
    if j["steps"]["transcribe"]["status"] != "done":
        raise _err(409, "La transcription n'est pas finie.")
    store.update_job(job_id, lambda jj: jj.update(status="review", message="Moments à valider"))
    return await _job_out(db, store.read_job(job_id), p)


def _num(v, lo=0.0, hi=1.0) -> float:
    try:
        return min(max(float(v), lo), hi)
    except (TypeError, ValueError):
        raise _err(422, "Mise en page : valeur invalide.")


def _box(b) -> dict:
    if not isinstance(b, dict):
        raise _err(422, "Mise en page : zone invalide.")
    x, y = _num(b.get("x")), _num(b.get("y"))
    return {"x": x, "y": y, "w": _num(b.get("w"), 0.01, 1 - x if x < 0.99 else 0.01), "h": _num(b.get("h"), 0.01, 1 - y if y < 0.99 else 0.01)}


def _check_composition(c) -> dict:
    """Mise en page par calques vérifiée (format de compose.py) : 6 calques au plus, zones dans l'image, valeurs connues."""
    if not isinstance(c, dict):
        raise _err(422, "Mise en page invalide.")
    bg = c.get("background") or {}
    out = {"template": str(c.get("template") or "custom")[:30],
           "background": {"type": bg.get("type") if bg.get("type") in ("blur", "fill", "color") else "blur",
                          "color": str(bg.get("color") or "#000000")[:9]},
           "layers": [], "reason": str(c.get("reason") or "")[:300], "by": str(c.get("by") or "")[:10]}
    if isinstance(c.get("score"), (int, float)):
        out["score"] = max(0, min(100, int(c["score"])))
    if isinstance(c.get("advice"), list):
        out["advice"] = [str(a)[:200] for a in c["advice"][:3]]
    for i, l in enumerate((c.get("layers") or [])[:6]):
        tr = l.get("track")
        track = None
        if isinstance(tr, dict) and tr.get("t") is not None:
            from . import compose
            pts = compose.clean_points(tr.get("points"))
            track = {"t": float(tr["t"]), "points": pts}
            if isinstance(tr.get("quality"), (int, float)):
                track["quality"] = _num(tr["quality"])
            if tr.get("method"):
                track["method"] = str(tr["method"])[:30]
        start, end = l.get("start"), l.get("end")
        out["layers"].append({
            "id": str(l.get("id") or f"l{i + 1}")[:12], "name": str(l.get("name") or f"Calque {i + 1}")[:40],
            "src": _box(l.get("src")), "dst": _box(l.get("dst")),
            "shape": l.get("shape") if l.get("shape") in ("rect", "round", "circle", "free") else "rect",
            "border": bool(l.get("border")), "border_color": str(l.get("border_color") or "#ffffff")[:9],
            "track": track, "start": None if start is None else max(0.0, float(start)), "end": None if end is None else max(0.0, float(end)),
            "enter": l.get("enter") if l.get("enter") in ("cut", "fade", "slide", "pop") else "cut",
            "exit": l.get("exit") if l.get("exit") in ("cut", "fade", "slide", "pop") else "cut"})
        from . import compose
        out["layers"][-1].update(compose.layer_extras(l))   # forme (libre : contour vérifié), zoom, suivi de taille
    return out


class TrackIn(BaseModel):
    t: float = Field(..., ge=0)
    box: dict
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)


@router.post("/jobs/{job_id}/track")
async def track(job_id: str, body: TrackIn, p: Person = Who):
    """Suit l'élément de la zone `box` (à l'instant `t`) entre `start` et `end` : centres et fenêtre de présence, pour
    l'aperçu de l'éditeur et le rendu (sur la copie légère de la vidéo : mêmes parts d'image, bien plus rapide)."""
    from . import pipeline, reframe
    _job_or_404(job_id, p)
    if body.end - body.start > 180:
        raise _err(422, "Suivi : 3 minutes au plus.")
    d = store.job_dir(job_id)
    video = d / "proxy.mp4" if (d / "proxy.mp4").exists() else pipeline.source_file(d)
    if not video:
        raise _err(404, "Vidéo absente.")
    res = await asyncio.to_thread(reframe.track_object, video, body.start, body.end, body.t, _box(body.box))
    return res


class DetectIn(BaseModel):
    t: Optional[float] = Field(None, ge=0)
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)


@router.post("/jobs/{job_id}/detect")
async def detect(job_id: str, body: DetectIn, p: Person = Who):
    """Ce qui bouge vraiment dans le moment : visages, personnes, objets en mouvement (boîtes à l'instant où ils se
    voient le mieux), pour en faire des calques suivis en un geste."""
    from . import pipeline, reframe
    _job_or_404(job_id, p)
    if body.end - body.start > 180:
        raise _err(422, "Repérage : 3 minutes au plus.")
    d = store.job_dir(job_id)
    video = d / "proxy.mp4" if (d / "proxy.mp4").exists() else pipeline.source_file(d)
    if not video:
        raise _err(404, "Vidéo absente.")
    items = await asyncio.to_thread(reframe.detect_candidates, video, body.start, body.end, body.t)
    return {"items": items}


class DerushRunIn(BaseModel):
    start: float = Field(..., ge=0)
    end: float = Field(..., gt=0)
    derush: DerushIn
    cuts: Optional[list[CutIn]] = Field(None, max_length=cuts.MAX_CUTS)   # coupes actuelles (choix de la personne)
    title: Optional[str] = Field(None, max_length=120)                    # sujet du clip, pour le hors sujet
    hook: Optional[str] = Field(None, max_length=90)


@router.post("/jobs/{job_id}/derush")
async def derush_range(job_id: str, body: DerushRunIn, p: Person = Who):
    """Coupes du dérush d'une plage (le clip n'a pas besoin d'exister) : {derush, cuts, duration, ai, notice, cost}.
    Rien n'est enregistré sur le clip : l'éditeur applique le résultat et l'enregistre avec le brouillon."""
    from . import costs, derush, pipeline
    j = _job_or_404(job_id, p)
    if j["steps"]["transcribe"]["status"] != "done":
        raise _err(409, "La transcription n'est pas finie.")
    _check_bounds(j, body.start, body.end)
    d = store.job_dir(job_id)
    src = pipeline.source_file(d) or (d / "proxy.mp4" if (d / "proxy.mp4").exists() else None)
    words = (store.read_json(job_id, "transcript.json", {}) or {}).get("words") or []
    current = [c.model_dump() for c in body.cuts or []]
    raw = body.derush.model_dump(exclude_none=True)
    s = cuts.settings(raw)
    ask = (bool(store.secret("anthropic_key")) and s["rhythm"] != "none" and (s.get("false_starts") or s.get("off_topic"))
           and derush.cached_spans(job_id, body.start, body.end) is None)
    async with _claude_call(p) if ask else contextlib.nullcontext():
        res = await asyncio.to_thread(derush.compute, job_id, j, words, src, body.start, body.end, raw, current,
                                      {"title": body.title, "hook": body.hook})
    if ask and res["ai"] != "claude" and p.limits() is not None:
        store.give_back_claude(p.id)   # Claude n'a pas répondu (repli local) : l'appel ne compte pas
    usage = res.pop("usage")
    res["cost"] = None
    if usage:
        entry = costs.record("derush", usage, job_id, p.id)
        res["cost"] = _cost_out(entry, p)
    if res["derush"]["rhythm"] != "none" and res["duration"] < cuts.MIN_FINAL:
        raise _err(422, "Après les coupes, le clip durerait moins de 3 secondes : choisissez un rythme plus léger ou "
                        "élargissez le moment.")
    return res


class ScheduledIn(BaseModel):
    post_id: int = Field(..., ge=1, le=publications.PG_INT_MAX)
    at: str = Field(..., max_length=40)                       # heure ISO de la publication
    accounts: list[str] = Field(default_factory=list, max_length=20)


@router.post("/jobs/{job_id}/clips/{cid}/scheduled")
async def clip_scheduled(job_id: str, cid: str, body: ScheduledIn, p: Person = Who, db=Depends(get_db)):
    """Retient que le clip est programmé dans le planning de cm (publication `post_id`), pour l'afficher dans le studio."""
    _job_or_404(job_id, p)
    found = {}

    def fn(jj: dict) -> None:
        for c in jj.get("clips") or []:
            if c["id"] == cid:
                c["scheduled"] = {"post_id": body.post_id, "at": body.at, "accounts": [a[:80] for a in body.accounts],
                                  "by": p.id, "saved_at": store.now()}
                found["yes"] = True
    store.update_job(job_id, fn)
    if not found:
        raise _err(404, "Clip introuvable.")
    return await _job_out(db, store.read_job(job_id), p)


@router.get("/templates")
async def templates(p: Person = Who):
    from . import montage
    return {"items": montage.template_list()}


class TemplateIn(BaseModel):
    name: str = Field(..., max_length=30)


@router.post("/jobs/{job_id}/clips/{cid}/template")
async def clip_template(job_id: str, cid: str, body: TemplateIn, p: Person = Who):
    """Composition d'un modèle pour ce moment, la tête placée sur le visage le plus grand vu dans le moment."""
    from . import compose, montage, pipeline
    j = _job_or_404(job_id, p)
    clip = next((c for c in j.get("clips") or [] if c["id"] == cid), None)
    if not clip:
        raise _err(404, "Moment introuvable.")
    media = j.get("media") or {}
    ratio = media.get("width", 16) / max(media.get("height", 9), 1)
    d = store.job_dir(job_id)
    video = d / "proxy.mp4" if (d / "proxy.mp4").exists() else pipeline.source_file(d)
    found: list = []
    if video and body.name in ("facecam_haut", "facecam_bas", "incrustation"):
        images = await asyncio.to_thread(montage.frames, video, clip["start"], clip["end"], 3)
        found = [b for _, boxes in await asyncio.to_thread(montage.faces, images) for b in boxes]
    return {"composition": compose.apply_template(body.name, ratio, found or None)}


class MontageIn(BaseModel):
    instructions: str = Field("", max_length=800)


@router.post("/jobs/{job_id}/clips/{cid}/montage")
async def clip_montage(job_id: str, cid: str, body: Optional[MontageIn] = None, p: Person = Who):
    """Montage par calques proposé par Claude pour ce moment (images, visages, transcription) ; rendu dans la réponse,
    pas enregistré : l'éditeur l'applique et l'enregistre avec le reste."""
    from . import costs, montage, pipeline
    j = _job_or_404(job_id, p)
    clip = next((c for c in j.get("clips") or [] if c["id"] == cid), None)
    if not clip:
        raise _err(404, "Moment introuvable.")
    key = store.secret("anthropic_key")
    if not key:
        raise _err(409, "Ajoutez une clé Anthropic dans les réglages pour le montage par l'IA.")
    d = store.job_dir(job_id)
    video = d / "proxy.mp4" if (d / "proxy.mp4").exists() else pipeline.source_file(d)
    if not video:
        raise _err(404, "Vidéo absente.")
    words = (store.read_json(job_id, "transcript.json", {}) or {}).get("words") or []
    s = store.raw_settings()
    async with _claude_call(p):
        try:
            comp, usage = await asyncio.to_thread(montage.for_clip, key, s.get("model_montage") or "claude-sonnet-5-5",
                                                  "medium", j, clip, video, words, montage.template_list(),
                                                  (body.instructions if body else "") or "")
        except Exception as e:
            raise _err(502, str(e)[:300])
    entry = costs.record("montage", usage, job_id, p.id)
    return {"composition": comp, "cost": _cost_out(entry, p)}


@router.get("/jobs/{job_id}/words")
async def get_words(job_id: str, p: Person = Who):
    """Mots horodatés de la transcription [[mot, début, fin], …] (aperçu des sous-titres dans l'éditeur)."""
    _job_or_404(job_id, p)
    tr = store.read_json(job_id, "transcript.json", None)
    if not tr:
        raise _err(404, "Pas encore de transcription.")
    return {"words": [[w["w"], w["s"], w["e"]] for w in tr.get("words") or []]}


@router.get("/jobs/{job_id}/proxy.mp4")
async def proxy_video(job_id: str, request: Request, p: Person = Who):
    """Copie légère de la vidéo (éditeur)."""
    _job_or_404(job_id, p)
    return serve(store.job_dir(job_id) / "proxy.mp4", request, "video/mp4")


# --------------------------------------------------------------------------- fichiers (lecture par plages)

FILES = {"clip.mp4": "video/mp4", "poster.jpg": "image/jpeg", "cover.jpg": "image/jpeg",
         "hyperframes.zip": "application/zip"}


def parse_range(header: Optional[str], size: int) -> Optional[tuple[int, int]]:
    """« bytes=a-b » → (a, b) inclus, borné à la taille ; None si absent ou illisible (fichier entier)."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    a, _, b = header[6:].strip().partition("-")
    try:
        if a == "":
            n = int(b)
            return (max(0, size - n), size - 1) if n > 0 else None
        start = int(a)
        end = min(int(b), size - 1) if b else size - 1
    except ValueError:
        return None
    if start >= size or start > end:
        return None
    return start, end


def serve(path: Path, request: Request, media_type: str, download: Optional[str] = None):
    if not path.exists():
        raise _err(404, "Fichier introuvable.")
    size = path.stat().st_size
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{download}"'
    rng = parse_range(request.headers.get("range"), size)
    if request.headers.get("range") and rng is None:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    start, end = rng or (0, size - 1)

    def body(chunk: int = 512 * 1024):
        with open(path, "rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                data = fh.read(min(chunk, left))
                if not data:
                    break
                left -= len(data)
                yield data
    headers["Content-Length"] = str(end - start + 1)
    if rng:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(body(), status_code=206 if rng else 200, media_type=media_type, headers=headers)


def _slug(text: str) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in (text or "clip").lower())
    return "-".join(p for p in keep.split("-") if p)[:50] or "clip"


@router.get("/jobs/{job_id}/thumb.jpg")
async def thumb(job_id: str, request: Request, p: Person = Who):
    _job_or_404(job_id, p)
    return serve(store.job_dir(job_id) / "thumb.jpg", request, "image/jpeg")


@router.get("/jobs/{job_id}/clips/{cid}/{name}")
async def clip_file(job_id: str, cid: str, name: str, request: Request, dl: bool = False, p: Person = Who):
    j = _job_or_404(job_id, p)
    clip = next((c for c in j.get("clips") or [] if c["id"] == cid), None)
    if not clip or name not in FILES:
        raise _err(404, "Fichier introuvable.")
    path = store.job_dir(job_id) / "clips" / cid / name
    if name == "hyperframes.zip" and not path.exists():
        if clip.get("status") != "done":
            raise _err(409, "Le clip n'est pas encore rendu.")
        from . import pipeline, render
        src = pipeline.source_file(store.job_dir(job_id))
        if not src:
            raise _err(404, "Vidéo source absente.")
        words = (store.read_json(job_id, "transcript.json", {}) or {}).get("words") or []
        try:
            await asyncio.to_thread(render.hyperframes_project, src, path.parent, clip, words, j.get("media") or {}, j["source"])
        except render.RenderError as e:
            raise _err(500, str(e))
    fname = None
    if dl or name == "hyperframes.zip":
        ext = name.rsplit(".", 1)[1]
        fname = f"{_slug(clip.get('title'))}{'-hyperframes' if ext == 'zip' else ''}.{ext}"
    return serve(path, request, FILES[name], fname)


# Routes Twitch branchées en dernier : twitch_router lit Person, clip_person et les options de lancement de ce module.
from .twitch_router import router as twitch_router  # noqa: E402

router.include_router(twitch_router)
