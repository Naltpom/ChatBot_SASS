"""Lancement de cm.chapote.fr : état public, liste d'attente (formulaire bêta) et administration.

- `GET  /api/cm/launch/status` (public) : bêta privée ou ouvert, maintenance et sa fin prévue.
- `GET  /api/cm/launch/me` : mon accès (ok | waitlist | maintenance), mon formulaire, ma place. Première visite
  sur la liste d'attente : la place est réservée tout de suite (ligne créée, numéro donné).
- `PUT  /api/cm/launch/me` : remplir ou modifier mon formulaire bêta.
- `DELETE /api/cm/launch/me` : effacer mes réponses (pseudos, message, test Android) et ne plus être prévenu ;
  la place reste (quitter vraiment = supprimer son compte).
- Superadmin : `GET /admin` (liste + chiffres), `POST /admin/{user_id}/access` (donner ou retirer
  l'accès bêta, e-mail de bienvenue), `GET /admin/export.csv` et `GET /admin/play.csv` (adresses à
  coller dans la Play Console), `POST /admin/notify-open` (e-mail d'ouverture, une fois par personne).

Règles d'accès : services/cm_launch.py. Ces routes ne sont jamais bloquées par la garde.
"""
import csv
import io
import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user, require_superadmin
from src.core.time import utcnow
from src.i18n import tr
from src.models.cm_launch import ACCOUNTS, PRICES, ROLES, CmWaitlist
from src.models.user import User
from src.services import cm_launch as launch
from src.services.email_service import HELLO_EMAIL, HELLO_FROM, _greeting, send_account_email
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm/launch", tags=["cm-launch"])

form_limiter = RateLimiter("rl:cmlaunch:", 30, 3600)

HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
YOUTUBE_RE = re.compile(r"^(@[A-Za-z0-9._-]{3,30}|(https?://)?(www\.|m\.)?youtube\.com/[A-Za-z0-9@/._?=&-]{2,90})$")
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,189}\.[^\s@]{2,}$")
PAGE = 500


# --------------------------------------------------------------------------
# Public et personne connectée
# --------------------------------------------------------------------------

async def _count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(CmWaitlist))).scalar() or 0)


@router.get("/status")
async def launch_status(response: Response, db: AsyncSession = Depends(get_db)):
    """État public. `waitlist_count` : vrai nombre d'inscrits sur la liste, seulement à partir de
    CM_WAITLIST_SHOW_MIN (sinon null : rien d'affiché)."""
    response.headers["Cache-Control"] = "no-store"
    st = launch.public_state()
    n = await _count(db) if not st["available"] else 0
    return {**st, "waitlist_count": n if n >= max(1, settings.CM_WAITLIST_SHOW_MIN) else None}


def _handle(value: Optional[str], label: str) -> Optional[str]:
    v = (value or "").strip()
    if not v:
        return None
    v = re.sub(r"^https?://(www\.)?(instagram\.com|tiktok\.com)/@?", "", v).strip("/").lstrip("@")
    if not HANDLE_RE.match(v):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Pseudo {label} invalide.")
    return v


def _youtube(value: Optional[str]) -> Optional[str]:
    v = (value or "").strip()
    if not v:
        return None
    if not v.startswith(("@", "http", "www.", "youtube.", "m.")):
        v = "@" + v
    if not YOUTUBE_RE.match(v):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Chaîne YouTube invalide : @pseudo ou lien de la chaîne.")
    return v


class FormIn(BaseModel):
    name: Optional[str] = Field(None, max_length=80)          # prénom ou nom affiché (compte Chapote)
    role: Optional[Literal[ROLES]] = None                    # type: ignore[valid-type]
    accounts: Optional[Literal[ACCOUNTS]] = None             # type: ignore[valid-type]
    price: Optional[Literal[PRICES]] = None                  # type: ignore[valid-type]
    instagram: Optional[str] = Field(None, max_length=120)
    tiktok: Optional[str] = Field(None, max_length=120)
    youtube: Optional[str] = Field(None, max_length=160)
    android: bool = False
    play_email: Optional[str] = Field(None, max_length=254)
    notify: bool = True
    message: Optional[str] = Field(None, max_length=1000)
    lang: Optional[Literal["fr", "en"]] = None


def _entry_out(e: Optional[CmWaitlist]) -> Optional[dict]:
    if e is None:
        return None
    return {
        "role": e.role, "accounts": e.accounts, "price": e.price, "instagram": e.instagram, "tiktok": e.tiktok,
        "youtube": e.youtube, "android": e.android, "play_email": e.play_email, "notify": e.notify,
        "message": e.message, "created_at": e.created_at.isoformat() + "Z" if e.created_at else None,
        "filled_at": e.filled_at.isoformat() + "Z" if e.filled_at else None,
        "invited_at": e.invited_at.isoformat() + "Z" if e.invited_at else None,
    }


async def _position(db: AsyncSession, e: Optional[CmWaitlist]) -> Optional[int]:
    """Mon numéro dans la liste : CM_WAITLIST_START pour la plus ancienne inscription, puis +1."""
    if e is None:
        return None
    n = (await db.execute(select(func.count()).select_from(CmWaitlist).where(
        or_(CmWaitlist.created_at < e.created_at,
            (CmWaitlist.created_at == e.created_at) & (CmWaitlist.user_id < e.user_id))))).scalar()
    return int(n or 0) + max(0, settings.CM_WAITLIST_START)


async def _me_out(db: AsyncSession, user: User, request: Optional[Request] = None) -> dict:
    from src.services import cm_provisional
    prov = await cm_provisional.of(db, user.id)
    if prov is not None:
        # Compte provisoire (parcours d'inscription) : ni liste d'attente ni e-mail ; le site reste sur le parcours.
        return {**launch.public_state(), "access": "provisional", "journey": prov.journey, "staff": False,
                "beta": False, "entry": None, "position": None, "total": await _count(db), "play_test_url": None}
    e = await db.get(CmWaitlist, user.id)
    access = await launch.access_for(db, user)
    if e is None and access == launch.WAITLIST:
        # Première visite sur la liste d'attente : place réservée (numéro), même sans formulaire.
        lang = "en" if request is not None and (request.headers.get("x-chapote-lang") or "").lower() == "en" else "fr"
        e = CmWaitlist(user_id=user.id, created_at=utcnow(), updated_at=utcnow(), notify=True, lang=lang)
        db.add(e)
        try:
            await db.commit()
        except IntegrityError:                   # deux onglets à la fois : la ligne existe déjà
            await db.rollback()
            e = await db.get(CmWaitlist, user.id)
    beta = user.cm_access == "beta"
    position = await _position(db, e)
    if e is not None and access == launch.WAITLIST and e.welcomed_at is None:
        await _send_welcome(db, user, e, position)
    return {
        **launch.public_state(),
        "access": access,
        "staff": launch.is_staff(user),
        "beta": beta,
        "entry": _entry_out(e),
        "position": position,
        "total": await _count(db),
        "play_test_url": (settings.CM_PLAY_TEST_URL or None) if (beta and e is not None and e.android) else None,
    }


@router.get("/me")
async def launch_me(request: Request, response: Response, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return await _me_out(db, user, request)


@router.put("/me")
async def put_form(body: FormIn, request: Request, db: AsyncSession = Depends(get_db),
                   user: User = Depends(get_current_user)):
    if not await form_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de modifications : réessayez dans une heure.")
    play = (body.play_email or "").strip().lower() or None
    if body.android and not play:
        play = user.email.lower()
    if play and not EMAIL_RE.match(play):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Adresse Google Play invalide.")
    e = await db.get(CmWaitlist, user.id)
    if e is None:
        e = CmWaitlist(user_id=user.id, created_at=utcnow())
        db.add(e)
    name = " ".join((body.name or "").split())
    if name:
        user.name = name
    e.role = body.role
    e.accounts = body.accounts
    e.price = body.price
    e.instagram = _handle(body.instagram, "Instagram")
    e.tiktok = _handle(body.tiktok, "TikTok")
    e.youtube = _youtube(body.youtube)
    e.android = body.android
    e.play_email = play if body.android else None
    e.notify = body.notify
    e.message = (body.message or "").strip()[:1000] or None
    e.lang = body.lang or ("en" if (request.headers.get("x-chapote-lang") or "").lower() == "en" else "fr")
    e.updated_at = e.filled_at = utcnow()
    await db.commit()
    return await _me_out(db, user)


@router.delete("/me")
async def clear_form(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    e = await db.get(CmWaitlist, user.id)
    if e is not None:
        for k in ("role", "accounts", "price", "instagram", "tiktok", "youtube", "play_email", "message", "filled_at"):
            setattr(e, k, None)
        e.android = False
        e.notify = False
        e.updated_at = utcnow()
        await db.commit()
    return await _me_out(db, user)


# --------------------------------------------------------------------------
# Administration (superadmin)
# --------------------------------------------------------------------------

def _row(e: CmWaitlist, u: User) -> dict:
    return {"user_id": u.id, "email": u.email, "name": u.name, "cm_access": u.cm_access,
            "signup_at": u.created_at.isoformat() + "Z" if u.created_at else None, **(_entry_out(e) or {}),
            "lang": e.lang, "notified_at": e.notified_at.isoformat() + "Z" if e.notified_at else None}


@router.get("/admin")
async def admin_list(q: Optional[str] = Query(None, max_length=100),
                     only: Optional[Literal["android", "waiting", "beta"]] = None,
                     db: AsyncSession = Depends(get_db), _: User = Depends(require_superadmin)):
    stmt = select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.name).like(like),
                              func.lower(func.coalesce(CmWaitlist.instagram, "")).like(like),
                              func.lower(func.coalesce(CmWaitlist.tiktok, "")).like(like),
                              func.lower(func.coalesce(CmWaitlist.youtube, "")).like(like)))
    if only == "android":
        stmt = stmt.where(CmWaitlist.android.is_(True))
    elif only == "waiting":
        stmt = stmt.where(or_(User.cm_access.is_(None), User.cm_access.notin_(launch.GRANTED)))
    elif only == "beta":
        stmt = stmt.where(User.cm_access == "beta")
    rows = (await db.execute(stmt.order_by(CmWaitlist.created_at.asc()).limit(PAGE))).all()

    async def count(*where) -> int:
        s = select(func.count()).select_from(CmWaitlist).join(User, User.id == CmWaitlist.user_id)
        return int((await db.execute(s.where(*where) if where else s)).scalar() or 0)
    stats = {
        "total": await count(),
        "android": await count(CmWaitlist.android.is_(True)),
        # Volontaires Android avec l'accès bêta : ceux de play.csv, à inviter au test Google Play.
        "android_beta": await count(CmWaitlist.android.is_(True), User.cm_access.in_(launch.GRANTED)),
        "notify": await count(CmWaitlist.notify.is_(True)),
        "beta": await count(User.cm_access == "beta"),
        "to_notify": await count(CmWaitlist.notify.is_(True), CmWaitlist.notified_at.is_(None)),
    }
    prices = dict((await db.execute(select(CmWaitlist.price, func.count()).where(CmWaitlist.price.isnot(None))
                                    .group_by(CmWaitlist.price))).all())
    stats["prices"] = {p: int(prices.get(p, 0)) for p in PRICES}
    return {**launch.public_state(), "stats": stats, "rows": [_row(e, u) for e, u in rows],
            "play_test_url": settings.CM_PLAY_TEST_URL or None}


class AccessIn(BaseModel):
    access: Optional[Literal["beta", "actif"]] = None
    email: bool = True


def _beta_email(user: User, e: Optional[CmWaitlist]) -> tuple[str, str]:
    lang = e.lang if e else None
    url = settings.CM_URL.rstrip("/")
    lines = [_greeting(user.name or "", lang), "",
             tr("Bonne nouvelle : vous faites partie de la bêta de Chapote CM. Votre accès est ouvert.", lang), "",
             f"{url}/planning", ""]
    if e is not None and e.android:
        lines += [tr("Pour l'app Android : rejoignez le test sur Google Play avec le compte Google que vous nous avez donné.", lang)]
        if settings.CM_PLAY_TEST_URL:
            # Pas seul sur sa ligne : sinon le gabarit en ferait un 2e bouton « Ouvrir Chapote CM ».
            lines += ["", tr("Lien du test Android : {}", lang).replace("{}", settings.CM_PLAY_TEST_URL)]
        lines += ["", tr("Google Play demande de garder l'app installée 14 jours pendant le test.", lang), ""]
    lines += [tr("Vos retours sont la vraie monnaie de la bêta : répondez simplement à cet e-mail.", lang), "",
              tr("Nathan, créateur de Chapote", lang)]
    return tr("Votre accès à la bêta de Chapote CM", lang), "\n".join(lines)


def _welcome_email(user: User, e: CmWaitlist, position: Optional[int]) -> tuple[str, str]:
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    lines = [_greeting(user.name or "", lang), "",
             tr("Votre place sur la liste de Chapote CM est réservée : vous êtes le n° {}.", lang)
             .replace("{}", str(position or "")).replace("n° ", "n°\u00a0"), "",
             tr("Nous ouvrons la bêta par petits groupes, pour écouter chaque retour. Vous recevrez un e-mail dès que votre accès est prêt.", lang), "",
             tr("En attendant, complétez votre profil bêta (une minute) : c'est ce qui nous aide à choisir les premiers bêta-testeurs, et les testeurs de l'app Android passent en premier.", lang), "",
             f"{url}/", "",
             tr("Une question, une idée ? Répondez simplement à cet e-mail.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Votre place est réservée · Chapote CM", lang), "\n".join(lines)


async def _send_welcome(db: AsyncSession, user: User, e: CmWaitlist, position: Optional[int]) -> None:
    """E-mail « vous êtes sur la liste », une seule fois par personne (réservation atomique : deux onglets
    ouverts en même temps n'envoient qu'un e-mail). Aussi pour les inscrits d'avant cet e-mail, à leur visite."""
    now = utcnow()
    res = await db.execute(sa_update(CmWaitlist).where(CmWaitlist.user_id == e.user_id, CmWaitlist.welcomed_at.is_(None))
                           .values(welcomed_at=now).execution_options(synchronize_session=False))
    await db.commit()
    if not res.rowcount:
        return
    e.welcomed_at = now
    subject, text = _welcome_email(user, e, position)
    send_account_email([user.email], subject, text, error_label="cm waitlist welcome", kind="cm_waitlist",
                       from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang)


def _open_email(user: User, e: CmWaitlist) -> tuple[str, str]:
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    lines = [_greeting(user.name or "", lang), "",
             tr("Chapote CM est ouvert : vous pouvez planifier vos vidéos sur TikTok, YouTube et Instagram dès maintenant.", lang), "",
             f"{url}/planning", "",
             tr("Vous recevez cet e-mail parce que vous avez demandé à être prévenu à l'ouverture.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Chapote CM est ouvert", lang), "\n".join(lines)


@router.post("/admin/{user_id}/access")
async def admin_access(user_id: int, body: AccessIn, db: AsyncSession = Depends(get_db),
                       _: User = Depends(require_superadmin)):
    u = await db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    e = await db.get(CmWaitlist, user_id)
    before = u.cm_access
    u.cm_access = body.access
    if e is not None and body.access and before not in launch.GRANTED:
        e.invited_at = utcnow()
    await db.commit()
    if body.email and body.access and before not in launch.GRANTED:
        subject, text = _beta_email(u, e)
        send_account_email([u.email], subject, text, error_label="cm beta access", kind="cm_beta",
                           from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang if e else None)
    return {"user_id": u.id, "cm_access": u.cm_access}


def _csv(rows: list[list[str]], name: str) -> Response:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/admin/export.csv")
async def admin_export(db: AsyncSession = Depends(get_db), _: User = Depends(require_superadmin)):
    rows = (await db.execute(select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
                             .order_by(CmWaitlist.created_at.asc()))).all()
    out = [["email", "nom", "acces", "role", "comptes", "prix_par_mois", "instagram", "tiktok", "youtube", "android",
            "email_google_play", "prevenir", "message", "inscrit_le"]]
    for e, u in rows:
        out.append([u.email, u.name, u.cm_access or "liste", e.role or "", e.accounts or "", e.price or "", e.instagram or "",
                    e.tiktok or "", e.youtube or "", "oui" if e.android else "non", e.play_email or "",
                    "oui" if e.notify else "non", (e.message or "").replace("\n", " "),
                    e.created_at.strftime("%Y-%m-%d %H:%M") if e.created_at else ""])
    return _csv(out, "chapote-cm-beta.csv")


@router.get("/admin/play.csv")
async def admin_play(only_beta: bool = True, db: AsyncSession = Depends(get_db),
                     _: User = Depends(require_superadmin)):
    """Adresses Google des testeurs Android, une par ligne : le format de la liste de diffusion des
    testeurs de la Play Console (« Importer un fichier CSV »)."""
    stmt = (select(CmWaitlist.play_email).join(User, User.id == CmWaitlist.user_id)
            .where(CmWaitlist.android.is_(True), CmWaitlist.play_email.isnot(None)))
    if only_beta:
        stmt = stmt.where(User.cm_access.in_(launch.GRANTED))
    emails = sorted({x for x in (await db.execute(stmt)).scalars().all() if x})
    return _csv([[x] for x in emails], "testeurs-google-play.csv")


@router.post("/admin/notify-open")
async def admin_notify_open(db: AsyncSession = Depends(get_db), _: User = Depends(require_superadmin)):
    if not launch.available():
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Chapote CM n'est pas encore ouvert : passez CM_APP_AVAILABLE=true d'abord.")
    rows = (await db.execute(select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
                             .where(CmWaitlist.notify.is_(True), CmWaitlist.notified_at.is_(None),
                                    User.is_active.is_(True)))).all()
    now = utcnow()
    for e, u in rows:
        e.notified_at = now
    await db.commit()
    for e, u in rows:
        subject, text = _open_email(u, e)
        send_account_email([u.email], subject, text, error_label="cm open notify", kind="cm_open",
                           from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang)
    return {"sent": len(rows)}
