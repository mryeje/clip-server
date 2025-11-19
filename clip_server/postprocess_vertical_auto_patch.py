#!/usr/bin/env python3
"""
Patch for postprocess_vertical.py to add auto-framing support
This patches the _resolve_horizontal_alignment function to handle 'auto' mode
"""

def patch_postprocess_vertical():
    """Apply auto-framing patch to postprocess_vertical.py"""
    
    # This is the new _resolve_horizontal_alignment function with auto support
    new_resolve_function = '''
def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int, 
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
        if not video_path or not os.path.exists(video_path):
            logger.warning("Auto framing requested but no video path provided - falling back to center")
            return (max(0,(in_w - crop_w)//2),"center(auto_fallback)")
        
        try:
            from clip_server.auto_framing import get_auto_framing_for_recipe
            auto_pos = get_auto_framing_for_recipe(video_path, cfg)
            move = max(0, in_w - crop_w)
            x_offset = int(round(move * auto_pos))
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
    
    return new_resolve_function

# Patch the process_vertical_clips function calls
def patch_process_vertical_clips():
    """Patch the main processing function to pass video path to alignment resolver"""
    
    new_process_section = '''
        # Update the alignment resolution call to include video path
        if clip_align_cfg:
            x_clip, align_clip = _resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w, input_video_path)
        else:
            x_clip, align_clip = _resolve_horizontal_alignment(vertical_cfg_global, in_w, crop_w, input_video_path)
'''
    
    return new_process_section