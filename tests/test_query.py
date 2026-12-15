#!/usr/bin/env python3
"""Positional query filters, focused dimming, overview routing, and search parity tests."""

import os
import unittest
from tests.helpers import INSTALL_SH, SCRIPT, TodoMdTestCase


class TestQuery(TodoMdTestCase):
    def test_case_insensitive_status_keyword_filters_and_removed_flags_rejected(self):
        proj = self.tmp / "status_kw_check"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Next item", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Done item"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F2", "-m", "done"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Canceled item"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F3", "-m", "drop"], cwd=str(proj), check=True)

        for kw, expected_title in (
            ("next", "Next item"),
            ("Next", "Next item"),
            ("NEXT", "Next item"),
            ("done", "Done item"),
            ("Done", "Done item"),
            ("DONE", "Done item"),
            ("canceled", "Canceled item"),
            ("Canceled", "Canceled item"),
            ("CANCELED", "Canceled item"),
        ):
            with self.subTest(kw=kw):
                r_kw = self._run([str(SCRIPT), kw], cwd=str(proj), check=True)
                self.assertIn(expected_title, r_kw.stdout)

        for bad_args in (
            ["-w"],
            ["--workspace"],
            ["--no-commit", "--add", "Task"],
            ["--add", "Task", "--no-commit"],
            ["--add", "Task", "--id-only"],
            ["--add", "Task", "--top"],
            ["--add", "Task", "-n"],
            ["--edit", "F1", "-n"],
            ["--edit", "F1", "--top"],
            ["--filter", "F1"],
            ["--filter=F1"],
            ["--focused=F1"],
            ["--focus=F1"],
            ["--with-hold"],
            ["-a"],
            ["--done", "F1", "-a"],
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(proj))
                self.assertNotEqual(proc.returncode, 0, msg=f"args={bad_args!r}\nstdout={proc.stdout}")

    def test_default_quest_log_overview_multi_show_focused_dimming_and_status_filters(self):
        proj = self.tmp / "ql"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        for title, extra in (
            ("Alpha", []),
            ("Beta", ["--depends", "F1"]),
            ("Gamma", ["--status", "HOLD"]),
            ("Delta", []),
        ):
            self._run([str(SCRIPT), "--add", title, *extra], cwd=str(proj), check=True)

        # Default view is the Quest-Log; --overview / --full render the Markdown overview
        out = self._run([str(SCRIPT)], cwd=str(proj), check=True).stdout
        self.assertIn("Chain 1 -> F2: Beta", out)
        self.assertIn("Standalone tasks:", out)
        out_ov = self._run([str(SCRIPT), "--overview"], cwd=str(proj), check=True).stdout
        self.assertNotIn("Chain 1 ->", out_ov)
        self.assertIn("F1", out_ov)
        out_full = self._run([str(SCRIPT), "--full"], cwd=str(proj), check=True).stdout
        self.assertNotIn("Chain 1 ->", out_full)
        self.assertIn("F1: Alpha", out_full)

        # Multi-ID show: space- and comma-separated, blank-line separated, same output
        out_multi = self._run([str(SCRIPT), "F1", "F2"], cwd=str(proj), check=True).stdout
        out_multi_show = self._run([str(SCRIPT), "--show", "F1,F2"], cwd=str(proj), check=True).stdout
        self.assertEqual(out_multi, out_multi_show)
        self.assertLess(out_multi.index("Task: F1"), out_multi.index("Task: F2"))
        self.assertIn("\n\nTask: F2", out_multi)
        r_miss = self._run([str(SCRIPT), "--show", "F1", "F99"], cwd=str(proj))
        self.assertNotEqual(r_miss.returncode, 0)
        self.assertIn("Task: F1", r_miss.stdout)

        # Contextual focus (-F / --focused): renders full Quest-Log with matched tasks normal and non-matching dimmed,
        # plus Next actionable for a single ID
        env_color = {**os.environ, "FORCE_COLOR": "1"}
        env_color.pop("NO_COLOR", None)
        out_focus = self._run([str(SCRIPT), "--focused", "F4"], cwd=str(proj), env=env_color, check=True).stdout
        out_focus_short = self._run([str(SCRIPT), "F4", "-F"], cwd=str(proj), env=env_color, check=True).stdout
        self.assertEqual(out_focus, out_focus_short)
        self.assertIn("Chain 1 -> F2: Beta", out_focus)
        self.assertIn("Delta", out_focus)
        self.assertIn("Next actionable: F4", out_focus)
        delta_line = [ln for ln in out_focus.splitlines() if "Delta" in ln][0]
        beta_line = [ln for ln in out_focus.splitlines() if "Beta" in ln and "Chain 1" not in ln][0]
        self.assertFalse(delta_line.startswith("\033[2"), msg=delta_line)
        self.assertTrue(beta_line.startswith("\033[2m"), msg=beta_line)

        out_f2_focus = self._run([str(SCRIPT), "F2", "-F"], cwd=str(proj), check=True).stdout
        self.assertIn("Chain 1 -> F2: Beta", out_f2_focus)
        self.assertIn("Next actionable: F1", out_f2_focus)

        # Status filters (positional keyword and --status) and top-level -n N
        out_hold = self._run([str(SCRIPT), "HOLD"], cwd=str(proj), check=True).stdout
        self.assertIn("Gamma", out_hold)
        self.assertNotIn("Alpha", out_hold)
        out_wip = self._run([str(SCRIPT), "--status", "WIP"], cwd=str(proj), check=True).stdout
        self.assertIn("Chain: (none)", out_wip)
        r_done = self._run([str(SCRIPT), "DONE"], cwd=str(proj))
        self.assertEqual(r_done.returncode, 0, msg=r_done.stderr)
        out_lim = self._run([str(SCRIPT), "-n", "1"], cwd=str(proj), check=True).stdout
        self.assertNotIn("Delta", out_lim)
        for bad in (["--status", "bogus"], ["--focused"], ["-F"], ["--numbered=middle"]):
            with self.subTest(bad=bad):
                self.assertNotEqual(self._run([str(SCRIPT), *bad], cwd=str(proj)).returncode, 0)

    def test_project_alias_search_parity_across_card_bundle_last_list_and_overview(self):
        ws = self.tmp / "ws_alias_search"
        orch = ws / "orch"
        ext_rb = ws / "external-run-block-checkout"
        for d in (orch, ext_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)
        (orch / ".todo_projects").write_text("orch\nrb=../external-run-block-checkout\n", encoding="utf-8")

        self._run(
            [str(SCRIPT), "-C", str(ext_rb), "--add", "F", "Aliased runner feature", "--next", "-b", "Alias target body."],
            check=True,
        )

        # 1. Single-card search with alias (`todo rb:F1 -s rb:F1` and `todo rb F1 -s rb:F1`)
        for show_args in (["rb:F1", "-s", "rb:F1"], ["rb", "F1", "-s", "rb:F1"], ["--show", "rb:F1", "-s", "rb:F1"]):
            with self.subTest(show_args=show_args):
                r_show = self._run([str(SCRIPT), *show_args], cwd=str(orch), check=True)
                self.assertIn("Task: F1", r_show.stdout)
                self.assertIn("Aliased runner feature", r_show.stdout)

        # 2. Bundle with alias search (`todo rb:F1 -s rb:F1 -B`, `todo rb -s rb:F1 -B`, `todo -s rb:F1 -B`)
        for b_args in (["rb:F1", "-s", "rb:F1", "-B"], ["rb", "-s", "rb:F1", "-B"], ["-s", "rb:F1", "-B"]):
            with self.subTest(b_args=b_args):
                r_b = self._run([str(SCRIPT), *b_args], cwd=str(orch), check=True)
                self.assertIn("Bundle-Protocol: 1", r_b.stdout)
                self.assertIn("Task: F1", r_b.stdout)
                self.assertIn(f"Bundle-Workdir: {ext_rb.resolve()}", r_b.stdout)
                self.assertIn(f"Dir: {ext_rb.resolve()}", r_b.stdout)
                self.assertNotIn("\nWorkdir:", r_b.stdout)

        # 3. --last-id and --last with alias search
        self.assertEqual(
            self._run([str(SCRIPT), "rb:F1", "-s", "rb:F1", "--last-id"], cwd=str(orch), check=True).stdout.strip(),
            "rb:F1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "rb", "-s", "rb:F1", "--last-id"], cwd=str(orch), check=True).stdout.strip(),
            "F1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "-s", "rb:F1", "--last-id"], cwd=str(orch), check=True).stdout.strip(),
            "rb:F1",
        )
        r_last = self._run([str(SCRIPT), "-s", "rb:F1", "--last"], cwd=str(orch), check=True)
        self.assertIn("Task: F1", r_last.stdout)

        # 4. Single-project -l and --overview with alias search (`todo rb -l -s rb:F1`, `todo rb --overview -s rb:F1`, `todo --full -s rb:F1`)
        r_lst = self._run([str(SCRIPT), "rb", "-l", "-s", "rb:F1"], cwd=str(orch), check=True)
        self.assertIn("F1", r_lst.stdout)
        self.assertIn("Aliased runner feature", r_lst.stdout)

        r_ov = self._run([str(SCRIPT), "rb", "--overview", "-s", "rb:F1"], cwd=str(orch), check=True)
        self.assertIn("F1: Aliased runner feature", r_ov.stdout)

        r_full_s = self._run([str(SCRIPT), "--full", "-s", "rb:F1"], cwd=str(orch), check=True)
        self.assertIn("Task: F1", r_full_s.stdout)

        # 5. Removed dead helpers are absent from compiled module
        for dead_sym in (
            "QUEST_LOG_USAGE",
            "_collect_task_refs",
            "cmd_last_id",
            "cmd_last",
            "cmd_archive_view",
            "LEGACY_REPO_MARKER",
            "_remove_legacy_binary",
            "LEGACY_BARE_COMMANDS",
            "REMOVED_FLAGS",
            "SYNTHETIC_STATUS_HINTS",
        ):
            with self.subTest(dead_sym=dead_sym):
                self.assertFalse(hasattr(self.todo_md_mod, dead_sym))
        install_txt = INSTALL_SH.read_text(encoding="utf-8")
        self.assertIn("$CMD_NAME --init", install_txt)
        self.assertNotIn("$CMD_NAME init'", install_txt)

    def test_unify_positional_filters_focused_dimming_search_and_all_across_todo_projects(self):
        ws = self.tmp / "unify_ws"
        todo_flow = ws / "todo_flow"
        child_md = ws / "todo-md"
        child_rb = ws / "run-block"
        for d in (todo_flow, child_md, child_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)

        (todo_flow / ".todo_projects").write_text("todo_flow\ntodo-md\nrun-block\n", encoding="utf-8")

        self._run(
            [str(SCRIPT), "-C", str(child_md), "--add", "Nested todo_projects support", "--next"],
            check=True,
        )  # todo-md:F1
        self._run(
            [str(SCRIPT), "-C", str(child_md), "--add", "Archived completed leaf task", "--next"],
            check=True,
        )  # todo-md:F2
        self._run([str(SCRIPT), "-C", str(child_md), "--done", "--archive", "F2", "-m", "done"], check=True)

        self._run(
            [str(SCRIPT), "-C", str(child_rb), "--add", "Runner isolation", "--next"],
            check=True,
        )  # run-block:F1
        self._run(
            [str(SCRIPT), "-C", str(child_rb), "--add", "Dropped experiment", "--next"],
            check=True,
        )  # run-block:F2
        self._run([str(SCRIPT), "-C", str(child_rb), "--cancel", "F2", "-m", "superseded"], check=True)

        self._run(
            [
                str(SCRIPT),
                "-C",
                str(todo_flow),
                "--add",
                "Orchestrator rollout",
                "--next",
                "--depends",
                "todo-md:F1",
                "-b",
                "Coordinates rollout after todo-md:F1 lands.",
            ],
            check=True,
        )  # todo_flow:F1

        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        color_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "140"}

        # 1. Positional project filter without -F (`todo run-block`) shows only run-block tasks;
        #    with -F (`todo run-block -F`), shows full Quest-Log with run-block in white and other projects in gray
        r_rb_only = self._run([str(SCRIPT), "run-block"], cwd=str(todo_flow), env=color_env, check=True)
        self.assertIn("run-block:F1", r_rb_only.stdout)
        self.assertNotIn("todo-md:F1", r_rb_only.stdout)

        r_rb_focus = self._run([str(SCRIPT), "run-block", "-F"], cwd=str(todo_flow), env=color_env, check=True)
        rb_line = [ln for ln in r_rb_focus.stdout.splitlines() if "Runner isolation" in ln][0]
        md_line = [ln for ln in r_rb_focus.stdout.splitlines() if "Nested todo_projects" in ln][0]
        self.assertFalse(rb_line.startswith("\033[2"), msg=rb_line)
        self.assertTrue(md_line.startswith("\033[2;3m"), msg=md_line)

        # 2. Project-qualified task focus `todo todo-md:F1 -F` shows todo-md:F1 in white and all other tasks in gray,
        #    plus Next actionable: todo-md:F1
        r_qual_f = self._run([str(SCRIPT), "todo-md:F1", "-F"], cwd=str(todo_flow), env=color_env, check=True)
        plain_qual_f = self.todo_md_mod._strip_ansi(r_qual_f.stdout)
        self.assertIn("todo-md:F1", plain_qual_f)
        self.assertIn("run-block:F1", plain_qual_f)
        self.assertIn("Next actionable: todo-md:F1", plain_qual_f)
        q_md_line = [ln for ln in r_qual_f.stdout.splitlines() if "Nested todo_projects" in ln][0]
        q_rb_line = [ln for ln in r_qual_f.stdout.splitlines() if "Runner isolation" in ln][0]
        q_fl_line = [ln for ln in r_qual_f.stdout.splitlines() if "Orchestrator rollout" in ln and "Chain 1" not in ln][0]
        self.assertFalse(q_md_line.startswith("\033[2"), msg=q_md_line)
        self.assertTrue(q_rb_line.startswith("\033[2"), msg=q_rb_line)
        self.assertTrue(q_fl_line.startswith("\033[2"), msg=q_fl_line)

        # 3. Search (-s / --search): without -F shows only matching tasks with bold-yellow match spans;
        #    with -F dims non-matching tasks while matched rows stay white with bold-yellow match spans
        r_s_only = self._run([str(SCRIPT), "-s", "Runner"], cwd=str(todo_flow), env=color_env, check=True)
        self.assertIn("\033[1;93mRunner\033[0m isolation", r_s_only.stdout)
        self.assertNotIn("Nested todo_projects", r_s_only.stdout)

        r_s_focus = self._run([str(SCRIPT), "-s", "Runner", "-F"], cwd=str(todo_flow), env=color_env, check=True)
        sf_rb = [ln for ln in r_s_focus.stdout.splitlines() if "isolation" in ln][0]
        sf_md = [ln for ln in r_s_focus.stdout.splitlines() if "Nested todo_projects" in ln][0]
        self.assertIn("\033[1;93mRunner\033[0m isolation", sf_rb)
        self.assertFalse(sf_rb.startswith("\033[2"), msg=sf_rb)
        self.assertTrue(sf_md.startswith("\033[2"), msg=sf_md)

        # 4. --all unifies active and archived (DONE/CANCELED) tasks across Quest-Log, -s, and -F
        r_all_s_done = self._run(
            [str(SCRIPT), "--all", "-s", "Archived completed leaf"], cwd=str(todo_flow), check=True
        )
        self.assertIn("todo-md:F2", r_all_s_done.stdout)
        self.assertIn("✅ DONE", r_all_s_done.stdout)
        self.assertNotIn("run-block:F2", r_all_s_done.stdout)

        # 5. --archive auto-selects --list view of TODO_ARCHIVE.md
        r_arch_scoped = self._run(
            [str(SCRIPT), "--archive", "todo-md:F2"], cwd=str(todo_flow), check=True
        )
        self.assertIn("todo-md:F2", r_arch_scoped.stdout)
        self.assertNotIn("run-block:F2", r_arch_scoped.stdout)

        r_arch_focus = self._run(
            [str(SCRIPT), "--archive", "todo-md:F2", "-F"], cwd=str(todo_flow), check=True
        )
        self.assertIn("todo-md:F2", r_arch_focus.stdout)
        self.assertIn("run-block:F2", r_arch_focus.stdout)


if __name__ == "__main__":
    unittest.main()
