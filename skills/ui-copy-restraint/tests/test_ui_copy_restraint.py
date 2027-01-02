"""Unit tests for ui_copy_restraint.py deterministic UI copy scanner, linter, ledger, and snippet CLI."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "ui_copy_restraint.py"


class _CliTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ui-copy-restraint-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = self.tmp / "app" / "src"
        self.src.mkdir(parents=True)
        self.run_dir = self.tmp / "run"

    def run_cli(self, *args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def write_src(self, rel: str, content: str) -> Path:
        p = self.src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return p


class UiCopyRestraintScanLintTest(_CliTestBase):
    def test_scan_detects_exact_bilingual_rules_across_tsx_html_vue_ts_js_and_json(self):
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
                  <p>以下为结果</p>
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
              <p>Hover over bars to see values</p>
              <p>Use the tabs below</p>
              <p>There are currently no runs</p>
              <button>Click here to go back.</button>
            </div>
            """,
        )
        self.write_src(
            "components/Panel.vue",
            """
            <template>
              <section>
                <p>点击查看指标</p>
                <button>回到总览页。</button>
              </section>
            </template>
            <script setup lang="ts">
            const labels = {
              card: {
                direction: "Higher is better",
                empty: "This benchmark does not exist.",
              },
              methodology: {
                summary: "This long methodology explanation inside Vue script must be exempted by full parent key path even though it exceeds one hundred ten Latin characters easily.",
              },
            }
            </script>
            <style scoped>
            .card { background: #ffffff; border: 1px solid #e5e7eb; padding: 16px 24px; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08); transition: all 0.2s ease-in-out; }
            </style>
            """,
        )
        self.write_src(
            "i18n/en.ts",
            """
            export default {
              methodology: {
                summary: "Full experimental protocol across 600 stratified tasks with bootstrap confidence intervals and cold-start exclusions documented in detail.",
              },
              card: {
                direction: "Higher is better",
                multiSentenceDesc: "First short explanatory sentence here. Second explanatory sentence pushes slot past multi-sentence budget.",
              },
            }
            """,
        )
        self.write_src(
            "i18n/core.json",
            json.dumps(
                {
                    "_meta": {"locale": "zh-CN", "description": "点击查看详情 越高越好"},
                    "strings": {
                        "card.subtitle": "合成双指标对比，也可直接切换单榜主指标对比",
                        "card.direction": "越高越好",
                        "card.footnote": "覆盖 8 家已测系统：全量系统按排位展示，子样本与单方向缺失项标注参考不入主排位，垂直工具不纳入统计口径",
                        "empty.state": "这个基准不存在。",
                        "btn.back": "回到总览页。",
                    },
                    "version": {
                        "empty": "这个版本还没有跑分。",
                    },
                    "extraSibling": {
                        "banner": "Higher is better",
                    },
                    "faq": [
                        "This long FAQ answer inside a JSON array exceeds 110 characters and explains the methodology in detail, so it must be exempted by array-aware key patterns."
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

        res = self.run_cli("scan", str(self.src), "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)

        narration_rules = {f["rule"] for f in report["findings"]["ui_narration"]}
        self.assertEqual(
            narration_rules,
            {
                "zh-click-narration",
                "zh-switch-narration",
                "zh-overview-filler",
                "zh-following-filler",
                "en-click-narration",
                "en-switch-narration",
                "en-overview-filler",
                "en-hover-narration",
                "en-use-tabs-narration",
            },
        )
        chrome_rules = {f["rule"] for f in report["findings"]["redundant_chrome"]}
        self.assertEqual(
            chrome_rules,
            {
                "zh-higher-is-better",
                "zh-participating-systems",
                "zh-realtime-synthesis",
                "en-higher-is-better",
                "en-participating-systems",
                "en-realtime-synthesis",
            },
        )
        slot_rules = {f["rule"] for f in report["findings"]["copy_slot_bloat"]}
        self.assertEqual(
            slot_rules,
            {"decorative-eyebrow-pill", "exposed-card-footnote", "subtitle-above-tabs"},
        )
        micro_rules = {f["rule"] for f in report["findings"]["microcopy_friction"]}
        self.assertEqual(
            micro_rules,
            {
                "zh-demonstrative-bloat",
                "zh-wordy-button",
                "en-demonstrative-bloat",
                "en-wordy-button",
                "trailing-period",
            },
        )

        # Verify nested TS i18n, sibling JSON keys, and version subtree were scanned while _meta/faq/methodology were exempt
        json_keys = {
            f.get("key")
            for b in ("ui_narration", "redundant_chrome", "over_budget_ui_copy", "microcopy_friction")
            for f in report["findings"][b]
            if f["file"] == "i18n/core.json"
        }
        self.assertIn("card.subtitle", json_keys)
        self.assertIn("version.empty", json_keys)
        self.assertIn("extraSibling.banner", json_keys)
        self.assertNotIn("_meta.description", json_keys)
        self.assertNotIn("faq[0]", json_keys)

        ts_keys = {
            f.get("key")
            for b in ("redundant_chrome", "over_budget_ui_copy")
            for f in report["findings"][b]
            if f["file"] == "i18n/en.ts"
        }
        self.assertEqual(ts_keys, {"card.direction", "card.multiSentenceDesc"})

        # Vue <style> block must NOT trigger over_budget_ui_copy
        vue_over = [f for f in report["findings"]["over_budget_ui_copy"] if f["file"] == "components/Panel.vue"]
        self.assertEqual(vue_over, [])

        # Human-readable scan output prints summary and hits cleanly
        human = self.run_cli("scan", str(self.src))
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("Scanned 5 files", human.stdout)
        self.assertIn("[ui_narration]", human.stdout)

    def test_scan_and_lint_pass_negative_controls_ts_generics_apostrophes_deltas_and_disclosures(self):
        self.write_src(
            "components/CleanCard.tsx",
            """
            // <p>越高越好</p>
            /* <p className="card-subtitle">Switch between tabs</p> */
            import { useState, useRef } from 'react'
            type Details = { id: string }
            type Tooltip = HTMLDivElement
            export function CleanCard() {
              const [detail, setDetail] = useState<Details | null>(null)
              const tipRef = useRef<Tooltip>(null)
              const glob = 'src/**/*.tsx'
              return (
                <section className="card">
                  <header>
                    <h2>User's Latency p95</h2>
                    <Popover trigger={<HelpIcon />}>
                      <p className="methodology-note">
                        Weighted composite of 50% retrieval accuracy + 50% calibration score across 600 samples, excluding cold-start runs.
                      </p>
                    </Popover>
                  </header>
                  <div className="kpi-deltas">
                    <span>85% (+5%)</span>
                    <span>92% · +3%</span>
                    <span>78% +4%</span>
                  </div>
                  <div role="tablist">
                    <button>Standard</button>
                    <button>Global</button>
                    <button>Mobile</button>
                  </div>
                  <div className="axis-header">
                    <span>Lower is better</span>
                    <span>越低越好</span>
                  </div>
                  <p className="empty-state">Don't miss v1.0</p>
                  <span>Loading...</span>
                  <span>e.g.</span>
                  <button>Back</button>
                </section>
              )
            }
            """,
        )
        # Isolated editorial path exclusion (NO <article> tag to avoid masking)
        self.write_src(
            "docs/methodology.html",
            "<div><p>Click any chart on the home page to view scores. Higher is better for recall across all 600 tasks.</p></div>",
        )
        # Isolated <article> disclosure tag in non-docs path + inline <style> & <script>
        self.write_src(
            "pages/ArticlePreview.html",
            """
            <style>
              .preview-container { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; background: #fafafa; padding: 24px; }
            </style>
            <script type="application/ld+json">
              {"@context": "https://schema.org", "@type": "WebPage", "description": "Higher is better structured metadata ignored inside script tags."}
            </script>
            <article>
              <p>Click any bar to view breakdown. This editorial article explains the methodology in over 120 characters with full nuance.</p>
            </article>
            <p>Protocol // clean literal text</p>
            """,
        )
        self.write_src(
            "i18n/reports.json",
            json.dumps(
                {
                    "methodology.summary": "This long editorial paragraph explains the full experimental protocol across 600 stratified tasks, confidence intervals, and exclusion criteria in detail.",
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

        lint_res = self.run_cli("lint", str(self.src), "--strict-slots", "--strict-microcopy", "--json")
        self.assertEqual(lint_res.returncode, 0, f"Unexpected lint failures:\n{lint_res.stdout}\n{lint_res.stderr}")
        data = json.loads(lint_res.stdout)
        self.assertEqual(data["blocking_count"], 0)
        for b in ("ui_narration", "redundant_chrome", "over_budget_ui_copy", "copy_slot_bloat", "microcopy_friction"):
            self.assertEqual(data["counts"][b], 0, f"Unexpected hits in {b}: {data['findings'][b]}")

    def test_ts_generics_apostrophes_and_jsx_arrow_props_do_not_hide_real_violations(self):
        self.write_src(
            "components/AfterGenericAndApostrophe.tsx",
            """
            import { useState } from 'react'
            type Details = { x: number }
            export function Demo() {
              const [d] = useState<Details | null>(null)
              const pat = 'src/**/*.tsx'
              return (
                <div>
                  <p>User's dashboard</p>
                  {/* ignored comment: 越高越好 */}
                  <span>Higher is better</span>
                  <button onClick={() => history.back()}>Click here to go back.</button>
                </div>
              )
            }
            """,
        )
        res = self.run_cli("lint", str(self.src), "--strict-microcopy", "--json")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        rules = {f["rule"] for f in data["blocking_findings"]}
        # Commented 越高越好 stayed ignored, while real violations AFTER useState<Details> + apostrophe + arrow prop were caught!
        self.assertNotIn("zh-higher-is-better", rules)
        self.assertIn("en-higher-is-better", rules)
        self.assertIn("en-wordy-button", rules)
        self.assertIn("trailing-period", rules)

    def test_lint_strict_flags_and_json_array_line_numbers(self):
        # copy_slot_bloat alone -> default lint passes, --strict-slots fails
        self.write_src(
            "components/SlotsOnly.tsx",
            """
            export function SlotsOnly() {
              return (
                <div>
                  <CardHeader title="Metrics" subtitle="Pick slice" />
                  <TabsList>
                    <button>All</button>
                    <button>EU</button>
                  </TabsList>
                </div>
              )
            }
            """,
        )
        self.assertEqual(self.run_cli("lint", str(self.src)).returncode, 0)
        strict_slots = self.run_cli("lint", str(self.src), "--strict-slots", "--json")
        self.assertEqual(strict_slots.returncode, 1)
        self.assertEqual(json.loads(strict_slots.stdout)["findings"]["copy_slot_bloat"][0]["rule"], "subtitle-above-tabs")

        # JSON array items report exact line numbers (not line 1)
        self.write_src(
            "i18n/items.json",
            "{\n"
            '  "notices": [\n'
            '    "Clean label",\n'
            '    "Higher is better"\n'
            "  ]\n"
            "}\n",
        )
        arr_res = self.run_cli("scan", str(self.src), "--json")
        arr_hits = [f for f in json.loads(arr_res.stdout)["findings"]["redundant_chrome"] if f["file"] == "i18n/items.json"]
        self.assertEqual(len(arr_hits), 1)
        self.assertEqual(arr_hits[0]["key"], "notices[1]")
        self.assertEqual(arr_hits[0]["line"], 4)


class UiCopyRestraintLedgerAndConfigTest(_CliTestBase):
    def test_init_guards_git_repo_and_existing_ledger_and_unreadable_files(self):
        git_repo = self.tmp / "fake-repo"
        (git_repo / ".git").mkdir(parents=True)
        (git_repo / "src").mkdir()
        in_repo_run = git_repo / "run-state"
        res = self.run_cli("init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("inside a git repository", res.stderr)

        ok = self.run_cli(
            "init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"), "--mode", "guard", "--allow-in-repo"
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # Second init without --force refuses overwrite
        dup = self.run_cli("init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"), "--allow-in-repo")
        self.assertEqual(dup.returncode, 2)
        self.assertIn("--force", dup.stderr)

        # With --force succeeds
        forced = self.run_cli(
            "init", "--dir", str(in_repo_run), "--src", str(git_repo / "src"), "--allow-in-repo", "--force"
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)

        # Unreadable/broken JSON blocks init with exit 2 (never silently ignores)
        self.write_src("broken.json", '{"a": [1,')
        bad_init = self.run_cli("init", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(bad_init.returncode, 2)
        self.assertIn("broken.json", bad_init.stderr)

    def test_ledger_lifecycle_scope_pinning_corrupt_entries_and_strict_microcopy(self):
        self.write_src(
            "components/A.tsx",
            'export const A = () => <div><span>越高越好</span><p className="footnote">Raw note</p></div>;\n',
        )
        self.write_src(
            "components/B.tsx",
            'export const B = () => <p>点击查看详细对比</p>;\n',
        )
        ext_i18n = self.tmp / "locales" / "zh.json"
        ext_i18n.parent.mkdir(parents=True)
        ext_i18n.write_text(json.dumps({"empty.msg": "暂无跑分。"}, ensure_ascii=False), encoding="utf-8")

        init_res = self.run_cli(
            "init", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n), "--mode", "strip"
        )
        self.assertEqual(init_res.returncode, 0, init_res.stderr)

        # Scope mismatch (dropping --i18n or pointing to another --src) fails with exit code 2
        mismatch = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src))
        self.assertEqual(mismatch.returncode, 2)
        self.assertIn("--i18n", mismatch.stderr)

        # Pending items block check
        chk1 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n))
        self.assertEqual(chk1.returncode, 1)
        self.assertIn("pending", chk1.stdout)

        # Exempt without note, empty --file, and untracked file without --add all exit 2
        self.assertEqual(
            self.run_cli("mark", "--dir", str(self.run_dir), "--file", "components/B.tsx", "--status", "exempt").returncode,
            2,
        )
        self.assertEqual(
            self.run_cli("mark", "--dir", str(self.run_dir), "--file", "./", "--status", "done", "--add").returncode,
            2,
        )
        self.assertEqual(
            self.run_cli("mark", "--dir", str(self.run_dir), "--file", "components/New.tsx", "--status", "done").returncode,
            2,
        )

        # Mark A done BEFORE cleaning -> check still fails on unresolved hits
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
                "Legacy embedded iframe",
            ).returncode,
            0,
        )
        chk2 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n))
        self.assertEqual(chk2.returncode, 1)
        self.assertIn("components/A.tsx", chk2.stdout)

        # Clean A, introduce untracked offending C -> check fails on untracked file
        self.write_src("components/A.tsx", "export const A = () => <div><h2>Score</h2></div>;\n")
        self.write_src("components/C.tsx", "export const C = () => <span>Higher is better</span>;\n")
        chk3 = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n))
        self.assertEqual(chk3.returncode, 1)
        self.assertIn("components/C.tsx", chk3.stdout)
        self.assertIn("untracked", chk3.stdout.lower())

        # Clean C and register via --add
        self.write_src("components/C.tsx", "export const C = () => <span>Lower is better</span>;\n")
        self.assertEqual(
            self.run_cli(
                "mark", "--dir", str(self.run_dir), "--file", "components/C.tsx", "--status", "done", "--add"
            ).returncode,
            0,
        )

        # Default check passes, while --strict-microcopy catches trailing period in ext_i18n
        chk_pass = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n))
        self.assertEqual(chk_pass.returncode, 0, chk_pass.stdout + chk_pass.stderr)
        chk_strict = self.run_cli(
            "check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n), "--strict-microcopy"
        )
        self.assertEqual(chk_strict.returncode, 1)
        self.assertIn("trailing-period", chk_strict.stdout)

        # Human status output includes invalid count and handles corrupt ledger entries without crashing
        lp = self.run_dir / "ledger.json"
        ledger = json.loads(lp.read_text(encoding="utf-8"))
        ledger["files"]["bad/non_dict.tsx"] = "corrupt"
        ledger["files"]["bad/bad_status.tsx"] = {"status": ["list"], "note": ""}
        ledger["files"]["bad/no_note.tsx"] = {"status": "exempt", "note": ""}
        lp.write_text(json.dumps(ledger, indent=2), encoding="utf-8")

        st_human = self.run_cli("status", "--dir", str(self.run_dir))
        self.assertEqual(st_human.returncode, 0, st_human.stderr)
        self.assertIn("invalid=2", st_human.stdout)

        # mark rejects corrupt entry cleanly with exit 2
        bad_mark = self.run_cli("mark", "--dir", str(self.run_dir), "--file", "bad/non_dict.tsx", "--status", "done")
        self.assertEqual(bad_mark.returncode, 2)

        # check flags invalid status + missing exempt note
        chk_corrupt = self.run_cli("check", "--dir", str(self.run_dir), "--src", str(self.src), "--i18n", str(ext_i18n))
        self.assertEqual(chk_corrupt.returncode, 1)
        self.assertIn("invalid ledger item", chk_corrupt.stdout)
        self.assertIn("missing note", chk_corrupt.stdout)

    def test_config_customization_budgets_validation_and_write_oserror_exit_2(self):
        cfg_path = self.tmp / "app" / ".ui-copy-restraint.json"
        self.assertEqual(self.run_cli("init-config", "--out", str(cfg_path)).returncode, 0)
        self.assertEqual(self.run_cli("init-config", "--out", str(cfg_path)).returncode, 2)
        self.assertEqual(self.run_cli("init-config", "--out", str(cfg_path), "--force").returncode, 0)

        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["max_cjk_chars"] = 12
        cfg["max_latin_chars"] = 30
        cfg["extra_narration_patterns"] = [
            {"id": "custom-guide", "pattern": "请参考下方说明", "hint": "Delete guide phrase."}
        ]
        cfg["extra_chrome_patterns"] = [
            {"id": "custom-badge", "pattern": "LIVE TELEMETRY", "hint": "Drop chrome badge."}
        ]
        cfg["extra_microcopy_patterns"] = [
            {"id": "custom-polite", "pattern": "Kindly note", "hint": "Drop filler politeness."}
        ]
        cfg["allowlist_keys"] = ["banner.legalNotice"]
        cfg["allowlist_files"] = ["legacy/*"]
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        self.write_src(
            "i18n/core.json",
            json.dumps(
                {
                    "banner.legalNotice": "这是一条白名单豁免的超长风险披露声明，即使超过十二字也不应被拦截",
                    "card.guide": "请参考下方说明",
                    "card.tight": "这段说明刚好超过十二个汉字了",
                    "card.chrome": "LIVE TELEMETRY",
                    "card.polite": "Kindly note",
                },
                ensure_ascii=False,
            ),
        )
        self.write_src("legacy/Old.tsx", "export const Old = () => <span>Higher is better</span>;\n")

        # Auto-discovered .ui-copy-restraint.json in src.parent applies without --config
        lint_res = self.run_cli("lint", str(self.src), "--strict-microcopy", "--json")
        self.assertEqual(lint_res.returncode, 1)
        data = json.loads(lint_res.stdout)
        rules_hit = {f["rule"] for f in data["blocking_findings"]}
        keys_hit = {f.get("key") for f in data["blocking_findings"]}
        files_hit = {f["file"] for f in data["blocking_findings"]}
        self.assertIn("custom-guide", rules_hit)
        self.assertIn("custom-badge", rules_hit)
        self.assertIn("custom-polite", rules_hit)
        self.assertIn("over-budget-ui-copy", rules_hit)
        self.assertIn("card.tight", keys_hit)
        self.assertNotIn("banner.legalNotice", keys_hit)
        self.assertNotIn("legacy/Old.tsx", files_hit)

        # Unknown key, empty regex, and bad regex in config all exit 2
        for bad_obj, err_substr in (
            ({"excludes": ["docs/*"]}, "unknown config key"),
            ({"exempt_key_patterns": [""]}, "empty"),
            ({"extra_narration_patterns": [{"id": "empty", "pattern": "   "}]}, "empty"),
            ({"extra_narration_patterns": [{"id": "bad", "pattern": "[unclosed"}]}, "invalid regex"),
        ):
            bad_cfg = self.tmp / "bad.json"
            bad_cfg.write_text(json.dumps(bad_obj), encoding="utf-8")
            bad_res = self.run_cli("lint", str(self.src), "--config", str(bad_cfg))
            self.assertEqual(bad_res.returncode, 2)
            self.assertIn(err_substr, bad_res.stderr.lower())

        # Write OSError (target config path is an existing directory) -> exit 2 (not traceback exit 1)
        dir_conflict = self.tmp / "existing-dir"
        dir_conflict.mkdir()
        err_write = self.run_cli("init-config", "--out", str(dir_conflict), "--force")
        self.assertEqual(err_write.returncode, 2)
        self.assertIn("failed to write config", err_write.stderr)

    def test_inline_ignore_standalone_vs_same_line_and_multiple_comment_styles(self):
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
                  <span>Higher is better</span> {/* ui-copy-restraint-ignore: same-line only */}
                  <span>Participating systems</span>
                  <p>50% Search + 50% Data</p>
                </div>
              )
            }
            """,
        )
        self.write_src(
            "components/InlineHtml.html",
            """
            <!-- ui-copy-restraint-ignore: HTML comment next-line -->
            <span>Higher is better</span>
            """,
        )
        res = self.run_cli("lint", str(self.src), "--json")
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        snippets = [f["snippet"] for f in data["blocking_findings"]]
        self.assertNotIn("Higher is better", snippets)
        self.assertIn("越高越好", snippets)
        self.assertIn("参评系统", snippets)
        # Same-line trailing ignore did NOT spill onto the next line!
        self.assertIn("Participating systems", snippets)
        self.assertIn("50% Search + 50% Data", snippets)


class UiCopyRestraintBoundariesAndHostileInputTest(_CliTestBase):
    def test_i18n_in_src_relative_paths_duplicate_dirs_and_unsupported_extensions(self):
        en_in = self.write_src("locales/en/core.json", json.dumps({"a": "Higher is better"}))
        zh_in = self.write_src("locales/zh/core.json", json.dumps({"a": "越高越好"}, ensure_ascii=False))
        res_in = self.run_cli("lint", str(self.src), "--i18n", str(en_in), "--i18n", str(zh_in), "--json")
        self.assertEqual(res_in.returncode, 1)
        files_in = {f["file"] for f in json.loads(res_in.stdout)["blocking_findings"]}
        self.assertEqual(files_in, {"locales/en/core.json", "locales/zh/core.json"})

        # Two external dirs with the same basename (`locales`) must not collide
        d1 = self.tmp / "pkg1" / "locales"
        d2 = self.tmp / "pkg2" / "locales"
        d1.mkdir(parents=True)
        d2.mkdir(parents=True)
        (d1 / "core.json").write_text(json.dumps({"a": "Higher is better"}), encoding="utf-8")
        (d2 / "core.json").write_text(json.dumps({"a": "越高越好"}, ensure_ascii=False), encoding="utf-8")
        res_dirs = self.run_cli("lint", str(self.src), "--i18n", str(d1), "--i18n", str(d2), "--json")
        self.assertEqual(res_dirs.returncode, 1)
        files_dirs = {f["file"] for f in json.loads(res_dirs.stdout)["blocking_findings"]}
        self.assertEqual(len(files_dirs), 4)

        # Unsupported explicit --i18n file extension (.yaml) exits 2 (never silently passes!)
        yaml_file = self.tmp / "messages.yaml"
        yaml_file.write_text("title: Higher is better\n", encoding="utf-8")
        bad_ext = self.run_cli("lint", str(self.src), "--i18n", str(yaml_file))
        self.assertEqual(bad_ext.returncode, 2)
        self.assertIn("unsupported --i18n file extension", bad_ext.stderr)

    def test_hostile_malformed_deep_oversized_and_non_utf8_inputs(self):
        # 1. Cubic backtracking trap: 40 KB of unclosed `<div role="tooltip" ` must finish fast (< 3s)
        self.write_src("bad/unclosed_tooltip.html", '<div role="tooltip" ' * 2000)
        # 2. Truncated tags & unclosed comments
        self.write_src("bad/truncated.tsx", '<div className="subtitle><span>unclosed "quote /* unterminated')
        # 3. Invalid UTF-8 bytes -> reported as unreadable (blocks lint, no silent byte loss)
        bad_bytes = self.src / "bad" / "invalid_utf8.html"
        bad_bytes.parent.mkdir(parents=True, exist_ok=True)
        bad_bytes.write_bytes(b"<div>\xff\xfe\xfd<span>Higher is better</span></div>")
        # 4. Broken JSON -> unreadable
        self.write_src("bad/broken.json", '{"a": [1, 2,')
        # 5. Deeply nested JSON (> 64 levels) -> reported as unreadable instead of silently ignored
        self.write_src("bad/deep.json", '{"a":' * 80 + '"Higher is better"' + "}" * 80)
        # 6. Oversized > 2 MiB file -> reported in skipped_large_files and blocks lint unless excluded
        self.write_src("bad/huge.tsx", "// " + ("x" * (2 * 1024 * 1024 + 1024)) + "\n")

        t0 = time.monotonic()
        scan_res = self.run_cli("scan", str(self.src), "--json")
        elapsed = time.monotonic() - t0
        self.assertEqual(scan_res.returncode, 0, scan_res.stderr)
        self.assertLess(elapsed, 5.0, f"Malformed input scan took too long: {elapsed:.2f}s")

        data = json.loads(scan_res.stdout)
        unreadable = {u["file"]: u["error"] for u in data["unreadable_files"]}
        self.assertIn("bad/broken.json", unreadable)
        self.assertIn("bad/invalid_utf8.html", unreadable)
        self.assertIn("bad/deep.json", unreadable)
        self.assertIn("max depth", unreadable["bad/deep.json"])
        self.assertIn("bad/huge.tsx", data["skipped_large_files"])

        # Human scan prints unreadable & oversized details
        scan_human = self.run_cli("scan", str(self.src))
        self.assertIn("bad/broken.json", scan_human.stdout)
        self.assertIn("bad/huge.tsx", scan_human.stdout)

        # lint fails with exit 1 on unreadable & oversized files
        lint_res = self.run_cli("lint", str(self.src))
        self.assertEqual(lint_res.returncode, 1)
        self.assertIn("[unreadable] bad/broken.json", lint_res.stdout)
        self.assertIn("[skipped-large] bad/huge.tsx", lint_res.stdout)

        # Excluding bad/* makes lint exit 0
        lint_excl = self.run_cli("lint", str(self.src), "--exclude", "bad/*")
        self.assertEqual(lint_excl.returncode, 0, lint_excl.stdout + lint_excl.stderr)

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

    def test_skill_md_frontmatter_and_repo_registrations_valid(self):
        skill_md = SKILL_DIR / "SKILL.md"
        text = skill_md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "SKILL.md must begin with YAML frontmatter")
        end_idx = text.find("\n---\n", 4)
        self.assertGreater(end_idx, 0)
        fm_raw = text[4:end_idx]

        # Open Agent Skills frontmatter fields only, with version nested under metadata
        top_keys = [
            line.split(":", 1)[0].strip()
            for line in fm_raw.splitlines()
            if line and not line[0].isspace() and ":" in line
        ]
        self.assertEqual(set(top_keys), {"name", "description", "license", "metadata"})
        self.assertRegex(fm_raw, r"(?m)^name:\s*ui-copy-restraint\s*$")
        self.assertRegex(fm_raw, r"(?m)^license:\s*MIT\s*$")
        self.assertRegex(fm_raw, r'(?m)^metadata:\s*\n\s+version:\s*"1\.0"\s*$')

        m_desc = re.search(r'^description:\s*"(.*)"$', fm_raw, re.MULTILINE)
        self.assertIsNotNone(m_desc)
        self.assertLessEqual(len(m_desc.group(1)), 1024)

        # Skill-local files (always valid even in standalone copied installs)
        for rel in (
            "README.md",
            "README.zh.md",
            "references/rules-and-patterns.md",
            "references/restraint-playbook.md",
        ):
            self.assertTrue((SKILL_DIR / rel).is_file(), f"missing skill file: {rel}")

        # Repo-level registration & figure checks (run when inside repository checkout)
        repo_root = SKILL_DIR.parents[1]
        marketplace_path = repo_root / ".claude-plugin" / "marketplace.json"
        if marketplace_path.is_file():
            mp = json.loads(marketplace_path.read_text(encoding="utf-8"))
            entries = [p for p in mp.get("plugins", []) if p.get("name") == "ui-copy-restraint"]
            self.assertEqual(len(entries), 1, "ui-copy-restraint must be registered once in marketplace.json")
            self.assertEqual(entries[0].get("skills"), ["./skills/ui-copy-restraint"])
            self.assertNotIn("version", entries[0], "AGENTS.md forbids `version` field in marketplace.json")

            for readme_name in ("README.md", "README.zh.md"):
                rt = (repo_root / readme_name).read_text(encoding="utf-8")
                self.assertIn("[ui-copy-restraint](skills/ui-copy-restraint/", rt)
                self.assertIn("v1.0", rt)
                self.assertIn("claude plugin install ui-copy-restraint@xiaolang-skills", rt)

            for fig_rel in (
                "docs/figures/ui-copy-restraint/README.md",
                "docs/figures/ui-copy-restraint/src/method.en.d2",
                "docs/figures/ui-copy-restraint/src/method.zh.d2",
                "docs/figures/ui-copy-restraint/method.en.png",
                "docs/figures/ui-copy-restraint/method.zh.png",
            ):
                p = repo_root / fig_rel
                self.assertTrue(p.is_file(), f"missing repo figure file: {fig_rel}")
                if fig_rel.endswith(".png"):
                    header = p.read_bytes()[:8]
                    self.assertEqual(header, b"\x89PNG\r\n\x1a\n", f"invalid PNG header: {fig_rel}")


if __name__ == "__main__":
    unittest.main()
