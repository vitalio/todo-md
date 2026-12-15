#!/usr/bin/env python3
"""Tests for todo parser, overview, headers, check validation, and table rendering."""

from datetime import date
import os
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestParser(TodoMdTestCase):
    def test_init_summary_priority_smart_truncation_and_check(self):
        r_init = self._run([str(SCRIPT), "--init"], check=True)
        self.assertTrue((self.tmp / "TODO.md").is_file())
        self.assertTrue((self.tmp / "TODO_ARCHIVE.md").is_file())

        # Add 6 tasks using prefix / default auto-numbering; task P1 has a multi-line body
        long_body = "\n".join(f"Detail line {i}" for i in range(1, 10))
        self._run([str(SCRIPT), "--add", "P", "Long backlog item", "-b", long_body], check=True)
        for idx in range(1, 6):
            self._run([str(SCRIPT), "--add", f"Feature {idx}", "-b", f"Body {idx}"], check=True)

        # Promote F3 to NEXT priority
        r_nxt = self._run([str(SCRIPT), "--promote", "F3", "-m", "top priority"])
        self.assertEqual(r_nxt.returncode, 0, r_nxt.stderr)
        todo_content = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertLess(todo_content.index("F3:"), todo_content.index("P1:"))
        self.assertIn("# 🎯 [NEXT] F3: Feature 3 — *top priority*", todo_content)

        # Default summary truncates long NEW task P1 (>5 tasks total), while --full shows all lines
        r_sum = self._run([str(SCRIPT), "--overview"], check=True)
        self.assertIn("Body 3", r_sum.stdout)
        self.assertIn("Detail line 1", r_sum.stdout)
        self.assertNotIn("Detail line 8", r_sum.stdout)
        self.assertIn("+8 more lines", r_sum.stdout)

        r_full = self._run([str(SCRIPT), "--full"], check=True)
        self.assertIn("Detail line 8", r_full.stdout)

        # Done automatically stamps ISO date
        today = date.today().isoformat()
        r_done = self._run([str(SCRIPT), "--done", "--archive", "F3", "-m", "abc1234"])
        self.assertEqual(r_done.returncode, 0, r_done.stderr)
        arch_txt = (self.tmp / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn(f"# ✅ [DONE] F3: Feature 3 — *{today}, abc1234*", arch_txt)

        r_chk = self._run([str(SCRIPT), "--check"])
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr)

    def test_summary_expands_first_task_when_only_new_or_hold(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run(
            [str(SCRIPT), "--add", "First new", "-b", "N1 line 1\nN1 line 2\nN1 line 3"],
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "Second new", "-b", "N2 line 1\nN2 line 2\nN2 line 3"],
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "First hold", "--status", "HOLD", "-b", "H1 line 1\nH1 line 2\nH1 line 3"],
            check=True,
        )

        # No WIP/NEXT/QUESTION -> first ordered task (F1) is expanded, subsequent NEW/HOLD are compacted
        r_only_new = self._run([str(SCRIPT), "--overview"], check=True)
        self.assertIn("N1 line 3", r_only_new.stdout)
        self.assertIn("N2 line 1", r_only_new.stdout)
        self.assertNotIn("N2 line 3", r_only_new.stdout)
        self.assertIn("todo F2", r_only_new.stdout)
        self.assertNotIn("H1 line 3", r_only_new.stdout)
        self.assertIn("todo F3", r_only_new.stdout)

        # Adding a WIP/NEXT/QUESTION task compacts all NEW/HOLD tasks including F1
        self._run(
            [str(SCRIPT), "--add", "Active question", "--status", "QUESTION", "-b", "Q1 line 1\nQ1 line 2"],
            check=True,
        )
        r_with_q = self._run([str(SCRIPT), "--overview"], check=True)
        self.assertIn("Q1 line 2", r_with_q.stdout)
        self.assertIn("N1 line 1", r_with_q.stdout)
        self.assertNotIn("N1 line 3", r_with_q.stdout)
        self.assertIn("todo F1", r_with_q.stdout)

        # When only HOLD tasks exist, the first HOLD task is expanded and later HOLD tasks stay compact
        self._run([str(SCRIPT), "--init", "--force"], check=True)
        self._run(
            [str(SCRIPT), "--add", "Hold one", "--status", "HOLD", "-b", "H1 line 1\nH1 line 2\nH1 line 3"],
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "Hold two", "--status", "HOLD", "-b", "H2 line 1\nH2 line 2\nH2 line 3"],
            check=True,
        )
        r_only_hold = self._run([str(SCRIPT), "--overview"], check=True)
        self.assertIn("H1 line 3", r_only_hold.stdout)
        self.assertIn("H2 line 1", r_only_hold.stdout)
        self.assertNotIn("H2 line 3", r_only_hold.stdout)
        self.assertIn("todo F2", r_only_hold.stdout)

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
        self.assertIn("# ⚪ [NEW] D1: Explore architecture — *rfc draft*", r_d1_note.stdout)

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
        self.assertIn("- Depends on: D1", r_f2.stdout)

        self._run([str(SCRIPT), "--promote", "F2"], cwd=str(proj_a), check=True)
        r_f2_next = self._run([str(SCRIPT), "F2"], cwd=str(proj_a), check=True)
        self.assertEqual(r_f2_next.stdout.splitlines()[:4], ["Task: F2", "Prefix: F", "Status: NEXT", "Title: Audit task"])
        self.assertIn("- Depends on: D1", r_f2_next.stdout)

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

    def test_ids_prefix_legend(self):
        proj = self.tmp / "legend"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        r_ids = self._run([str(SCRIPT), "--ids"], cwd=str(proj), check=True)
        lines = r_ids.stdout.splitlines()
        self.assertTrue(lines[0].startswith("IDs in use:"), msg=r_ids.stdout)
        self.assertEqual(
            lines[1],
            "Prefixes: F=feature (default), B=bugfix, D=design, L=legislative rule, other A-Z=custom domain",
        )
        self.assertEqual(len(lines), 2, msg=r_ids.stdout)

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

    def test_tabular_column_wrapping_and_emoji_alignment(self):
        ws = self.tmp / "ws_wrap"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        long_title_1 = "Wrap long task descriptions cleanly across aligned tabular output columns without breaking words"
        long_title_2 = "Second chained task with multi-word description verifying hanging indent and emoji width alignment"
        self._run([str(SCRIPT), "--add", long_title_1, "--status", "WIP"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", long_title_2, "--next", "--depends", "F1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "Question item for alignment check", "--status", "QUESTION"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Hold item for alignment check", "--status", "HOLD"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "New item for alignment check", "--status", "NEW"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Done item for alignment check"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F6", "-m", "done"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Canceled item for alignment check"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--cancel", "F7", "-m", "canceled"], cwd=str(proj_a), check=True)

        (proj_b / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        (ws / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        self._run(
            [str(SCRIPT), "--add", "Cross-project dependent task with a lengthy title for workspace views", "--next", "--depends", "proj_a:F2"],
            cwd=str(proj_b),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "Second question in proj_b", "--status", "QUESTION"], cwd=str(proj_b), check=True)

        disp_w = self.todo_md_mod._display_width

        # 1. Dynamic emoji/file/title alignment across all statuses in list --all at wide width (COLUMNS=220)
        # id_w=2, badge_w=11 (QUESTION/CANCELED), loc_w=15 (TODO_ARCHIVE.md) -> loc at 4, title at 21, no leading indent
        r_all_wide = self._run(
            [str(SCRIPT), "--list", "--all"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "220"},
            check=True,
        )
        task_lines = [l for l in r_all_wide.stdout.splitlines() if l.strip()]
        self.assertEqual(len(task_lines), 7)
        self.assertTrue(all(not l.startswith(" ") for l in task_lines), msg=task_lines)
        desc_starts = {disp_w(l.split("TODO")[0]) for l in task_lines}
        self.assertEqual(desc_starts, {17}, msg=f"misaligned loc column: {task_lines!r}")
        title_starts = set()
        for l in task_lines:
            marker = "TODO_ARCHIVE.md  " if "TODO_ARCHIVE.md" in l else "TODO.md          "
            idx = l.index(marker) + len(marker)
            title_starts.add(disp_w(l[:idx]))
        self.assertEqual(title_starts, {34}, msg=f"misaligned title column: {task_lines!r}")

        # 2. Wrapped columns in list (id_w=2, badge_w=11, loc_w=7 -> prefix_w=26; COLUMNS=60 -> avail=34 >= 20)
        r_list_wrap = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "60"},
            check=True,
        )
        list_body_lines = [l for l in r_list_wrap.stdout.splitlines() if l.strip()]
        self.assertGreater(len(list_body_lines), 5)
        cont_lines = [l for l in list_body_lines if l.startswith("    ")]
        self.assertTrue(cont_lines)
        for cl in cont_lines:
            leading_spaces = len(cl) - len(cl.lstrip(" "))
            self.assertEqual(leading_spaces, 26, msg=f"unexpected list continuation indent: {cl!r}")
        for l in list_body_lines:
            self.assertLessEqual(disp_w(l), 60, msg=f"line overflowed 60 cols: {l!r}")

        # 3. Wrapped columns in multi-project list (ref_w=9, badge_w=11 -> prefix_w=24; COLUMNS=56 -> avail=32 >= 20)
        r_ws_list_wrap = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "56"},
            check=True,
        )
        ws_lines = [l for l in r_ws_list_wrap.stdout.splitlines() if l.strip()]
        ws_cont = [l for l in ws_lines if l.startswith("    ")]
        self.assertTrue(ws_cont)
        for cl in ws_cont:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 24, msg=f"unexpected workspace --list indent: {cl!r}")
        for l in ws_lines:
            self.assertLessEqual(disp_w(l), 56, msg=f"workspace --list overflowed 56 cols: {l!r}")

        # 4. Wrapped columns in flat Quest-Log (id_w=2, badge_w=11 -> prefix_w=17; COLUMNS=41 -> avail=24 >= 20)
        r_ch = self._run(
            [str(SCRIPT)],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "41"},
            check=True,
        )
        row_lines = [
            l for l in r_ch.stdout.splitlines()
            if l.strip()
            and not ("%" in l and l.lstrip().split("%", 1)[0].isdigit())
            and l.strip() not in ("Standalone tasks:", "Held branches:")
            and not l.startswith("  F4 (HOLD)")
        ]
        ch_cont = [l for l in row_lines if l.startswith("    ")]
        self.assertTrue(ch_cont, msg=r_ch.stdout)
        for cl in ch_cont:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 17, msg=f"unexpected chain indent: {cl!r}")
        for l in row_lines:
            self.assertLessEqual(disp_w(l), 41, msg=f"chain row overflowed 41 cols: {l!r}")

        # 5. Wrapped columns in focused Quest-Log (id_w=2, badge_w=11 -> prefix_w=17; COLUMNS=39 -> avail=22 >= 20)
        r_q = self._run(
            [str(SCRIPT), "F2", "-F", "--all"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "39"},
            check=True,
        )
        q_rows = [
            l for l in r_q.stdout.splitlines()
            if l.strip()
            and not ("%" in l and l.lstrip().split("%", 1)[0].isdigit())
            and l.strip() not in ("Standalone tasks:", "Held branches:")
            and not l.startswith(("  F4 (HOLD)", "Next actionable:"))
        ]
        q_cont = [l for l in q_rows if l.startswith("    ")]
        self.assertTrue(q_cont, msg=r_q.stdout)
        for cl in q_cont:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 17, msg=f"unexpected queue indent: {cl!r}")
        for l in q_rows:
            self.assertLessEqual(disp_w(l), 39, msg=f"queue row overflowed 39 cols: {l!r}")

        # 6. Wrapped columns in projects (COLUMNS=60 -> avail_first = 60 - 39 = 21 >= 20)
        r_proj_wrap = self._run(
            [str(SCRIPT), "--projects"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "60"},
            check=True,
        )
        proj_rows = [l for l in r_proj_wrap.stdout.splitlines() if l.startswith("  ")]
        proj_cont = [l for l in proj_rows if l.startswith("    ")]
        self.assertTrue(proj_cont, msg=r_proj_wrap.stdout)
        for cl in proj_cont:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 39, msg=f"unexpected projects indent: {cl!r}")
        for l in proj_rows:
            self.assertLessEqual(disp_w(l), 60, msg=f"projects row overflowed 60 cols: {l!r}")

        # 7. Narrow terminal fallback to 4-space continuation indent when < 20 cols remain
        # WIP only: id_w=2, badge_w=6, loc_w=7 -> prefix_w=21; COLUMNS=36 -> avail=15 < 20
        r_narrow_list = self._run(
            [str(SCRIPT), "--list", "WIP"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "36"},
            check=True,
        )
        narrow_lines = [l for l in r_narrow_list.stdout.splitlines() if l.strip()]
        self.assertGreaterEqual(len(narrow_lines), 2)
        for cl in narrow_lines[1:]:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 4, msg=f"expected 4-space fallback indent: {cl!r}")
        for l in narrow_lines:
            self.assertLessEqual(disp_w(l), 36, msg=f"narrow line overflowed 36 cols: {l!r}")

        # Very narrow terminal where prefix itself exceeds COLUMNS (COLUMNS=20 < 21)
        r_very_narrow = self._run(
            [str(SCRIPT), "--list", "WIP"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "20"},
            check=True,
        )
        vn_lines = [l for l in r_very_narrow.stdout.splitlines() if l.strip()]
        self.assertGreaterEqual(len(vn_lines), 2)
        self.assertEqual(vn_lines[0], "F1  🔵 WIP  TODO.md")
        for cl in vn_lines[1:]:
            self.assertEqual(len(cl) - len(cl.lstrip(" ")), 4)
            self.assertLessEqual(disp_w(cl), 20, msg=f"very narrow line overflowed 20 cols: {cl!r}")

        # 8. CJK / wide Unicode text and long unbroken tokens wrap cleanly without overflowing
        cjk_dir = ws / "cjk_proj"
        cjk_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(cjk_dir), check=True)
        self._run(
            [str(SCRIPT), "--add", "日本語の長いタスク説明文をテーブル列幅に合わせて折り返すテスト https://example.com/very/long/unbroken/path/segment"],
            cwd=str(cjk_dir),
            check=True,
        )
        r_cjk = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(cjk_dir),
            env={**os.environ, "COLUMNS": "82"},
            check=True,
        )
        cjk_lines = [l for l in r_cjk.stdout.splitlines() if l.strip()]
        self.assertGreaterEqual(len(cjk_lines), 2)
        for l in cjk_lines:
            self.assertLessEqual(disp_w(l), 82, msg=f"CJK/URL line overflowed 82 cols: {l!r}")

        # 9. Full Markdown section views remain unwrapped even on narrow terminals
        for cmd in ([str(SCRIPT), "--overview"], [str(SCRIPT), "--show", "F1"], [str(SCRIPT), "--last", "NEW"], [str(SCRIPT), "--archive", "--full"]):
            r_unwrapped = self._run(
                cmd,
                cwd=str(proj_a),
                env={**os.environ, "COLUMNS": "65"},
                check=True,
            )
            if "--archive" in cmd:
                self.assertIn("Canceled item for alignment check", r_unwrapped.stdout)
            elif cmd[-1] == "NEW":
                self.assertIn("New item for alignment check", r_unwrapped.stdout)
            else:
                self.assertIn(long_title_1, r_unwrapped.stdout)

    def test_composable_task_styling_in_chain_and_list(self):
        mod = self.todo_md_mod
        sample = "  1. F1                    ✅ DONE         Done task\n"
        canc_sample = "  2. F2                    ❌ CANCELED     Canceled task\n"
        self.assertEqual(
            mod._style_task_row(sample, is_external=True, is_done=True, is_highlighted=True, use_color=False),
            sample,
        )
        # Green ✅ DONE badge ([32m) and red ❌ CANCELED badge/row ([31m / [2;31m)
        done_local = mod._style_task_row(sample, is_done=True, use_color=True)
        self.assertTrue(done_local.startswith("\033[2;90m"), msg=done_local)
        self.assertIn("\033[32m✅ DONE\033[0m\033[2;90m", done_local)

        done_ext = mod._style_task_row(sample, is_external=True, is_done=True, use_color=True)
        self.assertTrue(done_ext.startswith("\033[2;3;90m"), msg=done_ext)
        self.assertIn("\033[32m✅ DONE\033[0m\033[2;3;90m", done_ext)

        canc_local = mod._style_task_row(canc_sample, is_canceled=True, use_color=True)
        self.assertTrue(canc_local.startswith("\033[2;31m"), msg=canc_local)
        self.assertIn("\033[31m❌ CANCELED\033[0m\033[2;31m", canc_local)

        # Focused dimming (-F) and bold-yellow substring search highlighting (-s)
        ws = self.tmp / "ws_style"
        todo_flow = ws / "todo_flow"
        child_rb = ws / "run-block"
        for d in (todo_flow, child_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (todo_flow / ".todo_projects").write_text("todo_flow\nrun-block\n", encoding="utf-8")

        self._run([str(SCRIPT), "--add", "D", "RB done design"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--done", "D1", "-m", "done"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--add", "F", "RB finale task", "--next", "--depends", "D1"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--add", "F", "RB chain task", "--next"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--add", "F", "RB canceled task", "--next"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--cancel", "F3", "-m", "drop"], cwd=str(child_rb), check=True)

        self._run([str(SCRIPT), "--add", "D", "Flow prereq", "--next"], cwd=str(todo_flow), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Flow goal", "--depends", "D1 -> run-block:F2"],
            cwd=str(todo_flow),
            check=True,
        )

        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        color_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "80"}

        # 1. Orchestrator default view (`todo` with no project filter) renders all .todo_projects tasks un-dimmed
        r_orch_def = self._run([str(SCRIPT)], cwd=str(todo_flow), env=color_env, check=True)
        for ln in r_orch_def.stdout.splitlines():
            if "run-block:F1" in ln or "run-block:F2" in ln or "Flow prereq" in ln:
                self.assertFalse(ln.startswith("\033[2"), msg=ln)

        # 2. `todo run-block -F` renders run_block tasks in normal styling and other projects dimmed in gray ([2;3m)
        r_proj_f = self._run([str(SCRIPT), "run-block", "-F"], cwd=str(todo_flow), env=color_env, check=True)
        for ln in r_proj_f.stdout.splitlines():
            if "RB finale task" in ln and "Chain " not in ln:
                self.assertFalse(ln.startswith("\033[2"), msg=ln)
            elif "Flow prereq" in ln:
                self.assertTrue(ln.startswith("\033[2;3m"), msg=ln)

        # 3. `todo run-block:F1 -F` shows run-block:F1 in white and all other tasks in gray, plus Next actionable
        r_task_f = self._run([str(SCRIPT), "run-block:F1", "-F"], cwd=str(todo_flow), env=color_env, check=True)
        self.assertIn("Next actionable: run-block:F1", mod._strip_ansi(r_task_f.stdout))
        for ln in r_task_f.stdout.splitlines():
            if "RB finale task" in ln and "Chain " not in ln:
                self.assertFalse(ln.startswith("\033[2"), msg=ln)
            elif "RB chain task" in ln or "Flow prereq" in ln:
                self.assertTrue(ln.startswith("\033[2"), msg=ln)

        # 4. `todo -l --all` colors ✅ DONE green ([32m) and ❌ CANCELED red ([31m / [2;31m)
        r_list_all = self._run([str(SCRIPT), "-l", "--all"], cwd=str(child_rb), env=color_env, check=True)
        all_lines = r_list_all.stdout.splitlines()
        self.assertTrue(
            any(ln.startswith("\033[2;90m") and "\033[32m✅ DONE\033[0m" in ln and "D1" in ln for ln in all_lines),
            msg=r_list_all.stdout,
        )
        self.assertTrue(
            any(ln.startswith("\033[2;31m") and "\033[31m❌ CANCELED\033[0m" in ln and "F3" in ln for ln in all_lines),
            msg=r_list_all.stdout,
        )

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


if __name__ == "__main__":
    unittest.main()
