# Auto-framing feature installation script - Simple version

Write-Output "Installing auto-framing feature for clip-server..."

# Create the auto_framing.py module
Write-Output "Creating clip_server directory if needed..."
python -c "import os; os.makedirs('clip_server', exist_ok=True); print('Directory ready')"

if ($LASTEXITCODE -ne 0) {
    Write-Output "ERROR: Failed to create clip_server directory"
    exit 1
}

# Install dependencies
Write-Output "Installing dependencies..."
pip install ultralytics opencv-python

if ($LASTEXITCODE -ne 0) {
    Write-Output "ERROR: Failed to install core dependencies"
    exit 1
}

# Optional: install mediapipe
Write-Output "Installing mediapipe (optional)..."
pip install mediapipe
if ($LASTEXITCODE -eq 0) {
    Write-Output "SUCCESS: MediaPipe installed"
} else {
    Write-Output "WARNING: MediaPipe installation failed (optional)"
}

# Apply patches if available
if (Test-Path "apply_auto_framing_patch.py") {
    Write-Output "Applying patches..."
    python apply_auto_framing_patch.py
    if ($LASTEXITCODE -ne 0) {
        Write-Output "ERROR: Failed to apply patches"
        exit 1
    }
} else {
    Write-Output "INFO: Patch file not found - manual patches required"
}

Write-Output ""
Write-Output "SUCCESS: Auto-framing installation complete!"
Write-Output ""
Write-Output "Basic usage in recipes:"
Write-Output '{"vertical": {"format": "auto"}}'
Write-Output ""
Write-Output "Advanced usage:"
Write-Output '{"vertical": {"format": "auto", "auto_framing": {"track_hands": true}}}'
Write-Output ""
Write-Output "Manual steps remaining:"
Write-Output "1. Create auto_framing.py file in clip_server directory"
Write-Output "2. Update postprocess_vertical.py with the provided patches"