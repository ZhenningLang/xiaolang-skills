# UI Copy Restraint — Rules & Pattern Catalog

This file is the **extendable data layer** for `ui-copy-restraint`. Add domain-specific bloat patterns, tune length budgets, or document new slot anti-patterns here (and mirror project-specific overrides in `.ui-copy-restraint.json`) without rewriting workflow logic in `SKILL.md`.

## 1. The 3 Hard Red Lines (Countable Cut-or-Keep Verdicts)

| Red Line | Rule | Concrete Failure Example | Structural Fix |
|:---|:---|:---|:---|
| **Red Line 1: Zero Narration** | Never write text that restates what a visible control, chart type, or click affordance already shows. | `"Switch between Weekly, Monthly, and Quarterly views"` 8px above `[Weekly \| Monthly \| Quarterly]` tabs; `"Bar chart overview"`; `"Click any bar to view details"` | Delete the entire `<p>` / subtitle prop and its i18n key. Make hover/cursor state obvious instead. |
| **Red Line 2: Deletion Test** | If removing a helper sentence leaves the screen understandable, delete the **entire DOM element** — never shrink it into faint gray filler. | `"Compare combined retrieval and accuracy scores across evaluated models"` under a card titled `Composite Score` | Delete the DOM node and remove the key from every locale file. |
| **Red Line 3: Surface Budget** | Zero multi-line (2+ line) methodology, formula, disclaimer, or roadmap blocks on non-editorial UI surfaces. | `"50% Search (Recall@10) + 50% Data (Standard 600) · Upcoming modules added on launch; full commercial platforms ranked #1-#4, subsamples marked with *"` | Move short formula (`<= 2` lines) into a `?` popover beside the title; move full inclusion criteria to the Methodology page. |

## 2. Default Scanner Buckets & Built-in Patterns

The deterministic CLI (`scripts/ui_copy_restraint.py`) groups hits into **5 buckets**:

| Bucket | Default Severity | What It Catches | Built-in Patterns (EN & ZH) |
|:---|:---|:---|:---|
| `ui_narration` | Blocking (`lint` & `check`) | Copy narrating clicks, tab switches, hover actions, or chart types | **ZH**: `点击…(查看\|看\|展开\|切换\|了解\|进入)`, `可(直接)?切换`, `支持…切换`, `(柱状图\|折线图\|图表\|表格\|数据\|榜单)一览`, `以下为`, `如下所示`<br>**EN**: `click [on] [any/a/the] [bar/row/card/…] to (view\|see\|open\|inspect\|explore\|drill\|switch)`, `(you can) switch between`, `toggle between`, `(bar chart\|line chart\|chart\|table\|visual) overview`, `hover (over\|on) … to (view\|see)`, `use (the) tabs (below\|above)` |
| `redundant_chrome` | Blocking (`lint` & `check`) | Default-intuition direction hints, obvious entity column headers, decorative synthesis phrases | **ZH**: `越高越好`, `参评系统`, `参评模型`, `实时合成`<br>**EN**: `Higher is better`, `Participating systems`, `Participating models`, `Real-time synthesis`<br>*Protected negative controls*: `Lower is better` and `越低越好` are **never** flagged because lower-is-better is counter-intuitive. |
| `over_budget_ui_copy` | Blocking (`lint` & `check`) | Exposed formula chains, over-length UI strings, or multi-sentence explanation slots outside disclosures | Formula chains (`\d+% … + \d+%`); strings exceeding `42` CJK chars or `110` Latin chars; multi-sentence strings inside `subtitle`/`desc`/`note`/`footnote`/`caption`/`helper`/`disclaimer` slots. Exempt inside `<Popover>`, `<Tooltip>`, `<HoverCard>`, `<details>`, `<article>`, `role="tooltip"`, and editorial/tooltip i18n keys. |
| `copy_slot_bloat` | Ledger-tracked (`strip`); optional `--strict-slots` (`lint`) | Component DOM slots that invite AI filler | 1. Subtitle/description element or JSX `subtitle=`/`description=` prop within 8 lines above a tablist / segmented control / button group.<br>2. Eyebrow/kicker/pill/badge element containing overview/synthesis filler.<br>3. Exposed `.footnote` / `.card-note` / `.chart-note` / `.methodology-note` / `.disclaimer` outside a disclosure container. |
| `microcopy_friction` | Diagnostic; optional `--strict-microcopy` | Wordy or unpolished short UI copy | Trailing period (`.` / `。`) on standalone single-sentence UI strings (`<= 30` CJK / `<= 75` Latin chars); demonstrative bloat (`这个…不存在`, `This … does not exist`, `There are currently no`); wordy button verbs (`回到…首页/总览/列表`, `点击这里`, `Click here to`, `Go back to`). |

## 3. Microcopy Compression Rules

Apply these deterministic rewrites to surviving UI microcopy (buttons, labels, empty states, errors, metric callouts):

| Category | Rule | Before (Bloated) | After (Restrained) |
|:---|:---|:---|:---|
| **Demonstratives & subjects** | Drop `"this"` / `"currently"` / `"这个"` / `"当前版本"` when the container already establishes context. | `这个基准不存在` / `This benchmark does not exist` | `基准不存在` / `Benchmark not found` |
| **Buttons & links** | Keep only the core action verb (or verb + object when ambiguous). | `回到自助基准` / `Click here to go back` / `添加同事` / `改提示词试一试` | `返回` / `Back` / `添加` / `修改提示词` |
| **Tone** | Neutral, concise written phrasing — no chatty filler. | `没设` / `名字可能写错了` / `没有找到这个人` | `未设置` / `名称有误` / `未找到` |
| **Empty & error states** | Short `No X yet` / `Not found` / `暂无` / `未找到` / `无法…` pattern. | `这个版本还没有开发集跑分` / `There are currently no runs for this version` | `该版本暂无跑分` / `No runs yet` |
| **Metric callouts** | Compress explanations into tight noun phrases. | `当前版本开发集上主指标均值最高的方案，和跑分表默认排序一致` | `主指标最优` / `Top primary metric` |
| **Terminal punctuation** | No trailing `.` or `。` on standalone single-sentence UI labels, buttons, headings, or short status lines. Keep internal punctuation in multi-sentence prose. | `No runs yet.` / `暂无跑分。` | `No runs yet` / `暂无跑分` |

## 4. Disclosure Escape Hatch (`?` Popover vs. Methodology Page)

Restraint never means hiding honest caveats or faking precision. Route required qualifiers by length:

| Qualifier Type | Where It Belongs | Never Put It Here |
|:---|:---|:---|
| **Counter-intuitive direction** (`Lower is better` / `越低越好`, units like `ms`, `%`) | Compact inline axis/unit label | Do not delete |
| **Short caveat or weighting formula** (`<= 2` lines, e.g., `"50% Recall@10 + 50% Calibration; n=600"`) | Compact `?` icon popover/tooltip beside the card or metric title | Exposed subtitle below title or gray paragraph below chart |
| **Subsample or reference badge on a single row** (`n=60`, `Preview`, `Reference`) | Compact inline tag on that row only | Multi-line card footnote explaining all badge definitions |
| **Full sampling rules, exclusions, changelog, roadmap** | Dedicated Methodology / Docs page linked cleanly once in navigation or header | Card footers, chart captions, or dashboard headers |

## 5. Project Config Schema (`.ui-copy-restraint.json`)

Generate a starter file with `python3 "$UCR" init-config --out .ui-copy-restraint.json`. The CLI auto-discovers `.ui-copy-restraint.json` inside `<src>` or `<src>/..`, or reads `--config <path>`:

```json
{
  "max_cjk_chars": 42,
  "max_latin_chars": 110,
  "exclude": ["docs/*", "articles/*", "*reports*.json"],
  "exempt_key_patterns": ["(?:^|\\.)(methodology|tooltip|popover|help)(?:\\.|\\[|$)"],
  "allowlist_keys": ["checkout.regulatoryNotice"],
  "allowlist_files": ["pages/LegacyConsent.tsx"],
  "extra_narration_patterns": [
    {
      "id": "project-guide-filler",
      "pattern": "see details below",
      "hint": "Remove directional filler."
    }
  ],
  "extra_chrome_patterns": [],
  "extra_microcopy_patterns": []
}
```

For rare one-off exceptions inside templates or code, use an inline directive with a **mandatory non-empty reason** (reasonless directives are ignored):
- JSX: `{/* ui-copy-restraint-ignore: legal disclosure required by partner contract */}`
- JS/TS: `// ui-copy-restraint-ignore: regulatory unit specification`
- HTML/Vue: `<!-- ui-copy-restraint-ignore: accessibility screen-reader prompt -->`
