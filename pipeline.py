#!/usr/bin/env python3
"""
pipeline.py

Simple pipeline to:
- extract TikTokKaraoke lines into karaoke-only ASS
- fix the TikTokKaraoke style to a yellow+black-outline
- optionally strip per-line alpha tags
- optionally render with ffmpeg to an MP4

Usage (inside container or locally):
  # basic usage to produce karaoke-only ASS
  python3 pipeline.py --src /data/input.ass --out-ass /data/karaoke.ass

  # produce and render to MP4
  python3 pipeline.py --src /data/input.ass --out-ass /data/karaoke.ass --render /data/output.mp4 --video /data/input_video.mp4

  # strip alpha and force style
  python3 pipeline.py --src /data/input.ass --out-ass /data/karaoke.ass --strip-alpha --force-style
"""
import argparse
import re
import subprocess
from pathlib import Path

KARAOKE_STYLE = "Style: TikTokKaraoke,Arial,30,&H0000FFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,4,2,2,10,10,6,1"

def read_all(path: Path) -> str:
    return path.read_text(encoding="utf-8")

def write_all(path: Path, text: str):
    path.write_text(text, encoding="utf-8")

def extract_karaoke_lines(src_text: str):
    parts = re.split(r"\r?\n\[Events\]\r?\n", src_text, maxsplit=1)
    if len(parts) < 2:
        raise RuntimeError("Source ASS missing [Events] section")
    header = parts[0].rstrip("\r\n")
    events = parts[1].splitlines()
    # find Format line and style column index
    format_line = next((l for l in events if re.match(r'^\s*Format\s*:', l, re.I)), None)
    if not format_line:
        raise RuntimeError("Format line not found in Events")
    fmt = [c.strip() for c in re.sub(r'^\s*Format\s*:\s*', '', format_line, flags=re.I).split(',')]
    try:
        style_index = fmt.index("Style")
    except ValueError:
        raise RuntimeError("Format does not include 'Style'")
    # filter dialogues where Style == TikTokKaraoke
    filtered = []
    for e in events:
        if re.match(r'^\s*Dialogue\s*:', e, re.I):
            body = re.sub(r'^\s*Dialogue\s*:\s*', '', e, flags=re.I)
            fields = body.split(',', len(fmt))  # keep text intact
            if len(fields) > style_index and fields[style_index].strip() == "TikTokKaraoke":
                filtered.append(e)
    out = header + "\n\n[Events]\n" + format_line + "\n" + "\n".join(filtered) + "\n"
    return out

def repair_style_and_strip_alpha(ass_text: str, strip_alpha: bool, force_style: bool):
    # Join split "Style:" + next-line if exists for TikTokKaraoke
    ass_text = re.sub(r"(?m)^\s*Style:\s*$\r?\n\s*(TikTokKaraoke.*)", r"Style: \1", ass_text)
    if force_style:
        ass_text, n = re.subn(r"(?m)^\s*Style:\s*TikTokKaraoke.*$", KARAOKE_STYLE, ass_text)
    if strip_alpha:
        ass_text = re.sub(r'\{\\alpha&H[0-9A-Fa-f]{2}&\}', '', ass_text)
    return ass_text

def ffmpeg_render(ass_path: Path, video_path: Path, out_path: Path):
    # Render with ffmpeg using libass filter; add -loglevel info
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vf", f"ass='{ass_path}'",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-c:a", "copy",
        str(out_path)
    ]
    print("Running ffmpeg:", " ".join(cmd))
    subprocess.check_call(cmd)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", required=True, help="Source ASS file (full path)")
    p.add_argument("--out-ass", required=True, help="Destination ASS file for karaoke-only")
    p.add_argument("--strip-alpha", action="store_true", help="Remove per-line alpha tags")
    p.add_argument("--force-style", action="store_true", help="Force TikTokKaraoke style to bright karaoke look")
    p.add_argument("--render", help="If given, render to this mp4 using ffmpeg")
    p.add_argument("--video", help="Video file to render against (required if --render)")
    args = p.parse_args()

    src = Path(args.src)
    out_ass = Path(args.out_ass)
    if not src.exists():
        raise SystemExit(f"Source ASS not found: {src}")

    raw = read_all(src)
    karaoke_ass = extract_karaoke_lines(raw)
    karaoke_ass = repair_style_and_strip_alpha(karaoke_ass, args.strip_alpha, args.force_style)
    write_all(out_ass, karaoke_ass)
    print(f"Wrote karaoke ASS to {out_ass}")

    if args.render:
        if not args.video:
            raise SystemExit("When using --render, you must pass --video path")
        ffmpeg_render(out_ass, Path(args.video), Path(args.render))
        print(f"Rendered {args.render}")

if __name__ == "__main__":
    main()