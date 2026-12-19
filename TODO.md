### ⚪ [NEW] F106: Run validation on every write and reject/diagnose malformed headers cleanly

- **Bug report:** Editing `TODO.md` with composite/non-standard IDs such as `F27 (Phase 1a)` / `F27 (Phase 2)` silently skips those headers in the parser and attaches their `> - **Depends on:**` lines to the preceding valid task (`F28`), producing confusing repeated errors:
  - `ERROR: F28: invalid dependency reference 'F27 (Phase 1a)'`
  - `ERROR: F28: invalid dependency reference 'F27 (Phase 1a)'`
- **Requested improvements:**
  1. Run `todo --check` (or equivalent `validate_all()`) automatically on every mutating command so invalid state is caught immediately rather than only when `todo` / `todo --check` is later invoked.
  2. Warn or fail clearly when a `### ...` heading looks like a task card with an unsupported/malformed ID instead of silently attaching its metadata (`Depends on:`, notes, body) to the previous valid task.
  3. Add regression tests covering malformed/composite `###` headings with `> - **Depends on:**` lines and automatic validation on mutating commands.

---

### ⏸️ [HOLD] P1: JSON output mode (`--json`)

> - **Depends on:** `F62 -> F71 -> F72`, `F78`, `F101 -> F102 -> F103 -> F104`
> - **Note:** Defer machine-readable JSON output until an external client or dashboard is needed

- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (base task title without note), `note` (task metadata note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
