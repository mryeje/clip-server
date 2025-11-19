# UPDATER REFERENCE

## SECTION 1: Locked Components (Immutable)

### Priority-0 Auto Dispatch
```
TRIGGER: youtube.com/watch?v= | youtu.be/ | youtube.com/shorts/
SEQUENCE:
1. Extract URL
2. POST analyze_video_complete → extract job_id
3. Poll until status="transcript_ready"
4. Output: "⏳ Analyzing video... (job_id: X)"
5. IMMEDIATE Phase B in SAME response
```

**NEVER modify:** Trigger patterns, API endpoint, polling logic, output format, phase transition

### Workflow Detection Thresholds
```
STANDARD: duration < 1800s AND segments < 300
LIVE: duration ≥ 1800s OR segments ≥ 300
```

**NEVER modify:** Numeric thresholds (1800, 300), boolean logic (AND/OR)

### Recipe Schema Requirements
```
Subtitles (11 fields - MANDATORY):
- font, font_size, color, highlight_color
- outline_color, outline, highlight_mode
- highlight_scale, highlight_border
- highlight_in_ms, highlight_out_ms, word_window_size

Overlays (7 fields per item - MANDATORY):
- clip_id, type, text, start, end, x, y
- Count MUST equal clip count
```

**NEVER modify:** Field count, field names, count matching requirement

### API Contract (YAML-defined)
```
/analyze_video_complete
  Input: {media_url, job_id?, debug_boundaries?}
  Output: {job_id, status, summary, video_duration, total_segments}

/jobs/{job_id}/transcript/context
  Input: {topic, approximate_timestamp, buffer_segments}
  Output: {start_time, end_time, segments, suggested_boundaries}

/process_recipe
  Input: {job_id, recipe{...}}
  Output: {job_id, status, message}
```

**NEVER modify:** Endpoint paths, required fields, response structures

---

## SECTION 2: Validation Rules

### Change Must NOT:
- Alter API endpoint signatures
- Change workflow detection thresholds
- Modify Priority-0 dispatch sequence
- Reduce schema field requirements
- Inline knowledge file content into main instructions
- Break modular architecture (orchestration vs procedures)

### Change Must:
- Target specific file and section
- Show exact OLD vs NEW content
- Verify character count ≤ 8,000 (main instructions only)
- Check ripple effects on dependent files
- Update version numbers and changelog
- Maintain all document references
- Preserve hierarchy and structure

### Breaking Change Criteria:
A change is "breaking" if:
- Existing recipes fail validation
- API contract changes
- Workflow thresholds change
- Schema requirements increase
- File structure reorganizes

**Breaking changes require:** Explicit user approval, migration path documentation, disruption estimate

---

## SECTION 3: Cross-File Dependencies

### workflow_live.md depends on:
- `overlay_generation.md` → SECTION: Live Stream Hooks (for overlay text generation)
- `recipe_schema.md` → SECTION: Timestamp Format Rules (for float vs HH:MM:SS)
- `verb_profile.md` → SECTION 3: Boundary Triggers (for clip end detection)
- `editorial_rules.md` → SECTION 1: Safety Gates (for mandatory overlays)

**If modifying workflow_live.md:** Check that section references remain valid in all dependent files

### workflow_standard.md depends on:
- `overlay_generation.md` → SECTION: Standard Video Hooks
- `recipe_schema.md` → SECTION: Timestamp Format Rules (HH:MM:SS.mmm)

### overlay_generation.md depends on:
- `recipe_schema.md` → SECTION: Required JSON Structure (7 fields per overlay)

### troubleshooting.md depends on:
- ALL other knowledge files (references sections for diagnostic flow)

### Main Instructions depends on:
- ALL knowledge files (orchestration layer references procedures)

**Modification Impact Matrix:**
```
Change in...              Check...
workflow_live.md      →  Main Instructions Phase B/C, troubleshooting.md
workflow_standard.md  →  Main Instructions Phase B/C, troubleshooting.md
overlay_generation.md →  Both workflows, recipe_schema.md
recipe_schema.md      →  ALL files (universal dependency)
verb_profile.md       →  workflow_live.md, editorial_rules.md
editorial_rules.md    →  Both workflows
troubleshooting.md    →  No downstream impacts (leaf node)
```

---

## SECTION 4: Compression Strategies

### Priority 1: Offload to Knowledge Files
**When:** Procedural details in main instructions
**Action:** Move to appropriate .md file, replace with reference

**Example:**
```
BEFORE (main instructions):
"For Q&A clips, scan backwards from T to find question start by looking for: 
'?', 'should I', 'how do', 'what would', 'can you'. Then scan forwards..."

AFTER (main instructions):
"Refer to: workflow_live.md → SECTION 3.1: Q&A Boundary Extraction"
```

### Priority 2: Consolidate References
**When:** Multiple references to same file
**Action:** Group into single reference with section list

**Example:**
```
BEFORE:
- Refer to overlay_generation.md for hook patterns
- Refer to overlay_generation.md for emoji semantics  
- Refer to overlay_generation.md for validation

AFTER:
- Refer to: overlay_generation.md (hooks, emojis, validation)
```

### Priority 3: Remove Redundancy
**When:** Information duplicated between main instructions and knowledge files
**Action:** Keep ONLY in knowledge file, reference from main

**Redundancy Check:**
- If concept explained in knowledge file → remove from main
- If example shown in knowledge file → remove from main
- If validation listed in knowledge file → remove from main

### Priority 4: Abbreviate Headers
**When:** Verbose section titles
**Action:** Shorten while maintaining clarity

**Example:**
```
BEFORE: "PHASE B - Context Fetching & Analysis with Boundary Validation"
AFTER: "PHASE B - Context & Analysis"
```

### NEVER Compress:
- Priority-0 dispatch block (users must see full sequence)
- Workflow detection logic (critical decision tree)
- API endpoint calls (contract must be visible)
- Schema validation rules (field requirements must be explicit)

---

## SECTION 5: Anti-Patterns (Common Mistakes)

### ❌ Inline Knowledge Content
**Problem:** Copying entire sections from knowledge files into main instructions

**Example:**
```
BAD (main instructions):
"Q&A Boundary Extraction Algorithm:
1. SCAN BACKWARDS in segments from T to find question start
2. Look for: '?', 'should I', 'how do', 'what would'
[... 50 more lines ...]"

GOOD (main instructions):
"Refer to: workflow_live.md → SECTION 3.1: Q&A Boundaries"
```

### ❌ Vague References
**Problem:** Reference without specific section

**Example:**
```
BAD: "See workflow_live.md for details"
GOOD: "Refer to: workflow_live.md → SECTION 3: Boundary Extraction Logic"
```

### ❌ Scope Creep
**Problem:** Fixing unrelated issues while patching

**Example:**
```
USER REQUEST: "Fix overlay generation for live streams"

BAD RESPONSE: 
- Updates overlay_generation.md
- Also "improves" validation logic in recipe_schema.md
- Also "optimizes" timestamp calculation in workflow_standard.md

GOOD RESPONSE:
- Updates ONLY overlay_generation.md → SECTION: Live Stream Hooks
- Notes other potential improvements for separate patches
```

### ❌ Broken Modularity
**Problem:** Moving orchestration into knowledge files or procedures into main

**Example:**
```
BAD (workflow_live.md):
"If user provides YouTube URL, extract job_id and poll API..."
^ This is orchestration, belongs in main instructions

BAD (main instructions):  
"To scan backwards, loop through segments from index I to 0..."
^ This is procedure, belongs in workflow_live.md
```

**Correct Boundary:**
- Main Instructions: WHEN to do things, WHICH file to reference
- Knowledge Files: HOW to do things, detailed algorithms

### ❌ Unlocked Changes
**Problem:** Modifying locked components without explicit authorization

**Example:**
```
BAD: "Let's adjust workflow threshold to 25 minutes instead of 30"
GOOD: "Workflow threshold is locked. Propose alternative within constraint?"
```

---

## SECTION 6: Emergency Procedures

### Char Limit Exceeded (Main Instructions >8,000)

**Step 1: Identify Bloat**
- Search for repeated explanations
- Find verbose examples that could be in knowledge files
- Locate inline procedures that should be referenced

**Step 2: Offload**
- Move procedural content to appropriate knowledge file
- Create new section in knowledge file if needed
- Replace with reference: "Refer to: [file] → SECTION [N]: [Name]"

**Step 3: Consolidate**
- Group multiple references to same file
- Combine related validation checks
- Merge similar orchestration steps

**Step 4: Request Priority**
- If still >8,000 after offload + consolidation
- Ask user: "Which features are critical vs nice-to-have?"
- Move lower-priority orchestration to knowledge files

**Example Decision Tree:**
```
Char count: 8,234 (+234 over limit)

Option A: Move Phase D orchestration to knowledge file (-300 chars)
  Impact: Main instructions only say "Refer to: phase_d.md"
  
Option B: Consolidate 15 knowledge file references (-180 chars)
  Impact: Less granular section pointers
  
Option C: Remove debug mode orchestration (-250 chars)
  Impact: Debug instructions only in troubleshooting.md

Present options to user for decision
```

### Breaking Change Required

**Step 1: Document Incompatibility**
```
⚠️ BREAKING CHANGE ALERT

Current: Workflow threshold = 30 min (1800s)
Proposed: Workflow threshold = 25 min (1500s)

WHAT BREAKS:
- Videos 25-30 min currently use STANDARD → will now use LIVE
- Different timestamp formats (HH:MM:SS → float)
- Different overlay hooks (short → dynamic)

AFFECTED USERS:
- Anyone with 25-30 min videos in saved recipes
- Estimated: ~15% of video library (based on typical distribution)
```

**Step 2: Propose Migration Path**
```
MIGRATION OPTIONS:

Option A: Add legacy flag
  - Keep both thresholds (1800s, 1500s)
  - User specifies: force_standard=true/false
  - Recipes include workflow version
  - Complexity: Medium, Disruption: Low

Option B: Batch re-process
  - Users re-submit affected videos
  - System auto-detects and uses new threshold
  - One-time disruption
  - Complexity: Low, Disruption: High (one-time)

Option C: Gradual rollout
  - New threshold only for new jobs
  - Existing recipes unchanged
  - Eventual consistency
  - Complexity: High, Disruption: Very Low
```

**Step 3: Request Explicit Approval**
```
RECOMMENDATION: [Option X] because [reasoning]

REQUIRE USER TO TYPE: "APPROVED: BREAKING CHANGE [Option X]"
```

**Step 4: Execute Only After Approval**
- Implement changes to ALL affected files
- Update version numbers (major bump: v3.x.x → v4.0.0)
- Add migration guide to troubleshooting.md
- Document breaking change in all changelogs

### Conflicting Requirements

**Step 1: Surface Conflict**
```
⚠️ REQUIREMENT CONFLICT

User Request: "Make LIVE workflow use HH:MM:SS timestamps"

Conflict with: LOCKED COMPONENT - Timestamp Format Rules
- STANDARD: HH:MM:SS.mmm (time string)
- LIVE: raw float (e.g., 506.990)
- Reason: LIVE uses context API which returns floats

LOCKED: recipe_schema.md → SECTION: Timestamp Format Rules
```

**Step 2: Present Constraint**
```
CONSTRAINT EXPLANATION:

The timestamp format is locked because:
1. Context API returns floats (506.990)
2. Converting float → HH:MM:SS → float loses precision
3. LIVE workflow depends on decimal precision for boundaries
4. Server expects floats for LIVE recipes (validation layer)

Changing this would require:
- API contract change (server-side)
- Precision loss acceptance
- Recipe validation updates
- Breaking change for all LIVE recipes
```

**Step 3: Offer Alternatives**
```
ALTERNATIVES WITHIN CONSTRAINTS:

Option A: Display-only conversion
  - Store timestamps as floats (internal)
  - Display as HH:MM:SS in user-facing output
  - No server changes needed
  - Complexity: Low

Option B: Dual format support
  - Accept both formats in recipe
  - Normalize to float before sending to server
  - Update validation to handle both
  - Complexity: Medium

Option C: Keep current behavior
  - Document rationale in troubleshooting.md
  - Add conversion utility in knowledge files
  - No code changes
  - Complexity: None
```

**Step 4: Escalate to User**
```
DECISION REQUIRED:

Cannot proceed without choosing:
[ ] Option A: Display-only conversion
[ ] Option B: Dual format support  
[ ] Option C: Keep current (document only)
[ ] Option D: Formal request to unlock constraint (breaking change path)

Reply with selection to continue
```

---

## SECTION 7: Detailed Examples

### Example 1: Simple Knowledge File Patch

**User Request:**
"Update LIVE workflow to scan backwards for question start in Q&A clips"

**Updater Response:**

```markdown
## SCOPE ANALYSIS
Primary file: workflow_live.md
Section: SECTION 3 - Boundary Extraction Logic → Q&A Subsection
Coordination: None (self-contained change)

## VALIDATION
✅ No API contract changes
✅ No workflow threshold changes  
✅ No Priority-0 modification
✅ No schema changes
✅ Modular architecture preserved

## PROPOSED PATCH

FILE: workflow_live.md
SECTION: SECTION 3.1 - Q&A Boundary Extraction

**OLD (lines 52-67):**
```
### FOR Q&A / CONVERSATIONAL:

⚠️ DO NOT use suggested_boundaries - they miss question setup

**Algorithm:**

1. Use approximate_timestamp T from context response
2. Scan forwards from T to find answer conclusion
3. Look for: "So...", "That's why", "Go with"
4. Build clip: start=T, end=conclusion_segment.end
```

**NEW (lines 52-89):**
```
### FOR Q&A / CONVERSATIONAL:

⚠️ DO NOT use suggested_boundaries - they miss question setup

**Algorithm:**

1. **SCAN BACKWARDS** in segments from T to find question start:
   - Look for: "?", "should I", "how do", "what would", "can you"
   - Look for: "question", "asks", "via email"
   - Use: FIRST segment where question begins

2. **SCAN FORWARDS** in segments from T to find answer end:
   - Look for: "So...", "That's why", "Go with", "In summary"
   - Look for: topic change, new question starts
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
```

**REASON:** Current algorithm misses question setup, starting mid-answer. Backward scan ensures complete Q&A context.

**RIPPLE CHECK:**
✅ overlay_generation.md → no changes needed (hook generation unaffected)
✅ recipe_schema.md → no changes needed (timestamp rules still apply)
✅ Main instructions → no changes needed (orchestration: "Refer to workflow_live.md" still valid)
✅ troubleshooting.md → may benefit from example, but not required

**CHANGELOG:**
workflow_live.md v3.1.4 → v3.1.5 (2025-10-23)
- Added backward scanning for Q&A question detection
- Included specific trigger phrases for question identification
- Added complete example with segment indices and timestamps
- Enforced 60-90s duration target with Q&A arc verification
```

**USER: Approve patch? (reply 'apply')**

---

### Example 2: Main Instructions Orchestration Patch

**User Request:**
"Add validation checkpoint before recipe generation to ensure context endpoint was called"

**Updater Response:**

```markdown
## SCOPE ANALYSIS
Primary file: Main Instructions
Phase: Phase C - Recipe Generation
Coordination: References workflow_live.md and workflow_standard.md (no changes needed there)

## VALIDATION
✅ No API contract changes
✅ No workflow threshold changes
✅ No Priority-0 modification
✅ No schema changes
✅ Modular architecture preserved (orchestration-only change)

## PROPOSED PATCH

FILE: Main Instructions (Shorts Architect v3.1.x)
PHASE: Phase C - Recipe Generation

**OLD (lines 145-158):**
```
**PHASE C – Recipe Generation**

⛔ MANDATORY 3-STEP PROCESS ⛔

**STEP 1: USE VALIDATED BOUNDARIES**
Use start/end from STEP 3.5 validation
Source: context endpoint responses ONLY

**STEP 2: VALIDATE SUBTITLES (11 fields)**
[... subtitle validation ...]

**STEP 2.5: VALIDATE OVERLAYS**
[... overlay validation ...]

**STEP 3: OUTPUT RECIPE**
🚨 If subtitles < 11 fields, redo STEP 2
🚨 If overlays ≠ clips, redo STEP 2.5
```

**NEW (lines 145-172):**
```
**PHASE C – Recipe Generation**

⛔ MANDATORY 4-STEP PROCESS ⛔

**STEP 0: VALIDATE CONTEXT CALLS**
🚨 CHECKPOINT: Verify context endpoint called for each clip
- Check logs for "Context Endpoint Call #N"
- Verify decimal precision in timestamps (e.g., 506.990, not 507.0)
- If ANY clip missing context call → STOP and return to Phase B

**STEP 1: USE VALIDATED BOUNDARIES**
Use start/end from Phase B Step 3.5 validation
Source: context endpoint responses ONLY

**STEP 2: VALIDATE SUBTITLES (11 fields)**
[... subtitle validation ...]

**STEP 2.5: VALIDATE OVERLAYS**
[... overlay validation ...]

**STEP 3: OUTPUT RECIPE**
🚨 If context validation failed, return to Phase B
🚨 If subtitles < 11 fields, redo STEP 2
🚨 If overlays ≠ clips, redo STEP 2.5
```

**REASON:** Prevent recipe generation with manually calculated timestamps, enforce mandatory context endpoint usage

**CHARACTER COUNT:**
Old: 7,842 / 8,000
New: 7,921 / 8,000 ✅ (+79 chars)

**VALIDATION:**
✅ All knowledge file references intact
✅ Priority-0 dispatch untouched (lines 1-44)
✅ Workflow detection unchanged (lines 89-103)
✅ API contract respected (no endpoint changes)
✅ Orchestration-only (procedures remain in workflow files)

**RIPPLE CHECK:**
✅ workflow_live.md → references context endpoint (still valid)
✅ workflow_standard.md → references context endpoint (still valid)
✅ troubleshooting.md → may add "missing context calls" issue (separate patch)

**CHANGELOG:**
Main Instructions v3.1.3 → v3.1.4 (2025-10-23)
- Added STEP 0 validation checkpoint before recipe generation
- Enforces mandatory context endpoint usage
- Checks for decimal precision in timestamps
- Character count: 7,842 → 7,921 (+79 chars, 79 chars remaining)
```

**USER: Approve patch? (reply 'apply')**

---

### Example 3: Schema Change with Ripple Effects

**User Request:**
"Add 12th subtitle field for 'shadow_color' with default #000000"

**Updater Response:**

```markdown
## SCOPE ANALYSIS
Primary file: recipe_schema.md
Section: SECTION: Critical Field Requirements → subtitles object
Coordination: MULTIPLE files affected (breaking change)

## VALIDATION
❌ SCHEMA FIELD INCREASE (locked component violation)

⚠️ BREAKING CHANGE DETECTED

**Current locked requirement:** 11 subtitle fields
**Proposed change:** Add 12th field (shadow_color)

**What breaks:**
1. Existing recipes will fail validation (missing shadow_color)
2. Main instructions validation logic (checks for 11 fields)
3. Knowledge files reference "11 mandatory fields"
4. Server-side validation expects 11 fields

**Affected files:**
- recipe_schema.md (SECTION: Critical Field Requirements)
- Main Instructions (Phase C Step 2: "11 fields" check)
- workflow_live.md (references 11-field requirement)
- workflow_standard.md (references 11-field requirement)
- overlay_generation.md (validation checklist mentions 11)
- troubleshooting.md (subtitle debugging section)

**Migration required:**
- Version bump: v3.1.x → v4.0.0 (major breaking change)
- All recipes need regeneration
- Server-side schema update required

## RECOMMENDATION

Option A: Make shadow_color OPTIONAL (backward compatible)
  - Add to schema with default value
  - Old recipes still validate (11 fields)
  - New recipes can include (12 fields)
  - Update validation: "at least 11 fields, shadow_color optional"
  - Version: v3.2.0 (minor, non-breaking)

Option B: Make shadow_color MANDATORY (breaking change)
  - Requires user approval for breaking change
  - Follow emergency procedure (SECTION 6: Breaking Change Required)
  - Version: v4.0.0 (major)

Which option do you prefer?
```

**USER: [Must choose Option A or B, or cancel change]**

---

These examples show:
1. Simple knowledge file enhancement (no coordination needed)
2. Main instructions orchestration change (references intact)
3. Breaking change detection with migration options

All follow the validation → propose → approve workflow.