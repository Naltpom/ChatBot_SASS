"""cm.chapote.fr : lancement (bêta privée, liste d'attente, maintenance) — services/cm_launch.py,
routers/cm_launch.py. Vraie base jetable."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmGroup, CmGroupShare
from src.models.cm_launch import CmWaitlist
from src.models.cm_notifications import CmNotification
from src.models.signup_signal import SignupSignal
from src.models.user import Membership, Organization, User
from src.routers import cm_launch as launch_router
from src.services import account_purge
from src.services import cm_launch as launch_service

from test_tiktok import Client, _user


@pytest.fixture
def beta(monkeypatch):
    """Bêta privée, sans maintenance ; e-mails capturés."""
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", False)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE_FIN", "")
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "")
    monkeypatch.setattr(settings, "CM_WAITLIST_START", 478)
    monkeypatch.setattr(settings, "CM_WAITLIST_SHOW_MIN", 2)
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "")
    monkeypatch.setattr(settings, "CM_PLAY_TEST_URL", "https://play.google.com/apps/testing/fr.chapote.cm")
    sent = []
    capture = lambda to, subject, text, **kw: sent.append({"to": to, "subject": subject, "text": text, **kw})  # noqa: E731
    monkeypatch.setattr(launch_router, "send_account_email", capture)
    monkeypatch.setattr(launch_service, "send_account_email", capture)
    return sent


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_open_by_default_no_gate(pg_session):
    assert settings.CM_APP_AVAILABLE is True and settings.CM_APP_MAINTENANCE is False
    u = await _user(pg_session, "new@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get("/api/cm/config")).status_code == 200
        me = (await h.get("/api/cm/launch/me")).json()
        assert me["access"] == "ok" and me["available"] is True and me["entry"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_waitlist_blocks_new_accounts_only(pg_session, beta):
    new = await _user(pg_session, "new@t.dev")
    old = await _user(pg_session, "old@t.dev", cm_access="actif")
    tester = await _user(pg_session, "tester@t.dev", cm_access="beta")
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        r = await c.as_(new).get("/api/cm/config")
        assert r.status_code == 403 and r.headers["x-cm-access"] == "waitlist"
        assert "liste d'attente" in r.json()["detail"]
        # Les routes TikTok / YouTube appelées par le site cm sont gardées aussi ; pas celles de chapote.fr.
        r = await c.http.get("/api/tiktok/accounts", headers={"X-Chapote-App": "cm"})
        assert r.status_code == 403 and r.headers["x-cm-access"] == "waitlist"
        assert (await c.http.get("/api/tiktok/accounts", headers={"X-Chapote-App": "cm-mobile"})).status_code == 403
        assert (await c.http.get("/api/tiktok/accounts")).status_code != 403
        # Restent ouverts : l'état, mon formulaire, la connexion de l'app.
        assert (await c.http.get("/api/cm/launch/status")).json() == {
            "available": False, "opens_at": None, "maintenance": False, "maintenance_end": None, "waitlist_count": None}
        # Première visite : place réservée tout de suite (numéro), profil pas encore rempli.
        me = (await c.http.get("/api/cm/launch/me")).json()
        assert me["access"] == "waitlist" and me["staff"] is False and me["position"] == 478 and me["total"] == 1
        assert me["entry"]["filled_at"] is None and me["entry"]["notify"] is True
        assert (await c.http.get("/api/cm/launch/me")).json()["total"] == 1      # pas de doublon
        # Pas d'e-mail à l'arrivée : le ticket part quand le questionnaire est finalisé.
        assert [m for m in beta if m["to"] == ["new@t.dev"]] == []
        assert (await c.http.get("/api/cm/public-config")).status_code == 200
        assert (await c.http.get("/api/cm/profile")).status_code == 200      # apparence et langue du compte
        for u in (old, tester, admin):
            assert (await c.as_(u).get("/api/cm/config")).status_code == 200, u.email
            assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "ok"
    # Sans session : la route répond elle-même (401), la garde ne s'en mêle pas.
    async with Client(pg_session) as c:
        r = await c.http.get("/api/cm/config")
        assert r.status_code == 401 and "x-cm-access" not in r.headers


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_access_emails_invited_people_and_service_token(pg_session, beta, monkeypatch):
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", " Reviewer@Meta.dev , x@y.dev")
    monkeypatch.setattr(settings, "CM_SERVICE_TOKEN", "svc-token")
    monkeypatch.setattr(settings, "CM_SERVICE_USER_EMAIL", "routine@t.dev")
    reviewer = await _user(pg_session, "reviewer@meta.dev")
    routine = await _user(pg_session, "routine@t.dev")
    owner = await _user(pg_session, "owner@t.dev", cm_access="actif")
    member = await _user(pg_session, "member@t.dev")
    chatbots = await _user(pg_session, "chatbots@t.dev")
    shared = await _user(pg_session, "shared@t.dev")
    declined = await _user(pg_session, "declined@t.dev")
    org = Organization(name="Agence", owner_user_id=owner.id)
    bots = Organization(name="Chatbots", owner_user_id=owner.id)
    pg_session.add_all([org, bots])
    await pg_session.flush()
    # Être membre d'une équipe chapote.fr n'ouvre pas cm, même si une ligne propre à cm y était restée.
    pg_session.add(CmGroup(name="Équipe", organization_id=org.id))
    pg_session.add(Membership(user_id=member.id, organization_id=org.id, role="member", permissions={}))
    pg_session.add(Membership(user_id=chatbots.id, organization_id=bots.id, role="member", permissions={}))
    g = CmGroup(name="Client", owner_user_id=owner.id)
    pg_session.add(g)
    await pg_session.flush()
    pg_session.add(CmGroupShare(group_id=g.id, email="Shared@t.dev", role="viewer", status="pending"))
    pg_session.add(CmGroupShare(group_id=g.id, email="declined@t.dev", role="viewer", status="declined"))
    await pg_session.commit()
    async with Client(pg_session) as c:
        for u in (reviewer, routine, shared):
            assert (await c.as_(u).get("/api/cm/config")).status_code == 200, u.email
        for u in (declined, chatbots, member):
            assert (await c.as_(u).get("/api/cm/config")).status_code == 403, u.email
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "waitlist"
    async with Client(pg_session) as c:
        r = await c.http.get("/api/cm/config", headers={"Authorization": "Bearer svc-token"})
        assert r.status_code == 200


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_maintenance_only_staff_and_end_in_paris_time(pg_session, beta, monkeypatch):
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE", True)
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE_FIN", "2026-12-05T18:00")
    monkeypatch.setattr(settings, "CM_ACCESS_EMAILS", "team@t.dev")
    old = await _user(pg_session, "old@t.dev", cm_access="actif")
    team = await _user(pg_session, "team@t.dev")
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    await pg_session.commit()
    async with Client(pg_session) as c:
        st = (await c.http.get("/api/cm/launch/status")).json()
        assert st == {"available": True, "opens_at": None, "maintenance": True, "maintenance_end": "2026-12-05T17:00:00Z", "waitlist_count": None}
        r = await c.as_(old).get("/api/cm/config")
        assert r.status_code == 503 and r.headers["x-cm-access"] == "maintenance"
        assert (await c.http.get("/api/cm/launch/me")).json()["access"] == "maintenance"
        for u in (team, admin):
            assert (await c.as_(u).get("/api/cm/config")).status_code == 200
    monkeypatch.setattr(settings, "CM_APP_MAINTENANCE_FIN", "demain")
    async with Client(pg_session) as c:
        assert (await c.http.get("/api/cm/launch/status")).json()["maintenance_end"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_form_validation_position_and_leave(pg_session, beta):
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(a)
        r = await h.put("/api/cm/launch/me", json={"name": "  Léa   Martin ", "role": "cm", "accounts": "2-5", "price": "10-20",
                                                   "instagram": "https://www.instagram.com/kiwi.signal/",
                                                   "tiktok": "@kiwi_signal", "youtube": "ghosthandsmusic",
                                                   "android": True, "notify": True, "message": "  Planifier  "})
        assert r.status_code == 200, r.text
        me = r.json()
        e = me["entry"]
        assert (e["instagram"], e["tiktok"], e["youtube"]) == ("kiwi.signal", "kiwi_signal", "@ghosthandsmusic")
        assert e["play_email"] == "a@t.dev" and e["message"] == "Planifier" and e["price"] == "10-20"
        assert (await h.put("/api/cm/launch/me", json={"price": "100 euros"})).status_code == 422
        assert me["position"] == 478 and me["total"] == 1 and me["access"] == "waitlist" and me["play_test_url"] is None
        assert (await h.get("/api/auth/me")).json()["name"] == "Léa Martin"     # prénom du formulaire = nom du compte
        assert me["entry"]["filled_at"] is not None
        assert (await h.put("/api/cm/launch/me", json={"instagram": "pas un pseudo !"})).status_code == 422
        assert (await h.put("/api/cm/launch/me", json={"youtube": "https://evil.example/x"})).status_code == 422
        assert (await h.put("/api/cm/launch/me", json={"android": True, "play_email": "nope"})).status_code == 422
        assert (await h.put("/api/cm/launch/me", json={"role": "pirate"})).status_code == 422
        # Sans Android : pas d'adresse Google Play gardée.
        r = await h.put("/api/cm/launch/me", json={"android": False, "play_email": "x@gmail.com"})
        assert r.json()["entry"]["play_email"] is None
        r = await c.as_(b).put("/api/cm/launch/me", json={"android": True, "play_email": "B.Phone@Gmail.com"})
        assert r.json()["position"] == 479 and r.json()["entry"]["play_email"] == "b.phone@gmail.com"
        # Accueil : le vrai nombre d'inscrits, affiché à partir du seuil (2 ici).
        assert (await c.http.get("/api/cm/launch/status")).json()["waitlist_count"] == 2
        # Effacer mes réponses : la place reste, plus d'e-mail, profil vide.
        r = await c.as_(a).delete("/api/cm/launch/me")
        e = r.json()["entry"]
        assert r.json()["total"] == 2 and r.json()["position"] == 478
        assert e["filled_at"] is None and e["notify"] is False and e["android"] is False and e["instagram"] is None
        assert e["price"] is None
        assert (await c.as_(b).get("/api/cm/launch/me")).json()["position"] == 479


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_grant_export_and_notify(pg_session, beta, monkeypatch):
    admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
    a = await _user(pg_session, "a@t.dev")
    b = await _user(pg_session, "b@t.dev")
    lurker = await _user(pg_session, "lurker@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        await c.as_(a).put("/api/cm/launch/me", json={"android": True, "play_email": "a.phone@gmail.com", "instagram": "aaa", "price": "5-10"})
        await c.as_(b).put("/api/cm/launch/me", json={"android": False, "notify": True, "price": "gratuit"})
        await c.as_(lurker).get("/api/cm/launch/me")          # inscrit, formulaire pas rempli : visible aussi
        # Réservé au superadmin.
        assert (await c.as_(a).get("/api/cm/launch/admin")).status_code == 403
        assert (await c.http.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "beta"})).status_code == 403
        h = c.as_(admin)
        data = (await h.get("/api/cm/launch/admin")).json()
        assert data["stats"]["prices"] == {"gratuit": 1, "0-5": 0, "5-10": 1, "10-20": 0, "20-50": 0, "50+": 0, "nsp": 0}
        del data["stats"]["prices"]
        assert data["stats"].pop("steps") == [1, 0, 0, 0, 0, 0, 0, 2] and data["stats"].pop("timing")["finished"] == 0
        assert data["stats"] == {"total": 3, "unconfirmed": 0, "android": 1, "ios": 0, "finished": 2, "android_beta": 0,
                                 "notify": 3, "beta": 0, "to_notify": 3, "suspect": 0}
        assert [r["email"] for r in data["rows"]] == ["a@t.dev", "b@t.dev", "lurker@t.dev"]
        assert data["rows"][2]["filled_at"] is None
        assert [r["email"] for r in (await h.get("/api/cm/launch/admin?only=android")).json()["rows"]] == ["a@t.dev"]
        assert [r["email"] for r in (await h.get("/api/cm/launch/admin?q=AAA")).json()["rows"]] == ["a@t.dev"]
        # Pas encore de testeur accepté : la liste Google Play est vide.
        assert (await h.get("/api/cm/launch/admin/play.csv")).text.strip() == ""
        assert "a.phone@gmail.com" in (await h.get("/api/cm/launch/admin/play.csv?only_beta=false")).text
        # E-mail « ton ticket » : seulement ceux qui ont finalisé (formulaire de l'app mobile : final par défaut).
        assert sorted(m["to"][0] for m in beta if m["error_label"] == "cm waitlist welcome") == ["a@t.dev", "b@t.dev"]
        # Accès bêta donné : e-mail avec le lien du test Android, accès ouvert.
        r = await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "beta"})
        assert r.status_code == 200 and r.json()["cm_access"] == "beta"
        access = [m for m in beta if m["error_label"] == "cm beta access"]
        assert len(access) == 1 and access[0]["to"] == ["a@t.dev"] and settings.CM_PLAY_TEST_URL in access[0]["text"]
        await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": "beta"})
        assert len([m for m in beta if m["error_label"] == "cm beta access"]) == 1   # déjà bêta : pas de second e-mail
        assert (await h.get("/api/cm/launch/admin/play.csv")).text.strip() == "a.phone@gmail.com"
        assert (await h.get("/api/cm/launch/admin")).json()["stats"]["android_beta"] == 1
        csv_text = (await h.get("/api/cm/launch/admin/export.csv")).text
        assert csv_text.splitlines()[0].startswith("email,nom,acces,role,comptes,prix_par_mois") and "a@t.dev,a,beta,,,5-10" in csv_text
        me = (await c.as_(a).get("/api/cm/launch/me")).json()
        assert me["access"] == "ok" and me["beta"] is True and me["play_test_url"] == settings.CM_PLAY_TEST_URL
        assert (await c.http.get("/api/cm/config")).status_code == 200
        # Retirer l'accès : retour sur la liste.
        h = c.as_(admin)
        await h.post(f"/api/cm/launch/admin/{a.id}/access", json={"access": None})
        assert (await c.as_(a).get("/api/cm/config")).status_code == 403
        # Ouverture : refusée tant que cm n'est pas ouvert, puis une fois par personne.
        h = c.as_(admin)
        assert (await h.post("/api/cm/launch/admin/notify-open")).status_code == 409
        monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
        n = len(beta)
        assert (await h.post("/api/cm/launch/admin/notify-open")).json() == {"sent": 3}
        assert {x["to"][0] for x in beta[n:] if x["error_label"] == "cm open notify"} == {"a@t.dev", "b@t.dev", "lurker@t.dev"}
        assert (await h.post("/api/cm/launch/admin/notify-open")).json() == {"sent": 0}


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_scheduled_opening(pg_session, beta, monkeypatch):
    """CM_APP_OPEN_AT : fermé avant l'heure (annoncée), ouvert après, sans toucher à CM_APP_AVAILABLE."""
    u = await _user(pg_session, "new@t.dev")
    await pg_session.commit()
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "2999-01-01T09:00")
    async with Client(pg_session) as c:
        st = (await c.http.get("/api/cm/launch/status")).json()
        assert st["available"] is False and st["opens_at"] == "2999-01-01T08:00:00Z"
        assert (await c.as_(u).get("/api/cm/config")).status_code == 403
    monkeypatch.setattr(settings, "CM_APP_OPEN_AT", "2000-01-01T09:00")
    async with Client(pg_session) as c:
        st = (await c.http.get("/api/cm/launch/status")).json()
        assert st["available"] is True and st["opens_at"] is None and st["waitlist_count"] is None
        assert (await c.as_(u).get("/api/cm/config")).status_code == 200


def test_account_threads_and_facebook():
    acc = launch_router._account
    assert acc("threads", "https://www.threads.net/@kiwi.signal") == "kiwi.signal"
    assert acc("threads", "@kiwi_signal") == "kiwi_signal"
    assert acc("facebook", "@Kiwi.Signal") == "Kiwi.Signal"
    assert acc("facebook", "https://www.facebook.com/profile.php?id=1000123") == "https://www.facebook.com/profile.php?id=1000123"
    for p, bad in (("threads", "pas un pseudo"), ("facebook", "Ma Page"), ("facebook", "https://evil.example/x")):
        with pytest.raises(HTTPException):
            acc(p, bad)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_questionnaire_threads_facebook_kept_by_mobile(pg_session, beta):
    """Threads et Facebook dans la liste du site ; un enregistrement de l'app mobile (champs fixes) les garde."""
    u = await _user(pg_session, "threads@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        nets = [{"p": "threads", "h": "@kiwi.signal"}, {"p": "facebook", "h": "facebook.com/kiwisignal"}, {"p": "tiktok", "h": "kiwi"}]
        e = (await h.put("/api/cm/launch/me", json={"networks": nets, "final": False})).json()["entry"]
        assert e["networks"] == [{"p": "threads", "h": "kiwi.signal"}, {"p": "facebook", "h": "facebook.com/kiwisignal"},
                                 {"p": "tiktok", "h": "kiwi"}]
        e = (await h.put("/api/cm/launch/me", json={"role": "cm", "instagram": "kiwi.ig", "tiktok": ""})).json()["entry"]
        assert e["networks"] == [{"p": "instagram", "h": "kiwi.ig"}, {"p": "threads", "h": "kiwi.signal"},
                                 {"p": "facebook", "h": "facebook.com/kiwisignal"}]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_questionnaire_drafts_networks_and_ticket_email(pg_session, beta):
    """Questionnaire du site : une étape = un brouillon (final faux), plusieurs comptes par réseau, test iPhone ;
    la finalisation pose filled_at et envoie l'e-mail du ticket, une fois."""
    u = await _user(pg_session, "nathan.provost@t.dev")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(u)
        assert (await h.get("/api/cm/launch/me")).json()["entry"]["step"] == 0
        r = await h.put("/api/cm/launch/me", json={"role": "cm", "step": 2, "final": False})
        e = r.json()["entry"]
        assert r.status_code == 200 and e["step"] == 2 and e["filled_at"] is None and e["role"] == "cm"
        # Retour en arrière : l'étape franchie ne recule pas.
        assert (await h.put("/api/cm/launch/me", json={"role": "cm", "step": 1, "final": False})).json()["entry"]["step"] == 2
        nets = [{"p": "instagram", "h": "@kiwi.signal"}, {"p": "tiktok", "h": ""}, {"p": "instagram", "h": "https://instagram.com/kiwi_two/"},
                {"p": "youtube", "h": "ghosthands"}, {"p": "instagram", "h": "Kiwi.Signal"}]
        r = await h.put("/api/cm/launch/me", json={"role": "cm", "accounts": "6-20", "networks": nets, "step": 4, "final": False})
        e = r.json()["entry"]
        assert e["networks"] == [{"p": "instagram", "h": "kiwi.signal"}, {"p": "instagram", "h": "kiwi_two"},
                                 {"p": "youtube", "h": "@ghosthands"}]                          # vides et doublons retirés
        assert (e["instagram"], e["tiktok"], e["youtube"]) == ("kiwi.signal", None, "@ghosthands")  # premier de chaque réseau
        r = await h.put("/api/cm/launch/me", json={"networks": [{"p": "tiktok", "h": "pas un pseudo !"}], "final": False})
        assert r.status_code == 422
        assert (await h.put("/api/cm/launch/me", json={"networks": [{"p": "x", "h": "a"}], "final": False})).status_code == 422
        assert not [m for m in beta if m["error_label"] == "cm waitlist welcome"]               # brouillons : pas d'e-mail
        body = {"name": "Nathan Provost", "role": "cm", "accounts": "6-20", "price": "10-20", "networks": nets[:1],
                "android": True, "ios": True, "notify": True, "message": "Gagner du temps"}
        r = await h.put("/api/cm/launch/me", json=body)
        e = r.json()["entry"]
        assert e["step"] == 7 and e["filled_at"] is not None and e["ios"] is True and e["android"] is True
        welcome = [m for m in beta if m["error_label"] == "cm waitlist welcome"]
        assert len(welcome) == 1 and welcome[0]["kind"] == "cm_waitlist"
        assert "n°\u00a0478" in welcome[0]["subject"] and welcome[0]["text"].startswith("Salut Nathan,")
        assert "N°&nbsp;478" in welcome[0]["hero_html"] and "Testeur iPhone" in welcome[0]["hero_html"]   # ticket doré
        # Modifier depuis le ticket : nouvelle finalisation, pas de second e-mail ; l'app mobile (sans ios) n'y touche pas.
        await h.put("/api/cm/launch/me", json={**body, "price": "20-50"})
        r = await h.put("/api/cm/launch/me", json={"role": "cm", "instagram": "kiwi.signal", "android": False})
        assert r.json()["entry"]["ios"] is True and r.json()["entry"]["networks"] == [{"p": "instagram", "h": "kiwi.signal"}]
        assert len([m for m in beta if m["error_label"] == "cm waitlist welcome"]) == 1
        # Effacer : retour au début du questionnaire.
        e = (await h.delete("/api/cm/launch/me")).json()["entry"]
        assert e["step"] == 0 and e["networks"] == [] and e["ios"] is False


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_reminder_one_week_after_signup_once(pg_session, beta, monkeypatch):
    from datetime import timedelta
    from src.core.time import utcnow
    from src.models.cm_launch import CmWaitlist
    old = await _user(pg_session, "old.one@t.dev")
    done = await _user(pg_session, "done@t.dev")
    fresh = await _user(pg_session, "fresh@t.dev")
    quiet = await _user(pg_session, "quiet@t.dev")
    tester = await _user(pg_session, "tester@t.dev", cm_access="beta")
    await pg_session.commit()
    async with Client(pg_session) as c:
        for x in (old, done, fresh, quiet, tester):
            await c.as_(x).get("/api/cm/launch/me")
        await c.as_(done).put("/api/cm/launch/me", json={"role": "cm"})
        await c.as_(quiet).delete("/api/cm/launch/me")                   # plus d'e-mails
    week_ago = utcnow() - timedelta(days=8)
    for x in (old, done, quiet, tester):
        e = await pg_session.get(CmWaitlist, x.id)
        if e is not None:
            e.created_at = week_ago
    await pg_session.commit()
    assert await launch_router.remind_unfinished(pg_session) == 1
    sent = [m for m in beta if m["error_label"] == "cm waitlist reminder"]
    assert [m["to"] for m in sent] == [["old.one@t.dev"]] and sent[0]["kind"] == "cm_waitlist_reminder"
    assert sent[0]["text"].startswith("Salut,") and "finalisée" in sent[0]["text"]       # nom tiré de l'adresse : pas de prénom
    assert await launch_router.remind_unfinished(pg_session) == 0                        # une seule fois
    monkeypatch.setattr(settings, "CM_APP_AVAILABLE", True)
    e = await pg_session.get(CmWaitlist, old.id)
    e.reminded_at = None
    await pg_session.commit()
    assert await launch_router.remind_unfinished(pg_session) == 0                        # ouvert à tous : plus de relance


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_chrono_bounded_by_server_time_frozen_and_ranked(pg_session, beta):
    """Le chrono vient du site mais l'API le borne (temps écoulé côté serveur), le rend pour reprendre, le fige à la
    finalisation, et classe « plus rapide que X % » à partir de 5 demandes chronométrées."""
    from datetime import timedelta
    from src.core.time import utcnow
    from src.models.cm_launch import CmWaitlist
    users = [await _user(pg_session, f"u{i}@t.dev") for i in range(5)]
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(users[0])
        await h.get("/api/cm/launch/me")
        tm = {"active_ms": 9000, "steps": {"intro": {"ms": 5000, "first_ms": 4000, "visits": 1}, "role": {"ms": 4000, "first_ms": 3500, "visits": 1}},
              "backs": 0, "resumes": 0}
        r = await h.put("/api/cm/launch/me", json={"role": "cm", "step": 2, "final": False, "timing": tm})
        assert r.json()["entry"]["timing"]["active_ms"] == 9000                   # premier envoi : accepté (≤ 30 min)
        # Aussitôt après : 10 minutes annoncées, mais le serveur n'a vu passer que quelques millisecondes.
        assert (await h.post("/api/cm/launch/me/timing", json={**tm, "active_ms": 600_000, "backs": 2})).status_code == 204
        e = (await h.get("/api/cm/launch/me")).json()["entry"]
        assert 9000 <= e["timing"]["active_ms"] <= 9000 + 5_500 and e["timing"]["backs"] == 2
        # Jamais en arrière.
        await h.post("/api/cm/launch/me/timing", json={**tm, "active_ms": 1000})
        assert (await h.get("/api/cm/launch/me")).json()["entry"]["timing"]["active_ms"] >= 9000
        assert (await h.post("/api/cm/launch/me/timing", json={"active_ms": -1})).status_code == 422
        assert (await h.post("/api/cm/launch/me/timing", json={"steps": {"pirate": {"ms": 1}}})).status_code == 422
    # Une minute plus tard (côté serveur) : 40 s de plus sont crédibles.
    e = await pg_session.get(CmWaitlist, users[0].id)
    e.timing = {**e.timing, "last_at": (utcnow() - timedelta(minutes=1)).isoformat() + "Z"}
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(users[0])
        r = await h.put("/api/cm/launch/me", json={"role": "cm", "timing": {"active_ms": 52_000, "backs": 2, "resumes": 1}})
        e = r.json()["entry"]
        assert e["timing"]["active_ms"] == 52_000 and e["timing"]["finished_at"] and e["timing"]["resumes"] == 1
        assert r.json()["speed"] is None                                          # moins de 5 chronos : pas de classement
        # Figé : une modification depuis le ticket ne change plus le temps, seulement le nombre de modifications.
        r = await h.put("/api/cm/launch/me", json={"role": "agence", "timing": {"active_ms": 99_000, "edits": 1}})
        assert r.json()["entry"]["timing"]["active_ms"] == 52_000 and r.json()["entry"]["timing"]["edits"] == 1
        for i, ms in enumerate((20_000, 40_000, 70_000, 90_000), start=1):
            await c.as_(users[i]).get("/api/cm/launch/me")
            await c.as_(users[i]).put("/api/cm/launch/me", json={"role": "cm", "timing": {"active_ms": ms}})
        me = (await c.as_(users[0]).get("/api/cm/launch/me")).json()
        assert me["speed"] == {"faster_than": 50, "count": 5}                     # 2 plus lents sur les 4 autres
        admin = await _user(pg_session, "root@t.dev", is_superadmin=True)
        await pg_session.commit()
        data = (await c.as_(admin).get("/api/cm/launch/admin")).json()
        st = data["stats"]["timing"]
        assert st["finished"] == 5 and st["total_median_ms"] == 52_000 and st["steps"]["intro"]["median_ms"] == 5000
        assert st["steps"]["role"]["first_ms"] == 3500
        row = next(r for r in data["rows"] if r["email"] == "u0@t.dev")
        assert row["active_ms"] == 52_000
        assert "temps_s" in (await c.as_(admin).get("/api/cm/launch/admin/export.csv")).text.splitlines()[0]
        # Effacer : le chrono part aussi.
        e = (await c.as_(users[0]).delete("/api/cm/launch/me")).json()["entry"]
        assert e["timing"] is None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admins_told_five_minutes_after_leaving_then_on_return(pg_session, beta):
    """Pas de notification à l'arrivée : 5 minutes après la dernière action, « X a rejoint la bêta » avec où la
    personne s'est arrêtée ; si elle revient finir, « X est de retour : … 100 % ». Une de chaque, par superadmin."""
    from datetime import timedelta
    from sqlalchemy import select
    from src.core.time import utcnow
    from src.models.cm_launch import CmWaitlist
    from src.models.cm_notifications import CmNotification
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    root2 = await _user(pg_session, "root2@t.dev", is_superadmin=True)
    other = await _user(pg_session, "x@t.dev", cm_access="actif")   # a l'app (sinon la garde répond 403)
    manon = await _user(pg_session, "manon.r@t.dev")
    manon.name = "Manon Robert"
    fast = await _user(pg_session, "fast@t.dev")
    fast.name = "Léo"
    await pg_session.commit()
    async with Client(pg_session) as c:
        await c.as_(manon).get("/api/cm/launch/me")
        await c.as_(manon).put("/api/cm/launch/me", json={"role": "cm", "accounts": "2-5", "step": 3, "final": False})
        await c.as_(fast).get("/api/cm/launch/me")
        await c.as_(fast).put("/api/cm/launch/me", json={"role": "agence", "accounts": "6-20", "price": "10-20",
                                                         "networks": [{"p": "tiktok", "h": "leo"}], "timing": {"active_ms": 48_000}})
    bells = lambda: pg_session.execute(select(CmNotification).order_by(CmNotification.id))  # noqa: E731
    assert await launch_router.notify_admins_due(pg_session) == 0                # encore actifs : on attend
    later = utcnow() + timedelta(minutes=6)
    assert await launch_router.notify_admins_due(pg_session, now=later) == 4      # 2 personnes × 2 superadmins
    assert await launch_router.notify_admins_due(pg_session, now=later) == 0      # une seule fois
    rows = (await bells()).scalars().all()
    mine = {(r.title, r.body) for r in rows if r.user_id == root.id}
    # Relevé `join` à l'arrivée sur la liste, pris avec le client HTTP des tests (user-agent d'automatisation).
    assert ("Manon a rejoint la bêta",
            "E-mail · pays inconnu · à surveiller · A quitté la page à 60 % (question : Réseaux).") in mine
    assert ("Léo a rejoint la bêta et a terminé le questionnaire, hourra !",
            "E-mail · pays inconnu · à surveiller · Agence · 6 à 20 comptes · 10 à 20 €/mois · 1 compte indiqué · "
            "bouclé en 48 s") in mine
    assert {r.user_id for r in rows} == {root.id, root2.id} and all(r.kind == "beta_signup" for r in rows)
    assert rows[0].data["link"] == "/admin/beta"
    # Manon revient finir : une seconde notification, 5 minutes après.
    async with Client(pg_session) as c:
        await c.as_(manon).put("/api/cm/launch/me", json={"role": "cm", "accounts": "2-5", "price": "nsp"})
    assert await launch_router.notify_admins_due(pg_session) == 0                # vient de finir : on attend
    assert await launch_router.notify_admins_due(pg_session, now=utcnow() + timedelta(minutes=6)) == 2
    titles = [r.title for r in (await bells()).scalars().all() if r.user_id == root.id]
    assert titles[-1] == "Manon est de retour : questionnaire terminé à 100 %, chouette !"
    assert (await pg_session.get(CmWaitlist, manon.id)).admin_notice == "done"
    # Réglages des notifications : le type n'apparaît qu'aux superadmins.
    async with Client(pg_session) as c:
        keys = lambda r: [t["key"] for t in r.json()["types"]]  # noqa: E731
        assert "beta_signup" in keys(await c.as_(root).get("/api/cm/notifications/settings"))
        assert "beta_signup" not in keys(await c.as_(other).get("/api/cm/notifications/settings"))


# --------------------------------------------------------------------------
# Relevé anti-fraude : relevé `join`, risque dans l'administration, notification, Suspect et Retirer
# --------------------------------------------------------------------------

CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
          "Safari/537.36")
RISK_KEYS = {"level", "score", "reasons", "suspect", "suspect_source", "kind", "method", "app", "country", "city",
             "ip_prefix", "ua", "langs", "tz", "origin", "select_by", "azp", "captcha", "elapsed_ms",
             "same_subnet_24h", "created_at"}


async def _signal(db, user, **values):
    fields = dict(user_id=user.id, kind="signup", method="email", score=0, reasons=[], created_at=utcnow())
    fields.update(values)
    row = SignupSignal(**fields)
    db.add(row)
    await db.flush()
    return row


async def _signals(db):
    return (await db.execute(select(SignupSignal).order_by(SignupSignal.id)
                             .execution_options(populate_existing=True))).scalars().all()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_first_arrival_on_the_waitlist_writes_a_join_signal_once(pg_session, beta):
    google = await _user(pg_session, "gina@t.dev", auth_source="google")
    known = await _user(pg_session, "known@t.dev")
    form = await _user(pg_session, "form@t.dev")
    await _signal(pg_session, known, method="email", score=0)
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(google)
        for _ in range(2):
            assert (await h.get("/api/cm/launch/me", headers={"User-Agent": CHROME})).json()["access"] == "waitlist"
        await c.as_(known).get("/api/cm/launch/me")
        r = await c.as_(form).put("/api/cm/launch/me", json={"role": "cm"}, headers={"User-Agent": CHROME})
        assert r.status_code == 200, r.text
    rows = await _signals(pg_session)
    assert [(r.user_id, r.kind, r.method) for r in rows] == [
        (known.id, "signup", "email"), (google.id, "join", "google"), (form.id, "join", "email")]
    join = rows[1]
    assert (join.user_agent, join.ip_prefix, join.captcha, join.guard, join.score) == (
        CHROME, "127.0.0.x", None, None, 0)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_rows_carry_the_risk_and_the_suspect_filter(pg_session, beta):
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    calm = await _user(pg_session, "calm@t.dev", auth_source="google")
    bot = await _user(pg_session, "bot@t.dev")
    bare = await _user(pg_session, "bare@t.dev")
    marked = await _user(pg_session, "marked@t.dev")
    for u in (calm, bot, bare, marked):
        pg_session.add(CmWaitlist(user_id=u.id, notify=True))
    await _signal(pg_session, calm, method="google", country="FR", city="Paris", ip_prefix="81.2.69.x",
                  subnet_hash="s1", user_agent=CHROME, langs=["fr-FR"], tz="Europe/Paris", origin="register",
                  select_by="btn", azp="web", captcha="verified", app="cm")
    await _signal(pg_session, bot, score=7, subnet_hash="s1", user_agent="curl/8.4.0", captcha="absent",
                  elapsed_ms=900, reasons=[{"code": "guard_would_reject", "points": 3},
                                           {"code": "no_captcha", "points": 1},
                                           {"code": "automation_ua", "points": 3}])
    await _signal(pg_session, marked, score=1, suspect_admin=True,
                  user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit Safari/604.1")
    await pg_session.commit()
    async with Client(pg_session) as c:
        h = c.as_(root)
        data = (await h.get("/api/cm/launch/admin")).json()
        rows = {r["email"]: r for r in data["rows"]}
        assert rows["bare@t.dev"]["risk"] is None
        risk = rows["calm@t.dev"]["risk"]
        assert set(risk) == RISK_KEYS
        assert {k: risk[k] for k in ("level", "score", "reasons", "suspect", "suspect_source", "method", "country",
                                     "city", "ip_prefix", "ua", "langs", "tz", "origin", "captcha",
                                     "same_subnet_24h")} == {
            "level": "low", "score": 0, "reasons": [], "suspect": False, "suspect_source": None, "method": "google",
            "country": "FR", "city": "Paris", "ip_prefix": "81.2.69.x",
            "ua": {"browser": "Chrome", "os": "Windows", "device": "desktop"}, "langs": ["fr-FR"],
            "tz": "Europe/Paris", "origin": "register", "captcha": "verified", "same_subnet_24h": 1}
        bot_risk = rows["bot@t.dev"]["risk"]
        assert (bot_risk["level"], bot_risk["suspect"], bot_risk["suspect_source"], bot_risk["elapsed_ms"]) == (
            "suspect", True, "score", 900)
        assert bot_risk["ua"] == {"browser": None, "os": None, "device": None}
        assert [x["code"] for x in bot_risk["reasons"]] == ["guard_would_reject", "no_captcha", "automation_ua"]
        marked_risk = rows["marked@t.dev"]["risk"]
        assert (marked_risk["level"], marked_risk["suspect"], marked_risk["suspect_source"]) == ("low", True, "admin")
        assert marked_risk["ua"] == {"browser": "Safari", "os": "iPhone", "device": "mobile"}
        for r in data["rows"]:
            assert "ip_hash" not in (r["risk"] or {}) and "subnet_hash" not in (r["risk"] or {})
        assert data["stats"]["suspect"] == 2
        suspects = (await h.get("/api/cm/launch/admin?only=suspect")).json()["rows"]
        assert sorted(r["email"] for r in suspects) == ["bot@t.dev", "marked@t.dev"]


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_join_notice_starts_with_method_country_and_risk(pg_session, beta):
    """Compte Google confirmé, pays FR, score 0 : « Google · France · risque faible · … » ; suspect : les deux
    premières raisons. Ni l'adresse ni la ville dans le titre, le texte ou les données de la notification."""
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    gina = await _user(pg_session, "gina@t.dev", auth_source="google", name="Gina")
    sus = await _user(pg_session, "sus@t.dev", name="Sus")
    nosig = await _user(pg_session, "nosig@t.dev", auth_source="apple", name="Noé")
    old = utcnow() - timedelta(minutes=10)
    entries = {}
    for u in (gina, sus, nosig):
        entries[u.id] = CmWaitlist(user_id=u.id, notify=True, step=0, created_at=old, updated_at=old)
        pg_session.add(entries[u.id])
    g = await _signal(pg_session, gina, method="google", country="FR", city="Paris", ip_prefix="81.2.69.x", score=0)
    s = await _signal(pg_session, sus, method="email", country="DE", city="Berlin", ip_prefix="81.2.70.x", score=7,
                      reasons=[{"code": "disposable_email", "points": 3}, {"code": "same_subnet", "points": 1},
                               {"code": "automation_ua", "points": 3}])
    await pg_session.commit()

    _, title, body = launch_router.admin_notice(entries[gina.id], gina, g)
    assert body("fr") == "Google · France · risque faible · A quitté la page sans commencer le questionnaire."
    assert body("en") == "Google · France · low risk · Left the page without starting the questions."
    _, _, body = launch_router.admin_notice(entries[sus.id], sus, s)
    assert body("fr") == ("E-mail · Allemagne · suspect : adresse jetable, même réseau · "
                          "A quitté la page sans commencer le questionnaire.")
    assert body("en") == ("Email · Germany · suspect: disposable address, same network · "
                          "Left the page without starting the questions.")
    _, _, body = launch_router.admin_notice(entries[nosig.id], nosig, None)
    assert body("fr") == "Apple · pays inconnu · A quitté la page sans commencer le questionnaire."

    assert await launch_router.notify_admins_due(pg_session) == 3
    bells = (await pg_session.execute(select(CmNotification).where(CmNotification.user_id == root.id))).scalars().all()
    first = "Google · France · risque faible · A quitté la page sans commencer le questionnaire."
    assert first in {b.body for b in bells}
    for b in bells:
        text = f"{b.title} {b.body} {b.data}"
        for secret in ("Paris", "Berlin", "81.2.69", "81.2.70"):
            assert secret not in text


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_marks_suspect_or_not_and_it_outlives_the_score(pg_session, beta):
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    staff = await _user(pg_session, "staff@t.dev", cm_access="actif")
    ana = await _user(pg_session, "ana@t.dev")
    bare = await _user(pg_session, "bare@t.dev")
    pg_session.add(CmWaitlist(user_id=ana.id, notify=True))
    sig = await _signal(pg_session, ana, score=1)
    await pg_session.commit()
    async with Client(pg_session) as c:
        assert (await c.as_(staff).post(f"/api/cm/launch/admin/{ana.id}/suspect",
                                        json={"suspect": True})).status_code == 403
        h = c.as_(root)
        r = await h.post(f"/api/cm/launch/admin/{ana.id}/suspect", json={"suspect": True})
        assert r.status_code == 200, r.text
        assert (r.json()["risk"]["suspect"], r.json()["risk"]["suspect_source"]) == (True, "admin")
        sig.score = 9
        await pg_session.commit()
        r = await h.post(f"/api/cm/launch/admin/{ana.id}/suspect", json={"suspect": False})
        assert (r.json()["risk"]["suspect"], r.json()["risk"]["suspect_source"], r.json()["risk"]["level"]) == (
            False, "admin", "suspect")
        row = next(x for x in (await h.get("/api/cm/launch/admin")).json()["rows"] if x["user_id"] == ana.id)
        assert (row["risk"]["suspect"], row["risk"]["suspect_source"]) == (False, "admin")
        assert (await h.get("/api/cm/launch/admin?only=suspect")).json()["rows"] == []
        r = await h.post(f"/api/cm/launch/admin/{bare.id}/suspect", json={"suspect": True})
        assert r.status_code == 404 and r.json()["detail"]["code"] == "no_signals"
        assert (await h.post(f"/api/cm/launch/admin/{ana.id}/suspect", json={})).status_code == 422
    assert (await _signals(pg_session))[0].suspect_admin_at is not None


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_admin_removes_a_waiting_only_account(pg_session, beta):
    root = await _user(pg_session, "root@t.dev", is_superadmin=True)
    staff = await _user(pg_session, "staff@t.dev", cm_access="actif")
    lone = await _user(pg_session, "lone@t.dev", auth_source="google")
    tester = await _user(pg_session, "tester@t.dev")
    await pg_session.commit()
    lone_id, tester_id = lone.id, tester.id      # un refus annule la transaction et expire les objets de la session
    async with Client(pg_session) as c:
        for u in (lone, tester):
            await c.as_(u).get("/api/cm/launch/me", headers={"User-Agent": CHROME})
        h = c.as_(root)
        await h.post(f"/api/cm/launch/admin/{tester_id}/access", json={"access": "beta", "email": False})
        n = len(beta)
        assert (await c.as_(staff).post(f"/api/cm/launch/admin/{lone_id}/remove")).status_code == 403
        h = c.as_(root)
        r = await h.post(f"/api/cm/launch/admin/{tester_id}/remove")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "not_removable"
        assert (await h.post("/api/cm/launch/admin/999999/remove")).status_code == 404
        r = await h.post(f"/api/cm/launch/admin/{lone_id}/suspect", json={"suspect": True})
        assert r.status_code == 200, r.text
        assert (await h.get("/api/cm/launch/admin")).json()["stats"]["suspect"] == 1
        r = await h.post(f"/api/cm/launch/admin/{lone_id}/remove")
        assert r.status_code == 200 and r.json() == {"user_id": lone_id, "removed": True}
        r = await h.post(f"/api/cm/launch/admin/{lone_id}/remove")
        assert r.status_code == 409 and r.json()["detail"] == {
            "code": "already_removed", "message": "Ce compte est déjà retiré, il sera supprimé dans l'heure."}
        # Retiré : ni listé, ni compté, ni suspect, ni annoncé aux superadmins.
        data = (await h.get("/api/cm/launch/admin")).json()
        assert [r["user_id"] for r in data["rows"]] == [tester_id]
        assert (data["stats"]["total"], data["stats"]["suspect"]) == (1, 0)
        assert (await h.get("/api/cm/launch/admin?only=suspect")).json()["rows"] == []
    assert await launch_router.notify_admins_due(pg_session, now=utcnow() + timedelta(minutes=6)) == 1
    bells = (await pg_session.execute(select(CmNotification.data))).scalars().all()
    assert [(b["user_id"], b["stage"]) for b in bells] == [(tester_id, "first")]
    assert len(beta) == n
    assert await account_purge.purge_due(pg_session) == 1
    assert (await pg_session.execute(select(User.id).where(User.id == lone_id))).first() is None
    assert [r.user_id for r in await _signals(pg_session)] == [tester_id]
