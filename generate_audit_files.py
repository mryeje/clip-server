import json
from pathlib import Path

# === CONFIGURATION ===
CONTEXT_WINDOW = 40.0  # seconds before and after each clip
AUDIT_DIR = Path("audits")

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def classify_segment(seg_start, seg_end, clip_start, clip_end):
    """Return region label relative to clip window."""
    if seg_end < clip_start - 0.001:
        return "before"
    elif seg_start > clip_end + 0.001:
        return "after"
    elif seg_start < clip_start < seg_end or seg_start < clip_end < seg_end:
        return "partial"
    return "inside"

def marker_for(region):
    return {
        "before": "🟫",
        "inside": "🟩",
        "after": "🟫",
        "partial": "🔶"
    }[region]

def make_audit(recipe_path, transcript_path):
    recipe = load_json(recipe_path)
    transcript = load_json(transcript_path)
    job_id = recipe.get("job_id", "manual")
    out_dir = AUDIT_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)

    segments = transcript["segments"]

    for clip in recipe["recipe"]["clips"]:
        cid, start, end = clip["id"], clip["start"], clip["end"]
        out_path = out_dir / f"{cid}.md"

        with open(out_path, "w", encoding="utf-8") as out:
            out.write(f"# Audit for {cid}\n")
            out.write(f"**Clip window:** {start:.2f} – {end:.2f}s\n")
            out.write(f"**Context shown:** ±{CONTEXT_WINDOW}s\n\n")
            out.write("──────────────────────────────────────────────\n")

            # Before section header
            out.write("\n## Context Before Clip\n\n")
            for seg in segments:
                s, e, txt = seg["start"], seg["end"], seg["text"].strip()
                if e < start - CONTEXT_WINDOW or s > end + CONTEXT_WINDOW:
                    continue
                region = classify_segment(s, e, start, end)
                if region == "before":
                    out.write(f"{marker_for(region)} [{s:.2f}–{e:.2f}] {txt}\n")

            # Inside section header
            out.write("\n## Inside Clip Window\n\n")
            for seg in segments:
                s, e, txt = seg["start"], seg["end"], seg["text"].strip()
                if e < start - CONTEXT_WINDOW or s > end + CONTEXT_WINDOW:
                    continue
                region = classify_segment(s, e, start, end)
                if region in ("inside", "partial"):
                    out.write(f"{marker_for(region)} [{s:.2f}–{e:.2f}] {txt}\n")

            # After section header
            out.write("\n## Context After Clip\n\n")
            for seg in segments:
                s, e, txt = seg["start"], seg["end"], seg["text"].strip()
                if e < start - CONTEXT_WINDOW or s > end + CONTEXT_WINDOW:
                    continue
                region = classify_segment(s, e, start, end)
                if region == "after":
                    out.write(f"{marker_for(region)} [{s:.2f}–{e:.2f}] {txt}\n")

            # Human label fields
            out.write("\n## Human Label\n")
            out.write("decision: [ keep | skip | adjust ]\n")
            out.write("new_start: \nnew_end: \nreason: \n")

        print(f"✅ Expanded audit saved → {out_path}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("Usage: python generate_audit_files.py <recipe.json> <transcript.json>")
        sys.exit(1)
    make_audit(sys.argv[1], sys.argv[2])
