from __future__ import annotations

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


def _inject_heading_project_prefix(heading_line: str, proj_prefix: str) -> str:
    m = HEADING_RE.match(heading_line) or COMPACT_ARCHIVE_LINE_RE.match(heading_line)
    if not m:
        return heading_line
    return f"{heading_line[:m.start(3)]}{proj_prefix}:{m.group(3)}{heading_line[m.end(3):]}"


def _format_task_for_summary(
    task: dict[str, object],
    full: bool = False,
    base_dir: Path | None = None,
    proj_prefix: str | None = None,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
    hydrate_archived: bool = False,
) -> str:
    if hydrate_archived and base_dir is not None:
        task = _hydrate_archived_task(base_dir, task, canonicalize_compact=True)
    raw_sec = str(task["section"]).rstrip()
    sec = raw_sec
    tid = str(task["id"])
    if proj_prefix:
        lines = sec.splitlines()
        if lines:
            lines[0] = _inject_heading_project_prefix(lines[0], proj_prefix)
            sec = "\n".join(lines)
    footer_lines: list[str] = []
    if base_dir is not None:
        dep_line = format_dependency_summary(base_dir, raw_sec, explicit_dir=explicit_dir)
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
    heading, meta_lines, prose_lines = _split_card_parts(sec.splitlines())
    head_block = "\n".join([heading, *meta_lines]) if meta_lines else heading
    prose_non_empty: list[str] = []
    in_fence = False
    for bline in prose_lines:
        if bline.lstrip().startswith(FENCE):
            in_fence = not in_fence
            prose_non_empty.append(bline)
            continue
        if not in_fence and (DEPENDS_LINE_RE.match(bline) or EMPTY_DEPENDS_LINE_RE.match(bline)):
            continue
        if bline.strip():
            prose_non_empty.append(bline)
    if not prose_non_empty:
        return f"{head_block}\n{footer}" if footer else head_block
    if len(prose_non_empty) == 1:
        out = f"{head_block}\n\n{prose_non_empty[0]}"
        return f"{out}\n{footer}" if footer else out
    ref_cmd = f"{proj_prefix}:{tid}" if proj_prefix else tid
    extra = len(prose_non_empty) - 1
    out = (
        f"{head_block}\n\n{prose_non_empty[0]}\n"
        f"*(+{extra} more line{'s' if extra != 1 else ''} — run `{prog_name()} {ref_cmd}` to view full task)*"
    )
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
    context_dir: Path | None = None,
) -> int:
    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = todo_path.name, arch_path.name
    if not todo_path.is_file() and not (archive and arch_path.is_file()):
        sys.stderr.write(f"{prog_name()}: no {act_fname} found in {base_dir} (run '{prog_name()} --init' to create one)\n")
        return 1
    struct_errs = scan_read_view_task_file_errors(base_dir)
    if struct_errs:
        need_lbl = (
            project_label is not None
            and context_dir is not None
            and _is_external_project_target(base_dir, context_dir)
        )
        err_head = f"ERROR [{project_label}]" if need_lbl else "ERROR"
        for e in struct_errs:
            sys.stderr.write(f"{err_head}: {e}\n")
        return 1
    active_tasks = parse_task_file(todo_path) if todo_path.is_file() else []
    arch_tasks = parse_task_file(arch_path) if arch_path.is_file() else []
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
            sys.stdout.write("\n\n---\n\n".join(rendered) + "\n\n")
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

    if has_target_filter:
        pool = [
            _hydrate_archived_task(base_dir, t, canonicalize_compact=True)
            if ((b_res, str(t["id"]).upper()) in target_set or str(t["id"]).upper() in unscoped_ids)
            else t
            for t in pool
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
                hydrate_archived=(has_target_filter and is_m),
            )
            if search_pat is not None and is_m:
                txt = _highlight_search_matches(txt, search_pat, use_color=use_color)
            if focused and not is_m and use_color:
                txt = _style_ansi_lines(txt, ANSI_DIM_ON)
            blocks.append(txt)
        sys.stdout.write("\n\n---\n\n".join(blocks) + "\n\n")
    else:
        sys.stdout.write(f"*(No open tasks in {act_fname})*\n\n")
    sys.stdout.write("---\n")
    sys.stdout.write(f"IDs in use: {format_ids_summary(top)}\n")
    sys.stdout.write(f"Open in {act_fname}: {len(active_tasks)} task(s) · Archived in {arch_fname}: {len(arch_tasks)} task(s)\n")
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

    ws_struct_errs: list[tuple[str, str]] = []
    for name, proj_dir in projects:
        if not focused and proj_set is not None and proj_dir.resolve() not in proj_set:
            continue
        for e in scan_read_view_task_file_errors(proj_dir):
            ws_struct_errs.append((name, e))
    if ws_struct_errs:
        for name, e in ws_struct_errs:
            sys.stderr.write(f"ERROR [{name}]: {e}\n")
        return 1

    for name, proj_dir in projects:
        p_res = proj_dir.resolve()
        if not focused and proj_set is not None and p_res not in proj_set:
            continue
        p_act, p_arch = task_file_pair_for_dir(proj_dir)
        active = parse_task_file(p_act)
        arch = parse_task_file(p_arch)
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

        if has_target_filter and (proj_set is None or p_res in proj_set):
            pool = [
                _hydrate_archived_task(proj_dir, t, canonicalize_compact=True)
                if ((p_res, str(t["id"]).upper()) in target_set or str(t["id"]).upper() in unscoped_ids)
                else t
                for t in pool
            ]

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
                hydrate_archived=(has_target_filter and is_m),
            )
            if search_pat is not None and is_m:
                txt = _highlight_search_matches(txt, search_pat, use_color=use_color)
            if focused and has_filter and not is_m and use_color:
                txt = _style_ansi_lines(txt, ANSI_EXTERNAL_ON if (proj_set and p_res not in proj_set) else ANSI_DIM_ON)
            rendered.append(txt)
        hdr = f"## {name} ({len(active)} open)"
        if focused and has_filter and proj_set and p_res not in proj_set and use_color:
            hdr = _style_ansi_lines(hdr, ANSI_EXTERNAL_ON)
        blocks.append(f"{hdr}\n\n" + "\n\n---\n\n".join(rendered))

    if search_pat is not None and not any_search_match:
        sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
        return 1

    if blocks:
        sys.stdout.write("\n\n---\n\n".join(blocks) + "\n\n")
    else:
        sys.stdout.write("*(No open tasks across workspace projects)*\n\n")
    sys.stdout.write("---\n")
    sys.stdout.write(f"Workspace: {workspace_root} · Projects: {len(projects)} · Open tasks: {total_open}\n")
    if empty_projects:
        sys.stdout.write(f"No open tasks: {', '.join(empty_projects)}\n")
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
    t = _hydrate_archived_task(base_dir, t, canonicalize_compact=True)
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
    struct_errs = scan_read_view_task_file_errors(p_res)
    if struct_errs:
        need_lbl = (
            project_label is not None
            and context_dir is not None
            and _is_external_project_target(base_dir, context_dir)
        )
        lbl_pref = f"[{project_label}] " if need_lbl else ""
        for e in struct_errs:
            sys.stderr.write(f"ERROR: {lbl_pref}{e}\n")
        return 1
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
        t = _hydrate_archived_task(base_dir, t, canonicalize_compact=True)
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


def resolve_last_task_id(
    base_dir: Path,
    filt: str | frozenset[str] | None = None,
    prefix: str | None = None,
    ready: bool = False,
    search: str | None = None,
    archive: bool = False,
    include_done: bool = False,
    task_ids: set[str] | None = None,
    project_label: str | None = None,
) -> str | None:
    status_set: frozenset[str] | None = None
    mode_archive = archive
    mode_all = include_done
    if isinstance(filt, (set, frozenset)):
        status_set = frozenset(s.strip().upper() for s in filt if s.strip())
    elif isinstance(filt, str) and filt.strip():
        mode = filt.strip().upper()
        if mode == "ARCHIVE":
            mode_archive = True
        elif mode == "ALL":
            mode_all = True
        elif mode not in VALID_STATUSES:
            raise SystemExit(
                f"{prog_name()}: unknown status or filter {filt!r}; expected {', '.join(VALID_STATUSES)}, or archive"
            )
        else:
            status_set = frozenset({mode})
    elif not mode_archive and not mode_all and prefix is None and not ready and search is None and not task_ids:
        status_set = frozenset({"NEW"})

    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None

    def _matches(t: dict[str, object]) -> bool:
        tid_up = str(t["id"]).upper()
        st_up = str(t["status"]).upper()
        if task_ids and tid_up not in task_ids:
            return False
        if status_set is not None and st_up not in status_set:
            return False
        if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
            return False
        if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _is_task_blocked(base_dir, t)):
            return False
        if search_pat is not None:
            cand = _hydrate_archived_task(base_dir, t, canonicalize_compact=True) if task_ids else t
            if not task_matches_pattern(cand, search_pat, base_dir, project_label=project_label):
                return False
        return True

    only_arch_statuses = bool(status_set and status_set <= {"DONE", "CANCELED"})
    has_arch_statuses = bool(status_set and (status_set & {"DONE", "CANCELED"}))

    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = todo_path.name, arch_path.name

    if mode_archive or only_arch_statuses:
        if not arch_path.is_file():
            return None
        arch_tasks = parse_task_file(arch_path)
        for t in arch_tasks:
            if _matches(t):
                return str(t["id"]).upper()
        return None

    candidates: list[dict[str, object]] = []
    if todo_path.is_file():
        candidates.extend(parse_task_file(todo_path))
    if mode_all or has_arch_statuses:
        if arch_path.is_file():
            candidates.extend(parse_task_file(arch_path))

    matching = [t for t in candidates if _matches(t)]
    if not matching:
        return None
    if status_set is not None and status_set <= {"WIP", "NEXT"}:
        return str(matching[0]["id"]).upper()
    if status_set is None and matching[0]["file"] == act_fname and str(matching[0]["status"]) in ("WIP", "NEXT"):
        return str(matching[0]["id"]).upper()
    if matching[0]["file"] == arch_fname:
        return str(matching[0]["id"]).upper()
    return str(matching[-1]["id"]).upper()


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
        b_res_top = base_dir.resolve()
        is_orch_top = is_orchestrator_project(b_res_top, explicit_dir=explicit_dir)
        b_act_top = active_task_path(b_res_top)
        if is_orch_top or b_act_top.is_file():
            top_dag = build_execution_chain_dag(
                base_dir,
                explicit_dir=explicit_dir,
                include_done=False,
            )
            top_syn_errs: list[str] = top_dag["syntax_errors"]  # type: ignore[assignment]
            if top_syn_errs:
                for e in top_syn_errs:
                    sys.stderr.write(f"ERROR: {e}\n")
                return 1
            top_cyc: list[str] = top_dag["cycle"]  # type: ignore[assignment]
            if top_cyc:
                sys.stderr.write(f"{prog_name()}: dependency cycle detected: {' -> '.join(top_cyc)}\n")
                return 1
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
    syntax_errors: list[str] = dag["syntax_errors"]  # type: ignore[assignment]
    if syntax_errors:
        for e in syntax_errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    root_node = nodes[root_key]
    if not root_node["exists"]:
        sys.stderr.write(f"{prog_name()}: task {root_node['ref']!r} not found in TODO*.md under {tdir}\n")
        return 1
    root_status = str(root_node["status"])
    if root_status in ("DONE", "CANCELED"):
        sys.stderr.write(f"{prog_name()}: task {root_node['ref']} is already closed ([{root_status}])\n")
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
