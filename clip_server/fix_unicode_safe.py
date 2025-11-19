#!/usr/bin/env python3
"""
Safe Unicode fixer - patterns built programmatically to avoid corruption.
"""

import sys
from pathlib import Path

def fix_file(filepath, dry_run=False):
    """Fix file by building patterns from hex."""
    
    # Read file as bytes
    with open(filepath, 'rb') as f:
        data = f.read()
    
    original = data
    fixes = 0
    
    # Pattern 1: Checkmark (✅)
    # From diagnosis: b'\xc3\x83\xc2\xa2\xc3\x85\xe2\x80\x9c\xe2\x80\xa6'
    bad1 = bytes([0xc3, 0x83, 0xc2, 0xa2, 0xc3, 0x85, 0xe2, 0x80, 0x9c, 0xe2, 0x80, 0xa6])
    good1 = '\u2705'.encode('utf-8')  # ✅
    count1 = data.count(bad1)
    if count1 > 0:
        data = data.replace(bad1, good1)
        print(f"  Fixed {count1}x checkmarks")
        fixes += count1
    
    # Pattern 2: Pushpin (📍)
    # From diagnosis: b'\xc3\xb0\xc5\xb8\xe2\x80\x9d\xc2\x8d'
    bad2 = bytes([0xc3, 0xb0, 0xc5, 0xb8, 0xe2, 0x80, 0x9d, 0xc2, 0x8d])
    good2 = '\U0001f4cd'.encode('utf-8')  # 📍
    count2 = data.count(bad2)
    if count2 > 0:
        data = data.replace(bad2, good2)
        print(f"  Fixed {count2}x pushpins")
        fixes += count2
    
    # Pattern 3: Arrow (→)
    # From diagnosis: b'\xc3\x83\xc2\xa2\xe2\x80\x9d'
    bad3 = bytes([0xc3, 0x83, 0xc2, 0xa2, 0xe2, 0x80, 0x9d])
    good3 = '\u2192'.encode('utf-8')  # →
    count3 = data.count(bad3)
    if count3 > 0:
        data = data.replace(bad3, good3)
        print(f"  Fixed {count3}x arrows")
        fixes += count3
    
    # Pattern 4: Microphone emoji
    # This one appears as: Ã°Å¸Å½â„¢\x8f
    bad4 = bytes([0xc3, 0xb0, 0xc5, 0xb8, 0xc5, 0xbd, 0xc3, 0xa2, 0xe2, 0x82, 0xac, 0xe2, 0x84, 0xa2, 0x8f])
    good4 = '\U0001f399\ufe0f'.encode('utf-8')  # 🎙️
    count4 = data.count(bad4)
    if count4 > 0:
        data = data.replace(bad4, good4)
        print(f"  Fixed {count4}x microphones")
        fixes += count4
    
    if fixes == 0:
        print("✓ No issues found")
        return True
    
    print(f"\nTotal: {fixes} fixes")
    
    if dry_run:
        print("\n[DRY RUN] Run without --dry-run to apply")
        return True
    
    # Backup
    backup = str(filepath) + '.backup'
    with open(backup, 'wb') as f:
        f.write(original)
    print(f"Backup: {backup}")
    
    # Write fixed
    with open(filepath, 'wb') as f:
        f.write(data)
    print("✓ File saved!")
    
    return True

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python fix_unicode_safe.py app.py [--dry-run]")
        sys.exit(1)
    
    filepath = Path(sys.argv[1])
    dry_run = '--dry-run' in sys.argv
    
    if not filepath.exists():
        print("Error: File not found")
        sys.exit(1)
    
    print("=" * 60)
    print("Safe Byte-Level Unicode Fixer")
    print("=" * 60)
    
    fix_file(filepath, dry_run=dry_run)
    
    print("=" * 60)