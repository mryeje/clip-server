import json
from pathlib import Path

# --- Configuration ----------------------------------------------------------
TRANSCRIPTS = {
    "clip01": Path("transcript_chunk_001.json"),
    "clip02": Path("transcript_chunk_006.json"),
    "clip03": Path("transcript_chunk_001.json"),
}
CLIPS = {
    "clip01": (506.99, 524.441),
    "clip02": (3453.803, 3462.137),
    "clip03": (67.583, 73.990),
}
WINDOW = 20.0  # ± seconds before/after
# ---------------------------------------------------------------------------

def load_segments(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["segments"]

def summarize_text(text, max_len=80):
    """Shorten long text to fit in console view."""
    text = " ".join(text.split())
    return text if len(text) <= max_len else text[:max_len-3] + "..."

def audit_clip(name, segs, start, end, window):
    lo, hi = start - window, end + window
    print(f"\n===== {name.upper()} ({start:.3f}–{end:.3f}) =====")
    for s in segs:
        if s["end"] < lo or s["start"] > hi:
            continue
        flag = "🟩" if s["start"] >= start and s["end"] <= end else "🟫"
        print(f"[{s['start']:.2f}–{s['end']:.2f}] {flag} {summarize_text(s['text'])}")

if __name__ == "__main__":
    for name, (start, end) in CLIPS.items():
        segs = load_segments(TRANSCRIPTS[name])
        audit_clip(name, segs, start, end, WINDOW)
