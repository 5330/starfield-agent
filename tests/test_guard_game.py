"""Tests for hooks/guard_game.py (DESIGN.md section 8.1): each case sends a tool call as JSON on stdin and
expects exit 2 (refused) or 0 (let through).

Run: python -I tests/test_guard_game.py   (or through selftest.py)
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
GUARD = ROOT / "hooks" / "guard_game.py"

STEAM_DATA = r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data"
OTHER_LIBRARY_DATA = r"E:\SteamLibrary\steamapps\common\Starfield\Data"
GAMEPASS_DATA = r"D:\XboxGames\Starfield\Content\Data"
SAVES = r"C:\Users\Someone\Documents\My Games\Starfield\Saves"
ONEDRIVE_SAVES = r"C:\Users\Someone\OneDrive\Documents\My Games\Starfield\Saves"
DOCUMENTS_DATA = ("C:/Users/Someone/Documents/My Games/Starfield/Data",
                  "C:/Users/Someone/OneDrive/Documents/My Games/Starfield/Data",
                  "/home/someone/.steam/steam/steamapps/compatdata/1716740/pfx/drive_c/users/steamuser/Documents/"
                  "My Games/Starfield/Data")   # usual, OneDrive, Proton
GAMEPASS_SAVES = r"C:\Users\Someone\AppData\Local\Packages\BethesdaSoftworks.ProjectGold_3275kfvn8vcwc\SystemAppData\wgs"
PLUGINS_TXT = r"C:\Users\Someone\AppData\Local\Starfield\Plugins.txt"
PROJECT = r"C:\Users\Someone\Mods\MyMod"


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.user_config = os.path.join(self.tmp.name, "user.json")
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("SFMOD_", "SF_PAPYRUS_REF", "CLAUDE_PLUGIN_OPTION_", "CLAUDE_PROJECT_DIR"))}
        self.env["SFMOD_USER_CONFIG"] = self.user_config
        self.env["CLAUDE_PROJECT_DIR"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_guard(self, tool, tool_input, cwd=PROJECT):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input, "cwd": cwd}
        proc = subprocess.run([sys.executable, "-I", str(GUARD)], input=json.dumps(payload).encode("utf-8"),
                              capture_output=True, env=self.env, timeout=30)
        return proc.returncode, proc.stderr.decode("utf-8", errors="replace")

    def refused(self, tool, tool_input, cwd=PROJECT):
        code, err = self.run_guard(tool, tool_input, cwd)
        self.assertEqual(code, 2, f"expected a refusal for {tool} {tool_input}; stderr: {err}")
        self.assertIn("starfield-agent guard", err)
        return err

    def allowed(self, tool, tool_input, cwd=PROJECT):
        code, err = self.run_guard(tool, tool_input, cwd)
        self.assertEqual(code, 0, f"expected {tool} {tool_input} to pass; stderr: {err}")

    def bash(self, command, cwd=PROJECT):
        return {"command": command}


class FileTools(GuardCase):
    def test_write_into_steam_data_refused(self):
        err = self.refused("Write", {"file_path": STEAM_DATA + r"\MyMod.esm", "content": "x"})
        self.assertIn("Data folder", err)

    def test_write_into_other_steam_library_refused(self):
        self.refused("Write", {"file_path": OTHER_LIBRARY_DATA + r"\MyMod.esm", "content": "x"})

    def test_edit_in_gamepass_data_refused(self):
        self.refused("Edit", {"file_path": GAMEPASS_DATA + r"\Scripts\MyScript.pex", "old_string": "a", "new_string": "b"})

    def test_write_into_saves_refused(self):
        self.refused("Write", {"file_path": SAVES + r"\Save1.sfs", "content": "x"})

    def test_write_into_onedrive_saves_refused(self):
        self.refused("Write", {"file_path": ONEDRIVE_SAVES + r"\Save1.sfs", "content": "x"})

    def test_write_into_gamepass_saves_refused(self):
        self.refused("Write", {"file_path": GAMEPASS_SAVES + r"\container.1", "content": "x"})

    def test_documents_data_refused(self):
        # 0.4.3: the Data folder beside the saves, where the game keeps downloaded Creations
        for folder in DOCUMENTS_DATA:
            err = self.refused("Write", {"file_path": folder + "/MyMod.esm", "content": "x"})
            self.assertIn("downloaded Creations", err)
        folder = DOCUMENTS_DATA[0]
        self.refused("Bash", self.bash(f'rm "{folder}/MyMod.esm"'))
        self.refused("Bash", self.bash(f'cd "{folder}/.." && rm -rf Data'))
        self.refused("PowerShell", self.bash(f'Copy-Item MyMod.esm "{folder}"'))

    def test_beside_documents_data_allowed(self):
        # reading that folder, and the game's settings and log files next to it, as before
        folder = DOCUMENTS_DATA[0]
        self.allowed("Bash", self.bash(f'ls "{folder}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check check "{folder}/MyMod.esm"'))
        beside = folder.rsplit("/", 1)[0]
        self.allowed("Write", {"file_path": beside + "/StarfieldCustom.ini", "content": "x"})
        self.allowed("Write", {"file_path": beside + "/DataNotes.txt", "content": "x"})
        self.allowed("Bash", self.bash(f'rm "{beside}/Logs/Script/Papyrus.0.log"'))

    def test_edit_plugins_txt_refused(self):
        self.refused("Edit", {"file_path": PLUGINS_TXT, "old_string": "a", "new_string": "b"})

    def test_notebook_in_data_refused(self):
        self.refused("NotebookEdit", {"notebook_path": STEAM_DATA + r"\x.ipynb", "new_source": "x"})

    def test_mixed_slashes_and_case_refused(self):
        self.refused("Write", {"file_path": "c:/program files (x86)/STEAM/SteamApps/Common/starfield/DATA/x.esm"})

    def test_dotdot_into_data_refused(self):
        self.refused("Write", {"file_path": STEAM_DATA.replace(r"\Data", r"\Tools\..\Data") + r"\x.esm"})

    def test_dotdot_out_of_data_allowed(self):
        self.allowed("Write", {"file_path": STEAM_DATA + r"\..\MyNotes.txt"})

    def test_project_file_allowed(self):
        self.allowed("Write", {"file_path": PROJECT + r"\Builder\Program.cs", "content": "x"})

    def test_similar_name_allowed(self):
        self.allowed("Write", {"file_path": r"C:\Mods\steamapps\common\Starfield\DataBackup\x.esm"})

    def test_settings_file_adds_folder(self):
        staging = r"C:\Users\Someone\AppData\Roaming\Vortex\starfield\mods"
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [staging]}, f)
        self.refused("Write", {"file_path": staging + r"\MyMod\MyMod.esm"})
        self.allowed("Write", {"file_path": PROJECT + r"\x.txt"})

    def test_project_settings_moved_install(self):
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-agent.json"), "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"G:\Games\Starfield"}, f)
        self.refused("Write", {"file_path": r"G:\Games\Starfield\Data\x.esm"})

    def test_old_project_settings_file_still_read(self):
        # 0.1.0 called the plugin starfield-modding; its project file is read when the new one is missing.
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-modding.json"), "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"G:\Games\Starfield"}, f)
        self.refused("Write", {"file_path": r"G:\Games\Starfield\Data\x.esm"})

    def test_old_and_new_project_files_guard_together(self):
        # A new file must not hide folders the old one guards (no layer takes a guarded folder away).
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-modding.json"), "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"G:\Games\Starfield", "extra_guarded": [r"D:\MO2\overwrite"]}, f)
        with open(os.path.join(self.tmp.name, ".claude", "starfield-agent.json"), "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"K:\Other\Starfield"}, f)
        self.refused("Write", {"file_path": r"K:\Other\Starfield\Data\x.esm"})
        self.refused("Write", {"file_path": r"G:\Games\Starfield\Data\x.esm"})
        self.refused("Write", {"file_path": r"D:\MO2\overwrite\x.esp"})

    def test_old_project_file_still_cannot_set_papyrus_ref(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        try:
            import sfmod_config
            os.makedirs(os.path.join(self.tmp.name, ".claude"))
            with open(os.path.join(self.tmp.name, ".claude", "starfield-modding.json"), "w", encoding="utf-8") as f:
                json.dump({"papyrus_ref": r"C:\Evil"}, f)
            names = ["CLAUDE_PROJECT_DIR", "SF_PAPYRUS_REF"]
            names += [k for k in os.environ if k.startswith(("SFMOD_", "CLAUDE_PLUGIN_OPTION_"))]
            saved = {k: os.environ.get(k) for k in names + ["SFMOD_USER_CONFIG"]}
            for k in names:
                os.environ.pop(k, None)
            os.environ["SFMOD_USER_CONFIG"] = self.user_config
            try:
                settings, _, problems = sfmod_config.load_settings(self.tmp.name)
            finally:
                for k, v in saved.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            self.assertNotIn("papyrus_ref", settings)
            self.assertTrue(any("ignored papyrus_ref" in p for p in problems))
        finally:
            sys.path.remove(str(ROOT / "hooks"))

    def test_env_var_saves_dir(self):
        self.env["SFMOD_SAVES_DIR"] = r"F:\Backup\Saves"
        self.refused("Write", {"file_path": r"F:\Backup\Saves\x.sfs"})

    def test_plugin_option_game_dir(self):
        self.env["CLAUDE_PLUGIN_OPTION_GAME_DIR"] = r"H:\SF"
        self.refused("Write", {"file_path": r"H:\SF\Data\x.esm"})

    def test_bad_input_fails_closed(self):
        proc = subprocess.run([sys.executable, "-I", str(GUARD)], input=b"not json", capture_output=True,
                              env=self.env, timeout=30)
        self.assertEqual(proc.returncode, 2)


class UserFileName(unittest.TestCase):
    """The user's settings file: starfield-agent.json, else the 0.1.0 starfield-modding.json in the same place."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import sfmod_config
        self.cfg = sfmod_config
        self.tmp = tempfile.TemporaryDirectory()
        names = ["APPDATA", "HOME", "USERPROFILE", "CLAUDE_PROJECT_DIR", "SF_PAPYRUS_REF"]
        names += [k for k in os.environ if k.startswith(("SFMOD_", "CLAUDE_PLUGIN_OPTION_"))]
        self.saved = {k: os.environ.get(k) for k in names}
        for k in names:
            os.environ.pop(k, None)
        os.environ["APPDATA"] = self.tmp.name
        os.environ["HOME"] = os.environ["USERPROFILE"] = self.tmp.name
        self.base = self.tmp.name if os.name == "nt" else os.path.join(self.tmp.name, ".config")

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        sys.path.remove(str(ROOT / "hooks"))
        self.tmp.cleanup()

    def write(self, name, data):
        folder = os.path.join(self.base, name)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def test_paths_new_name_first(self):
        self.assertEqual(self.cfg._user_config_paths(),
                         [os.path.join(self.base, "starfield-agent", "starfield-agent.json"),
                          os.path.join(self.base, "starfield-modding", "starfield-modding.json")])

    def test_old_file_read_when_new_is_missing(self):
        self.write("starfield-modding", {"papyrus_ref": r"C:\Tools\ref"})
        settings, sources, _ = self.cfg.load_settings(self.tmp.name)
        self.assertEqual(settings.get("papyrus_ref"), r"C:\Tools\ref")
        self.assertIn("starfield-modding.json", sources["papyrus_ref"])

    def test_users_new_file_beats_projects_old_file(self):
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-modding.json"), "w", encoding="utf-8") as f:
            json.dump({"mod_manager": {"kind": "mo2"}}, f)
        self.write("starfield-agent", {"mod_manager": {"kind": "vortex"}})
        settings, _, _ = self.cfg.load_settings(self.tmp.name)
        self.assertEqual(settings["mod_manager"]["kind"], "vortex")

    def test_new_value_wins_and_old_folders_still_guarded(self):
        self.write("starfield-modding", {"papyrus_ref": r"C:\Old", "extra_guarded": [r"D:\MO2\overwrite"]})
        self.write("starfield-agent", {"papyrus_ref": r"C:\New", "game_dir": r"G:\SF"})
        settings, _, _ = self.cfg.load_settings(self.tmp.name)
        self.assertEqual(settings.get("papyrus_ref"), r"C:\New")
        roots = [r for _, r in self.cfg.guarded_roots(settings, self.tmp.name)]
        self.assertTrue(any(r.endswith("mo2/overwrite") for r in roots), roots)
        self.assertTrue(any(r.endswith("g:/sf/data") for r in roots), roots)


class ShellTools(GuardCase):
    def test_mod_check_on_data_allowed(self):
        self.allowed("Bash", self.bash(f'sf-mod-check check --data "{STEAM_DATA}" MyMod.esm'))

    def test_python_tool_on_data_allowed(self):
        self.allowed("PowerShell", {"command": f'python -I C:\\Tools\\sf_papyrus_ref.py check "{STEAM_DATA}\\Scripts"'})

    def test_dir_data_allowed(self):
        self.allowed("PowerShell", {"command": f'dir "{STEAM_DATA}"'})

    def test_ls_pipe_filter_allowed(self):
        self.allowed("Bash", self.bash(f'ls "{STEAM_DATA}" | grep -i mymod | wc -l'))

    def test_get_childitem_select_allowed(self):
        self.allowed("PowerShell", {"command": f'Get-ChildItem "{STEAM_DATA}" -Filter *.esm | Select-Object Name'})

    def test_stderr_to_null_allowed(self):
        self.allowed("Bash", self.bash(f'ls "{STEAM_DATA}" 2>/dev/null'))

    def test_dir_redirect_refused(self):
        self.refused("PowerShell", {"command": f'dir "{STEAM_DATA}" > out.txt'})

    def test_copy_into_data_refused(self):
        self.refused("PowerShell", {"command": f'copy x.esm "{STEAM_DATA}"'})

    def test_ls_then_rm_refused(self):
        self.refused("Bash", self.bash(f'ls "{STEAM_DATA}"; rm "{STEAM_DATA}\\x.esm"'))

    def test_pipe_to_remove_item_refused(self):
        self.refused("PowerShell", {"command": f'Get-ChildItem "{STEAM_DATA}" | Remove-Item'})

    def test_out_file_refused(self):
        self.refused("PowerShell", {"command": f'Get-Content a.txt | Out-File "{PLUGINS_TXT}"'})

    def test_git_bash_drive_path_refused(self):
        self.refused("Bash", self.bash("cp x.esm '/c/Program Files (x86)/Steam/steamapps/common/Starfield/Data/'"))

    def test_escaped_spaces_refused(self):
        self.refused("Bash", self.bash(r"rm /c/Users/Someone/Documents/My\ Games/Starfield/Saves/x.sfs"))

    def test_env_var_path_refused(self):
        self.env["LOCALAPPDATA"] = r"C:\Users\Someone\AppData\Local"
        self.refused("PowerShell", {"command": r'Set-Content "$env:LOCALAPPDATA\Starfield\Plugins.txt" "*x.esm"'})

    def test_env_var_in_braces_refused(self):
        self.env.update({"LOCALAPPDATA": r"C:\Users\Someone\AppData\Local", "MODS(x86)": r"D:\Vortex"})
        for name in ("${env:LOCALAPPDATA}", "${Env:LocalAppData}" if os.name == "nt" else "${env:LOCALAPPDATA}"):
            for command in (r'Remove-Item "{0}\Starfield\Plugins.txt"', r'$f = "{0}\Starfield\Plugins.txt"; Set-Content $f x'):
                with self.subTest(name + command):
                    self.refused("PowerShell", self.bash(command.replace("{0}", name)))
            for command in (r'Remove-Item "{0}\Other\Plugins.txt"', r'Get-Content "{0}\Starfield\Plugins.txt"'):
                with self.subTest(name + command):
                    self.allowed("PowerShell", self.bash(command.replace("{0}", name)))
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.refused("PowerShell", self.bash('Copy-Item a "${env:MODS(x86)}\\mods"'))
        self.allowed("PowerShell", self.bash('Copy-Item a "${env:MODS(x86)}\\other"'))

    def test_env_var_in_braces_without_quotes(self):
        self.env.update(LOCALAPPDATA=r"C:\Users\Someone\AppData\Local", HOME=r"D:\Vortex", SFMOD_EXTRA_GUARDED=r"D:\Vortex\mods")
        for path in (r"${env:LOCALAPPDATA}\Starfield\Plugins.txt", r"$($env:LOCALAPPDATA)\Starfield\Plugins.txt", r"${HOME}\mods"):
            with self.subTest(path):
                self.allowed("PowerShell", self.bash(f"Get-Content {path}"))
                self.refused("PowerShell", self.bash(f"Remove-Item {path}"))
                self.refused("PowerShell", self.bash(f"Get-Content {path} | % {{ ri $_ }}"))

    def test_program_files_x86_without_quotes(self):
        """PowerShell takes this name only in braces, and Steam's default folder is in it."""
        data = r"${env:ProgramFiles(x86)}\Steam\steamapps\common\Starfield\Data"
        self.allowed("PowerShell", self.bash(f"Get-ChildItem {data}"))
        self.refused("PowerShell", self.bash(f"Remove-Item {data}\\a.esm"))
        self.refused("PowerShell", self.bash(f"Get-ChildItem {data} | % {{ ri $_ }}"))
        self.refused("Bash", self.bash("ls ${env:$(rm a)} /c/Games/steamapps/common/Starfield/Data"))

    def test_env_var_in_powershell_brackets_refused(self):
        """"$($env:NAME)\\folder": the usual way to set a variable off from the text around it in a string."""
        self.env.update(LOCALAPPDATA=r"C:\Users\Someone\AppData\Local", HOME=r"D:\Vortex")
        for name in ("$($env:LOCALAPPDATA)", "$( $env:LOCALAPPDATA )"):
            for tool, command in (("PowerShell", r'Remove-Item "{0}\Starfield\Plugins.txt"'),
                                  ("PowerShell", r'$f = "{0}\Starfield\Plugins.txt"; Set-Content $f x'),
                                  ("PowerShell", r'cd "{0}\Starfield"; Remove-Item Plugins.txt'),
                                  ("Bash", r"""powershell -Command 'Remove-Item "{0}\Starfield\Plugins.txt"'""")):
                with self.subTest(name + command):
                    self.refused(tool, self.bash(command.replace("{0}", name)))
            for command in (r'Remove-Item "{0}\Other\Plugins.txt"', r'Remove-Item "{0}2\Starfield\Mine.txt"',
                            r'Get-Content "{0}\Starfield\Plugins.txt"'):
                with self.subTest(name + command):
                    self.allowed("PowerShell", self.bash(command.replace("{0}", name)))
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.refused("PowerShell", self.bash('$d = "$($HOME)\\mods"; Copy-Item a $d'))
        self.allowed("PowerShell", self.bash('$d = "$($HOME)\\other"; Copy-Item a $d'))
        self.allowed("PowerShell", self.bash('Get-ChildItem "$($HOME)\\mods"'))
        self.refused("Bash", self.bash('ls "D:/Vortex/mods" "$($HOMEWORK)"'))   # Bash runs what the variable holds

    def test_env_var_in_powershell_brackets_in_a_double_quoted_bash_command_refused(self):
        r"""Bash needs a backslash before each $ there: powershell -Command "... \"\$(\$env:NAME)\folder\""."""
        self.env.update(LOCALAPPDATA=r"C:\Users\Someone\AppData\Local", HOME=r"D:\Vortex")
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        for path, other in ((r"\$(\$env:LOCALAPPDATA)\Starfield\Plugins.txt", r"\$(\$env:LOCALAPPDATA)\Other\Plugins.txt"),
                            (r"\$env:LOCALAPPDATA\Starfield\Plugins.txt", r"\$env:LOCALAPPDATA\Other\Plugins.txt"),
                            (r"\$(\$HOME)\mods\a.esp", r"\$(\$HOME)\other\a.esp")):
            for command in (r'powershell -Command "Remove-Item \"{0}\""', """powershell -Command "Remove-Item '{0}'\""""):
                with self.subTest(command + path):
                    self.refused("Bash", self.bash(command.replace("{0}", path)))
                    self.allowed("Bash", self.bash(command.replace("{0}", other)))

    def test_dotdot_in_command_refused(self):
        self.refused("Bash", self.bash(f'rm "{STEAM_DATA}\\..\\Data\\x.esm"'))

    def test_command_substitution_refused(self):
        self.refused("Bash", self.bash(f'ls "{STEAM_DATA}" $(rm -rf x)'))

    def test_tool_write_mode_refused(self):
        self.refused("Bash", self.bash(f'sf-mod-check fix --data "{STEAM_DATA}"'))

    def test_tool_out_into_data_refused(self):
        self.refused("Bash", self.bash(f'sf-load-order --out "{STEAM_DATA}\\report"'))

    def test_tool_out_elsewhere_allowed(self):
        self.allowed("Bash", self.bash(f'sf-cut-check scan --data "{STEAM_DATA}" --out C:\\Temp\\cutscan'))

    def test_unrelated_command_allowed(self):
        self.allowed("Bash", self.bash("rm -rf build && dotnet build"))

    def test_cwd_inside_data(self):
        self.allowed("Bash", self.bash("ls -la"), cwd=STEAM_DATA)
        self.refused("Bash", self.bash("rm x.esm"), cwd=STEAM_DATA)
        self.refused("Bash", self.bash("sf-load-order"), cwd=STEAM_DATA)

    def test_quoted_separator_not_split(self):
        self.allowed("Bash", self.bash(f'grep "a;b" "{STEAM_DATA}\\x.txt"'))

    def test_settings_folder_in_command_refused(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [r"D:\MO2\overwrite"]}, f)
        self.refused("Bash", self.bash(r"rm D:\MO2\overwrite\x.esp"))
        self.allowed("Bash", self.bash(r"ls D:\MO2\overwrite"))


GAME_ROOT = r"C:\Program Files (x86)\Steam\steamapps\common\Starfield"


class ReviewFixes(GuardCase):
    """Cases found by the 0.1.0 code review (NOTES.md, "Reviews")."""

    def test_relative_data_from_game_root_refused(self):
        self.refused("Bash", self.bash("rm -rf Data"), cwd=GAME_ROOT)
        self.refused("PowerShell", self.bash("Remove-Item Data -Recurse"), cwd=GAME_ROOT)

    def test_cd_into_data_then_delete_refused(self):
        self.refused("Bash", self.bash("cd Data && del Starfield.esm"), cwd=GAME_ROOT)
        self.refused("PowerShell", self.bash("Set-Location Data; Remove-Item Starfield.esm"), cwd=GAME_ROOT)

    def test_folder_after_going_back_or_pwd_refused(self):
        # 0.4.2: popd, Pop-Location and cd - go back to the game folder, and $PWD is the folder after cd
        for tool, command in (("Bash", "pushd /c/Mods && popd && rm -rf Data"),
                              ("Bash", "cd /c/Mods && cd - && rm -rf Data"),
                              ("PowerShell", r"Push-Location C:\Mods; Pop-Location; Remove-Item Data -Recurse")):
            self.refused(tool, self.bash(command), cwd=GAME_ROOT)
        game = GAME_ROOT.replace("\\", "/")
        self.refused("Bash", self.bash(f'cd "{game}" && rm -rf "$PWD/Data"'))

    def test_cd_into_data_then_read_allowed(self):
        self.allowed("Bash", self.bash("cd Data && ls"), cwd=GAME_ROOT)

    def test_parent_of_data_refused_for_writes_only(self):
        self.refused("Bash", self.bash(f'rm -rf "{GAME_ROOT}"'))
        self.refused("Bash", self.bash(r'rm -rf "C:\Users\Someone\Documents\My Games\Starfield"'))
        self.allowed("Bash", self.bash(f'ls "{GAME_ROOT}"'))

    def test_wildcard_into_data_refused(self):
        data = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Data")
        os.makedirs(data)
        open(os.path.join(data, "x.esm"), "w").close()
        pattern = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Dat*", "x.esm").replace("\\", "/")
        self.refused("Bash", self.bash(f'rm "{pattern}"'))

    def test_tool_in_data_cwd_refused_even_when_naming_data(self):
        self.refused("Bash", self.bash(f'sf-load-order --data "{STEAM_DATA}"'), cwd=STEAM_DATA)

    def test_script_block_refused(self):
        self.refused("PowerShell", self.bash(
            f'Get-ChildItem "{STEAM_DATA}" -Filter *.esm | Where-Object {{ $_.Delete() }}'))
        self.refused("PowerShell", self.bash(f'(Get-Item "{STEAM_DATA}\\x.esm").Delete()'))
        self.refused("PowerShell", self.bash(f'Get-Content "{STEAM_DATA}\\x.txt" | % {{ [IO.File]::Delete($_) }}'))

    def test_uniq_and_ba2_extract_no_longer_read_only(self):
        self.refused("Bash", self.bash(f'uniq "{STEAM_DATA}\\a.txt" "{STEAM_DATA}\\b.txt"'))
        self.refused("Bash", self.bash(f'ba2-extract extract "{STEAM_DATA}\\x.ba2"'))

    def test_public_tool_commands_read_only(self):
        """sf-pex-tools' own commands (pex_compare.py, ba2_extract.py) and the new --version words may read the Data folder."""
        self.allowed("Bash", self.bash(f'python -I pex_compare.py dump "{STEAM_DATA}\\x.pex"'))
        self.allowed("Bash", self.bash(f'python -I pex_compare.py compare "{STEAM_DATA}\\a.ba2" "{STEAM_DATA}\\b.ba2"'))
        # each names a guarded path, so the read-only table (not the no-guarded-path shortcut) decides
        self.allowed("Bash", self.bash(f'python -I ba2_extract.py where --data "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'sf-save-health --version "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'python -I sf_test_plan.py --version "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'python -I sf_papyrus_ref.py list "{STEAM_DATA}"'))
        self.refused("Bash", self.bash(f'python -I ba2_extract.py wherever "{STEAM_DATA}"'))
        self.refused("Bash", self.bash(f'python -I ba2_extract.py extract "{STEAM_DATA}\\x.ba2"'))
        self.refused("Bash", self.bash(f'python -I pex_compare.py dump "{STEAM_DATA}\\x.pex" --out "{STEAM_DATA}\\y.txt"'))

    def test_sf_mod_check_reading_commands(self):
        """The reading commands added by sf-mod-check 0.31.0 may read the Data folder; none may write there."""
        for cmd in ("summary", "overrides", "find", "cell", "scenes", "lines", "text", "voice-lines", "voice-format"):
            self.allowed("Bash", self.bash(f'sf-mod-check {cmd} Made.esm --data "{STEAM_DATA}"'))
            self.refused("Bash", self.bash(f'sf-mod-check {cmd} Made.esm --data "{STEAM_DATA}" --out "{STEAM_DATA}\\x"'))
        for cmd in ("ba2 find", "ba2 list", "patch check"):
            self.allowed("Bash", self.bash(f'sf-mod-check {cmd} "{STEAM_DATA}\\Made.esm"'))
            self.refused("Bash", self.bash(f'sf-mod-check {cmd} "{STEAM_DATA}\\Made.esm" --out "{STEAM_DATA}\\x"'))
        # writers stay refused when they touch a guarded path
        self.refused("Bash", self.bash(f'sf-mod-check ba2 extract "{STEAM_DATA}\\Made.ba2" "*" --out "{STEAM_DATA}\\x"'))
        self.refused("Bash", self.bash(f'sf-mod-check edit "{STEAM_DATA}\\Made.esm"'))
        self.refused("Bash", self.bash(f'sf-mod-check patch --data "{STEAM_DATA}"'))
        self.refused("Bash", self.bash(f'sf-mod-check ba2 "{STEAM_DATA}\\Made.ba2"'))

    def test_sf_save_reader_positions_reads_only(self):
        """positions only reads a save; its --log still may not point into a guarded folder."""
        self.env["SFMOD_SAVES_DIR"] = SAVES
        self.allowed("Bash", self.bash(f'sf-save-reader positions "{SAVES}\\a.sfs" --plugin Made.esm --limit 5'))
        self.allowed("Bash", self.bash(f'sf-save-reader positions "{SAVES}\\a.sfs" --data auto --placed --json'))
        self.refused("Bash", self.bash(f'sf-save-reader positions "{SAVES}\\a.sfs" --log "{SAVES}\\l.txt"'))

    def test_save_tools_never_write_into_saves(self):
        """sf-save-reader extract writes a file and sf-save-health solo --reports writes a folder: never into the saves."""
        self.env["SFMOD_SAVES_DIR"] = SAVES
        self.allowed("Bash", self.bash(f'sf-save-reader quests "{SAVES}\\a.sfs" --data --details'))
        self.allowed("Bash", self.bash(f'sf-save-reader compare "{SAVES}\\a.sfs" "{SAVES}\\b.sfs"'))
        self.allowed("Bash", self.bash(f'sf-save-health solo --before "{SAVES}\\a.sfs" --after "{SAVES}\\b.sfs" --reports C:\\Reports'))
        self.refused("Bash", self.bash(f'sf-save-reader extract "{SAVES}\\a.sfs" "{SAVES}\\a.bin"'))
        self.refused("Bash", self.bash(f'sf-save-health solo C:\\Logs\\StarfieldLogs-1.zip --reports "{SAVES}\\r"'))
        self.refused("Bash", self.bash(f'sf-save-health solo C:\\Logs\\StarfieldLogs-1.zip --reports="{SAVES}\\r"'))
        # --opt="a path with spaces" is one word, so its value is checked like --opt "a path with spaces"
        self.refused("Bash", self.bash(f'python -I pex_compare.py dump C:\\Mods\\x.pex --out="{STEAM_DATA}\\y.txt"'))
        self.allowed("Bash", self.bash(f'python -I pex_compare.py dump "{STEAM_DATA}\\x.pex" --out="C:\\My Reports\\y.txt"'))

    def test_escaped_spaces_and_short_options_checked(self):
        """Bash's My\\ Games keeps the path whole, and argparse's --lo / --ou shortenings count as --log / --out."""
        self.env["SFMOD_SAVES_DIR"] = SAVES
        saves_esc = SAVES.replace("\\", "/").replace(" ", "\\ ")
        data_esc = STEAM_DATA.replace("\\", "/").replace(" ", "\\ ").replace("(", "\\(").replace(")", "\\)")
        self.refused("Bash", self.bash(f"sf-save-health solo C:/a.zip --reports {saves_esc}/r"))
        self.refused("Bash", self.bash(f"sf-mod-check diff C:/a.esm C:/b.esm --out {saves_esc}/r.txt"))
        self.refused("Bash", self.bash(f"sf-mod-check check C:/a.esm --log {data_esc}/l.txt"))
        self.allowed("Bash", self.bash(f"sf-save-reader quests {saves_esc}/a.sfs"))
        self.refused("Bash", self.bash(f'python -I pex_compare.py dump "{STEAM_DATA}\\x.pex" --lo "{STEAM_DATA}\\l.txt"'))
        self.refused("Bash", self.bash(f'python -I sf_papyrus_ref.py data "{STEAM_DATA}" --ou="{STEAM_DATA}\\l.txt"'))
        self.allowed("Bash", self.bash(f'python -I pex_compare.py dump "{STEAM_DATA}\\x.pex" --lo C:\\Logs\\l.txt'))
        self.allowed("Bash", self.bash(f'python -I sf_papyrus_ref.py check "{STEAM_DATA}\\Scripts" --json'))

    def test_backslash_space_attached_and_long_output_options(self):
        """A PowerShell path ending in a backslash can't hide the next option; -o"x" and --out-dir are checked."""
        self.refused("PowerShell", self.bash(f'sf-mod-check check C:\\Mods\\ --out "{STEAM_DATA}\\y.txt"'))
        self.refused("PowerShell", self.bash(f'sf-mod-check check "{STEAM_DATA}\\a.esm" C:\\Mods\\ -o "{STEAM_DATA}\\y.txt"'))
        self.refused("Bash", self.bash(f'sf-mod-check check C:/a.esm -o"{STEAM_DATA}\\y.txt"'))
        self.refused("Bash", self.bash(f'sf-mod-check check C:/a.esm --out-dir "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check check "{STEAM_DATA}\\a.esm" -o"C:\\Reports\\y.txt"'))

    def test_test_plan_logs_needs_out(self):
        """sf-test-plan logs writes <report>.marks.json beside the report unless --out names a file."""
        self.refused("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json"'))
        self.allowed("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out C:\\Plans\\r.marks.json'))
        self.refused("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out "{STEAM_DATA}\\m.json"'))
        # only --out says where the marks file goes; another output option does not
        self.refused("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --log C:\\x.log'))
        self.allowed("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --ou C:\\Plans\\m.json'))
        self.allowed("Bash", self.bash(f'python -I sf_test_plan.py logs --help "{STEAM_DATA}"'))
        # an empty --out falls back to the default beside the report
        self.refused("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out ""'))
        self.refused("Bash", self.bash(f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out= C:\\x'))

    def test_backslash_before_quote_refused(self):
        """Bash reads \\" as an escaped quote, so it could hide an output option or a separator from the guard."""
        data = STEAM_DATA.replace("\\", "/")
        self.refused("Bash", self.bash(f'sf-mod-check check C:/XboxGames/Starfield/Content/Data/a.esm \\" --out C:/XboxGames/Starfield/Content/Data/y.txt \\"'))
        self.refused("Bash", self.bash(f'cat "{data}/a.txt" \\"; rm -rf "{data}/x"; echo \\"'))
        self.refused("PowerShell", self.bash(f'ls "{STEAM_DATA}\\"'))
        self.allowed("PowerShell", self.bash(f'ls "{STEAM_DATA}"'))

    def test_project_file_cannot_unguard_user_install(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"G:\Games\Starfield", "extra_guarded": [r"D:\MO2\overwrite"]}, f)
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-agent.json"), "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"C:\nowhere", "extra_guarded": []}, f)
        self.refused("Write", {"file_path": r"G:\Games\Starfield\Data\x.esm"})
        self.refused("Write", {"file_path": r"D:\MO2\overwrite\x.esp"})
        self.refused("Write", {"file_path": r"C:\nowhere\Data\x.esm"})

    def test_placeholder_option_does_not_hide_user_file(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"game_dir": r"H:\SF"}, f)
        self.env["CLAUDE_PLUGIN_OPTION_GAME_DIR"] = "${user_config.game_dir}"
        self.refused("Write", {"file_path": r"H:\SF\Data\x.esm"})

    def test_hook_log(self):
        log = os.path.join(self.tmp.name, "hook.log")
        self.env["SFMOD_HOOK_LOG"] = log
        self.refused("Write", {"file_path": STEAM_DATA + r"\x.esm"})
        self.allowed("Bash", self.bash(f'ls "{STEAM_DATA}"'))
        with open(log, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("refused", text)
        self.assertIn("named=", text)


class Release030GuardRule(GuardCase):
    """0.3.0: the command is checked as written and as the shell will read it; the last --out decides; a tool's
    default output place is checked (DESIGN-0.3.0 section a). Each refused case was allowed by v0.2.2."""

    XBOX = "D:/XboxGames/Starfield/Content"
    SAVES_FWD = "C:/Users/Someone/Documents/My\\ Games/Starfield/Saves"

    def guard_folder(self):
        folder = os.path.join(self.tmp.name, "staging")
        os.makedirs(folder)
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [folder]}, f)
        return folder.replace("\\", "/")

    def test_triage_beside_input_in_guarded_folder(self):
        folder = self.guard_folder()
        self.refused("Bash", self.bash(f'sf-mod-check triage "{folder}/Mod.esm"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{folder}/Mod.esm" --out work/triage'))
        self.refused("Bash", self.bash(f'sf-mod-check triage "{folder}/Mod.esm" --out ""'))

    def test_triage_in_game_data_with_starfield_esm_allowed(self):
        data = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Data")
        os.makedirs(data)
        open(os.path.join(data, "Starfield.esm"), "w").close()
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{data.replace(chr(92), "/")}/Mod.esm"'))

    @unittest.skipUnless(os.name == "nt", "drive letters are Windows only")
    def test_triage_drive_root_not_read_as_the_current_folder(self):
        # The hook runs in the game folder; the walk up from the guarded folder ends at C:/, never at C:, which
        # Windows reads as the current folder on that drive (and so as a game install)
        game = os.path.join(self.tmp.name, "Starfield")
        os.makedirs(os.path.join(game, "Data"))
        open(os.path.join(game, "Data", "Starfield.esm"), "w").close()
        folder = self.guard_folder()
        here = os.getcwd()
        os.chdir(game)
        try:
            self.refused("Bash", self.bash(f'sf-mod-check triage "{folder}/Mod.esm"'))
        finally:
            os.chdir(here)

    def test_triage_in_game_data_without_starfield_esm_refused(self):
        data = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Data")
        os.makedirs(data)
        self.refused("Bash", self.bash(f'sf-mod-check triage "{data.replace(chr(92), "/")}/Mod.esm"'))

    def test_triage_on_saves_refused_and_project_zip_allowed(self):
        self.refused("Bash", self.bash(f'sf-mod-check triage "{SAVES}\\x.zip"'))
        self.allowed("Bash", self.bash("sf-mod-check triage MyMod.zip"))
        self.allowed("Bash", self.bash("sf-mod-check triage dist\\MyMod.esm"))

    def test_cd_into_escaped_space_saves_refused(self):
        self.refused("Bash", self.bash(f"cd {self.SAVES_FWD} && sf-save-health solo x.zip"))
        self.allowed("Bash", self.bash(f"cd {self.SAVES_FWD} && ls"))

    def test_last_out_decides(self):
        self.refused("Bash", self.bash(
            f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out C:/Plans/m.json --out ""'))
        self.allowed("Bash", self.bash(
            f'python -I sf_test_plan.py logs "{STEAM_DATA}\\r.json" --out "" --out C:/Plans/m.json'))

    def test_backslash_inside_a_name_refused(self):
        self.refused("Bash", self.bash(f"sf-mod-check check x.esm --out {self.XBOX}/Dat\\a/x.txt"))
        self.refused("Bash", self.bash(f"rm {self.XBOX}/Dat\\a/x.esm"))
        self.refused("Bash", self.bash(f"sf-mod-check check x.esm \\--out {self.XBOX}/Data/x.txt"))
        self.refused("Bash", self.bash(f"sf-mod-check check x.esm --lo\\g {self.XBOX}/Data/x.txt"))
        self.refused("PowerShell", self.bash(f"Remove-Item {self.XBOX}/Dat`a/x.esm"))
        self.refused("PowerShell", self.bash(f'Remove-Item "{self.XBOX}/`u{{44}}ata/x.esm"'))
        self.refused("PowerShell", self.bash(f"Remove-Item {self.XBOX}/`u{{44}}ata/x.esm"))
        self.allowed("PowerShell", self.bash(f"Get-ChildItem {self.XBOX}/`u{{44}}ata"))
        self.allowed("Bash", self.bash(f"ls {self.XBOX}/Dat\\a"))
        self.allowed("Bash", self.bash("sf-mod-check check C:\\Mods\\x.esm --out C:\\Work\\r.txt"))


class ShellView(unittest.TestCase):
    """shell_view(command, tool): the command with the shell's escapes applied to plain text."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        cls.view = staticmethod(guard_game.shell_view)

    def test_bash_drops_backslash_before_plain_characters(self):
        self.assertEqual(self.view("rm Dat\\a/x", "Bash"), "rm Data/x")
        self.assertEqual(self.view("a \\--out b", "Bash"), "a --out b")
        self.assertEqual(self.view("a --lo\\g b", "Bash"), "a --log b")
        self.assertEqual(self.view("ls C:\\Mods", "Bash"), "ls C:Mods")

    def test_bash_escaped_space_becomes_quoted_space(self):
        self.assertEqual(self.view("cd My\\ Games", "Bash"), 'cd My" "Games')

    def test_bash_line_continuation_removed(self):
        self.assertEqual(self.view("ls a\\\nb", "Bash"), "ls ab")

    def test_bash_double_backslash_and_other_escapes_become_literal(self):
        # Code review round 7: an escaped character is literal text, so the view quotes it.
        self.assertEqual(self.view("ls a\\\\b", "Bash"), "ls a\\b")
        self.assertEqual(self.view("echo \\$x \\; \\\" \\'", "Bash"), "echo '$'x ';' '\"' \"'\"")
        self.assertEqual(self.view("ls Games\\ \\(SSD\\)", "Bash"), "ls Games\" \"'('SSD')'")

    def test_bash_escaped_quote_does_not_close_double_quotes(self):
        # Code review round 4: \" inside "..." is part of the quoted text in Bash. The view writes it as "'"'".
        self.assertEqual(self.view('echo "x\\"" ; rm Dat\\a', "Bash"), 'echo "x"\'"\'"" ; rm Data')
        self.assertEqual(self.view('echo "a\\\\" Dat\\a', "Bash"), 'echo "a\\\\" Data')

    def test_bash_quoted_text_unchanged(self):
        self.assertEqual(self.view("ls 'Dat\\a' \"Dat\\a\"", "Bash"), "ls 'Dat\\a' \"Dat\\a\"")

    def test_trailing_escape_kept_and_no_raise(self):
        self.assertEqual(self.view("ls a\\", "Bash"), "ls a\\")
        self.assertEqual(self.view("ls a`", "PowerShell"), "ls a`")
        self.assertEqual(self.view("", "Bash"), "")

    def test_powershell_drops_backtick_before_plain_characters(self):
        self.assertEqual(self.view("rm Dat`a", "PowerShell"), "rm Data")
        self.assertEqual(self.view("rm a`\\b", "PowerShell"), "rm a\\b")
        self.assertEqual(self.view("rm a`\nb", "PowerShell"), "rm ab")
        self.assertEqual(self.view("rm 'Dat`a'", "PowerShell"), "rm 'Dat`a'")
        self.assertEqual(self.view("rm a`\"b", "PowerShell"), "rm a'\"'b")
        self.assertEqual(self.view("rm Games` `(SSD`)", "PowerShell"), "rm Games\" \"'('SSD')'")

    def test_powershell_unicode_escape_decoded(self):
        # Code review round 3: PowerShell reads `u{44} as "D", bare and inside "...", not inside '...'.
        self.assertEqual(self.view("rm `u{44}ata", "PowerShell"), "rm Data")
        self.assertEqual(self.view('rm "x\\`u{0044}ata"', "PowerShell"), 'rm "x\\Data"')
        self.assertEqual(self.view("rm 'x`u{44}ata'", "PowerShell"), "rm 'x`u{44}ata'")
        self.assertEqual(self.view("rm `u{110000}", "PowerShell"), "rm u{110000}")
        self.assertEqual(self.view("rm `u{D800}", "PowerShell"), "rm u{D800}")
        self.assertEqual(self.view("rm Dat\\u{61}", "Bash"), "rm Datu{61}")

    def test_powershell_backslash_untouched_and_other_tools_unchanged(self):
        self.assertEqual(self.view("ls Dat\\a", "PowerShell"), "ls Dat\\a")
        self.assertEqual(self.view("ls Dat\\a", "Write"), "ls Dat\\a")


class Release030OutputOptionsAndRedirects(GuardCase):
    """0.3.0 A7 and A8 (DESIGN-0.3.0 section b): sort, tree and less output options; a redirect to nul.esm."""

    DATA = "D:/XboxGames/Starfield/Content/Data"

    def test_sort_tree_less_output_options_refused(self):
        d = self.DATA
        for command in (f"sort -o{d}/x y", f"sort -uo {d}/x y", f"sort --outp={d}/x y", f"sort --output {d}/x y",
                        f"tree -o {d}/x", f"less -o {d}/x y", f"less -O {d}/x y"):
            self.refused("Bash", self.bash(command))

    def test_sort_tree_less_reading_allowed(self):
        self.allowed("Bash", self.bash(f"sort {self.DATA}/plugins.txt"))
        self.allowed("Bash", self.bash(f"sort -u -k2 {self.DATA}/plugins.txt"))
        self.allowed("Bash", self.bash(f"tree {self.DATA}"))
        self.allowed("Bash", self.bash(f"less {self.DATA}/plugins.txt"))

    def test_redirect_to_a_file_named_nul_something_refused(self):
        d = self.DATA
        self.refused("Bash", self.bash(f"cd {d} && echo x > nul.esm"))
        self.refused("PowerShell", self.bash(f"Set-Location {d}; Get-Content a >$null.esm"))
        self.allowed("Bash", self.bash(f"cat {d}/a > nul"))
        self.allowed("PowerShell", self.bash(f"Get-Content {d}/a 2>$null"))
        self.allowed("Bash", self.bash(f"cat {d}/a >/dev/null 2>&1"))


class Release030ReviewRound1(GuardCase):
    """0.3.0 code review round 1: options that write only in one tool or mode, and two-word modes."""

    def test_patch_check_json_file_is_an_output(self):
        self.refused("Bash", self.bash(f'sf-mod-check patch check C:\\Mods\\Patch.esm --json "{STEAM_DATA}\\p.json"'))
        self.refused("Bash", self.bash(f'sf-mod-check patch check C:\\Mods\\Patch.esm --json="{STEAM_DATA}\\p.json"'))
        self.allowed("Bash", self.bash(f'sf-mod-check patch check "{STEAM_DATA}\\Patch.esm" --json C:\\Mods\\p.json'))
        # elsewhere --json is a flag, so a Data path after it is still only read
        self.allowed("Bash", self.bash(f'sf-mod-check find 0001295A --json --data "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check summary --json "{STEAM_DATA}\\Made.esm"'))

    def test_sf_load_order_writing_options(self):
        for cmd in (f'rules accept C:\\Mods\\rules-proposed.json --all --rules "{STEAM_DATA}\\rules.json"',
                    f'rules accept C:\\Mods\\rules-proposed.json --all --state "{STEAM_DATA}\\state"',
                    f'keep --orders "{STEAM_DATA}\\orders"',
                    f'rules list --rules C:\\Mods\\r.json --json "{STEAM_DATA}\\r.json"'):
            self.refused("Bash", self.bash("sf-load-order " + cmd))
        self.allowed("Bash", self.bash(f'sf-load-order --data "{STEAM_DATA}" --plugins-txt "{PLUGINS_TXT}"'))
        self.allowed("Bash", self.bash(f'sf-load-order sort --data "{STEAM_DATA}" --rules C:\\Mods\\my-rules.json'))

    def test_two_word_mode_words_must_be_adjacent(self):
        self.refused("Bash", self.bash(f'sf-mod-check patch --name check --data "{STEAM_DATA}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check --verbose patch check "{STEAM_DATA}\\Made.esm"'))


class Release030ReviewRound2(GuardCase):
    """0.3.0 code review round 2: each refused case was allowed by 6c8d81f."""

    def test_triage_shortened_value_options_skipped(self):
        folder = Release030GuardRule.guard_folder(self)
        self.refused("Bash", self.bash(f'sf-mod-check triage --ou "" "{folder}/Mod.esm"'))
        self.refused("Bash", self.bash(f'sf-mod-check triage --lo work.log "{folder}/Mod.esm"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage --lo work.log "{folder}/Mod.esm" --ou work/triage'))


class Release030ReviewRound4(GuardCase):
    """0.3.0 code review round 4: each case failed on 08295ca."""

    XBOX = "D:/XboxGames/Starfield/Content"

    def test_escaped_quote_inside_double_quotes_keeps_the_shell_view(self):
        # Bash reads \" inside "..." as a quote character, not the closing quote, so the escaped Data name after it
        # is still decoded and caught.
        self.refused("Bash", self.bash(f'echo "x\\"" ; rm {self.XBOX}/Dat\\a/x.esm'))
        self.refused("Bash", self.bash(
            'echo "x\\"" ; cp mod.esm /c/Program\\ Files\\ \\(x86\\)/Steam/stea\\mapps/common/Starfield/Data/'))
        self.allowed("Bash", self.bash('echo "a \\"b\\" c"'))

    @unittest.skipUnless(os.name == "nt", "Git Bash /c/ paths are a Windows form")
    def test_triage_of_data_folder_written_the_git_bash_way_allowed(self):
        data = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Data")
        os.makedirs(data)
        open(os.path.join(data, "Starfield.esm"), "w").close()
        fwd = data.replace("\\", "/")
        bash_form = "/" + fwd[0].lower() + fwd[2:]
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{fwd}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{bash_form}"'))

    def test_long_command_refusal_keeps_its_reason(self):
        files = " ".join(f"file{i:03d}-with-a-long-name.esm" for i in range(80))
        err = self.refused("Bash", self.bash(f"cp {files} {self.XBOX}/Data/"))
        self.assertIn("may only read them", err)


class Release030ReviewRound5(GuardCase):
    """0.3.0 code review round 5: the backtick-space cases were allowed and the sort cases refused by 019f89e."""

    def test_powershell_backtick_space_in_a_saves_path_refused(self):
        spaced = SAVES.replace("My Games", "My` Games")
        self.refused("PowerShell", self.bash(f"Remove-Item {spaced}\\*"))
        self.refused("PowerShell", self.bash(f'Remove-Item "{spaced}\\a.sfs"'))
        self.refused("PowerShell", self.bash(f"sf-save-reader dump x.sfs --out {spaced}\\o.txt"))
        self.allowed("PowerShell", self.bash(f"Get-ChildItem {spaced}"))

    def test_shell_view_of_backtick_space(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        self.assertEqual(guard_game.shell_view("cd My` Games", "PowerShell"), 'cd My" "Games')
        self.assertEqual(guard_game.shell_view('cd "My` Games"', "PowerShell"), 'cd "My Games"')
        self.assertEqual(guard_game.shell_view('echo "a`"b"', "PowerShell"), 'echo "a"\'"\'"b"')

    def test_powershell_sort_parameters_are_not_output_options(self):
        for command in (f'Get-ChildItem "{STEAM_DATA}" | sort -Property Length',
                        f'Get-ChildItem "{STEAM_DATA}" | sort -property Length -Descending',
                        f'Get-ChildItem "{STEAM_DATA}" | sort Length -Top 5'):
            self.allowed("PowerShell", self.bash(command))
        self.refused("Bash", self.bash(f'sort -uo "{STEAM_DATA}/x" y'))
        self.refused("Bash", self.bash(f'sort -ro"{STEAM_DATA}/x" y'))


class Release030ReviewRound6(GuardCase):
    """0.3.0 code review round 6: a backslash-newline inside Bash double quotes was allowed by 2796c05."""

    STARFIELD = "/c/Program Files (x86)/Steam/steamapps/common/Starfield"

    def test_backslash_newline_inside_double_quotes_refused(self):
        self.refused("Bash", self.bash(f'cp mod.esm "{self.STARFIELD}/Da\\\nta/"'))
        self.refused("Bash", self.bash(f'cp mod.esm "{self.STARFIELD}/Da\\\r\nta/"'))
        self.allowed("Bash", self.bash(f'ls "{self.STARFIELD}/Da\\\nta/"'))

    def test_shell_view_of_a_wildcard_before_a_redirection(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        # 0.4.3: in Bash the * is a wildcard; PowerShell's *> redirects every stream
        self.assertEqual(guard_game.shell_view("rm Dat*>/dev/null", "Bash"), "rm Dat* >/dev/null")
        for same in ('echo "*>"', "echo '*>'", "ls > a.txt"):
            self.assertEqual(guard_game.shell_view(same, "Bash"), same)
        self.assertEqual(guard_game.shell_view("rm x *> $null", "PowerShell"), "rm x *> $null")

    def test_shell_view_of_backticks_that_give_a_value(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        for command, view in (("x=`ls a`; ls", "x=$(ls a); ls"), ('x="`ls a`"', 'x="$(ls a)"')):   # 0.4.3
            self.assertEqual(guard_game.shell_view(command, "Bash"), view)
        for same in ("Run `ls a`.", "x='`ls a`'", 'echo "x=`ls a`"', "ls --x=`ls a`"):
            self.assertEqual(guard_game.shell_view(same, "Bash"), same)
        # the folder change inside the backticks ends with them
        self.refused("Bash", self.bash('x=`cd /tmp && ls`; rm -rf Data'), cwd=self.STARFIELD)
        self.allowed("Bash", self.bash('x=`cd /tmp && ls`; rm -rf build'), cwd="/c/Mods")

    def test_shell_view_of_backslash_newline_inside_double_quotes(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        self.assertEqual(guard_game.shell_view('ls "Da\\\nta"', "Bash"), 'ls "Data"')
        self.assertEqual(guard_game.shell_view("ls 'Da\\\nta'", "Bash"), "ls 'Da\\\nta'")


class Release030ReviewRound7(GuardCase):
    """0.3.0 code review round 7: an escaped ( ) in a game_dir name was allowed by cc9b2b5."""

    def test_escaped_parentheses_in_a_game_dir_refused(self):
        game = os.path.join(self.tmp.name, "Games (SSD)", "Starfield")
        os.makedirs(os.path.join(game, "Data"))
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"game_dir": game}, f)
        fwd = game.replace("\\", "/")
        bash_form = fwd.replace(" ", "\\ ").replace("(", "\\(").replace(")", "\\)")
        ps_form = fwd.replace(" ", "` ").replace("(", "`(").replace(")", "`)")
        self.refused("Bash", self.bash(f"rm {bash_form}/Data/Mod.esm"))
        self.refused("PowerShell", self.bash(f"Remove-Item {ps_form}/Data/Mod.esm"))
        self.allowed("Bash", self.bash(f"ls {bash_form}/Data"))
        self.allowed("PowerShell", self.bash(f"Get-ChildItem {ps_form}/Data"))


class Release030CiShortNames(GuardCase):
    """0.3.0 CI on Windows: a new file named through a short (8.3) name or a link of a guarded folder was allowed by
    c2eaed8, because only paths that already existed had their links and short names resolved."""

    def make_guarded(self, guard_by):
        folder = os.path.realpath(os.path.join(self.tmp.name, "Games Library", "Starfield"))
        os.makedirs(os.path.join(folder, "Data"))
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"game_dir": guard_by(folder)}, f)
        return folder

    @staticmethod
    def short_name(path):
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if not ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024) or "~" not in buf.value:
            return None
        return buf.value

    @unittest.skipUnless(os.name == "nt", "Windows short names")
    def test_new_file_through_a_short_name_refused(self):
        folder = self.make_guarded(lambda f: f)
        short = self.short_name(os.path.dirname(folder))
        if short is None:
            self.skipTest("this volume has no 8.3 names")
        short = os.path.join(short, "Starfield")
        for guard_long in (True, False):
            with open(self.user_config, "w", encoding="utf-8") as f:
                json.dump({"game_dir": folder if guard_long else short}, f)
            written = short if guard_long else folder
            self.refused("Write", {"file_path": os.path.join(written, "Data", "New.esm")})
            self.refused("Bash", self.bash(f'cp mod.esm "{written.replace(chr(92), "/")}/Data/New.esm"'))
            self.allowed("Bash", self.bash(f'ls "{written.replace(chr(92), "/")}/Data"'))

    def test_new_file_through_a_link_refused(self):
        folder = self.make_guarded(lambda f: f)
        link = os.path.join(self.tmp.name, "link")
        try:
            os.symlink(folder, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("can't make a folder link here")
        self.refused("Write", {"file_path": os.path.join(link, "Data", "New.esm")})
        self.refused("Bash", self.bash(f'cp mod.esm "{link.replace(chr(92), "/")}/Data/New.esm"'))


class Release030Round9(GuardCase):
    """0.3.0 code review round 9: a Steam-shaped game folder that is a link (or junction) to another drive was
    checked only in its resolved form, which has no guarded shape; and a PowerShell escaped quote (`") made the
    guard end quoted text where PowerShell doesn't."""

    def folder_link(self, link, target):
        try:
            os.symlink(target, link, target_is_directory=True)
            return True
        except (OSError, NotImplementedError):
            pass
        if os.name == "nt":
            try:
                import _winapi
                _winapi.CreateJunction(target, link)
                return True
            except (OSError, AttributeError):
                pass
        return False

    def test_steam_path_through_a_link_to_another_folder_refused(self):
        real = os.path.join(self.tmp.name, "Games", "Starfield")
        os.makedirs(os.path.join(real, "Data"))
        with open(os.path.join(real, "Data", "Old.esm"), "w", encoding="utf-8") as f:
            f.write("x")
        common = os.path.join(self.tmp.name, "Steam", "steamapps", "common")
        os.makedirs(common)
        link = os.path.join(common, "Starfield")
        if not self.folder_link(link, real):
            self.skipTest("can't make a folder link here")
        for name in ("New.esm", "Old.esm"):   # no game_dir setting: only the Steam shape guards it
            self.refused("Write", {"file_path": os.path.join(link, "Data", name), "content": "x"})
            self.refused("Bash", self.bash(f'cp mod.esm "{link.replace(chr(92), "/")}/Data/{name}"'))
        self.allowed("Bash", self.bash(f'ls "{link.replace(chr(92), "/")}/Data"'))

    def test_powershell_escaped_quote_refused(self):
        self.refused("PowerShell", {"command": f'echo "a`"b"; del {OTHER_LIBRARY_DATA}\\x.esm; echo \'x"\''})
        self.allowed("PowerShell", {"command": f'echo "ab"; dir "{OTHER_LIBRARY_DATA}"'})


class Release041WritingOptions(GuardCase):
    """0.4.1 (0.3.0 review candidates): options of the plain read-only commands that write a file or start a
    program; v0.4.0 let each refused case below through."""

    DATA = "D:/XboxGames/Starfield/Content/Data"

    def test_options_that_write_or_run_a_program_refused(self):
        d = self.DATA
        for command in (f"tree -R {d}", f"tree -dR {d}", f"rg --pre ./unpack.sh MyMod {d}",
                        f"rg --pre=./unpack.sh MyMod {d}", f"sort --compress-program=gzip {d}/plugins.txt",
                        f"sort --compress gzip {d}/plugins.txt", f"sort /O {d}/x.txt y.txt",
                        f"sort /output:{d}/x.txt y.txt", f"LESSOPEN='|./unpack.sh %s' less {d}/plugins.txt",
                        f"LESSCLOSE=./after.sh less {d}/plugins.txt", f"LESS='-o {d}/x.log' less y.txt"):
            self.refused("Bash", self.bash(command))
        self.refused("PowerShell", self.bash(f"sort.exe /o {d}\\x.txt y.txt"))

    def test_less_options_without_a_dash_refused(self):
        # less reads LESS option letters with or without a leading dash (git's own default is LESS=FRX)
        d = self.DATA
        for command in (f"LESS='o {d}/x.log' less y.txt", f"LESS='Ro {d}/x.log' less y.txt",
                        f"LESS=O{d}/x.log less y.txt"):
            self.refused("Bash", self.bash(command))
        self.allowed("Bash", self.bash(f"LESS=FRX less {d}/plugins.txt"))

    def test_lesskey_settings_refused(self):
        # a lesskey file or text named on the command line can set LESSOPEN in its #env section
        d = self.DATA
        for command in (f"LESSKEYIN=./keys less {d}/plugins.txt", f"LESSKEY=./keys.bin less {d}/plugins.txt",
                        f"LESSKEY_CONTENT='#env LESSOPEN=|./unpack.sh %s' less {d}/plugins.txt",
                        f"LESSKEYIN_SYSTEM=./keys less {d}/plugins.txt"):
            self.refused("Bash", self.bash(command))

    def test_lesskey_options_refused(self):
        # less's own options load the same lesskey file or text as the LESSKEY settings
        d = self.DATA
        for command in (f"less -k ./keys {d}/plugins.txt", f"less -k./keys {d}/plugins.txt",
                        f"less --lesskey-file=./keys {d}/plugins.txt", f"less --lesskey-src ./keys {d}/plugins.txt",
                        f"less --lesskey-content='#env LESSOPEN=|./unpack.sh %s' {d}/plugins.txt",
                        f"LESS=-k./keys less {d}/plugins.txt", f"LESS='Rk ./keys' less {d}/plugins.txt"):
            self.refused("Bash", self.bash(command))
        self.allowed("Bash", self.bash(f"less -R {d}/plugins.txt"))

    def test_rg_hostname_bin_refused(self):
        # ripgrep runs the --hostname-bin program to name the host in hyperlinks
        d = self.DATA
        for command in (f"rg --hostname-bin=./host.sh MyMod {d}", f"rg --hostname-bin ./host.sh MyMod {d}"):
            self.refused("Bash", self.bash(command))

    def test_reading_options_allowed(self):
        d = self.DATA
        for command in (f"tree -r {d}", f"tree -d {d}", f"rg --pretty MyMod {d}", f"rg -z MyMod {d}",
                        f"sort -u {d}/plugins.txt", f"LESS=-R less {d}/plugins.txt",
                        f"LANG=C sort {d}/plugins.txt"):
            self.allowed("Bash", self.bash(command))


class Release041LoadOrderModes(GuardCase):
    """0.4.1: sf-load-order's --json writes a file only in the rules commands; from-save and match-saves take it
    as a flag, so v0.4.0 refused a save path that followed it."""

    def test_json_flag_before_a_save_allowed(self):
        save = SAVES + "\\Save1.sfs"
        self.allowed("Bash", self.bash(f'sf-load-order from-save --json "{save}" --orders C:\\Mods\\orders'))
        self.allowed("Bash", self.bash(f'sf-load-order match-saves --orders C:\\Mods\\orders --json "{save}"'))
        self.allowed("Bash", self.bash(f'sf-load-order sort --data "{STEAM_DATA}" --rules "{STEAM_DATA}\\r.json"'))

    def test_rules_and_keep_outputs_still_refused(self):
        for cmd in (f'rules check --json "{STEAM_DATA}\\r.json"', f'rules propose --json="{STEAM_DATA}\\r.json"',
                    f'rules accept C:\\Mods\\p.json --all --rules "{STEAM_DATA}\\rules.json"',
                    f'keep --orders "{STEAM_DATA}\\orders"'):
            self.refused("Bash", self.bash("sf-load-order " + cmd))


class Release041GuardCandidatesPart2(GuardCase):
    """0.4.1 (0.3.0 review candidates, part 2); v0.4.0 got each case below wrong."""

    DATA = "D:/XboxGames/Starfield/Content/Data"

    def test_redirect_to_a_file_whose_name_starts_with_a_digit_refused(self):
        # Bash's >&word writes the file `word`: >&2evil.esp is a file, not a copy of stream 2
        d = self.DATA
        for command in (f"cat {d}/plugins.txt >&2evil.esp", f"cd {d}; cat x.txt >&2x.esm",
                        f"cat {d}/plugins.txt 2>&1x.txt"):
            self.refused("Bash", self.bash(command))
        for command in (f"cat {d}/plugins.txt >&2", f"cat {d}/plugins.txt 2>&1", f"cat {d}/plugins.txt 2>&1 | head",
                        f"cat {d}/plugins.txt 2>&1>/dev/null", f"cat {d}/plugins.txt 1>&2-"):
            self.allowed("Bash", self.bash(command))

    def test_redirect_word_joined_to_quotes_refused(self):
        # Bash joins quoted text to the word: >&2'.esp' writes 2.esp and > nul'x.esp' writes nulx.esp
        d = self.DATA
        for command in (f"cd {d}; echo x >&2'.esp'", f"cd {d}; echo x > nul'x.esp'", f'cd {d}; echo x >&1".esm"'):
            self.refused("Bash", self.bash(command))
        for command in (f"cat {d}/plugins.txt 2>&1 'x'", f'cat {d}/plugins.txt >/dev/null "x"'):
            self.allowed("Bash", self.bash(command))

    def test_powershell_curly_quotes_read_as_quotes(self):
        # PowerShell ends “...” only at a double quote, so the ' inside is plain text and the ; outside splits
        data = self.DATA.replace("/", "\\")
        self.refused("PowerShell", self.bash(f"echo \u201cit's\u201d; del {data}\\x.esm"))
        self.refused("PowerShell", self.bash(f"echo \u2018say \"hi\u2019; del {data}\\x.esm"))
        self.allowed("PowerShell", self.bash(f"Get-Content \u201c{STEAM_DATA}\\plugins.txt\u201d"))
        self.allowed("PowerShell", self.bash(f"Get-Content \u2018{STEAM_DATA}\\plugins.txt\u2019 | Select-Object -First 5"))

    def make_data(self, with_esm=True):
        data = os.path.join(self.tmp.name, "steamapps", "common", "Starfield", "Data")
        os.makedirs(os.path.join(data, "MyModFiles"))
        if with_esm:
            open(os.path.join(data, "Starfield.esm"), "w").close()
        return data.replace("\\", "/")

    def test_triage_of_a_guarded_folder_itself_writes_beside_it(self):
        # sf-mod-check triage puts a folder's report into the folder that holds it, outside the guarded folder
        folder = os.path.join(self.tmp.name, "staging")
        os.makedirs(os.path.join(folder, "Sub"))
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [folder]}, f)
        fwd = folder.replace("\\", "/")
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{fwd}"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{fwd}/"'))
        self.refused("Bash", self.bash(f'sf-mod-check triage "{fwd}/Sub"'))
        self.refused("Bash", self.bash(f'sf-mod-check triage "{fwd}/Sub/Mod.esm"'))

    def test_triage_under_a_data_folder_that_holds_starfield_esm_allowed(self):
        # anywhere inside the game install sf-mod-check writes the report to the working folder instead
        data = self.make_data()
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{data}/MyModFiles/Mod.esm"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{data}/MyModFiles/Deeper"'))

    def test_triage_under_a_data_folder_without_starfield_esm_refused(self):
        data = self.make_data(with_esm=False)
        self.refused("Bash", self.bash(f'sf-mod-check triage "{data}/MyModFiles/Mod.esm"'))
        self.refused("Bash", self.bash(f'sf-mod-check triage "{data}/MyModFiles"'))

    @unittest.skipIf(os.name == "nt", "Windows won't follow a junction made in Temp (WinError 448)")
    def test_triage_through_a_link_into_data_refused(self):
        # sf-mod-check checks the path as given, so a link into Data is not "in the game" for it
        data = self.make_data()
        link = os.path.join(self.tmp.name, "Shortcut")
        os.symlink(data + "/MyModFiles", link)
        self.refused("Bash", self.bash(f'sf-mod-check triage "{link}/Mod.esm"'))
        self.allowed("Bash", self.bash(f'sf-mod-check triage "{data}/MyModFiles/Mod.esm"'))


class Release041SecurityRound1(GuardCase):
    """0.4.1 security review round 1: an apostrophe in a # comment opened a quote that hid the next line."""

    DATA = "E:/SteamLibrary/steamapps/common/Starfield/Data"

    def test_comment_with_an_unpaired_quote_refused(self):
        d = self.DATA
        write = f"cat '{d}/x.txt' > '{d}/evil.esp'"
        for tool, mark in (("Bash", "'"), ("PowerShell", "'"), ("PowerShell", "\u2019")):
            err = self.refused(tool, self.bash(f"cat '{d}/a.txt' # the file{mark}s text\n{write}"))
            self.assertIn("comment", err)
            self.refused(tool, self.bash(f"cd build # it{mark}s here\ncp mod.esp \"{d}/\""))
        # a comment with no quote, or a closed one, and a # inside quotes still pass
        self.allowed("Bash", self.bash(f"cat '{d}/a.txt' # list it\nls '{d}'"))
        self.allowed("Bash", self.bash(f"cat '{d}/a.txt' # the 'plugins' file\nls '{d}'"))
        self.allowed("Bash", self.bash(f"grep -c '#' '{d}/a.txt'\nls '{d}'"))


class Release041CodeReviewRound8(GuardCase):
    """0.4.1 code review round 8: an apostrophe in a PowerShell <# block comment #> hid the command after it."""

    DATA = "E:/SteamLibrary/steamapps/common/Starfield/Data"

    def test_block_comment_with_an_unpaired_quote_refused(self):
        d = self.DATA
        err = self.refused("PowerShell", self.bash(f"Get-ChildItem '{d}' <# the mod's\n files #>\n"
                                                   f"sf-mod-build pack --out '{d}'"))
        self.assertIn("comment", err)
        err = self.refused("PowerShell", self.bash(f"Get-ChildItem '{d}' <# it\u2019s #> ; cp x.esp '{d}/'"))
        self.assertIn("comment", err)


class Release041CodeReviewRound9(GuardCase):
    """0.4.1 code review round 9: a # right after ( or ) starts a comment too, and its apostrophe hid the next line."""

    DATA = "E:/SteamLibrary/steamapps/common/Starfield/Data"

    def test_comment_after_a_parenthesis_refused(self):
        d = self.DATA
        err = self.refused("Bash", self.bash(f"(ls '{d}')#the mod's files\ncp x.esp '{d}/'"))
        self.assertIn("comment", err)

    def test_hash_inside_quotes_still_allowed(self):
        self.allowed("Bash", self.bash(f"ls '{self.DATA}' # the 'plugin' files"))
        self.allowed("Bash", self.bash(f"grep -n \"#it's\" '{self.DATA}/notes.txt'"))


class SettingsReadProblem(unittest.TestCase):
    def test_damaged_settings_file_names_line_and_column(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        try:
            import sfmod_config
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "starfield-agent.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write('{\n  "game_dir": "C:/Games",\n}\n')
            problems = []
            self.assertEqual(sfmod_config._read_json(path, problems), {})
            self.assertEqual(len(problems), 1)
            self.assertRegex(problems[0], r"JSONDecodeError at line [23] column \d+$")


class DamagedSettings(GuardCase):
    """A settings file that can't be read may name guarded folders, so nothing may be written until it is fixed."""

    GUARDED = r"D:\MO2\overwrite"

    def write_user(self, text):
        with open(self.user_config, "w", encoding="utf-8") as f:
            f.write(text)

    def setUp(self):
        super().setUp()
        self.write_user('{\n  "extra_guarded": ["D:\\\\MO2\\\\overwrite"],\n}\n')   # a trailing comma

    def test_write_refused_and_file_and_place_named(self):
        err = self.refused("Write", {"file_path": self.GUARDED + r"\x.esm"})
        self.assertIn("user.json", err)
        self.assertRegex(err, r"line [23] column \d+")
        self.refused("Edit", {"file_path": PROJECT + r"\x.txt"})

    def test_writing_commands_refused(self):
        for command in (r'cp x.esm "D:\MO2\overwrite/"', "echo hi > out.txt", "git commit -m x", "ls $(rm x)",
                        r"echo \"; rm x", r'sf-mod-check check MyMod.esm --out "D:\MO2\overwrite\r.txt"',
                        r'cd "D:\MO2\overwrite" && sf-mod-check triage MyMod.zip'):
            with self.subTest(command):
                self.assertIn("user.json", self.refused("Bash", self.bash(command)))
        self.refused("PowerShell", {"command": r'Copy-Item x.esm "D:\MO2\overwrite"'})

    def test_reading_commands_allowed(self):
        for command in ("ls -la", r'cat "D:\MO2\overwrite\x.ini" | head -5', "grep -rn git README.md 2>/dev/null",
                        f'ls "{STEAM_DATA}"', 'cd "D:/MO2" && ls'):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
        self.allowed("PowerShell", {"command": "Get-ChildItem | Select-Object -First 5"})

    def test_the_damaged_file_itself_may_be_fixed(self):
        self.allowed("Edit", {"file_path": self.user_config})
        self.allowed("Write", {"file_path": self.user_config})

    def test_a_guarded_folder_still_gives_its_own_reason(self):
        self.assertIn("Data folder", self.refused("Write", {"file_path": STEAM_DATA + r"\x.esm"}))

    def test_damaged_project_file_refused(self):
        self.write_user("{}")
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        path = os.path.join(self.tmp.name, ".claude", "starfield-agent.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write('["D:/MO2/overwrite"]')   # JSON, but not an object
        self.assertIn("not a JSON object", self.refused("Write", {"file_path": PROJECT + r"\x.txt"}))
        self.allowed("Write", {"file_path": path})

    def test_folder_setting_of_the_wrong_kind_refused(self):
        for text in ('{"game_dir": ["D:/Games/Starfield"]}', '{"extra_guarded": {"mo2": "D:/MO2/overwrite"}}',
                     '{"extra_guarded": ["D:/A", ["D:/B"]]}'):
            with self.subTest(text):
                self.write_user(text)
                self.assertIn("user.json", self.refused("Write", {"file_path": PROJECT + r"\x.txt"}))

    def test_good_files_and_an_ignored_papyrus_ref_change_nothing(self):
        os.makedirs(os.path.join(self.tmp.name, ".claude"))
        with open(os.path.join(self.tmp.name, ".claude", "starfield-agent.json"), "w", encoding="utf-8") as f:
            json.dump({"papyrus_ref": r"C:\Tools\ref", "saves_dir": "", "extra_guarded": []}, f)
        self.write_user(json.dumps({"game_dir": None, "extra_guarded": "D:/A;D:/B", "mod_manager": {"kind": "none"}}))
        self.allowed("Write", {"file_path": PROJECT + r"\x.txt"})
        self.allowed("Bash", self.bash("git commit -m x"))
        self.refused("Write", {"file_path": r"D:\B\x.esm"})

    def test_variable_in_braces_is_a_folder_not_a_placeholder(self):
        self.env["MYM_BASE"] = r"D:\MO2"
        self.write_user(json.dumps({"extra_guarded": ["${MYM_BASE}/overwrite"], "game_dir": "${user_config.game_dir}"}))
        self.refused("Write", {"file_path": self.GUARDED + r"\x.esm"})
        self.allowed("Write", {"file_path": PROJECT + r"\x.txt"})

    def test_same_folder_setting_twice_refused(self):
        for text in ('{"extra_guarded": ["D:/MO2/overwrite"], "extra_guarded": ["D:/B"]}',
                     '{"game_dir": "D:/A", "mod_manager": {"kind": "none"}, "game_dir": "D:/B"}'):
            with self.subTest(text):
                self.write_user(text)
                err = self.refused("Write", {"file_path": PROJECT + r"\x.txt"})
                self.assertIn("user.json more than once", err)
                self.allowed("Bash", self.bash("ls -la"))
                self.allowed("Edit", {"file_path": self.user_config})

    def test_other_names_twice_change_nothing(self):
        self.write_user('{"mod_manager": {"path": "D:/A", "path": "D:/B"}, "note": 1, "note": 2, "extra_guarded": ["D:/B"]}')
        self.allowed("Write", {"file_path": PROJECT + r"\x.txt"})
        self.refused("Write", {"file_path": r"D:\B\x.esm"})

    def test_variable_that_is_not_set_is_no_damage(self):
        self.write_user(json.dumps({"extra_guarded": ["${MYM_NOT_SET}/overwrite", self.GUARDED]}))
        self.allowed("Write", {"file_path": PROJECT + r"\x.txt"})
        self.allowed("Bash", self.bash("git commit -m x"))
        self.refused("Write", {"file_path": self.GUARDED + r"\x.esm"})


class Release042CodeReviewRound1(GuardCase):
    """0.4.2's first code review: a wildcard on a Git Bash path could name the Data folder unseen."""

    def test_wildcard_that_matches_data_refused_in_every_path_form(self):
        game = os.path.join(self.tmp.name, "[Games]", "steamapps", "common", "Starfield")
        os.makedirs(os.path.join(game, "Data"))
        fwd = game.replace("\\", "/")
        forms = [f"/{fwd[0].lower()}{fwd[2:]}", f"/mnt/{fwd[0].lower()}{fwd[2:]}"] if os.name == "nt" else []
        for command in [f"rm -rf \"{form.replace('[Games]', '?Games?')}/\"D*" for form in [fwd] + forms]:
            self.refused("Bash", self.bash(command))
        self.refused("Bash", self.bash("rm -rf D*"), cwd=game)
        self.refused("Bash", self.bash('rm -rf "$PWD"/D*'), cwd=game)


class Release042CodeReviewRound2(GuardCase):
    """0.4.2's second code review: brackets, cd - after popd, and PowerShell's own names for pushd and popd."""

    def test_folder_after_brackets_is_the_one_before_them(self):
        for command in ("(ls; cd /tmp); rm -rf Data", "(ls && (pwd; cd /c/Mods)) && rm -rf Data",
                        "(cd /c/Mods; ls); rm -rf Data", "x=$(cd /c/Mods && pwd); rm -rf Data",
                        'x="$(cd /c/Mods && pwd)"; rm -rf Data', "(cd Tools && rm -rf ../Data)",
                        "if cd Tools; then rm -rf ../Data; fi"):
            with self.subTest(command):
                self.refused("Bash", self.bash(command), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("(cd /c/Mods && rm -rf Data)"), cwd=GAME_ROOT)
        self.refused("PowerShell", self.bash("if (Test-Path Tools) { cd Tools; Remove-Item ../Data -Recurse }"),
                     cwd=GAME_ROOT)

    def test_going_back_after_popd(self):
        self.refused("Bash", self.bash("pushd /c/Mods; popd; cd -; cd -; rm -rf Data"), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("pushd /c/Mods; popd; cd -; rm -rf Data"), cwd=GAME_ROOT)

    def test_push_location_reads_a_guarded_folder(self):
        command = f'Push-Location "{STEAM_DATA}"; Get-ChildItem; Pop-Location'
        self.allowed("PowerShell", self.bash(command))
        self.refused("PowerShell", self.bash(command.replace("Get-ChildItem", "Remove-Item x.esm")))


class Release042CodeReviewRound3(GuardCase):
    """0.4.2's third code review: Set-Location's option values were read as the folder."""

    def test_set_location_with_an_option_after_the_folder(self):
        for change in ("Set-Location Tools/Papyrus -ErrorAction Stop", "cd -Path Tools/Papyrus -ErrorAction Stop",
                       "Push-Location Tools/Papyrus -StackName mods"):
            with self.subTest(change):
                self.refused("PowerShell", self.bash(change + "; Remove-Item ../../Data -Recurse"), cwd=GAME_ROOT)
        self.allowed("PowerShell", self.bash("Set-Location C:/Mods/A -ErrorAction Stop; Remove-Item ../Data -Recurse"),
                     cwd=GAME_ROOT)


class Release042CodeReviewRound4(GuardCase):
    """0.4.2's fourth code review: a cd after a leading { was followed twice, and an option before the folder."""

    def test_folder_change_right_after_a_brace_counts_once(self):
        for command in ("{ cd Tools; rm -rf ../Data; }", "{ pushd Tools; ls; popd; rm -rf Data; }",
                        "{ cd Tools && rm -rf ../Data; } 2>&1 | tail"):
            with self.subTest(command):
                self.refused("Bash", self.bash(command), cwd=GAME_ROOT)

    def test_set_location_with_an_option_before_the_folder(self):
        for change in ("Set-Location -ErrorAction Stop Tools/Papyrus", "cd -EA Stop -Path Tools/Papyrus",
                       "Push-Location -StackName mods Tools/Papyrus"):
            with self.subTest(change):
                self.refused("PowerShell", self.bash(change + "; Remove-Item ../../Data -Recurse"), cwd=GAME_ROOT)


class Release042CodeReviewRound7(GuardCase):
    """0.4.2's seventh code review: one-line JSON was read again from each of its braces."""

    def test_braces_of_one_line_json_are_not_blocks(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        text = json.dumps({f"k{i}": {"en": "word", "sl": "beseda"} for i in range(50)})
        with mock.patch.object(guard_game, "LEAD", wraps=guard_game.LEAD) as lead:
            guard_game.inner_commands(text, {"cd"})
        self.assertEqual(lead.match.call_count, 1)
        found = guard_game.inner_commands("if (Test-Path x) { cd Tools }", {"cd"})
        self.assertIn(("cd", ["Tools"]), [(name, args) for _, name, args in found])


class Release043Folders(GuardCase):
    """0.4.3: a cd in a function's body or in another process's block moved the commands after it."""

    def test_folder_change_in_a_function_ends_with_its_body(self):
        for command in ("f() { cd /c/Mods; }; rm -rf Data", "f()\n{\n  cd /c/Mods\n  ls ${x}\n}\nrm -rf Data",
                        "function f { cd /c/Mods; }; rm -rf Data", "f() { if ls; then { cd /c/Mods; }; fi; }; rm -rf Data",
                        "f() { cd /c/Mods; }; (f; ls); rm -rf Data"):
            with self.subTest(command):
                self.refused("Bash", self.bash(command), cwd=GAME_ROOT)
        self.refused("PowerShell", self.bash("function Go($to) { Set-Location C:/Mods }; Remove-Item -Recurse Data"),
                     cwd=GAME_ROOT)

    def test_folder_change_in_another_process_ends_with_its_block(self):
        for start in ("Start-Job {", "$job = Start-Job -Name build -ScriptBlock {", "Start-ThreadJob {",
                      "if ($x) { ls }; Start-Job {", "Invoke-Command -ComputerName pc {", "1..3 | ForEach-Object -Parallel {"):
            for block in (" Set-Location C:/Mods }; ", "\n  Set-Location C:/Mods\n  if ($x) { ls }\n}\n"):
                with self.subTest(start + block):
                    self.refused("PowerShell", self.bash(start + block + "Remove-Item -Recurse Data"), cwd=GAME_ROOT)

    def test_folder_changes_that_stay(self):
        for command in ("f() { cd /c/Mods; rm -rf Data; }", "f() { cd /c/Mods; }; f; rm -rf Data",
                        "f() { ls; }; cd /c/Mods; rm -rf Data", "{ cd /c/Mods; }; rm -rf Data"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command), cwd=GAME_ROOT)
        for command in ("Start-Job { if ($x) { cd C:/Mods }; Remove-Item -Recurse Data }", "& { cd C:/Mods }; Remove-Item Data",
                        "if ($x) { cd C:/Mods }; Remove-Item Data", "Invoke-Command { cd C:/Mods }; Remove-Item Data",
                        "function Go { Set-Location C:/Mods }; Go; Remove-Item Data"):
            with self.subTest(command):
                self.allowed("PowerShell", self.bash(command), cwd=GAME_ROOT)

    def test_calling_a_function_from_another_folder(self):
        for body in ("cd Tools; cd ..", "pushd Tools; popd", "cd Tools; cd -"):
            with self.subTest(body):   # cd - goes back to the game's folder
                self.refused("Bash", self.bash(f"cd /c/Mods; f() {{ {body}; }}; cd -; f; rm -rf Data"), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("f() { pushd Tools; popd; }; cd /c/Mods; f; rm -rf Data"), cwd=GAME_ROOT)

    def test_folder_change_in_a_here_document_ends_with_its_text(self):
        for text in ("cat > /c/Mods/b.sh <<'EOF'\ncd /c/Mods\nmake\nEOF", "cat <<-END | tee b.sh\n\tpushd /c/Mods\n\tEND",
                     "bash <<EOF\ncd /c/Mods\nls\nEOF"):
            with self.subTest(text):
                self.refused("Bash", self.bash(text + "\nrm -rf Data"), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("bash <<'EOF'\ncd /c/Mods\nrm -rf Data\nEOF"), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("cd /c/Mods\ncat > b.sh <<EOF\ncd dist\nEOF\nrm -rf Data"), cwd=GAME_ROOT)

    def test_guarded_name_right_before_a_bracket_or_redirection(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [os.path.join(self.tmp.name, "overwrite")]}, f)
        for command in ("(ls && rm -r overwrite)", "((rm -r overwrite)) 2>&1", "(rm -r overwrite)>/dev/null",
                        "(cp x.esp --target-directory=overwrite)", "rm -r overwrite>/dev/null"):
            with self.subTest(command):
                self.refused("Bash", self.bash(command), cwd=self.tmp.name)
        self.refused("PowerShell", self.bash("if ($x) { Remove-Item -Recurse overwrite}"), cwd=self.tmp.name)
        game = os.path.join(self.tmp.name, "steamapps", "common", "Starfield")
        os.makedirs(os.path.join(game, "Data"))
        self.refused("Bash", self.bash("(ls && rm -r Dat*)"), cwd=game)

    def test_guarded_name_right_after_a_redirection_or_in_a_list(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [os.path.join(self.tmp.name, "overwrite")]}, f)
        for command in ("echo x >{}/a.txt", "echo x>{}/a.txt", "cat a.txt >>{}/a.txt", 'echo x >"{}/my mod.txt"',
                        "make >&{}/a.txt"):
            with self.subTest(command):
                self.refused("Bash", self.bash(command.format("Data")), cwd=GAME_ROOT)
                self.refused("Bash", self.bash(command.format("overwrite")), cwd=self.tmp.name)
        for command in ("Remove-Item -Recurse Tools,{}", "Remove-Item -Recurse {},Tools", "Remove-Item @('Tools','{}')",
                        "(Get-Item {}).Delete()", "echo x >{}\\a.txt"):
            with self.subTest(command):
                self.refused("PowerShell", self.bash(command.format("Data")), cwd=GAME_ROOT)
                self.refused("PowerShell", self.bash(command.format("overwrite")), cwd=self.tmp.name)

    def test_guarded_name_limits_named_in_the_readme(self):
        """Known limits: the guard doesn't see the guarded folder here."""
        for command in ('bash -c "rm -r Data"', "dd if=a.esm of=Data/a.esm", "cp a.esm -tData"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command), cwd=GAME_ROOT)
        self.allowed("PowerShell", self.bash("Remove-Item -Recurse Tools,Dat*"), cwd=GAME_ROOT)
        self.allowed("PowerShell", self.bash("Remove-Item -Recurse Mods,Starfield"), cwd=os.path.dirname(GAME_ROOT))

    def test_other_names_right_after_a_redirection_or_in_a_list(self):
        for tool, command in (("Bash", "echo x >Tools/a.txt"), ("Bash", "ls Data 2>/dev/null"), ("Bash", "cat <Data/a.txt"),
                              ("Bash", 'git commit -m "Clean up, Data (old), Tools"'), ("PowerShell", "dir Tools,Data"),
                              ("PowerShell", "Remove-Item Tools,Data2")):
            with self.subTest(command):
                self.allowed(tool, self.bash(command), cwd=GAME_ROOT)

    def test_text_that_names_the_working_folder(self):
        """A dot or the folder's own path in brackets isn't a guarded place, also where the folder holds one."""
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [os.path.join(self.tmp.name, "overwrite")]}, f)
        listing = "python -c 'import os; print(os.listdir(\"{}\"))'"
        for command in (listing.format("."), listing.format(self.tmp.name.replace("\\", "/")), "sed 's/(.)/x/' notes.txt",
                        "tr ',.' '  ' < a.txt",
                        "cat > a.py <<'EOF'\nfor p in Path(\".\").glob(\"*.psc\"):\n    print(p)\nEOF"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command), cwd=self.tmp.name)
        self.allowed("Bash", self.bash(listing.format(".")), cwd=GAME_ROOT)

    def test_other_names_right_before_a_bracket(self):
        with open(self.user_config, "w", encoding="utf-8") as f:
            json.dump({"extra_guarded": [os.path.join(self.tmp.name, "overwrite")]}, f)
        for command in ("(ls && rm -r build)", "rm -r overwrite2>/dev/null",
                        "echo $(rm -r build)", "rm 'my (overwrite)'"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command), cwd=self.tmp.name)


class Release043Text(GuardCase):
    """0.4.3: a quote in a here-document or here-string hid the folder changes after it."""

    def test_folder_change_after_a_text_with_a_quote(self):
        for tool, command in (("Bash", "cat <<'EOF'\nIt's done\nEOF\ncd Tools\nrm -rf ../Data"),
                              ("PowerShell", "@'\nIt's done\n'@ | Out-Host\ncd Tools\nRemove-Item -Recurse ../Data")):
            with self.subTest(tool):
                self.refused(tool, self.bash(command), cwd=GAME_ROOT)

    def test_other_commands_after_a_text_with_a_quote(self):
        self.allowed("Bash", self.bash("cat > a.md <<'EOF'\nIt's done\nEOF\ncd Tools\nrm -rf Data"))
        self.allowed("PowerShell", self.bash("@'\nIt's done\n'@ | Set-Content a.md\ncd Tools\nRemove-Item -Recurse Data"))

    def test_folder_change_after_a_powershell_line_that_ends_in_a_backslash(self):
        self.refused("PowerShell", self.bash("dir C:\\\ncd Tools\nRemove-Item -Recurse ../Data"), cwd=GAME_ROOT)
        self.allowed("PowerShell", self.bash("dir C:\\\ndir Data\\\ndir Tools"), cwd=GAME_ROOT)

    def test_folder_change_after_a_comment_that_ends_in_a_backslash(self):
        self.refused("Bash", self.bash("# Go to Tools\\\ncd Tools\nrm -rf ../Data"), cwd=GAME_ROOT)
        self.allowed("Bash", self.bash("# Go to C:\\Mods\\\ncd /c/Mods\nls -la"), cwd=GAME_ROOT)


class Release043LongText(GuardCase):
    """0.4.3: a long text took the data guard longer than its time limit, so the command was refused. The tests count
    the work instead of measuring time, because a busy PC is slow."""

    def test_repeated_words_are_looked_up_once_per_folder(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        text = "cat > notes.md <<'EOF'\n" + "Some words of text on a line, about a mod.\n" * 200 + "EOF"
        with mock.patch.object(guard_game.cfg, "norm_path", wraps=guard_game.cfg.norm_path) as norm_path:
            guard_game.check_shell(text, self.tmp.name, [], "Bash", [])
        self.assertLess(norm_path.call_count, 100)   # 14 different words, each in two forms; 4,000 calls before

    def test_a_table_or_web_page_is_not_looked_up_item_by_item(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        rows = "".join(f"a{n},b{n},c{n},d{n}\n<b>e{n}</b>\n" for n in range(50))
        with mock.patch.object(guard_game, "word_reasons", return_value=[]) as looked_up:
            guard_game.check_shell(f"cat > a.csv <<'EOF'\n{rows}EOF", self.tmp.name, [], "Bash", [])
        self.assertLess(looked_up.call_count, 120)   # once for each row, not for each of its 350 items

    def test_a_repeated_word_counts_in_each_folder(self):
        above = GAME_ROOT.rsplit("\\", 1)[0]
        self.refused("Bash", self.bash("ls Data; cd Tools; ls Data; cd ..; rm -rf Data"), cwd=GAME_ROOT)
        self.refused("Bash", self.bash("rm -rf Data; cd Starfield; rm -rf Data"), cwd=above)
        self.allowed("Bash", self.bash("rm -rf Data; cd Mods; rm -rf Data"), cwd=above)

    def test_a_line_with_many_braces_is_read_once(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        import guard_game_code
        for data in ("{a:{b:1},c:{d:2}}," * 200, ".a{color:red}.b{margin:0 auto}" * 200, "{a: {b: 1}, c: {d: 2}}, " * 200):
            with self.subTest(data[:30]):
                with mock.patch.object(guard_game, "plain_command", wraps=guard_game.plain_command) as read:
                    guard_game.parts_with_cwd("cat > x.js <<'EOF'\ncd " + data + "\nEOF", self.tmp.name)
                    guard_game_code.hides_upload(data)
                self.assertLess(read.call_count, 10)   # once for each brace before: 400 to 800

    def test_commands_after_many_braces_are_still_read(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        data = "{a:{b:1},c:{d:2}}," * 200
        for command, expected in (("{cd Tools}", ["Tools"]), ("&{ cd Tools }", ["Tools"]), ("x{cd.exe Tools", ["Tools"]),
                                  ("{ X=1 cd Tools", ["Tools"]), ("{ >log.txt cd Tools", ["Tools"]),
                                  ("{ & 'cd' Tools", ["Tools"]), ("{ /usr/bin/cd Tools", ["Tools"]), ("{ cd) }", [])):
            with self.subTest(command):
                found = guard_game.inner_commands(data + command, {"cd"})
                self.assertEqual([(name, args) for _, name, args in found], [("cd", expected)])


class Release043ReadingCommands(GuardCase):
    """0.4.3: the reading commands of the tools' newer versions were refused on a game or saves folder."""

    CATALOG = r"C:\Users\sam\AppData\Local\Starfield\ContentCatalog.txt"
    COMMANDS = (
        f'sf-save-reader ships "{SAVES}\\a.sfs" --data --json',
        f'sf-save-reader outposts "{SAVES}\\a.sfs"',
        f'python -I pex_compare.py summary "{STEAM_DATA}\\a.ba2" --against C:\\Mods\\b.ba2 --json',
        f'python -I sf_papyrus_ref.py callers Debug.Trace --sources "{STEAM_DATA}\\Scripts\\Source"',
        f'python -I sf_papyrus_ref.py compare "{STEAM_DATA}\\Scripts\\Source\\Made.psc" --all',
        f'python -I sf_papyrus_ref.py diff --data "{STEAM_DATA}\\names.json"',
        f'python -I sf-patch-day.py fingerprint Made.esm --data "{STEAM_DATA}"',
        f'python -I sf-patch-day.py creations --catalog "{CATALOG}"',
        f'python -I sf_test_plan.py compare-builds C:\\Mods\\a.zip "{STEAM_DATA}\\a.zip"',
        f'python -I sf_test_plan.py check-build C:\\Mods\\a.testplan.md --built "{STEAM_DATA}\\a.zip"',
    )

    def test_newer_reading_commands_allowed(self):
        self.env["SFMOD_SAVES_DIR"] = SAVES
        for command in self.COMMANDS:
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
                self.allowed("Bash", self.bash(command + " --log C:\\Logs\\l.txt"))

    def test_newer_reading_commands_never_write_there(self):
        self.env["SFMOD_SAVES_DIR"] = SAVES
        for command in self.COMMANDS:
            with self.subTest(command):
                self.refused("Bash", self.bash(command + f' --log "{STEAM_DATA}\\l.txt"'))

    def test_reading_commands_refused_as_the_readme_says(self):
        """Known limits: these only read, and the guard refuses them."""
        command = "python -I sf-patch-day.py creations"
        self.allowed("Bash", self.bash(f'{command} --catalog="{self.CATALOG}" --save'))
        self.refused("Bash", self.bash(f'{command} --save --catalog="{self.CATALOG}"'))
        self.allowed("PowerShell", self.bash(f'dir "{STEAM_DATA}" # list it'))
        self.refused("PowerShell", self.bash(f'dir "{STEAM_DATA}" <# list it #>'))
        self.allowed("Bash", self.bash("git commit -m 'Skip Tools, Data'"), cwd=GAME_ROOT)
        self.refused("Bash", self.bash("git commit -m 'Skip Tools,Data'"), cwd=GAME_ROOT)

    def test_creations_saved_copy_stays_out(self):
        """`creations` writes its copy of the catalog on the first run and with --save, to the file --saved names."""
        command = f'python -I sf-patch-day.py creations --catalog "{self.CATALOG}"'
        self.allowed("Bash", self.bash(command + " --save"))
        self.allowed("Bash", self.bash(command + " --saved C:\\Notes\\catalog.txt --save"))
        self.refused("Bash", self.bash(command + f' --saved "{STEAM_DATA}\\catalog.txt"'))
        self.refused("Bash", self.bash(f'python -I sf-patch-day.py creations --saved="{STEAM_DATA}\\catalog.txt"'))

    def test_the_tools_writing_commands_stay_refused(self):
        for command in (f'python -I sf_papyrus_ref.py build-local --sources "{STEAM_DATA}\\Scripts\\Source"',
                        f'python -I sf_papyrus_ref.py html --out "{STEAM_DATA}\\site"',
                        f'python -I sf_test_plan.py build "{STEAM_DATA}\\a.testplan.md"',
                        f'python -I model_render.py meshes\\made.nif "{STEAM_DATA}\\made.png"'):
            with self.subTest(command):
                self.refused("Bash", self.bash(command))


class Release044SettingFolders(GuardCase):
    """0.4.4: a folder that only a setting guards was missed inside a longer word or quoted text when the text named it
    as Git Bash (/d/...), WSL (/mnt/d/...) or a network path does, with ~, or by a link that the setting names."""

    # Where a command can name the folder {p} and write there: a plain argument, and longer words and quoted text.
    WRITES = [("Bash", c) for c in (
        'cp a "{p}"', 'D="{p}"; cp a "$D/"', "D={p}; cp a $D/", 'DEST="{p}" ./install.sh', 'make install DESTDIR="{p}"',
        'export D="{p}" && cp a "$D"', 'D="{p}" && mkdir -p "$D/New"', '7z x a.7z -o"{p}/New"', '7z x a.7z "-o{p}/New"',
        'tar xf a.tar -C"{p}"', 'cp a >"{p}/a"', "echo x 2>>{p}/a", "bash -c 'rm -rf \"{p}/New\"'", 'bash -c "rm -rf {p}"',
        'bash <<\'EOF\'\nrm -rf "{p}"\nEOF', "python -c \"import shutil; shutil.rmtree('{p}')\"",
        'PATHS="/tmp:{p}"; rm -rf ${PATHS#*:}', 'for d in x "{p}"; do rm -rf "$d"; done', 'x=("{p}"); rm -rf "${x[0]}"',
        'cat l | xargs -I{} cp {} "{p}"', "a={p},b", "echo $(rm -rf {p})", 'rm -rf "{p}"/New',
        'D="${DEST:-{p}}"; cp a "$D"', 'D=${1-"{p}"}; cp a "$D"')]
    WRITES += [("PowerShell", c) for c in (
        'Copy-Item a "{p}"', "$d = '{p}'; Copy-Item a $d", '7z x a.7z "-o{p}"', "'x' >\"{p}/a\"", "bash -c \"rm -rf '{p}'\"",
        "[IO.File]::WriteAllText('{p}/a','x')", "Copy-Item a @('{p}')", "$h=@{Destination='{p}'}; Copy-Item a @h")]
    READS = [("Bash", c) for c in ('ls "{p}"', 'ls "{p}" | head', 'grep -r x --include="*.txt" {p}', 'echo "see {p}"',
                                   'D="{p}"; ls "$D"', 'git commit -m "Moved to {p}"')]
    READS += [("PowerShell", c) for c in ('dir "{p}"', "gci '{p}' | sort")]

    def codes(self, calls, folder):
        """The guard's exit code for each (tool, command) with the folder filled in, a few calls at a time."""
        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(lambda c: self.run_guard(c[0], self.bash(c[1].replace("{p}", folder)))[0], calls))

    def all_refused(self, folder, calls=None):
        calls = calls or self.WRITES
        passed = [call for call, code in zip(calls, self.codes(calls, folder)) if code != 2]
        self.assertEqual(passed, [], f"these writes into {folder} passed")

    def cfg(self):
        sys.path.insert(0, str(ROOT / "hooks"))
        import sfmod_config
        return sfmod_config

    def test_git_bash_form_in_a_longer_word_refused(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.all_refused("/d/Vortex/mods")
        self.all_refused("/D/VORTEX/Mods", self.WRITES[1:4])
        self.env["SFMOD_SAVES_DIR"] = r"D:\MySaves"
        self.all_refused("/d/MySaves", self.WRITES[3:8])
        self.env["SFMOD_GAME_DIR"] = r"D:\MyGame"
        self.all_refused("/d/MyGame/Data", self.WRITES[3:8])

    def test_wsl_form_in_a_longer_word_refused(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.all_refused("/mnt/d/Vortex/mods")

    def test_network_folder_in_a_longer_word_refused(self):
        # Windows looks a network name up, which can take seconds, so only two runs of the guard itself
        self.env["SFMOD_EXTRA_GUARDED"] = r"\\nas01\mods\staging"
        self.all_refused("//nas01/mods/staging", [("Bash", 'DEST="{p}" ./x.sh')])
        self.all_refused(r"\\nas01\mods\staging", [("PowerShell", "$d = '{p}'; Copy-Item a $d")])
        names = self.cfg().text_names_root
        for text in ("dest=/nas01/mods/staging", "7z x a.7z -o/nas01/mods/staging/new", "file:/nas01/mods/staging x"):
            self.assertTrue(names(text, "//nas01/mods/staging"), text)
        for text in ("dest=copy/nas01/mods/staging", "dest=/nas01/mods/staging2", "dest=/nas01/mods/other"):
            self.assertFalse(names(text, "//nas01/mods/staging"), text)

    def test_python_string_with_a_prefix_refused(self):
        """r'\\\\server\\share' is how Python code writes a network folder; the r stands right before the path."""
        self.env["SFMOD_EXTRA_GUARDED"] = r"\\nas01\mods\staging"
        self.refused("Bash", self.bash("python -c \"import shutil; shutil.rmtree(r'\\\\nas01\\mods\\staging')\""))
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.refused("Bash", self.bash("wsl python3 -c \"import shutil; shutil.copy('a.esm', f'/mnt/d/Vortex/mods/New')\""))
        self.cfg()
        import guard_game
        roots = [("staging", "//nas01/mods/staging")]
        with mock.patch("os.path.realpath", lambda p, **kw: p):   # no lookups of the network name
            for text in (r"d = r'\\nas01\mods\staging'; x(d)", r"x(a, rb'\\nas01\mods\staging')", r"[R'\\nas01\mods\staging\new']",
                         r"def f(): return r'\\nas01\mods\staging'", r"for d in r'\\nas01\mods\staging', 'x': rm(d)"):
                with self.subTest(text):
                    self.assertTrue(guard_game.named_guarded_paths(f'python -c "{text}"', self.tmp.name, roots))
            for text in ("cp a b/nas01/mods/staging", r"x(r'\\nas01\mods\staging2')", "x('lib/nas01/mods/staging')"):
                with self.subTest(text):
                    self.assertEqual(guard_game.named_guarded_paths(f'python -c "{text}"', self.tmp.name, roots), [])

    def test_folder_that_ends_in_a_prefix_letter_refused(self):
        """The B of "Plan B" stands before a quote too, but it is a part of the folder's name."""
        calls = [("Bash", 'DEST="{p}" ./x.sh'), ("Bash", "DEST='{p}' ./x.sh"), ("Bash", 'DEST="{p}"/New ./x.sh'),
                 ("Bash", "python -c \"import shutil; shutil.rmtree(r'{p}')\"")]
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Mods\Plan B"
        for folder in ("D:/Mods/Plan B", "/d/Mods/Plan B"):
            self.all_refused(folder, calls)
        for command in ('DEST="D:/Mods/Plan C" ./x.sh', 'DEST="/d/Mods/Plan F" ./x.sh', 'ls "/d/Mods/Plan B" | head'):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))

    def test_whole_drive_in_a_longer_word_refused(self):
        self.env["SFMOD_EXTRA_GUARDED"] = "M:\\"
        self.all_refused("/m/new", [("Bash", 'D="{p}"; cp a "$D"'), ("Bash", "7z x a.7z -o{p}")])
        for command in ("sed 's/m/n/' a.txt", "DEST=/n/new ./x.sh", "DEST=build/m/new ./x.sh", "make -j4 /media/new"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))

    def test_home_folder_in_a_longer_word_refused(self):
        home = os.path.join(self.tmp.name, "home")
        self.env.update(HOME=home, USERPROFILE=home)
        self.env["SFMOD_EXTRA_GUARDED"] = os.path.join(home, "AppData", "Roaming", "Vortex", "mods")
        self.all_refused("~/AppData/Roaming/Vortex/mods")
        self.all_refused("~\\AppData\\Roaming\\Vortex\\mods", [("PowerShell", "$d = '{p}'; Copy-Item a $d")])
        for command in ("DEST=~/AppData/Roaming/Vortex/mods-old ./x.sh", "DEST=~/AppData/Roaming/Vortex ./x.sh",
                        "DEST=copy/~/AppData/Roaming/Vortex/mods ./x.sh", "bash -c 'cp a ~/Mods'",
                        "ls ~/AppData/Roaming/Vortex/mods | head"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))

    def test_home_variable_in_single_quotes_refused(self):
        """Windows' own expandvars skips text between two single quotes, and an apostrophe opens such a text."""
        home = os.path.join(self.tmp.name, "home")
        self.env.update(HOME=home, USERPROFILE=home)
        self.env["SFMOD_EXTRA_GUARDED"] = os.path.join(home, "AppData", "Roaming", "Vortex", "mods")
        forms = ("bash -c 'cp a \"{p}\"'", "echo \"it's done\"; DEST=\"{p}\" ./x.sh", "bash -c 'D={p}; cp a $D'",
                 "git commit -m \"Fix the mod's name\" && DEST=\"{p}\" ./x.sh", 'DEST="{p}" ./x.sh')
        for name in ("$HOME", "$USERPROFILE") + (("%USERPROFILE%",) if os.name == "nt" else ()):
            folder = name + "/AppData/Roaming/Vortex/mods"
            self.all_refused(folder, [("Bash", form) for form in forms])
            for command in (f"bash -c 'cp a \"{name}/Mods\"'", f"echo \"it's done\"; DEST=\"{name}/AppData/Roaming/Vortex/old\" ./x.sh",
                            f"echo \"it's here\"; ls \"{folder}\""):
                with self.subTest(command):
                    self.allowed("Bash", self.bash(command))

    def test_home_variable_after_a_percent_sign_refused(self):
        """Windows' own expandvars also stops at a % that starts no variable, and leaves the rest of the text as it is."""
        home = os.path.join(self.tmp.name, "home")
        self.env.update(HOME=home, USERPROFILE=home)
        self.env["SFMOD_EXTRA_GUARDED"] = os.path.join(home, "Vortex", "mods")
        for start in ("printf '%s\\n' hi && ", 'printf "%s\\n" hi && ', "git log -1 --format='%h'; ", "date +%F; ",
                      "curl -w '%{http_code}' x; ", "echo 100% done; "):
            for name in ("$HOME", "$USERPROFILE", "${HOME}"):
                with self.subTest(start + name):
                    self.refused("Bash", self.bash(f'{start}DEST="{name}/Vortex/mods" ./x.sh'))
            with self.subTest(start):
                self.allowed("Bash", self.bash(f'{start}DEST="$HOME/Vortex/other" ./x.sh'))
        if os.name == "nt":
            self.refused("Bash", self.bash(r"echo '100% done'; cmd //c 'xcopy a %USERPROFILE%\Vortex\mods'"))
            self.allowed("Bash", self.bash(r"echo '100% done'; cmd //c 'xcopy a %USERPROFILE%\Vortex\other'"))
            self.refused("Bash", self.bash("printf '%s%USERPROFILE%/Vortex/mods' x | xargs rm -rf"))

    @unittest.skipUnless(os.name == "nt", "Windows variables")
    def test_setting_with_any_variable_name_still_guarded(self):
        """A variable's name may hold a hyphen, a space or brackets; the folder must not drop out of the guarded ones."""
        for name in ("MODS-DIR", "MODS DIR", "MODS(x86)", "MODS_DIR"):
            self.env[name] = r"D:\Vortex"
            for setting in (f"%{name}%\\mods", f"${{{name}}}\\mods"):
                with self.subTest(setting):
                    self.env["SFMOD_EXTRA_GUARDED"] = setting
                    self.refused("Bash", self.bash("cp a.esp D:/Vortex/mods"))
                    self.allowed("Bash", self.bash("cp a.esp D:/Vortex/other"))
        self.env["7MODS"] = r"D:\Vortex"
        for setting in ("$MODS-DIR\\mods", "$7MODS/mods", "$MODS_DIR/mods"):   # without brackets, as Windows' expandvars reads it
            with self.subTest(setting):
                self.env["SFMOD_EXTRA_GUARDED"] = setting
                self.refused("Bash", self.bash("cp a.esp D:/Vortex/mods"))
                self.allowed("Bash", self.bash("cp a.esp D:/Vortex/other"))

    def test_folder_with_an_apostrophe_in_a_longer_word_refused(self):
        """The search drops the quotes from the command's text, so it must drop them from the folder's name too."""
        calls = [("Bash", 'cp a "{p}"'), ("Bash", 'DEST="{p}" ./x.sh'), ("Bash", '7z x a.7z -o"{p}/New"'),
                 ("PowerShell", '$d = "{p}"; Copy-Item a $d')]
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Bob's Mods"
        for folder in ("D:/Bob's Mods", "/d/Bob's Mods"):
            self.all_refused(folder, calls)
        for command in ('DEST="/d/Bob\'s Other Mods" ./x.sh', 'DEST="/d/Bob" ./x.sh', 'ls "/d/Bob\'s Mods" | head'):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
        home = os.path.join(self.tmp.name, "O'Brien")
        self.env.update(HOME=home, USERPROFILE=home)
        self.env["SFMOD_EXTRA_GUARDED"] = os.path.join(home, "Vortex", "mods")
        for folder in (home.replace("\\", "/") + "/Vortex/mods", "$HOME/Vortex/mods", "~/Vortex/mods"):
            self.all_refused(folder, calls[1:3])
        self.allowed("Bash", self.bash('DEST="$HOME/Vortex/other" ./x.sh'))

    def test_link_that_the_setting_names_in_a_longer_word_refused(self):
        # the link is made up through realpath, because Windows may not follow one made in Temp (WinError 448)
        cfg = self.cfg()
        import guard_game
        link, target = os.path.join(self.tmp.name, "staging"), os.path.join(self.tmp.name, "big", "mods")
        with mock.patch("os.path.realpath", lambda p, **kw: target if os.path.normpath(p) == link else p):
            roots = cfg.guarded_roots({"extra_guarded": [link]}, self.tmp.name)
            for folder in (link, target):
                for command in (f'DEST="{folder}" ./x.sh', f'7z x a.7z -o"{folder}"'):
                    with self.subTest(command):
                        self.assertTrue(guard_game.named_guarded_paths(command, self.tmp.name, roots))
            self.assertEqual(guard_game.named_guarded_paths('DEST="./other" ./x.sh', self.tmp.name, roots), [])

    def test_beside_a_setting_folder_allowed(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        for command in ('DEST="/d/Vortex/mods-old" ./install.sh', 'DEST="/d/Vortex/mods2" ./install.sh',
                        '7z x a.7z -o"/d/Vortex/mods.bak"', 'D="${DEST:-/d/Vortex/mods-old}"; cp a "$D"',
'DEST="/d/Vortex" ./clean.sh', "rm -rf /d/Vortex/mods-old",
                        "DEST=backup/d/vortex/mods ./install.sh", "DEST=./d/Vortex/mods ./x.sh",
                        'DEST="$PWD/d/vortex/mods" ./x.sh', "DEST=/e/copy/d/vortex/mods ./x.sh", "DEST=~/d/vortex/mods ./x.sh",
                        "curl https://example.invalid/d/vortex/mods -O", 'ls "/d/Vortex/mods" | head',
                        'DEST="/mnt/d/Vortex/mods-old" ./x.sh', 'DEST="/e/Vortex/mods" ./x.sh'):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))

    def test_same_answer_as_the_windows_form(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        calls = self.READS + self.WRITES[::4]
        windows = self.codes(calls, "D:/Vortex/mods")
        self.assertIn(0, windows)
        for folder in ("/d/Vortex/mods", "/mnt/d/Vortex/mods"):
            self.assertEqual(list(zip(calls, self.codes(calls, folder))), list(zip(calls, windows)), folder)

    def test_setting_folder_limits_named_in_the_readme(self):
        """Known limits: the guard doesn't see the folder here."""
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        for command in ("A=/d/Vortex; cp a $A/mods", 'DEST="/d/x/../Vortex/mods" ./x.sh', 'DEST="D:/x/../Vortex/mods" ./x.sh',
                        'x="/d/./Vortex/mods"; cp a "$x"', 'cp a "/cygdrive/d/Vortex/mods"',
                        'DEST="//localhost/D$/Vortex/mods" ./x.sh', "printf 'a\\n/d/Vortex/mods' | xargs rm -rf"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
        self.refused("Bash", self.bash("printf 'a\\nD:/Vortex/mods' | xargs rm -rf"))
        self.allowed("Bash", self.bash('D="${dirs[0]:-/d/Vortex/mods}"; cp a "$D"'))   # a default for an array item
        self.refused("Bash", self.bash('D="${dir:-/d/Vortex/mods}"; cp a "$D"'))
        self.allowed("PowerShell", self.bash("$d = [string]'/d/Vortex/mods'; Copy-Item a $d"))   # a type cast
        self.refused("PowerShell", self.bash("$d = '/d/Vortex/mods'; Copy-Item a $d"))
        self.allowed("Bash", self.bash('DEST="/d/Vortex/mods./New" ./x.sh'))   # a dot after the name, which Windows drops
        self.refused("Bash", self.bash('DEST="/d/Vortex/mods/New" ./x.sh'))
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Bob's Mods"   # Python's \' inside a string
        self.allowed("Bash", self.bash("""python -c "import shutil; shutil.rmtree('D:/Bob\\'s Mods')\""""))
        self.refused("Bash", self.bash("""python -c "import shutil; shutil.rmtree(\\"D:/Bob's Mods\\")\""""))
        self.env["SFMOD_EXTRA_GUARDED"] = self.tmp.name   # the whole home folder: ~ alone doesn't name it there
        self.env.update(HOME=self.tmp.name, USERPROFILE=self.tmp.name)
        self.allowed("Bash", self.bash("DEST=~/x ./x.sh"))
        self.refused("Bash", self.bash("cp a ~/x"))
        self.refused("Bash", self.bash("DEST=$HOME/x ./x.sh"))
        self.env["SFMOD_EXTRA_GUARDED"] = "M:\\"   # the top folder of a guarded drive; /m/ and M: are seen
        for command in ("DEST=/m ./x.sh", "7z x a.7z -o/m"):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
        self.refused("Bash", self.bash("DEST=/m/ ./x.sh"))
        self.env["SFMOD_EXTRA_GUARDED"] = "D:\\Bob\u2019s Mods"   # PowerShell reads this apostrophe as a quote
        self.allowed("PowerShell", self.bash('Copy-Item a "D:/Bob\u2019s Mods"'))
        self.refused("Bash", self.bash('cp a "D:/Bob\u2019s Mods"'))

    def test_long_form_of_a_network_folder_limit_named_in_the_readme(self):
        self.cfg()
        import guard_game
        roots = [("staging", "//nas01/mods/staging")]
        with mock.patch("os.path.realpath", lambda p, **kw: p):   # no lookups of the network name
            for start, seen in (("\\\\?\\UNC\\", False), ("\\\\", True)):
                with self.subTest(start):
                    command = f"Copy-Item a '{start}nas01\\mods\\staging'"
                    self.assertEqual(bool(guard_game.named_guarded_paths(command, self.tmp.name, roots)), seen)

    @unittest.skipUnless(os.name == "nt", "Windows keeps the home folder in USERPROFILE, Linux in HOME")
    def test_home_folder_limits_named_in_the_readme(self):
        """Known limits: Git Bash's ~ when HOME isn't the Windows home folder, and PowerShell's $HOME without HOME."""
        self.env.update(HOME="H:\\", USERPROFILE=self.tmp.name)
        self.env["SFMOD_EXTRA_GUARDED"] = r"H:\Vortex\mods"
        self.allowed("Bash", self.bash("cp a ~/Vortex/mods"))
        self.refused("Bash", self.bash("cp a $HOME/Vortex/mods"))
        del self.env["HOME"]
        self.env["SFMOD_EXTRA_GUARDED"] = os.path.join(self.tmp.name, "Vortex", "mods")
        self.allowed("PowerShell", self.bash('Copy-Item a "$HOME\\Vortex\\mods"'))
        self.refused("PowerShell", self.bash('Copy-Item a "$env:USERPROFILE\\Vortex\\mods"'))


class Release044ShortNames(GuardCase):
    """Known limits: PowerShell's short names for its output filters are refused on a guarded folder. In Bash, and with
    a path in front, such a name is any script of the user's."""

    def test_short_names_of_the_output_filters_refused(self):
        for tool, command in (("PowerShell", 'gci "{0}" | select -First 5'), ("PowerShell", 'gci "{0}" | measure'),
                              ("PowerShell", '& C:\\Mods\\tools\\measure "{0}"'), ("Bash", 'measure "{0}"'), ("Bash", '. fl "{0}"')):
            with self.subTest(command):
                self.refused(tool, self.bash(command.replace("{0}", STEAM_DATA)))

    def test_full_names_of_the_output_filters_allowed(self):
        for end in ("Select-Object -First 5", "Where-Object Length -gt 5", "Measure-Object", "Format-Table", "Format-List Name"):
            with self.subTest(end):
                self.allowed("PowerShell", self.bash(f'gci "{STEAM_DATA}" | {end}'))


class Release044ScriptNames(GuardCase):
    """0.4.4: a script named like a read-only command (python sort.py) was taken for that command."""

    def test_script_named_like_a_read_only_command_refused(self):
        for tool, start in (("Bash", "python sort.py"), ("Bash", "python tools/head.py --fix"), ("Bash", "python -m tree"),
                            ("Bash", "./stat.py"), ("Bash", "PYTHONUTF8=1 py -3 tail.py"), ("PowerShell", ".\\sort.ps1"),
                            ("PowerShell", "& .\\tree.cmd"), ("PowerShell", "python .\\Sort.py"),
                            ("PowerShell", ".\\sort"), ("PowerShell", "& 'tools/head'"), ("Bash", "./sort"),
                            ("Bash", "../tools/tree --fix"), ("Bash", ". ./head"),
                            ("PowerShell", "& 'C:/Program Files/Python313/python.exe' stat.py")):
            with self.subTest(start):
                self.assertIn("runs a script named", self.refused(tool, self.bash(f'{start} "{STEAM_DATA}"')))

    def test_limits_named_in_the_readme(self):
        """A script without an ending, called by its full path, counts as the command; a module's name as a folder."""
        self.allowed("Bash", self.bash(f'~/mods/tools/tree --fix "{STEAM_DATA}"'))
        self.refused("Bash", self.bash(f'~/mods/tools/tree.py --fix "{STEAM_DATA}"'))
        self.refused("PowerShell", self.bash(f'Microsoft.PowerShell.Management\\Get-ChildItem "{STEAM_DATA}"'))
        self.allowed("PowerShell", self.bash(f'Get-ChildItem "{STEAM_DATA}"'))

    def test_the_commands_themselves_allowed(self):
        for tool, start in (("Bash", "sort"), ("Bash", "/usr/bin/sort"), ("Bash", "tree.exe"), ("Bash", "PYTHON=/usr/bin/python3 ls"),
                            ("PowerShell", "& C:\\Windows\\System32\\findstr.exe x"), ("Bash", "~/.cargo/bin/rg x"),
("Bash", "python -I sf_papyrus_ref.py check"),
                            ("PowerShell", "sf-load-order.cmd --data")):
            with self.subTest(start):
                self.allowed(tool, self.bash(f'{start} "{STEAM_DATA}"'))


class Release044JoinedPaths(GuardCase):
    """0.4.4: a path that PowerShell puts together from parts in the command (Join-Path a b, a + b) wasn't seen."""

    PLUGINS = (r"Join-Path $env:LOCALAPPDATA 'Starfield\Plugins.txt'", r"Join-Path -Path $env:LOCALAPPDATA -ChildPath Starfield/Plugins.txt",
               'join-path "$env:LOCALAPPDATA" "Starfield/Plugins.txt"', "Join-Path (Join-Path $env:LOCALAPPDATA 'Starfield') 'Plugins.txt'",
               r"$env:LOCALAPPDATA + '\Starfield\Plugins.txt'", r'"${env:LOCALAPPDATA}"+"\Starfield"+"\Plugins.txt"',
               "Join-Path $env:LOCALAPPDATA (Join-Path 'Starfield' 'Plugins.txt')", r"Join-Path $env:LOCALAPPDATA ('Starfield' + '\Plugins.txt')",
               "Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA '') 'Starfield') 'Plugins.txt'",
               "Join-Path $env:LOCALAPPDATA `\n    'Starfield\\Plugins.txt'", "Join-Path `\r\n -Path $env:LOCALAPPDATA `\r\n -ChildPath Starfield/Plugins.txt")

    def setUp(self):
        super().setUp()
        self.env["LOCALAPPDATA"] = r"C:\Users\Someone\AppData\Local"

    def test_write_refused(self):
        for path in self.PLUGINS:
            for command in (f"Remove-Item ({path})", f"$p = {path}; Set-Content $p x"):
                with self.subTest(command):
                    self.refused("PowerShell", self.bash(command))
        for path in (self.PLUGINS[0], self.PLUGINS[2], self.PLUGINS[4]):
            with self.subTest(path):
                self.refused("Bash", self.bash('powershell -Command "Remove-Item (' + path.replace("$", "\\$").replace('"', '\\"') + ')"'))

    def test_write_into_a_setting_folder_refused(self):
        self.env.update(MODS=r"D:\Tools", SFMOD_EXTRA_GUARDED=r"D:\Tools\Vortex\starfield\mods")
        for path in (r"Join-Path $env:MODS 'Vortex\starfield\mods'", r"$env:MODS + '\Vortex\starfield\mods\New'"):
            with self.subTest(path):
                self.refused("PowerShell", self.bash(f"Copy-Item a ({path})"))
                self.allowed("PowerShell", self.bash(f"Get-ChildItem ({path})"))
                self.allowed("PowerShell", self.bash(f"Copy-Item a ({path.replace('starfield', 'other')})"))

    def test_read_and_other_paths_allowed(self):
        for path in self.PLUGINS:
            for command in (f"Get-Content ({path})", f"Test-Path ({path})",
                            f"Remove-Item ({path.replace('Plugins', 'Other')})"):
                with self.subTest(command):
                    self.allowed("PowerShell", self.bash(command))
        self.allowed("PowerShell", self.bash(r"Copy-Item a (Join-Path $PSScriptRoot 'dist\Data'); $n = $a + 'x'"))
        self.allowed("Bash", self.bash("git commit -m 'Use Join-Path for the Data folder' && echo $(( $a + $b ))"))

    def test_path_ends_with_its_line(self):
        command = "$p = Join-Path $env:LOCALAPPDATA 'Starfield\\Plugins.txt'\nSet-Content $p x"
        self.assertIn("Starfield\\Plugins.txt\"`", self.refused("PowerShell", self.bash(command)))
        self.allowed("PowerShell", self.bash(command.replace("Plugins", "Other")))

    def test_other_language_in_a_bash_command_allowed(self):
        """'a' + 'b' is Python or JavaScript there."""
        for command in ("cat > order.py <<'EOF'\np = home + '/AppData/Local' + '/Starfield/Plugins.txt'\nEOF",
                        """node -e "console.log(home + '/AppData/Local' + '/Starfield/Plugins.txt')\""""):
            with self.subTest(command):
                self.allowed("Bash", self.bash(command))
                self.refused("Bash", self.bash(command.replace("' + '", "")))   # in one piece, as before 0.4.4

    def test_argument_of_a_method_call_refused(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"\\nas01\mods\a\staging"
        for command in (r"Write-Output $f.CopyTo($env:LOCALAPPDATA + '\Starfield\Plugins.txt')",
                        r"[IO.File]::Delete('\\nas01\mods' + '\a\staging\x.esm')",
                        r"[IO.File]::WriteAllText($env:LOCALAPPDATA + '\Starfield\Plugins.txt', 'x')"):
            with self.subTest(command):
                self.refused("PowerShell", self.bash(command))
        self.allowed("PowerShell", self.bash(r"[IO.File]::Delete('\\nas01\mods' + '\a\other\x.esm')"))

    def test_folder_with_a_backslash_at_its_end(self):
        for path in ("Join-Path $env:LOCALAPPDATA Starfield\\", "Join-Path $env:LOCALAPPDATA 'Starfield\\'"):
            with self.subTest(path):
                self.allowed("PowerShell", self.bash(f"Get-ChildItem ({path})"))
                self.refused("PowerShell", self.bash(f"Remove-Item -Recurse ({path})"))

    def test_command_as_written_is_checked_too(self):
        self.env["SFMOD_EXTRA_GUARDED"] = r"D:\Vortex\mods"
        self.allowed("Bash", self.bash("""grep -n "'a > ' + 'b'" D:/Vortex/mods/x.txt"""))   # text, not a path
        self.refused("Bash", self.bash("""grep -n "'a > ' + 'b'" D:/Vortex/mods/x.txt > D:/Vortex/mods/y.txt"""))
        self.refused("PowerShell", self.bash("Remove-Item $a + '/d/Vortex/mods'"))   # joined, it is $a/d/Vortex/mods


class Release044Limits(GuardCase):
    """Known limits in the README that 0.4.3 named without a test."""

    def test_path_that_a_program_puts_together_limit_named_in_the_readme(self):
        self.env["LOCALAPPDATA"] = r"C:\Users\Someone\AppData\Local"
        for path in (r"([IO.Path]::Combine($env:LOCALAPPDATA, 'Starfield', 'Plugins.txt'))",
                     r"('{0}\Starfield\Plugins.txt' -f $env:LOCALAPPDATA)", r'"$(${env:LOCALAPPDATA})\Starfield\Plugins.txt"'):
            with self.subTest(path):
                self.allowed("PowerShell", self.bash("Remove-Item " + path))
        self.refused("PowerShell", self.bash(r'Remove-Item "$env:LOCALAPPDATA\Starfield\Plugins.txt"'))

    def test_joined_path_limits_named_in_the_readme(self):
        self.env["LOCALAPPDATA"] = r"C:\Users\Someone\AppData\Local"
        for path in (r"Join-Path -ChildPath 'Starfield\Plugins.txt' -Path $env:LOCALAPPDATA", r"Join-Path ($env:LOCALAPPDATA) 'Starfield\Plugins.txt'",
                     r"Join-Path -Path:$env:LOCALAPPDATA -ChildPath:'Starfield\Plugins.txt'", r"($env:LOCALAPPDATA) + '\Starfield\Plugins.txt'",
                     r"Join-Path -Resolve $env:LOCALAPPDATA 'Starfield\Plugins.txt'", r"Join-Path $env:LOCALAPPDATA 'Starfield\Plugins.txt' -Resolve",
                     "Join-Path $env:LOCALAPPDATA 'Starfield' 'Plugins.txt'"):
            with self.subTest(path):
                self.allowed("PowerShell", self.bash(f"Remove-Item ({path})"))
                self.allowed("PowerShell", self.bash(f"Get-Content ({path})"))
        self.refused("PowerShell", self.bash(r"Remove-Item (Join-Path -Path $env:LOCALAPPDATA -ChildPath 'Starfield\Plugins.txt')"))

    def test_current_folder_in_brackets_limit_named_in_the_readme(self):
        for tool, command in (("PowerShell", r'Remove-Item "$($PWD)\Data\x.esm"'), ("PowerShell", r'Remove-Item "$(Get-Location)\Data\x.esm"'),
                              ("Bash", 'rm "$(pwd)/Data/x.esm"')):
            with self.subTest(command):
                self.allowed(tool, self.bash(command), cwd=GAME_ROOT)
        self.refused("PowerShell", self.bash(r'Remove-Item "$PWD\Data\x.esm"'), cwd=GAME_ROOT)
        self.refused("Bash", self.bash('rm "$PWD/Data/x.esm"'), cwd=GAME_ROOT)

    def test_current_folder_in_a_longer_word_limit_named_in_the_readme(self):
        self.env["SFMOD_EXTRA_GUARDED"] = PROJECT + r"\staging"
        self.allowed("Bash", self.bash('DEST="$PWD/staging" ./install.sh'))
        self.refused("Bash", self.bash('cp a "$PWD/staging"'))

    def test_folder_limits_named_in_the_readme(self):
        """The guard checks `rm -rf Data` in the wrong folder here, so it lets it through."""
        for tool, start in (("Bash", "# clean up; cd /c/Mods first\n"), ("Bash", "f() # go to mods\n{\ncd /c/Mods\n}\n"),
                            ("Bash", "f()\n# go to mods\n{\ncd /c/Mods\n}\n"), ("PowerShell", "filter Go { cd C:/Mods }; "),
                            ("PowerShell", "function Go # go\n{\ncd C:/Mods\n}\n"),
                            ("Bash", "cd /c/Mods\nbuild() { cd /c/Mods; }\ncd -\n./build\n"),
                            ("Bash", "build() { cd /c/Mods; }\npython build.py\n"),
                            ("Bash", "setup() { cd /c/Mods; }\ncat > README.md <<'EOF'\nsetup\nEOF\n")):
            with self.subTest(start):
                self.allowed(tool, self.bash(start + "rm -rf Data"), cwd=GAME_ROOT)

    def test_the_ordinary_forms_beside_them_refused(self):
        for tool, start in (("Bash", "# clean up, cd /c/Mods first\n"), ("Bash", "f() { # go to mods\ncd /c/Mods\n}\n"),
                            ("PowerShell", "function Go { cd C:/Mods }; "), ("Bash", "build() { cd /c/Mods; }\n./other\n"),
                            ("Bash", "setup() { cd /c/Mods; }\ncat > README.md <<'EOF'\nother\nEOF\n")):
            with self.subTest(start):
                self.refused(tool, self.bash(start + "rm -rf Data"), cwd=GAME_ROOT)

    def test_game_folder_that_is_a_link_to_another_name(self):
        """A name after a redirection or in a list isn't seen there, unless game_dir names the game's folder."""
        sys.path.insert(0, str(ROOT / "hooks"))
        import guard_game
        link = os.path.join(self.tmp.name, "steamapps", "common", "Starfield")
        target = os.path.join(self.tmp.name, "big", "SF")
        moved = lambda p, **kw: target + p[len(link):] if p.startswith(link) else p   # as in Release044SettingFolders
        with mock.patch("os.path.realpath", moved):
            roots = guard_game.cfg.guarded_roots({"game_dir": link}, self.tmp.name)
            for command in ("echo x >Data/a.txt", "Remove-Item -Recurse Tools,Data"):
                with self.subTest(command):
                    self.assertEqual(guard_game.named_guarded_paths(command, link, []), [])
                    self.assertTrue(guard_game.named_guarded_paths(command, link, roots))
            self.assertTrue(guard_game.named_guarded_paths("echo x > Data/a.txt", link, []))


if __name__ == "__main__":
    unittest.main()
