from __future__ import annotations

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
    return REPO_MARKER in head


def fetch_remote_script(url: str | None = None) -> str:
    import urllib.request

    target_url = url or os.environ.get("TODO_MD_UPDATE_URL") or DEFAULT_UPDATE_URL
    req = urllib.request.Request(target_url, headers={"User-Agent": f"todo-md/{VERSION}"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read().decode("utf-8")
    if REPO_MARKER not in data:
        raise ValueError(f"remote file at {target_url} is not a valid vitalio/todo-md script")
    try:
        ast.parse(data, filename=target_url)
    except SyntaxError as exc:
        raise ValueError(f"remote file at {target_url} has invalid Python syntax: {exc}") from exc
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
        dest = self_file
    try:
        remote_src = fetch_remote_script(url)
    except Exception as exc:
        sys.stderr.write(f"{prog}: update failed: {exc}\n")
        return 1
    remote_ver = parse_version_from_source(remote_src) or "unknown"
    if not force and dest == self_file and version_tuple(remote_ver) <= version_tuple(VERSION):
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
    for n in (cmd_name, self_path.name if not is_repo_checkout else "", "todo"):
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


MUTATING_COMMAND_FLAGS = frozenset({
    "--add",
    "--edit",
    "--append",
    "--rename",
    "--promote",
    "--done",
    "--cancel",
    "--reopen",
    "--init",
    "--format",
    "--check",
    "--update",
    "--uninstall",
})

ALWAYS_VALUE_OPTIONS = frozenset({
    "-C",
    "-p",
    "--project",
    "-f",
    "--file",
    "-m",
    "-b",
    "--body",
    "--depends",
    "-s",
    "--search",
    "--prefix",
    "--limit",
})

STATUS_MODIFIER_FLAGS = frozenset({
    "-m",
    "--reopen",
    "-c",
    "--commit",
})

ADD_KNOWN_OPTIONS = frozenset({
    "-c",
    "--commit",
    "-q",
    "--quiet",
    "--next",
    "-p",
    "--prefix",
    "--status",
    "-m",
    "-b",
    "--body",
    "--depends",
})


def _classify_cli_tokens(args: list[str]) -> list[tuple[str, bool]]:
    # 1. Detect --edit first across tokens not consumed by unconditional value options
    #    so `-t <TITLE>` before `--edit` (e.g. `todo -t "--add" --edit F1`) is recognized.
    has_edit = False
    i = 0
    while i < len(args):
        a = args[i]
        if a in ALWAYS_VALUE_OPTIONS:
            i += 2
            continue
        if a == "--status" and (i + 1 < len(args) and args[i + 1] not in STATUS_MODIFIER_FLAGS):
            i += 2
            continue
        if a == "--edit":
            has_edit = True
            break
        i += 1

    # 2. Detect --add when --edit is not the command (skipping `-t <val>` if has_edit).
    has_add = False
    if not has_edit:
        i = 0
        while i < len(args):
            a = args[i]
            if a in ALWAYS_VALUE_OPTIONS:
                i += 2
                continue
            if a == "--status" and (i + 1 < len(args) and args[i + 1] not in STATUS_MODIFIER_FLAGS):
                i += 2
                continue
            if a == "--add":
                has_add = True
                break
            i += 1

    tokens: list[tuple[str, bool]] = []
    seen_add_flag = False
    add_seen_prefix = False
    add_has_title = False
    i = 0
    while i < len(args):
        a = args[i]
        if has_add and not seen_add_flag and a == "--add":
            seen_add_flag = True
            tokens.append((a, False))
            i += 1
            continue

        takes_val = (
            a in ALWAYS_VALUE_OPTIONS
            or (a in ("-t", "--title") and has_edit)
            or (a == "-n" and not (has_add or has_edit))
            or (
                a == "--status"
                and (
                    has_add
                    or has_edit
                    or (i + 1 < len(args) and args[i + 1] not in STATUS_MODIFIER_FLAGS)
                )
            )
        )
        if takes_val:
            tokens.append((a, False))
            if i + 1 < len(args):
                tokens.append((args[i + 1], True))
                i += 2
            else:
                i += 1
            continue

        if has_add and seen_add_flag and not add_has_title and a not in ADD_KNOWN_OPTIONS:
            if not a.startswith("-"):
                if not add_seen_prefix and re.fullmatch(r"[A-Za-z](?:\d+)?", a.strip()):
                    # Could be <PREFIX> if another positional/title token follows, or 1-char <TITLE>
                    rem_after = args[i + 1:]
                    if rem_after:
                        add_seen_prefix = True
                        tokens.append((a, False))
                        i += 1
                        continue
                add_has_title = True
                tokens.append((a, True))
                i += 1
                continue
            # Token starts with '-': if preceded by <PREFIX> (e.g. `todo --add F "-B"`),
            # or if it is the sole remaining argument (e.g. `todo --add "-B"`), treat as <TITLE>.
            next_is_known_opt = (i + 1 >= len(args)) or (args[i + 1] in ADD_KNOWN_OPTIONS)
            if next_is_known_opt and (add_seen_prefix or a not in ("-h", "--help", "-V", "--version")):
                add_has_title = True
                tokens.append((a, True))
                i += 1
                continue

        tokens.append((a, False))
        i += 1
    return tokens


def _is_mutating_status_invocation(
    args: list[str],
    classified: list[tuple[str, bool]] | None = None,
    bundle_enabled: bool = False,
) -> bool:
    tokens = classified if classified is not None else _classify_cli_tokens(args)
    if bundle_enabled:
        return False
    if not any(not is_val and a == "--status" for a, is_val in tokens):
        return False
    view_query_flags = {
        "-l", "--list", "-t", "--tree", "--overview", "--show",
        "--next-id", "--next", "--last-id", "--last",
        "-r", "--ready", "-F", "--focused", "--focus",
        "-s", "--search", "--archive", "--all", "-B", "--bundle",
        "--prefix", "-n", "--limit", "--numbered", "--include-hold",
    }
    view_prefixes = (
        "--search=",
        "--status=",
        "--prefix=",
        "--limit=",
        "--numbered=",
    )
    for a, is_val in tokens:
        if not is_val and (a in view_query_flags or a.startswith(view_prefixes)):
            return False

    pos_tokens: list[str] = []
    i = 0
    while i < len(tokens):
        a, is_val = tokens[i]
        if not is_val and a == "--status":
            i += 1
        elif not is_val and a == "-m":
            i += 2
        elif not is_val and a == "--reopen":
            i += 1
        elif not is_val and a.startswith("-"):
            return False
        else:
            pos_tokens.append(a)
            i += 1
    if not pos_tokens:
        return True
    if len(pos_tokens) == 1:
        parts = [p.strip() for p in pos_tokens[0].split(",") if p.strip()]
        if parts and all(_is_status_keyword(p) for p in parts):
            return False
        if _split_task_ref_arg(pos_tokens[0]) is not None:
            return True
        return False
    return True


def _extract_session_role(
    args: list[str],
    classified: list[tuple[str, bool]] | None = None,
) -> tuple[str | None, list[str]]:
    tokens = classified if classified is not None else _classify_cli_tokens(args)
    if any(not is_val and a in MUTATING_COMMAND_FLAGS for a, is_val in tokens):
        return None, [a for a, _ in tokens]
    if _is_mutating_status_invocation(args, classified=tokens):
        return None, [a for a, _ in tokens]
    if not any(not is_val and a.startswith("role=") for a, is_val in tokens):
        return None, [a for a, _ in tokens]
    role: str | None = None
    rest: list[str] = []
    for a, is_val in tokens:
        if not is_val and a.startswith("role="):
            role = _normalize_role_override(a.split("=", 1)[1])
        else:
            rest.append(a)
    return role, rest


def _strip_first_flag(tokens: list[tuple[str, bool]], flag: str) -> list[str]:
    out: list[str] = []
    dropped = False
    for a, is_val in tokens:
        if not dropped and not is_val and a == flag:
            dropped = True
            continue
        out.append(a)
    return out


def _strip_all_flags(tokens: list[tuple[str, bool]], flags: set[str] | frozenset[str]) -> list[str]:
    return [a for a, is_val in tokens if is_val or a not in flags]


def _dispatch(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    orig_args = list(raw_args)
    prog = prog_name()

    initial_tokens = _classify_cli_tokens(raw_args)
    top_flags = [a for a, is_val in initial_tokens if not is_val]

    if "-h" in top_flags or "--help" in top_flags:
        sys.stdout.write(usage_text())
        return 0
    if "-V" in top_flags or "--version" in top_flags:
        sys.stdout.write(f"{prog} {VERSION}\n")
        return 0

    if "--update" in top_flags:
        rest = _strip_all_flags(initial_tokens, {"--update"})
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

    if "--uninstall" in top_flags:
        rest = _strip_all_flags(initial_tokens, {"--uninstall"})
        if rest:
            raise SystemExit(f"{prog}: unknown option for --uninstall: {rest[0]}")
        return cmd_uninstall()

    full = False
    commit = False
    bundle_flags: set[str] = set()
    dir_selector: str | None = None
    project_selector: str | None = None
    file_selector: str | None = None

    i = 0
    while i < len(initial_tokens):
        a, is_val = initial_tokens[i]
        if is_val:
            break
        if a == "-C":
            if i + 1 >= len(initial_tokens) or not initial_tokens[i + 1][0].strip():
                raise SystemExit(f"{prog}: -C requires a directory argument")
            dir_selector = initial_tokens[i + 1][0]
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
            if i + 1 >= len(initial_tokens) or not initial_tokens[i + 1][0].strip():
                raise SystemExit(f"{prog}: {a} requires a project argument")
            project_selector = initial_tokens[i + 1][0]
            dir_selector = None
            i += 2
        elif a.startswith("--project="):
            val = a.split("=", 1)[1]
            if not val.strip():
                raise SystemExit(f"{prog}: --project requires a non-empty project argument")
            project_selector = val
            dir_selector = None
            i += 1
        elif a in ("-f", "--file"):
            if i + 1 >= len(initial_tokens) or not initial_tokens[i + 1][0].strip():
                raise SystemExit(f"{prog}: {a} requires a file path argument")
            file_selector = initial_tokens[i + 1][0]
            i += 2
        elif a.startswith("--file="):
            val = a.split("=", 1)[1]
            if not val.strip():
                raise SystemExit(f"{prog}: --file requires a non-empty file path argument")
            file_selector = val
            i += 1
        elif a == "--full":
            full = True
            i += 1
        elif a in ("--commit", "-c"):
            commit = True
            i += 1
        elif a in BUNDLE_FLAGS:
            bundle_flags.add(a)
            i += 1
        else:
            break

    rem_tokens: list[tuple[str, bool]] = []
    j = i
    while j < len(initial_tokens):
        a, is_val = initial_tokens[j]
        if not is_val and a == "--full":
            full = True
            j += 1
        elif not is_val and a in ("--commit", "-c"):
            commit = True
            j += 1
        elif not is_val and a in BUNDLE_FLAGS:
            bundle_flags.add(a)
            j += 1
        elif not is_val and a in ("-f", "--file"):
            if j + 1 >= len(initial_tokens) or not initial_tokens[j + 1][0].strip():
                raise SystemExit(f"{prog}: {a} requires a file path argument")
            file_selector = initial_tokens[j + 1][0]
            j += 2
        elif not is_val and a.startswith("--file="):
            val = a.split("=", 1)[1]
            if not val.strip():
                raise SystemExit(f"{prog}: --file requires a non-empty file path argument")
            file_selector = val
            j += 1
        else:
            rem_tokens.append((a, is_val))
            j += 1

    bundle = BundleOptions(
        argv=orig_args,
        bundle_flag=bool({"-B", "--bundle"} & bundle_flags),
        plain_flag="--plain" in bundle_flags,
    )

    allow_create_dir = "--init" in top_flags or "--add" in top_flags
    if dir_selector is not None:
        explicit_dir: str | None = str(resolve_target_dir(dir_selector, allow_missing=allow_create_dir))
    elif project_selector is not None:
        explicit_dir = resolve_project_selector(project_selector)
    else:
        explicit_dir = None

    context_dir = resolve_target_dir(explicit_dir, allow_missing=allow_create_dir)
    if file_selector is not None:
        file_pair = resolve_task_file_pair(context_dir, file_selector)
        base_dir = file_pair[0].parent.resolve()
    else:
        file_pair = None
        base_dir = context_dir

    with task_file_override(file_pair, context_dir=context_dir):
        bundle.role, args = _extract_session_role([a for a, _ in rem_tokens], classified=rem_tokens)
        tokens = _classify_cli_tokens(args)
        flag_tokens = [a for a, is_val in tokens if not is_val]

        if "--init" in flag_tokens:
            rest = _strip_first_flag(tokens, "--init")
            return cmd_init(base_dir, argv=rest, commit=commit, explicit_dir=explicit_dir)

        if "--add" in flag_tokens:
            rest = _strip_first_flag(tokens, "--add")
            return cmd_add(base_dir, rest, commit=commit, explicit_dir=explicit_dir)

        if "--edit" in flag_tokens:
            rest = _strip_first_flag(tokens, "--edit")
            return cmd_edit(base_dir, rest, commit=commit, explicit_dir=explicit_dir)

        if "--append" in flag_tokens:
            rest = _strip_first_flag(tokens, "--append")
            return cmd_append(base_dir, rest, commit=commit, explicit_dir=explicit_dir)

        if "--rename" in flag_tokens:
            rest = _strip_first_flag(tokens, "--rename")
            return cmd_rename(base_dir, rest, commit=commit, explicit_dir=explicit_dir)

        if (
            "--reopen" in flag_tokens
            and "--promote" not in flag_tokens
            and ("--status" not in flag_tokens or flag_tokens.index("--reopen") < flag_tokens.index("--status"))
        ):
            rest = _strip_first_flag(tokens, "--reopen")
            return cmd_reopen(base_dir, rest, commit=commit, explicit_dir=explicit_dir)

        if "--promote" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--promote"})
            pos, note = _parse_note_arg(rest)
            reopen = "--reopen" in pos
            pos = [p for p in pos if p != "--reopen"]
            bad_flags = [p for p in pos if p.startswith("-")]
            if bad_flags:
                raise SystemExit(f"{prog}: unknown option for --promote: {bad_flags[0]}")
            raw_ids = _expand_task_id_args(pos)
            if not raw_ids:
                raise SystemExit(f"{prog}: usage: {prog} --promote <ID>... [-m NOTE] [--reopen]")
            targets = _dedup_targets(
                [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
            )
            return cmd_transition_batch(
                targets,
                new_status="NEXT",
                dest_file="TODO.md",
                note=note,
                promote_top=True,
                reopen=reopen,
                commit=commit,
                base_dir=base_dir,
                explicit_dir=explicit_dir,
            )

        if "--done" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--done"})
            pos, note = _parse_note_arg(rest)
            force_archive = "--archive" in pos
            pos = [p for p in pos if p != "--archive"]
            bad_flags = [p for p in pos if p.startswith("-")]
            if bad_flags:
                raise SystemExit(f"{prog}: unknown option for --done: {bad_flags[0]}")
            raw_tokens = _expand_task_id_args(pos)
            if not raw_tokens:
                raise SystemExit(f"{prog}: usage: {prog} --done <ID|REVIEW>... [-m NOTE] [--archive]")

            proj_dirs_for_review: list[Path] = []
            seen_proj_dirs: set[Path] = set()
            explicit_refs: list[str] = []
            wants_review_batch = False
            for tok in raw_tokens:
                if tok.upper() == "REVIEW":
                    wants_review_batch = True
                elif tok.upper().endswith(":REVIEW"):
                    wants_review_batch = True
                    p_name = tok.rsplit(":", 1)[0]
                    p_dir = resolve_project_dir(base_dir, p_name, explicit_dir=explicit_dir)
                    if p_dir.resolve() not in seen_proj_dirs:
                        seen_proj_dirs.add(p_dir.resolve())
                        proj_dirs_for_review.append(p_dir)
                else:
                    p_cand = _resolve_positional_project(prog, base_dir, tok, explicit_dir=explicit_dir)
                    if p_cand is not None:
                        if p_cand.resolve() not in seen_proj_dirs:
                            seen_proj_dirs.add(p_cand.resolve())
                            proj_dirs_for_review.append(p_cand)
                    else:
                        explicit_refs.append(tok)

            is_orch_rev = is_orchestrator_project(base_dir, explicit_dir=explicit_dir)
            if proj_dirs_for_review:
                scan_dirs = proj_dirs_for_review
            elif is_orch_rev:
                ws_root_rev = resolve_workspace_root(base_dir, explicit_dir=explicit_dir).resolve()
                scan_dirs = [p_dir for _, p_dir in resolve_workspace_chain_projects(base_dir, ws_root_rev)] or [base_dir]
            else:
                scan_dirs = [base_dir]

            if wants_review_batch:
                base_proj_dir = _project_dir_path(base_dir)
                base_act_res = active_task_path(base_dir).resolve()
                label_rev_dirs = (
                    is_orch_rev
                    or len(scan_dirs) > 1
                    or any(
                        _project_dir_path(d) != base_proj_dir
                        or active_task_path(d).resolve() != base_act_res
                        for d in scan_dirs
                    )
                )
                ws_rev_err = (
                    resolve_workspace_root(base_dir, explicit_dir=explicit_dir).resolve()
                    if label_rev_dirs
                    else None
                )
                rev_errs: list[str] = []
                for s_dir in scan_dirs:
                    unparsed_rev = scan_unparsed_task_file_errors(s_dir)
                    if unparsed_rev:
                        if label_rev_dirs and ws_rev_err is not None:
                            plabel = project_display_name(s_dir, ws_rev_err, base_dir)
                            rev_errs.extend(f"[{plabel}] {e}" for e in unparsed_rev)
                        else:
                            rev_errs.extend(unparsed_rev)
                if rev_errs:
                    for e in rev_errs:
                        sys.stderr.write(f"ERROR: {e}\n")
                    return 1
            targets: list[tuple[Path, str]] = []
            if wants_review_batch and not explicit_refs:
                for s_dir in scan_dirs:
                    todo_p = active_task_path(s_dir)
                    if todo_p.is_file():
                        for t in parse_tasks_in_text(read_if_exists(todo_p), todo_p.name):
                            if str(t["status"]).upper() == "REVIEW":
                                targets.append((s_dir, str(t["id"]).upper()))
                if not targets:
                    target_d = scan_dirs[0] if len(scan_dirs) == 1 else base_dir
                    sys.stderr.write(f"{prog}: no REVIEW tasks found in {active_task_filename(target_d)} under {target_d}\n")
                    return 1
                return cmd_done_batch(
                    targets,
                    note=note,
                    force_archive=True,
                    commit=commit,
                    base_dir=base_dir,
                    explicit_dir=explicit_dir,
                )

            target_base = proj_dirs_for_review[0] if len(proj_dirs_for_review) == 1 else base_dir
            for ref in explicit_refs:
                targets.append(resolve_project_task_ref(target_base, ref, explicit_dir=explicit_dir))
            if wants_review_batch:
                for s_dir in scan_dirs:
                    todo_p = active_task_path(s_dir)
                    if todo_p.is_file():
                        for t in parse_tasks_in_text(read_if_exists(todo_p), todo_p.name):
                            if str(t["status"]).upper() == "REVIEW":
                                targets.append((s_dir, str(t["id"]).upper()))
            return cmd_done_batch(
                targets,
                note=note,
                force_archive=force_archive,
                commit=commit,
                base_dir=base_dir,
                explicit_dir=explicit_dir,
            )

        if "--cancel" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--cancel"})
            pos, note = _parse_note_arg(rest)
            bad_flags = [p for p in pos if p.startswith("-")]
            if bad_flags:
                raise SystemExit(f"{prog}: unknown option for --cancel: {bad_flags[0]}")
            raw_ids = _expand_task_id_args(pos)
            if not raw_ids:
                raise SystemExit(f"{prog}: usage: {prog} --cancel <ID>... [-m REASON]")
            targets = _dedup_targets(
                [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
            )
            return cmd_transition_batch(
                targets,
                new_status="CANCELED",
                dest_file="TODO_ARCHIVE.md",
                note=note,
                commit=commit,
                base_dir=base_dir,
                explicit_dir=explicit_dir,
            )

        if "--projects" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--projects"})
            if rest:
                raise SystemExit(f"{prog}: usage: {prog} --projects")
            return cmd_projects(base_dir, explicit_dir=explicit_dir)

        if "--ids" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--ids"})
            if rest:
                raise SystemExit(f"{prog}: usage: {prog} --ids")
            return cmd_ids(base_dir)

        if "--format" in flag_tokens:
            rest = _strip_first_flag(tokens, "--format")
            return cmd_format(base_dir, argv=rest, commit=commit, explicit_dir=explicit_dir)

        if "--check" in flag_tokens:
            rest = _strip_all_flags(tokens, {"--check"})
            if rest:
                raise SystemExit(f"{prog}: usage: {prog} --check")
            if is_orchestrator_project(base_dir, explicit_dir=explicit_dir):
                return cmd_workspace_check(base_dir, explicit_dir=explicit_dir)
            return cmd_check(base_dir, explicit_dir=explicit_dir)

        if _is_mutating_status_invocation(args, classified=tokens, bundle_enabled=bundle.enabled):
            rest = _strip_all_flags(tokens, {"--status"})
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
            targets = _dedup_targets(
                [resolve_project_task_ref(base_dir, ref, explicit_dir=explicit_dir) for ref in raw_ids]
            )
            st_up = pos[-1].upper()
            return cmd_transition_batch(
                targets,
                new_status=st_up,
                dest_file=None,
                note=note,
                promote_top=(st_up in ("WIP", "NEXT")),
                reopen=reopen,
                commit=commit,
                base_dir=base_dir,
                explicit_dir=explicit_dir,
            )

        return _quest_log(prog, base_dir, explicit_dir, full, args, bundle=bundle)


def main(argv: list[str] | None = None) -> int:
    try:
        rc = _dispatch(argv)
        sys.stdout.flush()
        return rc
    except BrokenPipeError:
        if argv is None:
            try:
                devnull = os.open(os.devnull, os.O_WRONLY)
                os.dup2(devnull, sys.stdout.fileno())
                os.close(devnull)
            except Exception:
                pass
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
