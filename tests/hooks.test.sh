#!/bin/bash
# Pipe-tests the three hook scripts against throwaway fixture projects and fake home folders.
# Every run gets fake HOMEs with a fake impeccable (or none), so the results never depend on what
# this machine has installed, and nothing touches the real ~/.claude.
# usage: tests/hooks.test.sh      (exit 0 = all pass)
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP" /tmp/claude-taste-nudge-tdtest-*' EXIT
PASS=0; FAIL=0

check() {  # check <name> <haystack> <needle|"<empty>">
  if [ "$3" = "<empty>" ]; then
    if [ -z "$2" ]; then PASS=$((PASS+1)); echo "ok   $1"; else FAIL=$((FAIL+1)); echo "FAIL $1 - expected no output, got: ${2:0:160}"; fi
  elif [[ "$2" == *"$3"* ]]; then PASS=$((PASS+1)); echo "ok   $1"
  else FAIL=$((FAIL+1)); echo "FAIL $1 - expected '$3' in: ${2:0:200}"; fi
}
refute() {  # refute <name> <haystack> <needle>: passes when the needle is absent
  if [[ "$2" == *"$3"* ]]; then FAIL=$((FAIL+1)); echo "FAIL $1 - did not expect '$3' in: ${2:0:200}"
  else PASS=$((PASS+1)); echo "ok   $1"; fi
}

# A stand-in for impeccable's CLI: `detect --json <files>` reports gradient-text for each file
# that mentions "gradient" and exits 2 on findings, as the real one does.
FAKE_IMP='#!/bin/bash
[ "$1" = detect ] || exit 0
shift; [ "$1" = --json ] && shift
out=""
for f in "$@"; do
  grep -q gradient "$f" 2>/dev/null && out="$out${out:+,}{\"antipattern\":\"gradient-text\",\"file\":\"$f\",\"line\":1}"
done
echo "[$out]"; [ -z "$out" ]'
fake_impeccable() {  # fake_impeccable <skills dir>: a fake impeccable skill (SKILL.md + CLI) in it
  mkdir -p "$1/impeccable/scripts"; printf -- '---\nname: impeccable\n---\n' > "$1/impeccable/SKILL.md"
  printf '%s\n' "$FAKE_IMP" > "$1/impeccable/scripts/impeccable"; chmod +x "$1/impeccable/scripts/impeccable"
}
H_NONE="$TMP/home-none"; mkdir -p "$H_NONE"                             # no impeccable anywhere
H_CLAUDE="$TMP/home-claude"; fake_impeccable "$H_CLAUDE/.claude/skills"  # Claude Code's copy, no global hooks
H_CODEX="$TMP/home-codex"; fake_impeccable "$H_CODEX/.agents/skills"     # only the Codex copy
H_AGY="$TMP/home-agy"; fake_impeccable "$H_AGY/.gemini/config/skills"    # only Antigravity's copy
H_GLOBAL="$TMP/home-global"; fake_impeccable "$H_GLOBAL/.claude/skills"  # Claude copy + impeccable's global hooks
printf '{"hooks":{"PostToolUse":[{"matcher":"Edit|Write","hooks":[{"type":"command","command":"[ ! -f %s ] || %s hook"}]}]}}\n' \
  "$H_GLOBAL/.claude/skills/impeccable/scripts/impeccable" "$H_GLOBAL/.claude/skills/impeccable/scripts/impeccable" \
  > "$H_GLOBAL/.claude/settings.json"
H_PLUGIN="$TMP/home-plugin"                                              # impeccable as a Claude Code plugin
PLUG="$H_PLUGIN/.claude/plugins/cache/impeccable/impeccable/4.12.0"; fake_impeccable "$PLUG/skills"
printf '{"version":2,"plugins":{"impeccable@impeccable":[{"scope":"user","installPath":"%s","version":"4.12.0"}]}}\n' "$PLUG" \
  > "$H_PLUGIN/.claude/plugins/installed_plugins.json"

# HOOK_HOME picks the fake home (default: Claude Code's copy installed); HOOK_HOST=agy words it for Antigravity.
pointer() { echo "${HOOK_PAYLOAD:-{\}}" | HOME="${HOOK_HOME:-$H_CLAUDE}" TASTE_DETECTOR_HOST="${HOOK_HOST:-}" CLAUDE_PROJECT_DIR="$1" "$ROOT/hooks/session-pointer.sh"; }
nudge() {  # nudge <project> <file> <session>
  echo "{\"session_id\":\"tdtest-$3\",\"tool_input\":{\"file_path\":\"$2\"}}" \
    | HOME="${HOOK_HOME:-$H_CLAUDE}" CLAUDE_PROJECT_DIR="$1" CLAUDE_PLUGIN_ROOT="$ROOT" "$ROOT/hooks/taste-nudge.sh"
}
wire() { HOME="${HOOK_HOME:-$H_CLAUDE}" "$ROOT/hooks/wire-impeccable.sh" "$@"; }
user_line() { jq -r '.systemMessage // empty' 2>/dev/null; }
context() { jq -r '.hookSpecificOutput.additionalContext // empty' 2>/dev/null; }
decline() { mkdir -p "$1/.agents-with-taste"; echo '{"status":"declined"}' > "$1/.agents-with-taste/state.local.json"; }

# --- session-pointer.sh
mkdir -p "$TMP/empty" "$TMP/ui/app" "$TMP/backend" "$TMP/ui-declined/app" "$TMP/swiftonly/Sources"
touch "$TMP/ui/app/page.tsx" "$TMP/backend/main.py" "$TMP/ui-declined/app/page.tsx" "$TMP/swiftonly/Sources/App.swift"
decline "$TMP/ui-declined"
check "pointer: empty folder gets the new-project line" "$(pointer "$TMP/empty")" "Empty project"
check "pointer: UI repo gets the pointer" "$(pointer "$TMP/ui")" "This repo has UI code"
check "pointer: a Swift-only repo gets the pointer" "$(pointer "$TMP/swiftonly")" "This repo has UI code"
check "pointer: backend-only repo stays silent" "$(pointer "$TMP/backend")" "<empty>"
check "pointer: declined repo stays silent" "$(pointer "$TMP/ui-declined")" "<empty>"

# The reminder while impeccable is missing for this tool: a line for the user + the install offer.
OUT="$(HOOK_HOME="$H_NONE" pointer "$TMP/ui")"
check "reminder: the user sees that impeccable is missing" "$(user_line <<<"$OUT")" "taste-detector: impeccable isn't installed, so design checks are off. Install it with npx impeccable install --user (needs Node.js), or ask Claude to install it."
check "reminder: the model is told to offer the install with the question tool" "$(context <<<"$OUT")" "Ask the user once this session, with the question tool"
check "reminder: the offer runs the installer without prompts" "$(context <<<"$OUT")" "npx impeccable install --user -y"
check "reminder: the pointer still follows" "$(context <<<"$OUT")" "This repo has UI code"
check "reminder: an empty folder gets it too" "$(HOOK_HOME="$H_NONE" pointer "$TMP/empty" | user_line)" "impeccable isn't installed"
OUT="$(HOOK_HOME="$H_NONE" pointer "$TMP/swiftonly" | user_line)"
check "reminder: a Swift-only repo gets the Swift wording" "$OUT" "impeccable isn't installed, and taste-detector needs it."
refute "reminder: a Swift-only repo is not told design checks are off" "$OUT" "design checks are off"
check "reminder: a declined repo stays silent" "$(HOOK_HOME="$H_NONE" pointer "$TMP/ui-declined")" "<empty>"
check "reminder: a backend-only repo stays silent" "$(HOOK_HOME="$H_NONE" pointer "$TMP/backend")" "<empty>"
OUT="$(pointer "$TMP/ui")"
check "reminder: none when Claude Code's copy is installed" "$(user_line <<<"$OUT")" "<empty>"
refute "reminder: no install offer when Claude Code's copy is installed" "$OUT" "is not installed"
mkdir -p "$TMP/ui-local/app" && touch "$TMP/ui-local/app/page.tsx" && fake_impeccable "$TMP/ui-local/.claude/skills"
check "reminder: a project-local copy counts" "$(HOOK_HOME="$H_NONE" pointer "$TMP/ui-local" | user_line)" "<empty>"
H_STALE="$TMP/home-stale"; mkdir -p "$H_STALE/.claude/plugins"
printf '{"version":2,"plugins":{"impeccable@impeccable":[{"installPath":"%s/gone"}],"other@x":[{"installPath":"%s"}]}}\n' "$H_STALE" "$PLUG" \
  > "$H_STALE/.claude/plugins/installed_plugins.json"
check "reminder: a plugin entry whose folder is gone does not count" "$(HOOK_HOME="$H_STALE" pointer "$TMP/ui" | user_line)" "impeccable isn't installed"
check "reminder: impeccable installed as a Claude Code plugin counts" "$(HOOK_HOME="$H_PLUGIN" pointer "$TMP/ui" | user_line)" "<empty>"
OUT="$(HOOK_PAYLOAD='{"source":"compact"}' HOOK_HOME="$H_NONE" pointer "$TMP/ui")"
check "reminder: not repeated after a compact (once per session)" "$(user_line <<<"$OUT")" "<empty>"
check "reminder: the pointer still follows a compact" "$(context <<<"$OUT")" "This repo has UI code"
refute "reminder: no install offer after a compact" "$OUT" "is not installed"
check "reminder: a fresh start gets it" "$(HOOK_PAYLOAD='{"source":"startup"}' HOOK_HOME="$H_NONE" pointer "$TMP/ui" | user_line)" "impeccable isn't installed"
# Codex loads hooks/hooks.json when a plugin has no Codex manifest (until 1.3.0); it sets PLUGIN_ROOT
# and no CLAUDE_PROJECT_DIR. Its copy lives elsewhere, so the reminder could never clear there.
OUT="$(cd "$TMP/ui" && echo '{}' | env -u CLAUDE_PROJECT_DIR HOME="$H_NONE" PLUGIN_ROOT="$ROOT" CLAUDE_PLUGIN_ROOT="$ROOT" "$ROOT/hooks/session-pointer.sh")"
check "reminder: none under Codex's fallback to the Claude hooks" "$(user_line <<<"$OUT")" "<empty>"
check "reminder: Codex's fallback still gets the pointer" "$(context <<<"$OUT")" "This repo has UI code"
check "reminder: a Codex-only copy does not silence Claude Code" "$(HOOK_HOME="$H_CODEX" pointer "$TMP/ui" | user_line)" "impeccable isn't installed"
# Antigravity: its own copy counts, the wording says "the agent" and asks in plain chat.
OUT="$(HOOK_HOST=agy HOOK_HOME="$H_NONE" pointer "$TMP/ui")"
check "reminder (agy): the user line names the agent" "$(user_line <<<"$OUT")" "or ask the agent to install it."
check "reminder (agy): the offer is asked in plain chat" "$(context <<<"$OUT")" "Ask the user once this session, in plain chat"
refute "reminder (agy): no question tool" "$OUT" "question tool"
check "reminder (agy): Antigravity's own copy silences it" "$(HOOK_HOST=agy HOOK_HOME="$H_AGY" pointer "$TMP/ui" | user_line)" "<empty>"
check "reminder (agy): Claude Code's copy does not count" "$(HOOK_HOST=agy HOOK_HOME="$H_CLAUDE" pointer "$TMP/ui" | user_line)" "impeccable isn't installed"

# Without jq the hooks cannot build their answers: the pointer says so in plain JSON, the nudge stays silent.
mkdir -p "$TMP/nojq"
for tool in bash cat find dirname grep basename touch head sed tr env; do
  src="$(command -v "$tool")" && ln -s "$src" "$TMP/nojq/$tool"
done
OUT="$(echo '{}' | HOME="$H_CLAUDE" CLAUDE_PROJECT_DIR="$TMP/ui" PATH="$TMP/nojq" "$TMP/nojq/bash" "$ROOT/hooks/session-pointer.sh")"
check "no jq: the user is told jq is missing" "$(user_line <<<"$OUT")" "taste-detector: jq isn't installed, so its hooks are off."
check "no jq: the model is told too" "$(context <<<"$OUT")" "jq is not installed on this machine"
check "no jq: a declined repo stays silent" "$(echo '{}' | HOME="$H_CLAUDE" CLAUDE_PROJECT_DIR="$TMP/ui-declined" PATH="$TMP/nojq" "$TMP/nojq/bash" "$ROOT/hooks/session-pointer.sh")" "<empty>"
check "no jq: a backend-only repo stays silent" "$(echo '{}' | HOME="$H_CLAUDE" CLAUDE_PROJECT_DIR="$TMP/backend" PATH="$TMP/nojq" "$TMP/nojq/bash" "$ROOT/hooks/session-pointer.sh")" "<empty>"
check "no jq: the nudge stays silent" "$(echo '{"session_id":"tdtest-nojq","tool_input":{"file_path":"'"$TMP/ui/app/page.tsx"'"}}' | HOME="$H_CLAUDE" CLAUDE_PROJECT_DIR="$TMP/ui" PATH="$TMP/nojq" "$TMP/nojq/bash" "$ROOT/hooks/taste-nudge.sh" 2>/dev/null)" "<empty>"

# --- taste-nudge.sh
mkdir -p "$TMP/fresh/app"; echo 'export default 1' > "$TMP/fresh/app/page.tsx"
check "nudge: non-UI file is ignored" "$(nudge "$TMP/fresh" "$TMP/fresh/lib.ts" a)" "<empty>"
OUT="$(nudge "$TMP/fresh" "$TMP/fresh/app/page.tsx" b)"
check "nudge: unwired + undecided starts the first-edit flow" "$OUT" "First UI edit in this project"
check "nudge: first-edit flow names the wire script" "$OUT" "hooks/wire-impeccable.sh"
check "nudge: fires once per session" "$(nudge "$TMP/fresh" "$TMP/fresh/app/page.tsx" b)" "<empty>"
decline "$TMP/ui-declined"
check "nudge: declined project stays silent" "$(nudge "$TMP/ui-declined" "$TMP/ui-declined/app/page.tsx" c)" "<empty>"
mkdir -p "$TMP/consented/app/.." "$TMP/consented/.agents-with-taste"; echo '{"status":"consented"}' > "$TMP/consented/.agents-with-taste/state.local.json"
echo 'export default 1' > "$TMP/consented/app/page.tsx"
check "nudge: consented-but-unwired skips the question" "$(nudge "$TMP/consented" "$TMP/consented/app/page.tsx" d)" "UI file edited"

# The setup question only where it can succeed and is still needed.
OUT="$(HOOK_HOME="$H_NONE" nudge "$TMP/fresh" "$TMP/fresh/app/page.tsx" k)"
refute "nudge: no setup question while impeccable is missing" "$OUT" "First UI edit in this project"
check "nudge: impeccable missing gives the plain nudge" "$OUT" "UI file edited"
OUT="$(HOOK_HOME="$H_GLOBAL" nudge "$TMP/fresh" "$TMP/fresh/app/page.tsx" l)"
refute "nudge: no setup question when impeccable's hooks are global" "$OUT" "First UI edit in this project"
check "nudge: globally wired gives the plain nudge" "$OUT" "UI file edited"
mkdir -p "$TMP/codexscan/app" && echo '.t { background: linear-gradient(45deg,#f0f,#0ff); }' > "$TMP/codexscan/app/a.css"
OUT="$(HOOK_HOME="$H_CODEX" nudge "$TMP/codexscan" "$TMP/codexscan/app/a.css" m)"
check "nudge: the scan falls back to the Codex copy" "$OUT" "impeccable flagged gradient-text in a.css"
refute "nudge: a Codex-only copy starts no setup question" "$OUT" "First UI edit in this project"
OUT="$(HOOK_HOME="$H_PLUGIN" nudge "$TMP/codexscan" "$TMP/codexscan/app/a.css" n)"
check "nudge: the scan finds impeccable's Claude Code plugin" "$OUT" "impeccable flagged gradient-text in a.css"
refute "nudge: the plugin's hooks count as wired" "$OUT" "First UI edit in this project"
H_BOTH="$TMP/home-both"; fake_impeccable "$H_BOTH/.claude/skills"; mkdir -p "$H_BOTH/.claude/plugins"
cp "$H_PLUGIN/.claude/plugins/installed_plugins.json" "$H_BOTH/.claude/plugins/"  # plugin + a wireable copy
refute "nudge: the plugin's hooks count as wired even beside a wireable copy" "$(HOOK_HOME="$H_BOTH" nudge "$TMP/fresh" "$TMP/fresh/app/page.tsx" o)" "First UI edit in this project"

# Swift: its own nudge and marker, no detector, no setup question (fresh = unwired + undecided).
mkdir -p "$TMP/mac/Sources" && echo 'struct A {}' > "$TMP/mac/Sources/A.swift" && echo 'export default 1' > "$TMP/mac/page.tsx"
OUT="$(nudge "$TMP/mac" "$TMP/mac/Sources/A.swift" g)"
check "nudge: a Swift edit names write-swift" "$OUT" "write-swift for the Swift code itself"
check "nudge: a Swift edit names apple-design for motion" "$OUT" "apple-design when the change animates"
refute "nudge: a Swift edit never starts the first-edit setup" "$OUT" "wire-impeccable"
refute "nudge: a Swift edit claims no scan result" "$OUT" "came back clean"
check "nudge: the Swift nudge fires once per session" "$(nudge "$TMP/mac" "$TMP/mac/Sources/A.swift" g)" "<empty>"
check "nudge: a Swift edit leaves the web nudge for the same session" "$(nudge "$TMP/mac" "$TMP/mac/page.tsx" g)" "First UI edit in this project"
check "nudge: after a web edit the Swift nudge still fires" "$(nudge "$TMP/mac" "$TMP/mac/page.tsx" i >/dev/null; nudge "$TMP/mac" "$TMP/mac/Sources/A.swift" i)" "Swift file edited (A.swift)"
mkdir -p "$TMP/mac-declined" && echo 'struct A {}' > "$TMP/mac-declined/A.swift" && decline "$TMP/mac-declined"
check "nudge: a declined project gets no Swift nudge" "$(nudge "$TMP/mac-declined" "$TMP/mac-declined/A.swift" j)" "<empty>"

# --- wire-impeccable.sh (against the fake Claude Code copy in $H_CLAUDE)
mkdir -p "$TMP/wire/.claude" && git -C "$TMP/wire" init -q
echo '{"hooks":{"PostToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo keep-me"}]}]}}' > "$TMP/wire/.claude/settings.local.json"
OUT="$(wire "$TMP/wire")"
check "wire: links the global install" "$OUT" "linked .claude/skills/impeccable"
check "wire: registers both hooks" "$OUT" "PostToolUse + Stop"
check "wire: gitignores the link" "$(cat "$TMP/wire/.gitignore")" "/.claude/skills/impeccable"
check "wire: keeps unrelated existing hooks" "$(cat "$TMP/wire/.claude/settings.local.json")" "keep-me"
OUT="$(wire "$TMP/wire")"
check "wire: second run is idempotent" "$OUT" "already registered"
check "wire: no duplicate gitignore lines" "$(grep -c impeccable "$TMP/wire/.gitignore")" "1"

printf '.t { background: linear-gradient(45deg,#f0f,#0ff); -webkit-background-clip: text; color: transparent; }\n' > "$TMP/wire/bad.css"
check "nudge: wired project names impeccable's finding" "$(nudge "$TMP/wire" "$TMP/wire/bad.css" e)" "gradient-text"
echo '.ok { color: #111; }' > "$TMP/wire/ok.css"
check "nudge: wired + clean gives the conditional pointer" "$(nudge "$TMP/wire" "$TMP/wire/ok.css" f)" "text- or layout-only changes need nothing further"
mkdir -p "$TMP/wire2" && git -C "$TMP/wire2" init -q
printf '.t { background: linear-gradient(45deg,#f0f,#0ff); -webkit-background-clip: text; color: transparent; }\n' > "$TMP/wire2/first.css"
check "wire: re-checks the files it is given" "$(wire "$TMP/wire2" "$TMP/wire2/first.css")" "re-checked 1 file(s): gradient-text"
echo '.ok { color: #111; }' > "$TMP/wire2/clean.css"
check "wire: reports a clean re-check" "$(wire "$TMP/wire2" "$TMP/wire2/clean.css")" "re-checked 1 file(s): clean"
mkdir -p "$TMP/nogit"
check "wire: outside git it leaves version control alone" "$(wire "$TMP/nogit")" "not a git repo"
check "wire: outside git it writes no .gitignore" "$([ -e "$TMP/nogit/.gitignore" ] && echo present)" "<empty>"
check "wire: without impeccable it wires nothing and names the install" "$(HOOK_HOME="$H_NONE" wire "$TMP/nogit")" "npx impeccable install --user"

# impeccable's installer now registers its hooks for every project: wiring them again would double them.
mkdir -p "$TMP/wire3" && git -C "$TMP/wire3" init -q && echo '.t { background: linear-gradient(1deg,#000,#fff); }' > "$TMP/wire3/a.css"
OUT="$(HOOK_HOME="$H_GLOBAL" wire "$TMP/wire3" "$TMP/wire3/a.css")"
check "wire: global hooks are named instead of wiring again" "$OUT" "already registered for every project"
check "wire: global hooks still re-check the files" "$OUT" "re-checked 1 file(s): gradient-text"
check "wire: global hooks add no project hooks" "$([ -e "$TMP/wire3/.claude/settings.local.json" ] && echo present)" "<empty>"
check "wire: global hooks add no project link" "$([ -e "$TMP/wire3/.claude/skills/impeccable" ] && echo present)" "<empty>"

# impeccable's Claude Code plugin runs its hooks for every project: nothing to wire, nothing to install.
mkdir -p "$TMP/wire4" && git -C "$TMP/wire4" init -q && echo '.t { background: linear-gradient(1deg,#000,#fff); }' > "$TMP/wire4/a.css"
OUT="$(HOOK_HOME="$H_PLUGIN" wire "$TMP/wire4" "$TMP/wire4/a.css")"
check "wire: the plugin is named instead of wiring or installing" "$OUT" "impeccable's Claude Code plugin already runs its hooks for every project"
refute "wire: the plugin gets no install line" "$OUT" "npx impeccable install"
check "wire: the plugin's copy re-checks the files" "$OUT" "re-checked 1 file(s): gradient-text"
check "wire: the plugin adds no project link" "$([ -e "$TMP/wire4/.claude/skills/impeccable" ] && echo present)" "<empty>"

echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
