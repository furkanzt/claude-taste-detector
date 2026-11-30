# Changelog

## Unreleased

### Added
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
- `tests/test_agy_adapter.py`: 41 stdlib tests for the Antigravity side, run with a temporary
  `HOME` and a fake impeccable; every guarded branch was red-proofed by mutation.
- `tests/hooks.test.sh`: 8 Swift pipe tests (30 in all), with a `refute` helper for "must not say"
  checks. Each new guard (the `.swift` case, the separate marker, the Swift branch, the gate) was
  red-proofed by mutation.

### Changed
- `session-pointer.sh` and `taste-nudge.sh` read `TASTE_DETECTOR_HOST=agy` (set only by the
  adapter): the pointer and nudge name the skill's `SKILL.md`, and the nudge never starts the
  Claude-only setup, which would wire impeccable's Claude Code hooks into `.claude/`.
  `taste-nudge.sh` also takes the impeccable the adapter resolved (`TASTE_DETECTOR_IMPECCABLE`),
  because Antigravity's global copy lives under `~/.gemini/config/skills`. With neither variable
  set, Claude Code's output for web UI files is byte-identical to 1.1.1 (`.swift` files now get
  the Swift nudge, under Added).
- `agents-with-taste` and its `reference/first-ui-edit.md` say the impeccable setup flow is Claude
  Code only.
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
