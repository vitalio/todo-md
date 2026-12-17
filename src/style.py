from __future__ import annotations

DEFAULT_TERMINAL_WIDTH = 100
MIN_TABLE_DESC_COLS = 20
COMPACT_CONTINUATION_INDENT = 4
ID_COL_MAX_WIDTH = 24
ID_COL_OUTLIER_WRAP_MIN = 10
STATUS_COL_MAX_WIDTH = 14


def _get_terminal_columns(fallback: int = DEFAULT_TERMINAL_WIDTH) -> int:
    cols = shutil.get_terminal_size(fallback=(fallback, 24)).columns
    return cols if cols > 0 else fallback


def _char_display_width(ch: str) -> int:
    if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    if ch in ("\u23f8", "\u26a0", "\u26d3") or ord(ch) >= 0x1F300 or unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ANSI_DIM_ON = "\033[2m"
ANSI_EXTERNAL_ON = "\033[2;3m"
ANSI_DONE_ON = "\033[2;90m"
ANSI_EXTERNAL_DONE_ON = "\033[2;3;90m"
ANSI_CANCELED_ON = "\033[2;31m"
ANSI_EXTERNAL_CANCELED_ON = "\033[2;3;31m"
ANSI_HIGHLIGHT_ON = "\033[1;93m"
ANSI_EXTERNAL_HIGHLIGHT_ON = "\033[1;3;93m"
ANSI_RESET = "\033[0m"


def _strip_ansi(text: str) -> str:
    if "\x1b" not in text:
        return text
    return ANSI_ESCAPE_RE.sub("", text)


def _use_ansi_color() -> bool:
    force = os.environ.get("FORCE_COLOR", "").strip()
    if force and force != "0":
        return True
    if os.environ.get("NO_COLOR", "").strip():
        return False
    try:
        return bool(sys.stdout.isatty())
    except Exception:
        return False


def _style_ansi_lines(text: str, sgr_open: str) -> str:
    if not sgr_open:
        return text
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    styled = "\n".join(f"{sgr_open}{line}{ANSI_RESET}" if line else line for line in raw.split("\n"))
    return f"{styled}\n" if has_nl else styled


ANSI_SEP_SGR = "2;90"
ANSI_PCT_SGR = "1;36"
ANSI_PCT_DONE_SGR = "1;32"
ANSI_STAT_FRAC_SGR = "32"
ANSI_STAT_ZERO_SGR = "2;90"
ANSI_OPEN_LABEL_SGR = "1"
ANSI_READY_SGR = "32"
ANSI_BLOCKED_SGR = "33"
ANSI_HELD_SGR = "90"
ANSI_PERK_FINAL_SGR = "1;35"
ANSI_PERK_STAGE_SGR = "1;36"
ANSI_PERK_COMBO_SGR = "1;91"
ANSI_CHAIN_STAT_SGR = "36"
ANSI_UNBLOCKS_SGR = "36"
ANSI_ALSO_IN_SGR = "2"
ANSI_REVIEW_SGR = "33"

STATUS_BADGE_SGR: dict[str, str] = {
    "WIP": "1;34",
    "NEXT": "36",
    "QUESTION": "35",
    "NEW": "37",
    "HOLD": "90",
    "REVIEW": "33",
    "DONE": "32",
    "CANCELED": "31",
}

_CHAIN_HEADER_STAT_RE = re.compile(r"^(\s*(?:(?:│   |    )*[├└]── )?)(\d+%)( · )(\d+/\d+)( · )(.*)$")
_OVERALL_STATUS_ITEM_RE = re.compile(r"(\d+\s+\S+\s+)(WIP|NEXT|QUESTION|NEW|HOLD|REVIEW)\b")
_DONE_BADGE_RE = re.compile(r"✅ \[?DONE\]?")
_CANCELED_BADGE_RE = re.compile(r"❌ \[?CANCELED\]?")

_ROW_TAG_TOKEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"🏁 FINAL\b"), ANSI_PERK_FINAL_SGR),
    (re.compile(r"⚡ STAGE\b"), ANSI_PERK_STAGE_SGR),
    (re.compile(r"🔥 COMBO\b"), ANSI_PERK_COMBO_SGR),
    (re.compile(r"\[🧵 Lane \d+\]"), ANSI_PERK_STAGE_SGR),
    (re.compile(r"\[⏳ repo #\d+\]"), ANSI_BLOCKED_SGR),
    (re.compile(r"🟢 ready: \+\d+"), ANSI_READY_SGR),
    (re.compile(r"🟢 ready\b"), ANSI_READY_SGR),
    (re.compile(r"⛓️ chain: \d+"), ANSI_CHAIN_STAT_SGR),
    (re.compile(r"🔓 unblocks: \d+"), ANSI_UNBLOCKS_SGR),
    (re.compile(r"🔒 blocked(?: by: [^\n·]*[^\s·])?"), ANSI_BLOCKED_SGR),
    (re.compile(r"🔗 also in: [^\n·]*[^\s·]"), ANSI_ALSO_IN_SGR),
    (re.compile(r"(?<!\S)·(?!\S)"), ANSI_SEP_SGR),
)


def _sgr_wrap(token: str, sgr: str, base_sgr: str = "") -> str:
    combined = f"{base_sgr};{sgr}" if base_sgr else sgr
    restore = f"{ANSI_RESET}\033[{base_sgr}m" if base_sgr else ANSI_RESET
    return f"\033[{combined}m{token}{restore}"


def _style_overall_progress_header(
    line: str,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return line
    styled = line
    styled = re.sub(
        r"^(\d+%)",
        lambda m: _sgr_wrap(m.group(1), ANSI_PCT_DONE_SGR if m.group(1) == "100%" else ANSI_PCT_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"✅ (\d+)/(\d+)",
        lambda m: _sgr_wrap(
            m.group(0),
            ANSI_STAT_FRAC_SGR if int(m.group(1)) > 0 else ANSI_STAT_ZERO_SGR,
        ),
        styled,
        count=1,
    )
    styled = re.sub(
        r"\b(\d+ open:)",
        lambda m: _sgr_wrap(m.group(1), ANSI_OPEN_LABEL_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"🟢 \d+ ready",
        lambda m: _sgr_wrap(m.group(0), ANSI_READY_SGR),
        styled,
        count=1,
    )
    styled = _OVERALL_STATUS_ITEM_RE.sub(
        lambda m: _sgr_wrap(m.group(0), STATUS_BADGE_SGR.get(m.group(2), "1")),
        styled,
    )
    styled = re.sub(
        r"🧵 \d+ lanes",
        lambda m: _sgr_wrap(m.group(0), ANSI_PERK_STAGE_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"⏳ \d+ blocked",
        lambda m: _sgr_wrap(m.group(0), ANSI_BLOCKED_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"⏸️ \d+ held",
        lambda m: _sgr_wrap(m.group(0), ANSI_HELD_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"🔎 \d+ review",
        lambda m: _sgr_wrap(m.group(0), ANSI_REVIEW_SGR),
        styled,
        count=1,
    )
    styled = re.sub(
        r"(?<!\S)·(?!\S)",
        lambda m: _sgr_wrap(m.group(0), ANSI_SEP_SGR),
        styled,
    )
    return styled


def _style_chain_header_line(
    text: str,
    is_external: bool = False,
    is_done: bool = False,
    is_highlighted: bool = False,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    if is_highlighted or is_done:
        return _style_task_row(
            text,
            is_external=is_external,
            is_done=is_done,
            is_highlighted=is_highlighted,
            use_color=active_color,
        )
    base_sgr = "2;3" if is_external else ""
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    lines = raw.split("\n")
    m = _CHAIN_HEADER_STAT_RE.match(lines[0]) if lines else None
    if m is not None:
        lead, pct_str, sep1, frac_str, sep2, rest = m.groups()
        done_num = int(frac_str.split("/", 1)[0])
        pct_sgr = ANSI_PCT_DONE_SGR if pct_str == "100%" else ANSI_PCT_SGR
        frac_sgr = ANSI_STAT_FRAC_SGR if done_num > 0 else ANSI_STAT_ZERO_SGR
        step_m = re.match(r"^(⚡ \d+ steps)( · )(.*)$", rest)
        if step_m is not None:
            step_tok, _, tail_rest = step_m.groups()
            rest = (
                f"{_sgr_wrap(step_tok, ANSI_PERK_STAGE_SGR, base_sgr)}"
                f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
                f"{tail_rest}"
            )
        lines[0] = (
            f"{lead}"
            f"{_sgr_wrap(pct_str, pct_sgr, base_sgr)}"
            f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
            f"{_sgr_wrap(frac_str, frac_sgr, base_sgr)}"
            f" {_sgr_wrap('·', ANSI_SEP_SGR, base_sgr)} "
            f"{rest}"
        )
    joined = "\n".join(lines)
    if base_sgr:
        joined = _style_ansi_lines(joined, f"\033[{base_sgr}m")
    return f"{joined}\n" if has_nl else joined


def _resolve_tag_suffix_spans(text: str) -> list[tuple[int, int, str]]:
    if not text:
        return []
    claimed = [False] * len(text)
    spans: list[tuple[int, int, str]] = []
    for pat, sgr in _ROW_TAG_TOKEN_PATTERNS:
        for m in pat.finditer(text):
            s, e = m.span()
            if e <= s or any(claimed[s:e]):
                continue
            for idx in range(s, e):
                claimed[idx] = True
            spans.append((s, e, sgr))
    spans.sort(key=lambda item: item[0])
    return spans


def _style_tag_suffix_line(line: str, base_sgr: str = "") -> str:
    spans = _resolve_tag_suffix_spans(line)
    if not spans:
        return line
    parts: list[str] = []
    pos = 0
    for s, e, sgr in spans:
        if s > pos:
            parts.append(line[pos:s])
        parts.append(_sgr_wrap(line[s:e], sgr, base_sgr))
        pos = e
    if pos < len(line):
        parts.append(line[pos:])
    return "".join(parts)


def _colorize_closed_badges(text: str, base_sgr: str = "") -> str:
    restore = f"{ANSI_RESET}\033[{base_sgr}m" if base_sgr else ANSI_RESET
    out = _DONE_BADGE_RE.sub(lambda m: f"\033[32m{m.group(0)}{restore}", text)
    out = _CANCELED_BADGE_RE.sub(lambda m: f"\033[31m{m.group(0)}{restore}", out)
    return out


def _highlight_search_matches_in_line(line: str, pat: re.Pattern[str]) -> str:
    if not line:
        return line
    plain = _strip_ansi(line)
    spans: list[tuple[int, int]] = []
    for m in pat.finditer(plain):
        s, e = m.span()
        if e > s:
            spans.append((s, e))
    if not spans:
        return line
    matched_idx: set[int] = set()
    for s, e in spans:
        matched_idx.update(range(s, e))
    if not matched_idx:
        return line

    tokens = re.split(r"(\x1b\[[0-9;]*[A-Za-z])", line)
    out: list[str] = []
    cur_sgr = ""
    vis_pos = 0
    in_match = False
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("\x1b["):
            if tok == ANSI_RESET:
                cur_sgr = ""
            else:
                cur_sgr += tok
            if not in_match:
                out.append(tok)
            continue
        for ch in tok:
            is_m = vis_pos in matched_idx
            if is_m and not in_match:
                out.append(ANSI_HIGHLIGHT_ON)
                in_match = True
            elif not is_m and in_match:
                out.append(ANSI_RESET)
                if cur_sgr:
                    out.append(cur_sgr)
                in_match = False
            out.append(ch)
            vis_pos += 1
    if in_match:
        out.append(ANSI_RESET)
        if cur_sgr:
            out.append(cur_sgr)
    return "".join(out)


def _highlight_search_matches(
    text: str,
    pat: re.Pattern[str] | None,
    use_color: bool | None = None,
) -> str:
    if pat is None:
        return text
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    has_nl = text.endswith("\n")
    raw = text[:-1] if has_nl else text
    styled = "\n".join(_highlight_search_matches_in_line(ln, pat) for ln in raw.split("\n"))
    return f"{styled}\n" if has_nl else styled


def _style_chain_task_row(
    rendered: str,
    row_prefix: str,
    title: str,
    has_tags: bool,
    is_external: bool = False,
    is_dimmed: bool = False,
    is_done: bool = False,
    is_canceled: bool = False,
    is_highlighted: bool = False,
    search_pat: re.Pattern[str] | None = None,
    use_color: bool | None = None,
    desc_offsets: list[int] | None = None,
    tag_suffix: str | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return rendered

    def _fallback_row() -> str:
        out = _style_task_row(
            rendered,
            is_external=is_external,
            is_dimmed=is_dimmed,
            is_done=is_done,
            is_canceled=is_canceled,
            is_highlighted=is_highlighted,
            use_color=active_color,
        )
        return _highlight_search_matches(out, search_pat, use_color=active_color)

    if is_highlighted or is_done or is_canceled or not has_tags:
        return _fallback_row()

    base_sgr = "2;3" if is_external else ("2" if is_dimmed else "")
    has_nl = rendered.endswith("\n")
    raw = rendered[:-1] if has_nl else rendered
    lines = raw.split("\n")
    if desc_offsets is not None:
        offsets = [
            min(desc_offsets[i], len(lines[i])) if i < len(desc_offsets) else 0
            for i in range(len(lines))
        ]
    else:
        first_off = len(row_prefix) if lines and lines[0].startswith(row_prefix) else 0
        offsets = [
            first_off if i == 0 else (len(lines[i]) - len(lines[i].lstrip(" ")))
            for i in range(len(lines))
        ]

    rem_title = sum(1 for ch in title if not ch.isspace())
    title_end_line = 0
    title_end_col = offsets[0] if offsets else 0
    if rem_title > 0:
        found_end = False
        for li, ln in enumerate(lines):
            for col in range(offsets[li], len(ln)):
                if not ln[col].isspace():
                    rem_title -= 1
                    if rem_title == 0:
                        title_end_line = li
                        title_end_col = col + 1
                        found_end = True
                        break
            if found_end:
                break
        if not found_end:
            return _fallback_row()

    first_suf_ch = ""
    for li in range(title_end_line, len(lines)):
        start_c = title_end_col if li == title_end_line else offsets[li]
        for col in range(start_c, len(lines[li])):
            if not lines[li][col].isspace():
                first_suf_ch = lines[li][col]
                break
        if first_suf_ch:
            break
    if not first_suf_ch:
        return _fallback_row()

    if tag_suffix is not None:
        clean_tag = tag_suffix.strip()
        if first_suf_ch == "·" and not clean_tag.startswith("·"):
            logical_suffix = f"· {clean_tag}" if clean_tag else "·"
        else:
            logical_suffix = clean_tag
    else:
        suf_chunks: list[str] = []
        for li in range(title_end_line, len(lines)):
            start_c = title_end_col if li == title_end_line else offsets[li]
            piece = lines[li][start_c:]
            if not suf_chunks:
                piece = piece.lstrip()
            if piece:
                suf_chunks.append(piece)
        logical_suffix = " ".join(suf_chunks)

    spans = _resolve_tag_suffix_spans(logical_suffix)
    char_sgr: list[str | None] = [None] * len(logical_suffix)
    for s, e, sgr in spans:
        for idx in range(s, e):
            char_sgr[idx] = sgr

    styled_lines: list[str] = []
    j = 0
    suf_len = len(logical_suffix)
    for li, ln in enumerate(lines):
        desc_start = offsets[li]
        if li < title_end_line or desc_start >= len(ln):
            styled_lines.append(_colorize_closed_badges(ln, base_sgr=base_sgr))
            continue
        suf_start = title_end_col if li == title_end_line else desc_start
        line_sgr: list[str | None] = [None] * (len(ln) - desc_start)
        for col in range(suf_start, len(ln)):
            ch = ln[col]
            if not ch.isspace():
                while j < suf_len and logical_suffix[j].isspace():
                    j += 1
                if j < suf_len:
                    line_sgr[col - desc_start] = char_sgr[j]
                    j += 1
            elif 0 < j < suf_len:
                if logical_suffix[j].isspace():
                    line_sgr[col - desc_start] = char_sgr[j]
                    j += 1
                elif char_sgr[j - 1] is not None and char_sgr[j - 1] == char_sgr[j]:
                    line_sgr[col - desc_start] = char_sgr[j]

        line_parts = [_colorize_closed_badges(ln[:desc_start], base_sgr=base_sgr)]
        desc_slice = ln[desc_start:]
        run_start = 0
        while run_start < len(desc_slice):
            cur_tag_sgr = line_sgr[run_start]
            run_end = run_start + 1
            while run_end < len(desc_slice) and line_sgr[run_end] == cur_tag_sgr:
                run_end += 1
            seg = desc_slice[run_start:run_end]
            if cur_tag_sgr is None:
                line_parts.append(_colorize_closed_badges(seg, base_sgr=base_sgr))
            else:
                line_parts.append(_sgr_wrap(seg, cur_tag_sgr, base_sgr=base_sgr))
            run_start = run_end
        styled_lines.append("".join(line_parts))

    combined = "\n".join(styled_lines)
    if has_nl:
        combined = f"{combined}\n"
    if base_sgr:
        combined = _style_ansi_lines(combined, f"\033[{base_sgr}m")
    return _highlight_search_matches(combined, search_pat, use_color=active_color)


def _style_task_row(
    text: str,
    is_external: bool = False,
    is_dimmed: bool = False,
    is_done: bool = False,
    is_canceled: bool = False,
    is_highlighted: bool = False,
    search_pat: re.Pattern[str] | None = None,
    use_color: bool | None = None,
) -> str:
    active_color = _use_ansi_color() if use_color is None else use_color
    if not active_color:
        return text
    if is_highlighted:
        sgr = ANSI_EXTERNAL_HIGHLIGHT_ON if is_external else ANSI_HIGHLIGHT_ON
        base_code = "1;3;93" if is_external else "1;93"
        out = _style_ansi_lines(_colorize_closed_badges(text, base_sgr=base_code), sgr)
        return _highlight_search_matches(out, search_pat, use_color=active_color)
    if is_external and is_canceled:
        sgr = ANSI_EXTERNAL_CANCELED_ON
        base_code = "2;3;31"
    elif is_canceled:
        sgr = ANSI_CANCELED_ON
        base_code = "2;31"
    elif is_external and is_done:
        sgr = ANSI_EXTERNAL_DONE_ON
        base_code = "2;3;90"
    elif is_external:
        sgr = ANSI_EXTERNAL_ON
        base_code = "2;3"
    elif is_done:
        sgr = ANSI_DONE_ON
        base_code = "2;90"
    elif is_dimmed:
        sgr = ANSI_DIM_ON
        base_code = "2"
    else:
        out = _colorize_closed_badges(text, base_sgr="")
        return _highlight_search_matches(out, search_pat, use_color=active_color)
    out = _style_ansi_lines(_colorize_closed_badges(text, base_sgr=base_code), sgr)
    return _highlight_search_matches(out, search_pat, use_color=active_color)


def _display_width(text: str) -> int:
    return sum(_char_display_width(ch) for ch in _strip_ansi(text))


def _pad_display(text: str, width: int) -> str:
    cur = _display_width(text)
    if cur >= width:
        return text
    return text + (" " * (width - cur))


def _split_word_by_display_width(word: str, max_cols: int) -> list[str]:
    if max_cols <= 0 or _display_width(word) <= max_cols:
        return [word]
    chunks: list[str] = []
    cur: list[str] = []
    cur_w = 0
    for ch in word:
        cw = _char_display_width(ch)
        if cur and cur_w + cw > max_cols:
            chunks.append("".join(cur))
            cur = [ch]
            cur_w = cw
        else:
            cur.append(ch)
            cur_w += cw
    if cur:
        chunks.append("".join(cur))
    return chunks


def _wrap_display_lines(text: str, first_width: int, next_width: int) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    cur_parts: list[str] = []
    cur_w = 0
    pending_ws = ""
    budget = max(1, first_width)
    next_budget = max(1, next_width)

    for tok in re.findall(r"\S+|\s+", text):
        if tok.isspace():
            if cur_parts:
                pending_ws += tok
            continue
        ws_w = _display_width(pending_ws)
        tok_w = _display_width(tok)
        if cur_parts and cur_w + ws_w + tok_w <= budget:
            cur_parts.append(pending_ws)
            cur_parts.append(tok)
            cur_w += ws_w + tok_w
            pending_ws = ""
            continue
        if cur_parts:
            lines.append("".join(cur_parts))
            cur_parts = []
            cur_w = 0
            pending_ws = ""
            budget = next_budget
        if not lines and budget < next_budget and tok_w > budget:
            lines.append("")
            budget = next_budget
        if tok_w <= budget:
            cur_parts.append(tok)
            cur_w = tok_w
        else:
            chunks = _split_word_by_display_width(tok, budget)
            first_chunk = chunks[0]
            rest_text = tok[len(first_chunk):]
            if not rest_text:
                cur_parts.append(first_chunk)
                cur_w = _display_width(first_chunk)
            else:
                lines.append(first_chunk)
                budget = next_budget
                rem_chunks = _split_word_by_display_width(rest_text, budget)
                for ch_piece in rem_chunks[:-1]:
                    lines.append(ch_piece)
                cur_parts = [rem_chunks[-1]]
                cur_w = _display_width(rem_chunks[-1])

    if cur_parts:
        lines.append("".join(cur_parts))
    return lines


def _wrap_table_row(
    prefix: str,
    description: str,
    term_width: int | None = None,
    cont_prefix: str | None = None,
) -> str:
    if not description:
        return prefix
    width = _get_terminal_columns() if term_width is None else term_width
    prefix_w = _display_width(prefix)
    avail_first = width - prefix_w
    base_cont = cont_prefix if cont_prefix is not None else ""
    base_cont_w = _display_width(base_cont)
    if avail_first >= MIN_TABLE_DESC_COLS:
        cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        wrapped = _wrap_display_lines(description, avail_first, avail_cont)
    else:
        target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
        cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        if avail_first <= 0:
            wrapped = _wrap_display_lines(description, avail_cont, avail_cont)
            return "\n".join([prefix.rstrip(), *(f"{cont_indent}{line}" for line in wrapped)])
        wrapped = _wrap_display_lines(description, avail_first, avail_cont)
    if not wrapped:
        return prefix.rstrip()
    out_lines: list[str] = []
    if wrapped[0]:
        out_lines.append(f"{prefix}{wrapped[0]}")
    else:
        out_lines.append(prefix.rstrip())
    for cont in wrapped[1:]:
        out_lines.append(f"{cont_indent}{cont}")
    return "\n".join(out_lines)


def _compute_capped_col_width(widths: list[int], max_cap: int = ID_COL_MAX_WIDTH) -> int:
    vals = sorted(w for w in widths if w > 0)
    if not vals:
        return 0
    max_w = vals[-1]
    if len(vals) >= 3:
        main_idx = min(len(vals) - 1, max(0, int(0.8 * (len(vals) - 1))))
        base = vals[main_idx]
        cutoff = max(16, base + 8, int(base * 1.6))
        if max_w > cutoff:
            non_outliers = [w for w in vals if w <= cutoff]
            if non_outliers:
                target = max(non_outliers[-1], ID_COL_OUTLIER_WRAP_MIN)
                return min(max_cap, target)
    return min(max_cap, max_w)


def format_active_status_badge(status: str, emoji: str, is_blocked: bool) -> str:
    badge_emoji = "⏳" if (status == "NEXT" and is_blocked) else emoji
    return f"{badge_emoji} {status}"


def _compute_status_col_width(badges: list[str], max_cap: int = STATUS_COL_MAX_WIDTH) -> int:
    if not badges:
        return 0
    return min(max_cap, max(_display_width(b) for b in badges))


def _wrap_id_cell(text: str, max_width: int) -> list[str]:
    if max_width <= 0 or _display_width(text) <= max_width:
        return [text]
    colon_idx = text.rfind(":")
    if colon_idx != -1:
        left = text[:colon_idx + 1]
        right = text[colon_idx + 1:]
        left_chunks = _split_word_by_display_width(left, max_width)
        if right:
            if left_chunks and _display_width(left_chunks[-1]) + _display_width(right) <= max_width:
                left_chunks[-1] = left_chunks[-1] + right
            else:
                left_chunks.extend(_split_word_by_display_width(right, max_width))
        return left_chunks
    return _split_word_by_display_width(text, max_width)


def _format_wrapped_table_row(
    lead_cell: str,
    lead_col_width: int,
    other_cells: list[tuple[str, int]],
    description: str,
    term_width: int | None = None,
    left_indent: str = "",
    cont_prefix: str | None = None,
    wrap_lead: bool = True,
) -> tuple[str, str, list[int]]:
    lead_lines = _wrap_id_cell(lead_cell, lead_col_width) if wrap_lead else [lead_cell]
    lead_cell_w = max(lead_col_width, _display_width(lead_lines[0]))
    cell_parts = [_pad_display(lead_lines[0], lead_cell_w)]
    for cell_text, cell_w in other_cells:
        cell_parts.append(_pad_display(cell_text, cell_w))
    line1_prefix = left_indent + "  ".join(cell_parts) + "  "

    if len(lead_lines) == 1:
        rendered = _wrap_table_row(line1_prefix, description, term_width, cont_prefix=cont_prefix)
        out_lines = rendered.split("\n")
        base_cont = cont_prefix if cont_prefix is not None else ""
        base_cont_w = _display_width(base_cont)
        width = _get_terminal_columns() if term_width is None else term_width
        prefix_w = _display_width(line1_prefix)
        avail_first = width - prefix_w
        if avail_first >= MIN_TABLE_DESC_COLS:
            cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        else:
            target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
            cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
        offsets = [len(line1_prefix) if out_lines[0].startswith(line1_prefix) else len(out_lines[0])]
        for ln in out_lines[1:]:
            offsets.append(len(cont_indent) if ln.startswith(cont_indent) else len(ln))
        return rendered, line1_prefix, offsets

    width = _get_terminal_columns() if term_width is None else term_width
    prefix_w = _display_width(line1_prefix)
    avail_first = width - prefix_w
    base_cont = cont_prefix if cont_prefix is not None else left_indent
    base_cont_w = _display_width(base_cont)

    def _merge_columns(target_col_w: int, wrapped_desc: list[str]) -> tuple[str, list[int]]:
        cont_indent = base_cont + (" " * max(0, target_col_w - base_cont_w))
        out_lines: list[str] = []
        offsets: list[int] = []
        if wrapped_desc and wrapped_desc[0]:
            out_lines.append(f"{line1_prefix}{wrapped_desc[0]}")
            offsets.append(len(line1_prefix))
        else:
            l0 = line1_prefix.rstrip()
            out_lines.append(l0)
            offsets.append(len(l0))
        total_lines = max(len(lead_lines), len(wrapped_desc))
        for i in range(1, total_lines):
            lead_i = lead_lines[i] if i < len(lead_lines) else None
            desc_i = wrapped_desc[i] if i < len(wrapped_desc) else None
            if lead_i is not None and desc_i is not None:
                left_part = f"{base_cont}{lead_i}"
                pad = " " * max(1, target_col_w - _display_width(left_part))
                out_lines.append(f"{left_part}{pad}{desc_i}")
                offsets.append(len(left_part) + len(pad))
            elif lead_i is not None:
                ln = f"{base_cont}{lead_i}".rstrip()
                out_lines.append(ln)
                offsets.append(len(ln))
            elif desc_i is not None:
                out_lines.append(f"{cont_indent}{desc_i}")
                offsets.append(len(cont_indent))
        return "\n".join(out_lines), offsets

    if avail_first >= MIN_TABLE_DESC_COLS:
        cont_indent = base_cont + (" " * max(0, prefix_w - base_cont_w))
        avail_cont = max(1, width - _display_width(cont_indent))
        wrapped_desc = _wrap_display_lines(description, avail_first, avail_cont) if description else []
        rendered, offsets = _merge_columns(prefix_w, wrapped_desc)
        return rendered, line1_prefix, offsets

    min_lead_cont_w = base_cont_w + lead_cell_w + 2
    if avail_first > 0 and width - min_lead_cont_w >= 10:
        target_cont_w = max(COMPACT_CONTINUATION_INDENT, min_lead_cont_w)
        avail_cont = max(1, width - target_cont_w)
        wrapped_desc = _wrap_display_lines(description, avail_first, avail_cont) if description else []
        rendered, offsets = _merge_columns(target_cont_w, wrapped_desc)
        return rendered, line1_prefix, offsets

    target_cont_w = max(COMPACT_CONTINUATION_INDENT, base_cont_w)
    cont_indent = base_cont + (" " * max(0, target_cont_w - base_cont_w))
    avail_cont = max(1, width - _display_width(cont_indent))
    wrapped_desc = _wrap_display_lines(description, avail_cont, avail_cont) if description else []
    out_lines = [line1_prefix.rstrip()]
    offsets = [len(out_lines[0])]
    for lead_i in lead_lines[1:]:
        ln = f"{base_cont}{lead_i}".rstrip()
        out_lines.append(ln)
        offsets.append(len(ln))
    for desc_i in wrapped_desc:
        out_lines.append(f"{cont_indent}{desc_i}")
        offsets.append(len(cont_indent))
    return "\n".join(out_lines), line1_prefix, offsets
