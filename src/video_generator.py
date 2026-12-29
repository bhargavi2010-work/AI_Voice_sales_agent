"""Optional downloadable EN / HI 1280x720 MP4 Demo Video Exporter.

Renders sleek Obsidian/Violet/Cyan dark-studio product demo videos with:
- Automatic Devanagari font detection (Nirmala.ttc on Windows, Noto/Lohit on Linux)
- Freshly generated Male / Female studio presenter portraits
- Audio-reactive glowing presenter ring & waveform bars
- Burned-in EN / HI subtitles + single-threaded Render 512MB-safe FFmpeg encoding
"""

from __future__ import annotations

import math
import subprocess
import textwrap
import wave
from pathlib import Path
from typing import Callable

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.config import ASSETS_DIR, VIDEO_DIR, VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, get_logger
from src.providers.tts_providers import EdgeTTSProvider

logger = get_logger("voxdemo.video")

# Dark Showroom Studio Palette
BG_TOP = (7, 11, 20)
BG_BOTTOM = (18, 25, 48)
CARD_BG = (15, 23, 42)
CARD_BORDER = (63, 79, 120)
VIOLET = (139, 92, 246)
CYAN = (34, 211, 238)
EMERALD = (16, 185, 129)
TEXT_LIGHT = (248, 250, 252)
TEXT_MUTED = (148, 163, 184)


def _has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in (text or ""))


def _load_font(size: int, bold: bool = False, hindi: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    hi_candidates = [
        "C:/Windows/Fonts/Nirmala.ttc",
        "C:/Windows/Fonts/Mangal.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
    ]
    en_candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    candidates = hi_candidates + en_candidates if hindi else en_candidates + hi_candidates
    for path in candidates:
        if Path(path).exists():
            try:
                idx = 1 if (path.endswith(".ttc") and bold) else 0
                return ImageFont.truetype(path, size=size, index=idx)
            except Exception:
                try:
                    return ImageFont.truetype(path, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def _make_gradient_bg(w: int, h: int) -> Image.Image:
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        col = np.linspace(BG_TOP[c], BG_BOTTOM[c], h, dtype=np.float32)
        arr[:, :, c] = col[:, None].astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    # Subtle ambient glow orbs matching dark glass UI
    draw.ellipse((-120, -140, 480, 460), fill=(139, 92, 246, 36))
    draw.ellipse((w - 460, h - 380, w + 160, h + 220), fill=(34, 211, 238, 30))
    return img


def _load_presenter_avatar(gender: str, size: int = 230) -> Image.Image:
    filename = "presenter_male.jpg" if gender == "male" else "presenter_female.jpg"
    path = ASSETS_DIR / filename
    if path.exists():
        pic = Image.open(path).convert("RGB")
        # Center crop square
        pw, ph = pic.size
        side = min(pw, ph)
        left = (pw - side) // 2
        top = (ph - side) // 2
        pic = pic.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
    else:
        pic = Image.new("RGB", (size, size), (24, 34, 58))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(pic, (0, 0), mask)
    return out


def _extract_envelope(audio_path: Path, fps: int = VIDEO_FPS) -> tuple[float, np.ndarray]:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    tmp_wav = audio_path.with_suffix(".env.wav")
    try:
        cmd = [
            ffmpeg_exe, "-y", "-i", str(audio_path),
            "-ac", "1", "-ar", "16000", "-f", "wav", str(tmp_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=30)
        if res.returncode == 0 and tmp_wav.exists():
            with wave.open(str(tmp_wav), "rb") as wf:
                sr = wf.getframerate()
                raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            dur = max(0.8, len(raw) / max(1, sr))
            n_frames = max(1, int(math.ceil(dur * fps)))
            chunk = max(1, len(raw) // n_frames)
            amps = np.zeros(n_frames, dtype=np.float32)
            for i in range(n_frames):
                seg = raw[i * chunk : min(len(raw), (i + 1) * chunk)]
                if len(seg):
                    amps[i] = float(np.sqrt(np.mean(seg * seg)))
            peak = float(np.max(amps)) if len(amps) else 1.0
            if peak > 1e-4:
                amps = np.clip(amps / peak, 0.0, 1.0)
            return dur, amps
    except Exception as exc:
        logger.warning("Envelope extraction fallback: %s", exc)
    finally:
        tmp_wav.unlink(missing_ok=True)
    dur = 3.0
    return dur, np.full(int(dur * fps), 0.35, dtype=np.float32)


def _concat_audio_files(audio_paths: list[Path], out_wav: Path) -> None:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    list_file = out_wav.with_suffix(".list.txt")
    # Convert each to uniform wav first for rock-solid concat
    wav_parts: list[Path] = []
    for idx, ap in enumerate(audio_paths):
        part = out_wav.parent / f"{out_wav.stem}_p{idx}.wav"
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(ap), "-ac", "1", "-ar", "24000", "-f", "wav", str(part)],
            capture_output=True,
            timeout=30,
        )
        if part.exists():
            wav_parts.append(part)
    list_file.write_text("\n".join(f"file '{p.as_posix()}'" for p in wav_parts), encoding="utf-8")
    subprocess.run(
        [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_wav)],
        capture_output=True,
        timeout=45,
    )
    list_file.unlink(missing_ok=True)
    for p in wav_parts:
        p.unlink(missing_ok=True)


def render_demo_video(
    product_name: str,
    scenes: list[dict],
    output_filename: str,
    language: str = "en",
    presenter_gender: str = "female",
    voice_override: str | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> Path:
    """Render an EN/HI 1280x720 H.264/AAC MP4 product demo video cleanly within low RAM."""
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    out_mp4 = VIDEO_DIR / output_filename
    tts = EdgeTTSProvider()
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    bg_base = _make_gradient_bg(VIDEO_WIDTH, VIDEO_HEIGHT)
    avatar = _load_presenter_avatar(presenter_gender, size=228)

    temp_dir = VIDEO_DIR / f".tmp_{Path(output_filename).stem}"
    temp_dir.mkdir(parents=True, exist_ok=True)

    audio_parts: list[Path] = []
    scene_meta: list[tuple[dict, float, np.ndarray]] = []
    total_scenes = max(1, len(scenes))

    try:
        for idx, sc in enumerate(scenes, start=1):
            if progress_cb:
                progress_cb(10 + int(30 * (idx - 1) / total_scenes), f"Synthesizing voice ({idx}/{total_scenes})...")
            script = sc.get("narration_hi") if language == "hi" else sc.get("narration_en")
            script = (script or sc.get("narration_en") or sc.get("title_en") or "").strip()
            tts_res = tts.synthesize(
                text=script,
                output_path=temp_dir / f"s{idx}",
                language=language,
                gender=presenter_gender,
                voice_override=voice_override,
            )
            if tts_res.audio_path is None:
                raise RuntimeError("Server TTS audio unavailable for video export (check network connectivity to edge-tts).")
            dur, env = _extract_envelope(tts_res.audio_path, fps=VIDEO_FPS)
            audio_parts.append(tts_res.audio_path)
            scene_meta.append((sc, dur, env))

        merged_wav = temp_dir / "merged.wav"
        _concat_audio_files(audio_parts, merged_wav)

        # Stream raw RGB24 frames directly to single-threaded FFmpeg (low RAM for Render 512MB)
        cmd = [
            ffmpeg_exe, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{VIDEO_WIDTH}x{VIDEO_HEIGHT}",
            "-pix_fmt", "rgb24",
            "-r", str(VIDEO_FPS),
            "-i", "-",
            "-i", str(merged_wav),
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
            "-threads", "1", "-crf", "26", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_mp4),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None

        for s_idx, (sc, dur, env) in enumerate(scene_meta, start=1):
            if progress_cb:
                progress_cb(42 + int(50 * (s_idx - 1) / total_scenes), f"Rendering stage {s_idx}/{total_scenes}...")
            is_hi = language == "hi"
            title = str(sc.get("title_hi") if is_hi else sc.get("title_en") or "Feature")
            badge = str(sc.get("badge") or f"STAGE {s_idx}").upper()
            metric = str(sc.get("metric") or "")
            bullets = list(sc.get("highlights_hi") if is_hi else sc.get("highlights_en") or [])[:3]
            caption_text = str(sc.get("narration_hi") if is_hi else sc.get("narration_en") or "").strip()

            f_brand = _load_font(20, bold=True)
            f_badge = _load_font(16, bold=True, hindi=_has_devanagari(badge))
            f_title = _load_font(40, bold=True, hindi=_has_devanagari(title))
            f_bullet = _load_font(22, bold=False, hindi=any(_has_devanagari(b) for b in bullets))
            f_metric = _load_font(28, bold=True, hindi=_has_devanagari(metric))
            f_cap = _load_font(20, bold=False, hindi=_has_devanagari(caption_text))

            # Pre-render static scene slide canvas once per scene for fast rendering
            static = bg_base.copy()
            d = ImageDraw.Draw(static, "RGBA")
            # Header bar
            d.text((64, 38), f"VoxDemo AI  •  {product_name}", font=f_brand, fill=TEXT_MUTED)
            d.rounded_rectangle((VIDEO_WIDTH - 210, 34, VIDEO_WIDTH - 64, 70), radius=18, fill=(34, 211, 238, 28), outline=CYAN)
            d.text((VIDEO_WIDTH - 190, 42), f"STAGE {s_idx}/{total_scenes}", font=_load_font(15, bold=True), fill=CYAN)

            # Main glass card (left)
            d.rounded_rectangle((64, 108, 828, 540), radius=24, fill=(*CARD_BG, 225), outline=(*CARD_BORDER, 180), width=2)
            # Badge pill
            d.rounded_rectangle((98, 142, 98 + max(130, len(badge) * 12 + 32), 178), radius=18, fill=(139, 92, 246, 48), outline=VIOLET)
            d.text((116, 149), badge, font=f_badge, fill=(216, 180, 254))

            # Wrapped title
            t_lines = textwrap.wrap(title, width=26)[:2]
            ty = 204
            for ln in t_lines:
                d.text((98, ty), ln, font=f_title, fill=TEXT_LIGHT)
                ty += 52

            # Bullets
            by = ty + 24
            for b in bullets:
                d.ellipse((100, by + 9, 112, by + 21), fill=CYAN)
                for bl in textwrap.wrap(str(b), width=42)[:2]:
                    d.text((126, by), bl, font=f_bullet, fill=(226, 232, 240))
                    by += 32
                by += 14

            # Highlight metric badge
            if metric:
                d.rounded_rectangle((98, 462, 430, 514), radius=14, fill=(16, 185, 129, 32), outline=EMERALD)
                d.text((120, 471), metric, font=f_metric, fill=(110, 231, 183))

            # Right presenter card shell
            d.rounded_rectangle((864, 108, 1216, 540), radius=24, fill=(*CARD_BG, 225), outline=(*CARD_BORDER, 180), width=2)
            p_label = "AI Presenter" if not is_hi else "AI प्रेज़ेंटर"
            d.text((982, 430), p_label, font=_load_font(19, bold=True, hindi=is_hi), fill=TEXT_LIGHT)

            # Bottom caption bar shell
            d.rounded_rectangle((64, 572, 1216, 672), radius=18, fill=(10, 15, 28, 235), outline=(*CARD_BORDER, 150))
            cap_lines = textwrap.wrap(caption_text, width=78 if not is_hi else 68)[:2]
            cy = 592
            for cl in cap_lines:
                d.text((92, cy), cl, font=f_cap, fill=TEXT_LIGHT)
                cy += 30

            # Write animated frames
            n_frames = len(env)
            for fi in range(n_frames):
                amp = float(env[fi])
                frame = static.copy()
                fd = ImageDraw.Draw(frame, "RGBA")
                cx, cy_av = 1040, 270
                ring_r = 122 + int(amp * 16)
                glow_alpha = 60 + int(amp * 130)
                fd.ellipse((cx - ring_r, cy_av - ring_r, cx + ring_r, cy_av + ring_r), outline=(34, 211, 238, glow_alpha), width=4)
                fd.ellipse((cx - 118, cy_av - 118, cx + 118, cy_av + 118), outline=(139, 92, 246, 175), width=3)
                frame.paste(avatar, (cx - 114, cy_av - 114), avatar)

                # Voice waveform bars
                bars = 15
                bx0 = 928
                for bi in range(bars):
                    wave_mod = 0.45 + 0.55 * abs(math.sin(fi * 0.28 + bi * 0.55))
                    bh = int(6 + amp * 34 * wave_mod)
                    bx = bx0 + bi * 15
                    color = CYAN if bi % 2 == 0 else VIOLET
                    fd.rounded_rectangle((bx, 492 - bh // 2, bx + 8, 492 + bh // 2), radius=4, fill=(*color, 220))

                proc.stdin.write(frame.tobytes())

        proc.stdin.close()
        stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        ret = proc.wait(timeout=180)
        if ret != 0 or not out_mp4.exists() or out_mp4.stat().st_size < 1024:
            raise RuntimeError(f"FFmpeg encode failed (code {ret}): {stderr[-300:]}")
        if progress_cb:
            progress_cb(100, "MP4 export ready!")
        return out_mp4
    finally:
        for p in temp_dir.glob("*"):
            p.unlink(missing_ok=True)
        try:
            temp_dir.rmdir()
        except Exception:
            pass
