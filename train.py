#!/usr/bin/env python3
"""
train.py - Master Training System Manager

Simple, organized training system for video clip boundary learning.

USAGE:
    python train.py init <video_id>           # Set up new training for a video
    python train.py label <video_id>          # Create audit files for labeling
    python train.py collect <video_id>        # Collect labels from audit files
    python train.py score <video_id>          # Score a recipe against training
    python train.py report <video_id>         # Generate analysis report
    python train.py export-rules <video_id>  # Extract GPT instruction rules
    python train.py list                      # List all videos in training
    python train.py clean <video_id>          # Clean up old files

DIRECTORY STRUCTURE:
    training_data/
        <video_id>/
            video_info.json          # Video metadata
            transcript.json          # Full transcript
            labels.json              # Human-labeled training data
            recipes/
                <job_id>/
                    recipe.json      # Generated recipe
                    scores.json      # Quality scores
                    report.txt       # Analysis report
            audits/
                <timestamp>/         # Audit files for labeling
                    clip01.md
                    clip02.md
            exports/
                gpt_rules.md         # Extracted GPT rules
                
WORKFLOW:
    1. init - Set up training for a video (one-time)
    2. label - Generate audit files from latest recipe
    3. (Human edits audit .md files with correct boundaries)
    4. collect - Gather labels from edited audits
    5. score - Score new recipes against collected labels
    6. report - Generate improvement analysis
    7. export-rules - Extract learned patterns for GPT
"""

import sys
import json
import shutil
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

# ============================================================================
# CONFIGURATION
# ============================================================================

# Root directory for all training data
TRAINING_ROOT = Path("training_data")

# Where to find source files (configure for your setup)
TMP_DIR = Path("tmp")  # Server's tmp directory with recipes
CLIPS_DIR = Path("clips")  # Where transcripts are stored

# ============================================================================
# DIRECTORY STRUCTURE
# ============================================================================

class VideoTrainingDir:
    """Manages directory structure for a specific video."""
    
    def __init__(self, video_id: str):
        self.video_id = video_id
        self.root = TRAINING_ROOT / video_id
        
        # Core directories
        self.recipes = self.root / "recipes"
        self.audits = self.root / "audits"
        self.exports = self.root / "exports"
        
        # Core files
        self.video_info = self.root / "video_info.json"
        self.transcript = self.root / "transcript.json"
        self.labels = self.root / "labels.json"
    
    def create(self):
        """Create directory structure."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.recipes.mkdir(exist_ok=True)
        self.audits.mkdir(exist_ok=True)
        self.exports.mkdir(exist_ok=True)
    
    def exists(self) -> bool:
        """Check if training directory exists."""
        return self.root.exists()
    
    def get_recipe_dir(self, job_id: str) -> Path:
        """Get directory for a specific recipe/job."""
        return self.recipes / job_id
    
    def get_audit_dir(self, timestamp: str = None) -> Path:
        """Get directory for audit files."""
        if timestamp is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return self.audits / timestamp
    
    def list_recipes(self) -> List[str]:
        """List all recipe job IDs."""
        if not self.recipes.exists():
            return []
        return [d.name for d in self.recipes.iterdir() if d.is_dir()]
    
    def get_latest_recipe(self) -> Optional[Path]:
        """Get most recent recipe."""
        recipes = self.list_recipes()
        if not recipes:
            return None
        # Sort by modification time
        recipe_dirs = [self.recipes / r for r in recipes]
        return max(recipe_dirs, key=lambda p: p.stat().st_mtime)


# ============================================================================
# COMMAND IMPLEMENTATIONS
# ============================================================================

def cmd_init(video_id: str, transcript_path: str = None, video_url: str = None):
    """Initialize training for a new video."""
    
    print(f"🎬 Initializing training for video: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    if vdir.exists():
        print(f"⚠️  Training already exists for {video_id}")
        response = input("Overwrite? (y/N): ")
        if response.lower() != 'y':
            print("Aborted.")
            return
    
    # Create structure
    vdir.create()
    print(f"✓ Created directory structure: {vdir.root}")
    
    # Copy transcript if provided
    if transcript_path:
        transcript_src = Path(transcript_path)
        if transcript_src.exists():
            shutil.copy(transcript_src, vdir.transcript)
            print(f"✓ Copied transcript: {transcript_src.name}")
        else:
            print(f"⚠️  Transcript not found: {transcript_path}")
    else:
        # Try to find in clips directory
        karaoke_path = CLIPS_DIR / f"{video_id}_karaoke.json"
        if karaoke_path.exists():
            shutil.copy(karaoke_path, vdir.transcript)
            print(f"✓ Found and copied transcript: {karaoke_path.name}")
        else:
            print(f"⚠️  No transcript found. You'll need to add it manually.")
    
    # Create video info
    video_info = {
        "video_id": video_id,
        "video_url": video_url or f"https://youtube.com/watch?v={video_id}",
        "created_at": datetime.now().isoformat(),
        "total_labels": 0,
        "total_recipes_scored": 0
    }
    
    with open(vdir.video_info, 'w', encoding='utf-8') as f:
        json.dump(video_info, f, indent=2)
    
    print(f"✓ Created video info")
    
    # Create empty labels file
    labels_data = {
        "video_id": video_id,
        "format_version": "2.0",
        "labels": []
    }
    
    with open(vdir.labels, 'w', encoding='utf-8') as f:
        json.dump(labels_data, f, indent=2)
    
    print(f"✓ Created labels file")
    
    print("\n" + "="*60)
    print("✅ Initialization complete!")
    print("\nNext steps:")
    print(f"  1. Generate a recipe for {video_id} using your clip server")
    print(f"  2. Run: python train.py label {video_id}")
    print(f"  3. Edit audit files in: {vdir.audits}")
    print(f"  4. Run: python train.py collect {video_id}")
    print("="*60)


def cmd_label(video_id: str, recipe_path: str = None):
    """Generate audit files for human labeling."""
    
    print(f"📝 Generating audit files for: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    if not vdir.exists():
        print(f"❌ No training data for {video_id}")
        print(f"   Run: python train.py init {video_id}")
        return
    
    # Find recipe
    if recipe_path:
        recipe_file = Path(recipe_path)
    else:
        # Find latest recipe in tmp
        latest = vdir.get_latest_recipe()
        if latest:
            recipe_file = latest / "recipe.json"
        else:
            # Try to find in tmp
            recipes = list(TMP_DIR.glob("**/postprocess_manifest.json"))
            if not recipes:
                print("❌ No recipe found")
                print("   Provide recipe path: python train.py label <video_id> <recipe_path>")
                return
            recipe_file = max(recipes, key=lambda p: p.stat().st_mtime)
    
    if not recipe_file.exists():
        print(f"❌ Recipe not found: {recipe_file}")
        return
    
    print(f"✓ Using recipe: {recipe_file}")
    
    # Load recipe
    with open(recipe_file, 'r') as f:
        recipe = json.load(f)
    
    # Load transcript
    if not vdir.transcript.exists():
        print(f"❌ No transcript found: {vdir.transcript}")
        return
    
    with open(vdir.transcript, 'r') as f:
        transcript = json.load(f)
    
    print(f"✓ Loaded transcript: {len(transcript.get('segments', []))} segments")
    
    # Create audit directory
    audit_dir = vdir.get_audit_dir()
    audit_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate audit files
    clips = recipe.get('clips', [])
    if isinstance(recipe, dict) and 'recipe' in recipe:
        clips = recipe['recipe'].get('clips', [])
    
    context_window = 40.0  # seconds before/after
    
    for clip in clips:
        clip_id = clip.get('id', 'unknown')
        start = clip.get('start', 0)
        end = clip.get('end', 0)
        
        audit_file = audit_dir / f"{clip_id}.md"
        
        with open(audit_file, 'w', encoding='utf-8') as f:
            f.write(f"# Audit: {clip_id}\n\n")
            f.write(f"**Video:** {video_id}\n")
            f.write(f"**Detected boundary:** {start:.2f}s - {end:.2f}s\n")
            f.write(f"**Duration:** {end - start:.1f}s\n\n")
            f.write("---\n\n")
            
            # Context before
            f.write("## Context Before (40s)\n\n")
            context_start = max(0, start - context_window)
            for seg in transcript.get('segments', []):
                for word in seg.get('words', []):
                    w_start = word.get('start', 0)
                    w_end = word.get('end', 0)
                    w_text = word.get('word', '')
                    
                    if context_start <= w_start < start:
                        marker = "🟫" if w_start < start - 20 else "🟨"
                        f.write(f"{marker} [{w_start:.2f}] {w_text} ")
                f.write("\n")
            
            # Inside clip
            f.write("\n## Inside Clip Window\n\n")
            for seg in transcript.get('segments', []):
                for word in seg.get('words', []):
                    w_start = word.get('start', 0)
                    w_text = word.get('word', '')
                    
                    if start <= w_start <= end:
                        f.write(f"🟩 [{w_start:.2f}] {w_text} ")
                f.write("\n")
            
            # Context after
            f.write("\n## Context After (40s)\n\n")
            context_end = end + context_window
            for seg in transcript.get('segments', []):
                for word in seg.get('words', []):
                    w_start = word.get('start', 0)
                    w_text = word.get('word', '')
                    
                    if end < w_start <= context_end:
                        marker = "🟨" if w_start < end + 20 else "🟫"
                        f.write(f"{marker} [{w_start:.2f}] {w_text} ")
                f.write("\n")
            
            # Label template
            f.write("\n---\n\n")
            f.write("## Your Labels\n\n")
            f.write("**Decision:** [keep | adjust | skip]\n\n")
            f.write("**Corrected boundaries:**\n")
            f.write(f"- Start: {start:.2f}s  (adjust if needed)\n")
            f.write(f"- End: {end:.2f}s    (adjust if needed)\n\n")
            f.write("**Reason for adjustment:**\n")
            f.write("(Explain why you changed the boundaries, or why they're correct)\n\n")
            f.write("**Topic keywords:**\n")
            f.write("(List 3-5 keywords that define this segment's topic)\n\n")
        
        print(f"  ✓ Created audit: {clip_id}.md")
    
    print(f"\n✅ Generated {len(clips)} audit files")
    print(f"\nLocation: {audit_dir}")
    print("\nNext steps:")
    print(f"  1. Edit the .md files in {audit_dir}")
    print(f"  2. Fill in corrected boundaries and reasons")
    print(f"  3. Run: python train.py collect {video_id}")
    print("="*60)


def cmd_collect(video_id: str, audit_timestamp: str = None):
    """Collect labels from edited audit files."""
    
    print(f"📥 Collecting labels for: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    if not vdir.exists():
        print(f"❌ No training data for {video_id}")
        return
    
    # Find audit directory
    if audit_timestamp:
        audit_dir = vdir.audits / audit_timestamp
    else:
        # Get most recent
        audit_dirs = [d for d in vdir.audits.iterdir() if d.is_dir()]
        if not audit_dirs:
            print("❌ No audit files found")
            print(f"   Run: python train.py label {video_id}")
            return
        audit_dir = max(audit_dirs, key=lambda p: p.stat().st_mtime)
    
    if not audit_dir.exists():
        print(f"❌ Audit directory not found: {audit_dir}")
        return
    
    print(f"✓ Using audits from: {audit_dir.name}")
    
    # Parse audit files
    audit_files = list(audit_dir.glob("*.md"))
    labels = []
    
    for audit_file in audit_files:
        with open(audit_file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Extract fields
        import re
        
        decision = re.search(r'\*\*Decision:\*\*\s*\[?(\w+)\]?', content)
        start = re.search(r'-\s*Start:\s*([\d.]+)', content)
        end = re.search(r'-\s*End:\s*([\d.]+)', content)
        reason = re.search(r'\*\*Reason for adjustment:\*\*\s*\n(.+?)(?=\n\*\*|$)', content, re.DOTALL)
        keywords = re.search(r'\*\*Topic keywords:\*\*\s*\n(.+?)(?=\n\*\*|$)', content, re.DOTALL)
        
        if not (decision and start and end):
            print(f"  ⚠️  Skipping {audit_file.name}: incomplete labels")
            continue
        
        label = {
            "clip_id": audit_file.stem,
            "decision": decision.group(1).lower(),
            "time_range": [float(start.group(1)), float(end.group(1))],
            "reason": reason.group(1).strip() if reason else "",
            "keywords": [k.strip() for k in keywords.group(1).split(',') if k.strip()] if keywords else [],
            "labeled_at": audit_dir.name,
            "audit_file": str(audit_file.relative_to(vdir.root))
        }
        
        # Only keep keep/adjust decisions
        if label['decision'] in ('keep', 'adjust'):
            labels.append(label)
            print(f"  ✓ Collected: {audit_file.name} ({label['decision']})")
        else:
            print(f"  ⊘ Skipped: {audit_file.name} ({label['decision']})")
    
    if not labels:
        print("\n❌ No valid labels collected")
        return
    
    # Load existing labels
    if vdir.labels.exists():
        with open(vdir.labels, 'r') as f:
            labels_data = json.load(f)
    else:
        labels_data = {
            "video_id": video_id,
            "format_version": "2.0",
            "labels": []
        }
    
    # Add new labels
    existing_count = len(labels_data['labels'])
    labels_data['labels'].extend(labels)
    labels_data['last_updated'] = datetime.now().isoformat()
    labels_data['total_labels'] = len(labels_data['labels'])
    
    # Save
    with open(vdir.labels, 'w', encoding='utf-8') as f:
        json.dump(labels_data, f, indent=2)
    
    print(f"\n✅ Collected {len(labels)} new labels")
    print(f"   Total labels: {existing_count} → {len(labels_data['labels'])}")
    print(f"\nSaved to: {vdir.labels}")
    print("\nNext steps:")
    print(f"  1. Generate a new recipe for {video_id}")
    print(f"  2. Run: python train.py score {video_id} <recipe_path>")
    print("="*60)


def cmd_score(video_id: str, recipe_path: str = None):
    """Score a recipe against training labels."""
    
    print(f"📊 Scoring recipe for: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    if not vdir.exists():
        print(f"❌ No training data for {video_id}")
        return
    
    # Load labels
    if not vdir.labels.exists():
        print(f"❌ No labels found")
        print(f"   Run: python train.py collect {video_id}")
        return
    
    with open(vdir.labels, 'r') as f:
        labels_data = json.load(f)
    
    labels = labels_data.get('labels', [])
    print(f"✓ Loaded {len(labels)} training labels")
    
    # Find recipe
    if recipe_path:
        recipe_file = Path(recipe_path)
    else:
        latest = vdir.get_latest_recipe()
        if latest:
            recipe_file = latest / "recipe.json"
        else:
            recipes = list(TMP_DIR.glob("**/postprocess_manifest.json"))
            if not recipes:
                print("❌ No recipe found")
                return
            recipe_file = max(recipes, key=lambda p: p.stat().st_mtime)
    
    if not recipe_file.exists():
        print(f"❌ Recipe not found: {recipe_file}")
        return
    
    print(f"✓ Using recipe: {recipe_file}")
    
    # Load recipe
    with open(recipe_file, 'r') as f:
        recipe = json.load(f)
    
    # Extract job ID from path
    if 'job_id' in recipe:
        job_id = recipe['job_id']
    else:
        job_id = recipe_file.parent.name
    
    # Create recipe directory
    recipe_dir = vdir.get_recipe_dir(job_id)
    recipe_dir.mkdir(parents=True, exist_ok=True)
    
    # Copy recipe
    shutil.copy(recipe_file, recipe_dir / "recipe.json")
    
    # Extract clips
    clips = recipe.get('clips', [])
    if isinstance(recipe, dict) and 'recipe' in recipe:
        clips = recipe['recipe'].get('clips', [])
    
    print(f"✓ Recipe has {len(clips)} clips")
    
    # Score each clip
    scores = []
    matches = 0
    
    for clip in clips:
        clip_id = clip.get('id', 'unknown')
        start = clip.get('start', 0)
        end = clip.get('end', 0)
        duration = end - start
        
        # Find matching label by timestamp overlap
        best_match = None
        best_overlap = 0
        
        for label in labels:
            l_start, l_end = label['time_range']
            
            overlap_start = max(start, l_start)
            overlap_end = min(end, l_end)
            overlap = max(0, overlap_end - overlap_start)
            overlap_ratio = overlap / duration if duration > 0 else 0
            
            if overlap_ratio > best_overlap:
                best_overlap = overlap_ratio
                best_match = label
        
        # Calculate score
        if best_match and best_overlap >= 0.3:
            matches += 1
            score = 0.5
            issues = []
            
            l_start, l_end = best_match['time_range']
            
            # Check start boundary
            start_diff = abs(start - l_start)
            if start_diff < 5:
                score += 0.2
                issues.append("✓ good start")
            elif start > l_start:
                score -= 0.1
                issues.append(f"✗ started {start_diff:.1f}s late")
            else:
                issues.append(f"~ started {start_diff:.1f}s early")
            
            # Check end boundary
            end_diff = abs(end - l_end)
            if end_diff < 5:
                score += 0.2
                issues.append("✓ good end")
            elif end < l_end:
                score -= 0.1
                issues.append(f"✗ ended {end_diff:.1f}s early")
            else:
                issues.append(f"~ ended {end_diff:.1f}s late")
            
            # Overlap bonus
            if best_overlap > 0.8:
                score += 0.1
                issues.append("✓ high overlap")
            
            score = max(0, min(1, score))
            explanation = "; ".join(issues)
        else:
            score = 0.5
            explanation = "no training match"
        
        scores.append({
            "clip_id": clip_id,
            "start": start,
            "end": end,
            "duration": round(duration, 1),
            "score": round(score, 3),
            "has_match": best_match is not None and best_overlap >= 0.3,
            "overlap": round(best_overlap, 2) if best_match else 0,
            "explanation": explanation
        })
        
        status = "✓" if best_match and best_overlap >= 0.3 else "○"
        print(f"  {status} {clip_id}: {score:.3f} - {explanation}")
    
    # Calculate metrics
    avg_score = sum(s['score'] for s in scores) / len(scores) if scores else 0
    match_rate = matches / len(scores) if scores else 0
    
    # Save scores
    scores_data = {
        "video_id": video_id,
        "job_id": job_id,
        "scored_at": datetime.now().isoformat(),
        "metrics": {
            "total_clips": len(scores),
            "matches": matches,
            "match_rate": round(match_rate, 3),
            "average_score": round(avg_score, 3)
        },
        "clips": scores
    }
    
    scores_file = recipe_dir / "scores.json"
    with open(scores_file, 'w', encoding='utf-8') as f:
        json.dump(scores_data, f, indent=2)
    
    print(f"\n{'='*60}")
    print(f"📊 RESULTS")
    print(f"{'='*60}")
    print(f"Match rate:    {match_rate:.1%} ({matches}/{len(scores)})")
    print(f"Average score: {avg_score:.3f}")
    print(f"\nSaved to: {scores_file}")
    
    # Assessment
    if avg_score >= 0.7:
        print("\n✅ Excellent! Boundary detection is working well.")
    elif avg_score >= 0.6:
        print("\n⚠️  Good, but room for improvement.")
    else:
        print("\n❌ Poor scores. Review GPT instructions and add more training data.")
    
    print(f"\nNext steps:")
    print(f"  - Run: python train.py report {video_id}")
    print(f"  - Run: python train.py export-rules {video_id}")
    print("="*60)


def cmd_report(video_id: str):
    """Generate detailed analysis report."""
    
    print(f"📈 Generating report for: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    # Find all scored recipes
    recipe_ids = vdir.list_recipes()
    if not recipe_ids:
        print("❌ No scored recipes found")
        return
    
    print(f"✓ Found {len(recipe_ids)} recipes\n")
    
    # Load all scores
    all_scores = []
    for rid in recipe_ids:
        scores_file = vdir.get_recipe_dir(rid) / "scores.json"
        if scores_file.exists():
            with open(scores_file, 'r') as f:
                data = json.load(f)
                all_scores.append(data)
    
    if not all_scores:
        print("❌ No scores found")
        return
    
    # Sort by date
    all_scores.sort(key=lambda x: x.get('scored_at', ''))
    
    # Generate report
    report_lines = []
    report_lines.append("="*60)
    report_lines.append(f"TRAINING REPORT: {video_id}")
    report_lines.append("="*60)
    report_lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    # Progress over time
    report_lines.append("📊 PROGRESS OVER TIME\n")
    report_lines.append(f"{'Recipe':<15} {'Date':<12} {'Clips':<6} {'Matches':<8} {'Avg Score':<10}")
    report_lines.append("-"*60)
    
    for data in all_scores:
        metrics = data['metrics']
        date = data['scored_at'][:10]
        report_lines.append(
            f"{data['job_id']:<15} {date:<12} {metrics['total_clips']:<6} "
            f"{metrics['match_rate']:.1%}   {metrics['average_score']:<10.3f}"
        )
    
    # Latest results
    latest = all_scores[-1]
    report_lines.append("\n" + "="*60)
    report_lines.append("📋 LATEST RESULTS")
    report_lines.append("="*60)
    report_lines.append(f"Job ID: {latest['job_id']}")
    report_lines.append(f"Scored: {latest['scored_at'][:19]}")
    report_lines.append(f"\nMetrics:")
    report_lines.append(f"  Total clips:   {latest['metrics']['total_clips']}")
    report_lines.append(f"  Matches:       {latest['metrics']['matches']}")
    report_lines.append(f"  Match rate:    {latest['metrics']['match_rate']:.1%}")
    report_lines.append(f"  Average score: {latest['metrics']['average_score']:.3f}")
    
    # Clip breakdown
    report_lines.append("\n📌 CLIP BREAKDOWN\n")
    for clip in latest['clips']:
        status = "✓" if clip['has_match'] else "○"
        report_lines.append(
            f"{status} {clip['clip_id']:<10} {clip['score']:.3f}  {clip['explanation']}"
        )
    
    # Recommendations
    report_lines.append("\n" + "="*60)
    report_lines.append("💡 RECOMMENDATIONS")
    report_lines.append("="*60)
    
    avg_score = latest['metrics']['average_score']
    match_rate = latest['metrics']['match_rate']
    
    if avg_score < 0.6:
        report_lines.append("\n⚠️  Low scores detected:")
        report_lines.append("  1. Review GPT instructions - ensure look-back rules are followed")
        report_lines.append("  2. Add more training labels for problem topics")
        report_lines.append("  3. Run: python train.py export-rules <video_id>")
    
    if match_rate < 0.5:
        report_lines.append("\n⚠️  Low match rate:")
        report_lines.append("  1. Recipe may be selecting untrained regions")
        report_lines.append("  2. Add labels for these new clips")
        report_lines.append("  3. Run: python train.py label <video_id>")
    
    if avg_score >= 0.7 and match_rate >= 0.7:
        report_lines.append("\n✅ System performing well!")
        report_lines.append("  - Continue monitoring on new videos")
        report_lines.append("  - Consider expanding to new topics")
    
    report_lines.append("\n" + "="*60)
    
    # Print to console
    report_text = "\n".join(report_lines)
    print(report_text)
    
    # Save to file
    report_file = vdir.get_recipe_dir(latest['job_id']) / "report.txt"
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report_text)
    
    print(f"\nSaved to: {report_file}")
    print("="*60)


def cmd_export_rules(video_id: str):
    """Export learned rules for GPT instructions."""
    
    print(f"📤 Exporting GPT rules for: {video_id}")
    print("="*60)
    
    vdir = VideoTrainingDir(video_id)
    
    if not vdir.labels.exists():
        print("❌ No labels found")
        return
    
    with open(vdir.labels, 'r') as f:
        labels_data = json.load(f)
    
    labels = labels_data.get('labels', [])
    print(f"✓ Loaded {len(labels)} labels")
    
    # Analyze patterns across ALL labels to find generic rules
    all_keywords = []
    topic_groups = {}
    start_expansions = []
    end_expansions = []
    
    for label in labels:
        keywords = label.get('keywords', [])
        all_keywords.extend(keywords)
        reason = label.get('reason', '').lower()
        
        # Detect if boundaries were adjusted
        if 'started' in reason or 'began' in reason or 'moved back' in reason:
            # Try to extract how much expansion was needed
            import re
            numbers = re.findall(r'(\d+)\s*(?:s|sec|second)', reason)
            if numbers:
                start_expansions.append(float(numbers[0]))
        
        if 'extended' in reason or 'ended' in reason or 'complete' in reason:
            numbers = re.findall(r'(\d+)\s*(?:s|sec|second)', reason)
            if numbers:
                end_expansions.append(float(numbers[0]))
        
        # Group by first keyword (topic)
        if keywords:
            topic = keywords[0].lower()
            if topic not in topic_groups:
                topic_groups[topic] = []
            topic_groups[topic].append(label)
    
    # Calculate generic statistics
    avg_start_expansion = sum(start_expansions) / len(start_expansions) if start_expansions else 0
    avg_end_expansion = sum(end_expansions) / len(end_expansions) if end_expansions else 0
    
    # Count keyword frequency
    from collections import Counter
    keyword_freq = Counter(all_keywords)
    
    # Generate GENERIC rules
    rules = []
    rules.append(f"# Learned Boundary Rules\n")
    rules.append(f"*Extracted from {len(labels)} human-labeled examples*\n")
    rules.append(f"*Source: {video_id} (patterns apply to all videos)*\n")
    rules.append(f"*Generated: {datetime.now().strftime('%Y-%m-%d')}*\n\n")
    rules.append("---\n\n")
    
    # Generic pattern #1: Look-back distance
    if avg_start_expansion > 5:
        rules.append(f"## 🎯 Rule 1: Context Look-Back\n\n")
        rules.append(f"**Pattern detected:** {len(start_expansions)} clips needed start expansion\n")
        rules.append(f"**Average expansion:** {avg_start_expansion:.0f} seconds\n\n")
        rules.append(f"**Generic Rule:**\n")
        rules.append(f"```\n")
        rules.append(f"ALWAYS look back {int(avg_start_expansion)}-{int(avg_start_expansion + 20)}s from detected boundary:\n")
        rules.append(f"1. Read dialogue lines before the boundary\n")
        rules.append(f"2. Check if topic keywords appear earlier\n")
        rules.append(f"3. If keywords match clip topic, expand start to include them\n")
        rules.append(f"4. Stop when you see unrelated topic keywords\n")
        rules.append(f"```\n\n")
        rules.append(f"**Why:** Boundary detection finds pauses, not topic starts. Topics often begin {int(avg_start_expansion)}s before the pause.\n\n")
        rules.append(f"---\n\n")
    
    # Generic pattern #2: Sentence completion
    if avg_end_expansion > 2:
        rules.append(f"## 🎯 Rule 2: Sentence Completion\n\n")
        rules.append(f"**Pattern detected:** {len(end_expansions)} clips needed end expansion\n")
        rules.append(f"**Average extension:** {avg_end_expansion:.0f} seconds\n\n")
        rules.append(f"**Generic Rule:**\n")
        rules.append(f"```\n")
        rules.append(f"Check the last word in clip:\n")
        rules.append(f"- If incomplete (no punctuation), extend {int(avg_end_expansion)}-{int(avg_end_expansion + 5)}s\n")
        rules.append(f"- Look for sentence-ending punctuation (. ! ?)\n")
        rules.append(f"- Ensure complete thought, not mid-sentence cut\n")
        rules.append(f"```\n\n")
        rules.append(f"**Why:** Clips should end at natural sentence boundaries, not mid-word or mid-sentence.\n\n")
        rules.append(f"---\n\n")
    
    # Generic pattern #3: Red flags
    rules.append(f"## 🎯 Rule 3: Boundary Red Flags\n\n")
    rules.append(f"**Always check for these indicators of bad boundaries:**\n\n")
    rules.append(f"**Start boundary red flags:**\n")
    rules.append(f"- First word is: 'and', 'but', 'so', 'also', 'because'\n")
    rules.append(f"- Sentence starts with: 'in my mind', 'I think', 'basically'\n")
    rules.append(f"- Missing context: listener would be confused without prior info\n")
    rules.append(f"- No topic introduction: jumps mid-discussion\n\n")
    rules.append(f"**End boundary red flags:**\n")
    rules.append(f"- Last word has no punctuation\n")
    rules.append(f"- Sentence ends with: 'to...', 'that...', 'we need...'\n")
    rules.append(f"- Thought incomplete: listener left hanging\n")
    rules.append(f"- Mid-explanation cut-off\n\n")
    rules.append(f"**Action:** If ANY red flag present, adjust boundary.\n\n")
    rules.append(f"---\n\n")
    
    # Generic pattern #4: Topic-specific keywords (if enough data)
    if len(topic_groups) >= 2:
        rules.append(f"## 🎯 Rule 4: Topic-Specific Keywords\n\n")
        rules.append(f"**Common topics detected:** {len(topic_groups)}\n\n")
        
        # Show top 3-5 most common topics
        topic_counts = [(topic, len(labels)) for topic, labels in topic_groups.items()]
        topic_counts.sort(key=lambda x: x[1], reverse=True)
        
        for topic, count in topic_counts[:5]:
            # Get keywords for this topic
            topic_keywords = []
            for label in topic_groups[topic]:
                topic_keywords.extend(label.get('keywords', []))
            
            top_keywords = [kw for kw, _ in Counter(topic_keywords).most_common(5)]
            
            rules.append(f"**{topic.title()}** ({count} examples)\n")
            rules.append(f"- Keywords: {', '.join(top_keywords)}\n")
            rules.append(f"- Action: When these appear in context before, include them\n\n")
        
        rules.append(f"**Generic principle:** If topic keywords appear {int(avg_start_expansion)}s before boundary, expand to include them.\n\n")
        rules.append(f"---\n\n")
    
    # Generic pattern #5: Universal principles
    rules.append(f"## 🎯 Rule 5: Universal Principles\n\n")
    rules.append(f"**Apply these to ALL clips, regardless of topic:**\n\n")
    rules.append(f"1. **Context over brevity:** Include extra context rather than cutting it short\n")
    rules.append(f"2. **Complete thoughts:** Never start or end mid-sentence\n")
    rules.append(f"3. **Topic boundaries:** Stop expansion when different topic starts\n")
    rules.append(f"4. **Natural flow:** Clip should make sense without prior knowledge\n")
    rules.append(f"5. **Keyword matching:** Related terms appearing before/after suggest expansion needed\n\n")
    rules.append(f"---\n\n")
    
    # Statistics summary
    rules.append(f"## 📊 Training Statistics\n\n")
    rules.append(f"- Total labels analyzed: {len(labels)}\n")
    rules.append(f"- Clips needing start expansion: {len(start_expansions)} ({len(start_expansions)/len(labels)*100:.0f}%)\n")
    rules.append(f"- Clips needing end expansion: {len(end_expansions)} ({len(end_expansions)/len(labels)*100:.0f}%)\n")
    rules.append(f"- Average start look-back: {avg_start_expansion:.0f}s\n")
    rules.append(f"- Average end extension: {avg_end_expansion:.0f}s\n")
    rules.append(f"- Unique topics: {len(topic_groups)}\n")
    rules.append(f"- Most common keywords: {', '.join(kw for kw, _ in keyword_freq.most_common(10))}\n\n")
    rules.append(f"---\n\n")
    
    # Implementation guide
    rules.append(f"## 💡 How to Apply These Rules\n\n")
    rules.append(f"**Add to your main_instructions.md:**\n\n")
    rules.append(f"```markdown\n")
    rules.append(f"### Boundary Validation Rules (Learned from Training Data)\n\n")
    rules.append(f"Before finalizing ANY clip boundary:\n\n")
    rules.append(f"1. Look back {int(avg_start_expansion)}-{int(avg_start_expansion + 20)}s for topic keywords\n")
    rules.append(f"2. Check for start red flags (and, but, so, mid-sentence)\n")
    rules.append(f"3. Check for end red flags (incomplete sentence, no punctuation)\n")
    rules.append(f"4. Extend end by {int(avg_end_expansion)}-{int(avg_end_expansion + 5)}s if sentence incomplete\n")
    rules.append(f"5. Verify clip makes sense without prior context\n")
    rules.append(f"```\n\n")
    rules.append(f"These rules are **generic** and apply to all videos, not just {video_id}.\n\n")
    rules.append(f"---\n\n")
    
    rules_text = "".join(rules)
    
    # Save
    rules_file = vdir.exports / "gpt_rules.md"
    vdir.exports.mkdir(exist_ok=True)
    
    with open(rules_file, 'w', encoding='utf-8') as f:
        f.write(rules_text)
    
    print(rules_text)
    print(f"✅ Exported GENERIC rules to: {rules_file}")
    print("\n💡 These rules are generic and can be applied to ALL videos!")
    print("   Add the 'Boundary Validation Rules' section to your main_instructions.md")
    print("="*60)


def cmd_list():
    """List all videos in training system."""
    
    print("📚 Training Videos")
    print("="*60)
    
    if not TRAINING_ROOT.exists():
        print("No training data found.")
        return
    
    video_dirs = [d for d in TRAINING_ROOT.iterdir() if d.is_dir()]
    
    if not video_dirs:
        print("No videos in training system.")
        return
    
    for vdir_path in sorted(video_dirs):
        video_id = vdir_path.name
        vdir = VideoTrainingDir(video_id)
        
        # Load info
        if vdir.video_info.exists():
            with open(vdir.video_info, 'r') as f:
                info = json.load(f)
        else:
            info = {}
        
        # Count labels
        label_count = 0
        if vdir.labels.exists():
            with open(vdir.labels, 'r') as f:
                label_data = json.load(f)
                label_count = len(label_data.get('labels', []))
        
        # Count recipes
        recipe_count = len(vdir.list_recipes())
        
        print(f"\n{video_id}")
        print(f"  Labels: {label_count}")
        print(f"  Recipes scored: {recipe_count}")
        if 'created_at' in info:
            print(f"  Created: {info['created_at'][:10]}")
    
    print("\n" + "="*60)


def cmd_clean(video_id: str):
    """Clean up old files for a video."""
    
    print(f"🧹 Cleaning training data for: {video_id}")
    
    vdir = VideoTrainingDir(video_id)
    
    if not vdir.exists():
        print(f"❌ No training data for {video_id}")
        return
    
    print(f"\nThis will delete ALL training data for {video_id}")
    print(f"Location: {vdir.root}")
    
    response = input("\nAre you sure? (type 'yes' to confirm): ")
    
    if response.lower() == 'yes':
        shutil.rmtree(vdir.root)
        print(f"\n✅ Deleted training data for {video_id}")
    else:
        print("\nAborted.")


# ============================================================================
# MAIN CLI
# ============================================================================

def print_usage():
    """Print usage information."""
    print(__doc__)


def main():
    if len(sys.argv) < 2:
        print_usage()
        return
    
    command = sys.argv[1]
    
    if command == 'init':
        if len(sys.argv) < 3:
            print("Usage: python train.py init <video_id> [transcript_path] [video_url]")
            return
        video_id = sys.argv[2]
        transcript_path = sys.argv[3] if len(sys.argv) > 3 else None
        video_url = sys.argv[4] if len(sys.argv) > 4 else None
        cmd_init(video_id, transcript_path, video_url)
    
    elif command == 'label':
        if len(sys.argv) < 3:
            print("Usage: python train.py label <video_id> [recipe_path]")
            return
        video_id = sys.argv[2]
        recipe_path = sys.argv[3] if len(sys.argv) > 3 else None
        cmd_label(video_id, recipe_path)
    
    elif command == 'collect':
        if len(sys.argv) < 3:
            print("Usage: python train.py collect <video_id> [audit_timestamp]")
            return
        video_id = sys.argv[2]
        audit_timestamp = sys.argv[3] if len(sys.argv) > 3 else None
        cmd_collect(video_id, audit_timestamp)
    
    elif command == 'score':
        if len(sys.argv) < 3:
            print("Usage: python train.py score <video_id> [recipe_path]")
            return
        video_id = sys.argv[2]
        recipe_path = sys.argv[3] if len(sys.argv) > 3 else None
        cmd_score(video_id, recipe_path)
    
    elif command == 'report':
        if len(sys.argv) < 3:
            print("Usage: python train.py report <video_id>")
            return
        video_id = sys.argv[2]
        cmd_report(video_id)
    
    elif command == 'export-rules':
        if len(sys.argv) < 3:
            print("Usage: python train.py export-rules <video_id>")
            return
        video_id = sys.argv[2]
        cmd_export_rules(video_id)
    
    elif command == 'list':
        cmd_list()
    
    elif command == 'clean':
        if len(sys.argv) < 3:
            print("Usage: python train.py clean <video_id>")
            return
        video_id = sys.argv[2]
        cmd_clean(video_id)
    
    else:
        print(f"Unknown command: {command}\n")
        print_usage()


if __name__ == "__main__":
    main()