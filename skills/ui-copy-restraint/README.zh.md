# ui-copy-restraint

[English](README.md)

一套用来根治 AI 前端界面「解释类文案过多、不够克制」的工作流与确定性机检工具：清掉装饰胶囊、紧贴标签页复述选项的副标题、多余列表头、默认直觉的「越高越好」标签以及铺在卡片上的多行免责说明，并把规则与门禁固化进项目仓库，防止下次改动复发。本页写给人看，给 agent 读的指令在 [SKILL.md](SKILL.md)。

## 1. 做什么

![ui-copy-restraint 双模式五阶段工作流](../../docs/figures/ui-copy-restraint/method.zh.png)

口头提醒 agent「文案克制一点、少写解释」，到下一个 PR 就会失效。AI 反复堆解释文案有三个结构性原因：组件模板预先留了多余文案槽位、防审稿挑刺把方法论直接贴在卡片上、仓库里没有机检门禁拦住废话。`ui-copy-restraint` 用三层方案一次根治：

- **双模式支持（开头不明确先问用户）**：
  - **存量清理模式（`strip`）**：全量扫描前端模板与多语言文件，优先删掉多余文案槽位，把必须保留的公式或口径收进 `?` 气泡或方法页，跨语种压缩剩余微文案，并用改前/改后实拍截图验收。
  - **项目防线模式（`guard`）**：生成 `.ui-copy-restraint.json`、把三条可数硬红线写入项目 `AGENTS.md` / `CLAUDE.md`、把确定性检查接入验证或 CI，提前堵死回潮。
- **独立可扩展规则层（`references/rules-and-patterns.md` + `.ui-copy-restraint.json`）**：内置中英文高频废话模式表、双语字数预算（默认中文 `42` 字 / 英文 `110` 字符）、微文案压缩规则，并显式放行反直觉方向标签（`越低越好` / `Lower is better`）、文章/报告路径以及 `?` 气泡内的说明。
- **确定性 CLI 工具（`scripts/ui_copy_restraint.py`）**：纯 Python 3 标准库实现（`scan` / `lint` / `init` / `mark` / `status` / `check` / `init-config` / `snippet`），扫描 `.tsx/.jsx/.ts/.js/.html/.vue` 与 JSON/TS 多语言文件的 5 类桶（`ui_narration`、`redundant_chrome`、`over_budget_ui_copy`、`copy_slot_bloat`、`microcopy_friction`），支持仓库外清零账本门禁、带必填理由的行内豁免（`ui-copy-restraint-ignore: <理由>`）与一键导出 `AGENTS.md` 规则块。
- **改前/改后视觉克制验收**：主 agent 亲自目检桌面端与移动端截图，确认删槽后留白整齐、`?` 气泡正常展开、无缺失多语言键或控制台报错。

## 2. 什么时候用

- **适用**：仪表盘、榜单、数据分析台、控制台或 SaaS 页面充斥灰字解释、装饰胶囊、复述下方按钮的副标题和卡片长脚注，或者希望给前端仓库装上防 AI 写废话的长期门禁。
- **不适用**：长文博客、调研报告、法务隐私页、纯营销文案写作、整体视觉换肤（请用 [ui-theme](../ui-theme/README.zh.md)）或不改代码的黑盒可用性走查（请用 [ux-walkthrough](../ux-walkthrough/README.zh.md)）。

## 3. 状态与边界

- **v1.0**：确定性 CLI（`scripts/ui_copy_restraint.py`）已配齐单元测试、畸形输入测试与变异验证（`python3 -m unittest discover -s skills/ui-copy-restraint/tests`）；尚未做跨模型盲评对照实验。
- 静态扫描覆盖常见 JSX/TSX/HTML/Vue 模板与 JSON/JS/TS 多语言文件；运行时跨函数动态拼装或由远程 CMS 下发的文案仍需在 Stage 5 结合视觉验收复核。
- 内置正则覆盖英文与简体中文；其他语种项目可在 `.ui-copy-restraint.json` 中追加自定义模式。

## 4. 安装

见[仓库根目录](../../README.zh.md#安装)：Claude Code 里运行 `claude plugin install ui-copy-restraint@xiaolang-skills`；kilo、opencode、Codex、Antigravity 等读 `~/.agents/skills` 的应用运行 `./install.sh ui-copy-restraint`。
