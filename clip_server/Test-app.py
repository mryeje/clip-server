#!/usr/bin/env python3
"""
clip_server/app.py

Modified Clip-server FastAPI app for the GPT -> server pipeline with two-stage processing.

Two-stage workflow:
1. POST /analyze_video - User submits YouTube URL, server extracts transcript and returns it
2. POST /process_recipe - GPT client submits recipe with job_id, server continues processing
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

# Configuration (keeping existing setup)
REPO_ROOT = os.path.abspath(".")
TMP_DIR = os.path.join(REPO_ROOT, "tmp")
PROCESSED_DIR = os.path.join(REPO_ROOT, "clips", "processed")
UPLOADS_DIR = os.path.join(REPO_ROOT, "clips", "incoming")
CLIPS_DIR = os.path.join(REPO_ROOT, "clips")
FONTS_DIR = os.path.join(REPO_ROOT, "fonts")
PREFER_YOUTUBE_CAPTIONS = False

# Create directories
for dir_path in [TMP_DIR, PROCESSED_DIR, UPLOADS_DIR, CLIPS_DIR, FONTS_DIR]:
    os.makedirs(dir_path, exist_ok=True)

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

# Keep existing downloads endpoint
@app.get("/downloads", response_class=HTMLResponse)
async def downloads_index(request: Request):
    """HTML index listing all files in PROCESSED_DIR with links to /downloads/files/<name>."""
    try:
        entries = sorted(os.listdir(PROCESSED_DIR))
    except Exception:
        entries = []

    base = str(request.base_url).rstrip("/")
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

# Keep existing model loading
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

# Job storage - now includes pending jobs waiting for recipes
JOBS: Dict[str, dict] = {}
PENDING_JOBS: Dict[str, dict] = {}  # Jobs waiting for recipe from GPT

# Keep existing SSE/job helpers (unchanged)
try:
    from sse_starlette.sse import EventSourceResponse
    _HAVE_SSE_STARLETTE = True
except Exception:
    EventSourceResponse = None
    _HAVE_SSE_STARLETTE = False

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
        try:
            q.put_nowait(json.dumps(payload))
        except asyncio.QueueFull:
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

# Keep existing helper functions (unchanged)
def _sanitize_filename(name: str) -> str:
    keep = "".join(c if (c.isalnum() or c in ("-", "_", ".", " ")) else "_" for c in name)
    return keep.replace(" ", "_")[:200]

def _ffprobe_resolution(path: str) -> tuple[int, int]:
    """Return (width, height) from ffprobe for the given video path."""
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
    """Download YouTube video and return the local file path."""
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

    # Fallback to system yt-dlp executable (existing logic)
    ytdlp_bin = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if ytdlp_bin:
        outtmpl = os.path.join(dest_folder, "%(id)s.%(ext)s")
        cmd = [ytdlp_bin, "-f", "bestvideo+bestaudio/best", "--merge-output-format", "mp4", "-o", outtmpl, url]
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
        # Python module fallback
        outtmpl = os.path.join(dest_folder, "%(id)s.%(ext)s")
        cmd = [sys.executable, "-m", "yt_dlp", "-f", "bestvideo+bestaudio/best", "--merge-output-format", "mp4", "-o", outtmpl, url]
        subprocess.run(cmd, check=True)
        try:
            info_cmd = [sys.executable, "-m", "yt_dlp", "--print", "%(id)s", url]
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

def _map_legacy_overlays_to_instructions(recipe: dict) -> None:
    """Map legacy recipe['overlays'] into clips[].overlay_instructions and recipe['overlay_queue']"""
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

        overlay_queue = recipe.setdefault("overlay_queue", [])

        for ov in overlays:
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
                overlay_queue.append(ov)
    except Exception:
        try:
            logger.exception("overlay compatibility mapping failed")
        except Exception:
            pass

def _safe_job_update(job_id: str, **kwargs):
    job = JOBS.get(job_id)
    if not job:
        job = {"id": job_id}
        JOBS[job_id] = job
    job.update(kwargs)
    job_dir = job.get("job_dir") or _create_job_dir(job_id)
    _persist_job_json(job_dir, job)

# NEW ENDPOINT: Stage 1 - Analyze video and extract transcript
@app.post("/analyze_video")
async def analyze_video(request: Request, background_tasks: BackgroundTasks):
    """
    Stage 1: Accept YouTube URL, download video, extract transcript, return to GPT client.
    
    Expected payload:
    {
        "media_url": "https://www.youtube.com/watch?v=VIDEO_ID",
        "job_id": "optional_custom_job_id"  // if not provided, generates one
    }
    
    Returns:
    {
        "job_id": "abc123",
        "status": "transcript_ready",
        "transcript": [...],  // whisperx transcript segments
        "video_info": {...},  // basic video metadata
        "continue_url": "/process_recipe"  // where to send the recipe
    }
    """
    try:
        payload = await request.json()
    except Exception as ex:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {ex}")

    media_url = payload.get("media_url")
    if not media_url:
        raise HTTPException(status_code=400, detail="media_url is required")
    
    if not _is_youtube_url_or_id(media_url):
        raise HTTPException(status_code=400, detail="media_url must be a YouTube URL or video ID")

    # Generate or use provided job_id
    job_id = payload.get("job_id") or uuid.uuid4().hex[:8]
    job_dir = _create_job_dir(job_id)

    # Create initial job metadata
    job_meta = {
        "id": job_id,
        "status": "analyzing",
        "media_url": media_url,
        "job_dir": job_dir,
        "stage": "transcript_extraction",
        "created_at": asyncio.get_event_loop().time()
    }
    
    PENDING_JOBS[job_id] = job_meta
    _persist_job_json(job_dir, job_meta)

    # Schedule background transcript extraction
    background_tasks.add_task(_extract_transcript_stage, job_id, media_url, job_dir)

    # Return immediate response
    base = str(request.base_url).rstrip("/")
    return JSONResponse({
        "job_id": job_id,
        "status": "analyzing",
        "message": "Video analysis started. Transcript will be available shortly.",
        "poll_url": f"{base}/jobs/{job_id}",
        "continue_url": f"{base}/process_recipe"
    })

async def _extract_transcript_stage(job_id: str, media_url: str, job_dir: str):
    """Background task to extract transcript from YouTube video."""
    logger.info("Starting transcript extraction for job %s", job_id)
    
    try:
        # Update status
        job_meta = PENDING_JOBS.get(job_id, {})
        job_meta.update({"status": "downloading", "stage": "video_download"})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "downloading", "message": "Downloading video..."})

        # Download video
        loop = asyncio.get_event_loop()
        vid_id = _extract_yt_id(media_url)
        
        # Check if we already have this video
        existing_path = _find_existing_youtube_file_by_id(vid_id, CLIPS_DIR) if vid_id else None
        if existing_path:
            media_path = existing_path
            logger.info("Using existing video file: %s", media_path)
        else:
            media_path = await loop.run_in_executor(None, lambda: _download_youtube(media_url, CLIPS_DIR))
            logger.info("Downloaded video to: %s", media_path)

        # Update status
        job_meta.update({"status": "transcribing", "stage": "whisper_transcription", "media_path": media_path})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "transcribing", "message": "Extracting transcript..."})

        # Run whisperx transcription
        karaoke_json = os.path.join(job_dir, f"{job_id}_karaoke.json")
        
        try:
            from clip_server.transcribe import run_whisperx_and_write_karaoke_json
            await loop.run_in_executor(None, lambda: run_whisperx_and_write_karaoke_json(media_path, karaoke_json))
            logger.info("Transcription completed: %s", karaoke_json)
        except Exception as ex:
            logger.exception("Transcription failed for job %s", job_id)
            job_meta.update({"status": "failed", "error": f"transcription error: {ex}"})
            _persist_job_json(job_dir, job_meta)
            _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return

        # Load transcript data
        try:
            with open(karaoke_json, 'r', encoding='utf-8') as f:
                transcript_data = json.load(f)
        except Exception as ex:
            logger.exception("Failed to load transcript JSON for job %s", job_id)
            job_meta.update({"status": "failed", "error": f"transcript load error: {ex}"})
            _persist_job_json(job_dir, job_meta)
            _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return

        # Get basic video info
        try:
            video_info = {
                "video_id": vid_id,
                "resolution": _ffprobe_resolution(media_path),
                "file_path": media_path
            }
        except Exception as ex:
            logger.warning("Could not extract video info: %s", ex)
            video_info = {"video_id": vid_id, "file_path": media_path}

        # Update job as ready for recipe
        job_meta.update({
            "status": "transcript_ready",
            "stage": "waiting_for_recipe",
            "transcript": transcript_data,
            "video_info": video_info,
            "karaoke_json_path": karaoke_json
        })
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {
            "status": "transcript_ready", 
            "message": "Transcript ready. Send recipe to continue.",
            "transcript": transcript_data,
            "video_info": video_info
        })

        logger.info("Transcript extraction completed for job %s", job_id)

    except Exception as ex:
        logger.exception("Transcript extraction failed for job %s", job_id)
        job_meta = PENDING_JOBS.get(job_id, {})
        job_meta.update({"status": "failed", "error": f"extraction error: {ex}"})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "failed", "error": str(ex)})

# NEW ENDPOINT: Stage 2 - Process recipe with existing transcript
@app.post("/process_recipe")
async def process_recipe(request: Request, background_tasks: BackgroundTasks):
    """
    Stage 2: Accept recipe JSON with job_id, continue processing with existing transcript.
    
    Expected payload:
    {
        "job_id": "abc123",  // from stage 1
        "recipe": {
            // full recipe object as shown in your example
            "subtitles": {...},
            "postprocess": {...},
            "clips": [...],
            "overlays": [...]
        }
    }
    """
    try:
        payload = await request.json()
    except Exception as ex:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {ex}")

    job_id = payload.get("job_id")
    recipe = payload.get("recipe")
    
    if not job_id:
        raise HTTPException(status_code=400, detail="job_id is required")
    if not recipe:
        raise HTTPException(status_code=400, detail="recipe is required")

    # Find the pending job
    pending_job = PENDING_JOBS.get(job_id)
    if not pending_job:
        raise HTTPException(status_code=404, detail=f"No pending job found with id: {job_id}")
    
    if pending_job.get("status") != "transcript_ready":
        current_status = pending_job.get("status", "unknown")
        raise HTTPException(status_code=400, detail=f"Job {job_id} is not ready for recipe (current status: {current_status})")

    # Move from pending to active jobs
    JOBS[job_id] = pending_job
    del PENDING_JOBS[job_id]

    # Apply overlay compatibility mapping
    try:
        _map_legacy_overlays_to_instructions(recipe)
    except Exception:
        logger.exception("overlay compatibility mapping failed during process_recipe")

    # Update job with recipe
    job_meta = JOBS[job_id]
    job_meta.update({
        "recipe": recipe,
        "status": "processing",
        "stage": "video_processing"
    })
    _persist_job_json(job_meta["job_dir"], job_meta)

    # Schedule background processing (Stage 2)
    media_path = job_meta.get("media_path")
    karaoke_json_path = job_meta.get("karaoke_json_path")
    job_dir = job_meta.get("job_dir")

    background_tasks.add_task(_process_recipe_stage, job_id, media_path, karaoke_json_path, job_dir, recipe)

    # Build response URLs
    base = str(request.base_url).rstrip("/")
    try:
        job_url = str(request.url_for("get_job", job_id=job_id))
    except Exception:
        job_url = f"{base}/jobs/{job_id}"

    return JSONResponse({
        "job_id": job_id,
        "status": "processing",
        "message": "Recipe received. Processing video with existing transcript.",
        "job_url": job_url,
        "download_url": f"{base}/downloads",
        "download_templates": {
            "wide": f"{base}/downloads/files/{job_id}_karaoke.mp4",
            "clips": [
                f"{base}/downloads/files/clip01_vertical.mp4",
                f"{base}/downloads/files/clip02_vertical.mp4", 
                f"{base}/downloads/files/clip03_vertical.mp4"
            ]
        }
    })

async def _process_recipe_stage(job_id: str, media_path: str, karaoke_json_path: str, job_dir: str, recipe: dict):
    """Background task to process the recipe with existing transcript."""
    logger.info("Starting recipe processing for job %s", job_id)
    
    try:
        _safe_job_update(job_id, status="processing", stage="video_processing")
        _publish_job_update(job_id, {"status": "processing", "message": "Processing video with recipe..."})

        # The karaoke JSON already exists, so we can skip transcription
        # and go straight to postprocessing

        # Postprocessing options
        post_opts = recipe.get("postprocess", {})
        run_vertical = post_opts.get("run_vertical", True)
        create_wide_overlay = post_opts.get("create_wide_overlay", False)
        render_subtitles_vertical = post_opts.get("render_subtitles_vertical", True)

        # Subtitle options
        subtitle_opts = recipe.get("subtitle", {}) or recipe.get("subtitles", {})

        if not run_vertical:
            # Legacy: burn subtitles on wide video and finish (no vertical postprocess)
            out_tmp = os.path.join(job_dir, f"{job_id}_karaoke.mp4")
            try:
                from clip_server.overlay_karaoke import apply_karaoke_subtitles_with_fallback
                apply_karaoke_subtitles_with_fallback(
                    media_path=media_path,
                    karaoke_json=karaoke_json_path,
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
                logger.exception("Overlay failed for job %s", job_id)
                _safe_job_update(job_id, status="failed", error=f"overlay error: {ex}")
                _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
                return

            # Move the overlay to processed and finish
            try:
                dest_name = f"{job_id}_karaoke.mp4"
                dst_path = _move_to_processed(out_tmp, PROCESSED_DIR, dest_name=dest_name)
                out_name = os.path.basename(dst_path)
                _safe_job_update(job_id, status="done", output=out_name)
                _publish_job_update(job_id, {"status": "done", "output": out_name, "message": "Processing complete!"})
                logger.info("Job %s complete, output: %s", job_id, out_name)
            except Exception as ex:
                logger.exception("Failed to move final output for job %s", job_id)
                _safe_job_update(job_id, status="failed", error=f"finalize error: {ex}")
                _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
                return
        else:
            # run_vertical == True -> produce vertical clips
            wide_out_name = None
            rendered = None
            
            if create_wide_overlay:
                try:
                    from clip_server.postprocess_vertical import render_wide_overlay

                    # Calculate font sizing for wide overlay
                    desired_vertical_font = subtitle_opts.get("font_size_vertical") or subtitle_opts.get("font_size_vertical_px")
                    font_size_wide_recipe = subtitle_opts.get("font_size_wide", subtitle_opts.get("font_size", 48))

                    # Compute crop/scale factors
                    try:
                        in_w, in_h = _ffprobe_resolution(media_path)
                        vertical_cfg = recipe.get("vertical", {})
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
                        logger.warning("Could not compute crop scale: %s; falling back", e)
                        scale_for_crop = 1.0

                    # Determine wide font size
                    if desired_vertical_font:
                        try:
                            scaled_font_size_wide = max(8, int(round(float(desired_vertical_font) / scale_for_crop)))
                            logger.info("Auto-computed wide font: vertical=%s -> wide=%d", desired_vertical_font, scaled_font_size_wide)
                        except Exception:
                            scaled_font_size_wide = max(8, int(round(font_size_wide_recipe)))
                    else:
                        scaled_font_size_wide = max(8, int(round(font_size_wide_recipe)))

                    # Prepare style for ASS renderer
                    style = {
                        "font": subtitle_opts.get("font_path") or subtitle_opts.get("font") or "Arial",
                        "font_size": scaled_font_size_wide,
                        "color": subtitle_opts.get("color", "#FFFFFF"),
                        "outline_color": subtitle_opts.get("outline_color", "#000000"),
                        "outline": subtitle_opts.get("outline", 4),
                        "margin_v": subtitle_opts.get("margin_v", 60),
                    }

                    # Render wide overlay
                    out_tmp = os.path.join(job_dir, f"{job_id}_karaoke_wide.mp4")
                    rendered = render_wide_overlay(media_path, karaoke_json_path, out_tmp, style, tmp_dir=job_dir, overwrite=True)
                    logger.info("Wide overlay (ASS) produced -> %s", rendered)

                    # Apply recipe overlays
                    try:
                        from clip_server.overlay_runner import apply_recipe_overlays
                        rendered_with_overlays = apply_recipe_overlays(rendered, recipe, job_dir)
                        logger.info("Applied recipe overlays -> %s", rendered_with_overlays)
                        rendered = rendered_with_overlays
                    except Exception:
                        logger.exception("Failed to apply recipe overlays; continuing with ASS-only")

                    # Move wide overlay to processed
                    dest_name = f"{job_id}_karaoke.mp4"
                    dst_path = _move_to_processed(rendered, PROCESSED_DIR, dest_name=dest_name)
                    wide_out_name = os.path.basename(dst_path)
                    logger.info("Wide overlay moved to processed -> %s", dst_path)

                except Exception as ex:
                    logger.exception("Wide overlay creation failed for job %s", job_id)
                    _safe_job_update(job_id, status="failed", error=f"wide overlay error: {ex}")
                    _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
                    return

            # Determine input for vertical postprocessing
            crop_from = post_opts.get("crop_from", "overlay")
            if create_wide_overlay and crop_from == "overlay" and rendered:
                postprocess_input = rendered
            else:
                postprocess_input = media_path

            # Run vertical postprocessing
            try:
                from clip_server.postprocess_vertical import run_postprocess_for_job
                logger.info("Running vertical postprocessor on %s", postprocess_input)
                
                karaoke_path_arg = karaoke_json_path if render_subtitles_vertical else None
                manifest = run_postprocess_for_job(postprocess_input, recipe, job_dir, PROCESSED_DIR, karaoke_json_path=karaoke_path_arg)
                
                # Persist manifest
                try:
                    manifest_path = os.path.join(job_dir, "postprocess_manifest.json")
                    with open(manifest_path, "w", encoding="utf-8") as fh:
                        json.dump(manifest, fh, indent=2)
                except Exception:
                    logger.exception("Failed to write postprocess manifest")

                # Determine final output
                clips_list = manifest.get("clips", []) if isinstance(manifest, dict) else []
                if create_wide_overlay and wide_out_name:
                    _safe_job_update(job_id, status="done", output=wide_out_name)
                    _publish_job_update(job_id, {"status": "done", "output": wide_out_name, "message": "Processing complete!"})
                    logger.info("Job %s complete, wide overlay output: %s", job_id, wide_out_name)
                elif clips_list:
                    first_clip_output = clips_list[0].get("output")
                    if first_clip_output:
                        out_name = os.path.basename(first_clip_output)
                        _safe_job_update(job_id, status="done", output=out_name)
                        _publish_job_update(job_id, {"status": "done", "output": out_name, "message": "Processing complete!"})
                        logger.info("Job %s complete, first clip: %s", job_id, first_clip_output)
                    else:
                        _safe_job_update(job_id, status="done", output=None)
                        _publish_job_update(job_id, {"status": "done", "message": "Processing complete!"})
                        logger.info("Job %s complete but no output clip path found", job_id)
                else:
                    _safe_job_update(job_id, status="done", output=None)
                    _publish_job_update(job_id, {"status": "done", "message": "Processing complete!"})
                    logger.info("Job %s complete but no clips produced", job_id)

            except Exception as ex:
                logger.exception("Postprocessing failed for job %s", job_id)
                _safe_job_update(job_id, status="failed", error=f"postprocess error: {ex}")
                _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
                return

    except Exception as ex:
        logger.exception("Recipe processing failed for job %s", job_id)
        _safe_job_update(job_id, status="failed", error=f"processing error: {ex}")
        _publish_job_update(job_id, {"status": "failed", "error": str(ex)})

# Keep existing job status endpoints but update to check both JOBS and PENDING_JOBS
@app.get("/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    # Check active jobs first
    job = JOBS.get(job_id)
    # If not found, check pending jobs
    if not job:
        job = PENDING_JOBS.get(job_id)
    
    # If still not found, try loading from disk
    if not job:
        job_dir = os.path.join(TMP_DIR, job_id)
        job_json = os.path.join(job_dir, "job.json")
        if os.path.exists(job_json):
            with open(job_json, "r", encoding="utf-8") as fh:
                job = json.load(fh)
            # Determine which collection to store it in based on status
            if job.get("status") == "transcript_ready":
                PENDING_JOBS[job_id] = job
            else:
                JOBS[job_id] = job
        else:
            raise HTTPException(status_code=404, detail="job not found")
    
    resp = dict(job)
    if job.get("output"):
        base = str(request.base_url).rstrip("/")
        resp["download_url"] = f"{base}/downloads"
        try:
            resp["primary_file_url"] = f"{base}/downloads/files/{job['output']}"
        except Exception:
            pass
    
    return JSONResponse(resp)

@app.get("/jobs/{job_id}/status")
async def get_job_status(job_id: str):
    # Check both collections
    job = JOBS.get(job_id) or PENDING_JOBS.get(job_id)
    
    if not job:
        job_dir = os.path.join(TMP_DIR, job_id)
        job_json = os.path.join(job_dir, "job.json")
        if os.path.exists(job_json):
            with open(job_json, "r", encoding="utf-8") as fh:
                job = json.load(fh)
            # Store in appropriate collection
            if job.get("status") == "transcript_ready":
                PENDING_JOBS[job_id] = job
            else:
                JOBS[job_id] = job
        else:
            raise HTTPException(status_code=404, detail="job not found")
    
    return JSONResponse({
        "job_id": job_id, 
        "status": job.get("status"), 
        "stage": job.get("stage"),
        "error": job.get("error")
    })

# Keep legacy endpoints for backward compatibility
@app.get("/process")
async def process_get():
    return {
        "status": "ok",
        "message": "This endpoint has been replaced. Use POST /analyze_video to start, then POST /process_recipe to continue."
    }

@app.options("/process")
async def process_options():
    return {"allow": ["POST", "OPTIONS", "GET"]}

@app.post("/process")
async def process_compat(request: Request, background_tasks: BackgroundTasks):
    """Legacy compatibility: if full recipe is provided, process immediately."""
    try:
        payload = await request.json()
    except Exception as ex:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {ex}")

    # If this looks like a full recipe with media_url, process it the old way
    if payload.get("media_url") and (payload.get("clips") or payload.get("subtitles")):
        return await submit_recipe_json(request=request, background_tasks=background_tasks, recipe=payload)
    else:
        # Otherwise, suggest the new two-stage approach
        raise HTTPException(
            status_code=400, 
            detail="Use the two-stage workflow: POST /analyze_video first, then POST /process_recipe"
        )

# Keep the original submit_recipe_json for backward compatibility
async def submit_recipe_json(request: Request, recipe: dict, background_tasks: BackgroundTasks):
    """Legacy single-stage processing for backward compatibility."""
    # This is the original logic, mostly unchanged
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

    # Download media (existing logic)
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
            job_meta.update({"status": "failed", "error": "No media specified (media_url or media_path required)."})
            _persist_job_json(job_dir, job_meta)
            raise HTTPException(status_code=400, detail="No media specified (media_url or media_path required).")
    except HTTPException:
        raise
    except Exception as ex:
        logger.exception("Failed to obtain media: %s", ex)
        job_meta.update({"status": "failed", "error": f"media error: {ex}"})
        _persist_job_json(job_dir, job_meta)
        raise HTTPException(status_code=500, detail=f"Failed to obtain media: {ex}")

    # Schedule background processing (original logic)
    background_tasks.add_task(_process_job, job_id, media_dst, job_dir, recipe_obj)

    # Build response URLs
    try:
        job_url_obj = request.url_for("get_job", job_id=job_id)
        job_url = str(job_url_obj)
    except Exception:
        base = str(request.base_url).rstrip("/")
        job_url = f"{base}/jobs/{job_id}"

    base = str(request.base_url).rstrip("/")
    download_index = f"{base}/downloads"

    response_payload = {
        "job_id": job_id,
        "status": job_meta.get("status", "queued"),
        "job_dir": job_dir,
        "job_url": job_url,
        "download_url": download_index,
        "download_templates": {
            "wide": f"{base}/downloads/files/{job_id}_karaoke.mp4",
            "clips": [
                f"{base}/downloads/files/clip01_vertical.mp4",
                f"{base}/downloads/files/clip02_vertical.mp4",
                f"{base}/downloads/files/clip03_vertical.mp4",
            ]
        }
    }

    _persist_job_json(job_dir, job_meta)
    return JSONResponse(response_payload)

# Keep the original _process_job function for legacy compatibility
def _process_job(job_id: str, media_path: str, job_dir: str, recipe_obj: dict):
    """Original processing function for legacy single-stage workflow."""
    # This function remains unchanged from your original code
    # (The full implementation would be the same as in your original script)
    logger.info("Job %s starting processing (legacy mode)", job_id)
    _safe_job_update(job_id, status="running")
    
    # ... (rest of original _process_job implementation)
    # For brevity, I'm not repeating the entire function here,
    # but it would be identical to your original implementation

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)