"""Anti-robot de l'inscription par e-mail depuis le site cm (POST /api/auth/register, en-tête X-Chapote-App brut
« cm ») : champ piège, durée de saisie et jeton Turnstile. L'app mobile envoie « cm-mobile » et n'a ni champ piège ni
Turnstile."""
import logging
from typing import Optional

from src.core.config import settings
from src.models.user import UserRegister
from src.services.captcha import verify_turnstile_token

logger = logging.getLogger(__name__)

SIGNUP_MIN_MS = 3000
REJECTED = "signup_rejected"
CAPTCHA_FAILED = "captcha_failed"


async def refusal(body: UserRegister, app_header: Optional[str], remote_ip: Optional[str]) -> Optional[str]:
    """Code de refus, ou None si l'inscription passe. REJECTED : champ piège `website` rempli, ou `elapsed_ms` absent
    ou sous SIGNUP_MIN_MS. CAPTCHA_FAILED : jeton Turnstile absent ou refusé, vérifié seulement si les deux clés
    Turnstile sont posées."""
    if (app_header or "").strip().lower() != "cm":
        return None
    if (body.website or "").strip() or body.elapsed_ms is None or body.elapsed_ms < SIGNUP_MIN_MS:
        return REJECTED
    if not (settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY):
        logger.warning("Turnstile non configuré : inscription cm acceptée sans vérification anti-robot")
        return None
    if not await verify_turnstile_token(body.turnstile_token, remote_ip):
        return CAPTCHA_FAILED
    return None
