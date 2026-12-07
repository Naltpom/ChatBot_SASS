"""Modèles d'automatisation de Content : rattrapage, cross-post, relance d'un échec, alertes sur les chiffres d'une
vidéo, brouillon d'une nouvelle vidéo de la bibliothèque, commentaire d'appel. Les textes des notifications sont en
français : la personne les modifie dans l'éditeur."""
from __future__ import annotations

from src.services import cm_bricks as b

b.template(
    "content.catch_up", provider="content", jobs=("video_creator",),
    title="Rattrapage", title_en="Catch-up",
    description="Quand une vidéo Instagram a 48 h et au moins 100 j'aime sans être sur TikTok, l'ajouter à TikTok "
                "et YouTube au prochain créneau libre, deux fois par jour au plus.",
    description_en="When an Instagram video is 48 h old with at least 100 likes and isn't on TikTok, add it to "
                   "TikTok and YouTube at the next free slot, at most twice a day.",
    gain="Vos vidéos Instagram qui marchent reprises sur TikTok et YouTube, sans y penser.",
    gain_en="Your Instagram videos that do well reposted on TikTok and YouTube, without thinking about it.",
    definition={
        "trigger": {"key": "content.video.age", "version": 1, "params": {
            "hours": 48, "platforms": ["instagram"], "accounts": b.to_fill()}},
        "conditions": [
            {"key": "content.video.metric", "version": 1, "params": {"metric": "likes", "value": 100}},
            {"key": "content.post.on_platform", "version": 1, "params": {"platform": "tiktok", "present": False}},
            {"key": "chain.runs.daily_max", "version": 1, "params": {"max": 2}},
        ],
        "steps": [{"key": "content.post.add_platforms", "version": 1, "params": {
            "accounts": b.to_fill(), "when": "next_slot"}}],
    },
)

b.template(
    "content.cross_post", provider="content", jobs=("video_creator", "social_media_manager"),
    title="Cross-post", title_en="Cross-post",
    description="Quand une publication d'un compte est en ligne et n'est pas encore sur une autre plateforme, "
                "l'y programmer 2 h plus tard.",
    description_en="When a post from an account goes live and isn't on another platform yet, schedule it there "
                   "2 h later.",
    gain="Un seul envoi, plusieurs réseaux.",
    gain_en="One upload, several networks.",
    definition={
        "trigger": {"key": "content.target.published", "version": 1, "params": {"accounts": b.to_fill()}},
        "conditions": [
            {"key": "content.post.on_platform", "version": 1, "params": {
                "platform": b.to_fill(), "present": False}},
        ],
        "steps": [{"key": "content.post.add_platforms", "version": 1, "params": {
            "accounts": b.to_fill(), "when": "delay", "delay_minutes": 120}}],
    },
)

b.template(
    "content.retry_then_notify", provider="content", jobs=("video_creator", "agency"),
    title="Relancer puis prévenir", title_en="Retry, then notify",
    description="Quand une publication échoue, la relancer, attendre 30 min, puis me prévenir si elle est encore en "
                "échec.",
    description_en="When a post fails, retry it, wait 30 min, then notify me if it is still failing.",
    gain="Les échecs passagers se règlent seuls, les vrais arrivent sur le téléphone.",
    gain_en="Passing failures fix themselves, real ones reach your phone.",
    definition={
        "trigger": {"key": "content.target.failed", "version": 1, "params": {}},
        "steps": [
            {"key": "content.target.retry", "version": 1, "params": {}},
            {"key": "chain.flow.wait", "version": 1, "params": {"minutes": 30}},
            {"key": "chain.flow.if", "version": 1, "params": {
                "value": "{{trigger.target.status}}", "op": "=", "than": "failed"},
             "then": [{"key": "chain.notify.me", "version": 1, "params": {
                 "text": "« {{trigger.post.title}} » est toujours en échec sur {{trigger.target.platform}}."}}]},
        ],
    },
)

b.template(
    "content.views_alert", provider="content", jobs=("video_creator",),
    title="Vidéo qui décolle", title_en="Video taking off",
    description="Quand une vidéo atteint un palier de vues dans ses 24 premières heures, me prévenir et l'ajouter "
                "à d'autres comptes au prochain créneau libre.",
    description_en="When a video reaches a view milestone within its first 24 hours, notify me and add it to other "
                   "accounts at the next free slot.",
    gain="Pousser ce qui marche pendant que ça marche.",
    gain_en="Push what works while it works.",
    definition={
        "trigger": {"key": "content.video.threshold", "version": 1, "params": {
            "metric": "views", "value": b.to_fill(), "hours": 24}},
        "steps": [
            {"key": "chain.notify.me", "version": 1, "params": {
                "text": "« {{trigger.video.title}} » a {{trigger.video.views}} vues dans ses 24 premières "
                        "heures."}},
            {"key": "content.post.add_platforms", "version": 1, "params": {
                "accounts": b.to_fill(), "when": "next_slot"}},
        ],
    },
)

b.template(
    "content.low_alert", provider="content", jobs=("social_media_manager",),
    title="Vidéo en dessous", title_en="Video underperforming",
    description="Quand une vidéo a 24 h et moins de vues que le seuil choisi, me prévenir.",
    description_en="When a video is 24 h old with fewer views than the chosen threshold, notify me.",
    gain="On rattrape une publication mal placée.",
    gain_en="Catch a badly timed post in time.",
    definition={
        "trigger": {"key": "content.video.age", "version": 1, "params": {"hours": 24}},
        "conditions": [
            {"key": "chain.value.compare", "version": 1, "params": {
                "value": "{{trigger.video.views}}", "op": "<", "than": b.to_fill()}},
        ],
        "steps": [{"key": "chain.notify.me", "version": 1, "params": {
            "text": "« {{trigger.video.title}} » n'a que {{trigger.video.views}} vues après 24 h."}}],
    },
)

b.template(
    "content.library_autopost", provider="content", jobs=("video_creator", "social_media_manager"),
    title="Nouvelle vidéo dans un dossier Drive → brouillon", title_en="New video in a Drive folder → draft",
    description="Quand une vidéo arrive dans le dossier Drive choisi, préparer sa publication sur le compte choisi, "
                "en brouillon à valider au prochain créneau libre.",
    description_en="When a video arrives in the chosen Drive folder, prepare its post on the chosen account, as a "
                   "draft to approve at the next free slot.",
    gain="Déposer la vidéo dans le Drive suffit : il ne reste qu'à valider.",
    gain_en="Dropping the video in the Drive is enough: all that's left is to approve it.",
    definition={
        "trigger": {"key": "library.asset.added", "version": 1, "params": {"source": b.to_fill()}},
        "steps": [{"key": "content.post.publish", "version": 1, "params": {
            "platform": b.to_fill(), "kind": "video", "account": b.to_fill(), "source": "asset",
            "asset": "{{trigger.asset.id}}", "title": b.to_fill(), "when": "draft", "tiktok_mode": "draft"}}],
    },
)

b.template(
    "content.call_comment", provider="content", jobs=("community_manager", "social_media_manager"),
    title="Commentaire d'appel", title_en="Call-to-action comment",
    description="Quand un Reel ou une publication Instagram (hors story) d'un des comptes choisis est en ligne, "
                "poster dessous le commentaire choisi.",
    description_en="When an Instagram Reel or post (not a story) from one of the chosen accounts goes live, post "
                   "the chosen comment under it.",
    gain="Chaque Reel ou publication Instagram des comptes choisis porte votre appel à l'action dès sa sortie.",
    gain_en=("Every Instagram Reel or post from the chosen accounts carries your call to action as soon as it goes "
             "live."),
    definition={
        "trigger": {"key": "content.target.published", "version": 1, "params": {
            "platforms": ["instagram"], "accounts": b.to_fill()}},
        "steps": [{"key": "community.media.comment", "version": 1, "params": {"text": b.to_fill(), "pin": False}}],
    },
)
