# taste-detector: missing-dependency reminder and Codex port — grilling decisions (2026-11-29)

## Facts found (the original questions)
- Emil Kowalski's 13 guides are vendored inside the plugin: nothing separate to download.
- impeccable is a separate install. Without it the pointer, the router skill and all guides work; lost: the
  first-edit scan, impeccable's per-project auto-check, the "impeccable picks where motion goes" step.
- Claude Code tells the user only on a narrow path (first web UI edit → setup question that never says
  impeccable is missing → on Yes the script prints the install line). Once per project. "No" also turns
  Emil's rules off. Antigravity never tells the user.
- Antigravity port: built, 39 tests pass, `agy plugin validate` passes, installed locally; 4 commits unpushed.
- Codex: no Codex files, but Codex falls back to `.claude-plugin/` + `hooks/hooks.json` (half-working,
  untested). Research: the session scratchpad (codex-research.md, not kept).

## Decisions
| # | Decision |
|---|---|
| Q1 | Audience: anyone installing from GitHub (fresh machine, nothing installed). |
| Q2 | impeccable is **required**: people install the plugin for Emil + impeccable together. |
| Q3 | Build a Codex port now. |
| Q4 | While impeccable is missing, Emil's rules keep working, and the plugin reminds. |
| Q5 | The agent offers to install impeccable (asks; runs `npx impeccable install --user` on yes). |
| Q6 | Reminder at every session start (UI repos incl. Swift, empty folders) until installed. |
| Q7/Q12 | Both channels: a line shown straight to the user + a hidden instruction so the agent asks once per session (Yes / Not now). Approved wording below. |
| Q8 | Codex gets its own files: `.codex-plugin/plugin.json`, a Codex hooks file, an adapter (edited files parsed from `apply_patch`, cwd/git root as project, Codex wording, never the Claude-only setup). Claude files unchanged. |
| Q9 | Add `agents/openai.yaml` (`allow_implicit_invocation: false`) to the 10 router-read guides; README documents it as a second local change to the vendored folders. |
| Q10 | Two releases: **1.2.0** = Antigravity (built) + reminder in Claude Code and Antigravity + README install section (Codex marked "coming in 1.3.0"). **1.3.0** = Codex port + README Codex part. Push stays the owner's call. |
| Q11/Q13 | README gets a full install section per tool, on top of the in-tool reminder. Draft approved: see the appendix. |
| Q14 | Shared understanding confirmed, including the consequences listed below. Next: agree the 1.2.0 scope before any edit. |
| Q15 | The Swift-nudge work ships in 1.2.0 (committed by its own session as dfecdf6, 0d8d0b9, 17bfdc7). |
| Q16 | This record lives in the repo (this file). |

## Defaults accepted without objection
- impeccable lookup also checks `~/.agents/skills/impeccable` (Codex copy). **Two separate checks:**
  - *Scan* (run `impeccable detect`): any copy will do — project, the tool's own global copy, another
    tool's copy, `PATH`.
  - *Reminder* (is impeccable installed for THIS tool?): only the tool's own skill copy counts —
    Claude Code: project `.claude/skills/impeccable` or `~/.claude/skills/impeccable`; Antigravity:
    `~/.gemini/config/skills/impeccable`; Codex: `~/.agents/skills/impeccable`. A Codex-only copy must
    not silence Claude Code's reminder.
- While impeccable is missing, the first-edit setup question is skipped (it cannot succeed); the reminder replaces it.
- "No" to the setup question still means taste-detector off in that project.
- Missing `jq` / `python3` reported the same way (behaviour to be tested first).
- Declined projects stay silent, the reminder included.
- Codex: no extra per-edit detector (impeccable's own Codex hook does it); no per-project setup question;
  `agents-with-taste` tells the agent to mention `/hooks` approval when no taste-detector line arrived;
  slash-only extras offered via `/skills` or `$` mention once the working form is checked.

## Approved reminder wording (Claude Code; Antigravity/Codex say "ask the agent", asked in plain chat)
- User line: `taste-detector: impeccable isn't installed, so design checks are off. Install it with npx impeccable install --user (needs Node.js), or ask Claude to install it.`
- Model instruction: `[taste-detector] impeccable is not installed on this machine, and taste-detector needs it for design checks. Ask the user once this session, with the question tool: "impeccable is missing, and taste-detector needs it for design checks. Install it now? I'll run npx impeccable install --user (needs Node.js)." Options: Yes (Recommended) / Not now. On yes, run it and report the result in one line; if it fails because Node.js is missing, say so and point to https://nodejs.org. On "Not now", don't ask again this session. Meanwhile keep applying taste-detector:agents-with-taste to motion work.`

## Consequences the owner accepted with the summary
- The only way to stop the reminder without installing is "no taste here", which also turns Emil's rules off.
- A new Claude Code user can get two questions in the first session: install impeccable, then (on the
  first UI edit) the per-project setup.
- "Both channels" is conditional: where the user-visible line turns out not to show (Claude Code at
  SessionStart, Codex), the fallback is the agent instruction alone.
- Until 1.3.0, Codex's fallback to the Claude files loads the new Claude-worded reminder.
- In a Swift-only repo, "design checks are off" is wrong (the detector never scans Swift): there the
  line says "impeccable isn't installed, and taste-detector needs it." with the same install part.

## Checks at build time (facts, not decisions)
- `npx impeccable install --user` has never been run by an agent. Run it in a throwaway `HOME`: does
  it prompt and hang without a terminal (the research found a `-y` flag)? It writes copies and global
  hooks for every tool, so the approved question's "I'll run npx impeccable install --user" may need
  `-y` and a clause saying what it installs; show the owner any change.
- README lines marked "(verify)", including "one run installs for all three tools" and the
  `agy plugin import` warning (true only while the Antigravity commits are unpushed).
- Claude Code `systemMessage` really shows at SessionStart; agy 1.5.18 `user_markdown`; Codex rendering.
- Codex install end to end, hook approval, the "plugin hooks are desktop-only" doc conflict.
- Hook behaviour without `jq`.
- Whether impeccable installed mid-session is seen at once or only from the next session.
- The Swift-nudge work is committed (dfecdf6, 0d8d0b9, 17bfdc7): 1.2.0 builds on top of it.

## Build results (1.2.0, 2026-11-29)
- `npx impeccable install --user` (impeccable 4.12.0, engine 0.1.32), run with no terminal in a
  throwaway home holding only `~/.claude`: no hang (its "Install target" prompt took the default,
  "Detected only"), exit 0, **133 s** (mostly the download). It installed for the detected tool only,
  wrote impeccable's agents to `~/.claude/agents`, and registered its hooks (SessionStart,
  PostToolUse `Edit|Write`, Stop) **for every project in `~/.claude/settings.json`**. `-y` accepts the
  detected defaults without prompting; `--providers=` picks tools.
- Consequences built into 1.2.0: the agent runs `npx impeccable install --user -y` with a 5-minute
  timeout; the README says the installer covers the tools it finds; the per-project setup is skipped
  where impeccable's hooks are global (it used to wire them a second time); `wire-impeccable.sh`
  then wires nothing.
- Live check, Claude Code (2026-11-30): a throwaway project whose own SessionStart hook ran the
  new `session-pointer.sh` with a fake home (no impeccable) showed the user, at session start:
  `SessionStart:startup says: taste-detector: impeccable isn't installed, so design checks are off.
  Install it with npx impeccable install --user (needs Node.js), or ask Claude to install it.`
  So the `systemMessage` line reaches the user. The agent's install question was not observed.
- Not verified live: whether Antigravity shows `metadata.user_markdown` (documented in agy 1.5.18;
  needs a home folder without impeccable to see). Where it doesn't show, only the agent's offer remains.
- For 1.3.0: impeccable's installer also registers Codex hooks for every project (seen in
  `~/.codex/hooks.json`), so the Codex port needs no setup step, as decided.
- Second round of checks (after the advisor's review):
  - The shipped `npx impeccable install --user -y` ran with no terminal in 89 s and 35 s (cached).
  - With `~/.gemini/config` alone, the installer saw Gemini CLI and installed to `~/.gemini/skills`.
    With `~/.gemini/antigravity` present (as on a real Antigravity machine), it also installed to
    `~/.gemini/config/skills/impeccable` (the path the agy reminder checks) and registered its own
    Antigravity hooks (PostToolUse on `write_file|edit_file|…`, Stop) in `~/.gemini/config/hooks.json`.
    The adapter's per-edit detector now stands aside in that case.
  - With Gemini CLI or Antigravity detected, it also writes `.gemini/settings.json` into the current
    folder, so the install offer runs it from the home folder (`cd ~ && …`).
  - impeccable is also a Claude Code plugin (`pbakaus/impeccable` marketplace, plugin `impeccable`,
    skill at `<installPath>/skills/impeccable`, hooks for every project). It now counts as installed
    and wired, found through `~/.claude/plugins/installed_plugins.json`.
  - The reminder is skipped after a compact (once per session) and under Codex's fallback to the
    Claude hooks (where it could never clear). Node.js 18.19+ is impeccable's stated minimum.

## Codex facts for 1.3.0 (research, 2026-11-29; Codex CLI 0.171 / release rust-v0.172.0)
Sources: https://learn.chatgpt.com/docs/hooks, https://learn.chatgpt.com/docs/build-skills,
https://developers.openai.com/codex/plugins/build, https://agent-plugins.org/schemas/1.0.0/plugin.schema.json,
and `openai/codex` source: `codex-rs/core-plugins/src/{manifest,loader,marketplace}.rs`,
`codex-rs/exec-server-protocol/src/protocol.rs`, `codex-rs/config/src/hook_config.rs`,
`codex-rs/core/tests/suite/hooks.rs`, `codex-rs/skills/src/{parser,metadata}.rs`. Docs were moving from
developers.openai.com to learn.chatgpt.com; re-check before building.
- **Manifest:** `.codex-plugin/plugin.json` (or a root `plugin.json` declaring the agent-plugins.org
  `$schema`); without either, Codex falls back to `.claude-plugin/plugin.json`. It also reads
  `.claude-plugin/marketplace.json`. Only `name` is effectively required; skills default to `skills/`,
  hooks to `hooks/hooks.json`. A root `hooks.json` (Antigravity's) is never read by Codex.
- **Install:** `codex plugin marketplace add owner/repo`, then `codex plugin add taste-detector@taste-detector`
  (not tested end to end).
- **Hooks:** SessionStart, PostToolUse, PreToolUse, UserPromptSubmit, Stop. Matcher `Edit|Write` matches
  `apply_patch`, but the payload says `tool_name: "apply_patch"`; `tool_input.command` is the whole patch
  (no `file_path`): parse the `*** Add File:` / `*** Update File:` lines, multi-file patches included.
  `hookSpecificOutput.additionalContext` reaches the model; `systemMessage` is "shown as a warning" (rendering
  unverified). Plugin hooks get `PLUGIN_ROOT` and `CLAUDE_PLUGIN_ROOT`; no project-dir variable (use `cwd`
  or its git root). The user must approve plugin hooks in `/hooks`, again after an update changes them.
  The plugin docs call plugin hooks desktop-only; the hooks page lists them as a general scope (conflict).
- **Skills:** found in `.agents/skills` and `~/.agents/skills`; plugin skills are named `plugin:skill`.
  `disable-model-invocation` is ignored; use `agents/openai.yaml` with
  `policy.allow_implicit_invocation: false`. No body size limit found (the skill list has a budget of about 2%
  of the context). Skills are typed via `/skills` or a `$` mention, not as slash commands.
- **impeccable:** its installer (flags `--providers=`, `--user`, `--no-hooks`, `-y`) writes a Codex copy to
  `~/.agents/skills/impeccable` and Codex hooks to `~/.codex/hooks.json` (PostToolUse on
  `Edit|Write|apply_patch` + a Stop deep pass), so a second detector run from this plugin would double-report.

## Appendix: approved README install draft

Approved in Q13. It replaces the README's current "## Install" section in 1.2.0 (the Codex part
says "coming in 1.3.0" until then). Lines marked "(verify)" are tested live before they go in.

~~~~markdown
<!-- DRAFT for review: replaces the README's current "## Install" section. The Codex part ships
     with 1.3.0; until then the section says "Codex: coming in 1.3.0". Lines marked (verify) are
     checked live before they go into the README. -->

## Install

taste-detector needs two things on your machine: **this plugin** and **impeccable**. Emil
Kowalski's guides are already inside the plugin; there is nothing else to download.

Without impeccable the plugin still applies Emil's motion rules, but design checks are off, and
every session in a UI project starts with a reminder until impeccable is installed.

### 1. Install impeccable (once per machine, covers every tool)

impeccable needs **Node.js** (it runs through `npx`). Check with `node --version`; if that fails,
install Node.js from https://nodejs.org first.

```
npx impeccable install --user
```

One run installs impeccable for Claude Code, Codex and Antigravity. (verify: seen on one Mac that
has all three tools) You can also skip this step
and let the agent do it: when impeccable is missing, it offers to run this command for you.

### 2. Install taste-detector in your tool

**Claude Code**

```
/plugin marketplace add furkanzt/claude-taste-detector
/plugin install taste-detector@taste-detector
```

**Antigravity (`agy`)**

```
git clone https://github.com/furkanzt/claude-taste-detector
agy plugin install ./claude-taste-detector
```

Use `agy plugin install`, not `agy plugin import`: `import` copies the Claude Code version, which
has no Antigravity hooks. (verify: true while the Antigravity commits are unpushed; re-check after
the 1.2.0 push)

**Codex**

```
codex plugin marketplace add furkanzt/claude-taste-detector
codex plugin add taste-detector@taste-detector
```

Then open `/hooks` in Codex and approve taste-detector's hooks. Codex asks again after each update
that changes them; until you approve, the plugin's skills work but its hooks stay silent. (verify)

### 3. Check that it works

1. Open a project that has UI code (for example a `.tsx`, `.css` or `.swift` file).
2. Start a new session and ask: *"Make the save button's press feel better."*
3. The agent should say it is loading `agents-with-taste` and name the guide it reads (for a
   button press: `animate` and its recipes).
4. If impeccable is missing, you see the reminder line at the start of the session instead of
   silence.

Optional, Claude Code only: to prove impeccable's own auto-check is wired in a project, follow
"Prove the wiring fires" in `skills/agents-with-taste/reference/first-ui-edit.md`.

### Turning it off in one project

Say *"no taste here"*. Both hooks go silent in that project; say *"turn taste on here"* to
reverse it.
~~~~
