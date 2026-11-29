"""Parcours d'inscription « discussion » : conversation guidée (pages/parcours/Discussion.tsx côté site).

Il s'appuie sur les briques du parcours « planifier » (compte provisoire : cm_provisional.py, zone temporaire :
cm_temp_storage.py, programmation : POST /api/cm/journeys/schedule, finalisation, Drive). Ce module ajoute :

- **La publication de test** (une seule) : `test_time` fixe l'heure côté serveur, « dans 3 minutes » (une heure
  proposée par l'écran n'est acceptée qu'entre 2 et 5 minutes), un seul compte, et refuse un deuxième essai.
  La route de programmation pose ensuite `CmProvisional.test_post_id`, que `cm_provisional.publish_refusal` laisse
  partir, elle seule ; son envoi lance les 15 minutes (`cm_provisional.note_test_sent`). `test_view` relance ce
  départ si l'envoi a échoué avant d'être noté (filet).
- **La conversation reprise** (`save_chat`) : l'étape et les réponses, gardées sur la ligne provisoire (petit JSON
  borné) pour survivre à la connexion chez la plateforme et au rechargement de la page.
- **L'aide à la légende** (`caption_help`) : même prestataire, même modèle et même clé que l'assistant de cm (le
  bot assistant de chapote.fr, services/cm_assistant.assistant_bot, appelé par les adaptateurs d'ai_service).
  « Proposer » (titre, légende, hashtags à partir de ce que la personne dit de sa vidéo), « Orthographe seulement »
  (jamais un mot changé : `keeps_wording` le vérifie ici, sinon le texte d'origine est rendu tel quel) et
  « Reformuler » (seulement si la personne le demande). Dans la langue de la personne.
- **Le commentaire de démonstration** (`test_comments`) : la lecture habituelle des commentaires
  (cm_inbox.sync_one_video, même chose que la boîte de réception) pour la seule vidéo de test, pendant 10 minutes.
  TikTok ne donne pas les commentaires : `supported = False`, l'écran passe poliment.
- **« Me prévenir »** de la future offre de stockage au Go : `users.cm_plan_notify_at` (aucun paiement, aucun envoi).
- `platform_limits` : limites des plateformes reprises des constantes du code (tiktok_service, youtube_service,
  instagram_service, CM_MAX_UPLOAD_MB), pour l'estimation de place du site (cm/src/parcours-estimate.ts).
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.time import utcnow
from src.models.cm import (
    T_AWAITING_ROUTINE,
    T_DISPATCHING,
    T_FAILED,
    T_INBOX,
    T_PUBLISHED,
    T_PUBLISHING,
    T_ROUTINE_CLAIMED,
    CmComment,
    CmTarget,
    CmVideo,
)
from src.models.cm_journey import CmProvisional
from src.models.user import User
from src.services import cm_journeys as journeys

logger = logging.getLogger(__name__)

TEST_LEAD = timedelta(minutes=3)
TEST_LEAD_MIN = timedelta(minutes=2)
TEST_LEAD_MAX = timedelta(minutes=5)
COMMENT_WATCH = timedelta(minutes=10)
# Statuts d'une cible déjà partie (ou dont l'envoi a été tenté) : le temps pour finaliser a commencé.
SENT = (T_DISPATCHING, T_PUBLISHING, T_AWAITING_ROUTINE, T_ROUTINE_CLAIMED, T_PUBLISHED, T_INBOX, T_FAILED)
CHAT_MAX_CHARS = 6000
DESCRIPTION_MAX = 1000
TITLE_MAX = 100                     # YouTube : 100 caractères (le plus court des trois)
CAPTION_MAX = 2200                  # Instagram et TikTok
HASHTAGS_MAX = 10
AI_MAX_TOKENS = 700

AI_UNAVAILABLE = "L'aide à l'écriture n'est pas disponible pour le moment : écrivez votre texte, je le garde tel quel."


# ------------------------------------------------------- publication de test ---

def test_time(prov: CmProvisional, n_targets: int, requested: Optional[datetime]) -> datetime:
    """Heure de la publication de test, décidée ici : maintenant + 3 minutes (une heure proposée par l'écran n'est
    gardée qu'entre 2 et 5 minutes). Un seul compte, un seul essai."""
    if prov.test_post_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "test_used", "message":
                            "La publication de test a déjà été programmée : une seule avant la fin de l'inscription."})
    if n_targets != 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "one_account", "message":
                            "Pour l'essai, choisissez un seul compte."})
    now = utcnow()
    if requested is None:
        return now + TEST_LEAD
    if not (now + TEST_LEAD_MIN - timedelta(seconds=5) <= requested <= now + TEST_LEAD_MAX):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "test_time", "message":
                            "La publication de test part dans 3 minutes environ."})
    return requested


async def test_target(db: AsyncSession, prov: CmProvisional) -> Optional[CmTarget]:
    if prov.test_post_id is None:
        return None
    return (await db.execute(select(CmTarget).where(CmTarget.post_id == prov.test_post_id)
                             .order_by(CmTarget.id).limit(1))).scalar_one_or_none()


async def test_view(db: AsyncSession, prov: CmProvisional) -> Optional[dict]:
    """La publication de test pour l'écran (heure, statut, lien). Filet : partie mais temps pas encore lancé
    (envoi en échec avant d'avoir été noté) -> lancé maintenant. Committe dans ce cas."""
    from src.services import cm_provisional
    from src.services import cm_service as cm

    t = await test_target(db, prov)
    if t is None:
        return None
    if t.status in SENT and prov.window_started_at is None:
        await cm_provisional.note_test_sent(db, prov)
        await db.commit()
    return {"post_id": prov.test_post_id, "platform": t.platform, "account_id": t.account_id, "status": t.status,
            "scheduled_at": cm.iso(t.scheduled_at), "published_at": cm.iso(t.published_at), "url": t.url,
            "sent": t.status in SENT, "error": t.error_message if t.status == T_FAILED else None,
            "notice": t.notice}


def platform_limits() -> dict:
    """Taille et durée maximales par plateforme, telles que le code les applique (cm_service.check_video_for)."""
    from src.services import cm_service as cm
    from src.services import instagram_service as ig
    from src.services import tiktok_service as tt
    from src.services import youtube_service as yt

    upload = cm.max_upload_bytes()
    return {
        "upload_max_bytes": upload,
        "tiktok": {"max_bytes": min(tt.max_upload_bytes(), upload), "max_duration_sec": tt.MAX_DURATION_SEC,
                   "min_duration_sec": 0},
        "youtube": {"max_bytes": min(yt.max_upload_bytes(), upload), "max_duration_sec": yt.MAX_DURATION_SEC,
                    "min_duration_sec": 0},
        "instagram": {"max_bytes": min(ig.MAX_VIDEO_SIZE, upload), "max_duration_sec": ig.MAX_DURATION_SEC,
                      "min_duration_sec": ig.MIN_DURATION_SEC},
    }


# ------------------------------------------------------------- conversation ---

def save_chat(prov: CmProvisional, step: str, answers: dict) -> None:
    """Étape et réponses de la conversation. Borné (un petit JSON, jamais de fichier ni de texte libre long).
    Pas de commit."""
    data = {"step": step[:40], "answers": answers, "at": utcnow().isoformat() + "Z"}
    if len(json.dumps(data, ensure_ascii=False)) > CHAT_MAX_CHARS:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Conversation trop longue à garder.")
    prov.chat = data


async def set_plan_notify(db: AsyncSession, user: User, on: bool) -> None:
    """« Me prévenir » de la future offre de stockage au Go. Committe."""
    user.cm_plan_notify_at = (user.cm_plan_notify_at or utcnow()) if on else None
    await db.commit()
    if on:
        await journeys.milestone(db, user, journeys.PLAN_NOTIFY)


# ------------------------------------------------------- aide à la légende ---

def _fold(word: str) -> str:
    """Mot sans accents, sans ponctuation autour, en minuscules (comparaison des corrections)."""
    w = unicodedata.normalize("NFKD", word.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return w.strip(".,;:!?…«»\"'’()[]{}-–—*")


def keeps_wording(original: str, corrected: str) -> bool:
    """Vrai si `corrected` ne fait que corriger l'orthographe de `original` : mêmes mots, dans le même ordre,
    chacun seulement retouché (accents, lettres, ponctuation collée). Un mot remplacé, ajouté ou retiré : faux."""
    a = [w for w in original.split() if _fold(w)]          # ponctuation seule (« ! », « : ») : libre
    b = [w for w in corrected.split() if _fold(w)]
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        fx, fy = _fold(x), _fold(y)
        if fx == fy:
            continue
        if difflib.SequenceMatcher(None, fx, fy).ratio() < 0.5:
            return False
    return True


def _clean_tags(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    out: list[str] = []
    for tag in raw or []:
        t = re.sub(r"[^\w]", "", str(tag).lstrip("#"), flags=re.UNICODE)[:40]
        if t and ("#" + t).lower() not in {x.lower() for x in out}:
            out.append("#" + t)
    return out[:HASHTAGS_MAX]


def _parse(text: str) -> dict:
    """Premier objet JSON de la réponse du modèle -> {title, caption, hashtags}."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"title": str(data.get("title") or "").strip()[:TITLE_MAX],
            "caption": str(data.get("caption") or "").strip()[:CAPTION_MAX],
            "hashtags": _clean_tags(data.get("hashtags"))}


_PROMPTS = {
    "fr": {
        "suggest": ("Tu aides une personne à préparer une vidéo courte (TikTok, YouTube Shorts, Instagram Reels). "
                    "À partir de ce qu'elle dit de sa vidéo, propose un titre, une légende et des hashtags, en "
                    "français. Titre : 60 caractères au plus, sans hashtag. Légende : une à trois phrases courtes, "
                    "ton naturel et chaleureux, sans hashtag. Hashtags : 3 à 6, pertinents. N'invente aucun fait "
                    "absent de la description (prix, lieu, nom, date). Réponds UNIQUEMENT par un objet JSON : "
                    '{"title": "…", "caption": "…", "hashtags": ["#…"]}.'),
        "spelling": ("Corrige UNIQUEMENT l'orthographe, les accents, les accords et la ponctuation évidente du titre "
                     "et de la légende ci-dessous. Ne change JAMAIS les mots choisis, leur ordre, le ton, les emojis "
                     "ni les hashtags ; n'ajoute et ne retire rien. Si tout est juste, rends le texte tel quel. "
                     'Réponds UNIQUEMENT par un objet JSON : {"title": "…", "caption": "…"}.'),
        "reword": ("La personne te demande de reformuler son titre et sa légende pour une vidéo courte, en "
                   "français : plus clair et plus accrocheur, même sens, même ton, sans rien inventer. Hashtags : "
                   "garde les siens, ajoute-en au plus deux pertinents. Réponds UNIQUEMENT par un objet JSON : "
                   '{"title": "…", "caption": "…", "hashtags": ["#…"]}.'),
    },
    "en": {
        "suggest": ("You help someone prepare a short video (TikTok, YouTube Shorts, Instagram Reels). From what "
                    "they say about the video, suggest a title, a caption and hashtags, in English. Title: 60 "
                    "characters at most, no hashtag. Caption: one to three short sentences, natural and warm, no "
                    "hashtag. Hashtags: 3 to 6, relevant. Do not invent any fact missing from the description "
                    "(price, place, name, date). Reply ONLY with a JSON object: "
                    '{"title": "…", "caption": "…", "hashtags": ["#…"]}.'),
        "spelling": ("Fix ONLY the spelling, accents, agreement and obvious punctuation of the title and caption "
                     "below. NEVER change the chosen words, their order, the tone, the emojis or the hashtags; add "
                     "and remove nothing. If everything is right, return the text unchanged. Reply ONLY with a JSON "
                     'object: {"title": "…", "caption": "…"}.'),
        "reword": ("The person asks you to reword their title and caption for a short video, in English: clearer "
                   "and catchier, same meaning, same tone, invent nothing. Hashtags: keep theirs, add at most two "
                   'relevant ones. Reply ONLY with a JSON object: {"title": "…", "caption": "…", "hashtags": ["#…"]}.'),
    },
}


def _mock(mode: str, prompt: str) -> str:
    """MOCK_AI (dev, tests sans prestataire) : réponse fixe et prévisible, aucun appel réseau."""
    data = json.loads(prompt)
    if mode == "suggest":
        first = data["description"].strip().rstrip(".")
        words = sorted({w.lower() for w in re.findall(r"[\wÀ-ÿ]+", first) if len(w) > 5}, key=len, reverse=True)[:3]
        title = " ".join(first.split()[:6])
        return json.dumps({"title": title[:1].upper() + title[1:], "caption": f"{first[:1].upper()}{first[1:]}. Dites-moi en commentaire ce que vous en pensez !",
                           "hashtags": ["#" + w for w in words] or ["#video"]}, ensure_ascii=False)
    return json.dumps({"title": data.get("title", ""), "caption": data.get("caption", ""),
                       "hashtags": data.get("hashtags", [])}, ensure_ascii=False)


async def ai_available(db: AsyncSession) -> Optional[str]:
    """Prestataire de l'assistant de cm s'il peut répondre (nom affiché), sinon None."""
    from src.services import ai_service
    from src.services import cm_assistant as ca

    if settings.MOCK_AI:
        return "Chapote"
    bot = await ca.assistant_bot(db)
    if bot is None or not ai_service.resolve_api_key(bot) or bot.ai_provider not in ai_service._PROVIDER_ADAPTERS:
        return None
    return await ca.provider(db)


async def _llm(db: AsyncSession, mode: str, system: str, prompt: str) -> str:
    """Un seul échange, sans outil, avec le prestataire et le modèle du bot assistant de cm (mêmes réglages et même
    clé que l'assistant). Remplacé dans les tests."""
    import httpx

    from src.services import ai_service
    from src.services import cm_assistant as ca

    if settings.MOCK_AI:
        return _mock(mode, prompt)
    bot = await ca.assistant_bot(db)
    key = ai_service.resolve_api_key(bot) if bot is not None else None
    adapter = ai_service._PROVIDER_ADAPTERS.get(bot.ai_provider) if bot is not None else None
    if not key or adapter is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "ai_unavailable", "message": AI_UNAVAILABLE})
    history = [{"role": "user", "content": prompt}]
    temperature = 0.0 if mode == "spelling" else min(0.9, max(0.2, (bot.temperature or 50) / 100))
    try:
        async with httpx.AsyncClient(timeout=ai_service.AI_TIMEOUT_S) as client:
            turn = await adapter.request(client, key, bot, system, adapter.init_messages(system, history), [], temperature)
    except httpx.HTTPError as e:
        logger.info("cm : aide à la légende indisponible (%s)", type(e).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "ai_unavailable", "message": AI_UNAVAILABLE})
    return turn.text or ""


async def caption_help(db: AsyncSession, mode: str, lang: str, *, description: str = "", title: str = "",
                       caption: str = "", hashtags: Optional[list[str]] = None) -> dict:
    """{title, caption, hashtags, unchanged}. « spelling » : chaque champ dont un mot aurait changé est rendu tel
    quel (`unchanged` vrai si rien n'a bougé)."""
    lang = "en" if lang == "en" else "fr"
    tags = _clean_tags(hashtags or [])
    if mode == "suggest":
        description = " ".join((description or "").split())[:DESCRIPTION_MAX]
        if len(description) < 3:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Dites-moi en quelques mots de quoi parle la vidéo.")
        payload = {"description": description}
    else:
        title, caption = (title or "").strip()[:TITLE_MAX], (caption or "").strip()[:CAPTION_MAX]
        if not title and not caption:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Écrivez d'abord un titre ou une légende.")
        payload = {"title": title, "caption": caption, "hashtags": tags}
    out = _parse(await _llm(db, mode, _PROMPTS[lang][mode], json.dumps(payload, ensure_ascii=False)))
    if mode == "spelling":
        fixed_title = out["title"] if out["title"] and keeps_wording(title, out["title"]) else title
        fixed_caption = out["caption"] if out["caption"] and keeps_wording(caption, out["caption"]) else caption
        return {"title": fixed_title, "caption": fixed_caption, "hashtags": tags,
                "unchanged": fixed_title == title and fixed_caption == caption}
    if not out["title"] and not out["caption"]:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "ai_unavailable", "message": AI_UNAVAILABLE})
    if mode == "reword":
        out["hashtags"] = _clean_tags(tags + [t for t in out["hashtags"] if t.lower() not in {x.lower() for x in tags}][:2])
    return {**out, "unchanged": False}


# ------------------------------------------------ commentaire de démonstration ---

def _own_ids(platform: str, acc) -> tuple[set[str], set[str]]:
    """Identifiants et pseudos du compte lui-même (« c'est vous ! »)."""
    if acc is None:
        return set(), set()
    if platform == "youtube":
        return {str(acc.channel_id)}, {(acc.title or "").lower()} - {""}
    return {str(acc.ig_user_id)} - {"None", ""}, {(acc.username or "").lower().lstrip("@")} - {""}


async def test_comments(db: AsyncSession, user: User, prov: CmProvisional, *, fetch: bool = True) -> dict:
    """Commentaires reçus sous la publication de test. `state` : none (pas d'essai), waiting (pas encore en ligne),
    unsupported (la plateforme ne les donne pas à Chapote), ready. Relit la vidéo par l'API pendant 10 minutes après
    la mise en ligne (`fetch`, limité par la route)."""
    from src.services import cm_inbox as inbox

    t = await test_target(db, prov)
    if t is None:
        return {"state": "none", "comments": []}
    if t.status != T_PUBLISHED or not t.external_id:
        return {"state": "waiting", "platform": t.platform, "comments": []}
    acc = await inbox.account_of(db, t.platform, t.account_id)
    caps = inbox.capabilities(t.platform, acc)
    if not caps["read"]:
        return {"state": "unsupported", "platform": t.platform, "comments": [], "url": t.url}
    watching = t.published_at is None or utcnow() - t.published_at <= COMMENT_WATCH
    if fetch and watching and caps["source"] == "api":
        video = (await db.execute(select(CmVideo).where(CmVideo.platform == t.platform, CmVideo.account_id == t.account_id,
                                                        CmVideo.external_id == t.external_id))).scalar_one_or_none()
        if video is not None:
            try:
                await inbox.sync_one_video(db, t.platform, acc, video)
            except Exception as e:                # noqa: BLE001 — la démonstration ne casse jamais le parcours
                logger.info("cm : commentaires de la publication de test non relus (%s)", type(e).__name__)
                await db.rollback()
    rows = (await db.execute(select(CmComment).where(
        CmComment.platform == t.platform, CmComment.account_id == t.account_id, CmComment.media_id == t.external_id)
        .order_by(CmComment.published_at.asc().nulls_last(), CmComment.id).limit(20))).scalars().all()
    ids, names = _own_ids(t.platform, acc)
    comments = [{"id": c.id, "author": c.author, "text": (c.text or "")[:500], "published_at": c.published_at.isoformat() + "Z" if c.published_at else None,
                 "mine": bool((c.author_id and c.author_id in ids) or (c.author and c.author.lower().lstrip("@") in names))}
                for c in rows]
    if comments:
        await journeys.milestone(db, user, journeys.COMMENT_SEEN)
    return {"state": "ready", "platform": t.platform, "comments": comments, "url": t.url, "watching": watching}
