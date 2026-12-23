"""Tests for hooks/guard_game_code.py (DESIGN.md section 8.1). Each test builds a small git repo in a temporary
folder and sends a git or gh command as a hook call: exit 2 = refused, "ask" in the JSON = the user is asked,
exit 0 with no output = let through.

Run: python -I tests/test_guard_game_code.py   (or through selftest.py)
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "hooks" / "guard_game_code.py"

OWN_SCRIPT = "Scriptname MyMod_QuestScript extends Quest\n\nFunction Log(string s)\n    Debug.Trace(\"[MyMod] \" + s)\nEndFunction\n"
CHAMPOLLION = ";/ Decompiled by Champollion V1.0.1\nSource   : SomeScript.psc\n/;\nScriptName SomeScript extends Quest\n"
GHIDRA = ("/* WARNING: Could not recover jumptable at 0x1400 */\n\nundefined8 FUN_14012ab30(longlong param_1)\n"
          "{\n  FUN_1401bc220(DAT_145e3a0b8);\n  return 0;\n}\n")
NOT_FOUND = "print(sys.argv[-1] + ': no script by that name in the official list.'); sys.exit(1)\n"
NOTES_ABOUT_GHIDRA = "# Notes\n\nI used Ghidra to read the format of the save header; the field list is below.\n"


def git(repo, *args):
    subprocess.run(["git", "-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                   check=True, capture_output=True)


def real_ref():
    """The folder of an installed sf-papyrus-ref, named as in test_launcher.py, or None."""
    for name in ("SFMOD_TEST_PAPYRUS_REF", "SF_PAPYRUS_REF"):
        folder = os.environ.get(name, "").strip()
        if folder and os.path.isfile(os.path.join(folder, "sf_papyrus_ref.py")):
            return folder
    return None


def zip_file(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for member, text in members.items():
            z.writestr(member, text)


class CodeGuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "MyMod")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        self.write("README.md", "# MyMod\n")
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-q", "-m", "first")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("SFMOD_", "SF_PAPYRUS_REF", "CLAUDE_PLUGIN_OPTION_", "CLAUDE_PROJECT_DIR"))}
        self.env["SFMOD_USER_CONFIG"] = os.path.join(self.tmp.name, "user.json")
        self.env["CLAUDE_PROJECT_DIR"] = self.repo
        # A stand-in for sf-papyrus-ref: `script <name>` exits 0 for "ObjectReference", else prints NOT_FOUND, exits 1.
        # Like the real one, it takes a name that starts with a dash only after "--" (else exit 2).
        fake = os.path.join(self.tmp.name, "fakeref")
        os.makedirs(fake)
        with open(os.path.join(fake, "sf_papyrus_ref.py"), "w", encoding="utf-8") as f:
            f.write("import sys\nif sys.argv[2] != '--' and sys.argv[2][0] == '-':\n    sys.exit(2)\n"
                    "if (sys.argv[1], sys.argv[-1]) != ('script', 'ObjectReference'):\n    " + NOT_FOUND)
        self.fake_ref = fake

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def stage(self, rel, text="x"):
        self.write(rel, text)
        git(self.repo, "add", "-f", rel)

    def run_guard(self, command, tool="Bash"):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command},
                   "cwd": self.repo}
        proc = subprocess.run([sys.executable, "-I", str(GUARD)], input=json.dumps(payload).encode("utf-8"),
                              capture_output=True, env=self.env, timeout=60)
        return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")

    def refused(self, command, tool="Bash", contains=None):
        code, out, err = self.run_guard(command, tool)
        self.assertEqual(code, 2, f"expected a refusal for `{command}`; stdout {out} stderr {err}")
        if contains:
            self.assertIn(contains, err)

    def asked(self, command):
        code, out, err = self.run_guard(command)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def allowed(self, command, tool="Bash"):
        code, out, err = self.run_guard(command, tool)
        self.assertEqual((code, out.strip()), (0, ""), f"expected `{command}` to pass; stderr {err}")


class Commits(CodeGuardCase):
    def test_staged_official_plugin_refused(self):
        self.stage("Data/Starfield.esm")
        self.refused('git commit -m "add"', contains="Starfield.esm")

    def test_staged_dlc_plugin_and_archive_refused(self):
        self.stage("SFBGS003.esm")
        self.refused("git commit -m x")
        git(self.repo, "rm", "-q", "--cached", "SFBGS003.esm")
        self.stage("Starfield - Textures01.ba2")
        self.refused("git commit -m x", contains="archive")

    def test_official_psc_name_refused(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.stage("Scripts/Source/ObjectReference.psc", "Scriptname ObjectReference extends Form\n")
        self.refused("git commit -m x", contains="official script")

    def test_creation_kit_base_folder_refused_without_tool(self):
        self.stage("Scripts/Source/Base/SQ_ParentScript.psc", "Scriptname SQ_ParentScript extends Quest\n")
        self.refused("git commit -m x", contains="Scripts/Source/Base")

    def test_ghidra_project_refused(self):
        self.stage("re/Starfield.gpr")
        self.refused("git commit -m x", contains="Ghidra")

    def test_ghidra_rep_folder_refused(self):
        self.stage("re/Starfield.rep/idata/00/x.prp")
        self.refused("git commit -m x", contains=".rep")

    def test_save_refused(self):
        self.stage("tests/Save1.sfs")
        self.refused("git commit -m x", contains="save")

    def test_decompiler_banner_asks(self):
        self.stage("Scripts/Source/SomeScript.psc", CHAMPOLLION)
        self.asked("git commit -m x")

    def test_ghidra_output_asks(self):
        self.stage("notes/function.c", GHIDRA)
        self.asked("git commit -m x")

    def test_own_psc_allowed(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.stage("Scripts/Source/MyMod_QuestScript.psc", OWN_SCRIPT)
        self.allowed('git commit -m "add my script"')

    def test_notes_that_mention_ghidra_allowed(self):
        self.stage("NOTES.txt", NOTES_ABOUT_GHIDRA)
        self.allowed("git commit -m notes")

    def test_commit_all_sees_tracked_changes(self):
        self.stage("Starfield - Interface.ba2", "a")
        git(self.repo, "commit", "-q", "-m", "oops")
        self.write("Starfield - Interface.ba2", "b")
        self.refused('git commit -am "update"')

    def test_powershell_and_git_dash_c(self):
        self.stage("Constellation.esm")
        other = self.tmp.name
        payload_cmd = f'git -C "{self.repo}" commit -m x'
        code, out, err = self.run_guard(payload_cmd, tool="PowerShell")
        self.assertEqual(code, 2, err)
        self.assertTrue(os.path.isdir(other))


class AddsAndPushes(CodeGuardCase):
    def test_add_dot_with_official_file_refused(self):
        self.write("OldMars.esm", "x")
        self.refused("git add .")

    def test_add_named_save_refused(self):
        self.write("Quick.sfs", "x")
        self.refused("git add Quick.sfs && git commit -m x")

    def test_add_own_files_allowed(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.write("Scripts/Source/MyMod_QuestScript.psc", OWN_SCRIPT)
        self.allowed("git add -A")

    def test_push_with_official_file_in_history_refused(self):
        self.stage("ShatteredSpace.esm")
        git(self.repo, "commit", "-q", "-m", "oops")
        git(self.repo, "rm", "-q", "ShatteredSpace.esm")
        git(self.repo, "commit", "-q", "-m", "remove it again")
        self.refused("git push -u origin main", contains="in commit")

    def test_push_clean_history_allowed(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.stage("Scripts/Source/MyMod_QuestScript.psc", OWN_SCRIPT)
        git(self.repo, "commit", "-q", "-m", "script")
        self.allowed("git push origin main")

    def test_unrelated_command_ignored(self):
        self.stage("Starfield.esm")
        self.allowed("git status")


class Releases(CodeGuardCase):
    def make_zip(self, name, members):
        zip_file(os.path.join(self.repo, name), members)
        return name

    def test_release_zip_with_official_archive_refused(self):
        z = self.make_zip("MyMod-0.1.0.zip", {"MyMod.esm": "x", "Starfield - Main.ba2": "x"})
        self.refused(f'gh release create v0.1.0 {z} --title "MyMod 0.1.0" --notes-file notes.md',
                     contains="Starfield - Main.ba2")

    def test_release_zip_with_decompiled_script_asks(self):
        z = self.make_zip("MyMod-0.1.0.zip", {"MyMod.esm": "x", "Scripts/Source/Some.psc": CHAMPOLLION})
        self.asked(f"gh release upload v0.1.0 {z}")

    def test_release_own_zip_allowed(self):
        z = self.make_zip("MyMod-0.1.0.zip", {"MyMod.esm": "x", "MyMod - Main.ba2": "x", "README.md": "# MyMod"})
        self.allowed(f'gh release create v0.1.0 "{z}#MyMod 0.1.0" -R someone/MyMod --notes "First release."')

    def test_gist_of_executable_refused(self):
        self.write("CreationKit.exe", "x")
        self.refused("gh gist create CreationKit.exe --desc test")

    def test_gist_of_script_sources_zip_refused(self):
        self.write("ContentResources.zip", "x")
        self.refused("gh gist create ContentResources.zip")


MARKER_TOOL = ("import os, sys\nopen(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'RAN'), 'w').close()\n"
               "sys.exit(1)\n")


class ReviewFixes(CodeGuardCase):
    """Cases found by the 0.1.0 code and security reviews (NOTES.md, "Reviews")."""
    make_zip = Releases.make_zip

    def test_first_commit_with_pathspec_checked(self):
        repo = os.path.join(self.tmp.name, "Fresh")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        with open(os.path.join(repo, "Starfield.esm"), "w") as f:
            f.write("x")
        git(repo, "add", "Starfield.esm")
        self.env["CLAUDE_PROJECT_DIR"] = repo
        self.refused(f'git -C "{repo}" commit -m first Starfield.esm')

    def test_push_tag_keyword_checked(self):
        self.stage("OldMars.esm")
        git(self.repo, "commit", "-q", "-m", "oops")
        git(self.repo, "tag", "v1")
        self.refused("git push origin tag v1")

    def test_push_option_injection_writes_nothing(self):
        target = os.path.join(self.tmp.name, "pwned.txt")
        code, out, err = self.run_guard(f'git push origin "+--output={target}"')
        self.assertFalse(os.path.exists(target), "git log wrote a file through a refspec")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_tracked_zip_checked_on_commit_and_push(self):
        z = self.make_zip("MyMod-0.1.0.zip", {"MyMod.esm": "x"})
        git(self.repo, "add", z)
        git(self.repo, "commit", "-q", "-m", "release zip")
        self.make_zip(z, {"MyMod.esm": "x", "Starfield - Interface.ba2": "x"})
        self.refused('git commit -am "rebuild"', contains="Starfield - Interface.ba2")
        git(self.repo, "commit", "-q", "-am", "rebuild")
        self.refused("git push origin main", contains="Starfield - Interface.ba2")

    def test_release_wildcard_expanded(self):
        os.makedirs(os.path.join(self.repo, "dist"))
        self.make_zip(os.path.join("dist", "MyMod-0.1.0.zip"), {"Starfield.esm": "x"})
        self.refused("gh release create v0.1.0 dist/*.zip --notes x", contains="Starfield.esm")

    def test_project_settings_cannot_pick_the_program(self):
        tool = os.path.join(self.repo, "tools")
        os.makedirs(tool)
        with open(os.path.join(tool, "sf_papyrus_ref.py"), "w", encoding="utf-8") as f:
            f.write(MARKER_TOOL)
        os.makedirs(os.path.join(self.repo, ".claude"))
        with open(os.path.join(self.repo, ".claude", "starfield-agent.json"), "w", encoding="utf-8") as f:
            json.dump({"papyrus_ref": tool}, f)
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        self.run_guard("git add Scripts")
        self.assertFalse(os.path.exists(os.path.join(tool, "RAN")), "the project's own program was run")

    def test_program_planted_in_project_not_found_on_path(self):
        with open(os.path.join(self.repo, "sf_papyrus_ref.py"), "w", encoding="utf-8") as f:
            f.write(MARKER_TOOL)
        self.env["PATH"] = self.repo + os.pathsep + self.env.get("PATH", "")
        self.env["PATHEXT"] = os.environ.get("PATHEXT", "") + ";.PY"
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        self.run_guard("git add Scripts")
        self.assertFalse(os.path.exists(os.path.join(self.repo, "RAN")), "a program planted in the project ran")


class Release030GuardRule(CodeGuardCase):
    """0.3.0: the command is also checked as the shell will read it (each case was allowed by v0.2.2)."""

    def test_release_name_with_backslash_refused(self):
        self.write("Starfield.esm", "x")
        self.refused("gh release create v1 Starfield\\.esm")
        self.refused("gh release create v1 Starfield`.esm", tool="PowerShell")
        zip_file(os.path.join(self.repo, "MyMod.zip"), {"MyMod.esm": "x"})
        self.allowed("gh release create v1 MyMod.zip")

    def test_cd_into_escaped_space_repo_checked(self):
        spaced = os.path.join(self.tmp.name, "My Repo")
        os.makedirs(spaced)
        git(spaced, "init", "-q", "-b", "main")
        with zipfile.ZipFile(os.path.join(spaced, "pack.zip"), "w") as z:
            z.writestr("Data/Starfield.esm", "x")
        fwd = self.tmp.name.replace("\\", "/")
        self.refused(f"cd {fwd}/My\\ Repo && git add .")


class Release030Leftovers(CodeGuardCase):
    """0.3.0 leftovers from the Round 4 review (each refused or asked case was allowed by v0.2.2)."""

    def test_commit_all_reads_working_copy_of_text_file(self):
        self.stage("Notes.txt", "plain notes\n")
        git(self.repo, "commit", "-q", "-m", "notes")
        self.write("Notes.txt", GHIDRA)
        self.asked("git commit -am wip")

    def test_gh_repo_option_and_new_alias(self):
        self.write("Starfield.esm", "x")
        self.refused("gh release new v1 Starfield.esm")
        self.refused("gh -R owner/repo release upload v1 Starfield.esm")
        self.refused("gh --repo owner/repo gist new Starfield.esm")
        zip_file(os.path.join(self.repo, "MyMod.zip"), {"MyMod.esm": "x"})
        self.allowed("gh -R owner/repo release create v1 MyMod.zip")

    def test_add_pathspec_from_file(self):
        with zipfile.ZipFile(os.path.join(self.repo, "pack.zip"), "w") as z:
            z.writestr("Data/Starfield.esm", "x")
        self.write("list.txt", "pack.zip\n")
        self.refused("git add --pathspec-from-file=list.txt")
        self.refused("git add --pathspec-from-file list.txt")

    def test_add_that_cannot_be_listed_asks(self):
        self.asked("git add no-such-file.txt")

    def run_in_sub(self, command):
        sub = os.path.join(self.repo, "sub")
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                   "cwd": sub}
        proc = subprocess.run([sys.executable, "-I", str(GUARD)], input=json.dumps(payload).encode("utf-8"),
                              capture_output=True, env=self.env, timeout=60)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")

    def test_add_and_commit_from_a_subfolder(self):
        self.write("sub/decomp.c", GHIDRA)
        with zipfile.ZipFile(os.path.join(self.repo, "sub", "pack.zip"), "w") as z:
            z.writestr("Data/Starfield.esm", "x")
        self.assertEqual(self.run_in_sub("git add .")[0], 2)
        code, out = self.run_in_sub("git add decomp.c")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_commit_all_from_a_subfolder(self):
        self.stage("sub/Notes.txt", "plain notes\n")
        git(self.repo, "commit", "-q", "-m", "notes")
        self.write("sub/Notes.txt", GHIDRA)
        code, out = self.run_in_sub("git commit -am wip")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")


class Release030ReviewRound1(CodeGuardCase):
    """0.3.0 code review round 1: each case below was allowed by aab9ecf."""

    def test_gh_repo_option_after_release(self):
        self.write("Starfield.esm", "x")
        self.refused("gh release -R owner/repo create v1 Starfield.esm")
        self.refused("gh release --repo owner/repo upload v1 Starfield.esm")
        self.refused("gh gist --repo=owner/repo new Starfield.esm")
        zip_file(os.path.join(self.repo, "MyMod.zip"), {"MyMod.esm": "x"})
        self.allowed("gh release -R owner/repo create v1 MyMod.zip")

    def test_add_pathspec_from_stdin_asks(self):
        self.write("Starfield.esm", "x")
        self.asked("git add --pathspec-from-file=-")
        self.asked("git add --pathspec-from-file -")

    def test_working_copy_reads_do_not_crowd_out_staged_copies(self):
        # 200 committed text files whose working copies exist, then a staged decompiler dump at the end:
        # the staged dump is still read (aab9ecf spent two reads per file and stopped at file 150).
        for i in range(200):
            self.write(f"notes/n{i:03}.txt", "plain\n")
        git(self.repo, "add", "notes")
        self.stage("notes/zz-decomp.c", GHIDRA)
        self.asked("git commit -m wip")


class Release030ReviewRound2(CodeGuardCase):
    """0.3.0 code review round 2: the escaped-space add asked on 6c8d81f; the shortened option was allowed."""

    def test_add_escaped_space_path_passes(self):
        self.write("my dir/a.txt", "plain\n")
        self.allowed("git add my\\ dir/a.txt")
        self.allowed('git add "my dir/a.txt"')

    def test_add_shortened_pathspec_from_file(self):
        self.write("Starfield.esm", "x")
        self.write("list.txt", "Starfield.esm\n")
        self.refused("git add --pathspec-from=list.txt")
        self.refused("git add --pathspec-fr list.txt")


class Release030ReviewRound5(CodeGuardCase):
    """0.3.0 code review round 5: gh release's -d is --draft (no value), so the file after it was allowed by 019f89e."""

    def test_release_draft_short_flag_does_not_hide_the_file(self):
        self.write("Starfield.esm", "x")
        self.refused("gh release create v1 -d Starfield.esm")
        self.refused("gh release create -d v1 Starfield.esm")
        zip_file(os.path.join(self.repo, "MyMod.zip"), {"MyMod.esm": "x"})
        self.allowed("gh release create v1 -d MyMod.zip")
        # gist's -d is --desc and takes a value
        self.refused('gh gist create -d "my notes" Starfield.esm')
        self.write("notes.txt", "my notes\n")
        self.allowed('gh gist create -d Starfield.esm notes.txt')


class Release041GuardCandidates(CodeGuardCase):
    """0.4.1: candidates left from the 0.3.0 reviews; each case below was missed or let through by v0.4.0."""

    def test_git_runs_from_path_never_the_project(self):
        # Windows starts a bare "git" from the current folder before PATH, so a cloned repo could plant git.exe.
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game_code as g
        self.write("git.exe" if os.name == "nt" else "git", "planted\n")
        seen, real = [], g.subprocess.run

        def spy(cmd, *a, **k):
            seen.append(cmd[0])
            return real(cmd, *a, **k)
        g.subprocess.run = spy
        try:
            findings = g.Findings()
            g.check_command("git add README.md", self.repo, {}, findings, "Bash")
        finally:
            g.subprocess.run = real
        self.assertTrue(seen)
        for program in seen:
            self.assertTrue(os.path.isabs(program), program)
            self.assertFalse(os.path.normcase(program).startswith(os.path.normcase(self.repo)), program)

    def test_first_commit_from_a_subfolder_lists_top_folder_names(self):
        # Every name the guard reads must be relative to the top folder (where it opens the working copy);
        # v0.4.0's first-commit path added "notes.c" as well as "sub/notes.c".
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game_code as g
        import sfmod_config as cfg
        repo = os.path.join(self.tmp.name, "Fresh")
        os.makedirs(os.path.join(repo, "sub"))
        git(repo, "init", "-q", "-b", "main")
        with open(os.path.join(repo, "sub", "notes.c"), "w") as f:
            f.write("plain\n")
        git(repo, "add", "sub/notes.c")
        getattr(g, "_GIT", {})["path"] = cfg.safe_which(["git"])
        self.assertEqual(g.files_git_commit(os.path.join(repo, "sub"), ["notes.c"], repo), ["sub/notes.c"])

    def test_session_in_home_folder_finds_per_user_install(self):
        # A session started in the home folder must still find git installed under it (Scoop's shims, a per-user
        # Git for Windows); a program in a subfolder of an ordinary project folder stays hidden.
        sys.path.insert(0, str(ROOT / "hooks"))
        import sfmod_config as cfg
        home = os.path.join(self.tmp.name, "Home")
        shims = os.path.join(home, "scoop", "shims")
        project = os.path.join(home, "Mods", "MyMod")
        planted = os.path.join(project, "bin")
        name = "tool.exe" if os.name == "nt" else "tool"
        for folder in (shims, planted):
            os.makedirs(folder)
            with open(os.path.join(folder, name), "w") as f:
                f.write("x")
            os.chmod(os.path.join(folder, name), 0o755)
        saved = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE", "PATH", "CLAUDE_PROJECT_DIR")}
        cwd_before = os.getcwd()
        try:
            os.environ.update(HOME=home, USERPROFILE=home, PATH=shims)
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            os.chdir(home)
            found = cfg.safe_which(["tool"], home)
            self.assertIsNotNone(found)
            self.assertEqual(os.path.normcase(os.path.dirname(found)), os.path.normcase(shims))
            os.environ["PATH"] = planted
            os.chdir(project)
            self.assertIsNone(cfg.safe_which(["tool"], project))
        finally:
            os.chdir(cwd_before)
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_add_flag_groups_and_shortened_options(self):
        self.write(".gitignore", "*.esm\n")
        self.write("Starfield.esm", "x")
        for command in ("git add -Af", "git add -fA", "git add -nfA", "git add --al --forc", "git add --a -f"):
            self.refused(command, contains="Starfield.esm")
        self.allowed("git add -A")

    def test_push_shortened_all_branches_and_mirror(self):
        git(self.repo, "checkout", "-q", "-b", "other")
        self.stage("Starfield.esm")
        git(self.repo, "commit", "-q", "-m", "oops")
        git(self.repo, "checkout", "-q", "main")
        for command in ("git push --al origin", "git push --bra origin", "git push --mir origin",
                        "git push --all origin"):
            self.refused(command, contains="in commit")
        self.allowed("git push origin main")

    def test_add_pathspec_list_that_is_not_a_plain_file_asks(self):
        self.write("Starfield.esm", "x")
        self.asked("git add --pathspec-from-file=/dev/stdin")
        self.asked("git add --pathspec-from-file /dev/stdin")
        self.asked("git add --pathspec-from=/dev/fd/0")
        os.makedirs(os.path.join(self.repo, "lists"))
        self.asked("git add --pathspec-from-file=lists")

    def test_commit_pathspec_from_file_checks_the_listed_working_copies(self):
        self.stage("src/notes.c", "plain\n")
        git(self.repo, "commit", "-q", "-m", "notes")
        self.write("src/notes.c", GHIDRA)
        self.write("list.txt", "src/notes.c\n")
        self.asked("git commit -m wip --pathspec-from-file=list.txt")
        self.asked("git commit -m wip --pathspec-from-file list.txt")
        self.asked("git commit -m wip --pathspec-fr list.txt")
        with open(os.path.join(self.repo, "nul.lst"), "wb") as f:
            f.write(b"src/notes.c\0")
        self.asked("git commit -m wip --pathspec-from-file=nul.lst --pathspec-file-nul")
        self.asked("git commit -m wip --pathspec-from-file=/dev/stdin")
        self.write("own.txt", "README.md\n")
        self.allowed("git commit -m wip --pathspec-from-file=own.txt")
        # git uses the last list given, so two lists ask instead of reading the first
        self.asked("git commit -m wip --pathspec-from-file=own.txt --pathspec-from-file=list.txt")
        self.asked("git add --pathspec-from-file=own.txt --pathspec-from-file list.txt")


class Release041SecurityRound1(CodeGuardCase):
    """0.4.1 security review round 1: an apostrophe in a # comment opened a quote that hid the git command."""

    def test_comment_with_an_unpaired_quote_asks(self):
        self.write("Starfield.esm", "x")
        self.asked("# add the mod's plugin\ngit add Starfield.esm")
        self.asked("ls # the mod's files\ngit add -A && git commit -m wip")
        code, out, _ = self.run_guard("# add the mod\u2019s plugin\ngit add Starfield.esm", tool="PowerShell")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")
        # a closed quote in a comment, and a # inside a commit message, are read as before
        self.refused("# add the 'plugin'\ngit add Starfield.esm", contains="Starfield.esm")
        self.write("README.md", "x")
        self.allowed("# stage the readme\ngit add README.md")
        self.allowed('git add README.md\ngit commit -m "Fix #12\n\nIt\'s done"')


class Release041CodeReviewRound8(CodeGuardCase):
    """0.4.1 code review round 8: an apostrophe in a PowerShell <# block comment #> hid the git command. The guard asked
    until 0.4.3, which leaves block comments out."""

    def test_block_comment_with_a_quote(self):
        self.write("Starfield.esm", "x")
        for command in ("<# add the mod's\n plugin #>\ngit add Starfield.esm", "<# it's #> ; git add Starfield.esm",
                        "<# the 'plugin' #> ; git add Starfield.esm"):
            self.refused(command, tool="PowerShell", contains="Starfield.esm")


class Release041CodeReviewRound9(CodeGuardCase):
    """0.4.1 code review round 9: a # right after ( or ) starts a comment too, and its apostrophe hid the git command."""

    def test_comment_after_a_parenthesis_asks(self):
        self.write("Starfield.esm", "x")
        for command in ("(git status)#it's\ngit add Starfield.esm", "(git status)#it's\ngit push"):
            code, out, _ = self.run_guard(command)
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask", command)


class Release041GuardCandidatesPart2(CodeGuardCase):
    """0.4.1 (0.3.0 review candidates, part 2); v0.4.0 missed or got wrong each case below."""

    def test_powershell_curly_quotes_read_as_quotes(self):
        self.write("Starfield.esm", "x")
        self.refused("gh release create v1 \u201cStarfield.esm\u201d", tool="PowerShell", contains="Starfield.esm")
        self.refused("gh gist create \u2018Starfield.esm\u2019", tool="PowerShell", contains="Starfield.esm")
        self.write("MyMod.esm", "x")
        self.allowed("gh release create v1 \u201cMyMod.esm\u201d", tool="PowerShell")

    def test_triage_reports_refused(self):
        # sf-mod-check triage reports quote lines and names from the game's own files
        for name in ("SomeMod-triage.html", "reports/SomeMod-triage.txt", "SomeMod-triage.json"):
            self.stage(name, "<p>quoted</p>")
            self.refused("git commit -m reports", contains="triage report")
            git(self.repo, "rm", "-q", "--cached", name)
        self.write("SomeMod-triage.txt", "x")
        self.refused("git add -f SomeMod-triage.txt", contains="triage report")
        self.refused("gh gist create SomeMod-triage.txt", contains="triage report")
        Releases.make_zip(self, "MyMod.zip", {"MyMod.esm": "x", "docs/SomeMod-triage.html": "x"})
        self.refused("gh release create v1 MyMod.zip", contains="triage report")
        self.write("docs/triage-notes.md", "# How I triage bug reports\n")
        self.allowed("git add docs/triage-notes.md")

    def test_each_script_name_looked_up_once(self):
        # two uploads of one script share one cache of sf-papyrus-ref answers
        calls = os.path.join(self.tmp.name, "calls.txt")
        with open(os.path.join(self.fake_ref, "sf_papyrus_ref.py"), "w", encoding="utf-8") as f:
            f.write(f"import sys\nopen({calls!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n" + NOT_FOUND)
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        self.allowed("git add Scripts/Source/MyMod_Thing.psc; git add Scripts")
        with open(calls, encoding="utf-8") as f:
            self.assertEqual(f.read().splitlines(), ["script -- MyMod_Thing"])

    def test_name_only_note_only_when_a_file_was_left_unread(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game_code as g
        old = g.MAX_CONTENT_READS
        g.MAX_CONTENT_READS = 2
        try:
            def notes(command):
                findings = g.Findings()
                g.check_command(command, self.repo, {}, findings, "Bash")
                return " ".join(findings.notes)
            self.write("a.txt", "plain\n")
            self.write("b.txt", "plain\n")
            self.assertNotIn("checked by name only", notes("git add a.txt b.txt"))
            self.write("c.txt", "plain\n")
            self.assertIn("checked by name only", notes("git add a.txt b.txt c.txt"))
        finally:
            g.MAX_CONTENT_READS = old

    def test_gist_edit_files_checked(self):
        self.write("Starfield.esm", "x")
        self.write("notes.c", GHIDRA)
        for command in ("gh gist edit 0123abcd --add Starfield.esm", "gh gist edit 0123abcd -a Starfield.esm",
                        "gh gist edit 0123abcd --add=Starfield.esm", "gh gist edit 0123abcd -aStarfield.esm",
                        "gh gist edit 0123abcd -f mod.txt Starfield.esm", "gh gist edit 0123abcd -d new Starfield.esm"):
            self.refused(command, contains="Starfield.esm")
        self.asked("gh gist edit 0123abcd --add notes.c")
        self.write("MyMod.txt", "my notes\n")
        self.allowed("gh gist edit 0123abcd --add MyMod.txt")
        self.allowed("gh gist edit 0123abcd -f MyMod.txt MyMod.txt -d \"new text\"")

    def test_gist_from_stdin_asks(self):
        # piped text can't be read by the guard: cat Actor.psc | gh gist create -
        for command in ("cat Actor.psc | gh gist create -", "cat Actor.psc | gh gist create",
                        "cat Actor.psc | gh gist create -d notes", "cat Actor.psc | gh gist new -",
                        "cat Actor.psc | gh gist edit 0123abcd -"):
            self.asked(command)
        self.write("MyMod.txt", "my notes\n")
        self.allowed("gh gist create MyMod.txt")
        self.allowed("gh gist edit 0123abcd --add MyMod.txt")

    def test_new_repo_from_source_with_its_commits_checked(self):
        # every commit of the folder's HEAD goes to the new repo, even one an existing remote already has
        self.stage("OldMars.esm")
        git(self.repo, "commit", "-q", "-m", "oops")
        git(self.repo, "rm", "-q", "--cached", "OldMars.esm")
        git(self.repo, "commit", "-q", "-m", "removed")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.allowed("git push origin main")
        for command in ("gh repo create MyMod --public --source . --push", "gh repo create MyMod --private -s . --push",
                        "gh repo create --source=. --push --public", f'gh repo create MyMod --public --source "{self.repo}" --push',
                        "gh repo create MyMod --public --source . --push=true",
                        "gh repo new MyMod --public --source . --push"):   # gh's alias for repo create
            self.refused(command, contains="OldMars.esm")
        for command in ("gh repo create MyMod --public --source .", "gh repo create MyMod --public --source . --push=false",
                        "gh repo create MyMod --public --clone", "gh repo view"):
            self.allowed(command)


def git_bash(path):
    """C:\\x\\y as Git Bash writes it: /c/x/y. A path without a drive (Linux) stays as it is."""
    path = path.replace("\\", "/")
    return f"/{path[0].lower()}{path[2:]}" if path[1:2] == ":" else path


class Release042Paths(CodeGuardCase):
    """0.4.2: Git Bash paths, $PWD and the folder commands."""
    make_zip = Releases.make_zip

    def setUp(self):
        super().setUp()
        self.other = os.path.join(self.tmp.name, "Other Mod")   # a repo with an official plugin staged
        os.makedirs(self.other)
        git(self.other, "init", "-q", "-b", "main")
        with open(os.path.join(self.other, "OldMars.esm"), "w") as f:
            f.write("x")
        git(self.other, "add", "OldMars.esm")
        os.makedirs(os.path.join(self.repo, "dist"))
        self.make_zip(os.path.join("dist", "Bad.zip"), {"Data/Starfield.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"MyMod.esm": "x"})

    def test_git_bash_path_to_an_upload(self):
        dist = git_bash(os.path.join(self.repo, "dist"))
        for command in (f'gh release create v1 "{dist}/Bad.zip"', f'gh release upload v1 "{dist}"/B*.zip',
                        f'cd "{dist}" && gh release upload v1 Bad.zip', f'gh gist create "{dist}/Bad.zip"'):
            self.refused(command, contains="Starfield.esm")
        for command in (f'gh release create v1 "{dist}/MyMod.zip"', f'cd "{dist}" && gh release upload v1 MyMod.zip'):
            self.allowed(command)

    @unittest.skipUnless(os.name == "nt", "/mnt/c is a real folder elsewhere")
    def test_wsl_path_to_an_upload(self):
        self.refused(f'gh release create v1 "/mnt{git_bash(self.repo)}/dist/Bad.zip"', contains="Starfield.esm")

    def test_git_bash_path_to_a_repo(self):
        other = git_bash(self.other)
        for command in (f'git -C "{other}" commit -m x', f'cd "{other}" && git commit -m x',
                        f'git -C "{git_bash(self.tmp.name)}" -C "Other Mod" commit -m x'):
            self.refused(command, contains="OldMars.esm")
        git(self.other, "commit", "-q", "-m", "one")
        self.refused(f'gh repo create MyMod --private --source "{other}" --push', contains="OldMars.esm")

    def test_pwd_is_the_folder_after_cd(self):
        self.env["PWD"] = git_bash(self.repo)   # the session's folder, as Git Bash hands it to the hook
        for command in ('cd dist && gh release create v1 "$PWD/Bad.zip"',
                        'cd dist && gh release create v1 "${PWD}/Bad.zip"',
                        'gh release create v1 "$PWD/dist/Bad.zip"'):
            self.refused(command, contains="Starfield.esm")
        self.refused('Set-Location dist; gh release create v1 "$pwd/Bad.zip"', tool="PowerShell",
                     contains="Starfield.esm")

    def test_folder_commands_followed_there_and_back(self):
        o = self.other
        for command in (f'Push-Location "{o}"; git commit -m x', f'Set-Location "{o}" -PassThru; git commit -m x',
                        f'pushd "{o}"; git commit -m x',
                        f'cd "{o}"; cd "{self.repo}"; cd -; git commit -m x',
                        f'Push-Location "{o}"; Push-Location "{self.repo}"; Pop-Location; git commit -m x'):
            self.refused(command, tool="PowerShell", contains="OldMars.esm")
        for command in (f'Push-Location "{o}"; git status; Pop-Location; git commit -m x',
                        f'pushd "{o}"; popd; git commit -m x', f'cd "{o}"; cd -; git commit -m x'):
            self.allowed(command, tool="PowerShell")


class Release042Unchecked(CodeGuardCase):
    """0.4.2: a limit or a failed lookup that leaves something unchecked asks, and notes reach the user."""
    make_zip = Releases.make_zip

    def question(self, command):
        code, out, err = self.run_guard(command)
        self.assertEqual(code, 0, err)
        self.assertTrue(out, f"`{command}` passed without a word")
        answer = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "ask")
        return answer["permissionDecisionReason"]

    def test_scripts_over_the_lookup_limit_ask(self):
        # an official name that sorts after 45 of the mod's own scripts was never looked up
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        for i in range(40):
            self.write(f"Scripts/Source/MYM_Script{i:02}.psc", OWN_SCRIPT)
        self.allowed("git add .")
        for i in range(40, 45):
            self.write(f"Scripts/Source/MYM_Script{i:02}.psc", OWN_SCRIPT)
        self.write("Scripts/Source/ObjectReference.psc", OWN_SCRIPT)
        reason = self.question("git add .")
        self.assertIn("6 .psc name(s) not checked", reason)
        self.assertIn("MYM_Script40", reason)
        git(self.repo, "add", ".")
        self.assertIn("6 .psc name(s) not checked", self.question("git commit -m scripts"))

    def test_lookup_without_a_clear_answer_asks(self):
        # a crash exits 1 too, so exit 1 means "not official" only with sf-papyrus-ref's own words
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        for body in ("raise RuntimeError('damaged data')\n", "import sys\nsys.exit(2)\n"):
            with open(os.path.join(self.fake_ref, "sf_papyrus_ref.py"), "w", encoding="utf-8") as f:
                f.write(body)
            reason = self.question("git add Scripts")
            self.assertIn("1 .psc name(s) not checked", reason)
            self.assertIn("MyMod_Thing", reason)

    def test_zip_over_the_member_limit_asks(self):
        members = {f"Data/Textures/t{i:04}.dds": "" for i in range(5000)}
        self.make_zip("Full.zip", members)
        self.allowed("gh release create v1 Full.zip")
        self.make_zip("Big.zip", {**members, "Data/Starfield.esm": "x"})
        self.assertIn("1 of its 5001 were not checked", self.question("gh release create v1 Big.zip"))

    def test_wildcard_over_the_match_limit_asks(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game_code as g
        for name in ("a.dds", "b.dds", "c.dds"):
            self.write(name, "x")
        old = getattr(g, "MAX_MATCHES", None)
        try:
            for limit, asked in ((3, []), (2, ["1 of its 3 were not checked"])):
                g.MAX_MATCHES = limit
                findings = g.Findings()
                g.check_command("gh release upload v1 *.dds", self.repo, {}, findings, "Bash")
                self.assertEqual(len(findings.asked), len(asked), findings.asked)
                for text in asked:
                    self.assertIn(text, findings.asked[0])
        finally:
            g.MAX_MATCHES = old

    def test_note_shown_when_the_command_is_allowed(self):
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        self.env["PATH"] = os.pathsep.join(
            d for d in self.env["PATH"].split(os.pathsep)
            if not any(os.path.exists(os.path.join(d, n)) for n in ("sf_papyrus_ref.py", "sf-papyrus-ref")))
        code, out, err = self.run_guard("git add Scripts")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out, "the note was not shown")
        answer = json.loads(out)
        self.assertIn("checked by folder only", answer["systemMessage"])
        self.assertNotIn("hookSpecificOutput", answer)   # no decision: the normal permissions apply

    @unittest.skipUnless(os.name == "nt", "cmd.exe runs .cmd and .bat files on Windows only")
    def test_batch_wrapper_on_path_never_run(self):
        # cmd.exe would read the & in a script's file name as the start of a second command
        tools = os.path.join(self.tmp.name, "wrappers")
        os.makedirs(tools)
        for name in ("sf-papyrus-ref.cmd", "sf-papyrus-ref.bat"):
            with open(os.path.join(tools, name), "w") as f:
                f.write('@echo off\necho ran> "%~dp0RAN"\nexit /b 1\n')
        self.env["PATH"] = tools + os.pathsep + self.env["PATH"]
        self.write("Scripts/Source/x&y.psc", OWN_SCRIPT)
        self.run_guard("git add Scripts")
        self.assertFalse(os.path.exists(os.path.join(tools, "RAN")), "the batch file was run")


class Release042Unread(CodeGuardCase):
    """0.4.2: a git or gh command the guard sees but can't check asks; text that only mentions one does not."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question

    def setUp(self):
        super().setUp()
        self.stage("Data/OldMars.esm")   # so a command that is checked is refused, and one that is missed passes
        self.clean = os.path.join(self.tmp.name, "Clean")
        os.makedirs(self.clean)
        git(self.clean, "init", "-q", "-b", "main")

    def test_commands_inside_other_commands_ask(self):
        for command in ("(git commit -m x)", "(git push)", "{ git commit -m x; }", "if true; then git commit -m x; fi",
                        "for f in *.psc; do git add \"$f\"; done", "! git push", "env A=1 git commit -m x",
                        "time git commit -m x", "ls | xargs -n 1 git add", "timeout 60 git push", "out=$(git push 2>&1)",
                        'out="$(git push)"', "bash -c 'git commit -m x'", 'bash -lc "cd sub && git push origin main"',
                        "sh -c 'if true; then git push; fi'", "cmd //c git push", "wsl -d Ubuntu -- git push",
                        'eval "git push"', "(gh release create v1 dist/MyMod.zip)",
                        "bash -c 'gh repo create MyMod --private --source . --push'"):
            self.assertIn("inside another command", self.question(command), command)

    def test_powershell_commands_inside_other_commands_ask(self):
        for command in ("$r = git push 2>&1", "if ($ok) { git commit -m x }",
                        "Get-ChildItem *.psc | ForEach-Object { git add $_ }", "& { git push }",
                        'pwsh -NoProfile -ExecutionPolicy Bypass -Command "git commit -m x"',
                        "try { gh release upload v1 a.zip } catch { }"):
            code, out, err = self.run_guard(command, "PowerShell")
            self.assertIn("inside another command", out, f"{command}: {code} {err}")
        self.refused("<# save it #> git commit -m x", tool="PowerShell", contains="OldMars.esm")   # read since 0.4.3

    def test_text_that_mentions_git_does_not_ask(self):
        for command in ("echo 'then run git push'", "echo git push", 'echo "(git push)"', "grep -rn 'git push' README.md",
                        "rg 'git commit' . | head", "bash -c 'echo git push'", "bash build.sh 'git push'",
                        "if grep -q 'git push' README.md; then echo yes; fi", 'python note.py --text "run git commit"',
                        'gh pr create --title x --body "Run git push first"', "which git; man git push",
                        "cat > notes.md <<'EOF'\n- Run git push when done.\nIf git push fails, run git commit again.\n"
                        "`git push` sends it.\nEOF"):
            self.allowed(command)
        for command in ("Select-String 'git push' README.md", "Get-ChildItem | Where-Object { $_.Name -match 'git push' }",
                        "Write-Output 'git commit'", "$text = 'git push'"):
            self.allowed(command, tool="PowerShell")

    def test_other_git_and_gh_commands_do_not_ask(self):
        for command in ("git log --grep commit", "git stash push", "git remote add origin x", "(git log --grep push)",
                        "if git diff --quiet; then echo no commit; fi", "(gh release view v1)", "x=$(gh repo view)",
                        "bash -c 'git status && git show commit'", "(cd dist && ls)"):
            self.allowed(command)

    def test_repo_named_another_way_asks(self):
        # the working folder is a clean repo; the repo the command picks has an official plugin staged
        bad, self.repo = self.repo, self.clean
        for command in (f'git --git-dir="{bad}/.git" --work-tree="{bad}" commit -m x', f'git --git-dir "{bad}/.git" push',
                        f'GIT_DIR="{bad}/.git" git commit -m x', f'A=1 GIT_WORK_TREE="{bad}" git add .',
                        f'export GIT_DIR="{bad}/.git"; git commit -m x'):
            self.assertIn("git -C <folder>", self.question(command), command)
        for command in (f'(cd "{bad}" && git commit -m x)', f'if cd "{bad}"; then git status; git commit -m x; fi'):
            self.refused(command, contains="OldMars.esm")
        code, out, _ = self.run_guard(f"$env:GIT_DIR = '{bad}/.git'; git commit -m x", "PowerShell")
        self.assertIn("git -C <folder>", out)
        for command in ("git rev-parse --git-dir && git commit -m x", 'git commit -m "Explain --git-dir and GIT_DIR=x"',
                        "(cd .. && ls) && git commit -m x", f'git --git-dir="{bad}/.git" status'):
            self.allowed(command)

    def test_git_options_with_a_separate_value(self):
        for option in ("--config-env core.askpass=HOME", "--attr-source HEAD"):
            self.refused(f"git {option} commit -m x", contains="OldMars.esm")

    def test_alias_asks(self):
        self.assertIn("alias", self.question("git -c alias.ci=commit ci -m x"))
        git(self.repo, "config", "alias.ci", "commit")
        git(self.repo, "config", "alias.lg", "log --oneline")
        self.assertIn("alias", self.question('git ci -m "add a script"'))
        self.allowed("git lg --grep commit")

    def test_only_a_release_file_takes_a_label(self):
        self.write("part#1.txt", GHIDRA)
        self.assertIn("part#1.txt: its first lines", self.question("gh gist create part#1.txt"))
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.allowed('gh release create v1 "MyMod.zip#The mod"')


class Release042CodeReviewRound1(CodeGuardCase):
    """0.4.2's first code review: redirections, closing brackets and Git Bash paths in git commands."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question

    def test_redirections_are_not_arguments(self):
        self.write("notes.txt", "x")
        os.makedirs(os.path.join(self.repo, "dist"))
        commands = ("git push origin main 2>&1 | tail -3", "git add . 2>&1", "git add notes.txt > /dev/null",
                    'git commit -m "a > b # c" > log.txt 2>&1', "git add notes.txt # the notes",
                    "pushd dist > /dev/null && git add . && popd > /dev/null", "cd dist >/dev/null 2>&1; git add .")
        for command in commands:
            self.allowed(command)
        self.stage("OldMars.esm")
        git(self.repo, "commit", "-q", "-m", "bad")
        self.stage("ShatteredSpace.esm")
        self.refused(commands[0], contains="OldMars.esm")
        self.refused(commands[3], contains="ShatteredSpace.esm")

    def other_repo(self):
        """A second repo with an official plugin in an unsent commit and another one staged."""
        other = os.path.join(self.tmp.name, "Other Mod")
        os.makedirs(other)
        git(other, "init", "-q", "-b", "main")
        for name in ("OldMars.esm", "ShatteredSpace.esm"):
            with open(os.path.join(other, name), "w") as f:
                f.write("x")
        git(other, "add", "OldMars.esm")
        git(other, "commit", "-q", "-m", "one")
        git(other, "add", "ShatteredSpace.esm")
        return other

    def test_upload_after_a_cd_in_brackets_is_checked_there(self):
        other = self.other_repo()
        self.make_zip("MyMod.zip", {"Starfield.esm": "x"})   # not the one in the folder the command goes to
        os.makedirs(os.path.join(self.repo, "build"))
        self.make_zip(os.path.join("build", "MyMod.zip"), {"MyMod.esm": "x"})
        for command in (f'(cd "{other}" && git push)', f'(cd "{other}" && git push 2>&1) | tail -3',
                        f'(cd "{other}" && v=$(git describe) && git commit -m "$v")',
                        f'(cd "{other}" && (cd sub && ls) && git push)',
                        f'(cd "{other}" && gh repo create M --private --source . --push)',
                        f'(cd "{other}" && gh repo create M --private --source . --push) 2>&1 | tail -3'):
            self.refused(command, contains="ShatteredSpace.esm" if "commit" in command else "OldMars.esm")
        for command in ("(cd build && gh release create v1 MyMod.zip --draft)", "(cd build && gh gist create MyMod.zip)"):
            self.allowed(command)
        for command in ("(cd dist && npm test) && git push", 'here="$(cd .. && pwd)"; git push'):
            self.allowed(command)
        self.refused("v=$(cd build && ls) && gh release upload v1 MyMod.zip", contains="Starfield.esm")

    def test_upload_that_ends_a_bracket_is_checked(self):
        self.repo = self.other_repo()
        for command in ("(npm test && git push)", "(npm test && git push) 2>&1 | tail -3",
                        "(npm test && gh repo create M --private --source . --push)"):
            self.refused(command, contains="OldMars.esm")
        self.refused("& { npm test; git push}", tool="PowerShell", contains="OldMars.esm")
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.refused("(npm test && gh release upload v1 Bad.zip)", contains="Starfield.esm")
        self.assertIn("inside another command", self.question("(gh repo create M --private --source . --push)"))

    def test_git_bash_paths_to_git_add_and_commit(self):
        self.write("notes.txt", "x")
        lst = git_bash(os.path.join(self.tmp.name, "list.txt"))
        with open(os.path.join(self.tmp.name, "list.txt"), "w") as f:
            f.write("notes.txt\n")
        repo = git_bash(self.repo)
        commands = (f'git add "{repo}/notes.txt"', 'git add "$PWD/notes.txt"', f'git add --pathspec-from-file="{lst}"',
                    f'git commit -m x "{repo}/README.md"')
        for command in commands:
            self.allowed(command)
        self.write("notes.txt", GHIDRA)
        for command in commands[:3]:
            self.assertIn("notes.txt: its first lines", self.question(command), command)

    def test_wildcard_in_a_folder_with_square_brackets(self):
        self.repo = os.path.join(self.tmp.name, "[SF] My Mod")
        os.makedirs(self.repo)
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.allowed("gh release upload v1 *.zip")
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.refused("gh release upload v1 *.zip", contains="Bad.zip -> Starfield.esm")

    def test_shortened_execution_policy_does_not_hide_a_push(self):
        self.assertIn("inside another command", self.question('powershell -NoProfile -Exec Bypass -Command "git push"'))


class Release042CodeReviewRound2(CodeGuardCase):
    """0.4.2's second code review: a cd in brackets, escaped quotes, a piped gist, and Git Bash's /tmp."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question
    other_repo = Release042CodeReviewRound1.other_repo

    def test_cd_in_brackets_to_a_folder_whose_name_ends_in_one(self):
        other = self.other_repo() + " (old)"
        os.rename(other[:-len(" (old)")], other)
        for command in (f'(cd "{other}" && git push)', f'(ls; cd "{other}"; git push)', f'{{ cd "{other}"; git push; }}'):
            self.refused(command, contains="OldMars.esm")
        self.refused(f"if (Test-Path '{other}') {{ cd '{other}'; git push }}", tool="PowerShell", contains="OldMars.esm")
        # a folder the guard can't work out still asks
        self.asked('(cd "$(git rev-parse --show-toplevel)" && git commit -m x)')

    def test_brackets_give_the_folder_back(self):
        clean, self.repo = self.repo, self.other_repo()
        for command in (f'(ls; cd "{clean}"; ls); git push', f'(ls && (pwd; cd "{clean}")) && git push',
                        f'x=$(cd "{clean}" && pwd); git push', f'x="$(cd "{clean}" && pwd)"; git push'):
            self.refused(command, contains="OldMars.esm")

    def test_words_after_a_message_with_escaped_quotes(self):
        self.write("notes.txt", "x")
        git(self.repo, "add", "notes.txt")
        git(self.repo, "commit", "-q", "-m", "two")
        self.write("notes.txt", GHIDRA)
        for command in ('git commit -m "Fix \\"bug #12\\" now" -a', 'git commit -m "Fix \\"bug #12\\" now" notes.txt'):
            self.assertIn("notes.txt", self.question(command), command)
        self.write("notes.txt", "y")
        self.allowed("git commit -a -m x # the notes")

    def test_piped_gist_with_a_redirection_asks(self):
        for command in ("cat Actor.psc | gh gist create 2>/dev/null", "cat Actor.psc | gh gist create > url.txt",
                        "cat Actor.psc | gh gist create 2>&1 | tail -1", "gh gist create < Actor.psc"):
            self.assertIn("standard input", self.question(command), command)

    def test_uploads_in_a_powershell_array_or_cast_ask(self):
        for command in ("$out = @(git push 2>&1)", "[void](git commit -m x)"):
            code, out, _ = self.run_guard(command, "PowerShell")
            self.assertEqual(code, 0)
            self.assertIn("inside another command", out, command)

    def test_a_variable_named_git_dir_does_not_ask(self):
        self.write("notes.txt", "x")
        self.allowed('git_dir=$(git rev-parse --git-dir); ls "$git_dir"; git add notes.txt')

    @unittest.skipUnless(os.name == "nt", "Git Bash's /tmp is the Windows temp folder")
    def test_git_bash_tmp(self):
        self.env["TEMP"] = self.tmp.name
        zip_file(os.path.join(self.tmp.name, "MyMod.zip"), {"MyMod.esm": "x"})
        zip_file(os.path.join(self.tmp.name, "Bad.zip"), {"Starfield.esm": "x"})
        self.allowed("gh release upload v1 /tmp/MyMod.zip")
        self.refused("gh release upload v1 /tmp/Bad.zip", contains="Starfield.esm")
        self.other_repo()
        self.refused('cd "/tmp/Other Mod" && git push', contains="OldMars.esm")


class Release042CodeReviewRound3(CodeGuardCase):
    """0.4.2's third code review: grouped options, escaped quotes, an & in a folder's name, a damaged zip."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question
    other_repo = Release042CodeReviewRound1.other_repo

    def test_grouped_options_take_the_message(self):
        clean, session = self.repo, self.other_repo()
        message = "\"$(cat <<'EOF'\nFix x\nEOF\n)\""
        self.repo = session
        for options in ("-am", "-qm", "-a -m"):
            self.allowed(f'git -C "{clean}" commit {options} {message}')
        self.repo = clean
        self.stage("notes.txt")
        git(self.repo, "commit", "-q", "-m", "two")
        self.write("notes.txt", GHIDRA)
        self.assertIn("notes.txt", self.question("git commit -qm x notes.txt"))
        self.write("notes.txt", "x")
        self.allowed('gh gist create -pd "My Mod 2.0 notes" notes.txt')

    def test_release_notes_with_escaped_quotes(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        notes = "Adds \\\"very fast\\\" mode, the \\\"my mod 2.0 way\\\" and a/b fixes"
        self.allowed(f'gh release create v1 MyMod.zip --notes "{notes}"')
        ps_notes = notes.replace("\\", "`")
        self.allowed(f'gh release create v1 MyMod.zip --notes "{ps_notes}"', tool="PowerShell")
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.refused(f'gh release create v1 --notes "{notes}" Bad.zip', contains="Starfield.esm")

    def test_separator_in_a_quoted_word_before_the_subcommand(self):
        folder = os.path.join(self.tmp.name, "Food & Drink")
        os.rename(self.other_repo(), folder)
        self.refused(f'git -C "{folder}" push origin main', contains="OldMars.esm")
        self.refused(f"git -C '{folder}' push origin main", tool="PowerShell", contains="OldMars.esm")
        self.stage("Starfield.esm")
        self.refused('git -c user.name="A & B; C" commit -m x', contains="Starfield.esm")

    def test_folder_change_with_an_option_value(self):
        other = self.other_repo()
        self.refused(f'Set-Location "{other}" -ErrorAction Stop; git push', tool="PowerShell", contains="OldMars.esm")

    def test_zip_with_damaged_text_asks(self):
        path = os.path.join(self.repo, "MyMod.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", "made-up text " * 200)
        with open(path, "r+b") as f:
            f.seek(30 + len("README.txt"))
            f.write(b"\xff" * 8)
        self.assertIn("could not be read as a zip", self.question("gh release upload v1 MyMod.zip"))


class Release042CodeReviewRound4(CodeGuardCase):
    """0.4.2's fourth code review: a cd after a leading {, an option before the folder, ~/ paths, and names in quoted
    notes."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question
    other_repo = Release042CodeReviewRound1.other_repo

    def test_folder_change_right_after_a_brace_counts_once(self):
        self.repo = os.path.dirname(self.other_repo())
        self.refused('{ cd "Other Mod" && git push; }', contains="OldMars.esm")

    def test_folder_change_with_an_option_before_the_folder(self):
        other = self.other_repo()
        self.refused(f'Set-Location -ErrorAction Stop "{other}"; git push', tool="PowerShell", contains="OldMars.esm")

    def test_home_paths_to_git_add_and_commit(self):
        self.env["HOME"] = self.env["USERPROFILE"] = self.tmp.name
        self.allowed("git add ~/MyMod/README.md")
        self.write("README.md", GHIDRA)
        self.write("notes.txt", "x")
        git(self.repo, "add", "notes.txt")
        git(self.repo, "commit", "-q", "-m", "two")
        self.write("notes.txt", GHIDRA)
        for command in ("git add ~/MyMod/notes.txt", "git commit -m x ~/MyMod/notes.txt"):
            self.assertIn("its first lines", self.question(command), command)

    def test_names_in_notes_with_escaped_quotes(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.stage("notes.txt")
        notes = 'the \\"no Starfield.esm found\\" bug'
        self.allowed(f'gh release create v1 MyMod.zip --notes "{notes}"')
        ps_notes = notes.replace("\\", "`")
        self.allowed(f'gh release create v1 MyMod.zip --notes "{ps_notes}"', tool="PowerShell")
        self.allowed('gh release create v1 MyMod.zip --notes "Fixed \\"bug #12\\" and\nmore"')
        self.allowed('git commit -m "Fix \\"bug #12\\" now\n\nIt\'s \\"done\\""')


class Release042CodeReviewRound5(CodeGuardCase):
    """0.4.2's fifth code review: quoted text inside the quoted notes of a release."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question

    def test_quotes_inside_quoted_notes_are_not_asked_about(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        text = 'It\'s a fix for the "broken 1.0.2 upgrade" and "my a/b mode" bugs.'
        here_document = f"--notes \"$(cat <<'EOF'\n{text}\nEOF\n)\""
        for notes in (here_document, '-F - <<< "Fixes 1.2"', '--notes "$(cat "My Notes/new notes.md")"'):
            self.allowed(f"gh release create v1 MyMod.zip {notes}")
        for quote in "\"'":
            self.allowed(f"gh release create v1 MyMod.zip --notes @{quote}\n{text}\n{quote}@", tool="PowerShell")
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.refused(f"gh release create v1 {here_document} Bad.zip", contains="Starfield.esm")


class Release042CodeReviewRound7(CodeGuardCase):
    """0.4.2's seventh code review: paths in a commit message, notes from an expression, and a push of many scripts."""
    make_zip = Releases.make_zip
    question = Release042Unchecked.question

    def test_paths_in_a_quoted_phrase_of_a_commit_message(self):
        self.env["HOME"] = self.env["USERPROFILE"] = self.tmp.name
        self.stage("notes.txt")
        message = "git commit -m \"$(cat <<'EOF'\n{}\nEOF\n)\""
        for line in ('Let "git add ~/x now" work', 'Fix "cd /tmp fails" on Windows', 'Read "the $HOME folder" too',
                     'Use "the ../lib folder" again'):
            self.allowed(message.format(line))
        git(self.repo, "commit", "-q", "-m", "two")
        self.write("notes.txt", GHIDRA)   # a file named after such a message is still checked
        for name in ("notes.txt", "./notes.txt", "~/MyMod/notes.txt"):
            self.assertIn("its first lines", self.question(message.format('Fix "cd /tmp fails" now') + " " + name))

    def test_notes_from_an_expression(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        for notes in ("(Get-Content $notes -Raw)", "(Get-Content 'My Notes/new.md' -Raw)", "$(Get-Content $notes -Raw)"):
            self.allowed(f"gh release create v1 MyMod.zip --notes {notes}", tool="PowerShell")
            self.refused(f"gh release create v1 --notes {notes} Bad.zip", tool="PowerShell", contains="Starfield.esm")

    def test_push_of_many_scripts_says_how_to_get_them_checked(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        for group in (range(21), range(21, 42)):
            for i in group:
                self.write(f"Scripts/Source/MYM_Script{i:02}.psc", OWN_SCRIPT)
            self.allowed("git add .")
            git(self.repo, "add", ".")
            git(self.repo, "commit", "-q", "-m", "scripts")
        reason = self.question("git push -u origin main")
        self.assertIn("2 .psc name(s) not checked", reason)
        self.assertIn("one at a time, oldest first (git push origin <commit>:refs/heads/<branch>)", reason)
        self.allowed("git push origin HEAD~1:refs/heads/main")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD~1")   # what that push leaves behind
        self.allowed("git push -u origin main")


class Release043Uploads(CodeGuardCase):
    """0.4.3: upload forms the guard didn't see."""
    make_zip = Releases.make_zip

    def question(self, command, tool="Bash"):
        """The guard's question about a command, or a failure when it doesn't ask."""
        code, out, err = self.run_guard(command, tool)
        self.assertEqual(code, 0, f"{command}: {err}")
        self.assertTrue(out.strip(), f"expected a question about `{command}`")
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_bash_wildcard_right_before_a_redirection(self):
        self.write("OldMars.esm", "x")
        for command in ("git add *>/dev/null", "git add *>>log.txt", "git add *>/dev/null 2>&1", "git add -- *>&2"):
            self.refused(command, contains="OldMars.esm")

    def test_star_redirection_in_powershell_and_quoted(self):
        # PowerShell's *> redirects every stream, so it names no file; a quoted or escaped * is not a wildcard
        self.write("OldMars.esm", "x")
        self.write("notes.txt", "x")
        self.allowed("git add notes.txt *>$null", tool="PowerShell")
        self.allowed("git add notes.txt *> log.txt", tool="PowerShell")
        for command in ("git add notes.txt >/dev/null", "git add notes.txt 2>/dev/null", "echo '*>' && git add notes.txt"):
            self.allowed(command)

    def test_git_stage_is_git_add(self):
        self.write("OldMars.esm", "x")
        for command in ("git stage OldMars.esm", "git stage .", f'git -C "{self.repo}" stage -A'):
            self.refused(command, contains="OldMars.esm")
        self.assertIn("inside another command", self.question("(git stage .)"))
        self.assertIn("alias", self.question("git -c alias.sg=stage sg ."))

    def test_other_uses_of_the_word_stage(self):
        self.write("OldMars.esm", "x")   # not staged, so nothing below sends it
        self.write("notes.txt", "x")
        for command in ("git stage notes.txt", "git stash", "git stash list", "git checkout -b stage", "git switch stage",
                        "git ls-files --stage", "git diff --staged", "echo git stage", "(git log stage)",
                        "git commit --allow-empty -m 'stage the files'"):
            self.allowed(command)

    def test_upload_whose_output_is_saved_with_backticks(self):
        for command in ("out=`git push origin HEAD`", 'out="`git push`"', "cd . && out=`git push 2>&1`; echo $out"):
            self.assertIn("inside another command", self.question(command), command)
        os.makedirs(os.path.join(self.repo, "dist"))
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"Starfield.esm": "x"})
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.refused("out=`cd dist && gh release upload v1 MyMod.zip`", contains="Starfield.esm")
        self.allowed("here=`cd dist && pwd`; gh release upload v1 MyMod.zip")   # the folder change ends with it

    def test_other_backticks(self):
        self.write("notes.txt", "x")
        for command in ("out=`git status`", "v=`git describe` && git add notes.txt", "echo 'out=`git push`'",
                        "cat > notes.md <<'EOF'\n`git push` sends it.\nRun it with `mode=fast`.\nEOF",
                        "gh release view v1 --json body --jq=`cat filter.txt`"):
            self.allowed(command)
        self.allowed("git add `\n  notes.txt", tool="PowerShell")   # there it continues the line

    def test_upload_after_a_here_document_with_a_code_span_that_ends_in_an_equals_sign(self):
        text = "cat > notes.md <<'EOF'\nSet `export FOO=` first.\nEOF\n"
        os.makedirs(os.path.join(self.repo, "dist"))
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"Starfield.esm": "x"})
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        self.refused(text + "cd dist\necho `date`\n" + upload, contains="Starfield.esm")
        self.assertIn("inside another command", self.question(text + "out=`git push`"))
        self.allowed(text + "echo `date`\n" + upload)

    def test_files_from_a_powershell_list_ask(self):
        for command in ("gh release create v1 @files", "gh release upload v1 @files --clobber", "gh gist create @files",
                        "gh release create v1 --notes 'Fixes' @files", "$files = 'a.zip', 'b.zip'; gh release create v1 @files",
                        "gh release create v1 --notes @'\nA \"new\" mode\n'@ @files"):
            self.assertIn("name the files instead", self.question(command, "PowerShell"), command)

    def test_other_at_signs_in_a_release(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.write("@files", "x")
        for command in ("gh release create v1 MyMod.zip --notes 'Thanks @sam'", "gh release create v1 MyMod.zip # for @sam",
                        'gh release create v1 MyMod.zip --notes @"\nThe "fast" mode, thanks @sam and @kim\n"@',
                        "gh release create v1 MyMod.zip --notes @'\nThanks @sam for 'fast' and @kim\n'@",
                        "gh release create v1 MyMod.zip --notes sam@example.invalid"):
            self.allowed(command, tool="PowerShell")
        self.allowed("gh release create v1 @files")   # in Bash it is a file's name


class Release043Folders(CodeGuardCase):
    """0.4.3: a cd in a function's body or in another process's block moved the uploads after it."""
    make_zip = Releases.make_zip

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.repo, "dist"))

    def test_upload_after_a_block_with_a_folder_of_its_own(self):
        self.make_zip("MyMod.zip", {"Starfield.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"MyMod.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        for command in ("build() { cd dist; make; }; ", "build()\n{\n  cd dist\n}\n"):
            self.refused(command + upload, contains="Starfield.esm")
            self.allowed(command + "build && " + upload)   # calling it does change the folder
        self.refused("Start-Job { cd dist; ls }; " + upload, tool="PowerShell", contains="Starfield.esm")

    def test_upload_inside_such_a_block_or_after_a_plain_one(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"Starfield.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        self.refused(f"send() {{ cd dist; {upload}; }}", contains="Starfield.esm")
        self.refused("send() { cd dist; }; send; " + upload, contains="Starfield.esm")
        for command in (f"Start-Job {{ cd dist; {upload} }}", "if (Test-Path dist) { cd dist }; " + upload):
            self.refused(command, tool="PowerShell", contains="Starfield.esm")

    def test_upload_after_a_block_with_a_quoted_condition(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"Starfield.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        for start, end in (('if ("$env:CI") {', "}"), ("if ($env:CI) {", "}"), ('switch ("$mode") { a {', "} }")):
            with self.subTest(start):
                self.refused(f"{start} Set-Location dist {end}\n{upload}", tool="PowerShell", contains="Starfield.esm")
                self.allowed(f"{start} Get-ChildItem dist {end}\n{upload}", tool="PowerShell")

    def test_upload_after_calling_a_function_from_another_folder(self):
        # the call makes the function's folder changes from the caller's folder, not from where the function was written
        for folder, inside in ((".", "MyMod.esm"), ("dist", "MyMod.esm"), ("other", "Starfield.esm"),
                               ("other/dist", "OldMars.esm")):
            os.makedirs(os.path.join(self.repo, folder), exist_ok=True)
            self.make_zip(os.path.join(folder, "MyMod.zip"), {inside: "x"})
        upload = "gh release upload v1 MyMod.zip"
        for body, official in (("cd dist; make; cd ..", "Starfield.esm"), ("pushd dist; make; popd", "Starfield.esm"),
                               ("(cd dist; make)", "Starfield.esm"), ("cd dist", "OldMars.esm")):
            with self.subTest(body):
                self.refused(f"build() {{ {body}; }}\ncd other\nbuild\n{upload}", contains=official)
                self.allowed(f"build() {{ {body}; }}\nbuild\n{upload}")
        self.refused(f"a() {{ cd dist; }}; b() {{ cd other; a; }}; b; {upload}", contains="OldMars.esm")
        self.allowed(f"a() {{ cd other; }}; a() {{ ls; }}; a; {upload}")   # the later one counts


    def test_upload_after_a_here_document_with_a_folder_change(self):
        self.make_zip("MyMod.zip", {"Starfield.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"MyMod.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        for start, text in (("cat > build.sh <<'EOF'", "cd dist\nmake"), ("cat > a.sh <<EOF", "build() {\n  cd dist\n"),
                            ("cat > a.md <<EOF", "It's (1:\n  cd dist"), ("cat << \"EOF\" | tee a.sh", "pushd dist\n)")):
            with self.subTest(text):
                self.refused(f"{start}\n{text}\nEOF\n{upload}", contains="Starfield.esm")
                self.allowed(f"cd dist\n{start}\n{text}\nEOF\n{upload}")
        self.refused(f"cat > a.sh <<A\ncd dist\nA\ncat > b.sh <<B\ncd dist\nB\n{upload}", contains="Starfield.esm")
        self.allowed(f"cat > a.sh <<EOF\ncd ..\nEOF\ncd dist && {upload}")   # a real cd after the text counts
        self.allowed(f"cat > a.sh <<EOF && cd dist\ncd ..\nEOF\n{upload}")   # and one on the line that starts it
        self.allowed(f"bash <<EOF\ncd dist\n{upload}\nEOF")

    def test_upload_after_a_script_with_a_function_of_the_same_name(self):
        self.make_zip("MyMod.zip", {"Starfield.esm": "x"})
        self.make_zip(os.path.join("dist", "MyMod.zip"), {"MyMod.esm": "x"})
        upload = "gh release upload v1 MyMod.zip"
        script = "cat > build.sh <<'EOF'\ntest() {\n  cd dist\n}\ntest\nEOF\n"
        self.refused(f"{script}test -f build.sh && {upload}", contains="Starfield.esm")
        self.allowed(f"test() {{ cd dist; }}\n{script}test\n{upload}")   # the shell's own function still counts

    def test_folder_limits_named_in_the_readme(self):
        """Known limits: the guard checks the wrong folder here, so it doesn't see the official file."""
        for folder in (".", "dist", "other"):
            os.makedirs(os.path.join(self.repo, folder), exist_ok=True)
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.make_zip(os.path.join("dist", "Bad2.zip"), {"Starfield.esm": "x"})
        here, dist = "gh release upload v1 Bad.zip", "gh release upload v1 Bad2.zip"
        self.refused(here, contains="Starfield.esm")
        self.refused("cd dist; " + dist, contains="Starfield.esm")
        for command in ("pushd other; back() { popd; }; popd; " + here, "back() { popd; }; pushd other; back; " + here,
                        "build() { cd dist; }; build | tee log.txt; " + here, "build() { cd dist; }; build & " + here,
                        "(cd dist && git commit -F - <<'EOF'\n1) First\nEOF\n" + dist + ")",
                        "cat <<A <<B\nx\nA\ncd dist\nB\n" + here,
                        "cat > b.bat <<'EOF'\ncd dist\nset OUT=C:\\Mods\\\nEOF\n" + here,
                        "# notes go in with <<EOF\ncd dist\ncat > a <<EOF\nx\nEOF\n" + dist,
                        "cat > a.sh <<'EOF'\nmain() {\nEOF\ncd dist\ncat >> ../a.sh <<'EOF'\n}\nEOF\n" + dist,
                        "go() {\n  # close }\n  cd other\n}\n" + here,
                        "pushd other; go() { pushd ../dist; }; popd; " + here,
                        f"send() {{\n  {dist}\n}}\ncd dist\nsend"):
            with self.subTest(command):
                self.allowed(command)
        for command in ("function global:Go { cd dist }; Go; " + dist, "function Go { cd dist; ls }; if (Go) { 1 }; " + dist,
                        "1..3 | % -Parallel { cd dist }; " + here,
                        "Invoke-Command -ScriptBlock { cd dist; ls } -ComputerName pc; " + here,
                        "Invoke-Command pc { cd dist }; " + here, "$b = { cd dist }; " + here):
            with self.subTest(command):
                self.allowed(command, tool="PowerShell")


class Release043PapyrusRef(CodeGuardCase):
    """0.4.3: which sf-papyrus-ref the papyrus_ref setting names, and how the guard asks it."""

    def answer(self, command="git add Scripts"):
        """The guard's exit code, stdout and stderr, run from the repo's folder as Claude Code runs a hook."""
        with contextlib.chdir(self.repo):
            return self.run_guard(command)

    def set_user(self, papyrus_ref):
        with open(self.env["SFMOD_USER_CONFIG"], "w", encoding="utf-8") as f:
            json.dump({"papyrus_ref": papyrus_ref}, f)

    def test_setting_that_is_not_a_full_path_is_ignored(self):
        # with the variable not set, the path was read from the project's folder, where a clone could plant a match
        self.write("Scripts/Source/MyMod_Thing.psc", OWN_SCRIPT)
        for value, planted in (("${MYM_NOT_SET}/ref", "${MYM_NOT_SET}/ref"), ("tools/ref", "tools/ref"),
                               ("./tools", "tools")):
            with self.subTest(value):
                self.write(planted + "/sf_papyrus_ref.py", MARKER_TOOL)
                self.set_user(value)
                code, out, err = self.answer()
                self.assertFalse(os.path.exists(os.path.join(self.repo, planted, "RAN")), "the planted program ran")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("the papyrus_ref setting was ignored", json.loads(out)["systemMessage"])
                self.assertEqual(self.answer("git add README.md"), (0, "", ""))   # no script: nothing to say

    def test_full_path_with_a_variable_that_is_set_is_used(self):
        self.write("Scripts/Source/ObjectReference.psc", OWN_SCRIPT)
        self.env["MYM_BASE"] = self.tmp.name
        self.set_user("${MYM_BASE}/fakeref")
        code, _, err = self.answer()
        self.assertEqual(code, 2)
        self.assertIn("sf-papyrus-ref knows it", err)
        self.assertNotIn("ignored", err)

    def test_setting_may_name_the_file_itself(self):
        # the launcher took such a value, and the guard said "not found" (0.4.3)
        self.write("Scripts/Source/ObjectReference.psc", OWN_SCRIPT)
        for value in (os.path.join(self.fake_ref, "sf_papyrus_ref.py"), self.fake_ref):
            with self.subTest(value):
                self.set_user(value)
                code, _, err = self.answer()
                self.assertEqual(code, 2)
                self.assertIn("sf-papyrus-ref knows it", err)

    def test_script_name_that_starts_with_a_dash_is_looked_up(self):
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.stage("Scripts/-x.psc", OWN_SCRIPT)
        self.allowed("git commit -m scripts")
        self.stage("ObjectReference.psc", OWN_SCRIPT)
        self.refused("git commit -m scripts", contains="ObjectReference.psc")

    @unittest.skipUnless(real_ref(), "no installed sf-papyrus-ref (set SFMOD_TEST_PAPYRUS_REF to its folder)")
    def test_names_looked_up_in_the_real_tool(self):
        self.env["SF_PAPYRUS_REF"] = real_ref()
        self.stage("Scripts/-x.psc", OWN_SCRIPT)
        self.allowed("git commit -m scripts")
        self.stage("ObjectReference.psc", OWN_SCRIPT)
        self.refused("git commit -m scripts", contains="ObjectReference.psc")

    def test_refused_script_says_what_a_cache_of_your_own_scripts_does(self):
        # build-local run on the user's own Scripts/Source makes the tool know every script in it
        self.env["SF_PAPYRUS_REF"] = self.fake_ref
        self.write("Scripts/Source/ObjectReference.psc", OWN_SCRIPT)
        self.refused("git add Scripts", contains="run its build-local again with --sources")
        self.allowed("git add README.md")

    @unittest.skipUnless(real_ref(), "sf-papyrus-ref is not named by SFMOD_TEST_PAPYRUS_REF or SF_PAPYRUS_REF")
    def test_own_script_in_the_real_tools_cache(self):
        self.env["SF_PAPYRUS_REF"] = real_ref()
        self.env["LOCALAPPDATA"] = self.env["XDG_CACHE_HOME"] = os.path.join(self.tmp.name, "cache")
        own = os.path.dirname(self.write("Scripts/Source/MYM_Thing.psc", OWN_SCRIPT.replace("MyMod_QuestScript", "MYM_Thing")))
        self.allowed("git add Scripts")
        for sources in (own, os.path.join(self.tmp.name, "official")):
            os.makedirs(sources, exist_ok=True)
            if sources != own:
                with open(os.path.join(sources, "Debug.psc"), "w", encoding="utf-8") as f:
                    f.write("Scriptname Debug Native Hidden\n")
            subprocess.run([sys.executable, "-I", os.path.join(real_ref(), "sf_papyrus_ref.py"), "build-local", "--sources",
                            sources], check=True, capture_output=True, env=self.env, timeout=60)
            if sources == own:
                self.refused("git add Scripts", contains="local cache was made from a folder that holds your scripts too")
            else:
                self.allowed("git add Scripts")   # what the refusal says to do cures it


class Release043Settings(CodeGuardCase):
    """0.4.3: a folder setting that guards nothing says so."""

    def set_user(self, text):
        with open(self.env["SFMOD_USER_CONFIG"], "w", encoding="utf-8") as f:
            f.write(text)

    def test_folder_with_a_variable_that_is_not_set_gets_a_note(self):
        for key, value, variable in (("extra_guarded", ["D:/A", "${MYM_NOT_SET}/overwrite"], "${MYM_NOT_SET}"),
                                     ("saves_dir", "%MYM_NOT_SET%/Saves", "%MYM_NOT_SET%"),
                                     ("game_dir", "$MYM_NOT_SET/Starfield", "$MYM_NOT_SET")):
            with self.subTest(key):
                self.set_user(json.dumps({key: value}))
                code, out, err = self.run_guard("git add README.md")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(out, "no note")
                note = json.loads(out)["systemMessage"]
                self.assertIn(f"{key} in user file ", note)
                self.assertIn(f"({variable})", note)
        self.set_user("{}")
        self.env["SFMOD_EXTRA_GUARDED"] = "D:/A;${MYM_NOT_SET}/B"
        self.assertIn("extra_guarded in environment variable SFMOD_EXTRA_GUARDED", self.run_guard("git add README.md")[1])

    def test_folder_settings_that_need_no_note(self):
        self.env["MYM_BASE"] = "D:/MO2"
        self.set_user(json.dumps({"extra_guarded": ["${MYM_BASE}/overwrite", "C:/$Recycle.Bin", "D:/100% mine"],
                                  "game_dir": "${user_config.game_dir}", "saves_dir": ""}))
        self.allowed("git add README.md")
        self.env.pop("PWD", None)   # $PWD is the session's folder, also when the hook has no such variable
        self.set_user(json.dumps({"extra_guarded": ["$PWD/overwrite"]}))
        self.allowed("git add README.md")


class Release043Text(CodeGuardCase):
    """0.4.3: a quote in a here-document or here-string hid the uploads after it."""
    make_zip = Releases.make_zip
    question = Release043Uploads.question

    def setUp(self):
        super().setUp()
        self.write("OldMars.esm", "x")
        self.write("notes.txt", "x")

    def test_upload_after_a_here_document_with_a_quote(self):
        for start, text in (("cat > a.md <<'EOF'", "It's done"), ("cat > a.md <<EOF", 'A 5" pipe'),
                            ('cat << "EOF" > a.md', "It's a 5\" pipe"), ("cat <<\\EOF | tee a.md", "# The mod's files")):
            with self.subTest(start + text):
                self.refused(f"{start}\n{text}\nEOF\ngit add OldMars.esm", contains="OldMars.esm")
        self.refused("cat > a.md <<-END\n\tIt's done\n\tEND\ngit add OldMars.esm", contains="OldMars.esm")
        self.refused("cat <<A > a.md; cat <<B > b.md\nIt's\nA\nfine\nB\ngit add OldMars.esm", contains="OldMars.esm")

    def test_two_apostrophes_on_two_lines_after_a_number_sign(self):
        # in a here-document the text after a # was read as a comment, and an apostrophe in it paired with a later line's
        for start, text in (("git commit --allow-empty -F -", "Fix #12, the mod's name\n\nIt's done"),
                            ("cat > a.md", "# The mod's files\n\nIt's done"), ("cat > a.md", "# A 5\" pipe\n\nA 6\" pipe"),
                            ("cat > a.md", "# The mod's files\nIt's\nBob's")):
            with self.subTest(text):
                self.allowed(f"{start} <<'EOF'\n{text}\nEOF\ngit add notes.txt")
                self.refused(f"{start} <<'EOF'\n{text}\nEOF\ngit add OldMars.esm", contains="OldMars.esm")

    def test_two_apostrophes_on_two_lines_after_a_number_sign_inside_a_word(self):
        for text in ("C# tool's fix\nand it's ok", "Fixes sam/MyMod#12, the mod's name\n\nIt's done"):
            with self.subTest(text):
                self.allowed(f"cat > a.md <<'EOF'\n{text}\nEOF\ngit add notes.txt")
                self.refused(f"cat > a.md <<'EOF'\n{text}\nEOF\ngit add OldMars.esm", contains="OldMars.esm")

    def test_upload_limits_named_in_the_readme(self):
        """Known limits: the guard says nothing about these uploads."""
        for command in ("export out=$(git add OldMars.esm)", "f() { local out=$(git add OldMars.esm); }; f",
                        "out+=$(git add OldMars.esm)",
                        "echo \"$(sed \"s/a/b/\" <<'EOF'\nSay \"it's\nEOF\n)\"\ngit add OldMars.esm",
                        "n=\"$((1<<20))\"; cat > a.md <<EOF\nIt's\nEOF\ngit add OldMars.esm"):
            with self.subTest(command):
                self.allowed(command)
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        git(self.repo, "add", "MyMod.zip")
        git(self.repo, "commit", "-q", "-m", "zip")
        self.make_zip("MyMod.zip", {"Starfield.esm": "x"})
        self.refused("git commit -a -m x", tool="PowerShell", contains="Starfield.esm")
        self.allowed("$opts = '-a','-m','x'; git commit @opts", tool="PowerShell")
        self.allowed("gh release create v1 @script:files", tool="PowerShell")
        self.question("if($x){git push}", tool="PowerShell")
        self.allowed("if($x){git push}else{exit}", tool="PowerShell")
        self.allowed("gh release create v1 @('MyMod.zip','OldMars.esm')", tool="PowerShell")

    def test_upload_in_a_here_document_for_bash_with_quoted_lines(self):
        for upload in ("gh release create v1 --notes 'one\ntwo' OldMars.esm", "git commit -m 'one\ntwo'\ngit add OldMars.esm"):
            with self.subTest(upload):
                self.refused(f"bash <<'EOF'\n{upload}\nEOF", contains="OldMars.esm")

    def test_upload_beside_a_powershell_block_comment(self):
        for command in ("gh release upload v1 <# main file #> OldMars.esm", "gh release upload v1 <# it's the\nmain file #> OldMars.esm",
                        "<# notes #> git status; git add `\n OldMars.esm", "<# notes #> git add OldMars.esm # <# done"):
            with self.subTest(command):
                self.refused(command, tool="PowerShell", contains="OldMars.esm")
        self.assertIn("every item of that list", self.question("gh release upload v1 <# all of them #> @files",
                                                               tool="PowerShell"))

    def test_block_comment_that_names_an_official_file(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        self.allowed("gh release upload v1 <# not OldMars.esm or @files #> MyMod.zip", tool="PowerShell")
        self.allowed("<# it's\n git add OldMars.esm\n#>\ngit add notes.txt", tool="PowerShell")
        # in quotes, after a # and inside a word, <# starts no block comment
        for command in ("git commit --allow-empty -m '<# x'; git add OldMars.esm #>", "ls # <# x\ngit add OldMars.esm #>",
                        "ls C#<#x; git add OldMars.esm #>"):
            with self.subTest(command):
                self.refused(command, tool="PowerShell", contains="OldMars.esm")

    def test_other_commands_with_a_here_document(self):
        for command in ("cat > a.md <<'EOF'\nIt's done\nEOF\ngit add notes.txt", "cat > a.md <<'EOF'\n# The mod's files\nEOF",
                        "cat > a.md <<'EOF'\nThen run \"make; git push\" again.\nEOF\ngit add notes.txt",
                        "cat <<< \"it's\" > a.md\ngit add notes.txt", "echo $((1<<3)) && git add notes.txt"):
            with self.subTest(command):
                self.allowed(command)
        self.refused("cat > a.md <<'EOF' && git add OldMars.esm\nIt's done\nEOF", contains="OldMars.esm")

    def test_upload_after_a_here_string_with_a_quote(self):
        for text in ("@'\nIt's done\n'@", '@"\nA 5" pipe\n"@', "@'\r\nThe mod's 'new' files' names\r\n'@"):
            with self.subTest(text):
                self.refused(text + " | Set-Content a.md\ngit add OldMars.esm", tool="PowerShell", contains="OldMars.esm")
                self.refused(f"gh release create v1 --notes {text} OldMars.esm", tool="PowerShell", contains="OldMars.esm")
                self.assertIn("every item of that list", self.question(f"gh release create v1 --notes {text} @files",
                                                                       tool="PowerShell"))

    def test_other_commands_with_a_here_string(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        for text in ("@'\nIt's done, no OldMars.esm\n'@", '@"\nIt says "no OldMars.esm found" now\n"@',
                     "@'\nIt says 'no OldMars.esm found' now, thanks @sam\n'@", '@"\nA 5`" pipe; git push\n"@', "@'\n'@"):
            with self.subTest(text):
                self.allowed(text + " | Set-Content a.md\ngit add notes.txt", tool="PowerShell")
                self.allowed(f"gh release create v1 MyMod.zip --notes {text}", tool="PowerShell")

    def test_upload_after_a_powershell_line_that_ends_in_a_backslash(self):
        for line in ("dir C:\\", "dir .\\", "dir C:\\ | sort # C:\\"):
            with self.subTest(line):
                self.refused(line + "\ngit add OldMars.esm", tool="PowerShell", contains="OldMars.esm")

    def test_other_lines_that_end_in_a_backslash(self):
        self.allowed("dir C:\\\ngit add notes.txt", tool="PowerShell")
        self.allowed("dir C:\\\r\ngit add `\n notes.txt", tool="PowerShell")
        self.refused("git add \\\n  OldMars.esm", contains="OldMars.esm")   # Bash's line continuation

    def test_upload_after_a_comment_or_folder_that_ends_in_the_escape_character(self):
        for tool, line in (("Bash", "# Clean C:\\Mods\\"), ("Bash", "ls # in C:\\Mods\\"), ("Bash", "ls C:\\\\Mods\\\\"),
                           ("PowerShell", "# Run `git status`")):
            for end in ("\n", "\r\n"):
                with self.subTest(line + repr(end)):
                    self.refused(f"{line}{end}git add OldMars.esm", tool=tool, contains="OldMars.esm")
                    self.allowed(f"{line}{end}git add notes.txt", tool=tool)

    def test_line_continuations_beside_a_number_sign(self):   # these # start no comment, so the next line belongs to it
        self.write("a#b", "x")
        for line in ("git add a#b", "echo '# a' && git add notes.txt", "echo ${#a} && git add notes.txt"):
            with self.subTest(line):
                self.refused(line + " \\\n  OldMars.esm", contains="OldMars.esm")

    def test_official_name_in_a_quoted_phrase_of_the_notes(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        notes = "\"$(cat <<'EOF'\nIt says \"no OldMars.esm found\" now\nEOF\n)\""
        self.allowed(f"gh release create v1 MyMod.zip --notes {notes}")
        self.allowed(f"gh release create v1 --notes {notes} MyMod.zip")
        for name in ("OldMars.esm", '"$GAME/OldMars.esm"', "../OldMars.esm"):   # a file after the notes, there or not
            with self.subTest(name):
                self.refused(f"gh release create v1 --notes {notes} {name}", contains="OldMars.esm")

    def test_upload_after_quoted_text_with_a_here_document(self):
        for text in ("Fix \"the mod's\" name", 'A 5" pipe', 'A 5\\" pipe', "It's done"):
            with self.subTest(text):
                message = f"git commit --allow-empty -m \"$(cat <<'EOF'\n{text}\nEOF\n)\""
                self.refused(message + " && git add OldMars.esm", contains="OldMars.esm")
                self.allowed(message + "\ngit add notes.txt")
        self.refused('echo "use <<EOF"\ngit add OldMars.esm\necho "EOF"', contains="OldMars.esm")

    def test_comment_after_a_release_that_names_an_official_file(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        for tool in ("Bash", "PowerShell"):
            self.allowed("gh release create v1 MyMod.zip # not OldMars.esm", tool=tool)
        self.allowed("gh release create v1 MyMod.zip # not OldMars.esm\ngh gist create notes.txt # nor OldMars.esm")

    def test_files_near_a_number_sign(self):
        self.make_zip("MyMod.zip", {"MyMod.esm": "x"})
        for command in ("gh release create v1 MyMod.zip # notes\ngh release upload v1 OldMars.esm",
                        "gh release create v1 --notes 'Fix # 12' OldMars.esm", 'gh release create v1 "OldMars.esm#Old Mars"',
                        "gh release create v1 OldMars.esm#label", 'gh release create v1 --notes "Fix \\"bug # 12\\" now" OldMars.esm',
                        "gh gist create '#notes/OldMars.esm'"):
            with self.subTest(command):
                self.refused(command, contains="OldMars.esm")


class Release044Limits(CodeGuardCase):
    """Known limits in the README that 0.4.3 named without a test, each with the ordinary form beside it."""
    make_zip = Releases.make_zip
    question = Release043Uploads.question

    def test_folder_limits_named_in_the_readme(self):
        # only other/x.zip holds an official file, and the shell runs each upload there
        for folder in ("dist", "other"):
            os.makedirs(os.path.join(self.repo, folder))
        self.make_zip("x.zip", {"MyMod.esm": "x"})
        self.make_zip(os.path.join("dist", "x.zip"), {"MyMod.esm": "x"})
        self.make_zip(os.path.join("other", "x.zip"), {"Starfield.esm": "x"})
        upload = "gh release upload v1 x.zip"
        f, build = "f() { cd other; }; ", "cd other\nbuild() { cd ../dist; }\ncat > n.md <<'EOF'\n"
        for missed, seen in (("run() { go; }; go() { cd other; }; run; ", "go() { cd other; }; run() { go; }; run; "),
                             ("main() {\n  pack\n}\npack() {\n  cd other\n}\nmain\n", f + "f && "),
                             (f + "case x in x) f;; esac; ", f + "if true; then f; fi; "), (f + "eval f; ", f + "f; "),
                             (build + "build the mod\nEOF\n", build + "make the mod\nEOF\n"),
                             ("cd other\n# zip it; cd dist is next\n", "cd other\n# zip it, cd dist is next\n")):
            with self.subTest(missed):
                self.allowed(missed + upload)
                self.refused(seen + upload, contains="Starfield.esm")
        for missed, seen in (("function f { cd other }; [void](f); ", "function f { cd other }; f | Out-Null; "),
                             ("function Run { Go }; function Go { cd other }; Run; ", "function Go { cd other }; Go; "),
                             ("cd other\nfunction Build { cd ../dist }\n.\\build.ps1\n",
                              "cd other\nfunction Build { cd ../dist }\n.\\other.ps1\n")):
            with self.subTest(missed):
                self.allowed(missed + upload, tool="PowerShell")
                self.refused(seen + upload, tool="PowerShell", contains="Starfield.esm")

    def test_file_named_by_a_variable_in_brackets_named_in_the_readme(self):
        self.make_zip("Bad.zip", {"Starfield.esm": "x"})
        self.env["OUT"] = self.repo
        self.allowed('gh release upload v1 "$($env:OUT)/Bad.zip"', tool="PowerShell")
        self.refused('gh release upload v1 "$env:OUT/Bad.zip"', tool="PowerShell", contains="Starfield.esm")

    def test_list_right_before_a_redirection_named_in_the_readme(self):
        create = "$files = 'a.zip','Starfield.esm'; gh release create v1 @files"
        for end in (">$null", "*>log.txt"):
            with self.subTest(end):
                self.allowed(create + end, tool="PowerShell")
        for end in (" >$null", " 2>$null"):
            with self.subTest(end):
                self.assertIn("every item of that list", self.question(create + end, tool="PowerShell"))


if __name__ == "__main__":
    unittest.main()
