# xiaolang-skills

[中文](README.zh.md)

Agent skills I use every day and think are worth sharing. I write as 小郎碎碎念 on WeChat and X.

## Skills

| Skill | What it does | Status |
|:---|:---|:---|
| [think-brainstorm](skills/think-brainstorm/README.md) | Brainstorming that spreads ideas wide before judging any of them | v1. Scored by a person on one question only. Counted against plain repeated asking on eight questions; on six new real-world questions it reached another 67 to 118 mechanisms. On the first two: it reaches mechanisms plain asking does not, 46 to 62 more on the question measured with care (Chinese method texts; the English texts shipped now reached 33 to 39 in one run). See [what the skill adds](skills/think-brainstorm/README.md#2-what-the-skill-adds) |
| [think-compare](skills/think-compare/README.md) | Choose between options you already have: dimensions first, a winner per dimension, then one verdict with its conditions | v1. Against plain asking on eight technology-selection questions, judged blind in both orders by a model from another company: preferred in 11 of 16 judgments, in both orders on 5 of 8 questions (plain asking on 2). Mean score 10.875 against 10.5 of 12, mostly from stating conditions and checkable differences. See [evidence](skills/think-compare/README.md#3-evidence) |
| [ux-walkthrough](skills/ux-walkthrough/README.md) | Black-box cognitive walkthrough for task-oriented web interfaces: blind mental script, token-locked step ledger, independent screenshot audit, 6-step product subtraction ladder, 3-layer progressive decision report, and reconciled standalone clickable prototype | v1.5. Hardened across five real-world web-app refactoring trials (3-layer progressive decision UI, plain-language reference & protected-area intake, mandatory co-visibility loss forks, option-bound prototype briefs, rendered-page prototype substrate, and pre/post `reconcile-prototype` section/number verification). On v1 blind benchmark against plain asking on six hybrid tasks (4 dynamic SPAs with healthy negative controls + 2 real public web apps), judged blind in both orders by a model from another company: preferred in 12 of 12 judgments (both orders on all 6 tasks), mean score 11.75 against 8.0 of 12 (plain asking slightly edged ahead on raw breadth C2: 2.0 against 1.75). See [evidence](skills/ux-walkthrough/README.md#4-evidence) |
| [ui-theme](skills/ui-theme/README.md) | Reference-driven UI design-system workflow for scaffolding new themed pages/apps or retrofitting existing ones: independently extendable showcase catalog, 6-layer DNA + Must-Demolish list in `DESIGN.md`, starter scaffold + deterministic surface-audit ledger (Tailwind + plain CSS, dark/light/dual), and 3-way Before/After/Reference visual verification | v1.1. Hardened from first live retrofit trial; deterministic scaffold & scanner CLI covered by unit tests; blind cross-model evals not run yet. See [README](skills/ui-theme/README.md) |
| [ui-copy-restraint](skills/ui-copy-restraint/README.md) | Systemic UI copy-restraint workflow and deterministic EN/ZH scanner, linter & outside-repo ledger (strip existing UI / install guardrails dual mode): delete redundant copy slots first, enforce 3 countable hard red lines with `?` popover relocation, compress microcopy across locales, and lock in `AGENTS.md` + CI linting | v1.0. Deterministic CLI covered by unit, malformed-input, and mutation tests; blind cross-model evals not run yet. See [README](skills/ui-copy-restraint/README.md) |

## Tools

Commands you run yourself; no agent decides to use them.

| Tool | What it does | Status |
|:---|:---|:---|
| [git-tidy](tools/git-tidy/README.md) | Cleans up finished worktrees and branches, deleting only what cannot lose work | v1. On 12 built scenarios it deleted nothing that should stay and kept nothing that could go; `git branch --merged` would delete 6 that should stay and miss 2. See [evidence](tools/git-tidy/README.md#3-evidence) |

Each skill and tool has its own README in its folder: what it does, when to use it, and how far it has been tested.

## What is in this repository

| Path | What it is |
|:---|:---|
| `skills/<name>/` | One skill: `SKILL.md` for the agent, `README.md` for people, its scripts and tests |
| `tools/<name>/` | One tool: its command-line program in `scripts/`, an optional slash command in `commands/`, `README.md` for people, its tests |
| `evals/` | Programs that measure the skills and tools, and the result files. Start at [evals/README.md](evals/README.md) |
| `docs/figures/` | Figures of the skill READMEs, with the definitions they are rendered from |
| `docs/history/` | Design notes from before v1, kept as a record. They do not describe the skills as shipped |
| `install.sh`, `.claude-plugin/` | The two ways to install |
| `tests/` | Tests of `install.sh`, run with `python3 -m unittest discover -s tests` |
| `AGENTS.md` | Rules for agents that change this repository |

## Install

**Claude Code**:

```bash
claude plugin marketplace add ZhenningLang/xiaolang-skills
claude plugin install think-brainstorm@xiaolang-skills
claude plugin install think-compare@xiaolang-skills
claude plugin install ux-walkthrough@xiaolang-skills
claude plugin install ui-theme@xiaolang-skills
claude plugin install ui-copy-restraint@xiaolang-skills
claude plugin install git-tidy@xiaolang-skills   # the /git-tidy command; the git tidy program comes from install.sh below
```

**kilo, opencode, Kimi Code, Codex, OpenClaw, Grok, Kimi desktop, Antigravity, or Claude Code without plugins**:

```bash
git clone https://github.com/ZhenningLang/xiaolang-skills.git
cd xiaolang-skills
./install.sh                    # every target below that is on this machine, tools into ~/.local/bin
./install.sh --target agents    # only ~/.agents/skills
./install.sh git-tidy           # only the git tidy program
./install.sh --uninstall        # remove
```

`install.sh` uses symlinks by default, so `git pull` updates the skills and tools in place. It never touches an existing file or folder it did not create.

Where each app reads skills, and what `install.sh` does there:

| App | Where it reads skills | What `install.sh` does |
|:---|:---|:---|
| kilo, opencode, Kimi Code, Codex, OpenClaw, Antigravity, Grok Bot | `~/.agents/skills` | Symlinks (`--target agents`) |
| Claude Code, Grok Build | `~/.claude/skills` | Symlinks (`--target claude`) |
| Kimi desktop, Kimi Work mode | its own folder under `~/Library/Application Support/kimi-desktop/` | Copies, since Kimi turns symlinks there into copies at start-up; run `./install.sh` again after `git pull` (`--target kimi-work`) |
| Kimi desktop, Claw mode | folders listed in `~/.kimi_openclaw/openclaw.json` | Adds this repository's `skills/` to `skills.load.extraDirs`; restart Kimi (`--target kimi-claw`) |

A skills folder that is itself a symlink, for example one linked to another skills repository, is skipped with a message, so nothing is written into that repository. Put `~/.local/bin` on your `PATH` so that `git tidy` is found.

**git-tidy is now a tool, not a skill.** Agents no longer start it on their own: run `git tidy plan` / `git tidy apply`, or `/git-tidy` to have an agent run it and report. If you installed the git-tidy skill with `install.sh`, remove the old links (`rm ~/.agents/skills/git-tidy ~/.claude/skills/git-tidy`, only if they point into this repository) and run `./install.sh git-tidy`.

**brainstorm is now think-brainstorm.** If you installed it before the rename: with the plugin, run `claude plugin uninstall brainstorm@xiaolang-skills` and install `think-brainstorm@xiaolang-skills`; with `install.sh`, after `git pull` remove the old links (`rm ~/.agents/skills/brainstorm ~/.claude/skills/brainstorm`, only if they point into this repository) and run `./install.sh` again.

## License

MIT
