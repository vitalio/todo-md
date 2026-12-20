#!/usr/bin/env python3
"""CLI dispatch, structured help, self-update, installer, and module invariant tests."""

import ast
import contextlib
import importlib.util
import inspect
import io
import os
import re
import sys
import unittest
from unittest import mock
from tests.helpers import INSTALL_SH, ROOT, SCRIPT, TodoMdTestCase


class TestCli(TodoMdTestCase):
    def test_help_version_and_agents(self):
        rh = self._run([str(SCRIPT), "-h"], check=True)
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
        self.assertIn("--reopen <ID>... [--next] [-s|--status <S>] [-m", rule_txt)
        self.assertIn("`NEW` from archive", rule_txt)
        self.assertIn("`WIP`", rule_txt)
        self.assertIn("from `REVIEW`, `NEXT` with `--next`", rule_txt)
        self.assertIn("use `--status`/`--promote` on active", rule_txt)
        embedded_rule = self.todo_md_mod.get_embedded_todo_rule()
        self.assertIn("--reopen <ID>... [--next] [-s|--status <S>]", embedded_rule)
        self.assertIn("use `--status`/`--promote` on active", embedded_rule)
        self.assertIn(
            "Reopen archived (DONE/CANCELED) or REVIEW task(s) <ID>... in TODO.md "
            "(use --status or --promote on active tasks). Options: --next, -s/--status STATUS "
            "(default: NEW from archive, WIP from REVIEW), -m NOTE",
            flat,
        )
        self.assertNotIn("[-c]", rule_txt)
        self.assertNotIn("Mode: ", rule_txt)
        self.assertIn("-C <dir>", rule_txt)
        self.assertIn("-p <project>` / `--project", rule_txt)
        self.assertIn("-f <path>` / `--file <path>", rule_txt)
        self.assertIn("[-F|--focused]", rule_txt)
        self.assertIn("Do not run `{{cmd:todo}} --all --tree`", rule_txt)
        self.assertNotIn("-h", rule_txt)
        self.assertIn("`-b` takes only the Markdown task body", rule_txt)
        self.assertIn("{{cmd:todo}} --format", rule_txt)
        self.assertIn("--format", rh.stdout)
        self.assertIn("--status <ID> WIP", rule_txt)
        flat_rule = " ".join(rule_txt.split())
        self.assertIn("preserving existing `Depends on` and `Note` metadata", flat_rule)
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
        self.assertIn("D Design task (archived directly by --done)", flat)
        self.assertIn("L Legislative rule task (agents/, AGENTS.md)", flat)
        self.assertNotIn("L Legislative rule task (agents/, AGENTS.md; archived directly by --done)", flat)
        self.assertIn(
            "Transition active non-D* task(s) to 🔎 [REVIEW] in TODO.md, or archive "
            "REVIEW/D* task(s) (or with --archive) to TODO_ARCHIVE.md as ✅ [DONE].",
            flat,
        )
        self.assertNotIn("non-D*/L*", flat)
        self.assertNotIn("REVIEW/D*/L*", flat)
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
        self.assertIn("ARCHIVE_FULL_CARD_LIMIT = 20", agents_doc)
        self.assertIn("two-zone rolling archive", agents_doc)
        self.assertIn("transparent Git body recovery", agents_doc)
        for archive_help_frag in (
            "top 20 full v2 cards + compact single-line history in TODO_ARCHIVE.md",
            "recovering compact archive bodies from Git",
            "recovers compact archive bodies from Git",
            "TODO_ARCHIVE.md keeps the top 20 archived tasks as full v2 cards separated by ---",
        ):
            with self.subTest(archive_help_frag=archive_help_frag):
                self.assertIn(archive_help_frag, flat)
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
        self.assertIn("`todo --format`", readme)
        self.assertIn("`todo --reopen <ID>... [--next] [-s\\|--status S] [-m NOTE]`", readme)
        self.assertIn("`NEW` from archive, `WIP` from `REVIEW`, or `NEXT` with `--next`", readme)
        self.assertIn("use `--status <ID> WIP` or `--promote <ID>` on other active tasks", readme)
        self.assertIn("`ARCHIVE_FULL_CARD_LIMIT = 20`", readme)
        self.assertIn("two-zone rolling archive", readme)
        self.assertIn("transparent Git body recovery", readme)
        self.assertIn("compact ` · depends: ` references", readme)

    def test_help_structured_sections_and_alignment(self):
        rh = self._run([str(SCRIPT), "--help"], check=True)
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

        r_chk = self._run([str(SCRIPT), "--update", "--check"], env=env)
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
        self.assertIn("### ⚪ [NEW] F1: role=work\n\n> - **Note:** --check", todo_txt)
        self.assertIn("--full\n-B\n-h\n-H", todo_txt)

        # Editing title/note/body with flag names (-t "--check", -t "-h", -t "-H", -t "--full", -t "-B", -m "--edit")
        for flag_title in ("--check", "-h", "-H", "--full", "-B", "--done"):
            with self.subTest(flag_title=flag_title):
                self._run(
                    [str(SCRIPT), "--edit", "F1", "-t", flag_title, "-m", "--edit", "-b", "--check"],
                    cwd=str(proj),
                    check=True,
                )
                self.assertIn(f"### ⚪ [NEW] F1: {flag_title}\n\n> - **Note:** --edit", (proj / "TODO.md").read_text(encoding="utf-8"))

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
        self.assertIn("> - **Note:** --promote", (proj / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--status", "F1", "WIP", "-m", "--status"], cwd=str(proj), check=True)
        self.assertIn("> - **Note:** --status", (proj / "TODO.md").read_text(encoding="utf-8"))
        self._run([str(SCRIPT), "--done", "F1", "-m", "--done"], cwd=str(proj), check=True)
        self.assertIn("### 🔎 [REVIEW] F1: Flag tokens in body\n\n> - **Note:** --done", (proj / "TODO.md").read_text(encoding="utf-8"))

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
        self.assertIn("### 🔎 [REVIEW] F1: --add\n\n> - **Note:** --done", (proj / "TODO.md").read_text(encoding="utf-8"))

        # Positional <TITLE> in `--add` starting with '-' (e.g. `todo --add F "-B"`, `todo --add F "--full"`, `todo --add F "--check"`, `todo --add "-B"`)
        for idx_t, dash_title in enumerate(("-B", "--full", "--check", "-h", "-H"), start=2):
            with self.subTest(dash_title=dash_title):
                r_dt = self._run([str(SCRIPT), "--add", "F", dash_title], cwd=str(proj), check=True)
                self.assertIn(f"added F{idx_t}", r_dt.stdout)
                self.assertNotIn("Bundle-Protocol:", r_dt.stdout)
                self.assertIn(f"### ⚪ [NEW] F{idx_t}: {dash_title}", (proj / "TODO.md").read_text(encoding="utf-8"))
        r_single_dash = self._run([str(SCRIPT), "--add", "-B"], cwd=str(proj), check=True)
        self.assertIn("added F7", r_single_dash.stdout)
        self.assertIn("### ⚪ [NEW] F7: -B", (proj / "TODO.md").read_text(encoding="utf-8"))

    def test_retired_flag_aliases_rejected_and_canonical_long_flags_work(self):
        self._run([str(SCRIPT), "--init"], check=True)
        self._run(
            [str(SCRIPT), "--add", "F", "Canonical task", "--body", "- Initial line"],
            check=True,
        )
        self._run(
            [str(SCRIPT), "--edit", "F1", "--title", "Canonical title", "--body", "- Updated line"],
            check=True,
        )
        self._run(
            [str(SCRIPT), "--append", "F1", "--body", "- Appended line"],
            check=True,
        )
        todo_txt = (self.tmp / "TODO.md").read_text(encoding="utf-8")
        self.assertIn("### ⚪ [NEW] F1: Canonical title", todo_txt)
        self.assertIn("- Updated line\n\n- Appended line", todo_txt)

        # --reopen preserves documented -s / --status
        self._run([str(SCRIPT), "--add", "F", "Archive candidate"], check=True)
        self._run([str(SCRIPT), "--cancel", "F2", "-m", "temp"], check=True)
        self._run([str(SCRIPT), "--reopen", "F2", "-s", "NEXT"], check=True)
        self.assertIn("### 🎯 [NEXT] F2: Archive candidate", (self.tmp / "TODO.md").read_text(encoding="utf-8"))

        for bad_args, exp_err in (
            (["--canceled", "F1"], "unknown option"),
            (["--add", "F", "Bad note", "--note", "n"], "unknown option for --add: --note"),
            (["--add", "F", "Bad reason", "--reason", "n"], "unknown option for --add: --reason"),
            (["--add", "F", "Bad dep", "-d", "F1"], "unknown option for --add: -d"),
            (["--add", "F", "Bad status", "-s", "WIP"], "unknown option for --add: -s"),
            (["--add", "F", "-t", "Title flag"], "unknown option for --add: -t"),
            (["--add", "F", "--title", "Title flag"], "unknown option for --add: --title"),
            (["--add", "-t", "Title flag"], "unknown option for --add: -t"),
            (["--add", "--title", "Title flag"], "unknown option for --add: --title"),
            (["--edit", "F1", "--note", "n"], "unknown option for --edit: --note"),
            (["--edit", "F1", "--reason", "n"], "unknown option for --edit: --reason"),
            (["--edit", "F1", "-d", "F2"], "unknown option for --edit: -d"),
            (["--edit", "F1", "-s", "WIP"], "unknown option for --edit: -s"),
            (["--append", "F1", "-m", "body"], "unknown option for --append: -m"),
            (["--append", "F1", "--note", "body"], "unknown option for --append: --note"),
            (["--promote", "F1", "--note", "n"], "unknown option for --promote: --note"),
            (["--done", "F1", "--note", "n"], "unknown option for --done: --note"),
            (["--cancel", "F1", "--reason", "n"], "unknown option for --cancel: --reason"),
            (["--reopen", "F1", "--note", "n"], "unknown option for --reopen: --note"),
            (["--status", "F1", "WIP", "--note", "n"], ""),
        ):
            with self.subTest(bad_args=bad_args):
                proc = self._run([str(SCRIPT), *bad_args])
                self.assertNotEqual(proc.returncode, 0, msg=proc.stdout)
                if exp_err:
                    self.assertIn(exp_err, proc.stderr)

    def test_dead_symbols_removed_and_helper_signatures(self):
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

    def test_modular_layout_annotations_and_build_check(self):
        spec = importlib.util.spec_from_file_location("todo_build", ROOT / "build.py")
        self.assertIsNotNone(spec)
        build_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build_mod)

        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = build_mod.main(["--check"])
        self.assertEqual(rc, 0, msg=err_buf.getvalue())

        src_files = sorted(p.name for p in (ROOT / "src").glob("*.py"))
        self.assertEqual(src_files, sorted(build_mod.MODULE_ORDER))

        expected_tests = sorted(f"test_{m}" for m in build_mod.MODULE_ORDER if m != "header.py")
        actual_tests = sorted(p.name for p in (ROOT / "tests").glob("test_*.py"))
        self.assertEqual(actual_tests, expected_tests)

        def uses_postponed_syntax(tree):
            ann_nodes = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.returns is not None:
                        ann_nodes.append(node.returns)
                    for arg in (
                        node.args.posonlyargs
                        + node.args.args
                        + node.args.kwonlyargs
                        + ([node.args.vararg] if node.args.vararg else [])
                        + ([node.args.kwarg] if node.args.kwarg else [])
                    ):
                        if arg.annotation is not None:
                            ann_nodes.append(arg.annotation)
                elif isinstance(node, ast.AnnAssign) and node.annotation is not None:
                    ann_nodes.append(node.annotation)
            for ann in ann_nodes:
                for sub in ast.walk(ann):
                    if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                        return True
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        return True
            return False

        py_files = [
            ROOT / "build.py",
            *sorted((ROOT / "src").glob("*.py")),
            *sorted((ROOT / "tests").glob("*.py")),
        ]
        ticket_id_re = re.compile(r"(?:^|_)[bfdl]\d+(?:_|$)")
        for py_path in py_files:
            with self.subTest(path=py_path.relative_to(ROOT).as_posix()):
                src_txt = py_path.read_text(encoding="utf-8")
                lines = src_txt.splitlines()
                limit = 1000 if py_path.parent.name == "src" else 1100
                self.assertLessEqual(len(lines), limit)
                tree = ast.parse(src_txt, filename=str(py_path))
                has_future = any(
                    isinstance(n, ast.ImportFrom)
                    and n.module == "__future__"
                    and any(a.name == "annotations" for a in n.names)
                    for n in tree.body
                )
                self.assertEqual(has_future, uses_postponed_syntax(tree))
                if py_path.parent.name == "tests" and py_path.name.startswith("test_"):
                    for node in ast.walk(tree):
                        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                            self.assertIsNone(ticket_id_re.search(node.name), node.name)

        built_lines = SCRIPT.read_text(encoding="utf-8").splitlines()
        future_lines = [i for i, ln in enumerate(built_lines, 1) if ln.strip() == "from __future__ import annotations"]
        self.assertEqual(future_lines, [4])

    def test_gitattributes_marks_generated_executable_nodiff(self):
        gitattributes = ROOT / ".gitattributes"
        self.assertTrue(gitattributes.is_file())
        active_rules = [
            ln.strip()
            for ln in gitattributes.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        self.assertIn("todo -diff", active_rules)

        repo = self.tmp / "attr_repo"
        src_dir = repo / "src"
        src_dir.mkdir(parents=True)
        (repo / ".gitattributes").write_bytes(gitattributes.read_bytes())
        (repo / "todo").write_text("#!/usr/bin/env python3\nVALUE = 1\n", encoding="utf-8")
        (src_dir / "cli.py").write_text("VALUE = 1\n", encoding="utf-8")

        def run_git(*git_args):
            return self._run_subprocess(
                [
                    "git",
                    "-c",
                    "color.ui=false",
                    "-c",
                    "diff.noprefix=false",
                    "-c",
                    "diff.mnemonicprefix=false",
                    "-c",
                    "commit.gpgsign=false",
                    *git_args,
                ],
                cwd=str(repo),
                check=True,
            )

        run_git("init")
        run_git("config", "user.name", "Test User")
        run_git("config", "user.email", "test@example.com")
        run_git("add", ".gitattributes", "todo", "src/cli.py")
        run_git("commit", "-m", "Initial commit")

        attrs = run_git("check-attr", "diff", "--", "todo", "src/cli.py")
        self.assertIn("todo: diff: unset", attrs.stdout.splitlines())
        self.assertIn("src/cli.py: diff: unspecified", attrs.stdout.splitlines())

        (repo / "todo").write_text("#!/usr/bin/env python3\nVALUE = 2\n", encoding="utf-8")
        (src_dir / "cli.py").write_text("VALUE = 2\n", encoding="utf-8")

        diff_todo = run_git("diff", "--", "todo")
        self.assertIn("Binary files a/todo and b/todo differ", diff_todo.stdout)
        self.assertNotIn("+VALUE = 2", diff_todo.stdout)

        diff_stat = run_git("diff", "--stat", "--", "todo")
        self.assertIn("1 file changed", diff_stat.stdout)

        diff_todo_text = run_git("diff", "--text", "--", "todo")
        self.assertIn("+VALUE = 2", diff_todo_text.stdout)

        diff_src = run_git("diff", "--", "src/cli.py")
        self.assertIn("+VALUE = 2", diff_src.stdout)

        run_git("add", "todo", "src/cli.py")
        run_git("commit", "-m", "Update generated executable")

        log_patch = run_git("log", "-p", "-1", "--", "todo")
        self.assertIn("Binary files a/todo and b/todo differ", log_patch.stdout)
        self.assertNotIn("+VALUE = 2", log_patch.stdout)

        show_patch = run_git("show", "--", "todo")
        self.assertIn("Binary files a/todo and b/todo differ", show_patch.stdout)
        self.assertNotIn("+VALUE = 2", show_patch.stdout)

        log_stat = run_git("log", "--stat", "-1", "--", "todo")
        self.assertIn("1 file changed", log_stat.stdout)


if __name__ == "__main__":
    unittest.main()
