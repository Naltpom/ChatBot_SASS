"""cm : lien d'invitation à un groupe de comptes, à envoyer par message (WhatsApp, SMS…), plutôt que de
taper une adresse e-mail. Ajouts seulement : le partage par e-mail (cm_team) reste tel quel.

- `POST /api/cm/groups/{id}/invite-link {role}` (admin du groupe) : nouveau lien valable 7 jours.
- `DELETE /api/cm/groups/{id}/invite-link` : désactive les liens du groupe.
- `GET /api/cm/invite-links/{token}` (connecté) : aperçu (groupe, propriétaire, rôle, nombre de comptes).
- `POST /api/cm/invite-links/{token}/accept` (connecté) : rejoint le groupe avec ce rôle (comme une invitation acceptée).
- `GET /api/cm/join?t=…` : page web du lien (celle qu'on envoie) : continuer sur le site (`web_url` :
  cm.chapote.fr/partage?lien=<jeton>, connexion ou inscription d'abord, puis aperçu et « Rejoindre ») ou ouvrir l'app.
"""
import hashlib
import html
import secrets
from datetime import timedelta
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.services.cm_launch import gate as cm_launch_gate
from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.i18n import browser_lang, tr, trf
from src.models.cm import CmGroup, CmGroupShare
from src.models.cm_mobile import CmGroupInviteLink
from src.models.user import User
from src.routers.cm import get_cm_user
from src.routers import cm_team
from src.services import cm_access, cm_share
from src.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/cm", tags=["cm-invite-links"], dependencies=[Depends(cm_launch_gate)])

LINK_TTL = timedelta(days=7)
link_limiter = RateLimiter("rl:cminvitelink:", 30, 3600)
join_limiter = RateLimiter("rl:cminvitejoin:", 60, 3600)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _public_base() -> str:
    return (settings.CM_URL or "https://cm.chapote.fr").rstrip("/")


def _web_url(token: str) -> str:
    """Le lien côté site : page Partage, qui montre l'invitation et la fait rejoindre (après connexion / inscription)."""
    return f"{_public_base()}/partage?lien={quote(token)}"


class LinkIn(BaseModel):
    role: Literal["admin", "editor", "viewer"] = "viewer"


@router.post("/groups/{group_id}/invite-link")
async def create_link(group_id: int, body: LinkIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    g, tenant = await cm_team._group_admin(db, user, group_id)
    if not await link_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de liens créés : réessayez dans une heure.")
    token = secrets.token_urlsafe(24)          # groupe de mon tiroir : partagé tel quel, sans équipe
    link = CmGroupInviteLink(group_id=g.id, token_hash=_hash(token), role=body.role, created_by_user_id=user.id,
                             created_at=utcnow(), expires_at=utcnow() + LINK_TTL)
    db.add(link)
    await db.commit()
    return {"token": token, "url": f"{_public_base()}/api/cm/join?t={quote(token)}", "web_url": _web_url(token),
            "role": body.role, "role_label": cm_share.ROLE_LABEL[body.role], "expires_at": link.expires_at.isoformat(),
            "group_name": g.name}


@router.delete("/groups/{group_id}/invite-link")
async def revoke_links(group_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    g, _ = await cm_team._group_admin(db, user, group_id)
    await db.execute(update(CmGroupInviteLink).where(CmGroupInviteLink.group_id == g.id, CmGroupInviteLink.revoked_at.is_(None))
                     .values(revoked_at=utcnow()))
    await db.commit()
    return {"ok": True}


async def _valid(db: AsyncSession, token: str) -> tuple[CmGroupInviteLink, CmGroup]:
    missing = HTTPException(status.HTTP_404_NOT_FOUND, "Lien d'invitation invalide ou expiré : demandez-en un nouveau.")
    if not token or len(token) > 100:
        raise missing
    link = (await db.execute(select(CmGroupInviteLink).where(CmGroupInviteLink.token_hash == _hash(token)))).scalar_one_or_none()
    if link is None or link.revoked_at is not None or link.expires_at < utcnow():
        raise missing
    g = await db.get(CmGroup, link.group_id)
    if g is None:
        raise missing
    return link, g


def avatar_with_token(g: CmGroup, token: str) -> Optional[str]:
    """Photo envoyée du groupe, lisible par la personne qui a le lien (GET /groups/{id}/avatar?t=…) : elle ne voit pas
    encore le groupe, l'API lui refuserait sinon l'image."""
    url = g.avatar_url
    if not url or not url.startswith(f"/api/cm/groups/{g.id}/avatar"):
        return url
    return f"{url}{'&' if '?' in url else '?'}t={quote(token)}"


async def link_allows(db: AsyncSession, token: Optional[str], group_id: int) -> bool:
    """Le jeton est celui d'un lien d'invitation valide de ce groupe."""
    if not token:
        return False
    try:
        _, g = await _valid(db, token)
    except HTTPException:
        return False
    return g.id == group_id


@router.get("/invite-links/{token}")
async def preview(token: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    link, g = await _valid(db, token)
    by = await db.get(User, link.created_by_user_id) if link.created_by_user_id else None
    email = (user.email or "").lower()
    mine = (await db.execute(select(CmGroupShare.status).where(CmGroupShare.group_id == g.id,
                                                               CmGroupShare.email == email))).scalar_one_or_none()
    return {"group_id": g.id, "group_name": g.name, "group_color": g.color,
            "group_avatar_url": avatar_with_token(g, token), "group_description": g.description, "role": link.role,
            "role_label": cm_share.ROLE_LABEL[link.role], "accounts": len(await cm_access._group_accounts(db, g.id)),
            "owner": await cm_share.owner_name(db, g.organization_id, g.owner_user_id),
            "invited_by": cm_share.display_name(by), "expires_at": link.expires_at.isoformat(),
            "already_member": mine == "accepted" or await _owns_group(db, user, g)}


async def _owns_group(db: AsyncSession, user: User, g: CmGroup) -> bool:
    """Le groupe est à moi (mon tiroir, ou une équipe pas encore migrée que j'administre) : rien à rejoindre."""
    t = await cm_access._tenant_for_group(db, user, g)
    return t is not None and t.cm_role == "admin"


@router.post("/invite-links/{token}/accept")
async def accept(token: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_cm_user)):
    if not await join_limiter.check(str(user.id)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de tentatives : réessayez plus tard.")
    link, g = await _valid(db, token)
    if await _owns_group(db, user, g):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce groupe est déjà à vous : rien à rejoindre.")
    email = (user.email or "").lower()
    s = (await db.execute(select(CmGroupShare).where(CmGroupShare.group_id == g.id, CmGroupShare.email == email))).scalar_one_or_none()
    if s is None:
        s = CmGroupShare(group_id=g.id, email=email, role=link.role, status="accepted", user_id=user.id,
                         invited_by_user_id=link.created_by_user_id, created_at=utcnow(), responded_at=utcnow())
        db.add(s)
    elif s.status != "accepted":
        s.role, s.status, s.user_id, s.responded_at = link.role, "accepted", user.id, utcnow()
    link.uses = (link.uses or 0) + 1
    await db.flush()
    await cm_access.recompute_member(db, g.organization_id, email)
    await db.commit()
    return {"ok": True, "group_id": g.id, "group_name": g.name, "org_id": cm_access.space_of(g, user.id), "role": s.role}


_JOIN = """<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
:root{{color-scheme:light dark;--bg:#f5f5f7;--fg:#1d1d1f;--mute:#6e6e73;--card:#fff;--line:#e8e8ed;--accent:#0071e3}}
@media (prefers-color-scheme:dark){{:root{{--bg:#000;--fg:#f5f5f7;--mute:#a1a1a6;--card:#1c1c1e;--line:#2c2c2e;--accent:#0a84ff}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,sans-serif}}
main{{max-width:440px;margin:0 auto;padding:48px 20px;display:flex;flex-direction:column;gap:16px}}
h1{{font-size:26px;line-height:1.2;margin:0}} p{{margin:0;color:var(--mute)}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:8px}}
.btn{{display:flex;align-items:center;justify-content:center;min-height:52px;border-radius:14px;background:var(--accent);color:#fff;font-weight:600;text-decoration:none}}
.btn2{{background:var(--card);color:var(--accent);border:1px solid var(--line)}}
code{{word-break:break-all;font-size:13px}}</style></head><body><main>{body}</main></body></html>"""


def _join_html(body: str, lang: str) -> str:
    return _JOIN.format(body=body, lang=lang, title=html.escape(tr("Invitation Chapote CM", lang)))


@router.get("/join", response_class=HTMLResponse)
async def join_page(request: Request, t: str = "", db: AsyncSession = Depends(get_db)):
    """Page du lien ; langue : `?lang=` ou Accept-Language du navigateur (src.i18n.browser_lang)."""
    headers = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
               "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}
    lang = browser_lang(request)

    def tx(text: str) -> str:
        return html.escape(tr(text, lang), quote=False)

    try:
        _, g = await _valid(db, t)
    except HTTPException:
        return HTMLResponse(_join_html("<h1>" + tx("Lien expiré") + "</h1><p>"
                                       + tx("Ce lien d'invitation n'est plus valable. Demandez-en un nouveau à la personne qui vous l'a envoyé.")
                                       + "</p>", lang),
                            status_code=404, headers=headers)
    app_link = f"chapotecm://join?t={quote(t)}"
    body = ("<h1>" + html.escape(trf("Rejoindre « {} »", lang, g.name), quote=False) + "</h1>"
            "<p>" + tx("On vous invite à suivre ce groupe de comptes TikTok, YouTube et Instagram dans Chapote CM.") + "</p>"
            f'<a class="btn" href="{html.escape(_web_url(t))}">' + tx("Continuer sur le site") + "</a>"
            f'<a class="btn btn2" href="{html.escape(app_link)}">' + tx("Ouvrir dans l'app Chapote CM") + "</a>"
            '<div class="card"><strong>' + tx("L'app ne s'ouvre pas ?") + "</strong>"
            "<p>" + tx("Installez Chapote CM, connectez-vous, puis dans Partage (ou à l'étape « Vos comptes » de l'inscription) touchez « J'ai un lien d'invitation » et collez ce lien :") + "</p>"
            f"<code>{html.escape(_public_base())}/api/cm/join?t={html.escape(t)}</code></div>")
    return HTMLResponse(_join_html(body, lang), headers=headers)
