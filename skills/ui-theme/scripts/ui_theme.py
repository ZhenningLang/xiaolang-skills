#!/usr/bin/env python3
"""Deterministic frontend scaffold, visual-surface scanner, and ledger for ui-theme.

Standard library only (Python 3.9+). Supports two workflows:
  1. `scaffold` — initialize a clean themed starter (vite-react or single-page html)
  2. `scan` / `init` / `mark` / `status` / `check` — audit visual surfaces across
     frontend source files and enforce a zero-skip completion gate:
       - charts (BarChart, LineChart, AreaChart, PieChart, ECharts, etc.)
       - pie/donut missing stroke (default white Recharts pie outline)
       - custom inline progress bars (width percentage styles)
       - alarm / destructive / warning badges and alert surfaces
       - dark-mode-invisible strokes (#0f172a, #1e293b, #111827, #000000, #000)
       - hardcoded light-mode utility leaks (bg-white, bg-slate-50, text-gray-900)
       - shape / pill conflicts (rounded-full, rounded-2xl, rounded-xl)
       - layout bloat traps (<Card className="flex ..." without flex-row/flex-col)
       - persisted theme / language localStorage traps
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fnmatch
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

SOURCE_EXTS = {".tsx", ".jsx", ".ts", ".js", ".css", ".scss", ".html"}
IGNORED_DIRS = {"node_modules", "dist", "build", ".next", ".nuxt", "coverage", "__tests__", ".git"}
TEST_FILE_RE = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$", re.IGNORECASE)
VALID_STATUSES = {"pending", "done", "exempt"}

CHART_RE = re.compile(
    r"\b(BarChart|LineChart|AreaChart|ComposedChart|PieChart|RadarChart|ScatterChart|"
    r"ResponsiveContainer|ReactECharts|echarts\.init)\b"
)
PIE_TAG_RE = re.compile(r"<Pie\b[^>]*?>", re.DOTALL)
STROKE_ATTR_RE = re.compile(r"\bstroke\s*=")
INLINE_PROGRESS_RE = re.compile(
    r"style=\{\{[^}]*\bwidth\s*:\s*`[^`]*%`|style=\{\{[^}]*\bwidth\s*:\s*[^}]*%"
)
ALARM_BADGE_RE = re.compile(
    r'variant=["\']destructive["\']|\b(bg-red-50|bg-red-100|border-red-200|bg-amber-50|bg-yellow-50)\b'
)
DARK_INVISIBLE_STROKE_RE = re.compile(
    r"""\bstroke\s*(?:=\s*["']|:\s*["']?)(#0f172a|#1e293b|#111827|#000000|#000)(?![0-9a-fA-F])""",
    re.IGNORECASE,
)
LIGHT_LEAK_RE = re.compile(
    r"\b(bg-white|bg-slate-50|bg-gray-50|bg-zinc-50|text-slate-900|text-gray-900|text-zinc-900)\b"
)
SHAPE_CONFLICT_RE = re.compile(r"\b(rounded-full|rounded-2xl|rounded-xl)\b")
CSS_SHAPE_CONFLICT_RE = re.compile(
    r"border-radius\s*:\s*(?:999\d*px|50%|1[6-9]px|[2-9]\d+px|var\(--[a-z0-9_-]*pill[a-z0-9_-]*\))",
    re.IGNORECASE,
)
CARD_TAG_RE = re.compile(r"<Card\b(?P<body>(?:[^>{}]|\{[^{}]*\})*?)>", re.DOTALL)
CLASSNAME_STRING_RE = re.compile(r"""className\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CLASSNAME_EXPR_RE = re.compile(r"className\s*=\s*\{([^{}]*)\}", re.DOTALL)
QUOTED_LITERAL_RE = re.compile(r"""(?:"([^"]*)"|'([^']*)'|`([^`]*)`)""")
FLEX_DIR_TOKEN_RE = re.compile(r"^(?:[a-z0-9-]+:)*flex-(?:row|col)(?:-reverse)?$")
STORAGE_TRAP_RE = re.compile(
    r"localStorage\.getItem\([^)]*(theme|lang|locale|mode)[^)]*\)",
    re.IGNORECASE,
)
BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
LINE_COMMENT_RE = re.compile(r"(^|[^\S\r\n])//[^\r\n]*", re.MULTILINE)

BASE_TRACKED_BUCKETS = ("charts", "progress_bars", "alarms_and_badges")
DARK_ONLY_TRACKED_BUCKETS = ("dark_invisible_strokes",)


def _tracked_buckets(polarity: str) -> tuple[str, ...]:
    if polarity in ("light", "dual"):
        return BASE_TRACKED_BUCKETS
    return (*BASE_TRACKED_BUCKETS, *DARK_ONLY_TRACKED_BUCKETS)


def _strip_comments_preserve_lines(text: str) -> str:
    def _blank(match: re.Match[str]) -> str:
        s = match.group(0)
        return re.sub(r"[^\n]", " ", s)

    no_block = BLOCK_COMMENT_RE.sub(_blank, text)
    return LINE_COMMENT_RE.sub(lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), no_block)


def _line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _extract_card_class_tokens(tag_body: str) -> set[str]:
    tokens: set[str] = set()
    m_str = CLASSNAME_STRING_RE.search(tag_body)
    if m_str:
        val = m_str.group(1) if m_str.group(1) is not None else m_str.group(2)
        tokens.update(val.split())
        return tokens
    m_expr = CLASSNAME_EXPR_RE.search(tag_body)
    if m_expr:
        expr = m_expr.group(1)
        for qm in QUOTED_LITERAL_RE.finditer(expr):
            part = next((g for g in qm.groups() if g is not None), "")
            tokens.update(part.split())
    return tokens


def _normalize_rel_path(raw: str) -> str:
    rel = raw.replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel.lstrip("/")


def _format_sample(items: list[str], limit: int = 10) -> str:
    shown = ", ".join(items[:limit])
    extra = len(items) - limit
    suffix = f" (+{extra} more)" if extra > 0 else ""
    return f"{len(items)} item(s): {shown}{suffix}"


def _is_inside_git_repo(path: Path) -> bool:
    cur = path.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists():
            return True
    return False


def _matches_any(rel_posix: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(Path(rel_posix).name, pat):
            return True
    return False


def scan_source(src_dir: Path, excludes: list[str] | None = None) -> dict[str, Any]:
    excludes = excludes or []
    src_root = src_dir.resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"source directory not found: {src_root}")

    buckets: dict[str, list[dict[str, Any]]] = {
        "charts": [],
        "pie_missing_stroke": [],
        "progress_bars": [],
        "alarms_and_badges": [],
        "dark_invisible_strokes": [],
        "light_mode_leaks": [],
        "shape_conflicts": [],
        "layout_bloat_hints": [],
        "storage_and_i18n_traps": [],
    }
    unreadable_files: list[dict[str, str]] = []
    scanned_files = 0

    for path in sorted(src_root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.relative_to(src_root).parts):
            continue
        if path.suffix.lower() not in SOURCE_EXTS:
            continue
        if TEST_FILE_RE.search(path.name):
            continue
        rel = path.relative_to(src_root).as_posix()
        if _matches_any(rel, excludes):
            continue

        try:
            raw_text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            unreadable_files.append({"file": rel, "error": str(exc)})
            print(f"warning: unreadable source file {rel}: {exc}", file=sys.stderr)
            continue

        scanned_files += 1
        clean_text = _strip_comments_preserve_lines(raw_text)
        raw_lines = raw_text.splitlines()
        clean_lines = clean_text.splitlines()
        is_css = path.suffix.lower() in {".css", ".scss"}

        for idx, line in enumerate(clean_lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            raw_snippet = (raw_lines[idx - 1].strip() if idx - 1 < len(raw_lines) else stripped)[:140]

            if is_css:
                if DARK_INVISIBLE_STROKE_RE.search(line):
                    buckets["dark_invisible_strokes"].append({"file": rel, "line": idx, "snippet": raw_snippet})
                if LIGHT_LEAK_RE.search(line):
                    buckets["light_mode_leaks"].append({"file": rel, "line": idx, "snippet": raw_snippet})
                if CSS_SHAPE_CONFLICT_RE.search(line):
                    buckets["shape_conflicts"].append({"file": rel, "line": idx, "snippet": raw_snippet})
                continue

            if CHART_RE.search(line):
                buckets["charts"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if INLINE_PROGRESS_RE.search(line):
                buckets["progress_bars"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if ALARM_BADGE_RE.search(line):
                buckets["alarms_and_badges"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if DARK_INVISIBLE_STROKE_RE.search(line):
                buckets["dark_invisible_strokes"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if LIGHT_LEAK_RE.search(line):
                buckets["light_mode_leaks"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if SHAPE_CONFLICT_RE.search(line) or CSS_SHAPE_CONFLICT_RE.search(line):
                buckets["shape_conflicts"].append({"file": rel, "line": idx, "snippet": raw_snippet})
            if STORAGE_TRAP_RE.search(line):
                buckets["storage_and_i18n_traps"].append({"file": rel, "line": idx, "snippet": raw_snippet})

        if not is_css:
            for m_pie in PIE_TAG_RE.finditer(clean_text):
                if not STROKE_ATTR_RE.search(m_pie.group(0)):
                    line_no = _line_number_at(clean_text, m_pie.start())
                    snippet = raw_lines[line_no - 1].strip()[:140] if line_no - 1 < len(raw_lines) else m_pie.group(0)[:140]
                    buckets["pie_missing_stroke"].append({"file": rel, "line": line_no, "snippet": snippet})

            for m_card in CARD_TAG_RE.finditer(clean_text):
                cls_tokens = _extract_card_class_tokens(m_card.group("body"))
                if "flex" in cls_tokens and not any(FLEX_DIR_TOKEN_RE.match(t) for t in cls_tokens):
                    line_no = _line_number_at(clean_text, m_card.start())
                    snippet = raw_lines[line_no - 1].strip()[:140] if line_no - 1 < len(raw_lines) else m_card.group(0)[:140]
                    buckets["layout_bloat_hints"].append({"file": rel, "line": line_no, "snippet": snippet})

    unique_files_by_bucket = {
        k: sorted({item["file"] for item in v}) for k, v in buckets.items()
    }
    return {
        "src": str(src_root),
        "scanned_files": scanned_files,
        "unreadable_files": unreadable_files,
        "counts": {k: len(v) for k, v in buckets.items()},
        "unique_file_counts": {k: len(v) for k, v in unique_files_by_bucket.items()},
        "files_by_bucket": unique_files_by_bucket,
        "findings": buckets,
    }


def _ledger_path(run_dir: Path) -> Path:
    return run_dir / "ledger.json"


def _load_ledger(run_dir: Path) -> dict[str, Any]:
    lp = _ledger_path(run_dir)
    if not lp.is_file():
        raise FileNotFoundError(f"ledger not found: {lp} (run `init` first)")
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"corrupt ledger JSON at {lp}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError(f"invalid ledger structure at {lp}: expected JSON object with 'files' map")
    return data


def _save_ledger(run_dir: Path, data: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    lp = _ledger_path(run_dir)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=str(run_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, lp)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def cmd_scan(args: argparse.Namespace) -> int:
    report = scan_source(Path(args.src), excludes=args.exclude or [])
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"Scanned {report['scanned_files']} source files under {report['src']}")
    if report["unreadable_files"]:
        print(f"  unreadable_files         {len(report['unreadable_files']):>4} file(s)")
    for bucket, count in report["counts"].items():
        ufiles = report["unique_file_counts"][bucket]
        print(f"  {bucket:<24} {count:>4} hits across {ufiles:>3} files")
    for bucket in (
        "charts",
        "pie_missing_stroke",
        "progress_bars",
        "alarms_and_badges",
        "dark_invisible_strokes",
        "light_mode_leaks",
        "shape_conflicts",
        "layout_bloat_hints",
        "storage_and_i18n_traps",
    ):
        files = report["files_by_bucket"][bucket]
        if files:
            print(f"\n[{bucket}] ({len(files)} files)")
            for f in files:
                print(f"  - {f}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    if not args.allow_in_repo and _is_inside_git_repo(run_dir):
        print(
            f"error: run-dir {run_dir} is inside a git repository; pick a path outside the repo "
            "(for example /tmp/ui-theme-<slug>) or pass --allow-in-repo",
            file=sys.stderr,
        )
        return 2

    if _ledger_path(run_dir).exists() and not args.force:
        print(
            f"error: ledger already exists at {_ledger_path(run_dir)}; "
            "pass --force to overwrite existing progress",
            file=sys.stderr,
        )
        return 2

    excludes = args.exclude or []
    report = scan_source(Path(args.src), excludes=excludes)
    tracked_buckets = _tracked_buckets(args.polarity)

    tracked: dict[str, dict[str, Any]] = {}
    for bucket in tracked_buckets:
        for rel in report["files_by_bucket"][bucket]:
            entry = tracked.setdefault(
                rel,
                {"status": "pending", "buckets": [], "note": ""},
            )
            if bucket not in entry["buckets"]:
                entry["buckets"].append(bucket)

    ledger = {
        "schema_version": 2,
        "mode": args.mode,
        "polarity": args.polarity,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "reference": args.reference,
        "src": report["src"],
        "excludes": excludes,
        "scanned_files": report["scanned_files"],
        "unreadable_files": report["unreadable_files"],
        "baseline_counts": report["counts"],
        "baseline_unique_file_counts": report["unique_file_counts"],
        "files": dict(sorted(tracked.items())),
    }
    _save_ledger(run_dir, ledger)
    print(
        f"Initialized ui-theme ledger at {_ledger_path(run_dir)} "
        f"(mode={args.mode}; polarity={args.polarity}; scanned={report['scanned_files']} files; "
        f"{len(tracked)} tracked surface files; reference={args.reference})"
    )
    return 0


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-")
    return slug or "themed-app"


def _sanitize_css_comment(text: str) -> str:
    return text.replace("*/", "* /").replace("\r", " ").replace("\n", " ")


def _design_md_template(name: str, reference: str) -> str:
    return (
        f"# DESIGN.md — {name}\n\n"
        f"- **Primary Reference**: {reference}\n"
        "- **Target Mode / Variant**: <fill after Stage 2 inspection>\n"
        "- **Surface Polarity**: <dark | light | dual>\n"
        "- **Explicit Non-Goals**: <motifs the reference avoids>\n"
        "- **Visual Delta (Must-Demolish Old Motifs)**: <old CTA hues, pill radii, card stacking to remove>\n\n"
        "## 1. Surface, Elevation & Framing\n\n"
        "<!-- Canvas, card, nested-card, hairline/border tokens -->\n\n"
        "## 2. Atmosphere & Post-Processing\n\n"
        "<!-- Grain, vignette, bloom, glass refraction, or stark paper treatment -->\n\n"
        "## 3. Typography & Casing\n\n"
        "<!-- Display, body, tabular-numeric mono families, casing rules -->\n\n"
        "## 4. Chart Grammar\n\n"
        "<!-- Line vs. area, gridlines, axis ticks, compact number formatting, donut styling -->\n\n"
        "## 5. Telemetry Meters & Inline Progress\n\n"
        "<!-- Segmented LED gauges, stepped tracks, semantic threshold tokens -->\n\n"
        "## 6. Alarms, Status & Motion Cadence\n\n"
        "<!-- Critical flash vs. steady warning tiers, cadence, prefers-reduced-motion fallback -->\n"
    )


def _theme_css_stub(reference: str) -> str:
    safe_ref = _sanitize_css_comment(reference)
    return (
        f"/* Theme tokens extracted from {safe_ref} (populate in Stage 4 Layer 1) */\n"
        ":root {\n"
        "  --surface-canvas: #0b0d10;\n"
        "  --surface-card: #14171d;\n"
        "  --border-hairline: rgba(255, 255, 255, 0.12);\n"
        "  --text-primary: #f4f5f7;\n"
        "  --text-muted: #98a2b3;\n"
        "  --accent-primary: #e5b869;\n"
        "  --status-nominal: #34d399;\n"
        "  --status-warn: #f59e0b;\n"
        "  --status-critical: #ef4444;\n"
        "  --radius-control: 2px;\n"
        "}\n\n"
        "body {\n"
        "  margin: 0;\n"
        "  background: var(--surface-canvas);\n"
        "  color: var(--text-primary);\n"
        "  font-family: system-ui, -apple-system, sans-serif;\n"
        "}\n\n"
        "@media (prefers-reduced-motion: reduce) {\n"
        "  *, *::before, *::after {\n"
        "    animation-duration: 0.01ms !important;\n"
        "    animation-iteration-count: 1 !important;\n"
        "    transition-duration: 0.01ms !important;\n"
        "  }\n"
        "}\n"
    )


def cmd_scaffold(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    if out_dir.exists() and not out_dir.is_dir():
        print(f"error: output path {out_dir} exists and is not a directory", file=sys.stderr)
        return 2

    existing_entries = [p.name for p in out_dir.iterdir()] if out_dir.exists() else []
    non_design_entries = [name for name in existing_entries if name != "DESIGN.md"]
    if non_design_entries and not args.force:
        print(
            f"error: output directory {out_dir} is not empty; choose a fresh directory or pass --force",
            file=sys.stderr,
        )
        return 2

    slug = _slugify(args.name)
    safe_html_name = html.escape(args.name, quote=True)
    safe_html_ref = html.escape(args.reference, quote=True)
    jsx_name_lit = json.dumps(args.name, ensure_ascii=False)
    jsx_ref_lit = json.dumps(args.reference, ensure_ascii=False)

    out_dir.mkdir(parents=True, exist_ok=True)
    files_to_write: dict[str, str] = {}
    preserved_design = (out_dir / "DESIGN.md").is_file() and not args.overwrite_design
    if not preserved_design:
        files_to_write["DESIGN.md"] = _design_md_template(args.name, args.reference)

    if args.stack == "html":
        files_to_write["styles/theme.css"] = _theme_css_stub(args.reference)
        files_to_write["index.html"] = (
            "<!doctype html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="UTF-8" />\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
            f"  <title>{safe_html_name}</title>\n"
            '  <link rel="stylesheet" href="./styles/theme.css" />\n'
            "</head>\n"
            "<body>\n"
            '  <main id="app" data-theme-scaffold="true">\n'
            f"    <h1>{safe_html_name}</h1>\n"
            f"    <p>Reference DNA target: {safe_html_ref}</p>\n"
            "  </main>\n"
            "</body>\n"
            "</html>\n"
        )
    else:
        package_json = {
            "name": slug,
            "private": True,
            "version": "0.1.0",
            "type": "module",
            "scripts": {
                "dev": "vite",
                "build": "tsc -b && vite build",
                "preview": "vite preview",
            },
            "dependencies": {
                "react": "^19.0.0",
                "react-dom": "^19.0.0",
            },
            "devDependencies": {
                "@tailwindcss/vite": "^4.1.0",
                "@types/react": "^19.0.0",
                "@types/react-dom": "^19.0.0",
                "@vitejs/plugin-react": "^4.4.0",
                "tailwindcss": "^4.1.0",
                "typescript": "^5.8.0",
                "vite": "^6.2.0",
            },
        }
        tsconfig_json = {
            "files": [],
            "references": [{"path": "./tsconfig.app.json"}],
        }
        tsconfig_app_json = {
            "compilerOptions": {
                "tsBuildInfoFile": "./node_modules/.tmp/tsconfig.app.tsbuildinfo",
                "target": "ES2022",
                "useDefineForClassFields": True,
                "lib": ["ES2022", "DOM", "DOM.Iterable"],
                "module": "ESNext",
                "types": ["vite/client"],
                "skipLibCheck": True,
                "moduleResolution": "bundler",
                "allowImportingTsExtensions": True,
                "isolatedModules": True,
                "moduleDetection": "force",
                "noEmit": True,
                "jsx": "react-jsx",
                "strict": True,
                "noUnusedLocals": True,
                "noUnusedParameters": True,
                "noFallthroughCasesInSwitch": True,
            },
            "include": ["src"],
        }
        files_to_write["package.json"] = json.dumps(package_json, indent=2) + "\n"
        files_to_write["tsconfig.json"] = json.dumps(tsconfig_json, indent=2) + "\n"
        files_to_write["tsconfig.app.json"] = json.dumps(tsconfig_app_json, indent=2) + "\n"
        files_to_write["vite.config.ts"] = (
            "import { defineConfig } from 'vite'\n"
            "import react from '@vitejs/plugin-react'\n"
            "import tailwindcss from '@tailwindcss/vite'\n\n"
            "export default defineConfig({\n"
            "  plugins: [react(), tailwindcss()],\n"
            "})\n"
        )
        files_to_write["index.html"] = (
            "<!doctype html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="UTF-8" />\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
            f"  <title>{safe_html_name}</title>\n"
            "</head>\n"
            "<body>\n"
            '  <div id="root"></div>\n'
            '  <script type="module" src="/src/main.tsx"></script>\n'
            "</body>\n"
            "</html>\n"
        )
        files_to_write["src/styles/theme.css"] = '@import "tailwindcss";\n\n' + _theme_css_stub(args.reference)
        files_to_write["src/components/theme/index.ts"] = (
            "// Export Layer-2 shared theme primitives (surfaces, charts, telemetry meters, radial donuts, alarms) here.\n"
            "export {}\n"
        )
        files_to_write["src/pages/ShowcasePage.tsx"] = (
            f"const APP_TITLE = {jsx_name_lit}\n"
            f"const REFERENCE_TARGET = {jsx_ref_lit}\n\n"
            "export function ShowcasePage() {\n"
            "  return (\n"
            '    <main className="min-h-screen p-6">\n'
            '      <h1 className="text-xl font-semibold">{APP_TITLE}</h1>\n'
            '      <p className="mt-2 text-sm opacity-75">Reference DNA target: {REFERENCE_TARGET}</p>\n'
            "    </main>\n"
            "  )\n"
            "}\n"
        )
        files_to_write["src/App.tsx"] = (
            "import { ShowcasePage } from './pages/ShowcasePage'\n\n"
            "export function App() {\n"
            "  return <ShowcasePage />\n"
            "}\n"
        )
        files_to_write["src/main.tsx"] = (
            "import { StrictMode } from 'react'\n"
            "import { createRoot } from 'react-dom/client'\n"
            "import './styles/theme.css'\n"
            "import { App } from './App'\n\n"
            "createRoot(document.getElementById('root')!).render(\n"
            "  <StrictMode>\n"
            "    <App />\n"
            "  </StrictMode>,\n"
            ")\n"
        )

    for rel, content in files_to_write.items():
        target = out_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    note = "; preserved existing DESIGN.md" if preserved_design else ""
    print(
        f"Scaffolded {args.stack} starter at {out_dir} "
        f"({len(files_to_write)} files written{note}; reference={args.reference})"
    )
    return 0


def cmd_mark(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    ledger = _load_ledger(run_dir)
    rel = _normalize_rel_path(args.file)
    if args.status == "exempt" and not (args.note or "").strip():
        print("error: --note is required when marking a file as exempt", file=sys.stderr)
        return 2

    if rel not in ledger["files"]:
        if not args.add:
            print(
                f"error: file {rel!r} is not in the ledger (pass --add to register an extra file)",
                file=sys.stderr,
            )
            return 2
        ledger["files"][rel] = {"status": args.status, "buckets": ["manual"], "note": args.note or ""}
    else:
        ledger["files"][rel]["status"] = args.status
        ledger["files"][rel]["note"] = args.note or ""

    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_ledger(run_dir, ledger)
    print(f"Marked {rel} -> {args.status}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    ledger = _load_ledger(run_dir)
    files: dict[str, dict[str, Any]] = ledger["files"]
    counts = {"pending": 0, "done": 0, "exempt": 0, "invalid": 0}
    pending_list: list[tuple[str, list[str]]] = []
    invalid_list: list[tuple[str, Any]] = []
    for rel, info in files.items():
        st = info.get("status") if isinstance(info, dict) else None
        if st not in VALID_STATUSES:
            counts["invalid"] += 1
            invalid_list.append((rel, st))
            continue
        counts[st] += 1
        if st == "pending":
            pending_list.append((rel, info.get("buckets", [])))

    print(
        f"Reference: {ledger.get('reference', '<unknown>')}\n"
        f"Mode: {ledger.get('mode', 'retrofit')} | Polarity: {ledger.get('polarity', 'dark')} | "
        f"Baseline scanned: {ledger.get('scanned_files', '?')} files\n"
        f"Tracked files: {len(files)} total | done={counts['done']} | exempt={counts['exempt']} | "
        f"pending={counts['pending']} | invalid={counts['invalid']}"
    )
    if pending_list:
        print("\nPending files:")
        for rel, bkts in pending_list:
            print(f"  - {rel}  [{', '.join(bkts)}]")
    if invalid_list:
        print("\nInvalid status entries:")
        for rel, bad_st in invalid_list:
            print(f"  - {rel}  [status={bad_st!r}]")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    ledger = _load_ledger(run_dir)
    files: dict[str, dict[str, Any]] = ledger["files"]
    polarity = args.polarity or ledger.get("polarity", "dark")
    tracked_buckets = _tracked_buckets(polarity)
    errors: list[str] = []

    pending: list[str] = []
    invalid_status: list[str] = []
    exempt_files: set[str] = set()
    for rel, info in files.items():
        st = info.get("status") if isinstance(info, dict) else None
        if st == "pending":
            pending.append(rel)
        elif st == "exempt":
            exempt_files.add(rel)
        elif st != "done":
            invalid_status.append(f"{rel} (status={st!r})")

    if pending:
        errors.append(f"tracked surface files still pending — {_format_sample(pending)}")
    if invalid_status:
        errors.append(f"ledger entries with missing/invalid status — {_format_sample(invalid_status)}")

    src_arg = args.src or ledger.get("src")
    if not src_arg:
        errors.append("no source directory configured (ledger missing 'src' and --src not provided)")
    else:
        excludes = list(dict.fromkeys([*(ledger.get("excludes") or []), *(args.exclude or [])]))
        current = scan_source(Path(src_arg), excludes=excludes)
        print(f"Re-scanned {current['scanned_files']} source files under {current['src']} (polarity={polarity})")

        if current["scanned_files"] == 0:
            errors.append(
                f"scanned 0 source files under {current['src']} (check --src path or --exclude globs)"
            )

        unreadable = [
            f"{item['file']} ({item['error']})"
            for item in current["unreadable_files"]
            if item["file"] not in exempt_files
        ]
        if unreadable:
            errors.append(f"unreadable source files skipped — {_format_sample(unreadable)}")

        # Gate A: No dark-on-dark invisible strokes left in non-exempt files (dark polarity only).
        # For dual themes, light mode legitimately uses dark ink strokes; report counts without false-blocking.
        if polarity == "dark":
            bad_strokes = [
                f"{item['file']}:{item['line']}"
                for item in current["findings"]["dark_invisible_strokes"]
                if item["file"] not in exempt_files
            ]
            if bad_strokes:
                errors.append(f"dark-invisible chart strokes remain — {_format_sample(bad_strokes)}")

        # Gate B: No Card flex-without-flex-row/col vertical bloat traps left in non-exempt files.
        bloat_traps = [
            f"{item['file']}:{item['line']}"
            for item in current["findings"]["layout_bloat_hints"]
            if item["file"] not in exempt_files
        ]
        if bloat_traps:
            errors.append(f"Card flex-without-flex-row traps remain — {_format_sample(bloat_traps)}")

        # Gate C: No untracked newly added files across ANY active tracked bucket.
        untracked_map: dict[str, list[str]] = {}
        for bucket in tracked_buckets:
            for rel in current["files_by_bucket"][bucket]:
                if rel not in files:
                    untracked_map.setdefault(rel, []).append(bucket)
        if untracked_map:
            untracked_desc = [
                f"{rel} [{', '.join(bkts)}]" for rel, bkts in sorted(untracked_map.items())
            ]
            errors.append(f"untracked surface files not in ledger — {_format_sample(untracked_desc)}")

        print("Before -> After hit counts:")
        baseline = ledger.get("baseline_counts", {})
        for bucket, after_cnt in current["counts"].items():
            before_cnt = baseline.get(bucket, 0)
            print(f"  {bucket:<24} {before_cnt:>4} -> {after_cnt:>4}")

    if errors:
        print("\nui-theme check FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("\nui-theme check PASSED (0 pending files, 0 blocking regressions)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ui_theme.py", description="UI theme scaffold, surface audit, and ledger tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan a frontend src directory and list visual surfaces")
    p_scan.add_argument("src", help="Path to frontend source directory")
    p_scan.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude (repeatable)")
    p_scan.add_argument("--json", action="store_true", help="Emit JSON output")
    p_scan.set_defaults(func=cmd_scan)

    p_scaffold = sub.add_parser("scaffold", help="Initialize a clean themed page or app starter scaffold")
    p_scaffold.add_argument("--out", required=True, help="Target output directory for the new scaffold")
    p_scaffold.add_argument("--name", required=True, help="Project or page display name")
    p_scaffold.add_argument("--reference", required=True, help="Reference showcase URL or catalog ID")
    p_scaffold.add_argument(
        "--stack",
        default="vite-react",
        choices=["vite-react", "html"],
        help="Starter stack template (default: vite-react)",
    )
    p_scaffold.add_argument("--force", action="store_true", help="Allow writing into a non-empty output directory")
    p_scaffold.add_argument(
        "--overwrite-design",
        action="store_true",
        help="Overwrite an existing DESIGN.md with the blank template (default preserves existing DESIGN.md)",
    )
    p_scaffold.set_defaults(func=cmd_scaffold)

    p_init = sub.add_parser("init", help="Create a surface ledger for a theme transplant or scaffold run")
    p_init.add_argument("--dir", required=True, help="Run directory (outside git repo by default)")
    p_init.add_argument("--src", required=True, help="Path to frontend source directory")
    p_init.add_argument("--reference", required=True, help="Reference showcase URL or catalog ID")
    p_init.add_argument("--mode", default="retrofit", choices=["retrofit", "scaffold"], help="Execution mode")
    p_init.add_argument(
        "--polarity",
        default="dark",
        choices=["dark", "light", "dual"],
        help="Target theme surface polarity (dark|light|dual; light/dual skip dark-on-dark stroke hard-block)",
    )
    p_init.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude (repeatable)")
    p_init.add_argument("--allow-in-repo", action="store_true", help="Allow run-dir inside a git repo")
    p_init.add_argument("--force", action="store_true", help="Overwrite an existing ledger.json in --dir")
    p_init.set_defaults(func=cmd_init)

    p_mark = sub.add_parser("mark", help="Mark a ledger file as done, exempt, or pending")
    p_mark.add_argument("--dir", required=True, help="Run directory")
    p_mark.add_argument("--file", required=True, help="Relative path inside src")
    p_mark.add_argument("--status", required=True, choices=["done", "exempt", "pending"])
    p_mark.add_argument("--note", default="", help="Short summary or exemption reason")
    p_mark.add_argument("--add", action="store_true", help="Register the file if not already in ledger")
    p_mark.set_defaults(func=cmd_mark)

    p_status = sub.add_parser("status", help="Show ledger progress summary")
    p_status.add_argument("--dir", required=True, help="Run directory")
    p_status.set_defaults(func=cmd_status)

    p_check = sub.add_parser("check", help="Run hard completion gate on the ledger and source tree")
    p_check.add_argument("--dir", required=True, help="Run directory")
    p_check.add_argument("--src", help="Override source directory to re-scan")
    p_check.add_argument("--polarity", choices=["dark", "light", "dual"], help="Override ledger theme polarity")
    p_check.add_argument("--exclude", action="append", default=[], help="Additional glob pattern to exclude")
    p_check.set_defaults(func=cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError, PermissionError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
