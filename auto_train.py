import os
import json
import glob
import datetime
from pathlib import Path

# ------------------------------------------------------
# CONFIG
# ------------------------------------------------------
ROOT = Path(__file__).resolve().parent
AUDITS_DIR = ROOT / "audits"
TMP_DIR = ROOT / "tmp"
REPORTS_DIR = ROOT / "reports"
LABEL_BACKUP_DIR = REPORTS_DIR / "labels"

TRAINING_LABELS_PATH = ROOT / "training_labels.json"

# ------------------------------------------------------
# UTILITIES
# ------------------------------------------------------
def ensure_dirs():
    REPORTS_DIR.mkdir(exist_ok=True)
    LABEL_BACKUP_DIR.mkdir(exist_ok=True)

def load_md_labels(md_path):
    """Parse a clip audit markdown file into a label dict."""
    with open(md_path, "r", encoding="utf-8") as f:
        text = f.read()

    def extract(pattern):
        import re
        m = re.search(rf"{pattern}:\s*\[?(.*?)\]?(?:\n|$)", text)
        return m.group(1).strip() if m else None

    try:
        start = extract("new_start") or extract("start")
        end = extract("new_end") or extract("end")
        start = float(start.split("–")[0].strip()) if start else None
        end = float(end.split("–")[-1].strip()) if end else None
    except Exception:
        start = end = None

    return {
        "clip_id": Path(md_path).stem,
        "decision": extract("decision") or "keep",
        "reason": extract("reason") or "",
        "new_start": start,
        "new_end": end,
    }

def collect_all_labels():
    """Gather all audit markdown files into a single list."""
    md_files = glob.glob(str(AUDITS_DIR / "**/*.md"), recursive=True)
    clips = []
    for md in md_files:
        try:
            clip_label = load_md_labels(md)
            if clip_label["new_start"] and clip_label["new_end"]:
                clips.append(clip_label)
        except Exception as e:
            print(f"⚠️ Failed to parse {md}: {e}")
    return clips

def find_latest_recipe():
    """Find the newest postprocess_manifest.json in tmp folders."""
    recipes = glob.glob(str(TMP_DIR / "**/postprocess_manifest.json"), recursive=True)
    if not recipes:
        raise FileNotFoundError("No postprocess_manifest.json found in tmp/")
    recipes = sorted(recipes, key=os.path.getmtime, reverse=True)
    return Path(recipes[0])

def save_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

# ------------------------------------------------------
# MAIN PIPELINE
# ------------------------------------------------------
def main():
    ensure_dirs()

    print("🔍 Collecting audit labels...")
    clips = collect_all_labels()
    if not clips:
        print("⚠️ No valid clip labels found in audits/.")
        return

    merged_labels = {"clips": clips}
    save_json(merged_labels, TRAINING_LABELS_PATH)

    # Backup timestamped copy
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = LABEL_BACKUP_DIR / f"training_labels_{timestamp}.json"
    save_json(merged_labels, backup_path)

    print(f"✅ Saved merged labels → {TRAINING_LABELS_PATH}")
    print(f"🗂️ Backup created → {backup_path}")

    print("\n🔎 Finding latest recipe...")
    recipe_path = find_latest_recipe()
    print(f"📂 Using recipe → {recipe_path}")

    # Load training labels and recipe
    labels = merged_labels
    recipe = json.load(open(recipe_path, "r", encoding="utf-8"))

    # Generate heuristic scores (simple placeholder for now)
    scores = []
    for clip in recipe.get("clips", []):
        cid = clip.get("id")
        start, end = clip.get("start"), clip.get("end")
        duration = (end or 0) - (start or 0)
        score = 0.5

        # Check if label exists for same clip
        label_match = next((l for l in labels["clips"] if l["clip_id"].lower().startswith(cid.lower())), None)
        if label_match:
            score = 0.8 if label_match["decision"] == "keep" else 0.5
            if label_match["new_start"] and abs(label_match["new_start"] - start) < 5:
                score += 0.1
            if label_match["new_end"] and abs(label_match["new_end"] - end) < 5:
                score += 0.1

        scores.append({
            "id": cid,
            "duration": round(duration, 1),
            "score": round(min(score, 1.0), 3)
        })

    # Save output
    scored_out = recipe_path.parent / "scored_clips.json"
    save_json(scores, scored_out)

    # Summary report
    report = REPORTS_DIR / "score_summary.txt"
    with open(report, "w", encoding="utf-8") as f:
        f.write("📊 AUTO TRAIN SUMMARY\n")
        f.write("──────────────────────────────\n")
        f.write(f"Audits parsed: {len(clips)} clips\n")
        f.write(f"Training data saved → {TRAINING_LABELS_PATH}\n")
        f.write(f"Recipe loaded → {recipe_path}\n")
        f.write(f"Scored clips → {scored_out}\n\n")
        for s in scores:
            f.write(f"{s['id']:<10} {s['duration']:>6.1f}s  score={s['score']}\n")

    print("\n✅ Training complete.")
    print(f"📄 Summary report → {report}")

# ------------------------------------------------------
if __name__ == "__main__":
    main()
