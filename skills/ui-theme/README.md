# ui-theme

[中文](README.zh.md)

Reference-driven UI design-system workflow for **scaffolding a new themed web page/app from scratch** or **retrofitting an existing web application**: pick a distinctive live showcase site from an independently extendable catalog, extract its 6-layer visual DNA into `DESIGN.md`, either initialize a clean themed starter scaffold or scan the existing codebase deterministically so interior charts, progress meters, donuts, and alarms are not skipped, and verify side-by-side with realistic data.

## 1. What it does

![Dual-mode five-stage ui-theme workflow](../../docs/figures/ui-theme/method.en.png)

Naive "make my app look like site X" prompts usually repaint the sidebar and card backgrounds while leaving interior charts, hand-rolled progress bars, pie charts, and alert badges on generic defaults. `ui-theme` enforces a 5-stage pipeline that separates **reference data** from **execution logic**:

- **Two execution modes (disambiguated upfront)**: supports both **Scaffold New Page/App (`scaffold`)** — generating a clean `vite-react` or `html` themed starter with `DESIGN.md`, CSS tokens, post-FX, shared primitives, and a living showcase view — and **Retrofit Existing App (`retrofit`)** — auditing and upgrading every surface across an existing frontend. If intent is ambiguous, Stage 1 asks the user upfront.
- **Independent reference data (`references/showcase-catalog.md`)**: a curated table of 50+ verified opinionated design-system and component showcase sites grouped by aesthetic family (Mission Control & Telemetry, Precision AI Infra, Industrial Hardware & Terminal, Editorial & Paper Craft, Liquid Glass & Native OS, Neo-Brutalist & Retro, Specialized Data-Viz, plus meta-directories). Append or replace rows without editing `SKILL.md`.
- **6-layer DNA extraction (`references/dna-and-audit-playbook.md`)**: captures Surface & Framing, Atmosphere & Post-FX (grain, bloom, vignette), Typography & Casing, Chart Grammar, Telemetry Meters, and Alarm Motion Cadence into `DESIGN.md`.
- **Deterministic scaffold & surface ledger (`scripts/ui_theme.py`)**: standard-library Python CLI (`scaffold` / `scan` / `init` / `mark` / `status` / `check`) that generates clean starter skeletons, finds every chart file, inline percentage progress bar, destructive badge/banner, dark-invisible chart stroke (`#0f172a`, `#1e293b`), light-mode leak, pill conflict, `<Card className="flex">` vertical bloat trap, and persisted theme/language `localStorage` trap — and blocks completion until every tracked file is resolved (`done` or explicitly `exempt`).
- **Side-by-side visual verification**: checks realistic-scale numbers, active alarms, and multi-threshold meters at desktop and mobile viewports before shipping.

## 2. When to use

- **Use when**: you want to initialize a new page/app scaffold directly in a high-craft reference style, OR an existing dashboard, ML lab console, admin panel, or internal tool looks like generic SaaS and needs a cohesive, opinionated visual system across every screen and chart.
- **Not for**: black-box UX task-flow reviews without editing code (use [ux-walkthrough](../ux-walkthrough/README.md)), backend architecture, or copywriting.

## 3. Status & limits

- **v1.1**: Hardened after first live retrofit trial — added single-primary-reference lock, explicit Must-Demolish visual delta list + Before baseline screenshot, 5-Foot Squint Test + mandatory main-agent PNG inspection, plain-CSS `999px` pill detection, and `--polarity dual` support. `scripts/ui_theme.py` is covered by unit tests (`python3 -m unittest discover -s skills/ui-theme/tests`); cross-model blind evals have not been run yet.
- The scanner focuses on React/TypeScript/Tailwind/Recharts/ECharts patterns; projects using Canvas/WebGL chart renderers or custom CSS-in-JS abstractions may still require manual inspection alongside the ledger.
