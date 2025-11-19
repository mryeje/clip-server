#!/usr/bin/env python3
"""
postprocess_vertical.py
build=framing_join_wordfallback_v4_cwscale_jumpcut
Features:
- Per-clip horizontal framing (left/right/center/fraction/pixels)
- Word + segment subtitle strategies (segments|words|auto)
- Fallback insertion "(no transcript)"
- Overlay injection (wide skipped or reframed)
- Join groups (concat copy/re-encode)
- Current-word highlight modes:
    highlight_mode = "current-word"
      -> baseline line (primary color) + per-word overlay (highlight color)
    highlight_mode = "current-word-scale"
      -> same + scale animation with ASS \t transforms
- Adjustable highlight scaling & timing:
    highlight_scale (percentage, e.g. 125)
    highlight_in_ms / highlight_out_ms
- Retains legacy \\k karaoke if highlight_mode not set
- Color propagation (primary / highlight / secondary)
- Jump cut auto-framing support (OpenCV-based)
- Diagnostic logging with sentinel build string
"""
from __future__ import annotations
import os
import json
import shlex
import subprocess
import logging
import math
import tempfile
from typing import Dict, List, Any, Optional, Tuple
# Jump cut detection
_HAVE_JUMP_CUT = False
# Import the jump-cut detector we implemented in jump_cut_auto_framing.py.
try:
    from clip_server.jump_cut_auto_framing import find_jump_cuts_opencv
    _HAVE_JUMP_CUT = True
except Exception as e:
    _HAVE_JUMP_CUT = False
    logging.getLogger("clip_server.postprocess_vertical").warning(
        "Jump cut auto-framing requested but module not available. Error details: %s", e
    )
# Auto-framing support
try:
    from clip_server.auto_framing import get_auto_framing_for_recipe, analyze_video_clip_framing
    _HAVE_AUTO_FRAMING = True
except Exception:
    _HAVE_AUTO_FRAMING = False
logger = logging.getLogger("clip_server.postprocess_vertical")
logging.getLogger("clip_server.postprocess_vertical").addHandler(logging.NullHandler())
# -----------------------------------------------------------
# Generic helpers
# -----------------------------------------------------------
def _run_cmd(cmd: List[str], log_path: Optional[str] = None) -> Tuple[int, str, str]:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if log_path:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("STDOUT:\n" + proc.stdout)
            f.write("\nSTDERR:\n" + proc.stderr)
    return proc.returncode, proc.stdout, proc.stderr
def _ffprobe_resolution(path: str) -> Tuple[int, int]:
    cmd = [
        "ffprobe","-v","error",
        "-select_streams","v:0",
        "-show_entries","stream=width,height",
        "-of","csv=p=0:s=x",
        path
    ]
    rc,out,err = _run_cmd(cmd)
    if rc != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {err.strip()}")
    w,h = out.strip().split("x")
    return int(w), int(h)
def _escape_ass_path_for_filter(path: str) -> str:
    p = path.replace("\\","/")
    if ":" in p[:3]:
        p = p.replace(":","\\:",1)
    return p
def _format_ass_time(sec: float) -> str:
    total_cs = int(round(sec*100))
    cs = total_cs % 100
    s  = (total_cs//100) % 60
    m  = (total_cs//6000) % 60
    h  = total_cs//360000
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"
def _ass_color(hexcol: str) -> str:
    h = (hexcol or "#FFFFFF").lstrip("#")
    if len(h)==6:
        r,g,b = h[0:2], h[2:4], h[4:6]
        return f"&H00{b}{g}{r}&"
    return "&H00FFFFFF&"
def _sanitize_ass_text(s: str) -> str:
    if s is None: return ""
    t = str(s).replace("\n"," ").replace("\r"," ")
    return t.replace("{","\\{").replace("}","\\}").replace(",","\\,")
def _compute_pos_y(value, playresy, default_frac=0.78):
    if value is None:
        return int(playresy * default_frac)
    if isinstance(value,(int,float)):
        return int(value)
    val = str(value).strip()
    if val.endswith("%"):
        try:
            return int(playresy * float(val[:-1]) / 100.0)
        except Exception:
            return int(playresy * default_frac)
    try:
        return int(float(val))
    except Exception:
        return int(playresy * default_frac)
def _ensure_trailing_newline(path: str):
    try:
        if not os.path.exists(path): return
        with open(path,"rb") as fh:
            data=fh.read()
        if data and not data.endswith(b"\n"):
            with open(path,"ab") as fa:
                fa.write(b"\n")
    except Exception:
        logger.exception("Failed ensuring newline for %s", path)
def _split_into_n_lines(raw_words: List[str], parts: List[str], n: int=3) -> str:
    if not raw_words: return ""
    if len(raw_words)==1: return parts[0]
    if n<=1: return " ".join(parts)
    counts=[len(w) for w in raw_words]
    total=sum(counts) or 1
    target=max(1,total//n)
    out=[]; cur=[]; acc=0
    for wc,p in zip(counts,parts):
        cur.append(p); acc+=wc
        if acc>=target and len(out)<n-1:
            out.append(" ".join(cur)); cur=[]; acc=0
    if cur: out.append(" ".join(cur))
    if len(out)>n:
        out=out[:n-1]+[" ".join(out[n-1:])]
    return out[0] if len(out)==1 else r"\N".join(out)
# -----------------------------------------------------------
# Alignment
# -----------------------------------------------------------
def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int, video_path: str = None) -> Tuple[int, str]:
    """
    Resolve the horizontal crop offset (x) and alignment mode string, with snapping to left, center, or right.
    """
    raw = (cfg.get("format") or cfg.get("frame_x") or cfg.get("crop_align"))
    if raw is None:
        return (max(0, (in_w - crop_w) // 2), "center(default)")

    # Handle auto mode
    if isinstance(raw, str) and str(raw).strip().lower() == "auto":
        if not _HAVE_AUTO_FRAMING:
            logger.warning("Auto framing requested but auto_framing module not available")
            return (max(0, (in_w - crop_w) // 2), "center(auto_unavailable)")

        if not video_path or not os.path.exists(video_path):
            logger.warning("Auto framing requested but no video path provided - falling back to center")
            return (max(0, (in_w - crop_w) // 2), "center(auto_fallback)")

        try:
            clip_start = cfg.get('clip_start')
            clip_end = cfg.get('clip_end')

            # Default values if not present
            detection_count = 999
            x_pos_val = 0.5

            if clip_start is not None and clip_end is not None:
                # Use clip-specific analysis
                result = analyze_video_clip_framing(
                    video_path,
                    float(clip_start),
                    float(clip_end),
                    target_objects=['person'],
                    confidence_threshold=cfg.get('auto_framing', {}).get('confidence_threshold', 0.3),
                    sample_interval=10
                )
                try:
                    x_pos_val = float(result.get('x_position', 0.5))
                except (ValueError, TypeError):
                    logger.warning("Auto-framing returned non-numeric x_position=%s; using center", result.get('x_position'))
                    x_pos_val = 0.5
                detection_count = result.get('detection_count', 0)
                logger.info("Using clip-specific auto-framing: %s-%s -> %.3f", clip_start, clip_end, x_pos_val)
            else:
                # Fallback to whole-video analysis
                try:
                    auto_pos_candidate = get_auto_framing_for_recipe(video_path, cfg)
                except Exception as e:
                    logger.warning("get_auto_framing_for_recipe failed: %s — defaulting to center", e)
                    auto_pos_candidate = 0.5
                if isinstance(auto_pos_candidate, str):
                    s = auto_pos_candidate.strip().lower()
                    if s in ("left", "l"):
                        x_pos_val = 0.0
                    elif s in ("right", "r"):
                        x_pos_val = 1.0
                    elif s in ("center", "c", "mid", "middle", ""):
                        x_pos_val = 0.5
                    else:
                        try:
                            x_pos_val = float(s)
                        except Exception:
                            logger.warning("get_auto_framing_for_recipe returned non-numeric mode '%s'; defaulting to center", auto_pos_candidate)
                            x_pos_val = 0.5
                elif isinstance(auto_pos_candidate, (int, float)):
                    x_pos_val = float(auto_pos_candidate)
                else:
                    logger.warning("get_auto_framing_for_recipe returned unexpected type %s; defaulting to center", type(auto_pos_candidate).__name__)
                    x_pos_val = 0.5
                detection_count = 999  # "infinite", always snap based on value
                logger.info("Using whole-video auto-framing: %s (interpreted x_pos=%.3f)", repr(auto_pos_candidate), x_pos_val)

            # Snap to left/center/right using the same logic as jump cut segments
            _LEFT_CUTOFF = 0.25
            _RIGHT_CUTOFF = 0.75
            _MIN_DETECTIONS = 20
            if detection_count < _MIN_DETECTIONS:
                snapped = 0.5
                logger.info("Auto-framing: low detections (%d < %d), forcing center despite x_pos=%.3f",
                            detection_count, _MIN_DETECTIONS, x_pos_val)
            elif x_pos_val < _LEFT_CUTOFF:
                snapped = 0.0
            elif x_pos_val > _RIGHT_CUTOFF:
                snapped = 1.0
            else:
                snapped = 0.5
            if snapped != x_pos_val:
                logger.info("Auto-framing: snapping x_pos %.3f -> %.3f (left/center/right bucket)", x_pos_val, snapped)
            x_pos_val = snapped

            move = max(0, in_w - crop_w)
            x_offset = int(round(move * x_pos_val))
            align_mode = f"auto(pos={x_pos_val:.3f})"
            logger.info("Auto framing: detected position %.3f -> x_offset %d", x_pos_val, x_offset)
            return (x_offset, align_mode)

        except Exception as e:
            logger.error("Auto framing failed: %s - falling back to center", e)
            return (max(0, (in_w - crop_w) // 2), "center(auto_error)")

    # Existing logic for other modes
    if isinstance(raw, (int, float)):
        val = float(raw)
        if 0 <= val <= 1:
            move = max(0, in_w - crop_w)
            return (int(round(move * val)), f"fraction:{val}")
        x = int(round(val))
        return (max(0, min(x, in_w - crop_w)), f"pixels:{x}")
    s = str(raw).strip().lower()
    if s in ("left", "l"): return (0, "left")
    if s in ("right", "r"): return (max(0, in_w - crop_w), "right")
    if s in ("center", "c", "mid", "middle", ""): return (max(0, (in_w - crop_w) // 2), "center")
    if s.endswith("%"):
        try:
            pct = float(s[:-1])
            frac = max(0, min(pct / 100.0, 1))
            move = max(0, in_w - crop_w)
            return (int(round(move * frac)), f"percent:{pct}")
        except Exception:
            return (max(0, (in_w - crop_w) // 2), f"center(fallback:{s})")
    try:
        val = float(s)
        if 0 <= val <= 1:
            move = max(0, in_w - crop_w)
            return (int(round(move * val)), f"fraction:{val}")
        x = int(round(val))
        return (max(0, min(x, in_w - crop_w)), f"pixels:{x}")
    except Exception:
        return (max(0, (in_w - crop_w) // 2), f"center(fallback:{raw})")
def _append_overlays_to_ass(ass_path: str, recipe: dict, style: dict):
    overlays = recipe.get("overlay_queue") or recipe.get("overlays") or []
    if not overlays: return
    try:
        with open(ass_path,"r",encoding="utf-8") as fh: txt=fh.read()
    except Exception:
        logger.exception("Cannot read ASS for overlay append"); return
    styles_idx=txt.find("[V4+ Styles]")
    events_idx=txt.find("\n[Events]", styles_idx if styles_idx!=-1 else 0)
    style_lines=[]
    for i,ov in enumerate(overlays,1):
        if not isinstance(ov,dict): continue
        name=f"WOverlay{i}"
        font=os.path.splitext(os.path.basename(str(ov.get("font") or style.get("font","Arial"))))[0]
        fs=int(ov.get("font_size") or ov.get("fontsize") or style.get("font_size",48))
        primary=_ass_color(ov.get("color") or style.get("color","#FFFFFF"))
        secondary=_ass_color(ov.get("secondary_color") or style.get("secondary_color","#FFDD33"))
        outline=_ass_color(ov.get("outline_color") or style.get("outline_color","#000000"))
        back=_ass_color(ov.get("back_color") or style.get("back_color","#00000000"))
        outline_w=int(ov.get("stroke_width") or ov.get("bord") or style.get("outline",4))
        shadow=int(ov.get("shadow") or style.get("shadow",2))
        alignment=int(style.get("alignment",2))
        margin_v=int(style.get("margin_v",60))
        style_lines.append(
            f"Style: {name},{font},{fs},{primary},{secondary},{outline},{back},0,0,0,0,100,100,0,0,1,{outline_w},{shadow},{alignment},20,20,{margin_v},1\n"
        )
    if styles_idx!=-1 and events_idx!=-1:
        fmt_pos=txt.find("\nFormat:", styles_idx, events_idx)
        if fmt_pos!=-1:
            nl=txt.find("\n", fmt_pos+1)
            insert_at=nl+1 if nl!=-1 and nl<events_idx else events_idx
        else:
            insert_at=events_idx
        txt=txt[:insert_at]+"".join(style_lines)+txt[insert_at:]
        with open(ass_path,"w",encoding="utf-8") as fh: fh.write(txt)
    _ensure_trailing_newline(ass_path)
    try:
        with open(ass_path,"a",encoding="utf-8") as fh:
            for i,ov in enumerate(overlays,1):
                if not isinstance(ov,dict): continue
                name=f"WOverlay{i}"
                start=float(ov.get("start",0.0)); end=float(ov.get("end",start+5))
                xexpr=ov.get("x","(main_w-overlay_w)/2")
                yexpr=ov.get("y","40")
                tags=[]
                if ov.get("font"): tags.append(f"\\fn{os.path.splitext(os.path.basename(str(ov.get('font'))))[0]}")
                if ov.get("font_size"): tags.append(f"\\fs{int(ov.get('font_size'))}")
                if ov.get("color"): tags.append(f"\\c{_ass_color(ov.get('color'))}")
                tags.append("\\an5")
                tags.append(f"\\pos({xexpr},{yexpr})")
                raw=_sanitize_ass_text(ov.get("text") or "")
                fh.write(f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},{name},,0,0,0,,{{{''.join(tags)}}}{raw}\n")
    except Exception:
        logger.exception("Failed writing wide overlay dialogues")
def render_wide_overlay(media_path: str, karaoke_json_path: str, out_path: str,
                        style: dict, tmp_dir: Optional[str]=None, overwrite: bool=True,
                        recipe: Optional[dict]=None) -> str:
    if tmp_dir is None:
        tmp_dir=os.path.dirname(out_path) or "."
    with open(karaoke_json_path,"r",encoding="utf-8") as fh:
        karaoke_json=json.load(fh)
    ass_path=os.path.join(tmp_dir,"wide_overlay.ass")
    _make_full_karaoke_ass(karaoke_json, ass_path, style)
    if recipe and not recipe.get("_skip_overlays_due_to_reframe"):
        try:
            _append_overlays_to_ass(ass_path, recipe, style)
        except Exception:
            logger.exception("Wide overlay append failed")
    ass_filter=_escape_ass_path_for_filter(ass_path)
    cmd=["ffmpeg","-y" if overwrite else "-n","-i",media_path,
         "-vf",f"ass='{ass_filter}'",
         "-c:v","libx264","-crf","18","-preset","fast",
         "-c:a","aac","-b:a","128k", out_path]
    rc,out,err=_run_cmd(cmd)
    if rc!=0 or not os.path.exists(out_path):
        raise RuntimeError(f"Wide overlay burn failed: {err.strip() if err else 'unknown'}")
    return out_path
# -----------------------------------------------------------
# Full-video ASS (legacy \k)
# -----------------------------------------------------------
def _make_full_karaoke_ass(karaoke_json: dict, ass_path: str, style: dict):
    segs=karaoke_json.get("segments",[]) if karaoke_json else []
    x=style.get("playresx",1920); y=style.get("playresy",1080)
    with open(ass_path,"w",encoding="utf-8") as fh:
        fh.write("[Script Info]\nScriptType: v4.00+\n")
        fh.write(f"PlayResX: {x}\nPlayResY: {y}\n\n[V4+ Styles]\n")
        fh.write("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                 "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                 "Alignment, MarginL, MarginR, MarginV, Encoding\n")
        font=style.get("font","Arial")
        fs=int(style.get("font_size",48))
        primary=_ass_color(style.get("color","#FFFFFF"))
        secondary=_ass_color(style.get("highlight_color", style.get("secondary_color","#FFDD33")))
        outline=_ass_color(style.get("outline_color","#000000"))
        back=_ass_color(style.get("back_color","#00000000"))
        outline_w=int(style.get("outline",4))
        bold=1 if style.get("bold") else 0
        italic=1 if style.get("italic") else 0
        shadow=int(style.get("shadow",2))
        alignment=int(style.get("alignment",2))
        margin_v=int(style.get("margin_v",60))
        fh.write(f"Style: Default,{font},{fs},{primary},{secondary},{outline},{back},{bold},{italic},0,0,100,100,0,0,1,{outline_w},{shadow},{alignment},20,20,{margin_v},1\n\n")
        fh.write("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
        pos_x=int(x/2); pos_y=_compute_pos_y(style.get("vertical_pos"), y)
        for seg in segs:
            ss=float(seg.get("start",0.0)); ee=float(seg.get("end",ss))
            words=seg.get("words") or []
            if not words:
                txt=_sanitize_ass_text(seg.get("text",""))
                fh.write(f"Dialogue: 0,{_format_ass_time(ss)},{_format_ass_time(ee)},Default,,0,0,0,,{{\\pos({pos_x},{pos_y})\\an5}}{txt}\n")
                continue
            raw=[]; parts=[]
            for w in words:
                wt=(w.get("word") or w.get("text") or "").strip()
                if not wt: continue
                ws=float(w.get("start",ss)); we=float(w.get("end",ws))
                dur_cs=max(1,int(round((we-ws)*100)))
                raw.append(wt)
                parts.append(f"{{\\k{dur_cs}}}{_sanitize_ass_text(wt)}")
            body=_split_into_n_lines(raw,parts,3)
            fh.write(f"Dialogue: 0,{_format_ass_time(ss)},{_format_ass_time(ee)},Default,,0,0,0,,{{\\pos({pos_x},{pos_y})\\an5}}{body}\n")
# -----------------------------------------------------------
# Current-word / overlay karaoke (clip)
# -----------------------------------------------------------
def _make_clip_karaoke_ass(
    karaoke_json: dict,
    out_path: str,
    style: dict,
    clip_start: float,
    clip_end: float
):
    """
    build=current_word_pop_v2_sliding_window
    highlight_mode:
      - "current-word-pop"  : Only the CURRENT word gets highlight_color + scale pop + optional thicker border.
                               NOW WITH SLIDING WINDOW - shows only N words at a time (configurable via word_window_size)
      - (unset / other)     : Legacy behavior (segment \\k karaoke or plain lines).
    Keys used for pop mode:
      highlight_color, color
      highlight_scale (percentage, e.g. 135)
      highlight_in_ms, highlight_out_ms
      highlight_border (optional, overrides outline just for highlighted word)
      word_wrap_chars, max_line_duration
      word_window_size (NEW: number of words to show at once, default 5)
    Implementation:
      Produces one Dialogue line *per word* (covering that word's time window)
      containing only a sliding window of words centered on the current word:
        - Past/future words in window: base color
        - Current word: highlight color + scale animation + (optional) border override
        - Words outside window: not shown at all
      This reduces screen real estate dramatically.
    """
    logger.info("LOADED NEW _make_clip_karaoke_ass build=current_word_pop_v2_sliding_window window=%.2f->%.2f highlight_mode=%s",
                clip_start, clip_end, style.get("highlight_mode"))
    segs = karaoke_json.get("segments", []) if karaoke_json else []
    highlight_mode = (style.get("highlight_mode") or "").lower()
    playresx = style.get("playresx", 1080)
    playresy = style.get("playresy", 1920)
    # Base style components
    font          = style.get("font", "Arial")
    fs            = int(style.get("font_size", 56))
    primary_hex   = style.get("color", "#FFFFFF")
    highlight_hex= style.get("highlight_color", style.get("secondary_color", "#FFDD33"))
    outline_hex   = style.get("outline_color", "#000000")
    back_hex      = style.get("back_color", "#00000000")
    outline_w     = int(style.get("outline", 4))
    bold          = 1 if style.get("bold") else 0
    italic        = 1 if style.get("italic") else 0
    shadow        = int(style.get("shadow", 2))
    margin_v      = int(style.get("margin_v", 120))
    alignment     = int(style.get("alignment", 5))
    # Converted ASS colors
    primary   = _ass_color(primary_hex)
    highlight = _ass_color(highlight_hex)
    outline   = _ass_color(outline_hex)
    back      = _ass_color(back_hex)
    # Pop config
    wrap_chars          = int(style.get("word_wrap_chars", 40))
    max_line_duration = float(style.get("max_line_duration", 2.5))
    highlight_scale   = float(style.get("highlight_scale", 110.0))
    highlight_in_ms   = int(style.get("highlight_in_ms", 90))
    highlight_out_ms  = int(style.get("highlight_out_ms", 90))
    highlight_border  = style.get("highlight_border")  # optional (int)
    word_window_size  = int(style.get("word_window_size", 5))  # NEW: sliding window size
    segment_tolerance = float(style.get("segment_tolerance", 0.25))
    strategy          = (style.get("clip_subtitle_strategy") or "auto").lower()
    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {playresx}",
        f"PlayResY: {playresy}",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{fs},{primary},{highlight},{outline},{back},{bold},{italic},0,0,100,100,0,0,1,{outline_w},{shadow},{alignment},20,20,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    lines: List[str] = []

    def _center_pos():
        return (int(playresx / 2), _compute_pos_y(style.get("vertical_pos"), playresy))
    
    # ------------- CURRENT WORD POP MODE WITH SLIDING WINDOW -------------
    if highlight_mode == "current-word-pop":
        # Flatten words that intersect the clip window
        flat = []
        for seg in segs:
            for w in seg.get("words") or []:
                try:
                    ws = float(w.get("start", 0)); we = float(w.get("end", ws))
                except Exception:
                    continue
                if we < clip_start or ws > clip_end:
                    continue
                mid = (ws + we)/2
                if not (clip_start <= mid <= clip_end or (ws <= clip_end and we >= clip_start)):
                    continue
                txt = w.get("word") or w.get("text")
                if txt:
                    flat.append({"start": max(ws, clip_start), "end": min(we, clip_end), "text": txt})
        flat.sort(key=lambda d: d["start"])
        if not flat:
            logger.warning("No words for current-word-pop window %.2f->%.2f", clip_start, clip_end)
        else:
            # Group into lines by char count / duration
            groups = []
            cur = []
            cur_start = None
            last_end = None
            chars = 0
            for w in flat:
                if cur_start is None:
                    cur_start = w["start"]
                proposed = chars + len(w["text"]) + (1 if chars else 0)
                dur = w["end"] - cur_start
                if proposed > wrap_chars or dur > max_line_duration:
                    if cur:
                        groups.append((cur_start, last_end, list(cur)))
                    cur = []
                    cur_start = w["start"]
                    last_end = None
                    chars = 0
                cur.append(w)
                last_end = w["end"]
                chars += len(w["text"]) + (1 if chars else 0)
            if cur:
                groups.append((cur_start, last_end, cur))
            bx, by = _center_pos()
            
            # Build per-word Dialogue lines with SLIDING WINDOW
            for (gs, ge, words) in groups:
                if not words:
                    continue
                tokens = [ _sanitize_ass_text(w["text"]) for w in words ]
                # For each word produce a line active only during that word
                for idx, wd in enumerate(words):
                    ws_rel = wd["start"] - clip_start
                    we_rel = wd["end"] - clip_start
                    word_dur = max(0.01, wd["end"] - wd["start"])
                    
                    # CRITICAL FIX: Ensure no overlap with next word's dialogue
                    # Each dialogue should end EXACTLY when the next word starts
                    if idx < len(words) - 1:
                        # End this dialogue at the exact start of next word (no gap, no overlap)
                        we_rel = words[idx + 1]["start"] - clip_start
                        # Recalculate word_dur based on extended end time
                        word_dur = we_rel - ws_rel
                    
                    # SLIDING WINDOW: Calculate which words to show
                    half_window = word_window_size // 2
                    start_idx = max(0, idx - half_window)
                    end_idx = min(len(tokens), idx + half_window + 1)
                    
                    # Adjust window if we're at the edges to maintain window_size words when possible
                    if end_idx - start_idx < word_window_size:
                        if start_idx == 0:
                            end_idx = min(len(tokens), word_window_size)
                        elif end_idx == len(tokens):
                            start_idx = max(0, len(tokens) - word_window_size)
                    
                    # Build text where only tokens in window are shown
                    out_parts = []
                    for j in range(start_idx, end_idx):
                        tok = tokens[j]
                        if j == idx:
                            # Animated highlight for current word
                            anim_in  = min(highlight_in_ms/1000.0, word_dur/2)
                            anim_out_start = max(0.0, word_dur - highlight_out_ms/1000.0)
                            # Build highlight token
                            border_tag_start = f"\\bord{int(highlight_border)}" if highlight_border else ""
                            border_tag_end   = f"\\bord{outline_w}" if highlight_border else ""
                            # Start at scale 100
                            part = "{"
                            part += f"\\c{highlight}{border_tag_start}\\fscx100\\fscy100"
                            if anim_in > 0:
                                # Animation timing in milliseconds for ASS \t tag
                                anim_in_ms = int(anim_in * 1000)
                                part += f"\\t(0,{anim_in_ms},\\fscx{int(highlight_scale)}\\fscy{int(highlight_scale)})"
                            if anim_out_start > anim_in:
                                # Animate back to 100 near end
                                anim_out_start_ms = int(anim_out_start * 1000)
                                word_dur_ms = int(word_dur * 1000)
                                part += f"\\t({anim_out_start_ms},{word_dur_ms},\\fscx100\\fscy100{border_tag_end})"
                            part += "}" + tok + "{"
                            # Revert color + border + scale
                            part += f"\\c{primary}\\fscx100\\fscy100"
                            if highlight_border:
                                part += f"\\bord{outline_w}"
                            part += "}"
                            out_parts.append(part)
                        else:
                            # Non-current words in window: show in base color
                            out_parts.append(tok)
                    
                    line_text = " ".join(out_parts)
                    lines.append(
                        f"Dialogue: 0,{_format_ass_time(ws_rel)},{_format_ass_time(we_rel)},Default,,0,0,0,,{{\\pos({bx},{by})\\an5}}{line_text}"
                    )
        
        if not lines:
            logger.info("No transcript for this segment, skipping Dialogue line.")
        
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(header + lines) + "\n")
        logger.info("ASS DEBUG (current-word-pop-sliding) %s Dialogue lines=%d word_window_size=%d",
                    out_path, sum(1 for l in lines if l.startswith("Dialogue:")), word_window_size)
        return
    
    # ------------- LEGACY PATH (if highlight_mode not 'current-word-pop') -------------
    # Segment-based \\k karaoke for intersection
    bx, by = _center_pos()
    seg_lines = 0
    for seg in segs:
        try:
            ss = float(seg.get("start", 0)); ee = float(seg.get("end", ss))
        except Exception:
            continue
        if (ee + segment_tolerance) < clip_start or (ss - segment_tolerance) > clip_end:
            continue
        s = max(ss, clip_start); e = min(ee, clip_end)
        if e <= s:
            continue
        words = seg.get("words") or []
        if not words:
            raw = _sanitize_ass_text(seg.get("text",""))
            if raw:
                lines.append(f"Dialogue: 0,{_format_ass_time(s-clip_start)},{_format_ass_time(e-clip_start)},Default,,0,0,0,,{{\\pos({bx},{by})\\an5}}{raw}")
                seg_lines += 1
            continue
        raw_words = []
        parts = []
        for w in words:
            wt = (w.get("word") or w.get("text") or "").strip()
            if not wt: continue
            ws = float(w.get("start", ss)); we = float(w.get("end", ws))
            if we < clip_start or ws > clip_end: continue
            raw_words.append(wt)
            dur_cs = max(1, int(round((we-ws)*100)))
            parts.append(f"{{\\k{dur_cs}}}{_sanitize_ass_text(wt)}")
        if parts:
            body = _split_into_n_lines(raw_words, parts, 3)
            lines.append(f"Dialogue: 0,{_format_ass_time(s-clip_start)},{_format_ass_time(e-clip_start)},Default,,0,0,0,,{{\\pos({bx},{by})\\an5}}{body}")
            seg_lines += 1
    
    if not lines:
        logger.info("No transcript for this segment, skipping Dialogue line.")
    
    with open(out_path,"w",encoding="utf-8") as fh:
        fh.write("\n".join(header + lines) + "\n")
    logger.info("ASS DEBUG (legacy or fallback) %s Dialogue lines=%d", out_path,
                sum(1 for l in lines if l.startswith("Dialogue:")))
# -----------------------------------------------------------
# Overlay injection for vertical clips
# -----------------------------------------------------------
def _append_clip_overlays_to_ass(ass_path: str, overlay_list: list, style: dict,
                                 playresx: int, playresy: int):
    if not overlay_list: return
    try:
        with open(ass_path,"r",encoding="utf-8") as fh: txt=fh.read()
        styles_idx=txt.find("[V4+ Styles]")
        events_idx=txt.find("\n[Events]", styles_idx if styles_idx!=-1 else 0)
        default_fs=int(style.get("font_size",48))
        style_lines=[]
        def name_from_font(val):
            if not val: return None
            try: return os.path.splitext(os.path.basename(str(val)))[0]
            except Exception: return None
        for i,ov in enumerate(overlay_list,1):
            if not isinstance(ov,dict): continue
            sname=f"Overlay{i}"
            fam=name_from_font(ov.get("font")) or name_from_font(style.get("font")) or "Arial"
            fs=int(ov.get("font_size") or ov.get("fontsize") or default_fs)
            primary=_ass_color(ov.get("color") or style.get("color","#FFFFFF"))
            secondary=_ass_color(ov.get("secondary_color") or style.get("secondary_color","#FFDD33"))
            outline=_ass_color(ov.get("outline_color") or style.get("outline_color","#000000"))
            back=_ass_color(ov.get("back_color") or style.get("back_color","#00000000"))
            outline_w=int(ov.get("stroke_width") or ov.get("bord") or style.get("outline",4))
            shadow=int(ov.get("shadow") or style.get("shadow",2))
            alignment=int(style.get("alignment",5))
            margin_v=int(style.get("margin_v",10))
            style_lines.append(
                f"Style: {sname},{fam},{fs},{primary},{secondary},{outline},{back},0,0,0,0,100,100,0,0,1,{outline_w},{shadow},{alignment},20,20,{margin_v},1\n"
            )
        if styles_idx!=-1 and events_idx!=-1:
            fmt=txt.find("\nFormat:", styles_idx, events_idx)
            if fmt!=-1:
                nl=txt.find("\n", fmt+1)
                insert_at=nl+1 if nl!=-1 and nl<events_idx else events_idx
            else:
                insert_at=events_idx
            txt=txt[:insert_at]+"".join(style_lines)+txt[insert_at:]
            with open(ass_path,"w",encoding="utf-8") as fh: fh.write(txt)
        _ensure_trailing_newline(ass_path)
        with open(ass_path,"a",encoding="utf-8") as fh:
            for i,ov in enumerate(overlay_list,1):
                if not isinstance(ov,dict): continue
                start=float(ov.get("start",0)); end=float(ov.get("end",start+5))
                x=_overlay_pos_x_from_value(ov.get("x"), playresx)
                y=_compute_pos_y(ov.get("y"), playresy, 0.08)
                tags=["\\an5", f"\\pos({x},{y})"]
                if ov.get("font_size"): tags.append(f"\\fs{int(ov.get('font_size'))}")
                if ov.get("color"): tags.append(f"\\c{_ass_color(ov.get('color'))}")
                effect=str(ov.get("effect","")).lower()
                raw=_sanitize_ass_text(ov.get("text") or ov.get("title") or "")
                if not raw: continue
                if effect=="typewriter":
                    text=raw; total=len(text); total_dur=max(0.01,end-start)
                    speed=float(ov.get("speed",25))
                    frames=min(int(math.ceil(total_dur*speed)),200)
                    step=max(1,int(math.ceil(total/frames)))
                    produced=0; idxc=0
                    while idxc<total:
                        idxc=min(total, idxc+step)
                        slice_text=text[:idxc]
                        t0=start + produced*(total_dur/frames)
                        t1=end if produced==frames-1 else (start + (produced+1)*(total_dur/frames))
                        fh.write(f"Dialogue: 0,{_format_ass_time(t0)},{_format_ass_time(t1)},Overlay{i},,0,0,0,,{{{''.join(tags)}}}{slice_text}\n")
                        produced+=1
                else:
                    fh.write(f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},Overlay{i},,0,0,0,,{{{''.join(tags)}}}{raw}\n")
        ov_count=sum(1 for l in open(ass_path,"r",encoding="utf-8") if l.startswith("Dialogue:") and "Overlay" in l)
        logger.info("ASS DEBUG (overlay injection) %s overlay_dialogue_lines=%d", ass_path, ov_count)
    except Exception:
        logger.exception("Overlay injection failed")
def _overlay_pos_x_from_value(xval, playresx):
    if xval is None: return playresx//2
    if isinstance(xval,(int,float)): return int(xval)
    s=str(xval).lower()
    if "center" in s or "main_w" in s or "overlay_w" in s or "/" in s:
        return playresx//2
    try: return int(float(s))
    except Exception: return playresx//2
    
def _generate_boundary_preview(clip_id: str, start_s: float, end_s: float, 
                                alt_start: Optional[float], alt_end: Optional[float],
                                transcript: dict, output_path: str):
    """
    Generate ASCII art preview of clip boundaries.
    Shows primary vs alternative boundaries with transcript context.
    """
    try:
        # Get transcript text around boundaries
        segments = transcript.get("segments", [])
        
        # Find segments in range (extended view)
        preview_start = start_s - 10
        preview_end = max(end_s, alt_end if alt_end else end_s) + 10
        
        context_text = []
        for seg in segments:
            seg_start = float(seg.get("start", 0))
            seg_end = float(seg.get("end", 0))
            
            if seg_end >= preview_start and seg_start <= preview_end:
                text = seg.get("text", "").strip()
                context_text.append(f"[{seg_start:.1f}s] {text}")
        
        # Build visual timeline
        timeline_width = 60
        duration = preview_end - preview_start
        
        def time_to_pos(t: float) -> int:
            return int(((t - preview_start) / duration) * timeline_width)
        
        primary_start_pos = time_to_pos(start_s)
        primary_end_pos = time_to_pos(end_s)
        
        # Build timeline string
        timeline = ['-'] * timeline_width
        for i in range(primary_start_pos, primary_end_pos):
            if 0 <= i < timeline_width:
                timeline[i] = '='
        
        if alt_start and alt_end:
            alt_start_pos = time_to_pos(alt_start)
            alt_end_pos = time_to_pos(alt_end)
            for i in range(alt_start_pos, alt_end_pos):
                if 0 <= i < timeline_width:
                    if timeline[i] == '=':
                        timeline[i] = '#'  # Overlap
                    else:
                        timeline[i] = '~'  # Alt only
        
        # Generate output
        preview = []
        preview.append(f"{'─' * 60}")
        preview.append(f"Clip Preview: {clip_id}")
        preview.append(f"{'─' * 60}")
        preview.append(f"Timeline: {preview_start:.1f}s → {preview_end:.1f}s")
        preview.append("")
        preview.append(f"{''.join(timeline)}")
        preview.append(f"{'=' * 10} Primary [{start_s:.1f}s - {end_s:.1f}s]")
        if alt_start and alt_end:
            preview.append(f"{'~' * 10} Alt [{alt_start:.1f}s - {alt_end:.1f}s]")
            preview.append(f"{'#' * 10} Overlap")
        preview.append("")
        preview.append("Transcript Context:")
        for line in context_text[:10]:
            preview.append(f"  {line}")
        preview.append(f"{'─' * 60}")
        
        # Write to file
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(preview))
        
        logger.info(f"Generated boundary preview: {output_path}")
        return '\n'.join(preview)
        
    except Exception as e:
        logger.exception(f"Failed to generate boundary preview: {e}")
        return None    

# -----------------------------------------------------------
# Vertical clip processing
# -----------------------------------------------------------
def process_vertical_clips(input_video_path: str, recipe: Dict[str, Any], processed_dir: str,
                           tmp_dir: Optional[str]=None, overwrite: bool=False,
                           karaoke_json_path: Optional[str]=None) -> Dict[str, Any]:
    """
    Process vertical clips with proper job-specific output directories.
    FIXED: Removed duplicate code and moved manifest return to END of function.
    """
     # ========== ADD THIS DEBUG BLOCK ==========
    logger.info("🔍 DEBUG RAW RECIPE TYPE: %s", type(recipe))
    logger.info("🔍 DEBUG RAW RECIPE KEYS: %s", list(recipe.keys()) if isinstance(recipe, dict) else "NOT A DICT")
    if isinstance(recipe, dict):
        logger.info("🔍 DEBUG HAS 'recipe' KEY: %s", "recipe" in recipe)
        logger.info("🔍 DEBUG HAS 'subtitles' KEY: %s", "subtitles" in recipe)
        if "recipe" in recipe:
            logger.info("🔍 DEBUG recipe['recipe'] KEYS: %s", list(recipe["recipe"].keys()))
            logger.info("🔍 DEBUG recipe['recipe']['subtitles']: %s", recipe["recipe"].get("subtitles"))
        if "subtitles" in recipe:
            logger.info("🔍 DEBUG recipe['subtitles']: %s", recipe.get("subtitles"))
    # ========== END DEBUG BLOCK ==========
    
    logger.info("postprocess_vertical: per-clip alignment pipeline start (build=framing_join_wordfallback_v4_cwscale_jumpcut)")
    logger.info("Output directory (job-specific): %s", processed_dir)
    
    if tmp_dir is None:
        tmp_dir = os.path.dirname(input_video_path) or "."
    
    # CRITICAL: processed_dir is already job-specific, just ensure it exists
    os.makedirs(processed_dir, exist_ok=True)
    
    # Get video resolution and compute crop parameters
    in_w, in_h = _ffprobe_resolution(input_video_path)
    vertical_cfg_global = recipe.get("vertical", {}) or {}
    tgt = vertical_cfg_global.get("target", {"w": 1080, "h": 1920})
    tw = int(tgt.get("w", 1080))
    th = int(tgt.get("h", 1920))
    aspect = tw / th
    crop_h = in_h
    crop_w = int(round(crop_h * aspect))
    if crop_w > in_w:
        crop_w = in_w
        crop_h = int(round(crop_w / aspect))
    y = max(0, (in_h - crop_h) // 2)
    
    #Resolve global alignment removed to stop wides
    vcfg_for_global = dict(vertical_cfg_global) if isinstance(vertical_cfg_global, dict) else {}
    if ("format" not in vcfg_for_global or vcfg_for_global.get("format") in (None, "")) and vcfg_for_global.get("auto_framing"):
        vcfg_for_global["format"] = "auto"
        logger.debug("Global vertical config contains auto_framing but no format; treating as format='auto' for global framing.")
    
    global_x, global_align = _resolve_horizontal_alignment(vcfg_for_global, in_w, crop_w, input_video_path)
    logger.info("Global vertical crop baseline: crop_w=%d crop_h=%d x=%d y=%d target=%dx%d alignment=%s",
                crop_w, crop_h, global_x, y, tw, th, global_align)
    
    # Load karaoke JSON if available
    karaoke_json = None
    if karaoke_json_path and os.path.exists(karaoke_json_path):
        with open(karaoke_json_path, "r", encoding="utf-8") as fh:
            karaoke_json = json.load(fh)
        logger.info("Loaded karaoke JSON (%d bytes)", os.path.getsize(karaoke_json_path))
    
    # Get clips to process
    raw_clips = recipe.get("clips", []) or [{"id": "full", "start": 0, "end": None}]
    clips_out = []

    def _parse_t(ts):
        """Parse time value (float, int, or HH:MM:SS string)"""
        if ts is None:
            return 0.0
        if isinstance(ts, (int, float)):
            return float(ts)
        s = str(ts).strip()
        if ":" in s:
            parts = list(reversed([p.strip() for p in s.split(":")]))
            mul = 1.0
            total = 0.0
            for p in parts:
                total += float(p) * mul
                mul *= 60.0
            return total
        return float(s)

    # =============================================================================
    # MAIN CLIP PROCESSING LOOP
    # =============================================================================
    for idx, item in enumerate(raw_clips, 1):
        clip_id = item.get("id") or f"clip_{idx}"
        start_s = _parse_t(item.get("start", 0))
        end_raw = item.get("end")
        end_s = _parse_t(end_raw) if end_raw is not None else None

        if end_s is None:
            try:
                cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                       "-of", "default=noprint_wrappers=1:nokey=1", input_video_path]
                rc, out, err = _run_cmd(cmd)
                end_s = float(out.strip()) if rc == 0 else start_s + 30.0
            except Exception:
                end_s = start_s + 30.0

        # ========== DETECT VIDEO TYPE ==========
        def is_boundary_timestamp(timestamp: float) -> bool:
            """Detect if timestamp is from context endpoint (live stream)."""
            if abs(timestamp - round(timestamp)) < 0.001:
                return False  # Round number = standard video
            decimal_part = timestamp - int(timestamp)
            decimal_str = f"{decimal_part:.6f}".lstrip('0').lstrip('.')
            return len(decimal_str) >= 2

        is_live_stream = (
            is_boundary_timestamp(start_s) and 
            is_boundary_timestamp(end_s)
        )

        if is_live_stream:
            # ========== LIVE STREAM: Apply sentence completion ==========
            logger.info("Clip %s: LIVE STREAM (%.3f - %.3f), applying sentence completion", 
                       clip_id, start_s, end_s)
            
            # Flatten words from transcript
            words = []
            if karaoke_json:
                for seg in karaoke_json.get("segments", []):
                    words.extend(seg.get('words', []))
                words.sort(key=lambda w: float(w['start']))
            
            if words:
                # Find last word before end_s
                last_word_in_clip = None
                last_word_idx = -1
                for word_idx, word in enumerate(words):
                    if float(word['end']) <= end_s:
                        last_word_in_clip = word
                        last_word_idx = word_idx
                
                if last_word_in_clip:
                    word_text = last_word_in_clip.get('word', '').strip()
                    clip_duration = end_s - start_s
                    
                    # CRITICAL: Enforce minimum duration (25s)
                    MIN_CLIP_DURATION = 25.0
                    
                    # CRITICAL: If clip is too short even with extension, move start earlier
                    if clip_duration < MIN_CLIP_DURATION:
                        max_extension = 12.0  # Assume we can extend ~12s forward
                        projected_duration = clip_duration + max_extension
                        
                        if projected_duration < MIN_CLIP_DURATION:
                            # Even with extension won't reach minimum - move start back
                            shortfall = MIN_CLIP_DURATION - projected_duration
                            new_start = max(0, start_s - shortfall - 2.0)  # Add 2s buffer
                            
                            logger.info("Clip too short even with extension - moving start %.2fs → %.2fs (%.1fs earlier)",
                                       start_s, new_start, start_s - new_start)
                            start_s = new_start
                            clip_duration = end_s - start_s
                    
                    if clip_duration < MIN_CLIP_DURATION:
                        logger.info("Clip duration %.2fs < minimum %.2fs - forcing extension despite punctuation", 
                                   clip_duration, MIN_CLIP_DURATION)
                        needs_extension = True
                    elif not word_text.endswith(('.', '?', '!')):
                        logger.info("Last word '%s' at %.2f incomplete - starting smart extension", 
                                   word_text, last_word_in_clip['end'])
                        needs_extension = True
                    else:
                        logger.info("Last word '%s' has punctuation and duration %.2fs >= minimum - no extension needed", 
                                   word_text, clip_duration)
                        needs_extension = False
                    
                    if needs_extension:
                        original_end = end_s
                        words_extended = 0
                        max_words = 40  # Increased from 20
                        
                        filler_words = ['you', 'know', 'i', 'mean', 'like', 'uh', 'um', 'er', 'ah', 'well']
                        sentence_starters = [
                            'now', 'next', 'so', 'alright', 'okay', 'anyway',
                            'moving', 'let\'s', 'another', 'thank', 'that\'s', 'all'
                        ]
                        
                        for i in range(last_word_idx + 1, min(last_word_idx + max_words + 20, len(words))):
                            next_word = words[i]
                            next_start = float(next_word['start'])
                            next_end = float(next_word['end'])
                            next_text = next_word.get('word', '').strip()
                            next_lower = next_text.lower().strip('.,!?')
                            
                            # Get previous word for context
                            prev_word = words[i - 1]
                            prev_text = prev_word.get('word', '').strip()
                            pause = next_start - float(prev_word['end'])
                            
                            # Check current duration
                            current_duration = next_end - start_s
                            
                            # Skip fillers (don't count against limit)
                            is_filler = next_lower in filler_words
                            
                            # ALWAYS extend the clip first
                            end_s = next_end
                            
                            if is_filler:
                                logger.info("  Filler: '%s' (not counted)", next_text)
                            else:
                                words_extended += 1
                                logger.info("  +word[%d]: '%s' (%.2fs, pause: %.2fs)", 
                                           words_extended, next_text, next_end, pause)
                            
                            # ========== STOP CONDITIONS (PRIORITY ORDER) ==========

                            # PRIORITY 1: Check if we've met minimum duration FIRST
                            if current_duration < MIN_CLIP_DURATION:
                                # Haven't met minimum yet - MUST continue
                                continue

                            # We've met minimum - now check for natural stops

                            # PRIORITY 2: Long pause (higher priority - indicates speaker change)
                            if pause > 2.0:
                                logger.info("⚠ Stopped: long pause (%.1fs) after meeting minimum duration", pause)
                                break

                            # PRIORITY 2.5: Host transition phrases (new Q&A starting)
                            next_text_lower = next_text.lower()
                            transition_phrases = [
                                'what else', 'what do you got', 'what\'s next', 'next question',
                                'the next question', 'moving on', 'another question',
                                'what about', 'let\'s talk about', 'next we\'ll', 'next up',
                                'all right', 'alright'  # Common before transitions
                            ]

                            # Check for transition phrases
                            if any(phrase in next_text_lower for phrase in transition_phrases):
                                # Verify it's actually a transition (not mid-answer)
                                if pause > 0.5:  # Some pause before transition
                                    logger.info("⚠ Stopped: host transition detected ('%s')", next_text)
                                    break

                            # Check if starting a new question (long pause + question word)
                            question_starters = ['what', 'how', 'why', 'when', 'where', 'who', 'is', 'are', 'can', 'do', 'does']
                            if (pause > 1.5 and 
                                next_text[0].isupper() and 
                                next_lower in question_starters):
                                logger.info("⚠ Stopped: new question detected after pause ('%s')", next_text)
                                break

                            # PRIORITY 3: Found punctuation
                            if next_text.endswith(('.', '?', '!')):
                                logger.info("✓ Sentence complete at %.2f ('%s') after meeting minimum duration", end_s, next_text)
                                break

                            # PRIORITY 3.5: Topic drift protection (max 35 content words)
                            if words_extended >= 35:
                                logger.info("⚠ Stopped: topic drift limit (%d words) to prevent off-topic content", words_extended)
                                break

                            # PRIORITY 4: Sentence starter after pause
                            if next_lower in sentence_starters and pause > 0.3:
                                logger.info("⚠ Stopped: transition word '%s' after meeting minimum duration", next_text)
                                break

                            # PRIORITY 5: New sentence (capital + punctuation before)
                            if (next_text[0].isupper() and 
                                prev_text.endswith(('.', '?', '!')) and 
                                pause > 0.3):
                                logger.info("⚠ Stopped: new sentence detected after meeting minimum duration")
                                break

                            # PRIORITY 6: Extended too many content words (safety limit)
                            if words_extended >= 80:
                                logger.info("⚠ Stopped: reached %d word safety limit", words_extended)
                                break

                            # PRIORITY 7: Safety limit (30s max extension)
                            if next_end - original_end > 30.0:
                                logger.info("⚠ Stopped: 30s extension limit reached")
                                break
                                                    
                        # Final report
                        extension_time = end_s - original_end
                        
                        if extension_time > 0.1:
                            logger.info("✅ Extended %.2fs (%d words): %.2f → %.2f (final duration: %.2fs)", 
                                       extension_time, words_extended, original_end, end_s, end_s - start_s)
                        else:
                            logger.info("⚠ No safe extension found - kept original boundary")
        
        else:
            # ========== STANDARD VIDEO: Trust GPT ==========
            logger.info("Clip %s: STANDARD video (%.3f - %.3f), using GPT timestamps exactly", 
                       clip_id, start_s, end_s)
            # No modifications - GPT analyzed full transcript

        duration = end_s - start_s
        if duration <= 0:
            logger.warning("Clip %s negative/zero duration -> skip", clip_id)
            continue
            
        # Generate boundary preview if debug mode
        if recipe.get("debug_boundaries", False):
            preview_path = os.path.join(tmp_dir, f"{clip_id}_boundary_preview.txt")
            alt_start = item.get("alt_start")
            alt_end = item.get("alt_end")
            
            if karaoke_json:
                preview = _generate_boundary_preview(
                    clip_id, start_s, end_s, alt_start, alt_end, 
                    karaoke_json, preview_path
                )
                
                if preview:
                    logger.info(f"\n{preview}")

        # --- JUMP CUT AUTO-FRAMING CHECK ---
        clip_vertical = item.get("vertical", {}) or {}
        clip_align_cfg = {}
        for k in ("format", "frame_x", "crop_align"):
            if k in clip_vertical:
                clip_align_cfg[k] = clip_vertical[k]
        for k in ("format", "frame_x", "crop_align"):
            if k in item and k not in clip_align_cfg:
                clip_align_cfg[k] = item[k]

        # Inherit global auto-framing if needed
        if ("format" not in clip_align_cfg or clip_align_cfg.get("format") in (None, "")) and vertical_cfg_global.get("auto_framing"):
            clip_align_cfg["format"] = "auto"
            if "auto_framing" in vertical_cfg_global:
                clip_align_cfg["auto_framing"] = vertical_cfg_global["auto_framing"]
            logger.debug("Clip %s: inherited format='auto' from global auto_framing presence", clip_id)

        # Determine clip format
        clip_format = None
        for k in ("format", "frame_x", "crop_align"):
            if k in clip_align_cfg and clip_align_cfg[k] is not None:
                clip_format = str(clip_align_cfg[k]).strip().lower()
                break
        if not clip_format and vertical_cfg_global.get("format"):
            clip_format = str(vertical_cfg_global.get("format")).strip().lower()
        if not clip_format:
            clip_format = "center"
        
       

        # Inherit global auto-framing if needed
        if ("format" not in clip_align_cfg or clip_align_cfg.get("format") in (None, "")) and vertical_cfg_global.get("auto_framing"):
            clip_align_cfg["format"] = "auto"
            if "auto_framing" in vertical_cfg_global:
                clip_align_cfg["auto_framing"] = vertical_cfg_global["auto_framing"]
            logger.debug("Clip %s: inherited format='auto' from global auto_framing presence", clip_id)

        # Determine clip format
        clip_format = None
        for k in ("format", "frame_x", "crop_align"):
            if k in clip_align_cfg and clip_align_cfg[k] is not None:
                clip_format = str(clip_align_cfg[k]).strip().lower()
                break
        if not clip_format and vertical_cfg_global.get("format"):
            clip_format = str(vertical_cfg_global.get("format")).strip().lower()
        if not clip_format:
            clip_format = "center"

                # =============================================================================
        # JUMP CUT AUTO-FRAMING BRANCH
        # =============================================================================
        if clip_format == "auto":
            logger.info("Clip %s has 'auto' alignment -> checking for jump cut auto-framing", clip_id)
            
            if not _HAVE_JUMP_CUT:
                logger.warning("Jump cut auto-framing requested but jump_cut_auto_framing module not available")
            elif not _HAVE_AUTO_FRAMING:
                logger.warning("Jump cut auto-framing requested but auto_framing module not available")
            else:
                logger.info("Jump cut auto-framing enabled for clip %s [%.2f-%.2f]", clip_id, start_s, end_s)
                try:
                    # Detect jump cuts
                    _hard_mean_threshold = 0.25
                    _hard_hist_threshold = 0.60
                    _hard_sample_rate = 1
                    _hard_debug = False
                    
                    all_jump_cuts = find_jump_cuts_opencv(
                        input_video_path,
                        threshold=_hard_mean_threshold,
                        hist_threshold=_hard_hist_threshold,
                        sample_rate=_hard_sample_rate,
                        debug=_hard_debug
                    )
                    
                    # Find cut boundaries within this clip's time range
                    cut_boundaries = []
                    for seg_start, seg_end in all_jump_cuts:
                        if start_s < seg_start < end_s:
                            cut_boundaries.append(seg_start)
                        if start_s < seg_end < end_s:
                            cut_boundaries.append(seg_end)
                    
                    cut_boundaries = sorted(set(cut_boundaries))
                    boundaries = [start_s] + cut_boundaries + [end_s]
                    
                    # Build segments
                    jump_cut_segments = []
                    for i in range(len(boundaries) - 1):
                        a = boundaries[i]
                        b = boundaries[i + 1]
                        if b - a > 0.0001:
                            jump_cut_segments.append((a, b))
                    
                    logger.info("Clip %s: built %d segment(s) from cut boundaries=%s", clip_id, len(jump_cut_segments), cut_boundaries)
                    
                    # Check if we have meaningful segments
                    if not jump_cut_segments or (len(jump_cut_segments) == 1 and abs(jump_cut_segments[0][0] - start_s) < 1e-6 and abs(jump_cut_segments[0][1] - end_s) < 1e-6):
                        logger.warning("No meaningful jump cuts detected for clip %s, falling back to normal processing", clip_id)
                    else:
                        # Process jump cut segments
                        processed_segment_paths: List[str] = []
                        ordered = []
                        
                        for seg_idx, (seg_start, seg_end) in enumerate(jump_cut_segments, 1):
                            seg_duration = seg_end - seg_start
                            segment_id = f"{clip_id}_jc{seg_idx:02d}"
                            
                            logger.info("Processing jump cut segment %d/%d for clip %s: %.2f-%.2f (%.2fs)",
                                        seg_idx, len(jump_cut_segments), clip_id, seg_start, seg_end, seg_duration)
                            
                            # Analyze framing for this segment
                            try:
                                result = analyze_video_clip_framing(
                                    video_path=input_video_path,
                                    start_time=seg_start,
                                    end_time=seg_end,
                                    target_objects=['person'],
                                    confidence_threshold=vertical_cfg_global.get('auto_framing', {}).get('confidence_threshold', 0.3),
                                    sample_interval=15
                                )
                                
                                try:
                                    x_pos_val = float(result.get('x_position', 0.5))
                                except (ValueError, TypeError):
                                    logger.warning("Segment %s returned non-numeric x_position=%s; using center", segment_id, result.get('x_position'))
                                    x_pos_val = 0.5
                                
                                # Snap to left/center/right
                                _LEFT_CUTOFF = 0.25
                                _RIGHT_CUTOFF = 0.75
                                _MIN_DETECTIONS = 20
                                
                                detection_count = result.get('detection_count', 0)
                                if detection_count < _MIN_DETECTIONS:
                                    snapped = 0.5
                                    logger.info("Segment %s: low detections (%d < %d), forcing center despite x_pos=%.3f",
                                                segment_id, detection_count, _MIN_DETECTIONS, x_pos_val)
                                elif x_pos_val < _LEFT_CUTOFF:
                                    snapped = 0.0
                                elif x_pos_val > _RIGHT_CUTOFF:
                                    snapped = 1.0
                                else:
                                    snapped = 0.5
                                
                                if snapped != x_pos_val:
                                    logger.info("Segment %s auto-framing: snapping x_pos %.3f -> %.3f (left/center/right)", segment_id, x_pos_val, snapped)
                                
                                x_pos_val = snapped
                                move = max(0, in_w - crop_w)
                                x_clip = int(round(move * x_pos_val))
                                align_clip = f"jump_cut_auto({result.get('framing_mode', 'auto')})"
                                
                                logger.info("Segment %s auto-framing: x_pos=%.3f -> x_clip=%d mode=%s",
                                            segment_id, x_pos_val, x_clip, result.get('framing_mode'))
                            except Exception as e:
                                logger.exception("Auto-framing failed for segment %s: %s, using global alignment", segment_id, e)
                                x_clip = global_x
                                align_clip = f"jump_cut_fallback({global_align})"
                            
                            # Build ASS subtitles for this segment
                            ass_path = None
                            if karaoke_json:
                                ass_path = os.path.join(tmp_dir, f"{segment_id}.ass")
                                try:
                                    style = {
                                        "font": recipe.get("subtitles", {}).get("font", recipe.get("subtitles", {}).get("font_path", "Arial")),
                                        "font_size": recipe.get("subtitles", {}).get("font_size", 72),
                                        "color": recipe.get("subtitles", {}).get("color", "#FFFFFF"),
                                        "highlight_color": recipe.get("subtitles", {}).get("highlight_color") or recipe.get("subtitles", {}).get("secondary_color"),
                                        "secondary_color": recipe.get("subtitles", {}).get("secondary_color") or recipe.get("subtitles", {}).get("highlight_color"),
                                        "outline_color": recipe.get("subtitles", {}).get("outline_color", "#000000"),
                                        "outline": recipe.get("subtitles", {}).get("outline", 4),
                                        "margin_v": recipe.get("subtitles", {}).get("margin_v", 120),
                                        "playresx": tw,
                                        "playresy": th
                                    }
                                    
                                    overrides = recipe.get("subtitles", {}).get("ass_style", {}) or {}
                                    if isinstance(overrides, dict):
                                        style.update(overrides)
                                    
                                    subs_cfg = recipe.get("subtitles", {}) or {}
                                    for _k in ("clip_subtitle_strategy", "word_wrap_chars", "max_line_duration", "min_words_line", "segment_tolerance"):
                                        if _k in subs_cfg:
                                            style[_k] = subs_cfg[_k]
                                    for _k in ("highlight_mode", "highlight_scale", "highlight_in_ms", "highlight_out_ms", "karaoke_speed_scale", "karaoke_min_word_ms", "vertical_pos"):
                                        if _k in subs_cfg:
                                            style[_k] = subs_cfg[_k]
                                    
                                    _make_clip_karaoke_ass(karaoke_json, ass_path, style, clip_start=seg_start, clip_end=seg_end)
                                    
                                    if os.path.exists(ass_path):
                                        dlg_count = sum(1 for l in open(ass_path, "r", encoding="utf-8") if l.startswith("Dialogue:"))
                                        if dlg_count == 0:
                                            with open(ass_path, "a", encoding="utf-8") as fh:
                                                fh.write(f"Dialogue: 0,0:00:00.00,{_format_ass_time(seg_duration)},Default,,0,0,0,,(no transcript)\n")
                                            logger.warning("No subtitles for %s -> inserted fallback", segment_id)
                                except Exception:
                                    logger.exception("Failed segment ASS build %s", segment_id)
                                    ass_path = None
                                
                                # Inject overlays if needed
                                if ass_path and (recipe.get("_no_wide_overlay") or recipe.get("_skip_overlays_due_to_reframe")):
                                    try:
                                        clip_overlays = item.get("overlay_instructions", [])
                                        if clip_overlays:
                                            _append_clip_overlays_to_ass(ass_path, clip_overlays, style, playresx=tw, playresy=th)
                                            logger.info("Injected %d overlay(s) into segment %s", len(clip_overlays), segment_id)
                                    except Exception:
                                        logger.exception("Overlay injection failed %s", segment_id)
                            
                            # Encode segment
                            out_path = os.path.join(processed_dir, f"{segment_id}_vertical.mp4")
                            processed_segment_paths.append(os.path.abspath(out_path))
                            ordered.append(out_path)
                            
                            if os.path.exists(out_path) and not overwrite:
                                logger.info("Skipping encode (exists) for segment %s", segment_id)
                            else:
                                ss_ts = f"{int(seg_start//3600):02d}:{int((seg_start%3600)//60):02d}:{(seg_start%60):06.3f}"
                                dur_ts = f"{seg_duration:.3f}"
                                crop_filter = f"crop={crop_w}:{crop_h}:{x_clip}:{y},scale={tw}:{th}"
                                base_cmd = ["ffmpeg", "-y" if overwrite else "-n", "-ss", ss_ts, "-i", input_video_path, "-t", dur_ts]
                                
                                used_ass = False
                                if ass_path and os.path.exists(ass_path):
                                    ap = _escape_ass_path_for_filter(ass_path)
                                    vf = crop_filter + f",ass='{ap}'"
                                    cmd = base_cmd + ["-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", out_path]
                                    logger.info("FFmpeg (ASS) segment %s: %s", segment_id, " ".join(shlex.quote(c) for c in cmd))
                                    rc, out, err = _run_cmd(cmd)
                                    if rc == 0:
                                        used_ass = True
                                    else:
                                        logger.error("ffmpeg ASS failed segment %s: %s", segment_id, err.strip())
                                
                                if not used_ass:
                                    cmd2 = base_cmd + ["-vf", crop_filter, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", out_path]
                                    logger.info("FFmpeg (no ASS) segment %s: %s", segment_id, " ".join(shlex.quote(c) for c in cmd2))
                                    rc2, out2, err2 = _run_cmd(cmd2)
                                    if rc2 != 0:
                                        raise RuntimeError(f"ffmpeg encode failed for segment {segment_id}: {err2.strip()}")
                            
                            # Optionally add segment to manifest
                            if vertical_cfg_global.get("include_jumpcut_segments_in_manifest", False):
                                clips_out.append({
                                    "id": segment_id,
                                    "output": os.path.abspath(out_path),
                                    "start": seg_start,
                                    "end": seg_end,
                                    "duration": seg_duration,
                                    "parent_clip_id": clip_id,
                                    "jump_cut_index": seg_idx,
                                    "crop": {
                                        "x": x_clip, "y": y, "w": crop_w, "h": crop_h,
                                        "alignment_mode_global": None,
                                        "alignment_mode_clip": align_clip
                                    }
                                })
                        
                        # Join all segments into combined clip
                        combined_out = os.path.join(processed_dir, f"{clip_id}_vertical.mp4")
                        list_file = None
                        try:
                            fd, list_file = tempfile.mkstemp(prefix=f"join_{clip_id}_", suffix=".txt")
                            os.close(fd)
                            
                            with open(list_file, "w", encoding="utf-8") as lf:
                                for p in ordered:
                                    lf.write(f"file '{p.replace('\\', '/')}'\n")
                            
                            cmd = ["ffmpeg", "-y" if overwrite else "-n", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", combined_out]
                            rc, out, err = _run_cmd(cmd)
                            
                            if rc != 0 or not os.path.exists(combined_out):
                                logger.warning("Join copy failed for %s, falling back to re-encode. Reason: %s", clip_id, err.strip())
                                cmd2 = ["ffmpeg", "-y" if overwrite else "-n", "-f", "concat", "-safe", "0", "-i", list_file,
                                        "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", combined_out]
                                rc2, out2, err2 = _run_cmd(cmd2)
                                if rc2 != 0 or not os.path.exists(combined_out):
                                    logger.error("Join re-encode also failed for %s: %s", clip_id, err2.strip())
                        finally:
                            if list_file and os.path.exists(list_file):
                                try:
                                    os.remove(list_file)
                                except Exception:
                                    pass
                        
                        # If join succeeded, add to manifest and continue to next clip
                        if os.path.exists(combined_out):
                            clips_out.append({
                                "id": clip_id,
                                "output": os.path.abspath(combined_out),
                                "start": start_s,
                                "end": end_s,
                                "duration": duration,
                                "crop": {
                                    "x": global_x,
                                    "y": y,
                                    "w": crop_w,
                                    "h": crop_h,
                                    "alignment_mode_global": None,
                                    "alignment_mode_clip": "joined-jc-segments"
                                }
                            })
                            logger.info("Added combined clip %s to manifest (from jc segments)", clip_id)
                            
                            # ========== ADAPTIVE AUDIO NORMALIZATION ==========
                            normalize_enabled = recipe.get("postprocess", {}).get("normalize_audio", True)
                            if normalize_enabled:
                                try:
                                    from clip_server.audio_normalize import normalize_clip_adaptive
                                    
                                    logger.info("Applying adaptive audio normalization to clip %s", clip_id)
                                    normalized_path = combined_out.replace(".mp4", "_normalized.mp4")
                                    success = normalize_clip_adaptive(combined_out, normalized_path)
                                    
                                    if success and os.path.exists(normalized_path):
                                        import shutil
                                        shutil.move(normalized_path, combined_out)
                                        logger.info("Audio normalization applied to clip %s", clip_id)
                                        clips_out[-1]["output"] = os.path.abspath(combined_out)
                                    else:
                                        logger.warning("Audio normalization failed for clip %s - using original", clip_id)
                                except Exception as e:
                                    logger.exception("Audio normalization error for clip %s: %s", clip_id, e)
                            else:
                                logger.info("Audio normalization disabled by recipe for clip %s", clip_id)
                            # ========== END ADAPTIVE AUDIO NORMALIZATION ==========
                            
                            # Cleanup intermediate segment files
                            if vertical_cfg_global.get("cleanup_jumpcut_segment_files", True):
                                for p in processed_segment_paths:
                                    try:
                                        if os.path.exists(p):
                                            os.remove(p)
                                    except Exception:
                                        logger.debug("Failed to remove intermediate segment file %s (non-fatal)", p)
                            
                            # Continue to next clip
                            continue
                        
                        # Join failed - fall through to normal processing
                        logger.warning("Combined clip not produced for %s; falling back to normal processing", clip_id)
                
                except Exception as e:
                    logger.exception("Jump cut processing failed for clip %s: %s, falling back to normal processing", clip_id, e)

        # =============================================================================
        # NORMAL CLIP PROCESSING (no jump cuts or fallback from jump cut failure)
        # =============================================================================
        
        # Add timing info for per-clip auto-framing
        clip_align_cfg['clip_start'] = start_s
        clip_align_cfg['clip_end'] = end_s
        
        # Inherit global auto-framing if no clip-specific format
        if not clip_align_cfg.get("format") and vertical_cfg_global.get("format") == "auto":
            clip_align_cfg["format"] = "auto"
            if "auto_framing" in vertical_cfg_global:
                clip_align_cfg["auto_framing"] = vertical_cfg_global["auto_framing"]
            logger.info("Clip %s inheriting global auto-framing setting", clip_id)
        
        # Resolve alignment for this clip
        x_clip, align_clip = _resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w, input_video_path)
        logger.info("Clip %s alignment resolved: mode=%s x=%d", clip_id, align_clip, x_clip)
        
        # Build ASS subtitles for this clip
        ass_path = None
        if karaoke_json:
            ass_path = os.path.join(tmp_dir, f"{clip_id}.ass")
            style = {
                "font": recipe.get("subtitles", {}).get("font", recipe.get("subtitles", {}).get("font_path", "Arial")),
                "font_size": recipe.get("subtitles", {}).get("font_size", 72),
                "color": recipe.get("subtitles", {}).get("color", "#FFFFFF"),
                "highlight_color": recipe.get("subtitles", {}).get("highlight_color") or recipe.get("subtitles", {}).get("secondary_color"),
                "secondary_color": recipe.get("subtitles", {}).get("secondary_color") or recipe.get("subtitles", {}).get("highlight_color"),
                "outline_color": recipe.get("subtitles", {}).get("outline_color", "#000000"),
                "outline": recipe.get("subtitles", {}).get("outline", 4),
                "margin_v": recipe.get("subtitles", {}).get("margin_v", 120),
                "playresx": tw,
                "playresy": th
            }
            
            try:
                overrides = recipe.get("subtitles", {}).get("ass_style", {}) or {}
                if isinstance(overrides, dict):
                    style.update(overrides)
            except Exception:
                logger.warning("Invalid ass_style override for clip %s", clip_id)
            
            # Normalize highlight/secondary colors
            if not style.get("highlight_color") and style.get("secondary_color"):
                style["highlight_color"] = style["secondary_color"]
            if not style.get("secondary_color") and style.get("highlight_color"):
                style["secondary_color"] = style["highlight_color"]
            
            # Add subtitle strategy keys
            subs_cfg = recipe.get("subtitles", {}) or {}
            for _k in ("clip_subtitle_strategy", "word_wrap_chars", "max_line_duration", "min_words_line", "segment_tolerance"):
                if _k in subs_cfg:
                    style[_k] = subs_cfg[_k]
            
            # Add highlight + scaling keys
            for _k in ("highlight_mode", "highlight_scale", "highlight_in_ms", "highlight_out_ms",
                       "karaoke_speed_scale", "karaoke_min_word_ms", "vertical_pos"):
                if _k in subs_cfg:
                    style[_k] = subs_cfg[_k]
            
            logger.info("STYLE COLOR clip %s primary=%s highlight=%s secondary=%s outline=%s highlight_mode=%s",
                        clip_id, style.get("color"), style.get("highlight_color"),
                        style.get("secondary_color"), style.get("outline_color"),
                        style.get("highlight_mode"))
            
            try:
                _make_clip_karaoke_ass(karaoke_json, ass_path, style, clip_start=start_s, clip_end=end_s)
            except Exception:
                logger.exception("Failed clip ASS build %s", clip_id)
                ass_path = None
            
            if ass_path and os.path.exists(ass_path):
                dlg_count = sum(1 for l in open(ass_path, "r", encoding="utf-8") if l.startswith("Dialogue:"))
                if dlg_count == 0:
                    with open(ass_path, "a", encoding="utf-8") as fh:
                        fh.write(f"Dialogue: 0,0:00:00.00,{_format_ass_time(duration)},Default,,0,0,0,,(no transcript)\n")
                    logger.warning("No subtitles for %s -> inserted fallback", clip_id)
            
            # Inject overlays if needed
            if ass_path and (recipe.get("_no_wide_overlay") or recipe.get("_skip_overlays_due_to_reframe")):
                try:
                    clip_overlays = item.get("overlay_instructions", [])
                    if clip_overlays:
                        _append_clip_overlays_to_ass(ass_path, clip_overlays, style, playresx=tw, playresy=th)
                        logger.info("Injected %d overlay(s) into clip %s", len(clip_overlays), clip_id)
                except Exception:
                    logger.exception("Overlay injection failed %s", clip_id)
        
        # Encode clip
        out_path = os.path.join(processed_dir, f"{clip_id}_vertical.mp4")
        
        if os.path.exists(out_path) and not overwrite:
            logger.info("Skipping encode (exists) for %s", clip_id)
        else:
            ss_ts = f"{int(start_s//3600):02d}:{int((start_s%3600)//60):02d}:{(start_s%60):06.3f}"
            dur_ts = f"{duration:.3f}"
            crop_filter = f"crop={crop_w}:{crop_h}:{x_clip}:{y},scale={tw}:{th}"
            base_cmd = ["ffmpeg", "-y" if overwrite else "-n", "-ss", ss_ts, "-i", input_video_path, "-t", dur_ts]
            
            used_ass = False
            if ass_path and os.path.exists(ass_path):
                ap = _escape_ass_path_for_filter(ass_path)
                vf = crop_filter + f",ass='{ap}'"
                cmd = base_cmd + ["-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", out_path]
                logger.info("FFmpeg (ASS) clip %s: %s", clip_id, " ".join(shlex.quote(c) for c in cmd))
                rc, out, err = _run_cmd(cmd)
                if rc == 0:
                    used_ass = True
                else:
                    logger.error("ffmpeg ASS failed clip %s: %s", clip_id, err.strip())
            
            if not used_ass:
                cmd2 = base_cmd + ["-vf", crop_filter, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", out_path]
                logger.info("FFmpeg (no ASS) clip %s: %s", clip_id, " ".join(shlex.quote(c) for c in cmd2))
                rc2, out2, err2 = _run_cmd(cmd2)
                if rc2 != 0:
                    raise RuntimeError(f"ffmpeg encode failed for clip {clip_id}: {err2.strip()}")
        
        # Add clip to output manifest
        clips_out.append({
            "id": clip_id,
            "output": os.path.abspath(out_path),
            "start": start_s,
            "end": end_s,
            "duration": duration,
            "crop": {
                "x": x_clip,
                "y": y,
                "w": crop_w,
                "h": crop_h,
                "alignment_mode_global": None,
                "alignment_mode_clip": align_clip
            }
        })
        
        # ========== ADAPTIVE AUDIO NORMALIZATION (NORMAL CLIPS) ==========
        normalize_enabled = recipe.get("postprocess", {}).get("normalize_audio", True)
        if normalize_enabled:
            try:
                from clip_server.audio_normalize import normalize_clip_adaptive
                
                logger.info("Applying adaptive audio normalization to clip %s", clip_id)
                normalized_path = out_path.replace(".mp4", "_normalized.mp4")
                success = normalize_clip_adaptive(out_path, normalized_path)
                
                if success and os.path.exists(normalized_path):
                    import shutil
                    shutil.move(normalized_path, out_path)
                    logger.info("Audio normalization applied to clip %s", clip_id)
                    clips_out[-1]["output"] = os.path.abspath(out_path)
                else:
                    logger.warning("Audio normalization failed for clip %s - using original", clip_id)
            except Exception as e:
                logger.exception("Audio normalization error for clip %s: %s", clip_id, e)
        else:
            logger.info("Audio normalization disabled by recipe for clip %s", clip_id)
        # ========== END ADAPTIVE AUDIO NORMALIZATION ==========
        
        logger.info("Clip %s processed successfully", clip_id)
    
    # =============================================================================
    # END OF CLIP PROCESSING LOOP
    # =============================================================================
    
    # Build and return manifest
    manifest = {
        "source": input_video_path,
        "processed_dir": os.path.abspath(processed_dir),
        "alignment_mode_global": None,
        "clips": clips_out
    }
    
    logger.info("Processed %d clip(s) total", len(clips_out))
    return manifest
# -----------------------------------------------------------
# Joins
# -----------------------------------------------------------
def _join_clips_group(group_spec: dict, manifest: dict, processed_dir: str,
                      overwrite: bool=False) -> Optional[dict]:
    """
    Join clips into a single output file.
    
    Args:
        group_spec: Join specification
        manifest: Clip manifest with paths
        processed_dir: Job-specific output directory (same as used for clips)
        overwrite: Whether to overwrite existing files
    
    Returns:
        Join result dictionary or None if failed
    """
    gid = group_spec.get("id")
    cids = group_spec.get("clips") or []
    
    if not gid or not cids:
        logger.warning("Join group missing id or clips")
        return None
    
    transition = (group_spec.get("transition") or "none").lower()
    out_name = group_spec.get("output") or f"{gid}.mp4"
    
    # CRITICAL FIX #5: Output goes directly to processed_dir (which is job-specific)
    out_path = os.path.join(processed_dir, out_name)
    logger.info("Join group %s output: %s", gid, out_path)
    
    # Build clip map from manifest
    clip_map = {c["id"]: c["output"] for c in manifest.get("clips", []) if c.get("output")}
    
    # Include jump cut segments
    for c in manifest.get("clips", []):
        if "parent_clip_id" in c and c.get("output"):
            clip_map[c["parent_clip_id"]] = c["output"]
    
    ordered, missing = [], []
    for cid in cids:
        p = clip_map.get(cid)
        if p and os.path.exists(p):
            ordered.append(p)
        else:
            missing.append(cid)
    
    if missing:
        logger.warning("Join group %s skipped missing=%s", gid, missing)
        return None
    
    if len(ordered) == 1:
        import shutil
        if (not os.path.exists(out_path)) or overwrite:
            shutil.copy2(ordered[0], out_path)
        return {
            "id": gid,
            "output": os.path.abspath(out_path),  # Always absolute
            "clips": cids,
            "transition": transition,
            "mode": "single"
        }
    
    # Concat multiple clips
    if transition != "none":
        logger.warning("Transition '%s' not implemented; using concat", transition)
    
    list_file = None
    try:
        fd, list_file = tempfile.mkstemp(prefix=f"join_{gid}_", suffix=".txt")
        os.close(fd)
        
        with open(list_file, "w", encoding="utf-8") as lf:
            for p in ordered:
                lf.write(f"file '{p.replace('\\', '/')}'\n")
        
        # Try concat copy first
        cmd = ["ffmpeg", "-y" if overwrite else "-n", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_path]
        rc, out, err = _run_cmd(cmd)
        
        if rc != 0 or not os.path.exists(out_path):
            logger.warning("Join copy failed, trying re-encode")
            cmd2 = ["ffmpeg", "-y" if overwrite else "-n", "-f", "concat", "-safe", "0", "-i", list_file,
                    "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac", "-b:a", "128k", out_path]
            rc2, out2, err2 = _run_cmd(cmd2)
            if rc2 != 0 or not os.path.exists(out_path):
                logger.error("Join re-encode failed: %s", err2.strip())
                return None
            mode = "concat-reencode"
        else:
            mode = "concat-copy"
        
        return {
            "id": gid,
            "output": os.path.abspath(out_path),  # Always absolute
            "clips": cids,
            "transition": "none",
            "mode": mode
        }
    finally:
        if list_file and os.path.exists(list_file):
            try:
                os.remove(list_file)
            except Exception:
                pass
# -----------------------------------------------------------
# Orchestrator
# -----------------------------------------------------------
def run_postprocess_for_job(tmp_overlay_path: str, recipe: Dict[str, Any], job_tmp_dir: str,
                            processed_dir: str, job_id: str, karaoke_json_path: Optional[str] = None,
                            overwrite: bool = False) -> Dict[str, Any]:
    """
    Main orchestrator for vertical clip processing.
    
    Args:
        tmp_overlay_path: Input video path
        recipe: Recipe configuration
        job_tmp_dir: Temporary directory for this job
        processed_dir: Job-specific output directory (clips/processed/<job_id>/)
        job_id: Job identifier
        karaoke_json_path: Optional karaoke JSON path
        overwrite: Whether to overwrite existing files
    
    Returns:
        Manifest with all outputs
    """
    logger.info("Postprocessing vertical clips for %s", tmp_overlay_path)
    logger.info("Job-specific output directory: %s", processed_dir)
    
    # CRITICAL: processed_dir should already be job-specific (clips/processed/<job_id>/)
    # Just ensure it exists
    os.makedirs(processed_dir, exist_ok=True)
    
    # Process clips - pass processed_dir which is already job-specific
    manifest = process_vertical_clips(
        tmp_overlay_path, 
        recipe, 
        processed_dir,  # Already job-specific
        tmp_dir=job_tmp_dir, 
        overwrite=overwrite,
        karaoke_json_path=karaoke_json_path
    )
    
    # Process joins - use same processed_dir
    joins_spec = recipe.get("join_groups") or recipe.get("joins") or recipe.get("postprocess", {}).get("join_groups") or []
    
    if joins_spec:
        joined = []
        for g in joins_spec:
            # CRITICAL FIX #7: Pass processed_dir (job-specific) to join function
            j = _join_clips_group(g, manifest, processed_dir, overwrite=True)
            if j:
                joined.append(j)
        
        if joined:
            manifest["joins"] = joined
            logger.info("Created %d joined output(s)", len(joined))
            
            # Check for primary join
            primary_join_id = recipe.get("postprocess", {}).get("primary_join_id")
            if primary_join_id:
                match = next((h for h in joined if h["id"] == primary_join_id), None)
                if match:
                    manifest["primary_join_output"] = match["output"]
    
    logger.info("Postprocessing complete; produced %d clips%s",
                len(manifest["clips"]),
                f" + {len(manifest.get('joins',[]))} join(s)" if manifest.get("joins") else "")
    
    return manifest