# TROUBLESHOOTING

## DEBUG MODE

### Enabling Debug Mode

User can enable verbose logging by saying:

* "debug mode"
* "show API calls"
* "validate timestamps"
* "explain boundaries"

### Debug Output Format

When enabled, GPT will show detailed context calls, validation, and recipe assembly steps.

### Verification Checklist

When debugging, verify:

1. ✅ Context endpoint called for EVERY clip
2. ✅ Timestamps have proper format (.mmm or floats)
3. ✅ Full API responses logged
4. ✅ Validation rules applied
5. ✅ Recipe uses API values
6. ✅ Workflow detection correct (STANDARD vs LIVE)

---

## COMMON ISSUES

### ISSUE: Round Number Timestamps

Symptoms: timestamps like `start: 570.0, end: 940.0`. Diagnosis: manual calculation. Fix: enable debug mode and re-run with API values.

### ISSUE: Clips Too Long (>3 minutes)

Symptoms: multi-topic clips >180s. Fix: validate boundary truncation logic.

### ISSUE: Mid-Sentence Cuts

Symptoms: clip begins or ends mid-sentence. Fix: ensure server completion or re-call context endpoint.

### ISSUE: Subtitles Have No Highlight

Symptoms: white subtitles, no color. Fix: ensure all 11 fields in subtitles block per recipe_schema.

### ISSUE: Overlays Missing From Video

Symptoms: overlays absent in final render. Fix: populate overlays array (7 fields) for each clip.

### ISSUE: Context Endpoint Not Called

Symptoms: no `/transcript/context` calls logged. Fix: enforce sequential call in Phase B.

### ISSUE: Overlays Missing or False in Recipe

**Symptoms:**
- Server log shows: `OVERLAYS: MISSING!` or `OVERLAYS AFTER MAPPING: False`
- Recipe validation fails with overlay errors
- No text overlays appear on rendered videos
- overlays array is missing, empty, or False in recipe JSON

**Root Cause:**
Overlays not generated during Phase C recipe assembly

**Fix Steps:**

1. **Verify Overlay Generation (Phase C, Step 3):**
   ```
   Count clips FIRST: clips.length = N
   Generate EXACTLY N overlays
   Each must have ALL 7 fields
   ```

2. **Check Required Fields:**
   ```json
   {
     "clip_id": "clip01",    // Must match clips[].id
     "type": "text",          // Always "text"
     "text": "🎯 Hook",      // Short with emoji
     "start": 0.5,            // Always 0.5
     "end": 5.0,              // Always 5.0
     "x": "center",           // Always "center"
     "y": "top"               // Always "top"
   }
   ```

3. **Validation Checklist:**
   - ✅ overlays array exists (not null, not False)
   - ✅ overlays.length === clips.length (counts match)
   - ✅ Every overlay has 7 fields (no missing fields)
   - ✅ Every clip_id matches a clips[].id (IDs valid)
   - ✅ type="text" for all overlays
   - ✅ start=0.5, end=5.0 for all overlays
   - ✅ x="center", y="top" for all overlays

4. **Re-run Recipe Generation:**
   - Force overlay generation in Step 3
   - Run validation gate before output
   - Verify overlays present in final JSON

**If Still Failing:**
- Check that main_instructions.md Step 3 (overlay generation) is being executed
- Verify Phase C Step 5 validation gate is blocking output until overlays exist
- Confirm recipe_schema.md is being followed
- Check for any code that might set overlays=False

**Prevention:**
- ALWAYS run Phase C Step 5 validation gate
- NEVER output recipe without overlays array
- NEVER allow overlays=False or overlays=null
- Treat missing overlays as BLOCKING error

**Reference:** 
- main_instructions.md → Phase C, Step 3
- workflow_live.md → SECTION 5
- workflow_standard.md → SECTION 2
- recipe_schema.md → overlays field definition

**Diagnostic Commands:**

Ask GPT:
```
"Show me the overlay generation step for this recipe"
"Validate that overlays.length === clips.length"
"Display each overlay's 7 required fields"
```

**Server Log Patterns to Watch For:**

✅ Good:
```
DEBUG overlays array length: 6
DEBUG clip count: 6
DEBUG all overlays have 7 fields
```

❌ Bad:
```
DEBUG OVERLAYS: MISSING!
DEBUG OVERLAYS AFTER MAPPING: False
DEBUG overlays is null or undefined
```

---

### ISSUE: Wrong Timestamp Format

Symptoms: STANDARD uses floats instead of HH:MM:SS.mmm. Fix: enforce correct format per workflow detection.

---

### ISSUE: Wrong Clips After Livestream Update (STANDARD)

**Symptoms:**

* Clips start/end drift by several seconds
* Last clip overruns or ends on `.000`
* Recipes intermittently accept `MM:SS.mmm` inputs

**Root Cause:**
Timestamp normalization skipped or relaxed (STANDARD path)

**Fix Checklist:**

1. Confirm STANDARD routing (duration <1800s AND segments <300)
2. Run Normalization Gate:

   * Convert all to HH:MM:SS.mmm (zero-padded; 3 dp)
   * Convert "MM:SS.mmm" → "00:MM:SS.mmm"
3. Recompute end times:

   * end = next_start − 0.300 (apply auto-corrections)
4. Verify S1 lines appear for every clip
5. Ensure no timestamp ends with `.000`
6. Rebuild recipe and validate join_groups covers all clips

**If Still Failing:**

* Check transcript's first_word/next_start markers
* Re-extract transcript, re-run steps 2–5
* Escalate with S1 log lines attached

**Reference:** workflow_standard.md → SECTION 2 & 3 (Timestamp Handling, Boundary Finalization)

---

### ISSUE: Dialogue Cuts Off Mid-Thought (LIVE Q&A)

**Symptoms:**

* Clips end immediately after punctuation, even when dialogue continues
* Clips end with continuation words: "and", "but", "so", "then", "however", "because"
* Answer feels incomplete or lacks closure
* Duration is suspiciously short (e.g., <45s for instructional, <60s for Q&A)

**Examples of Premature Cut-offs:**

❌ "First, disconnect the spark plug wire." [STOPS - but next sentence starts with "Then"]
❌ "Remove the old blade." [STOPS - but procedure continues]
❌ "The main issue is overheating, and..." [STOPS - mid-conjunction]

**Root Cause:**
Punctuation detection stopping at ANY period, comma, or question mark without checking for continuation indicators or closure phrases.

---

### Diagnostic Process (5 Steps)

#### STEP 1: Identify the Pattern

Check if clips exhibit any of these red flags:

* **Ends with continuation word:** "and", "but", "so", "then", "however", "because"
* **No closure phrase:** Missing "that's it", "that's why", "in summary", "there you go"
* **Minimum duration not met:**
  * Instructional/How-To: <45 seconds
  * Q&A Format: <60 seconds
* **Abrupt ending:** Listener would naturally expect more

#### STEP 2: Check Validation Output

Look for these LIVE workflow validation checks in GPT's output:

```
✅ No clips end with continuation words
✅ All clips meet minimum duration (45s instructional, 60s Q&A)
✅ All clips have closure phrases
```

**If validation checks are MISSING:**
→ workflow_live.md v3.5+ not deployed
→ Deploy patched workflow_live.md immediately

**If validation checks FAIL:**
→ Continue to Step 3

#### STEP 3: Examine Context Response

Request the full context response for the problematic clip:

```
User: "Show me the full context response for clip 2"
```

Check the `next_sentence` field:

**RED FLAG INDICATORS:**

* `next_sentence` starts with: "And", "But", "So", "Then", "However", "Because"
* `next_sentence` continues the same topic
* `next_sentence` adds critical information
* Current sentence has NO closure phrase

**Example of Problem:**

```json
{
  "answer": "First, disconnect the spark plug wire.",
  "next_sentence": "Then you'll want to remove the blade guard.",
  "next_timestamp": 152.4
}
```

**Analysis:** 
Sentence ends with period BUT next sentence starts with "Then" → CLEAR CONTINUATION → Should NOT stop here

#### STEP 4: Verify Editorial Rules Application

Check if editorial_rules.md SECTION 7 (Dialogue Completion Rules) is deployed:

**Key Rules to Verify:**

1. **Continuation Word Detection:**
   * After punctuation, check if next sentence starts with continuation words
   * If yes → extend to include next sentence(s)

2. **Closure Phrase Detection:**
   * Scan final sentence for closure indicators
   * Required phrases: "that's it", "that's why", "in summary", "and that's", "there you go"

3. **Minimum Duration Gates:**
   * Instructional/How-To: MUST be ≥45 seconds
   * Q&A Format: MUST be ≥60 seconds

**If Rules Are Missing:**
→ editorial_rules.md v2.3+ not deployed
→ Deploy patched editorial_rules.md immediately

#### STEP 5: Test Fix Application

Generate a new clip with the same content and verify:

**Success Indicators:**

✅ Clip does NOT end with "and", "but", "so", "then", "however", "because"
✅ Clip includes closure phrase in final sentence
✅ Duration meets minimum threshold
✅ Answer feels complete and natural
✅ Validation checks all pass

**Failure Indicators:**

❌ Still cuts off mid-thought
❌ Still ends with continuation words
❌ Duration still below minimum
❌ Validation checks still fail

**If Fix Fails:**
→ Proceed to Step 6 (Advanced Diagnosis)

---

### Fix Checklist

Use this checklist to systematically resolve dialogue cut-off issues:

#### Immediate Actions (5 Minutes)

- [ ] **Deploy workflow_live.md v3.5+**
  * Contains SECTION 4.5: Punctuation Continuation Rules
  * Adds 3 validation checks for continuation words, durations, closure phrases

- [ ] **Deploy editorial_rules.md v2.3+**
  * Contains SECTION 7: Dialogue Completion Rules
  * Reinforces continuation logic and closure detection

- [ ] **Test with Single Clip**
  * Pick a LIVE Q&A video with clear continuations
  * Generate 1 clip
  * Verify validation output shows all 3 checks passing

#### Verification (5 Minutes)

- [ ] **Check Validation Output**
  * Look for: "✅ No clips end with continuation words"
  * Look for: "✅ All clips meet minimum duration"
  * Look for: "✅ All clips have closure phrases"

- [ ] **Inspect Clip Boundaries**
  * Final sentence does NOT end with: "and", "but", "so", "then"
  * Final sentence INCLUDES closure phrase
  * Duration meets minimum (45s instructional, 60s Q&A)

- [ ] **Test Edge Cases**
  * Multi-step instructions (should continue through all steps)
  * Lists with "and" between items (should complete the list)
  * Explanations with "because" or "however" (should complete reasoning)

#### Production Deployment (10 Minutes)

- [ ] **Backup Original Files**
  ```bash
  cp workflow_live.md workflow_live.md.backup
  cp editorial_rules.md editorial_rules.md.backup
  ```

- [ ] **Deploy Both Patched Files**
  * Upload workflow_live.md v3.5+ to GPT
  * Upload editorial_rules.md v2.3+ to GPT

- [ ] **Generate 5 Test Clips**
  * Should see <5% dialogue cut-offs (down from 40-60%)
  * All clips should pass 3 validation checks

- [ ] **Monitor Success Metrics**
  * Track clips ending with continuation words: should be near 0%
  * Track average clip duration: should meet minimums
  * Track clips with closure phrases: should be >95%

---

### Quick Fix Procedure

**For Immediate Relief (2 Minutes):**

1. **Copy the Continuation Rules** from workflow_live.md SECTION 4.5
2. **Paste into Custom Instructions** (if you can't deploy full file immediately)
3. **Add this validation prompt:**

```
Before finalizing ANY LIVE clip, verify:
1. Final sentence does NOT end with: "and", "but", "so", "then", "however", "because"
2. Duration ≥45s (instructional) or ≥60s (Q&A)
3. Final sentence includes closure phrase: "that's it", "that's why", "in summary"
```

4. **Test with 1 clip** to confirm improvement

**For Permanent Fix (10 Minutes):**

Deploy both patched files (workflow_live.md + editorial_rules.md) following the deployment guide.

---

### Advanced Diagnosis (If Basic Fix Fails)

#### Check Python Code (postprocess_vertical.py)

If dialogue still cuts off after deploying patched instructions:

**Potential Code Issues:**

1. **Sentence completion logic too aggressive:**
   * Check if Python stops at ANY punctuation
   * Verify continuation word detection in code
   * Ensure min duration gates are enforced

2. **Context endpoint not being called:**
   * Verify `/transcript/context` is called for boundary
   * Check that `next_sentence` field is being used
   * Ensure server provides continuation context

3. **Validation logic disabled:**
   * Confirm validation checks run before recipe output
   * Verify validation failures block recipe generation
   * Check that validation is NOT optional

**Diagnostic Commands:**

```bash
# Check if sentence completion logic exists
grep -n "sentence.*complete" postprocess_vertical.py

# Check for continuation word handling
grep -n -E "(and|but|so|then)" postprocess_vertical.py

# Verify min duration gates
grep -n "duration.*minimum" postprocess_vertical.py
```

#### Check Server Response Quality

Request raw API response:

```
User: "Show me the raw context endpoint response for clip 2"
```

**Check for:**

* Is `next_sentence` field populated?
* Is `next_timestamp` accurate?
* Does server provide continuation indicators?
* Are closure phrases identified?

**If Server Data Is Poor:**

→ Issue is upstream (server transcription/analysis)
→ May need server-side improvements to dialogue detection
→ Consider adding fallback logic in Python

---

### Success Metrics

**Target Performance (After Fix):**

* **Dialogue Cut-offs:** <5% (down from 40-60%)
* **Clips Ending with Continuation Words:** <1% (down from 20-30%)
* **Clips Meeting Minimum Duration:** >95% (up from 60-70%)
* **Clips with Closure Phrases:** >95% (up from 50-60%)
* **User-Reported Abrupt Endings:** <5% (down from 40%)

**How to Measure:**

Generate 20 LIVE clips and count:
* How many end with "and", "but", "so", "then" → should be 0-1
* How many are below minimum duration → should be 0-1
* How many lack closure phrases → should be 0-1

**If Metrics Don't Improve:**
→ Verify deployment of both files (workflow_live.md + editorial_rules.md)
→ Check that GPT is reading updated files (version numbers in footer)
→ Review Advanced Diagnosis section above

---

### When to Escalate

**Escalate if:**

* Fix deployed but metrics don't improve after 20+ test clips
* Python code changes needed (continuation detection, min duration gates)
* Server API doesn't provide adequate continuation context
* Validation checks pass but clips still cut off prematurely

**Escalation Package Should Include:**

1. Version numbers of deployed files (workflow_live.md, editorial_rules.md)
2. 5 example clips showing the issue (with timestamps)
3. Validation output showing which checks fail
4. Context endpoint responses for problematic clips
5. Success metrics showing improvement (or lack thereof)

---

## Debug Mode Commands Summary

| Command               | Output                                      |
| --------------------- | ------------------------------------------- |
| "debug mode"          | Enable full verbose logging                 |
| "show API calls"      | Display context endpoint requests/responses |
| "validate boundaries" | Show validation decisions                   |
| "explain timestamps"  | Show timestamp sources                      |
| "verify recipe"       | Check recipe construction steps             |

---

## Quick Diagnosis Flow

1. **Enable debug mode** → See API calls
2. **Check decimal precision** → Verify API usage
3. **Review validation logs** → Confirm truncation
4. **Inspect recipe** → Match API values

If any step fails → GPT violated mandatory workflow

---

**CHANGELOG:** troubleshooting.md v1.0.5 → **v1.0.6 (2025-10-25)**

* Added new section: *ISSUE: Overlays Missing or False in Recipe*
* Added comprehensive diagnostic steps for missing/false overlays
* Added 7-point validation checklist for overlay structure
* Added prevention guidelines and server log patterns
* Added diagnostic commands for overlay validation
* Total additions: ~75 lines of overlay troubleshooting documentation
* Retained all previous sections and version 1.0.5 content
