WORKFLOW_HYBRID.md v1.0.0
For videos: duration ≥ 1800s AND segments ≥ 300
SECTION 0: Detection
HYBRID workflow triggers when BOTH conditions met:

Video duration ≥ 30 minutes
Transcript segments ≥ 300

Buffer size: 75 segments (150 total with before/after)

SECTION 1: Menu Generation
MANDATORY: Present topic menu, wait for selection

Read segments_overview (first 50 segments)
Identify 15-20 major topics (~5min sections each)
Present numbered menu with timestamps
WAIT for user selection
Process selected topics only

Example menu:
Found 18 topics in this 60-minute video:

1. [00:05:30] Fuel system maintenance
2. [00:11:20] Carburetor cleaning
3. [00:18:45] Spark plug replacement
...
18. [00:56:10] Storage preparation

Which topics would you like as shorts? (e.g., "1,3,5,7")

SECTION 2: Context Endpoint Usage
For EACH selected topic:
jsonPOST /jobs/{job_id}/transcript/context
{
  "approximate_timestamp": <topic_midpoint>,
  "buffer_segments": 75
}
```

**Critical:** Use `buffer_segments: 75` for HYBRID (not 8 or 50)

**Response provides:**
- ~150 segments of context (75 before + 75 after)
- Natural topic boundaries
- Complete question/answer pairs

---

## **SECTION 3: Boundary Selection**

**Same logic as LIVE workflow:**
→ See `workflow_live.md` SECTION 3

**Duration targets:**
- Q&A: 60-90s
- Instructional: 45-60s
- Tips: 35-45s
- Complex topics: Up to 180s (3 minutes)

**Apply:**
- `editorial_rules.md` SECTION 7 (punctuation continuation)
- `human_instructions.md` (natural pauses, worthy tradeoffs)

---

## **SECTION 4: Clip Splitting**

If clip > 180s (3 minutes):

**Split into Parts:**
```
Original: "Complete engine rebuild" (220s)

Split to:
- Part 1: "Engine rebuild: Disassembly" (110s)
- Part 2: "Engine rebuild: Reassembly" (110s)
```

**Each part gets:**
- Separate overlay with "Part 1/2"
- Natural break point between parts
- Complete thought in each segment

---

## **SECTION 5: Recipe Assembly**

**Timestamp format:** Float (e.g., `506.990`)

**Overlays:** Dynamic hooks per topic
→ See `overlay_generation.md` SECTION: Live Stream Hooks

**Subtitles:** All 11 fields
→ See `recipe_schema.md`

**Join groups:** Include ALL selected topics

---

## **SECTION 6: Validation**

**Pre-output checklist:**
```
✓ Workflow: HYBRID detected
✓ Menu presented, user selected topics
✓ Context endpoint: Called with buffer=75
✓ Timestamps: Float format (3 decimals)
✓ Duration: 45-180s per clip
✓ Overlays: ONE per clip (7 fields each)
✓ Subtitles: ALL 11 fields
✓ Join groups: Includes ALL selected clips
✓ No mid-sentence cuts
✓ Closure indicators present

SECTION 7: Differences from LIVE
FeatureLIVEHYBRIDTrigger≥1800s OR ≥300≥1800s AND ≥300Buffer8 segments75 segmentsMenuAuto-generateRequiredTopics5-1215-20User inputOptionalMandatoryMax duration90s180s

CHANGELOG v1.0.0 (2025-11-17)

Initial HYBRID workflow
Large context windows (buffer=75)
Mandatory topic menu
Clip splitting for long topics
Based on LIVE workflow logic


END workflow_hybrid.md v1.0.0