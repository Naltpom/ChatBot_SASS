"""Purge des comptes fermés par « Supprimer mon compte » (services/account_purge.py, ménage horaire de cm_jobs) :
révocations, plus aucune ligne qui cite le compte (clés étrangères lues dans le catalogue Postgres), fichiers
supprimés, échec annulé et repris, e-mails de repli à l'adresse RGPD, adresse libre ensuite. DB réelle. Verrou,
budget par passage, reprise et alertes : test_account_purge_resume.py."""
import logging
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from purge_helpers import BUNDLE, PASSWORD, close_user, exists, foreign_keys, make_user, rows_citing, tiktok_account
from purge_helpers import files, fresh_pass, remote, sent  # noqa: F401 — fixtures pytest
from src.core.config import settings
from src.core.database import get_db
from src.core.time import utcnow
from src.main import app
from src.models.apple_identity import AppleIdentity
from src.models.bot import Bot
from src.models.cm import (
    IG_MODE_API,
    CmGroup,
    CmGroupShare,
    CmTransfer,
    POST_READY,
    T_PUBLISHED,
    T_SCHEDULED,
    CmDriveLink,
    CmErasedData,
    CmPost,
    CmTarget,
    InstagramAccount,
)
from src.models.cm_chain import CmChainRule, CmChainRun, CmChainStep
from src.models.cm_events import CmEvent
from src.models.music import MusicOrder
from src.models.tiktok import TikTokAccount
from src.models.user import Invitation, Membership, Organization, User, WebAuthnCredential
from src.models.youtube import YouTubeAccount
from src.services import google_accounts
from src.services import account_purge, apple_accounts, cm_jobs, login_alerts
from src.cm.apps.content.archive import service as cm_archive
from src.cm.apps.espace.groups import avatars as cm_group_avatars
from src.services import tiktok_service as tt
from src.services.crypto import encrypt_secret

# Clés étrangères vers users.id, organizations.id et bots.id sans ON DELETE : la purge les traite elle-même.
HANDLED_NO_ACTION = {
    "users": {("organizations", "owner_user_id"), ("bots", "owner_user_id"), ("memberships", "user_id"),
              ("webauthn_credentials", "user_id")},
    "organizations": {("bots", "organization_id"), ("invitations", "organization_id"),
                      ("memberships", "organization_id")},
    "bots": set(),
}


# ------------------------------------------------------------------ catalogue ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_every_foreign_key_without_on_delete_is_handled_by_the_purge(pg_session):
    for table, handled in HANDLED_NO_ACTION.items():
        assert set(await foreign_keys(pg_session, table, ("a", "r"))) == handled, table


# ------------------------------------------------------------------ CA10 ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_revokes_then_leaves_no_row_and_no_file(pg_session, remote, sent, files, monkeypatch):
    db = pg_session
    uploads, media = files
    now = utcnow()
    (uploads / "avatar-lea.jpg").write_bytes(b"jpg")
    (uploads / "autre.jpg").write_bytes(b"jpg")
    video, cover = media / "video-lea.mp4", media / "cover-lea.jpg"
    video.write_bytes(b"mp4")
    cover.write_bytes(b"jpg")

    lea = await make_user(db, "lea@test.dev", avatar_url=f"{settings.API_URL}/uploads/avatar-lea.jpg")
    other = await make_user(db, "omar@test.dev")
    db.add(AppleIdentity(user_id=lea.id, sub="s-lea", email="lea@test.dev", is_private_email=False,
                         client_id=BUNDLE, refresh_token=encrypt_secret("apple-rt")))
    solo = Organization(name="Solo", owner_user_id=lea.id)
    elsewhere = Organization(name="Ailleurs", owner_user_id=other.id)
    db.add_all([solo, elsewhere])
    await db.flush()
    db.add_all([Membership(user_id=lea.id, organization_id=solo.id, role="admin", permissions={}),
                Membership(user_id=other.id, organization_id=elsewhere.id, role="admin", permissions={}),
                Membership(user_id=lea.id, organization_id=elsewhere.id, role="member", permissions={}),
                Bot(name="Perso", owner_user_id=lea.id), Bot(name="Équipe solo", organization_id=solo.id),
                Bot(name="Équipe d'Omar", organization_id=elsewhere.id),
                WebAuthnCredential(user_id=lea.id, credential_id="cred-lea", public_key="pk"),
                CmErasedData(platform="tiktok", account_id=999, owner_user_id=lea.id, payload={},
                             purge_after=now + timedelta(days=30)),
                CmDriveLink(owner_user_id=lea.id, connected_by_user_id=lea.id, email="lea@gmail.test",
                            refresh_token_enc=encrypt_secret("drive-rt")),
                MusicOrder(public_id="ord-lea", user_id=lea.id, subtotal_cents=199, amount_cents=199,
                           consent_at=now)])
    ig = InstagramAccount(owner_user_id=lea.id, connected_by_user_id=lea.id, mode=IG_MODE_API, ig_user_id="1784",
                          username="lea", access_token_enc=encrypt_secret("ig"),
                          access_token_expires_at=now + timedelta(days=50))
    tk = TikTokAccount(owner_user_id=lea.id, connected_by_user_id=lea.id, open_id="oid-lea", display_name="lea",
                       scopes=tt.SCOPES, access_token_enc=encrypt_secret("act"), refresh_token_enc=encrypt_secret("rft"),
                       access_token_expires_at=now + timedelta(hours=1),
                       refresh_token_expires_at=now + timedelta(days=300))
    team_tk = TikTokAccount(organization_id=solo.id, connected_by_user_id=lea.id, open_id="oid-solo",
                            display_name="solo", scopes=tt.SCOPES, access_token_enc=encrypt_secret("act2"),
                            refresh_token_enc=encrypt_secret("rft2"), access_token_expires_at=now + timedelta(hours=1),
                            refresh_token_expires_at=now + timedelta(days=300))
    ch = YouTubeAccount(owner_user_id=lea.id, connected_by_user_id=lea.id, channel_id="UC-lea",
                        access_token_enc=encrypt_secret("ya"), refresh_token_enc=encrypt_secret("yr"),
                        access_token_expires_at=now + timedelta(hours=1))
    db.add_all([ig, tk, team_tk, ch])
    await db.flush()
    post = CmPost(owner_user_id=lea.id, user_id=lea.id, title="Vidéo", video_size=3, status=POST_READY,
                  media_path=str(video), cover_path=str(cover))
    for_omar = CmPost(organization_id=elsewhere.id, user_id=lea.id, title="Pour Omar", video_size=1,
                      status=POST_READY)
    db.add_all([post, for_omar, CmEvent(key="cm.post.created", owner_user_id=lea.id, data={}),
                CmEvent(key="cm.post.created", organization_id=solo.id, data={}),
                CmEvent(key="cm.post.created", organization_id=elsewhere.id, data={})])
    await db.flush()
    db.add_all([CmTarget(post_id=post.id, platform="instagram", account_id=ig.id, status=T_PUBLISHED,
                         scheduled_at=now - timedelta(days=1), options={}),
                CmTarget(post_id=post.id, platform="tiktok", account_id=tk.id, status=T_SCHEDULED,
                         scheduled_at=now + timedelta(days=1), options={})])
    await db.commit()
    lea_id, other_id, elsewhere_id, for_omar_id = lea.id, other.id, elsewhere.id, for_omar.id
    await close_user(db, lea)

    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(db)

    assert sorted(remote.log) == sorted([("apple", f"apple-rt|{BUNDLE}"), ("drive", "lea@gmail.test"),
                                         ("tiktok", "act|False"), ("tiktok", "act2|False"), ("youtube", "yr")])
    assert not await exists(db, lea_id)
    assert await rows_citing(db, lea_id) == {}
    assert not video.exists() and not cover.exists() and not (uploads / "avatar-lea.jpg").exists()
    assert (uploads / "autre.jpg").exists()
    assert (await db.execute(select(func.count()).select_from(Organization).where(Organization.name == "Solo"))
            ).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 0
    assert (await db.execute(select(func.count()).select_from(CmErasedData))).scalar_one() == 0
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Équipe d'Omar"]
    assert (await db.execute(select(Membership.user_id).where(Membership.organization_id == elsewhere_id))
            ).scalars().all() == [other_id]
    order = (await db.execute(select(MusicOrder))).scalar_one()
    assert order.public_id == "ord-lea" and order.user_id is None
    assert await exists(db, other_id)
    events = (await db.execute(select(CmEvent.owner_user_id, CmEvent.organization_id))).all()
    assert [tuple(e) for e in events] == [(None, elsewhere_id)]
    kept = (await db.execute(select(CmPost).execution_options(populate_existing=True))).scalar_one()
    assert kept.id == for_omar_id and kept.user_id is None and kept.organization_id == elsewhere_id
    assert sent == []


# ------------------------------------------------------------------ CA11 ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failed_purge_rolls_back_others_continue_and_retries_next_hour(pg_session, remote, sent, files,
                                                                             monkeypatch):
    db = pg_session
    ana, ben = await make_user(db, "ana@test.dev"), await make_user(db, "ben@test.dev")
    db.add(Bot(name="Bot d'Ana", owner_user_id=ana.id))
    await db.commit()
    ana_id, ben_id = ana.id, ben.id
    await close_user(db, ana, days_ago=1)
    await close_user(db, ben)

    real = account_purge._delete_rows

    async def broken_for_ana(db_, user_id, email, org_ids):
        await real(db_, user_id, email, org_ids)
        if user_id == ana_id:
            raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken_for_ana)
    assert await account_purge.purge_due(db) == 1
    assert await exists(db, ana_id) and not await exists(db, ben_id)
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Bot d'Ana"]
    assert sent == []

    monkeypatch.setattr(account_purge, "_delete_rows", real)
    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, ana_id)
    assert await rows_citing(db, ana_id) == {}
    assert sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_failure_postpones_until_the_sixth_day_then_purges_and_tells_rgpd(pg_session, remote, sent,
                                                                                      files):
    db = pg_session
    remote.apple_ok = False
    cleo = await make_user(db, "cleo@test.dev", auth_source="apple")
    db.add(AppleIdentity(user_id=cleo.id, sub="s-cleo", email="cleo@test.dev", is_private_email=False,
                         client_id=BUNDLE, refresh_token=encrypt_secret("apple-secret-rt")))
    await db.commit()
    cleo_id = cleo.id
    await close_user(db, cleo, days_ago=5.9)

    assert await account_purge.purge_due(db) == 0
    assert await exists(db, cleo_id)
    ident = (await db.execute(select(AppleIdentity).execution_options(populate_existing=True))).scalar_one()
    assert ident.refresh_token is not None
    assert sent == []

    requested = utcnow() - timedelta(days=6, minutes=1)
    await db.execute(update(User).where(User.id == cleo_id).values(deletion_requested_at=requested))
    await db.commit()
    assert await account_purge.purge_due(db) == 1
    assert not await exists(db, cleo_id)
    assert [c[0] for c in remote.log] == ["apple", "apple"]
    assert len(sent) == 1 and sent[0]["to"] == ["rgpd@chapote.fr"]
    body = sent[0]["body"]
    assert str(cleo_id) in body and requested.isoformat(timespec="minutes") in body and "Apple" in body
    assert "apple-secret-rt" not in body and "cleo@test.dev" not in body


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_forced_apple_purge_whose_mail_fails_is_logged_to_handle_by_hand(pg_session, remote, files,
                                                                               monkeypatch, caplog):
    db = pg_session
    remote.apple_ok = False
    cleo = await make_user(db, "cleo@test.dev", auth_source="apple")
    db.add(AppleIdentity(user_id=cleo.id, sub="s-cleo", email="cleo@test.dev", is_private_email=False,
                         client_id=BUNDLE, refresh_token=encrypt_secret("apple-secret-rt")))
    await db.commit()
    cleo_id = cleo.id
    await close_user(db, cleo, days_ago=6.1)
    mails = []

    async def mail_down(to, subject, body, **kw):
        mails.append(body)
        return False

    monkeypatch.setattr(account_purge, "send_email", mail_down)
    with caplog.at_level(logging.INFO, logger=account_purge.__name__):
        assert await account_purge.purge_due(db) == 1

    assert not await exists(db, cleo_id)
    assert len(mails) == 1
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and f"compte {cleo_id} " in errors[0] and "à prévenir à la main" in errors[0]
    assert "apple-secret-rt" not in caplog.text and "cleo@test.dev" not in caplog.text


# ------------------------------------------------------------------ révocations ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_is_revoked_although_the_closure_disconnected_the_accounts(pg_session, remote, sent, files):
    db = pg_session
    lea = await make_user(db, "lea@test.dev")
    db.add_all([tiktok_account(lea.id, "oid-valide", "acc-valide", "rft-valide", timedelta(hours=1)),
                tiktok_account(lea.id, "oid-expire", "acc-expire", "rft-expire", -timedelta(hours=1)),
                tiktok_account(lea.id, "oid-sb", "acc-sb", "rft-sb", timedelta(hours=1), sandbox=True),
                tiktok_account(lea.id, "oid-sb-expire", "acc-sb-expire", "rft-sb-expire", -timedelta(minutes=1),
                        sandbox=True)])
    await db.commit()
    lea_id = lea.id
    await close_user(db, lea)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount)
                             .where(TikTokAccount.revoked_at.is_(None)))).scalar_one() == 0

    assert await account_purge.purge_due(db) == 1
    assert sorted(remote.log) == sorted([
        ("tiktok", "acc-valide|False"),
        ("tiktok-refresh", "rft-expire|False"), ("tiktok", "neuf-rft-expire|False"),
        ("tiktok", "acc-sb|True"),
        ("tiktok-refresh", "rft-sb-expire|True"), ("tiktok", "neuf-rft-sb-expire|True")])
    assert not await exists(db, lea_id)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_she_linked_in_someone_elses_space_is_revoked_and_shown_disconnected(pg_session, remote, sent,
                                                                                       files):
    db = pg_session
    lea, omar = await make_user(db, "lea@test.dev"), await make_user(db, "omar@test.dev")
    shared = encrypt_secret("drive-lea")
    db.add_all([CmDriveLink(owner_user_id=omar.id, connected_by_user_id=lea.id, email="lea@gmail.test",
                            refresh_token_enc=shared, name="Relié par Léa"),
                CmDriveLink(owner_user_id=omar.id, connected_by_user_id=omar.id, email="lea@gmail.test",
                            refresh_token_enc=shared, name="Dossier ajouté par Omar", position=1),
                CmDriveLink(owner_user_id=omar.id, connected_by_user_id=omar.id, email="omar@gmail.test",
                            refresh_token_enc=encrypt_secret("drive-omar"), name="Celui d'Omar", position=2),
                TikTokAccount(owner_user_id=omar.id, connected_by_user_id=lea.id, open_id="oid-omar",
                              display_name="omar", scopes=tt.SCOPES, access_token_enc=encrypt_secret("a"),
                              refresh_token_enc=encrypt_secret("r"),
                              access_token_expires_at=utcnow() + timedelta(hours=1))])
    await db.commit()
    lea_id, omar_id = lea.id, omar.id
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert remote.log == [("drive", "lea@gmail.test")]
    links = {x.name: x for x in (await db.execute(select(CmDriveLink).execution_options(populate_existing=True))
                                 ).scalars()}
    for name in ("Relié par Léa", "Dossier ajouté par Omar"):
        link = links[name]
        assert link.revoked_at is not None and link.refresh_token_enc == ""
        assert link.error == cm_archive.REVOKED_MESSAGE and link.owner_user_id == omar_id
    assert links["Relié par Léa"].connected_by_user_id is None
    mine = links["Celui d'Omar"]
    assert mine.revoked_at is None and mine.refresh_token_enc and mine.error is None
    account = (await db.execute(select(TikTokAccount).execution_options(populate_existing=True))).scalar_one()
    assert account.owner_user_id == omar_id and account.revoked_at is None and account.connected_by_user_id is None
    assert not await exists(db, lea_id)


# ------------------------------------------------------------------ fichiers et lignes en attente ---


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_photos_and_bot_images_leave_the_disk(pg_session, remote, sent, files):
    db = pg_session
    uploads, _media = files
    url = f"{settings.API_URL}/uploads"
    lea = await make_user(db, "lea@test.dev")
    omar = await make_user(db, "omar@test.dev", avatar_url=f"{url}/bot-lea.png")
    solo = Organization(name="Solo", owner_user_id=lea.id)
    db.add(solo)
    await db.flush()
    db.add(Membership(user_id=lea.id, organization_id=solo.id, role="admin", permissions={}))
    groups = [CmGroup(owner_user_id=lea.id, name="Perso"), CmGroup(organization_id=solo.id, name="Équipe"),
              CmGroup(owner_user_id=omar.id, name="Omar")]
    db.add_all(groups)
    db.add_all([Bot(name="Bot de Léa", owner_user_id=lea.id, design_json={"avatarImage": f"{url}/bot-lea.png"}),
                Bot(name="Autre bot de Léa", owner_user_id=lea.id,
                    design_json={"avatarImage": f"{url}/bot-lea-seul.png"}),
                Bot(name="Bot d'équipe", organization_id=solo.id, design_json={"avatarImage": f"{url}/partage.png"}),
                Bot(name="Bot d'Omar", owner_user_id=omar.id, design_json={"avatarImage": f"{url}/partage.png"})])
    await db.commit()
    photos = {}
    for g in groups:
        photos[g.name] = cm_group_avatars.directory() / f"{g.id}.png"
        photos[g.name].write_bytes(b"png")
    for name in ("bot-lea.png", "bot-lea-seul.png", "partage.png"):
        (uploads / name).write_bytes(b"png")
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert not photos["Perso"].exists() and not photos["Équipe"].exists() and photos["Omar"].exists()
    assert not (uploads / "bot-lea-seul.png").exists()
    assert (uploads / "bot-lea.png").exists() and (uploads / "partage.png").exists()
    assert (await db.execute(select(CmGroup.name))).scalars().all() == ["Omar"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_pending_invitations_shares_and_transfers_to_her_address_are_deleted(pg_session, remote, sent, files):
    db = pg_session
    lea, omar = await make_user(db, "lea@test.dev"), await make_user(db, "omar@test.dev")
    team = Organization(name="Omar", owner_user_id=omar.id)
    group = CmGroup(owner_user_id=omar.id, name="Groupe d'Omar")
    db.add_all([team, group])
    await db.flush()
    later = utcnow() + timedelta(days=7)
    db.add_all([Invitation(organization_id=team.id, email="Lea@Test.dev"),
                Invitation(organization_id=team.id, email="zoe@test.dev"),
                CmGroupShare(group_id=group.id, email="lea@test.dev", status="pending"),
                CmGroupShare(group_id=group.id, email="zoe@test.dev", status="pending"),
                CmTransfer(platform="tiktok", account_id=1, from_user_id=omar.id, to_email="LEA@test.dev",
                           status="pending", expires_at=later),
                CmTransfer(platform="tiktok", account_id=2, from_user_id=omar.id, to_email="lea@test.dev",
                           status="declined", expires_at=later),
                CmTransfer(platform="tiktok", account_id=3, from_user_id=omar.id, to_email="zoe@test.dev",
                           status="pending", expires_at=later)])
    await db.commit()
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert (await db.execute(select(Invitation.email))).scalars().all() == ["zoe@test.dev"]
    assert (await db.execute(select(CmGroupShare.email))).scalars().all() == ["zoe@test.dev"]
    transfers = (await db.execute(select(CmTransfer.account_id).order_by(CmTransfer.account_id))).scalars().all()
    assert transfers == [2, 3]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_bot_image_still_used_as_someone_elses_profile_photo_stays(pg_session, remote, sent, files):
    db = pg_session
    uploads, _media = files
    url = f"{settings.API_URL}/uploads"
    lea = await make_user(db, "lea@test.dev")
    await make_user(db, "omar@test.dev", avatar_url=f"{url}/photo-omar.png")
    db.add_all([Bot(name="Bot de Léa", owner_user_id=lea.id, design_json={"avatarImage": f"{url}/photo-omar.png"}),
                Bot(name="Autre bot de Léa", owner_user_id=lea.id, design_json={"avatarImage": f"{url}/bot-lea.png"})])
    await db.commit()
    for name in ("photo-omar.png", "bot-lea.png"):
        (uploads / name).write_bytes(b"png")
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert (uploads / "photo-omar.png").exists()
    assert not (uploads / "bot-lea.png").exists()


# ------------------------------------------------------------------ CA12 ---


@pytest.fixture
def client_db(pg_session, monkeypatch):
    async def _get_db():
        yield pg_session

    monkeypatch.setattr(login_alerts, "send_account_email", lambda *a, **kw: None)
    app.dependency_overrides[get_db] = _get_db
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


def _browser() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("10.0.0.9", 1234)), base_url="http://test",
                             headers={"User-Agent": "Mozilla/5.0 Chrome/131.0", "X-Chapote-App": "cm"})


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["register", "google", "apple"])
async def test_after_purge_the_same_address_creates_a_new_account(client_db, remote, sent, files, monkeypatch,
                                                                  method):
    db = client_db
    email = f"{method}@test.dev"
    old = await make_user(db, email, auth_source="local" if method == "register" else method)
    db.add(AppleIdentity(user_id=old.id, sub="s-same", email=email, is_private_email=False, client_id=BUNDLE))
    await db.commit()
    old_id = old.id
    await close_user(db, old)
    assert await account_purge.purge_due(db) == 1

    async def google_claims(credential):
        return {"email": credential, "name": "Nouveau"}

    async def apple_claims(id_token, nonce):
        return {"sub": "s-same", "email": email, "email_verified": True, "is_private_email": False,
                "exp": int(time.time()) + 600, "aud": BUNDLE}

    async def no_avatar(_url):
        return None

    monkeypatch.setattr(google_accounts, "verify_google_id_token", google_claims)
    monkeypatch.setattr(apple_accounts, "verify_apple_id_token", apple_claims)
    monkeypatch.setattr(google_accounts, "fetch_and_store_avatar", no_avatar)
    requests = {"register": ("/api/auth/register", {"email": email, "password": PASSWORD, "name": "Nouveau",
                                                 "website": "", "elapsed_ms": 5000}),
                "google": ("/api/auth/google", {"credential": email}),
                "apple": ("/api/auth/apple", {"id_token": "jeton-apple-neuf", "nonce": "n"})}
    path, body = requests[method]
    async with _browser() as c:
        r = await c.post(path, json=body)
    assert r.status_code == 200, r.text
    new = (await db.execute(select(User).where(User.email == email).execution_options(populate_existing=True))
           ).scalar_one()
    assert new.id != old_id and new.id == r.json()["id"]
    assert new.is_active is True and new.deletion_requested_at is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chain_runs_and_steps_of_her_and_her_team_go_with_or_without_rule(pg_session, remote, sent, files):
    db = pg_session
    lea, omar = await make_user(db, "lea@test.dev"), await make_user(db, "omar@test.dev")
    solo = Organization(name="Solo", owner_user_id=lea.id)
    db.add(solo)
    await db.flush()
    owners = [{"owner_user_id": lea.id}, {"organization_id": solo.id}, {"owner_user_id": omar.id}]
    rules = [CmChainRule(title="r", definition={}, **o) for o in owners]
    db.add_all(rules)
    await db.flush()
    runs = [CmChainRun(rule_id=rule_id, rule_version=1, trigger_key="t", source_key=f"s{i}", vars={"v": "privé"}, **o)
            for i, (rule_id, o) in enumerate([(rules[0].id, owners[0]), (None, owners[0]), (rules[1].id, owners[1]),
                                              (rules[2].id, owners[2])])]
    db.add_all(runs)
    await db.flush()
    db.add_all([CmChainStep(run_id=r.id, idx=0, brick_key="b", brick_version=1, status="ok", output={"o": "privé"})
                for r in runs])
    await db.commit()
    omar_run = runs[3].id
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert (await db.execute(select(CmChainRun.id))).scalars().all() == [omar_run]
    assert (await db.execute(select(CmChainStep.run_id))).scalars().all() == [omar_run]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_media_journal_and_registry_lose_any_link_to_her(pg_session, remote, sent, files):
    """Journal, totaux par jour et registre du magasin : plus aucune trace d'elle ni de son tiroir et de son équipe ;
    les chiffres restent dans le global ; les autres tiroirs ne changent pas, sauf qu'elle n'y est plus nommée."""
    from datetime import date
    from src.models.cm_media import CmMediaDaily, CmMediaEvent, CmMediaObject, CmMediaStorage
    from src.services import cm_media_store as store
    db = pg_session
    lea, omar = await make_user(db, "lea@test.dev"), await make_user(db, "omar@test.dev")
    team = Organization(name="Léa", owner_user_id=lea.id)
    db.add(team)
    await db.flush()
    now = utcnow()
    mine = CmMediaObject(owner_user_id=lea.id, role="main", key=f"media/u{lea.id}/1/main-a.mp4", bytes=40)
    gone = CmMediaObject(owner_user_id=lea.id, role="main", key=f"media/u{lea.id}/1/main-b.mp4", bytes=5,
                         deleted_at=now)
    db.add_all([mine, gone, CmMediaObject(owner_user_id=omar.id, role="main", key=f"media/u{omar.id}/2/m.mp4",
                                          bytes=7)])
    await db.flush()
    ev = dict(kind="upload", media_type="video", created_at=now)
    db.add_all([
        CmMediaEvent(owner_user_id=lea.id, user_id=lea.id, object_id=mine.id, bytes=40, **ev),
        CmMediaEvent(organization_id=team.id, user_id=omar.id, bytes=9, **ev),
        CmMediaEvent(owner_user_id=omar.id, user_id=lea.id, bytes=7, **ev),        # Léa a publié chez Omar
        CmMediaDaily(day=date(2026, 1, 5), owner_user_id=lea.id, user_id=lea.id, media_type="image", kind="upload",
                     bytes=3, events_count=1),
        CmMediaDaily(day=date(2026, 1, 5), owner_user_id=omar.id, user_id=lea.id, media_type="video", kind="upload",
                     bytes=2, events_count=1),
        CmMediaStorage(owner_user_id=lea.id, state="full"), CmMediaStorage(organization_id=team.id, state="ok"),
        CmMediaStorage(owner_user_id=omar.id, state="almost_full"),
    ])
    await db.commit()
    total = sum((await db.execute(select(CmMediaEvent.bytes))).scalars()) \
        + sum((await db.execute(select(CmMediaDaily.bytes))).scalars())
    await close_user(db, lea)

    assert await account_purge.purge_due(db) == 1
    db.expunge_all()
    for model in (CmMediaEvent, CmMediaDaily):
        rows = (await db.execute(select(model))).scalars().all()
        assert all(r.user_id != lea.id and r.owner_user_id != lea.id and r.organization_id != team.id for r in rows)
        assert sorted((r.owner_user_id, r.user_id, int(r.bytes)) for r in rows if r.owner_user_id == omar.id) == \
            ([(omar.id, None, 7)] if model is CmMediaEvent else [(omar.id, None, 2)])
    assert sum((await db.execute(select(CmMediaEvent.bytes))).scalars()) \
        + sum((await db.execute(select(CmMediaDaily.bytes))).scalars()) == total
    objs = {o.bytes: o for o in (await db.execute(select(CmMediaObject))).scalars()}
    assert (objs[40].owner_user_id, objs[40].organization_id) == (None, None) and str(lea.id) in objs[40].key
    assert objs[5].key == f"forgotten/{objs[5].id}" and objs[7].owner_user_id == omar.id
    assert [(s.owner_user_id, s.state) for s in (await db.execute(select(CmMediaStorage))).scalars()] == \
        [(omar.id, "almost_full")]
    # Effacé par le ménage : sa clé, qui contient l'identifiant du tiroir, disparaît aussi ; l'événement est anonyme.
    await store.delete_object(db, objs[40], reason="orphan", kind="orphan_cleanup")
    await db.commit()
    assert objs[40].key == f"forgotten/{objs[40].id}"
    last = (await db.execute(select(CmMediaEvent).order_by(CmMediaEvent.id.desc()).limit(1))).scalar_one()
    assert (last.owner_user_id, last.organization_id, last.bytes) == (None, None, -40)
