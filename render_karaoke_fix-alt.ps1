param(
    [string]$BackupAss = ".\tmp\How_to_Sharpen_karaoke_fs30.ass.bak",
    [string]$BrokenAss = ".\tmp\How_to_Sharpen_karaoke_fs30_nomove_edit.ass",
    [string]$OutAss = ".\tmp\How_to_Sharpen_karaoke_fs30_nomove_edit_fixed.ass",
    [int]$Fontsize = 30,
    [int]$MarginV = 6
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail($m){ Write-Error $m; exit 1 }

# 1) Load source (prefer backup)
if (Test-Path $BackupAss) {
    Write-Host "Using backup ASS: $BackupAss"
    $raw = Get-Content $BackupAss -Raw
} elseif (Test-Path $BrokenAss) {
    Write-Host "Backup not found, using possibly-concatenated ASS: $BrokenAss"
    $raw = Get-Content $BrokenAss -Raw

    # Heuristic fixes for missing newlines: insert section/line breaks
    $raw = $raw -replace '(\[Script Info\])', "`r`n$1`r`n"
    $raw = $raw -replace '(\[V4\+\s*Styles\])', "`r`n$1`r`n"
    $raw = $raw -replace '(\[Events\])', "`r`n$1`r`n"
    $raw = $raw -replace '\bFormat:', "`r`nFormat:"
    $raw = $raw -replace '\bStyle:', "`r`nStyle:"
    $raw = $raw -replace '\bDialogue:', "`r`nDialogue:"
    # Collapse any accidental repeated blank lines
    $raw = $raw -replace "(`r`n){3,}", "`r`n`r`n"
} else {
    Fail "Neither backup ($BackupAss) nor broken ASS ($BrokenAss) found. Aborting."
}

# 2) Remove \pos(...) and \move(...)
$raw = [regex]::Replace($raw, '\\pos\([^\)]*\)', '')
$raw = [regex]::Replace($raw, '\\move\([^\)]*\)', '')

# 3) Split into lines and normalize EOL
$lines = $raw -split "`r?`n"

# 4) Fix Style lines: ensure at least expected fields and set Fontsize/Alignment/MarginV
$fixedLines = foreach ($ln in $lines) {
    if ($ln -match '^\s*Style:\s*') {
        $payload = $ln -replace '^\s*Style:\s*',''
        $parts = $payload -split ','

        # If parts count is too small try to skip (keep original)
        if ($parts.Count -lt 23) {
            # keep original line but log
            Write-Warning "Style line had unexpected field count ($($parts.Count)), leaving unchanged: $payload"
            $ln
        } else {
            # set Fontsize (index 2), Alignment (index 18), MarginV (index 21)
            $parts[2] = [string]$Fontsize
            $parts[18] = '2'
            $parts[21] = [string]$MarginV
            'Style: ' + ($parts -join ',')
        }
    } else {
        $ln
    }
}

# 5) Write out UTF8 without BOM
$outPath = (Resolve-Path $OutAss).ProviderPath
[System.IO.File]::WriteAllText($outPath, ($fixedLines -join "`r`n"), (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Wrote fixed ASS: $outPath"

# 6) Print first 40 lines so you can inspect
Write-Host "`n--- First 40 lines of fixed ASS ---"
Get-Content $outPath -TotalCount 40 | ForEach-Object { Write-Host $_ }
Write-Host "------------------------------------`n"

Write-Host "If the fixed ASS looks correct, preview with ffplay using a pixel drawbox, e.g.:"
Write-Host "ffplay `"clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4`" -vf 'drawbox=x=0:y=294:w=iw:h=66:color=black@0.45:t=fill,ass=`"$outPath`''"