# ⚪ [NEW] B18: Verify update script syntax, protect stdout fd on BrokenPipeError, and deduplicate batch targets

- Verify Python syntax (`ast.parse`) of the downloaded script in `fetch_remote_script()` / `cmd_update()` (`src/cli.py`) and `install.sh` alongside `REPO_MARKER` before atomically replacing the binary via `os.replace` / `mv`, so truncated or syntactically broken payloads fail cleanly without overwriting a working `todo` binary.
- Prevent in-process `BrokenPipeError` tests and callers from clobbering OS file descriptor `1` (`stdout`) of the host Python process: guard `os.dup2(devnull, sys.stdout.fileno())` in `main()` (`src/cli.py`) or mock/isolate it in `tests/test_cli.py:test_multi_id_status_transitions_review_lifecycle_and_single_sync`.
- Deduplicate resolved `(tdir.resolve(), tid.upper())` target pairs across batch mutating commands (`--done`, `--status`, `--promote`, `--cancel`, `--reopen`, `--edit`, `--append` in `src/cli.py` and `src/commands.py`) while preserving first-seen order so `todo --done F1 REVIEW` on a task `F1` already in `REVIEW` (or repeated IDs `F1,F1`) archives `F1` once without failing on a duplicate second pass.

# ⚪ [NEW] B19: Remove dead code, legacy CLI aliases, redundant tree rebuilds, and doc/CI drift

- Remove unused symbols and parameters: `HELP_COMMANDS` (`src/header.py`), `flatten_chain_tree_ordered_nodes()` (`src/chains.py`), `_default_todo_header()` / `_default_archive_header()` and unused `default_header` in `_insert_task_section()` (`src/commands.py`), and unused `prog` in `_extract_session_role()` (`src/cli.py`).
- Reuse `_git_run()` inside `_git_commit_todo()` (`src/commands.py`) instead of five manual `subprocess.run(["git", "-C", ...])` calls, and deduplicate shared DAG helpers (`_task_map`, `_resolve_ref`, `_format_ref`, `_find_cycle`) between `build_dependency_dag()` and `build_execution_chain_dag()` (`src/dag.py`).
- Stop rebuilding `build_chain_milestone_tree()` and running `_max_lead_width()` when rendering flat Quest-Log chains (`tree=False` in `src/chains.py` and `src/render_chain.py`), and reuse the prebuilt milestone tree when `tree=True`.
- Resolve CLI contract and documentation drift across `src/header.py`, `src/cli.py`, `src/commands.py`, `README.md`, and `install.sh`: remove retired/undocumented aliases (`--canceled`, `--reason`, `--note`, `-m` as a body flag on `--append`, `-d`, `-t` on `--add`, `-s` on `--add`/`--edit`) or document canonical forms consistently, and document `TODO_MD_NAME` and `TODO_MD_INSTALL_DIR`.
- Add `./todo --check` to `.github/workflows/ci.yml` (matching `AGENTS.md` verification steps) and clean up stale comments/docstrings referencing retired `--role`, `role_ease`, `files budget`, `Chain finales:`, `-w`, `(-f)`, and `todo-md chain` in `src/chains.py` and `tests/`.

# ⚪ [NEW] F100: Align module boundaries, Python 3.9 annotations, mirrored test layout, and in-process test execution

- Split oversized multi-responsibility source modules exceeding ~1000 lines (`src/render.py` 1871L, `src/cli.py` 1702L, `src/commands.py` 1436L, `src/dag.py` 1151L) along clean architectural boundaries and update `MODULE_ORDER` in `build.py`.
- Add `from __future__ import annotations` to all `src/*.py` modules using Python 3.10+ `X | None` union annotations (`py_min=3.9` in `.context.bundle`) and deduplicate `from __future__ import annotations` in `build.py:assemble_source()`.
- Reorganize `tests/` to mirror `src/<module>.py` (`tests/test_<module>.py`) and split oversized test suites (`tests/test_chain.py` 2295L, `tests/test_commands.py` 1543L, `tests/test_deps.py` 1136L, `tests/test_cli.py` 1121L) via AST slicing.
- Replace unnecessary `self._run_subprocess([str(SCRIPT), ...])` calls with in-process `self._run([str(SCRIPT), ...])` in `tests/test_bundle.py`, `tests/test_cli.py`, and `tests/test_commands.py` (keeping subprocess execution only for real shell pipes, PTYs, `git`, and `install.sh`).

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
