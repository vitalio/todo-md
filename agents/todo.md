# Description: Structured Markdown task management (TODO.md and TODO_ARCHIVE.md) via todo
- Task management (`{cmd:todo}`: `TODO.md`, `TODO_ARCHIVE.md`): Always inspect and
  modify `TODO.md` and `TODO_ARCHIVE.md` via `{cmd:todo}` (never via `cat` or
  manual file edits). Repository scope only: record each task in the `TODO.md`
  of the repository it belongs to (run `{cmd:todo} -h` for full CLI option lists).
  - Status lifecycle & task ID prefixes: `TODO.md` orders active tasks as
    `🔵 [WIP]` -> `🎯 [NEXT]` -> `❓ [QUESTION]` -> `⚪ [NEW]` -> `⏸️ [HOLD]` ->
    `🔎 [REVIEW]`, and `TODO_ARCHIVE.md` keeps `✅ [DONE]` and `❌ [CANCELED]`
    newest-first with `— *YYYY-MM-DD[, <note>]*` archive dates.
    Status readiness contract: `NEW` for unscoped tasks needing planning,
    `NEXT` for scoped tasks ready for execution, `WIP` for active work,
    `QUESTION` for tasks blocked on clarification, `HOLD` for deferred items,
    and `REVIEW` for implemented tasks awaiting review (treated as satisfied
    prerequisites in DAG dependency resolution, unblocking downstream tasks
    immediately while excluded from active Quest-Log chains).
    Task ID prefixes (`A-Z`): `F` is a feature (default on `--add`), `B` is a
    bugfix (ranked ahead in Quest-Log), `D` is a design task, `L` is a
    legislative rule task (`agents/`, `AGENTS.md`), and other `A-Z` prefixes
    are custom domains. `{cmd:todo} --check` rejects `- Role:` and `- Target files:` lines
    across `TODO*.md`, and
    `{cmd:todo} [FILTER...] [-B|--bundle] [role=<role>]` is read-only
    (`-B` / `--bundle` emits a `context-bundle-protocol` v1 stream across any
    task ID, `REVIEW`, `--next`, `--last`, or view filter); start a task with
    `{cmd:todo} --status <ID> WIP` or `{cmd:todo} --promote <ID>`.
  - Inspect & target selection: pass `-C <dir>` (filesystem directory relative
    to current `PWD`, matching `git -C <dir>`) or `-p <project>` / `--project
    <name>` (`.todo_projects` project name or alias) before commands
    (keeping `-p <P>` inside `{cmd:todo} --add` for ID prefix, or `<project>:<ID>`
    on task refs; `-w`, `-p <project>`, positional `<project>`, and
    `<project>:<ID>` require `.todo_projects`). `{cmd:todo} --projects` resolves
    configured `.todo_projects` and `.todo_projects.local` names and
    `<project_id>=<path>` aliases to physical directory paths (or lists only the
    current repository when `.todo_projects` is not configured).
    Core views & queries (combinable positional filters `[PROJECT|ID|STATUS...]`):
    `{cmd:todo} [PROJECT|ID|STATUS...] [-t|--tree] [-f|--focused] [-s <QUERY>] [-r|--ready] [--prefix <P>] [--archive] [--all] [-n N] [-w]`,
    `{cmd:todo} <ID>...` (or `{cmd:todo} --show <ID>...`),
    `{cmd:todo} -l|--list [PROJECT|ID|STATUS...] [--prefix <P>] [--ready] [-s <QUERY>] [-f] [-n N] [--archive] [--all] [--full]`,
    `{cmd:todo} --overview [--full] [-w]`,
    `{cmd:todo} --projects`,
    `{cmd:todo} [FILTER...] --next-id` and `{cmd:todo} [FILTER...] --next`,
    `{cmd:todo} [FILTER...] --last-id` and `{cmd:todo} [FILTER...] --last`.
    Do not re-run broad workspace views (`{cmd:todo}`, `--overview`, `-l`)
    when the Quest-Log is already present in `===== Prompt =====`, and
    do not run `{cmd:todo} --all --tree` across the entire backlog
    without a target `<ID>` or `-n N`.
  - Mutate & validate: `{cmd:todo} --add [<PROJECT>] [<PREFIX>] "<title>" [-p <P>]
    [-q|--quiet] [--next] [--status <S>] [-m "<note>"] [-b '<body_md>'|-]... [--depends <spec>]`
    auto-assigns and prints the new `<ID>` (`-q` / `--quiet` prints only `<ID>`;
    always capture auto-assigned IDs via `id=$({cmd:todo} --add -q ...)` rather
    than guessing future IDs beforehand when wiring `--depends`),
    `{cmd:todo} --edit <ID>... [--next] [--status <S>] [-t "<title>"]
    [-m "<note>"] [-b '<body_md>'|-]... [--depends <spec>]`,
    `{cmd:todo} --append <ID>... [-b '<text>'|-]...` (repeated `-b` / `--body`
    flags are joined with `\n`; Markdown bodies containing backticks or `$`
    must use single quotes `-b '...'` or a quoted heredoc `-b - <<'EOF'` so
    `bash` does not execute inline code as command substitution; mutations
    auto-normalize paired `\`...\`` inside single-backtick spans, sentence
    double spaces, and trailing unclosed code fences while rejecting swallowed
    shell expansions),
    `{cmd:todo} --rename <OLD> <NEW|PREFIX> | <OLD>=<NEW|PREFIX>...`,
    `{cmd:todo} --promote <ID>... [-m "<note>"]`,
    `{cmd:todo} --status <ID>... <STATUS> [-m "<note>"]`,
    `{cmd:todo} --reopen <ID>... [--status <S>] [-m "<note>"]`,
    `{cmd:todo} --done <ID|REVIEW>... [-m "<note>"] [--archive]` (transitions
    active non-`D*`/`L*` tasks to `🔎 [REVIEW]` in `TODO.md`, or archives
    `REVIEW` / `D*` / `L*` tasks or `--archive` to `TODO_ARCHIVE.md` as
    `✅ [DONE]`),
    `{cmd:todo} --cancel <ID>... [-m "<reason>"]`, `{cmd:todo} --check`.
  - Dependencies & Chain integration (both directions): in `--depends` and
    `- Depends on:`, use `,` for parallel items (`A,B`), `->` for sequential
    stages (`"A -> B -> C"`), and `;` (or repeated `--depends` / `- Depends on:`
    lines) for independent AND branches (`"A -> B; C -> D"`;
    do not introduce a separate `- Order:` field). Because `,` binds tighter
    than `->`, `"X, A -> B, Y"` parses as `"(X, A) -> (B, Y)"`, so a sequential
    chain alongside parallel items must be separated with `;`
    (`"X, Y; A -> B"`). Cross-project `<project>:<ID>` dependencies are allowed
    only in orchestrator repositories with `.todo_projects` (or
    `.todo_projects.local` / `TODO_MD_PROJECTS`); `{cmd:todo} --check` rejects
    them in non-orchestrator repositories, and standalone repositories never
    scan parent directories or mutate external orchestrator files. Wire new or refined tasks both upstream
    (`--depends`) and downstream (`{cmd:todo} --edit <ID> --depends ...` on
    existing open tasks or waves).
