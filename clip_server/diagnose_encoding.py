#!/usr/bin/env python3
"""
Diagnose exact encoding issues in a file.
"""

import sys
import re
from pathlib import Path

def diagnose_file(filepath):
    """Find all garbled patterns in the file."""
    
    with open(filepath, 'rb') as f:
        raw_bytes = f.read()
    
    # Try UTF-8 decode
    try:
        content = raw_bytes.decode('utf-8')
    except:
        content = raw_bytes.decode('latin-1')
    
    print("Searching for garbled patterns...\n")
    
    # Pattern 1: Find all text with Ã character (common in double-encoding)
    pattern1 = re.findall(r'Ã[^\s]{1,10}', content)
    if pattern1:
        unique = list(set(pattern1))
        print(f"Found {len(unique)} unique patterns starting with Ã:")
        for p in unique[:20]:  # Show first 20
            print(f"  {repr(p)}")
    
    # Pattern 2: Find ð patterns (emoji encoding)
    pattern2 = re.findall(r'ð[^\s]{1,5}', content)
    if pattern2:
        unique = list(set(pattern2))
        print(f"\nFound {len(unique)} unique patterns starting with ð:")
        for p in unique[:20]:
            print(f"  {repr(p)}")
    
    # Pattern 3: Find â patterns (arrow/symbol encoding)
    pattern3 = re.findall(r'â[^\s]{1,5}', content)
    if pattern3:
        unique = list(set(pattern3))
        print(f"\nFound {len(unique)} unique patterns starting with â:")
        for p in unique[:10]:
            print(f"  {repr(p)}")
    
    # Show lines with these patterns
    print("\n" + "="*60)
    print("Sample lines with garbled text:")
    print("="*60)
    
    lines = content.split('\n')
    count = 0
    for i, line in enumerate(lines, 1):
        if any(char in line for char in ['Ã', 'ð', 'â']) and count < 10:
            # Extract just the garbled part
            match = re.search(r'[Ãðâ][^\s]{1,15}', line)
            if match:
                garbled = match.group()
                context = line[max(0, match.start()-20):match.end()+20]
                print(f"Line {i}: ...{context}...")
                print(f"  Garbled: {repr(garbled)}")
                print(f"  Bytes: {garbled.encode('utf-8')}")
                print()
                count += 1

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python diagnose_encoding.py app.py")
        sys.exit(1)
    
    filepath = Path(sys.argv[1])
    if not filepath.exists():
        print(f"Error: {filepath} not found")
        sys.exit(1)
    
    diagnose_file(filepath)