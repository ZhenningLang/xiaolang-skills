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


if __name__ == "__main__":
    unittest.main()
