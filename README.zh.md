# 小郎的技能库

[English](README.md)

我自己每天在用、觉得值得分享的 agent 技能。作者在公众号和 X 上叫「小郎碎碎念」。

## 技能

| 技能 | 做什么 | 状态 |
|:---|:---|:---|
| [think-brainstorm](skills/think-brainstorm/README.zh.md) | 头脑风暴：先把点子撑开，再谈好坏 | v1。人工评分只做过一道题。和反复直接问比过八道题的计数；在六道真实新题上多 67 到 118 个机制。前两道题里：它能想到反复直接问想不到的机制，在认真量过的那道题上多 46 到 62 个（中文方法原文；现在发布的英文方法原文跑过一次，多 33 到 39 个）。见[用了技能之后的提升](skills/think-brainstorm/README.zh.md#二用了技能之后的提升) |
| [think-compare](skills/think-compare/README.zh.md) | 在已有的几个选项里选一个：先定维度，每个维度给胜者，最后给一个带前提的裁决 | v1。和直接问比，八道技术选型题，另一家公司的模型两种顺序盲评：16 次评判里 11 次偏好用技能的回答，8 道题里 5 道两种顺序都偏好它（直接问 2 道）。满分 12 的平均分 10.875 对 10.5，差距主要在写明前提和写出查得到的差别。见[证据](skills/think-compare/README.zh.md#3-证据) |
| [ux-walkthrough](skills/ux-walkthrough/README.zh.md) | 面向任务型 Web 界面的黑盒认知走查：无网址盲写心智剧本、令牌打卡账本、独立看图验账、六步产品减法门禁、三层渐进拍板报告与对账式独立交互原型 | v1.5。经五轮真实前端重构实战加固（三层渐进拍板面、对标参考站与勿动区域白话登记、同屏/同页共视损失强制拍板、按所选选项精准冻结原型任务书、已渲染真页面底稿与 `reconcile-prototype` 区块/数值保真对账）。v1 基线和直接问比，六项混合任务（4 个带健康负样本的动态 SPA + 2 个真实公开 Web 应用），另一家公司的模型两种顺序盲评：12 次评判全部偏好用技能（6 项任务两种顺序均胜出），满分 12 的平均分 11.75 对 8.0（直接问在自由探索广度 C2 上略高：2.0 对 1.75）。见[证据](skills/ux-walkthrough/README.zh.md#4-证据) |
| [ui-theme](skills/ui-theme/README.zh.md) | 参考驱动的 Web UI 设计系统落地（新建带主题脚手架 / 已有网站改造双模式）：独立可扩展模板站目录、6 层 DNA + 必拆旧元素清单入 `DESIGN.md`、脚手架与全表面扫描账本（支持纯 CSS 胶囊与双主题）、Before/After/参考站三图实拍验收 | v1.1。经首次真实改造复盘加固，确定性脚手架与扫描脚本已配齐单元测试，尚未做跨模型盲评。见[说明](skills/ui-theme/README.zh.md) |
| [ui-copy-restraint](skills/ui-copy-restraint/README.zh.md) | 根治 AI 界面解释文案膨胀的工作流与中英文确定性机检门禁（存量清理 / 项目防线双模式）：优先从组件删槽位、执行三条可数硬红线与 `?` 气泡分流、跨语种压缩微文案，并固化进 `AGENTS.md` 与 CI 校验 | v1.0。确定性 CLI 已配齐单元测试、畸形输入与变异验证，尚未做跨模型盲评。见[说明](skills/ui-copy-restraint/README.zh.md) |

## 工具

你自己运行的命令，不由 agent 决定什么时候用。

| 工具 | 做什么 | 状态 |
|:---|:---|:---|
| [git-tidy](tools/git-tidy/README.zh.md) | 清理做完的 worktree 和分支，只删不会丢东西的 | v1。在 12 个搭出来的场景里，没删一个该留的，也没留一个能删的；`git branch --merged` 会删掉 6 个该留的、漏掉 2 个能删的。见[证据](tools/git-tidy/README.zh.md#3-证据) |

每个技能和工具在自己的目录里有一份 README：做什么、什么时候用、测到什么程度。

## 仓库里有什么

| 路径 | 是什么 |
|:---|:---|
| `skills/<名字>/` | 一个技能：给 agent 读的 `SKILL.md`，给人读的 `README.md`，它的脚本和测试 |
| `tools/<名字>/` | 一个工具：`scripts/` 里是命令行程序，`commands/` 里是可选的斜杠命令，给人读的 `README.md`，它的测试 |
| `evals/` | 测量技能和工具的程序，以及结果文件。从 [evals/README.md](evals/README.md) 读起 |
| `docs/figures/` | 技能说明页的配图，以及渲染它们用的图定义 |
| `docs/history/` | v1 之前的设计稿，只为留痕。它们不代表发布的技能 |
| `install.sh`、`.claude-plugin/` | 两种安装方式 |
| `tests/` | `install.sh` 的测试，用 `python3 -m unittest discover -s tests` 运行 |
| `AGENTS.md` | 给修改本仓库的 agent 的规则 |

## 安装

**Claude Code**：

```bash
claude plugin marketplace add ZhenningLang/xiaolang-skills
claude plugin install think-brainstorm@xiaolang-skills
claude plugin install think-compare@xiaolang-skills
claude plugin install ux-walkthrough@xiaolang-skills
claude plugin install ui-theme@xiaolang-skills
claude plugin install ui-copy-restraint@xiaolang-skills
claude plugin install git-tidy@xiaolang-skills   # /git-tidy 命令；git tidy 程序本身用下面的 install.sh 装
```

**kilo、opencode、Kimi Code、Codex、OpenClaw、Grok、Kimi 桌面、Antigravity，以及不想用插件的 Claude Code**：

```bash
git clone https://github.com/ZhenningLang/xiaolang-skills.git
cd xiaolang-skills
./install.sh                    # 本机有的下列目标全装，工具装到 ~/.local/bin
./install.sh --target agents    # 只装到 ~/.agents/skills
./install.sh git-tidy           # 只装 git tidy 程序
./install.sh --uninstall        # 卸载
```

`install.sh` 默认用软链，`git pull` 之后自动生效。已经存在、且不是它装的同名文件或目录，它不会碰。

各应用从哪里读技能，`install.sh` 在那里做什么：

| 应用 | 读技能的位置 | `install.sh` 做什么 |
|:---|:---|:---|
| kilo、opencode、Kimi Code、Codex、OpenClaw、Antigravity、Grok Bot | `~/.agents/skills` | 放软链（`--target agents`） |
| Claude Code、Grok Build | `~/.claude/skills` | 放软链（`--target claude`） |
| Kimi 桌面的 Kimi Work 模式 | `~/Library/Application Support/kimi-desktop/` 下它自己的目录 | 放拷贝，因为 Kimi 启动时会把那里的软链换成拷贝；`git pull` 后要再跑一次 `./install.sh`（`--target kimi-work`） |
| Kimi 桌面的 Claw 模式 | `~/.kimi_openclaw/openclaw.json` 里登记的目录 | 把本仓库的 `skills/` 加进 `skills.load.extraDirs`，然后重启 Kimi（`--target kimi-claw`） |

技能目录本身是软链的（比如整个链到另一个技能仓库），会跳过并提示，不会往那个仓库里写东西。把 `~/.local/bin` 加进 `PATH`，`git tidy` 才找得到。

**git-tidy 从技能改成了工具。** agent 不会再自己启动它：自己运行 `git tidy plan` / `git tidy apply`，或者用 `/git-tidy` 让 agent 代跑并汇报。用 `install.sh` 装过 git-tidy 技能的，删掉旧链接（`rm ~/.agents/skills/git-tidy ~/.claude/skills/git-tidy`，只在它们指向本仓库时删），再跑 `./install.sh git-tidy`。

**brainstorm 已改名为 think-brainstorm。** 改名前装过的：用插件装的，先 `claude plugin uninstall brainstorm@xiaolang-skills`，再装 `think-brainstorm@xiaolang-skills`；用 `install.sh` 装的，`git pull` 后删掉旧链接（`rm ~/.agents/skills/brainstorm ~/.claude/skills/brainstorm`，只在它们指向本仓库时删），再跑一次 `./install.sh`。

## 许可证

MIT
