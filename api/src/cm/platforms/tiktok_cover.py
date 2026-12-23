"""Couverture TikTok importée : l'API TikTok ne prend qu'un instant de la vidéo comme couverture, alors l'image est
ajoutée à la toute fin de la vidéo et le milieu de ce passage est donné à TikTok."""
import asyncio
import json
import logging
import os
from dataclasses import dataclass
from fractions import Fraction
from typing import Optional

from src.services import cm_media_store as store
from src.services.media_cmd import media_cmd

logger = logging.getLogger(__name__)

MERGE_TIMEOUT_S = 20 * 60
PROBE_TIMEOUT_S = 60
DEFAULT_FPS = Fraction(30)
MAX_FPS = Fraction(120)
# TikTok affiche au plus en 1080p : au-delà, l'encodage serait plus long et le fichier plus lourd pour rien.
MAX_LONG_SIDE = 1920
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")
# Durée de l'image à la fin : TikTok tire aussi de la vidéo un aperçu animé d'environ une seconde autour de l'instant
# de la couverture ; plus court, cet aperçu montre la fin de la vidéo au lieu de l'image.
COVER_HOLD_S = Fraction(2)


class CoverMergeError(Exception):
    pass


@dataclass(frozen=True)
class _Probe:
    width: int
    height: int
    fps: Fraction
    has_audio: bool
    hdr: bool = False


async def _run(cmd: list[str], timeout: float) -> bytes:
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE)
    except OSError as e:
        raise CoverMergeError(f"{cmd[0]} introuvable") from e
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise CoverMergeError(f"{cmd[0]} trop long")
    if proc.returncode != 0:
        raise CoverMergeError(f"{cmd[0]} en échec : {err.decode(errors='replace')[-300:]}")
    return out


def _fps(stream: dict) -> Fraction:
    for key in ("avg_frame_rate", "r_frame_rate"):
        try:
            v = Fraction(stream.get(key) or "0")
        except (ValueError, ZeroDivisionError):
            continue
        if 0 < v <= MAX_FPS:
            return v
    return DEFAULT_FPS


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            return int(float(side["rotation"]))
    try:
        return int((stream.get("tags") or {}).get("rotate") or 0)
    except ValueError:
        return 0


def _even(n: int) -> int:
    return max(2, n - n % 2)


def _fit(w: int, h: int) -> tuple[int, int]:
    scale = min(1.0, MAX_LONG_SIDE / max(w, h))
    return _even(round(w * scale)), _even(round(h * scale))


async def _probe(video: str) -> _Probe:
    out = await _run(media_cmd("ffprobe", "-v", "error", "-show_streams", "-of", "json", video), PROBE_TIMEOUT_S)
    streams = json.loads(out or b"{}").get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v is None or not v.get("width") or not v.get("height"):
        raise CoverMergeError("vidéo sans image lisible")
    w, h = int(v["width"]), int(v["height"])
    if abs(_rotation(v)) % 180 == 90:
        w, h = h, w
    return _Probe(*_fit(w, h), _fps(v), any(s.get("codec_type") == "audio" for s in streams),
                  v.get("color_transfer") in HDR_TRANSFERS)


def merge_args(video: str, image: str, out: str, p: _Probe) -> list[str]:
    """Vidéo suivie de l'image pendant COVER_HOLD_S : l'image remplit le cadre de la vidéo (recadrée, sans bandes), le
    son se tait. Sortie en SDR bt709, celle d'une image JPEG ou PNG : une vidéo HDR (iPhone) est ramenée en SDR."""
    frames = hold_frames(p.fps)
    size = f"{p.width}:{p.height}"
    sdr = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv," if p.hdr else "")
    graph = (f"[0:v]{sdr}scale={size}:out_color_matrix=bt709,setsar=1,format=yuv420p[v0];"
             f"[1:v]scale={size}:force_original_aspect_ratio=increase:out_color_matrix=bt709:out_range=tv,"
             f"crop={size},setsar=1,format=yuv420p,"
             f"fps={p.fps.numerator}/{p.fps.denominator},trim=end_frame={frames},setpts=PTS-STARTPTS[img];"
             "[v0][img]concat=n=2:v=1:a=0,"
             "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709[v]")
    maps = ["-map", "[v]"]
    if p.has_audio:
        graph += f";[0:a]apad=pad_dur={float(frames / p.fps):.6f}[a]"
        maps += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    return media_cmd("ffmpeg", "-v", "error", "-y", "-i", video, "-loop", "1", "-i", image, "-filter_complex", graph,
                     *maps, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                     "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                     "-movflags", "+faststart", "-f", "mp4", out)


def hold_frames(fps: Fraction) -> int:
    return max(1, round(fps * COVER_HOLD_S))


async def _cover_middle_ms(path: str, hold_s: Fraction) -> int:
    out = await _run(media_cmd("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "packet=pts_time,duration_time", "-of", "csv=p=0", path), PROBE_TIMEOUT_S)
    last: Optional[tuple[float, float]] = None
    for line in out.decode().splitlines():
        parts = line.strip().split(",")
        try:
            pts = float(parts[0])
            dur = float(parts[1]) if len(parts) > 1 and parts[1] not in ("", "N/A") else 0.0
        except (ValueError, IndexError):
            continue
        if last is None or pts > last[0]:
            last = (pts, dur)
    if last is None:
        raise CoverMergeError("vidéo fusionnée illisible")
    return int((last[0] + last[1] - float(hold_s) / 2) * 1000)


async def append_cover(video: str, image: str, out: str) -> int:
    """Écrit dans `out` (MP4) la vidéo suivie de l'image ; rend l'instant (ms) du milieu du passage de l'image.
    `video` : chemin local ou lien présigné ; `image` : chemin local. CoverMergeError si ffmpeg échoue."""
    try:
        p = await _probe(video)
        await _run(merge_args(video, image, out, p), MERGE_TIMEOUT_S)
        if not os.path.exists(out) or os.path.getsize(out) == 0:
            raise CoverMergeError("vidéo fusionnée vide")
        return await _cover_middle_ms(out, hold_frames(p.fps) / p.fps)
    except BaseException:
        try:
            os.unlink(out)
        except OSError:
            pass
        raise


async def render(media_path: str, cover_path: str, out: str) -> int:
    """`append_cover` sur la vidéo et l'image d'une publication cm (fichiers locaux ou objets du magasin)."""
    async with store.local_file(media_path) as video, store.local_file(cover_path) as image:
        return await append_cover(video, image, out)
