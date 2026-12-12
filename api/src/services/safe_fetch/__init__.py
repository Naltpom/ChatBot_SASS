"""Fetch HTTP sortant SECURISE (anti-SSRF) : ingestion KB, sondes, client MCP, notifications, appels signes et
telechargement de fichiers distants.

https uniquement, resolution DNS UNIQUE avec rejet des IP non publiques, connexion EPINGLEE sur l'IP validee (anti
DNS-rebinding TOCTOU : httpx ne re-resout pas l'hote, le Host HTTP et le SNI TLS — verification du certificat
comprise — restent le hostname d'origine), aucun redirect suivi sauf par safe_get_follow qui revalide chaque saut,
timeout 10 s par defaut (remplacable par l'appelant), lecture bornee en stream.

Les sous-modules s'importent entre eux : remplacer un nom du paquet ne touche que les appelants qui passent par
son attribut (`safe_fetch.signed_post`) ; un test vise le sous-module qui utilise le nom.
"""
from .address import check_download_url, pin_url, resolve_public_ip
from .body import _read_bounded
from .errors import (
    FetchError, FetchTimeout, HostNotFound, HttpError, NotPublic, RedirectRefused, ResponseRefused, Unreachable,
    UrlRefused,
)
from .fetch import safe_get, safe_get_follow, safe_post_json, safe_post_json_read, safe_probe
from .files import Downloaded, download
from .signed import SignedResponse, signed_post

__all__ = [
    "check_download_url", "pin_url", "resolve_public_ip", "_read_bounded",
    "FetchError", "FetchTimeout", "HostNotFound", "HttpError", "NotPublic", "RedirectRefused", "ResponseRefused",
    "Unreachable", "UrlRefused",
    "safe_get", "safe_get_follow", "safe_post_json", "safe_post_json_read", "safe_probe",
    "Downloaded", "download",
    "SignedResponse", "signed_post",
]
