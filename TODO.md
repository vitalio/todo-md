### 🔎 [REVIEW] F101: Parse, validate, and render three-part v2 Markdown task cards

> - **Note:** dual-read v2 cards, validation, and overview rendering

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

### 🔎 [REVIEW] B22: Preserve ANSI tag colors across wrapped Quest-Log continuation lines

> - **Note:** preserve ANSI tag colors across wrapped Quest-Log continuation lines

Preserve ANSI SGR styling for Quest-Log suffix tags (`🔒 blocked by: ...`, `🔗 also in: ...`, `🔓 unblocks: N`, `🟢 ready`, `🟢 ready: +M`, `⛓️ chain: N`, `[🧵 Lane K]`, `[⏳ repo #N]`, and RPG perks) when a tag wraps across multiple terminal lines.

- Wrapped tag span projection (`src/style.py`, `src/render_chain.py`: `_ROW_TAG_TOKEN_PATTERNS`, `_style_tag_suffix_line()`, `_style_chain_task_row()`, `cmd_chain()`):
  - Locate the end of `title` by counting non-whitespace characters within the description column (`desc_offsets`) rather than whole-word `rendered.find(word, pos)` lookups so mid-word splits on narrow terminals never drop suffix styling.
  - Resolve non-overlapping tag and `·` separator SGR spans against the logical unwrapped tag suffix without consuming trailing whitespace before `·` (ensuring `·` separators following `🔒 blocked by: ...` and `🔗 also in: ...` also receive `ANSI_SEP_SGR`), and project those spans onto the wrapped description slices (`desc_offsets[i]:`) of each physical line.
  - Open and reset ANSI SGR cleanly within each physical line strictly inside the description slice so continuation indentation, `--tree` vertical bars (`│   `), and wrapped left-column `<project>:<ID>` chunks remain untinted by tag colors while composing cleanly with `-F` (`is_dimmed` / `is_external`), `-s` (`_highlight_search_matches()`), and `_strip_ansi(colored) == plain`.
- Unit tests (`tests/test_style.py`):
  - Verify multi-line wrapped `🔒 blocked by: ...` and `🔗 also in: ...` lists keep their tag SGR across all continuation lines, mid-tag line breaks (such as `🔓` wrapping before `unblocks: N` or perks/lane badges wrapping mid-token) retain color on both lines, `·` separators after `blocked by:` / `also in:` receive `ANSI_SEP_SGR`, left indentation / `--tree` bars / wrapped outlier IDs are not colored by tag SGR, and `-F` dimming plus `-s` search highlighting compose cleanly (`PATCH` SemVer bump on release).

---

### 🔎 [REVIEW] F102: Serialize canonical v2 task cards, add --format migration, and migrate repository backlog

> - **Depends on:** `F101`
> - **Note:** canonical v2 card serialization, --format migration, backlog migration, and synced docs/tests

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

### ⏸️ [HOLD] P1: JSON output mode (`--json`)

> - **Depends on:** `F62 -> F71 -> F72`, `F78`, `F101 -> F102`
> - **Note:** Defer machine-readable JSON output until an external client or dashboard is needed

- Add a global `--json` output flag (`HELP_GLOBAL_OPTIONS` in `src/header.py`, extracted in `src/cli.py:main()` and `_parse_quest_log_args()`) to export machine-readable JSON (`json.dumps(..., ensure_ascii=False, indent=2) + "\n"`) across read-only inspection and query commands:
  - Add `serialize_task_dict()` in `src/render.py` producing a stable task object schema: `id`, `prefix`, `project` (when in multi-project orchestrator or cross-project view), `workdir`, `status`, `emoji`, `title` (base task title without note), `note` (task metadata note or `None`), `file`, `line`, `ready` (`bool`), `blocked` (`bool`), `depends_on` (`parse_task_dependencies()`), and `section`.
  - Support `--json` in `-l` / `--list` (`cmd_list()` and `cmd_workspace_list()` in `src/render.py`) returning a JSON array of matching task objects honoring positional filters `[PROJECT|ID|STATUS...]`, `--archive`, `--all`, `--prefix`, `-r`/`--ready`, `-s`/`--search`, and `-n`/`--limit`.
  - Support `--json` in `--show` / bare `todo <ID>...`, `--next`, and `--last` (`_show_tasks()`, `cmd_show()` in `src/cli.py`, `src/render.py`) returning a single task JSON object for one `<ID>`, `--next`, or `--last`, or a JSON array of task objects when multiple `<ID>...` are requested.
  - Support `--json` in `--ids` (`cmd_ids()`: `{"highest_ids": ..., "next_free": ...}`), `--projects` (`cmd_projects()`: array of `{"project": ..., "path": ..., "open": ..., "archived": ...}`), and Quest-Log `cmd_chain()` (`src/render_chain.py`, returning structured `chains`, `standalone`, `next_actionable`, or ready task lists).
- Keep `--help` (`src/header.py`), `agents/todo.md`, and `README.md` in sync, and add unit tests in `tests/test_cli.py` and `tests/test_commands.py`.
