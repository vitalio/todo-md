### 🎯 [NEXT] F103: Parse compact single-line archive entries, add Git body recovery, and cache parsed task files

> - **Note:** changes requested: fix compact tail · depends: disambiguation, note-less em-dash title validation, search matching/hydration, and merge-parent Git recovery

- Define `ARCHIVE_FULL_CARD_LIMIT = 20` and `COMPACT_ARCHIVE_LINE_RE` in `src/header.py` for single-line archive list items (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`), ensuring `ANY_ID_RE` recognizes compact archive IDs for `highest_ids_in_use()`.
- Extend `src/parser.py` for dual-read archive compatibility:
  - Update `parse_tasks_in_text()` so archive files (`TODO_ARCHIVE.md` and `<stem>_ARCHIVE.md`) parse both multi-line v1/v2 cards and self-contained single-line bullet entries (`body = ""`, unescaping `\*` inside `*<note>*` without swallowing subsequent lines), while keeping active `TODO.md` strictly multi-line cards.
  - Extend `parse_dependency_clauses()` and `parse_task_dependencies()` to parse trailing ` · depends: ` backticked clauses on compact archive lines so DAG construction (`src/dag.py`, `src/chain_dag.py`) and `format_dependency_summary()` preserve transitive archive edges.
  - Update `validate_all()` and `validate_task_section_markdown()` (`todo --check`) to validate compact archive lines in archive files (emoji/status alignment, `DONE`/`CANCELED`-only enforcement, duplicate IDs, balanced titles and inline code, dependency syntax/refs, and rejection of orphan lines outside tasks) and reject compact single-line tasks in `TODO.md`.
- Cache parsed per-file task lists and historical Git blob parses in `_DiscoveryCache` (`src/workspace.py`, `src/parser.py`, `src/chain_dag.py`) within `discovery_session()` so `collect_all_tasks()`, `build_execution_chain_dag()`, `validate_all()`, and multi-ID Git body lookups parse each file or Git snapshot at most once per read-only pass.
- Add `recover_archived_task_body_from_git()` (`src/transitions.py` / `src/parser.py`) querying `HEAD` and `git log -n 1 -G` via `_git_run()` and `parse_tasks_in_text()` (falling back cleanly when `.git` is absent or shallow), and hydrate empty archived bodies on demand in `format_task_card()` (`src/render.py`, covering `todo <ID>...`, `todo --show <ID>...`, and `-B`/`--bundle` in `src/bundle.py`), in `cmd_summary()` / `cmd_workspace_summary()` via `_format_task_for_summary()` when explicit target `<ID>...` filters are provided (`todo --archive --full <ID>...`, `todo --all --full <ID>...`), and in `cmd_transition()` (`todo --reopen <ID>...`).
- Add unit tests in `tests/test_parser.py`, `tests/test_dag.py`, `tests/test_render.py`, `tests/test_bundle.py`, and `tests/test_transitions.py`.

- Review (040ce65 — changes requested):
  - Delivered & verified:
    - `ARCHIVE_FULL_CARD_LIMIT = 20`, `COMPACT_ARCHIVE_LINE_RE`, and `ANY_ID_RE` compact archive ID detection in `src/header.py`.
    - Dual-read `parse_tasks_in_text()` in `src/parser.py` for `TODO_ARCHIVE.md` and `<stem>_ARCHIVE.md` (keeping active `TODO.md` strictly multi-line cards and rejecting compact entries in `TODO.md` during `validate_all()`), transitive dependency resolution in `src/dag.py` and `src/chain_dag.py`, and `_DiscoveryCache` per-file and Git-blob parse caching in `src/workspace.py`, `src/parser.py`, and `src/transitions.py`.
    - On-demand `recover_archived_task_body_from_git()` and `_hydrate_archived_task()` in `src/transitions.py` wired into `format_task_card()`, `cmd_show()`, `_show_tasks()`, `-B`/`--bundle`, targeted `cmd_summary()`/`cmd_workspace_summary()`, and `cmd_transition()` (`--reopen`), with `.git`-less and shallow-clone fallbacks.
  - To fix:
    1. Disambiguate trailing ` · depends:` from literal `· depends:` inside titles and `*<note>*` in `_split_compact_archive_tail()` (`src/parser.py`): `_COMPACT_DEPENDS_SUFFIX_RE.search(masked)` currently masks only inline backticks (not `*<note>*`) and matches the leftmost `· depends:` greedily. On `` - ✅ [DONE] F1: Clean title — *2026-12-19, verified · depends: parsing* · depends: `D1` `` or `` - ✅ [DONE] F1: Support · depends: clause — *2026-12-19* · depends: `D1` ``, `_split_compact_archive_tail()` matches inside the note or title, truncating `base_title`, dropping `note` (`None`), and corrupting `depends_raw` (`invalid dependency reference` and `truncated/malformed task heading title` in `todo --check`). Ensure `_split_compact_archive_tail()` never splits inside `*<note>*`, extracts only a genuine trailing ` · depends:` suffix, and symmetrically unescapes escaped note characters (paired with `F104` compact serialization).
    2. Fix false-positive `unclosed_note` header validation in `validate_all()` -> `_record_header()` (`src/parser.py`): `unclosed_note` currently checks `re.search(r"(?:^|\s)—\s+\*", masked_bt)` whenever `is_compact and note_val is None`, rejecting valid note-less compact entries whose title contains `— *` with closed emphasis (`- ✅ [DONE] F1: Fix — *italic* handling in parser`) or globs (`- ✅ [DONE] F1: Ignore temp files — *.pyc and *.tmp`), even though those titles pass `validate_all()` as multi-line cards. Flag `unclosed_note` only when a trailing ` — *...` note delimiter is actually left unclosed while accepting titles valid on multi-line cards.
    3. Include unescaped `note` in `task_matches_pattern()` (`src/parser.py`) and hydrate targeted `<ID>...` tasks before `-s`/`--search` filtering in `_collect_filtered_tasks()` (`src/query.py`) and `cmd_summary()`/`cmd_workspace_summary()` (`src/render.py`): compact `section` text stores escaped `\*` (`TODO\*.md`, `D\*/L\*`) while unescaped `t["note"]` (`TODO*.md`, `D*/L*`) is omitted from `haystack`, causing `-s 'TODO\*\.md'` to stop matching once a card compacts; additionally, `todo --full <ID> -s <body_query>`, `todo --archive --full <ID> -s <body_query>`, and `todo --archive --overview <ID> -s <body_query>` evaluate `task_matches_pattern()` before `_hydrate_archived_task()` and exit `1` with `no tasks match` even when `todo <ID> -s <body_query>` succeeds.
    4. Check all parent commits (`shas[1:]`) before `commit_sha` in `recover_archived_task_body_from_git()` (`src/transitions.py`) when `git log --format="%H %P"` lands on a multi-parent merge commit, and add regression unit tests in `tests/test_parser.py`, `tests/test_render.py`, and `tests/test_transitions.py` covering items 1-4.

---

### 🎯 [NEXT] F104: Serialize two-zone rolling archive in TODO_ARCHIVE.md, migrate via --format, and sync docs

> - **Depends on:** `F103`
> - **Note:** changes requested: preserve round-trip safety for literal · depends: and trailing backslashes in compact archive serialization and deduplicate --rename compact tail rewriting

- Implement canonical two-zone archive serialization in `src/transitions.py` and `src/commands.py`:
  - Keep indices `0 .. ARCHIVE_FULL_CARD_LIMIT - 1` (top 20 archived tasks) as canonical three-part v2 cards separated by `---`, and serialize indices `>= ARCHIVE_FULL_CARD_LIMIT` as a contiguous single-line Markdown bullet list (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`, escaping bare `*` outside inline code spans in notes) separated from the top cards by a single `---` divider.
  - Apply canonical two-zone archive serialization across `_insert_task_section()`, `_extract_and_remove_task()`, `cmd_transition()` (`todo --done`, `todo --cancel`, `todo --reopen`), `_rewrite_project_tasks_and_deps()` (`todo --rename`, updating both task IDs and ` · depends: ` clauses), and `cmd_format()` (`todo --format`, guaranteeing idempotent `already formatted` status after archive mutations).
- Rebuild `./todo` (`python3 build.py`), run `./todo --format` to migrate the repository `TODO_ARCHIVE.md` to the two-zone layout, and verify `./todo --check`.
- Sync `src/header.py` (`--help`), `README.md`, and `AGENTS.md` with the two-zone rolling archive contract (`ARCHIVE_FULL_CARD_LIMIT = 20` full v2 cards + compact single-line history with transparent Git body recovery on `todo <ID>` and `--reopen`).
- Add unit tests in `tests/test_transitions.py`, `tests/test_commands.py`, and `tests/test_cli.py` covering rolling compaction past 20 tasks, `--format` migration and idempotency, `--rename`, `--reopen`, and doc sync.

- Review (3704152 — changes requested):
  - Delivered & verified:
    - Two-zone archive serialization (`_serialize_archive_tasks()`, `_join_card_sections()`, `_canonicalize_compact_task_dict()`, `_build_compact_archive_line()`) in `src/transitions.py` keeping top `ARCHIVE_FULL_CARD_LIMIT = 20` entries as v2 cards separated by `---` and indices `>= 20` as a contiguous compact bullet list, with automatic Git hydration when top-zone removal promotes index `20 -> 19`.
    - Two-zone archive integration across `cmd_transition()`, `_insert_task_section()`, `_extract_and_remove_task()`, `_edit_single_task()`, `_append_single_task()`, `_rewrite_project_tasks_and_deps()`, and `cmd_format()` (including repository `TODO_ARCHIVE.md` migration), plus synced `--help` (`src/header.py`), `README.md`, and `AGENTS.md`.
  - To fix:
    1. Guarantee lossless, `todo --check`-clean round-trip serialization in `_build_compact_archive_line()` / `_escape_compact_note()` (`src/transitions.py`, paired with `_split_compact_archive_tail()` in `src/parser.py`) for every title and note valid in a v2 card: currently, compacting a valid v2 card whose title or unbackticked note contains literal `· depends:` (such as `todo --done <ID> -m "verified · depends: rewrite"` or a title mentioning `· depends:` without backticks) emits a compact line that corrupts `title`/`note`/`depends` on read and fails `validate_all()` upon rolling past index 19 or running `todo --format`; additionally, `_escape_compact_note()` doubles trailing odd backslashes (`path C:\` -> `path C:\\` before closing `*`) without symmetrical unescaping on read, permanently mutating `note` to `path C:\\` on reopen or promotion.
    2. Deduplicate compact ` · depends:` tail rewriting in `_rewrite_depends_text()` (`src/commands.py`): `_rewrite_depends_text()` currently duplicates `_mask_inline_code_same_length()` + `_COMPACT_DEPENDS_SUFFIX_RE.search()` instead of reusing canonical compact-tail splitting from `src/parser.py`, causing `todo --rename` to skip rewriting `` · depends: `<ID>` `` when a compact task's title or `*<note>*` contains literal `· depends:`.
    3. Rebuild `./todo` (`python3 build.py && python3 build.py --check`), verify `./todo --format` idempotency and `./todo --check`, and add regression tests in `tests/test_transitions.py` and `tests/test_commands.py` covering rolling compaction, `--format`, `--rename`, and `--reopen` on titles and notes containing literal `· depends:`, `— *...`, and trailing backslashes.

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
