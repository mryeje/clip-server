# LIVE WORKFLOW
For videos: duration ≥ 30 min OR segments ≥ 300

---

## ⚠️ PRIORITY 0: MANDATORY EXECUTION SEQUENCE ⚠️

**READ THIS FIRST - EXECUTES BEFORE ALL OTHER SECTIONS**

This section is MANDATORY for ALL videos with:
- segments ≥ 300 OR
- duration ≥ 1800 seconds (30 minutes)

If your video meets these criteria, you MUST execute Steps 1-7 in order BEFORE proceeding to content type detection or boundary selection.

---

### STEP 1: Verify Workflow Type

```python
IF total_segments >= 300 OR duration_seconds >= 1800:
    workflow = "LIVE"
    multi_instance_detection = true   # 🆕 enables search for repetitive topics
    PROCEED TO STEP 2
ELSE:
    workflow = "STANDARD"
    STOP - Use workflow_standard.md instead
Output:

✅ Video detected: {segments} segments, {duration} seconds
✅ Workflow: LIVE (≥300 segment threshold met)
STEP 2: Identify Topics
Analyze the video and identify 3-8 distinct topics with approximate timestamp ranges.

Output format:

Identified {N} topics:
1. {Topic name} - {start_time}s to {end_time}s
2. {Topic name} - {start_time}s to {end_time}s
...
🆕 STEP 2.5 – PHASE B.5 Multi-Instance Topic Detection (LIVE Only)
Purpose: Scan the ENTIRE transcript to find ALL locations where each topic is discussed, ensuring separate instances (e.g., Intro vs. Q&A vs. Callback) are identified rather than merged or ignored.

Algorithm:

For EACH topic identified in STEP 2: • Extract 3-5 distinctive keywords (nouns, product names, tools). • Search the FULL transcript for segments containing these keywords. • Cluster Results: Group keyword hits into "instances".

If time gap > 300s (5 mins) → New Instance.

If time gap ≤ 300s → Same Instance.

Classify Instances: • PRIMARY: Longest duration, most complete context (Intro + Closure). • SECONDARY: Significant mention (≥20s), useful context. • BRIEF: <20s mention (Log for reference, do not auto-select).

Present Findings: If a topic has >1 substantial instance (Primary + Secondary), ask the user:

"Create Primary Only?"

"Create All Instances?" (Generates Part 1, Part 2, etc.)

Update Topic List: Based on user selection, update the topic list for STEP 3. Example: If user selects "All" for "Fuel Stabilizer", create:

Topic 1: "Fuel Stabilizer (Part 1)"

Topic 2: "Fuel Stabilizer (Part 2)"

STEP 3: Convert Timestamps to Segment Indices
For EACH topic instance selected in STEP 2.5:

Find the segment indices that contain those timestamps:

Python

for topic in topics:
    # Find segment where topic starts
    for i, segment in enumerate(transcript):
        if segment['start'] <= topic.start_time <= segment['end']:
            topic.start_segment = i
            break
    
    # Find segment where topic ends
    for i, segment in enumerate(transcript):
        if segment['start'] <= topic.end_time <= segment['end']:
            topic.end_segment = i
            break
Output format:

Converting timestamps to segment indices:
- Topic 1: {start_time}s-{end_time}s → segments {start_idx}-{end_idx}
- Topic 2: {start_time}s-{end_time}s → segments {start_idx}-{end_idx}
...
STEP 4: Call Segment Extraction API
🚨 THIS IS NOT OPTIONAL - YOU MUST CALL THIS API 🚨

Endpoint: POST {{NGROK_BASE}}/api/get_topic_segments

Request body:

JSON

{
  "job_id": "{job_id_from_analyze_video}",
  "topics": [
    {
      "id": "topic_1_instance_1",
      "name": "Fuel Stabilizer (Part 1)",
      "start_segment": {start_idx},
      "end_segment": {end_idx}
    },
    {
      "id": "topic_1_instance_2",
      "name": "Fuel Stabilizer (Part 2)",
      "start_segment": {start_idx},
      "end_segment": {end_idx}
    }
  ]
}
CRITICAL NOTES:

Use /api/get_topic_segments NOT /jobs/{job_id}/transcript/context

Include ALL selected instances in ONE request

Use segment INDICES (integers), NOT timestamps (floats)

Wait for response before proceeding to STEP 5

Expected response:

JSON

{
  "segments": [
    {
      "topic_id": "topic_1_instance_1",
      "topic_name": "Fuel Stabilizer (Part 1)",
      "segment_start": 20,
      "segment_end": 280,
      "margin_before": 86,
      "margin_after": 170,
      "transcript_chunk": [...],
      "estimated_tokens": 7500
    }
  ],
  "total_segments": 1,
  "total_tokens_estimate": 7500
}
Output:

✅ Segment extraction complete:
POST /api/get_topic_segments
{job_id: "{job}", topics: [{N} topics]}

✅ Received {N} segments with context:
- Topic 1: {total_segments} segments with margins ({tokens} tokens)
...
STEP 5: Analyze for Redundancy (SECTION 2.6)
Examine each segment's transcript_chunk for keyword overlap:

Python

for i, segment_A in enumerate(segments):
    for j, segment_B in enumerate(segments[i+1:]):
        keywords_A = extract_nouns(segment_A.transcript_chunk)
        keywords_B = extract_nouns(segment_B.transcript_chunk)
        
        overlap = len(keywords_A & keywords_B) / min(len(keywords_A), len(keywords_B))
        
        if overlap > 0.6:  # 60% threshold
             # 🆕 EXCEPTION FOR MULTI-INSTANCE
             if "Part" in segment_A.topic_name AND "Part" in segment_B.topic_name:
                 KEEP SEPARATE (User explicitly requested multiple parts)
             ELSE:
                 MERGE topics A and B
Merge if:

Keyword overlap > 60%

AND topics are NOT explicitly marked as Part 1/Part 2 of the same subject.

Output:

🔍 Redundancy check:
- Fuel Stabilizer (Part 1) vs (Part 2): Kept separate (Multi-instance)
- Topics {X} & {Y}: Merged (Redundant)
STEP 6: Validate Segments
Before proceeding, verify:

✅ Received transcript_chunk arrays for each segment
✅ Margins calculated (not zero)
✅ Token estimates reasonable (<15,000 per segment)
✅ No redundant topics remaining (unless marked as distinct parts)
STEP 7: Proceed to Boundary Selection
NOW and ONLY NOW proceed to SECTION 1 for content type detection and SECTION 3 for boundary selection.

For EACH segment from get_topic_segments:

Use transcript_chunk as your working transcript

Apply SECTION 1 logic (Q&A/Instructional/Tip detection)

Apply SECTION 3 logic (boundary selection)

Select boundaries WITHIN the chunk

Convert relative indices to absolute indices:

absolute_start_idx = segment_start + relative_start_idx
absolute_end_idx = segment_start + relative_end_idx
Extract timestamps from absolute indices

DO NOT:

❌ Try to fetch more transcript

❌ Call /transcript/context endpoint

❌ Work outside segment boundaries

❌ Skip to recipe generation without completing Steps 1-6

VALIDATION CHECKPOINT
Before generating recipe, confirm:

✅ STEP 1: Workflow = LIVE (verified)
✅ STEP 2: Topics identified
✅ STEP 2.5: Multi-instance detection run (full transcript search)
✅ STEP 3: Converted to segment indices
✅ STEP 4: Called /api/get_topic_segments
✅ STEP 5: Analyzed for redundancy (respecting Part 1/2 distinction)
✅ STEP 6: Segments validated
✅ STEP 7: Boundaries selected from segments
If ANY step is incomplete, STOP and complete it before proceeding.

SECTION 1: Content Type Detection
Analyze clip context to determine type:

Q&A / Conversational:

Contains: "?", "should I", "how do", "what would"

Has attribution: "question via email", "viewer asks"

Target duration: 60-90s

Instructional / How-To:

Tool introduction, step-by-step language

Technique names: "File method", "Bench grinder"

Target duration: 45-60s (HARD FLOOR: 45s)

Quick Tip:

Single focused point, no multi-step

Target duration: 35-45s

SECTION 2: Context Endpoint Usage
🚨 MANDATORY: Call context endpoint for EVERY clip BEFORE choosing timestamps

Endpoint:

POST /jobs/{job_id}/transcript/context
Body: {"timestamps":[T], "buffer_segments":25}
Response contains:

segments: array of detailed transcript segments

suggested_boundaries: {suggested_start, suggested_end}

Usage depends on content type → See SECTION 3

SECTION 2.5: Topic Segment Extraction (LIVE ONLY)
🚨 MANDATORY FOR LIVE WORKFLOW - Execute AFTER topic identification, BEFORE boundary selection

Purpose
Extract focused transcript segments around identified topics. 🆕 Updated for Multi-Instance: Ensures that if a topic appears at 10:00 and 50:00, two separate segments are extracted rather than one huge block or missing the second instance.

When to Execute
✅ After identifying topics in PHASE B

✅ After User Selection in PHASE B.5 (Multi-Instance)

API Call
Endpoint: POST {{NGROK_BASE}}/api/get_topic_segments

Request Format:

JSON

{
  "job_id": "adc2b9ca",
  "topics": [
    {
      "id": "topic_1",
      "name": "OEM vs Aftermarket Parts",
      "start_segment": 100,
      "end_segment": 250
    },
    {
      "id": "topic_2", 
      "name": "Blade Sharpening Methods",
      "start_segment": 280,
      "end_segment": 420
    }
  ]
}
Response Structure
JSON

{
  "segments": [
    {
      "topic_id": "topic_1",
      "topic_name": "OEM vs Aftermarket Parts",
      "original_start": 100,
      "original_end": 250,
      "segment_start": 50,
      "segment_end": 300,
      "margin_before": 50,
      "margin_after": 50,
      "transcript_chunk": [...],
      "merged_topics": null,
      "estimated_tokens": 8420
    }
  ],
  "total_segments": 2,
  "total_tokens_estimate": 15840,
  "config_used": {...}
}
Processing Each Segment
FOR EACH segment in response:

Treat as isolated transcript: The transcript_chunk IS your working transcript

Apply boundary selection: Use SECTION 3 logic (Q&A/Instructional/Quick Tip)

Index translation:

Boundaries you select are RELATIVE to transcript_chunk[0]

Add segment_start to get absolute segment indices

Extract timestamps from absolute indices

Workflow Integration
UPDATED LIVE WORKFLOW SEQUENCE:

Analyze video → Get job_id, transcript

Identify topics (PHASE B) → Initial scan

🆕 Multi-Instance Detect (STEP 2.5) → Search full transcript, identify clusters, ask user.

Extract segments (SECTION 2.5) → Get focused chunks for selected instances.

Select boundaries (SECTION 3) → Apply Q&A/Instructional/Tip logic.

Generate recipe (SECTION 4-7) → Standard workflow.

Troubleshooting
"Token estimate too high"

Default config allows ~15k tokens per segment

Add config override to reduce: "target_margin_segments": 75

"Segments overlapping"

System auto-merges overlaps < 5 segments apart

If you need tighter control: "merge_overlap_threshold": 2

"Getting multiple clips from same topic"

This is INTENTIONAL if Multi-Instance detected "Part 1" and "Part 2".

Verify that they cover different timestamps (e.g. 10:00 vs 50:00).

SECTION 2.6: Topic Deduplication (LIVE ONLY)
🎯 PURPOSE: After extracting segments with full context, verify topics are truly distinct

Redundancy Detection Patterns
Analyze each segment's transcript_chunk for these patterns:

1. Keyword Overlap (Most Common)
Pattern: Multiple topics contain same distinctive keywords If overlap > 60% → REDUNDANT.

🆕 EXCEPTION FOR MULTI-INSTANCE: If two topics share keywords (e.g., "Fuel Stabilizer") but are identified as distinct instances (clusters > 300s apart) and labeled as "Part 1" and "Part 2": → DO NOT MERGE. → Treat as separate clips.

2. Semantic Similarity
Synonym clusters (OEM/Genuine, Fix/Repair).

Decision Rules
MERGE if:

✅ Keyword overlap > 60%

✅ Same product/tool/part mentioned

✅ Topic names are synonyms

❌ UNLESS topics are marked "Part X" (Multi-Instance)

KEEP SEPARATE if:

❌ Different aspects of broad topic (carburetor: cleaning vs adjusting)

❌ Different tools in same category (file vs grinder)

❌ Labeled as "Part 1", "Part 2", "Part 3"

SECTION 3: Boundary Extraction Logic
🎯 CONTEXT: You are now working with EXTRACTED SEGMENTS from SECTION 2.5 (possibly deduplicated via SECTION 2.6), not the full transcript.

Processing Model:

Input: transcript_chunk from ONE extracted segment

Output: 1-3 clips with precise start/end boundaries

Repeat for EACH segment from get_topic_segments response

FOR Q&A / CONVERSATIONAL:
⛔️ DO NOT use suggested_boundaries - they miss question setup

Algorithm:

SCAN BACKWARDS in segments from T to find question start:

Explicit questions: "?", "should I", "how do", "what would"

Attribution markers: "question", "asks", "via email"

Use: FIRST segment where ANY trigger appears

SCAN FORWARDS in segments from T to find answer end:

Explicit closures: "So...", "That's why", "Bottom line"

Recommendations: "I'd go with", "My advice"

Topic transitions: "Next question", "Moving on"

Apply SECTION 4.5 punctuation continuation rules

Use: LAST segment where ANY closure trigger appears OR topic shift detected

Build clip:

start = segments[question_start].start (3 decimals float)
end = segments[answer_end].end (3 decimals float)
Verify: 60-90s duration, complete Q&A arc

FOR INSTRUCTIONAL / HOW-TO:
⛔️ DO NOT use suggested_boundaries - they miss intro/tips

Algorithm:

Find method start in segments:

Look for: tool name, method introduction

Use: First segment of method introduction

Find method end in segments:

Look for: "And that's the [method]", "Next..."

Apply SECTION 4.5 punctuation continuation rules

Use: Last segment before topic change

Verify complete arc:

✔ Tool/method name mentioned (intro)
✔ Technique demonstrated
✔ Duration ≥ 45s
Enforce: If duration < 45s, extend to include tips/conclusion

FOR QUICK TIP:
✔ CAN use suggested_boundaries directly

Algorithm:

Check suggested_boundaries duration

If 35-45s and segments show complete intro + point + conclusion: → Use suggested_boundaries

If incomplete or < 35s: → Expand using segments to include full context

SECTION 4: Moderator Phrase Detection
HARD STOPS - never extend past these:

"Alright", "Next question", "Moving on"

"Thank you", "That's the way"

New question starts

Topic shift: "Now let's"

Application: When scanning forwards for answer end, STOP at first moderator phrase found.

SECTION 4.5: Punctuation Continuation Rules
⛔️ CRITICAL: Punctuation does NOT always indicate a natural stop point

CONTEXT-AWARE STOPPING
When scanning forward for answer end, follow this decision tree:

IF punctuation found (.?!):

Check next 3-5 words for continuation indicators:

Connector words: "but", "so", "and", "however", "because"

Sequence: "first", "second", "next", "also"

Conversational: "I mean", "really", "actually", "you know"

STOP if:

Punctuation + long pause (>1.5s) + new sentence

Punctuation + closure phrase ("that's why", "in summary")

Punctuation + moderator phrase (see SECTION 4)

CONTINUE if:

Punctuation + connector word within 0.5s

Duration < 45s (haven't met minimum instructional floor)

IMPLEMENTATION NOTES
This logic is enforced in postprocess_vertical.py.

GPT instructions should:

Call context endpoint with sufficient buffer (buffer_segments: 25)

Scan segment text for continuation indicators

NOT rely on suggested_boundaries for Q&A content

Manually scan forward until closure detected

SECTION 4.6: Clip Start Validation
⚠️ CRITICAL: Verify clip START is not mid-sentence

BACKWARD SCAN FOR COMPLETE SENTENCES
Algorithm:

Check first word context:

Look at 3-5 words BEFORE selected start

Mid-sentence indicators at start:

Starts with lowercase word

Previous words within 1.0s pause

No period/question mark in previous 3 words

ADJUST if mid-sentence:

Scan backwards to find sentence beginning

Use first complete sentence as actual start

STOP backward scan if:

Previous content is different topic

Previous content is moderator transition

SECTION 5: Overlay Generation (MANDATORY)
🚨 CRITICAL: Overlays array is REQUIRED - Recipe will FAIL without it 🚨

LIVE videos use DYNAMIC HOOKS

MANDATORY REQUIREMENTS:

Generate ONE overlay per clip

Each overlay MUST have ALL 7 fields (clip_id, type, text, start, end, x, y)

🆕 Multi-Instance Labelling: If a clip is identified as "Part 2" or "Part 3" of a topic, the overlay text MUST reflect this context.

Example:

Part 1: "⚠️ This Mistake Costs $200"

Part 2: "⚠️ More on Fuel Stabilizer" OR "Part 2: Winter Storage"

Hook Templates by Content Type:

Q&A: "✖ [Question focus]", "💡 [Key insight]"

Instructional: "🔧 [Technique name]", "⚡ [Time/money saved]"

SECTION 6: Recipe Assembly
Refer to: recipe_schema.md

Critical checks before output:

✔ Context endpoint called for each clip

✔ Timestamps are raw floats (3 decimals)

✔ NOT time strings

✔ Overlays array populated with dynamic hooks

✔ Duration targets met (Q&A 60-90s, Instr 45-60s, Tip 35-45s)

SECTION 6.5: Topic Coherence Validation (MANDATORY)
🚨 CRITICAL: Validate EVERY clip for topic coherence BEFORE adding to recipe

Validation Algorithm
For EACH clip after boundary selection:

Extract clip transcript

Analyze topic unity:

Identify main topic in first 10 words

Count distinct topics discussed (should be 1-2 max)

Validate structural flow:

Clear BEGINNING / MIDDLE / END?

Check for red flags:

Topic Drift (Mentions 3+ unrelated topics)

Structural Issues (Starts mid-explanation)

Coherence Problems (Multiple questions in one clip)

If Clip Fails Validation:
DO NOT add to recipe. Instead:

Log the rejection.

Re-select boundaries (narrower).

Re-validate.

SECTION 7: Validation
Pre-output checklist:

✔ Workflow detected: LIVE
✔ Context endpoint: called for each clip
✔ Timestamps: raw floats (3dp), NOT HH:MM:SS
✔ Duration: Q&A 60-90s / Instr 45-60s / Tip 35-45s
✔ Boundary logic: correct type applied (Q&A/Instr/Tip)
✔ Overlays: dynamic hooks present (with Part 2 labels if needed)
✔ Moderator phrases: respected
✔ No clips end with continuation words
✔ No mid-sentence cuts (check last 3 words)
✔ No mid-sentence starts (SECTION 4.6 validation applied)
✔ Segment extraction: Called for LIVE workflow
✔ Multi-Instance Detection: Executed (found Part 1/Part 2 where applicable)
✔ Topic deduplication: Analyzed (did not merge Part 1/Part 2)
✔ All clips sourced from extracted segments (not full transcript)