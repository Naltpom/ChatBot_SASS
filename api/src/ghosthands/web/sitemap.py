"""Plan du site music.chapote.fr pour les moteurs de recherche : pages publiques fixes et fiche de chaque morceau
publié, servi en /sitemap.xml par le nginx de music."""
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.models.music import MusicSheet

router = APIRouter(prefix="/api/music", tags=["ghosthands-web"])
SITE = "https://music.chapote.fr"
PAGES = ("/", "/shop", "/beta", "/legal/terms", "/legal/use", "/legal/privacy", "/legal/notice")


def urlset(entries: list[tuple[str, str | None]]) -> str:
    rows = "".join(f"<url><loc>{escape(SITE + path)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>"
                   for path, d in entries)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'


async def entries(db: AsyncSession) -> list[tuple[str, str | None]]:
    pieces = (await db.execute(select(MusicSheet.piece_slug, func.max(MusicSheet.updated_at))
                               .where(MusicSheet.published.is_(True)).group_by(MusicSheet.piece_slug)
                               .order_by(MusicSheet.piece_slug))).all()
    return [(p, None) for p in PAGES] + [(f"/s/{slug}", d.date().isoformat() if d else None) for slug, d in pieces]


@router.get("/sitemap.xml")
async def sitemap(db: AsyncSession = Depends(get_db)):
    return Response(urlset(await entries(db)), media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600"})
