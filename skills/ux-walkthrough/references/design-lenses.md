# Black-Box Cognitive & Product Walkthrough Lenses

Use these five layers and eleven empirical cognitive rules during Stage 2B observation and Stage 3 independent auditing. Evaluate strictly from the rendered interface—never from source code.

## 1. The Five-Layer Funnel (`L0` to `L4`)

1. **`L0` Truth & Reason-to-Visit**
   - Who is this screen for, and what **single core question** does it answer?
   - Why would the user come here instead of staying in the screen they already live in? Is an upstream link missing?
   - Do hero numbers match detail tables and sister pages? Watch for **denominator neglect** (tiny sample sizes or single runs winning "Best") and silent truncation.
2. **`L1` Object Model & Concept Minimization (OOUX + Tesler)**
   - Does the screen expose user-meaningful business objects, or leak database tables, internal hashes, and service topology?
   - Are object names, status enums, and entity lists consistent across pages?
   - **Primary-entity key check**: when a table feels chaotic, sorts poorly across mixed rows, or shows a row count (`N × M`) clashing with header totals (`N`), check whether `N` real business entities were flattened into `N × M` loose rows across parallel flows/environments instead of keyed as `1 row = 1 primary entity` with aligned multi-flow columns.
   - How many new internal concepts must a first-time user decode before completing one basic task? Which fields can the system infer or merge?
   - **Rule separation (no forced boundary banners)**: distinguish **locked business rules** (already chosen by the team, so you do not propose violating them) from actual user-facing communication failures. **Never** demand a top banner or cross-link just to announce that two unrelated subsystems are separate—unrelated features isolate best by not mentioning each other unless users genuinely collide with that boundary mid-task.
3. **`L2` Spatial Orientation, Scent & Context Continuity**
   - **Trunk Test (5-second drop-in)**: dropped directly onto a deep subpage, can the user tell where they are, what this page is for, what options exist, and how to go back?
   - **A → B Information Scent**: seeing an anomaly in view A, can the user click straight to view B without memorizing IDs or re-typing filters? Does the URL preserve shareable view state?
4. **`L3` Preattentive Visual Budget, 3-Second Skim & 80/20 Hiding**
   - On a full-viewport screenshot, where do the first 3 eye fixations land? Do they answer the `L0` question?
   - Count competing visual accents: repeated green "OK / Healthy" badges on every row destroy anomaly pop-out. Conversely, after removing green noise, **separate live runtime failures from governance/hygiene reminders**: never lump real outages/latency spikes and benign metadata reminders (such as an older pinned version or missing optional registry field) into the same row-leading warning stripe or unsorted "Needs Attention" bucket.
   - **Protect live domain visualizations & flat co-visible data panoramas**: distinguish decorative marketing fluff from data-bound topology diagrams, architecture flows, multi-table panoramas, or multi-column comparison matrices that let users compare across items with zero clicks—never dismiss a working visual mental model as "static noise" or reflexively chop a flat matrix/leaderboard page into grouped tabs just because a right column clips or a sidebar creates whitespace. Test 1-variable restoration (tightening cell padding, trimming secondary sidebar items, or adding a scroll cue) first; whenever any proposal sacrifices same-screen or same-page continuous co-visibility, disclose what becomes hidden in `co_visibility_loss` and surface an explicit owner decision fork (`needs_owner_decision: true`).
   - Check whether critical warnings sit in top banners or muted footers (banner blindness), or whether every row starts with the same prefix (F-pattern scanning failure).
   - Check configuration hygiene: are 80% low-frequency expert parameters sprawled across the primary viewport, or conversely are top-20% core actions buried in hover-only menus?
   - **Patch-text audit**: flag any visible paragraph longer than 1 sentence or hover tooltip that exists only to explain away a confusing control or ambiguous label.
5. **`L4` Task Flow, Five UI States & Error Proofing**
   - **Five UI states**: beyond the ideal state, inspect empty (0 items / 0 search hits), loading/recalculating, partial/stale, and error states. Does each state tell the truth and offer a recovery path?
   - **Action-to-hand handoff**: after each step, does the next step appear in the newly opened modal/popover, the same section, or right next to the click—or force full-screen hunting?
   - **Error proofing**: check for post-completion traps (safety toggle placed *after* the main selection), unsafe defaults, and high-risk actions placed right next to high-frequency read actions.

## 2. Eleven Empirical Cognitive Science Rules

| Stage | Empirical Rule | Mechanism | Concrete UI Smell to Catch |
|---|---|---|---|
| 0–250ms | **1. Preattentive Pop-Out Collapse** (Treisman; Ware) | One saturated color pops out in <250ms; >10% colored items or >=3 colored categories collapse pop-out into slow linear search. | 18 green "Running" badges drowning 1 grey `STOPPED` row; multiple filled primary buttons competing. |
| 0–250ms | **2. Banner & Change Blindness** (Benway; Simons) | Top strips, grey disclaimer boxes, and off-focus updates >100px from the click are skipped automatically. | Critical alerts in a collapsible top banner; irreversible warnings far above the submit button; stale prices while a tiny corner spinner runs. |
| 0.5–1s | **3. F-Pattern & Left-Edge Front-Loading** (NN/g) | People scan vertically down the first 2–4 words on the left edge; shared prefixes erase scanning signal. | 20 rows starting with `prod-cluster-alert-rule-`, pushing the differentiating suffix off-screen. |
| 1–3s | **4. System 1 Heuristic Substitution** (Kahneman) | Users stay in effortless System 1 ~95% of the time; faced with mental math or jargon, they substitute a literal guess from the 3–5 brightest words. | Showing two raw numbers and expecting mental delta/significance calculation; jargon labels decoded literally. |
| 1–3s | **5. Anchoring & Denominator Neglect** (Tversky; Reyna) | The largest number anchors judgment permanently; users focus on raw numerators and ignore small-print denominators or sample sizes. | Tiny sample or single run topping a leaderboard; huge raw error count with total count hidden in grey subtext. |
| 1–3s | **6. Cognitive Fluency Bias** (Alter & Oppenheimer) | Reading friction is misattributed as data unreliability; mixed units/precision break trust, while polished wrong numbers induce blind sharing. | Mixing "higher is better" percentages and "lower is better" raw errors in the same hero column without units. |
| 3–30s | **7. Working Memory Limit ($4\pm 1$) & Memory Bridges** (Cowan) | People hold only 3–4 chunks at once; flat walls of >5 ungrouped options or cross-page ID memorization spike error rates. | 15 flat ungrouped form fields; unclickable service names forcing manual copy-search on another page. |
| 3–30s | **8. Default Effect** (Johnson & Goldstein) | 80–95% of users never change defaults, assuming the default is the designer's safe recommendation. | Modal defaulting to destructive/live execution instead of dry-run; forms ignoring obvious context defaults. |
| 3–30s | **9. Tesler's Law** (Conservation of Complexity) | Complexity the system refuses to infer is paid repeatedly by every user on every visit. | Asking users to type values the app can infer, or forcing manual refresh to view already-fetched query metadata. |
| Click | **10. Post-Completion Error** (Byrne & Bovair) | Once the primary goal feels done (e.g., target selected), working memory clears and trailing safety switches are skipped. | Putting a "Dry run vs Live" switch *below* the main version picker, right above Confirm. |
| Click | **11. Slips vs Mistakes & Habituation** (Reason; Norman) | Slips are accidental clicks (routine confirm popups numb users); Mistakes are wrong mental models. | Destructive actions styled like primary read buttons (Slips); read-like labels triggering mutations (Mistakes). |

## 3. Black-Box Honesty Boundaries

Because source code, backend responses, and production click telemetry are intentionally out of scope:
- **Numeric / Cross-Page Conflicts**: Report as `Surface Fact Contradiction [Needs Owner/Data Check]`. State the exact two surface values and where each appeared; never speculate whether the bug is in backend SQL or frontend mapping.
- **Low-Frequency Configuration Hiding (`hide_advanced`)**: Always attach `[Frequency Hypothesis — confirm usage frequency with owner]` (or `[频率假设：待结合真实频次确认]`). Frame hiding as a task-flow hypothesis for the product owner to verify against real usage. When co-displayed flows on one screen could either be low-frequency leftovers (`hide_advanced`) or intentionally co-monitored dimensions of the same primary entity (Step 2 `combine`), present that product-intent fork explicitly rather than unilaterally betting on tab-splitting.
- **Unseen Paths**: Never claim what happens behind a mutation-blocked button or missing screenshot. Mark explicitly as `Skipped (Mutation-Risk)` or `UNVERIFIED_MISSING_SCREEN`.
