import cv2
import numpy as np
import sys

def find_cuts(video_path, mean_threshold=0.15, hist_threshold=0.45, sample_rate=1, min_seconds=1.0):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Error opening video file: {video_path}")
        return []
    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"Video: {video_path} | FPS: {fps:.2f} | Frames: {frame_count}")

    last_frame = None
    last_hist = None
    cuts = []
    frame_idx = 0
    time_idx = 0.0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx % sample_rate != 0:
            frame_idx += 1
            time_idx += 1.0 / fps
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [256], [0,256])
        hist = cv2.normalize(hist, hist).flatten()

        if last_frame is not None:
            # Mean pixel difference (normalized)
            mean_diff = np.mean(np.abs(gray.astype(np.int16) - last_frame.astype(np.int16))) / 255.0
            # Histogram difference
            hist_diff = cv2.compareHist(hist, last_hist, cv2.HISTCMP_BHATTACHARYYA)

            if mean_diff > mean_threshold or hist_diff > hist_threshold:
                cuts.append((frame_idx, time_idx, mean_diff, hist_diff))

        last_frame = gray.copy()
        last_hist = hist.copy()
        frame_idx += 1
        time_idx += 1.0 / fps

    print("\nCandidate cuts BEFORE filtering:")
    for frame_idx, time_idx, mean_diff, hist_diff in cuts:
        print(f"Frame {frame_idx:5d} | Time {time_idx:8.2f}s | MeanDiff={mean_diff:.4f} | HistDiff={hist_diff:.4f}")

    # Apply minimum segment duration filter
    filtered_cuts = []
    last_time = None
    for frame_idx, time_idx, mean_diff, hist_diff in cuts:
        if last_time is None or (time_idx - last_time) >= min_seconds:
            filtered_cuts.append((frame_idx, time_idx, mean_diff, hist_diff))
            print(f"KEPT:   Frame {frame_idx:5d} | Time {time_idx:8.2f}s | Δt={time_idx-(last_time if last_time is not None else 0):.2f}s")
            last_time = time_idx
        else:
            print(f"SKIPPED:Frame {frame_idx:5d} | Time {time_idx:8.2f}s | Δt={time_idx-last_time:.2f}s (too soon)")

    print(f"\nTotal cuts detected after filtering: {len(filtered_cuts)}")
    return filtered_cuts

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Simple Cut Detection Debugger (shows only filtered cuts)")
    parser.add_argument("video", help="Path to video file")
    parser.add_argument("--mean", type=float, default=0.15, help="Mean pixel diff threshold")
    parser.add_argument("--hist", type=float, default=0.45, help="Histogram diff threshold")
    parser.add_argument("--sample", type=int, default=1, help="Sample every N frames")
    parser.add_argument("--min-seconds", type=float, default=1.0, help="Minimum seconds between cuts (filter)")

    args = parser.parse_args()
    find_cuts(args.video, args.mean, args.hist, args.sample, args.min_seconds)