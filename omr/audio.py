"""Transcription d'un enregistrement : basic-pitch (Spotify, Apache-2.0, modèle ONNX sur CPU) donne les notes en
secondes, librosa le tempo et les temps ; les notes sont ramenées en noires sur cette grille."""
import math

import librosa
from basic_pitch import ICASSP_2022_MODEL_PATH
from basic_pitch.inference import predict

SAMPLE_RATE = 22050
MIN_NOTE_MS = 90


def _bpm(tempo: float) -> float:
    """Tempo ramené entre 60 et 180, où le suivi de temps hésite souvent du simple au double."""
    tempo = tempo or 100.0
    while tempo < 60:
        tempo *= 2
    while tempo > 180:
        tempo /= 2
    return tempo


def transcription(wav_path: str) -> dict:
    """Fichier audio -> `{beats, beat_type, tempo, parts}` comme une lecture de partition, en une seule partie."""
    _, _, events = predict(wav_path, ICASSP_2022_MODEL_PATH, onset_threshold=0.5, frame_threshold=0.3,
                           minimum_note_length=MIN_NOTE_MS, multiple_pitch_bends=False, melodia_trick=True)
    if not events:
        return {"beats": 4, "beat_type": 4, "tempo": None, "parts": []}
    y, sr = librosa.load(wav_path, sr=SAMPLE_RATE, mono=True)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    bpm = _bpm(float(tempo[0] if hasattr(tempo, "__len__") else tempo))
    beat = 60.0 / bpm
    first = min(e[0] for e in events)
    origin = float(beats[0]) if len(beats) else first
    if first < origin:
        origin -= math.ceil((origin - first) / beat) * beat
    notes = sorted([round(float(start - origin) / beat, 3), round(float(end - start) / beat, 3), int(pitch)]
                   for start, end, pitch, *_ in events)
    return {"beats": 4, "beat_type": 4, "tempo": round(bpm), "parts": [notes]}
