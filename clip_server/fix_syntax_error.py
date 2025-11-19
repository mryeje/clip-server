#!/usr/bin/env python3
"""
Fix the syntax error in postprocess_vertical.py
"""

import re

def fix_syntax_error():
    """Fix the malformed try/except block"""
    
    file_path = "postprocess_vertical.py"
    
    # Read the file
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # Find and fix the problem around line 184
    for i, line in enumerate(lines):
        line_num = i + 1
        
        # Look for orphaned except statements
        if line.strip().startswith('except Exception as e:') and line_num > 180 and line_num < 190:
            # Look backwards for the corresponding try
            try_found = False
            for j in range(i-1, max(0, i-20), -1):
                if 'try:' in lines[j]:
                    try_found = True
                    break
            
            if not try_found:
                print(f"Found orphaned except at line {line_num}: {line.strip()}")
                # Comment out the orphaned except block
                lines[i] = f"# COMMENTED OUT - WAS ORPHANED: {line}"
                # Also comment out the next few lines if they're part of the except block
                for k in range(i+1, min(len(lines), i+5)):
                    if lines[k].startswith('    ') and not lines[k].strip().startswith('#'):
                        lines[k] = f"# COMMENTED OUT: {lines[k]}"
                    else:
                        break
    
    # Also fix the escape sequence warning
    content = ''.join(lines)
    content = content.replace('- Retains legacy \\k karaoke', '- Retains legacy \\\\k karaoke')
    
    # Write the fixed content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("✅ Fixed syntax errors in postprocess_vertical.py")

if __name__ == "__main__":
    fix_syntax_error()