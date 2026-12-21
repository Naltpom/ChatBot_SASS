"""Base de géolocalisation DB-IP IP to City Lite (MMDB, licence CC BY 4.0), téléchargée au build de l'image API.

`python scripts/geoip_download.py <AAAA-MM> <fichier>` : prend dbip-city-lite-<AAAA-MM>.mmdb.gz, sinon celle du mois
précédent (la base du mois paraît en début de mois), la décompresse et l'écrit dans <fichier>. Tout échec (réseau,
fichier absent, archive invalide) laisse l'image sans base et rend le code 0 : l'API relève alors les inscriptions
sans pays ni ville (services/geoip.py)."""
import gzip
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

URL = "https://download.db-ip.com/free/dbip-city-lite-{month}.mmdb.gz"
TIMEOUT_S = 60
# Le délai de socket ne borne qu'une lecture : un débit au compte-gouttes tiendrait le build des dizaines de minutes.
DEADLINE_S = 300
MAX_BYTES = 512 * 1024 * 1024
# Marqueur des métadonnées en fin de fichier MMDB (spécification MaxMind DB) : distingue la base d'une page d'erreur.
MMDB_MARKER = b"\xab\xcd\xefMaxMind.com"


def previous_month(month: str) -> str:
    year, mon = (int(x) for x in month.split("-"))
    return f"{year - 1}-12" if mon == 1 else f"{year}-{mon - 1:02d}"


def fetch(month: str, target: Path) -> bool:
    request = urllib.request.Request(URL.format(month=month), headers={"User-Agent": "chapote-api-build"})
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".part")
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(request, timeout=TIMEOUT_S) as response, \
                gzip.GzipFile(fileobj=response) as archive:
            size = 0
            deadline = time.monotonic() + DEADLINE_S
            while chunk := archive.read(64 * 1024):
                if time.monotonic() > deadline:
                    raise TimeoutError("téléchargement trop lent")
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("base trop grande")
                out.write(chunk)
        with open(tmp, "rb") as f:
            f.seek(max(0, size - 256 * 1024))
            if MMDB_MARKER not in f.read():
                raise ValueError("fichier MMDB invalide")
        os.replace(tmp, target)
        print(f"geoip : base DB-IP {month} écrite dans {target} ({size} octets)")
        return True
    except Exception as e:  # noqa: BLE001 — le build continue sans base
        print(f"geoip : base DB-IP {month} indisponible ({type(e).__name__})", file=sys.stderr)
        return False
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", argv[1]):
        print("geoip : usage geoip_download.py <AAAA-MM> <fichier> ; image construite sans base", file=sys.stderr)
        return 0
    target = Path(argv[2])
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"geoip : dossier {target.parent} impossible à créer ({type(e).__name__})", file=sys.stderr)
        return 0
    if not (fetch(argv[1], target) or fetch(previous_month(argv[1]), target)):
        print("geoip : image construite sans base, pays et ville non relevés", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
