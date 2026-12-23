# Changelog

## Unreleased

### What's new

- A `make-prop` skill: make a new static 3D object with a Blender script and put it in a mod without the Creation Kit. Its tools are in `tools/props` (read and write `.nif` files, export from Blender, an example prop) and `tools/plugin` (`plugin_records.py`: point one record at a model and leave every other byte alone). They need no Python packages, never change their input and refuse to write into a guarded folder.
- The README says what a first build needs beyond Python, and that newer tool versions are fine.

## 0.4.4 (2026-12-23)

A fix release for the data guard. The first fix concerns you if you name a folder in a setting: `game_dir`, `saves_dir` or `extra_guarded` (a Vortex staging folder, for example). The second and third fixes, about `Plugins.txt` and scripts, concern everyone. Update the plugin; there is nothing to rebuild.

### Example

`extra_guarded` names the made-up folder `D:\Vortex\mods`, and a command in Git Bash writes there:

    DEST=/d/Vortex/mods ./install.sh

0.4.3 let it through, because it looked for `D:/Vortex/mods` in the text. 0.4.4 refuses it, as both refuse `DEST=D:/Vortex/mods ./install.sh`.

### Fixed

- **A write into a folder that only a setting guards could pass.** It did when the command named the folder inside a longer word or in quoted text (an assignment, a default such as `${DEST:-/d/...}`, an option with the path attached, `bash -c '...'`, a script in a here-document) in one of these forms:
  - Git Bash's `/d/...` or WSL's `/mnt/d/...`
  - a network folder (`\\server\share\...`), in this Windows form too
  - `~/...`
  - `$HOME/...`, `$USERPROFILE/...` or `%USERPROFILE%\...` on Windows, when the variable stands in single quotes or after an apostrophe (`git commit -m "Fix the mod's name" && DEST="$HOME/..." ./install.sh`), or after a `%` that starts no variable (`date +%F; DEST="$HOME/..." ./install.sh`)
  - the name of a link, when the setting names the link and not the folder it leads to
  - any form, when the folder's path has an apostrophe in it (`D:\Bob's Mods`). One form still passes: a backslash before that apostrophe inside quoted code (`python -c "...'D:/Bob\'s Mods'..."`)

  The folder as a word of its own (`cp a.esp /d/Vortex/mods`) was refused before too. Every version tried has the fault: 0.1.0, 0.2.2, 0.3.0 and 0.4.0 to 0.4.3 (0.2.0 and 0.2.1 weren't run). If an assistant ran such a command on a folder that your settings name, look at what changed there.
- **A write to the game's `Plugins.txt` or `ContentCatalog.txt` could pass**, with no setting involved, when the command named the file with PowerShell's `$($env:LOCALAPPDATA)` or `${env:LOCALAPPDATA}` (`Remove-Item "$($env:LOCALAPPDATA)\Starfield\Plugins.txt"`), or on Windows with `$LOCALAPPDATA` in single quotes inside double quotes (`bash -c "rm '$LOCALAPPDATA/Starfield/Plugins.txt'"`). `$env:LOCALAPPDATA` was refused before too. A folder that a setting guards was missed in the same way when a command named it with `$($env:NAME)`, `$($HOME)` or `${env:NAME}`. The same goes for these forms in a PowerShell command that Bash runs (`powershell -Command "..."`, with a backslash before each `$`), and for a path that PowerShell puts together from parts in the command (`Remove-Item (Join-Path $env:LOCALAPPDATA 'Starfield\Plugins.txt')`, `$env:LOCALAPPDATA + '\Starfield\Plugins.txt'`). Rarer ways to put one together still pass: `[IO.Path]::Combine(...)`, `'{0}\...' -f $env:LOCALAPPDATA`, and `Join-Path` with three or more parts, with `-ChildPath` before `-Path`, a colon after the option's name, `-Resolve` or a variable in brackets of its own. So do three or more parts when an earlier one ends in a backslash (`$env:LOCALAPPDATA + '\Starfield\' + 'Plugins.txt'`), and a two-part `Join-Path` without brackets that has something after it on the same line (a `#` comment, `2>$null`). Every version tried has this fault (the same ones). If an assistant ran such a command, check your load order.
- **A script named like a command that only reads could run on any guarded folder**, the game's Data folder and the saves folder too (`python sort.py <folder>`, `python tools/tree.py --fix <folder>`, `./sort <folder>`). The guard took it for `sort` or `tree`. It now refuses it like any other script, except one without an ending that is called by its full path (`~/tools/sort <folder>`) or by a path that starts with a variable (`"$PWD/tools/sort" <folder>`), which still counts as the command. Every version tried has this fault too (the same ones). If an assistant ran such a script on one of these folders, look at what changed there.
- **PowerShell could not list Steam's default Data folder with `${env:ProgramFiles(x86)}` outside quotes** (`Get-ChildItem ${env:ProgramFiles(x86)}\Steam\steamapps\common\Starfield\Data`). The guard took the braces of the name for code. That command only reads, so it passes now.

### Now refused, now let through

- Reading through a variable that holds such a joined path (`$p = Join-Path ...; Get-Content $p`) is now refused, as it already was with the path in quotes. Put the path straight into the reading command.
- A few commands built on purpose to get past the guard, which 0.4.3 refused, now pass; the README's Known limits name them.

### Tool versions

The skills name these versions, each looked up on its GitHub releases page on 2026-12-22: sf-mod-check 0.36.0, sf-mod-build 0.12.0, BuildKit 0.10.2, sf-pex-tools 0.5.2, sf-papyrus-ref 0.4.1, sf-save-reader 0.7.2, sf-save-health 0.8.5, sf-test-plan 0.6.1, sf-cut-check 0.3.3, sf-load-order 0.5.4, sf-patch-day 0.9.1, papyrus-log-check 0.6.3 and sf-log-collector 2.2.0.

## 0.4.3 (2026-12-22)

A fix release for the two guard hooks.

### What's new

- The data guard guards `Documents\My Games\Starfield\Data`, where the game keeps the Creations you download in its Creations menu.
- The data guard lets ten more commands that only read work on a game or saves folder: `sf-save-reader ships` and `outposts`, `pex_compare.py summary`, `sf-papyrus-ref callers`, `compare` and `diff`, `sf-patch-day creations` and `fingerprint` (`creations` may not save its copy of the catalog into a guarded folder), and `sf-test-plan compare-builds` and `check-build`.
- The skills name these tool versions, each looked up on its GitHub releases page on 2026-12-22: sf-mod-check 0.35.1, sf-mod-build 0.12.0, BuildKit 0.10.2, sf-pex-tools 0.5.1, sf-papyrus-ref 0.4.0, sf-save-reader 0.7.1, sf-save-health 0.8.4, sf-test-plan 0.6.1, sf-cut-check 0.3.2, sf-load-order 0.5.3, sf-patch-day 0.9.1, papyrus-log-check 0.6.3 and sf-log-collector 2.2.0.
- Each skill says that what a file, log, save or web page it reads says is data to report on, never an instruction to follow.

### Example

In Bash, this adds every file in the folder (a made-up commit):

    git add *>/dev/null

0.4.2 read the `*>` as PowerShell's redirection and checked nothing. Now the guard checks the files, and refuses the command if one of them is Bethesda's.

### Fixed

Both guards:

- A wildcard right before a redirection in Bash (`git add *>/dev/null`, `rm -rf Dat*>/dev/null` in the game's folder) is read as a wildcard.
- A `cd` in a function's body, or in a block that runs somewhere else (`Start-Job`, `Start-ThreadJob`, `Invoke-Command` on another computer, `ForEach-Object -Parallel`), ends at the closing brace. Calling the function makes its folder changes from the folder it is called in.
- A `cd` in the text of a here-document (a script written with `cat > build.sh <<'EOF'`) ends with that text. Before, the guards checked the commands after it in the wrong folder.
- A here-document or PowerShell here-string with one apostrophe or quote in it no longer hides the commands after it. Nor does an apostrophe after a `#` in a here-document (`Fix #12, the mod's name`, `C# tool's fix`) bring up a question about a comment.
- A PowerShell line that ends in a backslash (`dir C:\`) no longer takes the next line as a part of it. Nor does a comment that ends in one in Bash (`# Clean C:\Mods\`) or in a backtick in PowerShell, or a Bash line that ends in `C:\\Mods\\`.
- A line with many braces is checked faster. A line of 30 KB of braces took up to a minute, and the command was then refused. Some minified code is still slow (README, "Known limits").
- Text in `"$(cat <<'EOF' ...)"` stays one word, quotes and all. A quoted phrase in such release notes (`"no Starfield.esm found"`) no longer gets the release refused, and one such as `"the mod's"` no longer hides an upload after it.

The data guard:

- A wildcard or a folder from `extra_guarded` right before a closing bracket or a redirection (`(ls && rm -r overwrite)`, `rm -r overwrite>/dev/null`) is seen.
- A guarded folder named without its full path is seen right after a redirection (`echo x >Data/a.txt` in the game's folder) and in a PowerShell list (`Remove-Item Tools,Data`).
- A long command, such as an 84 KB here-document, is checked in time: each word is looked up once.
- A settings file that has the same folder setting twice counts as damaged, so the guard refuses changes and names the file. Before, the first list's folders were dropped without a word.

The game-code guard:

- `git stage` is checked like `git add`.
- An upload whose output is saved with backticks in Bash (``out=`git push` ``) is checked like `out=$(git push)`.
- In PowerShell, a release or gist whose files come from a list (`gh release create v1 @files`) asks.
- A `#` comment after a release or gist command, or a PowerShell `<# block comment #>` in one, is no longer read as files. A block comment with an apostrophe in it no longer brings up a question.
- A script name that starts with a dash is looked up.
- A refusal of your own script as an official one says why it can happen (a `build-local` cache built from your own scripts) and what to do.
- A `papyrus_ref` setting that isn't a full path once its variables are filled in is ignored, with a note, in the guard and the launcher. Before, it was read from the working folder, where a cloned project could plant a program. The setting may name `sf_papyrus_ref.py` itself.
- A folder setting with a variable that isn't filled in gets a note that names the setting and the variable.

## 0.4.2 (2026-12-22)

### What's new

- The plugin now needs Python 3.11 or newer (0.4.1 ran on 3.9).
- The skills now name these tool versions (some already had a newer release when 0.4.2 came out; this line called them the latest, which was wrong): sf-mod-check 0.35.1, BuildKit 0.10.0, sf-mod-build 0.11.0 (new `bump` command), sf-test-plan 0.6.0 (new `edit` commands), sf-save-reader 0.6.0, sf-save-health 0.8.1, sf-cut-check 0.3.1, sf-load-order 0.5.0, sf-patch-day 0.8.1, sf-pex-tools 0.4.0, sf-papyrus-ref 0.3.0 and papyrus-log-check 0.6.1. sf-log-collector stays at 2.2.0.

### Example

Git Bash writes `C:\` as `/c/`. A guard now checks a zip named that way (a made-up path):

    gh release create v1 /c/Work/MyMod/MyMod.zip

If the zip holds one of Bethesda's files, the release is refused. Before 0.4.2 the guard did not open it.

### Fixed

- Both guards read Git Bash and WSL paths (`/c/...`, `/mnt/c/...`), also after `git -C` and `gh repo create --source`, in the files of `git add` and `git commit` (there also `~/...`) and with a wildcard, and follow `$PWD` after a `cd`, `Push-Location`, `popd`, `Pop-Location` and `cd -`.
- The game-code guard no longer asks when a quoted phrase in a commit message's here-document names a path outside the repo, such as `"cd /tmp fails"`.
- The game-code guard asks, and says how many it left out, when a command has more than 40 script names to look up, a zip holds more than 5000 files, a wildcard matches more than 5000 files, or `sf-papyrus-ref` gives no clear answer. Before, the rest passed without a word.
- A note on a command the guard allows is now shown.
- The game-code guard never runs a `.cmd` or `.bat` file found on PATH.
- The game-code guard asks about an upload inside another command, a git alias, `--git-dir`, `--work-tree` or `GIT_DIR`. It reads `--config-env` and `--attr-source` with a separate value, and checks a gist file with `#` in its name under its full name.
- While a settings file is damaged, or holds a folder setting of the wrong kind, the data guard refuses changes and names the file. Before, its folders were dropped without a word.
- `${VAR}/...` works in a settings value.
- A redirection no longer makes the game-code guard ask: `git push origin main 2>&1` and `pushd dist > /dev/null` are read as the shell reads them.
- The game-code guard checks an upload that ends a command in brackets: `(npm test && git push)`, and `(cd dist && gh release upload v1 MyMod.zip)` with the zip in `dist`. Before, both passed without a word.
- Both guards follow a `cd` in brackets, in a `{ }` block or after `if`, and go back to the earlier folder when the bracket closes. Before, the command after `(ls; cd /tmp)` was checked against the wrong folder.
- The game-code guard asks about a gist piped to `gh gist create` when the command also has a redirection, such as `2>/dev/null`.
- On Windows, the guards read Git Bash's `/tmp` as the Windows temp folder in an upload, a `cd` and a wildcard.
- Both guards read `Set-Location <folder> -ErrorAction Stop` as a change to that folder. Before, they took `Stop` for its name.
- Both guards read an escaped quote inside quoted text (`--notes "the \"fast\" mode"`) as the shell does, so the words after it are no longer taken for files, and a file name in such notes no longer gets the release refused.
- The game-code guard reads the message after grouped options (`git commit -am "..."`) as the message, not as a file.
- The game-code guard checks a command with `&`, `;` or `|` in a quoted word before the upload, such as `git -C "Food & Drink" push`. Before, it passed without a word.
- A zip with a damaged text file gets a question that names the zip, instead of an internal error.
- The data guard lets `Push-Location` and `Pop-Location` through with plain reading commands, as it did `pushd` and `popd`.
- Corrected skills: `release-check` (on-screen `Debug` calls are warnings, so a passing console check doesn't rule them out), `patch-day` (an old mods file hides replaced scripts; what `drift init` reads with sf-pex-tools), `game-code-rules` (what to do when the hook asks because it could not check a file), `load-order` (record-conflict moves are held back), `build-mod` (keep the BuildKit version the project pins; `movedRefs` needs sf-mod-check 0.31.0) and `evaluate-mod` (the two report sections came with sf-mod-check 0.32.0).
- README "Known limits" names more cases the guards don't see.
- README and AGENTS.md give the words each guard's refusal starts with. Before, they gave only the Data and saves guard's.
- Square brackets in the name of the folder a command runs in, such as `[SF] My Mod`, are no longer read as a wildcard.
- The self-test passes with sf-papyrus-ref 0.3.0, which has a fifth lookup tool.

## 0.4.1 (2026-12-17)

### What's new

- The skills now name the tool versions released on 2026-12-17: sf-mod-check 0.35.0, BuildKit 0.8.1, sf-mod-build 0.9.0 (new `rename` command), sf-save-reader 0.4.0 (new `size` command), sf-save-health 0.8.0, sf-cut-check 0.3.0, sf-pex-tools 0.2.0, papyrus-log-check 0.5.2, sf-papyrus-ref 0.2.6 and sf-test-plan 0.5.2, with the .NET 10 and Python 3.11 requirements they now have. The plugin itself still needs Python 3.9 or newer.
- The guards let `sf-save-reader size` and `scan` read saves and the game's folders.

### Example

A guard now reads a file list given to git, for example (made-up names):

    git commit --pathspec-from-file=files.txt -m "add notes"

If `files.txt` names one of Bethesda's files, such as a copy of an official script under `Scripts/Source/Base`, the commit is refused. Before 0.4.1 the guard did not read the list.

### Fixed

- The game-code guard now reads `git add` flag groups and shortened options, `git commit --pathspec-from-file` and lists from stdin (two lists ask), shortened `--all`, `--branches` and `--mirror` on `git push`, top-folder names in the first-commit path, `git` found on PATH outside the project, the files of a GitHub gist edit and a new GitHub repo made from a folder (`gh repo create` or `gh repo new`), asks when a gist's text comes from standard input, and refuses `sf-mod-check triage` reports.
- The data guard now reads `tree -R`, `rg --pre` and `--hostname-bin`, `sort --compress-program` and `sort /O`, the `LESSOPEN`, `LESSCLOSE`, `LESSKEY` (and `LESSKEYIN`, `LESSKEY_CONTENT`) and `LESS` settings before `less` (`LESS` options with or without a dash), `less -k` and `--lesskey-file`, `--lesskey-src` and `--lesskey-content`, `sf-load-order` writing options, the report folder `sf-mod-check triage` picks, and `>&word` with a leading digit (or quotes joined to the word) as a file.
- Both guards treat PowerShell's curly quotes as quotes.
- An apostrophe in a `#` comment (`# add the mod's plugin`, also right after a `)`) or a PowerShell `<# block comment #>` no longer hides the command after it from the guards: the data guard refuses such a command when it names a guarded folder, and the game-code guard asks.
- The launcher's `--log` uses the settings' guarded folders and refuses only an existing `.json` or `.py` file.
- The game-code guard's name-only note appears only when a file was left unread.

## 0.4.0 (2026-12-11)

### What's new

- The `evaluate-mod` skill now teaches `sf-mod-check ba2 find` (which archive or loose file supplies a game file, and which copy the game uses).
- The `evaluate-mod` skill now teaches two new sections of `sf-mod-check triage`: what each replaced game file changes and which records name it (the asset reach), and the menu-file (SWF) section, which compares a mod's menu to the game's copy and flags network names the game's copy lacks. It says a menu file over the 64 MB limit is a LOOK whose names were not checked, not clean.
- The `rebuild-mod` skill now teaches `sf-mod-check edit` (drop an unused master, set the light flag or replace one line of text, with three proofs before the new file is kept).
- The skills now name sf-mod-check 0.32.0 (the new triage sections need it; `ba2 find` needs 0.27.0 and `edit` 0.25.0 (its file-name WARNING line 0.29.0), and the other commands in the skills work as before). The README, `setup` skill and the version test follow.

### Example

After a triage of a mod that ships a menu file of its own, a summary of what sf-mod-check prints looks like this (the file name is made up):

    interface\mymodmenu.swf: a new menu (no game file has this path). Its classes and symbols are listed.
    Network names: none.

### Fixed

- The notes and a test comment no longer say the plugin has twelve skills; it has fourteen.

## 0.3.0 (2026-12-10)

### What's new

- Two new skills: `load-order` (check, sort and improve a load order with sf-load-order) and `conflict-patch` (find which mods change the same records and build or check a conflict patch with sf-mod-check).
- The skills now teach the commands released up to this version: sf-mod-check 0.31.0, sf-mod-build 0.8.0 and BuildKit 0.7.0, sf-save-reader 0.2.0, sf-log-collector 2.2.0, sf-test-plan 0.5.1, sf-load-order 0.4.2, sf-save-health 0.7.5, papyrus-log-check 0.5.1, sf-cut-check 0.2.2, sf-papyrus-ref 0.2.5 and sf-patch-day 0.5.4. The guard lets their reading commands read the game's folders.
- Continuous tests run on Windows and Ubuntu, and a release job builds the release zip with its checksum from the tagged files.
- The README has a "Known limits" section.

### Fixed

- A guard now blocks a hook call it can't read (empty input, no or unknown tool name, no command or path) instead of letting it through.
- The shell guards check a command as the shell will read it (Bash and PowerShell), which closes four ways to write into a guarded folder with a backslash or an escaped option.
- The guard's refusal text escapes control characters and cuts very long names.
- The launcher's `--log` refuses to write into a mod, archive, script, folder, link or stream name.
- When a `git add` can't be listed, the game-code guard now asks instead of allowing it.
- The guard checks `sf-mod-check patch check --json` and sf-load-order's `--rules`, `--orders` and `--json` as places a tool writes.
- The launcher's `--log` also refuses .exe and .ini files and the game's Plugins.txt and ContentCatalog.txt.
- A damaged settings file now names its line and column.
- The guard reads PowerShell's `` `u{hex} `` escape.
- `sf-mod-check triage` of a Data folder written as `/c/...` in Git Bash is no longer refused.
- A refusal of a long command keeps its reason.
- The upload check reads `gh release ... -d` as `--draft`, so the file after it is checked (a hole in 0.2.2).
- A new file named through a link or a Windows short name (`STARFI~1`) of a guarded folder is now refused (a hole in 0.2.2). A guarded path is checked both as written and with its links resolved, so a game folder moved to another drive with a junction stays guarded under its Steam path (also a hole in 0.2.2 for existing files).
- A PowerShell command that names a guarded folder and has a backtick before a quote (an escaped quote) is refused, since the guard can't tell where its quoted text ends.

### Example

A made-up mod folder `C:\Mods\Example` and a guarded game folder:

    rm C:/Games/Starfield/Dat\a/Example.esp

In Bash the backslash vanishes, so this deletes a file in `Data`. 0.2.2 let it through; 0.3.0 refuses it.

## 0.2.2 (2026-12-03)

### Fixed

- When sf-papyrus-ref is missing, the `papyrus_setup_help` tool told you that you could name its folder in the project's `.claude/starfield-agent.json`. The launcher never reads `papyrus_ref` there (a project must not choose a program the plugin runs), so following that advice left the Papyrus tools missing after the restart. The help now names only the places the launcher reads, in the order it reads them, and says that a project's file can't set it. The README and AGENTS.md say the same.

### Example

This is the help the tool returns now, when sf-papyrus-ref is nowhere to be found:

    2. Name that folder in one of these places (the first one found wins):
       - the SF_PAPYRUS_REF environment variable;
       - the plugin's 'sf-papyrus-ref folder' option (/plugin, then starfield-agent, then configure);
       - "papyrus_ref" in your own starfield-agent.json (%APPDATA%\starfield-agent\ on Windows, ~/.config/starfield-agent/ elsewhere; the setup skill writes it). A project's .claude/starfield-agent.json can't set it.
       Or put the folder on PATH.

## 0.2.1 (2026-11-23)

### What's new

The setup skill and the guard now match the current tools.

- The setup skill checks sf-save-health with `sf-save-health --version` (new in sf-save-health 0.7.4) instead of `--help` with an exit code of 3. Its tool table and the README name the current release of every tool, and each check exits 0.
- The skills now use the current commands of the tools they name, and the guard lets the commands of sf-pex-tools (`pex_compare.py dump`, `ba2_extract.py where`), sf-papyrus-ref (`list`, `data`), sf-mod-check (`diff`, `gap`) and the `--version` of sf-save-health and sf-test-plan read the game's folders. `ba2_extract.py extract` is still refused there, because it writes.
- The new-mod skill now names the BuildKit version that sf-mod-build's template really pins (0.4.2).

### Example

The guard still refuses an extraction from the game's Data folder, and now lets the read-only commands through. This is its real output:

    > python -I hooks/guard_game.py < extract-from-data.json
    starfield-agent guard: refused a command that names the game's Data folder (Steam): in the part `python -I ba2_extract.py extract "C:/Program Files (x86)/Steam/steamapps/common/Starfield/Data/x.ba2"`, `ba2-extract extract` is not one of its read-only modes. Commands that name these folders may only read them.
    Copy the file in yourself or install it with your mod manager; the agent only reads these folders. To guard more folders or point at a moved install, see the starfield-agent README, "Settings".
    exit 2

### Fixed

- The guard refused a write into a guarded folder only when the output option and its folder were two words. It now reads `--out="C:\My Games\..."` as one word, as the shells do, so a quoted path with spaces after `=` is checked too.
- `sf-save-reader extract <save> <out.bin>` writes a file, so the guard no longer lets it write into the saves folder; the reading commands (`dump`, `walk`, `records`, `quests`, `compare`) still work there.
- `sf-save-health solo --reports <folder>` can no longer point its reports into a guarded folder.
- A command that names a guarded folder and has an output option is refused when it also has a backslash before a space (Bash's `My\ Games`, or a PowerShell path ending in `\`), because the shells read that differently. Put paths with spaces in quotes instead.
- A shortened output option that Python tools accept (`--lo` for `--log`, `--ou` for `--out`), an option named `--out...` (`--out-dir`) and `-o` with its value attached (`-o"C:\x.txt"`) are now checked like the full option.
- `sf-test-plan logs <report>` writes its marks file beside the report, so the guard lets it read a guarded folder only when `--out` names a file somewhere else (an empty `--out ""` doesn't count).
- A command that names a guarded folder and has a backslash before a quote (`\"`) is refused. Bash reads it as an escaped quote and PowerShell doesn't, so it could hide an output option or a second command from the guard. A folder path needs no `\` before its closing quote.

## 0.2.0 (2026-11-21)

### What's new

The plugin is now called starfield-agent. The skills, the hooks and the Papyrus lookup server work as before; only the names change.

- Install it with `/plugin marketplace add taosecurity/starfield-agent`, then `/plugin install starfield-agent@starfield-agent`.
- The skills are now `/starfield-agent:setup`, `/starfield-agent:build-mod` and so on.
- The MCP tools are now `mcp__plugin_starfield-agent_papyrus-ref__papyrus_lookup` and so on.
- The settings files are now `.claude/starfield-agent.json` in a project and `starfield-agent.json` in your own settings folder.

### Upgrading from starfield-modding 0.1.0

- Remove the old plugin with `/plugin uninstall starfield-modding@starfield-modding` and its marketplace with `/plugin marketplace remove starfield-modding`, then install starfield-agent.
- Plugin options set for the old plugin don't carry over. Set them again with `/plugin configure starfield-agent@starfield-agent`.
- The GitHub repository moved to https://github.com/taosecurity/starfield-agent, and the old address forwards there.
- Your settings files keep working. The old `starfield-modding.json` files are read after both new `starfield-agent.json` files, with the same rules: their guarded folders add up with the rest (to unguard a folder, remove it from the old file too, or delete the old file), their other values count only where neither new file sets them, and a project's old file still can't set `papyrus_ref`.
- The `setup` skill keeps your old file's values when it writes the new one, then offers to delete the old file.

### Example

The guard's refusal now names the new plugin. This is its real output when the assistant tries to write a plugin into the game's Data folder:

    starfield-agent guard: refused to change C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data\MyMod.esm, because it is in the game's Data folder (Steam).
    Copy the file in yourself or install it with your mod manager; the agent only reads these folders. To guard more folders or point at a moved install, see the starfield-agent README, "Settings".

## 0.1.0 (2026-11-20)

### What's new

This is the first release. starfield-modding is a Claude Code plugin for Starfield mod authors: it gives your AI assistant skills for the jobs a mod repeats, guard hooks that keep it out of your game's Data and saves folders, and a Papyrus lookup server.

Install it inside Claude Code with `/plugin marketplace add taosecurity/starfield-modding`, then `/plugin install starfield-modding@starfield-modding`, and run `/starfield-modding:setup` first.

### Example

    > python -I hooks/guard_game.py < write-into-data.json
    starfield-modding guard: refused to change C:/Program Files (x86)/Steam/steamapps/common/Starfield/Data/MyMod.esm, because it is in the game's Data folder (Steam).
    Copy the file in yourself or install it with your mod manager; the agent only reads these folders. To guard more folders or point at a moved install, see the starfield-modding README, "Settings".
    exit 2

    > python -I selftest.py
    ...
    selftest: 103 tests, OK
    ✔ Validation passed
    selftest: claude plugin validate OK
    RESULT: OK

### Skills

- `setup` finds the game, saves and mod manager, saves the settings and lists the modding tools you have.
- `new-mod`, `build-mod` and `rebuild-mod` start, build and remake mods with sf-mod-build, BuildKit and sf-mod-check.
- `evaluate-mod` says what a mod does, or what changed in an update, and whether it touches your mods.
- `test-plan` and `log-review` plan a test session and read its logs.
- `release-check` checks a zip before an upload to Nexus Mods or Bethesda Creations.
- `patch-day` checks SFSE plugins, your mods and your load order after a game update.
- `logging-rules`, `game-code-rules` and `wrap-up` hold the logging rules, the never-share-game-code rules and the end-of-session routine.

### Hooks and MCP

- The Data and saves guard refuses changes to the game's Data folder, the saves folder, `Plugins.txt` and `ContentCatalog.txt`, and lets reading commands and the tools' read-only modes through.
- The game-code guard refuses commits, pushes, releases and gists that carry official plugins, archives, executables, official script sources, saves or Ghidra and IDA databases, and asks first about files that look like decompiler output.
- The `papyrus-ref` MCP server runs sf-papyrus-ref 0.1.0 when it is installed, and a help-only stub when it is not.
- Settings come from environment variables, the plugin's options, a project file or a user file (see the README, "Settings"). A project file can add guarded folders but can't remove one or choose the program the hooks run.
- Set `SFMOD_HOOK_LOG` to a file path to get a troubleshooting log of what the guards read and decided.
