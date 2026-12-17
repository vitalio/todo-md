from __future__ import annotations

_DEP_KEY_PAT = r"(?:\*\*Depends on:\*\*|\*\*Depends on\*\*:|Depends on:)"
EMPTY_DEPENDS_LINE_RE = re.compile(rf"^\s*(?:>\s*)?[-*]\s*{_DEP_KEY_PAT}\s*$", re.IGNORECASE)
NOTE_META_LINE_RE = re.compile(r"^\s*>\s*[-*]\s*(?:\*\*Note:\*\*|\*\*Note\*\*:|Note:)\s*(.*?)\s*$", re.IGNORECASE)
META_BLOCKQUOTE_LINE_RE = re.compile(r"^\s*>\s*[-*](?:\s|$)")
HR_DIVIDER_RE = re.compile(r"^\s*---+\s*$")
_BODY_FORBIDDEN_HEADING_RE = re.compile(r"^\s*(#{1,3})(?:\s|$)")
_SINGLE_LINE_BLOCK_RE = re.compile(r"^\s*(?:#+(?:\s|$)|>|---+\s*$)")


def _unwrap_single_code_span(text: str) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == "`" and s[-1] == "`" and "`" not in s[1:-1]:
        return s[1:-1].strip()
    return s

def normalize_dep_ref_token(tok: str) -> tuple[str | None, str | None]:
    raw = tok.strip()
    if not raw:
        return None, "empty dependency reference"
    pm = PROJECT_TASK_RE.match(raw)
    if pm:
        proj_part = pm.group(1).strip().replace("\\", "/").strip("/")
        if not proj_part or ".." in proj_part.split("/"):
            return None, f"invalid dependency reference {raw!r}"
        return f"{proj_part}:{pm.group(2).upper()}", None
    if re.fullmatch(r"[A-Za-z]\d+", raw):
        return raw.upper(), None
    return None, f"invalid dependency reference {raw!r}"

def parse_depends_clause(raw_clause: str) -> tuple[list[list[str]], str | None]:
    clause = _unwrap_single_code_span(raw_clause)
    if not clause:
        return [], "empty Depends on: clause"
    stages: list[list[str]] = []
    seen_prior_stages: set[str] = set()
    for raw_stage in clause.split("->"):
        tok = _unwrap_single_code_span(raw_stage)
        if not tok:
            return [], f"empty stage in dependency clause {raw_clause.strip()!r}"
        norm, err = normalize_dep_ref_token(tok)
        if err or norm is None:
            return [], err or f"invalid dependency reference {tok!r}"
        if norm in seen_prior_stages:
            return [], f"duplicate task {norm} across '->' stages in {raw_clause.strip()!r}"
        seen_prior_stages.add(norm)
        stages.append([norm])
    return stages, None

def parse_dependency_clauses(section_text: str) -> tuple[list[list[list[str]]], list[str]]:
    clauses: list[list[list[str]]] = []
    errors: list[str] = []
    in_fence = False
    for line in section_text.splitlines():
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if EMPTY_DEPENDS_LINE_RE.match(line):
            errors.append("empty Depends on: line")
            continue
        m = DEPENDS_LINE_RE.match(line)
        if not m:
            continue
        spec = _unwrap_single_code_span(m.group(1))
        if not spec:
            errors.append("empty Depends on: line")
            continue
        for sub_clause in re.split(r"[,;\r\n]+", spec):
            stages, err = parse_depends_clause(sub_clause)
            if err:
                errors.append(err)
            elif stages:
                clauses.append(stages)
    return clauses, errors

def parse_task_dependencies(section_text: str) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()
    in_fence = False
    for line in section_text.splitlines():
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = DEPENDS_LINE_RE.match(line)
        if not m:
            continue
        spec = _unwrap_single_code_span(m.group(1))
        if not spec:
            continue
        for sub_clause in re.split(r"[,;\r\n]+", spec):
            clause = _unwrap_single_code_span(sub_clause)
            for raw_stage in clause.split("->"):
                tok = _unwrap_single_code_span(raw_stage)
                if not tok:
                    continue
                norm, _ = normalize_dep_ref_token(tok)
                val = norm if norm is not None else tok
                if val not in seen:
                    seen.add(val)
                    refs.append(val)
    return refs


def read_if_exists(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""

def _read_stdin_if_piped() -> str | None:
    try:
        if not sys.stdin.isatty():
            data = sys.stdin.read()
            return data if data.strip() else None
    except Exception:
        pass
    return None

def _trim_card_trailing_dividers(card_lines: list[str], card_fences: list[bool]) -> list[str]:
    lines = list(card_lines)
    fences = list(card_fences)
    while len(lines) > 1:
        while len(lines) > 1 and not lines[-1].strip():
            lines.pop()
            fences.pop()
        if len(lines) > 1 and not fences[-1] and HR_DIVIDER_RE.match(lines[-1]):
            lines.pop()
            fences.pop()
            continue
        break
    while len(lines) > 1 and not lines[-1].strip():
        lines.pop()
        fences.pop()
    return lines


def _split_card_parts(sec_lines: list[str]) -> tuple[str, list[str], list[str]]:
    if not sec_lines:
        return "", [], []
    heading = sec_lines[0]
    n = len(sec_lines)
    j = 1
    while j < n and not sec_lines[j].strip():
        j += 1
    meta_lines: list[str] = []
    if j < n and META_BLOCKQUOTE_LINE_RE.match(sec_lines[j]):
        while j < n and META_BLOCKQUOTE_LINE_RE.match(sec_lines[j]):
            meta_lines.append(sec_lines[j])
            j += 1
        body_idx = j
    else:
        body_idx = 1
    while body_idx < n:
        sline = sec_lines[body_idx]
        if not sline.strip():
            body_idx += 1
            continue
        if not sline.lstrip().startswith(FENCE) and (
            DEPENDS_LINE_RE.match(sline) or EMPTY_DEPENDS_LINE_RE.match(sline)
        ):
            body_idx += 1
            continue
        break
    prose_lines = list(sec_lines[body_idx:])
    while prose_lines and not prose_lines[-1].strip():
        prose_lines.pop()
    return heading, meta_lines, prose_lines


def parse_tasks_in_text(text: str, filename: str) -> list[dict[str, object]]:
    tasks: list[dict[str, object]] = []
    in_fence = False
    current: dict[str, object] | None = None
    card_lines: list[str] = []
    card_fences: list[bool] = []

    def _finalize_current() -> None:
        nonlocal current, card_lines, card_fences
        if current is None:
            return
        trimmed = _trim_card_trailing_dividers(card_lines, card_fences)
        _, meta_lines, prose_lines = _split_card_parts(trimmed)
        meta_note: str | None = None
        for mline in meta_lines:
            nm = NOTE_META_LINE_RE.match(mline)
            if nm:
                val = nm.group(1).strip()
                if val:
                    meta_note = val
        heading_note = current.pop("_heading_note", None)
        current["note"] = meta_note if meta_note is not None else heading_note
        current["metadata"] = "\n".join(meta_lines)
        current["body"] = "\n".join(prose_lines).rstrip()
        current["section"] = "\n".join(trimmed).rstrip()
        tasks.append(current)
        current = None
        card_lines = []
        card_fences = []

    for lineno, line in enumerate(text.splitlines(), start=1):
        is_fence_delim = line.lstrip().startswith(FENCE)
        if is_fence_delim:
            line_fenced = True
            in_fence = not in_fence
        else:
            line_fenced = in_fence
        if not line_fenced:
            m = HEADING_RE.match(line)
            if m:
                _finalize_current()
                emoji, status, tid, raw_title = m.groups()
                base_title, heading_note = _strip_heading_note(raw_title)
                current = {
                    "id": tid,
                    "status": status,
                    "emoji": emoji,
                    "title": base_title,
                    "_heading_note": heading_note or None,
                    "file": filename,
                    "line": lineno,
                    "heading": line,
                }
                card_lines = [line]
                card_fences = [False]
                continue
        if current is not None:
            card_lines.append(line)
            card_fences.append(line_fenced)
    _finalize_current()
    return tasks

def collect_all_tasks(base_dir: Path) -> list[dict[str, object]]:
    all_tasks: list[dict[str, object]] = []
    for p in task_file_pair_for_dir(base_dir):
        if p.is_file():
            all_tasks.extend(parse_tasks_in_text(read_if_exists(p), p.name))
    return all_tasks

def compile_search_pattern(query: str) -> re.Pattern[str]:
    try:
        return re.compile(query, re.IGNORECASE | re.MULTILINE)
    except re.error:
        return re.compile(re.escape(query), re.IGNORECASE)

def task_matches_pattern(
    t: dict[str, object],
    pat: re.Pattern[str],
    base_dir: Path,
    project_label: str | None = None,
) -> bool:
    tid = str(t["id"])
    b_name = base_dir.resolve().name
    id_tokens = [tid, f"{b_name}:{tid}"]
    if project_label and project_label != b_name:
        id_tokens.append(f"{project_label}:{tid}")
    haystack = "\n".join([*id_tokens, str(t["title"]), str(t.get("section", ""))])
    return bool(pat.search(haystack))

def search_tasks(
    base_dir: Path,
    query: str,
    include_archive: bool = False,
    project_label: str | None = None,
) -> list[dict[str, object]]:
    pat = compile_search_pattern(query)
    pair = task_file_pair_for_dir(base_dir)
    paths = pair if include_archive else pair[:1]
    matches: list[dict[str, object]] = []
    for path in paths:
        if not path.is_file():
            continue
        for t in parse_tasks_in_text(read_if_exists(path), path.name):
            if task_matches_pattern(t, pat, base_dir, project_label=project_label):
                matches.append(t)
    return matches

def highest_ids_in_use(base_dir: Path) -> dict[str, int]:
    top: dict[str, int] = {}
    for path in task_file_pair_for_dir(base_dir):
        text = read_if_exists(path)
        if not text:
            continue
        in_fence = False
        for line in text.splitlines():
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            m = ANY_ID_RE.match(line)
            if m:
                ident = m.group(1)
                prefix, num = ident[0], int(ident[1:])
                top[prefix] = max(top.get(prefix, 0), num)
    return top

def next_free_id(base_dir: Path, prefix: str = "F") -> str:
    p = prefix.upper()
    if not re.fullmatch(r"[A-Za-z]", p):
        raise SystemExit(f"{prog_name()}: invalid ID prefix {prefix!r}; expected a single letter A-Z")
    top = highest_ids_in_use(base_dir)
    return f"{p}{top.get(p, 0) + 1}"

def resolve_last_task_id(
    base_dir: Path,
    filt: str | frozenset[str] | None = None,
    prefix: str | None = None,
    ready: bool = False,
    search: str | None = None,
    archive: bool = False,
    include_done: bool = False,
    task_ids: set[str] | None = None,
    project_label: str | None = None,
) -> str | None:
    status_set: frozenset[str] | None = None
    mode_archive = archive
    mode_all = include_done
    if isinstance(filt, (set, frozenset)):
        status_set = frozenset(s.strip().upper() for s in filt if s.strip())
    elif isinstance(filt, str) and filt.strip():
        mode = filt.strip().upper()
        if mode == "ARCHIVE":
            mode_archive = True
        elif mode == "ALL":
            mode_all = True
        elif mode not in VALID_STATUSES:
            raise SystemExit(
                f"{prog_name()}: unknown status or filter {filt!r}; expected {', '.join(VALID_STATUSES)}, or archive"
            )
        else:
            status_set = frozenset({mode})
    elif not mode_archive and not mode_all and prefix is None and not ready and search is None and not task_ids:
        status_set = frozenset({"NEW"})

    wanted_prefix = prefix.strip().upper() if prefix is not None else None
    search_pat = compile_search_pattern(search) if search is not None else None

    def _matches(t: dict[str, object]) -> bool:
        tid_up = str(t["id"]).upper()
        st_up = str(t["status"]).upper()
        if task_ids and tid_up not in task_ids:
            return False
        if status_set is not None and st_up not in status_set:
            return False
        if wanted_prefix is not None and not _task_matches_prefix(t, wanted_prefix):
            return False
        if ready and (st_up not in ACTIVE_STATUS_ORDER or st_up in SATISFIED_STATUSES or _is_task_blocked(base_dir, t)):
            return False
        if search_pat is not None and not task_matches_pattern(t, search_pat, base_dir, project_label=project_label):
            return False
        return True

    only_arch_statuses = bool(status_set and status_set <= {"DONE", "CANCELED"})
    has_arch_statuses = bool(status_set and (status_set & {"DONE", "CANCELED"}))

    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = todo_path.name, arch_path.name

    if mode_archive or only_arch_statuses:
        if not arch_path.is_file():
            return None
        arch_tasks = parse_tasks_in_text(read_if_exists(arch_path), arch_fname)
        for t in arch_tasks:
            if _matches(t):
                return str(t["id"]).upper()
        return None

    candidates: list[dict[str, object]] = []
    if todo_path.is_file():
        candidates.extend(parse_tasks_in_text(read_if_exists(todo_path), act_fname))
    if mode_all or has_arch_statuses:
        if arch_path.is_file():
            candidates.extend(parse_tasks_in_text(read_if_exists(arch_path), arch_fname))

    matching = [t for t in candidates if _matches(t)]
    if not matching:
        return None
    if status_set is not None and status_set <= {"WIP", "NEXT"}:
        return str(matching[0]["id"]).upper()
    if status_set is None and matching[0]["file"] == act_fname and str(matching[0]["status"]) in ("WIP", "NEXT"):
        return str(matching[0]["id"]).upper()
    if matching[0]["file"] == arch_fname:
        return str(matching[0]["id"]).upper()
    return str(matching[-1]["id"]).upper()

def _strip_heading_note(title: str) -> tuple[str, str | None]:
    m = re.match(r"^(.*?)\s+—\s+\*(.*)\*\s*$", title.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return title.strip(), None

def _task_prefix(task_id: str) -> str:
    return task_id.strip().upper().split(":")[-1][:1]

def _task_matches_prefix(task: dict[str, object], wanted_prefix: str) -> bool:
    raw_id = str(task.get("id") or task.get("ref") or "")
    return bool(raw_id) and _task_prefix(raw_id) == wanted_prefix.strip().upper()

SHELL_QUOTE_HINT = (
    "quote Markdown args with single quotes (-b '...') or a quoted heredoc (-b - <<'EOF') "
    "so the shell does not expand inline `...` or $VAR"
)
_BULLET_PREFIX_RE = re.compile(
    r"^(\s*(?:(?:>\s*)+(?:(?:[-*+]|\d+[.)])\s+(?:\[[ xX~]\]\s+)?)?|(?:[-*+]|\d+[.)])\s+(?:\[[ xX~]\]\s+)?|#{4,}\s+)?)(.*)$"
)
_EMPTY_PARENS_BRACKETS_RE = re.compile(r"(?:^|\s)(\(\)|\[\])(?=\s|$|[.,;:!?)\]])")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\S\s+[.,;:](?=\s|$)")
_SENTENCE_DOUBLE_SPACE_RE = re.compile(r"([.!?])  +(?=[A-Z0-9\"'`(\[])")
_NEW_BLOCK_ITEM_RE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)]|#+)\s+|>|---+\s*$)")


def _find_closing_backtick_run(text: str, start: int, tick_len: int) -> int | None:
    i = start
    n = len(text)
    while i < n:
        if text[i] != "`":
            i += 1
            continue
        c_start = i
        while i < n and text[i] == "`":
            i += 1
        if i - c_start == tick_len:
            return c_start
    return None


def _try_parse_escaped_single_tick_span(text: str, start: int) -> tuple[str, int] | None:
    n = len(text)
    j = start
    inner_parts: list[str] = []
    escaped_count = 0
    while j < n:
        ch = text[j]
        if ch == "\\":
            bs_start = j
            while j < n and text[j] == "\\":
                j += 1
            bs_count = j - bs_start
            if j < n and text[j] == "`":
                if bs_count % 2 == 1:
                    if bs_count > 1:
                        inner_parts.append("\\" * (bs_count - 1))
                    inner_parts.append("`")
                    escaped_count += 1
                    j += 1
                    continue
                inner_parts.append("\\" * bs_count)
                continue
            inner_parts.append("\\" * bs_count)
            continue
        if ch == "`":
            c_start = j
            while j < n and text[j] == "`":
                j += 1
            c_len = j - c_start
            if c_len == 1:
                if escaped_count >= 2 and escaped_count % 2 == 0:
                    inner = "".join(inner_parts)
                    if inner.startswith("`"):
                        inner = " " + inner
                    if inner.endswith("`"):
                        inner = inner + " "
                    return f"``{inner}``", j
                return None
            return None
        inner_parts.append(ch)
        j += 1
    return None


def _normalize_escaped_nested_backticks(text: str) -> str:
    if "\\`" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            bs_start = i
            while i < n and text[i] == "\\":
                i += 1
            bs_count = i - bs_start
            if i < n and text[i] == "`" and bs_count % 2 == 1:
                out.append(text[bs_start : i + 1])
                i += 1
                continue
            out.append(text[bs_start:i])
            continue
        if ch != "`":
            out.append(ch)
            i += 1
            continue
        run_start = i
        while i < n and text[i] == "`":
            i += 1
        tick_len = i - run_start
        if tick_len >= 2:
            close_idx = _find_closing_backtick_run(text, i, tick_len)
            if close_idx is not None:
                out.append(text[run_start : close_idx + tick_len])
                i = close_idx + tick_len
            else:
                out.append(text[run_start:i])
            continue
        parsed = _try_parse_escaped_single_tick_span(text, i)
        if parsed is not None:
            normalized_span, next_i = parsed
            out.append(normalized_span)
            i = next_i
            continue
        close_idx = _find_closing_backtick_run(text, i, 1)
        if close_idx is not None:
            out.append(text[run_start : close_idx + 1])
            i = close_idx + 1
        else:
            out.append("`")
    return "".join(out)


def _collapse_sentence_double_spaces_outside_code(text: str) -> str:
    if "  " not in text:
        return text
    spans: list[str] = []
    masked_parts: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] == "`":
            masked_parts.append(text[i : i + 2])
            i += 2
            continue
        if ch != "`":
            masked_parts.append(ch)
            i += 1
            continue
        run_start = i
        while i < n and text[i] == "`":
            i += 1
        tick_len = i - run_start
        close_idx = _find_closing_backtick_run(text, i, tick_len)
        if close_idx is not None and close_idx > i:
            span_idx = len(spans)
            spans.append(text[run_start : close_idx + tick_len])
            masked_parts.append(f"`\x00{span_idx}\x00`")
            i = close_idx + tick_len
        else:
            masked_parts.append(text[run_start:i])
    masked = "".join(masked_parts)
    collapsed = _SENTENCE_DOUBLE_SPACE_RE.sub(r"\1 ", masked)
    for idx, orig_span in enumerate(spans):
        collapsed = collapsed.replace(f"`\x00{idx}\x00`", orig_span, 1)
    return collapsed


def _normalize_prose_block(text: str, collapse_spaces: bool = True) -> str:
    res = _normalize_escaped_nested_backticks(text)
    if collapse_spaces:
        res = _collapse_sentence_double_spaces_outside_code(res)
    return res


def normalize_task_section_markdown(sec_lines: list[str]) -> list[str]:
    if not sec_lines:
        return []
    out: list[str] = [""] * len(sec_lines)
    in_fence = False
    para_indices: list[int] = []

    def _flush_para() -> None:
        if not para_indices:
            return
        joined = "\n".join(sec_lines[idx] for idx in para_indices)
        normalized = _normalize_prose_block(joined, collapse_spaces=True)
        for idx, nline in zip(para_indices, normalized.split("\n")):
            out[idx] = nline
        para_indices.clear()

    for idx, line in enumerate(sec_lines):
        stripped = line.lstrip()
        if stripped.startswith(FENCE):
            _flush_para()
            in_fence = not in_fence
            out[idx] = line
            continue
        if in_fence:
            out[idx] = line
            continue
        if idx == 0 and line.startswith(("# ", "### ")):
            _flush_para()
            m = HEADING_RE.match(line)
            if m:
                raw_title = m.group(4)
                base_title, note_text = _strip_heading_note(raw_title)
                norm_base = _normalize_prose_block(base_title, collapse_spaces=True)
                prefix = line[: m.start(4)]
                if note_text is not None:
                    norm_note = _normalize_prose_block(note_text, collapse_spaces=True)
                    out[idx] = f"{prefix}{norm_base} — *{norm_note}*"
                else:
                    out[idx] = f"{prefix}{norm_base}"
            else:
                out[idx] = _normalize_prose_block(line, collapse_spaces=True)
            continue
        if not stripped:
            _flush_para()
            out[idx] = line
            continue
        if stripped.startswith("|"):
            _flush_para()
            out[idx] = _normalize_prose_block(line, collapse_spaces=False)
            continue
        if _SINGLE_LINE_BLOCK_RE.match(line):
            _flush_para()
            out[idx] = _normalize_prose_block(line, collapse_spaces=True)
            continue
        if _NEW_BLOCK_ITEM_RE.match(line):
            _flush_para()
        para_indices.append(idx)

    _flush_para()

    if in_fence:
        trailing_blanks: list[str] = []
        while out and not out[-1].strip():
            trailing_blanks.append(out.pop())
        out.append(FENCE)
        out.extend(reversed(trailing_blanks))

    return out


_EMPTY_CODE_SPAN_ERR = f"empty inline code span ({chr(96) * 2}) (possible swallowed shell expansion)"
_UNPAIRED_BACKTICK_ERR = "unpaired inline backtick (`) (possible swallowed shell expansion)"


def _mask_section_inline_code(
    non_fence_lines: list[tuple[int, int, str]],
) -> tuple[dict[int, str], list[tuple[int, str]]]:
    masked_by_offset: dict[int, list[str]] = {off: [] for off, _, _ in non_fence_lines}
    errors: list[tuple[int, str]] = []
    open_tick_len, open_lineno, open_offset, span_chars = 0, 1, 0, 0

    for offset, lineno, text in non_fence_lines:
        out = masked_by_offset[offset]
        i, n = 0, len(text)
        if open_tick_len > 0 and (not text.strip() or bool(_NEW_BLOCK_ITEM_RE.match(text))):
            errors.append((open_lineno, _EMPTY_CODE_SPAN_ERR if (open_tick_len == 2 and span_chars <= 1) else _UNPAIRED_BACKTICK_ERR))
            open_tick_len = span_chars = 0
        while i < n:
            ch = text[i]
            if open_tick_len == 0:
                if ch == "\\" and i + 1 < n and text[i + 1] == "`":
                    out.append("``")
                    i += 2
                    continue
                if ch != "`":
                    out.append(ch)
                    i += 1
                    continue
                run_start = i
                while i < n and text[i] == "`":
                    i += 1
                tick_len = i - run_start
                if tick_len == 2 and (i >= n or not text[i].isalnum()):
                    rem_parts = [text[i:]]
                    if offset > 0 and not _SINGLE_LINE_BLOCK_RE.match(text):
                        for next_off, _, next_text in non_fence_lines:
                            if next_off <= offset:
                                continue
                            if not next_text.strip() or _NEW_BLOCK_ITEM_RE.match(next_text) or next_text.lstrip().startswith("|"):
                                break
                            rem_parts.append(next_text)
                    if not re.search(r"(?<!`)``(?!`)", "\n".join(rem_parts)):
                        errors.append((lineno, _EMPTY_CODE_SPAN_ERR))
                        continue
                open_tick_len, open_lineno, open_offset, span_chars = tick_len, lineno, offset, 0
                out.append("`CODE`")
            elif ch == "`":
                c_start = i
                while i < n and text[i] == "`":
                    i += 1
                c_len = i - c_start
                if c_len == open_tick_len:
                    if span_chars == 0 and offset == open_offset:
                        errors.append((open_lineno, _EMPTY_CODE_SPAN_ERR))
                    open_tick_len = span_chars = 0
                else:
                    span_chars += c_len
            else:
                span_chars += 1
                i += 1
        if open_tick_len > 0 and (offset == 0 or _SINGLE_LINE_BLOCK_RE.match(text)):
            errors.append((open_lineno, _EMPTY_CODE_SPAN_ERR if (open_tick_len == 2 and span_chars == 0) else _UNPAIRED_BACKTICK_ERR))
            open_tick_len = span_chars = 0
        elif open_tick_len > 0:
            span_chars += 1

    if open_tick_len > 0:
        errors.append((open_lineno, _EMPTY_CODE_SPAN_ERR if (open_tick_len == 2 and span_chars <= 1) else _UNPAIRED_BACKTICK_ERR))
    return {off: "".join(chars) for off, chars in masked_by_offset.items()}, errors


def validate_task_section_markdown(
    sec_lines: list[str],
    tid: str,
    fname: str = "TODO.md",
    start_lineno: int = 1,
) -> list[str]:
    errors: list[str] = []
    in_fence = False
    fence_open_lineno = start_lineno
    non_fence_lines: list[tuple[int, int, str]] = []

    for offset, line in enumerate(sec_lines):
        lineno = start_lineno + offset
        stripped = line.lstrip()
        if stripped.startswith(FENCE):
            if not in_fence:
                in_fence = True
                fence_open_lineno = lineno
            else:
                in_fence = False
            continue
        if in_fence:
            continue
        if offset == 0 and line.startswith(("# ", "### ")):
            m = HEADING_RE.match(line)
            if m:
                raw_title = m.group(4)
                base_title, note_text = _strip_heading_note(raw_title)
                check_text = base_title if note_text is None else f"{base_title} — {note_text}"
            else:
                check_text = line
        else:
            if offset > 0:
                hm = _BODY_FORBIDDEN_HEADING_RE.match(line)
                if hm:
                    errors.append(f"{fname}:{lineno}: task {tid} has disallowed '{hm.group(1)}' heading in task body (use '####' or deeper for body subheadings): {line.strip()}")
                    continue
            check_text = line
        non_fence_lines.append((offset, lineno, check_text))

    if in_fence:
        errors.append(
            f"{fname}:{fence_open_lineno}: task {tid} has an unclosed fenced code block ({FENCE}); "
            f"{SHELL_QUOTE_HINT}"
        )

    masked_map, code_errors = _mask_section_inline_code(non_fence_lines)
    err_lines: set[int] = set()
    for err_lineno, code_err in code_errors:
        errors.append(f"{fname}:{err_lineno}: task {tid} has {code_err}; {SHELL_QUOTE_HINT}")
        err_lines.add(err_lineno)

    for offset, lineno, orig_text in non_fence_lines:
        if lineno in err_lines:
            continue
        loc = f"{fname}:{lineno}"
        stripped = orig_text.lstrip()
        if stripped.startswith("|"):
            continue
        masked = masked_map.get(offset, "")
        pm = _EMPTY_PARENS_BRACKETS_RE.search(masked)
        if pm:
            tok = pm.group(1)
            errors.append(
                f"{loc}: task {tid} has empty '{tok}' outside inline code "
                f"(possible swallowed shell expansion); {SHELL_QUOTE_HINT}"
            )
            continue

        if offset == 0:
            prose = masked
        else:
            bm = _BULLET_PREFIX_RE.match(masked)
            prose = bm.group(2) if bm else masked

        prose_core = prose.strip()
        if not prose_core:
            continue

        if "  " in prose_core:
            errors.append(
                f"{loc}: task {tid} has consecutive spaces in prose outside inline code "
                f"(possible swallowed shell expansion); {SHELL_QUOTE_HINT}"
            )
            continue

        if _SPACE_BEFORE_PUNCT_RE.search(prose_core):
            errors.append(
                f"{loc}: task {tid} has space before punctuation outside inline code "
                f"(possible swallowed shell expansion); {SHELL_QUOTE_HINT}"
            )
            continue

    return errors


@_discovery_scoped
def validate_all(
    base_dir: Path,
    explicit_dir: str | None = None,
) -> tuple[list[str], int]:
    errors: list[str] = []
    seen_ids: dict[str, str] = {}
    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    act_fname, arch_fname = todo_path.name, arch_path.name
    has_archive = arch_path.is_file()
    for p in (todo_path, arch_path):
        if not p.is_file():
            continue
        fname = p.name
        text = read_if_exists(p)
        in_fence = False
        seen_valid_task = False
        for lineno, line in enumerate(text.splitlines(), start=1):
            if line.lstrip().startswith(FENCE):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            m = HEADING_RE.match(line)
            if m:
                seen_valid_task = True
                emoji, status, tid, raw_title = m.groups()
                base_title, heading_note = _strip_heading_note(raw_title)
                norm_emoji = "⏸️" if emoji.startswith("⏸") else emoji
                if VALID_STATUSES.get(status) != norm_emoji:
                    errors.append(f"{fname}:{lineno}: mismatched emoji {emoji} for status [{status}]")
                if base_title.endswith(",") or base_title.count("(") != base_title.count(")"):
                    errors.append(f"{fname}:{lineno}: truncated/malformed task heading title: {raw_title!r}")
                loc = f"{fname}:{lineno}"
                if tid in seen_ids:
                    errors.append(f"{loc}: duplicate task ID {tid} (first seen at {seen_ids[tid]})")
                else:
                    seen_ids[tid] = loc
                if fname == act_fname and status in ("DONE", "CANCELED"):
                    errors.append(f"{loc}: {status} task {tid} should be moved to {arch_fname}")
                if fname == act_fname and status not in ("DONE", "CANCELED"):
                    if heading_note and STALE_COMPLETION_NOTE_RE.match(heading_note):
                        errors.append(
                            f"{loc}: active task {tid} [{status}] retains completion date note "
                            f"'— *{heading_note}*' (move it back to {arch_fname} or clear the stale note)"
                        )
                if fname == arch_fname and status not in ("DONE", "CANCELED"):
                    errors.append(f"{loc}: non-archived status [{status}] on task {tid} in {arch_fname}")
                continue
            if not seen_valid_task and line.lstrip().startswith("#"):
                errors.append(f"{fname}:{lineno}: invalid task heading format: {line}")

    for fpath in (todo_path, arch_path):
        if not fpath.is_file():
            continue
        fname = fpath.name
        for t in parse_tasks_in_text(read_if_exists(fpath), fname):
            tid = str(t["id"]).upper()
            t_status = str(t["status"]).upper()
            lineno = int(t["line"])
            sec = str(t["section"])
            in_body_fence = False
            for offset, sline in enumerate(sec.splitlines()):
                if sline.lstrip().startswith(FENCE):
                    in_body_fence = not in_body_fence
                    continue
                if in_body_fence:
                    continue
                if ROLE_LINE_RE.match(sline):
                    errors.append(
                        f"{fname}:{lineno + offset}: task {tid} has an in-body 'Role:' line "
                        "(remove it; task prefixes and statuses are managed via headings)"
                    )
                elif TARGET_FILES_LINE_RE.match(sline):
                    errors.append(
                        f"{fname}:{lineno + offset}: task {tid} has an in-body 'Target files:' line "
                        "(remove it)"
                    )
                elif offset > 0 and fname == act_fname and t_status not in ("DONE", "CANCELED"):
                    nm = NOTE_META_LINE_RE.match(sline)
                    meta_note = nm.group(1).strip() if nm else ""
                    if meta_note and STALE_COMPLETION_NOTE_RE.match(meta_note):
                        errors.append(f"{fname}:{lineno + offset}: active task {tid} [{t_status}] retains completion date note '> - **Note:** {meta_note}' (move it back to {arch_fname} or clear the stale note)")
            errors.extend(validate_task_section_markdown(sec.splitlines(), tid=tid, fname=fname, start_lineno=lineno))

    ws_root = _workspace_root_cached(base_dir, explicit_dir=explicit_dir)
    is_orchestrator = has_todo_projects_config(base_dir, explicit_dir=explicit_dir)
    local_ids = set(seen_ids.keys())
    shared = _ACTIVE_DISCOVERY
    task_cache: dict[Path, dict[str, dict[str, object]]] = (
        shared.task_maps if shared is not None else {}
    )

    def _proj_task_ids(proj_dir: Path) -> dict[str, dict[str, object]]:
        p_res = proj_dir.resolve()
        if p_res not in task_cache:
            mapping: dict[str, dict[str, object]] = {}
            if is_todo_project(p_res):
                for pt in collect_all_tasks(p_res):
                    mapping[str(pt["id"]).upper()] = pt
            task_cache[p_res] = mapping
        return task_cache[p_res]
    if todo_path.is_file():
        for t in parse_tasks_in_text(read_if_exists(todo_path), act_fname):
            tid = str(t["id"]).upper()
            lineno = int(t["line"])
            sec = str(t["section"])
            clauses, syntax_errs = parse_dependency_clauses(sec)
            for serr in syntax_errs:
                errors.append(f"{act_fname}:{lineno}: task {tid} has dependency syntax error: {serr}")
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
                                errors.append(f"{act_fname}:{lineno}: task {tid} has invalid dependency reference {ref!r}")
                                continue
                            if not is_orchestrator:
                                errors.append(
                                    f"{act_fname}:{lineno}: task {tid} has cross-project dependency {ref!r} in a "
                                    "non-orchestrator repository (keep cross-project dependencies in the "
                                    "workspace orchestrator repository with .todo_projects)"
                                )
                                continue
                            ext_dir = lookup_external_alias(base_dir, ws_root, proj_name)
                            target_dir = canonical_project_target(ext_dir) if ext_dir is not None else None
                            if target_dir is None or not is_todo_project(target_dir):
                                errors.append(f"{act_fname}:{lineno}: task {tid} depends on unknown project in {ref!r}")
                                continue
                            if target_tid not in _proj_task_ids(target_dir):
                                errors.append(f"{act_fname}:{lineno}: task {tid} depends on missing task {ref!r}")
                            elif target_dir == base_dir.resolve() and target_tid == tid:
                                errors.append(f"{act_fname}:{lineno}: task {tid} cannot depend on itself")
                        elif re.fullmatch(r"[A-Za-z]\d+", ref):
                            target_tid = ref.upper()
                            if target_tid == tid:
                                errors.append(f"{act_fname}:{lineno}: task {tid} cannot depend on itself")
                            elif target_tid not in local_ids:
                                errors.append(f"{act_fname}:{lineno}: task {tid} depends on missing task {ref!r}")
                        else:
                            errors.append(f"{act_fname}:{lineno}: task {tid} has invalid dependency reference {ref!r}")
            if is_orchestrator:
                b_res_val = base_dir.resolve()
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
                                    f"{act_fname}:{lineno}: task {tid} has non-D* orchestrator coordination task "
                                    f"{left_ref} before child task {right_ref} in '->' sequence "
                                    "(child repositories must not be blocked by parent coordination tasks)"
                                )
                                break
            if clauses:
                dag = build_dependency_dag(base_dir, base_dir, tid, explicit_dir=explicit_dir, stop_at_done=False)
                if dag["cycle"]:
                    errors.append(f"{act_fname}:{lineno}: task {tid} has dependency cycle: {' -> '.join(dag['cycle'])}")

    return errors, len(seen_ids)
