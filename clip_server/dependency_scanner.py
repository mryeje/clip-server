import os
import sys
from typing import List

# List of files you want to check for dependency usage
# NOTE: This list uses the exact filenames you uploaded.
FILES_TO_CHECK: List[str] = [
    "app.py",
    "auto_framing.py",
    "overlay_karaoke.py",
    "overlay_runner.py",
    "postprocess_vertical.py",
    "jump_cut_auto_framing.py"
]

def scan_files_for_dependency(filenames: List[str], dependency_name: str):
    """
    Scans the given list of Python files for any mention of the dependency name.
    """
    print(f"--- Scanning files for dependency: '{dependency_name}' ---")
    
    found_count = 0
    
    for filename in filenames:
        if not os.path.exists(filename):
            print(f"[{filename}]: FILE NOT FOUND. (Is the script running in the correct directory?)")
            continue
            
        with open(filename, 'r', encoding='utf-8') as f:
            content = f.readlines()
            
        mentions = []
        for line_num, line in enumerate(content, 1):
            if dependency_name.lower() in line.lower():
                mentions.append((line_num, line.strip()))
        
        if mentions:
            found_count += 1
            print(f"\n✅ FOUND in [{filename}]:")
            for line_num, line_content in mentions:
                print(f"  Line {line_num}: {line_content}")
        else:
            print(f"❌ NOT FOUND in [{filename}]")

    print("\n--- Scan Complete ---")
    if found_count > 0:
        print(f"RESULT: '{dependency_name}' was found in {found_count} file(s). It is likely a required dependency.")
    else:
        print(f"RESULT: '{dependency_name}' was NOT found in any scanned file. It is likely a vestigial or unused package.")


if __name__ == "__main__":
    # You can change the dependency name here if needed, but 'mediapipe' is correct.
    dependency = "mediapipe" 
    
    # Run the scanner
    scan_files_for_dependency(FILES_TO_CHECK, dependency)

    print("\n\n--- NEXT STEPS ---")
    print("1. If 'mediapipe' IS found: You have a hard dependency conflict. You must try to find compatible versions of all three: mediapipe, opencv-python, and whisperx.")
    print("2. If 'mediapipe' is NOT found: It is safe to uninstall it, as it's just breaking your NumPy dependency chain.")
    print("   To fix your environment, run the following commands:")
    print("   pip uninstall mediapipe")
    print("   pip install numpy==2.2.6")
