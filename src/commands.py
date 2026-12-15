@_discovery_scoped
def cmd_check(base_dir: Path, explicit_dir: str | None = None) -> int:
    act_p = active_task_path(base_dir)
    if not act_p.is_file():
        sys.stderr.write(f"{prog_name()}: no {act_p.name} found in {base_dir} (run '{prog_name()} --init' to create one)\n")
        return 1
    errors, count = validate_all(base_dir, explicit_dir=explicit_dir)
    if errors:
        for e in errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    sys.stdout.write(f"{prog_name()}: OK ({count} task(s) verified across TODO*.md)\n")
    return 0

def _write_task_file(path: Path, content: str) -> None:
    if not path.parent.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
    with os.fdopen(fd, "w", encoding="utf-8", closefd=True) as f:
        f.write(content)

def _default_todo_header(base_dir: Path) -> str:
    return ""

def _default_archive_header(base_dir: Path) -> str:
    return ""

def _commit_enabled(commit: bool) -> bool:
    env_commit = os.environ.get("TODO_MD_COMMIT", "").strip().lower() in ("1", "true", "yes")
    env_no_commit = os.environ.get("TODO_MD_NO_COMMIT", "").strip().lower() in ("1", "true", "yes")
    return (commit or env_commit) and not env_no_commit

def _has_git_dir_in_ancestors(base_dir: Path) -> bool:
    if os.environ.get("GIT_DIR") or os.environ.get("GIT_WORK_TREE"):
        return True
    try:
        cur = _project_dir_path(base_dir)
    except OSError:
        cur = base_dir.absolute()
    for d in (cur, *cur.parents):
        try:
            if (d / ".git").exists():
                return True
        except OSError:
            continue
    return False

def _git_run(base_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(_project_dir_path(base_dir)), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )

def _is_git_tracked_file(base_dir: Path, filename: str) -> bool:
    if not _project_dir_path(base_dir).is_dir():
        return False
    try:
        r_ls = _git_run(base_dir, "ls-files", "--error-unmatch", "--", filename)
    except OSError:
        return False
    return r_ls.returncode == 0

def _git_hooks_allowed(base_dir: Path) -> bool:
    if not _project_dir_path(base_dir).is_dir() or not _has_git_dir_in_ancestors(base_dir):
        return False
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    if (act_p.name, arch_p.name) != TASK_FILES:
        return _is_git_tracked_file(base_dir, act_p.name) or _is_git_tracked_file(base_dir, arch_p.name)
    return True

def _sync_upstream(base_dir: Path) -> None:
    if os.environ.get("TODO_MD_NO_GIT_PULL", "").strip().lower() in ("1", "true", "yes"):
        return
    if not _git_hooks_allowed(base_dir):
        return
    try:
        r_wt = _git_run(base_dir, "rev-parse", "--is-inside-work-tree")
    except OSError:
        return
    if r_wt.returncode != 0 or r_wt.stdout.strip() != "true":
        return
    if _git_run(base_dir, "rev-parse", "--abbrev-ref", "@{u}").returncode != 0:
        return
    r_st = _git_run(base_dir, "status", "--porcelain", "--untracked-files=no")
    if r_st.returncode != 0 or r_st.stdout.strip():
        return
    r_pull = _git_run(base_dir, "pull", "--ff-only", "--no-rebase", "--quiet")
    if r_pull.returncode != 0:
        detail = (r_pull.stderr or r_pull.stdout).strip()
        msg = (
            f"{prog_name()}: git pull --ff-only failed in {base_dir}; "
            "resolve the upstream state first (TODO_MD_NO_GIT_PULL=1 skips the sync)"
        )
        if detail:
            msg += f"\n{detail}"
        raise SystemExit(msg)

def _git_commit_todo(base_dir: Path, commit_msg: str, quiet: bool = False) -> None:
    if not _git_hooks_allowed(base_dir):
        return
    git_dir = _project_dir_path(base_dir)
    try:
        r_wt = subprocess.run(
            ["git", "-C", str(git_dir), "rev-parse", "--is-inside-work-tree"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
    except OSError:
        return
    if r_wt.returncode != 0 or r_wt.stdout.strip() != "true":
        return
    pair = task_file_pair_for_dir(base_dir)
    existing = [p.name for p in pair if p.is_file()]
    if not existing:
        return
    r_add = subprocess.run(
        ["git", "-C", str(git_dir), "add", "--", *existing],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if r_add.returncode != 0:
        return
    r_st = subprocess.run(
        ["git", "-C", str(git_dir), "status", "--porcelain", "--", *existing],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    if r_st.returncode != 0 or not r_st.stdout.strip():
        return
    st_lines = r_st.stdout.splitlines()
    changed = [f for f in existing if any(line.endswith(f) for line in st_lines)] or existing
    r_cm = subprocess.run(
        ["git", "-C", str(git_dir), "commit", "--only", "-m", commit_msg, "--", *existing],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if r_cm.returncode != 0:
        return
    r_sha = subprocess.run(
        ["git", "-C", str(git_dir), "rev-parse", "--short", "HEAD"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    sha = f" ({r_sha.stdout.strip()})" if r_sha.returncode == 0 and r_sha.stdout.strip() else ""
    if not quiet:
        sys.stdout.write(f"{prog_name()}: committed {', '.join(changed)}{sha}: {commit_msg}\n")

def _sort_todo_file(
    todo_path: Path,
    promote_id: str | None = None,
    base_dir: Path | None = None,
) -> None:
    if not todo_path.is_file():
        return
    raw = todo_path.read_text(encoding="utf-8")
    if not raw.strip():
        return
    tasks = parse_tasks_in_text(raw, todo_path.name)
    if not tasks:
        return
    eff_base = (
        base_dir
        if base_dir is not None
        else (
            canonical_project_target(todo_path.parent)
            if todo_path.name.lower() == "todo.md"
            else todo_path.parent
        )
    )
    ordered = _order_active_tasks(
        tasks,
        base_dir=eff_base,
        promote_id=promote_id,
        ready_statuses=frozenset({"WIP", "REVIEW", "NEXT"}),
    )
    sections = [str(t["section"]).rstrip() for t in ordered]
    new_text = "\n\n".join(sections) + "\n"
    if new_text != raw:
        _write_task_file(todo_path, new_text)

def _finalize_mutation(
    base_dir: Path,
    commit_msg: str,
    commit: bool = False,
    promote_id: str | None = None,
    quiet: bool = False,
) -> int:
    _sort_todo_file(active_task_path(base_dir), promote_id=promote_id, base_dir=base_dir)
    errors, _ = validate_all(base_dir)
    if errors:
        for e in errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    if _commit_enabled(commit):
        _git_commit_todo(base_dir, commit_msg, quiet=quiet)
    return 0

def cmd_init(
    base_dir: Path,
    argv: list[str] | None = None,
    force: bool = False,
    commit: bool = False,
) -> int:
    prog = prog_name()
    pos: list[str] = []
    for a in argv or []:
        if a == "--force":
            force = True
        elif a in ("--commit", "-c"):
            commit = True
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --init: {a}")
        else:
            pos.append(a)
    if not base_dir.is_dir():
        base_dir.mkdir(parents=True, exist_ok=True)
    _sync_upstream(base_dir)
    idea_text = " ".join(pos).strip() if pos else (_read_stdin_if_piped() or "").strip()
    todo_content = ""
    if idea_text:
        todo_content = f"# 🎯 [NEXT] F1: Project concept and initial design\n\n{idea_text}\n"
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    templates = (
        (act_p, todo_content),
        (arch_p, ""),
    )
    created: list[str] = []
    for p, content in templates:
        if p.exists() and not force:
            continue
        _write_task_file(p, content)
        created.append(p.name)
    if not created:
        sys.stdout.write(f"{prog}: TODO*.md files already exist in {base_dir} (use --force to overwrite)\n")
        return 0
    sys.stdout.write(f"{prog}: initialized {', '.join(created)} in {base_dir}\n")
    return _finalize_mutation(base_dir, f"Initialize {' and '.join(created)}", commit=commit)

def _extract_and_remove_task(text: str, target_id: str) -> tuple[dict[str, object] | None, str]:
    lines = text.splitlines()
    in_fence = False
    start_idx: int | None = None
    end_idx: int | None = None
    found_info: dict[str, object] | None = None
    for idx, line in enumerate(lines):
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
        if not in_fence and line.startswith("# "):
            if start_idx is not None:
                end_idx = idx
                break
            m = HEADING_RE.match(line)
            if m and m.group(3).upper() == target_id:
                emoji, status, tid, title = m.groups()
                start_idx = idx
                found_info = {"id": tid, "status": status, "emoji": emoji, "title": title, "line": idx + 1}
    if start_idx is None or found_info is None:
        return None, text
    if end_idx is None:
        end_idx = len(lines)
    section_lines = lines[start_idx:end_idx]
    while section_lines and not section_lines[-1].strip():
        section_lines.pop()
    found_info["lines"] = section_lines
    remaining = lines[:start_idx] + lines[end_idx:]
    new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(remaining).rstrip()) + "\n"
    return found_info, new_text

def _format_heading(status: str, tid: str, title: str, note: str | None = None) -> str:
    emoji = VALID_STATUSES[status]
    base_title, existing_note = _strip_heading_note(title)
    final_note = note.strip() if note is not None else existing_note
    if final_note:
        return f"# {emoji} [{status}] {tid}: {base_title} — *{final_note}*"
    return f"# {emoji} [{status}] {tid}: {base_title}"

def _insert_task_section(file_path: Path, section_lines: list[str], default_header: str = "", prepend: bool = False) -> None:
    if not file_path.is_file() or not file_path.read_text(encoding="utf-8").strip():
        _write_task_file(file_path, "\n".join(section_lines) + "\n")
        return
    existing = file_path.read_text(encoding="utf-8")
    if not prepend:
        _write_task_file(file_path, existing.rstrip() + "\n\n" + "\n".join(section_lines) + "\n")
        return
    if is_archive_task_file(file_path.parent, file_path.name):
        updated = section_lines + [""] + existing.splitlines()
        new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(updated).rstrip()) + "\n"
        _write_task_file(file_path, new_text)
        return
    lines = existing.splitlines()
    in_fence = False
    insert_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
        if not in_fence and line.startswith("# "):
            m = HEADING_RE.match(line)
            if m and m.group(2) == "WIP":
                continue
            insert_idx = idx
            break
    if insert_idx is None:
        _write_task_file(file_path, existing.rstrip() + "\n\n" + "\n".join(section_lines) + "\n")
        return
    updated = lines[:insert_idx] + section_lines + [""] + lines[insert_idx:]
    new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(updated).rstrip()) + "\n"
    _write_task_file(file_path, new_text)

def _parse_note_arg(rest: list[str]) -> tuple[list[str], str | None]:
    pos: list[str] = []
    note: str | None = None
    i = 0
    while i < len(rest):
        if rest[i] in ("-m", "--note", "--reason"):
            if i + 1 >= len(rest):
                raise SystemExit(f"{prog_name()}: {rest[i]} requires an argument")
            note = rest[i + 1]
            i += 2
        else:
            pos.append(rest[i])
            i += 1
    return pos, note

def _expand_task_id_args(raw_args: list[str]) -> list[str]:
    refs: list[str] = []
    for arg in raw_args:
        parts = [p.strip() for p in arg.split(",") if p.strip()]
        if not parts:
            return []
        refs.extend(parts)
    return refs

def cmd_transition(
    base_dir: Path,
    task_id: str,
    new_status: str | None = None,
    dest_file: str | None = None,
    note: str | None = None,
    promote_top: bool = False,
    reopen: bool = False,
    require_archived: bool = False,
    commit: bool = False,
    sync: bool = True,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    target = task_id.strip().upper()
    if new_status and new_status not in VALID_STATUSES:
        raise SystemExit(f"{prog_name()}: invalid status {new_status!r}; expected one of {', '.join(VALID_STATUSES)}")
    if sync:
        _sync_upstream(base_dir)
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = act_p.name, arch_p.name
    if dest_file == "TODO.md":
        dest_file = act_fname
    elif dest_file == "TODO_ARCHIVE.md":
        dest_file = arch_fname
    source_file: str | None = None
    found: dict[str, object] | None = None
    updated_source_text = ""
    for p in (act_p, arch_p):
        if not p.is_file():
            continue
        fname = p.name
        info, rem = _extract_and_remove_task(read_if_exists(p), target)
        if info is not None:
            source_file = fname
            found = info
            updated_source_text = rem
            break
    if found is None or source_file is None:
        sys.stderr.write(f"{prog_name()}: task {target!r} not found in TODO*.md under {base_dir}\n")
        return 1

    cur_status = str(found["status"])
    is_archived = source_file == arch_fname or cur_status in ("DONE", "CANCELED")
    final_status = new_status or cur_status
    base_title, existing_note = _strip_heading_note(str(found["title"]))

    if require_archived and not is_archived:
        sys.stderr.write(
            f"{prog_name()}: task {found['id']} is already active ([{cur_status}] in {source_file})\n"
        )
        return 1

    if is_archived:
        note_detail = f" (closing note: {existing_note})" if existing_note else ""
        if final_status in ("DONE", "CANCELED"):
            sys.stderr.write(
                f"{prog_name()}: task {found['id']} is already archived as [{cur_status}]{note_detail}; "
                f"use '{prog_name()} --reopen {found['id']}' or pass --reopen with --status/--promote to reopen it\n"
            )
            return 1
        if not reopen:
            sys.stderr.write(
                f"{prog_name()}: task {found['id']} is archived as [{cur_status}]{note_detail}; "
                f"pass --reopen or run '{prog_name()} --reopen {found['id']}' to move it back to {act_fname}\n"
            )
            return 1

    if dest_file is None:
        if final_status in ("DONE", "CANCELED"):
            dest_file = arch_fname
        else:
            dest_file = act_fname

    today_iso = date.today().isoformat()
    effective_note = note
    if is_archived and reopen:
        if effective_note is None:
            effective_note = ""
    elif dest_file == arch_fname and final_status in ("DONE", "CANCELED"):
        raw_note = effective_note.strip() if effective_note is not None else (existing_note or "")
        if raw_note:
            if not STALE_COMPLETION_NOTE_RE.match(raw_note) and today_iso not in raw_note:
                effective_note = f"{today_iso}, {raw_note}"
            else:
                effective_note = raw_note
        else:
            effective_note = today_iso

    tid = str(found["id"])
    sec_lines = list(found["lines"])  # type: ignore[arg-type]
    sec_lines[0] = _format_heading(final_status, tid, str(found["title"]), note=effective_note)
    sec_lines[0] = normalize_task_section_markdown([sec_lines[0]])[0]
    if _reject_invalid_section_markdown(
        [sec_lines[0]],
        tid=tid,
        fname=source_file,
        start_lineno=int(found.get("line", 1)),  # type: ignore[arg-type]
    ):
        return 1

    if require_archived or (is_archived and reopen):
        commit_msg = f"Reopen task {tid} as {final_status}: {base_title}"
    elif final_status == "DONE":
        commit_msg = f"Complete task {tid}: {base_title}"
    elif final_status == "CANCELED":
        commit_msg = f"Cancel task {tid}: {base_title}"
    elif promote_top and final_status == "NEXT":
        commit_msg = f"Promote task {tid} to NEXT: {base_title}"
    else:
        commit_msg = f"Mark task {tid} as {final_status}: {base_title}"

    if dest_file == source_file and not promote_top and final_status == cur_status:
        src_path = act_p.parent / source_file
        orig_lines = read_if_exists(src_path).splitlines()
        in_fence = False
        for idx, line in enumerate(orig_lines):
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
            if not in_fence and line.startswith("# "):
                m = HEADING_RE.match(line)
                if m and m.group(3).upper() == target:
                    orig_lines[idx] = sec_lines[0]
                    break
        _write_task_file(src_path, "\n".join(orig_lines) + "\n")
        sys.stdout.write(f"{prog_name()}: updated {target} -> [{final_status}] in {source_file}\n")
        rc = _finalize_mutation(base_dir, commit_msg, commit=commit)
        if rc == 0 and cur_status not in SATISFIED_STATUSES and final_status in SATISFIED_STATUSES:
            unblocked = find_newly_unblocked_tasks(
                base_dir,
                tid,
                base_dir=context_dir,
                explicit_dir=explicit_dir,
            )
            if unblocked:
                sys.stdout.write(f"Unblocked: {', '.join(unblocked)}\n")
        return rc

    _write_task_file(act_p.parent / source_file, updated_source_text)
    default_hdrs = {
        act_fname: _default_todo_header(base_dir),
        arch_fname: _default_archive_header(base_dir),
    }
    _insert_task_section(
        act_p.parent / dest_file,
        sec_lines,
        default_hdrs.get(dest_file, ""),
        prepend=(dest_file == arch_fname or (promote_top and dest_file == act_fname)),
    )
    if dest_file == source_file:
        if promote_top:
            sys.stdout.write(f"{prog_name()}: promoted {target} ([{final_status}]) to top of {dest_file}\n")
        else:
            sys.stdout.write(f"{prog_name()}: updated {target} -> [{final_status}] in {source_file}\n")
    else:
        sys.stdout.write(f"{prog_name()}: moved {target} ([{final_status}]) from {source_file} -> {dest_file}\n")
    rc = _finalize_mutation(
        base_dir,
        commit_msg,
        commit=commit,
        promote_id=(target if promote_top and dest_file == act_fname else None),
    )
    if rc == 0 and cur_status not in SATISFIED_STATUSES and final_status in SATISFIED_STATUSES:
        unblocked = find_newly_unblocked_tasks(
            base_dir,
            tid,
            base_dir=context_dir,
            explicit_dir=explicit_dir,
        )
        if unblocked:
            sys.stdout.write(f"Unblocked: {', '.join(unblocked)}\n")
    return rc

def _dedup_targets(targets: list[tuple[Path, str]]) -> list[tuple[Path, str]]:
    seen: set[tuple[Path, str]] = set()
    unique: list[tuple[Path, str]] = []
    for tdir, tid in targets:
        norm_id = tid.strip().upper()
        key = (tdir.resolve(), norm_id)
        if key not in seen:
            seen.add(key)
            unique.append((tdir, norm_id))
    return unique


def cmd_transition_batch(
    targets: list[tuple[Path, str]],
    new_status: str | None = None,
    dest_file: str | None = None,
    note: str | None = None,
    promote_top: bool = False,
    reopen: bool = False,
    require_archived: bool = False,
    commit: bool = False,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    if new_status and new_status not in VALID_STATUSES:
        raise SystemExit(f"{prog_name()}: invalid status {new_status!r}; expected one of {', '.join(VALID_STATUSES)}")
    targets = _dedup_targets(targets)
    seen_dirs: set[Path] = set()
    for tdir, _ in targets:
        resolved_dir = tdir.resolve()
        if resolved_dir not in seen_dirs:
            seen_dirs.add(resolved_dir)
            _sync_upstream(tdir)
    for tdir, tid in targets:
        rc = cmd_transition(
            tdir,
            tid,
            new_status=new_status,
            dest_file=dest_file,
            note=note,
            promote_top=promote_top,
            reopen=reopen,
            require_archived=require_archived,
            commit=commit,
            sync=False,
            context_dir=base_dir,
            explicit_dir=explicit_dir,
        )
        if rc != 0:
            return rc
    return 0


def _resolve_done_target_status(
    tdir: Path,
    tid: str,
    force_archive: bool = False,
) -> tuple[str, str]:
    target = tid.strip().upper()
    todo_path, arch_path = task_file_pair_for_dir(tdir)
    act_fname, arch_fname = todo_path.name, arch_path.name
    if force_archive or _task_prefix(target) in ("D", "L"):
        return "DONE", arch_fname
    if todo_path.is_file():
        for t in parse_tasks_in_text(read_if_exists(todo_path), act_fname):
            if str(t["id"]).upper() == target:
                st = str(t["status"]).upper()
                if st == "REVIEW":
                    return "DONE", arch_fname
                _, h_note = _strip_heading_note(str(t["title"]))
                if h_note and STALE_COMPLETION_NOTE_RE.match(h_note):
                    return "DONE", arch_fname
                return "REVIEW", act_fname
    return "DONE", arch_fname

def cmd_done_batch(
    targets: list[tuple[Path, str]],
    note: str | None = None,
    force_archive: bool = False,
    commit: bool = False,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    targets = _dedup_targets(targets)
    seen_dirs: set[Path] = set()
    for tdir, _ in targets:
        resolved_dir = tdir.resolve()
        if resolved_dir not in seen_dirs:
            seen_dirs.add(resolved_dir)
            _sync_upstream(tdir)
    for tdir, tid in targets:
        new_st, dest_f = _resolve_done_target_status(tdir, tid, force_archive=force_archive)
        rc = cmd_transition(
            tdir,
            tid,
            new_status=new_st,
            dest_file=dest_f,
            note=note,
            commit=commit,
            sync=False,
            context_dir=base_dir,
            explicit_dir=explicit_dir,
        )
        if rc != 0:
            return rc
    return 0

def cmd_reopen(
    base_dir: Path,
    argv: list[str],
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    target_status = "NEW"
    note: str | None = None
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a in ("--status", "-s"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            target_status = argv[i + 1].upper()
            i += 2
        elif a.startswith("--status="):
            target_status = a.split("=", 1)[1].upper()
            i += 1
        elif a in ("-m", "--note", "--reason"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            note = argv[i + 1]
            i += 2
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --reopen: {a}")
        else:
            pos.append(a)
            i += 1

    raw_ids = _expand_task_id_args(pos)
    if not raw_ids:
        raise SystemExit(f"{prog}: usage: {prog} --reopen <ID>... [--status STATUS] [-m NOTE]")
    if target_status not in ACTIVE_STATUS_ORDER:
        raise SystemExit(
            f"{prog}: --reopen --status must be an active status ({', '.join(ACTIVE_STATUS_ORDER)}), got {target_status!r}"
        )
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    return cmd_transition_batch(
        targets,
        new_status=target_status,
        dest_file="TODO.md",
        note=note,
        promote_top=(target_status in ("WIP", "NEXT")),
        reopen=True,
        require_archived=True,
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )

def _resolve_body_arg(body: str | list[str] | None) -> str | None:
    if isinstance(body, list):
        if not body:
            return _read_stdin_if_piped()
        parts: list[str] = []
        stdin_cache: str | None = None
        for item in body:
            if item == "-":
                if sys.stdin.isatty():
                    raise SystemExit(f"{prog_name()}: -b - / --body - requires non-TTY stdin")
                if stdin_cache is None:
                    stdin_cache = sys.stdin.read()
                parts.append(stdin_cache)
            else:
                parts.append(item)
        return "\n".join(parts)
    if body == "-":
        if sys.stdin.isatty():
            raise SystemExit(f"{prog_name()}: -b - / --body - requires non-TTY stdin")
        return sys.stdin.read()
    if body is None:
        return _read_stdin_if_piped()
    return body

def _normalize_depends_clauses(raw_items: list[str]) -> list[str]:
    clauses: list[str] = []
    for item in raw_items:
        if not item.strip():
            continue
        for sub_item in re.split(r"[,;\r\n]+", item):
            stages, err = parse_depends_clause(sub_item)
            if err:
                raise SystemExit(
                    f"{prog_name()}: invalid --depends value {item!r}: {err}; "
                    "expected <ID> or <project>:<ID> separated by ',', '->', and ';'"
                )
            clauses.append(" -> ".join(", ".join(stage) for stage in stages))
    return clauses

def _normalize_role_override(raw_role: str) -> str:
    if "\n" in raw_role or "\r" in raw_role:
        raise SystemExit(f"{prog_name()}: role=<role> value must be a single line")
    stripped = raw_role.strip()
    if not stripped:
        raise SystemExit(f"{prog_name()}: role=<role> requires a non-empty role name")
    role = stripped.lower()
    if not ROLE_NAME_RE.match(role):
        raise SystemExit(
            f"{prog_name()}: invalid role=<role> value {stripped!r}; "
            "expected lowercase role identifier matching ^[a-z][a-z0-9_-]*$"
        )
    return role

def _normalize_prefix_arg(raw_prefix: str) -> str:
    if "\n" in raw_prefix or "\r" in raw_prefix:
        raise SystemExit(f"{prog_name()}: --prefix value must be a single letter A-Z")
    stripped = raw_prefix.strip().upper()
    if not re.fullmatch(r"[A-Z]", stripped):
        raise SystemExit(
            f"{prog_name()}: invalid --prefix value {raw_prefix!r}; expected a single letter A-Z"
        )
    return stripped

def _apply_depends_to_body_lines(lines: list[str], depends_clauses: list[str] | None) -> list[str]:
    if depends_clauses is None:
        return lines
    filtered: list[str] = []
    in_fence = False
    for line in lines:
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
        if not in_fence and (DEPENDS_LINE_RE.match(line) or EMPTY_DEPENDS_LINE_RE.match(line)):
            continue
        filtered.append(line)
    while filtered and not filtered[0].strip():
        filtered.pop(0)
    while filtered and not filtered[-1].strip():
        filtered.pop()
    if not depends_clauses:
        return filtered
    dep_lines = [f"- Depends on: {clause}" for clause in depends_clauses]
    return [*dep_lines, *filtered] if filtered else dep_lines

def _fenced_matches(lines: list[str], pred) -> list[str]:
    found: list[str] = []
    in_fence = False
    for line in lines:
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if not in_fence and pred(line):
            found.append(line)
    return found

def _reject_invalid_section_markdown(
    sec_lines: list[str], tid: str, fname: str = "TODO.md", start_lineno: int = 1
) -> bool:
    md_errors = validate_task_section_markdown(
        sec_lines, tid=tid, fname=fname, start_lineno=start_lineno
    )
    if not md_errors:
        return False
    for err in md_errors:
        sys.stderr.write(f"ERROR: {err}\n")
    return True


def _preserve_old_body_lines(
    old_body: list[str], new_body: list[str], depends_clauses: list[str] | None
) -> list[str]:
    result = list(new_body)
    if depends_clauses is None:
        has_depends = _fenced_matches(
            result, lambda l: bool(DEPENDS_LINE_RE.match(l) or EMPTY_DEPENDS_LINE_RE.match(l))
        )
        old_depends = _fenced_matches(old_body, lambda l: bool(DEPENDS_LINE_RE.match(l)))
        if old_depends and not has_depends:
            result = [*old_depends, *result]
    return result

def cmd_add(
    base_dir: Path,
    argv: list[str],
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    status = "NEW"
    prepend = False
    quiet = False
    prefix: str | None = None
    note: str | None = None
    body_parts: list[str] = []
    depends_raw: list[str] = []
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a in ("-q", "--quiet"):
            quiet = True
            i += 1
        elif a == "--next":
            status = "NEXT"
            prepend = True
            i += 1
        elif a in ("-p", "--prefix"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            prefix = argv[i + 1].strip().upper()
            if not re.fullmatch(r"[A-Z]", prefix):
                raise SystemExit(f"{prog}: invalid ID prefix {argv[i + 1]!r}; expected a single letter A-Z")
            i += 2
        elif a in ("--status", "-s"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            status = argv[i + 1].upper()
            if status in ("WIP", "NEXT"):
                prepend = True
            i += 2
        elif a in ("-m", "--note", "--reason"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            note = argv[i + 1]
            i += 2
        elif a in ("-b", "--body"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            body_parts.append(argv[i + 1])
            i += 2
        elif a in ("--depends", "-d"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            depends_raw.append(argv[i + 1])
            i += 2
        elif a in ("-t", "--title"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            pos.append(argv[i + 1])
            i += 2
        elif a.startswith("-"):
            can_be_dash_title = (
                (len(pos) == 1 and bool(re.fullmatch(r"[A-Za-z](?:\d+)?", pos[0].strip())))
                or (
                    len(pos) == 2
                    and not re.fullmatch(r"[A-Za-z](?:\d+)?", pos[0].strip())
                    and bool(re.fullmatch(r"[A-Za-z](?:\d+)?", pos[1].strip()))
                )
                or (len(pos) == 0 and (i + 1 >= len(argv) or argv[i + 1] in ADD_KNOWN_OPTIONS))
            )
            if can_be_dash_title:
                pos.append(a)
                i += 1
            else:
                raise SystemExit(f"{prog}: unknown option for --add: {a}")
        else:
            pos.append(a)
            i += 1

    if status not in ACTIVE_STATUS_ORDER:
        raise SystemExit(f"{prog}: --add status must be WIP, NEXT, QUESTION, NEW, HOLD, or REVIEW (got {status!r})")

    if len(pos) >= 2 and not re.fullmatch(r"[A-Za-z](?:\d+)?", pos[0].strip()):
        cand_proj = pos[0].strip().replace("\\", "/").strip("/")
        if cand_proj and ".." not in cand_proj.split("/") and has_todo_projects_config(base_dir, explicit_dir=explicit_dir):
            ws_root = resolve_workspace_root(base_dir, explicit_dir=explicit_dir)
            ext_dir = lookup_external_alias(base_dir, ws_root, cand_proj)
            if ext_dir is not None and is_todo_project(ext_dir):
                base_dir = ext_dir
                pos = pos[1:]

    _project_dir_path(base_dir).mkdir(parents=True, exist_ok=True)
    _sync_upstream(base_dir)
    if len(pos) == 1:
        tid = next_free_id(base_dir, prefix or DEFAULT_TASK_PREFIX)
        title = pos[0].strip()
    elif len(pos) == 2 and prefix is None:
        first, second = pos[0].strip(), pos[1].strip()
        if re.fullmatch(r"[A-Za-z]", first):
            tid = next_free_id(base_dir, first.upper())
            title = second
        elif re.fullmatch(r"[A-Za-z]\d+", first):
            tid = next_free_id(base_dir, first[0].upper())
            title = second
            if first.upper() != tid:
                sys.stderr.write(
                    f"{prog}: note: ignoring explicit ID {first.upper()}; auto-assigned {tid}\n"
                )
        else:
            raise SystemExit(f"{prog}: invalid ID prefix {first!r}; expected a single letter A-Z (e.g. F, B, P)")
    else:
        raise SystemExit(
            f"{prog}: usage: {prog} --add [<PREFIX>] <TITLE> [-p PREFIX] [-q|--quiet] [--next] [--status STATUS] [-m NOTE] [-b BODY] [--depends SPEC]"
        )

    if not title:
        raise SystemExit(f"{prog}: task title cannot be empty")

    body = _resolve_body_arg(body_parts or None)
    depends_clauses = _normalize_depends_clauses(depends_raw) if depends_raw else None
    body_lines = body.strip().splitlines() if body and body.strip() else []
    body_lines = _apply_depends_to_body_lines(body_lines, depends_clauses)

    heading = _format_heading(status, tid, title, note=note)
    sec_lines = [heading]
    if body_lines:
        sec_lines.extend(["", *body_lines])

    act_p, arch_p = task_file_pair_for_dir(base_dir)
    sec_lines = normalize_task_section_markdown(sec_lines)
    if _reject_invalid_section_markdown(sec_lines, tid=tid, fname=act_p.name, start_lineno=1):
        return 1

    if not arch_p.exists():
        _write_task_file(arch_p, "")
    _insert_task_section(act_p, sec_lines, _default_todo_header(base_dir), prepend=prepend)
    if quiet:
        sys.stdout.write(f"{tid}\n")
    else:
        sys.stdout.write(f"{prog}: added {tid} ([{status}]) to {act_p.name}\n")
    base_title, _ = _strip_heading_note(title)
    return _finalize_mutation(
        base_dir,
        f"Add task {tid}: {base_title}",
        commit=commit,
        promote_id=(tid if prepend else None),
        quiet=quiet,
    )

def cmd_edit(
    base_dir: Path,
    argv: list[str],
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    new_status: str | None = None
    promote_top = False
    new_title: str | None = None
    note: str | None = None
    clear_note = False
    body_parts: list[str] = []
    depends_raw: list[str] | None = None
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a == "--next":
            new_status = "NEXT"
            promote_top = True
            i += 1
        elif a in ("--status", "-s"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            new_status = argv[i + 1].strip().upper()
            promote_top = new_status in ("WIP", "NEXT")
            i += 2
        elif a.startswith("--status="):
            new_status = a.split("=", 1)[1].strip().upper()
            promote_top = new_status in ("WIP", "NEXT")
            i += 1
        elif a in ("-t", "--title"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            new_title = argv[i + 1]
            i += 2
        elif a in ("-m", "--note", "--reason"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            note = argv[i + 1]
            if note == "":
                clear_note = True
            i += 2
        elif a in ("-b", "--body"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            body_parts.append(argv[i + 1])
            i += 2
        elif a in ("--depends", "-d"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            if depends_raw is None:
                depends_raw = []
            depends_raw.append(argv[i + 1])
            i += 2
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --edit: {a}")
        else:
            pos.append(a)
            i += 1

    if new_status is not None:
        if new_status in ("DONE", "CANCELED"):
            raise SystemExit(
                f"{prog}: --edit --status must be an active status (WIP, NEXT, QUESTION, NEW, HOLD, or REVIEW), "
                f"got {new_status!r}; use '{prog} --done' or '{prog} --cancel' to archive tasks"
            )
        if new_status not in ACTIVE_STATUS_ORDER:
            raise SystemExit(f"{prog}: --edit status must be WIP, NEXT, QUESTION, NEW, HOLD, or REVIEW (got {new_status!r})")

    raw_ids = _expand_task_id_args(pos)
    if not raw_ids:
        raise SystemExit(
            f"{prog}: usage: {prog} --edit <ID>... [--next] [--status STATUS] [-t TITLE] [-m NOTE] [-b BODY] [--depends SPEC]"
        )
    body = _resolve_body_arg(body_parts or None)
    depends_clauses = _normalize_depends_clauses(depends_raw) if depends_raw is not None else None
    if new_status is None and new_title is None and note is None and body is None and depends_clauses is None:
        raise SystemExit(
            f"{prog}: --edit requires at least one of --next, --status STATUS, -t TITLE, -m NOTE, -b BODY, --depends, or stdin"
        )
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    seen_dirs: set[Path] = set()
    for tdir, _ in targets:
        res_dir = tdir.resolve()
        if res_dir not in seen_dirs:
            seen_dirs.add(res_dir)
            _sync_upstream(tdir)
    for tdir, resolved_id in targets:
        rc = _edit_single_task(
            tdir,
            resolved_id.upper(),
            new_title=new_title,
            note=note,
            clear_note=clear_note,
            body=body,
            depends_clauses=depends_clauses,
            new_status=new_status,
            promote_top=promote_top,
            commit=commit,
        )
        if rc != 0:
            return rc
    return 0

def _edit_single_task(
    base_dir: Path,
    target: str,
    new_title: str | None,
    note: str | None,
    clear_note: bool,
    body: str | None,
    depends_clauses: list[str] | None,
    commit: bool,
    new_status: str | None = None,
    promote_top: bool = False,
) -> int:
    prog = prog_name()
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = act_p.name, arch_p.name
    for p in (act_p, arch_p):
        if not p.is_file():
            continue
        fname = p.name
        lines = read_if_exists(p).splitlines()
        in_fence = False
        start_idx: int | None = None
        end_idx: int | None = None
        matched_groups: tuple[str, str, str, str] | None = None
        for idx, line in enumerate(lines):
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
            if not in_fence and line.startswith("# "):
                if start_idx is not None:
                    end_idx = idx
                    break
                m = HEADING_RE.match(line)
                if m and m.group(3).upper() == target:
                    start_idx = idx
                    matched_groups = (m.group(1), m.group(2), m.group(3), m.group(4))
        if start_idx is None or matched_groups is None:
            continue
        if end_idx is None:
            end_idx = len(lines)
        _, status, tid, old_full_title = matched_groups
        base_title, old_note = _strip_heading_note(old_full_title)
        if new_status is not None and (fname == arch_fname or status in ("DONE", "CANCELED")):
            note_detail = f" (closing note: {old_note})" if old_note else ""
            sys.stderr.write(
                f"{prog}: task {tid} is archived as [{status}]{note_detail}; "
                f"use '{prog} --reopen {tid}' or pass --reopen with --status/--promote to reopen it\n"
            )
            return 1
        final_status = new_status if new_status is not None else status
        final_title = new_title.strip() if new_title is not None else base_title
        final_note = None if clear_note else (note if note is not None else old_note)
        heading = _format_heading(final_status, tid, final_title, note=final_note)

        if body is not None:
            body_lines = body.strip().splitlines() if body.strip() else []
            body_lines = _preserve_old_body_lines(lines[start_idx + 1:end_idx], body_lines, depends_clauses)
            body_lines = _apply_depends_to_body_lines(body_lines, depends_clauses)
            new_sec = [heading]
            if body_lines:
                new_sec.extend(["", *body_lines])
            new_sec.append("")
        else:
            old_sec = lines[start_idx:end_idx]
            if depends_clauses is not None:
                body_lines = _apply_depends_to_body_lines(old_sec[1:], depends_clauses)
                new_sec = [heading, *(["", *body_lines] if body_lines else []), ""]
            else:
                old_sec[0] = heading
                new_sec = old_sec

        new_sec = normalize_task_section_markdown(new_sec)
        if _reject_invalid_section_markdown(new_sec, tid=tid, fname=fname, start_lineno=start_idx + 1):
            return 1

        updated_lines = lines[:start_idx] + new_sec + lines[end_idx:]
        new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(updated_lines).rstrip()) + "\n"
        _write_task_file(p, new_text)
        sys.stdout.write(f"{prog}: updated task {tid} in {fname}\n")
        return _finalize_mutation(
            base_dir,
            f"Update task {tid}: {final_title}",
            commit=commit,
            promote_id=(tid if promote_top and fname == act_fname else None),
        )

    sys.stderr.write(f"{prog}: task {target!r} not found in TODO*.md under {base_dir}\n")
    return 1

def cmd_append(
    base_dir: Path,
    argv: list[str],
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    body_parts: list[str] = []
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a in ("-b", "--body", "-m", "--note"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            body_parts.append(argv[i + 1])
            i += 2
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --append: {a}")
        else:
            pos.append(a)
            i += 1

    raw_ids = _expand_task_id_args(pos)
    if not raw_ids:
        raise SystemExit(f"{prog}: usage: {prog} --append <ID>... [-b TEXT]")
    body = _resolve_body_arg(body_parts or None)
    if not body or not body.strip():
        raise SystemExit(f"{prog}: --append requires non-empty text via -b TEXT or stdin")
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    seen_dirs: set[Path] = set()
    for tdir, _ in targets:
        res_dir = tdir.resolve()
        if res_dir not in seen_dirs:
            seen_dirs.add(res_dir)
            _sync_upstream(tdir)
    for tdir, resolved_id in targets:
        rc = _append_single_task(tdir, resolved_id.strip().upper(), body.strip(), commit=commit)
        if rc != 0:
            return rc
    return 0

def _append_single_task(
    base_dir: Path,
    target: str,
    body_text: str,
    commit: bool,
) -> int:
    prog = prog_name()
    for p in task_file_pair_for_dir(base_dir):
        if not p.is_file():
            continue
        fname = p.name
        lines = read_if_exists(p).splitlines()
        in_fence = False
        start_idx: int | None = None
        end_idx: int | None = None
        matched_title = ""
        for idx, line in enumerate(lines):
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
            if not in_fence and line.startswith("# "):
                if start_idx is not None:
                    end_idx = idx
                    break
                m = HEADING_RE.match(line)
                if m and m.group(3).upper() == target:
                    start_idx = idx
                    matched_title = m.group(4)
        if start_idx is None:
            continue
        if end_idx is None:
            end_idx = len(lines)
        sec_lines = lines[start_idx:end_idx]
        while sec_lines and not sec_lines[-1].strip():
            sec_lines.pop()
        sec_lines.extend(["", *body_text.splitlines(), ""])
        sec_lines = normalize_task_section_markdown(sec_lines)
        if _reject_invalid_section_markdown(sec_lines, tid=target, fname=fname, start_lineno=start_idx + 1):
            return 1
        updated_lines = lines[:start_idx] + sec_lines + lines[end_idx:]
        new_text = re.sub(r"\n{3,}", "\n\n", "\n".join(updated_lines).rstrip()) + "\n"
        _write_task_file(p, new_text)
        sys.stdout.write(f"{prog}: appended to {target} in {fname}\n")
        base_title, _ = _strip_heading_note(matched_title)
        return _finalize_mutation(base_dir, f"Append to task {target}: {base_title}", commit=commit)

    sys.stderr.write(f"{prog}: task {target!r} not found in TODO*.md under {base_dir}\n")
    return 1

def _parse_rename_pairs(prog: str, pos: list[str]) -> list[tuple[str, str]]:
    usage = f"{prog}: usage: {prog} --rename <OLD> <NEW|PREFIX> | <OLD>=<NEW|PREFIX>... [-c]"
    if not pos:
        raise SystemExit(usage)
    if len(pos) == 2 and "=" not in pos[0] and "=" not in pos[1] and "," not in pos[0] and "," not in pos[1]:
        return [(pos[0].strip(), pos[1].strip())]
    tokens = _expand_task_id_args(pos)
    if not tokens or any("=" not in tok for tok in tokens):
        raise SystemExit(usage)
    pairs: list[tuple[str, str]] = []
    for tok in tokens:
        left, right = tok.split("=", 1)
        left, right = left.strip(), right.strip()
        if not left or not right or "=" in right:
            raise SystemExit(usage)
        pairs.append((left, right))
    return pairs

def _rewrite_depends_text(
    text: str,
    local_map: dict[str, str] | None = None,
    qualified_checker=None,
) -> tuple[str, bool]:
    lines = text.splitlines()
    in_fence = False
    changed = False
    for idx, line in enumerate(lines):
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = DEPENDS_LINE_RE.match(line)
        if not m:
            continue
        raw_rhs = m.group(1)
        sub_clauses = re.split(r"[,;\r\n]+", raw_rhs)
        parsed_branches: list[list[list[str]]] = []
        valid_line = True
        for sub_c in sub_clauses:
            stages, err = parse_depends_clause(sub_c)
            if err or not stages:
                valid_line = False
                break
            parsed_branches.append(stages)
        if not valid_line or not parsed_branches:
            continue
        line_changed = False
        branch_strs: list[str] = []
        for stages in parsed_branches:
            new_stages: list[list[str]] = []
            for stage in stages:
                new_stage: list[str] = []
                seen: set[str] = set()
                for ref in stage:
                    new_ref = ref
                    pm = PROJECT_TASK_RE.match(ref)
                    if pm:
                        if qualified_checker is not None:
                            mapped = qualified_checker(pm.group(1), pm.group(2).upper())
                            if mapped is not None:
                                new_ref = f"{pm.group(1)}:{mapped}"
                    elif local_map and ref.upper() in local_map:
                        new_ref = local_map[ref.upper()]
                    if new_ref != ref:
                        line_changed = True
                    if new_ref not in seen:
                        seen.add(new_ref)
                        new_stage.append(new_ref)
                new_stages.append(new_stage)
            branch_strs.append(" -> ".join(", ".join(st) for st in new_stages))
        if line_changed:
            prefix_part = line[:line.lower().index("depends on:") + len("depends on:")]
            sep = "; " if ";" in raw_rhs else ", "
            clause_str = sep.join(branch_strs)
            lines[idx] = f"{prefix_part} {clause_str}"
            changed = True
    if not changed:
        return text, False
    return "\n".join(lines) + ("\n" if text.endswith("\n") else ""), True

def _rewrite_project_tasks_and_deps(
    tdir: Path,
    rename_map: dict[str, str],
    ws_root: Path,
) -> None:
    t_res = tdir.resolve()

    def _qual_self(proj_part: str, tid_up: str) -> str | None:
        if tid_up not in rename_map or not has_todo_projects_config(t_res):
            return None
        r_proj = lookup_external_alias(t_res, ws_root, proj_part)
        return rename_map[tid_up] if r_proj == t_res else None

    for p in task_file_pair_for_dir(tdir):
        if not p.is_file():
            continue
        raw = read_if_exists(p)
        lines = raw.splitlines()
        in_fence = False
        changed = False
        for idx, line in enumerate(lines):
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
                continue
            if not in_fence and line.startswith("# "):
                m = HEADING_RE.match(line)
                if m:
                    emoji, status, tid, title = m.groups()
                    tid_up = tid.upper()
                    if tid_up in rename_map and rename_map[tid_up] != tid_up:
                        lines[idx] = f"# {emoji} [{status}] {rename_map[tid_up]}: {title}"
                        changed = True
        joined = "\n".join(lines) + ("\n" if raw.endswith("\n") else "")
        rewritten, dep_changed = _rewrite_depends_text(joined, local_map=rename_map, qualified_checker=_qual_self)
        if changed or dep_changed:
            _write_task_file(p, rewritten)

def cmd_rename(
    base_dir: Path,
    argv: list[str],
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    pos: list[str] = []
    for a in argv:
        if a in ("--commit", "-c"):
            commit = True
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --rename: {a}")
        else:
            pos.append(a)
    raw_pairs = _parse_rename_pairs(prog, pos)
    by_dir: list[tuple[Path, list[tuple[str, str]]]] = []
    dir_map: dict[Path, list[tuple[str, str]]] = {}
    for raw_old, raw_target in raw_pairs:
        tdir, old_tid = resolve_project_task_ref(base_dir, raw_old, explicit_dir=explicit_dir)
        old_up = old_tid.strip().upper()
        if not re.fullmatch(r"[A-Z]\d+", old_up):
            raise SystemExit(f"{prog}: invalid task ID {raw_old!r}; expected <PREFIX><NUM> (e.g. F1)")
        target_up = raw_target.strip().upper()
        if not re.fullmatch(r"[A-Z](?:\d+)?", target_up):
            raise SystemExit(
                f"{prog}: invalid rename target {raw_target!r}; expected <PREFIX><NUM> or a single-letter prefix A-Z"
            )
        if re.fullmatch(r"[A-Z]\d+", target_up):
            target_up = f"{target_up[0]}{int(target_up[1:])}"
        res_dir = tdir.resolve()
        if res_dir not in dir_map:
            dir_map[res_dir] = []
            by_dir.append((tdir, dir_map[res_dir]))
        dir_map[res_dir].append((old_up, target_up))

    for tdir, _ in by_dir:
        _sync_upstream(tdir)

    resolved_batches: list[tuple[Path, list[tuple[str, str]], dict[str, str]]] = []
    for tdir, pairs in by_dir:
        tasks = collect_all_tasks(tdir)
        existing_ids = {str(t["id"]).upper() for t in tasks}
        seen_olds: set[str] = set()
        for old_id, _ in pairs:
            if old_id in seen_olds:
                raise SystemExit(f"{prog}: duplicate source task ID {old_id} in rename batch")
            seen_olds.add(old_id)
            if old_id not in existing_ids:
                sys.stderr.write(f"{prog}: task {old_id!r} not found in TODO*.md under {tdir}\n")
                return 1
        remaining_ids = existing_ids - seen_olds
        allocated_explicit: set[str] = set()
        for old_id, target in pairs:
            if len(target) > 1:
                if target in remaining_ids or target in allocated_explicit:
                    sys.stderr.write(f"{prog}: cannot rename to {target}: task ID already in use in {tdir}\n")
                    return 1
                allocated_explicit.add(target)
        occupied = set(remaining_ids) | allocated_explicit
        max_by_prefix: dict[str, int] = {}
        for tid in occupied:
            p, num = tid[0], int(tid[1:])
            max_by_prefix[p] = max(max_by_prefix.get(p, 0), num)
        final_pairs: list[tuple[str, str]] = []
        rename_map: dict[str, str] = {}
        for old_id, target in pairs:
            if len(target) == 1:
                nxt = max_by_prefix.get(target, 0) + 1
                while f"{target}{nxt}" in occupied:
                    nxt += 1
                new_id = f"{target}{nxt}"
                max_by_prefix[target] = nxt
                occupied.add(new_id)
            else:
                new_id = target
            final_pairs.append((old_id, new_id))
            rename_map[old_id] = new_id
        resolved_batches.append((tdir, final_pairs, rename_map))

    for tdir, final_pairs, rename_map in resolved_batches:
        ws_root = resolve_workspace_root(tdir, explicit_dir=explicit_dir)
        _rewrite_project_tasks_and_deps(tdir, rename_map, ws_root)
        for old_id, new_id in final_pairs:
            sys.stdout.write(f"{prog}: renamed {old_id} -> {new_id}\n")
        summary = ", ".join(f"{o} -> {n}" for o, n in final_pairs)
        rc = _finalize_mutation(tdir, f"Rename task(s): {summary}", commit=commit)
        if rc != 0:
            return rc
    return 0
