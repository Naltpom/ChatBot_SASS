"""Chemins et limites de Proto Cut (lus dans l'environnement, sans passer par core/config.py : domaine à part)."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("PROTO_CUT_DIR", "/app/proto_cut"))
JOBS = ROOT / "jobs"
UPLOADS = ROOT / "uploads"
MODELS = ROOT / "models"            # modèles Whisper (téléchargés au premier usage)
SETTINGS_FILE = ROOT / "settings.json"
HEAVY_LOCK = ROOT / ".heavy.lock"   # un seul projet lourd à la fois, tous processus confondus

FONTS_DIR = Path(__file__).parent / "fonts"
FONT_NAME = "Montserrat ExtraBold"

# Rendu vertical.
OUT_W, OUT_H = 1080, 1920

# Garde-fous (modifiables dans les réglages de la page, bornés ici).
MAX_SOURCE_MIN_DEFAULT = int(os.environ.get("PROTO_CUT_MAX_MIN", "90"))
MAX_UPLOAD_MB = int(os.environ.get("PROTO_CUT_MAX_UPLOAD_MB", "2048"))
CHUNK_MAX_BYTES = 9 * 1024 * 1024   # morceaux d'import (le nginx de cm limite les corps à 10 Mo)
KEEP_JOBS = int(os.environ.get("PROTO_CUT_KEEP_JOBS", "40"))

MODELS_CLAUDE = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
MODELS_WHISPER = ["base", "small", "medium", "large-v3-turbo"]


def ensure_dirs() -> None:
    for d in (ROOT, JOBS, UPLOADS, MODELS):
        d.mkdir(parents=True, exist_ok=True)
