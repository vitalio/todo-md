#!/usr/bin/env python3
"""Summary overview, ID legend, task card display, and next-ID resolution tests."""

from datetime import date
import os
import unittest
from unittest import mock
from tests.helpers import SCRIPT, TodoMdTestCase


class TestRender(TodoMdTestCase):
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
        self.assertIn("### 🎯 [NEXT] F3: Feature 3\n\n> - **Note:** top priority", todo_content)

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
        self.assertIn(f"### ✅ [DONE] F3: Feature 3\n\n> - **Note:** {today}, abc1234", arch_txt)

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

    def test_next_id_and_pipe_output(self):
        self._run([str(SCRIPT), "--init"], check=True)
        r_empty = self._run([str(SCRIPT), "--next-id"])
        self.assertEqual(r_empty.returncode, 1, msg=r_empty.stderr)
        self.assertIn("no active WIP, REVIEW, or NEXT task", r_empty.stderr)

        self._run([str(SCRIPT), "--add", "Next task", "--next", "-b", "Next body."], check=True)
        self._run([str(SCRIPT), "--add", "Wip task", "--status", "WIP", "-b", "Wip body."], check=True)

        for flag in ("--next-id",):
            r_tid = self._run([str(SCRIPT), flag])
            self.assertEqual(r_tid.returncode, 0, r_tid.stderr)
            self.assertEqual(r_tid.stdout.strip(), "F2")

        r_pipe = self._run([str(SCRIPT), "F1"], check=True)
        self.assertIn("### 🎯 [NEXT] F1: Next task", r_pipe.stdout)
        self.assertEqual(r_pipe.stderr, "")

        # next-id filters by readiness (skips blocked WIP/NEXT) and --prefix / --status
        nid_dir = self.tmp / "prefix_status_nid"
        nid_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(nid_dir), check=True)
        # D1 is a ready NEXT design task
        self._run([str(SCRIPT), "--add", "D", "Design spec", "--next"], cwd=str(nid_dir), check=True)
        # F1 is a NEXT feature task blocked by D1
        self._run([str(SCRIPT), "--add", "F", "Blocked work", "--next", "--depends", "D1"], cwd=str(nid_dir), check=True)
        # L1 is a NEW legislative task
        self._run([str(SCRIPT), "--add", "L", "Draft rule"], cwd=str(nid_dir), check=True)

        # Unfiltered next-id skips blocked F1 and picks the top ready NEXT task (D1)
        r_unfiltered = self._run([str(SCRIPT), "--next-id"], cwd=str(nid_dir), check=True)
        self.assertEqual(r_unfiltered.stdout.strip(), "D1")
        r_d = self._run([str(SCRIPT), "--next-id", "--prefix", "D"], cwd=str(nid_dir), check=True)
        self.assertEqual(r_d.stdout.strip(), "D1")
        r_l_new = self._run([str(SCRIPT), "--next-id", "--status=NEW"], cwd=str(nid_dir), check=True)
        self.assertEqual(r_l_new.stdout.strip(), "L1")
        # Feature task F1 is blocked by D1, so next-id --prefix F finds no readyWIP/NEXT F task
        r_f_blocked = self._run([str(SCRIPT), "--next-id", "--prefix", "F"], cwd=str(nid_dir))
        self.assertEqual(r_f_blocked.returncode, 1, msg=r_f_blocked.stderr)
        self.assertIn("no active WIP, REVIEW, or NEXT task (prefix=F)", r_f_blocked.stderr)

        # Even if blocked F1 is promoted to WIP, unfiltered next-id skips it and returns ready D1
        self._run([str(SCRIPT), "--status", "F1", "WIP"], cwd=str(nid_dir), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(nid_dir), check=True).stdout.strip(), "D1")
        r_f_wip = self._run([str(SCRIPT), "--next-id", "--prefix", "F"], cwd=str(nid_dir))
        self.assertEqual(r_f_wip.returncode, 1, msg=r_f_wip.stderr)

        # Add ready NEXT bugfix task B1 -> next-id --prefix B skips blocked WIP F1 and returns B1
        self._run([str(SCRIPT), "--add", "B", "Ready bugfix", "--next"], cwd=str(nid_dir), check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id", "--prefix", "B"], cwd=str(nid_dir), check=True).stdout.strip(),
            "B1",
        )
        # Transitioning B1 to REVIEW keeps B1 at the top of --next-id (REVIEW outranks NEXT D1)
        self._run([str(SCRIPT), "--done", "B1", "-m", "awaiting review"], cwd=str(nid_dir), check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id"], cwd=str(nid_dir), check=True).stdout.strip(),
            "B1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "REVIEW", "--next-id"], cwd=str(nid_dir), check=True).stdout.strip(),
            "B1",
        )
        self._run([str(SCRIPT), "--done", "B1"], cwd=str(nid_dir), check=True)
        # With target <ID>, next-id <ID> --prefix / --status filters actionable tasks in <ID>'s queue
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id", "F1", "--prefix", "D"], cwd=str(nid_dir), check=True).stdout.strip(),
            "D1",
        )
        r_f1_f = self._run([str(SCRIPT), "--next-id", "F1", "--prefix=F"], cwd=str(nid_dir))
        self.assertEqual(r_f1_f.returncode, 1, msg=r_f1_f.stderr)

        # Once D1 is done, F1 is unblocked and becomes the top WIP F task
        self._run([str(SCRIPT), "--done", "D1", "-m", "designed"], cwd=str(nid_dir), check=True)
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id", "--prefix", "F"], cwd=str(nid_dir), check=True).stdout.strip(),
            "F1",
        )
        self.assertEqual(
            self._run([str(SCRIPT), "--next-id", "F1", "--prefix=F", "--status=WIP"], cwd=str(nid_dir), check=True).stdout.strip(),
            "F1",
        )

        # Invalid next-id options rejected
        for bad_args in (
            ["--next-id", "--prefix"],
            ["--next-id", "--prefix="],
            ["--next-id", "--prefix", "AB"],
            ["--next-id", "--status"],
            ["--next-id", "--status=DONE"],
            ["--next-id", "--role", "work"],
            ["--next-id", "--unknown"],
            ["--next-id", "F1", "B1"],
        ):
            with self.subTest(bad_args=bad_args):
                r_bad = self._run([str(SCRIPT), *bad_args], cwd=str(nid_dir))
                self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stderr)

    def test_next_id_matches_ready_chain_ranking_across_standalone_orchestrator_and_workspace(self):
        ws = self.tmp / "ws_ready_rank"
        orch = ws / "orch"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        for d in (orch, proj_a, proj_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)

        # In proj_a: F1 is at the top of TODO.md (standalone NEXT), while F2 (NEXT) unblocks F3 & F4
        self._run([str(SCRIPT), "--add", "F", "Standalone top-of-file task", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain foundation task", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Downstream one", "--next", "--depends", "F2"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Downstream two", "--next", "--depends", "F3"], cwd=str(proj_a), check=True)

        # Even though F1 appears above F2 in TODO.md, F2 advances Chain 1 (unblocks 2 tasks) so todo -r -l 1 and next-id pick F2
        r_ready_a = self._run([str(SCRIPT), "-r", "-n", "1"], cwd=str(proj_a), check=True)
        self.assertEqual(self._row_refs(r_ready_a.stdout), ["F2"])
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(proj_a), check=True).stdout.strip(), "F2")
        self.assertEqual(self.todo_md_mod.resolve_top_task_id(proj_a), "F2")

        # Adding a ready NEXT bugfix B1 that unblocks F4 makes B1 part of Chain 1 and ranks B1 #1 in both todo -r -l 1 and next-id
        self._run([str(SCRIPT), "--add", "B", "Critical bugfix", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--edit", "F3", "--depends", "F2, B1"], cwd=str(proj_a), check=True)
        r_ready_b = self._run([str(SCRIPT), "-r", "-n", "1"], cwd=str(proj_a), check=True)
        self.assertEqual(self._row_refs(r_ready_b.stdout), ["B1"])
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(proj_a), check=True).stdout.strip(), "B1")
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "--prefix", "F"], cwd=str(proj_a), check=True).stdout.strip(), "F2")

        # Configure orchestrator spanning proj_a and proj_b; proj_b has a ready WIP finale task F2 (after DONE F1)
        (orch / ".todo_projects").write_text("orch\nproj_a\nproj_b\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "F", "Completed prereq"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--add", "F", "Ready finale in proj_b", "--status", "WIP", "--depends", "F1"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--add", "F", "Orch goal", "--next", "--depends", "proj_a:F4, proj_b:F2"], cwd=str(orch), check=True)

        # In orchestrator, todo -r -l 1 and todo next-id both pick proj_b:F2
        r_orch_r = self._run([str(SCRIPT), "-r", "-n", "1"], cwd=str(orch), check=True)
        self.assertEqual(self._row_refs(r_orch_r.stdout), ["proj_b:F2"])
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True).stdout.strip(), "proj_b:F2")
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "--status", "NEXT"], cwd=str(orch), check=True).stdout.strip(), "proj_a:B1")
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1", "--status", "NEXT"], cwd=str(orch), check=True).stdout.strip(), "proj_a:B1")
        self.assertEqual(self._run([str(SCRIPT), "--next-id", "F1", "--status", "NEXT", "--prefix", "F"], cwd=str(orch), check=True).stdout.strip(), "proj_a:F2")

    def test_next_id_next_last_id_last_and_bundle_composition(self):
        ws = self.tmp / "ws_next_id"
        orch = ws / "todo-flow"
        child_md = ws / "todo-md"
        child_rb = ws / "run-block"
        for d in (orch, child_md, child_rb):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (orch / ".todo_projects").write_text("todo-flow\ntodo-md\nrun-block\n", encoding="utf-8")

        self._run([str(SCRIPT), "--add", "F", "Child feature in todo-md", "--next"], cwd=str(child_md), check=True)
        self._run([str(SCRIPT), "--add", "B", "Child bugfix in run-block", "--next"], cwd=str(child_rb), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Orch wave", "--next", "--depends", "todo-md:F1, run-block:B1"],
            cwd=str(orch),
            check=True,
        )

        # In orchestrator, todo --next-id picks #1 ready task (run-block:B1), and --next prints its full card
        r_orch_nid = self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True)
        self.assertEqual(r_orch_nid.stdout.strip(), "run-block:B1")
        r_orch_next = self._run([str(SCRIPT), "--next"], cwd=str(orch), check=True)
        self.assertIn("Task: B1", r_orch_next.stdout)
        self.assertIn("Child bugfix in run-block", r_orch_next.stdout)

        # Project filter on --next-id and --next: `todo todo-md --next-id`
        r_proj_nid = self._run([str(SCRIPT), "todo-md", "--next-id"], cwd=str(orch), check=True)
        self.assertEqual(r_proj_nid.stdout.strip(), "todo-md:F1")
        r_proj_next = self._run([str(SCRIPT), "todo-md", "--next"], cwd=str(orch), check=True)
        self.assertIn("Task: F1", r_proj_next.stdout)
        self.assertIn("Child feature in todo-md", r_proj_next.stdout)

        # --prefix F in orchestrator selects todo-md:F1
        r_orch_f = self._run([str(SCRIPT), "--next-id", "--prefix", "F"], cwd=str(orch), check=True)
        self.assertEqual(r_orch_f.stdout.strip(), "todo-md:F1")

        # Target queue scoping in orchestrator ranks ready tasks in F1's queue (run-block:B1 before todo-md:F1)
        r_q_nid = self._run([str(SCRIPT), "--next-id", "F1"], cwd=str(orch), check=True)
        self.assertEqual(r_q_nid.stdout.strip(), "run-block:B1")
        r_q_nid_f = self._run([str(SCRIPT), "F1", "--prefix", "F", "--next-id"], cwd=str(orch), check=True)
        self.assertEqual(r_q_nid_f.stdout.strip(), "todo-md:F1")

        # Bundle emission works out of the box with $(todo --next-id) output or `todo --next -B`
        r_bundle = self._run([str(SCRIPT), "-B", r_orch_nid.stdout.strip()], cwd=str(orch), check=True)
        self.assertIn("Bundle-Protocol: 1", r_bundle.stdout)
        self.assertIn("Task: B1", r_bundle.stdout)
        self.assertIn(f"Bundle-Workdir: {child_rb.resolve()}", r_bundle.stdout)
        self.assertIn(f"Dir: {child_rb.resolve()}", r_bundle.stdout)
        self.assertNotIn("\nWorkdir:", r_bundle.stdout)

        # First --done transitions child task to REVIEW -> stays at head of --next-id and blocks downstream until second --done archives it to DONE!
        self._run([str(SCRIPT), "--done", "run-block:B1", "-m", "fixed"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True).stdout.strip(), "run-block:B1")
        self.assertEqual(self._run([str(SCRIPT), "REVIEW", "--next-id"], cwd=str(orch), check=True).stdout.strip(), "run-block:B1")
        self.assertEqual(self._run([str(SCRIPT), "run-block", "REVIEW", "--last-id"], cwd=str(orch), check=True).stdout.strip(), "B1")
        self._run([str(SCRIPT), "--done", "run-block:B1"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True).stdout.strip(), "todo-md:F1")
        self.assertEqual(self._run([str(SCRIPT), "run-block", "DONE", "--last-id"], cwd=str(orch), check=True).stdout.strip(), "B1")
        self._run([str(SCRIPT), "--done", "todo-md:F1", "-m", "shipped"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True).stdout.strip(), "todo-md:F1")
        self._run([str(SCRIPT), "--done", "todo-md:F1"], cwd=str(orch), check=True)
        self.assertEqual(self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True).stdout.strip(), "F1")

        # Configured .todo_projects spans projects automatically from orchestrator while -C <child> stays isolated
        self._run([str(SCRIPT), "--add", "B", "Urgent workspace bug", "--status", "WIP"], cwd=str(child_md), check=True)
        r_ws_nid = self._run([str(SCRIPT), "--next-id"], cwd=str(orch), check=True)
        self.assertEqual(r_ws_nid.stdout.strip(), "todo-md:B1")
        self.assertEqual(self._run([str(SCRIPT), "WIP", "--last-id"], cwd=str(orch), check=True).stdout.strip(), "todo-md:B1")
        self.assertEqual(self._run([str(SCRIPT), "WIP", "--last-id"], cwd=str(child_md), check=True).stdout.strip(), "B1")

        env_proj = {**os.environ, "TODO_MD_PROJECTS": "todo-flow,todo-md,run-block"}
        r_c_child = self._run([str(SCRIPT), "-C", str(child_rb), "--next-id"], cwd=str(orch), env=env_proj)
        self.assertNotEqual(r_c_child.returncode, 0, msg=r_c_child.stdout)
        self.assertIn("no active WIP, REVIEW, or NEXT task", r_c_child.stderr)

    def test_v2_overview_collapsed_prose_previews_dividers_and_cross_project_headings(self):
        ws = self.tmp / "ws_v2_render"
        orch = ws / "orch"
        child = ws / "api"
        for d in (orch, child):
            d.mkdir(parents=True)
            (d / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        (orch / ".todo_projects").write_text("orch\napi\n", encoding="utf-8")

        (orch / "TODO.md").write_text(
            "### 🔵 [WIP] F1: Active orchestrator card\n"
            "> - **Note:** in flight\n"
            "\n"
            "Expanded line 1.\n"
            "Expanded line 2.\n"
            "\n"
            "---\n"
            "\n"
            "### ⚪ [NEW] F2: Collapsed v2 card\n"
            "> - **Note:** scoped backlog\n"
            "> - **Depends on:** `api:F1`\n"
            "\n"
            "First prose preview line.\n"
            "\n"
            "#### Hidden Subheading\n"
            "\n"
            "- Hidden bullet.\n"
            "\n"
            "---\n"
            "\n"
            "### ⏸️ [HOLD] F3: Metadata-only held card\n"
            "> - **Note:** waiting on upstream\n"
            "> - **Depends on:** `F1`\n",
            encoding="utf-8",
        )
        (child / "TODO.md").write_text(
            "### 🎯 `[NEXT]` F1: Child v2 ready card\n"
            "> - **Note:** api milestone\n"
            "\n"
            "Child prose body.\n"
            "\n"
            "---\n"
            "\n"
            "# ⚪ [NEW] F2: Child legacy v1 card — *v1 note*\n"
            "- Depends on: F1\n"
            "\n"
            "- Legacy first prose bullet.\n"
            "- Legacy second prose bullet.\n",
            encoding="utf-8",
        )

        # Single-project collapsed --overview (`todo orch --overview`) renders heading + metadata + first prose line + hint + --- separators
        r_ov = self._run([str(SCRIPT), "orch", "--overview"], cwd=str(orch), check=True)
        self.assertIn("Expanded line 2.", r_ov.stdout)
        self.assertIn(
            "### ⚪ [NEW] F2: Collapsed v2 card\n"
            "> - **Note:** scoped backlog\n"
            "> - **Depends on:** `api:F1`\n\n"
            "First prose preview line.\n"
            "*(+2 more lines — run `todo F2` to view full task)*\n"
            "Dependencies (blocked): api:F1 🎯 [NEXT]",
            r_ov.stdout,
        )
        self.assertNotIn("Hidden Subheading", r_ov.stdout)
        self.assertIn(
            "### ⏸️ [HOLD] F3: Metadata-only held card\n"
            "> - **Note:** waiting on upstream\n"
            "> - **Depends on:** `F1`\n"
            "Dependencies (blocked): F1 🔵 [WIP]",
            r_ov.stdout,
        )
        self.assertIn("\n\n---\n\n### ⚪ [NEW] F2:", r_ov.stdout)
        self.assertIn("\n\n---\n\n### ⏸️ [HOLD] F3:", r_ov.stdout)
        self.assertNotIn("---\n\n---", r_ov.stdout)

        # Child collapsed --overview skips legacy '- Depends on:' and previews '- Legacy first prose bullet.'
        r_child_ov = self._run([str(SCRIPT), "--overview"], cwd=str(child), check=True)
        self.assertIn(
            "# ⚪ [NEW] F2: Child legacy v1 card — *v1 note*\n\n"
            "- Legacy first prose bullet.\n"
            "*(+1 more line — run `todo F2` to view full task)*\n"
            "Dependencies (blocked): F1 🎯 [NEXT]",
            r_child_ov.stdout,
        )
        self.assertNotIn("- Depends on: F1", r_child_ov.stdout)

        # Workspace --overview and --list --full inject <project>:<ID> on both ### and # headings
        r_ws_ov = self._run([str(SCRIPT), "--overview"], cwd=str(orch), check=True)
        self.assertIn("### 🔵 [WIP] orch:F1: Active orchestrator card", r_ws_ov.stdout)
        self.assertIn("### 🎯 `[NEXT]` api:F1: Child v2 ready card", r_ws_ov.stdout)
        self.assertIn("# ⚪ [NEW] api:F2: Child legacy v1 card — *v1 note*", r_ws_ov.stdout)
        self.assertIn("run `todo api:F2` to view full task", r_ws_ov.stdout)

        r_ws_l_full = self._run([str(SCRIPT), "--list", "--full"], cwd=str(orch), check=True)
        self.assertIn("### 🎯 `[NEXT]` api:F1: Child v2 ready card", r_ws_l_full.stdout)
        self.assertIn("# ⚪ [NEW] api:F2: Child legacy v1 card — *v1 note*", r_ws_l_full.stdout)

        # cmd_show emits clean Title: header without note and without trailing --- divider
        r_show_v2 = self._run([str(SCRIPT), "F2"], cwd=str(orch), check=True)
        self.assertIn("Title: Collapsed v2 card\n", r_show_v2.stdout)
        self.assertNotIn("scoped backlog", r_show_v2.stdout.partition("\n\n")[0])
        self.assertNotIn("\n---", r_show_v2.stdout)

        r_show_v1 = self._run([str(SCRIPT), "api:F2"], cwd=str(orch), check=True)
        self.assertIn("Title: Child legacy v1 card\n", r_show_v1.stdout)


    def test_compact_archive_card_and_targeted_summary_git_body_hydration(self):
        mod = self.todo_md_mod
        ws = self.tmp / "ws_git_hydrate"
        orch = ws / "orch"
        api = ws / "api"
        for d in (orch, api):
            d.mkdir(parents=True)
        (orch / ".todo_projects").write_text("orch\napi\n", encoding="utf-8")
        (orch / "TODO.md").write_text("### 🎯 [NEXT] F1: Orchestrator head\n\nBody.\n", encoding="utf-8")
        (orch / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")

        self._run_subprocess(["git", "init"], cwd=str(api), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(api), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(api), check=True)

        (api / "TODO.md").write_text("### 🎯 [NEXT] F4: Active api task\n\nActive body.\n", encoding="utf-8")
        (api / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F2: Historical beta feature\n\n"
            "> - **Note:** 2026-12-17, sha222\n\n"
            "Historical beta paragraph.\n\n"
            "#### Details\n\n"
            "- Beta detail bullet.\n\n"
            "---\n\n"
            "### ✅ [DONE] F1: Historical alpha feature\n\n"
            "> - **Depends on:** `D1`\n"
            "> - **Note:** 2026-12-16, sha111\n\n"
            "Historical alpha line 1.\n"
            "Historical alpha line 2.\n\n"
            "---\n\n"
            "### ✅ [DONE] D1: Foundation design\n\n"
            "> - **Note:** 2026-12-15, sha000\n\n"
            "Design body text.\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(api), check=True)
        self._run_subprocess(["git", "commit", "-m", "Commit full archive cards"], cwd=str(api), check=True)

        # Commit 2: compact F2, F1, D1 and add full card F3 in HEAD
        (api / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F3: Head archived card\n\n"
            "> - **Note:** 2026-12-18, sha333\n\n"
            "Recovered directly from HEAD.\n\n"
            "---\n\n"
            "- ✅ [DONE] F2: Historical beta feature — *2026-12-17, sha222*\n"
            "- ✅ [DONE] F1: Historical alpha feature — *2026-12-16, sha111* · depends: `D1`\n"
            "- ✅ [DONE] D1: Foundation design — *2026-12-15, sha000*\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "add", "TODO_ARCHIVE.md"], cwd=str(api), check=True)
        self._run_subprocess(["git", "commit", "-m", "Compact older archive entries"], cwd=str(api), check=True)

        # Uncommitted working-tree compaction of F3 (body still in HEAD)
        (api / "TODO_ARCHIVE.md").write_text(
            "- ✅ [DONE] F3: Head archived card — *2026-12-18, sha333*\n"
            "- ✅ [DONE] F2: Historical beta feature — *2026-12-17, sha222*\n"
            "- ✅ [DONE] F1: Historical alpha feature — *2026-12-16, sha111* · depends: `D1`\n"
            "- ✅ [DONE] D1: Foundation design — *2026-12-15, sha000*\n",
            encoding="utf-8",
        )

        # 1. Bare <ID>, --show <ID>..., cross-project <project>:<ID>, and -s search hydrate from Git
        for args, workdir in (
            (["F1"], api),
            (["--show", "F1"], api),
            (["api:F1"], orch),
            (["F1", "-s", "alpha line 2"], api),
        ):
            with self.subTest(args=args):
                r_card = self._run([str(SCRIPT), *args], cwd=str(workdir), check=True)
                self.assertIn("Task: F1", r_card.stdout)
                self.assertIn("Status: DONE", r_card.stdout)
                self.assertIn("### ✅ [DONE] F1: Historical alpha feature", r_card.stdout)
                self.assertIn("> - **Depends on:** `D1`", r_card.stdout)
                self.assertIn("Historical alpha line 2.", r_card.stdout)
                self.assertIn("Dependencies (ready): D1 ✅ [DONE]", r_card.stdout)

        r_head_card = self._run([str(SCRIPT), "F3"], cwd=str(api), check=True)
        self.assertIn("Recovered directly from HEAD.", r_head_card.stdout)

        # 2. Multi-ID Git body lookup inside discovery_session() parses each Git snapshot at most once
        with mock.patch.object(
            mod, "parse_tasks_in_text", wraps=mod.parse_tasks_in_text
        ) as spy_parse:
            with mod.discovery_session():
                self.assertIn("Recovered directly from HEAD.", mod.recover_archived_task_body_from_git(api, "F3"))
                self.assertIn("Historical alpha line 2.", mod.recover_archived_task_body_from_git(api, "F1"))
                self.assertIn("Beta detail bullet.", mod.recover_archived_task_body_from_git(api, "F2"))
                self.assertIn("Design body text.", mod.recover_archived_task_body_from_git(api, "D1"))
                # Repeated lookup hits per-ID recovered cache directly
                self.assertIn("Historical alpha line 1.", mod.recover_archived_task_body_from_git(api, "F1"))
            # 1 parse for HEAD:./TODO_ARCHIVE.md + 1 parse for HEAD^:./TODO_ARCHIVE.md = 2 total
            self.assertEqual(spy_parse.call_count, 2)

        # 3. Targeted --archive --full <ID>... and --all --full <ID>... hydrate bodies,
        #    while untargeted --archive --full / --all --overview do not query Git
        r_arch_full_id = self._run([str(SCRIPT), "--archive", "--full", "F1"], cwd=str(api), check=True)
        self.assertIn("Historical alpha line 2.", r_arch_full_id.stdout)
        self.assertIn("Dependencies (ready): D1 ✅ [DONE]", r_arch_full_id.stdout)

        r_all_full_ids = self._run([str(SCRIPT), "--all", "--full", "F1", "F2"], cwd=str(api), check=True)
        self.assertIn("Historical alpha line 2.", r_all_full_ids.stdout)
        self.assertIn("Beta detail bullet.", r_all_full_ids.stdout)

        r_ws_arch_id = self._run([str(SCRIPT), "--archive", "--full", "api:F1"], cwd=str(orch), check=True)
        self.assertIn("### ✅ [DONE] api:F1: Historical alpha feature", r_ws_arch_id.stdout)
        self.assertIn("Historical alpha line 2.", r_ws_arch_id.stdout)

        r_ws_all_id = self._run([str(SCRIPT), "--all", "--full", "api:F2"], cwd=str(orch), check=True)
        self.assertIn("### ✅ [DONE] api:F2: Historical beta feature", r_ws_all_id.stdout)
        self.assertIn("Beta detail bullet.", r_ws_all_id.stdout)

        # 4. Targeted <ID>... with -s <body_query> hydrates before search filtering across --full, --overview, --list, and -B
        for search_args, workdir in (
            (["--full", "F1", "-s", "alpha line 2"], api),
            (["--archive", "--full", "F1", "-s", "alpha line 2"], api),
            (["--all", "--full", "F1", "-s", "alpha line 2"], api),
            (["--archive", "--overview", "F1", "-s", "alpha line 2"], api),
            (["--all", "--overview", "F1", "-s", "alpha line 2"], api),
            (["--archive", "--full", "api:F1", "-s", "alpha line 2"], orch),
            (["--archive", "--overview", "api:F1", "-s", "alpha line 2"], orch),
            (["--full", "F1", "-B", "-s", "alpha line 2"], api),
            (["-l", "--archive", "--full", "F1", "-s", "alpha line 2"], api),
        ):
            with self.subTest(search_args=search_args):
                r_hit = self._run([str(SCRIPT), *search_args], cwd=str(workdir), check=True)
                self.assertIn("Historical alpha line 2.", r_hit.stdout)

        # Quest-Log --all targeted <ID>... search variants (-F, -t, -B, cross-project) hydrate from Git
        for ql_args, workdir in (
            (["--all", "F1", "-s", "alpha line 2"], api),
            (["--all", "-F", "F1", "-s", "alpha line 2"], api),
            (["--all", "-t", "F1", "-s", "alpha line 2"], api),
            (["--all", "-F", "-t", "F1", "-s", "alpha line 2"], api),
            (["--all", "F1", "-B", "-s", "alpha line 2"], api),
            (["--all", "-F", "F1", "-B", "-s", "alpha line 2"], api),
            (["--all", "api:F1", "-s", "alpha line 2"], orch),
            (["--all", "-F", "api:F1", "-s", "alpha line 2"], orch),
        ):
            with self.subTest(ql_args=ql_args):
                r_ql = self._run([str(SCRIPT), *ql_args], cwd=str(workdir), check=True)
                self.assertIn("Historical alpha feature", r_ql.stdout)

        for miss_args in (
            ["--full", "F1", "-s", "nonexistent_body_phrase"],
            ["--archive", "--full", "F1", "-s", "nonexistent_body_phrase"],
            ["--archive", "--overview", "F1", "-s", "nonexistent_body_phrase"],
            ["--all", "F1", "-s", "nonexistent_body_phrase"],
            ["--all", "-F", "F1", "-s", "nonexistent_body_phrase"],
            ["--all", "-t", "F1", "-s", "nonexistent_body_phrase"],
            ["--all", "F1", "-s", "Recovered directly from HEAD"],
            ["--all", "-F", "F1", "-s", "Recovered directly from HEAD"],
        ):
            with self.subTest(miss_args=miss_args):
                r_miss = self._run([str(SCRIPT), *miss_args], cwd=str(api))
                self.assertEqual(r_miss.returncode, 1)
                self.assertIn("no tasks match", r_miss.stderr)

        # Compact escaped note (TODO\*.md) matches unescaped regex query (-s 'TODO\*\.md') across CLI views
        (api / "TODO_ARCHIVE.md").write_text(
            (api / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
            + r"- ✅ [DONE] D2: Escaped note search — *2026-12-14, sync TODO\*.md & D\*/L\**" + "\n",
            encoding="utf-8",
        )
        for note_args in (
            ["--archive", "-s", r"TODO\*\.md"],
            ["--all", "--overview", "-s", r"D\*/L\*"],
        ):
            with self.subTest(note_args=note_args):
                r_note = self._run([str(SCRIPT), *note_args], cwd=str(api), check=True)
                self.assertIn("D2", r_note.stdout)

        with mock.patch.object(
            mod,
            "recover_archived_task_body_from_git",
            wraps=mod.recover_archived_task_body_from_git,
        ) as spy_recover:
            self._run([str(SCRIPT), "--archive", "--full"], cwd=str(api), check=True)
            self._run([str(SCRIPT), "--all", "--overview"], cwd=str(api), check=True)
            self._run([str(SCRIPT), "--archive", "--full"], cwd=str(orch), check=True)
            self._run([str(SCRIPT), "--all", "-s", "Historical alpha"], cwd=str(api), check=True)
            self.assertEqual(spy_recover.call_count, 0)


if __name__ == "__main__":
    unittest.main()
