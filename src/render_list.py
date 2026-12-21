from __future__ import annotations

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
    context_dir: Path | None = None,
) -> int:
    mode = (filt or "active").strip().lower()
    if mode not in ("active", "open", "archive", "all") and mode.upper() not in VALID_STATUSES:
        raise SystemExit(f"{prog_name()}: unknown list filter {filt!r}; expected active, archive, all, or a status name")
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

    if has_target_filter and (full or search_pat is not None):
        shown = [
            _hydrate_archived_task(base_dir, t, canonicalize_compact=True)
            if ((b_res, str(t["id"]).upper()) in target_set or str(t["id"]).upper() in unscoped_ids)
            else t
            for t in shown
        ]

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
            badge = format_active_status_badge(st_str, str(t["emoji"]), is_blocked)
            loc = str(t["file"])
            list_rows.append((t, badge, dep_suffix, loc))
        id_w = _compute_capped_col_width([_display_width(str(t["id"])) for t, _, _, _ in list_rows])
        badge_w = _compute_status_col_width([badge for _, badge, _, _ in list_rows])
        loc_w = max((_display_width(loc) for _, _, _, loc in list_rows), default=0)
        for t, badge, dep_suffix, loc in list_rows:
            st_str = str(t["status"])
            note_val = str(t.get("note") or "")
            title_disp = f"{t['title']} — *{note_val}*" if note_val else str(t["title"])
            desc = f"{title_disp}{dep_suffix}"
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

    proj_pre_set = {p.resolve() for p in project_filters} if project_filters else None
    ws_struct_errs: list[tuple[str, str]] = []
    for name, proj_dir in projects:
        if not focused and proj_pre_set is not None and proj_dir.resolve() not in proj_pre_set:
            continue
        for e in scan_read_view_task_file_errors(proj_dir):
            ws_struct_errs.append((name, e))
    if ws_struct_errs:
        for name, e in ws_struct_errs:
            sys.stderr.write(f"ERROR [{name}]: {e}\n")
        return 1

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

    if has_target_filter and (full or search_pat is not None):
        items = [
            (
                name,
                proj_dir,
                _hydrate_archived_task(proj_dir, t, canonicalize_compact=True)
                if (
                    (proj_filter_set is None or proj_dir.resolve() in proj_filter_set)
                    and ((proj_dir.resolve(), str(t["id"]).upper()) in target_set or str(t["id"]).upper() in unscoped_ids)
                )
                else t,
            )
            for name, proj_dir, t in items
        ]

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
            if lines:
                lines[0] = _inject_heading_project_prefix(lines[0], name)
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
        badge = format_active_status_badge(st_str, str(t["emoji"]), is_blocked)
        ws_rows.append((name, proj_dir, t, ref, badge, dep_suffix))
    ref_w = _compute_capped_col_width([_display_width(ref) for _, _, _, ref, _, _ in ws_rows])
    badge_w = _compute_status_col_width([badge for _, _, _, _, badge, _ in ws_rows])
    for name, proj_dir, t, ref, badge, dep_suffix in ws_rows:
        st_str = str(t["status"])
        p_res = proj_dir.resolve()
        note_val = str(t.get("note") or "")
        title_disp = f"{t['title']} — *{note_val}*" if note_val else str(t["title"])
        desc = f"{title_disp}{dep_suffix}"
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
def cmd_projects(base_dir: Path, explicit_dir: str | None = None) -> int:
    b_res = base_dir.resolve()
    is_ws = has_todo_projects_config(b_res, explicit_dir=explicit_dir)
    if is_ws:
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
    if is_ws:
        ws_struct_errs: list[tuple[str, str]] = []
        for name, proj_dir in projects:
            for e in scan_read_view_task_file_errors(proj_dir.resolve()):
                ws_struct_errs.append((name, e))
        if ws_struct_errs:
            for name, e in ws_struct_errs:
                sys.stderr.write(f"ERROR [{name}]: {e}\n")
            return 1
    else:
        struct_errs = scan_read_view_task_file_errors(b_res)
        if struct_errs:
            for e in struct_errs:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1
    sys.stdout.write(f"Workspace: {header_root} ({len(projects)} project(s))\n")
    term_width = _get_terminal_columns()
    for name, proj_dir in projects:
        p_res = proj_dir.resolve()
        act_p = active_task_path(p_res)
        active = parse_task_file(act_p)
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
