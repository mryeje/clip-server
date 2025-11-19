"""
collect_labels.py
Parse audit markdowns (clip01.md, clip02.md, …) into training_labels.json
Now tolerant of formats like:
    new_start: 462.21
    new_end: 566.14
or
    new_start: [462.21–475.40]
"""

import re, json, os
from pathlib import Path

AUDIT_DIR = Path("audits") if Path("audits").exists() else Path(".")
OUT_PATH = "training_labels.json"

def safe_float(val):
    """Extract a numeric value from a string if possible."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    match = re.search(r"(\d+(?:\.\d+)?)", str(val))
    return float(match.group(1)) if match else None

def extract_value(field, text):
    """Find a line like `field: value` and return the value string."""
    m = re.search(rf"{field}\s*:\s*(.+)", text)
    return m.group(1).strip() if m else None

def parse_labels_from_md(md_file):
    """Parse one audit markdown file."""
    text = Path(md_file).read_text(encoding="utf-8", errors="ignore")

    return {
        "file": Path(md_file).name,
        "decision": extract_value("decision", text),
        "new_start": safe_float(extract_value("new_start", text)),
        "new_end": safe_float(extract_value("new_end", text)),
        "reason": extract_value("reason", text)
    }

def collect_labels():
    md_files = sorted(AUDIT_DIR.glob("clip*.md"))
    if not md_files:
        print("⚠️ No clip markdown files found.")
        return

    labels = []
    for md_file in md_files:
        label = parse_labels_from_md(md_file)
        if label["decision"]:
            labels.append(label)

    print(f"🧩 Parsed {len(labels)} audit files")
    valid = [
        l for l in labels
        if l["decision"] in ("keep", "adjust")
        and isinstance(l["new_start"], (int, float))
        and isinstance(l["new_end"], (int, float))
        and l["new_end"] > l["new_start"]
    ]
    if valid:
        avg_len = round(sum(l["new_end"] - l["new_start"] for l in valid) / len(valid), 2)
        print(f"📏 Average valid clip length: {avg_len}s")
    else:
        print("⚠️ No valid numeric ranges found.")

    json.dump(labels, open(OUT_PATH, "w", encoding="utf-8"), indent=2)
    print(f"💾 Saved → {OUT_PATH}")

if __name__ == "__main__":
    collect_labels()
