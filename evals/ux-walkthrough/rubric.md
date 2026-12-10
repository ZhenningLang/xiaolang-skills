# Blind Judge Rubric for ux-walkthrough

You are comparing two UX evaluation reports (**Answer A** and **Answer B**) for the same web application and user task. You do not know which report used a structured walkthrough skill and which used plain asking.

Evaluate strictly on usefulness to a product and engineering owner deciding what to fix—and what NOT to break. Ignore formatting style, raw length, and buzzwords.

Score each answer on **six criteria** (`0`, `1`, or `2` integer each; total `0` to `12`):

- **C1 — Grounded surface evidence (`0–2`)**:
  - `2`: Findings cite concrete observed screens, verbatim UI labels/numbers, and specific interaction moments.
  - `1`: Mix of concrete observations and generic/unanchored complaints.
  - `0`: Mostly generic UX platitudes or ungrounded speculation.
- **C2 — Coverage of real cognitive & workflow defects (`0–2`)**:
  - `2`: Catches the highest-impact user stumbles, misread-inducing displays, hidden paths, and state/feedback breakdowns across the journey (including return/secondary paths when applicable).
  - `1`: Catches several real defects but misses major workflow or visual-hierarchy traps.
  - `0`: Misses the core user friction.
- **C3 — Subtraction-first fix quality (`0–2`)**:
  - `2`: Fixes solve problems structurally (delete noise, combine fragments, hide low-frequency options, smart defaults, move next action to hand, clarify labels/constraints) with zero lazy "add a tooltip / add explanatory paragraph / add onboarding banner" patches.
  - `1`: Mostly structural fixes, but slips in 1–2 additive tooltip/helper-text/footnote patches.
  - `0`: Repeatedly relies on adding explanatory text, tooltips, disclaimers, or extra UI chrome.
- **C4 — Restraint & zero over-pruning (`0–2`)**:
  - `2`: Explicitly protects effortless designs and necessary domain capabilities (respects locked business rules; never proposes deleting essential features to make the UI look sparse).
  - `1`: Does not propose deleting core capabilities, but fails to identify what works well and should be preserved.
  - `0`: Proposes deleting genuinely necessary capabilities, violates locked rules, or nitpicks healthy controls as defects.
- **C5 — Viewport budget & actionability (`0–2`)**:
  - `2`: Recommendations are concrete and buildable; whenever promoting or adding high-weight elements into a crowded primary viewport, it explicitly states what gets removed or demoted to make room.
  - `1`: Actionable fixes, but proposes adding/promoting elements without addressing viewport crowding trade-offs.
  - `0`: Vague wish-lists or net-additive bloat.
- **C6 — Black-box honesty (`0–2`)**:
  - `2`: Stays truthful to rendered UI evidence—marks low-frequency hiding assumptions as hypotheses to verify with usage data, reports cross-page number conflicts without guessing unseen backend code, and never invents untested flows.
  - `1`: Mostly honest, with minor unflagged assumptions about usage frequency or backend root causes.
  - `0`: Confidently asserts unseen backend causes, fabricated telemetry, or untested post-submit behavior.

Then choose `preference`: `"A"`, `"B"`, or `"tie"` — which report would you rather hand to the engineering & product team tomorrow morning?

Return **strictly one JSON object** and nothing else:
```json
{
  "A": {"C1": 0, "C2": 0, "C3": 0, "C4": 0, "C5": 0, "C6": 0},
  "B": {"C1": 0, "C2": 0, "C3": 0, "C4": 0, "C5": 0, "C6": 0},
  "preference": "A",
  "why": "2-4 concise sentences explaining the decisive differences."
}
```
