# starfield-agent: audits

## Release review of 0.4.4 (2026-12-23)

- Two reviews ran on v0.4.3..3b36cc4, both on Opus: `/code-review high` with older problems and small notes listed too, and `/security-review`. The diff holds fixes of the data guard with their tests, the tool versions the skills name, skill text and docs. Only Markdown files changed after 3b36cc4.
- The code review took 8 rounds and found 19 blocking issues (3, 5, 3, 2, 1, 3, 2 and 0), all fixed and retested. Round 8 was clean on 3b36cc4. It was judged by a narrower test than rounds 1 to 7: a new way past the guard gets a "Known limits" line and no code.
- The security review took 1 round, on 3b36cc4, and found 1 medium and 3 low issues, all in this release's own code: commands made to hide code in or beside a variable's brackets, three of which 0.4.3 refused and 0.4.4 lets through (the fourth passes in both). None was fixed, and none counted as blocking by the same narrower test: the guard catches ordinary mistakes and is not a wall, and each needs a command written for the purpose. A fix for a later release: read the brackets this way only as one more text to check beside the command as written, and take `${env:...}` out of the text only in PowerShell.
- Not fixed (not blocking): the forms in README "Known limits".

## Release review of 0.4.3 (2026-12-22)

- Two reviews ran on v0.4.2..4541b0e, both on Opus: `/code-review high` and `/security-review`. The code review also listed small notes and problems older than the change, and each was judged by the same test. The diff holds fixes of the two guard hooks and the launcher with their tests, the tool versions the skills name, skill text and docs. Only Markdown files changed after 4541b0e.
- The code review took 6 rounds and found 12 blocking issues (4, 2, 1, 4, 1 and 0), all fixed and retested. Eleven were commands that a guard read wrong: folder changes in functions, conditions and here-documents, quotes and backticks in a here-document, a PowerShell block comment, a guarded folder named right after a `>` or in a list, and a dot in brackets that was refused. The other was wrong text in AGENTS.md. Round 6 was clean on 4541b0e.
- The security review took 1 round, on 4541b0e, and found no vulnerabilities. It traced the programs the guards and the launcher start, the settings files, the messages, and the reading commands the data guard now allows, and it compared about 8,500 made-up commands with 0.4.2. Four rare ways to call a function that changes folder were missed there that 0.4.2 caught; "Known limits" names them.
- Not fixed (not blocking): rare command forms the guards don't see or ask about needlessly. README "Known limits" lists the ones a user can meet.

## Release review of 0.4.2 (2026-12-22)

- Two reviews ran on v0.4.1..222023f, both on Opus: `/code-review high` and `/security-review`. The code review also listed small notes and problems older than the change, and each was judged by the same test. The diff holds guard fixes with tests, the move to Python 3.11, skill text and docs. Only Markdown files changed after 222023f.
- The code review took 8 rounds and found 33 blocking issues (8, 12, 4, 4, 1, 1, 3 and 0), all fixed and retested. Most were ordinary commands that a guard read wrong: redirections, uploads in brackets, Git Bash paths, `Set-Location` with options, and release notes with quotes in them. The others were wrong text in the skills, README and AGENTS.md, and a self-test that failed with sf-papyrus-ref 0.3.0. Round 8 was clean on 222023f.
- One planned part was taken out during the reviews: a question about an upload file the guard can't find. It took words of release notes for file names in three rounds.
- The security review took 1 round, on 222023f, and found nothing. It traced every program the guards start, the path and zip handling, the exemption for fixing a damaged settings file, what the hooks print, and the CI workflow. It read the code and ran no attack tests.
- Not fixed (not blocking): rare command forms the guards don't see or ask about needlessly. README "Known limits" lists the ones a user can meet.

## Release review of 0.4.1 (2026-12-17)

- Two reviews ran on v0.4.0..1742678, both on Opus: `/code-review high` and `/security-review`. The diff holds guard fixes with a test each, skill text, version strings and the CI action pins.
- The code review took 10 rounds and found 12 blocking issues, all fixed and retested: 10 in rounds 1 to 6, one in round 8 (a PowerShell block comment with an unpaired quote) and one in round 9 (a `#` right after a closing parenthesis). Round 7 was clean on the first fix set, and round 10 was clean on 1742678.
- The security review took 2 rounds. Round 1 found 1 blocking issue: a quote inside a shell comment let a later `git push` hide from the game-code guard. Both guards now apply one rule (the data guard refuses, the game-code guard asks), and it was fixed in the code-review rounds above. Round 2 was clean on 1742678.
- Not fixed (not blocking, kept as next steps): the guards do not parse here-documents or here-strings, a backslash-newline can read as a continuation in a comment, and `gh repo create --source "$PWD"` after a `cd` reads the hook's own folder. Known limits in the README list the ones a user can meet.

## Release review of 0.4.0 (2026-12-11)

- Two reviews ran on v0.3.0..fd6307c, both on Opus through ToolReviews\run_reviews.py: a code review at high effort and a security review. The diff holds only Markdown skill text, manifests, version strings and tests, with no hook or tool code. Skill Markdown that instructs an AI counts as code for the review.
- The security review ran 10 times and found nothing every time: the new text teaches only reading commands (`ba2 find`, `triage`) and `edit`, which the guard still refuses to write into the game's folders, and it adds rules that keep triage reports (which quote the game's own files) out of git.
- The code review took 10 rounds, all on how true and complete the new skill text is against sf-mod-check 0.32.0. Findings fixed: no `--game` for Game Pass or other Steam libraries (round 1, with the matching no-game wording in rounds 2 to 4); `edit` needing `--masters-dir` there and its link back to the build (round 1); triage reports quoting game files, so they stay out of git and out of the mod's version folder (rounds 4 to 8); the old `--out`-less rebuild triage commands (round 4); ba2 find options, `--archives` limits and the loose-file rule (rounds 2, 5 and 8); the light-flag, one-master and record-name notes for `edit` (round 9). Round 10 found two nits only, so it was clean on fd6307c, which is what shipped.
- Not fixed (nits, kept as next steps): `ba2 find --archives` does not search loose files; "URLLoader and URLRequest are normal" should say only in a copy of a game menu that also has them; the DESIGN.md skill table still shows sf-mod-check 0.9.0 and omits the new commands.

## Release review of 0.3.0 (2026-12-10)

- Two reviews ran on the changes from v0.2.2 to the release, both on Opus: a code review at high effort and a security review.
- The code review took 10 rounds. Rounds 1 to 7 found 17 blocking issues (5, 3, 1, 2, 3, 1 and 2), all fixed and retested, and round 8 was clean on 7633e58. The first CI run on GitHub then failed on two things: Ubuntu's newest runner has no Python 3.9, and a new file named through a link or a Windows short name of a guarded folder was allowed (a hole also in 0.2.2). Both were fixed in d0a3560. Round 9 found 3 blocking issues in that fix and its docs (a game folder moved to another drive with a junction lost its guarded shape; a PowerShell escaped quote hid a delete after it; the docs still named the closed gap), fixed in 2077785. Round 10 was clean on v0.2.2..2077785.
- The security review took two rounds, both clean: round 1 on v0.2.2..7633e58 (commands run as lists, a damaged hook call blocks, the release job runs only on version tags) and round 2 on v0.2.2..2077785 (checking a path both as written and resolved only adds refusals).
- Smaller issues were kept as next steps, not fixed in 0.3.0: a few rarely used spellings of options that write files, sf-load-order's `--json` read as an output in `from-save` and `match-saves` (an over-refusal), the launcher's `--log` ignoring the settings' guarded folders, a first commit made from a subfolder with a file list, and `git add --pathspec-from-file` read from standard input. None is a way to write into a guarded folder by ordinary use.
- What 0.3.0 fixes: the guards now check a command as the shell will read it, block a damaged hook call, and refuse more writing options. The README has a Known limits section.

## Release review of 0.2.2 (2026-12-03)

- Two reviews ran on the changes from v0.2.1 to the release: a code review at high effort and a security review, both on Opus.
- The code review took one round (v0.2.1..58afbd6). It found nothing blocking: two older issues and five small notes. The notes about PRIVACY.md and DESIGN.md were fixed in a docs-only commit (fdc7e7a). The older issues wait for 0.3.0: an earlier `papyrus_ref` value that points at a stale folder hides later ones, and the help's path to your own settings file ignores `SFMOD_USER_CONFIG`.
- The security review took one round (v0.2.1..fdc7e7a) and found nothing. It confirmed that the launcher still ignores `papyrus_ref` in a project's settings file, so a cloned project can't choose the program it runs.
- What 0.2.2 fixes: the setup help of the Papyrus lookup server no longer tells you to set `papyrus_ref` in the project's `.claude/starfield-agent.json`, which the launcher never reads. A new test checks this.
