#!/usr/bin/env python3
"""Quest-Log chain and milestone tree rendering tests."""

import os
import re
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestRenderChain(TodoMdTestCase):
    def test_chain_command_local_workspace_hold_and_diagnostics(self):
        ws = self.tmp / "ws"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        for d in (proj_a, proj_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        # Local chain with parallel stage + sequential stage + DONE prerequisite + HOLD branch
        self._run([str(SCRIPT), "--add", "Completed base"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Step A", "--next", "--depends", "F1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Step B", "--depends", "F2"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Step C", "--depends", "F3"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Paused root", "--status", "HOLD"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Blocked by hold", "--depends", "F5"], cwd=str(proj_a), check=True)

        r_local = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj_a), check=True)
        self.assertIn("25% · 1/4 · Chain 1 -> F4: Step C:", r_local.stdout)
        self.assertNotIn("F1", r_local.stdout)
        self.assertIn("Held branches:", r_local.stdout)
        self.assertIn("F5 (HOLD) -> F6 (NEW)", r_local.stdout)
        self.assertLess(r_local.stdout.index("1 F2"), r_local.stdout.index("2 F3"))
        self.assertLess(r_local.stdout.index("2 F3"), r_local.stdout.index("3 F4"))

        # --limit N truncates displayed chain rows while preserving RPG progress header
        r_lim = self._run([str(SCRIPT), "--numbered=right", "--limit", "2"], cwd=str(proj_a), check=True)
        self.assertIn("25% · 1/4 · Chain 1 -> F4: Step C:", r_lim.stdout)
        self.assertIn("1 F2", r_lim.stdout)
        self.assertIn("2 F3", r_lim.stdout)
        self.assertNotIn("1 F4", r_lim.stdout)
        self.assertNotIn("3 F4", r_lim.stdout)
        self.assertIn("Held branches:", r_lim.stdout)

        # --include-hold brings HOLD tasks and their dependents into the main chain view
        r_inc = self._run([str(SCRIPT), "--numbered=right", "--include-hold"], cwd=str(proj_a), check=True)
        self.assertIn("25% · 1/4 · Chain 1 -> F4: Step C:", r_inc.stdout)
        self.assertIn("0% · 0/2 · Chain 2 -> F6: Blocked by hold:", r_inc.stdout)
        self.assertIn("F5", r_inc.stdout)
        self.assertIn("F6", r_inc.stdout)
        self.assertNotIn("Held branches:", r_inc.stdout)

        # Cross-project dependency in orchestrator proj_b resolved locally and from workspace root
        (proj_b / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        (ws / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        (proj_b / "TODO.md").write_text(
            "# ⚪ [NEW] F1: Cross child\n\n- Depends on: proj_a:F3\n\n"
            "# ⚪ [NEW] F2: Cross leaf\n\n- Depends on: F1\n",
            encoding="utf-8",
        )
        r_b_local = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj_b), check=True)
        self.assertIn("25% · 1/4 · Chain 1 -> proj_a:F4: Step C:", r_b_local.stdout)
        self.assertIn("20% · 1/5 · Chain 2 -> F2: Cross leaf:", r_b_local.stdout)
        self.assertIn("proj_a:F2", r_b_local.stdout)
        self.assertIn("proj_a:F3", r_b_local.stdout)

        # Auto-workspace from workspace root and -C selector
        r_ws_root = self._run([str(SCRIPT), "--numbered=right"], cwd=str(ws), check=True)
        self.assertIn("25% · 1/4 · Chain 1 -> proj_a:F4: Step C:", r_ws_root.stdout)
        self.assertIn("20% · 1/5 · Chain 2 -> proj_b:F2: Cross leaf:", r_ws_root.stdout)
        self.assertIn("🔗 also in: proj_b:F2", self._flat_text(r_ws_root.stdout))
        self.assertIn("🔗 also in: proj_a:F4", self._flat_text(r_ws_root.stdout))
        self.assertIn("proj_a:F2", r_ws_root.stdout)
        self.assertIn("proj_b:F1", r_ws_root.stdout)
        self.assertIn("proj_b:F2", r_ws_root.stdout)
        self.assertIn("proj_a:F5 (HOLD) -> proj_a:F6 (NEW)", r_ws_root.stdout)
        r_c = self._run([str(SCRIPT), "-C", "proj_b"], cwd=str(ws), check=True)
        self.assertIn("20% · 1/5 · Chain 2 -> proj_b:F2: Cross leaf:", r_c.stdout)

        # Diagnostics on CANCELED blocker
        can_dir = ws / "can_chain"
        can_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(can_dir), check=True)
        self._run([str(SCRIPT), "--add", "Dropped base"], cwd=str(can_dir), check=True)
        self._run([str(SCRIPT), "--add", "Waiting child", "--depends", "F1"], cwd=str(can_dir), check=True)
        self._run([str(SCRIPT), "--cancel", "F1", "-m", "wontfix"], cwd=str(can_dir), check=True)
        r_can = self._run([str(SCRIPT), "--numbered=right"], cwd=str(can_dir))
        self.assertNotEqual(r_can.returncode, 0, msg=r_can.stderr)
        self.assertIn("CANCELED", r_can.stderr)

        # Diagnostics on MISSING blocker
        miss_dir = ws / "miss_chain"
        miss_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(miss_dir), check=True)
        (miss_dir / "TODO.md").write_text("# ⚪ [NEW] F1: Orphan\n\n- Depends on: F99\n", encoding="utf-8")
        r_miss = self._run([str(SCRIPT), "--numbered=right"], cwd=str(miss_dir))
        self.assertNotEqual(r_miss.returncode, 0, msg=r_miss.stderr)
        self.assertIn("MISSING", r_miss.stderr)

        # Diagnostics on cycle and syntax error
        cyc_dir = ws / "cyc_chain"
        cyc_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(cyc_dir), check=True)
        (cyc_dir / "TODO.md").write_text(
            "# ⚪ [NEW] F1: A\n\n- Depends on: F2\n\n# ⚪ [NEW] F2: B\n\n- Depends on: F1\n",
            encoding="utf-8",
        )
        r_cyc = self._run([str(SCRIPT), "--numbered=right"], cwd=str(cyc_dir))
        self.assertNotEqual(r_cyc.returncode, 0, msg=r_cyc.stderr)
        self.assertIn("dependency cycle", r_cyc.stderr)

        syn_dir = ws / "syn_chain"
        syn_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(syn_dir), check=True)
        (syn_dir / "TODO.md").write_text("# ⚪ [NEW] F1: Bad\n\n- Depends on: F2 -> \n", encoding="utf-8")
        r_syn = self._run([str(SCRIPT), "--numbered=right"], cwd=str(syn_dir))
        self.assertNotEqual(r_syn.returncode, 0, msg=r_syn.stderr)
        self.assertIn("empty stage in dependency clause", r_syn.stderr)

        # Invalid flags fail explicitly
        for bad_args in (
            ["--limit", "0"],
            ["--limit=abc"],
            ["--unknown"],
            ["extra"],
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(proj_a))
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)

    def test_ready_short_flag_multi_chain_and_stat_counters(self):
        proj = self.tmp / "ready_multi"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        env = {**os.environ, "COLUMNS": "160"}
        # F1 feeds two chains (F2, F3); F4 -> F5 -> F6 -> F7 is one deeper chain (F4 unblocks more tasks in total)
        self._run([str(SCRIPT), "--add", "Shared root", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Branch a", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Branch b", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo root", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo mid", "--next", "--depends", "F4"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo deep", "--next", "--depends", "F5"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo leaf", "--next", "--depends", "F6"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "D", "Design root"], cwd=str(proj), check=True)

        r_long = self._run([str(SCRIPT), "--numbered=right", "--ready"], cwd=str(proj), env=env, check=True)
        r_short = self._run([str(SCRIPT), "-r", "--numbered=right"], cwd=str(proj), env=env, check=True)
        r_default = self._run([str(SCRIPT), "-r", "--numbered=right"], cwd=str(proj), env=env, check=True)
        self.assertEqual(r_long.stdout, r_short.stdout)
        self.assertEqual(r_long.stdout, r_default.stdout)
        rows = {k: v for k, v in self._table_rows(r_long.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(rows), ["1.", "2.", "3."], msg=r_long.stdout)
        # Top chain priority beats multi-chain leverage: F4 advances Chain 1 (the 4-task cone),
        # while F1 only feeds the lower-ranked 2-task chains
        self.assertIn("F4", rows["1."])
        self.assertIn("🟢 ready: +1 · 🔓 unblocks: 3", rows["1."])
        self.assertIn("F1", rows["2."])
        self.assertIn("⛓️ chain: 2 · 🟢 ready: +2 · 🔓 unblocks: 2", rows["2."])
        # Status tier: NEXT tasks rank ahead of the NEW D1 task
        self.assertIn("D1", rows["3."])
        self.assertTrue(rows["3."].endswith("Design root"), msg=rows["3."])

        r_list = self._run([str(SCRIPT), "--list", "-r"], cwd=str(proj), check=True)
        self.assertIn("F1", r_list.stdout)
        self.assertIn("F4", r_list.stdout)
        self.assertNotIn("F2", r_list.stdout)

    def test_ready_stats_omit_default_chain_and_zero_ready_unlocks(self):
        proj = self.tmp / "ready_omit_defaults"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        env = {**os.environ, "COLUMNS": "160"}
        # F3 needs both F1 and F2, so completing F1 alone makes nothing immediately ready
        self._run([str(SCRIPT), "--add", "Root a", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Root b", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Joined", "--next", "--depends", "F1, F2"], cwd=str(proj), check=True)

        r_ready = self._run([str(SCRIPT), "-r", "--numbered=right"], cwd=str(proj), env=env, check=True)
        rows = {k: v for k, v in self._table_rows(r_ready.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(rows), ["1.", "2."], msg=r_ready.stdout)
        for key in ("1.", "2."):
            with self.subTest(row=key):
                self.assertIn("🔓 unblocks: 1", rows[key], msg=r_ready.stdout)
                self.assertNotIn("ready: +", rows[key])
                self.assertNotIn("chain:", rows[key])

    def test_chain_prefix_and_status_filters(self):
        ws = self.tmp / "ws_chain_prefix"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        # Chain in proj_a: D1 (NEXT) -> F1 (NEXT) -> F2 (NEW)
        # Standalone in proj_a: L1 (NEW), B1 (NEXT)
        # Held branch in proj_a: D2 (HOLD) -> F3 (NEXT)
        self._run([str(SCRIPT), "--add", "D", "Design schema", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Build backend", "--next", "--depends", "D1"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Plan rollout", "--depends", "F1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "L", "Draft rule"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "B", "Ready bugfix", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "D", "Paused design", "--status", "HOLD"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Waiting work", "--next", "--depends", "D2"], cwd=str(proj_a), check=True)

        # Cross-project task in proj_b: F1 (NEXT, depends on proj_a:F1)
        (proj_b / "TODO.md").write_text(
            "# 🎯 [NEXT] F1: Cross repo work\n\n- Depends on: proj_a:F1\n",
            encoding="utf-8",
        )

        # 1. Default chain omits [role] column and ranks bugfix B1 ahead of non-bugfix tasks
        r_all = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj_a), env={**os.environ, "COLUMNS": "160"}, check=True)
        for role_tag in ("[design]", "[work]", "[plan]"):
            self.assertNotIn(role_tag, r_all.stdout)

        r_ready_all = self._run([str(SCRIPT), "--numbered=right", "--ready"], cwd=str(proj_a), check=True)
        ready_rows = self._table_rows(r_ready_all.stdout)
        self.assertIn("D1", ready_rows["1."])
        self.assertIn("B1", ready_rows["2."])
        self.assertIn("L1", ready_rows["3."])

        # 2. --prefix F filters Chain <N>, Standalone tasks:, and preserves unblock/blocker context & Held branches
        r_f = self._run([str(SCRIPT), "--numbered=right", "--prefix", "f"], cwd=str(proj_a), check=True)
        self.assertIn("0% · 0/3 · Chain 1 -> F2: Plan rollout:", r_f.stdout)
        self.assertIn("1 F1", r_f.stdout)
        self.assertIn("2 F2", r_f.stdout)
        self.assertIn("🔒 blocked by: D1 · 🔓 unblocks: 1", " ".join(r_f.stdout.split()))
        self.assertNotIn("D1: Design schema", r_f.stdout)
        self.assertNotIn("B1", r_f.stdout)
        self.assertNotIn("L1", r_f.stdout)
        self.assertIn("Held branches:", r_f.stdout)
        self.assertIn("D2 (HOLD) -> F3 (NEXT)", r_f.stdout)

        # 3. --prefix L hides unrelated held branches and chains
        r_l = self._run([str(SCRIPT), "--numbered=right", "--prefix=L"], cwd=str(proj_a), check=True)
        self.assertIn("Standalone tasks:", r_l.stdout)
        self.assertIn("L1", r_l.stdout)
        self.assertNotIn("Held branches:", r_l.stdout)
        self.assertNotIn("D1", r_l.stdout)
        self.assertNotIn("B1", r_l.stdout)

        # 4. --prefix with --ready, workspace orchestrator, and --limit
        (ws / ".todo_projects").write_text("proj_a\n", encoding="utf-8")
        r_ws_b_ready = self._run(
            [str(SCRIPT), "--numbered=right", "--prefix", "B", "--ready"],
            cwd=str(ws),
            check=True,
        )
        self.assertIn("Ready tasks:", r_ws_b_ready.stdout)
        self.assertIn("proj_a:B1", r_ws_b_ready.stdout)
        self.assertNotIn("proj_a:D1", r_ws_b_ready.stdout)

        r_ws_f_lim = self._run(
            [str(SCRIPT), "--numbered=right", "--prefix", "F", "--limit", "2"],
            cwd=str(ws),
            check=True,
        )
        lim_rows = {
            k: v for k, v in self._table_rows(r_ws_f_lim.stdout).items() if k.endswith(".")
        }
        self.assertEqual(sorted(lim_rows), ["1.", "2."], msg=r_ws_f_lim.stdout)

        # 5. Empty prefix match reports clean message; --include-hold brings in held matching tasks
        r_none = self._run([str(SCRIPT), "--numbered=right", "--prefix", "Z"], cwd=str(proj_a), check=True)
        self.assertIn("Chain: (none matching prefix=Z)", r_none.stdout)

        r_none_ready = self._run([str(SCRIPT), "--numbered=right", "--prefix", "Z", "--ready"], cwd=str(proj_a), check=True)
        self.assertIn("Ready tasks: (none matching prefix=Z)", r_none_ready.stdout)

        r_f_hold = self._run([str(SCRIPT), "--numbered=right", "--prefix", "F", "--include-hold"], cwd=str(proj_a), check=True)
        self.assertIn("F3", r_f_hold.stdout)
        self.assertNotIn("Held branches:", r_f_hold.stdout)

        # 6. MISSING placeholder renders without crashing and still surfaces DAG error
        miss_dir = ws / "miss_prefix"
        miss_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(miss_dir), check=True)
        (miss_dir / "TODO.md").write_text("# 🎯 [NEXT] F1: Orphan\n\n- Depends on: F99\n", encoding="utf-8")
        r_miss = self._run([str(SCRIPT), "--numbered=right"], cwd=str(miss_dir))
        self.assertNotEqual(r_miss.returncode, 0, msg=r_miss.stderr)
        self.assertIn("⚠️ MISSING", r_miss.stdout)
        self.assertIn("unresolved blocker F99 (MISSING)", r_miss.stderr)

        r_miss_pref = self._run([str(SCRIPT), "--numbered=right", "--prefix", "F"], cwd=str(miss_dir))
        self.assertNotEqual(r_miss_pref.returncode, 0, msg=r_miss_pref.stderr)
        self.assertIn("F1", r_miss_pref.stdout)
        self.assertNotIn("⚠️ MISSING", r_miss_pref.stdout)
        self.assertIn("unresolved blocker F99 (MISSING)", r_miss_pref.stderr)

        # 7. Invalid --prefix values fail explicitly
        for bad_args in (
            ["--prefix"],
            ["--prefix", ""],
            ["--prefix="],
            ["--prefix", "AB"],
            ["--prefix", "a\nb"],
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args], cwd=str(proj_a))
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)

    def test_nested_milestone_subchains_tree_connectors_and_multiline_wrapped_bars(self):
        mod = self.todo_md_mod

        # 1. Direct unit test for _wrap_table_row() with cont_prefix preserving vertical bars
        prefix = "  │   ├─ 1. F1            🎯 [NEXT]       "
        desc = (
            "Long nested sub-chain task description that wraps cleanly across multiple lines "
            "without ellipsis truncation while keeping active vertical tree bars"
        )
        wrapped_80 = mod._wrap_table_row(prefix, desc, term_width=80, cont_prefix="  │   │   ")
        w_lines = wrapped_80.splitlines()
        self.assertGreaterEqual(len(w_lines), 3, msg=wrapped_80)
        self.assertTrue(w_lines[0].startswith(prefix), msg=wrapped_80)
        for cont_line in w_lines[1:]:
            self.assertTrue(cont_line.startswith("  │   │   "), msg=cont_line)
            self.assertEqual(cont_line.index(cont_line.lstrip(" │")), mod._display_width(prefix), msg=cont_line)
            self.assertLessEqual(mod._display_width(cont_line), 80, msg=cont_line)
        self.assertNotIn("...", wrapped_80)

        # Narrow terminal fallback with cont_prefix still preserves tree bars
        wrapped_narrow = mod._wrap_table_row(prefix, desc, term_width=64, cont_prefix="  │   │   ")
        n_lines = wrapped_narrow.splitlines()
        self.assertGreaterEqual(len(n_lines), 2, msg=wrapped_narrow)
        for cont_line in n_lines[1:]:
            self.assertTrue(cont_line.startswith("  │   │   "), msg=cont_line)
            self.assertLessEqual(mod._display_width(cont_line), 64, msg=cont_line)

        # 2. Multi-project workspace with nested milestone sub-chains, DONE prerequisites, and long titles
        ws = self.tmp / "ws_f53"
        todo_flow = ws / "todo_flow"
        child_rb = ws / "run-block"
        for d in (todo_flow, child_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (todo_flow / ".todo_projects").write_text("run-block\n", encoding="utf-8")

        base_env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")}
        wide_env = {**base_env, "COLUMNS": "220"}
        wrap_env = {**base_env, "COLUMNS": "82"}
        color_wrap_env = {**base_env, "FORCE_COLOR": "1", "COLUMNS": "82"}

        # External DONE prerequisite in todo_flow: D1
        self._run(
            [str(SCRIPT), "--add", "D", "Completed external architecture foundation spec"],
            cwd=str(todo_flow),
            check=True,
        )
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(todo_flow), check=True)

        # External open milestone in todo_flow: F1 (depends on D1 and local F2)
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "External parser prerequisite with a comprehensive multi-line wrapped description for sub-chain testing",
                "--next",
                "--depends",
                "D1",
            ],
            cwd=str(todo_flow),
            check=True,
        )
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "External milestone aggregator combining completed foundation and open parser prerequisite",
                "--next",
                "--depends",
                "F1",
            ],
            cwd=str(todo_flow),
            check=True,
        )

        # In run-block:
        # - F1: leaf prerequisite (ready)
        # - F2: intermediate milestone depending on todo_flow:F2 and local F1
        # - F3: parallel sibling prerequisite feeding directly into root F4
        # - F4: closing root task depending on F2 and F3
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Local engine prerequisite with detailed description verifying wrapped tree continuation bars",
                "--next",
            ],
            cwd=str(child_rb),
            check=True,
        )
        (child_rb / ".todo_projects.local").write_text("todo_flow\nrun-block\n", encoding="utf-8")
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Local intermediate milestone integrating external aggregator and local engine prerequisite",
                "--next",
                "--depends",
                "todo_flow:F2, F1",
            ],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Parallel sibling verification suite feeding directly into the closing release goal",
                "--next",
            ],
            cwd=str(child_rb),
            check=True,
        )
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Closing root questline goal delivering nested milestone sub-chains and wrapped tree rows",
                "--next",
                "--depends",
                "F2, F3",
            ],
            cwd=str(child_rb),
            check=True,
        )

        # 3. Tree view `todo --tree` (without --all) renders nested Sub-chain headers, ├── / │   / └─► connectors
        r_wide = self._run([str(SCRIPT), "--tree", "--numbered=right"], cwd=str(child_rb), env=wide_env, check=True)
        out_wide = r_wide.stdout
        self.assertIn(
            "14% · 1/7 · ⚡ 4 steps · Chain 1 -> F4: Closing root questline goal delivering nested milestone sub-chains and wrapped tree rows:",
            out_wide,
        )
        # Outer Sub-chain -> F2 (1 done + 4 open = 5 tasks -> 20% | 1/5)
        self.assertIn(
            "  ├── 20% · 1/5 · Sub-chain -> F2: Local intermediate milestone integrating external aggregator and local engine prerequisite:",
            out_wide,
        )
        # Inner Sub-chain -> todo_flow:F2 (1 done + 2 open = 3 tasks -> 33% | 1/3)
        self.assertIn(
            "  │   ├── 33% · 1/3 · Sub-chain -> todo_flow:F2: External milestone aggregator combining completed foundation and open parser prerequisite:",
            out_wide,
        )
        # Verify tree connectors:
        # - todo_flow:F1 inside inner Sub-chain has `│   │   ├── 1 todo_flow:F1`
        # - todo_flow:F2 closes inner Sub-chain with `│   │   └─► 2 todo_flow:F2`
        # - F1 inside outer Sub-chain has `│   ├── 3 F1`
        # - F2 closes outer Sub-chain with `│   └─► 4 F2`
        # - F3 at top chain level has `├── 5 F3`
        # - F4 closes Chain 1 with `└─► 6 F4`
        self.assertIn("  │   │   ├── 1 todo_flow:F1", out_wide)
        self.assertIn("  │   │   └─► 2 todo_flow:F2", out_wide)
        self.assertIn("  │   ├── 3 F1", out_wide)
        self.assertIn("  │   └─► 4 F2", out_wide)
        self.assertIn("  ├── 5 F3", out_wide)
        self.assertIn("  └─► 6 F4", out_wide)
        self.assertNotIn("todo_flow:D1", out_wide)

        # 4. With `--all`, DONE prerequisite todo_flow:D1 becomes visible inside the inner Sub-chain,
        # and turning todo_flow:F1 into a DONE-backed sub-chain (50% | 1 done, 1 open)!
        r_all_wide = self._run([str(SCRIPT), "--tree", "--numbered=right", "--all"], cwd=str(child_rb), env=wide_env, check=True)
        out_all_wide = r_all_wide.stdout
        self.assertIn(
            "  │   │   ├── 50% · 1/2 · Sub-chain -> todo_flow:F1: External parser prerequisite with a comprehensive multi-line wrapped description for sub-chain testing:",
            out_all_wide,
        )
        self.assertIn("  │   │   │   ├── 1 todo_flow:D1", out_all_wide)
        self.assertIn("  │   │   │   └─► 2 todo_flow:F1", out_all_wide)
        self.assertIn("  │   │   └─► 3 todo_flow:F2", out_all_wide)
        self.assertIn("  │   ├── 4 F1", out_all_wide)
        self.assertIn("  │   └─► 5 F2", out_all_wide)
        self.assertIn("  ├── 6 F3", out_all_wide)
        self.assertIn("  └─► 7 F4", out_all_wide)

        # 5. Multi-line wrapping at COLUMNS=82 preserves active vertical bars (`│   `) on wrapped continuation lines
        # without `...` truncation, and composes cleanly with `-F` ANSI styling
        r_wrap_plain = self._run(
            [str(SCRIPT), "--tree", "--numbered=right", "--all", "-F", "run-block:F2", "todo_flow:D1"],
            cwd=str(child_rb),
            env=wrap_env,
            check=True,
        )
        r_wrap_color = self._run(
            [str(SCRIPT), "--tree", "--numbered=right", "--all", "-F", "run-block:F2", "todo_flow:D1"],
            cwd=str(child_rb),
            env=color_wrap_env,
            check=True,
        )
        plain_lines = r_wrap_plain.stdout.splitlines()
        color_lines = r_wrap_color.stdout.splitlines()
        self.assertEqual(mod._strip_ansi(r_wrap_color.stdout), r_wrap_plain.stdout)
        self.assertNotIn("...", r_wrap_plain.stdout)

        # Wrapped continuation lines inside nested sub-chains keep vertical bars `│   `
        self.assertTrue(
            any(ln.startswith("  │   │   │   │   ") and "Completed external architecture" not in ln for ln in plain_lines),
            msg=r_wrap_plain.stdout,
        )
        self.assertTrue(
            any(ln.startswith("  │   │   ") and "Local engine prerequisite" not in ln for ln in plain_lines),
            msg=r_wrap_plain.stdout,
        )
        for ln in plain_lines:
            if ln.startswith("  "):
                self.assertLessEqual(mod._display_width(ln), 82, msg=f"overflowed 82 cols: {ln!r}")

        # Verify composable ANSI styling across wrapped lines and tree connectors under `-F`:
        # - DONE task `todo_flow:D1` -> [2;90m with green [32m✅ DONE[0m badge
        d1_idx = next(i for i, ln in enumerate(color_lines) if "1 todo_flow:D1" in ln)
        self.assertTrue(color_lines[d1_idx].startswith("\033[2;90m  │   │   │   ├── 1 todo_flow:D1"), msg=color_lines[d1_idx])
        self.assertTrue(color_lines[d1_idx + 1].startswith("\033[2;90m  │   │   │   │   "), msg=color_lines[d1_idx + 1])

        # - Non-focused external open task `todo_flow:F2` -> [2;3m on both first line and wrapped continuation line
        ext_f2_idx = next(i for i, ln in enumerate(color_lines) if "3 todo_flow:F2" in ln)
        self.assertTrue(color_lines[ext_f2_idx].startswith("\033[2;3m  │   │   └─► 3 todo_flow:F2"), msg=color_lines[ext_f2_idx])
        self.assertTrue(color_lines[ext_f2_idx + 1].startswith("\033[2;3m  │   "), msg=color_lines[ext_f2_idx + 1])

        # - Focused local milestone `F2` -> normal (un-dimmed) on both closing milestone row and continuation
        row_f2_idx = next(i for i, ln in enumerate(color_lines) if "5 F2 " in ln)
        self.assertFalse(color_lines[row_f2_idx].startswith("\033[2"), msg=color_lines[row_f2_idx])
        self.assertFalse(color_lines[row_f2_idx + 1].startswith("\033[2"), msg=color_lines[row_f2_idx + 1])

    def test_flat_default_tree_flag_numbered_alignment_and_short_limit(self):
        proj = self.tmp / "flatproj"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)
        for n in range(1, 11):
            add_args = [str(SCRIPT), "--add", f"Task {n}"]
            if n > 1:
                add_args += ["--depends", f"F{n - 1}"]
            self._run(add_args, cwd=str(proj), check=True)
        expected_refs = [f"F{n}" for n in range(1, 11)]

        # Default: flat topological rows without numbers, connectors, or Sub-chain headers
        out = self._run([str(SCRIPT)], cwd=str(proj), check=True).stdout
        self.assertIn("Chain 1 -> F10: Task 10", out)
        for banned in ("├", "└", "│", "Sub-chain"):
            self.assertNotIn(banned, out)
        self.assertIsNone(re.search(r"^\s+\d+\s+F\d+\b", out, re.M), msg=out)
        self.assertEqual(re.findall(r"^(F\d+) ", out, re.M), expected_refs, msg=out)

        # --tree / -t: 4-char connectors, closing task flush with siblings (keeps 2-space left indent)
        out_tree = self._run([str(SCRIPT), "--tree"], cwd=str(proj), check=True).stdout
        out_t = self._run([str(SCRIPT), "-t"], cwd=str(proj), check=True).stdout
        self.assertEqual(out_tree, out_t)
        self.assertIn("  ├── F1 ", out_tree)
        self.assertIn("  └─► F10 ", out_tree)
        self.assertEqual(
            re.findall(r"^  (?:│   )*[├└]─[─►] (F\d+) ", out_tree, re.M), expected_refs, msg=out_tree
        )

        # --numbered[=left|right]: period-free numbers padded to len(str(total_rows)) == 2, flush at col 0
        out_left = self._run([str(SCRIPT), "--numbered"], cwd=str(proj), check=True).stdout
        out_left_exp = self._run([str(SCRIPT), "--numbered=left"], cwd=str(proj), check=True).stdout
        self.assertEqual(out_left, out_left_exp)
        self.assertIsNotNone(re.search(r"^1  F1 ", out_left, re.M), msg=out_left)
        self.assertIsNotNone(re.search(r"^10 F10 ", out_left, re.M), msg=out_left)
        out_right = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj), check=True).stdout
        self.assertIsNotNone(re.search(r"^ 1 F1 ", out_right, re.M), msg=out_right)
        self.assertIsNotNone(re.search(r"^10 F10 ", out_right, re.M), msg=out_right)
        out_tree_num = self._run(
            [str(SCRIPT), "--tree", "--numbered"], cwd=str(proj), check=True
        ).stdout
        self.assertIn("├── 1  F1 ", out_tree_num, msg=out_tree_num)
        self.assertIn("└─► 10 F10 ", out_tree_num, msg=out_tree_num)
        r_bad = self._run([str(SCRIPT), "--numbered=middle"], cwd=str(proj))
        self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)

        # -l N / --limit N, with -n N kept as a backward-compatible alias
        r_n = self._run([str(SCRIPT), "-n", "2"], cwd=str(proj), check=True).stdout
        r_long = self._run([str(SCRIPT), "--limit", "2"], cwd=str(proj), check=True).stdout
        self.assertEqual(r_n, r_long)
        r_l = r_n
        self.assertEqual(re.findall(r"^(F\d+) ", r_l, re.M), ["F1", "F2"], msg=r_l)

        # Parallel branches in flat chain vs --tree dynamic subtree re-ranking:
        # Shared high-priority NEXT task F1 feeds:
        # - Branch A: F1 (NEXT, ready) -> F2 (NEW, plan tail)
        # - Branch B: F1 (NEXT, ready) -> F3 (NEW, plan) -> F4 (NEW, plan tail)
        # - Branch C: F5 (NEXT, ready) -> F6 (NEXT, blocked) -> F7 (NEW, plan tail)
        # Closing root F8 (NEW) depends on F2, F4, F7.
        branch_proj = self.tmp / "branch_rank"
        branch_proj.mkdir()
        self._run([str(SCRIPT), "-C", str(branch_proj), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Shared ready next", "--next"], cwd=str(branch_proj), check=True)  # F1
        self._run([str(SCRIPT), "--add", "Branch A new tail", "--depends", "F1"], cwd=str(branch_proj), check=True)  # F2
        self._run([str(SCRIPT), "--add", "Branch B new mid", "--depends", "F1"], cwd=str(branch_proj), check=True)  # F3
        self._run([str(SCRIPT), "--add", "Branch B new tail", "--depends", "F3"], cwd=str(branch_proj), check=True)  # F4
        self._run([str(SCRIPT), "--add", "Branch C ready next", "--next"], cwd=str(branch_proj), check=True)  # F5
        self._run([str(SCRIPT), "--add", "Branch C blocked next", "--next", "--depends", "F5"], cwd=str(branch_proj), check=True)  # F6
        self._run([str(SCRIPT), "--add", "Branch C new tail", "--depends", "F6"], cwd=str(branch_proj), check=True)  # F7
        self._run([str(SCRIPT), "--add", "Closing root", "--depends", "F2, F4, F7"], cwd=str(branch_proj), check=True)  # F8

        # In flat mode, ready NEXT tasks (F1, F5) rank at the very top ahead of blocked NEXT task (F6),
        # and all NEXT tasks precede NEW tasks (F2, F3, F4, F7, F8) so Branch A's NEW tail F2 never pushes F5/F6 down!
        out_branch_flat = self._run([str(SCRIPT)], cwd=str(branch_proj), check=True).stdout
        flat_refs = re.findall(r"^(F\d+) ", out_branch_flat, re.M)
        self.assertEqual(flat_refs[:3], ["F1", "F5", "F6"], msg=out_branch_flat)
        self.assertEqual(set(flat_refs[3:-1]), {"F2", "F3", "F4", "F7"}, msg=out_branch_flat)
        self.assertEqual(flat_refs[-1], "F8", msg=out_branch_flat)

        # In --tree mode, after Sub-chain -> F4 emits F1, F3, F4, dynamic re-ranking recomputes min_pos
        # over unemitted nodes so Sub-chain -> F7 (with unemitted NEXT tasks F5, F6) ranks ahead of
        # Branch A's F2 (whose only NEXT ancestor F1 was already emitted in Sub-chain -> F4)!
        out_branch_tree = self._run([str(SCRIPT), "--tree"], cwd=str(branch_proj), check=True).stdout
        top_sub_order = re.findall(r"^  [├└]── \d+% · \d+/\d+ · Sub-chain -> (F\d+):", out_branch_tree, re.M)
        self.assertEqual(top_sub_order, ["F4", "F7"], msg=out_branch_tree)
        self.assertEqual(
            self._row_refs(out_branch_tree),
            ["F1", "F3", "F4", "F5", "F6", "F7", "F2", "F8"],
            msg=out_branch_tree,
        )

    def test_chain_tree_subchain_stats_scope_to_rendered_subtree(self):
        proj = self.tmp / "diamond"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)

        def add(title, deps=None, kind="F"):
            args = [str(SCRIPT), "--add", kind, title]
            if deps:
                args += ["--depends", deps]
            self._run(args, cwd=str(proj), check=True)

        add("Completed base", kind="D")
        self._run([str(SCRIPT), "--done", "D1", "-m", "done"], cwd=str(proj), check=True)
        add("Shared leaf", "D1")
        add("Shared milestone", "F1")
        add("Left extra")
        add("Right extra")
        add("Left branch", "F2,F3")
        add("Right branch", "F2,F4")
        add("Final", "F5,F6")

        base_env = {
            k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TODO_MD_PROJECTS")
        }
        env = {**base_env, "COLUMNS": "200"}

        def headers(out):
            return {
                m.group(2): m.group(1)
                for m in re.finditer(r"(\d+% · \d+/\d+) · Sub-chain -> (\S+): .*?:$", out, re.M)
            }

        out = self._run([str(SCRIPT), "--tree"], cwd=str(proj), env=env, check=True).stdout
        h = headers(out)
        self.assertEqual(h["F2"], "33% · 1/3", msg=out)
        self.assertEqual(sorted([h["F5"], h["F6"]]), ["0% · 0/2", "20% · 1/5"], msg=out)
        self.assertNotIn("F1", h, msg=out)

        out_all = self._run([str(SCRIPT), "--tree", "--all"], cwd=str(proj), env=env, check=True).stdout
        h_all = headers(out_all)
        self.assertEqual(h_all["F1"], "50% · 1/2", msg=out_all)
        self.assertEqual(h_all["F2"], "33% · 1/3", msg=out_all)
        self.assertEqual(
            sorted([h_all["F5"], h_all["F6"]]), ["0% · 0/2", "20% · 1/5"], msg=out_all
        )

        color_env = {**env, "FORCE_COLOR": "1"}
        out_hl = self._run(
            [str(SCRIPT), "--tree", "-F", "F1"], cwd=str(proj), env=color_env, check=True
        ).stdout
        branch_hdrs = [ln for ln in out_hl.splitlines() if "Sub-chain -> F5:" in ln or "Sub-chain -> F6:" in ln]
        self.assertEqual(len(branch_hdrs), 2, msg=out_hl)
        # Only the sibling branch that did NOT render F1 is dimmed ([2;3m)
        self.assertEqual(sum(ln.startswith("\033[2;3m") for ln in branch_hdrs), 1, msg=out_hl)

    def test_chain_all_tree_collapses_repeated_done_subtrees_unless_targeted(self):
        proj = self.tmp / "collapse_done_tree"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)
        # Build a completed DONE sub-chain: F1 -> F2 (both DONE)
        self._run([str(SCRIPT), "--add", "F", "Foundation step alpha", "--next"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Foundation milestone beta", "--next", "--depends", "F1"],
            cwd=str(proj),
            check=True,
        )
        self._run([str(SCRIPT), "--done", "--archive", "F1", "F2", "-m", "completed foundation"], cwd=str(proj), check=True)
        # Two independent open chains (F3 -> F4 and F5 -> F6) that both depend on DONE milestone F2
        self._run(
            [str(SCRIPT), "--add", "F", "Chain one stage", "--next", "--depends", "F2"],
            cwd=str(proj),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Chain one root", "--next", "--depends", "F3"],
            cwd=str(proj),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Chain two stage", "--depends", "F2"],
            cwd=str(proj),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Chain two root", "--depends", "F5"],
            cwd=str(proj),
            check=True,
        )

        # Without target <ID>, Chain 1 expands the [100% | 2/2] F2 sub-chain once,
        # and Chain 2 collapses the repeated F2 sub-chain header without re-emitting F1/F2 rows.
        r_all_tree = self._run(
            [str(SCRIPT), "--all", "--tree", "--numbered"],
            cwd=str(proj),
            check=True,
        )
        out = r_all_tree.stdout
        c1_pos = out.index("Chain 1 -> F4:")
        c2_pos = out.index("Chain 2 -> F6:")
        c1_part = out[c1_pos:c2_pos]
        c2_part = out[c2_pos:]
        self.assertIn("100% · 2/2 · Sub-chain -> F2: Foundation milestone beta", c1_part)
        self.assertIn("Foundation step alpha", c1_part)
        self.assertIn("100% · 2/2 · Sub-chain -> F2: Foundation milestone beta", c2_part)
        self.assertIn("see above", c2_part)
        self.assertNotIn("Foundation step alpha", c2_part)
        # Row numbers stay contiguous (4 rows in Chain 1: F1, F2, F3, F4; 2 rows in Chain 2: F5, F6)
        rows = self._table_rows(out)
        self.assertEqual([k for k in rows if k.endswith(".")], ["1.", "2.", "3.", "4.", "5.", "6."], msg=out)

        # When a task inside the DONE sub-chain is explicitly targeted (e.g. chain F1 F6 --all --tree),
        # the sub-chain is expanded in both chains.
        r_targeted = self._run(
            [str(SCRIPT), "F1", "F6", "-F", "--all", "--tree"],
            cwd=str(proj),
            check=True,
        )
        t_out = r_targeted.stdout
        tc2_part = t_out[t_out.index("Chain 2 -> F6:"):]
        self.assertIn("Foundation step alpha", tc2_part)
        self.assertNotIn("see above", tc2_part)

    def test_blocked_wip_retains_canonical_badge_across_flat_tree_and_ready_views(self):
        proj = self.tmp / "blocked_wip_chain"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Upstream ready next", "--next"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "Blocked active wip", "--status", "WIP", "--depends", "F1"],
            cwd=str(proj),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "Downstream blocked next", "--next", "--depends", "F2"],
            cwd=str(proj),
            check=True,
        )
        env = {**os.environ, "COLUMNS": "160"}

        for mode, extra_args in (("flat", []), ("tree", ["-t"])):
            with self.subTest(mode=mode):
                out = self._run([str(SCRIPT), *extra_args], cwd=str(proj), env=env, check=True).stdout
                self.assertIn(
                    "0% · ✅ 0/3 · 3 open: 🟢 1 ready (1 🎯 NEXT) · ⏳ 2 blocked",
                    out,
                )
                self.assertNotIn("⏳ WIP", out)
                rows = self._table_rows(out)
                self.assertIn("🎯 NEXT", rows["F1"])
                self.assertIn("🟢 ready", rows["F1"])
                self.assertIn("🔵 WIP", rows["F2"])
                self.assertIn("🔒 blocked by: F1", rows["F2"])
                self.assertIn("🔓 unblocks: 1", rows["F2"])
                self.assertIn("⏳ NEXT", rows["F3"])
                self.assertIn("🔒 blocked by: F2", rows["F3"])

        r_ready = self._run([str(SCRIPT), "-r"], cwd=str(proj), env=env, check=True).stdout
        ready_rows = self._table_rows(r_ready)
        self.assertEqual(list(ready_rows), ["F1"], msg=r_ready)
        self.assertIn("🎯 NEXT", ready_rows["F1"])
        self.assertNotIn("F2", r_ready)
        self.assertNotIn("F3", r_ready)

        r_next_id = self._run([str(SCRIPT), "--next-id"], cwd=str(proj), check=True)
        self.assertEqual(r_next_id.stdout.strip(), "F1")


    def test_read_and_quest_log_views_surface_malformed_headings_and_orphans(self):
        ws = self.tmp / "malformed_views_ws"
        orch = ws / "orch"
        child = ws / "child"
        child2 = ws / "child2"
        orch.mkdir(parents=True)
        child.mkdir(parents=True)
        child2.mkdir(parents=True)
        (orch / "TODO.md").write_text("### 🎯 [NEXT] F1: Orch root\n\n> - **Depends on:** `child:F28`\n", encoding="utf-8")
        (orch / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        (orch / ".todo_projects").write_text("child\nchild2\n", encoding="utf-8")
        (child / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        (child2 / "TODO.md").write_text("### 🎯 [NEXT] F1: Clean sibling\n\nBody.\n", encoding="utf-8")
        (child2 / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")

        scenarios = [
            (
                "top_of_file",
                "### ⚪ [NEW] F27 (Phase 1a): Phase one\n"
                "> - **Depends on:** `F27 (Phase 2)`\n\n"
                "---\n\n"
                "### 🎯 [NEXT] F28: Valid task\n\nBody.\n",
                "TODO.md:1: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'",
            ),
            (
                "after_valid_task",
                "### 🎯 [NEXT] F28: Valid task\n\nBody.\n\n"
                "### ⚪ [NEW] F27 (Phase 1a): Phase one\n"
                "> - **Depends on:** `F27 (Phase 2)`\n\n"
                "### ⚪ [NEW] F27 (Phase 2): Phase two\n"
                "> - **Depends on:** `F28`\n",
                "TODO.md:5: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'",
            ),
            (
                "mismatched_emoji",
                "### ❌ [NEXT] F28: Wrong emoji on valid ID\n\nBody.\n",
                "TODO.md:1: mismatched emoji ❌ for status [NEXT] (expected 🎯)",
            ),
            (
                "orphan_after_divider",
                "### 🎯 [NEXT] F28: Valid task\n\nBody.\n\n---\n\nStray orphan card line.\n",
                "TODO.md:7: orphan line outside task entries: Stray orphan card line.",
            ),
        ]
        view_cmds = [
            [],
            ["-t"],
            ["-r"],
            ["-l"],
            ["--overview"],
            ["--projects"],
            ["--full"],
            ["F28"],
            ["--show", "F28"],
            ["F27"],
            ["--next"],
            ["--next-id"],
            ["--next-id", "F28"],
            ["--next-id", "F27"],
            ["--last"],
            ["--last-id"],
            ["-s", "Phase"],
            ["--full", "-s", "Phase"],
            ["-B", "F28"],
            ["REVIEW", "-B"],
            ["HOLD", "-B"],
        ]
        for scen_name, todo_text, expected_diag in scenarios:
            (child / "TODO.md").write_text(todo_text, encoding="utf-8")
            for cmd in view_cmds:
                with self.subTest(scenario=scen_name, cmd=cmd):
                    proc = self._run([str(SCRIPT), *cmd], cwd=str(child))
                    self.assertNotEqual(proc.returncode, 0, msg=f"cmd={cmd} stdout={proc.stdout}")
                    self.assertIn(expected_diag, proc.stderr)
                    self.assertNotIn("F28: invalid dependency reference", proc.stderr)
            orch_cmds = [
                [],
                ["-t"],
                ["-l"],
                ["--overview"],
                ["--projects"],
                ["--next-id"],
                ["child:F28"],
                ["-B", "child:F28"],
                ["child"],
                ["child", "-l"],
                ["child", "REVIEW"],
                ["child", "--overview"],
                ["child", "--last"],
                ["child", "child2", "--last"],
                ["child", "--last-id"],
                ["child", "REVIEW", "-B"],
                ["child", "HOLD", "-B"],
                ["child", "-s", "Phase"],
                ["child", "child2", "-s", "Phase"],
                ["child", "--full", "-s", "Phase"],
                ["child", "-B"],
                ["child", "-l", "-B"],
                ["child", "--overview", "-B"],
                ["child", "F28"],
            ]
            for orch_cmd in orch_cmds:
                with self.subTest(scenario=scen_name, orch_cmd=orch_cmd):
                    proc_o = self._run([str(SCRIPT), *orch_cmd], cwd=str(orch))
                    self.assertNotEqual(proc_o.returncode, 0, msg=proc_o.stdout)
                    self.assertIn("[child]", proc_o.stderr)
                    self.assertIn(expected_diag, proc_o.stderr)
            for local_sel in (["-C", str(child)], ["-p", "child"]):
                for local_view in (["--last"], ["--last-id"], ["REVIEW", "-B"], ["-s", "Phase"], ["--full", "-s", "Phase"], ["-l"], ["REVIEW"], ["--overview"]):
                    with self.subTest(scenario=scen_name, sel=local_sel[0], view=local_view):
                        proc_l = self._run([str(SCRIPT), *local_sel, *local_view], cwd=str(orch))
                        self.assertNotEqual(proc_l.returncode, 0, msg=proc_l.stdout)
                        self.assertIn(expected_diag, proc_l.stderr)
                        self.assertNotIn("[child]", proc_l.stderr)

        # Multi-project positional filters report [project] labels for every failing project
        (child / "TODO.md").write_text("### ⚪ [NEW] F27 (Phase 1a): Bad one\n", encoding="utf-8")
        (child2 / "TODO.md").write_text("### ⚪ [NEW] F27 (Phase 2): Bad two\n", encoding="utf-8")
        for multi_cmd in (
            ["child", "child2", "--last"],
            ["child", "child2", "--last-id"],
            ["child", "child2", "REVIEW", "-B"],
            ["child", "child2", "-s", "Phase"],
            ["child", "child2", "--full", "-s", "Phase"],
            ["child", "child2", "-l"],
            ["child", "child2", "--overview"],
        ):
            with self.subTest(multi_cmd=multi_cmd):
                proc_m = self._run([str(SCRIPT), *multi_cmd], cwd=str(orch))
                self.assertNotEqual(proc_m.returncode, 0, msg=proc_m.stdout)
                self.assertIn("[child]", proc_m.stderr)
                self.assertIn("[child2]", proc_m.stderr)


if __name__ == "__main__":
    unittest.main()
