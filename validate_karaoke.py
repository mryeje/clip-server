#!/usr/bin/env python3
"""
Validate a karaoke JSON produced by generate_word_aligned_subtitles.py

Checks:
 - JSON loads and contains "segments"
 - Each segment has start < end
 - Each word has start <= end and lies within its parent segment
 - No zero-length words
 - Prints first few words for manual inspection

Usage:
  python .\scripts\validate_karaoke.py ".\tmp\How to Sharpen the Blade on your Lawn Mower--A Quick Fix_karaoke.json"
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)

def validate_karaoke(path: Path, show_first_n: int = 20) -> int:
    data = load_json(path)
    if not isinstance(data, dict) or "segments" not in data:
        print(f"[ERROR] File does not contain 'segments': {path}")
        return 2

    segments = data["segments"]
    if not isinstance(segments, list):
        print(f"[ERROR] 'segments' is not a list")
        return 2

    errors = 0
    total_words = 0
    printed = 0

    for si, seg in enumerate(segments):
        try:
            s = float(seg.get("start", 0.0))
            e = float(seg.get("end", s))
        except Exception:
            print(f"[ERROR] Segment {si} has invalid start/end: {seg}")
            errors += 1
            continue
        if e <= s:
            print(f"[WARN] Segment {si} end <= start ({s} >= {e})")
            errors += 1

        words = seg.get("words", []) or []
        for wi, w in enumerate(words):
            total_words += 1
            try:
                ws = float(w.get("start", s))
                we = float(w.get("end", ws))
                token = str(w.get("word", "")).strip()
            except Exception:
                print(f"[ERROR] Segment {si} word {wi} invalid entry: {w}")
                errors += 1
                continue

            if we <= ws:
                print(f"[WARN] Segment {si} word {wi} ('{token}') end <= start ({ws} >= {we})")
                errors += 1
            if ws < s - 1e-6 or we > e + 1e-6:
                print(f"[WARN] Segment {si} word {wi} ('{token}') outside segment bounds: seg[{s},{e}] word[{ws},{we}]")
                errors += 1

            if printed < show_first_n:
                print(f"seg#{si} word#{wi}: '{token}' [{ws:.3f} -> {we:.3f}]")
                printed += 1

    print(f"\nSummary: segments={len(segments)}, total_words={total_words}, issues={errors}")
    return 0 if errors == 0 else 1

def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        print("Usage: validate_karaoke.py <karaoke.json>")
        sys.exit(2)
    path = Path(argv[0])
    if not path.exists():
        print(f"File not found: {path}")
        sys.exit(2)
    rc = validate_karaoke(path)
    sys.exit(rc)

if __name__ == "__main__":
    main()