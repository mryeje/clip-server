# EDITORIAL RULES

**Purpose:** Enforce safety, closure, and quality standards based on verb triggers.

---

## SECTION 1: Safety Gates (MANDATORY)

**Rule: If ANY safety verb detected, apply corresponding overlay and pacing rules**

### Power Isolation (Critical)
**Trigger verbs:** disconnect, unplug

**Actions:**
1. Add overlay at 0.5s: "âš ï¸ POWER OFF FIRST"
2. Mute background music during this segment
3. Extend display time to 3.0s (longer than standard 2.5s)
4. Do NOT allow jump cut during power-off instruction

**Example:**
```
Transcript: "First, disconnect the spark plug wire..."
â†’ Overlay: "âš ï¸ Disconnect Spark Plug Wire" (0.5s - 3.5s)
â†’ Music: fade out during instruction
```

### Tool Caution
**Trigger verbs:** pry, lever, pop off

**Actions:**
1. Add overlay: "âš ï¸ Use Gentle Force"
2. Slow playback to 0.85x during action (if supported)
3. Include tool callout if specific tool mentioned

### Disposal
**Trigger verbs:** dispose, discard, throw away

**Actions:**
1. Add overlay: "â™»ï¸ Check Local Disposal Rules"
2. End card suggestion: "Visit [retailer] for recycling"

### PPE Requirements
**Trigger verbs:** wear, use PPE, clean (with chemicals), sharpen

**Actions:**
1. Add overlay with PPE icon (gloves, safety glasses, etc.)
2. Display for minimum 2.0s
3. Position at top (more visible than standard overlays)

---

## SECTION 2: Closure Cues

**Rule: If clip ends with closure verb, add end card**

### Reassembly Complete
**Trigger verbs:** tighten, replace, reinstall, torque

**End card text:** "âœ… Re-check function before use"

**Display:** 2.0s after last word, fade in

### Tension Adjustments
**Trigger verbs:** tension, set tension, adjust belt/chain

**End card text:** "ðŸ“ Re-check tension after first use"

**Display:** 2.0s after last word, fade in

### Maintenance Complete
**Trigger verbs:** store, stow (seasonal context)

**End card text:** "ðŸ—“ï¸ Repeat seasonally for best results"

**Display:** 2.0s after last word, fade in

---

## SECTION 3: Part Lookup Triggers

**Rule: If "replace the [part]" pattern detected, suggest part ID overlay**

**Pattern detection:**
- "replace the pump"
- "change the belt"
- "swap the chain"
- "install a new [component]"

**Actions:**
1. Extract part name from transcript
2. If model number present in video metadata:
   â†’ Attempt part lookup (may require external API)
3. If part found:
   â†’ Add overlay: "ðŸ’¸ OEM Part #[SKU]" at 1.0s
4. If part not found:
   â†’ Add overlay: "ðŸ’¸ Check Manual for Part Number"

**Application in LIVE workflow:**
If Q&A clip discusses part replacement, include part lookup overlay even if not explicitly saying "replace".

---

## SECTION 4: Tom-Specific Rules (Maintenance Flow)

**Detection:** If host = Tom AND category = maintenance

**Intro card (at clip start):**
"ðŸ§  We'll walk you through [task]..."

**Supply list overlay (at 1.5s):**
If Tom mentions tools/chemicals, list them:
- "ðŸ“‹ You'll need: [list]"

**Timer suggestions:**
If "soak" verb detected:
- Add overlay: "â±ï¸ Let soak 15-30 minutes"

**Realistic expectations:**
If Tom uses phrases like "won't get brand new but...", emphasize in overlay:
- "ðŸ’¡ Realistic results: [expectation]"

---

## SECTION 5: Dave-Specific Rules (Diagnostic Flow)

**Detection:** If host = Dave AND category = diagnostic

**Pattern:** Dave uses "one end to the other" methodology

**Overlay sequencing:**
1. "ðŸ” Start: [Component A]"
2. "ðŸ” Check: [Component B]"
3. "ðŸ” End: [Component C]"

**Verification emphasis:**
If Dave says "verify" or "double-check":
- Add overlay: "âœ… Verify: [specific check]"

---

## SECTION 6: Application Order

**When processing a clip**
î€€
1. **Safety Gates (SECTION 1)** - Check FIRST, highest priority
   - Scan transcript for safety verbs
   - Apply overlays immediately if detected
   - Never skip or delay safety overlays

2. **Closure Cues (SECTION 2)** - Check at clip END
   - Scan last 10 seconds of transcript
   - Add end cards if closure verbs present
   - Apply after main content overlays

3. **Part Lookup (SECTION 3)** - Check if replacement mentioned
   - Scan for "replace/change/swap" patterns
   - Add part number overlay if available
   - Position at 1.0s (after safety if present)

4. **Host-Specific Rules (SECTIONS 4-5)** - Apply based on host detection
   - Tom: Maintenance flow overlays
   - Dave: Diagnostic sequence overlays
   - Apply in conjunction with other rules

5. **Dialogue Completion (SECTION 7)** - Apply during boundary selection
   - Check punctuation context
   - Verify continuation indicators
   - Ensure complete thoughts before stopping

**Priority order:** Safety > Dialogue Completion > Part Lookup > Closure Cues > Host-Specific

---

## SECTION 7: Dialogue Completion Rules

### Rule: Extend past punctuation for conversational flow

**Trigger:** LIVE workflow Q&A clips

**Actions:**
1. After meeting minimum duration (25s for LIVE), scan forward for natural stop
2. Do NOT stop at first punctuation if continuation detected
3. Check for closure indicators before stopping
4. Maximum extension: 35 content words (excluding fillers)

### Continuation Indicators

**Connector words:**
- "and", "but", "so", "because", "however", "also", "then"

**Elaboration phrases:**
- "for example", "for instance", "in fact", "specifically"
- "more importantly", "what's more", "furthermore"
- "on top of that", "beyond that", "in addition"

**Sequence indicators:**
- "first", "second", "next", "after that", "following that"

**Conversational continuations:**
- "I mean", "really", "actually", "you know", "like I said"
- "the key is", "the point is", "the thing is"
- "in other words", "what I mean is", "to put it differently"

**Rule:** If punctuation is followed by any of these within 0.5-1.0s, CONTINUE the clip.

### Stop Indicators

**Closure phrases:**
- "that's why", "so there you go", "in summary", "bottom line"
- "that's it", "that's all there is to it"
- "that's the proper way", "that's how you do it"

**Moderator phrases:**
- "alright", "next question", "moving on"
- "thank you", "all right", "okay"

**Topic shifts:**
- New question detected (long pause + question word)
- Subject change indicated
- Transition to different topic

**Rule:** If any of these detected, STOP immediately (even if under ideal duration).

### Examples

**Example 1: CONTINUE past punctuation**
```
Transcript: "First disconnect the power. Then remove the cover. After that, inspect the motor."
                                      â†‘               â†‘                  â†‘
Position 1: Has punctuation but "Then" follows â†’ CONTINUE
Position 2: Has punctuation but "After that" follows â†’ CONTINUE  
Position 3: Has punctuation, no continuation word, duration met â†’ STOP HERE
```

**Example 2: STOP at closure phrase**
```
Transcript: "...and reinstall the cover. Tighten to 15 foot-pounds. That's the proper procedure."
                                                                      â†‘
Analysis: Punctuation + closure phrase "That's the proper" â†’ STOP
```

**Example 3: CONTINUE for minimum duration**
```
Transcript: "Remove the old blade. Clean the mounting surface. Apply new lubricant."
                                  â†‘
Duration: 23s so far, minimum 45s for instructional â†’ CONTINUE past punctuation
```

### Validation Checks

Before finalizing clip boundaries, verify:

### Start Point Validation

**Rule:** Verify clip does NOT start mid-sentence

Before finalizing boundaries, check the START:

âœ… **First word validation:**
- Starts with capital letter (unless proper noun continues)
- OR follows prior punctuation (.?!) within 1.0s
- OR follows moderator/transition phrase

âŒ **Mid-sentence indicators:**
- Starts with lowercase continuation word
- No prior punctuation in previous 3 words  
- Previous content within <1.0s pause
- Grammatically incomplete without prior context

**If mid-sentence detected:**
1. Scan backwards up to 10s
2. Find sentence beginning (capital + prior punctuation)
3. Check for topic boundary (don't cross)
4. Adjust start to complete sentence beginning

**Example validation:**
```
Proposed start: "pretty much as long as..."
Check: lowercase "pretty", no prior punctuation, <1s from previous
Decision: REJECT - scan backwards for sentence start

Backward scan finds: "So the key is if they're maintained, one snowblower can last you pretty much..."
Decision: ACCEPT - adjust start to "So the key is..."
```

---

âœ… **Last word check:**
- Clip does NOT end with: "and", "but", "so", "then", "however", "because"
- If it does, extend to next natural break

âœ… **Closure presence:**
- Clip ends with closure phrase, OR
- Clip ends with moderator phrase, OR
- Clip ends at topic shift boundary

âœ… **Duration requirements:**
- Q&A clips: â‰¥ 60s
- Instructional clips: â‰¥ 45s (HARD FLOOR)
- Quick tips: â‰¥ 35s

âœ… **Sentence completeness:**
- Last sentence grammatically complete
- No trailing incomplete thoughts
- Natural ending point for viewer

### Application in LIVE Workflow

When context endpoint returns segments:

1. **Scan BACKWARDS** to find question/topic start
2. **Scan FORWARDS** to find answer/topic end
3. **Apply SECTION 7 rules** during forward scan:
   - Check each punctuation mark
   - Look for continuation indicators
   - Stop only at closure/moderator phrases
4. **Validate boundaries** before adding to recipe

### Implementation Notes

This logic works in conjunction with:
- `workflow_live.md` â†’ SECTION 4.5 (Punctuation Continuation Rules)
- `postprocess_vertical.py` â†’ Sentence completion extension
- Context endpoint â†’ Buffer segments provide lookahead text

**Critical:** GPT must apply these rules BEFORE generating recipe, not relying solely on server-side sentence completion.

### Common Mistakes to Avoid

âŒ **DON'T:**
- Stop at first period without checking context
- Ignore continuation words like "then", "and", "but"
- Cut off before minimum duration met
- Assume punctuation = sentence boundary

âœ… **DO:**
- Read 3-5 words past punctuation
- Check for connector/elaboration words
- Verify closure phrases present
- Ensure complete thought before stopping

---

**Application in Recipe Generation:**

When generating clips, editorial rules apply as overlays and end cards. Dialogue completion rules apply during boundary selection (BEFORE recipe creation).