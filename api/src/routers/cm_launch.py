"""Lancement de cm.chapote.fr : état public, liste d'attente (formulaire bêta) et administration.

- `GET  /api/cm/launch/status` (public) : bêta privée ou ouvert, maintenance et sa fin prévue.
- `GET  /api/cm/launch/me` : mon accès (ok | waitlist | maintenance), mon questionnaire, ma place,
  `email_confirmed`. Première visite sur la liste d'attente : la ligne est créée tout de suite, sans e-mail ; le
  numéro (`position`) n'est donné qu'à un compte confirmé (services/cm_launch.email_confirmed), sinon null.
- `PUT  /api/cm/launch/me` : enregistrer le questionnaire. `final` faux = brouillon d'une étape (reprise au même
  endroit, progression visible dans l'administration) ; `final` vrai (défaut, app mobile) = demande finalisée :
  `filled_at`, et l'e-mail « ton ticket » une fois, tout de suite si le compte est confirmé, sinon par la tâche
  planifiée dans la minute qui suit la confirmation (`send_tickets_due`). Sans finalisation, une relance part une
  semaine après l'inscription (`remind_due`).
- `POST /api/cm/launch/me/timing` : le chrono du questionnaire, envoyé aussi quand l'onglet se ferme (fetch keepalive).
  L'API tient la référence : chaque envoi est borné par le temps écoulé depuis le précédent (`_merge_timing`), et
  `GET /me` le rend pour reprendre le chrono où il était. `speed` : « plus rapide que X % des inscrits ».
- `DELETE /api/cm/launch/me` : effacer mes réponses (pseudos, message, tests des apps) et ne plus être prévenu ;
  la place reste (quitter vraiment = supprimer son compte).
- Superadmin : `GET /admin` (liste + chiffres), `POST /admin/{user_id}/access` (donner ou retirer
  l'accès bêta, e-mail de bienvenue), `GET /admin/export.csv` et `GET /admin/play.csv` (adresses à
  coller dans la Play Console), `POST /admin/notify-open` (e-mail d'ouverture, une fois par personne).

Règles d'accès : services/cm_launch.py. Ces routes ne sont jamais bloquées par la garde.
"""
import csv
import io
import re
import statistics
import time
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.security import get_current_user
from src.services import memberships

require_cm_admin = memberships.require_admin("cm")
from src.core.time import utcnow
from src.i18n import tr, trf
from src.models.cm_launch import ACCOUNTS, MAX_NETWORKS, NETWORKS, PRICES, ROLES, SCREENS, STEP_DONE, CmWaitlist
from src.models.user import User
from src.services import cm_launch as launch
from src.services.email_service import HELLO_EMAIL, HELLO_FROM, send_account_email
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm/launch", tags=["cm-launch"])

form_limiter = RateLimiter("rl:cmlaunch:", 120, 3600)   # questionnaire : un enregistrement par étape
timing_limiter = RateLimiter("rl:cmlaunch-t:", 240, 3600)  # chrono : aussi à chaque fois que l'onglet se cache

HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
YOUTUBE_RE = re.compile(r"^(@[A-Za-z0-9._-]{3,30}|(https?://)?(www\.|m\.)?youtube\.com/[A-Za-z0-9@/._?=&-]{2,90})$")
EMAIL_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,189}\.[^\s@]{2,}$")
PAGE = 500


# --------------------------------------------------------------------------
# Public et personne connectée
# --------------------------------------------------------------------------

async def _count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(CmWaitlist).where(launch.counted_sql()))).scalar() or 0)


@router.get("/status")
async def launch_status(response: Response, db: AsyncSession = Depends(get_db)):
    """État public. `waitlist_count` : vrai nombre d'inscrits confirmés sur la liste, seulement à partir de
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


def _account(p: str, value: Optional[str]) -> Optional[str]:
    # Hors registre (contrat, routers/cm_launch:76) : réseaux du questionnaire de liste d'attente
    # (models.cm_launch.NETWORKS), pas des comptes connectés ; littéraux gardés.
    return _youtube(value) if p == "youtube" else _handle(value, "Instagram" if p == "instagram" else "TikTok")


class NetIn(BaseModel):
    p: Literal[NETWORKS]                                     # type: ignore[valid-type]
    h: Optional[str] = Field(None, max_length=160)


DAY_MS = 86_400_000
SLACK_MS = 5_000          # écart toléré entre l'horloge du navigateur et celle du serveur, par envoi
FIRST_MAX_MS = 1_800_000  # premier envoi : rien pour comparer, 30 minutes au plus


class StepTimeIn(BaseModel):
    ms: int = Field(0, ge=0, le=DAY_MS)                      # temps actif sur l'écran (toutes visites)
    first_ms: Optional[int] = Field(None, ge=0, le=DAY_MS)   # avant le premier choix / la première frappe
    visits: int = Field(0, ge=0, le=1000)


class TimingIn(BaseModel):
    active_ms: int = Field(0, ge=0, le=DAY_MS)               # temps actif total (onglet visible)
    steps: dict[Literal[SCREENS], StepTimeIn] = Field(default_factory=dict)  # type: ignore[valid-type]
    backs: int = Field(0, ge=0, le=1000)                     # retours en arrière
    resumes: int = Field(0, ge=0, le=1000)                   # pauses : onglet quitté puis repris
    edits: int = Field(0, ge=0, le=1000)                     # modifications depuis le ticket


def _iso(d: datetime) -> str:
    return d.isoformat() + "Z"


def _parse(v) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(v).rstrip("Z")) if v else None
    except ValueError:
        return None


def _merge_timing(e: CmWaitlist, t: TimingIn, final: bool = False) -> None:
    """Le chrono envoyé par le site, gardé par l'API : jamais en arrière, et jamais plus que le temps écoulé côté
    serveur depuis l'envoi précédent (plus une petite marge). Une fois la demande finalisée, le temps est figé :
    seules les modifications depuis le ticket sont encore comptées."""
    now = utcnow()
    prev = dict(e.timing or {})
    if e.active_ms is not None:
        prev["edits"] = max(int(prev.get("edits") or 0), t.edits)
        prev["last_at"] = _iso(now)
        e.timing = prev
        return
    last = _parse(prev.get("last_at"))
    before = int(prev.get("active_ms") or 0)
    room = (now - last).total_seconds() * 1000 + SLACK_MS if last else FIRST_MAX_MS
    active = max(before, min(t.active_ms, before + int(room)))
    # Écran par écran : un envoi sans un écran ne l'efface pas, et son temps ne recule pas.
    steps = {k: v for k, v in (prev.get("steps") or {}).items() if k in SCREENS and isinstance(v, dict)}
    for k, v in t.steps.items():
        old = steps.get(k) or {}
        if v.ms >= int(old.get("ms") or 0):
            steps[k] = {"ms": v.ms, "first_ms": v.first_ms if v.first_ms is not None else old.get("first_ms"),
                        "visits": max(v.visits, int(old.get("visits") or 0))}
    out = {"started_at": prev.get("started_at") or _iso(now), "last_at": _iso(now), "active_ms": active, "steps": steps,
           "backs": max(t.backs, int(prev.get("backs") or 0)), "resumes": max(t.resumes, int(prev.get("resumes") or 0)),
           "edits": t.edits}
    if final:
        out["finished_at"] = _iso(now)
        e.active_ms = active
    e.timing = out


def _timing_out(e: CmWaitlist) -> Optional[dict]:
    tm = e.timing or None
    if not tm:
        return None
    return {k: tm.get(k) for k in ("active_ms", "steps", "backs", "resumes", "edits", "finished_at")}


async def _speed(db: AsyncSession, e: Optional[CmWaitlist]) -> Optional[dict]:
    """« Plus rapide que X % des inscrits » : parmi les demandes finalisées avec un chrono des comptes confirmés,
    à partir de 5."""
    if e is None or e.active_ms is None:
        return None
    total = int((await db.execute(select(func.count()).select_from(CmWaitlist)
                                  .where(CmWaitlist.active_ms.isnot(None), launch.counted_sql()))).scalar() or 0)
    if total < 5:
        return None
    slower = int((await db.execute(select(func.count()).select_from(CmWaitlist)
                                   .where(CmWaitlist.active_ms > e.active_ms, launch.counted_sql()))).scalar() or 0)
    return {"faster_than": round(slower * 100 / (total - 1)), "count": total}


class FormIn(BaseModel):
    name: Optional[str] = Field(None, max_length=80)          # prénom ou nom affiché (compte Chapote)
    role: Optional[Literal[ROLES]] = None                    # type: ignore[valid-type]
    accounts: Optional[Literal[ACCOUNTS]] = None             # type: ignore[valid-type]
    price: Optional[Literal[PRICES]] = None                  # type: ignore[valid-type]
    instagram: Optional[str] = Field(None, max_length=120)
    tiktok: Optional[str] = Field(None, max_length=120)
    youtube: Optional[str] = Field(None, max_length=160)
    # Tous les comptes, dans l'ordre (site) ; absent (app mobile) : les trois champs ci-dessus.
    networks: Optional[list[NetIn]] = Field(None, max_length=MAX_NETWORKS)
    android: bool = False
    ios: Optional[bool] = None                               # absent : inchangé (l'app mobile ne le connaît pas)
    play_email: Optional[str] = Field(None, max_length=254)
    notify: bool = True
    message: Optional[str] = Field(None, max_length=1000)
    lang: Optional[Literal["fr", "en"]] = None
    step: Optional[int] = Field(None, ge=0, le=STEP_DONE)    # étape franchie (on ne recule jamais)
    final: bool = True                                       # faux : brouillon d'une étape du questionnaire
    timing: Optional[TimingIn] = None                        # chrono du questionnaire (site)


def _networks(e: CmWaitlist) -> list[dict]:
    if e.networks is not None:
        return [{"p": n["p"], "h": n["h"]} for n in e.networks if isinstance(n, dict) and n.get("p") in NETWORKS and n.get("h")]
    return [{"p": p, "h": getattr(e, p)} for p in NETWORKS if getattr(e, p)]


def _entry_out(e: Optional[CmWaitlist]) -> Optional[dict]:
    if e is None:
        return None
    # Champs du questionnaire de liste d'attente (hors registre), pas des comptes connectés.
    return {
        "role": e.role, "accounts": e.accounts, "price": e.price, "instagram": e.instagram, "tiktok": e.tiktok,
        "youtube": e.youtube, "networks": _networks(e), "android": e.android, "ios": bool(e.ios),
        "play_email": e.play_email, "notify": e.notify, "step": e.step or 0, "timing": _timing_out(e),
        "message": e.message, "created_at": e.created_at.isoformat() + "Z" if e.created_at else None,
        "filled_at": e.filled_at.isoformat() + "Z" if e.filled_at else None,
        "invited_at": e.invited_at.isoformat() + "Z" if e.invited_at else None,
    }


async def _position(db: AsyncSession, e: Optional[CmWaitlist]) -> Optional[int]:
    """Mon numéro parmi les comptes confirmés : CM_WAITLIST_START pour la plus ancienne inscription, puis +1."""
    if e is None:
        return None
    n = (await db.execute(select(func.count()).select_from(CmWaitlist).where(
        launch.counted_sql(),
        or_(CmWaitlist.created_at < e.created_at,
            (CmWaitlist.created_at == e.created_at) & (CmWaitlist.user_id < e.user_id))))).scalar()
    return int(n or 0) + max(0, settings.CM_WAITLIST_START)


async def _me_out(db: AsyncSession, user: User, request: Optional[Request] = None) -> dict:
    from src.services import cm_provisional
    prov = await cm_provisional.of(db, user.id)
    if prov is not None:
        # Compte provisoire (parcours d'inscription) : ni liste d'attente ni e-mail ; le site reste sur le parcours.
        return {**launch.public_state(), "access": "provisional", "journey": prov.journey, "staff": False,
                "beta": False, "entry": None, "position": None, "total": await _count(db), "play_test_url": None,
                "email_confirmed": launch.email_confirmed(user)}
    e = await db.get(CmWaitlist, user.id)
    await memberships.ensure(db, user, "cm")         # adhésion à cm : membre, ou liste d'attente (« Rejoindre la bêta »)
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
    confirmed = launch.email_confirmed(user)
    return {
        **launch.public_state(),
        "access": access,
        "staff": launch.is_staff(user),
        "beta": beta,
        "email_confirmed": confirmed,
        "entry": _entry_out(e),
        "position": await _position(db, e) if confirmed else None,
        "speed": await _speed(db, e) if confirmed else None,
        "total": await _count(db),
        "play_test_url": (settings.CM_PLAY_TEST_URL or None) if (beta and e is not None and e.android) else None,
    }


def _signup_label(user: User) -> str:
    """Comment l'administration reconnaît la personne : son nom, sauf s'il vient de l'adresse (alors l'adresse)."""
    return " ".join((user.name or "").split()) if _first_name(user) else (user.email or "")


# Notification aux superadmins : pas à l'arrivée, mais une fois la personne partie (5 minutes sans rien faire
# sur le questionnaire : marge pour un réseau lent ou un onglet en arrière-plan), avec ce qu'elle a fait. Une
# seule par personne (`admin_notice` = « first »), puis une seconde si elle revient finir plus tard (« done »).
QUIET = timedelta(minutes=5)
SCREEN_LABEL = {"intro": ("l'accueil", "the welcome screen"), "role": ("Profil", "Profile"),
                "accounts": ("Nombre de comptes", "Number of accounts"), "networks": ("Réseaux", "Networks"),
                "price": ("Budget", "Budget"), "tests": ("Tests des apps", "App testing"), "message": ("Dernier mot", "Last word")}
ROLE_LABEL = {"cm": ("Community manager", "Community manager"), "createur": ("Créateur ou créatrice", "Creator"),
              "agence": ("Agence", "Agency"), "marque": ("Marque", "Brand"), "autre": ("Autre", "Other")}
ACCOUNTS_LABEL = {"1": ("1 compte", "1 account"), "2-5": ("2 à 5 comptes", "2 to 5 accounts"),
                  "6-20": ("6 à 20 comptes", "6 to 20 accounts"), "20+": ("plus de 20 comptes", "more than 20 accounts")}
PRICE_LABEL = {"gratuit": ("gratuit seulement", "free only"), "0-5": ("moins de 5 €/mois", "under €5/month"),
               "5-10": ("5 à 10 €/mois", "€5–10/month"), "10-20": ("10 à 20 €/mois", "€10–20/month"),
               "20-50": ("20 à 50 €/mois", "€20–50/month"), "50+": ("plus de 50 €/mois", "over €50/month"),
               "nsp": ("budget : ne sait pas", "budget: not sure")}


def _signup_label(user: User) -> str:
    """Comment l'administration reconnaît la personne : son prénom, sinon l'adresse (nom tiré de l'adresse)."""
    return _first_name(user) or (user.email or "")


def _pct(step: int) -> int:
    """Progression affichée sur l'écran où la personne s'est arrêtée (même règle que le site : 40 % puis +10)."""
    return 0 if step <= 0 else min(90, 40 + (step - 1) * 10)


def _summary(e: CmWaitlist, en: bool) -> str:
    k = 1 if en else 0
    parts = [ROLE_LABEL[e.role][k] if e.role in ROLE_LABEL else None,
             ACCOUNTS_LABEL[e.accounts][k] if e.accounts in ACCOUNTS_LABEL else None,
             PRICE_LABEL[e.price][k] if e.price in PRICE_LABEL else None]
    n = len(_networks(e))
    if n:
        parts.append((f"{n} account" + ("s" if n > 1 else "")) if en else f"{n} compte{'s' if n > 1 else ''} indiqué{'s' if n > 1 else ''}")
    if e.active_ms:
        s = round(e.active_ms / 1000)
        parts.append(f"done in {s} s" if en else f"bouclé en {s} s")
    return " · ".join(p for p in parts if p)


def admin_notice(e: CmWaitlist, user: User) -> Optional[tuple[str, object, object]]:
    """(étape, titre, texte) de la notification à envoyer pour cette personne, ou None. Titre et texte : fonctions
    de la langue du destinataire. Neutre : « a rejoint », « est de retour » (on ne connaît pas le genre)."""
    who = _signup_label(user)
    if e.admin_notice is None:
        if e.filled_at:
            return ("done",
                    lambda lang: f"{who} joined the beta and finished the questions, hooray!" if lang == "en"
                    else f"{who} a rejoint la bêta et a terminé le questionnaire, hourra !",
                    lambda lang: _summary(e, lang == "en"))
        step = int(e.step or 0)
        screen = SCREENS[min(step, len(SCREENS) - 1)]
        where = SCREEN_LABEL[screen]
        body = (lambda lang: "Left the page without starting the questions." if lang == "en"
                else "A quitté la page sans commencer le questionnaire.") if step <= 0 else (
            lambda lang, p=_pct(step): f"Left the page at {p}% (question: {where[1]})." if lang == "en"
            else f"A quitté la page à {p} % (question : {where[0]}).")
        return ("first",
                lambda lang: f"{who} joined the beta" if lang == "en" else f"{who} a rejoint la bêta",
                body)
    if e.admin_notice == "first" and e.filled_at:
        return ("done",
                lambda lang: f"{who} is back: questions finished, 100%! Nice!" if lang == "en"
                else f"{who} est de retour : questionnaire terminé à 100 %, chouette !",
                lambda lang: _summary(e, lang == "en"))
    return None


async def notify_admins_due(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Tâche planifiée (chaque minute) : les personnes confirmées, calmes depuis 5 minutes, dont l'administration n'a
    pas encore eu la nouvelle. Rend le nombre de notifications envoyées (une par personne et par superadmin)."""
    from src.services import cm_push
    now = now or utcnow()
    rows = (await db.execute(
        select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
        .where(CmWaitlist.updated_at <= now - QUIET, launch.confirmed_sql(),
               or_(CmWaitlist.admin_notice.is_(None), (CmWaitlist.admin_notice == "first") & CmWaitlist.filled_at.isnot(None)))
        .order_by(CmWaitlist.updated_at.asc()).limit(50))).all()
    if not rows:
        return 0
    admins = [a.id for a in await memberships.admins(db, "cm")]
    sent = 0
    for e, u in rows:
        notice = admin_notice(e, u)
        if notice is None:
            continue
        stage, title, body = notice
        # Réservée d'abord (une seule tâche envoie, même si deux tournent en même temps).
        res = await db.execute(sa_update(CmWaitlist).where(CmWaitlist.user_id == e.user_id,
                                                           CmWaitlist.admin_notice.is_not_distinct_from(e.admin_notice))
                               .values(admin_notice=stage).execution_options(synchronize_session=False))
        await db.commit()
        if not res.rowcount:
            continue
        for aid in admins:
            await cm_push.notify_person(db, aid, "beta_signup", title=title, body=body,
                                        data={"user_id": u.id, "stage": stage, "step": e.step or 0},
                                        link="/admin/beta", ref=f"beta-signup:{u.id}:{stage}", email=False)
            sent += 1
    return sent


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
    if body.networks is not None:
        nets, seen = [], set()
        for n in body.networks:
            h = _account(n.p, n.h)
            if h and (n.p, h.lower()) not in seen:
                seen.add((n.p, h.lower()))
                nets.append({"p": n.p, "h": h})
    else:
        nets = [{"p": p, "h": h} for p in NETWORKS if (h := _account(p, getattr(body, p)))]
    e.role = body.role
    e.accounts = body.accounts
    e.price = body.price
    e.networks = nets or None
    e.instagram, e.tiktok, e.youtube = (next((n["h"] for n in nets if n["p"] == p), None) for p in NETWORKS)
    e.android = body.android
    e.play_email = play if body.android else None
    if body.ios is not None:
        e.ios = body.ios
    e.notify = body.notify
    e.message = (body.message or "").strip()[:1000] or None
    e.lang = body.lang or ("en" if (request.headers.get("x-chapote-lang") or "").lower() == "en" else "fr")
    e.step = STEP_DONE if body.final else max(e.step or 0, body.step or 0)
    e.updated_at = utcnow()
    if body.timing is not None:
        _merge_timing(e, body.timing, final=body.final)
    if body.final:
        e.filled_at = e.updated_at
    await db.commit()
    if (body.final and e.welcomed_at is None and launch.email_confirmed(user)
            and await launch.access_for(db, user) == launch.WAITLIST):
        await _send_welcome(db, user, e, await _position(db, e))
    return await _me_out(db, user)


@router.post("/me/timing", status_code=204)
async def put_timing(body: TimingIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Le chrono seul : envoyé quand l'onglet se cache ou se ferme, pour reprendre au même temps au retour."""
    if not await timing_limiter.check(f"u:{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de modifications : réessayez dans une heure.")
    e = await db.get(CmWaitlist, user.id)
    if e is not None:
        _merge_timing(e, body)
        e.updated_at = utcnow()                  # activité : l'administration attend 5 minutes de calme
        await db.commit()
    return Response(status_code=204)


@router.delete("/me")
async def clear_form(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    e = await db.get(CmWaitlist, user.id)
    if e is not None:
        for k in ("role", "accounts", "price", "instagram", "tiktok", "youtube", "networks", "play_email", "message", "filled_at",
                  "timing", "active_ms"):
            setattr(e, k, None)
        e.android = e.ios = False
        e.step = 0
        e.notify = False
        e.updated_at = utcnow()
        await db.commit()
    return await _me_out(db, user)


# --------------------------------------------------------------------------
# Administration (superadmin)
# --------------------------------------------------------------------------

def _net_text(e: CmWaitlist) -> str:
    return " ".join(f"{n['p']}:{n['h']}" for n in _networks(e))


def _row(e: CmWaitlist, u: User) -> dict:
    return {"user_id": u.id, "email": u.email, "name": u.name, "cm_access": u.cm_access, "auth_source": u.auth_source,
            "email_confirmed": launch.email_confirmed(u),
            "signup_at": u.created_at.isoformat() + "Z" if u.created_at else None, **(_entry_out(e) or {}),
            "lang": e.lang, "notified_at": e.notified_at.isoformat() + "Z" if e.notified_at else None,
            "active_ms": e.active_ms}


@router.get("/admin")
async def admin_list(q: Optional[str] = Query(None, max_length=100),
                     only: Optional[Literal["android", "waiting", "beta"]] = None,
                     db: AsyncSession = Depends(get_db), _: User = Depends(require_cm_admin)):
    stmt = select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.name).like(like),
                              func.lower(func.coalesce(CmWaitlist.instagram, "")).like(like),
                              func.lower(func.coalesce(CmWaitlist.tiktok, "")).like(like),
                              func.lower(func.coalesce(CmWaitlist.youtube, "")).like(like),
                              func.lower(func.coalesce(cast(CmWaitlist.networks, String), "")).like(like)))
    if only == "android":
        stmt = stmt.where(CmWaitlist.android.is_(True))
    elif only == "waiting":
        stmt = stmt.where(or_(User.cm_access.is_(None), User.cm_access.notin_(launch.GRANTED)))
    elif only == "beta":
        stmt = stmt.where(User.cm_access == "beta")
    rows = (await db.execute(stmt.order_by(CmWaitlist.created_at.asc()).limit(PAGE))).all()

    # Chiffres : comptes confirmés seulement ; `unconfirmed` compte les autres lignes, visibles dans la liste.
    async def count(*where, confirmed: bool = True) -> int:
        s = select(func.count()).select_from(CmWaitlist).join(User, User.id == CmWaitlist.user_id)
        return int((await db.execute(s.where(launch.confirmed_sql() if confirmed else ~launch.confirmed_sql(), *where)))
                   .scalar() or 0)
    stats = {
        "total": await count(),
        "unconfirmed": await count(confirmed=False),
        "android": await count(CmWaitlist.android.is_(True)),
        "ios": await count(CmWaitlist.ios.is_(True)),
        "finished": await count(CmWaitlist.filled_at.isnot(None)),
        # Volontaires Android avec l'accès bêta : ceux de play.csv, à inviter au test Google Play.
        "android_beta": await count(CmWaitlist.android.is_(True), User.cm_access.in_(launch.GRANTED)),
        "notify": await count(CmWaitlist.notify.is_(True)),
        "beta": await count(User.cm_access == "beta"),
        "to_notify": await count(CmWaitlist.notify.is_(True), CmWaitlist.notified_at.is_(None)),
    }
    prices = dict((await db.execute(select(CmWaitlist.price, func.count())
                                    .where(CmWaitlist.price.isnot(None), launch.counted_sql())
                                    .group_by(CmWaitlist.price))).all())
    stats["prices"] = {p: int(prices.get(p, 0)) for p in PRICES}
    # Où en sont les inscrits dans le questionnaire : nombre de personnes arrêtées à chaque étape (0 à 7).
    steps = dict((await db.execute(select(CmWaitlist.step, func.count()).where(launch.counted_sql())
                                   .group_by(CmWaitlist.step))).all())
    stats["steps"] = [int(steps.get(i, 0)) for i in range(STEP_DONE + 1)]
    stats["timing"] = _timing_stats((await db.execute(select(CmWaitlist.timing)
                                                      .where(CmWaitlist.timing.isnot(None), launch.counted_sql())))
                                    .scalars().all())
    return {**launch.public_state(), "stats": stats, "rows": [_row(e, u) for e, u in rows],
            "play_test_url": settings.CM_PLAY_TEST_URL or None}


def _timing_stats(rows: list) -> dict:
    """Temps médian par écran (ceux qui l'ont vu), avant le premier choix, et en tout pour les demandes finalisées ;
    moyenne des retours en arrière. Pour voir où le questionnaire fait hésiter ou décrocher."""
    by: dict[str, list[int]] = {k: [] for k in SCREENS}
    first: dict[str, list[int]] = {k: [] for k in SCREENS}
    totals, backs = [], []
    for tm in rows:
        if not isinstance(tm, dict):
            continue
        for k, v in (tm.get("steps") or {}).items():
            if k in by and isinstance(v, dict) and v.get("ms"):
                by[k].append(int(v["ms"]))
                if v.get("first_ms") is not None:
                    first[k].append(int(v["first_ms"]))
        if tm.get("finished_at") and tm.get("active_ms"):
            totals.append(int(tm["active_ms"]))
        backs.append(int(tm.get("backs") or 0))
    med = lambda xs: int(statistics.median(xs)) if xs else None  # noqa: E731
    return {"steps": {k: {"median_ms": med(by[k]), "first_ms": med(first[k]), "n": len(by[k])} for k in SCREENS},
            "total_median_ms": med(totals), "finished": len(totals),
            "backs_avg": round(sum(backs) / len(backs), 1) if backs else None}


class AccessIn(BaseModel):
    access: Optional[Literal["beta", "actif"]] = None
    email: bool = True


def _first_name(user: User) -> str:
    """Prénom pour « Salut … » : le premier mot du nom du compte, sauf s'il vient de l'adresse e-mail (nom posé
    par défaut à l'inscription par e-mail, même règle que cm/src/waitlist-logic.ts)."""
    name = " ".join((user.name or "").split())
    local = (user.email or "").split("@")[0].lower()
    if not name or "@" in name or name.lower() in (local, local[:60], "nouveau compte"):
        return ""
    return name.split(" ")[0]


def _hi(user: User, lang: Optional[str]) -> str:
    first = _first_name(user)
    return trf("Salut {},", lang, first) if first else tr("Salut,", lang)


def _beta_email(user: User, e: Optional[CmWaitlist]) -> tuple[str, str]:
    lang = e.lang if e else None
    url = settings.CM_URL.rstrip("/")
    lines = [_hi(user, lang), "",
             tr("Bonne nouvelle : tu fais partie de la bêta de Chapote CM. Ton accès est ouvert.", lang), "",
             f"{url}/planning", ""]
    if e is not None and e.android:
        lines += [tr("Pour l'app Android : rejoins le test sur Google Play avec le compte Google de ton téléphone.", lang)]
        if settings.CM_PLAY_TEST_URL:
            # Pas seul sur sa ligne : sinon le gabarit en ferait un 2e bouton « Ouvrir Chapote CM ».
            lines += ["", tr("Lien du test Android : {}", lang).replace("{}", settings.CM_PLAY_TEST_URL)]
        lines += ["", tr("Google Play demande de garder l'app installée 14 jours pendant le test.", lang), ""]
    lines += [tr("Tes retours sont la vraie monnaie de la bêta : réponds simplement à cet e-mail.", lang), "",
              tr("Nathan, créateur de Chapote", lang)]
    return tr("Ton accès à la bêta de Chapote CM", lang), "\n".join(lines)


def _welcome_email(user: User, e: CmWaitlist, position: Optional[int]) -> tuple[str, str]:
    """Demande finalisée : le ticket et son numéro."""
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    n = str(position or "")
    lines = [_hi(user, lang), "",
             tr("C'est validé : ton ticket pour la bêta de Chapote CM porte le n° {}.", lang)
             .replace("{}", n).replace("n° ", "n°\u00a0"), "",
             tr("J'ouvre la bêta par petits groupes, pour écouter chaque retour. Tu reçois un e-mail dès que ton accès est prêt.", lang), "",
             f"{url}/", "",
             tr("Une question, une idée ? Réponds simplement à cet e-mail.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Ton ticket n° {} · Chapote CM", lang).replace("{}", n).replace("n° ", "n°\u00a0"), "\n".join(lines)


_MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
              "décembre")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
              "December")


def _ticket_html(user: User, e: CmWaitlist, position: Optional[int]) -> str:
    """Le ticket doré de la page, pour l'e-mail : tables et styles en ligne (Gmail, Outlook). Outlook ignore le
    dégradé et les coins arrondis : il garde l'or uni (bgcolor) et les mêmes textes."""
    from html import escape
    lang = e.lang
    font = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
    ink, soft = "#3B2A00", "#6B5414"
    name = escape(" ".join((user.name or "").split()) if _first_name(user) else "")
    when = ""
    if e.created_at:
        d = e.created_at
        when = trf("Inscrit le {}", lang, f"{d.day} {(_MONTHS_EN if lang == 'en' else _MONTHS_FR)[d.month - 1]}")
    tags = "".join(
        f'<span style="display:inline-block;margin:8px 6px 0 0;padding:3px 10px;border-radius:999px;background:#FFF4CC;'
        f'color:{ink};font-size:12px;font-weight:700;font-family:{font};">{escape(tr(label, lang))}</span>'
        for on, label in ((getattr(e, "android", False), "Testeur Android"), (getattr(e, "ios", False), "Testeur iPhone")) if on)
    n = f"N°&nbsp;{position}" if position else "N°"
    side = (f'<div style="font-size:16px;font-weight:800;color:{ink};font-family:{font};">{name}</div>' if name else "") + (
        f'<div style="font-size:12px;font-weight:600;color:{soft};margin-top:2px;font-family:{font};">{escape(when)}</div>'
        if when else "") + tags
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="max-width:420px;margin:0 auto 22px auto;border-collapse:separate;">'
        '<tr><td bgcolor="#F2C230" style="background-color:#F2C230;'
        'background-image:linear-gradient(135deg,#FFF3C4 0%,#F6C945 28%,#DBA521 55%,#F8DC7A 76%,#C58B0E 100%);'
        'border-radius:18px;text-align:left;box-shadow:0 18px 40px -20px rgba(197,139,14,.8);">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td style="padding:18px 22px 14px 22px;">'
        f'<div style="font-size:11px;font-weight:800;letter-spacing:1px;text-transform:uppercase;color:{soft};font-family:{font};">'
        f'{escape(tr("GOLDEN TICKET · BÊTA CHAPOTE CM", lang))}</div>'
        f'<div style="font-size:44px;line-height:1.1;font-weight:800;letter-spacing:-1px;color:{ink};margin-top:6px;font-family:{font};">{n}</div>'
        f'<div style="font-size:13px;font-weight:600;color:{soft};font-family:{font};">{escape(tr("Place réservée", lang))}</div>'
        '</td></tr>'
        '<tr><td style="padding:0 22px;"><div style="border-top:2px dashed #A8842A;font-size:0;line-height:0;">&nbsp;</div></td></tr>'
        f'<tr><td style="padding:12px 22px 18px 22px;">{side}</td></tr>'
        '</table></td></tr></table>'
    )


def _reminder_email(user: User, e: CmWaitlist) -> tuple[str, str]:
    """Une semaine après l'inscription, questionnaire pas finalisé."""
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    lines = [_hi(user, lang), "",
             tr("Ton inscription à la bêta de Chapote CM n'est pas encore finalisée : il me reste deux ou trois questions à te poser pour la valider.", lang), "",
             tr("Ça prend une minute, et c'est ce qui m'aide à choisir les premiers bêta-testeurs.", lang), "",
             f"{url}/", "",
             tr("Une question, une idée ? Réponds simplement à cet e-mail.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Il te reste deux ou trois réponses · Chapote CM", lang), "\n".join(lines)


async def _send_welcome(db: AsyncSession, user: User, e: CmWaitlist, position: Optional[int]) -> bool:
    """E-mail « ton ticket », une seule fois par personne, à la finalisation du questionnaire ou à la confirmation
    de l'adresse (réservation atomique : deux envois en même temps n'envoient qu'un e-mail). Rend True si envoyé."""
    now = utcnow()
    res = await db.execute(sa_update(CmWaitlist).where(CmWaitlist.user_id == e.user_id, CmWaitlist.welcomed_at.is_(None))
                           .values(welcomed_at=now).execution_options(synchronize_session=False))
    await db.commit()
    if not res.rowcount:
        return False
    e.welcomed_at = now
    subject, text = _welcome_email(user, e, position)
    send_account_email([user.email], subject, text, error_label="cm waitlist welcome", kind="cm_waitlist",
                       from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang, hero_html=_ticket_html(user, e, position))
    return True


REMIND_AFTER = timedelta(days=7)
REMIND_BATCH = 50
REMIND_EVERY = 3600.0
_remind_at = 0.0


async def remind_unfinished(db: AsyncSession) -> int:
    """Relance unique des inscrits confirmés dont le questionnaire n'est pas finalisé une semaine après l'inscription
    (toujours sur la liste d'attente, e-mails acceptés). Rien quand cm est ouvert à tous. Renvoie le nombre d'envois."""
    if launch.available():
        return 0
    rows = (await db.execute(
        select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
        .where(CmWaitlist.filled_at.is_(None), CmWaitlist.reminded_at.is_(None), CmWaitlist.notify.is_(True),
               CmWaitlist.created_at <= utcnow() - REMIND_AFTER, User.is_active.is_(True), launch.confirmed_sql(),
               or_(User.cm_access.is_(None), User.cm_access.notin_(launch.GRANTED)))
        .order_by(CmWaitlist.created_at.asc()).limit(REMIND_BATCH))).all()
    sent = 0
    for e, u in rows:
        if await launch.access_for(db, u) != launch.WAITLIST:
            continue
        res = await db.execute(sa_update(CmWaitlist).where(CmWaitlist.user_id == e.user_id, CmWaitlist.reminded_at.is_(None))
                               .values(reminded_at=utcnow()).execution_options(synchronize_session=False))
        await db.commit()
        if not res.rowcount:
            continue
        subject, text = _reminder_email(u, e)
        send_account_email([u.email], subject, text, error_label="cm waitlist reminder", kind="cm_waitlist_reminder",
                           from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang)
        sent += 1
    return sent


async def remind_due(db: AsyncSession) -> None:
    """Tâche planifiée (services/cm_jobs.tick) : la relance, une fois par heure au plus."""
    global _remind_at
    if time.time() - _remind_at < REMIND_EVERY:
        return
    _remind_at = time.time()
    await remind_unfinished(db)


async def send_tickets_due(db: AsyncSession) -> int:
    """Tâche planifiée (chaque minute) : le ticket des demandes finalisées avant la confirmation de l'adresse
    (services/cm_launch.tickets_due), toujours sur la liste d'attente. Rend le nombre d'envois."""
    sent = 0
    for e, u in await launch.tickets_due(db):
        if await launch.access_for(db, u) != launch.WAITLIST:
            continue
        sent += await _send_welcome(db, u, e, await _position(db, e))
    return sent


def _open_email(user: User, e: CmWaitlist) -> tuple[str, str]:
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    lines = [_hi(user, lang), "",
             tr("Chapote CM est ouvert : tu peux planifier tes vidéos sur TikTok, YouTube et Instagram dès maintenant.", lang), "",
             f"{url}/planning", "",
             tr("Tu reçois cet e-mail parce que tu as demandé à être prévenu à l'ouverture.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Chapote CM est ouvert", lang), "\n".join(lines)


@router.post("/admin/{user_id}/access")
async def admin_access(user_id: int, body: AccessIn, db: AsyncSession = Depends(get_db),
                       _: User = Depends(require_cm_admin)):
    u = await db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable.")
    e = await db.get(CmWaitlist, user_id)
    before = u.cm_access
    await launch.grant(db, u, body.access)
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
async def admin_export(db: AsyncSession = Depends(get_db), _: User = Depends(require_cm_admin)):
    rows = (await db.execute(select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
                             .order_by(CmWaitlist.created_at.asc()))).all()
    out = [["email", "nom", "acces", "role", "comptes", "prix_par_mois", "instagram", "tiktok", "youtube", "android",
            "email_google_play", "prevenir", "message", "inscrit_le", "iphone", "tous_les_comptes", "etape",
            "temps_s", "retours_arriere"]]
    for e, u in rows:
        out.append([u.email, u.name, u.cm_access or "liste", e.role or "", e.accounts or "", e.price or "", e.instagram or "",
                    e.tiktok or "", e.youtube or "", "oui" if e.android else "non", e.play_email or "",
                    "oui" if e.notify else "non", (e.message or "").replace("\n", " "),
                    e.created_at.strftime("%Y-%m-%d %H:%M") if e.created_at else "", "oui" if e.ios else "non",
                    _net_text(e), f"{e.step or 0}/{STEP_DONE}",
                    str(round(e.active_ms / 1000)) if e.active_ms is not None else "", str((e.timing or {}).get("backs") or 0)])
    return _csv(out, "chapote-cm-beta.csv")


@router.get("/admin/play.csv")
async def admin_play(only_beta: bool = True, db: AsyncSession = Depends(get_db),
                     _: User = Depends(require_cm_admin)):
    """Adresses Google des testeurs Android, une par ligne : le format de la liste de diffusion des
    testeurs de la Play Console (« Importer un fichier CSV »)."""
    stmt = (select(CmWaitlist.play_email).join(User, User.id == CmWaitlist.user_id)
            .where(CmWaitlist.android.is_(True), CmWaitlist.play_email.isnot(None)))
    if only_beta:
        stmt = stmt.where(User.cm_access.in_(launch.GRANTED))
    emails = sorted({x for x in (await db.execute(stmt)).scalars().all() if x})
    return _csv([[x] for x in emails], "testeurs-google-play.csv")


@router.post("/admin/notify-open")
async def admin_notify_open(db: AsyncSession = Depends(get_db), _: User = Depends(require_cm_admin)):
    if not launch.available():
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Chapote CM n'est pas encore ouvert : passez CM_APP_AVAILABLE=true d'abord.")
    rows = (await db.execute(select(CmWaitlist, User).join(User, User.id == CmWaitlist.user_id)
                             .where(CmWaitlist.notify.is_(True), CmWaitlist.notified_at.is_(None),
                                    User.is_active.is_(True), launch.confirmed_sql()))).all()
    now = utcnow()
    for e, u in rows:
        e.notified_at = now
    await db.commit()
    for e, u in rows:
        subject, text = _open_email(u, e)
        send_account_email([u.email], subject, text, error_label="cm open notify", kind="cm_open",
                           from_addr=HELLO_FROM, reply_to=HELLO_EMAIL, lang=e.lang)
    return {"sent": len(rows)}
