#!/usr/bin/env python3
"""Task creation, editing, appending, body stdin handling, and rename command tests."""

import os
import pty
import unittest
from tests.helpers import SCRIPT, TodoMdTestCase


class TestCommands(TodoMdTestCase):
    def _seed_edit_body_tasks(self):
        self._run([str(SCRIPT), "--add", "F", "Base"], check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Target", "-b", "Old intro.\n- Depends on: F1"],
            check=True,
        )

    def test_edit_body_preserves_depends(self):
        self._seed_edit_body_tasks()
        self._run([str(SCRIPT), "--edit", "F2", "-b", "New body."], check=True)
        txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("New body.", txt)
        self.assertNotIn("Old intro.", txt)
        self.assertIn("> - **Depends on:** `F1`", txt)
        self.assertNotIn("- Depends on:", txt)

    def test_edit_body_replacement_lines_override_preserved(self):
        self._seed_edit_body_tasks()
        self._run([str(SCRIPT), "--add", "F", "Other"], check=True)
        new_body = "New body.\n- Depends on: F3"
        self._run([str(SCRIPT), "--edit", "F2", "-b", new_body], check=True)
        txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `F3`", txt)
        self.assertNotIn("`F1`", txt)
        self.assertNotIn("- Depends on:", txt)

    def test_edit_body_empty_depends_clears_depends(self):
        self._seed_edit_body_tasks()
        self._run([str(SCRIPT), "--edit", "F2", "-b", "New body.", "--depends", ""], check=True)
        txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertNotIn("Depends on", txt)

    def test_add_edit_append_cli(self):
        r_idea = self._run(
            [str(SCRIPT), "--init"],
            input="Initial project idea from stdin.\n",
            check=True,
        )
        self.assertIn("### 🎯 [NEXT] F1: Project concept and initial design", (self.tmp / "TODO.md").read_text(encoding="utf-8"))
        self.assertIn("Initial project idea from stdin.", (self.tmp / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--init", "--force"], check=True)

        r_add = self._run(
            [str(SCRIPT), "--add", "F", "First feature", "--status", "WIP", "-m", "active now"],
            input="Feature body line 1.\n",
        )
        self.assertEqual(r_add.returncode, 0, r_add.stderr)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F1: First feature\n\n> - **Note:** active now", todo_txt)

        r_app = self._run(
            [str(SCRIPT), "--append", "F1", "-b", "- [x] Substep 1"],
        )
        self.assertEqual(r_app.returncode, 0, r_app.stderr)
        self.assertIn("Substep 1", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        r_ed = self._run(
            [str(SCRIPT), "--edit", "F1", "-t", "Renamed feature", "-m", "updated note", "-b", "Replaced body."],
        )
        self.assertEqual(r_ed.returncode, 0, r_ed.stderr)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F1: Renamed feature\n\n> - **Note:** updated note", todo_txt)
        self.assertIn("Replaced body.", todo_txt)

        # Passing an already-used explicit ID (e.g. F1) auto-assigns next free ID (F2) without failing
        r_dup = self._run(
            [str(SCRIPT), "--add", "F1", "Second feature auto-numbered"],
        )
        self.assertEqual(r_dup.returncode, 0, r_dup.stderr)
        self.assertIn("added F2", r_dup.stdout)
        self.assertIn("ignoring explicit ID F1; auto-assigned F2", r_dup.stderr)

        # -p / --prefix flag assigns next free ID for that prefix
        r_pfx = self._run(
            [str(SCRIPT), "--add", "-p", "B", "Bugfix task"],
        )
        self.assertEqual(r_pfx.returncode, 0, r_pfx.stderr)
        self.assertIn("added B1", r_pfx.stdout)

        # -q / --quiet prints only <ID>\n to stdout
        for qflag, expected_id in (("-q", "F3"), ("--quiet", "F4")):
            with self.subTest(qflag=qflag):
                args = [str(SCRIPT), "--add", qflag]
                if expected_id.startswith("B"):
                    args.extend(["-p", "B"])
                args.extend([f"Quiet task {expected_id}", "--depends", "F1"])
                r_q = self._run(args)
                self.assertEqual(r_q.returncode, 0, r_q.stderr)
                self.assertEqual(r_q.stdout, f"{expected_id}\n")

        r_chk = self._run([str(SCRIPT), "--check"])
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr)

    def test_body_dash_stdin_and_tty_error(self):
        self._run([str(SCRIPT), "--init"], check=True)

        # add with -b - and --body - from piped stdin
        r_add = self._run(
            [str(SCRIPT), "--add", "Dash body task", "-b", "-"],
            input="Line from dash\n",
        )
        self.assertEqual(r_add.returncode, 0, r_add.stderr)
        self.assertIn("Line from dash", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        # add with --body - and empty stdin creates task without body
        r_add_empty = self._run(
            [str(SCRIPT), "--add", "Empty dash body", "--body", "-"],
            input="   \n",
        )
        self.assertEqual(r_add_empty.returncode, 0, r_add_empty.stderr)
        self.assertIn("### ⚪ [NEW] F2: Empty dash body", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        # append with --body - from piped stdin, and empty stdin rejection
        r_app = self._run(
            [str(SCRIPT), "--append", "F1", "--body", "-"],
            input="- [x] Appended via dash\n",
        )
        self.assertEqual(r_app.returncode, 0, r_app.stderr)
        self.assertIn("Appended via dash", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        r_app_empty = self._run(
            [str(SCRIPT), "--append", "F1", "-b", "-"],
            input="  \n",
        )
        self.assertNotEqual(r_app_empty.returncode, 0, msg=r_app_empty.stderr)
        self.assertIn("requires non-empty text", r_app_empty.stderr)

        # edit with --body - updates body, and empty stdin clears body like -b ""
        r_ed = self._run(
            [str(SCRIPT), "--edit", "F1", "--body", "-"],
            input="Replaced via dash\n",
        )
        self.assertEqual(r_ed.returncode, 0, r_ed.stderr)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("Replaced via dash", todo_txt)
        self.assertNotIn("Line from dash", todo_txt)

        r_ed_clear = self._run(
            [str(SCRIPT), "--edit", "F1", "-b", "-"],
            input="",
        )
        self.assertEqual(r_ed_clear.returncode, 0, r_ed_clear.stderr)
        self.assertNotIn("Replaced via dash", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        # TTY stdin fails fast for add, edit, and append with -b - / --body -
        cases = [
            (["--add", "TTY task", "-b", "-"], "-b -"),
            (["--edit", "F1", "--body", "-"], "--body -"),
            (["--append", "F1", "-b", "-"], "-b -"),
        ]
        for args, label in cases:
            with self.subTest(cmd=args[0], flag=label):
                master_fd, slave_fd = pty.openpty()
                try:
                    r_tty = self._run_subprocess(
                        [str(SCRIPT), *args],
                        stdin=slave_fd,
                        timeout=5,
                    )
                finally:
                    os.close(slave_fd)
                    os.close(master_fd)
                self.assertNotEqual(r_tty.returncode, 0, msg=r_tty.stdout)
                self.assertIn("requires non-TTY stdin", r_tty.stderr)

    def test_rename_subcommand_swaps_prefixes_dependencies_and_orchestrator(self):
        ws = self.tmp / "ws_rename"
        orch = ws / "orch"
        child = ws / "child"
        orch.mkdir(parents=True)
        child.mkdir(parents=True)
        self._run([str(SCRIPT), "--init"], cwd=str(orch), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(child), check=True)
        (orch / ".todo_projects").write_text("child\n", encoding="utf-8")

        self._run([str(SCRIPT), "--add", "F", "First active"], cwd=str(child), check=True)
        self._run([str(SCRIPT), "--add", "F", "Second active", "--depends", "F1"], cwd=str(child), check=True)
        self._run([str(SCRIPT), "--add", "D", "Archived design"], cwd=str(child), check=True)
        self._run([str(SCRIPT), "--done", "D1", "-m", "done design"], cwd=str(child), check=True)
        self._run([str(SCRIPT), "--add", "F", "Third active", "--depends", "D1 -> F1, F2"], cwd=str(child), check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Orchestrator wave", "--depends", "child:D1 -> child:F1, child:F2"],
            cwd=str(orch),
            check=True,
        )

        orch_todo_before = (orch / "TODO.md").read_text(encoding="utf-8")

        # 1. Single pair rename (<OLD> <NEW_ID>) across archive and local dependencies
        # without mutating external orchestrator files (strict one-way boundary)
        r_single = self._run([str(SCRIPT), "--rename", "D1", "D5"], cwd=str(child), check=True)
        self.assertIn("renamed D1 -> D5", r_single.stdout)
        self.assertIn("### ✅ [DONE] D5: Archived design", (child / "TODO_ARCHIVE.md").read_text(encoding="utf-8"))
        self.assertIn("> - **Depends on:** `D5 -> F1`, `F2`", (child / "TODO.md").read_text(encoding="utf-8"))
        self.assertEqual((orch / "TODO.md").read_text(encoding="utf-8"), orch_todo_before)

        # 2. Swap cycle (F1=F2 F2=F1) and prefix auto-allocation (F3=B, D5=B) in one batch
        r_swap = self._run([str(SCRIPT), "--rename", "F1=F2,F2=F1", "F3=B", "D5=B"], cwd=str(child), check=True)
        self.assertIn("renamed F1 -> F2", r_swap.stdout)
        self.assertIn("renamed F2 -> F1", r_swap.stdout)
        self.assertIn("renamed F3 -> B1", r_swap.stdout)
        self.assertIn("renamed D5 -> B2", r_swap.stdout)
        child_todo = (child / "TODO.md").read_text(encoding="utf-8")
        child_arch = (child / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("F2: First active", child_todo)
        self.assertIn("F1: Second active", child_todo)
        self.assertIn("> - **Depends on:** `F2`", child_todo)
        self.assertIn("B1: Third active", child_todo)
        self.assertIn("> - **Depends on:** `B2 -> F2`, `F1`", child_todo)
        self.assertIn("B2: Archived design", child_arch)
        self.assertEqual((orch / "TODO.md").read_text(encoding="utf-8"), orch_todo_before)

        # 3. Cross-project <project>:<OLD> rename from orchestrator with .todo_projects
        r_no_cfg = self._run([str(SCRIPT), "--rename", "child:B1", "L"], cwd=str(ws))
        self.assertNotEqual(r_no_cfg.returncode, 0, msg=r_no_cfg.stdout)
        self.assertIn(".todo_projects", r_no_cfg.stderr)
        r_proj = self._run(
            [str(SCRIPT), "--rename", "child:B1", "L"],
            cwd=str(orch),
            check=True,
        )
        self.assertIn("renamed B1 -> L1", r_proj.stdout)
        self.assertIn("L1: Third active", (child / "TODO.md").read_text(encoding="utf-8"))

        # 4. Prefix allocation reuses highest remaining ID when highest ID of that prefix was freed
        r_free = self._run([str(SCRIPT), "--rename", "B2=D", "L1=B"], cwd=str(child), check=True)
        self.assertIn("renamed B2 -> D1", r_free.stdout)
        self.assertIn("renamed L1 -> B1", r_free.stdout)

        # 5. Error cases: collision with existing ID, duplicate target, duplicate source, missing task, bad syntax
        for bad_args, err_sub in (
            (["--rename", "F1", "F2"], "already in use"),
            (["--rename", "F1=F9,F2=F9"], "already in use"),
            (["--rename", "F1=F8,F1=F9"], "duplicate source"),
            (["--rename", "F99", "F100"], "not found"),
            (["--rename", "F1", "INVALID"], "invalid rename target"),
            (["--rename", "BAD", "F10"], "invalid task ID"),
            (["--rename", "F1"], "usage:"),
            (["--rename", "--unknown", "F1", "F2"], "unknown option"),
        ):
            with self.subTest(bad_args=bad_args):
                r_err = self._run([str(SCRIPT), *bad_args], cwd=str(child))
                self.assertNotEqual(r_err.returncode, 0, msg=r_err.stdout)
                self.assertIn(err_sub, r_err.stderr)

        self._run([str(SCRIPT), "--check"], cwd=str(child), check=True)
        self._run(
            [str(SCRIPT), "--edit", "F1", "--depends", "child:D1 -> child:F2, child:F1"],
            cwd=str(orch),
            check=True,
        )
        # Self-qualified <orch>:<ID> dependency inside orchestrator with .todo_projects is rewritten on rename
        (orch / ".todo_projects").write_text("orch\nchild\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "D", "Orch design"], cwd=str(orch), check=True)
        self._run(
            [str(SCRIPT), "--edit", "F1", "--depends", "orch:D1 -> child:D1 -> child:F2, child:F1"],
            cwd=str(orch),
            check=True,
        )
        self._run([str(SCRIPT), "--rename", "D1", "D2"], cwd=str(orch), check=True)
        self.assertIn(
            "> - **Depends on:** `orch:D2 -> child:D1 -> child:F2`, `child:F1`",
            (orch / "TODO.md").read_text(encoding="utf-8"),
        )
        # Legacy in-file comma-separated Depends on: line also rewrites cleanly to canonical v2 on rename
        (orch / "TODO.md").write_text(
            (orch / "TODO.md")
            .read_text(encoding="utf-8")
            .replace(
                "> - **Depends on:** `orch:D2 -> child:D1 -> child:F2`, `child:F1`",
                "- Depends on: orch:D2 -> child:D1 -> child:F2, child:F1",
            ),
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "--rename", "D2", "D3"], cwd=str(orch), check=True)
        self.assertIn(
            "> - **Depends on:** `orch:D3 -> child:D1 -> child:F2`, `child:F1`",
            (orch / "TODO.md").read_text(encoding="utf-8"),
        )
        self._run([str(SCRIPT), "--check"], cwd=str(orch), check=True)

    def test_batch_edit_and_append(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Task 1", "-b", "Body 1."], check=True)
        self._run([str(SCRIPT), "--add", "Task 2", "-b", "Body 2."], check=True)
        self._run([str(SCRIPT), "--add", "Task 3", "-b", "Body 3."], check=True)

        # Batch edit across space- and comma-separated IDs
        self._run([str(SCRIPT), "--edit", "F1,F2", "F3", "-m", "batch note"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        for tid in ("F1", "F2", "F3"):
            self.assertIn(f"### ⚪ [NEW] {tid}: Task {tid[1]}\n\n> - **Note:** batch note", todo_txt)

        # Batch append across space- and comma-separated IDs
        self._run([str(SCRIPT), "--append", "F1", "F2,F3", "-b", "- Batch bullet"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertEqual(todo_txt.count("- Batch bullet"), 3)

        # _dedup_targets preserves first-seen order and deduplicates resolved (dir, ID) pairs
        dir_a = self.tmp / "sub_a"
        dir_b = self.tmp / "sub_b"
        dir_a.mkdir()
        dir_b.mkdir()
        link_a = self.tmp / "link_a"
        link_a.symlink_to(dir_a)
        deduped = self.todo_md_mod._dedup_targets(
            [
                (dir_a, " f2 "),
                (link_a, "F2"),
                (dir_b, "f2"),
                (dir_a, "F1"),
                (dir_b, "F2"),
                (link_a, "f1"),
            ]
        )
        self.assertEqual(deduped, [(dir_a, "F2"), (dir_b, "F2"), (dir_a, "F1")])

        # Repeated IDs on --edit and --append execute once per unique target
        r_ed_dup = self._run([str(SCRIPT), "--edit", "F1,f1", "F2", "F1", "-m", "dedup edit"], check=True)
        self.assertEqual(r_ed_dup.stdout.count("F1"), 1, msg=r_ed_dup.stdout)
        self.assertEqual(r_ed_dup.stdout.count("F2"), 1, msg=r_ed_dup.stdout)
        r_app_dup = self._run(
            [str(SCRIPT), "--append", "F1,F1", "f1", "F2,f2", "-b", "- Single dedup bullet"],
            check=True,
        )
        self.assertEqual(r_app_dup.stdout.count("F1"), 1, msg=r_app_dup.stdout)
        self.assertEqual(r_app_dup.stdout.count("F2"), 1, msg=r_app_dup.stdout)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertEqual(todo_txt.count("- Single dedup bullet"), 2)

    def test_edit_next_and_status_flags(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "First new", "-b", "Body 1."], check=True)
        self._run([str(SCRIPT), "--add", "Existing next", "--next", "-b", "Body 2."], check=True)
        self._run([str(SCRIPT), "--add", "Second new", "-b", "Body 3."], check=True)
        self._run([str(SCRIPT), "--add", "Third new", "-b", "Body 4."], check=True)

        # Standalone --next promotes edited task to NEXT at top of NEXT tier (above F2)
        self._run([str(SCRIPT), "--edit", "F1", "--next"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F1: First new", todo_txt)
        self.assertLess(todo_txt.index("F1:"), todo_txt.index("F2:"))

        # --next combined with title/note/body updates promotes above F1
        self._run(
            [str(SCRIPT), "--edit", "F3", "--next", "-t", "Second promoted", "-m", "top next", "-b", "Updated body 3."],
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F3: Second promoted\n\n> - **Note:** top next", todo_txt)
        self.assertIn("Updated body 3.", todo_txt)
        self.assertLess(todo_txt.index("F3:"), todo_txt.index("F1:"))

        # --next promotes F4 above F3
        self._run([str(SCRIPT), "--edit", "F4", "--next"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F4: Third new", todo_txt)
        self.assertLess(todo_txt.index("F4:"), todo_txt.index("F3:"))

        # --status with active statuses (WIP, NEXT, QUESTION, NEW, HOLD)
        self._run([str(SCRIPT), "--edit", "F2", "--status", "WIP"], check=True)
        self._run([str(SCRIPT), "--edit", "F1", "--status", "WIP", "-m", "now wip"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F1: First new\n\n> - **Note:** now wip", todo_txt)
        self.assertIn("### 🔵 [WIP] F2: Existing next", todo_txt)
        # F1 promoted to WIP after F2 sits above F2 at top of WIP tier
        self.assertLess(todo_txt.index("F1:"), todo_txt.index("F2:"))

        self._run([str(SCRIPT), "--edit", "F4", "--status=HOLD"], check=True)
        self._run([str(SCRIPT), "--edit", "F3", "--status", "QUESTION", "--depends", "F1"], check=True)
        self._run([str(SCRIPT), "--edit", "F2", "--status", "NEW"], check=True)
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### ❓ [QUESTION] F3: Second promoted\n\n> - **Depends on:** `F1`\n> - **Note:** top next", todo_txt)
        self.assertIn("### ⚪ [NEW] F2: Existing next", todo_txt)
        self.assertIn("### ⏸️ [HOLD] F4: Third new", todo_txt)

        # Reject archive statuses (DONE, CANCELED) and unknown statuses
        for bad_args, exp_err in (
            (["--edit", "F1", "--status", "DONE"], "use 'todo --done' or 'todo --cancel'"),
            (["--edit", "F1", "--status", "CANCELED"], "use 'todo --done' or 'todo --cancel'"),
            (["--edit", "F1", "-s", "WIP"], "unknown option for --edit: -s"),
            (["--edit", "F1", "--status=DONE"], "active status"),
            (["--edit", "F1", "--status", "INVALID"], "edit status must be WIP, NEXT, QUESTION, NEW, HOLD, or REVIEW"),
            (["--edit", "F1", "--status"], "requires an argument"),
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args])
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)
                self.assertIn(exp_err, proc.stderr)

        # Archived tasks cannot have their status changed via edit --next / --status without reopen
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "finished"], check=True)
        for arch_args in (["--edit", "F1", "--next"], ["--edit", "F1", "--status", "WIP"]):
            with self.subTest(arch_args=arch_args):
                proc = self._run([str(SCRIPT), *arch_args])
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)
                self.assertIn("archived as [DONE]", proc.stderr)
                self.assertIn("reopen", proc.stderr)

        self._run([str(SCRIPT), "--check"], check=True)

    def test_repeated_body_flags_and_add_usage_depends(self):
        self._run([str(SCRIPT), "--init"], check=True)

        # Repeated -b / --body flags on add are joined in order with '\n'
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Repeated body task",
                "-b",
                "- Line 1",
                "--body",
                "- Line 2",
                "-b",
                "- Line 3",
            ],
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("- Line 1\n- Line 2\n- Line 3", todo_txt)

        # Repeated -b / --body flags on edit join in order and preserve existing Depends on
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Dependent task",
                "--depends",
                "F1",
                "-b",
                "- Initial body",
            ],
            check=True,
        )
        self._run(
            [
                str(SCRIPT),
                "--edit",
                "F2",
                "-b",
                "- Edited line A",
                "--body",
                "- Edited line B",
            ],
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `F1`\n\n- Edited line A\n- Edited line B", todo_txt)
        self.assertNotIn("- Initial body", todo_txt)

        # Repeated -b / --body flags on append join in order with '\n'
        self._run(
            [
                str(SCRIPT),
                "--append",
                "F2",
                "-b",
                "- Appended 1",
                "--body",
                "- Appended 2",
            ],
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("- Edited line B\n\n- Appended 1\n- Appended 2", todo_txt)

        # Mixing literal -b and '-b -' joins literal and piped stdin in order
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Mixed dash and literal",
                "-b",
                "- Header bullet",
                "--body",
                "-",
                "-b",
                "- Footer bullet",
            ],
            input="- Piped middle bullet",
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("- Header bullet\n- Piped middle bullet\n- Footer bullet", todo_txt)

        # Short usage error for 'todo add' includes [--depends SPEC]
        for bad_add in (["--add"], ["--add", "F", "Title", "ExtraPositional"]):
            with self.subTest(bad_add=bad_add):
                r_err = self._run([str(SCRIPT), *bad_add])
                self.assertNotEqual(r_err.returncode, 0, msg=r_err.stdout)
                self.assertIn("usage: todo --add", r_err.stderr)
                self.assertIn("[--depends SPEC]", r_err.stderr)

        self._run([str(SCRIPT), "--check"], check=True)

    def test_pre_write_validation_rejects_swallowed_expansions_in_add_edit_append(self):
        self._run([str(SCRIPT), "--init"], check=True)
        fence = chr(96) * 3

        # Valid add, edit, and append with inline code, fenced blocks, and tables succeed
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Valid task with `code()`",
                "-b",
                "- Check `validate_all()` and `a  b`.\n| Col 1  | Col 2  |\n"
                + fence + "sh\necho  () `ok\n" + fence,
            ],
            check=True,
        )
        todo_before = (self.tmp / "TODO.md").read_text(encoding="utf-8")

        # Pre-write validation on add rejects corrupted title, note, or body without modifying TODO.md
        bad_add_cases = [
            (["--add", "F", "Swallowed  token in title", "-b", "- Clean body."], "consecutive spaces"),
            (["--add", "F", "Unpaired `tick in title", "-b", "- Clean body."], "unpaired inline backtick"),
            (["--add", "F", "Empty () in title", "-b", "- Clean body."], "empty '()'"),
            (["--add", "F", "Clean title", "-m", "bad  note", "-b", "- Clean body."], "consecutive spaces"),
            (["--add", "F", "Clean title", "-b", "- Vanished `src/parser.py` () artifact."], "empty '()'"),
            (["--add", "F", "Clean title", "-b", "- Empty [] brackets outside code."], "empty '[]'"),
            (["--add", "F", "Clean title", "-b", "- Empty `` inline code span."], "empty inline code span"),
            (["--add", "F", "Clean title", "-b", "- Unpaired `inline backtick."], "unpaired inline backtick"),
            (["--add", "F", "Clean title", "-b", "- Double  space in prose."], "consecutive spaces"),
            (["--add", "F", "Clean title", "-b", "- Space before comma , here."], "space before punctuation"),
        ]
        for args, exp_err in bad_add_cases:
            with self.subTest(cmd="add", args=args):
                r = self._run([str(SCRIPT), *args])
                self.assertNotEqual(r.returncode, 0, msg=r.stdout)
                self.assertIn(exp_err, r.stderr)
                self.assertIn("-b '...'", r.stderr)
                self.assertIn("<<'EOF'", r.stderr)
                self.assertEqual((self.tmp / "TODO.md").read_text(encoding="utf-8"), todo_before)

        # Pre-write validation on edit rejects corrupted title, note, or body without modifying TODO.md
        bad_edit_cases = [
            (["--edit", "F1", "-t", "Broken  title"], "consecutive spaces"),
            (["--edit", "F1", "-t", "Broken () title"], "empty '()'"),
            (["--edit", "F1", "-m", "note with `unpaired"], "unpaired inline backtick"),
            (["--edit", "F1", "-b", "- Swallowed () parens."], "empty '()'"),
            (["--edit", "F1", "-b", "- Swallowed `` code span."], "empty inline code span"),
            (["--edit", "F1", "-b", "- Swallowed  word in prose."], "consecutive spaces"),
            (["--edit", "F1", "-b", "- Swallowed word before period ."], "space before punctuation"),
        ]
        for args, exp_err in bad_edit_cases:
            with self.subTest(cmd="edit", args=args):
                r = self._run([str(SCRIPT), *args])
                self.assertNotEqual(r.returncode, 0, msg=r.stdout)
                self.assertIn(exp_err, r.stderr)
                self.assertIn("-b '...'", r.stderr)
                self.assertEqual((self.tmp / "TODO.md").read_text(encoding="utf-8"), todo_before)

        # Pre-write validation on append rejects corrupted appended text without modifying TODO.md
        bad_append_cases = [
            (["--append", "F1", "-b", "- Appended () empty parens."], "empty '()'"),
            (["--append", "F1", "-b", "- Appended `` empty code span."], "empty inline code span"),
            (["--append", "F1", "-b", "- Appended `unpaired backtick."], "unpaired inline backtick"),
            (["--append", "F1", "-b", "- Appended  double space."], "consecutive spaces"),
            (["--append", "F1", "-b", "- Appended space before colon : value."], "space before punctuation"),
        ]
        for args, exp_err in bad_append_cases:
            with self.subTest(cmd="append", args=args):
                r = self._run([str(SCRIPT), *args])
                self.assertNotEqual(r.returncode, 0, msg=r.stdout)
                self.assertIn(exp_err, r.stderr)
                self.assertIn("-b '...'", r.stderr)
                self.assertEqual((self.tmp / "TODO.md").read_text(encoding="utf-8"), todo_before)

        # Pre-write validation on transition commands (status, next, done, cancel, archive, reopen)
        # rejects corrupted -m notes before writing to disk
        bad_transition_cases = [
            (["--status", "F1", "WIP", "-m", "bad  note"], "consecutive spaces"),
            (["--promote", "F1", "-m", "unpaired `tick"], "unpaired inline backtick"),
            (["--done", "F1", "-m", "empty () parens"], "empty '()'"),
            (["--cancel", "F1", "-m", "empty `` span"], "empty inline code span"),
            (["--done", "--archive", "F1", "-m", "space before period ."], "space before punctuation"),
        ]
        for args, exp_err in bad_transition_cases:
            with self.subTest(cmd="transition", args=args):
                r = self._run([str(SCRIPT), *args])
                self.assertNotEqual(r.returncode, 0, msg=r.stdout)
                self.assertIn(exp_err, r.stderr)
                self.assertIn("-b '...'", r.stderr)
                self.assertEqual((self.tmp / "TODO.md").read_text(encoding="utf-8"), todo_before)

        # Auto-normalization on add, edit, append, and transitions (status/done/reopen -m):
        # escaped nested backticks, sentence double spaces, and trailing unclosed code fences
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                r"Title with `cmd \`<id>\` ok`.  Second sentence",
                "-m",
                r"Note one.  Note `\`<sha>\``",
                "-b",
                r"- Run `foo \`<sha12>\` bar`.  Next sentence!  `code()`."
                + "\n"
                + fence
                + "py\nx = 1",
            ],
            check=True,
        )
        todo_after_add = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F2: Title with ``cmd `<id>` ok``. Second sentence\n\n> - **Note:** Note one. Note `` `<sha>` ``",
            todo_after_add,
        )
        self.assertIn(
            "- Run ``foo `<sha12>` bar``. Next sentence! `code()`.\n" + fence + "py\nx = 1\n" + fence,
            todo_after_add,
        )

        # Edit auto-normalizes escaped backticks, sentence double spaces, and trailing unclosed fence
        self._run(
            [
                str(SCRIPT),
                "--edit",
                "F2",
                "-t",
                r"Edited `\`<id>\` tail`.  Clean",
                "-b",
                r"- Wrapped `span \`<sha>\`"
                + "\n  line 2`.  Done.\n"
                + fence
                + "sh\necho hi",
            ],
            check=True,
        )
        todo_after_edit = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### ⚪ [NEW] F2: Edited `` `<id>` tail``. Clean\n\n> - **Note:** Note one. Note `` `<sha>` ``", todo_after_edit)
        self.assertIn(
            "- Wrapped ``span `<sha>`\n  line 2``. Done.\n" + fence + "sh\necho hi\n" + fence,
            todo_after_edit,
        )

        # Append auto-normalizes escaped backticks, sentence double spaces, and trailing unclosed fence
        self._run(
            [
                str(SCRIPT),
                "--append",
                "F2",
                "-b",
                r"- Appended `a \`b\` c`!  Great." + "\n" + fence + "txt\ntrailing block",
            ],
            check=True,
        )
        todo_after_append = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "- Appended ``a `b` c``! Great.\n" + fence + "txt\ntrailing block\n" + fence,
            todo_after_append,
        )

        # Transition -m note auto-normalizes escaped backticks and sentence double spaces,
        # while reopen rejects invalid -m notes
        self._run(
            [str(SCRIPT), "--done", "--archive", "F2", "-m", r"Closed (`\`<sha12>\``).  Verified"],
            check=True,
        )
        arch_txt = (self.tmp / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("> - **Note:** ", arch_txt)
        self.assertIn("Closed (`` `<sha12>` ``). Verified", arch_txt)

        r_bad_reopen = self._run([str(SCRIPT), "--reopen", "F2", "-m", "bad  reopen note"])
        self.assertNotEqual(r_bad_reopen.returncode, 0, msg=r_bad_reopen.stdout)
        self.assertIn("consecutive spaces", r_bad_reopen.stderr)

        self._run([str(SCRIPT), "--check"], check=True)

    def test_body_metadata_deduplication_flag_precedence_and_note_clearing(self):
        proj = self.tmp / "meta_dedup"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Prereq one"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Prereq two"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "F", "Prereq three"], cwd=str(proj), check=True)

        # 1. Leading v2 blockquote metadata lines pasted into -b on --add are hoisted into metadata block
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Hoisted v2 body metadata",
                "-b",
                "> - **Depends on:** `F1 -> F2`, `F3`\n> - **Note:** hoisted from v2 body\n\nClean prose line.\n- Note: in-body bullet stays.",
            ],
            cwd=str(proj),
            check=True,
        )
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        f4_expected = (
            "### ⚪ [NEW] F4: Hoisted v2 body metadata\n\n"
            "> - **Depends on:** `F1 -> F2`, `F3`\n"
            "> - **Note:** hoisted from v2 body\n\n"
            "Clean prose line.\n"
            "- Note: in-body bullet stays."
        )
        self.assertIn(f4_expected, todo_txt)
        self.assertEqual(todo_txt.count("hoisted from v2 body"), 1)
        self.assertEqual(todo_txt.count("F1 -> F2"), 1)

        # 2. Leading plain/bullet Depends on: and Note: lines in -b also hoist, while explicit --depends and -m take precedence
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Explicit flags win",
                "--depends",
                "F2",
                "-m",
                "flag note wins",
                "-b",
                "Depends on: F1\nNote: body note ignored\n\nActual body paragraph.",
            ],
            cwd=str(proj),
            check=True,
        )
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F5: Explicit flags win\n\n"
            "> - **Depends on:** `F2`\n"
            "> - **Note:** flag note wins\n\n"
            "Actual body paragraph.",
            todo_txt,
        )
        self.assertNotIn("body note ignored", todo_txt)

        # 3. --edit preserves existing Depends on and Note across body replacement, allows -b override,
        # gives explicit --depends / -m precedence, and clears metadata cleanly with --depends "" and -m ""
        self._run([str(SCRIPT), "--edit", "F4", "-b", "Updated prose without metadata."], cwd=str(proj), check=True)
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F4: Hoisted v2 body metadata\n\n"
            "> - **Depends on:** `F1 -> F2`, `F3`\n"
            "> - **Note:** hoisted from v2 body\n\n"
            "Updated prose without metadata.",
            todo_txt,
        )

        self._run(
            [
                str(SCRIPT),
                "--edit",
                "F4",
                "--depends",
                "F1",
                "-m",
                "explicit edit note",
                "-b",
                "- Depends on: F3\n- Note: body edit note\n\nOverridden prose.",
            ],
            cwd=str(proj),
            check=True,
        )
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F4: Hoisted v2 body metadata\n\n"
            "> - **Depends on:** `F1`\n"
            "> - **Note:** explicit edit note\n\n"
            "Overridden prose.",
            todo_txt,
        )
        self.assertNotIn("body edit note", todo_txt)

        self._run([str(SCRIPT), "--edit", "F4", "--depends", "", "-m", ""], cwd=str(proj), check=True)
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F4: Hoisted v2 body metadata\n\nOverridden prose.",
            todo_txt,
        )

        # 4. --append on a metadata-only card places prose below the metadata block, and cards join with ---
        self._run(
            [str(SCRIPT), "--add", "F", "Metadata only card", "--depends", "F1", "-m", "meta note"],
            cwd=str(proj),
            check=True,
        )
        self._run([str(SCRIPT), "--append", "F6", "-b", "#### Details\n\n- Appended item."], cwd=str(proj), check=True)
        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn(
            "### ⚪ [NEW] F6: Metadata only card\n\n"
            "> - **Depends on:** `F1`\n"
            "> - **Note:** meta note\n\n"
            "#### Details\n\n"
            "- Appended item.",
            todo_txt,
        )
        self.assertEqual(todo_txt.count("\n\n---\n\n"), 5)
        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)

    def test_format_migration_selectors_commit_rollback_and_idempotency(self):
        ws = self.tmp / "ws_format"
        orch = ws / "orch"
        child = ws / "child"
        orch.mkdir(parents=True)
        child.mkdir(parents=True)
        (orch / ".todo_projects").write_text("child\n", encoding="utf-8")

        # 1. Legacy v1 + mixed v2 task files migrate in place to canonical three-part v2 separated by ---
        (child / "TODO.md").write_text(
            "# ⏸️ [HOLD] F3: Held legacy task — *waiting on API*\n"
            "- Depends on: D1 -> F1; B1\n"
            "- Depends on: F2\n\n"
            "Legacy held body.\n\n"
            "# 🔵 [WIP] F1: Active legacy wip — *started work*\n\n"
            "Active wip body.\n\n"
            "### 🎯 `[NEXT]` F2: Mixed v2 next card\n"
            "> - **Depends on:** D1\n"
            "> - **Note:** v2 note\n\n"
            "#### Plan\n\n"
            "- Next body.\n",
            encoding="utf-8",
        )
        (child / "TODO_ARCHIVE.md").write_text(
            "# ✅ [DONE] D1: Legacy done design — *2026-12-10, initial spec*\n\n"
            "Design summary.\n\n"
            "# ❌ [CANCELED] B1: Legacy canceled bug — *2026-12-09, duplicate*\n",
            encoding="utf-8",
        )
        (orch / "TODO.md").write_text(
            "# 🎯 [NEXT] F1: Orchestrator release — *wave 1*\n"
            "- Depends on: child:D1 -> child:F1\n\n"
            "Coordinate release.\n",
            encoding="utf-8",
        )
        (orch / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")

        # Migrate child via -p/--project from orchestrator, and verify inode preservation in 0o555 dir
        todo_ino = (child / "TODO.md").stat().st_ino
        arch_ino = (child / "TODO_ARCHIVE.md").stat().st_ino
        child.chmod(0o555)
        try:
            r_fmt = self._run([str(SCRIPT), "-p", "child", "--format"], cwd=str(orch), check=True)
            self.assertIn("formatted TODO.md, TODO_ARCHIVE.md (5 task(s) verified)", r_fmt.stdout)
            self.assertEqual((child / "TODO.md").stat().st_ino, todo_ino)
            self.assertEqual((child / "TODO_ARCHIVE.md").stat().st_ino, arch_ino)

            # Second run is idempotent (byte-for-byte identical, no rewrite needed)
            todo_v2 = (child / "TODO.md").read_text(encoding="utf-8")
            arch_v2 = (child / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
            r_idem = self._run([str(SCRIPT), "-C", str(child), "--format"], check=True)
            self.assertIn("already formatted (5 task(s) verified)", r_idem.stdout)
            self.assertEqual((child / "TODO.md").read_text(encoding="utf-8"), todo_v2)
            self.assertEqual((child / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), arch_v2)
        finally:
            child.chmod(0o755)

        expected_child_todo = (
            "### 🔵 [WIP] F1: Active legacy wip\n\n"
            "> - **Note:** started work\n\n"
            "Active wip body.\n\n"
            "---\n\n"
            "### 🎯 [NEXT] F2: Mixed v2 next card\n\n"
            "> - **Depends on:** `D1`\n"
            "> - **Note:** v2 note\n\n"
            "#### Plan\n\n"
            "- Next body.\n\n"
            "---\n\n"
            "### ⏸️ [HOLD] F3: Held legacy task\n\n"
            "> - **Depends on:** `D1 -> F1`, `B1`, `F2`\n"
            "> - **Note:** waiting on API\n\n"
            "Legacy held body.\n"
        )
        expected_child_arch = (
            "### ✅ [DONE] D1: Legacy done design\n\n"
            "> - **Note:** 2026-12-10, initial spec\n\n"
            "Design summary.\n\n"
            "---\n\n"
            "### ❌ [CANCELED] B1: Legacy canceled bug\n\n"
            "> - **Note:** 2026-12-09, duplicate\n"
        )
        self.assertEqual(todo_v2, expected_child_todo)
        self.assertEqual(arch_v2, expected_child_arch)

        # 2. Mutating a legacy v1 TODO.md automatically re-serializes all active cards to canonical v2
        mixed_dir = self.tmp / "auto_reserialize"
        mixed_dir.mkdir()
        (mixed_dir / "TODO.md").write_text(
            "# 🎯 [NEXT] F1: Legacy one — *old note*\n\nBody 1.\n\n"
            "# ⚪ [NEW] F2: Legacy two\n- Depends on: F1\n",
            encoding="utf-8",
        )
        self._run([str(SCRIPT), "-C", str(mixed_dir), "--add", "F", "New three"], check=True)
        auto_txt = (mixed_dir / "TODO.md").read_text(encoding="utf-8")
        self.assertNotIn("\n# ", "\n" + auto_txt)
        self.assertIn("### 🎯 [NEXT] F1: Legacy one\n\n> - **Note:** old note", auto_txt)
        self.assertIn("### ⚪ [NEW] F2: Legacy two\n\n> - **Depends on:** `F1`", auto_txt)
        self.assertIn("### ⚪ [NEW] F3: New three", auto_txt)
        self.assertEqual(auto_txt.count("\n\n---\n\n"), 2)

        # 3. Standalone -f/--file mode migrates without creating missing <stem>_ARCHIVE.md, and -c/--commit commits in Git
        git_dir = self.tmp / "git_fmt"
        git_dir.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(git_dir), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(git_dir), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(git_dir), check=True)
        (git_dir / "TODO.md").write_text("# 🎯 [NEXT] F1: Git legacy — *v1*\n\nBody.\n", encoding="utf-8")
        (git_dir / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        r_git_fmt = self._run([str(SCRIPT), "--format", "-c"], cwd=str(git_dir), check=True)
        self.assertIn("formatted TODO.md", r_git_fmt.stdout)
        self.assertIn("committed TODO.md", r_git_fmt.stdout)

        standalone_f = self.tmp / "shortlist.md"
        standalone_arch = self.tmp / "shortlist_ARCHIVE.md"
        standalone_f.write_text("# 🎯 [NEXT] F1: Standalone task — *quick*\n\nBody.\n", encoding="utf-8")
        self._run([str(SCRIPT), "-f", str(standalone_f), "--format"], check=True)
        self.assertFalse(standalone_arch.exists())
        self.assertIn("### 🎯 [NEXT] F1: Standalone task\n\n> - **Note:** quick\n\nBody.\n", standalone_f.read_text(encoding="utf-8"))

        # 4. Validation failure during --format rolls back and leaves original file untouched on disk
        bad_dir = self.tmp / "bad_fmt"
        bad_dir.mkdir()
        bad_orig = "# 🎯 [NEXT] F1: Broken task\n- Depends on: F99\n\nBody.\n"
        (bad_dir / "TODO.md").write_text(bad_orig, encoding="utf-8")
        r_bad = self._run([str(SCRIPT), "-C", str(bad_dir), "--format"])
        self.assertEqual(r_bad.returncode, 1)
        self.assertIn("missing task 'F99'", r_bad.stderr)
        self.assertEqual((bad_dir / "TODO.md").read_text(encoding="utf-8"), bad_orig)

        for bad_cli, exp_msg in (
            (["--format", "--unknown"], "unknown option for --format"),
            (["--format", "extra"], "usage: todo --format"),
        ):
            with self.subTest(bad_cli=bad_cli):
                r_err = self._run([str(SCRIPT), *bad_cli], cwd=str(child))
                self.assertNotEqual(r_err.returncode, 0)
                self.assertIn(exp_msg, r_err.stderr)


    def test_two_zone_archive_format_migration_idempotency_rename_and_edit(self):
        proj = self.tmp / "two_zone_cmd"
        proj.mkdir()
        (proj / "TODO.md").write_text(
            "# 🎯 [NEXT] F30: Active consumer — *ready*\n"
            "- Depends on: F24, D1\n\n"
            "Active body.\n",
            encoding="utf-8",
        )
        legacy_entries: list[str] = []
        for idx in range(24, 1, -1):
            if idx == 22:
                # Out-of-zone compact line inside top 20 migrates back to canonical v2 card
                legacy_entries.append(f"- ✅ [DONE] F{idx}: Compact inside top zone — *2026-12-18* · depends: `D1`")
            elif idx % 2 == 0:
                legacy_entries.append(
                    f"# ✅ [DONE] F{idx}: Legacy card {idx} — *2026-12-10, glob TODO*.md & `src/*.py`*\n"
                    f"- Depends on: D1\n\n"
                    f"Legacy body {idx}."
                )
            else:
                legacy_entries.append(
                    f"### ❌ [CANCELED] F{idx}: Mixed v2 card {idx}\n\n"
                    f"> - **Note:** 2026-12-09, dropped *item*\n\n"
                    f"Mixed body {idx}."
                )
        legacy_entries.append(
            "# ✅ [DONE] D1: Root legacy design — *2026-12-01, initial *spec* in `docs/*.md`*\n\n"
            "Old root body."
        )
        (proj / "TODO_ARCHIVE.md").write_text("\n\n".join(legacy_entries) + "\n", encoding="utf-8")

        # 1. --format migrates TODO.md to v2 cards and TODO_ARCHIVE.md to 20 v2 cards + 4 compact lines
        r_fmt = self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True)
        self.assertIn("formatted TODO.md, TODO_ARCHIVE.md (25 task(s) verified)", r_fmt.stdout)
        arch_txt = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertEqual(sum(1 for ln in arch_txt.splitlines() if ln.startswith("### ")), 20)
        self.assertEqual(sum(1 for ln in arch_txt.splitlines() if ln.startswith("- ")), 4)
        self.assertEqual(arch_txt.count("\n\n---\n\n"), 20)
        self.assertIn("### ✅ [DONE] F22: Compact inside top zone\n\n> - **Depends on:** `D1`", arch_txt)
        compact_block = arch_txt.split("\n\n---\n\n")[-1].splitlines()
        self.assertEqual(
            compact_block,
            [
                r"- ✅ [DONE] F4: Legacy card 4 — *2026-12-10, glob TODO\*.md & `src/*.py`* · depends: `D1`",
                r"- ❌ [CANCELED] F3: Mixed v2 card 3 — *2026-12-09, dropped \*item\**",
                r"- ✅ [DONE] F2: Legacy card 2 — *2026-12-10, glob TODO\*.md & `src/*.py`* · depends: `D1`",
                r"- ✅ [DONE] D1: Root legacy design — *2026-12-01, initial \*spec\* in `docs/*.md`*",
            ],
        )

        # Second --format pass is byte-for-byte idempotent
        r_idem = self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True)
        self.assertIn("TODO.md, TODO_ARCHIVE.md already formatted (25 task(s) verified)", r_idem.stdout)
        self.assertEqual((proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), arch_txt)

        # 2. --rename updates IDs and both v2 Depends on and compact ' · depends: ' clauses idempotently
        self._run([str(SCRIPT), "-C", str(proj), "--rename", "D1=D9", "F4=B1"], check=True)
        arch_after_ren = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("> - **Depends on:** `D9`", arch_after_ren)
        self.assertIn("> - **Depends on:** `F24`, `D9`", (proj / "TODO.md").read_text(encoding="utf-8"))
        self.assertEqual(
            arch_after_ren.split("\n\n---\n\n")[-1].splitlines(),
            [
                r"- ✅ [DONE] B1: Legacy card 4 — *2026-12-10, glob TODO\*.md & `src/*.py`* · depends: `D9`",
                r"- ❌ [CANCELED] F3: Mixed v2 card 3 — *2026-12-09, dropped \*item\**",
                r"- ✅ [DONE] F2: Legacy card 2 — *2026-12-10, glob TODO\*.md & `src/*.py`* · depends: `D9`",
                r"- ✅ [DONE] D9: Root legacy design — *2026-12-01, initial \*spec\* in `docs/*.md`*",
            ],
        )
        r_idem_ren = self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True)
        self.assertIn("already formatted", r_idem_ren.stdout)

        # 3. --edit on a compact-zone archived task keeps it compact at index >= 20 and preserves idempotency
        self._run(
            [str(SCRIPT), "-C", str(proj), "--edit", "F3", "-t", "Edited compact three", "-m", "2026-12-11, note *star*", "--depends", "D9"],
            check=True,
        )
        arch_after_edit = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn(
            r"- ❌ [CANCELED] F3: Edited compact three — *2026-12-11, note \*star\** · depends: `D9`",
            arch_after_edit.split("\n\n---\n\n")[-1].splitlines(),
        )
        self.assertEqual(arch_after_edit.count("\n\n---\n\n"), 20)
        r_idem_edit = self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True)
        self.assertIn("already formatted", r_idem_edit.stdout)

        # 4. Negative rollback: broken dependency syntax or missing ref in compact zone rolls back --format
        bad_proj = self.tmp / "two_zone_bad_fmt"
        bad_proj.mkdir()
        (bad_proj / "TODO.md").write_text("### 🎯 [NEXT] F99: Clean active\n", encoding="utf-8")
        bad_arch_orig = "\n\n".join(
            [f"# ✅ [DONE] F{i}: Card {i} — *2026-12-18*" for i in range(21, 1, -1)]
            + ["# ✅ [DONE] F1: Broken tail dep — *2026-12-18*\n- Depends on: F999\n"]
        ) + "\n"
        (bad_proj / "TODO_ARCHIVE.md").write_text(bad_arch_orig, encoding="utf-8")
        r_bad = self._run([str(SCRIPT), "-C", str(bad_proj), "--format"])
        self.assertEqual(r_bad.returncode, 1)
        self.assertIn("missing task 'F999'", r_bad.stderr)
        self.assertEqual((bad_proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), bad_arch_orig)

        # 5. --format, --rename, and --reopen on compact tasks with literal '· depends:', '— *...', and trailing '\'
        bs = chr(92)
        (proj / "TODO_ARCHIVE.md").write_text(
            (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8").rstrip()
            + "\n"
            + "### ✅ [DONE] F1: Support · depends: clause — *.pyc\n\n"
            + "> - **Depends on:** `D9`\n"
            + f"> - **Note:** 2026-12-12, verified · depends: D9 rewrite at C:{bs}\n\n"
            + "### ✅ [DONE] P1: Note-less · depends: title and — *italic* prose\n\n"
            + "### ✅ [DONE] P2: Fix — *italic* · depends: parser\n\n"
            + "> - **Depends on:** `D9`\n\n"
            + "### ✅ [DONE] P3: Support standalone pairs — *_ARCHIVE.md\n\n"
            + "> - **Depends on:** `D9`\n\n"
            + "### ✅ [DONE] P4: Document pointer deref — *ptr in C\n\n"
            + "> - **Depends on:** `D9`\n\n"
            + "### ✅ [DONE] P5: Em-dash star at end — *\n\n"
            + "### ✅ [DONE] P6: Handle literal [ in character class\n\n"
            + "> - **Depends on:** `D9`\n",
            encoding="utf-8",
        )
        self.assertIn("formatted TODO_ARCHIVE.md", self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True).stdout)
        self.assertIn("already formatted", self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True).stdout)
        self._run([str(SCRIPT), "-C", str(proj), "--rename", "D9=D15"], check=True)
        tail_after = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8").split("\n\n---\n\n")[-1].splitlines()
        self.assertIn(
            f"- ✅ [DONE] F1: Support {bs}· depends: clause — *.pyc — *2026-12-12, verified · depends: D9 rewrite at C:{bs * 2}* · depends: `D15`",
            tail_after,
        )
        self.assertIn(r"- ✅ [DONE] P1: Note-less \· depends: title and — *italic* prose", tail_after)
        self.assertIn(r"- ✅ [DONE] P2: Fix — *italic* \· depends: parser · depends: `D15`", tail_after)
        self.assertIn("- ✅ [DONE] P3: Support standalone pairs — *_ARCHIVE.md · depends: `D15`", tail_after)
        self.assertIn(r"- ✅ [DONE] P4: Document pointer deref — \*ptr in C · depends: `D15`", tail_after)
        self.assertIn("- ✅ [DONE] P5: Em-dash star at end — *", tail_after)
        self.assertIn("- ✅ [DONE] P6: Handle literal [ in character class · depends: `D15`", tail_after)
        self.assertIn("already formatted", self._run([str(SCRIPT), "-C", str(proj), "--format"], check=True).stdout)
        self._run([str(SCRIPT), "-C", str(proj), "--reopen", "P1", "P2", "P3", "P4", "P5", "P6"], check=True)
        todo_after_reopen = (proj / "TODO.md").read_text(encoding="utf-8")
        for expected_heading in (
            "### ⚪ [NEW] P1: Note-less · depends: title and — *italic* prose",
            "### ⚪ [NEW] P2: Fix — *italic* · depends: parser",
            "### ⚪ [NEW] P3: Support standalone pairs — *_ARCHIVE.md",
            "### ⚪ [NEW] P4: Document pointer deref — *ptr in C",
            "### ⚪ [NEW] P5: Em-dash star at end — *",
            "### ⚪ [NEW] P6: Handle literal [ in character class",
        ):
            self.assertIn(expected_heading, todo_after_reopen)
        self._run([str(SCRIPT), "-C", str(proj), "--check"], check=True)


    def test_transactional_mutations_rollback_and_repair_edits(self):
        repo = self.tmp / "tx_cmd_repo"
        repo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--add", "F", "Base task", "-b", "Base body."], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--add", "F", "Dependent task", "--depends", "F1", "-b", "Dep body."], cwd=str(repo), check=True)
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Seed tasks"], cwd=str(repo), check=True)

        def head_sha() -> str:
            return self._run_subprocess(["git", "rev-parse", "HEAD"], cwd=str(repo), check=True).stdout.strip()

        todo_p = repo / "TODO.md"
        arch_p = repo / "TODO_ARCHIVE.md"

        # 1. Pre-existing malformed headings (at line 1 and after valid F28) & orphan lines after ---:
        #    all mutating commands reject without dropping content, printing stdout, changing inodes, or committing.
        preexisting_cases = [
            (
                "malformed_at_top",
                b"### \xe2\x9a\xaa [NEW] F27 (Phase 1a): Top malformed\r\n"
                b"> - **Depends on:** `F28`\r\n\r\n"
                b"Important phase 1a prose.\r\n\r\n---\r\n\r\n"
                b"### \xf0\x9f\x8e\xaf [NEXT] F28: Valid task\r\n\r\nValid body.\r\n",
                "TODO.md:1: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'",
            ),
            (
                "malformed_after_valid",
                b"### \xf0\x9f\x8e\xaf [NEXT] F28: Valid task\n\nValid body.\n\n"
                b"### \xe2\x9a\xaa [NEW] F27 (Phase 1a): Trailing malformed\n"
                b"> - **Depends on:** `F27 (Phase 2)`\n\n"
                b"### \xe2\x9a\xaa [NEW] F27 (Phase 2): Second malformed\n"
                b"> - **Depends on:** `F28`\n",
                "TODO.md:5: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'",
            ),
            (
                "orphan_after_divider",
                b"### \xf0\x9f\x8e\xaf [NEXT] F28: Valid task\n\nValid body.\n\n---\n\nOrphan paragraph.\n",
                "TODO.md:7: orphan line outside task entries: Orphan paragraph.",
            ),
        ]
        mut_cmds = [
            ["--add", "F", "New item", "-c"],
            ["--add", "-q", "F", "Quiet item", "-c"],
            ["--edit", "F28", "-m", "updated note", "-c"],
            ["--append", "F28", "-b", "Appended line.", "-c"],
            ["--rename", "F28", "F30", "-c"],
            ["--format", "-c"],
        ]
        for label, raw_bytes, exp_err in preexisting_cases:
            todo_p.write_bytes(raw_bytes)
            ino_before = todo_p.stat().st_ino
            sha_before = head_sha()
            for cmd in mut_cmds:
                with self.subTest(preexisting=label, cmd=cmd):
                    proc = self._run([str(SCRIPT), *cmd], cwd=str(repo))
                    self.assertEqual(proc.returncode, 1, msg=proc.stdout)
                    self.assertEqual(proc.stdout, "")
                    self.assertIn(exp_err, proc.stderr)
                    self.assertEqual(todo_p.read_bytes(), raw_bytes)
                    self.assertEqual(todo_p.stat().st_ino, ino_before)
                    self.assertEqual(head_sha(), sha_before)

        # 2. Invalid mutations on clean CRLF/byte-exact TODO.md roll back byte-for-byte in place
        #    and remove newly created TODO_ARCHIVE.md if archive did not exist beforehand.
        arch_p.unlink()
        clean_bytes = (
            b"### \xf0\x9f\x8e\xaf [NEXT] F1: Base task\r\n\r\nBase body.\r\n\r\n---\r\n\r\n"
            b"### \xe2\x9a\xaa [NEW] F2: Dependent task\r\n\r\n> - **Depends on:** `F1`\r\n\r\nDep body.\r\n"
        )
        todo_p.write_bytes(clean_bytes)
        ino_clean = todo_p.stat().st_ino
        sha_clean = head_sha()
        rollback_cases = [
            (["--add", "F", "Missing ref", "--depends", "F99", "-c"], "missing task 'F99'"),
            (["--add", "-q", "F", "Quiet missing", "--depends", "F99"], "missing task 'F99'"),
            (["--add", "F", "Stage cycle", "--depends", "F2 -> F1", "-c"], "dependency cycle"),
            (["--edit", "F1", "--depends", "F2", "-c"], "dependency cycle"),
            (["--edit", "F1", "--depends", "F99", "-c"], "missing task 'F99'"),
            (["--edit", "F1,F999", "-m", "partial batch", "-c"], "not found"),
            (["--append", "F1,F999", "-b", "partial append", "-c"], "not found"),
        ]
        for cmd, exp_err in rollback_cases:
            with self.subTest(rollback_cmd=cmd):
                proc = self._run([str(SCRIPT), *cmd], cwd=str(repo))
                self.assertEqual(proc.returncode, 1, msg=proc.stdout)
                self.assertEqual(proc.stdout, "")
                self.assertIn(exp_err, proc.stderr)
                self.assertEqual(todo_p.read_bytes(), clean_bytes)
                self.assertEqual(todo_p.stat().st_ino, ino_clean)
                self.assertFalse(arch_p.exists())
                self.assertEqual(head_sha(), sha_clean)

        # 3. Valid repair edits succeed when post-edit state is valid (including multi-task batch repair)
        todo_p.write_text(
            "### ⚪ [NEW] F1: Broken (paren title\n"
            "> - **Depends on:** `F98`\n"
            "> - **Note:** 2026-11-18, stale sha\n\n"
            "Body one.\n\n---\n\n"
            "### ⚪ [NEW] F2: Second broken dep\n"
            "> - **Depends on:** `F99`\n\n"
            "Body two.\n",
            encoding="utf-8",
        )
        # Unrelated append that leaves broken state fails and rolls back
        broken_snap = todo_p.read_bytes()
        r_unfixed = self._run([str(SCRIPT), "--append", "F2", "-b", "Extra prose."], cwd=str(repo))
        self.assertEqual(r_unfixed.returncode, 1)
        self.assertEqual(r_unfixed.stdout, "")
        self.assertEqual(todo_p.read_bytes(), broken_snap)

        # Partial repair (clearing --depends while F1 retains unbalanced paren & stale note) rolls back
        r_partial_fix = self._run([str(SCRIPT), "--edit", "F1,F2", "--depends", ""], cwd=str(repo))
        self.assertEqual(r_partial_fix.returncode, 1)
        self.assertEqual(r_partial_fix.stdout, "")
        self.assertEqual(todo_p.read_bytes(), broken_snap)

        # Single-card repair clearing broken --depends, stale date note, and unbalanced paren together succeeds
        todo_p.write_text(
            "### ⚪ [NEW] F1: Broken (paren title\n"
            "> - **Depends on:** `F98`\n"
            "> - **Note:** 2026-11-18, stale sha\n\n"
            "Body one.\n",
            encoding="utf-8",
        )
        self._run(
            [str(SCRIPT), "--edit", "F1", "-t", "Fixed (paren) title", "-m", "", "--depends", ""],
            cwd=str(repo),
            check=True,
        )
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        # Multi-card batch repair clearing broken --depends across both F1 and F2 in one transaction succeeds
        todo_p.write_text(
            "### ⚪ [NEW] F1: Clean title one\n> - **Depends on:** `F98`\n\nBody one.\n\n---\n\n"
            "### ⚪ [NEW] F2: Clean title two\n> - **Depends on:** `F99`\n\nBody two.\n",
            encoding="utf-8",
        )
        r_batch_fix = self._run([str(SCRIPT), "--edit", "F1,F2", "--depends", ""], cwd=str(repo), check=True)
        self.assertIn("updated task F1", r_batch_fix.stdout)
        self.assertIn("updated task F2", r_batch_fix.stdout)
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        # --format repairs a mismatched status emoji on a valid HEADING_RE card
        todo_p.write_text("### ❌ [NEW] F1: Mismatched emoji card\n\nBody.\n", encoding="utf-8")
        self._run([str(SCRIPT), "--format"], cwd=str(repo), check=True)
        self.assertIn("### ⚪ [NEW] F1: Mismatched emoji card", todo_p.read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        # 4. Card-terminating '---' and archive-entry bullets inside bodies are rejected across --add, --edit, --append
        #    on both TODO.md and TODO_ARCHIVE.md without silent body truncation, while fenced blocks round-trip intact.
        self._run([str(SCRIPT), "--add", "D", "Archived target", "-b", "Original archive prose."], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--done", "D1", "-m", "archived"], cwd=str(repo), check=True)
        todo_snap = todo_p.read_bytes()
        arch_snap = arch_p.read_bytes()
        bad_bodies = [
            ("Before.\n\n---\n\nDropped tail.", "card divider in task body"),
            ("Before.\n- ✅ [DONE] F99: Compact bullet\nDropped tail.", "disallowed compact task entry F99 in task body"),
            ("Before.\n- ✅ [DONE] F27 (Phase 1a): Malformed bullet\nDropped tail.", "disallowed archive-heading bullet in task body"),
            ("Before.\n###🎯 [NEXT] F27: Spaceless heading\nDropped tail.", "disallowed '###' heading in task body"),
        ]
        for bad_b, exp_sub in bad_bodies:
            for mut in (
                ["--add", "F", "Bad body add", "-b", bad_b],
                ["--edit", "F1", "-b", bad_b],
                ["--append", "F1", "-b", bad_b],
                ["--edit", "D1", "-b", bad_b],
                ["--append", "D1", "-b", bad_b],
            ):
                with self.subTest(mut=mut[:2], target=mut[2], exp=exp_sub):
                    r_bad = self._run([str(SCRIPT), *mut], cwd=str(repo))
                    self.assertEqual(r_bad.returncode, 1, msg=r_bad.stdout)
                    self.assertEqual(r_bad.stdout, "")
                    self.assertIn(exp_sub, r_bad.stderr)
                    self.assertEqual(todo_p.read_bytes(), todo_snap)
                    self.assertEqual(arch_p.read_bytes(), arch_snap)

        fence = chr(96) * 3
        fenced_body = f"Keep intro.\n\n{fence}markdown\n---\n- ✅ [DONE] F27 (Phase 1a): Sample\n{fence}\n\nKeep outro."
        self._run([str(SCRIPT), "--edit", "D1", "-b", fenced_body], cwd=str(repo), check=True)
        self.assertIn("Keep outro.", arch_p.read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        prose_bullets_body = (
            "- ✅ All unit tests pass\n"
            "- ❌ Never force-push\n"
            "- `[REVIEW]` tasks sit ahead of `NEXT`\n"
            "- [WIP] active work item\n"
            "- [Stage 1] gate: verify passing checks\n"
            "- `[CLI]` option: prints help\n"
            "- [Note] edge case: handle empty input"
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Prose bullets task", "-b", prose_bullets_body],
            cwd=str(repo),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--append", "F2", "-b", "- [Note] F1: follow-up cross-ref"],
            cwd=str(repo),
            check=True,
        )
        self._run([str(SCRIPT), "--done", "F2", "--archive", "-m", "shipped"], cwd=str(repo), check=True)
        self._run(
            [str(SCRIPT), "--edit", "F2", "-b", prose_bullets_body + "\n- ✅ Step 1: final check"],
            cwd=str(repo),
            check=True,
        )
        arch_txt_after = arch_p.read_text(encoding="utf-8")
        self.assertIn("- [Note] edge case: handle empty input", arch_txt_after)
        self.assertIn("- ✅ Step 1: final check", arch_txt_after)
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)


if __name__ == "__main__":
    unittest.main()
