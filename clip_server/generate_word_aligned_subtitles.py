#!/usr/bin/env python3
"""
Generate reliable, word-aligned subtitles using WhisperX.

This script intentionally avoids any "scrolling / travel / row" timing logic — it
just produces accurate time-aligned outputs (SRT for segment-level subtitles
and a simple karaoke JSON with per-word start/end times). Use these outputs
with your renderer/overlayer of choice.

Goals:
- Use whisperx to transcribe + align when possible.
- Load audio robustly into a numpy array for alignment.
- Fall back to per-segment evenly-distributed word timings if alignment fails.
- Produce:
  - <basename>.srt  (segment-level subtitles)
  - <basename>_karaoke.json (segments + per-word timings)
Usage:
  python scripts/generate_word_aligned_subtitles.py input.mp4 --model small --out-dir out/
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import logging
from typing import Optional, List, Dict

logger = logging.getLogger("gen_subs")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# Helpers for audio loading (robust)
def _load_audio_as_numpy(path: str, sample_rate: int = 16000):
    """
    Try multiple backends to load audio as a 1-D numpy.float32 array.
    Order: whisperx.load_audio (if present and returns ndarray) -> torchaudio -> soundfile -> moviepy -> raise.
    """
    try:
        import numpy as _np
    except Exception:
        raise RuntimeError("numpy is required (pip install numpy)")

    # whisperx.load_audio as a first (but validate return type)
    try:
        import whisperx
        if hasattr(whisperx, "load_audio"):
            logger.info("Trying whisperx.load_audio(...)")
            a = whisperx.load_audio(path, sr=sample_rate)
            if isinstance(a, _np.ndarray):
                return a.astype("float32")
            else:
                logger.debug("whisperx.load_audio returned %s (not ndarray), skipping", type(a))
    except Exception as e:
        logger.debug("whisperx.load_audio unavailable/failed: %s", e)

    # torchaudio
    try:
        import torchaudio
        import torch
        logger.info("Trying torchaudio.load(...)")
        waveform, sr = torchaudio.load(path)  # (channels, samples)
        if waveform.ndim == 2:
            waveform = waveform.mean(dim=0)
        arr = waveform.detach().cpu().numpy()
        if sr != sample_rate:
            try:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=sample_rate)
                arr = resampler(torch.from_numpy(arr)).numpy()
            except Exception:
                logger.debug("torchaudio resample not available; leaving original sr=%s", sr)
        return arr.astype("float32")
    except Exception as e:
        logger.debug("torchaudio load failed: %s", e)

    # soundfile
    try:
        import soundfile as sf
        import numpy as _np
        logger.info("Trying soundfile.read(...)")
        data, sr = sf.read(path, dtype="float32")
        if data.ndim == 2:
            data = data.mean(axis=1)
        if sr != sample_rate:
            try:
                import librosa
                data = librosa.resample(data, orig_sr=sr, target_sr=sample_rate)
            except Exception:
                logger.debug("librosa not available; leaving original sr=%s", sr)
        return _np.array(data, dtype="float32")
    except Exception as e:
        logger.debug("soundfile load failed: %s", e)

    # moviepy fallback: write temp wav then read with soundfile
    try:
        from moviepy.editor import AudioFileClip, VideoFileClip
        import numpy as _np
        import soundfile as sf
        logger.info("Trying moviepy fallback audio extraction")
        clip = None
        try:
            clip = AudioFileClip(path)
        except Exception:
            v = VideoFileClip(path)
            if v.audio is None:
                v.close()
                raise RuntimeError("No audio stream found in file")
            clip = v.audio
        # moviepy's to_soundarray expects duration; use iter
        arr = clip.to_soundarray(fps=sample_rate)
        clip.close()
        # arr: NxC
        if arr.ndim == 2:
            arr = arr.mean(axis=1)
        return _np.array(arr, dtype="float32")
    except Exception as e:
        logger.debug("moviepy fallback failed: %s", e)

    raise RuntimeError("Failed to load audio. Install torchaudio or soundfile (and optionally librosa/moviepy).")


# Formatting helpers
def seconds_to_srt_time(s: float) -> str:
    if s < 0:
        s = 0.0
    ms = int(round(s * 1000))
    h = ms // 3600000
    ms -= h * 3600000
    m = ms // 60000
    ms -= m * 60000
    sec = ms // 1000
    ms -= sec * 1000
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

def write_srt(segments: List[Dict], out_path: str):
    with open(out_path, "w", encoding="utf-8") as fh:
        for i, seg in enumerate(segments, start=1):
            start = seconds_to_srt_time(seg.get("start", 0.0))
            end = seconds_to_srt_time(seg.get("end", seg.get("start", 0.0)))
            text = (seg.get("text") or "").strip()
            fh.write(f"{i}\n{start} --> {end}\n{text}\n\n")
    logger.info("Wrote SRT: %s", out_path)

def write_karaoke_json(segments: List[Dict], out_path: str):
    # Ensure the words are simple floats and strings
    safe = []
    for seg in segments:
        s = float(seg.get("start", 0.0))
        e = float(seg.get("end", s))
        text = seg.get("text", "") or ""
        words = []
        for w in seg.get("words", []) or []:
            try:
                words.append({"word": str(w.get("word", "")).strip(), "start": float(w.get("start", s)), "end": float(w.get("end", s))})
            except Exception:
                continue
        safe.append({"start": s, "end": e, "text": text, "words": words})
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"segments": safe}, fh, indent=2, ensure_ascii=False)
    logger.info("Wrote karaoke json: %s", out_path)

# Core transcription + alignment flow
def transcribe_and_align(path: str, model_name: str = "base", device: Optional[str] = None, force_cpu: bool = False, compute_type_cpu: str = "float32"):
    try:
        import torch
    except Exception:
        raise RuntimeError("Install torch before running this script")

    if force_cpu:
        device = "cpu"
    elif device:
        device = device
    else:
        device = "cuda" if torch.cuda.is_available() else "cpu"

    try:
        import whisperx
    except Exception:
        raise RuntimeError("Install whisperx (pip install whisperx) to use this script")

    # if running on CPU prefer float32
    compute_type = None
    if device == "cpu":
        compute_type = compute_type_cpu

    logger.info("Loading ASR model '%s' on %s (compute_type=%s)", model_name, device, compute_type)
    try:
        if compute_type is not None:
            model = whisperx.load_model(model_name, device=device, compute_type=compute_type)
        else:
            model = whisperx.load_model(model_name, device=device)
    except TypeError:
        # whisperx.load_model may not accept compute_type kwarg in some versions
        model = whisperx.load_model(model_name, device=device)

    logger.info("Transcribing (this may take a while)...")
    result = model.transcribe(path)

    segments = result.get("segments", []) or []
    language = result.get("language", None) or None
    logger.info("Transcription produced %d segments (language=%s)", len(segments), language)

    # Try to align to word-level timestamps
    try:
        logger.info("Loading align model...")
        try:
            align_model, metadata = whisperx.load_align_model(language_code=language, device=device)
        except TypeError:
            # older signature
            align_model, metadata = whisperx.load_align_model(language, device)
        # load audio as numpy for alignment
        sample_rate = int(metadata.get("sample_rate", 16000)) if isinstance(metadata, dict) else 16000
        audio_np = _load_audio_as_numpy(path, sample_rate)
        logger.info("Calling whisperx.align(...) to compute word timestamps")
        # preferred call: whisperx.align(segments, metadata, audio_np, align_model, device)
        try:
            aligned = whisperx.align(segments, metadata, audio_np, align_model, device)
        except TypeError:
            # different arg order in other versions: try alternative
            aligned = whisperx.align(segments, align_model, metadata, audio_np, device)
        # normalize aligned_result to segments with words
        if aligned and "segments" in aligned:
            out_segs = []
            for seg in aligned["segments"]:
                words = []
                for w in seg.get("words", []) or []:
                    token = (w.get("word") or w.get("token") or "").strip()
                    if not token:
                        continue
                    try:
                        ws = float(w.get("start", seg.get("start", 0.0)))
                        we = float(w.get("end", seg.get("end", ws)))
                    except Exception:
                        continue
                    words.append({"word": token, "start": ws, "end": we})
                out_segs.append({"start": float(seg.get("start", 0.0)), "end": float(seg.get("end", seg.get("start", 0.0))), "text": seg.get("text", ""), "words": words})
            logger.info("Alignment successful: %d aligned segments", len(out_segs))
            return out_segs
        else:
            logger.warning("whisperx.align returned no segments; falling back")
    except Exception as e:
        logger.warning("Alignment failed or not possible with whisperx: %s", e)

    # Fallback: build per-segment tokens and distribute timings evenly across spoken segment
    logger.info("Falling back to per-segment even distribution of words")
    fallback = []
    import re
    word_re = re.compile(r"\S+")
    for seg in segments:
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        text = (seg.get("text", "") or "").strip()
        tokens = word_re.findall(text)
        if not tokens:
            continue
        seg_dur = max(0.001, seg_end - seg_start)
        per = seg_dur / max(1, len(tokens))
        words = []
        for i, tk in enumerate(tokens):
            ws = seg_start + i * per
            we = ws + per
            words.append({"word": tk, "start": ws, "end": we})
        fallback.append({"start": seg_start, "end": seg_end, "text": text, "words": words})
    logger.info("Built fallback segments: %d", len(fallback))
    return fallback

def main():
    p = argparse.ArgumentParser(description="Generate SRT + karaoke JSON using WhisperX word timings (no scrolling logic).")
    p.add_argument("input", help="input video file")
    p.add_argument("--out-dir", default=None, help="output directory (defaults to input file folder)")
    p.add_argument("--model", default="base", help="whisperx model: tiny, base, small, ...")
    p.add_argument("--device", default=None, help="cuda or cpu (auto-detect if omitted)")
    p.add_argument("--force-cpu", action="store_true", help="force CPU even if cuda available")
    p.add_argument("--no-srt", action="store_true", help="don't emit SRT")
    p.add_argument("--no-karaoke", action="store_true", help="don't emit karaoke JSON")
    args = p.parse_args()

    if not os.path.isfile(args.input):
        logger.error("Input not found: %s", args.input)
        sys.exit(2)

    out_dir = args.out_dir or os.path.dirname(os.path.abspath(args.input)) or "."
    os.makedirs(out_dir, exist_ok=True)

    try:
        segments = transcribe_and_align(args.input, model_name=args.model, device=args.device, force_cpu=args.force_cpu)
    except Exception as e:
        logger.exception("Transcribe+align failed: %s", e)
        sys.exit(1)

    base = os.path.splitext(os.path.basename(args.input))[0]
    if not args.no_srt:
        srt_path = os.path.join(out_dir, f"{base}.srt")
        # For SRT, we use segment-level boundaries. Build segments for SRT by merging words back to segments:
        srt_segs = []
        for seg in segments:
            srt_segs.append({"start": seg["start"], "end": seg["end"], "text": seg.get("text") or " ".join(w["word"] for w in seg.get("words", []))})
        write_srt(srt_segs, srt_path)

    if not args.no_karaoke:
        json_path = os.path.join(out_dir, f"{base}_karaoke.json")
        write_karaoke_json(segments, json_path)

    logger.info("Done. Outputs written to %s", out_dir)

if __name__ == "__main__":
    main()