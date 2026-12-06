"""Fetch HTTP sortant SECURISE (anti-SSRF) : ingestion KB, sondes, client MCP, notifications, appels signes et
telechargement de fichiers distants.

https uniquement, resolution DNS UNIQUE avec rejet des IP non publiques, connexion EPINGLEE sur l'IP validee (anti
DNS-rebinding TOCTOU : httpx ne re-resout pas l'hote, le Host HTTP et le SNI TLS — verification du certificat
comprise — restent le hostname d'origine), aucun redirect suivi sauf par safe_get_follow qui revalide chaque saut,
timeout 10 s par defaut (remplacable par l'appelant), lecture bornee en stream.

Les sous-modules s'importent entre eux : remplacer un nom du paquet ne touche que les appelants qui passent par
son attribut (`safe_fetch.signed_post`) ; un test vise le sous-module qui utilise le nom.
"""
from .address import (
    _NAT64_PREFIX, _check_download_url, _is_public_ip, check_download_url, pin_url, resolve_public_ip,
)
from .body import _decoded, _read_bounded
from .errors import (
    FetchError, FetchTimeout, HostNotFound, HttpError, NotPublic, RedirectRefused, ResponseRefused, Unreachable,
    UrlRefused,
)
from .fetch import _pinned_stream, safe_get, safe_get_follow, safe_post_json, safe_post_json_read, safe_probe
from .files import DOWNLOAD_TOTAL_S, Downloaded, _accepted, _checked_download, _disk_errors, download
from .signed import (
    _HEADER_NAME, _SIGNED_POST_RESERVED, _SIGNED_POST_TOTAL_S, SignedResponse, _valid_header, signed_post,
)
