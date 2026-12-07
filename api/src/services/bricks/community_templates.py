"""Modèles d'automatisation de Community : question sans réponse, réponse à un mot-clé, spam masqué, réponse automatique
aux messages privés. Les textes sont en français : la personne les modifie dans l'éditeur.

La réponse à un mot-clé ne s'active qu'une fois ses mots et son texte choisis, la réponse aux messages privés qu'une
fois son texte choisi : aucune réponse proposée ne peut savoir ce que le compte promet à ceux qui lui écrivent."""
from __future__ import annotations

from src.services import cm_bricks as b

b.template(
    "community.unanswered_question", provider="community", jobs=("community_manager",),
    title="Question sans réponse", title_en="Unanswered question",
    description="Quand un commentaire étiqueté question attend une réponse depuis 2 h, me prévenir.",
    description_en="When a comment labelled as a question has been waiting 2 h for a reply, notify me.",
    gain="Aucune question ne reste sans réponse.",
    gain_en="No question goes unanswered.",
    definition={
        "trigger": {"key": "community.comment.unanswered", "version": 1, "params": {"hours": 2}},
        "conditions": [
            {"key": "community.comment.has_flag", "version": 1, "params": {"flags": ["question"]}},
        ],
        "steps": [{"key": "chain.notify.me", "version": 1, "params": {
            "text": "Question de {{trigger.comment.author}} sans réponse depuis {{trigger.comment.waiting_hours}} h "
                    ": « {{trigger.comment.text}} »"}}],
    },
)

b.template(
    "community.keyword_reply", provider="community", jobs=("community_manager",),
    title="Réponse à un mot-clé", title_en="Keyword reply",
    description="Quand un nouveau commentaire contient l'un des mots choisis, y répondre avec le texte choisi.",
    description_en="When a new comment contains one of the chosen words, reply to it with the chosen text.",
    gain="Les questions qui reviennent reçoivent votre réponse tout de suite.",
    gain_en="Recurring questions get your answer right away.",
    definition={
        "trigger": {"key": "community.comment.received", "version": 1, "params": {}},
        "conditions": [
            {"key": "community.comment.contains", "version": 1, "params": {"words": b.to_fill(), "match": "word"}},
        ],
        "steps": [{"key": "community.comment.reply", "version": 1, "params": {"text": b.to_fill()}}],
    },
)

b.template(
    "community.spam_hide", provider="community", jobs=("community_manager",),
    title="Masquer le spam", title_en="Hide spam",
    description="Quand un commentaire est étiqueté spam, par vous ou par l'IA, le masquer et me prévenir.",
    description_en="When a comment is labelled as spam, by you or by the AI, hide it and notify me.",
    gain="Le spam disparaît sans que vous le surveilliez.",
    gain_en="Spam disappears without you watching for it.",
    definition={
        "trigger": {"key": "community.comment.flagged", "version": 1, "params": {"flags": ["spam"]}},
        "steps": [
            {"key": "community.comment.hide", "version": 1, "params": {}},
            # Le masquage peut être mis en file pour la routine (Instagram) : « demandé » reste vrai dans les deux cas.
            {"key": "chain.notify.me", "version": 1, "params": {
                "text": "Commentaire de {{trigger.comment.author}} étiqueté spam : masquage demandé. "
                        "« {{trigger.comment.text}} » "
                        "Réaffichez-le depuis la boîte de réception si c'est une erreur."}},
        ],
    },
)

b.template(
    "community.dm_autoreply", provider="community", jobs=("community_manager",),
    title="Réponse automatique aux messages privés", title_en="Automatic reply to direct messages",
    description="Quand un message privé arrive, répondre avec le texte choisi, une fois par personne et par 24 h.",
    description_en="When a direct message arrives, reply with the chosen text, once per person every 24 h.",
    gain="Les personnes qui vous écrivent savent que leur message est bien arrivé.",
    gain_en="People who write to you know their message got through.",
    definition={
        "trigger": {"key": "community.dm.received", "version": 1, "params": {}},
        "steps": [{"key": "community.dm.send", "version": 1, "params": {"text": b.to_fill()}}],
    },
)
