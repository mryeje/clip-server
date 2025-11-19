"""
test_adaptive_normalization.py

Measures input audio levels and applies adaptive normalization.
Automatically boosts quiet audio more aggressively.
"""

import os
import subprocess
import json
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# ========== CONFIGURATION ==========
INPUT_VIDEO = r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\clips\processed\3ac82613\clip01_vertical.mp4"
OUTPUT_DIR = r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\test_normalization"

# Loudness thresholds (LUFS)
QUIET_THRESHOLD = -30.0  # Below this = very quiet, needs aggressive boost
NORMAL_THRESHOLD = -25.0  # Below this = slightly quiet, needs moderate boost
TARGET_LOUDNESS = -16.0  # YouTube/TikTok standard

# Dynamic range compression settings
ENABLE_COMPRESSION = True  # Apply compression to quiet audio
# ===================================

def measure_loudness(input_path: str) -> dict:
    """Measure input audio loudness using ffmpeg."""
    logger.info("📊 Measuring input audio levels...")
    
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
            check=False
        )
        
        # Parse loudnorm JSON output from stderr
        stderr = result.stderr
        
        # Find JSON block in output
        json_start = stderr.rfind("{")
        json_end = stderr.rfind("}") + 1
        
        if json_start == -1 or json_end == 0:
            logger.warning("Could not parse loudness measurement")
            return None
        
        json_str = stderr[json_start:json_end]
        loudness_data = json.loads(json_str)
        
        input_i = float(loudness_data.get("input_i", -999))
        input_lra = float(loudness_data.get("input_lra", 0))
        input_tp = float(loudness_data.get("input_tp", 0))
        input_thresh = float(loudness_data.get("input_thresh", 0))
        
        logger.info(f"  Input Integrated Loudness: {input_i:.1f} LUFS")
        logger.info(f"  Input Loudness Range: {input_lra:.1f} LU")
        logger.info(f"  Input True Peak: {input_tp:.1f} dBTP")
        
        return {
            "integrated": input_i,
            "range": input_lra,
            "true_peak": input_tp,
            "threshold": input_thresh
        }
        
    except Exception as e:
        logger.error(f"Failed to measure loudness: {e}")
        return None

def determine_normalization_strategy(loudness_data: dict) -> dict:
    """Determine optimal normalization settings based on input loudness."""
    
    if not loudness_data:
        logger.warning("No loudness data - using default settings")
        return {
            "method": "default",
            "target": TARGET_LOUDNESS,
            "compression": False,
            "reason": "No measurement data"
        }
    
    input_loudness = loudness_data["integrated"]
    
    # Very quiet audio - aggressive boost + compression
    if input_loudness < QUIET_THRESHOLD:
        logger.info(f"🔊 VERY QUIET audio detected ({input_loudness:.1f} LUFS)")
        logger.info(f"   Strategy: Aggressive boost + compression")
        return {
            "method": "aggressive",
            "target": -14.0,  # 2 dB louder than standard
            "compression": True,
            "compression_ratio": "3:1",
            "compression_threshold": -20,
            "makeup_gain": 3.0,
            "reason": f"Input {input_loudness:.1f} LUFS (very quiet)"
        }
    
    # Moderately quiet - moderate boost + light compression
    elif input_loudness < NORMAL_THRESHOLD:
        logger.info(f"🔉 QUIET audio detected ({input_loudness:.1f} LUFS)")
        logger.info(f"   Strategy: Moderate boost + light compression")
        return {
            "method": "moderate",
            "target": -15.0,  # 1 dB louder than standard
            "compression": True,
            "compression_ratio": "2:1",
            "compression_threshold": -18,
            "makeup_gain": 2.0,
            "reason": f"Input {input_loudness:.1f} LUFS (quiet)"
        }
    
    # Normal audio - standard normalization
    else:
        logger.info(f"✅ NORMAL audio levels ({input_loudness:.1f} LUFS)")
        logger.info(f"   Strategy: Standard normalization")
        return {
            "method": "standard",
            "target": TARGET_LOUDNESS,
            "compression": False,
            "reason": f"Input {input_loudness:.1f} LUFS (normal)"
        }

def normalize_with_strategy(input_path: str, output_path: str, strategy: dict) -> bool:
    """Apply normalization with adaptive strategy."""
    
    logger.info(f"🎚️ Applying {strategy['method']} normalization...")
    logger.info(f"   Target: {strategy['target']:.1f} LUFS")
    
    if strategy["compression"] and ENABLE_COMPRESSION:
        logger.info(f"   Compression: {strategy['compression_ratio']} @ {strategy['compression_threshold']} dB")
        logger.info(f"   Makeup Gain: +{strategy['makeup_gain']:.1f} dB")
        
        # Build audio filter chain with compression
        audio_filter = (
            f"acompressor="
            f"ratio={strategy['compression_ratio']}:"
            f"threshold={strategy['compression_threshold']}dB:"
            f"knee=3:"
            f"attack=20:"
            f"release=250:"
            f"makeup={strategy['makeup_gain']},"
            f"loudnorm="
            f"i={strategy['target']}:"
            f"lra=7.0:"
            f"tp=-2.0"
        )
    else:
        # Standard loudnorm only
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
        "-c:v", "copy",  # Don't re-encode video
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
            check=True
        )
        logger.info(f"✅ Normalization complete!")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ Normalization failed!")
        logger.error(f"Error: {e.stderr}")
        return False

def test_adaptive_normalization(input_path: str, output_dir: str):
    """Run adaptive normalization test."""
    
    os.makedirs(output_dir, exist_ok=True)
    input_name = Path(input_path).stem
    
    logger.info("=" * 60)
    logger.info("ADAPTIVE NORMALIZATION TEST")
    logger.info("=" * 60)
    logger.info(f"Input: {input_path}")
    logger.info(f"Output: {output_dir}")
    logger.info("")
    
    # Step 1: Measure input loudness
    loudness_data = measure_loudness(input_path)
    logger.info("")
    
    # Step 2: Determine strategy
    strategy = determine_normalization_strategy(loudness_data)
    logger.info("")
    
    # Step 3: Apply adaptive normalization
    output_adaptive = os.path.join(output_dir, f"{input_name}_adaptive.mp4")
    success_adaptive = normalize_with_strategy(input_path, output_adaptive, strategy)
    logger.info("")
    
    # Step 4: Apply standard normalization (for comparison)
    logger.info("🎚️ Applying standard normalization (for comparison)...")
    output_standard = os.path.join(output_dir, f"{input_name}_standard.mp4")
    
    cmd_standard = [
        "ffmpeg",
        "-i", input_path,
        "-af", f"loudnorm=i={TARGET_LOUDNESS}:lra=7.0:tp=-2.0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-y",
        output_standard
    ]
    
    try:
        subprocess.run(cmd_standard, capture_output=True, check=True)
        logger.info("✅ Standard normalization complete!")
        success_standard = True
    except subprocess.CalledProcessError:
        logger.error("❌ Standard normalization failed!")
        success_standard = False
    
    logger.info("")
    
    # Step 5: Copy original
    output_original = os.path.join(output_dir, f"{input_name}_original.mp4")
    subprocess.run(
        ["ffmpeg", "-i", input_path, "-c", "copy", "-y", output_original],
        capture_output=True
    )
    
    # Summary
    logger.info("=" * 60)
    logger.info("TEST RESULTS")
    logger.info("=" * 60)
    logger.info(f"Strategy Applied: {strategy['method'].upper()}")
    logger.info(f"Reason: {strategy['reason']}")
    logger.info(f"Target Loudness: {strategy['target']:.1f} LUFS")
    logger.info(f"Compression: {'YES' if strategy.get('compression') else 'NO'}")
    logger.info("")
    logger.info("=" * 60)
    logger.info("OUTPUT FILES:")
    logger.info("=" * 60)
    logger.info(f"Original:  {output_original}")
    logger.info(f"Standard:  {output_standard}")
    logger.info(f"Adaptive:  {output_adaptive}")
    logger.info("")
    logger.info("🎧 COMPARISON INSTRUCTIONS:")
    logger.info("1. Play original - note the baseline volume")
    logger.info("2. Play standard - should be louder but might still be quiet")
    logger.info("3. Play adaptive - should be noticeably louder and clearer")
    logger.info("")
    logger.info("⚠️  If adaptive is too loud/compressed, disable compression:")
    logger.info("    Set ENABLE_COMPRESSION = False at top of script")

def main():
    if not os.path.exists(INPUT_VIDEO):
        logger.error(f"Input video not found: {INPUT_VIDEO}")
        return
    
    test_adaptive_normalization(INPUT_VIDEO, OUTPUT_DIR)

if __name__ == "__main__":
    main()