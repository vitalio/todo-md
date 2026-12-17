from __future__ import annotations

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
    try:
        r_wt = _git_run(base_dir, "rev-parse", "--is-inside-work-tree")
    except OSError:
        return
    if r_wt.returncode != 0 or r_wt.stdout.strip() != "true":
        return
    pair = task_file_pair_for_dir(base_dir)
    existing = [p.name for p in pair if p.is_file()]
    if not existing:
        return
    if _git_run(base_dir, "add", "--", *existing).returncode != 0:
        return
    r_st = _git_run(base_dir, "status", "--porcelain", "--", *existing)
    if r_st.returncode != 0 or not r_st.stdout.strip():
        return
    st_lines = r_st.stdout.splitlines()
    changed = [f for f in existing if any(line.endswith(f) for line in st_lines)] or existing
    if _git_run(base_dir, "commit", "--only", "-m", commit_msg, "--", *existing).returncode != 0:
        return
    r_sha = _git_run(base_dir, "rev-parse", "--short", "HEAD")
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


def _insert_task_section(file_path: Path, section_lines: list[str], prepend: bool = False) -> None:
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
        if rest[i] == "-m":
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


def cmd_transition(
    base_dir: Path,
    task_id: str,
    new_status: str | None = None,
    dest_file: str | None = None,
    note: str | None = None,
    promote_top: bool = False,
    reopen: bool = False,
    require_reopenable: bool = False,
    commit: bool = False,
    sync: bool = True,
    context_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    target = task_id.strip().upper()
    if new_status is not None and new_status not in VALID_STATUSES:
        raise SystemExit(f"{prog}: invalid status {new_status!r}; expected one of {', '.join(VALID_STATUSES)}")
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
        sys.stderr.write(f"{prog}: task {target!r} not found in TODO*.md under {base_dir}\n")
        return 1

    tid = str(found["id"])
    cur_status = str(found["status"])
    is_archived = source_file == arch_fname or cur_status in ("DONE", "CANCELED")
    is_reopenable = is_archived or cur_status == "REVIEW"
    base_title, existing_note = _strip_heading_note(str(found["title"]))

    if require_reopenable and not is_reopenable:
        if new_status == "NEXT":
            hint = f"use '{prog} --status {tid} NEXT' or '{prog} --promote {tid}'"
        elif new_status is not None:
            hint = f"use '{prog} --status {tid} {new_status}'"
        else:
            hint = f"use '{prog} --status {tid} <STATUS>' or '{prog} --promote {tid}'"
        sys.stderr.write(
            f"{prog}: task {tid} is already active ([{cur_status}] in {source_file}); {hint}\n"
        )
        return 1

    if new_status is not None:
        final_status = new_status
    elif reopen and is_archived:
        final_status = "NEW"
    elif reopen and cur_status == "REVIEW":
        final_status = "WIP"
    else:
        final_status = cur_status

    effective_promote_top = promote_top or (reopen and final_status in ("WIP", "NEXT"))

    if is_archived:
        note_detail = f" (closing note: {existing_note})" if existing_note else ""
        if final_status in ("DONE", "CANCELED"):
            sys.stderr.write(
                f"{prog}: task {tid} is already archived as [{cur_status}]{note_detail}; "
                f"use '{prog} --reopen {tid}' or pass --reopen with --status/--promote to reopen it\n"
            )
            return 1
        if not reopen:
            sys.stderr.write(
                f"{prog}: task {tid} is archived as [{cur_status}]{note_detail}; "
                f"pass --reopen or run '{prog} --reopen {tid}' to move it back to {act_fname}\n"
            )
            return 1

    if dest_file is None:
        if final_status in ("DONE", "CANCELED"):
            dest_file = arch_fname
        else:
            dest_file = act_fname

    today_iso = date.today().isoformat()
    effective_note = note
    if is_reopenable and reopen:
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

    if require_reopenable or (is_reopenable and reopen):
        commit_msg = f"Reopen task {tid} as {final_status}: {base_title}"
    elif final_status == "DONE":
        commit_msg = f"Complete task {tid}: {base_title}"
    elif final_status == "CANCELED":
        commit_msg = f"Cancel task {tid}: {base_title}"
    elif effective_promote_top and final_status == "NEXT":
        commit_msg = f"Promote task {tid} to NEXT: {base_title}"
    else:
        commit_msg = f"Mark task {tid} as {final_status}: {base_title}"

    if dest_file == source_file and not effective_promote_top and final_status == cur_status:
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
        sys.stdout.write(f"{prog}: updated {target} -> [{final_status}] in {source_file}\n")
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
    _insert_task_section(
        act_p.parent / dest_file,
        sec_lines,
        prepend=(dest_file == arch_fname or (effective_promote_top and dest_file == act_fname)),
    )
    if dest_file == source_file:
        if effective_promote_top:
            sys.stdout.write(f"{prog}: promoted {target} ([{final_status}]) to top of {dest_file}\n")
        else:
            sys.stdout.write(f"{prog}: updated {target} -> [{final_status}] in {source_file}\n")
    else:
        sys.stdout.write(f"{prog}: moved {target} ([{final_status}]) from {source_file} -> {dest_file}\n")
    rc = _finalize_mutation(
        base_dir,
        commit_msg,
        commit=commit,
        promote_id=(target if effective_promote_top and dest_file == act_fname else None),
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


def cmd_transition_batch(
    targets: list[tuple[Path, str]],
    new_status: str | None = None,
    dest_file: str | None = None,
    note: str | None = None,
    promote_top: bool = False,
    reopen: bool = False,
    require_reopenable: bool = False,
    commit: bool = False,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    if new_status is not None and new_status not in VALID_STATUSES:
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
            require_reopenable=require_reopenable,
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
                h_note = str(t.get("note") or "")
                if not h_note:
                    _, stripped_note = _strip_heading_note(str(t["title"]))
                    h_note = stripped_note or ""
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
    explicit_status: str | None = None
    has_next = False
    note: str | None = None
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a == "--next":
            has_next = True
            i += 1
        elif a in ("--status", "-s"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            explicit_status = argv[i + 1].strip().upper()
            i += 2
        elif a.startswith("--status="):
            explicit_status = a.split("=", 1)[1].strip().upper()
            i += 1
        elif a == "-m":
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
        raise SystemExit(
            f"{prog}: usage: {prog} --reopen <ID>... [--next] [-s|--status STATUS] [-m NOTE]"
        )
    if explicit_status is not None and explicit_status not in ACTIVE_STATUS_ORDER:
        raise SystemExit(
            f"{prog}: --reopen --status must be an active status ({', '.join(ACTIVE_STATUS_ORDER)}), got {explicit_status!r}"
        )
    if has_next:
        if explicit_status is not None and explicit_status != "NEXT":
            raise SystemExit(
                f"{prog}: --reopen cannot combine --next with --status {explicit_status}"
            )
        explicit_status = "NEXT"
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    return cmd_transition_batch(
        targets,
        new_status=explicit_status,
        dest_file="TODO.md",
        note=note,
        promote_top=(explicit_status in ("WIP", "NEXT")),
        reopen=True,
        require_reopenable=True,
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )
