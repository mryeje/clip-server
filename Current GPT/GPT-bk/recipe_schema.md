# RECIPE SCHEMA

## SECTION: Complete Structure

```json
{
  "job_id": "<API_job_id>",
  "recipe": {
    "media_url": "<url>",
    "vertical": {
      "format": "auto",
      "target": {"w": 1080, "h": 1920},
      "auto_framing": {
        "confidence_threshold": 0.3,
        "sample_interval": 10
      }
    },
    "clips": [
      {
        "id": "clip01",
        "start": "<STANDARD: HH:MM:SS.mmm | LIVE: float>",
        "end": "<STANDARD: HH:MM:SS.mmm | LIVE: float>",
        "title": "Topic Name"
      }
    ],
    "overlays": [
      {
        "clip_id": "clip01",
        "type": "text",
        "text": "💸 Hook Text",
        "start": 0.5,
        "end": 5.0,
        "x": "center",
        "y": "top"
      }
    ],
    "subtitles": {
      "font": "Inter-Bold",
      "font_size": 54,
      "color": "#FFFFFF",
      "highlight_color": "#FF2A2A",
      "outline_color": "#000000",
      "outline": 10,
      "highlight_mode": "current-word-pop",
      "highlight_scale": 135,
      "highlight_border": 14,
      "highlight_in_ms": 90,
      "highlight_out_ms": 90,
      "word_window_size": 5
    },
    "join_groups": [
      {
        "id": "complete_video",
        "clips": ["clip01", "clip02", "clip03"],
        "output": "final_joined.mp4"
      }
    ],
    "postprocess": {
      "run_vertical": true,
      "render_subtitles_vertical": true
    }
  }
}
```

---

## SECTION: Critical Field Requirements

### clips array:
- **id**: "clip01", "clip02", etc. (sequential)
- **start**: HH:MM:SS.mmm (STANDARD) OR float (LIVE)
- **end**: HH:MM:SS.mmm (STANDARD) OR float (LIVE)
- **title**: Descriptive clip name

### overlays array:
- **clip_id**: MUST match clips[].id
- **type**: "text" (always)
- **text**: Overlay hook with emoji
- **start**: 0.5 (always)
- **end**: 5.0 (always)
- **x**: "center" (always)
- **y**: "top" (always)

⚠️ MUST have one overlay per clip

### subtitles object:
🚨 CRITICAL: ALL 11 fields are MANDATORY - NEVER omit any field for any reason

⚠️ SELF-CHECK BEFORE GENERATING RECIPE:
Count the fields in your subtitles object. If count ≠ 11, regenerate!

Required fields (in order):
- **font**: "Inter-Bold"
- **font_size**: 54
- **color**: "#FFFFFF"
- **highlight_color**: "#FF2A2A" (CRITICAL - prevents None)
- **outline_color**: "#000000"
- **outline**: 10
- **highlight_mode**: "current-word-pop" (CRITICAL - exact string, no variations)
- **highlight_scale**: 135 (CRITICAL - scale percentage for pop animation)
- **highlight_border**: 14 (CRITICAL - thicker border for highlighted word)
- **highlight_in_ms**: 90 (CRITICAL - animation in duration milliseconds)
- **highlight_out_ms**: 90 (CRITICAL - animation out duration milliseconds)
- **word_window_size**: 5 (CRITICAL - number of words visible at once)

⚠️ NEVER use "current-word-pop-overlay" - only "current-word-pop"
⚠️ NEVER omit highlight_scale, highlight_border, highlight_in_ms, highlight_out_ms, or word_window_size

### join_groups array:
- **id**: "complete_video" (or custom name)
- **clips**: array of ALL clip IDs
- **output**: "final_joined.mp4"

⚠️ Only omit if user explicitly says "separate clips"

### postprocess object:
- **run_vertical**: true (always)
- **render_subtitles_vertical**: true (always)

⚠️ NO other fields allowed

---

## SECTION: Timestamp Format Rules

**STANDARD workflow:**
- Format: "HH:MM:SS.mmm"
- Example: "00:08:26.990", "00:57:33.803"
- Zero-padded hours required
- 3 decimal places required

**LIVE workflow:**
- Format: raw float
- Example: 506.990, 3326.873, 3491.590
- 3 decimal places required
- NO time string format

**Conversion (STANDARD only):**
```
Seconds → HH:MM:SS.mmm

506.990s:
  Hours: 0
  Minutes: 506 ÷ 60 = 8 remainder 26
  Seconds: 26.990
  Result: 00:08:26.990
```

---

## SECTION: Common Mistakes

❌ **Missing overlay for a clip**
Effect: That clip has no text hook
Fix: Generate overlay for EVERY clip

❌ **Omitting highlight_color or highlight_mode from subtitles**
Effect: Server receives None, subtitles don't highlight
Fix: ALWAYS include ALL subtitle fields

❌ **Using time string for LIVE workflow**
Effect: Server misinterprets timestamp
Fix: Use raw float: 506.990 not "00:08:26.990"

❌ **Using float for STANDARD workflow**
Effect: Recipe parser expects HH:MM:SS
Fix: Convert to HH:MM:SS.mmm format

❌ **Missing join_groups when multiple clips**
Effect: Clips render separately, no combined output
Fix: Include join_groups with all clip IDs