"""Signature des rappels de vérification côté serveur d'AdMob (ECDSA SHA-256, clés publiées par Google)."""
import base64
import time
from typing import Optional
from urllib.parse import parse_qsl

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_pem_public_key

KEYS_URL = "https://www.gstatic.com/admob/reward/verifier-keys.json"
REFRESH_S = 60

_keys: dict[int, ec.EllipticCurvePublicKey] = {}
_fetched = 0.0


async def _fetch() -> dict[int, ec.EllipticCurvePublicKey]:
    async with httpx.AsyncClient(timeout=10) as client:
        data = (await client.get(KEYS_URL)).raise_for_status().json()
    return {int(k["keyId"]): load_pem_public_key(k["pem"].encode()) for k in data["keys"]}


async def _key(key_id: int) -> Optional[ec.EllipticCurvePublicKey]:
    """Google change de clé de temps en temps : une clé inconnue relit la liste, au plus une fois par minute."""
    global _fetched
    if key_id not in _keys and time.monotonic() - _fetched > REFRESH_S:
        _fetched = time.monotonic()
        _keys.update(await _fetch())
    return _keys.get(key_id)


async def verify(query: str) -> Optional[dict[str, str]]:
    """Paramètres du rappel si Google l'a signé : le message signé est la requête jusqu'à `&signature=`, que suivent
    la signature et `key_id`. Seuls les paramètres signés sont rendus."""
    cut = query.find("&signature=")
    if cut < 0:
        return None
    proof = dict(parse_qsl(query[cut:]))
    try:
        sig = proof["signature"]
        signature = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
        key = await _key(int(proof["key_id"]))
    except (KeyError, ValueError, httpx.HTTPError):
        return None
    if key is None:
        return None
    try:
        key.verify(signature, query[:cut].encode(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        return None
    return dict(parse_qsl(query[:cut], keep_blank_values=True))
