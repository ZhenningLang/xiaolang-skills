# ux-walkthrough

[中文](README.zh.md)

A strict black-box cognitive walkthrough for task-oriented web interfaces. It evaluates a live product strictly from what a real user sees and does on screen—never by reading source code—and turns friction into structured product-subtraction proposals instead of piling on tooltips and helper paragraphs. This page is for people. The instructions your agent reads are in [SKILL.md](SKILL.md).

## 1. When to use it

Use it when you want an honest, user-first UX and information-architecture audit of a working web interface:

- SaaS workflows, multi-step configuration forms, admin consoles, or internal tools;
- dense data views and monitoring dashboards (scan-to-drilldown workflows);
- screens where developers feel "everything is right there" yet real users still hesitate, misread numbers, or get lost.

Do not use it:

- for pure marketing landing pages, brand posters, or long-form editorial typography polish with no task loop;
- for code-level quality audits, DOM-attribute WCAG scans, or security testing;
- when you want the agent to edit target frontend production CSS or component source code directly (the skill can optionally generate a standalone offline redesign prototype in `<run-dir>` after user sign-off, without touching repository code).

## 2. How it works

![five-stage black-box walkthrough method](../../docs/figures/ux-walkthrough/method.en.png)

1. **Black-box setup.** Confirm entry URLs (or an ordered screenshot pack), sample mode (`multi` across several items or `single` for singleton pages like global settings), 1 to 4 goal-oriented roles, team-locked business rules, read-only boundaries, plus two plain-language questions isolated from Beat A (*"Is there a reference site this was modeled after?"* and *"Which parts of the current page do you like and want left untouched?"*) and an initial inventory of co-visible blocks/tables. Default confirmation is a short 4-row table in chat; an optional local setup page is bundled for larger runs.
2. **Beat A — Blind mental script.** A fresh sub-agent with no URL and no browser access writes down what a user with this role and goal expects to see first, how each step should hand off to the next, and where they would look first if stuck. The script checks the prompt for URL spoilers and locks the script with a SHA-256 digest.
3. **Beat B — Live walkthrough.** A brand-new fresh sub-agent runs outside the target git repository, captures full desktop screenshots, and logs each semantic user sub-goal in two steps: lock the expectation before acting (`intent`), perform the action and inspect the screenshot, then record four objective friction checks (`observe`). Friction accumulates across the whole journey instead of killing the browser mid-flow. Static 0-click visual noise is registered separately as static screens.
4. **Independent screenshot audit.** Another fresh sub-agent inspects the PNG screenshots against the trace to catch softened self-reports, explicitly lists 0-friction designs that should be preserved, and proposes fixes using an ordered 6-step subtraction ladder:
   - **Delete noise** (without cutting real user capability) -> **Combine fragments** -> **Hide low-frequency controls** (tagged as a black-box frequency hypothesis) -> **Displace work to the system** -> **Rearrange to hand** (naming what gets demoted when promoting into a crowded primary viewport) -> **Rename or constrain**.
5. **3-layer progressive decision report & reconciled redesign prototype.** To avoid dumping a raw wall of findings onto the human decision-maker, `report.html` and `report.md` lead with a plain-language **Before → After Blueprint** and preserved good designs, force every change that sacrifices same-screen or same-page continuous co-visibility (`co_visibility_loss`) into an explicit **Product Fork** with per-option standalone fix directives (plus a compact data-contradiction table), and fold only pure zero-loss safety/de-cluttering fixes into a pre-selected 1-line checklist that expands on click to show full-viewport screenshots with callout pins (while keeping the full evidence SSOT intact below for engineering). Chat handoff stays within one screen. Only on user approval does the agent freeze the option-bound `prototype_brief.md` + `prototype_contract.json`, build a standalone clickable `prototype.html` outside the target repo from the browser's already-rendered DOM/CSS substrate (preserving rendered numbers verbatim), run `reconcile-prototype` to block silent section/column drops or number mutations and flag chrome/style drift for visual sign-off, and offer an optional second walkthrough round.

![five cross-host enforcement gates](../../docs/figures/ux-walkthrough/gates.en.png)

## 3. Browser prerequisites

The state-machine script (`scripts/walkthrough.py`) uses Python 3 and its standard library only. To walk a live site, the host agent uses whichever browser tool is installed:

- **CLI browser (recommended)**: `agent-browser` or Playwright. Supports named sessions, full-viewport screenshots, and post-session `POST` request checks.
- **Built-in host browser / MCP**: works with the same `intent` / `observe` ledger and strict Cancel/Esc mutation safety.
- **Zero-install fallback (`screenshot-pack`)**: supply a folder of ordered screenshots; the skill audits static visual load and supplied transitions, marking unprovided destinations as `UNVERIFIED_MISSING_SCREEN`.

## 4. Evidence

Six hybrid web-app tasks: four self-contained interactive dynamic SPAs built for this benchmark (`release-console`, `pipeline-wizard`, `quota-billing`, `alert-routing`, each with planted cognitive traps and explicit healthy negative controls that must not be over-pruned) plus two real public multi-page web apps not authored for this benchmark (`gcp-calculator`, `grafana-play`).

Each task was evaluated twice by **Gemini 4 Neon** using the same browser tool (`agent-browser`, `1440x900` viewport, read-only black-box): once following `ux-walkthrough`, once by plain asking. A judge from another company (**Claude Opus 5.5**, clean CLI with global instructions and tools disabled) saw the two reports under labels A and B only, scored each on six criteria from 0 to 2, and picked a preference. Every pair was judged twice with the labels swapped, for **12 judgments** in all.

![which report the judge preferred, per task and order](../../docs/figures/ux-walkthrough/preferences.en.png)

| | `ux-walkthrough` | Plain asking | Tie |
|:---|:---:|:---:|:---:|
| Preferred, of 12 judgments | 12 | 0 | 0 |
| Preferred in both orders, of 6 tasks | 6 | 0 | 0 |
| Higher total score in both orders, of 6 tasks | 6 | 0 | 0 |

The judge preferred label A 6 times and label B 6 times, so label position did not drive the result.

![mean score per criterion](../../docs/figures/ux-walkthrough/criteria.en.png)

Mean total out of 12: **11.75** with `ux-walkthrough`, **8.0** by plain asking.

- **Where plain asking matches or edges ahead**: both arms reach the ceiling on grounded surface evidence (`C1`: **2.0** vs **2.0**), and plain asking slightly edges ahead on raw defect-hunting breadth (`C2`: **1.75** vs **2.0**)—on `quota-billing` and one order of `gcp-calculator`, unconstrained exploration probed extra secondary edges (such as broken filter resets on browser back or hidden egress/IP costs) that the structured walkthrough did not expand on.
- **Where `ux-walkthrough` creates the gap**: subtraction-first fix quality (`C3`: **2.0** vs **0.75**—plain asking repeatedly fell back to tooltips, footnotes, and extra warning cards), restraint and zero over-pruning (`C4`: **2.0** vs **1.25**—explicitly protecting healthy designs and locked domain controls), viewport budget trade-offs (`C5`: **2.0** vs **1.0**), and black-box honesty (`C6`: **2.0** vs **1.0**—marking frequency assumptions and surface contradictions instead of asserting unseen telemetry or backend causes).

Result file: [`evals/ux-walkthrough/results/2026-12-10-six-tasks.json`](../../evals/ux-walkthrough/results/2026-12-10-six-tasks.json), holding every task, answer, and judge reply. How it was run: [evals/ux-walkthrough/README.md](../../evals/ux-walkthrough/README.md).

## 5. Limits

- **Black-box by design.** Because the skill never reads source code, API schemas, or click telemetry, cross-page numeric mismatches are reported as surface fact contradictions for the owner to verify, and low-frequency hiding proposals are marked as frequency hypotheses rather than proven telemetry facts.
- **Read-only boundary.** Final create, save, delete, publish, and billing submissions are intentionally never clicked, so post-submit server error flows are not exercised in live mode.
- **Host browser differences.** Network-level HTTP-method blocking depends on the browser driver (Playwright supports method routing; URL-pattern CLI tools combine route rules, Cancel/Esc discipline, and post-run `POST` request audits).
- **Evaluation limits.** Six tasks, one answering model, one judge model, one run, and no human scorer yet. Four of the six tasks were authored alongside the benchmark (offset by two real public web apps), and three of the six rubric criteria (`C3`, `C4`, `C5`) directly measure habits the skill enforces; a rubric weighted purely toward unconstrained bug-hunting breadth (`C2`) would narrow or reverse the gap.

## 6. Install

From the [repository root](../../README.md#install): `claude plugin install ux-walkthrough@xiaolang-skills` in Claude Code, or `./install.sh ux-walkthrough` for kilo, opencode, Codex, Antigravity, and other agents that read `~/.agents/skills`.
