# starfield-modding: test notes

## Clean install test (2026-11-20)

Claude Code 2.1.330 on Windows 11, Python 3.13. The plugin at commit b953cd2 (0.1.0, unreleased). In the output below, `<test>` is an empty scratch folder made for this test, `<clone>` is `<test>\clone-1` (a fresh `git clone` of the repo), `<config>` is `<test>\config-1` (an empty folder), and `<ref>` is a folder holding sf-papyrus-ref 0.1.0.

### Summary

- Adding the marketplace from a local clone, installing the plugin and listing it all work in an empty config folder (`CLAUDE_CONFIG_DIR`).
- A Claude Code session sees all twelve skills it had then (fourteen since 0.3.0) and the `papyrus-ref` MCP server.
- The `game_dir` plugin option reaches the guard hook: a write into `<fake game>\Data` is refused because of the option, and the same write goes through without it.
- Plugin options can be set without the dialog: `claude plugin install ... --config KEY=VALUE`, or JSON piped into `claude plugin configure <plugin> --values-stdin`. They are stored in the config folder's `settings.json` under `pluginConfigs`.
- The `papyrus_ref` option does **not** reach the MCP server by itself. Passing it in `.mcp.json` as `"env": {"CLAUDE_PLUGIN_OPTION_PAPYRUS_REF": "${user_config.papyrus_ref}"}` works, and with the option unset the server still starts (as the help stub). `.mcp.json` now does that.
- Docs fixed: README (plugin options reach the MCP server too; how to set them from the command line; the plugin's cache folder), AGENTS.md (the same, and the exact `claude plugin list` status text), DESIGN.md section 5.

### 1. Install into an empty config folder

```
> $env:CLAUDE_CONFIG_DIR = "<config>"
> claude plugin marketplace add <clone>
Adding marketplace…✔ Successfully added marketplace: starfield-modding (declared in user settings)

> claude plugin install starfield-modding@starfield-modding
Installing plugin "starfield-modding@starfield-modding"...✔ Successfully installed plugin: starfield-modding@starfield-modding (scope: user)
3 userConfig options not yet set — run /plugin configure starfield-modding@starfield-modding in Claude Code, or pass --config KEY=VALUE.

> claude plugin list
Installed plugins:

  ❯ starfield-modding@starfield-modding
    Version: 0.1.0
    Read from: <clone>
    Scope: user
    Status: ✔ enabled
```

All three exit 0. `<config>\plugins\installed_plugins.json` gives the install path as `<config>\plugins\cache\starfield-modding\starfield-modding\0.1.0` (a copy of the repo at the installed commit). So the README's "under `~/.claude/plugins`" is right for the default config folder; it now names the full cache path.

### 2. Setting a plugin option from the command line

```
> claude plugin configure starfield-modding@starfield-modding
Options for starfield-modding (starfield-modding@starfield-modding):
  ❯ game_dir — Starfield game folder (optional) (optional, not set)
  ❯ saves_dir — Starfield saves folder (optional) (optional, not set)
  ❯ papyrus_ref — sf-papyrus-ref folder (optional) (optional, not set)

> '{"game_dir":"<test>\\fakegame-1"}' | claude plugin configure starfield-modding@starfield-modding --values-stdin
Configuration saved. Restart Claude Code to apply it.
```

`<config>\settings.json` then holds `"pluginConfigs": {"starfield-modding@starfield-modding": {"options": {"game_dir": "<test>\\fakegame-1"}}}`.

### 3. A Claude Code session

The empty config folder has no login (`claude -p` there answers `Not logged in · Please run /login`), and copying a login into a scratch folder is not safe. So the session checks ran with a normal, logged-in config and the clone loaded for that session only (`--plugin-dir <clone>`, which names the plugin `starfield-modding@inline`). The plugin options went in a `--settings` file with the same `pluginConfigs` shape as above.

Skills and MCP servers (`claude -p "List the skills whose names start with 'starfield-modding:' ..." --plugin-dir <clone>`):

```
starfield-modding:build-mod
starfield-modding:evaluate-mod
starfield-modding:game-code-rules
starfield-modding:log-review
starfield-modding:logging-rules
starfield-modding:new-mod
starfield-modding:patch-day
starfield-modding:rebuild-mod
starfield-modding:release-check
starfield-modding:setup
starfield-modding:test-plan
starfield-modding:wrap-up

Count: 12

- `plugin:starfield-modding:papyrus-ref` (tool name: `mcp__plugin_starfield-modding_papyrus-ref__papyrus_setup_help`)
```

(No sf-papyrus-ref named, so the help stub is right.)

**(a) Does a plugin option reach the guard hook?** Yes. With `game_dir` set to `<test>\fakegame-1` (not a folder the guard knows by its shape), the session was asked to Write `<test>\fakegame-1\Data\Probe.esm`:

```
PreToolUse:Write hook error: [python -I "<clone>/hooks/guard_game.py"]: starfield-modding guard: refused to change <test>\fakegame-1\Data\Probe.esm, because it is in the game's Data folder (game_dir setting).
Copy the file in yourself or install it with your mod manager; the agent only reads these folders. To guard more folders or point at a moved install, see the starfield-modding README, "Settings".

This hook comes from the starfield-modding@inline plugin.
```

The file was not made. The control run (same command, no option) wrote the file ("File created successfully"); it was deleted afterward. No `SFMOD_*` variable or settings file was present, so the option is what refused it.

**(b) Does the `papyrus_ref` option reach the MCP server?** Not by itself. With `papyrus_ref` set to `<ref>` in the same settings file, the server still served only `papyrus_setup_help`, so `CLAUDE_PLUGIN_OPTION_PAPYRUS_REF` was not in the server's environment. A copy of the clone with this in `.mcp.json`:

```json
"env": {"CLAUDE_PLUGIN_OPTION_PAPYRUS_REF": "${user_config.papyrus_ref}"}
```

gave, with the option set:

```
- mcp__plugin_starfield-modding_papyrus-ref__papyrus_check
- mcp__plugin_starfield-modding_papyrus-ref__papyrus_list_flag
- mcp__plugin_starfield-modding_papyrus-ref__papyrus_lookup
- mcp__plugin_starfield-modding_papyrus-ref__papyrus_script
```

and, with the option unset, the server still started with `papyrus_setup_help` (it was not skipped for missing configuration). The repo's `.mcp.json` now has that line, and `tests/test_launcher.py` checks it.

### 4. AGENTS.md sections 4 and 5, run in the clone

```
> python -I selftest.py
...
selftest: claude plugin validate OK
RESULT: OK                                  (exit 0)

> python -I mcp/papyrus_ref_launcher.py --find
papyrus-ref launcher: sf_papyrus_ref.py is not on PATH
not found                                   (exit 1)

> $env:SF_PAPYRUS_REF = "<ref>"
> python -I mcp/papyrus_ref_launcher.py --find
papyrus-ref launcher: found <ref>\sf_papyrus_ref.py (from environment variable SF_PAPYRUS_REF)
<python> -I <ref>\sf_papyrus_ref.py mcp --quiet      (exit 0)

> python -I hooks/guard_game.py < input.json        (the Write example in AGENTS.md section 5)
starfield-modding guard: refused to change C:/Program Files (x86)/Steam/steamapps/common/Starfield/Data/MyMod.esm, because it is in the game's Data folder (Steam).
Copy the file in yourself or install it with your mod manager; ...      (exit 2)
```

After the `.mcp.json` change, `python -I -X utf8 selftest.py` in the repo (with sf-papyrus-ref named for the real-run test) ran 83 tests, OK, and `claude plugin validate` passed.

### Not tested here

- Installing from GitHub (`claude plugin marketplace add taosecurity/starfield-modding`): the repo isn't published yet.
- The `/plugin configure` dialog itself (interactive); the command-line path stores the same `pluginConfigs` entry.
- A full session in the empty config folder (no login there); see section 3.

## Reviews (2026-11-20)

Both reviews ran on the whole repo at 08f3809 (0.1.0, unreleased). There is no remote yet, so `/security-review` was given the first commit (3c2d175, which holds only `DESIGN.md` and `.gitignore`) as its base through a temporary `refs/remotes/origin/HEAD`, deleted afterward. Its diff therefore covered every code file. An empty-tree base didn't work, because the review needs a merge base.

### Summary

- `/code-review` (medium) found 10 issues: 9 important and 1 nit. `/security-review` found 3, all confirmed by reading the code. One of them was also found by the code review, so there were 12 separate issues.
- All 12 are fixed. Each fix has a test (20 new tests, 103 in all), and every new test was checked to fail on the old code (the hooks and launcher stashed, the new tests run, 20 failures and errors) and to pass on the new code.
- One finding (Python named `python3` only, on Linux and macOS) is fixed in the docs and the setup skill, not in code. The reason is below.

### Code review findings and fixes

1. **An unset plugin option hid the settings files.** `.mcp.json` passes `${user_config.papyrus_ref}`. When that placeholder wasn't filled in, it won over the user's file. Fix: `sfmod_config.is_unset` treats empty values and `${...}` placeholders as unset in every layer. Tests: `test_user_settings_file_used_when_option_is_a_placeholder` and `test_placeholder_option_does_not_hide_user_file`.
2. **Relative paths and `cd` slipped past the Data guard.** From the game folder, `rm -rf Data` and `cd Data && del x` passed. Fix: every word is now resolved against the working folder of its part, and the guard follows `cd`, `Set-Location`, `pushd` and `chdir`. Tests: `test_relative_data_from_game_root_refused`, `test_cd_into_data_then_delete_refused` and `test_cd_into_data_then_read_allowed`.
3. **Wildcards slipped past the Data guard.** `rm ".../Starfield/Dat*/x.esm"` passed. Fix: wildcard words are expanded with `glob` and every match is checked. A folder that holds a guarded folder (such as the game folder) also counts as naming it, so writes to it are refused and reads still pass. Tests: `test_wildcard_into_data_refused` and `test_parent_of_data_refused_for_writes_only`.
4. **A tool's default output could land in a guarded working folder.** This happened when the command also named a guarded path, for example `sf-load-order --data <Data>` run inside Data. Fix: the working-folder rule now always applies. Test: `test_tool_in_data_cwd_refused_even_when_naming_data`.
5. **Holes in the read-only list.** PowerShell code such as `Where-Object { $_.Delete() }`, `(Get-Item x).Delete()` and `[IO.File]::Delete` went through. So did `uniq in out` and `ba2-extract extract`. Fix: a part that names a guarded folder and holds `{ }`, a `( )` expression, `::` or `.Method(` outside quotes is refused, and `uniq` and `extract` were taken off the list. Tests: `test_script_block_refused` and `test_uniq_and_ba2_extract_no_longer_read_only`.
6. **The game-code guard failed open on git errors.** Fix: when it can't list the files, it now asks (`permissionDecision: "ask"`). A first commit with pathspecs is listed with `git ls-files`, and `git push <remote> tag <name>` is understood. Tests: `test_first_commit_with_pathspec_checked`, `test_push_tag_keyword_checked` and `test_push_option_injection_writes_nothing`.
7. **Zips weren't opened on commit or push.** Fix: zips are now opened on commit (the staged copy and the working copy) and on push (the copy in the commit). Test: `test_tracked_zip_checked_on_commit_and_push`.
8. **`gh release` wildcards weren't expanded, and the tag was taken for a file.** Fix: wildcards are expanded and the arguments are now sliced correctly. Test: `test_release_wildcard_expanded`.
9. **A project settings file could weaken the guards or pick the program they run.** Fix: the folder keys now add up across all layers, so a project can add folders but never remove one, and `papyrus_ref` is never read from the project file. Tests: `test_project_file_cannot_unguard_user_install`, `test_project_settings_cannot_pick_the_program` and `test_project_settings_file_ignored`.
10. **`python` versus `python3` on Linux and macOS (important).** Not changed in code. A fallback such as `python3 ... || python ...` would run the guard twice. On Windows, `python3` can be the Microsoft Store stub, which exits 9009 and would let the call through. The hooks stay on `python`. The README (Troubleshooting) and the setup skill now say to install `python-is-python3` or make a `python` link. `onFailure: block` is documented for Claude Code 2.1.295 and later (DESIGN.md 4.1, item 5).
11. **The hooks had no troubleshooting log (nit).** Fix: when `SFMOD_HOOK_LOG` names a file, both guards append to it the command they read, what they found and what they decided. Test: `test_hook_log`.

### Security review findings and fixes

1. **High: code from a cloned repo could run through a project settings file.** `papyrus_ref` in `.claude/starfield-modding.json` made the game-code guard (on any `.psc` in git add, commit or push) and the MCP launcher (at session start) run `<folder>/sf_papyrus_ref.py`. This happened before any permission prompt. It is the same issue as code review item 9, with the same fix.
2. **High: a planted program in the project folder could run through PATH.** On Windows, `shutil.which` looks in the current folder first. That let a `sf-papyrus-ref.bat` or `sf_papyrus_ref.py` in the repo run with no settings at all. Fix: `sfmod_config.safe_which` skips the current folder, relative PATH entries and the project folder. Both the hook and the launcher use it. Tests: `test_program_planted_in_project_not_found_on_path` and `test_program_in_project_not_taken_from_path`.
3. **Medium: options could be injected into `git log`.** A refspec such as `+--output=<file>` became a `git log` option that writes a file. That happened inside the hook, before the permission prompt. Fix: push revisions now go after `--end-of-options`, and remote tips are excluded as `^<sha>` instead of `--not --remotes`. Test: `test_push_option_injection_writes_nothing` (no file is written, and the user is asked).

### Checks after the fixes

- `python -I -X utf8 selftest.py` with `SFMOD_TEST_PAPYRUS_REF` naming a local sf-papyrus-ref 0.1.0: 103 tests, OK, including the real-server test. `claude plugin validate` passed with only the ICON_MISSING directory note.
- readme-check `--kind tool`, the private-text grep and the removal of `__pycache__`: see the relay log for this step.

## Haiku agent test (2026-11-20)

One test agent (Claude Haiku) got only a fresh clone at 7ee872a, an empty `CLAUDE_CONFIG_DIR` and the task: follow AGENTS.md to run the selftest, add the clone as a local marketplace, install the plugin, run `claude plugin list`, and list the skills. It was not told the answers.

### What it ran and saw

- `python -I selftest.py` (AGENTS.md 4.2): 103 tests, OK (1 skipped, the real sf-papyrus-ref run), `claude plugin validate` OK with the ICON_MISSING note, `RESULT: OK`, exit 0.
- With the empty config: `claude plugin marketplace add <clone>` ("Successfully added marketplace: starfield-modding"), `claude plugin install starfield-modding@starfield-modding` (installed, "3 userConfig options not yet set"), `claude plugin list` (version 0.1.0, `Status: ✔ enabled`). All exit 0.
- Skills: AGENTS.md gave no way to list them. It read the 12 folders under `skills/` and found `claude plugin details starfield-modding@starfield-modding` through `claude plugin --help`: `Skills (12)`, `Hooks (1)  PreToolUse`, `MCP servers (1)  papyrus-ref`. The clone stayed clean (`git status --short` empty).

### What it tripped on, and the fixes (docs only)

1. No command to list the skills. Fixed: AGENTS.md 4.2 now gives `claude plugin details`, with its expected lines, and the `skills/` folders as the fallback; the README install section names it too. Rerun in the empty config: exit 0, the same output.
2. AGENTS.md says two PreToolUse hooks, `plugin details` says `Hooks (1)`. Both are right: `hooks/hooks.json` has two PreToolUse entries, and `details` counts hook events. AGENTS.md 1.3 now says so.
3. Unclear whether the selftest uses the default config. It runs `claude plugin validate .`, which reads only the plugin folder. AGENTS.md 4.3 now says so, and that ICON_MISSING is not a failure. (`-X utf8` is not needed: the selftest sets its own output encoding.)
4. "Restart Claude Code" can't be done headless. AGENTS.md 3.4 now says a new `claude` process loads the plugin and section 4 needs no session; new 3.5 explains `CLAUDE_CONFIG_DIR` for a test install and `--plugin-dir` for a session, since an empty config has no login.
5. Also found while fixing: README told readers to install "Python 3.11 or newer" while AGENTS.md, the README's own line above and the setup skill say 3.9. The README now says to install the current Python 3. Not tested on 3.9 itself (no 3.9 on this machine); a grep found no 3.10-only syntax.

Not tested by the agent: `--no-claude`, the MCP server, any skill run (they need a session).

These are docs-only changes after 7ee872a, so the code reviews of 7ee872a still cover the code that will be pushed.

## Release 0.1.0 (2026-11-20)

Released as v0.1.0 at commit 2631dda (the reviewed code of 7ee872a plus docs-only changes). The repo was created public with the MIT license, `main` and the annotated tag `v0.1.0` were pushed, and the release notes are the CHANGELOG's 0.1.0 section. readme-check `--kind tool` passed (0 fails, 0 warnings) both before and after the tag existed.

Install from GitHub, tested right after the release in an empty `CLAUDE_CONFIG_DIR` with Claude Code 2.1.330:

    > claude plugin marketplace add taosecurity/starfield-modding
    ✔ Successfully added marketplace: starfield-modding (declared in user settings)
    > claude plugin install starfield-modding@starfield-modding
    ✔ Successfully installed plugin: starfield-modding@starfield-modding (scope: user)
    3 userConfig options not yet set — run /plugin configure starfield-modding@starfield-modding in Claude Code, or pass --config KEY=VALUE.
    > claude plugin details starfield-modding@starfield-modding
      Skills (12)  build-mod, evaluate-mod, game-code-rules, log-review, logging-rules, new-mod, patch-day, rebuild-mod, release-check, setup, test-plan, wrap-up
      Hooks (1)  PreToolUse
      MCP servers (1)  papyrus-ref

All three commands exited 0. Still not tested: the interactive `/plugin configure` dialog.

## Planned rename to starfield-agent (2026-11-20)

The user wants the plugin called starfield-agent instead of starfield-modding (2026-11-20). The user chose to wait until the PMTGaps wrap-up is finished, because that session was editing the DD next steps and DevProcess, which name the plugin.

When the wrap-up is done, rename everything in one pass:

- This repo: the plugin and marketplace names in `.claude-plugin`, the skill prefix (`starfield-agent:build-mod` and so on), the MCP tool names, the settings file `.claude/starfield-modding.json` (becomes `.claude/starfield-agent.json`), the hooks, tests, README, AGENTS.md, DESIGN.md and CHANGELOG. Release it as 0.2.0, since the install commands change.
- GitHub: rename the repo to taosecurity/starfield-agent (GitHub redirects the old links), then the local folder.
- Elsewhere: the hub card in `tools\sites.json`, `tools\readme-check\repos.json`, the DD next-steps file `claude-code-plugin-starfield-modding.json`, DevProcess `content.py`, and the memory cards.
- Both reviews before the push, as usual.

- Handed off 2026-11-20: the PMTGaps master took the rename on as step R in `PMTGaps\WORKPLAN.md`, after the wrap-up W (PMTGaps commit 0cc60c5).
- Done in 0.2.0 (2026-11-21): every name in the plugin, docs, hooks and tests says starfield-agent. CHANGELOG 0.1.0 and the history in these notes keep the old name. The hooks and the MCP launcher read both new `starfield-agent.json` files first, then the old `starfield-modding.json` files (project and user): guarded folders from all of them add up, other values come from an old file only where no new file sets them, and a project's old file can't set `papyrus_ref`. Review round 1 found that a pure fallback dropped the old file's guarded folders; round 2 settled the order and the test isolation. Settled: an old file keeps guarding its folders until it is edited or deleted (setup offers to delete it); don't reopen. 110 tests pass, `claude plugin validate` OK, readme-check OK.

## Release review (2026-11-20)

- Both guard policies stay as released: the game-code guard still refuses commits of `.psc` files with official script names, and a project's `.claude/starfield-modding.json` still can't set `papyrus_ref`.
- The plugin is listed on the Development Hub (https://taosecurity.github.io/), with a What's new item.
- Still untested: the interactive `/plugin configure` dialog, and a full real modding session with the stricter guards on.
- The throwaway test folders used by the release tests were deleted.

## 0.2.1 bug hunt (2026-11-23)

- The setup table's checks were run against the released downloads: sf-cut-check 0.2.0, sf-pex-tools 0.1.0 (both scripts), sf-papyrus-ref 0.2.3 and sf-log-collector 2.0.1 pass (exit 0), as the others did in step 1. BuildKit has no local copy to check; its row needs a builder project.
- The guard was run with 24 commands taken from the tools' own `--help` (full paths with spaces, PowerShell's `&`, the sf-pex-tools script names) and behaves as expected.
- Fixed: `--opt="a path with spaces"` was split at the space, so neither the option check nor the path scan saw the real path; `sf-save-reader extract` (writes its second file) was allowed because sf-save-reader took any arguments; `sf-save-health solo --reports` was not an output option. A test covers all three and fails on the old guard.
- `sf-save-health solo` with no `--reports` writes `.\sf-save-health-reports` in the working folder; a run from inside the saves folder is refused by the working-folder rule (any tool but the plain commands, `cd` included), so this needs no fix. Exception found in code-review round 4: a `cd` path written with a backslash before each space (`My\ Games`) is split, so the guard misses that working folder (see "0.2.1 code-review round 4"). sf-papyrus-ref's read-only `diff` and `compare` are not on the list, so they are refused (safe). DESIGN.md's skill table still names older tool versions; it records what each skill was written against.

## 0.2.1 code-review round 2 (2026-11-23)

- Round 2 (v0.2.0..dbeed07) found 2 blocking holes, both in code round 1 added: a PowerShell path ending in `\` before an option (`C:\Mods\ --out <Data>`) joined the next option into its word, and `sf-test-plan logs` counted any output option (`--log`) as `--out`. Two rounds in a row found most of their findings in loop-added code, so the fix simplifies: `words()` no longer keeps a backslash-escaped space inside a word and `value_candidates()` is gone; a command with an output option and a backslash before a space is refused instead (quote the path). Cheap pre-existing holes fixed too: `-o"path"` attached and `--out-dir`-style names. `--json` stays a flag of its own (no public tool has `--json-out` that we know of).

## 0.2.1 code-review round 3 (2026-11-23)

- Round 3 (v0.2.0..940cf71) found 2 blocking: (1) round 2's `words()` pattern read Bash's escaped `\"` as the start of a quoted string, so `\" --out <Data>/y.txt \"` hid the output option (v0.2.0 refused it; loop-added); (2) `sf-test-plan logs ... --out ""` counted as naming a marks file, though the tool then writes beside the report. A pre-existing hole of the same kind as (1): `\"` could hide a `;` and a second command (`cat <Data>/a \"; rm -rf <Data>/x; echo \"`). Fixed by removing a path, not adding parsing: a command that names a guarded place and has a backslash before a quote is refused outright; an empty `--out` value doesn't count. Tests for both fail on the old guard.
- Not fixed (not blocking): stacked short flags with `o` (`-qo<path>`; no public tool is known to take it), and the shortening rule refusing a few read-only prefixes such as `--js` (over-refusal only).

## 0.2.1 code-review round 4 (2026-11-23)

- Round 4 (v0.2.0..cacb687) found 0 blocking: 3 pre-existing holes and 1 nit, so no code changed. Not fixed, all unusual spellings or setups:
  - A Bash `cd` into the saves folder written with escaped spaces (`cd .../My\ Games/Starfield/Saves && sf-save-health solo x.zip`) is split by `words()`, so the working-folder rule misses it. Quoting the path, the usual spelling, is caught. Possible later fix: refuse a `cd` part with a backslash before a space when a guarded place is named.
  - A Bash backslash inside an option name (`\--log`, `--lo\g`) hides an output option, because Bash drops the backslash. Nobody writes that by accident.
  - `sf-mod-check triage` with no `--out` writes beside its input when the input is not inside a game install, for example a plugin in an `extra_guarded` folder.
  - Nit (in loop-added code): the shortening rule reads `--d` (argparse's short form of `--data`) as `--dest`, so it refuses a read-only command. This only over-refuses.

## 0.2.1 security-review round 1 (2026-11-23)

- Round 1 (v0.2.0..a2ce115) found 0 blocking. No change in the range newly lets a writing command into a guarded folder; the newly listed read-only commands (sf-mod-check `diff` and `gap`, sf-save-reader's reading commands, sf-pex-tools `dump` and `where`, sf-papyrus-ref `list` and `data`, `--version`) were checked against each tool's help and source, and they write only through output options the guard catches. No command injection, deserialization, path traversal or private names were found. No code changed.
- Not fixed (not blocking, unusual spellings; a fix would need two more review rounds):
  - `sf-test-plan logs <report> --out <elsewhere> --out ""` passes the guard, because `has_out` (`hooks\guard_game.py` line 222) stays True after the first `--out`, while argparse keeps the last one, so the tool writes `<report>.marks.json` beside the report (proven with sf-test-plan 0.4.0 on a scratch report). It only adds a new JSON file and needs `--out` given twice with the last one empty. v0.2.0 let every `sf-test-plan logs` through, so this is not a regression. Possible later fix: let the last output option decide `has_out`, or refuse a repeated `--out`.
  - Pre-existing: a Bash backslash before an ordinary letter inside a path (`--out .../Dat\a/x.txt`) hides the guarded name, because the guard reads `\` as a folder separator while Bash drops it. The same kind as `\--log` from round 4. Possible later fix: in Bash, refuse an unquoted backslash before a letter or digit when a command has an output option.

## 0.2.1 released

0.2.1 released on 2026-11-23: main pushed (f794a96), annotated tag v0.2.1 pushed, GitHub release v0.2.1 is Latest. release_check.py: 2 of 4 passed; the two FAILs are expected (the repo has no CI workflow, and the release has no assets, as 0.2.0 has none).

## 0.2.2 (Round 4)

- 2026-12-03, relay step 1 (A9 fix): the papyrus_setup_help text and the launcher docstring no longer offer the project's `.claude/starfield-agent.json` for `papyrus_ref` (the launcher ignores it there); they name the environment variable, the plugin option and the user's own file, in the order the launcher reads them. New test `test_help_names_only_places_the_launcher_reads` failed on 0.2.1 and passes now. README and AGENTS.md lines clarified, versions bumped to 0.2.2, CHANGELOG 0.2.2 (undated) with an Example. selftest RESULT: OK (117 tests); readme-check exit 0 (one expected warning until the v0.2.2 tag exists). Leftover seen, not fixed (fix only): DESIGN.md says `tests/test_launcher.py` has 12 tests; it has 16.
- 2026-12-03, relay step 2: code-review round 1 (high, Opus): 0 blocking, 0 in loop-added code (v0.2.1..58afbd6; 2 pre-existing, 5 nits). Fixed in a docs-only commit: PRIVACY.md now lists every settings source and variable read (old starfield-modding.json files, SFMOD_USER_CONFIG, SFMOD_HOOK_LOG, CLAUDE_PROJECT_DIR), says the Papyrus server can start sf-papyrus-ref from any of the three settings or PATH, and its "What it reads" bullets are full sentences; DESIGN.md section 5 item 1 gives the real search order (SF_PAPYRUS_REF first) and the 16-test count. Leftovers for 0.3.0, not blocking: (a) the help says "the first one found wins", but `load_settings` keeps only the first set value, so a stale SF_PAPYRUS_REF hides a good plugin option or user-file value (PATH is still tried; the stub's "What the launcher tried" lines name the stale folder) — try every layer's value, or say "the first one set"; (b) the help's user-file path ignores SFMOD_USER_CONFIG and an unset APPDATA (build it from `_user_config_paths()[0]`); (c) the A9 test checks one exact old wording and not the order (kind E). selftest RESULT: OK; readme-check exit 0.
- 2026-12-03, relay step 3: security-review round 1 (Opus): 0 blocking (v0.2.1..fdc7e7a); it confirmed `load_settings` still skips `papyrus_ref` in project files (`UNTRUSTED_IN_PROJECT`). Receipt written. CHANGELOG 0.2.2 dated 2026-12-03 and AUDIT.md created with the release-review section (both docs only, so no new review round). selftest RESULT: OK.

## 0.2.2 released

0.2.2 released on 2026-12-03: main pushed (892ab9b), annotated tag v0.2.2 pushed, GitHub release v0.2.2 created with the CHANGELOG 0.2.2 section (https://github.com/taosecurity/starfield-agent/releases/tag/v0.2.2), no assets. Code review covered 58afbd6 and security review fdc7e7a; later commits are docs only.

## 0.4.0 released

0.4.0 released on 2026-12-11: main pushed (fd6307c), annotated tag v0.4.0 pushed, GitHub release v0.4.0 made by CI from the CHANGELOG section. It teaches `ba2 find` and the two new sf-mod-check 0.32.0 triage sections (asset reach and menu files, SWF) in evaluate-mod, `edit` in rebuild-mod, and names sf-mod-check 0.32.0 everywhere (the version test needs every mention to agree, so the whole plugin moved to 0.32.0; `ba2 find` needs 0.27.0 and `edit` 0.25.0). The "twelve skills" text is fixed (the 0.1.0 test log says twelve skills it had then, fourteen since 0.3.0; the test_skills.py comment says fourteen). Reviews: 10 code rounds and 10 security rounds, see AUDIT.md. Choices (overnight run): the guard was not changed, so `edit` stays refused when `--data` points into the game's Data folder and the skill sends Game Pass users to `--masters-dir` with copied masters; `--game` was added to the triage commands; all sf-mod-check versions moved together.

## 0.4.2 step 5 (2026-12-22): versions and docs

Python floor 3.11 (CI on 3.11 and 3.13; 3.11 itself is not installed on the development PC, so CI is its first run). Known limits added for the cases left out of 0.4.2, each tried against the guards. Read-only commands new in the latest tools (sf-save-reader ships and outposts, sf-papyrus-ref callers, pex_compare.py summary) are not on the data guard list yet: add them in a later release.

## 0.4.2 step 6 (2026-12-22): bug hunt

No guard bug found. 243 made-up commands (commit messages in here-documents, line continuations, gh options, PowerShell blocks, Git Bash and WSL paths) gave the same answers as 0.4.1 apart from the changes in the CHANGELOG, and nine settings files, good and damaged, were read as the README says. The README and AGENTS.md hook, launcher and `claude plugin` commands gave the documented output, installed from a copy into an empty `CLAUDE_CONFIG_DIR`. Fixed in the docs: AGENTS.md and PRIVACY.md left out some of the uploads the game-code guard checks, and AGENTS.md named only one of its reasons to ask.

## 0.4.2 code review, round 2 (2026-12-22)

Two findings came from the same place: the game-code guard counted brackets by itself, next to the folder tracker (`parts_with_cwd`), which didn't know brackets at all. The tracker now follows a `cd` in brackets, in a `{ }` block or after a keyword, and a closing bracket gives back the folder from before it. The game-code guard's own counting and its "a cd in brackets" question are gone: it checks the upload in the folder the command goes to. Limits: Bash reads brackets as a subshell, PowerShell doesn't, and the tracker follows Bash; both branches of an `if` are read as if they ran.

A `#` starts a comment only when no quote follows it on its line, because the guards' word splitter doesn't know escaped quotes in the command as written (since round 3 `shell_view` rewrites them; since round 4 the game-code guard reads only that view, the data guard both). A comment with a quote in it therefore still counts as arguments, and git's error about them makes the guard ask.

## 0.4.2 code review, round 3 (2026-12-22)

`shell_view` now writes an escaped quote inside "..." as `"'"'"`, which the word splitter and `split_command` read the way the shell does. On 4,000 random Bash commands the words of the view match what Bash prints, apart from `\\`, which the view keeps as two characters. Left as they are, with a README Known limits line: PowerShell's own reading of `/tmp` and of a folder change in `@( )`, a bare `pushd`, `git subtree push` and `git submodule foreach`.

## 0.4.2 code review, round 4 (2026-12-22)

The game-code guard no longer checks a command twice. The first pass, on the command as written, split text at escaped quotes and refused a release because of a file name in its notes. Only `shell_view`'s reading counts now, which also took out the code that sorted the two passes' questions. The data guard still checks both, because it refuses rather than guesses. Left as they are, with README Known limits lines: a `cd` that fails, a `pushd` in brackets, a guarded folder's name with a closing bracket after it, `GIT_DIR` in brackets and `GIT_INDEX_FILE`.

## 0.4.2 code review, round 5 (2026-12-22)

The question about a missing upload file took pieces of release notes for files when the notes had quotes inside quotes (a here-document, a here-string, `"$(cat "x y")"`), because the word splitter can't follow those. It now covers only the files named before such text. Files named after it are still checked when they exist. Left as they are, with README Known limits lines: uploads in a `case` branch, after `NAME=$(a command)`, behind `env` or `xargs` with a quoted value, and in `bash -ce`; `<(...)` and `<<<`; an official file's name in the middle of a quoted phrase in a here-document, or in a comment after the command; and other `Set-Location` options before the folder.

## 0.4.2 code review, round 6 (2026-12-22)

One blocking find, in the docs: README and AGENTS.md said every refusal starts with `starfield-agent guard:`, but the game-code guard's starts with `starfield-agent game-code guard:`. A test now takes the words from the hooks and looks for them in both files. The `game-code-rules` and `patch-day` skills gained what 0.4.2 and sf-patch-day 0.8.1 added. Left as they are, with README Known limits lines: a splatted array of upload files (`@files`), `Start-Process`, `Set-Location -Path:<folder>` with a colon, and a `cd` without a folder.

## 0.4.2 code review, round 7 (2026-12-22)

Three blocking finds, all in code 0.4.2 added. (1) The words of a quoted phrase in a commit message's here-document were read as files, and a path outside the repo among them (`~/x`, `/tmp`) made the guard ask. Such words are now left out: git commits nothing when a path is outside the repo, so they can only be text. (2) The question about a missing upload file came up for a PowerShell expression after `--notes`, its third false alarm in three forms (rounds 3, 5 and 7), so it is gone, as rule C4 asks. A file that exists is still checked. (3) The question about more than 40 scripts gave advice that didn't help on a push. One small one rode along: one-line JSON in a command was read again from each of its braces (48 KB took 23 seconds). Left as they are, with README Known limits lines: files the same command makes, `git stage`, a `cd` in a function's body or a `Start-Job` block, and a setting named twice in a settings file.

## 0.4.3: the data guard's read-only commands (2026-12-22)

Every tool in `READ_ONLY_TOOLS` was looked up on GitHub on 2026-12-22: sf-mod-check 0.35.1, sf-save-health 0.8.3, sf-save-reader 0.7.0, sf-cut-check 0.3.2, sf-load-order 0.5.2, sf-patch-day 0.9.0, sf-pex-tools 0.5.1, sf-papyrus-ref 0.4.0, papyrus-log-check 0.6.2, sf-test-plan 0.6.1 and sf-log-collector 2.2.0. Their `--help` and `AGENTS.md` were read for what each command writes. Each added command also ran on made-up files, and the files in its input folder were the same before and after.

| Command that wasn't listed | Writes | Listed now |
| --- | --- | --- |
| `sf-save-reader ships`, `outposts` | nothing (`--log` aside, as in every row) | yes |
| `pex_compare.py summary` | nothing | yes |
| `sf-papyrus-ref callers`, `compare`, `diff` | nothing | yes |
| `sf-patch-day fingerprint` | nothing | yes |
| `sf-patch-day creations` | its own copy of the game's catalog, in `%LOCALAPPDATA%\sf-patch-day` or where `--saved` says | yes, with `--saved` as an output option |
| `sf-test-plan compare-builds`, `check-build` | nothing | yes |
| `sf-papyrus-ref build-local`, `html` | a cache, a site | no |
| `sf-papyrus-ref mcp` | nothing, but it is a server that Claude Code starts | no |
| `sf-test-plan build`, `render`, `import`, `rules`, `edit`, `new`, `ngplus` | a page, `--assets` files, a results file, a rule file or a plan | no |
| `sf-mod-check clean`, `patch`, `edit`, `ba2 extract` | a report, a plugin, files | no |
| `sf-save-reader extract`, `ba2_extract.py extract`, `model_render.py` | a file, files, a picture | no |
| `sf-cut-check spike` | nothing by its README, not run: it reads the whole game to test the tool itself | no |

No command already on the list has gained an option that writes and isn't covered. sf-log-collector's program is `Collect-StarfieldTestLogs.ps1`, which isn't listed: it finds the game and the saves itself, and with `-GamePath` or `-SavesDir` on a guarded folder it is refused.

## 0.4.3: fixes, commits and tests

| Fix | Commit | Test |
| --- | --- | --- |
| Documents' `Data` folder is guarded | 4492491 | `FileTools.test_documents_data_refused` |
| `*>` right after a Bash wildcard | cf3160b | `Release043Uploads.test_bash_wildcard_right_before_a_redirection` |
| `git stage` | 521bda6 | `Release043Uploads.test_git_stage_is_git_add` |
| ``NAME=`...` `` uploads | 3a01007 | `Release043Uploads.test_upload_whose_output_is_saved_with_backticks` |
| release files from `@files` | 5bfaf17 | `Release043Uploads.test_files_from_a_powershell_list_ask` |
| `cd` in a function body or job | d5cad60 | `Release043Folders` in both test files |
| guarded name before a bracket | ac54640 | `Release043Folders.test_guarded_name_right_before_a_bracket_or_redirection` |
| relative `papyrus_ref` | 48649f9 | `Release043PapyrusRef.test_setting_that_is_not_a_full_path_is_ignored` |
| script name with a leading dash | 6b6016e | `Release043PapyrusRef.test_script_name_that_starts_with_a_dash_is_looked_up` |
| `papyrus_ref` naming the file | ef82d40 | `Release043PapyrusRef.test_setting_may_name_the_file_itself` |
| unfilled variable in a folder setting | f471775 | `Release043Settings.test_folder_with_a_variable_that_is_not_set_gets_a_note` |
| folder setting named twice | 4a26239 | `DamagedSettings.test_same_folder_setting_twice_refused` |
| quote in a here-document or here-string | 5efa493 | `Release043Text.test_upload_after_a_here_document_with_a_quote`, `..._here_string_...` |
| PowerShell line ending in a backslash | 33fb2bb | `Release043Text.test_upload_after_a_powershell_line_that_ends_in_a_backslash` |
| comment or folder ending in the escape character | 87bc86c | `Release043Text.test_upload_after_a_comment_or_folder_that_ends_in_the_escape_character` |
| quotes in `"$(cat <<'EOF' ...)"` | a526715 | `Release043Text.test_official_name_in_a_quoted_phrase_of_the_notes` |
| comment after a release command | 99b6052 | `Release043Text.test_comment_after_a_release_that_names_an_official_file` |
| own script refused: the message says why | 03825c6 | `Release043PapyrusRef.test_refused_script_says_what_a_cache_of_your_own_scripts_does` |
| repeated words looked up once | 974975c | `Release043LongText.test_repeated_words_are_looked_up_once_per_folder` |
| many braces read once | 3f43a7e | `Release043LongText.test_a_line_with_many_braces_is_read_once` |
| a function called from another folder (review round 1) | 87178fc | `Release043Folders.test_upload_after_calling_a_function_from_another_folder` |
| apostrophes on two lines after a `#` in a here-document (review round 1) | 5cde08f | `Release043Text.test_two_apostrophes_on_two_lines_after_a_number_sign` |
| PowerShell block comments (review round 1) | c7e432d | `Release043Text.test_upload_beside_a_powershell_block_comment` |
| `cd` in a here-document's text (review round 2) | 3239098 | `Release043Folders.test_upload_after_a_here_document_with_a_folder_change` |
| apostrophes after a `#` inside a word (review round 2) | 4c11cc5 | `Release043Text.test_two_apostrophes_on_two_lines_after_a_number_sign_inside_a_word` |
| no note about `$PWD` (review round 2) | dbada2c | `Release043Settings.test_folder_settings_that_need_no_note` |
| a code span that ends in `=` in a here-document (review round 3) | faeba4a | `Release043Uploads.test_upload_after_a_here_document_with_a_code_span_that_ends_in_an_equals_sign` |
| a folder change after `if ("$x") {` (review round 4) | 5c703a9 | `Release043Folders.test_upload_after_a_block_with_a_quoted_condition` |
| a function in a here-document's text (review round 4) | 090b43a | `Release043Folders.test_upload_after_a_script_with_a_function_of_the_same_name` |
| guarded name after `>` or in a list (review round 4) | 0ca6c6f | `Release043Folders.test_guarded_name_right_after_a_redirection_or_in_a_list` |
| no launcher note about `$PWD` (review round 4) | bfb9b9f | `SettingsNoteTests.test_only_an_unfilled_variable_gets_a_note` |
| no refusal for a dot or the working folder's path in brackets (review round 5) | 30a0dfe | `Release043Folders.test_text_that_names_the_working_folder` |
| guarded name after `>&` (review round 5) | 30a0dfe | `Release043Folders.test_guarded_name_right_after_a_redirection_or_in_a_list` |
| ten reading commands | 4a32e47 | `Release043ReadingCommands.test_newer_reading_commands_allowed` |

## 0.4.3: versions and skill examples (2026-12-22)

Each tool's newest release was looked up on GitHub on 2026-12-22 (about 3:15 PM ET); the versions are in `tests/tool_versions.json`, and they are looked up again before the release. A second look later on that day (about 5:15 PM ET) found sf-load-order 0.5.3, sf-save-reader 0.7.1 and papyrus-log-check 0.6.3, a third found sf-patch-day 0.9.1, and a fourth (about 6:40 PM ET) found BuildKit 0.10.2 and sf-save-health 0.8.4. Their release notes name no new command or option, so the data guard's lists stay as they are, and the skills' examples weren't run again. For the data guard's lists, these five tools were checked in the older versions named above (sf-load-order 0.5.2, sf-save-reader 0.7.0, papyrus-log-check 0.6.2, sf-patch-day 0.9.0 and sf-save-health 0.8.3); of the newer ones only the release notes were read, and for sf-patch-day and sf-save-health the `--help` too. The skills' command examples ran once on made-up input.

- Not run: `sf-mod-build build`, `compile` and `repack` of a real build (they need the Creation Kit's compiler and Archive2 on the game's own files; only `--help` for `build` and `compile`, and `repack` on a made-up zip), `sf-mod-check voice-lines`, `text` and `cell` on records that hold lines or cells (the made-up plugins have none), `sf-save-health solo` on a real before-and-after pair, and `gh`/`git` uploads.
- Three skill sentences were corrected: `log-review` (`--scripts` can't go with `--rules`), `test-plan` (`compare-builds` leaves out documents and pictures) and `patch-day` (`drift check` also exits 1 on an unknown key in the mods file, since sf-patch-day 0.9.0).
