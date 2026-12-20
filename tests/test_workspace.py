#!/usr/bin/env python3
"""Workspace project discovery, aliases, selector precedence, and standalone file mode tests."""

import contextlib
import io
import os
import signal
import time
import unittest
from unittest import mock
from tests.helpers import SCRIPT, TodoMdTestCase


class TestWorkspace(TodoMdTestCase):
    def test_workspace_discovery_addressing_and_depends(self):
        ws = self.tmp / "ws"
        ws.mkdir()
        proj_a = ws / "proj_a"
        proj_b = ws / "parent_proj"
        proj_c = ws / "parent_proj" / "sub_proj"
        hidden = ws / ".hidden_proj"
        vendor = ws / "node_modules" / "pkg"
        for d in (proj_a, proj_b, proj_c, hidden, vendor):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)

        # Nested subproject without TODO.md does NOT climb to parent git root
        sub_no_todo = proj_b / "sub_empty"
        sub_no_todo.mkdir()
        self._run(["git", "init"], cwd=str(proj_b), check=True)
        r_sub_chk = self._run([str(SCRIPT), "--check"], cwd=str(sub_no_todo))
        self.assertNotEqual(r_sub_chk.returncode, 0, msg=r_sub_chk.stderr)

        # Add tasks in projects
        self._run([str(SCRIPT), "--add", "Base rule", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Base parent task"], cwd=str(proj_b), check=True)

        # Standalone project without .todo_projects lists only itself (1 project(s))
        # and rejects -p <project> and <project>:<ID>
        r_standalone_projs = self._run([str(SCRIPT), "--projects"], cwd=str(proj_b), check=True)
        self.assertIn("(1 project(s))", r_standalone_projs.stdout)
        self.assertIn("parent_proj", r_standalone_projs.stdout)
        self.assertNotIn("proj_a", r_standalone_projs.stdout)
        self.assertNotIn("sub_proj", r_standalone_projs.stdout)
        for bad_standalone in (
            ["-p", "proj_a", "--list"],
            ["proj_a:F1"],
        ):
            with self.subTest(bad_standalone=bad_standalone):
                r_bad_st = self._run([str(SCRIPT), *bad_standalone], cwd=str(proj_b))
                self.assertNotEqual(r_bad_st.returncode, 0, msg=r_bad_st.stdout)
                self.assertIn(".todo_projects", r_bad_st.stderr)

        # Cross-project dependency in a non-orchestrator repository is rejected and rolled back on add & edit, and caught on check
        r_non_orch_add = self._run(
            [str(SCRIPT), "--add", "Sub feature", "--depends", "proj_a:F1"],
            cwd=str(proj_c),
        )
        self.assertNotEqual(r_non_orch_add.returncode, 0, msg=r_non_orch_add.stderr)
        self.assertEqual(r_non_orch_add.stdout, "")
        self.assertIn("non-orchestrator repository", r_non_orch_add.stderr)
        self.assertIn(".todo_projects", r_non_orch_add.stderr)
        self.assertEqual((proj_c / "TODO.md").read_text(encoding="utf-8"), "")

        self._run([str(SCRIPT), "--add", "Sub feature"], cwd=str(proj_c), check=True)
        clean_proj_c = (proj_c / "TODO.md").read_text(encoding="utf-8")
        r_non_orch_edit = self._run(
            [str(SCRIPT), "--edit", "F1", "--depends", "proj_a:F1"],
            cwd=str(proj_c),
        )
        self.assertNotEqual(r_non_orch_edit.returncode, 0, msg=r_non_orch_edit.stderr)
        self.assertEqual(r_non_orch_edit.stdout, "")
        self.assertIn("non-orchestrator repository", r_non_orch_edit.stderr)
        self.assertEqual((proj_c / "TODO.md").read_text(encoding="utf-8"), clean_proj_c)

        (proj_c / "TODO.md").write_text(
            "### ⚪ [NEW] F1: Sub feature\n\n> - **Depends on:** `proj_a:F1`\n",
            encoding="utf-8",
        )
        r_non_orch_chk = self._run([str(SCRIPT), "--check"], cwd=str(proj_c))
        self.assertNotEqual(r_non_orch_chk.returncode, 0, msg=r_non_orch_chk.stderr)
        self.assertIn("non-orchestrator repository", r_non_orch_chk.stderr)

        # Clear cross-project dep on non-orchestrator proj_c -> check passes;
        # then configure .todo_projects.local on proj_c (and .todo_projects on ws) to allow cross-project dependencies
        self._run([str(SCRIPT), "--edit", "F1", "--depends", ""], cwd=str(proj_c), check=True)
        self._run([str(SCRIPT), "--check"], cwd=str(proj_c), check=True)
        (proj_c / ".todo_projects.local").write_text(
            "../proj_a\n..\n.\n",
            encoding="utf-8",
        )
        (ws / ".todo_projects").write_text(
            "proj_a\nparent_proj\nparent_proj/sub_proj\n",
            encoding="utf-8",
        )

        # Missing dependency fails validation immediately on edit in orchestrator
        r_bad_dep = self._run(
            [str(SCRIPT), "--edit", "F1", "--depends", "proj_a:F1,F99"],
            cwd=str(proj_c),
        )
        self.assertNotEqual(r_bad_dep.returncode, 0, msg=r_bad_dep.stderr)
        self.assertIn("missing task 'F99'", r_bad_dep.stderr)

        # Edit F1 in orchestrator proj_c to depend only on proj_a:F1 (cross-project)
        self._run(
            [str(SCRIPT), "--edit", "parent_proj/sub_proj:F1", "--depends", "proj_a:F1"],
            cwd=str(ws),
            check=True,
        )
        self._run([str(SCRIPT), "--check"], cwd=str(proj_c), check=True)

        # Show surfaces blocked dependency status while proj_a:F1 is NEW or REVIEW, then ready only after proj_a:F1 is archived as DONE
        r_show_blocked = self._run([str(SCRIPT), "parent_proj/sub_proj:F1"], cwd=str(ws), check=True)
        self.assertIn("Dependencies (blocked): proj_a:F1", r_show_blocked.stdout)
        r_first_done = self._run([str(SCRIPT), "--done", "proj_a:F1", "-m", "done"], cwd=str(ws), check=True)
        self.assertNotIn("Unblocked:", r_first_done.stdout)
        r_show_review = self._run([str(SCRIPT), "parent_proj/sub_proj:F1"], cwd=str(ws), check=True)
        self.assertIn("Dependencies (blocked): proj_a:F1 🔎 [REVIEW]", r_show_review.stdout)
        r_second_done = self._run([str(SCRIPT), "--done", "proj_a:F1"], cwd=str(ws), check=True)
        self.assertIn("Unblocked: parent_proj/sub_proj:F1", r_second_done.stdout)
        r_show_ready = self._run([str(SCRIPT), "parent_proj/sub_proj:F1"], cwd=str(ws), check=True)
        self.assertIn("Dependencies (ready): proj_a:F1 ✅ [DONE]", r_show_ready.stdout)

        # Configured .todo_projects listing includes only configured projects and skips unconfigured .hidden_proj and node_modules
        r_projs = self._run([str(SCRIPT), "--projects"], cwd=str(ws), env={**os.environ, "COLUMNS": "240"}, check=True)
        self.assertIn("(3 project(s))", r_projs.stdout)
        self.assertIn("proj_a", r_projs.stdout)
        self.assertIn(str(proj_a.resolve()), r_projs.stdout)
        self.assertIn("parent_proj", r_projs.stdout)
        self.assertIn("parent_proj/sub_proj", r_projs.stdout)
        self.assertIn(str(proj_c.resolve()), r_projs.stdout)
        self.assertNotIn(".hidden_proj", r_projs.stdout)
        self.assertNotIn("node_modules", r_projs.stdout)

        # Multi-project overview, list, and check run automatically when .todo_projects is configured
        r_ws_flag = self._run([str(SCRIPT), "--overview"], cwd=str(proj_c), check=True)
        self.assertIn("sub_proj:F1", r_ws_flag.stdout)
        r_ws_auto = self._run([str(SCRIPT), "--overview"], cwd=str(ws), check=True)
        self.assertIn("## parent_proj/sub_proj", r_ws_auto.stdout)

        # Multi-project list and check
        r_ws_list = self._run([str(SCRIPT), "--list"], cwd=str(proj_c), check=True)
        self.assertIn("sub_proj:F1", r_ws_list.stdout)
        self._run([str(SCRIPT), "--check"], cwd=str(proj_c), check=True)

    def test_alias_path_mapping_in_todo_projects_and_local_and_scoped_projects_view(self):
        ws = (self.tmp / "ws_alias_map").resolve()
        ext_root = (self.tmp / "ext_checkouts").resolve()
        orch = ws / "todo-flow"
        local_checkout = ws / "todo_cli_checkout"
        sibling_unlisted = ws / "unlisted_sibling"
        ext_checkout = ext_root / "rb-custom-dir"
        for d in (orch, local_checkout, sibling_unlisted, ext_checkout):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        # Map canonical project IDs to local relative directory and external path
        (orch / ".todo_projects").write_text(
            "# Canonical alias mappings\ntodo-md=../todo_cli_checkout\n",
            encoding="utf-8",
        )
        (orch / ".todo_projects.local").write_text(
            f"run-block={ext_checkout}\n",
            encoding="utf-8",
        )

        # Add tasks via canonical aliases (-p <alias>, add <alias>, and show/edit <alias>:<ID>)
        self._run(
            [str(SCRIPT), "--add", "todo-md", "F", "Task in aliased local checkout", "--next"],
            cwd=str(orch),
            check=True,
        )
        self._run(
            [str(SCRIPT), "-p", "run-block", "--add", "B", "Bug in aliased external checkout", "--next"],
            cwd=str(orch),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Unlisted sibling task", "--next"],
            cwd=str(sibling_unlisted),
            check=True,
        )

        # Orchestrator depends on canonical aliases todo-md:F1 -> run-block:B1
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Orchestrator milestone via canonical aliases",
                "--next",
                "--depends",
                "todo-md:F1 -> run-block:B1",
            ],
            cwd=str(orch),
            check=True,
        )
        self._run([str(SCRIPT), "--check"], cwd=str(orch), check=True)

        # `todo projects` inside orchestrator lists only managed projects + orchestrator with resolved paths
        r_projs = self._run([str(SCRIPT), "--projects"], cwd=str(orch), env={**os.environ, "COLUMNS": "240"}, check=True)
        self.assertIn("(3 project(s))", r_projs.stdout)
        self.assertIn("todo-flow", r_projs.stdout)
        self.assertIn(str(orch.resolve()), r_projs.stdout)
        self.assertIn("todo-md", r_projs.stdout)
        self.assertIn(str(local_checkout.resolve()), r_projs.stdout)
        self.assertIn("run-block", r_projs.stdout)
        self.assertIn(str(ext_checkout.resolve()), r_projs.stdout)
        self.assertNotIn("unlisted_sibling", r_projs.stdout)

        # Quest-Log and dependency resolution use canonical alias labels and resolve across checkouts
        r_chain = self._run([str(SCRIPT)], cwd=str(orch), check=True)
        self.assertIn("todo-md:F1", r_chain.stdout)
        self.assertIn("run-block:B1", r_chain.stdout)
        self.assertNotIn("unlisted_sibling", r_chain.stdout)

        r_next = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True)
        self.assertEqual(r_next.stdout.strip(), "todo-md:F1")

        # Child checkouts remain self-contained and never scan parent directories for orchestrator
        r_child_next = self._run(
            [str(SCRIPT), "--next-id", "B1"],
            cwd=str(ext_checkout),
            env={**os.environ, "TODO_MD_WORKSPACE": str(ws)},
            check=True,
        )
        self.assertEqual(r_child_next.stdout.strip(), "B1")
        r_child_projs = self._run([str(SCRIPT), "--projects"], cwd=str(ext_checkout), check=True)
        self.assertIn("(1 project(s))", r_child_projs.stdout)
        self.assertIn("rb-custom-dir", r_child_projs.stdout)
        self.assertNotIn("todo-flow", r_child_projs.stdout)

        # Rename in aliased child does not mutate external orchestrator TODO.md; orchestrator updates its own dep
        self._run([str(SCRIPT), "--rename", "todo-md:F1", "F9"], cwd=str(orch), check=True)
        self.assertIn("> - **Depends on:** `todo-md:F1 -> run-block:B1`", (orch / "TODO.md").read_text(encoding="utf-8"))
        self._run(
            [str(SCRIPT), "--edit", "F1", "--depends", "todo-md:F9 -> run-block:B1"],
            cwd=str(orch),
            check=True,
        )
        r_show_orch = self._run([str(SCRIPT), "--show", "F1"], cwd=str(orch), check=True)
        self.assertIn("> - **Depends on:** `todo-md:F9 -> run-block:B1`", r_show_orch.stdout)
        self.assertNotIn("IDs in use:", r_show_orch.stdout)

        # Completing all stages to DONE (two-step REVIEW -> DONE) unblocks the orchestrator task
        r_rev_1 = self._run([str(SCRIPT), "--done", "todo-md:F9"], cwd=str(orch), check=True)
        self.assertNotIn("todo-flow:F1", r_rev_1.stdout)
        r_done_1 = self._run([str(SCRIPT), "--done", "todo-md:F9"], cwd=str(orch), check=True)
        self.assertNotIn("todo-flow:F1", r_done_1.stdout)
        r_rev_2 = self._run([str(SCRIPT), "--done", "run-block:B1"], cwd=str(orch), check=True)
        self.assertNotIn("todo-flow:F1", r_rev_2.stdout)
        r_done_2 = self._run([str(SCRIPT), "--done", "run-block:B1"], cwd=str(orch), check=True)
        self.assertIn("Unblocked: todo-flow:F1", r_done_2.stdout)

    def test_discovery_and_alias_caching_scan_budgets_and_hard_timeouts(self):
        mod = self.todo_md_mod
        ws = (self.tmp / "ws_perf_budget").resolve()
        ext_root = (self.tmp / "ext_perf_budget").resolve()
        orch = ws / "todo-flow"
        proj_a = ws / "proj_a_checkout"
        proj_b = ws / "proj_b_checkout"
        proj_c = ext_root / "proj_c_external"
        for d in (orch, proj_a, proj_b, proj_c):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        (orch / ".todo_projects").write_text(
            "proj-a=../proj_a_checkout\nproj-b=../proj_b_checkout\n",
            encoding="utf-8",
        )
        (orch / ".todo_projects.local").write_text(
            f"proj-c={proj_c}\n",
            encoding="utf-8",
        )

        def _populate_tasks(p_dir, count: int) -> None:
            blocks = []
            for idx in range(1, count + 1):
                dep_line = f"\n- Depends on: F{idx - 1}" if idx > 1 else ""
                blocks.append(f"# 🎯 [NEXT] F{idx}: Task {idx} in {p_dir.name}{dep_line}\n\n- Detail {idx}.")
            (p_dir / "TODO.md").write_text("\n\n".join(blocks) + "\n", encoding="utf-8")

        _populate_tasks(proj_a, 12)
        _populate_tasks(proj_b, 12)
        _populate_tasks(proj_c, 12)

        orch_blocks = []
        for idx in range(1, 13):
            prev_chain = f"F{idx - 1}, " if idx > 1 else ""
            dep_spec = f"{prev_chain}proj-a:F{idx} -> proj-b:F{idx} -> proj-c:F{idx}"
            orch_blocks.append(
                f"# 🎯 [NEXT] F{idx}: Orchestrator wave {idx}\n- Depends on: {dep_spec}\n\n- Wave {idx}."
            )
        (orch / "TODO.md").write_text("\n\n".join(orch_blocks) + "\n", encoding="utf-8")

        @contextlib.contextmanager
        def _hard_timeout(seconds: float, label: str):
            has_itimer = hasattr(signal, "setitimer") and hasattr(signal, "ITIMER_REAL")
            old_handler = None
            if has_itimer:
                def _on_alarm(signum, frame):
                    raise TimeoutError(f"{label} exceeded hard timeout of {seconds:.1f}s")
                old_handler = signal.signal(signal.SIGALRM, _on_alarm)
                signal.setitimer(signal.ITIMER_REAL, seconds)
            t0 = time.monotonic()
            try:
                yield
            finally:
                elapsed = time.monotonic() - t0
                if has_itimer:
                    signal.setitimer(signal.ITIMER_REAL, 0.0)
                    signal.signal(signal.SIGALRM, old_handler)
                self.assertLess(
                    elapsed,
                    seconds,
                    msg=f"{label} took {elapsed:.3f}s (limit {seconds:.1f}s)",
                )

        with mock.patch.dict(
            os.environ,
            {"TODO_MD_WORKSPACE": str(ws), "TODO_MD_CWD": str(orch)},
            clear=False,
        ):
            # 1. Verify alias_maps caching and O(1) alias/display lookups
            with (
                mock.patch.object(
                    mod,
                    "read_configured_todo_project_entries",
                    wraps=mod.read_configured_todo_project_entries,
                ) as m_read_cfg,
                mock.patch.object(mod, "collect_all_tasks", wraps=mod.collect_all_tasks) as m_collect,
            ):
                with mod.discovery_session() as cache:
                    alias_map = mod.configured_project_alias_map(orch, ws)
                    self.assertIn((orch.resolve(), ws.resolve()), cache.alias_maps)
                    self.assertEqual(alias_map["proj-a"], proj_a.resolve())
                    self.assertEqual(alias_map["proj-c"], proj_c.resolve())

                    # Prime lookup_external_alias and project_display_name once
                    self.assertEqual(mod.lookup_external_alias(orch, ws, "proj-a"), proj_a.resolve())
                    self.assertEqual(mod.lookup_external_alias(orch, ws, "proj-c"), proj_c.resolve())
                    self.assertEqual(mod.project_display_name(proj_a, ws, orch), "proj-a")
                    self.assertEqual(mod.project_display_name(proj_c, ws, orch), "proj-c")

                    cfg_calls_after_prime = m_read_cfg.call_count

                    for _ in range(50):
                        self.assertEqual(
                            mod.configured_project_alias_map(orch, ws)["proj-b"],
                            proj_b.resolve(),
                        )
                        self.assertEqual(mod.lookup_external_alias(orch, ws, "proj-a"), proj_a.resolve())
                        self.assertEqual(mod.lookup_external_alias(orch, ws, "proj-b"), proj_b.resolve())
                        self.assertEqual(mod.lookup_external_alias(orch, ws, "proj-c"), proj_c.resolve())
                        self.assertIsNone(mod.lookup_external_alias(orch, ws, "nonexistent-proj"))
                        self.assertEqual(mod.project_display_name(proj_a, ws, orch), "proj-a")
                        self.assertEqual(mod.project_display_name(proj_b, ws, orch), "proj-b")
                        self.assertEqual(mod.project_display_name(proj_c, ws, orch), "proj-c")

                    self.assertEqual(m_read_cfg.call_count, cfg_calls_after_prime)

                    # Verify build_execution_chain_dag shares cache.task_maps
                    mod.build_execution_chain_dag(orch)
                    self.assertGreaterEqual(len(cache.task_maps), 4)
                    collect_after_first_dag = m_collect.call_count
                    mod.build_execution_chain_dag(orch)
                    self.assertEqual(m_collect.call_count, collect_after_first_dag)

            # 2. Verify hard timeouts and zero parent/child task leaks across commands
            cases = [
                ("cmd_check(orch)", lambda: mod.cmd_check(orch), 4),
                ("cmd_check(proj_a)", lambda: mod.cmd_check(proj_a), 1),
                ("cmd_workspace_check(orch)", lambda: mod.cmd_workspace_check(orch), 4),
                ("cmd_chain(orch)", lambda: mod.cmd_chain(orch), 4),
                ("cmd_chain(proj_a)", lambda: mod.cmd_chain(proj_a), 1),
                ("cmd_list(orch)", lambda: mod.cmd_list(orch), 4),
                ("cmd_list(proj_a)", lambda: mod.cmd_list(proj_a), 1),
                ("cmd_projects(orch)", lambda: mod.cmd_projects(orch), 0),
                ("cmd_projects(proj_a)", lambda: mod.cmd_projects(proj_a), 0),
                (
                    "find_newly_unblocked_tasks(proj_a, F1)",
                    lambda: mod.find_newly_unblocked_tasks(proj_a, "F1"),
                    4,
                ),
            ]
            for label, fn, max_collects in cases:
                with self.subTest(case=label):
                    with mock.patch.object(mod, "collect_all_tasks", wraps=mod.collect_all_tasks) as m_col:
                        out_buf = io.StringIO()
                        err_buf = io.StringIO()
                        with (
                            contextlib.redirect_stdout(out_buf),
                            contextlib.redirect_stderr(err_buf),
                            _hard_timeout(2.0, label),
                        ):
                            res = fn()
                        if isinstance(res, int):
                            self.assertEqual(res, 0, msg=err_buf.getvalue())
                        self.assertLessEqual(
                            m_col.call_count,
                            max_collects,
                            msg=f"{label}: collect_all_tasks called {m_col.call_count} times",
                        )

    def test_global_project_selector_and_precedence(self):
        ws = self.tmp / "ws"
        proj_a = ws / "proj_a"
        proj_b = ws / "parent_proj" / "sub_proj"
        proj_c = ws / "proj_c"
        dup_1 = ws / "g1" / "shared"
        dup_2 = ws / "g2" / "shared"
        outside = self.tmp / "outside"
        for d in (proj_a, proj_b, proj_c, dup_1, dup_2, outside):
            d.mkdir(parents=True)
        for d in (proj_a, proj_b, proj_c, dup_1, dup_2):
            self._run([str(SCRIPT), "-C", str(d), "--init"], cwd=str(outside), check=True)

        (proj_a / "mod.py").write_text("x = 1\n", encoding="utf-8")
        env_ws = {**os.environ, "TODO_MD_WORKSPACE": str(ws)}

        # Without .todo_projects, -p <project> and <project>:<ID> fail explicitly requiring .todo_projects
        for standalone_cmd in (
            ["-p", "proj_c", "--ids"],
            ["--show", "proj_a:B1"],
        ):
            with self.subTest(standalone_cmd=standalone_cmd):
                r_no_cfg = self._run([str(SCRIPT), *standalone_cmd], cwd=str(proj_c))
                self.assertNotEqual(r_no_cfg.returncode, 0, msg=r_no_cfg.stdout)
                self.assertIn(".todo_projects", r_no_cfg.stderr)

        (outside / ".todo_projects").write_text(
            "proj_a\nparent_proj/sub_proj\nproj_c\ng1/shared\ng2/shared\n",
            encoding="utf-8",
        )

        # -C <dir> (relative to PWD like git -C) and -p/--project <name> across mutating and read-only subcommands
        self._run(
            [str(SCRIPT), "-C", str(proj_a), "--add", "-p", "B", "Bug from -C", "-b", "Body for B1."],
            cwd=str(outside),
            check=True,
        )
        # Relative -C <dir> from ws directory and global -p <project> combined with --add -p <P>
        self._run(
            [str(SCRIPT), "-p", "proj_c", "--add", "-p", "D", "Design via -p proj_c"],
            cwd=str(outside),
            env=env_ws,
            check=True,
        )
        r_rel_c = self._run([str(SCRIPT), "-C", "proj_c", "--ids"], cwd=str(ws), check=True)
        self.assertIn("D:1", r_rel_c.stdout)
        (proj_b / ".todo_projects").write_text("proj_a\nparent_proj/sub_proj\n", encoding="utf-8")
        self._run(
            [str(SCRIPT), "--project", "parent_proj/sub_proj", "--add", "Sub task", "--depends", "proj_a:B1"],
            cwd=str(outside),
            env=env_ws,
            check=True,
        )
        # Unique leaf project name resolves across workspace with -p / --project
        self._run(
            [str(SCRIPT), "--project=sub_proj", "--edit", "F1", "-t", "Sub task updated"],
            cwd=str(outside),
            env=env_ws,
            check=True,
        )
        self._run([str(SCRIPT), "-p", "sub_proj", "--append", "F1", "-b", "More notes."], cwd=str(outside), env=env_ws, check=True)
        self._run([str(SCRIPT), "-p", "sub_proj", "--status", "F1", "HOLD"], cwd=str(outside), env=env_ws, check=True)
        self._run([str(SCRIPT), "-p", "sub_proj", "--promote", "F1"], cwd=str(outside), env=env_ws, check=True)

        # Read-only commands with -p / --project from outside and -C <dir> relative to cwd
        r_ids = self._run([str(SCRIPT), "-p", "proj_a", "--ids"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("B:1", r_ids.stdout)
        r_list = self._run([str(SCRIPT), "-p", "proj_a", "--list"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("B1", r_list.stdout)
        r_show = self._run([str(SCRIPT), "-p", "proj_a", "--show", "B1"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("Bug from -C", r_show.stdout)
        r_last_id = self._run([str(SCRIPT), "-p", "proj_a", "--last-id", "NEW"], cwd=str(outside), env=env_ws, check=True)
        self.assertEqual(r_last_id.stdout.strip(), "B1")
        r_last = self._run([str(SCRIPT), "-p", "proj_a", "--last", "NEW"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("Bug from -C", r_last.stdout)
        self._run([str(SCRIPT), "-p", "proj_a", "--check"], cwd=str(outside), env=env_ws, check=True)
        r_nid_sub = self._run([str(SCRIPT), "-p", "sub_proj", "--next-id", "F1"], cwd=str(outside), env=env_ws, check=True)
        self.assertEqual(r_nid_sub.stdout.strip(), "proj_a:B1")
        r_nid_blocked = self._run([str(SCRIPT), "-p", "sub_proj", "--next-id"], cwd=str(outside), env=env_ws)
        self.assertEqual(r_nid_blocked.returncode, 1, msg=r_nid_blocked.stderr)

        # First --done transitions B1 to REVIEW (keeping sub_proj:F1 blocked while selecting proj_a:B1 via --next-id); second --done archives to DONE and unblocks sub_proj:F1
        self._run([str(SCRIPT), "-p", "proj_a", "--done", "B1", "-m", "fixed"], cwd=str(outside), env=env_ws, check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "-p", "proj_a", "--next-id"], cwd=str(outside), env=env_ws, check=True).stdout.strip(),
            "B1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "-p", "proj_a", "REVIEW", "--next-id"], cwd=str(outside), env=env_ws, check=True).stdout.strip(),
            "B1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "-p", "sub_proj", "--next-id"], cwd=str(outside), env=env_ws, check=True).stdout.strip(),
            "proj_a:B1",
        )
        r_nid_still_blocked = self._run([str(SCRIPT), "-p", "sub_proj", "NEXT", "--next-id"], cwd=str(outside), env=env_ws)
        self.assertEqual(r_nid_still_blocked.returncode, 1, msg=r_nid_still_blocked.stderr)
        self._run([str(SCRIPT), "-p", "proj_a", "--done", "B1"], cwd=str(outside), env=env_ws, check=True)
        r_nid_top = self._run([str(SCRIPT), "-p", "sub_proj", "--next-id"], cwd=str(outside), env=env_ws, check=True)
        self.assertEqual(r_nid_top.stdout.strip(), "F1")
        r_arch = self._run([str(SCRIPT), "-p", "proj_a", "--archive"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("B1", r_arch.stdout)
        self.assertIn("Bug from -C", r_arch.stdout)
        self._run([str(SCRIPT), "-p", "sub_proj", "--cancel", "F1", "-m", "dropped"], cwd=str(outside), env=env_ws, check=True)
        r_sub_arch = self._run([str(SCRIPT), "-p", "sub_proj", "--archive"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("F1", r_sub_arch.stdout)
        self.assertIn("Sub task updated", r_sub_arch.stdout)

        # Overview, focused view, and reopen with -p from outside
        r_sum = self._run([str(SCRIPT), "-p", "proj_a", "--overview"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("Archived in TODO_ARCHIVE.md: 1 task(s)", r_sum.stdout)
        self._run([str(SCRIPT), "-p", "proj_a", "--reopen", "B1"], cwd=str(outside), env=env_ws, check=True)
        self._run([str(SCRIPT), "-p", "sub_proj", "--reopen", "F1"], cwd=str(outside), env=env_ws, check=True)
        r_q = self._run([str(SCRIPT), "-p", "sub_proj", "F1", "-F", "--all"], cwd=str(outside), env=env_ws, check=True)
        self.assertIn("proj_a:B1", r_q.stdout)

        # Configured .todo_projects discovery without TODO_MD_WORKSPACE env var (-p project and -C ../proj_a)
        (proj_c / ".todo_projects").write_text("proj_a\nproj_c\n", encoding="utf-8")
        r_sib = self._run([str(SCRIPT), "-p", "proj_a", "--ids"], cwd=str(proj_c), check=True)
        self.assertIn("B:1", r_sib.stdout)
        r_sib_c = self._run([str(SCRIPT), "-C", "../proj_a", "--ids"], cwd=str(proj_c), check=True)
        self.assertIn("B:1", r_sib_c.stdout)

        # Precedence: -C/-p/--project > TODO_MD_CWD > <project>:<ID> > cwd
        env_cwd_b = {**os.environ, "TODO_MD_WORKSPACE": str(ws), "TODO_MD_CWD": str(proj_b)}
        r_prec_env = self._run([str(SCRIPT), "--ids"], cwd=str(proj_a), env=env_cwd_b, check=True)
        self.assertIn("F:1", r_prec_env.stdout)
        self.assertNotIn("B:1", r_prec_env.stdout)

        r_prec_cli = self._run([str(SCRIPT), "-p", "proj_a", "--ids"], cwd=str(outside), env=env_cwd_b, check=True)
        self.assertIn("B:1", r_prec_cli.stdout)
        self.assertNotIn("F:1", r_prec_cli.stdout)

        r_prec_c = self._run([str(SCRIPT), "-C", str(proj_a), "--ids"], cwd=str(outside), env=env_cwd_b, check=True)
        self.assertIn("B:1", r_prec_c.stdout)
        self.assertNotIn("F:1", r_prec_c.stdout)

        r_prec_ref = self._run([str(SCRIPT), "--show", "proj_a:B1"], cwd=str(proj_c), check=True)
        self.assertIn("Bug from -C", r_prec_ref.stdout)

        # Explicit error on missing/empty/ambiguous targets and non-directory -C argument
        for bad_args in (
            ["-C"],
            ["-p"],
            ["--project"],
            ["--project="],
            ["-C", ""],
            ["-p", ""],
            ["-C", "/nonexistent_todo_dir"],
            ["-C", "sub_proj", "--list"],
            ["-C", "does_not_exist", "--list"],
            ["-p", "does_not_exist", "--list"],
            ["-p", str(proj_a), "--list"],
            ["--project", "shared", "--list"],
            ["-p", "shared", "--list"],
            ["--list", "proj_a:"],
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(outside), env=env_ws)
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)

    def test_standalone_file_mode_resolution_views_cross_project_deps_and_errors(self):
        mod = self.todo_md_mod
        base = self.tmp / "file_pair_base"
        base.mkdir()
        existing_dir = base / "dir_target"
        existing_dir.mkdir()

        # 1. Canonical file-pair resolution rules
        self.assertEqual(
            mod.resolve_task_file_pair(base, None),
            (base.resolve() / "TODO.md", base.resolve() / "TODO_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, str(existing_dir)),
            (existing_dir.resolve() / "TODO.md", existing_dir.resolve() / "TODO_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, f"{base / 'new_trailing'}/"),
            ((base / "new_trailing").resolve() / "TODO.md", (base / "new_trailing").resolve() / "TODO_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, str(base / "TODO.md")),
            (base.resolve() / "TODO.md", base.resolve() / "TODO_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, str(base / "todo.md")),
            (base.resolve() / "todo.md", base.resolve() / "TODO_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, str(base / "shortlist.md")),
            (base.resolve() / "shortlist.md", base.resolve() / "shortlist_ARCHIVE.md"),
        )
        self.assertEqual(
            mod.resolve_task_file_pair(base, str(base / "backlog")),
            (base.resolve() / "backlog", base.resolve() / "backlog_ARCHIVE.md"),
        )

        # 2. Positional .md arguments are rejected and missing -f/--file value fails explicitly
        for bad_args in (
            ["shortlist.md"],
            ["TODO.md"],
            ["-f"],
            ["--file"],
            ["-f", ""],
            ["--file="],
            ["-F"],
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(base))
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)

        # 3. Standalone file mode combined with -C <dir> and TODO_MD_PROJECTS for cross-project <project>:<ID>
        ws = self.tmp / "ws_file_mode"
        orch = ws / "orch"
        proj_a = ws / "proj_a"
        for d in (orch, proj_a):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)
        (orch / ".todo_projects").write_text("orch\nproj_a\n", encoding="utf-8")
        self._run([str(SCRIPT), "-C", str(proj_a), "--add", "B", "Prerequisite in proj_a", "--next"], check=True)

        shortlist = self.tmp / "nested_shortlists" / "sprint.md"
        shortlist_arch = self.tmp / "nested_shortlists" / "sprint_ARCHIVE.md"
        self._run(
            [str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--add", "F", "Shortlist wave", "--next", "--depends", "proj_a:B1"],
            check=True,
        )
        self.assertTrue(shortlist.is_file())
        self.assertTrue(shortlist_arch.is_file())

        # Check, Quest-Log, -F focused view, --list, --overview, --next-id, --last-id, --show, and -B bundle on -f shortlist
        self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--check"], check=True)
        r_ql = self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist)], check=True)
        self.assertIn("Chain 1 -> F1: Shortlist wave", r_ql.stdout)
        self.assertIn("proj_a:B1", r_ql.stdout)
        self.assertIn("🔒 blocked by: proj_a:B1", r_ql.stdout)

        r_focus = self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "F1", "-F"], check=True)
        self.assertIn("Next actionable: proj_a:B1", r_focus.stdout)

        r_nid = self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--next-id"], check=True)
        self.assertEqual(r_nid.stdout.strip(), "proj_a:B1")

        # Also works via TODO_MD_PROJECTS without -C
        env_projs = {**os.environ, "TODO_MD_PROJECTS": str(orch / ".todo_projects")}
        self._run([str(SCRIPT), "--file", str(shortlist), "--check"], env=env_projs, check=True)
        r_b = self._run([str(SCRIPT), f"--file={shortlist}", "F1", "-B"], env=env_projs, check=True)
        self.assertIn("Bundle-Protocol: 1", r_b.stdout)
        self.assertIn("# sprint.md:1", r_b.stdout)
        self.assertIn('"name": "sprint.md:F1"', r_b.stdout)

        # 4. Same-directory standalone -f <stem>.md placed inside a configured .todo_projects project directory
        # resolves explicit <project>:<ID> references against the project's canonical (TODO.md, TODO_ARCHIVE.md)
        self._run([str(SCRIPT), "-C", str(orch), "--add", "F", "Canonical orch task 1", "--next"], check=True)
        self._run(
            [str(SCRIPT), "-C", str(orch), "--add", "F", "Canonical orch task 2", "--next", "--depends", "F1"],
            check=True,
        )
        same_dir_shortlist = orch / "shortlist.md"
        self._run(
            [
                str(SCRIPT),
                "-C",
                str(orch),
                "-f",
                "shortlist.md",
                "--add",
                "F",
                "Same-dir shortlist wave",
                "--next",
                "--depends",
                "orch:F1 -> orch:F2",
            ],
            check=True,
        )
        self.assertTrue(same_dir_shortlist.is_file())
        self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--check"], check=True)

        r_same_ql = self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md"], check=True)
        self.assertIn("Chain 1 -> F1: Same-dir shortlist wave", r_same_ql.stdout)
        self.assertIn("🔒 blocked by: orch:F1, orch:F2", self._flat_text(r_same_ql.stdout))

        r_same_focus = self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "F1", "-F"], check=True)
        self.assertIn("orch:F1", r_same_focus.stdout)
        self.assertIn("orch:F2", r_same_focus.stdout)
        self.assertIn("Next actionable: orch:F1", r_same_focus.stdout)

        self.assertEqual(
            self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--next-id"], check=True).stdout.strip(),
            "orch:F1",
        )
        r_show_local = self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "F1"], check=True)
        self.assertIn("Title: Same-dir shortlist wave", r_show_local.stdout)
        r_show_proj = self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "orch:F1"], check=True)
        self.assertIn("Title: Canonical orch task 1", r_show_proj.stdout)

        # Multi-task bundle headers use directory Dir (not .../orch/TODO.md) and distinguish local F1 from orch:F1
        r_bundle_proj = self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "orch:F1", "orch:F2", "-B"],
            check=True,
        )
        self.assertIn("Task: F1,F2", r_bundle_proj.stdout)
        self.assertIn(f"Bundle-Workdir: {orch.resolve()}", r_bundle_proj.stdout)
        self.assertIn(f"Dir: {orch.resolve()}", r_bundle_proj.stdout)
        self.assertNotIn(f"Dir: {orch.resolve() / 'TODO.md'}", r_bundle_proj.stdout)
        self.assertNotIn("\nWorkdir:", r_bundle_proj.stdout)

        r_bundle_mixed = self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "F1", "orch:F1", "-B"],
            check=True,
        )
        self.assertIn("Task: F1,orch:F1", r_bundle_mixed.stdout)
        self.assertIn(f"Bundle-Workdir: {orch.resolve()}", r_bundle_mixed.stdout)
        self.assertIn(f"Dir: {orch.resolve()}", r_bundle_mixed.stdout)
        self.assertNotIn("\nWorkdir:", r_bundle_mixed.stdout)

        # Positional project on --add from -f shortlist.md adds to canonical orch/TODO.md, and in-place --status update works
        self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--add", "orch", "F", "Canonical orch task 3"],
            check=True,
        )
        self.assertIn("Canonical orch task 3", (orch / "TODO.md").read_text(encoding="utf-8"))
        self.assertNotIn("Canonical orch task 3", same_dir_shortlist.read_text(encoding="utf-8"))
        self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--status", "orch:F3", "NEW", "-m", "in-place note"],
            check=True,
        )
        self.assertIn("in-place note", (orch / "TODO.md").read_text(encoding="utf-8"))

        # Completing orch:F1 from -f shortlist.md reports Unblocked: orch:F2, and completing orch:F2 reports Unblocked: F1
        r_done_o1 = self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--done", "--archive", "orch:F1"],
            check=True,
        )
        self.assertIn("Unblocked: orch:F2", r_done_o1.stdout)
        r_done_o2 = self._run(
            [str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--done", "--archive", "orch:F2"],
            check=True,
        )
        self.assertIn("Unblocked: F1", r_done_o2.stdout)
        self.assertNotIn("Unblocked: orch:F1", r_done_o2.stdout)
        self.assertEqual(
            self._run([str(SCRIPT), "-C", str(orch), "-f", "shortlist.md", "--next-id"], check=True).stdout.strip(),
            "F1",
        )

        # First --done transitions proj_a:B1 to REVIEW (keeping sprint.md F1 blocked and selecting proj_a:B1); second --done archives to DONE and unblocks F1
        self._run([str(SCRIPT), "-C", str(proj_a), "--done", "B1"], check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--next-id"], check=True).stdout.strip(),
            "proj_a:B1",
        )
        self._run([str(SCRIPT), "-C", str(proj_a), "--done", "B1"], check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--next-id"], check=True).stdout.strip(),
            "F1",
        )


if __name__ == "__main__":
    unittest.main()
