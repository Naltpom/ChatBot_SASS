"""Envois epingles du fetch sortant : flux partage, GET bornes, sonde de statut, POST JSON."""
import json
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional
from urllib.parse import urljoin

import httpx

from .address import pin_url, resolve_public_ip
from .body import ACCEPT_ENCODING, _read_bounded
from .errors import FetchError, FetchTimeout, Unreachable, UrlRefused
from .signed import _valid_header


_READ_HEADERS = {"User-Agent": "Chapote-KB/1.0", "Accept-Encoding": ACCEPT_ENCODING}


@asynccontextmanager
async def _pinned_stream(method: str, url: str, *, headers: Optional[dict] = None,
                         **stream_kwargs) -> AsyncIterator[httpx.Response]:
    """Ouvre un stream httpx EPINGLE (anti DNS-rebinding), helper PARTAGE des
    fetch sortants : resolution DNS unique avec rejet des IP non publiques,
    connexion sur l'IP validee mais Host HTTP + SNI TLS = hostname d'origine
    (encode en IDNA), aucun redirect, timeout 10 s sauf `timeout` passe dans
    `stream_kwargs`, aucun proxy ni magasin de certificats lu dans
    l'environnement. Le `Host` est toujours impose (ecrase tout Host fourni
    dans `headers`), `extensions={"sni_hostname": ...}` ajoute.

    L'appelant lit le corps (borne) DANS le `async with` ; un delai httpx depasse
    devient FetchTimeout, toute autre httpx.HTTPError Unreachable, une URL que
    httpx ou l'encodage IDNA refuse UrlRefused `url`. NE filtre PAS le code de
    statut (chaque appelant a ses propres regles : 3xx/non-200/non-2xx)."""
    ip = await resolve_public_ip(url)
    final_headers = dict(headers or {})
    try:
        pinned_url, final_headers["Host"], hostname = pin_url(url, ip)
        # construite a part pour que seules les erreurs de l'URL et des en-tetes deviennent UrlRefused, pas celles
        # levees par l'appelant dans son bloc
        httpx.Request(method, pinned_url, headers=final_headers)
    except (httpx.InvalidURL, UnicodeError):
        raise UrlRefused("URL invalide", reason="url")
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
            async with client.stream(
                method, pinned_url,
                headers=final_headers,
                extensions={"sni_hostname": hostname},
                **stream_kwargs,
            ) as resp:
                yield resp
    except httpx.TimeoutException:
        raise FetchTimeout("délai dépassé")
    except httpx.HTTPError:
        raise Unreachable("hôte injoignable")


async def safe_get(url: str, max_bytes: int) -> str:
    """GET borne : 3xx refusees, lecture en stream coupee a max_bytes octets decodes (gzip et deflate
    seulement, voir `_read_bounded`), decodage texte tolerant (le HTML/XML sera de toute facon re-nettoye)."""
    async with _pinned_stream(
        "GET", url, headers=_READ_HEADERS,
    ) as resp:
        if 300 <= resp.status_code < 400:
            raise FetchError("Redirection refusée par sécurité")
        if resp.status_code != 200:
            raise FetchError(f"réponse HTTP {resp.status_code}")
        data = await _read_bounded(resp, max_bytes)
    return data.decode("utf-8", errors="replace")


async def safe_get_follow(url: str, max_bytes: int, max_redirects: int = 4) -> tuple[str, str]:
    """GET qui SUIT les redirections, en restant 100 % anti-SSRF : CHAQUE saut
    repasse par `_pinned_stream` (resolution DNS unique + rejet des IP non
    publiques + epinglage sur l'IP validee, Host/SNI = hostname d'origine). La
    cible d'un 3xx est resolue via urljoin (Location relatif accepte) puis
    re-validee au tour suivant ; un saut vers http:// (non https) ou une IP
    privee leve FetchError. Boucle bornee a `max_redirects`.

    Renvoie (texte decode, url_finale). Sert au crawl des sites prospects, qui
    redirigent quasi toujours (www<->apex, http->https, slash final)."""
    current = url
    for _ in range(max_redirects + 1):
        async with _pinned_stream(
            "GET", current, headers=_READ_HEADERS,
        ) as resp:
            if 300 <= resp.status_code < 400:
                location = resp.headers.get("location")
                if not location:
                    raise FetchError("Redirection sans cible")
                current = urljoin(current, location)
                continue
            if resp.status_code != 200:
                raise FetchError(f"réponse HTTP {resp.status_code}")
            data = await _read_bounded(resp, max_bytes)
            return data.decode("utf-8", errors="replace"), current
    raise FetchError("Trop de redirections")


async def safe_probe(url: str) -> int:
    """Probe de statut HTTP : ouvre le MEME stream epingle que safe_get (anti
    SSRF : https + IP publique imposes par resolve_public_ip, Host/SNI =
    hostname d'origine, aucun redirect SUIVI) mais NE rejette PAS les 3xx —
    retourne le code de statut tel quel sans lire le corps. Leve FetchError
    pour non-https / DNS / connexion / IP non publique."""
    async with _pinned_stream(
        "GET", url, headers={"User-Agent": "Chapote-KB/1.0"},
    ) as resp:
        return resp.status_code


async def safe_post_json_read(url: str, payload: dict, headers: Optional[dict] = None,
                              max_bytes: int = 100_000) -> tuple[str, dict]:
    """POST JSON dont la REPONSE est lue (client MCP) : meme pinning que
    safe_get, lecture bornee en stream, retour (corps texte, headers de
    reponse) — les headers servent a Mcp-Session-Id. 3xx refusees, statut
    hors 200-299 refuse (202 tolere : notifications MCP). Un Accept-Encoding de `headers` est remplace.
    Un en-tete dont le nom n'est pas un jeton HTTP ou la valeur pas de l'ASCII imprimable leve
    FetchError("En-tête invalide"), avant toute resolution DNS."""
    for name, value in (headers or {}).items():
        if not _valid_header(name, value):
            raise FetchError("En-tête invalide")
    post_headers = {"Content-Type": "application/json",
                    **{k: v for k, v in (headers or {}).items() if k.lower() != "accept-encoding"},
                    "Accept-Encoding": ACCEPT_ENCODING}
    async with _pinned_stream(
        "POST", url, headers=post_headers,
        content=json.dumps(payload).encode(),
    ) as resp:
        if 300 <= resp.status_code < 400:
            raise FetchError("Redirection refusée par sécurité")
        if not 200 <= resp.status_code < 300:
            raise FetchError(f"réponse HTTP {resp.status_code}")
        data = await _read_bounded(resp, max_bytes)
        resp_headers = dict(resp.headers)
    return data.decode("utf-8", errors="replace"), resp_headers


async def safe_post_json(url: str, payload: dict) -> None:
    """POST JSON de notification (webhook handoff) : meme pinning, pas de
    signature HMAC (notification simple), reponse ignoree. En stream comme
    safe_get : le corps de reponse (cible controlee par un tiers) n'est
    JAMAIS lu en memoire, le contexte ferme la connexion sans le charger."""
    async with _pinned_stream("POST", url, json=payload):
        pass  # statut/corps ignores volontairement (notification)
