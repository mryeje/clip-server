#!/usr/bin/env python3
"""
clip_server/app.py

Clip-server FastAPI app for the GPT -> server pipeline.

This file:
- Loads models on startup (whisperx optional)
- Processes recipes and supports postprocess.run_vertical
- Creates a wide karaoke overlay (ASS burned onto the wide video) with autoscaled font_size_wide
  so that after center-crop + scale the vertical clips have the requested visual subtitle size.
"""
import os
import json
import uuid
import shutil
import logging
import asyncio
import subprocess
import glob
import sys
from typing import Optional, Dict

import requests
from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from clip_server.logging_setup import configure_logging

configure_logging()

from clip_server.youtube_captions import fetch_youtube_transcript_segments, extract_video_id, youtube_subtitles_via_ytdlp

# Configuration
REPO_ROOT = os.path.abspath(".")
TMP_DIR = os.path.join(REPO_ROOT, "tmp")
PROCESSED_DIR = os.path.join(REPO_ROOT, "clips", "processed")
UPLOADS_DIR = os.path.join(REPO_ROOT, "clips", "incoming")
CLIPS_DIR = os.path.join(REPO_ROOT, "clips")
FONTS_DIR = os.path.join(REPO_ROOT, "fonts")
PREFER_YOUTUBE_CAPTIONS = False

os.makedirs(TMP_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)
os.makedirs(CLIPS_DIR, exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)

logger = logging.getLogger("clip_server")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Clip-server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve raw processed files at /downloads/files/<filename>
app.mount("/downloads/files", StaticFiles(directory=PROCESSED_DIR), name="downloads_files")

@app.get("/downloads", response_class=HTMLResponse)
async def downloads_index(request: Request):
    """
    HTML index listing all files in PROCESSED_DIR with links to /downloads/files/<name>.
    """
    try:
        entries = sorted(os.listdir(PROCESSED_DIR))
    except Exception:
        entries = []

    base = str(request.base_url).rstrip("/")
    # build a simple HTML list of links
    items = []
    for fn in entries:
        full = os.path.join(PROCESSED_DIR, fn)
        if os.path.isfile(full):
            url = f"{base}/downloads/files/{fn}"
            items.append(f'<li><a href="{url}">{fn}</a></li>')

    body = "<html><head><meta charset='utf-8'><title>Downloads</title></head><body>"
    body += "<h1>Downloads</h1>"
    if items:
        body += "<ul>" + "\n".join(items) + "</ul>"
    else:
        body += "<p>No processed files yet.</p>"
    body += "</body></html>"

    return HTMLResponse(content=body)

# Optional whisperx/torch imports for startup model caching
try:
    import whisperx, torch
except Exception:
    whisperx = None
    torch = None

WHISPERX_MODEL = None
ALIGN_MODEL = None
ALIGN_METADATA = None


@app.on_event("startup")
async def load_models_on_startup():
    global WHISPERX_MODEL, ALIGN_MODEL, ALIGN_METADATA
    logger = logging.getLogger("clip_server")
    try:
        device = "cuda" if (torch is not None and torch.cuda.is_available()) else "cpu"
    except Exception:
        device = "cpu"
    if whisperx is None:
        logger.info("whisperx not installed - will load on demand.")
        return
    try:
        logger.info("Loading whisperx model at startup. device=%s", device)
        WHISPERX_MODEL = whisperx.load_model("small", device=device, compute_type="float16")
    except Exception as e:
        logger.exception("Failed to load whisperx model at startup: %s", e)
        WHISPERX_MODEL = None
    try:
        loaded = whisperx.load_align_model(language_code="en", device=device)
        if isinstance(loaded, tuple) and len(loaded) == 2:
            ALIGN_MODEL, ALIGN_METADATA = loaded
        else:
            ALIGN_MODEL = loaded
            ALIGN_METADATA = {"sample_rate": 16000}
        logger.info("Align model cached at startup.")
    except Exception as e:
        logger.exception("Failed to load align model at startup: %s", e)
        ALIGN_MODEL = None
        ALIGN_METADATA = {"sample_rate": 16000}


# JOBS and SSE/job-queue helpers
JOBS: Dict[str, dict] = {}

# add SSE/job-queue helpers
# note: this uses sse-starlette EventSourceResponse; install sse-starlette if you want the convenience
# you can replace EventSourceResponse with a StreamingResponse-based generator if you prefer no new dependency
try:
    from sse_starlette.sse import EventSourceResponse  # type: ignore
    _HAVE_SSE_STARLETTE = True
except Exception:
    EventSourceResponse = None
    _HAVE_SSE_STARLETTE = False

# job_id -> asyncio.Queue used to send JSON strings to connected SSE clients
_JOB_QUEUES: Dict[str, asyncio.Queue] = {}


def _get_job_queue(job_id: str) -> asyncio.Queue:
    q = _JOB_QUEUES.get(job_id)
    if q is None:
        q = asyncio.Queue()
        _JOB_QUEUES[job_id] = q
    return q


def _publish_job_update(job_id: str, payload: dict):
    """Place a JSON-serializable dict on the job queue for SSE clients."""
    try:
        q = _get_job_queue(job_id)
        # don't block
        try:
            q.put_nowait(json.dumps(payload))
        except asyncio.QueueFull:
            # fallback: drop if too many messages
            pass
    except Exception:
        logger.exception("Failed to publish job update for %s", job_id)


def _persist_job_json(job_dir: str, data: dict):
    try:
        with open(os.path.join(job_dir, "job.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        logger.exception("Failed to persist job metadata")


def _create_job_dir(job_id: str):
    job_dir = os.path.join(TMP_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    return job_dir


def _sanitize_filename(name: str) -> str:
    keep = "".join(c if (c.isalnum() or c in ("-", "_", ".", " ")) else "_" for c in name)
    return keep.replace(" ", "_")[:200]


def _ffprobe_resolution(path: str) -> tuple[int, int]:
    """
    Return (width, height) from ffprobe for the given video path.
    Raises RuntimeError on failure.
    """
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0:s=x",
        path
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {proc.stderr.strip()}")
    out = proc.stdout.strip()
    if "x" not in out:
        raise RuntimeError(f"Unexpected ffprobe output: {out!r}")
    w_str, h_str = out.split("x")
    return int(w_str), int(h_str)


async def _download_to_file(url: str, dest_path: str, timeout: int = 30):
    # stream download to file (for normal HTTP(S) video files)
    with requests.get(url, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        with open(dest_path, "wb") as fh:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    fh.write(chunk)


def _find_existing_youtube_file_by_id(vid_id: str, folder: str) -> Optional[str]:
    if not vid_id:
        return None
    mp4_path = os.path.join(folder, f"{vid_id}.mp4")
    if os.path.exists(mp4_path):
        return mp4_path
    matches = glob.glob(os.path.join(folder, f"{vid_id}.*"))
    if matches:
        for m in matches:
            if m.lower().endswith(".mp4"):
                return m
        return matches[0]
    return None


def _is_youtube_url_or_id(s: str) -> bool:
    try:
        return extract_video_id(s) is not None
    except Exception:
        return False


def _extract_yt_id(url_or_id: str) -> Optional[str]:
    try:
        return extract_video_id(url_or_id)
    except Exception:
        return None


def _download_youtube(url_or_id: str, dest_folder: str) -> str:
    url = url_or_id.strip()
    os.makedirs(dest_folder, exist_ok=True)

    try:
        import yt_dlp
        ydl_opts = {
            "outtmpl": os.path.join(dest_folder, "%(id)s.%(ext)s"),
            "format": "bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
            "quiet": True,
            "no_warnings": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            vid_id = info.get("id")
            out_path = os.path.join(dest_folder, f"{vid_id}.mp4")
            if os.path.exists(out_path):
                return out_path
            ext = info.get("ext") or "mp4"
            candidate = os.path.join(dest_folder, f"{vid_id}.{ext}")
            if os.path.exists(candidate):
                return candidate
            try:
                prepared = ydl.prepare_filename(info)
                if os.path.exists(prepared):
                    return prepared
            except Exception:
                pass
            raise RuntimeError(f"yt-dlp downloaded but cannot locate file for id={vid_id} in {dest_folder}")
    except Exception as e:
        logger.warning("yt_dlp Python API unavailable or failed (%s). Trying system 'yt-dlp' executable.", e)

    ytdlp_bin = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if ytdlp_bin:
        outtmpl = os.path.join(dest_folder, "%(id)s.%(ext)s")
        cmd = [
            ytdlp_bin,
            "-f", "bestvideo+bestaudio/best",
            "--merge-output-format", "mp4",
            "-o", outtmpl,
            url,
        ]
        subprocess.run(cmd, check=True)
        try:
            info_cmd = [ytdlp_bin, "--print", "%(id)s", url]
            proc = subprocess.run(info_cmd, check=True, capture_output=True, text=True)
            vid_id = proc.stdout.strip().splitlines()[-1].strip()
            candidate = os.path.join(dest_folder, f"{vid_id}.mp4")
            if os.path.exists(candidate):
                return candidate
        except Exception:
            pass
        matches = glob.glob(os.path.join(dest_folder, "*"))
        if matches:
            matches.sort(key=os.path.getmtime, reverse=True)
            return matches[0]
        raise RuntimeError("yt-dlp executed but could not locate the downloaded file.")
    else:
        outtmpl = os.path.join(dest_folder, "%(id)s.%(ext)s")
        cmd = [
            shutil.which("python") or shutil.which("python3") or sys.executable,
            "-m", "yt_dlp",
            "-f", "bestvideo+bestaudio/best",
            "--merge-output-format", "mp4",
            "-o", outtmpl,
            url,
        ]
        subprocess.run(cmd, check=True)
        try:
            info_cmd = [
                shutil.which("python") or shutil.which("python3") or sys.executable,
                "-m", "yt_dlp",
                "--print", "%(id)s",
                url,
            ]
            proc = subprocess.run(info_cmd, check=True, capture_output=True, text=True)
            vid_id = proc.stdout.strip().splitlines()[-1].strip()
            candidate = os.path.join(dest_folder, f"{vid_id}.mp4")
            if os.path.exists(candidate):
                return candidate
        except Exception:
            pass
        matches = glob.glob(os.path.join(dest_folder, "*"))
        if matches:
            matches.sort(key=os.path.getmtime, reverse=True)
            return matches[0]
        raise RuntimeError("yt-dlp fallback succeeded but the downloaded file could not be located.")


def _move_to_processed(src_path: str, processed_dir: str, dest_name: Optional[str] = None) -> str:
    os.makedirs(processed_dir, exist_ok=True)
    basename = dest_name if dest_name else os.path.basename(src_path)
    dst = os.path.join(processed_dir, basename)
    try:
        shutil.copy2(src_path, dst)
    except Exception as e:
        try:
            shutil.move(src_path, dst)
        except Exception as e2:
            raise RuntimeError(f"_move_to_processed failed to copy {src_path} -> {dst}: {e}; move fallback error: {e2}")
    return dst


# ------------------------------------------------------------------
# Compatibility helper: map legacy "overlays" -> per-clip overlay_instructions / overlay_queue
# ------------------------------------------------------------------
def _map_legacy_overlays_to_instructions(recipe: dict) -> None:
    """
    Map legacy recipe['overlays'] (or recipe['overlay']) into:
      - clips[].overlay_instructions (if overlay.clip_id matches a clip id)
      - otherwise append to recipe['overlay_queue']
    This is non-destructive (doesn't raise) and is safe to call before validation.
    """
    try:
        if not isinstance(recipe, dict):
            return
        overlays = recipe.get("overlays") or recipe.get("overlay")
        if not overlays or not isinstance(overlays, list):
            return

        clips = recipe.get("clips")
        if not isinstance(clips, list):
            clips = []
            recipe.setdefault("clips", clips)

        # ensure overlay_queue exists
        overlay_queue = recipe.setdefault("overlay_queue", [])

        for ov in overlays:
            # allow several keys for clip id in legacy items
            clip_id = None
            if isinstance(ov, dict):
                clip_id = ov.get("clip_id") or ov.get("id") or ov.get("target_clip")
            if clip_id:
                attached = False
                for c in clips:
                    if isinstance(c, dict) and c.get("id") == clip_id:
                        ins = c.setdefault("overlay_instructions", [])
                        ins.append(ov)
                        attached = True
                        break
                if not attached:
                    overlay_queue.append(ov)
            else:
                # no clip_id -> treat as a top-level overlay (append to queue)
                overlay_queue.append(ov)

        # Optionally remove the legacy key to avoid duplicate handling later:
        # recipe.pop("overlays", None)
        # recipe.pop("overlay", None)
    except Exception:
        try:
            logger.exception("overlay compatibility mapping failed")
        except Exception:
            pass


async def submit_recipe(request: Request, background_tasks: BackgroundTasks, recipe: str = Form(...), media: Optional[UploadFile] = File(None)):
    # kept for form-based submissions; forward to /submit_recipe_json logic
    raise HTTPException(status_code=404, detail="Use /submit_recipe_json for JSON recipes")

# Compatibility POST /process -> forward to submit_recipe_json using keyword args
from fastapi import Request, BackgroundTasks, HTTPException

@app.get("/process")
async def process_get():
    return {
        "status": "ok",
        "message": "This endpoint accepts POST with recipe JSON. Use POST /process (same shape as /submit_recipe_json)."
    }

@app.options("/process")
async def process_options():
    return {"allow": ["POST", "OPTIONS", "GET"]}

@app.post("/process")
async def process_compat(request: Request, background_tasks: BackgroundTasks):
    """
    Compatibility POST /process: read the JSON body and forward to submit_recipe_json.
    Use keyword args to avoid positional-argument mismatches.
    """
    try:
        payload = await request.json()
    except Exception as ex:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {ex}")

    # Call submit_recipe_json with explicit keyword args so argument ordering won't break.
    # If your submit_recipe_json has different parameter names, adjust the keywords below
    # to match its signature (common names: request, background_tasks, recipe).
    return await submit_recipe_json(request=request, background_tasks=background_tasks, recipe=payload)

async def submit_recipe_json(request: Request, recipe: dict, background_tasks: BackgroundTasks):
    """
    Accept a recipe JSON and schedule background processing.
    Returns immediate JSON containing job_id, job_url to poll, and a download_url (index page).
    """
    recipe_obj = recipe or {}
    try:
        _map_legacy_overlays_to_instructions(recipe_obj)
    except Exception:
        logger.exception("overlay compatibility mapping failed during submit")
        
    job_id = recipe_obj.get("id") or uuid.uuid4().hex[:8]
    job_dir = _create_job_dir(job_id)
        
    job_meta = {
        "id": job_id,
        "status": "queued",
        "media_src": None,
        "output": None,
        "error": None,
        "recipe": recipe_obj,
        "job_dir": job_dir
    }
    JOBS[job_id] = job_meta
    _persist_job_json(job_dir, job_meta)

    # obtain media (download or copy) and schedule background processing
    media_dst = None
    try:
        media_url = recipe_obj.get("media_url")
        media_path = recipe_obj.get("media_path")
        loop = asyncio.get_event_loop()
        if media_url:
            if _is_youtube_url_or_id(media_url):
                try:
                    vid_id = _extract_yt_id(media_url)
                    if vid_id:
                        existing = _find_existing_youtube_file_by_id(vid_id, CLIPS_DIR)
                        if existing:
                            media_dst = existing
                            job_meta["media_src"] = f"existing_youtube:{existing}"
                        else:
                            downloaded_path = await loop.run_in_executor(None, lambda: _download_youtube(media_url, CLIPS_DIR))
                            media_dst = downloaded_path
                            job_meta["media_src"] = f"youtube:{media_url}"
                    else:
                        media_dst = os.path.join(job_dir, _sanitize_filename(os.path.basename(media_url) or f"download_{job_id}.mp4"))
                        await loop.run_in_executor(None, lambda: _download_to_file(media_url, media_dst))
                        job_meta["media_src"] = f"url:{media_url}"
                except Exception as ex:
                    logger.exception("Failed to download YouTube: %s", ex)
                    job_meta.update({"status": "failed", "error": f"youtube download error: {ex}"})
                    _persist_job_json(job_dir, job_meta)
                    raise HTTPException(status_code=500, detail=f"Failed to download YouTube media: {ex}")
            else:
                media_dst = os.path.join(job_dir, _sanitize_filename(os.path.basename(media_url) or f"download_{job_id}.mp4"))
                await loop.run_in_executor(None, lambda: _download_to_file(media_url, media_dst))
                job_meta["media_src"] = f"url:{media_url}"
        elif media_path:
            candidate = os.path.abspath(os.path.join(REPO_ROOT, media_path)) if not os.path.isabs(media_path) else media_path
            if not os.path.exists(candidate):
                job_meta.update({"status": "failed", "error": f"media_path not found: {candidate}"})
                _persist_job_json(job_dir, job_meta)
                raise HTTPException(status_code=404, detail=f"media_path not found: {candidate}")
            media_dst = os.path.join(job_dir, _sanitize_filename(os.path.basename(candidate)))
            shutil.copy2(candidate, media_dst)
            job_meta["media_src"] = f"local:{candidate}"
        else:
            # No media provided; treat as error
            job_meta.update({"status": "failed", "error": "No media specified (media_url or media_path required)."})
            _persist_job_json(job_dir, job_meta)
            raise HTTPException(status_code=400, detail="No media specified (media_url or media_path required).")
    except HTTPException:
        # let FastAPI return the HTTP error as-is
        raise
    except Exception as ex:
        logger.exception("Failed to obtain media: %s", ex)
        job_meta.update({"status": "failed", "error": f"media error: {ex}"})
        _persist_job_json(job_dir, job_meta)
        raise HTTPException(status_code=500, detail=f"Failed to obtain media: {ex}")

    # schedule background processing
    background_tasks.add_task(_process_job, job_id, media_dst, job_dir, recipe_obj)

    # Build URLs for the client to poll and (later) download
    # Use request.url_for to ensure correct base/path
    try:
        job_url_obj = request.url_for("get_job", job_id=job_id)
        job_url = str(job_url_obj)
    except Exception:
        # fallback to base + path
        base = str(request.base_url).rstrip("/")
        job_url = f"{base}/jobs/{job_id}"

    # Build base and download location templates (client-facing index)
    base = str(request.base_url).rstrip("/")
    download_index = f"{base}/downloads"
    # concrete file templates (served at /downloads/files/)
    wide_template = f"{base}/downloads/files/{job_id}_karaoke.mp4"
    clip_templates = [
        f"{base}/downloads/files/clip01_vertical.mp4",
        f"{base}/downloads/files/clip02_vertical.mp4",
        f"{base}/downloads/files/clip03_vertical.mp4",
    ]

    response_payload = {
        "job_id": job_id,
        "status": job_meta.get("status", "queued"),
        "job_dir": job_dir,
        "job_url": job_url,
        # point clients to the index page rather than a single file
        "download_url": download_index,
        "download_templates": {
            "wide": wide_template,
            "clips": clip_templates
        }
    }

    # persist updated metadata (job queued)
    _persist_job_json(job_dir, job_meta)

    return JSONResponse(response_payload)


@app.get("/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    job = JOBS.get(job_id)
    if not job:
        job_dir = os.path.join(TMP_DIR, job_id)
        job_json = os.path.join(job_dir, "job.json")
        if os.path.exists(job_json):
            with open(job_json, "r", encoding="utf-8") as fh:
                job = json.load(fh)
            JOBS[job_id] = job
        else:
            raise HTTPException(status_code=404, detail="job not found")
    resp = dict(job)
    if job.get("output"):
        base = str(request.base_url).rstrip("/")
        # point clients at the downloads index page
        resp["download_url"] = f"{base}/downloads"
        # optionally include a direct primary file URL for programmatic use
        try:
            resp["primary_file_url"] = f"{base}/downloads/files/{job['output']}"
        except Exception:
            pass
    return JSONResponse(resp)


@app.get("/jobs/{job_id}/status")
async def get_job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        job_dir = os.path.join(TMP_DIR, job_id)
        job_json = os.path.join(job_dir, "job.json")
        if os.path.exists(job_json):
            with open(job_json, "r", encoding="utf-8") as fh:
                job = json.load(fh)
            JOBS[job_id] = job
        else:
            raise HTTPException(status_code=404, detail="job not found")
    return JSONResponse({"job_id": job_id, "status": job.get("status"), "error": job.get("error")})


def _safe_job_update(job_id: str, **kwargs):
    job = JOBS.get(job_id)
    if not job:
        job = {"id": job_id}
        JOBS[job_id] = job
    job.update(kwargs)
    job_dir = job.get("job_dir") or _create_job_dir(job_id)
    _persist_job_json(job_dir, job)


def _load_audio_as_numpy(path: str, sr: int):
    # simple wrapper used by alignment helper in transcribe module; keep for compatibility
    import soundfile as sf
    import numpy as np
    data, srr = sf.read(path)
    if srr != sr:
        # resample if needed
        import librosa
        data = librosa.resample(data.T, orig_sr=srr, target_sr=sr)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data


def _process_job(job_id: str, media_path: str, job_dir: str, recipe_obj: dict):
    logger.info("Job %s starting processing", job_id)
    _safe_job_update(job_id, status="running")
    try:
        karaoke_json = os.path.join(job_dir, f"{job_id}_karaoke.json")
        media_url = recipe_obj.get("media_url") if recipe_obj else None
        # Attempt YouTube caption path if enabled
        if PREFER_YOUTUBE_CAPTIONS and media_url and extract_video_id(media_url):
            # (alignment code omitted here for brevity - unchanged)
            pass

        # If no karaoke JSON yet, run full whisperx transcription (reused helper)
        if not os.path.exists(karaoke_json):
            try:
                from clip_server.transcribe import run_whisperx_and_write_karaoke_json
                run_whisperx_and_write_karaoke_json(media_path, karaoke_json)
                logger.info("Transcription written: %s", karaoke_json)
            except Exception as ex:
                logger.exception("Transcription failed")
                _safe_job_update(job_id, status="failed", error=f"transcription error: {ex}")
                return

        # Postprocessing options
        post_opts = recipe_obj.get("postprocess", {}) if recipe_obj else {}
        run_vertical = post_opts.get("run_vertical", True)
        create_wide_overlay = post_opts.get("create_wide_overlay", False)
        render_subtitles_vertical = post_opts.get("render_subtitles_vertical", True)

        # 2) Create wide overlay if requested (this burns karaoke onto the wide source)
        # If run_vertical is False, we keep legacy behavior (overlay-only).
        out_tmp = os.path.join(job_dir, f"{job_id}_karaoke.mp4")
        subtitle_opts = recipe_obj.get("subtitle", {}) if recipe_obj else {}
        # allow 'subtitles' key too (compat)
        if not subtitle_opts:
            subtitle_opts = recipe_obj.get("subtitles", {}) if recipe_obj else {}

        if not run_vertical:
            # Legacy: burn subtitles on wide video and finish (no vertical postprocess)
            try:
                from clip_server.overlay_karaoke import apply_karaoke_subtitles_with_fallback
                apply_karaoke_subtitles_with_fallback(
                    media_path=media_path,
                    karaoke_json=karaoke_json,
                    out_path=out_tmp,
                    base_color=subtitle_opts.get("base_color", "#000000"),
                    highlight_color=subtitle_opts.get("highlight_color", "#FFDD33"),
                    font_path=subtitle_opts.get("font_path"),
                    font_size=subtitle_opts.get("font_size", 48),
                    force_moviepy=subtitle_opts.get("force_moviepy", False),
                    max_words_on_screen=subtitle_opts.get("max_words_on_screen", 7),
                    window_overlap=subtitle_opts.get("window_overlap", 0.3),
                )
                logger.info("Overlay completed -> %s", out_tmp)
            except Exception as ex:
                logger.exception("Overlay failed")
                _safe_job_update(job_id, status="failed", error=f"overlay error: {ex}")
                return

            # move the overlay to processed and finish
            try:
                dest_name = f"{job_id}_karaoke.mp4"
                dst_path = _move_to_processed(out_tmp, PROCESSED_DIR, dest_name=dest_name)
                out_name = os.path.basename(dst_path)
                _safe_job_update(job_id, status="done", output=out_name)
                logger.info("Job %s complete, output: %s", job_id, out_name)
            except Exception as ex:
                logger.exception("Failed to move final output")
                _safe_job_update(job_id, status="failed", error=f"finalize error: {ex}")
                return
        else:
            # run_vertical == True -> we will produce vertical clips
            # Optionally, create a wide overlay first (create_wide_overlay True).
            if create_wide_overlay:
                try:
                    # Use the ASS-based wide overlay renderer for pixel-accurate font sizes
                    from clip_server.postprocess_vertical import render_wide_overlay

                    # Desired final vertical font (px) you want after crop+scale
                    desired_vertical_font = subtitle_opts.get("font_size_vertical") or subtitle_opts.get("font_size_vertical_px") or None

                    # Default recipe wide font (used if no desired_vertical_font provided)
                    font_size_wide_recipe = subtitle_opts.get("font_size_wide", subtitle_opts.get("font_size", 48))

                    # Compute crop/scale exactly as postprocessor will, to derive the scale factor
                    try:
                        in_w, in_h = _ffprobe_resolution(media_path)
                        vertical_cfg = recipe_obj.get("vertical", {}) if recipe_obj else {}
                        target = vertical_cfg.get("target", {"w": 1080, "h": 1920})
                        tw = int(target.get("w", 1080))
                        th = int(target.get("h", 1920))

                        target_aspect = float(tw) / float(th)
                        crop_h = int(in_h)
                        crop_w = int(round(crop_h * target_aspect))
                        if crop_w > in_w:
                            crop_w = int(in_w)
                            crop_h = int(round(crop_w / target_aspect))

                        scale_for_crop = float(tw) / float(crop_w) if (crop_w and tw) else 1.0
                        logger.info("Crop/scale calc: in=%dx%d crop=%dx%d target=%dx%d scale=%.3f",
                                    in_w, in_h, crop_w, crop_h, tw, th, scale_for_crop)
                    except Exception as e:
                        logger.warning("Could not probe input or compute crop scale: %s; falling back to width-based scaling", e)
                        try:
                            in_w, in_h = _ffprobe_resolution(media_path)
                            scale_for_crop = float(in_w) / 1080.0 if in_w else 1.0
                        except Exception:
                            scale_for_crop = 1.0

                    # Determine the wide font size to request so that after crop+scale the vertical font =~ desired_vertical_font
                    if desired_vertical_font:
                        try:
                            sf = max(8, int(round(float(desired_vertical_font) / scale_for_crop)))
                            scaled_font_size_wide = sf
                            logger.info("Auto-computed wide font to achieve vertical target: vertical=%s -> wide=%d (scale=%.3f)",
                                        desired_vertical_font, scaled_font_size_wide, scale_for_crop)
                        except Exception:
                            scaled_font_size_wide = int(max(8, int(round(font_size_wide_recipe))))
                    else:
                        # No desired vertical font provided — use the recipe's wide size (or the recipe font size)
                        scaled_font_size_wide = int(max(8, int(round(font_size_wide_recipe))))
                        logger.info("Using provided/default wide font_size: %d", scaled_font_size_wide)

                    # Prepare style dictionary for ASS generator
                    style = {
                        "font": subtitle_opts.get("font_path") or subtitle_opts.get("font") or "Arial",
                        "font_size": scaled_font_size_wide,
                        "color": subtitle_opts.get("color", "#FFFFFF"),
                        "outline_color": subtitle_opts.get("outline_color", "#000000"),
                        "outline": subtitle_opts.get("outline", 4),
                        "margin_v": subtitle_opts.get("margin_v", 60),
                    }

                    # wide out path in job dir; render ASS and burn to this out_tmp
                    out_tmp = os.path.join(job_dir, f"{job_id}_karaoke_wide.mp4")
                    # Render wide karaoke ASS burned to the wide video. Pass recipe so recipe overlays can be appended.
                    rendered = render_wide_overlay(media_path, karaoke_json, out_tmp, style, tmp_dir=job_dir, overwrite=True, recipe=recipe_obj)
                    logger.info("Wide overlay (ASS) produced -> %s", rendered)

                    # Now apply recipe overlays (hooks) on top of the wide file using raster renderer (Pillow/PNG compositor)
                    try:
                        from clip_server.overlay_runner import apply_recipe_overlays
                        # apply overlays; this will return either the same path or a new file path in job_dir
                        rendered_with_overlays = apply_recipe_overlays(rendered, recipe_obj or {}, job_dir)
                        logger.info("Applied recipe overlays -> %s", rendered_with_overlays)
                        rendered = rendered_with_overlays
                    except Exception:
                        logger.exception("Failed to apply recipe overlays; continuing with ASS-only rendered file")

                    # move wide overlay into processed so it's available for download
                    dest_name = f"{job_id}_karaoke.mp4"
                    dst_path = _move_to_processed(rendered, PROCESSED_DIR, dest_name=dest_name)
                    wide_out_name = os.path.basename(dst_path)
                    logger.info("Wide overlay moved to processed -> %s", dst_path)
                    logger.info("Wide overlay (ASS) produced -> %s", rendered)

                except Exception as ex:
                    logger.exception("Wide overlay creation failed")
                    _safe_job_update(job_id, status="failed", error=f"wide overlay error: {ex}")
                    return
            else:
                wide_out_name = None
                out_tmp = media_path

            # Decide where to crop from (overlay or source)
            crop_from = post_opts.get("crop_from", "overlay")
            # Use the actual rendered wide file (may include overlays) if present.
            if create_wide_overlay and crop_from == "overlay":
                # prefer the 'rendered' path (ASS burn, possibly composited with overlays)
                postprocess_input = rendered if ('rendered' in locals() and rendered) else os.path.join(job_dir, f"{job_id}_karaoke_wide.mp4")
            else:
                # Crop from source (no baked subs in vertical clips)
                postprocess_input = media_path

            # Import postprocessor
            try:
                from clip_server.postprocess_vertical import run_postprocess_for_job
            except Exception as ex:
                logger.exception("Failed to import postprocess module: %s", ex)
                _safe_job_update(job_id, status="failed", error=f"postprocess import error: {ex}")
                return

            logger.info("Calling vertical postprocessor for %s", postprocess_input)
            karaoke_path_arg = karaoke_json if render_subtitles_vertical else None

            try:
                manifest = run_postprocess_for_job(postprocess_input, recipe_obj or {}, job_dir, PROCESSED_DIR, karaoke_json_path=karaoke_path_arg)
            except Exception as ex:
                logger.exception("Postprocessing failed")
                _safe_job_update(job_id, status="failed", error=f"postprocess error: {ex}")
                return

            # persist manifest
            try:
                manifest_path = os.path.join(job_dir, "postprocess_manifest.json")
                with open(manifest_path, "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh, indent=2)
            except Exception:
                logger.exception("Failed to write postprocess manifest to job dir")

            clips_list = manifest.get("clips", []) if isinstance(manifest, dict) else []
            # Decide what to set as the job 'output' (downloadable filename):
            # - prefer wide overlay if it was created (user asked for karaoke on wide)
            # - otherwise fall back to the first vertical clip's filename (existing behavior)
            if create_wide_overlay and 'wide_out_name' in locals() and wide_out_name:
                _safe_job_update(job_id, status="done", output=wide_out_name)
                logger.info("Job %s complete, wide overlay output: %s", job_id, wide_out_name)
            elif clips_list:
                first_clip_output = clips_list[0].get("output")
                if first_clip_output:
                    out_name = os.path.basename(first_clip_output)
                    _safe_job_update(job_id, status="done", output=out_name)
                    logger.info("Job %s complete (postprocessed), first clip: %s", job_id, first_clip_output)
                else:
                    _safe_job_update(job_id, status="done", output=None)
                    logger.info("Job %s complete (postprocessed) but no output clip path found", job_id)
            else:
                _safe_job_update(job_id, status="done", output=None)
                logger.info("Postprocessing completed but produced no clips for job %s", job_id)

    finally:
        # optional: keep job_dir for debugging; could delete here if desired
        pass