#!/usr/bin/env python3
"""
Convert a karaoke JSON (per-segment with per-word start/end) into an ASS file
with per-word \k timings suitable for burning into video via ffmpeg.

Usage examples:
  python .\scripts\karaoke_json_to_ass.py \
    --karaoke ".\tmp\How to Sharpen the Blade on your Lawn Mower--A Quick Fix_karaoke.json" \
    --video ".\clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4" \
    --out ".\tmp\How to Sharpen_the_Blade_karaoke.ass" \
    --karaoke-two-layer

  # If you don't provide --video, default resolution 720x1280 is used.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import subprocess
from typing import Dict, List, Optional

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TikTokStyle,{font},{fs},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,{outline},{shadow},2,10,10,10,1
Style: TikTokKaraoke,{font},{fs},&H0000FFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,{outline},{shadow},2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

TIME_RE = re.compile(r'(\d+):(\d{2}):(\d{2})\.(\d{2})')

def probe_video_resolution(video_path: str) -> (int, int):
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", video_path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip() or proc.stdout.strip()}")
    out = proc.stdout.strip()
    if "x" not in out:
        raise RuntimeError(f"unexpected ffprobe output: {out}")
    w, h = out.split("x")
    return int(w), int(h)

def seconds_to_ass_time(s: float) -> str:
    if s < 0:
        s = 0.0
    total_cs = int(round(s * 100))
    cs = total_cs % 100
    total_seconds = total_cs // 100
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    sec = total_seconds % 60
    return f"{h:d}:{m:02d}:{sec:02d}.{cs:02d}"

def escape_ass_text(text: str) -> str:
    # escape braces and leading/trailing spaces nicely
    return text.replace("{", r"\{").replace("}", r"\}")

def words_to_karaoke_text(words: List[Dict], chunk_start: float, chunk_end: float) -> str:
    """
    Build ASS karaoke text from word timestamps.
    Returns a string like: {\k10}This {\k20}is {\k15}text
    Durations are in centiseconds.
    """
    if not words:
        return escape_ass_text("")

    min_word_dur_s = 0.01  # 10 ms minimum
    cs_list = []
    for w in words:
        wstart = max(w.get("start", chunk_start), chunk_start)
        wend = min(w.get("end", chunk_end), chunk_end)
        dur = max(min_word_dur_s, float(wend) - float(wstart))
        cs = max(1, int(round(dur * 100)))
        cs_list.append(cs)

    total_line_cs = int(round((chunk_end - chunk_start) * 100))
    sum_cs = sum(cs_list)
    if total_line_cs < sum_cs:
        total_line_cs = sum_cs

    diff = total_line_cs - sum_cs
    if cs_list:
        cs_list[-1] += diff

    out_parts = []
    for cs, w in zip(cs_list, words):
        token = escape_ass_text(str(w.get("word", "")).strip())
        out_parts.append(f"{{\\k{cs}}}{token}")
    return " ".join(out_parts)

def build_ass_from_karaoke(segments: List[Dict],
                           out_path: str,
                           width: int,
                           height: int,
                           font: str = "Arial",
                           fontsize: int = 48,
                           outline: int = 2,
                           shadow: int = 3,
                           y_frac: float = 0.92,
                           karaoke: bool = True,
                           karaoke_two_layer: bool = False):
    header = ASS_HEADER.format(width=width, height=height, font=font, fs=fontsize, outline=outline, shadow=shadow)
    lines = [header]
    x_start = width + 20
    x_end = -20

    for idx, seg in enumerate(segments):
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        start_s = seconds_to_ass_time(seg_start)
        end_s = seconds_to_ass_time(seg_end)
        y_pos = int(height * y_frac)

        # If karaoke and words present, build \k string anchored to seg start/end
        words = seg.get("words", []) or []
        if karaoke and words:
            kara_text = words_to_karaoke_text(words, seg_start, seg_end)
            plain_text = escape_ass_text(text)
            move_tag = r"{\move(%d,%d,%d,%d)\b1}" % (x_start, y_pos, x_end, y_pos)
            if karaoke_two_layer:
                dim_tag = r"{\alpha&H80&}"
                lines.append(f"Dialogue: 0,{start_s},{end_s},TikTokStyle,,0000,0000,0000,,{move_tag}{dim_tag}{plain_text}")
                lines.append(f"Dialogue: 0,{start_s},{end_s},TikTokKaraoke,,0000,0000,0000,,{move_tag}{kara_text}")
            else:
                lines.append(f"Dialogue: 0,{start_s},{end_s},TikTokKaraoke,,0000,0000,0000,,{move_tag}{kara_text}")
        else:
            move_tag = r"{\move(%d,%d,%d,%d)\b1}" % (x_start, y_pos, x_end, y_pos)
            single_out = escape_ass_text(text)
            lines.append(f"Dialogue: 0,{start_s},{end_s},TikTokStyle,,0000,0000,0000,,{move_tag}{single_out}")

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))

def load_karaoke_json(path: str) -> List[Dict]:
    with open(path, "r", encoding="utf-8") as fh:
        j = json.load(fh)
    segs = j.get("segments") or []
    return segs

def main():
    p = argparse.ArgumentParser(description="Convert karaoke JSON to ASS karaoke with per-word \\k tags.")
    p.add_argument("--karaoke", "--karaoke-json", dest="karaoke_json", required=True, help="Path to karaoke JSON file")
    p.add_argument("--video", dest="video", default=None, help="Optional video path to probe resolution (ffprobe required).")
    p.add_argument("--out", dest="out", required=True, help="Output ASS path")
    p.add_argument("--font", default="Arial", help="ASS font name")
    p.add_argument("--fontsize", type=int, default=48, help="Font size")
    p.add_argument("--outline", type=int, default=2, help="Outline thickness")
    p.add_argument("--shadow", type=int, default=3, help="Shadow")
    p.add_argument("--y-frac", type=float, default=0.92, help="vertical placement fraction (0..1)")
    p.add_argument("--no-karaoke", action="store_true", help="Emit plain lines (no per-word karaoke tags)")
    p.add_argument("--karaoke-two-layer", action="store_true", help="Emit two-layer karaoke (dim base + karaoke layer)")
    args = p.parse_args()

    if not os.path.exists(args.karaoke_json):
        raise SystemExit(f"Karaoke JSON not found: {args.karaoke_json}")

    segments = load_karaoke_json(args.karaoke_json)

    if args.video:
        try:
            width, height = probe_video_resolution(args.video)
        except Exception as e:
            print("ffprobe failed:", e)
            width, height = 720, 1280
    else:
        width, height = 720, 1280

    build_ass_from_karaoke(segments, args.out, width=width, height=height,
                           font=args.font, fontsize=args.fontsize, outline=args.outline,
                           shadow=args.shadow, y_frac=args.y_frac, karaoke=not args.no_karaoke,
                           karaoke_two_layer=args.karaoke_two_layer)
    print("Wrote ASS:", args.out)

if __name__ == "__main__":
    import argparse, os, json
    main()