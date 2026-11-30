#!/bin/bash
# SessionStart: one always-loaded pointer line, so motion/feel work reaches agents-with-taste
# deterministically instead of depending on its description out-matching impeccable's on the skill
# menu. Injected in repos that contain UI code and in empty folders (new work); silent in
# backend-only repos and wherever the taste gate says "declined".
#
# The plugin needs impeccable. While impeccable's skill is missing for THIS tool, the same places
# also get a reminder, every session until it is installed: a line shown straight to the user
# (systemMessage) and an instruction for the model to offer the install once per session. Only the
# tool's own copy counts - a Codex copy is no use to Claude Code. Without jq no JSON can be built
# with it, so the pointer prints a fixed jq-missing answer instead.
#
# The reminder is skipped (the pointer stays) after a compact, which re-runs SessionStart inside
# the same session. Codex has its own adapter (hooks/codex_adapter.py), which sets
# TASTE_DETECTOR_HOST=codex. With no host set, PLUGIN_ROOT set and no CLAUDE_PROJECT_DIR, these
# scripts run as Codex's fallback to the Claude hooks (a manifest with an invalid hooks path), and
# there the reminder is skipped: Codex's impeccable lives in a folder this check does not read.
set -uo pipefail

INPUT="$(cat)"
P="${CLAUDE_PROJECT_DIR:-$PWD}"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
# shellcheck source=impeccable-plugin.sh
. "$(dirname "$0")/impeccable-plugin.sh"
REMIND=1
if printf '%s' "$INPUT" | grep -q '"source"[[:space:]]*:[[:space:]]*"compact"'; then REMIND=0; fi
if [ -n "${PLUGIN_ROOT:-}" ] && [ -z "${CLAUDE_PROJECT_DIR:-}" ] && [ -z "${TASTE_DETECTOR_HOST:-}" ]; then REMIND=0; fi

# Antigravity (hooks/agy_adapter.py) and Codex (hooks/codex_adapter.py) set TASTE_DETECTOR_HOST and
# have no Skill tool: a skill is loaded by reading its SKILL.md, so the line names the file.
# Claude Code's wording is unchanged.
LOAD="load the taste-detector:agents-with-taste skill"
if [ -n "${TASTE_DETECTOR_HOST:-}" ]; then
  LOAD="$LOAD by reading $ROOT/skills/agents-with-taste/SKILL.md"
fi

# grep, not jq: the gate must hold on a machine without jq too.
GATE="$P/.agents-with-taste/state.local.json"
if [ -f "$GATE" ] && grep -q '"status"[[:space:]]*:[[:space:]]*"declined"' "$GATE" 2>/dev/null; then
  exit 0
fi

PRUNE=( \( -name node_modules -o -name .git -o -name dist -o -name build -o -name .next -o -name vendor -o -name bin -o -name obj \) -prune )
if [ -z "$(find "$P" -mindepth 1 -maxdepth 1 -not -name '.*' -print -quit 2>/dev/null)" ]; then
  KIND=empty
  MSG="[taste-detector] Empty project. If this work creates UI or a game, $LOAD for every motion, feedback, or feel decision - impeccable leads the overall design."
elif [ -n "$(find "$P" -maxdepth 4 "${PRUNE[@]}" -o -type f \( -name '*.tsx' -o -name '*.jsx' -o -name '*.vue' \
    -o -name '*.svelte' -o -name '*.astro' -o -name '*.css' -o -name '*.scss' -o -name '*.html' -o -name '*.cshtml' \) \
    -print -quit 2>/dev/null)" ]; then
  KIND=web
elif [ -n "$(find "$P" -maxdepth 4 "${PRUNE[@]}" -o -type f -name '*.swift' -print -quit 2>/dev/null)" ]; then
  KIND=swift
else
  exit 0
fi
[ "$KIND" = empty ] || MSG="[taste-detector] This repo has UI code. For any motion, animation, transition, press/hover feedback, gesture, game-feel, or touch-feel decision, $LOAD before writing that code, and before naming a motion effect - impeccable decides where motion goes, its guides decide how it moves."

json_str() { local s="$1"; s="${s//\\/\\\\}"; s="${s//\"/\\\"}"; printf '"%s"' "$s"; }
if ! command -v jq >/dev/null 2>&1; then
  if [ "$REMIND" = 0 ]; then
    printf '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":%s}}\n' "$(json_str "$MSG")"
    exit 0
  fi
  USER_LINE="taste-detector: jq isn't installed, so its hooks are off. Install jq (https://jqlang.org/download/), then start a new session."
  NOTE="[taste-detector] jq is not installed on this machine, so taste-detector's hooks are off. Tell the user once, in one line, to install jq (https://jqlang.org/download/). For motion, feedback, or feel work, still $LOAD."
  printf '{"systemMessage":%s,"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":%s}}\n' \
    "$(json_str "$USER_LINE")" "$(json_str "$NOTE")"
  exit 0
fi

# Each tool counts only its own copy: Antigravity its ~/.gemini copy, Codex the project's and ~/.agents
# copies, Claude Code its project and global copies (and impeccable's Claude Code plugin, below).
case "${TASTE_DETECTOR_HOST:-}" in
  agy) COPIES=("$HOME/.gemini/config/skills/impeccable") ;;
  codex) COPIES=("$P/.agents/skills/impeccable" "$HOME/.agents/skills/impeccable") ;;
  *) COPIES=("$P/.claude/skills/impeccable" "$HOME/.claude/skills/impeccable") ;;
esac
if [ -n "${TASTE_DETECTOR_HOST:-}" ]; then AGENT="the agent"; ASK="in plain chat"
else AGENT="Claude"; ASK="with the question tool"; fi
# Codex's model put the open-ended "once this session" off (live check 2026-11-30: it answered a
# bare "hi" without asking), so Codex is told when. Claude Code and Antigravity keep their wording.
if [ "${TASTE_DETECTOR_HOST:-}" = codex ]; then WHEN="in your first reply this session, before anything else"
else WHEN="once this session"; fi
pointer_only() {
  jq -n --arg msg "$MSG" '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":$msg}}'
  exit 0
}
[ "$REMIND" = 1 ] || pointer_only
for copy in "${COPIES[@]}"; do
  [ -f "$copy/SKILL.md" ] && pointer_only
done
if [ -z "${TASTE_DETECTOR_HOST:-}" ] && [ -n "$(impeccable_plugin_dir)" ]; then pointer_only; fi

# impeccable's detector reads web files only, so a Swift-only repo is not told "design checks are off".
if [ "$KIND" = swift ]; then WHY="and taste-detector needs it."; NEED="taste-detector needs it"
else WHY="so design checks are off."; NEED="taste-detector needs it for design checks"; fi
USER_LINE="taste-detector: impeccable isn't installed, $WHY Install it with npx impeccable install --user (needs Node.js), or ask $AGENT to install it."
OFFER="[taste-detector] impeccable is not installed on this machine, and $NEED. Ask the user $WHEN, $ASK: \"impeccable is missing, and $NEED. Install it now? I'll run npx impeccable install --user -y from your home folder (needs Node.js; it takes 2-3 minutes and installs impeccable for every AI coding tool it finds on this machine).\" Options: Yes (Recommended) / Not now. On yes, run cd ~ && npx impeccable install --user -y with a timeout of at least 5 minutes (from the home folder, because with Gemini CLI or Antigravity on the machine the installer also writes a .gemini/settings.json into the folder it runs from), report the result in one line, and say its checks start from the next session; if it fails because Node.js is missing, say so and point to https://nodejs.org. On \"Not now\", don't ask again this session. Meanwhile keep applying taste-detector:agents-with-taste to motion work."
jq -n --arg user "$USER_LINE" --arg msg "$OFFER"$'\n\n'"$MSG" \
  '{"systemMessage":$user,"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":$msg}}'
