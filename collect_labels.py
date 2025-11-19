import json, re
from pathlib import Path

AUDIT_DIR = Path(".")              # where your clipXX.md files live
OUTPUT_FILE = "training_labels.json"

def extract_time(text, which="start"):
    """Extract a float timestamp from text that might contain a range like [462.21–475.40]."""
    if not text:
        return None
    text = text.strip().replace("–", "-").replace("[", "").replace("]", "")
    nums = re.findall(r"\d+(?:\.\d+)?", text)
    if not nums:
        return None
    return float(nums[0]) if which == "start" else float(nums[-1])

def parse_labels_from_md(md_path: Path):
    text = md_path.read_text(encoding="utf-8")
    def find(key): return re.search(rf"{key}:\s*(.*)", text)

    decision = (find("decision").group(1).strip().lower()
                if find("decision") else None)
    new_start_raw = find("new_start").group(1).strip() if find("new_start") else ""
    new_end_raw = find("new_end").group(1).strip() if find("new_end") else ""
    reason = find("reason").group(1).strip() if find("reason") else ""

    return {
        "file": md_path.name,
        "decision": decision,
        "new_start": extract_time(new_start_raw, "start"),
        "new_end": extract_time(new_end_raw, "end"),
        "reason": reason
    }

def collect_labels():
    md_files = sorted(AUDIT_DIR.glob("clip*.md"))
    if not md_files:
        print("⚠️ No clip audit files found.")
        return

    labels = [parse_labels_from_md(p) for p in md_files]
    keep_labels = [l for l in labels
                   if l["decision"] in ("keep", "adjust")
                   and isinstance(l["new_start"], float)
                   and isinstance(l["new_end"], float)]

    if not keep_labels:
        print("⚠️ No valid 'keep' or 'adjust' labels found.")
        return

    for l in keep_labels:
        l["duration"] = round(l["new_end"] - l["new_start"], 2)

    avg_len = round(sum(l["duration"] for l in keep_labels) / len(keep_labels), 2)

    print(f"🧩 Parsed {len(labels)} audit files")
    print(f"✅ Found {len(keep_labels)} usable labels (avg length: {avg_len}s)\n")
    print("─────────────────────────────────────────────")
    for l in keep_labels:
        print(f"{l['file']:<10} {l['new_start']:>8.2f}–{l['new_end']:<8.2f} {l['duration']:>6.2f}s ({l['decision']})")
    print("─────────────────────────────────────────────")

    json.dump({"avg_len": avg_len, "clips": keep_labels},
              open(OUTPUT_FILE, "w", encoding="utf-8"), indent=2)
    print(f"💾 Saved {OUTPUT_FILE}")

if __name__ == "__main__":
    collect_labels()
