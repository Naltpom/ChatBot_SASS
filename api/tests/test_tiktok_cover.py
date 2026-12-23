import shutil
import subprocess
from fractions import Fraction

import pytest

from src.cm.platforms import tiktok_cover

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")


def _video(path, size="64x112", rate=10, seconds=2, audio=True):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=blue:size={size}:rate={rate}", "-t", str(seconds)]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=duration={seconds}", "-c:a", "aac"]
    subprocess.run([*cmd, "-pix_fmt", "yuv420p", "-c:v", "libx264", "-shortest", str(path)], check=True)


def _rotated(src, dest):
    """Copie de `src` marquée « tournée de 90° » (vidéo de téléphone) ; False si ce ffmpeg ne sait pas le faire."""
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(src), "-c", "copy",
                           str(dest)], capture_output=True)
    return done.returncode == 0


def _image(path, size="200x100", color="red"):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={color}:size={size}", "-frames:v", "1",
                    str(path)], check=True)


def _frames(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
                          "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True).stdout
    return [float(line.split(",")[0]) for line in out.split()]


def _pixel_of_last_frame(path, n):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=gte(n\\,{n - 1})", "-fps_mode",
                          "passthrough", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    return tuple(raw[len(raw) // 2 // 3 * 3:][:3])


def _size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(path)], check=True, capture_output=True, text=True).stdout
    return tuple(int(x) for x in out.strip().split(","))


@needs_ffmpeg
@pytest.mark.asyncio
async def test_image_held_at_the_end_and_the_middle_of_its_passage_is_returned(tmp_path):
    src, img, out = tmp_path / "v.mp4", tmp_path / "c.png", tmp_path / "o.mp4"
    _video(src)
    _image(img)
    ms = await tiktok_cover.append_cover(str(src), str(img), str(out))
    frames = _frames(out)
    held = tiktok_cover.hold_frames(Fraction(10))
    assert held == 20
    assert len(frames) == len(_frames(src)) + held
    assert frames[-held] == pytest.approx(2.0, abs=0.001)
    assert ms == 3000
    # Aperçu animé de TikTok (environ une seconde autour de l'instant) : que l'image.
    assert all(2.0 <= t < 4.0 for t in frames if abs(t * 1000 - ms) <= 900)
    assert _size(out) == (64, 112)
    r, g, b = _pixel_of_last_frame(out, len(frames))
    assert r > 200 and g < 60 and b < 60
    r, g, b = _pixel_of_last_frame(out, len(frames) - held)
    assert b > 200 and r < 60


@needs_ffmpeg
@pytest.mark.asyncio
async def test_video_without_sound_and_rotated(tmp_path):
    plain, src, img, out = tmp_path / "p.mp4", tmp_path / "v.mp4", tmp_path / "c.png", tmp_path / "o.mp4"
    _video(plain, size="112x64", audio=False)
    if not _rotated(plain, src):
        pytest.skip("ffmpeg sans -display_rotation")
    _image(img)
    await tiktok_cover.append_cover(str(src), str(img), str(out))
    assert _size(out) == (64, 112)


@needs_ffmpeg
@pytest.mark.asyncio
async def test_unreadable_video_leaves_no_file(tmp_path):
    src, img, out = tmp_path / "v.mp4", tmp_path / "c.png", tmp_path / "o.mp4"
    src.write_bytes(b"pas une video")
    _image(img)
    with pytest.raises(tiktok_cover.CoverMergeError):
        await tiktok_cover.append_cover(str(src), str(img), str(out))
    assert not out.exists()


def test_frame_rate_read_from_the_stream():
    assert tiktok_cover._fps({"avg_frame_rate": "30000/1001"}) == Fraction(30000, 1001)
    assert tiktok_cover._fps({"avg_frame_rate": "0/0", "r_frame_rate": "25/1"}) == 25
    assert tiktok_cover._fps({"avg_frame_rate": "90000/1"}) == tiktok_cover.DEFAULT_FPS


def test_merge_keeps_silence_only_when_the_video_has_sound():
    p = tiktok_cover._Probe(720, 1280, Fraction(30), has_audio=False)
    args = tiktok_cover.merge_args("v.mp4", "c.jpg", "o.mp4", p)
    assert "[a]" not in " ".join(args)
    args = tiktok_cover.merge_args("v.mp4", "c.jpg", "o.mp4", tiktok_cover._Probe(720, 1280, Fraction(30), True))
    assert any("apad=pad_dur=2.000000" in a for a in args)


def test_resolution_capped_at_1080p():
    assert tiktok_cover._fit(2160, 3840) == (1080, 1920)
    assert tiktok_cover._fit(1080, 1920) == (1080, 1920)
    assert tiktok_cover._fit(721, 1281) == (720, 1280)


@needs_ffmpeg
@pytest.mark.asyncio
async def test_hdr_video_comes_out_in_sdr_bt709(tmp_path):
    src, img, out = tmp_path / "v.mp4", tmp_path / "c.png", tmp_path / "o.mp4"
    made = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=blue:size=64x112:rate=10", "-t", "1",
                           "-pix_fmt", "yuv420p10le", "-c:v", "libx265", "-x265-params", "log-level=error",
                           "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc",
                           str(src)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("ffmpeg sans libx265")
    _image(img)
    await tiktok_cover.append_cover(str(src), str(img), str(out))
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=pix_fmt,color_transfer,color_primaries", "-of", "csv=p=0", str(out)],
                           check=True, capture_output=True, text=True).stdout.strip()
    assert probe == "yuv420p,bt709,bt709"
