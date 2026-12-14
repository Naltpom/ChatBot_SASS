"""cm.chapote.fr : import des exports TikTok Studio (Statistiques → « Télécharger les données »).

Tant que l'API TikTok ne donne pas les statistiques d'un compte (accès pas encore validé par TikTok), la personne
télécharge les exports de TikTok Studio et les dépose ici. On lit :

- Overview.xlsx         Date, Video Views, Profile Views, Likes, Comments, Shares        (chiffres du jour)
- FollowerHistory.xlsx  Date, Followers, Difference in followers from previous day       (abonnés en fin de jour)
- Viewers.xlsx          Date, Total Viewers, New Viewers, Returning Viewers              (spectateurs du jour)
- Content.xlsx          Time, Video title, Video link, Post time, Total likes/comments/shares/views (par vidéo)

Les autres feuilles (FollowerActivity, FollowerGender, FollowerTopTerritories) sont ignorées. On accepte le .zip
tel que TikTok le donne, les .xlsx ou des .csv, plusieurs à la fois.

Dates : TikTok écrit « 22 novembre » (langue de l'interface) SANS l'année. Les lignes vont du plus ancien au plus
récent : la dernière est le jour connu le plus récent (au plus demain, décalage horaire), et on remonte en donnant à
chaque ligne la date la plus récente qui tombe ce jour-là sans dépasser la ligne suivante.

Priorité : l'API gagne toujours. Un import remplit les relevés (CmAccountStat) et les vidéos (CmVideo) seulement là
où l'API n'a pas donné de chiffre ; un relevé de l'API remplace ensuite les chiffres de l'export
(cm_service.save_snapshot / upsert_video). Visites du profil et spectateurs : l'API ne les donne pas, ils restent
dans CmExportDay (entonnoir vues → profil → abonnés de la page Stats).
"""
import asyncio
import csv
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.cm import STATS_EXPORT, CmAccountStat, CmExportDay, CmVideo, CmTarget

MAX_FILE_BYTES = 8 * 1024 * 1024        # un fichier envoyé (zip compris)
MAX_FILES = 12
MAX_ZIP_ENTRIES = 20
MAX_ENTRY_BYTES = 20 * 1024 * 1024      # une feuille décompressée
MAX_ROWS = 4000                         # lignes lues par feuille (un an = 366, une activité horaire = 8 784… tronquée)

MONTHS = {
    # français
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2, "mars": 3, "avril": 4, "avr": 4, "mai": 5,
    "juin": 6, "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9, "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11, "decembre": 12, "dec": 12,
    # anglais
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
    "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9,
    "october": 10, "november": 11, "december": 12,
}

# Colonnes reconnues (en-têtes normalisés : minuscules, sans accents ni ponctuation).
DAILY_COLUMNS = {
    "video views": "views", "vues des videos": "views", "vues de videos": "views",
    "profile views": "profile_views", "vues du profil": "profile_views",
    "likes": "likes", "mentions j aime": "likes", "j aime": "likes",
    "comments": "comments", "commentaires": "comments",
    "shares": "shares", "partages": "shares",
    "followers": "followers", "abonnes": "followers",
    "difference in followers from previous day": "followers_gained",
    "difference d abonnes par rapport a la veille": "followers_gained",
    "total viewers": "viewers", "spectateurs": "viewers", "total des spectateurs": "viewers",
    "new viewers": "new_viewers", "nouveaux spectateurs": "new_viewers",
    "returning viewers": "returning_viewers", "spectateurs recurrents": "returning_viewers",
}
CONTENT_COLUMNS = {
    "time": "time", "video title": "title", "titre de la video": "title",
    "video link": "url", "lien de la video": "url", "post time": "posted", "date de publication": "posted",
    "total likes": "likes", "total comments": "comments", "total shares": "shares", "total views": "views",
}
COLUMNS = {**DAILY_COLUMNS, **CONTENT_COLUMNS}
DAY_FIELDS = ("views", "profile_views", "likes", "comments", "shares", "followers", "followers_gained",
              "viewers", "new_viewers", "returning_viewers")
KIND_LABEL = {"overview": "Vue d'ensemble", "followers": "Abonnés", "viewers": "Spectateurs", "content": "Contenu"}
VIDEO_ID_RE = re.compile(r"/video/(\d{6,25})")


class ExportError(ValueError):
    """Fichier illisible ou sans rien de reconnu : message montré tel quel."""


@dataclass
class Parsed:
    days: dict = field(default_factory=dict)        # date -> {champ: valeur}
    videos: list = field(default_factory=list)      # dicts : external_id, title, url, published_at, chiffres
    sheets: list = field(default_factory=list)      # [{"file", "kind", "rows"}] lues
    ignored: list = field(default_factory=list)     # noms de feuilles / fichiers non pris


# --------------------------------------------------------------------------
# Lecture des fichiers
# --------------------------------------------------------------------------

def _norm(text) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tables(name: str, data: bytes) -> Iterable[tuple[str, list[list]]]:
    """(nom, lignes) de chaque feuille d'un fichier .zip / .xlsx / .csv."""
    low = name.lower()
    if low.endswith(".zip"):
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as e:
            raise ExportError(f"« {name} » n'est pas un .zip lisible.") from e
        entries = [i for i in zf.infolist() if not i.is_dir()][:MAX_ZIP_ENTRIES]
        for info in entries:
            inner = info.filename.rsplit("/", 1)[-1]
            if not inner.lower().endswith((".xlsx", ".csv")) or inner.startswith((".", "~")):
                continue
            if info.file_size > MAX_ENTRY_BYTES:
                raise ExportError(f"« {inner} » est trop gros pour un export TikTok Studio.")
            yield from _tables(inner, zf.read(info))
        return
    if low.endswith(".xlsx"):
        # Un .xlsx est un zip : openpyxl décompresse ses parties sans borne, d'où la somme vérifiée d'abord.
        try:
            unpacked = sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist())
        except zipfile.BadZipFile as e:
            raise ExportError(f"« {name} » n'est pas un classeur Excel lisible.") from e
        if unpacked > MAX_ENTRY_BYTES:
            raise ExportError(f"« {name} » est trop gros pour un export TikTok Studio.")
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:     # fichier abîmé ou pas un classeur : openpyxl lève des erreurs variées
            raise ExportError(f"« {name} » n'est pas un classeur Excel lisible.") from e
        try:
            for ws in wb.worksheets:
                rows = []
                for r in ws.iter_rows(values_only=True):
                    rows.append(list(r))
                    if len(rows) > MAX_ROWS:
                        break
                yield (ws.title if len(wb.worksheets) > 1 else name.rsplit(".", 1)[0]), rows
        finally:
            wb.close()
        return
    if low.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        first = text.split("\n", 1)[0]
        delim = ";" if first.count(";") > first.count(",") else ("\t" if "\t" in first else ",")
        rows = []
        for r in csv.reader(io.StringIO(text), delimiter=delim):
            rows.append(r)
            if len(rows) > MAX_ROWS:
                break
        yield name.rsplit(".", 1)[0], rows
        return
    raise ExportError(f"« {name} » : déposez le .zip de TikTok Studio, ou ses fichiers .xlsx ou .csv.")


def _int(v) -> Optional[int]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip().replace(" ", "").replace("\xa0", "").replace(" ", "")
    if s.lower() in ("", "undefined", "null", "none", "nan", "-", "--"):
        return None
    s = s.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    try:
        return int(float(s))
    except ValueError:
        return None


def _date_parts(v) -> Optional[tuple[Optional[int], int, int]]:
    """(année ou None, mois, jour) d'une cellule de date : date Excel, ISO, JJ/MM/AAAA, « 22 novembre »,
    « November 22 », « 22 nov. 2026 »."""
    if isinstance(v, datetime):
        return v.year, v.month, v.day
    if isinstance(v, date):
        return v.year, v.month, v.day
    s = _norm(v)
    if not s:
        return None
    m = re.fullmatch(r"(\d{4}) (\d{1,2}) (\d{1,2})(?: .*)?", s)         # 2026-11-22 (et heure éventuelle)
    if m:
        return int(m[1]), int(m[2]), int(m[3])
    m = re.fullmatch(r"(\d{1,2}) (\d{1,2}) (\d{4})", s)                  # 22/11/2026
    if m:
        return int(m[3]), int(m[2]), int(m[1])
    words = s.split()
    month = next((MONTHS[w] for w in words if w in MONTHS), None)
    nums = [int(w) for w in words if w.isdigit()]
    if month is None or not nums:
        return None
    dayn = next((n for n in nums if 1 <= n <= 31), None)
    year = next((n for n in nums if n >= 1000), None)
    return (year, month, dayn) if dayn else None


def _latest_on_or_before(month: int, day: int, ref: date) -> Optional[date]:
    for year in range(ref.year, ref.year - 9, -1):      # 29 février : remonte jusqu'à une année bissextile
        try:
            d = date(year, month, day)
        except ValueError:
            continue
        if d <= ref:
            return d
    return None


def _resolve(parts: Optional[tuple], ref: date) -> Optional[date]:
    if parts is None:
        return None
    year, month, day = parts
    if year is not None:
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return _latest_on_or_before(month, day, ref)


def resolve_dates(cells: list, today: date) -> list[Optional[date]]:
    """Dates d'une colonne (du plus ancien au plus récent, éventuellement répétées) : la dernière au plus demain,
    chacune au plus la suivante."""
    out: list[Optional[date]] = [None] * len(cells)
    ref = today + timedelta(days=1)
    for i in range(len(cells) - 1, -1, -1):
        d = _resolve(_date_parts(cells[i]), ref)
        out[i] = d
        if d is not None:
            ref = d
    return out


def _header(rows: list[list], columns: dict) -> tuple[int, dict]:
    """(index de la ligne d'en-tête, {champ: colonne}) parmi les 5 premières lignes."""
    for i, row in enumerate(rows[:5]):
        found = {}
        for j, cell in enumerate(row):
            key = columns.get(_norm(cell))
            if key and key not in found:
                found[key] = j
        date_col = next((j for j, cell in enumerate(row) if _norm(cell) in ("date", "jour")), None)
        if date_col is not None:
            found.setdefault("date", date_col)
        if len(found) >= 2:
            return i, found
    return -1, {}


def _kind(cols: dict) -> Optional[str]:
    if "url" in cols and ("views" in cols or "likes" in cols):
        return "content"
    if "date" not in cols:
        return None
    if "profile_views" in cols or "views" in cols:
        return "overview"
    if "viewers" in cols or "new_viewers" in cols:
        return "viewers"
    if "followers" in cols or "followers_gained" in cols:
        return "followers"
    return None


def video_time(external_id: str) -> Optional[datetime]:
    """Heure de publication d'une vidéo TikTok, inscrite dans son identifiant (32 bits de poids fort = secondes)."""
    try:
        ts = int(external_id) >> 32
    except ValueError:
        return None
    if not 1_450_000_000 <= ts <= utcnow().timestamp() + 86400:     # 2016 → demain
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)


def parse_files(files: list[tuple[str, bytes]], today: Optional[date] = None) -> Parsed:
    today = today or utcnow().date()
    out = Parsed()
    if not files:
        raise ExportError("Aucun fichier reçu.")
    if len(files) > MAX_FILES:
        raise ExportError(f"{MAX_FILES} fichiers au plus à la fois.")
    for name, data in files:
        if len(data) > MAX_FILE_BYTES:
            raise ExportError(f"« {name} » dépasse {MAX_FILE_BYTES // (1024 * 1024)} Mo.")
        for sheet, rows in _tables(name, data):
            head, cols = _header(rows, COLUMNS)
            kind = _kind(cols) if head >= 0 else None
            if kind is None:
                out.ignored.append(sheet)
                continue
            body = [r for r in rows[head + 1:] if any(c not in (None, "") for c in r)]
            n = _content(out, cols, body, today) if kind == "content" else _daily(out, cols, body, today)
            out.sheets.append({"file": sheet, "kind": kind, "rows": n})
    if not out.sheets:
        names = ", ".join(out.ignored) or "aucune feuille"
        raise ExportError("Rien de reconnu dans ces fichiers (" + names + ") : déposez les exports de TikTok Studio "
                          "(Vue d'ensemble, Contenu, Spectateurs, Abonnés).")
    return out


def _cell(row: list, j: Optional[int]):
    return row[j] if j is not None and j < len(row) else None


def _daily(out: Parsed, cols: dict, body: list[list], today: date) -> int:
    dates = resolve_dates([_cell(r, cols["date"]) for r in body], today)
    n = 0
    for row, day in zip(body, dates):
        if day is None:
            continue
        vals = {f: _int(_cell(row, cols.get(f))) for f in DAY_FIELDS if f in cols}
        vals = {k: v for k, v in vals.items() if v is not None}
        if vals:
            out.days.setdefault(day, {}).update(vals)
            n += 1
    return n


def _content(out: Parsed, cols: dict, body: list[list], today: date) -> int:
    exported = resolve_dates([_cell(r, cols.get("time")) for r in body], today) if "time" in cols else [None] * len(body)
    n = 0
    for row, exp in zip(body, exported):
        url = str(_cell(row, cols.get("url")) or "").strip()
        m = VIDEO_ID_RE.search(url)
        if not m:
            continue
        ext = m[1]
        posted = video_time(ext)
        if posted is None and "posted" in cols:
            d = _resolve(_date_parts(_cell(row, cols["posted"])), exp or today + timedelta(days=1))
            posted = datetime(d.year, d.month, d.day, 12) if d else None
        title = _cell(row, cols.get("title"))
        out.videos.append({
            "external_id": ext, "url": url[:1000], "title": str(title).strip()[:5000] if title else None,
            "published_at": posted,
            **{f: _int(_cell(row, cols.get(f))) for f in ("views", "likes", "comments", "shares")},
        })
        n += 1
    return n


# --------------------------------------------------------------------------
# Enregistrement
# --------------------------------------------------------------------------

async def import_files(db: AsyncSession, platform: str, account_id: int, files: list[tuple[str, bytes]]) -> dict:
    parsed = await asyncio.to_thread(parse_files, files)
    existing = {r.day: r for r in (await db.execute(select(CmExportDay).where(
        CmExportDay.platform == platform, CmExportDay.account_id == account_id,
        CmExportDay.day.in_(list(parsed.days))))).scalars()} if parsed.days else {}
    now = utcnow()
    for day, vals in parsed.days.items():
        row = existing.get(day)
        if row is None:
            row = CmExportDay(platform=platform, account_id=account_id, day=day)
            db.add(row)
        for k, v in vals.items():
            setattr(row, k, v)
        row.updated_at = now
    await db.flush()
    filled = await _fill_snapshots(db, platform, account_id) if parsed.days else 0
    videos = await _fill_videos(db, platform, account_id, parsed.videos)
    await db.commit()
    days = sorted(parsed.days)
    return {
        "sheets": [{**s, "label": KIND_LABEL[s["kind"]]} for s in parsed.sheets],
        "ignored": parsed.ignored,
        "first_day": days[0].isoformat() if days else None,
        "last_day": days[-1].isoformat() if days else None,
        "days": len(days), "snapshots": filled, "videos": videos["added"] + videos["updated"],
        "videos_kept": videos["kept"],
    }


async def _fill_snapshots(db: AsyncSession, platform: str, account_id: int) -> int:
    """Relevés jour par jour reconstitués depuis TOUS les jours importés : abonnés (total du jour), vues et j'aime
    cumulés depuis le premier jour importé où le compte a une activité. Un chiffre de l'API n'est jamais remplacé."""
    days = (await db.execute(select(CmExportDay).where(
        CmExportDay.platform == platform, CmExportDay.account_id == account_id).order_by(CmExportDay.day))).scalars().all()
    stats = {r.day: r for r in (await db.execute(select(CmAccountStat).where(
        CmAccountStat.platform == platform, CmAccountStat.account_id == account_id))).scalars()}
    views = likes = None
    filled = 0
    for d in days:
        active = any((getattr(d, f) or 0) > 0 for f in ("views", "likes", "profile_views")) or d.followers is not None
        if views is None and not active:
            continue                       # jours d'avant la création du compte (l'export couvre un an)
        if d.views is not None:
            views = (views or 0) + d.views
        if d.likes is not None:
            likes = (likes or 0) + d.likes
        vals = {"followers": d.followers, "views": views, "likes": likes}
        row = stats.get(d.day)
        if row is None:
            row = CmAccountStat(platform=platform, account_id=account_id, day=d.day, source=STATS_EXPORT)
            db.add(row)
            stats[d.day] = row
        changed = False
        for k, v in vals.items():
            if v is None:
                continue
            # Relevé de l'API : on ne complète que les chiffres qu'elle n'a pas donnés.
            if row.source != STATS_EXPORT and getattr(row, k) is not None:
                continue
            setattr(row, k, v)
            changed = True
        if changed:
            row.source = STATS_EXPORT
            row.updated_at = utcnow()
            filled += 1
    return filled


async def _fill_videos(db: AsyncSession, platform: str, account_id: int, videos: list[dict]) -> dict:
    counts = {"added": 0, "updated": 0, "kept": 0}
    if not videos:
        return counts
    rows = {r.external_id: r for r in (await db.execute(select(CmVideo).where(
        CmVideo.platform == platform, CmVideo.account_id == account_id,
        CmVideo.external_id.in_([v["external_id"] for v in videos])))).scalars()}
    now = utcnow()
    for v in videos:
        row = rows.get(v["external_id"])
        if row is None:
            target = (await db.execute(select(CmTarget.id).where(
                CmTarget.platform == platform, CmTarget.account_id == account_id,
                CmTarget.external_id == v["external_id"]).limit(1))).scalar_one_or_none()
            row = CmVideo(platform=platform, account_id=account_id, external_id=v["external_id"], target_id=target)
            db.add(row)
            rows[v["external_id"]] = row
            counts["added"] += 1
        for k in ("title", "url", "published_at"):
            if getattr(row, k) is None and v.get(k) is not None:
                setattr(row, k, v[k])
        if row.stats_updated_at is not None and row.stats_source != STATS_EXPORT:
            counts["kept"] += 1            # chiffres de l'API : gardés
            continue
        if row.id is not None:
            counts["updated"] += 1
        for k in ("views", "likes", "comments", "shares"):
            if v.get(k) is not None:
                setattr(row, k, v[k])
        row.stats_source = STATS_EXPORT
        row.stats_updated_at = now
    return counts


async def funnel(db: AsyncSession, accounts: list[tuple[str, int]], since: date) -> dict:
    """Entonnoir des jours importés depuis `since` (inclus) : par compte, au total et jour par jour."""
    keys = set(accounts)
    # Littéral gardé (contrat du registre, cm_exports:444) : les exports importés viennent de TikTok Studio seulement.
    ids = [a for p, a in accounts if p == "tiktok"]
    if not ids:
        return {"accounts": [], "totals": None, "series": []}
    rows = (await db.execute(select(CmExportDay).where(
        CmExportDay.platform == "tiktok", CmExportDay.account_id.in_(ids), CmExportDay.day >= since)
        .order_by(CmExportDay.day))).scalars().all()
    rows = [r for r in rows if (r.platform, r.account_id) in keys]
    fields = ("views", "profile_views", "followers_gained", "likes", "comments", "shares", "viewers",
              "new_viewers", "returning_viewers")

    def blank():
        return {f: None for f in fields}

    def add(acc: dict, r: CmExportDay):
        for f in fields:
            v = getattr(r, f)
            if v is not None:
                acc[f] = (acc[f] or 0) + v

    per, series, total = {}, {}, blank()
    # Jours d'avant la création du compte (l'export couvre un an, tout à zéro) : ni dans la période, ni dans la série.
    rows = [r for r in rows if r.followers is not None or any((getattr(r, f) or 0) > 0 for f in fields)]
    for r in rows:
        a = per.setdefault(r.account_id, {"id": r.account_id, "first_day": r.day, "last_day": r.day,
                                          "updated_at": r.updated_at, "followers": None, **blank()})
        add(a, r)
        a["last_day"] = max(a["last_day"], r.day)
        a["updated_at"] = max(a["updated_at"], r.updated_at)
        if r.followers is not None:
            a["followers"] = r.followers
        add(total, r)
        add(series.setdefault(r.day, {"day": r.day.isoformat(), **blank()}), r)
    out = []
    for a in per.values():
        out.append({**a, "first_day": a["first_day"].isoformat(), "last_day": a["last_day"].isoformat(),
                    "updated_at": a["updated_at"].isoformat() + "Z"})
    return {"accounts": out, "totals": total if rows else None, "series": [series[d] for d in sorted(series)]}
