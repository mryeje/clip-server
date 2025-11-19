#!/usr/bin/env python3
"""
reoverlay_verticals.py

Usage examples:
  # 1) Re-overlay all vertical clips produced by a job id (poll until job done)
  python reoverlay_verticals.py --job f691c435 --overlay overlay.png --position "center,10" --poll

  # 2) Re-overlay specific processed clip files (no polling)
  python reoverlay_verticals.py --inputs "clips/processed/clip01_vertical.mp4" "clips/processed/clip02_vertical.mp4" --overlay overlay.png --position "center,10"

  # 3) Use an overlay video (looped) and place it bottom-right:
  python reoverlay_verticals.py --job f691c435 --overlay overlay_loop.mp4 --overlay-type video --position "main_w-overlay_w-10,main_h-overlay_h-10" --poll

Notes:
 - This script uses ffmpeg (must be on PATH).
 - overlay can be an image (png with alpha) or a short video. Use --overlay-type video for video overlays.
 - The script does not re-render subtitles. It overlays only on the existing vertical files.
 - Output files are written next to the input with suffix "_hook" (configurable).
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

SERVER_DEFAULT = "http://localhost:8000"
REPO_ROOT = Path(".").resolve()
TMP_DIR = REPO_ROOT / "tmp"
PROCESSED_DIR = REPO_ROOT / "clips" / "processed"

def run_cmd(cmd: List[str]):
    print("RUN:", " ".join(cmd))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        print("ffmpeg failed:", proc.stderr[:1000], file=sys.stderr)
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{proc.stderr}")
    return proc.stdout, proc.stderr

def find_clips_from_job(job_id: str) -> List[str]:
    job_tmp = TMP_DIR / job_id
    if not job_tmp.exists():
        raise FileNotFoundError(f"Job tmp dir not found: {job_tmp}")
    manifest_path = job_tmp / "postprocess_manifest.json"
    if manifest_path.exists():
        with open(manifest_path, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        clips = manifest.get("clips", []) or []
        outputs = []
        for c in clips:
            out = c.get("output") or c.get("path") or None
            if out:
                outputs.append(out)
        # fallback: look for *_vertical.mp4 files in processed dir that mention job id
        if not outputs:
            outputs = [str(p) for p in (PROCESSED_DIR.glob(f"*{job_id}*_vertical.mp4"))]
        return outputs
    else:
        # fallback: scan processed dir for files with job id or *_vertical.mp4
        found = [str(p) for p in PROCESSED_DIR.glob(f"*{job_id}*_vertical.mp4")]
        if found:
            return found
        # last-resort: any verticals in tmp/job dir
        return [str(p) for p in (job_tmp.glob("*_vertical.mp4"))]

def wait_for_job_done(server: str, job_id: str, interval: int = 3, timeout: int = 900):
    import requests
    status_url = server.rstrip("/") + f"/jobs/{job_id}/status"
    t0 = time.time()
    while True:
        r = requests.get(status_url, timeout=10)
        r.raise_for_status()
        data = r.json()
        st = data.get("status")
        print(f"[{job_id}] status: {st}")
        if st in ("done", "failed"):
            return data
        if time.time() - t0 > timeout:
            raise RuntimeError("Timeout waiting for job")
        time.sleep(interval)

def build_ffmpeg_overlay_cmd(
    input_path: str,
    overlay_path: str,
    overlay_type: str,
    out_path: str,
    position: str,
    overlay_opacity: Optional[float],
    scale_overlay: Optional[str],
):
    # overlay_type: 'image' or 'video'
    # position should be ffmpeg expression "x_expr,y_expr" or "center,10" (helper)
    # overlay_opacity: 0.0..1.0 applies when overlay is image without alpha or as colorchannelmix
    # scale_overlay: optional string like "iw/3:-1" to scale overlay via scale filter (overlay input is 1 if second input)
    pos = position
    if "," in position and not any(c.isalpha() for c in position):
        # allow "center,10" mapping: center -> (main_w-overlay_w)/2
        parts = position.split(",")
        if parts[0].strip().lower() == "center":
            xexpr = "(main_w-overlay_w)/2"
        elif parts[0].strip().lower() == "left":
            xexpr = "10"
        elif parts[0].strip().lower() == "right":
            xexpr = "main_w-overlay_w-10"
        else:
            xexpr = parts[0].strip()
        yexpr = parts[1].strip()
        pos = f"{xexpr},{yexpr}"

    # Build filter_complex
    # if overlay is video, we may want to loop it to match duration
    # index 0 -> main, index 1 -> overlay
    vf_parts = []
    # optionally scale overlay (input 1)
    if scale_overlay:
        # use [1:v]scale=...,setpts=PTS-STARTPTS[ovr]; then overlay [0:v][ovr]overlay=...
        vf_parts.append(f"[1:v]scale={scale_overlay}[ovr]")
        overlay_input = "[ovr]"
    else:
        overlay_input = "[1:v]"

    # handle opacity for non-alpha PNGs (use format + colorchannelmixer)
    alpha_filter = ""
    if overlay_opacity is not None:
        a = float(overlay_opacity)
        # reduce overlay alpha channel by multiplying alpha; requires overlay stream to have alpha (format=rgba)
        # We'll convert overlay to rgba and apply colorchannelmixer
        vf_parts.insert(0, f"[1:v]format=rgba,colorchannelmixer=aa={a}[ovr_op]")
        overlay_input = "[ovr_op]"

    # assemble overlay filter
    if vf_parts:
        vf = ";".join(vf_parts) + f";[0:v]{overlay_input}overlay={pos}"
    else:
        vf = f"overlay={pos}"

    cmd = []
    if overlay_type == "video":
        # loop overlay: -stream_loop -1 -i overlay.mp4
        cmd = ["ffmpeg", "-y", "-i", input_path, "-stream_loop", "-1", "-i", overlay_path, "-filter_complex", vf, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "copy", out_path]
    else:
        # image overlay
        cmd = ["ffmpeg", "-y", "-i", input_path, "-i", overlay_path, "-filter_complex", vf, "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "copy", out_path]

    return cmd

def reoverlay_files(
    inputs: List[str],
    overlay: str,
    overlay_type: str,
    position: str,
    overlay_opacity: Optional[float],
    scale_overlay: Optional[str],
    out_suffix: str = "_hook"
):
    overlay_path = Path(overlay)
    if not overlay_path.exists():
        raise FileNotFoundError(f"Overlay not found: {overlay}")
    results = []
    for inp in inputs:
        inp_path = Path(inp)
        if not inp_path.exists():
            print("Skipping missing input:", inp)
            continue
        out_path = inp_path.with_name(inp_path.stem + out_suffix + inp_path.suffix)
        cmd = build_ffmpeg_overlay_cmd(str(inp_path), str(overlay_path), overlay_type, str(out_path), position, overlay_opacity, scale_overlay)
        run_cmd(cmd)
        results.append(str(out_path))
        print("Wrote:", out_path)
    return results

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--job", help="job id that produced verticals (reads tmp/<job>/postprocess_manifest.json)")
    p.add_argument("--server", default=SERVER_DEFAULT, help="clip-server URL used for polling status")
    p.add_argument("--inputs", nargs="*", help="explicit input vertical files (overrides --job)")
    p.add_argument("--overlay", required=True, help="path to overlay image (png) or video")
    p.add_argument("--overlay-type", choices=["image", "video"], default="image", help="overlay asset type")
    p.add_argument("--position", default="(main_w-overlay_w)/2,10", help='overlay position expression or "center,10" etc.')
    p.add_argument("--opacity", type=float, default=None, help="overlay opacity 0.0..1.0 (optional, for non-alpha images)")
    p.add_argument("--scale", default=None, help='scale overlay like "iw/3:-1" to scale overlay width to 1/3 of original')
    p.add_argument("--poll", action="store_true", help="if --job provided, poll until job done before reoverlay")
    p.add_argument("--out-suffix", default="_hook", help="suffix appended to output filename before extension")
    args = p.parse_args()

    inputs = []
    if args.inputs:
        inputs = args.inputs
    elif args.job:
        if args.poll:
            print("Polling job until done:", args.job)
            wait_for_job_done(args.server, args.job)
        inputs = find_clips_from_job(args.job)
    else:
        print("Either --job or --inputs must be provided", file=sys.stderr)
        sys.exit(2)

    if not inputs:
        print("No input vertical clips found", file=sys.stderr)
        sys.exit(3)

    print("Found input clips:", inputs)
    results = reoverlay_files(inputs, args.overlay, args.overlay_type, args.position, args.opacity, args.scale, out_suffix=args.out_suffix)
    print("Overlay finished for files:", results)

if __name__ == "__main__":
    main()