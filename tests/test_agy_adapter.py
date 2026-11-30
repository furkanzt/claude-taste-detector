"""The Antigravity side of the plugin: hooks/agy_adapter.py, the root hooks.json and the
.antigravity-plugin manifest.

One repo serves both agents. Claude Code reads .claude-plugin/plugin.json and hooks/hooks.json;
Antigravity (agy) reads .antigravity-plugin/plugin.json and the root hooks.json, which runs every
hook through agy_adapter.py. The adapter turns agy's camelCase payload into the Claude payload the
existing hook scripts expect, runs them, and answers in agy's shape.

These tests never run agy or a model and never touch ~/.claude or ~/.gemini: every run gets a
temporary HOME, a temporary queue dir, a PATH without impeccable, and a fake impeccable script.

usage: python3 tests/test_agy_adapter.py      (stdlib only; pytest runs it too)
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTER = ROOT / "hooks" / "agy_adapter.py"
sys.path.insert(0, str(ROOT / "hooks"))

RUN_ID = uuid.uuid4().hex[:8]

# A stand-in for impeccable's CLI. `detect --json <file>` reports gradient-text for a file that
# mentions "gradient", bounce-easing for one that mentions "bounce", nothing otherwise, and exits
# 2 on findings as the real one does. SLOW makes it hang, BROKEN exits 1 (target not scanned)
# with findings on stdout anyway, MANY gives 15 findings. Every call is logged with its working directory.
FAKE_IMPECCABLE = """#!/bin/bash
echo "$* @ $PWD" >> "$(dirname "$0")/calls.log"
[ "$1" = detect ] || exit 0
shift
[ "$1" = --json ] && shift
f="$1"
grep -q SLOW "$f" && sleep 30
if grep -q BROKEN "$f"; then
  printf '[{"antipattern":"gradient-text","file":"%s","line":1}]\\n' "$f"; exit 1
fi
if grep -q MANY "$f"; then
  printf '['; for i in $(seq 1 15); do [ $i -gt 1 ] && printf ','
  printf '{"antipattern":"rule-%s","file":"%s","line":%s}' $i "$f" $i; done; echo ']'; exit 2
fi
if grep -q gradient "$f"; then
  printf '[{"antipattern":"gradient-text","file":"%s","line":1}]\\n' "$f"; exit 2
fi
if grep -q bounce "$f"; then
  printf '[{"antipattern":"%s","file":"%s","line":2}]\\n' "${FAKE_RULE:-bounce-easing}" "$f"; exit 2
fi
echo '[]'
"""


class AdapterCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(os.path.realpath(self._tmp.name))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.queue = self.tmp / "queue"

    def tearDown(self):
        self._tmp.cleanup()
        for sentinel in glob.glob(f"/tmp/claude-taste-nudge-tdagy-{RUN_ID}-*"):
            os.remove(sentinel)

    # ── fixtures ────────────────────────────────────────────────────────────
    def conv(self, name="main"):
        return f"tdagy-{RUN_ID}-{self.id().rsplit('.', 1)[-1]}-{name}"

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

    def install_impeccable(self, where=None):
        """A fake impeccable at <where>/scripts/impeccable (default: agy's global skills dir)."""
        base = where or self.home / ".gemini" / "config" / "skills" / "impeccable"
        script = base / "scripts" / "impeccable"
        script.parent.mkdir(parents=True, exist_ok=True)
        (base / "SKILL.md").write_text("---\nname: impeccable\n---\n")
        script.write_text(FAKE_IMPECCABLE)
        script.chmod(0o755)
        return script

    def calls(self, script):
        log = script.parent / "calls.log"
        return log.read_text().splitlines() if log.exists() else []

    def payload(self, event, cwd, conv=None, **extra):
        data = {"hookEventName": event, "conversationId": conv or self.conv(), "cwd": str(cwd),
                "workspacePaths": [str(cwd)], "modelName": "gemini-test"}
        data.update(extra)
        return data

    def edit(self, cwd, path, conv=None, tool="write_file"):
        args = ({"Path": str(path), "Content": "x"} if tool == "write_file"
                else {"Path": str(path), "Target": "a", "Replacement": "b"})
        return self.payload("PostToolUse", cwd, conv, toolCall={"name": tool, "args": args})

    def env(self, **extra):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("CLAUDE_", "TASTE_DETECTOR_", "PLUGIN_"))}
        env.update(HOME=str(self.home), PATH="/usr/bin:/bin",
                   TASTE_DETECTOR_AGY_QUEUE_DIR=str(self.queue))
        env.update(extra)
        return env

    def run_adapter(self, payload, *args, cwd=None, stdin=None, **env):
        raw = stdin if stdin is not None else json.dumps(payload)
        result = subprocess.run([sys.executable, str(ADAPTER), *args], input=raw,
                                capture_output=True, text=True, env=self.env(**env),
                                timeout=60, cwd=cwd or ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def deliver(self, cwd, conv=None):
        return self.run_adapter(self.payload("PreInvocation", cwd, conv, invocationNum=1),
                                "--deliver")

    @staticmethod
    def injected(answer):
        return " ".join(step["systemMessage"]["systemMessage"]
                        for step in answer.get("injectSteps", []))

    @staticmethod
    def user_lines(answer):
        return [step["systemMessage"]["metadata"]["user_markdown"]
                for step in answer.get("injectSteps", [])
                if step.get("systemMessage", {}).get("metadata", {}).get("user_markdown")]

    def pointer(self, cwd, conv=None):
        return self.run_adapter(self.payload("SessionStart", cwd, conv), "session-pointer.sh")


# ── manifests and the root hooks.json ──────────────────────────────────────────

class ManifestTest(AdapterCase):
    def test_the_antigravity_manifest_matches_the_claude_plugin(self):
        claude = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
        agy_manifest = json.loads((ROOT / ".antigravity-plugin" / "plugin.json").read_text())
        self.assertEqual(agy_manifest["name"], claude["name"])
        self.assertEqual(agy_manifest["version"], claude["version"])

    def test_the_root_hooks_run_every_hook_through_the_adapter(self):
        hooks = json.loads((ROOT / "hooks.json").read_text())["taste-detector"]
        self.assertEqual(set(hooks), {"SessionStart", "PostToolUse", "PreInvocation"})
        self.assertIn("agy_adapter.py session-pointer.sh", json.dumps(hooks["SessionStart"]))
        self.assertIn("agy_adapter.py --deliver", json.dumps(hooks["PreInvocation"]))
        (group,) = hooks["PostToolUse"]
        self.assertEqual(group["matcher"], "write_file|edit_file")
        self.assertIn("agy_adapter.py taste-nudge.sh", json.dumps(group))
        self.assertIn("agy_adapter.py --impeccable-check", json.dumps(group))

    def test_the_claude_hooks_file_keeps_its_two_events(self):
        claude_hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(claude_hooks), {"SessionStart", "PostToolUse"})
        self.assertEqual(claude_hooks["PostToolUse"][0]["matcher"], "Edit|Write")

    def test_the_inner_budgets_stay_below_every_agy_hook_timeout(self):
        import agy_adapter
        hooks = json.loads((ROOT / "hooks.json").read_text())["taste-detector"]
        # --deliver runs no git and no script; the check runs git then impeccable's detector;
        # every other command runs git then one hook script.
        budgets = {"--deliver": 0,
                   "--impeccable-check": agy_adapter.GIT_TIMEOUT_SECONDS
                   + agy_adapter.DETECT_TIMEOUT_SECONDS}
        hooks_seen = [hook for groups in hooks.values() for group in groups
                      for hook in group.get("hooks", [group])]
        self.assertEqual(len(hooks_seen), 4)
        for hook in hooks_seen:
            target = hook["command"].split()[-1]
            budget = budgets.get(target, agy_adapter.GIT_TIMEOUT_SECONDS
                                 + agy_adapter.HOOK_TIMEOUT_SECONDS)
            self.assertLess(budget, hook["timeout"], hook["command"])


# ── SessionStart: the pointer line ─────────────────────────────────────────────

class SessionStartTest(AdapterCase):
    def test_a_ui_repo_gets_the_pointer_with_the_skill_path(self):
        repo = self.project(files={"app/page.tsx": "export default 1\n"})
        text = self.injected(self.pointer(repo))
        self.assertIn("This repo has UI code", text)
        self.assertIn(f"by reading {ROOT}/skills/agents-with-taste/SKILL.md", text)

    def test_an_empty_folder_gets_the_new_project_line(self):
        empty = self.project("empty", git=False)
        text = self.injected(self.pointer(empty))
        self.assertIn("Empty project", text)
        self.assertIn("skills/agents-with-taste/SKILL.md", text)

    def test_a_backend_only_repo_stays_silent(self):
        repo = self.project(files={"main.py": "print(1)\n"})
        self.assertEqual(self.pointer(repo), {})

    def test_a_declined_repo_stays_silent(self):
        repo = self.project(files={"app/page.tsx": "export default 1\n"})
        self.decline(repo)
        self.assertEqual(self.pointer(repo), {})

    def test_a_subfolder_is_judged_by_its_git_root(self):
        repo = self.project(files={"app/page.tsx": "1\n", "server/main.py": "1\n"})
        self.assertIn("This repo has UI code", self.injected(self.pointer(repo / "server")))

    def test_helpers_in_the_same_folder_get_no_second_pointer(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.assertIn("UI code", self.injected(self.pointer(repo, self.conv("main"))))
        for helper in ("helper-1", "helper-2"):
            self.assertEqual(self.pointer(repo, self.conv(helper)), {})

    def test_the_dedup_is_per_folder_and_expires_after_ten_minutes(self):
        repo = self.project("a", files={"app/page.tsx": "1\n"})
        other = self.project("b", files={"app/page.tsx": "1\n"})
        self.pointer(repo, self.conv("a"))
        self.assertIn("UI code", self.injected(self.pointer(other, self.conv("b"))))
        stamps = list(self.queue.glob("session-*.stamp"))
        self.assertEqual(len(stamps), 2)
        old = time.time() - 601
        for stamp in stamps:
            os.utime(stamp, (old, old))
        self.assertIn("UI code", self.injected(self.pointer(repo, self.conv("c"))))

    def test_a_symlinked_folder_shares_its_dedup_stamp(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        link = self.tmp / "link-to-repo"
        link.symlink_to(repo)
        self.assertIn("UI code", self.injected(self.pointer(repo, self.conv("a"))))
        self.assertEqual(self.pointer(link, self.conv("b")), {})

    def test_stamps_older_than_a_day_are_pruned(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.queue.mkdir()
        old = self.queue / "session-0000000000000000.stamp"
        old.touch()
        stale = time.time() - 2 * 86400
        os.utime(old, (stale, stale))
        self.pointer(repo)
        self.assertFalse(old.exists())

    def test_without_impeccable_the_user_sees_a_line_and_the_model_gets_the_offer(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo)
        self.assertEqual(self.user_lines(answer), [
            "taste-detector: impeccable isn't installed, so design checks are off. Install it with "
            "npx impeccable install --user (needs Node.js), or ask the agent to install it."])
        steps = answer["injectSteps"]
        self.assertEqual(steps[0]["systemMessage"]["systemMessage"], "", "the user line is user-only")
        text = self.injected(answer)
        self.assertIn("Ask the user once this session, in plain chat", text)
        self.assertIn("npx impeccable install --user -y", text)
        self.assertIn("This repo has UI code", text)
        self.assertNotIn("question tool", text)

    def test_antigravitys_own_copy_silences_the_reminder(self):
        self.install_impeccable()
        repo = self.project(files={"app/page.tsx": "1\n"})
        answer = self.pointer(repo)
        self.assertEqual(self.user_lines(answer), [])
        self.assertNotIn("is not installed", self.injected(answer))
        self.assertIn("This repo has UI code", self.injected(answer))

    def test_claude_codes_copy_does_not_count_for_antigravity(self):
        self.install_impeccable(self.home / ".claude" / "skills" / "impeccable")
        repo = self.project(files={"app/page.tsx": "1\n"})
        self.assertEqual(len(self.user_lines(self.pointer(repo))), 1)

    def test_a_quiet_marker_in_the_folder_or_above_silences_the_pointer(self):
        repo = self.project(files={"app/page.tsx": "1\n"})
        (repo / ".agy-quiet").write_text("")
        (repo / "sub").mkdir()
        self.assertEqual(self.pointer(repo), {})
        self.assertEqual(self.pointer(repo / "sub", self.conv("sub")), {})


# ── PostToolUse: the first-UI-edit nudge, queued and delivered on PreInvocation ──

class NudgeTest(AdapterCase):
    def nudge(self, cwd, path, conv=None, tool="write_file", **kw):
        return self.run_adapter(self.edit(cwd, path, conv, tool), "taste-nudge.sh", **kw)

    def ui_repo(self, text="export default 1\n", rel="app/page.tsx"):
        repo = self.project(files={rel: text})
        return repo, repo / rel

    def test_the_first_ui_edit_queues_the_plain_nudge_never_the_claude_setup(self):
        repo, page = self.ui_repo()
        self.assertEqual(self.nudge(repo, page), {})
        text = self.injected(self.deliver(repo))
        self.assertIn("UI file edited", text)
        self.assertIn(f"by reading {ROOT}/skills/agents-with-taste/SKILL.md", text)
        self.assertNotIn("First UI edit in this project", text)
        self.assertNotIn("wire-impeccable", text)
        self.assertFalse((repo / ".claude").exists(), "no Claude files in the project")
        self.assertFalse((repo / ".gitignore").exists())

    def test_the_nudge_is_delivered_once_and_only_to_its_own_conversation(self):
        repo, page = self.ui_repo()
        self.nudge(repo, page, self.conv("a"))
        self.assertEqual(self.deliver(repo, self.conv("b")), {})
        self.assertIn("UI file edited", self.injected(self.deliver(repo, self.conv("a"))))
        self.assertEqual(self.deliver(repo, self.conv("a")), {})

    def test_the_nudge_fires_once_per_conversation(self):
        repo, page = self.ui_repo()
        self.nudge(repo, page, self.conv("a"))
        self.deliver(repo, self.conv("a"))
        self.nudge(repo, page, self.conv("a"))
        self.assertEqual(self.deliver(repo, self.conv("a")), {})
        self.nudge(repo, page, self.conv("helper"))
        self.assertIn("UI file edited", self.injected(self.deliver(repo, self.conv("helper"))))

    def test_a_motion_finding_names_the_motion_guides(self):
        fake = self.install_impeccable()
        repo, css = self.ui_repo(".b { transition: bounce; }\n", "app/site.css")
        self.nudge(repo, css, tool="edit_file")
        text = self.injected(self.deliver(repo))
        self.assertIn("impeccable flagged motion issues in site.css (bounce-easing)", text)
        self.assertIn("SKILL.md", text)
        self.assertIn(f"detect --json {css} @ {repo}", self.calls(fake))

    def test_another_finding_is_named_too(self):
        self.install_impeccable()
        repo, css = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        self.nudge(repo, css)
        self.assertIn("impeccable flagged gradient-text in site.css", self.injected(self.deliver(repo)))

    def test_a_relative_path_is_resolved_against_the_conversation_cwd(self):
        self.install_impeccable()
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        # The conversation sits in app/, below the git root the scripts run in, and agy runs
        # hooks from the plugin directory: only the conversation's cwd resolves the path.
        payload = self.edit(repo / "app", "site.css")
        self.assertEqual(self.run_adapter(payload, "taste-nudge.sh", cwd=ROOT), {})
        self.assertIn("gradient-text in site.css", self.injected(self.deliver(repo / "app")))

    def test_a_non_ui_file_is_ignored(self):
        repo, _ = self.ui_repo()
        (repo / "lib.ts").write_text("1\n")
        self.nudge(repo, repo / "lib.ts")
        self.assertEqual(self.deliver(repo), {})

    def test_a_swift_edit_queues_the_swift_nudge_without_a_scan(self):
        fake = self.install_impeccable()
        repo = self.project(files={"Sources/App.swift": "// bounce gradient\n"})
        self.nudge(repo, repo / "Sources" / "App.swift")
        text = self.injected(self.deliver(repo))
        self.assertIn("Swift file edited (App.swift)", text)
        self.assertIn("write-swift", text)
        self.assertIn(f"by reading {ROOT}/skills/agents-with-taste/SKILL.md", text)
        self.assertEqual(self.calls(fake), [], "impeccable's detector reads no Swift")

    def test_a_declined_project_gets_nothing(self):
        repo, page = self.ui_repo()
        self.decline(repo)
        self.nudge(repo, page)
        self.assertEqual(self.deliver(repo), {})

    def test_nothing_is_queued_from_inside_a_quiet_tree(self):
        repo, page = self.ui_repo()
        (repo / ".agy-quiet").write_text("")
        self.assertEqual(self.nudge(repo, page), {})
        self.assertFalse((self.queue / f"{self.conv()}.json").exists())

    def test_a_queued_nudge_is_not_delivered_inside_a_quiet_tree(self):
        repo, page = self.ui_repo()
        self.nudge(repo, page)
        (repo / "eval").mkdir()
        (repo / "eval" / ".agy-quiet").write_text("")
        self.assertEqual(self.deliver(repo / "eval"), {})

    def test_impeccable_is_looked_up_project_agy_claude_codex_then_path(self):
        repo, css = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        on_path = self.install_impeccable(self.tmp / "pathpkg")
        installs = [lambda: on_path,
                    lambda: self.install_impeccable(self.home / ".agents" / "skills" / "impeccable"),
                    lambda: self.install_impeccable(self.home / ".claude" / "skills" / "impeccable"),
                    lambda: self.install_impeccable(),
                    lambda: self.install_impeccable(repo / ".claude" / "skills" / "impeccable")]
        fakes = []
        # Each step adds a higher-priority copy; only the newest one may be called.
        for step, install in enumerate(installs):
            fakes.append(install())
            before = [len(self.calls(fake)) for fake in fakes]
            self.nudge(repo, css, self.conv(f"step{step}"), PATH=f"{on_path.parent}:/usr/bin:/bin")
            grew = [len(self.calls(fake)) > n for fake, n in zip(fakes, before)]
            self.assertEqual(grew, [False] * step + [True], step)

    def test_impeccable_on_path_is_the_last_resort(self):
        repo, _ = self.ui_repo(".t { background: linear-gradient(); }\n", "app/site.css")
        css = repo / "app" / "site.css"
        on_path = self.install_impeccable(self.tmp / "pathpkg")
        self.nudge(repo, css, PATH=f"{on_path.parent}:/usr/bin:/bin")
        self.assertTrue(self.calls(on_path))
        self.assertIn("gradient-text", self.injected(self.deliver(repo)))

    def test_parallel_enqueues_and_deliveries_lose_nothing(self):
        queue = self.queue / "conv-1.json"
        common = (f"import sys; sys.path.insert(0, {str(ROOT / 'hooks')!r}); import agy_adapter, json\n"
                  f"from pathlib import Path\npath = Path({str(queue)!r})\n")
        writer = common + "for i in range(30):\n    agy_adapter.enqueue(path, f'{sys.argv[1]}-{i}')\n"
        reader = common + ("got = []\nfor _ in range(400):\n"
                           "    got += [s['systemMessage']['systemMessage'] for s in "
                           "agy_adapter.deliver(path).get('injectSteps', [])]\nprint(json.dumps(got))\n")
        procs = [subprocess.Popen([sys.executable, "-c", writer, f"w{n}"]) for n in range(6)]
        deliverer = subprocess.Popen([sys.executable, "-c", reader], stdout=subprocess.PIPE, text=True)
        for proc in procs:
            self.assertEqual(proc.wait(timeout=60), 0)
        got, _ = deliverer.communicate(timeout=60)
        import agy_adapter
        delivered = json.loads(got) + [s["systemMessage"]["systemMessage"]
                                       for s in agy_adapter.deliver(queue).get("injectSteps", [])]
        expected = {f"w{n}-{i}" for n in range(6) for i in range(30)}
        self.assertEqual(sorted(delivered), sorted(expected))

    def test_delivery_without_a_queue_creates_nothing(self):
        repo = self.project()
        self.assertEqual(self.deliver(repo, self.conv("nobody")), {})
        self.assertFalse(self.queue.exists(), "no folder or lock file when nothing is queued")


# ── PostToolUse: impeccable's detector after every UI edit (its auto-check stand-in) ──

class ImpeccableCheckTest(AdapterCase):
    def check(self, cwd, path, conv=None, tool="write_file", **kw):
        return self.run_adapter(self.edit(cwd, path, conv, tool), "--impeccable-check", **kw)

    def css_repo(self, text):
        repo = self.project(files={"app/site.css": text})
        return repo, repo / "app" / "site.css"

    def test_every_ui_edit_with_findings_queues_the_findings(self):
        fake = self.install_impeccable()
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        for tool in ("write_file", "edit_file"):
            self.assertEqual(self.check(repo, css, tool=tool), {})
            text = self.injected(self.deliver(repo))
            self.assertIn("impeccable's detector flagged app/site.css: line 1 gradient-text", text)
            self.assertIn("Triage each", text)
            self.assertIn(f'"{fake}" detect "{css}"', text)
        self.assertEqual(len(self.calls(fake)), 2)

    def test_the_detector_runs_from_the_project_root(self):
        fake = self.install_impeccable()
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        self.check(repo / "app", css)
        (call,) = self.calls(fake)
        self.assertEqual(call, f"detect --json {css} @ {repo}")

    def test_a_clean_file_queues_nothing(self):
        fake = self.install_impeccable()
        repo, css = self.css_repo(".ok { color: #111; }\n")
        self.assertEqual(self.check(repo, css), {})
        self.assertTrue(self.calls(fake))
        self.assertFalse((self.queue / f"{self.conv()}.json").exists())

    def test_without_impeccable_nothing_happens(self):
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        self.assertEqual(self.check(repo, css), {})
        self.assertEqual(self.deliver(repo), {})

    def test_impeccables_own_agy_hooks_make_the_check_step_aside(self):
        fake = self.install_impeccable()
        hooks = self.home / ".gemini" / "config" / "hooks.json"
        hooks.write_text(json.dumps({"impeccable": {"PostToolUse": [{"matcher": "write_file|edit_file",
                         "hooks": [{"type": "command", "command": f"'{fake}' hook"}]}]}}))
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        self.assertEqual(self.check(repo, css), {})
        self.assertEqual(self.calls(fake), [], "impeccable's own hook checks the edit")
        self.assertEqual(self.deliver(repo), {})

    def test_other_agy_hooks_do_not_count_as_impeccables(self):
        fake = self.install_impeccable()
        (self.home / ".gemini" / "config" / "hooks.json").write_text('{"bridge": {"Stop": []}}')
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        self.check(repo, css)
        self.assertTrue(self.calls(fake))

    def test_a_non_ui_file_is_not_scanned(self):
        fake = self.install_impeccable()
        repo = self.project(files={"lib.ts": "gradient\n"})
        self.check(repo, repo / "lib.ts")
        self.assertEqual(self.calls(fake), [])

    def test_a_swift_file_is_not_scanned(self):
        fake = self.install_impeccable()
        repo = self.project(files={"App.swift": "// gradient\n"})
        self.check(repo, repo / "App.swift")
        self.assertEqual(self.calls(fake), [])
        self.assertEqual(self.deliver(repo), {})

    def test_a_declined_project_is_not_scanned(self):
        fake = self.install_impeccable()
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        self.decline(repo)
        self.check(repo, css)
        self.assertEqual(self.calls(fake), [])
        self.assertEqual(self.deliver(repo), {})

    def test_a_quiet_tree_is_not_scanned(self):
        fake = self.install_impeccable()
        repo, css = self.css_repo(".t { background: linear-gradient(); }\n")
        (repo / ".agy-quiet").write_text("")
        self.check(repo, css)
        self.assertEqual(self.calls(fake), [])

    def test_an_unscannable_file_queues_nothing(self):
        self.install_impeccable()
        repo, css = self.css_repo("BROKEN gradient\n")
        self.check(repo, css)
        self.assertEqual(self.deliver(repo), {})

    def test_a_slow_detector_is_cut_off_and_queues_nothing(self):
        import agy_adapter
        self.install_impeccable()
        repo, css = self.css_repo("SLOW gradient\n")
        started = time.monotonic()
        self.assertEqual(self.check(repo, css), {})
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, agy_adapter.DETECT_TIMEOUT_SECONDS + 3)
        self.assertEqual(self.deliver(repo), {})

    def test_a_long_list_is_capped(self):
        self.install_impeccable()
        repo, css = self.css_repo("MANY\n")
        self.check(repo, css)
        text = self.injected(self.deliver(repo))
        self.assertIn("line 10 rule-10", text)
        self.assertNotIn("rule-11", text)
        self.assertIn("and 5 more", text)


class RobustnessTest(AdapterCase):
    def test_a_broken_payload_or_unknown_hook_answers_empty(self):
        for args, stdin in ((["session-pointer.sh"], "not json"), (["../../etc/passwd"], "{}"),
                            (["no-such-hook.sh"], "{}"), ([], "{}"),
                            (["session-pointer.sh"], "[1, 2]")):
            self.assertEqual(self.run_adapter(None, *args, stdin=stdin), {}, args)


if __name__ == "__main__":
    unittest.main()
