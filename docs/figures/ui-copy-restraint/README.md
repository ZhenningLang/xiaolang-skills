# Figures of the ui-copy-restraint README

The pictures in [skills/ui-copy-restraint/README.md](../../../skills/ui-copy-restraint/README.md) and its Chinese page. Each figure has an English and a Chinese file.

| Figure | What it shows | Definition in `src/` |
|:---|:---|:---|
| `method` | Dual-mode five-stage workflow (Strip Existing UI vs. Install Guardrails), extendable rules/patterns data layer, deterministic 5-bucket scanner & outside-repo ledger (`ui_copy_restraint.py`), 3-layer structural remediation, permanent `AGENTS.md` + CI lock-in, and Before/After visual verification | `method.<lang>.d2`, written by hand |

## To change a figure

1. Edit `src/method.en.d2` and `src/method.zh.d2`.
2. Render each definition to the PNG of the same name in this folder using D2 (`d2` CLI or a neutral D2 style wrapper).
3. The PNG files here were rendered with a neutral style layer not shipped in this repository. Another renderer gives the same content with a different look.
