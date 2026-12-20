# todo-md (`todo`)

**Structured Markdown task management (`TODO.md`, `TODO_ARCHIVE.md`) for humans and AI coding agents.**

`todo` (`vitalio/todo-md`) is a zero-dependency Python 3 CLI that turns your repository's
open tasks (`TODO.md`) and completed history (`TODO_ARCHIVE.md`) into an interactive
RPG-style Quest-Log. It tracks dependency chains, highlights what is actionable right now,
and shows what each completed task unlocks next.

## Quick Installation

Install on Linux or macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/vitalio/todo-md/main/install.sh | sh
```

Check for updates, self-update in place, or uninstall:

```bash
todo --update --check
todo --update
todo --uninstall
```

## Quick Start

Initialize `TODO.md` and `TODO_ARCHIVE.md` in your repository and view the Quest-Log:

```bash
todo --init
todo
```

Create, update, and close tasks (mutating commands automatically validate and status-order
`TODO.md`; pass `-c` / `--commit` to also git-commit `TODO*.md`):

```bash
todo --add F "Implement feature X" --next -b 'Goal and acceptance criteria (`src/app.py`).'
todo --status F1 WIP -m "started implementation"
todo --append F1 -b '- [x] Unit tests added'
todo --done F1 -m "a1b2c3d"
```

Wire task dependencies (`--depends`) and drill into the Quest-Log by positional filters,
ready tasks (`-r`), milestone trees (`-t`), search (`-s`), contextual focus (`-F`), or
standalone task file mode (`-f` / `--file`):

```bash
todo --add F "Ship v1 release" --depends "F1 -> F2, F3"
todo -r
todo -t
todo F4 -F
```

## Quest-Log Views

Running `todo` (or `todo <project>`) renders the Quest-Log:

- **Overall progress header**: `<pct>% · ✅ <done>/<total> · <open> open: 🟢 <ready> ready (<count> <emoji> <STATUS>, ..., 🧵 <K> lanes) · ⏳ <blocked> blocked · ⏸️ <held> held · 🔎 <review> review`
  (surfacing `🧵 <K> lanes` when multiple repositories have parallel ready lanes `K > 1`, and omitting zero-count `blocked`, `held`, and `review` segments).
- **Root-anchored chains**: `<pct>% · <done>/<total> · Chain <N> -> <root_ref>: <root_title>:`
  (or `<pct>% · <done>/<total> · ⚡ <steps> steps · Chain <N> -> <root_ref>: <root_title>:` when parallel critical-path steps `max(dag_depth, max_repo_open_count) < open_count`)
  rendered as flat topological rows in execution order by default (with unified dynamic ID/status columns across all chains and `Standalone tasks:`, capping and wrapping extreme outlier `project:ID` refs in-cell), or as nested `<pct>% · <done>/<total> · Sub-chain -> <milestone_ref>: <title>:` trees with 4-char connectors (`├── `, `└── `, `└─► `) under `-t` / `--tree`.
- **Quest Momentum ranking**: ready `WIP` / `REVIEW` / `NEXT` chain finales (`🟢 ready · 🏁 FINAL`) rank first as top `Chain 1..K` entries, followed by chains ordered by bugfix priority (`B*`), active quest momentum / started-chain status floor, status tier (`WIP` -> `REVIEW` -> `NEXT` -> `QUESTION` -> `NEW` -> `HOLD`), velocity, whole-cone size, and root tie-breaker. Shared prerequisites annotate cross-chain membership with `🔗 also in: <other_root_ref>, ...`.
- **Ready queue (`-r` / `--ready`)**: ranks immediately actionable tasks by bugfix prefix, status tier, Quest Momentum continuation, best parent chain rank (tasks advancing `Chain 1` first), multi-chain count, completed prerequisite count, and immediate ready unlocks
  (`[🧵 Lane <1..K>]` / `[⏳ repo #<pos>]` in multi-lane workspace views, plus `🏁 FINAL · ⚡ STAGE · 🔥 COMBO · ⛓️ chain: <N> · 🟢 ready: +<M> · 🔓 unblocks: <K>`, showing `⛓️ chain: <N>` when `N > 1` and `🟢 ready: +<M>` when `M > 0`).
- **Positional selectors & contextual focus (`-F` / `--focused`)**: positional arguments without `--` act as combinable filters (`<project>`, `<ID>` / `<project>:<ID>`, and `<STATUS>`). Without `-F`, only matching tasks/chains are rendered; with `-F`, the full view in scope is rendered with matched tasks in normal styling and non-matching projects/tasks dimmed in gray (`\033[2;3m` / `\033[2m`).
- **Dependency syntax & reverse visibility (`--depends` / `> - **Depends on:**` / `Blocks: ...`)**: `,` (or `;` / repeated `--depends`) separates independent branches while `->` binds tighter as a linear sequence (`--depends "A, B -> C, D -> E"` means `A`, `B -> C`, and `D -> E`).
  Task cards (`todo <ID>`, `--overview`, and full-card `-B` prompts) render `Blocks (<N> open): <ref> <emoji> [<STATUS>], ...` (or `Blocks (<N> direct, <M> transitive): ...`) below `Dependencies (...):`, and `HOLD` rows in `--list` append `[blocks: <ref1>, <ref2>]`.
  When reviewing held tasks (`todo HOLD -B`), promote satisfied, fully scoped tasks to `🎯 [NEXT]` (`todo --promote <ID> -m ...`), move satisfied unscoped tasks to `⚪ [NEW]` (`todo --status <ID> NEW -m ...`), or update waiting notes in place (`todo --status <ID> HOLD -m ...`).
  In orchestrators with `.todo_projects` (`.todo_projects.local` / `TODO_MD_PROJECTS`, including `<project_id>=<path>` aliases), cross-project `<project>:<ID>` dependencies resolve across configured projects while standalone repos remain self-contained (`-p <project>`, positional `<project>`, and `<project>:<ID>` require `.todo_projects`).

## CLI Reference

### Commands

| Command | Description |
| :--- | :--- |
| `todo [PROJECT\|ID\|STATUS...] [opts]` | Print the Quest-Log view for active filters (flat root-anchored chains by default, tree with `-t`/`--tree`, or task card for bare `<ID>...`) |
| `todo <ID>...` / `todo --show <ID>...` | Show `Task:`, `Prefix:`, `Status:`, `Title:`, and `Workdir:` headers plus full Markdown task cards (space- or comma-separated, `<project>:<ID>` and `-s <QUERY>` supported; transparently recovers compacted archive task bodies from Git), ready for `todo -B <ID> \| context \| run` |
| `todo -l` / `todo --list [FILTER...] [opts]` | List tasks in a flat status table in dependency order with dynamically sized ID/status/file columns (wrapping outlier `project:ID` cells cleanly) and `[blocked: ...]` chains (auto-selected when filtering `REVIEW`, `DONE`, `CANCELED`, or `--archive` without `--overview`) |
| `todo --overview [--full]` | Print the Markdown `TODO.md` or workspace overview (full `WIP`/`NEXT`/`QUESTION` or first task, plus compact backlog; bare `todo --full` prints it expanded) |
| `todo [FILTER...] --next-id` | Print the #1 ready `WIP`/`REVIEW`/`NEXT` task ref in chain order within the active filter (`<ID>` locally or `<project>:<ID>` across `.todo_projects`), or the top ready ref in `<ID>`'s queue |
| `todo [FILTER...] --next` | Show full task card for the #1 ready task matching `--next-id` |
| `todo [FILTER...] --last-id` | Print the top/most recent task ID matching the active filter (default status: `NEW`) |
| `todo [FILTER...] --last` | Show full task card for the task matching `--last-id` |
| `todo --projects` | List configured `.todo_projects` orchestrator projects (or the current standalone repository), open task counts, and resolved physical directory paths |
| `todo --ids` | Print highest task IDs in use and next available ID per prefix, followed by the prefix legend |
| `todo --add [<PROJ>] [<PREFIX>] <TITLE> [opts]` | Add a task with an auto-assigned ID; `-b`/`--body` (repeatable, joined with `\n`; use single quotes `-b '...'` or `-b - <<'EOF'` when body contains backticks or `$`) or `stdin` sets the Markdown task body while `--depends` and `-m` manage the `> -` metadata block (`-p PREFIX` default `F`, `-q`/`--quiet`, `--next`, `--status STATUS`, `-m NOTE`, `-b`/`--body 'BODY'\|-`, `--depends SPEC`) |
| `todo --edit <ID>... [opts]` | Update status, title, note, body, or dependencies (`--next`, `--status STATUS`, `-t`/`--title TITLE`, `-m NOTE`, `-b`/`--body 'BODY'\|-` repeatable, `--depends SPEC`; `-b` replaces the Markdown task body while preserving existing `Depends on` and `Note` metadata unless updated or cleared via `--depends ""` or `-m ""`) |
| `todo --append <ID>... [-b\|--body 'TEXT'\|-]` | Append text to the body of task(s) `<ID>...` below any metadata block (from repeatable `-b`/`--body 'TEXT'\|-` or `stdin`) |
| `todo --rename <OLD> <NEW\|P> \| <OLD>=<NEW\|P>...` | Atomically rename task ID(s) across `TODO*.md` (explicit `<NEW_ID>`, allowing swaps/cycles, or single-letter prefix `A-Z` for next free ID) and rewrite `Depends on` and compact ` · depends: ` references |
| `todo --status <ID>... <STATUS> [-m NOTE] [--reopen]` | Set task status (`WIP`, `NEXT`, `QUESTION`, `NEW`, `HOLD`, `REVIEW`, `DONE`, `CANCELED`; `--reopen` if archived) |
| `todo --promote <ID>... [-m NOTE] [--reopen]` | Promote task(s) `<ID>...` to `🎯 [NEXT]` at the top of `TODO.md` (`--reopen` if archived) |
| `todo --reopen <ID>... [--next] [-s\|--status S] [-m NOTE]` | Move archived (`DONE`/`CANCELED`) or `🔎 [REVIEW]` task(s) `<ID>...` into active work in `TODO.md` (default: `NEW` from archive, `WIP` from `REVIEW`, or `NEXT` with `--next`, clearing any prior `Note` metadata unless `-m` is given and transparently recovering compacted archive bodies from Git; use `--status <ID> WIP` or `--promote <ID>` on other active tasks) |
| `todo --done <ID\|REVIEW>... [-m SHA_OR_NOTE] [--archive]` | Transition active non-`D*` task(s) to `🔎 [REVIEW]` in `TODO.md`, or archive `REVIEW`/`D*` task(s) (or with `--archive`) to `TODO_ARCHIVE.md` as `✅ [DONE]`, and print any newly `Unblocked:` tasks |
| `todo --cancel <ID>... [-m REASON]` | Mark `<ID>...` as `❌ [CANCELED]` and move to `TODO_ARCHIVE.md` with `YYYY-MM-DD` archive date |
| `todo --check` | Validate layout, task headings, status badges, unique IDs, dependency syntax/cycles, cross-project refs, forbidden `- Role:` / `- Target files:` lines, and stale completion notes |
| `todo --format` | Migrate or normalize `TODO.md` and `TODO_ARCHIVE.md` (or `-f` standalone file pair) in place into canonical v2 layout (three-part v2 cards separated by `---` in `TODO.md`, and the two-zone rolling archive of top 20 full v2 cards + compact single-line history in `TODO_ARCHIVE.md`) |
| `todo --init [TEXT] [--force]` | Create starter `TODO.md` (with optional project idea from `TEXT` or `stdin`) and `TODO_ARCHIVE.md` |
| `todo --update [--check \| --force]` | Check if a newer version is available (`--check`) or self-update `todo` from GitHub (`vitalio/todo-md`); makes a network call |
| `todo --uninstall` | Remove the installed `todo` binary |
| `todo -V` / `--version` | Print version and exit `0` |
| `todo -h` / `--help` | Print structured usage (`Usage:`, grouped command sections, option and environment tables) and exit `0` |

### Global & Quest-Log Options

| Option | Description |
| :--- | :--- |
| `-C DIR` | Run as if `todo` was started in filesystem directory `DIR` relative to current `PWD` (matching `git -C DIR`) |
| `-p PROJ`, `--project PROJ` | Target `.todo_projects` project name/alias before commands (requires `.todo_projects`; precedence: `-C`/`-p`/`--project` > `TODO_MD_CWD` > `<project>:<ID>` > `cwd`; inside `--add`, `-p PREFIX` sets the task ID prefix) |
| `-f FILE`, `--file FILE` | Target a standalone task file or directory (pairs `TODO.md` with `TODO_ARCHIVE.md`, or `<stem>.md` with `<stem>_ARCHIVE.md`; combines with `-C DIR` / `TODO_MD_PROJECTS` for cross-project `<project>:<ID>` resolution) |
| `--full` | Show full task sections without compacting `NEW`/`HOLD`/`REVIEW` (bare `todo --full` prints the expanded Markdown overview; with `-s`/`--search` prints full matching task cards) |
| `-c`, `--commit` | Git-commit `TODO*.md` after mutating commands (opt-in; creates a git commit) |
| `-B`, `--bundle` | Emit a `context-bundle-protocol` v1 stream across any filter (`todo <ID>... -B`, `todo REVIEW -B`, `todo HOLD -B`, `todo <project> HOLD -B`, `todo --next -B`, `todo --last -B`, `todo <filter> -B`, `todo --overview -B`; read-only) |
| `--plain` | Disable bundle mode (`-B` / `--bundle` takes precedence) |
| `role=ROLE` | Bundle mode explicit role override: emits `Role: ROLE` in the bundle preamble |
| `-F`, `--focused`, `--focus` | Render the full view in scope with matched filter/search tasks in normal styling and non-matching projects/tasks dimmed in gray (`\033[2;3m` / `\033[2m`; prints `Next actionable: <ref>` when focusing a single task ID) |
| `-s`, `--search QUERY` | Search task IDs (`<ID>` and `<project>:<ID>`), titles, and bodies within the active filter (case-insensitive regex, falling back to substring), highlighting matched substrings in bold yellow (`\033[1;93m`) |
| `-t`, `--tree` | Render nested `Sub-chain` milestone trees with 4-char connectors (`├── `, `└── `, `└─► `; default: flat rows in execution order) |
| `-r`, `--ready` | Show only ready tasks ranked by bugfix prefix, status tier, Quest Momentum, best chain rank, chain count, done count, and ready unlocks |
| `--prefix PREFIX` | Show only tasks matching single-letter ID prefix `PREFIX` (`A-Z`) |
| `--status STATUS` | Status filter `WIP\|NEXT\|QUESTION\|NEW\|HOLD\|REVIEW\|DONE\|CANCELED` (also accepted as a positional keyword; `REVIEW`, `DONE`, and `CANCELED` auto-select `--list`) |
| `--archive` | Scope to archived `DONE`/`CANCELED` tasks in `TODO_ARCHIVE.md` (auto-selects `--list`; with `--done`, archives directly to `TODO_ARCHIVE.md`) |
| `--all` | Include both active (`TODO.md`) and archived (`TODO_ARCHIVE.md`) tasks |
| `--include-hold` | Include `HOLD` tasks and branches blocked by `HOLD` in Quest-Log views |
| `-n N`, `--limit N` | Limit displayed rows to `N` |
| `--numbered[=left\|right]` | Add period-free row numbers padded to the widest number (default: no numbers; side default: `left`) |

Mutating commands (`--init`, `--add`, `--edit`, `--append`, `--rename`, `--status`,
`--promote`, `--reopen`, `--done`, `--cancel`, `--format`) serialize `TODO.md` as canonical
three-part v2 cards separated by `---` and maintain a two-zone rolling archive in
`TODO_ARCHIVE.md`: the top 20 archived tasks (`ARCHIVE_FULL_CARD_LIMIT = 20`) remain full
v2 cards separated by `---`, while older archived entries (`>= 20`) compact into a
contiguous single-line Markdown bullet list (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`)
below a single `---` divider, with transparent Git body recovery on `todo <ID>` (`--show`,
`-B`) and `todo --reopen`. Before writing, mutating commands run
`git pull --ff-only --no-rebase --quiet` when the repository has a configured git upstream
(skipped outside a git repository, without an upstream, when `TODO_MD_NO_GIT_PULL=1` is set,
or when tracked files have uncommitted changes), auto-normalize recoverable Markdown quirks
(paired `\`...\`` inside single-backtick spans, double spaces after sentence-ending
punctuation, and trailing unclosed fenced code blocks) while rejecting swallowed shell
expansions and unparsed malformed cards, status-order `TODO.md`, and validate `TODO*.md`
transactionally (restoring touched files byte-for-byte in place on validation failure).

### Environment

| Variable | Description |
| :--- | :--- |
| `TODO_MD_CWD` | Override target directory (default: current directory) |
| `TODO_MD_WORKSPACE` | Override workspace root directory for project discovery and `<project>:<ID>` |
| `TODO_MD_PROJECTS` | Override or specify configured `.todo_projects` file/list for orchestrator chain DAGs |
| `TODO_MD_COMMIT` | Set to `1` to git-commit `TODO*.md` automatically on mutating commands |
| `TODO_MD_NO_COMMIT` | Set to `1` to suppress git commits even when `--commit` / `TODO_MD_COMMIT` is set |
| `TODO_MD_NO_GIT_PULL` | Set to `1` to skip `git pull --ff-only` upstream sync before mutating commands |
| `TODO_MD_BUNDLE` | Set to `1` to emit bundle streams (same as `-B` / `--bundle`) |
| `TODO_MD_PLAIN` | Set to `1` to disable bundle mode unless `-B` / `--bundle` is set (same as `--plain`) |
| `TODO_MD_UPDATE_URL` | Override raw script URL for `--update` |
| `TODO_MD_NAME` | Override installed command name for `install.sh` and `--uninstall` (default: `todo`) |
| `TODO_MD_INSTALL_DIR` | Override target bin directory for `install.sh` and `--uninstall` (default: `~/.local/bin`) |

## Task ID Prefixes

Task IDs are a single uppercase letter plus a number (`F1`, `B3`, `D2`, `L1`):

- `F` — feature (default prefix for `todo --add`).
- `B` — bugfix (ranked ahead of other tasks in the Quest-Log).
- `D` — design task (archived directly to `TODO_ARCHIVE.md` by `todo --done`).
- `L` — legislative rule task (`agents/`, `AGENTS.md`).
- Any other `A-Z` letter is a custom domain prefix.

`todo` manages only tasks, prefixes (`A-Z`), statuses (`WIP`, `NEXT`, `QUESTION`, `NEW`,
`HOLD`, `REVIEW`, `DONE`, `CANCELED`), and dependency graphs. `todo --check` rejects
`- Role:` and `- Target files:` lines across `TODO*.md`; filter views natively with
`--prefix` and `--status` (or positional status keywords).

## Context Bundle Protocol

`todo` is a self-contained producer of `context-bundle-protocol` v1 for agent sessions
(`todo -B <ID> | context | run`). In bundle mode it ensures the paired archive file
(`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) exists beside the active task file when the
parent directory is writable, prints Tier 1 `Bundle-*` transport headers (`Bundle-Protocol: 1`,
`Bundle-Name: vitalio/todo-md`, `Bundle-Command`, `Bundle-Boundary`,
`Bundle-Workdir: <dir>`) and single-line Tier 3 context preamble headers
(`Task: <ID1>[,<ID2>...]`, `Prefix: <P>` and `Status: <S>` when uniform across matched
tasks, `Title: <title>` for a single task, `Dir: <task_dir>`, and `Cmd: <prog>`
auto-resolved to the target project directory when all matched tasks belong to one project,
plus `Role: <role>` only when an explicit `role=<role>` CLI override is passed, without
unprefixed `Workdir`), the embedded `agents/todo.md`
rule fragment (`kind: "rule"`, `id: "vitalio/todo-md:todo"` with `{{cmd:<prog>}}` preserved
for `context` override), and the full task card(s) (for `<ID>...`, `REVIEW`, `HOLD`,
`--next`, and `--last`) or filtered view / overview as a prompt fragment
(`kind: "prompt"`).

- Explicit activation: bundle mode is emitted only when `-B` / `--bundle` (or
  `TODO_MD_BUNDLE=1`, unless overridden by `--plain` / `TODO_MD_PLAIN=1`) is explicitly
  set; standard human/plain output is emitted by default on a TTY and in all pipes
  (`todo | ...`).
- Read-only: `todo <ID>`, plain or in bundle mode, never changes `TODO.md`.
- Role override: `role=<role>` on any bundle invocation emits `Role: <role>` in the bundle
  preamble (`todo -B <ID> role=plan | context | run`).

## License

[MIT](LICENSE)
