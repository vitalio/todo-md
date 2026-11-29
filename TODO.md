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

# 🎯 [NEXT] F94: Emit Bundle-Workdir and Dir headers in bundle mode and enforce in-place task file writes with paired archive creation

- Depends on: F91
- Bump: `MINOR`
- Update `todo` (`todo-md`) bundle preamble headers and file write invariants for external ticket workspaces (`~/tickets/`) per `todo-flow` ADR 0006:
  - **`Bundle-Workdir` and `Dir` headers in `-B` / `--bundle` mode (`src/bundle.py`, `src/render.py`)**:
    - In `src/bundle.py` (`_write_stream()`, `_build_matched_task_preamble()`, `emit_context_bundle()`, `emit_task_bundle()`, `emit_multi_task_bundle()`), emit `Bundle-Workdir: <workdir>` (system protocol header used by `context` to locate `.context.bundle` when launched across projects) and `Dir: <task_dir>` (producer header namespaced by `context` as `todo_md.dir` and `vitalio.todo_md.dir`), while keeping `Workdir: <workdir>` in human/plain `format_task_card()` output.
  - **Pre-launch paired archive file creation & strict in-place file writes (`src/bundle.py`, `src/commands.py`)**:
    - Before emitting a `-B` / `--bundle` stream in `src/bundle.py`, if the active task file (`TODO.md` or the `-f <path>` active file from `F91`) exists on disk and its paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) does not yet exist, create an empty archive file (`archive_path.touch(exist_ok=True)`) if the parent directory is writable so file-level `bwrap --bind` mounts always find both inodes present before session launch.
    - Centralize task file writes in `src/commands.py` through an explicit in-place write helper (`write_text(..., encoding="utf-8")` opening the existing path with `O_WRONLY | O_CREAT | O_TRUNC`, never using temporary-file `os.replace()` / `Path.rename()` and never unlinking the active or archive file) so file-level bind mounts inside a read-only parent directory (`~/tickets/`) succeed across all mutating commands (`--status`, `--done`, `--promote`, `--edit`, `--append`, `--add`, `--rename`, `--reopen`, `--cancel`).
  - Update `AGENTS.md`, `README.md`, and add unit tests in `tests/test_bundle.py` and `tests/test_commands.py` verifying `Bundle-Workdir` + `Dir` emission, pre-bundle archive file creation, and inode-preserving in-place writes inside a read-only parent directory.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.

# 🔎 [REVIEW] F91: Move contextual focus to -F/--focused and implement standalone task file mode (-f / --file) — *Moved contextual focus to -F/--focused and implemented -f/--file standalone task file mode*

- Depends on: D2
- Depends on: F88 -> B15 -> F90
- Bump: `MINOR`
- Reassign `-F` (`-F, --focused, --focus`) to contextual focus dimming and implement `-f <path>` / `--file <path>` with automatic active/archive task file creation across `src/workspace.py`, `src/parser.py`, `src/dag.py`, `src/render.py`, `src/render_chain.py`, `src/commands.py`, `src/cli.py`, and `src/header.py`:
  - **Move contextual focus short flag from `-f` to `-F` (`src/cli.py`, `src/header.py`)**:
    - Change the short flag for `--focused` / `--focus` from `-f` to `-F` (`-F, --focused, --focus`) across `_parse_quest_log_args()`, `STATUS_MODIFIER_FLAGS`, error messages, `src/header.py` (`--help`), `agents/todo.md`, `README.md`, `AGENTS.md`, and `tests/test_*.py` so `-f` / `--file` is unified across `todo` and `context`.
  - **Canonical file-pair resolution (`src/workspace.py`)**:
    - Without `-f` / `--file`: resolve `(base_dir / "TODO.md", base_dir / "TODO_ARCHIVE.md")` under `PWD` or `-C <dir>` (`TODO_MD_CWD`).
    - With `-f <path>` / `--file <path>`: require explicit `-f` / `--file` (never guess positional `.md` arguments). If `<path>` is an existing directory (or ends with `/`), resolve `(<path>/TODO.md, <path>/TODO_ARCHIVE.md)`; if `<path>` is a file named `TODO.md` (case-insensitive), pair it with sibling `TODO_ARCHIVE.md`; for any other filename `<stem>.md` (or `<name>`), pair it with sibling `<stem>_ARCHIVE.md` (or `<name>_ARCHIVE.md`) in the same parent directory.
    - When `-f <path>` is combined with `-C <dir>` (or `TODO_MD_PROJECTS`), resolve cross-project `<project>:<ID>` dependency references against the configured `.todo_projects` registry of `-C <dir>` / `TODO_MD_PROJECTS` while reading and mutating the `-f <path>` task file pair (preserving the strict one-way discovery boundary from `F89`).
  - **Automatic file creation & archive-optional reads (`src/commands.py`, `src/parser.py`)**:
    - On first use via `--init` or `--add` (both in default directory mode and `-f <path>` mode), automatically create parent directories if needed and initialize both the active task file and its paired archive file if they do not exist yet.
    - On archiving transitions (`--done` moving a `REVIEW` / `D*` / `L*` task or `--done --archive`, and `--cancel`), automatically create the paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) beside the active file if absent and move the task section there.
    - Allow all read-only views, `--check`, and in-file mutations (`--edit`, `--append`, `--rename`, `--status`, `--promote`, and first-step `--done` transitioning to `🔎 [REVIEW]`) to succeed even when the paired archive file does not exist on disk (treating the archive as empty without creating an empty file on read-only operations).
    - Skip Git `_sync_upstream()` and `_git_commit_todo()` auto-commit hooks when operating on a `-f <path>` file outside a Git work tree or non-standard filename unless explicitly tracked.
- Update `src/header.py` (`-h` / `--help`), `agents/todo.md`, `README.md`, and add unit tests in `tests/test_cli.py`, `tests/test_parser.py`, and `tests/test_commands.py`.
- Record the implemented `-F` / `--focused` and `-f` / `--file` file-pair resolution contract concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget.
