### 🔎 [REVIEW] B23: Keep canonical 🔵 WIP status badge on blocked WIP tasks

> - **Note:** Centralized active status badge formatting in format_active_status_badge and kept canonical WIP badge on blocked WIP tasks

- Bump: `PATCH`
- Preserve the `🔵 WIP` badge in Quest-Log and `--list` views even when a `WIP` task still has unsatisfied upstream prerequisites, restricting the `⏳` hourglass badge override strictly to blocked `NEXT` tasks (`⏳ NEXT`):
  - **Shared status-badge helper (`src/style.py`, `src/render_chain.py`, `src/render_list.py`)**:
    - Centralize active row status-badge formatting into a single helper (for example `format_active_status_badge(status, emoji, is_blocked)` in `src/style.py`) instead of repeating inline `emoji = "⏳" if ...` expressions across `_node_badge()` and `_format_row()` in `src/render_chain.py` and `cmd_list()` and `cmd_workspace_list()` in `src/render_list.py`.
    - Substitute `⏳` only when `status == "NEXT" and is_blocked`; always render `WIP` with its canonical `🔵 WIP` badge so started in-progress work stands out immediately while dependency blockers continue to appear explicitly in row tags (`· 🔒 blocked by: ...` in Quest-Log and `[blocked: ...]` in `--list`).
    - Keep DAG readiness semantics (`_is_ready_in_dag()`, `-r` / `--ready`, `--next-id` / `--next`, and `⏳ <N> blocked` summary counts) unchanged.
  - **Unit tests (`tests/test_render_list.py`, `tests/test_render_chain.py`)**:
    - Update blocked `WIP` assertions in `tests/test_render_list.py` (local and workspace `--list`) from `⏳ WIP` to `🔵 WIP` while verifying `[blocked: ...]` suffixes remain intact and blocked `NEXT` rows still render `⏳ NEXT`.
    - Add Quest-Log coverage in `tests/test_render_chain.py` (default flat chain and `-t` / `--tree`) verifying that a `WIP` task with unsatisfied prerequisites renders `🔵 WIP` alongside `🔒 blocked by: ...` while blocked `NEXT` tasks render `⏳ NEXT`.
- Acceptance criteria:
  - Blocked `WIP` tasks render `🔵 WIP` (never `⏳ WIP`) across Quest-Log (`todo`, `todo -t`) and list (`todo -l`, workspace `todo -l`) views while retaining `🔒 blocked by: ...` / `[blocked: ...]` dependency annotations.
  - Blocked `NEXT` tasks continue to render `⏳ NEXT`, and `todo -r` / `todo --next-id` continue to exclude blocked `WIP` tasks.
  - `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

---

### ⏸️ [HOLD] P1: JSON output mode (`--json`)

> - **Depends on:** `F62 -> F71 -> F72`, `F78`, `F101 -> F102`
> - **Note:** Defer machine-readable JSON output until an external client or dashboard is needed

- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (base task title without note), `note` (task metadata note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
