<#
run_extract_tiktokstyle.ps1
Creates a TikTokStyle-only ASS from a source ASS by parsing the Events section
and keeping only Dialogue lines whose Style equals "TikTokStyle".

Usage (PowerShell, from the script folder):
  .\run_extract_tiktokstyle.ps1 -Src ".\tmp\How_to_Sharpen_karaoke_fs30_nomove_edit_fixed.ass" -Dst ".\tmp\How_to_Sharpen_karaoke_fs30_tiktokstyle.ass"

Parameters:
  -Src   Path to source ASS (fixed/backup) (default: tmp\How_to_Sharpen_karaoke_fs30_nomove_edit_fixed.ass)
  -Dst   Destination path for TikTokStyle-only ASS (default: tmp\How_to_Sharpen_karaoke_fs30_tiktokstyle.ass)
  -NoPreview  Skip ffplay preview (optional). Requires ffplay in PATH for preview.
#>

param(
    [string]$Src = "tmp\How_to_Sharpen_karaoke_fs30_nomove_edit_fixed.ass",
    [string]$Dst = "tmp\How_to_Sharpen_karaoke_fs30_tiktokstyle.ass",
    [switch]$NoPreview
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail($msg) {
    Write-Error $msg
    exit 1
}

if (-not (Test-Path $Src)) {
    Fail "Source ASS not found: $Src"
}

Write-Host "Reading source ASS: $Src"
$all = Get-Content $Src -Raw

# Split header and events using a robust regex (handles CRLF/LF)
$parts = $all -split "`r?`n\[Events\]`r?`n"
if ($parts.Count -lt 2) { Fail "Source ASS missing [Events] section: $Src" }

$header = $parts[0].TrimEnd("`r","`n")
$events = $parts[1] -split "`r?`n"

# Find Format line and compute index of "Style" column
$formatLine = $events | Where-Object { $_ -match '^\s*Format\s*:' } | Select-Object -First 1
if (-not $formatLine) { Fail "Could not find Format line in Events section." }

# Normalize the format line and determine position of Style (0-based)
$fmt = ($formatLine -replace '^\s*Format\s*:\s*','') -split ',' | ForEach-Object { $_.Trim() }
$styleIndex = $fmt.IndexOf('Style')
if ($styleIndex -lt 0) { Fail "Format line does not include 'Style' column: $formatLine" }

Write-Host "Format columns: $($fmt -join ', ')"
Write-Host "Style column index: $styleIndex"

# Filter Dialogue lines by Style == "TikTokStyle"
$filtered = New-Object System.Collections.Generic.List[string]
foreach ($e in $events) {
    if ($e -match '^\s*Dialogue\s*:') {
        $body = $e -replace '^\s*Dialogue\s*:\s*',''
        # Split into at most 9 fields so the Text (last field) can contain commas.
        $fields = $body -split ',', 9
        if ($fields.Count -gt $styleIndex) {
            $s = $fields[$styleIndex].Trim()
            if ($s -eq 'TikTokStyle') {
                $filtered.Add($e) | Out-Null
            }
        }
    }
}

# Compose output: header + [Events] + Format + filtered dialogues
$out = @()
$out += $header
$out += ''
$out += '[Events]'
$out += $formatLine
$out += $filtered

# Ensure destination directory exists
$dstParent = Split-Path -Path $Dst -Parent
if ($dstParent -and -not (Test-Path $dstParent)) {
    New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
}

# Write UTF-8 without BOM
$out -join "`r`n" | Set-Content -Path $Dst -Encoding UTF8

Write-Host "Wrote $Dst with $($filtered.Count) Dialogue lines."

# Quick verification
Test-Path $Dst | ForEach-Object { Write-Host "Test-Path -> $($_)" }
$dlgCount = (Select-String -Path $Dst -Pattern '^\s*Dialogue\s*:' | Measure-Object).Count
# Use $() to avoid PowerShell variable parsing issues when printing a path followed by a colon
Write-Host ("Dialogue lines in {0}: {1}" -f $Dst, $dlgCount)

# Optional quick preview with ffplay (if available and not suppressed)
if (-not $NoPreview) {
    if (Get-Command ffplay -ErrorAction SilentlyContinue) {
        try {
            Write-Host "Launching ffplay preview (press q to quit)..."
            # Use forward slashes for ASS path inside filter to avoid backslash issues
            $assRel = $Dst -replace '\\','/'
            $vf = "drawbox=x=0:y=294:w=iw:h=66:color=black@0.45:t=fill,ass='$assRel'"
            # Use the current folder's clips path for video (assumes repo layout as before)
            $video = Resolve-Path ".\clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4" -ErrorAction Stop
            ffplay -i $video -vf $vf
        } catch {
            Write-Warning "ffplay preview failed or was skipped: $_"
        }
    } else {
        Write-Host "ffplay not found in PATH; preview skipped."
    }
}

Write-Host "Done."