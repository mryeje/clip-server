<#
Fix karaoke ASS placement and render with a pixel drawbox (PowerShell-safe).
Writes ASS with proper newlines/UTF8 and builds the filter string safely.
#>

param(
    [Parameter(Mandatory=$true)][string]$Video,
    [Parameter(Mandatory=$true)][string]$Ass,
    [string]$Out,
    [int]$Fontsize = 30,
    [int]$MarginV = 6,
    [int]$BoxPx = 0,
    [switch]$NoPreview,
    [switch]$NoRender
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail([string]$msg) { Write-Error $msg; exit 1 }

# Resolve full paths
$Video = (Resolve-Path $Video).ProviderPath
$Ass   = (Resolve-Path $Ass).ProviderPath

if (-not (Test-Path $Video)) { Fail "Video not found: $Video" }
if (-not (Test-Path $Ass))   { Fail "ASS not found: $Ass" }

# Tools
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) { Fail "ffprobe not found in PATH" }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue))  { Fail "ffmpeg not found in PATH" }
if (-not (Get-Command ffplay -ErrorAction SilentlyContinue))  { Write-Warning "ffplay not found in PATH: preview will be skipped"; $NoPreview = $true }

# Paths
$assDir  = Split-Path $Ass -Parent
$assBase = Split-Path $Ass -Leaf
$backup  = Join-Path $assDir ("$assBase.bak")
$nomove  = Join-Path $assDir ("{0}_nomove.ass" -f ([IO.Path]::GetFileNameWithoutExtension($assBase)))
$nomoveEdit = Join-Path $assDir ("{0}_nomove_edit.ass" -f ([IO.Path]::GetFileNameWithoutExtension($assBase)))
$nomoveEditFixed = Join-Path $assDir ("{0}_nomove_edit_fixed.ass" -f ([IO.Path]::GetFileNameWithoutExtension($assBase)))

Write-Host "Backing up ASS to: $backup"
Copy-Item -Force $Ass $backup

# Remove \pos and \move (operate on whole file)
Write-Host "Removing \\move(...) and \\pos(...) -> $nomove"
$raw = Get-Content $Ass -Raw
$fixed = [regex]::Replace($raw, '\\pos\([^\)]*\)', '')
$fixed = [regex]::Replace($fixed, '\\move\([^\)]*\)', '')
# write with correct newlines & UTF8 (no BOM)
[System.IO.File]::WriteAllText((Resolve-Path $nomove).ProviderPath, $fixed, (New-Object System.Text.UTF8Encoding($false)))

# Edit Style lines (safe)
Write-Host "Adjusting Style lines -> Fontsize=$Fontsize, Alignment=2, MarginV=$MarginV -> $nomoveEdit"
$inText = Get-Content $nomove -Raw
# if file appears concatenated (no newlines between sections), add heuristics
if ($inText -notmatch '\[Events\]') {
    $inText = $inText -replace '\[Script Info\]', "`r`n[Script Info]`r`n"
    $inText = $inText -replace '\[V4\+\s*Styles\]', "`r`n[V4+ Styles]`r`n"
    $inText = $inText -replace '\[Events\]', "`r`n[Events]`r`n"
    $inText = $inText -replace '\bFormat:', "`r`nFormat:"
    $inText = $inText -replace '\bStyle:', "`r`nStyle:"
    $inText = $inText -replace '\bDialogue:', "`r`nDialogue:"
}
$lines = $inText -split "`r?`n"
$linesOut = foreach ($ln in $lines) {
    if ($ln -match '^\s*Style:\s*') {
        $payload = $ln -replace '^\s*Style:\s*',''
        $parts = $payload -split ','
        if ($parts.Count -ge 22) {
            $parts[2]  = [string]$Fontsize
            $parts[18] = '2'
            $parts[21] = [string]$MarginV
            'Style: ' + ($parts -join ',')
        } else {
            # keep original if unexpected
            $ln
        }
    } else {
        $ln
    }
}
[System.IO.File]::WriteAllText((Resolve-Path $nomoveEdit).ProviderPath, ($linesOut -join "`r`n"), (New-Object System.Text.UTF8Encoding($false)))

# Create a fixed ASS path as well (ensuring clean EOL)
Write-Host "Writing fixed ASS -> $nomoveEditFixed"
[System.IO.File]::WriteAllText((Resolve-Path $nomoveEditFixed).ProviderPath, (Get-Content $nomoveEdit -Raw), (New-Object System.Text.UTF8Encoding($false)))

# Probe video height
Write-Host "Probing video height..."
$heightStr = (& ffprobe -v error -select_streams v:0 -show_entries stream=height -of csv=p=0 $Video).Trim()
if (-not $heightStr) { Fail "ffprobe failed to get height for $Video" }
[int]$h = $heightStr
Write-Host "Video height: $h px"

# Compute pixel box
if ($BoxPx -le 0) {
    $calc = [math]::Ceiling($Fontsize * 2.2)
    $tenpct = [math]::Ceiling($h * 0.10)
    $BoxPx = [math]::Max($calc, $tenpct)
}
$y = $h - $BoxPx
if ($y -lt 0) { $y = 0 }

# ASS path for filter (use relative if possible)
$assForFilter = $null
try {
    $cwd = (Get-Location).ProviderPath
    try {
        if ([System.IO.Path].GetMethod("GetRelativePath")) {
            $assForFilter = [System.IO.Path]::GetRelativePath($cwd, (Resolve-Path $nomoveEditFixed).ProviderPath) -replace '\\','/'
        } else {
            throw "GetRelativePathMissing"
        }
    } catch {
        $cwdUri = New-Object System.Uri(($cwd.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar))
        $assUri = New-Object System.Uri((Resolve-Path $nomoveEditFixed).ProviderPath)
        $rel = $cwdUri.MakeRelativeUri($assUri).ToString()
        $assForFilter = [System.Uri]::UnescapeDataString($rel) -replace '\\','/'
    }
} catch {
    $assForFilter = (Resolve-Path $nomoveEditFixed).ProviderPath -replace '\\','/'
}

Write-Host "Using ASS in filter: $assForFilter"

# Build filter safely by concatenation (avoid weird expansion issues)
$vf = "drawbox=x=0:y=" + $y + ":w=iw:h=" + $BoxPx + ":color=black@0.45:t=fill,ass='" + $assForFilter + "'"
Write-Host "Filter: $vf"

# Preview
if (-not $NoPreview) {
    Write-Host "Previewing with ffplay (press q to quit)..."
    & ffplay -i $Video -vf $vf
}

# Render
if (-not $NoRender) {
    if (-not $Out) {
        $Out = Join-Path $assDir ( ([IO.Path]::GetFileNameWithoutExtension($assBase)) + "_rendered.mp4" )
    } else {
        $Out = (Resolve-Path $Out).ProviderPath
    }
    Write-Host "Rendering -> $Out"
    & ffmpeg -y -i $Video -vf $vf -c:a copy $Out
    if ($LASTEXITCODE -ne 0) { Fail "ffmpeg failed with exit code $LASTEXITCODE" }
    Write-Host "Rendered: $Out"
}

Write-Host "Done."