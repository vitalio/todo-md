# Description: Structured Markdown task management (TODO.md, TODO_ARCHIVE.md)
- Task management (`{{cmd:todo}}`: `TODO.md`, `TODO_ARCHIVE.md`): Always inspect
  and modify `TODO.md` and `TODO_ARCHIVE.md` via `{{cmd:todo}}` (never via `cat`
  or manual file edits).
  - Target selection & views: pass `-C <dir>` (directory relative to `PWD`),
    `-p <project>` / `--project <name>` (`.todo_projects` name/alias), or
    `-f <path>` / `--file <path>` (standalone task file) before commands
    (keeping `-p <P>` inside `--add` for ID prefix, or `<project>:<ID>` on
    task refs; `-p <project>`, positional `<project>`, and `<project>:<ID>`
    require `.todo_projects`). Views & queries (`[PROJECT|ID|STATUS...]`):
    `{{cmd:todo}} [FILTER...] [-t|--tree] [-F|--focused] [-s <QUERY>]`
    `[-r|--ready] [--prefix <P>] [--archive] [--all] [-n N]`,
    `{{cmd:todo}} <ID>...` (or `--show <ID>...`),
    `{{cmd:todo}} -l|--list [FILTER...] [--full]`,
    `{{cmd:todo}} --overview [--full]`, `{{cmd:todo}} --projects`,
    `{{cmd:todo}} [FILTER...] --next-id|--next`,
    `{{cmd:todo}} [FILTER...] --last-id|--last`.
    Do not run `{{cmd:todo}} --all --tree` without `<ID>` or `-n N`.
  - Mutate & validate (`-b` takes only the Markdown task body while `--depends`
    and `-m` manage the `> -` metadata block):
    `{{cmd:todo}} --add [<PROJECT>] [<PREFIX>] "<title>" [-p <P>] [-q|--quiet]`
    `[--next] [--status <S>] [-m "<note>"] [-b '<body_md>'|-]...`
    `[--depends <spec>]` (auto-assigns and prints `<ID>`; capture via
    `id=$({{cmd:todo}} --add -q ...)`),
    `{{cmd:todo}} --edit <ID>... [--next] [--status <S>] [-t "<title>"]`
    `[-m "<note>"] [-b '<body_md>'|-]... [--depends <spec>]` (`-b` replaces the
    body while preserving existing `Depends on` and `Note` metadata;
    `{{cmd:todo}} <ID>` inspects current body; `--depends ''` / `-m ''` clears),
    `{{cmd:todo}} --append <ID>... [-b '<text>'|-]...` (appends lines to the end
    of the body; quote backticks or `$` with `-b '...'` or `-b - <<'EOF'`),
    `{{cmd:todo}} --status <ID>... <STATUS> [-m "<note>"]` (`--status <ID> WIP`
    to start active work; `NEW` for satisfied unscoped `HOLD`; `HOLD -m` for
    waiting notes), `{{cmd:todo}} --promote <ID>... [-m "<note>"]` (promote
    satisfied scoped `HOLD`/`NEW` to `🎯 [NEXT]`),
    `{{cmd:todo}} --reopen <ID>... [--next] [-s|--status <S>] [-m "<note>"]`
    (reopen archived `DONE`/`CANCELED` or `REVIEW`: `NEW` from archive, `WIP`
    from `REVIEW`, `NEXT` with `--next`; use `--status`/`--promote` on active),
    `{{cmd:todo}} --rename <OLD> <NEW|PREFIX> | <OLD>=<NEW|PREFIX>...`,
    `{{cmd:todo}} --done <ID|REVIEW>... [-m "<note>"] [--archive]`,
    `{{cmd:todo}} --cancel <ID>... [-m "<reason>"]`, `{{cmd:todo}} --format`
    (migrate `TODO*.md` to canonical v2 cards), `{{cmd:todo}} --check`.
  - Dependencies (`--depends`): use `,` (or repeated `--depends`) to separate
    branches and `->` for linear `A -> B -> C` (`--depends "A, B -> C, D -> E"`
    means `A`, `B -> C`, and `D -> E`; do not add a
    separate `- Order:` field).
