"""
clip_server/audio_normalize.py

Adaptive audio normalization with automatic level detection and compression.
Measures input loudness and applies appropriate boost for quiet audio.
"""

import os
import subprocess
import json
import logging
from typing import Optional, Dict

logger = logging.getLogger(__name__)

# ========== CONFIGURATION ==========
QUIET_THRESHOLD = -30.0  # Below this = very quiet, needs aggressive boost
NORMAL_THRESHOLD = -25.0  # Below this = slightly quiet, needs moderate boost
TARGET_LOUDNESS = -16.0  # YouTube/TikTok standard
ENABLE_COMPRESSION = True  # Apply compression to quiet audio
# ===================================

def measure_loudness(input_path: str) -> Optional[Dict[str, float]]:
    """
    Measure input audio loudness using ffmpeg's loudnorm filter.
    
    Args:
        input_path: Path to input video/audio file
        
    Returns:
        Dict with keys: integrated, range, true_peak, threshold
        None if measurement fails
    """
    logger.info("Measuring input audio levels for: %s", os.path.basename(input_path))
    
    cmd = [
        "ffmpeg",
        "-i", input_path,
        "-af", "loudnorm=print_format=json",
        "-f", "null",
        "-"
    ]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=60
        )
        
        stderr = result.stderr
        json_start = stderr.rfind("{")
        json_end = stderr.rfind("}") + 1
        
        if json_start == -1 or json_end == 0:
            logger.warning("Could not parse loudness measurement for %s", input_path)
            return None
        
        json_str = stderr[json_start:json_end]
        loudness_data = json.loads(json_str)
        
        integrated = float(loudness_data.get("input_i", -999))
        lra = float(loudness_data.get("input_lra", 0))
        true_peak = float(loudness_data.get("input_tp", 0))
        threshold = float(loudness_data.get("input_thresh", 0))
        
        logger.info("Audio levels: integrated=%s LUFS, range=%s LU, true_peak=%s dBTP",
                   f"{integrated:.1f}", f"{lra:.1f}", f"{true_peak:.1f}")
        
        return {
            "integrated": integrated,
            "range": lra,
            "true_peak": true_peak,
            "threshold": threshold
        }
        
    except subprocess.TimeoutExpired:
        logger.error("Loudness measurement timeout for %s", input_path)
        return None
    except Exception as e:
        logger.exception("Failed to measure loudness for %s: %s", input_path, e)
        return None

def determine_normalization_strategy(loudness_data: Optional[Dict[str, float]]) -> Dict:
    """
    Determine optimal normalization settings based on input loudness.
    
    Args:
        loudness_data: Output from measure_loudness()
        
    Returns:
        Dict with normalization strategy parameters
    """
    
    if not loudness_data or loudness_data["integrated"] < -70:
        logger.warning("No valid loudness data - using default settings")
        return {
            "method": "default",
            "target": TARGET_LOUDNESS,
            "compression": False,
            "reason": "No measurement data"
        }
    
    input_loudness = loudness_data["integrated"]
    
    # Very quiet audio - aggressive boost + compression
    if input_loudness < QUIET_THRESHOLD:
        logger.info("VERY QUIET audio detected (%s LUFS) - applying aggressive boost", f"{input_loudness:.1f}")
        return {
            "method": "aggressive",
            "target": -14.0,
            "compression": True,
            "compression_ratio": "3:1",
            "compression_threshold": -20,
            "makeup_gain": 3.0,
            "attack": 20,
            "release": 250,
            "reason": f"Input {input_loudness:.1f} LUFS (very quiet)"
        }
    
    # Moderately quiet - moderate boost + light compression
    elif input_loudness < NORMAL_THRESHOLD:
        logger.info("QUIET audio detected (%s LUFS) - applying moderate boost", f"{input_loudness:.1f}")
        return {
            "method": "moderate",
            "target": -15.0,
            "compression": True,
            "compression_ratio": "2:1",
            "compression_threshold": -18,
            "makeup_gain": 2.0,
            "attack": 20,
            "release": 250,
            "reason": f"Input {input_loudness:.1f} LUFS (quiet)"
        }
    
    # Normal audio - standard normalization
    else:
        logger.info("Normal audio levels (%s LUFS) - applying standard normalization", f"{input_loudness:.1f}")
        return {
            "method": "standard",
            "target": TARGET_LOUDNESS,
            "compression": False,
            "reason": f"Input {input_loudness:.1f} LUFS (normal)"
        }

def normalize_audio(input_path: str, output_path: str, strategy: Optional[Dict] = None) -> bool:
    """
    Apply adaptive audio normalization to video file.
    
    Args:
        input_path: Input video file path
        output_path: Output video file path
        strategy: Optional pre-determined strategy (from determine_normalization_strategy)
                 If None, will measure and determine automatically
        
    Returns:
        True if successful, False otherwise
    """
    
    # Measure loudness if strategy not provided
    if strategy is None:
        loudness_data = measure_loudness(input_path)
        strategy = determine_normalization_strategy(loudness_data)
    
    logger.info("Applying %s normalization to %s", strategy["method"], os.path.basename(input_path))
    logger.info("Target: %s LUFS, Compression: %s", 
               f"{strategy['target']:.1f}",
               "YES" if strategy.get("compression") else "NO")
    
    # Build audio filter chain
    if strategy.get("compression") and ENABLE_COMPRESSION:
        audio_filter = (
            f"acompressor="
            f"ratio={strategy['compression_ratio']}:"
            f"threshold={strategy['compression_threshold']}dB:"
            f"knee=3:"
            f"attack={strategy.get('attack', 20)}:"
            f"release={strategy.get('release', 250)}:"
            f"makeup={strategy['makeup_gain']},"
            f"loudnorm="
            f"i={strategy['target']}:"
            f"lra=7.0:"
            f"tp=-2.0"
        )
    else:
        audio_filter = (
            f"loudnorm="
            f"i={strategy['target']}:"
            f"lra=7.0:"
            f"tp=-2.0"
        )
    
    cmd = [
        "ffmpeg",
        "-i", input_path,
        "-af", audio_filter,
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-y",
        output_path
    ]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=600  # 10 min timeout for long videos
        )
        logger.info("Audio normalization complete: %s", os.path.basename(output_path))
        return True
        
    except subprocess.TimeoutExpired:
        logger.error("Audio normalization timeout for %s", input_path)
        return False
    except subprocess.CalledProcessError as e:
        logger.error("Audio normalization failed for %s: %s", input_path, e.stderr)
        return False
    except Exception as e:
        logger.exception("Unexpected error during normalization: %s", e)
        return False

def normalize_clip_adaptive(input_path: str, output_path: str) -> bool:
    """
    Adaptive audio normalization based on measured loudness.
    
    Strategies:
    - Very quiet (< -30 LUFS): Aggressive boost + compression
    - Quiet (-30 to -25 LUFS): Moderate boost + light compression
    - Normal (> -25 LUFS): Standard normalization
    """
    logger.info(f"Measuring input audio levels for: {os.path.basename(input_path)}")
    
    # Measure input loudness
    stats = measure_loudness(input_path)
    if not stats:
        logger.error(f"Failed to measure loudness for {input_path}")
        return False
    
    # CRITICAL FIX: Defensive key access with multiple fallbacks
    integrated_lufs = None
    lra = None
    true_peak = None
    
    # Try different possible key names (FFmpeg versions vary)
    for key in ["input_i", "integrated", "I", "input_integrated"]:
        if key in stats:
            try:
                integrated_lufs = float(stats[key])
                break
            except (ValueError, TypeError):
                continue
    
    for key in ["input_lra", "lra", "LRA"]:
        if key in stats:
            try:
                lra = float(stats[key])
                break
            except (ValueError, TypeError):
                continue
    
    for key in ["input_tp", "true_peak", "tp", "TP"]:
        if key in stats:
            try:
                true_peak = float(stats[key])
                break
            except (ValueError, TypeError):
                continue
    
    # Validate we got the critical value
    if integrated_lufs is None:
        logger.error(f"Could not extract integrated LUFS from stats: {stats}")
        return False
    
    # Use defaults for missing values
    if lra is None:
        lra = 10.0
        logger.warning(f"LRA not found in stats, using default: {lra}")
    
    if true_peak is None:
        true_peak = -1.0
        logger.warning(f"True peak not found in stats, using default: {true_peak}")
    
    logger.info(f"Audio levels: integrated={integrated_lufs:.1f} LUFS, range={lra:.1f} LU, true_peak={true_peak:.1f} dBTP")
    
    # Determine strategy based on input level
    if integrated_lufs < -30.0:
        # Very quiet - aggressive boost + dynamic compression
        strategy = "aggressive"
        target_lufs = -14.0
        target_lra = 7.0
        target_tp = -2.0
        use_compression = True
        
        logger.info(f"VERY QUIET audio detected ({integrated_lufs:.1f} LUFS) - applying aggressive boost")
        
    elif integrated_lufs < -22.0:  # CHANGED FROM -25.0
        # Quiet - moderate boost + light compression
        strategy = "moderate"
        target_lufs = -15.0
        target_lra = 9.0
        target_tp = -2.0
        use_compression = True
        
        logger.info(f"QUIET audio detected ({integrated_lufs:.1f} LUFS) - applying moderate boost")
        
    elif integrated_lufs < -18.0:  # NEW THRESHOLD
        # Slightly quiet - standard boost with compression
        strategy = "light"
        target_lufs = -16.0
        target_lra = 10.0
        target_tp = -1.5
        use_compression = True  # CHANGED FROM False
        
        logger.info(f"Slightly quiet audio detected ({integrated_lufs:.1f} LUFS) - applying light boost with compression")
        
    else:
        # Already loud enough - just normalize
        strategy = "minimal"
        target_lufs = -16.0
        target_lra = 11.0
        target_tp = -1.5
        use_compression = False
        
        logger.info(f"Adequate audio levels ({integrated_lufs:.1f} LUFS) - applying minimal normalization")
    
    # Build filter
    if use_compression:
        # CRITICAL FIX: Correct FFmpeg filter syntax (from earlier fix)
        # Use dynaudnorm for compression (more reliable than acompressor)
        audio_filter = f"dynaudnorm=p=0.9:m=15:s=12,loudnorm=i={target_lufs}:lra={target_lra}:tp={target_tp}"
    else:
        audio_filter = f"loudnorm=i={target_lufs}:lra={target_lra}:tp={target_tp}"
    
    logger.info(f"Applying {strategy} normalization to {os.path.basename(input_path)}")
    logger.info(f"Target: {target_lufs} LUFS, Compression: {'YES' if use_compression else 'NO'}")
    
    # Apply normalization
    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-af", audio_filter,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "128k",
        output_path
    ]
    
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False
        )
        
        if result.returncode != 0:
            logger.error(f"Audio normalization failed for {input_path}: {result.stderr}")
            return False
        
        if os.path.exists(output_path):
            logger.info(f"Audio normalization complete: {os.path.basename(output_path)}")
            return True
        else:
            logger.error(f"Output file not created: {output_path}")
            return False
            
    except Exception as e:
        logger.exception(f"Audio normalization error: {e}")
        return False