#!/usr/bin/env python3
"""
clip_analyzer.py - All-in-One Clip Analysis Tool (IMPROVED VERSION)

Transcribes clips and compares them against master transcript to understand
GPT's clip selection reasoning.

IMPROVEMENTS:
- Better text normalization for matching different transcription sources
- More aggressive fuzzy matching strategies
- Lower default similarity thresholds
- Better debugging output when matches fail
"""

import sys
import json
import re
import os
import gc
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
from difflib import SequenceMatcher

# Transcription imports (optional - only needed if transcribing)
try:
    import torch
    import whisperx
    
    # ============================================================================
    # FIX PYTORCH 2.6 weights_only ISSUE
    # ============================================================================
    _original_torch_load = torch.load
    
    def _patched_torch_load(*args, **kwargs):
        """Patched torch.load that defaults to weights_only=False for compatibility"""
        if 'weights_only' not in kwargs:
            kwargs['weights_only'] = False
        return _original_torch_load(*args, **kwargs)
    
    # Replace torch.load globally
    torch.load = _patched_torch_load
    print("✅ Applied PyTorch 2.6 compatibility patch")
    # ============================================================================
    
    TRANSCRIPTION_AVAILABLE = True
except ImportError as e:
    print(f"⚠️  Transcription unavailable: {e}")
    TRANSCRIPTION_AVAILABLE = False


@dataclass
class TranscriptSegment:
    """Represents a single transcript segment with timing"""
    index: int
    start: float
    end: float
    text: str
    
    @property
    def duration(self) -> float:
        return self.end - self.start
    
    def __repr__(self):
        return f"[{self.start:.2f}s - {self.end:.2f}s] {self.text[:50]}..."


# ============================================================================
# TEXT NORMALIZATION (NEW!)
# ============================================================================

def normalize_text(text: str) -> str:
    """
    Normalize text for better matching across different transcription sources.
    Removes punctuation, extra spaces, converts to lowercase.
    """
    # Convert to lowercase
    text = text.lower()
    
    # Remove common punctuation but keep apostrophes in words
    text = re.sub(r"[,\.!?;:\-\"()]", " ", text)
    
    # Normalize spaces
    text = re.sub(r'\s+', ' ', text)
    
    # Strip leading/trailing spaces
    text = text.strip()
    
    return text


def get_content_words(text: str, min_length: int = 3) -> List[str]:
    """
    Extract significant content words from text.
    Removes common filler words and short words.
    """
    text = normalize_text(text)
    words = text.split()
    
    # Common filler words to ignore
    filler_words = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'by', 'from', 'up', 'about', 'into', 'through', 'is',
        'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had',
        'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may', 'might',
        'um', 'uh', 'like', 'you', 'know', 'i', 'me', 'my', 'we', 'us'
    }
    
    # Keep only content words that are long enough
    content_words = [w for w in words if len(w) >= min_length and w not in filler_words]
    
    return content_words


# ============================================================================
# TRANSCRIPTION FUNCTIONS (unchanged)
# ============================================================================

def transcribe_clip(clip_path: str, device: str = None, model_size: str = "large-v2") -> Optional[str]:
    """Transcribe a single clip and return the transcript path."""
    
    if not TRANSCRIPTION_AVAILABLE:
        print("❌ Transcription not available. Install: pip install whisperx torch")
        return None
    
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    
    compute_type = "float16" if device == "cuda" else "int8"
    batch_size = 16
    
    if not os.path.exists(clip_path):
        print(f"❌ File not found: {clip_path}")
        return None
    
    output_path = clip_path.replace('.mp4', '_transcript.txt')
    
    # Skip if already exists
    if os.path.exists(output_path):
        print(f"⏭️  Transcript already exists: {output_path}")
        return output_path
    
    print(f"\n🎙️ Transcribing {Path(clip_path).name}...")
    
    try:
        # Load model
        print("  Loading WhisperX model...")
        model = whisperx.load_model(model_size, device, compute_type=compute_type)
        audio = whisperx.load_audio(clip_path)
        
        # Transcribe
        print("  Transcribing audio...")
        result = model.transcribe(audio, batch_size=batch_size)
        print(f"  ✅ Found {len(result['segments'])} segments")
        
        # Align
        print("  Aligning timestamps...")
        model_a, metadata = whisperx.load_align_model(
            language_code=result["language"], 
            device=device
        )
        aligned_result = whisperx.align(
            result["segments"], 
            model_a, 
            metadata, 
            audio, 
            device
        )
        
        # Save
        with open(output_path, "w", encoding="utf-8") as f:
            for segment in aligned_result["segments"]:
                start = segment.get("start", 0)
                end = segment.get("end", 0)
                text = segment.get("text", "")
                f.write(f"[{start:.2f}s - {end:.2f}s] {text}\n")
        
        print(f"  💾 Saved to {Path(output_path).name}")
        
        # Cleanup
        del model, model_a, metadata
        torch.cuda.empty_cache()
        gc.collect()
        
        return output_path
        
    except Exception as e:
        print(f"  ❌ Error: {e}")
        return None


def transcribe_job_directory(job_dir: str) -> List[str]:
    """Transcribe all clips in a job directory."""
    
    if not TRANSCRIPTION_AVAILABLE:
        print("❌ Transcription not available. Install: pip install whisperx torch")
        return []
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    print("=" * 80)
    print("CLIP TRANSCRIPTION")
    print("=" * 80)
    print(f"🚀 Running on {device}")
    print("")
    
    if not os.path.exists(job_dir):
        print(f"❌ Directory not found: {job_dir}")
        return []
    
    # Find all .mp4 files
    clips = list(Path(job_dir).glob("*_vertical.mp4"))
    
    if not clips:
        print(f"❌ No vertical clips found in {job_dir}")
        return []
    
    print(f"📁 Found {len(clips)} clip(s):")
    for clip in clips:
        print(f"   - {clip.name}")
    
    print("")
    
    # Process each clip
    transcripts = []
    for i, clip in enumerate(clips, 1):
        print(f"\n[{i}/{len(clips)}]")
        result = transcribe_clip(str(clip), device=device)
        if result:
            transcripts.append(result)
    
    print("\n" + "=" * 80)
    print(f"✅ Completed: {len(transcripts)}/{len(clips)} clips transcribed")
    print("=" * 80)
    
    return transcripts


# ============================================================================
# PARSING FUNCTIONS (unchanged)
# ============================================================================

def parse_transcript_file(file_path: str) -> List[TranscriptSegment]:
    """Parse transcript file in format: [0.03s - 7.92s] text here"""
    segments = []
    index = 0
    
    with open(file_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            
            # Match pattern: [start - end] text
            match = re.match(r'\[(\d+\.?\d*)s?\s*-\s*(\d+\.?\d*)s?\]\s*(.+)', line)
            if match:
                start = float(match.group(1))
                end = float(match.group(2))
                text = match.group(3).strip()
                
                segments.append(TranscriptSegment(
                    index=index,
                    start=start,
                    end=end,
                    text=text
                ))
                index += 1
    
    return segments


def parse_karaoke_json(file_path: str) -> List[TranscriptSegment]:
    """Parse karaoke JSON format from server"""
    with open(file_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    segments = []
    for idx, seg in enumerate(data.get('segments', [])):
        segments.append(TranscriptSegment(
            index=idx,
            start=float(seg['start']),
            end=float(seg['end']),
            text=seg['text'].strip()
        ))
    
    return segments


# ============================================================================
# IMPROVED MATCHING FUNCTIONS
# ============================================================================

def calculate_segment_similarity(seg1: TranscriptSegment, seg2: TranscriptSegment) -> float:
    """
    Calculate similarity between two segments using normalized text.
    Returns a score between 0 and 1.
    """
    # Normalize both texts
    norm1 = normalize_text(seg1.text)
    norm2 = normalize_text(seg2.text)
    
    # Basic similarity
    basic_score = SequenceMatcher(None, norm1, norm2).ratio()
    
    # Content word similarity (more important)
    words1 = set(get_content_words(seg1.text))
    words2 = set(get_content_words(seg2.text))
    
    if not words1 or not words2:
        return basic_score
    
    # Jaccard similarity on content words
    intersection = len(words1 & words2)
    union = len(words1 | words2)
    word_score = intersection / union if union > 0 else 0
    
    # Weighted average (favor word matching over exact character matching)
    return (basic_score * 0.3) + (word_score * 0.7)


def find_clip_in_master_improved(
    master: List[TranscriptSegment],
    clip: List[TranscriptSegment],
    similarity_threshold: float = 0.4,  # LOWER default threshold
    debug: bool = True
) -> Optional[Tuple[int, int]]:
    """
    Improved matching using normalized text and content word analysis.
    """
    if not clip:
        return None
    
    if debug:
        print(f"   Looking for {len(clip)} clip segments in {len(master)} master segments...")
        print(f"   First clip segment: '{clip[0].text[:60]}...'")
        print(f"   Last clip segment: '{clip[-1].text[:60]}...'")
    
    first_clip = clip[0]
    last_clip = clip[-1]
    
    best_match = None
    best_score = 0
    
    # Try to find the start
    for i in range(len(master)):
        start_score = calculate_segment_similarity(master[i], first_clip)
        
        if start_score < similarity_threshold:
            continue
        
        # Found potential start, now find end
        for j in range(i, min(i + len(clip) * 2, len(master))):  # Allow more flexibility
            end_score = calculate_segment_similarity(master[j], last_clip)
            
            if end_score >= similarity_threshold:
                # Calculate average score across all matched segments
                matched_segments = j - i + 1
                if matched_segments < len(clip) * 0.5:  # Too short
                    continue
                
                combined_score = (start_score + end_score) / 2
                
                if combined_score > best_score:
                    best_score = combined_score
                    best_match = (i, j)
                    if debug:
                        print(f"   Found candidate: master[{i}:{j}] (score: {combined_score:.2f})")
    
    if debug and best_match:
        print(f"   ✅ Best match: master[{best_match[0]}:{best_match[1]}] (score: {best_score:.2f})")
    elif debug:
        print(f"   ⚠️  No match found with threshold {similarity_threshold}")
    
    return best_match


def find_clip_fuzzy_improved(
    master: List[TranscriptSegment],
    clip: List[TranscriptSegment],
    debug: bool = True
) -> Optional[Tuple[int, int]]:
    """
    Multi-strategy fuzzy search with improved text matching.
    """
    if debug:
        print("   Strategy 1: Standard matching (threshold 0.4)...")
    match = find_clip_in_master_improved(master, clip, similarity_threshold=0.4, debug=False)
    if match:
        if debug:
            print(f"   ✅ Strategy 1 succeeded!")
        return match
    
    if debug:
        print("   Strategy 2: Lower threshold (0.3)...")
    match = find_clip_in_master_improved(master, clip, similarity_threshold=0.3, debug=False)
    if match:
        if debug:
            print(f"   ✅ Strategy 2 succeeded!")
        return match
    
    if debug:
        print("   Strategy 3: Very low threshold (0.2)...")
    match = find_clip_in_master_improved(master, clip, similarity_threshold=0.2, debug=False)
    if match:
        if debug:
            print(f"   ✅ Strategy 3 succeeded!")
        return match
    
    # Strategy 4: Content word matching
    if debug:
        print("   Strategy 4: Content word matching...")
    
    clip_content_words = []
    for seg in clip:
        clip_content_words.extend(get_content_words(seg.text))
    
    if len(clip_content_words) < 5:
        if debug:
            print("   ⚠️  Not enough content words for strategy 4")
        return None
    
    # Get first and last significant words
    start_words = set(clip_content_words[:5])
    end_words = set(clip_content_words[-5:])
    
    best_match = None
    best_word_overlap = 0
    
    for i in range(len(master)):
        # Check if this could be the start
        master_words = get_content_words(master[i].text)
        start_overlap = len(start_words & set(master_words))
        
        if start_overlap < 2:
            continue
        
        # Look for end
        for j in range(i, min(i + len(clip) * 3, len(master))):
            master_end_words = []
            for k in range(max(j-2, i), j+1):
                if k < len(master):
                    master_end_words.extend(get_content_words(master[k].text))
            
            end_overlap = len(end_words & set(master_end_words))
            total_overlap = start_overlap + end_overlap
            
            if total_overlap > best_word_overlap:
                best_word_overlap = total_overlap
                best_match = (i, j)
    
    if best_match and best_word_overlap >= 4:
        if debug:
            print(f"   ✅ Strategy 4 succeeded! (word overlap: {best_word_overlap})")
        return best_match
    
    if debug:
        print("   ❌ All strategies failed")
        print("\n   🔍 DEBUG: Showing first few clip segments for manual inspection:")
        for i, seg in enumerate(clip[:3]):
            print(f"      Clip[{i}]: '{seg.text}'")
        print("\n   🔍 DEBUG: Searching master for similar text...")
        
        # Show best partial matches for debugging
        clip_start_normalized = normalize_text(clip[0].text)
        for i in range(min(20, len(master))):
            master_normalized = normalize_text(master[i].text)
            score = SequenceMatcher(None, clip_start_normalized, master_normalized).ratio()
            if score > 0.15:
                print(f"      Master[{i}] (score={score:.2f}): '{master[i].text[:60]}...'")
    
    return None


# ============================================================================
# OUTPUT FORMATTING (unchanged structure, using improved matching)
# ============================================================================

def expand_context(
    master: List[TranscriptSegment],
    start_idx: int,
    end_idx: int,
    lines_before: int = 20,
    lines_after: int = 20
) -> Tuple[int, int]:
    """Expand the context window around the matched clip boundaries."""
    expanded_start = max(0, start_idx - lines_before)
    expanded_end = min(len(master) - 1, end_idx + lines_after)
    
    return expanded_start, expanded_end


def format_comparison_output(
    master: List[TranscriptSegment],
    clip: List[TranscriptSegment],
    match_start: int,
    match_end: int,
    context_start: int,
    context_end: int
) -> str:
    """Generate formatted comparison output."""
    output = []
    
    # Header
    output.append("=" * 80)
    output.append("CLIP BOUNDARY ANALYSIS")
    output.append("=" * 80)
    output.append("")
    
    # Summary
    clip_duration = clip[-1].end - clip[0].start
    context_duration = master[context_end].end - master[context_start].start
    
    output.append(f"📊 Summary:")
    output.append(f"  Clip Duration: {clip_duration:.1f}s ({len(clip)} segments)")
    output.append(f"  Master Match: segments {match_start} to {match_end}")
    output.append(f"  Master Time Range: {master[match_start].start:.1f}s to {master[match_end].end:.1f}s")
    output.append(f"  Context Window: {context_duration:.1f}s ({context_start} to {context_end})")
    output.append("")
    
    # Content comparison
    output.append("─" * 80)
    output.append("FULL CONTEXT WITH CLIP BOUNDARIES")
    output.append("─" * 80)
    
    for i in range(context_start, context_end + 1):
        seg = master[i]
        
        # Mark boundaries
        if i == match_start:
            output.append("╔" + "═" * 78)
            output.append("║ CLIP START (" + f"master segment {i}, timestamp {seg.start:.1f}s)")
            output.append("╠" + "═" * 78)
        
        # Format the line
        prefix = "║ " if match_start <= i <= match_end else "  "
        timestamp = f"[{seg.start:7.2f}s]"
        text = seg.text
        
        output.append(f"{prefix}{timestamp} {text}")
        
        if i == match_end:
            output.append("╚" + "═" * 78)
    
    return "\n".join(output)


def analyze_clip_boundaries(
    master_path: str,
    clip_path: str,
    output_path: Optional[str] = None,
    context_lines: int = 20
):
    """Main analysis function with improved matching."""
    print(f"📂 Loading master transcript: {master_path}")
    
    # Detect format and parse
    if master_path.endswith('.json'):
        master = parse_karaoke_json(master_path)
    else:
        master = parse_transcript_file(master_path)
    
    print(f"   Loaded {len(master)} segments ({master[0].start:.1f}s - {master[-1].end:.1f}s)")
    
    print(f"📂 Loading clip transcript: {clip_path}")
    
    if clip_path.endswith('.json'):
        clip = parse_karaoke_json(clip_path)
    else:
        clip = parse_transcript_file(clip_path)
    
    print(f"   Loaded {len(clip)} segments ({clip[0].start:.1f}s - {clip[-1].end:.1f}s)")
    print("")
    
    # Find match using improved fuzzy matching
    print("🔍 Searching for clip in master transcript (using improved matching)...")
    match = find_clip_fuzzy_improved(master, clip, debug=True)
    
    if not match:
        print("\n❌ Could not find clip in master transcript!")
        print("   This could mean:")
        print("   1. The clips are from a different source video")
        print("   2. The transcription differences are too large")
        print("   3. The clips contain heavily edited/jump-cut content")
        return
    
    match_start, match_end = match
    print(f"\n✅ Found match: master segments {match_start} to {match_end}")
    print(f"   Master time range: {master[match_start].start:.1f}s to {master[match_end].end:.1f}s")
    print("")
    
    # Expand context
    context_start, context_end = expand_context(
        master, match_start, match_end,
        lines_before=context_lines,
        lines_after=context_lines
    )
    
    # Generate output
    output = format_comparison_output(
        master, clip,
        match_start, match_end,
        context_start, context_end
    )
    
    # Print to console
    print(output)
    
    # Save to file if requested
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(output)
        print("")
        print(f"💾 Saved analysis to: {output_path}")
    
    # Generate GPT-friendly summary
    print("")
    print("=" * 80)
    print("GPT-FRIENDLY SUMMARY (copy this to analyze with GPT)")
    print("=" * 80)
    print("")
    
    summary = []
    summary.append("## Clip Boundary Analysis")
    summary.append("")
    summary.append("### What GPT Included:")
    for i in range(match_start, match_end + 1):
        seg = master[i]
        summary.append(f"- [{seg.start:.1f}s] {seg.text}")
    
    summary.append("")
    summary.append("### What Was Available BEFORE (but excluded):")
    for i in range(context_start, match_start):
        seg = master[i]
        summary.append(f"- [{seg.start:.1f}s] {seg.text}")
    
    summary.append("")
    summary.append("### What Was Available AFTER (but excluded):")
    for i in range(match_end + 1, context_end + 1):
        seg = master[i]
        summary.append(f"- [{seg.start:.1f}s] {seg.text}")
    
    print("\n".join(summary))
    
    if output_path:
        summary_path = output_path.replace('.txt', '_summary.md')
        with open(summary_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(summary))
        print("")
        print(f"💾 Saved GPT summary to: {summary_path}")


# ============================================================================
# INTERACTIVE MODE (unchanged)
# ============================================================================

def interactive_mode():
    """Interactive mode with menu."""
    print("=" * 80)
    print("CLIP ANALYZER - All-in-One Tool (IMPROVED)")
    print("=" * 80)
    print("")
    print("What would you like to do?")
    print("  1. Transcribe clips in a directory")
    print("  2. Analyze clip boundaries")
    print("  3. Transcribe AND analyze (full workflow)")
    print("")
    
    choice = input("Enter choice (1-3): ").strip()
    
    if choice == "1":
        # Transcribe only
        job_dir = input("\nEnter job directory path: ").strip().strip('"').strip("'")
        transcribe_job_directory(job_dir)
        
    elif choice == "2":
        # Analyze only
        print("")
        master_path = input("Enter master transcript path (.txt or .json): ").strip().strip('"').strip("'")
        if not Path(master_path).exists():
            print(f"❌ File not found: {master_path}")
            return
        
        clip_path = input("Enter clip transcript path (.txt or .json): ").strip().strip('"').strip("'")
        if not Path(clip_path).exists():
            print(f"❌ File not found: {clip_path}")
            return
        
        context_lines = input("Context lines before/after (default 20): ").strip()
        context_lines = int(context_lines) if context_lines else 20
        
        save_output = input("Save output to file? (y/n, default n): ").strip().lower()
        output_path = None
        
        if save_output == 'y':
            output_path = input("Output file path (default: analysis_output.txt): ").strip()
            output_path = output_path or "analysis_output.txt"
        
        print("")
        analyze_clip_boundaries(master_path, clip_path, output_path, context_lines)
        
    elif choice == "3":
        # Full workflow
        print("")
        job_dir = input("Enter job directory path: ").strip().strip('"').strip("'")
        master_path = input("Enter master transcript path: ").strip().strip('"').strip("'")
        
        if not Path(master_path).exists():
            print(f"❌ Master transcript not found: {master_path}")
            return
        
        # Step 1: Transcribe
        print("\n" + "=" * 80)
        print("STEP 1: TRANSCRIBING CLIPS")
        print("=" * 80)
        transcripts = transcribe_job_directory(job_dir)
        
        if not transcripts:
            print("❌ No transcripts created")
            return
        
        # Step 2: Analyze each
        print("\n" + "=" * 80)
        print("STEP 2: ANALYZING BOUNDARIES")
        print("=" * 80)
        
        for transcript_path in transcripts:
            clip_name = Path(transcript_path).stem.replace('_transcript', '')
            output_path = f"analysis_{clip_name}.txt"
            
            print(f"\n{'='*80}")
            print(f"Analyzing: {clip_name}")
            print(f"{'='*80}\n")
            
            analyze_clip_boundaries(master_path, transcript_path, output_path, context_lines=20)
        
        print("\n" + "=" * 80)
        print("✅ FULL WORKFLOW COMPLETE")
        print("=" * 80)
        
    else:
        print("❌ Invalid choice")


# ============================================================================
# MAIN
# ============================================================================

def main():
    if len(sys.argv) == 1:
        # Interactive mode
        interactive_mode()
        
    elif len(sys.argv) >= 2:
        command = sys.argv[1].lower()
        
        if command == "transcribe" and len(sys.argv) == 3:
            # Transcribe mode
            job_dir = sys.argv[2]
            transcribe_job_directory(job_dir)
            
        elif command == "analyze" and len(sys.argv) == 4:
            # Analyze mode
            master_path = sys.argv[2]
            clip_path = sys.argv[3]
            output_path = f"analysis_{Path(clip_path).stem}.txt"
            analyze_clip_boundaries(master_path, clip_path, output_path)
            
        else:
            print("Usage:")
            print("  Interactive:  python clip_analyzer.py")
            print("  Transcribe:   python clip_analyzer.py transcribe <job_dir>")
            print("  Analyze:      python clip_analyzer.py analyze <master.json> <clip.txt>")
            sys.exit(1)
    else:
        print("Usage:")
        print("  Interactive:  python clip_analyzer.py")
        print("  Transcribe:   python clip_analyzer.py transcribe <job_dir>")
        print("  Analyze:      python clip_analyzer.py analyze <master.json> <clip.txt>")
        sys.exit(1)


if __name__ == "__main__":
    main()