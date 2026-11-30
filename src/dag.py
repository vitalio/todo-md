def _missing_project_name(ndir: Path) -> str | None:
    parts = ndir.parts
    if "__missing_project__" in parts:
        idx = parts.index("__missing_project__")
        return "/".join(parts[idx + 1 :]) or None
    return None

def resolve_dependency_statuses(
    base_dir: Path,
    deps: list[str],
    explicit_dir: str | None = None,
) -> list[tuple[str, str, str]]:
    results: list[tuple[str, str, str]] = []
    ws_root = _workspace_root_cached(base_dir, explicit_dir=explicit_dir)
    shared = _ACTIVE_DISCOVERY
    task_cache: dict[Path, dict[str, dict[str, object]]] = (
        shared.task_maps if shared is not None else {}
    )

    def _task_map(proj_dir: Path) -> dict[str, dict[str, object]]:
        p_res = proj_dir.resolve()
        if p_res not in task_cache:
            mapping: dict[str, dict[str, object]] = {}
            for t in collect_all_tasks(p_res):
                mapping[str(t["id"]).upper()] = t
            task_cache[p_res] = mapping
        return task_cache[p_res]

    for ref in deps:
        pm = PROJECT_TASK_RE.match(ref)
        if pm:
            proj_name, tid = pm.group(1).strip().replace("\\", "/").strip("/"), pm.group(2).upper()
            ext_dir = (
                lookup_external_alias(base_dir, ws_root, proj_name)
                if has_todo_projects_config(base_dir, explicit_dir=explicit_dir)
                else None
            )
            if ext_dir is None or not is_todo_project(ext_dir):
                results.append((ref, "MISSING", ""))
                continue
            target_dir = ext_dir
        else:
            target_dir = base_dir
            tid = ref.upper()
        t = _task_map(target_dir).get(tid)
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
    ws_root = _workspace_root_cached(base_dir, explicit_dir=explicit_dir)
    ws_resolved = ws_root.resolve()
    disp_resolved = base_dir.resolve()
    shared = _ACTIVE_DISCOVERY
    disp_is_proj = is_todo_project(disp_resolved)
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

    ref_dir_cache: dict[tuple[Path, str], Path] = {}
    fmt_ref_cache: dict[tuple[Path, str], str] = {}

    def _resolve_ref(cur_dir: Path, ref: str) -> tuple[Path, str]:
        pm = PROJECT_TASK_RE.match(ref)
        if pm:
            c_res = cur_dir.resolve()
            proj_name = pm.group(1).strip().replace("\\", "/").strip("/")
            tid = pm.group(2).upper()
            r_key = (c_res, proj_name)
            cand = ref_dir_cache.get(r_key)
            if cand is None:
                c_explicit = explicit_dir if c_res == disp_resolved else str(c_res)
                alias = (
                    lookup_external_alias(c_res, ws_resolved, proj_name)
                    if has_todo_projects_config(c_res, explicit_dir=c_explicit)
                    else None
                )
                if alias is not None and is_todo_project(alias):
                    cand = alias
                else:
                    cand = c_res / "__missing_project__" / proj_name
                ref_dir_cache[r_key] = cand
            return cand, tid
        return cur_dir.resolve(), ref.upper()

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
            res = f"{project_display_name(ndir, ws_resolved, disp_resolved)}:{ntid}"
        fmt_ref_cache[node_key] = res
        return res

    root = (target_dir.resolve(), task_id.strip().upper())
    nodes: dict[tuple[Path, str], dict[str, object]] = {}
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    prereq_sets: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    order_idx: dict[tuple[Path, str], int] = {}
    syntax_errors: list[str] = []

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

    cycle: list[str] = []
    if len(topo_order) < len(nodes):
        cyclic_nodes = {u for u, deg in in_degree.items() if deg > 0}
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

        ordered_cyclic = sorted(cyclic_nodes, key=lambda k: order_idx.get(k, 0))
        for start_node in ordered_cyclic:
            if state.get(start_node, 0) == 0:
                found_cyc = _find_cycle(start_node)
                if found_cyc:
                    cycle = [str(nodes[k]["ref"]) for k in found_cyc]
                    break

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

def _task_dependency_info(
    base_dir: Path,
    task: dict[str, object],
    explicit_dir: str | None = None,
    context_dir: Path | None = None,
) -> tuple[bool, str]:
    sec = str(task["section"])
    _, syntax_errs = parse_dependency_clauses(sec)
    deps = parse_task_dependencies(sec)
    dag = None if syntax_errs else _task_dag(base_dir, task, explicit_dir=explicit_dir)
    dag_suffix = _dag_blocked_suffix(dag) if dag is not None else ""
    blocks_suffix = ""
    if str(task.get("status", "")).upper() == "HOLD":
        ctx_d = (context_dir or base_dir).resolve()
        ctx_exp = explicit_dir if ctx_d == base_dir.resolve() else str(ctx_d)
        blk_refs = _collect_blocked_dependent_refs(
            ctx_d,
            str(task["id"]),
            target_dir=base_dir,
            explicit_dir=ctx_exp,
        )
        if blk_refs:
            blocks_suffix = f" [blocks: {', '.join(blk_refs)}]"
    if not deps and not syntax_errs:
        return (True, f"{dag_suffix}{blocks_suffix}") if dag_suffix else (False, blocks_suffix)
    resolved = resolve_dependency_statuses(base_dir, deps, explicit_dir=explicit_dir) if deps else []
    blocked = [f"{r} ({st})" for r, st, _ in resolved if st not in SATISFIED_STATUSES]
    if syntax_errs and not blocked:
        return True, f" [blocked: syntax error: {'; '.join(syntax_errs)}]{blocks_suffix}"
    if dag_suffix:
        return True, f"{dag_suffix}{blocks_suffix}"
    if not blocked and not syntax_errs:
        return False, f" [deps: DONE]{blocks_suffix}"
    return True, f" [blocked: {', '.join(blocked)}]{blocks_suffix}"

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

@_discovery_scoped
def build_execution_chain_dag(
    base_dir: Path,
    explicit_dir: str | None = None,
    include_done: bool = False,
) -> dict[str, object]:
    b_res = base_dir.resolve()
    ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir)
    ws_resolved = ws_root.resolve()
    cwd_resolved = Path.cwd().resolve()
    shared = _ACTIVE_DISCOVERY
    dag_cache_key = (
        b_res,
        explicit_dir,
        include_done,
        cwd_resolved,
        _ACTIVE_FILE_PAIR,
        _ACTIVE_FILE_CONTEXT_DIR,
    )
    if shared is not None and dag_cache_key in shared.chain_dags:
        return shared.chain_dags[dag_cache_key]

    is_orch = is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    has_cfg = has_todo_projects_config(b_res, explicit_dir=explicit_dir)
    in_file_mode = is_standalone_file_mode() and _dir_uses_active_file_pair(b_res)
    disp_is_proj = ((b_res == cwd_resolved) and is_todo_project(cwd_resolved)) or in_file_mode
    disp_resolved = b_res if in_file_mode else cwd_resolved

    alias_lookup = {
        k: canonical_project_target(v)
        for k, v in (configured_project_alias_map(b_res, ws_resolved) if has_cfg else {}).items()
    }
    project_lookup: dict[str, Path] = dict(alias_lookup)

    seed_dirs: list[Path] = []
    seen_seed_dirs: set[Path] = set()

    def _add_seed_dir(p: Path) -> None:
        p_res = p.resolve()
        if p_res not in seen_seed_dirs and is_todo_project(p_res):
            seen_seed_dirs.add(p_res)
            seed_dirs.append(p_res)
            proj_target = canonical_project_target(p_res)
            if is_todo_project(proj_target):
                project_lookup.setdefault(project_display_name(p_res, ws_resolved, b_res), proj_target)
                project_lookup.setdefault(project_label(p_res, ws_resolved), proj_target)
                project_lookup.setdefault(p_res.name, proj_target)

    if is_orch:
        b_act, b_arch = task_file_pair_for_dir(b_res)
        if b_act.is_file() or b_arch.is_file():
            _add_seed_dir(b_res)
        for _, proj_dir in resolve_workspace_chain_projects(b_res, ws_resolved):
            _add_seed_dir(proj_dir)
    else:
        _add_seed_dir(b_res)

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

    ref_dir_cache: dict[tuple[Path, str], Path] = {}
    fmt_ref_cache: dict[tuple[Path, str], str] = {}

    def _resolve_ref(cur_dir: Path, ref: str) -> tuple[Path, str]:
        pm = PROJECT_TASK_RE.match(ref)
        if pm:
            c_res = cur_dir.resolve()
            proj_name = pm.group(1).strip().replace("\\", "/").strip("/")
            tid = pm.group(2).upper()
            r_key = (c_res, proj_name)
            cand = ref_dir_cache.get(r_key)
            if cand is None:
                c_explicit = explicit_dir if c_res == b_res else str(c_res)
                c_has_cfg = has_todo_projects_config(c_res, explicit_dir=c_explicit)
                if c_res == b_res and proj_name in alias_lookup:
                    cand = alias_lookup[proj_name]
                else:
                    ext_alias = (
                        lookup_external_alias(c_res, ws_resolved, proj_name)
                        if c_has_cfg
                        else None
                    )
                    if ext_alias is not None and is_todo_project(ext_alias):
                        cand = ext_alias
                    elif c_has_cfg and has_cfg and proj_name in project_lookup:
                        cand = project_lookup[proj_name]
                    else:
                        cand = c_res / "__missing_project__" / proj_name
                ref_dir_cache[r_key] = cand
            return cand, tid
        return cur_dir.resolve(), ref.upper()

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
            res = f"{project_display_name(ndir, ws_resolved, b_res)}:{ntid}"
        fmt_ref_cache[node_key] = res
        return res

    seeds: list[tuple[Path, str]] = []
    for p_res in seed_dirs:
        act_p = active_task_path(p_res)
        for t in parse_tasks_in_text(read_if_exists(act_p), act_p.name):
            seeds.append((p_res, str(t["id"]).upper()))

    nodes: dict[tuple[Path, str], dict[str, object]] = {}
    open_nodes: list[tuple[Path, str]] = []
    open_node_set: set[tuple[Path, str]] = set()
    done_visited: set[tuple[Path, str]] = set()
    prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    prereq_sets: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    done_graph_prereqs: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    done_graph_prereq_sets: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    direct_done_deps: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    direct_done_dep_sets: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    done_prereqs: dict[tuple[Path, str], list[str]] = {}
    done_prereq_sets: dict[tuple[Path, str], set[str]] = {}
    done_nodes: dict[tuple[Path, str], set[tuple[Path, str]]] = {}
    order_idx: dict[tuple[Path, str], int] = {}
    done_order_idx: dict[tuple[Path, str], int] = {}
    syntax_errors: list[str] = []

    def _ensure_node_slot(k: tuple[Path, str]) -> None:
        if k not in prereqs:
            prereqs[k] = []
            prereq_sets[k] = set()
        if k not in done_graph_prereqs:
            done_graph_prereqs[k] = []
            done_graph_prereq_sets[k] = set()
        if k not in direct_done_deps:
            direct_done_deps[k] = []
            direct_done_dep_sets[k] = set()
        if k not in done_prereqs:
            done_prereqs[k] = []
            done_prereq_sets[k] = set()
        if k not in done_nodes:
            done_nodes[k] = set()

    def _add_prereq(node: tuple[Path, str], dep: tuple[Path, str]) -> None:
        _ensure_node_slot(node)
        _ensure_node_slot(dep)
        if dep not in prereq_sets[node]:
            prereq_sets[node].add(dep)
            prereqs[node].append(dep)

    def _is_done(node_key: tuple[Path, str]) -> bool:
        tdict = _task_map(node_key[0]).get(node_key[1])
        return tdict is not None and str(tdict["status"]) in SATISFIED_STATUSES

    def _add_done_graph_edge(node: tuple[Path, str], dep: tuple[Path, str]) -> None:
        if node == dep:
            return
        _ensure_node_slot(node)
        _ensure_node_slot(dep)
        if dep not in done_graph_prereq_sets[node]:
            done_graph_prereq_sets[node].add(dep)
            done_graph_prereqs[node].append(dep)

    def _visit_done(done_key: tuple[Path, str]) -> None:
        if not _is_done(done_key) or done_key in done_visited:
            return
        done_visited.add(done_key)
        _ensure_node_slot(done_key)
        ddir, dtid = done_key
        tdict = _task_map(ddir).get(dtid)
        if tdict is not None:
            nodes[done_key] = {
                **tdict,
                "exists": True,
                "ref": _format_ref(done_key),
            }
            clauses, _ = parse_dependency_clauses(str(tdict.get("section", "")))
            to_visit_done: list[tuple[Path, str]] = []
            for clause in clauses:
                resolved_stages = [[_resolve_ref(ddir, r) for r in stage] for stage in clause]
                for i, stage_keys in enumerate(resolved_stages):
                    for k in stage_keys:
                        if _is_done(k):
                            _add_done_graph_edge(done_key, k)
                            to_visit_done.append(k)
                            if i > 0:
                                for prev_k in resolved_stages[i - 1]:
                                    if _is_done(prev_k):
                                        _add_done_graph_edge(k, prev_k)
            for k in to_visit_done:
                _visit_done(k)
        done_order_idx[done_key] = len(done_order_idx)

    def _add_done_prereq(node: tuple[Path, str], dep: tuple[Path, str]) -> None:
        _ensure_node_slot(node)
        _visit_done(dep)
        dep_ref = _format_ref(dep)
        if dep_ref not in done_prereq_sets[node]:
            done_prereq_sets[node].add(dep_ref)
            done_prereqs[node].append(dep_ref)
        if dep not in direct_done_dep_sets[node]:
            direct_done_dep_sets[node].add(dep)
            direct_done_deps[node].append(dep)

    def _visit(node_key: tuple[Path, str]) -> None:
        if node_key in open_node_set:
            return
        ndir, ntid = node_key
        tdict = _task_map(ndir).get(ntid)
        if tdict is None:
            _ensure_node_slot(node_key)
            missing_title = "(missing task)" if is_todo_project(ndir) else "(unknown project)"
            nodes[node_key] = {
                "id": ntid,
                "status": "MISSING",
                "emoji": "",
                "title": missing_title,
                "exists": False,
                "ref": _format_ref(node_key),
            }
            open_node_set.add(node_key)
            open_nodes.append(node_key)
            order_idx[node_key] = len(order_idx)
            return

        st = str(tdict["status"])
        if st in SATISFIED_STATUSES:
            return

        _ensure_node_slot(node_key)
        nodes[node_key] = {
            **tdict,
            "exists": True,
            "ref": _format_ref(node_key),
        }
        open_node_set.add(node_key)
        open_nodes.append(node_key)
        clauses, errs = parse_dependency_clauses(str(tdict["section"]))
        for err in errs:
            syntax_errors.append(f"{_format_ref(node_key)}: {err}")

        to_visit: list[tuple[Path, str]] = []
        for clause in clauses:
            resolved_stages = [[_resolve_ref(ndir, r) for r in stage] for stage in clause]
            for i, stage_keys in enumerate(resolved_stages):
                for k in stage_keys:
                    if _is_done(k):
                        _add_done_prereq(node_key, k)
                        if i > 0:
                            for prev_k in resolved_stages[i - 1]:
                                if _is_done(prev_k):
                                    _add_done_graph_edge(k, prev_k)
                        continue
                    _add_prereq(node_key, k)
                    to_visit.append(k)
                    if i > 0:
                        for prev_k in resolved_stages[i - 1]:
                            if _is_done(prev_k):
                                _add_done_prereq(k, prev_k)
                                continue
                            _add_prereq(k, prev_k)
        for k in to_visit:
            _visit(k)
        order_idx[node_key] = len(order_idx)

    for seed in seeds:
        _visit(seed)

    def _canon_ref_key(u: tuple[Path, str]) -> tuple[str, str, str]:
        return (str(nodes[u]["ref"]), u[0].as_posix(), u[1])

    done_in_deg: dict[tuple[Path, str], int] = {
        d: len(done_graph_prereqs.get(d, [])) for d in done_visited
    }
    done_dependents: dict[tuple[Path, str], list[tuple[Path, str]]] = {
        d: [] for d in done_visited
    }
    for d in done_visited:
        for p in done_graph_prereqs.get(d, []):
            if p in done_dependents:
                done_dependents[p].append(d)
    done_avail = [
        (done_order_idx.get(d, 0), _canon_ref_key(d), d)
        for d in done_visited
        if done_in_deg[d] == 0
    ]
    heapq.heapify(done_avail)
    done_topo_order: list[tuple[Path, str]] = []
    while done_avail:
        _, _, d = heapq.heappop(done_avail)
        done_topo_order.append(d)
        for v in done_dependents.get(d, []):
            done_in_deg[v] -= 1
            if done_in_deg[v] == 0:
                heapq.heappush(done_avail, (done_order_idx.get(v, 0), _canon_ref_key(v), v))
    if len(done_topo_order) < len(done_visited):
        seen_done_topo = set(done_topo_order)
        rest_done = sorted(
            [d for d in done_visited if d not in seen_done_topo],
            key=lambda d: (done_order_idx.get(d, 0), _canon_ref_key(d)),
        )
        done_topo_order.extend(rest_done)

    for d in done_topo_order:
        _ensure_node_slot(d)
        done_nodes[d].add(d)
        for p in done_graph_prereqs.get(d, []):
            done_nodes[d] |= done_nodes.get(p, {p})

    in_degree: dict[tuple[Path, str], int] = {u: len(prereqs[u]) for u in open_nodes}
    dependents: dict[tuple[Path, str], list[tuple[Path, str]]] = {u: [] for u in open_nodes}
    for u in open_nodes:
        for p in prereqs[u]:
            if p in dependents:
                dependents[p].append(u)

    unblocks = compute_unblock_counts(nodes, dependents, allowed=open_node_set)

    def _sort_key(u: tuple[Path, str]) -> tuple[int, int, int, tuple[str, str, str], tuple[Path, str]]:
        st = str(nodes[u]["status"])
        prio = ACTIVE_STATUS_ORDER.get(st, 99)
        return (prio, -unblocks.get(u, 0), order_idx.get(u, 0), _canon_ref_key(u), u)

    avail = [_sort_key(u) for u in open_nodes if in_degree[u] == 0]
    heapq.heapify(avail)
    topo_order: list[tuple[Path, str]] = []
    while avail:
        _, _, _, _, u = heapq.heappop(avail)
        topo_order.append(u)
        for v in dependents[u]:
            in_degree[v] -= 1
            if in_degree[v] == 0:
                heapq.heappush(avail, _sort_key(v))

    for u in topo_order:
        _ensure_node_slot(u)
        for d in direct_done_deps.get(u, []):
            done_nodes[u] |= done_nodes.get(d, {d})
        for p in prereqs.get(u, []):
            done_nodes[u] |= done_nodes.get(p, set())

    cycle: list[str] = []
    if len(topo_order) < len(open_nodes):
        cyclic_nodes = {u for u, deg in in_degree.items() if deg > 0}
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

        ordered_cyclic = sorted(cyclic_nodes, key=lambda k: (order_idx.get(k, 0), _canon_ref_key(k)))
        for start_node in ordered_cyclic:
            if state.get(start_node, 0) == 0:
                found_cyc = _find_cycle(start_node)
                if found_cyc:
                    cycle = [str(nodes[k]["ref"]) for k in found_cyc]
                    break

    target_project = None if is_orch else b_res
    scope_dirs = [target_project] if target_project is not None else list(seed_dirs)
    top_done_candidates: list[tuple[int, int, tuple[Path, str]]] = []
    for s_idx, p_res in enumerate(scope_dirs):
        if p_res is None:
            continue
        arch_path = archive_task_path(p_res)
        if not arch_path.is_file():
            continue
        try:
            mtime_ns = arch_path.stat().st_mtime_ns
        except OSError:
            mtime_ns = 0
        for t in parse_tasks_in_text(read_if_exists(arch_path), arch_path.name):
            if str(t["status"]) == "DONE":
                top_done_candidates.append((mtime_ns, -s_idx, (p_res.resolve(), str(t["id"]).upper())))
                break
    latest_done_task: tuple[Path, str] | None = (
        max(top_done_candidates)[2] if top_done_candidates else None
    )

    scope_done_tasks: list[dict[str, object]] = []
    seen_scope_done: set[tuple[Path, str]] = set()
    scope_review_tasks: list[dict[str, object]] = []
    seen_scope_review: set[tuple[Path, str]] = set()
    for p_res in scope_dirs:
        if p_res is None:
            continue
        todo_path_s, arch_path = task_file_pair_for_dir(p_res)
        if todo_path_s.is_file():
            for t in parse_tasks_in_text(read_if_exists(todo_path_s), todo_path_s.name):
                if str(t["status"]) == "REVIEW":
                    r_key = (p_res.resolve(), str(t["id"]).upper())
                    if r_key not in seen_scope_review:
                        seen_scope_review.add(r_key)
                        scope_review_tasks.append(t)
        if not arch_path.is_file():
            continue
        for t in parse_tasks_in_text(read_if_exists(arch_path), arch_path.name):
            if str(t["status"]) != "DONE":
                continue
            d_key = (p_res.resolve(), str(t["id"]).upper())
            if d_key not in seen_scope_done:
                seen_scope_done.add(d_key)
                scope_done_tasks.append(t)

    archived_tasks: list[tuple[Path, str]] = []
    if include_done:
        seen_arch: set[tuple[Path, str]] = set()
        for p_res in seed_dirs:
            _, arch_path = task_file_pair_for_dir(p_res)
            if not arch_path.is_file():
                continue
            for t in parse_tasks_in_text(read_if_exists(arch_path), arch_path.name):
                arch_key = (p_res.resolve(), str(t["id"]).upper())
                if arch_key in seen_arch:
                    continue
                seen_arch.add(arch_key)
                if arch_key not in nodes:
                    _ensure_node_slot(arch_key)
                    nodes[arch_key] = {
                        **t,
                        "exists": True,
                        "ref": _format_ref(arch_key),
                    }
                archived_tasks.append(arch_key)

    result_dag: dict[str, object] = {
        "nodes": nodes,
        "archived_tasks": archived_tasks,
        "prereqs": prereqs,
        "done_prereqs": done_prereqs,
        "done_graph_prereqs": done_graph_prereqs,
        "direct_done_deps": direct_done_deps,
        "done_nodes": done_nodes,
        "done_topo_order": done_topo_order,
        "dependents": dependents,
        "unblocks": unblocks,
        "order_idx": order_idx,
        "topo_order": topo_order,
        "cycle": cycle,
        "syntax_errors": syntax_errors,
        "is_orchestrator": is_orch,
        "target_project": target_project,
        "latest_done_task": latest_done_task,
        "scope_done_tasks": scope_done_tasks,
        "scope_review_tasks": scope_review_tasks,
        "include_done": include_done,
    }
    if shared is not None:
        shared.chain_dags[dag_cache_key] = result_dag
    return result_dag

def _resolve_blocked_dependents_in_dag(
    base_dir: Path,
    task_id: str,
    target_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    b_res = base_dir.resolve()
    t_res = canonical_project_target(target_dir if target_dir is not None else b_res).resolve()
    tid_up = task_id.strip().upper()
    dag = build_execution_chain_dag(b_res, explicit_dir=explicit_dir, include_done=False)
    nodes: dict[tuple[Path, str], dict[str, object]] = dag["nodes"]  # type: ignore[assignment]
    dependents: dict[tuple[Path, str], list[tuple[Path, str]]] = dag["dependents"]  # type: ignore[assignment]
    topo_order: list[tuple[Path, str]] = dag["topo_order"]  # type: ignore[assignment]
    order_idx: dict[tuple[Path, str], int] = dag.get("order_idx", {})  # type: ignore[assignment]
    ws_res = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
    is_orch = bool(dag.get("is_orchestrator"))

    root_key = (t_res, tid_up)
    if root_key not in dependents:
        alt_key = (_project_dir_path(t_res), tid_up)
        if alt_key in dependents:
            root_key = alt_key
        else:
            return [], []

    def _is_open_dependent(k: tuple[Path, str]) -> bool:
        nd = nodes.get(k)
        if nd is None or not nd.get("exists"):
            return False
        st = str(nd.get("status", "")).upper()
        return st in ACTIVE_STATUS_ORDER and st not in SATISFIED_STATUSES and st not in ("DONE", "CANCELED")

    direct_set: set[tuple[Path, str]] = {
        v for v in dependents.get(root_key, []) if v != root_key and _is_open_dependent(v)
    }
    if not direct_set:
        return [], []

    trans_set: set[tuple[Path, str]] = set()
    stack = list(direct_set)
    while stack:
        cur = stack.pop()
        if cur in trans_set or cur == root_key:
            continue
        trans_set.add(cur)
        for nxt in dependents.get(cur, []):
            if nxt != root_key and nxt not in trans_set and _is_open_dependent(nxt):
                stack.append(nxt)

    topo_pos = {u: idx for idx, u in enumerate(topo_order)}

    def _fmt_dep_ref(k: tuple[Path, str]) -> str:
        ndir, ntid = k
        if _project_dir_path(ndir) == _project_dir_path(t_res) and not (is_orch and _project_dir_path(t_res) != _project_dir_path(b_res)):
            if not is_orch or _project_dir_path(ndir) == _project_dir_path(b_res):
                return ntid
        if _project_dir_path(ndir) == _project_dir_path(b_res):
            return ntid
        return f"{project_display_name(ndir, ws_res, b_res)}:{ntid}"

    def _sort_key(k: tuple[Path, str]) -> tuple[int, int, str]:
        return (
            topo_pos.get(k, len(topo_pos) + order_idx.get(k, 0)),
            order_idx.get(k, 0),
            _fmt_dep_ref(k),
        )

    ordered_direct = sorted(direct_set, key=_sort_key)
    ordered_trans = sorted(trans_set, key=_sort_key)

    def _to_items(keys: list[tuple[Path, str]]) -> list[tuple[str, str, str]]:
        out: list[tuple[str, str, str]] = []
        for k in keys:
            nd = nodes[k]
            st = str(nd["status"]).upper()
            emoji = VALID_STATUSES.get(st, str(nd.get("emoji", "")))
            out.append((_fmt_dep_ref(k), st, emoji))
        return out

    return _to_items(ordered_direct), _to_items(ordered_trans)

def _collect_blocked_dependent_refs(
    base_dir: Path,
    task_id: str,
    target_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> list[str]:
    _, trans_items = _resolve_blocked_dependents_in_dag(
        base_dir,
        task_id,
        target_dir=target_dir,
        explicit_dir=explicit_dir,
    )
    return [ref for ref, _, _ in trans_items]

@_discovery_scoped
def format_blocked_dependents_summary(
    base_dir: Path,
    task_id: str,
    explicit_dir: str | None = None,
    target_dir: Path | None = None,
) -> str | None:
    direct_items, trans_items = _resolve_blocked_dependents_in_dag(
        base_dir,
        task_id,
        target_dir=target_dir,
        explicit_dir=explicit_dir,
    )
    if not trans_items:
        return None
    n_direct = len(direct_items)
    n_trans = len(trans_items)
    item_strs = [
        (f"{ref} {emoji} [{st}]".replace("  ", " ") if emoji else f"{ref} [{st}]")
        for ref, st, emoji in trans_items
    ]
    if n_trans > n_direct:
        return f"Blocks ({n_direct} direct, {n_trans} transitive): {', '.join(item_strs)}"
    return f"Blocks ({n_direct} open): {', '.join(item_strs)}"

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
        for t in parse_tasks_in_text(read_if_exists(todo_path), todo_path.name):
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
