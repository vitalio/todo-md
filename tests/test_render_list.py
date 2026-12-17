#!/usr/bin/env python3
"""Tabular list, workspace list, and project table rendering tests."""

import os
import shutil
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestRenderList(TodoMdTestCase):
    def test_last_last_id_and_list_options(self):
        self._run([str(SCRIPT), "--init"], check=True)
        for status, title, body in [
            ("WIP", "Wip one", "Body W1"),
            ("WIP", "Wip two", "Body W2"),
            ("NEXT", "Next one", "Body N1"),
            ("NEXT", "Next two", "Body N2"),
            ("QUESTION", "Question one", "Body Q1"),
            ("QUESTION", "Question two", "Body Q2"),
            ("NEW", "New one", "Body U1"),
            ("NEW", "New two", "Body U2"),
            ("HOLD", "Hold one", "Body H1"),
            ("HOLD", "Hold two", "Body H2"),
        ]:
            self._run(
                [str(SCRIPT), "--add", title, "--status", status, "-b", body],
                check=True,
            )

        # Add two archived tasks (F11 done first, F12 canceled second -> F12 is top of TODO_ARCHIVE.md)
        self._run([str(SCRIPT), "--add", "Done task", "-b", "Body D1"], check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F11", "-m", "done1"], check=True)
        self._run([str(SCRIPT), "--add", "Canceled task", "-b", "Body C1"], check=True)
        self._run([str(SCRIPT), "--cancel", "F12", "-m", "drop1"], check=True)

        # Default last-id resolves to bottom-most NEW task (F8)
        r_def = self._run([str(SCRIPT), "--last-id"])
        self.assertEqual(r_def.returncode, 0, r_def.stderr)
        self.assertEqual(r_def.stdout.strip(), "F8")

        # Group-specific last-id resolution
        # add --status WIP/NEXT prepends to top of group (F2 above F1, F4 above F3)
        expected_ids = {
            "WIP": "F2",
            "NEXT": "F4",
            "QUESTION": "F6",
            "NEW": "F8",
            "HOLD": "F10",
            "DONE": "F11",
            "CANCELED": "F12",
            "--archive": "F12",
        }
        for filt, exp in expected_ids.items():
            r = self._run([str(SCRIPT), "--last-id", filt])
            self.assertEqual(r.returncode, 0, f"{filt}: {r.stderr}")
            self.assertEqual(r.stdout.strip(), exp, f"last-id {filt}")

        # last and show last render full section for resolved task without IDs-in-use footer
        r_last = self._run([str(SCRIPT), "--last", "DONE"])
        self.assertEqual(r_last.returncode, 0, r_last.stderr)
        self.assertIn("# TODO_ARCHIVE.md:", r_last.stdout)
        self.assertIn("### ✅ [DONE] F11: Done task", r_last.stdout)
        self.assertIn("Body D1", r_last.stdout)
        self.assertNotIn("IDs in use:", r_last.stdout)

        r_show_last = self._run([str(SCRIPT), "--last"])
        self.assertEqual(r_show_last.returncode, 0, r_show_last.stderr)
        self.assertIn("# TODO.md:", r_show_last.stdout)
        self.assertIn("### ⚪ [NEW] F8: New two", r_show_last.stdout)
        self.assertIn("Body U2", r_show_last.stdout)
        self.assertNotIn("IDs in use:", r_show_last.stdout)

        # --list displays active tasks in exact TODO.md file order (top to bottom) without IDs-in-use footer
        r_list_new = self._run([str(SCRIPT), "--list", "NEW"], check=True)
        self.assertLess(r_list_new.stdout.index("F7"), r_list_new.stdout.index("F8"))
        self.assertNotIn("IDs in use:", r_list_new.stdout)

        r_list_act = self._run([str(SCRIPT), "--list"], check=True)
        out = r_list_act.stdout
        self.assertLess(out.index("F2"), out.index("F1"))
        self.assertLess(out.index("F4"), out.index("F3"))
        self.assertLess(out.index("F5"), out.index("F6"))
        self.assertLess(out.index("F7"), out.index("F8"))
        self.assertLess(out.index("F9"), out.index("F10"))

        ws_dir = self.tmp / "ws_order"
        ws_proj = ws_dir / "proj"
        ws_proj.mkdir(parents=True)
        shutil.copy2(self.tmp / "TODO.md", ws_proj / "TODO.md")
        shutil.copy2(self.tmp / "TODO_ARCHIVE.md", ws_proj / "TODO_ARCHIVE.md")
        (ws_dir / ".todo_projects").write_text("proj\n", encoding="utf-8")
        r_ws_act = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(ws_dir),
            env={**os.environ, "TODO_MD_WORKSPACE": str(ws_dir)},
            check=True,
        )
        ws_out = r_ws_act.stdout
        self.assertLess(ws_out.index("proj:F2"), ws_out.index("proj:F1"))
        self.assertLess(ws_out.index("proj:F4"), ws_out.index("proj:F3"))
        self.assertLess(ws_out.index("proj:F5"), ws_out.index("proj:F6"))
        self.assertLess(ws_out.index("proj:F7"), ws_out.index("proj:F8"))
        self.assertLess(ws_out.index("proj:F9"), ws_out.index("proj:F10"))

        # list --limit N and --full
        r_lim = self._run([str(SCRIPT), "--list", "NEW", "--limit", "1", "--full"], check=True)
        self.assertIn("### ⚪ [NEW] F7: New one", r_lim.stdout)
        self.assertIn("Body U1", r_lim.stdout)
        self.assertNotIn("F8", r_lim.stdout)

        r_lim_short = self._run([str(SCRIPT), "--list", "--archive", "-n", "1"], check=True)
        self.assertIn("F12", r_lim_short.stdout)
        self.assertNotIn("F11", r_lim_short.stdout)

    def test_list_prefix_and_status_filters(self):
        ws = self.tmp / "ws"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        self._run([str(SCRIPT), "--add", "D", "Design API", "-b", "Design body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Build CLI", "--next", "-b", "Work body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "B", "Fix crash", "--next", "-b", "Bug body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "L", "Rule update", "-b", "Law body"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Audit diff", "-b", "Review body"],
            cwd=str(proj_a),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "D", "Done design", "-b", "Done body"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "D2", "-m", "done"], cwd=str(proj_a), check=True)

        self._run([str(SCRIPT), "--add", "F", "Other work", "--next", "-b", "B body"], cwd=str(proj_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "L", "Other rule", "-b", "B rule"],
            cwd=str(proj_b),
            check=True,
        )

        r_list = self._run([str(SCRIPT), "--list"], cwd=str(proj_a), check=True)
        for role_tag in ("[design]", "[work]", "[plan]"):
            self.assertNotIn(role_tag, r_list.stdout)

        r_d = self._run([str(SCRIPT), "--list", "--prefix", "D"], cwd=str(proj_a), check=True)
        self.assertIn("D1", r_d.stdout)
        self.assertNotIn("F1", r_d.stdout)
        self.assertNotIn("F2", r_d.stdout)
        self.assertNotIn("L1", r_d.stdout)

        r_next = self._run([str(SCRIPT), "--list", "--status=NEXT"], cwd=str(proj_a), check=True)
        self.assertIn("F1", r_next.stdout)
        self.assertIn("B1", r_next.stdout)
        self.assertNotIn("F2", r_next.stdout)
        self.assertNotIn("D1", r_next.stdout)

        r_f_new_full = self._run(
            [str(SCRIPT), "--list", "--prefix", "f", "--status", "NEW", "--limit", "2", "--full"],
            cwd=str(proj_a),
            check=True,
        )
        self.assertIn("### ⚪ [NEW] F2: Audit diff", r_f_new_full.stdout)
        self.assertIn("Review body", r_f_new_full.stdout)
        self.assertNotIn("F1", r_f_new_full.stdout)

        r_arch_d = self._run([str(SCRIPT), "--list", "--archive", "--prefix", "D"], cwd=str(proj_a), check=True)
        self.assertIn("D2", r_arch_d.stdout)

        r_none = self._run([str(SCRIPT), "--list", "--prefix", "Z"], cwd=str(proj_a), check=True)
        self.assertIn("No matching tasks (active, prefix=Z)", r_none.stdout)

        # --list -s / --search (ID, <project>:<ID>, title, body), -F / --focused, and -n N
        r_s_body = self._run([str(SCRIPT), "--list", "-s", "law body"], cwd=str(proj_a), check=True)
        self.assertIn("L1", r_s_body.stdout)
        self.assertNotIn("F1", r_s_body.stdout)
        self.assertNotIn("D1", r_s_body.stdout)

        r_s_id = self._run([str(SCRIPT), "--list", "--search=proj_a:b1"], cwd=str(proj_a), check=True)
        self.assertIn("B1", r_s_id.stdout)
        self.assertNotIn("F1", r_s_id.stdout)

        r_s_arch = self._run([str(SCRIPT), "--list", "--archive", "--search", "Done body"], cwd=str(proj_a), check=True)
        self.assertIn("D2", r_s_arch.stdout)

        r_s_lim = self._run([str(SCRIPT), "--list", "-s", "body", "-n", "2"], cwd=str(proj_a), check=True)
        s_lim_rows = [ln for ln in r_s_lim.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(s_lim_rows), 2)

        color_env = {**os.environ, "FORCE_COLOR": "1"}
        r_s_hl = self._run([str(SCRIPT), "--list", "-s", "Bug", "-F"], cwd=str(proj_a), env=color_env, check=True)
        hl_lines = r_s_hl.stdout.splitlines()
        self.assertTrue(any(not ln.startswith("\033[2") and ln.startswith("B1 ") for ln in hl_lines), msg=r_s_hl.stdout)
        self.assertTrue(
            any(ln.startswith("\033[2mF1 ") for ln in hl_lines),
            msg=r_s_hl.stdout,
        )

        r_s_none = self._run([str(SCRIPT), "--list", "--prefix", "D", "-s", "no-such-needle"], cwd=str(proj_a), check=True)
        self.assertIn("No matching tasks (active, prefix=D, search='no-such-needle')", r_s_none.stdout)

        (proj_a / ".todo_projects.local").write_text("proj_a\nproj_b\n", encoding="utf-8")
        r_ws_l = self._run([str(SCRIPT), "--list", "--prefix=L"], cwd=str(proj_a), check=True)
        self.assertIn("proj_a:L1", r_ws_l.stdout)
        self.assertIn("proj_b:L1", r_ws_l.stdout)
        self.assertNotIn("proj_a:F1", r_ws_l.stdout)
        self.assertNotIn("proj_b:F1", r_ws_l.stdout)

        r_ws_lim = self._run(
            [str(SCRIPT), "--list", "--status", "NEXT", "--limit", "1"],
            cwd=str(proj_a),
            check=True,
        )
        self.assertEqual(len(r_ws_lim.stdout.strip().splitlines()), 1)
        self.assertIn("🎯 NEXT", r_ws_lim.stdout)

        r_ws_none = self._run([str(SCRIPT), "--list", "--prefix", "Z"], cwd=str(proj_a), check=True)
        self.assertIn("No matching tasks (active, prefix=Z)", r_ws_none.stdout)

        r_ws_s = self._run([str(SCRIPT), "--list", "-s", "proj_b:L1"], cwd=str(proj_a), check=True)
        self.assertIn("proj_b:L1", r_ws_s.stdout)
        self.assertNotIn("proj_a:L1", r_ws_s.stdout)

        r_ws_s_hl = self._run(
            [str(SCRIPT), "--list", "--search", "Other rule", "-F"],
            cwd=str(proj_a),
            env=color_env,
            check=True,
        )
        ws_hl_lines = r_ws_s_hl.stdout.splitlines()
        self.assertTrue(
            any("\033[1;93mOther rule\033[0m" in ln and "proj_b:L1 " in ln for ln in ws_hl_lines),
            msg=r_ws_s_hl.stdout,
        )
        self.assertTrue(
            any(ln.startswith("\033[2m") and "proj_a:F1 " in ln for ln in ws_hl_lines),
            msg=r_ws_s_hl.stdout,
        )

        r_ws_s_none = self._run([str(SCRIPT), "--list", "-s", "missing-ws-query"], cwd=str(proj_a), check=True)
        self.assertIn("No matching tasks (active, search='missing-ws-query') across workspace", r_ws_s_none.stdout)

        for bad_args, exp_err in (
            (["--list", "--prefix"], "requires a prefix argument"),
            (["--list", "--prefix", ""], "invalid --prefix"),
            (["--list", "--prefix="], "invalid --prefix"),
            (["--list", "--prefix", "AB"], "invalid --prefix"),
            (["--list", "--status"], "requires a status argument"),
            (["--list", "--status=UNKNOWN"], "invalid status"),
            (["--list", "--role", "work"], "unknown option"),
            (["--list", "-s"], "-s requires a non-empty query argument"),
            (["--list", "--search"], "--search requires a non-empty query argument"),
            (["--list", "--search", "   "], "--search requires a non-empty query argument"),
            (["--list", "--search="], "--search requires a non-empty query argument"),
            (["--list", "-n"], "-n requires an integer argument"),
            (["--list", "-n", "0"], "invalid limit"),
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(proj_a))
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)
                self.assertIn(exp_err, proc.stderr)

    def test_list_rejects_retired_tree_flag(self):
        proj = self.tmp / "proj_no_tree"
        proj.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        r = self._run([str(SCRIPT), "--list", "--tree"], cwd=str(proj), check=False)
        self.assertNotEqual(r.returncode, 0, msg=r.stdout)
        self.assertIn("unknown option for --list: --tree", r.stderr)

    def test_list_dynamic_column_widths_zero_indent_and_outlier_wrapping(self):
        ws = self.tmp / "ws_dyn_list"
        short_a = ws / "api"
        short_b = ws / "web"
        short_c = ws / "core"
        long_p = ws / "extremely-long-enterprise-platform-service"
        for d in (short_a, short_b, short_c, long_p):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        self._run([str(SCRIPT), "--add", "Api task one", "--next"], cwd=str(short_a), check=True)
        self._run([str(SCRIPT), "--add", "Api task two", "--status", "WIP"], cwd=str(short_a), check=True)
        self._run([str(SCRIPT), "--add", "Web task one", "--next"], cwd=str(short_b), check=True)
        self._run([str(SCRIPT), "--add", "Core task one"], cwd=str(short_c), check=True)
        self._run([str(SCRIPT), "--add", "Outlier project task with wrapping ref"], cwd=str(long_p), check=True)

        # Single-project --list: no leading 2-space indent, dynamic ID (2), status (7), and file (7) widths
        r_single = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(short_a),
            env={**os.environ, "COLUMNS": "140"},
            check=True,
        )
        single_lines = r_single.stdout.splitlines()
        self.assertEqual(len(single_lines), 2, msg=r_single.stdout)
        for ln in single_lines:
            self.assertFalse(ln.startswith(" "), msg=f"unexpected leading space: {ln!r}")
        # F2 (WIP, 6 cols) and F1 (NEXT, 7 cols) -> badge padded to 7, TODO.md starts at col 4, title at col 13
        self.assertEqual(single_lines[0], "F2  🔵 WIP   TODO.md  Api task two")
        self.assertEqual(single_lines[1], "F1  🎯 NEXT  TODO.md  Api task one")

        # Workspace --list with extreme outlier project:ID:
        (ws / ".todo_projects").write_text(
            "api\nweb\ncore\nextremely-long-enterprise-platform-service\n",
            encoding="utf-8",
        )
        r_ws = self._run(
            [str(SCRIPT), "--list"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "140"},
            check=True,
        )
        ws_lines = r_ws.stdout.splitlines()
        disp_w = self.todo_md_mod._display_width
        line1_rows = [ln for ln in ws_lines if any(st in ln for st in ("WIP", "NEXT", "NEW"))]
        self.assertEqual(len(line1_rows), 5, msg=r_ws.stdout)
        for ln in line1_rows:
            self.assertFalse(ln.startswith(" "), msg=f"unexpected leading space: {ln!r}")
        # Normal refs stay compact (id cell <= 10 cols instead of 44), and status + title align on line 1
        badge_cols = {disp_w(ln[:min(ln.index(e) for e in ("🔵", "🎯", "⚪") if e in ln)]) for ln in line1_rows}
        self.assertEqual(len(badge_cols), 1, msg=r_ws.stdout)
        id_col_w = badge_cols.pop() - 2
        self.assertLessEqual(id_col_w, 12, msg=r_ws.stdout)
        # Exact title column alignment across normal and wrapped outlier rows:
        expected_titles = {
            ln: next(t for t in ("Api task two", "Api task one", "Web task one", "Core task one", "Outlier project task") if t in ln)
            for ln in line1_rows
        }
        title_starts = {disp_w(ln[:ln.index(t)]) for ln, t in expected_titles.items()}
        self.assertEqual(len(title_starts), 1, msg=r_ws.stdout)
        # Outlier ref wraps onto subsequent line(s) inside the ID column
        self.assertGreater(len(ws_lines), 5, msg=r_ws.stdout)
        outlier_idx = next(i for i, ln in enumerate(ws_lines) if "Outlier project task" in ln)
        self.assertIn(":F1", "".join(ws_lines[outlier_idx:]))
        self.assertLessEqual(disp_w(ws_lines[outlier_idx + 1]), id_col_w, msg=ws_lines)

    def test_list_topo_order_blocked_next_badges_and_ready_filter(self):
        ws = self.tmp / "ws"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        # Build chain F1 -> F2 -> F3 and independent F4 in proj_a, with promoted blocked order
        self._run([str(SCRIPT), "--add", "Base task", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Middle task", "--depends", "F1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Top task", "--depends", "F2"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Ready task", "--next"], cwd=str(proj_a), check=True)
        # Promote F3 then F2 via next: F2 depends on F1 and F3 depends on F2, so TODO.md must keep
        # ready tasks (F4, F1) before blocked tasks (F2, F3), and F2 before F3
        self._run([str(SCRIPT), "--promote", "F3"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--promote", "F2"], cwd=str(proj_a), check=True)

        todo_txt = (proj_a / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F3:", todo_txt)
        self.assertLess(todo_txt.index("F4:"), todo_txt.index("F2:"))
        self.assertLess(todo_txt.index("F1:"), todo_txt.index("F2:"))
        self.assertLess(todo_txt.index("F2:"), todo_txt.index("F3:"))

        # Local list: blocked NEXT items render with ⏳ [NEXT], chain F3 shows full path, single-step F2 stays single-hop
        r_list = self._run([str(SCRIPT), "--list"], cwd=str(proj_a), check=True)
        rows = {
            line.split()[0]: line
            for line in r_list.stdout.splitlines()
            if line.strip() and not line.startswith(" ")
        }
        self.assertIn("🎯 NEXT", rows["F4"])
        self.assertIn("🎯 NEXT", rows["F1"])
        self.assertIn("⏳ NEXT", rows["F2"])
        self.assertIn("[blocked: F1 (NEXT)]", rows["F2"])
        self.assertNotIn("->", rows["F2"])
        self.assertIn("⏳ NEXT", rows["F3"])
        self.assertIn("[blocked: F1 (NEXT) -> F2 (NEXT)]", rows["F3"])
        self.assertLess(r_list.stdout.index("F4"), r_list.stdout.index("F2"))
        self.assertLess(r_list.stdout.index("F1"), r_list.stdout.index("F2"))
        self.assertLess(r_list.stdout.index("F2"), r_list.stdout.index("F3"))

        # Multi-stage Depends on: F1 -> F2 on a single task also surfaces the full ordered chain
        self._run([str(SCRIPT), "--add", "Stage task", "--next", "--depends", "F1 -> F2"], cwd=str(proj_a), check=True)
        r_list_stage = self._run([str(SCRIPT), "--list", "NEXT"], cwd=str(proj_a), check=True)
        stage_line = next(l for l in r_list_stage.stdout.splitlines() if l.strip().startswith("F5"))
        self.assertIn("⏳ NEXT", stage_line)
        self.assertIn("[blocked: F1 (NEXT) -> F2 (NEXT)]", stage_line)

        # --ready filters local list to active tasks without unresolved deps
        r_ready = self._run([str(SCRIPT), "--list", "--ready"], cwd=str(proj_a), check=True)
        self.assertIn("F1", r_ready.stdout)
        self.assertIn("F4", r_ready.stdout)
        self.assertNotIn("F2", r_ready.stdout)
        self.assertNotIn("F3", r_ready.stdout)
        self.assertNotIn("F5", r_ready.stdout)

        # Cross-project dependency in proj_b + multi-project --list and --list --ready
        (proj_b / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "Cross ready", "--next"], cwd=str(proj_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "Cross blocked", "--next", "--depends", "proj_a:F3"],
            cwd=str(proj_b),
            check=True,
        )
        r_ws = self._run([str(SCRIPT), "--list"], cwd=str(proj_b), check=True)
        ws_rows = self._table_rows(r_ws.stdout)
        self.assertIn("⏳ NEXT", ws_rows["proj_a:F3"])
        self.assertIn("[blocked: F1 (NEXT) -> F2 (NEXT)]", ws_rows["proj_a:F3"])
        self.assertIn("⏳ NEXT", ws_rows["proj_b:F2"])
        self.assertIn("[blocked: proj_a:F1 (NEXT) -> proj_a:F2 (NEXT) -> proj_a:F3 (NEXT)]", ws_rows["proj_b:F2"])
        self.assertIn("🎯 NEXT", ws_rows["proj_b:F1"])

        r_ws_ready = self._run([str(SCRIPT), "--list", "NEXT", "--ready"], cwd=str(proj_b), check=True)
        self.assertIn("proj_a:F1", r_ws_ready.stdout)
        self.assertIn("proj_a:F4", r_ws_ready.stdout)
        self.assertIn("proj_b:F1", r_ws_ready.stdout)
        self.assertNotIn("proj_a:F2", r_ws_ready.stdout)
        self.assertNotIn("proj_b:F2", r_ws_ready.stdout)

        # Completing F1 to REVIEW keeps F2 blocked ([blocked: F1 (REVIEW)]); archiving F1 to DONE unblocks F2 with [deps: DONE]
        self._run([str(SCRIPT), "--done", "F1", "-m", "d1"], cwd=str(proj_a), check=True)
        r_after_rev = self._run([str(SCRIPT), "--list"], cwd=str(proj_b), check=True)
        ws_rev = self._table_rows(r_after_rev.stdout)
        self.assertIn("⏳ NEXT", ws_rev["proj_a:F2"])
        self.assertIn("[blocked: F1 (REVIEW)]", ws_rev["proj_a:F2"])
        self._run([str(SCRIPT), "--done", "F1"], cwd=str(proj_a), check=True)
        r_after_done = self._run([str(SCRIPT), "--list"], cwd=str(proj_b), check=True)
        ws_after = self._table_rows(r_after_done.stdout)
        self.assertIn("🎯 NEXT", ws_after["proj_a:F2"])
        self.assertIn("[deps: DONE]", ws_after["proj_a:F2"])
        self.assertIn("⏳ NEXT", ws_after["proj_a:F3"])
        self.assertIn("[blocked: F2 (NEXT)]", ws_after["proj_a:F3"])
        self.assertNotIn("<- start:", ws_after["proj_a:F3"])

        r_none_ready = self._run([str(SCRIPT), "--list", "--archive", "--ready"], cwd=str(proj_a), check=True)
        self.assertIn("No matching tasks (archive, ready)", r_none_ready.stdout)

        # CANCELED blocker does not append <- start: and cycle falls back safely to file order
        cyc = ws / "cyc_list"
        cyc.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(cyc), check=True)
        (cyc / "TODO.md").write_text(
            "# 🎯 [NEXT] F1: Cycle A\n\n- Depends on: F2\n\n"
            "# 🎯 [NEXT] F2: Cycle B\n\n- Depends on: F1\n\n"
            "# 🎯 [NEXT] F3: Ready C\n\nBody C\n",
            encoding="utf-8",
        )
        r_cyc_list = self._run([str(SCRIPT), "--list"], cwd=str(cyc), check=True)
        self.assertLess(r_cyc_list.stdout.index("F3"), r_cyc_list.stdout.index("F1"))
        self.assertLess(r_cyc_list.stdout.index("F1"), r_cyc_list.stdout.index("F2"))
        self.assertIn("⏳ NEXT", r_cyc_list.stdout)

        # Blocked WIP retains canonical 🔵 WIP badge with full mixed-status unblock chain in local and workspace list
        wip_ws = ws / "wip_chain_ws"
        wip_proj = wip_ws / "alpha"
        wip_proj.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(wip_proj), check=True)
        self._run([str(SCRIPT), "--add", "Root WIP", "--status", "WIP"], cwd=str(wip_proj), check=True)
        self._run([str(SCRIPT), "--add", "Mid NEXT", "--next", "--depends", "F1"], cwd=str(wip_proj), check=True)
        self._run([str(SCRIPT), "--add", "Child WIP", "--status", "WIP", "--depends", "F2"], cwd=str(wip_proj), check=True)
        self._run([str(SCRIPT), "--add", "Leaf NEXT", "--next", "--depends", "F3"], cwd=str(wip_proj), check=True)

        r_wip_local = self._run([str(SCRIPT), "--list"], cwd=str(wip_proj), check=True)
        wip_rows = self._table_rows(r_wip_local.stdout)
        self.assertNotIn("⏳ WIP", r_wip_local.stdout)
        self.assertIn("🔵 WIP", wip_rows["F1"])
        self.assertIn("🔵 WIP", wip_rows["F3"])
        self.assertIn("[blocked: F1 (WIP) -> F2 (NEXT)]", wip_rows["F3"])
        self.assertIn("⏳ NEXT", wip_rows["F2"])
        self.assertIn("[blocked: F1 (WIP)]", wip_rows["F2"])
        self.assertIn("⏳ NEXT", wip_rows["F4"])
        self.assertIn("[blocked: F1 (WIP) -> F2 (NEXT) -> F3 (WIP)]", wip_rows["F4"])
        r_wip_ready = self._run([str(SCRIPT), "--list", "--ready"], cwd=str(wip_proj), check=True)
        self.assertIn("F1", r_wip_ready.stdout)
        self.assertNotIn("F3", r_wip_ready.stdout)

        (wip_ws / ".todo_projects").write_text("alpha\n", encoding="utf-8")
        r_wip_ws = self._run([str(SCRIPT), "--list"], cwd=str(wip_ws), check=True)
        wip_ws_rows = self._table_rows(r_wip_ws.stdout)
        self.assertNotIn("⏳ WIP", r_wip_ws.stdout)
        self.assertIn("🔵 WIP", wip_ws_rows["alpha:F1"])
        self.assertIn("🔵 WIP", wip_ws_rows["alpha:F3"])
        self.assertIn("[blocked: F1 (WIP) -> F2 (NEXT)]", wip_ws_rows["alpha:F3"])
        self.assertIn("⏳ NEXT", wip_ws_rows["alpha:F2"])
        self.assertIn("⏳ NEXT", wip_ws_rows["alpha:F4"])
        self.assertIn("[blocked: F1 (WIP) -> F2 (NEXT) -> F3 (WIP)]", wip_ws_rows["alpha:F4"])
        r_wip_ws_ready = self._run([str(SCRIPT), "--list", "--ready"], cwd=str(wip_ws), check=True)
        self.assertIn("alpha:F1", r_wip_ws_ready.stdout)
        self.assertNotIn("alpha:F3", r_wip_ws_ready.stdout)


if __name__ == "__main__":
    unittest.main()
