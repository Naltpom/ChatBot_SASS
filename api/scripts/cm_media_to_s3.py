"""Fichiers des publications de cm versés du volume CM_MEDIA_DIR dans le magasin des médias (docs/STOCKAGE_MEDIAS.md).

Usage (depuis api/, avec CM_MEDIA_STORE=s3 et les variables S3_* de l'API) :
    python -m scripts.cm_media_to_s3 --dry-run              # ce qui serait versé ; rien n'est écrit
    python -m scripts.cm_media_to_s3 --apply [--limit N]    # versement, N publications au plus
    python -m scripts.cm_media_to_s3 --delete-local         # copies locales des fichiers versés, effacées
    python -m scripts.cm_media_to_s3 --apply --delete-local # les deux en un passage

- Fichiers concernés : fichier principal, diapos et couverture d'une publication, rangés à la racine de
  CM_MEDIA_DIR. Restent sur le volume : envois en cours, zone des comptes provisoires, podcasts, aperçus.
- Une publication à la fois, sous verrou de ligne (`FOR UPDATE SKIP LOCKED`) : une publication en cours d'envoi ou
  de modification est laissée pour le passage suivant. Versement par `store_file` (événement `migrate`), chemins
  `s3:` écrits dans la même transaction ; un échec retire les objets déjà versés.
- Idempotent : une publication migrée n'a plus de chemin local, un second passage ne verse rien.
- Copie locale effacée seulement avec `--delete-local`, quand plus aucune publication ne la cite et que le HEAD de
  son objet rend la même taille. Correspondance gardée dans CM_MEDIA_DIR/migration_s3/journal.jsonl.
- La sortie ne donne que des nombres et des identifiants de publication, jamais de clé d'objet.
"""
import argparse
import asyncio
import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy import or_, select

from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.models.cm import POST_RECEIVING, CmPost
from src.models.cm_media import KIND_MIGRATE, CmMediaObject
from src.services import cm_media_store as store
from src.services import cm_service as cm

logger = logging.getLogger(__name__)

SOURCE = "migration"
JOURNAL_DIR = "migration_s3"


@dataclass
class Summary:
    posts: int = 0
    files: int = 0
    bytes: int = 0
    missing: int = 0
    skipped: int = 0
    failed: int = 0
    deleted: int = 0
    kept: int = 0


def journal_path() -> Path:
    return Path(settings.CM_MEDIA_DIR) / JOURNAL_DIR / "journal.jsonl"


def _in_volume(path: Optional[str]) -> bool:
    if not path or store.is_stored(path):
        return False
    try:
        return Path(path).resolve().parent == Path(settings.CM_MEDIA_DIR).resolve()
    except OSError:
        return False


def _image_mime(path: str) -> str:
    return "image/png" if path.endswith(".png") else "image/jpeg"


def local_files(post: CmPost) -> list[tuple[str, Optional[int], str, str, Optional[str]]]:
    """(champ, index de diapo, chemin, rôle, type) des fichiers de la publication encore sur le volume."""
    out = []
    if _in_volume(post.media_path):
        out.append(("media", None, post.media_path, "main", post.mime_type))
    for i, it in enumerate(post.items or []):
        if isinstance(it, dict) and _in_volume(it.get("path")):
            out.append(("item", i, str(it["path"]), f"item{i}", it.get("mime")))
    if _in_volume(post.cover_path):
        out.append(("cover", None, post.cover_path, "cover", _image_mime(post.cover_path)))
    return out


def _candidates():
    not_stored = lambda col: col.is_not(None) & col.not_like(f"{store.PATH_PREFIX}%")  # noqa: E731
    return select(CmPost).where(CmPost.status != POST_RECEIVING, or_(
        not_stored(CmPost.media_path), not_stored(CmPost.cover_path), CmPost.items.is_not(None))).order_by(CmPost.id)


def _record(entries: list[dict]) -> None:
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(path, "a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    os.chmod(path, 0o600)


async def _migrate_post(session_factory: Callable, pid: int, summary: Summary) -> None:
    async with session_factory() as db:
        post = (await db.execute(_candidates().where(CmPost.id == pid)
                                 .with_for_update(skip_locked=True))).scalar_one_or_none()
        if post is None:
            summary.skipped += 1
            return
        todo = [f for f in local_files(post) if os.path.isfile(f[2])]
        summary.missing += len(local_files(post)) - len(todo)
        if not todo:
            await db.rollback()
            return
        done: list[tuple[str, str, int]] = []
        try:
            items = [dict(it) if isinstance(it, dict) else it for it in (post.items or [])]
            for field, index, path, role, mime in todo:
                obj = await store.store_file(db, path, org_id=post.organization_id, owner_id=post.owner_user_id,
                                             post_id=post.id, role=role, mime=mime, source=SOURCE,
                                             kind=KIND_MIGRATE)
                stored = store.stored_path(obj.key)
                done.append((path, stored, int(obj.bytes)))
                if field == "media":
                    post.media_path = stored
                elif field == "cover":
                    post.cover_path = stored
                else:
                    items[index]["path"] = stored
            if post.items:
                post.items = items
            await db.commit()
        except Exception as e:  # noqa: BLE001 — publication suivante ; reprise au prochain passage
            await db.rollback()
            await cm.undo_store([(p, s) for p, s, _ in done])
            summary.failed += 1
            logger.error("migration : publication %s en échec (%s)", pid, type(e).__name__)
            return
    _record([{"post_id": pid, "key": store.key_of(s), "local": p, "bytes": n} for p, s, n in done])
    summary.posts += 1
    summary.files += len(done)
    summary.bytes += sum(n for _, _, n in done)


async def migrate(session_factory: Callable, *, apply: bool, limit: Optional[int], summary: Summary) -> None:
    async with session_factory() as db:
        posts = (await db.execute(_candidates())).scalars().all()
        found = [p for p in posts if local_files(p)]
    if limit is not None:
        found = found[:limit]
    if not apply:
        for post in found:
            files = local_files(post)
            present = [f for f in files if os.path.isfile(f[2])]
            summary.posts += 1
            summary.files += len(present)
            summary.bytes += sum(os.path.getsize(f[2]) for f in present)
            summary.missing += len(files) - len(present)
        return
    for post in found:
        await _migrate_post(session_factory, post.id, summary)


async def delete_local(session_factory: Callable, summary: Summary) -> None:
    path = journal_path()
    if not path.is_file():
        return
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    entries = [e for e in entries if os.path.isfile(e["local"])]
    if not entries:
        return
    async with session_factory() as db:
        live = set((await db.execute(select(CmMediaObject.key).where(
            CmMediaObject.key.in_([e["key"] for e in entries]), CmMediaObject.deleted_at.is_(None)))).scalars())
        cited = set()
        for media, cover, items in (await db.execute(select(CmPost.media_path, CmPost.cover_path, CmPost.items))).all():
            cited |= {media, cover} | {str(it.get("path")) for it in (items or []) if isinstance(it, dict)}
    backend = store.backend()
    for e in entries:
        local = e["local"]
        if local in cited or e["key"] not in live:
            summary.kept += 1
            continue
        size = await asyncio.to_thread(backend.head, e["key"])
        if size is None or size != e["bytes"] or size != os.path.getsize(local):
            summary.kept += 1
            logger.warning("migration : copie locale gardée, objet absent ou de taille différente (publication %s)",
                           e["post_id"])
            continue
        os.unlink(local)
        summary.deleted += 1


async def run(*, dry_run: bool, apply: bool, delete: bool, limit: Optional[int],
              session_factory: Callable = AsyncSessionLocal) -> Summary:
    summary = Summary()
    if (apply or delete) and settings.CM_MEDIA_STORE != "s3":
        raise SystemExit("CM_MEDIA_STORE doit valoir « s3 » pour verser ou effacer.")
    if dry_run or apply:
        await migrate(session_factory, apply=apply and not dry_run, limit=limit, summary=summary)
    if delete and not dry_run:
        await delete_local(session_factory, summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Fichiers des publications de cm versés dans le magasin des médias.")
    ap.add_argument("--dry-run", action="store_true", help="compter sans rien écrire")
    ap.add_argument("--apply", action="store_true", help="verser les fichiers dans le magasin")
    ap.add_argument("--delete-local", action="store_true", help="effacer les copies locales déjà versées")
    ap.add_argument("--limit", type=int, default=None, help="nombre de publications au plus")
    args = ap.parse_args()
    if args.dry_run == (args.apply or args.delete_local):
        ap.error("choisir --dry-run, ou --apply et/ou --delete-local")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    summary = asyncio.run(run(dry_run=args.dry_run, apply=args.apply, delete=args.delete_local, limit=args.limit))
    mode = "à blanc" if args.dry_run else "appliqué"
    print(f"migration ({mode}) : " + ", ".join(f"{k}={v}" for k, v in asdict(summary).items()))
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
