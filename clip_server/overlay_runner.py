#!/usr/bin/env python3
from __future__ import annotations
"""
overlay_runner - helper that applies recipe overlays onto a wide video using the
same raster-rendering approach used by overlay_karaoke / reoverlay_with_png.

Enhancements:
- Resolves font names/paths (looks in repo fonts/, Windows Fonts).
- Merges recipe-level subtitle style defaults with per-overlay overrides.
- Supports named style presets (preset: "hero", "clean", "subtitle").
"""
from pathlib import Path
import os
import math
import json
import tempfile
from typing import List, Dict, Any, Optional

logger_name = "clip_server.overlay_runner"
import logging
logger = logging.getLogger(logger_name)
logging.getLogger(logger_name).addHandler(logging.NullHandler())

# Attempt to import the PNG compositor first (reoverlay_with_png)
try:
    from clip_server.reoverlay_with_png import build_overlays_for_job, run_ffmpeg_overlay_cmd, probe_video_size  # type: ignore
    HAS_PNG_COMPOSITOR = True
except Exception:
    HAS_PNG_COMPOSITOR = False

# Fallback to overlay_karaoke (Pillow-based single-pass renderer)
try:
    from clip_server.overlay_karaoke import apply_karaoke_subtitles_with_fallback  # type: ignore
    HAS_OVERLAY_KARAOKE = True
except Exception:
    HAS_OVERLAY_KARAOKE = False


# --- Style presets you can reference from the recipe via overlay.preset = "hero" ---
_STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "hero": {
        "font": None,  # leave to resolve (use recipe font or system)
        "font_size": 72,
        "scale_pct": 0.30,
        "stroke_width": 10,
        "shadow": 2,
        "color": "#FFFFFF",
        "back_color": "#00000000",
        "alignment": 5,
        "margin_v": 40,
        "auto_scale": True,
    },
    "subtitle": {
        "font": None,
        "font_size": 48,
        "scale_pct": 0.22,
        "stroke_width": 4,
        "shadow": 0,
        "color": "#FFFFFF",
        "back_color": "#00000000",
        "alignment": 5,
        "margin_v": 20,
        "auto_scale": True,
    },
    "clean": {
        "font": None,
        "font_size": 56,
        "scale_pct": 0.25,
        "stroke_width": 6,
        "shadow": 0,
        "color": "#FFFFFF",
        "back_color": "#00000000",
        "alignment": 5,
        "margin_v": 24,
        "auto_scale": True,
    },
}


def _repo_fonts_dir() -> str:
    repo_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(repo_dir, "fonts")


def _windows_fonts_dir() -> Optional[str]:
    if os.name == "nt":
        return os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts")
    return None


def _resolve_font_path(font_spec: Optional[str]) -> Optional[str]:
    """
    Resolve a font specification to a font file path where possible.
    Accepts:
      - absolute or relative path to a TTF/OTF file
      - family name (tries to locate matching file in repo fonts/ or Windows Fonts)
      - simple basename like 'Inter-Bold' -> tries Inter-Bold.ttf / inter-bold.ttf etc.
    Returns path or None.
    """
    if not font_spec:
        return None
    s = str(font_spec).strip()
    # If it's already a path and exists, return it
    if os.path.isabs(s) and os.path.exists(s):
        return s
    # Try relative path (repo root)
    cand = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", s))
    if os.path.exists(cand):
        return cand
    # Try with common extensions inside repo fonts/
    fonts_dir = _repo_fonts_dir()
    candidates = []
    # direct file names
    for ext in ("", ".ttf", ".otf", ".TTF", ".OTF"):
        candidates.append(os.path.join(fonts_dir, s + ext))
        candidates.append(os.path.join(fonts_dir, s.replace(" ", "") + ext))
        candidates.append(os.path.join(fonts_dir, s.replace("-", "") + ext))
    # try basename scanning
    if os.path.isdir(fonts_dir):
        for fname in os.listdir(fonts_dir):
            if s.lower().replace(" ", "").replace("-", "") in fname.lower().replace(" ", "").replace("-", ""):
                candidates.append(os.path.join(fonts_dir, fname))
    # Windows Fonts
    win_fonts = _windows_fonts_dir()
    if win_fonts and os.path.isdir(win_fonts):
        for ext in (".ttf", ".otf", ".TTF", ".OTF"):
            candidates.append(os.path.join(win_fonts, s + ext))
        for fname in os.listdir(win_fonts):
            if s.lower().replace(" ", "").replace("-", "") in fname.lower().replace(" ", "").replace("-", ""):
                candidates.append(os.path.join(win_fonts, fname))
    # return first existing candidate
    for c in candidates:
        try:
            if c and os.path.exists(c):
                return c
        except Exception:
            continue
    # give up
    return None


def _parse_time(ts) -> float:
    if ts is None:
        return 0.0
    if isinstance(ts, (int, float)):
        return float(ts)
    s = str(ts).strip()
    if ":" in s:
        parts = s.split(":")
        parts = [p.strip() for p in parts]
        parts = list(reversed(parts))
        seconds = 0.0
        mul = 1.0
        for p in parts:
            seconds += float(p) * mul
            mul *= 60.0
        return seconds
    try:
        return float(s)
    except Exception:
        return 0.0


def _collect_overlays(recipe: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(recipe, dict):
        return out
    # top-level overlay_queue and legacy 'overlays'
    oq = recipe.get("overlay_queue") or []
    if isinstance(oq, list):
        out.extend([dict(o) for o in oq if isinstance(o, dict)])
    legacy = recipe.get("overlays") or []
    if isinstance(legacy, list):
        out.extend([dict(o) for o in legacy if isinstance(o, dict)])
    # clip-local overlay_instructions
    clips = recipe.get("clips") or []
    if isinstance(clips, list):
        for c in clips:
            clip_start = _parse_time(c.get("start", 0))
            ins = c.get("overlay_instructions") or []
            if isinstance(ins, list):
                for ov in ins:
                    if isinstance(ov, dict):
                        copy_ov = dict(ov)
                        # mark as clip-relative
                        copy_ov["_clip_start_abs"] = clip_start
                        out.append(copy_ov)
    return out


def _merge_style_defaults(recipe_subs: Dict[str, Any], ov: Dict[str, Any]) -> Dict[str, Any]:
    """
    Merge recipe-level subtitle defaults with overlay-specific override ov.
    Returns a new overlay dict (shallow copy) with final style fields populated.
    Fields: font, font_path, font_size, color, stroke_width, shadow, auto_scale, scale_pct, alignment, margin_v, back_color
    """
    merged = dict(ov) if isinstance(ov, dict) else {}
    # apply preset if requested
    preset = merged.get("preset") or merged.get("style_preset")
    preset_vals = {}
    if preset:
        preset_vals = _STYLE_PRESETS.get(str(preset), {}) or {}

    # recipe-level keys
    def rget(k, default=None):
        try:
            return recipe_subs.get(k, default)
        except Exception:
            return default

    # populate
    merged["font"] = merged.get("font") or merged.get("font_path") or preset_vals.get("font") or rget("font") or rget("font_path") or None
    merged["font_path"] = merged.get("font_path") or merged.get("font") or None
    merged["font_size"] = int(merged.get("font_size") or merged.get("fontsize") or preset_vals.get("font_size") or rget("font_size") or 48)
    merged["color"] = merged.get("color") or preset_vals.get("color") or rget("color") or "#FFFFFF"
    merged["stroke_width"] = int(merged.get("stroke_width") or merged.get("stroke") or preset_vals.get("stroke_width") or rget("outline") or 4)
    merged["shadow"] = int(merged.get("shadow", preset_vals.get("shadow", rget("shadow", 0) or 0)))
    merged["auto_scale"] = bool(merged.get("auto_scale", preset_vals.get("auto_scale", rget("auto_scale", False))))
    merged["scale_pct"] = float(merged.get("scale_pct", preset_vals.get("scale_pct", rget("scale_pct", 0.0) or 0.0)))
    merged["alignment"] = int(merged.get("alignment", preset_vals.get("alignment", rget("alignment", 5) or 5)))
    merged["margin_v"] = int(merged.get("margin_v", preset_vals.get("margin_v", rget("margin_v", 0) or 0)))
    merged["back_color"] = merged.get("back_color") or preset_vals.get("back_color") or rget("back_color") or "#00000000"

    # try to resolve a usable font path
    # prefer explicit font_path first, then font family / name -> path
    resolved = _resolve_font_path(merged.get("font_path") or merged.get("font"))
    merged["resolved_font_path"] = resolved  # may be None; compositor will choose fallback
    return merged


def apply_recipe_overlays(wide_input: str, recipe: Dict[str, Any], job_tmp_dir: str, keep_temp: bool = False) -> str:
    """
    Apply overlays from recipe onto wide_input (path). Returns path to new wide video file
    (or the original path if no overlays applied).
    """
    overlays = _collect_overlays(recipe)
    if not overlays:
        return wide_input

    recipe_subs = recipe.get("subtitles", {}) or {}
    # Build overlays_spec with merged styles and absolute times
    spec: List[Dict[str, Any]] = []
    for ov in overlays:
        try:
            if "_clip_start_abs" in ov:
                base = float(ov.get("_clip_start_abs", 0.0))
                start_s = base + float(ov.get("start", 0.0))
                end_s = base + float(ov.get("end", ov.get("start", 0.0) + 3.0))
            else:
                start_s = float(ov.get("start", 0.0))
                end_s = float(ov.get("end", ov.get("start", 0.0) + 3.0))

            merged = _merge_style_defaults(recipe_subs, ov)
            entry = dict(merged)
            entry["start"] = float(start_s)
            entry["end"] = float(end_s)
            entry["text"] = str(ov.get("text") or ov.get("title") or "")
            # ensure overlay type (static / typewriter / image)
            entry["type"] = entry.get("type") or entry.get("effect") or "static"
            spec.append(entry)
        except Exception:
            logger.exception("Failed to convert overlay to absolute times; skipping one overlay")
            continue

    if not spec:
        return wide_input

    wide_path = str(wide_input)
    out_path = os.path.join(job_tmp_dir, os.path.splitext(os.path.basename(wide_path))[0] + "_with_overlays.mp4")

    # Prefer PNG compositor (supports typewriter and exact font files)
    if HAS_PNG_COMPOSITOR:
        try:
            vw, vh = probe_video_size(Path(wide_path))
        except Exception:
            vw, vh = None, None

        # default font fallback: prefer recipe->subtitles font or first spec's resolved_font_path
        default_font = None
        if isinstance(recipe_subs, dict):
            default_font = recipe_subs.get("font_path") or recipe_subs.get("font")
        if not default_font:
            for s in spec:
                if s.get("resolved_font_path"):
                    default_font = s.get("resolved_font_path")
                    break

        auto_scale_pct = float(recipe_subs.get("scale_pct", 0.0) or 0.0)

        # build PNG overlays and flat_items
        try:
            # build_overlays_for_job expects overlays_spec containing 'font' field (path or name)
            # ensure each overlay has 'font' pointing to resolved path if available, else the font name
            for s in spec:
                # prefer resolved path
                if s.get("resolved_font_path"):
                    s["font"] = s["resolved_font_path"]
                else:
                    s["font"] = s.get("font") or default_font or s.get("font_path")
                # ensure keys the compositor expects
                s.setdefault("stroke_width", int(s.get("stroke_width", 4)))
                s.setdefault("padding", int(s.get("padding", 8)))
                # scale_pct expected as float fraction
                try:
                    s["scale_pct"] = float(s.get("scale_pct", auto_scale_pct or 0.0))
                except Exception:
                    s["scale_pct"] = auto_scale_pct or 0.0

            pngs, flat_items = build_overlays_for_job(Path(wide_path), spec, auto_scale_pct, default_font, keep_temp)
            if not pngs or not flat_items:
                logger.warning("PNG compositor produced no overlays; falling back to overlay_karaoke if available")
            else:
                run_ffmpeg_overlay_cmd(Path(wide_path), pngs, flat_items, Path(out_path))
                logger.info("Applied PNG overlays -> %s", out_path)
                return out_path
        except Exception:
            logger.exception("PNG compositor failed; falling back to overlay_karaoke if available")

    # Fallback: use overlay_karaoke.apply_karaoke_subtitles_with_fallback
    if HAS_OVERLAY_KARAOKE:
        # Convert spec to segments list expected by overlay_karaoke
        segments = []
        for ov in spec:
            seg = {"start": float(ov.get("start", 0.0)), "end": float(ov.get("end", ov.get("start", 0.0) + 3.0)), "text": ov.get("text", "")}
            segments.append(seg)

        # choose font_path and size: prefer per-overlay resolved font if all overlays use same, otherwise recipe->subtitles font_path
        font_path = None
        font_size = int(recipe_subs.get("font_size", 48) or 48)
        # pick a font_path from first overlay with a resolved font
        for ov in spec:
            if ov.get("resolved_font_path"):
                font_path = ov.get("resolved_font_path")
                break
        if not font_path:
            font_path = recipe_subs.get("font_path") or recipe_subs.get("font")

        try:
            apply_karaoke_subtitles_with_fallback(
                media_path=wide_path,
                out_path=out_path,
                segments=segments,
                karaoke_json=None,
                font_path=font_path,
                font_size=font_size,
                base_color=recipe_subs.get("base_color", recipe_subs.get("color", "#FFFFFF")),
                highlight_color=recipe_subs.get("highlight_color", "#FFDD33"),
                force_pillow=True,
                max_words_on_screen=recipe_subs.get("max_words_on_screen", 7),
                window_overlap=recipe_subs.get("window_overlap", 0.3),
            )
            logger.info("Applied Pillow overlays -> %s", out_path)
            return out_path
        except Exception:
            logger.exception("overlay_karaoke fallback failed")

    # If we reach here nothing applied; return original
    logger.warning("No overlay method succeeded; returning original wide input")
    return wide_input