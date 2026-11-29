# `todo-md` (`todo`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Product Philosophy & Quest-Log UX

- Quest-log mental model: build `todo` (`todo-md`) around the clarity and progression
  feel of an RPG quest journal rather than a flat checklist. Every CLI view
  should immediately answer what is actionable now, what is locked, why it is
  locked, and what completing it unlocks next.
- At-a-glance state & unlock visibility: distinguish ready quests (`🎯 NEXT`,
  `🟢 ready`), locked quests (`⏳ NEXT`, `🔒 blocked by: ...`), waiting conditions
  (`⏸️ HOLD`), and completed quests (`✅ DONE`) using compact bracket-free visual
  badges, dependency chains (`->`, `├─`, `└─`), RPG perks (`🏁 FINAL`, `⚡ STAGE`,
  `🔥 COMBO`), and downstream impact indicators (`🔓 unblocks: N`, `⛓️ chain: N`,
  `🟢 ready: +M`).
- Progressive disclosure: keep default views compact and scannable while
  letting users drill into full quest details, dependency trees (`-t` / `--tree`),
  and focused execution paths (`-F` / `--focused`, `--full`) on demand.
- Default view is the Quest-Log: `todo` (and `todo <project>`)
  renders `cmd_chain()` starting with a single-line overall game progress header
  (`<pct>% · ✅ <done>/<total> · <open> open: 🟢 <ready> ready (...) · ⏳ <blocked> blocked · ⏸️ <held> held · 🔎 <review> review`)
  followed by `<pct>% · <done>/<total> · Chain <N> -> <root_ref>: <root_title>:` flat
  topological chains in execution order without row numbers; `--tree` / `-t` adds nested
  `<pct>% · <done>/<total> · Sub-chain -> <m_ref>: <m_title>:` milestone trees with 4-char
  connectors (`├── `, `└── `, `└─► `, `│   `) and `--numbered[=left|right]` adds
  period-free row numbers padded to the widest number. The Markdown overview lives
  in `todo --overview` (and bare `todo --full`).
- Positional filters, contextual focus (`-F` / `--focused`), standalone file mode
  (`-f` / `--file`), and `--<cmd>` flags:
  all action and metadata subcommands require `--`. Positional arguments without `--`
  act as combinable `<project>`, `<ID>` / `<project>:<ID>`, and `<STATUS>` filters;
  bare `todo <ID>...` renders full task cards (`--show`). Without `-F`, views render
  only matching tasks/chains; with `-F` / `--focused`, views render the full scope
  with non-matching projects/tasks dimmed in gray (`\033[2;3m` / `\033[2m`, plus
  `Next actionable: <ref>` for a single task ID). `-f <path>` / `--file <path>` targets
  a standalone task file pair (`(<dir>/TODO.md, <dir>/TODO_ARCHIVE.md)` for directories
  or `TODO.md`, or `(<stem>.md, <stem>_ARCHIVE.md)` for custom filenames) with auto-creation
  on `--init`/`--add`/archiving and archive-optional reads. `-s` / `--search <QUERY>` searches
  within the active filter and highlights matched substrings in bold yellow (`\033[1;93m`).
  `🔎 [REVIEW]` sits immediately after `WIP` and ahead of `NEXT` in `ACTIVE_STATUS_ORDER`
  (`WIP -> REVIEW -> NEXT -> QUESTION -> NEW -> HOLD`) in `TODO.md`, remains visible as an
  open actionable task in Quest-Log chains and `--next-id` / `--next`, and is transitioned
  to by `todo --done` on active non-`D*`/`L*` tasks before archiving to `✅ [DONE]` (the
  sole dependency-satisfying status in `SATISFIED_STATUSES`).
- Keep `_parse_quest_log_args()` and `_quest_log()` in `src/cli.py` as the single
  parser for views and queries; do not re-implement flag parsing per entry point.
- Unlock feedback loop: closing a quest (`todo --done <ID>`) reports newly
  unlocked downstream quests (`Unblocked: ...`).

## Architecture & Module Boundaries

- `src/header.py` — help tables rendered by `usage_text()` (`-h`/`--help`),
  standard library imports, version placeholder (`__VERSION__`, injected from
  `VERSION` by `build.py`), and task heading regexes.
- `src/workspace.py` — strict one-way `.todo_projects` / `.todo_projects.local`
  (and `TODO_MD_PROJECTS`, including `<project_id>=<path>` alias mappings)
  registry resolution without parent or sibling directory scanning, and the
  per-render `discovery_session()` cache (`@_discovery_scoped` wrappers; never
  mutate task files inside an active session).
- `src/parser.py` — pure `TODO.md` / `TODO_ARCHIVE.md` parsing: task sections,
  dependency clause syntax, prefix matching, ID tracking, search, and the
  structural validator `validate_all()` (`todo --check`); no terminal output.
- `src/dag.py` — unified dependency DAG (`build_dependency_dag()`,
  `build_execution_chain_dag()`), blocked-state info, and unblock detection.
- `src/chains.py` — execution chain planning and ranking
  (`plan_execution_chains()`, `build_chain_milestone_tree()`,
  `_order_active_tasks()`).
- `src/render.py` & `src/render_chain.py` — terminal width, ANSI styling, table
  wrapping, read-only view and query renderers (`src/render.py`), and the
  Quest-Log `cmd_chain()` renderer (`src/render_chain.py`).
- `src/commands.py` — backlog sorting, inode-preserving in-place task file
  writes (`_write_task_file()` opening with `O_WRONLY | O_CREAT | O_TRUNC`),
  Git auto-commit helpers, and mutating/validation subcommands (`--init`,
  `--add`, `--edit`, `--append`, `--rename`, `--status`, `--promote`,
  `--reopen`, `--done`, `--cancel`, `--check`). Keep `agents/todo.md`,
  `-h`/`--help`, and `README.md` in sync whenever commands or flags change.
- `agents/todo.md` — pure Markdown agent rule (~25-30 lines) embedded into the
  compiled `todo` by `build.py` (`EMBEDDED_RULE_TODO`, `get_embedded_todo_rule()`
  preserving `{cmd:<prog_name()>}` for `context` override) and emitted as
  `vitalio/todo-md:todo` in bundle mode; strictly scoped to
  in-session `{cmd:todo}` CLI queries, target selection, mutation quoting, and
  `--depends` syntax without host pre-launch `-B`/`--bundle` flags, role
  workflow rules, or parser/format internals.
- `src/bundle.py` — `context-bundle-protocol` v1 producer (`BundleOptions`,
  `emit_task_bundle()`, `emit_multi_task_bundle()`, `emit_context_bundle()`)
  emitting `Bundle-Workdir`, `Dir`, `Cmd`, and `Workdir` headers and ensuring the
  paired archive file exists before emitting `-B` / `--bundle` streams; never
  mutates `TODO.md`.
- `src/cli.py` — option-argument safe CLI dispatch, view/query routing, and
  self-update (`--update`, `--uninstall`).
- `tests/helpers.py` & `tests/test_*.py` — shared in-process/subprocess test
  harness (`TodoMdTestCase`) and modular unit test suites.

## Task Prefixes & Role Decoupling

- `todo-md` is decoupled from `agents-rules` role names and file preloading: do
  not reintroduce hardcoded role tables, `resolve_task_role()`, `--role`,
  `--by-role`, or in-body `- Role:` / `- Target files:` lines; filter views
  natively with `--prefix` and `--status`.
- Prefix metadata (`PREFIX_INFO`, `DEFAULT_TASK_PREFIX`) lives in
  `src/header.py`; `todo --ids` renders the legend from it via
  `prefix_legend_lines()`, so keep `--help`, `README.md`, and
  `agents/todo.md` aligned with that table.

## Dependency Graph & Sequencing Contract

- Single source of truth: express both prerequisites and execution order in
  `- Depends on:` lines (and `--depends`); do not duplicate order in a
  separate `- Order:` field.
- Syntax: `,` separates parallel items within a stage, `->` separates sequential
  stages (`,` binds tighter than `->`, e.g. `A, B -> C`), and `;` (or multiple
  `--depends` / `- Depends on:` lines) separates independent branches combined
  with AND.
- Unified DAG & strict one-way boundary: dependency resolution merges explicit
  `->` stage edges on the target task with transitive `- Depends on:` edges
  inside referenced tasks. Multi-project scope exists strictly when
  `.todo_projects`, `.todo_projects.local`, or `TODO_MD_PROJECTS` is configured:
  child repositories remain 100% self-contained (never scanning parent or
  sibling directories, discovering enclosing orchestrators, or mutating external
  orchestrator files), while cross-project blockers and stage edges are
  inspected from the orchestrator repository (`-p <project>`, positional `<project>`,
  and `<project>:<ID>` require `.todo_projects`). `--ready` ranks tasks by their
  best parent chain index before local chain counts.
- Validation & execution: `todo --check` detects syntax errors, missing refs,
  and transitive cycles; only `DONE` (`SATISFIED_STATUSES = {"DONE"}`) unblocks
  downstream tasks while `REVIEW`, `CANCELED`, or `MISSING` blocks; `todo <ID> -F`
  shows the focused chain context and `todo --next-id` (or `todo --next-id <ID>`)
  prints the #1 ready `WIP`/`REVIEW`/`NEXT` task ref in chain order for pipe
  composition.
