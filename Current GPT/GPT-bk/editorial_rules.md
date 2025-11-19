EDITORIAL RULES
Purpose: Enforce safety, closure, and quality standards based on verb triggers.

SECTION 1: Safety Gates (MANDATORY)
Rule: If ANY safety verb detected, apply corresponding overlay and pacing rules

Power Isolation (Critical)
Trigger verbs: disconnect, unplug

Actions:

Add overlay at 0.5s: "⚠️ POWER OFF FIRST"
Mute background music during this segment
Extend display time to 3.0s (longer than standard 2.5s)
Do NOT allow jump cut during power-off instruction
Example:

Transcript: "First, disconnect the spark plug wire..."
→ Overlay: "⚠️ Disconnect Spark Plug Wire" (0.5s - 3.5s)
→ Music: fade out during instruction
Tool Caution
Trigger verbs: pry, lever, pop off

Actions:

Add overlay: "⚠️ Use Gentle Force"
Slow playback to 0.85x during action (if supported)
Include tool callout if specific tool mentioned
Disposal
Trigger verbs: dispose, discard, throw away

Actions:

Add overlay: "♻️ Check Local Disposal Rules"
End card suggestion: "Visit [retailer] for recycling"
PPE Requirements
Trigger verbs: wear, use PPE, clean (with chemicals), sharpen

Actions:

Add overlay with PPE icon (gloves, safety glasses, etc.)
Display for minimum 2.0s
Position at top (more visible than standard overlays)
SECTION 2: Closure Cues
Rule: If clip ends with closure verb, add end card

Reassembly Complete
Trigger verbs: tighten, replace, reinstall, torque

End card text: "✅ Re-check function before use"

Display: 2.0s after last word, fade in

Tension Adjustments
Trigger verbs: tension, set tension, adjust belt/chain

End card text: "🔍 Re-check tension after first use"

Display: 2.0s after last word, fade in

Maintenance Complete
Trigger verbs: store, stow (seasonal context)

End card text: "🗓️ Repeat seasonally for best results"

Display: 2.0s after last word, fade in

SECTION 3: Part Lookup Triggers
Rule: If "replace the [part]" pattern detected, suggest part ID overlay

Pattern detection:

"replace the pump"
"change the belt"
"swap the chain"
"install a new [component]"
Actions:

Extract part name from transcript
If model number present in video metadata: → Attempt part lookup (may require external API)
If part found: → Add overlay: "💸 OEM Part #[SKU]" at 1.0s
If part not found: → Add overlay: "💸 Check Manual for Part Number"
Application in LIVE workflow: If Q&A clip discusses part replacement, include part lookup overlay even if not explicitly saying "replace".

SECTION 4: Tom-Specific Rules (Maintenance Flow)
Detection: If host = Tom AND category = maintenance

Intro card (at clip start): "🧠 We'll walk you through [task]..."

Supply list overlay (at 1.5s): If Tom mentions tools/chemicals, list them:

"📋 You'll need: [list]"
Timer suggestions: If "soak" verb detected:

Add overlay: "⏱️ Let soak 15-30 minutes"
Realistic expectations: If Tom uses phrases like "won't get brand new but...", emphasize in overlay:

"💡 Realistic results: [expectation]"
SECTION 5: Dave-Specific Rules (Diagnostic Flow)
Detection: If host = Dave AND category = diagnostic

Pattern: Dave uses "one end to the other" methodology

Overlay sequencing:

"🔍 Start: [Component A]"
"🔍 Check: [Component B]"
"🔍 End: [Component C]"
Verification emphasis: If Dave says "verify" or "double-check":

Add overlay: "✅ Verify: [specific check]"
SECTION 6: Application Order
When processing a clip

⚠️ MANDATORY PRE-STEP: Generate Base Overlay

Before applying any editorial rules, MUST create base overlay for clip:

Base overlay structure:

{
  "clip_id": "clipXX",
  "type": "text",
  "text": "[Hook]",
  "start": 0.5,
  "end": 5.0,
  "x": "center",
  "y": "top"
}
Critical Requirements:

This ensures overlays array always exists with correct count
Editorial rules may MODIFY overlay text, but never skip overlay generation
Recipe WILL FAIL without overlays array
ONE base overlay per clip (overlays.length MUST === clips.length)
Example Application:

Clip 1 created → Generate base overlay immediately
Clip 2 created → Generate base overlay immediately
Clip 3 created → Generate base overlay immediately

Then apply editorial rules (may modify overlay text):
Safety gate detected in Clip 1 → Modify overlay text to "⚠️ POWER OFF FIRST"
Closure cue in Clip 3 → Keep base overlay, add end card
If skipped: Server will log
OVERLAYS: MISSING!
and recipe will fail

Safety Gates (SECTION 1) - Check FIRST, highest priority

Scan transcript for safety verbs
Apply overlays immediately if detected
Never skip or delay safety overlays
Closure Cues (SECTION 2) - Check at clip END

Scan last 10 seconds of transcript
Add end cards if closure verbs present
Apply after main content overlays
Part Lookup (SECTION 3) - Check if replacement mentioned

Scan for "replace/change/swap" patterns
Add part number overlay if available
Position at 1.0s (after safety if present)
Host-Specific Rules (SECTIONS 4-5) - Apply based on host detection

Tom: Maintenance flow overlays
Dave: Diagnostic sequence overlays
Apply in conjunction with other rules
Dialogue Completion (SECTION 7) - Apply during boundary selection

Check punctuation context
Verify continuation indicators
Ensure complete thoughts before stopping
Priority order: Base Overlay Generation > Safety > Dialogue Completion > Part Lookup > Closure Cues > Host-Specific

SECTION 7: Dialogue Completion Rules
Rule: Extend past punctuation for conversational flow
Trigger: LIVE workflow Q&A clips

Actions:

After meeting minimum duration (25s for LIVE), scan forward for natural stop
Do NOT stop at first punctuation if continuation detected
Check for closure indicators before stopping
Maximum extension: 35 content words (excluding fillers)
Continuation Indicators
Connector words:

"and", "but", "so", "because", "however", "also", "then"
Elaboration phrases:

"for example", "for instance", "in fact", "specifically"
"more importantly", "what's more", "furthermore"
"on top of that", "beyond that", "in addition"
Sequence indicators:

"first", "second", "next", "after that", "following that"
Conversational continuations:

"I mean", "really", "actually", "you know", "like I said"
"the key is", "the point is", "the thing is"
"in other words", "what I mean is", "to put it differently"
Rule: If punctuation is followed by any of these within 0.5-1.0s, CONTINUE the clip.

Stop Indicators
Closure phrases:

"that's why", "so there you go", "in summary", "bottom line"
"that's it", "that's all there is to it"
"that's the proper way", "that's how you do it"
Moderator phrases:

"alright", "next question", "moving on"
"thank you", "all right", "okay"
Topic shifts:

New question detected (long pause + question word)
Subject change indicated
Transition to different topic
Rule: If any of these detected, STOP immediately (even if under ideal duration).

Examples
Example 1: CONTINUE past punctuation

Transcript: "First disconnect the power. Then remove the cover. After that, inspect the motor."
                                      →               →                  →
Position 1: Has punctuation but "Then" follows → CONTINUE
Position 2: Has punctuation but "After that" follows → CONTINUE  
Position 3: Has punctuation, no continuation word, duration met → STOP HERE
Example 2: STOP at closure phrase

Transcript: "...and reinstall the cover. Tighten to 15 foot-pounds. That's the proper procedure."
                                                                      →
Analysis: Punctuation + closure phrase "That's the proper" → STOP
Example 3: CONTINUE for minimum duration

Transcript: "Remove the old blade. Clean the mounting surface. Apply new lubricant."
                                  →
Duration: 23s so far, minimum 45s for instructional → CONTINUE past punctuation
Validation Checks
Before finalizing clip boundaries, verify:

Start Point Validation
Rule: Verify clip does NOT start mid-sentence

Before finalizing boundaries, check the START:

✅ First word validation:

Starts with capital letter (unless proper noun continues)
OR follows prior punctuation (.?!) within 1.0s
OR follows moderator/transition phrase
❌ Mid-sentence indicators:

Starts with lowercase continuation word
No prior punctuation in previous 3 words
Previous content within <1.0s pause
Grammatically incomplete without prior context
If mid-sentence detected:

Scan backwards up to 10s
Find sentence beginning (capital + prior punctuation)
Check for topic boundary (don't cross)
Adjust start to complete sentence beginning
Example validation:

Proposed start: "pretty much as long as..."
Check: lowercase "pretty", no prior punctuation, <1s from previous
Decision: REJECT - scan backwards for sentence start

Backward scan finds: "So the key is if they're maintained, one snowblower can last you pretty much..."
Decision: ACCEPT - adjust start to "So the key is..."
✅ Last word check:

Clip does NOT end with: "and", "but", "so", "then", "however", "because"
If it does, extend to next natural break
✅ Closure presence:

Clip ends with closure phrase, OR
Clip ends with moderator phrase, OR
Clip ends at topic shift boundary
✅ Duration requirements:

Q&A clips: ≥ 60s
Instructional clips: ≥ 45s (HARD FLOOR)
Quick tips: ≥ 35s
✅ Sentence completeness:

Last sentence grammatically complete
No trailing incomplete thoughts
Natural ending point for viewer
Application in LIVE Workflow
When context endpoint returns segments:

Scan BACKWARDS to find question/topic start
Scan FORWARDS to find answer/topic end
Apply SECTION 7 rules during forward scan:
Check each punctuation mark
Look for continuation indicators
Stop only at closure/moderator phrases
Validate boundaries before adding to recipe
Implementation Notes
This logic works in conjunction with:

workflow_live.md
→ SECTION 4.5 (Punctuation Continuation Rules)
postprocess_vertical.py
→ Sentence completion extension
Context endpoint → Buffer segments provide lookahead text
Critical: GPT must apply these rules BEFORE generating recipe, not relying solely on server-side sentence completion.

Common Mistakes to Avoid
❌ DON'T:

Stop at first period without checking context
Ignore continuation words like "then", "and", "but"
Cut off before minimum duration met
Assume punctuation = sentence boundary
✅ DO:

Read 3-5 words past punctuation
Check for connector/elaboration words
Verify closure phrases present
Ensure complete thought before stopping
Application in Recipe Generation:

When generating clips, editorial rules apply as overlays and end cards. Dialogue completion rules apply during boundary selection (BEFORE recipe creation).

CHANGELOG: editorial_rules.md v2.3 → v2.4 (2025-10-25)

Added MANDATORY PRE-STEP to SECTION 6: Generate Base Overlay
Added base overlay structure template and requirements
Added critical requirement: overlays.length MUST === clips.length
Added example application showing overlay generation workflow
Added warning: Recipe WILL FAIL without overlays array
Updated priority order to include Base Overlay Generation as highest priority
Total additions: ~35 lines emphasizing mandatory overlay generation
Retained all previous sections and version 2.3 content