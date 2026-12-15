# 🔎 [REVIEW] B18: Verify update script syntax, protect stdout fd on BrokenPipeError, and deduplicate batch targets — *validate update syntax, guard stdout fd on BrokenPipeError, deduplicate batch targets*

- Bump: `PATCH`
- Fix runtime safety defects in self-update/installer validation, in-process `BrokenPipeError` handling, and batch target resolution:
  - **Python syntax validation before binary replacement (`src/header.py`, `src/cli.py`, `install.sh`, `tests/test_cli.py`)**:
    - Import `ast` in `src/header.py` and run `ast.parse(data, filename=target_url)` inside `fetch_remote_script()` (`src/cli.py`) right after the `REPO_MARKER` check, converting `SyntaxError` into a clear `ValueError` so `cmd_check_update()` and `cmd_update()` fail cleanly on truncated or syntactically invalid scripts before touching the target binary.
    - Validate downloaded/copied `TMP_FILE` syntax with `python3 -c 'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())'` in `install.sh` alongside `is_our_binary` before `chmod 0755` and `mv` to `TARGET`.
  - **Protect host OS file descriptor `1` (`stdout`) on in-process `BrokenPipeError` (`src/cli.py`, `tests/test_cli.py`)**:
    - Guard `os.dup2(devnull, sys.stdout.fileno())` in `main(argv: list[str] | None = None)` (`src/cli.py`) so OS descriptor redirection only runs when `argv is None` (standalone CLI entrypoint), never clobbering fd `1` of an in-process caller or `unittest` runner when `main([...])` is invoked programmatically.
    - Update the `BrokenPipeError` check in `tests/test_cli.py:test_multi_id_status_transitions_review_lifecycle_and_single_sync` to verify that `main([])` returns `0` without redirecting the test process's `stdout` fd.
  - **Deduplicate resolved batch targets across mutating commands (`src/cli.py`, `src/commands.py`, `tests/test_cli.py`, `tests/test_commands.py`)**:
    - Add a canonical `_dedup_targets(targets: list[tuple[Path, str]]) -> list[tuple[Path, str]]` helper in `src/commands.py` keying on `(tdir.resolve(), tid.strip().upper())` while preserving first-seen order.
    - Apply `_dedup_targets()` across `cmd_done_batch()`, `cmd_transition_batch()`, `cmd_edit()`, and `cmd_append()` so `todo --done F1 REVIEW` when `F1` is already in `REVIEW` (as well as repeated IDs such as `F1,F1` on `--done`, `--status`, `--promote`, `--cancel`, `--reopen`, `--edit`, or `--append`) processes each unique task once without failing on a second pass.
- Acceptance criteria:
  - `fetch_remote_script()`, `cmd_update()`, and `install.sh` reject payloads with invalid Python syntax without overwriting an existing binary.
  - Raising `BrokenPipeError` inside `_dispatch()` returns `0` from `main([...])` while leaving the host Python process's OS fd `1` intact.
  - `todo --done F1 REVIEW` on a task `F1` in `REVIEW` and repeated task IDs across batch mutating commands execute once per unique `(dir, ID)` target and exit `0`.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

# 🎯 [NEXT] B19: Remove dead code, legacy CLI aliases, redundant tree rebuilds, and doc/CI drift

- Depends on: B18
- Bump: `PATCH`
- Remove unused symbols, deduplicate Git and DAG helpers, eliminate redundant tree work in flat Quest-Log views, and resolve CLI/doc/CI drift:
  - **Dead code & unused parameter removal (`src/header.py`, `src/chains.py`, `src/commands.py`, `src/cli.py`)**:
    - Remove unreferenced `HELP_COMMANDS` (`src/header.py`), `flatten_chain_tree_ordered_nodes()` (`src/chains.py`), `_default_todo_header()` and `_default_archive_header()` (`src/commands.py`), unused `default_header` parameter in `_insert_task_section()` (`src/commands.py`), and unused `prog` parameter in `_extract_session_role()` (`src/cli.py`).
  - **Helper deduplication in Git commit and DAG builders (`src/commands.py`, `src/dag.py`)**:
    - Reuse `_git_run()` inside `_git_commit_todo()` (`src/commands.py`) instead of five manual `subprocess.run(["git", "-C", ...])` calls.
    - Deduplicate shared DAG helpers (`_task_map`, `_resolve_ref`, `_format_ref`, and cycle-detection DFS `_find_cycle`) across `resolve_dependency_statuses()`, `build_dependency_dag()`, and `build_execution_chain_dag()` in `src/dag.py`.
  - **Skip milestone-tree construction in flat Quest-Log mode (`src/chains.py`, `src/render_chain.py`)**:
    - Add `build_trees: bool = False` to `plan_execution_chains()` (`src/chains.py`) so `build_chain_milestone_tree()` is skipped when `tree=False` (`"tree": None`).
    - In `cmd_chain()` (`src/render_chain.py`), pass `build_trees=tree`, reuse prebuilt `st_info["tree"]` when `tree=True` and `comp == st_info.get("nodes")` (rebuilding only when `comp` was filtered or truncated), and compute `_max_lead_width()` strictly inside `if tree:`.
  - **CLI flag/env contract & documentation sync (`src/header.py`, `src/cli.py`, `src/commands.py`, `README.md`, `tests/`)**:
    - Remove retired/conflicting undocumented flag aliases: `--canceled` (keep `--cancel`), `--note` and `--reason` (keep `-m`), `-m` as a body flag on `--append` (keep `-b`/`--body`), `-d` (keep `--depends`), `-t`/`--title` on `--add` (`--add` takes positional `<TITLE>`), and `-s` on `--add`/`--edit` (keep `--status` on `--add`/`--edit` and documented `-s`/`--status` on `--reopen`, updating `tests/test_commands.py` `--edit -s` calls to `--status`).
    - Document canonical long options `--body` (alongside `-b` on `--add`, `--edit`, `--append`) and `--title` (alongside `-t` on `--edit`), plus `TODO_MD_NAME` and `TODO_MD_INSTALL_DIR` in `HELP_LIFECYCLE_COMMANDS` / `HELP_ENV` (`src/header.py`, keeping all `--help` lines `<= 100` display columns) and `README.md`.
  - **CI gate & comment hygiene (`.github/workflows/ci.yml`, `src/chains.py`, `tests/`)**:
    - Add `./todo --check` to the `test` job in `.github/workflows/ci.yml` to match `AGENTS.md` verification steps.
    - Clean up stale comments and docstrings referencing retired `--role`, `role_ease`, `files budget`, `Chain finales:`, `-w`, `(-f)`, and `todo-md chain` in `src/chains.py` and `tests/`.
- Acceptance criteria:
  - Unused symbols/parameters and retired CLI flag aliases are removed and rejected cleanly, while canonical `-b`/`--body`, `-t`/`--title` (on `--edit`), `TODO_MD_NAME`, and `TODO_MD_INSTALL_DIR` are documented in `--help` and `README.md`.
  - Default flat `todo` Quest-Log invocations (`tree=False`) never call `build_chain_milestone_tree()` or `_max_lead_width()`, and `todo -t` reuses prebuilt trees when unfiltered.
  - `.github/workflows/ci.yml` runs `./todo --check`, and `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

# 🎯 [NEXT] B20: Split oversized modules along architectural layers, align Python 3.9 annotations, and mirror in-process tests

- Depends on: B18 -> B19
- Bump: `PATCH`
- Split oversized multi-responsibility `src/` modules and `tests/` suites along layered architectural boundaries, enforce Python 3.9 postponed-annotation hygiene, and convert redundant CLI subprocess tests to in-process calls:
  - **Modularize oversized `src/` files (`src/`, `build.py`)**:
    - Split `src/dag.py` into `src/dag.py` (shared DAG ref/cache/cycle helpers, `resolve_dependency_statuses`, `build_dependency_dag`, `_first_actionable_in_dag`, `_task_dag`, `_dag_blocked_suffix`, `_is_task_blocked`, `compute_unblock_counts`, `_is_ready_in_dag`, `find_newly_unblocked_tasks`) and `src/chain_dag.py` (`build_execution_chain_dag`, `_resolve_blocked_dependents_in_dag`, `_collect_blocked_dependent_refs`, `_task_dependency_info`, `format_blocked_dependents_summary`).
    - Split `src/render.py` into `src/style.py` (ANSI SGR palette, search/row/header styling, Unicode display width, dynamic column sizing, and table row wrapping), `src/render.py` (`format_dependency_summary`, `format_ids_summary`, `_format_task_for_summary`, `cmd_summary`, `cmd_workspace_summary`, `cmd_ids`, `format_task_card`, `cmd_show`, `_format_next_id_ref`, `resolve_top_task_id`, `cmd_next_id`), and `src/render_list.py` (`cmd_list`, `cmd_workspace_list`, `cmd_projects`, `cmd_workspace_check`).
    - Split `src/commands.py` into `src/transitions.py` (`cmd_check`, in-place file writes, Git upstream sync & commit helpers, `_sort_todo_file`, `_finalize_mutation`, `cmd_init`, `_reject_invalid_section_markdown`, `_dedup_targets`, `cmd_transition`, `cmd_transition_batch`, `_resolve_done_target_status`, `cmd_done_batch`, `cmd_reopen`) and `src/commands.py` (body/dependency/role/prefix normalizers, `cmd_add`, `cmd_edit`, `_edit_single_task`, `cmd_append`, `_append_single_task`, `cmd_rename` and dependency-rewrite helpers).
    - Split `src/cli.py` into `src/query.py` (`STATUS_FILTER_KEYWORDS`, filter validators, `_parse_quest_log_args`, `_collect_filtered_tasks`, `_show_tasks`, `_resolve_filtered_last_task`, `_quest_log`) and `src/cli.py` (self-update/uninstall commands, CLI token classification, `_dispatch`, `main`).
    - Update `MODULE_ORDER` in `build.py` to `["header.py", "workspace.py", "parser.py", "dag.py", "chain_dag.py", "chains.py", "style.py", "render.py", "render_list.py", "render_chain.py", "transitions.py", "commands.py", "bundle.py", "query.py", "cli.py"]` via AST slicing so every `src/*.py` module stays under ~950 lines.
  - **Python 3.9 postponed annotations (`src/*.py`, `tests/*.py`, `build.py`)**:
    - Ensure `from __future__ import annotations` is present at the top of every `src/*.py` file that uses Python 3.10+ `X | Y` union annotations or forward references (and omitted from any `src/*.py` or `tests/*.py` file that does not).
    - Strip duplicate `from __future__ import annotations` lines from non-`header.py` modules in `build.py:assemble_source()` so the assembled `./todo` executable retains a single valid `__future__` import at the top.
  - **Mirrored `tests/test_<module>.py` layout & in-process CLI execution (`tests/`)**:
    - Split oversized test files (`tests/test_chain.py`, `tests/test_commands.py`, `tests/test_deps.py`, `tests/test_cli.py`, `tests/test_parser.py`) via AST slicing into 14 mirrored test modules matching `build.MODULE_ORDER` (every `src/<module>.py` except `header.py` has a corresponding `tests/test_<module>.py`, verified dynamically in `tests/test_cli.py`, with no test file exceeding ~1,100 lines and domain-behavior method names free of ticket IDs).
    - Replace unnecessary `self._run_subprocess([str(SCRIPT), ...])` calls with in-process `self._run([str(SCRIPT), ...])` in `tests/test_bundle.py` (14-case activation loop and `--help` checks), `tests/test_cli.py` (`--help` and `--update --check`, keeping one process-boundary smoke check and the fresh-interpreter `sys.modules` lazy-import probe), and `tests/test_transitions.py` / `tests/test_commands.py` (`[str(SCRIPT), ...]` invocations inside Git commit and upstream-sync tests), reserving subprocesses for real shell pipes, PTYs, `git`, and `install.sh`, plus in-process `build.main(["--check"])` verification.
- Acceptance criteria:
  - Every `src/<module>.py` (except `header.py`) has a 1:1 mirrored `tests/test_<module>.py` verified against `build.MODULE_ORDER`, and no `src/` or `tests/` module exceeds ~1,100 lines.
  - Every Python file using `X | Y` annotations imports `from __future__ import annotations`, files without `X | Y` or forward references do not, and `build.py:assemble_source()` emits a single top-of-file `__future__` import.
  - Redundant `[str(SCRIPT), ...]` subprocess spawns are replaced with in-process `self._run(...)` calls.
  - `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
