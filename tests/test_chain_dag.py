#!/usr/bin/env python3
"""Execution chain DAG construction, orchestrator scoping, and reverse dependency tests."""

import os
from pathlib import Path
import pty
import re
import subprocess
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestChainDag(TodoMdTestCase):
    def test_reverse_dependency_visibility_blocks_summary_and_hold_list_suffix(self):
        ws = self.tmp / "ws_reverse_blocks"
        orch = ws / "orch"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        for d in (orch, proj_a, proj_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (orch / ".todo_projects").write_text("orch\nproj_a\nproj_b\n", encoding="utf-8")

        # In proj_a:
        # - F1 (HOLD): blocks F2 directly, and F3 transitively (F1 -> F2 -> F3), plus F4 (DONE) and F5 (CANCELED)
        # - F6 (HOLD): blocks only F7 directly (1 open, no extra transitive dependents)
        self._run([str(SCRIPT), "--add", "F", "Held foundation", "--status", "HOLD", "-m", "waiting on API"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Direct dependent", "--next", "--depends", "F1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Transitive dependent", "--depends", "F2"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Completed dependent", "--depends", "F1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F4", "-m", "done"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Canceled dependent", "--depends", "F1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--cancel", "F5", "-m", "dropped"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Single blocker", "--status", "HOLD", "-m", "waiting on env"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Single waiter", "--next", "--depends", "F6"], cwd=str(proj_a), check=True)

        # In proj_b: F1 (NEXT) and in orch: F1 depends on proj_a:F1 -> proj_b:F1
        self._run([str(SCRIPT), "--add", "F", "Repo B target", "--next"], cwd=str(proj_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Orch wave", "--next", "--depends", "proj_a:F1 -> proj_b:F1"],
            cwd=str(orch),
            check=True,
        )

        # 1. Standalone child repo inspection (strict one-way boundary: no cross-project dependents from orch)
        r_f1_local = self._run([str(SCRIPT), "F1"], cwd=str(proj_a), check=True)
        self.assertIn(
            "Blocks (1 direct, 2 transitive): F2 🎯 [NEXT], F3 ⚪ [NEW]",
            r_f1_local.stdout,
        )
        self.assertNotIn("F4", r_f1_local.stdout)
        self.assertNotIn("F5", r_f1_local.stdout)
        self.assertNotIn("proj_b:F1", r_f1_local.stdout)
        self.assertNotIn("orch:F1", r_f1_local.stdout)

        r_f6_local = self._run([str(SCRIPT), "F6"], cwd=str(proj_a), check=True)
        self.assertIn("Blocks (1 open): F7 🎯 [NEXT]", r_f6_local.stdout)

        # F2 has both Dependencies (...) and Blocks (...) immediately below it
        r_f2_local = self._run([str(SCRIPT), "F2"], cwd=str(proj_a), check=True)
        self.assertIn(
            "Dependencies (blocked): F1 ⏸️ [HOLD]\nBlocks (1 open): F3 ⚪ [NEW]",
            r_f2_local.stdout,
        )

        # Flat table view (`todo HOLD -l`) appends `[blocks: ...]` on HOLD rows
        r_hold_list = self._run([str(SCRIPT), "HOLD", "-l"], cwd=str(proj_a), check=True)
        hold_rows = self._table_rows(r_hold_list.stdout)
        self.assertIn("[blocks: F2, F3]", hold_rows["F1"])
        self.assertIn("[blocks: F7]", hold_rows["F6"])

        # Overview also includes Blocks (...)
        r_ov_local = self._run([str(SCRIPT), "--overview", "--full"], cwd=str(proj_a), check=True)
        self.assertIn("Blocks (1 direct, 2 transitive): F2 🎯 [NEXT], F3 ⚪ [NEW]", r_ov_local.stdout)
        self.assertIn("Blocks (1 open): F7 🎯 [NEXT]", r_ov_local.stdout)

        # 2. Orchestrator inspection surfaces both local and cross-project open dependents
        r_f1_orch = self._run([str(SCRIPT), "proj_a:F1"], cwd=str(orch), check=True)
        self.assertIn("Blocks (3 direct, 4 transitive):", r_f1_orch.stdout)
        self.assertIn("proj_a:F2 🎯 [NEXT]", r_f1_orch.stdout)
        self.assertIn("proj_a:F3 ⚪ [NEW]", r_f1_orch.stdout)
        self.assertIn("proj_b:F1 🎯 [NEXT]", r_f1_orch.stdout)
        self.assertIn("F1 🎯 [NEXT]", r_f1_orch.stdout)

        r_ws_hold_list = self._run(
            [str(SCRIPT), "HOLD", "-l"],
            cwd=str(orch),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        ws_hold_rows = self._table_rows(r_ws_hold_list.stdout)
        for dep_ref in ("proj_a:F2", "proj_a:F3", "proj_b:F1", "F1"):
            self.assertIn(dep_ref, ws_hold_rows["proj_a:F1"])
        self.assertIn("[blocks: ", ws_hold_rows["proj_a:F1"])
        self.assertIn("[blocks: proj_a:F7]", ws_hold_rows["proj_a:F6"])

    def test_chain_todo_projects_orchestrator_dag_child_scoping_cwd_refs_and_ansi_dimming(self):
        ws = self.tmp / "ws_orch"
        todo_flow = ws / "todo_flow"
        child_rb = ws / "run-block"
        child_md = ws / "todo-md"
        unlisted_proj = ws / "unlisted_proj"
        for d in (todo_flow, child_rb, child_md, unlisted_proj):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        # Configure .todo_projects in todo_flow listing run-block and todo-md (unlisted_proj is excluded)
        (todo_flow / ".todo_projects").write_text(
            "# Workspace projects managed by todo_flow\nrun-block\ntodo-md  # inline comment\n",
            encoding="utf-8",
        )

        # Unlisted project has an open task that should be excluded when .todo_projects is present
        self._run([str(SCRIPT), "--add", "F", "Unlisted project task"], cwd=str(unlisted_proj), check=True)

        # Child project run-block has F1 (which will be sequenced by todo_flow), standalone F2,
        # finale F3 (with local DONE prerequisite D1), and held branch H -> F4
        self._run([str(SCRIPT), "--add", "F", "Run block sequenced task", "--next"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--add", "F", "Run block standalone task", "--next"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--add", "D", "Run block done design"], cwd=str(child_rb), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(child_rb), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Run block finale task", "--next", "--depends", "D1"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "D", "Run block held root", "--status", "HOLD"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Run block held leaf", "--next", "--depends", "D2"],
            cwd=str(child_rb),
            check=True,
        )

        # Child project todo-md has F1 (part of the cross-project chain), standalone F2,
        # finale F3 (after local DONE D1), and held task D2
        self._run([str(SCRIPT), "--add", "F", "Todo md downstream task", "--next"], cwd=str(child_md), check=True)
        self._run([str(SCRIPT), "--add", "F", "Todo md standalone task", "--next"], cwd=str(child_md), check=True)
        self._run([str(SCRIPT), "--add", "D", "Todo md done design"], cwd=str(child_md), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(child_md), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Todo md finale task", "--next", "--depends", "D1"],
            cwd=str(child_md),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "D", "Todo md held task", "--status", "HOLD"],
            cwd=str(child_md),
            check=True,
        )

        # Orchestrator todo_flow has D1 (design), F1 (work), and F2 sequencing:
        # F1, D1 -> run-block:F1 -> todo-md:F1
        # Plus an unrelated chain in todo_flow (F3 -> F4) and standalone F5
        self._run([str(SCRIPT), "--add", "D", "Flow design prereq", "--next"], cwd=str(todo_flow), check=True)
        self._run([str(SCRIPT), "--add", "F", "Flow work prereq", "--next"], cwd=str(todo_flow), check=True)
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Flow release milestone",
                "--depends",
                "F1, D1 -> run-block:F1 -> todo-md:F1",
            ],
            cwd=str(todo_flow),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "F", "Flow internal step 1"], cwd=str(todo_flow), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Flow internal step 2", "--depends", "F3"],
            cwd=str(todo_flow),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "F", "Flow standalone task"], cwd=str(todo_flow), check=True)

        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        base_env["COLUMNS"] = "160"

        # 1. Running `todo` inside orchestrator todo_flow automatically builds chains across
        # todo_flow, run-block, and todo-md, and formats todo_flow tasks without prefix
        r_orch = self._run([str(SCRIPT), "--numbered=right"], cwd=str(todo_flow), env=base_env, check=True)
        out_orch = r_orch.stdout
        self.assertIn("D1", out_orch)
        self.assertIn("F1", out_orch)
        self.assertNotIn("todo_flow:D1", out_orch)
        self.assertIn("run-block:F1", out_orch)
        self.assertIn("🔒 blocked by: D1 · 🔓 unblocks: 2", out_orch)
        self.assertIn("todo-md:F1", out_orch)
        self.assertIn("run-block:F3", out_orch)
        self.assertIn("todo-md:F3", out_orch)
        self.assertNotIn("unlisted_proj", out_orch)

        # 3. Running `todo` directly inside child project `run-block` is 100% self-contained:
        # - never scans parent/sibling directories or discovers enclosing orchestrator `todo_flow`
        # - omits `run-block:` prefix for local tasks (F1, F2, F3)
        # - `-p todo_flow` and `todo_flow:F1` fail explicitly requiring `.todo_projects`
        r_child_direct = self._run([str(SCRIPT), "--numbered=right"], cwd=str(child_rb), env=base_env, check=True)
        out_direct = r_child_direct.stdout
        self.assertNotIn("Chain finales:", out_direct)
        self.assertIn("50% · 1/2 · Chain 1 -> F3: Run block finale task:", out_direct)
        self.assertIn("F3", out_direct)
        self.assertIn("🟢 ready · 🏁 FINAL · 🔥 COMBO", out_direct)
        self.assertNotIn("todo-md:", out_direct)
        self.assertNotIn("todo_flow:", out_direct)
        self.assertIn("Standalone tasks:", out_direct)
        self.assertIn("F1", out_direct)
        self.assertIn("F2", out_direct)
        self.assertIn("Held branches:", out_direct)
        self.assertIn("D2 (HOLD) -> F4 (NEXT)", out_direct)

        for child_rejected in (["-p", "todo_flow"], ["--show", "todo_flow:F1"]):
            with self.subTest(child_rejected=child_rejected):
                r_rej = self._run([str(SCRIPT), *child_rejected], cwd=str(child_rb), env=base_env)
                self.assertNotEqual(r_rej.returncode, 0, msg=r_rej.stdout)
                self.assertIn(".todo_projects", r_rej.stderr)

        # 4. Positional project filter without -F (`todo run-block`) shows only run-block tasks,
        # while `-C run-block` targets standalone run-block relative to cwd
        for from_cwd, target_flag in ((ws, ["-C", "run-block"]), (todo_flow, ["run-block"]), (todo_flow, ["-p", "run-block"]), (todo_flow, ["-C", "../run-block"])):
            with self.subTest(from_cwd=from_cwd.name, target_flag=target_flag):
                r_ext = self._run(
                    [str(SCRIPT), *target_flag],
                    cwd=str(from_cwd),
                    env=base_env,
                    check=True,
                )
                out_ext = r_ext.stdout
                self.assertIn("run-block:F3", out_ext)
                self.assertIn("run-block:F1", out_ext)
                self.assertIn("run-block:F2", out_ext)
                self.assertNotIn("todo_flow:", out_ext)
                self.assertNotIn("todo-md:", out_ext)

        # 5. Project-scoped `--ready` filters to target project tasks
        r_ready = self._run(
            [str(SCRIPT), "-C", "run-block", "--ready"],
            cwd=str(ws),
            env=base_env,
            check=True,
        )
        self.assertIn("run-block:F3", r_ready.stdout)
        self.assertIn("run-block:F1", r_ready.stdout)
        self.assertIn("run-block:F2", r_ready.stdout)
        self.assertNotIn("todo_flow:", r_ready.stdout)
        self.assertNotIn("todo-md:", r_ready.stdout)

        # 6. ANSI styling in orchestrator:
        # - In pipes (default without FORCE_COLOR): no ANSI escape sequences
        self.assertNotIn("\033[", out_orch)
        # - In orchestrator default view (`todo` with no project filter), all .todo_projects tasks render un-dimmed!
        color_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "72"}
        r_color_def = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(todo_flow),
            env=color_env,
            check=True,
        )
        def_dim_lines = [ln for ln in r_color_def.stdout.splitlines() if ln.startswith("\033[2;3m")]
        self.assertEqual(def_dim_lines, [], msg=r_color_def.stdout)

        # - With `todo run-block -F`: full Quest-Log is rendered with run-block tasks in normal styling
        #   and all other projects dimmed in gray ([2;3m)!
        r_color = self._run(
            [str(SCRIPT), "run-block", "-F", "--numbered=right"],
            cwd=str(todo_flow),
            env=color_env,
            check=True,
        )
        color_lines = r_color.stdout.splitlines()
        dim_lines = [ln for ln in color_lines if ln.startswith("\033[2;3m")]
        normal_task_lines = [
            ln for ln in color_lines
            if not ln.startswith("\033[2") and re.match(r"^\s*\d+\s+\S+", ln)
        ]
        self.assertTrue(any("run-block:F1" in ln for ln in normal_task_lines), msg=r_color.stdout)
        self.assertTrue(any("run-block:F3" in ln for ln in normal_task_lines), msg=r_color.stdout)
        self.assertTrue(any("todo-md:F1" in ln for ln in dim_lines), msg=r_color.stdout)
        self.assertTrue(any("3 D1 " in ln for ln in dim_lines), msg=r_color.stdout)
        self.assertTrue(any("4 F1 " in ln for ln in dim_lines), msg=r_color.stdout)

        # Verify column alignment is identical with and without ANSI color even when wrapping at COLUMNS=72
        r_plain_72 = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(todo_flow),
            env={**base_env, "COLUMNS": "72"},
            check=True,
        )
        stripped_color = self.todo_md_mod._strip_ansi(r_color.stdout)
        self.assertEqual(stripped_color, r_plain_72.stdout)

        # - With NO_COLOR=1 (and no FORCE_COLOR) on a real PTY: plain text without ANSI codes
        master_fd, slave_fd = pty.openpty()
        try:
            proc_pty = subprocess.Popen(
                [str(SCRIPT)],
                cwd=str(todo_flow),
                env={**base_env, "NO_COLOR": "1"},
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
            )
        finally:
            os.close(slave_fd)
        pty_chunks: list[bytes] = []
        try:
            while True:
                try:
                    data = os.read(master_fd, 4096)
                    if not data:
                        break
                    pty_chunks.append(data)
                except OSError:
                    break
        finally:
            os.close(master_fd)
        rc_pty = proc_pty.wait(timeout=10)
        pty_out = b"".join(pty_chunks).decode("utf-8", errors="replace")
        self.assertEqual(rc_pty, 0, msg=pty_out)
        self.assertNotIn("\033[", pty_out)

        # 7. Support .todo_projects.local and TODO_MD_PROJECTS env override in orchestrator
        (todo_flow / ".todo_projects").unlink()
        (todo_flow / ".todo_projects.local").write_text("run-block\ntodo-md\n", encoding="utf-8")
        r_local_cfg = self._run([str(SCRIPT), "--numbered=right"], cwd=str(todo_flow), env=base_env, check=True)
        self.assertIn("🔒 blocked by: D1 · 🔓 unblocks: 2", r_local_cfg.stdout)

        (todo_flow / ".todo_projects.local").unlink()
        env_projects = {**base_env, "TODO_MD_PROJECTS": "todo_flow,run-block,todo-md"}
        r_env_orch = self._run([str(SCRIPT), "--numbered=right"], cwd=str(todo_flow), env=env_projects, check=True)
        self.assertIn("run-block:F1", r_env_orch.stdout)
        self.assertNotIn("unlisted_proj", r_env_orch.stdout)

        # Child repositories targeted via -C or -p do not inherit orchestrator status from TODO_MD_PROJECTS
        for child_flag in (["-C", str(child_rb)], ["-p", "run-block"]):
            r_child_scoped = self._run(
                [str(SCRIPT), *child_flag],
                cwd=str(todo_flow),
                env=env_projects,
                check=True,
            )
            self.assertNotIn("todo-md:F1", r_child_scoped.stdout)
            self.assertNotIn("todo_flow:", r_child_scoped.stdout)

    def test_root_anchored_chains_quest_momentum_also_in_and_all_done_tasks(self):
        mod = self.todo_md_mod
        ws = self.tmp / "ws_f52"
        todo_flow = ws / "todo_flow"
        child_rb = ws / "run-block"
        for d in (todo_flow, child_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (todo_flow / ".todo_projects").write_text("run-block\n", encoding="utf-8")

        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        base_env["COLUMNS"] = "160"
        color_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "160"}

        # 1. Forked DAG with shared DONE prerequisite (todo_flow:D1) and shared open prerequisite (run-block:F1)
        # feeding into two independent closing root goals:
        # - Goal A (run-block:F3, 4 tasks total: todo_flow:D1 [DONE] -> run-block:F1 -> run-block:F2 -> run-block:F3)
        # - Goal B (run-block:F4, 3 tasks total: todo_flow:D1 [DONE] -> run-block:F1 -> run-block:F4)
        self._run([str(SCRIPT), "--add", "D", "Shared architecture spec"], cwd=str(todo_flow), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(todo_flow), check=True)

        (child_rb / ".todo_projects.local").write_text("todo_flow\nrun-block\n", encoding="utf-8")
        self._run(
            [str(SCRIPT), "--add", "F", "Shared core parser", "--next", "--depends", "todo_flow:D1"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Goal A mid step", "--next", "--depends", "F1"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Goal A closing root", "--next", "--depends", "F2"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Goal B closing root", "--next", "--depends", "F1"],
            cwd=str(child_rb),
            check=True,
        )

        # Also add a competing NEXT chain (run-block:F5 [NEXT] -> run-block:F6 [NEXT] -> run-block:F7 [NEXT])
        # with 0 done tasks (3 tasks total) to test Quest Momentum & started-chain status floor!
        self._run([str(SCRIPT), "--add", "F", "Competing next 1", "--next"], cwd=str(child_rb), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Competing next 2", "--next", "--depends", "F5"],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Competing next root", "--next", "--depends", "F6"],
            cwd=str(child_rb),
            check=True,
        )

        # Inspect plan_execution_chains() entries directly
        old_cwd = Path.cwd()
        try:
            os.chdir(child_rb)
            dag_default = mod.build_execution_chain_dag(child_rb)
            plan_default = mod.plan_execution_chains(dag_default)
            dag_all = mod.build_execution_chain_dag(child_rb, include_done=True)
            plan_all = mod.plan_execution_chains(dag_all, include_done=True)
        finally:
            os.chdir(old_cwd)

        stats_def = plan_default["chain_stats"]
        self.assertEqual(len(stats_def), 3)
        by_root_ref = {str(e["root_ref"]): e for e in stats_def}
        self.assertEqual(set(by_root_ref), {"F3", "F4", "F7"})
        self.assertEqual(by_root_ref["F3"]["root"], (child_rb.resolve(), "F3"))
        self.assertEqual(by_root_ref["F3"]["root_title"], "Goal A closing root")
        self.assertEqual(by_root_ref["F4"]["root"], (child_rb.resolve(), "F4"))
        self.assertEqual(by_root_ref["F4"]["root_title"], "Goal B closing root")
        # Shared prerequisite F1 and todo_flow:D1 record the other root chain ref in rank order
        self.assertEqual(by_root_ref["F4"]["also_in"].get((child_rb.resolve(), "F1")), ["F3"])
        self.assertEqual(by_root_ref["F3"]["also_in"].get((child_rb.resolve(), "F1")), ["F4"])
        self.assertEqual(by_root_ref["F4"]["also_in"].get((todo_flow.resolve(), "D1")), ["F3"])
        self.assertEqual(by_root_ref["F3"]["also_in"].get((todo_flow.resolve(), "D1")), ["F4"])
        self.assertEqual(
            len(plan_all["chains"][0]),
            by_root_ref["F4"]["total_tasks"],
        )

        # Because F3 and F4 chains already have done_count=1 > 0, their started-chain status floor is NEXT (1),
        # and their weighted_velocity (1/3 and 1/4) > 0 beats unstarted F7 (0/3), even though F1..F4 are NEW!
        self.assertEqual([str(e["root_ref"]) for e in stats_def], ["F4", "F3", "F7"])

        # Verify CLI output without --all:
        r_def = self._run([str(SCRIPT), "--numbered=right"], cwd=str(child_rb), env=base_env, check=True)
        out_def = r_def.stdout
        self.assertIn("33% · 1/3 · Chain 1 -> F4: Goal B closing root:", out_def)
        self.assertIn("25% · 1/4 · Chain 2 -> F3: Goal A closing root:", out_def)
        self.assertIn("0% · 0/3 · Chain 3 -> F7: Competing next root:", out_def)
        self.assertIn("🔗 also in: F3", out_def)
        self.assertIn("🔗 also in: F4", out_def)
        self.assertNotIn("todo_flow:D1", out_def)

        # Verify CLI output with --all (plain text and ANSI color with target highlighting):
        r_all_plain = self._run([str(SCRIPT), "--numbered=right", "--all"], cwd=str(child_rb), env=base_env, check=True)
        out_all_plain = r_all_plain.stdout
        self.assertIn("todo_flow:D1", out_all_plain)
        self.assertIn("✅ DONE", out_all_plain)
        self.assertRegex(out_all_plain, r"todo_flow:D1\s+✅ DONE\s+Shared architecture spec.*🔗 also in: F3")
        self.assertRegex(out_all_plain, r"todo_flow:D1\s+✅ DONE\s+Shared architecture spec.*🔗 also in: F4")
        self.assertLess(out_all_plain.index("1 todo_flow:D1"), out_all_plain.index("2 F1"))

        # Test composable ANSI styling under --all:
        # - DONE (todo_flow:D1) -> [2;90m with green [32m✅ DONE[0m badge
        r_all_color = self._run([str(SCRIPT), "--numbered=right", "--all"], cwd=str(child_rb), env=color_env, check=True)
        self.assertTrue(
            any(ln.startswith("\033[2;90m") and "\033[32m✅ DONE\033[0m" in ln and "todo_flow:D1" in ln for ln in r_all_color.stdout.splitlines()),
            msg=r_all_color.stdout,
        )
        self.assertEqual(mod._strip_ansi(r_all_color.stdout), out_all_plain)

        # - focused DONE (`todo --numbered=right --all todo_flow:D1 -F`) dims other tasks while keeping todo_flow:D1
        r_all_hl_ext = self._run(
            [str(SCRIPT), "--numbered=right", "--all", "todo_flow:D1", "-F"],
            cwd=str(child_rb),
            env=color_env,
            check=True,
        )
        self.assertTrue(
            any(
                "\033[32m✅ DONE\033[0m" in ln and "todo_flow:D1" in ln
                for ln in r_all_hl_ext.stdout.splitlines()
            ),
            msg=r_all_hl_ext.stdout,
        )

        # 2. Verify monotonic Quest Momentum across `todo --status ... WIP` and `todo --done ...`:
        # Switch F2 in Goal A (F3 chain) to WIP -> F3 chain becomes active quest (tier 0) and ranks #1!
        self._run([str(SCRIPT), "--status", "F2", "WIP"], cwd=str(child_rb), check=True)
        old_cwd = Path.cwd()
        try:
            os.chdir(child_rb)
            plan_wip = mod.plan_execution_chains(mod.build_execution_chain_dag(child_rb))
        finally:
            os.chdir(old_cwd)
        f3_wip_entry = next(e for e in plan_wip["chain_stats"] if e["root_ref"] == "F3")
        self.assertEqual(plan_wip["chain_stats"][0]["root_ref"], "F3")
        self.assertTrue(f3_wip_entry["is_active_quest"])
        self.assertEqual(f3_wip_entry["best_status"], 0)
        rank_key_before_done = f3_wip_entry["rank_key"]

        # Now complete F1 and then F2 via `todo --done` (leaving F3 in NEXT status, not yet switched to WIP!):
        # Because F2 is now the most recently completed DONE task at the top of TODO_ARCHIVE.md,
        # Goal A retains `is_active_quest=True` (tier 0), its rank_key is monotonically non-increasing,
        # and it stays at Chain 1 above F7 (all NEXT)!
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done"], cwd=str(child_rb), check=True)
        # Add another step F8 after F3 so Goal A (now rooted at F8) remains a 2-open-task chain after F2 is done
        self._run(
            [str(SCRIPT), "--add", "F", "Goal A post-root step", "--next", "--depends", "F3"],
            cwd=str(child_rb),
            check=True,
        )
        old_cwd = Path.cwd()
        try:
            os.chdir(child_rb)
            plan_before_f2_done = mod.plan_execution_chains(mod.build_execution_chain_dag(child_rb))
        finally:
            os.chdir(old_cwd)
        f8_before = next(e for e in plan_before_f2_done["chain_stats"] if e["root_ref"] == "F8")
        # Completing F1 turns F4 into a 1-open-task ready work finale (Chain 1), followed by F8 (Chain 2) ahead of F7
        self.assertEqual([e["root_ref"] for e in plan_before_f2_done["chain_stats"]], ["F4", "F8", "F7"])

        # Complete WIP task F2 -> remaining open tasks in F8 chain are F3 (NEW) and F8 (NEW)!
        self._run([str(SCRIPT), "--done", "--archive", "F2", "-m", "done"], cwd=str(child_rb), check=True)
        old_cwd = Path.cwd()
        try:
            os.chdir(child_rb)
            plan_after_f2_done = mod.plan_execution_chains(mod.build_execution_chain_dag(child_rb))
        finally:
            os.chdir(old_cwd)
        f8_after = next(e for e in plan_after_f2_done["chain_stats"] if e["root_ref"] == "F8")
        self.assertTrue(f8_after["is_active_quest"])
        self.assertEqual(f8_after["best_status"], 0)
        self.assertLessEqual(f8_after["rank_key"], f8_before["rank_key"])
        self.assertLessEqual(f8_after["rank_key"][:-1], rank_key_before_done[:-1])
        self.assertEqual([e["root_ref"] for e in plan_after_f2_done["chain_stats"]], ["F4", "F8", "F7"])

        # Also verify local DONE task styling under `--all` and `-F`:
        r_all_local_done = self._run([str(SCRIPT), "--numbered=right", "--all"], cwd=str(child_rb), env=color_env, check=True)
        self.assertTrue(
            any(ln.startswith("\033[2;90m") and "\033[32m✅ DONE\033[0m" in ln and " F1 " in ln for ln in r_all_local_done.stdout.splitlines()),
            msg=r_all_local_done.stdout,
        )
        r_all_hl_local_done = self._run(
            [str(SCRIPT), "--numbered=right", "--all", "F1", "-F"],
            cwd=str(child_rb),
            env=color_env,
            check=True,
        )
        self.assertTrue(
            any("\033[32m✅ DONE\033[0m" in ln and " F1 " in ln for ln in r_all_hl_local_done.stdout.splitlines()),
            msg=r_all_hl_local_done.stdout,
        )

    def test_chain_nested_orchestrators_and_external_path_alias(self):
        ws = self.tmp / "ws_nested"
        home = self.tmp / "home_nested"
        canary = home / "chrome" / "canary"
        meta_orch = ws / "meta_orch"
        todo_flow = ws / "todo_flow"
        child_md = ws / "todo-md"
        child_rb = ws / "run-block"
        for d in (meta_orch, todo_flow, child_md, child_rb, canary):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (todo_flow / ".todo_projects").write_text("todo-md\nrun-block\n", encoding="utf-8")
        (meta_orch / ".todo_projects").write_text("todo_flow\n~/chrome/canary\n", encoding="utf-8")
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("TODO_MD_PROJECTS", "TODO_MD_WORKSPACE", "TODO_MD_CWD")
        }
        env["HOME"] = str(home)
        self._run(
            [str(SCRIPT), "--add", "F", "Canary base", "--next"],
            cwd=str(canary), env=env, check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Leaf consumer", "--next"],
            cwd=str(child_md), env=env, check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Meta wave", "--next", "--depends", "chrome/canary:F1 -> todo-md:F1"],
            cwd=str(meta_orch), env=env, check=True,
        )
        r = self._run([str(SCRIPT)], cwd=str(meta_orch), env=env, check=True)
        flat = self._flat_text(r.stdout)
        self.assertIn("chrome/canary:F1", flat, msg=r.stdout)
        self.assertIn("Canary base", flat, msg=r.stdout)
        self.assertIn("todo-md:F1", flat, msg=r.stdout)
        r_c = self._run(
            [str(SCRIPT), "-p", "chrome/canary", "--show", "F1"],
            cwd=str(meta_orch), env=env, check=True,
        )
        self.assertIn("Canary base", r_c.stdout)
        # Lower-tier todo_flow and standalone child_md never pull in sibling/external chrome/canary
        r_flow = self._run([str(SCRIPT), "--projects"], cwd=str(todo_flow), env=env, check=True)
        self.assertNotIn("canary", r_flow.stdout)
        r_child_err = self._run(
            [str(SCRIPT), "-p", "chrome/canary", "--show", "F1"],
            cwd=str(child_md), env=env,
        )
        self.assertNotEqual(r_child_err.returncode, 0, msg=r_child_err.stdout)
        self.assertIn(".todo_projects", r_child_err.stderr)


if __name__ == "__main__":
    unittest.main()
