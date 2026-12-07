"""Exécution de `clip.clip.schedule` : un clip rendu de Clip Maker programmé dans le planning de cm, une publication
par clip (référence `proto-cut/<projet>/<clip>`, celle de « Programmer les clips »), une cible par compte choisi au
prochain créneau de clips libre (`protocut.autoschedule.free_slots`, mêmes règles que la programmation automatique).

- Clip : l'élément d'une sortie `clips` de `clip.job.wait` (`{job_id, clip_id, …}`), projet de la personne de la règle
  et clip rendu, sinon skipped `not_found`.
- Déjà programmé (même référence, à la main ou étape rejouée) : ok `state: already`, rien de créé ; une publication
  plus ancienne que le clip est celle d'un clip précédent du même numéro : failed avec le message de Clip Maker.
- Textes : `caption` de l'étape s'il est donné, sinon `clip.texts`, sinon titre, légende et hashtags de la sélection
  (`publish_kit.clean_texts`) ; jamais d'appel de Claude. Couverture `cover.jpg` du clip si elle existe.
- TikTok en brouillon (`unattended_options` de l'adaptateur) ; les autres plateformes publient au créneau.
- Création par `cm_post_create.create_video_post(launch=False)` dans une session à part : elle commite ou annule sa
  transaction, ce qui expirerait les objets du moteur. Refus : limite par 24 h `quota`, Drive `storage_required`,
  espace ou compte `access_removed` (skipped), sinon failed avec le message du service.

Les heures de la plage (`from`, `to`) sont celles de Paris."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Union

from src.core.database import AsyncSessionLocal
from src.models.cm import CmPost
from src.models.user import User
from src.protocut import autoschedule, publications, publish_kit, store
from src.services import cm_bricks as b
# content_publish avant cm_post_create : importé en premier, cm_post_create ouvre le cycle existant
# cm_post_create → cm_jobs → cm_chain_engine → cm_post_receive → cm_post_create et s'arrête à moitié chargé.
from src.services.bricks.content_publish import editable_account
from src.services import cm_post_create as pc
from src.services.bricks.content_sources import parse_account
from src.services.cm_chain_vars import VAR_RE, is_to_fill, iso

R = b.Reason
TZ = "Europe/Paris"
PER_DAY_DEFAULT, FROM_DEFAULT, TO_DEFAULT = 3, "09:00", "21:00"
MESSAGE_MAX = 300
CAPTION_MAX = pc.CAPTION_MAX
# Une cible TikTok de clip part toujours en brouillon : `targets_for` fusionne ces options par-dessus les siennes.
TIKTOK_DRAFT = {"mode": "draft"}
ONLY_CLIP_PLATFORMS = "Seuls les comptes TikTok, YouTube, Instagram et Facebook publient des clips."
SAME_ACCOUNT = "Un même compte est choisi deux fois."
HHMM_TEXT = "Heures de la plage au format HH:MM."
RANGE_TEXT = f"La plage horaire dure au moins {autoschedule.MIN_RANGE} minutes."
OLDER_POST = ("La publication d'un clip précédent du même numéro porte déjà la référence de ce clip : retirez-la du "
              "planning pour programmer celui-ci.")
NO_SLOT = "Aucun créneau libre dans les 400 prochains jours."


def _literal(value: Any) -> bool:
    return isinstance(value, str) and not VAR_RE.search(value)


def validate(params: dict) -> Optional[tuple[str, str]]:
    """Compte d'une autre plateforme que celles des clips ou choisi deux fois, plage horaire illisible ou trop courte.
    Une variable ou un champ à compléter n'est pas contrôlé."""
    accounts = params.get("accounts")
    if isinstance(accounts, list):
        seen = set()
        for value in accounts:
            if is_to_fill(value) or not _literal(value):
                continue
            found = parse_account(value)
            if found is None or found[0] not in autoschedule.PLATFORMS:
                return "accounts", ONLY_CLIP_PLATFORMS
            if found in seen:
                return "accounts", SAME_ACCOUNT
            seen.add(found)
    start, end = params.get("from"), params.get("to")
    for name, value in (("from", start), ("to", end)):
        if _literal(value) and not autoschedule.HHMM.match(value):
            return name, HHMM_TEXT
    if _literal(start) and _literal(end) and autoschedule.HHMM.match(start) and autoschedule.HHMM.match(end) \
            and autoschedule.minutes(end) - autoschedule.minutes(start) < autoschedule.MIN_RANGE:
        return "to", RANGE_TEXT
    return None


def _clip_of(ctx: b.RunContext, value: Any) -> Union[tuple[dict, dict], b.Outcome]:
    if not isinstance(value, dict) or not isinstance(value.get("job_id"), str) \
            or not isinstance(value.get("clip_id"), str):
        return b.Outcome("failed", R.INVALID, attempts=0)
    job = store.read_job(value["job_id"])
    if job is None or job.get("owner_user_id") != ctx.owner.id:
        return b.Outcome("skipped", R.NOT_FOUND, attempts=0)
    clip = next((c for c in job.get("clips") or [] if c.get("id") == value["clip_id"]), None)
    if clip is None or clip.get("status") != "done" or not (_clip_dir(job, clip) / "clip.mp4").is_file():
        return b.Outcome("skipped", R.NOT_FOUND, attempts=0)
    return job, clip


def _clip_dir(job: dict, clip: dict) -> Path:
    return store.job_dir(job["id"]) / "clips" / clip["id"]


async def _accounts(ctx: b.RunContext, values: Any) -> tuple[list[dict], Optional[b.Outcome]]:
    """Comptes encore du tiroir et modifiables par la personne, dans l'ordre choisi."""
    if not isinstance(values, list) or not values:
        return [], b.Outcome("failed", R.INVALID, attempts=0)
    out = []
    for value in values:
        found = parse_account(value)
        if found is None or found[0] not in autoschedule.PLATFORMS:
            return [], b.Outcome("failed", R.INVALID, attempts=0)
        account_id, refused = await editable_account(ctx, found[0], value)
        if refused:
            return [], refused
        if {"platform": found[0], "account_id": account_id} in out:
            return [], b.Outcome("failed", R.INVALID, attempts=0)
        out.append({"platform": found[0], "account_id": account_id})
    return out, None


def _options(params: dict, accounts: list[dict]) -> dict:
    def hhmm(name: str, default: str) -> str:
        value = params.get(name)
        return value if isinstance(value, str) and autoschedule.HHMM.match(value) else default
    per_day = params.get("per_day")
    per_day = per_day if isinstance(per_day, int) and not isinstance(per_day, bool) and 1 <= per_day <= 24 \
        else PER_DAY_DEFAULT
    return {"accounts": accounts, "per_day": per_day, "from": hhmm("from", FROM_DEFAULT), "to": hhmm("to", TO_DEFAULT),
            "tz": TZ, "tiktok": TIKTOK_DRAFT}


def _texts(clip: dict, caption: str) -> dict:
    if caption:
        return publish_kit.clean_texts(None, {**clip, "caption": caption})
    if isinstance(clip.get("texts"), dict):
        return clip["texts"]
    return publish_kit.clean_texts(None, clip)


def _file_name(clip: dict) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in (clip.get("title") or "clip").lower())
    return ("-".join(p for p in keep.split("-") if p)[:50] or "clip") + ".mp4"


def _owner_drawer(ctx: b.RunContext) -> Optional[int]:
    """`org_id` de `create_video_post` : l'organisation, sinon la personne du tiroir (-N), sinon le sien."""
    if ctx.tenant.org_id is not None:
        return ctx.tenant.org_id
    owner = ctx.tenant.owner_user_id
    return -owner if owner is not None and owner != ctx.owner.id else None


def _output(job: dict, clip: dict, ref: str, state: str, post_id: Optional[int] = None,
            at: Optional[datetime] = None) -> dict:
    return {"clip.key": f"{job['id']}/{clip['id']}", "post.id": post_id, "post.ref": ref, "state": state,
            "scheduled_at": iso(at) if at else None}


async def _already(db, ctx: b.RunContext, job: dict, clip: dict, ref: str) -> Optional[b.Outcome]:
    try:
        await pc.check_ref_free(db, ctx.tenant, ref)
        return None
    except pc.DuplicateRef as e:
        post = await db.get(CmPost, e.post_id)
    out = _output(job, clip, ref, "already", post.id)
    created = post.created_at.replace(tzinfo=timezone.utc).timestamp()
    # Les ids de clip se réutilisent après une nouvelle sélection : la publication d'un clip précédent du même numéro
    # garde la référence tant qu'elle est au planning.
    if clip.get("created_at") is not None and created < clip["created_at"]:
        return b.Outcome("failed", OLDER_POST, {**out, "message": OLDER_POST}, attempts=0)
    return b.Outcome("ok", None, out, attempts=0)


def _refusal(e: pc.PostCreateError, out: dict) -> b.Outcome:
    message = (e.message or "Publication refusée.")[:MESSAGE_MAX]
    out = {**out, "state": "refused", "message": message}
    if isinstance(e, pc.DailyLimit):
        return b.Outcome("skipped", R.QUOTA, out)
    if isinstance(e, pc.StorageFull):
        return b.Outcome("skipped", R.STORAGE_REQUIRED, out)
    if isinstance(e, pc.AccessRefused):
        return b.Outcome("skipped", R.ACCESS_REMOVED, out)
    return b.Outcome("failed", message, out)


async def run(ctx: b.RunContext, params: dict) -> b.Outcome:
    found = _clip_of(ctx, params.get("clip"))
    if isinstance(found, b.Outcome):
        return found
    job, clip = found
    accounts, refused = await _accounts(ctx, params.get("accounts"))
    if refused:
        return refused
    opts = _options(params, accounts)
    ref = publications.clip_ref(job["id"], clip["id"])
    caption = str(params.get("caption") or "").strip()
    texts = _texts(clip, caption)
    post_caption = caption or "\n\n".join(
        x for x in ((clip.get("caption") or "").strip(), " ".join(clip.get("hashtags") or [])) if x)
    cover = _clip_dir(job, clip) / "cover.jpg"
    async with AsyncSessionLocal() as db:
        done = await _already(db, ctx, job, clip, ref)
        if done:
            return done
        slots = await autoschedule.free_slots(db, opts, 1, datetime.now(timezone.utc))
        if not slots:
            return b.Outcome("skipped", R.NO_FREE_SLOT, {**_output(job, clip, ref, "refused"), "message": NO_SLOT})
        user = await db.get(User, ctx.owner.id)
        try:
            post, targets = await pc.create_video_post(
                db, user, str(_clip_dir(job, clip) / "clip.mp4"), title=(clip.get("title") or "Clip")[:pc.TITLE_MAX],
                caption=post_caption[:CAPTION_MAX],
                targets=autoschedule.targets_for(opts, texts, slots[0], None, job.get("language")),
                org_id=_owner_drawer(ctx), ref=ref, cover=str(cover) if cover.is_file() else None,
                file_name=_file_name(clip), launch=False)
        except pc.DuplicateRef:
            return await _already(db, ctx, job, clip, ref) or b.Outcome("failed", R.INVALID, attempts=0)
        except pc.PostCreateError as e:
            return _refusal(e, _output(job, clip, ref, "refused"))
    return b.Outcome("ok", None, _output(job, clip, ref, "scheduled", post.id, slots[0]),
                     produced=(("post", post.id), *(("target", t.id) for t in targets)))


async def dry_run(ctx: b.RunContext, params: dict) -> b.Outcome:
    """Clip, comptes et prochain créneau lus sans rien écrire."""
    found = _clip_of(ctx, params.get("clip"))
    if isinstance(found, b.Outcome):
        return found
    job, clip = found
    accounts, refused = await _accounts(ctx, params.get("accounts"))
    if refused:
        return refused
    ref = publications.clip_ref(job["id"], clip["id"])
    done = await _already(ctx.db, ctx, job, clip, ref)
    if done:
        return done
    slots = await autoschedule.free_slots(ctx.db, _options(params, accounts), 1, datetime.now(timezone.utc))
    if not slots:
        return b.Outcome("skipped", R.NO_FREE_SLOT, {**_output(job, clip, ref, "refused"), "message": NO_SLOT})
    return b.Outcome("ok", None, _output(job, clip, ref, "scheduled", None, slots[0]))
