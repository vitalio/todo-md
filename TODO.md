### 🔎 [REVIEW] F103: Parse compact single-line archive entries, add Git body recovery, and cache parsed task files

> - **Note:** dual-read compact archive parser, Git body recovery, and discovery_session file/blob cache

- Define `ARCHIVE_FULL_CARD_LIMIT = 20` and `COMPACT_ARCHIVE_LINE_RE` in `src/header.py` for single-line archive list items (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`), ensuring `ANY_ID_RE` recognizes compact archive IDs for `highest_ids_in_use()`.
- Extend `src/parser.py` for dual-read archive compatibility:
  - Update `parse_tasks_in_text()` so archive files (`TODO_ARCHIVE.md` and `<stem>_ARCHIVE.md`) parse both multi-line v1/v2 cards and self-contained single-line bullet entries (`body = ""`, unescaping `\*` inside `*<note>*` without swallowing subsequent lines), while keeping active `TODO.md` strictly multi-line cards.
  - Extend `parse_dependency_clauses()` and `parse_task_dependencies()` to parse trailing ` · depends: ` backticked clauses on compact archive lines so DAG construction (`src/dag.py`, `src/chain_dag.py`) and `format_dependency_summary()` preserve transitive archive edges.
  - Update `validate_all()` and `validate_task_section_markdown()` (`todo --check`) to validate compact archive lines in archive files (emoji/status alignment, `DONE`/`CANCELED`-only enforcement, duplicate IDs, balanced titles and inline code, dependency syntax/refs, and rejection of orphan lines outside tasks) and reject compact single-line tasks in `TODO.md`.
- Cache parsed per-file task lists and historical Git blob parses in `_DiscoveryCache` (`src/workspace.py`, `src/parser.py`, `src/chain_dag.py`) within `discovery_session()` so `collect_all_tasks()`, `build_execution_chain_dag()`, `validate_all()`, and multi-ID Git body lookups parse each file or Git snapshot at most once per read-only pass.
- Add `recover_archived_task_body_from_git()` (`src/transitions.py` / `src/parser.py`) querying `HEAD` and `git log -n 1 -G` via `_git_run()` and `parse_tasks_in_text()` (falling back cleanly when `.git` is absent or shallow), and hydrate empty archived bodies on demand in `format_task_card()` (`src/render.py`, covering `todo <ID>...`, `todo --show <ID>...`, and `-B`/`--bundle` in `src/bundle.py`), in `cmd_summary()` / `cmd_workspace_summary()` via `_format_task_for_summary()` when explicit target `<ID>...` filters are provided (`todo --archive --full <ID>...`, `todo --all --full <ID>...`), and in `cmd_transition()` (`todo --reopen <ID>...`).
- Add unit tests in `tests/test_parser.py`, `tests/test_dag.py`, `tests/test_render.py`, `tests/test_bundle.py`, and `tests/test_transitions.py`.

---

### 🔎 [REVIEW] F104: Serialize two-zone rolling archive in TODO_ARCHIVE.md, migrate via --format, and sync docs

> - **Depends on:** `F103`
> - **Note:** two-zone rolling archive serialization, --format migration, docs, and tests

- Implement canonical two-zone archive serialization in `src/transitions.py` and `src/commands.py`:
  - Keep indices `0 .. ARCHIVE_FULL_CARD_LIMIT - 1` (top 20 archived tasks) as canonical three-part v2 cards separated by `---`, and serialize indices `>= ARCHIVE_FULL_CARD_LIMIT` as a contiguous single-line Markdown bullet list (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`, escaping bare `*` outside inline code spans in notes) separated from the top cards by a single `---` divider.
  - Apply canonical two-zone archive serialization across `_insert_task_section()`, `_extract_and_remove_task()`, `cmd_transition()` (`todo --done`, `todo --cancel`, `todo --reopen`), `_rewrite_project_tasks_and_deps()` (`todo --rename`, updating both task IDs and ` · depends: ` clauses), and `cmd_format()` (`todo --format`, guaranteeing idempotent `already formatted` status after archive mutations).
- Rebuild `./todo` (`python3 build.py`), run `./todo --format` to migrate the repository `TODO_ARCHIVE.md` to the two-zone layout, and verify `./todo --check`.
- Sync `src/header.py` (`--help`), `README.md`, and `AGENTS.md` with the two-zone rolling archive contract (`ARCHIVE_FULL_CARD_LIMIT = 20` full v2 cards + compact single-line history with transparent Git body recovery on `todo <ID>` and `--reopen`).
- Add unit tests in `tests/test_transitions.py`, `tests/test_commands.py`, and `tests/test_cli.py` covering rolling compaction past 20 tasks, `--format` migration and idempotency, `--rename`, `--reopen`, and doc sync.

---

### 🎯 [NEXT] F105: Route active L* tasks through REVIEW on --done and sync docs

> - **Depends on:** `F104`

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
