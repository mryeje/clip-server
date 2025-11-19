# Clear Job State and Temp Files for Clip Server
# Run this from your project directory

Write-Host "Clearing Clip Server job state and temp files..." -ForegroundColor Yellow

# Set project directory (adjust path if needed)
$ProjectDir = "C:\Users\mryeje\Documents\Python\Marketing tools\Clip Server"
$TmpDir = Join-Path $ProjectDir "tmp"
$ProcessedDir = Join-Path $ProjectDir "clips\processed"

Write-Host "Project directory: $ProjectDir" -ForegroundColor Cyan

# Function to safely remove files/directories
function Safe-Remove {
    param($Path, $Description)
    if (Test-Path $Path) {
        try {
            Remove-Item $Path -Recurse -Force
            Write-Host "✓ Removed $Description" -ForegroundColor Green
            return $true
        } catch {
            Write-Host "✗ Failed to remove $Description`: $_" -ForegroundColor Red
            return $false
        }
    } else {
        Write-Host "- $Description not found (already clean)" -ForegroundColor Gray
        return $true
    }
}

# Function to remove small/invalid video files
function Remove-SmallFiles {
    param($Directory, $MaxSize = 1MB)
    
    if (-not (Test-Path $Directory)) {
        Write-Host "- Directory $Directory not found" -ForegroundColor Gray
        return
    }
    
    $removed = 0
    Get-ChildItem $Directory -Filter "*.mp4" | ForEach-Object {
        if ($_.Length -lt $MaxSize) {
            try {
                Remove-Item $_.FullName -Force
                Write-Host "✓ Removed small file: $($_.Name) ($($_.Length) bytes)" -ForegroundColor Green
                $removed++
            } catch {
                Write-Host "✗ Failed to remove $($_.Name): $_" -ForegroundColor Red
            }
        }
    }
    
    if ($removed -eq 0) {
        Write-Host "- No small files found to remove" -ForegroundColor Gray
    } else {
        Write-Host "✓ Removed $removed small files" -ForegroundColor Green
    }
}

# Stop any running uvicorn/clip server processes
Write-Host "`nStopping Clip Server processes..." -ForegroundColor Yellow
$processes = Get-WmiObject Win32_Process | Where-Object {
    $_.CommandLine -like "*uvicorn*" -and 
    $_.CommandLine -like "*clip_server*"
}

if ($processes) {
    $processes | ForEach-Object {
        Write-Host "Killing process: $($_.ProcessId) - $($_.Name)" -ForegroundColor Red
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Write-Host "✓ Stopped server processes" -ForegroundColor Green
    Start-Sleep -Seconds 2
} else {
    Write-Host "- No server processes found running" -ForegroundColor Gray
}

# Clear temp directory
Write-Host "`nClearing temporary files..." -ForegroundColor Yellow
if (Test-Path $TmpDir) {
    $tmpItems = Get-ChildItem $TmpDir -Recurse
    if ($tmpItems) {
        Safe-Remove $TmpDir "temp directory contents"
        New-Item -ItemType Directory -Path $TmpDir -Force | Out-Null
        Write-Host "✓ Recreated empty temp directory" -ForegroundColor Green
    } else {
        Write-Host "- Temp directory already empty" -ForegroundColor Gray
    }
} else {
    New-Item -ItemType Directory -Path $TmpDir -Force | Out-Null
    Write-Host "✓ Created temp directory" -ForegroundColor Green
}

# Clear small/invalid processed files
Write-Host "`nClearing invalid processed files..." -ForegroundColor Yellow
Remove-SmallFiles $ProcessedDir 1MB

# Clear any .ass files in the project
Write-Host "`nClearing ASS subtitle files..." -ForegroundColor Yellow
$assFiles = Get-ChildItem $ProjectDir -Filter "*.ass" -Recurse
if ($assFiles) {
    $assFiles | ForEach-Object {
        try {
            Remove-Item $_.FullName -Force
            Write-Host "✓ Removed ASS file: $($_.Name)" -ForegroundColor Green
        } catch {
            Write-Host "✗ Failed to remove $($_.Name): $_" -ForegroundColor Red
        }
    }
} else {
    Write-Host "- No ASS files found" -ForegroundColor Gray
}

# Show summary
Write-Host "`n" + "="*50 -ForegroundColor Cyan
Write-Host "CLEANUP SUMMARY" -ForegroundColor Cyan
Write-Host "="*50 -ForegroundColor Cyan

if (Test-Path $TmpDir) {
    $tmpCount = (Get-ChildItem $TmpDir -Recurse -File).Count
    Write-Host "Temp files remaining: $tmpCount" -ForegroundColor $(if($tmpCount -eq 0){"Green"}else{"Yellow"})
}

if (Test-Path $ProcessedDir) {
    $processedFiles = Get-ChildItem $ProcessedDir -Filter "*.mp4"
    $validFiles = $processedFiles | Where-Object {$_.Length -gt 1MB}
    Write-Host "Valid processed files: $($validFiles.Count)" -ForegroundColor Green
    Write-Host "Total processed files: $($processedFiles.Count)" -ForegroundColor Cyan
}

Write-Host "`nCleanup completed! You can now restart your server." -ForegroundColor Green
Write-Host "To start server: python -m uvicorn clip_server.app:app --host 127.0.0.1 --port 8000 --reload" -ForegroundColor Cyan