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


def _clear_active_discovery_task_caches() -> None:
    if _ACTIVE_DISCOVERY is not None:
        _ACTIVE_DISCOVERY.file_tasks.clear()
        _ACTIVE_DISCOVERY.task_maps.clear()
        _ACTIVE_DISCOVERY.chain_dags.clear()
        _ACTIVE_DISCOVERY.read_view_errors.clear()


def _write_task_file_bytes(path: Path, content: bytes) -> None:
    if not path.parent.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
    with os.fdopen(fd, "wb", closefd=True) as f:
        f.write(content)
    _clear_active_discovery_task_caches()


def _write_task_file(path: Path, content: str) -> None:
    _write_task_file_bytes(path, content.encode("utf-8"))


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


def recover_archived_task_body_from_git(base_dir: Path, task_id: str) -> str:
    b_dir = Path(base_dir)
    tid_up = task_id.strip().upper()
    if not tid_up or not re.fullmatch(r"[A-Z]\d+", tid_up):
        return ""
    act_p, arch_p = task_file_pair_for_dir(b_dir)
    target_dir = _project_dir_path(act_p.parent)
    if not target_dir.is_dir() or not _has_git_dir_in_ancestors(target_dir):
        return ""
    cache = _ACTIVE_DISCOVERY
    body_key = (target_dir, act_p.name, arch_p.name, tid_up)
    if cache is not None and body_key in cache.git_recovered_bodies:
        return cache.git_recovered_bodies[body_key]

    filenames = list(dict.fromkeys((arch_p.name, act_p.name)))

    def _blob_tasks(rev: str, fname: str) -> dict[str, dict[str, object]]:
        blob_key = (target_dir, rev, fname)
        if cache is not None and blob_key in cache.git_blob_tasks:
            return cache.git_blob_tasks[blob_key]
        try:
            r_show = _git_run(target_dir, "show", f"{rev}:./{fname}")
        except OSError:
            r_show = None
        if r_show is None or r_show.returncode != 0 or not r_show.stdout:
            parsed_map: dict[str, dict[str, object]] = {}
        else:
            parsed_map = {
                str(item["id"]).upper(): item
                for item in parse_tasks_in_text(r_show.stdout, fname)
            }
        if cache is not None:
            cache.git_blob_tasks[blob_key] = parsed_map
        return parsed_map

    def _body_in_rev(rev: str) -> str:
        for fname in filenames:
            found_t = _blob_tasks(rev, fname).get(tid_up)
            if found_t is not None:
                body_str = str(found_t.get("body", "")).rstrip()
                return body_str if body_str.strip() else ""
        return ""

    recovered = _body_in_rev("HEAD")
    if not recovered:
        tid_esc = re.escape(tid_up)
        heading_pat = (
            rf"^(#|###)[[:space:]]+[^[:space:]]+[[:space:]]+"
            rf"`?\[[A-Z]+\]`?[[:space:]]+{tid_esc}[[:space:]]*:"
        )
        try:
            r_log = _git_run(
                target_dir, "log", "-m", "-n", "1", "--extended-regexp", "--format=%H %P",
                f"-G{heading_pat}", "--", *filenames,
            )
        except OSError:
            r_log = None
        if r_log is not None and r_log.returncode == 0 and r_log.stdout.strip():
            shas = r_log.stdout.strip().splitlines()[0].split()
            if shas:
                cand_revs = list(dict.fromkeys([*shas[1:], shas[0]]))
                for rev in cand_revs:
                    recovered = _body_in_rev(rev)
                    if recovered:
                        break

    if cache is not None:
        cache.git_recovered_bodies[body_key] = recovered
    return recovered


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
    promote_id: str | list[str] | tuple[str, ...] | None = None,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> None:
    if not todo_path.is_file():
        return
    raw = todo_path.read_text(encoding="utf-8")
    if not raw.strip():
        return
    if scan_unparsed_text_errors(raw, todo_path.name, is_archive=False):
        return
    tasks = parse_tasks_in_text(raw, todo_path.name)
    if not tasks:
        return
    eff_base = base_dir if base_dir is not None else (
        canonical_project_target(todo_path.parent) if todo_path.name.lower() == "todo.md" else todo_path.parent
    )
    ordered = _order_active_tasks(
        tasks,
        base_dir=eff_base,
        promote_id=promote_id,
        ready_statuses=frozenset({"WIP", "REVIEW", "NEXT"}),
        explicit_dir=explicit_dir,
    )
    sections = ["\n".join(_canonicalize_task_dict(t)) for t in ordered]
    new_text = _join_card_sections(sections)
    if new_text != raw:
        _write_task_file(todo_path, new_text)


class _MutationTransaction:
    def __init__(
        self,
        context_dir: Path,
        explicit_dir: str | None = None,
        *,
        check_existing: bool = True,
        multi_target: bool = False,
    ) -> None:
        self.context_dir = context_dir
        self.context_proj_dir = _project_dir_path(context_dir)
        self.context_act_path = active_task_path(context_dir).resolve()
        self.explicit_dir = explicit_dir
        self.check_existing = check_existing
        self.multi_target = multi_target
        self._ws_root: Path | None = None
        self.snapshots: dict[Path, tuple[bool, bytes]] = {}
        self.target_dirs: list[tuple[Path, str | None]] = []
        self._seen_targets: set[tuple[Path, Path]] = set()
        self.promoted_by_dir: dict[tuple[Path, Path], list[str]] = {}
        self.stdout_lines: list[str] = []
        self.commits: list[tuple[Path, str, bool]] = []
        self.satisfied_transitions: list[tuple[Path, str, Path | None, str | None]] = []

    def effective_explicit_dir(self, tdir: Path) -> str | None:
        if _project_dir_path(tdir) == self.context_proj_dir:
            return self.explicit_dir
        return str(_project_dir_path(tdir))

    def _target_key(self, tdir: Path) -> tuple[Path, Path]:
        return (_project_dir_path(tdir), active_task_path(tdir).resolve())

    def _should_label_dir(self, tdir: Path) -> bool:
        if self.multi_target or len(self.target_dirs) > 1:
            return True
        if _project_dir_path(tdir) != self.context_proj_dir:
            return True
        return active_task_path(tdir).resolve() != self.context_act_path

    def format_dir_errors(self, tdir: Path, errs: list[str]) -> list[str]:
        if not errs or not self._should_label_dir(tdir):
            return list(errs)
        if self._ws_root is None:
            self._ws_root = _workspace_root_cached(
                self.context_dir, explicit_dir=self.explicit_dir
            ).resolve()
        plabel = project_display_name(tdir, self._ws_root, self.context_dir)
        return [f"[{plabel}] {e}" for e in errs]

    def record_promote(self, tdir: Path, tid: str | None) -> None:
        if not tid:
            return
        norm = tid.strip().upper()
        if not norm:
            return
        bucket = self.promoted_by_dir.setdefault(self._target_key(tdir), [])
        if norm not in bucket:
            bucket.append(norm)

    def prepare_dir(self, tdir: Path) -> list[str]:
        act_p, arch_p = task_file_pair_for_dir(tdir)
        for p in (act_p, arch_p):
            p_abs = p.absolute()
            if p_abs not in self.snapshots:
                if p.is_file():
                    self.snapshots[p_abs] = (True, p.read_bytes())
                else:
                    self.snapshots[p_abs] = (False, b"")
        if self.check_existing:
            errs = scan_unparsed_task_file_errors(tdir)
            if errs:
                return self.format_dir_errors(tdir, errs)
        t_key = (_project_dir_path(tdir), act_p.resolve())
        if t_key not in self._seen_targets:
            self._seen_targets.add(t_key)
            self.target_dirs.append((tdir, self.effective_explicit_dir(tdir)))
        return []

    def rollback(self) -> None:
        for p_abs, (existed, orig_bytes) in self.snapshots.items():
            if existed:
                _write_task_file_bytes(p_abs, orig_bytes)
            elif p_abs.exists():
                try:
                    p_abs.unlink()
                except OSError:
                    _write_task_file_bytes(p_abs, b"")
                _clear_active_discovery_task_caches()

    def finalize(
        self,
        *,
        commit: bool = False,
        promote_id: str | None = None,
    ) -> int:
        if promote_id and len(self.target_dirs) == 1:
            self.record_promote(self.target_dirs[0][0], promote_id)
        for tdir, eff_explicit in self.target_dirs:
            prom_ids = self.promoted_by_dir.get(self._target_key(tdir)) or None
            _sort_todo_file(
                active_task_path(tdir),
                promote_id=prom_ids,
                base_dir=tdir,
                explicit_dir=eff_explicit,
            )
        all_errors: list[str] = []
        for tdir, eff_explicit in self.target_dirs:
            errs, _ = validate_all(tdir, explicit_dir=eff_explicit)
            if errs:
                all_errors.extend(self.format_dir_errors(tdir, errs))
        if all_errors:
            self.rollback()
            for e in all_errors:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1
        for line in self.stdout_lines:
            sys.stdout.write(line)
        if _commit_enabled(commit) and self.commits:
            grouped: list[tuple[Path, list[str], bool]] = []
            by_dir: dict[Path, tuple[list[str], bool]] = {}
            for c_dir, c_msg, c_quiet in self.commits:
                c_key = _project_dir_path(c_dir)
                if c_key not in by_dir:
                    msgs: list[str] = [c_msg]
                    by_dir[c_key] = (msgs, c_quiet)
                    grouped.append((c_dir, msgs, c_quiet))
                else:
                    msgs_existing, q_existing = by_dir[c_key]
                    if c_msg not in msgs_existing:
                        msgs_existing.append(c_msg)
                    by_dir[c_key] = (msgs_existing, q_existing and c_quiet)
            for c_dir, msgs, _ in grouped:
                _, q_final = by_dir[_project_dir_path(c_dir)]
                _git_commit_todo(c_dir, "; ".join(msgs), quiet=q_final)
        if self.satisfied_transitions:
            unblocked_all: list[str] = []
            seen_unb: set[str] = set()
            for comp_dir, comp_tid, ctx_dir, exp_dir in self.satisfied_transitions:
                for ref in find_newly_unblocked_tasks(
                    comp_dir, comp_tid, base_dir=ctx_dir, explicit_dir=exp_dir
                ):
                    if ref not in seen_unb:
                        seen_unb.add(ref)
                        unblocked_all.append(ref)
            if unblocked_all:
                sys.stdout.write(f"Unblocked: {', '.join(unblocked_all)}\n")
        return 0


def _run_target_batch_transaction(
    targets: list[tuple[Path, str]],
    step_fn,
    *,
    commit: bool = False,
    base_dir: Path | None = None,
    explicit_dir: str | None = None,
) -> int:
    targets = _dedup_targets(targets)
    tx_ctx = base_dir if base_dir is not None else (targets[0][0] if targets else resolve_target_dir(explicit_dir))
    unique_dir_keys = {
        (_project_dir_path(tdir), active_task_path(tdir).resolve()) for tdir, _ in targets
    }
    tx = _MutationTransaction(
        tx_ctx,
        explicit_dir=explicit_dir,
        multi_target=(len(unique_dir_keys) > 1),
    )
    seen_dirs: set[tuple[Path, Path]] = set()
    pre_all_errs: list[str] = []
    for tdir, _ in targets:
        d_key = (_project_dir_path(tdir), active_task_path(tdir).resolve())
        if d_key not in seen_dirs:
            seen_dirs.add(d_key)
            _sync_upstream(tdir)
            pre_errs = tx.prepare_dir(tdir)
            if pre_errs:
                pre_all_errs.extend(pre_errs)
    if pre_all_errs:
        for e in pre_all_errs:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    for tdir, tid in targets:
        rc = step_fn(tx, tdir, tid)
        if rc != 0:
            tx.rollback()
            return rc
    return tx.finalize(commit=commit)


def cmd_init(
    base_dir: Path,
    argv: list[str] | None = None,
    force: bool = False,
    commit: bool = False,
    explicit_dir: str | None = None,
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
        init_lines = _build_card_lines(
            "NEXT", "F1", "Project concept and initial design", body_lines=idea_text.splitlines(),
        )
        todo_content = "\n".join(init_lines) + "\n"
    act_p, arch_p = task_file_pair_for_dir(base_dir)
    templates = ((act_p, todo_content), (arch_p, ""))
    to_write = [(p, content) for p, content in templates if force or not p.exists()]
    if not to_write:
        sys.stdout.write(f"{prog}: TODO*.md files already exist in {base_dir} (use --force to overwrite)\n")
        return 0
    tx = _MutationTransaction(base_dir, explicit_dir=explicit_dir, check_existing=(not force))
    pre_errs = tx.prepare_dir(base_dir)
    if pre_errs:
        for e in pre_errs:
            sys.stderr.write(f"ERROR: {e}\n")
        return 1
    created: list[str] = []
    for p, content in to_write:
        _write_task_file(p, content)
        created.append(p.name)
    tx.stdout_lines.append(f"{prog}: initialized {', '.join(created)} in {base_dir}\n")
    tx.commits.append((base_dir, f"Initialize {' and '.join(created)}", False))
    return tx.finalize(commit=commit)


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


def _format_heading(status: str, tid: str, title: str) -> str:
    emoji = VALID_STATUSES[status]
    base_title, _ = _strip_heading_note(title)
    return f"### {emoji} [{status}] {tid}: {base_title}"


def _format_depends_clauses_inline(depends_clauses: list[str]) -> str | None:
    deduped: list[str] = []
    seen: set[str] = set()
    for raw_c in depends_clauses:
        c = raw_c.strip()
        if c and c not in seen:
            seen.add(c)
            deduped.append(c)
    return ", ".join(f"`{c}`" for c in deduped) if deduped else None


def _format_depends_meta_line(depends_clauses: list[str]) -> str | None:
    joined = _format_depends_clauses_inline(depends_clauses)
    return f"> - **Depends on:** {joined}" if joined is not None else None


def _clean_note_value(note: str | None) -> str | None:
    if note is None:
        return None
    collapsed = re.sub(r"\s*[\r\n]+\s*", " ", note).strip()
    return collapsed or None


def _build_card_lines(
    status: str,
    tid: str,
    title: str,
    *,
    depends_clauses: list[str] | None = None,
    note: str | None = None,
    extra_meta_lines: list[str] | None = None,
    body_lines: list[str] | None = None,
) -> list[str]:
    heading = _format_heading(status, tid, title)
    meta_lines: list[str] = []
    if depends_clauses:
        dep_line = _format_depends_meta_line(depends_clauses)
        if dep_line is not None:
            meta_lines.append(dep_line)
    clean_note = _clean_note_value(note)
    if clean_note is not None:
        meta_lines.append(f"> - **Note:** {clean_note}")
    if extra_meta_lines:
        meta_lines.extend(extra_meta_lines)
    prose = list(body_lines or [])
    while prose and not prose[0].strip():
        prose.pop(0)
    while prose and not prose[-1].strip():
        prose.pop()
    sec_lines = [heading]
    if meta_lines:
        sec_lines.extend(["", *meta_lines])
    if prose:
        sec_lines.extend(["", *prose])
    return normalize_task_section_markdown(sec_lines)


def _extract_existing_card_components(
    t: dict[str, object],
) -> tuple[list[str], str | None, list[str], list[str]]:
    sec = str(t["section"])
    sec_lines = sec.splitlines()
    _, meta_lines, prose_lines = _split_card_parts(sec_lines)
    clauses, dep_syntax_errs = parse_dependency_clauses(sec)
    extra_meta: list[str] = []
    for mline in meta_lines:
        if NOTE_META_LINE_RE.match(mline):
            continue
        if not dep_syntax_errs and (DEPENDS_LINE_RE.match(mline) or EMPTY_DEPENDS_LINE_RE.match(mline)):
            continue
        extra_meta.append(mline)
    clean_prose: list[str] = []
    if not dep_syntax_errs:
        depends_clauses = [" -> ".join(", ".join(st) for st in cl) for cl in clauses]
        in_fence = False
        for pline in prose_lines:
            if pline.lstrip().startswith(FENCE):
                in_fence = not in_fence
                clean_prose.append(pline)
                continue
            if not in_fence and (DEPENDS_LINE_RE.match(pline) or EMPTY_DEPENDS_LINE_RE.match(pline)):
                continue
            clean_prose.append(pline)
    else:
        depends_clauses = []
        in_fence = False
        for sline in sec_lines[1:]:
            if sline.lstrip().startswith(FENCE):
                in_fence = not in_fence
                continue
            if not in_fence and not META_BLOCKQUOTE_LINE_RE.match(sline) and (
                DEPENDS_LINE_RE.match(sline) or EMPTY_DEPENDS_LINE_RE.match(sline)
            ):
                extra_meta.append(sline)
        clean_prose = list(prose_lines)
    while clean_prose and not clean_prose[0].strip():
        clean_prose.pop(0)
    while clean_prose and not clean_prose[-1].strip():
        clean_prose.pop()
    note_raw = t.get("note")
    note_val = str(note_raw) if note_raw else None
    return depends_clauses, note_val, extra_meta, clean_prose


def _canonicalize_task_dict(t: dict[str, object]) -> list[str]:
    deps, note_val, extra_meta, prose = _extract_existing_card_components(t)
    return _build_card_lines(
        str(t["status"]).upper(), str(t["id"]).upper(), str(t["title"]),
        depends_clauses=deps, note=note_val, extra_meta_lines=extra_meta, body_lines=prose,
    )


def _is_compact_section(sec: str) -> bool:
    return "\n" not in sec and bool(COMPACT_ARCHIVE_LINE_RE.match(sec))


def _escape_compact_title(title: str, *, has_note: bool = False) -> str:
    def _xf(seg: str, seg_start: int) -> str:
        s1 = _ESCAPED_TITLE_DEP_RE.sub(
            lambda m: ("\\" * (2 * len(m.group(1)) + 1) + "·") if _at_seg_word_start(seg, seg_start, m.start()) else m.group(0),
            seg,
        )
        return _ESCAPED_TITLE_EMDASH_STAR_RE.sub(
            lambda m: ("—" + m.group(1) + "\\" * (2 * len(m.group(2))) + "*") if (m.group(2) and _at_seg_word_start(s1, seg_start, m.start())) else m.group(0),
            s1,
        )

    res = _map_outside_inline_code(title, _xf) if ("·" in title or "\\" in title or "—" in title) else title
    while not has_note and "—" in res:
        masked_res = _mask_inline_code_same_length(res)
        m_nd = _COMPACT_NOTE_AND_DEPS_RE.match(masked_res)
        if m_nd and res[m_nd.start(2) : m_nd.end(2)] == res[m_nd.start(2) : m_nd.end(2)].strip():
            star_idx = m_nd.start(2) - 1
        elif _has_unclosed_compact_note(masked_res):
            star_idx = list(re.finditer(r"(?:^|\s)—\s+(\*+)", masked_res))[-1].start(1)
        else:
            break
        res = f"{res[:star_idx]}\\{res[star_idx:]}"
    return res


def _escape_compact_note(note: str) -> str:
    n_full = len(note)

    def _xf(seg: str, seg_start: int) -> str:
        def _rep(m: re.Match[str]) -> str:
            if m.group(1) is not None:
                bs_n = len(m.group(1))
                return "\\" * (bs_n if bs_n % 2 == 1 else bs_n + 1) + "*"
            bs = m.group(2) or ""
            return ("\\" * (2 * len(bs))) if seg_start + m.end() == n_full else bs

        return _ESCAPE_NOTE_SEQ_RE.sub(_rep, seg)

    return _map_outside_inline_code(note, _xf)

def _build_compact_archive_line(
    status: str,
    tid: str,
    title: str,
    *,
    depends_clauses: list[str] | None = None,
    note: str | None = None,
    raw_depends_fallback: str | None = None,
) -> str:
    st_up = status.strip().upper()
    tid_up = tid.strip().upper()
    base_title, _ = _strip_heading_note(re.sub(r"\s*[\r\n]+\s*", " ", title))
    norm_title = _normalize_prose_block(base_title, collapse_spaces=True)
    clean_note = _clean_note_value(note)
    joined_deps = _format_depends_clauses_inline(depends_clauses) if depends_clauses else None
    esc_title = _escape_compact_title(norm_title, has_note=(clean_note is not None))
    line = f"- {VALID_STATUSES[st_up]} [{st_up}] {tid_up}: {esc_title}"
    if clean_note is not None:
        norm_note = _normalize_prose_block(clean_note, collapse_spaces=True)
        line += f" — *{_escape_compact_note(norm_note)}*"
    if joined_deps is not None:
        line += f" · depends: {joined_deps}"
    elif raw_depends_fallback is not None:
        line += f" · depends: {raw_depends_fallback}" if raw_depends_fallback else " · depends:"
    return line


def _canonicalize_compact_task_dict(t: dict[str, object]) -> str:
    sec = str(t["section"])
    deps, note_val, _, _ = _extract_existing_card_components(t)
    raw_fallback: str | None = None
    if not deps:
        _, dep_errs = parse_dependency_clauses(sec)
        if dep_errs:
            raw_specs = [sp.strip() for ln in sec.splitlines() for hd, sp in (_line_depends_spec(ln),) if hd]
            raw_fallback = ", ".join(s for s in raw_specs if s)
    return _build_compact_archive_line(
        str(t["status"]), str(t["id"]), str(t["title"]),
        depends_clauses=deps, note=note_val, raw_depends_fallback=raw_fallback,
    )


def _hydrate_archived_task(
    base_dir: Path,
    t: dict[str, object],
    canonicalize_compact: bool = False,
) -> dict[str, object]:
    status = str(t.get("status", "")).upper()
    fname = str(t.get("file", ""))
    if not (is_archive_task_file(base_dir, fname) or _is_archive_filename(fname) or status in ("DONE", "CANCELED")):
        return t
    if str(t.get("body", "")).strip():
        return t
    tid = str(t["id"]).upper()
    git_tid = str(t.get("_git_id") or tid).upper()
    recovered = recover_archived_task_body_from_git(base_dir, git_tid)
    is_compact = _is_compact_section(str(t.get("section", "")))
    if not recovered and not (canonicalize_compact and is_compact):
        return t
    deps, note_val, extra_meta, _ = _extract_existing_card_components(t)
    card_lines = _build_card_lines(
        status, tid, str(t["title"]),
        depends_clauses=deps, note=note_val, extra_meta_lines=extra_meta,
        body_lines=(recovered.splitlines() if recovered else []),
    )
    hydrated = dict(t)
    hydrated["body"] = recovered
    hydrated["section"] = "\n".join(card_lines)
    if card_lines:
        hydrated["heading"] = card_lines[0]
    return hydrated


def _join_card_sections(sections: list[str]) -> str:
    cleaned = [s.rstrip() for s in sections if s.strip()]
    if not cleaned:
        return ""
    parts: list[str] = [cleaned[0]]
    for prev, cur in zip(cleaned, cleaned[1:]):
        sep = "\n" if (_is_compact_section(prev) and _is_compact_section(cur)) else "\n\n---\n\n"
        parts.append(sep)
        parts.append(cur)
    return "".join(parts) + "\n"


def _serialize_archive_tasks(tasks: list[dict[str, object]], base_dir: Path | None = None) -> str:
    if not tasks:
        return ""
    sections: list[str] = []
    for idx, item in enumerate(tasks):
        if idx < ARCHIVE_FULL_CARD_LIMIT:
            cur = (
                _hydrate_archived_task(base_dir, item, canonicalize_compact=True)
                if base_dir is not None and _is_compact_section(str(item.get("section", "")))
                else item
            )
            sections.append("\n".join(_canonicalize_task_dict(cur)))
        else:
            sections.append(_canonicalize_compact_task_dict(item))
    return _join_card_sections(sections)


def _extract_and_remove_task(
    text: str,
    target_id: str,
    filename: str = "TODO.md",
    base_dir: Path | None = None,
) -> tuple[dict[str, object] | None, str]:
    target_up = target_id.strip().upper()
    tasks = parse_tasks_in_text(text, filename)
    found_task: dict[str, object] | None = None
    remaining_tasks: list[dict[str, object]] = []
    for t in tasks:
        if found_task is None and str(t["id"]).upper() == target_up:
            found_task = t
        else:
            remaining_tasks.append(t)
    if found_task is None:
        return None, text
    is_arch = (base_dir is not None and is_archive_task_file(base_dir, filename)) or _is_archive_filename(filename)
    if is_arch and base_dir is not None:
        found_task = _hydrate_archived_task(base_dir, found_task, canonicalize_compact=True)
    canon_lines = _canonicalize_task_dict(found_task)
    found_info: dict[str, object] = {
        "id": str(found_task["id"]), "status": str(found_task["status"]),
        "emoji": str(found_task["emoji"]), "title": str(found_task["title"]),
        "note": found_task.get("note"), "line": int(found_task["line"]),
        "task": found_task, "lines": canon_lines,
    }
    rem_text = (
        _serialize_archive_tasks(remaining_tasks, base_dir=base_dir)
        if is_arch
        else _join_card_sections([str(t["section"]) for t in remaining_tasks])
    )
    return found_info, rem_text


def _parse_single_archive_section(section_text: str, filename: str) -> dict[str, object]:
    clean_sec = section_text.rstrip()
    if not clean_sec:
        raise ValueError(f"{filename}:1: empty archive task section")
    sec_lines = clean_sec.splitlines()
    m_head = HEADING_RE.match(sec_lines[0]) or COMPACT_ARCHIVE_LINE_RE.match(sec_lines[0])
    tid_hint = m_head.group(3) if m_head else "?"
    md_errs = validate_task_section_markdown(sec_lines, tid=tid_hint, fname=filename, start_lineno=1)
    if md_errs:
        raise ValueError(md_errs[0])
    unparsed = scan_unparsed_text_errors(clean_sec, filename, is_archive=True)
    if unparsed:
        raise ValueError(unparsed[0])
    parsed = parse_tasks_in_text(clean_sec, filename)
    if len(parsed) != 1 or str(parsed[0]["section"]).rstrip() != clean_sec:
        raise ValueError(f"{filename}:1: task {tid_hint} section contains unparsed or card-splitting lines")
    return parsed[0]


def _insert_task_section(file_path: Path, section_lines: list[str], prepend: bool = False) -> None:
    new_sec = "\n".join(section_lines).rstrip()
    is_arch = is_archive_task_file(file_path.parent, file_path.name) or _is_archive_filename(file_path.name)
    existing = file_path.read_text(encoding="utf-8") if file_path.is_file() else ""
    if existing.strip():
        unparsed = scan_unparsed_text_errors(existing, file_path.name, is_archive=is_arch)
        if unparsed:
            raise ValueError(unparsed[0])
    if is_arch:
        if not new_sec and not existing.strip():
            _write_task_file(file_path, "")
            return
        new_tasks = [_parse_single_archive_section(new_sec, file_path.name)] if new_sec else []
        old_tasks = parse_tasks_in_text(existing, file_path.name) if existing.strip() else []
        combined = [*new_tasks, *old_tasks] if prepend else [*old_tasks, *new_tasks]
        _write_task_file(file_path, _serialize_archive_tasks(combined, base_dir=file_path.parent))
        return
    if not existing.strip():
        _write_task_file(file_path, f"{new_sec}\n" if new_sec else "")
        return
    tasks = parse_tasks_in_text(existing, file_path.name)
    existing_secs = [str(t["section"]).rstrip() for t in tasks]
    if not prepend:
        _write_task_file(file_path, _join_card_sections([*existing_secs, new_sec]))
        return
    insert_pos = len(existing_secs)
    for idx, t in enumerate(tasks):
        if str(t["status"]).upper() == "WIP":
            continue
        insert_pos = idx
        break
    updated_secs = [*existing_secs[:insert_pos], new_sec, *existing_secs[insert_pos:]]
    _write_task_file(file_path, _join_card_sections(updated_secs))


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
    base_dir: Path, task_id: str, new_status: str | None = None, dest_file: str | None = None,
    note: str | None = None, promote_top: bool = False, reopen: bool = False,
    require_reopenable: bool = False, commit: bool = False, sync: bool = True,
    context_dir: Path | None = None, explicit_dir: str | None = None,
    tx: _MutationTransaction | None = None,
) -> int:
    prog = prog_name()
    target = task_id.strip().upper()
    if new_status is not None and new_status not in VALID_STATUSES:
        raise SystemExit(f"{prog}: invalid status {new_status!r}; expected one of {', '.join(VALID_STATUSES)}")
    if sync:
        _sync_upstream(base_dir)
    own_tx = tx is None
    if tx is None:
        tx = _MutationTransaction(context_dir or base_dir, explicit_dir=explicit_dir)
        pre_errs = tx.prepare_dir(base_dir)
        if pre_errs:
            for e in pre_errs:
                sys.stderr.write(f"ERROR: {e}\n")
            return 1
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
        info, rem = _extract_and_remove_task(read_if_exists(p), target, filename=fname, base_dir=base_dir)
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
    base_title, title_note = _strip_heading_note(str(found["title"]))
    raw_found_note = found.get("note")
    existing_note = str(raw_found_note) if raw_found_note else title_note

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
    if dest_file == arch_fname and final_status in ("DONE", "CANCELED"):
        raw_note = note.strip() if note is not None else (existing_note or "")
        if raw_note:
            if not STALE_COMPLETION_NOTE_RE.match(raw_note) and today_iso not in raw_note:
                final_note: str | None = f"{today_iso}, {raw_note}"
            else:
                final_note = raw_note
        else:
            final_note = today_iso
    elif note is not None:
        final_note = note if note.strip() else None
    elif is_reopenable and reopen:
        final_note = None
    else:
        final_note = existing_note

    found_task = found["task"]  # type: ignore[assignment]
    old_deps, _, extra_meta, old_prose = _extract_existing_card_components(found_task)  # type: ignore[arg-type]
    if is_archived and not old_prose:
        recovered_body = recover_archived_task_body_from_git(base_dir, tid)
        if recovered_body:
            old_prose = recovered_body.splitlines()
    sec_lines = _build_card_lines(
        final_status, tid, base_title,
        depends_clauses=old_deps, note=final_note, extra_meta_lines=extra_meta, body_lines=old_prose,
    )
    start_line = int(found.get("line", 1))  # type: ignore[arg-type]
    sec_md_errs = validate_task_section_markdown(
        sec_lines, tid=tid, fname=source_file, start_lineno=start_line,
    )
    if sec_md_errs:
        if note is None:
            orig_md_errs = validate_task_section_markdown(
                str(found_task.get("section", "")).splitlines(),
                tid=tid,
                fname=source_file,
                start_lineno=start_line,
            )
            if orig_md_errs:
                sec_md_errs = orig_md_errs
        for err in sec_md_errs:
            sys.stderr.write(f"ERROR: {err}\n")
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
        src_tasks = parse_tasks_in_text(read_if_exists(src_path), source_file)
        new_sec_str = "\n".join(sec_lines)
        if source_file == arch_fname:
            new_arch_task = _parse_single_archive_section(new_sec_str, source_file)
            rep_tasks = [new_arch_task if str(st["id"]).upper() == target else st for st in src_tasks]
            _write_task_file(src_path, _serialize_archive_tasks(rep_tasks, base_dir=base_dir))
        else:
            replaced_secs = [new_sec_str if str(st["id"]).upper() == target else str(st["section"]) for st in src_tasks]
            _write_task_file(src_path, _join_card_sections(replaced_secs))
        tx.stdout_lines.append(f"{prog}: updated {target} -> [{final_status}] in {source_file}\n")
        tx.commits.append((base_dir, commit_msg, False))
        if cur_status not in SATISFIED_STATUSES and final_status in SATISFIED_STATUSES:
            tx.satisfied_transitions.append((base_dir, tid, context_dir, explicit_dir))
        return tx.finalize(commit=commit) if own_tx else 0

    _write_task_file(act_p.parent / source_file, updated_source_text)
    _insert_task_section(
        act_p.parent / dest_file,
        sec_lines,
        prepend=(dest_file == arch_fname or (effective_promote_top and dest_file == act_fname)),
    )
    prom_id = target if effective_promote_top and dest_file == act_fname else None
    tx.record_promote(base_dir, prom_id)
    if dest_file == source_file:
        if effective_promote_top:
            tx.stdout_lines.append(f"{prog}: promoted {target} ([{final_status}]) to top of {dest_file}\n")
        else:
            tx.stdout_lines.append(f"{prog}: updated {target} -> [{final_status}] in {source_file}\n")
    else:
        tx.stdout_lines.append(f"{prog}: moved {target} ([{final_status}]) from {source_file} -> {dest_file}\n")
    tx.commits.append((base_dir, commit_msg, False))
    if cur_status not in SATISFIED_STATUSES and final_status in SATISFIED_STATUSES:
        tx.satisfied_transitions.append((base_dir, tid, context_dir, explicit_dir))
    return tx.finalize(commit=commit) if own_tx else 0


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
    return _run_target_batch_transaction(
        targets,
        lambda tx, tdir, tid: cmd_transition(
            tdir, tid, new_status=new_status, dest_file=dest_file, note=note,
            promote_top=promote_top, reopen=reopen, require_reopenable=require_reopenable,
            commit=commit, sync=False, context_dir=base_dir, explicit_dir=explicit_dir, tx=tx,
        ),
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )


def _resolve_done_target_status(
    tdir: Path,
    tid: str,
    force_archive: bool = False,
) -> tuple[str, str]:
    target = tid.strip().upper()
    todo_path, arch_path = task_file_pair_for_dir(tdir)
    act_fname, arch_fname = todo_path.name, arch_path.name
    if force_archive or _task_prefix(target) == "D":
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
    def _step(tx: _MutationTransaction, tdir: Path, tid: str) -> int:
        new_st, dest_f = _resolve_done_target_status(tdir, tid, force_archive=force_archive)
        return cmd_transition(
            tdir, tid, new_status=new_st, dest_file=dest_f, note=note,
            commit=commit, sync=False, context_dir=base_dir, explicit_dir=explicit_dir, tx=tx,
        )

    return _run_target_batch_transaction(
        targets,
        _step,
        commit=commit,
        base_dir=base_dir,
        explicit_dir=explicit_dir,
    )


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
        targets, new_status=explicit_status, dest_file="TODO.md", note=note,
        promote_top=(explicit_status in ("WIP", "NEXT")), reopen=True, require_reopenable=True,
        commit=commit, base_dir=base_dir, explicit_dir=explicit_dir,
    )
