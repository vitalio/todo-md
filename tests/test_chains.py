#!/usr/bin/env python3
"""Execution chain planning, critical-path ranking, milestone trees, and parallel lane tests."""

import os
from pathlib import Path
import unittest
from unittest import mock
from tests.helpers import SCRIPT, TodoMdTestCase


class TestChains(TodoMdTestCase):
    def test_chain_critical_path_ranking_ready_filter_and_standalone_grouping(self):
        ws = self.tmp / "ws_rank"
        proj = ws / "proj"
        proj.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)

        # Standalone tasks only -> no false '->' arrows in Chain: header
        self._run([str(SCRIPT), "--add", "Solo A"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Solo B"], cwd=str(proj), check=True)
        r_solo = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj), check=True)
        self.assertIn("Standalone tasks:", r_solo.stdout)
        self.assertNotIn("Chain:", r_solo.stdout)
        self.assertNotIn("F1 -> F2", r_solo.stdout)

        # Add a medium chain F3 -> F4 (F3 unblocks 1) and a deep chain F5 -> F6 -> F7 (F5 unblocks 2)
        self._run([str(SCRIPT), "--add", "Med root"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Med leaf", "--depends", "F3"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Deep root"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Deep mid", "--depends", "F5"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Deep leaf", "--depends", "F6"], cwd=str(proj), check=True)

        r_chain = self._run([str(SCRIPT), "--numbered=right"], cwd=str(proj), check=True)
        out = r_chain.stdout
        # Deep chain (3 total tasks) ranks before medium chain (2 total tasks), both before Standalone tasks
        self.assertIn("0% · 0/3 · Chain 1 -> F7: Deep leaf:", out)
        self.assertIn("0% · 0/2 · Chain 2 -> F4: Med leaf:", out)
        self.assertIn("Standalone tasks:", out)
        self.assertLess(
            out.index("0% · 0/3 · Chain 1 -> F7: Deep leaf:"),
            out.index("0% · 0/2 · Chain 2 -> F4: Med leaf:"),
        )
        self.assertLess(out.index("1 F5"), out.index("4 F3"))
        self.assertLess(
            out.index("0% · 0/2 · Chain 2 -> F4: Med leaf:"),
            out.index("Standalone tasks:"),
        )
        self.assertNotIn("F7 -> F3", out)
        self.assertNotIn("F4 -> F1", out)
        self.assertNotIn("F1 -> F2", out)
        self.assertIn("🟢 ready · 🔓 unblocks: 2", out)
        self.assertIn("🟢 ready · 🔓 unblocks: 1", out)

        # --ready filters to ready tasks only, ranks highest-leverage ready tasks first,
        # and shows unified RPG stat tags (omitting the tag on zero-stat standalone tasks)
        r_ready = self._run([str(SCRIPT), "--numbered=right", "--ready"], cwd=str(proj), check=True)
        r_out = r_ready.stdout
        self.assertIn("Ready tasks:", r_out)
        ready_rows = self._table_rows(r_out)
        self.assertEqual(sorted(ready_rows), ["1.", "2.", "3.", "4."], msg=r_out)
        self.assertIn("F5", ready_rows["1."])
        self.assertIn("🟢 ready: +1 · 🔓 unblocks: 2", ready_rows["1."])
        self.assertNotIn("F7", r_out)
        self.assertIn("F3", ready_rows["2."])
        self.assertIn("🟢 ready: +1 · 🔓 unblocks: 1", ready_rows["2."])
        self.assertIn("F1", ready_rows["3."])
        self.assertTrue(ready_rows["3."].endswith("Solo A"), msg=ready_rows["3."])
        self.assertNotIn("unblocks", ready_rows["3."])
        self.assertIn("F2", ready_rows["4."])
        self.assertTrue(ready_rows["4."].endswith("Solo B"), msg=ready_rows["4."])
        self.assertNotIn("unblocks", ready_rows["4."])

    def test_ready_quest_momentum_continues_after_done(self):
        proj = self.tmp / "ready_momentum"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        env = {**os.environ, "COLUMNS": "160"}
        self._run([str(SCRIPT), "--add", "Finished root", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Continuation", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Wide root", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Wide a", "--next", "--depends", "F3"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Wide b", "--next", "--depends", "F3"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "After continuation", "--next", "--depends", "F2"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F1"], cwd=str(proj), check=True)

        r_ready = self._run([str(SCRIPT), "-r", "--numbered=right"], cwd=str(proj), env=env, check=True)
        rows = {k: v for k, v in self._table_rows(r_ready.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(rows), ["1.", "2."], msg=r_ready.stdout)
        # F2 continues the branch of the task that was just completed, ahead of the wider F3 chain set
        self.assertIn("F2", rows["1."])
        self.assertIn("⚡ STAGE · 🔥 COMBO · 🟢 ready: +1 · 🔓 unblocks: 1", rows["1."])
        self.assertIn("F3", rows["2."])
        self.assertIn("⛓️ chain: 2 · 🟢 ready: +2 · 🔓 unblocks: 2", rows["2."])

    def test_chain_ready_downstream_targets(self):
        ws = self.tmp / "ws_ready_downstream"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        # Root D1 (design) unblocks 4 immediate dependents:
        # F1 (NEW, unblocks 0), F2 (NEXT, unblocks 1 -> F5), F3 (WIP, unblocks 0), F4 (NEW, unblocks 0)
        # Expected rank order of immediate dependents: F3 (WIP) -> F2 (NEXT) -> F1 (NEW) -> F4 (NEW)
        self._run([str(SCRIPT), "--add", "D", "Root design", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Low leaf", "--depends", "D1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Next mid", "--next", "--depends", "D1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Active branch", "--status", "WIP", "--depends", "D1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Fourth branch", "--depends", "D1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Transitive leaf", "--depends", "F2"], cwd=str(proj_a), check=True)

        # Standalone task with a held dependent (excluded by default, included with --include-hold)
        self._run([str(SCRIPT), "--add", "B", "Ready bugfix", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Held child", "--status", "HOLD", "--depends", "B1"], cwd=str(proj_a), check=True)

        # Cross-project dependent in proj_b
        (proj_b / "TODO.md").write_text(
            "# ⚪ [NEW] F1: Cross repo child\n\n- Depends on: proj_a:B1\n",
            encoding="utf-8",
        )

        r_local = self._run(
            [str(SCRIPT), "--numbered=right", "--ready"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        rows = {k: v for k, v in self._table_rows(r_local.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(rows), ["1.", "2."], msg=r_local.stdout)
        # D1 has 5 active downstream tasks (F3, F2, F1, F4, F5), 4 immediate ready dependents,
        # and sits in 4 root chains (F1, F3, F4, F5), so it ranks ahead of standalone B1
        self.assertIn("D1", rows["1."])
        self.assertIn("⛓️ chain: 4 · 🟢 ready: +4 · 🔓 unblocks: 5", rows["1."])
        # B1's only local dependent is HOLD, so without --include-hold it has zero stats
        self.assertIn("B1", rows["2."])
        self.assertTrue(rows["2."].endswith("Ready bugfix"), msg=rows["2."])
        self.assertNotIn("unblocks", rows["2."])

        # --prefix D --ready keeps downstream unblock stats visible on D1
        r_pref = self._run(
            [str(SCRIPT), "--numbered=right", "--ready", "--prefix", "D"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        pref_rows = {k: v for k, v in self._table_rows(r_pref.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(pref_rows), ["1."], msg=r_pref.stdout)
        self.assertIn("⛓️ chain: 4 · 🟢 ready: +4 · 🔓 unblocks: 5", pref_rows["1."])

        # --include-hold includes the held dependent in --ready downstream stats (B1 chain ranks 1st as bug chain)
        r_hold = self._run(
            [str(SCRIPT), "--numbered=right", "--ready", "--include-hold"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        hold_rows = {k: v for k, v in self._table_rows(r_hold.stdout).items() if k.endswith(".")}
        self.assertIn("B1", hold_rows["1."])
        self.assertIn("🟢 ready: +1 · 🔓 unblocks: 1", hold_rows["1."])

        # Workspace orchestrator --ready includes cross-project downstream unblock stats (B1 chain ranks 1st as bug chain)
        (proj_b / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        (ws / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        r_ws = self._run(
            [str(SCRIPT), "--numbered=right", "--ready"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        ws_rows = {k: v for k, v in self._table_rows(r_ws.stdout).items() if k.endswith(".")}
        self.assertIn("proj_a:B1", ws_rows["1."])
        self.assertIn("🟢 ready: +1 · 🔓 unblocks: 1", ws_rows["1."])
        self.assertIn("proj_a:D1", ws_rows["2."])
        self.assertIn("⛓️ chain: 4 · 🟢 ready: +4 · 🔓 unblocks: 5", ws_rows["2."])

    def test_chain_finales_section_ranking_and_after_tags(self):
        ws = self.tmp / "ws_finales"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        # Complete 4 prerequisites in proj_a: D1, F1, F2, F3
        self._run([str(SCRIPT), "--add", "D", "Design base"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Step 1"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Step 2"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Step 3"], cwd=str(proj_a), check=True)
        for tid in ("D1", "F1", "F2", "F3"):
            self._run([str(SCRIPT), "--done", "--archive", tid, "-m", "done"], cwd=str(proj_a), check=True)

        # Active multi-node chain in NEXT tier: F4 (NEXT, unblocks 1) -> F5 (NEW, work)
        self._run([str(SCRIPT), "--add", "F", "Chain root", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain leaf", "--next", "--depends", "F4"], cwd=str(proj_a), check=True)

        # Standalone task in NEXT tier (no deps ever): B1
        self._run([str(SCRIPT), "--add", "B", "Standalone next", "--next"], cwd=str(proj_a), check=True)

        # Chain finale in NEXT tier with >3 DONE prerequisites: F6 (depends on D1, F1 -> F2 -> F3)
        self._run(
            [str(SCRIPT), "--add", "F", "Finale next", "--next", "--depends", "D1, F1 -> F2 -> F3"],
            cwd=str(proj_a),
            check=True,
        )

        # NEW leaf with DONE prerequisite: F7 (depends on D1)
        # Not a ready WIP/REVIEW/NEXT finale; placed after top finales in numbered Chain 1..N
        self._run(
            [str(SCRIPT), "--add", "F", "Plan after done", "--depends", "D1"],
            cwd=str(proj_a),
            check=True,
        )

        # Active chain in NEW tier (work): F8 (unblocks 1) -> F9
        self._run([str(SCRIPT), "--add", "F", "New chain root", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "New chain leaf", "--next", "--depends", "F8"], cwd=str(proj_a), check=True)

        # Two NEXT finales to verify done_count ranking (longer completed chain ranks above 2-task chain):
        # F10 depends on D1 (1 done), F11 depends on D1, F1, F2 (3 done) -> F11 ranks before F10:
        self._run(
            [str(SCRIPT), "--add", "F", "Short work finale", "--next", "--depends", "D1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Long work finale", "--next", "--depends", "D1, F1, F2"],
            cwd=str(proj_a),
            check=True,
        )

        # Cross-project finale in proj_b depending on proj_a:F3
        (proj_b / "TODO.md").write_text(
            "# 🎯 [NEXT] F1: Cross finale\n\n- Depends on: proj_a:F3\n",
            encoding="utf-8",
        )

        # 1. Default chain: work chain finales render as top-ranked Chain 1..3 entries before open multi-task chains and plan chains
        r_chain = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        out = r_chain.stdout
        c1_hdr = "80% · 4/5 · Chain 1 -> F6: Finale next:"
        c2_hdr = "75% · 3/4 · Chain 2 -> F11: Long work finale:"
        c3_hdr = "50% · 1/2 · Chain 3 -> F10: Short work finale:"
        c4_hdr = "0% · 0/2 · Chain 4 -> F5: Chain leaf:"
        c5_hdr = "0% · 0/2 · Chain 5 -> F9: New chain leaf:"
        c6_hdr = "50% · 1/2 · Chain 6 -> F7: Plan after done:"
        self.assertNotIn("Chain finales:", out)
        for hdr in (c1_hdr, c2_hdr, c3_hdr, c4_hdr, c5_hdr, c6_hdr):
            self.assertIn(hdr, out, msg=out)
        self.assertIn("Standalone tasks:", out)
        self.assertLess(out.index(c1_hdr), out.index(c2_hdr))
        self.assertLess(out.index(c2_hdr), out.index(c3_hdr))
        self.assertLess(out.index(c3_hdr), out.index(c4_hdr))
        self.assertLess(out.index(c4_hdr), out.index(c5_hdr))
        self.assertLess(out.index(c5_hdr), out.index(c6_hdr))
        self.assertLess(out.index(c6_hdr), out.index("Standalone tasks:"))

        fin_sec = out[out.index(c1_hdr):out.index(c4_hdr)]
        self.assertIn("F6", fin_sec)
        self.assertIn("F11", fin_sec)
        self.assertIn("F10", fin_sec)
        self.assertNotIn("F7", fin_sec)
        self.assertLess(fin_sec.index("F6"), fin_sec.index("F11"))
        self.assertLess(fin_sec.index("F11"), fin_sec.index("F10"))
        self.assertIn("🟢 ready · 🏁 FINAL · 🔥 COMBO", fin_sec)
        self.assertIn("🟢 ready · 🏁 FINAL", fin_sec)
        self.assertNotIn("B1", fin_sec)

        chain6_sec = out[out.index(c6_hdr):out.index("Standalone tasks:")]
        self.assertIn("F7", chain6_sec)
        self.assertIn("🟢 ready · 🏁 FINAL", chain6_sec)

        # With --all, completed DONE prerequisites expand under the finale Chain header
        r_chain_all = self._run(
            [str(SCRIPT), "--all"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        out_all = r_chain_all.stdout
        c1_all_sec = out_all[out_all.index(c1_hdr):out_all.index(c2_hdr)]
        for done_id in ("D1", "F1", "F2", "F3", "F6"):
            self.assertIn(done_id, c1_all_sec, msg=c1_all_sec)

        # 2. --ready ranks work chain finales first within their status tier (F6 before F4 and B1; F11 (done: 3) before F10 (done: 1) before F8; F7 is not a finale so ranks after F8)
        r_ready = self._run(
            [str(SCRIPT), "--numbered=right", "--ready"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        ready_rows = {k: v for k, v in self._table_rows(r_ready.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(ready_rows), ["1.", "2.", "3.", "4.", "5.", "6.", "7."], msg=r_ready.stdout)
        # All fixtures are NEXT/work except F7 (NEW -> plan): finales rank first, then ready chain roots
        # ordered by parent chain rank (F4 in Chain 4 before F8 in Chain 5), then standalone, then plan
        expected_ready = [
            ("F6", "🏁 FINAL · 🔥 COMBO"),
            ("F11", "🏁 FINAL"),
            ("F10", "🏁 FINAL"),
            ("F4", "🟢 ready: +1 · 🔓 unblocks: 1"),
            ("F8", "🟢 ready: +1 · 🔓 unblocks: 1"),
            ("B1", None),
            ("F7", "🏁 FINAL"),
        ]
        for idx, (tid, tag) in enumerate(expected_ready, start=1):
            row = ready_rows[f"{idx}."]
            self.assertIn(tid, row, msg=r_ready.stdout)
            if tag is not None:
                self.assertIn(tag, row, msg=r_ready.stdout)
        self.assertTrue(ready_rows["6."].endswith("Standalone next"), msg=ready_rows["6."])

        # 3. --status and --limit apply consistently starting from top-ranked finale Chain 1:
        r_lim = self._run(
            [str(SCRIPT), "--numbered=right", "--limit", "1"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        self.assertNotIn("Chain finales:", r_lim.stdout)
        self.assertIn(c1_hdr, r_lim.stdout)
        self.assertIn("F6", r_lim.stdout)
        self.assertNotIn("F11", r_lim.stdout)
        self.assertNotIn("Chain 2", r_lim.stdout)
        self.assertNotIn("Standalone tasks:", r_lim.stdout)

        r_st_lim = self._run(
            [str(SCRIPT), "--numbered=right", "--status", "NEW", "--limit", "1"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        self.assertNotIn("Chain finales:", r_st_lim.stdout)
        self.assertIn("50% · 1/2 · Chain 1 -> F7: Plan after done:", r_st_lim.stdout)
        self.assertIn("F7", r_st_lim.stdout)
        self.assertIn("🟢 ready · 🏁 FINAL", r_st_lim.stdout)
        self.assertNotIn("F6", r_st_lim.stdout)

        # 5. Multi-project workspace formats cross-project finale as a Chain header with done stats
        (proj_b / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        (ws / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        r_ws = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        self.assertIn("75% · 3/4 · Chain 3 -> proj_b:F1: Cross finale:", r_ws.stdout)
        self.assertIn("🟢 ready · 🏁 FINAL · 🔥 COMBO", r_ws.stdout)

    def test_chain_rpg_progress_transitive_done_bug_and_role_ranking(self):
        ws = self.tmp / "ws_rpg_rank"
        proj_a = ws / "proj_a"
        proj_b = ws / "proj_b"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(proj_b), check=True)

        # In proj_b, create DONE base tasks D1 -> F1 and a CANCELED task F2
        self._run([str(SCRIPT), "--add", "D", "Cross done root"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(proj_b), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Cross done mid", "--depends", "D1"],
            cwd=str(proj_b),
            check=True,
        )
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--add", "F", "Cross canceled"], cwd=str(proj_b), check=True)
        self._run([str(SCRIPT), "--cancel", "F2", "-m", "drop"], cwd=str(proj_b), check=True)

        # In proj_a, create local DONE task F1 depending on proj_b:F1, CANCELED proj_b:F2, and missing F99
        # Only DONE tasks (proj_a:F1, proj_b:F1, proj_b:D1 = 3 DONE tasks) should count in done_nodes!
        self._run(
            [str(SCRIPT), "--add", "F", "Local done step"],
            cwd=str(proj_a),
            check=True,
        )
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "done"], cwd=str(proj_a), check=True)
        (proj_a / ".todo_projects.local").write_text("proj_a\nproj_b\n", encoding="utf-8")
        arch_path = proj_a / "TODO_ARCHIVE.md"
        arch_txt = arch_path.read_text(encoding="utf-8").rstrip() + "\n\n- Depends on: proj_b:F1, proj_b:F2, F99\n"
        arch_path.write_text(arch_txt, encoding="utf-8")

        # Chain A (non-bug work chain linked to 3 transitive DONE tasks: F2 -> F3)
        # 3 done + 2 open = 5 tasks, 60% | 3 done, 2 open
        self._run(
            [str(SCRIPT), "--add", "F", "Progress chain open 1", "--next", "--depends", "F1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Progress chain open 2", "--next", "--depends", "F2"],
            cwd=str(proj_a),
            check=True,
        )

        # Chain B (ready bug B1 -> F4): ready_bugs=1, total_bugs=1, dist=0 -> ranks #1!
        self._run([str(SCRIPT), "--add", "B", "Ready bug root", "--next"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "After ready bug", "--next", "--depends", "B1"],
            cwd=str(proj_a),
            check=True,
        )

        # Chain C (blocked bug at distance 1: F5 -> B2): ready_bugs=0, total_bugs=1, dist=1 -> ranks #2!
        self._run([str(SCRIPT), "--add", "F", "Pre-bug step", "--next"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "B", "Blocked bug dist 1", "--next", "--depends", "F5"],
            cwd=str(proj_a),
            check=True,
        )

        # Chain D (blocked bug at distance 2: F6 -> F7 -> B3): ready_bugs=0, total_bugs=1, dist=2 -> ranks #3!
        self._run([str(SCRIPT), "--add", "F", "Far bug step 1", "--next"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Far bug step 2", "--next", "--depends", "F6"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "B", "Blocked bug dist 2", "--next", "--depends", "F7"],
            cwd=str(proj_a),
            check=True,
        )

        # Chain E (plan chain: F8 [plan] -> F9 [plan]): 0 bugs, role=plan -> ranks after work Chain A!
        self._run(
            [str(SCRIPT), "--add", "F", "Plan chain root"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Plan chain leaf", "--depends", "F8"],
            cwd=str(proj_a),
            check=True,
        )

        # Chain F (design chain: D1 [NEW] -> D2 [NEW]): 0 bugs, NEW status tier
        self._run([str(SCRIPT), "--add", "D", "Design chain root"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "D", "Design chain leaf", "--depends", "D1"],
            cwd=str(proj_a),
            check=True,
        )

        # Standalone tasks to verify bug-first and status-tier ordering:
        # - D3: NEW
        # - F10: NEW
        # - F11: NEXT
        # - B4: NEXT (bug task B* must rank above other tasks!)
        self._run([str(SCRIPT), "--add", "D", "Standalone design new"], cwd=str(proj_a), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Standalone feature new"],
            cwd=str(proj_a),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "F", "Standalone feature next", "--next"], cwd=str(proj_a), check=True)
        self._run([str(SCRIPT), "--add", "B", "Standalone bug next", "--next"], cwd=str(proj_a), check=True)

        r_chain = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        out = r_chain.stdout

        # Verify numbered RPG progress headers and transitive DONE count (excluding CANCELED/MISSING)
        h1 = "0% · 0/2 · Chain 1 -> F4: After ready bug:"
        h2 = "0% · 0/2 · Chain 2 -> B2: Blocked bug dist 1:"
        h3 = "0% · 0/3 · Chain 3 -> B3: Blocked bug dist 2:"
        h4 = "60% · 3/5 · Chain 4 -> F3: Progress chain open 2:"
        h5 = "0% · 0/2 · Chain 5 -> D2: Design chain leaf:"
        h6 = "0% · 0/2 · Chain 6 -> F9: Plan chain leaf:"
        for h in (h1, h2, h3, h4, h5, h6):
            self.assertIn(h, out, msg=out)

        # Verify chain ranking order:
        # Chain 1 (B1 -> F4, ready bug) -> Chain 2 (F5 -> B2, bug dist 1)
        # -> Chain 3 (F6 -> F7 -> B3, bug dist 2) -> Chain 4 (F2 -> F3, NEXT, 5 total tasks)
        # -> Chain 5 (D1 -> D2, NEW) -> Chain 6 (F8 -> F9, NEW)
        self.assertLess(out.index("1 B1"), out.index("3 F5"), msg=out)
        self.assertLess(out.index("3 F5"), out.index("5 F6"), msg=out)
        self.assertLess(out.index("5 F6"), out.index("8 F2"), msg=out)
        self.assertLess(out.index("8 F2"), out.index("10 D1"), msg=out)
        self.assertLess(out.index("10 D1"), out.index("12 F8"), msg=out)

        # Verify Standalone tasks ordering: B4 (bug, NEXT) -> F11 (NEXT) -> D3 (NEW) -> F10 (NEW)
        solo_sec = out[out.index("Standalone tasks:"):]
        self.assertLess(solo_sec.index("B4"), solo_sec.index("F11"), msg=solo_sec)
        self.assertLess(solo_sec.index("F11"), solo_sec.index("D3"), msg=solo_sec)
        self.assertLess(solo_sec.index("D3"), solo_sec.index("F10"), msg=solo_sec)

        # Complete B1: B1 moves to DONE; if B1 -> F4 -> F12 had 2 open tasks left, total_tasks and total_bugs stay non-decreasing
        # Complete F2 in Chain 4: Chain 4 is now a finale F3 with 4 done tasks; complete F5 in Chain 2 so B2 becomes ready!
        self._run([str(SCRIPT), "--done", "--archive", "F5", "-m", "done"], cwd=str(proj_a), check=True)
        # Add another task after B2 so Chain (F5 [DONE] -> B2 -> F12) stays a 2-open-task chain with 1 done task:
        # 3 tasks, 33% | 1 done, 2 open, and now B2 is ready!
        self._run(
            [str(SCRIPT), "--add", "F", "Followup after B2", "--next", "--depends", "B2"],
            cwd=str(proj_a),
            check=True,
        )
        r_after = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        # B2 -> F12 (3 tasks, 33% | 1 done, 2 open) now has a ready bug AND higher total_tasks (3 vs 2) than B1 -> F4!
        self.assertIn("33% · 1/3 · Chain 1 -> F12: Followup after B2:", r_after.stdout)
        self.assertLess(r_after.stdout.index("1 B2"), r_after.stdout.index("3 B1"), msg=r_after.stdout)

        # Verify velocity & effort ranking between chains with identical status:
        # Compare two work-only NEW chains with 1 done prerequisite (proj_b:D1):
        # - Fast 2-open work chain (F13 -> F14, remaining_effort = 2, velocity = 1/3)
        # - Long 3-open work chain (F15 -> F16 -> F17, remaining_effort = 3, velocity = 1/4)
        # Fast 2-open work chain has higher weighted velocity (1/3 > 1/4) and lower effort (2 < 3), so it ranks before the 3-open chain!
        (proj_a / ".todo_projects.local").write_text("proj_a\nproj_b\n", encoding="utf-8")
        self._run(
            [str(SCRIPT), "--add", "F", "Fast vel 1", "--next", "--depends", "proj_b:D1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Fast vel 2", "--next", "--depends", "F13"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Slow vel 1", "--next", "--depends", "proj_b:D1"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Slow vel 2", "--next", "--depends", "F15"],
            cwd=str(proj_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Slow vel 3", "--next", "--depends", "F16"],
            cwd=str(proj_a),
            check=True,
        )
        r_vel = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(proj_a),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        self.assertLess(r_vel.stdout.index("F13"), r_vel.stdout.index("F15"), msg=r_vel.stdout)

        # Verify multi-project mode matches bug prefix on <project>:<ID> in Standalone tasks:
        self._run([str(SCRIPT), "--add", "F", "Proj B next work", "--next"], cwd=str(proj_b), check=True)
        (ws / ".todo_projects").write_text("proj_a\nproj_b\n", encoding="utf-8")
        r_ws = self._run(
            [str(SCRIPT), "--numbered=right"],
            cwd=str(ws),
            env={**os.environ, "COLUMNS": "160"},
            check=True,
        )
        ws_solo = r_ws.stdout[r_ws.stdout.index("Standalone tasks:"):]
        self.assertLess(ws_solo.index("proj_a:B4"), ws_solo.index("proj_b:F3"), msg=ws_solo)
        self.assertLess(ws_solo.index("proj_a:F11"), ws_solo.index("proj_b:F3"), msg=ws_solo)

    def test_ready_ranking_follows_top_chain_priority(self):
        proj = self.tmp / "readychain"
        proj.mkdir()
        self._run([str(SCRIPT), "-C", str(proj), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain A head", "--next"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "B", "Chain A bug", "--next", "--depends", "F1"],
            cwd=str(proj),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "F", "Chain B head", "--next"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Chain B middle", "--next", "--depends", "F2"],
            cwd=str(proj),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Chain B tail", "--next", "--depends", "F3"],
            cwd=str(proj),
            check=True,
        )

        out_chain = self._run([str(SCRIPT)], cwd=str(proj), check=True).stdout
        self.assertIn("Chain 1 -> B1", out_chain)

        out_ready = self._run([str(SCRIPT), "--ready"], cwd=str(proj), check=True).stdout
        self.assertIn("Chain A head", out_ready)
        self.assertIn("Chain B head", out_ready)
        self.assertLess(out_ready.index("Chain A head"), out_ready.index("Chain B head"), msg=out_ready)

    def test_repo_exclusive_parallel_lanes_and_critical_path_steps(self):
        ws = self.tmp / "ws_parallel_lanes"
        orch = ws / "orch"
        repo_a = ws / "repo_a"
        repo_b = ws / "repo_b"
        for d in (orch, repo_a, repo_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (orch / ".todo_projects").write_text("orch\nrepo_a\nrepo_b\n", encoding="utf-8")

        # repo_a has 2 ready tasks: B1 (NEXT bugfix, primary lane) and F1 (NEXT, repo #2 queue)
        self._run([str(SCRIPT), "--add", "B", "Repo A primary bugfix", "--next"], cwd=str(repo_a), check=True)
        self._run([str(SCRIPT), "--add", "F", "Repo A queued feature", "--next"], cwd=str(repo_a), check=True)
        # repo_b has 1 ready task: F1 (WIP, primary lane)
        self._run([str(SCRIPT), "--add", "F", "Repo B active wip", "--status", "WIP"], cwd=str(repo_b), check=True)
        # orch has a root task F1 depending on repo_a:B1, repo_a:F1, and repo_b:F1:
        # open_count = 4 (repo_a:B1, repo_a:F1, repo_b:F1, orch:F1),
        # dag_depth = 2, max_repo_open_count = 2 (repo_a has 2 open tasks) -> critical_path_steps = max(2, 2) = 2 < 4!
        self._run(
            [str(SCRIPT), "--add", "F", "Converging orchestrator milestone", "--next", "--depends", "repo_a:B1, repo_a:F1, repo_b:F1"],
            cwd=str(orch),
            check=True,
        )
        # Add a single-repo linear 2-task chain in orch (F2 -> F3): open_count = 2, steps = 2 -> omits redundant ⚡ steps
        self._run([str(SCRIPT), "--add", "F", "Linear step 1", "--next"], cwd=str(orch), check=True)
        self._run([str(SCRIPT), "--add", "F", "Linear step 2", "--next", "--depends", "F2"], cwd=str(orch), check=True)

        env_wide = {**os.environ, "COLUMNS": "160"}
        r_ql = self._run([str(SCRIPT)], cwd=str(orch), env=env_wide, check=True)
        self.assertIn(
            "0% · ✅ 0/6 · 6 open: 🟢 4 ready (1 🔵 WIP, 3 🎯 NEXT, 🧵 3 lanes) · ⏳ 2 blocked",
            r_ql.stdout,
        )
        # Chain 1 (open_count=4, critical_path_steps=2) renders `⚡ 2 steps`
        self.assertIn(
            "0% · 0/4 · ⚡ 2 steps · Chain 1 -> F1: Converging orchestrator milestone:",
            r_ql.stdout,
        )
        # Chain 2 (open_count=2, critical_path_steps=2) omits redundant `⚡ 2 steps`
        self.assertIn(
            "0% · 0/2 · Chain 2 -> F3: Linear step 2:",
            r_ql.stdout,
        )

        # Ready view (`todo -r`) annotates primary lane tasks with [🧵 Lane 1..3] and queued same-repo task with [⏳ repo #2]
        r_ready = self._run([str(SCRIPT), "-r", "--numbered=right"], cwd=str(orch), env=env_wide, check=True)
        ready_rows = {k: v for k, v in self._table_rows(r_ready.stdout).items() if k.endswith(".")}
        self.assertEqual(sorted(ready_rows), ["1.", "2.", "3.", "4."], msg=r_ready.stdout)
        self.assertIn("repo_b:F1", ready_rows["1."])
        self.assertIn("[🧵 Lane 1]", ready_rows["1."])
        self.assertIn("repo_a:B1", ready_rows["2."])
        self.assertIn("[🧵 Lane 2]", ready_rows["2."])
        self.assertIn("repo_a:F1", ready_rows["3."])
        self.assertIn("[⏳ repo #2]", ready_rows["3."])
        self.assertIn("F2", ready_rows["4."])
        self.assertIn("[🧵 Lane 3]", ready_rows["4."])

    def test_flat_quest_log_skips_milestone_trees_and_tree_view_reuses_prebuilt(self):
        proj = self.tmp / "tree_skip_reuse"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain A base", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain A mid", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain A root", "--next", "--depends", "F2"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "B", "Chain B bug", "--next"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Chain B root", "--next", "--depends", "B1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "D", "Standalone design"], cwd=str(proj), check=True)

        mod = self.todo_md_mod
        old_cwd = Path.cwd()
        try:
            os.chdir(proj)
            dag = mod.build_execution_chain_dag(proj)
            with mock.patch.object(mod, "build_chain_milestone_tree", wraps=mod.build_chain_milestone_tree) as spy_plan_flat:
                plan_flat = mod.plan_execution_chains(dag)
                self.assertEqual(spy_plan_flat.call_count, 0)
                for st in plan_flat["chain_stats"]:
                    self.assertIsNone(st["tree"])

            with mock.patch.object(mod, "build_chain_milestone_tree", wraps=mod.build_chain_milestone_tree) as spy_flat_cli:
                r_flat = self._run([str(SCRIPT)], cwd=str(proj), check=True)
                self.assertEqual(spy_flat_cli.call_count, 0)
                self.assertIn("Chain 1 -> F4: Chain B root:", r_flat.stdout)
                self.assertIn("Chain 2 -> F3: Chain A root:", r_flat.stdout)

            with mock.patch.object(mod, "build_chain_milestone_tree", wraps=mod.build_chain_milestone_tree) as spy_tree_cli:
                r_tree = self._run([str(SCRIPT), "-t"], cwd=str(proj), check=True)
                # Exactly 2 chains -> built once in plan_execution_chains(build_trees=True) and reused in cmd_chain
                self.assertEqual(spy_tree_cli.call_count, 2)
                self.assertIn("└─►", r_tree.stdout)

            with mock.patch.object(mod, "build_chain_milestone_tree", wraps=mod.build_chain_milestone_tree) as spy_tree_lim:
                r_tree_lim = self._run([str(SCRIPT), "-t", "-n", "1"], cwd=str(proj), check=True)
                # Chain 1 truncated from 2 nodes to 1 -> prebuilt tree invalidated and rebuilt for 1-node slice
                self.assertEqual(spy_tree_lim.call_count, 3)
                self.assertIn("B1", r_tree_lim.stdout)
                self.assertNotIn("  └─► F4", r_tree_lim.stdout)

            with mock.patch.object(mod, "build_chain_milestone_tree", wraps=mod.build_chain_milestone_tree) as spy_tree_filt:
                r_tree_filt = self._run([str(SCRIPT), "-t", "--prefix", "B"], cwd=str(proj), check=True)
                # Chain 1 filtered to B1 only -> rebuilt once on top of prebuilt trees
                self.assertEqual(spy_tree_filt.call_count, 3)
                self.assertIn("B1", r_tree_filt.stdout)
        finally:
            os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
