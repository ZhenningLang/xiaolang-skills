#!/usr/bin/env bash
# Install skills and tools from this repo by symlinking them into place.
#
#   ./install.sh                      # all skills and tools, all targets
#   ./install.sh think-brainstorm     # only the named skills or tools
#   ./install.sh --target agents      # skills for kilo / opencode / Codex / OpenClaw / Antigravity / Grok Bot (~/.agents/skills)
#   ./install.sh --target claude      # skills for Claude Code and Grok Build (~/.claude/skills)
#   ./install.sh --target kimi-work   # Kimi desktop, Kimi Work mode: copies; run again after git pull
#   ./install.sh --target kimi-claw   # Kimi desktop, Claw mode: adds skills/ to ~/.kimi_openclaw/openclaw.json
#   ./install.sh --target tools       # command-line tools only (~/.local/bin, or $XDG_BIN_HOME)
#   ./install.sh --copy               # copy instead of symlink
#   ./install.sh --uninstall          # remove what this script installed
#   ./install.sh --dry-run            # print what would happen
#
# --target all covers every target above; desktop apps that are not installed are skipped.
# Existing files or folders that this script did not create are never touched.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR="$REPO_DIR/skills"
TOOLS_DIR="$REPO_DIR/tools"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
MARKER=".installed-from-xiaolang-skills"

target="all"
mode="link"
action="install"
dry_run=0
names=()

usage() { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target) target="${2:-}"; shift 2 ;;
    --copy) mode="copy"; shift ;;
    --uninstall) action="uninstall"; shift ;;
    --dry-run) dry_run=1; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    *) names+=("$1"); shift ;;
  esac
done

# Kimi desktop (Kimi Work) reads skills only from its own folder, and turns symlinks there into
# copies each time it starts, so skills go there as copies.
KIMI_WORK_DIR="$HOME/Library/Application Support/kimi-desktop/daimon-share/daimon/skills"
# Kimi desktop's Claw mode (an OpenClaw agent) skips symlinks that lead out of its skills
# folders, so it is told to scan this repository's skills/ through skills.load.extraDirs.
KIMI_CLAW_CONFIG="$HOME/.kimi_openclaw/openclaw.json"

status=0
dests=()       # folders that receive one entry per skill
dest_modes=()  # link or copy, one per folder in dests

# add_dest <folder> <mode>. A folder that is itself a symlink usually points into another
# repository (a whole skills folder linked to a dotfiles checkout); writing through it would put
# entries into that repository, so it is skipped.
add_dest() {
  if [[ -L "$1" ]]; then
    echo "skip $1: it is a symlink to $(readlink "$1"); make it a real folder to install here" >&2
    status=1; return 0
  fi
  dests+=("$1"); dest_modes+=("$2")
}

# want_host <target> <found>: add a desktop host's folder only if the host is installed.
# Naming the target when the host is missing is an error; with --target all it is skipped.
want_host() {
  if [[ "$2" -eq 1 ]]; then return 0; fi
  if [[ "$target" == "$1" ]]; then
    echo "skip $1: not found on this machine" >&2; status=1
  fi
  return 1
}

with_tools=1
case "$target" in
  all|agents|claude|kimi-work|kimi-claw|tools) ;;
  *) echo "--target must be all, agents, claude, kimi-work, kimi-claw or tools" >&2; exit 2 ;;
esac
[[ "$target" == "all" || "$target" == "tools" ]] || with_tools=0
[[ "$target" == "all" || "$target" == "agents" ]] && add_dest "$HOME/.agents/skills" "$mode"
[[ "$target" == "all" || "$target" == "claude" ]] && add_dest "$HOME/.claude/skills" "$mode"
if [[ "$target" == "all" || "$target" == "kimi-work" ]]; then
  found=0; [[ -d "$KIMI_WORK_DIR" ]] && found=1
  want_host kimi-work "$found" && add_dest "$KIMI_WORK_DIR" copy
fi
with_claw=0
if [[ "$target" == "all" || "$target" == "kimi-claw" ]]; then
  found=0; [[ -f "$KIMI_CLAW_CONFIG" ]] && found=1
  want_host kimi-claw "$found" && with_claw=1
fi

# Kimi records its own skills in this file and lays them out again at start-up.
kimi_built_in() { grep -qF "\"$1\"" "$KIMI_WORK_DIR/.daimon-managed-builtin-skills.json" 2>/dev/null; }

# A tool lives in tools/<name>/ and runs from scripts/<name with - as _>.py.
tool_entry() { echo "$TOOLS_DIR/$1/scripts/${1//-/_}.py"; }

if [[ ${#names[@]} -eq 0 ]]; then
  for d in "$SKILLS_DIR"/*/; do
    [[ -f "$d/SKILL.md" ]] && names+=("$(basename "$d")")
  done
  for d in "$TOOLS_DIR"/*/; do
    [[ -d "$d" ]] && names+=("$(basename "$d")")
  done
fi

run() {
  if [[ $dry_run -eq 1 ]]; then echo "[dry-run] $*"; else "$@"; fi
}

say() {  # say <done text> <would text>
  if [[ $dry_run -eq 1 ]]; then echo "$2"; else echo "$1"; fi
}

# place <name> <src> <dest> <marker> [mode]: link or copy src to dest, never touching what this script did not create.
place() {
  local name="$1" src="$2" dest="$3" marker="$4" how="${5:-$mode}" ours=0
  if [[ -L "$dest" && "$(readlink "$dest")" == "$src" ]]; then ours=1; fi
  if [[ -e "$dest" && ! -L "$dest" && -f "$marker" ]]; then ours=1; fi

  if [[ "$action" == "uninstall" ]]; then
    if [[ $ours -eq 1 ]]; then
      run rm -rf "$dest"
      [[ -f "$marker" ]] && run rm -f "$marker"
      say "removed $dest" "would remove $dest"
    elif [[ -e "$dest" || -L "$dest" ]]; then
      echo "left $dest: not installed by this script" >&2
    fi
    return 0
  fi

  if [[ -e "$dest" || -L "$dest" ]]; then
    if [[ $ours -eq 0 ]]; then
      echo "skip $dest: already exists and was not installed by this script" >&2
      status=1; return 0
    fi
    run rm -rf "$dest"
  fi
  run mkdir -p "$(dirname "$dest")"
  if [[ "$how" == "link" ]]; then
    run ln -s "$src" "$dest"
  else
    run cp -R "$src" "$dest"
    run touch "$marker"
  fi
  say "installed $name -> $dest ($how)" "would install $name -> $dest ($how)"
}

for name in "${names[@]}"; do
  if [[ -f "$SKILLS_DIR/$name/SKILL.md" ]]; then
    for i in ${dests[@]+"${!dests[@]}"}; do
      dest_dir="${dests[$i]}"
      if [[ "$dest_dir" == "$KIMI_WORK_DIR" ]] && kimi_built_in "$name"; then
        echo "skip $dest_dir/$name: a Kimi built-in skill has this name" >&2; continue
      fi
      place "$name" "$SKILLS_DIR/$name" "$dest_dir/$name" "$dest_dir/$name/$MARKER" "${dest_modes[$i]}"
    done
  elif [[ -d "$TOOLS_DIR/$name" ]]; then
    [[ $with_tools -eq 1 ]] || continue
    entry="$(tool_entry "$name")"
    if [[ ! -f "$entry" ]]; then
      echo "skip $name: no ${entry#"$REPO_DIR"/}" >&2; status=1; continue
    fi
    place "$name" "$entry" "$BIN_DIR/$name" "$BIN_DIR/.$name$MARKER"
  else
    echo "skip $name: no skills/$name/SKILL.md or tools/$name/" >&2; status=1
  fi
done

# claw_dirs <install|uninstall>: add this repository's skills/ to, or remove it from, the
# extraDirs list in the Kimi Claw config. Other settings and the file's permissions are kept;
# a config that is not plain JSON (OpenClaw also reads JSON5) is left alone.
claw_dirs() {
  python3 - "$1" "$KIMI_CLAW_CONFIG" "$SKILLS_DIR" "$dry_run" <<'PY'
import json, os, sys, tempfile
action, path, skills, dry_run = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1"
try:
    with open(path, encoding="utf-8") as f:
        config = json.load(f)
    dirs = config.setdefault("skills", {}).setdefault("load", {}).setdefault("extraDirs", [])
    if not isinstance(dirs, list):
        raise ValueError("skills.load.extraDirs is not a list")
except (OSError, ValueError, AttributeError) as error:
    print(f"skip {path}: cannot read it as JSON ({error}); add {skills} to skills.load.extraDirs by hand",
          file=sys.stderr)
    sys.exit(1)
if action == "install":
    if skills in dirs:
        sys.exit(0)
    dirs.append(skills)
    done, would = f"added {skills} to {path}", f"would add {skills} to {path}"
else:
    if skills not in dirs:
        sys.exit(0)
    dirs.remove(skills)
    done, would = f"removed {skills} from {path}", f"would remove {skills} from {path}"
if dry_run:
    print(would)
    sys.exit(0)
fd, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".openclaw-")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(temp, os.stat(path).st_mode & 0o7777)
    os.replace(temp, path)
except BaseException:
    os.unlink(temp)
    raise
print(done + "; restart Kimi to load the skills" if action == "install" else done)
PY
}

if [[ $with_claw -eq 1 ]]; then
  for name in "${names[@]}"; do
    if [[ -f "$SKILLS_DIR/$name/SKILL.md" ]]; then
      claw_dirs "$action" || status=1
      break
    fi
  done
fi

if [[ $with_tools -eq 1 && "$action" == "install" && ":$PATH:" != *":$BIN_DIR:"* ]]; then
  echo "note: $BIN_DIR is not on PATH; add it so that \`git tidy\` and other tools are found" >&2
fi
exit $status
