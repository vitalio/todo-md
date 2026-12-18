# `todo-md` (`todo`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Product Philosophy & Quest-Log UX

- Quest-Log mental model: build `todo` (`todo-md`) around the clarity and
  progression feel of an RPG quest journal rather than a flat checklist. Every
  CLI view should immediately answer what is actionable now, what is locked,
  why it is locked, and what completing it unlocks next.
- At-a-glance state & unlock visibility: distinguish ready quests (`🎯 NEXT`,
  `🟢 ready`), in-review quests (`🔎 REVIEW`), locked quests (`⏳ NEXT`,
  `🔒 blocked by: ...`), waiting conditions (`⏸️ HOLD`), and completed quests
  (`✅ DONE`) using compact bracket-free visual badges, dependency chains
  (`->`, `├─`, `└─`), RPG perks (`🏁 FINAL`, `⚡ STAGE`, `🔥 COMBO`), repo
  parallel lanes (`🧵 <K> lanes`, `[🧵 Lane 1..K]`, `[⏳ repo #<pos>]`,
  `⚡ <steps> steps` where `steps = max(dag_depth, max_repo_open_count)`),
  downstream impact indicators (`🔓 unblocks: N`, `⛓️ chain: N`,
  `🟢 ready: +M`), and reverse dependency visibility (`Blocks: ...` in cards
  and `[blocks: ...]` on `HOLD` rows in `--list`).
- Progressive disclosure: keep default views compact and scannable (flat
  topological Quest-Log chains in execution order by default) while letting
  users drill into full quest cards (`todo <ID>...`), milestone trees
  (`-t` / `--tree`), contextual focus (`-F` / `--focused` dimming non-matching
  items in gray), or the Markdown overview (`--overview`, bare `--full`) on
  demand.
- Positional filter model & `--<cmd>` command boundary: all action and metadata
  subcommands require `--`. Positional arguments without `--` act strictly as
  combinable `<project>`, `<ID>` / `<project>:<ID>`, and `<STATUS>` filters
  sharing a single view/query parser in `src/query.py`.
- Review gate & unlock feedback loop: `🔎 [REVIEW]` sits immediately after
  `WIP` and ahead of `NEXT` in `ACTIVE_STATUS_ORDER`
  (`WIP -> REVIEW -> NEXT -> QUESTION -> NEW -> HOLD`), remains actionable at
  the head of Quest-Log chains and `--next-id` / `--next`, and is transitioned
  to by `todo --done` on active non-`D*`/`L*` tasks before archiving to
  `✅ [DONE]` (the sole dependency-satisfying status in `SATISFIED_STATUSES`),
  reporting newly unlocked downstream quests (`Unblocked: ...`).

## Architectural & Cross-File Invariants

- Single-header stdlib imports & doc sync: declare all standard library
  imports, version/protocol constants, `PREFIX_INFO`, and table-driven help
  definitions in `src/header.py` for `build.py` single-file assembly. Keep
  `agents/todo.md`, `-h`/`--help` (`src/header.py`), and `README.md` in sync
  whenever commands, flags, or prefix definitions change.
- Canonical v2 cards, two-zone rolling archive & dual-read parser: serialize
  active `TODO.md` tasks (and top `ARCHIVE_FULL_CARD_LIMIT = 20` archive tasks)
  as `### <emoji> [<STATUS>] <ID>: <title>`, an optional `> -` metadata block
  (`> - **Depends on:**` with backticked branches and/or `> - **Note:**`), and
  a free-form Markdown body (`####`+ subheadings allowed; `#`..`###` rejected)
  separated by `---` dividers. Serialize `TODO_ARCHIVE.md` tasks at indices
  `>= 20` as a contiguous single-line bullet list
  (`- <emoji> [<STATUS>] <ID>: <title>[ — *<note>*][ · depends: <clauses>]`,
  escaping bare `*` outside inline code in notes) below a single `---` divider,
  with transparent Git body recovery on `todo <ID>` and `todo --reopen`
  (`todo --format` migrates legacy/mixed files idempotently while
  `src/parser.py` retains legacy v1 read compatibility).
- Pure parsing vs. DAG vs. rendering separation: keep `TODO.md` /
  `TODO_ARCHIVE.md` parsing and structural validation (`todo --check` in
  `src/parser.py`) free of terminal output; keep dependency graph construction
  and execution chain ranking (`src/dag.py`, `src/chain_dag.py`,
  `src/chains.py`) decoupled from ANSI/table rendering (`src/style.py`,
  `src/render.py`, `src/render_list.py`, `src/render_chain.py`). Never mutate
  task files inside an active read-only `discovery_session()` cache scope.
- In-place task file writes & standalone `-f` file pairs: write `TODO.md` and
  `TODO_ARCHIVE.md` in place (`O_WRONLY | O_CREAT | O_TRUNC`) without
  unlinking or replacing the file inode so individual file bind-mounts in
  sandboxed sessions remain valid. In `-f` / `--file` mode, pair `TODO.md` with
  `TODO_ARCHIVE.md` (or `<stem>.md` with `<stem>_ARCHIVE.md`) with
  archive-optional reads and auto-creation on `--init`, `--add`, or archiving.
- Self-contained bundle producer & embedded rule boundary: `-B` / `--bundle`
  (`src/bundle.py`) is strictly read-only on `TODO.md` (ensuring only that the
  paired archive file exists when writable) and emits Tier 1 transport headers
  (`Bundle-Protocol`, `Bundle-Name`, `Bundle-Command`, `Bundle-Boundary`,
  `Bundle-Workdir`) and single-line Tier 3 context headers (`Dir`, `Cmd`,
  `Task`, `Prefix`, `Status`, `Title`, and optional `Role`) without unprefixed
  `Workdir`, along with the embedded `vitalio/todo-md:todo` rule
  (`agents/todo.md`, preserving `{{cmd:<prog>}}` for `context` override),
  emitting full cards with `Dependencies:` and `Blocks:` for `<ID>...`,
  `REVIEW`, `HOLD` (`todo HOLD -B`), `--next`, and `--last`.
  Keep `agents/todo.md` strictly scoped to in-session `{{cmd:todo}}` queries,
  mutations, and `--depends` syntax without host pre-launch `-B`/`--bundle`
  flags, role workflows, or parser internals.

## Task Prefixes & Role Decoupling

- `todo-md` is decoupled from `agents-rules` role names and file preloading: do
  not reintroduce hardcoded role tables, `resolve_task_role()`, `--role`,
  `--by-role`, or in-body `- Role:` / `- Target files:` lines; filter views
  natively with `--prefix` and `--status`.
- Prefix metadata (`PREFIX_INFO`, `DEFAULT_TASK_PREFIX`) lives in
  `src/header.py`; `todo --ids` renders the legend from it via
  `prefix_legend_lines()`, so keep `--help`, `README.md`, and `agents/todo.md`
  aligned with that table.

## Dependency Graph & Sequencing Contract

- Single source of truth: express both prerequisites and execution order in
  `> - **Depends on:**` metadata (via `--depends`; legacy `- Depends on:` stays
  readable); do not duplicate order in a separate `- Order:` field.
- Syntax: `,` and `;` (or multiple `--depends` / `Depends on:` lines) act as
  uniform branch separators while `->` binds tighter as a linear sequence
  (`A, B, C -> D` parses into branches `A`, `B`, and `C -> D`).
- Unified DAG & strict one-way boundary: dependency resolution merges explicit
  `->` stage edges on the target task with transitive `- Depends on:` edges
  inside referenced tasks. Multi-project scope exists strictly when
  `.todo_projects`, `.todo_projects.local`, or `TODO_MD_PROJECTS` is
  configured: child repositories remain 100% self-contained (never scanning
  parent or sibling directories, discovering enclosing orchestrators, or
  mutating external orchestrator files), while cross-project blockers and stage
  edges are inspected from the orchestrator repository (`-p <project>`,
  positional `<project>`, and `<project>:<ID>` require `.todo_projects`).
- Validation & execution: `todo --check` detects syntax errors, missing refs,
  orchestrator non-`D*` parent-to-child `->` edges, and transitive cycles; only
  `DONE` (`SATISFIED_STATUSES = {"DONE"}`) unblocks
  downstream tasks while `REVIEW`, `CANCELED`, or `MISSING` blocks;
  `todo <ID> -F` shows the focused chain context and `todo --next-id` (or
  `todo --next-id <ID>`) prints the #1 ready `WIP`/`REVIEW`/`NEXT` task ref in
  chain order for pipe composition.

## Verification

- `python3 build.py && python3 build.py --check`
- `python3 -m unittest discover -s tests`
- `./todo --check`
