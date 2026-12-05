"""Briques de la bibliothèque : déclencheur `library.asset.added`, nouvelle vidéo d'un dossier Drive relié, lu dans
`cm_events` (émis par la relecture du dossier, jamais au premier relevé), et source de choix `library_sources`.

Seule une vidéo ordinaire déclenche (`CmAsset.kind` vide) : une vidéo décrite par `infos.json` comme déjà publiée,
programmée par l'outil, en réserve ou en attente de l'outil ne doit pas être publiée une 2ᵉ fois par une règle. Le
dossier d'archives d'un Drive (`CmDriveLink.source_id`) n'en est jamais une source : il reçoit chaque vidéo publiée
avant son `infos.json`, et elle serait republiée."""
from __future__ import annotations

from sqlalchemy import exists, select

from src.models.cm import CmAsset, CmDriveLink, CmSource
from src.services import cm_access
from src.services import cm_bricks as b

OUTPUTS = {"asset.id": "file", "asset.name": "text", "source.id": "integer"}
NOT_ARCHIVES = ~exists().where(CmDriveLink.source_id == CmSource.id)


def _visible(tenant, src: CmSource) -> bool:
    return src.revoked_at is None and cm_access.group_allowed(tenant, src.group_id)


async def _added_matches(ctx: b.RunContext, params: dict, event: b.Emitted) -> bool:
    """Vidéo du tiroir, encore dans un dossier relié (pas d'archives) et visible par la personne, du dossier choisi
    s'il y en a un."""
    if not b.in_drawer(ctx.tenant, event) or event.subject is None:
        return False
    wanted = params.get("source")
    if wanted not in (None, "") and str(wanted) != str(event.data.get("source_id")):
        return False
    row = (await ctx.db.execute(
        select(CmAsset, CmSource).join(CmSource, CmSource.id == CmAsset.source_id)
        .where(CmAsset.id == event.subject[1], ctx.tenant.where(CmSource), NOT_ARCHIVES))).one_or_none()
    if row is None:
        return False
    asset, src = row
    return asset.removed_at is None and asset.kind is None and _visible(ctx.tenant, src)


async def _added_vars(ctx: b.RunContext, params: dict, event: b.Emitted) -> dict:
    return {"asset.id": event.subject[1] if event.subject else None, "asset.name": event.data.get("name"),
            "source.id": event.data.get("source_id")}


async def _sources(db, tenant) -> list[dict]:
    rows = (await db.execute(select(CmSource).where(tenant.where(CmSource), CmSource.revoked_at.is_(None),
                                                    NOT_ARCHIVES).order_by(CmSource.name, CmSource.id))).scalars()
    return [{"value": s.id, "label": s.name or s.folder_id} for s in rows if _visible(tenant, s)]


b.source("library_sources", _sources)

b.trigger(
    "library.asset.added", version=1, provider="library",
    label="Nouvelle vidéo dans un dossier", label_en="New video in a folder",
    summary="quand une vidéo arrive dans un dossier de la bibliothèque",
    summary_en="when a video arrives in a library folder",
    params={"type": "object", "properties": {
        "source": {"type": "integer", "x-source": "library_sources", "title": "Dossier", "title_en": "Folder"}}},
    outputs=dict(OUTPUTS), source=b.Outbox(), evaluate=_added_matches, run=_added_vars,
)
