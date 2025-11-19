#!/usr/bin/env python3
"""
boundary_detection.py

Detects natural cut boundaries in video transcripts using multiple signals:
1. Prosodic features (pauses, speech rate changes)
2. Speaker changes (via PyAnnote - optional)
3. Visual scene changes (via PySceneDetect)

Designed to integrate with existing clip-server's WhisperX karaoke JSON format.

v3.6 (semantic+speaker/topic refinement)
- Moderator/outro suppression (regex-based)
- Topic coherence gate (lexical Jaccard similarity across the cut)
- Speaker continuity down-weight (optional diarization map)
- Dynamic merge window (wider for weaker candidates)
- Expanded debug logging
"""

import os
import re
import json
import logging
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("clip_server.boundary_detection")


# ------------------------------- Red Flag Filter -------------------------------
# PATCHED VERSION v2.0 - Context-Aware Whitelisting

# Red flag words that should NEVER start a boundary (unless whitelisted by context)
RED_FLAG_START_WORDS = {
    'and', 'but', 'so', 'or', 'also', 'because',
    'the', 'a', 'an', 'in', 'on', 'at', 'to',
    'for', 'of', 'with', 'from', 'then', 'now',
    'well', 'like', 'just', 'that', 'this'
}

# Whitelist patterns: phrases that are VALID even if they start with a red flag word
WHITELIST_PATTERNS = [
    # Sequential markers (ordinal + method/step/thing/way)
    r'^the (first|second|third|fourth|fifth|last|next|final|other|another) (method|step|thing|way|approach|technique|option|tool)',
    
    # Numbered patterns
    r'^the (number|step) (one|two|three|four|five|\d+)',
    
    # Topic introductions
    r'^the (main|key|important|critical|best|easiest|hardest|quickest) (thing|point|part|step|method|way)',
    
    # Transition phrases
    r'^now (let\'s|we\'re|i\'m|for|the)',
    r'^then (we|you|i|the)',
    
    # Demonstrative + action
    r'^this (is|will|shows|demonstrates|method|approach|technique|tool)',
    r'^that (is|will|shows|demonstrates)',
    
    # Article + specific noun (tools, methods)
    r'^(the|a|an) (file|grinder|blade|tool|equipment|machine|device)',
]


def _get_first_word_at_boundary_simple(segments: List[Dict], boundary_time: float) -> str:
    """
    Get ONLY the first word at or immediately after a boundary timestamp.
    
    BACKWARD COMPATIBILITY VERSION for app.py - returns just the word, not context.
    
    Args:
        segments: List of transcript segments with words
        boundary_time: The boundary timestamp to check
        
    Returns:
        The first word (lowercase) or empty string if not found
    """
    # Flatten all words from all segments into a single list
    all_words = []
    for segment in segments:
        if 'words' in segment and segment['words']:
            all_words.extend(segment['words'])
    
    # Find the first word at or after the boundary timestamp
    for word_obj in all_words:
        word_start = word_obj.get('start', 0)
        # Use tight 0.1s tolerance to find exact word at boundary
        if word_start >= boundary_time - 0.1:
            word_text = word_obj.get('word', '').lower().strip('.,!?;:')
            if word_text:  # Only return non-empty words
                return word_text
    
    # Fallback: if words array unavailable, try text-based approach
    for segment in segments:
        if segment.get('start', 0) >= boundary_time - 0.5:
            if 'text' in segment:
                words = segment.get('text', '').strip().split()
                if words:
                    return words[0].lower().strip('.,!?;:')
    
    return ''


def _get_first_word_at_boundary(segments: List[Dict], boundary_time: float, word_count: int = 5) -> Tuple[str, str]:
    """
    Get the first word AND context at or immediately after a boundary timestamp.
    
    v2.0 UPDATE: Now returns both first_word and context_text for whitelist checking
    
    Args:
        segments: List of transcript segments with words
        boundary_time: The boundary timestamp to check
        word_count: Number of words to retrieve for context (default 5)
        
    Returns:
        Tuple of (first_word_lowercase, context_text_lowercase)
    """
    # Flatten all words from all segments into a single list
    all_words = []
    for segment in segments:
        if 'words' in segment and segment['words']:
            all_words.extend(segment['words'])
    
    # Find the first word at or after the boundary timestamp
    first_word = ''
    start_idx = -1
    
    for idx, word_obj in enumerate(all_words):
        word_start = word_obj.get('start', 0)
        # Use tight 0.1s tolerance to find exact word at boundary
        if word_start >= boundary_time - 0.1:
            word_text = word_obj.get('word', '').lower().strip('.,!?;:')
            if word_text:  # Only return non-empty words
                first_word = word_text
                start_idx = idx
                break
    
    # Get context (next N words after first word)
    context_words = []
    if start_idx >= 0:
        for i in range(start_idx, min(start_idx + word_count, len(all_words))):
            word_text = all_words[i].get('word', '').strip('.,!?;:')
            if word_text:
                context_words.append(word_text)
    
    context_text = ' '.join(context_words).lower()
    
    # Fallback: if words array unavailable, try text-based approach
    if not first_word:
        for segment in segments:
            if segment.get('start', 0) >= boundary_time - 0.5:
                if 'text' in segment:
                    words = segment.get('text', '').strip().split()
                    if words:
                        first_word = words[0].lower().strip('.,!?;:')
                        context_text = ' '.join(words[:word_count]).lower()
                        break
    
    return first_word, context_text


def _is_whitelisted_pattern(context_text: str) -> bool:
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


def _filter_red_flag_boundaries(boundaries: List, segments: List[Dict]) -> Tuple[List, Dict]:
    """
    Filter out boundaries that start with red flag words, unless they match whitelisted patterns.
    
    v2.0 UPDATE: Added context-aware whitelisting to prevent false positives
    
    Args:
        boundaries: List of boundary objects (with .timestamp attribute)
        segments: Transcript segments with word timing
        
    Returns:
        Tuple of (filtered_boundaries, filter_stats)
    """
    clean_boundaries = []
    rejected_count = 0
    whitelisted_count = 0
    
    for boundary in boundaries:
        # Get timestamp from boundary object
        boundary_time = getattr(boundary, 'timestamp', 0.0)
        
        first_word, context_text = _get_first_word_at_boundary(segments, boundary_time, word_count=5)
        
        if not first_word:
            # Can't determine first word - keep it (conservative approach)
            clean_boundaries.append(boundary)
            continue
        
        # Check if first word is a red flag
        if first_word in RED_FLAG_START_WORDS:
            # Check if context matches a whitelisted pattern
            if _is_whitelisted_pattern(context_text):
                clean_boundaries.append(boundary)
                whitelisted_count += 1
                logger.debug(f"✅ WHITELISTED {boundary_time:.2f}s - '{context_text[:50]}...'")
            else:
                rejected_count += 1
                logger.debug(f"❌ REJECTED {boundary_time:.2f}s - starts with '{first_word}' (no whitelist match)")
        else:
            clean_boundaries.append(boundary)
            logger.debug(f"✅ ACCEPTED {boundary_time:.2f}s - starts with '{first_word}'")
    
    stats = {
        'original_count': len(boundaries),
        'filtered_count': len(clean_boundaries),
        'rejected_count': rejected_count,
        'whitelisted_count': whitelisted_count,
        'rejection_rate': rejected_count / len(boundaries) if boundaries else 0
    }
    
    return clean_boundaries, stats



# ------------------------------- Data Types -------------------------------

@dataclass
class Boundary:
    """Represents a detected boundary point."""
    timestamp: float
    confidence: float
    signals: List[str] = field(default_factory=list)  # ['prosodic', 'speaker', 'visual']
    note: str = ""                                    # debug annotations

    def __repr__(self):
        sig = ",".join(self.signals)
        return f"Boundary({self.timestamp:.3f}s, conf={self.confidence:.2f}, signals=[{sig}], note={self.note})"


# ---------------------------- Prosody Detection ---------------------------

class ProsodyDetector:
    """Detects prosodic boundaries (pauses, speech rate changes)."""

    def __init__(
        self,
        pause_threshold: float = 0.30,
        rate_change_threshold: float = 1.88,
        min_confidence: float = 0.50
    ):
        self.pause_threshold = pause_threshold
        self.rate_change_threshold = rate_change_threshold
        self.min_confidence = min_confidence

    def detect_boundaries(self, word_timestamps: List[Dict]) -> List[Boundary]:
        """
        Detect prosodic boundaries from word timestamps.

        Args:
            word_timestamps: List of {"word": str, "start": float, "end": float}

        Returns:
            List of Boundary objects
        """
        if not word_timestamps or len(word_timestamps) < 2:
            return []

        boundaries: List[Boundary] = []

        for i in range(len(word_timestamps) - 1):
            current = word_timestamps[i]
            nxt = word_timestamps[i + 1]

            pause = max(0.0, nxt["start"] - current["end"])

            # Look back/ahead windows
            lb = max(0, i - 2)
            la = min(len(word_timestamps), i + 4)

            before_duration = max(0.1, current["end"] - word_timestamps[lb]["start"])
            after_duration = max(0.1, word_timestamps[la - 1]["end"] - nxt["start"])

            before_rate = (i - lb + 1) / before_duration
            after_rate  = (la - i - 1) / after_duration
            denom = max(0.1, (before_rate + after_rate) / 2.0)
            rate_change = abs(before_rate - after_rate) / denom

            confidence = 0.0
            if pause >= self.pause_threshold:
                # Stronger pause increases confidence slightly sublinearly
                confidence += 0.5 + min(0.3, pause / 2.0)
            if rate_change >= self.rate_change_threshold:
                confidence += 0.3

            if confidence >= self.min_confidence:
                boundaries.append(Boundary(
                    timestamp=nxt["start"],  # boundary aligns with next word's start
                    confidence=min(1.0, confidence),
                    signals=["prosodic"]
                ))

        return boundaries


# --------------------------- Speaker Detection ----------------------------

class SpeakerDetector:
    """Detects speaker change boundaries using PyAnnote."""

    def __init__(self, hf_token: Optional[str] = None):
        self.hf_token = hf_token or os.getenv("HF_TOKEN")
        self.pipeline = None

    def _load_pipeline(self):
        """Lazy load PyAnnote pipeline."""
        if self.pipeline is not None:
            return
        if not self.hf_token:
            logger.warning("HF_TOKEN not set. Speaker detection will be skipped.")
            return
        try:
            from pyannote.audio import Pipeline
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self.pipeline = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                use_auth_token=self.hf_token
            )
            self.pipeline.to(torch.device(device))
            logger.info(f"PyAnnote pipeline loaded on {device}")
        except ImportError:
            logger.warning("pyannote.audio not installed. Speaker detection disabled. (pip install pyannote.audio)")
        except Exception as e:
            logger.warning(f"Failed to load speaker detection: {e}")

    def detect_boundaries(self, audio_path: str) -> List[Boundary]:
        """
        Detect speaker change boundaries.

        Args:
            audio_path: Path to audio/video file

        Returns:
            List of Boundary objects at speaker changes
        """
        self._load_pipeline()
        if self.pipeline is None:
            return []
        try:
            diarization = self.pipeline(audio_path)
            boundaries: List[Boundary] = []
            prev_speaker = None
            for turn, _, speaker in diarization.itertracks(yield_label=True):
                if prev_speaker is not None and speaker != prev_speaker:
                    boundaries.append(Boundary(
                        timestamp=float(turn.start),
                        confidence=0.80,
                        signals=["speaker"],
                        note="speaker_change"
                    ))
                prev_speaker = speaker
            logger.info(f"Detected {len(boundaries)} speaker changes")
            return boundaries
        except Exception as e:
            logger.warning(f"Speaker detection failed: {e}")
            return []


# ---------------------------- Scene Detection -----------------------------

class SceneDetector:
    """Detects visual scene changes using PySceneDetect."""

    def __init__(self, threshold: float = 27.0):
        self.threshold = threshold

    def detect_boundaries(self, video_path: str) -> List[Boundary]:
        """
        Detect scene change boundaries.

        Args:
            video_path: Path to video file

        Returns:
            List of Boundary objects at scene changes
        """
        try:
            from scenedetect import detect, ContentDetector
            scene_list = detect(video_path, ContentDetector(threshold=self.threshold))
            boundaries: List[Boundary] = []
            for scene in scene_list:
                boundaries.append(Boundary(
                    timestamp=scene[0].get_seconds(),
                    confidence=0.70,
                    signals=["visual"],
                    note="scene_change"
                ))
            logger.info(f"Detected {len(boundaries)} scene changes")
            return boundaries
        except ImportError:
            logger.warning("scenedetect not installed. Visual detection disabled. (pip install scenedetect[opencv])")
            return []
        except Exception as e:
            logger.warning(f"Scene detection failed: {e}")
            return []


# --------------------------- Helper Functions -----------------------------

_STOPWORDS = {
    "a","an","the","and","or","but","so","because","then","also","to","of","for","on","in","with",
    "it","its","is","are","was","were","be","been","being","that","this","these","those","you","your",
    "i","we","they","he","she","him","her","us","them","as","at","by","from","if","do","does","did",
    "have","has","had","will","would","can","could","should","may","might","not","no","yes"
}

_MODERATOR_REGEX = re.compile(
    r"\b(thank(s| you| everyone)|join us|for tuning in|that wraps|see you next|see you guys|"
    r"for today'?s live|thanks again|appreciate you|subscribe|like and|email us|enter the draw)\b",
    re.IGNORECASE
)

def _normalize_token(tok: str) -> str:
    t = re.sub(r"[^a-z0-9]+", "", tok.lower())
    # crude stem
    for suf in ("ing","ed","es","s"):
        if len(t) > 4 and t.endswith(suf):
            t = t[: -len(suf)]
            break
    return t

def _content_words(txt: str) -> List[str]:
    toks = [_normalize_token(t) for t in txt.split()]
    return [t for t in toks if t and t not in _STOPWORDS]

def _jaccard(a: List[str], b: List[str]) -> float:
    if not a and not b:
        return 0.0
    sa, sb = set(a), set(b)
    inter = len(sa & sb)
    union = len(sa | sb) or 1
    return inter / union

def _words_in_range(words: List[Dict], t0: float, t1: float) -> List[Dict]:
    return [w for w in words if w.get("start", 0.0) >= t0 and w.get("end", 0.0) <= t1]

def _nearest_word_index(words: List[Dict], ts: float) -> int:
    # binary search would be faster, linear is fine for ~10k
    best_i, best_d = 0, float("inf")
    for i, w in enumerate(words):
        d = abs((w.get("start", 0.0) + w.get("end", 0.0)) * 0.5 - ts)
        if d < best_d:
            best_i, best_d = i, d
    return best_i


# --------------------------- Core Boundary Combiner ------------------------

class BoundaryDetector:
    """
    Combines multiple detection methods to find natural cut boundaries.
    """

    def __init__(
        self,
        use_prosody: bool = True,
        use_speaker: bool = True,
        use_scene: bool = True,
        hf_token: Optional[str] = None
    ):
        self.use_prosody = use_prosody
        self.use_speaker = use_speaker
        self.use_scene = use_scene

        # Initialize detectors
        self.prosody = ProsodyDetector() if use_prosody else None
        self.speaker = SpeakerDetector(hf_token) if use_speaker else None
        self.scene   = SceneDetector()          if use_scene   else None

    # ------------------------- Main processing path ------------------------

    def process_karaoke_json(
        self,
        karaoke_json_path: str,
        video_path: Optional[str] = None,
        speaker_map: Optional[Dict[float, str]] = None,
        workflow: str = "STANDARD"
    ) -> List[Boundary]:
        """
        Process existing karaoke JSON to detect boundaries.

        Args:
            karaoke_json_path: Path to karaoke.json (WhisperX output)
            video_path: Optional path to video for speaker/scene detection
            speaker_map: Optional map {timestamp->speaker_id} for continuity gating
            workflow: "STANDARD" for simple punctuation-based, "LIVESTREAM" for complex detection

        Returns:
            List of Boundary objects, sorted by timestamp
        """
        # Load karaoke JSON
        with open(karaoke_json_path, 'r', encoding='utf-8') as f:
            karaoke = json.load(f)

        # Extract word timestamps
        words: List[Dict] = []
        for seg in karaoke.get("segments", []):
            for w in seg.get("words", []):
                words.append({
                    "word": w.get("word", ""),
                    "start": float(w.get("start", 0.0)),
                    "end":   float(w.get("end",   0.0))
                })

        if not words:
            logger.warning("No word timestamps found in karaoke JSON")
            return []

        logger.info(f"Processing {len(words)} words for boundary detection (workflow: {workflow})")

        # ============ STANDARD WORKFLOW: Comprehensive boundary coverage ============
        if workflow == "STANDARD":
            logger.info("Using STANDARD workflow - comprehensive boundary coverage")
            boundaries = []
            
            # Strategy 1: Create boundaries at sentence-ending punctuation
            for word in words:
                word_text = word.get("word", "").strip()
                if word_text.endswith((".", "?", "!")):
                    boundaries.append(Boundary(
                        timestamp=word["end"],
                        confidence=1.0,
                        signals=["punctuation"],
                        note=f"Punctuation: {word_text}"
                    ))
            
            # Strategy 2: Add boundaries at long pauses (>1.5s)
            for i in range(len(words) - 1):
                current_end = words[i]["end"]
                next_start = words[i + 1]["start"]
                pause_duration = next_start - current_end
                
                if pause_duration > 1.5:  # Long pause indicates topic transition
                    boundaries.append(Boundary(
                        timestamp=current_end,
                        confidence=0.8,
                        signals=["pause"],
                        note=f"Pause: {pause_duration:.2f}s"
                    ))
            
            # Strategy 3: Ensure regular coverage every 20-30 seconds
            # This guarantees GPT has options even without punctuation/pauses
            video_duration = words[-1]["end"] if words else 0
            interval = 25  # seconds
            for t in range(0, int(video_duration), interval):
                # Find closest word boundary to this timestamp
                closest_word = min(words, key=lambda w: abs(w["end"] - t))
                boundaries.append(Boundary(
                    timestamp=closest_word["end"],
                    confidence=0.6,
                    signals=["interval"],
                    note=f"Regular interval: {t}s"
                ))
            
            # Remove duplicates (within 0.5s of each other)
            boundaries.sort(key=lambda b: b.timestamp)
            unique_boundaries = []
            last_time = -999
            for b in boundaries:
                if b.timestamp - last_time > 0.5:
                    unique_boundaries.append(b)
                    last_time = b.timestamp
            
            logger.info(f"Detected {len(unique_boundaries)} comprehensive boundaries "
                       f"(punctuation + pauses + intervals)")
            return unique_boundaries

        # ============ LIVESTREAM WORKFLOW: Complex multi-signal detection ============
        logger.info("Using LIVESTREAM workflow - complex boundary detection")

        # 1) Source detections
        all_boundaries: List[Boundary] = []

        if self.prosody:
            prosodic = self.prosody.detect_boundaries(words)
            all_boundaries.extend(prosodic)
            logger.info(f"Prosody: {len(prosodic)} boundaries")

        if self.speaker and video_path:
            speaker = self.speaker.detect_boundaries(video_path)
            all_boundaries.extend(speaker)
            logger.info(f"Speaker: {len(speaker)} boundaries")

        if self.scene and video_path:
            scene = self.scene.detect_boundaries(video_path)
            all_boundaries.extend(scene)
            logger.info(f"Scene: {len(scene)} boundaries")

        # 2) First combine (tight window)
        combined = self._combine_boundaries(all_boundaries, base_window=0.75)
        logger.info(f"After initial combine: {len(combined)} boundaries")

        # 3) Apply semantic filters
        filtered = self._apply_speaker_topic_filters(combined, words, speaker_map)
        logger.info(f"After semantic filters: {len(filtered)} boundaries")

        # 4) Second combine (dynamic)
        refined = self._combine_boundaries(filtered, base_window=None)
        logger.info(f"Total boundaries after combining: {len(refined)}")

        # 5) Apply red flag filter to remove bad starting boundaries
        try:
            segments = karaoke.get("segments", [])
            logger.info(f"Applying red flag filter to {len(refined)} boundaries")
            
            clean_boundaries, filter_stats = _filter_red_flag_boundaries(refined, segments)
            
            logger.info(
                f"🚦 RED FLAG FILTER: "
                f"Original={filter_stats['original_count']}, "
                f"After={filter_stats['filtered_count']}, "
                f"Whitelisted={filter_stats['whitelisted_count']}, "
                f"Rejected={filter_stats['rejected_count']} ({filter_stats['rejection_rate']*100:.1f}%)"
            )
            
            refined = clean_boundaries
            
        except Exception as e:
            logger.warning(f"Red flag filter failed: {e}. Using unfiltered boundaries.")
            # Continue with original boundaries if filter fails

        return refined

    # ----------------------------- Paged mode ------------------------------

    def process_karaoke_json_paged(
        self,
        karaoke_json_path: str,
        video_path: Optional[str] = None,
        page_size: int = 2500,
        workflow: str = "LIVESTREAM"
    ) -> List[Boundary]:
        """
        Processes karaoke transcript in pages to avoid memory or serialization limits.
        Generally used for long videos (typically LIVESTREAM workflow).
        
        Args:
            workflow: "STANDARD" for simple punctuation-based, "LIVESTREAM" for complex detection
        """
        import json
        with open(karaoke_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Some transcripts nest words under "segments"
        words = data.get("words")
        if not words and "segments" in data:
            words = []
            for seg in data["segments"]:
                words.extend(seg.get("words", []))

        total_words = len(words)
        print(f"🧩 Paged boundary detection: {total_words} words total, page size={page_size}, workflow={workflow}")

        # ============ STANDARD WORKFLOW: Comprehensive boundary coverage ============
        if workflow == "STANDARD":
            print("Using STANDARD workflow - comprehensive boundary coverage")
            boundaries = []
            
            # Strategy 1: Punctuation boundaries
            for word in words:
                word_text = word.get("word", "").strip()
                if word_text.endswith((".", "?", "!")):
                    boundaries.append(Boundary(
                        timestamp=word["end"],
                        confidence=1.0,
                        signals=["punctuation"],
                        note=f"Punctuation: {word_text}"
                    ))
            
            # Strategy 2: Long pauses (>1.5s)
            for i in range(len(words) - 1):
                current_end = words[i]["end"]
                next_start = words[i + 1]["start"]
                pause_duration = next_start - current_end
                
                if pause_duration > 1.5:
                    boundaries.append(Boundary(
                        timestamp=current_end,
                        confidence=0.8,
                        signals=["pause"],
                        note=f"Pause: {pause_duration:.2f}s"
                    ))
            
            # Strategy 3: Regular intervals every 25 seconds
            video_duration = words[-1]["end"] if words else 0
            interval = 25
            for t in range(0, int(video_duration), interval):
                closest_word = min(words, key=lambda w: abs(w["end"] - t))
                boundaries.append(Boundary(
                    timestamp=closest_word["end"],
                    confidence=0.6,
                    signals=["interval"],
                    note=f"Regular interval: {t}s"
                ))
            
            # Remove duplicates (within 0.5s)
            boundaries.sort(key=lambda b: b.timestamp)
            unique_boundaries = []
            last_time = -999
            for b in boundaries:
                if b.timestamp - last_time > 0.5:
                    unique_boundaries.append(b)
                    last_time = b.timestamp
            
            print(f"Detected {len(unique_boundaries)} comprehensive boundaries "
                  f"(punctuation + pauses + intervals)")
            return unique_boundaries

        # ============ LIVESTREAM WORKFLOW: Paged prosody detection ============
        print("Using LIVESTREAM workflow - paged prosody detection")
        
        all_boundaries: List[Boundary] = []
        for i in range(0, total_words, page_size):
            chunk = words[i:i + page_size]
            print(f"→ Processing page {i // page_size + 1} ({len(chunk)} words)")
            page_bounds = self.prosody.detect_boundaries(chunk) if self.prosody else []
            all_boundaries.extend(page_bounds)

        # Deduplicate near-duplicates
        all_boundaries.sort(key=lambda b: getattr(b, "timestamp", getattr(b, "start", b)))
        merged = []
        last = None
        for b in all_boundaries:
            t = getattr(b, "timestamp", getattr(b, "start", b))
            if last is None or abs(t - last) > 0.4:
                merged.append(b)
                last = t
        print(f"✅ Combined {len(all_boundaries)} → {len(merged)} boundaries after dedupe")

        # Apply red flag filter
        try:
            segments = data.get("segments", [])
            print(f"🔍 Applying red flag filter to {len(merged)} boundaries")
            
            clean_boundaries, filter_stats = _filter_red_flag_boundaries(merged, segments)
            
            print(
                f"🚦 RED FLAG FILTER: "
                f"Original={filter_stats['original_count']}, "
                f"After={filter_stats['filtered_count']}, "
                f"Whitelisted={filter_stats['whitelisted_count']}, "
                f"Rejected={filter_stats['rejected_count']} ({filter_stats['rejection_rate']*100:.1f}%)"
            )
            
            merged = clean_boundaries
            
        except Exception as e:
            print(f"⚠️ Red flag filter failed: {e}. Using unfiltered boundaries.")

        return merged


    def _apply_speaker_topic_filters(
        self,
        boundaries: List[Boundary],
        words: List[Dict],
        speaker_map: Optional[Dict[float, str]] = None,
        moderator_penalty: float = 0.40,
        speaker_penalty: float = 0.20,
        topic_merge_threshold: float = 0.55,
        max_pause_for_merge: float = 1.20
    ) -> List[Boundary]:
        """
        Adjust confidence and prune boundaries based on:
        - Moderator wrap-up/intro chatter
        - Speaker continuity (if provided)
        - Topic coherence across the boundary (merge when highly similar)
        """
        if not boundaries:
            return []

        def local_pause(ts: float) -> float:
            idx = _nearest_word_index(words, ts)
            if idx <= 0 or idx >= len(words):
                return 0.0
            prev_end = words[idx - 1]["end"]
            next_start = words[idx]["start"]
            return max(0.0, next_start - prev_end)

        kept: List[Boundary] = []
        mod_hits = speaker_hits = pruned_for_topic = 0

        for b in boundaries:
            left_words  = _words_in_range(words, b.timestamp - 5.0, b.timestamp)
            right_words = _words_in_range(words, b.timestamp, b.timestamp + 5.0)
            left_text  = " ".join(w["word"] for w in left_words).lower()
            right_text = " ".join(w["word"] for w in right_words).lower()
            around_text = f"{left_text} {right_text}"

            # 1) Moderator suppression
            if _MODERATOR_REGEX.search(around_text):
                b.confidence -= moderator_penalty
                b.note += " moderator_wrapup;"
                mod_hits += 1

            # 2) Speaker continuity
            if speaker_map:
                def nearest_speaker(ts: float) -> Optional[str]:
                    nearest, bestd = None, 1.5
                    for t, spk in speaker_map.items():
                        d = abs(t - ts)
                        if d < bestd:
                            nearest, bestd = spk, d
                    return nearest

                spk_before = nearest_speaker(b.timestamp - 0.2)
                spk_after  = nearest_speaker(b.timestamp + 0.2)
                if spk_before and spk_after and spk_before == spk_after:
                    b.confidence -= speaker_penalty
                    b.note += " speaker_continuity;"
                    speaker_hits += 1

            # 3) Topic coherence
            left10  = _words_in_range(words, b.timestamp - 10.0, b.timestamp)
            right10 = _words_in_range(words, b.timestamp, b.timestamp + 10.0)
            left_cw  = _content_words(" ".join(w["word"] for w in left10))
            right_cw = _content_words(" ".join(w["word"] for w in right10))
            jac = _jaccard(left_cw, right_cw)
            pause_len = local_pause(b.timestamp)

            if jac >= topic_merge_threshold and pause_len <= max_pause_for_merge:
                b.confidence -= 0.50
                b.note += f" topic_merge(j={jac:.2f},p={pause_len:.2f});"
                pruned_for_topic += 1

            if b.confidence > 0.45:
                kept.append(b)

        if mod_hits: logger.info(f"Moderator suppression hits: {mod_hits}")
        if speaker_hits: logger.info(f"Speaker continuity down-weights: {speaker_hits}")
        if pruned_for_topic: logger.info(f"Topic-coherence prunes: {pruned_for_topic}")

        return kept

    # ------------------------ Boundary Combination -------------------------

    def _combine_boundaries(
        self,
        boundaries: List[Boundary],
        base_window: Optional[float] = 0.75
    ) -> List[Boundary]:
        """
        Combine boundaries that are within a time window of each other.
        """
        if not boundaries:
            return []

        boundaries = sorted(boundaries, key=lambda b: b.timestamp)
        combined, group = [], []

        def current_window(head_conf: float) -> float:
            if base_window is not None:
                return base_window
            if head_conf >= 0.80: return 0.75
            if head_conf >= 0.60: return 1.00
            return 1.25

        for b in boundaries:
            if not group:
                group = [b]
                continue
            head = group[0]
            win = current_window(head.confidence)
            if (b.timestamp - head.timestamp) <= win:
                group.append(b)
            else:
                combined.append(self._merge_boundary_group(group))
                group = [b]

        if group:
            combined.append(self._merge_boundary_group(group))
        return combined

    def _merge_boundary_group(self, group: List[Boundary]) -> Boundary:
        """Merge a group of nearby boundaries into one."""
        timestamps = [b.timestamp for b in group]
        ts = sorted(timestamps)[len(timestamps) // 2]

        all_signals: List[str] = []
        for b in group:
            all_signals.extend(b.signals)
        uniq_signals = list(set(all_signals))

        avg_conf = sum(b.confidence for b in group) / max(1, len(group))
        combined_conf = min(1.0, avg_conf + 0.30 * len(uniq_signals))

        notes = ";".join(b.note for b in group if b.note)
        if len(notes) > 120:
            notes = notes[:117] + "..."
        return Boundary(timestamp=ts, confidence=combined_conf, signals=uniq_signals, note=notes)

    # ------------------------- Utility for consumers -----------------------

    def find_boundaries_near(
        self,
        target_start: float,
        target_end: float,
        boundaries: List[Boundary],
        max_distance: float = 2.0
    ) -> Tuple[Optional[Boundary], Optional[Boundary]]:
        """Find the best boundaries near target start/end times."""
        start_candidates = [b for b in boundaries if abs(b.timestamp - target_start) <= max_distance]
        end_candidates   = [b for b in boundaries if abs(b.timestamp - target_end)   <= max_distance]

        best_start = max(start_candidates, key=lambda b: b.confidence / (1 + abs(b.timestamp - target_start))) if start_candidates else None
        best_end   = max(end_candidates,   key=lambda b: b.confidence / (1 + abs(b.timestamp - target_end)))   if end_candidates   else None

        return best_start, best_end





def main():
    """
    Example usage for testing.
    """
    import sys

    if len(sys.argv) < 2:
        print("Usage: python boundary_detection.py <karaoke.json> [video_path]")
        print("\nExample:")
        print("  python boundary_detection.py /path/to/karaoke.json")
        print("  python boundary_detection.py /path/to/karaoke.json /path/to/video.mp4")
        sys.exit(1)

    karaoke_json = sys.argv[1]
    video_path = sys.argv[2] if len(sys.argv) > 2 else None

    # Initialize detector
    detector = BoundaryDetector(
        use_prosody=True,
        use_speaker=bool(video_path and os.getenv("HF_TOKEN")),
        use_scene=bool(video_path)
    )

    # Detect boundaries
    print(f"Analyzing: {karaoke_json}")
    if video_path:
        print(f"Video: {video_path}")

    boundaries = detector.process_karaoke_json(karaoke_json, video_path)

    # Print results
    print(f"\n{'='*60}")
    print(f"DETECTED BOUNDARIES")
    print(f"{'='*60}\n")

    for b in boundaries:
        signals_str = ", ".join(b.signals)
        print(f"{b.timestamp:8.3f}s  |  confidence: {b.confidence:.2f}  |  {signals_str}  |  {b.note}")

    # Summary by confidence
    high_conf = [b for b in boundaries if b.confidence >= 0.8]
    med_conf  = [b for b in boundaries if 0.6 <= b.confidence < 0.8]
    low_conf  = [b for b in boundaries if b.confidence < 0.6]

    print(f"\n{'='*60}")
    print(f"SUMMARY")
    print(f"{'='*60}")
    print(f"High confidence (>=0.8): {len(high_conf)}")
    print(f"Medium confidence (0.6-0.8): {len(med_conf)}")
    print(f"Low confidence (<0.6): {len(low_conf)}")
    print(f"Total: {len(boundaries)}")


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="Run boundary detection manually.")
    parser.add_argument("--video", type=str, help="Path to video file.")
    parser.add_argument("--karaoke", type=str, help="Path to karaoke JSON (auto-detected if omitted).")
    parser.add_argument("--paged", action="store_true", help="Enable paged transcript processing.")
    args = parser.parse_args()

    video_path = args.video
    karaoke_json_path = args.karaoke

    # Default karaoke JSON location if not specified
    if not karaoke_json_path and video_path:
        base = os.path.splitext(video_path)[0]
        karaoke_json_path = f"{base}_karaoke.json"

    print(f"ðŸŽ¬ Video: {video_path}")
    print(f"ðŸ—’ï¸  Transcript: {karaoke_json_path}")
    print(f"ðŸ“„ Paged mode: {args.paged}")

    from clip_server.boundary_detection import BoundaryDetector

    detector = BoundaryDetector()

    if args.paged:
        boundaries = detector.process_karaoke_json_paged(karaoke_json_path, video_path)
    else:
        boundaries = detector.process_karaoke_json(karaoke_json_path, video_path)

    # Save to output JSON
    output_path = f"{os.path.splitext(video_path)[0]}_boundaries_paged.json" if args.paged else f"{os.path.splitext(video_path)[0]}_boundaries.json"
    import json
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump([b.__dict__ if hasattr(b, "__dict__") else b for b in boundaries], f, indent=2)

    print(f"âœ… Saved boundaries to: {output_path}")