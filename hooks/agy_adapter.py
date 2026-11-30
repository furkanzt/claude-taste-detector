"""Antigravity (agy) adapter for the taste-detector hooks.

Contract
--------
Antigravity runs the root hooks.json, which points every hook at this file:

    python3 ./hooks/agy_adapter.py session-pointer.sh
    python3 ./hooks/agy_adapter.py taste-nudge.sh
    python3 ./hooks/agy_adapter.py --impeccable-check
    python3 ./hooks/agy_adapter.py --deliver

The adapter reads agy's camelCase JSON payload on stdin, rebuilds the Claude Code payload the
existing hook scripts expect, runs the named script with it, and answers in agy's shape. It ALWAYS
prints exactly one JSON object and exits 0: bad JSON, a hook name that is not one of the scripts
beside it, a crash, or a script that runs past HOOK_TIMEOUT_SECONDS all answer {}. The inner
budgets stay below every timeout in the root hooks.json, so agy never kills the adapter first. The
adapter never blocks.

Environment for the scripts: agy has no CLAUDE_PROJECT_DIR, so the adapter sets it to the git root
of the payload cwd (the cwd itself outside git), sets CLAUDE_PLUGIN_ROOT to this plugin's root,
and sets TASTE_DETECTOR_HOST=agy, which the scripts read to word the skill load for agy (read the
skill's SKILL.md; there is no Skill tool). Under it, taste-nudge.sh never takes its Claude-only
setup branch (wiring impeccable's Claude Code hooks into .claude/): in agy that would wire the
wrong tool and write Claude files into the project. The adapter also resolves impeccable itself
(project .claude/skills copy, agy's global ~/.gemini/config/skills copy, Claude Code's global
~/.claude/skills copy, the Codex copy in ~/.agents/skills, then PATH) and passes it as
TASTE_DETECTOR_IMPECCABLE, empty when none. Any copy can scan; the session-start reminder
(impeccable is missing) looks only for agy's own copy, which session-pointer.sh checks itself.

User-only lines: a script's top-level "systemMessage" (the reminder that impeccable or jq is
missing) is a line for the user, not the model. At SessionStart the adapter answers it as an
injectStep whose systemMessage is empty and whose metadata.user_markdown holds the line, which agy
shows to the user without sending it to the model; the model gets the script's additionalContext
as the next step.

impeccable's auto-check stand-in (--impeccable-check): older impeccable installs register no hook
agy reads (they write Gemini-CLI hooks into ~/.gemini/settings.json, which agy never reads). So
after every write_file or edit_file of a UI file the adapter runs impeccable's
documented detector itself, `impeccable detect --json <file>` from the project root (so the
project's .impeccable config and ignores apply), with DETECT_TIMEOUT_SECONDS (impeccable's own
PostToolUse hook budget). Findings are queued for the model with impeccable's triage ask; a clean
scan, a failed scan (exit 1 or bad JSON), a timeout, a declined project, a non-UI file or no
impeccable installed all queue nothing. impeccable 4.12+ registers its own agy hooks in
~/.gemini/config/hooks.json when it finds Antigravity; then its PostToolUse hook checks each edit
and the stand-in steps aside, so findings are never reported twice. impeccable's `hook` subcommand is not used: its input
format is undocumented (`impeccable hook --help` prints nothing), and `detect` is its stable CLI.

Quiet marker: a file named .agy-quiet in the payload cwd or any folder above it marks a
measurement directory (an eval run). There the adapter injects nothing, queues nothing and
delivers nothing; it answers {} straight away.

SessionStart dedup: agy fires SessionStart in every helper conversation too, each with its own
conversation id and no parent id. So a SessionStart message is injected at most once per cwd every
SESSION_DEDUP_SECONDS (a session-<hash>.stamp file in the queue dir); helpers started in the same
folder stay silent.

Why PostToolUse text is queued: agy's PostToolUse answer cannot carry a message for the model (it
must be {}). So PostToolUse text is appended to a per-conversation queue file, and the next
PreInvocation (--deliver), which runs just before the model's next step, injects it.

Queue dir: $TASTE_DETECTOR_AGY_QUEUE_DIR, else $PLUGIN_DATA, else
~/.gemini/config/taste-detector-state. One file per conversation, named after the conversation id.
Queue writes and deliveries hold an fcntl lock on .lock in the queue dir and replace the file
atomically, so parallel hooks lose nothing.

The queue, lock, quiet-marker and dedup code is adapted from the tdd-bdd-harness plugin's
hooks/agy_adapter.py (same author, MIT).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no flock, the queue runs unlocked
    fcntl = None

HOOKS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = HOOKS_DIR.parent
HOOK_NAMES = ("session-pointer.sh", "taste-nudge.sh")
DELIVER_FLAG = "--deliver"
CHECK_FLAG = "--impeccable-check"
HOST = "agy"
HOOK_TIMEOUT_SECONDS = 8   # one hook script; plus GIT_TIMEOUT_SECONDS, below every root timeout
GIT_TIMEOUT_SECONDS = 2    # finding the project root
DETECT_TIMEOUT_SECONDS = 5  # impeccable's detector, the budget its own PostToolUse hook gets
MAX_FINDINGS_LISTED = 10
QUIET_MARKER = ".agy-quiet"
SESSION_DEDUP_SECONDS = 600

# agy file tools -> Claude Code tool names. write_file args {Path, Content}; edit_file args
# {Path, Target, Replacement}. The other keys are older or alternative spellings of the path.
TOOL_NAMES = {"write_file": "Write", "edit_file": "Edit"}
FILE_ARG_KEYS = ("Path", "TargetFile", "AbsolutePath", "FilePath")
IMPECCABLE_REL = Path("skills") / "impeccable" / "scripts" / "impeccable"
# The web UI files impeccable's detector reads: the detector check scans only these. taste-nudge.sh
# reacts to the same list and to .swift, which gets its own nudge without a scan.
UI_SUFFIXES = (".tsx", ".jsx", ".vue", ".svelte", ".astro", ".css", ".scss", ".sass", ".less",
               ".html")


def is_quiet(cwd) -> bool:
    """True when cwd or any folder above it holds the .agy-quiet marker."""
    if not isinstance(cwd, str) or not cwd:
        return False
    here = Path(cwd)
    return any((folder / QUIET_MARKER).is_file() for folder in (here, *here.parents))


def queue_dir() -> Path:
    return Path(os.environ.get("TASTE_DETECTOR_AGY_QUEUE_DIR")
                or os.environ.get("PLUGIN_DATA")
                or str(Path.home() / ".gemini" / "config" / "taste-detector-state"))


def queue_path(conversation_id) -> Path | None:
    """The queue file for one conversation, or None when the id is not a safe file name."""
    if not isinstance(conversation_id, str) or not conversation_id:
        return None
    if "/" in conversation_id or "\\" in conversation_id or ".." in conversation_id:
        return None
    return queue_dir() / f"{conversation_id}.json"


@contextlib.contextmanager
def locked(directory: Path):
    """Hold an exclusive lock on <directory>/.lock for the queue and the session stamps."""
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / ".lock", "a") as handle:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def read_queue(path: Path) -> list[str]:
    """The queued texts, or [] when the file is missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [text for text in data if isinstance(text, str)]


def enqueue(path: Path, text: str) -> None:
    with locked(path.parent):
        queued = read_queue(path)
        queued.append(text)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(queued))
        os.replace(tmp, path)


def deliver(path: Path) -> dict:
    """Answer every queued text as one injectStep each, then delete the queue file. With no queue
    file (most model calls), answer at once: no folder, no lock file, no lock."""
    if not path.exists():
        return {}
    with locked(path.parent):
        queued = read_queue(path)
        try:
            path.unlink()
        except OSError:
            pass
    if not queued:
        return {}
    return {"injectSteps": [{"systemMessage": {"systemMessage": text}} for text in queued]}


def run_bounded(cmd: list[str], stdin: str, env: dict, cwd: str, timeout: float):
    """Run cmd and return (returncode, stdout), or None on a timeout or a launch failure. On a
    timeout the whole process group is killed, so a detector a script started does not linger."""
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, env=env, cwd=cwd,
                                start_new_session=True)
    except OSError:
        return None
    try:
        out, _ = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return None
    return proc.returncode, out


def project_dir(cwd: str) -> str:
    """The git root of cwd, or cwd itself outside git (agy has no CLAUDE_PROJECT_DIR)."""
    result = run_bounded(["git", "-C", cwd, "rev-parse", "--show-toplevel"], "", dict(os.environ),
                         cwd, GIT_TIMEOUT_SECONDS)
    if result and result[0] == 0 and result[1].strip():
        return result[1].strip()
    return cwd


def find_impeccable(project: str) -> str | None:
    """impeccable's CLI: the project's own .claude/skills copy, agy's global copy, Claude Code's
    global copy, the Codex copy (~/.agents/skills), then PATH. None when it is not installed."""
    home = Path.home()
    for candidate in (Path(project) / ".claude" / IMPECCABLE_REL,
                      home / ".gemini" / "config" / IMPECCABLE_REL,
                      home / ".claude" / IMPECCABLE_REL,
                      home / ".agents" / IMPECCABLE_REL):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which("impeccable")


def hook_env(project: str) -> dict:
    env = dict(os.environ)
    env.update(CLAUDE_PROJECT_DIR=project, CLAUDE_PLUGIN_ROOT=str(PLUGIN_ROOT),
               TASTE_DETECTOR_HOST=HOST, TASTE_DETECTOR_IMPECCABLE=find_impeccable(project) or "")
    return env


def edited_file(payload: dict) -> str | None:
    """The absolute path a write_file or edit_file call touched, or None for any other call. A
    relative path is resolved against the conversation's cwd (agy runs hooks from the plugin)."""
    call = payload.get("toolCall")
    if not isinstance(call, dict) or call.get("name") not in TOOL_NAMES:
        return None
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    path = next((args[key] for key in FILE_ARG_KEYS if isinstance(args.get(key), str)
                 and args[key]), None)
    cwd = payload.get("cwd")
    if path and not os.path.isabs(path) and isinstance(cwd, str):
        path = os.path.join(cwd, path)
    return path


def to_claude_payload(payload: dict) -> dict | None:
    """Turn agy's payload into the Claude Code payload. None when the hook has no use for it."""
    event = payload.get("hookEventName")
    claude = {
        "session_id": payload.get("conversationId"),
        "cwd": payload.get("cwd"),
        "hook_event_name": event,
    }
    if event == "SessionStart":
        claude["source"] = "startup"
    elif event == "PostToolUse":
        path = edited_file(payload)
        if not path:
            return None
        claude["tool_name"] = TOOL_NAMES[payload["toolCall"]["name"]]
        claude["tool_input"] = {"file_path": path}
    return claude


def extract_output(stdout: str) -> tuple[str | None, str | None]:
    """(additionalContext for the model, systemMessage for the user) a Claude hook printed; each
    is None when absent, both when the hook stayed silent."""
    text = (stdout or "").strip()
    if not text:
        return None, None
    try:
        data = json.loads(text)
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    specific = data.get("hookSpecificOutput")
    context = specific.get("additionalContext") if isinstance(specific, dict) else None
    if context is None:
        context = data.get("additionalContext")
    user = data.get("systemMessage")
    return (context if isinstance(context, str) and context else None,
            user if isinstance(user, str) and user else None)


def run_hook(name: str, claude: dict, project: str) -> tuple[str | None, str | None]:
    """Run one hook script with the Claude payload on stdin; return (model context, user line)."""
    result = run_bounded(["bash", str(HOOKS_DIR / name)], json.dumps(claude), hook_env(project),
                         project, HOOK_TIMEOUT_SECONDS)
    return extract_output(result[1]) if result else (None, None)


def declined(project: str) -> bool:
    """True when the project's taste gate says "declined" (the user said no to taste and to
    impeccable's auto-check there)."""
    gate = Path(project) / ".agents-with-taste" / "state.local.json"
    try:
        return json.loads(gate.read_text(encoding="utf-8")).get("status") == "declined"
    except (OSError, ValueError, AttributeError):
        return False


def impeccable_hooks_registered() -> bool:
    """True when impeccable's installer registered its own agy hooks in ~/.gemini/config/hooks.json
    (impeccable 4.12+ does when it finds Antigravity): its PostToolUse hook then checks each edit."""
    try:
        text = (Path.home() / ".gemini" / "config" / "hooks.json").read_text(encoding="utf-8")
    except OSError:
        return False
    return "skills/impeccable/scripts/impeccable" in text


def impeccable_check(payload: dict) -> str | None:
    """Run impeccable's detector on the UI file just written or edited and return the message
    for the model, or None when there is nothing to say."""
    if payload.get("hookEventName") != "PostToolUse":
        return None
    path = edited_file(payload)
    if not path or not path.lower().endswith(UI_SUFFIXES) or not os.path.isfile(path):
        return None
    project = project_dir(payload["cwd"])
    if declined(project) or impeccable_hooks_registered():
        return None
    cli = find_impeccable(project)
    if not cli:
        return None
    result = run_bounded([cli, "detect", "--json", path], "", dict(os.environ), project,
                         DETECT_TIMEOUT_SECONDS)
    if not result or result[0] not in (0, 2):  # 1 = the target could not be scanned
        return None
    try:
        data = json.loads(result[1])
    except ValueError:
        return None
    findings = [f for f in data if isinstance(f, dict) and isinstance(f.get("antipattern"), str)] \
        if isinstance(data, list) else []
    if not findings:
        return None
    items = [f"line {f['line']} {f['antipattern']}" if isinstance(f.get("line"), int)
             else f["antipattern"] for f in findings[:MAX_FINDINGS_LISTED]]
    more = len(findings) - MAX_FINDINGS_LISTED
    listed = "; ".join(items) + (f"; and {more} more" if more > 0 else "")
    rel = os.path.relpath(path, project) if path.startswith(project.rstrip("/") + "/") else path
    return (f"[taste-detector] impeccable's detector flagged {rel}: {listed}. impeccable's own "
            "auto-check does not run in Antigravity, so taste-detector runs its detector after "
            "each UI edit. Triage each finding: fix it, suppress it with a reason (an inline "
            "`impeccable-disable <rule> -- <reason>` comment, or `impeccable ignores`), or leave "
            f"it standing, and say which. Re-check with: \"{cli}\" detect \"{path}\"")


def session_stamp(cwd) -> Path | None:
    """The marker that records a SessionStart injection for one cwd, or None without a cwd."""
    if not isinstance(cwd, str) or not cwd:
        return None
    digest = hashlib.sha256(os.path.realpath(cwd).encode("utf-8")).hexdigest()[:16]
    return queue_dir() / f"session-{digest}.stamp"


def injected_recently(stamp: Path) -> bool:
    try:
        return time.time() - stamp.stat().st_mtime < SESSION_DEDUP_SECONDS
    except OSError:
        return False


def claim_session(stamp: Path) -> bool:
    """Stamp this cwd as injected. False when another conversation got there first."""
    with locked(stamp.parent):
        if injected_recently(stamp):
            return False
        stamp.touch()
        prune_stamps(stamp.parent)
        return True


def prune_stamps(directory: Path) -> None:
    """Delete session stamps older than a day, so one per folder ever visited does not pile up."""
    cutoff = time.time() - 86400
    for old in directory.glob("session-*.stamp"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass


def dispatch(argv: list[str], raw: str) -> dict:
    if not argv:
        return {}
    target = argv[0]
    try:
        payload = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    cwd = payload.get("cwd")
    if is_quiet(cwd):
        return {}

    if target == DELIVER_FLAG:
        path = queue_path(payload.get("conversationId"))
        return deliver(path) if path else {}
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return {}
    if target == CHECK_FLAG:
        path = queue_path(payload.get("conversationId"))
        message = impeccable_check(payload) if path else None
        if message:
            enqueue(path, message)
        return {}
    if target not in HOOK_NAMES:
        return {}

    event = payload.get("hookEventName")
    if event == "PostToolUse":
        path = queue_path(payload.get("conversationId"))
        if path is None:
            return {}
    stamp = session_stamp(cwd) if event == "SessionStart" else None
    if stamp and injected_recently(stamp):
        return {}
    claude = to_claude_payload(payload)
    if claude is None:
        return {}
    context, user = run_hook(target, claude, project_dir(cwd))
    if not context and not (user and event == "SessionStart"):
        return {}

    if event == "SessionStart":
        if stamp and not claim_session(stamp):
            return {}
        steps = [{"systemMessage": {"systemMessage": "", "metadata": {"user_markdown": user}}}] \
            if user else []
        if context:
            steps.append({"systemMessage": {"systemMessage": context}})
        return {"injectSteps": steps}
    if event == "PostToolUse":
        enqueue(path, context)
    return {}


def main(argv: list[str]) -> int:
    try:
        answer = dispatch(argv, sys.stdin.read())
    except Exception:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
