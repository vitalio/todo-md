from __future__ import annotations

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


_BODY_LEADING_DEP_RE = re.compile(
    r"^\s*(?:>\s*)?(?:[-*]\s*)?(?:\*\*Depends on:\*\*|\*\*Depends on\*\*:|Depends on:)\s*(.*?)\s*$",
    re.IGNORECASE,
)
_BODY_LEADING_NOTE_RE = re.compile(
    r"^\s*(?:>\s*)?(?:[-*]\s*)?(?:\*\*Note:\*\*|\*\*Note\*\*:|Note:)\s*(.*?)\s*$",
    re.IGNORECASE,
)


def _extract_body_metadata(
    lines: list[str],
    *,
    has_explicit_depends: bool = False,
) -> tuple[list[str], list[str] | None, str | None]:
    n = len(lines)
    idx = 0
    saw_depends = False
    raw_dep_specs: list[str] = []
    hoisted_note: str | None = None

    while idx < n:
        line = lines[idx]
        if not line.strip():
            idx += 1
            continue
        if line.lstrip().startswith(FENCE):
            break
        dm = _BODY_LEADING_DEP_RE.match(line)
        if dm:
            saw_depends = True
            raw_dep_specs.append(dm.group(1).strip())
            idx += 1
            continue
        nm = _BODY_LEADING_NOTE_RE.match(line)
        if nm:
            val = nm.group(1).strip()
            if val:
                hoisted_note = val
            idx += 1
            continue
        break

    body_out: list[str] = []
    in_fence = False
    for line in lines[idx:]:
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            body_out.append(line)
            continue
        if not in_fence:
            if EMPTY_DEPENDS_LINE_RE.match(line):
                saw_depends = True
                raw_dep_specs.append("")
                continue
            dm_body = DEPENDS_LINE_RE.match(line)
            if dm_body:
                saw_depends = True
                raw_dep_specs.append(dm_body.group(1).strip())
                continue
            nm_body = NOTE_META_LINE_RE.match(line)
            if nm_body:
                val = nm_body.group(1).strip()
                if val:
                    hoisted_note = val
                continue
        body_out.append(line)

    while body_out and not body_out[0].strip():
        body_out.pop(0)
    while body_out and not body_out[-1].strip():
        body_out.pop()

    if not saw_depends or has_explicit_depends:
        return body_out, None, hoisted_note

    unwrapped_specs: list[str] = []
    for spec in raw_dep_specs:
        unwrapped = _unwrap_single_code_span(spec)
        if not unwrapped:
            raise SystemExit(
                f"{prog_name()}: invalid Depends on: line in body: empty Depends on: clause"
            )
        unwrapped_specs.append(unwrapped)
    return body_out, _normalize_depends_clauses(unwrapped_specs), hoisted_note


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
    depends_raw: list[str] | None = None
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
        elif a == "--status":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            status = argv[i + 1].upper()
            if status in ("WIP", "NEXT"):
                prepend = True
            i += 2
        elif a == "-m":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            note = argv[i + 1]
            i += 2
        elif a in ("-b", "--body"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            body_parts.append(argv[i + 1])
            i += 2
        elif a == "--depends":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            if depends_raw is None:
                depends_raw = []
            depends_raw.append(argv[i + 1])
            i += 2
        elif a.startswith("-"):
            next_is_known_or_end = i + 1 >= len(argv) or argv[i + 1] in ADD_KNOWN_OPTIONS
            can_be_dash_title = next_is_known_or_end and (
                len(pos) == 0
                or (len(pos) == 1 and bool(re.fullmatch(r"[A-Za-z](?:\d+)?", pos[0].strip())))
                or (
                    len(pos) == 2
                    and not re.fullmatch(r"[A-Za-z](?:\d+)?", pos[0].strip())
                    and bool(re.fullmatch(r"[A-Za-z](?:\d+)?", pos[1].strip()))
                )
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

    orig_base_dir = base_dir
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
    tx = _MutationTransaction(orig_base_dir, explicit_dir=explicit_dir)
    pre_errs = tx.prepare_dir(base_dir)
    if pre_errs:
        for e in pre_errs:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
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
            f"{prog}: usage: {prog} --add [<PREFIX>] <TITLE> [-p PREFIX] [-q|--quiet] [--next] [--status STATUS] [-m NOTE] [-b|--body BODY] [--depends SPEC]"
        )

    base_title, title_inline_note = _strip_heading_note(title)
    if not base_title:
        raise SystemExit(f"{prog}: task title cannot be empty")

    body = _resolve_body_arg(body_parts or None)
    depends_clauses = _normalize_depends_clauses(depends_raw) if depends_raw is not None else None
    raw_body_lines = body.strip().splitlines() if body and body.strip() else []
    clean_body_lines, hoisted_depends, hoisted_note = _extract_body_metadata(
        raw_body_lines,
        has_explicit_depends=(depends_clauses is not None),
    )
    final_depends = depends_clauses if depends_clauses is not None else hoisted_depends
    if note is not None:
        final_note: str | None = note if note.strip() else None
    elif hoisted_note is not None:
        final_note = hoisted_note
    else:
        final_note = title_inline_note

    act_p, arch_p = task_file_pair_for_dir(base_dir)
    sec_lines = _build_card_lines(
        status,
        tid,
        base_title,
        depends_clauses=final_depends,
        note=final_note,
        body_lines=clean_body_lines,
    )
    if _reject_invalid_section_markdown(sec_lines, tid=tid, fname=act_p.name, start_lineno=1):
        return 1

    if not arch_p.exists():
        _write_task_file(arch_p, "")
    _insert_task_section(act_p, sec_lines, prepend=prepend)
    if quiet:
        tx.stdout_lines.append(f"{tid}\n")
    else:
        tx.stdout_lines.append(f"{prog}: added {tid} ([{status}]) to {act_p.name}\n")
    tx.commits.append((base_dir, f"Add task {tid}: {base_title}", quiet))
    return tx.finalize(commit=commit, promote_id=(tid if prepend else None))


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
        elif a == "--status":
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
        elif a == "-m":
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
        elif a == "--depends":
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
            f"{prog}: usage: {prog} --edit <ID>... [--next] [--status STATUS] [-t|--title TITLE] [-m NOTE] [-b|--body BODY] [--depends SPEC]"
        )
    body = _resolve_body_arg(body_parts or None)
    depends_clauses = _normalize_depends_clauses(depends_raw) if depends_raw is not None else None
    if new_status is None and new_title is None and note is None and body is None and depends_clauses is None:
        raise SystemExit(
            f"{prog}: --edit requires at least one of --next, --status STATUS, -t/--title TITLE, -m NOTE, -b/--body BODY, --depends, or stdin"
        )
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    return _run_target_batch_transaction(
        targets,
        lambda tx, tdir, resolved_id: _edit_single_task(
            tdir, resolved_id.upper(), new_title=new_title, note=note, clear_note=clear_note,
            body=body, depends_clauses=depends_clauses, new_status=new_status,
            promote_top=promote_top, commit=commit, explicit_dir=tx.effective_explicit_dir(tdir), tx=tx,
        ),
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )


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
    explicit_dir: str | None = None,
    tx: _MutationTransaction | None = None,
) -> int:
    own_tx = tx is None
    if tx is None:
        tx = _MutationTransaction(base_dir, explicit_dir=explicit_dir)
        pre_errs = tx.prepare_dir(base_dir)
        if pre_errs:
            for e in pre_errs:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1
    prog = prog_name()
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = act_p.name, arch_p.name
    for p in (act_p, arch_p):
        if not p.is_file():
            continue
        fname = p.name
        tasks = parse_tasks_in_text(read_if_exists(p), fname)
        target_idx: int | None = None
        for idx, cand in enumerate(tasks):
            if str(cand["id"]).upper() == target:
                target_idx = idx
                break
        if target_idx is None:
            continue
        t = tasks[target_idx]
        status = str(t["status"])
        tid = str(t["id"])
        old_base_title = str(t["title"])
        old_deps, old_note, extra_meta, old_prose = _extract_existing_card_components(t)
        if new_status is not None and (fname == arch_fname or status in ("DONE", "CANCELED")):
            note_detail = f" (closing note: {old_note})" if old_note else ""
            sys.stderr.write(
                f"{prog}: task {tid} is archived as [{status}]{note_detail}; "
                f"use '{prog} --reopen {tid}' or pass --reopen with --status/--promote to reopen it\n"
            )
            return 1

        final_status = new_status if new_status is not None else status
        new_title_note: str | None = None
        if new_title is not None:
            final_title, new_title_note = _strip_heading_note(new_title.strip())
            if not final_title:
                raise SystemExit(f"{prog}: task title cannot be empty")
        else:
            final_title = old_base_title

        hoisted_depends: list[str] | None = None
        hoisted_note: str | None = None
        if body is not None:
            raw_new_body = body.strip().splitlines() if body.strip() else []
            final_body_lines, hoisted_depends, hoisted_note = _extract_body_metadata(
                raw_new_body,
                has_explicit_depends=(depends_clauses is not None),
            )
        else:
            if (fname == arch_fname or status in ("DONE", "CANCELED")) and not old_prose:
                recovered_body = recover_archived_task_body_from_git(base_dir, tid)
                if recovered_body:
                    old_prose = recovered_body.splitlines()
            final_body_lines = old_prose

        if depends_clauses is not None:
            final_depends: list[str] | None = depends_clauses
        elif hoisted_depends is not None:
            final_depends = hoisted_depends
        else:
            final_depends = old_deps

        if clear_note:
            final_note: str | None = None
        elif note is not None:
            final_note = note
        elif new_title_note is not None:
            final_note = new_title_note
        elif hoisted_note is not None:
            final_note = hoisted_note
        else:
            final_note = old_note

        new_sec = _build_card_lines(
            final_status, tid, final_title,
            depends_clauses=final_depends, note=final_note,
            extra_meta_lines=extra_meta, body_lines=final_body_lines,
        )
        if _reject_invalid_section_markdown(new_sec, tid=tid, fname=fname, start_lineno=int(t["line"])):
            return 1

        new_sec_str = "\n".join(new_sec)
        if fname == arch_fname or _is_archive_filename(fname):
            new_parsed = parse_tasks_in_text(new_sec_str, fname)
            updated_tasks = [(new_parsed[0] if new_parsed else item) if idx == target_idx else item for idx, item in enumerate(tasks)]
            _write_task_file(p, _serialize_archive_tasks(updated_tasks, base_dir=base_dir))
        else:
            updated_secs = [new_sec_str if idx == target_idx else str(item["section"]) for idx, item in enumerate(tasks)]
            _write_task_file(p, _join_card_sections(updated_secs))
        prom_id = tid if promote_top and fname == act_fname else None
        _sort_todo_file(
            act_p,
            promote_id=prom_id,
            base_dir=base_dir,
            explicit_dir=tx.effective_explicit_dir(base_dir),
        )
        tx.stdout_lines.append(f"{prog}: updated task {tid} in {fname}\n")
        tx.commits.append((base_dir, f"Update task {tid}: {final_title}", False))
        return tx.finalize(commit=commit, promote_id=prom_id) if own_tx else 0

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
        elif a in ("-b", "--body"):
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
        raise SystemExit(f"{prog}: usage: {prog} --append <ID>... [-b|--body TEXT]")
    body = _resolve_body_arg(body_parts or None)
    if not body or not body.strip():
        raise SystemExit(f"{prog}: --append requires non-empty text via -b/--body TEXT or stdin")
    targets = _dedup_targets(
        [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
    )
    return _run_target_batch_transaction(
        targets,
        lambda tx, tdir, resolved_id: _append_single_task(
            tdir, resolved_id.strip().upper(), body.strip(), commit=commit,
            explicit_dir=tx.effective_explicit_dir(tdir), tx=tx,
        ),
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )


def _append_single_task(
    base_dir: Path,
    target: str,
    body_text: str,
    commit: bool,
    explicit_dir: str | None = None,
    tx: _MutationTransaction | None = None,
) -> int:
    own_tx = tx is None
    if tx is None:
        tx = _MutationTransaction(base_dir, explicit_dir=explicit_dir)
        pre_errs = tx.prepare_dir(base_dir)
        if pre_errs:
            for e in pre_errs:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1
    prog = prog_name()
    for p in task_file_pair_for_dir(base_dir):
        if not p.is_file():
            continue
        fname = p.name
        tasks = parse_tasks_in_text(read_if_exists(p), fname)
        target_idx: int | None = None
        for idx, cand in enumerate(tasks):
            if str(cand["id"]).upper() == target:
                target_idx = idx
                break
        if target_idx is None:
            continue
        t = tasks[target_idx]
        tid = str(t["id"])
        status = str(t["status"])
        base_title = str(t["title"])
        old_deps, old_note, extra_meta, old_prose = _extract_existing_card_components(t)
        if (_is_archive_filename(fname) or status in ("DONE", "CANCELED")) and not old_prose:
            recovered_body = recover_archived_task_body_from_git(base_dir, tid)
            if recovered_body:
                old_prose = recovered_body.splitlines()
        appended_lines = body_text.splitlines()
        combined_prose = [*old_prose, "", *appended_lines] if old_prose else appended_lines
        new_sec = _build_card_lines(
            status, tid, base_title,
            depends_clauses=old_deps, note=old_note,
            extra_meta_lines=extra_meta, body_lines=combined_prose,
        )
        if _reject_invalid_section_markdown(new_sec, tid=tid, fname=fname, start_lineno=int(t["line"])):
            return 1
        new_sec_str = "\n".join(new_sec)
        if is_archive_task_file(base_dir, fname) or _is_archive_filename(fname):
            new_parsed = parse_tasks_in_text(new_sec_str, fname)
            updated_tasks = [(new_parsed[0] if new_parsed else item) if idx == target_idx else item for idx, item in enumerate(tasks)]
            _write_task_file(p, _serialize_archive_tasks(updated_tasks, base_dir=base_dir))
        else:
            updated_secs = [new_sec_str if idx == target_idx else str(item["section"]) for idx, item in enumerate(tasks)]
            _write_task_file(p, _join_card_sections(updated_secs))
        _sort_todo_file(
            active_task_path(base_dir),
            promote_id=None,
            base_dir=base_dir,
            explicit_dir=tx.effective_explicit_dir(base_dir),
        )
        tx.stdout_lines.append(f"{prog}: appended to {target} in {fname}\n")
        tx.commits.append((base_dir, f"Append to task {target}: {base_title}", False))
        return tx.finalize(commit=commit) if own_tx else 0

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
        cm = None if m else COMPACT_ARCHIVE_LINE_RE.match(line)
        compact_prefix: str | None = None
        if m:
            raw_rhs = m.group(1)
        elif cm:
            compact_head, _, _, has_dep, dep_raw = _split_compact_tail_parts(cm.group(4))
            if not has_dep:
                continue
            compact_prefix = f"{line[:cm.start(4)]}{compact_head}"
            raw_rhs = _unwrap_single_code_span(dep_raw)
        else:
            continue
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
            if compact_prefix is not None:
                joined_compact = ", ".join(f"`{c}`" for c in branch_strs)
                dep_line = f"{compact_prefix} · depends: {joined_compact}"
            else:
                dep_line = _format_depends_meta_line(branch_strs)
            if dep_line is not None and lines[idx] != dep_line:
                lines[idx] = dep_line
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

    act_p, arch_p = task_file_pair_for_dir(tdir)
    for p in (act_p, arch_p):
        if not p.is_file():
            continue
        raw = read_if_exists(p)
        if not raw.strip():
            continue
        tasks = parse_tasks_in_text(raw, p.name)
        if not tasks:
            continue
        file_changed = False
        mut_tasks: list[dict[str, object]] = []
        for t in tasks:
            old_tid = str(t["id"]).upper()
            new_tid = rename_map.get(old_tid, str(t["id"]))
            id_changed = new_tid.upper() != old_tid
            rewritten_sec, dep_changed = _rewrite_depends_text(
                str(t["section"]), local_map=rename_map, qualified_checker=_qual_self,
            )
            if id_changed or dep_changed:
                file_changed = True
                if id_changed and _is_compact_section(rewritten_sec):
                    cm_line = COMPACT_ARCHIVE_LINE_RE.match(rewritten_sec)
                    if cm_line:
                        rewritten_sec = f"{rewritten_sec[:cm_line.start(3)]}{new_tid}{rewritten_sec[cm_line.end(3):]}"
                mut_task = dict(t)
                mut_task["_git_id"] = old_tid
                mut_task["id"] = new_tid
                mut_task["section"] = rewritten_sec
                mut_tasks.append(mut_task)
            else:
                mut_tasks.append(t)
        if file_changed:
            if p == arch_p:
                _write_task_file(p, _serialize_archive_tasks(mut_tasks, base_dir=tdir))
            else:
                _write_task_file(p, _join_card_sections(["\n".join(_canonicalize_task_dict(mt)) for mt in mut_tasks]))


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

    tx = _MutationTransaction(base_dir, explicit_dir=explicit_dir)
    for tdir, _ in by_dir:
        _sync_upstream(tdir)
        pre_errs = tx.prepare_dir(tdir)
        if pre_errs:
            for e in pre_errs:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1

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
        eff_exp = tx.effective_explicit_dir(tdir)
        ws_root = resolve_workspace_root(tdir, explicit_dir=eff_exp)
        _rewrite_project_tasks_and_deps(tdir, rename_map, ws_root)
        for old_id, new_id in final_pairs:
            tx.stdout_lines.append(f"{prog}: renamed {old_id} -> {new_id}\n")
        summary = ", ".join(f"{o} -> {n}" for o, n in final_pairs)
        tx.commits.append((tdir, f"Rename task(s): {summary}", False))
    return tx.finalize(commit=commit)


def cmd_format(
    base_dir: Path,
    argv: list[str] | None = None,
    commit: bool = False,
    explicit_dir: str | None = None,
) -> int:
    prog = prog_name()
    for a in argv or []:
        if a in ("--commit", "-c"):
            commit = True
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: unknown option for --format: {a}")
        else:
            raise SystemExit(f"{prog}: usage: {prog} --format")
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    if not act_p.is_file():
        sys.stderr.write(
            f"{prog}: no {act_p.name} found in {base_dir} (run '{prog} --init' to create one)\n"
        )
        return 1
    _sync_upstream(base_dir)
    target_paths = [act_p, *([arch_p] if arch_p.is_file() else [])]
    orig_bytes = {p: p.read_bytes() for p in target_paths}
    orig_texts = {p: read_if_exists(p) for p in target_paths}

    unparsed_errs = scan_unparsed_task_file_errors(base_dir)
    if unparsed_errs:
        errors, _ = validate_all(base_dir, explicit_dir=explicit_dir)
        for e in (errors or unparsed_errs):
            sys.stderr.write(f"ERROR: {e}\n")
        return 1

    new_texts: dict[Path, str] = {}
    for p in target_paths:
        raw = orig_texts[p]
        if not raw.strip():
            new_texts[p] = ""
            continue
        tasks = parse_tasks_in_text(raw, p.name)
        if p == act_p:
            tasks = _order_active_tasks(
                tasks,
                base_dir=base_dir,
                promote_id=None,
                ready_statuses=frozenset({"WIP", "REVIEW", "NEXT"}),
                explicit_dir=explicit_dir,
            )
            new_texts[p] = _join_card_sections(["\n".join(_canonicalize_task_dict(t)) for t in tasks])
        else:
            new_texts[p] = _serialize_archive_tasks(tasks, base_dir=base_dir)

    changed_paths = [p for p in target_paths if new_texts[p] != orig_texts[p]]
    for p in changed_paths:
        _write_task_file(p, new_texts[p])

    errors, count = validate_all(base_dir, explicit_dir=explicit_dir)
    if errors:
        for p in changed_paths:
            _write_task_file_bytes(p, orig_bytes[p])
        for e in errors:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1

    if changed_paths:
        names = ", ".join(p.name for p in changed_paths)
        sys.stdout.write(f"{prog}: formatted {names} ({count} task(s) verified)\n")
        if _commit_enabled(commit):
            _git_commit_todo(base_dir, f"Format {names} to canonical v2")
    else:
        names = ", ".join(p.name for p in target_paths)
        sys.stdout.write(f"{prog}: {names} already formatted ({count} task(s) verified)\n")
    return 0
