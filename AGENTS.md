# `todo-md` (`todo`) — Project-Specific Agent Rules

Universal workflow, language, Git, SemVer, Python CLI, and single-file build
rules are loaded via `.context.bundle`.

## Product Philosophy

- Quest-Log mental model: build `todo` around the clarity and progression feel
  of an RPG quest journal, not a flat checklist. Every view answers what is
  actionable now, what is locked and why, and what completing it unlocks.
- At-a-glance state: ready, in-review, locked, waiting, and completed quests
  stay visually distinct through compact badges, dependency chains, and
  unlock/impact indicators; keep the badge vocabulary consistent across views.
- Progressive disclosure: default views stay compact and scannable; task cards,
  trees, focus, and overviews are opt-in drill-downs.
- Positional filters vs. commands: action and metadata subcommands always
  require `--`; bare positional arguments are only combinable project, ID, and
  status filters shared by one query parser.
- Review gate: `REVIEW` is actionable, sorts right after `WIP`, and does not
  satisfy dependencies; only `DONE` unblocks downstream tasks. Completing an
  active non-design task passes through `REVIEW` before archiving, and reports
  what it unblocked.

## Architectural Invariants

- Single-file build: standard library imports, version and protocol constants,
  the prefix table, and help definitions live in one header section so the
  assembled single file stays valid. Keep the embedded agent rule, `--help`,
  and `README.md` in sync whenever commands, flags, or prefixes change.
- Task file format: serialize tasks as canonical v2 cards; older archive
  entries compact into single-line bullets. Parsing keeps legacy v1 read
  compatibility, and `todo --format` migrates files idempotently. Compaction
  never loses a body: it stays recoverable from Git.
- Layering: parsing and validation, dependency graph and chain ranking, and
  rendering are separate layers. Parsing and validation never print; graph
  logic never depends on ANSI or table rendering; nothing mutates task files
  inside a read-only discovery scope.
- In-place writes: write task files in place, never by unlinking or replacing
  the inode, so single-file bind-mounts in sandboxed sessions stay valid.
  Standalone `-f` mode pairs the task file with its archive file.
- Bundle producer: `-B` / `--bundle` is strictly read-only on task files and
  emits `context-bundle-protocol` headers plus the embedded rule and task
  cards. The embedded rule covers only in-session `todo` queries, mutations,
  and `--depends` syntax: no host pre-launch flags, role workflows, or parser
  internals.

## Role Decoupling

- `todo-md` is decoupled from `agents-rules` role names and file preloading:
  do not reintroduce role tables, role resolution, `--role`, `--by-role`, or
  in-body `- Role:` / `- Target files:` lines; filter natively by prefix and
  status.
- The prefix table is the single source of truth for the legend; keep help,
  `README.md`, and the embedded rule aligned with it.

## Dependency Graph Contract

- Single source of truth: prerequisites and execution order are expressed only
  in the `Depends on` metadata; never add a separate order field.
- Branch separators bind looser than `->` (`A, B, C -> D` is branches `A`, `B`,
  and `C -> D`).
- One-way project boundary: multi-project scope exists only when project
  configuration is present. Child repositories stay fully self-contained: they
  never scan parent or sibling directories, discover enclosing orchestrators,
  or mutate orchestrator files. Cross-project blockers are inspected only from
  the orchestrator.
- `todo --check` rejects syntax errors, missing refs, orchestrator non-design
  parent-to-child `->` edges, and cycles.

## Verification

- `python3 build.py && python3 build.py --check`
- `python3 -m unittest discover -s tests`
- `./todo --check`
