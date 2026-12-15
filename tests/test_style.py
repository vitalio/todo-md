#!/usr/bin/env python3
"""ANSI styling, search highlighting, Unicode display width, and table wrapping tests."""

import os
import re
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestStyle(TodoMdTestCase):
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

    def test_overall_progress_header_breakdown_omissions_and_ansi_palette(self):
        proj = self.tmp / "progress_hdr_proj"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)

        # Complete 2 DONE tasks (D1, F1) and cancel 1 task (F2)
        self._run([str(SCRIPT), "--add", "D", "Completed design"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Completed feature"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Canceled feature"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F2", "-m", "dropped"], cwd=str(proj), check=True)

        # Open tasks: F3 (WIP, ready), F4 (NEXT, ready), F5 (NEW, blocked by F4), F6 (HOLD)
        self._run([str(SCRIPT), "--add", "F", "Active wip", "--status", "WIP", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Ready next", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Blocked new", "--depends", "F4"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Paused hold", "--status", "HOLD"], cwd=str(proj), check=True)

        r_chain = self._run([str(SCRIPT)], cwd=str(proj), check=True)
        lines = r_chain.stdout.splitlines()
        # 2 done + 3 open (excluding CANCELED F2 and HOLD F6) = 5 total -> 40%
        self.assertEqual(
            lines[0],
            "40% · ✅ 2/5 · 3 open: 🟢 2 ready (1 🔵 WIP, 1 🎯 NEXT) · ⏳ 1 blocked · ⏸️ 1 held",
            msg=r_chain.stdout,
        )
        self.assertEqual(lines[1], "", msg=r_chain.stdout)

        # With --include-hold: F6 enters open and ready, held is 0 and omitted (2 done + 4 open = 6 -> 33%)
        r_hold = self._run([str(SCRIPT), "--include-hold"], cwd=str(proj), check=True)
        hold_lines = r_hold.stdout.splitlines()
        self.assertEqual(
            hold_lines[0],
            "33% · ✅ 2/6 · 4 open: 🟢 3 ready (1 🔵 WIP, 1 🎯 NEXT, 1 ⏸️ HOLD) · ⏳ 1 blocked",
            msg=r_hold.stdout,
        )
        self.assertNotIn("held", hold_lines[0])

        # With --prefix D: 1 done (D1), 0 open -> 100%, omit parenthesized breakdown, blocked, and held
        r_pref_d = self._run([str(SCRIPT), "--prefix", "D"], cwd=str(proj), check=True)
        d_lines = r_pref_d.stdout.splitlines()
        self.assertEqual(
            d_lines[0],
            "100% · ✅ 1/1 · 0 open: 🟢 0 ready",
            msg=r_pref_d.stdout,
        )
        self.assertEqual(d_lines[1], "", msg=r_pref_d.stdout)

        # Transitioning F3 to REVIEW via `--done F3` keeps F3 as an open ready node in Quest-Log chains,
        # includes `1 🔎 REVIEW` in ready breakdown alongside `· 🔎 1 review`, and keeps F3 at the head of --next-id!
        self._run([str(SCRIPT), "--done", "F3", "-m", "ready for review"], cwd=str(proj), check=True)
        r_rev_hdr = self._run([str(SCRIPT)], cwd=str(proj), check=True)
        self.assertEqual(
            r_rev_hdr.stdout.splitlines()[0],
            "40% · ✅ 2/5 · 3 open: 🟢 2 ready (1 🔎 REVIEW, 1 🎯 NEXT) · ⏳ 1 blocked · ⏸️ 1 held · 🔎 1 review",
            msg=r_rev_hdr.stdout,
        )
        self.assertIn("🔎 REVIEW", r_rev_hdr.stdout)
        self.assertIn("Active wip — *ready for review* · 🟢 ready · 🏁 FINAL · 🔥 COMBO", self._flat_text(r_rev_hdr.stdout))
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(proj), check=True).stdout.strip(), "F3")
        self.assertEqual(self._run([str(SCRIPT), "REVIEW", "--next-id"], cwd=str(proj), check=True).stdout.strip(), "F3")
        # Also verify `--all` does not duplicate REVIEW tasks in standalone/chain nodes
        r_rev_all = self._run([str(SCRIPT), "--all"], cwd=str(proj), check=True)
        self.assertEqual(self._row_refs(r_rev_all.stdout).count("F3"), 1, msg=r_rev_all.stdout)
        # Transitioning F4 (which unblocks F5) to REVIEW keeps F5 blocked (`🔒 blocked by: F4`) and F4 at head of Chain
        self._run([str(SCRIPT), "--done", "F4", "-m", "awaiting review"], cwd=str(proj), check=True)
        r_f4_rev = self._run([str(SCRIPT)], cwd=str(proj), check=True)
        flat_f4_rev = self._flat_text(r_f4_rev.stdout)
        self.assertIn("Ready next — *awaiting review* · 🟢 ready · 🔓 unblocks: 1", flat_f4_rev)
        self.assertIn("Blocked new · 🔒 blocked by: F4", flat_f4_rev)
        self._run([str(SCRIPT), "--status", "F4", "NEXT", "-m", ""], cwd=str(proj), check=True)
        # Re-promote F3 back to WIP for subsequent assertions
        self._run([str(SCRIPT), "--status", "F3", "WIP", "-m", ""], cwd=str(proj), check=True)

        # Verify D5 ANSI palette in TTY mode (FORCE_COLOR=1) preserves exact display layout
        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        color_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "120"}
        plain_env = {**base_env, "COLUMNS": "120"}
        r_color = self._run([str(SCRIPT)], cwd=str(proj), env=color_env, check=True)
        r_plain = self._run([str(SCRIPT)], cwd=str(proj), env=plain_env, check=True)
        self.assertEqual(self.todo_md_mod._strip_ansi(r_color.stdout), r_plain.stdout)
        c_lines = r_color.stdout.splitlines()
        self.assertIn("\033[1;36m40%\033[0m", c_lines[0])
        self.assertIn("\033[32m✅ 2/5\033[0m", c_lines[0])
        self.assertIn("\033[1;35m🏁 FINAL\033[0m", r_color.stdout)
        self.assertIn("\033[1;91m🔥 COMBO\033[0m", r_color.stdout)

    def test_quest_log_dynamic_unified_alignment_tree_local_widths_and_outlier_wrapping(self):
        ws = self.tmp / "ws_ql_dyn"
        api_dir = ws / "api"
        web_dir = ws / "web"
        core_dir = ws / "core"
        long_dir = ws / "extremely-long-enterprise-platform-service"
        for d in (api_dir, web_dir, core_dir, long_dir):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (ws / ".todo_projects").write_text(
            "api\nweb\ncore\nextremely-long-enterprise-platform-service\n",
            encoding="utf-8",
        )
        # Chain 1 (short refs api:F1 -> api:F2)
        self._run([str(SCRIPT), "--add", "Api step one", "--next"], cwd=str(api_dir), check=True)
        self._run([str(SCRIPT), "--add", "Api root goal", "--depends", "F1"], cwd=str(api_dir), check=True)
        # Chain 2 (normal ref web:F1 + outlier extremely-long-enterprise-platform-service:F1 -> orchestrator F1)
        self._run([str(SCRIPT), "--init"], cwd=str(ws), check=True)
        self._run([str(SCRIPT), "--add", "Web prereq", "--next"], cwd=str(web_dir), check=True)
        self._run([str(SCRIPT), "--add", "Outlier prereq task", "--next"], cwd=str(long_dir), check=True)
        self._run(
            [
                str(SCRIPT),
                "--add",
                "Outlier chain finale",
                "--depends",
                "web:F1, extremely-long-enterprise-platform-service:F1",
            ],
            cwd=str(ws),
            check=True,
        )
        # Standalone tasks (core:F1, api:F3)
        self._run([str(SCRIPT), "--add", "Core standalone", "--status", "QUESTION"], cwd=str(core_dir), check=True)
        self._run([str(SCRIPT), "--add", "Api standalone"], cwd=str(api_dir), check=True)

        disp_w = self.todo_md_mod._display_width
        env_wide = {**os.environ, "COLUMNS": "140"}
        r_flat = self._run([str(SCRIPT)], cwd=str(ws), env=env_wide, check=True)
        flat_lines = r_flat.stdout.splitlines()

        # 1. Flat Chain rows and Standalone rows have NO 2-space left indent
        task_line1s = [
            ln for ln in flat_lines
            if not re.match(r"^\d+%\s+·", ln)
            and any(badge in ln for badge in ("🎯 NEXT", "⏳ NEW", "⚪ NEW", "❓ QUESTION"))
        ]
        self.assertEqual(len(task_line1s), 7, msg=r_flat.stdout)
        for ln in task_line1s:
            self.assertFalse(ln.startswith(" "), msg=f"unexpected left indent on flat row: {ln!r}")

        # 2. Unified ID column width & unified STATUS column width across Chain 1, Chain 2, and Standalone tasks
        badge_starts = {
            disp_w(re.split(r"(?=🎯|⏳|⚪|❓)", ln, maxsplit=1)[0])
            for ln in task_line1s
        }
        self.assertEqual(len(badge_starts), 1, msg=r_flat.stdout)
        id_col_w = badge_starts.pop() - 2
        self.assertEqual(id_col_w, disp_w("ws_ql_dyn/core:F1"), msg=r_flat.stdout)

        title_map = {
            ln: next(
                t for t in (
                    "Api step one",
                    "Api root goal",
                    "Web prereq",
                    "Outlier prereq task",
                    "Outlier chain finale",
                    "Core standalone",
                    "Api standalone",
                ) if t in ln
            )
            for ln in task_line1s
        }
        title_starts = {disp_w(ln[:ln.index(t)]) for ln, t in title_map.items()}
        self.assertEqual(len(title_starts), 1, msg=r_flat.stdout)
        # Dynamic status width capped at QUESTION (11 cols), not hardcoded 14:
        # badge_starts + 11 + 2 == title_starts
        self.assertEqual(title_starts.pop(), (id_col_w + 2) + 11 + 2, msg=r_flat.stdout)

        # 3. Outlier project:ID wraps in-cell across lines while preserving line-1 badge & title alignment
        outlier_idx = next(i for i, ln in enumerate(flat_lines) if "Outlier prereq task" in ln)
        self.assertLessEqual(disp_w(flat_lines[outlier_idx + 1]), id_col_w, msg=flat_lines)
        self.assertIn(":F1", "".join(flat_lines[outlier_idx:outlier_idx + 5]))

        # 4. Prefer splitting at ':' when project: fits cleanly inside ID column
        self.assertEqual(
            self.todo_md_mod._wrap_id_cell("billing-svc-01:F100", 15),
            ["billing-svc-01:", "F100"],
        )
        colon_ws = self.tmp / "ws_colon_split"
        for pname in ("medium-svc-a", "medium-svc-b", "medium-svc-c", "medium-svc-d", "billing-svc-01"):
            pd = colon_ws / pname
            pd.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(pd), check=True)
            if pname == "billing-svc-01":
                (pd / "TODO.md").write_text("# 🎯 [NEXT] F100000000: Billing task\n\nBody.\n", encoding="utf-8")
            else:
                self._run([str(SCRIPT), "--add", f"Task in {pname}", "--next"], cwd=str(pd), check=True)
        (colon_ws / ".todo_projects").write_text(
            "medium-svc-a\nmedium-svc-b\nmedium-svc-c\nmedium-svc-d\nbilling-svc-01\n",
            encoding="utf-8",
        )
        r_colon = self._run([str(SCRIPT), "--list"], cwd=str(colon_ws), env=env_wide, check=True)
        colon_lines = r_colon.stdout.splitlines()
        bill_idx = next(i for i, ln in enumerate(colon_lines) if "Billing task" in ln)
        self.assertTrue(colon_lines[bill_idx].startswith("billing-svc-01:"), msg=r_colon.stdout)
        self.assertEqual(colon_lines[bill_idx + 1], "F100000000", msg=r_colon.stdout)

        # 5. --tree mode keeps 2-space left indent ONLY under Chain N, uses local lead width (no 24-col floor),
        #    sizes STATUS dynamically, and removes 2-space indent on Standalone tasks:
        tree_proj = self.tmp / "tree_local"
        tree_proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(tree_proj), check=True)
        self._run([str(SCRIPT), "--add", "Step 1", "--next"], cwd=str(tree_proj), check=True)
        self._run([str(SCRIPT), "--add", "Root 1", "--depends", "F1"], cwd=str(tree_proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo 1", "--next"], cwd=str(tree_proj), check=True)
        r_tree = self._run([str(SCRIPT), "--tree"], cwd=str(tree_proj), env=env_wide, check=True)
        tree_lines = r_tree.stdout.splitlines()
        f1_line = next(ln for ln in tree_lines if "F1" in ln and "Step 1" in ln)
        f3_line = next(ln for ln in tree_lines if "F3" in ln and "Solo 1" in ln)
        self.assertTrue(f1_line.startswith("  ├── F1  🎯 NEXT  Step 1"), msg=r_tree.stdout)
        # Tree lead_w = len("├── F1") = 6 (far below old 24 floor!), badge_w = 7 (NEXT), no 2-space indent on Standalone:
        self.assertTrue(f3_line.startswith("F3  🎯 NEXT  Solo 1"), msg=r_tree.stdout)

        # 6. ANSI color + search highlighting works cleanly with wrapped outlier IDs (no leaking into wrapped ID chunk)
        color_env = {**os.environ, "FORCE_COLOR": "1", "COLUMNS": "80"}
        r_color = self._run(
            [str(SCRIPT), "-s", "Outlier"],
            cwd=str(ws),
            env=color_env,
            check=True,
        )
        r_plain_80 = self._run(
            [str(SCRIPT), "-s", "Outlier"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "80"},
            check=True,
        )
        self.assertEqual(self.todo_md_mod._strip_ansi(r_color.stdout), r_plain_80.stdout)
        self.assertIn("\033[1;93mOutlier\033[0m", r_color.stdout)

    def test_search_bold_yellow_substring_highlighting_and_single_card_search(self):
        proj = self.tmp / "srch"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "Parser rewrite", "--next", "-b", "Mentions tokenizer details."],
            cwd=str(proj),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "Docs polish", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Unrelated cleanup", "--next"], cwd=str(proj), check=True)

        # Body match without -F shows only matching tasks
        out = self._run([str(SCRIPT), "--search", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertIn("Parser rewrite", out)
        self.assertEqual(self._row_refs(out), ["F1"])
        self.assertNotIn("Unrelated cleanup", out)
        out_short = self._run([str(SCRIPT), "-s", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertEqual(out, out_short)

        # Bold-yellow ([1;93m) match highlighting on matched substrings only, preserving row/card styling
        env_color = {**os.environ, "FORCE_COLOR": "1"}
        env_color.pop("NO_COLOR", None)
        out_sub_hl = self._run([str(SCRIPT), "-s", "rewrite"], cwd=str(proj), env=env_color, check=True).stdout
        f1_line = [ln for ln in out_sub_hl.splitlines() if "Parser" in ln][0]
        self.assertIn("Parser \033[1;93mrewrite\033[0m", f1_line)
        self.assertFalse(f1_line.startswith("\033[1;93m"), msg=f1_line)

        # Single task card search: `todo F1 -s tokenizer`
        out_card_s = self._run([str(SCRIPT), "F1", "-s", "tokenizer"], cwd=str(proj), env=env_color, check=True).stdout
        self.assertIn("Task: F1", out_card_s)
        self.assertIn("Mentions \033[1;93mtokenizer\033[0m details.", out_card_s)
        self.assertNotEqual(self._run([str(SCRIPT), "F1", "-s", "nonexistent"], cwd=str(proj)).returncode, 0)

        # Combining -s with -F: non-matching rows dim to gray while matched rows stay white with bold-yellow spans
        out_sf = self._run([str(SCRIPT), "-s", "rewrite", "-F"], cwd=str(proj), env=env_color, check=True).stdout
        sf_f1 = [ln for ln in out_sf.splitlines() if "Parser" in ln][0]
        sf_f3 = [ln for ln in out_sf.splitlines() if "Unrelated cleanup" in ln][0]
        self.assertIn("Parser \033[1;93mrewrite\033[0m", sf_f1)
        self.assertFalse(sf_f1.startswith("\033[2m"), msg=sf_f1)
        self.assertTrue(sf_f3.startswith("\033[2m"), msg=sf_f3)

        # --full prints full task cards of matches
        out_full = self._run([str(SCRIPT), "--full", "--search", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertIn("Task: F1", out_full)
        self.assertIn("Mentions tokenizer details.", out_full)
        self.assertNotIn("Chain 1", out_full)

        # No match -> non-zero exit; archive searched with --all or --archive
        self.assertNotEqual(self._run([str(SCRIPT), "-s", "no-such-text"], cwd=str(proj)).returncode, 0)
        self._run([str(SCRIPT), "--done", "--archive", "F3"], cwd=str(proj), check=True)
        self.assertNotEqual(self._run([str(SCRIPT), "-s", "unrelated"], cwd=str(proj)).returncode, 0)
        out_arch_ql = self._run([str(SCRIPT), "--all", "-s", "unrelated"], cwd=str(proj), check=True).stdout
        self.assertIn("F3", out_arch_ql)
        self.assertIn("Unrelated cleanup", out_arch_ql)
        self.assertNotIn("Parser rewrite", out_arch_ql)
        out_arch = self._run([str(SCRIPT), "--full", "--all", "-s", "unrelated"], cwd=str(proj), check=True).stdout
        self.assertIn("Task: F3", out_arch)


if __name__ == "__main__":
    unittest.main()
