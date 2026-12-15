"""Passage d'une conversation du widget à un conseiller (live chat) : transition, messages et notifications."""
import asyncio
import logging
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time import utcnow
from src.models.bot import Bot
from src.models.conversation import Conversation, Message
from src.services.email_service import (
    SUPPORT_EMAIL,
    build_handoff_email,
    lead_notification_recipients,
    send_email,
)
from src.services.safe_fetch import FetchError, safe_post_json


logger = logging.getLogger(__name__)


# --- Live chat (handoff conseiller) ---
# Messages serveur (role=assistant, source=system) : exclus de l'historique IA
# et des stats par convention de source (source != ai/tree).
HANDOFF_WAIT_MESSAGE = (
    "Votre demande a été transmise. Un conseiller va vous répondre ici dès que possible."
)


HANDOFF_TIMEOUT_MESSAGE = (
    "Aucun conseiller n'est disponible pour le moment, veuillez nous excuser. "
    "Je reste à votre disposition pour continuer."
)


HANDOFF_CLOSED_MESSAGE = (
    "Le conseiller a clôturé la conversation. "
    "Je reste disponible si vous avez d'autres questions."
)


# human_requested sans prise en charge staff au-dela de ce delai -> retour ai
# (evalue paresseusement au prochain /poll ou /message, jamais de cron)
HANDOFF_TIMEOUT_MINUTES = 15


async def _post_handoff_webhook(url: str, payload: dict) -> None:
    """Webhook de notification (tache de fond) : echec logge, jamais bloquant.
    On ne logge JAMAIS l'URL complete (un webhook entrant Slack/Teams embarque
    son token secret dans le chemin) : hostname seul, comme action_executor."""
    try:
        await safe_post_json(url, payload)
    except FetchError as exc:
        logger.warning("Webhook handoff en échec (%s) : %s", urlparse(url).hostname, exc)


async def trigger_handoff(bot: Bot, conversation: Conversation, db: AsyncSession) -> Optional[int]:
    now = utcnow()
    result = await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation.id,
               Conversation.status.notin_(("human_requested", "human")))
        .values(status="human_requested", human_requested_at=now,
                closed_at=None,  # re-demande apres cloture autorisee
                last_activity_at=now)
    )
    if result.rowcount != 1:
        await db.rollback()
        await db.refresh(conversation)
        return None
    db.add(Message(conversation_id=conversation.id, bot_id=bot.id,
                   role="user", source="system", content="[handoff]"))
    wait_msg = Message(conversation_id=conversation.id, bot_id=bot.id,
                       role="assistant", source="system", content=HANDOFF_WAIT_MESSAGE)
    db.add(wait_msg)
    await db.commit()
    # expire_on_commit=False : resynchronise l'objet (status relu par /message)
    await db.refresh(conversation)

    # Notifications NON bloquantes : donnees collectees AVANT les create_task
    # (les taches de fond ne touchent jamais la session db). SMTP absent ->
    # fallback log (contrat email_service).
    recipients = await lead_notification_recipients(db, bot)
    subject, mail_body = build_handoff_email(bot, conversation)
    asyncio.create_task(send_email(recipients, subject, mail_body, reply_to=SUPPORT_EMAIL))
    if bot.handoff_webhook_url:
        payload = {"text": (
            f"Un visiteur demande un conseiller sur « {bot.name} » "
            f"(conversation {conversation.id}). "
            f"Page : {conversation.page_url or conversation.domain}"
        )}
        asyncio.create_task(_post_handoff_webhook(bot.handoff_webhook_url, payload))
    return wait_msg.id
