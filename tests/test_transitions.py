#!/usr/bin/env python3
"""File initialization, in-place writes, Git hooks, status transitions, and reopen tests."""

import contextlib
import os
import unittest
from unittest import mock
from tests.helpers import SCRIPT, TodoMdTestCase


class TestTransitions(TodoMdTestCase):
    def test_status_ordering_and_archive_prepend(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Hold task", "--status", "HOLD", "-b", "Hold line 1\nHold line 2"], check=True)
        self._run([str(SCRIPT), "--add", "New task", "--status", "NEW", "-b", "New line 1\nNew line 2"], check=True)
        self._run([str(SCRIPT), "--add", "Question task", "--status", "QUESTION", "-b", "Q line 1\nQ line 2"], check=True)

        # Transition F1 (HOLD) -> WIP and F2 (NEW) -> NEXT; verify TODO.md is ordered WIP -> NEXT -> QUESTION
        self._run([str(SCRIPT), "--status", "F2", "NEXT"], check=True)
        self._run([str(SCRIPT), "--status", "F1", "WIP"], check=True)
        self._run([str(SCRIPT), "--add", "Another new", "--status", "NEW", "-b", "Compact line 1\nCompact line 2"], check=True)
        self._run([str(SCRIPT), "--add", "Another hold", "--status", "HOLD", "-b", "Hold body 1\nHold body 2"], check=True)

        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertLess(todo_txt.index("F1:"), todo_txt.index("F2:"))
        self.assertLess(todo_txt.index("F2:"), todo_txt.index("F3:"))
        self.assertLess(todo_txt.index("F3:"), todo_txt.index("F4:"))
        self.assertLess(todo_txt.index("F4:"), todo_txt.index("F5:"))

        # Summary compacts NEW/HOLD even when <= 5 tasks total, while expanding WIP/NEXT/QUESTION
        r_sum = self._run([str(SCRIPT), "--overview"], check=True)
        self.assertIn("Q line 2", r_sum.stdout)
        self.assertIn("Compact line 1", r_sum.stdout)
        self.assertNotIn("Compact line 2", r_sum.stdout)
        self.assertNotIn("Hold body 2", r_sum.stdout)

        # Archiving tasks prepends newest to the top of TODO_ARCHIVE.md
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "first"], check=True)
        self._run([str(SCRIPT), "--cancel", "F5", "-m", "second"], check=True)
        arch_txt = (self.tmp / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertLess(arch_txt.index("F5:"), arch_txt.index("F1:"))

    def test_git_default_no_commit_and_opt_in_commit(self):
        self._run_subprocess(["git", "init"], check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], check=True)

        # Create a staged non-TODO file to verify todo --commit commits ONLY TODO*.md
        other_file = self.tmp / "unrelated.txt"
        other_file.write_text("unrelated staged work\n", encoding="utf-8")
        self._run_subprocess(["git", "add", "unrelated.txt"], check=True)

        # Default init does NOT git-commit
        r_init = self._run([str(SCRIPT), "--init", "Initial idea"], check=True)
        self.assertNotIn("committed", r_init.stdout)

        # Add with -c / --commit commits TODO*.md (including the initialized files)
        r_add1 = self._run([str(SCRIPT), "--add", "Task A", "-c"], check=True)
        self.assertIn("committed TODO.md, TODO_ARCHIVE.md", r_add1.stdout)

        # Verify unrelated.txt is still staged and was NOT included in the todo commit
        r_show = self._run_subprocess(["git", "show", "--name-only", "--pretty=format:", "HEAD"], check=True)
        committed_files = r_show.stdout.strip().splitlines()
        self.assertEqual(committed_files, ["TODO.md", "TODO_ARCHIVE.md"])
        r_st = self._run_subprocess(["git", "status", "--porcelain"], check=True)
        self.assertIn("A  unrelated.txt", r_st.stdout)

        # Default add without --commit does not commit
        r_add2 = self._run([str(SCRIPT), "--add", "Task B"], check=True)
        self.assertNotIn("committed", r_add2.stdout)

        # Done with --commit moves task to TODO_ARCHIVE.md and commits both files
        r_done = self._run([str(SCRIPT), "--done", "--archive", "F2", "-m", "1234567", "--commit"], check=True)
        self.assertIn("committed TODO.md, TODO_ARCHIVE.md", r_done.stdout)
        self.assertIn("Complete task F2: Task A", r_done.stdout)

        r_log = self._run_subprocess(["git", "log", "--oneline"], check=True)
        self.assertEqual(len(r_log.stdout.strip().splitlines()), 2)

    def test_non_git_directory_skips_git_subprocess(self):
        with mock.patch.object(self.todo_md_mod.subprocess, "run") as mock_run:
            self._run([str(SCRIPT), "--init", "Initial idea"], check=True)
            self._run([str(SCRIPT), "--add", "Task A", "-c"], check=True)
            self._run([str(SCRIPT), "--status", "F2", "WIP", "-c"], check=True)
            self._run([str(SCRIPT), "--done", "F2", "-c"], check=True)
            self.assertEqual(mock_run.call_count, 0)

        # Subdirectory inside a git worktree / submodule (.git file or ancestor .git dir) still runs git
        git_root = self.tmp / "repo"
        sub_dir = git_root / "nested" / "sub"
        sub_dir.mkdir(parents=True)
        self._run_subprocess(["git", "init"], cwd=str(git_root), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(git_root), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(git_root), check=True)
        r_sub = self._run([str(SCRIPT), "--init", "Subproject", "-c"], cwd=str(sub_dir), check=True)
        self.assertIn("committed TODO.md, TODO_ARCHIVE.md", r_sub.stdout)

        # GIT_DIR / GIT_WORK_TREE override without .git in ancestor path still invokes git
        ext_git = self.tmp / "detached_git_dir"
        work_tree = self.tmp / "detached_work_tree"
        work_tree.mkdir()
        self._run_subprocess(
            ["git", f"--git-dir={ext_git}", f"--work-tree={work_tree}", "init"],
            check=True,
        )
        self._run_subprocess(
            ["git", f"--git-dir={ext_git}", "config", "user.name", "Test User"],
            check=True,
        )
        self._run_subprocess(
            ["git", f"--git-dir={ext_git}", "config", "user.email", "test@example.com"],
            check=True,
        )
        git_env = dict(os.environ, GIT_DIR=str(ext_git), GIT_WORK_TREE=str(work_tree))
        r_env = self._run(
            [str(SCRIPT), "--init", "Detached repo", "-c"],
            cwd=str(work_tree),
            env=git_env,
            check=True,
        )
        self.assertIn("committed TODO.md, TODO_ARCHIVE.md", r_env.stdout)

    def test_upstream_sync_before_mutation(self):
        def git(cwd, *args):
            return self._run_subprocess(["git", *args], cwd=str(cwd), check=True)

        def tmd(cwd, *args, **kwargs):
            return self._run([str(SCRIPT), *args], cwd=str(cwd), **kwargs)

        def identify(cwd):
            git(cwd, "config", "user.name", "Test User")
            git(cwd, "config", "user.email", "test@example.com")

        no_pull = dict(os.environ, TODO_MD_NO_GIT_PULL="1")
        remote = self.tmp / "remote.git"
        repo_a = self.tmp / "a"
        repo_b = self.tmp / "b"
        remote.mkdir()
        repo_a.mkdir()
        git(remote, "init", "--bare")
        git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
        git(repo_a, "init")
        git(repo_a, "symbolic-ref", "HEAD", "refs/heads/main")
        identify(repo_a)
        git(repo_a, "remote", "add", "origin", str(remote))
        (repo_a / "code.txt").write_text("code\n", encoding="utf-8")
        git(repo_a, "add", "code.txt")
        git(repo_a, "commit", "-m", "Add code")
        tmd(repo_a, "--init", input="", check=True)
        tmd(repo_a, "--add", "Task A", "-c", check=True)
        git(repo_a, "push", "-u", "origin", "main")
        git(self.tmp, "clone", str(remote), "b")
        identify(repo_b)

        # Upstream moved ahead: the mutation pulls first, so the new ID is not a duplicate
        tmd(repo_a, "--add", "Task B", "-c", check=True)
        git(repo_a, "push")
        r_c = tmd(repo_b, "--add", "Task C", "-c", check=True)
        self.assertIn("added F3", r_c.stdout)
        self.assertIn("Task B", (repo_b / "TODO.md").read_text(encoding="utf-8"))
        git(repo_b, "push")

        # Uncommitted tracked code changes or earlier uncommitted TODO*.md mutation: sync is skipped
        git(repo_b, "config", "pull.rebase", "true")
        (repo_b / "code.txt").write_text("dirty\n", encoding="utf-8")
        tmd(repo_a, "--add", "Task D", "-c", check=True)
        git(repo_a, "push")
        r_e = tmd(repo_b, "--add", "Task E", check=True)
        self.assertIn("added F4", r_e.stdout)
        self.assertNotIn("Task D", (repo_b / "TODO.md").read_text(encoding="utf-8"))
        # Clean code.txt while TODO.md remains dirty from the uncommitted batch: sync is still skipped
        git(repo_b, "checkout", "--", "code.txt")
        r_e2 = tmd(repo_b, "--promote", "F4", check=True)
        self.assertIn("promoted F4", r_e2.stdout)
        self.assertNotIn("Task D", (repo_b / "TODO.md").read_text(encoding="utf-8"))

        # Diverged branch: fail fast without touching TODO.md; TODO_MD_NO_GIT_PULL skips the sync
        git(repo_b, "checkout", "--", ".")
        tmd(repo_b, "--add", "Local F", "-c", env=no_pull, check=True)
        r_div = tmd(repo_b, "--add", "Task G", "-c")
        self.assertNotEqual(r_div.returncode, 0, msg=r_div.stdout)
        self.assertIn("git pull --ff-only failed", r_div.stderr)
        self.assertNotIn("Task G", (repo_b / "TODO.md").read_text(encoding="utf-8"))
        r_skip = tmd(repo_b, "--add", "Task G", env=no_pull)
        self.assertEqual(r_skip.returncode, 0, msg=r_skip.stderr)

    def test_forbid_implicit_reopen_and_reopen_command(self):
        ws = self.tmp / "ws"
        ws.mkdir()
        proj = ws / "proj"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Done task", "-b", "Body 1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Canceled task", "-b", "Body 2"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Second done", "-b", "Body 3"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Second canceled", "-b", "Body 4"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F1", "-m", "abc1234"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F2", "-m", "obsolete"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F3", "-m", "def5678"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F4", "-m", "wontfix"], cwd=str(proj), check=True)

        todo_before = (proj / "TODO.md").read_text(encoding="utf-8")
        arch_before = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")

        # Reject implicit reopening via status / next and reject re-archiving
        reject_cases = [
            (["--status", "F1", "WIP"], "DONE", "abc1234"),
            (["--status", "F1", "NEW"], "DONE", "abc1234"),
            (["--promote", "F1"], "DONE", "abc1234"),
            (["--status", "F2", "HOLD"], "CANCELED", "obsolete"),
            (["--promote", "F2"], "CANCELED", "obsolete"),
            (["--done", "F1"], "DONE", "abc1234"),
            (["--cancel", "F1"], "DONE", "abc1234"),
            (["--done", "--archive", "F1"], "DONE", "abc1234"),
            (["--status", "F1", "DONE"], "DONE", "abc1234"),
            (["--status", "F2", "CANCELED"], "CANCELED", "obsolete"),
        ]
        for args, exp_status, exp_note in reject_cases:
            with self.subTest(args=args):
                proc = self._run([str(SCRIPT), *args], cwd=str(proj))
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)
                self.assertIn(exp_status, proc.stderr)
                self.assertIn(exp_note, proc.stderr)
                self.assertIn("--reopen", proc.stderr)
                self.assertIn("reopen", proc.stderr)

        self.assertEqual((proj / "TODO.md").read_text(encoding="utf-8"), todo_before)
        self.assertEqual((proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), arch_before)

        # Read/audit commands continue to work on archived tasks
        for cmd in ([str(SCRIPT), "F1"], [str(SCRIPT), "--show", "F1"]):
            r_read = self._run(cmd, cwd=str(proj), check=True)
            self.assertTrue(r_read.stdout.strip())

        # status --reopen clears prior closing note unless -m is provided
        r_reopen_wip = self._run([str(SCRIPT), "--status", "F1", "WIP", "--reopen"], cwd=str(proj), check=True)
        self.assertIn("moved F1 ([WIP])", r_reopen_wip.stdout)
        todo_after_f1 = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F1: Done task\n", todo_after_f1)
        self.assertNotIn("abc1234", todo_after_f1)
        self.assertNotIn("F1:", (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8"))

        # next --reopen with -m replaces closing note
        self._run([str(SCRIPT), "--promote", "F2", "--reopen", "-m", "retrying"], cwd=str(proj), check=True)
        todo_after_f2 = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F2: Canceled task\n\n> - **Note:** retrying", todo_after_f2)
        self.assertNotIn("obsolete", todo_after_f2)

        # reopen defaults to NEW and clears closing note; --status and -m customize it
        (ws / ".todo_projects").write_text("proj\n", encoding="utf-8")
        self._run([str(SCRIPT), "--reopen", "proj:F3"], cwd=str(ws), check=True)
        todo_after_f3 = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### ⚪ [NEW] F3: Second done\n", todo_after_f3)
        self.assertNotIn("def5678", todo_after_f3)

        self._run([str(SCRIPT), "--reopen", "F4", "--status", "HOLD", "-m", "paused"], cwd=str(proj), check=True)
        todo_after_f4 = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### ⏸️ [HOLD] F4: Second canceled\n\n> - **Note:** paused", todo_after_f4)
        self.assertNotIn("wontfix", todo_after_f4)

        # Reopening an already-active task or passing an archive status to reopen fails explicitly with actionable hints
        r_active = self._run([str(SCRIPT), "--reopen", "F3"], cwd=str(proj))
        self.assertEqual(r_active.returncode, 1, msg=r_active.stderr)
        self.assertIn("task F3 is already active ([NEW] in TODO.md)", r_active.stderr)
        self.assertIn("use 'todo --status F3 <STATUS>' or 'todo --promote F3'", r_active.stderr)
        r_bad_st = self._run([str(SCRIPT), "--reopen", "F3", "--status", "DONE"], cwd=str(proj))
        self.assertNotEqual(r_bad_st.returncode, 0, msg=r_bad_st.stderr)
        self.assertIn("active status", r_bad_st.stderr)

        self._run([str(SCRIPT), "--check"], cwd=str(proj), check=True)

    def test_reopen_review_tasks_next_shorthand_mixed_batches_and_active_hints(self):
        proj = self.tmp / "reopen_review"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        for title in ("Existing wip", "First review", "Second review", "Existing next", "Archived done", "Archived canceled"):
            self._run([str(SCRIPT), "--add", title], cwd=str(proj), check=True)

        self._run([str(SCRIPT), "--status", "F1", "WIP", "-m", "in flight"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "F2", "-m", "ready for review"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "F3", "-m", "second review note"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--status", "F4", "NEXT"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F5", "-m", "sha5555"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F6", "-m", "dropped"], cwd=str(proj), check=True)

        # 1. Conflicting --next and --status <S> (<S> != NEXT) rejected without mutating TODO.md
        todo_before_conflict = (proj / "TODO.md").read_text(encoding="utf-8")
        for conflict_args in (
            ["--reopen", "F2", "--next", "--status", "WIP"],
            ["--reopen", "F2", "-s", "HOLD", "--next"],
            ["--reopen", "F2", "--status=NEW", "--next"],
        ):
            with self.subTest(conflict_args=conflict_args):
                r_conf = self._run([str(SCRIPT), *conflict_args], cwd=str(proj))
                self.assertNotEqual(r_conf.returncode, 0, msg=r_conf.stdout)
                self.assertIn("cannot combine --next with --status", r_conf.stderr)
        self.assertEqual((proj / "TODO.md").read_text(encoding="utf-8"), todo_before_conflict)

        # 2. Default --reopen on [REVIEW] resolves to WIP, promotes to top of TODO.md, and clears prior heading note
        r_def = self._run([str(SCRIPT), "--reopen", "F2"], cwd=str(proj), check=True)
        self.assertIn("promoted F2 ([WIP]) to top of TODO.md", r_def.stdout)
        todo_after_def = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F2: First review\n", todo_after_def)
        self.assertNotIn("ready for review", todo_after_def)
        self.assertLess(todo_after_def.index("F2: First review"), todo_after_def.index("F1: Existing wip"))

        # 3. --reopen on [REVIEW] with -m replaces prior heading note; --next promotes to top of NEXT tier
        self._run([str(SCRIPT), "--done", "F2", "-m", "review pass 2"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--reopen", "F2", "-m", "reworking feedback"], cwd=str(proj), check=True)
        self.assertIn("### 🔵 [WIP] F2: First review\n\n> - **Note:** reworking feedback", (proj / "TODO.md").read_text(encoding="utf-8"))
        self.assertNotIn("review pass 2", (proj / "TODO.md").read_text(encoding="utf-8"))

        r_next = self._run([str(SCRIPT), "--reopen", "F3", "--next"], cwd=str(proj), check=True)
        self.assertIn("promoted F3 ([NEXT]) to top of TODO.md", r_next.stdout)
        todo_after_next = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F3: Second review\n", todo_after_next)
        self.assertNotIn("second review note", todo_after_next)
        self.assertLess(todo_after_next.index("F3: Second review"), todo_after_next.index("F4: Existing next"))

        # Non-conflicting --next + --status NEXT and explicit -s / --status on [REVIEW]
        self._run([str(SCRIPT), "--done", "F3", "-m", "back to review"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--reopen", "F3", "--next", "--status", "NEXT", "-m", "aligned next"], cwd=str(proj), check=True)
        self.assertIn("### 🎯 [NEXT] F3: Second review\n\n> - **Note:** aligned next", (proj / "TODO.md").read_text(encoding="utf-8"))

        self._run([str(SCRIPT), "--done", "F3", "-m", "review before hold"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--reopen", "F3", "-s", "HOLD", "-m", "waiting on dependency"], cwd=str(proj), check=True)
        self.assertIn("### ⏸️ [HOLD] F3: Second review\n\n> - **Note:** waiting on dependency", (proj / "TODO.md").read_text(encoding="utf-8"))

        # 4. Mixed batch ([REVIEW] + archived DONE + archived CANCELED) resolves per-task defaults (WIP vs NEW)
        self._run([str(SCRIPT), "--done", "F3", "-m", "batch review note"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--reopen", "F3,F5", "F6"], cwd=str(proj), check=True)
        todo_mixed = (proj / "TODO.md").read_text(encoding="utf-8")
        arch_mixed = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("### 🔵 [WIP] F3: Second review\n", todo_mixed)
        self.assertIn("### ⚪ [NEW] F5: Archived done\n", todo_mixed)
        self.assertIn("### ⚪ [NEW] F6: Archived canceled\n", todo_mixed)
        for stale_note in ("batch review note", "sha5555", "dropped"):
            self.assertNotIn(stale_note, todo_mixed)
        self.assertEqual(arch_mixed.strip(), "")
        self.assertLess(todo_mixed.index("F3: Second review"), todo_mixed.index("F2: First review"))

        # Mixed batch with --next promotes both archived and [REVIEW] tasks to NEXT
        self._run([str(SCRIPT), "--done", "F3", "-m", "rev"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--cancel", "F6", "-m", "canc"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--reopen", "F3", "F6", "--next"], cwd=str(proj), check=True)
        todo_mixed_next = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F3: Second review\n", todo_mixed_next)
        self.assertIn("### 🎯 [NEXT] F6: Archived canceled\n", todo_mixed_next)

        # 5. Actionable rejection hints across all non-REVIEW active statuses (WIP, NEXT, QUESTION, NEW, HOLD)
        active_dir = self.tmp / "active_hints"
        active_dir.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(active_dir), check=True)
        active_statuses = ("WIP", "NEXT", "QUESTION", "NEW", "HOLD")
        for idx, st in enumerate(active_statuses, 1):
            self._run([str(SCRIPT), "--add", f"Task in {st}", "--status", st], cwd=str(active_dir), check=True)

        todo_active_snap = (active_dir / "TODO.md").read_text(encoding="utf-8")
        for idx, st in enumerate(active_statuses, 1):
            tid = f"F{idx}"
            with self.subTest(active_status=st, mode="default"):
                r_bare = self._run([str(SCRIPT), "--reopen", tid], cwd=str(active_dir))
                self.assertEqual(r_bare.returncode, 1)
                self.assertIn(f"task {tid} is already active ([{st}] in TODO.md)", r_bare.stderr)
                self.assertIn(f"use 'todo --status {tid} <STATUS>' or 'todo --promote {tid}'", r_bare.stderr)
            with self.subTest(active_status=st, mode="explicit_status"):
                r_exp = self._run([str(SCRIPT), "--reopen", tid, "--status", "WIP"], cwd=str(active_dir))
                self.assertEqual(r_exp.returncode, 1)
                self.assertIn(f"use 'todo --status {tid} WIP'", r_exp.stderr)
            with self.subTest(active_status=st, mode="next_flag"):
                r_nxt = self._run([str(SCRIPT), "--reopen", tid, "--next"], cwd=str(active_dir))
                self.assertEqual(r_nxt.returncode, 1)
                self.assertIn(f"use 'todo --status {tid} NEXT' or 'todo --promote {tid}'", r_nxt.stderr)

        # Custom prog_name() is reflected in actionable rejection hints
        r_prog = self._run_in_process(["/usr/local/bin/todo-custom", "-C", str(active_dir), "--reopen", "F1", "-s", "HOLD"])
        self.assertEqual(r_prog.returncode, 1)
        self.assertIn("todo-custom: task F1 is already active ([WIP] in TODO.md); use 'todo-custom --status F1 HOLD'", r_prog.stderr)
        self.assertEqual((active_dir / "TODO.md").read_text(encoding="utf-8"), todo_active_snap)

    def test_auto_file_creation_archive_optional_mutations_and_git_hook_skipping(self):
        # 1. Auto-creation of parent directories and both active & archive files on first --add and --init
        auto_dir = self.tmp / "auto_parent" / "default_repo"
        self._run([str(SCRIPT), "-C", str(auto_dir), "--add", "F", "First task in new dir", "--next"], check=True)
        self.assertTrue((auto_dir / "TODO.md").is_file())
        self.assertTrue((auto_dir / "TODO_ARCHIVE.md").is_file())

        missing_c_init = self.tmp / "missing_c_init_dir"
        self._run(
            [str(SCRIPT), "-C", str(missing_c_init), "-f", "plan.md", "--init", "Initial custom plan"],
            check=True,
        )
        self.assertTrue((missing_c_init / "plan.md").is_file())
        self.assertTrue((missing_c_init / "plan_ARCHIVE.md").is_file())

        missing_c_add = self.tmp / "missing_c_add_dir"
        self._run(
            [str(SCRIPT), "-C", str(missing_c_add), "-f", "nested/shortlist.md", "--add", "F", "Task in missing -C dir", "--next"],
            check=True,
        )
        self.assertTrue((missing_c_add / "nested" / "shortlist.md").is_file())
        self.assertTrue((missing_c_add / "nested" / "shortlist_ARCHIVE.md").is_file())

        custom_file = self.tmp / "custom_nested" / "sub" / "shortlist.md"
        custom_arch = self.tmp / "custom_nested" / "sub" / "shortlist_ARCHIVE.md"
        self._run([str(SCRIPT), "-f", str(custom_file), "--add", "F", "Shortlist task 1", "--next"], check=True)
        self.assertTrue(custom_file.is_file())
        self.assertTrue(custom_arch.is_file())
        self._run([str(SCRIPT), "-f", str(custom_file), "--add", "D", "Shortlist design 1"], check=True)

        # 2. Delete archive file: in-file mutations (--edit, --append, --rename, --status, --promote, first-step --done -> REVIEW)
        # succeed without creating the archive file
        custom_arch.unlink()
        self.assertFalse(custom_arch.exists())

        self._run([str(SCRIPT), "-f", str(custom_file), "--edit", "F1", "-t", "Shortlist task 1 edited"], check=True)
        self._run([str(SCRIPT), "-f", str(custom_file), "--append", "F1", "-b", "- Subpoint A"], check=True)
        self._run([str(SCRIPT), "-f", str(custom_file), "--rename", "F1", "F5"], check=True)
        self._run([str(SCRIPT), "-f", str(custom_file), "--status", "F5", "WIP"], check=True)
        self._run([str(SCRIPT), "-f", str(custom_file), "--promote", "F5"], check=True)
        self._run([str(SCRIPT), "-f", str(custom_file), "--done", "F5", "-m", "ready for review"], check=True)
        self.assertFalse(custom_arch.exists())
        self.assertIn("### 🔎 [REVIEW] F5: Shortlist task 1 edited", custom_file.read_text(encoding="utf-8"))

        # 3. Archiving transitions (second-step --done on REVIEW, --done on D*, --done --archive, --cancel)
        # automatically create the paired archive file beside the active file
        self._run([str(SCRIPT), "-f", str(custom_file), "--done", "F5"], check=True)
        self.assertTrue(custom_arch.is_file())
        self.assertIn("### ✅ [DONE] F5: Shortlist task 1 edited", custom_arch.read_text(encoding="utf-8"))

        custom_arch.unlink()
        self._run([str(SCRIPT), "-f", str(custom_file), "--done", "D1", "-m", "design done"], check=True)
        self.assertTrue(custom_arch.is_file())
        self.assertIn("### ✅ [DONE] D1: Shortlist design 1", custom_arch.read_text(encoding="utf-8"))

        self._run([str(SCRIPT), "-f", str(custom_file), "--add", "F", "To cancel"], check=True)
        custom_arch.unlink()
        self._run([str(SCRIPT), "-f", str(custom_file), "--cancel", "F1", "-m", "dropped"], check=True)
        self.assertTrue(custom_arch.is_file())
        self.assertIn("### ❌ [CANCELED] F1: To cancel", custom_arch.read_text(encoding="utf-8"))

        # Reopen from custom archive back to custom active file
        self._run([str(SCRIPT), "-f", str(custom_file), "--reopen", "F1", "--status", "NEXT"], check=True)
        self.assertIn("### 🎯 [NEXT] F1: To cancel", custom_file.read_text(encoding="utf-8"))

        # 4. Git hooks skipped for untracked non-standard -f <path> inside a Git work tree,
        # and enabled when explicitly tracked by Git
        git_repo = self.tmp / "git_custom_file_repo"
        git_repo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(git_repo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(git_repo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(git_repo), check=True)
        self._run([str(SCRIPT), "--init", "-c"], cwd=str(git_repo), check=True)

        untracked_shortlist = git_repo / "shortlist.md"
        r_untracked = self._run(
            [str(SCRIPT), "-f", str(untracked_shortlist), "--add", "F", "Ad-hoc task", "-c"],
            cwd=str(git_repo),
            check=True,
        )
        self.assertNotIn("committed", r_untracked.stdout)

        # Once explicitly tracked with git add, -c commits the custom task file pair
        self._run_subprocess(["git", "add", "shortlist.md"], cwd=str(git_repo), check=True)
        r_tracked = self._run(
            [str(SCRIPT), "-f", str(untracked_shortlist), "--add", "F", "Tracked shortlist task", "-c"],
            cwd=str(git_repo),
            check=True,
        )
        self.assertIn("committed shortlist.md", r_tracked.stdout)

        # Mutating <project>:<ID> with -c while -f shortlist.md is active in the same git repo commits TODO.md
        (git_repo / ".todo_projects").write_text(".\n", encoding="utf-8")
        self._run([str(SCRIPT), "--add", "F", "Repo canonical task", "-c"], cwd=str(git_repo), check=True)
        r_proj_commit = self._run(
            [
                str(SCRIPT),
                "-f",
                str(untracked_shortlist),
                "--edit",
                f"{git_repo.name}:F1",
                "-t",
                "Repo canonical task edited",
                "-c",
            ],
            cwd=str(git_repo),
            check=True,
        )
        self.assertIn("committed TODO.md", r_proj_commit.stdout)

    def test_in_place_writes_preserve_inodes_inside_readonly_parent_directory(self):
        tickets_dir = self.tmp / "readonly_tickets"
        tickets_dir.mkdir()
        todo_p = tickets_dir / "TODO.md"
        arch_p = tickets_dir / "TODO_ARCHIVE.md"
        self._run([str(SCRIPT), "-C", str(tickets_dir), "--init"], check=True)
        todo_ino = todo_p.stat().st_ino
        arch_ino = arch_p.stat().st_ino

        # Lock parent directory to 0o555 (simulating file-level bind mounts inside read-only ~/tickets/)
        tickets_dir.chmod(0o555)
        try:
            # --add
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--add", "F", "Ticket one", "-b", "Initial body"], check=True)
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--add", "F", "Ticket two"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)
            self.assertEqual(arch_p.stat().st_ino, arch_ino)

            # --status & --promote
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--status", "F1", "WIP", "-m", "working"], check=True)
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--promote", "F2", "-m", "up next"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)

            # --edit & --append
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--edit", "F1", "-t", "Ticket one edited", "--depends", "F2"], check=True)
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--append", "F1", "-b", "- Appended line"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)

            # --rename
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--rename", "F2", "F9"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)
            self.assertIn("> - **Depends on:** `F9`", todo_p.read_text(encoding="utf-8"))

            # --done (active -> REVIEW -> DONE archive)
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--done", "F9", "-m", "review ready"], check=True)
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--done", "F9", "-m", "merged"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)
            self.assertEqual(arch_p.stat().st_ino, arch_ino)
            self.assertIn("### ✅ [DONE] F9:", arch_p.read_text(encoding="utf-8"))

            # --reopen
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--reopen", "F9", "--status", "NEXT"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)
            self.assertEqual(arch_p.stat().st_ino, arch_ino)

            # --cancel
            self._run([str(SCRIPT), "-C", str(tickets_dir), "--cancel", "F9", "-m", "obsolete"], check=True)
            self.assertEqual(todo_p.stat().st_ino, todo_ino)
            self.assertEqual(arch_p.stat().st_ino, arch_ino)
            self.assertIn("### ❌ [CANCELED] F9:", arch_p.read_text(encoding="utf-8"))
        finally:
            tickets_dir.chmod(0o755)

    def test_multi_id_status_transitions_review_lifecycle_and_single_sync(self):
        proj = self.tmp / "multi_tr"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        for title in ("First", "Second", "Third", "Fourth"):
            self._run([str(SCRIPT), "--add", title], cwd=str(proj), check=True)

        with mock.patch.object(self.todo_md_mod, "_sync_upstream") as m_sync:
            self._run([str(SCRIPT), "--promote", "F1", "F2"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 1)

            self._run([str(SCRIPT), "--status", "F1,F2", "WIP", "-m", "active"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 2)

            # First --done on non-D* tasks transitions them to REVIEW in TODO.md without a completion date
            self._run([str(SCRIPT), "--done", "F1", "F2", "-m", "done batch"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 3)

            todo_mid = (proj / "TODO.md").read_text(encoding="utf-8")
            self.assertIn("### 🔎 [REVIEW] F1: First\n\n> - **Note:** done batch", todo_mid)
            self.assertIn("### 🔎 [REVIEW] F2: Second\n\n> - **Note:** done batch", todo_mid)

            # Second --done (or --done REVIEW) moves REVIEW tasks to TODO_ARCHIVE.md as DONE with YYYY-MM-DD date
            self._run([str(SCRIPT), "--done", "REVIEW"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 4)

            self._run([str(SCRIPT), "--cancel", "F3,F4", "-m", "drop batch"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 5)

            self._run([str(SCRIPT), "--reopen", "F1", "F3", "--status", "NEXT", "-m", "back"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 6)

        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        arch_txt = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F1: First\n\n> - **Note:** back", todo_txt)
        self.assertIn("### 🎯 [NEXT] F3: Third\n\n> - **Note:** back", todo_txt)
        self.assertIn("\n\n---\n\n", todo_txt)
        self.assertRegex(arch_txt, r"### ✅ \[DONE\] F2: Second\n\n> - \*\*Note:\*\* \d{4}-\d{2}-\d{2}, done batch")
        self.assertRegex(arch_txt, r"### ❌ \[CANCELED\] F4: Fourth\n\n> - \*\*Note:\*\* \d{4}-\d{2}-\d{2}, drop batch")
        self.assertIn("\n\n---\n\n", arch_txt)

        # Repeated task IDs and `--done <ID> REVIEW` when <ID> is already in REVIEW deduplicate targets cleanly
        r_dup_prom = self._run([str(SCRIPT), "--promote", "F1,F1", "f1"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_prom.stdout.count("F1"), 1, msg=r_dup_prom.stdout)
        r_dup_st = self._run([str(SCRIPT), "--status", "F1,f1", "WIP", "-m", "dedup wip"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_st.stdout.count("F1"), 1, msg=r_dup_st.stdout)
        # Repeated ID on --done transitions WIP -> REVIEW once (without double-stepping to DONE)
        r_dup_done1 = self._run([str(SCRIPT), "--done", "F1,F1", "-m", "ready for review"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_done1.stdout.count("F1"), 1, msg=r_dup_done1.stdout)
        self.assertIn("### 🔎 [REVIEW] F1: First", (proj / "TODO.md").read_text(encoding="utf-8"))
        # `--done F1 REVIEW` when F1 is already in REVIEW archives F1 once without failing on a second pass
        r_done_rev = self._run([str(SCRIPT), "--done", "F1", "REVIEW", "-m", "reviewed"], cwd=str(proj), check=True)
        self.assertEqual(r_done_rev.stdout.count("F1"), 1, msg=r_done_rev.stdout)
        r_dup_cancel = self._run([str(SCRIPT), "--cancel", "F3,F3", "-m", "dup cancel"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_cancel.stdout.count("F3"), 1, msg=r_dup_cancel.stdout)
        r_dup_reopen = self._run([str(SCRIPT), "--reopen", "F1,f1", "F3,F3", "--status", "NEXT", "-m", "reopened once"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_reopen.stdout.count("F1"), 1, msg=r_dup_reopen.stdout)
        self.assertEqual(r_dup_reopen.stdout.count("F3"), 1, msg=r_dup_reopen.stdout)

        # Active L* tasks route through REVIEW on first --done (keeping dependents blocked), while D* archives directly
        tmd = lambda *a: self._run([str(SCRIPT), *a], cwd=str(proj), check=True)
        for spec in ("L|Update rule|--next", "F|Rule dependent|--next|--depends|L1", "L|Fast-track rule|--status|WIP",
                     "F|Archive dependent|--next|--depends|L2", "D|Design task|--next", "F|Design dependent|--next|--depends|D1"):
            tmd("--add", *spec.split("|"))
        r_l1 = tmd("--done", "L1", "-m", "drafted rule")
        self.assertIn("updated L1 -> [REVIEW] in TODO.md", r_l1.stdout)
        self.assertNotIn("Unblocked:", r_l1.stdout)
        self.assertIn("### 🔎 [REVIEW] L1: Update rule\n\n> - **Note:** drafted rule", (proj / "TODO.md").read_text(encoding="utf-8"))
        self.assertNotIn("L1:", (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8"))
        self.assertNotIn("F5", self._row_refs(tmd("-r").stdout))
        self.assertIn("L1 🔎 [REVIEW]", tmd("F5").stdout)
        self.assertIn("Unblocked: F5", tmd("--done", "L1", "-m", "approved").stdout)
        self.assertIn("F5", self._row_refs(tmd("-r").stdout))
        self.assertIn("Unblocked: F6", tmd("--done", "--archive", "L2", "-m", "direct").stdout)
        self.assertIn("F6", self._row_refs(tmd("-r").stdout))
        self.assertIn("Unblocked: F7", tmd("--done", "D1", "-m", "adr").stdout)
        self.assertIn("F7", self._row_refs(tmd("-r").stdout))
        (proj / "TODO.md").write_text((proj / "TODO.md").read_text(encoding="utf-8").rstrip() + "\n\n---\n\n### 🎯 [NEXT] L3: Legacy rule\n\n> - **Note:** 2026-12-01, legacy\n", encoding="utf-8")
        self.assertIn("moved L3 ([DONE]) from TODO.md -> TODO_ARCHIVE.md", tmd("--done", "L3").stdout)
        todo_final, arch_final = (proj / "TODO.md").read_text(encoding="utf-8"), (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        for archived_id in ("L1:", "L2:", "D1:", "L3:"):
            self.assertNotIn(archived_id, todo_final)
        self.assertRegex(arch_final, r"### ✅ \[DONE\] L1: Update rule\n\n> - \*\*Note:\*\* \d{4}-\d{2}-\d{2}, approved")
        for card_hdr in ("### ✅ [DONE] L2: Fast-track rule", "### ✅ [DONE] D1: Design task", "### ✅ [DONE] L3: Legacy rule"):
            self.assertIn(card_hdr, arch_final)
        tmd("--check")

        # BrokenPipeError in main([...]) exits 0 cleanly without redirecting host OS stdout fd 1
        fd1_before = (os.fstat(1).st_dev, os.fstat(1).st_ino)
        with mock.patch.object(self.todo_md_mod, "_dispatch", side_effect=BrokenPipeError()), mock.patch.object(self.todo_md_mod.os, "dup2", wraps=os.dup2) as m_dup2:
            self.assertEqual(self.todo_md_mod.main([]), 0)
        m_dup2.assert_not_called()
        self.assertEqual((os.fstat(1).st_dev, os.fstat(1).st_ino), fd1_before)
        with (self.tmp / "stdout_probe.txt").open("w+", encoding="utf-8") as tmp_stdout:
            tmp_fd = tmp_stdout.fileno()
            tmp_before = (os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino)
            with contextlib.redirect_stdout(tmp_stdout), mock.patch.object(self.todo_md_mod, "_dispatch", side_effect=BrokenPipeError()):
                self.assertEqual(self.todo_md_mod.main(["--list"]), 0)
                self.assertEqual((os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino), tmp_before)
                os.write(tmp_fd, b"intact")
                tmp_stdout.seek(0)
                self.assertEqual(tmp_stdout.read(), "intact")
                self.assertEqual(self.todo_md_mod.main(None), 0)
                devnull_stat = os.stat(os.devnull)
                self.assertEqual((os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino), (devnull_stat.st_dev, devnull_stat.st_ino))
        self.assertEqual((os.fstat(1).st_dev, os.fstat(1).st_ino), fd1_before)


    def test_reopen_compact_archived_tasks_recovers_git_body_and_handles_missing_or_shallow_git(self):
        mod = self.todo_md_mod
        repo = self.tmp / "reopen_git_compact"
        repo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)

        top_cards = [
            f"### ✅ [DONE] H{idx}: Top zone card {idx}\n\n> - **Note:** 2026-12-18\n\nTop card body {idx}."
            for idx in range(20, 0, -1)
        ]
        top_zone_prefix = "\n\n---\n\n".join(top_cards) + "\n\n---\n\n"

        # Commit 1: F2 has its full body in TODO.md; F1 has its full body in TODO_ARCHIVE.md
        (repo / "TODO.md").write_text(
            "### 🔎 [REVIEW] F2: Direct compact from active\n\n"
            "Direct active body line 1.\n"
            "Direct active body line 2.\n",
            encoding="utf-8",
        )
        (repo / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F1: Compacted from archive\n\n"
            "> - **Depends on:** `D1`\n"
            "> - **Note:** 2026-12-17, sha111\n\n"
            "Archived card body line 1.\n"
            "Archived card body line 2.\n\n"
            "---\n\n"
            "- ✅ [DONE] D1: Base design — *2026-12-16*\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Initial active and archive cards"], cwd=str(repo), check=True)

        # Commit 2: top 20 full v2 cards + 4 compact single-line entries at indices 20..23
        compact_tail = (
            "- ✅ [DONE] F2: Direct compact from active — *2026-12-18, sha222*\n"
            "- ✅ [DONE] F1: Compacted from archive — *2026-12-17, sha111* · depends: `D1`\n"
            "- ❌ [CANCELED] B1: Remaining compact — *2026-12-15, dropped* · depends: `D1`\n"
            "- ✅ [DONE] D1: Base design — *2026-12-16*\n"
        )
        two_zone_arch = top_zone_prefix + compact_tail
        (repo / "TODO.md").write_text("", encoding="utf-8")
        (repo / "TODO_ARCHIVE.md").write_text(two_zone_arch, encoding="utf-8")
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Two-zone archive entries"], cwd=str(repo), check=True)

        # Create a shallow --depth 1 clone and a .git-less copy before mutating repo
        shallow_repo = self.tmp / "shallow_compact_clone"
        self._run_subprocess(
            ["git", "clone", "--depth", "1", f"file://{repo.resolve()}", str(shallow_repo)],
            check=True,
        )
        nogit_repo = self.tmp / "nogit_compact_dir"
        nogit_repo.mkdir()
        (nogit_repo / "TODO.md").write_text("", encoding="utf-8")
        (nogit_repo / "TODO_ARCHIVE.md").write_text(two_zone_arch, encoding="utf-8")

        # 1. Full Git repo: --rename updates compact IDs & depends in place without --- explosion,
        #    and --reopen recovers bodies from both historical TODO_ARCHIVE.md (F1) and TODO.md (F2)
        self._run([str(SCRIPT), "--rename", "D1", "D5"], cwd=str(repo), check=True)
        renamed_arch = (repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("- ✅ [DONE] F1: Compacted from archive — *2026-12-17, sha111* · depends: `D5`", renamed_arch)
        self.assertIn("- ✅ [DONE] D5: Base design — *2026-12-16*", renamed_arch)
        self.assertEqual(renamed_arch.count("\n\n---\n\n"), 20)
        r_fmt_after_ren = self._run([str(SCRIPT), "--format"], cwd=str(repo), check=True)
        self.assertIn("already formatted", r_fmt_after_ren.stdout)

        self._run([str(SCRIPT), "--reopen", "F1"], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--reopen", "F2", "--next"], cwd=str(repo), check=True)
        reopened_todo = (repo / "TODO.md").read_text(encoding="utf-8")
        remaining_arch = (repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F2: Direct compact from active", reopened_todo)
        self.assertIn("Direct active body line 2.", reopened_todo)
        self.assertIn("### ⚪ [NEW] F1: Compacted from archive", reopened_todo)
        self.assertIn("> - **Depends on:** `D5`", reopened_todo)
        self.assertIn("Archived card body line 2.", reopened_todo)
        self.assertNotIn("sha111", reopened_todo)
        self.assertNotIn("sha222", reopened_todo)
        self.assertEqual(
            remaining_arch,
            top_zone_prefix
            + "- ❌ [CANCELED] B1: Remaining compact — *2026-12-15, dropped* · depends: `D5`\n"
            + "- ✅ [DONE] D5: Base design — *2026-12-16*\n",
        )
        r_fmt_after_reopen = self._run([str(SCRIPT), "--format"], cwd=str(repo), check=True)
        self.assertIn("already formatted", r_fmt_after_reopen.stdout)
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        # 2. Missing .git fallback: zero subprocess calls, clean reopen preserving metadata
        with mock.patch.object(mod.subprocess, "run") as mock_subproc:
            self.assertEqual(mod.recover_archived_task_body_from_git(nogit_repo, "F1"), "")
            self._run([str(SCRIPT), "--reopen", "F1", "--next"], cwd=str(nogit_repo), check=True)
            self.assertEqual(mock_subproc.call_count, 0)
        nogit_todo = (nogit_repo / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### 🎯 [NEXT] F1: Compacted from archive", nogit_todo)
        self.assertIn("> - **Depends on:** `D1`", nogit_todo)
        self._run([str(SCRIPT), "--check"], cwd=str(nogit_repo), check=True)

        # 3. Shallow --depth 1 clone fallback: missing parent commit falls back cleanly with empty stderr
        self.assertEqual(mod.recover_archived_task_body_from_git(shallow_repo, "F1"), "")
        r_shallow = self._run([str(SCRIPT), "--reopen", "F1"], cwd=str(shallow_repo), check=True)
        self.assertEqual(r_shallow.stderr, "")
        self.assertIn("### ⚪ [NEW] F1: Compacted from archive", (shallow_repo / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--check"], cwd=str(shallow_repo), check=True)

    def test_two_zone_rolling_archive_compaction_escaping_and_reopen_promotion(self):
        mod = self.todo_md_mod
        repo = self.tmp / "rolling_two_zone"
        repo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(repo), check=True)

        # Add base prerequisite D1 and F1..F21 with bodies and dependencies
        self._run(
            [str(SCRIPT), "--add", "D", "Root design spec", "-b", "Design body preserved in Git."],
            cwd=str(repo),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--done", "D1", "-m", "glob `src/*.py` and tests/test_*.py & D*/L*"],
            cwd=str(repo),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Early feature one", "--depends", "D1", "-b", "Feature F1 historical body."],
            cwd=str(repo),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--cancel", "F1", "-m", r"superseded by `TODO*.md` and \*escaped\* & B* rules"],
            cwd=str(repo),
            check=True,
        )

        # Archive 18 more tasks (F2..F19) so TODO_ARCHIVE.md reaches exactly 20 tasks (indices 0..19)
        for idx in range(2, 20):
            self._run(
                [str(SCRIPT), "--add", "F", f"Batch feature {idx}", "--depends", "D1", "-b", f"Body for F{idx}."],
                cwd=str(repo),
                check=True,
            )
            self._run([str(SCRIPT), "--done", "--archive", f"F{idx}", "-m", f"sha{idx:03d}"], cwd=str(repo), check=True)

        arch_at_20 = (repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        tasks_at_20 = mod.parse_tasks_in_text(arch_at_20, "TODO_ARCHIVE.md")
        self.assertEqual(len(tasks_at_20), 20)
        self.assertEqual(sum(1 for ln in arch_at_20.splitlines() if ln.startswith("### ")), 20)
        self.assertEqual(sum(1 for ln in arch_at_20.splitlines() if ln.startswith("- ")), 0)
        self.assertEqual(arch_at_20.count("\n\n---\n\n"), 19)
        # Commit full-card state of F1 and D1 in Git before rolling them past index 20
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Archive at 20 full cards"], cwd=str(repo), check=True)

        # Archiving task #21 (F20) pushes D1 (index 20) into the compact single-line zone;
        # archiving task #22 (F21 via --cancel) pushes F1 (index 20) into the compact zone above D1 (index 21)
        self._run([str(SCRIPT), "--add", "F", "Rollover twenty", "-b", "Body 20."], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "F20", "-m", "roll20"], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--add", "F", "Rollover twenty-one", "-b", "Body 21."], cwd=str(repo), check=True)
        self._run([str(SCRIPT), "--cancel", "F21", "-m", "roll21"], cwd=str(repo), check=True)

        arch_at_22 = (repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        tasks_at_22 = mod.parse_tasks_in_text(arch_at_22, "TODO_ARCHIVE.md")
        self.assertEqual(len(tasks_at_22), 22)
        self.assertEqual([t["id"] for t in tasks_at_22[:2]], ["F21", "F20"])
        self.assertEqual([t["id"] for t in tasks_at_22[20:]], ["F1", "D1"])
        self.assertEqual(sum(1 for ln in arch_at_22.splitlines() if ln.startswith("### ")), 20)
        self.assertEqual(arch_at_22.count("\n\n---\n\n"), 20)

        tail_lines = arch_at_22.split("\n\n---\n\n")[-1].splitlines()
        self.assertEqual(len(tail_lines), 2)
        today = mod.date.today().isoformat()
        self.assertEqual(
            tail_lines,
            [
                f"- ❌ [CANCELED] F1: Early feature one — *{today}, "
                + r"superseded by `TODO*.md` and \*escaped\* & B\* rules* · depends: `D1`",
                f"- ✅ [DONE] D1: Root design spec — *{today}, "
                + r"glob `src/*.py` and tests/test_\*.py & D\*/L\**",
            ],
        )
        # Parsed notes round-trip unescaped while inline code spans remain untouched
        self.assertIn("superseded by `TODO*.md` and *escaped* & B* rules", str(tasks_at_22[20]["note"]))
        self.assertIn("glob `src/*.py` and tests/test_*.py & D*/L*", str(tasks_at_22[21]["note"]))

        # Immediately running --format reports already formatted
        r_idem = self._run([str(SCRIPT), "--format"], cwd=str(repo), check=True)
        self.assertIn("already formatted", r_idem.stdout)

        # Reopening top-zone F21 shifts F1 from index 20 -> 19, promoting F1 back to a full v2 card
        # with its historical Git body hydrated automatically, while D1 remains compact at index 20
        self._run([str(SCRIPT), "--reopen", "F21"], cwd=str(repo), check=True)
        arch_at_21 = (repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        tasks_at_21 = mod.parse_tasks_in_text(arch_at_21, "TODO_ARCHIVE.md")
        self.assertEqual(len(tasks_at_21), 21)
        self.assertEqual(tasks_at_21[19]["id"], "F1")
        self.assertTrue(str(tasks_at_21[19]["section"]).startswith("### ❌ [CANCELED] F1: Early feature one"))
        self.assertEqual(tasks_at_21[19]["body"], "Feature F1 historical body.")
        self.assertEqual(tasks_at_21[20]["id"], "D1")
        self.assertTrue(mod._is_compact_section(str(tasks_at_21[20]["section"])))
        r_idem_reopen = self._run([str(SCRIPT), "--format"], cwd=str(repo), check=True)
        self.assertIn("already formatted", r_idem_reopen.stdout)
        self._run([str(SCRIPT), "--check"], cwd=str(repo), check=True)

        # Direct _insert_task_section (append) and _extract_and_remove_task on standalone <stem>_ARCHIVE.md
        standalone_arch = self.tmp / "custom_ARCHIVE.md"
        for idx in range(1, 21):
            sec = mod._build_card_lines("DONE", f"F{idx}", f"Standalone {idx}", note="2026-12-18")
            mod._insert_task_section(standalone_arch, sec, prepend=False)
        mod._insert_task_section(
            standalone_arch,
            mod._build_card_lines("CANCELED", "F21", "Appended 21", depends_clauses=["F1"], note="2026-12-18, x*y"),
            prepend=False,
        )
        st_parsed = mod.parse_tasks_in_text(standalone_arch.read_text(encoding="utf-8"), standalone_arch.name)
        self.assertEqual(len(st_parsed), 21)
        self.assertTrue(str(st_parsed[19]["section"]).startswith("### ✅ [DONE] F20:"))
        self.assertEqual(
            st_parsed[20]["section"],
            r"- ❌ [CANCELED] F21: Appended 21 — *2026-12-18, x\*y* · depends: `F1`",
        )
        extracted, rem_txt = mod._extract_and_remove_task(
            standalone_arch.read_text(encoding="utf-8"), "F1", filename=standalone_arch.name
        )
        self.assertIsNotNone(extracted)
        rem_parsed = mod.parse_tasks_in_text(rem_txt, standalone_arch.name)
        self.assertEqual(len(rem_parsed), 20)
        self.assertTrue(all(str(item["section"]).startswith("### ") for item in rem_parsed))

    def test_merge_parent_git_recovery_and_compact_literal_depends_backslash_roundtrip(self):
        mod = self.todo_md_mod
        bs = chr(92)

        # 1. Multi-parent merge commit: parent 1 (main) lacks F1, parent 2 (feature) updated F1's body
        #    without touching its heading, and merge commit M compacts F1 directly to single-line bullet.
        mrepo = self.tmp / "merge_parent_repo"
        mrepo.mkdir()
        self._run_subprocess(["git", "init", "-b", "main"], cwd=str(mrepo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(mrepo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(mrepo), check=True)
        (mrepo / "TODO.md").write_text("### 🎯 [NEXT] F9: Seed main\n\nMain body.\n", encoding="utf-8")
        (mrepo / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(mrepo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Base commit"], cwd=str(mrepo), check=True)

        self._run_subprocess(["git", "checkout", "-b", "feature"], cwd=str(mrepo), check=True)
        (mrepo / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F1: Feature branch card\n\n> - **Note:** 2026-12-18\n\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "commit", "-am", "Add F1 with empty body on feature"], cwd=str(mrepo), check=True)
        (mrepo / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F1: Feature branch card\n\n> - **Note:** 2026-12-18\n\n"
            "Recovered from second merge parent.\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "commit", "-am", "Populate F1 body on feature without heading change"], cwd=str(mrepo), check=True)

        self._run_subprocess(["git", "checkout", "main"], cwd=str(mrepo), check=True)
        main_cards = "\n\n---\n\n".join(
            f"### ✅ [DONE] H{idx}: Main card {idx}\n\n> - **Note:** 2026-12-19\n\nBody {idx}."
            for idx in range(20, 0, -1)
        )
        (mrepo / "TODO_ARCHIVE.md").write_text(main_cards + "\n", encoding="utf-8")
        self._run_subprocess(["git", "commit", "-am", "Add 20 main archive cards"], cwd=str(mrepo), check=True)

        self._run_subprocess(["git", "merge", "--no-commit", "--no-ff", "feature"], cwd=str(mrepo))
        (mrepo / "TODO_ARCHIVE.md").write_text(
            main_cards + "\n\n---\n\n- ✅ [DONE] F1: Feature branch card — *2026-12-18*\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "add", "TODO_ARCHIVE.md"], cwd=str(mrepo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Merge feature and compact F1"], cwd=str(mrepo), check=True)

        parents_line = self._run_subprocess(
            ["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=str(mrepo), check=True
        ).stdout.strip()
        self.assertEqual(len(parents_line.split()), 3)
        self.assertEqual(
            mod.recover_archived_task_body_from_git(mrepo, "F1"),
            "Recovered from second merge parent.",
        )
        self._run([str(SCRIPT), "--reopen", "F1"], cwd=str(mrepo), check=True)
        self.assertIn("Recovered from second merge parent.", (mrepo / "TODO.md").read_text(encoding="utf-8"))

        # 2. Rolling compaction, --format, promotion (20 -> 19), and --reopen round-trip for literal
        #    '· depends:', '— *...', and trailing single/double backslashes in titles and notes.
        rrepo = self.tmp / "roundtrip_special_repo"
        rrepo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(rrepo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(rrepo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(rrepo), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(rrepo), check=True)

        self._run([str(SCRIPT), "--add", "D", "Ignore temp files — *.pyc and *.tmp", "-b", "D1 body."], cwd=str(rrepo), check=True)
        self._run([str(SCRIPT), "--done", "D1", "-m", "verified · depends: rewrite at C:" + bs], cwd=str(rrepo), check=True)

        self._run([str(SCRIPT), "--add", "D", "Support · depends: clause without note", "-b", "D2 body."], cwd=str(rrepo), check=True)
        self._run([str(SCRIPT), "--done", "D2"], cwd=str(rrepo), check=True)
        self._run([str(SCRIPT), "--edit", "D2", "-m", ""], cwd=str(rrepo), check=True)

        self._run(
            [str(SCRIPT), "--add", "F", "Support · depends: clause — *italic* check", "--depends", "D1", "-b", "F1 body."],
            cwd=str(rrepo),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--cancel", "F1", "-m", "verified · depends: rewrite at C:" + bs * 2],
            cwd=str(rrepo),
            check=True,
        )
        # Restore title containing mid-sentence '— *italic* check' via --edit (not trailing note)
        self._run(
            [str(SCRIPT), "--edit", "F1", "-t", "Support · depends: clause and — *italic* check"],
            cwd=str(rrepo),
            check=True,
        )

        for idx in range(2, 22):
            self._run([str(SCRIPT), "--add", "F", f"Filler {idx}", "-b", f"Filler body {idx}."], cwd=str(rrepo), check=True)
            self._run([str(SCRIPT), "--done", "--archive", f"F{idx}", "-m", f"fill{idx}"], cwd=str(rrepo), check=True)
            if idx == 19:
                self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(rrepo), check=True)
                self._run_subprocess(["git", "commit", "-m", "Snapshot full cards before compaction"], cwd=str(rrepo), check=True)

        self._run([str(SCRIPT), "--check"], cwd=str(rrepo), check=True)
        r_fmt = self._run([str(SCRIPT), "--format"], cwd=str(rrepo), check=True)
        self.assertIn("already formatted", r_fmt.stdout)

        parsed_arch = {
            t["id"]: t
            for t in mod.parse_tasks_in_text((rrepo / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), "TODO_ARCHIVE.md")
        }
        self.assertTrue(mod._is_compact_section(str(parsed_arch["F1"]["section"])))
        self.assertTrue(mod._is_compact_section(str(parsed_arch["D2"]["section"])))
        self.assertTrue(mod._is_compact_section(str(parsed_arch["D1"]["section"])))
        self.assertEqual(parsed_arch["F1"]["title"], "Support · depends: clause and — *italic* check")
        self.assertTrue(str(parsed_arch["F1"]["note"]).endswith("verified · depends: rewrite at C:" + bs * 2))
        self.assertEqual(mod.parse_task_dependencies(str(parsed_arch["F1"]["section"])), ["D1"])
        self.assertEqual(parsed_arch["D2"]["title"], "Support · depends: clause without note")
        self.assertIsNone(parsed_arch["D2"]["note"])
        self.assertEqual(mod.parse_task_dependencies(str(parsed_arch["D2"]["section"])), [])
        self.assertEqual(parsed_arch["D1"]["title"], "Ignore temp files — *.pyc and *.tmp")
        self.assertTrue(str(parsed_arch["D1"]["note"]).endswith("verified · depends: rewrite at C:" + bs))

        # Reopening top-zone F21 & F20 promotes F1 and D2 back to v2 cards without mutating notes or titles
        self._run([str(SCRIPT), "--reopen", "F21", "F20"], cwd=str(rrepo), check=True)
        promoted = {
            t["id"]: t
            for t in mod.parse_tasks_in_text((rrepo / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), "TODO_ARCHIVE.md")
        }
        self.assertTrue(str(promoted["F1"]["section"]).startswith("### ❌ [CANCELED] F1: Support · depends: clause and — *italic* check"))
        self.assertTrue(str(promoted["F1"]["note"]).endswith("verified · depends: rewrite at C:" + bs * 2))
        self.assertEqual(promoted["F1"]["body"], "F1 body.")
        self.assertTrue(str(promoted["D2"]["section"]).startswith("### ✅ [DONE] D2: Support · depends: clause without note"))
        self.assertIsNone(promoted["D2"]["note"])
        self.assertEqual(promoted["D2"]["body"], "D2 body.")
        self._run([str(SCRIPT), "--check"], cwd=str(rrepo), check=True)
        self.assertIn("already formatted", self._run([str(SCRIPT), "--format"], cwd=str(rrepo), check=True).stdout)

        # 3. Note-less em-dash/depends, non-dot em-dash star, and unmatched '[' v2 cards round-trip
        #    cleanly across rolling compaction (19 -> 20), --format, promotion (20 -> 19), and --reopen.
        erepo = self.tmp / "roundtrip_noteless_parity_repo"
        erepo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(erepo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(erepo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(erepo), check=True)
        self._run([str(SCRIPT), "--init"], cwd=str(erepo), check=True)
        self._run([str(SCRIPT), "--add", "D", "Base prereq", "-b", "D1 prereq body."], cwd=str(erepo), check=True)
        self._run([str(SCRIPT), "--done", "D1", "-m", "done"], cwd=str(erepo), check=True)

        special_specs = [
            ("P1", "Fix — *italic* · depends: parser", "D1"),
            ("P2", "Support standalone pairs — *_ARCHIVE.md", "D1"),
            ("P3", "Document pointer deref — *ptr in C", None),
            ("P4", "Em-dash star at end — *", None),
            ("P5", "Handle literal [ in character class", "D1"),
            ("P6", f"Compare — {bs}*ptr1 and — *ptr2", None),
        ]
        for _, sp_title, sp_dep in special_specs:
            add_cmd = [str(SCRIPT), "--add", "P", "Temp title", "-b", f"Body for {sp_title}."]
            if sp_dep:
                add_cmd.extend(["--depends", sp_dep])
            self._run(add_cmd, cwd=str(erepo), check=True)
        for sp_id, sp_title, _ in special_specs:
            self._run([str(SCRIPT), "--done", "--archive", sp_id], cwd=str(erepo), check=True)
            self._run([str(SCRIPT), "--edit", sp_id, "-t", sp_title, "-m", ""], cwd=str(erepo), check=True)
        self._run([str(SCRIPT), "--check"], cwd=str(erepo), check=True)
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(erepo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Commit note-less v2 cards before rolling compaction"], cwd=str(erepo), check=True)

        for idx in range(1, 21):
            self._run([str(SCRIPT), "--add", "F", f"Roll {idx}", "-b", f"Roll body {idx}."], cwd=str(erepo), check=True)
            self._run([str(SCRIPT), "--done", "--archive", f"F{idx}", "-m", f"r{idx}"], cwd=str(erepo), check=True)

        self._run([str(SCRIPT), "--check"], cwd=str(erepo), check=True)
        self.assertIn("already formatted", self._run([str(SCRIPT), "--format"], cwd=str(erepo), check=True).stdout)
        compacted_map = {
            t["id"]: t
            for t in mod.parse_tasks_in_text((erepo / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), "TODO_ARCHIVE.md")
        }
        for sp_id, sp_title, sp_dep in special_specs:
            with self.subTest(compacted=sp_id):
                self.assertTrue(mod._is_compact_section(str(compacted_map[sp_id]["section"])))
                self.assertEqual(compacted_map[sp_id]["title"], sp_title)
                self.assertIsNone(compacted_map[sp_id]["note"])
                self.assertEqual(
                    mod.parse_task_dependencies(str(compacted_map[sp_id]["section"])),
                    [sp_dep] if sp_dep else [],
                )

        # Promote compact cards back to top-20 v2 cards (20 -> 19) by reopening top filler cards
        self._run([str(SCRIPT), "--reopen", *[f"F{idx}" for idx in range(20, 14, -1)]], cwd=str(erepo), check=True)
        promoted_map = {
            t["id"]: t
            for t in mod.parse_tasks_in_text((erepo / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), "TODO_ARCHIVE.md")
        }
        for sp_id, sp_title, _ in special_specs:
            with self.subTest(promoted=sp_id):
                self.assertTrue(str(promoted_map[sp_id]["section"]).startswith(f"### ✅ [DONE] {sp_id}: {sp_title}"))
                self.assertIsNone(promoted_map[sp_id]["note"])
                self.assertEqual(promoted_map[sp_id]["body"], f"Body for {sp_title}.")
        self._run([str(SCRIPT), "--check"], cwd=str(erepo), check=True)
        self.assertIn("already formatted", self._run([str(SCRIPT), "--format"], cwd=str(erepo), check=True).stdout)

        # Re-compact and --reopen directly from compact zone into active TODO.md
        for idx in range(15, 21):
            self._run([str(SCRIPT), "--done", "--archive", f"F{idx}", "-m", f"r{idx}"], cwd=str(erepo), check=True)
        self._run([str(SCRIPT), "--reopen", *(sp_id for sp_id, _, _ in special_specs)], cwd=str(erepo), check=True)
        reopened_active = {
            t["id"]: t
            for t in mod.parse_tasks_in_text((erepo / "TODO.md").read_text(encoding="utf-8"), "TODO.md")
        }
        for sp_id, sp_title, sp_dep in special_specs:
            with self.subTest(reopened=sp_id):
                self.assertEqual(reopened_active[sp_id]["title"], sp_title)
                self.assertEqual(reopened_active[sp_id]["body"], f"Body for {sp_title}.")
                self.assertEqual(
                    mod.parse_task_dependencies(str(reopened_active[sp_id]["section"])),
                    [sp_dep] if sp_dep else [],
                )
        self._run([str(SCRIPT), "--check"], cwd=str(erepo), check=True)


    def test_transactional_transitions_rollback_init_force_and_explicit_dir(self):
        # 1. Pre-existing malformed headings block transitions & non-force --init, while --init --force recovers
        mrepo = self.tmp / "tx_trans_malformed"
        mrepo.mkdir()
        malformed_todo = (
            b"### \xf0\x9f\x8e\xaf [NEXT] F28: Valid active\n\nBody.\n\n---\n\n"
            b"### \xf0\x9f\x94\x8e [REVIEW] F27 (Phase 1a): Malformed review\n"
            b"> - **Depends on:** `F28`\n"
        )
        arch_bytes = b"### \xe2\x9c\x85 [DONE] D1: Archived design\n\n> - **Note:** 2026-12-18\n"
        (mrepo / "TODO.md").write_bytes(malformed_todo)
        (mrepo / "TODO_ARCHIVE.md").write_bytes(arch_bytes)

        for cmd in (
            ["--status", "F28", "WIP"],
            ["--promote", "F28"],
            ["--done", "F28"],
            ["--done", "REVIEW"],
            ["--cancel", "F28"],
            ["--reopen", "D1"],
        ):
            with self.subTest(malformed_cmd=cmd):
                r = self._run([str(SCRIPT), *cmd], cwd=str(mrepo))
                self.assertEqual(r.returncode, 1, msg=r.stdout)
                self.assertEqual(r.stdout, "")
                self.assertIn("TODO.md:7: invalid task heading format: unsupported task ID 'F27 (Phase 1a)'", r.stderr)
                self.assertEqual((mrepo / "TODO.md").read_bytes(), malformed_todo)
                self.assertEqual((mrepo / "TODO_ARCHIVE.md").read_bytes(), arch_bytes)

        # --init without --force when TODO_ARCHIVE.md is missing rejects malformed TODO.md without creating archive
        (mrepo / "TODO_ARCHIVE.md").unlink()
        r_init_noforce = self._run([str(SCRIPT), "--init"], cwd=str(mrepo))
        self.assertEqual(r_init_noforce.returncode, 1)
        self.assertEqual(r_init_noforce.stdout, "")
        self.assertFalse((mrepo / "TODO_ARCHIVE.md").exists())
        self.assertEqual((mrepo / "TODO.md").read_bytes(), malformed_todo)

        # --init --force with invalid Markdown idea rolls back existing files byte-for-byte
        (mrepo / "TODO_ARCHIVE.md").write_bytes(arch_bytes)
        r_init_bad_force = self._run([str(SCRIPT), "--init", "--force", "Swallowed () expansion"], cwd=str(mrepo))
        self.assertEqual(r_init_bad_force.returncode, 1)
        self.assertEqual(r_init_bad_force.stdout, "")
        self.assertIn("empty '()'", r_init_bad_force.stderr)
        self.assertEqual((mrepo / "TODO.md").read_bytes(), malformed_todo)
        self.assertEqual((mrepo / "TODO_ARCHIVE.md").read_bytes(), arch_bytes)

        # --init --force with valid idea overwrites malformed TODO*.md cleanly
        r_init_ok = self._run([str(SCRIPT), "--init", "--force", "Fresh valid roadmap"], cwd=str(mrepo), check=True)
        self.assertIn("initialized TODO.md, TODO_ARCHIVE.md", r_init_ok.stdout)
        self._run([str(SCRIPT), "--check"], cwd=str(mrepo), check=True)

        # 2. Two-file (TODO.md + TODO_ARCHIVE.md) byte-for-byte & inode-preserving rollback in 0o555 dir
        trepo = self.tmp / "tx_two_file_readonly"
        trepo.mkdir()
        self._run([str(SCRIPT), "-C", str(trepo), "--init"], check=True)
        self._run([str(SCRIPT), "-C", str(trepo), "--add", "F", "Active one", "--status", "WIP"], check=True)
        self._run([str(SCRIPT), "-C", str(trepo), "--add", "D", "Done design"], check=True)
        self._run([str(SCRIPT), "-C", str(trepo), "--done", "D1", "-m", "done"], check=True)
        todo_p, arch_p = trepo / "TODO.md", trepo / "TODO_ARCHIVE.md"
        clean_todo_b, clean_arch_b = todo_p.read_bytes(), arch_p.read_bytes()
        todo_ino, arch_ino = todo_p.stat().st_ino, arch_p.stat().st_ino

        # Partial batch failures across transitions roll back both files in place inside 0o555 parent dir
        trepo.chmod(0o555)
        try:
            for batch_cmd in (
                ["--status", "F1,F999", "HOLD"],
                ["--promote", "F1,F999"],
                ["--done", "--archive", "F1,F999"],
                ["--cancel", "F1,F999"],
                ["--reopen", "D1,F1"],
            ):
                with self.subTest(batch_cmd=batch_cmd):
                    rb = self._run([str(SCRIPT), "-C", str(trepo), *batch_cmd])
                    self.assertEqual(rb.returncode, 1, msg=rb.stdout)
                    self.assertEqual(rb.stdout, "")
                    self.assertEqual(todo_p.read_bytes(), clean_todo_b)
                    self.assertEqual(arch_p.read_bytes(), clean_arch_b)
                    self.assertEqual(todo_p.stat().st_ino, todo_ino)
                    self.assertEqual(arch_p.stat().st_ino, arch_ino)

            # Post-write validate_all failure (e.g. unresolved missing dependency on sibling F2) also rolls back two-file archive moves
            broken_two_todo = (
                clean_todo_b
                + b"\n---\n\n### \xe2\x9a\xaa [NEW] F2: Broken sibling\n\n> - **Depends on:** `F99`\n"
            )
            todo_p.write_bytes(broken_two_todo)
            for fail_cmd in (
                ["--status", "F1", "HOLD"],
                ["--promote", "F1"],
                ["--done", "--archive", "F1"],
                ["--cancel", "F1"],
                ["--reopen", "D1"],
            ):
                with self.subTest(post_validate_cmd=fail_cmd):
                    rf = self._run([str(SCRIPT), "-C", str(trepo), *fail_cmd])
                    self.assertEqual(rf.returncode, 1, msg=rf.stdout)
                    self.assertEqual(rf.stdout, "")
                    self.assertIn("missing task 'F99'", rf.stderr)
                    self.assertEqual(todo_p.read_bytes(), broken_two_todo)
                    self.assertEqual(arch_p.read_bytes(), clean_arch_b)
                    self.assertEqual(todo_p.stat().st_ino, todo_ino)
                    self.assertEqual(arch_p.stat().st_ino, arch_ino)
        finally:
            trepo.chmod(0o755)

        # 3. explicit_dir forwarding across -C, -p, orchestrator <project>:<ID>, and -f standalone file mode
        ws = self.tmp / "tx_explicit_ws"
        orch = ws / "orch"
        child_a = ws / "child_a"
        child_b = ws / "child_b"
        for d in (orch, child_a, child_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)
        (orch / ".todo_projects").write_text("child_a\nchild_b\n", encoding="utf-8")
        self._run([str(SCRIPT), "-C", str(child_a), "--add", "F", "Child A task"], check=True)
        self._run([str(SCRIPT), "-C", str(child_b), "--add", "F", "Child B task"], check=True)
        child_a_orig = (child_a / "TODO.md").read_bytes()

        # Even with TODO_MD_PROJECTS set in env and cwd=child_a, -C child_a / -p child_a / child_a:F1
        # keep child_a non-orchestrator and roll back cross-project deps cleanly.
        env_with_projs = {**os.environ, "TODO_MD_PROJECTS": "child_a,child_b"}
        for invoke_cwd, bad_args in (
            (child_a, ["-C", str(child_a), "--edit", "F1", "--depends", "child_b:F1"]),
            (orch, ["-p", "child_a", "--edit", "F1", "--depends", "child_b:F1"]),
            (orch, ["--edit", "child_a:F1", "--depends", "child_b:F1"]),
        ):
            with self.subTest(bad_args=bad_args):
                rx = self._run([str(SCRIPT), *bad_args], cwd=str(invoke_cwd), env=env_with_projs)
                self.assertEqual(rx.returncode, 1, msg=rx.stdout)
                self.assertEqual(rx.stdout, "")
                self.assertIn("non-orchestrator repository", rx.stderr)
                self.assertEqual((child_a / "TODO.md").read_bytes(), child_a_orig)

        # -C orch -f shortlist.md forwards explicit_dir to resolve orchestrator cross-project refs and rolls back missing refs
        shortlist = self.tmp / "ext_shortlist.md"
        self._run(
            [str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--add", "F", "Wave one", "--depends", "child_a:F1"],
            check=True,
        )
        shortlist_orig = shortlist.read_bytes()
        r_sl_bad = self._run(
            [str(SCRIPT), "-C", str(orch), "-f", str(shortlist), "--add", "F", "Wave bad", "--depends", "child_a:F99"],
        )
        self.assertEqual(r_sl_bad.returncode, 1)
        self.assertEqual(r_sl_bad.stdout, "")
        self.assertIn("missing task 'child_a:F99'", r_sl_bad.stderr)
        self.assertEqual(shortlist.read_bytes(), shortlist_orig)

        # 4. --done --archive and _insert_task_section reject archive-splitting bodies without silent truncation
        mod = self.todo_md_mod
        self.assertFalse(hasattr(mod, "_finalize_mutation"))
        hand_bad_todo = (
            "### 🎯 [NEXT] F1: Hand-edited active\n\n"
            "Keep before.\n- ✅ [DONE] F27 (Phase 1a): Archive marker in active\nKeep after.\n"
        ).encode("utf-8")
        (child_a / "TODO.md").write_bytes(hand_bad_todo)
        child_a_arch_orig = (child_a / "TODO_ARCHIVE.md").read_bytes()
        r_arch_trunc = self._run([str(SCRIPT), "-C", str(child_a), "--done", "--archive", "F1"])
        self.assertEqual(r_arch_trunc.returncode, 1, msg=r_arch_trunc.stdout)
        self.assertEqual(r_arch_trunc.stdout, "")
        self.assertIn("TODO.md:4: task F1 has disallowed archive-heading bullet in task body", r_arch_trunc.stderr)
        self.assertEqual((child_a / "TODO.md").read_bytes(), hand_bad_todo)
        self.assertEqual((child_a / "TODO_ARCHIVE.md").read_bytes(), child_a_arch_orig)
        with self.assertRaises(ValueError):
            mod._insert_task_section(
                child_a / "TODO_ARCHIVE.md",
                ["### ✅ [DONE] F9: Direct call", "", "Before.", "---", "After."],
                prepend=True,
            )
        (child_a / "TODO.md").write_bytes(child_a_orig)

        # 5. Multi-project / orchestrator [project] error context on --done REVIEW, pre-scan, and post-write validation
        (orch / ".todo_projects").write_text("orch\nchild_a\nchild_b\n", encoding="utf-8")
        self._run([str(SCRIPT), "-C", str(orch), "--add", "F", "Orch local one"], check=True)
        orch_clean = (orch / "TODO.md").read_bytes()
        child_b_clean = (child_b / "TODO.md").read_bytes()
        malformed_child_b = (
            "### 🔎 [REVIEW] F1: Valid review\n\nBody.\n\n"
            "### ⚪ [NEW] F27 (Phase 1a): Broken child heading\n"
        ).encode("utf-8")
        (child_b / "TODO.md").write_bytes(malformed_child_b)
        for orch_mut in (
            ["--done", "REVIEW"],
            ["--done", "child_b:REVIEW"],
            ["--status", "child_b:F1", "WIP"],
            ["--edit", "child_b:F1", "-m", "note"],
            ["--append", "child_b:F1", "-b", "extra"],
            ["--rename", "child_b:F1", "F9"],
            ["--add", "child_b", "F", "New child task"],
            ["--status", "F1,child_b:F1", "WIP"],
        ):
            with self.subTest(orch_mut=orch_mut):
                rm = self._run([str(SCRIPT), *orch_mut], cwd=str(orch))
                self.assertEqual(rm.returncode, 1, msg=rm.stdout)
                self.assertEqual(rm.stdout, "")
                self.assertIn("[child_b] TODO.md:5:", rm.stderr)
                self.assertEqual((orch / "TODO.md").read_bytes(), orch_clean)
                self.assertEqual((child_b / "TODO.md").read_bytes(), malformed_child_b)
        (child_b / "TODO.md").write_bytes(child_b_clean)

        # Post-write validate_all failures carry [project] labels for external child and multi-project batches
        r_ext_val = self._run([str(SCRIPT), "--edit", "child_a:F1", "--depends", "F99"], cwd=str(orch))
        self.assertEqual(r_ext_val.returncode, 1)
        self.assertIn("[child_a] TODO.md:", r_ext_val.stderr)
        self.assertIn("missing task 'F99'", r_ext_val.stderr)
        self.assertEqual((child_a / "TODO.md").read_bytes(), child_a_orig)

        r_multi_val = self._run([str(SCRIPT), "--edit", "F1,child_a:F1", "--depends", "F99"], cwd=str(orch))
        self.assertEqual(r_multi_val.returncode, 1)
        self.assertIn("[orch] TODO.md:", r_multi_val.stderr)
        self.assertIn("[child_a] TODO.md:", r_multi_val.stderr)
        self.assertEqual((orch / "TODO.md").read_bytes(), orch_clean)
        self.assertEqual((child_a / "TODO.md").read_bytes(), child_a_orig)

        # 6. Transactions sort each target TODO.md once in finalize() while preserving multi-task/multi-project promotions
        self._run([str(SCRIPT), "-C", str(child_a), "--add", "F", "Child A two"], check=True)
        self._run([str(SCRIPT), "-C", str(child_a), "--add", "F", "Child A three"], check=True)
        self._run([str(SCRIPT), "-C", str(child_b), "--add", "F", "Child B two"], check=True)
        from unittest import mock
        with mock.patch.object(mod, "_sort_todo_file", wraps=mod._sort_todo_file) as m_sort:
            self._run([str(SCRIPT), "-C", str(child_a), "--edit", "F3,F2", "--next"], check=True)
            self.assertEqual(m_sort.call_count, 1)
            ordered_ids = [t["id"] for t in mod.parse_task_file(child_a / "TODO.md")]
            self.assertEqual(ordered_ids[:2], ["F3", "F2"])

            m_sort.reset_mock()
            self._run([str(SCRIPT), "--promote", "child_a:F1", "child_b:F2"], cwd=str(orch), check=True)
            self.assertEqual(m_sort.call_count, 2)
            self.assertEqual(mod.parse_task_file(child_a / "TODO.md")[0]["id"], "F1")
            self.assertEqual(mod.parse_task_file(child_b / "TODO.md")[0]["id"], "F2")


if __name__ == "__main__":
    unittest.main()
