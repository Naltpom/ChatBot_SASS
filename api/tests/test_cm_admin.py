"""Chapote CM — administration de la plateforme : accès réservé aux superadmins (et re-vérification d'une session
de confiance), niveaux des notifications appliqués par le catalogue, textes légaux versionnés (brouillon,
publication, version en vigueur et prochaine), acceptation par personne, e-mails de publication par lots et
jamais deux fois, « Quoi de neuf » (visibilité, pastille des nouveautés pas encore vues), carnet des user stories. Vraie base jetable ;
aucun envoi réel."""
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.database import get_db
from src.core.security import AUTH_COOKIE_NAME, create_dashboard_token
from src.core.time import utcnow
from src.main import app
from src.models.cm import CmProfile
from src.models.cm_admin import CmChangelogEntry, CmLegalAcceptance, CmLegalEmail, CmLegalVersion, CmNotifLevel
from src.models.cm_mobile import CmUserIdentity
from src.models.user import User, UserApp
from src.services import cm_admin_levels, cm_changelog, cm_legal, email_service
from src.services import cm_notif_catalog as catalog
from src.services.cm_notif_prefs import prefs_of

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]


@pytest.fixture
def db_app(pg_session):
    async def _get_db():
        yield pg_session

    app.dependency_overrides[get_db] = _get_db
    catalog.set_level_loader(cm_admin_levels.load_levels)     # un autre test du catalogue peut l'avoir retiré
    yield pg_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def mails(monkeypatch):
    """E-mails capturés (jamais envoyés) ; `fail` : adresses dont l'envoi échoue."""
    sent: list[dict] = []
    fail: set[str] = set()

    async def deliver(to, subject, text, **kw):
        sent.append({"to": to[0], "subject": subject, "text": text, **kw})
        return to[0] not in fail
    monkeypatch.setattr(email_service, "deliver_account_email", deliver)
    monkeypatch.setattr(settings, "CM_URL", "https://cm.chapote.test")
    return sent, fail


async def _user(db, email, *, superadmin=False, cm=True, created=None, lang=None, **kw) -> User:
    u = User(email=email, hashed_password="x", name=email.split("@")[0].capitalize() + " Test",
             is_superadmin=superadmin, **{"is_active": True, **kw})
    if created:
        u.created_at = created
    db.add(u)
    await db.flush()
    if cm:
        db.add(UserApp(user_id=u.id, app="cm"))
    if lang:
        db.add(CmProfile(user_id=u.id, language=lang, prefs_rev=0))
    await db.flush()
    if superadmin:                 # ancien superadmin = admin de chaque app (tests/app_admins.py)
        from app_admins import make_admin
        await make_admin(db, u)
    return u


def _client(user: User, **token) -> httpx.AsyncClient:
    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                          headers={"X-Chapote-App": "cm"})
    c.cookies.set(AUTH_COOKIE_NAME, create_dashboard_token(user.id, **token))
    return c


ADMIN_ROUTES = [("GET", "/api/cm/admin", None), ("GET", "/api/cm/admin/notifications", None),
                ("PUT", "/api/cm/admin/notifications/failed", {"level": "info"}),
                ("DELETE", "/api/cm/admin/notifications/failed", None), ("GET", "/api/cm/admin/legal", None),
                ("PUT", "/api/cm/admin/legal/terms/draft", {"content": "# CGU"}),
                ("POST", "/api/cm/admin/legal/terms/publish", None), ("GET", "/api/cm/admin/changelog", None),
                ("POST", "/api/cm/admin/changelog", {"title": "x", "body": "y"}),
                ("GET", "/api/cm/admin/user-stories", None),
                ("POST", "/api/cm/admin/user-stories", {"title": "x", "story": "y"}),
                ("GET", "/api/cm/admin/features", None), ("PUT", "/api/cm/admin/features/flags", {"default": True}),
                ("GET", "/api/cm/admin/users", None), ("PUT", "/api/cm/admin/users/1/features/flags", {"enabled": True})]


# --------------------------------------------------------------------------
# Accès
# --------------------------------------------------------------------------

async def test_admin_is_for_superadmins_only_with_step_up_in_production(db_app, monkeypatch):
    db = db_app
    member = await _user(db, "member@t.dev")
    boss = await _user(db, "boss@t.dev", superadmin=True, totp_enabled=True)
    await db.commit()
    async with _client(member) as c:
        for method, path, body in ADMIN_ROUTES:
            r = await c.request(method, path, json=body)
            assert r.status_code == 403 and r.json()["detail"] == "Réservé aux administrateurs", path
    async with _client(boss) as c:
        assert (await c.get("/api/cm/admin")).status_code == 200
    # Production : la session ouverte par un appareil de confiance seul doit être re-vérifiée.
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "TWOFA_ENFORCE_ADMIN", True)
    async with _client(boss, trusted=True) as c:
        for method, path, body in ADMIN_ROUTES:
            r = await c.request(method, path, json=body)
            assert r.status_code == 403 and r.json()["detail"] == "twofa_session_required", path
    async with _client(boss, mfa=True) as c:
        assert (await c.get("/api/cm/admin/notifications")).status_code == 200
    # Les routes de tout le monde ne demandent pas d'être admin.
    async with _client(member) as c:
        assert (await c.get("/api/cm/legal/pending")).json() == {"pending": []}
        assert (await c.get("/api/cm/changelog/unseen")).json() == {"unseen": 0}


# --------------------------------------------------------------------------
# Niveaux des notifications
# --------------------------------------------------------------------------

async def test_notification_levels_are_applied_by_the_catalog(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    person = await _user(db, "p@t.dev")
    await db.commit()
    assert (await catalog.levels(db))["failed"] == "important"
    async with _client(boss) as c:
        r = await c.put("/api/cm/admin/notifications/failed", json={"level": "info"})
        assert r.status_code == 200
        failed = next(t for t in r.json()["types"] if t["key"] == "failed")
        assert failed["level"] == "info" and failed["default_level"] == "important" and failed["overridden"]
        assert failed["email_offered"] is False and failed["defaults"] == {"phone": True, "web": True, "email": False}
        assert [lv["key"] for lv in r.json()["levels"]] == ["critique", "important", "info"]
        # Le moteur d'envoi et la page Notifications lisent le niveau de l'admin.
        assert (await catalog.levels(db))["failed"] == "info"
        assert not (await prefs_of(db, person.id)).wants("failed", "email")
        assert (await prefs_of(db, person.id)).wants("failed", "phone")
        r = await c.put("/api/cm/admin/notifications/published", json={"level": "important"})
        assert next(t for t in r.json()["types"] if t["key"] == "published")["overridden"]
        assert (await c.get("/api/cm/admin")).json()["notifications"] == {"types": len(catalog.TYPES), "overridden": 2}
        # Revenir au niveau du catalogue efface le réglage ; « Réinitialiser » aussi.
        await c.put("/api/cm/admin/notifications/published", json={"level": "info"})
        await c.delete("/api/cm/admin/notifications/failed")
        assert (await db.scalar(select(func.count()).select_from(CmNotifLevel))) == 0
        assert (await catalog.levels(db))["failed"] == "important"
        assert (await c.put("/api/cm/admin/notifications/inconnu", json={"level": "info"})).status_code == 404
        assert (await c.put("/api/cm/admin/notifications/failed", json={"level": "futile"})).status_code == 422
    # Sans base (appel hors requête) : niveaux du catalogue.
    assert (await catalog.levels(None))["failed"] == "important"


async def test_unreadable_admin_levels_keep_the_callers_transaction(db_app):
    """Le chargeur lit dans un SAVEPOINT : une erreur n'abîme pas la transaction de l'appelant."""
    db = db_app
    u = await _user(db, "p@t.dev")

    async def broken(session):
        async with session.begin_nested():
            await session.execute(text("SELECT count(*) FROM table_absente"))
        return {}
    catalog.set_level_loader(broken)
    try:
        assert (await catalog.levels(db))["failed"] == "important"
    finally:
        catalog.set_level_loader(cm_admin_levels.load_levels)
    assert (await db.get(User, u.id)).email == "p@t.dev"      # la transaction est toujours utilisable


# --------------------------------------------------------------------------
# Textes légaux : versions
# --------------------------------------------------------------------------

async def test_legal_versions_draft_publish_current_and_upcoming(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await db.commit()
    async with _client(boss) as c:
        # Rien de publié : la page garde son texte d'origine.
        assert (await c.get("/api/cm/legal/terms")).status_code == 404
        r = await c.put("/api/cm/admin/legal/terms/draft", json={"content": "# CGU v1\n\nTexte.", "notify": False})
        terms = next(d for d in r.json() if d["kind"] == "terms")
        assert terms["draft"]["content"] == "# CGU v1\n\nTexte." and terms["versions"] == [] and terms["url"] == "/terms"
        assert [d["kind"] for d in r.json()] == ["terms", "privacy", "sales"]
        assert (await c.get("/api/cm/legal/terms")).status_code == 404            # un brouillon reste invisible
        r = await c.post("/api/cm/admin/legal/terms/publish")
        terms = next(d for d in r.json() if d["kind"] == "terms")
        assert terms["draft"] is None and terms["current"] == 1 and terms["versions"][0]["version"] == 1
        r = await c.get("/api/cm/legal/terms")
        assert r.json()["version"] == 1 and r.json()["content"].startswith("# CGU v1") and r.json()["in_force"]
        assert r.json()["upcoming"] is None and r.json()["url"] == "/terms?version=1"
        # Version 2, en vigueur dans 10 jours : la 1 reste affichée, avec un lien vers la prochaine.
        day = (utcnow() + timedelta(days=10)).date().isoformat()
        await c.put("/api/cm/admin/legal/terms/draft", json={"content": "# CGU v2", "content_en": "# Terms v2",
                                                             "summary": "Nouvelle rubrique.", "effective_at": day})
        assert (await c.post("/api/cm/admin/legal/terms/publish")).status_code == 200
        r = await c.get("/api/cm/legal/terms")
        assert r.json()["version"] == 1 and r.json()["upcoming"]["version"] == 2
        assert r.json()["upcoming"]["url"] == "/terms?version=2"
        r = await c.get("/api/cm/legal/terms?version=2", headers={"X-Chapote-Lang": "en"})
        assert r.json()["content"] == "# Terms v2" and r.json()["in_force"] is False and r.json()["title"] == "Terms of use"
        assert (await c.get("/api/cm/legal/terms?version=9")).status_code == 404
        assert (await c.get("/api/cm/legal/privacy")).status_code == 404
        # Une version publiée ne change plus : modifier = nouveau brouillon (numéro suivant).
        await c.put("/api/cm/admin/legal/terms/draft", json={"content": "# CGU v3", "notify": False})
        v2 = (await db.execute(select(CmLegalVersion).where(CmLegalVersion.version == 2))).scalar_one()
        await db.refresh(v2)
        assert v2.content == "# CGU v2"
        r = await c.delete("/api/cm/admin/legal/terms/draft")
        assert next(d for d in r.json() if d["kind"] == "terms")["draft"] is None
        # Règles de publication.
        assert (await c.post("/api/cm/admin/legal/terms/publish")).status_code == 404       # pas de brouillon
        assert (await c.put("/api/cm/admin/legal/privacy/draft", json={"content": "  "})).status_code == 400
        await c.put("/api/cm/admin/legal/privacy/draft", json={"content": "# Confidentialité", "requires_acceptance": True})
        r = await c.post("/api/cm/admin/legal/privacy/publish")
        assert r.status_code == 400 and "Résumez" in r.json()["detail"]                       # résumé obligatoire
        past = (utcnow() - timedelta(days=5)).date().isoformat()
        await c.put("/api/cm/admin/legal/privacy/draft", json={"summary": "Durées", "effective_at": past})
        assert (await c.post("/api/cm/admin/legal/privacy/publish")).status_code == 400       # date passée
        assert (await c.put("/api/cm/admin/legal/privacy/draft", json={"effective_at": "demain"})).status_code == 400
        assert (await c.put("/api/cm/admin/legal/cgu/draft", json={"content": "x"})).status_code == 404
        dash = (await c.get("/api/cm/admin")).json()["legal"]
        assert dash[0] == {"kind": "terms", "title": "Conditions d’utilisation", "current": 1, "upcoming": 2, "draft": False}
        assert dash[1]["draft"] is True
    assert (await db.scalar(select(func.count()).select_from(CmLegalVersion).where(CmLegalVersion.version.is_(None)))) == 1


# --------------------------------------------------------------------------
# Textes légaux : acceptation
# --------------------------------------------------------------------------

async def _publish(db, kind="terms", *, accept=True, notify=False, content="# v", by=None, now=None) -> CmLegalVersion:
    await cm_legal.save_draft(db, kind, {"content": content, "summary": "Résumé", "requires_acceptance": accept,
                                         "notify": notify}, by)
    v = await cm_legal.publish(db, kind, by, now=now)
    await db.commit()
    return v


async def test_acceptance_is_asked_to_people_signed_up_before_and_covers_older_versions(db_app):
    db = db_app
    old = await _user(db, "old@t.dev", created=utcnow() - timedelta(days=30))
    await db.commit()
    v1 = await _publish(db, accept=True)
    new = await _user(db, "new@t.dev")           # inscrit après la publication : a accepté le texte du moment
    await db.commit()
    assert [v.id for v in await cm_legal.pending(db, old)] == [v1.id]
    assert await cm_legal.pending(db, new) == []
    async with _client(old) as c:
        r = await c.get("/api/cm/legal/pending")
        item = r.json()["pending"][0]
        assert item["id"] == v1.id and item["kind"] == "terms" and item["summary"] == "Résumé" and "content" not in item
        assert item["url"] == "/terms?version=1"
        assert (await c.post("/api/cm/legal/accept", json={"ids": [999]})).status_code == 404
        r = await c.post("/api/cm/legal/accept", json={"ids": [v1.id]})
        assert r.json() == {"pending": []}
        assert (await c.post("/api/cm/legal/accept", json={"ids": [v1.id]})).status_code == 200    # rejouer : rien
    row = (await db.execute(select(CmLegalAcceptance).where(CmLegalAcceptance.user_id == old.id))).scalar_one()
    assert row.via == "web"
    # Version 2 sans accord demandé : rien à faire. Version 3 avec accord : redemandé, même à « new ».
    await _publish(db, accept=False, content="# v2")
    assert await cm_legal.pending(db, old) == [] and await cm_legal.pending(db, new) == []
    v3 = await _publish(db, accept=True, content="# v3")
    assert [v.id for v in await cm_legal.pending(db, old)] == [v3.id]
    assert [v.id for v in await cm_legal.pending(db, new)] == [v3.id]
    # Accepter une version plus récente couvre la précédente ; l'app est notée « app ».
    v4 = await _publish(db, accept=False, content="# v4")
    async with _client(new) as c:
        r = await c.post("/api/cm/legal/accept", json={"ids": [v4.id]}, headers={"X-Chapote-App": "cm-mobile"})
        assert r.json() == {"pending": []}
    assert (await db.execute(select(CmLegalAcceptance.via).where(CmLegalAcceptance.user_id == new.id))).scalar_one() == "app"
    # Deux textes à accepter : un seul « J'accepte » pour les deux.
    p = await _publish(db, "privacy", accept=True)
    assert {v.kind for v in await cm_legal.pending(db, old)} == {"terms", "privacy"}
    async with _client(old) as c:
        ids = [x["id"] for x in (await c.get("/api/cm/legal/pending")).json()["pending"]]
        assert set(ids) == {v3.id, p.id}
        assert (await c.post("/api/cm/legal/accept", json={"ids": ids})).json() == {"pending": []}
    # Suivi dans l'admin : accords sur le nombre de personnes concernées.
    out = await cm_legal.admin_out(db, None)
    terms = next(d for d in out if d["kind"] == "terms")
    v3_row = next(v for v in terms["versions"] if v["version"] == 3)
    assert v3_row["accepted"] == 1 and v3_row["audience"] == 2


# --------------------------------------------------------------------------
# Textes légaux : e-mails de publication
# --------------------------------------------------------------------------

async def test_publication_emails_reach_cm_users_once_in_their_language(db_app, pg_engine, mails, monkeypatch):
    db = db_app
    sent, fail = mails
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    before = utcnow() - timedelta(days=3)
    fr = await _user(db, "fr@t.dev", created=before)
    en = await _user(db, "en@t.dev", created=before, lang="en")
    app_only = await _user(db, "app@t.dev", created=before, cm=False)
    from datetime import date
    db.add(CmUserIdentity(user_id=app_only.id, first_name="App", last_name="Only", birth_date=date(1990, 1, 1),
                          terms_version="2026-11", terms_accepted_at=before))
    await _user(db, "chatbot@t.dev", created=before, cm=False)               # client de chapote.fr seulement
    await _user(db, "off@t.dev", created=before, is_active=False)
    bounce = await _user(db, "bounce@t.dev", created=before)
    fail.add("bounce@t.dev")
    await db.commit()
    monkeypatch.setattr(cm_legal, "BATCH", 2)
    v = await _publish(db, accept=True, notify=True)
    assert v.emails_total == 4
    late = await _user(db, "late@t.dev")                                         # inscrit après : pas d'e-mail
    await db.commit()
    # Par lots de 2 par minute : 4 personnes = 2 passages, puis un passage qui constate la fin.
    assert await cm_legal.send_due(db, factory, background=False) == 2
    assert await cm_legal.send_due(db, factory, background=False) == 2
    assert await cm_legal.send_due(db, factory, background=False) == 0
    await db.refresh(v)
    assert v.emails_done_at is not None
    assert await cm_legal.send_due(db, factory, background=False) == 0           # tâche rejouée : rien de plus
    to = sorted(m["to"] for m in sent)
    assert to == ["app@t.dev", "bounce@t.dev", "en@t.dev", "fr@t.dev"] and late.email not in to
    by = {m["to"]: m for m in sent}
    assert by["en@t.dev"]["subject"] == "Our terms of use are changing" and by["en@t.dev"]["lang"] == "en"
    assert "Hi En," in by["en@t.dev"]["text"] and "A banner will ask for your agreement" in by["en@t.dev"]["text"]
    assert by["fr@t.dev"]["subject"] == "Nos conditions d’utilisation évoluent" and by["fr@t.dev"]["lang"] is None
    assert "Bonjour Fr," in by["fr@t.dev"]["text"] and "Ce qui change :\nRésumé" in by["fr@t.dev"]["text"]
    assert "https://cm.chapote.test/terms?version=1" in by["fr@t.dev"]["text"] and by["fr@t.dev"]["kind"] == "cm_legal"
    status = dict((await db.execute(select(CmLegalEmail.user_id, CmLegalEmail.status))).all())
    assert status[bounce.id] == "failed" and status[fr.id] == "sent" and status[en.id] == "sent"
    emails = next(x for x in (await cm_legal.admin_out(db, None))[0]["versions"])["emails"]
    assert emails == {"total": 4, "sent": 3, "failed": 1, "done": True}


async def test_publication_emails_never_sent_twice(db_app, pg_engine, mails):
    """Ligne posée avant l'envoi : un lot en cours bloque le suivant, une réservation perdue n'est pas renvoyée,
    une ligne déjà là (autre serveur) n'est pas renvoyée."""
    db = db_app
    sent, _ = mails
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    before = utcnow() - timedelta(days=3)
    a = await _user(db, "a@t.dev", created=before)
    b = await _user(db, "b@t.dev", created=before)
    c = await _user(db, "c@t.dev", created=before)
    await db.commit()
    v = await _publish(db, notify=True)
    db.add(CmLegalEmail(version_id=v.id, user_id=a.id, status="sent", sent_at=utcnow()))           # déjà servi
    db.add(CmLegalEmail(version_id=v.id, user_id=b.id, status="reserved", created_at=utcnow()))    # envoi en cours
    await db.commit()
    assert await cm_legal.send_due(db, factory, background=False) == 0          # lot en cours : on attend
    assert sent == []
    # Le serveur qui envoyait s'est arrêté : la réservation devient un échec, jamais renvoyée.
    row = (await db.execute(select(CmLegalEmail).where(CmLegalEmail.user_id == b.id))).scalar_one()
    row.created_at = utcnow() - cm_legal.STALE - timedelta(minutes=1)
    await db.commit()
    assert await cm_legal.send_due(db, factory, background=False) == 1
    assert [m["to"] for m in sent] == [c.email]
    assert await cm_legal.send_due(db, factory, background=False) == 0
    await db.refresh(row)
    assert row.status == "failed"
    # Publication sans e-mail : rien n'est envoyé.
    v2 = await _publish(db, notify=False, content="# v2")
    assert v2.emails_total == 0 and v2.emails_done_at is not None
    assert await cm_legal.send_due(db, factory, background=False) == 0 and len(sent) == 1


def test_publication_email_text():
    v = CmLegalVersion(kind="privacy", version=3, summary="Durées de conservation.", summary_en="Retention periods.",
                       requires_acceptance=False, effective_at=cm_legal.parse_day("2027-01-01"), published_at=utcnow())
    subject, text = cm_legal.build_email(v, "Lou", None)
    assert subject == "Notre politique de confidentialité évolue"
    assert "La politique de confidentialité de Chapote CM change le 1 janvier 2027." in text
    assert "Vous n’avez rien à faire." in text and "/privacy?version=3" in text
    subject, text = cm_legal.build_email(v, "Lou", "en")
    assert subject == "Our privacy policy is changing" and "changes on January 1, 2027." in text and "Retention periods." in text
    assert cm_legal.parse_day("2027-07-01").hour == 22                       # minuit à Paris (été) en UTC


# --------------------------------------------------------------------------
# « Quoi de neuf »
# --------------------------------------------------------------------------

async def test_changelog_admin_and_visibility(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await db.commit()
    async with _client(boss) as c:
        r = await c.post("/api/cm/admin/changelog", json={"title": "Sans texte"})
        assert r.status_code == 400 and r.json()["detail"] == "Texte obligatoire."
        r = await c.post("/api/cm/admin/changelog", json={"title": "Partage", "body": "Invitez par lien.", "platform": "web"})
        assert r.status_code == 201 and r.json()["state"] == "draft" and r.json()["platform"] == "web"
        eid = r.json()["id"]
        assert (await c.get("/api/cm/changelog?platform=web")).json() == []         # brouillon : invisible
        r = await c.patch(f"/api/cm/admin/changelog/{eid}", json={"published": True, "title_en": "Sharing"})
        assert r.json()["state"] == "published"
        assert [e["title"] for e in (await c.get("/api/cm/changelog?platform=web")).json()] == ["Partage"]
        assert (await c.get("/api/cm/changelog?platform=app")).json() == []         # réservée au site
        en = (await c.get("/api/cm/changelog?platform=web", headers={"X-Chapote-Lang": "en"})).json()[0]
        assert en["title"] == "Sharing" and en["body"] == "Invitez par lien."      # texte anglais vide : le français
        future = (utcnow() + timedelta(days=2)).isoformat() + "Z"
        r = await c.post("/api/cm/admin/changelog", json={"title": "Bientôt", "body": "…", "published": True, "date": future})
        assert r.json()["state"] == "scheduled"
        assert len((await c.get("/api/cm/changelog")).json()) == 1                  # programmée : pas encore
        assert [e["title"] for e in (await c.get("/api/cm/admin/changelog?q=bient")).json()] == ["Bientôt"]
        assert (await c.patch(f"/api/cm/admin/changelog/{eid}", json={"platform": "tv"})).status_code == 422
        assert (await c.patch(f"/api/cm/admin/changelog/{eid}", json={"date": "hier"})).status_code == 400
        assert (await c.delete(f"/api/cm/admin/changelog/{eid}")).json() == {"ok": True}
        assert (await c.delete(f"/api/cm/admin/changelog/{eid}")).status_code == 404
        assert (await c.get("/api/cm/admin")).json()["changelog"] == {"published": 1, "drafts": 0, "last": None}


async def test_changelog_unseen_count(db_app):
    db = db_app
    now = utcnow()
    old = await _user(db, "old@t.dev", created=now - timedelta(days=60))
    newbie = await _user(db, "newbie@t.dev", created=now - timedelta(days=1))

    def entry(title, days_ago, platform="all", published=True):
        db.add(CmChangelogEntry(title=title, body="…", platform=platform, published=published,
                                published_at=now - timedelta(days=days_ago), created_at=now, updated_at=now))
    entry("Ancienne", 30)
    entry("Site", 3, "web")
    entry("App", 2, "app")
    entry("Brouillon", 1, published=False)
    entry("Programmée", -3)
    await db.commit()
    assert await cm_changelog.unseen(db, old, "web") == 2 and await cm_changelog.unseen(db, old, "app") == 2
    assert await cm_changelog.unseen(db, newbie, "web") == 0      # nouveau compte : rien de « nouveau » d'avant
    async with _client(old) as c:
        items = (await c.get("/api/cm/changelog?platform=web")).json()
        assert [(e["title"], e["new"]) for e in items] == [("Site", True), ("Ancienne", True)]
        assert (await c.get("/api/cm/changelog/unseen?platform=web")).json() == {"unseen": 2}
        assert (await c.post("/api/cm/changelog/seen")).json() == {"ok": True}
        assert (await c.get("/api/cm/changelog/unseen?platform=web")).json() == {"unseen": 0}
        assert not any(e["new"] for e in (await c.get("/api/cm/changelog?platform=web")).json())
    db.add(CmChangelogEntry(title="Toute neuve", body="…", platform="all", published=True,
                            published_at=utcnow() + timedelta(seconds=30), created_at=now, updated_at=now))
    await db.commit()
    later = utcnow() + timedelta(minutes=2)
    assert await cm_changelog.unseen(db, old, "web", now=later) == 1


async def test_changelog_draft_published_later_counts_as_new(db_app):
    """Brouillon écrit il y a trois jours, publié aujourd'hui : il prend la date de publication, donc il est
    « nouveau » pour qui a ouvert la page entre-temps (sinon : aucune pastille, rangé sous des plus récentes)."""
    db = db_app
    now = utcnow()
    boss = await _user(db, "boss@t.dev", superadmin=True)
    reader = await _user(db, "reader@t.dev", created=now - timedelta(days=60))
    draft = CmChangelogEntry(title="Brouillon", body="…", platform="all", published=False,
                             published_at=now - timedelta(days=3), created_at=now - timedelta(days=3), updated_at=now)
    db.add(draft)
    await db.commit()
    await cm_changelog.mark_seen(db, reader, now=now - timedelta(days=1))
    await db.commit()
    async with _client(boss) as c:
        old_date = (now - timedelta(days=3)).isoformat() + "Z"          # le formulaire renvoie la date du brouillon
        r = await c.patch(f"/api/cm/admin/changelog/{draft.id}", json={"published": True, "date": old_date})
        assert r.json()["state"] == "published"
    assert await cm_changelog.unseen(db, reader, "web", now=utcnow() + timedelta(seconds=5)) == 1
    async with _client(boss) as c:                                      # déjà publiée : la date choisie est gardée
        r = await c.patch(f"/api/cm/admin/changelog/{draft.id}", json={"date": old_date})
        assert r.json()["date"].startswith((now - timedelta(days=3)).date().isoformat())


async def test_publication_emails_not_closed_by_a_lot_taken_elsewhere(db_app, pg_engine, mails, monkeypatch):
    """Un lot vide parce qu'un autre serveur a réservé les mêmes personnes au même instant ne clôt pas l'envoi
    tant que d'autres attendent ; une erreur sur un e-mail n'arrête pas le lot."""
    db = db_app
    sent, _ = mails
    factory = async_sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)
    before = utcnow() - timedelta(days=3)
    await _user(db, "a@t.dev", created=before)
    await _user(db, "b@t.dev", created=before)
    await db.commit()
    v = await _publish(db, notify=True)
    real = cm_legal._reserve

    async def taken(db_, v_):
        return []
    monkeypatch.setattr(cm_legal, "_reserve", taken)
    assert await cm_legal.send_due(db, factory, background=False) == 0
    await db.refresh(v)
    assert v.emails_done_at is None                                             # deux personnes attendent encore
    monkeypatch.setattr(cm_legal, "_reserve", real)
    real_deliver = email_service.deliver_account_email

    async def flaky(to, subject, text, **kw):
        if to[0] == "a@t.dev":
            raise RuntimeError("smtp")
        return await real_deliver(to, subject, text, **kw)
    monkeypatch.setattr(email_service, "deliver_account_email", flaky)
    assert await cm_legal.send_due(db, factory, background=False) == 2
    assert [m["to"] for m in sent] == ["b@t.dev"]
    status = sorted((await db.execute(select(CmLegalEmail.status))).scalars().all())
    assert status == ["failed", "sent"]
    assert await cm_legal.send_due(db, factory, background=False) == 0
    await db.refresh(v)
    assert v.emails_done_at is not None


# --------------------------------------------------------------------------
# User stories
# --------------------------------------------------------------------------

async def test_user_stories_crud_order_and_dashboard(db_app):
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await db.commit()
    async with _client(boss) as c:
        assert (await c.get("/api/cm/admin")).json()["stories"] == {
            "idea": 0, "planned": 0, "in_progress": 0, "done": 0, "dropped": 0}
        r = await c.post("/api/cm/admin/user-stories", json={"title": "Sans récit"})
        assert r.status_code == 400 and r.json()["detail"] == "Récit obligatoire."
        r = await c.post("/api/cm/admin/user-stories", json={
            "title": "Couverture TikTok importée", "story": "En tant que…", "details": "## Contexte\r\nTimecode seul.",
            "area": " TikTok "})
        assert r.status_code == 201
        first = r.json()
        assert first["status"] == "idea" and first["priority"] == "medium" and first["area"] == "tiktok"
        assert first["details"] == "## Contexte\nTimecode seul."
        r = await c.post("/api/cm/admin/user-stories", json={"title": "Export CSV", "story": "En tant que…", "priority": "high"})
        assert [s["title"] for s in (await c.get("/api/cm/admin/user-stories")).json()] == ["Export CSV", "Couverture TikTok importée"]
        assert [s["title"] for s in (await c.get("/api/cm/admin/user-stories?q=timecode")).json()] == ["Couverture TikTok importée"]
        r = await c.patch(f"/api/cm/admin/user-stories/{first['id']}", json={"status": "planned", "details": "", "area": None})
        assert r.json()["status"] == "planned" and r.json()["details"] is None and r.json()["area"] is None
        assert r.json()["title"] == "Couverture TikTok importée"                    # champ absent : inchangé
        assert (await c.patch(f"/api/cm/admin/user-stories/{first['id']}", json={"status": "shipped"})).status_code == 422
        assert (await c.patch(f"/api/cm/admin/user-stories/{first['id']}", json={"title": " "})).status_code == 400
        assert (await c.get("/api/cm/admin")).json()["stories"]["planned"] == 1
        assert (await c.delete(f"/api/cm/admin/user-stories/{first['id']}")).json() == {"ok": True}
        assert (await c.delete(f"/api/cm/admin/user-stories/{first['id']}")).status_code == 404
        assert len((await c.get("/api/cm/admin/user-stories")).json()) == 1


# --------------------------------------------------------------------------
# Utilisateurs et fonctionnalités (services/cm_features.py)
# --------------------------------------------------------------------------

async def test_features_decide_user_then_default_then_auto(db_app):
    from src.services import cm_features, cm_flags
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    listed = await _user(db, "listed@t.dev")
    anna = await _user(db, "anna@t.dev")
    await db.commit()
    # Règle automatique : équipe Chapote seulement (plus aucune variable du serveur).
    assert await cm_features.has(db, boss, "flags")
    assert not await cm_features.has(db, anna, "flags") and not await cm_flags.user_open(db, anna)
    assert await cm_features.has(db, boss, "ig_trials_unlimited") and not await cm_features.has(db, anna, "ig_trials_unlimited")
    async with _client(boss) as c:
        feats = (await c.get("/api/cm/admin/features")).json()["features"]
        flags = next(f for f in feats if f["key"] == "flags")
        assert flags["default"] is None and "env_forced" not in flags and flags["users_on"] == 0
        # Exception de la personne : prime sur la règle automatique, dans les deux sens.
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/flags", json={"enabled": True, "note": "testeuse"})
        assert r.status_code == 200 and r.json()["features"]["flags"] == {"on": True, "source": "user", "override": True, "note": "testeuse"}
        r = await c.put(f"/api/cm/admin/users/{boss.id}/features/flags", json={"enabled": False})
        assert r.json()["features"]["flags"]["on"] is False
        # Sans « note » dans le corps : la note existante est gardée.
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/flags", json={"enabled": True})
        assert r.json()["features"]["flags"]["note"] == "testeuse"
    assert await cm_flags.user_open(db, anna) and not await cm_flags.user_open(db, boss)
    async with _client(anna) as c:
        assert (await c.get("/api/cm/config")).json()["features"]["flags"] is True
    async with _client(boss) as c:
        # Réglage global : vaut pour ceux qui n'ont pas d'exception.
        r = await c.put("/api/cm/admin/features/ig_trials_unlimited", json={"default": True})
        assert r.status_code == 200 and r.json()["default"] is True
        rows = (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()
        by = {u["email"]: u for u in rows["items"]}
        assert by["anna@t.dev"]["features"]["ig_trials_unlimited"] == {"on": True, "source": "default", "override": None, "note": None}
        assert by["boss@t.dev"]["is_staff"] and by["listed@t.dev"]["features"]["flags"]["source"] == "auto"
        assert {f["key"] for f in rows["features"]} >= {"flags", "ig_trials_unlimited"}
        # Filtre des exceptions, puis retour au défaut (null) qui efface l'exception.
        ov = (await c.get("/api/cm/admin/users", params={"filter": "override"})).json()
        assert {u["email"] for u in ov["items"]} == {"anna@t.dev", "boss@t.dev"} and ov["total"] == 2
        flags = (await c.get("/api/cm/admin/features")).json()["features"][0]
        assert (flags["users_on"], flags["users_off"]) == (1, 1)
        r = await c.put(f"/api/cm/admin/users/{boss.id}/features/flags", json={"enabled": None})
        assert r.json()["features"]["flags"] == {"on": True, "source": "auto", "override": None, "note": None}
        assert (await c.put("/api/cm/admin/features/ig_trials_unlimited", json={"default": None})).json()["default"] is None
        assert (await c.put("/api/cm/admin/features/nope", json={"default": True})).status_code == 404
        assert (await c.put("/api/cm/admin/users/999999/features/flags", json={"enabled": True})).status_code == 404
        assert (await c.get("/api/cm/admin")).json()["users"]["overrides"] == 1
        # Réglage global « activé pour tous » : vaut aussi quand la personne est inconnue (tiroir sans propriétaire).
        await c.put("/api/cm/admin/features/flags", json={"default": True})
    assert await cm_features.has(db, None, "flags") and await cm_flags.user_open(db, listed)


async def test_bricks_are_dynamic_features_listed_apart(db_app):
    from src.models.cm_admin import CmFeatureDefault
    from src.services import cm_features
    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    anna = await _user(db, "anna@t.dev")
    await db.commit()
    key = "brick.content.post.publish"
    socle = {f.key for f in cm_features.REGISTRY}
    assert await cm_features.has(db, boss, key) and not await cm_features.has(db, anna, key)
    async with _client(boss) as c:
        body = (await c.get("/api/cm/admin/features")).json()
        assert [f["key"] for f in body["features"]] == [f.key for f in cm_features.REGISTRY]
        assert all(set(f) == {"key", "label", "description", "auto", "default", "users_on", "users_off"}
                   for f in body["features"])
        brick = next(f for f in body["bricks"] if f["key"] == key)
        assert (brick["group"], brick["label"], brick["label_en"], brick["default"]) == (
            "content", "Publier", "Publish", None)
        assert (brick["description"], brick["description_en"]) == ("Publier sur …", "Publish on …")
        assert not any("{" in f["description"] or "{" in (f["description_en"] or "") for f in body["bricks"])
        width = CmFeatureDefault.key.type.length
        assert all(f["key"].startswith("brick.") and len(f["key"]) <= width for f in body["bricks"])

        r = await c.put(f"/api/cm/admin/features/{key}", json={"default": False})
        assert r.status_code == 200 and r.json()["default"] is False and r.json()["group"] == "content"
        assert not await cm_features.has(db, boss, key)
        rows = (await c.get("/api/cm/admin/users", params={"q": "t.dev"})).json()
        assert next(f for f in rows["bricks"] if f["key"] == key)["default"] is False
        assert all(set(u["features"]) == socle for u in rows["items"])

        r = await c.put(f"/api/cm/admin/features/{key}", json={"default": None})
        assert r.status_code == 200 and r.json()["default"] is None
        assert await cm_features.has(db, boss, key) and not await cm_features.has(db, anna, key)
        r = await c.put("/api/cm/admin/features/brick.content.post.nope", json={"default": False})
        assert r.status_code == 404

        assert (await c.put(f"/api/cm/admin/users/{anna.id}/features/nope", json={"enabled": True})).status_code == 404
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": True, "note": "essai"})
        assert r.status_code == 200 and set(r.json()["features"]) == socle
        assert await cm_features.has(db, anna, key)
        assert (await c.get("/api/cm/admin")).json()["users"]["overrides"] == 0
        assert (await c.get("/api/cm/admin/users", params={"filter": "override"})).json()["total"] == 0
        r = await c.put(f"/api/cm/admin/users/{anna.id}/features/{key}", json={"enabled": None})
        assert r.status_code == 200 and not await cm_features.has(db, anna, key)


async def test_failing_brick_producer_leaves_features_and_config_intact(db_app, monkeypatch, caplog):
    from src.services import cm_bricks, cm_features

    def broken():
        raise RuntimeError("registre externe injoignable")

    db = db_app
    boss = await _user(db, "boss@t.dev", superadmin=True)
    await db.commit()
    async with _client(boss) as c:
        before = (await c.get("/api/cm/config")).json()
    states = await cm_features.states_for(db, [boss])
    monkeypatch.setattr(cm_bricks, "_PRODUCERS", [*cm_bricks._PRODUCERS, broken])
    assert await cm_features.states_for(db, [boss]) == states
    assert await cm_features.has(db, boss, "brick.content.post.publish")
    async with _client(boss) as c:
        r = await c.get("/api/cm/config")
        assert r.status_code == 200 and r.json()["features"] == before["features"]
        assert r.json()["apps"] == before["apps"]
        assert (await c.get("/api/cm/admin/features")).status_code == 200
    assert "registre externe injoignable" in caplog.text
