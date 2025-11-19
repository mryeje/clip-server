#!/usr/bin/env python3
"""
Extract generic boundary rules from training_labels.json without full train.py setup.
This creates the GPT instruction patch directly from your human feedback.
"""

import json
import re
from collections import Counter
from pathlib import Path

def analyze_training_labels(labels_file: Path):
    """Analyze training labels and extract generic patterns."""
    
    with open(labels_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Handle both formats
    if 'clips' in data:
        labels = data['clips']
    elif 'labels' in data:
        labels = data['labels']
    else:
        print("❌ Unknown format in training_labels.json")
        return None
    
    # Extract patterns
    start_expansions = []
    end_expansions = []
    all_keywords = []
    red_flag_starts = []
    red_flag_ends = []
    
    for label in labels:
        reason = label.get('reason', '').lower()
        
        # Extract start expansions
        if any(word in reason for word in ['start', 'began', 'moved back', 'looking before', 'lines before']):
            # Try to extract time mentions
            numbers = re.findall(r'(\d+)\s*(?:s|sec|second|line)', reason)
            if numbers:
                start_expansions.append(float(numbers[0]))
            else:
                # Default expansion if mentioned but no number
                start_expansions.append(10.0)
        
        # Extract end expansions
        if any(word in reason for word in ['end', 'extended', 'complete', 'finished']):
            numbers = re.findall(r'(\d+)\s*(?:s|sec|second|line)', reason)
            if numbers:
                end_expansions.append(float(numbers[0]))
            else:
                end_expansions.append(5.0)
        
        # Extract red flag patterns mentioned
        if 'and' in reason or 'connector' in reason:
            red_flag_starts.append('connector_words')
        if 'context' in reason or 'topic' in reason or 'keywords' in reason:
            all_keywords.append('topic_context')
        if 'incomplete' in reason or 'mid-sentence' in reason:
            red_flag_ends.append('incomplete_sentence')
        if 'subject' in reason or 'changing' in reason:
            red_flag_ends.append('topic_change')
    
    # Calculate statistics
    avg_start = sum(start_expansions) / len(start_expansions) if start_expansions else 10
    avg_end = sum(end_expansions) / len(end_expansions) if end_expansions else 5
    
    return {
        'total_labels': len(labels),
        'start_expansion_count': len(start_expansions),
        'avg_start_expansion': avg_start,
        'end_expansion_count': len(end_expansions),
        'avg_end_expansion': avg_end,
        'red_flag_patterns': {
            'starts': Counter(red_flag_starts),
            'ends': Counter(red_flag_ends)
        },
        'keyword_mentions': len(all_keywords)
    }

def generate_gpt_rules(stats, output_file: Path):
    """Generate GPT instruction rules from statistics."""
    
    rules = []
    rules.append("# Boundary Validation Rules (Learned from Human Training)\n\n")
    rules.append(f"*Extracted from {stats['total_labels']} human-labeled clip adjustments*\n")
    rules.append("*These rules are GENERIC and apply to ALL videos*\n\n")
    rules.append("---\n\n")
    
    # Rule 1: Context Look-Back
    if stats['start_expansion_count'] > 0:
        lookback_min = int(stats['avg_start_expansion'])
        lookback_max = lookback_min + 20
        
        rules.append("## 🎯 Rule 1: Context Look-Back\n\n")
        rules.append(f"**Pattern:** {stats['start_expansion_count']} of {stats['total_labels']} clips needed start expansion\n\n")
        rules.append(f"**Average expansion needed:** {stats['avg_start_expansion']:.0f} seconds\n\n")
        rules.append("**ALWAYS do this before finalizing clip start:**\n\n")
        rules.append(f"1. Look back **{lookback_min}-{lookback_max} seconds** from detected boundary\n")
        rules.append("2. Read the dialogue lines BEFORE the boundary\n")
        rules.append("3. Check if **topic keywords** appear in those earlier lines\n")
        rules.append("4. If keywords relate to the clip topic → **EXPAND start** to include them\n")
        rules.append("5. Stop expansion when you see a **different topic** start\n\n")
        rules.append(f"> **Why:** Boundary detection finds pauses, not topic starts. Topics often begin {lookback_min}s before the pause.\n\n")
        rules.append("---\n\n")
    
    # Rule 2: Sentence Completion
    if stats['end_expansion_count'] > 0:
        extend_min = int(stats['avg_end_expansion'])
        extend_max = extend_min + 5
        
        rules.append("## 🎯 Rule 2: Complete Thoughts\n\n")
        rules.append(f"**Pattern:** {stats['end_expansion_count']} of {stats['total_labels']} clips needed end extension\n\n")
        rules.append(f"**Average extension needed:** {stats['avg_end_expansion']:.0f} seconds\n\n")
        rules.append("**Check the last line of every clip:**\n\n")
        rules.append("1. Does the sentence end with punctuation? (. ! ?)\n")
        rules.append(f"2. If NOT → **EXTEND end by {extend_min}-{extend_max} seconds**\n")
        rules.append("3. Look for natural sentence completion\n")
        rules.append("4. Ensure the thought is complete, not cut mid-sentence\n\n")
        rules.append("> **Why:** Professional clips must end at natural sentence boundaries.\n\n")
        rules.append("---\n\n")
    
    # Rule 3: Red Flags
    rules.append("## 🎯 Rule 3: Boundary Red Flags\n\n")
    rules.append("**From human feedback, these are ALWAYS wrong:**\n\n")
    rules.append("### Start Boundary Red Flags:\n")
    rules.append("- ❌ First word is: **'and', 'but', 'so', 'also', 'because'**\n")
    rules.append("- ❌ Starts with: **'in my mind', 'I think', 'basically'**\n")
    rules.append("- ❌ Missing topic context → listener confused\n")
    rules.append("- ❌ Jumps mid-discussion without introduction\n\n")
    rules.append("### End Boundary Red Flags:\n")
    rules.append("- ❌ Last word has **no punctuation**\n")
    rules.append("- ❌ Ends with: **'to...', 'that...', 'we need...'**\n")
    rules.append("- ❌ Thought incomplete → listener left hanging\n")
    rules.append("- ❌ Cut off mid-explanation\n\n")
    rules.append("**Action:** If ANY red flag detected → **ADJUST boundary immediately**\n\n")
    rules.append("---\n\n")
    
    # Rule 4: Universal Principles
    rules.append("## 🎯 Rule 4: Universal Principles\n\n")
    rules.append("**Apply to EVERY clip:**\n\n")
    rules.append("1. **Context over brevity** → Include extra context rather than cutting short\n")
    rules.append("2. **Complete thoughts** → Never start or end mid-sentence\n")
    rules.append("3. **Topic boundaries** → Stop expansion when different topic appears\n")
    rules.append("4. **Natural flow** → Clip must make sense without prior video knowledge\n")
    rules.append("5. **Keyword matching** → Related terms before/after suggest expansion needed\n\n")
    rules.append("---\n\n")
    
    # Implementation summary
    rules.append("## ✅ Quick Reference Checklist\n\n")
    rules.append("**Before finalizing ANY clip boundary:**\n\n")
    rules.append(f"- [ ] Looked back {lookback_min if stats['start_expansion_count'] > 0 else 15}-{lookback_max if stats['start_expansion_count'] > 0 else 35}s for topic keywords?\n")
    rules.append("- [ ] Checked start for red flags (and, but, so, mid-sentence)?\n")
    rules.append("- [ ] Checked end has punctuation and complete thought?\n")
    rules.append(f"- [ ] If incomplete, extended end by {extend_min if stats['end_expansion_count'] > 0 else 5}-{extend_max if stats['end_expansion_count'] > 0 else 10}s?\n")
    rules.append("- [ ] Verified clip makes sense without prior context?\n\n")
    rules.append("---\n\n")
    
    # Statistics
    rules.append("## 📊 Training Statistics\n\n")
    rules.append(f"- **Total labels analyzed:** {stats['total_labels']}\n")
    rules.append(f"- **Clips needing start expansion:** {stats['start_expansion_count']} ({stats['start_expansion_count']/stats['total_labels']*100:.0f}%)\n")
    rules.append(f"- **Clips needing end expansion:** {stats['end_expansion_count']} ({stats['end_expansion_count']/stats['total_labels']*100:.0f}%)\n")
    rules.append(f"- **Average start look-back:** {stats['avg_start_expansion']:.0f}s\n")
    rules.append(f"- **Average end extension:** {stats['avg_end_expansion']:.0f}s\n\n")
    
    rules_text = "".join(rules)
    
    # Save to file
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(rules_text)
    
    return rules_text

def main():
    """Main entry point."""
    
    # Find training_labels.json
    labels_file = Path("training_labels.json")
    
    if not labels_file.exists():
        print("❌ training_labels.json not found!")
        print("   Please run this script from the Clip Server directory")
        return
    
    print("🔍 Analyzing training labels...")
    stats = analyze_training_labels(labels_file)
    
    if not stats:
        return
    
    print(f"\n📊 Found patterns in {stats['total_labels']} labeled clips:")
    print(f"   - {stats['start_expansion_count']} needed start expansion (avg: {stats['avg_start_expansion']:.0f}s)")
    print(f"   - {stats['end_expansion_count']} needed end expansion (avg: {stats['avg_end_expansion']:.0f}s)")
    
    # Generate rules
    output_file = Path("gpt_boundary_rules.md")
    print(f"\n📝 Generating GPT instruction rules...")
    rules_text = generate_gpt_rules(stats, output_file)
    
    print("\n" + "="*60)
    print(rules_text)
    print("="*60)
    print(f"\n✅ Rules saved to: {output_file}")
    print("\n💡 Next steps:")
    print("   1. Review the generated rules above")
    print("   2. Copy the rules into your main_instructions.md")
    print("   3. Add them under a 'Boundary Validation' section")
    print("   4. GPT will then follow these learned patterns!")
    print("="*60)

if __name__ == "__main__":
    main()