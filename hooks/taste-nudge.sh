#!/bin/bash
# PostToolUse[Edit|Write], once per session for each kind of file: the first web UI edit and the
# first Swift edit, each with its own marker. Three jobs:
#
# 1. First UI edit in a project where impeccable's own auto-check isn't wired (neither for the
#    project nor globally, where impeccable's current installer registers it), Claude Code's copy of
#    impeccable is installed, and the taste gate is undecided: point Claude at
#    reference/first-ui-edit.md, which asks the user ONCE and, on yes,
#    wires impeccable (hooks/wire-impeccable.sh), re-checks the change just made, and applies
#    agents-with-taste to it - so the first edit is covered, not only the ones after it.
# 2. Any other first web UI edit: a finding-aware nudge toward agents-with-taste. It runs
#    impeccable's detector on the just-edited file itself (not impeccable's cache - reading another
#    hook's cache would race whichever hook the harness runs second) and names the guide that fits
#    what it found.
# 3. First Swift edit (its own once-per-session marker): names the guides for Swift and SwiftUI
#    motion. No detector run and no setup question - impeccable's detector reads web files, not Swift.
#
# Registered globally by this plugin, so it cannot assume impeccable exists for this project: the
# detector lookup falls back project-local -> Claude Code's global copy -> impeccable's Claude Code
# plugin -> the Codex copy in ~/.agents/skills -> PATH -> none. Any copy can scan; only Claude Code's copy can be wired, so a
# missing one skips the setup question (the session-start reminder offers the install instead).
# A hook can only inject context; loading the skill stays Claude's call.
set -euo pipefail

INPUT="$(cat)"
FILE="$(echo "$INPUT" | jq -r '.tool_input.file_path // .tool_response.filePath // empty' 2>/dev/null || true)"
SESSION="$(echo "$INPUT" | jq -r '.session_id // "unknown"' 2>/dev/null || true)"
PROJECT="${CLAUDE_PROJECT_DIR:-$PWD}"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
# shellcheck source=impeccable-plugin.sh
. "$(dirname "$0")/impeccable-plugin.sh"

[ -z "$FILE" ] && exit 0

KIND=web
case "$FILE" in
  *.tsx|*.jsx|*.vue|*.svelte|*.astro|*.css|*.scss|*.sass|*.less|*.html) ;;
  *.swift) KIND=swift ;;
  *) exit 0 ;;
esac

# Swift has its own once-per-session marker, so in a project with both kinds a Swift edit never
# uses up the web nudge (or the reverse).
SENTINEL="/tmp/claude-taste-nudge-${SESSION}"
[ "$KIND" = swift ] && SENTINEL="${SENTINEL}-swift"
[ -f "$SENTINEL" ] && exit 0
touch "$SENTINEL"

# Taste is on by default; only an explicit "declined" silences it.
STATUS=""
GATE="$PROJECT/.agents-with-taste/state.local.json"
[ -f "$GATE" ] && STATUS="$(jq -r '.status // empty' "$GATE" 2>/dev/null || true)"
[ "$STATUS" = "declined" ] && exit 0

# Antigravity (hooks/agy_adapter.py) and Codex (hooks/codex_adapter.py) set TASTE_DETECTOR_HOST and
# pass the impeccable they resolved in TASTE_DETECTOR_IMPECCABLE (empty = not installed): Antigravity's
# global copy lives under ~/.gemini, Codex's under ~/.agents. Claude Code sets neither, so its lookup below is unchanged.
HOST="${TASTE_DETECTOR_HOST:-}"
SKILL="taste-detector:agents-with-taste"
[ -n "$HOST" ] && SKILL="$SKILL (load it by reading $ROOT/skills/agents-with-taste/SKILL.md)"

# Swift: impeccable's detector reads web files, not Swift (on a .swift file it always answers []), and
# the first-edit setup wires that same web detector, so neither runs here. No guide is written for
# SwiftUI; apple-design carries the motion rules (its examples are web code), write-swift the code.
if [ "$KIND" = swift ]; then
  MSG="[taste-detector] Swift file edited ($(basename "$FILE")). Load $SKILL now and check this change against its guides before your next Swift edit: apple-design when the change animates, springs, transitions, or responds to a gesture (its examples are web code; carry its rules over to SwiftUI), and write-swift for the Swift code itself. impeccable's detector reads web files, not Swift, so this file was not scanned."
  jq -n --arg msg "$MSG" '{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":$msg}}'
  exit 0
fi

IMPECCABLE=""
PLUGIN_DIR=""
if [ -n "${TASTE_DETECTOR_IMPECCABLE+set}" ]; then
  [ -x "$TASTE_DETECTOR_IMPECCABLE" ] && IMPECCABLE="$TASTE_DETECTOR_IMPECCABLE"
else
  PLUGIN_DIR="$(impeccable_plugin_dir)"
  CANDIDATES=("$PROJECT/.claude/skills/impeccable/scripts/impeccable" "$HOME/.claude/skills/impeccable/scripts/impeccable")
  [ -n "$PLUGIN_DIR" ] && CANDIDATES+=("$PLUGIN_DIR/skills/impeccable/scripts/impeccable")
  CANDIDATES+=("$HOME/.agents/skills/impeccable/scripts/impeccable")
  for candidate in "${CANDIDATES[@]}"; do
    # The plugin's CLI may lack the execute bit (its own hooks run it with sh): -f, run via impeccable_cli.
    if [ -x "$candidate" ] || { [ -f "$candidate" ] && [ "$candidate" = "$PLUGIN_DIR/skills/impeccable/scripts/impeccable" ]; }; then
      IMPECCABLE="$candidate"
      break
    fi
  done
  if [ -z "$IMPECCABLE" ] && command -v impeccable >/dev/null 2>&1; then
    IMPECCABLE="$(command -v impeccable)"
  fi
fi

# "Wired" = impeccable's own hook is registered for this project, not merely installed somewhere:
# in the project's settings (wire-impeccable.sh, older installs), or in the user settings, where
# `npx impeccable install --user` now registers it for every project. Wiring it again would run it twice.
WIRED=0
if [ -x "$PROJECT/.claude/skills/impeccable/scripts/impeccable" ] \
  && grep -q 'skills/impeccable/scripts/impeccable' "$PROJECT/.claude/settings.local.json" "$PROJECT/.claude/settings.json" 2>/dev/null; then
  WIRED=1
elif grep -q 'skills/impeccable/scripts/impeccable' "$HOME/.claude/settings.json" "$HOME/.claude/settings.local.json" 2>/dev/null; then
  WIRED=1
elif [ -n "$PLUGIN_DIR" ]; then
  WIRED=1  # impeccable's Claude Code plugin runs its hooks for every project
fi
# The setup links Claude Code's global copy into the project, so without it the setup cannot succeed.
CAN_WIRE=0
[ -x "$HOME/.claude/skills/impeccable/scripts/impeccable" ] && CAN_WIRE=1

FINDINGS="[]"
if [ -n "$IMPECCABLE" ] && [ -f "$FILE" ]; then
  # `detect` exits 2 (not 0) when it finds real issues - a meaningful result, with the JSON still
  # on stdout. `|| true` OUTSIDE the substitution keeps that stdout; `|| echo "[]"` inside it would
  # concatenate both branches into garbage.
  FINDINGS="$(impeccable_cli "$IMPECCABLE" detect --json "$FILE" 2>/dev/null)" || true
  echo "$FINDINGS" | jq -e . >/dev/null 2>&1 || FINDINGS="[]"
fi

# Loose keyword match on antipattern ids - impeccable's rule set can grow, and a substring match on
# the motion-shaped ones survives new ids that a hardcoded list would silently miss.
MOTION_RE='bounce|easing|animat|motion|transition|spring'
MOTION_IDS="$(echo "$FINDINGS" | jq -r --arg re "$MOTION_RE" '[.[] | select(.antipattern | test($re; "i")) | .antipattern] | unique | join(", ")' 2>/dev/null || true)"
ALL_IDS="$(echo "$FINDINGS" | jq -r '[.[] | .antipattern] | unique | join(", ")' 2>/dev/null || true)"
NAME="$(basename "$FILE")"

# The setup branch wires impeccable's Claude Code hooks into .claude/ - never from Antigravity or
# Codex, where it would wire the wrong tool and write Claude files into the project.
if [ -z "$HOST" ] && [ "$WIRED" = 0 ] && [ "$CAN_WIRE" = 1 ] && [ -z "$STATUS" ]; then
  if [ -n "$ALL_IDS" ]; then SCAN=" impeccable's scan of $NAME found: $ALL_IDS."
  else SCAN=" impeccable's scan of $NAME came back clean."
  fi
  MSG="[taste-detector] First UI edit in this project, and impeccable's auto-check isn't set up here.$SCAN Before your next step, follow $ROOT/skills/agents-with-taste/reference/first-ui-edit.md: ask the user once; on yes run \"$ROOT/hooks/wire-impeccable.sh\" \"$PROJECT\" \"$FILE\" <every other UI file changed this session> - it wires impeccable and re-checks those files - then triage what it reports and apply taste-detector:agents-with-taste to that same change."
elif [ -n "$MOTION_IDS" ]; then
  MSG="[taste-detector] impeccable flagged motion issues in $NAME ($MOTION_IDS). Load $SKILL now and fix them with its animate and emil-design-eng guides before continuing."
elif [ -n "$ALL_IDS" ]; then
  MSG="[taste-detector] impeccable flagged $ALL_IDS in $NAME. If any of them touch press/hover feedback, transitions, or feel, load $SKILL (emil-design-eng guide) while fixing them."
else
  MSG="[taste-detector] UI file edited. If this change adds or alters motion, press/hover feedback, transitions, or game feel, load $SKILL before your next edit; text- or layout-only changes need nothing further."
fi

jq -n --arg msg "$MSG" '{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":$msg}}'
