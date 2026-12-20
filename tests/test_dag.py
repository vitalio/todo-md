#!/usr/bin/env python3
"""Dependency DAG construction, status resolution, cycle detection, and unblock tests."""

import contextlib
import io
import os
import unittest
from unittest import mock
from tests.helpers import SCRIPT, TodoMdTestCase


class TestDag(TodoMdTestCase):
    def test_dependency_sequencing_queue_next_id_and_cycles(self):
        ws = self.tmp / "ws"
        orch = ws / "orch"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        for d in (orch, proj_a, proj_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        # Intra-project linear '->' chains + uniform ',' / ';' branch separators + multiple Depends on lines:
        # "F1, F2 -> F3" parses into two independent branches: [F1] and [F2 -> F3] (F3 only depends on F2)
        self._run([str(SCRIPT), "--add", "Stage 1A"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Stage 1B"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Stage 2C"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Branch 2X"], cwd=str(proj_a), check=True)
        self._run(
            [
                str(SCRIPT),
                "--add",
                "Target T",
                "--depends",
                "F1, F2 -> F3",
                "--depends",
                "F4",
            ],
            cwd=str(proj_a),
            check=True,
        )
        todo_a = (proj_a / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `F1`, `F2 -> F3`, `F4`", todo_a)

        r_show_f5 = self._run([str(SCRIPT), "F5"], cwd=str(proj_a), check=True)
        self.assertIn(
            "Dependencies (blocked): F1 ⚪ [NEW]; F2 ⚪ [NEW] -> F3 ⚪ [NEW]; F4 ⚪ [NEW]",
            r_show_f5.stdout,
        )

        # Queue shows stable topological order with [ready] / [blocked by: ...] and Next actionable
        r_q1 = self._run([str(SCRIPT), "F5", "-F"], cwd=str(proj_a), check=True)
        q1_refs = self._row_refs(r_q1.stdout)
        q1_flat = self._flat_text(r_q1.stdout)
        self.assertLess(q1_refs.index("F1"), q1_refs.index("F5"))
        self.assertLess(q1_refs.index("F2"), q1_refs.index("F3"))
        self.assertLess(q1_refs.index("F3"), q1_refs.index("F5"))
        self.assertIn("🟢 ready · 🔓 unblocks: 2", q1_flat)
        self.assertIn("🔒 blocked by: F2 · 🔓 unblocks: 1", q1_flat)
        self.assertIn("Next actionable: F1", r_q1.stdout)

        r_nid1 = self._run([str(SCRIPT), "--next-id", "F5"], cwd=str(proj_a), check=True)
        self.assertEqual(r_nid1.stdout.strip(), "F2")

        # Complete F1 and F2 -> DONE tasks hidden by default, shown with --all; F3 becomes ready
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F2", "-m", "done2"], cwd=str(proj_a), check=True)
        r_q2 = self._run([str(SCRIPT), "F5", "-F"], cwd=str(proj_a), check=True)
        self.assertNotIn("F1", r_q2.stdout)
        self.assertNotIn("F2", r_q2.stdout)
        self.assertIn("Next actionable: F3", r_q2.stdout)

        r_q2_all = self._run([str(SCRIPT), "F5", "-F", "--all"], cwd=str(proj_a), check=True)
        self.assertIn("F1", r_q2_all.stdout)
        self.assertIn("✅ DONE", r_q2_all.stdout)
        self.assertIn("Next actionable: F3", r_q2_all.stdout)
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F5"], cwd=str(proj_a), check=True).stdout.strip(), "F3")

        # Complete F3 and F4 -> Dependencies (ready), next-id F5 returns F5 itself
        self._run([str(SCRIPT), "--done", "--archive", "F3", "-m", "done3"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F4", "-m", "done4"], cwd=str(proj_a), check=True)
        r_show_ready = self._run([str(SCRIPT), "F5"], cwd=str(proj_a), check=True)
        self.assertIn(
            "Dependencies (ready): F1 ✅ [DONE]; F2 ✅ [DONE] -> F3 ✅ [DONE]; F4 ✅ [DONE]",
            r_show_ready.stdout,
        )
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F5"], cwd=str(proj_a), check=True).stdout.strip(), "F5")

        # Cross-project orchestrator preserving one-way boundaries + transitive intra-project deps
        (orch / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "Repo A base"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "Repo B prereq"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--add", "Repo B child", "--depends", "F1"], cwd=str(proj_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "Release orch", "--depends", "proj_a:F6 -> proj_b:F2"],
            cwd=str(orch),
            check=True,
        )
        proj_b_before = (proj_b / "TODO.md").read_text(encoding="utf-8")

        r_orch_q = self._run([str(SCRIPT), "F1", "-F"], cwd=str(orch), check=True)
        orch_refs = self._row_refs(r_orch_q.stdout)
        self.assertLess(orch_refs.index("proj_a:F6"), orch_refs.index("proj_b:F2"))
        self.assertLess(orch_refs.index("proj_b:F1"), orch_refs.index("proj_b:F2"))
        self.assertIn("🔒 blocked by: proj_a:F6, proj_b:F1 · 🔓 unblocks: 1", self._flat_text(r_orch_q.stdout))
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True).stdout.strip(), "proj_a:F6")
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id", "orch:F1"], cwd=str(orch), check=True).stdout.strip(),
            "proj_a:F6",
        )
        self.assertEqual((proj_b / "TODO.md").read_text(encoding="utf-8"), proj_b_before)

        # Transitioning proj_a:F6 to REVIEW keeps proj_a:F6 as the #1 actionable task in F1's queue until archived to DONE
        self._run([str(SCRIPT), "--done", "proj_a:F6", "-m", "d6"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True).stdout.strip(), "proj_a:F6")
        self._run([str(SCRIPT), "--done", "proj_a:F6"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True).stdout.strip(), "proj_b:F1")
        self._run([str(SCRIPT), "--done", "--archive", "proj_b:F1", "-m", "db1"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True).stdout.strip(), "proj_b:F2")

        # CANCELED blocker causes next-id to fail non-zero and queue to mark [blocked]
        self._run([str(SCRIPT), "--cancel", "proj_b:F2", "-m", "dropped"], cwd=str(orch), check=True)
        r_q_can = self._run([str(SCRIPT), "F1", "-F"], cwd=str(orch))
        self.assertEqual(r_q_can.returncode, 1, msg=r_q_can.stderr)
        self.assertIn("unresolved blocker", r_q_can.stderr)
        self.assertIn("❌ CANCELED", r_q_can.stdout)
        self.assertIn("🔒 blocked by: proj_b:F2", self._flat_text(r_q_can.stdout))
        self.assertIn("Next actionable: none", r_q_can.stdout)
        r_nid_can = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch))
        self.assertNotEqual(r_nid_can.returncode, 0, msg=r_nid_can.stderr)
        self.assertIn("CANCELED", r_nid_can.stderr)

        # Already-closed target fails non-zero in next-id
        r_nid_done = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(proj_a))
        self.assertNotEqual(r_nid_done.returncode, 0, msg=r_nid_done.stderr)
        self.assertIn("already closed", r_nid_done.stderr)

        # ';' and newline branch separators in --depends emit separate '- Depends on:' lines,
        # and ';' in an existing '- Depends on:' line is parsed as independent branches
        semi_dir = ws / "semi_proj"
        semi_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(semi_dir), check=True)
        for idx in range(1, 5):
            self._run([str(SCRIPT), "--add", f"Node {idx}"], cwd=str(semi_dir), check=True)
        self._run(
            [str(SCRIPT), "--add", "Diamond target", "--depends", "F1 -> F2; F1 -> F3\nF4"],
            cwd=str(semi_dir),
            check=True,
        )
        semi_todo = (semi_dir / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `F1 -> F2`, `F1 -> F3`, `F4`", semi_todo)
        r_semi_show = self._run([str(SCRIPT), "F5"], cwd=str(semi_dir), check=True)
        self.assertIn(
            "Dependencies (blocked): F1 ⚪ [NEW] -> F2 ⚪ [NEW]; F1 ⚪ [NEW] -> F3 ⚪ [NEW]; F4 ⚪ [NEW]",
            r_semi_show.stdout,
        )
        # In-file ';' on a legacy Depends on: line also validates and rewrites to canonical v2 on rename
        (semi_dir / "TODO.md").write_text(
            semi_todo.replace(
                "> - **Depends on:** `F1 -> F2`, `F1 -> F3`, `F4`",
                "- Depends on: F1 -> F2; F1 -> F3; F4",
            ),
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--check"], cwd=str(semi_dir), check=True)
        self._run([str(SCRIPT), "--rename", "F1", "F9"], cwd=str(semi_dir), check=True)
        self.assertIn("> - **Depends on:** `F9 -> F2`, `F9 -> F3`, `F4`", (semi_dir / "TODO.md").read_text(encoding="utf-8"))

        # Comma separates independent linear '->' branches ("F9 -> F2, F9 -> F3" -> two valid branches),
        # while a duplicate task reference within the same 'A -> B -> A' chain is rejected
        self._run(
            [str(SCRIPT), "--add", "Comma linear branches", "--depends", "F9 -> F2, F9 -> F3"],
            cwd=str(semi_dir),
            check=True,
        )
        self.assertIn(
            "> - **Depends on:** `F9 -> F2`, `F9 -> F3`",
            (semi_dir / "TODO.md").read_text(encoding="utf-8"),
        )
        r_dup_stage = self._run(
            [str(SCRIPT), "--add", "Duplicate in linear chain", "--depends", "F9 -> F2 -> F9"],
            cwd=str(semi_dir),
        )
        self.assertNotEqual(r_dup_stage.returncode, 0, msg=r_dup_stage.stdout)
        self.assertIn(
            "duplicate task F9 across '->' stages in 'F9 -> F2 -> F9'",
            r_dup_stage.stderr,
        )

        # Syntax errors rejected by --depends
        for bad_dep in ("F1 ->", "-> F1", "F1, -> F2", "badref", "F1 -> F2; ", "; F1", "F1 -> F1"):
            with self.subTest(bad_dep=bad_dep):
                r_bad = self._run([str(SCRIPT), "--add", "Bad dep", "--depends", bad_dep], cwd=str(proj_a))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stderr)

        # Transitive cycle detection in todo --check, -F, and --next-id
        cyc_dir = ws / "cyc"
        cyc_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(cyc_dir), check=True)
        self._run([str(SCRIPT), "--add", "Node A"], cwd=str(cyc_dir), check=True)
        self._run([str(SCRIPT), "--add", "Node B", "--depends", "F1"], cwd=str(cyc_dir), check=True)
        cyc_clean = (cyc_dir / "TODO.md").read_text(encoding="utf-8")
        r_cyc_edit = self._run([str(SCRIPT), "--edit", "F1", "--depends", "F2"], cwd=str(cyc_dir))
        self.assertNotEqual(r_cyc_edit.returncode, 0, msg=r_cyc_edit.stderr)
        self.assertEqual(r_cyc_edit.stdout, "")
        self.assertIn("dependency cycle", r_cyc_edit.stderr)
        self.assertEqual((cyc_dir / "TODO.md").read_text(encoding="utf-8"), cyc_clean)
        (cyc_dir / "TODO.md").write_text(
            "### ⚪ [NEW] F1: Node A\n\n> - **Depends on:** `F2`\n\n---\n\n"
            "### ⚪ [NEW] F2: Node B\n\n> - **Depends on:** `F1`\n",
            encoding="utf-8",
        )
        r_chk_cyc = self._run([str(SCRIPT), "--check"], cwd=str(cyc_dir))
        self.assertNotEqual(r_chk_cyc.returncode, 0, msg=r_chk_cyc.stderr)
        self.assertIn("dependency cycle", r_chk_cyc.stderr)
        r_q_cyc = self._run([str(SCRIPT), "F1", "-F"], cwd=str(cyc_dir))
        self.assertNotEqual(r_q_cyc.returncode, 0, msg=r_q_cyc.stderr)
        self.assertIn("dependency cycle", r_q_cyc.stderr)
        r_nid_cyc = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(cyc_dir))
        self.assertNotEqual(r_nid_cyc.returncode, 0, msg=r_nid_cyc.stderr)
        self.assertIn("dependency cycle", r_nid_cyc.stderr)

        # Stage-induced cycle (A depends on B, target says A -> B) caught by check
        cyc_stage = ws / "cyc_stage"
        cyc_stage.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(cyc_stage), check=True)
        self._run([str(SCRIPT), "--add", "S2"], cwd=str(cyc_stage), check=True)
        self._run([str(SCRIPT), "--add", "S1", "--depends", "F1"], cwd=str(cyc_stage), check=True)
        r_st_cyc = self._run([str(SCRIPT), "--add", "S3", "--depends", "F2 -> F1"], cwd=str(cyc_stage))
        self.assertNotEqual(r_st_cyc.returncode, 0, msg=r_st_cyc.stderr)
        self.assertIn("dependency cycle", r_st_cyc.stderr)

        # Syntax error in TODO.md caught by check
        syn_dir = ws / "syn"
        syn_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(syn_dir), check=True)
        (syn_dir / "TODO.md").write_text("# ⚪ [NEW] F1: Broken\n\n- Depends on: F2 -> \n", encoding="utf-8")
        r_syn = self._run([str(SCRIPT), "--check"], cwd=str(syn_dir))
        self.assertNotEqual(r_syn.returncode, 0, msg=r_syn.stderr)
        self.assertIn("syntax error", r_syn.stderr)

    def test_done_prints_newly_unblocked_local_and_orchestrator_tasks(self):
        ws = self.tmp / "ws_done"
        repo_a = ws / "repo_a"
        repo_b = ws / "repo_b"
        orch_dir = ws / "orch"
        for d in (repo_a, repo_b, orch_dir):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (orch_dir / ".todo_projects").write_text("repo_a\nrepo_b\n", encoding="utf-8")

        # Local chain in repo_a: F1 and F2 both required for F4; F3 depends only on F1
        self._run([str(SCRIPT), "--add", "Prereq 1"], cwd=str(repo_a), check=True)
        self._run([str(SCRIPT), "--add", "Prereq 2"], cwd=str(repo_a), check=True)
        self._run([str(SCRIPT), "--add", "Single waiter", "--depends", "F1"], cwd=str(repo_a), check=True)
        self._run([str(SCRIPT), "--add", "Dual waiter", "--depends", "F1, F2"], cwd=str(repo_a), check=True)
        self._run([str(SCRIPT), "--add", "Already ready"], cwd=str(repo_a), check=True)

        # Workspace orchestrator task in orch depending on repo_a:F1, repo_b:F1
        self._run([str(SCRIPT), "--add", "Repo B step"], cwd=str(repo_b), check=True)
        self._run([str(SCRIPT), "--add", "Repo B step 2"], cwd=str(repo_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "Orch release", "--depends", "repo_a:F1, repo_b:F1, repo_b:F2"],
            cwd=str(orch_dir),
            check=True,
        )

        # First --done transitions F1 to REVIEW without unblocking F3; second --done archives F1 to DONE and unblocks local F3
        r_rev1 = self._run([str(SCRIPT), "--done", "F1", "-m", "d1"], cwd=str(repo_a), check=True)
        self.assertNotIn("Unblocked:", r_rev1.stdout)
        r_done1 = self._run([str(SCRIPT), "--done", "F1"], cwd=str(repo_a), check=True)
        self.assertIn("Unblocked: F3", r_done1.stdout)
        self.assertNotIn("F4", r_done1.stdout)
        self.assertNotIn("F5", r_done1.stdout)
        self.assertNotIn("orch:F1", r_done1.stdout)

        # Completing F2 (via two-step --done) unblocks local F4 only on the second --done
        r_rev2 = self._run([str(SCRIPT), "--done", "F2", "-m", "d2"], cwd=str(repo_a), check=True)
        self.assertNotIn("Unblocked:", r_rev2.stdout)
        r_done2 = self._run([str(SCRIPT), "--done", "F2"], cwd=str(repo_a), check=True)
        self.assertIn("Unblocked: F4", r_done2.stdout)

        # Completing F3 has no downstream dependents -> no Unblocked: line
        r_done3 = self._run([str(SCRIPT), "--done", "--archive", "F3", "-m", "d3"], cwd=str(repo_a), check=True)
        self.assertNotIn("Unblocked:", r_done3.stdout)

        # Completing repo_b:F1 inside standalone repo_b does not scan parent directories for orch
        r_done_b_local = self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "db1"], cwd=str(repo_b), check=True)
        self.assertNotIn("orch:F1", r_done_b_local.stdout)

        # Completing repo_b:F2 from orchestrator reports Unblocked: orch:F1 only when archived to DONE
        r_rev_b = self._run([str(SCRIPT), "--done", "repo_b:F2", "-m", "db2"], cwd=str(orch_dir), check=True)
        self.assertNotIn("Unblocked:", r_rev_b.stdout)
        r_done_b = self._run([str(SCRIPT), "--done", "repo_b:F2"], cwd=str(orch_dir), check=True)
        self.assertIn("Unblocked: orch:F1", r_done_b.stdout)

        # Completing via -C <orch> --done <child>:<ID> from outside <orch> reports orchestrator unblocks,
        # while -C <child> --done <ID> and -p <child> --done <ID> from <orch> stay isolated to <child>
        self._run([str(SCRIPT), "--add", "F", "Child gate 1", "--next"], cwd=str(repo_b), check=True)  # F3
        self._run([str(SCRIPT), "--add", "F", "Child gate 2", "--next"], cwd=str(repo_b), check=True)  # F4
        self._run(
            [str(SCRIPT), "--add", "F", "Orch wave 2", "--next", "--depends", "repo_b:F3"],
            cwd=str(orch_dir),
            check=True,
        )  # orch:F2
        self._run(
            [str(SCRIPT), "--add", "F", "Orch wave 3", "--next", "--depends", "repo_b:F4"],
            cwd=str(orch_dir),
            check=True,
        )  # orch:F3
        r_c_child = self._run(
            [str(SCRIPT), "-C", str(repo_b), "--done", "--archive", "F3", "-m", "isolated -C"],
            cwd=str(orch_dir),
            check=True,
        )
        self.assertNotIn("Unblocked:", r_c_child.stdout)
        self._run([str(SCRIPT), "--reopen", "repo_b:F3", "--status", "NEXT"], cwd=str(orch_dir), check=True)
        r_p_child = self._run(
            [str(SCRIPT), "-p", "repo_b", "--done", "--archive", "F3", "-m", "isolated -p"],
            cwd=str(orch_dir),
            check=True,
        )
        self.assertNotIn("Unblocked:", r_p_child.stdout)
        r_c_orch_rev = self._run(
            [str(SCRIPT), "-C", str(orch_dir), "--done", "repo_b:F4", "-m", "orch -C"],
            cwd=str(repo_a),
            check=True,
        )
        self.assertNotIn("Unblocked:", r_c_orch_rev.stdout)
        r_c_orch = self._run(
            [str(SCRIPT), "-C", str(orch_dir), "--done", "repo_b:F4"],
            cwd=str(repo_a),
            check=True,
        )
        self.assertIn("Unblocked: orch:F3", r_c_orch.stdout)

    def test_nested_orchestrators_external_alias_and_cycle_safety(self):
        mod = self.todo_md_mod
        for removed_fn in (
            "discover_projects",
            "_scan_projects",
            "discover_orchestrators_for_project",
            "_scan_orchestrators_for_project",
            "_inbound_blocker_items",
            "_rewrite_orchestrator_deps",
            "resolve_project_or_dir",
            "_resolve_todo_project_entry",
        ):
            self.assertFalse(hasattr(mod, removed_fn), f"{removed_fn} must be removed")

        ws = (self.tmp / "ws_tiers").resolve()
        home = (self.tmp / "home_tiers").resolve()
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
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            for key in ("TODO_MD_PROJECTS", "TODO_MD_WORKSPACE", "TODO_MD_CWD"):
                os.environ.pop(key, None)
            cfg = mod.read_configured_todo_projects(meta_orch, ws, include_env=False)
            self.assertEqual(
                {p.name for p in cfg},
                {"meta_orch", "todo_flow", "todo-md", "run-block", "canary"},
            )
            flow_cfg = mod.read_configured_todo_projects(todo_flow, ws, include_env=False)
            self.assertEqual(
                {p.name for p in flow_cfg},
                {"todo_flow", "todo-md", "run-block"},
            )
            self.assertEqual(mod.resolve_project_dir(meta_orch, "chrome/canary"), canary.resolve())
            self.assertEqual(mod.resolve_project_dir(meta_orch, "canary"), canary.resolve())
            with self.assertRaises(SystemExit):
                mod.resolve_project_dir(todo_flow, "chrome/canary")

            orig_flow_todo = (todo_flow / "TODO.md").read_text(encoding="utf-8")
            orig_md_todo = (child_md / "TODO.md").read_text(encoding="utf-8")
            orig_flow_cfg = (todo_flow / ".todo_projects").read_text(encoding="utf-8")
            try:
                # Unresolved <project>:<ID> references format as <project>:<ID> without leaking __missing_project__
                (todo_flow / "TODO.md").write_text(
                    "# 🎯 [NEXT] F1: Bad ref wave\n- Depends on: ghost_proj:F9\n\n- Body.\n",
                    encoding="utf-8",
                )
                r_ghost_chain = self._run([str(SCRIPT)], cwd=str(todo_flow), env=os.environ.copy())
                self.assertIn("ghost_proj:F9", r_ghost_chain.stdout)
                self.assertNotIn("__missing_project__", r_ghost_chain.stdout)
                self.assertNotIn("__missing_project__", r_ghost_chain.stderr)
                r_ghost_list = self._run([str(SCRIPT), "--list"], cwd=str(todo_flow), env=os.environ.copy(), check=True)
                self.assertIn("[blocked: ghost_proj:F9 (MISSING)]", r_ghost_list.stdout)
                self.assertNotIn("__missing_project__", r_ghost_list.stdout)
                r_ghost_nid = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(todo_flow), env=os.environ.copy())
                self.assertNotEqual(r_ghost_nid.returncode, 0)
                self.assertIn("blocked by ghost_proj:F9 (MISSING)", r_ghost_nid.stderr)
                self.assertNotIn("__missing_project__", r_ghost_nid.stderr)

                # TODO_MD_PROJECTS scoping: child repositories validated via todo --check or -C/-p do not inherit orchestrator status
                (child_md / "TODO.md").write_text(
                    "# 🎯 [NEXT] F9: Illegal cross-project dep in child\n- Depends on: run-block:F1\n\n- Body.\n",
                    encoding="utf-8",
                )
                (todo_flow / "TODO.md").write_text("# 🎯 [NEXT] F1: Clean orch task\n\n- Body.\n", encoding="utf-8")
                (todo_flow / ".todo_projects").unlink()
                env_with_projects = {**os.environ, "TODO_MD_PROJECTS": "todo_flow,todo-md,run-block"}
                r_ws_chk = self._run([str(SCRIPT), "--check"], cwd=str(todo_flow), env=env_with_projects)
                self.assertNotEqual(r_ws_chk.returncode, 0, msg=r_ws_chk.stdout)
                self.assertIn("non-orchestrator repository", r_ws_chk.stderr)
                r_c_chk = self._run([str(SCRIPT), "-C", str(child_md), "--check"], cwd=str(todo_flow), env=env_with_projects)
                self.assertNotEqual(r_c_chk.returncode, 0, msg=r_c_chk.stdout)
                self.assertIn("non-orchestrator repository", r_c_chk.stderr)
                r_p_chk = self._run([str(SCRIPT), "-p", "todo-md", "--check"], cwd=str(todo_flow), env=env_with_projects)
                self.assertNotEqual(r_p_chk.returncode, 0, msg=r_p_chk.stdout)
                self.assertIn("non-orchestrator repository", r_p_chk.stderr)
            finally:
                (todo_flow / "TODO.md").write_text(orig_flow_todo, encoding="utf-8")
                (child_md / "TODO.md").write_text(orig_md_todo, encoding="utf-8")
                (todo_flow / ".todo_projects").write_text(orig_flow_cfg, encoding="utf-8")
            with self.assertRaises(SystemExit):
                mod.resolve_project_dir(child_md, "chrome/canary")
            self.assertEqual(mod.project_label(canary.resolve(), ws), "chrome/canary")
            self.assertEqual(mod.project_label(child_md, ws), "todo-md")

    def test_orchestrator_inbound_edges_in_queue_next_id_list_and_show(self):
        ws = self.tmp / "ws_inbound"
        todo_flow = ws / "todo_flow"
        child_md = ws / "todo-md"
        for d in (todo_flow, child_md):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (todo_flow / ".todo_projects").write_text("todo_flow\ntodo-md\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "D", "Flow design prerequisite", "--next"], cwd=str(todo_flow), check=True)
        self._run([str(SCRIPT), "--add", "F", "Md downstream", "--next"], cwd=str(child_md), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Flow sequencing", "--next", "--depends", "D1 -> todo-md:F1"],
            cwd=str(todo_flow),
            check=True,
        )

        # Orchestrator parent-to-child direction guard: non-D* local task before child <project>:<ID> in '->' is rejected
        orig_flow_txt = (todo_flow / "TODO.md").read_text(encoding="utf-8")
        self._run([str(SCRIPT), "--add", "F", "Parent coordination milestone"], cwd=str(todo_flow), check=True)
        r_bad_dir = self._run(
            [str(SCRIPT), "--add", "F", "Illegal parent-to-child stage", "--depends", "F2 -> todo-md:F1"],
            cwd=str(todo_flow),
        )
        self.assertNotEqual(r_bad_dir.returncode, 0, msg=r_bad_dir.stdout)
        self.assertIn("non-D* orchestrator coordination task F2 before child task todo-md:F1", r_bad_dir.stderr)
        (todo_flow / "TODO.md").write_text(orig_flow_txt, encoding="utf-8")

        # Child child_md is 100% self-contained (no reverse child-to-orchestrator coupling)
        r_next_child = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(child_md), check=True)
        self.assertEqual(r_next_child.stdout.strip(), "F1")

        r_show_child = self._run([str(SCRIPT), "F1"], cwd=str(child_md), check=True)
        self.assertNotIn("Dependencies (blocked):", r_show_child.stdout)
        self.assertNotIn("todo_flow:D1", r_show_child.stdout)

        r_list_child = self._run([str(SCRIPT), "--list"], cwd=str(child_md), check=True)
        self.assertNotIn("blocked:", self._flat_text(r_list_child.stdout))

        # From orchestrator todo_flow, cross-project stage edges and blockers are surfaced
        r_orch_next = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(todo_flow), check=True)
        self.assertEqual(r_orch_next.stdout.strip(), "D1")

        r_orch_chain = self._run([str(SCRIPT), "-F", "todo-md:F1"], cwd=str(todo_flow), check=True)
        self.assertIn("🔒 blocked by: D1", self._flat_text(r_orch_chain.stdout))

        r_ov = self._run([str(SCRIPT), "--overview"], cwd=str(todo_flow), check=True)
        self.assertIn("## todo_flow ", r_ov.stdout)
        self.assertIn("## todo-md ", r_ov.stdout)

        mod = self.todo_md_mod
        md_tasks = [t for t in mod.collect_all_tasks(child_md) if t["file"] == "TODO.md"]
        flow_tasks = [t for t in mod.collect_all_tasks(todo_flow) if t["file"] == "TODO.md"]
        with mock.patch.object(
            mod, "collect_all_tasks", wraps=mod.collect_all_tasks
        ) as mock_collect:
            with mod.discovery_session():
                def _query_pass() -> None:
                    for t in md_tasks:
                        mod._task_dag(child_md, t)
                        mod._is_task_blocked(child_md, t)
                        mod._task_dependency_info(child_md, t)
                    for ft in flow_tasks:
                        mod._task_dag(todo_flow, ft)
                    mod.resolve_dependency_statuses(todo_flow, ["D1", "todo-md:F1"])
                    self.assertEqual(mod.resolve_top_task_id(child_md), "F1")
                    self.assertEqual(mod.resolve_top_task_id(todo_flow), "D1")
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = mod._show_tasks(
                            todo_flow,
                            ["D1", "F1", "todo-md:F1"],
                            None,
                            mod.BundleOptions(enabled=False),
                        )
                    self.assertEqual(rc, 0)

                _query_pass()
                first_collects = mock_collect.call_count
                self.assertEqual(first_collects, 2)
                _query_pass()
                _query_pass()
                self.assertEqual(mock_collect.call_count, first_collects)

            mock_collect.reset_mock()
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = mod._show_tasks(
                    todo_flow,
                    ["D1", "F1", "todo-md:F1"],
                    None,
                    mod.BundleOptions(enabled=False),
                )
            self.assertEqual(rc, 0)
            self.assertEqual(mock_collect.call_count, 2)

        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(todo_flow), check=True)
        r_orch_after = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(todo_flow), check=True)
        self.assertEqual(r_orch_after.stdout.strip(), "todo-md:F1")


    def test_compact_archive_transitive_edges_and_per_file_parse_cache(self):
        mod = self.todo_md_mod
        ws = self.tmp / "ws_compact_dag"
        orch = ws / "orch"
        child = ws / "child"
        for d in (orch, child):
            d.mkdir(parents=True)
        (orch / ".todo_projects").write_text("orch\nchild\n", encoding="utf-8")

        (child / "TODO_ARCHIVE.md").write_text(
            "- ✅ [DONE] F2: Stage two — *2026-12-18* · depends: `D1 -> F1`\n"
            "- ✅ [DONE] F1: Stage one — *2026-12-17* · depends: `D1`\n"
            "- ✅ [DONE] D1: Base design — *2026-12-16*\n"
            "- ❌ [CANCELED] B1: Dropped branch — *2026-12-15* · depends: `D1`\n",
            encoding="utf-8",
        )
        (child / "TODO.md").write_text(
            "### 🎯 [NEXT] F3: Active stage three\n\n"
            "> - **Depends on:** `F2`\n\n"
            "Ship stage three.\n\n"
            "---\n\n"
            "### ⚪ [NEW] F4: Blocked by canceled compact task\n\n"
            "> - **Depends on:** `B1`\n",
            encoding="utf-8",
        )
        (orch / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        (orch / "TODO.md").write_text(
            "### 🎯 [NEXT] F1: Workspace milestone\n\n"
            "> - **Depends on:** `child:F3`\n",
            encoding="utf-8",
        )

        self._run([str(SCRIPT), "--check"], cwd=str(child), check=True)
        self._run([str(SCRIPT), "--check"], cwd=str(orch), check=True)

        # build_dependency_dag and format_dependency_summary preserve transitive compact archive edges
        dag_full = mod.build_dependency_dag(child, child, "F3", stop_at_done=True)
        c_res = child.resolve()
        self.assertIn((c_res, "F2"), dag_full["prereqs"][(c_res, "F3")])
        self.assertIn((c_res, "F1"), dag_full["prereqs"][(c_res, "F2")])
        self.assertIn((c_res, "D1"), dag_full["prereqs"][(c_res, "F1")])
        f2_task = next(t for t in mod.collect_all_tasks(child) if t["id"] == "F2")
        self.assertEqual(
            mod.format_dependency_summary(child, str(f2_task["section"])),
            "Dependencies (ready): D1 ✅ [DONE] -> F1 ✅ [DONE]",
        )

        # build_execution_chain_dag counts all 3 transitive compact DONE nodes (D1, F1, F2)
        chain_dag = mod.build_execution_chain_dag(child, include_done=False)
        self.assertEqual(
            chain_dag["done_nodes"][(c_res, "F3")],
            {(c_res, "D1"), (c_res, "F1"), (c_res, "F2")},
        )
        r_ql = self._run([str(SCRIPT)], cwd=str(child))
        self.assertEqual(r_ql.returncode, 1, msg=r_ql.stderr)
        self.assertIn("unresolved blocker B1 (CANCELED)", r_ql.stderr)
        self.assertIn("75% · 3/4 · Chain 1 -> F3:", r_ql.stdout)
        self.assertIn("33% · 1/3 · Chain 2 -> F4:", r_ql.stdout)
        self.assertIn("🔒 blocked by: B1", self._flat_text(r_ql.stdout))

        # Within a discovery_session(), each task file is parsed via parse_tasks_in_text at most once
        with mock.patch.object(
            mod, "parse_tasks_in_text", wraps=mod.parse_tasks_in_text
        ) as spy_parse:
            with mod.discovery_session():
                mod.collect_all_tasks(child)
                mod.collect_all_tasks(orch)
                mod.build_execution_chain_dag(orch, include_done=False)
                mod.build_execution_chain_dag(orch, include_done=True)
                errs_c, _ = mod.validate_all(child)
                errs_o, _ = mod.validate_all(orch)
                self.assertEqual(errs_c, [])
                self.assertEqual(errs_o, [])
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    mod.cmd_summary(child)
                    mod.cmd_workspace_summary(orch)
            # Exactly 4 non-missing task files on disk: child/{TODO,TODO_ARCHIVE}.md + orch/{TODO,TODO_ARCHIVE}.md
            self.assertEqual(spy_parse.call_count, 4)


if __name__ == "__main__":
    unittest.main()
