"""Transcription Whisper (faster-whisper sur le processeur), mot à mot.

Sortie (transcript.json) :
  {"language": "fr", "duration": 812.4, "model": "base",
   "segments": [{"s": 0.0, "e": 4.2, "t": "Bonjour à tous"}, …],
   "words": [{"w": "Bonjour", "s": 0.0, "e": 0.4, "p": 0.98, "seg": 0}, …]}
L'audio est décodé par ffmpeg (16 kHz mono) puis passé en tableau : pas de dépendance à PyAV pour la lecture.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Callable, Optional

from . import config


def pcm16k(video: Path):
    import numpy as np
    out = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.float32)


def clean_words(words: list[dict]) -> list[dict]:
    """Mots exploitables : sans vide, durées positives, et un mot qui « dure » plus de 2,5 s (Whisper le colle
    souvent au début d'un silence ou d'une musique) ramené à ses dernières 0,6 s."""
    out = []
    for w in words:
        text = (w.get("w") or "").strip()
        if not text:
            continue
        s, e = float(w["s"]), float(w["e"])
        if e <= s:
            e = s + 0.08
        if e - s > 2.5:
            s = e - 0.6
        if out and s < out[-1]["e"] - 0.01:
            s = max(s, out[-1]["s"] + 0.02)
            e = max(e, s + 0.05)
        out.append({**w, "w": text, "s": round(s, 3), "e": round(e, 3)})
    return out


def transcribe(video: Path, model_name: str = "base", language: str = "auto",
               progress: Optional[Callable[[float, str], None]] = None) -> dict:
    from faster_whisper import WhisperModel
    progress = progress or (lambda *_: None)
    progress(0.01, "Lecture de l'audio")
    audio = pcm16k(video)
    duration = len(audio) / 16000.0
    progress(0.03, f"Chargement du modèle Whisper « {model_name} »")
    threads = max(1, (os.cpu_count() or 2) - 1)
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=threads,
                         download_root=str(config.MODELS))
    segs, info = model.transcribe(
        audio, language=None if language in ("", "auto") else language, word_timestamps=True,
        vad_filter=True, beam_size=1, condition_on_previous_text=False)
    segments, words = [], []
    for seg in segs:
        i = len(segments)
        segments.append({"s": round(seg.start, 3), "e": round(seg.end, 3), "t": seg.text.strip()})
        for w in seg.words or []:
            words.append({"w": w.word, "s": float(w.start), "e": float(w.end), "p": round(float(w.probability), 3), "seg": i})
        if duration:
            progress(min(0.05 + 0.94 * seg.end / duration, 0.99), f"{int(seg.end // 60)}:{int(seg.end % 60):02d} / "
                                                                    f"{int(duration // 60)}:{int(duration % 60):02d}")
    return {"language": info.language, "duration": round(duration, 2), "model": model_name,
            "segments": segments, "words": clean_words(words)}


def words_between(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["e"] > start + 0.02 and w["s"] < end - 0.02]
