#!/usr/bin/env python3
"""Tests for todo CLI flags, lazy imports, project selector, and install.sh."""

import contextlib
import io
import os
import re
import sys
import unittest
from unittest import mock
from tests.helpers import INSTALL_SH, ROOT, SCRIPT, TodoMdTestCase


class TestCli(TodoMdTestCase):
    def test_help_version_and_agents(self):
        rh = self._run_subprocess([str(SCRIPT), "-h"], check=True)
        self.assertIn("Usage:", rh.stdout)
        flat = self._flat_text(rh.stdout)
        self.assertNotIn("resume", rh.stdout)
        self.assertIn("--promote <ID>...", rh.stdout)
        self.assertIn("--status <ID>... <STATUS>", rh.stdout)
        self.assertIn("--reopen <ID>...", rh.stdout)
        self.assertIn("--done <ID|REVIEW>...", rh.stdout)
        self.assertIn("--cancel <ID>...", rh.stdout)
        self.assertIn("--reopen", rh.stdout)
        self.assertIn("-C DIR", rh.stdout)
        self.assertIn("-p PROJ, --project PROJ", rh.stdout)
        self.assertIn("-f FILE, --file FILE", rh.stdout)
        self.assertIn("--add", rh.stdout)
        self.assertIn("--prefix PREFIX", rh.stdout)
        self.assertIn(
            "Options: --prefix PREFIX, --status STATUS, -r/--ready, -s/--search QUERY, -F/--focused, -n N/--limit N, --archive, --all, --full",
            flat,
        )
        self.assertIn("--edit", rh.stdout)
        self.assertIn("--append", rh.stdout)

        rv = self._run_subprocess([str(SCRIPT), "--version"], check=True)
        ver = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(rv.stdout.strip(), f"todo {ver}")

        self.assertNotIn("--agents", rh.stdout)
        rule_txt = (ROOT / "agents/todo.md").read_text(encoding="utf-8")
        rule_lines = rule_txt.splitlines()
        self.assertGreaterEqual(len(rule_lines), 25)
        self.assertLessEqual(len(rule_lines), 45)
        for ln in rule_lines:
            self.assertLessEqual(len(ln), 80, ln)
        self.assertIn("TODO_ARCHIVE.md", rule_txt)
        self.assertIn("--reopen <ID>", rule_txt)
        self.assertNotIn("[-c]", rule_txt)
        self.assertNotIn("Mode: ", rule_txt)
        self.assertIn("-C <dir>", rule_txt)
        self.assertIn("-p <project>` / `--project", rule_txt)
        self.assertIn("-f <path>` / `--file <path>", rule_txt)
        self.assertIn("[-F|--focused]", rule_txt)
        self.assertIn("Do not run `{{cmd:todo}} --all --tree`", rule_txt)
        self.assertNotIn("-h", rule_txt)
        self.assertIn("— *<note>*", rule_txt)
        self.assertIn("--status <ID> WIP", rule_txt)
        flat_rule = " ".join(rule_txt.split())
        self.assertIn("keeping existing `- Depends on:`", flat_rule)
        self.assertIn("--depends ''", rule_txt)
        self.assertIn("{{cmd:todo}} <ID>` inspects current body", rule_txt)
        self.assertIn("appends lines to the end of the body", flat_rule)
        self.assertIn("-l|--list", rule_txt)
        self.assertIn("-r, --ready", rh.stdout)
        self.assertNotIn("queue <ID>", rh.stdout)
        self.assertNotIn("Alias for chain", rh.stdout)
        for help_frag in (
            "--overview [--full]",
            "-t, --tree",
            "--numbered[=left|right]",
            "-n N, --limit N",
            "--prefix PREFIX",
            "--status STATUS",
            "-F, --focused, --focus",
            "-s, --search QUERY",
            "--show <ID>...",
            "--next-id [FILTER...]",
            "--next [FILTER...]",
            "--last-id [FILTER...]",
            "--last [FILTER...]",
            "--update [--check | --force]",
        ):
            with self.subTest(help_frag=help_frag):
                self.assertIn(help_frag, rh.stdout)
        self.assertIn("--rename <OLD> <NEW|P>...", rh.stdout)
        self.assertIn("--edit <ID>... [opts]", rh.stdout)
        self.assertIn("--append <ID>... [-b TEXT|-]", rh.stdout)
        for doc_frag in ("-b/--body", "-t/--title TITLE", "TODO_MD_NAME", "TODO_MD_INSTALL_DIR"):
            with self.subTest(doc_frag=doc_frag):
                self.assertIn(doc_frag, flat)
        self.assertNotIn("files [<ID>...]", rh.stdout)
        self.assertNotIn("check-update", rh.stdout)
        self.assertNotIn("--highlight", rh.stdout)
        self.assertNotIn("queue <ID>", rule_txt)
        self.assertIn("--rename <OLD> <NEW|PREFIX> | <OLD>=<NEW|PREFIX>...", rule_txt)
        self.assertIn("--edit <ID>...", rule_txt)
        self.assertIn("--append <ID>...", rule_txt)
        self.assertIn("--promote <ID>...", rule_txt)
        self.assertNotIn("files [<ID>...]", rule_txt)
        self.assertNotIn("--numbered", rule_txt)
        self.assertNotIn("--include-hold", rule_txt)
        self.assertIn("--next-id", rule_txt)
        self.assertIn("--last-id", rule_txt)
        self.assertIn("A -> B -> C", rule_txt)
        self.assertIn("do not add a", rule_txt)
        self.assertIn("separate `- Order:` field", rule_txt)
        self.assertIn("auto-assigns and prints `<ID>`", rule_txt)
        self.assertIn('--depends "A, B -> C, D -> E"', rule_txt)
        self.assertNotIn('"(X, A) -> (B, Y)"', rule_txt)
        self.assertNotIn("Status readiness contract:", rule_txt)
        self.assertNotIn("Task ID prefixes (`A-Z`):", rule_txt)
        self.assertNotIn("context-bundle-protocol", rule_txt)
        self.assertNotIn("auto-normalize", rule_txt)
        self.assertNotIn("{{cmd:todo}} --ids", rule_txt)
        self.assertNotIn("Bundle-Name", rule_txt)
        self.assertNotIn("Files:", rule_txt)
        self.assertNotIn("strips any existing `- Role:` line", rule_txt)
        self.assertNotIn("role=work", rule_txt)
        self.assertNotIn("role=plan", rule_txt)
        self.assertNotIn("role=review", rule_txt)
        self.assertIn("Task ID prefixes:", rh.stdout)
        self.assertIn("L Legislative rule task (agents/, AGENTS.md; archived directly by --done)", flat)
        self.assertNotIn("--role", rh.stdout)
        self.assertNotIn("--by-role", rh.stdout)
        self.assertNotIn("[-B|--bundle]", rule_txt)
        agents_doc = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for ln in agents_doc.splitlines():
            self.assertLessEqual(len(ln), 80, ln)
        self.assertIn("todo --check", agents_doc)
        self.assertIn("todo --ids", agents_doc)
        self.assertIn("todo <ID> -F", agents_doc)
        self.assertIn("todo --next-id <ID>", agents_doc)
        self.assertIn("todo HOLD -B", agents_doc)
        self.assertIn("Lane 1..K", agents_doc)
        self.assertIn("Blocks: ...", agents_doc)
        self.assertIn("-B, --bundle", rh.stdout)
        self.assertFalse((ROOT / "install.ps1").exists())

    def _assert_help_aligned(self, text: str) -> None:
        lines = text.splitlines()
        width = self.todo_md_mod.help_display_width
        too_long = [ln for ln in lines if width(ln) > 100]
        self.assertEqual(too_long, [])
        too_many_bytes = [ln for ln in lines if len(ln.encode("utf-8")) > 100]
        self.assertEqual(too_many_bytes, [])
        titles = (
            "View & Search Commands:",
            "Task Lifecycle Commands:",
            "Repository & System Commands:",
            "Global options:",
            "Quest-Log options:",
            "Task ID prefixes:",
            "Environment:",
        )
        all_cols = set()
        for title in titles:
            with self.subTest(section=title):
                heads = [i for i, ln in enumerate(lines) if ln.startswith(title)]
                self.assertEqual(len(heads), 1)
                body = []
                for ln in lines[heads[0] + 1:]:
                    if not ln.startswith("  "):
                        break
                    body.append(ln)
                self.assertTrue(body)
                cols = set()
                for ln in body:
                    if ln.startswith("   "):
                        continue
                    m = re.match(r"^  (\S+(?: \S+)*)( {2,})\S", ln)
                    self.assertIsNotNone(m, msg=ln)
                    cols.add(m.end(2))
                self.assertEqual(len(cols), 1, msg="\n".join(body))
                col = cols.pop()
                self.assertLessEqual(col, 40)
                all_cols.add(col)
                for ln in body:
                    if ln.startswith("   "):
                        self.assertEqual(len(ln) - len(ln.lstrip(" ")), col, msg=ln)
        self.assertEqual(len(all_cols), 1, msg=f"expected unified description column across sections, got {all_cols}")

    def test_readme_progressive_disclosure_and_reference_tables(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        headings = [line for line in readme.splitlines() if line.startswith("## ")]
        self.assertEqual(
            headings,
            [
                "## Quick Installation",
                "## Quick Start",
                "## Quest-Log Views",
                "## CLI Reference",
                "## Task ID Prefixes",
                "## Context Bundle Protocol",
                "## License",
            ],
        )
        for subheading in (
            "### Commands",
            "### Global & Quest-Log Options",
            "### Environment",
        ):
            self.assertIn(subheading, readme)
        self.assertIn("todo -B <ID> \\| context \\| run", readme)
        self.assertIn("`-B`, `--bundle`", readme)
        self.assertIn("[MIT](LICENSE)", readme)
        for line in readme.splitlines():
            self.assertLess(len(line), 600, f"README line too long ({len(line)} chars): {line[:80]}...")
        for token in (
            "--numbered",
            "--include-hold",
            "--focused",
            "--depends",
            "--promote",
            "--next-id",
            "--last-id",
            "REVIEW",
            "todo -r",
            "todo -t",
            "todo F4 -F",
        ):
            self.assertIn(token, readme)
        for env_var in (
            "TODO_MD_CWD",
            "TODO_MD_WORKSPACE",
            "TODO_MD_PROJECTS",
            "TODO_MD_COMMIT",
            "TODO_MD_NO_COMMIT",
            "TODO_MD_NO_GIT_PULL",
            "TODO_MD_BUNDLE",
            "TODO_MD_PLAIN",
            "TODO_MD_UPDATE_URL",
            "TODO_MD_NAME",
            "TODO_MD_INSTALL_DIR",
        ):
            self.assertIn(f"`{env_var}`", readme)
        self.assertIn("`-b`/`--body`", readme)
        self.assertIn("`-t`/`--title TITLE`", readme)

    def test_help_structured_sections_and_alignment(self):
        rh = self._run_subprocess([str(SCRIPT), "--help"], check=True)
        self.assertEqual(rh.stderr, "")
        lines = rh.stdout.splitlines()
        for section in (
            "Usage:",
            "View & Search Commands:",
            "Task Lifecycle Commands:",
            "Repository & System Commands:",
            "Global options:",
            "Quest-Log options:",
            "Task ID prefixes:",
            "Environment:",
        ):
            with self.subTest(section=section):
                self.assertIn(section, lines)
        self._assert_help_aligned(rh.stdout)
        with mock.patch.object(self.todo_md_mod, "prog_name", return_value="todo_custom"):
            self._assert_help_aligned(self.todo_md_mod.usage_text())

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

    def test_lazy_urllib_import_and_offline_update(self):
        probe = (
            "import contextlib, importlib.machinery, importlib.util, io, sys\n"
            "loader = importlib.machinery.SourceFileLoader('todo_probe', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('todo_probe', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "buf = io.StringIO()\n"
            "with contextlib.redirect_stdout(buf):\n"
            "    assert mod.main(['--version']) == 0\n"
            "    assert mod.main(['--init']) == 0\n"
            "    assert mod.main(['--add', 'Lazy import task']) == 0\n"
            "    assert mod.main(['--check']) == 0\n"
            "    assert mod.main(['--list']) == 0\n"
            "for banned in ('urllib.request', 'http.client', 'ssl'):\n"
            "    assert banned not in sys.modules, f'unexpectedly imported {banned}'\n"
        )
        r_probe = self._run_subprocess([sys.executable, "-c", probe, str(SCRIPT)])
        self.assertEqual(r_probe.returncode, 0, msg=r_probe.stderr)

        remote_file = self.tmp / "remote_todo"
        remote_payload = (
            "#!/usr/bin/env python3\n"
            "# todo-md-repo: vitalio/todo-md\n"
            "VERSION = '99.0.0'\n"
        )
        remote_file.write_text(remote_payload, encoding="utf-8")
        env = {**os.environ, "TODO_MD_UPDATE_URL": remote_file.as_uri()}

        r_chk = self._run_subprocess([str(SCRIPT), "--update", "--check"], env=env)
        self.assertEqual(r_chk.returncode, 0, msg=r_chk.stderr)
        self.assertIn("update available:", r_chk.stdout)
        self.assertIn("99.0.0", r_chk.stdout)
        self.assertIn("--update", r_chk.stdout)

        r_both = self._run([str(SCRIPT), "--update", "--check", "--force"], env=env)
        self.assertNotEqual(r_both.returncode, 0)

        dest_bin = self.tmp / "todo_local"
        dest_bin.write_text("# old\n", encoding="utf-8")
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = self.todo_md_mod.cmd_update(url=remote_file.as_uri(), target_path=dest_bin)
        self.assertEqual(rc, 0, msg=err_buf.getvalue())
        self.assertIn("-> 99.0.0", out_buf.getvalue())
        self.assertEqual(dest_bin.read_text(encoding="utf-8"), remote_payload)

        # Truncated or syntactically invalid update script is rejected before touching target binary
        broken_remote = self.tmp / "remote_broken"
        broken_remote.write_text(
            "#!/usr/bin/env python3\n"
            "# todo-md-repo: vitalio/todo-md\n"
            "VERSION = '100.0.0'\n"
            "def truncated(\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "invalid Python syntax"):
            self.todo_md_mod.fetch_remote_script(broken_remote.as_uri())
        chk_out, chk_err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(chk_out), contextlib.redirect_stderr(chk_err):
            self.assertEqual(self.todo_md_mod.cmd_check_update(url=broken_remote.as_uri()), 1)
        self.assertIn("invalid Python syntax", chk_err.getvalue())
        upd_out, upd_err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(upd_out), contextlib.redirect_stderr(upd_err):
            self.assertEqual(
                self.todo_md_mod.cmd_update(force=True, url=broken_remote.as_uri(), target_path=dest_bin),
                1,
            )
        self.assertIn("invalid Python syntax", upd_err.getvalue())
        self.assertEqual(dest_bin.read_text(encoding="utf-8"), remote_payload)
        self.assertEqual([p.name for p in self.tmp.glob(".todo_local.*")], [])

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

    def test_install_sh(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin"}
        r = self._run_subprocess(["sh", str(INSTALL_SH), "--dir", str(bin_dir), "--yes"], env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((bin_dir / "todo").is_file())
        installed_bytes = (bin_dir / "todo").read_bytes()
        bad_src = self.tmp / "bad_install_payload"
        bad_src.write_text(
            "#!/usr/bin/env python3\n"
            "# todo-md-repo: vitalio/todo-md\n"
            "def invalid_syntax(\n",
            encoding="utf-8",
        )
        r_bad = self._run_subprocess(
            ["sh", str(INSTALL_SH), "--dir", str(bin_dir), "--yes"],
            env={**env, "TODO_MD_UPDATE_URL": bad_src.as_uri()},
        )
        self.assertNotEqual(r_bad.returncode, 0, msg=r_bad.stdout)
        self.assertIn("invalid Python syntax", r_bad.stderr)
        self.assertEqual((bin_dir / "todo").read_bytes(), installed_bytes)
        r_un = self._run_subprocess(["sh", str(INSTALL_SH), "--dir", str(bin_dir), "--uninstall"], env=env)
        self.assertEqual(r_un.returncode, 0, r_un.stderr)
        self.assertFalse((bin_dir / "todo").exists())
        self._run_subprocess(["sh", str(INSTALL_SH), "--dir", str(bin_dir), "--yes"], env=env, check=True)
        r_cli_un = self._run([str(SCRIPT), "--uninstall"], env={**env, "TODO_MD_INSTALL_DIR": str(bin_dir)}, check=True)
        self.assertIn("uninstalled", r_cli_un.stdout)
        self.assertFalse((bin_dir / "todo").exists())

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

    def test_search_bold_yellow_substring_highlighting_and_single_card_search(self):
        proj = self.tmp / "srch"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)
        self._run(
            [str(SCRIPT), "--add", "Parser rewrite", "--next", "-b", "Mentions tokenizer details."],
            cwd=str(proj),
            check=True,
        )
        self._run([str(SCRIPT), "--add", "Docs polish", "--next", "--depends", "F1"], cwd=str(proj), check=True)
        self._run([str(SCRIPT), "--add", "Unrelated cleanup", "--next"], cwd=str(proj), check=True)

        # Body match without -F shows only matching tasks
        out = self._run([str(SCRIPT), "--search", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertIn("Parser rewrite", out)
        self.assertEqual(self._row_refs(out), ["F1"])
        self.assertNotIn("Unrelated cleanup", out)
        out_short = self._run([str(SCRIPT), "-s", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertEqual(out, out_short)

        # Bold-yellow ([1;93m) match highlighting on matched substrings only, preserving row/card styling
        env_color = {**os.environ, "FORCE_COLOR": "1"}
        env_color.pop("NO_COLOR", None)
        out_sub_hl = self._run([str(SCRIPT), "-s", "rewrite"], cwd=str(proj), env=env_color, check=True).stdout
        f1_line = [ln for ln in out_sub_hl.splitlines() if "Parser" in ln][0]
        self.assertIn("Parser \033[1;93mrewrite\033[0m", f1_line)
        self.assertFalse(f1_line.startswith("\033[1;93m"), msg=f1_line)

        # Single task card search: `todo F1 -s tokenizer`
        out_card_s = self._run([str(SCRIPT), "F1", "-s", "tokenizer"], cwd=str(proj), env=env_color, check=True).stdout
        self.assertIn("Task: F1", out_card_s)
        self.assertIn("Mentions \033[1;93mtokenizer\033[0m details.", out_card_s)
        self.assertNotEqual(self._run([str(SCRIPT), "F1", "-s", "nonexistent"], cwd=str(proj)).returncode, 0)

        # Combining -s with -F: non-matching rows dim to gray while matched rows stay white with bold-yellow spans
        out_sf = self._run([str(SCRIPT), "-s", "rewrite", "-F"], cwd=str(proj), env=env_color, check=True).stdout
        sf_f1 = [ln for ln in out_sf.splitlines() if "Parser" in ln][0]
        sf_f3 = [ln for ln in out_sf.splitlines() if "Unrelated cleanup" in ln][0]
        self.assertIn("Parser \033[1;93mrewrite\033[0m", sf_f1)
        self.assertFalse(sf_f1.startswith("\033[2m"), msg=sf_f1)
        self.assertTrue(sf_f3.startswith("\033[2m"), msg=sf_f3)

        # --full prints full task cards of matches
        out_full = self._run([str(SCRIPT), "--full", "--search", "tokenizer"], cwd=str(proj), check=True).stdout
        self.assertIn("Task: F1", out_full)
        self.assertIn("Mentions tokenizer details.", out_full)
        self.assertNotIn("Chain 1", out_full)

        # No match -> non-zero exit; archive searched with --all or --archive
        self.assertNotEqual(self._run([str(SCRIPT), "-s", "no-such-text"], cwd=str(proj)).returncode, 0)
        self._run([str(SCRIPT), "--done", "--archive", "F3"], cwd=str(proj), check=True)
        self.assertNotEqual(self._run([str(SCRIPT), "-s", "unrelated"], cwd=str(proj)).returncode, 0)
        out_arch_ql = self._run([str(SCRIPT), "--all", "-s", "unrelated"], cwd=str(proj), check=True).stdout
        self.assertIn("F3", out_arch_ql)
        self.assertIn("Unrelated cleanup", out_arch_ql)
        self.assertNotIn("Parser rewrite", out_arch_ql)
        out_arch = self._run([str(SCRIPT), "--full", "--all", "-s", "unrelated"], cwd=str(proj), check=True).stdout
        self.assertIn("Task: F3", out_arch)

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

            # First --done on non-D/L tasks transitions them to REVIEW in TODO.md without a completion date
            self._run([str(SCRIPT), "--done", "F1", "F2", "-m", "done batch"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 3)

            todo_mid = (proj / "TODO.md").read_text(encoding="utf-8")
            self.assertIn("# 🔎 [REVIEW] F1: First — *done batch*", todo_mid)
            self.assertIn("# 🔎 [REVIEW] F2: Second — *done batch*", todo_mid)

            # Second --done (or --done REVIEW) moves REVIEW tasks to TODO_ARCHIVE.md as DONE with YYYY-MM-DD date
            self._run([str(SCRIPT), "--done", "REVIEW"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 4)

            self._run([str(SCRIPT), "--cancel", "F3,F4", "-m", "drop batch"], cwd=str(proj), check=True)
            self.assertEqual(m_sync.call_count, 5)

            self._run(
                [str(SCRIPT), "--reopen", "F1", "F3", "--status", "NEXT", "-m", "back"],
                cwd=str(proj),
                check=True,
            )
            self.assertEqual(m_sync.call_count, 6)

        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        arch_txt = (proj / "TODO_ARCHIVE.md").read_text(encoding="utf-8")
        self.assertIn("# 🎯 [NEXT] F1: First — *back*", todo_txt)
        self.assertIn("# 🎯 [NEXT] F3: Third — *back*", todo_txt)
        self.assertRegex(arch_txt, r"# ✅ \[DONE\] F2: Second — \*\d{4}-\d{2}-\d{2}, done batch\*")
        self.assertRegex(arch_txt, r"# ❌ \[CANCELED\] F4: Fourth — \*\d{4}-\d{2}-\d{2}, drop batch\*")

        # Repeated task IDs and `--done <ID> REVIEW` when <ID> is already in REVIEW deduplicate targets cleanly
        r_dup_prom = self._run([str(SCRIPT), "--promote", "F1,F1", "f1"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_prom.stdout.count("F1"), 1, msg=r_dup_prom.stdout)
        r_dup_st = self._run([str(SCRIPT), "--status", "F1,f1", "WIP", "-m", "dedup wip"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_st.stdout.count("F1"), 1, msg=r_dup_st.stdout)
        # Repeated ID on --done transitions WIP -> REVIEW once (without double-stepping to DONE)
        r_dup_done1 = self._run([str(SCRIPT), "--done", "F1,F1", "-m", "ready for review"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_done1.stdout.count("F1"), 1, msg=r_dup_done1.stdout)
        self.assertIn("# 🔎 [REVIEW] F1: First", (proj / "TODO.md").read_text(encoding="utf-8"))
        # `--done F1 REVIEW` when F1 is already in REVIEW archives F1 once without failing on a second pass
        r_done_rev = self._run([str(SCRIPT), "--done", "F1", "REVIEW", "-m", "reviewed"], cwd=str(proj), check=True)
        self.assertEqual(r_done_rev.stdout.count("F1"), 1, msg=r_done_rev.stdout)
        r_dup_cancel = self._run([str(SCRIPT), "--cancel", "F3,F3", "-m", "dup cancel"], cwd=str(proj), check=True)
        self.assertEqual(r_dup_cancel.stdout.count("F3"), 1, msg=r_dup_cancel.stdout)
        r_dup_reopen = self._run(
            [str(SCRIPT), "--reopen", "F1,f1", "F3,F3", "--status", "NEXT", "-m", "reopened once"],
            cwd=str(proj),
            check=True,
        )
        self.assertEqual(r_dup_reopen.stdout.count("F1"), 1, msg=r_dup_reopen.stdout)
        self.assertEqual(r_dup_reopen.stdout.count("F3"), 1, msg=r_dup_reopen.stdout)

        # BrokenPipeError in main([...]) exits 0 cleanly without redirecting host OS stdout fd 1
        fd1_before = (os.fstat(1).st_dev, os.fstat(1).st_ino)
        with (
            mock.patch.object(self.todo_md_mod, "_dispatch", side_effect=BrokenPipeError()),
            mock.patch.object(self.todo_md_mod.os, "dup2", wraps=os.dup2) as m_dup2,
        ):
            self.assertEqual(self.todo_md_mod.main([]), 0)
        m_dup2.assert_not_called()
        self.assertEqual((os.fstat(1).st_dev, os.fstat(1).st_ino), fd1_before)
        with (self.tmp / "stdout_probe.txt").open("w+", encoding="utf-8") as tmp_stdout:
            tmp_fd = tmp_stdout.fileno()
            tmp_before = (os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino)
            with (
                contextlib.redirect_stdout(tmp_stdout),
                mock.patch.object(self.todo_md_mod, "_dispatch", side_effect=BrokenPipeError()),
            ):
                self.assertEqual(self.todo_md_mod.main(["--list"]), 0)
                self.assertEqual((os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino), tmp_before)
                os.write(tmp_fd, b"intact")
                tmp_stdout.seek(0)
                self.assertEqual(tmp_stdout.read(), "intact")
                self.assertEqual(self.todo_md_mod.main(None), 0)
                devnull_stat = os.stat(os.devnull)
                self.assertEqual(
                    (os.fstat(tmp_fd).st_dev, os.fstat(tmp_fd).st_ino),
                    (devnull_stat.st_dev, devnull_stat.st_ino),
                )
        self.assertEqual((os.fstat(1).st_dev, os.fstat(1).st_ino), fd1_before)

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

    def test_option_values_and_titles_matching_flags_or_role_do_not_collide(self):
        proj = self.tmp / "flag_val_collision"
        proj.mkdir()
        self._run([str(SCRIPT), "--init"], cwd=str(proj), check=True)

        # Adding tasks with body/note/title values matching flag names (-h, -V, -H, -B, --full, --check, role=work)
        r_add1 = self._run(
            [str(SCRIPT), "--add", "F", "role=work", "-m", "--check", "-b", "--full", "-b", "-B", "-b", "-h", "-b", "-H"],
            cwd=str(proj),
            check=True,
        )
        self.assertIn("added F1", r_add1.stdout)
        self.assertNotIn("Bundle-Protocol:", r_add1.stdout)
        self.assertNotIn("Usage:", r_add1.stdout)

        todo_txt = (proj / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("# ⚪ [NEW] F1: role=work — *--check*", todo_txt)
        self.assertIn("--full\n-B\n-h\n-H", todo_txt)

        # Editing title/note/body with flag names (-t "--check", -t "-h", -t "-H", -t "--full", -t "-B", -m "--edit")
        for flag_title in ("--check", "-h", "-H", "--full", "-B", "--done"):
            with self.subTest(flag_title=flag_title):
                self._run(
                    [str(SCRIPT), "--edit", "F1", "-t", flag_title, "-m", "--edit", "-b", "--check"],
                    cwd=str(proj),
                    check=True,
                )
                self.assertIn(f"F1: {flag_title} — *--edit*", (proj / "TODO.md").read_text(encoding="utf-8"))

        # Restore F1 content with flag tokens so search queries can match them
        self._run(
            [str(SCRIPT), "--edit", "F1", "-t", "Flag tokens in body", "-b", "Contains -h and -H and --full and -B and role=work and --check."],
            cwd=str(proj),
            check=True,
        )
        for query in ("-h", "-H", "--full", "-B", "role=work", "--check"):
            with self.subTest(search_query=query):
                r_s = self._run([str(SCRIPT), "-s", query], cwd=str(proj), check=True)
                self.assertIn("Flag tokens in body", r_s.stdout)
                self.assertNotIn("Usage:", r_s.stdout)
                self.assertNotIn("Bundle-Protocol:", r_s.stdout)
                r_card_s = self._run([str(SCRIPT), "F1", "-s", query], cwd=str(proj), check=True)
                self.assertIn("Task: F1", r_card_s.stdout)

        # Mutating status/promote/done/cancel with -m matching command flags
        self._run([str(SCRIPT), "--promote", "F1", "-m", "--promote"], cwd=str(proj), check=True)
        self.assertIn("— *--promote*", (proj / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--status", "F1", "WIP", "-m", "--status"], cwd=str(proj), check=True)
        self.assertIn("— *--status*", (proj / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--done", "F1", "-m", "--done"], cwd=str(proj), check=True)
        self.assertIn("# 🔎 [REVIEW] F1: Flag tokens in body — *--done*", (proj / "TODO.md").read_text(encoding="utf-8"))

        # `-t/--title <TITLE>` placed before `--edit` when <TITLE> is "--add"
        self.assertEqual(
            self.todo_md_mod._classify_cli_tokens(["-t", "--add", "--edit", "F1"]),
            [("-t", False), ("--add", True), ("--edit", False), ("F1", False)],
        )
        self.assertEqual(
            self.todo_md_mod._classify_cli_tokens(["--title", "--add", "--edit", "F1"]),
            [("--title", False), ("--add", True), ("--edit", False), ("F1", False)],
        )
        self._run([str(SCRIPT), "-t", "--add", "--edit", "F1"], cwd=str(proj), check=True)
        self.assertIn("F1: --add — *--done*", (proj / "TODO.md").read_text(encoding="utf-8"))

        # Positional <TITLE> in `--add` starting with '-' (e.g. `todo --add F "-B"`, `todo --add F "--full"`, `todo --add F "--check"`, `todo --add "-B"`)
        for idx_t, dash_title in enumerate(("-B", "--full", "--check", "-h", "-H"), start=2):
            with self.subTest(dash_title=dash_title):
                r_dt = self._run([str(SCRIPT), "--add", "F", dash_title], cwd=str(proj), check=True)
                self.assertIn(f"added F{idx_t}", r_dt.stdout)
                self.assertNotIn("Bundle-Protocol:", r_dt.stdout)
                self.assertIn(f"# ⚪ [NEW] F{idx_t}: {dash_title}", (proj / "TODO.md").read_text(encoding="utf-8"))
        r_single_dash = self._run([str(SCRIPT), "--add", "-B"], cwd=str(proj), check=True)
        self.assertIn("added F7", r_single_dash.stdout)
        self.assertIn("# ⚪ [NEW] F7: -B", (proj / "TODO.md").read_text(encoding="utf-8"))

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

    def test_dead_symbols_removed_and_helper_signatures(self):
        import inspect

        mod = self.todo_md_mod
        for removed_name in (
            "HELP_COMMANDS",
            "flatten_chain_tree_ordered_nodes",
            "_default_todo_header",
            "_default_archive_header",
        ):
            with self.subTest(removed_name=removed_name):
                self.assertFalse(hasattr(mod, removed_name))
        self.assertEqual(
            tuple(inspect.signature(mod._insert_task_section).parameters),
            ("file_path", "section_lines", "prepend"),
        )
        self.assertEqual(
            tuple(inspect.signature(mod._extract_session_role).parameters),
            ("args", "classified"),
        )
        role, rem = mod._extract_session_role(["F1", "role=plan"])
        self.assertEqual(role, "plan")
        self.assertEqual(rem, ["F1"])


if __name__ == "__main__":
    unittest.main()
