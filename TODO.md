# 🎯 [NEXT] F90: Remove legacy todo_md binary migration shims and output strings

- Depends on: F88 -> B15
- Bump: `PATCH`
- Remove post-ADR-0004 legacy `todo_md` migration code across `src/`, `install.sh`, and `tests/` (retaining canonical `TODO_MD_*` environment variables):
  - `src/header.py`, `src/cli.py`, & `install.sh`: remove `LEGACY_REPO_MARKER = "todo_md-repo: vitalio/todo_md"`, `_remove_legacy_binary()`, `self_file.name == "todo_md"` target redirection in `cmd_update()`, and `todo_md` legacy binary lookup/removal in `cmd_uninstall()` and `install.sh` (updating the `mktemp` prefix in `install.sh` to `todo_install.XXXXXX`).
  - `src/render.py` & `src/render_chain.py`: replace `"No todo_md projects found under ..."` with `"No todo projects found under ..."`.
  - `tests/`: remove legacy `todo_md` binary cutover assertions in `tests/test_cli.py` and clean up stale `todo_md` / `run_block` fixture directory names and comments across `tests/test_*.py`.
- Rebuild `./todo` via `python3 build.py` and verify `python3 -m unittest` passes.

# 🎯 [NEXT] F93: Implement repo-exclusive parallel execution lanes and critical-path metrics in Quest-Log

- Depends on: D6
- Depends on: F88 -> B15 -> F90
- Bump: `MINOR`
- Implement repo-exclusive parallel execution lanes (`Lane 1..K`, `threads: K`) and chain critical-path step metrics (`steps = max(dag_depth, max_repo_open_count)`) in `src/chains.py`, `src/render_chain.py`, and `src/render.py`:
  - **Repo-exclusive lane model (`src/chains.py`)**:
    - Group active ready tasks (and active `WIP` tasks) by resolved repository path (`proj_dir.resolve()`) in global `plan_execution_chains()` rank order.
    - Assign the top-ranked actionable task per repository (or the repository's active `WIP` task) to parallel execution lane `Lane 1..K` (`wavefront_threads = K`), and assign subsequent ready tasks in the same repository their per-repository queue position (`repo_queue_pos = 2, 3, ...`).
    - For each execution chain `comp_open`, compute `dag_depth` (longest directed open-node path length along `act_prereqs` within `comp_open`), `max_repo_open_count` (maximum open tasks belonging to a single repository in `comp_open`), and `critical_path_steps = max(dag_depth, max_repo_open_count)`.
  - **Progressive Quest-Log rendering (`src/render_chain.py`, `src/render.py`)**:
    - Overall progress header: when `wavefront_threads > 1` (multi-repository workspace/orchestrator views with parallel ready lanes), surface `🧵 <K> lanes` inside the `🟢 <ready> ready (...)` segment.
    - Chain headers: when `critical_path_steps < open_count` (indicating parallel compression within the chain), render `<pct>% · <done>/<total> · ⚡ <steps> steps · Chain <N> -> <root_ref>: <root_title>:` (omitting redundant step counts in single-lane linear chains where `steps == open_count`).
    - Ready view (`todo -r` / `--ready`): annotate each repository's primary lane task with `[🧵 Lane <1..K>]` and same-repository queued ready tasks with `[⏳ repo #<pos>]` when multiple ready tasks or multiple lanes exist.
- Update `agents/todo.md`, `README.md`, and add unit tests in `tests/test_chain.py`.

- Record the implemented repo-exclusive parallel lane (`Lane 1..K`) and critical-path step invariant concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget.

# 🎯 [NEXT] F92: Implement reverse dependency visibility (Blocks: ...) and explicit HOLD review workflow

- Depends on: D3
- Depends on: F88 -> B15 -> F90
- Bump: `MINOR`
- Implement reverse dependency visibility (`Blocks: ...`) and explicit `HOLD` review support across `src/dag.py`, `src/render.py`, `src/bundle.py`, `src/header.py`, `agents/todo.md`, and `README.md`:
  - **Reverse dependency summary (`src/dag.py`, `src/render.py`)**:
    - Add `format_blocked_dependents_summary(base_dir, task_id, explicit_dir=...)` backed by the cached `build_execution_chain_dag()` in `discovery_session()`.
    - Collect open downstream dependents (excluding satisfied/terminal `DONE`, `CANCELED`, and `REVIEW` tasks) both locally and across `.todo_projects` when invoked from an orchestrator (preserving the strict one-way boundary where child repositories never scan parent directories).
    - In task cards (`--show` / `todo <ID>`, `--overview`, and full-card `-B` prompts), render `Blocks (<N> open): <ref> <emoji> [<STATUS>], ...` (or `Blocks (<N> direct, <M> transitive): <ref> <emoji> [<STATUS>], ...` when transitive open dependents exceed direct open dependents) immediately below `Dependencies (...):` (or standalone when the task has no prerequisites of its own).
    - In flat table views (`-l` / `--list`, e.g. `todo HOLD -l`), append a compact `[blocks: <ref1>, <ref2>]` suffix on `HOLD` rows that block open tasks.
  - **Explicit `HOLD` review bundle & workflow (`src/bundle.py`, `agents/todo.md`)**:
    - In `src/bundle.py`, include `HOLD` filter bundles (`todo HOLD -B`, `todo <project> HOLD -B`) among full-card bundle modes (alongside `<ID>...`, `REVIEW`, `--next`, `--last`) so `todo HOLD -B` emits every held task's full Markdown section, waiting note, `Dependencies:`, and `Blocks:` summary in the bundle prompt.
    - Document the explicit `HOLD` review contract and transition rules in `agents/todo.md` and `README.md`: promote satisfied, fully scoped tasks to `🎯 [NEXT]` (`--promote <ID> -m ...`), move satisfied unscoped tasks to `⚪ [NEW]` (`--status <ID> NEW -m ...`), or update waiting notes in place (`--status <ID> HOLD -m ...`).
- Add unit tests in `tests/test_deps.py`, `tests/test_commands.py`, and `tests/test_bundle.py`.

- Record the implemented `Blocks: ...` and `todo HOLD -B` full-card bundle behavior concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget (without adding role workflow instructions to `agents/todo.md`).

# 🎯 [NEXT] F91: Implement standalone task file mode (-F / --file) and automatic active/archive file creation

- Depends on: D2
- Depends on: F88 -> B15 -> F90
- Bump: `MINOR`
- Implement `-F <path>` / `--file <path>` and automatic active/archive task file creation across `src/workspace.py`, `src/parser.py`, `src/dag.py`, `src/render.py`, `src/render_chain.py`, `src/commands.py`, `src/cli.py`, and `src/header.py`:
  - **Canonical file-pair resolution (`src/workspace.py`)**:
    - Without `-F`: resolve `(base_dir / "TODO.md", base_dir / "TODO_ARCHIVE.md")` under `PWD` or `-C <dir>` (`TODO_MD_CWD`).
    - With `-F <path>` / `--file <path>`: require explicit `-F` / `--file` (never guess positional `.md` arguments). If `<path>` is an existing directory (or ends with `/`), resolve `(<path>/TODO.md, <path>/TODO_ARCHIVE.md)`; if `<path>` is a file named `TODO.md` (case-insensitive), pair it with sibling `TODO_ARCHIVE.md`; for any other filename `<stem>.md` (or `<name>`), pair it with sibling `<stem>_ARCHIVE.md` (or `<name>_ARCHIVE.md`) in the same parent directory.
    - When `-F <path>` is combined with `-C <dir>` (or `TODO_MD_PROJECTS`), resolve cross-project `<project>:<ID>` dependency references against the configured `.todo_projects` registry of `-C <dir>` / `TODO_MD_PROJECTS` while reading and mutating the `-F <path>` task file pair (preserving the strict one-way discovery boundary from `F89`).
  - **Automatic file creation & archive-optional reads (`src/commands.py`, `src/parser.py`)**:
    - On first use via `--init` or `--add` (both in default directory mode and `-F <path>` mode), automatically create parent directories if needed and initialize both the active task file and its paired archive file if they do not exist yet.
    - On archiving transitions (`--done` moving a `REVIEW` / `D*` / `L*` task or `--done --archive`, and `--cancel`), automatically create the paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) beside the active file if absent and move the task section there.
    - Allow all read-only views, `--check`, and in-file mutations (`--edit`, `--append`, `--rename`, `--status`, `--promote`, and first-step `--done` transitioning to `🔎 [REVIEW]`) to succeed even when the paired archive file does not exist on disk (treating the archive as empty without creating an empty file on read-only operations).
    - Skip Git `_sync_upstream()` and `_git_commit_todo()` auto-commit hooks when operating on a `-F <path>` file outside a Git work tree or non-standard filename unless explicitly tracked.
- Update `src/header.py` (`-h` / `--help`), `agents/todo.md`, `README.md`, and add unit tests in `tests/test_cli.py`, `tests/test_parser.py`, and `tests/test_commands.py`.

- Record the implemented `-F` / `--file` file-pair resolution invariant concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in workspace or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, `-n`/`--limit`, and `-w`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()`, `cmd_last()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.

# 🔎 [REVIEW] B15: Fix flag-value dispatch collisions, orchestrator REVIEW/bundle scoping, alias search, and stale usage strings — *Fixed flag-value dispatch collisions, orchestrator REVIEW/bundle scoping, alias search, and compacted agents/todo.md*

- Depends on: F88
- Bump: `PATCH`
- Fix the review findings from `F88` across `src/cli.py`, `src/commands.py`, `src/parser.py`, `src/render.py`, `install.sh`, `AGENTS.md`, and `tests/`:
  - **Option-argument safe CLI dispatch (`src/cli.py`)**:
    - Parse option arguments (`-C <dir>`, `-p|--project <proj>`, `-m|--note|--reason <text>`, `-b|--body <text>`, `-t|--title <text>`, `-d|--depends <spec>`, `-s|--search <query>`, `--prefix <P>`, `--status <S>`, `-n|--limit <N>`) and command positional arguments token-by-token in `_dispatch()` and `_extract_session_role()` instead of scanning raw `args` with `if "<flag>" in args` or comprehension stripping, so option values or titles matching flag names (such as `-m "--check"`, `-b "--full"`, `-b "-B"`, `-b "-h"`, `-b "-H"`, `-s "-h"`, `-s "-H"`, or `-s "role=work"`) are never misinterpreted as CLI flags or `role=<role>` overrides.
  - **Orchestrator scope consistency for `REVIEW`, `-l` / `--overview` bundles, and `--done REVIEW` (`src/cli.py`)**:
    - In an orchestrator repository (with `.todo_projects`), ensure `todo REVIEW` (auto-selected `--list`), `todo DONE`, `todo CANCELED`, `todo --archive`, `todo -l`, and `todo --overview` (and their `-f` / `-B` combinations) use the same project scope for both view rendering and `_collect_filtered_tasks()` bundle preamble assembly so `todo REVIEW` lists `REVIEW` tasks across configured `.todo_projects` (matching the overall Quest-Log header, `todo REVIEW -B`, and `todo REVIEW --last-id`) and `todo REVIEW -l -B` never emits mismatched `Task:`/`Workdir:` preamble headers against a single-repo prompt body.
    - In `todo --done REVIEW` from an orchestrator without an explicit project filter, scan configured `.todo_projects` (matching `todo REVIEW -B`) when archiving `REVIEW` tasks.
  - **Project alias (`<project_id>=<path>`) search parity (`src/cli.py`, `src/render.py`, `src/parser.py`)**:
    - Pass the resolved project display/alias label (`project_display_name()`) into `task_matches_pattern()`, `cmd_show()`, `_show_tasks()`, `_collect_filtered_tasks()`, `resolve_last_task_id()`, `cmd_list()`, and `cmd_summary()` so `-s <alias>:<ID>` matches consistently in single-card search (`todo <alias>:<ID> -s <alias>:<ID>`), bundles (`-B`), `--last-id` / `--last`, and single-project `-l` / `--overview` views.
  - **Usage/error strings, `install.sh`, `AGENTS.md` & dead code cleanup (`src/commands.py`, `src/cli.py`, `src/render.py`, `install.sh`, `AGENTS.md`)**:
    - Update remaining bare subcommand references in `src/commands.py` error/usage messages (`--init`, `--add`, `--edit`, `--append`, `--rename`, `--reopen`, and `--status`/`--promote` in archived-task hints), `install.sh` tip (`$CMD_NAME --init`), and `AGENTS.md` (`todo --check`, `todo --ids`, `todo <ID> -f`, `todo --next-id <ID>`).
    - Remove dead code left over from the CLI redesign: `QUEST_LOG_USAGE` and `_collect_task_refs()` in `src/cli.py`, and unused `cmd_last_id()`, `cmd_last()`, `cmd_archive_view()`, and `highlight_only` parameters/branches in `src/render.py`.
- Add regression unit tests in `tests/test_cli.py`, `tests/test_commands.py`, and `tests/test_bundle.py`.

- **Compact `agents/todo.md` (~25-30 lines) & clean up `AGENTS.md` (`agents/todo.md`, `AGENTS.md`)**:
    - Compress `agents/todo.md` from 82 lines to ~25-30 lines covering only the `{cmd:todo}` CLI command/filter quick reference, `-C`/`-p` target selection, `-q` and single-quoted `-b` mutation safety, and `--depends` syntax contract (removing internal `TODO*.md` heading/emoji/archive-date formatting, parser auto-normalization prose, `-B` stream protocol internals, and role/prefix/status/orchestrator workflow rules duplicated from `vitalio/agents-rules:adapters/todo-md/*`, `role/plan.md`, and `collab/multi-repo.md`).
    - In `AGENTS.md`, codify the ~25-30 line budget and strict scope boundary for `agents/todo.md` (pure `{cmd:todo}` CLI and `--depends` contract without role workflow rules or parser/format/`-B` internals), remove unimplemented feature specs from `D2`/`D3`/`D6` (`-F/--file` from `F91`, `Blocks: ...` and `todo HOLD -B` from `F92`, and `Lane 1..K` / `[⏳ repo #N]` from `F93`), trim verbose flag and `@_discovery_scoped` function lists to concise 1-3 line module boundaries, and update stale bare commands (`todo --check`, `todo --ids`, `todo <ID> -f`, `todo --next-id <ID>`).
