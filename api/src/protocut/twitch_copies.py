"""Copies des streams Twitch de Clip Maker sur le serveur : récupération en arrière-plan, plafond, conservation,
place libre, effacement à la déconnexion (fichiers et `copies.json` lus par twitch.py).

`fetch_round`, toutes les FETCH_EVERY_S dans chaque worker de l'API, sous un verrou de fichier (un seul tour à la
fois, tous processus confondus, un téléchargement à la fois) : chaque archive terminée des chaînes dont l'interrupteur
est allumé (store.twitch_fetch_on) est copiée en 1080p au plus dans `config.TWITCH/<chaîne>/`. Une copie est effacée
après TWITCH_KEEP_DAYS, ou pour tenir sous TWITCH_MAX_BYTES (la plus ancienne d'abord), jamais pendant qu'un projet en
file ou en cours la lit ; sous TWITCH_MIN_FREE_BYTES de place libre, rien n'est téléchargé. Chaîne déconnectée : ses
copies effacées.
"""
from __future__ import annotations

import asyncio
import fcntl
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.twitch import TwitchAccount
from src.models.user import User
from src.services import memberships
from src.services import twitch_service as tw

from . import config, source as src_mod, store
from .twitch import (
    COPY_FILE, PAGE_SIZE, VIDEO_ID, account_dir, copy_path, db_session, expires_at, file_size, iso,
    live_stream_id, parse_duration, parse_time, read_copies, update_copies, video_url,
)

log = logging.getLogger(__name__)

FETCH_EVERY_S = 900
FETCH_ATTEMPTS = 3
RECORD_DAYS = 70                    # au-delà, l'état d'une vidéo sans copie est oublié
BYTES_PER_S = 3e9 / 3600            # 1080p60 : environ 3 Go par heure de stream
LOG_MAX_BYTES = 5 * 10**6
FAILED = "Copie du stream impossible."


def remove_copies(account_id: int) -> None:
    """Crochet de déconnexion d'une chaîne (twitch_service.on_disconnect) : ses copies et son interrupteur."""
    shutil.rmtree(account_dir(account_id), ignore_errors=True)
    store.forget_twitch_account(account_id)


tw.on_disconnect(remove_copies)


def account_usage(account_id: int) -> tuple[int, int]:
    """(nombre de copies prêtes, octets)."""
    paths = [p for vid, rec in read_copies(account_id).items() if (p := copy_path(account_id, vid, rec))]
    return len(paths), sum(file_size(p) for p in paths)


def free_bytes() -> int:
    return shutil.disk_usage(config.TWITCH).free


def in_use() -> set[tuple[int, str]]:
    """Copies lues par un projet en file, en cours ou interrompu (repris tout seul) dont le passage n'est pas coupé."""
    out = set()
    for j in store.list_jobs():
        s = j.get("source") or {}
        if s.get("kind") == "twitch_vod" and j.get("status") in ("queued", "running", "interrupted") \
                and (j.get("steps") or {}).get("download", {}).get("status") != "done":
            out.add((int(s["account_id"]), str(s["video_id"])))
    return out


def _account_ids() -> list[int]:
    if not config.TWITCH.is_dir():
        return []
    return [int(d.name) for d in config.TWITCH.iterdir() if d.is_dir() and d.name.isdigit()]


def _drop(account_id: int, video_id: str, why: str) -> None:
    def fn(data: dict) -> None:
        rec = data.get(video_id)
        if rec:
            name = str(rec.get("file") or "")
            if COPY_FILE.fullmatch(name) and name.startswith(f"{video_id}."):
                (account_dir(account_id) / name).unlink(missing_ok=True)
            rec.update(state="removed", file=None, error=why)
    update_copies(account_id, fn)


def cleanup(known: Optional[set[int]] = None, now: Optional[float] = None) -> None:
    """Sous le verrou de `fetch_round`. Dossiers des chaînes qui ne sont plus connectées (`known` : ids connus),
    fichiers sans copie prête (restes d'un téléchargement coupé), copies plus vieilles que la conservation, puis les
    plus anciennes tant que le plafond est dépassé ; jamais une copie lue par un projet."""
    now = now or time.time()
    busy = in_use()
    keep_s = config.TWITCH_KEEP_DAYS * 86400
    ready: list[tuple[float, int, str, int]] = []
    for account_id in _account_ids():
        if known is not None and account_id not in known:
            shutil.rmtree(account_dir(account_id), ignore_errors=True)
            continue
        copies = read_copies(account_id)
        files = {rec.get("file") for vid, rec in copies.items() if copy_path(account_id, vid, rec)}
        for p in account_dir(account_id).iterdir():
            if p.is_file() and not p.name.startswith("copies.json") and p.name not in files:
                p.unlink(missing_ok=True)
        for vid, rec in copies.items():
            path = copy_path(account_id, vid, rec)
            if not path and rec.get("state") == "ready":
                _drop(account_id, vid, "Copie introuvable sur le disque.")
            if not path or (account_id, vid) in busy:
                continue
            if now - float(rec.get("fetched_at") or 0) > keep_s:
                _drop(account_id, vid, f"Copie effacée après {config.TWITCH_KEEP_DAYS:g} jours de conservation.")
            else:
                ready.append((float(rec.get("fetched_at") or 0), account_id, vid, file_size(path)))
        _forget_old(account_id, now)
    used = sum(r[3] for r in ready) + _busy_bytes(busy)
    for fetched_at, account_id, vid, size in sorted(ready):
        if used <= config.TWITCH_MAX_BYTES:
            break
        _drop(account_id, vid, f"Copie effacée : plafond de {config.TWITCH_MAX_BYTES / 1e9:g} Go atteint.")
        used -= size


def _forget_old(account_id: int, now: float) -> None:
    limit = iso(datetime.fromtimestamp(now, timezone.utc) - timedelta(days=RECORD_DAYS))

    def fn(data: dict) -> None:
        for vid in [v for v, r in data.items() if r.get("state") != "ready" and (r.get("created_at") or "") < limit]:
            del data[vid]
    update_copies(account_id, fn)


async def plan_round(db: AsyncSession) -> tuple[set[int], list[tuple[int, str]]]:
    """(ids de toutes les chaînes connectées, archives à copier de la plus ancienne à la plus récente). Une archive à
    copier est notée `queued` ; celle du stream en cours, une archive déjà effacée par Twitch, une copie effacée (par
    la conservation ou le plafond) ou trop souvent ratée ne sont pas reprises. Seulement les chaînes d'un admin de
    CM : un invité garde les clips et les passages."""
    known = set((await db.execute(select(TwitchAccount.id))).scalars().all())
    if not tw.is_enabled():
        return known, []
    rows = (await db.execute(
        select(TwitchAccount, User).join(User, User.id == TwitchAccount.owner_user_id)
        .where(TwitchAccount.needs_reconnect.is_(False), User.is_active.is_(True),
               User.deletion_requested_at.is_(None)).order_by(TwitchAccount.id))).all()
    todo: list[tuple[str, int, str]] = []
    now = datetime.now(timezone.utc)
    for acc, owner in rows:
        if not store.twitch_fetch_on(acc.id) or not await memberships.is_admin_db(db, owner, "cm"):
            continue
        try:
            videos = (await tw.get_videos(db, acc, video_type="archive", first=PAGE_SIZE)).get("data") or []
            live_id = live_stream_id(await tw.get_streams(db, acc))
        except (tw.TwitchError, tw.ReconnectRequired) as e:
            log.warning("Clip Maker : streams de la chaîne Twitch %s illisibles (%s)", acc.id,
                        getattr(e, "code", "reconnect"))
            continue
        fresh = []
        for v in videos:
            vid, expiry = str(v.get("id") or ""), parse_time(expires_at(v, acc.broadcaster_type or ""))
            if not VIDEO_ID.match(vid) or (live_id and str(v.get("stream_id") or "") == live_id) \
                    or (expiry is not None and expiry <= now):
                continue
            fresh.append({"id": vid, "title": (v.get("title") or "")[:200], "created_at": v.get("created_at"),
                          "duration": parse_duration(v.get("duration")), "expires_at": iso(expiry)})

        def queue(data: dict, fresh: list = fresh, account_id: int = acc.id) -> None:
            for v in fresh:
                rec = data.get(v["id"]) or {}
                st = rec.get("state")
                if st in ("ready", "downloading", "removed", "skipped") or rec.get("too_big") \
                        or rec.get("attempts", 0) >= FETCH_ATTEMPTS:
                    continue
                data[v["id"]] = {**rec, **v, "state": "queued"}
                todo.append((v["created_at"] or "", account_id, v["id"]))
        account_dir(acc.id).mkdir(parents=True, exist_ok=True)
        update_copies(acc.id, queue)
    return known, [(a, v) for _, a, v in sorted(todo)]


def _set(account_id: int, video_id: str, **fields) -> None:
    def fn(data: dict) -> None:
        if video_id in data:
            data[video_id].update(fields)
    update_copies(account_id, fn)


def _busy_bytes(busy: set[tuple[int, str]]) -> int:
    return sum(file_size(copy_path(a, v, read_copies(a).get(v))) for a, v in busy)


def _fetch_one(account_id: int, video_id: str) -> bool:
    """Une copie. L'essai est compté dès le départ du téléchargement : une coupure (redémarrage) compte aussi. Taille
    bornée par la place sous le plafond que les copies lues par un projet laissent (les autres s'effacent ensuite, la
    plus ancienne d'abord) et par la place libre au-dessus du seuil."""
    rec = read_copies(account_id).get(video_id)
    if not rec or rec.get("state") != "queued":
        return False
    if not store.twitch_fetch_on(account_id):
        _set(account_id, video_id, state="none")
        return False
    duration = float(rec.get("duration") or 0)
    if duration <= 0:
        _set(account_id, video_id, state="skipped", error="Durée du stream inconnue : pas de copie.")
        return False
    estimate = duration * BYTES_PER_S
    if estimate > config.TWITCH_MAX_BYTES:
        _set(account_id, video_id, state="skipped_disk", too_big=True,
             error=f"Stream trop long pour le plafond de {config.TWITCH_MAX_BYTES / 1e9:g} Go des copies.")
        return False
    free = free_bytes()
    room = min(config.TWITCH_MAX_BYTES - _busy_bytes(in_use()), free - config.TWITCH_MIN_FREE_BYTES)
    if free - estimate < config.TWITCH_MIN_FREE_BYTES or room <= 0:
        _set(account_id, video_id, state="skipped_disk", error="Place libre insuffisante sur le serveur.")
        return False
    attempts = rec.get("attempts", 0) + 1
    _set(account_id, video_id, state="downloading", progress=0.0, error=None, attempts=attempts)
    last = [0.0]

    def progress(p: float, detail: str = "") -> None:
        if time.time() - last[0] >= 5:
            last[0] = time.time()
            _set(account_id, video_id, progress=round(p, 3))
    try:
        path = src_mod.download_direct(video_url(video_id), account_dir(account_id) / f"{video_id}.mp4", progress,
                                       max_bytes=int(room))
    except src_mod.SourceError as e:
        log.warning("Clip Maker : copie du stream %s de la chaîne %s ratée (essai %s) : %s", video_id, account_id,
                    attempts, e)
        _set(account_id, video_id, state="error", error=FAILED)
        return False
    if not (COPY_FILE.fullmatch(path.name) and path.name.startswith(f"{video_id}.")):
        path.unlink(missing_ok=True)
        _set(account_id, video_id, state="error", error=FAILED)
        return False
    _set(account_id, video_id, state="ready", file=path.name, fetched_at=store.now(), progress=None, error=None)
    return True


def _reset_downloading() -> None:
    """Sous le verrou : un téléchargement noté en cours a été coupé (redémarrage). Il repart, sauf après
    FETCH_ATTEMPTS essais."""
    def fn(data: dict) -> None:
        for rec in data.values():
            if rec.get("state") == "downloading":
                done = rec.get("attempts", 0) >= FETCH_ATTEMPTS
                rec.update(state="error" if done else "queued", progress=None, error=FAILED if done else None)
    for account_id in _account_ids():
        update_copies(account_id, fn)


def fetch_round() -> int:
    """Un tour de copie des streams, rien si un autre tour tient le verrou ; rend le nombre de copies faites."""
    config.TWITCH.mkdir(parents=True, exist_ok=True)
    with open(config.TWITCH / ".fetch.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        _reset_downloading()
        known, todo = asyncio.run(_plan())
        cleanup(known)
        made = 0
        for account_id, video_id in todo:
            made += _fetch_one(account_id, video_id)
            cleanup(known)
        return made


async def _plan() -> tuple[set[int], list[tuple[int, str]]]:
    async with db_session() as db:
        return await plan_round(db)


def launch_round() -> bool:
    """Tour lancé dans un processus détaché de priorité basse (un stream se télécharge en heures), comme
    pipeline.launch ; rien si un tour tient déjà le verrou. Sortie dans `twitch/fetch.log`."""
    config.TWITCH.mkdir(parents=True, exist_ok=True)
    with open(config.TWITCH / ".fetch.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    out = config.TWITCH / "fetch.log"
    if out.exists() and out.stat().st_size > LOG_MAX_BYTES:
        out.unlink()
    with open(out, "a") as log_fh:
        subprocess.Popen(["nice", "-n", "10", sys.executable, "-m", "src.protocut.twitch_copies"],
                         cwd=Path(__file__).resolve().parents[2], stdout=log_fh, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    return True


_fetcher_started = False


def start_fetcher() -> None:
    """Dans chaque worker de l'API, après 2 min puis toutes les FETCH_EVERY_S : un tour dans son processus."""
    global _fetcher_started
    if _fetcher_started or os.environ.get("PROTO_CUT_TWITCH_FETCH", "1") == "0" or "pytest" in sys.modules:
        return
    _fetcher_started = True

    def loop() -> None:
        time.sleep(120)
        while True:
            try:
                launch_round()
            except Exception:
                log.exception("Clip Maker : copie des streams Twitch")
            time.sleep(FETCH_EVERY_S)
    threading.Thread(target=loop, daemon=True, name="protocut-twitch").start()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    fetch_round()
