# 🔎 [REVIEW] F99: Stop emitting Bundle-Workdir and Workdir in -B/--bundle preamble and sanitize single-line header values — *Stop emitting Bundle-Workdir and Workdir in -B preamble and sanitize header values*

- Bump: `MINOR`
- Align `todo -B` / `--bundle` (`src/bundle.py`) with the strict `context-bundle-protocol` v1 producer boundary where Tier 2 Root System headers (`Bundle-Workdir`) belong exclusively to the root `.context.bundle` and upstream producers emit only Tier 1 transport headers and single-line Tier 3 context headers:
  - **Remove `Bundle-Workdir:` and `Workdir:` from `-B` / `--bundle` stream preamble (`src/bundle.py`)**:
    - In `_with_task_headers()`, `_write_stream()`, `_build_matched_task_preamble()`, and `emit_context_bundle()`, stop emitting `Bundle-Workdir: <workdir>` and `Workdir: <workdir>` in the `-B` / `--bundle` protocol preamble (stripping `Workdir:` captured from `format_task_card()` in `emit_task_bundle()` while keeping `Dir: <resolved_task_dir>`, `Cmd: <prog_name>`, `Task:`, `Prefix:`, `Status:`, `Title:`, and optional `Role:`).
    - Keep `Workdir: <resolved_task_dir>` unchanged in human/plain card views (`todo <ID>` without `-B` via `format_task_card()`).
  - **Single-line Tier 3 header value sanitization (`src/bundle.py`)**:
    - Add a helper to normalize every emitted preamble header value into a single line (collapsing any `\r`, `\n`, or `\0` characters to single spaces and stripping leading/trailing whitespace) before writing the preamble in `_write_stream()` so multiline task fields can never split the preamble block.
  - **Documentation & tests (`AGENTS.md`, `README.md`, `tests/`)**:
    - Update `AGENTS.md` (`Self-contained bundle producer & embedded rule boundary`) and `README.md` to reflect that `-B` / `--bundle` emits Tier 1 transport headers (`Bundle-Protocol`, `Bundle-Name`, `Bundle-Command`, `Bundle-Boundary`) and Tier 3 context headers (`Dir`, `Cmd`, `Task`, `Prefix`, `Status`, `Title`) without `Bundle-Workdir` or `Workdir`.
    - Update and add unit tests in `tests/` verifying that `-B` output omits `Bundle-Workdir:` and `Workdir:` while preserving `Dir:` and `Cmd:` and sanitizing any newline characters in header values.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
