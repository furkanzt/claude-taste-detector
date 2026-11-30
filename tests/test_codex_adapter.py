"""The Codex side of the plugin: hooks/codex_adapter.py, hooks/codex-hooks.json, the
.codex-plugin manifest and the agents/openai.yaml files of the router-read guides.

One repo serves three agents. Claude Code reads .claude-plugin/plugin.json and hooks/hooks.json;
Antigravity reads .antigravity-plugin/plugin.json and the root hooks.json; Codex reads
.codex-plugin/plugin.json (which wins over .claude-plugin/ in Codex's manifest lookup), and that
manifest's "hooks" entry names hooks/codex-hooks.json. A named hooks file REPLACES Codex's default
hooks/hooks.json, so Claude Code's hooks never run in Codex; an invalid "hooks" value would make
Codex fall back to Claude Code's file, which the manifest tests guard against.

Codex's payloads (source-read, openai/codex rust-v0.172.0):
- SessionStart: session_id, transcript_path, cwd, hook_event_name, model, permission_mode, source
  (startup | resume | clear | compact | fork).
- PostToolUse for a file edit: tool_name "apply_patch", tool_input {"command": <whole patch>},
  tool_response <string>. There is no file_path: the adapter reads the edited files from the patch.
Answers use Claude Code's shape ({"systemMessage"?, "hookSpecificOutput": {...}}); silence is an
empty stdout with exit 0.

These tests never run codex or a model and never touch ~/.codex, ~/.claude or ~/.gemini: every
run gets a temporary HOME, a PATH without impeccable, and a fake impeccable script. The hook
environment mimics Codex's: PLUGIN_ROOT, CLAUDE_PLUGIN_ROOT, PLUGIN_DATA, CLAUDE_PLUGIN_DATA set,
no CLAUDE_PROJECT_DIR.

usage: python3 tests/test_codex_adapter.py      (stdlib only; pytest runs it too)
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTER = ROOT / "hooks" / "codex_adapter.py"
CODEX_MANIFEST = ROOT / ".codex-plugin" / "plugin.json"
sys.path.insert(0, str(ROOT / "hooks"))

RUN_ID = uuid.uuid4().hex[:8]

# The 10 guides agents-with-taste reads by path; in Codex they stay off the implicit skill menu.
ROUTER_READ_GUIDES = ("emil-design-eng", "animate", "animate-expo", "apple-design",
                      "animation-vocabulary", "ask-sonner", "find-animation-opportunities",
                      "improve-animations", "mobile-native", "write-swift")
# Owner decision for 1.3.0: these three get no agents/openai.yaml (see the open question in the plan).
SLASH_ONLY_EXTRAS = ("review-animations", "pick-ui-library", "prototype")

# Keys Codex accepts in a hook answer, in a hooks file and in a handler.
ANSWER_KEYS = {"continue", "stopReason", "suppressOutput", "systemMessage", "hookSpecificOutput"}
HOOKS_FILE_KEYS = {"description", "hooks"}
GROUP_KEYS = {"matcher", "hooks"}
HANDLER_KEYS = {"type", "command", "commandWindows", "timeout", "async", "statusMessage",
                "additionalContextLimit"}

USER_LINE = ("taste-detector: impeccable isn't installed, so design checks are off. Install it "
             "with npx impeccable install --user (needs Node.js), or ask the agent to install it.")
USER_LINE_SWIFT = ("taste-detector: impeccable isn't installed, and taste-detector needs it. "
                   "Install it with npx impeccable install --user (needs Node.js), or ask the "
                   "agent to install it.")
LOAD = f"load the taste-detector:agents-with-taste skill by reading {ROOT}/skills/agents-with-taste/SKILL.md"
NUDGE_LOAD = f"taste-detector:agents-with-taste (load it by reading {ROOT}/skills/agents-with-taste/SKILL.md)"

# A stand-in for impeccable's CLI. `detect --json <file>` reports gradient-text for a file that
# mentions "gradient", bounce-easing for one that mentions "bounce", nothing otherwise, and exits
# 2 on findings as the real one does. Every call is logged with its working directory.
FAKE_IMPECCABLE = """#!/bin/bash
echo "$* @ $PWD" >> "$(dirname "$0")/calls.log"
[ "$1" = detect ] || exit 0
shift
[ "$1" = --json ] && shift
f="$1"
if grep -q gradient "$f"; then
  printf '[{"antipattern":"gradient-text","file":"%s","line":1}]\\n' "$f"; exit 2
fi
if grep -q bounce "$f"; then
  printf '[{"antipattern":"bounce-easing","file":"%s","line":2}]\\n' "$f"; exit 2
fi
echo '[]'
"""


def patch(*hunks) -> str:
    """An apply_patch text. Hunks: ("add", path, text), ("update", path), ("move", src, dst),
    ("delete", path)."""
    lines = ["*** Begin Patch"]
    for hunk in hunks:
        kind = hunk[0]
        if kind == "add":
            lines.append(f"*** Add File: {hunk[1]}")
            lines += ["+" + line for line in hunk[2].splitlines()]
        elif kind == "update":
            lines += [f"*** Update File: {hunk[1]}", "@@", "-old", "+new"]
        elif kind == "move":
            lines += [f"*** Update File: {hunk[1]}", f"*** Move to: {hunk[2]}", "@@", "-old", "+new"]
        elif kind == "delete":
            lines.append(f"*** Delete File: {hunk[1]}")
    lines.append("*** End Patch")
    return "\n".join(lines) + "\n"


class CodexCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(os.path.realpath(self._tmp.name))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.data = self.tmp / "plugin-data"

    def tearDown(self):
        self._tmp.cleanup()
        for sentinel in glob.glob(f"/tmp/claude-taste-nudge-tdcodex-{RUN_ID}-*"):
            os.remove(sentinel)

    # ── fixtures ────────────────────────────────────────────────────────────
    def session(self, name="main"):
        return f"tdcodex-{RUN_ID}-{self.id().rsplit('.', 1)[-1]}-{name}"

    def project(self, name="repo", git=True, files=()):
        root = self.tmp / name
        root.mkdir(parents=True, exist_ok=True)
        if git:
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        for rel, text in dict(files).items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return root

    def decline(self, root):
        (root / ".agents-with-taste").mkdir(exist_ok=True)
        (root / ".agents-with-taste" / "state.local.json").write_text('{"status":"declined"}')

    def install_impeccable(self, where=None, skill_md=True):
        """A fake impeccable at <where>/scripts/impeccable (default: Codex's ~/.agents/skills)."""
        base = where or self.home / ".agents" / "skills" / "impeccable"
        script = base / "scripts" / "impeccable"
        script.parent.mkdir(parents=True, exist_ok=True)
        if skill_md:
            (base / "SKILL.md").write_text("---\nname: impeccable\n---\n")
        script.write_text(FAKE_IMPECCABLE)
        script.chmod(0o755)
        return script

    def calls(self, script):
        log = script.parent / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def env(self, **extra):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("CLAUDE_", "TASTE_DETECTOR_", "PLUGIN_", "CODEX_"))}
        # What Codex sets for a plugin hook; there is no CLAUDE_PROJECT_DIR.
        env.update(HOME=str(self.home), PATH="/usr/bin:/bin", PLUGIN_ROOT=str(ROOT),
                   CLAUDE_PLUGIN_ROOT=str(ROOT), PLUGIN_DATA=str(self.data),
                   CLAUDE_PLUGIN_DATA=str(self.data))
        env.update(extra)
        return env

    def start_payload(self, cwd, source="startup", session=None):
        return {"session_id": session or self.session(), "transcript_path": None,
                "cwd": str(cwd), "hook_event_name": "SessionStart", "model": "gpt-test",
                "permission_mode": "default", "source": source}

    def edit_payload(self, cwd, command, session=None, tool_name="apply_patch"):
        return {"session_id": session or self.session(), "turn_id": "turn-1",
                "transcript_path": None, "cwd": str(cwd), "hook_event_name": "PostToolUse",
                "model": "gpt-test", "permission_mode": "default", "tool_name": tool_name,
                "tool_use_id": "call-1", "tool_input": {"command": command},
                "tool_response": "Exit code: 0\nWall time: 0 seconds\nOutput:\n"
                                 "Success. Updated the following files:\n"}

    def run_raw(self, args, stdin, cwd=None, **env):
        result = subprocess.run([sys.executable, str(ADAPTER), *args], input=stdin,
                                capture_output=True, text=True, env=self.env(**env),
                                timeout=60, cwd=cwd or ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def run_adapter(self, payload, *args, **env):
        """The adapter's answer: None for silence (empty stdout), else the one JSON object."""
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        cwd = cwd if isinstance(cwd, str) and os.path.isdir(cwd) else ROOT
        out = self.run_raw(args, json.dumps(payload), cwd=cwd, **env)
        if not out.strip():
            return None
        answer = json.loads(out)
        self.assertIsInstance(answer, dict)
        self.assertLessEqual(set(answer), ANSWER_KEYS, answer)
        specific = answer.get("hookSpecificOutput")
        if specific is not None:
            self.assertEqual(set(specific), {"hookEventName", "additionalContext"}, specific)
            self.assertEqual(specific["hookEventName"], payload["hook_event_name"])
        return answer

    def pointer(self, cwd, source="startup", session=None, **env):
        return self.run_adapter(self.start_payload(cwd, source, session), "session-pointer.sh", **env)

    def nudge(self, cwd, command, session=None, tool_name="apply_patch", **env):
        return self.run_adapter(self.edit_payload(cwd, command, session, tool_name),
                                "taste-nudge.sh", **env)

    @staticmethod
    def context(answer):
        return (answer or {}).get("hookSpecificOutput", {}).get("additionalContext", "")

    @staticmethod
    def user_line(answer):
        return (answer or {}).get("systemMessage")


# ── the manifest and the Codex hooks file ──────────────────────────────────────

def read_codex_hooks():
    manifest = json.loads(CODEX_MANIFEST.read_text())
    return json.loads((ROOT / manifest["hooks"]).read_text())


class ManifestTest(CodexCase):
    def test_the_codex_manifest_matches_the_claude_plugin(self):
        claude = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        codex = json.loads(CODEX_MANIFEST.read_text())
        self.assertEqual(codex["name"], claude["name"])
        self.assertEqual(codex["version"], claude["version"])

    def test_all_three_manifests_carry_the_same_version_from_1_3_0_on(self):
        versions = {path: json.loads((ROOT / path).read_text())["version"]
                    for path in (".claude-plugin/plugin.json", ".antigravity-plugin/plugin.json",
                                 ".codex-plugin/plugin.json")}
        self.assertEqual(len(set(versions.values())), 1, versions)
        version = tuple(int(part) for part in next(iter(versions.values())).split("."))
        self.assertGreaterEqual(version, (1, 3, 0))

    def test_the_changelog_top_entry_names_the_manifest_version(self):
        version = json.loads(CODEX_MANIFEST.read_text())["version"]
        top = re.search(r"^## (\S+)", (ROOT / "CHANGELOG.md").read_text(), re.M)
        self.assertEqual(top.group(1), version)

    def test_the_codex_manifest_names_the_codex_hooks_file_not_claude_codes(self):
        # A "hooks" value Codex rejects (no ./ prefix, "..", not a string) is dropped with only a
        # log warning, and Codex then loads hooks/hooks.json: Claude Code's hooks would run.
        hooks = json.loads(CODEX_MANIFEST.read_text())["hooks"]
        self.assertIsInstance(hooks, str)
        self.assertTrue(hooks.startswith("./"), hooks)
        self.assertNotIn("..", hooks)
        self.assertNotIn("//", hooks)
        self.assertNotIn(os.path.normpath(hooks), ("hooks/hooks.json", "hooks.json"))
        self.assertTrue((ROOT / hooks).is_file(), hooks)
        json.loads((ROOT / hooks).read_text())

    def test_there_is_no_root_plugin_json(self):
        # A root plugin.json in the agent-plugins format would take over: no legacy hooks, and
        # $-mentioned skills cut at 8 KB.
        self.assertFalse((ROOT / "plugin.json").exists())

    def test_the_codex_hooks_file_has_only_the_keys_codex_accepts(self):
        data = read_codex_hooks()
        self.assertLessEqual(set(data), HOOKS_FILE_KEYS)
        self.assertEqual(set(data["hooks"]), {"SessionStart", "PostToolUse"})
        for groups in data["hooks"].values():
            for group in groups:
                self.assertLessEqual(set(group), GROUP_KEYS, group)
                for handler in group["hooks"]:
                    self.assertLessEqual(set(handler), HANDLER_KEYS, handler)
                    self.assertEqual(handler["type"], "command")

    def test_the_codex_hooks_file_runs_every_hook_through_the_adapter(self):
        hooks = read_codex_hooks()["hooks"]
        (start,) = hooks["SessionStart"]
        self.assertEqual(start["matcher"], "startup|clear|compact")
        (edit,) = hooks["PostToolUse"]
        self.assertEqual(edit["matcher"], "apply_patch")
        targets = {}
        for event, groups in hooks.items():
            for group in groups:
                for handler in group["hooks"]:
                    command = handler["command"]
                    self.assertIn("${PLUGIN_ROOT}/hooks/codex_adapter.py", command)
                    targets.setdefault(event, []).append(command.split()[-1])
        # One hook each: no per-edit detector and no setup step in Codex.
        self.assertEqual(targets, {"SessionStart": ["session-pointer.sh"],
                                   "PostToolUse": ["taste-nudge.sh"]})
        text = json.dumps(hooks)
        self.assertNotIn("--impeccable-check", text)
        self.assertNotIn("wire-impeccable", text)

    def test_each_codex_hook_command_runs_as_written(self):
        # Codex runs the command string through a shell from the session cwd, with PLUGIN_ROOT set.
        hooks = read_codex_hooks()["hooks"]
        repo = self.project(files={"app/page.tsx": "export default 1\n"})
        payloads = {"SessionStart": self.start_payload(repo),
                    "PostToolUse": self.edit_payload(repo, patch(("update", "app/page.tsx")))}
        for event, payload in payloads.items():
            command = hooks[event][0]["hooks"][0]["command"]
            result = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(payload),
                                    capture_output=True, text=True, env=self.env(), cwd=repo,
                                    timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            answer = json.loads(result.stdout)
            self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], event)

    def test_the_inner_budgets_stay_below_every_codex_hook_timeout(self):
        import codex_adapter
        hooks = read_codex_hooks()["hooks"]
        git, hook = codex_adapter.GIT_TIMEOUT_SECONDS, codex_adapter.HOOK_TIMEOUT_SECONDS
        # SessionStart: git, then one script. PostToolUse: git, then taste-nudge.sh at most twice
        # (the first web UI file and the first Swift file of the patch).
        budgets = {"SessionStart": git + hook, "PostToolUse": git + 2 * hook}
        for event, budget in budgets.items():
            for group in hooks[event]:
                for handler in group["hooks"]:
                    self.assertLess(budget, handler["timeout"], event)

    def test_claude_codes_and_antigravitys_hook_files_stay_as_they_are(self):
        claude = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(claude), {"SessionStart", "PostToolUse"})
        self.assertEqual(claude["SessionStart"][0]["hooks"][0]["command"],
                         '"${CLAUDE_PLUGIN_ROOT}/hooks/session-pointer.sh"')
        self.assertEqual(claude["PostToolUse"][0]["matcher"], "Edit|Write")
        self.assertEqual(claude["PostToolUse"][0]["hooks"][0]["command"],
                         '"${CLAUDE_PLUGIN_ROOT}/hooks/taste-nudge.sh"')
        for path in (ROOT / "hooks" / "hooks.json", ROOT / "hooks.json",
                     ROOT / ".claude-plugin" / "plugin.json",
                     ROOT / ".antigravity-plugin" / "plugin.json"):
            self.assertNotIn("codex", path.read_text().lower(), path)


# ── SessionStart: the pointer and the impeccable reminder ──────────────────────

class SessionStartTest(CodexCase):
    def test_a_ui_repo_gets_the_pointer_worded_for_codex(self):
        repo = self.project(files={"app/page.tsx": "export default 1\n"})
        self.install_impeccable()
        answer = self.pointer(repo)
        text = self.context(answer)
        self.assertIn("This repo has UI code", text)
        self.assertIn(LOAD, text)
        self.assertNotIn("Skill tool", text)
        self.assertIsNone(self.user_line(answer))

    def test_an_empty_folder_gets_the_new_project_line(self):
        self.install_impeccable()
        empty = self.project("empty", git=False)
        text = self.context(self.pointer(empty))
        self.assertIn("Empty project", text)
        self.assertIn(LOAD, text)

    def test_a_backend_only_repo_stays_silent(self):
        repo = self.project(files={"main.py": "print(1)\n"})
        self.assertIsNone(self.pointer(repo))

    def test_a_declined_repo_stays_silent_reminder_included(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.decline(repo)
        self.assertIsNone(self.pointer(repo))

    def test_a_subfolder_is_judged_by_its_git_root(self):
        self.install_impeccable()
        repo = self.project(files={"app/page.tsx": "1\n", "server/main.py": "1\n"})
        self.assertIn("This repo has UI code", self.context(self.pointer(repo / "server")))

    def test_outside_git_the_folder_itself_is_the_project(self):
        plain = self.project("plain", git=False, files={"app/page.tsx": "1\n",
                                                        "server/main.py": "1\n"})
        self.assertIsNone(self.pointer(plain / "server"))
        self.assertIn("This repo has UI code", self.context(self.pointer(plain)))

    def test_every_session_gets_the_pointer(self):
        # Codex fires SessionStart once per thread and not for subagents: no dedup as in agy.
        self.install_impeccable()
        repo = self.project(files={"app/page.tsx": "1\n"})
        for name in ("a", "b"):
            self.assertIn("UI code", self.context(self.pointer(repo, session=self.session(name))))

    def test_without_impeccable_the_user_line_and_the_offer_are_worded_for_codex(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo)
        self.assertEqual(self.user_line(answer), USER_LINE)
        text = self.context(answer)
        # Live check 2026-11-30: with "once this session" the model greeted a bare "hi" and never asked.
        self.assertIn("Ask the user in your first reply this session, before anything else, in plain chat:",
                      text)
        self.assertNotIn("Ask the user once this session", text)
        self.assertIn("cd ~ && npx impeccable install --user -y", text)
        self.assertIn("This repo has UI code", text)
        self.assertIn(LOAD, text)
        self.assertNotIn("question tool", text)
        self.assertNotIn("Claude", text)

    def test_a_swift_only_repo_gets_the_swift_user_line(self):
        repo = self.project(files={"Sources/App.swift": "struct A {}\n"})
        self.assertEqual(self.user_line(self.pointer(repo)), USER_LINE_SWIFT)

    def test_an_empty_folder_gets_the_reminder_too(self):
        empty = self.project("empty", git=False)
        self.assertEqual(self.user_line(self.pointer(empty)), USER_LINE)

    def test_codexs_own_copy_silences_the_reminder(self):
        self.install_impeccable()
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo)
        self.assertIsNone(self.user_line(answer))
        self.assertNotIn("is not installed", self.context(answer))
        self.assertIn("This repo has UI code", self.context(answer))

    def test_a_project_agents_copy_silences_the_reminder(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.install_impeccable(repo / ".agents" / "skills" / "impeccable")
        self.assertIsNone(self.user_line(self.pointer(repo / "app")))

    def test_a_copy_without_its_skill_md_does_not_count(self):
        self.install_impeccable(skill_md=False)
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.assertEqual(self.user_line(self.pointer(repo)), USER_LINE)

    def test_other_tools_copies_do_not_count_for_codex(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        plugin = self.home / ".claude" / "plugins" / "cache" / "impeccable" / "impeccable" / "4.12.0"
        installs = {
            "Claude Code's global copy": lambda: self.install_impeccable(
                self.home / ".claude" / "skills" / "impeccable"),
            "Claude Code's project copy": lambda: self.install_impeccable(
                repo / ".claude" / "skills" / "impeccable"),
            "Antigravity's copy": lambda: self.install_impeccable(
                self.home / ".gemini" / "config" / "skills" / "impeccable"),
            "impeccable's Claude Code plugin": lambda: (
                self.install_impeccable(plugin / "skills" / "impeccable"),
                (self.home / ".claude" / "plugins" / "installed_plugins.json").write_text(json.dumps(
                    {"version": 2, "plugins": {"impeccable@impeccable": [
                        {"scope": "user", "installPath": str(plugin), "version": "4.12.0"}]}}))),
        }
        for step, (name, install) in enumerate(installs.items()):
            install()
            answer = self.pointer(repo, session=self.session(f"step{step}"))
            self.assertEqual(self.user_line(answer), USER_LINE, name)

    def test_the_reminder_is_not_repeated_after_a_compact(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo, source="compact")
        self.assertIsNone(self.user_line(answer))
        self.assertNotIn("is not installed", self.context(answer))
        self.assertIn("This repo has UI code", self.context(answer))

    def test_a_clear_gets_the_reminder(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.assertEqual(self.user_line(self.pointer(repo, source="clear")), USER_LINE)


# ── apply_patch: which files an edit touched ───────────────────────────────────

class PatchPathsTest(unittest.TestCase):
    """codex_adapter.patch_paths(command, cwd) -> absolute paths, in patch order, of the files
    that exist after the patch: Add File, Update File (or its Move to destination); never Delete."""

    CWD = "/work/repo"

    def paths(self, command, cwd=CWD):
        import codex_adapter
        return codex_adapter.patch_paths(command, cwd)

    def test_one_added_file(self):
        self.assertEqual(self.paths(patch(("add", "app/page.tsx", "export default 1"))),
                         ["/work/repo/app/page.tsx"])

    def test_one_updated_file(self):
        self.assertEqual(self.paths(patch(("update", "src/site.css"))), ["/work/repo/src/site.css"])

    def test_several_files_in_patch_order(self):
        command = patch(("update", "lib.ts"), ("add", "app/a.css", "x"), ("update", "B.swift"))
        self.assertEqual(self.paths(command),
                         ["/work/repo/lib.ts", "/work/repo/app/a.css", "/work/repo/B.swift"])

    def test_a_deleted_file_is_skipped(self):
        command = patch(("delete", "old.css"), ("add", "new.css", "x"))
        self.assertEqual(self.paths(command), ["/work/repo/new.css"])

    def test_a_move_reports_the_destination_only(self):
        command = patch(("move", "src/old.css", "src/new.css"))
        self.assertEqual(self.paths(command), ["/work/repo/src/new.css"])

    def test_relative_paths_resolve_against_cwd_and_absolute_paths_stay(self):
        command = patch(("update", "a.css"), ("update", "/elsewhere/b.css"))
        self.assertEqual(self.paths(command, "/work/repo/app"),
                         ["/work/repo/app/a.css", "/elsewhere/b.css"])

    def test_marker_lines_inside_hunk_bodies_are_not_files(self):
        command = ("*** Begin Patch\n"
                   "*** Add File: notes.md\n"
                   "+*** Add File: fake.css\n"
                   "*** Update File: real.css\n"
                   "@@\n"
                   " *** Update File: fake2.css\n"
                   "-*** Delete File: fake3.css\n"
                   "+x\n"
                   "*** End Patch\n")
        self.assertEqual(self.paths(command), ["/work/repo/notes.md", "/work/repo/real.css"])

    def test_the_environment_id_line_is_ignored(self):
        command = ("*** Begin Patch\n*** Environment ID: env-1\n"
                   "*** Add File: a.css\n+x\n*** End Patch\n")
        self.assertEqual(self.paths(command), ["/work/repo/a.css"])

    def test_trailing_whitespace_and_crlf_are_trimmed(self):
        command = "*** Begin Patch\r\n*** Add File: a.css  \r\n+x\r\n*** End Patch\r\n"
        self.assertEqual(self.paths(command), ["/work/repo/a.css"])

    def test_a_command_given_as_a_list_is_read(self):
        self.assertEqual(self.paths(["apply_patch", patch(("add", "a.css", "x"))]),
                         ["/work/repo/a.css"])

    def test_a_heredoc_wrapped_patch_is_read(self):
        command = "<<'EOF'\n" + patch(("add", "a.css", "x")) + "EOF\n"
        self.assertEqual(self.paths(command), ["/work/repo/a.css"])

    def test_a_file_named_twice_is_listed_once(self):
        command = patch(("update", "a.css"), ("update", "a.css"))
        self.assertEqual(self.paths(command), ["/work/repo/a.css"])

    def test_anything_that_is_not_a_patch_gives_nothing(self):
        for command in ("ls -la", "", None, 42, {"command": "x"}, ["ls"]):
            self.assertEqual(self.paths(command), [], command)


# ── PostToolUse: the first-UI-edit nudge and the Swift nudge ───────────────────

class NudgeTest(CodexCase):
    def ui_repo(self, text="export default 1\n", rel="app/page.tsx"):
        repo = self.project(files={rel: text})
        return repo, repo / rel

    def test_the_first_ui_edit_gets_the_nudge_worded_for_codex(self):
        repo, _ = self.ui_repo()
        answer = self.nudge(repo, patch(("add", "app/page.tsx", "export default 1")))
        text = self.context(answer)
        self.assertIn("UI file edited", text)
        self.assertIn(NUDGE_LOAD, text)
        self.assertIsNone(self.user_line(answer))

    def test_the_nudge_fires_once_per_session(self):
        repo, _ = self.ui_repo()
        command = patch(("update", "app/page.tsx"))
        self.assertIn("UI file edited", self.context(self.nudge(repo, command, self.session("a"))))
        self.assertIsNone(self.nudge(repo, command, self.session("a")))
        self.assertIn("UI file edited", self.context(self.nudge(repo, command, self.session("b"))))

    def test_never_the_claude_setup_question(self):
        # Every condition of Claude Code's setup branch holds: Claude Code's copy is installed,
        # its hooks are not wired, the gate is undecided. Codex must still get the plain nudge.
        self.install_impeccable(self.home / ".claude" / "skills" / "impeccable")
        repo, _ = self.ui_repo()
        text = self.context(self.nudge(repo, patch(("update", "app/page.tsx"))))
        self.assertIn("UI file edited", text)
        self.assertNotIn("First UI edit in this project", text)
        self.assertNotIn("wire-impeccable", text)
        self.assertFalse((repo / ".claude").exists(), "no Claude files in the project")
        self.assertFalse((repo / ".gitignore").exists())
        self.assertFalse((repo / ".agents-with-taste").exists(), "the gate stays undecided")

    def test_a_motion_finding_names_the_motion_guides(self):
        fake = self.install_impeccable()
        repo, css = self.ui_repo(".b { transition: bounce; }\n", "app/site.css")
        text = self.context(self.nudge(repo, patch(("update", "app/site.css"))))
        self.assertIn("impeccable flagged motion issues in site.css (bounce-easing)", text)
        self.assertIn(NUDGE_LOAD, text)
        self.assertIn(f"detect --json {css} @ {repo}", self.calls(fake))

    def test_another_finding_is_named_too(self):
        self.install_impeccable()
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        text = self.context(self.nudge(repo, patch(("update", "app/site.css"))))
        self.assertIn("impeccable flagged gradient-text in site.css", text)

    def test_no_per_edit_detector_after_the_first_ui_edit(self):
        # impeccable's installer registers its own Codex hooks for every project; the plugin adds
        # no second per-edit check.
        fake = self.install_impeccable()
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        command = patch(("update", "app/site.css"))
        self.nudge(repo, command)
        self.assertEqual(len(self.calls(fake)), 1)
        for _ in range(2):
            self.assertIsNone(self.nudge(repo, command))
        self.assertEqual(len(self.calls(fake)), 1)

    def test_impeccable_is_looked_up_codex_first_then_claude_agy_and_path(self):
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        on_path = self.install_impeccable(self.tmp / "pathpkg")
        installs = [lambda: on_path,
                    lambda: self.install_impeccable(self.home / ".gemini" / "config" / "skills" / "impeccable"),
                    lambda: self.install_impeccable(self.home / ".claude" / "skills" / "impeccable"),
                    lambda: self.install_impeccable(repo / ".claude" / "skills" / "impeccable"),
                    lambda: self.install_impeccable(),
                    lambda: self.install_impeccable(repo / ".agents" / "skills" / "impeccable")]
        fakes = []
        # Each step adds a higher-priority copy; only the newest one may be called.
        for step, install in enumerate(installs):
            fakes.append(install())
            before = [len(self.calls(fake)) for fake in fakes]
            self.nudge(repo, patch(("update", "app/site.css")), self.session(f"step{step}"),
                       PATH=f"{on_path.parent}:/usr/bin:/bin")
            grew = [len(self.calls(fake)) > n for fake, n in zip(fakes, before)]
            self.assertEqual(grew, [False] * step + [True], step)

    def test_a_multi_file_patch_nudges_on_its_ui_file(self):
        self.install_impeccable()
        repo = self.project(files={"lib.ts": "1\n", "app/site.css": ".t { background: linear-gradient(); }\n",
                                   "README.md": "x\n"})
        command = patch(("update", "lib.ts"), ("update", "app/site.css"), ("update", "README.md"))
        self.assertIn("impeccable flagged gradient-text in site.css", self.context(self.nudge(repo, command)))

    def test_a_patch_with_web_and_swift_files_gets_both_nudges_in_one_answer(self):
        repo = self.project(files={"app/page.tsx": "1\n", "Sources/App.swift": "struct A {}\n"})
        command = patch(("add", "Sources/App.swift", "struct A {}"), ("update", "app/page.tsx"))
        text = self.context(self.nudge(repo, command))
        self.assertIn("UI file edited", text)
        self.assertIn("Swift file edited (App.swift)", text)

    def test_a_moved_ui_file_is_judged_by_its_destination(self):
        self.install_impeccable()
        repo = self.project(files={"app/new.css": ".t { background: linear-gradient(); }\n"})
        command = patch(("move", "app/old.css", "app/new.css"))
        self.assertIn("gradient-text in new.css", self.context(self.nudge(repo, command)))

    def test_a_deleted_ui_file_gets_nothing(self):
        repo = self.project(files={"lib.ts": "1\n"})
        self.assertIsNone(self.nudge(repo, patch(("delete", "app/old.css"))))

    def test_a_relative_path_resolves_against_the_session_cwd(self):
        fake = self.install_impeccable()
        repo, css = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        text = self.context(self.nudge(repo / "app", patch(("update", "site.css"))))
        self.assertIn("gradient-text in site.css", text)
        self.assertEqual(self.calls(fake), [f"detect --json {css} @ {repo}"],
                         "the detector runs from the project (git) root")

    def test_a_non_ui_edit_is_silent(self):
        repo = self.project(files={"lib.ts": "1\n", "main.py": "1\n"})
        self.assertIsNone(self.nudge(repo, patch(("update", "lib.ts"), ("update", "main.py"))))

    def test_a_swift_edit_gets_the_swift_nudge_without_a_scan(self):
        fake = self.install_impeccable()
        repo = self.project(files={"Sources/App.swift": "// bounce gradient\n"})
        text = self.context(self.nudge(repo, patch(("update", "Sources/App.swift"))))
        self.assertIn("Swift file edited (App.swift)", text)
        self.assertIn("write-swift", text)
        self.assertIn("apple-design", text)
        self.assertIn(NUDGE_LOAD, text)
        self.assertEqual(self.calls(fake), [], "impeccable's detector reads no Swift")

    def test_a_declined_project_is_silent(self):
        repo = self.project(files={"app/page.tsx": "1\n", "App.swift": "struct A {}\n"})
        self.decline(repo)
        self.assertIsNone(self.nudge(repo, patch(("update", "app/page.tsx"), ("update", "App.swift"))))

    def test_other_tools_are_ignored(self):
        repo, _ = self.ui_repo()
        self.assertIsNone(self.nudge(repo, "cat > app/page.tsx <<EOF\n1\nEOF", tool_name="Bash"))
        self.assertIsNone(self.nudge(repo, patch(("update", "app/page.tsx")),
                                     tool_name="mcp__fs__write"))

    def test_the_hooks_write_nothing_into_home_or_the_project(self):
        self.install_impeccable()
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")

        def home_files():
            # Apple's system Python caches its own standard library under ~/Library/Caches/
            # com.apple.python as it starts, before any hook code runs; that is the interpreter's,
            # not the hooks'.
            return sorted(rel for rel in (p.relative_to(self.home) for p in self.home.rglob("*"))
                          if rel.name != "calls.log" and rel.parts[:2] != ("Library", "Caches")
                          and rel.parts != ("Library",))

        before_repo = sorted(p.relative_to(repo) for p in repo.rglob("*") if ".git" not in p.parts)
        before_home = home_files()
        self.pointer(repo)
        self.nudge(repo, patch(("update", "app/site.css")))
        after_repo = sorted(p.relative_to(repo) for p in repo.rglob("*") if ".git" not in p.parts)
        after_home = home_files()
        self.assertEqual(after_repo, before_repo)
        self.assertEqual(after_home, before_home, "nothing under ~/.codex, ~/.claude or ~/.gemini")


class RobustnessTest(CodexCase):
    def test_bad_input_answers_neutrally(self):
        for args, stdin in ((["session-pointer.sh"], "not json"), (["../../etc/passwd"], "{}"),
                            (["no-such-hook.sh"], "{}"), ([], "{}"),
                            (["session-pointer.sh"], "[1, 2]"), (["taste-nudge.sh"], "")):
            self.assertEqual(self.run_raw(args, stdin), "", args)

    def test_a_missing_cwd_answers_neutrally(self):
        gone = self.tmp / "gone"
        self.assertIsNone(self.pointer(gone))
        self.assertIsNone(self.nudge(gone, patch(("add", "a.css", "x"))))

    def test_an_unusable_session_id_answers_neutrally(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        command = patch(("update", "app/page.tsx"))
        for session in ("../escape", "a/b", "", None, 7):
            payload = self.edit_payload(repo, command)
            payload["session_id"] = session
            self.assertIsNone(self.run_adapter(payload, "taste-nudge.sh"), session)

    def test_the_adapter_works_under_pythonsafepath(self):
        # PYTHONSAFEPATH=1 (python3 -P) drops the script's folder from sys.path, which a user may set
        # in their shell; the sibling import must still resolve, and the pointer still arrive.
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo, PYTHONSAFEPATH="1")
        self.assertIsNotNone(answer)
        self.assertIn("This repo has UI code", answer["hookSpecificOutput"]["additionalContext"])

    def test_a_patch_without_files_answers_neutrally(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.assertIsNone(self.nudge(repo, "*** Begin Patch\n*** End Patch\n"))
        self.assertIsNone(self.nudge(repo, None))


# ── skills: agents/openai.yaml and the router's Codex lines ────────────────────

def implicit_invocation_off(text: str) -> bool:
    """True when the YAML sets policy.allow_implicit_invocation to false. Codex ignores a YAML it
    cannot parse (fail open), so the file must be plain: a top-level `policy:` line, then an
    indented `allow_implicit_invocation: false`, no tabs."""
    if "\t" in text:
        return False
    lines = text.splitlines()
    try:
        start = lines.index("policy:")
    except ValueError:
        return False
    for line in lines[start + 1:]:
        if line and not line[0].isspace():
            break
        if line.strip() == "allow_implicit_invocation: false":
            return True
    return False


class SkillMetadataTest(unittest.TestCase):
    def test_all_thirteen_vendored_guides_are_kept_off_codexs_implicit_menu(self):
        # The ten router-read guides are reached through the router; the three slash-only extras
        # are user-only by Emil's own design. Codex ignores disable-model-invocation, so each needs
        # the file.
        for guide in (*ROUTER_READ_GUIDES, *SLASH_ONLY_EXTRAS):
            path = ROOT / "skills" / guide / "agents" / "openai.yaml"
            self.assertTrue(path.is_file(), path)
            text = path.read_text()
            self.assertTrue(implicit_invocation_off(text), guide)
            try:
                import yaml
            except ImportError:
                continue
            self.assertIs(yaml.safe_load(text)["policy"]["allow_implicit_invocation"], False, guide)

    def test_the_router_stays_on_the_menu(self):
        self.assertFalse((ROOT / "skills" / "agents-with-taste" / "agents" / "openai.yaml").exists())

    def test_every_skill_is_one_of_the_known_fourteen(self):
        found = {p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file()}
        self.assertEqual(found, {"agents-with-taste", *ROUTER_READ_GUIDES, *SLASH_ONLY_EXTRAS})

    # Short failure messages: assertIn would print the whole file.
    def test_the_router_tells_codex_users_to_approve_the_hooks(self):
        text = (ROOT / "skills" / "agents-with-taste" / "SKILL.md").read_text()
        for needle in ("Codex", "/hooks"):
            self.assertTrue(needle in text, f"agents-with-taste SKILL.md lacks {needle!r}")

    def test_the_router_offers_the_extras_the_codex_way(self):
        text = (ROOT / "skills" / "agents-with-taste" / "SKILL.md").read_text()
        for guide in SLASH_ONLY_EXTRAS:
            for needle in (f"/taste-detector:{guide}", f"$taste-detector:{guide}"):
                self.assertTrue(needle in text, f"agents-with-taste SKILL.md lacks {needle!r}")


class DocsTest(unittest.TestCase):
    def test_the_readme_has_a_codex_section(self):
        text = (ROOT / "README.md").read_text()
        self.assertFalse("coming in 1.3.0" in text, "README still says Codex is coming in 1.3.0")
        for needle in ("codex plugin marketplace add", "/hooks", "agents/openai.yaml"):
            self.assertTrue(needle in text, f"README lacks {needle!r}")


if __name__ == "__main__":
    unittest.main()
