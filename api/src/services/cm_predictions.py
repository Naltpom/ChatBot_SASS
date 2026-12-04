"""KPI prédictifs des publications (docs/CM_ROUTINES.md §12, docs/CM.md « Prévisions »).

Une prévision = une mesure (vues, j'aime…, abonnés du compte) à un horizon (24 h, 72 h, 7 jours) en fourchette
(bas, médiane, haut). Elle est écrite par le jeton de service (routines claude-cloud) ou par l'assistant MCP, jamais
par une page du site ou de l'appli, et n'est jamais réécrite : chaque calcul S'AJOUTE (la plus récente d'une étape
fait foi), si bien qu'on peut toujours comparer ce qui avait été prédit au réel.

Étapes :
- pre : avant la sortie (refusée une fois la publication sortie) ;
- early : révisée après la sortie, avec ses premiers chiffres ;
- backtest : calculée après coup pour une vidéo passée, avec seulement les données d'avant la sortie (`as_of` au
  plus tard à la date de publication : refusée sinon, code `leak`).

Réel : cm garde des relevés datés de chaque vidéo récente (cm_video_snapshots, record_snapshot) ; le vrai chiffre à
l'horizon est lu dans le relevé le plus proche (interpolé entre deux relevés encadrants). Abonnés : évolution du
compte (relevé quotidien cm_account_stats) entre la veille de la sortie et le jour de l'horizon, tous posts confondus.
Pour une vidéo d'avant ces relevés, un backtest peut porter son propre chiffre observé (observed, âge, source).
"""
from __future__ import annotations

import json
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import CmAccountStat, CmPrediction, CmTarget, CmVideo, CmVideoSnapshot

HORIZONS = (24, 72, 168)
METRICS = ("views", "likes", "comments", "shares", "saves", "reach", "followers")
VIDEO_METRICS = ("views", "likes", "comments", "shares", "saves", "reach")
STAGES = ("pre", "early", "backtest")
MAX_KPIS = 30
MAX_VALUE = 1e10
MAX_BASIS_CHARS = 4000
OBSERVED_SOURCES = ("cm", "historique", "instagram", "export", "autre")

SNAPSHOT_MAX_AGE = timedelta(days=31)
SNAPSHOT_RETENTION = timedelta(days=180)
# Tolérance autour de l'horizon pour lire le vrai chiffre dans un relevé.
TOLERANCE = {24: timedelta(hours=6), 72: timedelta(hours=12), 168: timedelta(hours=24)}


class PredictionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --------------------------------------------------------------------------
# Relevés datés des vidéos
# --------------------------------------------------------------------------

def snapshot_step(age: timedelta) -> timedelta:
    """Écart minimal entre deux relevés gardés : 1 h les 2 premiers jours, 6 h jusqu'à 8 jours, puis 1 jour."""
    if age < timedelta(hours=48):
        return timedelta(hours=1)
    if age < timedelta(days=8):
        return timedelta(hours=6)
    return timedelta(days=1)


async def record_snapshot(db: AsyncSession, row: CmVideo, now: Optional[datetime] = None) -> Optional[CmVideoSnapshot]:
    """Garde les chiffres actuels d'une vidéo récente (appelé par cm_service.upsert_video à chaque relevé)."""
    if row is None or row.published_at is None or all(getattr(row, f) is None for f in VIDEO_METRICS):
        return None
    now = now or utcnow()
    age = now - row.published_at
    if age < timedelta(0) or age > SNAPSHOT_MAX_AGE:
        return None
    if row.id is None:
        await db.flush()
    last = (await db.execute(select(func.max(CmVideoSnapshot.at)).where(CmVideoSnapshot.video_id == row.id))).scalar()
    # 5 min de marge : un relevé horaire qui part un peu plus tôt que l'heure précédente est quand même gardé.
    if last is not None and now - last < snapshot_step(age) - timedelta(minutes=5):
        return None
    snap = CmVideoSnapshot(video_id=row.id, at=now, **{f: getattr(row, f) for f in VIDEO_METRICS})
    db.add(snap)
    return snap


async def purge(db: AsyncSession) -> None:
    """Relevés datés de plus de SNAPSHOT_RETENTION (les prévisions, elles, restent avec leur publication)."""
    await db.execute(delete(CmVideoSnapshot).where(CmVideoSnapshot.at < utcnow() - SNAPSHOT_RETENTION))


@dataclass
class Point:
    at: datetime
    values: dict


def value_at(published_at: datetime, horizon_h: int, points: list[Point], metric: str) -> Optional[tuple[float, float]]:
    """(valeur, âge en heures) du chiffre `metric` à published_at + horizon, lu dans des relevés triés par date :
    interpolé entre les deux relevés qui encadrent l'instant (s'ils sont dans la tolérance), sinon le plus proche
    dans la tolérance. None : pas de relevé assez proche."""
    target = published_at + timedelta(hours=horizon_h)
    tol = TOLERANCE.get(horizon_h, timedelta(hours=max(1, horizon_h // 4)))
    pts = [p for p in points if p.values.get(metric) is not None and p.at >= published_at]
    if not pts:
        return None
    times = [p.at for p in pts]
    i = bisect_left(times, target)
    before = pts[i - 1] if i > 0 else None
    after = pts[i] if i < len(pts) else None
    if after is not None and after.at == target:
        return float(after.values[metric]), horizon_h
    if before is not None and after is not None and target - before.at <= tol and after.at - target <= tol:
        span = (after.at - before.at).total_seconds()
        w = (target - before.at).total_seconds() / span if span else 0
        v = before.values[metric] + (after.values[metric] - before.values[metric]) * w
        return float(round(v, 1)), horizon_h
    best = min((p for p in (before, after) if p is not None), key=lambda p: abs(p.at - target))
    if abs(best.at - target) > tol:
        return None
    return float(best.values[metric]), round((best.at - published_at).total_seconds() / 3600, 1)


async def video_points(db: AsyncSession, video_ids: Iterable[int]) -> dict[int, list[Point]]:
    ids = sorted({i for i in video_ids if i})
    out: dict[int, list[Point]] = {i: [] for i in ids}
    if not ids:
        return out
    rows = (await db.execute(select(CmVideoSnapshot).where(CmVideoSnapshot.video_id.in_(ids))
                             .order_by(CmVideoSnapshot.video_id, CmVideoSnapshot.at))).scalars().all()
    for s in rows:
        out[s.video_id].append(Point(s.at, {f: getattr(s, f) for f in VIDEO_METRICS}))
    return out


async def followers_gain(db: AsyncSession, platform: str, account_id: int, published_at: datetime,
                         horizon_h: int, now: Optional[datetime] = None) -> Optional[tuple[float, float]]:
    """Abonnés gagnés par le COMPTE entre la veille de la sortie et le jour de l'horizon (relevé quotidien),
    seulement une fois l'horizon passé. (valeur, âge en heures approché) ou None."""
    now = now or utcnow()
    end = published_at + timedelta(hours=horizon_h)
    if end > now:
        return None
    d0, d1 = published_at.date() - timedelta(days=1), end.date()
    rows = dict((await db.execute(select(CmAccountStat.day, CmAccountStat.followers).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id,
        CmAccountStat.day.in_((d0, d1)), CmAccountStat.followers.is_not(None)))).all())
    if d0 not in rows or d1 not in rows:
        return None
    start_of_d0_end = datetime.combine(d0 + timedelta(days=1), datetime.min.time())
    age = (datetime.combine(d1 + timedelta(days=1), datetime.min.time()) - max(published_at, start_of_d0_end))
    return float(rows[d1] - rows[d0]), round(age.total_seconds() / 3600, 1)


# --------------------------------------------------------------------------
# Écriture
# --------------------------------------------------------------------------

def _num(v, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise PredictionError("invalid", f"`{name}` : un nombre.")
    v = float(v)
    if v != v or v < 0 or v > MAX_VALUE:
        raise PredictionError("invalid", f"`{name}` : entre 0 et {int(MAX_VALUE)}.")
    return v


def clean_kpis(kpis) -> list[dict]:
    if not isinstance(kpis, list) or not kpis:
        raise PredictionError("invalid", "`kpis` : une liste non vide.")
    if len(kpis) > MAX_KPIS:
        raise PredictionError("invalid", f"{MAX_KPIS} mesures au plus par prévision.")
    out, seen = [], set()
    for k in kpis:
        if not isinstance(k, dict):
            raise PredictionError("invalid", "Chaque mesure est un objet.")
        h, metric = k.get("horizon_h"), k.get("metric")
        if h not in HORIZONS:
            raise PredictionError("invalid", f"`horizon_h` : {', '.join(map(str, HORIZONS))}.")
        if metric not in METRICS:
            raise PredictionError("invalid", f"`metric` : {', '.join(METRICS)}.")
        if (h, metric) in seen:
            raise PredictionError("invalid", f"Mesure en double : {metric} à {h} h.")
        seen.add((h, metric))
        low, mid, high = _num(k.get("low"), "low"), _num(k.get("mid"), "mid"), _num(k.get("high"), "high")
        if not low <= mid <= high:
            raise PredictionError("invalid", "Il faut bas ≤ médiane ≤ haut.")
        obs = k.get("observed")
        row = {"horizon_h": h, "metric": metric, "low": low, "mid": mid, "high": high,
               "observed": None, "observed_age_h": None, "observed_source": None}
        if obs is not None:
            if not isinstance(obs, dict):
                raise PredictionError("invalid", "`observed` : {value, age_h, source}.")
            row["observed"] = _num(obs.get("value"), "observed.value")
            row["observed_age_h"] = _num(obs.get("age_h"), "observed.age_h")
            src = str(obs.get("source") or "autre")
            if src not in OBSERVED_SOURCES:
                raise PredictionError("invalid", f"`observed.source` : {', '.join(OBSERVED_SOURCES)}.")
            row["observed_source"] = src
        out.append(row)
    return out


def check_timing(stage: str, as_of: datetime, published_at: Optional[datetime], scheduled_at: Optional[datetime],
                 now: datetime) -> None:
    """Règles d'honnêteté : rien de postérieur à la sortie dans un backtest, une « pre » seulement avant la sortie,
    une « early » seulement après."""
    if stage not in STAGES:
        raise PredictionError("invalid", f"`stage` : {', '.join(STAGES)}.")
    if as_of > now + timedelta(minutes=2):
        raise PredictionError("invalid", "`as_of` dans le futur.")
    out_at = published_at
    if stage == "pre":
        if out_at is not None and out_at <= now:
            raise PredictionError("too_late", "Publication déjà sortie : envoyez une prévision « early » ou « backtest ».")
    elif stage == "early":
        if out_at is None or out_at > now:
            raise PredictionError("not_published", "« early » : seulement pour une publication sortie.")
    else:  # backtest
        if out_at is None:
            raise PredictionError("not_published", "« backtest » : seulement pour une publication sortie.")
        if as_of > out_at:
            raise PredictionError("leak", "« backtest » : as_of doit être au plus tard la date de publication "
                                          "(aucune donnée postérieure à la sortie).")
    if scheduled_at is not None and stage == "pre" and as_of > max(scheduled_at, now) + timedelta(minutes=2):
        raise PredictionError("invalid", "`as_of` après l'heure prévue.")


def clean_basis(basis) -> Optional[dict]:
    if basis is None:
        return None
    if not isinstance(basis, dict):
        raise PredictionError("invalid", "`basis` : un objet.")
    if len(json.dumps(basis, ensure_ascii=False)) > MAX_BASIS_CHARS:
        raise PredictionError("invalid", f"`basis` : {MAX_BASIS_CHARS} caractères au plus.")
    return basis


async def add(db: AsyncSession, *, target: Optional[CmTarget], video: Optional[CmVideo], stage: str,
              as_of: Optional[datetime], source: str, model: Optional[str], note: Optional[str], basis,
              kpis) -> list[CmPrediction]:
    """Ajoute une prévision (une ligne par mesure). La cible doit déjà être vérifiée (périmètre, droits)."""
    if target is None and video is None:
        raise PredictionError("not_found", "Publication introuvable.")
    now = utcnow()
    as_of = as_of or now
    published_at = (target.published_at if target is not None else None) \
        or (video.published_at if video is not None else None)
    check_timing(stage, as_of, published_at, target.scheduled_at if target is not None else None, now)
    rows = []
    platform = (target or video).platform
    account_id = (target or video).account_id
    note = (note or "").strip()[:300] or None
    model = (model or "").strip()[:48] or None
    basis = clean_basis(basis)
    for k in clean_kpis(kpis):
        r = CmPrediction(target_id=target.id if target is not None else None,
                         video_id=video.id if video is not None and target is None else None,
                         platform=platform, account_id=account_id, stage=stage, as_of=as_of, made_at=now,
                         source=source[:48], model=model, note=note, basis=basis, **k)
        db.add(r)
        rows.append(r)
    return rows


# --------------------------------------------------------------------------
# Lecture : prévision d'une publication, avec le réel
# --------------------------------------------------------------------------

def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


def _latest(rows: list[CmPrediction]) -> dict[tuple, CmPrediction]:
    """La plus récente par (horizon, mesure)."""
    out: dict[tuple, CmPrediction] = {}
    for r in sorted(rows, key=lambda r: (r.made_at, r.id or 0)):
        out[(r.horizon_h, r.metric)] = r
    return out


async def load(db: AsyncSession, target_ids: Iterable[int], video_ids: Iterable[int]) -> list[CmPrediction]:
    tids, vids = sorted({t for t in target_ids if t}), sorted({v for v in video_ids if v})
    conds = []
    if tids:
        conds.append(CmPrediction.target_id.in_(tids))
    if vids:
        conds.append(CmPrediction.video_id.in_(vids))
    if not conds:
        return []
    return list((await db.execute(select(CmPrediction).where(or_(*conds))
                                  .order_by(CmPrediction.made_at, CmPrediction.id))).scalars().all())


@dataclass
class Subject:
    """Ce dont on cherche la prévision : une publication (target_id) et/ou sa vidéo relevée."""
    key: str
    target_id: Optional[int]
    video_id: Optional[int]
    platform: str
    account_id: int
    published_at: Optional[datetime]


async def forecasts(db: AsyncSession, subjects: list[Subject], now: Optional[datetime] = None) -> dict[str, dict]:
    """{clé du sujet: prévision} pour les sujets qui en ont une. Prévision : étape principale (pre, sinon backtest,
    sinon early), sa plus récente fourchette par (horizon, mesure), la révision « early » si elle existe, le réel."""
    now = now or utcnow()
    rows = await load(db, [s.target_id for s in subjects], [s.video_id for s in subjects])
    if not rows:
        return {}
    by_t: dict[int, list[CmPrediction]] = {}
    by_v: dict[int, list[CmPrediction]] = {}
    for r in rows:
        if r.target_id:
            by_t.setdefault(r.target_id, []).append(r)
        elif r.video_id:
            by_v.setdefault(r.video_id, []).append(r)
    want = [s for s in subjects if by_t.get(s.target_id) or by_v.get(s.video_id)]
    points = await video_points(db, [s.video_id for s in want if s.video_id and s.published_at])
    gains: dict[tuple, Optional[tuple[float, float]]] = {}
    out = {}
    for s in want:
        mine = (by_t.get(s.target_id) or []) + (by_v.get(s.video_id) or [])
        stages = {r.stage for r in mine}
        main = "pre" if "pre" in stages else "backtest" if "backtest" in stages else "early"
        latest = _latest([r for r in mine if r.stage == main])
        revised = _latest([r for r in mine if r.stage == "early"]) if main != "early" else {}
        head = max(latest.values(), key=lambda r: (r.made_at, r.id or 0))
        kpis = []
        for (h, metric), r in sorted(latest.items(), key=lambda kv: (kv[0][0], METRICS.index(kv[0][1]))):
            actual = None
            if s.published_at is not None and s.published_at + timedelta(hours=h) <= now:
                if metric == "followers":
                    gk = (s.platform, s.account_id, s.published_at, h)
                    if gk not in gains:
                        gains[gk] = await followers_gain(db, s.platform, s.account_id, s.published_at, h, now)
                    got = gains[gk]
                    if got is not None:
                        actual = {"value": got[0], "age_h": got[1], "source": "cm_compte"}
                elif s.video_id:
                    got = value_at(s.published_at, h, points.get(s.video_id, []), metric)
                    if got is not None:
                        actual = {"value": got[0], "age_h": got[1], "source": "cm"}
            if actual is None and r.observed is not None:
                actual = {"value": r.observed, "age_h": r.observed_age_h, "source": r.observed_source}
            rv = revised.get((h, metric))
            kpis.append({"horizon_h": h, "metric": metric, "low": r.low, "mid": r.mid, "high": r.high,
                         "revised": ({"low": rv.low, "mid": rv.mid, "high": rv.high, "made_at": _iso(rv.made_at)}
                                     if rv is not None else None),
                         "actual": actual,
                         "hit": (r.low <= actual["value"] <= r.high) if actual is not None else None})
        out[s.key] = {"stage": main, "made_at": _iso(head.made_at), "as_of": _iso(head.as_of),
                      "source": head.source, "model": head.model, "note": head.note, "kpis": kpis}
    return out


def row_out(r: CmPrediction) -> dict:
    return {"id": r.id, "target_id": r.target_id, "video_id": r.video_id, "platform": r.platform,
            "account_id": r.account_id, "stage": r.stage, "horizon_h": r.horizon_h, "metric": r.metric,
            "low": r.low, "mid": r.mid, "high": r.high, "as_of": _iso(r.as_of), "made_at": _iso(r.made_at),
            "source": r.source, "model": r.model, "note": r.note, "basis": r.basis,
            "observed": ({"value": r.observed, "age_h": r.observed_age_h, "source": r.observed_source}
                         if r.observed is not None else None)}


async def subjects_for_targets(db: AsyncSession, targets: list[CmTarget]) -> list[Subject]:
    """Sujets des publications données, avec leur vidéo relevée si elle existe."""
    ids = [t.id for t in targets]
    vids = dict((await db.execute(select(CmVideo.target_id, CmVideo.id).where(CmVideo.target_id.in_(ids)))).all()) if ids else {}
    pub = dict((await db.execute(select(CmVideo.id, CmVideo.published_at).where(CmVideo.id.in_(list(vids.values()))))).all()) if vids else {}
    out = []
    for t in targets:
        vid = vids.get(t.id)
        out.append(Subject(key=f"t{t.id}", target_id=t.id, video_id=vid, platform=t.platform, account_id=t.account_id,
                           published_at=pub.get(vid) or t.published_at))
    return out


def subject_for_video(v: CmVideo) -> Subject:
    return Subject(key=f"v{v.id}", target_id=v.target_id, video_id=v.id, platform=v.platform,
                   account_id=v.account_id, published_at=v.published_at)


__all__ = ["HORIZONS", "METRICS", "STAGES", "PredictionError", "Subject", "add", "check_timing", "clean_kpis",
           "followers_gain", "forecasts", "load", "purge", "record_snapshot", "row_out", "snapshot_step",
           "subject_for_video", "subjects_for_targets", "value_at"]
