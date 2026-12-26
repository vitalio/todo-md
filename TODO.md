### 🎯 [NEXT] D7: Design dynamic client-side web viewer on GitHub Pages for GitHub and GitLab repositories

> - **Depends on:** `F89`, `F92`, `F93`, `F96`, `F101 -> F102 -> F103 -> F104 -> F106`

- Design a zero-backend static web application hosted on GitHub Pages (`https://vitalio.github.io/todo-md/`) that dynamically fetches, parses, and renders `TODO.md` and `TODO_ARCHIVE.md` (plus `.todo_projects` multi-project graphs) on the fly by URL for any public or private GitHub or GitLab repository without pre-rendering in target repositories:
  1. **URL routing & input sources (backend-free static SPA)**:
     - Define canonical hash/query routing (`#gh/<owner>/<repo>[@<ref>]`, `#gl/<host>/<namespace>/<project>[@<ref>]`, pasted repository or blob URLs, custom `-f` standalone task file pair paths `<stem>.md` / `<stem>_ARCHIVE.md`, and deep-link state for selected task ID, active view, search query, and filters) that resolves cleanly on static GitHub Pages without server-side rewrites.
     - Evaluate local/offline viewing hooks over the same SPA shell (browser drag-and-drop / File System Access for local `TODO*.md` pairs, and optional CLI snapshot export such as `todo --html` over `P1`).
  2. **Client-side GitHub & GitLab CORS transport, private auth & multi-project resolution**:
     - Specify direct browser `fetch()` flows for public and private repositories across GitHub (`raw.githubusercontent.com` for unauthenticated public reads; `api.github.com/repos/<owner>/<repo>/contents/<path>` with `Authorization: Bearer <token>` CORS preflight for private repositories and higher rate limits) and GitLab (`gitlab.com` and custom self-hosted `<host>` via `/api/v4/projects/<id>/repository/files/<path>/raw?ref=<ref>` with `PRIVATE-TOKEN` / `Bearer` headers).
     - Keep authentication strictly client-side: store per-host fine-grained read-only tokens exclusively in browser `localStorage` (with clear UI token management and zero third-party proxy servers), and use conditional `ETag` / `If-None-Match` caching (`sessionStorage` / `IndexedDB`) to stay within API rate limits.
     - Define parallel multi-repository discovery when `.todo_projects` exists in the target repository (aligning with `read_configured_todo_project_entries()` in `src/workspace.py`: mapping sibling `<project_id>` entries to `<host>/<owner>/<project_id>` by default, supporting URL/UI overrides for `<project_id>=<path>` aliases or cross-owner forks, and enforcing cycle-safe traversal).
     - Specify lazy on-demand historical card body recovery via GitHub/GitLab Commits and File APIs when a user opens a compacted single-line `TODO_ARCHIVE.md` entry (`index >= 20`), while building the initial archive list and dependency graph immediately from single-line `depends:` metadata.
  3. **In-browser parsing & Quest-Log DAG engine parity**:
     - Evaluate and select the client execution model comparing (a) a compact zero-dependency browser JS engine (~20-30 KB, instant cold load) locked to Python `todo` via automated CI golden-fixture parity tests against `P1` (`--json`), versus (b) running `todo-md` pure-stdlib Python modules (`src/parser.py`, `src/dag.py`, `src/chain_dag.py`, `src/chains.py`) directly in WebAssembly (Pyodide) with Service Worker caching.
     - Guarantee exact behavioral parity with `parse_tasks_in_text()`, `parse_task_dependencies()`, and `scan_unparsed_text_errors()` (`src/parser.py`), `resolve_dependency_statuses()`, `build_dependency_dag()`, and `compute_unblock_counts()` (`src/dag.py`), `build_execution_chain_dag()` and `format_blocked_dependents_summary()` (`src/chain_dag.py`), and `plan_execution_chains()` / `build_chain_milestone_tree()` (`src/chains.py`), including `SATISFIED_STATUSES = {"DONE"}`, `REVIEW` gating, RPG perks (`FINAL`, `STAGE`, `COMBO`), repo-exclusive parallel lanes, and critical-path step metrics.
  4. **Interactive dependency graph & Quest-Log UI**:
     - Specify switchable views: interactive DAG dependency graph (pan/zoom, topological layered layout, status/perk badges, cross-project boundaries, and hover/click focus highlighting upstream blockers and downstream `Blocks:` chains matching `-F` / `--focused`), Quest-Log execution chains (flat and nested milestone sub-chains), flat sortable status table (`--list`), and rolling archive explorer.
     - Specify live client-side filtering (project, status `WIP|REVIEW|NEXT|QUESTION|NEW|HOLD|DONE|CANCELED`, single-letter prefix `A-Z`, `ready`, `include-hold`, `--all`) and instant regex/substring search across IDs, titles, notes, and loaded card bodies.
     - Specify the task detail drawer rendering sanitized task Markdown, clickable `Depends on` and `Blocks` navigation chips, syntax/validation diagnostics from `scan_unparsed_text_errors()`, and direct deep links to exact source lines (`TODO.md#L<line>`, `TODO_ARCHIVE.md#L<line>`) on GitHub or GitLab.
  5. **Repository layout, GitHub Pages deployment & acceptance criteria**:
     - Keep web viewer assets (for example under `web/`) completely isolated from `build.py` so the single-file `todo` CLI executable remains zero-dependency stdlib Python without size bloat, and design the GitHub Actions Pages deployment workflow alongside `.github/workflows/ci.yml`.
     - Acceptance criteria: record the agreed architecture, engine choice, URL/auth security model, and UI/JSON contracts in `docs/adr/0001-dynamic-web-viewer.md`, update or promote `P1` (`--json`) if selected as the parity/export contract, decompose actionable implementation tasks in `TODO.md` with wired dependencies, and pass `./todo --check`.

---

### ⚪ [NEW] L2: Review AGENTS.md: remove implementation details

AGENTS.md has grown implementation details (source file and module names, function and class names, per-module responsibilities, step-by-step behavior). They go stale on refactors and duplicate code, README and help text.

Required:
- Keep only product and architectural philosophy, cross-file invariants, negative constraints, component boundaries, and verification commands.
- Remove names of source files, modules, functions, classes and private helpers, per-module responsibilities and algorithm walk-throughs. Where the rationale is still needed, move it into a docs/adr record (context, decision, rejected alternatives, consequences) or into code docstrings; do not lose invariants.
- A statement stays only if it remains true after any internal refactor that keeps behavior.

Acceptance criteria:
- AGENTS.md has no source file, module, function or class names outside the verification commands.
- Every moved detail exists in an ADR or docstring; README and help text unchanged unless they referenced the removed text.
- The repository verification commands and todo --check pass.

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
