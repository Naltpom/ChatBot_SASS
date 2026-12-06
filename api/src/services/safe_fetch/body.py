"""Lecture bornee d'un corps de reponse et decodage texte de son debut."""
import codecs
from typing import Optional

import httpx


async def _read_bounded(resp: httpx.Response, max_bytes: int) -> bytes:
    """Lecture en stream coupee a max_bytes (le corps reel peut etre plus gros :
    on s'arrete des qu'on a assez)."""
    read = 0
    parts: list[bytes] = []
    async for part in resp.aiter_bytes():
        parts.append(part)
        read += len(part)
        if read >= max_bytes:
            break
    return b"".join(parts)[:max_bytes]


def _decoded(data: bytes, charset: Optional[str]) -> str:
    """Texte d'un debut de corps : un caractere coupe a la fin est laisse de cote."""
    try:
        decoder = codecs.getincrementaldecoder(charset or "utf-8")(errors="replace")
    except LookupError:
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    return decoder.decode(data)
