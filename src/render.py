def format_dependency_summary(
    base_dir: Path,
    section_text: str,
    explicit_dir: str | None = None,
) -> str | None:
    clauses, syntax_errors = parse_dependency_clauses(section_text)
    if not clauses and not syntax_errors:
        return None
    flat_refs: list[str] = []
    seen_refs: set[str] = set()
    for clause in clauses:
        for stage in clause:
            for ref in stage:
                if ref not in seen_refs:
                    seen_refs.add(ref)
                    flat_refs.append(ref)
    resolved_list = resolve_dependency_statuses(base_dir, flat_refs, explicit_dir=explicit_dir)
    status_map = {ref: (st, emoji) for ref, st, emoji in resolved_list}
    blocked = bool(syntax_errors)
    clause_strs: list[str] = []
    for clause in clauses:
        stage_strs: list[str] = []
        for stage in clause:
            item_strs: list[str] = []
            for ref in stage:
                st, emoji = status_map.get(ref, ("MISSING", ""))
                if st in SATISFIED_STATUSES:
                    item_strs.append(f"{ref} {emoji} [{st}]".replace("  ", " "))
                elif st == "MISSING":
                    blocked = True
                    item_strs.append(f"{ref} [MISSING]")
                else:
                    blocked = True
                    label = f"{emoji} [{st}]".strip() if emoji else f"[{st}]"
                    item_strs.append(f"{ref} {label}")
            stage_strs.append(", ".join(item_strs))
        clause_strs.append(" -> ".join(stage_strs))
    if syntax_errors and not clause_strs:
        return f"Dependencies (blocked): [syntax error: {'; '.join(syntax_errors)}]"
    state = "blocked" if blocked else "ready"
    suffix = f" [syntax error: {'; '.join(syntax_errors)}]" if syntax_errors else ""
    return f"Dependencies ({state}): " + "; ".join(clause_strs) + suffix

def format_ids_summary(top: dict[str, int]) -> str:
    if not top:
        return "[none]"
    used = " ".join(f"{k}:{v}" for k, v in sorted(top.items()))
    nxt = ", ".join(f"{k}{v + 1}" for k, v in sorted(top.items()))
    return f"{used}  (next free: {nxt})"

def _format_task_for_summary(
    task: dict[str, object],
    full: bool = False,
    base_dir: Path | None = None,
    proj_prefix: str | None = None,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> str:
    sec = str(task["section"]).rstrip()
    tid = str(task["id"])
    if proj_prefix:
        lines = sec.splitlines()
        lines[0] = lines[0].replace(f"] {tid}:", f"] {proj_prefix}:{tid}:", 1)
        sec = "\n".join(lines)
    footer_lines: list[str] = []
    if base_dir is not None:
        dep_line = format_dependency_summary(base_dir, str(task["section"]), explicit_dir=explicit_dir)
        if dep_line:
            footer_lines.append(dep_line)
        ctx_d = (context_dir or base_dir).resolve()
        ctx_exp = explicit_dir if ctx_d == base_dir.resolve() else str(ctx_d)
        blk_line = format_blocked_dependents_summary(
            ctx_d,
            tid,
            explicit_dir=ctx_exp,
            target_dir=base_dir,
        )
        if blk_line:
            footer_lines.append(blk_line)
    footer = "\n".join(footer_lines)
    status = str(task["status"])
    if full or status in ("WIP", "NEXT", "QUESTION"):
        return f"{sec}\n{footer}" if footer else sec
    lines = sec.splitlines()
    heading = lines[0]
    body_non_empty = [l for l in lines[1:] if l.strip()]
    if not body_non_empty:
        return f"{heading}\n{footer}" if footer else heading
    if len(body_non_empty) == 1:
        out = f"{heading}\n\n{body_non_empty[0]}"
        return f"{out}\n{footer}" if footer else out
    ref_cmd = f"{proj_prefix}:{tid}" if proj_prefix else tid
    extra = len(body_non_empty) - 1
    out = f"{heading}\n\n{body_non_empty[0]}\n*(+{extra} more line{'s' if extra != 1 else ''} — run `{prog_name()} {ref_cmd}` to view full task)*"
    return f"{out}\n{footer}" if footer else out

@_discovery_scoped
def cmd_summary(
    base_dir: Path,
    full: bool = False,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    ready: bool = False,
    search: str | None = None,
    focused: bool = False,
    archive: bool = False,
    include_done: bool = False,
    targets: list[tuple[Path, str]] | None = None,
    limit: int | None = None,
    project_label: str | None = None,
) -> int:
    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = todo_path.name, arch_path.name
    if not todo_path.is_file() and not (archive and arch_path.is_file()):
        sys.stderr.write(f"{prog_name()}: no {act_fname} found in {base_dir} (run '{prog_name()} --init' to create one)\n")
        return 1
    todo_text = read_if_exists(todo_path).rstrip()
    active_tasks = parse_tasks_in_text(todo_text, act_fname) if todo_path.is_file() else []
    arch_tasks = parse_tasks_in_text(read_if_exists(arch_path), arch_fname) if arch_path.is_file() else []
    top = highest_ids_in_use(base_dir)

    status_set: frozenset[str] | None = None
    if isinstance(status, (set, frozenset)) and status:
        status_set = frozenset(s.strip().upper() for s in status if s.strip())
    elif isinstance(status, str) and status.strip() and status.strip().upper() not in ("ACTIVE", "OPEN", "ALL", "ARCHIVE"):
        status_set = frozenset({status.strip().upper()})

    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None
    b_res = base_dir.resolve()
    target_set, unscoped_ids = _normalize_target_refs(base_dir, targets)
    has_target_filter = bool(target_set or unscoped_ids)
    has_filter = bool(
        status_set is not None
        or wanted_prefix is not None
        or ready
        or search_pat is not None
        or has_target_filter
        or archive
        or include_done
        or limit is not None
    )

    if not has_filter:
        if active_tasks:
            ordered = sorted(
                enumerate(active_tasks),
                key=lambda iv: (ACTIVE_STATUS_ORDER.get(str(iv[1]["status"]), 99), iv[0]),
            )
            has_expanded = any(
                str(t["status"]) in ("WIP", "NEXT", "QUESTION")
                for _, t in ordered
            )
            rendered = [
                _format_task_for_summary(t, full=(full or (not has_expanded and idx == 0)), base_dir=base_dir)
                for idx, (_, t) in enumerate(ordered)
            ]
            sys.stdout.write("\n\n".join(rendered) + "\n\n")
        else:
            sys.stdout.write(f"*(No open tasks in {act_fname})*\n\n")
        sys.stdout.write("---\n")
        sys.stdout.write(f"IDs in use: {format_ids_summary(top)}\n")
        sys.stdout.write(f"Open in {act_fname}: {len(active_tasks)} task(s) · Archived in {arch_fname}: {len(arch_tasks)} task(s)\n")
        return 0

    only_arch_st = bool(status_set and status_set <= {"DONE", "CANCELED"})
    has_arch_st = bool(status_set and (status_set & {"DONE", "CANCELED"}))
    if archive or only_arch_st:
        pool = list(arch_tasks)
    elif include_done or has_arch_st:
        ordered_act = [
            t for _, t in sorted(
                enumerate(active_tasks),
                key=lambda iv: (ACTIVE_STATUS_ORDER.get(str(iv[1]["status"]), 99), iv[0]),
            )
        ]
        pool = ordered_act + arch_tasks
    else:
        pool = [
            t for _, t in sorted(
                enumerate(active_tasks),
                key=lambda iv: (ACTIVE_STATUS_ORDER.get(str(iv[1]["status"]), 99), iv[0]),
            )
        ]

    def _matches(t: dict[str, object]) -> bool:
        tid_up = str(t["id"]).upper()
        st_up = str(t["status"]).upper()
        if status_set is not None and st_up not in status_set:
            return False
        if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
            return False
        if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _is_task_blocked(base_dir, t)):
            return False
        if has_target_filter and not ((b_res, tid_up) in target_set or tid_up in unscoped_ids):
            return False
        if search_pat is not None and not task_matches_pattern(t, search_pat, base_dir, project_label=project_label):
            return False
        return True

    matched_pool = [t for t in pool if _matches(t)]
    if search_pat is not None and not matched_pool:
        sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
        return 1

    shown = pool if focused else matched_pool
    if limit is not None:
        shown = shown[:limit]

    use_color = _use_ansi_color()
    if shown:
        has_expanded = any(str(t["status"]) in ("WIP", "NEXT", "QUESTION") for t in shown)
        blocks: list[str] = []
        for idx, t in enumerate(shown):
            is_m = _matches(t)
            txt = _format_task_for_summary(
                t,
                full=(full or (not has_expanded and idx == 0)),
                base_dir=base_dir,
            )
            if search_pat is not None and is_m:
                txt = _highlight_search_matches(txt, search_pat, use_color=use_color)
            if focused and not is_m and use_color:
                txt = _style_ansi_lines(txt, ANSI_DIM_ON)
            blocks.append(txt)
        sys.stdout.write("\n\n".join(blocks) + "\n\n")
    else:
        sys.stdout.write(f"*(No open tasks in {act_fname})*\n\n")
    sys.stdout.write("---\n")
    sys.stdout.write(f"IDs in use: {format_ids_summary(top)}\n")
    sys.stdout.write(f"Open in {act_fname}: {len(active_tasks)} task(s) · Archived in {arch_fname}: {len(arch_tasks)} task(s)\n")
    return 0

def cmd_ids(base_dir: Path) -> int:
    top = highest_ids_in_use(base_dir)
    sys.stdout.write(f"IDs in use: {format_ids_summary(top)}\n")
    for legend_line in prefix_legend_lines():
        sys.stdout.write(legend_line + "\n")
    return 0

def format_task_card(
    base_dir: Path,
    t: dict[str, object],
    include_headers: bool = True,
    search_pat: re.Pattern[str] | None = None,
    use_color: bool | None = None,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> str:
    tid = str(t["id"]).upper()
    prefix = _task_prefix(tid)
    status = str(t.get("status", "")).upper()
    base_title, _ = _strip_heading_note(str(t["title"]))
    section = str(t["section"])
    dep_line = format_dependency_summary(base_dir, section, explicit_dir=explicit_dir)
    ctx_d = (context_dir or base_dir).resolve()
    ctx_exp = explicit_dir if ctx_d == base_dir.resolve() else str(ctx_d)
    blk_line = format_blocked_dependents_summary(
        ctx_d,
        tid,
        explicit_dir=ctx_exp,
        target_dir=base_dir,
    )
    footer_lines = [ln for ln in (dep_line, blk_line) if ln]
    dep_block = ("\n" + "\n".join(footer_lines)) if footer_lines else ""
    body_block = f"# {t['file']}:{t['line']}\n{section}{dep_block}\n"
    if not include_headers:
        out = body_block
    else:
        header_lines = [
            f"Task: {tid}",
            f"Prefix: {prefix}",
            f"Status: {status}",
            f"Title: {base_title}",
            f"Workdir: {_project_dir_path(base_dir)}",
        ]
        headers = "\n".join(header_lines)
        out = f"{headers}\n\n{body_block}"
    if search_pat is not None:
        out = _highlight_search_matches(out, search_pat, use_color=use_color)
    return out

@_discovery_scoped
def cmd_show(
    base_dir: Path,
    task_id: str,
    search: str | None = None,
    use_color: bool | None = None,
    project_label: str | None = None,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    target = task_id.strip().upper()
    p_res = base_dir.resolve()
    shared = _ACTIVE_DISCOVERY
    task_cache: dict[Path, dict[str, dict[str, object]]] = (
        shared.task_maps if shared is not None else {}
    )
    if p_res not in task_cache:
        task_cache[p_res] = {
            str(t["id"]).upper(): t for t in collect_all_tasks(p_res)
        }
    t = task_cache[p_res].get(target)
    if t is not None:
        pat = compile_search_pattern(search) if search is not None else None
        if pat is not None and not task_matches_pattern(t, pat, base_dir, project_label=project_label):
            sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
            return 1
        sys.stdout.write(
            format_task_card(
                base_dir,
                t,
                include_headers=True,
                search_pat=pat,
                use_color=use_color,
                context_dir=context_dir,
                explicit_dir=explicit_dir,
            )
        )
        return 0
    sys.stderr.write(f"{prog_name()}: task {target!r} not found in TODO*.md under {base_dir}\n")
    return 1


DEFAULT_TERMINAL_WIDTH = 100

MIN_TABLE_DESC_COLS = 20

COMPACT_CONTINUATION_INDENT = 4

ID_COL_MAX_WIDTH = 24

ID_COL_OUTLIER_WRAP_MIN = 10

STATUS_COL_MAX_WIDTH = 14

def _get_terminal_columns(fallback: int = DEFAULT_TERMINAL_WIDTH) -> int:
    cols = shutil.get_terminal_size(fallback=(fallback, 24)).columns
    return cols if cols > 0 else fallback

def _char_display_width(ch: str) -> int:
    if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    if ch in ("\u23f8", "\u26a0", "\u26d3") or ord(ch) >= 0x1F300 or unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1

ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

ANSI_DIM_ON = "\033[2m"

ANSI_EXTERNAL_ON = "\033[2;3m"

ANSI_DONE_ON = "\033[2;90m"

ANSI_EXTERNAL_DONE_ON = "\033[2;3;90m"

ANSI_CANCELED_ON = "\033[2;31m"

ANSI_EXTERNAL_CANCELED_ON = "\033[2;3;31m"

ANSI_HIGHLIGHT_ON = "\033[1;93m"

ANSI_EXTERNAL_HIGHLIGHT_ON = "\033[1;3;93m"

ANSI_RESET = "\033[0m"

def _strip_ansi(text: str) -> str:
    if "\x1b" not in text:
        return text
    return ANSI_ESCAPE_RE.sub("", text)

def _use_ansi_color() -> bool:
    force = os.environ.get("FORCE_COLOR", "").strip()
    if force and force != "0":
        return True
    if os.environ.get("NO_COLOR", "").strip():
        return False
    try:
        return bool(sys.stdout.isatty())
    except Exception:
        return False

def _style_ansi_lines(text: str, sgr_open: str) -> str:
    if not sgr_open:
        return text
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    styled = "\n".join(f"{sgr_open}{line}{ANSI_RESET}" if line else line for line in raw.split("\n"))
    return f"{styled}\n" if has_nl else styled

ANSI_SEP_SGR = "2;90"
ANSI_PCT_SGR = "1;36"
ANSI_PCT_DONE_SGR = "1;32"
ANSI_STAT_FRAC_SGR = "32"
ANSI_STAT_ZERO_SGR = "2;90"
ANSI_OPEN_LABEL_SGR = "1"
ANSI_READY_SGR = "32"
ANSI_BLOCKED_SGR = "33"
ANSI_HELD_SGR = "90"
ANSI_PERK_FINAL_SGR = "1;35"
ANSI_PERK_STAGE_SGR = "1;36"
ANSI_PERK_COMBO_SGR = "1;91"
ANSI_CHAIN_STAT_SGR = "36"
ANSI_UNBLOCKS_SGR = "36"
ANSI_ALSO_IN_SGR = "2"

ANSI_REVIEW_SGR = "33"

STATUS_BADGE_SGR: dict[str, str] = {
    "WIP": "1;34",
    "NEXT": "36",
    "QUESTION": "35",
    "NEW": "37",
    "HOLD": "90",
    "REVIEW": "33",
    "DONE": "32",
    "CANCELED": "31",
}

_CHAIN_HEADER_STAT_RE = re.compile(r"^(\s*(?:(?:│   |    )*[├└]── )?)(\d+%)( · )(\d+/\d+)( · )(.*)$")
_OVERALL_STATUS_ITEM_RE = re.compile(r"(\d+\s+\S+\s+)(WIP|NEXT|QUESTION|NEW|HOLD|REVIEW)\b")
_DONE_BADGE_RE = re.compile(r"✅ \[?DONE\]?")
_CANCELED_BADGE_RE = re.compile(r"❌ \[?CANCELED\]?")
_ROW_TAG_TOKEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"🏁 FINAL\b"), ANSI_PERK_FINAL_SGR),
    (re.compile(r"⚡ STAGE\b"), ANSI_PERK_STAGE_SGR),
    (re.compile(r"🔥 COMBO\b"), ANSI_PERK_COMBO_SGR),
    (re.compile(r"\[🧵 Lane \d+\]"), ANSI_PERK_STAGE_SGR),
    (re.compile(r"\[⏳ repo #\d+\]"), ANSI_BLOCKED_SGR),
    (re.compile(r"🟢 ready: \+\d+"), ANSI_READY_SGR),
    (re.compile(r"🟢 ready\b"), ANSI_READY_SGR),
    (re.compile(r"⛓️ chain: \d+"), ANSI_CHAIN_STAT_SGR),
    (re.compile(r"🔓 unblocks: \d+"), ANSI_UNBLOCKS_SGR),
    (re.compile(r"🔒 blocked(?: by: [^\n·]+)?"), ANSI_BLOCKED_SGR),
    (re.compile(r"🔗 also in: [^\n·]+"), ANSI_ALSO_IN_SGR),
    (re.compile(r"(?<!\S)·(?!\S)"), ANSI_SEP_SGR),
)

def _sgr_wrap(token: str, sgr: str, base_sgr: str = "") -> str:
    combined = f"{base_sgr};{sgr}" if base_sgr else sgr
    restore = f"{ANSI_RESET}\033[{base_sgr}m" if base_sgr else ANSI_RESET
    return f"\033[{combined}m{token}{restore}"

def _style_overall_progress_header(
    line: str,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return line
    styled = line
    styled = re.sub(
        r"^(\d+%)",
        lambda m: _sgr_wrap(m.group(1), ANSI_PCT_DONE_SGR if m.group(1) == "100%" else ANSI_PCT_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"✅ (\d+)/(\d+)",
        lambda m: _sgr_wrap(
            m.group(0),
            ANSI_STAT_FRAC_SGR if int(m.group(1)) > 0 else ANSI_STAT_ZERO_SGR,
        ),
        styled,
        count=1,
    )
    styled = re.sub(
        r"\b(\d+ open:)",
        lambda m: _sgr_wrap(m.group(1), ANSI_OPEN_LABEL_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"🟢 \d+ ready",
        lambda m: _sgr_wrap(m.group(0), ANSI_READY_SGR),
        styled,
        count=1,
    )
    styled = _OVERALL_STATUS_ITEM_RE.sub(
        lambda m: _sgr_wrap(m.group(0), STATUS_BADGE_SGR.get(m.group(2), "1")),
        styled,
    )
    styled = re.sub(
        r"🧵 \d+ lanes",
        lambda m: _sgr_wrap(m.group(0), ANSI_PERK_STAGE_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"⏳ \d+ blocked",
        lambda m: _sgr_wrap(m.group(0), ANSI_BLOCKED_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"⏸️ \d+ held",
        lambda m: _sgr_wrap(m.group(0), ANSI_HELD_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"🔎 \d+ review",
        lambda m: _sgr_wrap(m.group(0), ANSI_REVIEW_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"(?<!\S)·(?!\S)",
        lambda m: _sgr_wrap(m.group(0), ANSI_SEP_SGR),
        styled,
    )
    return styled

def _style_chain_header_line(
    text: str,
    is_external: bool = False,
    is_done: bool = False,
    is_highlighted: bool = False,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    if is_highlighted or is_done:
        return _style_task_row(
            text,
            is_external=is_external,
            is_done=is_done,
            is_highlighted=is_highlighted,
            use_color=active_color,
        )
    base_sgr = "2;3" if is_external else ""
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    lines = raw.split("\n")
    m = _CHAIN_HEADER_STAT_RE.match(lines[0]) if lines else None
    if m is not None:
        lead, pct_str, sep1, frac_str, sep2, rest = m.groups()
        done_num = int(frac_str.split("/", 1)[0])
        pct_sgr = ANSI_PCT_DONE_SGR if pct_str == "100%" else ANSI_PCT_SGR
        frac_sgr = ANSI_STAT_FRAC_SGR if done_num > 0 else ANSI_STAT_ZERO_SGR
        step_m = re.match(r"^(⚡ \d+ steps)( · )(.*)$", rest)
        if step_m is not None:
            step_tok, _, tail_rest = step_m.groups()
            rest = (
                f"{_sgr_wrap(step_tok, ANSI_PERK_STAGE_SGR, base_sgr)}"
                f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
                f"{tail_rest}"
            )
        lines[0] = (
            f"{lead}"
            f"{_sgr_wrap(pct_str, pct_sgr, base_sgr)}"
            f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
            f"{_sgr_wrap(frac_str, frac_sgr, base_sgr)}"
            f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
            f"{rest}"
        )
    joined = "\n".join(lines)
    if base_sgr:
        joined = _style_ansi_lines(joined, f"\033[{base_sgr}m")
    return f"{joined}\n" if has_nl else joined

def _style_tag_suffix_line(line: str, base_sgr: str = "") -> str:
    out = line
    for pat, sgr in _ROW_TAG_TOKEN_PATTERNS:
        out = pat.sub(lambda m, _sgr=sgr: _sgr_wrap(m.group(0), _sgr, base_sgr), out)
    return out

def _colorize_closed_badges(text: str, base_sgr: str = "") -> str:
    restore = f"{ANSI_RESET}\033[{base_sgr}m" if base_sgr else ANSI_RESET
    out = _DONE_BADGE_RE.sub(lambda m: f"\033[32m{m.group(0)}{restore}", text)
    out = _CANCELED_BADGE_RE.sub(lambda m: f"\033[31m{m.group(0)}{restore}", out)
    return out

def _highlight_search_matches_in_line(line: str, pat: re.Pattern[str]) -> str:
    if not line:
        return line
    plain = _strip_ansi(line)
    spans: list[tuple[int, int]] = []
    for m in pat.finditer(plain):
        s, e = m.span()
        if e > s:
            spans.append((s, e))
    if not spans:
        return line
    matched_idx: set[int] = set()
    for s, e in spans:
        matched_idx.update(range(s, e))
    if not matched_idx:
        return line

    tokens = re.split(r"(\x1b\[[0-9;]*[A-Za-z])", line)
    out: list[str] = []
    cur_sgr = ""
    vis_pos = 0
    in_match = False
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("\x1b["):
            if tok == ANSI_RESET:
                cur_sgr = ""
            else:
                cur_sgr += tok
            if not in_match:
                out.append(tok)
            continue
        for ch in tok:
            is_m = vis_pos in matched_idx
            if is_m and not in_match:
                out.append(ANSI_HIGHLIGHT_ON)
                in_match = True
            elif not is_m and in_match:
                out.append(ANSI_RESET)
                if cur_sgr:
                    out.append(cur_sgr)
                in_match = False
            out.append(ch)
            vis_pos += 1
    if in_match:
        out.append(ANSI_RESET)
        if cur_sgr:
            out.append(cur_sgr)
    return "".join(out)

def _highlight_search_matches(
    text: str,
    pat: re.Pattern[str] | None,
    use_color: bool | None = None,
) -> str:
    if pat is None:
        return text
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    styled = "\n".join(_highlight_search_matches_in_line(ln, pat) for ln in raw.split("\n"))
    return f"{styled}\n" if has_nl else styled

def _style_chain_task_row(
    rendered: str,
    row_prefix: str,
    title: str,
    has_tags: bool,
    is_external: bool = False,
    is_dimmed: bool = False,
    is_done: bool = False,
    is_canceled: bool = False,
    is_highlighted: bool = False,
    search_pat: re.Pattern[str] | None = None,
    use_color: bool | None = None,
    desc_offsets: list[int] | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return rendered
    if is_highlighted or is_done or is_canceled or not has_tags:
        out = _style_task_row(
            rendered,
            is_external=is_external,
            is_dimmed=is_dimmed,
            is_done=is_done,
            is_canceled=is_canceled,
            is_highlighted=is_highlighted,
            use_color=active_color,
        )
        return _highlight_search_matches(out, search_pat, use_color=active_color)
    base_sgr = "2;3" if is_external else ("2" if is_dimmed else "")
    pos = len(row_prefix)
    line_starts: list[int] = []
    if desc_offsets:
        off = 0
        for ln in rendered.split("\n"):
            line_starts.append(off)
            off += len(ln) + 1
    for word in title.split():
        while True:
            found = rendered.find(word, pos)
            if found == -1:
                pos = -1
                break
            if desc_offsets:
                li = 0
                while li + 1 < len(line_starts) and line_starts[li + 1] <= found:
                    li += 1
                min_col = desc_offsets[li] if li < len(desc_offsets) else 0
                if found - line_starts[li] < min_col:
                    pos = line_starts[li] + min_col
                    continue
            pos = found + len(word)
            break
        if pos == -1:
            break
    head_part = _colorize_closed_badges(rendered[:pos], base_sgr=base_sgr)
    tail_part = rendered[pos:]
    tail_lines = tail_part.split("\n")
    styled_tail_lines = [_style_tag_suffix_line(tl, base_sgr=base_sgr) for tl in tail_lines]
    combined = head_part + "\n".join(styled_tail_lines)
    if base_sgr:
        combined = _style_ansi_lines(combined, f"\033[{base_sgr}m")
    return _highlight_search_matches(combined, search_pat, use_color=active_color)

def _style_task_row(
    text: str,
    is_external: bool = False,
    is_dimmed: bool = False,
    is_done: bool = False,
    is_canceled: bool = False,
    is_highlighted: bool = False,
    search_pat: re.Pattern[str] | None = None,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    if is_highlighted:
        sgr = ANSI_EXTERNAL_HIGHLIGHT_ON if is_external else ANSI_HIGHLIGHT_ON
        base_code = "1;3;93" if is_external else "1;93"
        out = _style_ansi_lines(_colorize_closed_badges(text, base_sgr=base_code), sgr)
        return _highlight_search_matches(out, search_pat, use_color=active_color)
    if is_external and is_canceled:
        sgr = ANSI_EXTERNAL_CANCELED_ON
        base_code = "2;3;31"
    elif is_canceled:
        sgr = ANSI_CANCELED_ON
        base_code = "2;31"
    elif is_external and is_done:
        sgr = ANSI_EXTERNAL_DONE_ON
        base_code = "2;3;90"
    elif is_external:
        sgr = ANSI_EXTERNAL_ON
        base_code = "2;3"
    elif is_done:
        sgr = ANSI_DONE_ON
        base_code = "2;90"
    elif is_dimmed:
        sgr = ANSI_DIM_ON
        base_code = "2"
    else:
        out = _colorize_closed_badges(text, base_sgr="")
        return _highlight_search_matches(out, search_pat, use_color=active_color)
    out = _style_ansi_lines(_colorize_closed_badges(text, base_sgr=base_code), sgr)
    return _highlight_search_matches(out, search_pat, use_color=active_color)

def _display_width(text: str) -> int:
    return sum(_char_display_width(ch) for ch in _strip_ansi(text))

def _pad_display(text: str, width: int) -> str:
    cur = _display_width(text)
    if cur >= width:
        return text
    return text + (" " * (width - cur))

def _split_word_by_display_width(word: str, max_cols: int) -> list[str]:
    if max_cols <= 0 or _display_width(word) <= max_cols:
        return [word]
    chunks: list[str] = []
    cur: list[str] = []
    cur_w = 0
    for ch in word:
        cw = _char_display_width(ch)
        if cur and cur_w + cw > max_cols:
            chunks.append("".join(cur))
            cur = [ch]
            cur_w = cw
        else:
            cur.append(ch)
            cur_w += cw
    if cur:
        chunks.append("".join(cur))
    return chunks

def _wrap_display_lines(text: str, first_width: int, next_width: int) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    cur_parts: list[str] = []
    cur_w = 0
    pending_ws = ""
    budget = max(1, first_width)
    next_budget = max(1, next_width)

    for tok in re.findall(r"\S+|\s+", text):
        if tok.isspace():
            if cur_parts:
                pending_ws += tok
            continue
        ws_w = _display_width(pending_ws)
        tok_w = _display_width(tok)
        if cur_parts and cur_w + ws_w + tok_w <= budget:
            cur_parts.append(pending_ws)
            cur_parts.append(tok)
            cur_w += ws_w + tok_w
            pending_ws = ""
            continue
        if cur_parts:
            lines.append("".join(cur_parts))
            cur_parts = []
            cur_w = 0
            pending_ws = ""
            budget = next_budget
        if not lines and budget < next_budget and tok_w > budget:
            lines.append("")
            budget = next_budget
        if tok_w <= budget:
            cur_parts.append(tok)
            cur_w = tok_w
        else:
            chunks = _split_word_by_display_width(tok, budget)
            first_chunk = chunks[0]
            rest_text = tok[len(first_chunk):]
            if not rest_text:
                cur_parts.append(first_chunk)
                cur_w = _display_width(first_chunk)
            else:
                lines.append(first_chunk)
                budget = next_budget
                rem_chunks = _split_word_by_display_width(rest_text, budget)
                for ch_piece in rem_chunks[:-1]:
                    lines.append(ch_piece)
                cur_parts = [rem_chunks[-1]]
                cur_w = _display_width(rem_chunks[-1])

    if cur_parts:
        lines.append("".join(cur_parts))
    return lines

def _wrap_table_row(
    prefix: str,
    description: str,
    term_width: int | None = None,
    cont_prefix: str | None = None,
) -> str:
    if not description:
        return prefix
    width = _get_terminal_columns() if term_width is None else term_width
    prefix_w = _display_width(prefix)
    avail_first = width - prefix_w
    base_cont = cont_prefix if cont_prefix is not None else ""
    base_cont_w = _display_width(base_cont)
    if avail_first >= MIN_TABLE_DESC_COLS:
        cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        wrapped = _wrap_display_lines(description, avail_first, avail_cont)
    else:
        target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
        cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        if avail_first <= 0:
            wrapped = _wrap_display_lines(description, avail_cont, avail_cont)
            return "\n".join([prefix.rstrip(), *(f"{cont_indent}{line}" for line in wrapped)])
        wrapped = _wrap_display_lines(description, avail_first, avail_cont)
    if not wrapped:
        return prefix.rstrip()
    out_lines: list[str] = []
    if wrapped[0]:
        out_lines.append(f"{prefix}{wrapped[0]}")
    else:
        out_lines.append(prefix.rstrip())
    for cont in wrapped[1:]:
        out_lines.append(f"{cont_indent}{cont}")
    return "\n".join(out_lines)

def _compute_capped_col_width(widths: list[int], max_cap: int = ID_COL_MAX_WIDTH) -> int:
    vals = sorted(w for w in widths if w > 0)
    if not vals:
        return 0
    max_w = vals[-1]
    if len(vals) >= 3:
        main_idx = min(len(vals) - 1, max(0, int(0.8 * (len(vals) - 1))))
        base = vals[main_idx]
        cutoff = max(16, base + 8, int(base * 1.6))
        if max_w > cutoff:
            non_outliers = [w for w in vals if w <= cutoff]
            if non_outliers:
                target = max(non_outliers[-1], ID_COL_OUTLIER_WRAP_MIN)
                return min(max_cap, target)
    return min(max_cap, max_w)

def _compute_status_col_width(badges: list[str], max_cap: int = STATUS_COL_MAX_WIDTH) -> int:
    if not badges:
        return 0
    return min(max_cap, max(_display_width(b) for b in badges))

def _wrap_id_cell(text: str, max_width: int) -> list[str]:
    if max_width <= 0 or _display_width(text) <= max_width:
        return [text]
    colon_idx = text.rfind(":")
    if colon_idx != -1:
        left = text[:colon_idx + 1]
        right = text[colon_idx + 1:]
        left_chunks = _split_word_by_display_width(left, max_width)
        if right:
            if left_chunks and _display_width(left_chunks[-1]) + _display_width(right) <= max_width:
                left_chunks[-1] = left_chunks[-1] + right
            else:
                left_chunks.extend(_split_word_by_display_width(right, max_width))
        return left_chunks
    return _split_word_by_display_width(text, max_width)

def _format_wrapped_table_row(
    lead_cell: str,
    lead_col_width: int,
    other_cells: list[tuple[str, int]],
    description: str,
    term_width: int | None = None,
    left_indent: str = "",
    cont_prefix: str | None = None,
    wrap_lead: bool = True,
) -> tuple[str, str, list[int]]:
    lead_lines = _wrap_id_cell(lead_cell, lead_col_width) if wrap_lead else [lead_cell]
    lead_cell_w = max(lead_col_width, _display_width(lead_lines[0]))
    cell_parts = [_pad_display(lead_lines[0], lead_cell_w)]
    for cell_text, cell_w in other_cells:
        cell_parts.append(_pad_display(cell_text, cell_w))
    line1_prefix = left_indent + "  ".join(cell_parts) + "  "

    if len(lead_lines) == 1:
        rendered = _wrap_table_row(line1_prefix, description, term_width, cont_prefix=cont_prefix)
        out_lines = rendered.split("\n")
        base_cont = cont_prefix if cont_prefix is not None else ""
        base_cont_w = _display_width(base_cont)
        width = _get_terminal_columns() if term_width is None else term_width
        prefix_w = _display_width(line1_prefix)
        avail_first = width - prefix_w
        if avail_first >= MIN_TABLE_DESC_COLS:
            cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        else:
            target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
            cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
        offsets = [len(line1_prefix) if out_lines[0].startswith(line1_prefix) else len(out_lines[0])]
        for ln in out_lines[1:]:
            offsets.append(len(cont_indent) if ln.startswith(cont_indent) else len(ln))
        return rendered, line1_prefix, offsets

    width = _get_terminal_columns() if term_width is None else term_width
    prefix_w = _display_width(line1_prefix)
    avail_first = width - prefix_w
    base_cont = cont_prefix if cont_prefix is not None else left_indent
    base_cont_w = _display_width(base_cont)

    def _merge_columns(target_col_w: int, wrapped_desc: list[str]) -> tuple[str, list[int]]:
        cont_indent = base_cont + (" " * max(0, target_col_w - base_cont_w))
        out_lines: list[str] = []
        offsets: list[int] = []
        if wrapped_desc and wrapped_desc[0]:
            out_lines.append(f"{line1_prefix}{wrapped_desc[0]}")
            offsets.append(len(line1_prefix))
        else:
            l0 = line1_prefix.rstrip()
            out_lines.append(l0)
            offsets.append(len(l0))
        total_lines = max(len(lead_lines), len(wrapped_desc))
        for i in range(1, total_lines):
            lead_i = lead_lines[i] if i < len(lead_lines) else None
            desc_i = wrapped_desc[i] if i < len(wrapped_desc) else None
            if lead_i is not None and desc_i is not None:
                left_part = f"{base_cont}{lead_i}"
                pad = " " * max(1, target_col_w - _display_width(left_part))
                out_lines.append(f"{left_part}{pad}{desc_i}")
                offsets.append(len(left_part) + len(pad))
            elif lead_i is not None:
                ln = f"{base_cont}{lead_i}".rstrip()
                out_lines.append(ln)
                offsets.append(len(ln))
            elif desc_i is not None:
                out_lines.append(f"{cont_indent}{desc_i}")
                offsets.append(len(cont_indent))
        return "\n".join(out_lines), offsets

    if avail_first >= MIN_TABLE_DESC_COLS:
        cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        wrapped_desc = _wrap_display_lines(description, avail_first, avail_cont) if description else []
        rendered, offsets = _merge_columns(prefix_w, wrapped_desc)
        return rendered, line1_prefix, offsets

    min_lead_cont_w = base_cont_w + lead_cell_w + 2
    if avail_first > 0 and width - min_lead_cont_w >= 10:
        target_cont_w = max(COMPACT_CONTINUATION_INDENT, min_lead_cont_w)
        avail_cont = max(1, width - target_cont_w)
        wrapped_desc = _wrap_display_lines(description, avail_first, avail_cont) if description else []
        rendered, offsets = _merge_columns(target_cont_w, wrapped_desc)
        return rendered, line1_prefix, offsets

    target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
    cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
    avail_cont = max(1, width - _display_width(cont_indent))
    wrapped_desc = _wrap_display_lines(description, avail_cont, avail_cont) if description else []
    out_lines = [line1_prefix.rstrip()]
    offsets = [len(out_lines[0])]
    for lead_i in lead_lines[1:]:
        ln = f"{base_cont}{lead_i}".rstrip()
        out_lines.append(ln)
        offsets.append(len(ln))
    for desc_i in wrapped_desc:
        out_lines.append(f"{cont_indent}{desc_i}")
        offsets.append(len(cont_indent))
    return "\n".join(out_lines), line1_prefix, offsets

@_discovery_scoped
def cmd_list(
    base_dir: Path,
    filt: str | None = None,
    limit: int | None = None,
    full: bool = False,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    ready: bool = False,
    targets: list[tuple[Path, str]] | None = None,
    focus: list[tuple[Path, str]] | None = None,
    search: str | None = None,
    focused: bool = False,
    project_label: str | None = None,
) -> int:
    mode = (filt or "active").strip().lower()
    tasks = collect_all_tasks(base_dir)
    if _ACTIVE_DISCOVERY is not None:
        _ACTIVE_DISCOVERY.task_maps.setdefault(
            base_dir.resolve(),
            {str(t["id"]).upper(): t for t in tasks},
        )
    act_fname, arch_fname = task_filenames_for_dir(base_dir)
    active_tasks = _order_active_tasks_for_list(
        [t for t in tasks if t["file"] == act_fname],
        base_dir=base_dir,
    )
    arch_tasks = [t for t in tasks if t["file"] == arch_fname]
    if mode in ("active", "open"):
        shown = active_tasks
    elif mode == "archive":
        shown = arch_tasks
    elif mode == "all":
        shown = active_tasks + arch_tasks
    elif mode.upper() in VALID_STATUSES:
        st_up = mode.upper()
        if st_up in ("DONE", "CANCELED"):
            shown = [t for t in arch_tasks if t["status"] == st_up]
        else:
            shown = [t for t in active_tasks if t["status"] == st_up]
    else:
        raise SystemExit(f"{prog_name()}: unknown list filter {filt!r}; expected active, archive, all, or a status name")

    status_set: frozenset[str] | None = None
    status_label: str | None = None
    if isinstance(status, (set, frozenset)):
        status_set = frozenset(s.strip().upper() for s in status if s.strip())
        status_label = ",".join(sorted(status_set))
        if filt is None:
            has_arch_st = bool(status_set & {"DONE", "CANCELED"})
            has_act_st = bool(status_set & set(ACTIVE_STATUS_ORDER))
            if has_arch_st and has_act_st:
                shown = active_tasks + arch_tasks
            elif has_arch_st:
                shown = arch_tasks
    elif isinstance(status, str) and status.strip():
        st_w = status.strip().upper()
        status_label = st_w
        if st_w == "ALL":
            if filt is None:
                shown = active_tasks + arch_tasks
        elif st_w in ("ACTIVE", "OPEN"):
            shown = [t for t in shown if t["file"] == act_fname]
        elif st_w == "ARCHIVE":
            if filt is None:
                shown = arch_tasks
            else:
                shown = [t for t in shown if t["file"] == arch_fname]
        else:
            status_set = frozenset({st_w})
            if filt is None and st_w in ("DONE", "CANCELED"):
                shown = arch_tasks

    dep_cache: dict[tuple[str, str], tuple[bool, str]] = {}

    def _dep_info(t: dict[str, object]) -> tuple[bool, str]:
        key = (str(t["file"]), str(t["id"]).upper())
        if key not in dep_cache:
            dep_cache[key] = _task_dependency_info(base_dir, t)
        return dep_cache[key]

    b_res = base_dir.resolve()
    focus_set, focus_unscoped = _normalize_target_refs(base_dir, focus)
    has_focus_filter = bool(focus_set or focus_unscoped)
    target_set, unscoped_ids = _normalize_target_refs(base_dir, targets)
    has_target_filter = bool(target_set or unscoped_ids)
    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None

    def _item_matches(t: dict[str, object]) -> bool:
        tid_up = str(t["id"]).upper()
        st_up = str(t["status"]).upper()
        if status_set is not None and st_up not in status_set:
            return False
        if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
            return False
        if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _dep_info(t)[0]):
            return False
        if has_focus_filter and not ((b_res, tid_up) in focus_set or tid_up in focus_unscoped):
            return False
        if has_target_filter and not ((b_res, tid_up) in target_set or tid_up in unscoped_ids):
            return False
        if search_pat is not None and not task_matches_pattern(t, search_pat, base_dir, project_label=project_label):
            return False
        return True

    has_any_filter = bool(
        status_set is not None
        or wanted_prefix is not None
        or ready
        or has_focus_filter
        or has_target_filter
        or search_pat is not None
    )

    if not focused:
        shown = [t for t in shown if _item_matches(t)]

    if limit is not None:
        shown = shown[:limit]

    if not shown:
        notes: list[str] = []
        if wanted_prefix is not None:
            notes.append(f"prefix={wanted_prefix}")
        if status_label is not None:
            notes.append(f"status={status_label}")
        if ready:
            notes.append("ready")
        if search is not None:
            notes.append(f"search={search!r}")
        extra = f", {', '.join(notes)}" if notes else ""
        sys.stdout.write(f"No matching tasks ({mode}{extra}) in {base_dir}\n")
    elif full:
        use_color = _use_ansi_color()
        sections: list[str] = []
        for t in shown:
            sec_txt = str(t["section"]).rstrip()
            is_match = _item_matches(t) if has_any_filter else True
            if search_pat is not None and is_match:
                sec_txt = _highlight_search_matches(sec_txt, search_pat, use_color=use_color)
            if focused and has_any_filter and not is_match and use_color:
                sec_txt = _style_ansi_lines(sec_txt, ANSI_DIM_ON)
            sections.append(sec_txt)
        sys.stdout.write("\n\n".join(sections) + "\n")
    else:
        term_width = _get_terminal_columns()
        use_color = _use_ansi_color()
        list_rows: list[tuple[dict[str, object], str, str, str]] = []
        for t in shown:
            is_blocked, dep_suffix = _dep_info(t)
            st_str = str(t["status"])
            emoji = "⏳" if (st_str in ("WIP", "NEXT") and is_blocked) else str(t["emoji"])
            badge = f"{emoji} {st_str}"
            loc = str(t["file"])
            list_rows.append((t, badge, dep_suffix, loc))
        id_w = _compute_capped_col_width([_display_width(str(t["id"])) for t, _, _, _ in list_rows])
        badge_w = _compute_status_col_width([badge for _, badge, _, _ in list_rows])
        loc_w = max((_display_width(loc) for _, _, _, loc in list_rows), default=0)
        for t, badge, dep_suffix, loc in list_rows:
            st_str = str(t["status"])
            desc = f"{t['title']}{dep_suffix}"
            rendered_body, _, _ = _format_wrapped_table_row(
                lead_cell=str(t["id"]),
                lead_col_width=id_w,
                other_cells=[(badge, badge_w), (loc, loc_w)],
                description=desc,
                term_width=term_width,
                left_indent="",
            )
            rendered = rendered_body + "\n"
            is_match = _item_matches(t) if has_any_filter else True
            is_dimmed = bool(focused and has_any_filter and not is_match)
            sys.stdout.write(
                _style_task_row(
                    rendered,
                    is_dimmed=is_dimmed,
                    is_done=(st_str == "DONE"),
                    is_canceled=(st_str == "CANCELED"),
                    search_pat=(search_pat if is_match else None),
                    use_color=use_color,
                )
            )
    return 0

@_discovery_scoped
def cmd_projects(base_dir: Path, explicit_dir: str | None = None) -> int:
    b_res = base_dir.resolve()
    if has_todo_projects_config(b_res, explicit_dir=explicit_dir):
        ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
        ws_res = ws_root.resolve()
        projects = resolve_workspace_chain_projects(b_res, ws_res)
        header_root = ws_root
    else:
        projects = [(b_res.name, b_res)] if is_todo_project(b_res) else []
        header_root = b_res
    if not projects:
        sys.stdout.write(f"No todo projects found under {header_root}\n")
        return 0
    sys.stdout.write(f"Workspace: {header_root} ({len(projects)} project(s))\n")
    term_width = _get_terminal_columns()
    for name, proj_dir in projects:
        p_res = proj_dir.resolve()
        act_p = active_task_path(p_res)
        active = parse_tasks_in_text(read_if_exists(act_p), act_p.name)
        counts: dict[str, int] = {}
        for t in active:
            st = str(t["status"])
            counts[st] = counts.get(st, 0) + 1
        highlights = [f"{st}: {counts[st]}" for st in ("WIP", "NEXT", "QUESTION") if counts.get(st)]
        base_prefix = f"  {_pad_display(name, 26)}  {len(active):>3} open"
        details = f"({', '.join(highlights)})  {p_res}" if highlights else str(p_res)
        sys.stdout.write(
            _wrap_table_row(f"{base_prefix} ", details, term_width) + "\n"
        )
    return 0

@_discovery_scoped
def cmd_workspace_summary(
    base_dir: Path,
    full: bool = False,
    explicit_dir: str | None = None,
    project_filters: set[Path] | None = None,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    ready: bool = False,
    search: str | None = None,
    focused: bool = False,
    archive: bool = False,
    include_done: bool = False,
    targets: list[tuple[Path, str]] | None = None,
    limit: int | None = None,
) -> int:
    b_res = base_dir.resolve()
    require_todo_projects_config(b_res, "--overview", explicit_dir=explicit_dir)
    workspace_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    projects = resolve_workspace_chain_projects(b_res, workspace_root)
    if not projects:
        sys.stdout.write(f"No todo projects found under {workspace_root}\n")
        return 0

    status_set: frozenset[str] | None = None
    if isinstance(status, (set, frozenset)) and status:
        status_set = frozenset(s.strip().upper() for s in status if s.strip())
    elif isinstance(status, str) and status.strip() and status.strip().upper() not in ("ACTIVE", "OPEN", "ALL", "ARCHIVE"):
        status_set = frozenset({status.strip().upper()})

    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None
    proj_set = {p.resolve() for p in project_filters} if project_filters else None
    target_set, unscoped_ids = _normalize_target_refs(b_res, targets, explicit_dir=explicit_dir)
    has_target_filter = bool(target_set or unscoped_ids)
    has_filter = bool(
        proj_set is not None
        or status_set is not None
        or wanted_prefix is not None
        or ready
        or search_pat is not None
        or has_target_filter
        or archive
        or include_done
        or limit is not None
    )

    total_open = 0
    empty_projects: list[str] = []
    blocks: list[str] = []
    use_color = _use_ansi_color()
    rem_limit = limit
    any_search_match = False

    only_arch_st = bool(status_set and status_set <= {"DONE", "CANCELED"})
    has_arch_st = bool(status_set and (status_set & {"DONE", "CANCELED"}))

    for name, proj_dir in projects:
        p_res = proj_dir.resolve()
        if not focused and proj_set is not None and p_res not in proj_set:
            continue
        p_act, p_arch = task_file_pair_for_dir(proj_dir)
        active = parse_tasks_in_text(read_if_exists(p_act), p_act.name)
        arch = parse_tasks_in_text(read_if_exists(p_arch), p_arch.name)
        if archive or only_arch_st:
            pool = arch
        elif include_done or has_arch_st:
            ordered_act = [
                t for _, t in sorted(
                    enumerate(active),
                    key=lambda iv: (ACTIVE_STATUS_ORDER.get(str(iv[1]["status"]), 99), iv[0]),
                )
            ]
            pool = ordered_act + arch
        else:
            pool = [
                t for _, t in sorted(
                    enumerate(active),
                    key=lambda iv: (ACTIVE_STATUS_ORDER.get(str(iv[1]["status"]), 99), iv[0]),
                )
            ]
        if not pool:
            empty_projects.append(name)
            continue

        def _matches_ws(t: dict[str, object]) -> bool:
            tid_up = str(t["id"]).upper()
            st_up = str(t["status"]).upper()
            if proj_set is not None and p_res not in proj_set:
                return False
            if status_set is not None and st_up not in status_set:
                return False
            if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
                return False
            if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _is_task_blocked(proj_dir, t)):
                return False
            if has_target_filter and not ((p_res, tid_up) in target_set or tid_up in unscoped_ids):
                return False
            if search_pat is not None and not task_matches_pattern(t, search_pat, proj_dir, project_label=name):
                return False
            return True

        matched_tasks = [t for t in pool if _matches_ws(t)]
        if matched_tasks:
            any_search_match = True
        shown_tasks = pool if (focused or not has_filter) else matched_tasks
        if rem_limit is not None:
            if rem_limit <= 0:
                break
            shown_tasks = shown_tasks[:rem_limit]
            rem_limit -= len(shown_tasks)
        if not shown_tasks:
            if not has_filter:
                empty_projects.append(name)
            continue
        total_open += len(active)
        has_expanded = any(str(t["status"]) in ("WIP", "NEXT", "QUESTION") for t in shown_tasks)
        rendered: list[str] = []
        for idx, t in enumerate(shown_tasks):
            is_m = _matches_ws(t) if has_filter else True
            txt = _format_task_for_summary(
                t,
                full=(full or (not has_expanded and idx == 0)),
                base_dir=proj_dir,
                proj_prefix=name,
                context_dir=b_res,
                explicit_dir=explicit_dir,
            )
            if search_pat is not None and is_m:
                txt = _highlight_search_matches(txt, search_pat, use_color=use_color)
            if focused and has_filter and not is_m and use_color:
                txt = _style_ansi_lines(txt, ANSI_EXTERNAL_ON if (proj_set and p_res not in proj_set) else ANSI_DIM_ON)
            rendered.append(txt)
        hdr = f"## {name} ({len(active)} open)"
        if focused and has_filter and proj_set and p_res not in proj_set and use_color:
            hdr = _style_ansi_lines(hdr, ANSI_EXTERNAL_ON)
        blocks.append(f"{hdr}\n\n" + "\n\n".join(rendered))

    if search_pat is not None and not any_search_match:
        sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
        return 1

    if blocks:
        sys.stdout.write("\n\n".join(blocks) + "\n\n")
    else:
        sys.stdout.write("*(No open tasks across workspace projects)*\n\n")
    sys.stdout.write("---\n")
    sys.stdout.write(f"Workspace: {workspace_root} · Projects: {len(projects)} · Open tasks: {total_open}\n")
    if empty_projects:
        sys.stdout.write(f"No open tasks: {', '.join(empty_projects)}\n")
    return 0

@_discovery_scoped
def cmd_workspace_list(
    base_dir: Path,
    filt: str | None = None,
    limit: int | None = None,
    full: bool = False,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    ready: bool = False,
    targets: list[tuple[Path, str]] | None = None,
    focus: list[tuple[Path, str]] | None = None,
    search: str | None = None,
    focused: bool = False,
    project_filters: set[Path] | None = None,
    explicit_dir: str | None = None,
) -> int:
    b_res = base_dir.resolve()
    require_todo_projects_config(b_res, "--list", explicit_dir=explicit_dir)
    workspace_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    projects = resolve_workspace_chain_projects(b_res, workspace_root)
    if not projects:
        sys.stdout.write(f"No todo projects found under {workspace_root}\n")
        return 0
    mode = (filt or "active").strip().lower()
    if mode not in ("active", "open", "archive", "all") and mode.upper() not in VALID_STATUSES:
        raise SystemExit(f"{prog_name()}: unknown list filter {filt!r}; expected active, archive, all, or a status name")
    effective_mode = mode
    status_set: frozenset[str] | None = None
    status_label: str | None = None
    if isinstance(status, (set, frozenset)):
        status_set = frozenset(s.strip().upper() for s in status if s.strip())
        status_label = ",".join(sorted(status_set))
        if filt is None:
            has_arch_st = bool(status_set & {"DONE", "CANCELED"})
            has_act_st = bool(status_set & set(ACTIVE_STATUS_ORDER))
            if has_arch_st and has_act_st:
                effective_mode = "all"
            elif has_arch_st:
                effective_mode = "archive"
    elif isinstance(status, str) and status.strip():
        st_m = status.strip().upper()
        status_label = st_m
        if filt is None:
            if st_m == "ALL":
                effective_mode = "all"
            elif st_m in ("ARCHIVE", "DONE", "CANCELED"):
                effective_mode = st_m.lower()
        if st_m not in ("ALL", "ACTIVE", "OPEN", "ARCHIVE"):
            status_set = frozenset({st_m})

    items: list[tuple[str, Path, dict[str, object]]] = []
    for name, proj_dir in projects:
        p_act_name, p_arch_name = task_filenames_for_dir(proj_dir)
        tasks = collect_all_tasks(proj_dir)
        active = _order_active_tasks_for_list(
            [t for t in tasks if t["file"] == p_act_name],
            base_dir=proj_dir,
        )
        arch = [t for t in tasks if t["file"] == p_arch_name]
        if effective_mode in ("active", "open"):
            matched = active
        elif effective_mode == "archive":
            matched = arch
        elif effective_mode == "all":
            matched = active + arch
        else:
            st_up = effective_mode.upper()
            matched = [t for t in (arch if st_up in ("DONE", "CANCELED") else active) if t["status"] == st_up]
        for t in matched:
            items.append((name, proj_dir, t))

    dep_cache: dict[tuple[Path, str, str], tuple[bool, str]] = {}

    def _ws_dep_info(proj_dir: Path, t: dict[str, object]) -> tuple[bool, str]:
        key = (proj_dir, str(t["file"]), str(t["id"]).upper())
        if key not in dep_cache:
            dep_cache[key] = _task_dependency_info(proj_dir, t, context_dir=b_res)
        return dep_cache[key]

    focus_set, focus_unscoped = _normalize_target_refs(b_res, focus, explicit_dir=explicit_dir)
    has_focus_filter = bool(focus_set or focus_unscoped)
    target_set, unscoped_ids = _normalize_target_refs(b_res, targets, explicit_dir=explicit_dir)
    has_target_filter = bool(target_set or unscoped_ids)
    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None
    proj_filter_set = {p.resolve() for p in project_filters} if project_filters else None

    def _ws_item_matches(name: str, proj_dir: Path, t: dict[str, object]) -> bool:
        p_res = proj_dir.resolve()
        tid_up = str(t["id"]).upper()
        st_up = str(t["status"]).upper()
        if proj_filter_set is not None and p_res not in proj_filter_set:
            return False
        if status_set is not None and st_up not in status_set:
            return False
        if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
            return False
        if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _ws_dep_info(proj_dir, t)[0]):
            return False
        if has_focus_filter and not ((p_res, tid_up) in focus_set or tid_up in focus_unscoped):
            return False
        if has_target_filter and not ((p_res, tid_up) in target_set or tid_up in unscoped_ids):
            return False
        if search_pat is not None and not task_matches_pattern(t, search_pat, proj_dir, project_label=name):
            return False
        return True

    has_any_filter = bool(
        proj_filter_set is not None
        or status_set is not None
        or wanted_prefix is not None
        or ready
        or has_focus_filter
        or has_target_filter
        or search_pat is not None
    )

    if not focused:
        items = [(name, proj_dir, t) for name, proj_dir, t in items if _ws_item_matches(name, proj_dir, t)]

    if limit is not None:
        items = items[:limit]
    if not items:
        notes: list[str] = []
        if wanted_prefix is not None:
            notes.append(f"prefix={wanted_prefix}")
        if status_label is not None:
            notes.append(f"status={status_label}")
        if ready:
            notes.append("ready")
        if search is not None:
            notes.append(f"search={search!r}")
        extra = f", {', '.join(notes)}" if notes else ""
        sys.stdout.write(f"No matching tasks ({mode}{extra}) across workspace {workspace_root}\n")
        return 0
    if full:
        use_color = _use_ansi_color()
        sections: list[str] = []
        for name, proj_dir, t in items:
            lines = str(t["section"]).rstrip().splitlines()
            tid = str(t["id"])
            lines[0] = lines[0].replace(f"] {tid}:", f"] {name}:{tid}:", 1)
            sec_txt = "\n".join(lines)
            is_match = _ws_item_matches(name, proj_dir, t) if has_any_filter else True
            if search_pat is not None and is_match:
                sec_txt = _highlight_search_matches(sec_txt, search_pat, use_color=use_color)
            if focused and has_any_filter and not is_match and use_color:
                sec_txt = _style_ansi_lines(sec_txt, ANSI_EXTERNAL_ON if proj_filter_set else ANSI_DIM_ON)
            sections.append(sec_txt)
        sys.stdout.write("\n\n".join(sections) + "\n")
        return 0
    term_width = _get_terminal_columns()
    use_color = _use_ansi_color()
    ws_rows: list[tuple[str, Path, dict[str, object], str, str, str]] = []
    for name, proj_dir, t in items:
        is_blocked, dep_suffix = _ws_dep_info(proj_dir, t)
        st_str = str(t["status"])
        ref = f"{name}:{t['id']}"
        emoji = "⏳" if (st_str in ("WIP", "NEXT") and is_blocked) else str(t["emoji"])
        badge = f"{emoji} {st_str}"
        ws_rows.append((name, proj_dir, t, ref, badge, dep_suffix))
    ref_w = _compute_capped_col_width([_display_width(ref) for _, _, _, ref, _, _ in ws_rows])
    badge_w = _compute_status_col_width([badge for _, _, _, _, badge, _ in ws_rows])
    for name, proj_dir, t, ref, badge, dep_suffix in ws_rows:
        st_str = str(t["status"])
        p_res = proj_dir.resolve()
        desc = f"{t['title']}{dep_suffix}"
        rendered_body, _, _ = _format_wrapped_table_row(
            lead_cell=ref,
            lead_col_width=ref_w,
            other_cells=[(badge, badge_w)],
            description=desc,
            term_width=term_width,
            left_indent="",
        )
        rendered = rendered_body + "\n"
        is_match = _ws_item_matches(name, proj_dir, t) if has_any_filter else True
        is_ext_dim = bool(focused and has_any_filter and not is_match and proj_filter_set and p_res not in proj_filter_set)
        is_dimmed = bool(focused and has_any_filter and not is_match and not is_ext_dim)
        sys.stdout.write(
            _style_task_row(
                rendered,
                is_external=is_ext_dim,
                is_dimmed=is_dimmed,
                is_done=(st_str == "DONE"),
                is_canceled=(st_str == "CANCELED"),
                search_pat=(search_pat if is_match else None),
                use_color=use_color,
            )
        )
    return 0

@_discovery_scoped
def cmd_workspace_check(base_dir: Path, explicit_dir: str | None = None) -> int:
    b_res = base_dir.resolve()
    require_todo_projects_config(b_res, "--check", explicit_dir=explicit_dir)
    workspace_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    projects = resolve_workspace_chain_projects(b_res, workspace_root)
    if not projects:
        sys.stdout.write(f"No todo projects found under {workspace_root}\n")
        return 0
    total_tasks = 0
    had_error = False
    for name, proj_dir in projects:
        proj_explicit = explicit_dir if proj_dir.resolve() == b_res else str(proj_dir)
        errors, count = validate_all(proj_dir, explicit_dir=proj_explicit)
        total_tasks += count
        if errors:
            had_error = True
            for e in errors:
                sys.stderr.write(f"ERROR [{name}]: {e}\n")
    if had_error:
        return 1
    sys.stdout.write(f"{prog_name()}: OK ({total_tasks} task(s) verified across {len(projects)} project(s))\n")
    return 0

def _format_next_id_ref(
    node_key: tuple[Path, str],
    base_dir: Path,
    ws_root: Path,
) -> str:
    b_res = base_dir.resolve()
    ndir, ntid = node_key
    if is_todo_project(b_res) and ndir == b_res:
        return ntid
    return f"{project_display_name(ndir, ws_root.resolve(), b_res)}:{ntid}"

@_discovery_scoped
def resolve_top_task_id(
    base_dir: Path,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    explicit_dir: str | None = None,
    project_filters: set[Path] | None = None,
    search: str | None = None,
    include_hold: bool = False,
) -> str | None:
    b_res = base_dir.resolve()
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    ws_res = ws_root.resolve()
    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    b_act = active_task_path(b_res)
    if is_orch:
        if not read_configured_todo_projects(b_res, ws_res, include_env=True) and not b_act.is_file():
            return None
    elif not b_act.is_file():
        return None

    dag = build_execution_chain_dag(
        base_dir,
        explicit_dir=explicit_dir,
        include_done=False,
    )
    if dag["syntax_errors"] or dag["cycle"]:
        return None
    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    eff_include_hold = include_hold
    if isinstance(status, (set, frozenset)):
        st_set = frozenset(s.strip().upper() for s in status if s.strip())
        if "HOLD" in st_set:
            eff_include_hold = True
        wanted_statuses = st_set
    elif isinstance(status, str) and status.strip():
        st_up = status.strip().upper()
        wanted_statuses = (
            frozenset(s for s in ACTIVE_STATUS_ORDER if s not in SATISFIED_STATUSES)
            if st_up in ("ACTIVE", "ALL")
            else frozenset({st_up})
        )
        if st_up == "HOLD":
            eff_include_hold = True
    else:
        wanted_statuses = frozenset({"WIP", "REVIEW", "NEXT"})

    plan = plan_execution_chains(
        dag,
        include_hold=eff_include_hold,
        ready_only=True,
    )
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    target_project: Path | None = dag.get("target_project")  # type: ignore[assignment]
    ready_tasks: list[tuple[Path, str]] = plan["ready_tasks"]  # type: ignore[assignment]
    proj_set = {p.resolve() for p in project_filters} if project_filters else None
    search_pat = compile_search_pattern(search) if search is not None else None

    def _pick_ready(restrict_target: bool) -> str | None:
        for u in ready_tasks:
            if restrict_target and target_project is not None and u[0] != target_project:
                continue
            if proj_set is not None and u[0].resolve() not in proj_set:
                continue
            nd = nodes[u]
            if not nd.get("exists"):
                continue
            if str(nd["status"]) not in wanted_statuses:
                continue
            if wanted_prefix is not None and not _task_matches_prefix(nd, wanted_prefix):
                continue
            if search_pat is not None:
                plabel = project_display_name(u[0], ws_res, b_res)
                if not task_matches_pattern(nd, search_pat, u[0], project_label=plabel):
                    continue
            return _format_next_id_ref(u, b_res, ws_res)
        return None

    picked = _pick_ready(restrict_target=True)
    if picked is None and is_standalone_file_mode() and target_project is not None:
        picked = _pick_ready(restrict_target=False)
    return picked

@_discovery_scoped
def cmd_next_id(
    base_dir: Path,
    target_dir: Path | None = None,
    task_id: str | None = None,
    explicit_dir: str | None = None,
    prefix: str | None = None,
    status: str | frozenset[str] | None = None,
    project_filters: set[Path] | None = None,
    search: str | None = None,
    include_hold: bool = False,
    show_card: bool = False,
) -> int:
    notes: list[str] = []
    if prefix is not None:
        notes.append(f"prefix={prefix.strip().upper()}")
    if isinstance(status, (set, frozenset)) and status:
        notes.append(f"status={','.join(sorted(status))}")
    elif isinstance(status, str) and status.strip():
        notes.append(f"status={status.strip().upper()}")
    if search is not None:
        notes.append(f"search={search!r}")
    filter_note = f" ({', '.join(notes)})" if notes else ""
    if task_id is None:
        tid_ref = resolve_top_task_id(
            base_dir,
            prefix=prefix,
            status=status,
            explicit_dir=explicit_dir,
            project_filters=project_filters,
            search=search,
            include_hold=include_hold,
        )
        if not tid_ref:
            if isinstance(status, (set, frozenset)) and status:
                st_label = "/".join(sorted(status))
            elif isinstance(status, str) and status.strip():
                st_label = status.strip().upper()
            else:
                st_label = "WIP, REVIEW, or NEXT"
            sys.stderr.write(
                f"{prog_name()}: no active {st_label} task{filter_note} found in {active_task_filename(base_dir)} under {base_dir}\n"
            )
            return 1
        if show_card:
            r_dir, r_tid = resolve_project_task_ref(base_dir, tid_ref, explicit_dir=explicit_dir)
            b_res_c = base_dir.resolve()
            ws_res_c = _workspace_root_cached(b_res_c, explicit_dir=explicit_dir).resolve()
            plabel_c = project_display_name(r_dir.resolve(), ws_res_c, b_res_c)
            return cmd_show(
                r_dir,
                r_tid,
                search=search,
                project_label=plabel_c,
                context_dir=b_res_c,
                explicit_dir=explicit_dir,
            )
        sys.stdout.write(f"{tid_ref}\n")
        return 0

    b_res = base_dir.resolve()
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    ws_res = ws_root.resolve()
    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    tdir = (target_dir or base_dir).resolve()
    tid_norm = task_id.strip().upper()
    eff_hold = include_hold or (
        (isinstance(status, str) and status.strip().upper() == "HOLD")
        or (isinstance(status, (set, frozenset)) and "HOLD" in status)
    )

    chain_dag = build_execution_chain_dag(
        base_dir,
        explicit_dir=explicit_dir,
        include_done=False,
    )
    ready_order: dict[tuple[Path, str], int] = {}
    if not chain_dag["syntax_errors"] and not chain_dag["cycle"]:
        c_plan = plan_execution_chains(
            chain_dag,
            include_hold=eff_hold,
            ready_only=True,
        )
        c_ready: list[tuple[Path, str]] = c_plan["ready_tasks"]  # type: ignore[assignment]
        ready_order = {u: idx for idx, u in enumerate(c_ready)}
        if is_orch and (target_dir is None or tdir == b_res):
            c_nodes: dict[tuple[Path, str], dict[str, object]] = chain_dag["nodes"]  # type: ignore[assignment]
            if not c_nodes.get((tdir, tid_norm), {}).get("exists"):
                c_active: list[tuple[Path, str]] = c_plan["active_nodes"]  # type: ignore[assignment]
                matched = [u for u in c_active if u[1] == tid_norm and c_nodes.get(u, {}).get("exists")]
                if not matched:
                    matched = [u for u in c_nodes if u[1] == tid_norm and c_nodes[u].get("exists")]
                if matched:
                    tdir = matched[0][0]

    dag = build_dependency_dag(
        base_dir,
        tdir,
        tid_norm,
        explicit_dir=explicit_dir,
        stop_at_done=True,
    )
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["prereqs"]  # type: ignore[assignment]
    topo_order: list[tuple[Path, str]] = dag["topo_order"]  # type: ignore[assignment]
    root_key: tuple[Path, str] = dag["root"]  # type: ignore[assignment]
    root_node = nodes[root_key]
    if not root_node["exists"]:
        sys.stderr.write(f"{prog_name()}: task {root_node['ref']!r} not found in TODO*.md under {tdir}\n")
        return 1
    root_status = str(root_node["status"])
    if root_status in ("DONE", "CANCELED"):
        sys.stderr.write(f"{prog_name()}: task {root_node['ref']} is already closed ([{root_status}])\n")
        return 1
    syntax_errors: list[str] = dag["syntax_errors"]  # type: ignore[assignment]
    if syntax_errors:
        for e in syntax_errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    cycle: list[str] = dag["cycle"]  # type: ignore[assignment]
    if cycle:
        sys.stderr.write(f"{prog_name()}: dependency cycle detected: {' -> '.join(cycle)}\n")
        return 1
    bad_blockers = [
        f"{nodes[u]['ref']} ({nodes[u]['status']})"
        for u in topo_order
        if str(nodes[u]["status"]) in ("MISSING", "CANCELED")
    ]
    if bad_blockers:
        sys.stderr.write(
            f"{prog_name()}: task {root_node['ref']} is blocked by {', '.join(bad_blockers)}\n"
        )
        return 1
    wanted_st_set: frozenset[str] | None = None
    if isinstance(status, (set, frozenset)) and status:
        wanted_st_set = frozenset(s.strip().upper() for s in status if s.strip())
    elif isinstance(status, str) and status.strip():
        st_u = status.strip().upper()
        if st_u not in ("ACTIVE", "ALL"):
            wanted_st_set = frozenset({st_u})
    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    proj_set = {p.resolve() for p in project_filters} if project_filters else None
    search_pat = compile_search_pattern(search) if search is not None else None
    candidates: list[tuple[int, tuple[Path, str]]] = []
    for idx, u in enumerate(topo_order):
        if proj_set is not None and u[0].resolve() not in proj_set:
            continue
        nd = nodes[u]
        st = str(nd["status"])
        if st not in ACTIVE_STATUS_ORDER or st in SATISFIED_STATUSES:
            continue
        if wanted_st_set is not None and st not in wanted_st_set:
            continue
        if wanted_prefix is not None and not _task_matches_prefix(nd, wanted_prefix):
            continue
        if search_pat is not None:
            plabel = project_display_name(u[0], ws_res, b_res)
            if not task_matches_pattern(nd, search_pat, u[0], project_label=plabel):
                continue
        if any(str(nodes[p]["status"]) not in SATISFIED_STATUSES for p in prereqs[u]):
            continue
        candidates.append((idx, u))
    if not candidates:
        sys.stderr.write(
            f"{prog_name()}: no unblocked actionable task{filter_note} found for {root_node['ref']}\n"
        )
        return 1
    fallback_rank = len(ready_order)
    _, best_u = min(
        candidates,
        key=lambda item: (
            ready_order.get(item[1], fallback_rank),
            0 if _is_bug_task_node(nodes, item[1]) else 1,
            ACTIVE_STATUS_ORDER.get(str(nodes[item[1]]["status"]), 99),
            item[0],
        ),
    )
    if show_card:
        plabel_b = project_display_name(best_u[0].resolve(), ws_res, b_res)
        return cmd_show(
            best_u[0],
            best_u[1],
            search=search,
            project_label=plabel_b,
            context_dir=b_res,
            explicit_dir=explicit_dir,
        )
    next_act = _format_next_id_ref(best_u, b_res, ws_res)
    sys.stdout.write(f"{next_act}\n")
    return 0
