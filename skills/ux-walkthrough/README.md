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
- when you want the agent to edit frontend CSS or component source code directly.

## 2. How it works

![five-stage black-box walkthrough method](../../docs/figures/ux-walkthrough/method.en.png)

1. **Black-box setup.** Confirm entry URLs (or an ordered screenshot pack), sample mode (`multi` across several items or `single` for singleton pages like global settings), 1 to 4 goal-oriented roles, team-locked business rules, and read-only boundaries. Default confirmation is a short 4-row table in chat; an optional local setup page is bundled for larger runs.
2. **Beat A — Blind mental script.** A fresh sub-agent with no URL and no browser access writes down what a user with this role and goal expects to see first, how each step should hand off to the next, and where they would look first if stuck. The script checks the prompt for URL spoilers and locks the script with a SHA-256 digest.
3. **Beat B — Live walkthrough.** A brand-new fresh sub-agent runs outside the target git repository, captures full desktop screenshots, and logs each semantic user sub-goal in two steps: lock the expectation before acting (`intent`), perform the action and inspect the screenshot, then record four objective friction checks (`observe`). Friction accumulates across the whole journey instead of killing the browser mid-flow. Static 0-click visual noise is registered separately as static screens.
4. **Independent screenshot audit.** Another fresh sub-agent inspects the PNG screenshots against the trace to catch softened self-reports, explicitly lists 0-friction designs that should be preserved, and proposes fixes using an ordered 6-step subtraction ladder:
   - **Delete noise** (without cutting real user capability) -> **Combine fragments** -> **Hide low-frequency controls** (tagged as a black-box frequency hypothesis) -> **Displace work to the system** -> **Rearrange to hand** (naming what gets demoted when promoting into a crowded primary viewport) -> **Rename or constrain**.
5. **Isomorphic report & sign-off.** The script writes `report.md` and an interactive offline `report.html` containing the exact same findings, viewport-normalized callout pins, a Before/After Attention Card (at most 3 focal points plus an element disposition table), and Accept/Reject/Note buttons that export `decisions.md`.

![five cross-host enforcement gates](../../docs/figures/ux-walkthrough/gates.en.png)

## 3. Browser prerequisites

The state-machine script (`scripts/walkthrough.py`) uses Python 3 and its standard library only. To walk a live site, the host agent uses whichever browser tool is installed:

- **CLI browser (recommended)**: `agent-browser` or Playwright. Supports named sessions, full-viewport screenshots, and post-session `POST` request checks.
- **Built-in host browser / MCP**: works with the same `intent` / `observe` ledger and strict Cancel/Esc mutation safety.
- **Zero-install fallback (`screenshot-pack`)**: supply a folder of ordered screenshots; the skill audits static visual load and supplied transitions, marking unprovided destinations as `UNVERIFIED_MISSING_SCREEN`.

## 4. Evidence and status

**v1 (protocol and offline tests shipped).** The state-machine gates, dual evidence anchors, structured subtraction validator, and isomorphic report builder are covered by offline unit tests under `skills/ux-walkthrough/tests/`.

Controlled benchmark evaluations comparing `ux-walkthrough` against plain asking—measuring true-issue recall, false-positive over-pruning rate, and blind cross-model judge preference under `evals/ux-walkthrough/`—have not been published yet. Numbers will be added here only after result files are committed under `evals/ux-walkthrough/results/`.

## 5. Limits

- **Black-box by design.** Because the skill never reads source code, API schemas, or click telemetry, cross-page numeric mismatches are reported as surface fact contradictions for the owner to verify, and low-frequency hiding proposals are marked as frequency hypotheses rather than proven telemetry facts.
- **Read-only boundary.** Final create, save, delete, publish, and billing submissions are intentionally never clicked, so post-submit server error flows are not exercised in live mode.
- **Host browser differences.** Network-level HTTP-method blocking depends on the browser driver (Playwright supports method routing; URL-pattern CLI tools combine route rules, Cancel/Esc discipline, and post-run `POST` request audits).
- **Controlled evals pending.** Until `evals/ux-walkthrough/results/` is committed, effectiveness against plain asking on a standardized benchmark is not yet reported as a measured score.

## 6. Install

From the [repository root](../../README.md#install): `claude plugin install ux-walkthrough@xiaolang-skills` in Claude Code, or `./install.sh ux-walkthrough` for kilo, opencode, Codex, Antigravity, and other agents that read `~/.agents/skills`.
