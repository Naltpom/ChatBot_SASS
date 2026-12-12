"""cm.chapote.fr : moteur des mots-clés sans nom de plateforme (services/cm_keywords.py). Clients des plateformes
simulés ; plateforme factice avec sa table propre (comme test_platforms_fake.py) ; vraie base."""
import importlib.util
import logging
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import Boolean, Column, DateTime, Integer, String, select, text
from sqlalchemy.orm import DeclarativeBase

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (CmComment, CmGroup, CmGroupAccount, CmKeywordRule, CmKeywordSend, FacebookPage,
                           ThreadsAccount)
from src.models.cm_events import CmEvent
from src.models.youtube import YouTubeAccount
from src.services import cm_inbox_actions as actions
from src.services import cm_keywords as kw
from src.services import facebook_service as fb
from src.services import ig_live
from src.services import instagram_service as ig
from src.services import platforms
from src.services import threads_service as th
from src.services import youtube_service as yt
from src.services.rate_limit import RateLimiter

from test_cm import _ig_api, _ig_routine, cmenv  # noqa: F401  (fixture)
from test_platforms_fake import FakeplatAdapter
from test_tiktok import _user

ENGINE = Path(__file__).resolve().parents[1] / "src" / "services" / "cm_keywords.py"
MIGRATION = next((Path(__file__).resolve().parents[1] / "alembic" / "versions").glob("*_community_keyword_triggers.py"))


class _KwBase(DeclarativeBase):
    pass


class KwfakeAccount(_KwBase):
    __tablename__ = "test_kwfake_accounts"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=True, index=True)
    owner_user_id = Column(Integer, nullable=True, index=True)
    connected_by_user_id = Column(Integer, nullable=True)
    fake_id = Column(String, nullable=False)
    username = Column(String, nullable=True)
    needs_reconnect = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class KwfakeAdapter(FakeplatAdapter):
    """Boîte de réception et réponse publique seulement, réponses de 10 caractères au plus."""
    name = "kwfake"
    label = "Kwfake"
    model = KwfakeAccount
    inbox_rank = 99
    reply_max = 10

    def __init__(self):
        self.calls: list[tuple] = []

    def inbox_capabilities(self, acc):
        return {"read": True, "reply": True, "hide": False, "private_reply": False, "messages": False,
                "source": "api", "notice": None}

    async def reply_comment(self, db, acc, c, text):
        self.calls.append((c.external_id, text))


@pytest_asyncio.fixture
async def kwfake(pg_engine, pg_session):
    async with pg_engine.begin() as conn:
        await conn.run_sync(_KwBase.metadata.drop_all)
        await conn.run_sync(_KwBase.metadata.create_all)
    adapter = KwfakeAdapter()
    try:
        with platforms.registered(adapter):
            yield adapter
    finally:
        await pg_session.close()
        async with pg_engine.begin() as conn:
            await conn.run_sync(_KwBase.metadata.drop_all)


@pytest.fixture
def limiter(monkeypatch):
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


@pytest.fixture
def clients(monkeypatch):
    """Clients de YouTube, Threads, Facebook et Instagram simulés : chaque appel noté (plateforme, action, id, texte)."""
    log: list[tuple] = []

    async def token(*a):
        return "jeton"

    async def yt_reply(tok, cid, text_):
        log.append(("youtube", "reply", cid, text_))

    async def th_reply(tok, uid, cid, text_):
        log.append(("threads", "reply", cid, text_))

    async def fb_private(tok, page_id, cid, text_):
        log.append(("facebook", "private_reply", cid, text_))

    async def fb_reply(tok, cid, text_):
        log.append(("facebook", "reply", cid, text_))

    async def ig_private(tok, uid, cid, text_):
        log.append(("instagram", "private_reply", cid, text_))

    async def ig_reply(tok, cid, text_):
        log.append(("instagram", "reply", cid, text_))

    async def ig_send(tok, me, recipient, text_):
        log.append(("instagram", "dm", recipient, text_))
        return "mid-ig"

    async def fb_send(tok, page_id, recipient, text_):
        log.append(("facebook", "dm", recipient, text_))
        return "mid-fb"

    async def conv_with(*a):
        return []

    async def mark(ids):
        return None
    monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
    monkeypatch.setattr(yt, "valid_access_token", token)
    monkeypatch.setattr(yt, "reply_comment", yt_reply)
    monkeypatch.setattr(th, "valid_token", token)
    monkeypatch.setattr(th, "reply", th_reply)
    monkeypatch.setattr(fb, "valid_token", token)
    monkeypatch.setattr(fb, "private_reply", fb_private)
    monkeypatch.setattr(fb, "reply_comment", fb_reply)
    monkeypatch.setattr(fb, "send_message", fb_send)
    monkeypatch.setattr(ig, "valid_token", token)
    monkeypatch.setattr(ig, "private_reply", ig_private)
    monkeypatch.setattr(ig, "reply_comment", ig_reply)
    monkeypatch.setattr(ig, "send_message", ig_send)
    monkeypatch.setattr(ig, "conversation_with", conv_with)
    monkeypatch.setattr(ig_live, "mark", mark)
    return log


async def _ig(db, u):
    acc = await _ig_api(db, u)
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    await db.flush()
    return acc


async def _yt(db, u, **kw_):
    acc = YouTubeAccount(owner_user_id=u.id, channel_id=kw_.pop("channel_id", "UC1"), title="Ghost",
                         scopes=yt.SCOPE_FORCE_SSL, **kw_)
    db.add(acc)
    await db.flush()
    return acc


async def _th(db, u):
    acc = ThreadsAccount(owner_user_id=u.id, threads_user_id="th1", username="ghost.th", scopes=th.SCOPES)
    db.add(acc)
    await db.flush()
    return acc


async def _fb(db, u):
    acc = FacebookPage(owner_user_id=u.id, page_id="p1", name="Ghost", scopes=fb.SCOPES)
    db.add(acc)
    await db.flush()
    return acc


def _c(u, platform, acc, ext, text_, author, minutes=5, media="hors-cm"):
    return CmComment(owner_user_id=u.id, platform=platform, account_id=acc.id, external_id=ext, text=text_, author=author,
                     author_id=f"id-{author}", status="new", published_at=utcnow() - timedelta(minutes=minutes),
                     media_id=media)


def _rule(u, accounts=(), **kw_):
    kw_.setdefault("words", ["BETA"])
    kw_.setdefault("messages", ["Le lien"])
    kw_.setdefault("auto", True)
    return CmKeywordRule(owner_user_id=u.id, accounts=list(accounts), created_by_user_id=u.id, **kw_)


async def _sends(db):
    return (await db.execute(select(CmKeywordSend).order_by(CmKeywordSend.id))).scalars().all()


def test_engine_names_no_platform():
    src = ENGINE.read_text(encoding="utf-8")
    low = src.lower()
    for name in platforms.NAMES:
        assert name not in low, name
    assert "InstagramAccount" not in src


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_fake_platform_reply_through_its_adapter(pg_session, cmenv, kwfake):
    """Une plateforme ajoutée au registre avec une boîte de réception et `reply_comment` : la règle lui répond
    publiquement par son adaptateur, longueur bornée par son `reply_max`."""
    u = await _user(pg_session, "a@t.dev")
    acc = KwfakeAccount(owner_user_id=u.id, fake_id="f1", username="studio.fake")
    pg_session.add(acc)
    await pg_session.flush()
    assert kwfake.keyword_triggers == ("comment",)
    r = _rule(u, [f"kwfake:{acc.id}"], public_replies=["@{pseudo} ok", "@{pseudo} beaucoup trop long"])
    pg_session.add_all([r, _c(u, "kwfake", acc, "k1", "BETA", "lea"), _c(u, "kwfake", acc, "k2", "BETA", "studio.fake")])
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert kwfake.calls == [("k1", "@lea ok")]
    assert [(x.platform, x.author, x.trigger, x.error) for x in await _sends(pg_session)] == [
        ("kwfake", "lea", "comment", None)]
    events = (await pg_session.execute(select(CmEvent.key))).scalars().all()
    assert events == ["community.keyword.sent"]

    r.public_replies = ["@{pseudo} beaucoup trop long"]
    pg_session.add(_c(u, "kwfake", acc, "k3", "BETA", "tom"))
    await pg_session.commit()
    res = await kw.scan(pg_session, r)
    assert [(c.external_id, why) for c, why in res.skipped if c.external_id == "k3"] == [("k3", "message_too_long")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_on_video_outside_cm_each_platform(pg_session, cmenv, clients, limiter):
    """Commentaire avec le mot sur une vidéo relevée hors cm : YouTube et Threads répondent publiquement ; Facebook et
    Instagram envoient la réponse privée puis la réponse publique."""
    u = await _user(pg_session, "a@t.dev")
    accs = {"youtube": await _yt(pg_session, u), "threads": await _th(pg_session, u),
            "facebook": await _fb(pg_session, u), "instagram": await _ig(pg_session, u)}
    pg_session.add(_rule(u, [f"{p}:{a.id}" for p, a in accs.items()], public_replies=["@{pseudo} regarde"]))
    pg_session.add_all([_c(u, p, a, f"{p}-1", "je veux la bêta", "lea") for p, a in accs.items()])
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert sorted(clients) == sorted([
        ("youtube", "reply", "youtube-1", "@lea regarde"), ("threads", "reply", "threads-1", "@lea regarde"),
        ("facebook", "private_reply", "facebook-1", "Le lien"), ("facebook", "reply", "facebook-1", "@lea regarde"),
        ("instagram", "private_reply", "instagram-1", "Le lien"), ("instagram", "reply", "instagram-1", "@lea regarde")])
    for p in ("facebook", "instagram"):
        mine = [k for a, k, *_ in clients if a == p]
        assert mine == ["private_reply", "reply"]
    assert sorted((x.platform, x.error) for x in await _sends(pg_session)) == [
        ("facebook", None), ("instagram", None), ("threads", None), ("youtube", None)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_channels_and_no_public_reply(pg_session, cmenv, clients):
    """Règle sans message privé : réponse publique seule (même là où le message privé existe). Plateforme sans réponse
    privée et règle sans réponse publique : rien envoyé ni noté, état no_public_reply."""
    u = await _user(pg_session, "a@t.dev")
    ytacc, igacc = await _yt(pg_session, u), await _ig(pg_session, u)
    public_only = _rule(u, [f"instagram:{igacc.id}"], words=["promo"], messages=[], public_replies=["@{pseudo} code"])
    dm_only = _rule(u, [f"youtube:{ytacc.id}"])
    pg_session.add_all([public_only, dm_only, _c(u, "instagram", igacc, "i1", "PROMO", "lea"),
                        _c(u, "youtube", ytacc, "y1", "BETA", "tom")])
    await pg_session.commit()
    y1 = (await pg_session.execute(select(CmComment).where(CmComment.external_id == "y1"))).scalar_one()
    res = await kw.scan(pg_session, dm_only)
    assert res.ok == [] and [(c.external_id, why) for c, why in res.skipped] == [("y1", "no_public_reply")]
    assert (await kw.states(pg_session, [y1]))[y1.id] == {"rule_id": dm_only.id, "state": "no_public_reply"}
    await kw.auto_due(pg_session)
    assert clients == [("instagram", "reply", "i1", "@lea code")]
    assert [(x.platform, x.rule_id) for x in await _sends(pg_session)] == [("instagram", public_only.id)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_budgets_per_platform_common_and_daily(pg_session, cmenv, clients, monkeypatch):
    """Instagram : 30 par tour, sans entamer le budget commun ; YouTube : budget commun du tour, et plafond de 24 h
    pour toute l'instance compté en base."""
    u = await _user(pg_session, "a@t.dev")
    igacc, ytacc = await _ig(pg_session, u), await _yt(pg_session, u)
    pg_session.add(_rule(u, [f"instagram:{igacc.id}", f"youtube:{ytacc.id}"], public_replies=["@{pseudo} vu"]))
    pg_session.add_all([_c(u, "instagram", igacc, f"i{n}", "BETA", f"ig{n}", 60 - n) for n in range(31)])
    pg_session.add_all([_c(u, "youtube", ytacc, f"y{n}", "BETA", f"yt{n}", 20 - n) for n in range(3)])
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert len([x for x in clients if x[:2] == ("instagram", "private_reply")]) == 30
    assert len([x for x in clients if x[0] == "youtube"]) == 3

    clients.clear()
    monkeypatch.setattr(kw, "SENDS_PER_TICK", 2)
    pg_session.add_all([_c(u, "youtube", ytacc, f"z{n}", "BETA", f"yz{n}", 10 - n) for n in range(3)])
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert [x[0] for x in clients].count("youtube") == 2
    assert [x[:2] for x in clients].count(("instagram", "private_reply")) == 1      # le 31ᵉ, au tour suivant

    clients.clear()
    monkeypatch.setattr(kw, "SENDS_PER_TICK", 30)
    monkeypatch.setattr(settings, "YOUTUBE_KEYWORD_DAILY_REPLIES", 6)
    pg_session.add_all([
        CmKeywordSend(rule_id=(await _sends(pg_session))[0].rule_id, platform="youtube", account_id=ytacc.id + 99,
                      author_key="ailleurs", scope_key="", sent_at=utcnow() - timedelta(hours=2)),
        CmKeywordSend(rule_id=(await _sends(pg_session))[0].rule_id, platform="youtube", account_id=ytacc.id + 99,
                      author_key="vieux", scope_key="", sent_at=utcnow() - timedelta(hours=25)),
        _c(u, "youtube", ytacc, "w1", "BETA", "w1", 3), _c(u, "youtube", ytacc, "w2", "BETA", "w2", 2)])
    await pg_session.commit()
    await kw.auto_due(pg_session)
    assert [x[2] for x in clients if x[0] == "youtube"] == []                         # 5 + 1 en 24 h : plafond atteint
    monkeypatch.setattr(settings, "YOUTUBE_KEYWORD_DAILY_REPLIES", 7)
    await kw.auto_due(pg_session)
    assert [x[2] for x in clients if x[0] == "youtube"] == ["z2"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_mixed_group_and_no_id_collision(pg_session, cmenv, clients):
    """Un groupe avec un compte Instagram et une chaîne YouTube : les deux visés. Un compte d'une autre plateforme
    au même numéro n'est ni visé ni relu plus souvent."""
    u = await _user(pg_session, "a@t.dev")
    igacc = await _ig(pg_session, u)
    ytacc = await _yt(pg_session, u, id=igacc.id)
    g = CmGroup(owner_user_id=u.id, name="Ghost")
    pg_session.add(g)
    await pg_session.flush()
    pg_session.add_all([CmGroupAccount(group_id=g.id, platform="instagram", account_id=igacc.id),
                        CmGroupAccount(group_id=g.id, platform="youtube", account_id=ytacc.id)])
    group_rule = _rule(u, groups=[g.id], public_replies=["@{pseudo} vu"])
    pg_session.add_all([group_rule, _c(u, "instagram", igacc, "i1", "BETA", "lea"),
                        _c(u, "youtube", ytacc, "y1", "BETA", "tom")])
    await pg_session.commit()
    assert {(a.name, acc.id) for a, acc in await kw.rule_targets(pg_session, group_rule)} == {
        ("instagram", igacc.id), ("youtube", ytacc.id)}
    await kw.auto_due(pg_session)
    assert {(p, cid) for p, _k, cid, _t in clients} == {("instagram", "i1"), ("youtube", "y1")}

    await pg_session.delete(group_rule)
    yt_rule = _rule(u, [f"youtube:{ytacc.id}"], words=["promo"], public_replies=["@{pseudo} code"])
    pg_session.add_all([yt_rule, _c(u, "instagram", igacc, "i2", "PROMO", "ana")])
    await pg_session.commit()
    fast = await kw.auto_accounts(pg_session)
    assert ("youtube", ytacc.id) in fast and ("instagram", igacc.id) not in fast
    clients.clear()
    await kw.auto_due(pg_session)
    assert clients == []
    await kw.auto_due(pg_session, account_ids={("instagram", igacc.id)})
    assert clients == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_on_dm_replies_once_within_window(pg_session, cmenv, clients, limiter, caplog):
    """Message privé reçu avec le mot : réponse par message privé, une seule fois par personne ; hors fenêtre : aucun
    appel ; {pseudo} : variante écartée ; pas d'événement community.keyword.sent ; texte jamais journalisé."""
    caplog.set_level(logging.INFO)
    u = await _user(pg_session, "a@t.dev")
    igacc, fbacc = await _ig(pg_session, u), await _fb(pg_session, u)
    rule = _rule(u, [f"instagram:{igacc.id}", f"facebook:{fbacc.id}"], triggers=["comment", "dm"],
                 messages=["Salut {pseudo}", "Voici le lien"])
    comment_only = _rule(u, [f"instagram:{igacc.id}"])
    pseudo_only = _rule(u, [f"instagram:{igacc.id}"], words=["promo"], triggers=["dm"], messages=["Salut {pseudo}"])
    manual = _rule(u, [f"instagram:{igacc.id}"], triggers=["dm"], auto=False)
    pg_session.add_all([rule, comment_only, pseudo_only, manual])
    await pg_session.commit()
    now = utcnow()
    got = await kw.on_dm(pg_session, "instagram", igacc, "4242", "je veux la BETA stp", "mid-1", now)
    assert got == {rule.id: "sent"}
    assert clients == [("instagram", "dm", "4242", "Voici le lien")]
    assert await kw.on_dm(pg_session, "instagram", igacc, "4242", "je veux la BETA stp", "mid-1", now) == {
        rule.id: "already_sent"}
    assert await kw.on_dm(pg_session, "instagram", igacc, "4242", "BETA encore", "mid-2", now) == {
        rule.id: "already_sent"}
    assert len(clients) == 1

    got = await kw.on_dm(pg_session, "facebook", fbacc, "77", "beta", "mid-3", now - timedelta(hours=25))
    assert got == {rule.id: "failed:dm_window_closed"} and len(clients) == 1
    assert await kw.on_dm(pg_session, "instagram", igacc, "99", "PROMO", "mid-4", now) == {
        pseudo_only.id: "missing_reference:pseudo"}
    assert await kw.on_dm(pg_session, "facebook", fbacc, "78", "Beta !", "mid-5", now) == {rule.id: "sent"}
    assert clients[-1] == ("facebook", "dm", "78", "Voici le lien")

    rows = await _sends(pg_session)
    assert [(x.platform, x.author_key, x.trigger, x.comment_id, x.author, x.error) for x in rows] == [
        ("instagram", "4242", "dm", None, None, None), ("facebook", "77", "dm", None, None, "dm_window_closed"),
        ("facebook", "78", "dm", None, None, None)]
    assert (await pg_session.execute(select(CmEvent))).scalars().all() == []
    for said in ("je veux la BETA", "BETA encore", "Voici le lien"):
        assert said not in caplog.text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_on_dm_quota_and_accounts_without_messages(pg_session, cmenv, clients, monkeypatch):
    """Au-delà du débit : envoi noté en échec « quota », sans appel ni nouvel essai. Compte sans les messages par l'API
    (routine, permission absente) ou plateforme sans déclencheur "dm" : rien."""
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600))
    u = await _user(pg_session, "a@t.dev")
    igacc, routine, ytacc = await _ig(pg_session, u), await _ig_routine(pg_session, owner=u, username="r"), \
        await _yt(pg_session, u)
    rule = _rule(u, [f"instagram:{igacc.id}", f"instagram:{routine.id}", f"youtube:{ytacc.id}"], triggers=["dm"])
    pg_session.add(rule)
    await pg_session.commit()
    now = utcnow()
    assert await kw.on_dm(pg_session, "instagram", igacc, "1", "beta", "m1", now) == {rule.id: "sent"}
    assert await kw.on_dm(pg_session, "instagram", igacc, "2", "beta", "m2", now) == {rule.id: "failed:quota"}
    assert await kw.on_dm(pg_session, "instagram", igacc, "2", "beta", "m3", now) == {rule.id: "already_sent"}
    assert len(clients) == 1
    assert await kw.on_dm(pg_session, "instagram", routine, "3", "beta", "m4", now) == {}
    assert await kw.on_dm(pg_session, "youtube", ytacc, "4", "beta", "m5", now) == {}
    igacc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS])
    await pg_session.commit()
    assert await kw.on_dm(pg_session, "instagram", igacc, "5", "beta", "m6", now) == {}
    assert [(x.author_key, x.error) for x in await _sends(pg_session)] == [("1", None), ("2", "quota")]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_on_dm_platform_error_noted_as_failure(pg_session, cmenv, clients, limiter, monkeypatch):
    u = await _user(pg_session, "a@t.dev")
    igacc = await _ig(pg_session, u)
    rule = _rule(u, [f"instagram:{igacc.id}"], triggers=["dm"])
    pg_session.add(rule)
    await pg_session.commit()

    async def refused(*a):
        raise ig.InstagramError("x", "refus")
    monkeypatch.setattr(ig, "send_message", refused)
    assert await kw.on_dm(pg_session, "instagram", igacc, "1", "beta", "m1", utcnow()) == {rule.id: "failed:x"}

    async def gone(*a):
        raise ig.ReconnectRequired("jeton refusé")
    monkeypatch.setattr(ig, "send_message", gone)
    assert await kw.on_dm(pg_session, "instagram", igacc, "2", "beta", "m2", utcnow()) == {
        rule.id: "failed:reconnect_required"}


def _migration():
    spec = importlib.util.spec_from_file_location("kw_triggers_migration", MIGRATION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_migration_keeps_existing_rules_on_comments(pg_engine):
    """Migration sur un schéma jetable aux tables d'origine : règles existantes ["comment"], envois "comment" ; retour
    en arrière sans les colonnes, l'index d'origine remis."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    mod = _migration()
    schema = f"kwmig_{uuid.uuid4().hex[:8]}"

    def run(conn, step):
        conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        with Operations.context(MigrationContext.configure(conn)):
            step()

    async with pg_engine.begin() as conn:
        await conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
        await conn.exec_driver_sql(
            f"CREATE TABLE {schema}.cm_keyword_rules (id serial PRIMARY KEY, words json NOT NULL)")
        await conn.exec_driver_sql(
            f"CREATE TABLE {schema}.cm_keyword_sends (id serial PRIMARY KEY, rule_id int NOT NULL, platform varchar(20) "
            "NOT NULL, account_id int NOT NULL, author_key varchar(150) NOT NULL, scope_key varchar(100) NOT NULL "
            "DEFAULT '', sent_at timestamp NOT NULL DEFAULT now())")
        await conn.exec_driver_sql(
            f"CREATE UNIQUE INDEX uq_cm_keyword_sends_person_scope ON {schema}.cm_keyword_sends "
            "(rule_id, platform, account_id, author_key, scope_key)")
        await conn.exec_driver_sql(f"INSERT INTO {schema}.cm_keyword_rules (words) VALUES ('[\"BETA\"]')")
        await conn.exec_driver_sql(f"INSERT INTO {schema}.cm_keyword_sends (rule_id, platform, account_id, author_key) "
                                   "VALUES (1, 'instagram', 1, 'lea')")
    try:
        async with pg_engine.begin() as conn:
            await conn.run_sync(run, mod.upgrade)
            rules = (await conn.exec_driver_sql(f"SELECT triggers::text FROM {schema}.cm_keyword_rules")).scalars().all()
            sends = (await conn.exec_driver_sql(f"SELECT \"trigger\" FROM {schema}.cm_keyword_sends")).scalars().all()
            assert [r.replace(" ", "") for r in rules] == ['["comment"]'] and sends == ["comment"]
            await conn.exec_driver_sql(f"INSERT INTO {schema}.cm_keyword_sends (rule_id, platform, account_id, author_key, "
                                       "\"trigger\") VALUES (1, 'instagram', 1, 'lea', 'dm')")
            await conn.run_sync(run, mod.downgrade)
            cols = (await conn.exec_driver_sql(
                "SELECT table_name || '.' || column_name FROM information_schema.columns WHERE table_schema = "
                f"'{schema}' AND column_name IN ('triggers', 'trigger')")).scalars().all()
            assert cols == []
            idx = (await conn.exec_driver_sql(
                f"SELECT indexname FROM pg_indexes WHERE schemaname = '{schema}' AND tablename = 'cm_keyword_sends' "
                "AND indexname LIKE 'uq_%'")).scalars().all()
            assert idx == ["uq_cm_keyword_sends_person_scope"]
            assert (await conn.exec_driver_sql(f"SELECT count(*) FROM {schema}.cm_keyword_sends")).scalar() == 1
    finally:
        async with pg_engine.begin() as conn:
            await conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
