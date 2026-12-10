# Product Subtraction Playbook (The 6-Step Fix Ladder)

Synthesized from Giles Colborne (*Simple and Usable*: Remove, Organize, Hide, Displace), John Maeda (*Laws of Simplicity*: SHE/SLIP), ECRS (Eliminate, Combine, Rearrange, Simplify), Alan Cooper (*About Face*: Optimize for the Probable, Provide for the Possible), Basecamp (*Obvious / Easy / Possible*), and Luke Wroblewski (*Obvious Always Wins*).

When a screen is cluttered, slow to scan, or error-prone, always work down this ladder **in order (`1 -> 6`)**. Never default to adding helper paragraphs, tooltips, or onboarding tours to patch a broken structure.

## The Ordered Ladder

| Priority | `action_type` | What to do | Hard guardrail (anti-over-pruning & hygiene) |
|---|---|---|---|
| **1** | `delete_noise` | Remove extraneous cognitive noise: repeated identical "Healthy/OK" row badges, empty marketing/welcome banners inside workspaces, duplicate CTAs, patch paragraphs (>1 sentence), redundant tooltips, dead 0-result filters, and disabled controls that cannot apply to the current selection. | **Never delete real user capability to make a screen look empty.** Necessary low-frequency features (rollback, advanced diagnostics, billing parameters, export) move to Step 3 (`hide_advanced`), never Step 1. |
| **2** | `combine` | Merge fragmented controls or views serving the same decision: join split tables on one business object, inline compute+storage subtotals beside the total, merge duplicated CPU/RAM summary cards with their inputs, join multi-series curves by timestamp in one table. | Combine only co-dependent information for the same decision. Do not cram unrelated role workflows onto one screen. |
| **3** | `hide_advanced` | Progressive disclosure (80/20): keep the high-frequency core parameters visible (`Obvious`) and fold low-frequency expert variants, sub-generations, or administrative controls behind clearly scented disclosures (`Possible`, e.g., `All architecture generations (11) ▸`, never vague `More...`). | **Wroblewski guardrail**: never hide top-20% core actions or primary diagnostic paths inside hover-only or nested `More...` menus. **Black-box honesty**: always tag `hide_advanced` with `[Frequency Hypothesis — confirm usage frequency with owner]`. |
| **4** | `displace_to_system` | Shift complexity from the human to the system: smart safe defaults, pre-computed deltas/significance instead of mental math, auto-carrying filters across pages, locking Export/Share during async recalculation, reusing already-fetched query metadata without manual refresh. | Auto-inferred values must stay visible and overridable; any default with side effects must land on the **safest** setting. |
| **5** | `rearrange_to_hand` | Align visual order with user task order (`1 -> 2 -> 3`): bring core inputs/answers into the primary viewport, place the next action at the user's hand (same section, popover, or adjacent to click), move safety mode selectors *before* primary choices (anti-post-completion), keep irreversible warnings `<100px` from the trigger. | **Zero-sum viewport budget**: whenever promoting a high-weight item into a crowded primary viewport (`promotes_to_primary_viewport: true`), explicitly name what old element gets removed or demoted (`replaces_or_demotes`). Filling a missing empty/loading/error state (`fills_missing_state: true`) is exempt. |
| **6** | `rename_or_constrain` | Strip color from normal states so anomalies pop out; replace internal jargon and unlabeled icons with concrete `verb + object` labels; front-load differentiating words on the left edge; disable/filter invalid options at the source; add search/continent grouping to flat 40-item dropdowns; prefer Undo over routine confirm modals. | Do **not** leave an ambiguous label untouched and bolt on a tooltip or parenthetical explanation. |

## Exception Escape Hatch (`exception_inline_cue`)

Only when a **team-locked business rule** genuinely cannot be resolved by Steps 1–6 (for example, a legal or billing constraint fixed by contract), you may propose a single short inline cue (`<=1` sentence, placed `<100px` from the affected control) using `action_type: "exception_inline_cue"` and filling `exception_justification` explaining why Steps 1–6 cannot eliminate it. These are flagged separately for explicit user approval.

## Good vs Bad Fix Examples

- **Bad (additive patch)**: *"Keep the `Health: ok` column next to `State: Firing`, and add a tooltip explaining that Health means rule evaluation health rather than service health."*
- **Good (`rename_or_constrain`)**: *"Rename column `Health` to `Rule eval` and render normal `ok` values in muted neutral text so `State: Firing` owns the only red accent."*

- **Bad (over-pruning)**: *"Delete the CUD discount, GPU, and OS fields so the calculator only has vCPU and RAM."*
- **Good (`rearrange_to_hand` + `hide_advanced`)**: *"Promote `Region`, compact `vCPU/RAM`, and `Boot disk size` to the top of the primary viewport, demoting default `1 instance x 730 h/mo` and `Free Linux OS` into a single expandable summary row below. Keep all pricing dimensions accessible."*

- **Bad (blind viewport promotion)**: *"Add a breakdown table, quick presets, and export guidance card to the top of the page."*
- **Good (`combine` + zero-sum `replaces_or_demotes`)**: *"Inline a two-line Compute + Boot disk subtotal inside the existing `Cost details` card, replacing the empty whitespace and static grey wireframe placeholder in the Share dialog."*
