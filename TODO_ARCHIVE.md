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

### ✅ [DONE] F94: Emit Bundle-Workdir, Dir, and Cmd headers in bundle mode, preserve {cmd:<prog>} in embedded rule, and enforce in-place task file writes

> - **Depends on:** `F91`
> - **Note:** 2026-11-30, Emit Bundle-Workdir, Dir, and Cmd headers, preserve {cmd:<prog>}, and enforce in-place task file writes

- Bump: `MINOR`
- Update `todo` (`todo-md`) bundle preamble headers, embedded rule template rendering, and file write invariants for external ticket workspaces (`~/tickets/`) and custom binary names per `todo-flow` ADR 0006:
  - **`Bundle-Workdir`, `Dir`, and `Cmd` headers in `-B` / `--bundle` mode & `{cmd:<prog>}` preservation (`src/bundle.py`, `src/header.py`, `src/render.py`)**:
    - In `src/bundle.py` (`_write_stream()`, `_build_matched_task_preamble()`, `emit_context_bundle()`, `emit_task_bundle()`, `emit_multi_task_bundle()`), emit `Bundle-Workdir: <workdir>` (system protocol header used by `context` to locate `.context.bundle` when launched across projects), `Dir: <task_dir>` (producer header namespaced by `context` as `todo_md.dir` and `vitalio.todo_md.dir`), and `Cmd: <prog_name()>` (producer header namespaced by `context` as `todo_md.cmd` and `vitalio.todo_md.cmd`), while keeping `Workdir: <workdir>` in human/plain `format_task_card()` output.
    - In `src/header.py` (`get_embedded_todo_rule()`), replace `{cmd:todo}` with `f"{{cmd:{prog_name()}}}"` rather than flattening to plain `prog_name()` text, so `context` can override `cmd` in the upstream `vitalio/todo-md:todo` rule fragment (for example, `let cmd={todo_md.cmd:todo} -C {todo_md.dir:}` in `agents/adapters/todo-md.bundle`) while still defaulting to `prog_name()` when rendered without `todo-md.bundle`.
  - **Pre-launch paired archive file creation & strict in-place file writes (`src/bundle.py`, `src/commands.py`)**:
    - Before emitting a `-B` / `--bundle` stream in `src/bundle.py`, if the active task file (`TODO.md` or the `-f <path>` active file from `F91`) exists on disk and its paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) does not yet exist, create an empty archive file (`archive_path.touch(exist_ok=True)`) if the parent directory is writable so file-level `bwrap --bind` mounts always find both inodes present before session launch.
    - Centralize task file writes in `src/commands.py` through an explicit in-place write helper (`write_text(..., encoding="utf-8")` opening the existing path with `O_WRONLY | O_CREAT | O_TRUNC`, never using temporary-file `os.replace()` / `Path.rename()` and never unlinking the active or archive file) so file-level bind mounts inside a read-only parent directory (`~/tickets/`) succeed across all mutating commands (`--status`, `--done`, `--promote`, `--edit`, `--append`, `--add`, `--rename`, `--reopen`, `--cancel`).
  - Update `AGENTS.md`, `README.md`, and add unit tests in `tests/test_bundle.py` and `tests/test_commands.py` verifying `Bundle-Workdir` + `Dir` + `Cmd` emission, `{cmd:<prog>}` placeholder preservation in the embedded rule fragment, pre-bundle archive file creation, and inode-preserving in-place writes inside a read-only parent directory.

---

### ✅ [DONE] B16: Isolate same-directory -f task files from project TODO.md resolution and allow missing -C dir on -f --init/--add

> - **Depends on:** `F91`
> - **Note:** 2026-11-30, Verified same-directory -f project TODO.md isolation, bundle Workdir/task headers, in-place transitions, git auto-commit, unblock notifications, and missing -C dir creation on -f --init/--add

- Bump: `PATCH`
- Fix two standalone `-f` / `--file` edge cases identified during `F91` review:
  - **Same-directory standalone file vs. project `TODO.md` resolution (`src/workspace.py`, `src/parser.py`, `src/dag.py`)**:
    - When `-f <stem>.md` targets a non-`TODO.md` file placed inside a directory that is also a configured `.todo_projects` project (e.g. `orch/shortlist.md` alongside `orch/TODO.md`), ensure explicit `<project>:<ID>` references to that project resolve against the project's canonical `(TODO.md, TODO_ARCHIVE.md)` pair rather than colliding with the active `-f <stem>.md` override in `task_file_pair_for_dir()`.
  - **Missing `-C <dir>` creation when combined with `-f <path>` on `--init` / `--add` (`src/cli.py`)**:
    - Allow `resolve_target_dir(..., allow_missing=True)` when `--init` or `--add` is invoked together with both `-C <new_dir>` and `-f <path>` so parent directories are created automatically instead of failing with `directory not found`.
- Add regression tests in `tests/test_cli.py` and `tests/test_commands.py`.

---

### ✅ [DONE] F95: Make DONE the sole dependency-satisfying status and surface REVIEW tasks in Quest-Log chains and --next-id

> - **Depends on:** `F88 -> B15 -> F90`
> - **Note:** 2026-11-29

- Bump: `MINOR`
- Implement obligatory `WIP -> REVIEW -> DONE` DAG satisfaction, Quest-Log chain visibility for `🔎 [REVIEW]`, and actionable `--next-id` / `--next` selection across `src/header.py`, `src/dag.py`, `src/chains.py`, `src/render_chain.py`, `src/render.py`, and `src/cli.py`:
  - **Sole dependency-satisfying status (`src/header.py`, `src/dag.py`, `src/commands.py`)**:
    - Change `SATISFIED_STATUSES` in `src/header.py` from `frozenset({"DONE", "REVIEW"})` to `frozenset({"DONE"})` so transitioning an active task from `🔵 [WIP]` to `🔎 [REVIEW]` via `todo --done <ID>` does NOT satisfy downstream `Depends on: <ID>` edges or report `Unblocked: ...` until the task transitions to `✅ [DONE]`.
    - Keep downstream tasks that depend on a `🔎 [REVIEW]` task blocked (`⏳ NEXT · 🔒 blocked by: <ID>` in Quest-Log rows and `Dependencies (blocked): <ID> 🔎 [REVIEW]` in task cards).
  - **Active status priority & Quest-Log chain visibility (`src/header.py`, `src/dag.py`, `src/chains.py`, `src/render_chain.py`)**:
    - Update `ACTIVE_STATUS_ORDER` in `src/header.py` to `{"WIP": 0, "REVIEW": 1, "NEXT": 2, "QUESTION": 3, "NEW": 4, "HOLD": 5}` so completed work awaiting review/release sits immediately after `WIP` and ahead of `NEXT` in `TODO.md` section ordering and chain priority.
    - Because `REVIEW` is no longer in `SATISFIED_STATUSES`, `build_execution_chain_dag()` and `plan_execution_chains()` naturally keep `🔎 [REVIEW]` tasks in `open_nodes` of active Quest-Log chains; include `"REVIEW"` alongside `"WIP"` and `"NEXT"` in `finale_set` and treat chains containing a `WIP` or `REVIEW` task as active quests (`is_active_quest`).
    - In `_format_row()` (`src/render_chain.py`), render `🔎 REVIEW` rows with full readiness and downstream impact tags (`🟢 ready` when unblocked, `🔒 blocked by: ...` if blocked, plus `🏁 FINAL` / `⚡ STAGE`, `🔥 COMBO`, `⛓️ chain: N`, `🟢 ready: +M`, and `🔓 unblocks: N`).
    - In `cmd_chain()` overall progress header (`src/render_chain.py`), include ready `REVIEW` tasks in `overall_open` / `overall_ready` (`🟢 <ready> ready (..., <N> 🔎 REVIEW)`) while preserving the `· 🔎 <review> review` summary segment when `overall_review > 0`, and avoid double-adding `REVIEW` tasks in `archived_tasks` when `include_done=True` since `REVIEW` tasks are already visited as open nodes in `TODO.md`.
  - **Actionable `--next-id` and `--next` selection (`src/render.py`, `src/cli.py`, `src/header.py`)**:
    - In `resolve_top_task_id()` (`src/render.py`), expand the default `wanted_statuses` from `frozenset({"WIP", "NEXT"})` to `frozenset({"WIP", "REVIEW", "NEXT"})` (and update the empty-match stderr message in `cmd_next_id()` to `"no active WIP, REVIEW, or NEXT task..."`).
    - In `_quest_log()` (`src/cli.py`), allow `REVIEW` in `--next-id` / `--next` status filters (`status_set <= {"DONE", "CANCELED"}` instead of `{"DONE", "CANCELED", "REVIEW"}`) so `todo --next-id`, `todo --next -B`, and `todo REVIEW --next-id` select the top ready `🔎 [REVIEW]` task in chain rank order.
  - **Help, docs, and unit tests (`src/header.py`, `README.md`, `AGENTS.md`, `tests/`)**:
    - Update `--next-id` help text in `src/header.py`, `README.md`, and `AGENTS.md` to reflect `SATISFIED_STATUSES = {"DONE"}`, `WIP -> REVIEW -> NEXT` priority ordering, and `REVIEW` visibility in Quest-Log chains and `--next-id` / `--next`.
    - Update existing `REVIEW` tests and add regression tests in `tests/test_chain.py`, `tests/test_deps.py`, `tests/test_cli.py`, and `tests/test_commands.py` verifying that `WIP -> REVIEW` keeps downstream tasks blocked, keeps the `REVIEW` task at the head of its Quest-Log chain, selects it via `todo --next-id`, and unblocks downstream tasks only on the second `todo --done` (`REVIEW -> DONE`).

---

### ✅ [DONE] F91: Move contextual focus to -F/--focused and implement standalone task file mode (-f / --file)

> - **Depends on:** `D2`, `F88 -> B15 -> F90`
> - **Note:** 2026-11-29, Moved contextual focus to -F/--focused and implemented -f/--file standalone task file mode

- Bump: `MINOR`
- Reassign `-F` (`-F, --focused, --focus`) to contextual focus dimming and implement `-f <path>` / `--file <path>` with automatic active/archive task file creation across `src/workspace.py`, `src/parser.py`, `src/dag.py`, `src/render.py`, `src/render_chain.py`, `src/commands.py`, `src/cli.py`, and `src/header.py`:
  - **Move contextual focus short flag from `-f` to `-F` (`src/cli.py`, `src/header.py`)**:
    - Change the short flag for `--focused` / `--focus` from `-f` to `-F` (`-F, --focused, --focus`) across `_parse_quest_log_args()`, `STATUS_MODIFIER_FLAGS`, error messages, `src/header.py` (`--help`), `agents/todo.md`, `README.md`, `AGENTS.md`, and `tests/test_*.py` so `-f` / `--file` is unified across `todo` and `context`.
  - **Canonical file-pair resolution (`src/workspace.py`)**:
    - Without `-f` / `--file`: resolve `(base_dir / "TODO.md", base_dir / "TODO_ARCHIVE.md")` under `PWD` or `-C <dir>` (`TODO_MD_CWD`).
    - With `-f <path>` / `--file <path>`: require explicit `-f` / `--file` (never guess positional `.md` arguments). If `<path>` is an existing directory (or ends with `/`), resolve `(<path>/TODO.md, <path>/TODO_ARCHIVE.md)`; if `<path>` is a file named `TODO.md` (case-insensitive), pair it with sibling `TODO_ARCHIVE.md`; for any other filename `<stem>.md` (or `<name>`), pair it with sibling `<stem>_ARCHIVE.md` (or `<name>_ARCHIVE.md`) in the same parent directory.
    - When `-f <path>` is combined with `-C <dir>` (or `TODO_MD_PROJECTS`), resolve cross-project `<project>:<ID>` dependency references against the configured `.todo_projects` registry of `-C <dir>` / `TODO_MD_PROJECTS` while reading and mutating the `-f <path>` task file pair (preserving the strict one-way discovery boundary from `F89`).
  - **Automatic file creation & archive-optional reads (`src/commands.py`, `src/parser.py`)**:
    - On first use via `--init` or `--add` (both in default directory mode and `-f <path>` mode), automatically create parent directories if needed and initialize both the active task file and its paired archive file if they do not exist yet.
    - On archiving transitions (`--done` moving a `REVIEW` / `D*` / `L*` task or `--done --archive`, and `--cancel`), automatically create the paired archive file (`TODO_ARCHIVE.md` or `<stem>_ARCHIVE.md`) beside the active file if absent and move the task section there.
    - Allow all read-only views, `--check`, and in-file mutations (`--edit`, `--append`, `--rename`, `--status`, `--promote`, and first-step `--done` transitioning to `🔎 [REVIEW]`) to succeed even when the paired archive file does not exist on disk (treating the archive as empty without creating an empty file on read-only operations).
    - Skip Git `_sync_upstream()` and `_git_commit_todo()` auto-commit hooks when operating on a `-f <path>` file outside a Git work tree or non-standard filename unless explicitly tracked.
- Update `src/header.py` (`-h` / `--help`), `agents/todo.md`, `README.md`, and add unit tests in `tests/test_cli.py`, `tests/test_parser.py`, and `tests/test_commands.py`.
- Record the implemented `-F` / `--focused` and `-f` / `--file` file-pair resolution contract concisely in `AGENTS.md` while keeping `agents/todo.md` within its ~25-30 line CLI-contract budget.

---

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
