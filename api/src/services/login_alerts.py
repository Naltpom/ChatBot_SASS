"""Alerte « Nouvelle connexion à Chapote » (type `new_login` du catalogue des notifications).

Envoyée par services/auth_sessions.open_session quand une connexion vient d'un appareil inconnu : ni appareil
de confiance, ni navigateur / app déjà vu dans les connexions des 90 derniers jours (même cookie d'appareil
`chapote_device`, ou même libellé ET même adresse ; une mise à jour du navigateur garde son cookie). Jamais à
l'inscription ni à la première connexion qui la suit (pas d'historique à comparer), ni pendant les 14 jours qui
suivent la première session enregistrée d'un compte antérieur à l'enregistrement des sessions (apprentissage).

Canaux : l'e-mail détaillé (appareil, date) part TOUJOURS d'ici (sécurité : impossible à couper, comme la
cloche) ; la cloche, les téléphones et les navigateurs passent par cm_push.notify_person, donc par les réglages
de la personne (téléphone et navigateur réglables, téléphone même pendant une visite du site : ce peut être
l'intrus). Le lien mène au bloc « Appareils connectés » de Réglages → Sécurité, où l'on déconnecte l'appareil
(dans l'app : /settings/security?bloc=appareils).
"""
import logging
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.i18n import tr, trf
from src.services import cm_push
from src.services.email_service import EMAIL_SIGNATURE, email_languages, send_account_email

logger = logging.getLogger(__name__)

KIND = "new_login"
SECURITY_PATH = "/reglages/securite#appareils"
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


async def notify_new_login(db: AsyncSession, user, label: str, when: datetime, ref: Optional[str] = None,
                           ref_id: Optional[int] = None) -> None:
    """E-mail (fire-and-forget, langue choisie dans cm), puis cloche, téléphones et navigateurs selon les réglages
    (`ref` : la session ouverte, pour n'alerter qu'une fois). Ne lève jamais : une alerte ratée ne doit pas faire
    échouer la connexion."""
    try:
        lang = (await email_languages(db, [user.email])).get(user.email.lower())
        subject, body = build_new_login_email(user, label, when, lang)
        send_account_email([user.email], subject, body, kind=KIND, lang=lang,
                           error_label="Envoi e-mail nouvelle connexion échoué")
    except Exception:  # noqa: BLE001 - l'alerte est un bonus, jamais un blocage de la connexion
        logger.exception("E-mail de nouvelle connexion impossible (user %s)", user.id)
        try:
            await db.rollback()   # la session déjà ouverte est validée (open_session) : rien d'autre à perdre
        except Exception:  # noqa: BLE001
            pass
    await cm_push.notify_person(
        db, user.id, KIND,
        title=lambda lg: _t("Nouvelle connexion à Chapote", lg),
        body=lambda lg: f"{_t(label, lg)} · {when_text(when, lg)}",
        data={"label": label}, link=SECURITY_PATH, ref=ref, ref_id=ref_id, email=False)
