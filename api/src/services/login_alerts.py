"""Alerte « Nouvelle connexion à Chapote » : e-mail + notification de la cloche de cm (type `new_login`).

Envoyée par services/auth_sessions.open_session quand une connexion vient d'un appareil inconnu : ni appareil
de confiance, ni navigateur / app déjà vu dans les connexions des 90 derniers jours (même libellé, par exemple
« Chrome · Windows », pour ne pas alerter à chaque mise à jour du navigateur). Jamais à l'inscription ni à la
première connexion qui la suit (pas d'historique à comparer). Le lien mène à Réglages → Sécurité, où l'on
déconnecte l'appareil.
"""
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.i18n import tr, trf
from src.models.cm_notifications import CmNotification
from src.services.email_service import EMAIL_SIGNATURE, email_languages, send_account_email

logger = logging.getLogger(__name__)

KIND = "new_login"
SECURITY_PATH = "/reglages/securite"
_PARIS = ZoneInfo("Europe/Paris")


def _t(text: str, lang) -> str:
    return tr(text, "en") if lang == "en" else text


def when_text(when: datetime, lang) -> str:
    """Heure de Paris, lisible : « 29/11/2026 à 14:05 » ; en anglais « 11/29/2026 at 14:05 »."""
    local = when.replace(tzinfo=timezone.utc).astimezone(_PARIS)
    if lang == "en":
        return local.strftime("%m/%d/%Y at %H:%M") + " (Paris time)"
    return local.strftime("%d/%m/%Y à %H:%M") + " (heure de Paris)"


def build_new_login_email(user, label: str, when: datetime, lang=None) -> tuple[str, str]:
    """(sujet, texte) de l'e-mail d'alerte ; le lien de la page Sécurité devient le bouton."""
    lines = [
        trf("Bonjour {},", lang, user.name),
        "",
        _t("Votre compte Chapote vient d'être ouvert sur un nouvel appareil.", lang),
        "",
        trf("Appareil : {}", lang, _t(label, lang)),
        trf("Date : {}", lang, when_text(when, lang)),
        "",
        _t("Si c'est vous, il n'y a rien à faire.", lang),
        "",
        _t("Sinon, déconnectez cet appareil et changez votre mot de passe :", lang),
        "",
        f"{settings.CM_URL.rstrip('/')}{SECURITY_PATH}",
        "",
        _t(EMAIL_SIGNATURE, lang),
    ]
    return _t("Nouvelle connexion à Chapote", lang), "\n".join(lines)


async def notify_new_login(db: AsyncSession, user, label: str, when: datetime) -> None:
    """E-mail (fire-and-forget, langue choisie dans cm) + notification de la cloche. Ne lève jamais : une alerte
    ratée ne doit pas faire échouer la connexion."""
    try:
        lang = (await email_languages(db, [user.email])).get(user.email.lower())
        subject, body = build_new_login_email(user, label, when, lang)
        send_account_email([user.email], subject, body, kind=KIND, lang=lang,
                           error_label="Envoi e-mail nouvelle connexion échoué")
        db.add(CmNotification(
            user_id=user.id, kind=KIND, title=subject,
            body=f"{_t(label, lang)} · {when_text(when, lang)}",
            data={"link": SECURITY_PATH, "kind": KIND, "label": label}, created_at=when))
        await db.commit()
    except Exception:  # noqa: BLE001 - l'alerte est un bonus, jamais un blocage de la connexion
        logger.exception("Alerte de nouvelle connexion impossible (user %s)", user.id)
        await db.rollback()
