# taste-detector

Emil Kowalski's design-engineering rules for **motion and feel** — how UI and games animate, ease,
spring, respond to touch, and feel juicy — wired to work alongside
[impeccable](https://impeccable.style/). impeccable decides *where* motion belongs and *why*; this
plugin's guides decide *how* it moves.

## How it routes

```
session start ── hooks/session-pointer.sh ── one pointer line in UI/game repos and empty folders
                                              ("motion/feel/juice → load agents-with-taste"),
                                              plus a reminder while impeccable is missing
      │
      ▼
agents-with-taste  (the only taste skill on Claude's menu)
      │  reads the matching guide file(s) directly — no second Skill() hop
      ▼
animate · emil-design-eng · apple-design · mobile-native · animation-vocabulary · …
      ▲
first UI edit ── hooks/taste-nudge.sh ── runs impeccable's detector on the file, names the guide
                                         that fits; where impeccable is installed but its auto-check
                                         isn't wired, starts the one-question setup
                                         (reference/first-ui-edit.md)
first Swift edit ── hooks/taste-nudge.sh ── names apple-design (motion) and write-swift; no scan,
                                            no setup question
```

Hooks only inject context; loading the skill stays Claude's call each time. The pointer and the
nudge make that call's prompt deterministic instead of relying on a skill description out-matching
impeccable's on the menu.

## What's in it

- **`agents-with-taste`** — the router. The only model-invoked skill in the plugin: it checks the
  per-project gate, picks the guide(s) for the task, reads them, and builds to their rules.
- **13 guides**, vendored from [emilkowalski/skill](https://github.com/emilkowalski/skill) at
  commit `85e8e2363b713506e1d5b6e07a0eb2da66be1bc3` (MIT, see `EMIL-KOWALSKI-LICENSE`):
  - read by the router: `emil-design-eng`, `animate`, `animate-expo`, `apple-design`,
    `animation-vocabulary`, `ask-sonner`, `find-animation-opportunities`, `improve-animations`,
    `mobile-native`, `write-swift`
  - slash-only by Emil's own design: `review-animations`, `pick-ui-library`, `prototype`

  Every guide stays typeable as `/taste-detector:<guide>`.
- **`hooks/session-pointer.sh`** (SessionStart) — the pointer line above. Silent in backend-only
  repos and wherever the gate says `declined`. While impeccable's skill is missing for this tool
  (Claude Code: the project's or `~/.claude/skills` copy, or impeccable's Claude Code plugin;
  Codex: the project's or `~/.agents/skills` copy; a copy for another tool doesn't count), the
  same places also get a reminder, every new session until it is
  installed (not again after a compact): a line shown straight to the user, and an instruction for
  the agent to offer the install once per session (`cd ~ && npx impeccable install --user -y`).
  Without `jq` it says that instead.
- **`hooks/taste-nudge.sh`** (PostToolUse on Edit/Write, in Codex on `apply_patch`; once per
  session) — runs impeccable's
  detector on the first UI file edited (project-local copy → Claude Code's global copy →
  impeccable's Claude Code plugin → the Codex copy in `~/.agents/skills` → PATH) and names the guide
  that fits the finding. The first `.swift` edit gets its own nudge, with its
  own once-per-session marker: it names `apple-design` for SwiftUI/AppKit motion and `write-swift`
  for the code, and runs no scan and no setup question, because impeccable's detector reads web
  files, not Swift.
- **`hooks/wire-impeccable.sh`** — wires impeccable's own per-project auto-check by symlinking the
  global install and registering the exact hook commands impeccable's installer writes. No
  download, no 14 MB copy in the repo, idempotent. Run by Claude after the user says yes in the
  first-edit flow, or by hand: `hooks/wire-impeccable.sh <project-dir>`. Claude Code only. When
  impeccable's hooks already run for every project (registered in `~/.claude/settings.json` by
  current `npx impeccable install --user`, or by impeccable's Claude Code plugin), it wires nothing,
  since a second registration would run impeccable twice, and only re-checks the files it was given.
- **`.antigravity-plugin/plugin.json`, `hooks.json` (repo root), `hooks/agy_adapter.py`** — the
  same plugin for Google Antigravity; see [In Antigravity](#in-antigravity-agy).
- **`.codex-plugin/plugin.json`, `hooks/codex-hooks.json`, `hooks/codex_adapter.py`** — the same
  plugin for Codex; see [In Codex](#in-codex). All 13 vendored guides also carry an
  `agents/openai.yaml` for Codex (see *Maintaining*).

## The per-project gate

Taste is **on by default**. `.agents-with-taste/state.local.json` (gitignored, machine-local) only
matters when it says `"declined"` — then both hooks go silent in that repo. Say "no taste here" to
write it, "turn taste on here" to reverse it.

In a project where impeccable is installed for Claude Code but its auto-check isn't wired (neither in
the project, nor in `~/.claude/settings.json`, nor by impeccable's Claude Code plugin) and no answer
is recorded yet, the first UI edit
triggers a single question. Yes → wire impeccable, then re-check *that same change* and apply the
guides to it. No → `declined`, never asked again there. A current impeccable install registers its
hooks for every project, so with one the question doesn't come up. While impeccable is missing, the
question is skipped too: the session-start reminder offers the install instead.

## Install

taste-detector needs two things on your machine: **this plugin** and **impeccable**. Emil
Kowalski's guides are already inside the plugin; there is nothing else to download. The hooks need
`bash` and `jq` (Antigravity and Codex also need `python3`); without `jq`, the session start says
so.

Without impeccable the plugin still applies Emil's motion rules, but design checks are off, and
every session in a UI project starts with a reminder until impeccable is installed.

### 1. Install impeccable (once per machine)

impeccable needs **Node.js 18.19 or newer** (it runs through `npx`). Check with `node --version`;
if that fails or shows an older version, install Node.js from https://nodejs.org first. Run the
install from your home folder:

```
cd ~
npx impeccable install --user
```

It takes 2-3 minutes. From the home folder, because with Gemini CLI or Antigravity on the machine
the installer also writes a `.gemini/settings.json` into the folder you run it from. It installs impeccable for every AI coding tool it finds on your machine
(Claude Code, Codex, Antigravity) and, in Claude Code and Codex, registers impeccable's own checks
for every project (in Antigravity this plugin runs impeccable's detector itself). If you
add a tool later, run it again. You can also skip this step and let the agent do it: when
impeccable is missing, it offers to run the same command for you (with `-y`, so it never waits for
an answer). Already use impeccable as a Claude Code plugin (`/plugin marketplace add
pbakaus/impeccable`)? That counts too; there is nothing else to install. This plugin never forks,
vendors, or patches impeccable.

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

Use `agy plugin install`, not `agy plugin import`: `import` copies the Claude Code version of the
plugin and converts its Claude Code hooks, which skips the Antigravity adapter (seen with 1.1.1).
To update, `git pull` in the clone and run the same `agy plugin install` again: it replaces the
installed copy (checked with 1.1.1 → 1.3.0).

**Codex**

```
codex plugin marketplace add furkanzt/claude-taste-detector
codex plugin add taste-detector@taste-detector
```

Both were run with Codex 0.172, from GitHub as above and from a local checkout (`codex plugin
marketplace add <path>`). OpenAI's docs only describe the marketplace step (the desktop app has its own plugin screen). Then approve the plugin's hooks:
open `/hooks` in the CLI, or Settings > Hooks in the desktop app. Codex skips a plugin's hooks
until you trust them, and asks again after every plugin update, because its approval covers every
file in the plugin. Codex's hooks need `python3` (they run through `hooks/codex_adapter.py`).

#### In Codex

- **What runs.** At session start in a UI repo or an empty folder, the pointer to
  `taste-detector:agents-with-taste` (and the impeccable reminder, until impeccable's skill is at
  `<project>/.agents/skills/impeccable` or `~/.agents/skills/impeccable`; not repeated after a
  compact). Codex runs the session start when your first message starts the first turn, so the
  reminder line (`↳ Hook · taste-detector: …` in the CLI) shows right after that message, and the
  agent is told to ask about the install in its first reply. After the first UI edit of a session,
  the nudge to load the skill; a Swift edit gets the Swift nudge. The project is the git root of the
  session's folder.
- **What does not run.** No per-edit detector (impeccable's installer registers its own Codex hooks
  for every project), no one-question setup, no `wire-impeccable.sh`.
- **Limits.** Only the `apply_patch` tool call is seen: a patch applied through the shell tool and
  files written by shell commands fire no hook. Plugins with hooks cannot go in OpenAI's public
  plugin directory. Checked live in the Codex CLI 0.172; the desktop app is not yet checked.
- **The 13 guides.** Each of Emil's 13 vendored guides carries an `agents/openai.yaml` with
  `allow_implicit_invocation: false`, so Codex never starts one on its own: the router skill reads
  the ten by path, and the user picks the three extras from the `$` list (typing `$taste-detector`
  lists them as `review-animations (taste-detector)` and so on). Checked live: Codex's model sees only
  `agents-with-taste`.

### 3. Check that it works

1. Open a project that has UI code (for example a `.tsx`, `.css` or `.swift` file).
2. Start a new session and ask: *"Make the save button's press feel better."*
3. The agent should say it is loading `agents-with-taste` and name the guide it reads (for a
   button press: `animate` and its recipes).
4. If impeccable is missing, you see the reminder line at the start of the session instead of
   silence.

Optional, Claude Code only: to prove impeccable's own auto-check runs, follow "Prove the wiring
fires" in `skills/agents-with-taste/reference/first-ui-edit.md`.

### Turning it off in one project

Say *"no taste here"*. Both hooks go silent in that project; say *"turn taste on here"* to
reverse it.

## In Antigravity (`agy`)

The same repo is also an Antigravity plugin. Antigravity reads `.antigravity-plugin/plugin.json`
and the `hooks.json` at the repo root; Claude Code keeps reading `.claude-plugin/` and
`hooks/hooks.json`, which are unchanged. Install it with:

```
agy plugin install <path to this repo>
```

The skills keep their names: `/taste-detector:agents-with-taste` and `/taste-detector:<guide>`.
The root `hooks.json` runs every hook through `hooks/agy_adapter.py`. The adapter turns
Antigravity's JSON into the Claude Code payload the existing scripts read (`write_file` becomes
`Write`, `edit_file` becomes `Edit`), runs them, and answers in Antigravity's shape. Antigravity
has no `CLAUDE_PROJECT_DIR`, so the project is the git root of the conversation's folder (the
folder itself outside git).

What runs:

- **The session-start pointer**, worded for Antigravity: it names the skill's `SKILL.md` path,
  because Antigravity loads a skill by reading that file (or by the user typing
  `/taste-detector:agents-with-taste`), not with a Skill tool. Antigravity fires `SessionStart` in
  every helper conversation too, so the pointer is injected at most once per folder every 10
  minutes.
- **The impeccable reminder**, as in Claude Code, while Antigravity's own copy
  (`~/.gemini/config/skills/impeccable`) is missing: the line for the user arrives as a user-only
  step (`metadata.user_markdown`, which Antigravity shows without sending it to the model), and the
  install offer as a model step, asked in plain chat.
- **The first-UI-edit nudge**, finding-aware as in Claude Code, once per conversation, and the
  Swift nudge on the first `.swift` edit. They arrive one step late: Antigravity's `PostToolUse`
  cannot add a message for the model, so the text is queued per conversation and a
  `PreInvocation` hook injects it just before the model's next step.
- **impeccable's detector after every UI edit**, for impeccable installs whose own auto-check does
  not run in Antigravity. Older installs write Gemini CLI hooks into `~/.gemini/settings.json`,
  which Antigravity never reads. impeccable 4.12 and newer, when it finds Antigravity, registers its
  own hooks in `~/.gemini/config/hooks.json`; then this step stands aside, so nothing is reported
  twice. Otherwise, after each `write_file` or `edit_file` of a web UI file (not
  `.swift`, which the detector cannot read) the adapter runs `impeccable detect --json <file>`
  from the project root, with a 5-second limit, and queues any findings for the model with
  impeccable's triage ask (fix, suppress with a reason, or leave, and say which). A clean scan
  says nothing. impeccable is looked up in the project's
  `.claude/skills/impeccable`, then `~/.gemini/config/skills/impeccable`, then
  `~/.claude/skills/impeccable`, then `~/.agents/skills/impeccable`, then `PATH`; without it, this
  step is skipped silently.

What does not run, and why:

- **The one-question setup and `wire-impeccable.sh`.** They wire impeccable's *Claude Code* hooks
  into `.claude/settings.local.json` and link `.claude/skills/impeccable`: the wrong tool for
  Antigravity, and Claude files in the project. In Antigravity impeccable counts as not wired, and
  the nudge is the plain finding-aware one. The skill's setup reference says the same, so the model
  does not run the script by hand.
- **impeccable's end-of-turn deep pass** (its `Stop` hook in Claude Code). The stand-in above
  covers only the per-edit check: it uses `impeccable detect`, whose interface is documented.
  impeccable's `hook` subcommand, which runs both checks in Claude Code, has no documented input
  format (`impeccable hook --help` prints nothing), so the adapter does not call it.
- **The routing eval** (`tests/eval/`) drives Claude Code only.

The gate works as in Claude Code: `"declined"` silences the pointer, the nudge and the detector
step. A file named `.agy-quiet` in the conversation's folder or any folder above it marks a
measurement directory: there the adapter injects, queues and delivers nothing.

State: the queue and the per-folder stamps go to `$PLUGIN_DATA`, else
`~/.gemini/config/taste-detector-state`; the nudge's once-per-session marker is the same
`/tmp/claude-taste-nudge-<conversation id>` file Claude Code uses (`…-swift` for the Swift nudge). Every inner step has a limit
below the timeouts in the root `hooks.json`, so a slow step answers neutrally instead of being
killed, and the adapter never blocks. `agy plugin validate .` (agy 1.5.18) passes with three
warnings. One says `hooks/hooks.json` is never loaded, which is right: that file is Claude Code's.
The other two are about size: Antigravity loads only the first 24,000 bytes of a skill body, and
`emil-design-eng` and `write-swift` are longer. The router reads guides as files, so this matters when one of them
is typed as a slash command. Whether Antigravity honours `disable-model-invocation: true` on the
ten router-read guides is not checked. The queue, quiet-marker and dedup code is adapted from the
author's tdd-bdd-harness plugin (MIT).

## Maintaining

**Relationship to impeccable.** impeccable owns layout, colour, type, UX/IA, accessibility and
design audits; this plugin owns motion and feel. Treat impeccable as a black box you configure —
never merge it into this plugin or edit its files.

**Local change to the vendored guides.** The 10 router-read guides carry one added frontmatter
line, `disable-model-invocation: true`, so they stay off Claude's skill menu (about 1.6k tokens a
session) and are reached through the router. When re-vendoring a newer commit of Emil's skills,
re-apply that line to the same 10 and re-diff by hand — the pinned commit makes each update a
deliberate, reviewed pull. A second local change: all 13 vendored folders (the 10 above and the
three slash-only extras, which Emil marked user-only) carry an `agents/openai.yaml`
(`policy: allow_implicit_invocation: false`), which keeps them off Codex's implicit skill menu;
Codex ignores `disable-model-invocation`. Keep both when re-vendoring. The GitHub archive for a
pinned commit extracts to `skills-<sha>`, not `skill-<sha>`; glob for it.

**Releasing.** Bump `version` in all three manifests (`.claude-plugin/`, `.antigravity-plugin/`,
`.codex-plugin/`; a test checks they match), add a `CHANGELOG.md` entry, commit,
push. Everyone with the marketplace added picks it up on their next Claude Code startup.

**Tests.** `tests/hooks.test.sh` pipe-tests all three hook scripts against throwaway fixtures and
fake home folders with a fake impeccable, so it never depends on, or touches, this machine's install.
`python3 tests/test_agy_adapter.py` (stdlib only) tests the Antigravity side: the manifests, the
root `hooks.json`, the adapter, the queue and the detector step, with a temporary `HOME` and a fake
impeccable, never agy, a model, `~/.claude` or `~/.gemini`. `python3 tests/test_codex_adapter.py`
does the same for Codex: the manifest and its hooks file, the adapter (apply_patch parsing, the
reminder, the nudges), the 13 `agents/openai.yaml` files and the docs.
`EVAL_PROJECT=<path> tests/eval/run.sh <label> <installed|repo> [model …]` is the routing eval (`EVAL_PROJECT`: the UI project its prompts were written for, which is copied, never changed). It runs the prompts in
`tests/eval/prompts.tsv` headlessly against throwaway copies of a UI project, then scores whether
Claude reached `agents-with-taste`, the right guide, and impeccable, and whether it stayed quiet on
the negative controls. `repo` loads this working tree in place of the installed plugin, so a change
can be proven before it ships. Heavy prompts cost roughly $2–5 each on Opus; `EVAL_ONLY="P2|P5"`
re-runs just the ones you touched. Headless sessions have no question tool, so the first-edit
*question* can only be checked live; P9 answers "yes" inside its prompt to test the wiring path.
P9 needs a machine whose impeccable hooks are not global: with a current impeccable install the
setup is skipped by design, and P9 scores the wiring as missing.

## Relationship to `claude-agenting`

Separate concern, separate repo, on purpose — [`claude-agenting`](https://github.com/furkanzt/claude-agenting)
governs subagent model/effort routing and workflow cost; this one governs design taste. Neither
depends on the other.

## License

MIT — see `LICENSE`. That covers this repo's own original content: the `agents-with-taste` skill
and the `hooks/` and `tests/` directories. It does not cover the vendored
`skills/{emil-design-eng,animate,animate-expo,apple-design,animation-vocabulary,ask-sonner,
find-animation-opportunities,improve-animations,mobile-native,pick-ui-library,prototype,
review-animations,write-swift}/` directories, which are Emil Kowalski's own work — also MIT, under
his own copyright; see `EMIL-KOWALSKI-LICENSE`. They are vendored unmodified except for the one
frontmatter line and the added `agents/openai.yaml` described under *Maintaining*.
