import json
from pathlib import Path

# -------- Configuration --------
INPUT_FILE = Path(r"C:\Users\mryej\Documents\Python\Marketing tools\Clip Server\clips\Full Transcript.json")
OUTPUT_DIR = Path("transcript_chunks")
CHUNK_SIZE = 600.0   # seconds per chunk (~10 min)
# --------------------------------

def load_transcript(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data

def split_transcript(data, chunk_size):
    """Split transcript segments into time-based chunks."""
    segments = data.get("segments", [])
    if not segments:
        raise ValueError("No 'segments' found in transcript")

    total_duration = segments[-1]["end"]
    chunks = []
    current_chunk = []
    current_start = 0.0

    for seg in segments:
        if seg["end"] <= current_start + chunk_size:
            current_chunk.append(seg)
        else:
            # flush current chunk
            chunks.append({
                "start_time": current_start,
                "end_time": current_chunk[-1]["end"],
                "segments": current_chunk
            })
            # start new chunk
            current_start = seg["start"]
            current_chunk = [seg]

    # flush last chunk
    if current_chunk:
        chunks.append({
            "start_time": current_start,
            "end_time": current_chunk[-1]["end"],
            "segments": current_chunk
        })

    return chunks, total_duration

def save_chunks(chunks, output_dir):
    output_dir.mkdir(exist_ok=True)
    for i, chunk in enumerate(chunks, start=1):
        out_path = output_dir / f"transcript_chunk_{i:03}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(chunk, f, ensure_ascii=False, indent=2)
    return len(chunks)

if __name__ == "__main__":
    data = load_transcript(INPUT_FILE)
    chunks, total = split_transcript(data, CHUNK_SIZE)
    count = save_chunks(chunks, OUTPUT_DIR)

    print(f"✅ Transcript duration: {total:.2f} seconds "
          f"({total/60:.2f} minutes)")
    print(f"✅ Created {count} chunk file(s) in: {OUTPUT_DIR.resolve()}")
