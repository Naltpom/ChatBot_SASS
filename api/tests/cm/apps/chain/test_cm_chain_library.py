"""Déclencheur `library.asset.added` (services/bricks/library.py) et modèle `content.library_autopost` : vidéo nouvelle
trouvée par la relecture d'un dossier, vidéo déjà connue, dossier d'un autre espace ou non choisi, vidéo déjà gérée
par l'outil, dossier d'archives d'un Drive, règle « vidéo ajoutée → publication » de bout en bout, source de choix
`library_sources`, dossier sans variable. Google Drive simulé ; vraie base jetable ; catalogue réel."""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from chain_helpers import block, make_rule, make_user, runs_of
from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import CmAsset, CmDriveLink, CmGroup, CmPost, CmSource, CmTarget, InstagramAccount
from src.models.cm_events import CmEvent
from src.services import cm_bricks, cm_jobs
from src.cm.apps.chain import service as cm_chain
from src.cm.apps.chain import engine as cm_chain_engine
from src.cm.core import tenant as cm_tenant
from src.cm.apps.content.library import service as lib
from src.services.cm_bricks_check import check_template
from src.cm.apps.chain.vars import accepted_types, check_params

pytestmark = [pytest.mark.real_db, pytest.mark.asyncio]

KEY = "library.asset.added"
TEMPLATE = "content.library_autopost"
NOTIFY = block("chain.notify.me", text="{{trigger.asset.name}}")


class _Drive:
    """Dossiers Drive simulés : fichiers par dossier, textes lus par id."""

    def __init__(self):
        self.files: dict[str, list[dict]] = {}
        self.texts: dict[str, str] = {}

    def video(self, folder: str, file_id: str, name: str = "clip.mp4") -> None:
        self.files.setdefault(folder, []).append({
            "id": file_id, "name": name, "mimeType": "video/mp4", "size": "30000", "parents": [folder],
            "createdTime": "2026-11-20T10:00:00Z", "modifiedTime": "2026-11-20T10:00:00Z",
            "videoMediaMetadata": {"width": 1080, "height": 1920, "durationMillis": "30000"}})

    def infos(self, folder: str, file_id: str, text: str) -> None:
        self.files.setdefault(folder, []).append({
            "id": file_id, "name": "infos.json", "mimeType": "application/json", "parents": [folder],
            "modifiedTime": "2026-11-20T10:00:00Z"})
        self.texts[file_id] = text

    async def get_folder(self, folder_id: str) -> dict:
        return {"id": folder_id, "name": f"Dossier {folder_id}", "capabilities": {"canEdit": False}}

    async def walk(self, folder_id: str, skip=None) -> list[tuple[str, dict]]:
        return [("", f) for f in self.files.get(folder_id, [])]

    async def read_text(self, file_id: str, max_bytes: int = 0) -> str:
        return self.texts[file_id]


@pytest.fixture
def env(pg_session, monkeypatch, tmp_path):
    drive = _Drive()
    for name in ("get_folder", "walk", "read_text"):
        monkeypatch.setattr(lib.gd, name, getattr(drive, name))
    monkeypatch.setattr(settings, "CM_MEDIA_DIR", str(tmp_path / "cm"))
    monkeypatch.setattr(cm_jobs, "launch", lambda target_id: None)
    monkeypatch.setattr(cm_chain_engine, "_index", (None, {}))
    return pg_session, drive


async def _source(db, user, folder: str, **fields) -> CmSource:
    """Dossier relié et déjà relu une fois : ses vidéos suivantes sont « ajoutées »."""
    src = CmSource(owner_user_id=user.id, created_by_user_id=user.id, provider="gdrive", folder_id=folder,
                   name=f"Dossier {folder}", verified=True, last_scan_at=utcnow() - timedelta(hours=1), **fields)
    db.add(src)
    await db.commit()
    return src


async def _scan_and_tick(db, src: CmSource) -> dict:
    result = await lib.scan_source(db, src)
    for _ in range(2):
        await cm_chain_engine.tick(db)
    return result


async def _asset(db, file_id: str) -> CmAsset:
    return (await db.execute(select(CmAsset).where(CmAsset.file_id == file_id))).scalar_one()


async def _count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


def _template() -> cm_bricks.Template:
    return next(t for t in cm_bricks.templates() if t.key == TEMPLATE)


def _completed(source_id: int, account: str) -> dict:
    """Définition du modèle, champs à compléter remplis comme dans l'éditeur."""
    definition = _template().definition
    params = {**definition["steps"][0]["params"], "platform": "instagram", "account": account, "title": "Nouveau clip"}
    return {"trigger": {**definition["trigger"], "params": {"source": source_id}},
            "steps": [{**definition["steps"][0], "params": params}]}


async def test_a_new_video_found_by_a_scan_starts_an_active_rule(env):
    db, drive = env
    user = await make_user(db, "lib-a@example.test")
    src = await _source(db, user, "fold-a")
    rule = await make_rule(db, user, block(KEY, source=src.id), [NOTIFY])
    drive.video("fold-a", "vid-new", "nocturne.mp4")
    assert (await _scan_and_tick(db, src))["added"] == 1
    asset = await _asset(db, "vid-new")
    (run,) = await runs_of(db, rule.id)
    assert run.status == "succeeded", run.error
    assert run.vars["trigger"] == {"asset.id": asset.id, "asset.name": "nocturne.mp4", "source.id": src.id}


async def test_a_video_already_known_starts_nothing(env):
    db, drive = env
    user = await make_user(db, "lib-b@example.test")
    src = await _source(db, user, "fold-b")
    db.add(CmAsset(source_id=src.id, file_id="vid-old", name="ancien.mp4"))
    await db.commit()
    rule = await make_rule(db, user, block(KEY), [NOTIFY])
    drive.video("fold-b", "vid-old", "ancien.mp4")
    assert (await _scan_and_tick(db, src))["added"] == 0
    assert await runs_of(db, rule.id) == []
    assert await _count(db, CmEvent) == 0


async def test_a_folder_of_another_space_or_not_chosen_starts_nothing(env):
    db, drive = env
    owner = await make_user(db, "lib-c@example.test")
    stranger = await make_user(db, "lib-d@example.test")
    src = await _source(db, owner, "fold-c")
    other = await _source(db, owner, "fold-c2")
    foreign = await make_rule(db, stranger, block(KEY), [NOTIFY])
    elsewhere = await make_rule(db, owner, block(KEY, source=other.id), [NOTIFY])
    anywhere = await make_rule(db, owner, block(KEY), [NOTIFY])
    drive.video("fold-c", "vid-c")
    await _scan_and_tick(db, src)
    assert await runs_of(db, foreign.id) == [] and await runs_of(db, elsewhere.id) == []
    assert [r.status for r in await runs_of(db, anywhere.id)] == ["succeeded"]


async def test_a_video_already_handled_by_the_tool_starts_nothing(env):
    db, drive = env
    user = await make_user(db, "lib-e@example.test")
    src = await _source(db, user, "fold-e")
    rule = await make_rule(db, user, block(KEY), [NOTIFY])
    drive.video("fold-e", "vid-e")
    drive.infos("fold-e", "inf-e", '{"compte": "kiwi", "id": "k1", "statut": "publiee"}')
    assert (await _scan_and_tick(db, src))["added"] == 1
    assert (await _asset(db, "vid-e")).kind == "published"
    assert await runs_of(db, rule.id) == []


async def test_the_archive_folder_of_a_drive_is_never_a_source(env):
    db, drive = env
    user = await make_user(db, "lib-j@example.test")
    archives = await _source(db, user, "fold-j")
    mine = await _source(db, user, "fold-j2")
    db.add(CmDriveLink(owner_user_id=user.id, refresh_token_enc="x", root_folder_id="fold-j", source_id=archives.id))
    await db.commit()
    rule = await make_rule(db, user, block(KEY), [NOTIFY])
    drive.video("fold-j", "vid-archived", "publiee.mp4")
    assert (await _scan_and_tick(db, archives))["added"] == 1
    assert (await _asset(db, "vid-archived")).kind is None and await runs_of(db, rule.id) == []
    tenant = await cm_tenant.tenant(db, user, None)
    assert [x["value"] for x in await cm_bricks.choices_for("library_sources", db, tenant)] == [mine.id]


async def test_new_video_then_publish_creates_a_draft_end_to_end(env):
    db, drive = env
    user = await make_user(db, "lib-f@example.test")
    ig = InstagramAccount(owner_user_id=user.id, mode="routine", username="ig.lib")
    db.add(ig)
    await db.commit()
    src = await _source(db, user, "fold-f")
    tenant = await cm_tenant.tenant(db, user, None)
    rule = await cm_chain.create_rule(db, user, tenant, title="Bibliothèque", enabled=True,
                                      definition=_completed(src.id, f"instagram:{ig.id}"))
    drive.video("fold-f", "vid-f", "clair-de-lune.mp4")
    await _scan_and_tick(db, src)
    asset = await _asset(db, "vid-f")
    (run,) = await runs_of(db, rule.id)
    assert run.status == "succeeded", run.error
    post = (await db.execute(select(CmPost))).scalar_one()
    (target,) = (await db.execute(select(CmTarget).where(CmTarget.post_id == post.id))).scalars().all()
    assert (post.asset_id, post.title, post.ref) == (asset.id, "Nouveau clip", f"chain/{rule.id}/{run.id}/0")
    assert post.draft_at is not None and (target.platform, target.account_id, target.status) == \
        ("instagram", ig.id, "DRAFT")
    await _scan_and_tick(db, src)
    assert await _count(db, CmPost) == 1 and len(await runs_of(db, rule.id)) == 1


async def test_the_template_loads_and_validates_once_completed(env):
    db, _ = env
    t = _template()
    assert check_template(t) == [] and t.provider == "content"
    step = t.definition["steps"][0]
    assert (t.definition["trigger"]["key"], step["key"]) == (KEY, "content.post.publish")
    assert {k: step["params"][k] for k in ("source", "asset", "when")} == \
        {"source": "asset", "asset": "{{trigger.asset.id}}", "when": "draft"}
    fill = cm_bricks.to_fill()
    assert [step["params"][k] for k in ("platform", "account", "title")] == [fill, fill, fill]
    user = await make_user(db, "lib-g@example.test")
    bricks = await cm_chain.open_bricks(db, user)
    cm_chain.check_definition(t.definition, bricks, activating=False)
    checked = cm_chain.check_definition(_completed(7, "instagram:3"), bricks, activating=True)
    assert checked["steps"][0]["params"]["asset"] == "{{trigger.asset.id}}"
    tenant = await cm_tenant.tenant(db, user, None)
    listed = {x["key"]: x for x in (await cm_chain.catalog_for(db, user, tenant))["templates"]}
    assert listed[TEMPLATE]["missing"] == []


async def test_library_sources_lists_only_the_folders_of_the_person(env):
    db, _ = env
    user = await make_user(db, "lib-h@example.test")
    stranger = await make_user(db, "lib-i@example.test")
    mine = await _source(db, user, "fold-h")
    gone = await _source(db, user, "fold-h2", revoked_at=utcnow())
    theirs = await _source(db, stranger, "fold-i")
    tenant = await cm_tenant.tenant(db, user, None)
    listed = await cm_bricks.choices_for("library_sources", db, tenant)
    assert listed == [{"value": mine.id, "label": "Dossier fold-h"}]
    assert {gone.id, theirs.id}.isdisjoint(x["value"] for x in listed)
    group, hidden = CmGroup(owner_user_id=user.id, name="Musique"), CmGroup(owner_user_id=user.id, name="Autre")
    db.add_all([group, hidden])
    await db.flush()
    mine.group_id = group.id
    shut = await _source(db, user, "fold-h3", group_id=hidden.id)
    tenant.group_ids = [group.id]
    listed = await cm_bricks.choices_for("library_sources", db, tenant)
    assert [x["value"] for x in listed] == [mine.id] and shut.id != mine.id


async def test_the_folder_accepts_no_variable(env):
    brick = next(b for b in cm_bricks.catalog() if b.key == KEY)
    assert accepted_types(brick.params["properties"]["source"]) == ()
    with pytest.raises(HTTPException) as e:
        check_params(brick, {"source": "{{hook.folder}}"}, {"hook.folder": "text"}, activating=True,
                     path="trigger.params")
    assert (e.value.detail["code"], e.value.detail["path"]) == ("variable_type", "trigger.params.source")
