"""Socle OAuth 2.1 des serveurs MCP de chapote (spécification d'autorisation MCP), partagé par plusieurs apps.

Une `OAuthApp` décrit un serveur : son app (`emails`, `cm`), son émetteur (RFC 8414), sa ressource (RFC 8707 /
RFC 9728), ses scopes, le préfixe de ses jetons, sa règle des `redirect_uri`, ses plafonds et le contrôle « la
personne est toujours autorisée ». Les tables `mcp_oauth_*` et `mcp_audit_log` sont communes : chaque client porte
son `app`, et un client, un code ou un jeton d'une app n'est jamais accepté par une autre.

Flux : inscription dynamique (RFC 7591) → code d'autorisation (PKCE S256, usage unique, 5 min, haché) → jeton
d'accès (1 h) + jeton de rafraîchissement (30 j, rotation à chaque usage). Un code rejoué ou un rafraîchissement
rejoué révoque toute la famille de jetons. Jetons opaques aléatoires (256 bits) stockés hachés (SHA-256).

Boucle locale (RFC 8252 §7.3) : une app qui l'accepte inscrit `http://localhost|127.0.0.1|[::1]` sur n'importe
quel port, et à l'autorisation le port peut différer de celui inscrit (le client natif ouvre un port libre).
Schéma privé (RFC 8252 §7.1) : seulement une URI de la liste exacte de l'app, comparée en entier.
Les retours vers le client portent `iss` (RFC 9207) : le client vérifie qu'ils viennent bien de cet émetteur.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Awaitable, Callable, Optional
from urllib.parse import urlencode, urlparse

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.emails import McpAuditLog, McpOAuthClient, McpOAuthCode, McpOAuthToken

ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=30)
CODE_TTL = timedelta(minutes=5)
MAX_REDIRECT_URIS = 5
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
# Jamais acceptés dans la liste exacte : le retour s'ouvre dans le navigateur (lien et meta refresh de cm), et http
# hors boucle locale exposerait le code.
UNSAFE_EXACT_SCHEMES = ("http", "javascript", "data", "file", "vbscript", "blob", "about")


class OAuthError(Exception):
    """Erreur OAuth (RFC 6749 §5.2) : `error` renvoyé tel quel, `description` lisible."""

    def __init__(self, error: str, description: str = "", status_code: int = 400):
        super().__init__(error)
        self.error = error
        self.description = description
        self.status_code = status_code


@dataclass
class AccessInfo:
    token_pk: int
    family_id: str
    client_pk: int
    client_name: Optional[str]
    user_id: int
    scope: str = ""
    app: str = ""


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def check_client_secret(client: McpOAuthClient, secret: Optional[str]) -> None:
    if client.client_secret_hash is None:
        return
    if not secret or not hmac.compare_digest(hash_secret(secret), client.client_secret_hash):
        raise OAuthError("invalid_client", "Authentification du client échouée.", 401)


def _parse(uri: str):
    try:
        p = urlparse(uri)
        p.port                      # lève ValueError sur un port invalide
    except ValueError:
        return None
    return p


def _is_loopback(p) -> bool:
    return p.scheme == "http" and (p.hostname or "").lower() in LOOPBACK_HOSTS


UserAllowed = Callable[[AsyncSession, int], Awaitable[bool]]


class OAuthApp:
    """Serveur d'autorisation d'une app. `issuer`, `resource`, `redirect_hosts` et `exact_redirects` sont lus à chaque
    appel (réglages modifiables à chaud, et par les tests).

    - `redirect_hosts` : hôtes https permis, séparés par des virgules ; `redirect_subdomains` : leurs sous-domaines
      aussi (sinon égalité exacte de l'hôte) ;
    - `exact_redirects` : URI permises telles quelles, séparées par des virgules (schémas privés des apps natives) ;
    - `max_redirect_uris` : adresses de retour par client (un client natif inscrit toutes les siennes d'un coup) ;
    - `loopback_redirects` : boucle locale permise partout, port libre à l'autorisation ;
    - `dev_localhost_redirects` : `http://localhost` et `http://127.0.0.1` hors production seulement, port exact ;
    - `max_active_clients` : plafond global des clients non révoqués de l'app (None : aucun) ;
    - `max_connections_per_user` : connexions vivantes (familles de jetons) par personne (None : aucun) ;
    - `unused_client_ttl` : âge au-delà duquel `purge_unused_clients` supprime un client qui n'a jamais eu de jeton ;
    - `user_allowed(db, user_id)` : contrôle rejoué à l'échange du code, au rafraîchissement et, si `verify_user`,
      à chaque jeton d'accès présenté ;
    - `revoke_when_denied` : personne refusée au rafraîchissement → famille révoquée (sinon gardée, refus seul).
    """

    def __init__(self, *, app: str, issuer: Callable[[], str], resource: Callable[[], str], scopes: tuple[str, ...],
                 token_prefix: str, redirect_hosts: Callable[[], str], user_allowed: UserAllowed,
                 redirect_subdomains: bool = True, exact_redirects: Optional[Callable[[], str]] = None,
                 max_redirect_uris: int = MAX_REDIRECT_URIS,
                 loopback_redirects: bool = False, dev_localhost_redirects: bool = False,
                 max_active_clients: Optional[int] = None, max_connections_per_user: Optional[int] = None,
                 unused_client_ttl: Optional[timedelta] = None, verify_user: bool = True,
                 revoke_when_denied: bool = True):
        if not scopes:
            raise ValueError("scopes vide")
        self.app = app
        self._issuer = issuer
        self._resource = resource
        self.scopes = tuple(scopes)
        self.client_prefix = f"{token_prefix}_"
        self.access_prefix = f"{token_prefix}_at_"
        self.refresh_prefix = f"{token_prefix}_rt_"
        self._redirect_hosts = redirect_hosts
        self.redirect_subdomains = redirect_subdomains
        self._exact_redirects = exact_redirects
        self.max_redirect_uris = max_redirect_uris
        self.user_allowed = user_allowed
        self.loopback_redirects = loopback_redirects
        self.dev_localhost_redirects = dev_localhost_redirects
        self.max_active_clients = max_active_clients
        self.max_connections_per_user = max_connections_per_user
        self.unused_client_ttl = unused_client_ttl
        self.verify_user = verify_user
        self.revoke_when_denied = revoke_when_denied


    def issuer(self) -> str:
        return self._issuer().rstrip("/")

    def resource(self) -> str:
        return self._resource().rstrip("/")

    def resource_ok(self, resource: Optional[str]) -> bool:
        """RFC 8707 : le jeton n'est émis que pour CE serveur MCP (avec ou sans /mcp)."""
        if not resource:
            return True
        return resource.rstrip("/") in (self.resource(), self.issuer())

    def parse_scope(self, scope: Optional[str]) -> str:
        """Scopes demandés, dans l'ordre de l'app ; vide = tous. Scope inconnu → `invalid_scope`."""
        asked = set((scope or "").split())
        if not asked:
            return " ".join(self.scopes)
        if asked - set(self.scopes):
            raise OAuthError("invalid_scope", "Scope inconnu.")
        return " ".join(s for s in self.scopes if s in asked)

    def _exact_redirect_ok(self, uri: str, p) -> bool:
        if self._exact_redirects is None or p.scheme in UNSAFE_EXACT_SCHEMES or p.fragment:
            return False
        return uri in {u.strip() for u in self._exact_redirects().split(",") if u.strip()}

    def redirect_uri_ok(self, uri: str) -> bool:
        p = _parse(uri)
        if p is None:
            return False
        if self._exact_redirect_ok(uri, p):
            return True
        host = (p.hostname or "").lower()
        if not host or p.fragment or p.username or p.password:
            return False
        if _is_loopback(p):
            if self.loopback_redirects:
                return True
            return self.dev_localhost_redirects and not settings.is_production and host in ("localhost", "127.0.0.1")
        if p.scheme != "https":
            return False
        allowed = [h.strip().lower() for h in self._redirect_hosts().split(",") if h.strip()]
        return any(host == h or (self.redirect_subdomains and host.endswith("." + h)) for h in allowed)

    def client_redirect_ok(self, client: McpOAuthClient, uri: str) -> bool:
        """`uri` vaut-il une adresse inscrite par le client ? Égalité exacte, ou, en boucle locale, même adresse sur un
        autre port (RFC 8252 §7.3)."""
        registered = client.redirect_uris or []
        if uri in registered:
            return True
        if not self.loopback_redirects:
            return False
        asked = _parse(uri)
        if asked is None or not _is_loopback(asked) or asked.fragment or asked.username or asked.password:
            return False
        for r in registered:
            p = urlparse(r)
            if _is_loopback(p) and (p.hostname or "").lower() == (asked.hostname or "").lower() \
                    and p.path == asked.path and p.query == asked.query:
                return True
        return False

    def authorization_response(self, uri: str, params: dict) -> str:
        """Adresse de retour vers le client : `params` (valeurs None omises) puis `iss` (RFC 9207)."""
        sep = "&" if "?" in uri else "?"
        values = {k: v for k, v in params.items() if v is not None}
        return uri + sep + urlencode({**values, "iss": self.issuer()})


    def _client_of_app(self):
        return select(McpOAuthClient.id).where(McpOAuthClient.app == self.app)

    async def register_client(self, db: AsyncSession, data: dict,
                              ip: Optional[str]) -> tuple[McpOAuthClient, Optional[str]]:
        uris = data.get("redirect_uris")
        if not isinstance(uris, list) or not uris or len(uris) > self.max_redirect_uris \
                or not all(isinstance(u, str) and len(u) <= 500 for u in uris):
            raise OAuthError("invalid_redirect_uri", f"redirect_uris : 1 à {self.max_redirect_uris} URL attendues.")
        if not all(self.redirect_uri_ok(u) for u in uris):
            raise OAuthError("invalid_redirect_uri", "redirect_uri non autorisé (hôte hors liste ou non https).")
        method = data.get("token_endpoint_auth_method") or "none"
        if method not in ("none", "client_secret_post", "client_secret_basic"):
            raise OAuthError("invalid_client_metadata", "token_endpoint_auth_method non pris en charge.")
        grants = data.get("grant_types") or ["authorization_code", "refresh_token"]
        if not isinstance(grants, list) or any(g not in ("authorization_code", "refresh_token") for g in grants):
            raise OAuthError("invalid_client_metadata", "grant_types : authorization_code et refresh_token seulement.")
        rtypes = data.get("response_types") or ["code"]
        if rtypes != ["code"]:
            raise OAuthError("invalid_client_metadata", "response_types : code seulement.")
        if self.max_active_clients is not None:
            active = (await db.execute(select(func.count(McpOAuthClient.id)).where(
                McpOAuthClient.app == self.app, McpOAuthClient.revoked_at.is_(None)))).scalar_one()
            if active >= self.max_active_clients:
                host = urlparse(self.issuer()).hostname or self.issuer()
                raise OAuthError("access_denied", f"Trop de clients inscrits : révoquez-en depuis {host}.", 403)
        name = data.get("client_name")
        name = name.strip()[:200] if isinstance(name, str) and name.strip() else None
        secret = secrets.token_urlsafe(32) if method != "none" else None
        client = McpOAuthClient(
            app=self.app, client_id=self.client_prefix + secrets.token_urlsafe(18),
            client_secret_hash=hash_secret(secret) if secret else None, client_name=name, redirect_uris=uris,
            token_endpoint_auth_method=method, created_ip=(ip or "")[:64] or None,
        )
        db.add(client)
        await db.flush()
        return client, secret

    async def active_client(self, db: AsyncSession, client_id: Optional[str]) -> Optional[McpOAuthClient]:
        if not client_id:
            return None
        c = (await db.execute(select(McpOAuthClient).where(
            McpOAuthClient.client_id == client_id, McpOAuthClient.app == self.app))).scalar_one_or_none()
        return c if c is not None and c.revoked_at is None else None

    check_client_secret = staticmethod(check_client_secret)

    def client_out(self, c: McpOAuthClient, secret: Optional[str] = None) -> dict:
        out = {
            "client_id": c.client_id,
            "client_id_issued_at": int(c.created_at.timestamp()) if c.created_at else None,
            "client_name": c.client_name,
            "redirect_uris": c.redirect_uris,
            "token_endpoint_auth_method": c.token_endpoint_auth_method,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": " ".join(self.scopes),
        }
        if secret:
            out["client_secret"] = secret
            out["client_secret_expires_at"] = 0
        return out

    async def purge_unused_clients(self, db: AsyncSession) -> int:
        """Supprime les clients de l'app inscrits depuis plus de `unused_client_ttl` sans aucun jeton émis (leurs codes
        partent avec eux). Le commit revient à l'appelant."""
        if self.unused_client_ttl is None:
            return 0
        has_token = select(McpOAuthToken.id).where(McpOAuthToken.client_pk == McpOAuthClient.id).exists()
        res = await db.execute(delete(McpOAuthClient).where(
            McpOAuthClient.app == self.app, McpOAuthClient.created_at < utcnow() - self.unused_client_ttl,
            ~has_token))
        return res.rowcount or 0


    async def active_connections(self, db: AsyncSession, user_id: int) -> int:
        """Familles de jetons vivantes de la personne pour cette app."""
        n = (await db.execute(
            select(func.count(func.distinct(McpOAuthToken.family_id)))
            .join(McpOAuthClient, McpOAuthClient.id == McpOAuthToken.client_pk)
            .where(McpOAuthToken.user_id == user_id, McpOAuthToken.revoked_at.is_(None),
                   McpOAuthToken.refresh_expires_at > utcnow(), McpOAuthClient.app == self.app,
                   McpOAuthClient.revoked_at.is_(None)))).scalar_one()
        return int(n or 0)

    async def _check_connections(self, db: AsyncSession, user_id: int) -> None:
        if self.max_connections_per_user is not None \
                and await self.active_connections(db, user_id) >= self.max_connections_per_user:
            raise OAuthError("access_denied", "Trop de connexions actives : révoquez-en une avant d'en ouvrir une autre.",
                             403)


    def _audit(self, db: AsyncSession, client_pk: Optional[int], user_id: Optional[int], tool: str, status: str) -> None:
        db.add(McpAuditLog(app=self.app, client_pk=client_pk, user_id=user_id, tool=tool, status=status))

    async def create_code(self, db: AsyncSession, client: McpOAuthClient, user_id: int, redirect_uri: str,
                          code_challenge: str, scope: str, resource: Optional[str]) -> str:
        if client.app != self.app:
            raise OAuthError("invalid_client", "Client inconnu ou révoqué.", 401)
        await self._check_connections(db, user_id)
        code = secrets.token_urlsafe(32)
        db.add(McpOAuthCode(code_hash=hash_secret(code), client_pk=client.id, user_id=user_id, redirect_uri=redirect_uri,
                            code_challenge=code_challenge, scope=scope, resource=resource,
                            expires_at=utcnow() + CODE_TTL))
        await db.flush()
        return code

    async def _issue(self, db: AsyncSession, *, client_pk: int, user_id: int, family_id: str, scope: str,
                     resource: Optional[str], code_id: Optional[int]) -> dict:
        access = self.access_prefix + secrets.token_urlsafe(32)
        refresh = self.refresh_prefix + secrets.token_urlsafe(32)
        now = utcnow()
        db.add(McpOAuthToken(client_pk=client_pk, user_id=user_id, family_id=family_id, code_id=code_id,
                             access_hash=hash_secret(access), access_expires_at=now + ACCESS_TTL,
                             refresh_hash=hash_secret(refresh), refresh_expires_at=now + REFRESH_TTL,
                             scope=scope, resource=resource))
        await db.flush()
        return {"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()),
                "refresh_token": refresh, "scope": scope}

    @staticmethod
    async def revoke_family(db: AsyncSession, family_id: str) -> int:
        res = await db.execute(update(McpOAuthToken)
                               .where(McpOAuthToken.family_id == family_id, McpOAuthToken.revoked_at.is_(None))
                               .values(revoked_at=utcnow()))
        return res.rowcount or 0

    async def exchange_code(self, db: AsyncSession, client: McpOAuthClient, code: str, redirect_uri: Optional[str],
                            verifier: Optional[str], resource: Optional[str]) -> dict:
        if not code or not verifier:
            raise OAuthError("invalid_request", "code et code_verifier sont requis.")
        h = hash_secret(code)
        now = utcnow()
        of_app = McpOAuthCode.client_pk.in_(self._client_of_app())
        # Prise atomique (UPDATE … WHERE used_at IS NULL) : deux échanges simultanés du même
        # code, même sur deux workers, ne peuvent pas réussir tous les deux.
        row = (await db.execute(update(McpOAuthCode)
                                .where(McpOAuthCode.code_hash == h, McpOAuthCode.used_at.is_(None), of_app)
                                .values(used_at=now)
                                .returning(McpOAuthCode.id)
                                .execution_options(synchronize_session=False))).first()
        if row is None:
            used = (await db.execute(select(McpOAuthCode).where(McpOAuthCode.code_hash == h, of_app))).scalar_one_or_none()
            if used is not None:
                # Code rejoué (RFC 6749 §4.1.2) : les jetons déjà émis avec lui sont révoqués.
                fams = (await db.execute(select(McpOAuthToken.family_id)
                                         .where(McpOAuthToken.code_id == used.id))).scalars().all()
                for f in set(fams):
                    await self.revoke_family(db, f)
                self._audit(db, used.client_pk, used.user_id, "oauth.code_replay", "denied")
                await db.commit()
            raise OAuthError("invalid_grant", "Code invalide, expiré ou déjà utilisé.")
        c = await db.get(McpOAuthCode, row[0])
        if c.client_pk != client.id or c.expires_at < now:
            await db.commit()
            raise OAuthError("invalid_grant", "Code invalide, expiré ou déjà utilisé.")
        if redirect_uri is not None and redirect_uri != c.redirect_uri:
            await db.commit()
            raise OAuthError("invalid_grant", "redirect_uri différent de celui de l'autorisation.")
        if not hmac.compare_digest(pkce_s256(verifier), c.code_challenge):
            await db.commit()
            raise OAuthError("invalid_grant", "Vérification PKCE échouée.")
        if resource and not self.resource_ok(resource):
            await db.commit()
            raise OAuthError("invalid_target", "Ressource inconnue.")
        if not await self.user_allowed(db, c.user_id):
            await db.commit()
            raise OAuthError("access_denied", "Compte non autorisé.", 403)
        try:
            await self._check_connections(db, c.user_id)
        except OAuthError:
            await db.commit()
            raise
        tokens = await self._issue(db, client_pk=client.id, user_id=c.user_id, family_id=secrets.token_hex(16),
                                   scope=c.scope, resource=c.resource or self.resource(), code_id=c.id)
        client.last_used_at = now
        self._audit(db, client.id, c.user_id, "oauth.token", "ok")
        await db.commit()
        return tokens

    async def refresh_tokens(self, db: AsyncSession, client: McpOAuthClient, refresh: Optional[str]) -> dict:
        if not refresh:
            raise OAuthError("invalid_request", "refresh_token requis.")
        if not refresh.startswith(self.refresh_prefix):
            raise OAuthError("invalid_grant", "Jeton de rafraîchissement invalide, expiré ou révoqué.")
        h = hash_secret(refresh)
        now = utcnow()
        of_app = McpOAuthToken.client_pk.in_(self._client_of_app())
        row = (await db.execute(update(McpOAuthToken)
                                .where(McpOAuthToken.refresh_hash == h, McpOAuthToken.rotated_at.is_(None),
                                       McpOAuthToken.revoked_at.is_(None), of_app)
                                .values(rotated_at=now)
                                .returning(McpOAuthToken.id)
                                .execution_options(synchronize_session=False))).first()
        if row is None:
            old = (await db.execute(select(McpOAuthToken)
                                    .where(McpOAuthToken.refresh_hash == h, of_app))).scalar_one_or_none()
            if old is not None and old.rotated_at is not None:
                # Rejeu d'un jeton déjà échangé : vol probable, toute la famille tombe.
                await self.revoke_family(db, old.family_id)
                self._audit(db, old.client_pk, old.user_id, "oauth.refresh_replay", "denied")
                await db.commit()
            raise OAuthError("invalid_grant", "Jeton de rafraîchissement invalide, expiré ou révoqué.")
        tok = await db.get(McpOAuthToken, row[0])
        if tok.client_pk != client.id or (tok.refresh_expires_at and tok.refresh_expires_at < now):
            await db.rollback()
            raise OAuthError("invalid_grant", "Jeton de rafraîchissement invalide, expiré ou révoqué.")
        if not await self.user_allowed(db, tok.user_id):
            if self.revoke_when_denied:
                await self.revoke_family(db, tok.family_id)
                await db.commit()
            else:
                await db.rollback()
            raise OAuthError("access_denied", "Compte non autorisé.", 403)
        # L'ancien jeton d'accès cesse aussi de valoir : un seul couple vivant par famille.
        tok.revoked_at = now
        tokens = await self._issue(db, client_pk=client.id, user_id=tok.user_id, family_id=tok.family_id,
                                   scope=tok.scope, resource=tok.resource, code_id=None)
        client.last_used_at = now
        await db.commit()
        return tokens

    async def revoke_token(self, db: AsyncSession, client: Optional[McpOAuthClient], token: str) -> None:
        """RFC 7009 : jeton d'accès ou de rafraîchissement ; toute la famille est révoquée.
        Jeton inconnu (ou d'une autre app) : succès silencieux (pas d'oracle)."""
        h = hash_secret(token or "")
        tok = (await db.execute(select(McpOAuthToken).where(
            (McpOAuthToken.access_hash == h) | (McpOAuthToken.refresh_hash == h),
            McpOAuthToken.client_pk.in_(self._client_of_app())))).scalar_one_or_none()
        if tok is None or (client is not None and tok.client_pk != client.id):
            return
        await self.revoke_family(db, tok.family_id)
        self._audit(db, tok.client_pk, tok.user_id, "oauth.revoke", "ok")
        await db.commit()

    @staticmethod
    async def revoke_client(db: AsyncSession, client: McpOAuthClient) -> int:
        client.revoked_at = utcnow()
        res = await db.execute(update(McpOAuthToken)
                               .where(McpOAuthToken.client_pk == client.id, McpOAuthToken.revoked_at.is_(None))
                               .values(revoked_at=utcnow()))
        return res.rowcount or 0


    async def verify_access(self, db: AsyncSession, token: str) -> Optional[AccessInfo]:
        if not token or not token.startswith(self.access_prefix) or len(token) > 200:
            return None
        tok = (await db.execute(select(McpOAuthToken)
                                .where(McpOAuthToken.access_hash == hash_secret(token)))).scalar_one_or_none()
        now = utcnow()
        if tok is None or tok.revoked_at is not None or tok.access_expires_at < now:
            return None
        if tok.resource and not self.resource_ok(tok.resource):
            return None
        client = await db.get(McpOAuthClient, tok.client_pk)
        if client is None or client.revoked_at is not None or client.app != self.app:
            return None
        if self.verify_user and not await self.user_allowed(db, tok.user_id):
            return None
        # Dernière utilisation : au plus une écriture par minute et par jeton.
        if tok.last_used_at is None or (now - tok.last_used_at).total_seconds() > 60:
            tok.last_used_at = now
            client.last_used_at = now
            await db.commit()
        return AccessInfo(token_pk=tok.id, family_id=tok.family_id, client_pk=client.id,
                          client_name=client.client_name, user_id=tok.user_id, scope=tok.scope, app=self.app)
