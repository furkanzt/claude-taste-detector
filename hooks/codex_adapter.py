"""Codex adapter for the taste-detector hooks.

Contract
--------
Codex runs the hooks named in .codex-plugin/plugin.json ("hooks": hooks/codex-hooks.json), which
point every hook at this file:

    python3 "${PLUGIN_ROOT}/hooks/codex_adapter.py" session-pointer.sh   (SessionStart)
    python3 "${PLUGIN_ROOT}/hooks/codex_adapter.py" taste-nudge.sh       (PostToolUse, apply_patch)

The adapter reads Codex's JSON payload on stdin, rebuilds the Claude Code payload the hook scripts
expect, runs the named script and answers in Codex's shape: {"systemMessage"?, "hookSpecificOutput"}.
Codex has no file_path in its payload: the edited files are read from the apply_patch text. It
ALWAYS exits 0. Bad JSON, a hook name that is not one of the scripts beside it, a missing cwd, a
bad session id, a crash or a script that runs past HOOK_TIMEOUT_SECONDS all answer with silence
(empty stdout), which Codex treats as no effect. The inner budgets stay below every timeout in
hooks/codex-hooks.json, so Codex never kills the adapter first. The adapter never blocks.

Environment for the scripts: the project is the git root of the payload cwd (the cwd itself outside
git), CLAUDE_PROJECT_DIR is set to it, CLAUDE_PLUGIN_ROOT to this plugin's root, and
TASTE_DETECTOR_HOST=codex makes the scripts word the skill load for Codex (read the skill's SKILL.md;
there is no Skill tool). Under it the scripts never take their Claude-only setup branch, and the
Codex hooks file has no impeccable check of its own: impeccable's installer registers its Codex
hooks for every project. The adapter resolves impeccable's CLI for the scan (the project's and
~/.agents copies first, then Claude Code's and Antigravity's copies, then PATH) and passes it as
TASTE_DETECTOR_IMPECCABLE, empty when none. PLUGIN_ROOT and PLUGIN_DATA, which Codex sets, pass
through unchanged.

Only the apply_patch tool call is seen: a patch run through the shell tool, or a file written by a
shell command, fires no PostToolUse in Codex. Only web UI files are scanned; a Swift file gets its
own nudge without a scan, as in Claude Code.

Why no SessionStart dedup: Codex runs SessionStart once per thread and not for subagents, so each
session gets the pointer, and the scripts decide on their own whether to add the reminder.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

# The helpers live beside this file. Put its folder on sys.path explicitly: PYTHONSAFEPATH=1 (or
# python3 -P), which a user may set in their shell, leaves it out, and the import would fail before
# main()'s safety net, breaking the always-exits-0 contract. No bytecode cache either: a hook should
# write nothing, and Apple's system Python would put one under ~/Library/Caches (others in hooks/).
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agy_adapter import extract_output, run_bounded  # noqa: E402

HOOKS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = HOOKS_DIR.parent
HOOK_NAMES = ("session-pointer.sh", "taste-nudge.sh")
HOST = "codex"
TOOL_NAME = "apply_patch"
HOOK_TIMEOUT_SECONDS = 8   # one hook script; plus GIT_TIMEOUT_SECONDS, below every hooks-file timeout
GIT_TIMEOUT_SECONDS = 2    # finding the project root
PATCH_BEGIN = "*** Begin Patch"
# A file header is a line that starts with the marker in column 0. Hunk lines start with +, - or a
# space, so text that looks like a header inside a hunk never matches.
PATCH_HEADER_RE = re.compile(r"^\*\*\* (Add File|Update File|Delete File|Move to): (.+)$")
IMPECCABLE_REL = Path("skills") / "impeccable" / "scripts" / "impeccable"
# The web UI files impeccable's detector reads: the same list taste-nudge.sh reacts to. A .swift
# file gets the Swift nudge, with no scan.
UI_SUFFIXES = (".tsx", ".jsx", ".vue", ".svelte", ".astro", ".css", ".scss", ".sass", ".less",
               ".html")


def patch_paths(command, cwd: str) -> list[str]:
    """The files a patch leaves on disk: Add File, Update File, and the Move to destination of an
    Update File (the source is gone). Delete File is skipped. Absolute paths, in patch order, each
    once. A relative path resolves against cwd. Anything that is not a patch gives []."""
    if isinstance(command, list):
        command = next((item for item in command if isinstance(item, str) and PATCH_BEGIN in item),
                       "")
    if not isinstance(command, str) or PATCH_BEGIN not in command:
        return []
    headers = []
    for line in command.splitlines():
        match = PATCH_HEADER_RE.match(line.rstrip())
        if match:
            headers.append((match.group(1), match.group(2).strip()))
    paths = []
    for index, (kind, path) in enumerate(headers):
        if kind == "Delete File":
            continue
        if kind == "Update File" and index + 1 < len(headers) and headers[index + 1][0] == "Move to":
            continue  # the destination of the move is listed next
        if path:
            paths.append(os.path.normpath(os.path.join(cwd, path)))
    return list(dict.fromkeys(paths))


def valid_session(session) -> bool:
    """A session id that can name a marker file: a non-empty string without path separators."""
    return isinstance(session, str) and bool(session) and not any(
        bad in session for bad in ("/", "\\", ".."))


def project_dir(cwd: str) -> str:
    """The git root of cwd, or cwd itself outside git."""
    result = run_bounded(["git", "-C", cwd, "rev-parse", "--show-toplevel"], "", dict(os.environ),
                         cwd, GIT_TIMEOUT_SECONDS)
    if result and result[0] == 0 and result[1].strip():
        return result[1].strip()
    return cwd


def find_impeccable(project: str) -> str | None:
    """impeccable's CLI for the scan: the project's and the Codex copy (~/.agents) first, then Claude
    Code's copies, Antigravity's copy, then PATH. None when it is not installed."""
    home = Path.home()
    for candidate in (Path(project) / ".agents" / IMPECCABLE_REL,
                      home / ".agents" / IMPECCABLE_REL,
                      Path(project) / ".claude" / IMPECCABLE_REL,
                      home / ".claude" / IMPECCABLE_REL,
                      home / ".gemini" / "config" / IMPECCABLE_REL):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("impeccable")


def hook_env(project: str) -> dict:
    env = dict(os.environ)
    env.update(CLAUDE_PROJECT_DIR=project, CLAUDE_PLUGIN_ROOT=str(PLUGIN_ROOT),
               TASTE_DETECTOR_HOST=HOST, TASTE_DETECTOR_IMPECCABLE=find_impeccable(project) or "")
    return env


def run_hook(name: str, claude: dict, project: str) -> tuple[str | None, str | None]:
    """Run one hook script with the Claude payload on stdin; return (model context, user line)."""
    result = run_bounded(["bash", str(HOOKS_DIR / name)], json.dumps(claude), hook_env(project),
                         project, HOOK_TIMEOUT_SECONDS)
    return extract_output(result[1]) if result else (None, None)


def session_start(payload: dict, cwd: str, project: str) -> dict:
    """The pointer, and the impeccable reminder when the script adds one (a user line)."""
    claude = {"session_id": payload.get("session_id"), "cwd": cwd,
              "hook_event_name": "SessionStart"}
    if isinstance(payload.get("source"), str):
        claude["source"] = payload["source"]  # "compact" makes the script skip the reminder
    context, user = run_hook("session-pointer.sh", claude, project)
    answer = {}
    if user:
        answer["systemMessage"] = user
    if context:
        answer["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
    return answer


def edit(payload: dict, cwd: str, project: str) -> dict:
    """The first web UI file and the first Swift file the patch leaves on disk, each through
    taste-nudge.sh, their contexts joined into one answer. Nothing else is nudged."""
    if payload.get("tool_name") != TOOL_NAME or not valid_session(payload.get("session_id")):
        return {}
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    files = [path for path in patch_paths(command, cwd) if os.path.isfile(path)]
    picked = [next((path for path in files if path.endswith(UI_SUFFIXES)), None),
              next((path for path in files if path.endswith(".swift")), None)]
    contexts = []
    for path in picked:
        if not path:
            continue
        claude = {"session_id": payload["session_id"], "cwd": cwd,
                  "hook_event_name": "PostToolUse", "tool_name": "Edit",
                  "tool_input": {"file_path": path}}
        context, _ = run_hook("taste-nudge.sh", claude, project)
        if context:
            contexts.append(context)
    if not contexts:
        return {}
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                   "additionalContext": "\n\n".join(contexts)}}


def dispatch(argv: list[str], raw: str) -> dict:
    if not argv or argv[0] not in HOOK_NAMES:
        return {}
    try:
        payload = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return {}
    project = project_dir(cwd)
    if argv[0] == "session-pointer.sh":
        return session_start(payload, cwd, project)
    return edit(payload, cwd, project)


def main(argv: list[str]) -> int:
    try:
        answer = dispatch(argv, sys.stdin.read())
    except Exception:
        answer = {}
    if answer:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
