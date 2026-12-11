"""Unit tests for ui_theme.py scaffold, deterministic surface audit, and ledger gates."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "ui_theme.py"
SKILL_MD = SKILL_DIR / "SKILL.md"


class UiThemeScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-theme-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = self.tmp / "app" / "src"
        self.src.mkdir(parents=True)
        self.run_dir = self.tmp / "run"

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def write_src(self, rel: str, content: str) -> Path:
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p

    def test_skill_md_frontmatter_valid_and_within_spec_limit(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
        self.assertIsNotNone(m, "SKILL.md must begin with YAML frontmatter")
        fm_raw = m.group(1)

        try:
            import yaml  # type: ignore
        except ImportError:
            yaml = None

        if yaml is not None:
            parsed = yaml.safe_load(fm_raw)
            self.assertEqual(parsed["name"], "ui-theme")
            self.assertLessEqual(len(parsed["description"]), 1024)
            self.assertEqual(parsed["license"], "MIT")
            self.assertEqual(parsed["metadata"]["version"], "1.1")
        else:
            m_desc = re.search(r'^description:\s*"(.*)"$', fm_raw, re.MULTILINE)
            self.assertIsNotNone(m_desc, "description must be double-quoted YAML string")
            self.assertLessEqual(len(m_desc.group(1)), 1024)

    def test_scan_detects_all_buckets_multiline_jsx_css_and_negatives(self):
        # Positive hits including multiline Card, cn() className, JS object stroke, CSS @apply
        self.write_src(
            "pages/Trend.tsx",
            """
            import { LineChart, Line, Pie } from 'recharts'
            // comment ignored: <Line stroke="#000000" /> bg-white
            /* block comment ignored:
               <Card className="flex p-4">ignored</Card>
            */
            const chartCfg = { axisLine: { stroke: "#0f172a" } }
            export function Trend() {
              return (
                <div className="bg-white rounded-2xl">
                  <LineChart><Line stroke="#1e293b" /></LineChart>
                  <Pie
                    data={[]}
                    dataKey="v"
                  />
                  <div style={{ width: `${pct}%` }} className="rounded-full" />
                  <Badge variant="destructive">ALERT</Badge>
                  <Card
                    className={cn("flex items-center p-4", extra)}
                  >
                    Hi
                  </Card>
                </div>
              )
            }
            """,
        )
        # Negative controls: valid Pie with multiline stroke, valid flex directions, comment-only
        self.write_src(
            "pages/Clean.tsx",
            """
            export function Clean() {
              return (
                <>
                  <Pie
                    data={[]}
                    stroke="none"
                  />
                  <Card className="flex flex-col p-4">A</Card>
                  <Card className="flex flex-row-reverse p-4">B</Card>
                  <Card className="flex md:flex-row p-4">C</Card>
                  <Card className="flex lg:flex-col-reverse p-4">D</Card>
                </>
              )
            }
            """,
        )
        self.write_src(
            "styles/legacy.css",
            ".legacy { @apply bg-white; stroke: #000000; border-radius: 999px; }\n"
            ".pill { border-radius: var(--r-pill); }\n"
            ".sharp { border-radius: 6px; }\n",
        )
        self.write_src("store/theme.ts", "export const saved = localStorage.getItem('app-theme')\n")
        self.write_src("index.html", '<div class="bg-slate-50">hi</div>\n')
        # Ignored directories and test files
        self.write_src("pages/Trend.test.tsx", 'export const x = <LineChart><Line stroke="#0f172a" /></LineChart>\n')
        self.write_src("node_modules/pkg/Leak.tsx", 'export const y = <div className="bg-white" />\n')
        self.write_src("__tests__/Spec.tsx", 'export const z = <BarChart />\n')

        res = self.run_cli("scan", str(self.src), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["scanned_files"], 5)
        self.assertEqual(data["files_by_bucket"]["charts"], ["pages/Trend.tsx"])
        self.assertEqual(data["files_by_bucket"]["pie_missing_stroke"], ["pages/Trend.tsx"])
        self.assertEqual(data["files_by_bucket"]["progress_bars"], ["pages/Trend.tsx"])
        self.assertEqual(data["files_by_bucket"]["alarms_and_badges"], ["pages/Trend.tsx"])
        self.assertEqual(data["files_by_bucket"]["dark_invisible_strokes"], ["pages/Trend.tsx", "styles/legacy.css"])
        self.assertEqual(data["counts"]["dark_invisible_strokes"], 3)  # JS obj + JSX attr + CSS
        self.assertEqual(data["files_by_bucket"]["light_mode_leaks"], ["index.html", "pages/Trend.tsx", "styles/legacy.css"])
        self.assertEqual(data["files_by_bucket"]["shape_conflicts"], ["pages/Trend.tsx", "styles/legacy.css"])
        self.assertEqual(data["counts"]["shape_conflicts"], 4)  # 2 Tailwind classes + 999px + var(--r-pill) (6px ignored)
        self.assertEqual(data["files_by_bucket"]["layout_bloat_hints"], ["pages/Trend.tsx"])
        self.assertEqual(data["files_by_bucket"]["storage_and_i18n_traps"], ["store/theme.ts"])

        # Non-JSON text output + --exclude filter
        res_txt = self.run_cli("scan", str(self.src), "--exclude", "styles/*")
        self.assertEqual(res_txt.returncode, 0, res_txt.stderr)
        self.assertIn("Scanned 4 source files", res_txt.stdout)
        self.assertNotIn("styles/legacy.css", res_txt.stdout)

    def test_init_guards_git_repo_and_overwrite_and_tracks_all_buckets(self):
        repo_root = self.tmp / "fake-repo"
        (repo_root / ".git").mkdir(parents=True)
        bad_run_dir = repo_root / "run-state"
        self.write_src("pages/Meter.tsx", 'export const M = () => <div style={{ width: "42%" }} />\n')
        self.write_src("pages/Alert.tsx", 'export const A = () => <Badge variant="destructive">ERR</Badge>\n')
        self.write_src("pages/Plain.tsx", 'export const P = () => <div className="bg-white" />\n')

        res = self.run_cli(
            "init", "--dir", str(bad_run_dir), "--src", str(self.src), "--reference", "https://example.com"
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("inside a git repository", res.stderr)

        # --allow-in-repo succeeds
        res_ok = self.run_cli(
            "init", "--dir", str(bad_run_dir), "--src", str(self.src), "--reference", "https://example.com", "--allow-in-repo"
        )
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        ledger = json.loads((bad_run_dir / "ledger.json").read_text(encoding="utf-8"))
        self.assertEqual(ledger["scanned_files"], 3)
        self.assertEqual(sorted(ledger["files"].keys()), ["pages/Alert.tsx", "pages/Meter.tsx"])

        # Re-running init without --force refuses to clobber existing progress
        res_dup = self.run_cli(
            "init", "--dir", str(bad_run_dir), "--src", str(self.src), "--reference", "https://example.com", "--allow-in-repo"
        )
        self.assertEqual(res_dup.returncode, 2)
        self.assertIn("ledger already exists", res_dup.stderr)

        # With --force succeeds
        res_force = self.run_cli(
            "init",
            "--dir",
            str(bad_run_dir),
            "--src",
            str(self.src),
            "--reference",
            "https://example.com",
            "--allow-in-repo",
            "--force",
        )
        self.assertEqual(res_force.returncode, 0, res_force.stderr)

    def test_ledger_lifecycle_exempt_filters_dotdir_and_gate_c(self):
        trend = self.write_src(
            "pages/Trend.tsx",
            'export const Trend = () => <><LineChart><Line stroke="#0f172a" /></LineChart><Card className="flex p-4" /></>\n',
        )
        # Exempt file intentionally contains BOTH a dark stroke AND a Card flex trap to prove exempt filtering works
        self.write_src(
            "pages/Board.tsx",
            'export const Board = () => <><BarChart /><Line stroke="#000000" /><Card className="flex p-4" /></>\n',
        )
        # Dot-prefixed directory to test path normalization without stripping the leading dot
        dot_chart = self.write_src(
            ".storybook/Chart.tsx",
            "export const Story = () => <BarChart />\n",
        )

        res = self.run_cli(
            "init", "--dir", str(self.run_dir), "--src", str(self.src), "--reference", "https://www.astrouxds.com"
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        # status shows pending files
        st = self.run_cli("status", "--dir", str(self.run_dir))
        self.assertEqual(st.returncode, 0, st.stderr)
        self.assertIn("pending=3", st.stdout)
        self.assertIn(".storybook/Chart.tsx", st.stdout)

        # mark rejects whitespace-only exempt note
        res_blank = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "pages/Board.tsx", "--status", "exempt", "--note", "   "
        )
        self.assertEqual(res_blank.returncode, 2)

        # mark preserves leading dot on ./.storybook/Chart.tsx
        res_dot = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "./.storybook/Chart.tsx", "--status", "done", "--note", "updated"
        )
        self.assertEqual(res_dot.returncode, 0, res_dot.stderr)

        # exempt Board.tsx (which has dark stroke + Card flex trap)
        res_ex = self.run_cli(
            "mark",
            "--dir",
            str(self.run_dir),
            "--file",
            "pages/Board.tsx",
            "--status",
            "exempt",
            "--note",
            "Standalone subway map layout",
        )
        self.assertEqual(res_ex.returncode, 0, res_ex.stderr)

        # mark Trend done without fixing violations -> Gate A & Gate B fail ONLY on Trend (not Board)
        res_done = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "pages/Trend.tsx", "--status", "done", "--note", "updated"
        )
        self.assertEqual(res_done.returncode, 0, res_done.stderr)
        res_fail = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_fail.returncode, 1)
        self.assertIn("pages/Trend.tsx", res_fail.stderr)
        self.assertNotIn("pages/Board.tsx", res_fail.stderr)

        # Fix Trend -> check passes!
        trend.write_text(
            'export const Trend = () => <><AreaChart><Area stroke="#d5b465" /></AreaChart><Card className="flex flex-row p-4" /></>\n',
            encoding="utf-8",
        )
        res_pass = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_pass.returncode, 0, res_pass.stderr)

        # Add NEW untracked progress_bar and alarm files -> Gate C MUST catch both!
        self.write_src("pages/NewMeter.tsx", 'export const NM = () => <div style={{ width: "88%" }} />\n')
        self.write_src("pages/NewAlert.tsx", 'export const NA = () => <Badge variant="destructive">FAIL</Badge>\n')
        res_gate_c = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_gate_c.returncode, 1)
        self.assertIn("untracked surface files not in ledger", res_gate_c.stderr)
        self.assertIn("pages/NewMeter.tsx", res_gate_c.stderr)
        self.assertIn("pages/NewAlert.tsx", res_gate_c.stderr)

        # mark without --add rejects unregistered file
        res_no_add = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "pages/NewMeter.tsx", "--status", "done"
        )
        self.assertEqual(res_no_add.returncode, 2)

        # Register both with --add -> check passes again!
        for rel in ("pages/NewMeter.tsx", "pages/NewAlert.tsx"):
            r = self.run_cli(
                "mark", "--dir", str(self.run_dir), "--file", rel, "--status", "done", "--add", "--note", "themed"
            )
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(dot_chart.is_file())
        res_final = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_final.returncode, 0, res_final.stderr)

    def test_polarity_light_allows_dark_strokes(self):
        self.write_src(
            "pages/InkChart.tsx",
            'const cfg = { stroke: "#000000" }; export const C = () => <LineChart><Line stroke="#0f172a" /></LineChart>\n',
        )
        res_init = self.run_cli(
            "init",
            "--dir",
            str(self.run_dir),
            "--src",
            str(self.src),
            "--reference",
            "https://www.neobrutalism.dev",
            "--polarity",
            "light",
        )
        self.assertEqual(res_init.returncode, 0, res_init.stderr)
        res_mark = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "pages/InkChart.tsx", "--status", "done", "--note", "black ink"
        )
        self.assertEqual(res_mark.returncode, 0, res_mark.stderr)

        # Light polarity passes
        res_light = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_light.returncode, 0, res_light.stderr)

        # Dark polarity override catches both JSX and object strokes
        res_dark = self.run_cli("check", "--dir", str(self.run_dir), "--polarity", "dark")
        self.assertEqual(res_dark.returncode, 1)
        self.assertIn("dark-invisible chart strokes remain", res_dark.stderr)

        # Dual polarity supports dark + light themes without false-blocking light ink strokes
        dual_run = self.tmp / "dual-run"
        res_dual_init = self.run_cli(
            "init",
            "--dir",
            str(dual_run),
            "--src",
            str(self.src),
            "--reference",
            "https://vercel.com/geist",
            "--polarity",
            "dual",
        )
        self.assertEqual(res_dual_init.returncode, 0, res_dual_init.stderr)
        res_dual_mark = self.run_cli(
            "mark", "--dir", str(dual_run), "--file", "pages/InkChart.tsx", "--status", "done", "--note", "dual vars"
        )
        self.assertEqual(res_dual_mark.returncode, 0, res_dual_mark.stderr)
        res_dual_chk = self.run_cli("check", "--dir", str(dual_run))
        self.assertEqual(res_dual_chk.returncode, 0, res_dual_chk.stderr)
        self.assertIn("polarity=dual", res_dual_chk.stdout)

    def test_scaffold_escaping_design_preservation_and_all_files(self):
        vite_out = self.tmp / "new-console"
        vite_out.mkdir()
        # Pre-existing Stage 2 DESIGN.md must be allowed & preserved!
        design_content = "# DESIGN.md — Custom Stage 2 DNA\n## 1. Surface\nObsidian #09090b\n"
        (vite_out / "DESIGN.md").write_text(design_content, encoding="utf-8")

        weird_name = 'Ops <v2> {Beta} "Lab"'
        weird_ref = "https://littmd.vercel.app/?a=1&b=*/<script>"
        res = self.run_cli(
            "scaffold",
            "--out",
            str(vite_out),
            "--name",
            weird_name,
            "--reference",
            weird_ref,
            "--stack",
            "vite-react",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("preserved existing DESIGN.md", res.stdout)
        self.assertEqual((vite_out / "DESIGN.md").read_text(encoding="utf-8"), design_content)

        expected_files = [
            "DESIGN.md",
            "package.json",
            "tsconfig.json",
            "tsconfig.app.json",
            "vite.config.ts",
            "index.html",
            "src/styles/theme.css",
            "src/components/theme/index.ts",
            "src/pages/ShowcasePage.tsx",
            "src/App.tsx",
            "src/main.tsx",
        ]
        for rel in expected_files:
            self.assertTrue((vite_out / rel).is_file(), f"missing {rel}")

        # Verify valid JSON configs
        pkg = json.loads((vite_out / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["name"], "ops-v2-beta-lab")
        self.assertEqual(pkg["scripts"]["build"], "tsc -b && vite build")
        ts_app = json.loads((vite_out / "tsconfig.app.json").read_text(encoding="utf-8"))
        self.assertIn("vite/client", ts_app["compilerOptions"]["types"])

        # Verify escaping in HTML, TSX, and CSS comment
        html_text = (vite_out / "index.html").read_text(encoding="utf-8")
        self.assertIn("&lt;v2&gt;", html_text)
        self.assertNotIn("<v2>", html_text)

        tsx_text = (vite_out / "src/pages/ShowcasePage.tsx").read_text(encoding="utf-8")
        self.assertIn(f"const APP_TITLE = {json.dumps(weird_name)}", tsx_text)
        self.assertIn("{APP_TITLE}", tsx_text)

        css_text = (vite_out / "src/styles/theme.css").read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", css_text)
        self.assertNotIn("b=*/", css_text)

        # Non-empty guard refuses overwrite without --force, succeeds with --force
        res_refuse = self.run_cli("scaffold", "--out", str(vite_out), "--name", "X", "--reference", "https://x.test")
        self.assertEqual(res_refuse.returncode, 2)
        res_force = self.run_cli(
            "scaffold", "--out", str(vite_out), "--name", "X", "--reference", "https://x.test", "--force"
        )
        self.assertEqual(res_force.returncode, 0, res_force.stderr)
        # DESIGN.md still preserved unless --overwrite-design
        self.assertEqual((vite_out / "DESIGN.md").read_text(encoding="utf-8"), design_content)

        # Output path pointing to a regular file exits cleanly with code 2 (no traceback)
        reg_file = self.tmp / "not-a-dir"
        reg_file.write_text("hi", encoding="utf-8")
        res_file = self.run_cli("scaffold", "--out", str(reg_file), "--name", "X", "--reference", "https://x.test")
        self.assertEqual(res_file.returncode, 2)
        self.assertNotIn("Traceback", res_file.stderr)

        # Single-page HTML stack + non-ASCII fallback slug + fresh DESIGN.md 6-layer headings
        html_out = self.tmp / "static-page"
        res_html = self.run_cli(
            "scaffold", "--out", str(html_out), "--name", "控制台", "--reference", "https://thedirectors.agency/ui", "--stack", "html"
        )
        self.assertEqual(res_html.returncode, 0, res_html.stderr)
        dmd = (html_out / "DESIGN.md").read_text(encoding="utf-8")
        self.assertIn("## 6. Alarms, Status & Motion Cadence", dmd)
        self.assertIn("prefers-reduced-motion", (html_out / "styles/theme.css").read_text(encoding="utf-8"))

    def test_error_paths_empty_scan_corrupt_ledger_invalid_status_and_truncation(self):
        # 1. Missing --src returns exit 2 with no traceback
        res_missing = self.run_cli("scan", str(self.tmp / "does-not-exist"))
        self.assertEqual(res_missing.returncode, 2)
        self.assertNotIn("Traceback", res_missing.stderr)

        # 2. Corrupt ledger JSON returns exit 2 with file path context
        bad_run = self.tmp / "bad-run"
        bad_run.mkdir()
        (bad_run / "ledger.json").write_text("{broken json", encoding="utf-8")
        res_corrupt = self.run_cli("check", "--dir", str(bad_run))
        self.assertEqual(res_corrupt.returncode, 2)
        self.assertIn("ledger.json", res_corrupt.stderr)
        self.assertNotIn("Traceback", res_corrupt.stderr)

        # 3. 12 dark stroke hits verify total count & (+2 more) truncation hint
        lines = "\n".join([f'const l{i} = <Line stroke="#0f172a" />' for i in range(12)])
        self.write_src("pages/Many.tsx", lines + "\n")
        self.assertEqual(
            self.run_cli("init", "--dir", str(self.run_dir), "--src", str(self.src), "--reference", "https://x.test").returncode,
            0,
        )
        # Corrupt one entry's status to invalid value
        lp = self.run_dir / "ledger.json"
        data = json.loads(lp.read_text(encoding="utf-8"))
        data["files"]["pages/Many.tsx"]["status"] = "bogus_state"
        lp.write_text(json.dumps(data), encoding="utf-8")

        res_status = self.run_cli("status", "--dir", str(self.run_dir))
        self.assertEqual(res_status.returncode, 0, res_status.stderr)
        self.assertIn("invalid=1", res_status.stdout)

        res_chk = self.run_cli("check", "--dir", str(self.run_dir))
        self.assertEqual(res_chk.returncode, 1)
        self.assertIn("missing/invalid status", res_chk.stderr)
        self.assertIn("12 item(s)", res_chk.stderr)
        self.assertIn("(+2 more)", res_chk.stderr)

        # 4. check --src pointing to an empty directory fails instead of silent PASS
        empty_src = self.tmp / "empty-src"
        empty_src.mkdir()
        res_empty = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(empty_src))
        self.assertEqual(res_empty.returncode, 1)
        self.assertIn("scanned 0 source files", res_empty.stderr)

        # 5. Unreadable file triggers warning and fails check (skip when running as root)
        if os.geteuid() != 0:
            locked = self.write_src("pages/Locked.tsx", "export const L = () => <BarChart />\n")
            locked.chmod(0)
            self.addCleanup(lambda: locked.chmod(stat.S_IRUSR | stat.S_IWUSR))
            res_unreadable = self.run_cli("check", "--dir", str(self.run_dir))
            self.assertEqual(res_unreadable.returncode, 1)
            self.assertIn("unreadable source files skipped", res_unreadable.stderr)


if __name__ == "__main__":
    unittest.main()
