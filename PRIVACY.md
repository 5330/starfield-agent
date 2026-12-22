# Privacy

starfield-agent is a plugin for Claude Code. The plugin itself runs on your own computer. It collects no data and makes
no network connections of its own.

## What the plugin does not do

- It has no telemetry, analytics, crash reporting or update checks.
- It never uploads anything. Uploads to Nexus Mods and Bethesda Creations are for you to do.
- It never changes the game's files, your saves or your load order. Its guards refuse such changes.

## What goes to Claude

The plugin is instructions and guards for Claude Code, so the AI assistant is part of the picture. Claude Code sends
your conversation, and every file and command output the assistant reads while it works for you, to Anthropic's
servers. What Anthropic does with that is covered by Claude Code's own terms and privacy policy, not by this plugin.
The skills tell the assistant to run the public modding tools and read their output, so a skill such as `log-review`
or `evaluate-mod` puts the logs and plugin names it reads into the conversation. Check what you are asking it to
read before you ask, and keep your own private notes and saves out of the project folder if you don't want them read.

## What it reads

- The hooks and the Papyrus lookup server read the settings in this order. First come the environment variables
  `SFMOD_GAME_DIR`, `SFMOD_SAVES_DIR`, `SFMOD_EXTRA_GUARDED` and `SF_PAPYRUS_REF`, then the plugin options (which
  Claude Code passes as `CLAUDE_PLUGIN_OPTION_...` variables). Next come the project's `.claude\starfield-agent.json`
  (the project is the folder in `CLAUDE_PROJECT_DIR`, else the current folder) and your own
  `%APPDATA%\starfield-agent\starfield-agent.json` (on Linux and macOS
  `~/.config/starfield-agent/starfield-agent.json`). Last come the files from before 0.2.0, when the plugin was
  called starfield-modding: the project's `.claude\starfield-modding.json` and your own `starfield-modding.json`
  next to the new file. The variable `SFMOD_USER_CONFIG`, when set, names one file that replaces both of your own.
- For each command or file edit the assistant is about to make, the hooks read the command text and the file paths.
  They check whether it touches a guarded folder: the game's `Data` folder, the `Data` folder in Documents, the
  saves folder, `Plugins.txt`, `ContentCatalog.txt` and any folder you add.
- Before a `git add`, `git commit`, `git push`, `gh release create` or `upload`, `gh gist create` or `edit`, or
  `gh repo create --push`, the game-code guard lists the files that command would carry, including those inside a
  `.zip`. It reads the first 4,096 bytes of the text files, to see whether they hold decompiled game code.
- The hooks read the variable `SFMOD_HOOK_LOG` to learn whether to write their troubleshooting log (see below).

## What it writes

The hooks write nothing, with one exception you turn on yourself: if you set the environment variable `SFMOD_HOOK_LOG`
to a file path, both guards append what they read and decided to that file. The Papyrus lookup server writes a log
only when started with `--log <file>`. The `setup` skill writes the settings file named above, and only after you
agree.

The skills run the public tools (sf-mod-build, sf-mod-check, sf-papyrus-ref, sf-test-plan, sf-load-order and others).
What those tools write is covered by their own PRIVACY.md files.

## Other programs it starts

The game-code guard runs `git` on the repository of the command it checks, and, when it is installed, `sf-papyrus-ref`
to ask whether a script name is one of the official scripts. The Papyrus lookup server (`papyrus-ref`) starts
`sf-papyrus-ref` from the first folder named in the `SF_PAPYRUS_REF` environment variable, the plugin's
`sf-papyrus-ref folder` option or `papyrus_ref` in your own settings file. If none is set, it starts the
`sf_papyrus_ref.py` or `sf-papyrus-ref` it finds on `PATH`. A project's settings file can't name this program. Both run on your computer, and neither
connects to the network.

## Personal data

The plugin handles none of its own. Logs you ask for can hold folder paths with your Windows user name; read them
before you share them.

## Downloading it

Installing the plugin from GitHub is covered by GitHub's own
[privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement).
starfield-agent's author receives only the public download counts GitHub shows.

## Questions

Open an issue at https://github.com/taosecurity/starfield-agent/issues.
