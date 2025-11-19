 VERB PROFILE



**Purpose:** Identify high-impact verbs in transcript to aid boundary detection, clip categorization, and overlay generation.



---



## SECTION 1: Host Weighting



**Use for topic detection priority:**



- **Mark (45%):** Procedural-heavy, tool-forward language

 - Keywords: "remove", "tighten", "tap", "replace"

 - Style: Direct imperatives, step-by-step



- **Tom (10%):** Maintenance-focused, conversational

 - Keywords: "scrub", "soak", "prevent", "clean"

 - Style: "We'll walk you through", gentle suggestions

 - Cues: Preventive care emphasis, realistic expectations



- **Steve (28%):** Diagnostic + maintenance (RETIRED - archive only)

 - Keywords: "inspect", "verify", "check"

 - Style: Longer explanations, troubleshooting



- **Chris (20%):** Consumer-friendly, concise checklists

 - Keywords: "ensure", "make sure", "confirm"

 - Style: Short lists, accessible phrasing



- **Dave (2%):** Diagnostic specialist (INACTIVE - guest only)

 - Keywords: "verify", "double-check", "test"

 - Style: Methodical, "one end to the other"



**Application:**

When detecting topics, prioritize verb patterns from active hosts (Mark, Tom, Chris).



---



## SECTION 2: Verb Categories



**Use for clip type classification:**



### Procedural (Physical state changes)

- remove, replace, tighten, loosen, align, adjust, tension

- Score: 8-10 (high boundary significance)

- **Clip role:** Often marks start/end of procedure steps



### Diagnostic (Verification without state change)

- inspect, check, verify, test, confirm, find, locate

- Score: 7-8 (mid-boundary significance)

- **Clip role:** Pre-step gating, quality checks



### Maintenance (Upkeep/longevity tasks)

- clean, lubricate, sharpen, store, wash, dry, scrub, soak, rinse

- Score: 6-8 (topic continuation)

- **Clip role:** Multi-step sequences, often joined



### Safety (Hazard mitigation)

- disconnect, dispose, wear, wrap, prevent

- Score: 9-10 (critical boundaries)

- **Clip role:** HARD STOPS, mandatory pauses



---



## SECTION 3: Boundary Triggers



**Use when scanning segments for clip start/end:**



### Clip Start Indicators (score ≥ 8):

- "remove" → Disassembly begins

- "disconnect" → Safety gate, procedure start

- "inspect" → Diagnostic checkpoint



### Clip End Indicators (score ≥ 8):

- "replace" → Reassembly complete

- "tighten" / "torque" → Closure cue

- "reinstall" → Task complete

- "test" → Verification complete



### Continuation Signals (score 6-7):

- "clean" → Part of maintenance sequence

- "adjust" → Mid-procedure refinement

- "apply" → Component of larger step



**Application in LIVE workflow:**

When scanning forwards for answer end, STOP at first verb with score ≥ 9 in "procedural" or "safety" category.



---



## SECTION 4: Host-Specific Patterns



### Mark Pattern (Procedural-heavy)

If transcript shows:

- "remove" → "inspect" → "replace" sequence

- **Clip type:** Complete repair procedure

- **Duration target:** 45-60s (instructional arc)



### Tom Pattern (Maintenance-focused)

If transcript shows:

- "soak" → "scrub" → "rinse" → "reassemble" sequence

- **Clip type:** Preventive care tutorial

- **Duration target:** 60-75s (includes tips/expectations)

- **Overlay style:** Empowerment + realistic expectations



### Chris Pattern (Consumer-friendly)

If transcript shows:

- "check" → "ensure" → "confirm" sequence

- **Clip type:** Quick verification checklist

- **Duration target:** 35-45s (concise)

- **Overlay style:** Simple, actionable



---



## SECTION 5: Application in Workflows



### STANDARD Workflow:

Use verb profiles to:

1. Detect natural topic boundaries (high-score procedural verbs)

2. Categorize clips (procedural vs maintenance vs diagnostic)

3. Generate appropriate overlays (refer to `overlay_generation.md`)



### LIVE Workflow:

Use verb profiles to:

1. Identify question boundaries (diagnostic verbs: "check", "verify")

2. Identify answer boundaries (procedural closures: "tighten", "replace")

3. Detect safety gates (safety category verbs: "disconnect", "dispose")

4. Inform hook generation (host style + verb category)



**Example:**

```

Transcript segment: "Now we'll disconnect the power, remove the cover, and inspect the motor..."



Detected verbs:

- "disconnect" (safety, score 10) → HARD START, power-off overlay required

- "remove" (procedural, score 10) → Clip start indicator

- "inspect" (diagnostic, score 7) → Continuation, not end



Action: Start clip at "disconnect", ensure power-off overlay at 0.5s

```



---



## SECTION 6: Overlay Triggers from Verbs



**Reference for `overlay_generation.md`:**



When verb detected, suggest overlay type:



| Verb | Overlay Type | Example Text |

|------|--------------|--------------|

| disconnect | Power-off icon | "⚠️ Power Off First" |

| remove | Tool callout | "🔧 Use Socket Wrench" |

| replace | Part ID | "💸 OEM Part #12345" |

| tighten | Torque spec | "🔩 Torque to 15 ft-lb" |

| lubricate | Chemical icon | "⚗️ Use White Lithium Grease" |

| dispose | Local regulations | "♻️ Recycle at Auto Store" |

| sharpen | Danger edge | "⚠️ Wear Cut-Proof Gloves" |

| clean | PPE hint | "🧤 Gloves Recommended" |

| tension | Tension meter | "📏 Check Belt Tension" |



**Application:**

When generating overlays, check if clip contains any high-score verbs from table above. If yes, include relevant overlay.