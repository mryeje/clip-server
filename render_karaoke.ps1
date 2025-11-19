# Render karaoke ASS into video with a dynamic black bar (12% of video height).
# Save this in the repo root and run: .\render_karaoke.ps1

param(
    [string]$video_rel = "clips\How to Sharpen the Blade on your Lawn Mower--A Quick Fix.mp4",
    [string]$ass_rel   = "tmp\How_to_Sharpen_karaoke.ass",
    [string]$out_rel   = "tmp\How_to_Sharpen_karaoke_render.mp4",
    [double]$box_frac  = 0.12
)

$repoRoot = $PSScriptRoot
$video = Join-Path $repoRoot $video_rel
$ass   = Join-Path $repoRoot $ass_rel
$out   = Join-Path $repoRoot $out_rel

if (-not (Test-Path $video)) {
    Write-Error "Video not found: $video"
    exit 1
}
if (-not (Test-Path $ass)) {
    Write-Error "ASS not found: $ass"
    exit 1
}

# Use relative ASS path (no drive-colon) to avoid filter parsing problems
$relAss = "tmp/How_to_Sharpen_karaoke.ass"
$ass_for_filter = $relAss -replace '\\','/'

# culture-invariant fraction string and correct multiplication operator
$frac = $box_frac.ToString("G", [System.Globalization.CultureInfo]::InvariantCulture)
$vf = "drawbox=x=0:y=ih-(ih*${frac}):w=iw:h=ih*${frac}:color=black@0.45:t=fill,ass='$ass_for_filter'"

Write-Host "Running ffmpeg..."
Write-Host " video: $video"
Write-Host "  ass: $ass (filter path: $ass_for_filter)"
Write-Host " output: $out"
Write-Host " filter: $vf"

& ffmpeg -y -i "$video" -vf $vf -c:a copy "$out"
if ($LASTEXITCODE -ne 0) {
    Write-Error "ffmpeg failed (exit $LASTEXITCODE)"
    exit $LASTEXITCODE
}
Write-Host "Rendered to $out"