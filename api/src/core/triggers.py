from typing import Any

# Types de déclencheurs supportés (ordre stable).
_TRIGGER_TYPES: tuple[str, ...] = ("time_on_page", "scroll_depth", "exit_intent", "url_pattern")
# Nombre maximal de déclencheurs par bot.
_MAX_TRIGGERS: int = 5


def _trigger_value_valid(ttype: str, value: Any) -> bool:
    if ttype == "time_on_page":
        return not isinstance(value, bool) and isinstance(value, int) and 1 <= value <= 600
    if ttype == "scroll_depth":
        return not isinstance(value, bool) and isinstance(value, int) and 1 <= value <= 100
    if ttype == "url_pattern":
        return isinstance(value, str) and 1 <= len(value) <= 200
    # exit_intent (et tout type sans value) : pas de borne sur value
    return True
