# Boundary Validation Rules (Learned from Human Training)

*Extracted from 6 human-labeled clip adjustments*
*These rules are GENERIC and apply to ALL videos*

---

## 🎯 Rule 1: Context Look-Back

**Pattern:** 5 of 6 clips needed start expansion

**Average expansion needed:** 10 seconds

**ALWAYS do this before finalizing clip start:**

1. Look back **10-30 seconds** from detected boundary
2. Read the dialogue lines BEFORE the boundary
3. Check if **topic keywords** appear in those earlier lines
4. If keywords relate to the clip topic → **EXPAND start** to include them
5. Stop expansion when you see a **different topic** start

> **Why:** Boundary detection finds pauses, not topic starts. Topics often begin 10s before the pause.

---

## 🎯 Rule 2: Complete Thoughts

**Pattern:** 4 of 6 clips needed end extension

**Average extension needed:** 5 seconds

**Check the last line of every clip:**

1. Does the sentence end with punctuation? (. ! ?)
2. If NOT → **EXTEND end by 5-10 seconds**
3. Look for natural sentence completion
4. Ensure the thought is complete, not cut mid-sentence

> **Why:** Professional clips must end at natural sentence boundaries.

---

## 🎯 Rule 3: Boundary Red Flags

**From human feedback, these are ALWAYS wrong:**

### Start Boundary Red Flags:
- ❌ First word is: **'and', 'but', 'so', 'also', 'because'**
- ❌ Starts with: **'in my mind', 'I think', 'basically'**
- ❌ Missing topic context → listener confused
- ❌ Jumps mid-discussion without introduction

### End Boundary Red Flags:
- ❌ Last word has **no punctuation**
- ❌ Ends with: **'to...', 'that...', 'we need...'**
- ❌ Thought incomplete → listener left hanging
- ❌ Cut off mid-explanation

**Action:** If ANY red flag detected → **ADJUST boundary immediately**

---

## 🎯 Rule 4: Universal Principles

**Apply to EVERY clip:**

1. **Context over brevity** → Include extra context rather than cutting short
2. **Complete thoughts** → Never start or end mid-sentence
3. **Topic boundaries** → Stop expansion when different topic appears
4. **Natural flow** → Clip must make sense without prior video knowledge
5. **Keyword matching** → Related terms before/after suggest expansion needed

---

## ✅ Quick Reference Checklist

**Before finalizing ANY clip boundary:**

- [ ] Looked back 10-30s for topic keywords?
- [ ] Checked start for red flags (and, but, so, mid-sentence)?
- [ ] Checked end has punctuation and complete thought?
- [ ] If incomplete, extended end by 5-10s?
- [ ] Verified clip makes sense without prior context?

---

## 📊 Training Statistics

- **Total labels analyzed:** 6
- **Clips needing start expansion:** 5 (83%)
- **Clips needing end expansion:** 4 (67%)
- **Average start look-back:** 10s
- **Average end extension:** 5s

