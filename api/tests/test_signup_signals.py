"""Relevé anti-fraude des inscriptions (services/signup_signals.py) : score explicable et ses niveaux, préfixe et HMAC
de l'adresse, domaines jetables, pays des fuseaux, géolocalisation par base MMDB (services/geoip.py) et son repli,
relevé écrit sans l'adresse en clair, voisins du même sous-réseau et rafale, conservation et suppression avec le
compte. Relevé, conservation et cascade : vraie base jetable."""
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select
from starlette.requests import Request

from purge_helpers import close_user, make_user
from purge_helpers import fresh_pass, remote  # noqa: F401 — fixtures pytest
from src.core.config import settings
from src.core.time import utcnow
from src.models.signup_signal import SignupSignal
from src.models.user import UserRegister
from src.services import account_purge, auth_sessions, cm_jobs, geoip, signup_guard, signup_signals
from src.services.signup_guard import GuardResult

CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
          "Safari/537.36")
PUBLIC_IP = "81.2.69.160"
CLEAN = dict(captcha="verified", guard=None, unprotected=False, email="ana@gmail.com", subnet_accounts=1,
             recent_signups=0, ip_country="FR", tz="Europe/Paris", user_agent=CHROME)


def _score(**changes) -> signup_signals.Score:
    return signup_signals.score(**{**CLEAN, **changes})


def _codes(result: signup_signals.Score) -> list[tuple[str, int]]:
    return [(r["code"], r["points"]) for r in result.reasons]


# ------------------------------------------------------------------ score ---

def test_clean_signup_scores_zero():
    result = _score()
    assert (result.points, result.reasons, result.level) == (0, [], "low")


@pytest.mark.parametrize("changes, reason", [
    ({"guard": "signup_rejected"}, ("guard_would_reject", 3)),
    ({"guard": "captcha_failed", "captcha": "failed"}, ("guard_would_reject", 3)),
    ({"captcha": "failed"}, ("guard_would_reject", 3)),
    ({"captcha": "absent"}, ("no_captcha", 1)),
    ({"captcha": "unconfigured"}, ("no_captcha", 1)),
    ({"unprotected": True}, ("unprotected_client", 1)),
    ({"email": "ana@yopmail.com"}, ("disposable_email", 3)),
    ({"subnet_accounts": 2}, ("same_subnet", 1)),
    ({"subnet_accounts": 3}, ("same_subnet", 2)),
    ({"subnet_accounts": 7}, ("same_subnet", 2)),
    ({"recent_signups": 1}, ("burst", 1)),
    ({"ip_country": "US"}, ("geo_mismatch", 1)),
    ({"user_agent": "HeadlessChrome/131.0"}, ("automation_ua", 3)),
    ({"user_agent": None}, ("automation_ua", 3)),
])
def test_each_reason_gives_its_points_and_code(changes, reason):
    result = _score(**changes)
    assert _codes(result) == [reason] and result.points == reason[1]


def test_unprotected_client_replaces_no_captcha():
    assert _codes(_score(unprotected=True, captcha="absent")) == [("unprotected_client", 1)]
    assert _codes(_score(unprotected=True, captcha="unconfigured")) == [("unprotected_client", 1)]


def test_unknown_captcha_of_a_join_is_not_scored():
    assert _score(captcha=None).points == 0


def test_reasons_add_up():
    result = _score(guard="signup_rejected", captcha="absent", email="x@yopmail.com", subnet_accounts=3,
                    recent_signups=2, ip_country="US", user_agent="curl/8.4.0")
    assert [c for c, _ in _codes(result)] == ["guard_would_reject", "no_captcha", "disposable_email", "same_subnet",
                                              "burst", "geo_mismatch", "automation_ua"]
    assert (result.points, result.level) == (14, "suspect")


@pytest.mark.parametrize("points, level", [(0, "low"), (1, "low"), (2, "watch"), (3, "watch"), (4, "suspect"),
                                           (9, "suspect")])
def test_levels(points, level):
    assert signup_signals.level(points) == level


def test_geo_mismatch_needs_both_countries():
    assert _score(ip_country=None).points == 0
    assert _score(tz=None).points == 0
    assert _score(tz="Etc/UTC", ip_country="US").points == 0
    assert _score(tz="Europe/Brussels", ip_country="LU").points == 0
    assert _score(tz="Europe/Paris", ip_country="fr").points == 0


@pytest.mark.parametrize("ua", ["curl/8.4.0", "python-requests/2.31", "python-httpx/0.28.1", "Wget/1.21",
                                "Mozilla/5.0 (X11; Linux x86_64) HeadlessChrome/120.0 Safari/537.36",
                                "Go-http-client/2.0", "PostmanRuntime/7.36", "", "   "])
def test_automation_user_agents(ua):
    assert signup_signals.automation_ua(ua)


@pytest.mark.parametrize("ua", [CHROME, "okhttp/4.12.0", "Expo/1017 CFNetwork/1490 Darwin/23.2.0",
                                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                                "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"])
def test_real_clients_are_not_automation(ua):
    assert not signup_signals.automation_ua(ua)


@pytest.mark.parametrize("email, disposable", [("ana@yopmail.com", True), ("Ana@YOPMAIL.COM", True),
                                               ("ana@mx.yopmail.com", True), ("ana@gmail.com", False),
                                               ("ana@com", False), ("pas-une-adresse", False), (None, False)])
def test_disposable_domains(email, disposable):
    assert signup_signals.disposable_email(email) is disposable


def test_timezone_countries():
    assert "FR" in signup_signals.tz_countries("Europe/Paris")
    assert {"BE", "LU", "NL"} <= signup_signals.tz_countries("Europe/Brussels")
    assert signup_signals.tz_countries("Pas/Un_Fuseau") == frozenset()
    assert signup_signals.tz_countries(None) == frozenset()


# ------------------------------------------------------------------ adresses ---

@pytest.mark.parametrize("ip, prefix", [
    ("203.0.113.7", "203.0.113.x"),
    ("81.2.69.160", "81.2.69.x"),
    ("::ffff:81.2.69.160", "81.2.69.x"),
    ("2001:db8:abcd:12::1", "2001:db8:abcd::/48"),
    ("2a01:e0a:1f:3c40:aaaa::5", "2a01:e0a:1f::/48"),
    ("unknown", None),
    (None, None),
])
def test_display_prefix(ip, prefix):
    assert signup_signals.ip_prefix(ip) == prefix


def test_hashes_compare_without_the_address():
    same = signup_signals.subnet_hash("81.2.69.1")
    assert same == signup_signals.subnet_hash("81.2.69.254") != signup_signals.subnet_hash("81.2.70.1")
    assert signup_signals.subnet_hash("2001:db8:abcd:1::1") == signup_signals.subnet_hash("2001:db8:abcd:ffff::9")
    assert signup_signals.address_hash(PUBLIC_IP) == auth_sessions.ip_hash(PUBLIC_IP)
    assert signup_signals.address_hash("unknown") is None and signup_signals.subnet_hash("unknown") is None
    assert "81.2.69" not in same and len(same) == 64


def test_address_hash_matches_the_session_hash_of_the_raw_address():
    """Adresse IPv4 vue en IPv6 : l'empreinte reste celle de la valeur reçue, comme `user_sessions.ip_hash` ; seuls le
    préfixe et le sous-réseau la ramènent en IPv4."""
    mapped = "::ffff:81.2.69.160"
    assert signup_signals.address_hash(mapped) == auth_sessions.ip_hash(mapped) != auth_sessions.ip_hash(PUBLIC_IP)
    assert signup_signals.address_hash(f" {PUBLIC_IP} ") == auth_sessions.ip_hash(PUBLIC_IP)
    assert signup_signals.ip_prefix(mapped) == "81.2.69.x"
    assert signup_signals.subnet_hash(mapped) == signup_signals.subnet_hash(PUBLIC_IP)


def test_browser_and_system_apart():
    assert (auth_sessions.browser_name(CHROME), auth_sessions.system_name(CHROME)) == ("Chrome", "Windows")
    assert (auth_sessions.browser_name("okhttp/4.12.0"), auth_sessions.system_name("okhttp/4.12.0")) == (None, None)
    assert auth_sessions.device_label(CHROME) == "Chrome · Windows"


# ------------------------------------------------------------------ géolocalisation ---

@pytest.fixture
def fresh_geoip(monkeypatch):
    monkeypatch.setattr(geoip, "_readers", {})
    monkeypatch.setattr(geoip, "_warned", set())


def _geo_warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "src.services.geoip"]


@pytest.mark.parametrize("path", ["", "absent.mmdb"])
def test_missing_database_gives_none_and_warns_once(fresh_geoip, monkeypatch, tmp_path, caplog, path):
    monkeypatch.setattr(settings, "GEOIP_CITY_DB", str(tmp_path / path) if path else "")
    with caplog.at_level(logging.WARNING, logger="src.services.geoip"):
        assert geoip.lookup(PUBLIC_IP) is None
        assert geoip.lookup("8.8.8.8") is None
    assert len(_geo_warnings(caplog)) == 1


def test_unreadable_database_gives_none_and_warns_once(fresh_geoip, monkeypatch, tmp_path, caplog):
    broken = tmp_path / "broken.mmdb"
    broken.write_bytes(b"pas une base")
    monkeypatch.setattr(settings, "GEOIP_CITY_DB", str(broken))
    with caplog.at_level(logging.WARNING, logger="src.services.geoip"):
        assert geoip.lookup(PUBLIC_IP) is None
        assert geoip.lookup(PUBLIC_IP) is None
    assert len(_geo_warnings(caplog)) == 1


class FakeReader:
    def __init__(self):
        self.asked: list[str] = []

    def get(self, ip):
        self.asked.append(ip)
        return {"country": {"iso_code": "FR"}, "city": {"names": {"en": "Paris", "fr": "Paris"}}}


@pytest.fixture
def fake_db(fresh_geoip, monkeypatch, tmp_path):
    reader, opened = FakeReader(), []

    def open_database(path):
        opened.append(path)
        return reader
    monkeypatch.setattr(settings, "GEOIP_CITY_DB", str(tmp_path / "city.mmdb"))
    monkeypatch.setattr(geoip.maxminddb, "open_database", open_database)
    return reader, opened


def test_lookup_of_an_address_missing_from_the_database_gives_none(fake_db, monkeypatch):
    reader, _ = fake_db
    monkeypatch.setattr(reader, "get", lambda ip: None)
    assert geoip.lookup(PUBLIC_IP) is None


def test_lookup_reads_country_and_city(fake_db):
    reader, opened = fake_db
    assert geoip.lookup(PUBLIC_IP) == geoip.Place("FR", "Paris")
    assert geoip.lookup("::ffff:81.2.69.160") == geoip.Place("FR", "Paris")
    assert reader.asked == [PUBLIC_IP, PUBLIC_IP] and len(opened) == 1


@pytest.mark.parametrize("ip", ["10.0.0.1", "127.0.0.1", "192.168.1.5", "203.0.113.5", "::1", "fe80::1",
                                "unknown", None])
def test_private_or_invalid_address_is_not_looked_up(fake_db, ip):
    reader, _ = fake_db
    assert geoip.lookup(ip) is None and reader.asked == []


# ------------------------------------------------------------------ relevé (vraie base) ---

def _request(ip: str = PUBLIC_IP, ua: str | None = CHROME, app: str | None = "cm",
             lang: str | None = "fr-FR,fr;q=0.9") -> Request:
    headers = [(k.encode(), v.encode()) for k, v in (("user-agent", ua), ("x-chapote-app", app),
                                                      ("accept-language", lang)) if v is not None]
    return Request({"type": "http", "method": "POST", "path": "/api/auth/register", "headers": headers,
                    "client": (ip, 40000), "query_string": b""})


@pytest.fixture
def paris(monkeypatch):
    monkeypatch.setattr(signup_signals.geoip, "lookup",
                        lambda ip: geoip.Place("FR", "Paris") if ip == PUBLIC_IP else None)


@pytest.fixture
def clock(monkeypatch):
    now = {"at": utcnow()}
    monkeypatch.setattr(signup_signals, "utcnow", lambda: now["at"])
    return now


HUMAN_GUARD = GuardResult("enforce", None, "verified", 5000, ())


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_record_keeps_no_address_in_clear(pg_session, paris):
    db = pg_session
    user = await make_user(db, "ana@test.dev")
    context = {"tz": "Europe/Paris", "langs": ["fr-FR", "fr-FR", "en"], "origin": "register", "select_by": "btn"}
    row = await signup_signals.record(db, user, _request(), "signup", "email", HUMAN_GUARD, context)
    await db.commit()
    saved = (await db.execute(select(SignupSignal).where(SignupSignal.user_id == user.id))).scalar_one()
    assert saved.id == row.id
    assert (saved.kind, saved.method, saved.app, saved.ip_prefix, saved.country, saved.city) == (
        "signup", "email", "cm", "81.2.69.x", "FR", "Paris")
    assert (saved.user_agent, saved.langs, saved.accept_language, saved.tz, saved.origin, saved.select_by) == (
        CHROME, ["fr-FR", "en"], "fr-FR,fr;q=0.9", "Europe/Paris", "register", "btn")
    assert (saved.captcha, saved.guard, saved.elapsed_ms, saved.score, saved.reasons) == (
        "verified", None, 5000, 0, [])
    assert saved.ip_hash == auth_sessions.ip_hash(PUBLIC_IP) and saved.suspect_admin is None
    for column in SignupSignal.__table__.columns:
        assert PUBLIC_IP not in str(getattr(saved, column.name)), column.name


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_record_bounds_the_client_context(pg_session, paris):
    db = pg_session
    user = await make_user(db, "bob@test.dev")
    context = {"tz": "T" * 65, "langs": ["x" * 36, "", "de", "fr", "en", "es", "it", "pt"], "origin": "ailleurs",
               "select_by": "s" * 33}
    row = await signup_signals.record(db, user, _request(app="  CM-Mobile ", lang=None), "signup", "google",
                                      None, context, {"azp": "client-android.apps.googleusercontent.com"})
    assert (row.tz, row.origin, row.select_by, row.accept_language) == (None, None, None, None)
    assert row.langs == ["de", "fr", "en", "es", "it"] and row.app == "cm-mobile"
    assert row.azp == "client-android.apps.googleusercontent.com" and row.captcha is None


@pytest.mark.parametrize("app, recorded", [("cm", True), (" CM-Mobile ", True), ("music", False), (None, False),
                                           ("cm-web", False), ("", False)])
def test_signup_signal_only_for_cm_clients(app, recorded):
    assert signup_signals.records_signup(_request(app=app)) is recorded


def test_langs_stop_at_the_limit():
    many = [f"l{i}" for i in range(1000)] + ["fr"]
    assert signup_signals._langs(many) == ["l0", "l1", "l2", "l3", "l4"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_huge_duration_is_capped_in_the_signal(pg_session, paris, monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", None)
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", None)
    db = pg_session
    user = await make_user(db, "lent@test.dev")
    body = UserRegister(name="Lent", email="lent@test.dev", password="motdepasse-solide", website="", elapsed_ms=3e9)
    guard = await signup_guard.evaluate(body, "music", PUBLIC_IP)
    assert guard.elapsed_ms == 2**31 - 1
    await signup_signals.record(db, user, _request(), "signup", "email", guard)
    await db.commit()
    saved = (await db.execute(select(SignupSignal.elapsed_ms).where(SignupSignal.user_id == user.id))).scalar_one()
    assert saved == 2**31 - 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_record_of_an_unprotected_observe_client(pg_session, paris):
    db = pg_session
    user = await make_user(db, "cleo@yopmail.com")
    guard = GuardResult("observe", None, "absent", None, ("website", "elapsed_ms"))
    row = await signup_signals.record(db, user, _request(app=None, ua=None), "signup", "email", guard)
    assert [r["code"] for r in row.reasons] == ["unprotected_client", "disposable_email", "automation_ua"]
    assert (row.score, row.app, row.user_agent) == (7, None, None)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_same_subnet_counts_accounts_of_the_last_24_hours(pg_session, paris, clock):
    db = pg_session
    start = clock["at"]
    old = await make_user(db, "old@test.dev")
    clock["at"] = start - timedelta(hours=25)
    await signup_signals.record(db, old, _request("81.2.69.10"), "signup", "email", HUMAN_GUARD)
    elsewhere = await make_user(db, "elsewhere@test.dev")
    clock["at"] = start - timedelta(hours=2)
    await signup_signals.record(db, elsewhere, _request("81.2.70.10"), "signup", "email", HUMAN_GUARD)
    scores = []
    for i, ip in enumerate(("81.2.69.20", "81.2.69.30", "81.2.69.40")):
        user = await make_user(db, f"n{i}@test.dev")
        clock["at"] = start + timedelta(hours=i)
        row = await signup_signals.record(db, user, _request(ip), "signup", "email", HUMAN_GUARD)
        scores.append([(r["code"], r["points"]) for r in row.reasons])
    assert scores == [[], [("same_subnet", 1)], [("same_subnet", 2)]]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_join_signals_neither_count_nor_get_subnet_or_burst(pg_session, paris, clock):
    """Un relevé `join` (compte créé plus tôt) n'est pas une création : il ne compte pas pour les voisins ni la rafale
    des suivants, et n'est jamais noté `same_subnet` ni `burst`."""
    db = pg_session
    a, b, c, d = [await make_user(db, f"j{i}@test.dev") for i in range(4)]
    await signup_signals.record(db, a, _request("81.2.69.10"), "join", "email", None)
    await signup_signals.record(db, b, _request("81.2.69.11"), "join", "google", None)
    created = await signup_signals.record(db, c, _request("81.2.69.12"), "signup", "email", HUMAN_GUARD)
    assert [r["code"] for r in created.reasons] == []
    joined = await signup_signals.record(db, d, _request("81.2.69.13"), "join", "email", None)
    assert [r["code"] for r in joined.reasons] == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_burst_when_another_account_was_created_within_two_minutes(pg_session, paris, clock):
    db = pg_session
    start = clock["at"]
    first, second, third = [await make_user(db, f"b{i}@test.dev") for i in range(3)]
    a = await signup_signals.record(db, first, _request("81.2.1.1"), "signup", "google", None)
    clock["at"] = start + timedelta(seconds=60)
    b = await signup_signals.record(db, second, _request("81.3.1.1"), "signup", "google", None)
    clock["at"] = start + timedelta(minutes=5)
    c = await signup_signals.record(db, third, _request("81.4.1.1"), "signup", "google", None)
    assert ["burst" in [r["code"] for r in row.reasons] for row in (a, b, c)] == [False, True, False]


# ------------------------------------------------------------------ conservation ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_housekeeping_deletes_signals_older_than_the_retention(pg_session, paris, clock, remote, monkeypatch):
    db = pg_session
    start = clock["at"]
    kept_user, gone_user = await make_user(db, "kept@test.dev"), await make_user(db, "gone@test.dev")
    clock["at"] = start - timedelta(days=179)
    await signup_signals.record(db, kept_user, _request(), "signup", "email", HUMAN_GUARD)
    clock["at"] = start - timedelta(days=181)
    await signup_signals.record(db, gone_user, _request(), "join", "email", None)
    await db.commit()
    clock["at"] = start
    assert settings.SIGNUP_SIGNALS_RETENTION_DAYS == 180
    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(db)
    left = (await db.execute(select(SignupSignal.user_id))).scalars().all()
    assert left == [kept_user.id]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purged_account_takes_its_signal_along(pg_session, paris, remote):
    db = pg_session
    user = await make_user(db, "lea@test.dev")
    await signup_signals.record(db, user, _request(), "signup", "email", HUMAN_GUARD)
    await db.commit()
    user_id = user.id
    await close_user(db, user)
    assert await account_purge.purge_user(db, user_id) == "purged"
    assert (await db.execute(select(SignupSignal))).scalars().all() == []
