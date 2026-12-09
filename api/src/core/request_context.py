"""Contexte d'une requête pontée par le MCP utilisateur de cm (services/cm_user_mcp_bridge.py), sans dépendance pour
être lu partout, y compris par les aides communes à chapote.fr (services/background.py).

- `PRINCIPAL` : id de la personne au nom de qui une route est appelée par le pont, sinon None ;
- `CHANNEL` : canal des fonctionnalités de cm lu par services/cm_features.has, « mcp » pendant un appel ponté.
"""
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
