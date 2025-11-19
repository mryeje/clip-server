#!/usr/bin/env python3
"""
convert_old_labels.py

Converts old clip ID-based training labels to new timestamp-based format.

USAGE:
    python convert_old_labels.py <old_labels.json> <video_id> [output_dir]

EXAMPLE:
    python convert_old_labels.py training_labels.json RiSf0BBvSok
    python convert_old_labels.py training_labels.json ABC123 training_data/ABC123
"""

import sys
import json
from pathlib import Path
from datetime import datetime


def convert_labels(old_labels_path: str, video_id: str, output_dir: str = None):
    """Convert old format to new format."""
    
    print(f"🔄 Converting labels for: {video_id}")
    print("="*60)
    
    # Load old labels
    old_path = Path(old_labels_path)
    if not old_path.exists():
        print(f"❌ File not found: {old_labels_path}")
        return
    
    with open(old_path, 'r') as f:
        old_data = json.load(f)
    
    old_clips = old_data.get('clips', [])
    print(f"✓ Loaded {len(old_clips)} old labels")
    
    # Convert each label
    new_labels = []
    skipped = 0
    
    for clip in old_clips:
        # Check required fields
        if 'new_start' not in clip or 'new_end' not in clip:
            print(f"  ⚠️  Skipping {clip.get('clip_id', 'unknown')}: missing timestamps")
            skipped += 1
            continue
        
        # Convert to new format
        new_label = {
            "clip_id": clip.get('clip_id', 'unknown'),
            "decision": clip.get('decision', 'adjust'),
            "time_range": [
                float(clip['new_start']),
                float(clip['new_end'])
            ],
            "reason": clip.get('reason', ''),
            "keywords": [],  # Will need to be filled in manually
            "labeled_at": "migrated_" + datetime.now().strftime("%Y%m%d"),
            "audit_file": "migrated_from_old_system"
        }
        
        # Try to extract keywords from reason
        reason_lower = clip.get('reason', '').lower()
        potential_keywords = []
        
        # Common topics to look for
        keyword_patterns = {
            'fuel': ['fuel', 'gas', 'stabilizer', 'tank', 'petrol'],
            'filter': ['filter', 'air filter', 'oil', 'filtration'],
            'oem': ['oem', 'aftermarket', 'original', 'replacement'],
            'battery': ['battery', 'cordless', 'power', 'voltage'],
            'winter': ['winter', 'cold', 'season', 'storage'],
            'maintenance': ['maintenance', 'service', 'check', 'inspect']
        }
        
        for topic, patterns in keyword_patterns.items():
            if any(p in reason_lower for p in patterns):
                potential_keywords.append(topic)
        
        if potential_keywords:
            new_label['keywords'] = potential_keywords[:5]  # Max 5
            print(f"  ✓ {clip['clip_id']}: extracted keywords {potential_keywords}")
        else:
            print(f"  ○ {clip['clip_id']}: no keywords extracted (add manually)")
        
        new_labels.append(new_label)
    
    print(f"\n✅ Converted {len(new_labels)} labels")
    if skipped:
        print(f"⚠️  Skipped {skipped} labels (missing data)")
    
    # Create output structure
    output = {
        "video_id": video_id,
        "format_version": "2.0",
        "description": "Migrated from old clip ID-based format",
        "migrated_at": datetime.now().isoformat(),
        "original_file": str(old_path),
        "total_labels": len(new_labels),
        "labels": new_labels
    }
    
    # Determine output path
    if output_dir:
        out_dir = Path(output_dir)
    else:
        out_dir = Path("training_data") / video_id
    
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "labels.json"
    
    # Save
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=2)
    
    print(f"\n💾 Saved to: {out_file}")
    
    # Summary
    print("\n" + "="*60)
    print("MIGRATION SUMMARY")
    print("="*60)
    print(f"Video ID: {video_id}")
    print(f"Labels converted: {len(new_labels)}")
    print(f"Output location: {out_file}")
    
    # Check keywords
    with_keywords = sum(1 for l in new_labels if l['keywords'])
    without_keywords = len(new_labels) - with_keywords
    
    print(f"\nKeywords:")
    print(f"  Auto-extracted: {with_keywords}")
    print(f"  Need manual: {without_keywords}")
    
    if without_keywords > 0:
        print(f"\n⚠️  {without_keywords} labels need keywords added manually")
        print(f"   Edit {out_file} and add 'keywords' arrays")
    
    print("\nNext steps:")
    print(f"  1. Review {out_file}")
    print(f"  2. Add missing keywords")
    print(f"  3. Run: python train.py score {video_id}")
    print("="*60)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    
    old_labels = sys.argv[1]
    video_id = sys.argv[2]
    output_dir = sys.argv[3] if len(sys.argv) > 3 else None
    
    convert_labels(old_labels, video_id, output_dir)


if __name__ == "__main__":
    main()