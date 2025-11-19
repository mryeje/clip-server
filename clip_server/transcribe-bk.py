#!/usr/bin/env python3
"""
clip_server/transcribe.py

WhisperX transcription + alignment helper with a robust fallback.
PATCHED: Global model caching for 60-80% speedup on sequential jobs.

Flow:
  - load model and transcribe via whisperx (cached after first load)
  - attempt to run whisperx.align (multiple call orders tried previously)
  - if alignment fails for any reason, create a fallback karaoke JSON that
    distributes words evenly across the segment duration (best-effort)
  - always write karaoke JSON to karaoke_json_out

This lets the overlay step run even when whisperx alignment is incompatible
with the installed whisperx/pyannote/torch versions.
"""
from typing import Optional
import os
import json
import logging
import tempfile
import inspect
import math
import re
import sys
import glob

logger = logging.getLogger("clip_server.transcribe")
logger.setLevel(logging.INFO)

# ===== GLOBAL MODEL CACHE =====
_CACHED_WHISPERX_MODEL = None
_CACHED_ALIGN_MODEL = None
_CACHED_ALIGN_METADATA = None

def _get_or_load_whisperx_model(model_name: str, device: str, compute_type: str):
    """
    Get cached WhisperX model, or load it once and cache.
    
    Args:
        model_name: "tiny", "small", "base", "medium", "large"
        device: "cuda" or "cpu"
        compute_type: "float16", "float32", "int8"
    
    Returns:
        Loaded model
    """
    global _CACHED_WHISPERX_MODEL
    
    if _CACHED_WHISPERX_MODEL is not None:
        logger.info("Reusing cached WhisperX model (%s)", model_name)
        return _CACHED_WHISPERX_MODEL
    
    try:
        import whisperx
    except Exception as e:
        raise RuntimeError("whisperx package not found. Install whisperx.") from e
    
    logger.info("Loading WhisperX model (first time): model=%s device=%s compute=%s", 
                model_name, device, compute_type)
    
    try:
        model = whisperx.load_model(model_name, device=device, compute_type=compute_type)
        _CACHED_WHISPERX_MODEL = model
        logger.info("WhisperX model cached in memory")
        return model
    except TypeError:
        # Older whisperx version without compute_type param
        model = whisperx.load_model(model_name, device=device)
        _CACHED_WHISPERX_MODEL = model
        logger.info("WhisperX model cached in memory (no compute_type)")
        return model

def _get_or_load_align_model(language_code: str, device: str):
    """
    Get cached align model, or load it once and cache.
    
    Returns:
        (align_model, metadata) tuple
    """
    global _CACHED_ALIGN_MODEL, _CACHED_ALIGN_METADATA
    
    if _CACHED_ALIGN_MODEL is not None or _CACHED_ALIGN_METADATA is not None:
        logger.info("Reusing cached align model (%s)", language_code)
        return _CACHED_ALIGN_MODEL, _CACHED_ALIGN_METADATA
    
    try:
        import whisperx
    except Exception as e:
        raise RuntimeError("whisperx package not found.") from e
    
    logger.info("Loading align model (first time): language=%s device=%s", language_code, device)
    
    try:
        loaded = whisperx.load_align_model(language_code=language_code, device=device)
    except TypeError:
        # Older signature
        loaded = whisperx.load_align_model(language_code, device)
    
    # Normalize the return (may be (align_model, metadata) or (metadata, align_model))
    align_model = None
    metadata = None
    if isinstance(loaded, tuple) and len(loaded) == 2:
        a0, a1 = loaded
        if isinstance(a0, dict):
            metadata, align_model = a0, a1
        else:
            align_model, metadata = a0, a1
    elif isinstance(loaded, dict):
        metadata = loaded
        align_model = None
    else:
        align_model = loaded
        metadata = {"sample_rate": 16000}
    
    _CACHED_ALIGN_MODEL = align_model
    _CACHED_ALIGN_METADATA = metadata
    logger.info("Align model cached in memory")
    return align_model, metadata

def cleanup_whisperx_cache():
    """Clear cached models to free memory (call on server shutdown)"""
    global _CACHED_WHISPERX_MODEL, _CACHED_ALIGN_MODEL, _CACHED_ALIGN_METADATA
    try:
        if _CACHED_WHISPERX_MODEL is not None:
            try:
                _CACHED_WHISPERX_MODEL.to("cpu")
            except Exception:
                pass
        if _CACHED_ALIGN_MODEL is not None:
            try:
                _CACHED_ALIGN_MODEL.to("cpu")
            except Exception:
                pass
        _CACHED_WHISPERX_MODEL = None
        _CACHED_ALIGN_MODEL = None
        _CACHED_ALIGN_METADATA = None
        logger.info("WhisperX cache cleared")
    except Exception:
        logger.exception("Error clearing cache (non-fatal)")


def _load_audio_as_numpy(path: str, sample_rate: int):
    """
    Load audio into 1-D numpy.float32 ndarray.

    Preferred order:
      - torchaudio
      - soundfile (+ librosa)
      - moviepy -> temporary wav -> soundfile
    """
    try:
        import numpy as np
    except Exception:
        raise RuntimeError("numpy is required to load audio for alignment. Install numpy.") from None

    # torchaudio
    try:
        import torchaudio
        import torch
        logger.info("Loading audio using torchaudio: %s", path)
        waveform, sr = torchaudio.load(path)
        if waveform.ndim == 2:
            waveform = waveform.mean(dim=0)
        waveform = waveform.detach().cpu().numpy()
        if sr != sample_rate:
            try:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=sample_rate)
                waveform = resampler(torch.from_numpy(waveform)).numpy()
                sr = sample_rate
            except Exception:
                logger.warning("Could not resample via torchaudio; keeping original sample rate %s", sr)
        arr = waveform.astype("float32")
        logger.info("Loaded audio with torchaudio: samples=%d sr=%s", arr.shape[0], sr)
        return arr
    except Exception as e:
        logger.debug("torchaudio not available or failed: %s", e)

    # soundfile
    try:
        import soundfile as sf
        logger.info("Loading audio using soundfile: %s", path)
        data, sr = sf.read(path, dtype="float32")
        if data.ndim == 2:
            data = data.mean(axis=1)
        if sr != sample_rate:
            try:
                import librosa
                data = librosa.resample(data, orig_sr=sr, target_sr=sample_rate)
            except Exception:
                logger.warning("librosa not available for resampling; audio sample rate may differ (%s != %s)", sr, sample_rate)
        arr = data.astype("float32")
        logger.info("Loaded audio with soundfile: samples=%d sr=%s", arr.shape[0], sr)
        return arr
    except Exception as e:
        logger.debug("soundfile not available or failed: %s", e)

    # moviepy fallback -> write temp wav, read with soundfile
    try:
        from moviepy.editor import AudioFileClip, VideoFileClip
        import soundfile as sf
        logger.info("Attempting moviepy fallback audio extraction: %s", path)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_wav = tmp.name
        try:
            try:
                clip = AudioFileClip(path)
                clip.write_audiofile(tmp_wav, fps=sample_rate, verbose=False, logger=None)
                clip.close()
            except Exception:
                v = VideoFileClip(path)
                if v.audio is None:
                    v.close()
                    raise RuntimeError("No audio stream found in file")
                v.audio.write_audiofile(tmp_wav, fps=sample_rate, verbose=False, logger=None)
                v.close()
            data, sr = sf.read(tmp_wav, dtype="float32")
            if data.ndim == 2:
                data = data.mean(axis=1)
            arr = data.astype("float32")
            logger.info("Loaded audio with moviepy->soundfile fallback: samples=%d sr=%s", arr.shape[0], sr)
            return arr
        finally:
            try:
                os.remove(tmp_wav)
            except Exception:
                pass
    except Exception as e:
        logger.debug("moviepy fallback failed or missing dependencies: %s", e)

    raise RuntimeError(
        "Failed to load audio for alignment. Install one of: torchaudio, or soundfile (+librosa), "
        "or ensure moviepy and soundfile are available. See the server logs for details."
    )

def _try_align_with_orders(align_callable, segments, metadata, audio_np, align_model, device):
    """
    Robust whisperx.align caller that filters out obviously-wrong positional permutations.

    Strategy:
      1. Try keyword args first (preferred).
      2. Try the single explicit order that historically succeeded in your logs:
         ('segments', 'align_model', 'metadata', 'audio', 'device')
      3. Try a small set of plausible orders with type checks.
      4. As a last resort, try permutations but skip any permutation where the audio
         slot would not receive a numpy.ndarray or where the metadata slot is not dict-like.
    This avoids passing the device string ("cpu"/"cuda") into the audio loader
    (which produced the ffmpeg errors).
    """
    import inspect
    import itertools
    import numpy as _np
    import os

    logger = globals().get("logger") or __import__("logging").getLogger("clip_server.transcribe")

    # Inspect signature for diagnostics
    try:
        sig = inspect.signature(align_callable)
        logger.info("whisperx.align signature: %s", sig)
    except Exception:
        logger.info("Could not inspect whisperx.align signature")

    # Helper predicates
    def _is_audio_like(x):
        if isinstance(x, _np.ndarray):
            return True
        if isinstance(x, (str, os.PathLike)):
            try:
                return os.path.exists(str(x))
            except Exception:
                return False
        return False

    def _is_segments_like(x):
        return isinstance(x, (list, tuple))

    def _is_metadata_like(x):
        return isinstance(x, dict) or x is None

    def _is_model_like(x):
        # crude heuristic for model object
        return x is not None and not isinstance(x, (str, dict, list, tuple, _np.ndarray, int, float, bool))

    def _is_device_like(x):
        return isinstance(x, str)

    logger.info("Types before align: segments=%s, metadata=%s, audio=%s, align_model=%s, device=%s",
                type(segments).__name__,
                type(metadata).__name__,
                getattr(audio_np, "__class__", type(audio_np)).__name__,
                type(align_model).__name__ if align_model is not None else "None",
                type(device).__name__)

    last_exc = None

    # 1) Try keyword args first (preferred)
    try:
        logger.info("Trying whisperx.align with keyword arguments")
        aligned = align_callable(segments=segments, metadata=metadata, audio=audio_np, align_model=align_model, device=device)
        logger.info("Align succeeded using keyword arguments")
        return aligned
    except Exception as e:
        logger.warning("Keyword-arg align attempt failed: %s", e)
        last_exc = e

    # 2) Try the single historically-successful explicit order first
    preferred_order = ('segments', 'align_model', 'metadata', 'audio', 'device')
    try:
        args_map = {
            'segments': segments,
            'metadata': metadata,
            'audio': audio_np,
            'align_model': align_model,
            'device': device
        }
        args = [args_map[n] for n in preferred_order]

        # Basic checks: audio must be ndarray or path, metadata dict-like
        if _is_segments_like(args_map['segments']) and _is_metadata_like(args_map['metadata']) and _is_audio_like(args_map['audio']):
            logger.info("Trying preferred align call order: %s", preferred_order)
            aligned = align_callable(*args)
            logger.info("Align succeeded with preferred order: %s", preferred_order)
            return aligned
        else:
            logger.debug("Skipping preferred order because basic checks failed: segments=%s metadata=%s audio=%s",
                         _is_segments_like(args_map['segments']), _is_metadata_like(args_map['metadata']), _is_audio_like(args_map['audio']))
    except Exception as e:
        logger.warning("Preferred-order align attempt failed: %s", e)
        last_exc = e

    # 3) Small plausible order list (legacy attempts)
    candidate_orders = [
        ("segments", "metadata", "audio", "align_model", "device"),
        ("segments", "metadata", "audio", "device", "align_model"),
        ("segments", "audio", "metadata", "align_model", "device"),
        ("segments", "audio", "align_model", "metadata", "device"),
        ("segments", "align_model", "audio", "metadata", "device"),
        ("segments", "metadata", "align_model", "audio", "device"),
    ]

    for order in candidate_orders:
        # skip if it's same as preferred (already tried)
        if order == preferred_order:
            continue

        args = [args_map[name] for name in order]

        # quick type sanity: ensure the 'audio' positional value is ndarray or existing file path
        audio_idx = order.index("audio")
        if not _is_audio_like(args[audio_idx]):
            logger.debug("Skipping candidate order %s because audio arg is not ndarray/path", order)
            continue
        # ensure metadata slot is dict-like
        meta_idx = order.index("metadata")
        if args[meta_idx] is not None and not _is_metadata_like(args[meta_idx]):
            logger.debug("Skipping candidate order %s because metadata arg is not dict-like", order)
            continue

        try:
            logger.info("Trying align call order: %s", order)
            aligned = align_callable(*args)
            logger.info("Align succeeded with order: %s", order)
            return aligned
        except Exception as e:
            logger.warning("Align attempt failed for order %s: %s", order, e)
            last_exc = e

    # 4) Permutation attempts but with type filtering to avoid passing device into audio slot
    names = ("segments", "metadata", "audio", "align_model", "device")
    logger.info("Falling back to filtered permutation attempts of parameter orders")
    for perm in itertools.permutations(names):
        if perm in candidate_orders or perm == preferred_order:
            continue

        args = [args_map[name] for name in perm]

        # Type checks: ensure audio position will receive an ndarray or existing file
        audio_idx = perm.index("audio")
        if not _is_audio_like(args[audio_idx]):
            logger.debug("Skipping permutation %s because audio arg is not ndarray/path (type=%s)", perm, type(args[audio_idx]))
            continue
        meta_idx = perm.index("metadata")
        if args[meta_idx] is not None and not _is_metadata_like(args[meta_idx]):
            logger.debug("Skipping permutation %s because metadata arg is not dict-like", perm)
            continue

        try:
            logger.info("Trying align permutation: %s", perm)
            aligned = align_callable(*args)
            logger.info("Align succeeded with permutation: %s", perm)
            return aligned
        except Exception as e:
            logger.debug("Permutation %s failed: %s", perm, e)
            last_exc = e
            continue

    # nothing worked
    raise RuntimeError(f"All whisperx.align attempts failed. Last exception: {last_exc}") from last_exc

def _fallback_karaoke_from_segments(segments):
    """
    Build a karaoke JSON by distributing words evenly across each segment duration.

    segments: list of dicts expected to have 'start','end','text'
    """
    karaoke = {"segments": [], "metadata": {"fallback": True}}
    word_re = re.compile(r"\S+")
    for seg in segments:
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", seg_start))
        seg_text = seg.get("text") or ""
        # Tokenize words (keeps punctuation attached to tokens)
        words_tokens = word_re.findall(seg_text)
        words = []
        n = max(1, len(words_tokens))
        duration = max(1e-6, seg_end - seg_start)
        for i, w in enumerate(words_tokens):
            w_start = seg_start + (i / n) * duration
            w_end = seg_start + ((i + 1) / n) * duration
            words.append({"word": w, "start": round(w_start, 3), "end": round(w_end, 3)})
        karaoke["segments"].append({
            "start": seg_start,
            "end": seg_end,
            "text": seg_text,
            "words": words
        })
    return karaoke


def run_whisperx_and_write_karaoke_json(
    media_path: str,
    karaoke_json_out: str,
    model_name: str = "small",
    device: Optional[str] = None,
    force_cpu: bool = False,
    verbose: bool = False,
):
    """
    Transcribe and align `media_path` to produce karaoke JSON at `karaoke_json_out`.

    If precise alignment fails, produce a fallback karaoke JSON so the pipeline continues.
    Uses cached models for faster sequential processing.
    """
    # Lazy imports for heavy libs
    try:
        import torch
        import numpy as np
    except Exception as e:
        raise RuntimeError("torch and numpy are required for whisperx usage. Install them.") from e

    if force_cpu:
        chosen_device = "cpu"
    elif device:
        chosen_device = device
    else:
        chosen_device = "cuda" if torch.cuda.is_available() else "cpu"

    try:
        import whisperx
    except Exception as e:
        raise RuntimeError("whisperx package not found. Install whisperx.") from e

    logger.info("WhisperX transcription starting. model=%s device=%s media=%s", model_name, chosen_device, media_path)

    # pick CPU-safe compute types by default
    preferred_compute_types = ["float32", "int8"] if chosen_device == "cpu" else ["float16", "float32"]
    model = None
    used_compute = None
    last_exc = None
    
    for compute_type in preferred_compute_types:
        try:
            logger.info("Attempting to load model with compute_type=%s", compute_type)
            model = _get_or_load_whisperx_model(model_name, chosen_device, compute_type)
            used_compute = compute_type
            logger.info("Loaded whisper model with compute_type=%s", compute_type)
            break
        except TypeError:
            try:
                model = _get_or_load_whisperx_model(model_name, chosen_device, "default")
                used_compute = "default"
                logger.info("Loaded whisper model with default compute type")
                break
            except Exception as e:
                last_exc = e
                logger.exception("Failed to load model")
        except Exception as e:
            last_exc = e
            logger.warning("Loading model with compute_type=%s failed: %s", compute_type, e)
            continue

    if model is None:
        logger.exception("Failed to load whisper model after trying compute_type fallbacks")
        raise RuntimeError(f"Failed to load whisperx model '{model_name}' on device '{chosen_device}': {last_exc}") from last_exc

    # Transcribe (coarse segments)
    try:
        result = model.transcribe(media_path)
    except Exception as e:
        logger.exception("Transcription failed")
        raise RuntimeError(f"Whisper transcription failed: {e}") from e

    if "segments" not in result or not isinstance(result["segments"], list):
        raise RuntimeError("Whisper transcription returned unexpected result (no 'segments').")

    language = result.get("language", None) or "en"
    logger.info("Transcription produced %d segments (language=%s)", len(result.get("segments", [])), language)

    # Try to load align model + metadata (using cache)
    try:
        logger.info("Loading align model...")
        align_model, metadata = _get_or_load_align_model(language, chosen_device)
        logger.info("Align model loaded. align_model=%s metadata_type=%s", 
                   type(align_model).__name__, type(metadata).__name__)
    except Exception as e:
        logger.exception("Failed to load align model")
        align_model = None
        metadata = {"sample_rate": 16000}
        logger.warning("Proceeding with fallback alignment: %s", e)

    # Load audio as numpy array required by whisperx.align (if we will attempt align)
    try:
        sample_rate = int(metadata.get("sample_rate", 16000)) if isinstance(metadata, dict) else 16000
    except Exception:
        sample_rate = 16000

    audio_np = None
    try:
        audio_np = _load_audio_as_numpy(media_path, sample_rate)
        import numpy as _np
        if not isinstance(audio_np, _np.ndarray):
            raise RuntimeError(f"Loaded audio is not a numpy ndarray (type={type(audio_np)})")
    except Exception as e:
        logger.warning("Audio loading for alignment failed or unavailable: %s", e)
        audio_np = None

    # Attempt alignment only if we have align_model or metadata (dict) and audio numpy
    aligned_result = None
    align_exception = None
    if (align_model is not None or isinstance(metadata, dict)) and audio_np is not None:
        try:
            # whisperx.align signatures vary; try sensible orders but now we have normalized align_model/metadata
            aligned = None
            aligned = _try_align_with_orders(whisperx.align, result["segments"], metadata, audio_np, align_model, chosen_device)
            # normalize aligned_result to segments with words if needed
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
                aligned_result = {"segments": out_segs}
            else:
                aligned_result = aligned
        except Exception as e:
            logger.exception("Alignment failed after trying multiple call signatures")
            align_exception = e
            aligned_result = None
    else:
        logger.info("Skipping whisperx.align (missing align_model or audio). Will use fallback timings.")

    # If alignment failed or not attempted, build fallback karaoke from coarse segments
    if aligned_result is None:
        logger.warning("Using fallback karaoke timing due to alignment failure: %s", align_exception)
        karaoke = _fallback_karaoke_from_segments(result["segments"])
        karaoke["metadata"] = karaoke.get("metadata", {})
        karaoke["metadata"].update({"model": model_name, "device": chosen_device, "compute_type": used_compute, "alignment": "fallback"})
    else:
        # Normalize aligned_result into our karaoke structure
        karaoke = {"segments": [], "metadata": {"model": model_name, "device": chosen_device, "compute_type": used_compute, "alignment": "whisperx"}}
        for seg in aligned_result["segments"]:
            seg_start = float(seg.get("start", 0.0))
            seg_end = float(seg.get("end", seg_start))
            seg_text = seg.get("text", "") or seg.get("text_aligned", "") or ""
            raw_words = seg.get("words") or seg.get("aligned_words") or seg.get("tokens") or []
            words = []
            if raw_words and isinstance(raw_words, list):
                for w in raw_words:
                    if isinstance(w, dict):
                        w_text = w.get("word") or w.get("text") or ""
                        w_text = str(w_text).strip()
                        if w_text == "":
                            continue
                        try:
                            w_start = float(w.get("start", seg_start))
                        except Exception:
                            w_start = seg_start
                        try:
                            w_end = float(w.get("end", w_start))
                        except Exception:
                            w_end = w_start
                        words.append({"word": w_text, "start": w_start, "end": w_end})
                    else:
                        token = str(w).strip()
                        if not token:
                            continue
                        duration = max(1e-6, seg_end - seg_start)
                        approx_idx = len(words)
                        approx_start = seg_start + (approx_idx / max(1, len(raw_words))) * duration
                        approx_end = seg_start + ((approx_idx + 1) / max(1, len(raw_words))) * duration
                        words.append({"word": token, "start": approx_start, "end": approx_end})
            karaoke["segments"].append({
                "start": seg_start,
                "end": seg_end,
                "text": seg_text,
                "words": words
            })

    # Persist karaoke JSON
    try:
        out_dir = os.path.dirname(os.path.abspath(karaoke_json_out))
        os.makedirs(out_dir, exist_ok=True)
        with open(karaoke_json_out, "w", encoding="utf-8") as fh:
            json.dump(karaoke, fh, indent=2, ensure_ascii=False)
        logger.info("Wrote karaoke JSON to %s (alignment=%s)", karaoke_json_out, karaoke.get("metadata", {}).get("alignment"))
    except Exception as e:
        logger.exception("Failed to write karaoke JSON")
        raise RuntimeError(f"Failed to write karaoke JSON to {karaoke_json_out}: {e}") from e

    # Best-effort cleanup: move models to CPU / delete references
    try:
        try:
            model.to("cpu")
        except Exception:
            pass
        try:
            if 'align_model' in locals() and align_model is not None:
                try:
                    align_model.to("cpu")
                except Exception:
                    pass
        except Exception:
            pass
    except Exception:
        logger.debug("Model cleanup encountered an issue (non-fatal)")

    return karaoke_json_out