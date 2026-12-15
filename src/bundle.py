from __future__ import annotations

BUNDLE_PROTOCOL_VERSION = "1"
BUNDLE_NAME = "vitalio/todo-md"
BUNDLE_FLAGS = ("-B", "--bundle", "--plain")
BUNDLE_CHAIN = ["vitalio/todo-md"]
BUNDLE_RULE_ID = "vitalio/todo-md:todo"
CONTEXT_HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z-]*: ")
TASK_SOURCE_RE = re.compile(r"^# ([^\n:]+):\d+", re.MULTILINE)

class BundleOptions:
    def __init__(self, enabled: bool | None = None, role: str | None = None,
                 argv: list[str] | None = None,
                 bundle_flag: bool = False, plain_flag: bool = False) -> None:
        self._enabled = enabled
        self._bundle_flag = bundle_flag
        self._plain_flag = plain_flag
        self.role = role
        self.argv = list(argv or [])

    @property
    def enabled(self) -> bool:
        if self._enabled is None:
            self._enabled = bundle_mode_enabled(self._bundle_flag, self._plain_flag)
        return self._enabled

def bundle_mode_enabled(bundle_flag: bool, plain_flag: bool) -> bool:
    if bundle_flag:
        return True
    if plain_flag or os.environ.get("TODO_MD_PLAIN") == "1":
        return False
    return os.environ.get("TODO_MD_BUNDLE") == "1"

def _capture(render) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = int(render())
    return rc, buf.getvalue()

def _fragment(nonce: str, meta: dict[str, object], body: str) -> str:
    marker = json.dumps(meta, ensure_ascii=False)
    return f"<!-- bundle:{nonce}:part {marker} -->\n{body.rstrip(chr(10))}\n<!-- bundle:{nonce}:end -->\n"

def _ensure_paired_archive_file(task_dir: Path) -> None:
    try:
        act_path, archive_path = task_file_pair_for_dir(task_dir)
        if act_path.is_file() and not archive_path.exists():
            archive_path.touch(exist_ok=True)
    except OSError:
        pass

def _sanitize_header_value(value: str) -> str:
    return re.sub(r"[\r\n\0]+", " ", str(value)).strip()

def _sanitize_header_line(line: str) -> str:
    if ": " not in line:
        return _sanitize_header_value(line)
    key, value = line.split(": ", 1)
    return f"{_sanitize_header_value(key)}: {_sanitize_header_value(value)}"

def _with_task_headers(
    headers: list[str],
    role: str | None,
    task_dir: Path | str | None = None,
) -> list[str]:
    workdir = next(
        (h.split(": ", 1)[1] for h in headers if h.startswith("Workdir: ") or h.startswith("Dir: ")),
        str(_project_dir_path(Path(task_dir))) if task_dir is not None else "",
    )
    dir_val = (
        str(_project_dir_path(Path(task_dir)))
        if task_dir is not None
        else next((h.split(": ", 1)[1] for h in headers if h.startswith("Dir: ")), workdir)
    )
    cmd_val = next((h.split(": ", 1)[1] for h in headers if h.startswith("Cmd: ")), prog_name())
    out: list[str] = []
    inserted_dir_cmd = False
    for h in headers:
        if h.startswith(("Role: ", "Dir: ", "Cmd: ", "Bundle-Workdir: ")):
            continue
        if h.startswith("Workdir: "):
            if not inserted_dir_cmd:
                if dir_val:
                    out.append(f"Dir: {_sanitize_header_value(dir_val)}")
                out.append(f"Cmd: {_sanitize_header_value(cmd_val)}")
                inserted_dir_cmd = True
            continue
        out.append(_sanitize_header_line(h))
    if not inserted_dir_cmd:
        if dir_val:
            out.append(f"Dir: {_sanitize_header_value(dir_val)}")
        out.append(f"Cmd: {_sanitize_header_value(cmd_val)}")
    if role:
        out.append(f"Role: {_sanitize_header_value(role)}")
    return out

def _write_stream(
    opts: BundleOptions,
    headers: list[str],
    prompt_meta: dict[str, object],
    prompt_body: str,
    task_dir: Path | str | None = None,
) -> None:
    nonce = secrets.token_hex(16)
    headers = _with_task_headers(headers, opts.role, task_dir=task_dir)
    workdir = next(
        (h.split(": ", 1)[1] for h in headers if h.startswith("Dir: ")),
        str(_project_dir_path(Path(task_dir))) if task_dir is not None else "",
    )
    if task_dir is not None:
        _ensure_paired_archive_file(Path(task_dir))
    elif workdir:
        _ensure_paired_archive_file(Path(workdir))
    preamble = [
        _sanitize_header_line(h)
        for h in (
            f"Bundle-Protocol: {BUNDLE_PROTOCOL_VERSION}",
            f"Bundle-Name: {BUNDLE_NAME}",
            f"Bundle-Command: {shlex.join([prog_name(), *opts.argv])}",
            f"Bundle-Boundary: {nonce}",
            *([f"Bundle-Workdir: {workdir}"] if workdir else []),
            *headers,
        )
    ]
    rule_meta = {"kind": "rule", "id": BUNDLE_RULE_ID, "chain": BUNDLE_CHAIN}
    parts = [
        _fragment(nonce, rule_meta, get_embedded_todo_rule()),
        _fragment(nonce, prompt_meta, "===== Prompt =====\n" + prompt_body),
    ]
    sys.stdout.write("\n".join(preamble) + "\n\n===== Rules =====\n" + "\n".join(parts))

def _build_matched_task_preamble(
    base_dir: Path,
    matched_tasks: list[tuple[Path, dict[str, object]]],
    explicit_dir: str | None = None,
) -> tuple[list[str], str, str]:
    default_act = active_task_filename(base_dir)
    b_res = base_dir.resolve()
    b_workdir = _project_dir_path(base_dir)
    if not matched_tasks:
        _ensure_paired_archive_file(base_dir)
        return [
            f"Dir: {_sanitize_header_value(str(b_workdir))}",
            f"Cmd: {_sanitize_header_value(prog_name())}",
        ], "", default_act
    proj_targets: list[Path] = []
    seen_targets: set[Path] = set()
    workdir_dirs: list[Path] = []
    seen_workdirs: set[Path] = set()
    for p_dir, _ in matched_tasks:
        _ensure_paired_archive_file(p_dir)
        p_res = p_dir.resolve()
        if p_res not in seen_targets:
            seen_targets.add(p_res)
            proj_targets.append(p_res)
        w_res = _project_dir_path(p_dir)
        if w_res not in seen_workdirs:
            seen_workdirs.add(w_res)
            workdir_dirs.append(w_res)
    single_proj = len(proj_targets) == 1
    workdir = workdir_dirs[0] if len(workdir_dirs) == 1 else b_workdir
    ws_root = _workspace_root_cached(base_dir, explicit_dir=explicit_dir).resolve()

    task_ids: list[str] = []
    prefixes: list[str] = []
    statuses: list[str] = []
    files: list[str] = []
    for p_dir, t in matched_tasks:
        p_res = p_dir.resolve()
        tid = str(t["id"]).upper()
        if single_proj:
            task_ids.append(tid)
        else:
            plabel = project_display_name(p_res, ws_root, b_res)
            task_ids.append(f"{plabel}:{tid}" if p_res != b_res else tid)
        pref = _task_prefix(tid)
        if pref not in prefixes:
            prefixes.append(pref)
        st = str(t.get("status", "")).upper()
        if st and st not in statuses:
            statuses.append(st)
        fn = str(t.get("file", default_act))
        if fn not in files:
            files.append(fn)

    tid_csv = ",".join(task_ids)
    headers: list[str] = [f"Task: {_sanitize_header_value(tid_csv)}"]
    if len(prefixes) == 1:
        headers.append(f"Prefix: {_sanitize_header_value(prefixes[0])}")
    if len(statuses) == 1:
        headers.append(f"Status: {_sanitize_header_value(statuses[0])}")
    if len(matched_tasks) == 1:
        base_title, _ = _strip_heading_note(str(matched_tasks[0][1]["title"]))
        headers.append(f"Title: {_sanitize_header_value(base_title)}")
    headers.append(f"Dir: {_sanitize_header_value(str(workdir))}")
    headers.append(f"Cmd: {_sanitize_header_value(prog_name())}")
    src_file = files[0] if len(files) == 1 else default_act
    return headers, tid_csv, src_file

def emit_context_bundle(
    opts: BundleOptions,
    base_dir: Path,
    render,
    matched_tasks: list[tuple[Path, dict[str, object]]] | None = None,
    explicit_dir: str | None = None,
) -> int:
    if matched_tasks:
        for p_dir, _ in matched_tasks:
            _ensure_paired_archive_file(p_dir)
    else:
        _ensure_paired_archive_file(base_dir)
    rc, out = _capture(render)
    if rc != 0 or not out.strip():
        sys.stdout.write(out)
        return rc
    if matched_tasks:
        headers, tid_csv, src_file = _build_matched_task_preamble(
            base_dir, matched_tasks, explicit_dir=explicit_dir
        )
        meta: dict[str, object] = {
            "kind": "prompt",
            "id": tid_csv,
            "name": f"{src_file}:{tid_csv}",
            "chain": BUNDLE_CHAIN,
        }
    else:
        b_workdir = _project_dir_path(base_dir)
        headers = [
            f"Dir: {_sanitize_header_value(str(b_workdir))}",
            f"Cmd: {_sanitize_header_value(prog_name())}",
        ]
        meta = {"kind": "prompt", "name": "todo", "chain": BUNDLE_CHAIN}
    _write_stream(opts, headers, meta, out)
    return 0

def emit_task_bundle(opts: BundleOptions, task_dir: Path, task_id: str | None, render) -> int:
    _ensure_paired_archive_file(task_dir)
    rc, out = _capture(render)
    head, sep, body = out.partition("\n\n")
    headers = head.splitlines()
    if rc != 0 or not sep or not headers or not all(CONTEXT_HEADER_RE.match(h) for h in headers):
        sys.stdout.write(out)
        return rc
    headers = _with_task_headers(headers, opts.role, task_dir=task_dir)
    tid = next((h.split(": ", 1)[1] for h in headers if h.startswith("Task: ")), task_id or "")
    src = TASK_SOURCE_RE.search(body)
    meta = {
        "kind": "prompt",
        "id": tid,
        "name": f"{src.group(1) if src else active_task_filename(task_dir)}:{tid}",
        "chain": BUNDLE_CHAIN,
    }
    _write_stream(opts, headers, meta, body, task_dir=task_dir)
    return 0

def emit_multi_task_bundle(
    opts: BundleOptions,
    base_dir: Path,
    matched_tasks: list[tuple[Path, dict[str, object]]],
    search: str | None = None,
    explicit_dir: str | None = None,
) -> int:
    if not matched_tasks:
        return 1
    for p_dir, _ in matched_tasks:
        _ensure_paired_archive_file(p_dir)
    pat = compile_search_pattern(search) if search is not None else None
    card_bodies: list[str] = []
    for p_dir, t in matched_tasks:
        card_bodies.append(
            format_task_card(
                p_dir,
                t,
                include_headers=False,
                search_pat=pat,
                context_dir=base_dir,
                explicit_dir=explicit_dir,
            ).rstrip()
        )
    prompt_body = "\n\n".join(card_bodies) + "\n"
    headers, tid_csv, src_file = _build_matched_task_preamble(
        base_dir, matched_tasks, explicit_dir=explicit_dir
    )
    meta = {
        "kind": "prompt",
        "id": tid_csv,
        "name": f"{src_file}:{tid_csv}",
        "chain": BUNDLE_CHAIN,
    }
    _write_stream(opts, headers, meta, prompt_body)
    return 0
