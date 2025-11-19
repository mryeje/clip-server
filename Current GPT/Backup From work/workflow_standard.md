# workflow_standard.md

### Version: v3.1.9 (2025-10-23)

---

## PURPOSE

Defines STANDARD workflow logic for archived, sub-30-minute videos with <300 transcript segments.
This path is **timestamp-accurate**, uses **no context endpoint**, and guarantees strict recipe normalization.

---

## SECTION 1 – Timestamp Calculation Rules

**STRICT NORMALIZATION (STANDARD ONLY)**

**Accepted input:** transcript-native timecodes (float seconds or strings)

**Normalization target (MANDATORY):**

* Format: HH:MM:SS.mmm (zero-padded; 3 decimals)
* Example: 00:01:22.132

**Auto-conversions (APPLY BEFORE ANY CALCULATIONS OR OUTPUT):**

1. If pattern matches MM:SS.mmm → prepend "00:" → 00:MM:SS.mmm
2. If integer seconds detected (e.g., 128) → convert to HH:MM:SS.000, then re-calc during boundary step to avoid .000 endings
3. Force 3-decimal precision (round half-up) on all values

**Re-normalize (do not proceed) if any timestamp, after normalization, fails to match:**

* `^\d{2}:\d{2}:\d{2}\.\d{3}$`

**Target Duration:**

* **25–60 seconds per clip** (strict preference; adjust selection, not timing rules)

**Calculation:**

```
For clip i (not last):
  end = next_clip.first_word.start − 0.300

For last clip:
  if next_section exists:
    end = next_section_start − 0.300
  elif (video_end − last_dialogue_end) < 10:
    end = video_end − 0.300
  else:
    end = last_dialogue_end + 7.000
```

**Auto-Corrections:**

* If any end equals dialogue_end → replace with (next_start − 0.300)
* If any end time ends with ".000" → re-calc using rules above (avoid hard 0ms)
* If any timestamp not HH:MM:SS.mmm → re-normalize per this section
* Keep inter-clip gaps ≤ 0.300s

**Pre-Output Calc Check (S1):**
For each clip emit a single line:
`Clip[N]: Last word [X.XXX] → Next starts [Y.YYY] → Gap [Z.Z] → END = [Y.YYY − 0.300] = HH:MM:SS.mmm`

---

## SECTION 2 – Recipe Output (S2)

**Recipe Output Requirements:**

* Use normalized timestamps only
* Overlays: **MUST include at least one overlay per clip**
  → See `overlay_generation.md → SECTION 1.1` (Default Overlay Autogen)
  → Each overlay must contain 7 required fields (clip_id, type, text, start, end, x, y)
* Subtitles: include all 11 required fields as per `recipe_schema.md`;
  Default `highlight_mode: "current-word-pop"` unless explicitly disabled
* Auto Join (MANDATORY):
  Always include one `join_groups` entry covering all clips

  ```
  {
    "id": "complete_video",
    "clips": ["clip01", "clip02", ...],
    "output": "final_joined.mp4"
  }
  ```

  *When only one clip exists, include join_groups with that single clip for consistency.*

**Validation Examples:**

* Topic 1: last_word=127.744, next_start=128.872 → end=128.572 → 00:02:08.572
* Topic 2: last_word=147.336, next_start=176.273 → end=175.973 → 00:02:55.973
* Topic 3 (last): last_word=199.142, next_section=207.998 → end=207.698 → 00:03:27.698

**Display-Time Auto-Convert:**

* Example input "01:22.132" → normalized "00:01:22.132"

---

## SECTION 3 – Validation (S3)

**Pre-output checklist:**

```
✅ Workflow detected: STANDARD
✅ Timestamps normalized: HH:MM:SS.mmm (zero-padded; 3 dp)
✅ No timestamp ends with ".000" after boundary step
✅ Duration: 25–60s per clip
✅ S1 calc line present for every clip (format exact)
✅ Gaps: ≤ 0.3s between clips
✅ Overlays: present for all clips (per overlay_generation.md SECTION 1.1)
✅ Subtitles: highlight_color="#FF2A2A", highlight_mode="current-word-pop"
✅ join_groups present (complete_video covers all clips)
✅ No context endpoint calls (STANDARD workflow)
```

---

## SECTION 4 – Workflow Flowchart

```
Start
 ↓
Transcript Received
 ↓
Normalization → Timestamp Validation
 ↓
Boundary Calculation (end = next_start − 0.300)
 ↓
Recipe Assembly (include overlays + subtitles)
 ↓
Auto Join (complete_video)
 ↓
Validation (S1/S2/S3)
 ↓
POST → process_recipe
```

---

## SECTION 5 – Error Handling

**If clips drift or misalign:**

* Re-run normalization gate.
* Ensure `.mmm` timestamps.
* Validate S1 calc log lines per clip.
* Verify overlay array length == clip count.
* Confirm join_groups covers all clips.

---

## SECTION 6 – Ripple Integrity

✅ `recipe_schema.md` → Compatible (timestamp + join_groups structure unchanged)
✅ `overlay_generation.md` → Integrated (referenced SECTION 1.1)
✅ `troubleshooting.md` → Diagnostic alignment verified
✅ `workflow_live.md` → Unaffected (float timestamps)
✅ `main instructions` → No threshold or priority-0 changes

---

## CHANGELOG

workflow_standard.md **v3.1.8 → v3.1.9 (2025-10-23)**

* Added explicit overlay requirement (ref: overlay_generation.md SECTION 1.1)
* Restored auto join default (`complete_video → final_joined.mp4`)
* Confirmed backward compatibility with all schema components
* Retained normalization and end-time rules from v3.1.8

---

**END OF FILE — workflow_standard.md v3.1.9 (2025-10-23)**
