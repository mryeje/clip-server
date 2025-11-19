#!/usr/bin/env python3
"""
clip_server/app.py
Modified Clip-server FastAPI app for the GPT -> server pipeline with two-stage processing.
Two-stage workflow:
1. POST /analyze_video_complete - User submits YouTube URL, server extracts transcript and returns it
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
from typing import Optional, Dict, List  # Ã¢Å“â€¦ Combined import (added List)
import requests
from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Form, Request, Query  # Ã¢Å“â€¦ Added Query here
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel  # Ã¢Å“â€¦ Added for Pydantic models
from clip_server.logging_setup import configure_logging

configure_logging()
# Add near top (after imports) or in a constants section
SAFE_REFRAME_LOG_PREFIX = "[reframe-guard]"

# Multi-recipe support: Statuses that allow recipe processing
RECIPE_REUSABLE_STATUSES = {
    "transcript_ready",  # Initial state - fresh transcript
    "done",              # Completed previous recipe - ENABLES MULTI-RECIPE
    "failed"             # Allow retry after failure
}

from clip_server.youtube_captions import fetch_youtube_transcript_segments, extract_video_id, youtube_subtitles_via_ytdlp

# ========== BOUNDARY DETECTION IMPORT ==========
try:
    from boundary_detection import BoundaryDetector, _get_first_word_at_boundary_simple, RED_FLAG_START_WORDS
    BOUNDARY_DETECTION_AVAILABLE = True
except ImportError:
    BOUNDARY_DETECTION_AVAILABLE = False
    import logging
    logger = logging.getLogger("clip_server")
    logger.warning("Ã¢Å¡Â Ã¯Â¸Â  Boundary detection not available. Place boundary_detection.py in project root.")
# ========== END BOUNDARY DETECTION ==========
# Configuration (keeping existing setup)
REPO_ROOT = os.path.abspath(".")
TMP_DIR = os.path.join(REPO_ROOT, "tmp")
PROCESSED_DIR = os.path.join(REPO_ROOT, "clips", "processed")
UPLOADS_DIR = os.path.join(REPO_ROOT, "clips", "incoming")
CLIPS_DIR = os.path.join(REPO_ROOT, "clips")
FONTS_DIR = os.path.join(REPO_ROOT, "fonts")
PREFER_YOUTUBE_CAPTIONS = False

# Workflow detection threshold (matches GPT instructions and postprocess_vertical.py)
WORKFLOW_DURATION_THRESHOLD = 1800  # 30 minutes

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

# ========== PYDANTIC MODELS FOR CONTEXT-AWARE ENDPOINTS ==========
class TranscriptSegmentRequest(BaseModel):
    """Request specific transcript segments with context."""
    indices: Optional[List[int]] = None
    timestamps: Optional[List[float]] = None
    buffer_segments: int = 10
    buffer_seconds: Optional[float] = None

class SegmentContextResponse(BaseModel):
    """Response with enriched segment context."""
    job_id: str
    total_segments: int
    segments: List[dict]
    word_timings: List[dict]
    suggested_boundaries: Optional[dict] = None
# ========== END PYDANTIC MODELS ==========

# Serve raw processed files at /downloads/files/<job_id>/<filename>
app.mount("/downloads/files", StaticFiles(directory=PROCESSED_DIR), name="downloads_files")
async def downloads_index(request: Request):
    """HTML index listing all files in per-job folders inside PROCESSED_DIR."""
    try:
        entries = []
        for job_id in sorted(os.listdir(PROCESSED_DIR)):
            job_dir = os.path.join(PROCESSED_DIR, job_id)
            if os.path.isdir(job_dir):
                for fn in os.listdir(job_dir):
                    full = os.path.join(job_dir, fn)
                    if os.path.isfile(full):
                        entries.append((job_id, fn))
    except Exception:
        entries = []
    base = str(request.base_url).rstrip("/")
    items = []
    for job_id, fn in entries:
        url = f"{base}/downloads/files/{job_id}/{fn}"
        items.append(f'<li><a href=''>{job_id}/{fn}</a></li>')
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
def _create_job_dir(job_id: str):
    job_dir = os.path.join(TMP_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    # --- Limit TMP_DIR child folders to 5, delete oldest if exceeded ---
    try:
        # List all subdirs in TMP_DIR
        folders = [os.path.join(TMP_DIR, d) for d in os.listdir(TMP_DIR) if os.path.isdir(os.path.join(TMP_DIR, d))]
        if len(folders) > 5:
            # Sort by creation/modification time (oldest first)
            folders.sort(key=lambda x: os.path.getmtime(x))
            # Remove oldest until only 5 remain
            for folder_to_delete in folders[:-5]:
                try:
                    shutil.rmtree(folder_to_delete)
                    logger.info(f"Deleted old tmp job folder: {folder_to_delete}")
                except Exception as e:
                    logger.warning(f"Failed to delete old tmp job folder {folder_to_delete}: {e}")
    except Exception as e:
        logger.warning(f"Error while limiting tmp job folders: {e}")
    return job_dir
    
def _create_job_output_dir_with_limit(job_id: str, processed_base_dir: str, max_folders: int = 5):
    """
    Create job-specific output directory and limit total folders to max_folders.
    Automatically deletes oldest folders when limit is exceeded.
    
    Args:
        job_id: Job identifier
        processed_base_dir: Base processed directory (e.g., PROCESSED_DIR)
        max_folders: Maximum number of job folders to keep (default: 5)
    
    Returns:
        str: Path to the created job output directory
    """
    # Create the job-specific directory
    job_output_dir = os.path.join(processed_base_dir, job_id)
    os.makedirs(job_output_dir, exist_ok=True)
    
    # Limit the number of job folders in processed_base_dir
    try:
        # List all subdirectories in PROCESSED_DIR
        folders = [
            os.path.join(processed_base_dir, d) 
            for d in os.listdir(processed_base_dir) 
            if os.path.isdir(os.path.join(processed_base_dir, d))
        ]
        
        if len(folders) > max_folders:
            # Sort by modification time (oldest first)
            folders.sort(key=lambda x: os.path.getmtime(x))
            
            # Calculate how many to delete
            num_to_delete = len(folders) - max_folders
            
            # Delete oldest folders
            for folder_to_delete in folders[:num_to_delete]:
                try:
                    shutil.rmtree(folder_to_delete)
                    logger.info(f"Deleted old processed job folder: {folder_to_delete}")
                except Exception as e:
                    logger.warning(f"Failed to delete old processed job folder {folder_to_delete}: {e}")
    
    except Exception as e:
        logger.warning(f"Error while limiting processed job folders: {e}")
    
    return job_output_dir 
 
def _persist_job_json(job_dir, job_data):
    """Persist job metadata to disk safely"""
    if not job_dir:
        logger.error("Cannot persist job: job_dir is None or empty")
        return

    if not os.path.exists(job_dir):
        logger.warning(f"Job directory does not exist, creating: {job_dir}")
        try:
            os.makedirs(job_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"Failed to create job directory {job_dir}: {e}")
            return

    try:
        job_file_path = os.path.join(job_dir, "job.json")
        with open(job_file_path, "w", encoding="utf-8") as fh:
            json.dump(job_data, fh, indent=2)
        logger.debug(f"Job metadata persisted to {job_file_path}")
    except Exception as e:
        logger.error(f"Failed to persist job metadata to {job_dir}: {e}")
def _safe_job_update(job_id: str = None, **kwargs):
    """Update job metadata safely"""
    if job_id is None:
        logger.debug("_safe_job_update called without job_id - skipping")
        return

    # Get existing job from either collection (multi-recipe support)
    job = PENDING_JOBS.get(job_id) or JOBS.get(job_id)
    if not job:
        # Create new job if not found
        job = {"id": job_id}

    # Update job with new data
    job.update(kwargs)

    # Ensure job_dir exists - this is critical!
    if "job_dir" not in job or not job["job_dir"]:
        try:
            job["job_dir"] = _create_job_dir(job_id)
            logger.debug(f"Created job directory for {job_id}: {job['job_dir']}")
        except Exception as e:
            logger.error(f"Failed to create job directory for {job_id}: {e}")
            job["job_dir"] = None

    # Store back in the correct collection (multi-recipe support)
    if job_id in JOBS:
        JOBS[job_id] = job
    else:
        PENDING_JOBS[job_id] = job

    # Persist to disk (with error handling)
    try:
        _persist_job_json(job["job_dir"], job)
    except Exception as e:
        logger.error(f"Failed to persist job {job_id}: {e}")
        # Don't fail the entire operation if persistence fails
# Startup event handler
        # Don't fail the entire operation if persistence fails

# ========== HELPER FUNCTIONS FOR CONTEXT-AWARE ENDPOINTS ==========
def find_segment_index_by_timestamp(segments: List[dict], timestamp: float) -> int:
    """Find the segment index containing or nearest to a timestamp."""
    for idx, seg in enumerate(segments):
        if seg["start"] <= timestamp <= seg["end"]:
            return idx
    
    # If not found, return nearest
    nearest_idx = 0
    min_diff = abs(segments[0]["start"] - timestamp)
    
    for idx, seg in enumerate(segments):
        diff = min(abs(seg["start"] - timestamp), abs(seg["end"] - timestamp))
        if diff < min_diff:
            min_diff = diff
            nearest_idx = idx
    
    return nearest_idx

def detect_sentence_boundaries(words: List[dict], window_start: float, window_end: float) -> dict:
    """Detect natural sentence boundaries in a word list."""
    boundaries = []
    
    for word in words:
        word_text = word.get("word", "").strip()
        # Punctuation indicates sentence boundary
        if word_text.endswith((".", "?", "!")):
            boundaries.append({
                "timestamp": word["end"],
                "type": "punctuation",
                "word": word_text
            })
    
    # Find boundaries closest to window edges
    start_boundary = None
    end_boundary = None
    
    for b in boundaries:
        if b["timestamp"] <= window_start:
            start_boundary = b  # Latest boundary before window
        if b["timestamp"] >= window_end and end_boundary is None:
            end_boundary = b  # First boundary after window
    
    return {
        "suggested_start": start_boundary["timestamp"] if start_boundary else window_start,
        "suggested_end": end_boundary["timestamp"] if end_boundary else window_end,
        "all_boundaries": boundaries
    }

def validate_and_fix_context_timestamps(segments: List[dict], suggested_start: float, suggested_end: float, all_boundaries: List[dict]) -> dict:
    """
    Validate context timestamps and fix them if they start/end with red flag words.
    
    This is Option A - server-side enforcement of red flag filtering for context endpoint.
    Prevents GPT from receiving timestamps that start with connector words.
    
    Args:
        segments: Full transcript segments with word timing
        suggested_start: The initially suggested start timestamp
        suggested_end: The initially suggested end timestamp
        all_boundaries: List of all detected sentence boundaries
        
    Returns:
        dict with validated 'start' and 'end' timestamps
    """
    validated_start = suggested_start
    validated_end = suggested_end
    
    # Validate START timestamp
    if BOUNDARY_DETECTION_AVAILABLE:
        first_word = _get_first_word_at_boundary_simple(segments, suggested_start)
        
        if first_word in RED_FLAG_START_WORDS:
            logger.warning(f"ðŸš¨ Context start {suggested_start:.2f}s begins with red flag word '{first_word}' - searching for clean alternative")
            
            # Find previous clean boundary
            for boundary in reversed(all_boundaries):
                boundary_time = boundary.get("timestamp", 0)
                if boundary_time < suggested_start - 1.0:  # At least 1s before
                    test_word = _get_first_word_at_boundary_simple(segments, boundary_time)
                    if test_word and test_word not in RED_FLAG_START_WORDS:
                        validated_start = boundary_time
                        logger.info(f"âœ… Replaced start {suggested_start:.2f}s with clean boundary {validated_start:.2f}s (starts with '{test_word}')")
                        break
        else:
            logger.debug(f"âœ… Context start {suggested_start:.2f}s is clean (starts with '{first_word}')")
    
    # Validate END timestamp (check for missing punctuation)
    # This is less critical but good to have
    if BOUNDARY_DETECTION_AVAILABLE and all_boundaries:
        # Find the boundary closest to suggested_end
        closest_boundary = None
        min_distance = float('inf')
        
        for boundary in all_boundaries:
            boundary_time = boundary.get("timestamp", 0)
            distance = abs(boundary_time - suggested_end)
            if distance < min_distance:
                min_distance = distance
                closest_boundary = boundary
        
        if closest_boundary and min_distance < 2.0:  # Within 2 seconds
            validated_end = closest_boundary["timestamp"]
            logger.debug(f"âœ… Snapped end to nearest boundary: {validated_end:.2f}s")
    
    return {
        "start": validated_start,
        "end": validated_end,
        "was_start_adjusted": validated_start != suggested_start,
        "was_end_adjusted": validated_end != suggested_end
    }

# ========== END HELPER FUNCTIONS ==========

def _analyze_transcript_boundaries(karaoke_json: dict) -> dict:
    """
    Analyze transcript for boundary detection hints.
    Returns metadata to help GPT choose better clip boundaries.
    """
    segments = karaoke_json.get("segments", [])
    
    segment_confidence = []
    pause_durations = []
    speaker_switches = []
    sentence_end_flags = []
    
    for i, seg in enumerate(segments):
        # Confidence (if available from whisperx)
        confidence = seg.get("confidence", 0.9)
        segment_confidence.append(round(confidence, 2))
        
        # Pause duration to next segment
        if i < len(segments) - 1:
            next_seg = segments[i + 1]
            pause = float(next_seg.get("start", 0)) - float(seg.get("end", 0))
            pause_durations.append(round(pause, 2))
        else:
            pause_durations.append(0.0)
        
        # Sentence end detection (punctuation)
        text = seg.get("text", "").strip()
        ends_sentence = text.endswith(('.', '?', '!'))
        sentence_end_flags.append(ends_sentence)
        
        # Speaker switch detection (using long pause as proxy)
        speaker_switches.append(pause_durations[-1] > 2.0 if pause_durations else False)
    
    return {
        "segment_confidence": segment_confidence,
        "pause_durations": pause_durations,
        "speaker_switches": speaker_switches,
        "sentence_end_flags": sentence_end_flags,
        "analysis_notes": {
            "avg_confidence": round(sum(segment_confidence) / len(segment_confidence), 3) if segment_confidence else 0,
            "long_pauses": sum(1 for p in pause_durations if p > 1.5),
            "sentence_boundaries": sum(sentence_end_flags),
            "potential_speaker_switches": sum(speaker_switches)
        }
    }

# Startup event handler
@app.on_event("startup")
async def startup_event():
    """Application startup handler"""
    logger.info("Clip server starting up...")
    await load_models_on_startup()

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
    
    
def _is_vertical_video(video_path: str) -> bool:
    """
    Check if video is already vertical (portrait orientation).
    Returns True if height > width.
    """
    try:
        width, height = _ffprobe_resolution(video_path)
        is_vertical = height > width
        logger.info(f"Video resolution check: {width}x{height} - {'VERTICAL' if is_vertical else 'HORIZONTAL'}")
        return is_vertical
    except Exception as e:
        logger.warning(f"Could not determine video orientation: {e}")
        return False
    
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
def _move_to_processed(src_path: str, processed_dir: str, dest_name: Optional[str] = None, job_id: Optional[str] = None) -> str:
    """
    Move or copy file to processed directory.
    If job_id is provided, creates subdirectory. Otherwise uses processed_dir as-is.
    """
    # Only create job subdirectory if job_id is explicitly provided
    if job_id:
        processed_dir = os.path.join(processed_dir, job_id)
    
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
            
            
 
def _build_transcript_summary(transcript_data: dict,
                              max_overview_segments: int = 50,
                              max_sample_segments: int = 30,
                              workflow: str = "STANDARD") -> dict:
    """
    Build a MINIMAL transcript summary for initial response.
    
    Args:
        transcript_data: Full transcript with segments and words
        max_overview_segments: Max segments to return in overview (default: 50)
        max_sample_segments: Number of key segments to sample with word arrays (default: 30)
        workflow: "STANDARD" or "LIVESTREAM" - STANDARD skips red flag filtering
    
    Returns ultra-compact summary that fits in API response limits.
    """
    if not transcript_data or not isinstance(transcript_data, dict):
        return {
            "total_segments": 0,
            "total_duration": 0,
            "segments_overview": [],
            "key_segments": []
        }
    
    full_segments = transcript_data.get("segments", [])
    
    # ========== OPTION B: FILTER SEGMENTS WITH RED FLAGS ==========
    # SKIP filtering for STANDARD workflow - GPT needs full transcript
    if workflow == "LIVESTREAM" and BOUNDARY_DETECTION_AVAILABLE and full_segments:
            filtered_segments = []
            filtered_count = 0
        
            for seg in full_segments:
                seg_start = seg.get("start", 0)
                # Get the first word at this segment's start time
                first_word = _get_first_word_at_boundary_simple(full_segments, seg_start)
            
                if first_word and first_word in RED_FLAG_START_WORDS:
                    # This segment starts with a red flag - exclude it
                    filtered_count += 1
                    logger.debug(f"ðŸš« Filtered segment {seg.get('index', '?')} at {seg_start:.2f}s (starts with '{first_word}')")
                else:
                    # Clean segment - include it
                    filtered_segments.append(seg)
        
            if filtered_count > 0:
                logger.info(f"ðŸ” Option B (analyze_video_complete): Filtered {filtered_count} red flag segments from transcript summary")
        
            full_segments = filtered_segments
    # ========== END OPTION B ==========
    
    # Calculate statistics
    total_duration = 0
    total_words = 0
    if full_segments:
        total_duration = max(seg.get("end", 0) for seg in full_segments)
        total_words = sum(len(seg.get("words", [])) for seg in full_segments)
    
    # STRATEGY 1: Return only FIRST N segments (not all thousands)
    compact_segments = []
    for idx in range(min(max_overview_segments, len(full_segments))):
        seg = full_segments[idx]
        compact_segments.append({
            "index": idx,
            "start": seg.get("start"),
            "end": seg.get("end"),
            "text": seg.get("text", "")[:200],  # Truncate long texts
            "word_count": len(seg.get("words", []))
        })
    
    # STRATEGY 2: Sample KEY segments with word arrays (beginning, end, evenly spaced)
    key_segments = []
    
    if len(full_segments) <= max_sample_segments:
        # Small video - include all
        key_segments = full_segments
    else:
        # Large video - sample strategically
        indices_to_sample = set()
        
        # First 5 segments
        for i in range(min(5, len(full_segments))):
            indices_to_sample.add(i)
        
        # Last 5 segments
        for i in range(max(0, len(full_segments) - 5), len(full_segments)):
            indices_to_sample.add(i)
        
        # Evenly distributed middle segments
        remaining = max_sample_segments - len(indices_to_sample)
        if remaining > 0 and len(full_segments) > 10:
            step = max(1, (len(full_segments) - 10) // remaining)
            for i in range(5, len(full_segments) - 5, step):
                if len(indices_to_sample) < max_sample_segments:
                    indices_to_sample.add(i)
        
        key_segments = [full_segments[i] for i in sorted(indices_to_sample)]
    
    return {
        "total_segments": len(full_segments),
        "total_duration": total_duration,
        "total_words": total_words,
        
        # Limited overview (first 50 segments only)
        "segments_overview": compact_segments,
        "overview_segment_count": len(compact_segments),
        
        # Key sampled segments with words
        "key_segments": key_segments,
        "key_segments_count": len(key_segments),
        
        "note": "Overview shows first 50 segments. Use /jobs/{job_id}/transcript/segments or /range for more."
    }
    
@app.get("/jobs/{job_id}/transcript/range")
async def get_transcript_range(job_id: str, start_index: int = 0, count: int = 50):
    """
    Get a range of segments by index.
    Usage: /jobs/abc123/transcript/range?start_index=50&count=50
    """
    job = PENDING_JOBS.get(job_id) or JOBS.get(job_id)
    
    if not job:
        job_dir = os.path.join(TMP_DIR, job_id)
        job_json = os.path.join(job_dir, "job.json")
        if os.path.exists(job_json):
            with open(job_json, "r", encoding="utf-8") as fh:
                job = json.load(fh)
        else:
            raise HTTPException(status_code=404, detail="Job not found")
    
    transcript = job.get("transcript", {})
    all_segments = transcript.get("segments", [])
    
    # ========== OPTION B: FILTER SEGMENTS WITH RED FLAGS ==========
    # Remove segments that start with red flag words before returning
    if BOUNDARY_DETECTION_AVAILABLE and all_segments:
        filtered_segments = []
        filtered_count = 0
        
        for seg in all_segments:
            seg_start = seg.get("start", 0)
            first_word = _get_first_word_at_boundary_simple(all_segments, seg_start)
            
            if first_word and first_word in RED_FLAG_START_WORDS:
                filtered_count += 1
                logger.debug(f"ðŸš« Filtered segment at {seg_start:.2f}s (starts with '{first_word}')")
            else:
                filtered_segments.append(seg)
        
        if filtered_count > 0:
            logger.info(f"ðŸ” Option B (transcript_range): Filtered {filtered_count} red flag segments")
        
        all_segments = filtered_segments
    # ========== END OPTION B ==========
    
    # Get requested range
    end_index = min(start_index + count, len(all_segments))
    range_segments = []
    
    for idx in range(start_index, end_index):
        if idx < len(all_segments):
            seg = all_segments[idx]
            range_segments.append({
                "index": idx,
                "start": seg.get("start"),
                "end": seg.get("end"),
                "text": seg.get("text", ""),
                "words": seg.get("words", [])
            })
    
    return JSONResponse({
        "job_id": job_id,
        "total_segments": len(all_segments),
        "start_index": start_index,
        "count": len(range_segments),
        "has_more": end_index < len(all_segments),
        "segments": range_segments
    })
 

# ========== BOUNDARY DETECTION HELPER FUNCTIONS ==========
def store_boundaries(job_id: str, boundaries: List[float]):
    """Store detected boundaries for a job."""
    try:
        job_dir = os.path.join(PROCESSED_DIR, job_id)
        os.makedirs(job_dir, exist_ok=True)
        
        boundaries_file = os.path.join(job_dir, "boundaries.json")
        
        with open(boundaries_file, 'w') as f:
            json.dump({
                "job_id": job_id,
                "boundaries": boundaries,
                "created_at": asyncio.get_event_loop().time()
            }, f)
        
        logger.info(f"[{job_id}] Stored {len(boundaries)} boundaries")
    except Exception as e:
        logger.warning(f"[{job_id}] Failed to store boundaries: {e}")


def load_boundaries(job_id: str) -> List[float]:
    """Load stored boundary timestamps for a job."""
    try:
        boundaries_file = os.path.join(PROCESSED_DIR, job_id, "boundaries.json")
        
        if not os.path.exists(boundaries_file):
            logger.debug(f"[{job_id}] No boundaries file found")
            return []
        
        with open(boundaries_file, 'r') as f:
            data = json.load(f)
            return data.get("boundaries", [])
    except Exception as e:
        logger.warning(f"[{job_id}] Failed to load boundaries: {e}")
        return []


from clip_server.boundary_detection import BoundaryDetector

def detect_boundaries_for_job(job_id: str, karaoke_json_path: str, video_path: str = None, workflow: str = "STANDARD") -> List[dict]:
    """
    Detects semantic + prosodic boundaries for a given transcript.
    
    Args:
        job_id: Job identifier for logging
        karaoke_json_path: Path to karaoke JSON
        video_path: Optional video path
        workflow: "STANDARD" or "LIVESTREAM" (default: STANDARD)
    """
    if not BOUNDARY_DETECTION_AVAILABLE:
        logger.info(f"[{job_id}] Boundary detection not available - skipping")
        return []
    
    logger = logging.getLogger("clip_server.boundary_detection")
    logger.info(f"[{job_id}] Initializing BoundaryDetector...")
    
    try:
        # Initialize detector with appropriate settings
        # Speaker detection only if HF_TOKEN available and video provided
        use_speaker = bool(os.getenv("HF_TOKEN") and video_path)
        use_scene = False  # DISABLED: Scene detection too slow (5+ min for ~9 boundaries)
        
        detector = BoundaryDetector(
            use_prosody=True,
            use_speaker=use_speaker,
            use_scene=use_scene
        )
        
        # Detect boundaries using the specified workflow
        boundaries = detector.process_karaoke_json(
            karaoke_json_path=karaoke_json_path,
            video_path=video_path if video_path and os.path.exists(video_path) else None,
            workflow=workflow
        )
        
        # Convert Boundary objects to serializable dictionaries
        serializable_boundaries = []
        for b in boundaries:
            if hasattr(b, "__dict__"):
                serializable_boundaries.append(b.__dict__)
            elif isinstance(b, (tuple, list)) and len(b) >= 2:
                serializable_boundaries.append({"start": b[0], "end": b[1]})
            else:
                serializable_boundaries.append({"start": None, "end": None})
        
        # Extract clean timestamp array
        boundary_timestamps = []
        for b in serializable_boundaries:
            if isinstance(b, dict) and "timestamp" in b:
                boundary_timestamps.append(b["timestamp"])
        boundary_timestamps.sort()
        
        logger.info(
            f"[{job_id}] Detected {len(serializable_boundaries)} boundaries using {workflow} workflow"
        )
        
        return serializable_boundaries
        
    except Exception as e:
        logger.exception(f"[{job_id}] Boundary detection failed: {e}")
        return []
# ========== END BOUNDARY DETECTION HELPERS ==========

@app.post("/analyze_video_complete")
async def analyze_video_complete(request: Request):
    """
    Single-stage analyze: Extract transcript and return compact summary.
    Returns only segment overview by default (no word arrays).
    GPT can request specific segments via /jobs/{job_id}/transcript/segments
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
    
    # Check if full mode requested (default: compact)
    compact_mode = payload.get("compact_mode", True)
    
    # Check if debug mode requested
    debug_boundaries = payload.get("debug_boundaries", False)
    
    job_id = payload.get("job_id") or uuid.uuid4().hex[:8]
    job_dir = _create_job_dir(job_id)
    
    try:
        logger.info(f"Starting synchronous transcript extraction for job {job_id} (compact={compact_mode}, debug={debug_boundaries})")

        job_meta = {
            "id": job_id,
            "status": "analyzing",
            "media_url": media_url,
            "job_dir": job_dir,
            "stage": "downloading",
            "created_at": asyncio.get_event_loop().time(),
            "debug_boundaries": debug_boundaries
        }

        PENDING_JOBS[job_id] = job_meta
        _persist_job_json(job_dir, job_meta)

        await _extract_transcript_stage(job_id, media_url, job_dir)

        timeout = 300
        start_time = asyncio.get_event_loop().time()

        while True:
            current_job = PENDING_JOBS.get(job_id)
            if not current_job:
                break

            if current_job.get("status") == "transcript_ready":
                break
            elif current_job.get("status") == "failed":
                raise Exception(current_job.get("error", "Unknown error"))
            elif (asyncio.get_event_loop().time() - start_time) > timeout:
                raise Exception("Timeout waiting for transcript")

            await asyncio.sleep(2)

        # Get final job data
        final_job = PENDING_JOBS.get(job_id) or {}
        transcript_data = final_job.get("transcript", {})

        # ========== CRITICAL FIX: Use UNFILTERED data for workflow detection ==========
        # Get raw segment data BEFORE any filtering
        raw_segments = transcript_data.get("segments", [])
        if raw_segments:
            actual_video_duration = max(seg.get("end", 0) for seg in raw_segments)
            actual_total_segments = len(raw_segments)
        else:
            actual_video_duration = 0
            actual_total_segments = 0

        # STANDARD for short videos (<30 min), LIVESTREAM for long videos
        workflow = "STANDARD" if actual_video_duration < WORKFLOW_DURATION_THRESHOLD else "LIVESTREAM"
        logger.info(f"Video duration: {actual_video_duration:.1f}s ({actual_total_segments} segments), using {workflow} workflow for transcript summary")
        # ========== END FIX ==========

        # Build compact summary (may filter segments for display, but doesn't affect our totals)
        transcript_summary = _build_transcript_summary(
            transcript_data,
            max_overview_segments=50,
            max_sample_segments=30,
            workflow=workflow
        )

        base_url = str(request.base_url).rstrip("/")
        response_data = {
            "job_id": job_id,
            "status": "transcript_ready",
            "media_url": media_url,
            "summary": transcript_summary,
            "video_duration": actual_video_duration,      # ✅ FIXED: Use actual unfiltered duration
            "total_segments": actual_total_segments,      # ✅ FIXED: Use actual unfiltered count
            "continue_url": f"{base_url}/process_recipe",
            "fetch_segments_url": f"{base_url}/jobs/{job_id}/transcript/segments?indices=X,Y,Z",
            "fetch_range_url": f"{base_url}/jobs/{job_id}/transcript/range?start_index=X&count=Y",
            "message": "Ready for recipe. Use fetch URLs for additional segments."
        }
        
        # ========== ADD BOUNDARY DETECTION TO RESPONSE ==========
        # Include boundaries in response if available
        valid_boundaries = final_job.get("valid_boundaries", [])
        if valid_boundaries:
            MAX_BOUNDARIES_PER_PAGE = 250

            # Split boundaries into manageable pages
            pages = [
                valid_boundaries[i:i + MAX_BOUNDARIES_PER_PAGE]
                for i in range(0, len(valid_boundaries), MAX_BOUNDARIES_PER_PAGE)
            ]

            # Save each page to tmp
            for idx, page in enumerate(pages, 1):
                page_path = os.path.join(job_dir, f"boundaries_page_{idx}.json")
                with open(page_path, "w", encoding="utf-8") as f:
                    json.dump(page, f)

            logger.info(f"[{job_id}] Cached transcript boundaries: {len(valid_boundaries)} Ã¢â€ â€™ {len(pages)} page(s)")

            # Ã¢Å“â€¦ ADD to existing response instead of replacing

            # Extract clean timestamp array for GPT
            boundary_timestamps = []
            for b in valid_boundaries:
                if isinstance(b, dict) and "timestamp" in b:
                    boundary_timestamps.append(round(b["timestamp"], 3))
            boundary_timestamps.sort()

            response_data["valid_boundaries"] = pages[0]  # First page only (250 boundaries)
            response_data["boundary_count"] = len(valid_boundaries)
            response_data["boundary_pages"] = len(pages)
            response_data["boundary_fetch_url"] = f"{base_url}/jobs/{job_id}/boundaries/page/{{page_num}}"
            response_data["boundary_timestamps"] = boundary_timestamps  # Clean array for GPT

        # ========== END BOUNDARY RESPONSE ==========
        
        # Add debug info if available
        if final_job.get("debug_info"):
            response_data["debug_info"] = final_job["debug_info"]
        
        return JSONResponse(response_data)

    except Exception as e:
        logger.error(f"Synchronous transcript extraction failed for job {job_id}: {e}")
        if job_id in PENDING_JOBS:
            PENDING_JOBS[job_id]["status"] = "failed"
            PENDING_JOBS[job_id]["error"] = str(e)
            _persist_job_json(job_dir, PENDING_JOBS[job_id])
        raise HTTPException(status_code=500, detail=f"Transcript extraction failed: {str(e)}")
        
# Around line 1130-1145, replace this section:

@app.get("/jobs/{job_id}/transcript/segments")
async def get_transcript_segments_simple(
    job_id: str,
    indices: str = Query(..., description="Comma-separated segment indices, e.g., '500,501,502'")
):
    """
    Simple GET endpoint to retrieve specific segments.
    
    Example: GET /jobs/abc123/transcript/segments?indices=500,501,502
    """
    try:
        index_list = [int(i.strip()) for i in indices.split(",")]
    except ValueError:
        raise HTTPException(400, "Invalid indices format. Use comma-separated integers.")
    
    # FIX: Convert Pydantic model to dict before passing
    request_obj = TranscriptSegmentRequest(indices=index_list, buffer_segments=0)
    request_dict = {
        "indices": request_obj.indices,
        "timestamps": request_obj.timestamps,
        "buffer_segments": request_obj.buffer_segments,
        "buffer_seconds": request_obj.buffer_seconds
    }
    return await get_transcript_context(job_id, request_dict)

@app.post("/jobs/{job_id}/transcript/context")
async def get_transcript_context(job_id: str, request: dict):
    """
    Get transcript context for a topic/timestamp.
    
    Request body:
    {
        "topic": "OEM Parts Discussion",              # Optional: topic description
        "approximate_timestamp": 754.0,               # Required: center timestamp
        "buffer_segments": 20,                        # Optional: segment buffer size
        "window_mode": "standard" | "hybrid",         # NEW: workflow mode
        "center_timestamp": 754.0                     # NEW: alias for approximate_timestamp
    }
    
    Modes:
    - "standard" (default): 8 segment buffer (LIVE workflow)
    - "hybrid": 75 segment buffer each side = 150 total (HYBRID workflow)
    
    Returns segments with context buffer and suggested boundaries.
    """
    # Support both parameter names for timestamp
    center_timestamp = request.get("center_timestamp") or request.get("approximate_timestamp")
    topic = request.get("topic", "")
    
   # NEW: Window mode determines buffer size
    # Auto-detect mode from buffer_segments if window_mode not provided
    window_mode = request.get("window_mode")
    buffer_segments = request.get("buffer_segments")
    
    # Default buffer sizes by mode
    DEFAULT_BUFFERS = {
        "standard": 8,    # LIVE workflow: small context
        "hybrid": 75      # HYBRID workflow: large context (75 before + 75 after = 150 total)
    }
    
    # Auto-detect window_mode if not provided
    if window_mode is None and buffer_segments is not None:
        # If buffer >= 50, assume hybrid mode
        window_mode = "hybrid" if buffer_segments >= 50 else "standard"
    elif window_mode is None:
        # No mode and no buffer specified - use standard default
        window_mode = "standard"
    
    # Set buffer_segments from mode default if not provided
    if buffer_segments is None:
        buffer_segments = DEFAULT_BUFFERS.get(window_mode, 8)
    
    logger.info(
        f"Context request for job {job_id}: topic={topic}, timestamp={center_timestamp}, "
        f"window_mode={window_mode}, buffer={buffer_segments}"
    )
    
    approximate_timestamp = center_timestamp  # Use this variable name in rest of function
    
    # CRITICAL FIX: Look for transcript in BOTH locations
    karaoke_path_global = os.path.join(CLIPS_DIR, f"{job_id}_karaoke.json")
    karaoke_path_job = os.path.join(TMP_DIR, job_id, f"{job_id}_karaoke.json")
    
    # Try job-specific path first, then global
    if os.path.exists(karaoke_path_job):
        karaoke_path = karaoke_path_job
    elif os.path.exists(karaoke_path_global):
        karaoke_path = karaoke_path_global
    else:
        raise HTTPException(404, f"Transcript not found for job {job_id}")
    
    with open(karaoke_path, "r", encoding="utf-8") as f:
        karaoke = json.load(f)
    
    segments = karaoke.get("segments", [])
    
    if not segments:
        raise HTTPException(404, "No segments in transcript")
    
    # Find target segment index
    target_idx = 0
    
    if approximate_timestamp is not None:
        # Find segment containing or nearest to timestamp
        target_idx = find_segment_index_by_timestamp(segments, approximate_timestamp)
        logger.info(f"Timestamp {approximate_timestamp}s maps to segment index {target_idx}")
    else:
        # No timestamp - search by topic keywords (fallback)
        topic_lower = topic.lower()
        best_match_idx = 0
        best_score = 0
        
        for idx, seg in enumerate(segments):
            seg_text = seg.get("text", "").lower()
            # Simple keyword matching
            keywords = topic_lower.split()
            score = sum(1 for kw in keywords if kw in seg_text)
            
            if score > best_score:
                best_score = score
                best_match_idx = idx
        
        target_idx = best_match_idx
        logger.info(f"Topic '{topic}' matched to segment index {target_idx} (score: {best_score})")
    
    # CRITICAL FIX: Validate target_idx is within bounds
    if target_idx < 0 or target_idx >= len(segments):
        logger.error(f"Invalid target_idx {target_idx} for {len(segments)} segments")
        target_idx = min(max(0, target_idx), len(segments) - 1)
        logger.info(f"Clamped target_idx to {target_idx}")
    
    # Calculate buffer window
    start_idx = max(0, target_idx - buffer_segments)
    end_idx = min(len(segments), target_idx + buffer_segments + 1)
    
    # Extract segments in window
    result_segments = []
    all_words = []
    
    # CRITICAL FIX: Track actual time boundaries of buffer window
    buffer_start_time = None
    buffer_end_time = None
    
    for idx in range(start_idx, end_idx):
        seg = segments[idx]
        
        # Track min/max times across ALL buffered segments
        if buffer_start_time is None:
            buffer_start_time = seg["start"]
        buffer_end_time = seg["end"]  # Continuously update to last segment's end
        
        # ========== NEW: Strip word arrays for hybrid mode to reduce size ==========
        if window_mode == "hybrid":
            # For hybrid mode, only include text (GPT doesn't need word-level timing)
            result_segments.append({
                "index": idx,
                "start": seg["start"],
                "end": seg["end"],
                "text": seg["text"],
                "is_target": idx == target_idx,
                "word_count": len(seg.get("words", []))  # Just the count, not the data
            })
        else:
            # For standard mode, include full word arrays
            result_segments.append({
                "index": idx,
                "start": seg["start"],
                "end": seg["end"],
                "text": seg["text"],
                "is_target": idx == target_idx,
                "words": seg.get("words", [])
            })
        # ========== END NEW ==========
        
        all_words.extend(seg.get("words", []))
    
    # CRITICAL FIX: Safe boundary detection using buffer window times
    suggested_boundaries = None
    try:
        if target_idx < len(segments) and buffer_start_time is not None and buffer_end_time is not None:
            # Use BUFFER WINDOW boundaries, not single segment
            suggested_boundaries = detect_sentence_boundaries(
                all_words,
                buffer_start_time,  # Ã¢â€ Â Use buffer start, not target start
                buffer_end_time     # Ã¢â€ Â Use buffer end, not target end
            )
            
            
            # ========== OPTION A: RED FLAG VALIDATION ==========
            # Validate and fix timestamps that start with red flag words
            if BOUNDARY_DETECTION_AVAILABLE:
                validated = validate_and_fix_context_timestamps(
                    segments=segments,
                    suggested_start=suggested_boundaries["suggested_start"],
                    suggested_end=suggested_boundaries["suggested_end"],
                    all_boundaries=suggested_boundaries.get("all_boundaries", [])
                )
                
                # Override with validated timestamps
                suggested_boundaries["suggested_start"] = validated["start"]
                suggested_boundaries["suggested_end"] = validated["end"]
                
                # Add validation metadata for debugging
                if validated["was_start_adjusted"] or validated["was_end_adjusted"]:
                    suggested_boundaries["validation_applied"] = True
                    suggested_boundaries["adjustments"] = {
                        "start_adjusted": validated["was_start_adjusted"],
                        "end_adjusted": validated["was_end_adjusted"]
                    }
            # ========== END OPTION A ==========
            
            # Override with buffer window times (or validated times if adjusted)
            if "validation_applied" not in suggested_boundaries:
                suggested_boundaries["suggested_start"] = buffer_start_time
                suggested_boundaries["suggested_end"] = buffer_end_time
    except Exception as e:
        logger.warning(f"Boundary detection failed: {e}")
        suggested_boundaries = {
            "suggested_start": buffer_start_time,
            "suggested_end": buffer_end_time
        }
    
    
    # ========== OPTION B: FILTER SEGMENTS ARRAY ==========
    # Remove segments that start with red flag words from the returned array
    # This prevents GPT from accessing raw timestamps that were filtered out
    if BOUNDARY_DETECTION_AVAILABLE and result_segments:
        filtered_segments = []
        filtered_count = 0
        
        for seg in result_segments:
            seg_start = seg['start']
            first_word = _get_first_word_at_boundary_simple(segments, seg_start)
            
            if first_word and first_word in RED_FLAG_START_WORDS:
                # This segment starts with a red flag - exclude it
                filtered_count += 1
                logger.debug(f"ðŸš« Filtered out segment at {seg_start:.2f}s (starts with '{first_word}')")
            else:
                # Clean segment - include it
                filtered_segments.append(seg)
        
        if filtered_count > 0:
            logger.info(f"ðŸ” Option B: Filtered {filtered_count} red flag segments from context response")
        
        result_segments = filtered_segments
    # ========== END OPTION B ==========
    
    # NEW: Calculate window metadata
    window_duration = buffer_end_time - buffer_start_time if buffer_start_time and buffer_end_time else 0
    segment_count = len(result_segments)
    
    return {
        "job_id": job_id,
        "topic": topic,
        "total_segments": len(segments),
        "target_index": target_idx,
        "retrieved_indices": list(range(start_idx, end_idx)),
        "context_window": {
            "start_time": buffer_start_time,
            "end_time": buffer_end_time,
            "duration": round(window_duration, 2),
            "segment_count": segment_count,
            "note": "For hybrid mode: GPT has full control over boundary selection within this window"
        },
        "segments": result_segments,
        "word_timings": all_words,
        "suggested_boundaries": suggested_boundaries,
        "window_metadata": {
            "mode": window_mode,
            "buffer_segments": buffer_segments,
            "center_timestamp": approximate_timestamp,
            "note": f"Window mode '{window_mode}' with {segment_count} segments providing {round(window_duration / 60, 1)} min context"
        },
        "clip_guidance": {
            "min_duration": 45,
            "target_duration": 90 if window_mode == "hybrid" else 120,
            "max_duration": 180,
            "process": "HYBRID: Full GPT control - scan for natural boundaries. STANDARD: Use suggested_boundaries + extend."
        }
    }  
        
        
async def _extract_transcript_stage(job_id: str, media_url: str, job_dir: str):
    """Extract transcript for a given YouTube video (cached or fresh)."""
    logger.info(f"Starting transcript extraction for job {job_id}")

    try:
        loop = asyncio.get_event_loop()
        job_meta = PENDING_JOBS.get(job_id, {})
        job_meta.update({"status": "downloading", "stage": "video_download"})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "downloading", "message": "Downloading video..."})

        # ---------------------------------------------------------------
        # Ã°Å¸Å½Â¥ Download or locate video
        # ---------------------------------------------------------------
        vid_id = _extract_yt_id(media_url)
        karaoke_json_global = os.path.join(CLIPS_DIR, f"{vid_id}_karaoke.json")
        karaoke_json_job = os.path.join(job_dir, f"{job_id}_karaoke.json")

        existing_path = _find_existing_youtube_file_by_id(vid_id, CLIPS_DIR) if vid_id else None
        if existing_path:
            media_path = existing_path
            logger.info(f"Using existing video file: {media_path}")
        else:
            media_path = await loop.run_in_executor(None, lambda: _download_youtube(media_url, CLIPS_DIR))
            logger.info(f"Downloaded video to: {media_path}")

        is_vertical_input = _is_vertical_video(media_path)
        job_meta["media_path"] = media_path
        job_meta["is_vertical_input"] = is_vertical_input
        _persist_job_json(job_dir, job_meta)

        # ---------------------------------------------------------------
        # Ã°Å¸Â§Â  If transcript already cached, reuse it
        # ---------------------------------------------------------------
        if os.path.exists(karaoke_json_global):
            shutil.copy2(karaoke_json_global, karaoke_json_job)
            logger.info(f"Using existing transcript file: {karaoke_json_global}")

            with open(karaoke_json_job, "r", encoding="utf-8") as f:
                transcript_data = json.load(f)

            job_meta["karaoke_json_path"] = karaoke_json_job

            try:
                video_info = {
                    "video_id": vid_id,
                    "resolution": _ffprobe_resolution(media_path),
                    "file_path": media_path,
                    "is_vertical": is_vertical_input,
                }
            except Exception as ex:
                logger.warning(f"Could not extract video info: {ex}")
                video_info = {"video_id": vid_id, "file_path": media_path}

            # -----------------------------------------------------------
            # ========== BOUNDARY DETECTION (cached transcript) ==========
            # -----------------------------------------------------------
            try:
                # Determine workflow based on video duration
                video_duration = 0
                if transcript_data and "segments" in transcript_data:
                    segments = transcript_data["segments"]
                    if segments:
                        video_duration = max(seg.get("end", 0) for seg in segments)
                
                # STANDARD for short videos (<30 min), LIVESTREAM for long videos
                workflow = "STANDARD" if video_duration < WORKFLOW_DURATION_THRESHOLD else "LIVESTREAM"
                logger.info(f"[{job_id}] Video duration: {video_duration:.1f}s, using {workflow} workflow")
                
                valid_boundaries = detect_boundaries_for_job(job_id, karaoke_json_job, media_path, workflow=workflow)

                # ---- NEW PAGED RESPONSE STRUCTURE ----
                PAGE_SIZE = 250
                pages = []
                def _to_jsonable(b):
                    return b if isinstance(b, dict) else {
                        "timestamp": getattr(b, "timestamp", None),
                        "confidence": getattr(b, "confidence", None),
                        "signals": getattr(b, "signals", []),
                        "note": getattr(b, "note", "")
                    }
                for i in range(0, len(valid_boundaries), PAGE_SIZE):
                    chunk = valid_boundaries[i:i+PAGE_SIZE]
                    pages.append([_to_jsonable(b) for b in chunk])

                job_meta["valid_boundaries"] = valid_boundaries
                job_meta["boundary_count"] = len(valid_boundaries)
                job_meta["boundary_pages"] = pages

                logger.info(f"[{job_id}] Cached transcript boundaries: {len(valid_boundaries)} "
                            f"Ã¢â€ â€™ {len(pages)} page(s)")
            except Exception as e:
                logger.warning(f"[{job_id}] Boundary detection failed (cached): {e}")
                job_meta["valid_boundaries"] = []
                job_meta["boundary_count"] = 0
            # -----------------------------------------------------------
            # ========== END BOUNDARY DETECTION =========================
            # -----------------------------------------------------------

            # ========== CRITICAL FIX: Update status for waiting loop ==========
            job_meta.update({
                "status": "transcript_ready",
                "stage": "waiting_for_recipe",
                "transcript": transcript_data,
                "video_info": video_info,
                "karaoke_json_path": karaoke_json_job,
                "media_path": media_path,
                "is_vertical_input": is_vertical_input,
            })
            PENDING_JOBS[job_id] = job_meta
            # ========== END FIX ==========

            _persist_job_json(job_dir, job_meta)
            _publish_job_update(job_id, {
                "status": "transcript_ready",
                "message": "Transcript ready (cached from previous job). Send recipe to continue.",
                "transcript": transcript_data,
                "video_info": video_info,
                "karaoke_json_path": karaoke_json_job
            })
            logger.info(f"Transcript extraction completed for job {job_id} (cached)")
            return

        # ---------------------------------------------------------------
        # Ã°Å¸Å½â„¢Ã¯Â¸Â Run WhisperX transcription
        # ---------------------------------------------------------------
        job_meta.update({"status": "transcribing", "stage": "whisper_transcription"})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "transcribing", "message": "Extracting transcript..."})

        try:
            from clip_server.transcribe import run_whisperx_and_write_karaoke_json
            await loop.run_in_executor(None, lambda: run_whisperx_and_write_karaoke_json(media_path, karaoke_json_global))
            shutil.copy2(karaoke_json_global, karaoke_json_job)
            logger.info(f"Transcription completed: {karaoke_json_global}")
        except Exception as ex:
            logger.exception(f"Transcription failed for job {job_id}: {ex}")
            job_meta.update({"status": "failed", "error": str(ex)})
            _persist_job_json(job_dir, job_meta)
            _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return

        # ---------------------------------------------------------------
        # Ã°Å¸Â§Â¾ Load transcript data
        # ---------------------------------------------------------------
        try:
            with open(karaoke_json_job, "r", encoding="utf-8") as f:
                transcript_data = json.load(f)
        except Exception as ex:
            logger.exception(f"Failed to load transcript JSON for job {job_id}")
            job_meta.update({"status": "failed", "error": str(ex)})
            _persist_job_json(job_dir, job_meta)
            _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return

        try:
            video_info = {
                "video_id": vid_id,
                "resolution": _ffprobe_resolution(media_path),
                "file_path": media_path,
                "is_vertical": is_vertical_input,
            }
        except Exception as ex:
            logger.warning(f"Could not extract video info: {ex}")
            video_info = {"video_id": vid_id, "file_path": media_path}

        # ---------------------------------------------------------------
        # Ã°Å¸Âªâ€ž Boundary detection (fresh transcript)
        # ---------------------------------------------------------------
        valid_boundaries = []
        try:
            # Determine workflow based on video duration
            video_duration = 0
            if transcript_data and "segments" in transcript_data:
                segments = transcript_data["segments"]
                if segments:
                    video_duration = max(seg.get("end", 0) for seg in segments)
            
            # STANDARD for short videos (<30 min), LIVESTREAM for long videos
            workflow = "STANDARD" if video_duration < WORKFLOW_DURATION_THRESHOLD else "LIVESTREAM"
            logger.info(f"[{job_id}] Video duration: {video_duration:.1f}s, using {workflow} workflow")
            
            valid_boundaries = detect_boundaries_for_job(job_id, karaoke_json_job, media_path, workflow=workflow)

            PAGE_SIZE = 250
            pages = []
            def _to_jsonable(b):
                return b if isinstance(b, dict) else {
                    "timestamp": getattr(b, "timestamp", None),
                    "confidence": getattr(b, "confidence", None),
                    "signals": getattr(b, "signals", []),
                    "note": getattr(b, "note", "")
                }
            for i in range(0, len(valid_boundaries), PAGE_SIZE):
                chunk = valid_boundaries[i:i+PAGE_SIZE]
                pages.append([_to_jsonable(b) for b in chunk])

            job_meta["valid_boundaries"] = valid_boundaries
            job_meta["boundary_count"] = len(valid_boundaries)
            job_meta["boundary_pages"] = pages
            logger.info(f"[{job_id}] Boundary detection complete: {len(valid_boundaries)} "
                        f"boundaries ({len(pages)} page(s))")
        except Exception as e:
            logger.warning(f"[{job_id}] Boundary detection failed (fresh): {e}")

        # ---------------------------------------------------------------
        # Ã¢Å“â€¦ Finalize job state
        # ---------------------------------------------------------------
        job_meta.update({
            "status": "transcript_ready",
            "stage": "waiting_for_recipe",
            "transcript": transcript_data,
            "video_info": video_info,
            "karaoke_json_path": karaoke_json_job,
            "media_path": media_path,
            "is_vertical_input": is_vertical_input,
        })
        PENDING_JOBS[job_id] = job_meta
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {
            "status": "transcript_ready",
            "message": "Transcript ready. Send recipe to continue.",
            "transcript": transcript_data,
            "video_info": video_info,
            "karaoke_json_path": karaoke_json_job
        })
        logger.info(f"Transcript extraction completed for job {job_id}")

    except Exception as ex:
        logger.exception(f"Transcript extraction failed for job {job_id}: {ex}")
        job_meta = PENDING_JOBS.get(job_id, {})
        job_meta.update({"status": "failed", "error": str(ex)})
        _persist_job_json(job_dir, job_meta)
        _publish_job_update(job_id, {"status": "failed", "error": str(ex)})

        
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
    
    # Find job in both PENDING_JOBS and JOBS (enables multi-recipe)
    job_meta = PENDING_JOBS.get(job_id) or JOBS.get(job_id)
    if not job_meta:
        raise HTTPException(status_code=404, detail=f"No job found with id: {job_id}")

    # Check if job status allows recipe processing (multi-recipe support)
    current_status = job_meta.get("status")
    if current_status not in RECIPE_REUSABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Job {job_id} cannot accept new recipes (current status: {current_status}). "
                   f"Valid statuses: {', '.join(sorted(RECIPE_REUSABLE_STATUSES))}"
        )
    
    # --- NEW: Auto-disable auto-framing for vertical input videos ---
    is_vertical_input = job_meta.get("is_vertical_input", False)
    if is_vertical_input:
        logger.info(f"Job {job_id}: Input video is already VERTICAL - auto-disabling auto-framing")
        
        # Override vertical format to center (skip auto-framing)
        if "vertical" in recipe and isinstance(recipe["vertical"], dict):
            original_format = recipe["vertical"].get("format")
            recipe["vertical"]["format"] = "center"
            
            # Remove auto_framing config if present
            if "auto_framing" in recipe["vertical"]:
                del recipe["vertical"]["auto_framing"]
            
            logger.info(f"Job {job_id}: Overrode vertical.format from '{original_format}' to 'center' (input already vertical)")
        
        # Also check per-clip vertical settings
        clips = recipe.get("clips", [])
        for clip in clips:
            if isinstance(clip, dict) and "vertical" in clip and isinstance(clip["vertical"], dict):
                original_clip_format = clip["vertical"].get("format")
                clip["vertical"]["format"] = "center"
                
                if "auto_framing" in clip["vertical"]:
                    del clip["vertical"]["auto_framing"]
                
                logger.info(f"Job {job_id}: Overrode clip '{clip.get('id')}' format from '{original_clip_format}' to 'center'")
    

    # Move from pending to active jobs (if not already in JOBS)
    if job_id in PENDING_JOBS:
        JOBS[job_id] = PENDING_JOBS[job_id]
        del PENDING_JOBS[job_id]
    # If already in JOBS (e.g., status="done"), just use the existing entry

    # ========== DEBUG: CHECK OVERLAYS BEFORE MAPPING ==========
    logger.info("Ã°Å¸â€Â DEBUG /process_recipe OVERLAYS BEFORE MAPPING: %s", "overlays" in recipe)
    if "overlays" in recipe:
        logger.info("Ã°Å¸â€Â DEBUG /process_recipe OVERLAY COUNT: %d", len(recipe.get("overlays", [])))
    # ========== END DEBUG ==========

    # Apply overlay compatibility mapping
    try:
        _map_legacy_overlays_to_instructions(recipe)
    except Exception:
        logger.exception("overlay compatibility mapping failed during process_recipe")

    # ========== DEBUG: CHECK OVERLAYS AFTER MAPPING ==========
    logger.info("Ã°Å¸â€Â DEBUG /process_recipe OVERLAYS AFTER MAPPING: %s", "overlays" in recipe)
    if "overlays" in recipe:
        logger.info("Ã°Å¸â€Â DEBUG /process_recipe OVERLAY COUNT AFTER: %d", len(recipe.get("overlays", [])))
    # ========== END DEBUG ==========

    # Update job with recipe and track execution history (multi-recipe support)
    job_meta = JOBS[job_id]
    
    # Initialize recipe history if this is a multi-recipe job
    if "recipe_history" not in job_meta:
        job_meta["recipe_history"] = []
    
    # Generate unique execution ID for this recipe
    recipe_execution_id = f"recipe_{len(job_meta['recipe_history']) + 1}"
    
    # Store execution metadata (lightweight tracking)
    job_meta["recipe_history"].append({
        "execution_id": recipe_execution_id,
        "timestamp": asyncio.get_event_loop().time(),
        "clip_count": len(recipe.get("clips", [])),
        "has_overlays": bool(recipe.get("overlays")),
        "has_subtitles": bool(recipe.get("subtitles"))
    })
    
    # Update current recipe and status
    job_meta.update({
        "recipe": recipe,
        "current_execution_id": recipe_execution_id,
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
        "execution_id": recipe_execution_id,
        "recipe_count": len(job_meta.get("recipe_history", [])),
        "status": "processing",
        "message": f"Recipe {recipe_execution_id} received. Processing video with existing transcript.",
        "job_url": job_url,
        "download_url": f"{base}/downloads",
        "download_templates": {
            "wide": f"{base}/downloads/files/{job_id}/{job_id}_{recipe_execution_id}_karaoke.mp4",
            "clips": [
                f"{base}/downloads/files/{job_id}/{recipe_execution_id}_clip{i:02d}_vertical.mp4"
                for i in range(1, len(recipe.get("clips", [])) + 1)
            ]
        }
    })
async def _process_recipe_stage(job_id: str, media_path: str, karaoke_json_path: str, job_dir: str, recipe: dict):
    """Background task to process the recipe (wide + vertical + optional joins)."""
    logger.info("Starting recipe processing for job %s", job_id)
    
    # Get execution ID for unique output naming (multi-recipe support)
    job_meta = JOBS.get(job_id, {})
    execution_id = job_meta.get("current_execution_id", "default")
    logger.info("Processing recipe with execution_id: %s", execution_id)
    
    # ========== DEBUG BLOCK ==========
    logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage RECEIVED recipe TYPE: %s", type(recipe))
    logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage RECEIVED recipe KEYS: %s", list(recipe.keys()) if isinstance(recipe, dict) else "NOT A DICT")
    if isinstance(recipe, dict) and "subtitles" in recipe:
        logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage SUBTITLES: %s", recipe.get("subtitles"))
    else:
        logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage SUBTITLES: MISSING!")
    
    # ========== NEW: DEBUG OVERLAYS ==========
    if isinstance(recipe, dict) and "overlays" in recipe:
        logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage OVERLAYS: %s", recipe.get("overlays"))
    else:
        logger.info("Ã°Å¸â€Â DEBUG _process_recipe_stage OVERLAYS: MISSING!")
    # ========== END DEBUG ==========
    
    # Create job-specific output directory with automatic cleanup
    job_output_dir = _create_job_output_dir_with_limit(job_id, PROCESSED_DIR, max_folders=5)
    logger.info("Job %s output directory: %s", job_id, job_output_dir)
    
    try:
        job_meta = JOBS.get(job_id, {})
        job_meta.update({"status": "processing", "stage": "video_processing"})
        JOBS[job_id] = job_meta
        _persist_job_json(job_meta.get("job_dir"), job_meta)
        _publish_job_update(job_id, {"status": "processing", "message": "Processing video with recipe..."})
        
        # Postprocess flags
        post_opts = recipe.get("postprocess", {})
        run_vertical = post_opts.get("run_vertical", True)
        create_wide_overlay = post_opts.get("create_wide_overlay", False)
        render_subtitles_vertical = post_opts.get("render_subtitles_vertical", True)
        primary_join_id = post_opts.get("primary_join_id")
        
        # Subtitle config
        subtitle_opts = recipe.get("subtitle", {}) or recipe.get("subtitles", {}) or {}
        
        # Global framing
        vertical_cfg = recipe.get("vertical", {}) or {}
        framing = (
            vertical_cfg.get("format")
            or vertical_cfg.get("frame_x")
            or vertical_cfg.get("crop_align")
            or "center"
        )
        framing_norm = str(framing).strip().lower()
        is_center = framing_norm in ("center", "c", "mid", "middle", "")
        
        # Reframe / wide-overlay guard
        if not is_center:
            recipe["_skip_overlays_due_to_reframe"] = True
            if create_wide_overlay:
                logger.warning(
                    "%s Non-center framing '%s' with create_wide_overlay=True -> disabling wide overlay to protect subtitle look.",
                    SAFE_REFRAME_LOG_PREFIX,
                    framing_norm
                )
                create_wide_overlay = False
                post_opts["create_wide_overlay"] = False
            if recipe.get("overlays") or recipe.get("overlay_queue"):
                logger.warning(
                    "%s Overlays present with non-center framing '%s'; they will be skipped in wide stage to avoid misalignment.",
                    SAFE_REFRAME_LOG_PREFIX,
                    framing_norm
                )
            recipe["_no_wide_overlay"] = True
        
        if is_center and not create_wide_overlay:
            recipe["_no_wide_overlay"] = True
        
        # LEGACY WIDE-ONLY PATH
        if not run_vertical:
            # CRITICAL FIX #2: Use job_output_dir for wide-only output
            # Multi-recipe: Include execution_id in filename
            out_tmp = os.path.join(job_dir, f"{job_id}_{execution_id}_karaoke.mp4")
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
                logger.info("Legacy wide overlay completed -> %s", out_tmp)
            except Exception as ex:
                logger.exception("Overlay failed for job %s", job_id)
                _safe_job_update(job_id, status="failed", error=f"overlay error: {ex}")
                _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
                return
            
            try:
                dest_name = f"{job_id}_{execution_id}_karaoke.mp4"
                # CRITICAL FIX #3: Move to job-specific directory
                dst_path = _move_to_processed(out_tmp, job_output_dir, dest_name=dest_name, job_id=None)
                out_name = os.path.basename(dst_path)
                _safe_job_update(job_id, status="done", output=out_name)
                _publish_job_update(job_id, {"status": "done", "output": out_name, "message": "Processing complete!"})
                logger.info("Job %s complete, output: %s", job_id, out_name)
            except Exception as ex:
                logger.exception("Failed to move final output for job %s", job_id)
                _safe_job_update(job_id, status="failed", error=f"finalize error: {ex}")
                _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return
        
        # VERTICAL PATH (with optional prior wide overlay)
        wide_out_name = None
        rendered_wide_path = None
        
        if create_wide_overlay:
            logger.info(
                "Attempting wide overlay stage (is_center=%s skip_flag=%s)",
                is_center,
                recipe.get("_skip_overlays_due_to_reframe")
            )
            try:
                from clip_server.postprocess_vertical import render_wide_overlay
                
                # Font size computation (existing logic)
                desired_vertical_font = subtitle_opts.get("font_size_vertical") or subtitle_opts.get("font_size_vertical_px")
                font_size_wide_recipe = subtitle_opts.get("font_size_wide", subtitle_opts.get("font_size", 48))
                
                try:
                    in_w, in_h = _ffprobe_resolution(media_path)
                    vertical_cfg_local = recipe.get("vertical", {})
                    target = vertical_cfg_local.get("target", {"w": 1080, "h": 1920})
                    tw = int(target.get("w", 1080))
                    th = int(target.get("h", 1920))
                    target_aspect = float(tw) / float(th)
                    crop_h = int(in_h)
                    crop_w = int(round(crop_h * target_aspect))
                    if crop_w > in_w:
                        crop_w = int(in_w)
                        crop_h = int(round(crop_w / target_aspect))
                    scale_for_crop = float(tw) / float(crop_w) if (crop_w and tw) else 1.0
                    logger.info(
                        "Crop/scale calc (wide overlay): in=%dx%d crop=%dx%d target=%dx%d scale=%.3f",
                        in_w, in_h, crop_w, crop_h, tw, th, scale_for_crop
                    )
                except Exception as e:
                    logger.warning("Could not compute crop scale: %s; falling back scale=1.0", e)
                    scale_for_crop = 1.0
                
                if desired_vertical_font:
                    try:
                        scaled_font_size_wide = max(8, int(round(float(desired_vertical_font) / scale_for_crop)))
                        logger.info("Auto-computed wide font: vertical=%s -> wide=%d", desired_vertical_font, scaled_font_size_wide)
                    except Exception:
                        scaled_font_size_wide = max(8, int(round(font_size_wide_recipe)))
                else:
                    scaled_font_size_wide = max(8, int(round(font_size_wide_recipe)))
                
                style = {
                    "font": subtitle_opts.get("font_path") or subtitle_opts.get("font") or "Arial",
                    "font_size": scaled_font_size_wide,
                    "color": subtitle_opts.get("color", "#FFFFFF"),
                    "outline_color": subtitle_opts.get("outline_color", "#000000"),
                    "outline": subtitle_opts.get("outline", 4),
                    "margin_v": subtitle_opts.get("margin_v", 60),
                    "highlight_color": subtitle_opts.get("highlight_color", "#FFDD33"),
                    "playresx": in_w if 'in_w' in locals() else 1920,
                    "playresy": in_h if 'in_h' in locals() else 1080
                }
                
                out_tmp = os.path.join(job_dir, f"{job_id}_{execution_id}_karaoke_wide.mp4")
                rendered_wide_path = render_wide_overlay(
                    media_path,
                    karaoke_json_path,
                    out_tmp,
                    style,
                    tmp_dir=job_dir,
                    overwrite=True,
                    recipe=recipe if is_center else None
                )
                logger.info("Wide overlay (ASS) produced -> %s", rendered_wide_path)
                
                # Apply PNG/text overlay runner (center only)
                if is_center and not recipe.get("_skip_overlays_due_to_reframe"):
                    try:
                        from clip_server.overlay_runner import apply_recipe_overlays
                        rendered_with_overlays = apply_recipe_overlays(rendered_wide_path, recipe, job_dir)
                        logger.info("Applied recipe overlays -> %s", rendered_with_overlays)
                        rendered_wide_path = rendered_with_overlays
                    except Exception:
                        logger.exception("Failed to apply recipe overlays; continuing with ASS-only wide output")
                
                # CRITICAL FIX #4: Move wide output to job-specific directory
                if rendered_wide_path and os.path.exists(rendered_wide_path):
                    dest_name = f"{job_id}_{execution_id}_karaoke.mp4"
                    dst_path = _move_to_processed(rendered_wide_path, job_output_dir, dest_name=dest_name, job_id=None)
                    wide_out_name = os.path.basename(dst_path)
                    logger.info("Wide overlay moved to processed -> %s", dst_path)
                else:
                    logger.warning("Wide overlay file missing or None; skipping move step.")
                    rendered_wide_path = None
                    
            except Exception as ex:
                logger.exception("Wide overlay creation failed for job %s (continuing with vertical only)", job_id)
                wide_out_name = None
                rendered_wide_path = None
        
        # Decide input for vertical cropping
        crop_from = post_opts.get("crop_from", "overlay")
        if create_wide_overlay and crop_from == "overlay" and rendered_wide_path:
            postprocess_input = rendered_wide_path
        else:
            postprocess_input = media_path
        
        # CRITICAL FIX #5: Pass job_output_dir to vertical processor
        try:
            from clip_server.postprocess_vertical import run_postprocess_for_job
            logger.info("Running vertical postprocessor on %s", postprocess_input)
            karaoke_path_arg = karaoke_json_path if render_subtitles_vertical else None
            
            # Try with execution_id first (if postprocess_vertical.py updated)
            # Fall back to without execution_id (backward compatible)
            try:
                manifest = run_postprocess_for_job(
                    postprocess_input,
                    recipe,
                    job_dir,
                    job_output_dir,  # <-- CRITICAL: Use job-specific directory
                    job_id,
                    karaoke_json_path=karaoke_path_arg,
                    execution_id=execution_id  # <-- MULTI-RECIPE: Pass execution_id for unique clip names
                )
            except TypeError as e:
                if "execution_id" in str(e):
                    # postprocess_vertical.py not updated yet, call without execution_id
                    logger.warning("postprocess_vertical.py doesn't accept execution_id yet - clip names won't include recipe prefix")
                    manifest = run_postprocess_for_job(
                        postprocess_input,
                        recipe,
                        job_dir,
                        job_output_dir,
                        job_id,
                        karaoke_json_path=karaoke_path_arg
                    )
                else:
                    raise  # Different TypeError, re-raise
            
            # Store manifest
            try:
                manifest_path = os.path.join(job_dir, "postprocess_manifest.json")
                with open(manifest_path, "w", encoding="utf-8") as fh:
                    json.dump(manifest, fh, indent=2)
            except Exception:
                logger.exception("Failed to write postprocess manifest")
            
            clips_list = manifest.get("clips", []) if isinstance(manifest, dict) else []
            joins_list = manifest.get("joins", []) if isinstance(manifest, dict) else []
            
            # Output selection priority
            final_output_path = None
            final_kind = None
            
            # 1. Primary join ID
            if primary_join_id and joins_list:
                match = next((g for g in joins_list if g.get("id") == primary_join_id), None)
                if match and match.get("output") and os.path.exists(match["output"]):
                    final_output_path = match["output"]
                    final_kind = "join(primary)"
            
            # 2. Any join
            if not final_output_path and joins_list:
                first_join = joins_list[0]
                if first_join.get("output") and os.path.exists(first_join["output"]):
                    final_output_path = first_join["output"]
                    final_kind = "join(first)"
            
            # 3. Wide overlay - CRITICAL FIX #6: Look in job-specific directory
            if not final_output_path and wide_out_name:
                candidate = os.path.join(job_output_dir, wide_out_name)
                if os.path.exists(candidate):
                    final_output_path = candidate
                    final_kind = "wide"
            
            # 4. First vertical clip
            if not final_output_path and clips_list:
                first_clip_output = clips_list[0].get("output")
                if first_clip_output and os.path.exists(first_clip_output):
                    final_output_path = first_clip_output
                    final_kind = "clip(first)"
            
            if final_output_path:
                out_name = os.path.basename(final_output_path)
                update_payload = {
                    "status": "done",
                    "output": out_name,
                    "message": f"Processing complete (selected {final_kind})."
                }
                if joins_list:
                    update_payload["joins"] = joins_list
                _safe_job_update(job_id, status="done", output=out_name)
                _publish_job_update(job_id, update_payload)
                logger.info("Job %s complete, selected output (%s): %s", job_id, final_kind, final_output_path)
            else:
                logger.warning("Job %s produced no final output artifact.", job_id)
                _safe_job_update(job_id, status="done", output=None)
                _publish_job_update(job_id, {
                    "status": "done",
                    "output": None,
                    "message": "Processing complete (no output file found)."
                })
                
        except Exception as ex:
            logger.exception("Postprocessing failed for job %s", job_id)
            _safe_job_update(job_id, status="failed", error=f"postprocess error: {ex}")
            _publish_job_update(job_id, {"status": "failed", "error": str(ex)})
            return
            
    except Exception as ex:
        logger.exception("Recipe processing failed for job %s", job_id)
        job_meta = JOBS.get(job_id, {})
        job_meta.update({"status": "failed", "error": f"processing error: {ex}"})
        JOBS[job_id] = job_meta
        if job_meta.get("job_dir"):
            _persist_job_json(job_meta.get("job_dir"), job_meta)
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
            job_id_val = job.get("id") or job.get("job_id") or job_id
            resp["primary_file_url"] = f"{base}/downloads/files/{job_id_val}/{job['output']}"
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
        "message": "This endpoint has been replaced. Use POST /analyze_video_complete to start, then POST /process_recipe to continue."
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
            detail="Use the two-stage workflow: POST /analyze_video_complete first, then POST /process_recipe"
        )
# Keep the original submit_recipe_json for backward compatibility
@app.post("/jobs/{job_id}/validate_clip_boundaries")
async def validate_clip_boundaries(job_id: str, request: dict):
    """
    Enhanced validation with candidate boundary comparison.
    Accepts primary + optional alternative boundaries.
    """
    logger.info(f"Validating clip boundaries for job {job_id}")
    
    clip_id = request.get("clip_id")
    
    # Support both single and dual-candidate format
    if "boundaries" in request:
        # Dual-candidate format
        primary = request["boundaries"].get("primary", {})
        alt = request["boundaries"].get("alt")
        
        start_s_primary = float(primary.get("start", 0))
        end_s_primary = float(primary.get("end", 0))
        
        if alt:
            start_s_alt = float(alt.get("start", 0))
            end_s_alt = float(alt.get("end", 0))
        else:
            start_s_alt = None
            end_s_alt = None
    else:
        # Legacy single format
        start_s_primary = float(request.get("start", 0))
        end_s_primary = float(request.get("end", 0))
        start_s_alt = None
        end_s_alt = None
    
    if not clip_id:
        raise HTTPException(status_code=400, detail="clip_id required")
    
    # Load transcript from BOTH possible locations
    from pathlib import Path
    job_dir = Path(TMP_DIR) / job_id
    
    karaoke_candidates = [
        job_dir / f"{job_id}_karaoke.json",
        Path(CLIPS_DIR) / f"{job_id}_karaoke.json"
    ]
    
    karaoke_path = None
    for candidate in karaoke_candidates:
        if candidate.exists():
            karaoke_path = candidate
            break
    
    if not karaoke_path:
        raise HTTPException(status_code=404, detail="Transcript not found")
    
    with open(karaoke_path, 'r', encoding='utf-8') as f:
        transcript = json.load(f)
    
    # Helper: Validate single boundary set
    def _validate_boundary_set(start_s: float, end_s: float, label: str):
        words = []
        for seg in transcript.get("segments", []):
            for w in seg.get("words", []):
                words.append({
                    "start": float(w.get("start", 0)),
                    "end": float(w.get("end", 0)),
                    "text": (w.get("word") or w.get("text", "")).strip()
                })
        words.sort(key=lambda w: w["start"])
        
        if not words:
            return {"valid": True, "issues": [], "score": 1.0, "label": label}
        
        issues = []
        score = 1.0
        suggestions = {}
        
        # Find last word
        last_word = None
        for w in reversed(words):
            if w["end"] <= end_s:
                last_word = w
                break
        
        if last_word:
            last_text = last_word["text"].strip()
            
            # Check for mid-sentence cut
            if not last_text.endswith(('.', '?', '!', ',')):
                next_words = []
                for w in words:
                    if w["start"] > end_s:
                        next_words.append(w["text"])
                        if len(next_words) >= 3:
                            break
                
                issues.append(f"Ends mid-sentence: '...{last_text}' (continues: '{' '.join(next_words)}')")
                score -= 0.3
                
                # Find next punctuation
                for w in words:
                    if w["start"] > end_s:
                        if w["text"].strip().endswith(('.', '?', '!')):
                            suggestions["end"] = round(w["end"], 3)
                            suggestions["end_reason"] = f"Complete sentence: '...{w['text']}'"
                            break
                        if w["end"] - end_s > 5.0:
                            break
        
        # Check for long pause after (good boundary)
        next_word = None
        for w in words:
            if w["start"] > end_s:
                next_word = w
                break
        
        if next_word:
            gap = next_word["start"] - end_s
            if gap > 1.5:
                score += 0.1  # Bonus for natural pause
            elif gap < 0.3:
                score -= 0.1  # Penalty for tight cut
        
        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "score": min(1.0, max(0.0, score)),
            "suggestions": suggestions,
            "label": label
        }
    
    # Validate primary
    primary_result = _validate_boundary_set(start_s_primary, end_s_primary, "primary")
    
    # Validate alternative if provided
    if start_s_alt is not None and end_s_alt is not None:
        alt_result = _validate_boundary_set(start_s_alt, end_s_alt, "alt")
        
        # Compare scores
        if alt_result["score"] > primary_result["score"]:
            selected_set = "alt"
            reason = f"Alt has better score ({alt_result['score']:.2f} vs {primary_result['score']:.2f})"
        else:
            selected_set = "primary"
            reason = f"Primary has better score ({primary_result['score']:.2f} vs {alt_result['score']:.2f})"
        
        return {
            "selected_set": selected_set,
            "reason": reason,
            "primary": primary_result,
            "alt": alt_result,
            "clip_id": clip_id
        }
    else:
        # Single boundary validation
        return {
            "valid": primary_result["valid"],
            "issues": primary_result["issues"],
            "suggestions": primary_result.get("suggestions", {}),
            "score": primary_result["score"],
            "current": {
                "start": start_s_primary,
                "end": end_s_primary,
                "duration": round(end_s_primary - start_s_primary, 2)
            },
            "clip_id": clip_id
        }
    """
    Validate clip boundary quality and suggest improvements.
    
    Request body:
    {
        "clip_id": "clip01",
        "start": 160.0,
        "end": 210.0
    }
    
    Returns:
    {
        "valid": false,
        "issues": ["Ends mid-sentence"],
        "suggestions": {"end": 212.5},
        "current": {"start": 160.0, "end": 210.0},
        "first_words": "Let me tell",
        "last_words": "to be not"
    }
    """
    logger.info(f"Validating clip boundaries for job {job_id}")
    
    # Get request data
    clip_id = request.get("clip_id")
    start_s = float(request.get("start", 0))
    end_s = float(request.get("end", 0))
    
    if not clip_id:
        raise HTTPException(status_code=400, detail="clip_id required")
    
    # Load transcript
    job_dir = JOBS_DIR / job_id
    video_path = job_dir / "video.mp4"
    karaoke_path = job_dir / "karaoke.json"
    
    if not karaoke_path.exists():
        # Try clips directory
        karaoke_path = CLIPS_DIR / f"{video_path.stem}_karaoke.json"
    
    if not karaoke_path.exists():
        raise HTTPException(status_code=404, detail="Transcript not found")
    
    with open(karaoke_path, 'r', encoding='utf-8') as f:
        transcript = json.load(f)
    
    # Flatten words
    words = []
    for seg in transcript.get("segments", []):
        for w in seg.get("words", []):
            words.append({
                "start": float(w.get("start", 0)),
                "end": float(w.get("end", 0)),
                "text": (w.get("word") or w.get("text", "")).strip()
            })
    words.sort(key=lambda w: w["start"])
    
    if not words:
        return {
            "valid": True,
            "issues": [],
            "suggestions": {},
            "current": {"start": start_s, "end": end_s},
            "message": "No transcript data available"
        }
    
    # Run validation
    issues = []
    suggestions = {}
    
    # Find first word in clip
    first_word = None
    for w in words:
        if w["start"] >= start_s:
            first_word = w
            break
    
    # Find last word in clip
    last_word = None
    for w in reversed(words):
        if w["end"] <= end_s:
            last_word = w
            break
    
    # Check start boundary
    if first_word:
        first_text = first_word["text"].lower().strip('.,!?')
        filler_words = ["and", "but", "so", "because", "however", "also", "then"]
        
        if first_text in filler_words:
            issues.append(f"Starts with connector word: '{first_word['text']}'")
            
            # Find previous sentence end
            for i in range(len(words) - 1, -1, -1):
                w = words[i]
                if w["end"] < start_s:
                    w_text = w["text"].strip()
                    if w_text.endswith(('.', '?', '!')):
                        gap = start_s - w["end"]
                        if gap < 3.0:  # Only suggest if within 3s
                            suggestions["start"] = round(w["end"] + 0.1, 3)
                            suggestions["start_reason"] = f"Move to after previous sentence: '{w_text}'"
                        break
    
    # Check end boundary
    if last_word:
        last_text = last_word["text"].strip()
        
        if not last_text.endswith(('.', '?', '!', ',')):
            # Get context (next few words)
            next_words = []
            for w in words:
                if w["start"] > end_s:
                    next_words.append(w["text"])
                    if len(next_words) >= 5:
                        break
            
            issues.append(f"Ends mid-sentence: '...{last_text}' (continues: '{' '.join(next_words[:3])}')")
            
            # Find next sentence end
            for w in words:
                if w["start"] > end_s:
                    w_text = w["text"].strip()
                    gap = w["end"] - end_s
                    
                    # Stop if too far away
                    if gap > 5.0:
                        break
                    
                    # Found punctuation
                    if w_text.endswith(('.', '?', '!')):
                        suggestions["end"] = round(w["end"], 3)
                        suggestions["end_reason"] = f"Extend to complete sentence: '...{w_text}'"
                        break
    
    # Get context snippets
    first_words_snippet = " ".join([w["text"] for w in words if start_s <= w["start"] < start_s + 3][:5])
    last_words_snippet = " ".join([w["text"] for w in words if end_s - 3 <= w["end"] <= end_s][-5:])
    
    return {
        "valid": len(issues) == 0,
        "issues": issues,
        "suggestions": suggestions,
        "current": {
            "start": start_s,
            "end": end_s,
            "duration": round(end_s - start_s, 2)
        },
        "first_words": first_words_snippet,
        "last_words": last_words_snippet,
        "clip_id": clip_id
    }
@app.get("/downloads/files/{job_id}/", response_class=HTMLResponse)
async def list_job_files(job_id: str, request: Request):
    """
    Show an HTML page listing all files for a single job_id in /clips/processed/{job_id}/
    """
    job_dir = os.path.join(PROCESSED_DIR, job_id)
    base = str(request.base_url).rstrip("/")
    if not os.path.exists(job_dir) or not os.path.isdir(job_dir):
        return HTMLResponse(content=f"<h2>No files found for job: {job_id}</h2>", status_code=404)

    files = [fn for fn in os.listdir(job_dir) if os.path.isfile(os.path.join(job_dir, fn))]
    files.sort()
    items = []
    for fn in files:
        url = f"{base}/downloads/files/{job_id}/{fn}"
        items.append(f'<li><a href="{url}">{fn}</a></li>')

    body = f"<html><head><meta charset='utf-8'><title>Files for job {job_id}</title></head><body>"
    body += f"<h1>Files for job: {job_id}</h1>"
    if items:
        body += "<ul>" + "\n".join(items) + "</ul>"
    else:
        body += "<p>No files found for this job.</p>"
    body += f'<p><a href="{base}/downloads">All jobs</a></p>'
    body += "</body></html>"
    return HTMLResponse(content=body)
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
            "wide": f"{base}/downloads/files/{job_id}/{job_id}_karaoke.mp4",
            "clips": [
                f"{base}/downloads/files/{job_id}/clip01_vertical.mp4",
                f"{base}/downloads/files/{job_id}/clip02_vertical.mp4",
                f"{base}/downloads/files/{job_id}/clip03_vertical.mp4",
            ]
        }
    }
    _persist_job_json(job_dir, job_meta)
    return JSONResponse(response_payload)
# Placeholder for the original _process_job function
def _process_job(job_id: str, media_path: str, job_dir: str, recipe_obj: dict):
    """
    Unified processing job with job-specific output directories.
    """
    logger.info("Job %s starting processing", job_id)
    _safe_job_update(job_id, status="running")
    
    # Create job-specific output directory with automatic cleanup
    job_output_dir = _create_job_output_dir_with_limit(job_id, PROCESSED_DIR, max_folders=5)
    logger.info("Job %s output directory: %s", job_id, job_output_dir)
    
    try:
        karaoke_json = os.path.join(job_dir, f"{job_id}_karaoke.json")
        
        # Transcription step
        if not os.path.exists(karaoke_json):
            try:
                from clip_server.transcribe import run_whisperx_and_write_karaoke_json
                run_whisperx_and_write_karaoke_json(media_path, karaoke_json)
                logger.info("Transcription written: %s", karaoke_json)
            except Exception as ex:
                logger.exception("Transcription failed")
                _safe_job_update(job_id, status="failed", error=f"transcription error: {ex}")
                return
        
        # Postprocess options
        post_opts = recipe_obj.get("postprocess", {}) if recipe_obj else {}
        run_vertical = post_opts.get("run_vertical", True)
        create_wide_overlay = post_opts.get("create_wide_overlay", False)
        render_subtitles_vertical = post_opts.get("render_subtitles_vertical", True)
        primary_join_id = post_opts.get("primary_join_id")
        
        subtitle_opts = recipe_obj.get("subtitle", {}) or recipe_obj.get("subtitles", {}) or {}
        
        # Check for non-center clip alignment
        clips_cfg = recipe_obj.get("clips", []) or []
        any_non_center_clip = any(
            (c.get("format") or c.get("frame_x") or c.get("crop_align") or (c.get("vertical", {}) or {}).get("format"))
            not in (None, "", "center", "c", "mid", "middle")
            for c in clips_cfg
        )
        if any_non_center_clip and create_wide_overlay:
            logger.info("Auto-disabling wide overlay due to per-clip non-center framing.")
            create_wide_overlay = False
            recipe_obj["_no_wide_overlay"] = True
        
        # Legacy wide-only path
        if not run_vertical:
            out_tmp = os.path.join(job_dir, f"{job_id}_karaoke.mp4")
            try:
                from clip_server.overlay_karaoke import apply_karaoke_subtitles_with_fallback
                apply_karaoke_subtitles_with_fallback(
                    media_path=media_path,
                    karaoke_json=karaoke_json,
                    out_path=out_tmp,
                    font_path=subtitle_opts.get("font_path"),
                    font_size=subtitle_opts.get("font_size", 48),
                    base_color=subtitle_opts.get("base_color", "#FFFFFF"),
                    highlight_color=subtitle_opts.get("highlight_color", "#FFDD33"),
                    force_pillow=True,
                    max_words_on_screen=subtitle_opts.get("max_words_on_screen", 7),
                    window_overlap=subtitle_opts.get("window_overlap", 0.3),
                )
                logger.info("Wide-only overlay done -> %s", out_tmp)
            except Exception as ex:
                logger.exception("Overlay failed")
                _safe_job_update(job_id, status="failed", error=f"overlay error: {ex}")
                return
            
            try:
                # CRITICAL FIX #9: Use job-specific directory
                dst_path = _move_to_processed(out_tmp, job_output_dir, dest_name=f"{job_id}_karaoke.mp4", job_id=None)
                out_name = os.path.basename(dst_path)
                _safe_job_update(job_id, status="done", output=out_name)
                logger.info("Job %s complete (wide-only), output=%s", job_id, out_name)
            except Exception as ex:
                logger.exception("Failed to move final wide-only output")
                _safe_job_update(job_id, status="failed", error=f"finalize error: {ex}")
            return
        
        # Vertical path with wide overlay
        wide_out_name = None
        rendered_wide_path = None
        
        if create_wide_overlay:
            try:
                from clip_server.postprocess_vertical import render_wide_overlay
                
                # Font size computation (existing logic - abbreviated for space)
                desired_vertical_font = subtitle_opts.get("font_size_vertical") or subtitle_opts.get("font_size_vertical_px")
                font_size_wide_recipe = subtitle_opts.get("font_size_wide", subtitle_opts.get("font_size", 48))
                
                try:
                    in_w, in_h = _ffprobe_resolution(media_path)
                    vertical_cfg = recipe_obj.get("vertical", {}) or {}
                    target = vertical_cfg.get("target", {"w": 1080, "h": 1920})
                    tw = int(target.get("w", 1080))
                    th = int(target.get("h", 1920))
                    target_aspect = float(tw) / float(th)
                    crop_h = in_h
                    crop_w = int(round(crop_h * target_aspect))
                    if crop_w > in_w:
                        crop_w = in_w
                        crop_h = int(round(crop_w / target_aspect))
                    scale_for_crop = float(tw) / float(crop_w) if crop_w else 1.0
                except Exception as e:
                    logger.warning("Crop scale probe failed: %s; using scale=1.0", e)
                    scale_for_crop = 1.0
                
                if desired_vertical_font:
                    try:
                        scaled_font_size_wide = max(8, int(round(float(desired_vertical_font) / scale_for_crop)))
                    except Exception:
                        scaled_font_size_wide = int(max(8, int(round(font_size_wide_recipe))))
                else:
                    scaled_font_size_wide = int(max(8, int(round(font_size_wide_recipe))))
                
                wide_style = {
                    "font": subtitle_opts.get("font_path") or subtitle_opts.get("font") or "Arial",
                    "font_size": scaled_font_size_wide,
                    "color": subtitle_opts.get("color", "#FFFFFF"),
                    "outline_color": subtitle_opts.get("outline_color", "#000000"),
                    "outline": subtitle_opts.get("outline", 4),
                    "margin_v": subtitle_opts.get("margin_v", 60),
                    "highlight_color": subtitle_opts.get("highlight_color", subtitle_opts.get("secondary_color", "#FFDD33")),
                    "playresx": in_w if 'in_w' in locals() else 1920,
                    "playresy": in_h if 'in_h' in locals() else 1080
                }
                
                wide_tmp = os.path.join(job_dir, f"{job_id}_karaoke_wide.mp4")
                rendered_wide_path = render_wide_overlay(
                    media_path,
                    karaoke_json,
                    wide_tmp,
                    wide_style,
                    tmp_dir=job_dir,
                    overwrite=True,
                    recipe=recipe_obj if not recipe_obj.get("_no_wide_overlay") else None
                )
                logger.info("Wide overlay produced: %s", rendered_wide_path)
                
                # CRITICAL FIX #10: Move to job-specific directory
                dst_path = _move_to_processed(rendered_wide_path, job_output_dir, dest_name=f"{job_id}_karaoke.mp4", job_id=None)
                wide_out_name = os.path.basename(dst_path)
                logger.info("Wide overlay stored: %s", dst_path)
                
            except Exception as ex:
                logger.exception("Wide overlay stage failed (continuing with vertical only)")
                wide_out_name = None
                rendered_wide_path = None
                recipe_obj["_no_wide_overlay"] = True
        
        # Decide input for vertical cropping
        crop_from = post_opts.get("crop_from", "overlay")
        if create_wide_overlay and crop_from == "overlay" and rendered_wide_path:
            postprocess_input = rendered_wide_path
        else:
            postprocess_input = media_path
            recipe_obj["_no_wide_overlay"] = True
        
        # Run vertical postprocess
        try:
            from clip_server.postprocess_vertical import run_postprocess_for_job
        except Exception as ex:
            logger.exception("Cannot import vertical postprocessor: %s", ex)
            _safe_job_update(job_id, status="failed", error=f"import error: {ex}")
            return
        
        karaoke_path_arg = karaoke_json if render_subtitles_vertical else None
        
        try:
            # CRITICAL FIX #11: Pass job-specific directory
            manifest = run_postprocess_for_job(
                postprocess_input,
                recipe_obj,
                job_dir,
                job_output_dir,  # <-- CRITICAL: Use job-specific directory
                job_id,
                karaoke_json_path=karaoke_path_arg
            )
        except Exception as ex:
            logger.exception("Vertical postprocessing failed")
            _safe_job_update(job_id, status="failed", error=f"vertical postprocess error: {ex}")
            return
        
        # Save manifest
        try:
            with open(os.path.join(job_dir, "postprocess_manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, indent=2)
        except Exception:
            logger.exception("Failed writing manifest JSON")
        
        clips_list = manifest.get("clips", []) if isinstance(manifest, dict) else []
        joins_list = manifest.get("joins", []) if isinstance(manifest, dict) else []
        
        # Output selection priority
        final_output = None
        final_kind = None
        
        if primary_join_id and joins_list:
            match = next((g for g in joins_list if g.get("id") == primary_join_id), None)
            if match and match.get("output") and os.path.exists(match["output"]):
                final_output = match["output"]
                final_kind = "join(primary)"
        
        if not final_output and joins_list:
            if joins_list[0].get("output") and os.path.exists(joins_list[0]["output"]):
                final_output = joins_list[0]["output"]
                final_kind = "join(first)"
        
        # CRITICAL FIX #12: Look in job-specific directory for wide overlay
        if not final_output and wide_out_name:
            candidate = os.path.join(job_output_dir, wide_out_name)
            if os.path.exists(candidate):
                final_output = candidate
                final_kind = "wide"
        
        if not final_output and clips_list:
            fc = clips_list[0].get("output")
            if fc and os.path.exists(fc):
                final_output = fc
                final_kind = "clip(first)"
        
        if final_output:
            out_name = os.path.basename(final_output)
            _safe_job_update(job_id, status="done", output=out_name)
            logger.info("Job %s complete final=%s (%s)", job_id, out_name, final_kind)
        else:
            _safe_job_update(job_id, status="done", output=None)
            logger.warning("Job %s complete but no final output file found", job_id)
            
    except Exception as ex:
        logger.exception("Job %s unhandled error", job_id)
        _safe_job_update(job_id, status="failed", error=str(ex))
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)