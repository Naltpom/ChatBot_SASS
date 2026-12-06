"""Erreurs du fetch sortant : toutes des FetchError, la classe et `reason` disent la cause."""
from typing import Optional


class FetchError(Exception):
    """Erreur de fetch sortant : message FR montrable a l'utilisateur, `reason` code court et stable,
    `retryable` vrai quand un nouvel essai plus tard peut reussir."""
    reason = "error"
    retryable = False

    def __init__(self, message: str = "", *, reason: Optional[str] = None, retryable: Optional[bool] = None):
        super().__init__(message)
        if reason is not None:
            self.reason = reason
        if retryable is not None:
            self.retryable = retryable


class UrlRefused(FetchError):
    """URL refusee avant toute connexion : `scheme`, `credentials`, `url`, ou `not_public` (NotPublic)."""
    reason = "url"


class RedirectRefused(FetchError):
    """Reponse 3xx d'un envoi qui ne suit aucune redirection."""
    reason = "redirect"


class HostNotFound(FetchError):
    """Nom d'hote sans adresse ; reessayable sur un echec DNS temporaire (EAI_AGAIN)."""
    reason = "unresolvable"


class NotPublic(UrlRefused):
    """Adresse resolue ou donnee non publique."""
    reason = "not_public"


class FetchTimeout(FetchError):
    """Delai depasse."""
    reason = "timeout"
    retryable = True


class Unreachable(FetchError):
    """Hote injoignable (connexion, TLS, protocole)."""
    reason = "unreachable"
    retryable = True


class HttpError(FetchError):
    """Statut HTTP d'erreur (`status`), raison `http_<code>`, reessayable pour 5xx, 408 et 429."""

    def __init__(self, status: int):
        super().__init__(f"réponse HTTP {status}", reason=f"http_{status}")
        self.status = status
        self.retryable = status >= 500 or status in (408, 429)


class ResponseRefused(FetchError):
    """Reponse refusee avant ou pendant sa lecture : `content_type`, `content_encoding` ou `too_large`."""
