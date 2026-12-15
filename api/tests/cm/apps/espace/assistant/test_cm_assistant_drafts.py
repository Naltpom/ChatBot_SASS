"""Assistant Chapote CM : préparer une publication en discutant (brouillon + liens « Lancer » / « Ouvrir »).

De bout en bout avec de vrais jetons et accords : search_actions / execute_action, recherche dans la
bibliothèque, créneaux, création du brouillon, lancement par le lien signé (mêmes vérifications que la main).
"""
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmAsset, CmPost, CmProposal, CmSource, CmTarget, T_SCHEDULED
from src.cm.apps.espace.assistant import service as ca

from helpers.cm import cmenv  # noqa: F401  (fixture)
from helpers.cm_assistant import _consent, _token, assistant  # noqa: F401  (fixture)
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)


async def _setup(db):
    a = await _user(db, "alice@t.dev")
    b = await _user(db, "bob@t.dev")
    a1 = await _account(db, owner=a, open_id="oid-alice", display_name="alice.secret")
    src = CmSource(owner_user_id=a.id, created_by_user_id=a.id, folder_id="fa", provider="gdrive", name="ghost-hands")
    other = CmSource(owner_user_id=b.id, created_by_user_id=b.id, folder_id="fb", provider="gdrive", name="bob")
    db.add_all([src, other])
    await db.flush()
    paul = CmAsset(source_id=src.id, file_id="f1", name="Paul's Dream (excerpt) (Piano).mp4", title="Paul's Dream (excerpt) (Piano)",
                   size=1000, duration_sec=112.0, mime_type="video/mp4", drive_created_at=utcnow())
    db.add_all([paul, CmAsset(source_id=other.id, file_id="f2", name="Paul secret de Bob.mp4", size=10)])
    # Une vidéo déjà programmée demain à 19 h 10 (Paris) : le créneau voisin est pris.
    p = CmPost(owner_user_id=a.id, user_id=a.id, title="déjà prévue", video_size=1, status="READY")
    db.add(p)
    await db.flush()
    db.add(CmTarget(post_id=p.id, platform="tiktok", account_id=a1.id, status=T_SCHEDULED,
                    scheduled_at=utcnow() + timedelta(days=1)))
    await db.commit()
    return a, b, a1, paul


async def _run(token, name, args):
    text, err = await ca.run_tool(token, name, args)
    return text, err


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_prepare_then_launch_from_chat(pg_session, assistant, tiktok):
    a, b, a1, paul = await _setup(pg_session)
    async with Client(pg_session) as c:
        ha = c.as_(a)
        await _consent(ha, captions=True)
        await ha.put(f"/api/cm/assistant/accounts/tiktok/{a1.id}/permissions",
                     json={"stats": True, "planning": True, "captions": True})
        token = await _token(ha)

    # 1er niveau : le modèle trouve l'action utile et ses arguments.
    found, err = await _run(token, "search_actions", {"query": "trouver une vidéo dans la bibliothèque"})
    assert not err and json.loads(found)["actions"][0]["action"] == "library_search"

    # Recherche sans accents ni casse, jamais dans la bibliothèque des autres.
    out, err = await _run(token, "execute_action", {"action": "library_search", "arguments": {"query": "paul DREAM"}})
    assert not err, out
    vids = json.loads(out)["videos"]
    assert [v["video_id"] for v in vids] == [paul.id] and "Bob" not in out
    # Faute de frappe et mot en trop : la vidéo est quand même trouvée.
    out, err = await _run(token, "execute_action", {"action": "library_search", "arguments": {"query": "pauls draem"}})
    assert not err and [v["video_id"] for v in json.loads(out)["videos"]] == [paul.id], out
    out, err = await _run(token, "execute_action", {"action": "library_search", "arguments": {"query": "noel paul"}})
    res = json.loads(out)
    assert [v["video_id"] for v in res["videos"]] == [paul.id] and "note" in res

    # Créneaux : jamais dans le passé, jamais à moins d'une heure d'une autre vidéo du compte.
    out, err = await _run(token, "execute_action", {"action": "suggest_slots",
                                                    "arguments": {"accounts": ["Compte TikTok 1"], "days": 3}})
    assert not err, out
    slots = json.loads(out)["creneaux"]
    assert slots
    busy = (await pg_session.execute(select(CmTarget.scheduled_at))).scalars().all()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    for s in slots:
        utc = datetime.strptime(s["quand"], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Paris")) \
            .astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        assert utc > utcnow() + timedelta(minutes=14)
        assert all(abs(b_ - utc) >= timedelta(minutes=60) for b_ in busy)

    # Brouillon : TikTok demande qui peut voir la vidéo (jamais choisi à la place de l'utilisateur).
    args = {"video_id": paul.id, "accounts": ["Compte TikTok 1"], "when": slots[0]["quand"],
            "title": "Paul's Dream", "caption": "Dune au piano #piano"}
    out, err = await _run(token, "create_draft", args)
    assert err and "privacy_level" in out
    args["per_account"] = {"Compte TikTok 1": {"privacy_level": "PUBLIC_TO_EVERYONE", "allow_comment": True}}
    args["ai_generated"] = False
    out, err = await _run(token, "execute_action", {"action": "create_draft", "arguments": args})
    assert not err, out
    res = json.loads(out)
    launch, open_ = res["liens"]
    assert launch["label"] == "Lancer la programmation" and open_["label"] == "Ouvrir le brouillon"
    prop = (await pg_session.execute(select(CmProposal))).scalar_one()
    assert prop.origin == "assistant" and prop.accounts == [f"tiktok:{a1.id}"]
    assert prop.options[f"tiktok:{a1.id}"]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert urlparse(open_["url"]).path == f"/brouillon/{prop.id}"

    sig = parse_qs(urlparse(launch["url"]).query)["s"][0]
    async with Client(pg_session) as c:
        launch_url = f"/api/cm/proposals/{prop.id}/launch"
        # Lien abîmé ou utilisé par une autre personne : rien ne part.
        # Toujours différente de la vraie (une signature qui finit déjà par « 00 » restait intacte : test au hasard).
        damaged = sig[:-2] + ("11" if sig.endswith("00") else "00")
        assert damaged != sig
        assert (await c.as_(a).post(launch_url, json={"s": damaged})).status_code == 409
        assert (await c.as_(b).post(launch_url, json={"s": sig})).status_code == 404
        # Le bon lien programme le brouillon tel qu'il a été montré, une seule fois.
        r = await c.as_(a).post(launch_url, json={"s": sig})
        assert r.status_code == 200, r.text
        pid = r.json().get("post_id") or r.json().get("id")
        t = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalar_one()
        assert t.status == "SCHEDULED" and t.options["privacy_level"] == "PUBLIC_TO_EVERYONE" and t.account_id == a1.id
        assert (await c.as_(a).post(launch_url, json={"s": sig})).status_code == 409
    await pg_session.refresh(prop)
    assert prop.status == "used"


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_read_only_and_link_after_edit(pg_session, assistant, tiktok):
    a, b, a1, paul = await _setup(pg_session)
    async with Client(pg_session) as c:
        ha = c.as_(a)
        await _consent(ha, captions=True)
        await ha.put(f"/api/cm/assistant/accounts/tiktok/{a1.id}/permissions",
                     json={"stats": True, "planning": True, "captions": True})
        token = await _token(ha)
    when = "demain 20:30"
    args = {"video_id": paul.id, "accounts": ["Compte TikTok 1"], "when": when,
            "per_account": {"Compte TikTok 1": {"privacy_level": "SELF_ONLY"}}}
    out, err = await _run(token, "create_draft", args)
    assert not err, out
    sig = parse_qs(urlparse(json.loads(out)["liens"][0]["url"]).query)["s"][0]
    # Le brouillon change (nouvelle proposition de l'assistant) : l'ancien lien ne vaut plus.
    args["when"] = (utcnow() + timedelta(days=4)).strftime("%Y-%m-%d") + " 20:30"
    out2, err = await _run(token, "create_draft", args)
    assert not err
    prop = (await pg_session.execute(select(CmProposal))).scalar_one()
    async with Client(pg_session) as c:
        r = await c.as_(a).post(f"/api/cm/proposals/{prop.id}/launch", json={"s": sig})
        assert r.status_code == 409
    # Vidéo d'une autre personne, compte inconnu, heure passée : refusés.
    for bad, why in [({**args, "video_id": paul.id + 1}, "introuvable"), ({**args, "accounts": ["Compte TikTok 9"]}, "aucun compte"),
                     ({**args, "when": "2020-01-01 10:00"}, "trop proche")]:
        out, err = await _run(token, "create_draft", bad)
        assert err and why in out.lower(), out


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_find_accounts_by_real_name(pg_session, assistant, tiktok):
    """« Tous mes comptes alice » : Chapote fait la correspondance, l'IA ne reçoit que les alias ;
    la page reçoit la table alias -> vrai nom, groupes compris."""
    from src.models.cm import CmGroup, CmGroupAccount
    a, b, a1, paul = await _setup(pg_session)
    g = CmGroup(owner_user_id=a.id, name="Naltpom Piano")
    pg_session.add(g)
    await pg_session.flush()
    pg_session.add(CmGroupAccount(group_id=g.id, platform="tiktok", account_id=a1.id))
    await pg_session.commit()
    async with Client(pg_session) as c:
        ha = c.as_(a)
        await _consent(ha, captions=True)
        await ha.put(f"/api/cm/assistant/accounts/tiktok/{a1.id}/permissions",
                     json={"stats": True, "planning": True, "captions": True})
        token = await _token(ha)
        aliases = (await ha.get("/api/cm/assistant/token")).json()["aliases"]
    assert aliases["Compte TikTok 1"] == "alice.secret (TikTok)" and aliases["Groupe 1"] == "Naltpom Piano"
    out, err = await _run(token, "find_accounts", {"text": "ALICE"})
    assert not err and json.loads(out)["comptes"] == [{"compte": "Compte TikTok 1", "reseau": "TikTok"}]
    assert "alice.secret" not in out
    out, err = await _run(token, "find_accounts", {"text": "mes comptes naltpom"})
    res = json.loads(out)
    assert res["groupes"] == [{"groupe": "Groupe 1", "comptes": ["Compte TikTok 1"]}] and "Naltpom" not in out.replace(res["recherche"], "")
    out, err = await _run(token, "my_accounts", {})
    assert not err and json.loads(out)["groupes"] == [{"groupe": "Groupe 1", "comptes": ["Compte TikTok 1"]}]
    out, err = await _run(token, "find_accounts", {"text": "bob"})
    assert not err and json.loads(out)["comptes"] == [] and "bob" not in out.replace(json.loads(out)["recherche"], "")


def test_when_and_fake_links():
    """« demain 18h23 » compris par Chapote ; un lien de brouillon inventé par l'IA est retiré de la réponse."""
    from src.services.ai_service import _guard_draft_links
    from src.cm.apps.espace.assistant.drafts import parse_when
    assert parse_when("Demain à 18h23").strftime("%H:%M") == "18:23"
    assert parse_when("2026-11-27T18:23:00").strftime("%Y-%m-%d %H:%M") == "2026-11-27 18:23"
    assert parse_when("n'importe quand") is None
    fake = ("Le brouillon est prêt :\n- [Lancer la programmation](https://cm.chapote.fr/draft/launch/1234567890)\n"
            "- [Ouvrir le brouillon](https://cm.chapote.fr/brouillon/1234567890)\nRien n'est programmé avant.")
    out = _guard_draft_links(fake, [], "Compte TikTok 1 n'est pas dans le même espace que cette vidéo")
    assert "1234567890" not in out and "est prêt" not in out
    assert out.startswith("Je n'ai pas pu créer le brouillon : Compte TikTok 1 n'est pas dans le même espace"), out
    real = "https://cm.chapote.fr/brouillon/95/lancer?s=abc"
    assert _guard_draft_links(f"[Lancer]({real})", [f'{{"url": "{real}"}}']) == f"[Lancer]({real})"
    assert _guard_draft_links("Voir https://cm.chapote.fr/stats", []) == "Voir https://cm.chapote.fr/stats"
