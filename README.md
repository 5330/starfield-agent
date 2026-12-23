# starfield-agent

starfield-agent is a Claude Code plugin that teaches your AI assistant how to make Starfield mods the careful way.
It adds fifteen skills (start, build, rebuild, evaluate, test and release a mod, and check a load order or build a conflict patch), two guard hooks that keep the
assistant out of your game's `Data` and saves folders and keep Bethesda's files out of your commits, and a Papyrus
lookup server, all built on free public modding tools.

Install it from inside Claude Code with these two commands:

```
/plugin marketplace add taosecurity/starfield-agent
/plugin install starfield-agent@starfield-agent
```

Then run the first-use skill, which finds your game, your saves and your mod manager and checks which tools you have:

```
/starfield-agent:setup
```

For AI assistants: step-by-step instructions are in [AGENTS.md](AGENTS.md).

Until version 0.2.0 this plugin was called starfield-modding. If you installed it under that name:

1. Remove it with `/plugin uninstall starfield-modding@starfield-modding`, then remove its marketplace with
   `/plugin marketplace remove starfield-modding`.
2. Install starfield-agent with the commands above.
3. If you set plugin options for the old plugin (game folder, saves folder, sf-papyrus-ref folder), set them again
   with `/plugin configure starfield-agent@starfield-agent`. Options don't move to the new name.

Your settings files keep working: the old `starfield-modding.json` files are still read (see
[Settings](#settings) for the rules).

## Example

The guard hook refuses a write into the game's `Data` folder, and lets a read-only check of the same folder through
(each line is one hook call, as Claude Code makes it; exit 2 means refused):

```
> python -I hooks/guard_game.py < write-into-data.json
starfield-agent guard: refused to change C:/Program Files (x86)/Steam/steamapps/common/Starfield/Data/MyMod.esm, because it is in the game's Data folder (Steam).
Copy the file in yourself or install it with your mod manager; the agent only reads these folders. To guard more folders or point at a moved install, see the starfield-agent README, "Settings".
exit 2

> python -I hooks/guard_game.py < sf-mod-check-on-data.json
exit 0
```

The plugin's own self-test, run from the plugin folder:

```
> python -I selftest.py
...
----------------------------------------------------------------------
Ran 414 tests in 647.425s

OK (skipped=2)
selftest: 414 tests, OK
Validating marketplace manifest: ...\starfield-agent\.claude-plugin\marketplace.json
...
✔ Validation passed
selftest: claude plugin validate OK
RESULT: OK
```

A few tests run only where the system allows them (folder links, short names, an installed sf-papyrus-ref), so
the number skipped differs from one PC to another.

## What you get

| Skill | Use it when |
|---|---|
| `setup` | First use, or a tool or path seems missing. Finds the game, saves and mod manager, saves the settings, lists the tools. |
| `new-mod` | You want to start a new mod. Picks safe names and makes the project folder, git, notes and a builder. |
| `build-mod` | You want a test zip. Compiles Papyrus (optimize, never release), writes the plugin, packs and checks it. |
| `rebuild-mod` | You want to fix or remake another author's mod. Permission first, then proper code and credit. |
| `make-prop` | You want a new 3D object in your mod. Models it with a Blender script, exports it and points your record at it, without the Creation Kit. |
| `evaluate-mod` | You want to know what a mod does, or what changed in an update, and whether it touches your mods. |
| `test-plan` | Before a test session. Writes a plan for a new character with log checks. |
| `log-review` | After a test session. Reads the logs and drafts a result per mod. |
| `release-check` | Before an upload to Nexus Mods or Bethesda Creations. You do the upload yourself. |
| `patch-day` | After a game update. Checks SFSE plugins, your mods and your load order. |
| `load-order` | You want to check, sort or improve a load order. Runs sf-load-order and says what to fix first; you apply any change. |
| `conflict-patch` | You want to know which mods change the same records, or to build or check a conflict patch with sf-mod-check. |
| `logging-rules` | Writing or reviewing Papyrus. `Debug.Trace` lines, a debug option and README logging text. |
| `game-code-rules` | Before any commit, release or post that carries code. What may and may never be shared. |
| `wrap-up` | End of a session. Updates `NOTES.md` and commits finished work. |

Call a skill by name, such as `/starfield-agent:build-mod`, or just ask ("build my mod"); the assistant loads the
matching skill by itself.

Two hooks run before every file edit and shell command:

- **The Data and saves guard** refuses any change to the game's `Data` folder, the `Data` folder in Documents (where
  the game keeps downloaded Creations), the saves folder, `Plugins.txt` and `ContentCatalog.txt`. Plain reading
  commands and the read-only modes of the modding tools still work there.
- **The game-code guard** refuses `git add`, `git commit`, `git push`, `gh release`, `gh gist` and
  `gh repo create --push` when they would carry
  official plugins or archives, the game or Creation Kit executables, official script sources, saves, sf-mod-check
  triage reports, or Ghidra and IDA databases. It asks you first when a file looks like decompiler
  output, or when it can't check everything the command sends.

The **papyrus-ref MCP server** lets the assistant look up Papyrus functions and events with
[sf-papyrus-ref](https://github.com/taosecurity/sf-papyrus-ref) instead of recalling them from memory.

## Install

You need [Claude Code](https://code.claude.com) (written against 2.1.330) and Python 3.11 or newer, because the hooks
are small Python scripts.

If you don't have it, install the current Python 3 from [python.org](https://www.python.org/downloads/). On the first screen of the
installer, tick **Add python.exe to PATH**. To check that it worked, open a new Command Prompt and type
`python --version`. It should print a version number.

Installing the plugin needs nothing else. What you need later depends on what you do:

- **Your first build:** git, the .NET 10 SDK, [sf-mod-build](https://github.com/taosecurity/sf-mod-build/releases),
  [sf-mod-check](https://github.com/taosecurity/sf-mod-check/releases) and, for its script compiler and archive packer,
  the Creation Kit. The Creation Kit is a separate free install on Steam ("Starfield: Creation Kit").
- **Everything else** in "The modding tools" below: when a skill asks for it.

Then, inside Claude Code, run the two `/plugin` commands at the top of this page. From a terminal the same is:

```
claude plugin marketplace add taosecurity/starfield-agent
claude plugin install starfield-agent@starfield-agent
```

To see what it added, run `claude plugin details starfield-agent@starfield-agent` (it lists the fifteen skills,
the hooks and the MCP server). Restart Claude Code, then run `/starfield-agent:setup`. If Python is missing, the guard hooks refuse every call they
cover, on purpose, so install Python first.

## The modding tools

The skills call these free tools. None of them is needed to install the plugin; the `setup` skill tells you which
ones are missing and how to get each one. Versions are the ones the skills were written against; a newer one is fine.

- [sf-mod-check](https://github.com/taosecurity/sf-mod-check) 0.36.0: checks plugins, conflicts and release zips, and looks up records, text, cells and scenes.
- [sf-mod-build](https://github.com/taosecurity/sf-mod-build) 0.12.0 and [BuildKit](https://github.com/taosecurity/BuildKit) 0.10.2: build a mod.
- [sf-pex-tools](https://github.com/taosecurity/sf-pex-tools) 0.5.2: compares compiled scripts and reads archives.
- [sf-load-order](https://github.com/taosecurity/sf-load-order) 0.5.4: checks a load order.
- [sf-cut-check](https://github.com/taosecurity/sf-cut-check) 0.3.3: finds cut content (optional).
- [sf-test-plan](https://github.com/taosecurity/sf-test-plan) 0.6.1: writes test plans.
- [sf-papyrus-ref](https://github.com/taosecurity/sf-papyrus-ref) 0.4.1: Papyrus lookups and the MCP server.
- [sf-patch-day](https://github.com/taosecurity/sf-patch-day) 0.9.1: checks mods after a game update.
- [sf-log-collector](https://github.com/taosecurity/sf-log-collector) 2.2.0 and [papyrus-log-check](https://github.com/taosecurity/papyrus-log-check) 0.6.3: gather and read test logs.
- [sf-save-health](https://github.com/taosecurity/sf-save-health) 0.8.5 and [sf-save-reader](https://github.com/taosecurity/sf-save-reader) 0.7.2: check saves after a test.

For `make-prop` you also need [Blender](https://www.blender.org) and
[Starfield Geometry Bridge](https://github.com/SesamePaste233/StarfieldMeshConverter) 1.5.3. Its scripts come with this
plugin, in `tools/`.

## Words used here

- **Plugin:** a mod's data file (`.esm`, `.esp` or `.esl`). It adds or changes records in the game. (Claude Code
  also calls its add-ons "plugins"; this README says "the plugin" for starfield-agent itself.)
- **Load order:** the order the game loads plugins in. When two plugins change the same record, the one loaded later wins.
- **Papyrus:** Starfield's scripting language. Scripts are written as `.psc` source files and compiled into `.pex`
  files that the game runs.
- **BA2:** Bethesda's archive format. Mods pack their scripts, models and textures into `.ba2` files.
- **SFSE:** the Starfield Script Extender, which loads `.dll` plugins that add features the game lacks.
- **Creation Kit (CK):** Bethesda's official editor for making Starfield mods.
- **Skill:** a set of instructions the assistant loads when a task matches it.
- **Hook:** a small program Claude Code runs before a tool call; it can refuse the call.
- **MCP (Model Context Protocol):** a standard way for AI assistants to call a tool.

## Settings

The guard knows the usual folders by their shape, wherever they are: any Steam library's
`steamapps\common\Starfield\Data`, Game Pass `XboxGames\Starfield\Content\Data` on any drive,
`Documents\My Games\Starfield\Saves` and `Documents\My Games\Starfield\Data`, where the game keeps the Creations you
download in its Creations menu (both also under OneDrive and in a Proton prefix), the Game Pass save container
`%LOCALAPPDATA%\Packages\BethesdaSoftworks.ProjectGold_*`, and `%LOCALAPPDATA%\Starfield\Plugins.txt`. Settings are
only needed for a moved install, for extra folders, and to name the sf-papyrus-ref folder.

Each setting is read from the first place that has it:

1. Environment variables: `SFMOD_GAME_DIR`, `SFMOD_SAVES_DIR`, `SFMOD_EXTRA_GUARDED` (folders separated by `;`) and
   `SF_PAPYRUS_REF`.
2. The plugin's options, which Claude Code offers when you enable the plugin: game folder, saves folder and
   sf-papyrus-ref folder. They reach the guard hooks and the papyrus-ref MCP server. To set them without the
   dialog, run `claude plugin configure starfield-agent@starfield-agent` to see them, and pipe a JSON object
   such as `{"papyrus_ref": "C:\\Tools\\sf-papyrus-ref-0.1.0"}` into the same command with `--values-stdin`.
3. The project's `.claude/starfield-agent.json`. It can't set `papyrus_ref`, because that setting names a program
   to run and a project you download could ship its own file; the guard ignores it there and says so.
4. Your own `starfield-agent.json`: `%APPDATA%\starfield-agent\` on Windows, `~/.config/starfield-agent/`
   on Linux and macOS. The `setup` skill writes this file after you agree.

   Until 0.2.0 the plugin was called starfield-modding. The old `starfield-modding.json` next to each file is read too, after both new files: its guarded folders add up with the rest (to unguard a folder, remove it from the old file too, or delete the old file), and its other values count only where neither new file sets them. A project's old file can't set `papyrus_ref` either.

The folder settings (`game_dir`, `saves_dir`, `extra_guarded`) add up instead: every folder named in any of these
places is guarded, so a project's settings file can add folders but never take one away. An empty option, or one
still showing a placeholder such as `${user_config.papyrus_ref}`, counts as not set.

If a settings file is damaged (a comma after the last entry is the usual slip), the guard can't tell which folders
it names. Until the file is fixed, the guard refuses every change and every command that isn't plain reading, and
names the file and, for a JSON mistake, the line and column. The assistant may still edit that file to fix it.
A file that has the same folder setting twice counts as damaged too, because JSON keeps only the last one: put all
extra folders in one `extra_guarded` list. Of any other setting named twice, the last one counts.

The settings file looks like this (leave out what you don't need):

```json
{
  "game_dir": "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Starfield",
  "saves_dir": "C:\\Users\\<you>\\Documents\\My Games\\Starfield\\Saves",
  "extra_guarded": ["C:\\Users\\<you>\\AppData\\Roaming\\Vortex\\starfield\\mods"],
  "papyrus_ref": "C:\\Tools\\sf-papyrus-ref-0.1.0",
  "mod_manager": {"kind": "vortex", "path": "C:\\Users\\<you>\\AppData\\Roaming\\Vortex\\starfield\\mods"}
}
```

- `game_dir`: the folder holding `Starfield.exe`. Its `Data` folder is guarded.
- `saves_dir`: a saves folder in an unusual place. It is guarded.
- `extra_guarded`: more folders to guard, such as Vortex's staging folder (`%APPDATA%\Vortex\starfield\mods` unless
  you changed it) or Mod Organizer 2's `overwrite` folder.
- `papyrus_ref`: the folder holding `sf_papyrus_ref.py` (or that file itself), for the MCP server and the
  official-script check. It must be a full path once its variables are filled in, or the setting is ignored, with a
  note.
- `mod_manager`: `{"kind": "mo2" | "vortex" | "none", "path": ...}`, used by the skills.

A path can hold an environment variable (`${VAR}/...` or `%VAR%\...`). The variable must be set when Claude Code
starts. A folder whose variable isn't set is not guarded, and the game-code guard shows a note that names the setting
and the variable when it checks a `git` or `gh` upload. It gives no note for a plain `$VAR` that isn't at the start
of the path, or for a `${VAR}` or `%VAR%` whose name holds anything but letters, digits and underscores.

Write each folder with its drive letter. With `\Mods`, the guard also refuses harmless commands on a project's own
`build/mods`.

With Mod Organizer 2, the real `Data` folder stays clean because MO2 shows the game a virtual one; the guard still
covers the real one. With Vortex, you drop the finished zip onto Vortex yourself.

## The Papyrus lookup server

Download [sf-papyrus-ref](https://github.com/taosecurity/sf-papyrus-ref/releases), unzip it, and put its folder in your own
settings file (`papyrus_ref`; a project's settings file can't set it), the plugin option or in the `SF_PAPYRUS_REF` environment variable. Restart Claude Code; `/mcp` then lists
`papyrus-ref` with five tools such as `papyrus_lookup`.

Without sf-papyrus-ref, the server still starts but offers one tool, `papyrus_setup_help`, which tells the assistant
where to get it. Check what the launcher finds with:

```
> python -I mcp/papyrus_ref_launcher.py --find
papyrus-ref launcher: found C:\Tools\sf-papyrus-ref-0.1.0\sf_papyrus_ref.py (from environment variable SF_PAPYRUS_REF)
C:\Python313\python.exe -I C:\Tools\sf-papyrus-ref-0.1.0\sf_papyrus_ref.py mcp --quiet
```

(Folder names changed.) It exits 0 when it finds the tool and 1 when it doesn't (`not found`).

## Troubleshooting

- **A refused call:** the hooks write their reason to Claude Code (stderr). It starts with `starfield-agent guard:`
  (the Data and saves guard) or `starfield-agent game-code guard:` (the game-code guard).
  The assistant sees it and tells you. Start Claude Code with `claude --debug` to see every hook run.
- **The guards' log:** set the environment variable `SFMOD_HOOK_LOG` to a file path (for example
  `C:\Users\<you>\sfmod-hooks.log`) before you start Claude Code. Each hook run then adds lines saying what command
  it read, which guarded folders it found in it, and what it decided. It is off when the variable is unset.
- **Linux and macOS:** the hooks and the server run `python`. If your system has only `python3`, install the
  package that provides `python` (on Ubuntu and Debian, `python-is-python3`) or make a `python` link to `python3`.
  Without it the hooks can't start.
- **The MCP server:** run `python -I mcp/papyrus_ref_launcher.py --find` in the plugin folder (Claude Code keeps a copy
  under `~/.claude/plugins/cache/starfield-agent/starfield-agent/<version>`). Add `--log <file>` to copy the launcher's messages to a file. `/mcp` shows whether the
  server is connected.
- **A guard refuses something it shouldn't:** please open an issue with the command. Meanwhile you can run `/plugin`
  and disable starfield-agent.
- **Check the plugin itself:** `python -I selftest.py` in the plugin folder runs all tests and
  `claude plugin validate .`; add `--verbose` for each test's name, or `--no-claude` on a machine without Claude Code.

A shell guard reads the command's text. It follows `cd` and `Set-Location`, resolves relative paths and
wildcards, and refuses commands that name a guarded folder and run code inside the command (PowerShell `{ }` blocks,
`(...)` expressions and `.Method()` calls). The exception: `$($env:NAME)` and `$($HOME)` are read as the variable,
in any case of the letters, and in Bash too. Edits through the file tools have no such gap. When
the game-code guard can't list the files a `git` command would send, it asks you instead of letting it through.
A hook call the guards can't read (empty, no tool name, no command or path) is refused, never let through.

The game-code guard also asks about an upload it sees but doesn't check: one inside another command (`(git push)`,
`then git commit`, `bash -c '...'`), a `git` alias, and a repo named with `--git-dir`, `--work-tree` or `GIT_DIR`.
Written as a plain `git` or `gh` command of its own, it is checked.

The game-code guard also asks, and says how many it left out, when a command has more than 40 script names to look up,
a zip holds more than 5000 files, a wildcard matches more than 5000 files, or `sf-papyrus-ref` gives no clear answer.
When it lets a command through but checked less than usual (no `sf-papyrus-ref`, or more than 300 text files), it
shows a note.

## Known limits

**The guards catch ordinary mistakes. They are not a wall: don't rely on them as the only protection for the game's folders and saves.**

- The shell guard reads the command's text. A path built when the command runs (a variable, `${X:-Data}`, Bash's `$'...'` quoting, Bash's brace expansion such as `{Da,X}ta`, a script file the command runs) can get past it, and so can a command name split by quotes (`g''it`).
- **A folder that only a setting names** (`game_dir`, `saves_dir`, `extra_guarded`): the shell guard finds it in the command's text written as `D:\...`, `D:/...`, Git Bash's `/d/...`, WSL's `/mnt/d/...`, `~/...` or as the network folder. It doesn't see it written through an admin share (`\\localhost\D$\...`), `/cygdrive/d/...` or `\\?\UNC\...` (the Write tool too). Nor, inside a longer word or quoted text, with `..` or `.` in it, with a dot after its name in Git Bash form (`/d/Vortex/mods./New`), through a link to it that the setting doesn't name, after a written `\n` (`printf 'a\n/d/...'`), after a PowerShell type cast (`[string]'\\server\share'`), as `r\"...\"` inside single quotes in PowerShell, or as a Bash default for an array item or `$@` (`${dirs[0]:-/d/...}`). A backslash before the apostrophe of a folder's name in quoted code (`'D:/Bob\'s Mods'`) hides it too.
- **Rare setups and names** that hide a guarded folder: `~` when Git Bash's `HOME` isn't the Windows home folder; `DEST=~/x` when a setting guards the whole home folder; PowerShell's `$HOME` when the `HOME` variable isn't set (use `$env:USERPROFILE`); `DEST=/m` or `-o/m` when a setting guards the whole drive `M:`; in PowerShell, a folder with a curly apostrophe in its name.
- **A path put together.** The guard sees `Join-Path <a> <b>` and `<a> + <b>` in the command, but not `[IO.Path]::Combine(...)`, `'{0}\...' -f $env:LOCALAPPDATA`, a loop or a program that builds the path, `Join-Path` with three or more parts, with `-Resolve`, with `-ChildPath` before `-Path`, with a colon after the option's name (`-Path:<a>`) or with a variable in brackets of its own (`($env:X) + '...'`), three or more parts when an earlier one ends in a backslash (`$env:LOCALAPPDATA + '\Starfield\' + 'Plugins.txt'`), a `Join-Path` without brackets with something after it on the line (a `#` comment, `2>$null`), or the doubled `"$(${env:NAME})\..."`.
- **The current folder**, in the folder above a guarded one: `"$($PWD)\Data"`, `"$(Get-Location)\Data"`, `"$(pwd)/Data"` and, inside a longer word, `DEST="$PWD/staging" ./install.sh` aren't seen. `$PWD\Data` and plain `Data` are.
- A script without an ending that is named like a read-only command (`sort`, `tree`) counts as that command when it is called by its full path, through `~` or a variable (`"$PWD/tools/sort"`, `$PSScriptRoot`), or sourced by its bare name (`. sort <folder>`). Give it an ending, or call it as `./sort`.
- **Code beside a variable's brackets** isn't seen. In Bash: a variable named `home` or `env` that is given a command and run with `$($home)` or `$($env:x)`, or code inside `${env:...}`. In PowerShell: a bracket or brace joined to the text before it (`x(...)`, `x${env:a}(...)`, `$${env:x (...)}`). 0.4.3 refused all of these but `x(...)`.
- **Refused though harmless:** a folder whose name only starts like a guarded one, written as `D:/Vortex/mods-old` beside `D:\Vortex\mods` (`/d/Vortex/mods-old` passes); with a whole drive `M:` guarded, text such as `"item: x"` or `sed -i /m/d`; PowerShell's short names `select`, `where`, `measure`, `ft` and `fl` (write `Select-Object` and so on); a cmdlet with its module's name in front (`Microsoft.PowerShell.Management\Get-ChildItem`); and reading through a variable (`$p = Join-Path ...; Get-Content $p`): put the path straight into the reading command. `Join-Path` with the guarded file's name, run alone only to print the path, is refused too.
- An error inside the data guard refuses the command: the hook fails closed.
- The guards check Claude Code's file tools (Edit, Write, NotebookEdit) and shell tools (Bash, PowerShell and the commands of Monitor). They don't see a command that a skill runs while it loads (a line such as ``!`git status` `` in its `SKILL.md`), what another MCP server's tools change or send, or a file that Claude Code's Artifact tool publishes.
- The game-code guard doesn't see a `git` or `gh` command that a script, a build tool or `find -exec` runs, one built inside another command's text (`echo "$(git push)"`), one behind `sudo -u`, `env -u` or `wsl` with an option such as `-d` but no `--`, `git subtree push`, `git submodule foreach`, or a `git` alias when nothing in the command says add, commit or push (`git ci`). Nor does it see one in a Bash `case` branch, after `NAME=$(a command with spaces)` without quotes, in an assignment with `export`, `local`, `declare` or `+=` (`export out=$(git push)`) or with text before it (`out="v$(git push)"`), behind `env` or `xargs` with a quoted value (`xargs -d '\n' git add`), or in the text for a shell when the option isn't `-c` or a group that ends in `c` (`bash -ce '...'`, `powershell -NoProfile "..."` without `-Command`). Nor does it see one that PowerShell's `Start-Process` starts, or a `git push` with no space before the `}` when another block follows at once (`if($x){git push}else{exit}`).
- The game-code guard checks what is there before the command runs, and doesn't ask about the rest: an upload file it can't find (one named by a variable, such as `$zip` or `"$($env:TEMP)\MyMod.zip"`), a zip the same command builds, or a game file the same command copies in before `git add -A`. A later `git push` in a command of its own checks the commits. Build and copy first, then add or upload in the next command.
- The game-code guard doesn't read text that a gist gets from `<(a command)` or `<<<` in Bash.
- The game-code guard reads a line of a Bash here-document that starts like a command (`git push`, `then git push`) as one, so it can ask about it or refuse it. After a bit shift in quotes (`n="$((1<<20))"`), an apostrophe in a here-document can still hide the commands after it. So can a quote in one that starts after quoted words inside `"$( )"` (`"$(sed "s/a/b/" <<'EOF'`).
- The guards don't see what a wildcard matches after a quoted folder path with square brackets (`gh release upload v1 "C:/Mods/[SF] My Mod"/*.zip`). Name the file, or change to the folder first.
- In PowerShell, the game-code guard misses an upload with a `&` inside curly quotes before it, and doesn't check a file that `git commit` names with `~\`. Use straight quotes, and `~/` or the full path. It asks about a list (`@files`) only in a release or a gist: in `git commit @opts` or `gh repo create @opts`, write the options out. It doesn't see a list named with a scope (`@script:files`) or written out in the command (`@('a.zip','b.zip')`): name the files with spaces between them. It doesn't see a list with a redirection right after it either (`@files>$null`): put a space before the `>`.
- A `#` comment after a `gh release` command can get it refused when it names an official file and has a quote in it.
- In PowerShell, the guards still read two things as Git Bash does: `/tmp/...` is the Windows temp folder, and a folder change inside `$( )` or `@( )` ends at the closing bracket. In `Set-Location`, an option with a value before the folder is read as the folder, except `-ErrorAction` and `-StackName`, and `-Path:<folder>` with a colon isn't followed. They don't follow a `cd` or a `pushd` without a folder.
- The guards follow every folder change as if it worked: after a `cd` that fails, or after `cd A || cd B`, they check the next command in a folder the shell isn't in. A `popd` after a `pushd` in brackets, or in a function that isn't called, goes back to the wrong folder too. So does a `cd` in some PowerShell blocks that run elsewhere or later: `% -Parallel { }`, `Invoke-Command pc { }` without `-ComputerName`, `Invoke-Command { cd x; dir } -ComputerName pc` with the option after a block of several commands, `pwsh -c { }` and `$b = { }`. A `#` comment that names a folder change right after a `;`, `&` or `|` (`# tidy up; cd dist next`) moves the folder for the commands after it. Word the comment another way (`# tidy up, cd dist next`).
- The text of a Bash here-document can still move the folder in three cases: a `cd` in the second of two here-documents on one line, a `cd` in a text whose last line ends in a backslash, and a closing bracket in the text (`1) First`) when the whole command stands in brackets. When a comment or quoted text only mentions one (`# notes go in with <<EOF`) and a real one with the same word follows, a `cd` between them is missed.
- The guards follow a function's folder changes, but miss some calls: one in a pipeline or in the background (`build | tee log.txt`, `build &`), in a `case` branch or through `eval`, one in PowerShell brackets (`if (Go) { }`), one of a PowerShell function defined with a scope (`function global:Go`), and one inside a function that is written before the function it calls (`run() { go; }; go() { cd dist; }; run`). Two things count as a call and aren't: a script with the same name as a function of the command (`./build` or `python build.py` beside `build() { }`), and a line of a here-document that starts with the name of a function defined before it.
- The guards also read some functions wrong: one with a `popd` but no `pushd` of its own, one with a `}` in a comment inside it or a comment between its name and its `{`, one whose braces are in two here-documents, and a PowerShell `filter` (its folder change counts at once, though its body hasn't run). An upload in a function's body is checked in the folder where the function is written, not in the one it is called from.
- The game-code guard doesn't see `GIT_DIR` set inside brackets, or `GIT_INDEX_FILE`.
- The shell guard doesn't see a guarded folder named without its full path in quoted text that another program runs (`bash -c "rm -r Data"` in the game's folder), after `of=` or a short option (`-tData`), or by a wildcard in a list (`Tools,Dat*`). In a list it can also miss a folder that holds a guarded one (`Remove-Item Mods,Starfield` in Steam's `common` folder). When the game's folder is a link to a folder with another name, it misses `>Data/a.txt` and `Tools,Data` in that folder too, unless the `game_dir` setting names the game's folder.
- Minified code with a thousand or more blocks on one line such as `{return"a"}` in a command can take a guard longer than it has (30 seconds for the shell guard, 120 for the game-code guard), and the command is then refused. Write such a file with the Write tool.
- The shell guard treats `file` as read-only, also with `-C`, which writes a compiled magic file into the working folder.
- The shell guard refuses three harmless forms on a game or saves folder: a PowerShell `<# comment #>` in the command (use `#`), `sf-patch-day creations --save` with `--catalog=<file>` right after it (put `--save` last), and text that names the folder between commas or brackets without spaces (`git commit -m 'Skip Tools,Data'` in the game's folder; put a space after the comma).
- An option that names a program to run (sf-load-order's `--sf-mod-check` and `--sf-save-reader`, `sf-mod-check triage --manalyze`) isn't checked by the shell guard.
- A read-only command that a later version of a tool adds is refused on a game or saves folder until an update of this plugin lists it. Copy the file out yourself and run the command on the copy.
- The game-code guard opens `.zip` files, one level deep. A `.7z` or `.rar` file, or a zip inside a zip, is checked by its own name only.
- Options a tool reads from its own settings file or environment (such as a `--pre` program in the file named by ripgrep's `RIPGREP_CONFIG_PATH`, or `LESSOPEN` set in a `less` lesskey file) aren't seen by the shell guard.
- In a session started in your home folder (or above it), the game-code guard and the launcher look for `git` and `sf-papyrus-ref` in every folder on PATH except the home folder itself, so a `bin` folder inside a project under home that you put on PATH can supply them. Start the session in the project's own folder to rule that out.
- In Bash, a command that names a game or saves folder and has an output option with a backslash before a space is refused: put the path in quotes.
- A stacked short flag that ends in `o` with the path attached (`-qo<path>`) isn't read as an output option; no public tool is known to take one.
- The guard reads any shortening of a long option the way Python's argparse does, so `--d` counts as `--dest` and a few read-only commands with a short option are refused.
- `git push` doesn't re-check commits that are already on another remote of the same repo; the commit check checked them when they were made.
- On a push, the decompiled-code check reads the newest version of each text file in the pushed commits, not every older version; the commit check read each one when it was committed.
- The skills name the commands for the common case. For a tool's other options, read that tool's own `AGENTS.md`.

## Privacy

The plugin itself collects nothing and makes no network calls, but Claude Code sends what the assistant reads to Anthropic. See [PRIVACY.md](PRIVACY.md) for what the plugin reads and writes and what goes to Claude.

## Found a mistake?

Open an issue: https://github.com/taosecurity/starfield-agent/issues

## Credits

Made by Richard Bejtlich. The folder layout (the repo root as both the marketplace and the plugin) follows
[universal-modder](https://github.com/rehan-remade/universal-modder) by rehan-remade and
[bgs-modding-superpowers](https://github.com/BB-84C/bgs-modding-superpowers) by BB-84C, both MIT licensed. No code or
text was taken from either. The skills call the public tools listed above. Claude Code is made by Anthropic.

## License

MIT. See [LICENSE](LICENSE).
