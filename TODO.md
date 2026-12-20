### 🔎 [REVIEW] F105: Route active L* tasks through REVIEW on --done and sync docs

> - **Depends on:** `F104`
> - **Note:** Route active L* tasks through REVIEW on --done and sync docs

- Update `_resolve_done_target_status()` in `src/transitions.py` so only `D*` design tasks (or explicit `force_archive=True` via `--archive`, tasks already in `REVIEW`, or legacy `STALE_COMPLETION_NOTE_RE` completion notes) archive directly to `DONE` in `TODO_ARCHIVE.md` (`if force_archive or _task_prefix(target) == "D":`), while active `L*` tasks transition to `🔎 [REVIEW]` in `TODO.md` on the first `todo --done` call and archive to `✅ [DONE]` on the second `todo --done` call from `REVIEW`.
- Update `HELP_LIFECYCLE_COMMANDS` (`--done`) and `HELP_PREFIXES` (`L`) in `src/header.py` so `--done` documents transitioning active non-`D*` tasks to `🔎 [REVIEW]` and archiving `REVIEW`/`D*` tasks (or with `--archive`) to `TODO_ARCHIVE.md` as `✅ [DONE]`, and prefix `L` no longer states `archived directly by --done`.
- Sync `README.md` (`todo --done` command reference row and `L` prefix bullet) and `AGENTS.md` (`Review gate & unlock feedback loop`: `active non-D* tasks`) with the updated `L*` review lifecycle.
- Add unit tests in `tests/test_transitions.py` and `tests/test_cli.py` verifying that `todo --done L1` transitions an active `L1` task to `🔎 [REVIEW]` in `TODO.md` (keeping downstream `Depends on: L1` tasks blocked), a second `todo --done L1` (or `todo --done --archive L1`) archives `L1` to `TODO_ARCHIVE.md` as `✅ [DONE]` and unblocks dependents, `todo --done D1` still archives `D1` directly, and `-h`/`--help` reflects the updated `non-D*` and `L` descriptions.
- Rebuild `./todo` (`python3 build.py && python3 build.py --check`), run `python3 -m unittest discover -s tests`, and verify `./todo --check`.
- Bump: `MINOR`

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
