from datetime import timedelta

import pytest
from sqlalchemy import select

from src.core.time import utcnow
from src.models.cm import CmTarget

from helpers.cm import _tt_target, _yt_target, cmenv  # noqa: F401  (fixture)
from helpers.cm_review import _ready
from helpers.tiktok import Client, _account, _user, tiktok  # noqa: F401  (fixture)
from helpers.youtube import _account as _yt_account, google  # noqa: F401  (fixture)


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_title_changed_after_creation(pg_session, cmenv, tiktok, google):
    u = await _user(pg_session, "a@t.dev")
    tk = await _account(pg_session, owner=u, open_id="ti1")
    yt = await _yt_account(pg_session, owner=u)
    yt2 = await _yt_account(pg_session, owner=u, channel_id="UC-second")
    await pg_session.commit()
    later = (utcnow() + timedelta(days=1)).isoformat() + "Z"
    own = _yt_target(yt2.id, scheduled_at=later)
    own["options"]["title"] = "Titre à part"
    async with Client(pg_session) as c:
        h = c.as_(u)
        pid = await _ready(h, [_tt_target(tk.id, scheduled_at=later), _yt_target(yt.id, scheduled_at=later), own],
                           rights="public_domain")
        assert (await h.patch(f"/api/cm/posts/{pid}", json={"title": "   "})).status_code == 400
        r = await h.patch(f"/api/cm/posts/{pid}", json={"title": "  Nouveau titre "})
        assert r.status_code == 200, r.text
        assert r.json()["title"] == "Nouveau titre"
        rows = (await pg_session.execute(select(CmTarget).where(CmTarget.post_id == pid))).scalars().all()
        for t in rows:
            await pg_session.refresh(t)
        titles = {t.account_id: t.options.get("title") for t in rows if t.platform == "youtube"}
        assert titles == {yt.id: "Nouveau titre", yt2.id: "Titre à part"}
        # Trop long pour YouTube : refusé, rien ne change.
        r = await h.patch(f"/api/cm/posts/{pid}", json={"title": "a" * 150})
        assert r.status_code == 400 and r.json()["detail"].startswith("YouTube")
        assert (await h.get(f"/api/cm/posts/{pid}")).json()["title"] == "Nouveau titre"
        # Déjà publiée : le titre de la publication change, pas celui envoyé.
        for t in rows:
            t.status, t.published_at = "PUBLISHED", utcnow()
        await pg_session.commit()
        r = await h.patch(f"/api/cm/posts/{pid}", json={"title": "Après coup"})
        assert r.status_code == 200 and r.json()["title"] == "Après coup"
        for t in rows:
            await pg_session.refresh(t)
        assert {t.options.get("title") for t in rows if t.platform == "youtube"} == {"Nouveau titre", "Titre à part"}
