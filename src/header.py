#!/usr/bin/env python3
# todo-md-repo: vitalio/todo-md
"""todo CLI. Help text is rendered by usage_text() from the help tables below."""
from __future__ import annotations

if __doc__ is None:
    raise SystemExit("missing usage documentation")

import ast
import contextlib
import heapq
import io
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

VERSION = "__VERSION__"
REPO_MARKER = "todo-md-repo: vitalio/todo-md"
DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/vitalio/todo-md/main/todo"
FENCE = chr(96) * 3
EMBEDDED_RULE_TODO = "__EMBEDDED_RULE_TODO__"
RULE_SOURCE_PATH = Path(__file__).resolve().parent.parent / "agents" / "todo.md"

VALID_STATUSES: dict[str, str] = {
    "WIP": "🔵",
    "NEXT": "🎯",
    "QUESTION": "❓",
    "NEW": "⚪",
    "HOLD": "⏸️",
    "REVIEW": "🔎",
    "DONE": "✅",
    "CANCELED": "❌",
}

ACTIVE_STATUS_ORDER: dict[str, int] = {
    "WIP": 0,
    "REVIEW": 1,
    "NEXT": 2,
    "QUESTION": 3,
    "NEW": 4,
    "HOLD": 5,
}

SATISFIED_STATUSES: frozenset[str] = frozenset({"DONE"})

TASK_FILES = ("TODO.md", "TODO_ARCHIVE.md")

ARCHIVE_FULL_CARD_LIMIT = 20
STATUS_EMOJI_PAT = r"(?:🔵|🎯|⚪|⏸️?|❓|🔎|✅|❌)"
STATUS_NAME_PAT = "(?:" + "|".join(VALID_STATUSES) + ")"
_STATUS_NAME_CI_PAT = "(?:" + "|".join("".join(f"[{c}{c.lower()}]" for c in s) for s in VALID_STATUSES) + ")"
HEADING_RE = re.compile(
    rf"^(?:#|###)\s+({STATUS_EMOJI_PAT})\s+`?\[({STATUS_NAME_PAT})\]`?\s+([A-Z]\d+)\s*:\s*(.+?)\s*$"
)
COMPACT_ARCHIVE_LINE_RE = re.compile(
    rf"^-\s+({STATUS_EMOJI_PAT})\s+`?\[({STATUS_NAME_PAT})\]`?\s+([A-Z]\d+)\s*:\s*(.+?)\s*$"
)
CANDIDATE_HEADING_MARKER_RE = re.compile(
    rf"^(?:"
    rf"{STATUS_EMOJI_PAT}(?:\s|`?\[|:|\Z)"
    rf"|(?:[^\x00-\x7f]+\s*)?`?\[{_STATUS_NAME_CI_PAT}\]`?(?:\s|:|[A-Za-z0-9]|\Z)"
    rf"|[^\x00-\x7f]+\s*`?\[[^\]\r\n]+\]`?(?:\s|:|[A-Za-z0-9]|\Z)"
    rf"|`?\[[A-Za-z][A-Za-z0-9_ -]*\]`?\s*[^:\r\n]{{1,40}}:"
    rf"|[^\x00-\x7f]+\s+[A-Za-z]+\d+(?:\s*\([^)\r\n]*\))?\s*:"
    rf")"
)
_UNKNOWN_EMOJI_PAT = r"[^\x00-\x7f\w—–•·→←«»“”‘’]+"
CANDIDATE_ARCHIVE_MARKER_RE = re.compile(
    rf"^(?:"
    rf"{STATUS_EMOJI_PAT}\s*`?\[[^\]\r\n]*\]`?(?!\()"
    rf"|{STATUS_EMOJI_PAT}\s*[A-Za-z]+[_-]?\d+[A-Za-z0-9_-]*(?:\s*\([^)\r\n]*\))?\s*:"
    rf"|{_UNKNOWN_EMOJI_PAT}\s*`?\[\s*{_STATUS_NAME_CI_PAT}\s*\]`?(?!\()(?:\s|:|[A-Za-z0-9]|\Z)"
    rf"|\[\s*{_STATUS_NAME_CI_PAT}\s*\](?:\s*:|\s*[A-Za-z]+[_-]?\d+[A-Za-z0-9_-]*(?:\s*\([^)\r\n]*\))?\s*(?::|\Z)|\s*\d+[A-Za-z0-9_-]*\s*:)"
    rf")"
)
_TOP_HEADING_PREFIX_RE = re.compile(r"^\s*(#+)(?:(\s*)(.*?))?\s*\Z")
_CARD_HEADING_CAND_RE = re.compile(r"^\s*(#{1,3})(?:\s+|(?=[^\x00-\x7f]|`?\[))(.*?)\s*\Z")
_ARCHIVE_LINE_CAND_RE = re.compile(r"^-(?:\s+|(?=[^\x00-\x7f]|`?\[))(.*?)\s*\Z")
_TOP_ARCHIVE_LINE_CAND_RE = re.compile(r"^\s*-(?:(\s+)|(?=[^\x00-\x7f]|`?\[))(.*?)\s*\Z")


def is_malformed_task_heading_candidate(
    line: str,
    *,
    allow_compact: bool = False,
    at_top_level: bool = False,
) -> bool:
    if HEADING_RE.match(line):
        return False
    if COMPACT_ARCHIVE_LINE_RE.match(line):
        return False
    if at_top_level:
        if _TOP_HEADING_PREFIX_RE.match(line):
            return True
        mtb = _TOP_ARCHIVE_LINE_CAND_RE.match(line)
        if mtb and CANDIDATE_ARCHIVE_MARKER_RE.match(mtb.group(2)):
            return True
        return False
    mh = _CARD_HEADING_CAND_RE.match(line)
    if mh and CANDIDATE_HEADING_MARKER_RE.match(mh.group(2)):
        return True
    if allow_compact:
        mb = _ARCHIVE_LINE_CAND_RE.match(line)
        if mb and CANDIDATE_ARCHIVE_MARKER_RE.match(mb.group(1)):
            return True
    return False
STALE_COMPLETION_NOTE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:\b|$)")
STATUS_TOKEN_PAT = rf"(?:{STATUS_EMOJI_PAT}\s+)?`?\[{STATUS_NAME_PAT}\]`?"
ANY_ID_RE = re.compile(
    rf"^(?:(?:#|###)\s+(?:{STATUS_TOKEN_PAT}\s+|[-*o?+c]\s+)?|(?:- \[[ xX~]\]\s+(?:{STATUS_TOKEN_PAT}\s+)?|-\s+(?:{STATUS_TOKEN_PAT}\s+)?|[*o?+c] ))([A-Z]\d+)\b"
)
PROJECT_TASK_RE = re.compile(r"^(.+?):([A-Za-z]\d+)$")
DEPENDS_LINE_RE = re.compile(
    r"^\s*(?:>\s*)?[-*]\s*(?:\*\*Depends on:\*\*|\*\*Depends on\*\*:|Depends on:)\s*(.+?)\s*$",
    re.IGNORECASE,
)
ROLE_LINE_RE = re.compile(
    r"^\s*(?:>\s*)?[-*]\s*(?:\*\*Role:\*\*|\*\*Role\*\*:|Role:)\s*(.*?)\s*$",
    re.IGNORECASE,
)
TARGET_FILES_LINE_RE = re.compile(
    r"^\s*(?:>\s*)?[-*]\s*(?:\*\*Target files:\*\*|\*\*Target files\*\*:|Target files:)\s*(.*?)\s*$",
    re.IGNORECASE,
)
ROLE_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
DEFAULT_TASK_PREFIX = "F"
PREFIX_INFO: dict[str, str] = {
    "F": "feature",
    "B": "bugfix",
    "D": "design",
    "L": "legislative rule",
}

def prefix_legend_lines() -> list[str]:
    prefixes = ", ".join(
        f"{p}={name}" + (" (default)" if p == DEFAULT_TASK_PREFIX else "")
        for p, name in PREFIX_INFO.items()
    )
    return [
        f"Prefixes: {prefixes}, other A-Z=custom domain",
    ]


def get_embedded_todo_rule() -> str:
    if EMBEDDED_RULE_TODO != "__EMBEDDED_RULE_" + "TODO__":
        raw = EMBEDDED_RULE_TODO
    else:
        raw = RULE_SOURCE_PATH.read_text(encoding="utf-8")
    lines = [line for line in raw.splitlines() if not line.startswith("# Description:")]
    body = "\n".join(lines).strip("\n") + "\n"
    return body.replace("{{cmd:todo}}", f"{{{{cmd:{prog_name()}}}}}")

def prog_name() -> str:
    raw = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "todo"
    for suf in (".py", ".cmd", ".bat", ".exe"):
        if raw.lower().endswith(suf) and len(raw) > len(suf):
            raw = raw[:-len(suf)]
            break
    return raw or "todo"


HELP_MAX_WIDTH = 100
HELP_PROSE_WIDTH = 80
HELP_INDENT = 2
HELP_GAP = 2
HELP_MAX_LEFT = 34

HELP_USAGE = (
    "{prog} [-C DIR] [-p PROJ] [-f FILE] [PROJECT|ID|STATUS...] [opts]",
    "{prog} [-C DIR] [-p PROJ] [-f FILE] --<command> [args] [opts]",
    "{prog} <ID>... [-B]",
)

HELP_INTRO = (
    "With no --<command>, positional arguments filter by project, task ID, or status and "
    "render the Quest-Log (or full task cards for bare <ID>...)."
)

HELP_VIEW_COMMANDS: tuple[tuple[str, str], ...] = (
    ("{prog} [FILTER...] [opts]",
     "Print the Quest-Log view for active filters (PROJECT, ID, STATUS; flat chains by "
     "default, tree with -t/--tree)"),
    ("<ID>... | --show <ID>...",
     "Show task card(s) <ID>... (space- or comma-separated, <project>:<ID> and -s QUERY "
     "supported) with Task/Prefix/Status/Title/Workdir headers (recovering compact archive "
     "bodies from Git)"),
    ("-l, --list [FILTER...]",
     "List tasks in a flat status table (auto-selected for REVIEW, DONE, CANCELED, and "
     "--archive). Options: --prefix PREFIX, --status STATUS, -r/--ready, -s/--search QUERY, "
     "-F/--focused, -n N/--limit N, --archive, --all, --full"),
    ("--overview [--full]",
     "Print the Markdown overview (full WIP/NEXT/QUESTION or first task, plus compact "
     "backlog; bare --full prints it expanded)"),
    ("--next-id [FILTER...]",
     "Print the #1 ready WIP/REVIEW/NEXT task ref in chain order within the active filter "
     "(or in <ID>'s dependency queue)"),
    ("--next [FILTER...]",
     "Show full task card for the #1 ready task matching --next-id"),
    ("--last-id [FILTER...]",
     "Print the top/most recent task ID matching the active filter (default status: NEW)"),
    ("--last [FILTER...]",
     "Show full task card for the task matching --last-id"),
    ("--projects",
     "List configured .todo_projects projects (or current repo), open task counts, and "
     "resolved directory paths"),
    ("--ids",
     "Print highest task IDs in use, next available ID per prefix, and the prefix legend"),
)

HELP_LIFECYCLE_COMMANDS: tuple[tuple[str, str], ...] = (
    ("--add [<PROJ>] [<P>] <TITLE>",
     "Add a task with an auto-assigned ID; -b/--body (repeatable, joined with \\n) or stdin "
     "sets the Markdown task body while --depends and -m set metadata. Options: -p PREFIX "
     "(default: F), -q/--quiet, --next, --status STATUS, -m NOTE, -b/--body BODY|-, "
     "--depends SPEC"),
    ("--edit <ID>... [opts]",
     "Update task(s) <ID>.... Options: --next, --status STATUS, -t/--title TITLE, -m NOTE, "
     "-b/--body BODY|- (repeatable), --depends SPEC. A new body preserves existing Depends on "
     "and Note metadata unless updated or cleared (--depends '', -m '')"),
    ("--append <ID>... [-b TEXT|-]",
     "Append text to the body of task(s) <ID>... (from repeatable -b/--body TEXT|- or stdin)"),
    ("--rename <OLD> <NEW|P>...",
     "Rename task ID(s) (<OLD> <NEW|P> or <OLD>=<NEW|P>...) across TODO*.md and rewrite "
     "Depends on references (explicit ID or single-letter prefix A-Z)"),
    ("--status <ID>... <STATUS>",
     "Set task status (WIP, NEXT, QUESTION, NEW, HOLD, REVIEW, DONE, CANCELED). "
     "Options: -m NOTE, --reopen"),
    ("--promote <ID>... [-m NOTE]",
     "Promote task(s) <ID>... to 🎯 [NEXT] at the top of TODO.md (--reopen if archived)"),
    ("--reopen <ID>... [opts]",
     "Reopen archived (DONE/CANCELED) or REVIEW task(s) <ID>... in TODO.md (use --status or "
     "--promote on active tasks). Options: --next, -s/--status STATUS (default: NEW from "
     "archive, WIP from REVIEW), -m NOTE (recovers compact archive bodies from Git)"),
    ("--done <ID|REVIEW>... [opts]",
     "Transition active non-D* task(s) to 🔎 [REVIEW] in TODO.md, or archive "
     "REVIEW/D* task(s) (or with --archive) to TODO_ARCHIVE.md as ✅ [DONE]. "
     "Options: -m SHA_OR_NOTE, --archive"),
    ("--cancel <ID>... [-m REASON]",
     "Mark <ID>... as ❌ [CANCELED] and move to TODO_ARCHIVE.md with archive date"),
)

HELP_SYSTEM_COMMANDS: tuple[tuple[str, str], ...] = (
    ("--check",
     "Validate layout, headings, status badges, unique IDs, dependencies, and Markdown"),
    ("--format",
     "Migrate/normalize TODO*.md in place (v2 cards in TODO.md; top 20 full v2 cards + "
     "compact single-line history in TODO_ARCHIVE.md)"),
    ("--init [TEXT] [--force]",
     "Create starter TODO.md (with optional project idea from TEXT/stdin) and "
     "TODO_ARCHIVE.md"),
    ("--update [--check | --force]",
     "Check for updates (--check) or self-update {prog} from GitHub (vitalio/todo-md); "
     "makes a network call"),
    ("--uninstall",
     "Remove the installed {prog} binary"),
)

HELP_GLOBAL_OPTIONS: tuple[tuple[str, str], ...] = (
    ("-C DIR",
     "Run as if {prog} was started in filesystem directory DIR relative to current PWD "
     "(matching git -C DIR)"),
    ("-p PROJ, --project PROJ",
     "Target .todo_projects project name/alias before commands "
     "(precedence: -C/-p/--project > TODO_MD_CWD > <project>:<ID> > cwd; inside '--add', "
     "-p PREFIX sets the task ID prefix)"),
    ("-f FILE, --file FILE",
     "Target a standalone task file or directory (pairs TODO.md with TODO_ARCHIVE.md, or "
     "<stem>.md with <stem>_ARCHIVE.md)"),
    ("--full",
     "Show full task sections without compacting NEW/HOLD/REVIEW"),
    ("-c, --commit",
     "Git-commit TODO*.md after mutating commands (opt-in; creates a git commit)"),
    ("-B, --bundle",
     "Emit a context-bundle-protocol v1 stream across any task ID, REVIEW, HOLD, --next, "
     "--last, view filter, or --overview (read-only: never changes task status)"),
    ("--plain",
     "Disable bundle mode (-B/--bundle takes precedence)"),
    ("role=ROLE",
     "Bundle mode explicit role override: emits Role: ROLE in the bundle preamble"),
    ("-V, --version",
     "Print version and exit 0"),
    ("-h, --help",
     "Print this usage and exit 0"),
)

HELP_QUEST_OPTIONS: tuple[tuple[str, str], ...] = (
    ("-F, --focused, --focus",
     "Render the full view in scope with matched filter/search tasks in normal styling and "
     "non-matching projects/tasks dimmed in gray (prints Next actionable for a single ID)"),
    ("-s, --search QUERY",
     "Search task IDs (<ID> and <project>:<ID>), titles, and bodies within the active "
     "filter (case-insensitive regex or substring), highlighting matched spans in bold yellow"),
    ("-t, --tree",
     "Render nested Sub-chain milestone trees with 4-char connectors (default: flat rows "
     "in execution order)"),
    ("-r, --ready",
     "Show only ready tasks ranked by bugfix prefix, status tier, Quest Momentum, best chain "
     "rank, chain count, done count, and ready unlocks (rows show 🏁 FINAL · ⚡ STAGE · "
     "🔥 COMBO · ⛓️ chain: N · 🟢 ready: +M · 🔓 unblocks: K)"),
    ("--prefix PREFIX",
     "Show only tasks matching single-letter ID prefix PREFIX (A-Z)"),
    ("--status STATUS",
     "Filter by status WIP|NEXT|QUESTION|NEW|HOLD|REVIEW|DONE|CANCELED (also accepted as a "
     "positional keyword; REVIEW, DONE, and CANCELED auto-select --list)"),
    ("--archive",
     "Scope to archived DONE/CANCELED tasks in TODO_ARCHIVE.md (auto-selects --list; "
     "with --done, archives directly to TODO_ARCHIVE.md)"),
    ("--all",
     "Include both active (TODO.md) and archived (TODO_ARCHIVE.md) tasks"),
    ("--include-hold",
     "Include HOLD tasks and branches blocked by HOLD in Quest-Log views"),
    ("-n N, --limit N",
     "Limit displayed rows to N"),
    ("--numbered[=left|right]",
     "Add period-free row numbers padded to the widest number (default: no numbers; "
     "side default: left)"),
)

HELP_PREFIXES: tuple[tuple[str, str], ...] = (
    ("F", "Feature (default prefix for --add)"),
    ("B", "Bugfix (ranked ahead of other tasks in Quest-Log)"),
    ("D", "Design task (archived directly by --done)"),
    ("L", "Legislative rule task (agents/, AGENTS.md)"),
    ("A-Z", "Any other letter is a custom domain prefix"),
    ("Note", "{prog} --check rejects '- Role:' and '- Target files:' lines in TODO*.md; filter with --prefix and --status"),
)

HELP_NOTES = (
    "Tabular views (--list, Quest-Log) size ID, status, and file columns dynamically from "
    "displayed rows (capping extreme outlier IDs and wrapping them inside the ID column while "
    "keeping line-1 status and titles aligned) and wrap long descriptions by terminal width "
    "(falling back to a 4-space indent on narrow terminals).",
    "Mutating commands first run git pull --ff-only when an upstream is configured, then "
    "automatically validate and status-order TODO.md; TODO_ARCHIVE.md keeps the top 20 "
    "archived tasks as full v2 cards separated by --- and compacts older entries into "
    "single-line bullets (transparently recovering bodies from Git on {prog} <ID> and "
    "--reopen). Pass -c / --commit to also git-commit TODO*.md inside a Git repository.",
)

HELP_ENV: tuple[tuple[str, str], ...] = (
    ("TODO_MD_CWD", "Override target directory (default: current directory)"),
    ("TODO_MD_WORKSPACE",
     "Override workspace root directory for project discovery and <project>:<ID>"),
    ("TODO_MD_PROJECTS",
     "Override or specify configured .todo_projects file/list for orchestrator chain DAGs"),
    ("TODO_MD_COMMIT", "Set to 1 to git-commit TODO*.md automatically on mutating commands"),
    ("TODO_MD_NO_COMMIT",
     "Set to 1 to suppress git commits even when --commit / TODO_MD_COMMIT is set"),
    ("TODO_MD_NO_GIT_PULL",
     "Set to 1 to skip git pull --ff-only upstream sync before mutating commands"),
    ("TODO_MD_BUNDLE", "Set to 1 to emit bundle streams (same as -B/--bundle)"),
    ("TODO_MD_PLAIN",
     "Set to 1 to disable bundle mode unless -B/--bundle is set (same as --plain)"),
    ("TODO_MD_UPDATE_URL", "Override raw script URL for --update"),
    ("TODO_MD_NAME",
     "Override installed command name for install.sh and --uninstall (default: todo)"),
    ("TODO_MD_INSTALL_DIR",
     "Override target bin directory for install.sh and --uninstall (default: ~/.local/bin)"),
)

def help_display_width(text: str) -> int:
    width = 0
    for ch in text:
        if ch == "\ufe0f":
            width += 1
        elif unicodedata.combining(ch):
            continue
        else:
            width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width

def _help_fits(text: str, width: int) -> bool:
    return help_display_width(text) <= width and len(text.encode("utf-8")) <= width

def _help_wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        cand = f"{cur} {word}" if cur else word
        if cur and not _help_fits(cand, width):
            lines.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines

def _help_fill(text: str, prog: str) -> str:
    return text.replace("{prog}", prog)

def _help_shared_col(
    sections: tuple[tuple[str, tuple[tuple[str, str], ...]], ...],
    prog: str,
) -> int:
    max_left = 0
    for _, rows in sections:
        for left, _ in rows:
            filled = _help_fill(left, prog)
            w = len(filled)
            if w <= HELP_MAX_LEFT and w > max_left:
                max_left = w
    return HELP_INDENT + (max_left or HELP_MAX_LEFT) + HELP_GAP

def _help_table(
    rows: tuple[tuple[str, str], ...],
    prog: str,
    col: int | None = None,
) -> list[str]:
    lefts = [_help_fill(left, prog) for left, _ in rows]
    if col is None:
        fitting = [len(left) for left in lefts if len(left) <= HELP_MAX_LEFT]
        max_w = max(fitting) if fitting else min(max(len(left) for left in lefts), HELP_MAX_LEFT)
        col = HELP_INDENT + max_w + HELP_GAP
    out: list[str] = []
    for left, (_, desc) in zip(lefts, rows):
        parts = _help_wrap(_help_fill(desc, prog), HELP_MAX_WIDTH - col) or [""]
        pref = " " * HELP_INDENT + left
        if len(pref) + HELP_GAP <= col:
            out.append(pref.ljust(col) + parts[0])
            out.extend(" " * col + part for part in parts[1:])
        else:
            out.append(pref)
            out.extend(" " * col + part for part in parts)
    return [line.rstrip() for line in out]

def _help_prose(text: str, prog: str) -> list[str]:
    return _help_wrap(_help_fill(text, prog), HELP_PROSE_WIDTH)

def usage_text() -> str:
    prog = prog_name()
    lines = ["Usage:"]
    lines += [" " * HELP_INDENT + _help_fill(item, prog) for item in HELP_USAGE]
    lines += ["", *_help_prose(HELP_INTRO, prog), ""]
    top_sections = (
        ("View & Search Commands:", HELP_VIEW_COMMANDS),
        ("Task Lifecycle Commands:", HELP_LIFECYCLE_COMMANDS),
        ("Repository & System Commands:", HELP_SYSTEM_COMMANDS),
        ("Global options:", HELP_GLOBAL_OPTIONS),
        ("Quest-Log options:", HELP_QUEST_OPTIONS),
        ("Task ID prefixes:", HELP_PREFIXES),
    )
    all_sections = (*top_sections, ("Environment:", HELP_ENV))
    shared_col = _help_shared_col(all_sections, prog)
    for title, rows in top_sections:
        lines += [title, *_help_table(rows, prog, col=shared_col), ""]
    for note in HELP_NOTES:
        lines += [*_help_prose(note, prog), ""]
    lines += ["Environment:", *_help_table(HELP_ENV, prog, col=shared_col)]
    return "\n".join(lines) + "\n"
