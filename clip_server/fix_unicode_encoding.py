#!/usr/bin/env python3
"""
Fix the exact encoding issues found in your app.py
"""

import sys
from pathlib import Path

# Exact patterns found in your file (using raw byte representations)
EXACT_FIXES = {
    # Checkmark (appears in comments like "# ✅ Combined import")
    'Ã¢Å"…': '✅',  # bytes: b'\xc3\x83\xc2\xa2\xc3\x85\xe2\x80\x9c\xe2\x80\xa6'
    
    # Pushpin emoji (appears in logger.info)
    'ðŸ"\x8d': '📍',  # bytes: b'\xc3\xb0\xc5\xb8\xe2\x80\x9d\xc2\x8d'
    
    # Arrow (appears in comments like "# → Use buffer start")
    'Ã¢" ': '→ ',  # Arrow with space after
    'Ã¢"': '→',    # Arrow without space
    
    # Microphone emoji
    'Ã°Å¸Å½â„¢\x8f': '🎙️',
    
    # Just the trailing part (if it appears alone)
    'â„¢\x8f': '',  # Remove this artifact
}

def fix_file(filepath, dry_run=False):
    """Fix the file with exact patterns."""
    
    # Read file
    with open(filepath, 'rb') as f:
        raw = f.read()
    
    try:
        content = raw.decode('utf-8')
    except:
        content = raw.decode('latin-1')
    
    original = content
    fixes_applied = {}
    
    # Apply fixes
    for garbled, correct in EXACT_FIXES.items():
        if garbled in content:
            count = content.count(garbled)
            content = content.replace(garbled, correct)
            fixes_applied[garbled] = (correct, count)
    
    if not fixes_applied:
        print("✓ No issues found")
        return True
    
    # Show what was fixed
    print("Fixed patterns:")
    total = 0
    for garbled, (correct, count) in fixes_applied.items():
        total += count
        garbled_display = repr(garbled)[:50]
        correct_display = correct if correct else "(removed)"
        print(f"  {garbled_display} -> {correct_display} ({count}x)")
    
    print(f"\nTotal fixes: {total}")
    
    if dry_run:
        print("\n[DRY RUN] No changes made. Run without --dry-run to apply.")
        return True
    
    # Backup
    backup = str(filepath) + '.backup'
    with open(backup, 'w', encoding='utf-8') as f:
        f.write(original)
    print(f"Backup: {backup}")
    
    # Write fixed
    with open(filepath, 'w', encoding='utf-8', newline='') as f:
        f.write(content)
    print("✓ File fixed!")
    
    return True

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python fix_exact.py app.py [--dry-run]")
        sys.exit(1)
    
    filepath = Path(sys.argv[1])
    dry_run = '--dry-run' in sys.argv
    
    if not filepath.exists():
        print(f"Error: {filepath} not found")
        sys.exit(1)
    
    print("=" * 60)
    print("Exact Pattern Unicode Fixer")
    print("=" * 60)
    
    success = fix_file(filepath, dry_run=dry_run)
    
    print("=" * 60)
    sys.exit(0 if success else 1)