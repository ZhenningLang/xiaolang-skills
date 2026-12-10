# Figures of the ux-walkthrough README

The pictures in [skills/ux-walkthrough/README.md](../../../skills/ux-walkthrough/README.md) and its Chinese page. Each figure has an English and a Chinese file.

| Figure | What it shows | Definition in `src/` |
|:---|:---|:---|
| `method` | Five-stage black-box walkthrough loop: blind script, main-body link, action-to-hand handoff, self-rescue, independent audit and subtraction gate | `method.<lang>.d2`, written by hand |
| `gates` | Five cross-host gates that stop the model from peeking, mutating state, softening self-reports, or patching bad UI with tooltips | `gates.<lang>.d2`, written by hand |

## Where the numbers come from

These two diagrams hold no measured numbers. Evaluation charts will be added here from `evals/ux-walkthrough/results/` once the benchmark suite ships.

## To change a figure

1. Edit the `.d2` file under `src/`.
2. Render the definition to the PNG of the same name in this folder. The diagrams are plain D2.
3. The PNG files here were rendered with a neutral style layer not shipped in this repository. The class names in the `.d2` files belong to that layer; another renderer gives the same content with a different look.
