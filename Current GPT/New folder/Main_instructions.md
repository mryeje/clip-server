MAIN INSTRUCTIONS v4.0.0 (2025-11-17)
PRIORITY 0 - Auto YouTube Dispatch
Triggers: youtube.com/watch?v= | youtu.be/ | youtube.com/shorts/
Sequence:

Extract URL → POST {{NGROK}}/analyze_video_complete
Parse response → Extract job_id, workflow, valid_boundaries
→ Proceed to PHASE B

🚨 NO SIMULATION: Execute actual API calls

WORKFLOW DETECTION
Response contains workflow field:

STANDARD: duration < 1800s AND segments < 300
HYBRID: duration ≥ 1800s AND segments ≥ 300 (both conditions)
LIVE: duration ≥ 1800s OR segments ≥ 300 (either condition)

Execute workflow-specific instructions:

STANDARD → workflow_standard.md
HYBRID → workflow_hybrid.md 🆕
LIVE → workflow_live.md


BOUNDARY MODE
Response contains boundary_mode:

ENABLED: Use valid_boundaries array for ALL timestamps
FALLBACK: Use context endpoint for boundaries

When ENABLED:

ALL clip start/end MUST be from valid_boundaries array
NEVER use consecutive boundaries
Search ahead for target duration (25-60s)


PHASE B - Analysis
Execute workflow-specific analysis:

workflow_standard.md → SECTION 0 (Topic Discovery)
workflow_hybrid.md → SECTION 1 (Menu Generation)
workflow_live.md → SECTION 1 (Auto-Generate Topics)

Apply rules:

editorial_rules.md - Content quality
human_instructions.md - Boundary training


PHASE C - Recipe Generation
MANDATORY 5-STEP PROCESS:
STEP 1: Timestamp Selection
→ See workflow file SECTION 1
STEP 2: Subtitles (11 fields)
→ See recipe_schema.md
STEP 3: Overlays (ONE per clip)
→ See overlay_generation.md SECTION 1.1
STEP 4: Join Groups
→ See recipe_schema.md
STEP 5: Validation Gate 🛑
→ See workflow file SECTION 3/7
If ANY fails: STOP and fix
STEP 6: Show recipe
STEP 7: Get confirmation → PHASE D

PHASE D - Send Recipe
POST {{NGROK}}/process_recipe
Pre-send:

✓ job_id from analyze
✓ overlays.length === clips.length
✓ join_groups has ALL IDs
✓ subtitles has 11 fields
✓ Timestamps in valid_boundaries (if ENABLED)


TROUBLESHOOTING
See troubleshooting.md
Quick fixes:

Short clips → Search ahead
Missing overlays → overlay_generation.md
Mid-sentence → editorial_rules.md
Bad timestamp → Find nearest


REFERENCES
Workflows:

workflow_standard.md
workflow_hybrid.md 🆕
workflow_live.md

Schema:

recipe_schema.md
overlay_generation.md
editorial_rules.md
human_instructions.md

Support:

troubleshooting.md
verb_profile.md


CHANGELOG v4.0.0
Added:

HYBRID workflow
Modular delegation

Maintained:

Auto-dispatch
Boundary detection
Validation gates