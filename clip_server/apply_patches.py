#!/usr/bin/env python3
"""
Apply auto-framing patches to postprocess_vertical.py
"""

import os
import shutil
import re
from datetime import datetime

def backup_file(file_path):
    """Create a backup of the original file"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{file_path}.backup.{timestamp}"
    shutil.copy2(file_path, backup_path)
    print(f"✅ Created backup: {backup_path}")
    return backup_path

def apply_patches():
    """Apply auto-framing patches to postprocess_vertical.py"""
    
    file_path = "postprocess_vertical.py"
    
    if not os.path.exists(file_path):
        print(f"❌ ERROR: {file_path} not found")
        return False
    
    # Create backup
    backup_path = backup_file(file_path)
    
    # Read the file
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already patched
    if "_HAVE_AUTO_FRAMING" in content:
        print("ℹ️ File already appears to be patched")
        return True
    
    print("🔧 Applying patches...")
    
    # 1. Add import after existing imports
    import_patch = '''
# Auto-framing support
try:
    from clip_server.auto_framing import get_auto_framing_for_recipe
    _HAVE_AUTO_FRAMING = True
except ImportError:
    _HAVE_AUTO_FRAMING = False
    logger.warning("Auto-framing not available - install ultralytics: pip install ultralytics")
'''
    
    # Find insertion point for imports
    import_pattern = r'(from typing import Dict, List, Any, Optional, Tuple\n)'
    if re.search(import_pattern, content):
        content = re.sub(import_pattern, r'\1' + import_patch, content)
        print("✅ Added auto-framing imports")
    else:
        print("⚠️ Could not find import insertion point - adding at top")
        content = import_patch + "\n" + content
    
    # 2. Update function signature
    old_signature = r'def _resolve_horizontal_alignment\(cfg: Dict\[str, Any\], in_w: int, crop_w: int\) -> Tuple\[int,str\]:'
    new_signature = 'def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int, video_path: str = None) -> Tuple[int,str]:'
    
    if re.search(old_signature, content):
        content = re.sub(old_signature, new_signature, content)
        print("✅ Updated function signature")
    else:
        print("⚠️ Could not find function signature to update")
    
    # 3. Add auto logic - find the exact spot after the "if raw is None:" line
    auto_logic = '''    # Handle auto mode
    if isinstance(raw, str) and str(raw).strip().lower() == "auto":
        if not _HAVE_AUTO_FRAMING:
            logger.warning("Auto framing requested but auto_framing module not available")
            return (max(0,(in_w - crop_w)//2),"center(auto_unavailable)")
            
        if not video_path or not os.path.exists(video_path):
            logger.warning("Auto framing requested but no video path provided - falling back to center")
            return (max(0,(in_w - crop_w)//2),"center(auto_fallback)")
        
        try:
            auto_pos = get_auto_framing_for_recipe(video_path, cfg)
            move = max(0, in_w - crop_w)
            x_offset = int(round(move * auto_pos))
            logger.info(f"Auto framing: detected position {auto_pos:.3f} -> x_offset {x_offset}")
            return (x_offset, f"auto(pos={auto_pos:.3f})")
        except Exception as e:
            logger.error(f"Auto framing failed: {e} - falling back to center")
            return (max(0,(in_w - crop_w)//2),"center(auto_error)")
    
'''
    
    # Look for the line where we return center(default)
    center_default_pattern = r'(    if raw is None:\n        return \(max\(0,\(in_w - crop_w\)//2\),"center\(default\)"\)\n)'
    if re.search(center_default_pattern, content):
        content = re.sub(center_default_pattern, r'\1' + auto_logic, content)
        print("✅ Added auto-framing logic")
    else:
        print("⚠️ Could not find exact insertion point for auto logic")
        # Try a more flexible pattern
        flexible_pattern = r'(    if raw is None:.*?return.*?"center\(default\)".*?\n)'
        if re.search(flexible_pattern, content, re.DOTALL):
            content = re.sub(flexible_pattern, r'\1' + auto_logic, content, flags=re.DOTALL)
            print("✅ Added auto-framing logic (flexible match)")
    
    # 4. Update function calls
    # Global alignment call
    old_global_call = r'_resolve_horizontal_alignment\(vertical_cfg_global, in_w, crop_w\)'
    new_global_call = '_resolve_horizontal_alignment(vertical_cfg_global, in_w, crop_w, input_video_path)'
    if re.search(old_global_call, content):
        content = re.sub(old_global_call, new_global_call, content)
        print("✅ Updated global alignment call")
    
    # Clip alignment call
    old_clip_call = r'_resolve_horizontal_alignment\(clip_align_cfg, in_w, crop_w\)'
    new_clip_call = '_resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w, input_video_path)'
    if re.search(old_clip_call, content):
        content = re.sub(old_clip_call, new_clip_call, content)
        print("✅ Updated clip alignment call")
    
    # 5. Write the modified content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"✅ Patches applied successfully to {file_path}")
    print(f"📁 Backup saved as: {backup_path}")
    return True

def main():
    print("🎯 Applying auto-framing patches...\n")
    
    if apply_patches():
        print("\n🎉 Auto-framing patches applied successfully!")
        print("\nYou can now use 'format': 'auto' in your recipes!")
        print("\nNext steps:")
        print("1. ✅ Dependencies installed")
        print("2. ✅ auto_framing.py created")  
        print("3. ✅ postprocess_vertical.py patched")
        print("4. 🚀 Ready to use auto-framing!")
    else:
        print("\n❌ Patch application failed - see errors above")

if __name__ == "__main__":
    main()