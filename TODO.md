# 🔎 [REVIEW] F98: Dynamic column widths and outlier-capped ID alignment in Quest-Log and --list — *Dynamic column widths and outlier-capped ID alignment*

- Replace fixed minimum column paddings (`6`, `16`, `24`, `28` for ID/ref/file and `14` for status) with dynamic column sizing derived from displayed rows and in-cell wrapping for outlier IDs:
  - **Shared column-width & cell-wrapping helpers (`src/render.py`):**
    - Compute the ID/lead column width from the maximum displayed cell width across rendered rows, discarding extreme outliers (e.g., capping when a small tail of unusually long `project:ID` values exceeds the main distribution, plus an upper ceiling such as 24-28 cols) so normal rows stay compact.
    - When an outlier ID/ref exceeds the computed ID column width, wrap the ID/ref **inside its fixed-width ID cell** across lines `1..K` (preferring a split at `:` when `project:ID` fits cleanly, otherwise wrapping by display width) while keeping the `STATUS` badge and the start of the task description on line 1 aligned to their respective columns.
    - Compute the `STATUS` column width dynamically from the maximum displayed status badge width in the rendered rows (capped at 14 cols) instead of hardcoding `14`.
  - **Quest-Log (`cmd_chain()` in `src/render_chain.py`):**
    - In default flat Quest-Log mode, compute a **single unified** ID column width and `STATUS` column width across all displayed sections (`Chain 1..N` and `Standalone tasks:`) so status badges and task titles align vertically across all chains and standalone rows.
    - In `--tree` mode, keep per-chain local lead-column sizing for tree branch prefixes (without the hardcoded `24`-col floor), while sizing the `STATUS` column dynamically from displayed badges.
    - Keep the 2-space left indent only on `--tree` rows under `Chain N`, removing the redundant 2-space left indent on flat `Chain` rows and `Standalone tasks:` rows.
  - **List views (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`):**
    - Remove the redundant 2-space left indent so list rows start directly at the ID / `project:ID` column.
    - Size the ID / `project:ID`, `STATUS`, and file columns dynamically from displayed rows (without hardcoded `6` / `16` / `28` minimum floors), wrapping extreme outlier `project:ID` cells inside the ID column.
- Update `HELP_NOTES` in `src/header.py` (and `README.md` if applicable) to describe dynamic column widths and outlier ID wrapping, rebuild `./todo` (`python3 build.py`), and add unit tests in `tests/test_chain.py` and `tests/test_commands.py` covering dynamic widths, unified flat Quest-Log alignment across chains, local `--tree` lead width, absence of leading indent in `--list` and `Standalone tasks:`, and in-cell wrapping of extreme outlier IDs.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
