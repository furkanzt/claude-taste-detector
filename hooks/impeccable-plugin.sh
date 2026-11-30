#!/bin/bash
# Sourced by the hook scripts, never run on its own.
#
# impeccable can also be installed as a Claude Code plugin (/plugin marketplace add
# pbakaus/impeccable). Its skill then lives in the plugin's install path, not in ~/.claude/skills,
# and the plugin's own hooks run impeccable for every project - so it counts as installed and as
# wired. The plugin's hooks call its CLI with `sh`, so the file may lack the execute bit.

impeccable_plugin_dir() {  # print the install path of an installed impeccable plugin, or nothing
  local list="$HOME/.claude/plugins/installed_plugins.json" dir
  { [ -f "$list" ] && command -v jq >/dev/null 2>&1; } || return 0
  while IFS= read -r dir; do
    if [ -n "$dir" ] && [ -f "$dir/skills/impeccable/SKILL.md" ]; then
      printf '%s\n' "$dir"
      return 0
    fi
  done < <(jq -r '.plugins // {} | to_entries[] | select(.key | startswith("impeccable@")) | .value[]?.installPath // empty' "$list" 2>/dev/null)
  return 0
}

impeccable_cli() {  # impeccable_cli <cli path> <args...>: run impeccable's CLI, with sh when not executable
  local cli="$1"
  shift
  if [ -x "$cli" ]; then "$cli" "$@"; else sh "$cli" "$@"; fi
}
