# 🔎 [REVIEW] B17: Restore Bundle-Workdir in -B/--bundle preamble while keeping unprefixed Workdir omitted — *restored Bundle-Workdir in -B preamble while keeping unprefixed Workdir omitted*

- Depends on: F99
- Bump: `PATCH`
- Restore `Bundle-Workdir: <resolved_task_dir>` in `-B` / `--bundle` stream preambles (`src/bundle.py`) so downstream pipeline consumers resolve the target project directory when `todo <project>:<ID> -B` is invoked from an orchestrator directory, while keeping unprefixed `Workdir:` omitted from `-B` output:
  - **Emit `Bundle-Workdir: <workdir>` in `_write_stream()` (`src/bundle.py`)**:
    - Include `f"Bundle-Workdir: {workdir}"` in the `-B` / `--bundle` preamble immediately after `Bundle-Boundary: {nonce}` whenever `workdir` is non-empty, sanitized via `_sanitize_header_line()`.
    - Keep `Dir: <resolved_task_dir>`, `Cmd: <prog_name>`, `Task:`, `Prefix:`, `Status:`, `Title:`, and optional `Role:` as single-line sanitized Tier 3 context headers, and keep unprefixed `Workdir:` omitted from `-B` / `--bundle` output (while preserving `Workdir: <resolved_task_dir>` in human/plain card views via `format_task_card()`).
  - **Documentation & tests (`AGENTS.md`, `README.md`, `tests/test_bundle.py`)**:
    - Update `AGENTS.md` and `README.md` to document that `-B` / `--bundle` emits `Bundle-Workdir` alongside the Tier 1 transport headers (`Bundle-Protocol`, `Bundle-Name`, `Bundle-Command`, `Bundle-Boundary`) and Tier 3 context headers (`Dir`, `Cmd`, `Task`, `Prefix`, `Status`, `Title`) without unprefixed `Workdir`.
    - Update and add unit tests in `tests/test_bundle.py` verifying that `-B` output includes `Bundle-Workdir: <resolved_task_dir>` and `Dir: <resolved_task_dir>` while omitting unprefixed `Workdir:`.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
