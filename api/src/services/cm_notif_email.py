"""E-mails des alertes importantes de Chapote CM (échec, compte à reconnecter, permissions, stockage, nouvelle
connexion, message de mot-clé non envoyé, automatisation de Chain Maker), pour les personnes qui les ont laissés
activés (réglages : services/cm_notif_prefs.py).

Jamais de rafale : un e-mail au plus par personne, type et compte (ou groupe donné par l'appelant) sur une
fenêtre glissante (`WINDOW`, un jour pour un compte à reconnecter). Ce qui arrive dans la fenêtre reste dans la
cloche et sur les téléphones. Plusieurs événements du même passage partent dans un seul e-mail (une ligne
chacun). Réservation dans cm_push_events (clé « e_<type> ») : un seul envoi même avec plusieurs workers.
Langue : celle du profil, sinon la dernière signalée par un appareil (« Automatique »). Lien vers la page à
ouvrir et vers les réglages (/reglages/notifications). Envoi par services/email_service (rien sans SMTP).
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.i18n import trf
from src.models.cm_mobile import CmPushEvent
from src.services.email_service import EMAIL_SIGNATURE, send_account_email

WINDOW = {"failed": timedelta(hours=3), "reconnect": timedelta(days=1), "permissions": timedelta(days=1),
          "storage": timedelta(hours=6), "new_login": timedelta(minutes=10), "keyword_blocked": timedelta(hours=3),
          "chain": timedelta(hours=3)}
MAX_LINES = 10
INTRO = {
    "failed": "Une publication n’a pas pu partir. Ouvrez le planning pour la relancer.",
    "reconnect": "Un compte doit être reconnecté : tant que ce n’est pas fait, ses publications sont en pause.",
    "permissions": "De nouvelles permissions sont disponibles : reconnectez le compte pour les activer.",
    "storage": "Votre stockage Google Drive arrive au bout.",
    "new_login": "Une nouvelle connexion à votre compte Chapote CM vient d’avoir lieu. Si ce n’est pas vous, "
                 "changez votre mot de passe et déconnectez cet appareil.",
    "keyword_blocked": "Le message automatique d’une règle de mot-clé n’a pas pu partir. Regardez la raison "
                       "ci-dessous et vérifiez les liens de la publication.",
    "chain": "Une automatisation de Chain Maker demande votre attention : ouvrez son journal pour voir ce qui "
             "s’est passé.",
}
INTRO_MANY = {"failed": "{} publications n’ont pas pu partir. Ouvrez le planning pour les relancer."}


@dataclass
class Alert:
    """Un événement à envoyer par e-mail : `title` et `body` déjà dans la langue de la personne, `link` : page
    du site (« /comptes?compte=instagram:9 »), `group` : ce qui le distingue (compte, espace…)."""
    user_id: int
    key: str
    group: str
    title: str
    body: str
    link: str


async def _reserve(db: AsyncSession, user_id: int, key: str, group: str) -> bool:
    """Premier e-mail de la fenêtre pour cette personne, ce type et ce groupe ?"""
    kind = f"e_{key}"[:40]
    ref = zlib.crc32(f"{user_id}:{group}".encode()) & 0x7FFFFFFF
    window = WINDOW.get(key, timedelta(hours=6))
    await db.execute(delete(CmPushEvent).where(CmPushEvent.kind == kind, CmPushEvent.ref_id == ref,
                                               CmPushEvent.created_at < utcnow() - window))
    res = await db.execute(pg_insert(CmPushEvent).values(kind=kind, ref_id=ref, created_at=utcnow())
                           .on_conflict_do_nothing(index_elements=["kind", "ref_id"]).returning(CmPushEvent.id))
    return res.scalar_one_or_none() is not None


def build(key: str, items: list[Alert], name: str, lang: Optional[str]) -> tuple[str, str]:
    """(sujet, texte) de l'e-mail d'un groupe d'alertes du même type."""
    site = settings.CM_URL.rstrip("/")
    n = len(items)
    intro = trf(INTRO_MANY[key], lang, n) if n > 1 and key in INTRO_MANY else trf(INTRO.get(key, ""), lang)
    lines = [f"• {a.title} — {a.body}" if a.body else f"• {a.title}" for a in items[:MAX_LINES]]
    if n > MAX_LINES:
        lines.append(trf("… et {} autres", lang, n - MAX_LINES))
    if key == "reconnect":
        foot = trf("Cet e-mail ne peut pas être coupé : sans reconnexion, les publications du compte restent en pause. "
                   "Vos autres réglages : {}", lang, f"{site}/reglages/notifications")
    else:
        foot = trf("Vous recevez cet e-mail pour les alertes importantes. Pour le régler : {}", lang,
                   f"{site}/reglages/notifications")
    text = "\n\n".join(p for p in (trf("Bonjour {},", lang, name), intro, "\n".join(lines),
                                   site + items[0].link, foot, trf(EMAIL_SIGNATURE, lang)) if p)
    subject = items[0].title if n == 1 else f"{items[0].title} (+{n - 1})"
    return subject, text


async def send(db: AsyncSession, alerts: list[Alert], recipients: dict[int, tuple[str, str, Optional[str]]]) -> int:
    """Envoie les e-mails (au plus un par personne, type et groupe dans la fenêtre). `recipients` : {personne:
    (e-mail, nom, langue)}. Rend le nombre d'e-mails partis ; ne lève jamais pour un envoi raté."""
    groups: dict[tuple[int, str, str], list[Alert]] = {}
    # Comptes provisoires (parcours d'inscription pas finalisé) : jamais d'e-mail.
    from sqlalchemy import select
    from src.models.cm_journey import CmProvisional
    ids = {a.user_id for a in alerts if a.user_id in recipients}
    skip = set((await db.execute(select(CmProvisional.user_id).where(CmProvisional.user_id.in_(ids)))).scalars()) if ids else set()
    for a in alerts:
        if a.user_id in recipients and a.user_id not in skip:
            groups.setdefault((a.user_id, a.key, a.group), []).append(a)
    sent = 0
    for (uid, key, group), items in groups.items():
        if not await _reserve(db, uid, key, group):
            continue
        email, name, lang = recipients[uid]
        subject, text = build(key, items, name, lang)
        send_account_email([email], subject, text, kind="cm_alert", lang=lang,
                           error_label="cm notification e-mail")
        sent += 1
    return sent
