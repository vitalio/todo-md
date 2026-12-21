### ✅ [DONE] F106: Validate mutating writes transactionally and diagnose malformed task headings cleanly

> - **Depends on:** `F104`
> - **Note:** 2026-12-21, verified card boundary isolation, malformed-heading diagnostics, transactional rollback, and multi-project read/mutation error labels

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

- Review (cd18757 — changes requested):
  - Delivered & verified:
    - Card boundary isolation in `parse_tasks_in_text()` (`src/parser.py`, `src/header.py`) for unfenced `---` dividers and malformed `#` / `###` / archive `- ` task-heading candidates, keeping malformed cards (`F27 (Phase 1a)`, `F27 (Phase 2)`) from attaching metadata or prose to adjacent valid tasks while still rejecting ordinary `#`..`###` prose headings inside card bodies.
    - Event-driven heading and orphan scanner (`_iter_task_text_events()`, `scan_unparsed_task_file_errors()`, `scan_read_view_task_file_errors()`) wired into `validate_all()` (`todo --check`) and Quest-Log, card, list, summary, and bundle read views.
    - In-place (`O_WRONLY | O_CREAT | O_TRUNC`) byte-for-byte transactional rollback via `_MutationTransaction` across `--init`, `--add`, `--edit`, `--append`, `--rename`, `--status`, `--promote`, `--reopen`, `--done`, `--cancel`, and `--format`, preserving repair edits and `explicit_dir` forwarding across `-C`, `-p`, `<project>:<ID>`, and `-f`.
  - To fix:
    1. **Silent body truncation on archive writes & missing body card-boundary validation (`src/parser.py`, `src/transitions.py`, `src/commands.py`):** `parse_tasks_in_text()` (`src/parser.py:374-380`) terminates multi-line cards on unfenced `---` (`HR_DIVIDER_RE`) and (in archive files) on unfenced `- ` lines matching `COMPACT_ARCHIVE_LINE_RE` or `is_malformed_task_heading_candidate(..., allow_compact=True)`, but `validate_task_section_markdown()` (`src/parser.py:800-831`) does not reject unfenced `---` dividers or archive-entry bullets inside a card body (`offset > 0`). Archive write paths (`_insert_task_section()` at `src/transitions.py:787`, `cmd_transition()` at `src/transitions.py:992`, `_edit_single_task()` at `src/commands.py:524`, and `_append_single_task()` at `src/commands.py:641`) re-parse `new_sec_str` in memory via `parse_tasks_in_text(new_sec_str, arch_fname)[0]` before writing, silently dropping everything from an unfenced `---` or archive-marker bullet (`- ✅ [DONE] F27 (Phase 1a): ...`) onward and exiting `0` (including when archiving an active `TODO.md` task that passed `todo --add` and `todo --check`). Reject unfenced card-terminating `---` dividers and compact/malformed archive-heading bullets inside task card bodies during section and file validation across both `TODO.md` and `TODO_ARCHIVE.md` with actionable `file:line` diagnostics, ensure archive card serialization cannot silently drop lines from a validated section, and add regression tests across `--add`, `--edit`, `--append`, `--done --archive`, and `--check`.
    2. **False `missing [<STATUS>] token` diagnostics in `diagnose_malformed_task_heading()` (`src/parser.py`, `src/header.py`):** `_TOP_HEADING_PREFIX_RE` and `_CARD_HEADING_CAND_RE` (`src/header.py:84-85`) allow leading indentation (`^\s*`) while `HEADING_RE` / `COMPACT_ARCHIVE_LINE_RE` require column 0, and `_HEADING_DIAG_EB_RE` (`src/parser.py:882`) allows zero whitespace after `[<STATUS>]` (`\s*`) while `HEADING_RE` / `COMPACT_ARCHIVE_LINE_RE` require `\s+`. When a heading fails `HEADING_RE` / `COMPACT_ARCHIVE_LINE_RE` due to leading indentation (`"  ### 🎯 [NEXT] F27: Title"`), missing space after `[<STATUS>]` (`"### 🎯 [NEXT]F27: Title"`, `"- ✅ [DONE]F27: Title"`), or missing space between emoji and `[<STATUS>]` (`"### 🎯[NEXT] F27: Title"`), `if m_eb:` (`src/parser.py:944-1011`) either falls through without returning (even discarding a non-empty `emoji_note`) into line `1013` and falsely reports `missing [<STATUS>] token` while `line.strip()` hides leading spaces, or falls back to the generic message without explaining the missing whitespace. Diagnose leading indentation and missing whitespace around emoji/`[<STATUS>]` explicitly (preserving any mismatched-emoji note and raw indentation context) and cover these shapes in `tests/test_parser.py`.
    3. **Read-view parity in `cmd_projects()` and multi-project `[<project>]` error context (`src/render_list.py`, `src/cli.py`, `src/transitions.py`):** `cmd_projects()` (`src/render_list.py:427-456`, `todo --projects`) calls `parse_task_file(act_p)` without checking `scan_read_view_task_file_errors(p_res)`, exiting `0` and silently omitting malformed cards from open task counts. In addition, orchestrator/multi-project error paths in `todo --done REVIEW` (`src/cli.py:635-641`) and `_MutationTransaction` / `_run_target_batch_transaction()` (`src/transitions.py:317-325, 377-381`) emit bare `ERROR: TODO.md:<line>: ...` without `[<project>]` labels when scanning or validating multiple projects or an external child project from an orchestrator context. Surface `scan_read_view_task_file_errors()` diagnostics in `cmd_projects()` (with `[<project>]` context in workspace mode), include project labels on multi-project/orchestrator pre-scan and transaction validation errors when the failing directory differs from single-project local scope, and add regression tests.
    4. **Dead `_finalize_mutation()`, duplicate per-step `_sort_todo_file()` in transactions, and uncached `scan_read_view_task_file_errors()` (`src/transitions.py`, `src/commands.py`, `src/parser.py`, `src/workspace.py`):** Remove unreferenced `_finalize_mutation()` (`src/transitions.py:390-412`, zero callers across `src/` and `tests/`). Eliminate redundant mid-step `_sort_todo_file()` rewrites inside `_edit_single_task()` (`src/commands.py:531`), `_append_single_task()` (`src/commands.py:647`), and `cmd_transition()` (`src/transitions.py:998, 1017`) by recording promoted task IDs on `_MutationTransaction` and sorting each target directory once in `_MutationTransaction.finalize()`. Cache `scan_read_view_task_file_errors()` results per resolved directory inside `_DiscoveryCache` (`src/workspace.py:266-280`, cleared in `_clear_active_discovery_task_caches()`) so multi-ID `todo <ID>...`, search, and DAG views do not repeatedly re-read and re-scan the same `TODO*.md` files within a single `discovery_session()`.

- Review (66d1a11 — changes requested):
  - Delivered & verified:
    - Unfenced `---` card-divider and `COMPACT_ARCHIVE_LINE_RE` body validation in `validate_task_section_markdown()` (`src/parser.py`), `_parse_single_archive_section()` guarding archive writes in `src/transitions.py` and `src/commands.py` against silent section truncation, and `compact_in_active` error deduplication in `validate_all()`.
    - Leading indentation and missing whitespace diagnostics around heading prefix, status emoji, and `[<STATUS>]` in `diagnose_malformed_task_heading()` (`src/parser.py`, `src/header.py`), preserving raw indentation and mismatched-emoji notes without false `missing [<STATUS>] token` errors.
    - Read-view validation parity in `cmd_projects()` (`src/render_list.py`), `[<project>]` error labels on `todo --done REVIEW` (`src/cli.py`), `_show_tasks()` / `cmd_show()` (`src/query.py`, `src/render.py`), and `_MutationTransaction` / `_run_target_batch_transaction()` / `cmd_rename()` (`src/transitions.py`, `src/commands.py`).
    - Removal of dead `_finalize_mutation()`, single-pass per-directory `_sort_todo_file()` in `_MutationTransaction.finalize()` preserving multi-task and multi-project promotion rank (`src/transitions.py`, `src/chains.py`), and `discovery_session()` caching of `scan_read_view_task_file_errors()` (`src/parser.py`, `src/workspace.py`).
  - To fix:
    1. **Overbroad `CANDIDATE_ARCHIVE_MARKER_RE` rejecting valid Markdown prose bullets and splitting full v2 archive cards (`src/header.py`, `src/parser.py`, `tests/test_parser.py`, `tests/test_commands.py`):** `CANDIDATE_ARCHIVE_MARKER_RE` (`src/header.py:76-83`) matches any `- ` bullet starting with a bare status emoji followed by whitespace (`- ✅ All unit tests pass`, `- ❌ Never force-push`), an inline-code or plain bracketed status token without emoji or `<ID>:` suffix (``- `[REVIEW]` tasks sit ahead of `NEXT` ``, `- [WIP] active work item`), or an arbitrary `[Tag]` / `` `[Tag]` `` followed within 40 characters by `:` (`- [Stage 1] gate: verify passing checks`, ``- `[CLI]` option: prints help``, `- [Note] edge case: handle empty input`). As a result, `validate_task_section_markdown()` (`src/parser.py:842-847`) rejects ordinary prose bullets across `--add`, `--edit`, `--append`, and `--check` as `disallowed archive-heading bullet in task body`, while `parse_tasks_in_text()` and `_iter_task_text_events()` (`src/parser.py:374-380, 1152-1170`) prematurely terminate full v2 cards in `TODO_ARCHIVE.md` on those bullets, truncating the card body and flagging trailing bullets as `orphan line outside task entries`. Tighten compact archive-heading candidate detection so it only matches genuine malformed compact task-heading shapes (status emoji + `[...]` token, status emoji + `<ID_TOKEN>:` prefix, non-ASCII emoji + known `[<STATUS>]`, or unbackticked known `[<STATUS>]` followed by a task-ID/colon heading tail) while preserving legitimate prose bullets across both `TODO.md` and `TODO_ARCHIVE.md` full v2 cards, and add regression tests.
    2. **Misclassified `archive-heading bullet` diagnostic on spaceless `#`..`###` headings inside card bodies (`src/parser.py`, `tests/test_parser.py`):** `_CARD_HEADING_CAND_RE` (`src/header.py:85`) matches `#`..`###` without trailing whitespace before non-ASCII characters or `[` (`###🎯 [NEXT] F27: No space`, `##[WIP] F2: No space`, `#🎯 [NEW] F3: No space`), whereas `_BODY_FORBIDDEN_HEADING_RE` (`src/parser.py:8, 822`) still requires `(?:\s|$)`. Spaceless `#`..`###` heading candidates inside a task body bypass `_BODY_FORBIDDEN_HEADING_RE` and hit `is_malformed_task_heading_candidate(..., allow_compact=True, at_top_level=False)` at `src/parser.py:842`, emitting the wrong message (`has disallowed archive-heading bullet in task body ('- <emoji> [<STATUS>] ...' terminates archive cards...)`). Diagnose `#`..`###` body lines (including spaceless task-heading candidates) as disallowed `#`..`###` headings in task bodies rather than `- <emoji> [<STATUS>] ...` archive bullets, reserving the `archive-heading bullet` message strictly for `-` bullet lines, and cover spaceless `#`..`###` body headings in `tests/test_parser.py`.
    3. **Missing `[<project>]` error context on positional-project read views from an orchestrator (`src/query.py`, `src/render.py`, `src/render_list.py`, `tests/test_render_chain.py`):** `_check_scope_structure()` in `_quest_log()` (`src/query.py:606-616`) sets `chk_dirs = [(None, p.resolve()) for p in proj_filters]` whenever positional `proj_filters` are passed without `-F`, omitting `[<project>]` labels on `todo <child> --last`, `todo <child_a> <child_b> --last`, `todo <child> --last-id`, `todo <child> REVIEW -B`, `todo <child_a> <child_b> -s <query>`, and `todo <child> --full -s <query>`. Likewise, single-project positional filter dispatch from an orchestrator (`todo <child> -l`, `todo <child> REVIEW`, `todo <child> --overview` at `src/query.py:776-790, 866-879`) calls `cmd_summary()` (`src/render.py:147-151`) and `cmd_list()` (`src/render_list.py:21-25`), which ignore `project_label` when emitting `scan_read_view_task_file_errors()` diagnostics for an external child project. Include `[<project>]` context whenever those read views report structural errors across multiple projects or an external project different from the invocation `base_dir` (keeping single-project local `-C <child>` / `-p <child>` invocations unlabeled), and add regression coverage in `tests/test_render_chain.py`.

---

### ✅ [DONE] F105: Route active L* tasks through REVIEW on --done and sync docs

> - **Depends on:** `F104`
> - **Note:** 2026-12-20, verified L* REVIEW transition on --done, docs sync, and unit tests (372bf6b)

- Update `_resolve_done_target_status()` in `src/transitions.py` so only `D*` design tasks (or explicit `force_archive=True` via `--archive`, tasks already in `REVIEW`, or legacy `STALE_COMPLETION_NOTE_RE` completion notes) archive directly to `DONE` in `TODO_ARCHIVE.md` (`if force_archive or _task_prefix(target) == "D":`), while active `L*` tasks transition to `🔎 [REVIEW]` in `TODO.md` on the first `todo --done` call and archive to `✅ [DONE]` on the second `todo --done` call from `REVIEW`.
- Update `HELP_LIFECYCLE_COMMANDS` (`--done`) and `HELP_PREFIXES` (`L`) in `src/header.py` so `--done` documents transitioning active non-`D*` tasks to `🔎 [REVIEW]` and archiving `REVIEW`/`D*` tasks (or with `--archive`) to `TODO_ARCHIVE.md` as `✅ [DONE]`, and prefix `L` no longer states `archived directly by --done`.
- Sync `README.md` (`todo --done` command reference row and `L` prefix bullet) and `AGENTS.md` (`Review gate & unlock feedback loop`: `active non-D* tasks`) with the updated `L*` review lifecycle.
- Add unit tests in `tests/test_transitions.py` and `tests/test_cli.py` verifying that `todo --done L1` transitions an active `L1` task to `🔎 [REVIEW]` in `TODO.md` (keeping downstream `Depends on: L1` tasks blocked), a second `todo --done L1` (or `todo --done --archive L1`) archives `L1` to `TODO_ARCHIVE.md` as `✅ [DONE]` and unblocks dependents, `todo --done D1` still archives `D1` directly, and `-h`/`--help` reflects the updated `non-D*` and `L` descriptions.
- Rebuild `./todo` (`python3 build.py && python3 build.py --check`), run `python3 -m unittest discover -s tests`, and verify `./todo --check`.
- Bump: `MINOR`

---

### ✅ [DONE] F104: Serialize two-zone rolling archive in TODO_ARCHIVE.md, migrate via --format, and sync docs

> - **Depends on:** `F103`
> - **Note:** 2026-12-20, verified 4f1c8c4: lossless two-zone rolling archive serialization, --format migration, and synced docs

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

- Review (37318b9 — changes requested):
  - Delivered & verified:
    - Symmetrical trailing odd/even backslash escaping in `_escape_compact_note()` (`src/transitions.py`) paired with `_unescape_compact_note()` (`src/parser.py`).
    - Canonical compact-tail splitting reuse via `_split_compact_tail_parts()` in `_rewrite_depends_text()` (`src/commands.py`) for `todo --rename`, synced `./todo` build and installed binary, and idempotent repository `TODO_ARCHIVE.md` formatting.
  - To fix:
    1. Complete lossless, `todo --check`-clean round-trip serialization in `_build_compact_archive_line()` / `_escape_compact_title()` (`src/transitions.py`, paired with `F103` `_split_compact_tail_parts()`, `_unescape_compact_title()`, and `_record_header()` in `src/parser.py`) for every title and note valid in a v2 card: (a) when `has_trailing_deps` is `True` (or `clean_note` is present), `escape_plain_depends=(clean_note is None and not has_trailing_deps)` leaves literal `· depends:` unescaped in `title`, causing note-less v2 cards like `Fix — *italic* · depends: parser` with `Depends on: D1` to misparse `— *italic*` as `*<note>*`, skip `todo --rename` on `D1`, and fail `todo --check` upon rolling to index `>= 20` or running `todo --format`; and (b) valid note-less v2 cards containing non-dot em-dash star tokens (`Support standalone pairs — *_ARCHIVE.md`, `Document pointer deref — *ptr in C`, `Em-dash star at end — *`) or unmatched `[` outside inline code pass `validate_all()` at indices `0..19` as v2 cards but fail `validate_all()` upon rolling compaction (`19 -> 20`) or `todo --format`.
    2. Rebuild `./todo` (`python3 build.py && python3 build.py --check`), reinstall locally (`sh install.sh --yes >/dev/null`), verify `./todo --format` idempotency and `./todo --check`, and add regression tests in `tests/test_transitions.py` and `tests/test_commands.py` covering rolling compaction (`19 -> 20`), `--format`, `--rename`, and promotion/reopen (`20 -> 19` / `--reopen`) for those titles.

---

### ✅ [DONE] F103: Parse compact single-line archive entries, add Git body recovery, and cache parsed task files

> - **Note:** 2026-12-20, verified 4f1c8c4: dual-read compact archive parser, Git body recovery, parse cache, and --all search hydration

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

- Review (37318b9 — changes requested):
  - Delivered & verified:
    - Multi-parent merge commit traversal (`git log -m` inspecting all parent SHAs `shas[1:]` before `shas[0]`) in `recover_archived_task_body_from_git()` (`src/transitions.py`), verified on multi-parent merge history and across repository `TODO_ARCHIVE.md` entries.
    - Unescaped `note` matching in `task_matches_pattern()` (`src/parser.py`) and pre-search Git body hydration for targeted `<ID>...` queries in `cmd_show()`, `_show_tasks()`, `_collect_filtered_tasks()`, `cmd_summary()` / `cmd_workspace_summary()`, `resolve_last_task_id()`, and `cmd_list()` / `cmd_workspace_list()`.
    - Note-before-depends tail parsing in `_split_compact_tail_parts()` (`src/parser.py`) when `*<note>*` is present, symmetrical trailing-backslash note unescaping in `_unescape_compact_note()`, and closed-emphasis / dot-glob handling in `_has_unclosed_compact_note()`.
  - To fix:
    1. Disambiguate note-less titles containing closed `— *...*` emphasis followed by literal `· depends:` in `_split_compact_tail_parts()` (`_COMPACT_NOTE_AND_DEPS_RE` in `src/parser.py`, paired with `F104` `_build_compact_archive_line()` / `_escape_compact_title()` in `src/transitions.py`): on a valid note-less v2 card with title `Fix — *italic* · depends: parser` and `Depends on: D1`, compact serialization leaves literal `· depends:` unescaped (`escape_plain_depends=False` when `has_trailing_deps=True`) and `_COMPACT_NOTE_AND_DEPS_RE` matches `— *italic*` as `*<note>*` and ``parser · depends: `D1` `` as `depends_raw`, truncating `title` to `'Fix'`, hallucinating `note='italic'`, and failing `todo --check` with `invalid dependency reference`.
    2. Enforce title validation parity between multi-line v2 cards and compact archive lines in `validate_all()` -> `_record_header()` and `_has_unclosed_compact_note()` (`src/parser.py`, paired with `F104` compact serialization): note-less titles accepted on multi-line cards such as `Support standalone pairs — *_ARCHIVE.md`, `Document pointer deref — *ptr in C`, `Em-dash star at end — *`, and titles with unmatched `[` outside inline code (`bad_brackets` is currently gated on `is_compact`) pass `validate_all()` at indices `0..19` as v2 cards yet fail `validate_all()` (`truncated/malformed task heading title`) once compacted to index `>= 20`, whereas genuinely unclosed hand-edited compact notes (`— *2026-12-18 unclosed`) must remain rejected.
    3. Hydrate targeted `<ID>...` tasks before `-s` / `--search` filtering in `--all` Quest-Log views (`_quest_log()` step 7 in `src/query.py` and `_matches_search()` in `cmd_chain()` in `src/render_chain.py`): `todo --all <ID> -s <body_query>` and `todo --all -F <ID> -s <body_query>` (plus `-t` and `-B` Quest-Log variants) currently evaluate `search_tasks()` and `task_matches_pattern()` on unhydrated compact archive entries and exit `1` (`no tasks match`) even when top-20 archived v2 cards and `todo --all --full <ID> -s <body_query>` succeed.
    4. Remove unused regex constant `_COMPACT_LITERAL_DEPENDS_AT_RE` in `src/parser.py`, and add regression tests in `tests/test_parser.py` and `tests/test_render.py` (or `tests/test_render_chain.py`) covering items 1-3.

---

### ✅ [DONE] B23: Keep canonical 🔵 WIP status badge on blocked WIP tasks

> - **Note:** 2026-12-18, cd1afd7: verified shared format_active_status_badge helper and canonical WIP badge retention across Quest-Log and list views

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

### ✅ [DONE] B22: Preserve ANSI tag colors across wrapped Quest-Log continuation lines

> - **Note:** 2026-12-18, 27979f6: verified wrapped Quest-Log ANSI tag span projection and SGR composition

Preserve ANSI SGR styling for Quest-Log suffix tags (`🔒 blocked by: ...`, `🔗 also in: ...`, `🔓 unblocks: N`, `🟢 ready`, `🟢 ready: +M`, `⛓️ chain: N`, `[🧵 Lane K]`, `[⏳ repo #N]`, and RPG perks) when a tag wraps across multiple terminal lines.

- Wrapped tag span projection (`src/style.py`, `src/render_chain.py`: `_ROW_TAG_TOKEN_PATTERNS`, `_style_tag_suffix_line()`, `_style_chain_task_row()`, `cmd_chain()`):
  - Locate the end of `title` by counting non-whitespace characters within the description column (`desc_offsets`) rather than whole-word `rendered.find(word, pos)` lookups so mid-word splits on narrow terminals never drop suffix styling.
  - Resolve non-overlapping tag and `·` separator SGR spans against the logical unwrapped tag suffix without consuming trailing whitespace before `·` (ensuring `·` separators following `🔒 blocked by: ...` and `🔗 also in: ...` also receive `ANSI_SEP_SGR`), and project those spans onto the wrapped description slices (`desc_offsets[i]:`) of each physical line.
  - Open and reset ANSI SGR cleanly within each physical line strictly inside the description slice so continuation indentation, `--tree` vertical bars (`│   `), and wrapped left-column `<project>:<ID>` chunks remain untinted by tag colors while composing cleanly with `-F` (`is_dimmed` / `is_external`), `-s` (`_highlight_search_matches()`), and `_strip_ansi(colored) == plain`.
- Unit tests (`tests/test_style.py`):
  - Verify multi-line wrapped `🔒 blocked by: ...` and `🔗 also in: ...` lists keep their tag SGR across all continuation lines, mid-tag line breaks (such as `🔓` wrapping before `unblocks: N` or perks/lane badges wrapping mid-token) retain color on both lines, `·` separators after `blocked by:` / `also in:` receive `ANSI_SEP_SGR`, left indentation / `--tree` bars / wrapped outlier IDs are not colored by tag SGR, and `-F` dimming plus `-s` search highlighting compose cleanly (`PATCH` SemVer bump on release).

---

### ✅ [DONE] F102: Serialize canonical v2 task cards, add --format migration, and migrate repository backlog

> - **Depends on:** `F101`
> - **Note:** 2026-12-18, 10bd0cd: verified canonical v2 card serialization, --format migration, backlog migration, and synced docs/tests

Switch all mutating task commands to emit canonical three-part v2 Markdown cards separated by `---` dividers, add `todo --format` to migrate legacy v1 task files in place, migrate this repository's `TODO.md` and `TODO_ARCHIVE.md`, and synchronize CLI help, embedded rules, documentation, and tests.

- Canonical v2 serialization & mutations (`src/commands.py`, `src/transitions.py`: `_format_heading()`, canonical card builder, `_sort_todo_file()`, `_insert_task_section()`, `_extract_and_remove_task()`, `_apply_depends_to_body_lines()`, `_preserve_old_body_lines()`, `_rewrite_depends_text()`, `_rewrite_project_tasks_and_deps()`, `cmd_init()`, `cmd_add()`, `cmd_edit()`, `cmd_append()`, `cmd_rename()`, `cmd_transition()`, `cmd_reopen()`):
  - Emit `### <emoji> [<STATUS>] <ID>: <title>`, an optional blank line + `> -` blockquote metadata block (a single consolidated `> - **Depends on:**` line joining branches as `` `A -> B`, `C` `` and/or `> - **Note:** <note>`, omitted completely when neither is set), and an optional blank line + free-form Markdown body, joining consecutive cards in `TODO.md` and `TODO_ARCHIVE.md` with `\n\n---\n\n`.
  - Keep metadata CLI-driven (`--depends`, `-m`, status transitions) while `-b` / `stdin` supplies only the prose/Markdown task body; if leading `Depends on:` or `Note:` metadata lines are pasted into `-b` during `cmd_add` or `cmd_edit`, strip/hoist them into the metadata block (with explicit `--depends` and `-m` flags taking precedence) so metadata is never duplicated inside the task body.
  - Re-serialize all cards in `TODO.md` to canonical v2 whenever `TODO.md` is mutated/sorted so active task files never mix legacy `#` and v2 `###` headings.
  - Preserve existing `Depends on` and `Note` metadata across `cmd_edit` unless explicitly updated or cleared (`--depends ""`, `-m ""`), append body text below the metadata block in `cmd_append`, rewrite headings and canonical `Depends on` clauses in `cmd_rename`, and update/clear `> - **Note:**` completion or reopen notes in `cmd_transition`, `cmd_done`, `cmd_cancel`, and `cmd_reopen`.
- Explicit file migration command (`src/cli.py`, `src/commands.py`, `src/header.py`: `HELP_SYSTEM_COMMANDS`, `cmd_format()`):
  - Add `todo --format` (honoring `-C`, `-p`/`--project`, `-f`/`--file`, and `-c`/`--commit`) to normalize `TODO.md` and `TODO_ARCHIVE.md` (or standalone file pair) in place from legacy v1 (or mixed layout) into canonical v2 cards separated by `---`, validating via `validate_all()`.
- Backlog migration, documentation & tests (`TODO.md`, `TODO_ARCHIVE.md`, `src/header.py`, `agents/todo.md`, `README.md`, `AGENTS.md`, `tests/`):
  - Migrate this repository's `TODO.md` and `TODO_ARCHIVE.md` with `./todo --format` and verify `./todo --check`.
  - Sync `--help` (`src/header.py`), `agents/todo.md` (explicitly stating that `-b` takes only the Markdown task body while `--depends` and `-m` manage the metadata block, plus documenting `--format`), `README.md`, and `AGENTS.md`.
  - Update writer expectations across `tests/test_commands.py`, `tests/test_transitions.py`, `tests/test_cli.py`, `tests/test_workspace.py`, and `tests/helpers.py`, and add unit tests for `todo --format` v1-to-v2 migration, `-b` metadata deduplication, and idempotency (`MINOR` SemVer bump on release).

---

### ✅ [DONE] F101: Parse, validate, and render three-part v2 Markdown task cards

> - **Note:** 2026-12-18, 6ed946b: verified dual-read v2 card parsing, validation, and overview/bundle rendering

Add dual-read parsing, structural validation, and overview/card rendering for three-part v2 task cards (`### <emoji> [<STATUS>] <ID>: <title>`, optional multi-line `> -` blockquote metadata, and free-form Markdown body separated by inter-task `---` horizontal rules) while keeping legacy v1 task files (`# <emoji> [<STATUS>] <ID>: <title> — *<note>*` and `- Depends on:`) readable and valid.

- Parser & regex contract (`src/header.py`, `src/parser.py`: `HEADING_RE`, `ANY_ID_RE`, `DEPENDS_LINE_RE`, `EMPTY_DEPENDS_LINE_RE`, `parse_depends_clause()`, `parse_dependency_clauses()`, `parse_task_dependencies()`, `parse_tasks_in_text()`, `_strip_heading_note()`):
  - Match both canonical `###` and legacy `#` task headings, recording the clean base `title` (without note), extracted `note` (from `> - **Note:** <note>` or legacy inline `— *<note>*`), and prose body lines below the optional metadata block.
  - Parse `> - **Depends on:**` blockquote metadata lines (accepting branches wrapped in inline backticks such as `` `A -> B`, `C` `` as well as plain `A -> B, C`) alongside legacy `- Depends on:` lines, flagging empty `Depends on:` metadata lines as syntax errors.
  - Strip inter-task `---` horizontal rule dividers (and surrounding blank lines) between task cards in `parse_tasks_in_text()` so `task["section"]` stores only the card itself without trailing `---` dividers.
- Markdown normalization & `--check` validation (`src/parser.py`: `_NEW_BLOCK_ITEM_RE`, `_mask_section_inline_code()`, `normalize_task_section_markdown()`, `validate_task_section_markdown()`, `validate_all()`):
  - Recognize `>` blockquote lines as block boundaries in prose normalization and inline-code span checks.
  - Allow free-form prose paragraphs, lists, checklists, tables, fenced code blocks, and `####` or deeper subheadings inside task bodies, while rejecting `#`, `##`, and `###` headings inside a task body in `todo --check` so body headings never collide with card boundaries.
  - Enforce active-task `STALE_COMPLETION_NOTE_RE` checks on `> - **Note:**` metadata notes as well as legacy inline heading notes.
- Card, overview, and bundle rendering (`src/render.py`, `src/bundle.py`: `_format_task_for_summary()`, `cmd_summary()`, `cmd_workspace_summary()`, `cmd_show()`, `_build_matched_task_preamble()`):
  - Inject `<project>:<ID>` prefixes cleanly on both `###` and `#` headings in cross-project views, and ensure bundle `Title:` preamble headers emit the clean base title without notes.
  - In collapsed `todo --overview` output (when `full=False` on compacted statuses), render the heading, metadata block (if present), and the first non-empty prose body line followed by the `*(+N more line(s)...)*` hint instead of using a `Depends on:` line as the body preview, separating cards cleanly with `---`.
- Tests & versioning (`tests/test_parser.py`, `tests/test_render.py`, `tests/test_bundle.py`): add unit tests for v2 three-part cards, backticked and plain `> - **Depends on:**`, `> - **Note:**`, free-form prose with `####` subheadings, rejected `#`..`###` in-body headings, inter-task `---` dividers, collapsed `--overview` prose previews, and v1 backward compatibility while keeping all existing test suites green (`MINOR` SemVer bump on release).

---

### ✅ [DONE] F100: Allow 'todo --reopen' on REVIEW tasks, emit actionable hints on active tasks, and clarify agents/todo.md

> - **Note:** 2026-12-17, verified --reopen on REVIEW tasks, --next shorthand, active-task hints, and synced docs/tests

- Problem: In two-phase `WIP -> REVIEW -> DONE` workflows, agents and users routinely invoke `todo --reopen <ID> --status WIP` to move a `[REVIEW]` task back into active rework, because "reopening from review" is a natural domain verb and the embedded `vitalio/todo-md` rule (`agents/todo.md`) lists `todo --reopen <ID>... [--status <S>] [-m "<note>"]` without stating that `--reopen` only accepts archived (`DONE` / `CANCELED`) tasks (while `todo --status <ID> WIP --reopen` succeeds). `cmd_reopen()` currently passes `require_archived=True` and exits `1` with `todo: task <ID> is already active ([REVIEW] in TODO.md)` without suggesting `todo --status <ID> WIP` or `todo --promote <ID>`.
- Impact: Causes recurring first-step command failures (`exit 1` under `set -euo pipefail`) across engineering sessions whenever a `[REVIEW]` task is resumed for rework or follow-up changes.
- Scope & affected files:
  - `src/transitions.py` (`cmd_reopen()`, `cmd_transition()`, `cmd_transition_batch()`): accept tasks currently in `[REVIEW]` in `TODO.md` alongside archived (`DONE` / `CANCELED`) tasks. When neither `-s`/`--status` nor `--next` is passed, resolve the default target status per task (`WIP` for `[REVIEW]` tasks in `TODO.md`, preserving `NEW` for archived `DONE` / `CANCELED` tasks); accept `--next` in `cmd_reopen()` as shorthand for `--status NEXT` (rejecting conflicting `--next` and `--status <S>` when `<S> != NEXT`); promote to the top of `TODO.md` when the resolved target status is `WIP` or `NEXT`; and clear any prior heading note on `[REVIEW]` reopen unless `-m` is provided.
  - `src/transitions.py` (`cmd_transition()`): for tasks already in any non-`REVIEW` active status in `TODO.md` (`WIP`, `NEXT`, `QUESTION`, `NEW`, `HOLD`), keep rejecting `--reopen` with exit `1`, appending an explicit actionable hint using `prog_name()` (e.g., `; use '<prog> --status <ID> <S>'` when an explicit target status was requested, or `; use '<prog> --status <ID> <STATUS>' or '<prog> --promote <ID>'` otherwise).
  - `agents/todo.md`, `src/header.py` (`HELP_TASK_COMMANDS`), and `README.md`: clarify that `--reopen` moves archived (`DONE` / `CANCELED`) or `[REVIEW]` tasks into active work (default `NEW` from archive, `WIP` from `REVIEW`, or `NEXT` with `--next`), and contrast it with `--status <ID> WIP` / `--promote <ID>`.
  - `tests/test_transitions.py` and `tests/test_cli.py`: cover `--reopen` on `[REVIEW]` (default `WIP`, `-s`/`--status`, `--next`, conflicting `--next` + `--status`, heading note clearing and `-m` replacement, mixed `[REVIEW]` + archived batch), actionable rejection hints on `WIP`/`NEXT`/`QUESTION`/`NEW`/`HOLD`, and synced `--help` / embedded rule assertions.
- Acceptance criteria & verification:
  - `python3 build.py && python3 build.py --check`
  - `python3 -m unittest discover -s tests`
  - `./todo --check`
  - SemVer bump level on release: `MINOR`

---

### ✅ [DONE] B21: Mark generated single-file todo executable as -diff in .gitattributes

> - **Depends on:** `B20`
> - **Note:** 2026-12-16, verified: .gitattributes todo -diff contract and unit test coverage

- Bump: `PATCH`
- Add `.gitattributes` at the repository root marking the generated standalone executable `todo -diff` so `git diff`, `git show`, and `git log -p` omit duplicated multi-thousand-line text patches from the built artifact while preserving `--stat` summaries and explicit `git diff --text` inspection.
- Acceptance criteria:
  - `.gitattributes` marks `todo -diff` so default `git log -p -1 -- todo` omits the generated text patch while `git diff --text` remains available.
  - `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

---

### ✅ [DONE] B20: Split oversized modules along architectural layers, align Python 3.9 annotations, and mirror in-process tests

> - **Depends on:** `B18 -> B19`
> - **Note:** 2026-12-16, Verified layered src/ split, Python 3.9 __future__ annotations, and 14 mirrored in-process test suites

- Bump: `PATCH`
- Split oversized multi-responsibility `src/` modules and `tests/` suites along layered architectural boundaries, enforce Python 3.9 postponed-annotation hygiene, and convert redundant CLI subprocess tests to in-process calls:
  - **Modularize oversized `src/` files (`src/`, `build.py`)**:
    - Split `src/dag.py` into `src/dag.py` (shared DAG ref/cache/cycle helpers, `resolve_dependency_statuses`, `build_dependency_dag`, `_first_actionable_in_dag`, `_task_dag`, `_dag_blocked_suffix`, `_is_task_blocked`, `compute_unblock_counts`, `_is_ready_in_dag`, `find_newly_unblocked_tasks`) and `src/chain_dag.py` (`build_execution_chain_dag`, `_resolve_blocked_dependents_in_dag`, `_collect_blocked_dependent_refs`, `_task_dependency_info`, `format_blocked_dependents_summary`).
    - Split `src/render.py` into `src/style.py` (ANSI SGR palette, search/row/header styling, Unicode display width, dynamic column sizing, and table row wrapping), `src/render.py` (`format_dependency_summary`, `format_ids_summary`, `_format_task_for_summary`, `cmd_summary`, `cmd_workspace_summary`, `cmd_ids`, `format_task_card`, `cmd_show`, `_format_next_id_ref`, `resolve_top_task_id`, `cmd_next_id`), and `src/render_list.py` (`cmd_list`, `cmd_workspace_list`, `cmd_projects`, `cmd_workspace_check`).
    - Split `src/commands.py` into `src/transitions.py` (`cmd_check`, in-place file writes, Git upstream sync & commit helpers, `_sort_todo_file`, `_finalize_mutation`, `cmd_init`, `_reject_invalid_section_markdown`, `_dedup_targets`, `cmd_transition`, `cmd_transition_batch`, `_resolve_done_target_status`, `cmd_done_batch`, `cmd_reopen`) and `src/commands.py` (body/dependency/role/prefix normalizers, `cmd_add`, `cmd_edit`, `_edit_single_task`, `cmd_append`, `_append_single_task`, `cmd_rename` and dependency-rewrite helpers).
    - Split `src/cli.py` into `src/query.py` (`STATUS_FILTER_KEYWORDS`, filter validators, `_parse_quest_log_args`, `_collect_filtered_tasks`, `_show_tasks`, `_resolve_filtered_last_task`, `_quest_log`) and `src/cli.py` (self-update/uninstall commands, CLI token classification, `_dispatch`, `main`).
    - Update `MODULE_ORDER` in `build.py` to `["header.py", "workspace.py", "parser.py", "dag.py", "chain_dag.py", "chains.py", "style.py", "render.py", "render_list.py", "render_chain.py", "transitions.py", "commands.py", "bundle.py", "query.py", "cli.py"]` via AST slicing so every `src/*.py` module stays under ~950 lines.
  - **Python 3.9 postponed annotations (`src/*.py`, `tests/*.py`, `build.py`)**:
    - Ensure `from __future__ import annotations` is present at the top of every `src/*.py` file that uses Python 3.10+ `X | Y` union annotations or forward references (and omitted from any `src/*.py` or `tests/*.py` file that does not).
    - Strip duplicate `from __future__ import annotations` lines from non-`header.py` modules in `build.py:assemble_source()` so the assembled `./todo` executable retains a single valid `__future__` import at the top.
  - **Mirrored `tests/test_<module>.py` layout & in-process CLI execution (`tests/`)**:
    - Split oversized test files (`tests/test_chain.py`, `tests/test_commands.py`, `tests/test_deps.py`, `tests/test_cli.py`, `tests/test_parser.py`) via AST slicing into 14 mirrored test modules matching `build.MODULE_ORDER` (every `src/<module>.py` except `header.py` has a corresponding `tests/test_<module>.py`, verified dynamically in `tests/test_cli.py`, with no test file exceeding ~1,100 lines and domain-behavior method names free of ticket IDs).
    - Replace unnecessary `self._run_subprocess([str(SCRIPT), ...])` calls with in-process `self._run([str(SCRIPT), ...])` in `tests/test_bundle.py` (14-case activation loop and `--help` checks), `tests/test_cli.py` (`--help` and `--update --check`, keeping one process-boundary smoke check and the fresh-interpreter `sys.modules` lazy-import probe), and `tests/test_transitions.py` / `tests/test_commands.py` (`[str(SCRIPT), ...]` invocations inside Git commit and upstream-sync tests), reserving subprocesses for real shell pipes, PTYs, `git`, and `install.sh`, plus in-process `build.main(["--check"])` verification.
- Acceptance criteria:
  - Every `src/<module>.py` (except `header.py`) has a 1:1 mirrored `tests/test_<module>.py` verified against `build.MODULE_ORDER`, and no `src/` or `tests/` module exceeds ~1,100 lines.
  - Every Python file using `X | Y` annotations imports `from __future__ import annotations`, files without `X | Y` or forward references do not, and `build.py:assemble_source()` emits a single top-of-file `__future__` import.
  - Redundant `[str(SCRIPT), ...]` subprocess spawns are replaced with in-process `self._run(...)` calls.
  - `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

---

### ✅ [DONE] B19: Remove dead code, legacy CLI aliases, redundant tree rebuilds, and doc/CI drift

> - **Depends on:** `B18`
> - **Note:** 2026-12-15, 64ec244: verified dead-code/alias removal, git/DAG deduplication, flat-view tree skip, and doc/CI sync

- Bump: `PATCH`
- Remove unused symbols, deduplicate Git and DAG helpers, eliminate redundant tree work in flat Quest-Log views, and resolve CLI/doc/CI drift:
  - **Dead code & unused parameter removal (`src/header.py`, `src/chains.py`, `src/commands.py`, `src/cli.py`)**:
    - Remove unreferenced `HELP_COMMANDS` (`src/header.py`), `flatten_chain_tree_ordered_nodes()` (`src/chains.py`), `_default_todo_header()` and `_default_archive_header()` (`src/commands.py`), unused `default_header` parameter in `_insert_task_section()` (`src/commands.py`), and unused `prog` parameter in `_extract_session_role()` (`src/cli.py`).
  - **Helper deduplication in Git commit and DAG builders (`src/commands.py`, `src/dag.py`)**:
    - Reuse `_git_run()` inside `_git_commit_todo()` (`src/commands.py`) instead of five manual `subprocess.run(["git", "-C", ...])` calls.
    - Deduplicate shared DAG helpers (`_task_map`, `_resolve_ref`, `_format_ref`, and cycle-detection DFS `_find_cycle`) across `resolve_dependency_statuses()`, `build_dependency_dag()`, and `build_execution_chain_dag()` in `src/dag.py`.
  - **Skip milestone-tree construction in flat Quest-Log mode (`src/chains.py`, `src/render_chain.py`)**:
    - Add `build_trees: bool = False` to `plan_execution_chains()` (`src/chains.py`) so `build_chain_milestone_tree()` is skipped when `tree=False` (`"tree": None`).
    - In `cmd_chain()` (`src/render_chain.py`), pass `build_trees=tree`, reuse prebuilt `st_info["tree"]` when `tree=True` and `comp == st_info.get("nodes")` (rebuilding only when `comp` was filtered or truncated), and compute `_max_lead_width()` strictly inside `if tree:`.
  - **CLI flag/env contract & documentation sync (`src/header.py`, `src/cli.py`, `src/commands.py`, `README.md`, `tests/`)**:
    - Remove retired/conflicting undocumented flag aliases: `--canceled` (keep `--cancel`), `--note` and `--reason` (keep `-m`), `-m` as a body flag on `--append` (keep `-b`/`--body`), `-d` (keep `--depends`), `-t`/`--title` on `--add` (`--add` takes positional `<TITLE>`), and `-s` on `--add`/`--edit` (keep `--status` on `--add`/`--edit` and documented `-s`/`--status` on `--reopen`, updating `tests/test_commands.py` `--edit -s` calls to `--status`).
    - Document canonical long options `--body` (alongside `-b` on `--add`, `--edit`, `--append`) and `--title` (alongside `-t` on `--edit`), plus `TODO_MD_NAME` and `TODO_MD_INSTALL_DIR` in `HELP_LIFECYCLE_COMMANDS` / `HELP_ENV` (`src/header.py`, keeping all `--help` lines `<= 100` display columns) and `README.md`.
  - **CI gate & comment hygiene (`.github/workflows/ci.yml`, `src/chains.py`, `tests/`)**:
    - Add `./todo --check` to the `test` job in `.github/workflows/ci.yml` to match `AGENTS.md` verification steps.
    - Clean up stale comments and docstrings referencing retired `--role`, `role_ease`, `files budget`, `Chain finales:`, `-w`, `(-f)`, and `todo-md chain` in `src/chains.py` and `tests/`.
- Acceptance criteria:
  - Unused symbols/parameters and retired CLI flag aliases are removed and rejected cleanly, while canonical `-b`/`--body`, `-t`/`--title` (on `--edit`), `TODO_MD_NAME`, and `TODO_MD_INSTALL_DIR` are documented in `--help` and `README.md`.
  - Default flat `todo` Quest-Log invocations (`tree=False`) never call `build_chain_milestone_tree()` or `_max_lead_width()`, and `todo -t` reuses prebuilt trees when unfiltered.
  - `.github/workflows/ci.yml` runs `./todo --check`, and `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

---

### ✅ [DONE] B18: Verify update script syntax, protect stdout fd on BrokenPipeError, and deduplicate batch targets

> - **Note:** 2026-12-15, verified AST syntax validation in fetch_remote_script() and install.sh, BrokenPipeError fd 1 protection when argv is not None, and _dedup_targets() batch deduplication across mutating commands

- Bump: `PATCH`
- Fix runtime safety defects in self-update/installer validation, in-process `BrokenPipeError` handling, and batch target resolution:
  - **Python syntax validation before binary replacement (`src/header.py`, `src/cli.py`, `install.sh`, `tests/test_cli.py`)**:
    - Import `ast` in `src/header.py` and run `ast.parse(data, filename=target_url)` inside `fetch_remote_script()` (`src/cli.py`) right after the `REPO_MARKER` check, converting `SyntaxError` into a clear `ValueError` so `cmd_check_update()` and `cmd_update()` fail cleanly on truncated or syntactically invalid scripts before touching the target binary.
    - Validate downloaded/copied `TMP_FILE` syntax with `python3 -c 'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())'` in `install.sh` alongside `is_our_binary` before `chmod 0755` and `mv` to `TARGET`.
  - **Protect host OS file descriptor `1` (`stdout`) on in-process `BrokenPipeError` (`src/cli.py`, `tests/test_cli.py`)**:
    - Guard `os.dup2(devnull, sys.stdout.fileno())` in `main(argv: list[str] | None = None)` (`src/cli.py`) so OS descriptor redirection only runs when `argv is None` (standalone CLI entrypoint), never clobbering fd `1` of an in-process caller or `unittest` runner when `main([...])` is invoked programmatically.
    - Update the `BrokenPipeError` check in `tests/test_cli.py:test_multi_id_status_transitions_review_lifecycle_and_single_sync` to verify that `main([])` returns `0` without redirecting the test process's `stdout` fd.
  - **Deduplicate resolved batch targets across mutating commands (`src/cli.py`, `src/commands.py`, `tests/test_cli.py`, `tests/test_commands.py`)**:
    - Add a canonical `_dedup_targets(targets: list[tuple[Path, str]]) -> list[tuple[Path, str]]` helper in `src/commands.py` keying on `(tdir.resolve(), tid.strip().upper())` while preserving first-seen order.
    - Apply `_dedup_targets()` across `cmd_done_batch()`, `cmd_transition_batch()`, `cmd_edit()`, and `cmd_append()` so `todo --done F1 REVIEW` when `F1` is already in `REVIEW` (as well as repeated IDs such as `F1,F1` on `--done`, `--status`, `--promote`, `--cancel`, `--reopen`, `--edit`, or `--append`) processes each unique task once without failing on a second pass.
- Acceptance criteria:
  - `fetch_remote_script()`, `cmd_update()`, and `install.sh` reject payloads with invalid Python syntax without overwriting an existing binary.
  - Raising `BrokenPipeError` inside `_dispatch()` returns `0` from `main([...])` while leaving the host Python process's OS fd `1` intact.
  - `todo --done F1 REVIEW` on a task `F1` in `REVIEW` and repeated task IDs across batch mutating commands execute once per unique `(dir, ID)` target and exit `0`.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, `python3 -m unittest discover -s tests`, and `./todo --check` pass cleanly.

---

### ✅ [DONE] B17: Restore Bundle-Workdir in -B/--bundle preamble while keeping unprefixed Workdir omitted

> - **Depends on:** `F99`
> - **Note:** 2026-12-15, verified in 373c799: Bundle-Workdir restored in -B preamble while keeping unprefixed Workdir omitted

- Bump: `PATCH`
- Restore `Bundle-Workdir: <resolved_task_dir>` in `-B` / `--bundle` stream preambles (`src/bundle.py`) so downstream pipeline consumers resolve the target project directory when `todo <project>:<ID> -B` is invoked from an orchestrator directory, while keeping unprefixed `Workdir:` omitted from `-B` output:
  - **Emit `Bundle-Workdir: <workdir>` in `_write_stream()` (`src/bundle.py`)**:
    - Include `f"Bundle-Workdir: {workdir}"` in the `-B` / `--bundle` preamble immediately after `Bundle-Boundary: {nonce}` whenever `workdir` is non-empty, sanitized via `_sanitize_header_line()`.
    - Keep `Dir: <resolved_task_dir>`, `Cmd: <prog_name>`, `Task:`, `Prefix:`, `Status:`, `Title:`, and optional `Role:` as single-line sanitized Tier 3 context headers, and keep unprefixed `Workdir:` omitted from `-B` / `--bundle` output (while preserving `Workdir: <resolved_task_dir>` in human/plain card views via `format_task_card()`).
  - **Documentation & tests (`AGENTS.md`, `README.md`, `tests/test_bundle.py`)**:
    - Update `AGENTS.md` and `README.md` to document that `-B` / `--bundle` emits `Bundle-Workdir` alongside the Tier 1 transport headers (`Bundle-Protocol`, `Bundle-Name`, `Bundle-Command`, `Bundle-Boundary`) and Tier 3 context headers (`Dir`, `Cmd`, `Task`, `Prefix`, `Status`, `Title`) without unprefixed `Workdir`.
    - Update and add unit tests in `tests/test_bundle.py` verifying that `-B` output includes `Bundle-Workdir: <resolved_task_dir>` and `Dir: <resolved_task_dir>` while omitting unprefixed `Workdir:`.

---

### ✅ [DONE] F99: Stop emitting Bundle-Workdir and Workdir in -B/--bundle preamble and sanitize single-line header values

> - **Note:** 2026-12-15, Verified Tier 1/Tier 3 bundle preamble without Bundle-Workdir or Workdir, single-line header sanitization, docs, and tests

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

---

### ✅ [DONE] F98: Dynamic column widths and outlier-capped ID alignment in Quest-Log and --list

> - **Note:** 2026-12-07, verified dynamic column widths, unified flat Quest-Log alignment, local tree lead widths, zero leading indent on flat/list rows, and in-cell outlier ID wrapping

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

---

### ✅ [DONE] F97: Make agents/todo.md self-sufficient for task CRUD and inline notes without -h

> - **Note:** 2026-12-06, Verified self-sufficient agents/todo.md CRUD and inline note documentation, CLI tests, and PTY test drain fix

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

---

### ✅ [DONE] F96: Treat ',' and ';' as uniform branch separators around linear '->' dependency chains and update agents/todo.md

> - **Depends on:** `F95`
> - **Note:** 2026-11-30, verified reverse dependency Blocks summary and HOLD review bundles, repo-exclusive parallel execution lanes and critical-path step metrics, and uniform comma/semicolon linear dependency branch parsing

- Bump: `MINOR`
- Simplify dependency clause parsing across `src/parser.py`, `src/commands.py`, `src/dag.py`, `src/header.py`, `agents/todo.md`, and `README.md` so `,` and `;` both act as uniform branch separators while `->` binds tighter as a strictly linear sequence (`A -> B -> C`):
  - **Linear `->` chains & uniform `,` / `;` branch separation (`src/parser.py`, `src/commands.py`)**:
    - In `parse_dependency_clauses()`, `parse_task_dependencies()`, `_normalize_depends_clauses()`, and `_rewrite_depends_text()`, split dependency lines and `--depends` arguments on both `,` and `;` (`re.split(r"[,;\r\n]+", ...)`), where each element is either a single task reference (`A`) or a linear sequence (`B -> C -> D` with one task reference per `->` stage).
    - Because `->` binds tighter than `,`, `--depends "A, B, C -> D"` parses unambiguously into three independent branches (`[A]`, `[B]`, and `[C -> D]`) instead of creating a hidden stage barrier `(A, B, C) -> D`.
    - Reject duplicate task references within the same `A -> B -> A` chain in `parse_depends_clause()`.
  - **Orchestrator parent-to-child direction guard (`src/parser.py` / `src/dag.py`)**:
    - In `validate_all()` (`todo --check`), when validating an orchestrator `TODO.md`, reject sequential `->` edges where a non-`D*` local orchestrator coordination task appears on the left of `->` before a child `<project>:<ID>` task (e.g. `F22 -> agents-rules:L24`), ensuring child repositories are never blocked by parent coordination milestones.
  - **Exported agent rule & docs (`agents/todo.md`, `src/header.py`, `README.md`, `AGENTS.md`, `tests/`)**:
    - Update the `Dependencies (--depends and - Depends on:)` bullet in `agents/todo.md` to teach a single canonical list separator `,` (or repeated `--depends`) with linear `A -> B -> C` sequences (`--depends "A, B -> C, D -> E"` means `A`, `B -> C`, and `D -> E`), removing the old `,` vs `;` operator-precedence warning.
    - Add unit tests in `tests/test_deps.py` and `tests/test_commands.py` covering `"A, B, C -> D"` linear branch parsing, orchestrator `F* -> <project>:<ID>` rejection in `todo --check`, and backward compatibility with existing `TODO.md` / `TODO_ARCHIVE.md` files.

---

### ✅ [DONE] F93: Implement repo-exclusive parallel execution lanes and critical-path metrics in Quest-Log

> - **Depends on:** `D6`, `F88 -> B15 -> F90 -> F95`
> - **Note:** 2026-11-30, verified reverse dependency Blocks summary and HOLD review bundles, repo-exclusive parallel execution lanes and critical-path step metrics, and uniform comma/semicolon linear dependency branch parsing

- Bump: `MINOR`
- Implement repo-exclusive parallel execution lanes (`Lane 1..K`, `threads: K`) and chain critical-path step metrics (`steps = max(dag_depth, max_repo_open_count)`) in `src/chains.py`, `src/render_chain.py`, and `src/render.py`:
  - **Repo-exclusive lane model (`src/chains.py`)**:
    - Group active ready tasks (and active `WIP` tasks) by resolved repository path (`proj_dir.resolve()`) in global `plan_execution_chains()` rank order.
    - Assign the top-ranked actionable task per repository (or the repository's active `WIP` task) to parallel execution lane `Lane 1..K` (`wavefront_threads = K`), and assign subsequent ready tasks in the same repository their per-repository queue position (`repo_queue_pos = 2, 3, ...`).
    - For each execution chain `comp_open`, compute `dag_depth` (longest directed open-node path length along `act_prereqs` within `comp_open`), `max_repo_open_count` (maximum open tasks belonging to a single repository in `comp_open`), and `critical_path_steps = max(dag_depth, max_repo_open_count)`.
  - **Progressive Quest-Log rendering (`src/render_chain.py`, `src/render.py`)**:
    - Overall progress header: when `wavefront_threads > 1` (multi-repository workspace/orchestrator views with parallel ready lanes), surface `🧵 <K> lanes` inside the `🟢 <ready> ready (...)` segment.
    - Chain headers: when `critical_path_steps < open_count` (indicating parallel compression within the chain), render `<pct>% · <done>/<total> · ⚡ <steps> steps · Chain <N> -> <root_ref>: <root_title>:` (omitting redundant step counts in single-lane linear chains where `steps == open_count`).
    - Ready view (`todo -r` / `--ready`): annotate each repository's primary lane task with `[🧵 Lane <1..K>]` and same-repository queued ready tasks with `[⏳ repo #<pos>]` when multiple ready tasks or multiple lanes exist.
- Update `agents/todo.md`, `README.md`, and add unit tests in `tests/test_chain.py`.

- Record the implemented repo-exclusive parallel lane (`Lane 1..K`) and critical-path step invariant concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget.

---

### ✅ [DONE] F92: Implement reverse dependency visibility (Blocks: ...) and explicit HOLD review workflow

> - **Depends on:** `D3`, `F88 -> B15 -> F90 -> F95`
> - **Note:** 2026-11-30, verified reverse dependency Blocks summary and HOLD review bundles, repo-exclusive parallel execution lanes and critical-path step metrics, and uniform comma/semicolon linear dependency branch parsing

- Bump: `MINOR`
- Implement reverse dependency visibility (`Blocks: ...`) and explicit `HOLD` review support across `src/dag.py`, `src/render.py`, `src/bundle.py`, `src/header.py`, `agents/todo.md`, and `README.md`:
  - **Reverse dependency summary (`src/dag.py`, `src/render.py`)**:
    - Add `format_blocked_dependents_summary(base_dir, task_id, explicit_dir=...)` backed by the cached `build_execution_chain_dag()` in `discovery_session()`.
    - Collect open downstream dependents (excluding archived/terminal `DONE` and `CANCELED` tasks) both locally and across `.todo_projects` when invoked from an orchestrator (preserving the strict one-way boundary where child repositories never scan parent directories).
    - In task cards (`--show` / `todo <ID>`, `--overview`, and full-card `-B` prompts), render `Blocks (<N> open): <ref> <emoji> [<STATUS>], ...` (or `Blocks (<N> direct, <M> transitive): <ref> <emoji> [<STATUS>], ...` when transitive open dependents exceed direct open dependents) immediately below `Dependencies (...):` (or standalone when the task has no prerequisites of its own).
    - In flat table views (`-l` / `--list`, e.g. `todo HOLD -l`), append a compact `[blocks: <ref1>, <ref2>]` suffix on `HOLD` rows that block open tasks.
  - **Explicit `HOLD` review bundle & workflow (`src/bundle.py`, `agents/todo.md`)**:
    - In `src/bundle.py`, include `HOLD` filter bundles (`todo HOLD -B`, `todo <project> HOLD -B`) among full-card bundle modes (alongside `<ID>...`, `REVIEW`, `--next`, `--last`) so `todo HOLD -B` emits every held task's full Markdown section, waiting note, `Dependencies:`, and `Blocks:` summary in the bundle prompt.
    - Document the explicit `HOLD` review contract and transition rules in `agents/todo.md` and `README.md`: promote satisfied, fully scoped tasks to `🎯 [NEXT]` (`--promote <ID> -m ...`), move satisfied unscoped tasks to `⚪ [NEW]` (`--status <ID> NEW -m ...`), or update waiting notes in place (`--status <ID> HOLD -m ...`).
- Add unit tests in `tests/test_deps.py`, `tests/test_commands.py`, and `tests/test_bundle.py`.
- Record the implemented `Blocks: ...` and `todo HOLD -B` full-card bundle behavior concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget (without adding role workflow instructions to `agents/todo.md`).

---

- ✅ [DONE] F94: Emit Bundle-Workdir, Dir, and Cmd headers in bundle mode, preserve {cmd:<prog>} in embedded rule, and enforce in-place task file writes — *2026-11-30, Emit Bundle-Workdir, Dir, and Cmd headers, preserve {cmd:<prog>}, and enforce in-place task file writes* · depends: `F91`
- ✅ [DONE] B16: Isolate same-directory -f task files from project TODO.md resolution and allow missing -C dir on -f --init/--add — *2026-11-30, Verified same-directory -f project TODO.md isolation, bundle Workdir/task headers, in-place transitions, git auto-commit, unblock notifications, and missing -C dir creation on -f --init/--add* · depends: `F91`
- ✅ [DONE] F95: Make DONE the sole dependency-satisfying status and surface REVIEW tasks in Quest-Log chains and --next-id — *2026-11-29* · depends: `F88 -> B15 -> F90`
- ✅ [DONE] F91: Move contextual focus to -F/--focused and implement standalone task file mode (-f / --file) — *2026-11-29, Moved contextual focus to -F/--focused and implemented -f/--file standalone task file mode* · depends: `D2`, `F88 -> B15 -> F90`
- ✅ [DONE] F90: Remove legacy shims, hidden CLI aliases, and -w/--workspace flag — *2026-11-29, Verified in review* · depends: `F88 -> B15`
- ✅ [DONE] B15: Fix flag-value dispatch collisions, orchestrator REVIEW/bundle scoping, alias search, and stale usage strings — *2026-11-28, Fixed positional dash-title in --add and -t before --edit token classification* · depends: `F88`
- ✅ [DONE] F88: Redesign CLI around positional filters, -f/--focused dimming, bold-yellow -s search, --<cmd> flags, REVIEW status, and multi-task -B bundles — *2026-11-28, Redesigned CLI around positional filters, -f/--focused dimming, bold-yellow -s search, --<cmd> flags, REVIEW status, and multi-task -B bundles (v0.54.0)* · depends: `B14`
- ✅ [DONE] D6: Design repo-exclusive parallel execution lanes and critical-path metrics in Quest-Log — *2026-11-28, Specified repo-exclusive parallel lanes and critical-path step metrics in F93* · depends: `F59 -> F60 -> F61 -> B6 -> F72 -> F83 -> D5 -> F84`, `B8`, `F89 -> B14`
- ✅ [DONE] D3: Design explicit HOLD task review workflow and reverse dependency visibility — *2026-11-28, Specified reverse dependency visibility (Blocks: ...) and HOLD review workflow in F92* · depends: `F89 -> B14`
- ✅ [DONE] D2: Design standalone task file mode (-F / --file) for shortlists and ad-hoc task files — *2026-11-28, Specified -F/--file standalone file-pair resolution and auto-creation in F91* · depends: `F55`, `F75`, `F89 -> B14`
- ✅ [DONE] B14: Fix missing-project refs, TODO_MD_PROJECTS scoping, -C/-p unblocks, and unused F89 helpers — *2026-11-28, Fixed missing-project ref formatting, TODO_MD_PROJECTS scoping, -C/-p unblocks, and unused F89 helpers* · depends: `F89`
- ✅ [DONE] F89: Enforce strict one-way .todo_projects discovery boundary and remove parent directory scanning — *2026-11-27, Enforced strict one-way .todo_projects discovery boundary (v0.53.0)*
- ✅ [DONE] F87: Auto-normalize escaped nested backticks, sentence double spaces, and trailing unclosed fences on task mutations — *2026-11-26*
- ✅ [DONE] F86: Rank next-id via ready chain order across orchestrator/workspace and fix trailing-backslash inline code check — *2026-11-26, ranked next-id via ready chain order across orchestrator/workspace and fixed trailing-backslash inline code check*
- ✅ [DONE] F85: Require explicit -B / --bundle flag for Bundle-Protocol v1 emission and remove FIFO /proc and ps auto-detection — *2026-11-26* · depends: `B13`
- ✅ [DONE] B13: Reject swallowed shell expansions and broken Markdown spans in task headings and bodies — *2026-11-25* · depends: `B12`
- ✅ [DONE] B12: Keep agents/todo.md role-agnostic, join repeated -b/--body flags, and include [--depends SPEC] in add usage — *2026-11-25*
- ✅ [DONE] F82: Restructure README.md to follow CLI progressive disclosure and split Quest-Log, Options, and Environment tables — *2026-11-24, Restructured README.md with progressive disclosure, Quest-Log Views, and split reference tables* · depends: `F83 -> D5 -> F84`
- ✅ [DONE] B11: Skip spawning git subprocess in _sync_upstream when no .git directory exists in ancestor path — *2026-11-24, Skip spawning git subprocesses when no .git entry exists in ancestor path*
- ✅ [DONE] B10: Add -q/--quiet ID-only output to todo add and avoid auto-bundle mode when piped to standard shell filters — *2026-11-23*
- ✅ [DONE] B9: Cache discovery and alias resolution across cmd_check, cmd_chain, and DAG builders and add hard-timeout performance tests — *2026-11-23, Cached discovery and alias resolution across cmd_check, cmd_chain, and DAG builders and added hard-timeout performance tests*
- ✅ [DONE] F80: Support <alias>=<path> project mapping in .todo_projects and .todo_projects.local — *2026-11-23*
- ✅ [DONE] F84: Add overall Quest-Log progress header and format task badges, perks, and tags with icons, '·' separators, and ANSI palette without brackets — *2026-11-23* · depends: `F59 -> F60 -> F61 -> B6 -> F72 -> F83 -> D5`
- ✅ [DONE] D5: Design cohesive Quest-Log ANSI color palette and typography for RPG perks (FINAL, STAGE, COMBO), stats, prefixes, and statuses — *2026-11-23, Designed overall game progress header, bracket-free icon badges/perks/tags with '·' separators, and composable ANSI palette; scheduled implementation in F84* · depends: `F59 -> F60 -> F61 -> B6 -> F72 -> F83`
- ✅ [DONE] F83: Format Chain and Sub-chain headers as '<pct>% | <done>/<total> | Chain <N> -> ...' without brackets — *2026-11-23* · depends: `F59 -> F60 -> F61 -> B6 -> F72`
- ✅ [DONE] F73: Forbid cross-project Depends on references in non-orchestrator repositories in todo check — *2026-11-23, Reject cross-project Depends on references in non-orchestrator repositories in todo check*
- ✅ [DONE] F81: Update stale todo_md CLI and path references in open TODO.md backlog tasks — *2026-11-23, Updated stale todo_md CLI and path references across open TODO.md tasks (F73, D3, D2, D6, P1)*
- ✅ [DONE] L1: Simplify embedded agents/todo.md rule and remove [-c] auto-commit signatures — *2026-11-23*
- ✅ [DONE] F42: Rename project to todo-md and CLI utility to todo — *2026-11-23* · depends: `F72`, `F75`, `F77`, `F78`, `F79`
- ✅ [DONE] B8: Align -C <dir> with git -C, add global -p/--project <project>, and collapse repeated DONE subtrees in chain --all --tree — *2026-11-23*
- ✅ [DONE] F79: Support --next and --status in todo_md edit — *2026-11-23*
- ✅ [DONE] F78: Support -s/-H/-l in todo_md list and ';' branch separator with multi-stage duplicate hint in --depends — *2026-11-23* · depends: `F77`
- ✅ [DONE] F77: Remove legacy - Role: stripping on next and clean - Role: / - Target files: from TODO_ARCHIVE.md — *2026-11-23* · depends: `F72`, `F74`, `F76`
- ✅ [DONE] F76: Remove - Target files: extraction, Files: bundle header, todo_md files subcommand, and --no-files — *2026-11-23, v0.45.0* · depends: `F74`
- ✅ [DONE] F74: Emit canonical kind="prompt" for task and overview fragments in context-bundle-protocol — *2026-11-23* · depends: `F72`
- ✅ [DONE] F75: Add todo_md rename subcommand and extend batch <ID>... support across edit, append, archive, queue, and files — *2026-11-23, implemented todo_md rename and batch <ID>... across edit, append, archive, queue, and files*
- ✅ [DONE] F72: Emit Bundle-Name and declarative Files preamble headers, decouple hardcoded roles from todo_md, and drop Windows support — *2026-11-22* · depends: `B7`, `F71`
- ✅ [DONE] B7: Skip repeated git pull across batched mutations, support multi-ID status transitions, and simplify Target files rule — *2026-11-22*
- ✅ [DONE] B6: Keep ready NEXT tasks at the top of flat chains, dynamically re-rank --tree subtrees, and prefix chain headers with [<pct>% | <done>/<total>] — *2026-11-22*
- ✅ [DONE] F71: Extend discovery_session reuse to resolve_dependency_statuses, cross-project stage edges, and multi-task show/top-id queries — *2026-11-22* · depends: `F64`, `F62`
- ✅ [DONE] F70: Refresh stale module references in backlog items after the module split — *2026-11-22, Updated post-F62 module references in D2, D3, D5, D6, and F42*
- ✅ [DONE] F62: Decompose monolithic src/parser.py and src/commands.py into focused domain modules — *2026-11-22* · depends: `B2`, `B3`, `B4`, `B5`, `F57`, `F63`, `F67`, `F68`, `F69 -> F64`
- ✅ [DONE] F64: Share workspace/orchestrator discovery across per-task DAG builds and include inbound blockers in workspace overview — *2026-11-22* · depends: `F63`
- ✅ [DONE] B4: Preserve existing '- Depends on:' and '- Target files:' lines in 'todo_md edit -b' — *2026-11-22*
- ✅ [DONE] F69: Keep todo_md --help lines within 100 display columns and 100 UTF-8 bytes — *2026-11-22*
- ✅ [DONE] B5: Support POSIX sh/Bash and multi-language symbol slices with whole-file fallback in todo_md files — *2026-11-22*
- ✅ [DONE] F68: Support role=<role> in todo_md, split agents/todo_md.md into pure Markdown rules, and move WIP transition to agent step 1 — *2026-11-22*
- ✅ [DONE] F67: Slim agents/todo_md.md embedded rule, strip '# Description:', and emit compact role=work slice — *2026-11-22*
- ✅ [DONE] F66: Active backlog tasks reference removed src/rules/todo_md.md and src/bundles/todo_md.bundle — *2026-11-22, Replaced stale src/rules/todo_md.md and src/bundles/todo_md.bundle references with agents/todo_md.md in D3, D2, and F42*
- ✅ [DONE] F63: Implement context-bundle-protocol v1 producer, '- Target files:' symbol/line slice preload, and embedded agents/todo_md.md rule — *2026-11-22* · depends: `B2`
- ❌ [CANCELED] F65: Workspace overview omits inbound orchestrator blockers for prefixed project tasks — *Consolidated into F64*
- ✅ [DONE] B2: Include inbound .todo_projects orchestrator dependencies in build_dependency_dag and align --ready (-r) ranking with top chain priority — *2026-11-22, Inbound orchestrator edges merged into build_dependency_dag; --ready ranks by best parent chain*
- ✅ [DONE] B3: Scope Sub-chain milestone stats and subtree_nodes to rendered subtree tasks in build_chain_milestone_tree — *2026-11-21, Scoped Sub-chain stats and subtree_nodes to rendered subtree tasks*
- ✅ [DONE] F57: Support glob path patterns and line-range slices (path:start-end) in todo_md files (extract_task_files and cmd_files) — *2026-11-21, glob patterns and line-range slices in files* · depends: `F56`
- ✅ [DONE] F56: Format and align -h/--help output with structured Usage/Commands/Options sections and <=100-col lines — *2026-11-21, structured --help layout with aligned columns and 100-col wrapping* · depends: `F44`
- ❌ [CANCELED] F6: Move exported rules and bundles from src/ to agents/ — *Superseded by F63 and todo_flow:D6 (todo_md.bundle removed; agents/todo_md.md embedded at build time)* · depends: `F62`
- ✅ [DONE] F44: Sync with git upstream (git pull --ff-only) before mutating backlog commands — *2026-11-21* · depends: `F17`
- ✅ [DONE] F17: Add CLI prefix legend (F, B, D), remove in-body - Role: overrides, and document prefix/status role resolution — *2026-11-21*
- ✅ [DONE] F61: Omit default chain: 1 and ready: +0 from -r/--ready task stats — *2026-11-21*
- ✅ [DONE] F60: Render work chain finales as top-ranked Chain <N> entries and keep done: <D> exclusively on chain headers — *2026-11-21* · depends: `F59`
- ✅ [DONE] F59: Unify task and chain RPG stats ([FINAL | STAGE | COMBO | chain: N, done: D, ready: +M, unblocks: K] and [<pct>% | done: D, open: O]) across Quest-Log views — *2026-11-21*
- ✅ [DONE] F54: Support nested .todo_projects orchestrator hierarchies and external project path aliases (e.g. ~/chrome/canary) — *2026-11-21, nested .todo_projects hierarchies and external path aliases*
- ✅ [DONE] F58: Add -r (--ready) short flag, multi-chain & immediate-ready ranking, and explicit ready stats — *2026-11-21*
- ✅ [DONE] F55: Unify -s/--search, -f/--filter, -H/--highlight focus toggle, and --all across .todo_projects — *2026-11-21, Unify -s/--search, -f/--filter, -H/--highlight focus toggle, and --all across .todo_projects*
- ❌ [CANCELED] F3: Clarify repository scope rule in .bundle to target the owning repository — *Already covered by src/rules/todo_md.md and agents-rules:collab/multi-repo; todo_md.bundle is slated for removal in D6*
- ✅ [DONE] F50: Unify Quest-Log as default todo_md view with flat chains by default, --tree 4-char connectors, --numbered, multi-ID show, --search, and filters — *2026-11-20* · depends: `F53`
- ✅ [DONE] F53: Render nested milestone sub-chains and multi-line wrapped tree rows in todo_md chain — *2026-11-20, Render nested milestone sub-chains and multi-line wrapped tree rows in todo_md chain* · depends: `F52`
- ✅ [DONE] F49: Split monolithic test_todo_md.py into modular tests/test_*.py with tests/helpers.py and full returncode diagnostics — *2026-11-20, Split monolithic test_todo_md.py into modular tests/test_\*.py with tests/helpers.py and full returncode diagnostics*
- ✅ [DONE] F52: Build root-anchored chains with monotonic Quest Momentum ranking, [also in: ...] annotations, and --all dimmed DONE tasks — *2026-11-20* · depends: `F38`
- ✅ [DONE] F38: Unify composable task styling (external project, DONE, and multi-ID target highlight) in todo_md chain and list — *2026-11-20, Unify composable task styling in chain and list* · depends: `F51`
- ❌ [CANCELED] F37: Document Quest-Log chain, side-quest, and priority concepts in AGENTS.md and README.md — *Merged into F50* · depends: `F50`
- ✅ [DONE] F51: Retire todo_md list --tree so todo_md list stays a flat table and todo_md chain is the single tree view — *2026-11-20, Retire list --tree and dead tree helpers*
- ✅ [DONE] F43: Implement status-aware task role fallback, promotion transition, and role validation — *2026-11-20*
- ✅ [DONE] F48: Integrate .todo_projects orchestrator DAG into todo_md chain and dim external-project tasks in project-scoped views — *2026-11-20, Integrate .todo_projects orchestrator DAG into todo_md chain and dim external-project tasks*
- ✅ [DONE] F47: Restrict Chain finales to work tasks and rank chains by role-weighted velocity (work=1, plan=2, design=5) — *2026-11-20, Restrict Chain finales to work tasks and rank chains by role-weighted velocity*
- ✅ [DONE] F46: Number execution chains with RPG progress stats and rank chains and standalone tasks by bugs, role ease, and total value — *2026-11-20, Numbered RPG progress chain headers and deterministic bug/role/value chain ranking*
- ✅ [DONE] B1: Filter todo_md next-id by --role and readiness and pass --role work in todo_md.bundle — *2026-11-20*
- ❌ [CANCELED] D4: Design named execution chains, milestone sub-grouping, and questline clarity in todo_md chain — *Superseded by F46 numbered RPG progress headers and invariant chain value ranking*
- ✅ [DONE] F45: Show chain finales with all dependencies resolved first in todo_md chain — *2026-11-20, Surface chain finales first with [ready | after: ...] in todo_md chain*
- ✅ [DONE] F36: Remove bundle vitalio/run_block from .agents_bundle — *2026-11-19*
- ✅ [DONE] F16: Migrate workflow bundle and docs from role=execute and role=audit to role=work and role=review — *2026-11-19, migrated workflow bundle, rules, and tests to role=work and role=review*
- ❌ [CANCELED] F14: Clarify in todo_md rule that backlog-only commits in plan/design/review run in the same block without a separate diff-review turn — *Avoid blanket same-block commits without diff review; checking diff prevents committing unintended backlog or index changes*
- ✅ [DONE] F41: Show downstream next tasks in todo_md chain --ready output — *2026-11-19, Show downstream unblocked targets in chain --ready output*
- ✅ [DONE] F40: Add --by-role execution queue mode to todo_md chain — *2026-11-19*
- ✅ [DONE] F39: Display role badges in todo_md chain and add --role filter — *2026-11-18*
- ✅ [DONE] F35: Wrap long descriptions into aligned table columns in list, chain, queue, and projects — *2026-11-18, Wrap tabular descriptions into aligned columns across list, chain, queue, and projects*
- ✅ [DONE] F32: Add --tree view to todo_md list with terminal-width title truncation — *2026-11-18, Add --tree dependency hierarchy view to list with terminal-width truncation* · depends: `F31`
- ✅ [DONE] F25: Detect stale completion date notes on active tasks in todo_md check — *2026-11-18, reject stale completion date notes on active tasks in check*
- ✅ [DONE] F34: Rank ready tasks by unblock impact in chain and print newly unblocked tasks on done — *2026-11-18, Rank ready tasks by unblock impact in chain and print newly unblocked tasks on done*
- ✅ [DONE] F33: Add todo_md chain command for local and cross-project execution order — *2026-11-18, Add todo_md chain command for local and cross-project execution order*
- ✅ [DONE] F31: Show full unblock chain and blocked WIP badge in todo_md list — *2026-11-18, Show full unblock chains and blocked WIP badges in list*
- ✅ [DONE] F30: Emit Title header in todo_md show preamble for downstream bundle and TUI display — *2026-11-18*
- ✅ [DONE] F20: Add global -C/--project target option across all todo_md subcommands — *2026-11-18*
- ✅ [DONE] F29: Lazy-import urllib.request in src/cli.py to reduce CLI startup latency — *2026-11-17, lazy-import urllib.request*
- ✅ [DONE] F28: Speed up unit tests by running CLI calls in-process — *2026-11-17, in-process CLI test runner*
- ✅ [DONE] F27: Order list output topologically by dependencies, highlight blocked NEXT tasks, and add --ready filter — *2026-11-17* · depends: `F21`, `F22`
- ✅ [DONE] F22: Remove reverse ordering of QUESTION/NEW/HOLD tasks in todo_md list — *2026-11-17*
- ✅ [DONE] F21: Implement dependency sequencing (->), queue, and next-id resolution — *2026-11-17*
- ✅ [DONE] F26: Display resolved task role and support --role filter in todo_md list — *2026-11-17*
- ✅ [DONE] F15: Limit todo_md files preloading by line and byte budget — *2026-11-17*
- ✅ [DONE] F24: Forbid implicit reopening of archived tasks (--reopen and todo_md reopen) — *2026-11-17, forbid implicit reopening, add --reopen and reopen*
- ✅ [DONE] F23: Emit Task, Role, and Workdir headers in single-task show output — *2026-11-17, emit Task, Role, and Workdir headers*
- ✅ [DONE] D1: Design dependency queue and next actionable task resolution — *2026-11-17, design agreed; spec recorded in AGENTS.md and F21*
- ✅ [DONE] F19: Print Workdir header for explicit project task references — *2026-11-17*
- ✅ [DONE] F18: Connect python-stdlib and python-annotations rules in .agents_bundle — *2026-11-16, Connect python-stdlib and python-annotations rules in .agents_bundle*
- ✅ [DONE] F7: Cross-project workspace discovery, <project>:<ID> addressing, and Depends on support — *2026-11-16*
- ✅ [DONE] F13: Strengthen role=execute prompt and task resolution in todo_md.bundle — *2026-11-16*
- ✅ [DONE] F9: Always expand at least one task in default todo_md overview — *2026-11-16*
- ✅ [DONE] F12: Document role-based backlog commit workflow in rules and bundle — *2026-11-16, Document role-based backlog commit workflow in rules and bundle*
- ✅ [DONE] F11: Capture all subprocess output in unit tests — *2026-11-16*
- ✅ [DONE] F10: Support -b - / --body - to read task body from stdin — *2026-11-16, Support -b - / --body - to read task body from stdin*
- ✅ [DONE] F4: Support last/last-id selectors, list --full/--limit, and task=<ID>|last|DONE in role=audit bundle — *2026-11-15, Support last/last-id selectors, list --full/--limit, and task=<ID>|last|DONE in role=audit bundle*
- ✅ [DONE] F8: Auto-resolve top WIP/NEXT task, extract task target files, and support piping to agents_bundle — *2026-11-15, Add top task ID and target file extraction commands and update workflow bundle*
- ✅ [DONE] F5: Default mutating commands to no-commit (opt-in --commit), auto-group TODO.md by status, and auto-transition task=<ID> to WIP in role=execute — *2026-11-15, Release v0.7.0*
- ✅ [DONE] F1: Task status transition subcommands (`done` / `status`) — *implemented in v0.1.0*
- ✅ [DONE] F2: Add src/rules/todo_md.md and src/bundles/todo_md.bundle and remove --agents CLI flag — *2026-11-14*
