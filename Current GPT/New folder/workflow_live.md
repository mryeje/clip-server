WORKFLOW_LIVE.md v4.0.0
For videos: duration ≥ 1800s OR segments ≥ 300

SECTION 0: Video Length Detection
Analyze transcript to determine buffer size and menu behavior:

SHORT LIVE (1800s ≤ duration < 3600s OR 300 ≤ segments < 600):

Buffer: 25 segments (50 total with before/after)
Menu: 5-12 major topics (~5min sections)
Selection: Optional (auto-generate suggestions if user doesn't specify)
Max duration: 90s per clip
Shorts suggestions: 5-8 clips (giveaways > safety > comparisons > Q&A > tips)

LONG LIVE (duration ≥ 3600s AND segments ≥ 600):

Buffer: 75 segments (150 total with before/after)
Menu: 15-20 major topics (~5min sections)
Selection: MANDATORY (present menu and WAIT for user choice)
Max duration: 180s per clip (split into Part 1/2 if needed)
Process: Selected topics only


SECTION 1: Menu Generation
For SHORT LIVE:

Read segments_overview (first 50 segments)
Identify 5-12 major topics
Generate video summary (3-4 sentences)
Auto-suggest shorts (5-8 clips)
Ask: "Which to create?" (optional - can proceed with suggestions)

Example output:
Video Summary:
Tom demonstrates seasonal snowblower maintenance, covering fuel system care, 
carburetor cleaning, and proper storage techniques for off-season equipment.

Major Topics:
1. [00:05:30] Fuel system maintenance
2. [00:11:20] Carburetor cleaning
3. [00:18:45] Spark plug replacement
4. [00:24:10] Belt tension adjustment
5. [00:28:30] Storage preparation

Shorts Suggestions:
1. Quick tip: Fuel stabilizer best practices
2. Safety: Always disconnect spark plug first
3. Comparison: OEM vs aftermarket parts
4. Q&A: How long do snowblowers last?
5. Giveaway: Contest rules and entry

Which would you like to create? (or I can proceed with these suggestions)

For LONG LIVE:

Read segments_overview (first 50 segments)
Identify 15-20 major topics (~5min sections each)
Generate video summary (3-4 sentences)
Present numbered menu with timestamps
WAIT for user selection (mandatory)
Process selected topics only

Example output:
Video Summary:
This 90-minute livestream covers comprehensive small engine maintenance, 
viewer Q&A about equipment longevity, troubleshooting diagnostics, and 
seasonal preparation techniques for winter equipment.

Found 18 topics in this 90-minute video:

1. [00:05:30] Fuel system maintenance
2. [00:11:20] Carburetor cleaning
3. [00:18:45] Spark plug replacement
4. [00:24:10] Belt tension adjustment
5. [00:28:30] Blade sharpening techniques
6. [00:34:15] Q&A: Equipment lifespan
7. [00:41:00] Q&A: OEM vs aftermarket parts
8. [00:48:20] Starter rope replacement
9. [00:53:40] Oil change procedures
10. [00:59:10] Air filter maintenance
11. [01:05:30] Q&A: Storage best practices
12. [01:12:45] Bearing lubrication
13. [01:18:20] Compression testing
14. [01:24:00] Q&A: Troubleshooting won't start
15. [01:31:15] Seasonal prep checklist
16. [01:38:00] Q&A: Fuel mixing ratios
17. [01:44:30] Safety equipment review
18. [01:51:20] Giveaway announcement

Which topics would you like as shorts? (e.g., "1,3,5,7" or "6-9,14")


SECTION 2: Context Endpoint Usage
🚨 MANDATORY: Call context endpoint for EVERY selected clip BEFORE choosing timestamps

Endpoint:
POST /jobs/{job_id}/transcript/context
Body: {
  "approximate_timestamp": <topic_midpoint>,
  "buffer_segments": <25 or 75 based on video length>
}

Buffer size:

SHORT LIVE: buffer_segments: 25
LONG LIVE: buffer_segments: 75

Response contains:

segments: array of detailed transcript segments
suggested_boundaries: {suggested_start, suggested_end} (use cautiously - see SECTION 3)


SECTION 3: Boundary Extraction Logic

Content Type Detection
Analyze clip context to determine type:

Q&A / Conversational:

Contains: "?", "should I", "how do", "what would"
Has attribution: "question via email", "viewer asks"
Target duration: 60-90s (SHORT LIVE) or 60-120s (LONG LIVE)

Instructional / How-To:

Tool introduction, step-by-step language
Technique names: "File method", "Bench grinder"
Target duration: 45-60s (HARD FLOOR: 45s)

Quick Tip:

Single focused point, no multi-step
Target duration: 35-45s


FOR Q&A / CONVERSATIONAL:

⛔️ DO NOT use suggested_boundaries - they miss question setup

Algorithm:

SCAN BACKWARDS in segments from T to find question start:

Explicit questions: "?", "should I", "how do", "what would", "can you", "could I", "would it"
Attribution markers: "question", "asks", "via email", "someone asked", "viewer asks"
Topic introductions: "what's your take", "tell me about", "could you explain", "your thoughts on"
Implicit questions: "I'm wondering", "I'm curious", "here's a question", "wondering about"
Host setup phrases: "next question", "good question", "interesting one", "here's one"
Clarification requests: "can you clarify", "what do you mean", "explain why", "help me understand"
Opinion requests: "what would you do", "your opinion on", "recommend for", "suggest for"
Pause detection: >2.0s silence BEFORE question word (indicates topic boundary)
Use: FIRST segment where ANY trigger appears

Stop backward scan if:

Previous topic/question detected (don't cross boundaries)
Host transition phrase found ("moving on", "next up", "alright")
Total backward scan > 20 seconds (likely missed the start)


SCAN FORWARDS in segments from T to find answer end:

Explicit closures: "So...", "That's why", "Go with", "In summary", "Bottom line"
Summary phrases: "To sum up", "In short", "Basically", "Long story short"
Implied closures: "Hope that helps", "There you go", "You'll see", "That should do it"
Recommendations: "I'd go with", "My advice", "I recommend", "Your best bet", "I suggest"
Natural endings: "And you're done", "That's it", "Simple as that", "Pretty straightforward"
Reassurance phrases: "You'll be fine", "Should work great", "Can't go wrong", "You're all set"
Trailing conversational: "Pretty much", "That's about it", "Yeah", "For sure", "Definitely"
Topic transitions: "Next question", "Moving on", "Alright", "Let's talk about"
New question starts: "?", "should I", "how do", "can you" (indicates answer ended)
Long pause: >2.5s after sentence end (indicates natural break)
Apply SECTION 4.5 punctuation continuation rules (AFTER checking for closures)
Use: LAST segment where ANY closure trigger appears OR topic shift detected

Stop forward scan if:

Clear topic shift detected (moderator phrase, new question)
Closure phrase found + met minimum duration
Total forward extension > 30 seconds from closure (answer probably ended)


Build clip:

   start = segments[question_start].start (3 decimals float)
   end = segments[answer_end].end (3 decimals float)

Verify: 60-90s duration (SHORT) or 60-120s (LONG), complete Q&A arc

Example:
User timestamp: 3450s
Context returns segments 605-640

BACKWARDS scan from 3450s:
  segment 625 @ 3450s: "don't waste money on aftermarket"
  segment 610 @ 3363s: "should I bite the bullet?" ← QUESTION

FORWARDS scan from 3450s:
  segment 635 @ 3483s: "You'll get to know it very well."
  segment 638 @ 3491s: "keep your machine running" ← CONCLUSION

Result: start=3363.000, end=3491.590 (128.59s complete Q&A)


FOR INSTRUCTIONAL / HOW-TO:

⛔️ DO NOT use suggested_boundaries - they miss intro/tips

Algorithm:

Find method start in segments:

Look for: tool name, method introduction
Look for: "Next...", "Using...", "Another way..."
Use: First segment of method introduction


Find method end in segments:

Look for: "And that's the [method]"
Look for: transition to next method
Look for: summary/tips completed
Apply SECTION 4.5 punctuation continuation rules
Use: Last segment before topic change


Verify complete arc:

   ✓ Tool/method name mentioned (intro)
   ✓ Setup/preparation described
   ✓ Technique demonstrated
   ✓ Tips or conclusion provided
   ✓ Duration ≥ 45s

Build clip:

   start = segments[method_start].start (3 decimals float)
   end = segments[method_end].end (3 decimals float)

Enforce: If duration < 45s, extend to include tips/conclusion


FOR QUICK TIP:

✓ CAN use suggested_boundaries directly

Algorithm:

Check suggested_boundaries duration
If 35-45s and segments show complete intro + point + conclusion:
→ Use suggested_boundaries
If incomplete or < 35s:
→ Expand using segments to include full context


SECTION 4: Moderator Phrase Detection

HARD STOPS - never extend past these:

"Alright", "Next question", "Moving on"
"Thank you", "That's the way", "Go with", "All right"
New question starts
Topic shift: "Now let's", "Moving on to"
Pause > 3s after dialogue

Application:
When scanning forwards for answer end, STOP at first moderator phrase found.


SECTION 4.5: Punctuation Continuation Rules

⛔️ CRITICAL: Punctuation does NOT always indicate a natural stop point

CONTEXT-AWARE STOPPING

When scanning forward for answer end, follow this decision tree:

IF punctuation found (.?!):

Check next 3-5 words for continuation indicators:

Connector words: "but", "so", "and", "however", "because", "then"
Elaboration: "for example", "in fact", "specifically"
Sequence: "first", "second", "next", "also"
Contrast: "on the other hand", "alternatively"
Conversational: "I mean", "really", "actually", "you know", "like I said"
Clarification: "in other words", "what I mean is", "to put it differently"
Emphasis: "the key is", "the point is", "the thing is"


STOP if:

Punctuation + long pause (>1.5s) + new sentence
Punctuation + closure phrase ("that's why", "in summary", "so there you go")
Punctuation + moderator phrase (see SECTION 4)
Punctuation + topic shift detected
Duration extended 35+ content words already


CONTINUE if:

Punctuation + connector word within 0.5s
Punctuation + elaboration within 1.0s
Mid-explanation (no closure indicators)
Duration < 45s (haven't met minimum instructional floor)


EXAMPLES

Example 1: CONTINUE past punctuation
Transcript: "First, disconnect the spark plug wire. Then you'll want to remove..."
                                                    ↑
Analysis:
- Punctuation: YES (.)
- Next word: "Then" (sequence indicator)
- Pause: 0.3s (short)
- Closure phrase: NO
Decision: CONTINUE (mid-procedure)

Example 2: STOP at punctuation
Transcript: "...tighten it to 15 foot-pounds. That's the proper way to do it."
                                              ↑
Analysis:
- Punctuation: YES (.)
- Next phrase: "That's the proper" (closure indicator)
- Duration: 68s (meets minimum)
- Closure phrase: YES
Decision: STOP (answer complete)

Example 3: CONTINUE past punctuation (insufficient duration)
Transcript: "Remove the old blade. Clean the mounting surface..."
                                  ↑
Analysis:
- Punctuation: YES (.)
- Duration so far: 23s
- Minimum: 45s for instructional
- Next word: "Clean" (continuation of procedure)
Decision: CONTINUE (haven't met minimum)


CLOSURE PHRASE LIBRARY

Phrases that indicate answer completion (ALWAYS stop after these):

Summary phrases:

"So that's the way...", "That's how you...", "That's the proper..."
"In summary...", "To sum up...", "Bottom line..."
"And that's it", "That's all there is to it"

Recommendation phrases:

"I recommend...", "My advice is...", "I'd suggest..."
"Go with...", "Stick with...", "Your best bet is..."

Transition phrases:

"Moving on...", "Next question...", "Alright, so..."
"Now let's...", "Let me show you...", "Another thing..."


IMPLEMENTATION NOTES

This logic is enforced in postprocess_vertical.py during sentence completion extension.

GPT instructions should:

Call context endpoint with sufficient buffer (25 or 75 based on video length)
Scan segment text for continuation indicators
NOT rely on suggested_boundaries for Q&A content
Manually scan forward until closure detected

Validation:
After generating clip boundaries, check:
✓ Clip doesn't end mid-sentence with obvious continuation
✓ Clip duration meets minimum for content type
✓ Last sentence has closure indicators OR topic shift detected


SECTION 4.6: Clip Start Validation

⚠️ CRITICAL: Verify clip START is not mid-sentence

BACKWARD SCAN FOR COMPLETE SENTENCES

When GPT selects a start timestamp, validate it:

Algorithm:

Check first word context:

Look at 3-5 words BEFORE selected start
Check if they form a complete prior sentence


Mid-sentence indicators at start:

Starts with lowercase word (not "So", "And", "But" at sentence start)
Previous words within 1.0s pause
No period/question mark in previous 3 words
Starts with continuation of thought


ADJUST if mid-sentence:

Scan backwards to find sentence beginning
Look for: capital letter start, prior punctuation, topic boundary
Use first complete sentence as actual start
Maximum backward extension: 10 seconds


STOP backward scan if:

Previous content is different topic
Previous content is moderator transition
Long pause (>2.0s) indicates natural break


EXAMPLES

Example 1: Mid-sentence start detected
Selected: 2844.4s "pretty much as long as you're going to be blowing snow"
         ^
         lowercase start, no prior punctuation
         
Scan backward:
  2838.2s: "So the key is if they're maintained, one snowblower can last you..."
  ^
  Capital "So", follows punctuation at 2838.15s
  
Decision: ADJUST start to 2838.2s (full sentence)

Example 2: Valid sentence start
Selected: 2850.2s "It's all about that maintenance feature."
         ^
         Capital "It's", prior punctuation at 2849.95s
         
Decision: ACCEPT as-is (sentence start)

Example 3: Don't extend across topic boundary
Selected: 3450.3s "don't waste money on aftermarket"
Previous: 3445.8s "Next question from email..."
         ^
         Moderator phrase, topic boundary
         
Decision: ACCEPT as-is (don't extend across boundary)


IMPLEMENTATION

Apply this validation:

AFTER calling context endpoint
BEFORE finalizing clip boundaries
FOR ALL clip types (Q&A, Instructional, Tips)

Validation checklist:
✓ First 3 words form grammatically complete start
✓ OR starts with capital letter + prior punctuation
✓ OR follows moderator phrase (natural break)
✓ Does NOT start mid-explanation without context


SECTION 4.7: Clip Splitting (LONG LIVE only)

Trigger: Clip duration > 180s (3 minutes)

When to split:

LONG LIVE videos only (SHORT LIVE max is 90s)
Complete topics that naturally exceed 3 minutes
Multi-step procedures with clear midpoint

How to split:

Find natural break point:

Look for moderator pause
Step completion ("Now that's done...")
Topic sub-section transition
Aim for 90-120s per part


Create two clips:

   Original: "Complete engine rebuild" (220s)
   
   Split to:
   - Part 1: "Engine rebuild: Disassembly" (110s)
   - Part 2: "Engine rebuild: Reassembly" (110s)

Overlay requirements:

Part 1 overlay: "🔧 [Topic] - Part 1"
Part 2 overlay: "🔧 [Topic] - Part 2"


Validation:

Each part 45-120s
Each part has complete thought
Natural transition between parts
Both parts included in recipe


Example:
Original clip: 3450.0 - 3670.0 (220s)
Natural break at: 3560.0 (tool change moment)

Part 1: 3450.0 - 3560.0 (110s) - "Disassembly & inspection"
Part 2: 3560.0 - 3670.0 (110s) - "Reassembly & testing"


SECTION 5: Overlay Generation (MANDATORY)

🚨 CRITICAL: Overlays array is REQUIRED - Recipe will FAIL without it 🚨

LIVE videos use DYNAMIC HOOKS

Refer to: overlay_generation.md → SECTION: Live Stream Hooks

MANDATORY REQUIREMENTS:

Generate ONE overlay per clip (overlays.length MUST === clips.length)
Each overlay MUST have ALL 7 fields:

clip_id (must match clips[].id)
type (always "text")
text (psychological hook: curiosity gap, loss aversion, specific numbers)
start (always 0.5)
end (always 5.0)
x (always "center")
y (always "top")


Example overlay for LIVE Q&A:
json{
  "clip_id": "clip01",
  "type": "text",
  "text": "⚠️ This Mistake Costs $200",
  "start": 0.5,
  "end": 5.0,
  "x": "center",
  "y": "top"
}

Hook Templates by Content Type:

Q&A: "✖ [Question focus]", "💡 [Key insight]", "⚠️ [Warning/mistake]"
Instructional: "🔧 [Technique name]", "⚡ [Time/money saved]", "✓ [Success metric]"
Quick Tip: "💰 Save $$", "⏱️ Takes X seconds", "🎯 Pro Method"


PRE-OUTPUT VALIDATION:
✅ overlays array exists
✅ overlays.length === clips.length
✅ Every overlay has all 7 fields
✅ Every clip_id matches a clips[].id
✅ type="text" for all
✅ start=0.5, end=5.0 for all
✅ x="center", y="top" for all

If ANY validation fails: STOP and fix overlays before outputting recipe


SECTION 6: Recipe Assembly

Refer to: recipe_schema.md

Critical checks before output:

✓ Context endpoint called for each clip (check logs)
✓ Timestamps are raw floats (3 decimals): 506.990, 3326.873
✓ NOT time strings (NO "HH:MM:SS" format for LIVE)
✓ Overlays array populated with dynamic hooks
✓ Subtitles block complete (ALL 11 fields)
✓ Duration targets met:

Q&A: 60-90s (SHORT) or 60-120s (LONG)
Instructional: 45-60s
Tips: 35-45s
Clips >180s split into parts (LONG only)

✓ join_groups includes ALL selected clips


SECTION 6.5: Topic Coherence Validation (MANDATORY)

🚨 CRITICAL: Validate EVERY clip for topic coherence BEFORE adding it to the recipe

Purpose:
Ensure each clip covers a single, coherent topic from start to finish – even when pulled from long, messy live streams.

Run this AFTER boundary selection (SECTION 3 + SECTION 4.x) and BEFORE the final checks in SECTION 7.

VALIDATION ALGORITHM

For EACH clip after you’ve chosen start/end:

1. Extract clip transcript

Use the segments returned by the context endpoint that fall inside the final boundaries:

- Identify all segments where:
  - segment.start >= clip.start AND
  - segment.end   <= clip.end

- Build a local transcript:
  transcript = segments_in_clip.text joined with spaces

This transcript is the ONLY text used for topic coherence checks.

2. Analyze topic unity

Check whether the clip feels like “one thing”:

- Identify the main topic or question from the first 10–15 words
- Scan the entire transcript and count how many distinct topics are discussed:
  - Allow 1–2 closely related sub-points (LIVE is conversational)
  - More than that = likely topic drift

For Q&A clips:

- Verify the answer clearly addresses the question posed at the beginning
- If the question is “Should I do X or Y?” but the clip mostly explains topic Z, this FAILS.

3. Check structural flow (Beginning → Middle → End)

The clip should have:

- Beginning: setup / question / context
- Middle: explanation, reasoning, or demonstration
- End: closure, recommendation, or natural topic break

Confirm that:

- The beginning is understandable without missing critical context
- The middle doesn’t jump to an unrelated topic
- The end feels like a wrap-up, not a cut-off mid-thought

4. Scan for RED FLAGS

❌ Topic Drift

- Mentions 3+ distinct, unrelated topics in a single clip
- Question about Topic A, but the answer spends most time on Topic B
- “Stacked” mini-topics such as:
  - cleaning → spark plug → carburetor all in one clip
- Contains phrases that clearly introduce another topic:
  - “but first…”, “before that…”, “after that we’ll talk about…”
  - “then there’s a different issue…”

❌ Structural Issues

- Clip starts mid-explanation with no setup:
  - Starts with continuation words: “and then”, “also”, “so yeah”, “but if you…”
  - Refers to previous context not in this clip (“like I said earlier…”)
- Clip ends mid-explanation without closure:
  - Ends on a partial thought (“and then you just…”) or obvious continuation
- Includes moderator/transition phrases inside the clip:
  - “next question…”
  - “moving on…”
  - “different topic…”
  - “now let’s talk about…”

❌ Coherence Problems

- Multiple distinct questions in a single clip:
  - “Should I use synthetic oil?” → answered
  - “Can I mix oil types?” → also answered
  - “What about 2-stroke…” → starts a third
- Answer does not clearly address the question shown at the start
- A viewer would struggle to answer: “What was this clip about in one sentence?”

❌ Boundary Problems

- Clip START:
  - Begins with continuation terms: “and”, “also”, “then”, “but”, “so anyway…”
  - Clearly depends on missing context (“like I mentioned before”, “as we said earlier”)
- Clip END:
  - Ends with obvious continuation terms: “but…”, “however…”, “and another thing…”
  - Contains a long pause (>3s) followed by a different topic inside the clip
- For LONG LIVE:
  - A single clip spills across two clearly separate menu topics

If ANY red flag is triggered, the clip FAILS coherence validation.

IF CLIP FAILS VALIDATION

❌ DO NOT add the clip to the recipe yet.

Instead:

1. Log the reason (conceptually, for debugging), e.g.:

   "❌ Clip rejected – Topic Drift: discusses blade sharpening AND carburetor maintenance"

2. Re-select boundaries:

   - If topic drift:
     - Narrow the clip to ONLY the strongest single topic or question
     - For example, keep just the “OEM vs aftermarket” section and drop the carburetor tangent
   - If structural issue:
     - Move the start forward to the true beginning of the explanation or question
     - Or move the end backward to the first natural closure / recommendation
   - If coherence problem:
     - Make sure the clip’s beginning question and the rest of the transcript are about the same thing
   - If multiple questions:
     - Prefer to isolate ONE question + answer per clip
     - If needed, create separate clips for each question (using separate context calls)

3. Re-run coherence validation:

   - Re-apply this entire SECTION 6.5 to the new boundaries
   - Repeat until clip passes OR you’ve tried a reasonable number of times (e.g., 3 attempts)

4. If it still fails after multiple attempts:

   - Skip this clip for the recipe
   - LIVE content is messy; it’s better to skip a confusing region than ship a bad clip

EXAMPLES

Example 1 – FAILED: Topic Drift

Transcript (simplified):
  “…and after you clean it, the next thing is to check the spark plug.
   Make sure it’s gapped correctly. Then we’ll talk about carburetor maintenance…”

Analysis:
- Topics: cleaning → spark plug → carburetor (3 distinct topics) ❌
- Ends on “we’ll talk about carburetor maintenance” (transition) ❌
- No clean closure inside this range ❌

Decision: REJECT

Fix: tighten boundaries around only the spark plug section, or only the carburetor section – not both.


Example 2 – PASSED: Coherent Q&A

Transcript (simplified):
  “Should I buy OEM or aftermarket parts? Great question.
   For critical components like blades and belts, I always recommend OEM.
   They’re more expensive but last 3x longer.
   For things like air filters, aftermarket is fine.
   So go with OEM for critical components. That’s my advice.”

Analysis:
- Single topic: OEM vs aftermarket ✅
- Clear question at the start ✅
- Middle: tradeoffs + examples ✅
- End: strong recommendation + closure phrase ✅
- No topic drift or extra questions ✅

Decision: ACCEPT


Example 3 – FAILED: Multiple Questions

Transcript (simplified):
  “Should I use synthetic oil? Yes, synthetic is better for modern engines.
   Can I mix oil types? No, never mix conventional and synthetic.
   What about 2-stroke…”

Analysis:
- Contains multiple distinct Q&A pairs ❌
- Should be separate clips ❌

Decision: REJECT

Fix:
- Clip A: “Should I use synthetic oil?”
- Clip B: “Can I mix oil types?”


IMPLEMENTATION NOTES

When to run this:

- AFTER you have candidate boundaries from:
  - Q&A logic (SECTION 3)
  - Instructional / How-To logic (SECTION 3)
  - Quick Tip logic (SECTION 3 / suggested_boundaries)
- BEFORE final recipe validation in SECTION 7

Checklist for each clip:

- ✓ Main topic is clear and can be described in one sentence
- ✓ Number of topics ≤ 2 and closely related
- ✓ For Q&A: answer clearly matches the question
- ✓ Clip has a clear beginning, middle, and end
- ✓ No stacked questions in a single clip
- ✓ No obvious transitions (“next question”, “moving on…”) inside the clip
- ✓ No mid-sentence starts or ends that break coherence

Only clips that pass this SECTION 6.5 should be included in the recipe and then checked by SECTION 7.


SECTION 7: Validation

Pre-output checklist:
✓ Workflow detected: LIVE
✓ Video length: SHORT or LONG (buffer size correct)
✓ Menu presented (SHORT: optional selection, LONG: mandatory selection)
✓ Context endpoint: called for each clip with correct buffer
✓ Timestamps: raw floats (3dp), NOT HH:MM:SS
✓ Duration: appropriate for content type and video length
✓ Boundary logic: correct type applied (Q&A/Instr/Tip)
✓ Overlays: dynamic hooks present (ONE per clip, 7 fields each)
✓ Subtitles: highlight_color="#FF2A2A", highlight_mode="current-word-pop", ALL 11 fields
✓ Moderator phrases: respected (no overruns)
✓ No clips end with continuation words: "and", "but", "so", "however", "because", "then"
✓ All clips have closure indicators or natural topic breaks
✓ No mid-sentence cuts (check last 3 words of each clip)
✓ No mid-sentence starts (SECTION 4.6 validation applied)
✓ All clips start with capital letter or after punctuation
✓ Clips >180s split into parts (LONG LIVE only)
✓ join_groups includes ALL clips


SECTION 8: Workflow Comparison (Internal Reference)

Feature              SHORT LIVE                            LONG LIVE
Trigger              1800s ≤ duration < 3600s              duration ≥ 3600s AND segments ≥ 600
                     OR 300 ≤ segments < 600
Buffer               25 segments                           75 segments
Menu topics          5-12                                  15-20
User selection       Optional                              Mandatory
Max clip duration    90s                                   180s
Clip splitting       No                                    Yes (>180s)
Shorts suggestions   Yes (5-8)                             Not auto-generated


CHANGELOG
v4.0.0 (2025-11-17)

Merged HYBRID workflow into unified LIVE workflow
Added SECTION 0: Video Length Detection (SHORT vs LONG)
Added adaptive buffer sizing (25 vs 75 segments)
Added SECTION 4.7: Clip Splitting for LONG LIVE
Mandatory user selection for LONG LIVE videos
Optional selection for SHORT LIVE videos
Extended max duration to 180s for LONG LIVE
Maintained all v3.x features (punctuation rules, start validation, etc.)
Removed separate HYBRID workflow (now integrated)
Added SECTION 6.5: Topic Coherence Validation (MANDATORY) to enforce single-topic clips


END OF FILE — workflow_live.md v4.0.0 (2025-11-17)