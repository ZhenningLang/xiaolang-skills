# Figures of the ux-walkthrough README

The pictures in [skills/ux-walkthrough/README.md](../../../skills/ux-walkthrough/README.md) and its Chinese page. Each figure has an English and a Chinese file.

| Figure | What it shows | Definition in `src/` |
|:---|:---|:---|
| `method` | Five-stage black-box walkthrough loop: blind script, main-body link, action-to-hand handoff, self-rescue, independent audit and subtraction gate | `method.<lang>.d2`, written by hand |
| `gates` | Five cross-host gates that stop the model from peeking, mutating state, softening self-reports, or patching bad UI with tooltips | `gates.<lang>.d2`, written by hand |
| `preferences` | Which report the cross-company judge preferred, per task and label order | `preferences.<lang>.vl.json` |
| `criteria` | Mean score per criterion (0 to 2) across all 12 blind judgments | `criteria.<lang>.vl.json` |

## Where the numbers come from

`build_specs.py` reads the latest `evals/ux-walkthrough/results/*-six-tasks.json` and writes the chart definitions (`*.vl.json`, Vega-Lite). No number of a chart is typed by hand. The two D2 diagrams hold no measured numbers.

## To change a figure

1. Charts: run the evaluation again or change `build_specs.py`, then run `python3 docs/figures/ux-walkthrough/build_specs.py`. Diagrams: edit the `.d2` file under `src/`.
2. Render the definition to the PNG of the same name in this folder. The charts are plain Vega-Lite; the diagrams are D2.
3. The PNG files here were rendered with a neutral style layer not shipped in this repository. Another renderer gives the same content with a different look.
