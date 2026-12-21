from __future__ import annotations

STATUS_FILTER_KEYWORDS = (
    "WIP",
    "NEXT",
    "QUESTION",
    "NEW",
    "HOLD",
    "REVIEW",
    "DONE",
    "CANCELED",
)


def _validate_prefix_filter(raw_val: str) -> str:
    return _normalize_prefix_arg(raw_val)


def _validate_status_filter(prog: str, raw_val: str) -> str:
    kw = raw_val.strip().upper()
    if kw not in STATUS_FILTER_KEYWORDS:
        raise SystemExit(
            f"{prog}: invalid status {raw_val!r}; expected one of {', '.join(STATUS_FILTER_KEYWORDS)}"
        )
    return kw


def _is_status_keyword(tok: str) -> bool:
    return tok.upper() in STATUS_FILTER_KEYWORDS


def _parse_limit(prog: str, raw: str) -> int:
    if not raw.isdigit() or int(raw) < 1:
        raise SystemExit(f"{prog}: invalid limit {raw!r}; expected a positive integer")
    return int(raw)


def _resolve_positional_project(
    prog: str,
    base_dir: Path,
    tok: str,
    explicit_dir: str | None = None,
) -> Path | None:
    raw = tok.strip()
    if not raw:
        return None
    norm = raw.replace("\\", "/").strip("/")
    if not norm or ".." in norm.split("/"):
        return None
    b_res = base_dir.resolve()
    if not has_todo_projects_config(b_res, explicit_dir=explicit_dir):
        return None
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
    ext = lookup_external_alias(b_res, ws_root, norm)
    if ext is not None and is_todo_project(ext):
        return ext.resolve()
    ambig = _ambiguous_project_matches(b_res, ws_root, norm)
    if ambig:
        matches = ", ".join(ambig)
        raise SystemExit(
            f"{prog}: ambiguous project name {tok!r}; matches: {matches}"
        )
    return None


def _parse_quest_log_args(
    prog: str,
    argv: list[str],
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
    cmd: str = "todo",
) -> dict[str, object]:
    b_dir = (base_dir or resolve_target_dir(explicit_dir)).resolve()
    o: dict[str, object] = {
        "limit": None,
        "include_hold": False,
        "include_done": False,
        "archive": False,
        "ready": False,
        "tree": False,
        "list": False,
        "overview": False,
        "show": False,
        "next_id": False,
        "next": False,
        "last_id": False,
        "last": False,
        "numbered": None,
        "prefix": None,
        "statuses": [],
        "projects": [],
        "tasks": [],
        "focused": False,
        "search": None,
    }

    def add_status(raw: str) -> None:
        for part in [p.strip() for p in raw.split(",") if p.strip()]:
            kw = _validate_status_filter(prog, part)
            if kw not in o["statuses"]:  # type: ignore[operator]
                o["statuses"].append(kw)  # type: ignore[attr-defined]
            if kw == "HOLD":
                o["include_hold"] = True

    def add_positional_token(tok: str) -> None:
        up = tok.strip().upper()
        if _is_status_keyword(up):
            add_status(up)
            return
        ref_parts = _split_task_ref_arg(tok)
        if ref_parts is not None:
            o["tasks"].extend(ref_parts)  # type: ignore[attr-defined]
            return
        proj_dir = _resolve_positional_project(prog, b_dir, tok, explicit_dir=explicit_dir)
        if proj_dir is not None:
            if proj_dir not in o["projects"]:  # type: ignore[operator]
                o["projects"].append(proj_dir)  # type: ignore[attr-defined]
            return
        if has_todo_projects_config(b_dir, explicit_dir=explicit_dir):
            raise SystemExit(
                f"{prog}: project or filter {tok!r} not found in .todo_projects under {b_dir}"
            )
        raise SystemExit(
            f"{prog}: unknown filter or argument {tok!r} (see '{prog} --help')"
        )

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--limit", "-n"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an integer argument")
            o["limit"] = _parse_limit(prog, argv[i + 1])
            i += 2
        elif a.startswith("--limit="):
            o["limit"] = _parse_limit(prog, a.split("=", 1)[1])
            i += 1
        elif a in ("-l", "--list"):
            o["list"] = True
            i += 1
        elif a == "--overview":
            o["overview"] = True
            i += 1
        elif a == "--show":
            o["show"] = True
            i += 1
        elif a == "--next-id":
            o["next_id"] = True
            i += 1
        elif a == "--next":
            o["next"] = True
            i += 1
        elif a == "--last-id":
            o["last_id"] = True
            i += 1
        elif a == "--last":
            o["last"] = True
            i += 1
        elif a == "--prefix":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires a prefix argument")
            o["prefix"] = _validate_prefix_filter(argv[i + 1])
            i += 2
        elif a.startswith("--prefix="):
            o["prefix"] = _validate_prefix_filter(a.split("=", 1)[1])
            i += 1
        elif a == "--status":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires a status argument")
            add_status(argv[i + 1])
            i += 2
        elif a.startswith("--status="):
            add_status(a.split("=", 1)[1])
            i += 1
        elif a in ("-F", "--focused", "--focus"):
            o["focused"] = True
            i += 1
        elif a in ("--search", "-s"):
            if i + 1 >= len(argv) or not argv[i + 1].strip():
                raise SystemExit(f"{prog}: {a} requires a non-empty query argument")
            o["search"] = argv[i + 1]
            i += 2
        elif a.startswith("--search="):
            if not a.split("=", 1)[1].strip():
                raise SystemExit(f"{prog}: --search requires a non-empty query argument")
            o["search"] = a.split("=", 1)[1]
            i += 1
        elif a in ("--tree", "-t"):
            o["tree"] = True
            i += 1
        elif a == "--numbered" or a.startswith("--numbered="):
            side = a.split("=", 1)[1] if "=" in a else "left"
            if side not in ("left", "right"):
                raise SystemExit(f"{prog}: invalid --numbered value {side!r}; expected left or right")
            o["numbered"] = side
            i += 1
        elif a == "--include-hold":
            o["include_hold"] = True
            i += 1
        elif a == "--archive":
            o["archive"] = True
            i += 1
        elif a == "--all":
            o["include_done"] = True
            i += 1
        elif a in ("--ready", "-r"):
            o["ready"] = True
            i += 1
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for {cmd}: {a}")
        else:
            for part in ([p.strip() for p in a.split(",") if p.strip()] if "," in a else [a]):
                add_positional_token(part)
            i += 1

    if o["list"] and o["tree"]:
        raise SystemExit(f"{prog}: unknown option for --list: --tree")

    return o


@_discovery_scoped
def _collect_filtered_tasks(
    base_dir: Path,
    explicit_dir: str | None,
    o: dict[str, object],
    multi_project: bool | None = None,
    single_dir: Path | None = None,
) -> list[tuple[Path, dict[str, object]]]:
    b_res = base_dir.resolve()
    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
    proj_filters: list[Path] = o["projects"]  # type: ignore[assignment]
    task_refs: list[str] = o["tasks"]  # type: ignore[assignment]
    statuses: list[str] = o["statuses"]  # type: ignore[assignment]
    status_set = frozenset(statuses) if statuses else None
    wanted_prefix: str | None = o["prefix"]  # type: ignore[assignment]
    ready: bool = bool(o["ready"])
    search: str | None = o["search"]  # type: ignore[assignment]
    search_pat = compile_search_pattern(search) if search is not None else None
    archive: bool = bool(o["archive"])
    include_done: bool = bool(o["include_done"])

    if task_refs and not proj_filters and not statuses and wanted_prefix is None and not ready and not archive and not include_done:
        results: list[tuple[Path, dict[str, object]]] = []
        for ref in task_refs:
            tdir, tid = resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir)
            p_res = tdir.resolve()
            plabel = project_display_name(p_res, ws_root, b_res)
            t_map = {str(t["id"]).upper(): t for t in collect_all_tasks(p_res)}
            t = t_map.get(tid.strip().upper())
            if t is not None:
                t = _hydrate_archived_task(p_res, t, canonicalize_compact=True)
                if search_pat is not None and not task_matches_pattern(t, search_pat, p_res, project_label=plabel):
                    continue
                results.append((p_res, t))
        return results

    use_multi = is_orch if multi_project is None else multi_project
    if use_multi:
        projects = resolve_workspace_chain_projects(base_dir, ws_root)
    else:
        target_res = (single_dir or b_res).resolve()
        projects = [(project_display_name(target_res, ws_root, b_res), target_res)]

    proj_set = {p.resolve() for p in proj_filters} if proj_filters else None
    filter_refs = [
        resolve_filter_task_ref(base_dir, r, explicit_dir=explicit_dir)
        for r in task_refs
    ]
    target_set, unscoped_ids = _normalize_target_refs(base_dir, filter_refs, explicit_dir=explicit_dir)
    has_task_filter = bool(target_set or unscoped_ids)

    only_arch_st = bool(status_set and status_set <= {"DONE", "CANCELED"})
    has_arch_st = bool(status_set and (status_set & {"DONE", "CANCELED"}))

    matched: list[tuple[Path, dict[str, object]]] = []
    for plabel, p_dir in projects:
        p_res = p_dir.resolve()
        if proj_set is not None and p_res not in proj_set:
            continue
        p_act_name, p_arch_name = task_filenames_for_dir(p_res)
        all_t = collect_all_tasks(p_res)
        act_t = _order_active_tasks_for_list([t for t in all_t if t["file"] == p_act_name], base_dir=p_res)
        arch_t = [t for t in all_t if t["file"] == p_arch_name]
        if archive or only_arch_st:
            pool = arch_t
        elif include_done or has_arch_st:
            pool = act_t + arch_t
        else:
            pool = act_t
        for t in pool:
            tid_up = str(t["id"]).upper()
            st_up = str(t["status"]).upper()
            if status_set is not None and st_up not in status_set:
                continue
            if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
                continue
            if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _is_task_blocked(p_res, t)):
                continue
            if has_task_filter:
                if not ((p_res, tid_up) in target_set or tid_up in unscoped_ids):
                    continue
                t = _hydrate_archived_task(p_res, t, canonicalize_compact=True)
            if search_pat is not None and not task_matches_pattern(t, search_pat, p_res, project_label=plabel):
                continue
            matched.append((p_res, t))
    limit: int | None = o.get("limit")  # type: ignore[assignment]
    if limit is not None:
        matched = matched[:limit]
    return matched


@_discovery_scoped
def _show_tasks(
    base_dir: Path,
    refs: list[str],
    explicit_dir: str | None,
    bundle: BundleOptions,
    search: str | None = None,
    context_dir: Path | None = None,
    context_explicit_dir: str | None = None,
) -> int:
    ctx_res = (context_dir or base_dir).resolve()
    ctx_exp = context_explicit_dir if context_dir is not None else explicit_dir
    ws_root = _workspace_root_cached(ctx_res, explicit_dir=ctx_exp).resolve()
    if bundle.enabled:
        if len(refs) == 1 and search is None:
            tdir, tid = resolve_project_task_ref(base_dir, refs[0], explicit_dir=explicit_dir)
            plabel = project_display_name(tdir.resolve(), ws_root, ctx_res)
            return emit_task_bundle(
                bundle,
                tdir,
                tid,
                lambda: cmd_show(
                    tdir,
                    tid,
                    project_label=plabel,
                    context_dir=ctx_res,
                    explicit_dir=ctx_exp,
                ),
            )
        matched: list[tuple[Path, dict[str, object]]] = []
        pat = compile_search_pattern(search) if search is not None else None
        resolved_refs = [
            resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in refs
        ]
        multi_bundle_dirs = len({_project_dir_path(td) for td, _ in resolved_refs}) > 1
        for tdir, tid in resolved_refs:
            p_res = tdir.resolve()
            plabel = project_display_name(p_res, ws_root, ctx_res)
            struct_errs = scan_read_view_task_file_errors(tdir)
            if struct_errs:
                need_lbl = multi_bundle_dirs or _is_external_project_target(tdir, ctx_res)
                lbl_pref = f"[{plabel}] " if need_lbl else ""
                for e in struct_errs:
                    sys.stderr.write(f"ERROR: {lbl_pref}{e}\n")
                return 1
            t_map = {str(t["id"]).upper(): t for t in collect_all_tasks(p_res)}
            t = t_map.get(tid.strip().upper())
            if t is None:
                sys.stderr.write(f"{prog_name()}: task {tid.strip().upper()!r} not found in TODO*.md under {tdir}\n")
                return 1
            t = _hydrate_archived_task(p_res, t, canonicalize_compact=True)
            if pat is not None and not task_matches_pattern(t, pat, p_res, project_label=plabel):
                continue
            matched.append((p_res, t))
        if pat is not None and not matched:
            sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
            return 1
        return emit_multi_task_bundle(
            bundle, ctx_res, matched, search=search, explicit_dir=ctx_exp
        )

    rc = 0
    for n, ref in enumerate(refs):
        tdir, tid = resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir)
        plabel = project_display_name(tdir.resolve(), ws_root, ctx_res)
        if n > 0:
            sys.stdout.write("\n")
        rc = max(
            rc,
            cmd_show(
                tdir,
                tid,
                search=search,
                project_label=plabel,
                context_dir=ctx_res,
                explicit_dir=ctx_exp,
            ),
        )
    return rc


def _resolve_filtered_last_task(
    base_dir: Path,
    explicit_dir: str | None,
    o: dict[str, object],
) -> tuple[Path, str] | None:
    proj_filters: list[Path] = o["projects"]  # type: ignore[assignment]
    statuses: list[str] = o["statuses"]  # type: ignore[assignment]
    status_set = frozenset(statuses) if statuses else None
    task_refs: list[str] = o["tasks"]  # type: ignore[assignment]
    wanted_prefix: str | None = o["prefix"]  # type: ignore[assignment]
    ready: bool = bool(o["ready"])
    search: str | None = o["search"]  # type: ignore[assignment]
    archive: bool = bool(o["archive"])
    include_done: bool = bool(o["include_done"])

    b_res = base_dir.resolve()
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()

    def _plabel(p_dir: Path) -> str:
        return project_display_name(p_dir.resolve(), ws_root, b_res)

    if len(task_refs) == 1 and not proj_filters:
        pm = PROJECT_TASK_RE.match(task_refs[0].strip())
        if pm:
            tdir, tid = resolve_project_task_ref(base_dir, task_refs[0], explicit_dir=explicit_dir)
            found = resolve_last_task_id(
                tdir,
                filt=status_set,
                prefix=wanted_prefix,
                ready=ready,
                search=search,
                archive=archive,
                include_done=include_done,
                task_ids={tid.upper()},
                project_label=_plabel(tdir),
            )
            return (tdir.resolve(), found) if found else None

    task_id_set = {r.split(":")[-1].strip().upper() for r in task_refs} if task_refs else None

    if len(proj_filters) == 1:
        tdir = proj_filters[0].resolve()
        found = resolve_last_task_id(
            tdir,
            filt=status_set,
            prefix=wanted_prefix,
            ready=ready,
            search=search,
            archive=archive,
            include_done=include_done,
            task_ids=task_id_set,
            project_label=_plabel(tdir),
        )
        return (tdir, found) if found else None

    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    if proj_filters or (is_orch and not is_todo_project(b_res)):
        cand_dirs = proj_filters if proj_filters else [p for _, p in resolve_workspace_chain_projects(b_res, ws_root)]
        for p_dir in cand_dirs:
            found = resolve_last_task_id(
                p_dir,
                filt=status_set,
                prefix=wanted_prefix,
                ready=ready,
                search=search,
                archive=archive,
                include_done=include_done,
                task_ids=task_id_set,
                project_label=_plabel(p_dir),
            )
            if found:
                return (p_dir.resolve(), found)
        return None

    found_local = resolve_last_task_id(
        b_res,
        filt=status_set,
        prefix=wanted_prefix,
        ready=ready,
        search=search,
        archive=archive,
        include_done=include_done,
        task_ids=task_id_set,
        project_label=_plabel(b_res),
    )
    if found_local:
        return (b_res, found_local)
    if is_orch:
        for plabel, p_dir in resolve_workspace_chain_projects(b_res, ws_root):
            if p_dir.resolve() == b_res:
                continue
            found = resolve_last_task_id(
                p_dir,
                filt=status_set,
                prefix=wanted_prefix,
                ready=ready,
                search=search,
                archive=archive,
                include_done=include_done,
                task_ids=task_id_set,
                project_label=plabel,
            )
            if found:
                return (p_dir.resolve(), found)
    return None


@_discovery_scoped
def _quest_log(
    prog: str,
    base_dir: Path,
    explicit_dir: str | None,
    full: bool,
    argv: list[str],
    cmd: str = "todo",
    bundle: BundleOptions | None = None,
) -> int:
    active_bundle = bundle if bundle is not None else BundleOptions(enabled=False)
    o = _parse_quest_log_args(prog, argv, base_dir=base_dir, explicit_dir=explicit_dir, cmd=cmd)

    proj_filters: list[Path] = o["projects"]  # type: ignore[assignment]
    task_refs: list[str] = o["tasks"]  # type: ignore[assignment]
    statuses: list[str] = o["statuses"]  # type: ignore[assignment]
    status_set = frozenset(statuses) if statuses else None
    wanted_prefix: str | None = o["prefix"]  # type: ignore[assignment]
    ready: bool = bool(o["ready"])
    focused: bool = bool(o["focused"])
    search: str | None = o["search"]  # type: ignore[assignment]
    archive: bool = bool(o["archive"])
    include_done: bool = bool(o["include_done"])
    limit: int | None = o["limit"]  # type: ignore[assignment]
    tree: bool = bool(o["tree"])
    list_flag: bool = bool(o["list"])
    overview_flag: bool = bool(o["overview"])
    show_flag: bool = bool(o["show"])
    next_id_flag: bool = bool(o["next_id"])
    next_flag: bool = bool(o["next"])
    last_id_flag: bool = bool(o["last_id"])
    last_flag: bool = bool(o["last"])

    has_any_filter = bool(
        proj_filters
        or task_refs
        or statuses
        or wanted_prefix is not None
        or ready
        or search is not None
        or archive
        or include_done
    )

    if focused and not has_any_filter:
        raise SystemExit(
            f"{prog}: -F/--focused requires at least one filter (project, task ID, status, --prefix, --ready, or -s/--search)"
        )

    # 1. Handle --next-id and --next
    if next_id_flag or next_flag:
        if archive or (status_set and status_set <= {"DONE", "CANCELED"}):
            bad_st = ",".join(statuses) if statuses else "archive"
            raise SystemExit(
                f"{prog}: --next-id/--next status must be an active actionable status, got {bad_st!r}"
            )
        if len(task_refs) > 1:
            raise SystemExit(f"{prog}: usage: {prog} [FILTER...] --next-id | --next")
        tdir_q: Path | None = None
        tid_q: str | None = None
        if len(task_refs) == 1:
            tdir_q, tid_q = resolve_project_task_ref(base_dir, task_refs[0], explicit_dir=explicit_dir)
        proj_set_q = {p.resolve() for p in proj_filters} if proj_filters else None

        if next_flag and active_bundle.enabled:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_nid = cmd_next_id(
                    base_dir,
                    target_dir=tdir_q,
                    task_id=tid_q,
                    explicit_dir=explicit_dir,
                    prefix=wanted_prefix,
                    status=status_set,
                    project_filters=proj_set_q,
                    search=search,
                    include_hold=bool(o["include_hold"]),
                    show_card=False,
                )
            if rc_nid != 0:
                return rc_nid
            resolved_ref = buf.getvalue().strip()
            return _show_tasks(base_dir, [resolved_ref], explicit_dir, active_bundle, search=search)

        return cmd_next_id(
            base_dir,
            target_dir=tdir_q,
            task_id=tid_q,
            explicit_dir=explicit_dir,
            prefix=wanted_prefix,
            status=status_set,
            project_filters=proj_set_q,
            search=search,
            include_hold=bool(o["include_hold"]),
            show_card=next_flag,
        )

    def _check_scope_structure() -> bool:
        b_res_chk = base_dir.resolve()
        is_orch_chk = is_orchestrator_project(b_res_chk, explicit_dir=explicit_dir)
        if not focused and proj_filters:
            ws_chk = _workspace_root_cached(b_res_chk, explicit_dir=explicit_dir).resolve()
            multi_proj_chk = len(proj_filters) > 1
            chk_dirs = [
                (
                    project_display_name(p_res, ws_chk, b_res_chk)
                    if (multi_proj_chk or _is_external_project_target(p_res, b_res_chk))
                    else None,
                    p_res,
                )
                for p_res in (p.resolve() for p in proj_filters)
            ]
        elif is_orch_chk:
            ws_chk = _workspace_root_cached(b_res_chk, explicit_dir=explicit_dir).resolve()
            chk_dirs = [(nm, pd.resolve()) for nm, pd in resolve_workspace_chain_projects(b_res_chk, ws_chk)]
        else:
            chk_dirs = [(None, b_res_chk)]
        scope_errs: list[str] = []
        for nm, pd_chk in chk_dirs:
            for e in scan_read_view_task_file_errors(pd_chk):
                scope_errs.append(f"[{nm}] {e}" if nm else e)
        if not scope_errs:
            return False
        for e in scope_errs:
            sys.stderr.write(f"ERROR: {e}\n")
        return True

    # 2. Handle --last-id and --last
    if last_id_flag or last_flag:
        if _check_scope_structure():
            return 1
        resolved_last = _resolve_filtered_last_task(base_dir, explicit_dir, o)
        if resolved_last is None:
            if statuses:
                label = ",".join(statuses)
            elif archive:
                label = "archive"
            elif search is not None:
                label = search
            else:
                label = "NEW"
            target_d = proj_filters[0] if len(proj_filters) == 1 else base_dir
            sys.stderr.write(f"{prog}: no matching task found for {label!r} under {target_d}\n")
            return 1
        l_dir, l_tid = resolved_last
        b_res_l = base_dir.resolve()
        ws_root_l = _workspace_root_cached(b_res_l, explicit_dir=explicit_dir).resolve()
        plabel_l = project_display_name(l_dir, ws_root_l, b_res_l)
        if last_id_flag:
            if len(proj_filters) == 1 or l_dir == b_res_l or not has_todo_projects_config(b_res_l, explicit_dir=explicit_dir):
                sys.stdout.write(f"{l_tid}\n")
            else:
                sys.stdout.write(f"{plabel_l}:{l_tid}\n")
            return 0
        if active_bundle.enabled:
            return emit_task_bundle(
                active_bundle,
                l_dir,
                l_tid,
                lambda: cmd_show(
                    l_dir,
                    l_tid,
                    search=search,
                    project_label=plabel_l,
                    context_dir=b_res_l,
                    explicit_dir=explicit_dir,
                ),
            )
        return cmd_show(
            l_dir,
            l_tid,
            search=search,
            project_label=plabel_l,
            context_dir=b_res_l,
            explicit_dir=explicit_dir,
        )

    # 3. Handle explicit --show or bare todo <ID>... (or todo <project> <ID>...)
    is_bare_id_card = bool(
        task_refs
        and not statuses
        and wanted_prefix is None
        and not ready
        and not focused
        and not tree
        and not list_flag
        and not overview_flag
        and not full
        and not archive
        and not include_done
        and limit is None
        and o["numbered"] is None
        and not o["include_hold"]
        and len(proj_filters) <= 1
    )
    if show_flag or is_bare_id_card:
        if not task_refs:
            raise SystemExit(f"{prog}: usage: {prog} --show <ID>[,<ID>...] [<ID>...]")
        target_base = proj_filters[0] if len(proj_filters) == 1 else base_dir
        target_explicit = str(target_base) if len(proj_filters) == 1 else explicit_dir
        return _show_tasks(
            target_base,
            task_refs,
            target_explicit,
            active_bundle,
            search=search,
            context_dir=base_dir,
            context_explicit_dir=explicit_dir,
        )

    # 4. Handle -B / --bundle full-card prompt for REVIEW or HOLD (e.g. todo REVIEW -B, todo HOLD -B, todo <project> HOLD -B)
    if (
        active_bundle.enabled
        and status_set in (frozenset({"REVIEW"}), frozenset({"HOLD"}))
        and not list_flag
        and not overview_flag
        and not tree
    ):
        if _check_scope_structure():
            return 1
        matched_cards = _collect_filtered_tasks(base_dir, explicit_dir, o)
        if not matched_cards:
            target_d = proj_filters[0] if len(proj_filters) == 1 else base_dir
            st_lbl = next(iter(status_set))
            sys.stderr.write(f"{prog}: no matching {st_lbl} tasks found under {target_d}\n")
            return 1
        return emit_multi_task_bundle(
            active_bundle, base_dir, matched_cards, search=search, explicit_dir=explicit_dir
        )

    filter_refs = [
        resolve_filter_task_ref(base_dir, r, explicit_dir=explicit_dir)
        for r in task_refs
    ]
    b_res = base_dir.resolve()
    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    ws_root = resolve_workspace_root(base_dir, explicit_dir=explicit_dir)
    proj_set = {p.resolve() for p in proj_filters} if proj_filters else None
    ws_res = ws_root.resolve()

    # 5. Handle Markdown sections view (--overview or --full)
    if overview_flag or (full and not list_flag):
        if full and not overview_flag and search is not None:
            if _check_scope_structure():
                return 1
            matched_s = _collect_filtered_tasks(base_dir, explicit_dir, o)
            if not matched_s:
                sys.stderr.write(f"{prog}: no tasks match {search!r}\n")
                return 1
            if active_bundle.enabled:
                return emit_multi_task_bundle(
                    active_bundle, base_dir, matched_s, search=search, explicit_dir=explicit_dir
                )
            show_rc = 0
            for n, (sdir, st) in enumerate(matched_s):
                if n > 0:
                    sys.stdout.write("\n")
                plabel_s = project_display_name(sdir.resolve(), ws_res, b_res)
                show_rc = max(
                    show_rc,
                    cmd_show(
                        sdir,
                        str(st["id"]).upper(),
                        search=search,
                        project_label=plabel_s,
                        context_dir=b_res,
                        explicit_dir=explicit_dir,
                    ),
                )
            return show_rc

        eff_full = True if (full and not overview_flag) else full
        ov_single_proj = (
            next(iter(proj_set))
            if (not focused and proj_set is not None and len(proj_set) == 1)
            else None
        )
        ov_multi = bool(ov_single_proj is None and is_orch)

        def _render_ov() -> int:
            if ov_single_proj is not None:
                return cmd_summary(
                    ov_single_proj,
                    full=eff_full,
                    prefix=wanted_prefix,
                    status=status_set,
                    ready=ready,
                    search=search,
                    focused=False,
                    archive=archive,
                    include_done=include_done,
                    targets=filter_refs,
                    limit=limit,
                    project_label=project_display_name(ov_single_proj.resolve(), ws_res, b_res),
                    context_dir=b_res,
                )
            if ov_multi:
                return cmd_workspace_summary(
                    base_dir,
                    full=eff_full,
                    explicit_dir=explicit_dir,
                    project_filters=proj_set,
                    prefix=wanted_prefix,
                    status=status_set,
                    ready=ready,
                    search=search,
                    focused=focused,
                    archive=archive,
                    include_done=include_done,
                    targets=filter_refs,
                    limit=limit,
                )
            return cmd_summary(
                base_dir,
                full=eff_full,
                prefix=wanted_prefix,
                status=status_set,
                ready=ready,
                search=search,
                focused=focused,
                archive=archive,
                include_done=include_done,
                targets=filter_refs,
                limit=limit,
                project_label=project_display_name(b_res, ws_res, b_res),
                context_dir=b_res,
            )

        if active_bundle.enabled:
            matched_ov = (
                _collect_filtered_tasks(
                    base_dir,
                    explicit_dir,
                    o,
                    multi_project=ov_multi,
                    single_dir=ov_single_proj,
                )
                if has_any_filter
                else None
            )
            return emit_context_bundle(
                active_bundle,
                base_dir,
                _render_ov,
                matched_tasks=matched_ov,
                explicit_dir=explicit_dir,
            )
        return _render_ov()

    # 6. Auto-select flat status table (-l / --list) when filtering REVIEW, DONE, CANCELED, or --archive
    auto_list = bool(
        archive
        or (status_set and bool(status_set & {"REVIEW", "DONE", "CANCELED"}))
    )
    if list_flag or auto_list:
        if include_done:
            list_filt: str | None = "all"
        elif archive:
            list_filt = "archive"
        elif status_set and len(status_set) == 1:
            list_filt = next(iter(status_set))
        else:
            list_filt = None

        lst_single_proj = (
            next(iter(proj_set))
            if (not focused and proj_set is not None and len(proj_set) == 1)
            else None
        )
        lst_multi = bool(lst_single_proj is None and is_orch)

        def _render_lst() -> int:
            if lst_single_proj is not None:
                return cmd_list(
                    lst_single_proj,
                    list_filt,
                    limit=limit,
                    full=full,
                    prefix=wanted_prefix,
                    status=status_set,
                    ready=ready,
                    targets=filter_refs,
                    search=search,
                    focused=False,
                    project_label=project_display_name(lst_single_proj.resolve(), ws_res, b_res),
                    context_dir=b_res,
                )
            if lst_multi:
                return cmd_workspace_list(
                    base_dir,
                    list_filt,
                    limit=limit,
                    full=full,
                    prefix=wanted_prefix,
                    status=status_set,
                    ready=ready,
                    targets=filter_refs,
                    search=search,
                    focused=focused,
                    project_filters=proj_set,
                    explicit_dir=explicit_dir,
                )
            return cmd_list(
                base_dir,
                list_filt,
                limit=limit,
                full=full,
                prefix=wanted_prefix,
                status=status_set,
                ready=ready,
                targets=filter_refs,
                search=search,
                focused=focused,
                project_label=project_display_name(b_res, ws_res, b_res),
                context_dir=b_res,
            )

        if active_bundle.enabled:
            matched_lst = (
                _collect_filtered_tasks(
                    base_dir,
                    explicit_dir,
                    o,
                    multi_project=lst_multi,
                    single_dir=lst_single_proj,
                )
                if has_any_filter
                else None
            )
            return emit_context_bundle(
                active_bundle,
                base_dir,
                _render_lst,
                matched_tasks=matched_lst,
                explicit_dir=explicit_dir,
            )
        return _render_lst()

    # 7. Default view: Quest-Log (flat by default, or tree with -t / --tree)
    if search is not None:
        if _check_scope_structure():
            return 1
        b_res_s = base_dir.resolve()
        if is_orch:
            search_projects = resolve_workspace_chain_projects(base_dir, ws_root)
        else:
            search_projects = [(project_display_name(b_res_s, ws_res, b_res_s), base_dir)]
        if not focused and proj_set is not None:
            search_projects = [(pl, sd) for pl, sd in search_projects if sd.resolve() in proj_set]
        q_target_set, q_unscoped_ids = _normalize_target_refs(
            base_dir, filter_refs, explicit_dir=explicit_dir
        )
        has_q_targets = bool(q_target_set or q_unscoped_ids)
        q_pat = compile_search_pattern(str(search)) if has_q_targets else None
        search_matches: list[tuple[Path, str]] = []
        for plabel, sdir in search_projects:
            sdir_res = sdir.resolve()
            if has_q_targets:
                if proj_set is not None and sdir_res not in proj_set:
                    continue
                pair = task_file_pair_for_dir(sdir)
                paths = pair if include_done else pair[:1]
                cand_tasks: list[dict[str, object]] = []
                for p_file in paths:
                    if not p_file.is_file():
                        continue
                    for cand_t in parse_task_file(p_file):
                        tid_up = str(cand_t["id"]).upper()
                        if not ((sdir_res, tid_up) in q_target_set or tid_up in q_unscoped_ids):
                            continue
                        hyd_t = _hydrate_archived_task(sdir_res, cand_t, canonicalize_compact=True)
                        assert q_pat is not None
                        if task_matches_pattern(hyd_t, q_pat, sdir, project_label=plabel):
                            cand_tasks.append(hyd_t)
            else:
                cand_tasks = search_tasks(
                    sdir, str(search), include_archive=include_done, project_label=plabel
                )
            for st in cand_tasks:
                st_up = str(st["status"]).upper()
                if status_set is not None and st_up not in status_set:
                    continue
                if wanted_prefix is not None and not _task_matches_prefix(st, wanted_prefix):
                    continue
                search_matches.append((sdir, str(st["id"]).upper()))
        if not search_matches:
            sys.stderr.write(f"{prog}: no tasks match {search!r}\n")
            return 1

    def _render_ql() -> int:
        return cmd_chain(
            base_dir,
            limit=limit,
            include_hold=bool(o["include_hold"]),
            include_done=include_done,
            ready=ready,
            prefix=wanted_prefix,
            explicit_dir=explicit_dir,
            targets=None,
            tree=tree,
            numbered=o["numbered"],  # type: ignore[arg-type]
            focus=(filter_refs or None),
            status=status_set,
            project_filters=proj_set,
            search=search,
            focused=focused,
        )

    if active_bundle.enabled:
        matched_ql = (
            _collect_filtered_tasks(base_dir, explicit_dir, o)
            if has_any_filter
            else None
        )
        return emit_context_bundle(
            active_bundle,
            base_dir,
            _render_ql,
            matched_tasks=matched_ql,
            explicit_dir=explicit_dir,
        )
    return _render_ql()
