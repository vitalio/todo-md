from __future__ import annotations

@_discovery_scoped
def cmd_chain(
    base_dir: Path,
    limit: int | None = None,
    include_hold: bool = False,
    include_done: bool = False,
    ready: bool = False,
    prefix: str | None = None,
    explicit_dir: str | None = None,
    targets: list[tuple[Path, str]] | None = None,
    tree: bool = False,
    numbered: str | None = None,
    focus: list[tuple[Path, str]] | None = None,
    status: frozenset[str] | None = None,
    project_filters: set[Path] | None = None,
    search: str | None = None,
    focused: bool = False,
) -> int:
    b_res = base_dir.resolve()
    proj_filter_set = {p.resolve() for p in project_filters} if project_filters else None
    search_pat = compile_search_pattern(search) if search is not None else None
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    ws_res = ws_root.resolve()
    b_act = active_task_path(b_res)
    act_fname = b_act.name
    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    if is_orch:
        if not read_configured_todo_projects(b_res, ws_root, include_env=True) and not b_act.is_file():
            sys.stdout.write(f"No todo projects found under {ws_root}\n")
            return 0
    elif not b_act.is_file():
        sys.stderr.write(f"{prog_name()}: no {act_fname} found in {base_dir} (run '{prog_name()} --init' to create one)\n")
        return 1

    dag = build_execution_chain_dag(
        base_dir,
        explicit_dir=explicit_dir,
        include_done=include_done,
    )
    syntax_errors: list[str] = dag["syntax_errors"]  # type: ignore[assignment]
    if syntax_errors:
        for e in syntax_errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    cycle: list[str] = dag["cycle"]  # type: ignore[assignment]
    if cycle:
        sys.stderr.write(f"ERROR: dependency cycle detected: {' -> '.join(cycle)}\n")
        return 1

    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["prereqs"]  # type: ignore[assignment]
    done_nodes: dict[tuple[Path, str], set[tuple[Path, str]]] = dag.get("done_nodes", {})  # type: ignore[assignment]
    direct_done_deps: dict[tuple[Path, str], list[tuple[Path, str]]] = dag.get("direct_done_deps", {})  # type: ignore[assignment]
    done_graph_prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag.get("done_graph_prereqs", {})  # type: ignore[assignment]
    dependents: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["dependents"]  # type: ignore[assignment]
    topo_order: list[tuple[Path, str]] = dag["topo_order"]  # type: ignore[assignment]
    target_project: Path | None = dag.get("target_project")  # type: ignore[assignment]

    archived_tasks: list[tuple[Path, str]] = dag.get("archived_tasks", [])  # type: ignore[assignment]

    def _is_target_node(u: tuple[Path, str]) -> bool:
        if target_project is not None and u[0] != target_project:
            return False
        if not focused and proj_filter_set is not None and u[0].resolve() not in proj_filter_set:
            return False
        return True

    has_open_in_scope = bool(topo_order) and (
        target_project is None or any(u[0] == target_project for u in topo_order)
    )
    has_arch_in_scope = include_done and bool(archived_tasks) and (
        target_project is None or any(u[0] == target_project for u in archived_tasks)
    )
    scope_review_tasks: list[dict[str, object]] = dag.get("scope_review_tasks", [])  # type: ignore[assignment]
    if not has_open_in_scope and not has_arch_in_scope and not scope_review_tasks:
        scope_msg = "across workspace projects" if is_orch else f"in {act_fname}"
        sys.stdout.write(f"No open tasks {scope_msg}\n")
        return 0

    focus_set, focus_unscoped = _normalize_target_refs(base_dir, focus, explicit_dir=explicit_dir)
    focus_active = bool(focus_set or focus_unscoped)
    target_set, unscoped_target_ids = _normalize_target_refs(base_dir, targets, explicit_dir=explicit_dir)
    targets_active = bool(target_set or unscoped_target_ids)
    wanted_prefix = prefix.strip().upper() if prefix is not None else None

    has_active_filter = bool(
        proj_filter_set is not None
        or focus_active
        or status is not None
        or wanted_prefix is not None
        or search_pat is not None
    )
    row_scoped = not focused and has_active_filter

    plan = plan_execution_chains(
        dag,
        include_hold=include_hold,
        ready_only=ready,
        limit=(None if (has_active_filter or target_project is not None) else limit),
        include_done=include_done,
        build_trees=tree,
    )
    active_nodes: list[tuple[Path, str]] = plan["active_nodes"]  # type: ignore[assignment]
    active_unblocks: dict[tuple[Path, str], int] = plan["active_unblocks"]  # type: ignore[assignment]
    excluded_hold: set[tuple[Path, str]] = plan["excluded_hold"]  # type: ignore[assignment]
    chain_counts: dict[tuple[Path, str], int] = plan.get("chain_counts", {})  # type: ignore[assignment]
    done_counts: dict[tuple[Path, str], int] = plan.get("done_counts", {})  # type: ignore[assignment]
    is_momentum_next: dict[tuple[Path, str], int] = plan.get("is_momentum_next", {})  # type: ignore[assignment]
    immediate_ready_targets: dict[tuple[Path, str], list[tuple[Path, str]]] = plan.get("immediate_ready_targets", {})  # type: ignore[assignment]
    lane_by_node: dict[tuple[Path, str], int] = plan.get("lane_by_node", {})  # type: ignore[assignment]
    repo_queue_pos_map: dict[tuple[Path, str], int] = plan.get("repo_queue_pos", {})  # type: ignore[assignment]

    active_set = set(active_nodes)
    relevant_active_set: set[tuple[Path, str]] = set(active_set)
    if target_project is not None:
        undir: dict[tuple[Path, str], set[tuple[Path, str]]] = {u: set() for u in active_nodes}
        for u in active_nodes:
            for p in prereqs.get(u, []):
                if p in active_set:
                    undir[u].add(p)
                    undir[p].add(u)
        rel_vis: set[tuple[Path, str]] = set()
        for u in active_nodes:
            if u[0] == target_project and u not in rel_vis:
                stk = [u]
                rel_vis.add(u)
                while stk:
                    cur = stk.pop()
                    for nb in undir[cur]:
                        if nb not in rel_vis:
                            rel_vis.add(nb)
                            stk.append(nb)
        relevant_active_set = rel_vis

    had_blocker_error = False
    for u in active_nodes:
        if u not in relevant_active_set:
            continue
        st = str(nodes[u]["status"])
        if st in ("MISSING", "CANCELED"):
            had_blocker_error = True
            blocked_refs = [str(nodes[v]["ref"]) for v in dependents.get(u, []) if v in relevant_active_set]
            if blocked_refs:
                sys.stderr.write(
                    f"ERROR: unresolved blocker {nodes[u]['ref']} ({st}) blocks {', '.join(blocked_refs)}\n"
                )
            else:
                sys.stderr.write(f"ERROR: unresolved blocker {nodes[u]['ref']} ({st})\n")

    term_width = _get_terminal_columns()
    use_color = _use_ansi_color()

    def _is_highlighted_node(u: tuple[Path, str]) -> bool:
        if focused or not targets_active:
            return False
        return (u[0].resolve(), u[1].upper()) in target_set or u[1].upper() in unscoped_target_ids

    def _matches_prefix(u: tuple[Path, str]) -> bool:
        if wanted_prefix is None:
            return True
        nd = nodes[u]
        return bool(nd.get("exists")) and _task_matches_prefix(nd, wanted_prefix)

    def _is_focus_node(u: tuple[Path, str]) -> bool:
        return (u[0].resolve(), u[1].upper()) in focus_set or u[1].upper() in focus_unscoped

    def _status_ok(u: tuple[Path, str]) -> bool:
        return status is None or str(nodes[u]["status"]) in status

    hydrated_search_nodes: dict[tuple[Path, str], dict[str, object]] = {}

    def _is_targeted_search_node(u: tuple[Path, str]) -> bool:
        if focus_active and _is_focus_node(u):
            return True
        if targets_active:
            return (u[0].resolve(), u[1].upper()) in target_set or u[1].upper() in unscoped_target_ids
        return False

    def _matches_search(u: tuple[Path, str]) -> bool:
        if search_pat is None:
            return True
        nd = nodes[u]
        if not nd.get("exists"):
            return False
        if _is_targeted_search_node(u):
            hyd = hydrated_search_nodes.get(u)
            if hyd is None:
                hyd = _hydrate_archived_task(u[0], nd, canonicalize_compact=True)
                hydrated_search_nodes[u] = hyd
            nd = hyd
        plabel = project_display_name(u[0], ws_res, b_res)
        return task_matches_pattern(nd, search_pat, u[0], project_label=plabel)

    def _matches_project(u: tuple[Path, str]) -> bool:
        if target_project is not None and proj_filter_set is None and not focus_active and search_pat is None and status is None and wanted_prefix is None and u[0] != target_project:
            return False
        if proj_filter_set is not None and u[0].resolve() not in proj_filter_set:
            return False
        return True

    def _node_matches_filter(u: tuple[Path, str]) -> bool:
        return (
            _matches_project(u)
            and _matches_prefix(u)
            and _status_ok(u)
            and (not focus_active or _is_focus_node(u))
            and _matches_search(u)
        )

    def _row_ok(u: tuple[Path, str]) -> bool:
        if focused:
            return target_project is None or u[0] == target_project
        return _node_matches_filter(u)

    def _node_dim_style(u: tuple[Path, str]) -> tuple[bool, bool]:
        # Returns (is_external_dim, is_local_dim)
        if not focused or not has_active_filter:
            return (False, False)
        if _node_matches_filter(u):
            return (False, False)
        if proj_filter_set is not None and u[0].resolve() not in proj_filter_set:
            return (True, False)
        if u[0].resolve() != b_res:
            return (True, False)
        return (False, True)

    num_w_box = [1]

    def _lead_cell(prefix: str, idx: int, ref: str) -> str:
        if numbered is None:
            return f"{prefix}{ref}"
        width = num_w_box[0]
        if numbered == "right":
            return f"{prefix}{idx:>{width}} {ref}"
        return f"{prefix}{idx:<{width}} {ref}"

    def _node_badge(u: tuple[Path, str]) -> str:
        nd = nodes[u]
        st = str(nd["status"])
        if st == "MISSING":
            return "⚠️ MISSING"
        if st in ("CANCELED", "DONE"):
            return f"{nd['emoji']} {st}"
        has_blockers = any(str(nodes[p]["status"]) not in SATISFIED_STATUSES for p in prereqs.get(u, []))
        return format_active_status_badge(st, str(nd["emoji"]), has_blockers)

    def _format_row(
        idx: int,
        u: tuple[Path, str],
        show_downstream: bool = False,
        also_in_refs: list[str] | None = None,
        tree_prefix: str = "",
        cont_prefix: str | None = None,
        lead_col_width: int = 0,
        badge_col_width: int = 0,
        left_indent: str = "",
        wrap_lead: bool = True,
        lane_badge: str | None = None,
    ) -> str:
        nd = nodes[u]
        st = str(nd["status"])
        ref = str(nd["ref"])
        base_title = str(nd["title"])
        note_val = str(nd.get("note") or "")
        title = f"{base_title} — *{note_val}*" if note_val else base_title
        blockers = [str(nodes[p]["ref"]) for p in prereqs.get(u, []) if str(nodes[p]["status"]) not in SATISFIED_STATUSES]
        impact = active_unblocks.get(u, 0)
        done_c = done_counts.get(u, len(done_nodes.get(u, set())))
        tag_parts: list[str] = []
        if st == "MISSING":
            badge = "⚠️ MISSING"
            tag_parts.append("🔒 blocked")
            if impact > 0:
                tag_parts.append(f"🔓 unblocks: {impact}")
        elif st == "CANCELED":
            badge = f"{nd['emoji']} CANCELED"
            if u in active_set:
                tag_parts.append("🔒 blocked")
                if impact > 0:
                    tag_parts.append(f"🔓 unblocks: {impact}")
        elif st == "DONE":
            badge = f"{nd['emoji']} DONE"
        else:
            badge = format_active_status_badge(st, str(nd["emoji"]), bool(blockers))
            if blockers:
                tag_parts.append(f"🔒 blocked by: {', '.join(blockers)}")
                if impact > 0:
                    tag_parts.append(f"🔓 unblocks: {impact}")
            else:
                if lane_badge:
                    tag_parts.append(lane_badge)
                if not show_downstream:
                    tag_parts.append("🟢 ready")
                if done_c > 0 and impact == 0:
                    tag_parts.append("🏁 FINAL")
                elif done_c > 0 and impact > 0:
                    tag_parts.append("⚡ STAGE")
                if is_momentum_next.get(u, 1) == 0:
                    tag_parts.append("🔥 COMBO")
                if show_downstream:
                    n_chains = chain_counts.get(u, 0)
                    if n_chains > 1:
                        tag_parts.append(f"⛓️ chain: {n_chains}")
                    if impact > 0:
                        imm_count = len(immediate_ready_targets.get(u, []))
                        if imm_count > 0:
                            tag_parts.append(f"🟢 ready: +{imm_count}")
                        tag_parts.append(f"🔓 unblocks: {impact}")
                else:
                    if impact > 0:
                        tag_parts.append(f"🔓 unblocks: {impact}")
        if also_in_refs:
            tag_parts.append(f"🔗 also in: {', '.join(also_in_refs)}")
        status_tag = " · ".join(tag_parts)
        lead_cell = _lead_cell(tree_prefix, idx, ref)
        eff_badge_w = badge_col_width if badge_col_width > 0 else _display_width(badge)
        eff_lead_w = lead_col_width if lead_col_width > 0 else _display_width(lead_cell)
        desc = f"{title}  · {status_tag}" if status_tag else title
        rendered_body, row_prefix, desc_offsets = _format_wrapped_table_row(
            lead_cell=lead_cell,
            lead_col_width=eff_lead_w,
            other_cells=[(badge, eff_badge_w)],
            description=desc,
            term_width=term_width,
            left_indent=left_indent,
            cont_prefix=cont_prefix,
            wrap_lead=wrap_lead,
        )
        rendered = rendered_body + "\n"
        is_ext_dim, is_loc_dim = _node_dim_style(u)
        is_match = not (is_ext_dim or is_loc_dim)
        return _style_chain_task_row(
            rendered,
            row_prefix=row_prefix,
            title=title,
            has_tags=bool(status_tag),
            is_external=is_ext_dim,
            is_dimmed=is_loc_dim,
            is_done=(st == "DONE"),
            is_canceled=(st == "CANCELED"),
            is_highlighted=_is_highlighted_node(u),
            search_pat=(search_pat if is_match else None),
            use_color=use_color,
            desc_offsets=desc_offsets,
            tag_suffix=status_tag,
        )

    held_paths: list[list[tuple[Path, str]]] = []
    if excluded_hold:
        held_in_deg = {u: sum(1 for p in prereqs[u] if p in excluded_hold) for u in excluded_hold}
        held_deps = {u: [v for v in dependents.get(u, []) if v in excluded_hold] for u in excluded_hold}
        branch_roots = [u for u in topo_order if u in excluded_hold and held_in_deg[u] == 0]

        def _collect_held_paths(u: tuple[Path, str], path: list[tuple[Path, str]]) -> None:
            if len(held_paths) >= 64:
                return
            nxts = held_deps[u]
            if not nxts:
                held_paths.append(path)
                return
            for v in nxts:
                _collect_held_paths(v, [*path, v])

        for r in branch_roots:
            _collect_held_paths(r, [r])

        if target_project is not None:
            held_paths = [path for path in held_paths if any(k[0] == target_project for k in path)]
        if not focused:
            if proj_filter_set is not None:
                held_paths = [path for path in held_paths if any(k[0].resolve() in proj_filter_set for k in path)]
            if wanted_prefix is not None:
                held_paths = [path for path in held_paths if any(_matches_prefix(k) for k in path)]
            if focus_active:
                held_paths = [path for path in held_paths if any(_is_focus_node(k) for k in path)]
            if status is not None:
                held_paths = [path for path in held_paths if any(_status_ok(k) for k in path)]
            if search_pat is not None:
                held_paths = [path for path in held_paths if any(_matches_search(k) for k in path)]

    scoped_excluded_hold = {
        u
        for u in excluded_hold
        if _is_target_node(u) or any(u in path for path in held_paths)
    }

    def _filter_note() -> str:
        return f" matching prefix={wanted_prefix}" if (not focused and wanted_prefix is not None) else ""

    scope_done_tasks: list[dict[str, object]] = dag.get("scope_done_tasks", [])  # type: ignore[assignment]
    if not focused and proj_filter_set is not None:
        # Filter done and review counts to project_filters when unfocused
        overall_done = 0
        overall_review = 0
        for p_dir in proj_filter_set:
            p_act, p_arch = task_file_pair_for_dir(p_dir)
            if p_arch.is_file():
                for t in parse_task_file(p_arch):
                    if str(t["status"]) == "DONE" and (wanted_prefix is None or _task_matches_prefix(t, wanted_prefix)):
                        overall_done += 1
            if p_act.is_file():
                for t in parse_task_file(p_act):
                    if str(t["status"]) == "REVIEW" and (wanted_prefix is None or _task_matches_prefix(t, wanted_prefix)):
                        overall_review += 1
    else:
        if not focused and wanted_prefix is not None:
            overall_done = sum(1 for t in scope_done_tasks if _task_matches_prefix(t, wanted_prefix))
            overall_review = sum(1 for t in scope_review_tasks if _task_matches_prefix(t, wanted_prefix))
        else:
            overall_done = len(scope_done_tasks)
            overall_review = len(scope_review_tasks)

    scope_active_nodes = [
        u
        for u in topo_order
        if _is_target_node(u)
        and bool(nodes[u].get("exists"))
        and is_active_task_file(u[0], str(nodes[u].get("file", "")))
        and str(nodes[u]["status"]) in ACTIVE_STATUS_ORDER
        and str(nodes[u]["status"]) not in SATISFIED_STATUSES
        and (focused or _matches_prefix(u))
    ]
    overall_open_nodes = [u for u in scope_active_nodes if u not in excluded_hold]
    overall_held = sum(1 for u in scope_active_nodes if u in excluded_hold)
    overall_ready_nodes = [
        u
        for u in overall_open_nodes
        if _is_ready_in_dag(nodes, prereqs, u, include_hold=include_hold)
    ]
    overall_ready = len(overall_ready_nodes)
    overall_open = len(overall_open_nodes)
    overall_blocked = overall_open - overall_ready
    overall_total = overall_done + overall_open
    overall_pct = round(100 * overall_done / overall_total) if overall_total > 0 else 0

    ready_by_status: dict[str, int] = {}
    for u in overall_ready_nodes:
        st_u = str(nodes[u]["status"])
        ready_by_status[st_u] = ready_by_status.get(st_u, 0) + 1
    ready_breakdown = [
        f"{ready_by_status[st_k]} {VALID_STATUSES[st_k]} {st_k}"
        for st_k in ACTIVE_STATUS_ORDER
        if ready_by_status.get(st_k, 0) > 0
    ]
    scope_lane_repos: set[Path] = {
        _project_dir_path(u[0]).resolve()
        for u in overall_open_nodes
        if u in overall_ready_nodes or str(nodes[u]["status"]) == "WIP"
    }
    scope_wavefront_threads = len(scope_lane_repos)
    if scope_wavefront_threads > 1:
        ready_breakdown.append(f"🧵 {scope_wavefront_threads} lanes")
    if ready_breakdown:
        ready_summary = f"🟢 {overall_ready} ready ({', '.join(ready_breakdown)})"
    else:
        ready_summary = f"🟢 {overall_ready} ready"
    open_summary_parts = [ready_summary]
    if overall_blocked > 0:
        open_summary_parts.append(f"⏳ {overall_blocked} blocked")
    if overall_held > 0:
        open_summary_parts.append(f"⏸️ {overall_held} held")
    if overall_review > 0:
        open_summary_parts.append(f"🔎 {overall_review} review")
    overall_header_plain = (
        f"{overall_pct}% · ✅ {overall_done}/{overall_total} · "
        f"{overall_open} open: {' · '.join(open_summary_parts)}"
    )
    sys.stdout.write(_style_overall_progress_header(overall_header_plain, use_color=use_color) + "\n\n")

    if ready:
        ready_tasks: list[tuple[Path, str]] = plan["ready_tasks"]  # type: ignore[assignment]
        if target_project is not None:
            ready_tasks = [u for u in ready_tasks if u[0] == target_project]
        if row_scoped:
            ready_tasks = [u for u in ready_tasks if _node_matches_filter(u)]
        if (target_project is not None or has_active_filter) and limit is not None:
            ready_tasks = ready_tasks[:limit]
        matching_held = [u for u in scoped_excluded_hold if _row_ok(u)]
        num_w_box[0] = len(str(max(1, len(ready_tasks))))
        f_note = _filter_note()
        if ready_tasks:
            ready_repos_in_view = {_project_dir_path(u[0]).resolve() for u in ready_tasks}
            show_lane_annotations = len(ready_repos_in_view) > 1 or scope_wavefront_threads > 1
            view_lane_by_node: dict[tuple[Path, str], int] = {}
            view_queue_pos_by_node: dict[tuple[Path, str], int] = {}
            if show_lane_annotations:
                seen_repo_counts: dict[Path, int] = {}
                next_view_lane = 1
                for u in ready_tasks:
                    r_dir = _project_dir_path(u[0]).resolve()
                    q_pos = repo_queue_pos_map.get(u, seen_repo_counts.get(r_dir, 0) + 1)
                    seen_repo_counts[r_dir] = max(seen_repo_counts.get(r_dir, 0) + 1, q_pos)
                    view_queue_pos_by_node[u] = q_pos
                    if u in lane_by_node:
                        view_lane_by_node[u] = lane_by_node[u]
                    elif q_pos == 1:
                        view_lane_by_node[u] = next_view_lane
                        next_view_lane += 1
            ready_lead_w = _compute_capped_col_width(
                [
                    _display_width(_lead_cell("", idx, str(nodes[u]["ref"])))
                    for idx, u in enumerate(ready_tasks, start=1)
                ]
            )
            ready_badge_w = _compute_status_col_width([_node_badge(u) for u in ready_tasks])
            sys.stdout.write("Ready tasks:\n")
            for idx, u in enumerate(ready_tasks, start=1):
                l_badge: str | None = None
                if show_lane_annotations:
                    if u in view_lane_by_node:
                        l_badge = f"[🧵 Lane {view_lane_by_node[u]}]"
                    else:
                        l_badge = f"[⏳ repo #{view_queue_pos_by_node.get(u, 2)}]"
                sys.stdout.write(
                    _format_row(
                        idx,
                        u,
                        show_downstream=True,
                        lead_col_width=ready_lead_w,
                        badge_col_width=ready_badge_w,
                        left_indent="",
                        lane_badge=l_badge,
                    )
                )
        elif matching_held:
            sys.stdout.write(
                f"Ready tasks: (none{f_note} — {len(matching_held)} held task(s); pass --include-hold to include)\n"
            )
        elif f_note:
            sys.stdout.write(f"Ready tasks: (none{f_note})\n")
        else:
            sys.stdout.write("Ready tasks: (none)\n")
    else:
        chains: list[list[tuple[Path, str]]] = plan["chains"]  # type: ignore[assignment]
        raw_chain_stats: list[dict[str, object]] = plan.get("chain_stats", [])  # type: ignore[assignment]
        if len(raw_chain_stats) == len(chains):
            chains_with_stats: list[tuple[list[tuple[Path, str]], dict[str, object]]] = list(
                zip(chains, raw_chain_stats)
            )
        else:
            chains_with_stats = [
                (
                    comp,
                    {
                        "open_count": len(comp),
                        "done_count": 0,
                        "total_tasks": len(comp),
                        "progress_pct": 0,
                    },
                )
                for comp in chains
            ]
        standalone: list[tuple[Path, str]] = plan["standalone"]  # type: ignore[assignment]

        def _chain_has_target_node(
            comp_nodes: list[tuple[Path, str]],
            st_info: dict[str, object],
        ) -> bool:
            open_list = st_info.get("open_nodes")
            if isinstance(open_list, list) and open_list:
                return any(u[0] == target_project for u in open_list)
            non_done = [u for u in comp_nodes if str(nodes[u]["status"]) not in SATISFIED_STATUSES]
            check_list = non_done if non_done else comp_nodes
            return any(u[0] == target_project for u in check_list)

        if target_project is not None:
            chains_with_stats = [
                (comp, st_info)
                for comp, st_info in chains_with_stats
                if _chain_has_target_node(comp, st_info)
            ]
            standalone = [u for u in standalone if u[0] == target_project]

        if row_scoped:
            scoped_chains: list[tuple[list[tuple[Path, str]], dict[str, object]]] = []
            for comp, st_info in chains_with_stats:
                f_comp = [u for u in comp if _node_matches_filter(u)]
                if f_comp:
                    scoped_chains.append((f_comp, st_info))
            chains_with_stats = scoped_chains
            standalone = [u for u in standalone if _node_matches_filter(u)]

        if (target_project is not None or has_active_filter) and limit is not None:
            rem = limit
            limited_chains_with_stats: list[tuple[list[tuple[Path, str]], dict[str, object]]] = []
            for comp, st_info in chains_with_stats:
                if rem <= 0:
                    break
                take = comp[:rem]
                limited_chains_with_stats.append((take, st_info))
                rem -= len(take)
            standalone = standalone[:rem] if rem > 0 else []
            chains_with_stats = limited_chains_with_stats
        matching_held = [u for u in scoped_excluded_hold if _row_ok(u)]
        if chains_with_stats or standalone:
            row_idx = 1
            wrote_section = False

            def _build_chain_tree(
                comp_nodes: list[tuple[Path, str]],
                st_info: dict[str, object],
            ) -> dict[str, object]:
                prebuilt = st_info.get("tree")
                if isinstance(prebuilt, dict) and comp_nodes == st_info.get("nodes"):
                    return prebuilt
                r_key = st_info.get("root")
                t_root: tuple[Path, str] = (
                    r_key
                    if isinstance(r_key, tuple) and r_key in nodes
                    else (comp_nodes[-1] if comp_nodes else (b_res, ""))
                )
                return build_chain_milestone_tree(
                    root=t_root,
                    display_nodes=comp_nodes,
                    nodes=nodes,
                    prereqs=prereqs,
                    done_nodes=done_nodes,
                    direct_done_deps=direct_done_deps,
                    done_graph_prereqs=done_graph_prereqs,
                    include_done=include_done,
                )

            def _is_done_subchain(ch_item: dict[str, object]) -> bool:
                if ch_item.get("kind") != "subchain":
                    return False
                m_node = ch_item.get("milestone")
                if not isinstance(m_node, tuple) or str(nodes.get(m_node, {}).get("status", "")) != "DONE":
                    return False
                if int(ch_item.get("open_count", 0)) != 0:
                    return False
                sub_nodes: set[tuple[Path, str]] = ch_item.get("subtree_nodes", {m_node})  # type: ignore[assignment]
                return all(str(nodes.get(su, {}).get("status", "")) == "DONE" for su in sub_nodes)

            def _should_collapse_done_subchain(
                ch_item: dict[str, object],
                seen_done_milestones: set[tuple[Path, str]],
            ) -> bool:
                if not _is_done_subchain(ch_item):
                    return False
                m_node: tuple[Path, str] = ch_item["milestone"]  # type: ignore[assignment]
                sub_nodes: set[tuple[Path, str]] = ch_item.get("subtree_nodes", {m_node})  # type: ignore[assignment]
                if any(_is_highlighted_node(su) or (has_active_filter and _node_matches_filter(su)) for su in sub_nodes):
                    return False
                return m_node in seen_done_milestones

            def _count_tree_rows(
                t_node: dict[str, object],
                seen_done: set[tuple[Path, str]],
            ) -> int:
                cnt = 0
                for ch_item in t_node.get("children", []):  # type: ignore[attr-defined]
                    if ch_item.get("kind") == "subchain":
                        m_node: tuple[Path, str] = ch_item["milestone"]  # type: ignore[assignment]
                        if _should_collapse_done_subchain(ch_item, seen_done):
                            seen_done.add(m_node)
                            continue
                        if _is_done_subchain(ch_item):
                            seen_done.add(m_node)
                        cnt += _count_tree_rows(ch_item, seen_done)
                    else:
                        cnt += 1
                return cnt

            def _collect_tree_nodes(
                t_node: dict[str, object],
                seen_done: set[tuple[Path, str]],
            ) -> list[tuple[Path, str]]:
                out_nodes: list[tuple[Path, str]] = []
                for ch_item in t_node.get("children", []):  # type: ignore[attr-defined]
                    if ch_item.get("kind") == "subchain":
                        m_node: tuple[Path, str] = ch_item["milestone"]  # type: ignore[assignment]
                        if _should_collapse_done_subchain(ch_item, seen_done):
                            seen_done.add(m_node)
                            continue
                        if _is_done_subchain(ch_item):
                            seen_done.add(m_node)
                        out_nodes.extend(_collect_tree_nodes(ch_item, seen_done))
                    else:
                        out_nodes.append(ch_item["node"])  # type: ignore[arg-type]
                return out_nodes

            chain_trees: list[dict[str, object]] = (
                [_build_chain_tree(c_nodes, c_info) for c_nodes, c_info in chains_with_stats]
                if tree
                else []
            )
            if tree:
                sim_seen_done_count: set[tuple[Path, str]] = set()
                total_rows = len(standalone) + sum(
                    _count_tree_rows(ct, sim_seen_done_count) for ct in chain_trees
                )
            else:
                total_rows = len(standalone) + sum(len(c_nodes) for c_nodes, _ in chains_with_stats)
            rendered_done_milestones: set[tuple[Path, str]] = set()
            num_w_box[0] = len(str(max(1, total_rows)))
            if tree:
                sim_seen_badges: set[tuple[Path, str]] = set()
                displayed_nodes: list[tuple[Path, str]] = []
                for ct in chain_trees:
                    displayed_nodes.extend(_collect_tree_nodes(ct, sim_seen_badges))
                displayed_nodes.extend(standalone)
                unified_badge_w = _compute_status_col_width([_node_badge(u) for u in displayed_nodes])
                flat_lead_w = _compute_capped_col_width(
                    [
                        _display_width(_lead_cell("", total_rows - len(standalone) + 1 + k, str(nodes[u]["ref"])))
                        for k, u in enumerate(standalone)
                    ]
                )
            else:
                flat_all_nodes: list[tuple[Path, str]] = []
                for comp, _ in chains_with_stats:
                    flat_all_nodes.extend(comp)
                flat_all_nodes.extend(standalone)
                flat_lead_w = _compute_capped_col_width(
                    [
                        _display_width(_lead_cell("", k, str(nodes[u]["ref"])))
                        for k, u in enumerate(flat_all_nodes, start=1)
                    ]
                )
                unified_badge_w = _compute_status_col_width([_node_badge(u) for u in flat_all_nodes])
            for chain_idx, (comp, st_info) in enumerate(chains_with_stats, start=1):
                if wrote_section:
                    sys.stdout.write("\n")
                pct = int(st_info.get("progress_pct", 0))
                done_c = int(st_info.get("done_count", 0))
                open_c = int(st_info.get("open_count", len(comp)))
                root_key = st_info.get("root")
                if isinstance(root_key, tuple) and root_key in nodes:
                    root_ref = str(st_info.get("root_ref") or nodes[root_key]["ref"])
                    root_title = str(st_info.get("root_title") or nodes[root_key]["title"])
                else:
                    fallback_root = comp[-1] if comp else None
                    root_ref = str(
                        st_info.get("root_ref")
                        or (
                            nodes[fallback_root]["ref"]
                            if fallback_root is not None and fallback_root in nodes
                            else ""
                        )
                    )
                    root_title = str(
                        st_info.get("root_title")
                        or (
                            nodes[fallback_root]["title"]
                            if fallback_root is not None and fallback_root in nodes
                            else ""
                        )
                    )
                also_in_map: dict[tuple[Path, str], list[str]] = st_info.get("also_in", {})  # type: ignore[assignment]
                chain_nodes = (
                    set(comp)
                    | set(st_info.get("nodes", []))  # type: ignore[arg-type]
                    | set(st_info.get("open_nodes", []))  # type: ignore[arg-type]
                    | set(st_info.get("done_nodes", set()))  # type: ignore[arg-type]
                )
                chain_highlighted = any(_is_highlighted_node(u) for u in chain_nodes)
                chain_dimmed = bool(
                    focused and has_active_filter and not any(_node_matches_filter(u) for u in chain_nodes)
                )
                total_c = done_c + open_c
                crit_steps = int(st_info.get("critical_path_steps", open_c))
                if crit_steps > 0 and crit_steps < open_c:
                    chain_stat_tag = f"{pct}% · {done_c}/{total_c} · ⚡ {crit_steps} steps ·"
                else:
                    chain_stat_tag = f"{pct}% · {done_c}/{total_c} ·"
                header_line = f"{chain_stat_tag} Chain {chain_idx} -> {root_ref}: {root_title}:\n"
                styled_hdr = _style_chain_header_line(
                    header_line,
                    is_external=chain_dimmed,
                    is_highlighted=chain_highlighted,
                    use_color=use_color,
                )
                if search_pat is not None and not chain_dimmed:
                    styled_hdr = _highlight_search_matches(styled_hdr, search_pat, use_color=use_color)
                sys.stdout.write(styled_hdr)

                if tree:
                    chain_tree = chain_trees[chain_idx - 1]
                    sim_seen_lead = set(rendered_done_milestones)

                    def _max_lead_width(
                        t_node: dict[str, object],
                        active_bars: list[bool],
                        sim_idx: int,
                    ) -> tuple[int, int]:
                        max_w = 0
                        ch_list: list[dict[str, object]] = t_node.get("children", [])  # type: ignore[assignment]
                        for c_i, ch_item in enumerate(ch_list):
                            is_last_c = c_i == len(ch_list) - 1
                            if ch_item.get("kind") == "subchain":
                                m_node: tuple[Path, str] = ch_item["milestone"]  # type: ignore[assignment]
                                if _should_collapse_done_subchain(ch_item, sim_seen_lead):
                                    sim_seen_lead.add(m_node)
                                    continue
                                if _is_done_subchain(ch_item):
                                    sim_seen_lead.add(m_node)
                                sub_w, sim_idx = _max_lead_width(
                                    ch_item,
                                    [*active_bars, not is_last_c],
                                    sim_idx,
                                )
                                if sub_w > max_w:
                                    max_w = sub_w
                            else:
                                u_node: tuple[Path, str] = ch_item["node"]  # type: ignore[assignment]
                                bars = "".join("│   " if b else "    " for b in active_bars)
                                is_closing = bool(ch_item.get("is_closing")) and is_last_c
                                conn = "└─► " if is_closing else ("└── " if is_last_c else "├── ")
                                cell = _lead_cell(f"{bars}{conn}", sim_idx, str(nodes[u_node]["ref"]))
                                cw = _display_width(cell)
                                if cw > max_w:
                                    max_w = cw
                                sim_idx += 1
                        return max_w, sim_idx

                    chain_lead_w, _ = _max_lead_width(chain_tree, [], row_idx)

                    def _render_chain_tree_children(
                        t_node: dict[str, object],
                        active_bars: list[bool],
                        cur_idx: int,
                    ) -> int:
                        ch_list: list[dict[str, object]] = t_node.get("children", [])  # type: ignore[assignment]
                        for c_i, ch_item in enumerate(ch_list):
                            is_last_c = c_i == len(ch_list) - 1
                            bars = "".join("│   " if b else "    " for b in active_bars)
                            if ch_item.get("kind") == "subchain":
                                m_node: tuple[Path, str] = ch_item["milestone"]  # type: ignore[assignment]
                                m_ref = str(ch_item.get("milestone_ref") or nodes[m_node]["ref"])
                                m_title = str(ch_item.get("milestone_title") or nodes[m_node]["title"])
                                m_pct = int(ch_item.get("progress_pct", 0))
                                m_done = int(ch_item.get("done_count", 0))
                                m_open = int(ch_item.get("open_count", 0))
                                sub_nodes: set[tuple[Path, str]] = ch_item.get("subtree_nodes", {m_node})  # type: ignore[assignment]
                                sub_hl = any(_is_highlighted_node(su) for su in sub_nodes)
                                sub_dim = bool(
                                    focused and has_active_filter and not any(_node_matches_filter(su) for su in sub_nodes)
                                )
                                collapsed_done = _should_collapse_done_subchain(ch_item, rendered_done_milestones)
                                if _is_done_subchain(ch_item):
                                    rendered_done_milestones.add(m_node)
                                sub_conn = "└── " if is_last_c else "├── "
                                sub_prefix = f"  {bars}{sub_conn}"
                                sub_cont_bars = "".join(
                                    "│   " if b else "    " for b in [*active_bars, not is_last_c]
                                )
                                sub_cont_prefix = f"  {sub_cont_bars}" if sub_cont_bars.strip() else "    "
                                m_total = m_done + m_open
                                sub_stat_tag = f"{m_pct}% · {m_done}/{m_total} ·"
                                if collapsed_done:
                                    sub_desc = f"{sub_stat_tag} Sub-chain -> {m_ref}: {m_title} (✅ DONE — see above)"
                                else:
                                    sub_desc = f"{sub_stat_tag} Sub-chain -> {m_ref}: {m_title}:"
                                sub_hdr = (
                                    _wrap_table_row(
                                        sub_prefix,
                                        sub_desc,
                                        term_width,
                                        cont_prefix=sub_cont_prefix,
                                    )
                                    + "\n"
                                )
                                styled_sub = _style_chain_header_line(
                                    sub_hdr,
                                    is_external=sub_dim,
                                    is_done=(str(nodes[m_node]["status"]) == "DONE"),
                                    is_highlighted=sub_hl,
                                    use_color=use_color,
                                )
                                if search_pat is not None and not sub_dim:
                                    styled_sub = _highlight_search_matches(styled_sub, search_pat, use_color=use_color)
                                sys.stdout.write(styled_sub)
                                if not collapsed_done:
                                    cur_idx = _render_chain_tree_children(
                                        ch_item,
                                        [*active_bars, not is_last_c],
                                        cur_idx,
                                    )
                            else:
                                u_node: tuple[Path, str] = ch_item["node"]  # type: ignore[assignment]
                                is_closing = bool(ch_item.get("is_closing")) and is_last_c
                                conn = "└─► " if is_closing else ("└── " if is_last_c else "├── ")
                                t_pref = f"{bars}{conn}"
                                row_bars = [*active_bars, not is_last_c]
                                cont_bars_str = "".join("│   " if b else "    " for b in row_bars)
                                c_pref = f"  {cont_bars_str}" if any(row_bars) else None
                                sys.stdout.write(
                                    _format_row(
                                        cur_idx,
                                        u_node,
                                        also_in_refs=also_in_map.get(u_node),
                                        tree_prefix=t_pref,
                                        cont_prefix=c_pref,
                                        lead_col_width=chain_lead_w,
                                        badge_col_width=unified_badge_w,
                                        left_indent="  ",
                                        wrap_lead=False,
                                    )
                                )
                                cur_idx += 1
                        return cur_idx
                    row_idx = _render_chain_tree_children(chain_tree, [], row_idx)
                else:
                    for fu in comp:
                        sys.stdout.write(
                            _format_row(
                                row_idx,
                                fu,
                                also_in_refs=also_in_map.get(fu),
                                lead_col_width=flat_lead_w,
                                badge_col_width=unified_badge_w,
                                left_indent="",
                            )
                        )
                        row_idx += 1
                wrote_section = True
            if standalone:
                if wrote_section:
                    sys.stdout.write("\n")
                sys.stdout.write("Standalone tasks:\n")
                for u in standalone:
                    sys.stdout.write(
                        _format_row(
                            row_idx,
                            u,
                            lead_col_width=flat_lead_w,
                            badge_col_width=unified_badge_w,
                            left_indent="",
                        )
                    )
                    row_idx += 1
        elif matching_held:
            f_note = _filter_note()
            sys.stdout.write(
                f"Chain: (none{f_note} — {len(matching_held)} held task(s); pass --include-hold to include)\n"
            )
        elif _filter_note():
            sys.stdout.write(f"Chain: (none{_filter_note()})\n")
        else:
            sys.stdout.write("Chain: (none)\n")

    if held_paths:
        sys.stdout.write("\nHeld branches:\n")
        for path in held_paths:
            parts: list[str] = []
            for k in path:
                is_ext_dim, is_loc_dim = _node_dim_style(k)
                st_k = str(nodes[k]["status"])
                token = _style_task_row(
                    f"{nodes[k]['ref']} ({st_k})",
                    is_external=is_ext_dim,
                    is_dimmed=is_loc_dim,
                    is_done=(st_k == "DONE"),
                    is_canceled=(st_k == "CANCELED"),
                    is_highlighted=_is_highlighted_node(k),
                    search_pat=(search_pat if not (is_ext_dim or is_loc_dim) else None),
                    use_color=use_color,
                )
                parts.append(token)
            rendered = " -> ".join(parts)
            sys.stdout.write(f"  {rendered}\n")

    if focus is not None and len(focus) == 1:
        f_dir, raw_f_tid = focus[0]
        f_tid = raw_f_tid[2:].strip().upper() if raw_f_tid.startswith(".:") else raw_f_tid.split(":")[-1].strip().upper()
        cand_key = (f_dir.resolve(), f_tid)
        if cand_key not in nodes or not nodes[cand_key].get("exists"):
            matched_nodes = [u for u in nodes if _is_focus_node(u) and nodes[u].get("exists")]
            if len(matched_nodes) == 1:
                f_dir, f_tid = matched_nodes[0]
        f_dag = build_dependency_dag(base_dir, f_dir, f_tid, explicit_dir=explicit_dir, stop_at_done=True)
        f_nodes: dict[tuple[Path, str], dict[str, object]] = f_dag["nodes"]  # type: ignore[assignment]
        f_root: tuple[Path, str] = f_dag["root"]  # type: ignore[assignment]
        if f_nodes[f_root]["exists"] and not f_dag["syntax_errors"] and not f_dag["cycle"]:
            f_next = _first_actionable_in_dag(f_dag)
            sys.stdout.write(f"\nNext actionable: {f_next or 'none'}\n")

    return 1 if had_blocker_error else 0
