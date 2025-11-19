"""
jump_cut_auto_framing.py

Robust jump-cut detection used by the clip server.

This implementation combines:
 - mean grayscale pixel difference (fast)
 - color-histogram correlation (sensitive to crop/zoom/reframe)

It uses hard-coded default thresholds and sampling. If you want to change sensitivity,
edit the constants below (HARD-CODED SETTINGS section). I intentionally do NOT read
these from recipe data; change the values here and restart the server.

Function:
  find_jump_cuts_opencv(video_path, threshold=DEFAULT_MEAN_THRESHOLD, hist_threshold=DEFAULT_HIST_THRESHOLD, sample_rate=DEFAULT_SAMPLE_RATE, debug=False)
Returns:
  list of (start_sec, end_sec) tuples partitioning the video by detected cut boundaries.
"""

from typing import List, Tuple
import logging
import math

try:
    import cv2
    import numpy as np
except Exception:
    cv2 = None
    np = None

logger = logging.getLogger("clip_server.jump_cut_auto_framing")
logging.getLogger("clip_server.jump_cut_auto_framing").addHandler(logging.NullHandler())

# ---------------------------
# HARD-CODED SETTINGS
# ---------------------------
# Mean-diff threshold (0.0-1.0). Default historically used ~0.30; lower = more sensitive.
DEFAULT_MEAN_THRESHOLD = 0.25

# Histogram correlation threshold (0.0-1.0). If correlation < this value, treat as change.
# Typical values: 0.55-0.65. Lower -> more sensitive to histogram changes (crops/zoom).
DEFAULT_HIST_THRESHOLD = 0.60

# Sample every Nth frame. 1 = every frame (most reliable, slower). Increase to speed up.
DEFAULT_SAMPLE_RATE = 1

# Debug default: set to True for verbose per-frame logging (not recommended on busy servers).
DEFAULT_DEBUG = False
# ---------------------------

def find_jump_cuts_opencv(video_path: str,
                          threshold: float = DEFAULT_MEAN_THRESHOLD,
                          hist_threshold: float = DEFAULT_HIST_THRESHOLD,
                          sample_rate: int = DEFAULT_SAMPLE_RATE,
                          debug: bool = DEFAULT_DEBUG) -> List[Tuple[float, float]]:
    """
    Detect jump cuts using combined mean-diff + histogram correlation.

    Args:
      video_path: path to the video file.
      threshold: mean-grayscale difference threshold (0.0-1.0) multiplied by 255 internally.
      hist_threshold: histogram correlation cutoff (corr < hist_threshold indicates change).
      sample_rate: sample every Nth frame (1 = every frame).
      debug: if True, emit verbose per-frame debug logs.

    Returns:
      List of (start_sec, end_sec) segments covering the video split at detected cuts.
    """
    if cv2 is None or np is None:
        logger.warning("OpenCV or numpy not available; jump-cut detection disabled.")
        return []

    cap = cv2.VideoCapture(video_path)
    if not cap or not cap.isOpened():
        logger.warning("Could not open video for jump-cut detection: %s", video_path)
        return []

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if fps <= 0:
        logger.warning("Could not read FPS for %s; defaulting to 30", video_path)
        fps = 30.0

    thr_val = float(threshold) * 255.0
    cuts = [0.0]

    # Read first (reference) frame
    ret, first = cap.read()
    if not ret or first is None:
        cap.release()
        return []

    prev_gray = cv2.cvtColor(first, cv2.COLOR_BGR2GRAY)
    prev_hist = cv2.calcHist([first], [0, 1, 2], None, [8, 8, 8], [0,256,0,256,0,256])
    prev_hist = cv2.normalize(prev_hist, prev_hist).flatten()

    frame_idx = 0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    while True:
        # Advance sample_rate frames (keep the last sampled frame)
        frame = None
        for _ in range(max(1, sample_rate)):
            ret, f = cap.read()
            frame_idx += 1
            if not ret:
                frame = None
                break
            frame = f
        if frame is None:
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        diff = cv2.absdiff(prev_gray, gray)
        mean_diff = float(np.mean(diff))

        hist = cv2.calcHist([frame], [0,1,2], None, [8,8,8], [0,256,0,256,0,256])
        hist = cv2.normalize(hist, hist).flatten()
        try:
            corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
        except Exception:
            corr = 1.0

        time_sec = frame_idx / fps

        detect_by_mean = mean_diff > thr_val
        detect_by_hist = corr < float(hist_threshold)

        if debug and (detect_by_mean or detect_by_hist or mean_diff > thr_val * 0.5):
            logger.debug("frame %d @ %.3fs mean_diff=%.3f corr=%.3f thr_mean=%.3f thr_hist=%.3f -> mean:%s hist:%s",
                         frame_idx, time_sec, mean_diff, corr, thr_val, hist_threshold, detect_by_mean, detect_by_hist)

        if detect_by_mean or detect_by_hist:
            # record a cut at the current sampled frame time
            cuts.append(time_sec)
            prev_gray = gray
            prev_hist = hist
        else:
            prev_gray = gray
            prev_hist = hist

    # finalize: ensure the final boundary at video end
    total_sec = (total_frames / fps) if total_frames > 0 else (cuts[-1] if cuts else 0.0)
    if not cuts or cuts[-1] < total_sec:
        cuts.append(total_sec)

    # convert to segments (start, end) pairs
    segments = []
    for i in range(len(cuts)-1):
        a = cuts[i]
        b = cuts[i+1]
        if (b - a) > 1e-4:
            segments.append((a, b))

    # Log summary (includes the segments list to make debugging easier)
    logger.info("Detected %d jump cut segments (from %d cuts, video duration %.2fs): %s",
                len(segments), len(cuts), total_sec, segments)
    cap.release()
    return segments