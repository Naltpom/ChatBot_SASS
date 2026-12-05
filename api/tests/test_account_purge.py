"""Purge des comptes fermés par « Supprimer mon compte » (services/account_purge.py, ménage horaire de cm_jobs) :
révocations, plus aucune ligne qui cite le compte (clés étrangères lues dans le catalogue Postgres), fichiers
supprimés, reprise après un échec, e-mails de repli à l'adresse RGPD, adresse libre ensuite. DB réelle."""
import time
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select, text, update

from src.core.config import settings
from src.core.database import get_db
from src.core.security import hash_password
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
from src.models.cm_events import CmEvent
from src.models.music import MusicOrder
from src.models.tiktok import TikTokAccount
from src.models.user import Invitation, Membership, Organization, User, WebAuthnCredential
from src.models.youtube import YouTubeAccount
from src.routers import auth as auth_router
from src.services import (
    account_deletion,
    account_purge,
    cm_archive,
    cm_group_avatars,
    cm_jobs,
    login_alerts,
)
from src.services import tiktok_service as tt
from src.services import youtube_service as yt
from src.services.crypto import encrypt_secret

BUNDLE = "fr.chapote.cm"
_PW = "motdepasse-solide-1"

# Clés étrangères vers users.id, organizations.id et bots.id sans ON DELETE : la purge les traite elle-même.
HANDLED_NO_ACTION = {
    "users": {("organizations", "owner_user_id"), ("bots", "owner_user_id"), ("memberships", "user_id"),
              ("webauthn_credentials", "user_id")},
    "organizations": {("bots", "organization_id"), ("invitations", "organization_id"),
                      ("memberships", "organization_id")},
    "bots": set(),
}


@pytest.fixture(autouse=True)
def fresh_pass(monkeypatch):
    monkeypatch.setattr(account_purge, "_resume_after", 0)


@pytest.fixture
def sent(monkeypatch):
    """E-mails à l'adresse RGPD capturés (jamais envoyés)."""
    mails: list[dict] = []

    async def send(to, subject, body, **kw):
        mails.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(account_purge, "send_email", send)
    return mails


@pytest.fixture
def remote(monkeypatch):
    """Révocations simulées chez Apple, TikTok, YouTube et Google Drive : chaque appel noté."""
    class Calls:
        apple_ok = True
        log: list[tuple[str, str]] = []

    async def apple(token, client_id):
        Calls.log.append(("apple", f"{token}|{client_id}"))
        return Calls.apple_ok

    async def tiktok(token, sandbox=False):
        Calls.log.append(("tiktok", f"{token}|{sandbox}"))

    async def tiktok_refresh(refresh_token, sandbox=False):
        Calls.log.append(("tiktok-refresh", f"{refresh_token}|{sandbox}"))
        return {"access_token": f"neuf-{refresh_token}"}

    async def youtube(token):
        Calls.log.append(("youtube", token))

    async def drive(link):
        Calls.log.append(("drive", link.email))

    Calls.log = []
    monkeypatch.setattr(account_deletion.apple_oauth, "revoke_refresh_token", apple)
    monkeypatch.setattr(tt, "is_enabled", lambda: True)
    monkeypatch.setattr(tt, "sandbox_enabled", lambda: True)
    monkeypatch.setattr(tt, "revoke", tiktok)
    monkeypatch.setattr(tt, "refresh_tokens", tiktok_refresh)
    monkeypatch.setattr(yt, "is_enabled", lambda: True)
    monkeypatch.setattr(yt, "revoke", youtube)
    monkeypatch.setattr(cm_archive, "revoke", drive)
    return Calls


@pytest.fixture
def files(monkeypatch, tmp_path):
    uploads, media = tmp_path / "uploads", tmp_path / "media"
    uploads.mkdir()
    media.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(uploads))
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(media))
    return uploads, media


async def _user(db, email: str, **kw) -> User:
    u = User(email=email, name=email.split("@")[0], hashed_password=hash_password(_PW), is_active=True,
             email_verified=True, **kw)
    db.add(u)
    await db.flush()
    return u


async def _close(db, user: User, days_ago: float = 0) -> None:
    await account_deletion.close_account(db, user)
    await db.commit()
    await db.execute(update(User).where(User.id == user.id)
                     .values(deletion_requested_at=utcnow() - timedelta(days=days_ago)))
    await db.commit()


async def _exists(db, user_id: int) -> bool:
    return (await db.execute(select(func.count()).select_from(User).where(User.id == user_id))).scalar_one() == 1


async def _foreign_keys(db, table: str, actions: tuple[str, ...]) -> list[tuple[str, str]]:
    rows = await db.execute(text(
        "SELECT c.conrelid::regclass::text, a.attname FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey) "
        "WHERE c.contype = 'f' AND c.confrelid = CAST(:t AS regclass) AND c.confdeltype::text = ANY(:actions)"),
        {"t": table, "actions": list(actions)})
    return [(r[0], r[1]) for r in rows]


async def _rows_citing(db, user_id: int) -> dict[str, int]:
    out = {}
    for table, col in await _foreign_keys(db, "users", ("a", "r", "c", "n", "d")):
        n = (await db.execute(text(f'SELECT count(*) FROM "{table}" WHERE "{col}" = :id'), {"id": user_id})).scalar()
        if n:
            out[f"{table}.{col}"] = n
    return out


# ------------------------------------------------------------------ catalogue ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_every_foreign_key_without_on_delete_is_handled_by_the_purge(pg_session):
    for table, handled in HANDLED_NO_ACTION.items():
        assert set(await _foreign_keys(pg_session, table, ("a", "r"))) == handled, table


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

    lea = await _user(db, "lea@test.dev", avatar_url=f"{settings.API_URL}/uploads/avatar-lea.jpg")
    other = await _user(db, "omar@test.dev")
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
    await _close(db, lea)

    monkeypatch.setattr(cm_jobs, "_housekeeping_at", 0.0)
    await cm_jobs.housekeeping(db)

    assert sorted(remote.log) == sorted([("apple", f"apple-rt|{BUNDLE}"), ("drive", "lea@gmail.test"),
                                         ("tiktok", "act|False"), ("tiktok", "act2|False"), ("youtube", "yr")])
    assert not await _exists(db, lea_id)
    assert await _rows_citing(db, lea_id) == {}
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
    assert await _exists(db, other_id)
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
    ana, ben = await _user(db, "ana@test.dev"), await _user(db, "ben@test.dev")
    db.add(Bot(name="Bot d'Ana", owner_user_id=ana.id))
    await db.commit()
    ana_id, ben_id = ana.id, ben.id
    await _close(db, ana, days_ago=1)
    await _close(db, ben)

    real = account_purge._delete_rows

    async def broken_for_ana(db_, user_id, email, org_ids):
        await real(db_, user_id, email, org_ids)
        if user_id == ana_id:
            raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken_for_ana)
    assert await account_purge.purge_due(db) == 1
    assert await _exists(db, ana_id) and not await _exists(db, ben_id)
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Bot d'Ana"]
    assert sent == []

    monkeypatch.setattr(account_purge, "_delete_rows", real)
    assert await account_purge.purge_due(db) == 1
    assert not await _exists(db, ana_id)
    assert await _rows_citing(db, ana_id) == {}
    assert sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_apple_failure_postpones_until_the_sixth_day_then_purges_and_tells_rgpd(pg_session, remote, sent,
                                                                                      files):
    db = pg_session
    remote.apple_ok = False
    cleo = await _user(db, "cleo@test.dev", auth_source="apple")
    db.add(AppleIdentity(user_id=cleo.id, sub="s-cleo", email="cleo@test.dev", is_private_email=False,
                         client_id=BUNDLE, refresh_token=encrypt_secret("apple-secret-rt")))
    await db.commit()
    cleo_id = cleo.id
    await _close(db, cleo, days_ago=5.9)

    assert await account_purge.purge_due(db) == 0
    assert await _exists(db, cleo_id)
    ident = (await db.execute(select(AppleIdentity).execution_options(populate_existing=True))).scalar_one()
    assert ident.refresh_token is not None
    assert sent == []

    requested = utcnow() - timedelta(days=6, minutes=1)
    await db.execute(update(User).where(User.id == cleo_id).values(deletion_requested_at=requested))
    await db.commit()
    assert await account_purge.purge_due(db) == 1
    assert not await _exists(db, cleo_id)
    assert [c[0] for c in remote.log] == ["apple", "apple"]
    assert len(sent) == 1 and sent[0]["to"] == ["rgpd@chapote.fr"]
    body = sent[0]["body"]
    assert str(cleo_id) in body and requested.isoformat(timespec="minutes") in body and "Apple" in body
    assert "apple-secret-rt" not in body and "cleo@test.dev" not in body


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_still_failing_from_the_fifth_day_alerts_at_most_once_a_day(pg_session, remote, sent, files,
                                                                                monkeypatch):
    db = pg_session
    dan, eva = await _user(db, "dan@test.dev"), await _user(db, "eva@test.dev")
    await db.commit()
    dan_id, eva_id = dan.id, eva.id
    await _close(db, dan, days_ago=5.1)
    await _close(db, eva, days_ago=4.9)

    async def broken(db_, user_id, email, org_ids):
        raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken)
    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 1 and f"Compte : {dan_id}\n" in sent[0]["body"] and "RuntimeError" in sent[0]["body"]
    alerted = (await db.execute(select(User.deletion_alerted_at).where(User.id == dan_id))).scalar_one()
    assert alerted is not None

    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 1

    await db.execute(update(User).where(User.id == dan_id).values(deletion_alerted_at=utcnow() - timedelta(hours=25)))
    await db.commit()
    assert await account_purge.purge_due(db) == 0
    assert len(sent) == 2 and f"Compte : {dan_id}\n" in sent[1]["body"]
    assert all(f"Compte : {eva_id}\n" not in m["body"] for m in sent)


# ------------------------------------------------------------------ révocations ---

def _tiktok(owner_id: int, open_id: str, access: str, refresh: str, access_in: timedelta, sandbox=False):
    now = utcnow()
    return TikTokAccount(owner_user_id=owner_id, connected_by_user_id=owner_id, open_id=open_id, display_name=open_id,
                         scopes=tt.SCOPES, access_token_enc=encrypt_secret(access),
                         refresh_token_enc=encrypt_secret(refresh), access_token_expires_at=now + access_in,
                         refresh_token_expires_at=now + timedelta(days=300), sandbox=sandbox)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_tiktok_is_revoked_although_the_closure_disconnected_the_accounts(pg_session, remote, sent, files):
    db = pg_session
    lea = await _user(db, "lea@test.dev")
    db.add_all([_tiktok(lea.id, "oid-valide", "acc-valide", "rft-valide", timedelta(hours=1)),
                _tiktok(lea.id, "oid-expire", "acc-expire", "rft-expire", -timedelta(hours=1)),
                _tiktok(lea.id, "oid-sb", "acc-sb", "rft-sb", timedelta(hours=1), sandbox=True),
                _tiktok(lea.id, "oid-sb-expire", "acc-sb-expire", "rft-sb-expire", -timedelta(minutes=1),
                        sandbox=True)])
    await db.commit()
    lea_id = lea.id
    await _close(db, lea)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount)
                             .where(TikTokAccount.revoked_at.is_(None)))).scalar_one() == 0

    assert await account_purge.purge_due(db) == 1
    assert sorted(remote.log) == sorted([
        ("tiktok", "acc-valide|False"),
        ("tiktok-refresh", "rft-expire|False"), ("tiktok", "neuf-rft-expire|False"),
        ("tiktok", "acc-sb|True"),
        ("tiktok-refresh", "rft-sb-expire|True"), ("tiktok", "neuf-rft-sb-expire|True")])
    assert not await _exists(db, lea_id)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_drive_she_linked_in_someone_elses_space_is_revoked_and_shown_disconnected(pg_session, remote, sent,
                                                                                       files):
    db = pg_session
    lea, omar = await _user(db, "lea@test.dev"), await _user(db, "omar@test.dev")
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
    await _close(db, lea)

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
    assert not await _exists(db, lea_id)


# ------------------------------------------------------------------ fichiers et lignes en attente ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_group_photos_and_bot_images_leave_the_disk(pg_session, remote, sent, files):
    db = pg_session
    uploads, _media = files
    lea, omar = await _user(db, "lea@test.dev"), await _user(db, "omar@test.dev")
    solo = Organization(name="Solo", owner_user_id=lea.id)
    db.add(solo)
    await db.flush()
    db.add(Membership(user_id=lea.id, organization_id=solo.id, role="admin", permissions={}))
    groups = [CmGroup(owner_user_id=lea.id, name="Perso"), CmGroup(organization_id=solo.id, name="Équipe"),
              CmGroup(owner_user_id=omar.id, name="Omar")]
    db.add_all(groups)
    url = f"{settings.API_URL}/uploads"
    db.add_all([Bot(name="Bot de Léa", owner_user_id=lea.id, design_json={"avatarImage": f"{url}/bot-lea.png"}),
                Bot(name="Bot d'équipe", organization_id=solo.id, design_json={"avatarImage": f"{url}/partage.png"}),
                Bot(name="Bot d'Omar", owner_user_id=omar.id, design_json={"avatarImage": f"{url}/partage.png"})])
    await db.commit()
    photos = {}
    for g in groups:
        photos[g.name] = cm_group_avatars.directory() / f"{g.id}.png"
        photos[g.name].write_bytes(b"png")
    for name in ("bot-lea.png", "partage.png"):
        (uploads / name).write_bytes(b"png")
    await _close(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert not photos["Perso"].exists() and not photos["Équipe"].exists() and photos["Omar"].exists()
    assert not (uploads / "bot-lea.png").exists()
    assert (uploads / "partage.png").exists()
    assert (await db.execute(select(CmGroup.name))).scalars().all() == ["Omar"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_pending_invitations_shares_and_transfers_to_her_address_are_deleted(pg_session, remote, sent, files):
    db = pg_session
    lea, omar = await _user(db, "lea@test.dev"), await _user(db, "omar@test.dev")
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
    await _close(db, lea)

    assert await account_purge.purge_due(db) == 1
    assert (await db.execute(select(Invitation.email))).scalars().all() == ["zoe@test.dev"]
    assert (await db.execute(select(CmGroupShare.email))).scalars().all() == ["zoe@test.dev"]
    transfers = (await db.execute(select(CmTransfer.account_id).order_by(CmTransfer.account_id))).scalars().all()
    assert transfers == [2, 3]


# ------------------------------------------------------------------ échecs et reprise ---

@pytest.mark.real_db
@pytest.mark.asyncio
async def test_member_added_after_closure_blocks_the_purge_without_erasing_anything(pg_session, remote, sent, files):
    db = pg_session
    lea, omar = await _user(db, "lea@test.dev"), await _user(db, "omar@test.dev")
    solo = Organization(name="Solo", owner_user_id=lea.id)
    db.add(solo)
    await db.flush()
    db.add_all([Membership(user_id=lea.id, organization_id=solo.id, role="admin", permissions={}),
                Bot(name="Bot d'équipe", organization_id=solo.id),
                TikTokAccount(organization_id=solo.id, connected_by_user_id=lea.id, open_id="oid-solo",
                              display_name="solo", scopes=tt.SCOPES, access_token_enc=encrypt_secret("a"),
                              refresh_token_enc=encrypt_secret("r"),
                              access_token_expires_at=utcnow() + timedelta(hours=1))])
    await db.commit()
    lea_id, solo_id = lea.id, solo.id
    await _close(db, lea, days_ago=4.9)
    db.add(Membership(user_id=omar.id, organization_id=solo_id, role="member", permissions={}))
    await db.commit()

    assert await account_purge.purge_due(db) == 0
    assert sent == []
    await db.execute(update(User).where(User.id == lea_id).values(deletion_requested_at=utcnow() - timedelta(days=5.1)))
    await db.commit()
    assert await account_purge.purge_due(db) == 0

    assert await _exists(db, lea_id)
    assert remote.log == []
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 1
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Bot d'équipe"]
    assert len(sent) == 1 and f"Compte : {lea_id}\n" in sent[0]["body"]
    assert "équipe dont la personne est propriétaire avec d'autres membres" in sent[0]["body"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_purge_resumes_after_a_failure_once_the_network_accounts_are_erased(pg_session, remote, sent, files,
                                                                                monkeypatch):
    db = pg_session
    lea = await _user(db, "lea@test.dev")
    db.add_all([_tiktok(lea.id, "oid-1", "acc-1", "rft-1", timedelta(hours=1)),
                _tiktok(lea.id, "oid-2", "acc-2", "rft-2", timedelta(hours=1)), Bot(name="Perso", owner_user_id=lea.id)])
    await db.commit()
    lea_id = lea.id
    await _close(db, lea)
    real = account_purge._delete_rows

    async def broken(db_, user_id, email, org_ids):
        raise RuntimeError("panne")

    monkeypatch.setattr(account_purge, "_delete_rows", broken)
    assert await account_purge.purge_due(db) == 0
    assert await _exists(db, lea_id)
    assert (await db.execute(select(func.count()).select_from(TikTokAccount))).scalar_one() == 0
    assert (await db.execute(select(Bot.name))).scalars().all() == ["Perso"]
    assert sorted(remote.log) == [("tiktok", "acc-1|False"), ("tiktok", "acc-2|False")]

    monkeypatch.setattr(account_purge, "_delete_rows", real)
    assert await account_purge.purge_due(db) == 1
    assert not await _exists(db, lea_id)
    assert await _rows_citing(db, lea_id) == {}
    assert len(remote.log) == 2
    assert sent == []


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_accounts_stuck_at_the_head_never_starve_the_others(pg_session, remote, sent, files):
    db = pg_session
    remote.apple_ok = False
    now = utcnow()
    for i in range(account_purge.BATCH + 1):
        stuck = User(email=f"bloque{i}@test.dev", name="b", hashed_password="x", is_active=False,
                     deletion_requested_at=now - timedelta(days=2, minutes=i))
        db.add(stuck)
        await db.flush()
        db.add(AppleIdentity(user_id=stuck.id, sub=f"s-{i}", email=stuck.email, is_private_email=False,
                             client_id=BUNDLE, refresh_token=encrypt_secret(f"rt-{i}")))
    normal = User(email="normal@test.dev", name="n", hashed_password="x", is_active=False,
                  deletion_requested_at=now - timedelta(hours=1))
    db.add(normal)
    await db.commit()
    normal_id = normal.id

    assert await account_purge.purge_due(db) == 1
    assert not await _exists(db, normal_id)
    assert (await db.execute(select(func.count()).select_from(User))).scalar_one() == account_purge.BATCH + 1


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_a_pass_out_of_time_is_resumed_where_it_stopped(pg_session, remote, sent, files, monkeypatch):
    db = pg_session
    ana, ben = await _user(db, "ana@test.dev"), await _user(db, "ben@test.dev")
    await db.commit()
    ana_id, ben_id = ana.id, ben.id
    await _close(db, ana)
    await _close(db, ben)
    ticks = iter(range(1, 100))
    monkeypatch.setattr(account_purge, "time", SimpleNamespace(monotonic=lambda: next(ticks)))

    assert await account_purge.purge_due(db, budget=1.5) == 1
    assert not await _exists(db, ana_id) and await _exists(db, ben_id)
    assert account_purge._resume_after == ana_id
    assert await account_purge.purge_due(db, budget=1.5) == 1
    assert not await _exists(db, ben_id)
    assert account_purge._resume_after == 0


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_an_account_locked_by_another_worker_is_left_to_it(pg_session, pg_engine, remote, sent, files):
    db = pg_session
    lea = await _user(db, "lea@test.dev")
    await db.commit()
    lea_id = lea.id
    await _close(db, lea)
    async with pg_engine.connect() as other_worker:
        await other_worker.execute(text("SELECT pg_advisory_xact_lock(:k, :id)"),
                                   {"k": account_purge.LOCK_CLASS, "id": lea_id})
        assert await account_purge.purge_user(db, lea_id) == "busy"
        assert await _exists(db, lea_id)
    assert await account_purge.purge_user(db, lea_id) == "purged"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_failure_alert_date_is_claimed_once_and_given_back_if_the_mail_fails(pg_session, monkeypatch):
    db = pg_session
    dan = await _user(db, "dan@test.dev")
    await db.commit()
    dan_id = dan.id
    await _close(db, dan, days_ago=5.5)
    outcomes = [False, True]
    mails = []

    async def send(to, subject, body, **kw):
        mails.append(body)
        return outcomes.pop(0)

    monkeypatch.setattr(account_purge, "send_email", send)

    async def alerted():
        return (await db.execute(select(User.deletion_alerted_at).where(User.id == dan_id)
                                 .execution_options(populate_existing=True))).scalar_one()

    now = utcnow()
    await account_purge._on_failure(db, dan_id, "RuntimeError", now)
    assert len(mails) == 1 and await alerted() is None

    await account_purge._on_failure(db, dan_id, "RuntimeError", now)
    assert len(mails) == 2 and await alerted() == now
    await account_purge._on_failure(db, dan_id, "RuntimeError", now + timedelta(minutes=1))
    assert len(mails) == 2 and await alerted() == now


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
    old = await _user(db, email, auth_source="local" if method == "register" else method)
    db.add(AppleIdentity(user_id=old.id, sub="s-same", email=email, is_private_email=False, client_id=BUNDLE))
    await db.commit()
    old_id = old.id
    await _close(db, old)
    assert await account_purge.purge_due(db) == 1

    async def google_claims(credential):
        return {"email": credential, "name": "Nouveau"}

    async def apple_claims(id_token, nonce):
        return {"sub": "s-same", "email": email, "email_verified": True, "is_private_email": False,
                "exp": int(time.time()) + 600, "aud": BUNDLE}

    async def no_avatar(_url):
        return None

    monkeypatch.setattr(auth_router, "verify_google_id_token", google_claims)
    monkeypatch.setattr(auth_router, "verify_apple_id_token", apple_claims)
    monkeypatch.setattr(auth_router, "fetch_and_store_avatar", no_avatar)
    requests = {"register": ("/api/auth/register", {"email": email, "password": _PW, "name": "Nouveau"}),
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
