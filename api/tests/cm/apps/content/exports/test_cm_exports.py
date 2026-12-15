"""cm.chapote.fr : import des exports TikTok Studio (cm/apps/content/exports/service.py, cm/apps/content/exports/router.py).

Lecture des fichiers (dates sans année, « undefined », feuilles ignorées) sans base ; enregistrement, priorité de
l'API sur l'export et entonnoir sur une vraie base jetable.
"""
import io
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import Workbook
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import STATS_EXPORT, CmAccountStat, CmExportDay, CmVideo
from src.cm.apps.content.exports import service as cm_exports
from src.services import cm_service as cm

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)

FR_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


def _fr(d: date) -> str:
    return f"{d.day} {FR_MONTHS[d.month - 1]}"


def _xlsx(title: str, rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


# Vrai identifiant de vidéo TikTok : ses 32 bits de poids fort sont l'heure de publication (22/11/2026 22:52:10 UTC).
REAL_VIDEO_ID = "7711132447085317408"


def _video_id(last: date) -> str:
    """Identifiant d'une vidéo publiée 3 jours avant `last` à 22:52:10 UTC (la « Post time » de l'export). Relatif à
    `last` : un identifiant fixe sort de la fenêtre « 7 derniers jours » des statistiques quelques jours plus tard."""
    posted = datetime.combine(last - timedelta(days=3), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=22, minutes=52, seconds=10)
    return str((int(posted.timestamp()) << 32) | (int(REAL_VIDEO_ID) & 0xFFFFFFFF))


def _exports(last: date, n: int = 5, start_followers: int = 10) -> dict[str, bytes]:
    """Les 4 exports de TikTok Studio (même forme que les vrais), sur `n` jours finissant à `last`."""
    days = [last - timedelta(days=n - 1 - i) for i in range(n)]
    overview = [["Date", "Video Views", "Profile Views", "Likes", "Comments", "Shares"]]
    followers = [["Date", "Followers", "Difference in followers from previous day"]]
    viewers = [["Date", "Total Viewers", "New Viewers", "Returning Viewers"]]
    f = start_followers
    for i, d in enumerate(days):
        overview.append([_fr(d), str(1000 * (i + 1)), str(4 * (i + 1)), str(50 * (i + 1)), "1", "2"])
        f += i + 1
        followers.append([_fr(d), str(f), str(i + 1)])
        viewers.append([_fr(d), str(900 * (i + 1)), str(800 * (i + 1)), str(100 * (i + 1))])
    content = [["Time", "Video title", "Video link", "Post time", "Total likes", "Total comments", "Total shares",
                "Total views"],
               [_fr(last), "Le vol du bourdon 🎻", f"https://www.tiktok.com/@ghost.test/video/{_video_id(last)}",
                _fr(last - timedelta(days=3)), "2100", "26", "278", "24000"],
               [_fr(last), "Sans lien", "", _fr(last), "1", "0", "0", "10"]]
    return {
        "Overview.zip": _zip({"Overview.xlsx": _xlsx("Overview", overview)}),
        "Followers.zip": _zip({"FollowerHistory.xlsx": _xlsx("FollowerHistory", followers),
                               "FollowerGender.xlsx": _xlsx("FollowerGender", [["Gender", "Distribution"],
                                                                               ["Female", "0.59"]])}),
        "Viewers.zip": _zip({"Viewers.xlsx": _xlsx("Viewers", viewers)}),
        "Content.xlsx": _xlsx("Content", content),
    }


# --------------------------------------------------------------------------
# Lecture (sans base)
# --------------------------------------------------------------------------

def test_dates_without_year_go_back_from_today():
    cells = ["30 décembre", "31 décembre", "1 janvier", "2 janvier"]
    assert cm_exports.resolve_dates(cells, date(2027, 1, 2)) == [
        date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]
    # Un an de lignes : la première tombe un an avant la dernière.
    days = [date(2025, 11, 29) + timedelta(days=i) for i in range(365)]
    assert cm_exports.resolve_dates([_fr(d) for d in days], date(2026, 11, 29)) == days
    # Lignes horaires (même jour répété), dates complètes, anglais, illisible.
    assert cm_exports.resolve_dates(["22 novembre", "22 novembre"], date(2026, 11, 29)) == [date(2026, 11, 22)] * 2
    assert cm_exports.resolve_dates(["2026-11-22", "22/11/2026", "November 22", "nimp"], date(2026, 11, 29)) == [
        date(2026, 11, 22), date(2026, 11, 22), date(2026, 11, 22), None]


def test_parse_reads_the_four_exports_and_ignores_the_rest():
    last = date(2026, 11, 28)
    p = cm_exports.parse_files(list(_exports(last).items()), today=date(2026, 11, 29))
    assert sorted(s["kind"] for s in p.sheets) == ["content", "followers", "overview", "viewers"]
    assert p.ignored == ["FollowerGender"]
    assert sorted(p.days) == [last - timedelta(days=i) for i in range(4, -1, -1)]
    assert p.days[last] == {"views": 5000, "profile_views": 20, "likes": 250, "comments": 1, "shares": 2,
                            "followers": 25, "followers_gained": 5, "viewers": 4500, "new_viewers": 4000,
                            "returning_viewers": 500}
    [v] = p.videos                                          # la ligne sans lien est écartée
    assert v["external_id"] == _video_id(last) and v["views"] == 24000 and v["shares"] == 278
    assert v["published_at"] == datetime(2026, 11, 25, 22, 52, 10)     # heure tirée de l'identifiant TikTok
    assert cm_exports.video_time(REAL_VIDEO_ID) == datetime(2026, 11, 22, 22, 52, 10)


def test_parse_csv_undefined_and_refusals():
    csv = "Date;Followers;Difference in followers from previous day\n1 novembre;undefined;0\n2 novembre;1 204;3\n"
    p = cm_exports.parse_files([("FollowerHistory.csv", csv.encode())], today=date(2026, 11, 29))
    assert p.days == {date(2026, 11, 1): {"followers_gained": 0}, date(2026, 11, 2): {"followers": 1204,
                                                                                       "followers_gained": 3}}
    with pytest.raises(cm_exports.ExportError, match="Rien de reconnu"):
        cm_exports.parse_files([("g.xlsx", _xlsx("Genre", [["Gender", "Distribution"], ["Male", "1"]]))])
    with pytest.raises(cm_exports.ExportError, match="classeur"):
        cm_exports.parse_files([("x.xlsx", b"pas un classeur")])
    with pytest.raises(cm_exports.ExportError, match=".zip de TikTok Studio"):
        cm_exports.parse_files([("photo.png", b"\x89PNG")])


# --------------------------------------------------------------------------
# Enregistrement (vraie base)
# --------------------------------------------------------------------------

async def _post(h, acc_id, files: dict[str, bytes]):
    return await h.post(f"/api/cm/accounts/tiktok/{acc_id}/export",
                        files=[("files", (name, data, "application/octet-stream")) for name, data in files.items()])


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_import_fills_stats_videos_and_funnel(pg_session, cmenv, tiktok):
    me = await _user(pg_session, "export@t.dev")
    other = await _user(pg_session, "autre-export@t.dev")
    acc = await _account(pg_session, owner=me, open_id="ex1", display_name="ghost.test")
    foreign = await _account(pg_session, owner=other, open_id="ex2")
    await pg_session.commit()
    last = utcnow().date() - timedelta(days=1)
    async with Client(pg_session) as c:
        h = c.as_(me)
        # Sans export : statistiques TikTok pas autorisées → « — ».
        assert (await h.get("/api/cm/accounts")).json()[0]["stats_available"] is False
        r = await _post(h, acc.id, _exports(last))
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["days"] == 5 and out["snapshots"] == 5 and out["videos"] == 1
        assert out["last_day"] == last.isoformat() and out["ignored"] == ["FollowerGender"]
        assert out["account"]["stats_available"] is True
        assert out["account"]["stats"]["followers"] == 25 and out["account"]["stats"]["source"] == "export"
        assert out["account"]["stats"]["views"] == 15000            # vues cumulées : 1000 + … + 5000

        st = (await h.get("/api/cm/stats?days=7")).json()
        assert st["totals"]["followers"] == 25 and st["totals"]["views"] == 24000   # vidéos publiées dans la période

        f = (await h.get("/api/cm/stats/funnel?days=7")).json()
        assert f["totals"]["views"] == 15000 and f["totals"]["profile_views"] == 60
        assert f["totals"]["followers_gained"] == 15 and f["totals"]["returning_viewers"] == 1500
        assert f["accounts"][0]["name"] == "ghost.test" and f["accounts"][0]["followers"] == 25
        assert len(f["series"]) == 5

        # Ré-import : les jours sont remplacés, pas doublés.
        r = await _post(h, acc.id, _exports(last, start_followers=100))
        assert r.status_code == 200 and r.json()["account"]["stats"]["followers"] == 115
        assert len((await pg_session.execute(select(CmExportDay).where(CmExportDay.account_id == acc.id))).all()) == 5

        # Compte d'un autre espace : introuvable ; fichier illisible : refusé.
        assert (await _post(h, foreign.id, _exports(last))).status_code == 404
        r = await _post(h, acc.id, {"genre.xlsx": _xlsx("Genre", [["Gender", "Distribution"]])})
        assert r.status_code == 400 and "Rien de reconnu" in r.json()["detail"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_api_always_wins_over_export(pg_session, cmenv, tiktok):
    me = await _user(pg_session, "priorite@t.dev")
    acc = await _account(pg_session, owner=me, open_id="pr1")
    today = utcnow().date()
    last = today - timedelta(days=1)
    # L'API a déjà relevé avant-hier (abonnés seulement) et une vidéo.
    pg_session.add(CmAccountStat(platform="tiktok", account_id=acc.id, day=last - timedelta(days=1), followers=999))
    pg_session.add(CmVideo(platform="tiktok", account_id=acc.id, external_id=_video_id(last), views=50000,
                           stats_updated_at=utcnow()))
    await pg_session.commit()
    async with Client(pg_session) as c:
        out = (await _post(c.as_(me), acc.id, _exports(last))).json()
    assert out["videos"] == 0 and out["videos_kept"] == 1
    rows = {r.day: r for r in (await pg_session.execute(select(CmAccountStat).where(
        CmAccountStat.account_id == acc.id))).scalars()}
    api_day = rows[last - timedelta(days=1)]
    assert api_day.followers == 999 and api_day.views == 10000        # abonnés de l'API gardés, vues complétées
    assert rows[last].source == STATS_EXPORT and rows[last].followers == 25
    video = (await pg_session.execute(select(CmVideo).where(CmVideo.account_id == acc.id))).scalar_one()
    assert video.views == 50000 and video.stats_source is None

    # Relevé d'aujourd'hui sans chiffres (statistiques pas autorisées) : les chiffres importés sont repris.
    row = await cm.save_snapshot(pg_session, "tiktok", acc.id, error="Statistiques TikTok pas encore autorisées")
    assert (row.followers, row.views, row.source) == (25, 15000, STATS_EXPORT)
    # Abonnés seulement par l'API : ils remplacent ceux de l'export, les vues de l'export restent.
    row = await cm.save_snapshot(pg_session, "tiktok", acc.id, followers=30)
    assert (row.followers, row.views, row.source) == (30, 15000, STATS_EXPORT)
    # L'API donne tout : le relevé redevient celui de l'API.
    row = await cm.save_snapshot(pg_session, "tiktok", acc.id, followers=31, views=20000, likes=900, videos=3)
    assert (row.followers, row.views, row.likes, row.source) == (31, 20000, 900, None)
    await pg_session.commit()

    # Vidéo importée puis relevée par l'API : l'API remplace l'export.
    v = await cm.upsert_video(pg_session, "tiktok", acc.id, "7712238390141259041", views=10)
    v.stats_source = STATS_EXPORT
    await pg_session.commit()
    v = await cm.upsert_video(pg_session, "tiktok", acc.id, "7712238390141259041", views=12, likes=1)
    assert v.views == 12 and v.stats_source is None
