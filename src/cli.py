def parse_version_from_source(source: str) -> str | None:
    m = re.search(r'^VERSION\s*=\s*["\x27]([^"\x27]+)["\x27]', source, flags=re.MULTILINE)
    return m.group(1) if m else None


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.split(r"[^0-9]+", v) if p)


def _is_our_binary(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:2048]
    except OSError:
        return False
    return REPO_MARKER in head or LEGACY_REPO_MARKER in head


def _remove_legacy_binary(install_dir: Path, keep_path: Path | None = None) -> None:
    legacy = install_dir / "todo_md"
    if keep_path is not None and legacy.resolve() == keep_path.resolve():
        return
    if _is_our_binary(legacy):
        try:
            legacy.unlink()
        except OSError:
            pass


def fetch_remote_script(url: str | None = None) -> str:
    import urllib.request

    target_url = url or os.environ.get("TODO_MD_UPDATE_URL") or DEFAULT_UPDATE_URL
    req = urllib.request.Request(target_url, headers={"User-Agent": f"todo-md/{VERSION}"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read().decode("utf-8")
    if REPO_MARKER not in data and LEGACY_REPO_MARKER not in data:
        raise ValueError(f"remote file at {target_url} is not a valid vitalio/todo-md script")
    return data


def cmd_check_update(url: str | None = None) -> int:
    prog = prog_name()
    try:
        remote_src = fetch_remote_script(url)
    except Exception as exc:
        sys.stderr.write(f"{prog}: failed to check for updates: {exc}\n")
        return 1
    remote_ver = parse_version_from_source(remote_src) or "unknown"
    if version_tuple(remote_ver) > version_tuple(VERSION):
        sys.stdout.write(f"{prog}: update available: {VERSION} -> {remote_ver} (run '{prog} --update')\n")
    else:
        sys.stdout.write(f"{prog} {VERSION} is up to date (remote: {remote_ver}).\n")
    return 0


def cmd_update(force: bool = False, url: str | None = None, target_path: Path | None = None) -> int:
    prog = prog_name()
    if target_path is not None:
        self_file = target_path
        dest = target_path
    else:
        self_file = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path(__file__).resolve()
        if not self_file.is_file():
            self_file = Path(__file__).resolve()
        dest = (self_file.parent / "todo") if self_file.name == "todo_md" else self_file
    try:
        remote_src = fetch_remote_script(url)
    except Exception as exc:
        sys.stderr.write(f"{prog}: update failed: {exc}\n")
        return 1
    remote_ver = parse_version_from_source(remote_src) or "unknown"
    if not force and dest == self_file and version_tuple(remote_ver) <= version_tuple(VERSION):
        _remove_legacy_binary(dest.parent, keep_path=dest)
        sys.stdout.write(f"{prog} {VERSION} is already up to date.\n")
        return 0
    try:
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                f.write(remote_src)
            os.chmod(tmp_name, 0o755)
            os.replace(tmp_name, dest)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
    except Exception as exc:
        sys.stderr.write(f"{prog}: could not write updated binary to {dest}: {exc}\n")
        return 1
    _remove_legacy_binary(dest.parent, keep_path=dest)
    sys.stdout.write(f"{prog}: updated {VERSION} -> {remote_ver} ({dest})\n")
    return 0


def cmd_uninstall(target_dir: Path | None = None) -> int:
    prog = prog_name()
    removed_bins: list[str] = []
    candidate_dirs: list[Path] = []
    env_dir = os.environ.get("TODO_MD_INSTALL_DIR")
    if target_dir is not None:
        candidate_dirs.append(target_dir)
    elif env_dir:
        candidate_dirs.append(Path(env_dir).expanduser())
    self_path = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path(__file__).resolve()
    is_repo_checkout = (self_path.parent / "build.py").is_file() and (self_path.parent / "src").is_dir()
    if not is_repo_checkout and self_path.parent.is_dir():
        if self_path.parent not in candidate_dirs:
            candidate_dirs.append(self_path.parent)
    elif not candidate_dirs:
        candidate_dirs.append(Path.home() / ".local" / "bin")

    cmd_name = os.environ.get("TODO_MD_NAME") or "todo"
    names: list[str] = []
    for n in (cmd_name, self_path.name if not is_repo_checkout else "", "todo", "todo_md"):
        if n and n not in names:
            names.append(n)

    seen_targets: set[Path] = set()
    for d in candidate_dirs:
        for n in names:
            target = d / n
            try:
                resolved = target.resolve()
            except OSError:
                continue
            if resolved in seen_targets:
                continue
            seen_targets.add(resolved)
            if (resolved.parent / "build.py").is_file() and (resolved.parent / "src").is_dir():
                continue
            if target.is_file():
                if not _is_our_binary(target):
                    if n == cmd_name and (env_dir or target_dir is not None):
                        sys.stderr.write(f"{prog}: {target} is not a vitalio/todo-md script\n")
                        return 1
                    continue
                try:
                    target.unlink()
                    removed_bins.append(str(target))
                except OSError as exc:
                    sys.stderr.write(f"{prog}: could not remove {target}: {exc}\n")
                    return 1

    details = ", ".join(removed_bins) or "nothing to remove"
    sys.stdout.write(f"{prog}: uninstalled ({details})\n")
    return 0


LEGACY_BARE_COMMANDS: dict[str, str] = {
    "show": "--show",
    "list": "--list",
    "overview": "--overview",
    "projects": "--projects",
    "ids": "--ids",
    "next-id": "--next-id",
    "next": "--promote",
    "last-id": "--last-id",
    "last": "--last",
    "add": "--add",
    "edit": "--edit",
    "append": "--append",
    "rename": "--rename",
    "status": "--status",
    "promote": "--promote",
    "done": "--done",
    "cancel": "--cancel",
    "canceled": "--cancel",
    "reopen": "--reopen",
    "archive": "--archive",
    "check": "--check",
    "init": "--init",
    "update": "--update",
    "check-update": "--update --check",
    "uninstall": "--uninstall",
    "version": "--version",
    "help": "--help",
    "search": "--search",
    "chain": "--tree",
    "queue": "--focused",
    "top": "--next-id",
}

REMOVED_FLAGS: dict[str, str] = {
    "--check-update": "--update --check",
    "--self-update": "--update",
    "-H": "--focused",
    "--highlight": "--focused",
    "--top": "--next-id",
    "--chain": "--tree",
    "--queue": "--focused",
}

SYNTHETIC_STATUS_HINTS: dict[str, str] = {
    "ARCHIVE": "--archive",
    "ALL": "--all",
    "ACTIVE": "--list",
}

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

QUEST_LOG_USAGE = (
    "[PROJECT|ID|STATUS...] [-t|--tree] [-l|--list] [--overview] [-f|--focused] "
    "[-s|--search QUERY] [-r|--ready] [--prefix PREFIX] [--status STATUS] "
    "[--archive] [--all] [--include-hold] [-n N|--limit N] [--numbered[=left|right]]"
)


def _die_usage(msg: str, code: int = 2) -> int:
    sys.stderr.write(f"{msg}\n")
    raise SystemExit(code)


def _validate_prefix_filter(raw_val: str) -> str:
    return _normalize_prefix_arg(raw_val)


def _validate_status_filter(prog: str, raw_val: str) -> str:
    kw = raw_val.strip().upper()
    if kw in SYNTHETIC_STATUS_HINTS:
        hint = SYNTHETIC_STATUS_HINTS[kw]
        _die_usage(
            f"{prog}: synthetic status keyword {raw_val!r} is no longer supported; did you mean '{hint}'?"
        )
    if kw not in STATUS_FILTER_KEYWORDS:
        raise SystemExit(
            f"{prog}: invalid status {raw_val!r}; expected one of {', '.join(STATUS_FILTER_KEYWORDS)}"
        )
    return kw


def _is_status_keyword(tok: str) -> bool:
    return tok.upper() in STATUS_FILTER_KEYWORDS


def _collect_task_refs(args: list[str]) -> list[str] | None:
    if not args:
        return None
    refs: list[str] = []
    for a in args:
        parts = _split_task_ref_arg(a)
        if parts is None:
            return None
        refs.extend(parts)
    return refs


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
        raw = tok.strip()
        low = raw.lower()
        up = raw.upper()
        if up in SYNTHETIC_STATUS_HINTS:
            hint = SYNTHETIC_STATUS_HINTS[up]
            _die_usage(f"{prog}: synthetic status keyword {tok!r} is not supported; did you mean '{hint}'?")
        if raw in ("next", "done", "canceled"):
            hint = LEGACY_BARE_COMMANDS[low]
            _die_usage(f"{prog}: unknown bare command {tok!r}; did you mean '{hint}'?")
        if _is_status_keyword(up):
            add_status(up)
            return
        if low in LEGACY_BARE_COMMANDS:
            hint = LEGACY_BARE_COMMANDS[low]
            _die_usage(f"{prog}: unknown bare command {tok!r}; did you mean '{hint}'?")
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
        if a in REMOVED_FLAGS:
            hint = REMOVED_FLAGS[a]
            _die_usage(f"{prog}: unknown option {a}; did you mean '{hint}'?")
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
        elif a in ("-f", "--focused", "--focus", "--filter"):
            o["focused"] = True
            i += 1
        elif a.startswith("--focused=") or a.startswith("--focus=") or a.startswith("--filter="):
            flag_name, raw_val = a.split("=", 1)
            if not raw_val.strip():
                raise SystemExit(f"{prog}: {flag_name} requires a filter value")
            o["focused"] = True
            for part in [p.strip() for p in raw_val.split(",") if p.strip()]:
                add_positional_token(part)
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
        elif a in ("--archive", "-a"):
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
    workspace: bool,
    o: dict[str, object],
) -> list[tuple[Path, dict[str, object]]]:
    b_res = base_dir.resolve()
    is_orch = (not workspace) and is_orchestrator_project(b_res, explicit_dir=explicit_dir)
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
            t_map = {str(t["id"]).upper(): t for t in collect_all_tasks(tdir)}
            t = t_map.get(tid.strip().upper())
            if t is not None:
                if search_pat is not None and not task_matches_pattern(t, search_pat, tdir):
                    continue
                results.append((tdir.resolve(), t))
        return results

    if workspace or is_orch:
        projects = resolve_workspace_chain_projects(base_dir, ws_root)
    else:
        projects = [(b_res.name, b_res)]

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
        all_t = collect_all_tasks(p_res)
        act_t = _order_active_tasks_for_list([t for t in all_t if t["file"] == "TODO.md"], base_dir=p_res)
        arch_t = [t for t in all_t if t["file"] == "TODO_ARCHIVE.md"]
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
            if has_task_filter and not ((p_res, tid_up) in target_set or tid_up in unscoped_ids):
                continue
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
) -> int:
    if bundle.enabled:
        if len(refs) == 1 and search is None:
            tdir, tid = resolve_project_task_ref(base_dir, refs[0], explicit_dir=explicit_dir)
            return emit_task_bundle(bundle, tdir, tid, lambda: cmd_show(tdir, tid))
        matched: list[tuple[Path, dict[str, object]]] = []
        pat = compile_search_pattern(search) if search is not None else None
        for ref in refs:
            tdir, tid = resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir)
            p_res = tdir.resolve()
            t_map = {str(t["id"]).upper(): t for t in collect_all_tasks(p_res)}
            t = t_map.get(tid.strip().upper())
            if t is None:
                sys.stderr.write(f"{prog_name()}: task {tid.strip().upper()!r} not found in TODO*.md under {tdir}\n")
                return 1
            if pat is not None and not task_matches_pattern(t, pat, p_res):
                continue
            matched.append((p_res, t))
        if pat is not None and not matched:
            sys.stderr.write(f"{prog_name()}: no tasks match {search!r}\n")
            return 1
        return emit_multi_task_bundle(
            bundle, base_dir, matched, search=search, explicit_dir=explicit_dir
        )

    rc = 0
    for n, ref in enumerate(refs):
        tdir, tid = resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir)
        if n > 0:
            sys.stdout.write("\n")
        rc = max(rc, cmd_show(tdir, tid, search=search))
    return rc


def _resolve_filtered_last_task(
    base_dir: Path,
    explicit_dir: str | None,
    workspace: bool,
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
        )
        return (tdir, found) if found else None

    b_res = base_dir.resolve()
    is_orch = (not workspace) and is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    if proj_filters or workspace or (is_orch and not is_todo_project(b_res)):
        ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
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
    )
    if found_local:
        return (b_res, found_local)
    if is_orch:
        ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
        for _, p_dir in resolve_workspace_chain_projects(b_res, ws_root):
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
            )
            if found:
                return (p_dir.resolve(), found)
    return None


def _quest_log(
    prog: str,
    base_dir: Path,
    explicit_dir: str | None,
    workspace: bool,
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
            f"{prog}: -f/--focused requires at least one filter (project, task ID, status, --prefix, --ready, or -s/--search)"
        )

    # 1. Handle --next-id and --next
    if next_id_flag or next_flag:
        if archive or (status_set and status_set <= {"DONE", "CANCELED", "REVIEW"}):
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
                    workspace=workspace,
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
            workspace=workspace,
            project_filters=proj_set_q,
            search=search,
            include_hold=bool(o["include_hold"]),
            show_card=next_flag,
        )

    # 2. Handle --last-id and --last
    if last_id_flag or last_flag:
        resolved_last = _resolve_filtered_last_task(base_dir, explicit_dir, workspace, o)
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
        if last_id_flag:
            b_res = base_dir.resolve()
            if len(proj_filters) == 1 or l_dir == b_res or not has_todo_projects_config(b_res, explicit_dir=explicit_dir):
                sys.stdout.write(f"{l_tid}\n")
            else:
                ws_root = _workspace_root_cached(b_res, explicit_dir=explicit_dir).resolve()
                plabel = project_display_name(l_dir, ws_root, b_res)
                sys.stdout.write(f"{plabel}:{l_tid}\n")
            return 0
        if active_bundle.enabled:
            return emit_task_bundle(active_bundle, l_dir, l_tid, lambda: cmd_show(l_dir, l_tid, search=search))
        return cmd_show(l_dir, l_tid, search=search)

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
        return _show_tasks(target_base, task_refs, target_explicit, active_bundle, search=search)

    # 4. Handle -B / --bundle full-card prompt for REVIEW (e.g. todo REVIEW -B, todo <project> REVIEW -B)
    if (
        active_bundle.enabled
        and status_set == frozenset({"REVIEW"})
        and not list_flag
        and not overview_flag
        and not tree
    ):
        matched_rev = _collect_filtered_tasks(base_dir, explicit_dir, workspace, o)
        if not matched_rev:
            target_d = proj_filters[0] if len(proj_filters) == 1 else base_dir
            sys.stderr.write(f"{prog}: no matching REVIEW tasks found under {target_d}\n")
            return 1
        return emit_multi_task_bundle(
            active_bundle, base_dir, matched_rev, search=search, explicit_dir=explicit_dir
        )

    filter_refs = [
        resolve_filter_task_ref(base_dir, r, explicit_dir=explicit_dir)
        for r in task_refs
    ]
    b_res = base_dir.resolve()
    is_orch = (not workspace) and is_orchestrator_project(b_res, explicit_dir=explicit_dir)
    use_ws = workspace
    ws_root = resolve_workspace_root(base_dir, explicit_dir=explicit_dir)
    if not use_ws and not is_todo_project(base_dir) and not (base_dir / "TODO.md").is_file():
        if has_todo_projects_config(base_dir, explicit_dir=explicit_dir):
            use_ws = True

    proj_set = {p.resolve() for p in proj_filters} if proj_filters else None

    # 5. Handle Markdown sections view (--overview or --full)
    if overview_flag or (full and not list_flag):
        if full and not overview_flag and search is not None:
            matched_s = _collect_filtered_tasks(base_dir, explicit_dir, use_ws, o)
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
                show_rc = max(show_rc, cmd_show(sdir, str(st["id"]).upper(), search=search))
            return show_rc

        eff_full = True if (full and not overview_flag) else full

        def _render_ov() -> int:
            if not focused and proj_set is not None and len(proj_set) == 1 and not use_ws:
                only_p = next(iter(proj_set))
                return cmd_summary(
                    only_p,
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
                )
            if use_ws or (is_orch and (proj_set is not None or focused)):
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
            )

        if active_bundle.enabled:
            matched_ov = (
                _collect_filtered_tasks(base_dir, explicit_dir, use_ws, o)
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

        def _render_lst() -> int:
            if not focused and proj_set is not None and len(proj_set) == 1 and not use_ws:
                only_p = next(iter(proj_set))
                return cmd_list(
                    only_p,
                    list_filt,
                    limit=limit,
                    full=full,
                    prefix=wanted_prefix,
                    status=status_set,
                    ready=ready,
                    targets=filter_refs,
                    search=search,
                    focused=False,
                )
            if use_ws or (is_orch and proj_set is not None and (focused or len(proj_set) > 1)):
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
            )

        if active_bundle.enabled:
            matched_lst = (
                _collect_filtered_tasks(base_dir, explicit_dir, use_ws, o)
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
        b_res_s = base_dir.resolve()
        if use_ws or is_orch:
            search_projects = resolve_workspace_chain_projects(base_dir, ws_root)
        else:
            search_projects = [(b_res_s.name, base_dir)]
        if not focused and proj_set is not None:
            search_projects = [(pl, sd) for pl, sd in search_projects if sd.resolve() in proj_set]
        search_matches: list[tuple[Path, str]] = []
        for plabel, sdir in search_projects:
            for st in search_tasks(sdir, str(search), include_archive=include_done, project_label=plabel):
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
            workspace=use_ws,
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
            _collect_filtered_tasks(base_dir, explicit_dir, use_ws, o)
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


MUTATING_COMMAND_FLAGS = frozenset({
    "--add",
    "--edit",
    "--append",
    "--rename",
    "--promote",
    "--done",
    "--cancel",
    "--canceled",
    "--reopen",
    "--init",
    "--check",
    "--update",
    "--uninstall",
})


def _extract_session_role(prog: str, args: list[str]) -> tuple[str | None, list[str]]:
    if any(a in MUTATING_COMMAND_FLAGS for a in args):
        return None, args
    if "--status" in args:
        non_flag = [a for a in args if not a.startswith("-") and not a.startswith("role=")]
        if len(non_flag) >= 2:
            return None, args
    plain = [a for a in args if not a.startswith("role=")]
    if len(plain) == len(args):
        return None, args
    role: str | None = None
    rest: list[str] = []
    for a in args:
        if a.startswith("role="):
            role = _normalize_role_override(a.split("=", 1)[1])
        else:
            rest.append(a)
    return role, rest


def _is_mutating_status_invocation(args: list[str]) -> bool:
    if "--status" not in args:
        return False
    view_query_flags = {
        "-l", "--list", "-t", "--tree", "--overview", "--show",
        "--next-id", "--next", "--last-id", "--last",
        "-r", "--ready", "-f", "--focused", "--focus", "--filter",
        "-s", "--search", "--archive", "--all", "-B", "--bundle",
    }
    if any(a in view_query_flags or a.startswith("--search=") or a.startswith("--status=") for a in args):
        return False
    pos_tokens: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--status":
            i += 1
        elif a in ("-m", "--note", "--reason"):
            i += 2
        elif a == "--reopen":
            i += 1
        elif a.startswith("-"):
            return False
        else:
            pos_tokens.append(a)
            i += 1
    if not pos_tokens:
        return True
    if len(pos_tokens) == 1 and _is_status_keyword(pos_tokens[0]):
        return False
    return True


def _dispatch(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    orig_args = list(args)
    prog = prog_name()

    if "-h" in args or "--help" in args:
        sys.stdout.write(usage_text())
        return 0
    if args and args[0].lower() == "help":
        _die_usage(f"{prog}: unknown bare command {args[0]!r}; did you mean '--help'?")
    if "-V" in args or "--version" in args:
        sys.stdout.write(f"{prog} {VERSION}\n")
        return 0
    if args and args[0].lower() == "version":
        _die_usage(f"{prog}: unknown bare command {args[0]!r}; did you mean '--version'?")

    for a in args:
        if a in REMOVED_FLAGS:
            _die_usage(f"{prog}: unknown option {a}; did you mean '{REMOVED_FLAGS[a]}'?")

    if "--update" in args:
        rest = [a for a in args if a != "--update"]
        check_flag = "--check" in rest
        force_flag = "--force" in rest
        other = [a for a in rest if a not in ("--check", "--force")]
        if other:
            raise SystemExit(f"{prog}: unknown option for --update: {other[0]}")
        if check_flag and force_flag:
            raise SystemExit(f"{prog}: --update cannot combine --check and --force")
        if check_flag:
            return cmd_check_update()
        return cmd_update(force=force_flag)

    if "--uninstall" in args:
        rest = [a for a in args if a != "--uninstall"]
        if rest:
            raise SystemExit(f"{prog}: unknown option for --uninstall: {rest[0]}")
        return cmd_uninstall()

    full = False
    commit = False
    no_commit = False
    workspace = False
    bundle_flags: set[str] = set()
    dir_selector: str | None = None
    project_selector: str | None = None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-C":
            if i + 1 >= len(args) or not args[i + 1].strip():
                raise SystemExit(f"{prog}: -C requires a directory argument")
            dir_selector = args[i + 1]
            project_selector = None
            i += 2
        elif a.startswith("-C") and len(a) > 2:
            val = a[2:]
            if not val.strip():
                raise SystemExit(f"{prog}: -C requires a directory argument")
            dir_selector = val
            project_selector = None
            i += 1
        elif a in ("-p", "--project"):
            if i + 1 >= len(args) or not args[i + 1].strip():
                raise SystemExit(f"{prog}: {a} requires a project argument")
            project_selector = args[i + 1]
            dir_selector = None
            i += 2
        elif a.startswith("--project="):
            val = a.split("=", 1)[1]
            if not val.strip():
                raise SystemExit(f"{prog}: --project requires a non-empty project argument")
            project_selector = val
            dir_selector = None
            i += 1
        elif a == "--full":
            full = True
            i += 1
        elif a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a == "--no-commit":
            no_commit = True
            i += 1
        elif a in ("--workspace", "-w"):
            workspace = True
            i += 1
        elif a in BUNDLE_FLAGS:
            bundle_flags.add(a)
            i += 1
        else:
            break
    args = args[i:]

    if "--full" in args:
        full = True
        args = [a for a in args if a != "--full"]
    if "--commit" in args or "-c" in args:
        commit = True
        args = [a for a in args if a not in ("--commit", "-c")]
    if "--no-commit" in args:
        no_commit = True
        args = [a for a in args if a != "--no-commit"]
    if "--workspace" in args or "-w" in args:
        workspace = True
        args = [a for a in args if a not in ("--workspace", "-w")]
    bundle_flags.update(a for a in args if a in BUNDLE_FLAGS)
    args = [a for a in args if a not in BUNDLE_FLAGS]
    bundle = BundleOptions(
        argv=orig_args,
        bundle_flag=bool({"-B", "--bundle"} & bundle_flags),
        plain_flag="--plain" in bundle_flags,
    )

    if dir_selector is not None:
        explicit_dir: str | None = str(resolve_target_dir(dir_selector))
    elif project_selector is not None:
        explicit_dir = resolve_project_selector(project_selector)
    else:
        explicit_dir = None

    base_dir = resolve_target_dir(explicit_dir)
    if workspace:
        require_todo_projects_config(base_dir, "workspace mode (-w/--workspace)", explicit_dir=explicit_dir)

    if args and args[0].lower() in LEGACY_BARE_COMMANDS:
        cmd_low = args[0].lower()
        if not (
            args[0] not in ("next", "done", "canceled")
            and _is_status_keyword(args[0])
        ):
            hint = LEGACY_BARE_COMMANDS[cmd_low]
            _die_usage(f"{prog}: unknown bare command {args[0]!r}; did you mean '{hint}'?")

    bundle.role, args = _extract_session_role(prog, args)

    if "--projects" in args:
        rest = [a for a in args if a != "--projects"]
        if rest:
            raise SystemExit(f"{prog}: usage: {prog} --projects")
        return cmd_projects(base_dir, explicit_dir=explicit_dir)

    if "--ids" in args:
        rest = [a for a in args if a != "--ids"]
        if rest:
            raise SystemExit(f"{prog}: usage: {prog} --ids")
        return cmd_ids(base_dir)

    if "--check" in args:
        rest = [a for a in args if a != "--check"]
        if rest:
            raise SystemExit(f"{prog}: usage: {prog} --check")
        if workspace or (
            not is_todo_project(base_dir)
            and not (base_dir / "TODO.md").is_file()
            and has_todo_projects_config(base_dir, explicit_dir=explicit_dir)
        ):
            return cmd_workspace_check(base_dir, explicit_dir=explicit_dir)
        return cmd_check(base_dir, explicit_dir=explicit_dir)

    if "--init" in args:
        idx = args.index("--init")
        rest = args[:idx] + args[idx + 1:]
        return cmd_init(base_dir, argv=rest, commit=commit, no_commit=no_commit)

    if "--add" in args:
        idx = args.index("--add")
        rest = args[:idx] + args[idx + 1:]
        return cmd_add(base_dir, rest, commit=commit, no_commit=no_commit, explicit_dir=explicit_dir)

    if "--edit" in args:
        idx = args.index("--edit")
        rest = args[:idx] + args[idx + 1:]
        return cmd_edit(base_dir, rest, commit=commit, no_commit=no_commit, explicit_dir=explicit_dir)

    if "--append" in args:
        idx = args.index("--append")
        rest = args[:idx] + args[idx + 1:]
        return cmd_append(base_dir, rest, commit=commit, no_commit=no_commit, explicit_dir=explicit_dir)

    if "--rename" in args:
        idx = args.index("--rename")
        rest = args[:idx] + args[idx + 1:]
        return cmd_rename(base_dir, rest, commit=commit, no_commit=no_commit, explicit_dir=explicit_dir)

    if "--reopen" in args and "--promote" not in args and ("--status" not in args or args.index("--reopen") < args.index("--status")):
        idx = args.index("--reopen")
        rest = args[:idx] + args[idx + 1:]
        return cmd_reopen(base_dir, rest, commit=commit, no_commit=no_commit, explicit_dir=explicit_dir)

    if "--promote" in args:
        rest = [a for a in args if a != "--promote"]
        pos, note = _parse_note_arg(rest)
        reopen = "--reopen" in pos
        pos = [p for p in pos if p != "--reopen"]
        bad_flags = [p for p in pos if p.startswith("-")]
        if bad_flags:
            raise SystemExit(f"{prog}: unknown option for --promote: {bad_flags[0]}")
        raw_ids = _expand_task_id_args(pos)
        if not raw_ids:
            raise SystemExit(f"{prog}: usage: {prog} --promote <ID>... [-m NOTE] [--reopen]")
        targets = [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
        return cmd_transition_batch(
            targets,
            new_status="NEXT",
            dest_file="TODO.md",
            note=note,
            promote_top=True,
            reopen=reopen,
            commit=commit,
            no_commit=no_commit,
            base_dir=base_dir,
            explicit_dir=explicit_dir,
        )

    if "--done" in args:
        rest = [a for a in args if a != "--done"]
        pos, note = _parse_note_arg(rest)
        force_archive = "--archive" in pos or "-a" in pos
        pos = [p for p in pos if p not in ("--archive", "-a")]
        bad_flags = [p for p in pos if p.startswith("-")]
        if bad_flags:
            raise SystemExit(f"{prog}: unknown option for --done: {bad_flags[0]}")
        raw_tokens = _expand_task_id_args(pos)
        if not raw_tokens:
            raise SystemExit(f"{prog}: usage: {prog} --done <ID|REVIEW>... [-m NOTE] [--archive]")

        proj_dirs_for_review: list[Path] = []
        explicit_refs: list[str] = []
        wants_review_batch = False
        for tok in raw_tokens:
            if tok.upper() == "REVIEW":
                wants_review_batch = True
            elif tok.upper().endswith(":REVIEW"):
                wants_review_batch = True
                p_name = tok.rsplit(":", 1)[0]
                proj_dirs_for_review.append(resolve_project_dir(base_dir, p_name, explicit_dir=explicit_dir))
            else:
                p_cand = _resolve_positional_project(prog, base_dir, tok, explicit_dir=explicit_dir)
                if p_cand is not None:
                    proj_dirs_for_review.append(p_cand)
                else:
                    explicit_refs.append(tok)

        targets: list[tuple[Path, str]] = []
        if wants_review_batch and not explicit_refs:
            scan_dirs = proj_dirs_for_review if proj_dirs_for_review else [base_dir]
            for s_dir in scan_dirs:
                todo_p = s_dir / "TODO.md"
                if todo_p.is_file():
                    for t in parse_tasks_in_text(read_if_exists(todo_p), "TODO.md"):
                        if str(t["status"]).upper() == "REVIEW":
                            targets.append((s_dir, str(t["id"]).upper()))
            if not targets:
                target_d = scan_dirs[0] if len(scan_dirs) == 1 else base_dir
                sys.stderr.write(f"{prog}: no REVIEW tasks found in TODO.md under {target_d}\n")
                return 1
            return cmd_done_batch(
                targets,
                note=note,
                force_archive=True,
                commit=commit,
                no_commit=no_commit,
                base_dir=base_dir,
                explicit_dir=explicit_dir,
            )

        target_base = proj_dirs_for_review[0] if len(proj_dirs_for_review) == 1 else base_dir
        for ref in explicit_refs:
            targets.append(resolve_project_task_ref(target_base, ref, explicit_dir=explicit_dir))
        if wants_review_batch:
            scan_dirs = proj_dirs_for_review if proj_dirs_for_review else [base_dir]
            for s_dir in scan_dirs:
                todo_p = s_dir / "TODO.md"
                if todo_p.is_file():
                    for t in parse_tasks_in_text(read_if_exists(todo_p), "TODO.md"):
                        if str(t["status"]).upper() == "REVIEW":
                            targets.append((s_dir, str(t["id"]).upper()))
        return cmd_done_batch(
            targets,
            note=note,
            force_archive=force_archive,
            commit=commit,
            no_commit=no_commit,
            base_dir=base_dir,
            explicit_dir=explicit_dir,
        )

    if "--cancel" in args or "--canceled" in args:
        rest = [a for a in args if a not in ("--cancel", "--canceled")]
        pos, note = _parse_note_arg(rest)
        bad_flags = [p for p in pos if p.startswith("-")]
        if bad_flags:
            raise SystemExit(f"{prog}: unknown option for --cancel: {bad_flags[0]}")
        raw_ids = _expand_task_id_args(pos)
        if not raw_ids:
            raise SystemExit(f"{prog}: usage: {prog} --cancel <ID>... [-m REASON]")
        targets = [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
        return cmd_transition_batch(
            targets,
            new_status="CANCELED",
            dest_file="TODO_ARCHIVE.md",
            note=note,
            commit=commit,
            no_commit=no_commit,
            base_dir=base_dir,
            explicit_dir=explicit_dir,
        )

    if _is_mutating_status_invocation(args):
        rest = [a for a in args if a != "--status"]
        pos, note = _parse_note_arg(rest)
        reopen = "--reopen" in pos
        pos = [p for p in pos if p != "--reopen"]
        bad_flags = [p for p in pos if p.startswith("-")]
        if bad_flags:
            raise SystemExit(f"{prog}: unknown option for --status: {bad_flags[0]}")
        if len(pos) < 2:
            raise SystemExit(f"{prog}: usage: {prog} --status <ID>... <STATUS> [-m NOTE] [--reopen]")
        raw_ids = _expand_task_id_args(pos[:-1])
        if not raw_ids:
            raise SystemExit(f"{prog}: usage: {prog} --status <ID>... <STATUS> [-m NOTE] [--reopen]")
        targets = [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
        st_up = pos[-1].upper()
        return cmd_transition_batch(
            targets,
            new_status=st_up,
            dest_file=None,
            note=note,
            promote_top=(st_up in ("WIP", "NEXT")),
            reopen=reopen,
            commit=commit,
            no_commit=no_commit,
            base_dir=base_dir,
            explicit_dir=explicit_dir,
        )

    return _quest_log(prog, base_dir, explicit_dir, workspace, full, args, bundle=bundle)


def main(argv: list[str] | None = None) -> int:
    try:
        rc = _dispatch(argv)
        sys.stdout.flush()
        return rc
    except BrokenPipeError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
