# Changelog

## 1.3.0 — 2026-11-30

taste-detector now runs in Codex, with its own files; Claude Code and Antigravity behave as in 1.2.0.

### Added
- **Codex support.** `.codex-plugin/plugin.json` names a Codex-only hooks file,
  `hooks/codex-hooks.json`, so Claude Code's `hooks/hooks.json` never runs in Codex. Both hooks go
  through `hooks/codex_adapter.py`, which wraps the same bash scripts (`TASTE_DETECTOR_HOST=codex`).
- **Session start in Codex:** the pointer to `taste-detector:agents-with-taste`, worded for a model
  that loads a skill by reading its `SKILL.md`, and the missing-impeccable reminder (counted only
  when impeccable's skill is at `.agents/skills/impeccable` in the project or the home folder; not
  repeated after a compact; the offer is asked in plain chat, in the model's first reply: with
  "once this session", as Claude Code and Antigravity have it, Codex's model answered a bare "hi"
  without asking in the live check).
- **First-UI-edit and Swift nudges in Codex**, found by reading the `apply_patch` text (Add, Update,
  Delete and Move, several files per patch). The project is the git root of the session folder.
  Never the Claude-only one-question setup or `wire-impeccable.sh`.
- **`agents/openai.yaml`** for all 13 of Emil's vendored guides (`allow_implicit_invocation:
  false`), a second local change to the vendored folders: the 10 the router reads, and the three
  slash-only extras, which Emil marked user-only and which Codex would otherwise start on its own
  (it ignores `disable-model-invocation`).
- The router skill tells Codex users to approve the hooks in `/hooks` when no line arrived, and
  offers the slash-only extras as `$taste-detector:<name>`.
- README: a Codex install section and its limits. Only the `apply_patch` tool call is seen, and
  hooks need approval again after every plugin update.
- Checked live in the Codex CLI 0.172 (local-checkout install): the pointer, the first-edit nudge
  (also when `apply_patch` is called from Codex's code-mode tool), the reminder line shown to the
  user after the first message, and the hide-files (the model sees only `agents-with-taste`). Not
  yet checked: the `owner/repo` install and the desktop app.
- Tests: `tests/test_codex_adapter.py` (67, including one for `PYTHONSAFEPATH=1`, under which the
  adapter's sibling import used to fail), `tests/hooks.test.sh` (111 checks, 31 new: 25 for the
  Codex host, 6 that pin Claude Code's and Antigravity's wording); `tests/test_agy_adapter.py`
  (46) is unchanged. A differential run of the shared scripts at 1.2.0 and now (3,116 runs over
  hosts, homes and projects) found Claude Code's and Antigravity's output byte-identical; the later
  Codex-only change to the offer's timing is covered by checks that pin "once this session" for
  both.

## 1.2.0 — 2026-11-29

taste-detector needs impeccable, and until now only one narrow Claude Code path ever said so (the
first-edit setup, and only after the user said yes to it); Antigravity never did. This release
reminds until impeccable is installed, offers to install it, and documents the whole install.
Antigravity support, built since 1.1.1, ships in it too.

### Added
- **A reminder while impeccable is missing.** At every session start in a UI repo or an empty
  folder, until impeccable's skill is installed for the tool in use, the user sees one line
  (`taste-detector: impeccable isn't installed, so design checks are off. Install it with npx
  impeccable install --user (needs Node.js), or ask Claude to install it.`), and the model is told
  to offer the install once per session (Yes / Not now) and run
  `cd ~ && npx impeccable install --user -y` on yes, with a timeout of at least 5 minutes: the
  installer takes 2-3 minutes, without `-y` it stops at a prompt, and with Gemini CLI or
  Antigravity on the machine it writes a `.gemini/settings.json` into the folder it runs from. Only
  the tool's own copy counts (Claude Code: the project's or `~/.claude/skills`, or impeccable's
  Claude Code plugin; Antigravity: `~/.gemini/config/skills`), so a Codex copy does not silence
  Claude Code. The reminder is not repeated after a compact, and Codex, which runs these Claude
  hooks until taste-detector ships Codex files, gets the pointer without it. A Swift-only repo is told "taste-detector needs it" rather
  than "design checks are off", since the detector never scans Swift. Declined and backend-only
  repos stay silent. Emil's rules keep working meanwhile.
- **Antigravity shows the line to the user** as a user-only step (`metadata.user_markdown`); the
  offer goes to the model, asked in plain chat.
- **Without `jq`** the pointer prints a fixed answer saying so, instead of nothing. The gate is read
  with `grep`, so a declined repo stays silent without `jq` too.
- **README: a full install section** for each tool: impeccable (with the Node.js check, run once
  per machine, covering every tool the installer finds), the plugin in Claude Code and
  Antigravity, a check that it works, and how to turn it off. Codex is marked "coming in 1.3.0".
- `docs/plans/2026-11-29-reminder-and-codex.md`: the decisions behind 1.2.0 and the planned 1.3.0
  Codex port, with the Codex facts that port needs.
- **Google Antigravity (`agy`) support from the same repo.** `.antigravity-plugin/plugin.json` and a
  root `hooks.json` make the repo an Antigravity plugin too; Claude Code still reads
  `.claude-plugin/` and `hooks/hooks.json`, unchanged. `hooks/agy_adapter.py` runs the existing
  hook scripts with Antigravity's payload rebuilt as the Claude one and answers in Antigravity's
  shape. Install with `agy plugin install <path>`.
- **Antigravity: the session-start pointer**, worded to load the skill by reading its `SKILL.md`
  (Antigravity has no Skill tool), injected at most once per folder every 10 minutes because
  Antigravity fires `SessionStart` in every helper conversation.
- **Antigravity: the first-UI-edit nudge**, finding-aware and once per conversation as in Claude
  Code. Antigravity's `PostToolUse` cannot add a message, so the nudge is queued per conversation
  and delivered by the next `PreInvocation`, just before the model's next step.
- **Antigravity: impeccable's detector after every UI edit.** impeccable's own auto-check does not
  run in Antigravity, so the adapter runs `impeccable detect --json <file>` from the project root
  after each `write_file`/`edit_file` of a UI file (5-second limit) and queues any findings with
  impeccable's triage ask. Skipped silently without impeccable, in a declined project, and for a
  clean, failed or timed-out scan. impeccable's end-of-turn deep pass has no Antigravity
  equivalent: its `hook` subcommand's input is undocumented.
- **Antigravity: `.agy-quiet` marker.** A `.agy-quiet` file in the conversation's folder or above
  it makes the adapter inject, queue and deliver nothing there (measurement directories).
- **A nudge on the first Swift edit.** `.swift` files were outside the nudge's file list, so a
  Swift project such as a SwiftUI app got the session-start pointer but never a nudge. The first
  `.swift` edit of a session now gets its own nudge, with its own once-per-session marker
  (`/tmp/claude-taste-nudge-<session>-swift`), so in a project with both kinds a Swift edit does
  not use up the web nudge, or the reverse. It names `apple-design` for SwiftUI/AppKit motion and
  `write-swift` for the code. It runs no detector and never starts the first-edit setup:
  impeccable's detector reads web files, not Swift (on a `.swift` file it answers `[]`), and the
  setup wires that same web detector. The gate applies as before. Antigravity gets the same
  nudge; its per-edit detector step still scans web files only.
- `tests/test_agy_adapter.py`: 46 stdlib tests for the Antigravity side, run with a temporary
  `HOME` and a fake impeccable; every guarded branch was red-proofed by mutation.
- `tests/hooks.test.sh`: 80 pipe checks, with a `refute` helper for "must not say" checks. It now
  runs against fake home folders with a fake impeccable, so it no longer depends on this machine's
  install (the wiring tests used to skip without one). Every new guard (the Swift branch and
  marker, the reminder's per-tool lookup, wording, compact and Codex skips, the plugin lookup, the
  jq fallback, the setup skips, the wiring no-op) was red-proofed by mutation.

### Changed
- `session-pointer.sh` and `taste-nudge.sh` read `TASTE_DETECTOR_HOST=agy` (set only by the
  adapter): the pointer and nudge name the skill's `SKILL.md`, and the nudge never starts the
  Claude-only setup, which would wire impeccable's Claude Code hooks into `.claude/`.
  `taste-nudge.sh` also takes the impeccable the adapter resolved (`TASTE_DETECTOR_IMPECCABLE`),
  because Antigravity's global copy lives under `~/.gemini/config/skills`.
- `agents-with-taste` and its `reference/first-ui-edit.md` say the impeccable setup flow is Claude
  Code only.
- **The one-question setup is skipped where it can't succeed or isn't needed:** while Claude
  Code's copy of impeccable is missing (the reminder offers the install instead), and wherever
  impeccable's hooks already run for every project: in `~/.claude/settings.json`, where its
  current installer (4.12.0) registers them, or through impeccable's Claude Code plugin. The
  per-project wiring registered them a second time, under a different command string, so Claude
  Code would run both. `wire-impeccable.sh` now wires nothing in those cases and only re-checks the
  files it was given. With a current install, a new user gets the install offer and no setup
  question.
- **The nudge's scan also finds impeccable's Claude Code plugin and the Codex copy**
  (`~/.agents/skills/impeccable`), after the project's and Claude Code's copies; the Antigravity
  detector step finds the Codex copy too.
- **Antigravity: the per-edit detector step stands aside** when impeccable registered its own
  Antigravity hooks in `~/.gemini/config/hooks.json` (impeccable 4.12 does when it finds
  Antigravity), so findings are not reported twice. Older installs keep the step.
- `agents-with-taste` no longer dead-ends when impeccable is missing: it offers the install once
  and picks the moments with `find-animation-opportunities` meanwhile.
- The routing eval's P9 (the wiring path) now needs a machine whose impeccable hooks are not
  global; with a current install it scores the wiring as missing, by design.
- `agents-with-taste`'s routing table has a row for SwiftUI or AppKit motion: `apple-design` for
  the motion rules (its examples are web code, carried over to SwiftUI), plus `write-swift`. No
  vendored guide is written for SwiftUI motion. The reduced-motion check names
  `accessibilityReduceMotion` for SwiftUI and `accessibilityDisplayShouldReduceMotion` for AppKit
  beside `prefers-reduced-motion`.

## 1.1.1 — 2026-10-16

Re-verified against a clean reinstall of impeccable (`npx impeccable install --user`, engine
v0.1.15). The previously downloaded global copy was removed first; the fresh install is
byte-identical in `~/.claude/skills/impeccable`, and the 22 hook tests pass against it. No hook or
skill changes.

## 1.1.0 — 2026-09-22

Restructured so the family actually fires. In the four days after 1.0.0, three real nudges led
to one skill load, and the router's second hop could fail.

- **Fixed: the router named sub-skills by bare name** (`emil-design-eng`, `animate`, …).
  With same-named user-level copies switched off in `skillOverrides`, a bare-name call failed
  with "Skill emil-design-eng is disabled for model invocation". In practice Claude usually used
  the full listed name instead. The router now reads each guide's `SKILL.md` by path, so there is
  no second `Skill()` call left to fail.
- **One entry point.** `agents-with-taste` is the only model-invoked skill; the 10 guides it
  routes to carry `disable-model-invocation: true` (a one-line local change to the vendored
  files, documented in the README) and stay typeable as `/taste-detector:<guide>`. About 1.6k
  tokens a session come off the skill menu, along with ten descriptions that competed with
  impeccable's.
- **Router rewritten** trigger-first around *motion / feel / juice*, with a routing table,
  completion criteria, and the impeccable split stated as where/why vs. how. The description drops
  from 958 to 430 characters. Maintainer notes moved to the README.
- **New `SessionStart` pointer** (`hooks/session-pointer.sh`): one line in repos with UI code and
  in empty folders, silent in backend-only repos and where declined. An always-loaded pointer
  doesn't depend on a description winning the menu match.
- **Gate is on by default.** Only `"declined"` silences the plugin; the greenfield-vs-shipped
  question and the per-session impeccable-setup question are gone.
- **First UI edit in an unwired project** (`reference/first-ui-edit.md`, replacing
  `impeccable-setup.md`): the nudge scans the file with impeccable's detector and starts one
  question. On yes, Claude wires impeccable, then re-checks and applies the guides to *that same
  change*, not only later ones.
- **`hooks/wire-impeccable.sh`**: wires impeccable's own per-project auto-check by symlinking the
  global install and registering the exact hook commands its installer writes. `impeccable install
  --project` downloads a bundle (which timed out when tried) and copies 14 MB into the repo; the
  symlink needs neither. Idempotent, and it gitignores what it adds.
- **Nudge wording** is now finding-aware and names `taste-detector:agents-with-taste` instead of
  the unreachable bare guide names.
- **`tests/hooks.test.sh`**: 22 pipe tests over all three hook scripts, including a mutation-checked
  "no `.gitignore` outside git" case.
- **`tests/eval/`**: a headless routing eval. 1.0.0 → 1.1.0 moved Opus 5.5 from 6/8 to 7/8 and
  Sonnet 5 from 4/8 to 6/8. The new-project prompt went from FAIL to PASS on both models through
  the pointer alone. Fixes driven by the eval:
  - The router loads impeccable first when a request leaves open *which* moments should move
    (juicier, nicer, more polished) and skips it when the user already named the moment.
  - The pointer also covers "what's this effect called?". Sonnet still answers those from memory,
    and less accurately than the `animation-vocabulary` guide.
  - The first-edit flow writes `consented` only when wiring fails, because a wired project is
    never asked again anyway. `wire-impeccable.sh` now says so when a folder isn't a git repo,
    after one run `git init`-ed an empty folder to get the gitignore protection.
  - `wire-impeccable.sh` takes the UI files changed so far and re-checks them itself once
    wiring is done, so covering the first change no longer depends on Claude remembering a step.
    Under a strict P9 (edit → wire → re-check covering that edit), Sonnet 5 passes. Opus 5.5
    re-checked and applied taste but hadn't wired by the 20-turn cap. Headless runs have no
    question tool, so the ask → yes path itself needs a live check.

## 1.0.0 — 2026-09-18

Initial release, developed and verified against `arrow-escape` before this repo existed:

- Vendored all 13 skills from `emilkowalski/skill` at commit `85e8e2363b713506e1d5b6e07a0eb2da66be1bc3`.
- Wrote `agents-with-taste`, the router/gate skill tying them together and explaining the split
  from `impeccable`.
- Wrote `hooks/taste-nudge.sh` + `hooks/hooks.json`: a global `PostToolUse[Edit|Write]` hook that
  runs impeccable's own detector on the just-edited file and tailors a reminder to what it found.
  Two real bugs caught and fixed before this shipped:
  - `impeccable detect` exits 2 (not 0) on real findings — an early draft's
    `$(cmd 2>/dev/null || echo "[]")` treated that as failure, and since impeccable still prints
    its real JSON to stdout on exit 2, the `||` branch ran anyway and concatenated both outputs
    into something that failed JSON validation and silently discarded every finding. Fixed by
    moving `|| true` outside the substitution, so stdout is captured unconditionally regardless of
    exit code.
  - The GitHub archive for a pinned commit extracts to `skills-<sha>`, not `skill-<sha>` as the
    `emilkowalski/skill` URL slug would suggest — any vendoring script that hardcodes the expected
    directory name breaks; use a glob instead.
- Added the three-way impeccable lookup (project-local → this machine's global install → none) so
  the hook works correctly regardless of which of those is true for a given project, since it's
  now installed once per machine rather than hand-wired per project.
