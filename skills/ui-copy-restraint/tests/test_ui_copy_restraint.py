"""Unit tests for ui_copy_restraint.py deterministic UI copy scanner, linter, ledger, and snippet CLI."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "ui_copy_restraint.py"


class UiCopyRestraintSlice1Test(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-copy-restraint-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = self.tmp / "app" / "src"
        self.src.mkdir(parents=True)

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

    def test_scan_detects_bilingual_narration_chrome_budget_slots_and_microcopy(self):
        self.write_src(
            "components/LeaderboardCard.tsx",
            """
            export function LeaderboardCard() {
              return (
                <section className="card">
                  <span className="eyebrow pill">跨方向实时合成 · 柱状图一览</span>
                  <h2>模型综合榜</h2>
                  <p className="card-subtitle">当前核心为三平台评测，可切换常规、全集与性别</p>
                  <div role="tablist" className="slice-tabs">
                    <button>常规</button>
                    <button>全集</button>
                    <button>性别</button>
                  </div>
                  <div className="axis-header">
                    <span>参评系统</span>
                    <span>越高越好</span>
                  </div>
                  <p className="chart-note">
                    50% 检索（Recall@10 + Usable）+ 50% 分类（常规 600）· 其余指标上线后纳入；点击柱条看系统多维详情
                  </p>
                </section>
              )
            }
            """,
        )
        self.write_src(
            "components/EnglishMetrics.html",
            """
            <div class="metric-card">
              <div class="kicker badge">Real-time synthesis · Bar chart overview</div>
              <h3>Accuracy</h3>
              <p class="subtitle">Switch between Weekly, Monthly, and Quarterly views</p>
              <div class="tab-bar">
                <button>Weekly</button>
                <button>Monthly</button>
                <button>Quarterly</button>
              </div>
              <div class="meta">
                <span>Participating systems</span>
                <span>Higher is better</span>
              </div>
              <p class="footnote">
                Weighted composite of 50% retrieval accuracy and 50% calibration score across 600 samples; click any bar to view full breakdown.
              </p>
              <button>Click here to go back.</button>
            </div>
            """,
        )
        self.write_src(
            "i18n/core.json",
            json.dumps(
                {
                    "_meta": {"locale": "zh-CN", "description": "Internal metadata ignored by scanner"},
                    "strings": {
                        "card.subtitle": "合成双指标对比，也可直接切换单榜主指标对比",
                        "card.direction": "越高越好",
                        "card.footnote": "覆盖 8 家已测系统：全量系统按排位展示，子样本与单方向缺失项标注参考不入主排位，垂直工具不纳入统计口径",
                        "empty.state": "这个基准不存在。",
                        "btn.back": "回到总览页。",
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

        res = self.run_cli("scan", str(self.src), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)

        self.assertGreaterEqual(report["counts"]["ui_narration"], 4)
        self.assertGreaterEqual(report["counts"]["redundant_chrome"], 4)
        self.assertGreaterEqual(report["counts"]["over_budget_ui_copy"], 3)
        self.assertGreaterEqual(report["counts"]["copy_slot_bloat"], 4)
        self.assertGreaterEqual(report["counts"]["microcopy_friction"], 2)

        narration_files = set(report["files_by_bucket"]["ui_narration"])
        self.assertEqual(
            narration_files,
            {"components/LeaderboardCard.tsx", "components/EnglishMetrics.html", "i18n/core.json"},
        )
        i18n_keys = {
            f.get("key")
            for b in ("ui_narration", "redundant_chrome", "over_budget_ui_copy", "microcopy_friction")
            for f in report["findings"][b]
            if f["file"] == "i18n/core.json"
        }
        self.assertIn("card.subtitle", i18n_keys)
        self.assertIn("card.direction", i18n_keys)
        self.assertIn("card.footnote", i18n_keys)
        self.assertIn("empty.state", i18n_keys)

    def test_scan_and_lint_pass_healthy_negative_controls_and_editorial_exclusions(self):
        self.write_src(
            "components/CleanCard.tsx",
            """
            // Commented out bad copy should be ignored: 点击柱条看详情 越高越好 Higher is better
            /* Multi-line comment:
               <p className="card-subtitle">Switch between tabs</p>
            */
            export function CleanCard() {
              return (
                <section className="card">
                  <header>
                    <h2>Latency p95</h2>
                    <Popover>
                      <p className="methodology-note">
                        Weighted composite of 50% retrieval accuracy and 50% calibration score across 600 samples, excluding cold-start runs and partial subsamples.
                      </p>
                    </Popover>
                  </header>
                  <div role="tablist">
                    <button>Standard</button>
                    <button>Global</button>
                    <button>Mobile</button>
                  </div>
                  <div className="axis-header">
                    <span>Lower is better</span>
                    <span>越低越好</span>
                  </div>
                  <p className="empty-state">No runs yet</p>
                  <button>Back</button>
                </section>
              )
            }
            """,
        )
        # Editorial / report JSON and article page must be exempt from UI copy budgets
        self.write_src(
            "i18n/reports.json",
            json.dumps(
                {
                    "methodology.summary": "This long editorial paragraph explains the full experimental protocol across 600 stratified tasks, confidence intervals, and exclusion criteria in detail.",
                    "zh.summary": "这段长文章正文详细说明了六百道分层测试题的抽样协议、置信区间计算公式以及单平台垂直工具的纳入与排除标准。",
                },
                ensure_ascii=False,
            ),
        )
        self.write_src(
            "i18n/core.json",
            json.dumps(
                {
                    "methodology.tooltip.formula": "50% retrieval accuracy + 50% calibration score across 600 tasks; cold-start trials excluded from main ranking.",
                    "empty.noRuns": "暂无跑分",
                    "btn.add": "添加",
                    "metric.best": "主指标最优",
                },
                ensure_ascii=False,
            ),
        )
        self.write_src(
            "docs/methodology.html",
            "<article><p>Click any chart on the home page to inspect scores. Higher is better for recall and lower is better for latency across all 600 tasks.</p></article>",
        )

        lint_res = self.run_cli("lint", str(self.src), "--strict-slots", "--strict-microcopy", "--json")
        self.assertEqual(lint_res.returncode, 0, f"Unexpected lint failures:\n{lint_res.stdout}\n{lint_res.stderr}")
        data = json.loads(lint_res.stdout)
        self.assertEqual(data["blocking_count"], 0)
        self.assertEqual(data["counts"]["ui_narration"], 0)
        self.assertEqual(data["counts"]["redundant_chrome"], 0)
        self.assertEqual(data["counts"]["over_budget_ui_copy"], 0)
        self.assertEqual(data["counts"]["copy_slot_bloat"], 0)
        self.assertEqual(data["counts"]["microcopy_friction"], 0)

    def test_lint_exits_1_on_blocking_violations_and_respects_strict_flags(self):
        # Only microcopy_friction (trailing period) -> default lint passes, --strict-microcopy fails
        self.write_src(
            "i18n/core.json",
            json.dumps({"empty.state": "暂无跑分。"}, ensure_ascii=False),
        )
        res_default = self.run_cli("lint", str(self.src))
        self.assertEqual(res_default.returncode, 0, res_default.stdout + res_default.stderr)

        res_strict = self.run_cli("lint", str(self.src), "--strict-microcopy")
        self.assertEqual(res_strict.returncode, 1, res_strict.stdout + res_strict.stderr)
        self.assertIn("microcopy_friction", res_strict.stdout)

        # Adding a blocking violation causes default lint to exit 1
        self.write_src("components/Bad.tsx", 'export const X = () => <span>越高越好</span>;\n')
        res_block = self.run_cli("lint", str(self.src))
        self.assertEqual(res_block.returncode, 1)
        self.assertIn("redundant_chrome", res_block.stdout)
        self.assertIn("components/Bad.tsx", res_block.stdout)


class UiCopyRestraintSlice2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-copy-restraint-s2-"))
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

    def test_init_rejects_run_dir_inside_git_repo_unless_overridden(self):
        git_repo = self.tmp / "fake-repo"
        (git_repo / ".git").mkdir(parents=True)
        (git_repo / "src").mkdir()
        in_repo_run = git_repo / "run-state"
        res = self.run_cli("init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("inside a git repository", res.stderr)

        ok = self.run_cli(
            "init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"), "--allow-in-repo"
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_ledger_lifecycle_enforces_zero_skip_and_blocks_remaining_or_untracked_hits(self):
        self.write_src(
            "components/A.tsx",
            'export const A = () => <div><span>越高越好</span><p className="footnote">Raw note</p></div>;\n',
        )
        self.write_src(
            "components/B.tsx",
            'export const B = () => <p>点击查看详细对比</p>;\n',
        )

        init_res = self.run_cli("init", "--dir", str(self.run_dir), "--src", str(self.src), "--mode", "strip")
        self.assertEqual(init_res.returncode, 0, init_res.stderr)

        # Pending items block check
        chk1 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(chk1.returncode, 1)
        self.assertIn("pending", chk1.stdout)

        # Exempt without note must fail with exit code 2
        bad_exempt = self.run_cli(
            "mark", "--dir", str(self.run_dir), "--file", "components/B.tsx", "--status", "exempt"
        )
        self.assertEqual(bad_exempt.returncode, 2)
        self.assertIn("note", bad_exempt.stderr.lower())

        # Mark A done BEFORE actually cleaning A -> check must STILL FAIL because blocking hits remain!
        self.assertEqual(
            self.run_cli(
                "mark", "--dir", str(self.run_dir), "--file", "components/A.tsx", "--status", "done", "--note", "cleaned"
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "mark",
                "--dir",
                str(self.run_dir),
                "--file",
                "components/B.tsx",
                "--status",
                "exempt",
                "--note",
                "Legacy embedded third-party iframe view",
            ).returncode,
            0,
        )
        chk2 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(chk2.returncode, 1)
        self.assertIn("components/A.tsx", chk2.stdout)

        # Actually clean A, then introduce a brand-new untracked offending file C -> check fails on untracked file
        self.write_src("components/A.tsx", "export const A = () => <div><h2>Score</h2></div>;\n")
        self.write_src("components/C.tsx", "export const C = () => <span>Higher is better</span>;\n")
        chk3 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(chk3.returncode, 1)
        self.assertIn("components/C.tsx", chk3.stdout)
        self.assertIn("untracked", chk3.stdout.lower())

        # Clean C -> status + check pass!
        self.write_src("components/C.tsx", "export const C = () => <span>Lower is better</span>;\n")
        status_res = self.run_cli("status", "--dir", str(self.run_dir), "--json")
        self.assertEqual(status_res.returncode, 0, status_res.stderr)
        status_data = json.loads(status_res.stdout)
        self.assertEqual(status_data["summary"]["done"], 1)
        self.assertEqual(status_data["summary"]["exempt"], 1)
        self.assertEqual(status_data["summary"]["pending"], 0)

        chk4 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(chk4.returncode, 0, chk4.stdout + chk4.stderr)
        self.assertIn("PASS", chk4.stdout)

    def test_init_config_and_custom_config_extend_rules_and_allowlists(self):
        cfg_path = self.tmp / "app" / ".ui-copy-restraint.json"
        res = self.run_cli("init-config", "--out", str(cfg_path))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(cfg_path.is_file())

        # Second call without --force must exit 2
        res_dup = self.run_cli("init-config", "--out", str(cfg_path))
        self.assertEqual(res_dup.returncode, 2)

        # Customize config with extra banned pattern + tighter budget + allowlist key
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["extra_narration_patterns"] = [
            {"id": "custom-guide", "pattern": "请参考下方说明", "hint": "Delete guide phrase."}
        ]
        cfg["allowlist_keys"] = ["banner.legalNotice"]
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        self.write_src(
            "i18n/core.json",
            json.dumps(
                {
                    "banner.legalNotice": "这是一条经产品法务明确豁免的超长风险披露声明，即使超过四十二字也不应被拦截，因为它列在项目配置文件白名单里",
                    "card.guide": "请参考下方说明",
                },
                ensure_ascii=False,
            ),
        )
        lint_res = self.run_cli("lint", str(self.src), "--config", str(cfg_path), "--json")
        self.assertEqual(lint_res.returncode, 1)
        data = json.loads(lint_res.stdout)
        rules_hit = [f["rule"] for f in data["blocking_findings"]]
        keys_hit = [f.get("key") for f in data["blocking_findings"]]
        self.assertIn("custom-guide", rules_hit)
        self.assertNotIn("banner.legalNotice", keys_hit)

    def test_inline_ignore_requires_non_empty_reason(self):
        self.write_src(
            "components/InlineIgnore.tsx",
            """
            export function Demo() {
              return (
                <div>
                  {/* ui-copy-restraint-ignore: required regulatory label */}
                  <span>Higher is better</span>
                  {/* ui-copy-restraint-ignore */}
                  <span>越高越好</span>
                  {/* ui-copy-restraint-ignore:   */}
                  <span>参评系统</span>
                  <p>50% Search + 50% Data</p>
                </div>
              )
            }
            """,
        )
        res = self.run_cli("lint", str(self.src), "--json")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        snippets = [f["snippet"] for f in data["blocking_findings"]]
        self.assertNotIn("Higher is better", snippets)
        self.assertIn("越高越好", snippets)
        self.assertIn("参评系统", snippets)
        self.assertIn("50% Search + 50% Data", snippets)

    def test_hostile_and_malformed_inputs_terminate_safely_without_crash(self):
        # 1. Truncated tags and unclosed quotes
        self.write_src("bad/truncated.tsx", '<div className="subtitle><span>unclosed "quote /* unterminated')
        # 2. Invalid UTF-8 bytes
        bad_bytes = self.src / "bad" / "invalid_utf8.html"
        bad_bytes.parent.mkdir(parents=True, exist_ok=True)
        bad_bytes.write_bytes(b"<div>\xff\xfe\xfd<span>Higher is better</span></div>")
        # 3. Broken JSON -> reported in unreadable_files, does not crash
        self.write_src("bad/broken.json", '{"a": [1, 2,')
        # 4. Deeply nested JSON (depth > 64)
        nested = '{"a":' * 120 + '"ok"' + '}' * 120
        self.write_src("bad/deep.json", nested)
        # 5. Repetitive hostile regex input (no ReDoS hang)
        self.write_src("bad/repetitive.tsx", "<p>" + ("click " * 2000) + "x</p>")

        res = self.run_cli("scan", str(self.src), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        unreadable = {u["file"] for u in data["unreadable_files"]}
        self.assertIn("bad/broken.json", unreadable)


class UiCopyRestraintSlice3Test(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-copy-restraint-s3-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = self.tmp / "app" / "src"
        self.src.mkdir(parents=True)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_snippet_outputs_bilingual_agents_md_blocks_with_optional_verify_cmd(self):
        en = self.run_cli(
            "snippet",
            "--format",
            "agents-md",
            "--lang",
            "en",
            "--verify-cmd",
            "python3 scripts/ui_copy_restraint.py lint src",
        )
        self.assertEqual(en.returncode, 0, en.stderr)
        self.assertIn("## UI Copy Restraint", en.stdout)
        self.assertIn("Never narrate", en.stdout)
        self.assertIn("delete the entire DOM", en.stdout)
        self.assertIn("`?`", en.stdout)
        self.assertIn("python3 scripts/ui_copy_restraint.py lint src", en.stdout)

        zh = self.run_cli("snippet", "--format", "agents-md", "--lang", "zh")
        self.assertEqual(zh.returncode, 0, zh.stderr)
        self.assertIn("## 界面文案克制", zh.stdout)
        self.assertIn("禁止复述", zh.stdout)
        self.assertIn("删整个 DOM", zh.stdout)
        self.assertIn("`?`", zh.stdout)

    def test_extra_i18n_and_invalid_config_return_expected_exit_codes(self):
        en_i18n = self.tmp / "locales" / "en" / "core.json"
        zh_i18n = self.tmp / "locales" / "zh" / "core.json"
        en_i18n.parent.mkdir(parents=True)
        zh_i18n.parent.mkdir(parents=True)
        en_i18n.write_text(json.dumps({"hero.sub": "Click any bar to view details"}), encoding="utf-8")
        zh_i18n.write_text(json.dumps({"hero.sub": "点击查看详情"}, ensure_ascii=False), encoding="utf-8")

        lint_i18n = self.run_cli(
            "lint", str(self.src), "--i18n", str(en_i18n), "--i18n", str(zh_i18n), "--json"
        )
        self.assertEqual(lint_i18n.returncode, 1)
        data = json.loads(lint_i18n.stdout)
        self.assertEqual(data["blocking_count"], 2)
        files = {f["file"] for f in data["blocking_findings"]}
        self.assertEqual(len(files), 2)
        self.assertIn("@i18n/en/core.json", files)
        self.assertIn("@i18n/zh/core.json", files)

        # Auto-discovered .ui-copy-restraint.json in src.parent is applied without --config
        auto_cfg = self.src.parent / ".ui-copy-restraint.json"
        auto_cfg.write_text(json.dumps({"allowlist_keys": ["hero.sub"]}), encoding="utf-8")
        lint_auto = self.run_cli(
            "lint", str(self.src), "--i18n", str(en_i18n), "--i18n", str(zh_i18n), "--json"
        )
        self.assertEqual(lint_auto.returncode, 0, lint_auto.stdout + lint_auto.stderr)

        # Bad regex in config must fail cleanly with exit code 2
        bad_cfg = self.tmp / "bad.json"
        bad_cfg.write_text(
            json.dumps({"extra_narration_patterns": [{"id": "bad", "pattern": "[unclosed"}]}),
            encoding="utf-8",
        )
        bad_res = self.run_cli("lint", str(self.src), "--config", str(bad_cfg))
        self.assertEqual(bad_res.returncode, 2)
        self.assertIn("invalid regex", bad_res.stderr.lower())

    def test_div_tooltip_and_jsx_subtitle_prop_above_tabs(self):
        p = self.src / "components" / "CardProps.tsx"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            """
            export function CardProps() {
              return (
                <div>
                  <div role="tooltip">
                    <div>50% retrieval accuracy + 50% calibration across 600 tasks; cold-start trials excluded from main ranking.</div>
                  </div>
                  <CardHeader title="Metrics" subtitle="Pick a slice below" />
                  <TabsList>
                    <button>All</button>
                    <button>EU</button>
                  </TabsList>
                </div>
              )
            }
            """,
            encoding="utf-8",
        )
        res = self.run_cli("lint", str(self.src), "--strict-slots", "--json")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertEqual(data["counts"]["over_budget_ui_copy"], 0)
        self.assertEqual(data["counts"]["copy_slot_bloat"], 1)
        self.assertEqual(data["findings"]["copy_slot_bloat"][0]["rule"], "subtitle-above-tabs")

    def test_skill_md_frontmatter_and_repo_registrations_valid(self):
        skill_md = SKILL_DIR / "SKILL.md"
        text = skill_md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "SKILL.md must begin with YAML frontmatter")
        end_idx = text.find("\n---\n", 4)
        self.assertGreater(end_idx, 0)
        fm_raw = text[4:end_idx]

        # Ensure only open Agent Skills fields are present
        top_keys = [
            line.split(":", 1)[0].strip()
            for line in fm_raw.splitlines()
            if line and not line[0].isspace() and ":" in line
        ]
        self.assertEqual(set(top_keys), {"name", "description", "license", "metadata"})
        self.assertIn("name: ui-copy-restraint", fm_raw)
        self.assertIn("license: MIT", fm_raw)
        self.assertIn('version: "1.0"', fm_raw)

        # Check description length <= 1024 (open Agent Skills specification limit)
        import re as _re

        m_desc = _re.search(r'^description:\s*"(.*)"$', fm_raw, _re.MULTILINE)
        self.assertIsNotNone(m_desc)
        self.assertLessEqual(len(m_desc.group(1)), 1024)

        # Verify figures and READMEs exist
        repo_root = SKILL_DIR.parents[1]
        for rel in (
            "skills/ui-copy-restraint/README.md",
            "skills/ui-copy-restraint/README.zh.md",
            "skills/ui-copy-restraint/references/rules-and-patterns.md",
            "skills/ui-copy-restraint/references/restraint-playbook.md",
            "docs/figures/ui-copy-restraint/README.md",
            "docs/figures/ui-copy-restraint/src/method.en.d2",
            "docs/figures/ui-copy-restraint/src/method.zh.d2",
            "docs/figures/ui-copy-restraint/method.en.png",
            "docs/figures/ui-copy-restraint/method.zh.png",
        ):
            self.assertTrue((repo_root / rel).is_file(), f"missing expected file: {rel}")


if __name__ == "__main__":
    unittest.main()
