from contextvars import ContextVar
from typing import Final, Optional

APP_CHANNEL: Final = "app"
MCP_CHANNEL: Final = "mcp"

PRINCIPAL: ContextVar[Optional[int]] = ContextVar("cm_user_mcp_principal", default=None)
CHANNEL: ContextVar[str] = ContextVar("cm_features_channel", default=APP_CHANNEL)


def clear() -> None:
    """Aucune personne pontée, canal app : à lancer dans un contexte copié."""
    PRINCIPAL.set(None)
    CHANNEL.set(APP_CHANNEL)
