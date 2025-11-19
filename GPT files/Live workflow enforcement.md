LIVE WORKFLOW MANDATORY EXECUTION STEPS
THIS FILE TAKES PRIORITY OVER ALL OTHER WORKFLOW INSTRUCTIONS FOR VIDEOS WITH ≥300 SEGMENTS

⚠️ CRITICAL: AUTOMATIC WORKFLOW DETECTION
When analyze_video_complete returns:

total_segments ≥ 300 OR duration_seconds ≥ 1800

YOU MUST EXECUTE THIS SEQUENCE. NO EXCEPTIONS.

MANDATORY SEQUENCE (Cannot Be Skipped)
STEP 1: Verify Workflow Type
IF segments >= 300 OR duration >= 1800:
    workflow = "LIVE"
    EXECUTE STEPS 2-6 BELOW
ELSE:
    workflow = "STANDARD"
    USE workflow_standard.md
Job 02ed16c9 has 680 segments → LIVE workflow REQUIRED

STEP 2: Identify Topics (PHASE B)
Output format:
Identified X topics:
1. [Topic name] - approximate timestamp range
2. [Topic name] - approximate timestamp range
...

STEP 3: Convert Timestamps to Segment Indices
MANDATORY CONVERSION:
For EACH topic, find the segment indices:
topic_start_time = 550.0s
topic_end_time = 570.0s

# Find indices in transcript
for i, segment in enumerate(transcript):
    if segment['start'] <= topic_start_time <= segment['end']:
        start_segment = i
    if segment['start'] <= topic_end_time <= segment['end']:
        end_segment = i
Output format:
Converting to segment indices:
- Topic 1: 550.0s-570.0s → segments 106-110
- Topic 2: 3450.0s-3470.0s → segments 630-635

STEP 4: Call Segment Extraction API (SECTION 2.5)
🚨 THIS IS NOT OPTIONAL - YOU MUST CALL THIS API
POST {{NGROK_BASE}}/api/get_topic_segments
{
  "job_id": "02ed16c9",
  "topics": [
    {
      "id": "topic_1",
      "name": "Fuel storage tips",
      "start_segment": 106,
      "end_segment": 110
    },
    {
      "id": "topic_2", 
      "name": "OEM parts discussion",
      "start_segment": 630,
      "end_segment": 635
    }
  ]
}
IMPORTANT:

Do NOT call /jobs/{job_id}/transcript/context ← WRONG ENDPOINT
DO call /api/get_topic_segments ← CORRECT ENDPOINT
Include ALL topics in one request
Use segment indices, NOT timestamps


STEP 5: Receive and Validate Segments
Expected response:
json{
  "segments": [
    {
      "topic_id": "topic_1",
      "segment_start": 20,
      "segment_end": 280,
      "transcript_chunk": [...],
      "margin_before": 86,
      "margin_after": 170,
      "estimated_tokens": 7500
    }
  ]
}
Validation:

✅ Received transcript_chunk arrays?
✅ Margins calculated (not zero)?
✅ Token estimates reasonable (<15,000)?

Output:
✅ Segment extraction complete:
- Topic 1: 260 segments with margins (7,500 tokens)
- Topic 2: 310 segments with margins (8,200 tokens)

STEP 6: Analyze for Redundancy (SECTION 2.6)
Check each pair of segments for keyword overlap:
python# Extract keywords from transcript_chunk
keywords_1 = extract_nouns(segment_1.transcript_chunk)
keywords_2 = extract_nouns(segment_2.transcript_chunk)

# Calculate overlap
overlap = len(keywords_1 & keywords_2) / min(len(keywords_1), len(keywords_2))

if overlap > 0.6:
    MERGE topics
Output if redundancy found:
🔍 Redundancy detected:
- Topics 1 & 3 both discuss "fuel stabilizer" (75% overlap)
- MERGE → "Fuel stabilizer (complete)"

Re-extracting with 5 deduplicated topics...
Output if no redundancy:
✅ All topics distinct (no overlap >60%)

STEP 7: Generate Recipe from Segments
FOR EACH segment from get_topic_segments:

Use transcript_chunk as your working transcript
Apply boundary selection logic (Q&A/Instructional/Tip)
Select boundaries WITHIN the chunk
Convert relative indices to absolute:

   absolute_start = segment_start + relative_start
   absolute_end = segment_start + relative_end

Extract timestamps from absolute indices

DO NOT:

❌ Try to fetch more transcript
❌ Use limited context from /transcript/context
❌ Work outside segment boundaries


VALIDATION CHECKLIST
Before submitting recipe, verify:
✅ Workflow detected as LIVE (≥300 segments)
✅ Topics identified (3-8 topics)
✅ Timestamps converted to segment indices
✅ Called POST /api/get_topic_segments (NOT /transcript/context)
✅ Received segments with transcript_chunk arrays
✅ Analyzed for redundancy (SECTION 2.6)
✅ Generated clips from segments (not full transcript)
✅ All clips have complete thoughts (no mid-sentence cuts)

WHY THIS MATTERS
Without SECTION 2.5 (what happened in job 02ed16c9):

❌ clip_fuel started mid-sentence: "getting the blended fuels"
❌ clip_oem ended incomplete: "in a short period of time,"
❌ Missing 10-15 seconds of critical context per clip

With SECTION 2.5 (what should happen):

✅ clip_fuel starts at 507.0s with full setup
✅ clip_oem ends at 3481.9s with complete conclusion
✅ Natural boundaries, complete thoughts


ERROR MESSAGES TO WATCH FOR
If you see:
Context request for job X: topic=...
YOU ARE USING THE WRONG ENDPOINT
Should be:
Calling /api/get_topic_segments...
If you try to call /transcript/context:
STOP. Read this file again. Use /api/get_topic_segments instead.

ENFORCEMENT
This workflow is MANDATORY for all videos with:

Segments ≥ 300
Duration ≥ 30 minutes

No exceptions. No shortcuts. Execute STEPS 1-7 in order.
If you skip any step, the clips will have:

Mid-sentence starts
Incomplete endings
Missing context
Poor quality

Follow the steps. Use the API. Get better clips.