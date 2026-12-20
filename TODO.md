### 🔎 [REVIEW] F106: Validate mutating writes transactionally and diagnose malformed task headings cleanly

> - **Note:** isolated malformed card boundaries, added file:line heading diagnostics, and made all mutating writes transactional

#### Context & problem

- `parse_tasks_in_text()` in `src/parser.py` only closes an open task card when an unfenced line matches strict `HEADING_RE` (`[A-Z]\d+`) or (in archive files) `COMPACT_ARCHIVE_LINE_RE`. Card dividers (`---`, `HR_DIVIDER_RE`) and malformed task-like headings (such as `### ⚪ [NEW] F27 (Phase 1a): ...`) do not terminate the preceding card:
  - When a malformed `###` card follows a valid task (`F28`), its `> - **Depends on:**` metadata, notes, and body are silently attached to `F28`, causing read/DAG views (`build_execution_chain_dag()` in `src/chain_dag.py`, `cmd_show()` in `src/render.py`) to emit misleading repeated `ERROR: F28: invalid dependency reference 'F27 (Phase 1a)'` diagnostics and `validate_task_section_markdown()` to misclassify the card header as a body subheading (`use '####' or deeper`).
  - When a malformed `###` card appears at the top of `TODO.md` before the first valid task, `parse_tasks_in_text()` drops it (`current is None`), and subsequent mutating commands re-serialize only parsed tasks and silently erase the malformed card from disk before `validate_all()` runs.
- `_finalize_mutation()` in `src/transitions.py` runs `validate_all(base_dir)` *after* `_write_task_file()` and `_sort_todo_file()` have already overwritten `TODO*.md` on disk and printed confirmation messages to `stdout`, without rollback on failure and without forwarding `explicit_dir=explicit_dir`.

#### Scope & affected symbols

- `src/header.py`: candidate/malformed task-heading detection patterns/helpers alongside `HEADING_RE` and `COMPACT_ARCHIVE_LINE_RE`.
- `src/parser.py`: `parse_tasks_in_text()`, `validate_task_section_markdown()`, `validate_all()`, plus structural/heading scan helper reusable by read/DAG views and pre-write checks.
- `src/chain_dag.py`, `src/render.py`, `src/render_list.py`: surface malformed-heading / orphan-card diagnostics in read and Quest-Log views (`todo`, `todo -t`, `todo -l`, `todo <ID>`, `todo --next`, `todo --next-id`) instead of silently skipping malformed cards or attributing their dependencies to adjacent tasks.
- `src/transitions.py` & `src/commands.py`: `_finalize_mutation()`, `_sort_todo_file()`, `_insert_task_section()`, `cmd_init()`, `cmd_transition()`, `cmd_transition_batch()`, `cmd_done_batch()`, `cmd_reopen()`, `cmd_add()`, `cmd_edit()`, `_edit_single_task()`, `cmd_append()`, `_append_single_task()`, `cmd_rename()`, `cmd_format()`.
- `tests/test_parser.py`, `tests/test_commands.py`, `tests/test_transitions.py`, `tests/test_render_chain.py`.

#### Acceptance criteria

1. **Card boundary isolation:** `parse_tasks_in_text()` terminates the active multi-line card on unfenced `---` dividers (`HR_DIVIDER_RE`) and on unfenced `#` / `###` headings (or `- ` archive lines) that carry task-heading markers (status emoji and/or `[STATUS]` bracket token, or `<ID_TOKEN>:` prefix after status markers) even when `HEADING_RE` fails, so trailing `> - **Depends on:**`, `> - **Note:**`, and prose lines of a malformed card never attach to the previous valid task. Ordinary `#`..`###` prose headings inside a card body (without task-heading markers or preceding `---`) remain rejected as disallowed body subheadings (`use '####' or deeper`).
2. **Actionable malformed-heading diagnostics:** `validate_all()` (`todo --check`) and read/DAG views diagnose malformed/composite task headings (e.g. `F27 (Phase 1a)`, lowercase/multi-letter IDs, unknown status tokens, mismatched status emojis, or missing `: <title>`) with an explicit `file:line` error explaining the invalid task heading / unsupported task ID format (expected `<A-Z><number>`, e.g. `F27`), whether located at the top of the file or after valid tasks, without blaming the preceding task's dependencies.
3. **Transactional validation on every mutating write:** Before re-serializing existing `TODO*.md` files (except `todo --init --force`), mutating commands reject files containing unparsed malformed cards or orphan lines outside parsed tasks so no content can be silently dropped. Every mutating command (`--init`, `--add`, `--edit`, `--append`, `--rename`, `--status`, `--promote`, `--reopen`, `--done`, `--cancel`, `--format`) validates the resulting state with `validate_all(base_dir, explicit_dir=explicit_dir)` (forwarding `explicit_dir` across `-C`, `-p` / orchestrator, and `-f` standalone file modes) before emitting `stdout` success lines or auto-committing, and atomically restores all touched `TODO*.md` files in place (`O_WRONLY | O_CREAT | O_TRUNC`) byte-for-byte on validation failure while allowing valid repair edits (e.g. `todo --edit` clearing a broken `--depends` or stale note) to succeed when the post-edit state is valid.
4. **Regression tests & release level:** Add regression tests covering composite/malformed `###` headings (`F27 (Phase 1a)`, `F27 (Phase 2)`) with `> - **Depends on:**` lines at line 1 and after valid tasks across `todo`, `todo --check`, and mutating commands, plus transactional rollback tests for invalid mutations (missing dependency refs, dependency cycles, pre-existing malformed headers). Release bump: `PATCH`.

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
