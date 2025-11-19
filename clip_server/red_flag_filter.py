"""
Server-Side Red Flag Boundary Filter
=====================================

Problem: GPT consistently selects boundaries that start with red flag words
         despite having validation rules in instructions.

Solution: Filter boundaries on the SERVER before sending to GPT.
          GPT only receives "clean" boundaries that have been pre-validated.

v2.0 UPDATE: Added context-aware whitelisting to prevent false positives
             on valid topic markers like "The last method"

Usage: Add this to boundary_detection.py after boundaries are detected.
"""

import json
import re
from typing import List, Dict, Set, Tuple

# Red flag words that should NEVER start a boundary (unless whitelisted by context)
RED_FLAG_START_WORDS = {
    'and', 'but', 'so', 'or', 'also', 'because',
    'the', 'a', 'an', 'in', 'on', 'at', 'to',
    'for', 'of', 'with', 'from', 'then', 'now',
    'well', 'like', 'just', 'that', 'this'
}

# Whitelist patterns: phrases that are VALID even if they start with a red flag word
# These patterns use regex for flexible matching
WHITELIST_PATTERNS = [
    # Sequential markers (ordinal + method/step/thing/way)
    r'^the (first|second|third|fourth|fifth|last|next|final|other|another) (method|step|thing|way|approach|technique|option|tool)',
    
    # Numbered patterns
    r'^the (number|step) (one|two|three|four|five|\d+)',
    
    # Topic introductions
    r'^the (main|key|important|critical|best|easiest|hardest|quickest) (thing|point|part|step|method|way)',
    
    # Transition phrases
    r'^now (let\'?s|we\'?re|i\'?m|for|the)',
    r'^then (we|you|i|the)',
    
    # Demonstrative + action
    r'^this (is|will|shows|demonstrates|method|approach|technique|tool)',
    r'^that (is|will|shows|demonstrates)',
    
    # Article + specific noun (tools, methods)
    r'^(the|a|an) (file|grinder|blade|tool|equipment|machine|device)',
]

def get_text_at_boundary(transcript_segments: List[Dict], boundary_time: float, word_count: int = 5) -> Tuple[str, str]:
    """
    Get the text at or immediately after a boundary timestamp.
    
    Args:
        transcript_segments: List of transcript segments with words
        boundary_time: The boundary timestamp to check
        word_count: Number of words to retrieve (default 5)
        
    Returns:
        Tuple of (first_word_lowercase, context_text_lowercase)
    """
    # Find the segment that contains or follows this boundary
    for segment in transcript_segments:
        if segment['start'] >= boundary_time - 0.5:  # 0.5s tolerance
            # Get first word
            if 'words' in segment and segment['words']:
                first_word = segment['words'][0]['word'].lower().strip('.,!?;:')
                
                # Get context (first N words)
                context_words = [w['word'] for w in segment['words'][:word_count]]
                context_text = ' '.join(context_words).lower()
                
                return first_word, context_text
            elif 'text' in segment:
                # Fallback: split text if words not available
                words = segment['text'].strip().split()
                if words:
                    first_word = words[0].lower().strip('.,!?;:')
                    context_text = ' '.join(words[:word_count]).lower()
                    return first_word, context_text
    
    return '', ''

def is_whitelisted_pattern(context_text: str) -> bool:
    """
    Check if the context matches any whitelisted pattern.
    
    Args:
        context_text: The text to check (should be lowercase)
        
    Returns:
        True if matches a whitelisted pattern, False otherwise
    """
    for pattern in WHITELIST_PATTERNS:
        if re.search(pattern, context_text, re.IGNORECASE):
            return True
    return False

def filter_red_flag_boundaries(
    boundaries: List[float],
    transcript_segments: List[Dict],
    debug: bool = False
) -> tuple[List[float], Dict]:
    """
    Filter out boundaries that start with red flag words, unless they match whitelisted patterns.
    
    Args:
        boundaries: List of boundary timestamps
        transcript_segments: Transcript data with word timing
        debug: If True, return detailed filtering info
        
    Returns:
        Tuple of (filtered_boundaries, filter_stats)
    """
    clean_boundaries = []
    rejected_boundaries = []
    whitelisted_boundaries = []
    
    for boundary_time in boundaries:
        first_word, context_text = get_text_at_boundary(transcript_segments, boundary_time, word_count=5)
        
        if not first_word:
            # Can't determine first word - keep it (conservative approach)
            clean_boundaries.append(boundary_time)
            continue
        
        # Check if first word is a red flag
        if first_word in RED_FLAG_START_WORDS:
            # Check if context matches a whitelisted pattern
            if is_whitelisted_pattern(context_text):
                clean_boundaries.append(boundary_time)
                whitelisted_boundaries.append({
                    'time': boundary_time,
                    'first_word': first_word,
                    'context': context_text[:50],  # First 50 chars
                    'reason': 'whitelisted_pattern'
                })
                if debug:
                    print(f"✅ WHITELISTED {boundary_time:.2f}s - '{context_text[:50]}...'")
            else:
                rejected_boundaries.append({
                    'time': boundary_time,
                    'first_word': first_word,
                    'context': context_text[:50],
                    'reason': 'red_flag_start'
                })
                if debug:
                    print(f"❌ REJECTED {boundary_time:.2f}s - starts with '{first_word}' (no whitelist match)")
        else:
            clean_boundaries.append(boundary_time)
            if debug:
                print(f"✅ ACCEPTED {boundary_time:.2f}s - starts with '{first_word}'")
    
    stats = {
        'original_count': len(boundaries),
        'filtered_count': len(clean_boundaries),
        'rejected_count': len(rejected_boundaries),
        'whitelisted_count': len(whitelisted_boundaries),
        'rejection_rate': len(rejected_boundaries) / len(boundaries) if boundaries else 0,
        'rejected_boundaries': rejected_boundaries if debug else [],
        'whitelisted_boundaries': whitelisted_boundaries if debug else []
    }
    
    return clean_boundaries, stats


def apply_to_boundary_detection(detector_output: Dict, transcript_file: str) -> Dict:
    """
    Apply red flag filtering to boundary detection output.
    
    Args:
        detector_output: Output from boundary_detection.py
        transcript_file: Path to karaoke JSON file
        
    Returns:
        Updated detector output with filtered boundaries
    """
    # Load transcript
    with open(transcript_file, 'r', encoding='utf-8') as f:
        transcript_data = json.load(f)
    
    segments = transcript_data.get('segments', [])
    
    # Filter boundaries
    original_boundaries = detector_output.get('valid_boundaries', [])
    clean_boundaries, stats = filter_red_flag_boundaries(
        original_boundaries,
        segments,
        debug=True
    )
    
    # Update output
    detector_output['valid_boundaries'] = clean_boundaries
    detector_output['red_flag_filter_applied'] = True
    detector_output['red_flag_filter_stats'] = stats
    
    print(f"\n🚦 RED FLAG FILTER RESULTS:")
    print(f"   Original boundaries: {stats['original_count']}")
    print(f"   After filtering: {stats['filtered_count']}")
    print(f"   Whitelisted (saved): {stats['whitelisted_count']}")
    print(f"   Rejected: {stats['rejected_count']} ({stats['rejection_rate']*100:.1f}%)")
    
    return detector_output


# ============================================================================
# INTEGRATION EXAMPLE FOR boundary_detection.py
# ============================================================================

"""
Add this to boundary_detection.py at the end of detect_boundaries() function:

    # Apply red flag filter
    if filter_red_flags:
        from red_flag_filter import filter_red_flag_boundaries
        clean_boundaries, filter_stats = filter_red_flag_boundaries(
            all_boundaries,
            segments,  # transcript segments with word timing
            debug=True
        )
        all_boundaries = clean_boundaries
        logger.info(f"Red flag filter: {filter_stats['rejected_count']} rejected, "
                   f"{filter_stats['whitelisted_count']} whitelisted")
    
    return {
        "valid_boundaries": all_boundaries,
        "red_flag_filter_applied": filter_red_flags,
        "red_flag_filter_stats": filter_stats if filter_red_flags else {}
    }
"""

# ============================================================================
# TEST SCRIPT
# ============================================================================

if __name__ == "__main__":
    # Test with lawnmower transcript scenarios
    test_boundaries = [82.93, 128.87, 176.27, 208.0]
    
    # Mock transcript segments matching the lawnmower video
    test_segments = [
        {
            'start': 82.93,
            'text': "We're going to look at three different methods to sharpen the blade, starting with a file.",
            'words': [
                {'word': "We're", 'start': 82.93},
                {'word': 'going', 'start': 83.10}
            ]
        },
        {
            'start': 128.87,
            'text': 'The next method we\'ll look at is using a bench grinder to sharpen your blades.',
            'words': [
                {'word': 'The', 'start': 128.87},
                {'word': 'next', 'start': 129.00},
                {'word': 'method', 'start': 129.20}
            ]
        },
        {
            'start': 176.27,
            'text': 'The last method we\'re going to talk about is using a handheld grinder to grind your blades.',
            'words': [
                {'word': 'The', 'start': 176.27},
                {'word': 'last', 'start': 176.40},
                {'word': 'method', 'start': 176.60}
            ]
        },
        {
            'start': 208.0,
            'text': 'The last thing we need to do before we can install the blade back',
            'words': [
                {'word': 'The', 'start': 208.0},
                {'word': 'last', 'start': 208.15},
                {'word': 'thing', 'start': 208.30}
            ]
        }
    ]
    
    print("=" * 80)
    print("TESTING RED FLAG FILTER v2.0 (Context-Aware)")
    print("=" * 80)
    print()
    
    clean, stats = filter_red_flag_boundaries(test_boundaries, test_segments, debug=True)
    
    print()
    print("=" * 80)
    print("✅ Test Results:")
    print(f"   Original boundaries: {len(test_boundaries)}")
    print(f"   After filtering: {len(clean)}")
    print(f"   Whitelisted: {stats['whitelisted_count']}")
    print(f"   Rejected: {stats['rejected_count']}")
    print(f"   Rejection rate: {stats['rejection_rate']*100:.1f}%")
    print()
    print("   Expected: All 4 boundaries should be ACCEPTED")
    print("   - Boundaries 2, 3, 4 start with 'The' but match whitelisted patterns")
    print("=" * 80)