#!/usr/bin/env python3
"""
boundary_detection.py

Detects natural cut boundaries in video transcripts using multiple signals:
1. Prosodic features (pauses, speech rate changes)
2. Speaker changes (via PyAnnote - optional)
3. Visual scene changes (via PySceneDetect)

Designed to integrate with existing clip-server's WhisperX karaoke JSON format.
"""

import os
import json
import logging
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("clip_server.boundary_detection")


@dataclass
class Boundary:
    """Represents a detected boundary point."""
    timestamp: float
    confidence: float
    signals: List[str] = field(default_factory=list)  # ['prosodic', 'speaker', 'visual']
    
    def __repr__(self):
        return f"Boundary({self.timestamp:.3f}s, conf={self.confidence:.2f}, signals={self.signals})"


class ProsodyDetector:
    """Detects prosodic boundaries (pauses, speech rate changes)."""
    
    def __init__(
        self,
        pause_threshold: float = 0.3,
        rate_change_threshold: float = 1.88,
        min_confidence: float = 0.5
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
        
        boundaries = []
        
        for i in range(len(word_timestamps) - 1):
            current = word_timestamps[i]
            next_word = word_timestamps[i + 1]
            
            # Calculate pause between words
            pause = next_word["start"] - current["end"]
            
            # Calculate speech rate (words per second) before and after this point
            # Look back 3 words and forward 3 words
            lookback = max(0, i - 2)
            lookahead = min(len(word_timestamps), i + 4)
            
            before_duration = current["end"] - word_timestamps[lookback]["start"]
            after_duration = word_timestamps[lookahead - 1]["end"] - next_word["start"]
            
            before_rate = (i - lookback + 1) / max(0.1, before_duration)
            after_rate = (lookahead - i - 1) / max(0.1, after_duration)
            
            rate_change = abs(before_rate - after_rate) / max(0.1, (before_rate + after_rate) / 2)
            
            # Determine if this is a boundary
            confidence = 0.0
            
            if pause >= self.pause_threshold:
                # Strong pause
                confidence += 0.5 + min(0.3, pause / 2.0)
            
            if rate_change >= self.rate_change_threshold:
                # Significant rate change
                confidence += 0.3
            
            if confidence >= self.min_confidence:
                boundaries.append(Boundary(
                    timestamp=next_word["start"],
                    confidence=min(1.0, confidence),
                    signals=["prosodic"]
                ))
        
        return boundaries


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
            logger.warning("pyannote.audio not installed. Speaker detection disabled.")
            logger.warning("Install with: pip install pyannote.audio")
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
            # Run diarization
            diarization = self.pipeline(audio_path)
            
            boundaries = []
            prev_speaker = None
            
            for turn, _, speaker in diarization.itertracks(yield_label=True):
                if prev_speaker is not None and speaker != prev_speaker:
                    # Speaker changed
                    boundaries.append(Boundary(
                        timestamp=turn.start,
                        confidence=0.8,
                        signals=["speaker"]
                    ))
                prev_speaker = speaker
            
            logger.info(f"Detected {len(boundaries)} speaker changes")
            return boundaries
        
        except Exception as e:
            logger.warning(f"Speaker detection failed: {e}")
            return []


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
            
            # Detect scenes
            scene_list = detect(
                video_path,
                ContentDetector(threshold=self.threshold)
            )
            
            boundaries = []
            for scene in scene_list:
                # Scene changes occur at scene start
                boundaries.append(Boundary(
                    timestamp=scene[0].get_seconds(),
                    confidence=0.7,
                    signals=["visual"]
                ))
            
            logger.info(f"Detected {len(boundaries)} scene changes")
            return boundaries
        
        except ImportError:
            logger.warning("scenedetect not installed. Visual detection disabled.")
            logger.warning("Install with: pip install scenedetect[opencv]")
            return []
        except Exception as e:
            logger.warning(f"Scene detection failed: {e}")
            return []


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
        self.scene = SceneDetector() if use_scene else None
    
    def process_karaoke_json(
        self,
        karaoke_json_path: str,
        video_path: Optional[str] = None
    ) -> List[Boundary]:
        """
        Process existing karaoke JSON to detect boundaries.
        
        Args:
            karaoke_json_path: Path to karaoke.json (WhisperX output)
            video_path: Optional path to video for speaker/scene detection
        
        Returns:
            List of Boundary objects, sorted by timestamp
        """
        # Load karaoke JSON
        with open(karaoke_json_path, 'r', encoding='utf-8') as f:
            karaoke = json.load(f)
        
        # Extract all word timestamps
        word_timestamps = []
        for segment in karaoke.get("segments", []):
            for word in segment.get("words", []):
                word_timestamps.append({
                    "word": word.get("word", ""),
                    "start": word.get("start", 0.0),
                    "end": word.get("end", 0.0)
                })
        
        if not word_timestamps:
            logger.warning("No word timestamps found in karaoke JSON")
            return []
        
        logger.info(f"Processing {len(word_timestamps)} words for boundary detection")
        
        # Detect boundaries from each source
        all_boundaries = []
        
        # 1. Prosodic boundaries
        if self.prosody:
            prosodic = self.prosody.detect_boundaries(word_timestamps)
            all_boundaries.extend(prosodic)
            logger.info(f"Prosody: {len(prosodic)} boundaries")
        
        # 2. Speaker boundaries (requires video/audio)
        if self.speaker and video_path:
            speaker = self.speaker.detect_boundaries(video_path)
            all_boundaries.extend(speaker)
            logger.info(f"Speaker: {len(speaker)} boundaries")
        
        # 3. Scene boundaries (requires video)
        if self.scene and video_path:
            scene = self.scene.detect_boundaries(video_path)
            all_boundaries.extend(scene)
            logger.info(f"Scene: {len(scene)} boundaries")
        
        # Combine boundaries that are close together
        combined = self._combine_boundaries(all_boundaries)
        
        logger.info(f"Total boundaries after combining: {len(combined)}")
        
        return combined
    
    def _combine_boundaries(
        self,
        boundaries: List[Boundary],
        window: float = 0.5
    ) -> List[Boundary]:
        """
        Combine boundaries that are within `window` seconds of each other.
        Boundaries supported by multiple signals get higher confidence.
        """
        if not boundaries:
            return []
        
        # Sort by timestamp
        boundaries.sort(key=lambda b: b.timestamp)
        
        combined = []
        current_group = [boundaries[0]]
        
        for boundary in boundaries[1:]:
            # Check if within window of current group
            if boundary.timestamp - current_group[0].timestamp <= window:
                current_group.append(boundary)
            else:
                # Combine current group
                combined.append(self._merge_boundary_group(current_group))
                current_group = [boundary]
        
        # Don't forget last group
        if current_group:
            combined.append(self._merge_boundary_group(current_group))
        
        return combined
    
    def _merge_boundary_group(self, group: List[Boundary]) -> Boundary:
        """Merge a group of nearby boundaries into one."""
        # Use median timestamp
        timestamps = [b.timestamp for b in group]
        median_ts = sorted(timestamps)[len(timestamps) // 2]
        
        # Combine signals
        all_signals = []
        for b in group:
            all_signals.extend(b.signals)
        unique_signals = list(set(all_signals))
        
        # Confidence based on:
        # 1. Number of different signal types (0.3 each)
        # 2. Average confidence of individual boundaries
        signal_bonus = len(unique_signals) * 0.3
        avg_confidence = sum(b.confidence for b in group) / len(group)
        combined_confidence = min(1.0, avg_confidence + signal_bonus)
        
        return Boundary(
            timestamp=median_ts,
            confidence=combined_confidence,
            signals=unique_signals
        )
    
    def find_boundaries_near(
        self,
        target_start: float,
        target_end: float,
        boundaries: List[Boundary],
        max_distance: float = 2.0
    ) -> Tuple[Optional[Boundary], Optional[Boundary]]:
        """
        Find the best boundaries near target start/end times.
        
        Args:
            target_start: Desired start time
            target_end: Desired end time
            boundaries: List of detected boundaries
            max_distance: Maximum distance to search (seconds)
        
        Returns:
            (best_start_boundary, best_end_boundary) or (None, None) if none found
        """
        # Find boundaries near start
        start_candidates = [
            b for b in boundaries
            if abs(b.timestamp - target_start) <= max_distance
        ]
        
        # Find boundaries near end
        end_candidates = [
            b for b in boundaries
            if abs(b.timestamp - target_end) <= max_distance
        ]
        
        # Select best based on confidence and distance
        best_start = None
        if start_candidates:
            best_start = max(
                start_candidates,
                key=lambda b: b.confidence / (1 + abs(b.timestamp - target_start))
            )
        
        best_end = None
        if end_candidates:
            best_end = max(
                end_candidates,
                key=lambda b: b.confidence / (1 + abs(b.timestamp - target_end))
            )
        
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
        print(f"{b.timestamp:8.3f}s  |  confidence: {b.confidence:.2f}  |  {signals_str}")
    
    # Summary by confidence
    high_conf = [b for b in boundaries if b.confidence >= 0.8]
    med_conf = [b for b in boundaries if 0.6 <= b.confidence < 0.8]
    low_conf = [b for b in boundaries if b.confidence < 0.6]
    
    print(f"\n{'='*60}")
    print(f"SUMMARY")
    print(f"{'='*60}")
    print(f"High confidence (>=0.8): {len(high_conf)}")
    print(f"Medium confidence (0.6-0.8): {len(med_conf)}")
    print(f"Low confidence (<0.6): {len(low_conf)}")
    print(f"Total: {len(boundaries)}")


if __name__ == "__main__":
    main()