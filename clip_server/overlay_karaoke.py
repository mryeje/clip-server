#!/usr/bin/env python3
"""
Robust overlay_karaoke renderer for Clip Server.

Compatibility notes:
- Accepts either `segments` (list) or `karaoke_json` (path) like before.
- Backwards-compatible with callers that pass `force_moviepy` (legacy).
- Preferred renderer: Pillow (no ImageMagick). If Pillow fails and fallback is allowed,
  MoviePy/TextClip (ImageMagick) fallback will be attempted.

Public API:
  apply_karaoke_subtitles_with_fallback(
      media_path, out_path,
      segments: Optional[List[Dict]] = None,
      karaoke_json: Optional[str] = None,
      font_path: Optional[str] = None,
      font_size: int = 46,
      base_color: str = "#222222",
      highlight_color: str = "#FFDD33",
      force_pillow: Optional[bool] = None,
      force_moviepy: Optional[bool] = None,
      max_words_on_screen: int = 7,
      window_overlap: float = 0.3,
  )
"""
from __future__ import annotations

import os
import io
import json
import math
import logging
from typing import List, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("clip_server.overlay_karaoke")
logger.setLevel(logging.INFO)


def _normalize_frame(frame: np.ndarray) -> np.ndarray:
    if frame is None:
        raise ValueError("Frame is None")

    arr = np.asarray(frame)

    if np.issubdtype(arr.dtype, np.floating):
        arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        amin, amax = arr.min(), arr.max()
        if amax <= 1.0:
            arr = (arr * 255.0).clip(0, 255)
        else:
            arr = arr.clip(0, 255)
        arr = arr.astype("uint8")
    elif arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype("uint8")

    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)

    if arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr[:, :, :3]

    if arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError(f"Unexpected frame shape after normalization: {arr.shape}")

    if not arr.flags["C_CONTIGUOUS"]:
        arr = np.ascontiguousarray(arr)

    return arr


def _word_at_time(seg_words: List[Dict], t: float) -> Optional[int]:
    for i, w in enumerate(seg_words):
        try:
            if float(w.get("start", 0.0)) <= t <= float(w.get("end", w.get("start", 0.0))):
                return i
        except Exception:
            continue
    return None


def _get_active_segment_and_word(segments: List[Dict], t: float) -> Tuple[Optional[Dict], Optional[int]]:
    for seg in segments:
        s = float(seg.get("start", 0.0))
        e = float(seg.get("end", s))
        if s <= t <= e:
            word_idx = _word_at_time(seg.get("words", []), t)
            return seg, word_idx
    return None, None


def _load_font(font_path: Optional[str], font_size: int):
    if font_path:
        try:
            return ImageFont.truetype(font_path, font_size)
        except Exception as e:
            logger.warning("Failed to load font %s: %s. Falling back to default font.", font_path, e)
    try:
        return ImageFont.load_default()
    except Exception:
        return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> Tuple[int, int]:
    """
    Robustly compute the (width, height) of `text` with `font`.
    Handles environments where draw.textsize may be missing (some Pillow versions),
    falling back to font.getsize or draw.textbbox, and finally a rough estimate.
    """
    try:
        # Preferred: ImageDraw.Draw.textsize
        return draw.textsize(text, font=font)
    except Exception:
        try:
            # Pillow FreeTypeFont: getsize exists in many versions
            return font.getsize(text)
        except Exception:
            try:
                # Newer Pillow versions: textbbox provides bounding box
                bbox = draw.textbbox((0, 0), text, font=font)
                return (bbox[2] - bbox[0], bbox[3] - bbox[1])
            except Exception:
                # Last resort: approximate using character width heuristic
                approx_w = int(len(text) * (font.size * 0.6))
                approx_h = int(font.size)
                return approx_w, approx_h


def _split_long_segments(segments: List[Dict], max_words: int = 7, overlap: float = 0.3) -> List[Dict]:
    """
    Split each segment into windows of max_words with given overlap fraction (0..1).
    Preserves word-level timings. Returns a new list of segments suitable for rendering
    so fewer words appear on screen at once.
    """
    if max_words <= 0:
        return segments
    out: List[Dict] = []
    for seg in segments:
        words = seg.get("words", []) or []
        if not words or len(words) <= max_words:
            out.append(seg)
            continue
        step = max(1, int(max_words * (1.0 - min(max(0.0, overlap), 0.9))))
        n = len(words)
        i = 0
        while i < n:
            window = words[i:i + max_words]
            # window start = first word start, window end = last word end
            try:
                wstart = float(window[0].get("start", seg.get("start", 0.0)))
            except Exception:
                wstart = seg.get("start", 0.0)
            try:
                wend = float(window[-1].get("end", seg.get("end", wstart)))
            except Exception:
                wend = seg.get("end", wstart + 0.001)
            text = " ".join([w.get("word", "").strip() for w in window if w.get("word", "").strip()])
            # Build new words array (keep original timings)
            new_words = []
            for w in window:
                try:
                    new_words.append({"word": w.get("word", ""), "start": float(w.get("start", wstart)), "end": float(w.get("end", wend))})
                except Exception:
                    new_words.append({"word": str(w.get("word", "")), "start": wstart, "end": wend})
            out.append({"start": wstart, "end": wend, "text": text, "words": new_words})
            i += step
    return out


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
    draw = ImageDraw.Draw(img)
    w_img, h_img = img.size

    text = (seg.get("text") or "").strip()
    if not text:
        return img

    words = [w.get("word") if isinstance(w, dict) else str(w) for w in seg.get("words", [])] if seg.get("words") else text.split()
    if not words:
        words = text.split()

    max_width = int(w_img * max_width_ratio)
    lines: List[List[str]] = []
    current_line: List[str] = []
    for token in words:
        test_line = " ".join(current_line + [token]) if current_line else token
        tw, th = _text_size(draw, test_line, font)
        if tw <= max_width or not current_line:
            current_line.append(token)
        else:
            lines.append(current_line)
            current_line = [token]
    if current_line:
        lines.append(current_line)

    # Compute line height robustly
    _, lh = _text_size(draw, "Ay", font)
    line_height = lh
    total_text_height = line_height * len(lines)
    y = h_img - margin_bottom - total_text_height

    padding_x = 12
    padding_y = 6
    widest = 0
    for line in lines:
        lw, _ = _text_size(draw, " ".join(line), font)
        widest = max(widest, lw)
    box_w = widest + padding_x * 2
    box_h = total_text_height + padding_y * 2
    box_x = (w_img - box_w) // 2
    box_y = y - padding_y

    try:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.rectangle([box_x, box_y, box_x + box_w, box_y + box_h], fill=(0, 0, 0, 160))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(img)
    except Exception as e:
        logger.warning("Failed to draw background box, continuing without it: %s", e)
        draw = ImageDraw.Draw(img)

    token_counter = 0
    yy = y
    for line in lines:
        x = box_x + padding_x
        for token in line:
            tw, th = _text_size(draw, token, font)
            color = highlight_color if token_counter == word_idx else base_color
            draw.text((x, yy), token, font=font, fill=color)
            space_w, _ = _text_size(draw, " ", font)
            x = x + tw + space_w
            token_counter += 1
        yy += line_height

    return img.convert("RGB")


def apply_karaoke_subtitles_with_fallback(
    media_path: str,
    out_path: str,
    segments: Optional[List[Dict]] = None,
    karaoke_json: Optional[str] = None,
    font_path: Optional[str] = None,
    font_size: int = 46,
    base_color: str = "#222222",
    highlight_color: str = "#FFDD33",
    force_pillow: Optional[bool] = None,
    force_moviepy: Optional[bool] = None,
    max_words_on_screen: int = 7,
    window_overlap: float = 0.3,
):
    """
    Render subtitles onto video. Accepts either segments list or a karaoke_json path.

    Added parameters:
      - max_words_on_screen: max number of words to show in a single subtitle/window
      - window_overlap: fraction of overlap between windows (0..1), default 0.3 (30%)
    """
    # Legacy mapping: if caller passed force_moviepy, convert to force_pillow unless force_pillow explicitly set
    if force_pillow is None and force_moviepy is not None:
        force_pillow = not bool(force_moviepy)

    # decide renderer (env var can override if param is not provided)
    env_force = os.environ.get("FORCE_PILLOW", None)
    if force_pillow is None and env_force is not None:
        force_pillow = env_force.lower() in ("1", "true", "yes", "y")
    if force_pillow is None:
        force_pillow = True  # default to pillow-first

    # load segments from karaoke_json if provided
    if karaoke_json:
        try:
            with open(karaoke_json, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                segments = data.get("segments", []) if isinstance(data, dict) else []
                logger.info("Loaded segments from karaoke_json: %s (segments=%d)", karaoke_json, len(segments))
        except Exception as e:
            logger.exception("Failed to load karaoke_json %s: %s", karaoke_json, e)
            raise

    if segments is None:
        raise ValueError("Either segments or karaoke_json must be provided to apply_karaoke_subtitles_with_fallback")

    # Split long segments into windows so fewer words are visible at once
    try:
        segments = _split_long_segments(segments, max_words=max_words_on_screen, overlap=window_overlap)
        logger.info("After splitting, segments count = %d (max_words_on_screen=%d overlap=%.2f)", len(segments), max_words_on_screen, window_overlap)
    except Exception as e:
        logger.warning("Failed to split long segments: %s. Proceeding with original segments.", e)

    logger.info("Rendering subtitles for %s -> %s (force_pillow=%s)", media_path, out_path, force_pillow)

    font = _load_font(font_path, font_size)

    try:
        from moviepy.editor import VideoFileClip  # lazy import
    except Exception as e:
        raise RuntimeError(f"moviepy is required for overlay but is not installed: {e}") from e

    try:
        clip = VideoFileClip(media_path)
    except Exception as e:
        logger.exception("Failed to open media with MoviePy: %s", e)
        raise

    pillow_exc = None

    def fl(get_frame, t):
        try:
            frame = get_frame(t)
            arr = _normalize_frame(frame)
            pil = Image.fromarray(arr, "RGB")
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
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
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
    except Exception as e:
        pillow_exc = e
        logger.warning("Pillow renderer failed: %s", pillow_exc)
        clip.close()
        if force_pillow:
            raise RuntimeError(f"Pillow renderer failed and force_pillow=True: {pillow_exc}") from pillow_exc

    # MoviePy/TextClip fallback (requires ImageMagick)
    try:
        from moviepy.editor import VideoFileClip, TextClip, CompositeVideoClip

        try:
            txt_test = TextClip("test", fontsize=font_size, color="white", method="label")
            txt_test.close()
        except Exception as e:
            logger.exception("MoviePy TextClip creation failed (ImageMagick probably missing): %s", e)
            raise RuntimeError("MoviePy TextClip creation failed; ImageMagick may be missing or PATH not set.") from e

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
        # raise combined error for better debugging
        raise RuntimeError(f"Both Pillow and MoviePy/TextClip renderers failed: pillow_err={pillow_exc} moviepy_err={moviepy_exc}") from moviepy_exc