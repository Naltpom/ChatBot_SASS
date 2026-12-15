"""cm.chapote.fr : commentaire d'appel d'une automatisation (services/cm_inbox_auto_messages.call_comment) : ordre des
refus, un seul commentaire par cible toutes règles confondues, commentaire déjà posté par la route, refus certain ou
issue incertaine, épinglage refusé, sessions concurrentes, essai sans écriture. API Graph Instagram simulée au niveau
HTTP. Vraie base jetable."""
import asyncio
import json
import logging
import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.time import utcnow
from src.models.cm import POST_READY, T_PUBLISHED, CmComment, CmPost, CmTarget
from src.models.cm_events import CmEvent
from src.services import cm_events
from src.cm.apps.community.inbox import service as inbox
from src.cm.apps.community.inbox import actions
from src.cm.apps.community.inbox import auto_messages as auto
from src.cm.apps.community.inbox import messages
from src.cm.core import tenant as cm_tenant
from src.services import instagram_service as ig
from src.cm import platforms
from src.cm.platforms import instagram as ig_platform
from src.services.rate_limit import RateLimiter

from messages_helpers import IG_ID, FakeGraph, graph_error, ig_account, make_user

RULE = 7
RUN = 41
MEDIA = "17900000000000042"
TEXT = "Commentez SHEET pour recevoir la partition"
Result = actions.AutoResult
PRESENT = Result("skipped", "already_present", auto.ALREADY_COMMENTED)
UNCERTAIN = ("failed", "send_uncertain", True)


@pytest.fixture
def limiter(monkeypatch):
    """Limiteur neuf à chaque test (préfixe propre : Redis partagé ou mémoire du processus)."""
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 300, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    return lim


@pytest.fixture
def graph(monkeypatch):
    return FakeGraph.install(monkeypatch)


async def _target(db, u, acc, media: str = MEDIA) -> int:
    """Cible Instagram publiée il y a 10 minutes sous le média `media`."""
    now = utcnow()
    post = CmPost(owner_user_id=u.id, user_id=u.id, title="Clair de lune", video_size=10, status=POST_READY)
    db.add(post)
    await db.flush()
    t = CmTarget(post_id=post.id, platform="instagram", account_id=acc.id, scheduled_at=now - timedelta(minutes=12),
                 status=T_PUBLISHED, external_id=media, published_at=now - timedelta(minutes=10))
    db.add(t)
    await db.commit()
    return t.id


async def _drawer(db):
    """Personne, compte Instagram officiel, tiroir et cible publiée."""
    u = await make_user(db, f"{uuid.uuid4().hex[:8]}@t.dev")
    acc = await ig_account(db, u)
    return u, acc, await cm_tenant.tenant(db, u, None), await _target(db, u, acc)


async def _call(db, t, acc, tid, *, rule=RULE, run=RUN, pin=False, text=TEXT, media=MEDIA) -> auto.CallComment:
    return await auto.call_comment(db, t, acc.id, tid, media, text, pin=pin, rule_id=rule, run_id=run)


async def _events(db) -> list[CmEvent]:
    return list((await db.execute(select(CmEvent).order_by(CmEvent.id))).scalars())


async def _reserve(db, acc, tid, rule=RULE + 50):
    """Réservation de la cible posée par une autre règle (même forme que celle du service)."""
    await cm_events.emit(db, auto.CALL_COMMENT, drawer=acc, subject=("target", tid), dedup=f"target:{tid}:call_comment",
                         data={"platform": "instagram", "account_id": acc.id, "media_id": MEDIA, "rule_id": rule,
                               "run_id": 1})
    await db.commit()


def _route_comment(monkeypatch, graph, response):
    """Commentaire (POST /<média>/comments) : `response` (httpx.Response, ou exception levée) ; le reste à `graph`."""
    def handler(request):
        got = graph.handler(request)
        if request.method == "POST" and request.url.path.endswith("/comments"):
            if isinstance(response, Exception):
                raise response
            return response
        return got
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


def _route_pin(monkeypatch, graph, response):
    """Épinglage (POST /<commentaire> is_pinned) : `response` (httpx.Response, ou exception levée) ; le reste à
    `graph`."""
    def handler(request):
        got = graph.handler(request)
        if request.method == "POST" and "is_pinned" in graph.calls[-1][3]:
            if isinstance(response, Exception):
                raise response
            return response
        return got
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(handler))


def _comments(graph) -> int:
    return sum(1 for m, p, *_ in graph.calls if m == "POST" and p.endswith("/comments"))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_posts_once_and_reserves_without_any_text(pg_session, graph, limiter):
    u, acc, t, tid = await _drawer(pg_session)
    got = await _call(pg_session, t, acc, tid)
    assert (got.result, got.pinned) == (Result("ok", called=True), False)
    assert not pg_session.in_transaction() and graph.pins() == 0
    (form,) = [f for m, p, _q, f in graph.calls if m == "POST" and p.endswith(f"/{MEDIA}/comments")]
    assert form["message"] == TEXT
    row = await pg_session.get(CmComment, got.comment_id)
    assert (row.external_id, row.media_id, row.status, row.author_id, row.parent_external_id) == \
        ("cta-1", MEDIA, "ignored", IG_ID, None)
    # Une seule ligne : la réservation ; le commentaire du compte ne déclenche aucun « commentaire reçu ».
    (ev,) = await _events(pg_session)
    assert (ev.key, ev.subject_kind, ev.subject_id, ev.owner_user_id, ev.dedup) == \
        (auto.CALL_COMMENT, "target", tid, u.id, f"target:{tid}:call_comment")
    assert ev.data == {"platform": "instagram", "account_id": acc.id, "media_id": MEDIA, "rule_id": RULE,
                       "run_id": RUN}
    assert TEXT not in json.dumps([[e.key, e.data, e.dedup] for e in await _events(pg_session)])


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("pin_ok", [True, False])
async def test_pin_accepted_or_refused(pg_session, graph, limiter, pin_ok):
    graph.pin_ok = pin_ok
    _u, acc, t, tid = await _drawer(pg_session)
    got = await _call(pg_session, t, acc, tid, pin=True)
    message = None if pin_ok else ig_platform.PIN_REFUSED
    assert (got.result, got.pinned) == (Result("ok", message=message, called=True), pin_ok)
    assert graph.pins() == 1 and _comments(graph) == 1 and len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refusals_in_order_without_any_call(pg_session, graph, monkeypatch):
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    _u, acc, t, tid = await _drawer(pg_session)
    other = await cm_tenant.tenant(pg_session, await make_user(pg_session, "b@t.dev"), None)
    assert await lim.check(t.key)          # seule place du limiteur prise
    await _reserve(pg_session, acc, tid)
    acc.mode, acc.scopes, acc.revoked_at = "routine", ig.SCOPES, utcnow()
    await pg_session.commit()
    assert (await _call(pg_session, other, acc, tid)).result == Result("skipped", "access_removed")
    assert (await _call(pg_session, t, acc, tid)).result == Result("skipped", "access_removed")
    acc.revoked_at = None
    await pg_session.commit()
    assert (await _call(pg_session, t, acc, tid)).result == Result("skipped", "not_supported",
                                                                   inbox.PENDING["routine_api"])
    acc.mode = "api"
    await pg_session.commit()
    assert (await _call(pg_session, t, acc, tid)).result == Result("skipped", "platform_refused:permission_pending",
                                                                   inbox.PENDING["comments_ig"])
    acc.scopes = ",".join([ig.SCOPES, ig.SCOPE_COMMENTS])
    await pg_session.commit()
    assert (await _call(pg_session, t, acc, tid)).result == PRESENT
    await pg_session.execute(delete(CmEvent))
    await pg_session.commit()
    got = await _call(pg_session, t, acc, tid)
    assert (got.result, got.comment_id, got.pinned) == (Result("skipped", "quota", messages.TOO_MANY_REPLIES), None,
                                                        False)
    assert not pg_session.in_transaction()
    assert graph.calls == [] and await _events(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_invalid_text_or_missing_media(pg_session, graph, limiter):
    _u, acc, t, tid = await _drawer(pg_session)
    assert (await _call(pg_session, t, acc, tid, text="   ")).result.reason == "invalid"
    assert (await _call(pg_session, t, acc, tid, text="x" * (auto.MAX_COMMENT + 1))).result.reason == "invalid"
    assert (await _call(pg_session, t, acc, tid, media="")).result == Result("skipped", "not_found", auto.NO_MEDIA)
    assert graph.calls == [] and await _events(pg_session) == []
    assert (await _call(pg_session, t, acc, tid, text="x" * auto.MAX_COMMENT)).result == Result("ok", called=True)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_second_rule_on_the_same_target_posts_nothing(pg_session, graph, limiter):
    u, acc, t, tid = await _drawer(pg_session)
    assert (await _call(pg_session, t, acc, tid)).result == Result("ok", called=True)
    n = len(graph.calls)
    got = await _call(pg_session, t, acc, tid, rule=RULE + 1, run=RUN + 1)
    assert (got.result, got.comment_id) == (PRESENT, None)
    assert len(graph.calls) == n and len(await _events(pg_session)) == 1
    # Une autre publication du même compte a son propre commentaire d'appel.
    other = await _target(pg_session, u, acc, media="17900000000000043")
    assert (await _call(pg_session, t, acc, other, media="17900000000000043")).result.status == "ok"
    assert _comments(graph) == 2


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_comment_already_posted_by_the_route_is_present(pg_session, graph, limiter):
    _u, acc, t, tid = await _drawer(pg_session)
    assert await platforms.get("instagram").comment_own_media(pg_session, acc, MEDIA, "Lien en bio", False) == \
        {"id": "cta-1", "pinned": False}
    assert (await _call(pg_session, t, acc, tid)).result == PRESENT
    assert (await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA)) == PRESENT
    assert _comments(graph) == 1 and await _events(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_only_a_top_level_comment_of_the_account_counts(pg_session, graph, limiter):
    u, acc, t, tid = await _drawer(pg_session)
    at = utcnow() - timedelta(minutes=8)
    rows = [("c-1", "lea", "999", None),                 # commentaire d'une autre personne
            ("c-2", "ghosthands.music", IG_ID, "c-1")]   # réponse du compte dans un fil
    for ext, author, author_id, parent in rows:
        pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id=ext,
                                 media_id=MEDIA, author=author, author_id=author_id, parent_external_id=parent,
                                 text="merci", status="new", published_at=at))
    await pg_session.commit()
    assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA) is None
    # Relevé par la routine, sans id : reconnu au pseudo du compte.
    pg_session.add(CmComment(owner_user_id=u.id, platform="instagram", account_id=acc.id, external_id="c-3",
                             media_id=MEDIA, author="@GhostHands.music", author_id=None, text="lien en bio",
                             status="ignored", published_at=at))
    await pg_session.commit()
    assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA) == PRESENT
    assert graph.calls == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_two_sessions_post_once(pg_engine, pg_session, graph, limiter, monkeypatch):
    _u, acc, t, tid = await _drawer(pg_session)

    async def slow(request):
        await asyncio.sleep(0.2)
        return graph.handler(request)
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(slow))
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as a, factory() as b:
        got = await asyncio.gather(
            auto.call_comment(a, t, acc.id, tid, MEDIA, TEXT, pin=False, rule_id=RULE, run_id=RUN),
            auto.call_comment(b, t, acc.id, tid, MEDIA, TEXT, pin=False, rule_id=RULE + 1, run_id=RUN + 1))
        assert not a.in_transaction() and not b.in_transaction()
    assert sorted(g.result.status for g in got) == ["ok", "skipped"]
    assert PRESENT in [g.result for g in got]
    assert _comments(graph) == 1
    assert (await pg_session.execute(select(func.count()).select_from(CmEvent))).scalar_one() == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_comment_withdraws_the_reservation(pg_session, graph, limiter, monkeypatch):
    _u, acc, t, tid = await _drawer(pg_session)
    _route_comment(monkeypatch, graph, graph_error(400, 100, "(#100) Media not found"))
    got = await _call(pg_session, t, acc, tid)
    assert (got.result.status, got.result.reason, got.result.called, got.comment_id) == \
        ("failed", "platform_refused:ig_100", True, None)
    assert not pg_session.in_transaction() and await _events(pg_session) == []
    assert (await pg_session.execute(select(func.count()).select_from(CmComment))).scalar_one() == 0
    # Rien n'est parti : une exécution suivante commente.
    monkeypatch.setattr(ig, "_transport", httpx.MockTransport(graph.handler))
    assert (await _call(pg_session, t, acc, tid, run=RUN + 1)).result == Result("ok", called=True)
    assert _comments(graph) == 2 and len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_refused_token_withdraws_and_marks_the_account(pg_session, graph, limiter, monkeypatch):
    _u, acc, t, tid = await _drawer(pg_session)
    _route_comment(monkeypatch, graph, graph_error(401, 190, "Session expirée"))
    assert (await _call(pg_session, t, acc, tid)).result == Result(
        "failed", "platform_refused:reconnect_required", "Compte à reconnecter (page Comptes).", called=True)
    assert not pg_session.in_transaction() and await _events(pg_session) == []
    await pg_session.refresh(acc)
    assert acc.needs_reconnect is True


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("response", [
    graph_error(502, 2, "Bad gateway"),
    httpx.ReadTimeout("délai"),
    httpx.Response(200, json={}),
])
async def test_uncertain_comment_keeps_the_reservation(pg_session, graph, limiter, monkeypatch, response):
    _u, acc, t, tid = await _drawer(pg_session)
    _route_comment(monkeypatch, graph, response)
    got = await _call(pg_session, t, acc, tid, pin=True)
    assert (got.result.status, got.result.reason, got.result.called) == UNCERTAIN
    assert (got.comment_id, got.pinned) == (None, False) and graph.pins() == 0
    assert not pg_session.in_transaction() and len(await _events(pg_session)) == 1
    # Jamais de nouvel essai : la règle suivante trouve la réservation, sans rien appeler.
    n = len(graph.calls)
    assert (await _call(pg_session, t, acc, tid, rule=RULE + 1, run=RUN + 1)).result == PRESENT
    assert len(graph.calls) == n and _comments(graph) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["ok", "refused", "uncertain", "unexpected"])
async def test_comment_logs_no_text(pg_session, graph, limiter, monkeypatch, caplog, outcome):
    caplog.set_level(logging.DEBUG)
    _u, acc, t, tid = await _drawer(pg_session)
    if outcome == "unexpected":
        async def boom(*_args, **_kwargs):
            raise RuntimeError("panne")
        monkeypatch.setattr(ig_platform.Adapter, "media_comment_raw", boom)
    elif outcome != "ok":
        _route_comment(monkeypatch, graph, graph_error(400, 100, "(#100) Media not found") if outcome == "refused"
                       else graph_error(502, 2, "Bad gateway"))
    got = await _call(pg_session, t, acc, tid, pin=True)
    assert not pg_session.in_transaction()
    assert TEXT not in caplog.text and TEXT not in (got.result.message or "")
    assert TEXT not in json.dumps([[e.key, e.data, e.dedup] for e in await _events(pg_session)])
    if outcome == "unexpected":
        assert (got.result.status, got.result.reason, got.result.called) == UNCERTAIN
        assert got.result.message == "RuntimeError" and "RuntimeError" in caplog.text
        assert len(await _events(pg_session)) == 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_dry_run_writes_and_calls_nothing(pg_session, graph, monkeypatch):
    lim = RateLimiter(f"rl:cmreply-test-{uuid.uuid4().hex}:", 1, 3600)
    monkeypatch.setattr(actions, "reply_limiter", lim)
    _u, acc, t, tid = await _drawer(pg_session)
    for _ in range(3):
        assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA) is None
    assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, None) == \
        Result("skipped", "not_found", auto.NO_MEDIA)
    assert graph.calls == [] and await _events(pg_session) == []
    await _reserve(pg_session, acc, tid)
    assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA) == PRESENT
    acc.mode = "routine"
    await pg_session.commit()
    assert (await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA)).reason == "not_supported"
    assert len(await _events(pg_session)) == 1 and graph.calls == []
    # Le limiteur n'a pas été consommé par les essais.
    assert await lim.check(t.key)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reservation_of_another_run_is_reread_at_its_run_id(pg_session, graph, limiter, monkeypatch):
    _u, acc, t, tid = await _drawer(pg_session)
    await _reserve(pg_session, acc, tid)
    seen = []

    async def unseen(_db, _acc, target_id, _media_id):
        seen.append(target_id)
        return False
    # Contrôle 4 aveugle, avant et sous le verrou : seule la relecture au run_id voit la réservation de l'autre run.
    monkeypatch.setattr(auto, "_call_present", unseen)
    got = await _call(pg_session, t, acc, tid)
    assert (got.result, got.comment_id, got.pinned) == (PRESENT, None, False)
    assert seen == [tid, tid] and graph.calls == [] and not pg_session.in_transaction()
    (ev,) = await _events(pg_session)
    assert (ev.data["rule_id"], ev.data["run_id"]) == (RULE + 50, 1)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_account_to_reconnect_is_refused_before_any_call(pg_session, graph, limiter, monkeypatch):
    # Permission des commentaires demandée par l'app, pas encore donnée par le compte : il suffit de le reconnecter.
    monkeypatch.setattr(ig.settings, "INSTAGRAM_EXTRA_SCOPES", ig.SCOPE_COMMENTS)
    _u, acc, t, tid = await _drawer(pg_session)
    acc.scopes = ig.SCOPES
    await pg_session.commit()
    expected = Result("skipped", "platform_refused:permission_pending", inbox.PENDING["reconnect_ig"])
    assert (await _call(pg_session, t, acc, tid)).result == expected
    assert await auto.call_comment_refusal(pg_session, t, acc.id, tid, MEDIA) == expected
    assert graph.calls == [] and await _events(pg_session) == []


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("response", [graph_error(401, 190, "Session expirée"), httpx.ConnectError("coupure")])
async def test_pin_error_keeps_the_comment(pg_session, graph, limiter, monkeypatch, response):
    _u, acc, t, tid = await _drawer(pg_session)
    _route_pin(monkeypatch, graph, response)
    got = await _call(pg_session, t, acc, tid, pin=True)
    assert (got.result, got.pinned) == (Result("ok", message=ig_platform.PIN_REFUSED, called=True), False)
    assert got.comment_id is not None and _comments(graph) == 1 and graph.pins() == 1
    assert not pg_session.in_transaction()
    (ev,) = await _events(pg_session)
    assert ev.data["run_id"] == RUN
    await pg_session.refresh(acc)
    assert not acc.needs_reconnect


def _post_then_fail(how: str):
    """`media_comment_raw` qui poste le commentaire puis échoue avec le texte dans le message de l'erreur."""
    async def raw(_self, db, acc, media_id, text, _pin):
        assert await ig.comment_media(await ig.valid_token(db, acc), media_id, text)
        if how == "flush":          # NOT NULL violé : texte dans les paramètres, puis PendingRollbackError au commit
            db.add(CmComment(owner_user_id=acc.owner_user_id, platform=None, account_id=acc.id, external_id="cta-1",
                             media_id=media_id, text=text, status="ignored"))
            await db.flush()
        elif how == "execute":      # requête refusée : texte dans le message de Postgres et dans les paramètres
            await db.execute(sql_text("SELECT CAST(:t AS integer)"), {"t": text})
        raise RuntimeError(f"enregistrement impossible : {text}")
    return raw


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["flush", "execute", "plain"])
async def test_error_after_the_post_logs_no_text(pg_session, graph, limiter, monkeypatch, caplog, how):
    caplog.set_level(logging.DEBUG)
    _u, acc, t, tid = await _drawer(pg_session)
    acc_id = acc.id
    monkeypatch.setattr(ig_platform.Adapter, "media_comment_raw", _post_then_fail(how))
    got = await _call(pg_session, t, acc, tid)
    assert (got.result.status, got.result.reason, got.result.called) == UNCERTAIN
    assert (got.comment_id, got.pinned) == (None, False) and _comments(graph) == 1
    assert not pg_session.in_transaction()
    assert TEXT not in caplog.text and TEXT not in (got.result.message or "")
    assert got.result.message in caplog.text
    (ev,) = await _events(pg_session)
    assert ev.data["run_id"] == RUN
    # Réservation gardée : jamais de nouvel essai.
    got = await auto.call_comment(pg_session, t, acc_id, tid, MEDIA, TEXT, pin=False, rule_id=RULE + 1,
                                  run_id=RUN + 1)
    assert got.result == PRESENT and _comments(graph) == 1
