"""cm : partage d'un groupe de comptes avec une personne (par e-mail), commun à toutes les routes qui partagent.

- La personne invitée est prévenue : e-mail (FR / EN) qui dit qui invite, sur quel groupe, avec quel niveau, et le
  lien vers la page Partage (inscription d'abord si elle n'a pas de compte : elle y revient ensuite) ; et
  notification dans la cloche si elle a déjà un compte (type « invitation »).
- L'invitation reste liée à l'adresse : elle apparaît dans Partage une fois connecté avec cette adresse.
- Groupe « Accès de <e-mail> » : partager des comptes cochés (assistant « Donner accès », ancienne route de partage
  d'un compte seul) les range dans ce groupe, réutilisé ensuite pour la même personne. C'est un groupe comme les
  autres (visible et modifiable) : on ne partage plus un compte seul, on partage des groupes.
- Partager un groupe de mon tiroir crée seulement le partage (cm_group_shares) ; le tiroir partagé est calculé par
  services/cm_access.enrich à partir des partages acceptés.
- Nom affiché : ce que les autres voient de moi (invitations, « Partagé avec moi », propriétaire d'un compte), c'est
  le nom de mon compte (modifiable depuis la page Partage et Mon compte).
"""
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.i18n import LANG, tr, trf
from src.models.cm import CmGroup, CmGroupAccount, CmGroupShare
from src.models.user import User
from src.services import cm_access, cm_notif_prefs
from src.services.cm_tenant import Tenant
from src.services.email_service import EMAIL_SIGNATURE, HELLO_EMAIL, HELLO_FROM, email_languages, send_account_email

MAX_GROUPS = 50
MAX_GROUP_ACCOUNTS = 200
GROUP_COLORS = ("blue", "orange", "green", "purple", "pink", "teal", "amber", "slate", "red", "indigo", "cyan", "lime", "rose",
                "sky", "emerald", "brown")

ROLE_LABEL = {"admin": "Admin", "editor": "Peut publier", "viewer": "Lecture seule"}
# Nom du groupe implicite, dans la langue de la personne qui partage (un nom de groupe n'est jamais traduit ensuite).
IMPLICIT_NAME = {"fr": "Accès de {}", "en": "Access for {}"}


def display_name(u: Optional[User]) -> Optional[str]:
    """Nom que les autres voient : le nom du compte (« Votre nom affiché »), sinon l'adresse e-mail."""
    if u is None:
        return None
    return (u.name or "").strip() or u.email


async def owner_name(db: AsyncSession, owner_user_id: Optional[int]) -> Optional[str]:
    """Nom affiché du propriétaire d'un tiroir."""
    return display_name(await db.get(User, owner_user_id) if owner_user_id else None)


async def user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    return (await db.execute(select(User).where(func.lower(User.email) == email.lower()))).scalar_one_or_none()


def share_out(s: CmGroupShare) -> dict:
    from src.services.cm_service import iso
    return {"id": s.id, "group_id": s.group_id, "email": s.email, "role": s.role, "role_label": ROLE_LABEL.get(s.role),
            "keywords": bool(s.keywords) or s.role == "admin",
            "status": s.status, "created_at": iso(s.created_at), "responded_at": iso(s.responded_at)}


# --------------------------------------------------------------------------
# Invitation : création, e-mail, cloche
# --------------------------------------------------------------------------

async def upsert_share(db: AsyncSession, g: CmGroup, email: str, role: str, by: User,
                       keywords: Optional[bool] = None) -> tuple[CmGroupShare, bool]:
    """Invitation sur un groupe (ou nouveau niveau si elle existe). Rend (partage, à prévenir) : à prévenir quand
    l'invitation est nouvelle, ou relancée après un refus. Déjà acceptée : le niveau s'applique tout de suite."""
    email = email.lower()
    s = (await db.execute(select(CmGroupShare).where(CmGroupShare.group_id == g.id, CmGroupShare.email == email))).scalar_one_or_none()
    notify = s is None or s.status == "declined"
    if s is None:
        s = CmGroupShare(group_id=g.id, email=email, role=role, status="pending", invited_by_user_id=by.id,
                         keywords=bool(keywords) and role == "editor")
        db.add(s)
    else:
        s.role = role
        if keywords is not None:
            s.keywords = bool(keywords)
        if role != "editor":
            s.keywords = False                   # Admin : toujours ; Lecture seule : jamais
        if s.status == "declined":
            s.status, s.responded_at, s.invited_by_user_id = "pending", None, by.id
    await db.flush()
    return s, notify


def invitation_link(share_id: int, registered: bool) -> str:
    """Lien de l'e-mail : la page Partage (l'invitation y est mise en avant) ; sans compte, l'inscription d'abord,
    qui ramène sur cette page (?suite=, comme la connexion)."""
    base = (settings.CM_URL or settings.APP_URL or "").rstrip("/")
    path = f"/partage?invitation={share_id}"
    return f"{base}{path}" if registered else f"{base}/inscription?suite={quote(path, safe='')}"


async def notify_invitation(db: AsyncSession, s: CmGroupShare, g: CmGroup, by: User, *, email: bool = True,
                            others: int = 0) -> None:
    """Prévient la personne invitée : e-mail (en arrière-plan) et, si elle a un compte, cloche + téléphone +
    navigateur selon ses réglages (type « invitation » du catalogue). Valide la session (services/cm_push.py
    notify_person) : à appeler une fois le partage prêt. Langue : sa préférence si elle a un compte, sinon celle
    de la personne qui invite. Renvoi groupé (routers/cm_sharing.py) : un seul e-mail (`email=False` pour les
    autres partages), qui mentionne les `others` autres invitations en attente."""
    target = await user_by_email(db, s.email)
    lang = ((await email_languages(db, [s.email])).get(s.email) or "fr") if target is not None else LANG.get()
    who, role = display_name(by), tr(ROLE_LABEL[s.role], lang)
    n = len(await cm_access._group_accounts(db, g.id))
    count = tr("Ce groupe réunit 1 compte TikTok, YouTube ou Instagram.", lang) if n == 1 else \
        trf("Ce groupe réunit {} comptes TikTok, YouTube ou Instagram.", lang, n)
    how = tr("Acceptez ou refusez l'invitation dans Chapote CM, page Partage :", lang) if target is not None else \
        trf("Créez votre compte Chapote CM avec cette adresse ({}), puis acceptez l'invitation dans la page Partage :", lang, s.email)
    lines = [trf("{} vous invite à rejoindre le groupe « {} » sur Chapote CM, avec le niveau « {} ».", lang, who, g.name, role),
             "", count, *(["", trf("Vous avez aussi {} autre(s) invitation(s) en attente, dans la même page.", lang,
                                  others)] if others else []),
             "", how, "", invitation_link(s.id, target is not None), "",
             tr("Si vous n'attendiez pas cette invitation, vous pouvez ignorer ce message.", lang), "",
             tr(EMAIL_SIGNATURE, lang)]
    title = trf("{} vous invite sur « {} »", lang, who, g.name)
    # Personne inscrite : ses réglages de notifications décident de l'e-mail (type « invitation ») ; cloche, téléphone
    # et navigateur passent par le moteur commun (services/cm_push.py), qui valide la session au passage.
    if email and (target is None or (await cm_notif_prefs.prefs_of(db, target.id)).wants("invitation", "email")):
        send_account_email([s.email], title, "\n".join(lines), kind="cm_invite", from_addr=HELLO_FROM,
                           reply_to=HELLO_EMAIL, lang=lang, error_label="cm invitation")
    if target is not None:
        from src.services import cm_push
        await cm_push.notify_person(
            db, target.id, "invitation",
            title=lambda lg: trf("{} vous invite sur « {} »", lg, who, g.name),
            body=lambda lg: trf("Niveau « {} ». Acceptez ou refusez dans Partage.", lg, tr(ROLE_LABEL[s.role], lg or "fr")),
            data={"share_id": s.id, "group_id": g.id}, link=f"/partage?invitation={s.id}", email=False)


# --------------------------------------------------------------------------
# Groupe implicite (« Donner accès » à des comptes cochés)
# --------------------------------------------------------------------------

async def implicit_group(db: AsyncSession, tenant, email: str, name: Optional[str] = None, *,
                         default_name: Optional[str] = None) -> CmGroup:
    """Groupe où ranger les comptes partagés avec `email` : le nom choisi (nouveau groupe) ; sinon `default_name` (le
    nom du compte, quand un seul compte est partagé : règle des groupes de docs/CM_FUSION_SPEC.md), sinon « Accès de
    <e-mail> » (ancienne route /shares). Sans nom choisi, un groupe de l'un de ces noms déjà partagé avec cette personne
    est réutilisé (les comptes s'y ajoutent)."""
    if tenant.org_id or tenant.owner_user_id is None:     # pas un tiroir (équipe chapote.fr) : aucun groupe cm
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Groupe introuvable")
    names = {lang: tpl.format(email)[:60] for lang, tpl in IMPLICIT_NAME.items()}
    default_name = " ".join((default_name or "").split())[:60] or None
    auto = default_name or names.get(LANG.get(), names["fr"])
    if not name:
        reuse = list(names.values()) + ([default_name] if default_name else [])
        g = (await db.execute(select(CmGroup).join(CmGroupShare, CmGroupShare.group_id == CmGroup.id).where(
            tenant.where(CmGroup), CmGroup.name.in_(reuse), CmGroupShare.email == email.lower())
            .order_by(CmGroup.id).limit(1))).scalar_one_or_none()
        if g is not None:
            return g
    count = (await db.execute(select(func.count()).select_from(CmGroup).where(tenant.where(CmGroup)))).scalar() or 0
    if count >= MAX_GROUPS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUPS} groupes au plus.")
    g = CmGroup(owner_user_id=tenant.owner_user_id,
                name=(" ".join((name or "").split()) or auto)[:60], color=GROUP_COLORS[count % len(GROUP_COLORS)])
    db.add(g)
    await db.flush()
    return g


async def add_accounts(db: AsyncSession, g: CmGroup, keys) -> None:
    """Ajoute ces comptes (plateforme, id) au groupe (déjà vérifiés par l'appelant)."""
    have = await cm_access._group_accounts(db, g.id)
    new = [k for k in dict.fromkeys(keys) if k not in have]
    if len(have) + len(new) > MAX_GROUP_ACCOUNTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{MAX_GROUP_ACCOUNTS} comptes au plus par groupe.")
    for p, a in new:
        db.add(CmGroupAccount(group_id=g.id, platform=p, account_id=a))
    await db.flush()


async def _visible_groups(db: AsyncSession, tenant: Tenant) -> list[CmGroup]:
    """Groupes que cette personne voit (GET /groups, tableau « Par groupe » de /stats)."""
    groups = (await db.execute(
        select(CmGroup).where(tenant.where(CmGroup)).order_by(func.lower(CmGroup.name), CmGroup.id)
    )).scalars().all()
    if getattr(tenant, "multi", False):      # périmètre combiné : les groupes permis dans chaque espace
        return [g for g in groups if any(cm_access._same_tenant(g, t) and cm_access.group_allowed(t, g.id)
                                         for t in tenant.tenants)]
    return [g for g in groups if cm_access.group_allowed(tenant, g.id)]
