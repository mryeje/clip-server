# Apply auto-framing patches to postprocess_vertical.py

$file = "postprocess_vertical.py"

if (-not (Test-Path $file)) {
    Write-Output "ERROR: $file not found"
    exit 1
}

# Create backup
$backup = "$file.backup.$(Get-Date -Format 'yyyyMMdd_HHmmss')"
Copy-Item $file $backup
Write-Output "Created backup: $backup"

# Read the file
$content = Get-Content $file -Raw

# Check if already patched
if ($content.Contains("_HAVE_AUTO_FRAMING")) {
    Write-Output "File already appears to be patched"
    exit 0
}

# Add import after existing imports
$importPatch = @"

# Auto-framing support
try:
    from clip_server.auto_framing import get_auto_framing_for_recipe
    _HAVE_AUTO_FRAMING = True
except ImportError:
    _HAVE_AUTO_FRAMING = False
    logger.warning("Auto-framing not available - install ultralytics: pip install ultralytics")
"@

# Find insertion point (after imports)
$insertAfter = "from typing import Dict, List, Any, Optional, Tuple"
$content = $content -replace "($insertAfter)", "`$1$importPatch"

# Replace function signature
$oldSignature = "def _resolve_horizontal_alignment\(cfg: Dict\[str, Any\], in_w: int, crop_w: int\) -> Tuple\[int,str\]:"
$newSignature = "def _resolve_horizontal_alignment(cfg: Dict[str, Any], in_w: int, crop_w: int, video_path: str = None) -> Tuple[int,str]:"
$content = $content -replace $oldSignature, $newSignature

# Add auto handling in the function (find the start of the function and add auto logic)
$autoLogic = @"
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
    
"@

# Insert auto logic after the "if raw is None:" check
$content = $content -replace "(if raw is None:\s+return \(max\(0,\(in_w - crop_w\)//2\),\"center\(default\)\"\))", "`$1`n$autoLogic"

# Update function calls
$content = $content -replace "_resolve_horizontal_alignment\(vertical_cfg_global, in_w, crop_w\)", "_resolve_horizontal_alignment(vertical_cfg_global, in_w, crop_w, input_video_path)"
$content = $content -replace "_resolve_horizontal_alignment\(clip_align_cfg, in_w, crop_w\)", "_resolve_horizontal_alignment(clip_align_cfg, in_w, crop_w, input_video_path)"

# Write the modified content
Set-Content $file $content -Encoding UTF8

Write-Output "✅ Patches applied successfully!"
Write-Output "Modified: $file"
Write-Output "Backup: $backup"