"""
test_volume_normalization.py

Test ffmpeg-normalize with different normalization methods.
Creates 3 versions of a clip so you can compare audio quality.
"""

import os
import subprocess
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# ========== CONFIGURATION ==========
INPUT_VIDEO = r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\clips\processed\3ac82613\clip01_vertical.mp4"
OUTPUT_DIR = r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\test_normalization"
# ===================================

def run_command(cmd: list, description: str):
    """Run command and log output."""
    logger.info(f"Running: {description}")
    logger.info(f"Command: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(
            cmd,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        logger.info(f"✅ {description} complete!")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"❌ {description} failed!")
        logger.error(f"Error: {e.stderr}")
        return False

def test_normalization_methods(input_path: str, output_dir: str):
    """Test different normalization methods and create comparison videos."""
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    input_name = Path(input_path).stem
    
    # Test 1: EBU R128 (Broadcast Standard - RECOMMENDED)
    # Target: -16 LUFS (YouTube/streaming standard)
    output_ebu = os.path.join(output_dir, f"{input_name}_normalized_ebu.mp4")
    cmd_ebu = [
        "ffmpeg-normalize",
        input_path,
        "-o", output_ebu,
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",  # 48kHz sample rate (broadcast standard)
        "--normalization-type", "ebu",
        "--target-level", "-16",  # -16 LUFS (YouTube/Instagram/TikTok standard)
        "--loudness-range-target", "7.0",  # Natural dynamic range
        "--true-peak", "-2.0",  # Prevent clipping
        "-vn",  # Don't re-encode video
        "-f"  # Force overwrite
    ]
    
    # Test 2: RMS Normalization (Simpler, faster)
    # Good for consistent-volume content
    output_rms = os.path.join(output_dir, f"{input_name}_normalized_rms.mp4")
    cmd_rms = [
        "ffmpeg-normalize",
        input_path,
        "-o", output_rms,
        "-c:a", "aac",
        "-b:a", "192k",
        "--normalization-type", "rms",
        "--target-level", "-20",  # -20 dB RMS
        "-f"
    ]
    
    # Test 3: Peak Normalization (Maximum loudness without clipping)
    # Use sparingly - can make quiet content too loud
    output_peak = os.path.join(output_dir, f"{input_name}_normalized_peak.mp4")
    cmd_peak = [
        "ffmpeg-normalize",
        input_path,
        "-o", output_peak,
        "-c:a", "aac",
        "-b:a", "192k",
        "--normalization-type", "peak",
        "--target-level", "-3.0",  # -3 dB below peak
        "-f"
    ]
    
    # Test 4: Original (for comparison)
    output_original = os.path.join(output_dir, f"{input_name}_original.mp4")
    cmd_original = [
        "ffmpeg",
        "-i", input_path,
        "-c", "copy",
        "-y",
        output_original
    ]
    
    logger.info("=" * 60)
    logger.info("VOLUME NORMALIZATION TEST")
    logger.info("=" * 60)
    logger.info(f"Input: {input_path}")
    logger.info(f"Output directory: {output_dir}")
    logger.info("")
    
    # Run tests
    results = {}
    
    logger.info("TEST 1: EBU R128 (Broadcast Standard - RECOMMENDED)")
    logger.info("Target: -16 LUFS (YouTube/TikTok/Instagram standard)")
    results['ebu'] = run_command(cmd_ebu, "EBU R128 normalization")
    logger.info("")
    
    logger.info("TEST 2: RMS Normalization (Simpler method)")
    logger.info("Target: -20 dB RMS")
    results['rms'] = run_command(cmd_rms, "RMS normalization")
    logger.info("")
    
    logger.info("TEST 3: Peak Normalization (Maximum loudness)")
    logger.info("Target: -3 dB below peak")
    results['peak'] = run_command(cmd_peak, "Peak normalization")
    logger.info("")
    
    logger.info("TEST 4: Copying original for comparison")
    results['original'] = run_command(cmd_original, "Original copy")
    logger.info("")
    
    # Print summary
    logger.info("=" * 60)
    logger.info("TEST SUMMARY")
    logger.info("=" * 60)
    
    for method, success in results.items():
        status = "✅ SUCCESS" if success else "❌ FAILED"
        logger.info(f"{method.upper()}: {status}")
    
    logger.info("")
    logger.info("=" * 60)
    logger.info("OUTPUT FILES:")
    logger.info("=" * 60)
    
    if results.get('original'):
        logger.info(f"Original (baseline):  {output_original}")
    if results.get('ebu'):
        logger.info(f"EBU R128 (recommended): {output_ebu}")
    if results.get('rms'):
        logger.info(f"RMS (simple):         {output_rms}")
    if results.get('peak'):
        logger.info(f"Peak (loud):          {output_peak}")
    
    logger.info("")
    logger.info("=" * 60)
    logger.info("RECOMMENDATIONS:")
    logger.info("=" * 60)
    logger.info("1. EBU R128: Best for YouTube/social media (consistent loudness)")
    logger.info("2. RMS: Good for interviews/podcasts (balanced)")
    logger.info("3. Peak: Use only if audio is extremely quiet")
    logger.info("")
    logger.info("📺 Watch all 4 videos side-by-side to compare audio levels!")
    logger.info("🎧 Use headphones for best comparison")

def main():
    """Run normalization tests."""
    
    # Check if input exists
    if not os.path.exists(INPUT_VIDEO):
        logger.error(f"Input video not found: {INPUT_VIDEO}")
        logger.error("Update INPUT_VIDEO path at the top of this script")
        return
    
    # Check if ffmpeg-normalize is installed
    try:
        result = subprocess.run(
            ["ffmpeg-normalize", "--version"],
            capture_output=True,
            text=True
        )
        logger.info(f"ffmpeg-normalize version: {result.stdout.strip()}")
    except FileNotFoundError:
        logger.error("ffmpeg-normalize not found!")
        logger.error("Install with: pip install ffmpeg-normalize")
        return
    
    # Run tests
    test_normalization_methods(INPUT_VIDEO, OUTPUT_DIR)

if __name__ == "__main__":
    main()