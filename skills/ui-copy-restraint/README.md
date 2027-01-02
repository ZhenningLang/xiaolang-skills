# ui-copy-restraint

[中文](README.zh.md)

A systemic workflow and deterministic lint/ledger CLI to eliminate AI-generated explanatory UI copy bloat — decorative eyebrow pills, card subtitles narrating nearby tabs, obvious column labels, default `Higher is better` badges, and multi-line gray disclaimers — and lock in permanent anti-relapse guardrails so bloat does not return on the next edit. This page is for people. The instructions your agent reads are in [SKILL.md](SKILL.md).

## 1. What it does

![Dual-mode five-stage ui-copy-restraint workflow](../../docs/figures/ui-copy-restraint/method.en.png)

Telling a coding agent to "be more restrained" or "write fewer explanations" wears off by the next PR. AI agents keep adding redundant UI text because component templates expose empty copy slots, review fear pushes them to dump methodology paragraphs onto cards, and nothing mechanically blocks verbose copy. `ui-copy-restraint` fixes all three layers at once:

- **Two execution modes (disambiguated upfront)**:
  - **Strip Existing UI (`strip`)**: audit frontend templates and i18n bundles, delete redundant copy slots, relocate unavoidable formulas/caveats into `?` popovers or methodology pages, compress surviving microcopy across all locales, and verify visually before/after.
  - **Install Guardrails (`guard`)**: generate `.ui-copy-restraint.json`, install the 3 countable hard red lines into `AGENTS.md` / `CLAUDE.md`, and wire deterministic linting into project verification before bloat accumulates.
- **Extendable rules & pattern layer (`references/rules-and-patterns.md` + `.ui-copy-restraint.json`)**: bilingual (English + Chinese) bloat patterns, dual CJK/Latin character budgets (`42` CJK / `110` Latin by default), microcopy craft rules, and explicit protection for counter-intuitive labels (`Lower is better` / `越低越好`), editorial/report surfaces, and `?` popover disclosures.
- **Deterministic CLI (`scripts/ui_copy_restraint.py`)**: pure Python 3 standard-library tool (`scan` / `lint` / `init` / `mark` / `status` / `check` / `init-config` / `snippet`) that scans `.tsx/.jsx/.ts/.js/.html/.vue` templates and JSON/TS i18n files across 5 buckets (`ui_narration`, `redundant_chrome`, `over_budget_ui_copy`, `copy_slot_bloat`, `microcopy_friction`), enforces an outside-repo zero-skip cleanup ledger, requires non-empty reasons for inline ignores (`ui-copy-restraint-ignore: <reason>`), and outputs copy-ready `AGENTS.md` rule snippets.
- **Visual restraint verification**: checks Before/After desktop and mobile screenshots directly so deleted DOM slots leave crisp spacing, working `?` popovers, and zero broken i18n keys.

## 2. When to use

- **Use when**: a dashboard, leaderboard, analytics app, console, or SaaS page is crowded with explanatory gray text, redundant pills, subtitles repeating tab labels, or card footnotes — or you want to prevent AI agents from adding that clutter to a frontend repo.
- **Not for**: long-form articles, methodology reports, legal policies, marketing copywriting, visual theme restyling (use [ui-theme](../ui-theme/README.md)), or read-only black-box UX audits (use [ux-walkthrough](../ux-walkthrough/README.md)).

## 3. Status & limits

- **v1.0**: Deterministic CLI (`scripts/ui_copy_restraint.py`) is covered by unit tests including hostile/malformed input tests and mutation checks (`python3 -m unittest discover -s skills/ui-copy-restraint/tests`); cross-model blind evals have not been run yet.
- Static scanning targets standard JSX/TSX/HTML/Vue markup and JSON/JS/TS i18n bundles; strings assembled dynamically at runtime across helper functions or fetched from a remote CMS still require visual review in Stage 5.
- Default patterns cover English and Simplified Chinese; projects in other languages can add localized patterns in `.ui-copy-restraint.json`.

## 4. Install

From the [repository root](../../README.md#install): `claude plugin install ui-copy-restraint@xiaolang-skills` in Claude Code, or `./install.sh ui-copy-restraint` for kilo, opencode, Codex, Antigravity, and other agents that read `~/.agents/skills`.
