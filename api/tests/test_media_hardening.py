import shutil
import subprocess

import pytest
from cryptography.fernet import Fernet

from src.core.config import Settings
from src.services.media_cmd import PROTOCOLS, media_cmd


def test_ffmpeg_whitelist_before_each_input():
    cmd = media_cmd("ffmpeg", "-y", "-i", "a.mp4", "-i", "b.mp3", "out.mp4")
    assert cmd == ["ffmpeg", "-y", "-protocol_whitelist", PROTOCOLS, "-i", "a.mp4",
                   "-protocol_whitelist", PROTOCOLS, "-i", "b.mp3", "out.mp4"]


def test_ffprobe_whitelist_first():
    assert media_cmd("ffprobe", "-v", "error", "a.mp4")[:3] == ["ffprobe", "-protocol_whitelist", PROTOCOLS]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
def test_ffmpeg_refuses_concat_protocol(tmp_path):
    src = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-t", "0.2", str(src)], check=True)
    ok = subprocess.run(media_cmd("ffmpeg", "-v", "error", "-i", str(src), "-f", "null", "-"), check=False)
    assert ok.returncode == 0
    trap = subprocess.run(media_cmd("ffmpeg", "-v", "error", "-i", f"concat:{src}|{src}", "-f", "null", "-"),
                          capture_output=True, text=True, check=False)
    assert trap.returncode != 0


def test_production_refuses_short_jwt_secret():
    base = {"ENV": "production", "ENCRYPTION_KEY": Fernet.generate_key().decode(), "EMAILS_ENABLED": False,
            "MOCK_BILLING": False, "STRIPE_SECRET_KEY": None, "STRIPE_WEBHOOK_SECRET": None}
    with pytest.raises(RuntimeError, match="32 caractères"):
        Settings(**base, JWT_SECRET_KEY="court").validate_production()
    Settings(**base, JWT_SECRET_KEY="x" * 32).validate_production()
