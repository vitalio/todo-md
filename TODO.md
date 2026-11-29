# 🔎 [REVIEW] F95: Make DONE the sole dependency-satisfying status and surface REVIEW tasks in Quest-Log chains and --next-id

- Depends on: F88 -> B15 -> F90
- Bump: `MINOR`
- Implement obligatory `WIP -> REVIEW -> DONE` DAG satisfaction, Quest-Log chain visibility for `🔎 [REVIEW]`, and actionable `--next-id` / `--next` selection across `src/header.py`, `src/dag.py`, `src/chains.py`, `src/render_chain.py`, `src/render.py`, and `src/cli.py`:
  - **Sole dependency-satisfying status (`src/header.py`, `src/dag.py`, `src/commands.py`)**:
    - Change `SATISFIED_STATUSES` in `src/header.py` from `frozenset({"DONE", "REVIEW"})` to `frozenset({"DONE"})` so transitioning an active task from `🔵 [WIP]` to `🔎 [REVIEW]` via `todo --done <ID>` does NOT satisfy downstream `Depends on: <ID>` edges or report `Unblocked: ...` until the task transitions to `✅ [DONE]`.
    - Keep downstream tasks that depend on a `🔎 [REVIEW]` task blocked (`⏳ NEXT · 🔒 blocked by: <ID>` in Quest-Log rows and `Dependencies (blocked): <ID> 🔎 [REVIEW]` in task cards).
  - **Active status priority & Quest-Log chain visibility (`src/header.py`, `src/dag.py`, `src/chains.py`, `src/render_chain.py`)**:
    - Update `ACTIVE_STATUS_ORDER` in `src/header.py` to `{"WIP": 0, "REVIEW": 1, "NEXT": 2, "QUESTION": 3, "NEW": 4, "HOLD": 5}` so completed work awaiting review/release sits immediately after `WIP` and ahead of `NEXT` in `TODO.md` section ordering and chain priority.
    - Because `REVIEW` is no longer in `SATISFIED_STATUSES`, `build_execution_chain_dag()` and `plan_execution_chains()` naturally keep `🔎 [REVIEW]` tasks in `open_nodes` of active Quest-Log chains; include `"REVIEW"` alongside `"WIP"` and `"NEXT"` in `finale_set` and treat chains containing a `WIP` or `REVIEW` task as active quests (`is_active_quest`).
    - In `_format_row()` (`src/render_chain.py`), render `🔎 REVIEW` rows with full readiness and downstream impact tags (`🟢 ready` when unblocked, `🔒 blocked by: ...` if blocked, plus `🏁 FINAL` / `⚡ STAGE`, `🔥 COMBO`, `⛓️ chain: N`, `🟢 ready: +M`, and `🔓 unblocks: N`).
    - In `cmd_chain()` overall progress header (`src/render_chain.py`), include ready `REVIEW` tasks in `overall_open` / `overall_ready` (`🟢 <ready> ready (..., <N> 🔎 REVIEW)`) while preserving the `· 🔎 <review> review` summary segment when `overall_review > 0`, and avoid double-adding `REVIEW` tasks in `archived_tasks` when `include_done=True` since `REVIEW` tasks are already visited as open nodes in `TODO.md`.
  - **Actionable `--next-id` and `--next` selection (`src/render.py`, `src/cli.py`, `src/header.py`)**:
    - In `resolve_top_task_id()` (`src/render.py`), expand the default `wanted_statuses` from `frozenset({"WIP", "NEXT"})` to `frozenset({"WIP", "REVIEW", "NEXT"})` (and update the empty-match stderr message in `cmd_next_id()` to `"no active WIP, REVIEW, or NEXT task..."`).
    - In `_quest_log()` (`src/cli.py`), allow `REVIEW` in `--next-id` / `--next` status filters (`status_set <= {"DONE", "CANCELED"}` instead of `{"DONE", "CANCELED", "REVIEW"}`) so `todo --next-id`, `todo --next -B`, and `todo REVIEW --next-id` select the top ready `🔎 [REVIEW]` task in chain rank order.
  - **Help, docs, and unit tests (`src/header.py`, `README.md`, `AGENTS.md`, `tests/`)**:
    - Update `--next-id` help text in `src/header.py`, `README.md`, and `AGENTS.md` to reflect `SATISFIED_STATUSES = {"DONE"}`, `WIP -> REVIEW -> NEXT` priority ordering, and `REVIEW` visibility in Quest-Log chains and `--next-id` / `--next`.
    - Update existing `REVIEW` tests and add regression tests in `tests/test_chain.py`, `tests/test_deps.py`, `tests/test_cli.py`, and `tests/test_commands.py` verifying that `WIP -> REVIEW` keeps downstream tasks blocked, keeps the `REVIEW` task at the head of its Quest-Log chain, selects it via `todo --next-id`, and unblocks downstream tasks only on the second `todo --done` (`REVIEW -> DONE`).

# 🎯 [NEXT] B16: Isolate same-directory -f task files from project TODO.md resolution and allow missing -C dir on -f --init/--add

- Depends on: F91
- Bump: `PATCH`
- Fix two standalone `-f` / `--file` edge cases identified during `F91` review:
  - **Same-directory standalone file vs. project `TODO.md` resolution (`src/workspace.py`, `src/parser.py`, `src/dag.py`)**:
    - When `-f <stem>.md` targets a non-`TODO.md` file placed inside a directory that is also a configured `.todo_projects` project (e.g. `orch/shortlist.md` alongside `orch/TODO.md`), ensure explicit `<project>:<ID>` references to that project resolve against the project's canonical `(TODO.md, TODO_ARCHIVE.md)` pair rather than colliding with the active `-f <stem>.md` override in `task_file_pair_for_dir()`.
  - **Missing `-C <dir>` creation when combined with `-f <path>` on `--init` / `--add` (`src/cli.py`)**:
    - Allow `resolve_target_dir(..., allow_missing=True)` when `--init` or `--add` is invoked together with both `-C <new_dir>` and `-f <path>` so parent directories are created automatically instead of failing with `directory not found`.
- Add regression tests in `tests/test_cli.py` and `tests/test_commands.py`.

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

# 🎯 [NEXT] F93: Implement repo-exclusive parallel execution lanes and critical-path metrics in Quest-Log

- Depends on: D6
- Depends on: F88 -> B15 -> F90 -> F95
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
- Depends on: F88 -> B15 -> F90 -> F95
- Bump: `MINOR`
- Implement reverse dependency visibility (`Blocks: ...`) and explicit `HOLD` review support across `src/dag.py`, `src/render.py`, `src/bundle.py`, `src/header.py`, `agents/todo.md`, and `README.md`:
  - **Reverse dependency summary (`src/dag.py`, `src/render.py`)**:
    - Add `format_blocked_dependents_summary(base_dir, task_id, explicit_dir=...)` backed by the cached `build_execution_chain_dag()` in `discovery_session()`.
    - Collect open downstream dependents (excluding archived/terminal `DONE` and `CANCELED` tasks) both locally and across `.todo_projects` when invoked from an orchestrator (preserving the strict one-way boundary where child repositories never scan parent directories).
    - In task cards (`--show` / `todo <ID>`, `--overview`, and full-card `-B` prompts), render `Blocks (<N> open): <ref> <emoji> [<STATUS>], ...` (or `Blocks (<N> direct, <M> transitive): <ref> <emoji> [<STATUS>], ...` when transitive open dependents exceed direct open dependents) immediately below `Dependencies (...):` (or standalone when the task has no prerequisites of its own).
    - In flat table views (`-l` / `--list`, e.g. `todo HOLD -l`), append a compact `[blocks: <ref1>, <ref2>]` suffix on `HOLD` rows that block open tasks.
  - **Explicit `HOLD` review bundle & workflow (`src/bundle.py`, `agents/todo.md`)**:
    - In `src/bundle.py`, include `HOLD` filter bundles (`todo HOLD -B`, `todo <project> HOLD -B`) among full-card bundle modes (alongside `<ID>...`, `REVIEW`, `--next`, `--last`) so `todo HOLD -B` emits every held task's full Markdown section, waiting note, `Dependencies:`, and `Blocks:` summary in the bundle prompt.
    - Document the explicit `HOLD` review contract and transition rules in `agents/todo.md` and `README.md`: promote satisfied, fully scoped tasks to `🎯 [NEXT]` (`--promote <ID> -m ...`), move satisfied unscoped tasks to `⚪ [NEW]` (`--status <ID> NEW -m ...`), or update waiting notes in place (`--status <ID> HOLD -m ...`).
- Add unit tests in `tests/test_deps.py`, `tests/test_commands.py`, and `tests/test_bundle.py`.
- Record the implemented `Blocks: ...` and `todo HOLD -B` full-card bundle behavior concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget (without adding role workflow instructions to `agents/todo.md`).

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
