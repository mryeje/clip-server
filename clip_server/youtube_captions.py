#!/usr/bin/env python3
"""
clip_server/youtube_captions.py

Helpers to fetch YouTube transcripts (via youtube_transcript_api) and a yt-dlp
fallback that downloads subtitles and parses with pysubs2.

Public functions:
- extract_video_id(url_or_id) -> Optional[str]
- fetch_youtube_transcript_segments(video_url_or_id, languages=["en"]) -> Optional[List[Dict]]
- youtube_subtitles_via_ytdlp(video_url_or_id, out_folder=None, lang="en") -> Optional[List[Dict]]
"""
from typing import List, Optional, Dict
import re
import tempfile
import os

def extract_video_id(url_or_id: str) -> Optional[str]:
    if not url_or_id:
        return None
    s = url_or_id.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    patterns = [
        r"v=([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"embed/([A-Za-z0-9_-]{11})",
        r"shorts/([A-Za-z0-9_-]{11})",
        r"/([A-Za-z0-9_-]{11})$",
    ]
    for pat in patterns:
        m = re.search(pat, s)
        if m:
            return m.group(1)
    return None

def fetch_youtube_transcript_segments(video_url_or_id: str, languages: List[str] = ["en"]) -> Optional[List[Dict]]:
    """
    Try to fetch a transcript using youtube_transcript_api.
    Returns list of segments: {start: float, end: float, text: str, words: []}
    or None if no transcript found or if library is missing.
    """
    vid = extract_video_id(video_url_or_id)
    if not vid:
        return None
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        transcripts = YouTubeTranscriptApi.list_transcripts(vid)
        # choose transcript for requested languages (uploaded preferred)
        transcript = transcripts.find_transcript(list(languages))
        fetched = transcript.fetch()  # list of dicts with 'text','start','duration'
        segments = []
        for seg in fetched:
            s = float(seg.get("start", 0.0))
            dur = float(seg.get("duration", 0.0))
            text = seg.get("text", "").strip()
            segments.append({"start": s, "end": s + dur, "text": text, "words": []})
        return segments
    except Exception:
        # Could be no transcript or library missing; caller will fall back
        return None

def youtube_subtitles_via_ytdlp(video_url_or_id: str, out_folder: Optional[str] = None, lang: str = "en") -> Optional[List[Dict]]:
    """
    Fallback: use yt-dlp to download subtitles and parse them with pysubs2.
    Requires yt-dlp and pysubs2 to be installed.
    Returns the same segments format or None on failure.
    """
    vid = extract_video_id(video_url_or_id)
    if not vid:
        return None
    tmpd = out_folder or tempfile.mkdtemp(prefix="ytdl_subs_")
    outtmpl = os.path.join(tmpd, f"{vid}.%(ext)s")
    # Build yt-dlp command
    import shutil, subprocess, glob
    ytdlp_bin = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if not ytdlp_bin:
        # try calling via python -m yt_dlp as last resort
        python_bin = shutil.which("python") or shutil.which("python3") or None
        if not python_bin:
            return None
        cmd = [python_bin, "-m", "yt_dlp", "--skip-download", "--write-sub", "--write-auto-sub", "--sub-lang", lang, "--convert-subs", "srt", "-o", outtmpl, f"https://youtu.be/{vid}"]
    else:
        cmd = [ytdlp_bin, "--skip-download", "--write-sub", "--write-auto-sub", "--sub-lang", lang, "--convert-subs", "srt", "-o", outtmpl, f"https://youtu.be/{vid}"]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        candidates = glob.glob(os.path.join(tmpd, f"{vid}*.srt"))
        if not candidates:
            return None
        srt_path = candidates[0]
        try:
            import pysubs2
        except Exception:
            return None
        subs = pysubs2.load(srt_path, encoding="utf-8")
        segments = []
        for ev in subs:
            s = ev.start / 1000.0
            e = ev.end / 1000.0
            text = ev.text.replace("\n", " ").strip()
            segments.append({"start": s, "end": e, "text": text, "words": []})
        return segments
    except Exception:
        return None