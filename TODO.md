# 🔎 [REVIEW] F97: Make agents/todo.md self-sufficient for task CRUD and inline notes without -h — *Make agents/todo.md self-sufficient without -h and fix PTY test drain*

- Bump: `PATCH`
- Update `agents/todo.md` (embedded into `./todo` via `build.py`) so models have complete in-session instructions for creating, inspecting, updating, and closing tasks without running `{{cmd:todo}} -h`:
  - Remove the `run {{cmd:todo}} -h for full CLI options` directive from the opening rule line.
  - Clarify in `Mutate & validate` how task fields are updated:
    - `-m "<note>"` (with `--status`, `--edit`, `--promote`, `--reopen`, `--done`, or `--cancel`) sets or updates the inline heading status note (`— *<note>*`) in the task header.
    - `-b '<body_md>'` in `--edit` replaces the task body while preserving existing `- Depends on:` lines omitted from the new body (`{{cmd:todo}} <ID>` inspects current body content first; `--depends ''` clears dependencies), while `--append` appends new lines to the end of the body without prescribing project-specific body formatting.
    - Document `--status <ID> WIP` for starting active work alongside `--done` and `--cancel`.
- Acceptance criteria:
  - `agents/todo.md` contains no `{{cmd:todo}} -h` prompt, clearly documents inline `-m` heading notes vs `-b` body replacement (preserving omitted `- Depends on:`) and `--append`, stays within `25..45` lines and `<= 80` columns, and remains in sync with `src/header.py` (`--help`) and `README.md`.
  - Unit tests in `tests/test_cli.py` cover the updated `agents/todo.md` contract, and `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

# ⏸️ [HOLD] P1: JSON output mode (`--json`) — *Defer machine-readable JSON output until an external client or dashboard is needed*

- Depends on: F62 -> F71 -> F72, F78
- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (stripped of heading note), `note` (heading note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
