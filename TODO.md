# 🔎 [REVIEW] B16: Isolate same-directory -f task files from project TODO.md resolution and allow missing -C dir on -f --init/--add — *Normalized canonical project targets across in-place transitions, positional project --add, bundle Workdir headers, unblocked refs, and git auto-commit*

- Depends on: F91
- Bump: `PATCH`
- Fix two standalone `-f` / `--file` edge cases identified during `F91` review:
  - **Same-directory standalone file vs. project `TODO.md` resolution (`src/workspace.py`, `src/parser.py`, `src/dag.py`)**:
    - When `-f <stem>.md` targets a non-`TODO.md` file placed inside a directory that is also a configured `.todo_projects` project (e.g. `orch/shortlist.md` alongside `orch/TODO.md`), ensure explicit `<project>:<ID>` references to that project resolve against the project's canonical `(TODO.md, TODO_ARCHIVE.md)` pair rather than colliding with the active `-f <stem>.md` override in `task_file_pair_for_dir()`.
  - **Missing `-C <dir>` creation when combined with `-f <path>` on `--init` / `--add` (`src/cli.py`)**:
    - Allow `resolve_target_dir(..., allow_missing=True)` when `--init` or `--add` is invoked together with both `-C <new_dir>` and `-f <path>` so parent directories are created automatically instead of failing with `directory not found`.
- Add regression tests in `tests/test_cli.py` and `tests/test_commands.py`.

# 🎯 [NEXT] F96: Treat ',' and ';' as uniform branch separators around linear '->' dependency chains and update agents/todo.md

- Depends on: F95
- Bump: `MINOR`
- Simplify dependency clause parsing across `src/parser.py`, `src/commands.py`, `src/dag.py`, `src/header.py`, `agents/todo.md`, and `README.md` so `,` and `;` both act as uniform branch separators while `->` binds tighter as a strictly linear sequence (`A -> B -> C`):
  - **Linear `->` chains & uniform `,` / `;` branch separation (`src/parser.py`, `src/commands.py`)**:
    - In `parse_dependency_clauses()`, `parse_task_dependencies()`, `_normalize_depends_clauses()`, and `_rewrite_depends_text()`, split dependency lines and `--depends` arguments on both `,` and `;` (`re.split(r"[,;\r\n]+", ...)`), where each element is either a single task reference (`A`) or a linear sequence (`B -> C -> D` with one task reference per `->` stage).
    - Because `->` binds tighter than `,`, `--depends "A, B, C -> D"` parses unambiguously into three independent branches (`[A]`, `[B]`, and `[C -> D]`) instead of creating a hidden stage barrier `(A, B, C) -> D`.
    - Reject duplicate task references within the same `A -> B -> A` chain in `parse_depends_clause()`.
  - **Orchestrator parent-to-child direction guard (`src/parser.py` / `src/dag.py`)**:
    - In `validate_all()` (`todo --check`), when validating an orchestrator `TODO.md`, reject sequential `->` edges where a non-`D*` local orchestrator coordination task appears on the left of `->` before a child `<project>:<ID>` task (e.g. `F22 -> agents-rules:L24`), ensuring child repositories are never blocked by parent coordination milestones.
  - **Exported agent rule & docs (`agents/todo.md`, `src/header.py`, `README.md`, `AGENTS.md`, `tests/`)**:
    - Update the `Dependencies (--depends and - Depends on:)` bullet in `agents/todo.md` to teach a single canonical list separator `,` (or repeated `--depends`) with linear `A -> B -> C` sequences (`--depends "A, B -> C, D -> E"` means `A`, `B -> C`, and `D -> E`), removing the old `,` vs `;` operator-precedence warning.
    - Add unit tests in `tests/test_deps.py` and `tests/test_commands.py` covering `"A, B, C -> D"` linear branch parsing, orchestrator `F* -> <project>:<ID>` rejection in `todo --check`, and backward compatibility with existing `TODO.md` / `TODO_ARCHIVE.md` files.

# 🎯 [NEXT] F94: Emit Bundle-Workdir, Dir, and Cmd headers in bundle mode, preserve {cmd:<prog>} in embedded rule, and enforce in-place task file writes

- Depends on: F91
- Bump: `MINOR`
- Update `todo` (`todo-md`) bundle preamble headers, embedded rule template rendering, and file write invariants for external ticket workspaces (`~/tickets/`) and custom binary names per `todo-flow` ADR 0006:
  - **`Bundle-Workdir`, `Dir`, and `Cmd` headers in `-B` / `--bundle` mode & `{cmd:<prog>}` preservation (`src/bundle.py`, `src/header.py`, `src/render.py`)**:
    - In `src/bundle.py` (`_write_stream()`, `_build_matched_task_preamble()`, `emit_context_bundle()`, `emit_task_bundle()`, `emit_multi_task_bundle()`), emit `Bundle-Workdir: <workdir>` (system protocol header used by `context` to locate `.context.bundle` when launched across projects), `Dir: <task_dir>` (producer header namespaced by `context` as `todo_md.dir` and `vitalio.todo_md.dir`), and `Cmd: <prog_name()>` (producer header namespaced by `context` as `todo_md.cmd` and `vitalio.todo_md.cmd`), while keeping `Workdir: <workdir>` in human/plain `format_task_card()` output.
    - In `src/header.py` (`get_embedded_todo_rule()`), replace `{cmd:todo}` with `f"{{cmd:{prog_name()}}}"` rather than flattening to plain `prog_name()` text, so `context` can override `cmd` in the upstream `vitalio/todo-md:todo` rule fragment (for example, `let cmd={todo_md.cmd:todo} -C {todo_md.dir:}` in `agents/adapters/todo-md.bundle`) while still defaulting to `prog_name()` when rendered without `todo-md.bundle`.
  - **Pre-launch paired archive file creation & strict in-place file writes (`src/bundle.py`, `src/commands.py`)**:
    - Before emitting a `-B` / `--bundle` stream in `src/bundle.py`, if the active task file (`TODO.md` or the `-f <path>` active file from `F91`) exists on disk and its paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) does not yet exist, create an empty archive file (`archive_path.touch(exist_ok=True)`) if the parent directory is writable so file-level `bwrap --bind` mounts always find both inodes present before session launch.
    - Centralize task file writes in `src/commands.py` through an explicit in-place write helper (`write_text(..., encoding="utf-8")` opening the existing path with `O_WRONLY | O_CREAT | O_TRUNC`, never using temporary-file `os.replace()` / `Path.rename()` and never unlinking the active or archive file) so file-level bind mounts inside a read-only parent directory (`~/tickets/`) succeed across all mutating commands (`--status`, `--done`, `--promote`, `--edit`, `--append`, `--add`, `--rename`, `--reopen`, `--cancel`).
  - Update `AGENTS.md`, `README.md`, and add unit tests in `tests/test_bundle.py` and `tests/test_commands.py` verifying `Bundle-Workdir` + `Dir` + `Cmd` emission, `{cmd:<prog>}` placeholder preservation in the embedded rule fragment, pre-bundle archive file creation, and inode-preserving in-place writes inside a read-only parent directory.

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
