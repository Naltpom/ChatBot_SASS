"""Garde anti-robot de l'inscription par e-mail (POST /api/auth/register) : champ piège `website`, durée de saisie
`elapsed_ms` et jeton Turnstile, selon l'en-tête X-Chapote-App brut (espaces retirés, minuscules) :

- « cm » (site cm) : enforce ;
- « cm-mobile » (app) : SIGNUP_GUARD_MOBILE ;
- absent (chapote.fr) ou « music » : SIGNUP_GUARD_OTHER ;
- toute autre valeur : enforce, aucun client légitime ne l'envoie.

enforce : refus 400 `signup_rejected` (champ piège rempli, `elapsed_ms` absent ou sous SIGNUP_MIN_MS) ou
`captcha_failed` (jeton absent ou refusé, vérifié seulement si les deux clés Turnstile sont posées).
observe : l'inscription passe et le refus qu'aurait fait la garde est rendu pour le relevé (services/signup_signals.py) :
champ piège rempli, `elapsed_ms` envoyé et sous SIGNUP_MIN_MS, jeton envoyé et refusé. Un champ absent n'y est pas un
refus (client pas encore équipé du piège ou du chrono) : il est rendu dans `missing`.

Google et Apple (`check_sso`) : le jeton Turnstile joint est vérifié et noté, jamais bloquant."""
import logging
from dataclasses import dataclass
from typing import Optional

from src.core.config import settings
from src.models.user import UserRegister
from src.services.captcha import verify_turnstile_token

logger = logging.getLogger(__name__)

SIGNUP_MIN_MS = 3000
# Plafond de la durée relevée : colonne INTEGER de signup_signals.
ELAPSED_MS_MAX = 2**31 - 1
REJECTED = "signup_rejected"
CAPTCHA_FAILED = "captcha_failed"

ENFORCE = "enforce"
OBSERVE = "observe"

CAPTCHA_VERIFIED = "verified"
CAPTCHA_FAILED_STATE = "failed"
CAPTCHA_ABSENT = "absent"
CAPTCHA_UNCONFIGURED = "unconfigured"


@dataclass(frozen=True)
class GuardResult:
    """`refusal` : code du refus fait (enforce) ou qu'aurait fait la garde (observe), ou None ; `captcha` : verified,
    failed, absent ou unconfigured ; `missing` : champs anti-robot absents du corps (`website`, `elapsed_ms`)."""
    mode: str
    refusal: Optional[str]
    captcha: str
    elapsed_ms: Optional[int] = None
    missing: tuple[str, ...] = ()

    @property
    def rejected(self) -> Optional[str]:
        """Code du refus à renvoyer en 400, ou None si l'inscription passe."""
        return self.refusal if self.mode == ENFORCE else None


def _setting_mode(value: Optional[str]) -> str:
    return ENFORCE if (value or "").strip().lower() == ENFORCE else OBSERVE


def mode_for(app_header: Optional[str]) -> str:
    """Mode de la garde pour la valeur brute de l'en-tête X-Chapote-App."""
    app = (app_header or "").strip().lower()
    if app == "cm-mobile":
        return _setting_mode(settings.SIGNUP_GUARD_MOBILE)
    if app in ("", "music"):
        return _setting_mode(settings.SIGNUP_GUARD_OTHER)
    return ENFORCE


def _turnstile_configured() -> bool:
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


async def _captcha(token: Optional[str], remote_ip: Optional[str]) -> str:
    if not _turnstile_configured():
        return CAPTCHA_UNCONFIGURED
    if not token:
        return CAPTCHA_ABSENT
    return CAPTCHA_VERIFIED if await verify_turnstile_token(token, remote_ip) else CAPTCHA_FAILED_STATE


async def evaluate(body: UserRegister, app_header: Optional[str], remote_ip: Optional[str]) -> GuardResult:
    """Garde de POST /api/auth/register. En enforce, un refus par le piège ou le délai ne consulte pas Turnstile
    (captcha « absent », ou « unconfigured » sans les clés) : le compte n'est pas créé, rien n'est relevé."""
    mode = mode_for(app_header)
    elapsed = body.elapsed_ms
    elapsed_ms = min(int(elapsed), ELAPSED_MS_MAX) if elapsed is not None else None
    missing = tuple(name for name, value in (("website", body.website), ("elapsed_ms", elapsed)) if value is None)
    if mode == ENFORCE:
        too_fast = elapsed is None or elapsed < SIGNUP_MIN_MS
    else:
        too_fast = elapsed is not None and elapsed < SIGNUP_MIN_MS
    trapped = bool((body.website or "").strip()) or too_fast
    if mode == ENFORCE and trapped:
        captcha = CAPTCHA_ABSENT if _turnstile_configured() else CAPTCHA_UNCONFIGURED
        return GuardResult(mode, REJECTED, captcha, elapsed_ms, missing)
    captcha = await _captcha(body.turnstile_token, remote_ip)
    if mode == ENFORCE and captcha == CAPTCHA_UNCONFIGURED:
        logger.warning("Turnstile non configuré : inscription cm acceptée sans vérification anti-robot")
    if trapped:
        refusal: Optional[str] = REJECTED
    elif captcha == CAPTCHA_FAILED_STATE or (mode == ENFORCE and captcha == CAPTCHA_ABSENT):
        refusal = CAPTCHA_FAILED
    else:
        refusal = None
    return GuardResult(mode, refusal, captcha, elapsed_ms, missing)


async def refusal(body: UserRegister, app_header: Optional[str], remote_ip: Optional[str]) -> Optional[str]:
    """Code du refus à renvoyer en 400, ou None si l'inscription passe (voir `evaluate`)."""
    return (await evaluate(body, app_header, remote_ip)).rejected


async def check_sso(turnstile_token: Optional[str], remote_ip: Optional[str]) -> GuardResult:
    """Jeton Turnstile joint à une création de compte Google ou Apple : vérifié si les clés sont posées, jamais
    bloquant ; un jeton refusé est noté comme refus qu'aurait fait la garde."""
    captcha = await _captcha(turnstile_token, remote_ip)
    return GuardResult(OBSERVE, CAPTCHA_FAILED if captcha == CAPTCHA_FAILED_STATE else None, captcha)
