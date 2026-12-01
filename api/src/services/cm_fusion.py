"""Fusion « une personne = un seul tiroir », étape 2 : migration des données (docs/CM_FUSION_SPEC.md, « Migration »).

Appelée par POST /api/cm/debug/fusion-migrate (jeton de service), en simulation par défaut. Tout se fait dans UNE
transaction, tables touchées verrouillées en écriture (la production tourne pendant ce temps) : la simulation fait
vraiment le travail, mesure le résultat, puis annule tout ; l'application ne valide que si aucun contrôle ne bloque.
Relancer ne fait rien de plus (une équipe migrée est marquée, CmMigratedTeam, et n'a plus de données cm).

Équipes traitées d'office : celles qui ont des données propres à cm (Instagram, Threads, Facebook, publications cm,
groupes, dossiers, Drive, mots-clés, rôles cm…). Une équipe qui n'a que des comptes ou publications TikTok / YouTube
peut être une équipe de l'Espace client chapote.fr (mêmes tables) : signalée, migrée seulement si on la demande.

Pour chaque équipe migrée :
0. Les publications archivées avant les stockages multiples (sans `archive.link_id`) sont rattachées au premier Drive
   de leur espace d'origine, qui les comptait jusque-là : réunir les deux espaces ne les fait pas changer de Drive.
1. Doublons chez son propriétaire (même compte de plateforme déjà dans son tiroir, même dossier de bibliothèque, même
   Drive) : la ligne de l'équipe est gardée (elle porte l'historique), ce qui pointait vers l'autre lui est rattaché
   (cibles, chiffres, groupes, mots-clés, `archive.link_id`, clés « plateforme:id »…), puis le doublon est supprimé.
   Si la ligne gardée est déconnectée (ou retirée) et son double actif, elle reprend la connexion du double.
2. Toutes les lignes cm de l'équipe passent à son propriétaire (`organization_id` vide, `owner_user_id` rempli), y
   compris les publications TikTok / YouTube faites depuis chapote.fr, les transferts et les demandes de reprise.
3. Les membres deviennent membres des groupes : un membre limité à des groupes reçoit un partage accepté de chaque
   groupe qu'il voyait sans partage (rôle de sa ligne, plafonné à « Peut publier ») ; ses comptes donnés un par un
   vont dans un groupe visible « Accès de <e-mail> », partagé ; un membre sans limite reçoit un partage de chaque
   groupe du propriétaire (Admin pour un administrateur de l'équipe, sinon le rôle de sa ligne, « Peut publier » par
   défaut, avec le droit des mots-clés qu'il avait), plus un groupe « Autres comptes » pour les comptes rangés dans
   aucun groupe. Une invitation à l'équipe pas encore acceptée (invitation chapote.fr en attente) devient une
   invitation aux mêmes groupes ; une ligne cm sans adhésion ni invitation (personne retirée de l'équipe) et un
   partage accepté par une personne qui n'est plus membre ne donnent rien : ils ne donnaient aucun accès.
   Puis, si l'équipe avait des données propres à cm et n'a aucun chatbot chapote.fr, ses rôles cm et ses adhésions
   (hors propriétaire) sont retirés.
4. L'équipe elle-même reste (chapote.fr), vide côté cm, et marquée migrée : son `org_id` désigne toujours le tiroir
   de son propriétaire, pour cm comme pour les modules TikTok / YouTube de l'Espace client.
5. Rapport : lignes déplacées par table (avec leurs identifiants, pour un retour arrière), doublons fusionnés,
   partages créés, adhésions retirées, et comparaison des accès de chaque personne concernée : comptes visibles, rôle
   et droit des mots-clés par compte, avant (ancien calcul, chemin des équipes) et après (calcul des tiroirs, sur les
   données migrées). Une perte d'accès qui n'est pas expliquée par la fusion d'un doublon bloque l'application,
   comme un accès ouvert à une personne qui n'en avait aucun.

Le rapport ne contient ni e-mail ni contenu : des identifiants et des chiffres.
"""
import logging
from types import SimpleNamespace
from typing import Optional

from sqlalchemy import delete, exists, func, or_, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.bot import Bot
from src.models.cm import (
    T_FINAL,
    CmAccountStat,
    CmAsset,
    CmComment,
    CmDriveLink,
    CmErasedData,
    CmExportDay,
    CmGoogleIdentity,
    CmGroup,
    CmGroupAccount,
    CmGroupShare,
    CmKeywordRule,
    CmKeywordSend,
    CmMemberRole,
    CmMigratedTeam,
    CmPost,
    CmProfile,
    CmProposal,
    CmSource,
    CmTarget,
    CmTransfer,
    CmVideo,
    FacebookPage,
    InstagramAccount,
    ThreadsAccount,
)
from src.models.cm_assistant import CmAccountAiPermission, CmAiConsent
from src.models.cm_mobile import CmAccountRequest
from src.models.tiktok import TikTokAccount, TikTokPost
from src.models.user import Invitation, Membership, Organization, User
from src.models.youtube import YouTubeAccount, YouTubePost
from src.services import cm_access, platforms
from src.services.cm_access import LEVEL

logger = logging.getLogger(__name__)

# Tables rangées par équipe OU par personne (contrainte « l'un ou l'autre ») : leurs lignes d'équipe passent au
# propriétaire de l'équipe.
TENANT_MODELS = (*(a.model for a in platforms.ALL), TikTokPost, YouTubePost, CmPost, CmGroup, CmSource, CmProposal,
                 CmComment, CmKeywordRule, CmDriveLink)
# Tables qui désignent un compte par (plateforme, id) : rattachées au compte gardé quand un doublon est fusionné.
ACCOUNT_REFS = (CmTarget, CmVideo, CmAccountStat, CmExportDay, CmGroupAccount, CmComment, CmKeywordSend,
                CmAccountAiPermission, CmTransfer, CmAccountRequest)
# Publications de chapote.fr rattachées à leur compte par clé étrangère. Littéral gardé : tables des modules TikTok /
# YouTube de l'Espace client chapote.fr, hors registre des plateformes cm.
POST_FK = {"tiktok": (TikTokPost, "tiktok_account_id"), "youtube": (YouTubePost, "youtube_account_id")}
# Colonnes qui restent celles de la ligne gardée quand elle reprend la connexion de son double.
_KEEP_COLUMNS = {"id", "organization_id", "owner_user_id", "created_at"}
# Groupe des comptes rangés dans aucun groupe, pour un ancien membre qui voyait tous les comptes de l'équipe.
OTHERS_NAME = "Autres comptes"
# Tables propres à cm : une équipe n'est migrée d'office que si elle a une ligne dans l'une d'elles. Les comptes et les
# publications TikTok / YouTube peuvent venir du module de l'Espace client chapote.fr (mêmes tables, rien ne les
# distingue) : une équipe qui n'a qu'eux n'est migrée que si on la demande (`org_ids`). Littéral gardé : la
# distinction cm / Espace client chapote.fr n'est pas une propriété du registre des plateformes.
CM_ONLY_MODELS = (InstagramAccount, ThreadsAccount, FacebookPage, CmPost, CmGroup, CmSource, CmProposal, CmComment,
                  CmKeywordRule, CmDriveLink, CmErasedData, CmGoogleIdentity, CmMemberRole)
TEAM_COLUMNS = (CmTransfer.from_organization_id, CmAccountRequest.from_organization_id,
                CmAccountRequest.dest_organization_id)
# Attente maximale des verrous d'écriture (la production tourne pendant la migration) : au-delà, rien n'est fait.
LOCK_TIMEOUT = "15s"
# Conservation des fichiers d'un Drive, de la plus prudente à la moins prudente (fusion de deux liens identiques).
_RETENTION_ORDER = ("keep", "delete_after_days", "delete_after_publish")


def _key(platform: str, account_id: int) -> str:
    return f"{platform}:{account_id}"


def _no_touch(model) -> dict:
    """Une migration n'est pas une modification : `updated_at` garde sa valeur (des contrôles le lisent)."""
    t = getattr(model, "__table__", model)
    return {"updated_at": t.c.updated_at} if "updated_at" in t.c else {}


async def _run(db: AsyncSession, stmt):
    """Écriture en masse : les objets déjà chargés ne sont pas resynchronisés (tout est relu après, `expire_all`)."""
    return await db.execute(stmt, execution_options={"synchronize_session": False})


async def _ids(db: AsyncSession, stmt) -> list:
    return list((await db.execute(stmt)).scalars())


# --------------------------------------------------------------------------
# Accès d'une personne (comparaison avant / après)
# --------------------------------------------------------------------------

async def _access(db: AsyncSession, person, teams: tuple = ()) -> dict:
    """Comptes actifs que la personne voit, partout (son tiroir, les tiroirs partagés, les équipes qui ont encore des
    données cm), avec son rôle et son droit sur les mots-clés : {"tiktok:7": {"role": …, "keywords": …}}.
    `teams` : équipes migrées maintenant, lues aussi par leur ancien chemin quand cm ne les voit pas (équipe de
    l'Espace client chapote.fr demandée par `org_ids` : ses membres y voyaient ses comptes TikTok / YouTube)."""
    from src.routers.tiktok import _team_tenant
    out: dict = {}
    tenants = await cm_access._all_tenants(db, person)
    seen = {t.org_id for t in tenants if t.org_id}
    if teams:
        for oid in await _ids(db, select(Membership.organization_id).where(
                Membership.user_id == person.id, Membership.organization_id.in_(list(teams)))):
            if oid not in seen:
                tenants.append(await _team_tenant(db, person, oid))
    for t in tenants:
        for p, a in await cm_access._visible(db, t):
            role = cm_access.role_for(t, p, a)
            kw = bool(cm_access.can_keywords(t, p, a))
            cur = out.get(_key(p, a))
            if cur is None:
                out[_key(p, a)] = {"role": role, "keywords": kw}
            else:
                cur["role"] = cm_access._top(cur["role"], role)
                cur["keywords"] = cur["keywords"] or kw
    return out


def _compare(before: dict, after: dict, merged: dict) -> dict:
    """Pertes et gains d'accès d'une personne. Un compte fusionné avec son doublon est comparé sous l'identifiant de
    la ligne gardée (c'est la seule perte expliquée)."""
    mapped: dict = {}
    for k, v in before.items():
        k2 = merged.get(k, k)
        cur = mapped.get(k2)
        mapped[k2] = dict(v) if cur is None else {"role": cm_access._top(cur["role"], v["role"]),
                                                  "keywords": cur["keywords"] or v["keywords"]}
    rows, losses, gains = [], [], []
    for k in sorted(set(mapped) | set(after), key=lambda x: (x.split(":")[0], int(x.split(":")[1]))):
        b, a = mapped.get(k), after.get(k)
        row = {"compte": k, "avant": b["role"] if b else None, "apres": a["role"] if a else None,
               "mots_cles_avant": bool(b and b["keywords"]), "mots_cles_apres": bool(a and a["keywords"])}
        if k in merged.values() and any(merged.get(x) == k for x in before):
            row["doublon_fusionne"] = sorted(x for x in before if merged.get(x) == k)
        rows.append(row)
        lost = b is not None and (a is None or LEVEL.get(a["role"], 0) < LEVEL.get(b["role"], 0)
                                  or (b["keywords"] and not a["keywords"]))
        won = a is not None and (b is None or LEVEL.get(a["role"], 0) > LEVEL.get(b["role"], 0)
                                 or (a["keywords"] and not b["keywords"]))
        if lost:
            losses.append(row)
        elif won:
            gains.append(row)
    return {"comptes": rows, "pertes": losses, "gains": gains,
            "avant": len(mapped), "apres": len(after)}


# --------------------------------------------------------------------------
# Doublons chez le propriétaire
# --------------------------------------------------------------------------

def _match(platform: str, model, ext: Optional[str], username: Optional[str]):
    """Même compte de plateforme : même identifiant externe ; un Instagram « routine » (sans identifiant) par son
    pseudo, seulement face à une ligne sans identifiant elle non plus."""
    adapter = platforms.get(platform)
    if ext:
        return getattr(model, adapter.ext_key) == ext
    if adapter.match_by_username and username:          # Instagram
        return (func.lower(model.username) == username.lower()) & getattr(model, adapter.ext_key).is_(None)
    return None


async def _repoint(db: AsyncSession, model, platform: str, dup: int, keep: int) -> dict:
    """Lignes (plateforme, id) du doublon rattachées au compte gardé. Une ligne qui existe déjà pour le compte gardé
    (index unique : même jour de chiffres, même commentaire, même groupe…) garde celle du compte gardé ; celle du
    doublon est supprimée."""
    t = model.__table__
    conds = [t.c.platform == platform, t.c.account_id == dup]
    uniques = [[c.name for c in ix.columns if c.name not in ("platform", "account_id")]
               for ix in t.indexes if ix.unique and "account_id" in ix.columns]
    for cols in uniques:
        o = t.alias()
        conds.append(~exists().where(o.c.platform == platform, o.c.account_id == keep,
                                     *[o.c[c] == t.c[c] for c in cols]))
    moved = (await _run(db, update(t).where(*conds).values(account_id=keep, **_no_touch(t)))).rowcount or 0
    dropped = 0
    if uniques:
        dropped = (await _run(db, delete(t).where(t.c.platform == platform, t.c.account_id == dup))).rowcount or 0
    return {"rattachees": moved, "supprimees": dropped}


async def _copy_connection(db: AsyncSession, model, src_id: int, dst_id: int, skip: set) -> None:
    """La ligne gardée (déconnectée ou retirée) reprend l'état de son double actif."""
    t = model.__table__
    cols = [c for c in t.c if c.name not in _KEEP_COLUMNS | skip]
    row = (await db.execute(select(*cols).where(t.c.id == src_id))).one()
    await _run(db, update(t).where(t.c.id == dst_id).values(**{c.name: v for c, v in zip(cols, row)}))


async def _merge_accounts(db: AsyncSession, org_id: int, owner_id: int, merged: dict, rep: list) -> None:
    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        ext_col = getattr(model, adapter.ext_key)
        user_col = model.username if adapter.match_by_username else None
        cols = [model.id, ext_col, model.revoked_at] + ([user_col] if user_col is not None else [])
        for row in (await db.execute(select(*cols).where(model.organization_id == org_id).order_by(model.id))).all():
            keep, ext, keep_rev = row[0], row[1], row[2]
            cond = _match(platform, model, ext, row[3] if user_col is not None else None)
            if cond is None:
                continue
            dups = (await db.execute(select(model.id, model.revoked_at).where(
                model.owner_user_id == owner_id, model.organization_id.is_(None), cond).order_by(model.id))).all()
            for dup, dup_rev in dups:
                item = {"plateforme": platform, "gardee": keep, "supprimee": dup,
                        "gardee_deconnectee": keep_rev is not None, "doublon_deconnecte": dup_rev is not None}
                if keep_rev is not None and dup_rev is None:
                    await _copy_connection(db, model, dup, keep, {adapter.ext_key})
                    keep_rev = None
                    item["connexion_reprise"] = True
                refs = {}
                for ref in ACCOUNT_REFS:
                    n = await _repoint(db, ref, platform, dup, keep)
                    if n["rattachees"] or n["supprimees"]:
                        refs[ref.__tablename__] = n
                if platform in POST_FK:
                    pm, col = POST_FK[platform]
                    n = (await _run(db, update(pm).where(getattr(pm, col) == dup)
                                          .values({col: keep, **_no_touch(pm)}))).rowcount or 0
                    if n:
                        refs[pm.__tablename__] = {"rattachees": n, "supprimees": 0}
                item["references"] = refs
                await _run(db, delete(model).where(model.id == dup))
                merged[_key(platform, dup)] = _key(platform, keep)
                rep.append(item)


async def _merge_sources(db: AsyncSession, org_id: int, owner_id: int, rep: list) -> None:
    """Même dossier relié deux fois (équipe et tiroir du propriétaire) : vidéos, propositions et Drive rattachés au
    dossier de l'équipe."""
    for keep, folder, keep_rev in (await db.execute(select(CmSource.id, CmSource.folder_id, CmSource.revoked_at)
                                                    .where(CmSource.organization_id == org_id).order_by(CmSource.id))).all():
        dups = (await db.execute(select(CmSource.id, CmSource.revoked_at).where(
            CmSource.owner_user_id == owner_id, CmSource.organization_id.is_(None), CmSource.folder_id == folder)
            .order_by(CmSource.id))).all()
        for dup, dup_rev in dups:
            item = {"gardee": keep, "supprimee": dup, "gardee_retiree": keep_rev is not None,
                    "doublon_retire": dup_rev is not None}
            k_asset = CmAsset.__table__.alias()
            pairs = (await db.execute(select(CmAsset.id, k_asset.c.id).join(k_asset, k_asset.c.file_id == CmAsset.file_id)
                                      .where(CmAsset.source_id == dup, k_asset.c.source_id == keep))).all()
            dropped = 0
            for d_asset, k_id in pairs:
                await _run(db, update(CmPost).where(CmPost.asset_id == d_asset).values(asset_id=k_id, **_no_touch(CmPost)))
                if (await db.execute(select(CmProposal.id).where(CmProposal.asset_id == k_id))).first():
                    dropped += (await _run(db, delete(CmProposal).where(CmProposal.asset_id == d_asset))).rowcount or 0
                else:
                    await _run(db, update(CmProposal).where(CmProposal.asset_id == d_asset)
                                     .values(asset_id=k_id, source_id=keep, **_no_touch(CmProposal)))
                await _run(db, delete(CmAsset).where(CmAsset.id == d_asset))
            item["videos_en_double"] = len(pairs)
            item["propositions_en_double"] = dropped
            item["videos_rattachees"] = (await _run(db, update(CmAsset).where(CmAsset.source_id == dup)
                                                          .values(source_id=keep, **_no_touch(CmAsset)))).rowcount or 0
            await _run(db, update(CmProposal).where(CmProposal.source_id == dup).values(source_id=keep, **_no_touch(CmProposal)))
            await _run(db, update(CmDriveLink).where(CmDriveLink.source_id == dup).values(source_id=keep, **_no_touch(CmDriveLink)))
            if keep_rev is not None and dup_rev is None:
                # Le double était dans la bibliothèque : le dossier gardé y revient (index « un dossier actif »).
                t = CmSource.__table__
                cols = [c for c in t.c if c.name not in _KEEP_COLUMNS | {"folder_id"}]
                row = (await db.execute(select(*cols).where(t.c.id == dup))).one()
                await _run(db, delete(CmSource).where(CmSource.id == dup))
                await _run(db, update(t).where(t.c.id == keep).values(**{c.name: v for c, v in zip(cols, row)}))
                keep_rev = None
                item["remis_dans_la_bibliotheque"] = True
            else:
                await _run(db, delete(CmSource).where(CmSource.id == dup))
            rep.append(item)


def _union_assign(a: Optional[dict], b: Optional[dict]) -> Optional[dict]:
    """Attribution de deux liens réunis : null (tous les comptes) l'emporte ; sinon les comptes et groupes des deux."""
    if not a or not b:
        return None
    accounts = []
    for x in (a.get("accounts") or []) + (b.get("accounts") or []):
        if x not in accounts:
            accounts.append(x)
    groups = sorted({int(g) for g in (a.get("groups") or []) + (b.get("groups") or [])})
    return {"accounts": accounts, "groups": groups}


def _merged_settings(keep: dict, dup: dict) -> dict:
    """Réglages du lien gardé après la fusion de son double : la conservation la plus prudente (garder plutôt que
    supprimer ; le plus grand nombre de jours), le plus grand quota (aucun s'il n'y en a pas d'un côté), les comptes
    attribués aux deux, le nom du lien gardé (sinon celui du double)."""
    rk, rd = keep["retention"] or "keep", dup["retention"] or "keep"
    retention = min(rk, rd, key=lambda r: _RETENTION_ORDER.index(r) if r in _RETENTION_ORDER else 0)
    days = None
    if retention == "delete_after_days":
        days = max([d for r, d in ((rk, keep["delete_after_days"]), (rd, dup["delete_after_days"]))
                    if r == "delete_after_days" and d] or [None], key=lambda d: d or 0)
    quota = None if keep["quota_gb"] is None or dup["quota_gb"] is None else max(keep["quota_gb"], dup["quota_gb"])
    return {"retention": retention, "delete_after_days": days, "quota_gb": quota,
            "assign": _union_assign(keep["assign"], dup["assign"]), "name": keep["name"] or dup["name"]}


_LINK_SETTINGS = ("retention", "delete_after_days", "quota_gb", "assign", "name")


async def _merge_links(db: AsyncSession, org_id: int, owner_id: int, rep: list, warnings: list) -> None:
    """Même Drive relié deux fois (même compte Google et même dossier d'archives) : les publications archivées
    pointent vers le lien de l'équipe, qui reprend les réglages les plus prudents des deux (un écart est signalé)."""
    for keep, email, root, keep_rev in (await db.execute(
            select(CmDriveLink.id, CmDriveLink.email, CmDriveLink.root_folder_id, CmDriveLink.revoked_at)
            .where(CmDriveLink.organization_id == org_id)
            # Un lien connecté d'abord : il absorbe le double du tiroir (un ancien lien déconnecté vers le même Drive
            # le prendrait sinon, et deux Drive connectés pointeraient alors sur le même dossier).
            .order_by(CmDriveLink.revoked_at.is_not(None), CmDriveLink.id))).all():
        if not email or not root:
            continue
        dups = (await db.execute(select(CmDriveLink.id, CmDriveLink.revoked_at, CmDriveLink.source_id).where(
            CmDriveLink.owner_user_id == owner_id, CmDriveLink.organization_id.is_(None),
            func.lower(CmDriveLink.email) == email.lower(), CmDriveLink.root_folder_id == root)
            .order_by(CmDriveLink.id))).all()
        for dup, dup_rev, dup_src in dups:
            item = {"gardee": keep, "supprimee": dup, "gardee_deconnectee": keep_rev is not None,
                    "doublon_deconnecte": dup_rev is not None}
            n = 0
            for pid, archive in (await db.execute(select(CmPost.id, CmPost.archive).where(
                    CmPost.archive["link_id"].as_integer() == dup))).all():
                await _run(db, update(CmPost).where(CmPost.id == pid)
                                 .values(archive={**(archive or {}), "link_id": keep}, **_no_touch(CmPost)))
                n += 1
            item["publications_rattachees"] = n
            vals = {}
            if keep_rev is not None and dup_rev is None:
                row = (await db.execute(select(CmDriveLink.refresh_token_enc, CmDriveLink.error,
                                               CmDriveLink.connected_by_user_id).where(CmDriveLink.id == dup))).one()
                vals.update(refresh_token_enc=row[0], error=row[1], connected_by_user_id=row[2], revoked_at=None)
                keep_rev = None
                item["connexion_reprise"] = True
            if dup_src is not None and (await db.execute(select(CmDriveLink.source_id).where(CmDriveLink.id == keep))).scalar() is None:
                vals["source_id"] = dup_src
            cols = [getattr(CmDriveLink, c) for c in _LINK_SETTINGS]
            k_set = dict(zip(_LINK_SETTINGS, (await db.execute(select(*cols).where(CmDriveLink.id == keep))).one()))
            d_set = dict(zip(_LINK_SETTINGS, (await db.execute(select(*cols).where(CmDriveLink.id == dup))).one()))
            merged_set = _merged_settings(k_set, d_set)
            diff = {c: {"gardee": k_set[c], "doublon": d_set[c], "retenu": merged_set[c]}
                    for c in _LINK_SETTINGS if c != "name" and k_set[c] != d_set[c]}
            if diff:
                # Les publications du double suivent désormais ces réglages (conservation, attribution) : signalé.
                item["reglages_differents"] = diff
                warnings.append({"controle": "drive_en_double_aux_reglages_differents", "lien": keep, "double": dup,
                                 "reglages": sorted(diff)})
                vals.update({c: merged_set[c] for c in diff})
            if not k_set["name"] and d_set["name"]:
                vals["name"] = d_set["name"]
            if vals:
                await _run(db, update(CmDriveLink).where(CmDriveLink.id == keep).values(**vals, **_no_touch(CmDriveLink)))
            await _run(db, delete(CmDriveLink).where(CmDriveLink.id == dup))
            rep.append(item)


def _rekey(value, merged_pairs: dict):
    """Clés « plateforme:id » (listes, clés de dictionnaire, paires [plateforme, id]) du doublon → compte gardé."""
    if isinstance(value, str):
        return merged_pairs.get(value, value)
    if isinstance(value, dict):
        return {_rekey(k, merged_pairs) if isinstance(k, str) else k: _rekey(v, merged_pairs) for k, v in value.items()}
    if isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int):
            k = merged_pairs.get(_key(value[0], value[1]))
            if k is not None:
                p, _, a = k.partition(":")
                return [p, int(a)]
            return value
        out = []
        for x in value:
            y = _rekey(x, merged_pairs)
            if y not in out or not isinstance(y, str):
                out.append(y)
        return out
    return value


# Colonnes JSON qui citent des comptes par « plateforme:id » (ou [plateforme, id]).
_JSON_KEYS = ((CmKeywordRule, ("accounts",)), (CmProposal, ("accounts", "options")), (CmDriveLink, ("assign",)),
              (CmProfile, ("notif_accounts",)), (CmAiConsent, ("excluded_accounts",)), (CmMemberRole, ("account_keys",)),
              (CmSource, ("recipe",)))       # recette des brouillons automatiques : {"account": {"map": {…: ["tiktok:12"]}}}


def _transitive(merged: dict) -> dict:
    """Doublons fusionnés en chaîne (tiroir → équipe A → équipe B du même propriétaire) : chaque compte supprimé mène
    au compte finalement gardé, jamais à un compte supprimé entre-temps."""
    out = {}
    for k, v in merged.items():
        seen = {k}
        while v in merged and v not in seen:
            seen.add(v)
            v = merged[v]
        out[k] = v
    return out


async def _rekey_json(db: AsyncSession, merged: dict) -> dict:
    if not merged:
        return {}
    counts = {}
    for model, cols in _JSON_KEYS:
        pk = list(model.__table__.primary_key.columns)[0]
        for col in cols:
            c = getattr(model, col)
            for rid, val in (await db.execute(select(pk, c).where(c.is_not(None)))).all():
                new = _rekey(val, merged)
                if new != val:
                    await _run(db, update(model).where(pk == rid).values({col: new, **_no_touch(model)}))
                    counts[f"{model.__tablename__}.{col}"] = counts.get(f"{model.__tablename__}.{col}", 0) + 1
    return counts


# --------------------------------------------------------------------------
# Déplacement des lignes de l'équipe
# --------------------------------------------------------------------------

async def _move(db: AsyncSession, org_id: int, owner_id: int, moved: dict, rows: dict) -> None:
    for model in TENANT_MODELS:
        ids = await _ids(db, select(model.id).where(model.organization_id == org_id).order_by(model.id))
        if not ids:
            continue
        await _run(db, update(model).where(model.organization_id == org_id)
                         .values(organization_id=None, owner_user_id=owner_id, **_no_touch(model)))
        moved[model.__tablename__] = len(ids)
        rows[model.__tablename__] = ids
    ids = await _ids(db, select(CmErasedData.id).where(CmErasedData.organization_id == org_id))
    if ids:
        await _run(db, update(CmErasedData).where(CmErasedData.organization_id == org_id).values(
            organization_id=None, owner_user_id=func.coalesce(CmErasedData.owner_user_id, owner_id)))
        moved["cm_erased_data"], rows["cm_erased_data"] = len(ids), ids
    ids = await _ids(db, select(CmGoogleIdentity.id).where(CmGoogleIdentity.organization_id == org_id))
    if ids:
        await _run(db, update(CmGoogleIdentity).where(CmGoogleIdentity.organization_id == org_id)
                         .values(organization_id=None, **_no_touch(CmGoogleIdentity)))
        moved["cm_google_identities"], rows["cm_google_identities"] = len(ids), ids
    ids = await _ids(db, select(CmTransfer.id).where(CmTransfer.from_organization_id == org_id))
    if ids:
        await _run(db, update(CmTransfer).where(CmTransfer.from_organization_id == org_id).values(
            from_organization_id=None, from_user_id=func.coalesce(CmTransfer.from_user_id, owner_id)))
        moved["cm_transfers"], rows["cm_transfers"] = len(ids), ids
    ids = await _ids(db, select(CmAccountRequest.id).where(or_(CmAccountRequest.from_organization_id == org_id,
                                                               CmAccountRequest.dest_organization_id == org_id)))
    if ids:
        await _run(db, update(CmAccountRequest).where(CmAccountRequest.from_organization_id == org_id).values(
            from_organization_id=None, from_user_id=func.coalesce(CmAccountRequest.from_user_id, owner_id)))
        # Arrivée d'un compte repris : toujours le tiroir de la personne qui le reprend.
        await _run(db, update(CmAccountRequest).where(CmAccountRequest.dest_organization_id == org_id)
                         .values(dest_organization_id=None))
        moved["cm_account_requests"], rows["cm_account_requests"] = len(ids), ids


async def _pin_archives(db: AsyncSession, org_id: Optional[int], owner_id: Optional[int]) -> list:
    """Publications archivées avant les stockages multiples (sans `archive.link_id`) : elles sont comptées dans le
    PREMIER stockage de leur espace (cm_storage._link_cond), et leur ménage passe par lui. La migration réunit deux
    espaces et change cet ordre : chacune est d'abord rattachée au premier stockage de son espace d'origine (le même
    calcul qu'avant), sinon elle changerait de Drive sans qu'aucune ligne ne bouge. Rend [(publication, lien)]."""
    from src.services import cm_archive
    links = await cm_archive.links_of(db, org_id, owner_id)
    if not links:
        return []
    first = links[0].id
    out = []
    for pid, archive in (await db.execute(select(CmPost.id, CmPost.archive).where(
            cm_archive._tenant_cond(CmPost, org_id, owner_id), CmPost.archive.is_not(None))
            .order_by(CmPost.id))).all():
        a = archive or {}
        if not isinstance(a, dict) or a.get("link_id") or not any(a.get(k) for k in ("video_id", "cover_id", "caption_id")):
            continue
        await _run(db, update(CmPost).where(CmPost.id == pid).values(archive={**a, "link_id": first}, **_no_touch(CmPost)))
        out.append({"publication": pid, "lien": first})
    return out


async def _order_links(db: AsyncSession, owner_id: int, team_links: list) -> Optional[list]:
    """Drive de l'équipe d'abord, puis ceux qui étaient déjà dans le tiroir : l'archivage garde le même Drive."""
    links = (await db.execute(select(CmDriveLink.id, CmDriveLink.position).where(
        CmDriveLink.owner_user_id == owner_id, CmDriveLink.organization_id.is_(None))
        .order_by(CmDriveLink.position, CmDriveLink.id))).all()
    team = set(team_links)
    ordered = [i for i, _ in links if i in team] + [i for i, _ in links if i not in team]
    if not team or len(ordered) == len(team):
        return None
    old = dict(links)
    out = []
    for pos, lid in enumerate(ordered):
        if old[lid] != pos:
            await _run(db, update(CmDriveLink).where(CmDriveLink.id == lid).values(position=pos, **_no_touch(CmDriveLink)))
        out.append({"lien": lid, "avant": old[lid], "apres": pos})
    return out


# --------------------------------------------------------------------------
# Membres → partages de groupes
# --------------------------------------------------------------------------

async def _merge_share(db: AsyncSession, group_id: int, email: str, user_id: Optional[int], role: str, keywords: bool,
                       status: str, invited_by: int, *, keywords_if_editor: bool = False) -> Optional[dict]:
    """Partage de ce groupe avec cette personne : créé, ou accepté / élevé s'il existe déjà (rôle le plus haut,
    mots-clés en OU). Une invitation (status « pending ») ne touche jamais à un partage existant."""
    row = (await db.execute(select(CmGroupShare.id, CmGroupShare.role, CmGroupShare.keywords, CmGroupShare.status,
                                   CmGroupShare.user_id)
                            .where(CmGroupShare.group_id == group_id, func.lower(CmGroupShare.email) == email))).first()
    accepted = status == "accepted"
    if row is None:
        kw = bool(keywords or (keywords_if_editor and role == "editor")) and role == "editor"
        db.add(CmGroupShare(group_id=group_id, email=email, user_id=user_id if accepted else None, role=role,
                            keywords=kw, status=status, invited_by_user_id=invited_by,
                            responded_at=utcnow() if accepted else None))
        await db.flush()
        return {"groupe": group_id, "personne": user_id, "role": role, "mots_cles": kw or role == "admin",
                "statut": status, "action": "cree"}
    sid, old_role, old_kw, old_status, old_uid = row
    if not accepted:
        return None
    new_role = cm_access._top(old_role, role) if old_status == "accepted" else role
    if new_role == "editor":
        new_kw = bool((old_status == "accepted" and old_kw) or keywords or keywords_if_editor)
    else:
        new_kw = bool(old_kw) if old_status == "accepted" else False     # Admin : toujours ; Lecture seule : jamais
    new_uid = old_uid or user_id
    if (old_status, old_role, bool(old_kw), old_uid) == ("accepted", new_role, new_kw, new_uid):
        return None
    await _run(db, update(CmGroupShare).where(CmGroupShare.id == sid).values(
        status="accepted", role=new_role, keywords=new_kw, user_id=new_uid,
        responded_at=func.coalesce(CmGroupShare.responded_at, utcnow())))
    return {"groupe": group_id, "personne": new_uid, "role": new_role, "mots_cles": new_kw or new_role == "admin",
            "statut": "accepted", "action": "accepte" if old_status != "accepted" else "eleve",
            "avant": {"role": old_role, "statut": old_status}}


async def _new_group(db: AsyncSession, owner_id: int, name: str) -> int:
    from src.routers.cm import GROUP_COLORS
    count = (await db.execute(select(func.count()).select_from(CmGroup).where(CmGroup.owner_user_id == owner_id))).scalar() or 0
    g = CmGroup(owner_user_id=owner_id, name=name[:60], color=GROUP_COLORS[count % len(GROUP_COLORS)])
    db.add(g)
    await db.flush()
    return g.id


async def _fill_group(db: AsyncSession, group_id: int, keys) -> int:
    have = await cm_access._group_accounts(db, group_id)
    new = [k for k in dict.fromkeys(keys) if k not in have]
    for p, a in new:
        db.add(CmGroupAccount(group_id=group_id, platform=p, account_id=a))
    await db.flush()
    return len(new)


async def _convert_members(db: AsyncSession, org_id: int, owner_id: int, team_groups: list, team_accounts: set,
                           out: dict) -> None:
    from src.services.cm_share import IMPLICIT_NAME
    owner_email = ((await db.execute(select(User.email).where(User.id == owner_id))).scalar() or "").lower()
    members = (await db.execute(select(Membership.user_id, Membership.role, User.email)
                                .join(User, User.id == Membership.user_id)
                                .where(Membership.organization_id == org_id, Membership.user_id != owner_id)
                                .order_by(Membership.user_id))).all()
    roles = {(e or "").lower(): (r, g, k) for e, r, g, k in (await db.execute(
        select(CmMemberRole.email, CmMemberRole.role, CmMemberRole.group_ids, CmMemberRole.account_keys)
        .where(CmMemberRole.organization_id == org_id).order_by(CmMemberRole.id))).all()}
    grouped = {(p, a) for p, a in (await db.execute(select(CmGroupAccount.platform, CmGroupAccount.account_id)
                                                    .where(CmGroupAccount.group_id.in_(team_groups or [-1])))).all()}
    # Invitations à l'équipe encore en attente (chapote.fr) : seule une ligne cm qui en a une est une invitation.
    invites = {(e or "").lower(): r for e, r in (await db.execute(
        select(Invitation.email, Invitation.role).where(Invitation.organization_id == org_id))).all()}
    shares, groups_created = out["partages"], out["groupes_crees"]
    others: dict = {}

    # Partages acceptés d'un groupe de l'équipe par une personne qui n'en est plus membre (retirée ou partie depuis
    # chapote.fr, qui n'efface pas ses partages) : ils ne donnaient aucun accès (l'ancien chemin exige l'adhésion) ;
    # dans le tiroir du propriétaire, ils en redonneraient un. Supprimés (avant la conversion des membres).
    member_ids = {uid for uid, _, _ in members} | {owner_id}
    member_emails = {(e or "").lower() for _, _, e in members} | {owner_email}
    orphans = (await db.execute(select(CmGroupShare.id, CmGroupShare.group_id, CmGroupShare.user_id, CmGroupShare.email)
                                .where(CmGroupShare.group_id.in_(team_groups or [-1]), CmGroupShare.status == "accepted")
                                .order_by(CmGroupShare.id))).all()
    gone = [(sid, gid, uid) for sid, gid, uid, e in orphans
            if not (uid in member_ids if uid is not None else (e or "").lower() in member_emails)]
    if gone:
        await _run(db, delete(CmGroupShare).where(CmGroupShare.id.in_([sid for sid, _, _ in gone])))
        out["partages_sans_adhesion_retires"] = [{"groupe": gid, "personne": uid} for _, gid, uid in gone]

    async def others_group() -> Optional[int]:
        """Comptes de l'équipe rangés dans aucun groupe : un groupe visible les réunit (créé une fois)."""
        if "id" not in others:
            loose = sorted(team_accounts - grouped)
            others["id"] = None
            if loose:
                gid = await _new_group(db, owner_id, OTHERS_NAME)
                await _fill_group(db, gid, loose)
                others["id"] = gid
                groups_created.append({"groupe": gid, "nature": "autres_comptes", "comptes": len(loose)})
        return others["id"]

    async def implicit(email: str, keys: set) -> int:
        names = [tpl.format(email)[:60] for tpl in IMPLICIT_NAME.values()]
        gid = (await db.execute(select(CmGroup.id).join(CmGroupShare, CmGroupShare.group_id == CmGroup.id).where(
            CmGroup.id.in_(team_groups or [-1]), CmGroup.name.in_(names), func.lower(CmGroupShare.email) == email)
            .order_by(CmGroup.id).limit(1))).scalar()
        created = gid is None
        if created:
            gid = await _new_group(db, owner_id, IMPLICIT_NAME["fr"].format(email))
        n = await _fill_group(db, gid, sorted(keys))
        groups_created.append({"groupe": gid, "nature": "acces_compte_par_compte", "comptes_ajoutes": n,
                               "existait": not created})
        return gid

    async def convert(uid: Optional[int], email: str, m_role: Optional[str], row, status: str, person: dict) -> None:
        if m_role == "admin" or row is None or (row[1] is None and row[2] is None):
            base = "admin" if m_role == "admin" else (row[0] if row is not None and row[0] in LEVEL else "editor")
            person["acces_avant"] = "tous les comptes"
            person["role_avant"] = base
            targets = list(team_groups)
            og = await others_group()
            if og is not None:
                targets.append(og)
            for gid in targets:
                s = await _merge_share(db, gid, email, uid, base, False, status, owner_id, keywords_if_editor=True)
                if s:
                    shares.append(s)
            return
        legacy_role = cm_access._cap(row[0] if row[0] in LEVEL else "editor")
        person["acces_avant"] = "limite"
        person["role_avant"] = legacy_role
        valid = [int(g) for g in (row[1] or []) if str(g).lstrip("-").isdigit() and int(g) in team_groups]
        accepted = set(await _ids(db, select(CmGroupShare.group_id).where(
            CmGroupShare.group_id.in_(valid or [-1]), func.lower(CmGroupShare.email) == email,
            CmGroupShare.status == "accepted")))
        for gid in valid:
            if gid in accepted:
                continue                    # déjà partagé (et accepté) : son rôle s'applique déjà
            s = await _merge_share(db, gid, email, uid, legacy_role, False, status, owner_id)
            if s:
                shares.append(s)
        keys = set()
        for k in row[2] or []:
            p, _, a = str(k).partition(":")
            if p in platforms.NAMES and a.isdigit() and (p, int(a)) in team_accounts:
                keys.add((p, int(a)))
        if keys:
            gid = await implicit(email, keys)
            s = await _merge_share(db, gid, email, uid, legacy_role, False, status, owner_id)
            if s:
                shares.append(s)

    for uid, m_role, email in members:
        email = (email or "").lower()
        if not email:
            continue
        row = roles.pop(email, None)
        person = {"personne": uid, "adhesion": m_role}
        await convert(uid, email, m_role, row, "accepted", person)
        out["membres"].append(person)
    # Invitations à l'équipe pas encore acceptées (rôle cm sans adhésion, et invitation chapote.fr en attente) :
    # invitations aux mêmes groupes. Une ligne cm sans adhésion NI invitation reste d'une personne retirée de l'équipe
    # (chapote.fr ne l'efface pas) : rien n'est créé, sinon elle retrouverait l'accès qu'on lui a retiré.
    orphan_rows = []
    for email, row in roles.items():
        if not email or email == owner_email:
            continue
        if email not in invites:
            orphan_rows.append(row[0])
            continue
        person = {"personne": None, "adhesion": None, "invitation": True}
        await convert(None, email, "admin" if invites[email] == "admin" else None, row, "pending", person)
        out["membres"].append(person)
    if orphan_rows:
        out["roles_cm_sans_adhesion_ni_invitation"] = {"nombre": len(orphan_rows), "roles": sorted(orphan_rows)}
    # Partage d'un groupe avec son propriétaire : sans objet.
    gone = (await _run(db, delete(CmGroupShare).where(
        CmGroupShare.group_id.in_(team_groups or [-1]), func.lower(CmGroupShare.email) == owner_email))).rowcount or 0
    if gone:
        out["partages_au_proprietaire_retires"] = gone


# --------------------------------------------------------------------------
# Migration
# --------------------------------------------------------------------------

async def _teams_with(db: AsyncSession, models, columns=()) -> set:
    ids: set = set()
    for model in models:
        ids |= set(await _ids(db, select(model.organization_id).where(model.organization_id.is_not(None)).distinct()))
    for col in columns:
        ids |= set(await _ids(db, select(col).where(col.is_not(None)).distinct()))
    return ids


async def teams_with_rows(db: AsyncSession) -> set:
    """Équipes qui ont encore une ligne dans une table à tenant (comptes et publications TikTok / YouTube compris),
    des données masquées, des adresses Google, des transferts ou des demandes de reprise."""
    return await _teams_with(db, TENANT_MODELS + (CmErasedData, CmGoogleIdentity), TEAM_COLUMNS)


async def teams_with_cm_data(db: AsyncSession) -> set:
    """Équipes qui ont une ligne propre à cm (pas seulement des comptes ou publications TikTok / YouTube, qui peuvent
    être ceux de l'Espace client chapote.fr)."""
    return await _teams_with(db, CM_ONLY_MODELS, TEAM_COLUMNS)


async def _migrated(db: AsyncSession) -> set:
    return set(await _ids(db, select(CmMigratedTeam.organization_id)))


async def teams_to_migrate(db: AsyncSession, org_ids: Optional[list[int]]) -> tuple[list[int], list[int]]:
    """(équipes à migrer, équipes laissées de côté). D'office : celles qui ont des données propres à cm (pas encore
    migrées), et une équipe déjà migrée où une ligne a réapparu. Avec `org_ids` : parmi ces équipes, ou celles qui
    n'ont que des comptes ou publications TikTok / YouTube, seulement celles demandées."""
    rows, migrated = await teams_with_rows(db), await _migrated(db)
    picked = (await teams_with_cm_data(db) - migrated) | (rows & migrated)
    if org_ids is not None:
        return sorted((picked | rows) & set(org_ids)), []
    return sorted(picked), sorted(rows - picked)


async def _chapote_rows(db: AsyncSession, org_id: int) -> dict:
    """Comptes et publications TikTok / YouTube de l'équipe (module de l'Espace client chapote.fr compris)."""
    out = {}
    # Littéral gardé : comptes et publications des modules TikTok / YouTube de l'Espace client chapote.fr.
    for model in (TikTokAccount, YouTubeAccount, TikTokPost, YouTubePost):
        n = (await db.execute(select(func.count()).select_from(model).where(model.organization_id == org_id))).scalar() or 0
        if n:
            out[model.__tablename__] = n
    return out


def _locked_tables() -> list[str]:
    models = {*TENANT_MODELS, *ACCOUNT_REFS, CmTarget, CmGroupAccount, CmGroupShare, CmMemberRole, CmAsset,
              CmErasedData, CmGoogleIdentity, CmTransfer, CmAccountRequest, CmProfile, CmAiConsent, CmMigratedTeam,
              Membership}
    return sorted({m.__tablename__ for m in models})


async def _lock(db: AsyncSession) -> Optional[str]:
    """Verrou d'écriture sur toutes les tables touchées, jusqu'à la fin de la transaction (les lectures continuent) :
    la production tourne pendant la migration, et une ligne écrite entre deux étapes resterait dans l'équipe (ou
    fausserait les comptes de lignes). Rend None, ou la raison d'un échec : tables occupées plus de LOCK_TIMEOUT."""
    try:
        await db.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
        await db.execute(text(f"LOCK TABLE {', '.join(_locked_tables())} IN SHARE ROW EXCLUSIVE MODE"))
    except DBAPIError as e:
        await db.rollback()
        return type(getattr(e, "orig", None) or e).__name__
    return None


async def _totals(db: AsyncSession) -> dict:
    out = {}
    for model in (*(a.model for a in platforms.ALL), CmPost, CmTarget, TikTokPost, YouTubePost, CmGroup, CmGroupAccount, CmSource,
                  CmAsset, CmDriveLink, CmKeywordRule, CmProposal, CmComment):
        out[model.__tablename__] = (await db.execute(select(func.count()).select_from(model))).scalar() or 0
    return out


async def _people(db: AsyncSession, org_id: int, owner_id: int) -> set:
    """Personnes concernées par une équipe : son propriétaire, ses membres, et les personnes à qui un de ses groupes
    est partagé (par identifiant ou par adresse)."""
    out = {owner_id} | set(await _ids(db, select(Membership.user_id).where(Membership.organization_id == org_id)))
    groups = select(CmGroup.id).where(CmGroup.organization_id == org_id)
    out |= set(await _ids(db, select(CmGroupShare.user_id).where(CmGroupShare.group_id.in_(groups),
                                                                  CmGroupShare.user_id.is_not(None))))
    emails = select(func.lower(CmGroupShare.email)).where(CmGroupShare.group_id.in_(groups))
    out |= set(await _ids(db, select(User.id).where(func.lower(User.email).in_(emails))))
    roles = select(CmMemberRole.email).where(CmMemberRole.organization_id == org_id)
    out |= set(await _ids(db, select(User.id).where(func.lower(User.email).in_(roles))))
    return out


async def _checks(db: AsyncSession, orgs: list, owners: set, before: dict, after: dict, removed: dict) -> tuple[list, list]:
    """Contrôles après migration : (bloquants, à vérifier)."""
    blocking, warnings = [], []
    for model in TENANT_MODELS + (CmErasedData, CmGoogleIdentity):
        n = (await db.execute(select(func.count()).select_from(model).where(model.organization_id.in_(orgs or [-1])))).scalar()
        if n:
            blocking.append({"controle": "lignes_restees_dans_l_equipe", "table": model.__tablename__, "nombre": n})
    for col in (CmTransfer.from_organization_id, CmAccountRequest.from_organization_id,
                CmAccountRequest.dest_organization_id):
        n = (await db.execute(select(func.count()).where(col.in_(orgs or [-1])))).scalar()
        if n:
            blocking.append({"controle": "lignes_restees_dans_l_equipe", "table": str(col), "nombre": n})
    for table, n in before.items():
        expected = n - removed.get(table, 0)
        if after.get(table) != expected:
            blocking.append({"controle": "nombre_de_lignes", "table": table, "avant": n, "attendu": expected,
                             "apres": after.get(table)})
    # Un groupe ne contient que des comptes de son propriétaire.
    for adapter in platforms.ALL:
        platform, model = adapter.name, adapter.model
        bad = (await db.execute(select(CmGroupAccount.group_id, CmGroupAccount.account_id)
                                .join(CmGroup, CmGroup.id == CmGroupAccount.group_id)
                                .join(model, model.id == CmGroupAccount.account_id)
                                .where(CmGroupAccount.platform == platform, CmGroup.owner_user_id.in_(owners or [-1]),
                                       or_(model.owner_user_id.is_(None), model.owner_user_id != CmGroup.owner_user_id)))).all()
        for gid, aid in bad:
            warnings.append({"controle": "compte_d_une_autre_personne_dans_un_groupe", "groupe": gid,
                             "compte": _key(platform, aid)})
        # Une cible à venir vise un compte du même tiroir que sa publication.
        bad = (await db.execute(select(CmTarget.id, CmTarget.post_id).join(CmPost, CmPost.id == CmTarget.post_id)
                                .join(model, model.id == CmTarget.account_id)
                                .where(CmTarget.platform == platform, CmTarget.status.not_in(T_FINAL),
                                       CmPost.owner_user_id.in_(owners or [-1]),
                                       or_(model.owner_user_id.is_(None), model.owner_user_id != CmPost.owner_user_id)))).all()
        for tid, pid in bad:
            warnings.append({"controle": "cible_a_venir_hors_du_tiroir_de_sa_publication", "cible": tid, "publication": pid,
                             "plateforme": platform})
    from src.routers.cm import MAX_GROUPS
    for owner in sorted(owners):
        n = (await db.execute(select(func.count()).select_from(CmGroup).where(CmGroup.owner_user_id == owner))).scalar() or 0
        if n > MAX_GROUPS:
            warnings.append({"controle": "plus_de_groupes_que_la_limite", "personne": owner, "groupes": n,
                             "limite": MAX_GROUPS})
    return blocking, warnings


async def migrate(db: AsyncSession, *, dry_run: bool = True, org_ids: Optional[list[int]] = None) -> dict:
    """Migre les équipes qui ont des données cm (voir teams_to_migrate ; `org_ids` limite aux équipes données).
    Simulation : tout est fait puis annulé. Application : validée seulement sans contrôle bloquant ni perte d'accès
    inexpliquée (sinon annulée, `applique` faux). Rend le rapport."""
    report: dict = {"simulation": dry_run, "applique": False, "equipes": [], "acces": [], "bloquants": [],
                    "a_verifier": [], "changements_voulus": []}
    busy = await _lock(db)
    if busy is not None:
        report["applicable"] = False
        report["bloquants"].append({"controle": "tables_occupees", "raison": busy, "attente_max": LOCK_TIMEOUT,
                                    "effet": "des écritures en cours n'ont pas fini à temps : rien n'a été fait, relancez"})
        return report
    teams, ignored = await teams_to_migrate(db, org_ids)
    for oid in ignored:
        report["a_verifier"].append({"equipe": oid, "controle": "equipe_chapote_sans_donnees_cm",
                                     "lignes": await _chapote_rows(db, oid),
                                     "effet": "seulement des comptes ou publications TikTok / YouTube (Espace client "
                                              "chapote.fr) : non migrée ; donnez « org_ids » pour la migrer"})
    if not teams:
        report["applicable"] = True
        report["message"] = "Aucune équipe n'a de données cm : rien à migrer."
        await db.rollback()
        return report
    cm_teams, migrated_before = await teams_with_cm_data(db), await _migrated(db)
    try:
        # Les équipes elles-mêmes (propriétaire lu une fois pour toutes) : verrou de ligne, même attente au plus
        # (lock_timeout de _lock) ; une équipe modifiée à ce moment sur chapote.fr donne le même refus.
        orgs = {o.id: o for o in (await db.execute(select(Organization).where(Organization.id.in_(teams))
                                                   .order_by(Organization.id).with_for_update())).scalars()}
    except DBAPIError as e:
        await db.rollback()
        report["applicable"] = False
        report["bloquants"].append({"controle": "tables_occupees", "raison": type(getattr(e, "orig", None) or e).__name__,
                                    "attente_max": LOCK_TIMEOUT,
                                    "effet": "des écritures en cours n'ont pas fini à temps : rien n'a été fait, relancez"})
        return report
    owner_of = {oid: o.owner_user_id for oid, o in orgs.items()}
    missing = [o for o in teams if o not in orgs]
    if missing:
        report["bloquants"].append({"controle": "equipe_introuvable", "equipes": missing})
        teams = [o for o in teams if o in orgs]

    # Avant : accès de chaque personne concernée (ancien calcul : chemin des équipes).
    people: set = set()
    for oid in teams:
        people |= await _people(db, oid, owner_of[oid])
    persons = {u.id: SimpleNamespace(id=u.id, email=u.email) for u in (await db.execute(
        select(User).where(User.id.in_(sorted(people) or [-1])))).scalars()}
    before_access = {uid: await _access(db, p, tuple(teams)) for uid, p in sorted(persons.items())}
    totals_before = await _totals(db)

    merged: dict = {}
    removed = {}
    for oid in teams:
        owner_id = owner_of[oid]
        team = {"equipe": oid, "proprietaire": owner_id, "actif": orgs[oid].is_active,
                "chatbots": (await db.execute(select(func.count()).select_from(Bot).where(Bot.organization_id == oid))).scalar() or 0,
                "avait_des_donnees_cm": oid in cm_teams,
                "doublons": {"comptes": [], "dossiers": [], "drive": []}, "deplacees": {}, "lignes": {},
                "partages": [], "groupes_crees": [], "membres": []}
        # Points à vérifier (aucun ne bloque) : relevés avant le déplacement.
        connected = []
        for adapter in platforms.ALL:
            platform, model = adapter.name, adapter.model
            for aid in await _ids(db, select(model.id).where(model.organization_id == oid,
                                                             model.connected_by_user_id.is_not(None),
                                                             model.connected_by_user_id != owner_id)):
                connected.append(_key(platform, aid))
        if connected:
            team["comptes_connectes_par_une_autre_personne"] = connected
        n = (await db.execute(select(func.count()).select_from(CmGoogleIdentity).where(
            CmGoogleIdentity.organization_id == oid, CmGoogleIdentity.user_id != owner_id))).scalar() or 0
        if n:
            report["a_verifier"].append({"equipe": oid, "controle": "adresses_google_de_membres", "nombre": n,
                                         "effet": "leurs dossiers partagés iront dans le tiroir du membre"})
        n = (await db.execute(select(func.count()).select_from(Invitation).where(Invitation.organization_id == oid))).scalar() or 0
        if n:
            team["invitations_chapote_en_attente"] = n
        n = (await db.execute(select(func.count()).select_from(CmAccountRequest).where(
            CmAccountRequest.dest_organization_id == oid, CmAccountRequest.requester_user_id != owner_id))).scalar() or 0
        if n:
            report["a_verifier"].append({"equipe": oid, "controle": "reprises_vers_l_equipe_d_une_autre_personne",
                                         "nombre": n, "effet": "le compte arrivera dans le tiroir de la personne qui le reprend"})
        chapote = await _chapote_rows(db, oid)
        if chapote:
            # Mêmes tables que le module TikTok / YouTube de l'Espace client chapote.fr : il les lira désormais dans le
            # tiroir du propriétaire (routers/tiktok._team_drawer), les membres par leurs groupes partagés.
            report["changements_voulus"].append({
                "equipe": oid, "lignes": chapote,
                "effet": "Espace client chapote.fr (TikTok, YouTube) : comptes et publications de l'équipe lus dans le "
                         "tiroir de son propriétaire ; un membre n'y voit plus que les comptes de ses groupes partagés"})

        # 0. Publications archivées sans stockage retenu : rattachées au premier stockage de leur espace d'origine.
        pinned = await _pin_archives(db, oid, None) + await _pin_archives(db, None, owner_id)
        if pinned:
            team["archives_rattachees_a_leur_drive"] = pinned

        # 1. Doublons chez le propriétaire.
        await _merge_accounts(db, oid, owner_id, merged, team["doublons"]["comptes"])
        await _merge_sources(db, oid, owner_id, team["doublons"]["dossiers"])
        await _merge_links(db, oid, owner_id, team["doublons"]["drive"], report["a_verifier"])
        for item in team["doublons"]["comptes"]:
            t = platforms.get(item["plateforme"]).model.__tablename__
            removed[t] = removed.get(t, 0) + 1
            for ref, n in item["references"].items():
                if ref in totals_before:
                    removed[ref] = removed.get(ref, 0) + n["supprimees"]
        for item in team["doublons"]["dossiers"]:
            removed["cm_sources"] = removed.get("cm_sources", 0) + 1
            removed["cm_assets"] = removed.get("cm_assets", 0) + item["videos_en_double"]
            removed["cm_proposals"] = removed.get("cm_proposals", 0) + item["propositions_en_double"]
        removed["cm_drive_links"] = removed.get("cm_drive_links", 0) + len(team["doublons"]["drive"])

        # 2. Déplacement vers le tiroir du propriétaire.
        team_groups = await _ids(db, select(CmGroup.id).where(CmGroup.organization_id == oid).order_by(CmGroup.id))
        team_accounts = set()
        for adapter in platforms.ALL:
            platform, model = adapter.name, adapter.model
            team_accounts |= {(platform, a) for a in await _ids(db, select(model.id).where(model.organization_id == oid))}
        team_links = await _ids(db, select(CmDriveLink.id).where(CmDriveLink.organization_id == oid))
        await _move(db, oid, owner_id, team["deplacees"], team["lignes"])
        order = await _order_links(db, owner_id, team_links)
        if order:
            team["ordre_des_drive"] = order

        # 3. Membres → partages de groupes. Équipe déjà migrée (lignes réapparues) : c'est déjà fait ; ses adhésions
        # et rôles gardés (chatbots) sont ceux de chapote.fr, ils ne redonnent rien (un partage quitté depuis resterait
        # quitté).
        if oid in migrated_before:
            team["deja_migree"] = True
            report["equipes"].append(team)
            continue
        await _convert_members(db, oid, owner_id, team_groups, team_accounts, team)
        for g in team["groupes_crees"]:
            if not g.get("existait"):
                removed["cm_groups"] = removed.get("cm_groups", 0) - 1
            removed["cm_group_accounts"] = removed.get("cm_group_accounts", 0) - g.get("comptes", g.get("comptes_ajoutes", 0))
        if team.get("roles_cm_sans_adhesion_ni_invitation"):
            report["a_verifier"].append({
                "equipe": oid, "controle": "roles_cm_sans_adhesion_ni_invitation",
                "nombre": team["roles_cm_sans_adhesion_ni_invitation"]["nombre"],
                "effet": "personnes retirées de l'équipe (ou parties) : aucune invitation ni aucun partage créé"})
        if team.get("partages_sans_adhesion_retires"):
            report["a_verifier"].append({
                "equipe": oid, "controle": "partages_sans_adhesion_retires",
                "nombre": len(team["partages_sans_adhesion_retires"]),
                "effet": "partages acceptés de personnes qui ne sont plus membres de l'équipe : supprimés (ils ne "
                         "donnaient aucun accès et en auraient redonné un dans le tiroir du propriétaire)"})
        admins = [m["personne"] for m in team["membres"] if m.get("adhesion") == "admin"]
        if admins:
            report["changements_voulus"].append({
                "equipe": oid, "personnes": admins,
                "effet": "administrateurs de l'équipe : Admin de chaque groupe, mais plus de création de groupe ni de "
                         "connexion hors groupe dans le tiroir du propriétaire"})
        if any(g["nature"] == "autres_comptes" for g in team["groupes_crees"]):
            report["changements_voulus"].append({
                "equipe": oid, "effet": f"groupe « {OTHERS_NAME} » créé pour les comptes rangés dans aucun groupe"})

        # Rôles cm et adhésions : retirés si l'équipe avait des données propres à cm et n'a aucun chatbot chapote.fr
        # (sinon c'est chapote.fr : une équipe qui n'avait que des comptes TikTok / YouTube garde ses membres).
        if team["chatbots"]:
            team["adhesions"] = "gardées (chatbots chapote.fr)"
        elif team["avait_des_donnees_cm"]:
            team["roles_cm_retires"] = (await _run(db, delete(CmMemberRole).where(
                CmMemberRole.organization_id == oid))).rowcount or 0
            gone = await _ids(db, select(Membership.user_id).where(Membership.organization_id == oid,
                                                                    Membership.user_id != owner_id).order_by(Membership.user_id))
            await _run(db, delete(Membership).where(Membership.organization_id == oid, Membership.user_id != owner_id))
            team["adhesions_retirees"] = gone
        else:
            team["adhesions"] = "gardées (équipe de l'Espace client chapote.fr)"
        # 4. L'équipe est marquée migrée : son org_id désigne désormais toujours le tiroir de son propriétaire.
        if await db.get(CmMigratedTeam, oid) is None:
            db.add(CmMigratedTeam(organization_id=oid, owner_user_id=owner_id))
            await db.flush()
        report["equipes"].append(team)

    merged = _transitive(merged)
    report["json_rattaches"] = await _rekey_json(db, merged)
    await db.flush()
    db.expire_all()

    # Après : accès de chaque personne (calcul des tiroirs, sur les données migrées).
    unexplained = 0
    newcomers = []
    for uid, p in sorted(persons.items()):
        after = await _access(db, p)
        cmp = _compare(before_access[uid], after, merged)
        unexplained += len(cmp["pertes"])
        if not before_access[uid] and after:
            newcomers.append(uid)          # aucun accès avant : la migration ne doit rien ouvrir à personne
        roles = [r for r, ok in (("proprietaire", any(owner_of[o] == uid for o in teams)),
                                 ("membre", any(m.get("personne") == uid for t in report["equipes"] for m in t["membres"])))
                 if ok]
        report["acces"].append({"personne": uid, "qualite": roles or ["partage"], **cmp})
    totals_after = await _totals(db)
    blocking, warnings = await _checks(db, teams, set(owner_of.values()), totals_before, totals_after, removed)
    report["totaux"] = {"avant": totals_before, "apres": totals_after}
    report["bloquants"] += blocking
    report["a_verifier"] += warnings
    if unexplained:
        report["bloquants"].append({"controle": "perte_d_acces_inexpliquee", "nombre": unexplained,
                                    "personnes": [a["personne"] for a in report["acces"] if a["pertes"]]})
    if newcomers:
        report["bloquants"].append({"controle": "acces_ouvert_a_une_personne_sans_acces", "personnes": newcomers})
    report["applicable"] = not report["bloquants"]
    if dry_run or not report["applicable"]:
        await db.rollback()
        return report
    await db.commit()
    report["applique"] = True
    logger.info("cm : fusion appliquée (équipes %s)", teams)
    # Contrôle après validation : plus aucune ligne dans les équipes migrées (les tables étaient verrouillées).
    left = sorted(await teams_with_rows(db) & set(teams))
    await db.rollback()
    if left:
        logger.warning("cm : fusion appliquée, mais des lignes restent dans les équipes %s : relancez la migration", left)
        report["a_verifier"].append({"controle": "lignes_reapparues_apres_validation", "equipes": left,
                                     "effet": "relancez la migration : ces équipes sont reprises d'office"})
    return report
