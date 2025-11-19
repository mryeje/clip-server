#!/usr/bin/env python3
r"""
reoverlay_with_png.py - enhanced overlay tool with image overlay support

Features:
 - Render text overlays to transparent PNGs with Pillow (supports emoji via separate PNG image overlays)
 - Auto-scale text to a percentage of video width (avoids guessing fontsize)
 - Multi-overlay support via JSON (--overlays-json) or single overlay CLI args
 - Effects: static, fade-in/out, typewriter (character or word steps)
 - Image overlays: type "image" with path + optional scale (pixel width)
 - Sanitization of input text, Windows-safe font path escaping helper
 - Builds a single ffmpeg filter_complex to composite overlays without re-rendering subtitles
 - Keeps audio by default; final file encoded with libx264

Usage notes:
 - For colored emoji/icons, include overlays with type "image" and path pointing to a PNG (e.g., Twemoji).
 - You can mix text overlays and image overlays in overlays.json.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont

# ------------------ Helpers (sanitization / path escaping) ------------------

def sanitize_text_for_render(s: Optional[str]) -> str:
    if s is None:
        return ''
    s = ''.join(ch for ch in s if ch == '\n' or (32 <= ord(ch) <= 0x10FFFF and ord(ch) != 0x7f))
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def escape_fontfile_for_drawtext(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    p = os.path.abspath(path).replace('\\', '/')
    if len(p) >= 2 and p[1] == ':':
        p = p[0] + r'\:' + p[2:]
    p = p.replace("'", r"\'")
    return p

# ------------------ Video probing ------------------

def probe_video_size(path: Path) -> Tuple[int, int]:
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height", "-of", "json", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr}")
    info = json.loads(proc.stdout)
    s = info["streams"][0]
    return int(s["width"]), int(s["height"])
    
    
    
# -- Insert this helper near other overlay helper functions --

import math
import time
from typing import List, Tuple, Dict, Any

def _generate_typewriter_frames(text: str,
                                font_path: str,
                                video_width: int,
                                start_time: float,
                                end_time: float,
                                *,
                                speed_chars_per_sec: float = 20.0,
                                max_frames: int = 300,
                                use_auto_scale: bool = True,
                                scale_pct: float = 0.22,
                                fixed_fontsize: int = 120,
                                stroke_ratio: float = 0.08,
                                padding: int = 8) -> List[Dict[str, Any]]:
    """
    Produce a list of overlay frame descriptors for a typewriter effect.

    Returns a list of dicts:
      { "png": <tmp_path>, "start": <t0>, "end": <t1>, "used_fs": <fontsize>, "size": (w,h) }

    Behavior:
    - The text is revealed incrementally, one step per frame.
    - `speed_chars_per_sec` controls how many characters appear per second.
    - `max_frames` caps the total frames produced (to avoid producing thousands of PNGs).
    - If use_auto_scale is True, we compute target_width_px = int(video_width * scale_pct)
      and call make_text_png_auto_scale_cropped(text_slice, font_path, target_width_px, ...)
      to produce each PNG sized consistently. Otherwise we call the existing fixed-font path.
    """
    total_chars = max(1, len(text))
    total_duration = max(0.0001, float(end_time) - float(start_time))
    # desired frames based on speed
    desired_frames = min(int(math.ceil(total_chars)), int(math.ceil(total_duration * speed_chars_per_sec)))
    if desired_frames <= 0:
        desired_frames = min(total_chars, 1)

    # cap frames
    frame_count = min(max_frames, desired_frames, total_chars)

    # If frame_count < total_chars, we will step by multiple chars per frame
    step = max(1, int(math.ceil(total_chars / frame_count)))

    # duration per produced frame
    frames_produced = int(math.ceil(total_chars / step))
    dur_per_frame = total_duration / frames_produced if frames_produced > 0 else total_duration

    frames = []
    # compute target width if using auto-scaling
    if use_auto_scale:
        target_width_px = max(32, int(video_width * float(scale_pct)))
    else:
        target_width_px = None

    char_idx = 0
    while char_idx < total_chars:
        end_idx = min(total_chars, char_idx + step)
        slice_text = text[:end_idx]

        # produce PNG for this slice
        if use_auto_scale and target_width_px is not None:
            # uses your existing auto-scale function to maintain consistent widths
            png_path, used_fs, ow, oh = make_text_png_auto_scale_cropped(slice_text, font_path, target_width_px,
                                                                        start_fontsize=fixed_fontsize,
                                                                        stroke_ratio=stroke_ratio,
                                                                        padding=padding)
        else:
            # fallback: call the existing fixed-size text PNG generator (assumes you have one)
            # e.g., make_text_png_fixed(text, font_path, fontsize, stroke_width, padding)
            # Replace the call below with your actual fixed-text PNG function if different.
            try:
                png_path, used_fs, ow, oh = make_text_png_fixed(slice_text, font_path, fixed_fontsize, int(fixed_fontsize*stroke_ratio), padding)
            except NameError:
                # If you don't have a fixed helper named make_text_png_fixed, reuse auto-scale with a big target_width_px
                tmp_target = max(200, int(video_width * (scale_pct if scale_pct is not None else 0.3)))
                png_path, used_fs, ow, oh = make_text_png_auto_scale_cropped(slice_text, font_path, tmp_target,
                                                                            start_fontsize=fixed_fontsize,
                                                                            stroke_ratio=stroke_ratio,
                                                                            padding=padding)

        t0 = start_time + (len(frames) * dur_per_frame)
        t1 = start_time + ((len(frames) + 1) * dur_per_frame)
        frames.append({
            "png": png_path,
            "start": t0,
            "end": t1,
            "used_fs": used_fs,
            "size": (ow, oh),
            "text_len": end_idx
        })

        char_idx = end_idx

    return frames

 

# ------------------ PNG rendering (auto-scale + crop) ------------------



TARGET = os.path.join("clip_server", "reoverlay_with_png.py")
BACKUP = TARGET + ".bak.make_text"

from PIL import Image, ImageDraw, ImageFont

def make_text_png_auto_scale_cropped(text: str, font_path: str, target_width_px: int,
                                     start_fontsize: int = 24, stroke_ratio: float = 0.08,
                                     max_width: int = 2500, padding: int = 8) -> Tuple[str, int, int, int]:
    """
    Robust auto-scale + crop:
    - binary-searches for the largest fontsize that keeps rendered text width <= target_width_px
    - draws with stroke and then crops transparent borders so PNG tightly fits glyphs
    - returns (png_path, used_fontsize, rendered_w, rendered_h)
    """
    if not font_path:
        font_path = ""  # ImageFont will fallback to default

    def measure(fontsize: int):
        try:
            font = ImageFont.truetype(font_path, int(fontsize))
        except Exception:
            # fallback to default PIL font; note: default font ignores requested size
            font = ImageFont.load_default()
        dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(dummy)
        stroke_w = max(1, int(fontsize * stroke_ratio))
        # use textbbox for accurate measurement (Pillow >=8.0)
        try:
            bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
        except Exception:
            # fallback if textbbox unavailable
            w, h = draw.textsize(text, font=font)
            bbox = (0, 0, w, h)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        return int(w), int(h), font, stroke_w

    # binary search for best fontsize
    lo = start_fontsize
    hi = max(start_fontsize, start_fontsize * 8)
    # widen hi until measurement >= target or hi too large
    while True:
        w, h, _, _ = measure(hi)
        if w >= target_width_px or hi > max_width:
            break
        hi *= 2

    best_fs = lo
    while lo <= hi:
        mid = (lo + hi) // 2
        w, h, _, _ = measure(mid)
        if w <= target_width_px:
            best_fs = mid
            lo = mid + 1
        else:
            hi = mid - 1

    text_w, text_h, font, stroke_w = measure(best_fs)
    canvas_w = min(max_width, text_w + padding * 2 + stroke_w * 2)
    canvas_h = int(text_h + padding * 2 + stroke_w * 2)
    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    text_x = (canvas_w - text_w) // 2
    text_y = (canvas_h - text_h) // 2

    # draw with stroke if Pillow supports stroke_width
    try:
        draw.text((text_x, text_y), text, font=font, fill=(255,255,255,255),
                  stroke_width=stroke_w, stroke_fill=(0,0,0,255))
    except TypeError:
        # fallback: manual outline first, then main text
        for ox in range(-stroke_w, stroke_w+1):
            for oy in range(-stroke_w, stroke_w+1):
                if ox == 0 and oy == 0:
                    continue
                draw.text((text_x+ox, text_y+oy), text, font=font, fill=(0,0,0,255))
        draw.text((text_x, text_y), text, font=font, fill=(255,255,255,255))

    # Crop to non-transparent bbox so overlay PNG tightly fits the glyphs
    bbox = img.getbbox()
    if bbox:
        cropped = img.crop(bbox)
    else:
        cropped = img

    tmp = tempfile.NamedTemporaryFile(prefix="overlay_", suffix=".png", delete=False)
    cropped.save(tmp.name, format="PNG")
    tmp.close()
    ow, oh = cropped.size

    # DEBUG: print what we used so you can verify on console
    print(f"[DEBUG] make_text_png_auto_scale_cropped: text='{text[:40]}' used_font='{font_path}' fontsize={best_fs} png_size={ow}x{oh} target_px={target_width_px}")

    return tmp.name, best_fs, ow, oh

def make_text_png_simple(text: str, font_path: str, fontsize: int = 72,
                         stroke_width: int = 6, padding: int = 12) -> Tuple[str, int, int, int]:
    try:
        font = ImageFont.truetype(font_path, fontsize)
    except Exception:
        font = ImageFont.load_default()
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    try:
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    except Exception:
        w, h = draw.textsize(text, font=font)
        bbox = (0, 0, w, h)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    canvas_w = text_w + padding * 2 + stroke_width * 2
    canvas_h = text_h + padding * 2 + stroke_width * 2
    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    text_x = (canvas_w - text_w) // 2
    text_y = (canvas_h - text_h) // 2
    try:
        draw.text((text_x, text_y), text, font=font, fill=(255, 255, 255, 255),
                  stroke_width=stroke_width, stroke_fill=(0, 0, 0, 255))
    except TypeError:
        sx = stroke_width
        for ox in range(-sx, sx + 1):
            for oy in range(-sx, sx + 1):
                if ox == 0 and oy == 0:
                    continue
                draw.text((text_x + ox, text_y + oy), text, font=font, fill=(0, 0, 0, 255))
        draw.text((text_x, text_y), text, font=font, fill=(255, 255, 255, 255))
    tmp = tempfile.NamedTemporaryFile(prefix="overlay_", suffix=".png", delete=False)
    img.save(tmp.name, format="PNG")
    tmp.close()
    return tmp.name, fontsize, canvas_w, canvas_h

# ------------------ Image helper ------------------

# Insert this helper into clip_server/reoverlay_with_png.py near the other small helpers
# (a good place is before the `_copy_and_scale_image` function or after `_eval_pos`).
# If you prefer, you can run the patcher script provided below which will insert it automatically.

from typing import Any, Optional


def _extract_int(x: Any) -> Optional[int]:
    """
    Safely extract an integer from various inputs.
    - If x is int/float -> int(x)
    - If x is a numeric string or contains digits -> first integer found
    - Otherwise returns None

    Examples:
      _extract_int(120) -> 120
      _extract_int("120") -> 120
      _extract_int("120px") -> 120
      _extract_int(None) -> None
    """
    try:
        if x is None:
            return None
        if isinstance(x, (int, float)):
            return int(x)
        s = str(x).strip()
        # handle simple numeric strings like "120" or "-20"
        if re.fullmatch(r"-?\d+", s):
            return int(s)
        # find first integer inside the string (e.g., "120px" -> 120)
        m = re.search(r"(-?\d+)", s)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return None

def _copy_and_scale_image(src_path: str, scale_w: Optional[int] = None) -> Tuple[str, int, int]:
    """
    Open an image, optionally scale to scale_w (width in px), save to a temp PNG and return (tmp_path, w, h).

    This version is more robust about resolving the src_path:
      - expands ~ and environment vars
      - tries both slash/backslash variants
      - tries the repo-relative path and current working directory
      - surfaces a helpful FileNotFoundError listing attempted locations if none matched
    It also wraps PIL open errors with a clearer message.
    """
    # Normalize incoming path and build candidates to try
    raw = str(src_path or "")
    tried = []
    candidates = []

    # expand env/user and make absolute variants
    expanded = os.path.expandvars(os.path.expanduser(raw)).strip()
    if expanded:
        candidates.append(expanded)

    # try common slash variants
    if '/' in expanded:
        candidates.append(expanded.replace('/', os.path.sep))
    if '\\' in expanded:
        candidates.append(expanded.replace('\\', os.path.sep))
    # ensure absolute paths for what we have
    for c in list(candidates):
        try:
            candidates.append(os.path.abspath(c))
        except Exception:
            pass

    # try relative to repository/script directory and cwd
    repo_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    candidates.append(os.path.join(repo_dir, raw))
    candidates.append(os.path.join(repo_dir, expanded))
    candidates.append(os.path.join(os.getcwd(), raw))
    candidates.append(os.path.join(os.getcwd(), expanded))

    # uniquify while preserving order
    seen = set()
    uniq = []
    for c in candidates:
        try:
            ca = os.path.abspath(c)
        except Exception:
            ca = c
        if ca not in seen:
            seen.add(ca)
            uniq.append(ca)

    # attempt to open the first existing candidate
    for candidate in uniq:
        tried.append(candidate)
        try:
            if os.path.exists(candidate) and os.path.isfile(candidate):
                try:
                    im = Image.open(candidate).convert("RGBA")
                except Exception as e:
                    raise RuntimeError(f"Failed to open image file '{candidate}': {e}")
                iw, ih = im.size
                if scale_w and iw and iw > 0:
                    new_h = int(ih * (float(scale_w) / float(iw)))
                    im = im.resize((int(scale_w), max(1, new_h)), Image.LANCZOS)
                tmp = tempfile.NamedTemporaryFile(prefix="overlay_img_", suffix=".png", delete=False)
                im.save(tmp.name, format="PNG")
                tmp.close()
                return tmp.name, im.size[0], im.size[1]
        except Exception as e:
            # If an error occurred while trying this candidate, surface it as part of the final message
            # but continue trying other candidates.
            _log(f"_copy_and_scale_image attempted '{candidate}' and got error: {e}")
            continue

    # none matched
    raise FileNotFoundError(f"Image not found. Attempted candidates: {tried}")

# ------------------ Build ffmpeg filter_complex and run ------------------

def build_filter_complex_for_overlays(main_input_idx: int,
                                      overlay_inputs: List[Dict]) -> Tuple[str, str]:
    parts = []
    prev_label = f"[{main_input_idx}:v]"
    last_video_label = prev_label
    vcount = 0
    for ov in overlay_inputs:
        vcount += 1
        inp_idx = ov["input_idx"]
        olabel = f"ovr{vcount}"
        in_d = (ov.get("fade_in_ms") or 0) / 1000.0
        out_d = (ov.get("fade_out_ms") or 0) / 1000.0
        start = float(ov["start"])
        end = float(ov["end"])
        ov_dur = max(0.001, end - start)
        out_start = max(0, ov_dur - out_d)
        src_chain = f"[{inp_idx}:v]format=rgba"
        if in_d > 0:
            src_chain += f",fade=in:st=0:d={in_d}:alpha=1"
        if out_d > 0:
            src_chain += f",fade=out:st={out_start}:d={out_d}:alpha=1"
        src_chain += f"[{olabel}];"
        parts.append(src_chain)
        vlabel = f"v{vcount}"
        raw_x = ov.get("x", "(main_w-overlay_w)/2")
        raw_y = ov.get("y", "10")
        x = normalize_overlay_coord(raw_x, "x")
        y = normalize_overlay_coord(raw_y, "y")
        overlay_chain = f"{prev_label}[{olabel}]overlay={x}:{y}:enable='between(t,{start},{end})'[{vlabel}];"
        parts.append(overlay_chain)
        prev_label = f"[{vlabel}]"
        last_video_label = f"[{vlabel}]"
    filter_complex = "".join(parts)
    return filter_complex, last_video_label

def run_ffmpeg_overlay_cmd(input_file: Path, overlay_pngs: List[str], overlay_items: List[Dict],
                           out_file: Path, crf: int = 18, preset: str = "fast",
                           copy_audio: bool = True):
    if not overlay_items:
        shutil.copy2(str(input_file), str(out_file))
        print("[INFO] No overlays specified; copied input to output.")
        return

    cmd = ["ffmpeg", "-y", "-i", str(input_file)]
    for p in overlay_pngs:
        cmd += ["-i", p]
    overlay_inputs = []
    for idx, ov in enumerate(overlay_items, start=1):
        overlay_inputs.append({
            "input_idx": idx,
            "start": ov["start"],
            "end": ov["end"],
            "x": normalize_overlay_coord(ov.get("x", "(main_w-overlay_w)/2"), "x"),
            "y": normalize_overlay_coord(ov.get("y", "10"), "y"),
            "fade_in_ms": ov.get("fade_in_ms", 0),
            "fade_out_ms": ov.get("fade_out_ms", 0),
        })
    filter_complex, final_vlabel = build_filter_complex_for_overlays(0, overlay_inputs)
    cmd += ["-filter_complex", filter_complex, "-map", final_vlabel]
    if copy_audio:
        cmd += ["-map", "0:a?"]
    cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-c:a", "copy", str(out_file)]
    print("[INFO] Running ffmpeg:")
    print("    " + " ".join(cmd))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace')
    if proc.returncode != 0:
        print("FFMPEG stdout:")
        print(proc.stdout)
        print("FFMPEG stderr:")
        print(proc.stderr)
        raise RuntimeError(f"ffmpeg failed with rc={proc.returncode}")
    return proc

# ------------------ High-level overlay orchestration ------------------

def normalize_overlay_coord(val: str | int | float | None, axis: str) -> str:
    """
    Convert user-friendly tokens to ffmpeg overlay expressions.

    axis: 'x' or 'y'
    """
    if val is None:
        return "(main_w-overlay_w)/2" if axis == "x" else "(main_h-overlay_h)/2"

    if isinstance(val, (int, float)):
        return str(int(val))

    s = str(val).strip().lower()

    if axis == "x":
        if s in ("center", "c", ""):
            return "(main_w-overlay_w)/2"
        if s in ("left", "l"):
            return "0"
        if s in ("right", "r"):
            return "main_w-overlay_w"
    else:  # y axis
        if s in ("center", "middle", "mid", "c", ""):
            return "(main_h-overlay_h)/2"
        if s in ("top", "t"):
            return "0"
        if s in ("bottom", "b"):
            return "main_h-overlay_h"

    # If it looks numeric, return directly
    try:
        float(s)
        return s
    except ValueError:
        pass

    # Fallback to center to avoid crash
    return "(main_w-overlay_w)/2" if axis == "x" else "(main_h-overlay_h)/2"

def build_overlays_for_job(input_path: Path, overlays_spec: List[Dict], auto_scale_pct: float,
                           default_font: Optional[str], keep_temp: bool) -> Tuple[List[str], List[Dict]]:
    """
    Build PNG overlays and the corresponding schedule (flat_items).
    Each overlay is processed inside a try/except so a failure on one overlay doesn't abort the whole job.
    This version keeps the try/except properly aligned to avoid SyntaxError.
    """
    tmp_pngs: List[str] = []
    flat_items: List[Dict] = []
    vw, vh = probe_video_size(input_path)

    for ov_idx, ov in enumerate(overlays_spec, start=1):
        try:
            # Determine type: allow "effect":"typewriter" to request typewriter behavior
            typ = ov.get("type", "static")
            effect_val = ov.get("effect")
            if effect_val is not None and str(effect_val).lower() == "typewriter":
                typ = "typewriter"

            text = sanitize_text_for_render(ov.get("text", "")) if ov.get("text") is not None else ""
            start = float(ov.get("start", 0.0))
            end = float(ov.get("end", start + 3.0))

            # per-overlay scale_pct falls back to global auto_scale_pct; final fallback 0.7
            scale_pct = ov.get("scale_pct", auto_scale_pct) or auto_scale_pct or 0.7
            try:
                sp = float(scale_pct)
                if sp > 1 and sp <= 100:
                    scale_pct = sp / 100.0
                else:
                    scale_pct = sp
            except Exception:
                scale_pct = float(auto_scale_pct or 0.7)

            font = ov.get("font") or default_font or r"C:\Windows\Fonts\arialbd.ttf"
            fade_in_ms = int(ov.get("fade_in_ms", 0) or 0)
            fade_out_ms = int(ov.get("fade_out_ms", 0) or 0)
            x = ov.get("x", "(main_w-overlay_w)/2")
            y = ov.get("y", "10")

            # IMAGE overlay
            if typ == "image":
                img_path = ov.get("path") or ov.get("image") or ov.get("src")
                if not img_path:
                    print(f"[WARN] overlay #{ov_idx} has type=image but no path provided; skipping")
                    continue
                try:
                    scale_w = _extract_int(ov.get("scale"))
                    png_tmp, iw, ih = _copy_and_scale_image(img_path, scale_w)
                    tmp_pngs.append(png_tmp)
                    flat_items.append({
                        "start": start,
                        "end": end,
                        "x": x,
                        "y": y,
                        "fade_in_ms": fade_in_ms,
                        "fade_out_ms": fade_out_ms
                    })
                    print(f"[DEBUG] image overlay #{ov_idx}: src={img_path} tmp={png_tmp} size={iw}x{ih} start={start} end={end}")
                except Exception as ex:
                    print(f"[ERROR] image overlay failed for {img_path}: {ex}")
                # continue to next overlay
                continue

            # STATIC text overlay
            if typ == "static":
                provided_fs = ov.get("fontsize")
                if provided_fs is not None and float(auto_scale_pct) == 0:
                    try:
                        png, used_fs, ow, oh = make_text_png_simple(text, font, fontsize=int(provided_fs),
                                                                   stroke_width=int(ov.get("stroke_width", 6)))
                    except Exception:
                        png, used_fs, ow, oh = make_text_png_auto_scale_cropped(text, font, int(vw * float(scale_pct)),
                                                                                start_fontsize=48)
                elif provided_fs is not None and not ov.get("auto_scale", False):
                    png, used_fs, ow, oh = make_text_png_simple(text, font, fontsize=int(provided_fs),
                                                               stroke_width=int(ov.get("stroke_width", 6)))
                elif ov.get("auto_scale", False) or (auto_scale_pct is not None and float(auto_scale_pct) > 0):
                    target_px = max(32, int(vw * float(scale_pct)))
                    png, used_fs, ow, oh = make_text_png_auto_scale_cropped(text, font, target_px,
                                                                           start_fontsize=max(24, 48))
                else:
                    if provided_fs:
                        png, used_fs, ow, oh = make_text_png_simple(text, font, fontsize=int(provided_fs),
                                                                   stroke_width=int(ov.get("stroke_width", 6)))
                    else:
                        target_px = max(32, int(vw * float(scale_pct)))
                        png, used_fs, ow, oh = make_text_png_auto_scale_cropped(text, font, target_px,
                                                                               start_fontsize=48)
                tmp_pngs.append(png)
                flat_items.append({
                    "start": start,
                    "end": end,
                    "x": x,
                    "y": y,
                    "fade_in_ms": fade_in_ms,
                    "fade_out_ms": fade_out_ms
                })
                print(f"[DEBUG] text overlay #{ov_idx}: text='{text[:40]}' font='{font}' used_fs={used_fs} png={png} size={ow}x{oh} start={start} end={end}")
                continue

            # TYPEWRITER overlay (stable canvas)
            if typ == "typewriter":
                # typewriter: render full text once to determine final_fs and canvas, then render slices with final_fs
                steps_mode = ov.get("steps", ov.get("mode", "char"))
                steps_mode = "word" if str(steps_mode).lower().startswith("w") else "char"
                total_duration = max(0.001, end - start)

                # parts
                if steps_mode == "word":
                    parts = text.split()
                else:
                    parts = list(text)
                total_parts = max(1, len(parts))

                # tuning
                max_frames = int(ov.get("max_frames", 300))
                speed = float(ov.get("speed", ov.get("speed_chars_per_sec", ov.get("chars_per_sec", 30))))
                speed = max(0.0001, speed)

                # framing decision
                dur_per_part_at_speed = 1.0 / speed
                needed_time_at_speed = dur_per_part_at_speed * total_parts

                if needed_time_at_speed <= total_duration:
                    step = 1
                    frames_if_no_cap = total_parts
                    if frames_if_no_cap > max_frames:
                        step = int((total_parts + max_frames - 1) // max_frames)
                    frames_count = int((total_parts + step - 1) // step)
                    dur_per_frame = dur_per_part_at_speed * step
                    hold_last_to_end = True
                else:
                    step = max(1, int((total_parts + max_frames - 1) // max_frames))
                    frames_count = int((total_parts + step - 1) // step)
                    dur_per_frame = total_duration / frames_count
                    hold_last_to_end = False

                stroke_w = int(ov.get("stroke_width", 6))
                padding = int(ov.get("padding", 8))

                # Determine stable final canvas by rendering the full text once
                use_auto = bool(ov.get("auto_scale", False)) or (auto_scale_pct is not None and float(auto_scale_pct) > 0)
                target_px = max(32, int(vw * float(scale_pct))) if use_auto else None

                try:
                    if use_auto and target_px is not None:
                        full_png, final_fs, final_w, final_h = make_text_png_auto_scale_cropped(
                            text, font, target_px,
                            start_fontsize=max(24, int(ov.get("fontsize", 48))),
                            stroke_ratio=float(ov.get("stroke_ratio", 0.08)),
                            padding=padding)
                    else:
                        fs_try = int(ov.get("fontsize", 48))
                        full_png, final_fs, final_w, final_h = make_text_png_simple(
                            text, font, fontsize=fs_try, stroke_width=stroke_w, padding=padding)
                except Exception as ex:
                    print(f"[ERROR] typewriter: failed to render final text for overlay #{ov_idx}: {ex}")
                    target_px = max(32, int(vw * float(scale_pct)))
                    png, used_fs, ow, oh = make_text_png_auto_scale_cropped(text, font, target_px, start_fontsize=48)
                    tmp_pngs.append(png)
                    flat_items.append({
                        "start": start,
                        "end": end,
                        "x": x,
                        "y": y,
                        "fade_in_ms": fade_in_ms,
                        "fade_out_ms": fade_out_ms
                    })
                    print(f"[DEBUG] fallback typewriter overlay #{ov_idx}: png={png} size={ow}x{oh}")
                    continue

                # open final image to get size and add safety margin
                try:
                    final_img = Image.open(full_png).convert("RGBA")
                except Exception:
                    final_img = Image.new("RGBA", (int(final_w), int(final_h)), (0, 0, 0, 0))

                safety_margin = max(8, stroke_w * 2, int(padding * 0.5))
                expanded_w = final_img.width + safety_margin * 2
                expanded_h = final_img.height + safety_margin * 2
                expanded_canvas = Image.new("RGBA", (expanded_w, expanded_h), (0, 0, 0, 0))
                expanded_canvas.paste(final_img, (safety_margin, safety_margin), final_img)

                try:
                    os.remove(full_png)
                except Exception:
                    pass

                # helper: render slice with explicit final_fs when possible
                def render_slice_fixed_size(slice_text: str):
                    try:
                        png_path, used_fs, ow, oh = make_text_png_simple(slice_text, font, fontsize=final_fs,
                                                                         stroke_width=stroke_w, padding=padding)
                        return png_path, used_fs, ow, oh
                    except Exception:
                        png_path, used_fs, ow, oh = make_text_png_auto_scale_cropped(
                            slice_text, font, max(200, int(vw * 0.3)),
                            start_fontsize=final_fs,
                            stroke_ratio=float(ov.get("stroke_ratio", 0.08)),
                            padding=padding)
                        return png_path, used_fs, ow, oh

                # produce each slice frame and composite into expanded canvas
                cur_index = 0
                produced = 0
                while cur_index < total_parts:
                    end_index = min(total_parts, cur_index + step)
                    if steps_mode == "word":
                        slice_text = " ".join(parts[:end_index])
                    else:
                        slice_text = "".join(parts[:end_index])

                    slice_png, used_fs, slice_w, slice_h = render_slice_fixed_size(slice_text)

                    try:
                        slice_img = Image.open(slice_png).convert("RGBA")
                    except Exception:
                        slice_img = Image.new("RGBA", (int(slice_w), int(slice_h)), (0, 0, 0, 0))

                    canvas = Image.new("RGBA", expanded_canvas.size, (0, 0, 0, 0))
                    paste_x = (expanded_canvas.width - slice_img.width) // 2
                    paste_y = (expanded_canvas.height - slice_img.height) // 2
                    canvas.paste(slice_img, (paste_x, paste_y), slice_img)

                    tmpf = tempfile.NamedTemporaryFile(prefix="overlay_", suffix=".png", delete=False)
                    canvas.save(tmpf.name, format="PNG")
                    tmpf.close()

                    try:
                        os.remove(slice_png)
                    except Exception:
                        pass

                    tmp_pngs.append(tmpf.name)
                    s = start + produced * dur_per_frame
                    if hold_last_to_end and (produced == frames_count - 1):
                        e = end
                    else:
                        e = s + dur_per_frame

                    flat_items.append({
                        "start": s,
                        "end": e,
                        "x": x,
                        "y": y,
                        "fade_in_ms": max(0, int(fade_in_ms / max(1, frames_count))),
                        "fade_out_ms": max(0, int(fade_out_ms / max(1, frames_count)))
                    })

                    produced += 1
                    cur_index = end_index
                    print(f"[DEBUG] typewriter overlay #{ov_idx} step {produced}/{frames_count}: png={tmpf.name} used_fs={used_fs} size={expanded_canvas.width}x{expanded_canvas.height} start={s} end={e} step_chars={step} dur_per_frame={dur_per_frame:.3f}")

            # fallback -> treat as static (if typ unknown)
            else:
                target_px = max(32, int(vw * float(scale_pct)))
                png, used_fs, ow, oh = make_text_png_auto_scale_cropped(text, font, target_px, start_fontsize=48)
                tmp_pngs.append(png)
                flat_items.append({
                    "start": start,
                    "end": end,
                    "x": x,
                    "y": y,
                    "fade_in_ms": fade_in_ms,
                    "fade_out_ms": fade_out_ms
                })
                print(f"[DEBUG] fallback overlay #{ov_idx}: png={png} size={ow}x{oh}")

        except Exception as e:
            import traceback
            print(f"[ERROR] overlay #{ov_idx} processing failed: {e}")
            traceback.print_exc()
            # continue to the next overlay instead of aborting the whole function
            continue

    # always debug-print and always return both lists (never None)
    print(f"[DEBUG] build_overlays_for_job: generated {len(tmp_pngs)} pngs and {len(flat_items)} flat_items")
    return tmp_pngs, flat_items

# ------------------ CLI / main ------------------

def load_overlays_json(path: str) -> List[Dict]:
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict) and "overlays" in data:
        return data["overlays"]
    if isinstance(data, list):
        return data
    raise ValueError("Unsupported overlays JSON format")

def main():
    p = argparse.ArgumentParser(description="Render text/image overlays to PNG and composite onto vertical clips.")
    p.add_argument("--input", "-i", required=True, help="Input vertical clip")
    p.add_argument("--text", help="Text for a single quick overlay (mutually exclusive with --overlays-json)")
    p.add_argument("--font", help="Font file for single overlay (TTF/OTF path)")
    p.add_argument("--start", type=float, default=0.0, help="Start time for single overlay")
    p.add_argument("--end", type=float, help="End time for single overlay (required for single overlay)")
    p.add_argument("--fontsize", type=int, default=None, help="Fontsize (used when not using auto-scale)")
    p.add_argument("--stroke-width", type=int, default=6)
    p.add_argument("--auto-scale", action="store_true", help="Auto scale for single overlay")
    p.add_argument("--scale-pct", type=float, default=0.7, help="Fraction of video width to target when auto-scaling")
    p.add_argument("--overlays-json", help="JSON file describing multiple overlays")
    p.add_argument("--type", choices=["static", "typewriter"], default="static", help="Single-overlay type")
    p.add_argument("--steps", choices=["char", "word"], default="char", help="Typewriter steps mode for single overlay")
    p.add_argument("--fade-in-ms", type=int, default=0, help="Fade in (ms) for overlay")
    p.add_argument("--fade-out-ms", type=int, default=0, help="Fade out (ms) for overlay")
    p.add_argument("--x", default="(main_w-overlay_w)/2", help="FFmpeg x expression for overlay position")
    p.add_argument("--y", default="10", help="FFmpeg y expression for overlay position")
    p.add_argument("--out-suffix", default="_hook", help="Suffix appended to output filename")
    p.add_argument("--keep-temp", action="store_true", help="Preserve temporary PNGs")
    p.add_argument("--keep-overlay", action="store_true", help="Keep the last generated overlay PNG(s)")
    args = p.parse_args()

    inp = Path(args.input)
    if not inp.exists():
        raise SystemExit(f"Input not found: {inp}")
    out = inp.with_name(inp.stem + args.out_suffix + inp.suffix)

    overlays_spec = []
    if args.overlays_json:
        overlays_spec = load_overlays_json(args.overlays_json)
    elif args.text:
        if not args.end:
            raise SystemExit("For single overlay provide --end time")
        overlays_spec = [{
            "type": args.type,
            "text": args.text,
            "start": args.start,
            "end": args.end,
            "font": args.font,
            "fontsize": args.fontsize,
            "scale_pct": args.scale_pct,
            "auto_scale": args.auto_scale,
            "steps": args.steps,
            "fade_in_ms": args.fade_in_ms,
            "fade_out_ms": args.fade_out_ms,
            "x": args.x,
            "y": args.y
        }]
    else:
        raise SystemExit("Either --text (single overlay) or --overlays-json must be provided")

    default_font = None
    if os.name == 'nt':
        candidates = [
            r"C:\Windows\Fonts\seguiemj.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\Tahoma.ttf",
        ]
        for c in candidates:
            if os.path.exists(c):
                default_font = c
                break

    try:
        # set auto_scale_pct to 0 if user explicitly didn't request auto-scale
        auto_scale_pct = args.scale_pct if args.auto_scale else 0
        # --- safe wrapper around build_overlays_for_job ---
        pngs = []
        flat_items = []
        try:
            pngs, flat_items = build_overlays_for_job(inp, overlays_spec, auto_scale_pct, default_font, args.keep_temp)
        except Exception as e:
            import traceback
            print(f"[ERROR] build_overlays_for_job failed: {e}")
            traceback.print_exc()
        # continue: pngs and flat_items are defined (possibly empty)
        print(f"[DEBUG] main: received {len(pngs)} pngs and {len(flat_items)} flat_items")
        # --- end safe wrapper ---
        if not pngs or not flat_items:
            print("[WARN] No overlays generated; copying input to output.")
            shutil.copy2(str(inp), str(out))
            return 0
        run_ffmpeg_overlay_cmd(inp, pngs, flat_items, out)
        print("[OK] Wrote:", out)
    finally:
        if not args.keep_temp:
            for pth in pngs:
                try:
                    os.remove(pth)
                except Exception:
                    pass
        elif args.keep_overlay:
            print("[INFO] Temporary overlay PNGs kept in temp files:")
            for pth in pngs:
                print("    " + pth)

if __name__ == "__main__":
    main()