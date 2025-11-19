"""
Robust overlay_karaoke renderer for Clip Server.

Goals:
- Prefer a Pillow-based per-frame renderer (no ImageMagick dependency).
- Normalize frames received from MoviePy to HxWx3 uint8 arrays.
- Provide a configurable fallback to MoviePy/TextClip if IMAGEMAGICK is available
  (controlled by FORCE_PILLOW env var or renderer argument).
- Defensive logging and clear errors so the server can fall back or surface useful
  diagnostics.

Public function:
- apply_karaoke_subtitles_with_fallback(media_path, out_path, segments, font_path=None,
    font_size=46, base_color="#222222", highlight_color="#FFDD33", force_pillow=None)

segments: a list of segment dicts with the shape produced by transcribe.run_whisperx_and_write_karaoke_json:
  [{"start": 0.0, "end": 1.5, "text": "hello world", "words":[{"word":"hello","start":...,"end":...}, ...]}, ...]

This file intentionally avoids depending on ImageMagick. If you prefer MoviePy/TextClip
typography and ImageMagick is installed, set FORCE_PILLOW=0 in the environment or
pass force_pillow=False to apply_karaoke_subtitles_with_fallback; otherwise Pillow is used.
"""
from __future__ import annotations

import os
import io
import math
import logging
from typing import List, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("clip_server.overlay_karaoke")
logger.setLevel(logging.INFO)


def _normalize_frame(frame: np.ndarray) -> np.ndarray:
    """
    Ensure frame is an HxWx3 uint8 numpy array suitable for Image.fromarray.

    Accepts:
      - float arrays in 0..1 or 0..255
      - uint8 arrays
      - grayscale arrays HxW
      - contiguous layout ensured
    """
    if frame is None:
        raise ValueError("Frame is None")

    arr = np.asarray(frame)

    # If float, scale appropriately
    if np.issubdtype(arr.dtype, np.floating):
        # assume 0..1 or -1..1 or 0..255; try to normalize robustly
        arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        amin, amax = arr.min(), arr.max()
        if amax <= 1.0:
            arr = (arr * 255.0).clip(0, 255)
        else:
            arr = arr.clip(0, 255)
        arr = arr.astype("uint8")
    elif arr.dtype != np.uint8:
        # convert integers like int16 etc
        arr = np.clip(arr, 0, 255).astype("uint8")

    # If grayscale, expand to 3 channels
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)

    # If has alpha channel, drop it
    if arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr[:, :, :3]

    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError(f"Unexpected frame shape after normalization: {arr.shape}")

    # Ensure contiguous
    if not arr.flags["C_CONTIGUOUS"]:
        arr = np.ascontiguousarray(arr)

    return arr


def _word_at_time(seg_words: List[Dict], t: float) -> Optional[int]:
    """
    Return index of the word active at time t within seg_words, or None.
    seg_words is list of {"word":..., "start":..., "end":...}
    """
    for i, w in enumerate(seg_words):
        try:
            if float(w.get("start", 0.0)) <= t <= float(w.get("end", w.get("start", 0.0))):
                return i
        except Exception:
            continue
    return None


def _get_active_segment_and_word(segments: List[Dict], t: float) -> Tuple[Optional[Dict], Optional[int]]:
    """
    Return (segment, word_index) for time t, or (None, None) if nothing active.
    """
    for seg in segments:
        s = float(seg.get("start", 0.0))
        e = float(seg.get("end", s))
        if s <= t <= e:
            word_idx = _word_at_time(seg.get("words", []), t)
            return seg, word_idx
    return None, None


def _draw_subtitle_on_image(
    img: Image.Image,
    seg: Dict,
    word_idx: Optional[int],
    font: ImageFont.FreeTypeFont,
    base_color: str,
    highlight_color: str,
    margin_bottom: int = 24,
    max_width_ratio: float = 0.9,
) -> Image.Image:
    """
    Draw the subtitle (seg["text"]) centered at the bottom of the image.

    Highlights the active word if word_idx is provided.
    """
    draw = ImageDraw.Draw(img)
    w_img, h_img = img.size

    text = (seg.get("text") or "").strip()
    if not text:
        return img

    # Prepare tokens and positions
    words = [w.get("word") if isinstance(w, dict) else str(w) for w in seg.get("words", [])] if seg.get("words") else text.split()
    # Fallback tokens if words list is empty
    if not words:
        words = text.split()

    # Layout: attempt to render the full text as one line, wrap if necessary
    max_width = int(w_img * max_width_ratio)
    # Simple wrap: split words into lines that fit
    lines: List[List[str]] = []
    current_line: List[str] = []
    for token in words:
        test_line = " ".join(current_line + [token]) if current_line else token
        tw, th = draw.textsize(test_line, font=font)
        if tw <= max_width or not current_line:
            current_line.append(token)
        else:
            lines.append(current_line)
            current_line = [token]
    if current_line:
        lines.append(current_line)

    # Compute vertical position
    line_height = draw.textsize("Ay", font=font)[1]
    total_text_height = line_height * len(lines)
    y = h_img - margin_bottom - total_text_height

    # Draw background translucent box for readability
    padding_x = 12
    padding_y = 6
    # find widest line width
    widest = 0
    for line in lines:
        lw, _ = draw.textsize(" ".join(line), font=font)
        widest = max(widest, lw)
    box_w = widest + padding_x * 2
    box_h = total_text_height + padding_y * 2
    box_x = (w_img - box_w) // 2
    box_y = y - padding_y

    # translucent black box
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rectangle([box_x, box_y, box_x + box_w, box_y + box_h], fill=(0, 0, 0, 160))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    # draw each line; if word_idx falls on a token, highlight that token
    token_counter = 0
    x_start = box_x + padding_x
    yy = y
    for line in lines:
        line_text = " ".join(line)
        # draw tokens left-to-right measuring widths
        x = x_start
        for token in line:
            tw, th = draw.textsize(token, font=font)
            # decide color: highlight if token index == word_idx
            color = highlight_color if token_counter == word_idx else base_color
            draw.text((x, yy), token, font=font, fill=color)
            # advance, add space width
            space_w, _ = draw.textsize(" ", font=font)
            x += tw + space_w
            token_counter += 1
        yy += line_height

    return img.convert("RGB")


def _load_font(font_path: Optional[str], font_size: int):
    """
    Load a truetype font if provided and available; otherwise fall back to PIL default.
    """
    if font_path:
        try:
            return ImageFont.truetype(font_path, font_size)
        except Exception as e:
            logger.warning("Failed to load font %s: %s. Falling back to default font.", font_path, e)
    try:
        return ImageFont.load_default()
    except Exception:
        # As last resort, create basic font using truetype from system if possible
        return ImageFont.load_default()


def apply_karaoke_subtitles_with_fallback(
    media_path: str,
    out_path: str,
    segments: List[Dict],
    font_path: Optional[str] = None,
    font_size: int = 46,
    base_color: str = "#222222",
    highlight_color: str = "#FFDD33",
    force_pillow: Optional[bool] = None,
):
    """
    Render subtitles onto video using Pillow per-frame. If Pillow fails and MoviePy/TextClip
    is explicitly allowed (force_pillow=False), attempt MoviePy fallback.

    Writes the output file at out_path.
    """
    # Determine renderer decision
    env_force = os.environ.get("FORCE_PILLOW", None)
    if force_pillow is None and env_force is not None:
        # interpret env var (truthy values)
        force_pillow = env_force.lower() in ("1", "true", "yes", "y")
    if force_pillow is None:
        force_pillow = True  # prefer pillow by default

    logger.info("Rendering subtitles for %s -> %s (force_pillow=%s)", media_path, out_path, force_pillow)

    # Load font
    font = _load_font(font_path, font_size)

    # Try Pillow per-frame renderer
    try:
        from moviepy.editor import VideoFileClip  # lazy import
    except Exception as e:
        raise RuntimeError(f"moviepy is required for overlay but is not installed: {e}") from e

    try:
        clip = VideoFileClip(media_path)
    except Exception as e:
        logger.exception("Failed to open media with MoviePy")
        raise

    def fl(get_frame, t):
        """
        MoviePy fl callback: get_frame(t) -> frame array; return new frame array
        """
        try:
            frame = get_frame(t)
            arr = _normalize_frame(frame)
            # PIL expects RGB image
            pil = Image.fromarray(arr, "RGB")
            # Determine active segment and word for this time t
            seg, word_idx = _get_active_segment_and_word(segments, t)
            if seg is None:
                return np.asarray(pil)
            pil2 = _draw_subtitle_on_image(pil, seg, word_idx, font, base_color, highlight_color)
            out_arr = np.asarray(pil2)
            return out_arr
        except Exception as e:
            logger.exception("Pillow render failure at t=%s: %s", t, e)
            raise

    try:
        new_clip = clip.fl(fl, apply_to=["video"])
        # Ensure directory exists
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        # write file
        new_clip.write_videofile(
            out_path,
            codec="libx264",
            audio_codec="aac",
            temp_audiofile=os.path.splitext(out_path)[0] + "_audio.mp4",
            remove_temp=True,
            logger=None,
        )
        logger.info("Successfully wrote overlay output to %s using Pillow renderer", out_path)
        clip.close()
        new_clip.close()
        return out_path
    except Exception as pillow_exc:
        logger.warning("Pillow renderer failed: %s", pillow_exc)
        clip.close()
        # If user forced Pillow, don't fallback to MoviePy/TextClip
        if force_pillow:
            raise RuntimeError(f"Pillow renderer failed and force_pillow=True: {pillow_exc}") from pillow_exc

    # MoviePy/TextClip fallback (requires ImageMagick on Windows)
    try:
        from moviepy.editor import VideoFileClip, TextClip, CompositeVideoClip

        # test whether ImageMagick is available if needed by TextClip
        # MoviePy uses IMAGEMAGICK_BINARY env var or system path; we try to create a TextClip
        try:
            txt_test = TextClip("test", fontsize=font_size, color="white", method="label")
            txt_test.close()
        except Exception as e:
            logger.exception("MoviePy TextClip creation failed (ImageMagick probably missing): %s", e)
            raise RuntimeError("MoviePy TextClip creation failed; ImageMagick may be missing or PATH not set.") from e

        # Compose subtitles by building a per-segment TextClip sequence (basic approach)
        base = VideoFileClip(media_path)
        txt_clips = []
        for seg in segments:
            text = seg.get("text", "")
            if not text:
                continue
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", start))
            duration = max(0.01, end - start)
            txt = TextClip(text, fontsize=font_size, color="white", font=font_path if font_path else None, method="caption", size=(int(base.w * 0.9), None))
            txt = txt.set_start(start).set_duration(duration).set_pos(("center", "bottom"))
            txt_clips.append(txt)
        composed = CompositeVideoClip([base, *txt_clips])
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        composed.write_videofile(out_path, codec="libx264", audio_codec="aac")
        base.close()
        composed.close()
        logger.info("Successfully wrote overlay output to %s using MoviePy/TextClip fallback", out_path)
        return out_path
    except Exception as moviepy_exc:
        logger.exception("MoviePy/TextClip fallback failed: %s", moviepy_exc)
        raise RuntimeError(f"Both Pillow and MoviePy/TextClip renderers failed: pillow_err={pillow_exc} moviepy_err={moviepy_exc}") from moviepy_exc