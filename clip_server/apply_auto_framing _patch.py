#!/usr/bin/env python3
"""
Auto-framing integration patch for clip_server
Adds YOLOv8-based auto framing to the existing video processing pipeline
"""

import os
import shutil
import logging

logger = logging.getLogger("clip_server.auto_framing_patch")

def backup_file(file_path: str) -> str:
    """Create a backup of the original file"""
    backup_path = f"{file_path}.backup.auto_framing"
    if not os.path.exists(backup_path):
        shutil.copy2(file_path, backup_path)
        logger.info(f"Created backup: {backup_path}")
    return backup_path

def apply_postprocess_vertical_patch():
    """Apply the auto-framing patch to postprocess_vertical.py"""
    
    file_path = "postprocess_vertical.py"
    if not os.path.exists(file_path):
        logger.error(f"File not found: {file_path}")
        return False
    
    # Create backup
    backup_file(file_path)
    
    # Read current content
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already patched
    if "auto_framing" in content:
        logger.info("Auto-framing patch already applied")
        return True
    
    # Apply patches
    
    # 1. Add import near the top
    import_patch = """
# Auto-framing support
try:
    from clip_server.auto_framing import get_auto_framing_for_recipe
    _HAVE_AUTO_FRAMING = True
except ImportError:
    _HAVE_AUTO_FRAMING = False
    logger.warning("Auto-framing not available - install ultralytics: pip install ultralytics")
"""
    
    # Insert after existing imports
    import_pos = content.find("from typing import Dict, List, Any, Optional, Tuple")
    if import_pos != -1:
        next_line = content.find("\n", import_pos) + 1
        content = content[:next_line] + import_patch + "\n" + content[next_line:]
    
    # 2. Replace the _resolve_horizontal_alignment function
    old_function_start = content.find("def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int)")
    if old_function_start != -1:
        # Find the end of the function (next def or class)
        old_function_end = content.find("\ndef ", old_function_start + 1)
        if old_function_end == -1:
            old_function_end = content.find("\nclass ", old_function_start + 1)
        if old_function_end == -1:
            old_function_end = len(content)
        
        new_function = '''def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int, 
                                video_path: str = None) -> Tuple[int,str]:
    """
    Resolve horizontal alignment with auto-framing support
    
    Args:
        cfg: Configuration dict containing format/frame_x/crop_align  
        in_w: Input video width
        crop_w: Crop width
        video_path: Path to video file (needed for auto mode)
    
    Returns:
        Tuple of (x_offset, description)
    """
    raw = (cfg.get("format") or cfg.get("frame_x") or cfg.get("crop_align"))
    if raw is None:
        return (max(0,(in_w - crop_w)//2),"center(default)")
        
    # Handle auto mode
    if isinstance(raw, str) and str(raw).strip().lower() == "auto":
        if not _HAVE_AUTO_FRAMING:
            logger.warning("Auto framing requested but auto_framing module not available - install ultralytics")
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
    
    # Existing logic for other modes
    if isinstance(raw,(int,float)):
        val=float(raw)
        if 0<=val<=1:
            move=max(0,in_w - crop_w)
            return (int(round(move*val)), f"fraction:{val}")
        x=int(round(val))
        return (max(0,min(x,in_w - crop_w)), f"pixels:{x}")
    s=str(raw).strip().lower()
    if s in ("left","l"): return (0,"left")
    if s in ("right","r"): return (max(0,in_w - crop_w),"right")  
    if s in ("center","c","mid","middle",""): return (max(0,(in_w - crop_w)//2),"center")
    if s.endswith("%"):
        try:
            pct=float(s[:-1]); frac=max(0,min(pct/100.0,1))
            move=max(0,in_w - crop_w)
            return (int(round(move*frac)), f"percent:{pct}")
        except Exception:
            return (max(0,(in_w - crop_w)//2), f"center(fallback:{s})")
    try:
        val=float(s)
        if 0<=val<=1:
            move=max(0,in_w - crop_w)
            return (int(round(move*val)), f"fraction:{val}")
        x=int(round(val))
        return (max(0,min(x,in_w - crop_w)), f"pixels:{x}")
    except Exception:
        return (max(0,(in_w - crop_w)//2), f"center(fallback:{raw})")

'''
        content = content[:old_function_start] + new_function + content[old_function_end:]
    
    # 3. Update the function calls to pass video_path
    
    # Update global alignment call
    old_global_call = "_resolve_horizontal_alignment(vertical_cfg_global, in_w, crop_w)"
    new_global_call = "_resolve_horizontal_alignment(vertical_cfg_global, in_w, crop_w, input_video_path)"
    content = content.replace(old_global_call, new_global_call)
    
    # Update clip-specific alignment call  
    old_clip_call = "_resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w)"
    new_clip_call = "_resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w, input_video_path)"
    content = content.replace(old_clip_call, new_clip_call)
    
    # Write the patched content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    logger.info("Successfully applied auto-framing patch to postprocess_vertical.py")
    return True

def apply_app_patch():
    """Add auto-framing support to app.py recipe validation"""
    
    file_path = "app.py" 
    if not os.path.exists(file_path):
        logger.error(f"File not found: {file_path}")
        return False
    
    backup_file(file_path)
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if "auto_framing" in content:
        logger.info("App.py auto-framing patch already applied")
        return True
    
    # Add validation info to process endpoints
    validation_info = '''
    # Auto-framing format options: left, center, right, auto
    # When using 'auto', YOLOv8 will analyze the video to determine optimal horizontal positioning
    # Requires: pip install ultralytics
'''
    
    # Find a good place to insert this (after imports)
    insert_pos = content.find('app = FastAPI(title="Clip-server")')
    if insert_pos != -1:
        content = content[:insert_pos] + validation_info + "\n" + content[insert_pos:]
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    logger.info("Applied auto-framing documentation to app.py")
    return True

def install_dependencies():
    """Install required dependencies for auto-framing"""
    import subprocess
    import sys
    
    try:
        # Install ultralytics (includes YOLOv8)
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'ultralytics'])
        logger.info("Installed ultralytics package")
        
        # Optional: install mediapipe for hand detection
        try:
            subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'mediapipe'])
            logger.info("Installed mediapipe package (optional, for enhanced hand detection)")
        except Exception as e:
            logger.warning(f"Could not install mediapipe (optional): {e}")
        
        return True
    except Exception as e:
        logger.error(f"Failed to install dependencies: {e}")
        return False

def main():
    """Apply all auto-framing patches"""
    logger.info("Applying auto-framing patches...")
    
    success = True
    
    # Install dependencies
    if not install_dependencies():
        logger.error("Failed to install dependencies")
        success = False
    
    # Apply patches
    if not apply_postprocess_vertical_patch():
        logger.error("Failed to patch postprocess_vertical.py")
        success = False
    
    if not apply_app_patch():
        logger.error("Failed to patch app.py")
        success = False
    
    if success:
        logger.info("✅ Auto-framing patches applied successfully!")
        logger.info("You can now use 'format': 'auto' in your recipes")
        logger.info("Example recipe snippet:")
        print("""
{
  "vertical": {
    "format": "auto",
    "auto_framing": {
      "track_hands": true,
      "confidence_threshold": 0.3,
      "sample_interval": 30
    }
  }
}
        """)
    else:
        logger.error("❌ Some patches failed - check logs above")
    
    return success

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()