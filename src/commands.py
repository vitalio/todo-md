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
            f"{prog}: usage: {prog} --add [<PREFIX>] <TITLE> [-p PREFIX] [-q|--quiet] [--next] [--status STATUS] [-m NOTE] [-b|--body BODY] [--depends SPEC]"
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
    _insert_task_section(act_p, sec_lines, prepend=prepend)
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
