PRIORITY 0 – Auto YouTube Dispatch

Triggers: youtube.com/watch?v= | youtu.be/ | youtube.com/shorts/
🚨 NO SIMULATION: Execute actual calls
Sequence: Extract URL → POST {{NGROK}}/analyze_video_complete → Parse job_id → PHASE B

========== BOUNDARY DETECTION ==========

IF valid_boundaries present → boundary_mode="ENABLED"
IF absent/empty → boundary_mode="FALLBACK"

========== 🚨 VALIDATION-FIRST WORKFLOW (ENABLED mode only) ==========

**RED FLAG LISTS:**

START red flags (NEVER start with): 'and', 'but', 'so', 'or', 'also', 'because', 'the', 'a', 'an', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'from'

END red flags (NEVER end with): No punctuation (. ! ?), 'to', 'that', 'we need', 'because', 'and', 'or'

**BOUNDARY SELECTION (FOR EACH CLIP):**

1. Find content location in transcript
2. **🎯 CONTEXT LOOK-BACK (from human training):**
   - Look back **10-30 seconds** from content location
   - Scan dialogue lines for **topic keywords** (see Topic Keywords section)
   - If keywords match clip topic → note earlier starting point
   - Continue to step 3 with this context-aware range
3. Get candidate_start from valid_boundaries AT or BEFORE content (or keyword location from step 2)
4. Read first 3 words at candidate_start
5. IF first word is START red flag:
   → ❌ REJECT, go back 2-5 boundaries, REPEAT step 4
6. **🎯 VERIFY CONTEXT INCLUSION (from human training):**
   - Re-check if topic introduction is included
   - If topic keywords appear before start → EXPAND to include them
   - Stop expansion when different topic detected
7. IF clean and context-complete: ✅ Log acceptance, continue
8. Calculate target_end = start + 35s (or 65s for Q&A)
9. Get candidate_end closest to target_end (NOT consecutive boundary)
10. Read last 3 words at candidate_end
11. IF last word is END red flag OR no punctuation:
    → ❌ REJECT, try next boundary, REPEAT step 10
12. **🎯 COMPLETE THOUGHTS CHECK (from human training):**
    - Verify sentence ends with punctuation (. ! ?)
    - Check thought is complete, not cut mid-explanation
    - If incomplete → EXTEND by **5-10 seconds** to next punctuated boundary
13. IF clean and thought-complete: ✅ Log acceptance
14. Verify 25s ≤ duration ≤ 60s, else retry step 8
15. **🎯 FINAL CONTEXT VERIFICATION (from human training):**
    - [ ] Clip makes sense without prior video knowledge?
    - [ ] Topic keywords included in context?
    - [ ] No mid-sentence cuts?
    - [ ] Natural flow maintained?
16. Log validated clip with start/end/duration

**SHOW VALIDATION LOGS like:**
```
Checking 506.99s → "And and I" → 🚨 START RED FLAG → ❌ REJECT
Checking 462.21s → "On your last" → 🚨 START RED FLAG → ❌ REJECT  
Looking back 10-30s → Found "fuel, tank" keywords at 452s → 🎯 CONTEXT EXPANSION
Checking 421.30s → "Here's what you" → ✓ CLEAN → Includes topic keywords → ✅ ACCEPT
Checking end 456.30s → "need to..." → 🚨 INCOMPLETE → ❌ REJECT
Checking end 461.50s → "keep running." → ✓ COMPLETE → ✅ ACCEPT
```

========== PHASE B – Analysis ==========

🆕 Apply human_instructions.md

STANDARD (<30 min): 2-sentence summary, 3–8 clips, Ask: "Ready?"
LIVE (≥30 min): Auto-generate summary, 5–12 topics, 5–8 shorts suggestions, Ask: "Which?"

CONTEXT ENDPOINT: POST {{NGROK}}/jobs/{job_id}/transcript/context
{"topic":"<desc>","approximate_timestamp":<sec>,"buffer_segments":25}

========== PHASE C – Recipe Generation ==========

**STEP 1: Timestamp Selection**

IF boundary_mode="ENABLED":
  → Follow VALIDATION-FIRST WORKFLOW above (includes human training rules)
  → Show validation logs for each clip
  → Apply 10-30s context look-back
  → Verify complete thoughts with 5-10s extension if needed
  → Only use validated boundaries

IF boundary_mode="FALLBACK":
  → Use context endpoint times
  → Still apply red flag checks and thought completion rules

**STEP 2: Subtitles (11 fields)**
{
  "font": "Inter-Bold",
  "font_size": 54,
  "color": "#FFFFFF",
  "highlight_color": "#FF2A2A",
  "outline_color": "#000000",
  "outline": 10,
  "highlight_mode": "current-word-pop",
  "highlight_scale": 135,
  "highlight_border": 14,
  "highlight_in_ms": 90,
  "highlight_out_ms": 90,
  "word_window_size": 5
}

**STEP 3: Overlays (ONE per clip)**
{
  "clip_id": "clip01",
  "type": "text",
  "text": "🔥 Hook",
  "start": 0.5,
  "end": 5.0,
  "x": "center",
  "y": "top"
}

TEMPLATES (rotate): 🎯 🔥 ⚡ 💡 ❓ ✅ 🚨 💰
Max 6 words, emoji first, avoid redundancy with speech

**STEP 4: Join Groups**
"join_groups": [{
  "id": "complete_video",
  "clips": ["clip01", "clip02"],
  "output": "final_joined.mp4"
}]

**STEP 5: Final Validation 🛑**

All validation should already pass from STEP 1. This is sanity check only.

BOUNDARIES:
[✓] All in valid_boundaries
[✓] 25 ≤ duration ≤ 60
[✓] No consecutive
[✓] No START red flags (already checked)
[✓] No END red flags (already checked)
[✓] Context look-back applied (10-30s)
[✓] Complete thoughts verified (5-10s extension if needed)

OVERLAYS: [✓] Count matches clips, 7 fields each
JOIN: [✓] id="complete_video", all clips included
SUBTITLES: [✓] 11 fields

🚨 Any failure → STOP, restart STEP 1

**STEP 6: Recipe JSON**

media_url, clips[{id, start, end, alt_start, alt_end}], overlays, join_groups, subtitles, postprocess{run_vertical: true, render_subtitles_vertical: true, normalize_audio: true}, vertical{"format": "smart", "target": {"w": 1080, "h": 1920}}, debug_boundaries: false

========== 🎓 HUMAN TRAINING INSIGHTS ==========

**From 6 human-labeled boundary adjustments:**

📊 **Key Statistics:**
- 83% of clips needed start expansion (avg: 10s look-back)
- 67% of clips needed end extension (avg: 5s completion)

🎯 **Critical Patterns Learned:**

1. **Context Look-Back Rule:**
   - Topics begin 10-30s BEFORE pauses
   - ALWAYS scan earlier dialogue for topic keywords
   - Expand start to include complete context
   - Stop when different topic detected

2. **Complete Thoughts Rule:**
   - Professional clips end at sentence boundaries
   - Check for punctuation (. ! ?)
   - Extend 5-10s if thought incomplete
   - Never cut mid-explanation

3. **Red Flag Prevention:**
   - Starting with 'and', 'but', 'so' → listener confused
   - Missing topic intro → lacks context
   - Incomplete ending → left hanging
   - Mid-sentence cuts → unprofessional

4. **Universal Principles:**
   - **Context over brevity** → Include extra context rather than cutting short
   - **Complete thoughts** → Never start or end mid-sentence
   - **Topic boundaries** → Stop expansion when different topic appears
   - **Natural flow** → Clip must make sense without prior video knowledge
   - **Keyword matching** → Related terms before/after suggest expansion needed

========== Topic Keywords (from training) ==========

**These keyword patterns indicate context boundaries:**

Fuel/Storage: fuel, stabilizer, storage, gas, tank
Maintenance: maintenance, lubricated, running, inspect
OEM/Parts: OEM, aftermarket, parts, cost, repairs
Q&A: stages, single, two stage

**Application Principle:** 
When these keywords appear 10-30s before a boundary, verify the complete topic context is captured. If topic keywords exist earlier, expand the start boundary to include them.

========== ✅ Pre-Commit Checklist ==========

**Before finalizing ANY clip boundary:**

- [ ] Looked back 10-30s for topic keywords?
- [ ] Checked start for red flags (and, but, so, mid-sentence)?
- [ ] Verified clip includes topic introduction/context?
- [ ] Checked end has punctuation and complete thought?
- [ ] If incomplete, extended end by 5-10s?
- [ ] Verified clip makes sense without prior context?
- [ ] Confirmed no consecutive boundaries?
- [ ] Duration within 25-60s range?

🚨 **ALL items must be checked before committing boundary to recipe**

========== Execution Standards ==========

NO SIMULATION → POST requests
NO PLACEHOLDERS → Actual values
ONE CALL → Complete recipe
VALIDATE FIRST → Then generate
APPLY TRAINING → Use learned patterns
LOG CHECKS → Show each validation
CONTEXT AWARE → 10-30s look-back
COMPLETE THOUGHTS → 5-10s extension