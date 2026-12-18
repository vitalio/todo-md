#!/usr/bin/env python3
"""Tests for the context-bundle-protocol v1 producer."""

import json
import os
import re
import unittest
import unittest.mock
from tests.helpers import ROOT, SCRIPT, TodoMdTestCase

PART_RE = re.compile(
    r"<!-- bundle:(?P<nonce>[0-9a-f]+):part (?P<meta>\{.*?\}) -->\n(?P<body>.*?)\n"
    r"<!-- bundle:(?P=nonce):end -->",
    re.S,
)


class TestBundle(TodoMdTestCase):
    def _parse(self, out):
        head, _, rest = out.partition("\n\n")
        headers = dict(line.split(": ", 1) for line in head.splitlines())
        parts = [(json.loads(m.group("meta")), m.group("body")) for m in PART_RE.finditer(rest)]
        return headers, parts

    def _setup_task(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run(
            [str(SCRIPT), "--add", "Bundle task", "--next", "-b", "Task description."],
            check=True,
        )

    def _todo(self):
        return (self.tmp / "TODO.md").read_text(encoding="utf-8")

    def test_task_bundle_stream_is_read_only_and_declarative(self):
        self._setup_task()
        r = self._run([str(SCRIPT), "--bundle", "F1"], check=True)
        headers, parts = self._parse(r.stdout)
        self.assertTrue(r.stdout.startswith("Bundle-Protocol: 1\n"), msg=r.stdout)
        self.assertEqual(headers["Bundle-Name"], "vitalio/todo-md")
        self.assertIn("===== Rules =====", r.stdout)
        self.assertTrue(headers["Bundle-Command"].endswith("--bundle F1"))
        self.assertRegex(headers["Bundle-Boundary"], r"^[0-9a-f]{32}$")
        self.assertNotIn("Bundle-Expose", headers)
        self.assertNotIn("Role", headers)
        self.assertEqual(headers["Task"], "F1")
        self.assertEqual(headers["Prefix"], "F")
        self.assertEqual(headers["Status"], "NEXT")
        self.assertEqual(headers["Title"], "Bundle task")
        self.assertNotIn("Files", headers)
        self.assertEqual(headers["Bundle-Workdir"], str(self.tmp.resolve()))
        self.assertNotIn("Workdir", headers)
        self.assertEqual(headers["Dir"], str(self.tmp.resolve()))
        header_keys = [line.split(": ", 1)[0] for line in r.stdout.partition("\n\n")[0].splitlines()]
        self.assertEqual(
            header_keys[:5],
            ["Bundle-Protocol", "Bundle-Name", "Bundle-Command", "Bundle-Boundary", "Bundle-Workdir"],
        )
        self.assertEqual(headers["Cmd"], "todo")
        self.assertEqual([m["kind"] for m, _ in parts], ["rule", "prompt"])
        rule_meta, rule_body = parts[0]
        self.assertEqual(rule_meta, {"kind": "rule", "id": "vitalio/todo-md:todo", "chain": ["vitalio/todo-md"]})
        self.assertNotIn("# Description:", rule_body)
        self.assertNotIn("[if ", rule_body)
        self.assertIn("--depends", rule_body)
        task_meta, task_body = parts[1]
        self.assertEqual(
            task_meta, {"kind": "prompt", "id": "F1", "name": "TODO.md:F1", "chain": ["vitalio/todo-md"]}
        )
        self.assertTrue(task_body.startswith("===== Prompt ====="))
        self.assertIn("### 🎯 [NEXT] F1:", task_body)
        self.assertIn("### 🎯 [NEXT] F1:", self._todo())

    def test_plain_calls_never_mutate_status(self):
        self._setup_task()
        r = self._run([str(SCRIPT), "F1"], check=True)
        self.assertNotIn("Bundle-Protocol", r.stdout)
        self.assertIn("Task: F1", r.stdout)
        self.assertIn("Prefix: F", r.stdout)
        self.assertIn("Status: NEXT", r.stdout)
        self.assertIn(f"Workdir: {self.tmp.resolve()}", r.stdout)
        self.assertNotIn("Role:", r.stdout)
        self.assertIn("### 🎯 [NEXT] F1:", self._todo())

    def test_bundle_task_headers_across_prefixes_and_statuses(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run([str(SCRIPT), "--add", "Plan only"], check=True)
        self._run([str(SCRIPT), "--add", "D", "Design only"], check=True)
        self._run([str(SCRIPT), "--add", "L", "Law rule update"], check=True)
        r_f = self._run([str(SCRIPT), "--bundle", "F1"], check=True)
        f_headers, f_parts = self._parse(r_f.stdout)
        self.assertEqual((f_headers["Prefix"], f_headers["Status"]), ("F", "NEW"))
        self.assertNotIn("Role", f_headers)
        self.assertNotIn("Files", f_headers)
        self.assertIn("### ⚪ [NEW] F1:", self._todo())
        self.assertIn("--depends", f_parts[0][1])

        r_d = self._run([str(SCRIPT), "--bundle", "D1"], check=True)
        d_headers, _ = self._parse(r_d.stdout)
        self.assertEqual((d_headers["Prefix"], d_headers["Status"]), ("D", "NEW"))
        self.assertNotIn("Role", d_headers)

        r_l = self._run([str(SCRIPT), "--bundle", "L1"], check=True)
        l_headers, _ = self._parse(r_l.stdout)
        self.assertEqual((l_headers["Prefix"], l_headers["Status"]), ("L", "NEW"))
        self.assertNotIn("Role", l_headers)

    def test_archived_task_is_not_mutated(self):
        self._setup_task()
        self._run([str(SCRIPT), "--done", "--archive", "F1"], check=True)
        r = self._run([str(SCRIPT), "--bundle", "F1"], check=True)
        headers, parts = self._parse(r.stdout)
        self.assertEqual(headers["Status"], "DONE")
        self.assertEqual(parts[-1][0]["name"], "TODO_ARCHIVE.md:F1")
        self.assertNotIn("F1:", self._todo())

    def test_context_bundle_for_quest_log_and_overview(self):
        self._setup_task()
        for args in (["--bundle"], ["-B"], ["--bundle", "--overview"], ["-B", "--overview"]):
            with self.subTest(args=args):
                r = self._run([str(SCRIPT), *args], check=True)
                headers, parts = self._parse(r.stdout)
                self.assertEqual(headers["Bundle-Name"], "vitalio/todo-md")
                self.assertNotIn("Task", headers)
                self.assertNotIn("Role", headers)
                self.assertEqual(headers["Bundle-Workdir"], str(self.tmp.resolve()))
                self.assertNotIn("Workdir", headers)
                self.assertEqual(headers["Dir"], str(self.tmp.resolve()))
                self.assertEqual(headers["Cmd"], "todo")
                self.assertEqual([m["kind"] for m, _ in parts], ["rule", "prompt"])
                self.assertNotIn("# Description:", parts[0][1])
                self.assertIn("--depends", parts[0][1])
                self.assertEqual(
                    parts[1][0], {"kind": "prompt", "name": "todo", "chain": ["vitalio/todo-md"]}
                )
                self.assertIn("F1", parts[1][1])

    def test_universal_multi_task_bundle_assembly(self):
        ws = self.tmp / "ws_bundle"
        orch = ws / "orch"
        child_a = ws / "proj-a"
        child_b = ws / "proj-b"
        for d in (orch, child_a, child_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "-C", str(d), "--init"], check=True)
        (orch / ".todo_projects").write_text("orch\nproj-a\nproj-b\n", encoding="utf-8")

        self._run([str(SCRIPT), "-C", str(child_a), "--add", "F", "Alpha one", "-b", "Alpha 1 body"], check=True)
        self._run([str(SCRIPT), "-C", str(child_a), "--add", "F", "Alpha two", "-b", "Alpha 2 body"], check=True)
        self._run([str(SCRIPT), "-C", str(child_a), "--add", "B", "Alpha bug", "--next", "-b", "Alpha bug body"], check=True)
        self._run([str(SCRIPT), "-C", str(child_b), "--add", "F", "Beta one", "--next", "-b", "Beta 1 body"], check=True)

        # Transition Alpha one and Alpha two to REVIEW via --done
        self._run([str(SCRIPT), "-C", str(child_a), "--done", "F1", "F2", "-m", "ready for review"], check=True)

        # 1. Multi-ID bundle: todo F1 F2 -B inside child_a -> uniform Prefix: F and Status: REVIEW, full cards
        r_multi = self._run([str(SCRIPT), "F1", "F2", "-B"], cwd=str(child_a), check=True)
        h_multi, p_multi = self._parse(r_multi.stdout)
        self.assertEqual(h_multi["Task"], "F1,F2")
        self.assertEqual(h_multi["Prefix"], "F")
        self.assertEqual(h_multi["Status"], "REVIEW")
        self.assertNotIn("Title", h_multi)
        self.assertEqual(h_multi["Bundle-Workdir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_multi)
        self.assertEqual(h_multi["Dir"], str(child_a.resolve()))
        self.assertIn("### 🔎 [REVIEW] F1: Alpha one", p_multi[1][1])
        self.assertIn("Alpha 1 body", p_multi[1][1])
        self.assertIn("### 🔎 [REVIEW] F2: Alpha two", p_multi[1][1])
        self.assertIn("Alpha 2 body", p_multi[1][1])

        # Mixed prefix/status multi-ID bundle omits Prefix and Status when non-uniform
        r_mixed = self._run([str(SCRIPT), "F1", "B1", "-B"], cwd=str(child_a), check=True)
        h_mixed, _ = self._parse(r_mixed.stdout)
        self.assertEqual(h_mixed["Task"], "F1,B1")
        self.assertNotIn("Prefix", h_mixed)
        self.assertNotIn("Status", h_mixed)
        self.assertEqual(h_mixed["Bundle-Workdir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_mixed)
        self.assertEqual(h_mixed["Dir"], str(child_a.resolve()))

        # Cross-project single-task bundle from orchestrator (`todo proj-a:B1 -B`) resolves Bundle-Workdir and Dir to child_a
        r_cross = self._run([str(SCRIPT), "proj-a:B1", "-B"], cwd=str(orch), check=True)
        h_cross, _ = self._parse(r_cross.stdout)
        self.assertEqual(h_cross["Task"], "B1")
        self.assertEqual(h_cross["Bundle-Workdir"], str(child_a.resolve()))
        self.assertEqual(h_cross["Dir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_cross)

        # 2. todo REVIEW -B and todo <project> REVIEW -B from orchestrator:
        #    Auto-resolves Dir to child_a, emits Task: F1,F2, Prefix: F, Status: REVIEW, and full cards
        for rev_args in (["REVIEW", "-B"], ["proj-a", "REVIEW", "-B"]):
            with self.subTest(rev_args=rev_args):
                r_rev = self._run([str(SCRIPT), *rev_args], cwd=str(orch), check=True)
                h_rev, p_rev = self._parse(r_rev.stdout)
                self.assertEqual(h_rev["Task"], "F1,F2")
                self.assertEqual(h_rev["Prefix"], "F")
                self.assertEqual(h_rev["Status"], "REVIEW")
                self.assertEqual(h_rev["Bundle-Workdir"], str(child_a.resolve()))
                self.assertNotIn("Workdir", h_rev)
                self.assertEqual(h_rev["Dir"], str(child_a.resolve()))
                self.assertIn("### 🔎 [REVIEW] F1: Alpha one", p_rev[1][1])
                self.assertIn("Alpha 1 body", p_rev[1][1])
                self.assertIn("### 🔎 [REVIEW] F2: Alpha two", p_rev[1][1])
                self.assertIn("Alpha 2 body", p_rev[1][1])

        # 3. todo --next -B (selects top ready REVIEW task F1 ahead of NEXT B1; status filter NEXT selects B1) and todo --last -B
        r_next_rev_b = self._run([str(SCRIPT), "proj-a", "--next", "-B"], cwd=str(orch), check=True)
        h_next_rev_b, p_next_rev_b = self._parse(r_next_rev_b.stdout)
        self.assertEqual(h_next_rev_b["Task"], "F1")
        self.assertEqual(h_next_rev_b["Prefix"], "F")
        self.assertEqual(h_next_rev_b["Status"], "REVIEW")
        self.assertEqual(h_next_rev_b["Bundle-Workdir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_next_rev_b)
        self.assertEqual(h_next_rev_b["Dir"], str(child_a.resolve()))
        self.assertIn("### 🔎 [REVIEW] F1: Alpha one", p_next_rev_b[1][1])

        r_next_b = self._run([str(SCRIPT), "proj-a", "NEXT", "--next", "-B"], cwd=str(orch), check=True)
        h_next_b, p_next_b = self._parse(r_next_b.stdout)
        self.assertEqual(h_next_b["Task"], "B1")
        self.assertEqual(h_next_b["Prefix"], "B")
        self.assertEqual(h_next_b["Status"], "NEXT")
        self.assertEqual(h_next_b["Title"], "Alpha bug")
        self.assertEqual(h_next_b["Bundle-Workdir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_next_b)
        self.assertEqual(h_next_b["Dir"], str(child_a.resolve()))
        self.assertIn("### 🎯 [NEXT] B1: Alpha bug", p_next_b[1][1])
        self.assertIn("Alpha bug body", p_next_b[1][1])

        r_last_b = self._run([str(SCRIPT), "proj-a", "REVIEW", "--last", "-B"], cwd=str(orch), check=True)
        h_last_b, p_last_b = self._parse(r_last_b.stdout)
        self.assertEqual(h_last_b["Task"], "F2")
        self.assertEqual(h_last_b["Status"], "REVIEW")
        self.assertEqual(h_last_b["Bundle-Workdir"], str(child_a.resolve()))
        self.assertNotIn("Workdir", h_last_b)
        self.assertEqual(h_last_b["Dir"], str(child_a.resolve()))
        self.assertIn("### 🔎 [REVIEW] F2: Alpha two", p_last_b[1][1])

        # 4. General filter bundle: todo <project> NEXT -B auto-resolves Dir to project
        r_filt_b = self._run([str(SCRIPT), "proj-b", "NEXT", "-B"], cwd=str(orch), check=True)
        h_filt_b, _ = self._parse(r_filt_b.stdout)
        self.assertEqual(h_filt_b["Task"], "F1")
        self.assertEqual(h_filt_b["Prefix"], "F")
        self.assertEqual(h_filt_b["Status"], "NEXT")
        self.assertEqual(h_filt_b["Bundle-Workdir"], str(child_b.resolve()))
        self.assertNotIn("Workdir", h_filt_b)
        self.assertEqual(h_filt_b["Dir"], str(child_b.resolve()))

        # 5. Orchestrator scope consistency across todo REVIEW, todo REVIEW -l -B, todo --overview REVIEW -B, and todo --done REVIEW
        r_rev_list = self._run([str(SCRIPT), "REVIEW"], cwd=str(orch), check=True)
        self.assertIn("proj-a:F1", r_rev_list.stdout)
        self.assertIn("proj-a:F2", r_rev_list.stdout)

        # Single-project filter (`todo orch REVIEW -l -B` / `todo orch REVIEW --overview -B`) scopes to orch
        r_rev_l_b = self._run([str(SCRIPT), "orch", "REVIEW", "-l", "-B"], cwd=str(orch), check=True)
        h_rev_l_b, p_rev_l_b = self._parse(r_rev_l_b.stdout)
        self.assertNotIn("Task", h_rev_l_b)
        self.assertEqual(h_rev_l_b["Bundle-Workdir"], str(orch.resolve()))
        self.assertNotIn("Workdir", h_rev_l_b)
        self.assertEqual(h_rev_l_b["Dir"], str(orch.resolve()))
        self.assertIn("No matching tasks", p_rev_l_b[1][1])

        r_rev_ov_b = self._run([str(SCRIPT), "orch", "REVIEW", "--overview", "-B"], cwd=str(orch), check=True)
        h_rev_ov_b, _ = self._parse(r_rev_ov_b.stdout)
        self.assertNotIn("Task", h_rev_ov_b)
        self.assertEqual(h_rev_ov_b["Bundle-Workdir"], str(orch.resolve()))
        self.assertNotIn("Workdir", h_rev_ov_b)
        self.assertEqual(h_rev_ov_b["Dir"], str(orch.resolve()))

        # Unfiltered -l / --overview in orchestrator (`todo REVIEW -l -B` / `todo REVIEW --overview -B`) spans .todo_projects
        for ws_view_flag in ("-l", "--overview"):
            r_rev_wl_b = self._run([str(SCRIPT), "REVIEW", ws_view_flag, "-B"], cwd=str(orch), check=True)
            h_rev_wl_b, p_rev_wl_b = self._parse(r_rev_wl_b.stdout)
            self.assertEqual(h_rev_wl_b["Task"], "F1,F2")
            self.assertEqual(h_rev_wl_b["Bundle-Workdir"], str(child_a.resolve()))
            self.assertNotIn("Workdir", h_rev_wl_b)
            self.assertEqual(h_rev_wl_b["Dir"], str(child_a.resolve()))
            self.assertIn("proj-a:F1", p_rev_wl_b[1][1])
            self.assertIn("proj-a:F2", p_rev_wl_b[1][1])

        # `todo --done REVIEW` from orchestrator without project filter archives REVIEW tasks across configured .todo_projects
        r_done_rev = self._run([str(SCRIPT), "--done", "REVIEW", "-m", "approved"], cwd=str(orch), check=True)
        self.assertIn("moved F1 ([DONE])", r_done_rev.stdout)
        self.assertIn("moved F2 ([DONE])", r_done_rev.stdout)
        r_done_list = self._run([str(SCRIPT), "DONE"], cwd=str(orch), check=True)
        self.assertIn("proj-a:F1", r_done_list.stdout)
        self.assertIn("proj-a:F2", r_done_list.stdout)

    def test_explicit_bundle_activation_and_plain_pipe_default(self):
        self._setup_task()
        drop = ("TODO_MD_PLAIN", "TODO_MD_BUNDLE", "RUN_BLOCK_STEP_STDOUT_INO", "IN_RUN_BLOCK")
        base_env = {k: v for k, v in os.environ.items() if k not in drop}
        cases = (
            ({}, ["F1"], False),
            ({}, [], False),
            ({}, ["--overview"], False),
            ({"IN_RUN_BLOCK": "1"}, ["F1"], False),
            ({"IN_RUN_BLOCK": "1", "RUN_BLOCK_STEP_STDOUT_INO": "1:1"}, ["F1"], False),
            ({}, ["-B", "F1"], True),
            ({}, ["F1", "-B"], True),
            ({}, ["--bundle", "F1"], True),
            ({}, ["--show", "-B", "F1"], True),
            ({}, ["--plain", "F1"], False),
            ({"TODO_MD_PLAIN": "1"}, ["F1"], False),
            ({"TODO_MD_PLAIN": "1"}, ["-B", "F1"], True),
            ({"TODO_MD_PLAIN": "1"}, ["--bundle", "F1"], True),
            ({}, ["-B", "--plain", "F1"], True),
            ({"TODO_MD_BUNDLE": "1"}, ["F1"], True),
            ({"TODO_MD_BUNDLE": "1"}, ["--plain", "F1"], False),
            ({"TODO_MD_BUNDLE": "1", "TODO_MD_PLAIN": "1"}, ["F1"], False),
            ({"TODO_MD_BUNDLE": "1", "TODO_MD_PLAIN": "1"}, ["-B", "F1"], True),
        )
        for extra, args, expected in cases:
            with self.subTest(extra=extra, args=args):
                r = self._run(
                    [str(SCRIPT), *args], env={**base_env, **extra}, check=True
                )
                self.assertEqual("Bundle-Protocol: 1" in r.stdout, expected, msg=r.stdout)

        removed_symbols = (
            "BUNDLE_CONSUMER_NAMES",
            "STANDARD_FILTER_NAMES",
            "SHELL_WRAPPER_NAMES",
            "_normalize_cmd_token",
            "_argv_executable_name",
            "_pipeline_consumer_from_shell_c",
            "_classify_process_tokens",
            "_read_proc_tokens",
            "_read_proc_ppid_pgid",
            "_ancestor_pids",
            "_linux_fifo_is_standard_filter",
            "_ps_fifo_is_standard_filter",
            "_fifo_is_standard_filter",
        )
        for sym in removed_symbols:
            with self.subTest(removed_symbol=sym):
                self.assertFalse(hasattr(self.todo_md_mod, sym), f"{sym} should be removed")

        for args, expected in (
            ("F1", False),
            ("", False),
            ("-B F1", True),
            ("--bundle F1", True),
        ):
            with self.subTest(pipe_args=args):
                cmd = f"{SCRIPT} {args} | cat".strip()
                r_pipe = self._run_subprocess(
                    ["sh", "-c", cmd],
                    env=base_env,
                    check=True,
                )
                self.assertEqual(
                    "Bundle-Protocol: 1" in r_pipe.stdout,
                    expected,
                    msg=f"cmd={cmd!r}\nstdout={r_pipe.stdout}",
                )

    def test_help_documents_bundle_flags(self):
        r = self._run([str(SCRIPT), "--help"], check=True)
        for frag in ("-B, --bundle", "--plain", "role=ROLE", "TODO_MD_BUNDLE", "TODO_MD_PLAIN"):
            with self.subTest(frag=frag):
                self.assertIn(frag, r.stdout)
        self.assertNotIn("--no-files", r.stdout)

    def test_help_drops_no_wip_and_role_flags(self):
        r = self._run([str(SCRIPT), "--help"], check=True)
        self.assertNotIn("--no-wip", r.stdout)
        self.assertNotIn("--role", r.stdout)
        self.assertNotIn("--by-role", r.stdout)

    def test_role_override_emits_role_header(self):
        self._setup_task()
        cases = (
            (["F1", "role=plan"], "plan"),
            (["role=plan", "F1"], "plan"),
            (["--show", "F1", "role=law"], "law"),
            (["F1", "role=work"], "work"),
        )
        for args, role in cases:
            with self.subTest(args=args):
                r = self._run([str(SCRIPT), "--bundle", *args], check=True)
                headers, parts = self._parse(r.stdout)
                self.assertEqual(headers["Role"], role)
                self.assertIn("--depends", parts[0][1])
                self.assertIn("### 🎯 [NEXT] F1:", self._todo())

    def test_role_override_on_context_streams(self):
        self._setup_task()
        (self.tmp / ".todo_projects").write_text(".\n", encoding="utf-8")
        for args, expected_role in (
            (["role=work"], "work"),
            (["--overview", "role=work"], "work"),
            (["-l", "role=plan"], "plan"),
        ):
            with self.subTest(args=args):
                r = self._run([str(SCRIPT), "--bundle", *args], check=True)
                headers, parts = self._parse(r.stdout)
                self.assertNotIn("Task", headers)
                self.assertEqual(headers["Role"], expected_role)
                self.assertIn("--depends", parts[0][1])
        r = self._run([str(SCRIPT), "--bundle", "--last", "NEXT", "role=plan"], check=True)
        headers, parts = self._parse(r.stdout)
        self.assertEqual((headers["Task"], headers["Role"]), ("F1", "plan"))
        self.assertIn("--depends", parts[0][1])

    def test_embedded_rule_is_single_pure_markdown_file(self):
        mod = self.todo_md_mod
        with unittest.mock.patch.object(mod.sys, "argv", [str(SCRIPT)]):
            full = mod.get_embedded_todo_rule()
        self.assertIn("--depends", full)
        self.assertFalse(hasattr(mod, "EMBEDDED_RULE_TODO_MD_WORK"))
        self.assertIn("{{cmd:todo}}", full)
        with unittest.mock.patch.object(mod.sys, "argv", ["/usr/local/bin/custom-todo"]):
            custom_rule = mod.get_embedded_todo_rule()
            self.assertIn("{{cmd:custom-todo}}", custom_rule)
            self.assertNotIn("{{cmd:todo}}", custom_rule)
        text = (ROOT / "agents" / "todo.md").read_text(encoding="utf-8")
        self.assertIn("{{cmd:todo}}", text)
        self.assertNotIn("[if ", text)
        self.assertNotIn("[endif]", text)

    def test_bundle_headers_custom_prog_and_prelaunch_archive_creation(self):
        # 1. Standard TODO.md without TODO_ARCHIVE.md -> bundle mode creates empty TODO_ARCHIVE.md before stream
        proj = self.tmp / "prelaunch_std"
        proj.mkdir()
        todo_p = proj / "TODO.md"
        arch_p = proj / "TODO_ARCHIVE.md"
        todo_p.write_text("# 🎯 [NEXT] F1: Prelaunch archive test\n\n- Body.\n", encoding="utf-8")
        self.assertFalse(arch_p.exists())

        r = self._run_in_process(["/usr/local/bin/todo-custom", "-C", str(proj), "-B", "F1"], check=True)
        self.assertTrue(arch_p.is_file())
        self.assertEqual(arch_p.read_text(encoding="utf-8"), "")
        headers, parts = self._parse(r.stdout)
        self.assertEqual(headers["Bundle-Workdir"], str(proj.resolve()))
        self.assertNotIn("Workdir", headers)
        self.assertEqual(headers["Dir"], str(proj.resolve()))
        self.assertEqual(headers["Cmd"], "todo-custom")
        self.assertIn("{{cmd:todo-custom}}", parts[0][1])

        # 2. Standalone -f <stem>.md without <stem>_ARCHIVE.md -> bundle mode creates <stem>_ARCHIVE.md
        custom_dir = self.tmp / "prelaunch_custom"
        custom_dir.mkdir()
        custom_act = custom_dir / "tickets.md"
        custom_arch = custom_dir / "tickets_ARCHIVE.md"
        custom_act.write_text("# 🎯 [NEXT] F1: Custom ticket\n", encoding="utf-8")
        self.assertFalse(custom_arch.exists())

        for b_args in (["-f", str(custom_act), "-B", "F1"], ["-f", str(custom_act), "-B"], ["-f", str(custom_act), "-B", "NEXT"]):
            with self.subTest(b_args=b_args):
                if custom_arch.exists():
                    custom_arch.unlink()
                r_c = self._run([str(SCRIPT), *b_args], check=True)
                self.assertTrue(custom_arch.is_file())
                h_c, _ = self._parse(r_c.stdout)
                self.assertEqual(h_c["Bundle-Workdir"], str(custom_dir.resolve()))
                self.assertNotIn("Workdir", h_c)
                self.assertEqual(h_c["Dir"], str(custom_dir.resolve()))
                self.assertEqual(h_c["Cmd"], "todo")

        # 3. Read-only parent directory without archive file -> bundle emission still succeeds without OSError
        ro_dir = self.tmp / "prelaunch_ro"
        ro_dir.mkdir()
        (ro_dir / "TODO.md").write_text("# 🎯 [NEXT] F1: Read-only parent task\n", encoding="utf-8")
        ro_dir.chmod(0o555)
        try:
            r_ro = self._run([str(SCRIPT), "-C", str(ro_dir), "-B", "F1"], check=True)
            h_ro, _ = self._parse(r_ro.stdout)
            self.assertEqual(h_ro["Bundle-Workdir"], str(ro_dir.resolve()))
            self.assertNotIn("Workdir", h_ro)
            self.assertEqual(h_ro["Dir"], str(ro_dir.resolve()))
        finally:
            ro_dir.chmod(0o755)

        # 4. Same-directory standard project + custom -f file: bundling standard project only creates TODO_ARCHIVE.md
        co_dir = self.tmp / "prelaunch_coexist"
        co_dir.mkdir()
        (co_dir / "TODO.md").write_text("# 🎯 [NEXT] F1: Standard project task\n", encoding="utf-8")
        (co_dir / "custom.md").write_text("# 🎯 [NEXT] F2: Custom file task\n", encoding="utf-8")
        (co_dir / ".todo_projects").write_text("std=.\n", encoding="utf-8")
        r_co = self._run([str(SCRIPT), "-f", str(co_dir / "custom.md"), "-B", "std:F1"], check=True)
        self.assertTrue((co_dir / "TODO_ARCHIVE.md").is_file())
        self.assertFalse((co_dir / "custom_ARCHIVE.md").exists())
        h_co, _ = self._parse(r_co.stdout)
        self.assertEqual(h_co["Task"], "F1")


    def test_hold_full_card_bundle_emits_waiting_notes_dependencies_and_blocks_summary(self):
        ws = self.tmp / "ws_hold_bundle"
        orch = ws / "orch"
        child_a = ws / "proj-a"
        child_b = ws / "proj-b"
        for d in (orch, child_a, child_b):
            d.mkdir(parents=True)
            self._run([str(SCRIPT), "--init"], cwd=str(d), check=True)
        (orch / ".todo_projects").write_text("orch\nproj-a\nproj-b\n", encoding="utf-8")

        self._run([str(SCRIPT), "--add", "D", "Done prerequisite"], cwd=str(child_a), check=True)
        self._run([str(SCRIPT), "--done", "--archive", "D1", "-m", "done"], cwd=str(child_a), check=True)
        self._run(
            [
                str(SCRIPT),
                "--add",
                "F",
                "Held task alpha",
                "--status",
                "HOLD",
                "-m",
                "waiting on credentials",
                "--depends",
                "D1",
                "-b",
                "- Full held card body alpha.",
            ],
            cwd=str(child_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Blocked child dependent", "--next", "--depends", "F1"],
            cwd=str(child_a),
            check=True,
        )
        self._run(
            [str(SCRIPT), "--add", "F", "Cross-repo dependent", "--next", "--depends", "proj-a:F1"],
            cwd=str(orch),
            check=True,
        )

        for hold_args in (["HOLD", "-B"], ["proj-a", "HOLD", "-B"]):
            with self.subTest(hold_args=hold_args):
                r_hold = self._run([str(SCRIPT), *hold_args], cwd=str(orch), check=True)
                h_hold, p_hold = self._parse(r_hold.stdout)
                self.assertEqual(h_hold["Task"], "F1")
                self.assertEqual(h_hold["Prefix"], "F")
                self.assertEqual(h_hold["Status"], "HOLD")
                self.assertEqual(h_hold["Title"], "Held task alpha")
                self.assertEqual(h_hold["Bundle-Workdir"], str(child_a.resolve()))
                self.assertNotIn("Workdir", h_hold)
                self.assertEqual(h_hold["Dir"], str(child_a.resolve()))
                prompt_body = p_hold[1][1]
                self.assertIn("### ⏸️ [HOLD] F1: Held task alpha\n\n> - **Depends on:** `D1`\n> - **Note:** waiting on credentials", prompt_body)
                self.assertIn("- Full held card body alpha.", prompt_body)
                self.assertIn("Dependencies (ready): D1 ✅ [DONE]", prompt_body)
                self.assertIn("Blocks (2 open): F1 🎯 [NEXT], proj-a:F2 🎯 [NEXT]", prompt_body)

    def test_single_line_header_value_sanitization_and_no_workdir_headers(self):
        self._setup_task()
        mod = self.todo_md_mod
        self.assertEqual(mod._sanitize_header_value("  line1\r\nline2\0line3  "), "line1 line2 line3")
        self.assertEqual(
            mod._sanitize_header_line("Title:   First\n\rSecond\0Third  "),
            "Title: First Second Third",
        )

        # Direct _with_task_headers and _write_stream sanitization with multiline values and Workdir stripping
        raw_headers = [
            "Task: F1",
            "Prefix: F",
            "Status: NEXT",
            "Title:  Multi\nline\r\ntitle\0with nulls  ",
            f"Workdir: {self.tmp.resolve()}",
            f"Bundle-Workdir: {self.tmp.resolve()}",
        ]
        cleaned = mod._with_task_headers(raw_headers, role="  work\nlead\0 ", task_dir=self.tmp)
        self.assertNotIn(f"Workdir: {self.tmp.resolve()}", cleaned)
        self.assertFalse(any(h.startswith(("Workdir:", "Bundle-Workdir:")) for h in cleaned))
        self.assertIn("Title: Multi line title with nulls", cleaned)
        self.assertIn(f"Dir: {self.tmp.resolve()}", cleaned)
        self.assertIn("Role: work lead", cleaned)

        # _build_matched_task_preamble sanitizes multiline title and omits Workdir
        matched = [(self.tmp, {"id": "F1", "status": "NEXT", "title": "  Split\r\nTitle\0Here  ", "file": "TODO.md"})]
        m_headers, tid_csv, _ = mod._build_matched_task_preamble(self.tmp, matched)
        self.assertEqual(tid_csv, "F1")
        self.assertIn("Title: Split Title Here", m_headers)
        self.assertIn(f"Dir: {self.tmp.resolve()}", m_headers)
        self.assertFalse(any(h.startswith(("Workdir:", "Bundle-Workdir:")) for h in m_headers))

        # End-to-end _write_stream never splits preamble across blank lines on multiline header values
        opts = mod.BundleOptions(enabled=True, role="plan\nreview", argv=["-B", "F1"], bundle_flag=True)
        _, stream_out = mod._capture(
            lambda: (
                mod._write_stream(
                    opts,
                    ["Task: F1", "Title: Alpha\n\nBeta\r\nGamma\0Delta"],
                    {"kind": "prompt", "id": "F1", "name": "TODO.md:F1", "chain": mod.BUNDLE_CHAIN},
                    "# 🎯 [NEXT] F1: Test\n",
                    task_dir=self.tmp,
                )
                or 0
            )
        )
        head, sep, rest = stream_out.partition("\n\n")
        self.assertTrue(sep)
        self.assertTrue(rest.startswith("===== Rules ====="))
        parsed_headers, _ = self._parse(stream_out)
        self.assertEqual(parsed_headers["Title"], "Alpha Beta Gamma Delta")
        self.assertEqual(parsed_headers["Role"], "plan review")
        self.assertEqual(parsed_headers["Bundle-Workdir"], str(self.tmp.resolve()))
        self.assertEqual(parsed_headers["Dir"], str(self.tmp.resolve()))
        self.assertNotIn("Workdir", parsed_headers)
        preamble_keys = [line.split(": ", 1)[0] for line in head.splitlines()]
        self.assertEqual(
            preamble_keys[:5],
            ["Bundle-Protocol", "Bundle-Name", "Bundle-Command", "Bundle-Boundary", "Bundle-Workdir"],
        )

        # When workdir is empty (no task_dir and no Dir/Workdir in headers), Bundle-Workdir is omitted
        _, empty_dir_out = mod._capture(
            lambda: (
                mod._write_stream(
                    opts,
                    ["Task: F1"],
                    {"kind": "prompt", "id": "F1", "name": "TODO.md:F1", "chain": mod.BUNDLE_CHAIN},
                    "# 🎯 [NEXT] F1: Test\n",
                )
                or 0
            )
        )
        empty_dir_headers, _ = self._parse(empty_dir_out)
        self.assertNotIn("Bundle-Workdir", empty_dir_headers)
        self.assertNotIn("Dir", empty_dir_headers)
        self.assertNotIn("Workdir", empty_dir_headers)

    def test_v2_cards_bundle_clean_title_headers_and_card_bodies(self):
        proj = self.tmp / "v2_bundle_proj"
        proj.mkdir()
        (proj / "TODO_ARCHIVE.md").write_text("", encoding="utf-8")
        (proj / "TODO.md").write_text(
            "### 🎯 [NEXT] F1: V2 bundle feature\n"
            "> - **Note:** top priority note\n"
            "\n"
            "Primary prose paragraph.\n"
            "\n"
            "#### Deliverables\n"
            "\n"
            "- Ship v2 bundle test.\n"
            "\n"
            "---\n"
            "\n"
            "### ⏸️ [HOLD] F2: V2 held dependent\n"
            "> - **Note:** waiting on review\n"
            "> - **Depends on:** `F1`\n"
            "\n"
            "Held prose body.\n"
            "\n"
            "---\n",
            encoding="utf-8",
        )

        # Single v2 card bundle (`todo -B F1` and `todo --next -B`)
        for args in (["-B", "F1"], ["--next", "-B"]):
            with self.subTest(args=args):
                r_f1 = self._run([str(SCRIPT), *args], cwd=str(proj), check=True)
                h_f1, p_f1 = self._parse(r_f1.stdout)
                self.assertEqual(h_f1["Task"], "F1")
                self.assertEqual(h_f1["Status"], "NEXT")
                self.assertEqual(h_f1["Title"], "V2 bundle feature")
                body_f1 = p_f1[1][1]
                self.assertIn("### 🎯 [NEXT] F1: V2 bundle feature\n> - **Note:** top priority note", body_f1)
                self.assertIn("#### Deliverables", body_f1)
                self.assertIn("Blocks (1 open): F2 ⏸️ [HOLD]", body_f1)
                self.assertNotIn("\n---", body_f1)

        # Matched-task status bundle (`todo HOLD -B`) uses _build_matched_task_preamble with clean base Title
        r_hold = self._run([str(SCRIPT), "HOLD", "-B"], cwd=str(proj), check=True)
        h_hold, p_hold = self._parse(r_hold.stdout)
        self.assertEqual(h_hold["Task"], "F2")
        self.assertEqual(h_hold["Status"], "HOLD")
        self.assertEqual(h_hold["Title"], "V2 held dependent")
        body_hold = p_hold[1][1]
        self.assertIn("### ⏸️ [HOLD] F2: V2 held dependent", body_hold)
        self.assertIn("> - **Depends on:** `F1`", body_hold)
        self.assertIn("Dependencies (blocked): F1 🎯 [NEXT]", body_hold)
        self.assertNotIn("\n---", body_hold)


    def test_compact_archived_task_bundles_hydrate_git_bodies_and_fallback_without_git(self):
        repo = self.tmp / "bundle_git_compact"
        repo.mkdir()
        self._run_subprocess(["git", "init"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.name", "Test User"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True)

        (repo / "TODO.md").write_text("### 🎯 [NEXT] F3: Open item\n\nOpen.\n", encoding="utf-8")
        (repo / "TODO_ARCHIVE.md").write_text(
            "### ✅ [DONE] F2: Bundled beta\n\n"
            "> - **Note:** 2026-12-18, b222\n\n"
            "Recovered beta bundle prose.\n\n"
            "---\n\n"
            "### ✅ [DONE] F1: Bundled alpha\n\n"
            "> - **Depends on:** `D1`\n"
            "> - **Note:** 2026-12-17, a111\n\n"
            "Recovered alpha bundle prose.\n\n"
            "---\n\n"
            "### ✅ [DONE] D1: Bundled design\n\n"
            "> - **Note:** 2026-12-16, d000\n\n"
            "Recovered design prose.\n",
            encoding="utf-8",
        )
        self._run_subprocess(["git", "add", "TODO.md", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Full archived cards"], cwd=str(repo), check=True)

        compact_arch = (
            "- ✅ [DONE] F2: Bundled beta — *2026-12-18, b222*\n"
            "- ✅ [DONE] F1: Bundled alpha — *2026-12-17, a111* · depends: `D1`\n"
            "- ✅ [DONE] D1: Bundled design — *2026-12-16, d000*\n"
        )
        (repo / "TODO_ARCHIVE.md").write_text(compact_arch, encoding="utf-8")
        self._run_subprocess(["git", "add", "TODO_ARCHIVE.md"], cwd=str(repo), check=True)
        self._run_subprocess(["git", "commit", "-m", "Compact archive"], cwd=str(repo), check=True)

        # Single-task bundle (-B F1) hydrates full card & body while keeping TODO_ARCHIVE.md untouched
        r_single = self._run([str(SCRIPT), "-B", "F1"], cwd=str(repo), check=True)
        h_single, p_single = self._parse(r_single.stdout)
        self.assertEqual(h_single["Task"], "F1")
        self.assertEqual(h_single["Status"], "DONE")
        self.assertEqual(h_single["Title"], "Bundled alpha")
        self.assertEqual(p_single[1][0]["name"], "TODO_ARCHIVE.md:F1")
        self.assertIn("### ✅ [DONE] F1: Bundled alpha", p_single[1][1])
        self.assertIn("Recovered alpha bundle prose.", p_single[1][1])
        self.assertIn("Dependencies (ready): D1 ✅ [DONE]", p_single[1][1])
        self.assertEqual((repo / "TODO_ARCHIVE.md").read_text(encoding="utf-8"), compact_arch)

        # Multi-task bundle (-B F1 F2) hydrates both cards and parses the historical Git blob once
        r_multi = self._run([str(SCRIPT), "-B", "F1", "F2"], cwd=str(repo), check=True)
        h_multi, p_multi = self._parse(r_multi.stdout)
        self.assertEqual(h_multi["Task"], "F1,F2")
        self.assertEqual(h_multi["Status"], "DONE")
        self.assertEqual(p_multi[1][0]["name"], "TODO_ARCHIVE.md:F1,F2")
        self.assertIn("Recovered alpha bundle prose.", p_multi[1][1])
        self.assertIn("Recovered beta bundle prose.", p_multi[1][1])

        # Fallback without .git succeeds cleanly and emits canonical card metadata & dependency footer
        nogit = self.tmp / "bundle_nogit_compact"
        nogit.mkdir()
        (nogit / "TODO.md").write_text("### 🎯 [NEXT] F3: Active\n", encoding="utf-8")
        (nogit / "TODO_ARCHIVE.md").write_text(compact_arch, encoding="utf-8")
        r_ng = self._run([str(SCRIPT), "-B", "F1"], cwd=str(nogit), check=True)
        h_ng, p_ng = self._parse(r_ng.stdout)
        self.assertEqual(h_ng["Task"], "F1")
        self.assertEqual(h_ng["Status"], "DONE")
        self.assertIn("### ✅ [DONE] F1: Bundled alpha", p_ng[1][1])
        self.assertIn("> - **Note:** 2026-12-17, a111", p_ng[1][1])
        self.assertIn("Dependencies (ready): D1 ✅ [DONE]", p_ng[1][1])


if __name__ == "__main__":
    unittest.main()
