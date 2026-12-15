"""cm.chapote.fr : actions d'une automatisation sur un commentaire (services/cm_inbox_actions.auto_perform) :
refus avant l'appel (limite de longueur de Threads comprise), erreurs des plateformes (une seule tentative), permissions, aucune transaction laissée
ouverte. Vraie base jetable ; plateforme simulée."""
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmComment, FacebookPage, InstagramAccount, ThreadsAccount
from src.models.user import User
from src.models.youtube import YouTubeAccount
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.core import tenant as cm_tenant
from src.services import facebook_service as fb
from src.services import instagram_service as ig
from src.services import threads_service as th
from src.services import youtube_service as yt
from src.services.rate_limit import RateLimiter

RULE = 7
CHAIN = f"chain:{RULE}"


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


class _Platform:
    """Appels à la plateforme notés ; `error` levée à chaque appel si posée."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.error = None

    async def __call__(self, db, c, acc, kind, text):
        self.calls.append((c.external_id, kind, text))
        if self.error is not None:
            raise self.error


@pytest.fixture
def platform(monkeypatch):
    fake = _Platform()
    monkeypatch.setattr(inbox, "call_platform", fake)
    return fake


async def _user(db):
    u = User(email=f"{uuid.uuid4().hex[:8]}@t.dev", hashed_password="x", is_active=True, email_verified=True, name="a")
    db.add(u)
    await db.flush()
    return u


async def _drawer(db, mode="routine"):
    u = await _user(db)
    acc = InstagramAccount(owner_user_id=u.id, mode=mode, username="ghosthands.music")
    if mode == "api":
        acc.ig_user_id = "17841400000000001"
        acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS, ig.SCOPE_MESSAGES])
    db.add(acc)
    await db.flush()
    return u, acc, await cm_tenant.tenant(db, u, None)


async def _platform_drawer(db, platform, monkeypatch, granted=True):
    """Compte d'API de `platform`, avec (ou sans) la permission de répondre et masquer."""
    if platform == "instagram":
        return await _drawer(db, "api")
    u = await _user(db)
    if platform == "threads":
        acc = ThreadsAccount(owner_user_id=u.id, threads_user_id="th1", username="ghost.th",
                             scopes=th.SCOPES if granted else th.SCOPE_BASIC)
    elif platform == "facebook":
        acc = FacebookPage(owner_user_id=u.id, page_id="p1", name="Ghost",
                           scopes=fb.SCOPES if granted else fb.SCOPE_LIST)
    else:
        monkeypatch.setattr(settings, "YOUTUBE_COMMENTS_ENABLED", True)
        acc = YouTubeAccount(owner_user_id=u.id, channel_id="UC1", title="Ghost",
                             scopes=yt.SCOPE_FORCE_SSL if granted else yt.SCOPE_UPLOAD)
    db.add(acc)
    await db.flush()
    return u, acc, await cm_tenant.tenant(db, u, None)


async def _closed(engine, db):
    """Aucune transaction laissée ouverte : ni par la session, ni vue de Postgres."""
    assert not db.in_transaction()
    async with engine.connect() as conn:
        n = (await conn.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() "
            "AND state LIKE 'idle in transaction%'"))).scalar()
    assert n == 0


async def _age(db, c, minutes=10):
    await db.execute(update(CmComment).where(CmComment.id == c.id)
                     .values(agent_processed_at=utcnow() - timedelta(minutes=minutes)))
    await db.commit()
    await db.refresh(c)
    await db.commit()


def _c(u, acc, ext, author="lea", **kw):
    return CmComment(owner_user_id=u.id, platform=kw.pop("platform", "instagram"), account_id=acc.id, external_id=ext,
                     text=kw.pop("text", "Bravo"), author=author, author_id=kw.pop("author_id", f"id-{author}"),
                     status=kw.pop("status", "new"), published_at=kw.pop("published_at", utcnow() - timedelta(minutes=5)),
                     media_id="m1", **kw)


async def _add(db, *rows):
    db.add_all(rows)
    await db.commit()
    return rows


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_private_reply_older_than_7_days_fails_without_call(pg_session, limiter, platform):
    for mode in ("api", "routine"):
        u, acc, t = await _drawer(pg_session, mode)
        (x,) = await _add(pg_session, _c(u, acc, "c1", published_at=utcnow() - timedelta(days=8)))
        got = await actions.auto_perform(pg_session, t, x, acc, "private_reply", "Le lien", rule_id=RULE)
        assert (got.status, got.reason, got.called) == ("failed", "private_reply_expired", False)
        assert f"que {inbox.PRIVATE_REPLY_DAYS} jours" in got.message
        assert x.pending_action is None and x.agent_action is None and x.private_replied_at is None
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("platform_name, error, uncertain, code", [
    ("instagram", ig.InstagramError("ig_10", "Permission refusée", 400), False, "ig_10"),
    ("instagram", ig.InstagramError("rate_limited", "", 400), False, "rate_limited"),
    ("instagram", ig.InstagramError("scope_missing", "", 403), False, "scope_missing"),
    ("instagram", ig.InstagramError("invalid_response", "Réponse non JSON (HTTP 400)", 400), False, "invalid_response"),
    ("instagram", ig.ReconnectRequired("jeton expiré"), False, "reconnect_required"),
    ("instagram", ig.InstagramError("ig_2", "Service temporarily unavailable", 500, transient=True), True, None),
    ("instagram", ig.InstagramError("http_503", "", 503, transient=True), True, None),
    ("instagram", ig.InstagramError("network", "ReadTimeout", 0, transient=True), True, None),
    ("instagram", ig.InstagramError("invalid_response", "Réponse non JSON (HTTP 200)", 200), True, None),
    ("instagram", ig.InstagramError("invalid_response", "Identifiant absent"), True, None),
    ("threads", th.ThreadsError("meta_100", "Paramètre invalide", 400), False, "meta_100"),
    ("threads", th.ThreadsError("rate_limited", "", 400), False, "rate_limited"),
    ("threads", th.ReconnectRequired("jeton retiré"), False, "reconnect_required"),
    ("threads", th.ThreadsError("http_500", "", 500, transient=True), True, None),
    ("threads", th.ThreadsError("network", "ConnectError", 0, transient=True), True, None),
    ("facebook", fb.FacebookError("scope_missing", "", 403), False, "scope_missing"),
    ("facebook", fb.FacebookError("meta_100", "", 400), False, "meta_100"),
    ("facebook", fb.ReconnectRequired("jeton retiré"), False, "reconnect_required"),
    ("facebook", fb.FacebookError("meta_2", "Service temporarily unavailable", 500, transient=True), True, None),
    ("facebook", fb.FacebookError("invalid_response", "Réponse non JSON (HTTP 200)", 200), True, None),
    ("youtube", yt.YouTubeError("quotaExceeded", "", 403), False, "quotaExceeded"),
    ("youtube", yt.YouTubeError("commentNotFound", "", 404), False, "commentNotFound"),
    ("youtube", yt.ReconnectRequired("refresh token révoqué"), False, "reconnect_required"),
    ("youtube", yt.YouTubeError("backendError", "", 500), True, None),
    ("youtube", yt.YouTubeError("backendError", "", 502), True, None),
    ("youtube", yt.YouTubeError("x", "", 504), True, None),
    ("youtube", httpx.ReadTimeout("délai"), True, None),
    ("youtube", TimeoutError(), True, None),
    ("youtube", RuntimeError("inattendu"), True, None),
])
async def test_platform_error_is_classified_after_a_single_call(pg_engine, pg_session, limiter, platform, monkeypatch,
                                                                platform_name, error, uncertain, code):
    u, acc, t = await _platform_drawer(pg_session, platform_name, monkeypatch)
    (x,) = await _add(pg_session, _c(u, acc, "c1", platform=platform_name))
    kind = "private_reply" if platform_name in ("instagram", "facebook") else "reply"
    inbox.mark_agent(x, "skipped", "claude-cloud", note="pas pour moi")
    await pg_session.commit()
    platform.error = error
    got = await actions.auto_perform(pg_session, t, x, acc, kind, "Le lien", rule_id=RULE)
    await _closed(pg_engine, pg_session)
    assert got.status == "failed" and got.called and got.message
    assert len(platform.calls) == 1
    await pg_session.refresh(x)
    assert x.private_replied_at is None and x.reply_text is None and x.status == "new" and x.pending_action is None
    if uncertain:
        assert got.reason == "send_uncertain"
        assert (x.agent_action, x.agent_processed_by, x.agent_note) == (inbox.AGENT_OF_KIND[kind], CHAIN,
                                                                        actions.RESERVED)
        again = await actions.auto_perform(pg_session, t, x, acc, kind, "Le lien", rule_id=RULE)
        assert again == actions.AutoResult("skipped", "already_replied")
        await _age(pg_session, x)
        again = await actions.auto_perform(pg_session, t, x, acc, kind, "Le lien", rule_id=RULE)
        assert again == actions.AutoResult("skipped", "send_uncertain") and len(platform.calls) == 1
    else:
        assert got.reason == f"platform_refused:{code}"
        # Rien n'est parti : la note de l'agent d'avant revient.
        assert (x.agent_action, x.agent_processed_by, x.agent_note) == ("skipped", "claude-cloud", "pas pour moi")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refusal_keeps_a_note_written_meanwhile_by_another_agent(pg_engine, pg_session, limiter, monkeypatch):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    async def other_agent_then_refusal(db, c, acc, kind, text):
        async with factory() as other:
            await other.execute(update(CmComment).where(CmComment.id == c.id).values(
                agent_action="flagged", agent_processed_by="claude-cloud", agent_note="question",
                agent_processed_at=utcnow()))
            await other.commit()
        raise ig.InstagramError("ig_100", "Commentaire introuvable", 400)
    monkeypatch.setattr(inbox, "call_platform", other_agent_then_refusal)
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE)
    await _closed(pg_engine, pg_session)
    assert (got.status, got.reason) == ("failed", "platform_refused:ig_100")
    assert (x.agent_action, x.agent_processed_by, x.agent_note) == ("flagged", "claude-cloud", "question")
    async with factory() as fresh:
        row = await fresh.get(CmComment, x.id)
        assert (row.agent_action, row.agent_processed_by, row.agent_note) == ("flagged", "claude-cloud", "question")


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_not_supported_and_missing_permission_skip_without_call(pg_session, limiter, platform, monkeypatch):
    u, acc, t = await _platform_drawer(pg_session, "youtube", monkeypatch)
    x, y, z = await _add(pg_session, _c(u, acc, "c1", platform="youtube"), _c(u, acc, "c2", platform="mastodon"),
                         _c(u, acc, "c3", platform="tiktok"))
    assert await actions.auto_perform(pg_session, t, x, acc, "private_reply", "Le lien", rule_id=RULE) == \
        actions.AutoResult("skipped", "not_supported")
    for row in (y, z):
        assert await actions.auto_perform(pg_session, t, row, acc, "reply", "Merci", rule_id=RULE) == \
            actions.AutoResult("skipped", "not_supported")
    for name, pending in (("threads", "reconnect_th"), ("youtube", "reply_yt")):
        u, acc, t = await _platform_drawer(pg_session, name, monkeypatch, granted=False)
        (c,) = await _add(pg_session, _c(u, acc, "p1", platform=name))
        for kind in ("reply", "hide"):
            got = await actions.auto_perform(pg_session, t, c, acc, kind, "Merci", rule_id=RULE)
            assert got == actions.AutoResult("skipped", "platform_refused:permission_pending", inbox.PENDING[pending])
        assert c.agent_action is None
    assert platform.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reply_longer_than_the_threads_limit_is_skipped_without_call(pg_session, limiter, platform, monkeypatch):
    u, acc, t = await _platform_drawer(pg_session, "threads", monkeypatch)
    too_long = actions.AutoResult("skipped", "not_supported", "Réponse trop longue pour Threads : 500 caractères au plus.")
    rows = await _add(pg_session, *(_c(u, acc, f"p{i}", platform="threads") for i in range(4)))
    assert await actions.auto_perform(pg_session, t, rows[0], acc, "reply", "a" * 501, rule_id=RULE) == too_long
    # Un emoji compte pour sa longueur en UTF-8 : 126 × 4 = 504.
    assert await actions.auto_perform(pg_session, t, rows[1], acc, "reply", "🎹" * 126, rule_id=RULE) == too_long
    got = await actions.auto_perform(pg_session, t, rows[2], acc, "reply", "a" * (actions.MAX_TEXT + 1), rule_id=RULE)
    assert (got.status, got.reason) == ("failed", "invalid")
    assert rows[0].agent_action is None and rows[1].agent_action is None and platform.calls == []
    assert await actions.auto_perform(pg_session, t, rows[3], acc, "reply", f" {'a' * 500} ", rule_id=RULE) == \
        actions.AutoResult("ok", called=True)
    (ig_u, ig_acc, ig_t) = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(ig_u, ig_acc, "i1"))
    assert (await actions.auto_perform(pg_session, ig_t, x, ig_acc, "reply", "a" * 501, rule_id=RULE)).status == "ok"
    assert platform.calls == [("p3", "reply", "a" * 500), ("i1", "reply", "a" * 501)]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_instagram_refusal_through_adapter_keeps_its_message(pg_session, limiter, monkeypatch):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    sent = []

    async def token(db, a):
        return "tok"

    async def refused(tok, cid, text):
        sent.append(cid)
        raise ig.InstagramError("ig_100", "Commentaire introuvable", http_status=400)
    monkeypatch.setattr(ig, "valid_token", token)
    monkeypatch.setattr(ig, "reply_comment", refused)
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE)
    assert got == actions.AutoResult("failed", "platform_refused:ig_100", ig.InstagramError(
        "ig_100", "Commentaire introuvable").describe(), called=True)
    assert sent == ["c1"] and x.agent_action is None and x.reply_text is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_no_transaction_left_open_after_any_exit(pg_engine, pg_session, platform, monkeypatch):
    monkeypatch.setattr(actions, "reply_limiter", RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 3, 3600))
    u, acc, t = await _drawer(pg_session, "api")
    ru, racc, rt = await _drawer(pg_session)
    own, ok, refused, uncertain, gone, quota = await _add(
        pg_session, _c(u, acc, "own", author="ghosthands.music"), _c(u, acc, "ok"), _c(u, acc, "refused"),
        _c(u, acc, "uncertain"), _c(u, acc, "gone"), _c(u, acc, "quota"))
    (queued,) = await _add(pg_session, _c(ru, racc, "queued"))
    await pg_session.execute(delete(CmComment).where(CmComment.id == gone.id))
    await pg_session.commit()
    errors = {"refused": ig.InstagramError("ig_100", "", 400), "uncertain": ig.InstagramError("http_503", "", 503)}

    async def call(db, c, acc, kind, text):
        platform.calls.append(c.external_id)
        if c.external_id in errors:
            raise errors[c.external_id]
    monkeypatch.setattr(inbox, "call_platform", call)
    cases = [(t, own, acc, "reply", "Merci", ("skipped", "own_comment")),
             (t, gone, acc, "reply", "Merci", ("skipped", "not_found")),
             (t, ok, acc, "reply", "  ", ("failed", "invalid")),
             (rt, queued, racc, "reply", "Merci", ("queued", None)),
             (t, ok, acc, "reply", "Merci", ("ok", None)),
             (t, refused, acc, "reply", "Merci", ("failed", "platform_refused:ig_100")),
             (t, uncertain, acc, "reply", "Merci", ("failed", "send_uncertain")),
             (t, quota, acc, "hide", None, ("skipped", "quota"))]
    for tenant, c, a, kind, txt, want in cases:
        got = await actions.auto_perform(pg_session, tenant, c, a, kind, txt, rule_id=RULE)
        assert (got.status, got.reason) == want, c.external_id
        await _closed(pg_engine, pg_session)
    assert platform.calls == ["ok", "refused", "uncertain"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_uncertain_send_stays_failed_when_its_commit_fails(pg_engine, pg_session, limiter, platform,
                                                                 monkeypatch):
    u, acc, t = await _drawer(pg_session, "api")
    (x,) = await _add(pg_session, _c(u, acc, "c1"))
    platform.error = ig.InstagramError("http_502", "Bad gateway", 502, transient=True)
    commit = pg_session.commit

    async def commit_fails_after_the_call():
        if platform.calls:
            monkeypatch.setattr(pg_session, "commit", commit)
            raise RuntimeError("base injoignable")
        await commit()
    monkeypatch.setattr(pg_session, "commit", commit_fails_after_the_call)
    got = await actions.auto_perform(pg_session, t, x, acc, "reply", "Merci", rule_id=RULE)
    assert (got.status, got.reason, got.called) == ("failed", "send_uncertain", True)
    await _closed(pg_engine, pg_session)
    x = await pg_session.get(CmComment, x.id, populate_existing=True)
    assert (x.agent_processed_by, x.agent_note) == (CHAIN, actions.RESERVED) and len(platform.calls) == 1
