# UI Copy Restraint — Execution Playbook

Operational guide for stripping explanatory UI bloat cleanly without breaking layouts, losing honest caveats, or corrupting multi-locale i18n bundles.

## 1. Surface Boundary Audit (Restrained UI vs. Exempt Editorial)

Before touching any copy, partition the repository into two zones so you never butcher genuine documentation or leave dashboard cards noisy:

| Zone | Typical Files / Routes | Treatment |
|:---|:---|:---|
| **Restrained UI (Strict)** | Dashboards, leaderboards, analytics cards, charts, tables, filter bars, modals, forms, navbars, `core.json` / `ui.json` / `common.json` | Enforce all 3 hard red lines, delete redundant copy slots, run `lint` / `check` |
| **Exempt Editorial / Disclosure** | Long-form articles, methodology reports, changelogs, privacy/terms/legal pages, `reports.json`, `docs/`, content inside `<Popover>` / `<Tooltip>` / `<details>` / `<article>` | Exclude via default editorial globs, `--exclude`, or `.ui-copy-restraint.json` |

## 2. Concrete Before / After Anatomy (Generic Dashboard & Leaderboard Patterns)

### Pattern A — Decorative Eyebrow Pill Above a Chart
- **Before**:
  ```tsx
  <span className="eyebrow pill">● Real-time synthesis · Bar chart overview</span>
  <h2>Composite Leaderboard</h2>
  ```
- **Why it fails**: The bars immediately below already show a bar chart, and "real-time synthesis" adds zero decision value.
- **After** (delete the slot completely):
  ```tsx
  <h2>Composite Leaderboard</h2>
  ```

### Pattern B — Subtitle Narrating Tabs 8px Below It + Obvious Axis Labels
- **Before**:
  ```tsx
  <header>
    <h2>01 Retrieval · Composite</h2>
    <a href="#full">Full table ↗</a>
  </header>
  <p className="card-subtitle">
    Combines query and similarity search; switch between individual metrics below
  </p>
  <div role="tablist">
    <button>Composite</button>
    <button>Recall@10</button>
    <button>Usable@10</button>
  </div>
  <div className="axis-meta">
    <span>Participating systems</span>
    <span>Higher is better</span>
  </div>
  ```
- **After** (delete subtitle slot, delete `Participating systems`, delete `Higher is better`):
  ```tsx
  <header>
    <h2>01 Retrieval · Composite</h2>
    <a href="#full">Full table ↗</a>
  </header>
  <div role="tablist">
    <button>Composite</button>
    <button>Recall@10</button>
    <button>Usable@10</button>
  </div>
  ```
  *Note*: On a latency or error-rate card where **lower** is better, keep a compact `Lower is better` / `越低越好` label on the axis.

### Pattern C — Multi-Line Methodology Formula & Click Narration Sprawled on a Card
- **Before**:
  ```tsx
  <p className="card-subtitle">
    50% Retrieval (Recall@10 + Usable) + 50% Platform Data (Standard 600) ·
    Verification and Automation added on launch; click any bar to view multi-dimensional details
  </p>
  <p className="footnote">
    Covers 8 tested systems: full commercial platforms ranked #1–#4; subsamples,
    base models, and single-track entries marked as reference only (* marks reference).
  </p>
  ```
- **After** (drop click narration & roadmap filler; tuck essential formula into a `?` popover; keep single clean link to Methodology):
  ```tsx
  <div className="card-title-row">
    <h2>Composite Score</h2>
    <Popover trigger={<button aria-label="Score formula">?</button>}>
      <p>50% Retrieval + 50% Platform Data (Standard 600). Reference items marked with *.</p>
      <a href="/methodology">Methodology</a>
    </Popover>
  </div>
  ```

## 3. Safe Component Slot Removal (Avoid Layout Regressions)

Deleting copy elements carelessly can create awkward empty gaps or misaligned flex rows. Check these four things whenever deleting a slot:

1. **Remove the prop, not just the string**: If `<MetricCard subtitle="..." />` no longer needs a subtitle, stop passing `subtitle` (and remove `subtitle` from the component if no caller legitimately needs it) so future AI edits cannot refill it.
2. **Collapse wrapper containers**: If `<div className="axis-header"><span>Systems</span><span>Higher is better</span></div>` becomes empty after deletion, delete the wrapper `<div>` too so it does not leave 24–36px of blank vertical space or a stray bottom border.
3. **Preserve equal-height alignment in card grids**: When two cards sit side by side (for example Card 01 and Card 02 in a 2-column grid), delete subtitles on **both** cards consistently so the tab bars and chart rows line up horizontally.
4. **Verify `?` popover usability**: Any relocated formula popover must open on click/focus as well as hover (mobile and keyboard accessible), close on `Escape` or outside click, and stay clipped inside the viewport (`max-width`, collision flip).

## 4. Multi-Locale i18n Synchronization Checklist

When a project uses i18n files (`en.json`, `zh.json`, `ja.json`, etc.):

1. **Delete dead keys across every locale**: Removing a subtitle `<p>{t('card.subtitle')}</p>` means removing `card.subtitle` from **all** locale JSON/TS files (unless another active component still references it — grep before deleting!).
2. **Update surviving microcopy across every locale**: Shortening `"回到总览页。"` -> `"返回"` in Chinese must also shorten `"Return to overview page."` -> `"Back"` in English and all sibling locales so no locale keeps stale bloat.
3. **Preserve every placeholder verbatim**: Never drop or rename `{count}`, `{{name}}`, `%s`, `<x-v>`, or `<1></1>` tokens when tightening copy.
4. **Run the project's own i18n key-parity check** immediately after editing so zero missing keys render raw strings like `card.emptyState` on screen.

## 5. Installing Permanent Anti-Relapse Guardrails (`guard` & Stage 4)

One-off cleanup decays within 2–3 PRs unless the rules live inside the target repository:

1. **Add the hard rules block to `AGENTS.md` / `CLAUDE.md`**:
   ```bash
   python3 "$UCR" snippet --format agents-md --lang en \
     --verify-cmd "python3 scripts/ui_copy_restraint.py lint src"
   ```
   (Use `--lang zh` for Chinese repositories, and pass the repo's actual lint/verify command.)
2. **Add `.ui-copy-restraint.json`** if the project has custom editorial folders, tighter character budgets, or domain-specific banned phrases.
3. **Wire the lint check into CI / `verify`**:
   - Option A: Invoke the installed skill script directly in local/CI scripts (`python3 <path>/ui_copy_restraint.py lint src --config .ui-copy-restraint.json`).
   - Option B: Copy the exact banned regex patterns and character budgets into the project's existing `i18n-verify` / `eslint` / `Makefile` verification script so CI runs with zero external skill dependency.
4. **Keep strict flags opt-in during initial rollout**:
   - Start with default `lint` (`ui_narration`, `redundant_chrome`, `over_budget_ui_copy`).
   - Add `--strict-slots` once existing card templates are cleaned.
   - Add `--strict-microcopy` once trailing periods and wordy button strings are normalized.
