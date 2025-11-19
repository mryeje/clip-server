<#
Safely repair a concatenated/malformed ASS, remove per-line \move/\pos overrides,
fix Style fields, write a clean UTF-8 ASS, preview with ffplay and optionally render with ffmpeg.

Usage (from repo root, one line):
.\render_karaoke_fix_full.ps1

Or specify video/ass backup explicitly (one line):
.\render_karaoke_fix_full.ps1 -Video "clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4" -AssBak "tmp\How_to_Sharpen_karaoke_fs30.ass.bak" -NoPreview

Notes:
- The script defaults to the filenames you're using in this folder.
- If PowerShell blocks running the script, run once in this session:
  powershell -ExecutionPolicy Bypass -File .\render_karaoke_fix_full.ps1
#>

param(
    [string]$Video = "clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4",
    [string]$AssBak = "tmp\How_to_Sharpen_karaoke_fs30.ass.bak",
    [string]$FixedAss = "tmp\How_to_Sharpen_karaoke_fs30_nomove_edit_fixed.ass",
    [int]$Fontsize = 30,
    [int]$MarginV = 6,
    [switch]$NoPreview,
    [switch]$NoRender
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail($msg) { Write-Error $msg; exit 1 }

# Resolve video and backup paths
try {
    $VideoFull = (Resolve-Path $Video).ProviderPath
} catch { Fail "Video not found: $Video" }

try {
    $AssBakFull = (Resolve-Path $AssBak).ProviderPath
} catch { Fail "ASS backup not found: $AssBak" }

# Tools
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) { Fail "ffprobe not in PATH" }
if (-not (Get-Command ffmpeg  -ErrorAction SilentlyContinue)) { Fail "ffmpeg not in PATH" }
if (-not (Get-Command ffplay  -ErrorAction SilentlyContinue)) { Write-Warning "ffplay not in PATH: preview will be skipped"; $NoPreview = $true }

# Read backup (raw)
Write-Host "Reading ASS backup: $AssBakFull"
$raw = Get-Content $AssBakFull -Raw

# Remove \pos(...) and \move(...)
$raw = [regex]::Replace($raw, '\\pos\([^\)]*\)', '')
$raw = [regex]::Replace($raw, '\\move\([^\)]*\)', '')
Write-Host "Removed \\pos(...) and \\move(...) tags."

# Ensure section headers and newlines (use real CRLF)
$raw = $raw -replace '\[Script Info\]', "`r`n[Script Info]`r`n"
$raw = $raw -replace '\[V4\+\s*Styles\]', "`r`n[V4+ Styles]`r`n"
$raw = $raw -replace '\[Events\]', "`r`n[Events]`r`n"
$raw = $raw -replace '\bFormat:', "`r`nFormat:"
$raw = $raw -replace '\bStyle:', "`r`nStyle:"
$raw = $raw -replace '\bDialogue:', "`r`nDialogue:"
$raw = $raw -replace "(`r`n){3,}", "`r`n`r`n"

# Split lines and fix Style lines safely
$lines = $raw -split "`r?`n"
$linesOut = foreach ($ln in $lines) {
    if ($ln -match '^\s*Style:\s*') {
        $payload = $ln -replace '^\s*Style:\s*',''
        $parts = $payload -split ','
        if ($parts.Count -ge 22) {
            $parts[2]  = [string]$Fontsize    # Fontsize
            $parts[18] = '2'                 # Alignment bottom-center
            $parts[21] = [string]$MarginV    # MarginV
            'Style: ' + ($parts -join ',')
        } else {
            # keep original if unexpected
            Write-Warning "Leaving unusual Style line unchanged (field count=$($parts.Count)): $payload"
            $ln
        }
    } else {
        $ln
    }
}

# Write fixed ASS (UTF8 without BOM) to fixed path (absolute)
$absFixed = Join-Path (Get-Location).ProviderPath ($FixedAss.TrimStart('.\'))
[System.IO.File]::WriteAllText($absFixed, ($linesOut -join "`r`n"), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Wrote fixed ASS to: $absFixed"

# Quick preview of first lines to confirm
Write-Host "`n--- First 40 lines of fixed ASS ---"
Get-Content $absFixed -TotalCount 40 | ForEach-Object { Write-Host $_ }
Write-Host "-----------------------------------`n"

# Probe video height
$heightStr = (& ffprobe -v error -select_streams v:0 -show_entries stream=height -of csv=p=0 $VideoFull).Trim()
if (-not $heightStr) { Fail "ffprobe failed to get height for $VideoFull" }
[int]$h = $heightStr
Write-Host "Video height: $h px"

# Compute box height in px
$calc = [math]::Ceiling($Fontsize * 2.2)
$tenpct = [math]::Ceiling($h * 0.10)
$BoxPx = [math]::Max($calc, $tenpct)
$y = $h - $BoxPx
if ($y -lt 0) { $y = 0 }

# Build ASS path for filter (relative preferred)
$cwd = (Get-Location).ProviderPath
try {
    if ([System.IO.Path].GetMethod("GetRelativePath")) {
        $assForFilter = [System.IO.Path]::GetRelativePath($cwd, $absFixed) -replace '\\','/'
    } else {
        throw "noGetRelative"
    }
} catch {
    $cwdUri = New-Object System.Uri(($cwd.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar))
    $assUri = New-Object System.Uri($absFixed)
    $rel = $cwdUri.MakeRelativeUri($assUri).ToString()
    $assForFilter = [System.Uri]::UnescapeDataString($rel) -replace '\\','/'
}

Write-Host "ASS path used in filter: $assForFilter"

# Build filter string by concatenation (avoid interpolation bugs)
$vf = "drawbox=x=0:y=" + $y + ":w=iw:h=" + $BoxPx + ":color=black@0.45:t=fill,ass='" + $assForFilter + "'"
Write-Host "Filter (pixel-based): $vf"

# Preview with ffplay
if (-not $NoPreview) {
    Write-Host "Launching ffplay for preview (press q to quit)..."
    & ffplay -i $VideoFull -vf $vf
}

# Render with ffmpeg
if (-not $NoRender) {
    $outPath = Join-Path (Split-Path $absFixed -Parent) ( ([IO.Path]::GetFileNameWithoutExtension($FixedAss)) + "_render.mp4" )
    Write-Host "Rendering with ffmpeg -> $outPath"
    & ffmpeg -y -i $VideoFull -vf $vf -c:a copy $outPath
    if ($LASTEXITCODE -ne 0) { Fail "ffmpeg failed with exit code $LASTEXITCODE" }
    Write-Host "Rendered output: $outPath"
}

Write-Host "Done."