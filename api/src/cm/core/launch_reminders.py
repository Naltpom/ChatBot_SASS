"""Relances de la liste d'attente de cm et avis aux superadmins, lancées par la boucle de fond."""
import time
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.services import memberships
from src.core.time import utcnow
from src.i18n import tr
from src.models.cm_launch import COLUMN_NETWORKS, NETWORKS, SCREENS, CmWaitlist
from src.models.signup_signal import SignupSignal
from src.models.user import User
from src.cm.core import launch
from src.services import signup_notice
from src.services.email_service import HELLO_EMAIL, HELLO_FROM, send_account_email


def _networks(e: CmWaitlist) -> list[dict]:
    if e.networks is not None:
        return [{"p": n["p"], "h": n["h"]} for n in e.networks if isinstance(n, dict) and n.get("p") in NETWORKS and n.get("h")]
    return [{"p": p, "h": getattr(e, p)} for p in COLUMN_NETWORKS if getattr(e, p)]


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
    return launch.first_name(user) or (user.email or "")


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


def _notice(e: CmWaitlist, user: User) -> Optional[tuple[str, object, object]]:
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


def admin_notice(e: CmWaitlist, user: User,
                 sig: Optional[SignupSignal] = None) -> Optional[tuple[str, object, object]]:
    """(étape, titre, texte) de la notification à envoyer pour cette personne, ou None. Titre et texte : fonctions
    de la langue du destinataire. Neutre : « a rejoint », « est de retour » (on ne connaît pas le genre). Le texte
    commence par la méthode, le pays et le risque du relevé d'inscription (services/signup_notice.notice_prefix)."""
    notice = _notice(e, user)
    if notice is None:
        return None
    stage, title, body = notice

    def text(lang: str) -> str:
        prefix, rest = signup_notice.notice_prefix(sig, user, lang), body(lang)
        return f"{prefix} · {rest}" if rest else prefix
    return stage, title, text


async def notify_admins_due(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Tâche planifiée (chaque minute) : les personnes confirmées, calmes depuis 5 minutes, dont l'administration n'a
    pas encore eu la nouvelle. Rend le nombre de notifications envoyées (une par personne et par superadmin)."""
    from src.cm.core import push as cm_push
    now = now or utcnow()
    rows = (await db.execute(
        select(CmWaitlist, User, SignupSignal).join(User, User.id == CmWaitlist.user_id)
        .outerjoin(SignupSignal, SignupSignal.user_id == User.id)
        .where(CmWaitlist.updated_at <= now - QUIET, launch.confirmed_sql(), User.deletion_requested_at.is_(None),
               or_(CmWaitlist.admin_notice.is_(None), (CmWaitlist.admin_notice == "first") & CmWaitlist.filled_at.isnot(None)))
        .order_by(CmWaitlist.updated_at.asc()).limit(50))).all()
    if not rows:
        return 0
    admins = [a.id for a in await memberships.admins(db, "cm")]
    sent = 0
    for e, u, sig in rows:
        notice = admin_notice(e, u, sig)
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


def _reminder_email(user: User, e: CmWaitlist) -> tuple[str, str]:
    """Une semaine après l'inscription, questionnaire pas finalisé."""
    lang = e.lang
    url = settings.CM_URL.rstrip("/")
    lines = [launch.greeting(user, lang), "",
             tr("Ton inscription à la bêta de Chapote CM n'est pas encore finalisée : il me reste deux ou trois questions à te poser pour la valider.", lang), "",
             tr("Ça prend une minute, et c'est ce qui m'aide à choisir les premiers bêta-testeurs.", lang), "",
             f"{url}/", "",
             tr("Une question, une idée ? Réponds simplement à cet e-mail.", lang), "",
             tr("Nathan, créateur de Chapote", lang)]
    return tr("Il te reste deux ou trois réponses · Chapote CM", lang), "\n".join(lines)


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
