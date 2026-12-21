#!/usr/bin/env python3
"""Task file parsing, Markdown section normalization, and structural validation tests."""

import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestParser(TodoMdTestCase):
    def test_single_task_headers_prefix_status_and_workdir(self):
        ws = self.tmp / "ws"
        ws.mkdir()
        proj_a = ws / "proj_a"
        proj_a.mkdir()
        self._run([str(SCRIPT), "-C", str(proj_a), "--init"], check=True)

        self._run([str(SCRIPT), "--add", "D", "Explore architecture", "-m", "rfc draft", "-b", "Design body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Implement feature", "-b", "Feature body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "B", "Fix bug", "-b", "Bug body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "L", "Draft rule update", "-b", "Law body"], cwd=str(proj_a), check=True)

        resolved_proj_a = str(proj_a.resolve())
        cases = [
            ("D1", "D", "NEW", "Explore architecture"),
            ("F1", "F", "NEW", "Implement feature"),
            ("B1", "B", "NEW", "Fix bug"),
            ("L1", "L", "NEW", "Draft rule update"),
        ]
        for tid, expected_prefix, expected_status, expected_title in cases:
            for cmd in ([str(SCRIPT), tid], [str(SCRIPT), "--show", tid]):
                with self.subTest(tid=tid, cmd=cmd):
                    proc = self._run(cmd, cwd=str(proj_a), check=True)
                    lines = proc.stdout.splitlines()
                    self.assertEqual(
                        lines[:6],
                        [
                            f"Task: {tid}",
                            f"Prefix: {expected_prefix}",
                            f"Status: {expected_status}",
                            f"Title: {expected_title}",
                            f"Workdir: {resolved_proj_a}",
                            "",
                        ],
                    )
                    self.assertTrue(lines[6].startswith("# TODO.md:"), msg=proc.stdout)
        r_d1_note = self._run([str(SCRIPT), "D1"], cwd=str(proj_a), check=True)
        self.assertIn("### ⚪ [NEW] D1: Explore architecture\n\n> - **Note:** rfc draft", r_d1_note.stdout)

        for st in ("QUESTION", "HOLD", "NEXT", "WIP", "NEW"):
            self._run([str(SCRIPT), "--status", "L1", st], cwd=str(proj_a), check=True)
            r_l1_st = self._run([str(SCRIPT), "L1"], cwd=str(proj_a), check=True)
            self.assertEqual(
                r_l1_st.stdout.splitlines()[:4],
                ["Task: L1", "Prefix: L", f"Status: {st}", "Title: Draft rule update"],
                msg=f"status={st}",
            )

        self._run([str(SCRIPT), "--add", "F", "Audit task", "--depends", "D1", "-b", "Review body"], cwd=str(proj_a), check=True)
        (ws / ".todo_projects").write_text("proj_a\n", encoding="utf-8")
        r_f2 = self._run([str(SCRIPT), "proj_a:F2"], cwd=str(ws), check=True)
        self.assertEqual(
            r_f2.stdout.splitlines()[:6],
            ["Task: F2", "Prefix: F", "Status: NEW", "Title: Audit task", f"Workdir: {resolved_proj_a}", ""],
        )
        self.assertNotIn("Role:", r_f2.stdout)
        self.assertIn("> - **Depends on:** `D1`", r_f2.stdout)

        self._run([str(SCRIPT), "--promote", "F2"], cwd=str(proj_a), check=True)
        r_f2_next = self._run([str(SCRIPT), "F2"], cwd=str(proj_a), check=True)
        self.assertEqual(r_f2_next.stdout.splitlines()[:4], ["Task: F2", "Prefix: F", "Status: NEXT", "Title: Audit task"])
        self.assertIn("> - **Depends on:** `D1`", r_f2_next.stdout)

        # Commands reject removed --role / --by-role options
        for bad_cmd in (
            ["--add", "F", "Role override", "--role", "work"],
            ["--add", "F", "Role override", "--role=work"],
            ["--edit", "F2", "--role", "plan"],
            ["--list", "--role", "work"],
            ["--tree", "--role", "work"],
            ["--tree", "--by-role"],
            ["--next-id", "--role", "work"],
        ):
            with self.subTest(bad_cmd=bad_cmd):
                r_bad = self._run([str(SCRIPT), *bad_cmd], cwd=str(proj_a))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)
                self.assertIn("unknown option", r_bad.stderr)

        # Fenced - Role: inside code block is ignored by check
        fenced_body = "`" * 3 + "markdown\n- Role: custom\n" + "`" * 3 + "\nDetails."
        self._run([str(SCRIPT), "--add", "F", "Fenced role test", "-b", fenced_body], cwd=str(proj_a), check=True)
        r_f3 = self._run([str(SCRIPT), "F3"], cwd=str(proj_a), check=True)
        self.assertEqual(r_f3.stdout.splitlines()[:4], ["Task: F3", "Prefix: F", "Status: NEW", "Title: Fenced role test"])

        # last / show last emit headers too
        r_last = self._run([str(SCRIPT), "--last"], cwd=str(proj_a), check=True)
        self.assertEqual(
            r_last.stdout.splitlines()[:6],
            ["Task: F3", "Prefix: F", "Status: NEW", "Title: Fenced role test", f"Workdir: {resolved_proj_a}", ""],
        )

        # Overview and list commands remain unchanged (no Task:/Prefix:/Status:/Title:/Workdir: headers)
        for cmd in (
            [str(SCRIPT), "--overview"],
            [str(SCRIPT), "--full"],
            [str(SCRIPT), "--list"],
        ):
            r_ov = self._run(cmd, cwd=str(proj_a), check=True)
            self.assertNotIn("Workdir:", r_ov.stdout, msg=f"cmd={cmd}")
            self.assertNotIn("Task:", r_ov.stdout, msg=f"cmd={cmd}")
            self.assertNotIn("Title:", r_ov.stdout, msg=f"cmd={cmd}")
        r_ws = self._run([str(SCRIPT), "--overview"], cwd=str(ws), check=True)
        self.assertNotIn("Workdir:", r_ws.stdout)
        self.assertNotIn("Task:", r_ws.stdout)
        self.assertNotIn("Title:", r_ws.stdout)

        # Backlog validation (`todo --check`) rejects in-body Role: and Target files: lines
        # across both TODO.md and TODO_ARCHIVE.md (outside code fences)
        chk_dir = ws / "role_check_proj"
        chk_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(chk_dir), check=True)
        fence = "`" * 3
        (chk_dir / "TODO.md").write_text(
            "# ⚪ [NEW] F1: In-body role\n\n- Role: plan\n\n"
            "# ⚪ [NEW] F2: Target files line\n\n- Target files: `src/cli.py`\n\n"
            "# ⚪ [NEW] F3: Fenced lines are ignored\n\n"
            + fence + "markdown\n- Role: work\n- Target files: `src/cli.py`\n" + fence + "\n\n"
            "# ⚪ [NEW] F4: Empty role line\n\n- Role:\n",
            encoding="utf-8",
        )
        (chk_dir / "TODO_ARCHIVE.md").write_text(
            "# ✅ [DONE] U20: Archived task with legacy role — *2026-01-01*\n\n"
            "- Role: execute\n\n"
            "# ✅ [DONE] U21: Archived task with legacy target files — *2026-01-01*\n\n"
            "- Target files: `src/parser.py`\n",
            encoding="utf-8",
        )
        r_chk_fail = self._run([str(SCRIPT), "--check"], cwd=str(chk_dir))
        self.assertNotEqual(r_chk_fail.returncode, 0, msg=r_chk_fail.stdout)
        for bad_tid in ("F1", "F4", "U20"):
            with self.subTest(bad_tid=bad_tid):
                self.assertIn(f"task {bad_tid} has an in-body 'Role:' line", r_chk_fail.stderr)
        for bad_tid in ("F2", "U21"):
            with self.subTest(bad_tid=bad_tid):
                self.assertIn(f"task {bad_tid} has an in-body 'Target files:' line", r_chk_fail.stderr)
        self.assertNotIn("task F3 ", r_chk_fail.stderr)

        (chk_dir / "TODO.md").write_text(
            "# 🎯 [NEXT] O4: Subsystem task\n\nBody without legacy lines.\n",
            encoding="utf-8",
        )
        (chk_dir / "TODO_ARCHIVE.md").write_text(
            "# ✅ [DONE] U20: Clean archived task — *2026-01-01*\n\nClean body.\n",
            encoding="utf-8",
        )
        r_chk_ok = self._run([str(SCRIPT), "--check"], cwd=str(chk_dir), check=True)
        self.assertIn("OK", r_chk_ok.stdout)

    def test_check_detects_stale_completion_date_note_on_active_tasks(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Valid priority note", "--next", "-m", "top priority"], check=True)
        self._run([str(SCRIPT), "--add", "Target milestone", "-m", "target 2026-12-01"], check=True)
        fenced_example = "`" * 3 + "markdown\n# ⚪ [NEW] F99: Fenced — *2026-11-18*\n" + "`" * 3
        self._run([str(SCRIPT), "--add", "Fenced snippet", "-b", fenced_example], check=True)
        self._run([str(SCRIPT), "--add", "Archived item"], check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F4", "-m", "completed cleanly"], check=True)
        self._run([str(SCRIPT), "--check"], check=True)

        # Active tasks with stale completion date stamps fail check across active statuses
        for status, emoji, note in (
            ("NEW", "⚪", "2026-11-18"),
            ("WIP", "🔵", "2026-11-18, commit abc1234"),
            ("NEXT", "🎯", "2026-11-18 — implemented"),
            ("HOLD", "⏸️", "2026-11-18"),
            ("QUESTION", "❓", "2026-11-18, check"),
        ):
            with self.subTest(status=status, note=note):
                case_dir = self.tmp / f"stale_{status.lower()}"
                case_dir.mkdir()
                self._run([str(SCRIPT), "--init"], cwd=str(case_dir), check=True)
                (case_dir / "TODO.md").write_text(
                    f"# {emoji} [{status}] F1: Reverted task — *{note}*\n\nBody text.\n",
                    encoding="utf-8",
                )
                r_chk = self._run([str(SCRIPT), "--check"], cwd=str(case_dir))
                self.assertNotEqual(r_chk.returncode, 0, msg=r_chk.stdout)
                self.assertIn("TODO.md:1", r_chk.stderr)
                self.assertIn("F1", r_chk.stderr)
                self.assertIn(note, r_chk.stderr)
                self.assertIn("TODO_ARCHIVE.md", r_chk.stderr)
                self.assertIn("clear the stale note", r_chk.stderr)

                # Automatic post-mutation validation also catches the stale note
                r_app = self._run([str(SCRIPT), "--append", "F1", "-b", "Extra line"], cwd=str(case_dir))
                self.assertNotEqual(r_app.returncode, 0, msg=r_app.stdout)
                self.assertIn("TODO_ARCHIVE.md", r_app.stderr)

        # Clearing the stale note via edit -m "" or moving back via done resolves the error
        fix_clear = self.tmp / "fix_clear"
        fix_clear.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(fix_clear), check=True)
        (fix_clear / "TODO.md").write_text(
            "# ⚪ [NEW] F1: Reopened manually — *2026-11-18, old sha*\n\nBody.\n",
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--edit", "F1", "-m", ""], cwd=str(fix_clear), check=True)
        self._run([str(SCRIPT), "--check"], cwd=str(fix_clear), check=True)

        fix_arch = self.tmp / "fix_arch"
        fix_arch.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(fix_arch), check=True)
        (fix_arch / "TODO.md").write_text(
            "# ⚪ [NEW] F1: Accidentally restored — *2026-11-18*\n\nBody.\n",
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--done", "F1"], cwd=str(fix_arch), check=True)
        self._run([str(SCRIPT), "--check"], cwd=str(fix_arch), check=True)

    def test_validate_rejects_swallowed_shell_expansions_and_broken_markdown(self):
        proj = self.tmp / "md_check_proj"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        fence = chr(96) * 3

        # Valid Markdown constructs: fenced blocks with empty parens/consecutive spaces/unpaired ticks,
        # inline code with empty parens/consecutive spaces/backticks, multi-line wrapped inline code,
        # Markdown tables with alignment spaces, checkboxes, and nested bullets.
        valid_todo = (
            "# 🎯 [NEXT] F1: Valid Markdown constructs (`with_code()` and `a  b`)\n\n"
            "- Depends on: F2\n"
            "- Inline code spans with ` ()`, ` []`, `a  b`, `x , y`, and `` `nested` `` backticks.\n"
            "- Trailing-backslash inline code spans (`\\` and `\\\\`), escaped prose backticks \\`ok\\`, and fenced block (` " + fence + " `).\n"
            "- Multi-line wrapped inline code span `Workdir: <absolute\n"
            "  project path>` across a continuation line.\n"
            "  - [x] Indented checkbox item with (`valid_arg()`) and [link](https://example.com).\n"
            "| Column A   | Column B   |\n"
            "| :---       | :---       |\n"
            "| cell ()    | value  2   |\n"
            + fence + "python\n"
            "def demo():\n"
            "    x = ()  # consecutive  spaces and unpaired ` inside fence are ignored\n"
            + fence + "\n\n"
            "# ⚪ [NEW] F2: Clean prerequisite task\n\n"
            "- Simple valid body.\n"
        )
        (proj / "TODO.md").write_text(valid_todo, encoding="utf-8")
        r_ok = self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)
        self.assertIn("OK", r_ok.stdout)

        # Invalid Markdown & swallowed shell expansion artifacts in TODO.md and TODO_ARCHIVE.md
        cases = [
            (
                "unclosed_fence",
                "# ⚪ [NEW] F1: Unclosed fence task\n\n- Intro\n" + fence + "bash\necho hi\n",
                "unclosed fenced code block",
            ),
            (
                "unpaired_backtick_body",
                "# ⚪ [NEW] F1: Clean title\n\n- Broken `inline code span\n- Next bullet\n",
                "unpaired inline backtick",
            ),
            (
                "unpaired_backtick_heading",
                "# ⚪ [NEW] F1: Heading with `unclosed span\n\n- Clean body.\n",
                "unpaired inline backtick",
            ),
            (
                "empty_code_span",
                "# ⚪ [NEW] F1: Clean title\n\n- Swallowed variable inside `` backticks.\n",
                "empty inline code span",
            ),
            (
                "empty_parens_body",
                "# ⚪ [NEW] F1: Clean title\n\n- Update `src/parser.py` () to reject artifacts.\n",
                "empty '()'",
            ),
            (
                "empty_brackets_body",
                "# ⚪ [NEW] F1: Clean title\n\n- Missing link label [] after expansion.\n",
                "empty '[]'",
            ),
            (
                "consecutive_spaces_heading",
                "# ⚪ [NEW] F1: Fix  parser after vanished token\n\n- Clean body.\n",
                "consecutive spaces in prose",
            ),
            (
                "consecutive_spaces_body",
                "# ⚪ [NEW] F1: Clean title\n\n- Update  to handle missing command substitution.\n",
                "consecutive spaces in prose",
            ),
            (
                "space_before_comma",
                "# ⚪ [NEW] F1: Clean title\n\n- Update , then rebuild.\n",
                "space before punctuation",
            ),
            (
                "space_before_period",
                "# ⚪ [NEW] F1: Clean title\n\n- Check the output .\n",
                "space before punctuation",
            ),
            (
                "space_before_colon",
                "# ⚪ [NEW] F1: Clean title\n\n- Target file : `src/parser.py`.\n",
                "space before punctuation",
            ),
            (
                "space_before_semicolon",
                "# ⚪ [NEW] F1: Clean title\n\n- First clause ; second clause.\n",
                "space before punctuation",
            ),
        ]
        for label, bad_text, expected_err in cases:
            with self.subTest(label=label):
                (proj / "TODO.md").write_text(bad_text, encoding="utf-8")
                r_bad = self._run([str(SCRIPT), "--check"], cwd=str(proj))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)
                self.assertIn(expected_err, r_bad.stderr)
                self.assertIn("-b '...'", r_bad.stderr)
                self.assertIn("<<'EOF'", r_bad.stderr)

    def test_normalize_task_section_markdown(self):
        mod = self.todo_md_mod
        fence = chr(96) * 3

        raw_lines = [
            r'# 🎯 [NEXT] F1: Normalize `cmd \`<id>\` arg`.  Second sentence — *Note `\`<sha12>\``.  Extra*',
            "",
            r'- Single-line escaped backticks: `run --done s1 -m "closed (\`<sha12>\`)"` and `\`<edge>\``.',
            r'- Leading/trailing escaped backticks: `\`<start>\` tail` and `head \`<end>\``.',
            r'- Multiple escaped pairs: `run \`<a1>\` then \`<b2>\` ok`.',
            r'- Wrapped 2-line span: `first line \`<sha12>\`',
            r'  second line` in the same bullet.',
            r'- Wrapped starting with escaped backtick: `\`<sha12>\`',
            r'  second line` in the same bullet.',
            r'- Sentence double spaces: First sentence.  Second sentence!   3rd sentence?  "Quoted" and  `code.  keep`.',
            r'- Punctuation before parens/brackets/backticks: Done.  (Next) and ok!  [Ref] and check?  `cmd`.',
            r'- Trailing-backslash spans stay untouched: (`\` and `\\`) and prose \`ok\`.',
            r'| Table Col 1.  Keep | `cell \`<x>\` ok` |',
            fence + "bash",
            r'echo `foo \`bar\` baz`',
            "# Inside fence.  Two spaces stay untouched",
        ]
        norm_lines = mod.normalize_task_section_markdown(raw_lines)

        self.assertEqual(
            norm_lines[0],
            "# 🎯 [NEXT] F1: Normalize ``cmd `<id>` arg``. Second sentence — *Note `` `<sha12>` ``. Extra*",
        )
        self.assertEqual(
            norm_lines[2],
            '- Single-line escaped backticks: ``run --done s1 -m "closed (`<sha12>`)"`` and `` `<edge>` ``.',
        )
        self.assertEqual(
            norm_lines[3],
            "- Leading/trailing escaped backticks: `` `<start>` tail`` and ``head `<end>` ``.",
        )
        self.assertEqual(
            norm_lines[4],
            "- Multiple escaped pairs: ``run `<a1>` then `<b2>` ok``.",
        )
        self.assertEqual(
            norm_lines[5],
            "- Wrapped 2-line span: ``first line `<sha12>`",
        )
        self.assertEqual(
            norm_lines[6],
            "  second line`` in the same bullet.",
        )
        self.assertEqual(
            norm_lines[7],
            "- Wrapped starting with escaped backtick: `` `<sha12>`",
        )
        self.assertEqual(
            norm_lines[8],
            "  second line`` in the same bullet.",
        )
        self.assertEqual(
            norm_lines[9],
            '- Sentence double spaces: First sentence. Second sentence! 3rd sentence? "Quoted" and  `code.  keep`.',
        )
        self.assertEqual(
            norm_lines[10],
            "- Punctuation before parens/brackets/backticks: Done. (Next) and ok! [Ref] and check? `cmd`.",
        )
        self.assertEqual(
            norm_lines[11],
            r"- Trailing-backslash spans stay untouched: (`\` and `\\`) and prose \`ok\`.",
        )
        self.assertEqual(
            norm_lines[12],
            "| Table Col 1.  Keep | ``cell `<x>` ok`` |",
        )
        self.assertEqual(norm_lines[13], fence + "bash")
        self.assertEqual(norm_lines[14], r"echo `foo \`bar\` baz`")
        self.assertEqual(norm_lines[15], "# Inside fence.  Two spaces stay untouched")
        self.assertEqual(norm_lines[16], fence)

        # Line 9 still has mid-sentence 'and  `code.  keep`' which validate_task_section_markdown catches
        errs_with_mid = mod.validate_task_section_markdown(norm_lines, tid="F1")
        self.assertEqual(len(errs_with_mid), 1)
        self.assertIn("consecutive spaces in prose", errs_with_mid[0])

        # Fix the mid-sentence double space and verify the normalized section validates cleanly
        clean_lines = list(norm_lines)
        clean_lines[9] = clean_lines[9].replace("and  `code.  keep`", "and `code.  keep`")
        self.assertEqual(mod.validate_task_section_markdown(clean_lines, tid="F1"), [])

    def test_archive_optional_reads_and_check_in_default_and_file_mode(self):
        # 1. Default directory mode with only TODO.md and no TODO_ARCHIVE.md on disk
        no_arch_dir = self.tmp / "no_arch_repo"
        no_arch_dir.mkdir()
        todo_p = no_arch_dir / "TODO.md"
        arch_p = no_arch_dir / "TODO_ARCHIVE.md"
        todo_p.write_text(
            "# 🎯 [NEXT] F1: Active without archive\n\n- First line.\n\n"
            "# ⚪ [NEW] F2: Dependent task\n- Depends on: F1\n\n- Second line.\n",
            encoding="utf-8",
        )
        self.assertFalse(arch_p.exists())

        for ro_args in (
            [],
            ["-t"],
            ["-r"],
            ["-l"],
            ["--overview"],
            ["--full"],
            ["F1"],
            ["F2", "-F"],
            ["--next-id"],
            ["--last-id"],
            ["--ids"],
            ["--projects"],
            ["--check"],
        ):
            with self.subTest(ro_args=ro_args):
                proc = self._run([str(SCRIPT), *ro_args], cwd=str(no_arch_dir), check=True)
                self.assertFalse(arch_p.exists(), msg=f"read-only {ro_args!r} must not create TODO_ARCHIVE.md")
                self.assertTrue(proc.stdout.strip())
        proc_b = self._run([str(SCRIPT), "-B", "F1"], cwd=str(no_arch_dir), check=True)
        self.assertTrue(arch_p.is_file())
        self.assertTrue(proc_b.stdout.strip())

        # 2. Standalone -f <stem>.md without <stem>_ARCHIVE.md on disk
        custom_md = self.tmp / "ad_hoc_plan.md"
        custom_arch = self.tmp / "ad_hoc_plan_ARCHIVE.md"
        custom_md.write_text(
            "# 🎯 [NEXT] D1: Standalone design item\n\n- Details.\n",
            encoding="utf-8",
        )
        for ro_args in (
            ["-f", str(custom_md)],
            ["-f", str(custom_md), "-l"],
            ["-f", str(custom_md), "--overview"],
            ["-f", str(custom_md), "D1"],
            ["-f", str(custom_md), "--check"],
        ):
            with self.subTest(custom_ro_args=ro_args):
                proc = self._run([str(SCRIPT), *ro_args], check=True)
                self.assertFalse(custom_arch.exists())
                self.assertIn("OK" if "--check" in ro_args else "D1", proc.stdout)

    def test_uniform_comma_semicolon_branch_parsing_and_hold_review_transitions(self):
        proj = self.tmp / "proj_branches_hold"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        for idx in range(1, 5):
            self._run([str(SCRIPT), "--add", "F", f"Task {idx}"], cwd=str(proj), check=True)

        # "F1, F2, F3 -> F4" parses unambiguously into 3 independent branches: [F1], [F2], and [F3 -> F4]
        self._run(
            [str(SCRIPT), "--add", "F", "Linear branch target", "--depends", "F1, F2, F3 -> F4"],
            cwd=str(proj),
            check=True,
        )
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `F1`, `F2`, `F3 -> F4`", todo_txt)
        # In Quest-Log chain for F5, F4 is only blocked by F3 (not by F1 or F2)
        r_ql = self._run([str(SCRIPT), "F5", "-F"], cwd=str(proj), check=True)
        ql_rows = self._table_rows(r_ql.stdout)
        self.assertIn("🔒 blocked by: F3", ql_rows["F4"])
        self.assertNotIn("F1", ql_rows["F4"])
        self.assertNotIn("F2", ql_rows["F4"])

        # Explicit HOLD review transition rules:
        # - Place F1, F2, F3 on HOLD
        self._run([str(SCRIPT), "--status", "F1,F2,F3", "HOLD", "-m", "waiting on upstream"], cwd=str(proj), check=True)
        # 1) Satisfied & fully scoped HOLD task -> promote to 🎯 [NEXT] (--promote <ID> -m ...)
        self._run([str(SCRIPT), "--promote", "F1", "-m", "upstream ready and scoped"], cwd=str(proj), check=True)
        # 2) Satisfied & unscoped HOLD task -> move to ⚪ [NEW] (--status <ID> NEW -m ...)
        self._run([str(SCRIPT), "--status", "F2", "NEW", "-m", "unblocked, needs scoping"], cwd=str(proj), check=True)
        # 3) Still waiting -> update waiting note in place (--status <ID> HOLD -m ...)
        self._run([str(SCRIPT), "--status", "F3", "HOLD", "-m", "still waiting on v2 endpoint"], cwd=str(proj), check=True)

        updated_todo = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F1: Task 1\n\n> - **Note:** upstream ready and scoped", updated_todo)
        self.assertIn("### ⚪ [NEW] F2: Task 2\n\n> - **Note:** unblocked, needs scoping", updated_todo)
        self.assertIn("### ⏸️ [HOLD] F3: Task 3\n\n> - **Note:** still waiting on v2 endpoint", updated_todo)

    def test_three_part_v2_card_parsing_metadata_dividers_and_dual_v1_compat(self):
        mod = self.todo_md_mod
        fence = chr(96) * 3
        proj = self.tmp / "v2_dual_proj"
        proj.mkdir()
        todo_text = (
            "### 🔵 [WIP] D1: Core schema design\n"
            "> - **Note:** active schema work\n"
            "\n"
            "Design the three-part card contract.\n"
            "\n"
            "#### Key Invariants\n"
            "\n"
            "- Keep cards self-contained.\n"
            "\n"
            "---\n"
            "\n"
            "### 🎯 [NEXT] F1: Implement parser\n"
            "> - **Note:** queued next\n"
            "> - **Depends on:** `D1`, `B1 -> B2`\n"
            "\n"
            "Implement dual-read parsing:\n"
            "\n"
            + fence + "yaml\n"
            "---\n"
            "### 🎯 [NEXT] F99: Fenced sample card\n"
            "---\n"
            + fence + "\n"
            "\n"
            "#### Subheading With F88 Token\n"
            "\n"
            "#### F77: Subheading looking like ID\n"
            "\n"
            "---\n"
            "\n"
            "# ⚪ [NEW] B2: Legacy v1 stage two — *legacy inline note*\n"
            "- Depends on: B1\n"
            "\n"
            "- Legacy bullet body.\n"
            "\n"
            "---\n"
        )
        arch_text = (
            "### ✅ [DONE] B1: Completed v2 prereq\n"
            "> - **Note:** 2026-12-17, abc1234\n"
            "\n"
            "Resolved prerequisite.\n"
            "\n"
            "---\n"
            "\n"
            "# ❌ [CANCELED] L1: Legacy archived task — *2026-12-10, superseded*\n"
            "\n"
            "Old body.\n"
        )
        (proj / "TODO.md").write_text(todo_text, encoding="utf-8")
        (proj / "TODO_ARCHIVE.md").write_text(arch_text, encoding="utf-8")

        tasks = mod.parse_tasks_in_text(todo_text, "TODO.md")
        self.assertEqual([t["id"] for t in tasks], ["D1", "F1", "B2"])
        d1, f1, b2 = tasks
        self.assertEqual(d1["title"], "Core schema design")
        self.assertEqual(d1["note"], "active schema work")
        self.assertFalse(str(d1["section"]).endswith("---"))
        self.assertIn("#### Key Invariants", str(d1["body"]))
        self.assertNotIn("> - **Note:**", str(d1["body"]))

        self.assertEqual(f1["title"], "Implement parser")
        self.assertEqual(f1["note"], "queued next")
        self.assertFalse(str(f1["section"]).endswith("---"))
        self.assertIn("---\n### 🎯 [NEXT] F99: Fenced sample card", str(f1["body"]))
        self.assertEqual(mod.parse_task_dependencies(str(f1["section"])), ["D1", "B1", "B2"])
        clauses, errs = mod.parse_dependency_clauses(str(f1["section"]))
        self.assertEqual(errs, [])
        self.assertEqual(clauses, [[["D1"]], [["B1"], ["B2"]]])

        self.assertEqual(b2["title"], "Legacy v1 stage two")
        self.assertEqual(b2["note"], "legacy inline note")
        self.assertEqual(b2["body"], "- Legacy bullet body.")
        self.assertFalse(str(b2["section"]).endswith("---"))

        # Plain and per-token backticked > - **Depends on:** variants also parse cleanly
        plain_clauses, plain_errs = mod.parse_dependency_clauses(
            "### ⚪ [NEW] F5: Plain\n> - **Depends on:** D1 -> F1, `B1` -> `B2`\n"
        )
        self.assertEqual(plain_errs, [])
        self.assertEqual(plain_clauses, [[["D1"], ["F1"]], [["B1"], ["B2"]]])

        # highest_ids_in_use counts ### and # task headings while ignoring #### F77: body subheadings
        self.assertEqual(mod.highest_ids_in_use(proj), {"D": 1, "F": 1, "B": 2, "L": 1})

        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)
        r_ql = self._run([str(SCRIPT)], cwd=str(proj), check=True)
        ql_rows = self._table_rows(r_ql.stdout)
        self.assertIn("Core schema design — *active schema work*", ql_rows["D1"])
        self.assertIn("🔒 blocked by: D1, B2", ql_rows["F1"])
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(proj), check=True).stdout.strip(), "D1")

    def test_v2_markdown_normalization_subheadings_and_validation_errors(self):
        mod = self.todo_md_mod
        fence = chr(96) * 3
        proj = self.tmp / "v2_validate_proj"
        proj.mkdir()
        (proj / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")

        # Valid free-form v2 card with prose paragraphs, > quote, lists, checklists, tables, fences, and ####+ subheadings
        valid_v2 = (
            "### 🎯 [NEXT] F1: Valid v2 card\n"
            "> - **Note:** target 2026-12-30\n"
            "> - **Depends on:** `F2`\n"
            "\n"
            "Free-form introductory paragraph.\n"
            "Wrapped continuation line.\n"
            "\n"
            "> Regular prose blockquote with `inline_code()`.\n"
            "\n"
            "#### Architecture Details\n"
            "\n"
            "- [x] Completed checklist item\n"
            "- [ ] Pending checklist item\n"
            "\n"
            "##### Matrix\n"
            "\n"
            "| Key | Value  |\n"
            "| :-- | :----- |\n"
            "| a   | `x  y` |\n"
            "\n"
            + fence + "markdown\n"
            "# H1 inside fence is allowed\n"
            "## H2 inside fence is allowed\n"
            "### H3 inside fence is allowed\n"
            + fence + "\n"
            "\n"
            "---\n"
            "\n"
            "### ⚪ [NEW] F2: Clean v2 dependency\n"
            "\n"
            "Simple prose body.\n"
        )
        (proj / "TODO.md").write_text(valid_v2, encoding="utf-8")
        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)

        # Normalization handles ### headings, > blockquote boundaries, and #### subheadings
        norm = mod.normalize_task_section_markdown([
            r"### 🎯 [NEXT] F1: Title `\`<id>\``.  Next",
            r"> - **Note:** Note `\`<sha>\``.  Second",
            "> - **Depends on:** `F2`",
            "",
            r"#### Subheading `\`<tag>\``.  More",
        ])
        self.assertEqual(norm[0], "### 🎯 [NEXT] F1: Title `` `<id>` ``. Next")
        self.assertEqual(norm[1], "> - **Note:** Note `` `<sha>` ``. Second")
        self.assertEqual(norm[2], "> - **Depends on:** `F2`")
        self.assertEqual(norm[4], "#### Subheading `` `<tag>` ``. More")

        # Rejection cases: #, ##, ### in body; unpaired backtick across > lines; empty > - **Depends on:**; stale > - **Note:** date
        bad_cases = [
            (
                "body_h1",
                "### 🎯 [NEXT] F1: Task\n\n# Body H1\n",
                "disallowed '#' heading in task body",
            ),
            (
                "body_h2",
                "### 🎯 [NEXT] F1: Task\n\n## Body H2\n",
                "disallowed '##' heading in task body",
            ),
            (
                "body_h3",
                "### 🎯 [NEXT] F1: Task\n\n### Body H3\n",
                "disallowed '###' heading in task body",
            ),
            (
                "top_invalid_h2",
                "## 🎯 [NEXT] F1: Wrong heading level\n",
                "invalid task heading format",
            ),
            (
                "unpaired_tick_in_blockquote_boundary",
                "### 🎯 [NEXT] F1: Task\n> - **Note:** broken `span\n> - **Depends on:** `F1`\n",
                "unpaired inline backtick",
            ),
            (
                "empty_v2_depends",
                "### 🎯 [NEXT] F1: Task\n> - **Depends on:**\n\nBody.\n",
                "empty Depends on: line",
            ),
            (
                "stale_v2_note_date",
                "### ⚪ [NEW] F1: Reverted v2 task\n> - **Note:** 2026-11-18, commit abc1234\n\nBody.\n",
                "retains completion date note '> - **Note:** 2026-11-18, commit abc1234'",
            ),
        ]
        for label, bad_md, expected in bad_cases:
            with self.subTest(label=label):
                (proj / "TODO.md").write_text(bad_md, encoding="utf-8")
                r_bad = self._run([str(SCRIPT), "--check"], cwd=str(proj))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)
                self.assertIn(expected, r_bad.stderr)

        # Archived DONE/CANCELED v2 tasks in TODO_ARCHIVE.md are allowed to carry ISO date > - **Note:** metadata
        (proj / "TODO.md").write_text(
            "### 🎯 [NEXT] F1: Active v2 task\n> - **Note:** active work\n\nBody.\n",
            encoding="utf-8",
        )
        (proj / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F9: Archived v2 task\n> - **Note:** 2026-11-18, commit abc1234\n\nArchived body.\n",
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)


    def test_compact_archive_dual_read_escaped_notes_ids_and_validation(self):
        mod = self.todo_md_mod
        fence = chr(96) * 3
        self.assertEqual(mod.ARCHIVE_FULL_CARD_LIMIT, 20)
        self.assertIsNotNone(
            mod.COMPACT_ARCHIVE_LINE_RE.match(
                r"- ✅ [DONE] F12: Ship compact parser — *2026-12-18, TODO\*.md* · depends: `D1`, `B1 -> B2`"
            )
        )

        proj = self.tmp / "compact_parse_proj"
        proj.mkdir()
        todo_md = (
            "### 🎯 [NEXT] F41: Active card above compact archive\n\n"
            "> - **Depends on:** `F40`, `D9`\n\n"
            "Active body referencing:\n\n"
            + fence + "markdown\n"
            "- ✅ [DONE] F999: Fenced example must not be parsed or rejected\n"
            + fence + "\n\n"
            "#### F888: Subheading must not count as task ID\n"
        )
        arch_md = (
            "### ✅ [DONE] F40: Recent full archive card\n\n"
            "> - **Depends on:** `D9`\n"
            "> - **Note:** 2026-12-18, full card\n\n"
            "Full card body preserved.\n\n"
            "---\n\n"
            r"- ✅ [DONE] D9: Handle ` · depends: <clauses>` & ` — *note*` — *2026-12-17, glob TODO\*.md & D\*/L\** · depends: `B4 -> P12`" + "\n"
            "- ❌ [CANCELED] P12: Dropped prototype — *2026-12-16, superseded*\n"
            "- ✅ [DONE] B4: Root bugfix\n"
        )
        (proj / "TODO.md").write_text(todo_md, encoding="utf-8")
        (proj / "TODO_ARCHIVE.md").write_text(arch_md, encoding="utf-8")

        self.assertEqual(mod.highest_ids_in_use(proj), {"F": 41, "D": 9, "P": 12, "B": 4})
        self.assertEqual(mod.next_free_id(proj, "P"), "P13")
        self.assertEqual(mod.next_free_id(proj, "D"), "D10")

        arch_tasks = mod.parse_tasks_in_text(arch_md, "TODO_ARCHIVE.md")
        self.assertEqual([t["id"] for t in arch_tasks], ["F40", "D9", "P12", "B4"])
        self.assertEqual(arch_tasks[0]["body"], "Full card body preserved.")
        d_nine = arch_tasks[1]
        self.assertEqual(d_nine["title"], "Handle ` · depends: <clauses>` & ` — *note*`")
        self.assertEqual(d_nine["note"], "2026-12-17, glob TODO*.md & D*/L*")
        self.assertEqual(d_nine["body"], "")
        self.assertEqual(d_nine["metadata"], "")
        clauses, dep_errs = mod.parse_dependency_clauses(str(d_nine["section"]))
        self.assertEqual(dep_errs, [])
        self.assertEqual(clauses, [[["B4"], ["P12"]]])
        self.assertEqual(mod.parse_task_dependencies(str(d_nine["section"])), ["B4", "P12"])

        # Active TODO.md stays strictly multi-line cards in parse_tasks_in_text
        active_with_bullet = (
            "- ✅ [DONE] F1: Ignored standalone compact in active\n\n"
            "### 🎯 [NEXT] F2: Real active card\n\n"
            "- ✅ [DONE] F3: Treated as body line by active parser\n"
        )
        act_parsed = mod.parse_tasks_in_text(active_with_bullet, "TODO.md")
        self.assertEqual([t["id"] for t in act_parsed], ["F2"])
        self.assertIn("- ✅ [DONE] F3:", str(act_parsed[0]["body"]))

        # Both default TODO_ARCHIVE.md and standalone -f <stem>_ARCHIVE.md pass --check
        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)
        custom_act = self.tmp / "roadmap.md"
        custom_arch = self.tmp / "roadmap_ARCHIVE.md"
        custom_act.write_text("### 🎯 [NEXT] F2: Custom active\n\n> - **Depends on:** `F1`\n", encoding="utf-8")
        custom_arch.write_text("- ✅ [DONE] F1: Custom compact prereq — *2026-12-18*\n", encoding="utf-8")
        self._run([str(SCRIPT), "-f", str(custom_act), "--check"], check=True)

        # Validation negative cases across TODO.md and TODO_ARCHIVE.md
        bad_dir = self.tmp / "compact_bad_proj"
        bad_dir.mkdir()
        clean_todo = "### 🎯 [NEXT] F10: Clean active\n\nActive body.\n"
        bad_cases = [
            (
                "compact_in_todo_top",
                "- ✅ [DONE] F1: Compact in active\n",
                "",
                "compact single-line task F1 is not allowed in TODO.md",
            ),
            (
                "compact_in_todo_after_card",
                clean_todo + "\n- ✅ [DONE] F1: Compact below active card\n",
                "",
                "compact single-line task F1 is not allowed in TODO.md",
            ),
            (
                "mismatched_emoji",
                clean_todo,
                "- ❌ [DONE] F1: Wrong emoji — *2026-12-18*\n",
                "mismatched emoji ❌ for status [DONE]",
            ),
            (
                "non_archived_status",
                clean_todo,
                "- 🎯 [NEXT] F1: Active status in archive\n",
                "non-archived status [NEXT] on task F1 in TODO_ARCHIVE.md",
            ),
            (
                "duplicate_id_across_files",
                clean_todo,
                "- ✅ [DONE] F10: Duplicate of active ID\n",
                "duplicate task ID F10",
            ),
            (
                "duplicate_id_in_compact_archive",
                clean_todo,
                "- ✅ [DONE] F1: First\n- ❌ [CANCELED] F1: Second\n",
                "duplicate task ID F1",
            ),
            (
                "unbalanced_parens_title",
                clean_todo,
                "- ✅ [DONE] F1: Broken (paren title — *2026-12-18*\n",
                "truncated/malformed task heading title",
            ),
            (
                "empty_brackets_title",
                clean_todo,
                "- ✅ [DONE] F1: Broken [] bracket title — *2026-12-18*\n",
                "empty '[]'",
            ),
            (
                "unclosed_custom_note_without_date",
                clean_todo,
                "- ✅ [DONE] F1: Title — *unclosed custom note\n",
                "truncated/malformed task heading title",
            ),
            (
                "unclosed_note_asterisk",
                clean_todo,
                "- ✅ [DONE] F1: Title — *2026-12-18 unclosed\n",
                "truncated/malformed task heading title",
            ),
            (
                "unpaired_backtick_in_title",
                clean_todo,
                "- ✅ [DONE] F1: Title `unclosed — *2026-12-18* · depends: `F2`\n- ✅ [DONE] F2: Dep\n",
                "unpaired inline backtick",
            ),
            (
                "unpaired_backtick_in_note",
                clean_todo,
                "- ✅ [DONE] F1: Title — *2026-12-18 `unclosed* · depends: `F2`\n- ✅ [DONE] F2: Dep\n",
                "unpaired inline backtick",
            ),
            (
                "empty_depends_suffix",
                clean_todo,
                "- ✅ [DONE] F1: Title · depends:\n",
                "dependency syntax error: empty Depends on: line",
            ),
            (
                "malformed_depends_clause",
                clean_todo,
                "- ✅ [DONE] F1: Title · depends: `F2 ->`\n- ✅ [DONE] F2: Dep\n",
                "dependency syntax error",
            ),
            (
                "missing_depends_ref",
                clean_todo,
                "- ✅ [DONE] F1: Title · depends: `F99`\n",
                "depends on missing task 'F99'",
            ),
            (
                "orphan_line_after_compact_entry",
                clean_todo,
                "- ✅ [DONE] F1: Compact entry\nStray body line that must not be swallowed.\n",
                "orphan line outside task entries",
            ),
            (
                "orphan_line_before_first_task",
                clean_todo,
                "Stray preamble line\n- ✅ [DONE] F1: Compact entry\n",
                "orphan line outside task entries",
            ),
            (
                "unclosed_note_with_escaped_glob",
                clean_todo,
                r"- ✅ [DONE] F1: Title — *2026-12-18, glob TODO\*.md unclosed" + "\n",
                "truncated/malformed task heading title",
            ),
            (
                "unclosed_trailing_note_after_closed_emphasis",
                clean_todo,
                "- ✅ [DONE] F1: Fix — *italic* — *2026-12-18 unclosed · depends: `F2`\n- ✅ [DONE] F2: Dep\n",
                "truncated/malformed task heading title",
            ),
        ]
        for label, t_txt, a_txt, expected_err in bad_cases:
            with self.subTest(label=label):
                (bad_dir / "TODO.md").write_text(t_txt, encoding="utf-8")
                (bad_dir / "TODO_ARCHIVE.md").write_text(a_txt, encoding="utf-8")
                r_bad = self._run([str(SCRIPT), "--check"], cwd=str(bad_dir))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)
                self.assertIn(expected_err, r_bad.stderr)

        # Disambiguate trailing ' · depends:' from literal '· depends:' in titles/notes,
        # accept note-less titles with closed emphasis/globs after '— *', and match unescaped notes in search
        edge_proj = self.tmp / "compact_disambig_proj"
        edge_proj.mkdir()
        (edge_proj / "TODO.md").write_text(clean_todo, encoding="utf-8")
        edge_arch = "\n".join([
            "- ✅ [DONE] D1: Base prerequisite",
            "- ✅ [DONE] F1: Clean title — *2026-12-19, verified · depends: parsing* · depends: `D1`",
            "- ✅ [DONE] F2: Clean title — *2026-12-19, verified · depends: `D99` in note only*",
            "- ✅ [DONE] F3: Support · depends: clause — *2026-12-19* · depends: `D1`",
            "- ✅ [DONE] F4: Support · depends: clause · depends: `D1`",
            r"- ✅ [DONE] F5: Support \· depends: clause in parser",
            r"- ✅ [DONE] F6: Trailing backslash note — *2026-12-19, path C:\\*",
            r"- ✅ [DONE] F7: Double backslash note — *2026-12-19, path C:\\\\*",
            "- ✅ [DONE] F8: Fix — *italic* handling in parser",
            "- ✅ [DONE] F9: Ignore temp files — *.pyc and *.tmp",
            "- ✅ [DONE] F11: Ignore single glob — *.pyc",
            "- ✅ [DONE] F12: Document multiplication — * and / operators",
            r"- ✅ [DONE] F13: Glob search note — *2026-12-19, touch TODO\*.md and D\*/L\**",
            r"- ✅ [DONE] F14: Fix — *italic* \· depends: parser · depends: `D1`",
            "- ✅ [DONE] F15: Fix — *italic* · depends: parser · depends: `D1`",
            "- ✅ [DONE] F16: Support standalone pairs — *_ARCHIVE.md",
            r"- ✅ [DONE] F17: Document pointer deref — \*ptr in C",
            "- ✅ [DONE] F18: Em-dash star at end — *",
            "- ✅ [DONE] F19: Handle literal [ in character class",
        ]) + "\n"
        (edge_proj / "TODO_ARCHIVE.md").write_text(edge_arch, encoding="utf-8")
        self._run([str(SCRIPT), "--check"], cwd=str(edge_proj), check=True)

        parsed_edge = {t["id"]: t for t in mod.parse_tasks_in_text(edge_arch, "TODO_ARCHIVE.md")}
        self.assertEqual(parsed_edge["F1"]["title"], "Clean title")
        self.assertEqual(parsed_edge["F1"]["note"], "2026-12-19, verified · depends: parsing")
        self.assertEqual(mod.parse_task_dependencies(str(parsed_edge["F1"]["section"])), ["D1"])
        self.assertEqual(parsed_edge["F2"]["note"], "2026-12-19, verified · depends: `D99` in note only")
        self.assertEqual(mod.parse_task_dependencies(str(parsed_edge["F2"]["section"])), [])
        self.assertEqual(parsed_edge["F3"]["title"], "Support · depends: clause")
        self.assertEqual(parsed_edge["F3"]["note"], "2026-12-19")
        self.assertEqual(mod.parse_task_dependencies(str(parsed_edge["F3"]["section"])), ["D1"])
        self.assertEqual(parsed_edge["F4"]["title"], "Support · depends: clause")
        self.assertIsNone(parsed_edge["F4"]["note"])
        self.assertEqual(mod.parse_task_dependencies(str(parsed_edge["F4"]["section"])), ["D1"])
        self.assertEqual(parsed_edge["F5"]["title"], "Support · depends: clause in parser")
        self.assertIsNone(parsed_edge["F5"]["note"])
        self.assertEqual(mod.parse_task_dependencies(str(parsed_edge["F5"]["section"])), [])
        self.assertEqual(parsed_edge["F6"]["note"], "2026-12-19, path C:\\")
        self.assertEqual(parsed_edge["F7"]["note"], "2026-12-19, path C:\\\\")
        self.assertEqual(parsed_edge["F8"]["title"], "Fix — *italic* handling in parser")
        self.assertIsNone(parsed_edge["F8"]["note"])
        self.assertEqual(parsed_edge["F9"]["title"], "Ignore temp files — *.pyc and *.tmp")
        self.assertIsNone(parsed_edge["F9"]["note"])
        for fid in ("F14", "F15"):
            self.assertEqual(parsed_edge[fid]["title"], "Fix — *italic* · depends: parser")
            self.assertIsNone(parsed_edge[fid]["note"])
            self.assertEqual(mod.parse_task_dependencies(str(parsed_edge[fid]["section"])), ["D1"])
        self.assertEqual(parsed_edge["F16"]["title"], "Support standalone pairs — *_ARCHIVE.md")
        self.assertIsNone(parsed_edge["F16"]["note"])
        self.assertEqual(parsed_edge["F17"]["title"], "Document pointer deref — *ptr in C")
        self.assertIsNone(parsed_edge["F17"]["note"])
        self.assertEqual(parsed_edge["F18"]["title"], "Em-dash star at end — *")
        self.assertIsNone(parsed_edge["F18"]["note"])
        self.assertEqual(parsed_edge["F19"]["title"], "Handle literal [ in character class")
        self.assertIsNone(parsed_edge["F19"]["note"])
        self.assertFalse(hasattr(mod, "_COMPACT_LITERAL_DEPENDS_AT_RE"))

        # Unescaped note and unescaped title match -s / search_tasks patterns
        for pat_str, expected_id in (
            (r"TODO\*\.md", "F13"),
            (r"D\*/L\*", "F13"),
            (r"path C:\\$", "F6"),
            (r"Support · depends: clause in parser", "F5"),
        ):
            with self.subTest(pat=pat_str):
                found_ids = [t["id"] for t in mod.search_tasks(edge_proj, pat_str, include_archive=True)]
                self.assertIn(expected_id, found_ids)


    def test_malformed_task_heading_card_isolation_and_diagnostics(self):
        mod = self.todo_md_mod
        fence = chr(96) * 3
        proj = self.tmp / "malformed_headings_proj"
        proj.mkdir()
        (proj / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")

        # 1. Card boundary isolation in parse_tasks_in_text (with and without '---' dividers)
        after_valid_no_hr = (
            "### 🎯 [NEXT] F28: Preceding valid task\n"
            "> - **Note:** keep clean\n\n"
            "Valid body of F28.\n\n"
            "### ⚪ [NEW] F27 (Phase 1a): First composite phase\n"
            "> - **Depends on:** `F27 (Phase 2)`\n"
            "> - **Note:** leaked note\n\n"
            "Malformed phase 1a body.\n\n"
            "### ⚪ [NEW] F27 (Phase 2): Second composite phase\n"
            "> - **Depends on:** `F28`\n\n"
            "Malformed phase 2 body.\n\n"
            "### ⚪ [NEW] F29: Trailing valid task\n\n"
            "Trailing valid body.\n"
        )
        parsed = mod.parse_tasks_in_text(after_valid_no_hr, "TODO.md")
        self.assertEqual([t["id"] for t in parsed], ["F28", "F29"])
        self.assertEqual(parsed[0]["note"], "keep clean")
        self.assertEqual(parsed[0]["body"], "Valid body of F28.")
        self.assertEqual(mod.parse_task_dependencies(str(parsed[0]["section"])), [])
        self.assertNotIn("Phase 1a", str(parsed[0]["section"]))
        self.assertNotIn("Depends on", str(parsed[0]["section"]))

        # Preceding '---' divider also isolates trailing orphan prose/headings from F28
        with_hr_orphan = (
            "### 🎯 [NEXT] F28: Valid before divider\n\n"
            "Clean body.\n\n"
            "---\n\n"
            "> - **Depends on:** `F999`\n"
            "Orphan block below divider.\n"
        )
        parsed_hr = mod.parse_tasks_in_text(with_hr_orphan, "TODO.md")
        self.assertEqual([t["id"] for t in parsed_hr], ["F28"])
        self.assertEqual(parsed_hr[0]["body"], "Clean body.")
        self.assertEqual(mod.parse_task_dependencies(str(parsed_hr[0]["section"])), [])

        # Top-of-file malformed card (even containing fenced valid-looking card examples) isolates cleanly
        top_malformed = (
            "### ⚪ [NEW] F27 (Phase 1a): Top composite card\n"
            "> - **Depends on:** `F28`\n\n"
            + fence + "markdown\n### 🎯 [NEXT] F99: Fenced sample inside malformed card\n" + fence + "\n\n"
            "---\n\n"
            "### 🎯 [NEXT] F28: Real valid card\n\n"
            "Real body.\n"
        )
        parsed_top = mod.parse_tasks_in_text(top_malformed, "TODO.md")
        self.assertEqual([t["id"] for t in parsed_top], ["F28"])

        # Archive file: legitimate prose bullets stay inside full v2 archive cards without splitting or orphan errors,
        # while genuine malformed compact task-heading shapes still terminate the card.
        legit_prose_bullets = [
            "- [x] Checklist stays inside F40",
            "- **Note:** [WIP] prose stays inside F40",
            "- ✅ All unit tests pass",
            "- ❌ Never force-push",
            "- `[REVIEW]` tasks sit ahead of `NEXT`",
            "- [WIP] active work item",
            "- [WIP] note: handle empty input",
            "- [Stage 1] gate: verify passing checks",
            "- `[CLI]` option: prints help",
            "- [Note] edge case: handle empty input",
            "- [Note] F1: prose cross-reference",
            "- `[DONE]` F27: inline-code doc reference",
            "- ✅ Step 1: verify passing checks",
            "- ✅ [Documentation](https://example.com)",
            "- 日本語 `[REVIEW]` token in prose",
            "- → `[REVIEW]` transition prose",
            "- [WIP] 2",
        ]
        for prose_b in legit_prose_bullets:
            with self.subTest(prose_bullet=prose_b):
                self.assertFalse(
                    mod.is_malformed_task_heading_candidate(prose_b, allow_compact=True, at_top_level=False)
                )
                self.assertFalse(
                    mod.is_malformed_task_heading_candidate(prose_b, allow_compact=True, at_top_level=True)
                )
        arch_clean_v2 = "### ✅ [DONE] F40: Full archive card\n\n" + "\n".join(legit_prose_bullets) + "\n"
        parsed_clean_arch = mod.parse_tasks_in_text(arch_clean_v2, "TODO_ARCHIVE.md")
        self.assertEqual([t["id"] for t in parsed_clean_arch], ["F40"])
        for prose_b in legit_prose_bullets:
            self.assertIn(prose_b, str(parsed_clean_arch[0]["body"]))
        self.assertEqual(mod.scan_unparsed_text_errors(arch_clean_v2, "TODO_ARCHIVE.md", is_archive=True), [])
        self.assertEqual(
            mod.validate_task_section_markdown(
                arch_clean_v2.splitlines(), tid="F40", fname="TODO_ARCHIVE.md", start_lineno=1
            ),
            [],
        )

        arch_mixed = arch_clean_v2 + "- ✅ [DONE] F27 (Phase 1a): Malformed compact entry\n"
        parsed_arch = mod.parse_tasks_in_text(arch_mixed, "TODO_ARCHIVE.md")
        self.assertEqual([t["id"] for t in parsed_arch], ["F40"])
        for prose_b in legit_prose_bullets:
            self.assertIn(prose_b, str(parsed_arch[0]["body"]))
        self.assertNotIn("F27 (Phase 1a)", str(parsed_arch[0]["section"]))

        # 2. todo --check reports explicit file:line diagnostics without blaming F28's dependencies or body subheadings
        (proj / "TODO.md").write_text(after_valid_no_hr, encoding="utf-8")
        r_chk = self._run([str(SCRIPT), "--check"], cwd=str(proj))
        self.assertEqual(r_chk.returncode, 1)
        self.assertIn("TODO.md:6: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'", r_chk.stderr)
        self.assertIn("expected <A-Z><number>, e.g. F27", r_chk.stderr)
        self.assertIn("TODO.md:12: invalid task heading format: unsupported task ID 'F27 (Phase 2)'", r_chk.stderr)
        self.assertNotIn("task F28", r_chk.stderr)
        self.assertNotIn("use '####' or deeper", r_chk.stderr)

        # Ordinary prose #..### headings inside a card body (no markers, no preceding ---) remain disallowed subheadings
        (proj / "TODO.md").write_text(
            "### 🎯 [NEXT] F28: Valid card\n\n### **Bold** [Note]: Prose subheading\n",
            encoding="utf-8",
        )
        r_sub = self._run([str(SCRIPT), "--check"], cwd=str(proj))
        self.assertEqual(r_sub.returncode, 1)
        self.assertIn("task F28 has disallowed '###' heading in task body (use '####' or deeper", r_sub.stderr)

        # Comprehensive malformed heading shapes at line 1 and after valid tasks
        diag_cases = [
            ("### ⚪ [NEW] f27: Lowercase ID\n", "unsupported task ID 'f27' (expected <A-Z><number>, e.g. F27)"),
            ("### ⚪ [NEW] FEAT27: Multi-letter ID\n", "unsupported task ID 'FEAT27' (expected <A-Z><number>, e.g. F27)"),
            ("### ⚪ [NEW] F27a: Suffixed ID\n", "unsupported task ID 'F27a' (expected <A-Z><number>, e.g. F27)"),
            ("### ⚪ [NEW]: Missing ID\n", "missing task ID before ':' (expected <A-Z><number>, e.g. F1)"),
            ("### ⚪ [TODO] F27: Unknown status\n", "unknown status [TODO]"),
            ("### [READY] F27: Unknown status without emoji\n", "unknown status [READY]"),
            ("### ⚪ [new] F27: Lowercase status\n", "status [new] must be uppercase [NEW]"),
            ("### ⚪ F27: Missing status bracket\n", "missing [<STATUS>] token"),
            ("### [NEW] F27: Missing emoji\n", "missing status emoji ⚪ before [NEW]"),
            ("### 🔥 [NEW] F27: Unknown emoji\n", "invalid status emoji 🔥 for [NEW] (expected ⚪)"),
            ("### ❌ [NEW] F27: Mismatched emoji\n", "mismatched emoji ❌ for status [NEW] (expected ⚪)"),
            ("### ❌ [NEW] F27 (Phase 1a): Mismatched and composite\n", "unsupported task ID 'F27 (Phase 1a)' and mismatched emoji ❌"),
            ("### ⚪ [NEW] F27\n", "missing ': <title>' after task ID F27"),
            ("### ⚪ [NEW] F27:\n", "missing ': <title>' after task ID F27"),
            ("### ⚪ [NEW]\n", "missing '<ID>: <title>' after [NEW]"),
            ("  ### 🎯 [NEXT] F27: Indented heading\n", "leading indentation ('  ') before '###'"),
            ("  ### ❌ [NEXT] F27: Indented mismatched\n", "leading indentation ('  ') before '###'"),
            ("### 🎯 [NEXT]F27: Missing space after status\n", "missing space after [NEXT]"),
            ("### ❌ [NEXT]F27: Missing space and mismatched\n", "missing space after [NEXT] and mismatched emoji ❌"),
            ("### 🎯[NEXT] F27: Missing space after emoji\n", "missing space between 🎯 and [NEXT]"),
            ("### ❌[NEXT] F27: Missing space and mismatched emoji\n", "missing space between ❌ and [NEXT] and mismatched emoji ❌"),
            ("### 🎯[NEXT]F27: Missing space both sides\n", "missing space between 🎯 and [NEXT] and after [NEXT]"),
            ("###🎯 [NEXT] F27: Missing space after hashes\n", "missing space after '###'"),
            ("### 🎯 [ NEXT ] F27: Whitespace inside status\n", "unexpected whitespace inside [ NEXT ]"),
        ]
        for pos_mode in ("top", "after_valid"):
            for bad_line, expected_msg in diag_cases:
                with self.subTest(pos=pos_mode, bad_line=bad_line.strip()):
                    prefix_block = "" if pos_mode == "top" else "### 🎯 [NEXT] F1: Valid lead\n\nBody.\n\n"
                    exp_lineno = 1 if pos_mode == "top" else 5
                    (proj / "TODO.md").write_text(prefix_block + bad_line, encoding="utf-8")
                    res = self._run([str(SCRIPT), "--check"], cwd=str(proj))
                    self.assertEqual(res.returncode, 1, msg=res.stdout)
                    self.assertIn(f"TODO.md:{exp_lineno}:", res.stderr)
                    self.assertIn(expected_msg, res.stderr)
                    self.assertNotIn("task F1 ", res.stderr)
                    if "[NEXT]" in bad_line or "[NEW]" in bad_line:
                        self.assertNotIn("missing [<STATUS>] token", res.stderr)
                    if bad_line.startswith("  "):
                        self.assertIn(":   ###", res.stderr)
                    if "❌ [NEXT]" in bad_line or "❌[NEXT]" in bad_line:
                        self.assertIn("mismatched emoji ❌ for status [NEXT] (expected 🎯)", res.stderr)

        # Archive compact whitespace/indentation diagnostics
        (proj / "TODO.md").write_text("### 🎯 [NEXT] F1: Clean active\n\nBody.\n", encoding="utf-8")
        arch_diag_cases = [
            ("- ✅ [DONE]F27: Compact missing space\n", "missing space after [DONE]"),
            ("- ❌ [DONE]F27: Compact missing space mismatched\n", "missing space after [DONE] and mismatched emoji ❌"),
            ("- ✅[DONE] F27: Compact missing space after emoji\n", "missing space between ✅ and [DONE]"),
            ("  - ✅ [DONE] F27: Indented compact\n", "leading indentation ('  ') before '-'"),
        ]
        for bad_arch, exp_arch_msg in arch_diag_cases:
            with self.subTest(bad_arch=bad_arch.strip()):
                (proj / "TODO_ARCHIVE.md").write_text(bad_arch, encoding="utf-8")
                r_arch = self._run([str(SCRIPT), "--check"], cwd=str(proj))
                self.assertEqual(r_arch.returncode, 1, msg=r_arch.stdout)
                self.assertIn("TODO_ARCHIVE.md:1:", r_arch.stderr)
                self.assertIn(exp_arch_msg, r_arch.stderr)
                self.assertNotIn("missing [<STATUS>] token", r_arch.stderr)
                if bad_arch.startswith("  "):
                    self.assertIn(":   - ✅ [DONE] F27: Indented compact", r_arch.stderr)

        # Body card-boundary validation (unfenced '---' and compact/malformed archive bullets) & discovery caching
        (proj / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        for bad_body_line, exp_body_err in (
            ("---", "disallowed '---' card divider in task body"),
            ("- ✅ [DONE] F99: Compact entry", "disallowed compact task entry F99 in task body"),
            ("- ✅ [DONE] F27 (Phase 1a): Malformed entry", "disallowed archive-heading bullet in task body"),
            ("- ✅ F27: Missing status bracket", "disallowed archive-heading bullet in task body"),
            ("- 🔥 [DONE] F27: Unknown emoji", "disallowed archive-heading bullet in task body"),
            ("- [DONE] F27: Missing emoji", "disallowed archive-heading bullet in task body"),
            ("- [DONE] F27", "disallowed archive-heading bullet in task body"),
            ("- [DONE] 27: Missing prefix and emoji", "disallowed archive-heading bullet in task body"),
            ("- [DONE]: Missing emoji and ID", "disallowed archive-heading bullet in task body"),
            ("###🎯 [NEXT] F27: No space", "disallowed '###' heading in task body"),
            ("##[WIP] F2: No space", "disallowed '##' heading in task body"),
            ("#🎯 [NEW] F3: No space", "disallowed '#' heading in task body"),
            ("###`[NEXT]` F27: Backticked spaceless", "disallowed '###' heading in task body"),
            ("##[Section] Spaceless prose heading", "disallowed '##' heading in task body"),
        ):
            with self.subTest(bad_body_line=bad_body_line):
                sec = ["### 🎯 [NEXT] F1: Card boundary test", "", "Intro.", bad_body_line, "After."]
                sec_errs = mod.validate_task_section_markdown(sec, tid="F1", fname="TODO.md", start_lineno=1)
                self.assertTrue(any(exp_body_err in e for e in sec_errs), msg=sec_errs)
                if bad_body_line.lstrip().startswith("#"):
                    self.assertFalse(
                        any("archive-heading bullet" in e for e in sec_errs),
                        msg=sec_errs,
                    )

        allowed_h4_sec = [
            "### 🎯 [NEXT] F1: Deep headings allowed",
            "",
            "####🎯 Valid H4 emoji subheading",
            "####[Stage 1] Valid H4 bracket subheading",
            "#123 issue reference at column 0",
        ]
        self.assertEqual(
            mod.validate_task_section_markdown(allowed_h4_sec, tid="F1", fname="TODO.md", start_lineno=1),
            [],
        )

        # Hand-edited TODO.md with malformed archive-heading bullet in body fails todo --check
        (proj / "TODO.md").write_text(
            "### 🎯 [NEXT] F1: Active with archive marker\n\nIntro.\n- ✅ [DONE] F27 (Phase 1a): Bad bullet\nTail.\n",
            encoding="utf-8",
        )
        r_body_chk = self._run([str(SCRIPT), "--check"], cwd=str(proj))
        self.assertEqual(r_body_chk.returncode, 1)
        self.assertIn("TODO.md:4: task F1 has disallowed archive-heading bullet in task body", r_body_chk.stderr)

        # Fenced '---' and fenced archive bullets plus indented nested bullets remain valid
        (proj / "TODO.md").write_text(
            "### 🎯 [NEXT] F1: Fenced examples\n\n"
            "- [x] Checklist ok\n"
            "  - Nested bullet ok\n\n"
            + fence + "markdown\n---\n- ✅ [DONE] F27 (Phase 1a): Fenced sample\n" + fence + "\n",
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)

        # scan_read_view_task_file_errors caches per directory within discovery_session and clears on write
        from unittest import mock
        with mod.discovery_session():
            with mock.patch.object(mod, "_iter_task_text_events", wraps=mod._iter_task_text_events) as m_scan:
                self.assertEqual(mod.scan_read_view_task_file_errors(proj), [])
                first_calls = m_scan.call_count
                self.assertGreaterEqual(first_calls, 1)
                self.assertEqual(mod.scan_read_view_task_file_errors(proj.resolve()), [])
                self.assertEqual(m_scan.call_count, first_calls)
                mod._clear_active_discovery_task_caches()
                self.assertEqual(mod.scan_read_view_task_file_errors(proj), [])
                self.assertEqual(m_scan.call_count, first_calls * 2)


if __name__ == "__main__":
    unittest.main()
