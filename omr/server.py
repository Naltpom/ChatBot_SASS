"""Lecture de partitions (OMR) et transcription d'enregistrements pour l'app Ghost Hands : photos ou PDF -> notes par
portée ; audio -> notes d'une seule partie.

Service interne, sans accès public : l'API l'appelle depuis le réseau docker. La reconnaissance est faite par homr
(modèles ONNX, CPU), la transcription par basic-pitch (audio.py) ; les fichiers reçus ne sont gardés que le temps de la
lecture.
"""
import asyncio
import subprocess
import tempfile
from pathlib import Path

import music21
from fastapi import FastAPI, File, HTTPException, UploadFile

MAX_FILES = 8
MAX_BYTES = 15 * 1024 * 1024
TIMEOUT_S = 600
MAX_AUDIO_S = 300
EXTENSIONS = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png"}

app = FastAPI()
# Une lecture occupe tous les cœurs : les suivantes attendent leur tour.
_busy = asyncio.Lock()


def reading(xml_path: str) -> dict:
    """MusicXML -> mesure, tempo et notes `[début, durée, note MIDI]` en noires, une liste par portée, de haut en bas."""
    score = music21.converter.parse(xml_path).stripTies()
    ts = next(iter(score.recurse().getElementsByClass(music21.meter.TimeSignature)), None)
    mark = next(iter(score.recurse().getElementsByClass(music21.tempo.MetronomeMark)), None)
    parts = []
    for part in score.parts:
        notes = []
        for n in part.flatten().notes:
            for p in n.pitches:
                notes.append([float(n.offset), float(n.quarterLength), p.midi])
        if notes:
            parts.append(notes)
    return {"beats": ts.numerator if ts else 4, "beat_type": ts.denominator if ts else 4,
            "tempo": round(mark.getQuarterBPM()) if mark and mark.getQuarterBPM() else None, "parts": parts}


def _read(paths: list[str], work: str) -> dict:
    done = subprocess.run(["homr", "--no-title", *paths], cwd=work, capture_output=True, timeout=TIMEOUT_S)
    xml = Path(paths[0]).with_suffix(".musicxml")
    if done.returncode != 0 or not xml.exists():
        raise HTTPException(422, "unreadable")
    return reading(str(xml))


def _transcribe(src: str, work: str) -> dict:
    from audio import transcription  # chargé à la demande : librosa et le modèle ne pèsent pas au repos

    wav = str(Path(work) / "audio.wav")
    done = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", src, "-t", str(MAX_AUDIO_S), "-ac", "1", "-ar", "22050",
                           wav], capture_output=True, timeout=TIMEOUT_S)
    if done.returncode != 0:
        raise HTTPException(422, "unreadable")
    return transcription(wav)


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/read")
async def read(files: list[UploadFile] = File(...)) -> dict:
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(400, "files")
    with tempfile.TemporaryDirectory() as work:
        paths = []
        for i, f in enumerate(files):
            ext = EXTENSIONS.get(f.content_type or "")
            data = await f.read(MAX_BYTES + 1)
            if ext is None or len(data) > MAX_BYTES or (ext == ".pdf" and len(files) > 1):
                raise HTTPException(400, "files")
            path = Path(work) / f"page{i}{ext}"
            path.write_bytes(data)
            paths.append(str(path))
        async with _busy:
            return await asyncio.to_thread(_read, paths, work)


@app.post("/transcribe")
async def transcribe(file: UploadFile = File(...)) -> dict:
    data = await file.read(MAX_BYTES + 1)
    if not (file.content_type or "").startswith("audio/") or not 0 < len(data) <= MAX_BYTES:
        raise HTTPException(400, "files")
    with tempfile.TemporaryDirectory() as work:
        src = Path(work) / "input"
        src.write_bytes(data)
        async with _busy:
            return await asyncio.to_thread(_transcribe, str(src), work)
