"""Programmation automatique des clips (option `auto_schedule` d'un projet « Clips + montage ») : contrôle des options,
placement dans les créneaux de clips libres, création d'une publication par clip dans le planning de cm.

Option : `{org_id, accounts: [{platform, account_id}], per_day, from: "HH:MM", to: "HH:MM", tz, tiktok: {privacy_level,
allow_comment, allow_duet, allow_stitch, is_aigc}}` ; absente = aucune programmation.

Placement (même règle que « Programmer les clips », `daySlots` et `planSeries` en mode « fill » de
shared/cm-core/clip.ts) : `per_day` créneaux répartis dans la plage, dans le fuseau du projet ; « déjà prévu » = les
cibles de clips (`proto-cut/…`, tous projets, en attente ou en ligne) des comptes choisis, rien d'autre ; un créneau
est pris s'il y a une cible de clip à moins de la moitié de l'écart entre créneaux ; un jour est plein quand un des
comptes a `per_day` clips ce jour-là ; premier créneau à maintenant + 20 min au plus tôt.

Clip : `auto_schedule = {state, reason, post_id, at}` ; `state` ∈ `scheduled` (publication créée), `already` (une
publication active porte déjà sa référence), `review` (relecture pas bonne : jamais programmé), `failed` (refus ou
erreur, `reason`). `scheduled` du clip rempli comme « Programmer les clips ».
"""
from __future__ import annotations

import asyncio
import math
import re
import traceback
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

from . import notify, publications, publish_kit, render, store

PLATFORMS = ("tiktok", "youtube", "instagram", "facebook")
TIKTOK_PRIVACY = ("PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY")
TIKTOK_FLAGS = ("allow_comment", "allow_duet", "allow_stitch", "is_aigc")
MIN_RANGE = 30          # minutes
LEAD = timedelta(minutes=20)
DONE = ("scheduled", "already")
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class Invalid(Exception):
    """Option refusée : le message est rendu tel quel (422)."""


# --------------------------------------------------------------------------- placement

def day_slots(start: int, end: int, per_day: int) -> list[int]:
    """Minutes depuis minuit des `per_day` créneaux de [start, end] : chacun au milieu de sa part, arrondi à 5 min,
    décalé de 7 min s'il tombe pile sur l'heure (daySlots de clip.ts)."""
    span = max(end - start, 5)
    out = []
    for i in range(per_day):
        m = math.floor((start + span * (i + 0.5) / per_day) / 5 + 0.5) * 5   # Math.round de JavaScript
        if m % 60 == 0:
            m += 7
        out.append(min(max(m, start), end))
    return out


def plan(n: int, *, today: date, start: int, end: int, per_day: int, existing: list[list[datetime]],
         not_before: datetime, tz: ZoneInfo) -> list[datetime]:
    """Heures (avec fuseau) des `n` prochains clips à partir du jour `today` du fuseau `tz` (planSeries de clip.ts,
    mode « fill ») ; `existing` : heures déjà prises, une liste par compte choisi."""
    per = max(1, min(per_day, 24))
    slots = day_slots(start, end, per)
    gap = timedelta(minutes=max(10, (end - start) / per / 2))
    taken = [x for lst in existing for x in lst]

    def busiest(d: date) -> int:
        return max([sum(1 for x in lst if x.astimezone(tz).date() == d) for lst in existing] or [0])
    out: list[datetime] = []
    day = today
    for _ in range(400):
        if len(out) >= n:
            break
        free, used = max(0, per - busiest(day)), 0
        for m in slots:
            if len(out) >= n or used >= free:
                break
            at = (datetime.combine(day, time()) + timedelta(minutes=m)).replace(tzinfo=tz)
            if at < not_before or any(abs(x - at) < gap for x in taken):
                continue
            out.append(at)
            used += 1
        day += timedelta(days=1)
    return out


def minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


async def free_slots(db, opts: dict, n: int, now: datetime) -> list[datetime]:
    """Les `n` prochains créneaux libres (UTC) d'après les cibles de clips du planning."""
    tz = ZoneInfo(opts["tz"])
    today = now.astimezone(tz).date()
    since = datetime.combine(today - timedelta(days=1), time()).replace(tzinfo=tz)
    existing = await publications.clip_slots(db, [(a["platform"], a["account_id"]) for a in opts["accounts"]], since)
    got = plan(n, today=today, start=minutes(opts["from"]), end=minutes(opts["to"]), per_day=opts["per_day"],
               existing=existing or [[]], not_before=now + LEAD, tz=tz)
    return [x.astimezone(timezone.utc) for x in got]


# --------------------------------------------------------------------------- contrôle de l'option (API)

async def check(db, user, raw: Any) -> dict:
    """Option `auto_schedule` vérifiée et normalisée (libellé de chaque compte ajouté) ; Invalid sinon."""
    from src.services import cm_access, cm_tenant, platforms
    from src.services import cm_service as cm
    if not isinstance(raw, dict):
        raise Invalid("Programmation automatique : options illisibles.")
    accounts = raw.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        raise Invalid("Programmation automatique : choisissez au moins un compte.")
    per_day = raw.get("per_day")
    if isinstance(per_day, bool) or not isinstance(per_day, int) or not 1 <= per_day <= 24:
        raise Invalid("Programmation automatique : de 1 à 24 clips par jour.")
    start, end = raw.get("from"), raw.get("to")
    if not isinstance(start, str) or not isinstance(end, str) or not HHMM.match(start) or not HHMM.match(end):
        raise Invalid("Programmation automatique : heures de la plage au format HH:MM.")
    if minutes(end) - minutes(start) < MIN_RANGE:
        raise Invalid(f"Programmation automatique : la plage horaire dure au moins {MIN_RANGE} minutes.")
    tz = raw.get("tz")
    try:
        if not isinstance(tz, str) or not tz:
            raise ValueError(tz)
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise Invalid("Programmation automatique : fuseau horaire inconnu.") from None
    org_id = raw.get("org_id")
    if org_id is not None and (isinstance(org_id, bool) or not isinstance(org_id, int)):
        raise Invalid("Programmation automatique : espace inconnu.")
    try:
        tenant = await cm_tenant.tenant(db, user, org_id)
        cm_access.require(tenant, "edit")
    except HTTPException:
        raise Invalid("Programmation automatique : espace introuvable, ou pas le droit d'y publier.") from None
    out_accounts, seen = [], set()
    for a in accounts:
        platform = a.get("platform") if isinstance(a, dict) else None
        account_id = a.get("account_id") if isinstance(a, dict) else None
        if platform not in PLATFORMS or platforms.find(platform) is None:
            raise Invalid("Programmation automatique : seuls les comptes TikTok, YouTube, Instagram et Facebook "
                          "publient des clips.")
        if isinstance(account_id, bool) or not isinstance(account_id, int):
            raise Invalid("Programmation automatique : compte inconnu.")
        if (platform, account_id) in seen:
            raise Invalid("Programmation automatique : un même compte est choisi deux fois.")
        seen.add((platform, account_id))
        adapter = platforms.get(platform)
        try:
            acc = await cm.get_account(db, tenant, platform, account_id)
            cm_access.require_account(tenant, platform, acc.id, "edit")
        except HTTPException:
            raise Invalid("Programmation automatique : choisissez des comptes d'un même espace.") from None
        name = cm.account_name(platform, acc) or ""
        if not cm.can_publish(platform, acc):
            raise Invalid(f"{adapter.account_label} « {name} » : publication impossible pour le moment (compte à "
                          "reconnecter ou module indisponible).")
        out_accounts.append({"platform": platform, "account_id": account_id, "label": f"{adapter.label} {name}".strip()})
    tiktok: dict = {}
    if any(a["platform"] == "tiktok" for a in out_accounts):
        t = raw.get("tiktok") if isinstance(raw.get("tiktok"), dict) else {}
        if t.get("privacy_level") not in TIKTOK_PRIVACY:
            raise Invalid("TikTok : choisissez qui peut voir les clips.")
        tiktok = {"privacy_level": t["privacy_level"], **{k: bool(t.get(k)) for k in TIKTOK_FLAGS}}
    return {"org_id": org_id, "accounts": out_accounts, "per_day": per_day, "from": start, "to": end, "tz": tz,
            "tiktok": tiktok}


# --------------------------------------------------------------------------- création (processus de travail)

def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def _when(dt: datetime, tz: ZoneInfo) -> str:
    d = dt.astimezone(tz)
    return f"{d.day} {MONTHS[d.month - 1]} à {d:%H:%M}"


def targets_for(opts: dict, texts: dict, at: datetime, cover_ms: Optional[int], language: Optional[str]) -> list:
    """Une cible par compte choisi, avec les textes de sa plateforme dans ses options."""
    from src.services.cm_post_create import TargetSpec
    out = []
    for a in opts["accounts"]:
        p = a["platform"]
        if p == "tiktok":
            o = {"mode": "direct", "title": texts["tiktok"]["caption"], "hashtags": texts["tiktok"]["hashtags"],
                 **opts.get("tiktok", {})}
            if cover_ms is not None:
                o["cover_timestamp_ms"] = cover_ms
        elif p == "youtube":
            o = {**texts["youtube"], "privacy_status": "public", "made_for_kids": False}
            if language and re.match(r"^[a-z]{2,3}(-[A-Z]{2})?$", language):
                o["default_language"] = language
        elif p == "instagram":
            o = {"caption": texts["instagram"]["caption"], "share_to_feed": True}
        else:
            o = {"description": texts["facebook"]["description"]}
        out.append(TargetSpec(platform=p, account_id=a["account_id"], scheduled_at=at, options=o))
    return out


async def _with_db(fn):
    """`fn(db)` sur une connexion à part (processus de travail : sa propre boucle, moteur jetable)."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from src.core.config import settings
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as db:
            return await fn(db)
    finally:
        await engine.dispose()


async def _existing_post(job: dict, clip: dict, opts: dict) -> Optional[tuple[int, float]]:
    """(id, création en secondes epoch) de la publication active qui porte déjà la référence du clip (relance, reprise,
    « Programmer les clips » à la main) : vue avant d'écrire les textes et la miniature, pour ne rien payer pour un clip
    déjà programmé."""
    from src.models.cm import CmPost
    from src.models.user import User
    from src.services import cm_post_create as pc
    from src.services import cm_tenant

    async def look(db) -> Optional[tuple[int, float]]:
        user = await db.get(User, int(job["owner_user_id"]))
        if user is None:
            return None
        try:
            tenant = await cm_tenant.tenant(db, user, opts.get("org_id"))
            await pc.check_ref_free(db, tenant, publications.clip_ref(job["id"], clip["id"]))
        except pc.DuplicateRef as e:
            post = await db.get(CmPost, e.post_id)
            return e.post_id, post.created_at.replace(tzinfo=timezone.utc).timestamp()
        except HTTPException:
            return None
        return None
    return await _with_db(look)


async def _place_and_create(job: dict, clip: dict, opts: dict, texts: dict, video: Path, cover: Optional[Path],
                            cover_ms: Optional[int]) -> dict:
    from src.services import cm_post_create as pc
    slots = await _with_db(lambda db: free_slots(db, opts, 1, datetime.now(timezone.utc)))
    if not slots:
        return {"state": "failed", "reason": "Aucun créneau libre dans les 400 prochains jours."}
    at = slots[0]
    ref = publications.clip_ref(job["id"], clip["id"])
    caption = "\n\n".join(x for x in ((clip.get("caption") or "").strip(), " ".join(clip.get("hashtags") or [])) if x)
    try:
        post, _ = await pc.create_video_post_detached(
            int(job["owner_user_id"]), str(video), title=(clip.get("title") or "Clip")[:200], caption=caption,
            targets=targets_for(opts, texts, at, cover_ms, job.get("language")), org_id=opts.get("org_id"), ref=ref,
            cover=str(cover) if cover else None, file_name=f"{_slug(clip.get('title'))}.mp4")
    except pc.DuplicateRef as e:
        return {"state": "already", "reason": None, "post_id": e.post_id}
    except pc.PostCreateError as e:
        return {"state": "failed", "reason": e.message[:300] or "Publication refusée."}
    return {"state": "scheduled", "reason": None, "post_id": post.id, "at": _iso(at)}


def _slug(text: Optional[str]) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in (text or "clip").lower())
    return "-".join(p for p in keep.split("-") if p)[:50] or "clip"


def _schedule_one(job: dict, clip: dict, opts: dict, src: Optional[Path]) -> dict:
    """Textes, miniature, fichier publié puis publication d'un clip relu et bon."""
    if not job.get("owner_user_id"):
        return {"state": "failed", "reason": "Personne qui a lancé le projet inconnue."}
    found = asyncio.run(_existing_post(job, clip, opts))
    if found is not None:
        post_id, created = found
        # Les ids de clip se réutilisent après une nouvelle sélection : une publication plus ancienne que le clip est
        # celle d'un clip précédent du même numéro, qui garde la référence tant qu'elle est au planning.
        if clip.get("created_at") is not None and created < clip["created_at"]:
            return {"state": "failed", "post_id": post_id,
                    "reason": "La publication d'un clip précédent du même numéro porte déjà la référence de ce clip : "
                              "retirez-la du planning pour programmer celui-ci."}
        return {"state": "already", "reason": None, "post_id": post_id}
    texts = publish_kit.texts(job, clip)
    clip_dir = store.job_dir(job["id"]) / "clips" / clip["id"]
    cover_meta = clip.get("cover") if (clip_dir / "cover.jpg").exists() else None
    if not cover_meta:
        try:
            cover_meta = publish_kit.cover(job, clip, src)
        except Exception as e:  # noqa: BLE001  publication sans miniature plutôt que pas de publication
            print(f"[miniature] {clip['id']} : {e}", flush=True)
            cover_meta = None

    def keep(j: dict) -> None:
        for c in j["clips"]:
            if c["id"] == clip["id"]:
                c["texts"] = texts
                if cover_meta:
                    c["cover"] = cover_meta
                else:
                    c.pop("cover", None)
    store.update_job(job["id"], keep)
    cover = clip_dir / "cover.jpg" if cover_meta and (clip_dir / "cover.jpg").exists() else None
    video, tail, cover_ms = clip_dir / "clip.mp4", None, None
    if cover and any(a["platform"] == "tiktok" for a in opts["accounts"]):
        tail = clip_dir / "publish.mp4"
        start = render.with_cover_end(video, cover, tail)
        video, cover_ms = tail, int(round((start + render.COVER_TAIL / 2) * 1000))
    try:
        return asyncio.run(_place_and_create(job, clip, opts, texts, video, cover, cover_ms))
    finally:
        if tail:
            tail.unlink(missing_ok=True)


def _review_reason(clip: dict) -> str:
    review = clip.get("ai_review") or {}
    if not review:
        return "Relecture non faite : clip à revoir."
    problem = next((p.get("detail") for p in review.get("problems") or [] if p.get("detail")), None)
    return f"À revoir : {problem}"[:300] if problem else "À revoir après la relecture."


def run(job, only: Optional[str] = None) -> None:
    """Programme les clips rendus et relus du projet (`only` : ce clip seulement), meilleure note d'abord ; un clip
    déjà programmé n'est jamais repris. Notifications : clips programmés (nombre, premier et dernier créneau),
    programmation ratée (clips à revoir, refus)."""
    from .pipeline import source_file
    j = job.get()
    opts = j["options"].get("auto_schedule")
    if not opts or not j["options"].get("auto_settings"):
        return
    todo = [c for c in j["clips"] if c.get("status") == "done" and (only is None or c["id"] == only)
            and (c.get("auto_schedule") or {}).get("state") not in DONE]
    if not todo:
        return
    todo.sort(key=lambda c: -(c.get("score") if isinstance(c.get("score"), (int, float)) else -1))
    tz = ZoneInfo(opts["tz"])
    detail = j["steps"]["render"].get("detail")
    src = source_file(job.dir)
    made: list[datetime] = []
    failed: list[str] = []
    for n, clip in enumerate(todo):
        job.step("render", "running", None, f"Programmation du clip {n + 1}/{len(todo)}")
        before = (clip.get("auto_schedule") or {}).get("state")
        if (clip.get("ai_review") or {}).get("ok") is not True:
            res = {"state": "review", "reason": _review_reason(clip)}
        else:
            try:
                res = _schedule_one(job.get(), clip, opts, src)
            except Exception as e:  # noqa: BLE001  un clip raté n'arrête ni les autres ni la fin du projet
                traceback.print_exc()
                res = {"state": "failed", "reason": f"Erreur inattendue : {e}"[:300]}
        res = {"state": res["state"], "reason": res.get("reason"), "post_id": res.get("post_id"), "at": res.get("at")}

        def put(jj: dict, cid: str = clip["id"], res: dict = res) -> None:
            for c in jj["clips"]:
                if c["id"] == cid:
                    c["auto_schedule"] = res
                    if res["state"] == "scheduled":
                        c["scheduled"] = {"post_id": res["post_id"], "at": res["at"],
                                          "accounts": [a.get("label") or a["platform"] for a in opts["accounts"]],
                                          "by": jj.get("owner_user_id"), "saved_at": store.now(), "auto": True}
        job.update(put)
        if res["state"] == "scheduled":
            made.append(datetime.fromisoformat(res["at"].replace("Z", "+00:00")))
        elif res["state"] == "failed" or (res["state"] == "review" and before != "review"):
            failed.append(f"« {clip.get('title') or clip['id']} » : {res['reason']}")
    job.step("render", "done", 1.0, detail)
    after = job.get()
    if made:
        made.sort()
        what = f"{len(made)} clip{'s' if len(made) > 1 else ''} programmé{'s' if len(made) > 1 else ''}"
        when = (f"le {_when(made[0], tz)}" if len(made) == 1
                else f"du {_when(made[0], tz)} au {_when(made[-1], tz)}")
        notify.send(after, "scheduled", f"{what} {when}", wait=True)
    if failed:
        head = f"{len(failed)} clip{'s' if len(failed) > 1 else ''} non programmé{'s' if len(failed) > 1 else ''}"
        notify.send(after, "schedule_failed", f"{head} — {' ; '.join(failed)}", wait=True)
