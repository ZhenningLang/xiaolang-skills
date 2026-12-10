# Evaluation of the ux-walkthrough skill

Does `ux-walkthrough` produce better, cleaner, less over-pruned UX audits than plain asking on live web interfaces?

The benchmark mixes two kinds of tasks (**6 tasks total**):
- **4 self-contained interactive dynamic SPAs** under `apps/` (served over local HTTP, featuring real state transitions, body-mounted Portal modals/popovers, async delays, empty states, and **explicit healthy negative controls** that must not be over-pruned);
- **2 real public multi-page web apps** (`gcp-calculator` and `grafana-play`) not authored for this benchmark.

Every pair of reports (`skill` vs `plain`, produced by the same model with the same browser tool and viewport) is judged blind in **both label orders** (`A/B` and `B/A`, 12 judgments total) by a model from another company with global instructions and tools disabled.

## What is here

| Path | What it is |
|:---|:---|
| `apps/` | 4 self-contained interactive HTML/JS SPA testbeds with planted traps and healthy negative controls |
| `tasks.json` | All 6 tasks (4 local SPAs + 2 real web apps), roles, goals, locked rules, planted traps, and healthy controls |
| `rubric.md` | Six criteria (`C1`–`C6`, scored 0–2 each, total 12) balancing defect coverage against restraint/zero over-pruning, subtraction-first fix hygiene, viewport trade-offs, and black-box honesty |
| `run.py` | `serve-apps`, `record-answer`, `judge` (dual-order blind), and `summarize` |
| `results/` | Committed measurement JSON files holding every task, answer, judge reply, and summary count |
| `tests/` | Offline unit tests using a fake judge command (no model calls) |

## Steps

```bash
# 1. Serve the 4 local dynamic SPAs while running browser arms
python3 evals/ux-walkthrough/run.py serve-apps --port 18765

# 2. Record each completed arm's report markdown (skill and plain)
RUN=/tmp/ux-walkthrough-eval
python3 evals/ux-walkthrough/run.py record-answer --run-dir "$RUN" --task release-console --arm skill --model "<model>" --file /path/to/report.md

# 3. Judge every pair in both orders using a model from another company
python3 evals/ux-walkthrough/run.py judge --run-dir "$RUN" \
  --judge-cmd 'claude -p --setting-sources "" --strict-mcp-config --disable-slash-commands --tools "" --output-format text --no-session-persistence' \
  --judge-label "Claude (clean CLI)"

# 4. Write the committed result file
python3 evals/ux-walkthrough/run.py summarize --run-dir "$RUN" \
  --label "Six hybrid tasks (4 SPAs + 2 real web apps)" \
  --out evals/ux-walkthrough/results/<date>-six-tasks.json
```

## Tests

```bash
python3 -m unittest discover -s evals/ux-walkthrough/tests -v
```
