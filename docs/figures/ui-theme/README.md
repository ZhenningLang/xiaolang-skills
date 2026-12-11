# Figures of the ui-theme README

The pictures in [skills/ui-theme/README.md](../../../skills/ui-theme/README.md) and its Chinese page. Each figure has an English and a Chinese file.

| Figure | What it shows | Definition in `src/` |
|:---|:---|:---|
| `method` | Dual-mode five-stage workflow (Scaffold New vs. Retrofit Existing), data/logic separation (`showcase-catalog.md`), 6-layer DNA extraction into `DESIGN.md`, deterministic ledger gate (`ui_theme.py`), and side-by-side local mock verification | `method.<lang>.d2`, written by hand |

## To change a figure

1. Edit `src/method.en.d2` and `src/method.zh.d2`.
2. Render each definition to the PNG of the same name in this folder using D2 (`d2` CLI or a neutral D2 style wrapper).
3. The PNG files here were rendered with a neutral style layer not shipped in this repository. Another renderer gives the same content with a different look.
