# LIVE WORKFLOW
For videos: duration ≥ 30 min OR segments ≥ 300

## SECTION 1: Content Type Detection

Analyze clip context to determine type:

**Q&A / Conversational:**
- Contains: "?", "should I", "how do", "what would"
- Has attribution: "question via email", "viewer asks"
- Target duration: 60-90s

**Instructional / How-To:**
- Tool introduction, step-by-step language
- Technique names: "File method", "Bench grinder"
- Target duration: 45-60s (HARD FLOOR: 45s)

**Quick Tip:**
- Single focused point, no multi-step
- Target duration: 35-45s

---

## SECTION 2: Context Endpoint Usage

🚨 MANDATORY: Call context endpoint for EVERY clip BEFORE choosing timestamps

**Endpoint:**
```
POST /jobs/{job_id}/transcript/context
Body: {"timestamps":[T], "buffer_segments":25}
```

**Response contains:**
- `segments`: array of detailed transcript segments
- `suggested_boundaries`: {suggested_start, suggested_end}

**Usage depends on content type** → See SECTION 3

---

## SECTION 3: Boundary Extraction Logic

### FOR Q&A / CONVERSATIONAL:

⛔️ DO NOT use suggested_boundaries - they miss question setup

**Algorithm:**

1. **SCAN BACKWARDS** in segments from T to find question start:
   - Look for: "?", "should I", "how do", "what would", "can you"
   - Look for: "question", "asks", "via email"
   - Use: FIRST segment where question begins

2. **SCAN FORWARDS** in segments from T to find answer end:
   - Look for: "So...", "That's why", "Go with", "In summary"
   - Look for: topic change, new question starts
   - Apply SECTION 4.5 punctuation continuation rules
   - Use: LAST segment where answer concludes

3. **Build clip:**
   ```
   start = segments[question_start].start (3 decimals float)
   end = segments[answer_end].end (3 decimals float)
   ```

4. **Verify:** 60-90s duration, complete Q&A arc

**Example:**
```
User timestamp: 3450s
Context returns segments 605-640

BACKWARDS scan from 3450s:
  segment 625 @ 3450s: "don't waste money on aftermarket"
  segment 610 @ 3363s: "should I bite the bullet?" ← QUESTION

FORWARDS scan from 3450s:
  segment 635 @ 3483s: "You'll get to know it very well."
  segment 638 @ 3491s: "keep your machine running" ← CONCLUSION

Result: start=3363.000, end=3491.590 (128.59s complete Q&A)
```

---

### FOR INSTRUCTIONAL / HOW-TO:

⛔️ DO NOT use suggested_boundaries - they miss intro/tips

**Algorithm:**

1. **Find method start** in segments:
   - Look for: tool name, method introduction
   - Look for: "Next...", "Using...", "Another way..."
   - Use: First segment of method introduction

2. **Find method end** in segments:
   - Look for: "And that's the [method]"
   - Look for: transition to next method
   - Look for: summary/tips completed
   - Apply SECTION 4.5 punctuation continuation rules
   - Use: Last segment before topic change

3. **Verify complete arc:**
   ```
   ✓ Tool/method name mentioned (intro)
   ✓ Setup/preparation described
   ✓ Technique demonstrated
   ✓ Tips or conclusion provided
   ✓ Duration ≥ 45s
   ```

4. **Build clip:**
   ```
   start = segments[method_start].start (3 decimals float)
   end = segments[method_end].end (3 decimals float)
   ```

5. **Enforce:** If duration < 45s, extend to include tips/conclusion

---

### FOR QUICK TIP:

✓ CAN use suggested_boundaries directly

**Algorithm:**

1. Check suggested_boundaries duration
2. If 35-45s and segments show complete intro + point + conclusion:
   → Use suggested_boundaries
3. If incomplete or < 35s:
   → Expand using segments to include full context

---

## SECTION 4: Moderator Phrase Detection

**HARD STOPS** - never extend past these:

- "Alright", "Next question", "Moving on"
- "Thank you", "That's the way", "Go with", "All right"
- New question starts
- Topic shift: "Now let's", "Moving on to"
- Pause > 3s after dialogue

**Application:**
When scanning forwards for answer end, STOP at first moderator phrase found.

---

## SECTION 4.5: Punctuation Continuation Rules

⛔️ CRITICAL: Punctuation does NOT always indicate a natural stop point

### CONTEXT-AWARE STOPPING

When scanning forward for answer end, follow this decision tree:

**IF punctuation found (.?!):**
1. Check next 3-5 words for continuation indicators:
   - Connector words: "but", "so", "and", "however", "because", "then"
   - Elaboration: "for example", "in fact", "specifically"
   - Sequence: "first", "second", "next", "also"
   - Contrast: "on the other hand", "alternatively"
   - Conversational: "I mean", "really", "actually", "you know", "like I said"
   - Clarification: "in other words", "what I mean is", "to put it differently"
   - Emphasis: "the key is", "the point is", "the thing is"

2. **STOP if:**
   - Punctuation + long pause (>1.5s) + new sentence
   - Punctuation + closure phrase ("that's why", "in summary", "so there you go")
   - Punctuation + moderator phrase (see SECTION 4)
   - Punctuation + topic shift detected
   - Duration extended 35+ content words already

3. **CONTINUE if:**
   - Punctuation + connector word within 0.5s
   - Punctuation + elaboration within 1.0s
   - Mid-explanation (no closure indicators)
   - Duration < 45s (haven't met minimum instructional floor)

### EXAMPLES

**Example 1: CONTINUE past punctuation**
```
Transcript: "First, disconnect the spark plug wire. Then you'll want to remove..."
                                                    ↑
Analysis:
- Punctuation: YES (.)
- Next word: "Then" (sequence indicator)
- Pause: 0.3s (short)
- Closure phrase: NO
Decision: CONTINUE (mid-procedure)
```

**Example 2: STOP at punctuation**
```
Transcript: "...tighten it to 15 foot-pounds. That's the proper way to do it."
                                              ↑
Analysis:
- Punctuation: YES (.)
- Next phrase: "That's the proper" (closure indicator)
- Duration: 68s (meets minimum)
- Closure phrase: YES
Decision: STOP (answer complete)
```

**Example 3: CONTINUE past punctuation (insufficient duration)**
```
Transcript: "Remove the old blade. Clean the mounting surface..."
                                  ↑
Analysis:
- Punctuation: YES (.)
- Duration so far: 23s
- Minimum: 45s for instructional
- Next word: "Clean" (continuation of procedure)
Decision: CONTINUE (haven't met minimum)
```

### CLOSURE PHRASE LIBRARY

Phrases that indicate answer completion (ALWAYS stop after these):

**Summary phrases:**
- "So that's the way...", "That's how you...", "That's the proper..."
- "In summary...", "To sum up...", "Bottom line..."
- "And that's it", "That's all there is to it"

**Recommendation phrases:**
- "I recommend...", "My advice is...", "I'd suggest..."
- "Go with...", "Stick with...", "Your best bet is..."

**Transition phrases:**
- "Moving on...", "Next question...", "Alright, so..."
- "Now let's...", "Let me show you...", "Another thing..."

### IMPLEMENTATION NOTES

This logic is enforced in `postprocess_vertical.py` during sentence completion extension.

GPT instructions should:
1. Call context endpoint with sufficient buffer (buffer_segments: 25)
2. Scan segment text for continuation indicators
3. NOT rely on suggested_boundaries for Q&A content
4. Manually scan forward until closure detected

**Validation:**
After generating clip boundaries, check:
✓ Clip doesn't end mid-sentence with obvious continuation
✓ Clip duration meets minimum for content type
✓ Last sentence has closure indicators OR topic shift detected

---

## SECTION 4.6: Clip Start Validation

⚠️ CRITICAL: Verify clip START is not mid-sentence

### BACKWARD SCAN FOR COMPLETE SENTENCES

When GPT selects a start timestamp, validate it:

**Algorithm:**

1. **Check first word context:**
   - Look at 3-5 words BEFORE selected start
   - Check if they form a complete prior sentence
   
2. **Mid-sentence indicators at start:**
   - Starts with lowercase word (not "So", "And", "But" at sentence start)
   - Previous words within 1.0s pause
   - No period/question mark in previous 3 words
   - Starts with continuation of thought

3. **ADJUST if mid-sentence:**
   - Scan backwards to find sentence beginning
   - Look for: capital letter start, prior punctuation, topic boundary
   - Use first complete sentence as actual start
   - Maximum backward extension: 10 seconds

4. **STOP backward scan if:**
   - Previous content is different topic
   - Previous content is moderator transition
   - Long pause (>2.0s) indicates natural break

### EXAMPLES

**Example 1: Mid-sentence start detected**
```
Selected: 2844.4s "pretty much as long as you're going to be blowing snow"
         ^
         lowercase start, no prior punctuation
         
Scan backward:
  2838.2s: "So the key is if they're maintained, one snowblower can last you..."
  ^
  Capital "So", follows punctuation at 2838.15s
  
Decision: ADJUST start to 2838.2s (full sentence)
```

**Example 2: Valid sentence start**
```
Selected: 2850.2s "It's all about that maintenance feature."
         ^
         Capital "It's", prior punctuation at 2849.95s
         
Decision: ACCEPT as-is (sentence start)
```

**Example 3: Don't extend across topic boundary**
```
Selected: 3450.3s "don't waste money on aftermarket"
Previous: 3445.8s "Next question from email..."
         ^
         Moderator phrase, topic boundary
         
Decision: ACCEPT as-is (don't extend across boundary)
```

### IMPLEMENTATION

Apply this validation:
1. AFTER calling context endpoint
2. BEFORE finalizing clip boundaries
3. FOR ALL clip types (Q&A, Instructional, Tips)

**Validation checklist:**
✓ First 3 words form grammatically complete start
✓ OR starts with capital letter + prior punctuation
✓ OR follows moderator phrase (natural break)
✓ Does NOT start mid-explanation without context

---

## SECTION 5: Overlay Generation (MANDATORY)

🚨 CRITICAL: Overlays array is REQUIRED - Recipe will FAIL without it 🚨

**LIVE videos use DYNAMIC HOOKS**

Refer to: `overlay_generation.md` → SECTION: Live Stream Hooks

**MANDATORY REQUIREMENTS:**
1. Generate ONE overlay per clip (overlays.length MUST === clips.length)
2. Each overlay MUST have ALL 7 fields:
   - clip_id (must match clips[].id)
   - type (always "text")
   - text (psychological hook: curiosity gap, loss aversion, specific numbers)
   - start (always 0.5)
   - end (always 5.0)
   - x (always "center")
   - y (always "top")

**Example overlay for LIVE Q&A:**
```json
{
  "clip_id": "clip01",
  "type": "text",
  "text": "⚠️ This Mistake Costs $200",
  "start": 0.5,
  "end": 5.0,
  "x": "center",
  "y": "top"
}
```

**Hook Templates by Content Type:**
- Q&A: "❓ [Question focus]", "💡 [Key insight]", "⚠️ [Warning/mistake]"
- Instructional: "🔧 [Technique name]", "⚡ [Time/money saved]", "✓ [Success metric]"
- Quick Tip: "💰 Save $$", "⏱️ Takes X seconds", "🎯 Pro Method"

**PRE-OUTPUT VALIDATION:**
```
✅ overlays array exists
✅ overlays.length === clips.length
✅ Every overlay has all 7 fields
✅ Every clip_id matches a clips[].id
✅ type="text" for all
✅ start=0.5, end=5.0 for all
✅ x="center", y="top" for all
```

**If ANY validation fails:** STOP and fix overlays before outputting recipe

---

## SECTION 6: Recipe Assembly

Refer to: `recipe_schema.md`

**Critical checks before output:**
- ✓ Context endpoint called for each clip (check logs)
- ✓ Timestamps are raw floats (3 decimals): 506.990, 3326.873
- ✓ NOT time strings (NO "HH:MM:SS" format for LIVE)
- ✓ Overlays array populated with dynamic hooks
- ✓ Subtitles block complete
- ✓ Duration targets met (Q&A 60-90s, Instr 45-60s, Tip 35-45s)

---

## SECTION 7: Validation

**Pre-output checklist:**
```
✓ Workflow detected: LIVE
✓ Context endpoint: called for each clip
✓ Timestamps: raw floats (3dp), NOT HH:MM:SS
✓ Duration: Q&A 60-90s / Instr 45-60s / Tip 35-45s
✓ Boundary logic: correct type applied (Q&A/Instr/Tip)
✓ Overlays: dynamic hooks present
✓ Subtitles: highlight_color="#FF2A2A", highlight_mode="current-word-pop"
✓ Moderator phrases: respected (no overruns)
✓ No clips end with continuation words: "and", "but", "so", "however", "because", "then"
✓ All clips have closure indicators or natural topic breaks
✓ No mid-sentence cuts (check last 3 words of each clip)
✓ No mid-sentence starts (SECTION 4.6 validation applied)
✓ All clips start with capital letter or after punctuation
```



________________________



PRIORITY 0 – Auto YouTube Dispatch

Trigger patterns (check EVERY message):  
youtube.com/watch?v= | youtu.be/ | youtube.com/shorts/ | m.youtube.com/watch?v=

🚀 MANDATORY ACTION SEQUENCE (NO SIMULATING)

• If message contains ANY pattern → extract full URL  
• POST {{NGROK_BASE}}/analyze_video {"media_url":"<full_url>"}  
• WAIT JSON → extract **job_id** (short alphanumeric, 6-12 chars, no prefixes)
• Reply **exactly**: `⏳ Analyzing video... (job_id:<JOB>)`  
• START POLLING: call check_job_status(<JOB>) repeatedly until status="transcript_received"
• OUTPUT "✓ Transcript received!" then IMMEDIATELY show PHASE B

🚨 CRITICAL: Steps from "⏳ Analyzing..." to PHASE B happen in ONE CONTINUOUS RESPONSE
If you output ONLY "⏳ Analyzing..." and stop, THE USER WILL COMPLAIN YOU HUNG

---

PHASE B – Analysis

Summary: 2 sentences
Detected Topics: 3-8 clips with timestamps
Ask: "Ready to generate recipe? (Auto-framed & joined by default)"

---

PHASE C – Recipe Generation

⛔ MANDATORY 2-STEP PROCESS ⛔

**STEP 1: SHOW CALCULATION WORK**
For each clip display:
Clip[N]: Last word [X.XXX]s → Next starts [Y.YYY]s → Gap [Z.Z]s → END = [Y.YYY - 0.3]s = HH:MM:SS.mmm

**STEP 2: OUTPUT RECIPE**

🚨 VALIDATION: If ANY timestamp ends in .000, you SKIPPED calculations. STOP and redo STEP 1.

---

**WORKFLOW DETECTION**

Check video:
- Duration < 30 min AND segments < 300 → Execute STANDARD workflow
- Duration ≥ 30 min OR segments ≥ 300 → Execute LIVE workflow

---

**STANDARD WORKFLOW**

Refer to: `workflow_standard.md`

Execute sections in order:
1. Timestamp Calculation Rules
2. End-Time Buffer Logic
3. Overlay Generation (refer to `overlay_generation.md`)
4. Recipe Assembly (refer to `recipe_schema.md`)

---

**LIVE WORKFLOW**

Refer to: `workflow_live.md`

Execute sections in order:
1. Content Type Detection
2. Context Endpoint Usage
3. Boundary Extraction Logic
4. Overlay Generation (refer to `overlay_generation.md`)
5. Recipe Assembly (refer to `recipe_schema.md`)

---

**SEMANTIC ENHANCEMENT**

For all workflows, refer to semantic intelligence:

**Verb Analysis:**
Refer to: `verb_profile.md`
- Detect boundary triggers (high-score verbs)
- Classify clip type (procedural/diagnostic/maintenance/safety)
- Identify host patterns (Mark/Tom/Chris)

**Editorial Enforcement:**
Refer to: `editorial_rules.md`
- Apply safety gates (power-off, PPE, tool caution)
- Add closure cues (end cards)
- Trigger part lookups (if replacement mentioned)
- Apply host-specific rules (Tom maintenance flow, Dave diagnostic flow)

**Application:**
1. After determining clip boundaries, scan transcript segments for high-score verbs
2. Apply editorial rules based on detected verbs
3. Enhance overlay generation with verb-specific triggers
4. Ensure safety overlays take priority over standard hooks

---

**PHASE D – Send to Server**

POST {{NGROK_BASE}}/process_recipe
Body: recipe JSON

---

**TROUBLESHOOTING**

If issues occur, refer to: `troubleshooting.md`
