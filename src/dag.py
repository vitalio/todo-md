from __future__ import annotations

def _missing_project_name(ndir: Path) -> str | None:
    parts = ndir.parts
    if "__missing_project__" in parts:
        idx = parts.index("__missing_project__")
        return "/".join(parts[idx + 1 :]) or None
    return None


def _make_task_map_loader():
    shared = _ACTIVE_DISCOVERY
    task_cache: dict[Path, dict[str, dict[str, object]]] = (
        shared.task_maps if shared is not None else {}
    )

    def _task_map(proj_dir: Path) -> dict[str, dict[str, object]]:
        p_res = proj_dir.resolve()
        if p_res not in task_cache:
            mapping: dict[str, dict[str, object]] = {}
            if is_todo_project(p_res):
                for t in collect_all_tasks(p_res):
                    mapping[str(t["id"]).upper()] = t
            task_cache[p_res] = mapping
        return task_cache[p_res]

    return _task_map


def _make_ref_resolver(
    base_resolved: Path,
    ws_resolved: Path,
    explicit_dir: str | None = None,
    alias_lookup: dict[str, Path] | None = None,
    project_lookup: dict[str, Path] | None = None,
    base_has_cfg: bool = False,
):
    ref_dir_cache: dict[tuple[Path, str], Path] = {}

    def _resolve_ref(cur_dir: Path, ref: str) -> tuple[Path, str]:
        pm = PROJECT_TASK_RE.match(ref)
        if pm:
            c_res = cur_dir.resolve()
            proj_name = pm.group(1).strip().replace("\\", "/").strip("/")
            tid = pm.group(2).upper()
            r_key = (c_res, proj_name)
            cand = ref_dir_cache.get(r_key)
            if cand is None:
                c_explicit = explicit_dir if c_res == base_resolved else str(c_res)
                c_has_cfg = has_todo_projects_config(c_res, explicit_dir=c_explicit)
                if alias_lookup is not None and c_res == base_resolved and proj_name in alias_lookup:
                    cand = alias_lookup[proj_name]
                else:
                    ext_alias = (
                        lookup_external_alias(c_res, ws_resolved, proj_name)
                        if c_has_cfg
                        else None
                    )
                    if ext_alias is not None and is_todo_project(ext_alias):
                        cand = ext_alias
                    elif project_lookup is not None and c_has_cfg and base_has_cfg and proj_name in project_lookup:
                        cand = project_lookup[proj_name]
                    else:
                        cand = c_res / "__missing_project__" / proj_name
                ref_dir_cache[r_key] = cand
            return cand, tid
        return cur_dir.resolve(), ref.upper()

    return _resolve_ref


def _make_ref_formatter(
    base_resolved: Path,
    ws_resolved: Path,
    disp_resolved: Path,
    disp_is_proj: bool,
):
    fmt_ref_cache: dict[tuple[Path, str], str] = {}

    def _format_ref(node_key: tuple[Path, str]) -> str:
        cached = fmt_ref_cache.get(node_key)
        if cached is not None:
            return cached
        ndir, ntid = node_key
        missing_proj = _missing_project_name(ndir)
        if missing_proj is not None:
            res = f"{missing_proj}:{ntid}"
        elif disp_is_proj and ndir == disp_resolved:
            res = ntid
        else:
            res = f"{project_display_name(ndir, ws_resolved, base_resolved)}:{ntid}"
        fmt_ref_cache[node_key] = res
        return res

    return _format_ref


def _find_dag_cycle(
    in_degree: dict[tuple[Path, str], int],
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]],
    nodes: dict[tuple[Path, str], dict[str, object]],
    order_idx: dict[tuple[Path, str], int],
) -> list[str]:
    cyclic_nodes = {u for u, deg in in_degree.items() if deg > 0}
    if not cyclic_nodes:
        return []
    state: dict[tuple[Path, str], int] = {}
    stack: list[tuple[Path, str]] = []

    def _find_cycle(u: tuple[Path, str]) -> list[tuple[Path, str]] | None:
        state[u] = 1
        stack.append(u)
        for nxt in prereqs[u]:
            if nxt not in cyclic_nodes:
                continue
            st_nxt = state.get(nxt, 0)
            if st_nxt == 1:
                idx_start = stack.index(nxt)
                return list(reversed(stack[idx_start:] + [nxt]))
            if st_nxt == 0:
                res = _find_cycle(nxt)
                if res:
                    return res
        stack.pop()
        state[u] = 2
        return None

    ordered_cyclic = sorted(
        cyclic_nodes,
        key=lambda k: (order_idx.get(k, 0), str(nodes[k]["ref"]), k[0].as_posix(), k[1]),
    )
    for start_node in ordered_cyclic:
        if state.get(start_node, 0) == 0:
            found_cyc = _find_cycle(start_node)
            if found_cyc:
                return [str(nodes[k]["ref"]) for k in found_cyc]
    return []


def resolve_dependency_statuses(
    base_dir: Path,
    deps: list[str],
    explicit_dir: str | None = None,
) -> list[tuple[str, str, str]]:
    results: list[tuple[str, str, str]] = []
    b_res = base_dir.resolve()
    ws_resolved = _workspace_root_cached(base_dir, explicit_dir=explicit_dir).resolve()
    _task_map = _make_task_map_loader()
    _resolve_ref = _make_ref_resolver(b_res, ws_resolved, explicit_dir=explicit_dir)
    for ref in deps:
        target_dir, tid = _resolve_ref(b_res, ref)
        t = None if _missing_project_name(target_dir) is not None else _task_map(target_dir).get(tid)
        if t is None:
            results.append((ref, "MISSING", ""))
        else:
            st = str(t["status"])
            results.append((ref, st, VALID_STATUSES.get(st, "")))
    return results


def build_dependency_dag(
    base_dir: Path,
    target_dir: Path,
    task_id: str,
    explicit_dir: str | None = None,
    stop_at_done: bool = False,
) -> dict[str, object]:
    ws_resolved = _workspace_root_cached(base_dir, explicit_dir=explicit_dir).resolve()
    disp_resolved = base_dir.resolve()
    disp_is_proj = is_todo_project(disp_resolved)
    _task_map = _make_task_map_loader()
    _resolve_ref = _make_ref_resolver(disp_resolved, ws_resolved, explicit_dir=explicit_dir)
    _format_ref = _make_ref_formatter(disp_resolved, ws_resolved, disp_resolved, disp_is_proj)

    root = (target_dir.resolve(), task_id.strip().upper())
    nodes: dict[tuple[Path, str], dict[str, object]] = {}
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    prereq_sets: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    order_idx: dict[tuple[Path, str], int] = {}
    syntax_errors: list[str] = []
    scanned_struct_dirs: set[Path] = set()

    def _scan_dir_structure(ndir: Path) -> None:
        n_res = ndir.resolve()
        if n_res in scanned_struct_dirs or _missing_project_name(ndir) is not None or not is_todo_project(n_res):
            return
        scanned_struct_dirs.add(n_res)
        file_errs = scan_read_view_task_file_errors(n_res)
        if not file_errs:
            return
        if disp_is_proj and n_res == disp_resolved:
            syntax_errors.extend(file_errs)
        else:
            plabel = project_display_name(n_res, ws_resolved, disp_resolved)
            syntax_errors.extend(f"[{plabel}] {e}" for e in file_errs)

    def _ensure_node_slot(k: tuple[Path, str]) -> None:
        if k not in prereqs:
            prereqs[k] = []
            prereq_sets[k] = set()

    def _add_prereq(node: tuple[Path, str], dep: tuple[Path, str]) -> None:
        _ensure_node_slot(node)
        _ensure_node_slot(dep)
        if dep not in prereq_sets[node]:
            prereq_sets[node].add(dep)
            prereqs[node].append(dep)

    def _visit(node_key: tuple[Path, str]) -> None:
        if node_key in nodes:
            return
        ndir, ntid = node_key
        _scan_dir_structure(ndir)
        _ensure_node_slot(node_key)
        tdict = _task_map(ndir).get(ntid)
        if tdict is None:
            missing_title = "(missing task)" if is_todo_project(ndir) else "(unknown project)"
            nodes[node_key] = {
                "id": ntid,
                "status": "MISSING",
                "emoji": "",
                "title": missing_title,
                "exists": False,
                "ref": _format_ref(node_key),
            }
            order_idx[node_key] = len(order_idx)
            return

        st = str(tdict["status"])
        nodes[node_key] = {
            **tdict,
            "exists": True,
            "ref": _format_ref(node_key),
        }
        clauses, errs = parse_dependency_clauses(str(tdict["section"]))
        for err in errs:
            syntax_errors.append(f"{_format_ref(node_key)}: {err}")

        if stop_at_done and st in SATISFIED_STATUSES:
            done_refs_to_visit: list[tuple[Path, str]] = []
            for clause in clauses:
                resolved_stages = [[_resolve_ref(ndir, r) for r in stage] for stage in clause]
                for i, stage_keys in enumerate(resolved_stages):
                    for k in stage_keys:
                        kt = _task_map(k[0]).get(k[1])
                        if kt is not None and str(kt["status"]) in SATISFIED_STATUSES:
                            _add_prereq(node_key, k)
                            done_refs_to_visit.append(k)
                            if i > 0:
                                for prev_k in resolved_stages[i - 1]:
                                    pt = _task_map(prev_k[0]).get(prev_k[1])
                                    if pt is not None and str(pt["status"]) in SATISFIED_STATUSES:
                                        _add_prereq(k, prev_k)
            for k in done_refs_to_visit:
                _visit(k)
            order_idx[node_key] = len(order_idx)
            return

        to_visit: list[tuple[Path, str]] = []
        for clause in clauses:
            resolved_stages = [[_resolve_ref(ndir, r) for r in stage] for stage in clause]
            for i, stage_keys in enumerate(resolved_stages):
                for k in stage_keys:
                    _add_prereq(node_key, k)
                    to_visit.append(k)
                    if i > 0:
                        for prev_k in resolved_stages[i - 1]:
                            _add_prereq(k, prev_k)
        for k in to_visit:
            _visit(k)
        order_idx[node_key] = len(order_idx)

    _visit(root)

    in_degree: dict[tuple[Path, str], int] = {u: len(prereqs[u]) for u in nodes}
    dependents: dict[tuple[Path, str], list[tuple[Path, str]]] = {u: [] for u in nodes}
    for u in nodes:
        for p in prereqs[u]:
            dependents[p].append(u)

    avail: list[tuple[int, str, tuple[Path, str]]] = [
        (order_idx.get(u, 0), str(nodes[u]["ref"]), u)
        for u in nodes
        if in_degree[u] == 0
    ]
    heapq.heapify(avail)
    topo_order: list[tuple[Path, str]] = []
    while avail:
        _, _, u = heapq.heappop(avail)
        topo_order.append(u)
        for v in dependents[u]:
            in_degree[v] -= 1
            if in_degree[v] == 0:
                heapq.heappush(avail, (order_idx.get(v, 0), str(nodes[v]["ref"]), v))

    cycle = _find_dag_cycle(in_degree, prereqs, nodes, order_idx) if len(topo_order) < len(nodes) else []

    return {
        "root": root,
        "nodes": nodes,
        "prereqs": prereqs,
        "topo_order": topo_order,
        "cycle": cycle,
        "syntax_errors": syntax_errors,
    }


def _first_actionable_in_dag(
    dag: dict[str, object],
    prefix: str | None = None,
    status: frozenset[str] | None = None,
) -> str | None:
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["prereqs"]  # type: ignore[assignment]
    topo_order: list[tuple[Path, str]] = dag["topo_order"]  # type: ignore[assignment]
    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    for u in topo_order:
        nd = nodes[u]
        st = str(nd["status"])
        if st not in ACTIVE_STATUS_ORDER or st in SATISFIED_STATUSES:
            continue
        if status is not None and st not in status:
            continue
        if wanted_prefix is not None and not _task_matches_prefix(nd, wanted_prefix):
            continue
        blockers = [p for p in prereqs[u] if str(nodes[p]["status"]) not in SATISFIED_STATUSES]
        if not blockers:
            return str(nd["ref"])
    return None


def _task_dag(
    base_dir: Path,
    task: dict[str, object],
    explicit_dir: str | None = None,
) -> dict[str, object] | None:
    if str(task.get("status", "")) not in ACTIVE_STATUS_ORDER:
        return None
    dag = build_dependency_dag(
        base_dir,
        base_dir,
        str(task["id"]),
        explicit_dir=explicit_dir,
        stop_at_done=True,
    )
    if dag["syntax_errors"] or dag["cycle"]:
        return None
    return dag


def _dag_blocked_suffix(dag: dict[str, object]) -> str:
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["prereqs"]  # type: ignore[assignment]
    root_key: tuple[Path, str] = dag["root"]  # type: ignore[assignment]
    anc_cache: dict[tuple[Path, str], set[tuple[Path, str]]] = {}

    def _unres_ancestors(u: tuple[Path, str]) -> set[tuple[Path, str]]:
        if u not in anc_cache:
            found: set[tuple[Path, str]] = set()
            for p in prereqs.get(u, []):
                if str(nodes[p]["status"]) not in SATISFIED_STATUSES:
                    found.add(p)
                    found.update(_unres_ancestors(p))
            anc_cache[u] = found
        return anc_cache[u]

    def _reduced_unres_prereqs(u: tuple[Path, str]) -> list[tuple[Path, str]]:
        raw = [p for p in prereqs.get(u, []) if str(nodes[p]["status"]) not in SATISFIED_STATUSES]
        return [
            p
            for p in raw
            if not any(p in _unres_ancestors(other) for other in raw if other != p)
        ]

    def _paths_to(u: tuple[Path, str]) -> list[list[tuple[Path, str]]]:
        ups = _reduced_unres_prereqs(u)
        if not ups:
            return [[u]]
        out: list[list[tuple[Path, str]]] = []
        for p in ups:
            for sub_path in _paths_to(p):
                out.append(sub_path + [u])
        return out

    chain_strs: list[str] = []
    seen_chains: set[str] = set()
    for direct_blocker in _reduced_unres_prereqs(root_key):
        for path_nodes in _paths_to(direct_blocker):
            rendered = " -> ".join(
                f"{nodes[k]['ref']} ({nodes[k]['status']})" for k in path_nodes
            )
            if rendered not in seen_chains:
                seen_chains.add(rendered)
                chain_strs.append(rendered)
    return f" [blocked: {', '.join(chain_strs)}]" if chain_strs else ""


def _is_task_blocked(
    base_dir: Path,
    task: dict[str, object],
    explicit_dir: str | None = None,
) -> bool:
    sec = str(task["section"])
    _, syntax_errs = parse_dependency_clauses(sec)
    if syntax_errs:
        return True
    deps = parse_task_dependencies(sec)
    if deps:
        resolved = resolve_dependency_statuses(base_dir, deps, explicit_dir=explicit_dir)
        if any(st not in SATISFIED_STATUSES for _, st, _ in resolved):
            return True
    dag = _task_dag(base_dir, task, explicit_dir=explicit_dir)
    if dag is None:
        return False
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["prereqs"]  # type: ignore[assignment]
    root_key: tuple[Path, str] = dag["root"]  # type: ignore[assignment]
    return any(str(nodes[p]["status"]) not in SATISFIED_STATUSES for p in prereqs.get(root_key, []))


def compute_unblock_counts(
    nodes: dict[tuple[Path, str], dict[str, object]],
    dependents: dict[tuple[Path, str], list[tuple[Path, str]]],
    allowed: set[tuple[Path, str]] | None = None,
) -> dict[tuple[Path, str], int]:
    unblocks: dict[tuple[Path, str], int] = {}
    for u in nodes:
        if allowed is not None and u not in allowed:
            continue
        visited: set[tuple[Path, str]] = set()
        stack = list(dependents.get(u, []))
        while stack:
            cur = stack.pop()
            if cur == u or cur in visited:
                continue
            if allowed is not None and cur not in allowed:
                continue
            visited.add(cur)
            for nxt in dependents.get(cur, []):
                if nxt != u and nxt not in visited and (allowed is None or nxt in allowed):
                    stack.append(nxt)
        unblocks[u] = len(visited)
    return unblocks


def _is_ready_in_dag(
    nodes: dict[tuple[Path, str], dict[str, object]],
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]],
    u: tuple[Path, str],
    include_hold: bool = False,
) -> bool:
    st = str(nodes[u]["status"])
    if st not in ACTIVE_STATUS_ORDER or st in SATISFIED_STATUSES:
        return False
    if not include_hold and st == "HOLD":
        return False
    return not any(str(nodes[p]["status"]) not in SATISFIED_STATUSES for p in prereqs.get(u, []))


@_discovery_scoped
def find_newly_unblocked_tasks(
    completed_dir: Path,
    completed_id: str,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> list[str]:
    comp_res = completed_dir.resolve()
    comp_tid = completed_id.strip().upper()
    active_base = (
        base_dir.resolve()
        if base_dir is not None
        else resolve_target_dir(explicit_dir)
    )
    active_has_cfg = has_todo_projects_config(active_base, explicit_dir=explicit_dir)
    comp_explicit = explicit_dir if comp_res == active_base else str(comp_res)
    comp_has_cfg = has_todo_projects_config(comp_res, explicit_dir=comp_explicit)
    context_dir = active_base if active_has_cfg else comp_res
    context_explicit = explicit_dir if context_dir == active_base else comp_explicit
    ws_res = _workspace_root_cached(context_dir, explicit_dir=context_explicit).resolve()

    candidate_dirs: list[Path] = []
    seen_dirs: set[Path] = set()

    def _add_project(p: Path) -> None:
        p_res = p.resolve()
        if p_res not in seen_dirs and is_todo_project(p_res):
            seen_dirs.add(p_res)
            candidate_dirs.append(p_res)

    _add_project(comp_res)
    if comp_has_cfg:
        for p_cfg in read_configured_todo_projects(
            comp_res, _workspace_root_cached(comp_res, explicit_dir=comp_explicit)
        ):
            _add_project(canonical_project_target(p_cfg))
    if active_has_cfg:
        active_cfg = [
            canonical_project_target(p_cfg)
            for p_cfg in read_configured_todo_projects(active_base, ws_res)
        ]
        if comp_res == active_base or comp_res in active_cfg or _project_dir_path(comp_res) == _project_dir_path(active_base):
            _add_project(active_base)
            for p_cfg in active_cfg:
                _add_project(p_cfg)

    local_ref_dir = active_base if is_standalone_file_mode() else comp_res

    def _format_unblocked_ref(proj_dir: Path, tid: str) -> str:
        if proj_dir == local_ref_dir:
            return tid
        return f"{project_display_name(proj_dir, ws_res, context_dir)}:{tid}"

    unblocked: list[str] = []
    seen_refs: set[str] = set()
    for proj_dir in candidate_dirs:
        todo_path = active_task_path(proj_dir)
        if not todo_path.is_file():
            continue
        proj_explicit = explicit_dir if _project_dir_path(proj_dir) == _project_dir_path(active_base) else str(_project_dir_path(proj_dir))
        proj_has_cfg = has_todo_projects_config(proj_dir, explicit_dir=proj_explicit)
        proj_ws = (
            _workspace_root_cached(proj_dir, explicit_dir=proj_explicit).resolve()
            if proj_has_cfg
            else _project_dir_path(proj_dir)
        )
        for t in parse_task_file(todo_path):
            tid = str(t["id"]).upper()
            if proj_dir == comp_res and tid == comp_tid:
                continue
            if str(t["status"]) in SATISFIED_STATUSES:
                continue
            sec = str(t["section"])
            _, syntax_errs = parse_dependency_clauses(sec)
            if syntax_errs:
                continue
            deps = parse_task_dependencies(sec)
            if not deps:
                continue
            references_completed = False
            for ref in deps:
                pm = PROJECT_TASK_RE.match(ref)
                if pm:
                    if not proj_has_cfg:
                        continue
                    p_name = pm.group(1).strip().replace("\\", "/").strip("/")
                    dep_tid = pm.group(2).upper()
                    ext_target = lookup_external_alias(proj_dir, proj_ws, p_name)
                    if ext_target is not None and ext_target == comp_res and dep_tid == comp_tid:
                        references_completed = True
                        break
                else:
                    if proj_dir == comp_res and ref.upper() == comp_tid:
                        references_completed = True
                        break
            if not references_completed:
                continue
            resolved = resolve_dependency_statuses(proj_dir, deps, explicit_dir=proj_explicit)
            if resolved and all(st in SATISFIED_STATUSES for _, st, _ in resolved):
                label = _format_unblocked_ref(proj_dir, tid)
                if label not in seen_refs:
                    seen_refs.add(label)
                    unblocked.append(label)
    return unblocked


def _validate_task_dependency_graph(
    base_dir: Path,
    todo_path: Path,
    arch_path: Path,
    parsed_by_path: dict[Path, list[dict[str, object]]],
    local_ids: set[str],
    explicit_dir: str | None = None,
) -> list[str]:
    errors: list[str] = []
    ws_root = _workspace_root_cached(base_dir, explicit_dir=explicit_dir)
    is_orchestrator = has_todo_projects_config(base_dir, explicit_dir=explicit_dir)
    shared = _ACTIVE_DISCOVERY
    task_cache: dict[Path, dict[str, dict[str, object]]] = (
        shared.task_maps if shared is not None else {}
    )
    b_res_val = base_dir.resolve()
    if is_todo_project(b_res_val) and b_res_val not in task_cache:
        local_map: dict[str, dict[str, object]] = {}
        for fpath in (todo_path, arch_path):
            for pt in parsed_by_path.get(fpath, []):
                local_map[str(pt["id"]).upper()] = pt
        task_cache[b_res_val] = local_map

    def _proj_task_ids(proj_dir: Path) -> dict[str, dict[str, object]]:
        p_res = proj_dir.resolve()
        if p_res not in task_cache:
            mapping: dict[str, dict[str, object]] = {}
            if is_todo_project(p_res):
                for pt in collect_all_tasks(p_res):
                    mapping[str(pt["id"]).upper()] = pt
            task_cache[p_res] = mapping
        return task_cache[p_res]

    for fpath in (todo_path, arch_path):
        if fpath not in parsed_by_path:
            continue
        fname = fpath.name
        is_active_file = fpath == todo_path
        for t in parsed_by_path[fpath]:
            sec = str(t["section"])
            if not is_active_file and not COMPACT_ARCHIVE_LINE_RE.match(sec):
                continue
            tid = str(t["id"]).upper()
            lineno = int(t["line"])
            clauses, syntax_errs = parse_dependency_clauses(sec)
            for serr in syntax_errs:
                errors.append(f"{fname}:{lineno}: task {tid} has dependency syntax error: {serr}")
            checked_refs: set[str] = set()
            for clause in clauses:
                for stage in clause:
                    for ref in stage:
                        if ref in checked_refs:
                            continue
                        checked_refs.add(ref)
                        pm = PROJECT_TASK_RE.match(ref)
                        if pm:
                            proj_name = pm.group(1).strip().replace("\\", "/").strip("/")
                            target_tid = pm.group(2).upper()
                            if not proj_name or ".." in proj_name.split("/"):
                                errors.append(f"{fname}:{lineno}: task {tid} has invalid dependency reference {ref!r}")
                                continue
                            if not is_orchestrator:
                                errors.append(
                                    f"{fname}:{lineno}: task {tid} has cross-project dependency {ref!r} in a "
                                    "non-orchestrator repository (keep cross-project dependencies in the "
                                    "workspace orchestrator repository with .todo_projects)"
                                )
                                continue
                            ext_dir = lookup_external_alias(base_dir, ws_root, proj_name)
                            target_dir = canonical_project_target(ext_dir) if ext_dir is not None else None
                            if target_dir is None or not is_todo_project(target_dir):
                                errors.append(f"{fname}:{lineno}: task {tid} depends on unknown project in {ref!r}")
                                continue
                            if target_tid not in _proj_task_ids(target_dir):
                                errors.append(f"{fname}:{lineno}: task {tid} depends on missing task {ref!r}")
                            elif target_dir == b_res_val and target_tid == tid:
                                errors.append(f"{fname}:{lineno}: task {tid} cannot depend on itself")
                        elif re.fullmatch(r"[A-Za-z]\d+", ref):
                            target_tid = ref.upper()
                            if target_tid == tid:
                                errors.append(f"{fname}:{lineno}: task {tid} cannot depend on itself")
                            elif target_tid not in local_ids:
                                errors.append(f"{fname}:{lineno}: task {tid} depends on missing task {ref!r}")
                        else:
                            errors.append(f"{fname}:{lineno}: task {tid} has invalid dependency reference {ref!r}")
            if is_active_file and is_orchestrator:
                for clause in clauses:
                    if len(clause) < 2:
                        continue
                    stage_infos: list[tuple[str, bool, str]] = []
                    for stage in clause:
                        for ref in stage:
                            pm = PROJECT_TASK_RE.match(ref)
                            if pm:
                                p_name = pm.group(1).strip().replace("\\", "/").strip("/")
                                r_tid = pm.group(2).upper()
                                ext_d = lookup_external_alias(base_dir, ws_root, p_name)
                                t_dir = canonical_project_target(ext_d) if ext_d is not None else None
                                is_local_orch = t_dir == b_res_val
                            else:
                                r_tid = ref.upper()
                                is_local_orch = True
                            stage_infos.append((ref, is_local_orch, r_tid))
                    for i, (left_ref, left_local, left_tid) in enumerate(stage_infos):
                        if not left_local or left_tid.startswith("D"):
                            continue
                        for right_ref, right_local, _ in stage_infos[i + 1 :]:
                            if not right_local:
                                errors.append(
                                    f"{fname}:{lineno}: task {tid} has non-D* orchestrator coordination task "
                                    f"{left_ref} before child task {right_ref} in '->' sequence "
                                    "(child repositories must not be blocked by parent coordination tasks)"
                                )
                                break
            if clauses:
                dag = build_dependency_dag(base_dir, base_dir, tid, explicit_dir=explicit_dir, stop_at_done=False)
                if dag["cycle"]:
                    errors.append(f"{fname}:{lineno}: task {tid} has dependency cycle: {' -> '.join(dag['cycle'])}")
    return errors
