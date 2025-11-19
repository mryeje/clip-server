#!/usr/bin/env python3
"""
test_boundary_detection.py

Quick test script to validate boundary detection on your existing karaoke JSON files.
"""

import os
import json
import sys
from pathlib import Path
from boundary_detection import BoundaryDetector, Boundary


def test_on_karaoke_json(karaoke_path: str, video_path: str = None):
    """Test boundary detection on a karaoke JSON file."""
    
    print(f"\n{'='*70}")
    print(f"TESTING BOUNDARY DETECTION")
    print(f"{'='*70}\n")
    
    print(f"Karaoke JSON: {karaoke_path}")
    if video_path:
        print(f"Video file:   {video_path}")
    else:
        print(f"Video file:   (not provided - speaker/scene detection disabled)")
    
    # Check files exist
    if not os.path.exists(karaoke_path):
        print(f"\n❌ ERROR: Karaoke JSON not found: {karaoke_path}")
        return
    
    if video_path and not os.path.exists(video_path):
        print(f"\n⚠️  WARNING: Video file not found: {video_path}")
        video_path = None
    
    # Initialize detector
    print(f"\n{'─'*70}")
    print("INITIALIZING DETECTORS")
    print(f"{'─'*70}\n")
    
    use_speaker = bool(video_path and os.getenv("HF_TOKEN"))
    use_scene = bool(video_path)
    
    print(f"✓ Prosody detector: enabled")
    print(f"{'✓' if use_speaker else '✗'} Speaker detector: {'enabled' if use_speaker else 'disabled (no HF_TOKEN or video)'}")
    print(f"{'✓' if use_scene else '✗'} Scene detector:   {'enabled' if use_scene else 'disabled (no video)'}")
    
    detector = BoundaryDetector(
        use_prosody=True,
        use_speaker=use_speaker,
        use_scene=use_scene
    )
    
    # Detect boundaries
    print(f"\n{'─'*70}")
    print("DETECTING BOUNDARIES")
    print(f"{'─'*70}\n")
    
    try:
        boundaries = detector.process_karaoke_json(
            karaoke_json_path=karaoke_path,
            video_path=video_path
        )
        
        if not boundaries:
            print("⚠️  No boundaries detected!")
            return
        
        # Analyze results
        high_conf = [b for b in boundaries if b.confidence >= 0.8]
        med_conf = [b for b in boundaries if 0.6 <= b.confidence < 0.8]
        low_conf = [b for b in boundaries if b.confidence < 0.6]
        
        print(f"\n{'='*70}")
        print("RESULTS")
        print(f"{'='*70}\n")
        
        print(f"Total boundaries: {len(boundaries)}")
        print(f"  High confidence (≥0.8):   {len(high_conf)}")
        print(f"  Medium confidence (0.6-0.8): {len(med_conf)}")
        print(f"  Low confidence (<0.6):     {len(low_conf)}")
        
        # Show sample boundaries
        print(f"\n{'─'*70}")
        print("SAMPLE HIGH-CONFIDENCE BOUNDARIES (first 10)")
        print(f"{'─'*70}\n")
        
        print(f"{'Timestamp':<12} {'Confidence':<12} {'Signals'}")
        print(f"{'─'*12} {'─'*12} {'─'*30}")
        
        for b in high_conf[:10]:
            signals = ", ".join(b.signals)
            print(f"{b.timestamp:8.3f}s    {b.confidence:4.2f}         {signals}")
        
        if len(high_conf) > 10:
            print(f"... and {len(high_conf) - 10} more")
        
        # Show distribution over time
        print(f"\n{'─'*70}")
        print("DISTRIBUTION OVER TIME")
        print(f"{'─'*70}\n")
        
        # Get video duration from last boundary
        if boundaries:
            duration = boundaries[-1].timestamp
            
            # Divide into 10-second bins
            bins = {}
            for b in boundaries:
                if b.confidence >= 0.7:
                    bin_idx = int(b.timestamp // 10) * 10
                    bins[bin_idx] = bins.get(bin_idx, 0) + 1
            
            for start in sorted(bins.keys())[:15]:  # Show first 15 bins
                end = start + 10
                count = bins[start]
                bar = '█' * count
                print(f"{start:3d}s - {end:3d}s: {bar} ({count})")
        
        # Suggest clips
        print(f"\n{'─'*70}")
        print("SUGGESTED CLIP BOUNDARIES (confidence ≥ 0.8)")
        print(f"{'─'*70}\n")
        
        # Find pairs of boundaries that create 25-60s clips
        suggested_clips = []
        for i, start_b in enumerate(high_conf):
            for end_b in high_conf[i+1:]:
                duration = end_b.timestamp - start_b.timestamp
                if 25 <= duration <= 60:
                    suggested_clips.append({
                        'start': start_b.timestamp,
                        'end': end_b.timestamp,
                        'duration': duration
                    })
                    if len(suggested_clips) >= 5:
                        break
            if len(suggested_clips) >= 5:
                break
        
        if suggested_clips:
            for i, clip in enumerate(suggested_clips, 1):
                print(f"Clip {i}: {clip['start']:7.3f}s → {clip['end']:7.3f}s  "
                      f"(duration: {clip['duration']:.1f}s)")
        else:
            print("No 25-60s clips found. Try lowering confidence threshold.")
        
        # Output JSON for integration testing
        output_file = karaoke_path.replace('.json', '_boundaries.json')
        
        boundaries_data = [
            {
                "timestamp": b.timestamp,
                "confidence": b.confidence,
                "signals": b.signals
            }
            for b in boundaries
        ]
        
        with open(output_file, 'w') as f:
            json.dump({
                "karaoke_json": karaoke_path,
                "video_path": video_path,
                "boundaries": boundaries_data,
                "summary": {
                    "total": len(boundaries),
                    "high_confidence": len(high_conf),
                    "medium_confidence": len(med_conf),
                    "low_confidence": len(low_conf)
                }
            }, f, indent=2)
        
        print(f"\n{'─'*70}")
        print(f"✓ Boundary data written to: {output_file}")
        print(f"{'─'*70}\n")
        
    except Exception as e:
        print(f"\n❌ ERROR during detection: {e}")
        import traceback
        traceback.print_exc()


def find_test_files(base_dir: str = "."):
    """Find karaoke.json and video files for testing."""
    
    karaoke_files = []
    
    # Search for karaoke.json files
    for root, dirs, files in os.walk(base_dir):
        for file in files:
            if file == "karaoke.json":
                karaoke_files.append(os.path.join(root, file))
    
    return karaoke_files


def main():
    """Main test runner."""
    
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python test_boundary_detection.py <karaoke.json> [video.mp4]")
        print("  python test_boundary_detection.py --search [directory]")
        print("\nExamples:")
        print("  python test_boundary_detection.py /path/to/karaoke.json")
        print("  python test_boundary_detection.py /path/to/karaoke.json /path/to/video.mp4")
        print("  python test_boundary_detection.py --search ./clips/processed")
        
        # Try to find files automatically
        print("\nSearching for karaoke.json files in current directory...")
        found = find_test_files(".")
        
        if found:
            print(f"Found {len(found)} file(s):")
            for f in found[:5]:
                print(f"  {f}")
            
            if len(found) > 5:
                print(f"  ... and {len(found) - 5} more")
            
            print(f"\nRun: python test_boundary_detection.py {found[0]}")
        
        sys.exit(1)
    
    # Search mode
    if sys.argv[1] == "--search":
        search_dir = sys.argv[2] if len(sys.argv) > 2 else "."
        
        print(f"Searching for karaoke.json files in: {search_dir}")
        found = find_test_files(search_dir)
        
        if not found:
            print("No karaoke.json files found!")
            sys.exit(1)
        
        print(f"\nFound {len(found)} file(s):")
        for f in found:
            print(f"  {f}")
        
        # Test first one
        if found:
            print(f"\nTesting first file: {found[0]}")
            
            # Try to find corresponding video
            video_dir = os.path.dirname(found[0])
            video_files = list(Path(video_dir).glob("*.mp4"))
            video_path = str(video_files[0]) if video_files else None
            
            test_on_karaoke_json(found[0], video_path)
    
    else:
        # Single file mode
        karaoke_path = sys.argv[1]
        video_path = sys.argv[2] if len(sys.argv) > 2 else None
        
        test_on_karaoke_json(karaoke_path, video_path)


if __name__ == "__main__":
    main()