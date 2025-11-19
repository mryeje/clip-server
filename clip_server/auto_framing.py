#!/usr/bin/env python3
"""
auto_framing.py - YOLOv8-based automatic framing detection

This module analyzes video content to determine optimal horizontal positioning
by tracking hands, face, or other objects throughout the video and calculating
the most common X-axis position for framing decisions.
"""

import os
import cv2
import numpy as np
import logging
from typing import Tuple, List, Dict, Optional, Union
from dataclasses import dataclass
from collections import Counter
import tempfile
import subprocess

logger = logging.getLogger("clip_server.auto_framing")

@dataclass
class DetectionResult:
    """Single detection result with position and confidence"""
    x_center: float
    y_center: float
    width: float
    height: float
    confidence: float
    class_name: str
    frame_number: int

@dataclass
class FramingAnalysis:
    """Result of auto-framing analysis"""
    optimal_x_position: float  # 0.0 = left, 0.5 = center, 1.0 = right
    confidence_score: float
    detection_count: int
    frame_count: int
    detection_rate: float
    fallback_reason: Optional[str] = None

def x_position_to_framing_mode(x: float) -> str:
    """Convert normalized x position to framing mode."""
    if x < 0.33:
        return "left"
    elif x < 0.66:
        return "center"
    else:
        return "right"

class AutoFramingAnalyzer:
    """YOLOv8-based automatic framing analyzer"""
    
    def __init__(self, model_path: Optional[str] = None, target_classes: List[str] = None):
        """
        Initialize the analyzer
        
        Args:
            model_path: Path to YOLOv8 model (None for default)
            target_classes: List of class names to track ('person', 'hand', etc.)
        """
        self.model_path = model_path
        self.target_classes = target_classes or ['person']  # Default to person detection
        self.model = None
        self._load_model()
    
    def _load_model(self):
        """Load YOLOv8 model"""
        try:
            from ultralytics import YOLO
            if self.model_path and os.path.exists(self.model_path):
                self.model = YOLO(self.model_path)
                logger.info(f"Loaded custom YOLOv8 model from {self.model_path}")
            else:
                # Use pre-trained model - yolov8n is fastest for our needs
                self.model = YOLO('yolov8n.pt')  # This will auto-download if needed
                logger.info("Loaded default YOLOv8n model")
        except ImportError:
            logger.error("ultralytics package not found. Install with: pip install ultralytics")
            raise
        except Exception as e:
            logger.error(f"Failed to load YOLOv8 model: {e}")
            raise

    def analyze_video_framing(self, 
                            video_path: str, 
                            sample_interval: int = 30,
                            min_confidence: float = 0.3,
                            min_detection_rate: float = 0.1) -> FramingAnalysis:
        """
        Analyze video to determine optimal horizontal framing
        
        Args:
            video_path: Path to video file
            sample_interval: Analyze every Nth frame (30 = ~1fps for 30fps video)
            min_confidence: Minimum detection confidence threshold
            min_detection_rate: Minimum rate of successful detections to trust result
            
        Returns:
            FramingAnalysis with optimal positioning and metadata
        """
        logger.info(f"Starting auto-framing analysis for {video_path}")
        
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found: {video_path}")
        
        if not self.model:
            raise RuntimeError("YOLOv8 model not loaded")
        
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open video file: {video_path}")
        
        try:
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            
            logger.info(f"Video info: {total_frames} frames, {fps}fps, {width}x{height}")
            
            detections = []
            frames_processed = 0
            frame_number = 0
            
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                
                # Sample frames at specified interval
                if frame_number % sample_interval == 0:
                    frame_detections = self._detect_objects_in_frame(
                        frame, frame_number, width, height, min_confidence
                    )
                    detections.extend(frame_detections)
                    frames_processed += 1
                    
                    if frames_processed % 50 == 0:
                        logger.debug(f"Processed {frames_processed} frames, {len(detections)} detections so far")
                
                frame_number += 1
            
            logger.info(f"Analysis complete: {frames_processed} frames processed, {len(detections)} detections")
            
            return self._calculate_optimal_framing(detections, frames_processed, min_detection_rate)
            
        finally:
            cap.release()
    
    def _detect_objects_in_frame(self, 
                               frame: np.ndarray, 
                               frame_number: int,
                               frame_width: int,
                               frame_height: int,
                               min_confidence: float) -> List[DetectionResult]:
        """Detect target objects in a single frame"""
        try:
            results = self.model(frame, verbose=False)
            detections = []
            
            for result in results:
                if result.boxes is not None:
                    for box in result.boxes:
                        # Get class name
                        class_id = int(box.cls.cpu().numpy()[0])
                        class_name = self.model.names[class_id]
                        confidence = float(box.conf.cpu().numpy()[0])
                        
                        # Filter by target classes and confidence
                        if (class_name in self.target_classes and 
                            confidence >= min_confidence):
                            
                            # Get normalized coordinates (0-1)
                            x1, y1, x2, y2 = box.xyxy.cpu().numpy()[0]
                            x_center = (x1 + x2) / 2 / frame_width
                            y_center = (y1 + y2) / 2 / frame_height
                            width = (x2 - x1) / frame_width
                            height = (y2 - y1) / frame_height
                            
                            detections.append(DetectionResult(
                                x_center=x_center,
                                y_center=y_center,
                                width=width,
                                height=height,
                                confidence=confidence,
                                class_name=class_name,
                                frame_number=frame_number
                            ))
            
            return detections
            
        except Exception as e:
            logger.warning(f"Detection failed for frame {frame_number}: {e}")
            return []
    
    def _calculate_optimal_framing(self, 
                               detections: List[DetectionResult],
                               frames_processed: int,
                               min_detection_rate: float) -> FramingAnalysis:
        """Calculate optimal framing position from detection results using windowed, weighted average."""

        if not detections:
            return FramingAnalysis(
                optimal_x_position=0.5,  # fallback to center
                confidence_score=0.0,
                detection_count=0,
                frame_count=frames_processed,
                detection_rate=0.0,
                fallback_reason="No objects detected"
            )

        detection_rate = len(detections) / max(1, frames_processed)

        if detection_rate < min_detection_rate:
            return FramingAnalysis(
                optimal_x_position=0.5,  # fallback to center
                confidence_score=0.0,
                detection_count=len(detections),
                frame_count=frames_processed,
                detection_rate=detection_rate,
                fallback_reason=f"Detection rate too low: {detection_rate:.3f} < {min_detection_rate}"
            )

        # --- WINDOWED, WEIGHTED AVERAGE LOGIC ---
        # Group detections by windows (e.g. every 15 frames, assuming ~0.5s if 30fps)
        window_size = 15  # frames per window
        windows = {}
        for det in detections:
            win = det.frame_number // window_size
            if win not in windows:
                windows[win] = []
            windows[win].append(det.x_center)
        # Compute mean per window
        window_means = []
        for win, xs in windows.items():
            if xs:
                mx = sum(xs) / len(xs)
                window_means.append(mx)
        # Assign weights: higher if mean is far from center
        weighted_x_sum = 0
        total_weight = 0
        for mx in window_means:
            # Weight is 1 + 2*|mx-0.5|, so max 2 at edge, min 1 at center
            weight = 1.0 + 4.0*abs(mx-0.5)
            weighted_x_sum += mx * weight
            total_weight += weight
        if total_weight == 0:
            optimal_x = 0.5
            confidence = 0.0
        else:
            optimal_x = weighted_x_sum / total_weight
            avg_confidence = sum(d.confidence for d in detections) / len(detections)
            confidence = min(1.0, detection_rate * 2 * avg_confidence)
        optimal_x = max(0.1, min(0.9, optimal_x))
        logger.info(f"Auto-framing (windowed weighted): x={optimal_x:.3f}, confidence={confidence:.3f}, detection_rate={detection_rate:.3f}")
        return FramingAnalysis(
            optimal_x_position=optimal_x,
            confidence_score=confidence,
            detection_count=len(detections),
            frame_count=frames_processed,
            detection_rate=detection_rate
        )

def analyze_video_auto_framing(video_path: str, 
                             target_objects: List[str] = None,
                             confidence_threshold: float = 0.3,
                             sample_interval: int = 30) -> Dict[str, Union[float, str]]:
    """
    Convenience function for auto-framing analysis
    
    Returns:
        Dict with keys: 'x_position', 'confidence', 'fallback_reason' (if any)
    """
    try:
        target_objects = target_objects or ['person']
        analyzer = AutoFramingAnalyzer(target_classes=target_objects)
        
        result = analyzer.analyze_video_framing(
            video_path=video_path,
            sample_interval=sample_interval,
            min_confidence=confidence_threshold
        )
        
        response = {
            'x_position': result.optimal_x_position,
            'confidence': result.confidence_score,
            'detection_count': result.detection_count,
            'detection_rate': result.detection_rate,
            'framing_mode': x_position_to_framing_mode(result.optimal_x_position)
        }
        
        if result.fallback_reason:
            response['fallback_reason'] = result.fallback_reason
            logger.warning(f"Auto-framing fallback: {result.fallback_reason}")
        
        return response
        
    except Exception as e:
        logger.error(f"Auto-framing analysis failed: {e}")
        return {
            'x_position': 0.5,  # fallback to center
            'confidence': 0.0,
            'fallback_reason': f"Analysis failed: {str(e)}",
            'framing_mode': "center"
        }

# Hands-specific detection (requires custom model or pose detection)
class HandsFramingAnalyzer(AutoFramingAnalyzer):
    """Specialized analyzer for hand tracking in DIY videos"""
    
    def __init__(self):
        # For hands, we'll use pose detection or a hands-specific model
        # This is a placeholder - you'd need mediapipe or a custom hands model
        super().__init__(target_classes=['person'])
        self._init_hand_detection()
    
    def _init_hand_detection(self):
        """Initialize hand-specific detection"""
        try:
            import mediapipe as mp
            self.mp_hands = mp.solutions.hands
            self.hands = self.mp_hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                min_detection_confidence=0.3,
                min_tracking_confidence=0.3
            )
            self.has_mediapipe = True
            logger.info("MediaPipe hands detection initialized")
        except ImportError:
            logger.warning("MediaPipe not available - falling back to person detection")
            self.has_mediapipe = False
    
    def _detect_hands_in_frame(self, frame: np.ndarray, frame_number: int) -> List[DetectionResult]:
        """Detect hands using MediaPipe"""
        if not self.has_mediapipe:
            return []
        
        try:
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.hands.process(rgb_frame)
            
            detections = []
            if results.multi_hand_landmarks:
                h, w = frame.shape[:2]
                for hand_landmarks in results.multi_hand_landmarks:
                    # Calculate bounding box from landmarks
                    x_coords = [lm.x for lm in hand_landmarks.landmark]
                    y_coords = [lm.y for lm in hand_landmarks.landmark]
                    
                    x_min, x_max = min(x_coords), max(x_coords)
                    y_min, y_max = min(y_coords), max(y_coords)
                    
                    x_center = (x_min + x_max) / 2
                    y_center = (y_min + y_max) / 2
                    width = x_max - x_min
                    height = y_max - y_min
                    
                    detections.append(DetectionResult(
                        x_center=x_center,
                        y_center=y_center,
                        width=width,
                        height=height,
                        confidence=0.8,  # MediaPipe doesn't provide confidence
                        class_name='hand',
                        frame_number=frame_number
                    ))
            
            return detections
            
        except Exception as e:
            logger.warning(f"Hand detection failed for frame {frame_number}: {e}")
            return []

def get_auto_framing_for_recipe(video_path: str, recipe_config: Dict) -> str:
    """
    Get auto-framing framing_mode ('left', 'center', 'right') for use in recipe processing
    """
    try:
        auto_config = recipe_config.get('auto_framing', {})
        track_hands = auto_config.get('track_hands', False)
        track_face = auto_config.get('track_face', False)
        if track_hands:
            analyzer = HandsFramingAnalyzer()
            target_objects = ['hand', 'person']
        elif track_face:
            target_objects = ['person']
        else:
            target_objects = ['person']
        result = analyze_video_auto_framing(
            video_path,
            target_objects=target_objects,
            confidence_threshold=auto_config.get('confidence_threshold', 0.3),
            sample_interval=auto_config.get('sample_interval', 30)
        )
        framing_mode = result.get('framing_mode', 'center')
        logger.info(f"Auto-framing recipe: mode={framing_mode}, x_pos={result.get('x_position'):.3f}")
        return framing_mode
    except Exception as e:
        logger.error(f"Auto-framing failed for recipe: {e}")
        return "center"

def get_auto_framing_for_clip(video_path: str, start_time: float, end_time: float, recipe_config: Dict) -> str:
    """
    Get auto-framing framing_mode ('left', 'center', 'right') for a specific clip timeframe
    """
    try:
        import cv2
        import tempfile
        import subprocess
        import os
        auto_config = recipe_config.get('auto_framing', {})
        track_hands = auto_config.get('track_hands', False)
        track_face = auto_config.get('track_face', False)
        if track_hands:
            target_objects = ['person']
        elif track_face:
            target_objects = ['person']
        else:
            target_objects = ['person']
        analyzer = AutoFramingAnalyzer(target_classes=target_objects)
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as temp_clip:
            temp_path = temp_clip.name
        cmd = [
            'ffmpeg', '-y', '-ss', str(start_time), '-i', video_path, 
            '-t', str(end_time - start_time), '-c', 'copy', temp_path
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True)
            result = analyzer.analyze_video_framing(
                temp_path,
                sample_interval=auto_config.get('sample_interval', 15),
                min_confidence=auto_config.get('confidence_threshold', 0.3)
            )
            framing_mode = x_position_to_framing_mode(result.optimal_x_position)
            logger.info(f"Clip-specific auto-framing ({start_time}-{end_time}): mode={framing_mode}, x={result.optimal_x_position:.3f}, confidence={result.confidence_score:.3f}")
            return framing_mode
        finally:
            try:
                os.unlink(temp_path)
            except:
                pass
    except Exception as e:
        logger.error(f"Clip-specific auto-framing failed: {e}")
        return "center"

def analyze_video_clip_framing(video_path: str, start_time: float, end_time: float,
                              target_objects: List[str] = None,
                              confidence_threshold: float = 0.3,
                              sample_interval: int = 15) -> Dict[str, Union[float, str]]:
    """
    Analyze a specific time segment of video for auto-framing (direct frame analysis)
    More efficient than extracting temporary clips
    """
    import cv2
    
    try:
        target_objects = target_objects or ['person']
        analyzer = AutoFramingAnalyzer(target_classes=target_objects)
        
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS)
        
        # Convert time to frame numbers
        start_frame = int(start_time * fps)
        end_frame = int(end_time * fps)
        
        # Seek to start frame
        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        
        detections = []
        frames_processed = 0
        current_frame = start_frame
        
        logger.info(f"Analyzing clip frames {start_frame}-{end_frame} ({start_time:.1f}s-{end_time:.1f}s)")
        
        while current_frame < end_frame:
            ret, frame = cap.read()
            if not ret:
                break
            
            # Sample frames at specified interval
            if (current_frame - start_frame) % sample_interval == 0:
                frame_detections = analyzer._detect_objects_in_frame(
                    frame, current_frame, width, height, confidence_threshold
                )
                detections.extend(frame_detections)
                frames_processed += 1
            
            current_frame += 1
        
        cap.release()
        
        # Calculate framing for this clip
        result = analyzer._calculate_optimal_framing(detections, frames_processed, 0.05)  # Lower threshold for clips
        
        response = {
            'x_position': result.optimal_x_position,
            'confidence': result.confidence_score,
            'detection_count': result.detection_count,
            'detection_rate': result.detection_rate,
            'clip_duration': end_time - start_time,
            'framing_mode': x_position_to_framing_mode(result.optimal_x_position)
        }
        
        if result.fallback_reason:
            response['fallback_reason'] = result.fallback_reason
        
        logger.info(f"Clip analysis result: x={result.optimal_x_position:.3f}, "
                   f"conf={result.confidence_score:.3f}, detections={len(detections)}")
        
        return response
        
    except Exception as e:
        logger.error(f"Clip-specific auto-framing analysis failed: {e}")
        return {
            'x_position': 0.5,
            'confidence': 0.0,
            'fallback_reason': f"Clip analysis failed: {str(e)}",
            'framing_mode': "center"
        }

def apply_auto_framing_buffer(x_position: float, buffer_percent: float, direction: str = 'away_from_center') -> float:
    """
    Apply buffer/overshoot to auto-framing position
    
    Args:
        x_position: Original detected position (0.0-1.0)
        buffer_percent: Buffer percentage (e.g., 20.0 for 20%)
        direction: Buffer direction ('away_from_center', 'left', 'right', 'toward_center')
        
    Returns:
        Buffered position (clamped to 0.0-1.0)
    """
    if buffer_percent <= 0:
        return x_position
    
    buffer_amount = buffer_percent / 100.0
    center = 0.5
    
    if direction == 'away_from_center':
        # Move further away from center
        if x_position < center:
            # Move more left
            buffered = x_position - buffer_amount
        else:
            # Move more right
            buffered = x_position + buffer_amount
    elif direction == 'toward_center':
        # Move closer to center
        if x_position < center:
            # Move toward center (right)
            buffered = x_position + buffer_amount
        else:
            # Move toward center (left)
            buffered = x_position - buffer_amount
    elif direction == 'left':
        # Always move left
        buffered = x_position - buffer_amount
    elif direction == 'right':
        # Always move right
        buffered = x_position + buffer_amount
    else:
        logger.warning(f"Unknown buffer direction: {direction}, using away_from_center")
        return apply_auto_framing_buffer(x_position, buffer_percent, 'away_from_center')
    
    # Clamp to valid range with some safety margins
    buffered = max(0.05, min(0.95, buffered))
    
    logger.info(f"Auto-framing buffer: {x_position:.3f} -> {buffered:.3f} "
               f"(direction={direction}, buffer={buffer_percent}%)")
    
    return buffered

def apply_buffer_to_clip_result(result: Dict[str, Union[float, str]], 
                               auto_config: Dict) -> Dict[str, Union[float, str]]:
    """
    Apply buffer to clip analysis result
    
    Args:
        result: Clip analysis result dict
        auto_config: Auto-framing configuration
        
    Returns:
        Result dict with buffered x_position
    """
    buffer_percent = auto_config.get('buffer_percent', 0.0)
    buffer_direction = auto_config.get('buffer_direction', 'away_from_center')
    
    if buffer_percent > 0:
        original_pos = result['x_position']
        buffered_pos = apply_auto_framing_buffer(original_pos, buffer_percent, buffer_direction)
        result['x_position'] = buffered_pos
        result['original_position'] = original_pos
        result['buffer_applied'] = f"{buffer_percent}% {buffer_direction}"
    
    return result