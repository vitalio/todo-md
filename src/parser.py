from __future__ import annotations

_DEP_KEY_PAT = r"(?:\*\*Depends on:\*\*|\*\*Depends on\*\*:|Depends on:)"
EMPTY_DEPENDS_LINE_RE = re.compile(rf"^\s*(?:>\s*)?[-*]\s*{_DEP_KEY_PAT}\s*$", re.IGNORECASE)
NOTE_META_LINE_RE = re.compile(r"^\s*>\s*[-*]\s*(?:\*\*Note:\*\*|\*\*Note\*\*:|Note:)\s*(.*?)\s*$", re.IGNORECASE)
META_BLOCKQUOTE_LINE_RE = re.compile(r"^\s*>\s*[-*](?:\s|$)")
HR_DIVIDER_RE = re.compile(r"^\s*---+\s*$")
_BODY_FORBIDDEN_HEADING_RE = re.compile(r"^\s*(#{1,3})(?!#)(?:\s|$|(?=[^\x00-\x7f]|`?\[))")
_SINGLE_LINE_BLOCK_RE = re.compile(r"^\s*(?:#+(?:\s|$)|>|---+\s*$)")
_COMPACT_NOTE_AND_DEPS_RE = re.compile(
    r"^(.*)\s+—\s+\*((?:\\.|[^*\\])+)\*(?:\s+·\s+depends:(.*))?$",
    re.IGNORECASE,
)
_COMPACT_RIGHTMOST_DEPENDS_RE = re.compile(
    r"^(?:(.*\s)|())·\s+depends:(.*)$",
    re.IGNORECASE,
)
_ESCAPED_TITLE_DEP_RE = re.compile(r"(\\*)·(?=\s+depends:)", re.IGNORECASE)
_ESCAPED_TITLE_EMDASH_STAR_RE = re.compile(r"—(\s+)(\\*)\*")
_ESCAPED_NOTE_BS_RE = re.compile(r"(\\+)(\*?)")
_ESCAPE_NOTE_SEQ_RE = re.compile(r"(\\*)\*|(\\+)")


def _map_outside_inline_code(text: str, prose_fn, code_fn=None) -> str:
    if "`" not in text:
        return prose_fn(text, 0)
    out: list[str] = []
    prose_start = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            bs_start = i
            while i < n and text[i] == "\\":
                i += 1
            if i < n and text[i] == "`" and (i - bs_start) % 2 == 1:
                i += 1
            continue
        if ch != "`":
            i += 1
            continue
        run_start = i
        while i < n and text[i] == "`":
            i += 1
        tick_len = i - run_start
        close_idx = _find_closing_backtick_run(text, i, tick_len)
        if close_idx is None:
            continue
        if run_start > prose_start:
            out.append(prose_fn(text[prose_start:run_start], prose_start))
        span_end = close_idx + tick_len
        span = text[run_start:span_end]
        out.append(code_fn(span) if code_fn is not None else span)
        i = prose_start = span_end
    if prose_start < n:
        out.append(prose_fn(text[prose_start:n], prose_start))
    return "".join(out)


def _mask_inline_code_same_length(text: str) -> str:
    return _map_outside_inline_code(
        text,
        lambda seg, _: seg,
        code_fn=lambda span: "`" + "C" * max(0, len(span) - 2) + ("`" if len(span) >= 2 else ""),
    )


def _at_seg_word_start(s: str, seg_start: int, pos: int) -> bool:
    return (seg_start == 0 and pos == 0) or (pos > 0 and s[pos - 1].isspace())


def _unescape_compact_title(raw_title: str) -> str:
    if "\\" not in raw_title:
        return raw_title

    def _xf(seg: str, seg_start: int) -> str:
        s1 = _ESCAPED_TITLE_DEP_RE.sub(
            lambda m: ("\\" * (len(m.group(1)) // 2) + "·") if (m.group(1) and _at_seg_word_start(seg, seg_start, m.start())) else m.group(0),
            seg,
        )
        return _ESCAPED_TITLE_EMDASH_STAR_RE.sub(
            lambda m: ("—" + m.group(1) + "\\" * (len(m.group(2)) // 2) + "*") if (m.group(2) and _at_seg_word_start(s1, seg_start, m.start())) else m.group(0),
            s1,
        )

    return _map_outside_inline_code(raw_title, _xf)


def _unescape_compact_note(raw_note: str) -> str:
    if "\\" not in raw_note:
        return raw_note
    n_full = len(raw_note)

    def _xf(seg: str, seg_start: int) -> str:
        def _rep(m: re.Match[str]) -> str:
            bs, star = m.group(1), m.group(2)
            if star:
                return ("\\" * (len(bs) - 1) + "*") if len(bs) % 2 == 1 else m.group(0)
            if seg_start + m.end() == n_full and len(bs) % 2 == 0:
                return "\\" * (len(bs) // 2)
            return m.group(0)

        return _ESCAPED_NOTE_BS_RE.sub(_rep, seg)

    return _map_outside_inline_code(raw_note, _xf)


def _split_compact_tail_parts(raw_tail: str) -> tuple[str, str, str | None, bool, str]:
    s = raw_tail.strip()
    masked = _mask_inline_code_same_length(s)
    m_nd = _COMPACT_NOTE_AND_DEPS_RE.match(masked)
    if m_nd:
        raw_note = s[m_nd.start(2) : m_nd.end(2)]
        dep_tail_masked = masked[m_nd.start(3) :].strip() if m_nd.group(3) is not None else ""
        if raw_note == raw_note.strip() and not _COMPACT_RIGHTMOST_DEPENDS_RE.match(dep_tail_masked):
            head_without_depends = s[: m_nd.end(2) + 1].rstrip()
            base_title = _unescape_compact_title(s[: m_nd.end(1)].strip())
            note_val = _unescape_compact_note(raw_note).strip() or None
            if m_nd.group(3) is not None:
                return head_without_depends, base_title, note_val, True, s[m_nd.start(3) :].strip()
            return head_without_depends, base_title, note_val, False, ""
    m_dep = _COMPACT_RIGHTMOST_DEPENDS_RE.match(masked)
    if m_dep:
        prefix_end = m_dep.end(1) if m_dep.group(1) is not None else 0
        head_without_depends = s[:prefix_end].rstrip()
        return head_without_depends, _unescape_compact_title(head_without_depends), None, True, s[m_dep.start(3) :].strip()
    return s, _unescape_compact_title(s), None, False, ""


def _split_compact_archive_tail(raw_tail: str) -> tuple[str, str | None, bool, str]:
    _, base_title, note_val, has_depends, depends_raw = _split_compact_tail_parts(raw_tail)
    return base_title, note_val, has_depends, depends_raw


def _has_unclosed_compact_note(masked_head: str) -> bool:
    matches = list(re.finditer(r"(?:^|\s)—\s+(\*+)", masked_head))
    if not matches:
        return False
    open_stars = len(matches[-1].group(1))
    rest_unesc = re.sub(r"\\.", "XX", masked_head[matches[-1].end(1) :])
    if not rest_unesc:
        return False
    if open_stars == 1 and (rest_unesc[0].isspace() or bool(re.match(r"^(?:\.[A-Za-z0-9_-]+|_[A-Za-z0-9_.-]+|/\S*)", rest_unesc))):
        return False
    return ("*" * open_stars) not in rest_unesc


def _line_depends_spec(line: str) -> tuple[bool, str]:
    if EMPTY_DEPENDS_LINE_RE.match(line):
        return True, ""
    m = DEPENDS_LINE_RE.match(line)
    if m:
        return True, m.group(1)
    cm = COMPACT_ARCHIVE_LINE_RE.match(line)
    if cm:
        _, _, has_dep, dep_raw = _split_compact_archive_tail(cm.group(4))
        if has_dep:
            return True, dep_raw
    return False, ""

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

def _iter_section_depends_specs(section_text: str) -> list[str]:
    specs: list[str] = []
    in_fence = False
    for line in section_text.splitlines():
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if not in_fence:
            has_dep, raw_spec = _line_depends_spec(line)
            if has_dep:
                specs.append(_unwrap_single_code_span(raw_spec))
    return specs

def parse_dependency_clauses(section_text: str) -> tuple[list[list[list[str]]], list[str]]:
    clauses: list[list[list[str]]] = []
    errors: list[str] = []
    for spec in _iter_section_depends_specs(section_text):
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
    for spec in _iter_section_depends_specs(section_text):
        if not spec:
            continue
        for sub_clause in re.split(r"[,;\r\n]+", spec):
            for raw_stage in _unwrap_single_code_span(sub_clause).split("->"):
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
    allow_compact = _is_archive_filename(filename)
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
                    "id": tid, "status": status, "emoji": emoji, "title": base_title,
                    "_heading_note": heading_note or None, "file": filename, "line": lineno, "heading": line,
                }
                card_lines = [line]
                card_fences = [False]
                continue
            if allow_compact:
                cm = COMPACT_ARCHIVE_LINE_RE.match(line)
                if cm:
                    _finalize_current()
                    emoji, status, tid, raw_tail = cm.groups()
                    base_title, note_val, _, _ = _split_compact_archive_tail(raw_tail)
                    clean_line = line.rstrip()
                    tasks.append({
                        "id": tid, "status": status, "emoji": emoji, "title": base_title,
                        "note": note_val, "metadata": "", "body": "",
                        "file": filename, "line": lineno, "heading": clean_line, "section": clean_line,
                    })
                    continue
            if HR_DIVIDER_RE.match(line) or is_malformed_task_heading_candidate(
                line,
                allow_compact=allow_compact,
                at_top_level=(current is None),
            ):
                _finalize_current()
                continue
        if current is not None:
            card_lines.append(line)
            card_fences.append(line_fenced)
    _finalize_current()
    return tasks


def parse_task_file(path: Path) -> list[dict[str, object]]:
    cache = _ACTIVE_DISCOVERY
    if cache is None:
        if not path.is_file():
            return []
        return parse_tasks_in_text(read_if_exists(path), path.name)
    p_res = path.resolve()
    key = (p_res, path.name)
    cached = cache.file_tasks.get(key)
    if cached is None:
        cached = parse_tasks_in_text(read_if_exists(p_res), path.name) if p_res.is_file() else []
        cache.file_tasks[key] = cached
    return [dict(t) for t in cached]


def collect_all_tasks(base_dir: Path) -> list[dict[str, object]]:
    all_tasks: list[dict[str, object]] = []
    for p in task_file_pair_for_dir(base_dir):
        if p.is_file():
            all_tasks.extend(parse_task_file(p))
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
    parts = [*id_tokens, str(t["title"])]
    note = t.get("note")
    if note:
        parts.append(str(note))
    parts.append(str(t.get("section", "")))
    haystack = "\n".join(parts)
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
        for t in parse_task_file(path):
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

    def _stash(span: str) -> str:
        spans.append(span)
        return f"`\x00{len(spans) - 1}\x00`"

    masked = _map_outside_inline_code(text, lambda seg, _: seg, code_fn=_stash)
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
        if open_tick_len > 0 and (offset <= 0 or _SINGLE_LINE_BLOCK_RE.match(text)):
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

    if len(sec_lines) == 1 and COMPACT_ARCHIVE_LINE_RE.match(sec_lines[0]):
        cm = COMPACT_ARCHIVE_LINE_RE.match(sec_lines[0])
        assert cm is not None
        base_title, note_text, has_depends, depends_raw = _split_compact_archive_tail(cm.group(4))
        non_fence_lines.append((0, start_lineno, base_title))
        if note_text is not None:
            non_fence_lines.append((-1, start_lineno, note_text))
        if has_depends and depends_raw:
            non_fence_lines.append((-2, start_lineno, depends_raw))
    else:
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
                        errors.append(
                            f"{fname}:{lineno}: task {tid} has disallowed '{hm.group(1)}' heading in task body "
                            f"(use '####' or deeper for body subheadings): {line.strip()}"
                        )
                        continue
                    if HR_DIVIDER_RE.match(line):
                        errors.append(
                            f"{fname}:{lineno}: task {tid} has disallowed '{line.strip()}' card divider in task body "
                            f"('---' terminates task cards; wrap literal dividers in a fenced code block): {line.strip()}"
                        )
                        continue
                    cm_body = COMPACT_ARCHIVE_LINE_RE.match(line)
                    if cm_body:
                        errors.append(
                            f"{fname}:{lineno}: task {tid} has disallowed compact task entry {cm_body.group(3)} in task body "
                            f"('- <emoji> [<STATUS>] <ID>: <title>' terminates archive cards; wrap examples in a fenced code block): {line.strip()}"
                        )
                        continue
                    if stripped.startswith("-") and is_malformed_task_heading_candidate(
                        line, allow_compact=True, at_top_level=False
                    ):
                        errors.append(
                            f"{fname}:{lineno}: task {tid} has disallowed archive-heading bullet in task body "
                            f"('- <emoji> [<STATUS>] ...' terminates archive cards; wrap examples in a fenced code block): {line.strip()}"
                        )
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
        if offset == -2 or lineno in err_lines:
            continue
        loc = f"{fname}:{lineno}"
        if orig_text.lstrip().startswith("|"):
            continue
        masked = masked_map.get(offset, "")
        pm = _EMPTY_PARENS_BRACKETS_RE.search(masked)
        if pm:
            errors.append(
                f"{loc}: task {tid} has empty '{pm.group(1)}' outside inline code "
                f"(possible swallowed shell expansion); {SHELL_QUOTE_HINT}"
            )
            continue
        if offset <= 0:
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

    return list(dict.fromkeys(errors))


_HEADING_DIAG_EB_RE = re.compile(
    rf"^(?:(?P<known_emoji>{STATUS_EMOJI_PAT})(?P<ws_emoji>\s*)"
    rf"|(?P<unknown_emoji>[^\x00-\x7f]+)(?P<ws_unknown>\s*)"
    rf"|())"
    rf"(?P<status_tok>`?\[(?P<status>[^\]\r\n]*)\]`?)"
    rf"(?:(?P<ws_status>\s*)(?P<tail>.*))?\Z"
)


def _example_task_id_from_token(tok: str) -> str:
    m_ex = re.match(r"^([A-Za-z])(\d+)", tok)
    if m_ex:
        return f"{m_ex.group(1).upper()}{m_ex.group(2)}"
    m_num = re.search(r"\d+", tok)
    return f"F{m_num.group(0)}" if m_num else "F1"


def diagnose_malformed_task_heading(
    line: str,
    fname: str,
    lineno: int,
    *,
    is_archive: bool = False,
) -> str:
    loc = f"{fname}:{lineno}"
    raw_rstrip = line.rstrip("\r\n")
    stripped = raw_rstrip.lstrip()
    lead_ws = raw_rstrip[: len(raw_rstrip) - len(stripped)]
    has_indent = bool(lead_ws)
    display_line = raw_rstrip if has_indent else raw_rstrip.strip()
    is_bullet = stripped.startswith("-")
    if is_bullet and not is_archive:
        mb_act = _TOP_ARCHIVE_LINE_CAND_RE.match(raw_rstrip)
        rest_act = mb_act.group(2) if mb_act else ""
        m_act_eb = _HEADING_DIAG_EB_RE.match(rest_act)
        ind_note_act = f" and leading indentation ({lead_ws!r})" if has_indent else ""
        if m_act_eb:
            act_tail = (m_act_eb.group("tail") or "").strip()
            if ":" in act_tail:
                id_cand_act = act_tail.split(":", 1)[0].strip()
                if id_cand_act and not re.fullmatch(r"[A-Z]\d+", id_cand_act):
                    ex_act = _example_task_id_from_token(id_cand_act)
                    return (
                        f"{loc}: invalid task heading format: compact single-line entry and unsupported task ID "
                        f"{id_cand_act!r}{ind_note_act} in {fname} (expected '### <emoji> [<STATUS>] <ID>: <title>' "
                        f"with <ID> matching <A-Z><number>, e.g. {ex_act}): {display_line}"
                    )
        return (
            f"{loc}: invalid task heading format: compact single-line task entry{ind_note_act} is not allowed in {fname} "
            f"(use '### <emoji> [<STATUS>] <ID>: <title>' with <ID> matching <A-Z><number>): {display_line}"
        )

    if is_bullet:
        mb = _TOP_ARCHIVE_LINE_CAND_RE.match(raw_rstrip)
        lead_tok = "-"
        actual_prefix = "-"
        lead_gap = (mb.group(1) or "") if mb else ""
        rest = (mb.group(2) or "").strip() if mb else ""
    else:
        mh = _TOP_HEADING_PREFIX_RE.match(raw_rstrip)
        hashes = mh.group(1) if mh else "###"
        actual_prefix = hashes
        lead_gap = (mh.group(2) or "") if mh else " "
        rest = (mh.group(3) or "").strip() if mh else ""
        if hashes not in ("#", "###"):
            ind_note_h = f" and leading indentation ({lead_ws!r})" if has_indent else ""
            return (
                f"{loc}: invalid task heading format: unsupported '{hashes}' heading level{ind_note_h} "
                f"(expected '### <emoji> [<STATUS>] <ID>: <title>' with <ID> matching <A-Z><number>): {display_line}"
            )
        lead_tok = "###"

    if not rest:
        if has_indent:
            return (
                f"{loc}: invalid task heading format: leading indentation ({lead_ws!r}) before '{actual_prefix}' "
                f"(task headings must start at column 0; expected '{lead_tok} <emoji> [<STATUS>] <ID>: <title>' "
                f"with <ID> matching <A-Z><number>): {display_line}"
            )
        return (
            f"{loc}: invalid task heading format "
            f"(expected '{lead_tok} <emoji> [<STATUS>] <ID>: <title>' with <ID> matching <A-Z><number>): {display_line}"
        )

    m_eb = _HEADING_DIAG_EB_RE.match(rest)
    if m_eb:
        known_emoji = m_eb.group("known_emoji")
        ws_emoji = m_eb.group("ws_emoji") or ""
        unknown_emoji = m_eb.group("unknown_emoji")
        ws_unknown = m_eb.group("ws_unknown") or ""
        raw_status = m_eb.group("status") or ""
        ws_status = m_eb.group("ws_status") or ""
        raw_tail = m_eb.group("tail") or ""
        tail = raw_tail.strip()
        st_clean = raw_status.strip()
        st_up = st_clean.upper()
        if st_up not in VALID_STATUSES:
            return (
                f"{loc}: invalid task heading format: unknown status [{st_clean}] "
                f"(expected one of {', '.join(VALID_STATUSES)}): {display_line}"
            )
        if st_clean != st_up:
            return (
                f"{loc}: invalid task heading format: status [{st_clean}] must be uppercase [{st_up}]: {display_line}"
            )
        if raw_status != st_clean:
            return (
                f"{loc}: invalid task heading format: unexpected whitespace inside [{raw_status}] "
                f"(expected [{st_up}]): {display_line}"
            )
        exp_emoji = VALID_STATUSES[st_up]
        if unknown_emoji:
            ws_u_note = f" and missing space between {unknown_emoji} and [{st_up}]" if not ws_unknown else ""
            return (
                f"{loc}: invalid task heading format: invalid status emoji {unknown_emoji} for [{st_up}]{ws_u_note} "
                f"(expected {exp_emoji}): {display_line}"
            )
        if not known_emoji:
            return (
                f"{loc}: invalid task heading format: missing status emoji {exp_emoji} before [{st_up}] "
                f"(expected '{lead_tok} {exp_emoji} [{st_up}] <ID>: <title>'): {display_line}"
            )
        norm_em = "⏸️" if known_emoji.startswith("⏸") else known_emoji
        emoji_msg = (
            f"mismatched emoji {known_emoji} for status [{st_up}] (expected {exp_emoji})"
            if norm_em != exp_emoji
            else ""
        )
        ws_issues: list[str] = []
        if has_indent:
            ws_issues.append(
                f"leading indentation ({lead_ws!r}) before '{actual_prefix}' (task headings must start at column 0)"
            )
        if not lead_gap:
            ws_issues.append(f"missing space after '{actual_prefix}'")
        needs_ws_after_status = bool(tail) and not tail.startswith(":") and not ws_status
        if not ws_emoji and needs_ws_after_status:
            ws_issues.append(f"missing space between {known_emoji} and [{st_up}] and after [{st_up}]")
        elif not ws_emoji:
            ws_issues.append(f"missing space between {known_emoji} and [{st_up}]")
        elif needs_ws_after_status:
            ws_issues.append(f"missing space after [{st_up}]")
        extra_parts = [*ws_issues, *([emoji_msg] if emoji_msg else [])]
        extra_note = (" and " + " and ".join(extra_parts)) if extra_parts else ""

        if not tail:
            return (
                f"{loc}: invalid task heading format: missing '<ID>: <title>' after [{st_up}]{extra_note} "
                f"(expected <A-Z><number>: <title>, e.g. F1: Task title): {display_line}"
            )
        if ":" in tail:
            id_part, title_part = tail.split(":", 1)
            id_cand = id_part.strip()
            title_cand = title_part.strip()
            if not id_cand:
                return (
                    f"{loc}: invalid task heading format: missing task ID before ':'{extra_note} "
                    f"(expected <A-Z><number>, e.g. F1): {display_line}"
                )
            if not re.fullmatch(r"[A-Z]\d+", id_cand):
                ex_id = _example_task_id_from_token(id_cand)
                return (
                    f"{loc}: invalid task heading format: unsupported task ID {id_cand!r}{extra_note} "
                    f"(expected <A-Z><number>, e.g. {ex_id}): {display_line}"
                )
            if not title_cand:
                return (
                    f"{loc}: invalid task heading format: missing ': <title>' after task ID {id_cand}{extra_note} "
                    f"(expected '{id_cand}: <title>'): {display_line}"
                )
            if extra_parts:
                reasons = " and ".join(extra_parts)
                return (
                    f"{loc}: invalid task heading format: {reasons} "
                    f"(expected '{lead_tok} {exp_emoji} [{st_up}] {id_cand}: <title>'): {display_line}"
                )
            return (
                f"{loc}: invalid task heading format "
                f"(expected '{lead_tok} {exp_emoji} [{st_up}] {id_cand}: <title>'): {display_line}"
            )
        first_tok = tail.split()[0]
        if re.fullmatch(r"[A-Z]\d+", first_tok):
            return (
                f"{loc}: invalid task heading format: missing ': <title>' after task ID {first_tok}{extra_note} "
                f"(expected '{first_tok}: <title>'): {display_line}"
            )
        ex_id = _example_task_id_from_token(first_tok)
        return (
            f"{loc}: invalid task heading format: unsupported task ID {first_tok!r} and missing ': <title>'{extra_note} "
            f"(expected <A-Z><number>: <title>, e.g. {ex_id}: Task title): {display_line}"
        )

    if re.match(rf"^{STATUS_EMOJI_PAT}(?:\s|\Z)", rest):
        ind_note_m = f" and leading indentation ({lead_ws!r})" if has_indent else ""
        return (
            f"{loc}: invalid task heading format: missing [<STATUS>] token{ind_note_m} "
            f"(expected '{lead_tok} <emoji> [<STATUS>] <ID>: <title>' with <ID> matching <A-Z><number>): {display_line}"
        )
    if has_indent:
        return (
            f"{loc}: invalid task heading format: leading indentation ({lead_ws!r}) before '{actual_prefix}' "
            f"(task headings must start at column 0; expected '{lead_tok} <emoji> [<STATUS>] <ID>: <title>' "
            f"with <ID> matching <A-Z><number>): {display_line}"
        )
    return (
        f"{loc}: invalid task heading format "
        f"(expected '{lead_tok} <emoji> [<STATUS>] <ID>: <title>' with <ID> matching <A-Z><number>): {display_line}"
    )


def _iter_task_text_events(text: str, fname: str, *, is_archive: bool):
    in_fence = False
    seen_task_or_card = False
    in_multiline_card = False
    in_malformed_card = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith(FENCE):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = HEADING_RE.match(line)
        if m:
            seen_task_or_card = True
            in_multiline_card = True
            in_malformed_card = False
            emoji, status, tid, raw_title = m.groups()
            yield ("card_heading", lineno, emoji, status, tid, raw_title)
            continue
        cm = COMPACT_ARCHIVE_LINE_RE.match(line)
        if cm:
            emoji, status, tid, raw_tail = cm.groups()
            if not is_archive:
                msg = (
                    f"{fname}:{lineno}: compact single-line task {tid} is not allowed in {fname} "
                    f"(use multi-line task cards in {fname})"
                )
                yield ("compact_in_active", lineno, tid, in_multiline_card, msg)
                continue
            seen_task_or_card = True
            in_multiline_card = False
            in_malformed_card = False
            yield ("compact_entry", lineno, emoji, status, tid, raw_tail)
            continue
        if not line.strip():
            continue
        if HR_DIVIDER_RE.match(line):
            if seen_task_or_card:
                in_multiline_card = False
                in_malformed_card = False
                continue
            yield ("orphan_line", lineno, f"{fname}:{lineno}: orphan line outside task entries: {line.strip()}")
            continue
        in_open_valid_card = in_multiline_card
        if is_malformed_task_heading_candidate(
            line,
            allow_compact=is_archive,
            at_top_level=(not in_multiline_card and not in_malformed_card),
        ):
            seen_task_or_card = True
            if line.lstrip().startswith("#"):
                in_multiline_card = False
                in_malformed_card = True
            else:
                in_multiline_card = False
                in_malformed_card = False
            yield (
                "malformed_heading",
                lineno,
                diagnose_malformed_task_heading(line, fname, lineno, is_archive=is_archive),
            )
            continue
        if not in_open_valid_card and not in_malformed_card:
            yield ("orphan_line", lineno, f"{fname}:{lineno}: orphan line outside task entries: {line.strip()}")


def scan_unparsed_text_errors(text: str, fname: str, *, is_archive: bool) -> list[str]:
    errors: list[str] = []
    for ev in _iter_task_text_events(text, fname, is_archive=is_archive):
        kind = ev[0]
        if kind in ("malformed_heading", "orphan_line"):
            errors.append(ev[2])
        elif kind == "compact_in_active" and not ev[3]:
            errors.append(ev[4])
    return errors


def scan_unparsed_task_file_errors(base_dir: Path) -> list[str]:
    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    errors: list[str] = []
    for p, is_arch in ((todo_path, False), (arch_path, True)):
        if p.is_file():
            errors.extend(scan_unparsed_text_errors(read_if_exists(p), p.name, is_archive=is_arch))
    return errors


def scan_read_view_task_file_errors(base_dir: Path) -> list[str]:
    todo_path, arch_path = task_file_pair_for_dir(base_dir)
    cache = _ACTIVE_DISCOVERY
    cache_key = (todo_path.resolve(), arch_path.resolve()) if cache is not None else None
    if cache is not None and cache_key in cache.read_view_errors:
        return list(cache.read_view_errors[cache_key])
    errors: list[str] = []
    for p, is_arch in ((todo_path, False), (arch_path, True)):
        if not p.is_file():
            continue
        fname = p.name
        for ev in _iter_task_text_events(read_if_exists(p), fname, is_archive=is_arch):
            kind = ev[0]
            if kind in ("card_heading", "compact_entry"):
                lineno, emoji, status = ev[1], ev[2], ev[3]
                norm_emoji = "⏸️" if emoji.startswith("⏸") else emoji
                if VALID_STATUSES.get(status) != norm_emoji:
                    errors.append(
                        f"{fname}:{lineno}: mismatched emoji {emoji} for status [{status}] "
                        f"(expected {VALID_STATUSES[status]})"
                    )
            elif kind == "compact_in_active":
                errors.append(ev[4])
            elif kind in ("malformed_heading", "orphan_line"):
                errors.append(ev[2])
    if cache is not None and cache_key is not None:
        cache.read_view_errors[cache_key] = list(errors)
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

    def _record_header(
        fname: str, lineno: int, emoji: str, status: str, tid: str,
        raw_title: str, base_title: str, note_val: str | None, is_compact: bool, raw_head: str = "",
    ) -> None:
        loc = f"{fname}:{lineno}"
        masked_bt = _mask_inline_code_same_length(base_title)
        norm_emoji = "⏸️" if emoji.startswith("⏸") else emoji
        if VALID_STATUSES.get(status) != norm_emoji:
            errors.append(
                f"{loc}: mismatched emoji {emoji} for status [{status}] (expected {VALID_STATUSES[status]})"
            )
        unclosed_note = is_compact and note_val is None and _has_unclosed_compact_note(_mask_inline_code_same_length(raw_head))
        if not base_title or base_title.endswith(",") or masked_bt.count("(") != masked_bt.count(")") or unclosed_note:
            errors.append(f"{loc}: truncated/malformed task heading title: {raw_title!r}")
        if tid in seen_ids:
            errors.append(f"{loc}: duplicate task ID {tid} (first seen at {seen_ids[tid]})")
        else:
            seen_ids[tid] = loc
        if fname == act_fname and status in ("DONE", "CANCELED"):
            errors.append(f"{loc}: {status} task {tid} should be moved to {arch_fname}")
        elif fname == act_fname and note_val and STALE_COMPLETION_NOTE_RE.match(note_val):
            errors.append(
                f"{loc}: active task {tid} [{status}] retains completion date note "
                f"'— *{note_val}*' (move it back to {arch_fname} or clear the stale note)"
            )
        elif fname == arch_fname and status not in ("DONE", "CANCELED"):
            errors.append(f"{loc}: non-archived status [{status}] on task {tid} in {arch_fname}")

    compact_in_active_prefixes: set[str] = set()
    for p, is_arch in ((todo_path, False), (arch_path, True)):
        if not p.is_file():
            continue
        fname = p.name
        for ev in _iter_task_text_events(read_if_exists(p), fname, is_archive=is_arch):
            kind = ev[0]
            if kind == "card_heading":
                _, lineno, emoji, status, tid, raw_title = ev
                base_title, heading_note = _strip_heading_note(raw_title)
                _record_header(fname, lineno, emoji, status, tid, raw_title, base_title, heading_note, False)
            elif kind == "compact_entry":
                _, lineno, emoji, status, tid, raw_tail = ev
                raw_head, base_title, note_val, _, _ = _split_compact_tail_parts(raw_tail)
                _record_header(fname, lineno, emoji, status, tid, raw_tail, base_title, note_val, True, raw_head=raw_head)
            elif kind == "compact_in_active":
                compact_in_active_prefixes.add(f"{fname}:{ev[1]}: ")
                errors.append(ev[4])
            elif kind in ("malformed_heading", "orphan_line"):
                errors.append(ev[2])

    parsed_by_path: dict[Path, list[dict[str, object]]] = {}
    for fpath in (todo_path, arch_path):
        if not fpath.is_file():
            continue
        fname = fpath.name
        ftasks = parse_task_file(fpath)
        parsed_by_path[fpath] = ftasks
        for t in ftasks:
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
                        errors.append(
                            f"{fname}:{lineno + offset}: active task {tid} [{t_status}] retains completion date note "
                            f"'> - **Note:** {meta_note}' (move it back to {arch_fname} or clear the stale note)"
                        )
            for md_err in validate_task_section_markdown(sec.splitlines(), tid=tid, fname=fname, start_lineno=lineno):
                if "has disallowed compact task entry " in md_err and any(
                    md_err.startswith(pref) for pref in compact_in_active_prefixes
                ):
                    continue
                errors.append(md_err)

    errors.extend(_validate_task_dependency_graph(
        base_dir, todo_path, arch_path, parsed_by_path, set(seen_ids.keys()), explicit_dir=explicit_dir,
    ))
    return errors, len(seen_ids)
