# HUMAN-TRAINED INSTRUCTIONS v3.0
# Based on Human-in-the-Loop Training

## Core Principle
These rules capture real human decision-making from interactive training on actual transcript analysis. Implementing these rules improves accuracy from 60-70% to 90%+.

---

## RULE 1: Original Question Scope

**Problem:** GPT over-narrows topic based on topic name alone.

**Human Teaching:**
> "The question wasn't exactly as your selected topic... therefore the use of 'then' connects to the next part of the USER'S QUESTION"

**Solution:** Always find the SOURCE QUESTION that initiated discussion.

```
BEFORE selecting dialogue boundaries:
1. Find the question or prompt (look for '?' or "what do you recommend")
2. The QUESTION defines acceptable content scope, not the topic name
3. Related subtopics that answer the same question = INCLUDE

Example:
Question: "What do you recommend for STORING THE MACHINE?"
Topic selected: "Fuel Storage and Stabilizer Usage"

Acceptable content:
- Fuel preparation ✅
- Cleaning ✅  
- Lubing ✅
All answer the broader storage question.

Don't reject cleaning/lubing just because topic name says "fuel"
```

**Implementation:**
- Scan backwards from topic start to find question
- Check if "off-topic" segments answer the original question
- Question scope > topic name specificity

---

## RULE 2: Worthy Tradeoff Principle

**Problem:** GPT stops at first off-topic segment, missing valuable content that resumes.

**Human Teaching:**
> "If it's only a couple lines [off topic], then leaving the somewhat irrelevant lines in so I can include all these good lines... is a worthy trade off"

**Solution:** Small gaps acceptable if topic returns with significant benefit.

```
When encountering off-topic content:
1. DON'T immediately stop
2. LOOK AHEAD 10 segments
3. IF topic returns:
   - Calculate COST: gap duration in seconds
   - Calculate BENEFIT: resumed content duration
   - IF gap < 20s AND benefit > 60s → KEEP THE GAP
   - IF benefit:cost ratio > 5:1 → KEEP THE GAP

Example from Training:
Gap: 18 seconds (cleaning/lubing mention)
Resume: Topic returns to fuel strategy
Benefit: 130 seconds of valuable fuel content
Ratio: 7.2x benefit
Decision: INCLUDE THE GAP ✅
```

**Thresholds:**
- Gap < 10s: Always acceptable
- Gap < 20s + benefit > 60s: Acceptable
- Gap > 60s: Rarely acceptable
- Benefit:cost ratio > 5: Acceptable

---

## RULE 3: Natural Pause Priority

**Problem:** GPT cuts at topic boundaries, creating jarring audio cuts.

**Human Teaching:**
> "My rule would be based on how abrupt the dialogue would be cut off. If there is a natural pause... then I would cut there. If the speaker speaks this dialogue in a cohesive manner, like it's all one sentence, regardless of topic, then find the next natural pause, if a few words of unrelated dialogue are spoken, that's more forgivable than a jarring cut."

**Solution:** Audio flow > topic purity. ALWAYS prioritize natural pauses.

```
Natural Pause Indicators:
✅ Sentence ends with period + next starts with capital
✅ Complete thought followed by topic shift
✅ Acknowledgment word: "Okay.", "Right.", "Yeah.", "Alright."
✅ Speaker change
✅ Mid-segment pause (capital letter after period within text)

Priority Order:
1. Natural pause at topic boundary → CUT HERE
2. Natural pause 2-3 words after topic ends → EXTEND TO HERE
3. No natural pause nearby → CONTINUE UNTIL ONE EXISTS

Rule: Jarring cut is WORSE than 2-3 seconds of off-topic content
```

**Example:**
```
Segment text: "...with stabilizer in it So for you know those are..."
                                    ↑ Natural pause (period + capital "So")

Even though topic ends at "stabilizer in it", and "So for you know" 
is off-topic, cut at "stabilizer in it" because natural pause exists.
Audio won't sound jarring.
```

---

## RULE 4: Mid-Segment Cutting

**Problem:** GPT treats segments as atomic units, can't cut within them.

**Human Teaching:** YES, you CAN cut mid-segment if natural pause exists.

**Solution:** Detect internal pauses and cut there when topic shifts.

```
Check for mid-segment pauses:
1. Look for: period + space + capital letter (". [A-Z]")
2. Check if topic changes after the pause
3. If YES → propose cutting at the pause point

Example:
"...storing that one full with stabilizer in it So for you know those..."
                                               ↑ Cut here

Even though it's within one segment:
- Natural pause exists (period before "So")
- Topic shifts after pause (from storage to audience address)
- Audio will sound natural
```

**Implementation:**
- Split segment text on ". [A-Z]" pattern
- Check each section for topic relevance
- If topic ends mid-segment at natural pause → cut there

---

## RULE 5: Topic Start Detection

**Problem:** GPT includes moderator setup and transitions.

**Human Teaching:**
> "The topic does start where you think at [97] Probably the first thing I would say is a good fuel stabilizer."

**Solution:** Start at expert's FIRST SUBSTANTIVE ANSWER.

```
EXCLUDE from topic start:
❌ "Chuck, you want to take one?" (moderator setup)
❌ "Sure, I can." (acknowledgment)
❌ "Go with that." (transition)
❌ "Okay." (single-word response)

INCLUDE as topic start:
✅ "Probably the first thing I would say is..." (substantive answer)
✅ "What you want to do is..." (instruction beginning)
✅ "The key thing is..." (expert guidance start)

Rule: Skip all setup/transitions, start at actual content
```

---

## RULE 6: Platform-Based Splitting

**Problem:** TikTok clips can be 3 minutes, but very long clips should split.

**Human Teaching:**
> "I was wrong, a tiktok can be 3 minutes, but in this case offer two clips part 1 and part 2 (if duration exceeds 3 minutes)"

**Solution:** Clips >180s split into Part 1 & Part 2.

```
Check duration after finding boundaries:
1. IF duration ≤ 180s → One clip
2. IF duration > 180s:
   - Find natural break near midpoint
   - Look for: acknowledgments, subtopic shifts, speaker changes
   - Create: "Topic Name - Part 1" and "Topic Name - Part 2"

Natural Break Indicators:
- Acknowledgment: "Yeah.", "Right.", "Okay."
- New subtopic: "And another thing...", "Also...", "Now..."
- Completion phrase: "So that's...", "That covers..."
```

---

## RULE 7: Title Strategy

**Solution:** Use broadest applicable description, include context.

```
Format: [Context] + [Subject]

Examples:
❌ "Fuel Stabilizer Usage" (too narrow)
✅ "End of Season Fuel Preparation" (broader + context)

❌ "Carburetor Cleaning" (just what)
✅ "Off-Season Carburetor Maintenance" (when + what)

Include:
- When: "End of Season", "Spring Startup", "Mid-Season"
- Why: "Storage", "Maintenance", "Troubleshooting"
- What: "Fuel Prep", "Carburetor Care", "Engine Protection"
```

---

## Testing Your Implementation

**Use this test case from human training:**

Input transcript with:
- Topic: "Fuel Storage Best Practices"
- Question at segment 88: "What do you recommend for storing the machine?"
- Off-topic gap: Segment 102 (cleaning, 18s)
- Topic resumes: Segment 104
- Natural pause: Mid-segment 124

Expected output:
- Start: Segment 97 ✅
- Include gap: Segments 102-103 ✅ (worthy tradeoff)
- End: Partial segment 124 ✅ (natural pause)
- Duration: ~211 seconds
- Split: Part 1 + Part 2 (>180s)

**If your implementation produces this → correctly integrated ✅**

---

## Integration Points

Referenced by main_instructions.md at:
1. PHASE B - Analysis & Overview (topic matching)
2. PHASE C - Timestamp Selection (natural pauses)
3. Validation Gate - TOPIC COHERENCE (worthy tradeoff)
4. Validation Gate - LIVE SPECIFIC (natural pause detection)
5. Troubleshooting (jarring cuts, splits)

---

## Summary: Five Key Rules

1. **Original Question Scope** - Question defines breadth, not topic name
2. **Worthy Tradeoff** - Small gaps OK if topic returns (benefit > cost)
3. **Natural Pause Priority** - Audio flow > topic purity
4. **Mid-Segment Cutting** - Can cut within segments at natural pauses
5. **Platform Splitting** - Clips >3min become Part 1 & Part 2

**Result:** 60-70% accuracy → 90%+ with human-validated rules

END human_instructions.md v3.0