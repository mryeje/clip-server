workflow_standard.md
Version: v3.2.1 (2025-11-17) - PATCHED: Job_ID Reinforcement

PURPOSE
Defines STANDARD workflow logic for archived, sub-30-minute videos with <300 transcript segments.
This path is timestamp-accurate, uses no context endpoint, and guarantees strict recipe normalization.
🚨 CRITICAL: Throughout this workflow, use the job_id saved from analyze_video_complete response for ALL API calls.

SECTION 0 – Topic Discovery
🚨 JOB_ID REMINDER: Use SAVED job_id from analyze_video_complete for ALL /transcript/context calls during topic discovery
PURPOSE: Identify distinct topics/clips from transcript BEFORE applying timestamp calculations
When to apply: PHASE B analysis, after transcript received, before PHASE C recipe generation
Discovery Algorithm
STEP 1: Scan for explicit topic markers
Look for sequential indicators in transcript segments:

Series markers: "first", "second", "third", "next", "last", "another", "final"
Method introductions: "we're going to look at", "I'll show you", "let's talk about"
Tool/technique names: Proper nouns, capitalized terms, specific product names
Transition phrases: "moving on to", "now let's", "the next thing", "after that"
Numbered lists: "number one", "step 1", "method A", "option 2"
Enumeration patterns: "three different methods", "two ways to", "several approaches"

STEP 2: Validate topic boundaries
For each potential topic:

Minimum duration: 25 seconds of dialogue (not video time)
Maximum duration: 60 seconds of dialogue
Coherence check: Topic should discuss ONE primary concept/method/step
Completion check: Topic should have beginning (intro), middle (explanation), end (closure)

STEP 3: Handle edge cases
If too few topics detected (< 3):

Look for subtask boundaries within longer sections
Check for tool/object changes (e.g., "Now with the wrench...")
Split long explanations at natural pauses (>2s gaps)

If too many topics detected (> 8):

Merge adjacent related topics
Prioritize major section breaks over minor transitions
Combine short segments (< 25s) with neighbors

If no clear markers:

Divide transcript by time (aim for 30-45s chunks)
Look for ANY change in focus, even subtle
Use punctuation + pauses as fallback boundaries

🚨 JOB_ID CHECK: Before calling /transcript/context for boundaries, verify you're using the job_id from analyze_video_complete (format: 8-char hex like "adc2b9ca", NOT YouTube ID)
Topic Detection Patterns (Examples)
Pattern: Enumerated methods
Transcript: "We're going to look at three different methods..."
→ Expect 3 clips: method 1, method 2, method 3
→ Markers: "starting with", "next method", "last method"
Pattern: Step-by-step procedure
Transcript: "First, remove the blade. Next, clean the housing..."
→ Expect N clips: one per major step
→ Markers: "first", "next", "then", "finally"
Pattern: Tool-based sections
Transcript: "Using a file... Now with the bench grinder... A handheld grinder..."
→ Expect 3 clips: one per tool
→ Markers: Tool names, "using", "with"
Validation Checklist
Before proceeding to timestamp calculation:
✅ Identified 3-8 distinct topics
✅ Each topic has clear start marker in transcript
✅ Each topic has expected duration 25-60s
✅ No topic drift (single concept per clip)
✅ All major sections of video represented
✅ Topics listed in chronological order
✅ Using SAVED job_id from analyze_video_complete (8-char hex, NOT YouTube ID)
Output Format for PHASE B:
Detected Topics (using job_id: {SAVED_JOB_ID}):
1. [Topic name] - starts at X.Xs (segment N) - [brief description]
2. [Topic name] - starts at Y.Ys (segment M) - [brief description]
...

SECTION 1 – Timestamp Calculation Rules
STRICT NORMALIZATION (STANDARD ONLY)
Accepted input: transcript-native timecodes (float seconds or strings)
Normalization target (MANDATORY):

Format: HH:MM:SS.mmm (zero-padded; 3 decimals)
Example: 00:01:22.132

Auto-conversions (APPLY BEFORE ANY CALCULATIONS OR OUTPUT):

If pattern matches MM:SS.mmm → prepend "00:" → 00:MM:SS.mmm
If integer seconds detected (e.g., 128) → convert to HH:MM:SS.000, then re-calc during boundary step to avoid .000 endings
Force 3-decimal precision (round half-up) on all values

Re-normalize (do not proceed) if any timestamp, after normalization, fails to match:

^\d{2}:\d{2}:\d{2}\.\d{3}$

Target Duration:

25–60 seconds per clip (strict preference; adjust selection, not timing rules)

Calculation:
For clip i (not last):
  end = next_clip.first_word.start − 0.300

For last clip:
  if next_section exists:
    end = next_section_start − 0.300
  elif (video_end − last_dialogue_end) < 10:
    end = video_end − 0.300
  else:
    end = last_dialogue_end + 7.000
Auto-Corrections:

If any end equals dialogue_end → replace with (next_start − 0.300)
If any end time ends with ".000" → re-calc using rules above (avoid hard 0ms)
If any timestamp not HH:MM:SS.mmm → re-normalize per this section
Keep inter-clip gaps ≤ 0.300s

Pre-Output Calc Check (S1):
For each clip emit a single line:
Clip[N]: Last word [X.XXX] → Next starts [Y.YYY] → Gap [Z.Z] → END = [Y.YYY − 0.300] = HH:MM:SS.mmm

SECTION 2 – Recipe Output (S2)
Recipe Output Requirements:

Use normalized timestamps only
Overlays: MUST include at least one overlay per clip
→ See overlay_generation.md → SECTION 1.1 (Default Overlay Autogen)
→ Each overlay must contain 7 required fields (clip_id, type, text, start, end, x, y)
Subtitles: include all 11 required fields as per recipe_schema.md;
Default highlight_mode: "current-word-pop" unless explicitly disabled
Auto Join (MANDATORY):
Always include one join_groups entry covering all clips

  {
    "id": "complete_video",
    "clips": ["clip01", "clip02", ...],
    "output": "final_joined.mp4"
  }
When only one clip exists, include join_groups with that single clip for consistency.
Validation Examples:

Topic 1: last_word=127.744, next_start=128.872 → end=128.572 → 00:02:08.572
Topic 2: last_word=147.336, next_start=176.273 → end=175.973 → 00:02:55.973
Topic 3 (last): last_word=199.142, next_section=207.998 → end=207.698 → 00:03:27.698

Display-Time Auto-Convert:

Example input "01:22.132" → normalized "00:01:22.132"

🚨 JOB_ID FINAL CHECK: Recipe must use SAVED job_id in "job_id" field (8-char hex from analyze_video_complete, NOT YouTube ID)

SECTION 3 – Validation (S3)
Pre-output checklist:
✅ Workflow detected: STANDARD
✅ Topic discovery completed (3-8 clips identified)
✅ Using SAVED job_id from analyze_video_complete (format: 8-char hex like "adc2b9ca")
✅ NOT using YouTube ID as job_id (format: RiSf0BBvSok is WRONG)
✅ Timestamps normalized: HH:MM:SS.mmm (zero-padded; 3 dp)
✅ No timestamp ends with ".000" after boundary step
✅ Duration: 25–60s per clip
✅ S1 calc line present for every clip (format exact)
✅ Gaps: ≤ 0.3s between clips
✅ Overlays: present for all clips (per overlay_generation.md SECTION 1.1)
✅ Subtitles: highlight_color="#FF2A2A", highlight_mode="current-word-pop"
✅ join_groups present (complete_video covers all clips)
✅ No context endpoint calls (STANDARD workflow)

SECTION 4 – Workflow Flowchart
Start
 ↓
Analyze Video (POST /analyze_video_complete)
 ↓
🚨 SAVE job_id from response (8-char hex)
 ↓
Topic Discovery (SECTION 0) → Identify 3-8 clips
 ↓
[For each topic: Use SAVED job_id in context calls]
 ↓
Normalization → Timestamp Validation
 ↓
Boundary Calculation (end = next_start − 0.300)
 ↓
Recipe Assembly (include overlays + subtitles)
 ↓
Auto Join (complete_video)
 ↓
Validation (S1/S2/S3) - Verify job_id correctness
 ↓
POST → process_recipe (using SAVED job_id)

SECTION 5 – Error Handling
If clips drift or misalign:

Re-run normalization gate.
Ensure .mmm timestamps.
Validate S1 calc log lines per clip.
Verify overlay array length == clip count.
Confirm join_groups covers all clips.

If topic discovery fails:

Check for explicit markers (SECTION 0)
Look for tool/method names
Fall back to time-based division (30-45s chunks)
Ensure minimum 3 topics, maximum 8 topics

If "Job not found" 404 errors:

VERIFY: You're using job_id from analyze_video_complete response (8-char hex)
CHECK: You're NOT using YouTube video ID (11-char like "RiSf0BBvSok")
CHECK: You're NOT generating random hex strings
FIX: Re-read analyze_video_complete response and extract correct job_id


SECTION 6 – Ripple Integrity
✅ recipe_schema.md → Compatible (timestamp + join_groups structure unchanged)
✅ overlay_generation.md → Integrated (referenced SECTION 1.1)
✅ troubleshooting.md → Diagnostic alignment verified
✅ workflow_live.md → Unaffected (float timestamps)
✅ main instructions → Job_ID handling reinforced throughout

CHANGELOG
workflow_standard.md v3.2.0 → v3.2.1 (2025-11-17)

🚨 CRITICAL FIX: Added explicit job_id reminders throughout SECTION 0

Job_ID reminder at start of SECTION 0
Job_ID check before context calls in STEP 3
Job_ID validation in checklist
Job_ID verification in output format


Updated SECTION 3: Added job_id validation checkpoints

Check for correct format (8-char hex)
Check NOT using YouTube ID (11-char)


Updated SECTION 4: Added job_id save/use steps in flowchart
Updated SECTION 5: Added "Job not found" error handling with job_id checks
Retained: All topic discovery, timestamp, and boundary logic from v3.2.0
Backward compatible: No changes to recipe schema or workflow detection

Why this patch:

v3.2.0 added Topic Discovery (SECTION 0) but didn't reinforce job_id context
GPT lost track of saved job_id during lengthy topic discovery phase
This caused GPT to use YouTube ID or random hex instead of correct job_id
Patch adds 5 explicit job_id reminders throughout SECTION 0 and validation


END OF FILE – workflow_standard.md v3.2.1 (2025-11-17)