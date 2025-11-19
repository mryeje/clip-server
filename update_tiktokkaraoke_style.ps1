param(
    [string]$Path = "tmp\How_to_Sharpen_karaoke_fs30_karaokeonly.ass",
    [string]$BackupSuffix = ".bak",
    [switch]$DryRun,
    [switch]$StripAlpha
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Test-Path $Path)) {
    Write-Error "File not found: $Path"
    exit 1
}

$backup = $Path + $BackupSuffix
Copy-Item -Path $Path -Destination $backup -Force
Write-Host "Backup created at: $backup"

# Read entire file as one string for multiline regexes
$raw = Get-Content -Path $Path -Raw -ErrorAction Stop

# Join split "Style:" + next-line if it exists for TikTokKaraoke
$raw = $raw -replace '(?m)^\s*Style:\s*$\r?\n\s*(TikTokKaraoke.*)', 'Style: $1'

# Replacement style line (yellow primary, black outline). Adjust Outline (the "4") for thickness.
$newStyleLine = 'Style: TikTokKaraoke,Arial,30,&H0000FFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,4,2,2,10,10,6,1'
$raw = [regex]::Replace($raw, '(?m)^\s*Style:\s*TikTokKaraoke.*$', $newStyleLine)

if ($StripAlpha) {
    $raw = [regex]::Replace($raw, '\{\\alpha&H[0-9A-Fa-f]{2}&\}', '')
    Write-Host "Removed per-line alpha tags."
}

# Show verification (Style line + first few Dialogue lines)
$styleMatch = [regex]::Match($raw, '(?m)^\s*Style:\s*TikTokKaraoke.*$')
if ($styleMatch.Success) { Write-Host "Resulting Style line:`n$($styleMatch.Value)" } else { Write-Warning "TikTokKaraoke style line not found." }

$dialogueMatches = [regex]::Matches($raw, '(?m)^\s*Dialogue\s*:.*$')
if ($dialogueMatches.Count -gt 0) {
    Write-Host "First dialogue lines:"
    for ($i=0; $i -lt [Math]::Min(6,$dialogueMatches.Count); $i++) {
        Write-Host $dialogueMatches[$i].Value
    }
} else {
    Write-Warning "No Dialogue lines found."
}

if ($DryRun) {
    Write-Host "DryRun: no file written."
    exit 0
}

# Write file as UTF8 without BOM
$raw | Set-Content -Path $Path -Encoding UTF8

Write-Host "Updated file written to: $Path (backup at $backup)"