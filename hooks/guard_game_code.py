"""starfield-agent game-code guard: keep Bethesda's files and code out of commits, pushes, releases and gists.

A Claude Code PreToolUse hook (DESIGN.md section 4.2) for Bash and PowerShell. It acts only on `git add`,
`git commit`, `git push`, `gh release create`, `gh release upload`, `gh gist create`, `gh gist edit` and
`gh repo create --source <folder> --push` (every commit of the folder's HEAD), lists the files that would go up,
and then:

- refuses (exit 2, reason on stderr) official plugins and archives by name, the game's and the Creation Kit's
  executables, the Creation Kit's script-source zip, Ghidra and IDA databases, saves, sf-mod-check triage reports
  (`*-triage.html`, `.txt`, `.json`, which quote the game's files), `.psc` files in the Creation
  Kit's `Scripts/Source/Base` folder, and `.psc` files whose name sf-papyrus-ref knows as an official script;
- asks the user (permissionDecision "ask") about a file whose first lines look like decompiler output, because
  that test is a guess and the user's own file may trip it;
- lets everything else through (exit 0).

Zips are opened and their members checked, whether they are on disk (git add, gh) or in git (commit, push). When the
files can't be listed, a zip can't be read, or a limit leaves something unchecked (MAX_LOOKUPS, MAX_ZIP_MEMBERS,
MAX_MATCHES), it asks instead of letting the command through. It also asks about a git or gh upload it sees but
doesn't check: one behind a bracket, a keyword or another program (LEAD, SHELLS), an alias, or one whose repo is named
by --git-dir or GIT_DIR. Notes on an allowed command are shown to the user.

It only reads: `git diff`, `git log`, `git ls-files`, `git for-each-ref`, `git cat-file` and `git add --dry-run`
(push revisions go after --end-of-options, so a refspec can't become a git option). It never runs the command
itself and never changes the repo. Standard library only.
"""

import json
import os
import re
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfmod_config as cfg  # noqa: E402
from guard_game import (CD_COMMANDS, argument_words, parts_with_cwd, program_and_args, ps_quotes,  # noqa: E402
                        shell_view, split_command, words)

OFFICIAL_PLUGINS = {"starfield.esm", "constellation.esm", "oldmars.esm", "shatteredspace.esm",
                    "blueprintships-starfield.esm"}
OFFICIAL_PLUGIN_RX = re.compile(r"^sfbgs[0-9a-z]*\.es[mlp]$")
OFFICIAL_ARCHIVE_RX = re.compile(r"^(starfield|constellation|oldmars|shatteredspace|blueprintships-starfield|"
                                 r"sfbgs[0-9a-z]*) - .*\.ba2$")
OFFICIAL_FILES = {"starfield.exe": "the game's executable", "creationkit.exe": "the Creation Kit's executable",
                  "contentresources.zip": "the Creation Kit's zip of official script sources"}
DATABASE_SUFFIXES = {".gpr": "a Ghidra project", ".i64": "an IDA database", ".idb": "an IDA database",
                     ".sfs": "a Starfield save"}
# sf-mod-check triage's reports (<mod>-triage.html, .txt, .json) quote lines and names from the game's own files.
TRIAGE_REPORT_RX = re.compile(r"-triage\.(html|txt|json)$")
TEXT_SUFFIXES = {".psc", ".c", ".cpp", ".cc", ".h", ".hpp", ".txt", ".java", ".pas"}

# Signs of decompiler output in a file's first lines. A guess, so a match asks the user instead of refusing.
BANNER_RX = [
    re.compile(r"decompiled\s+(by|with)\s+champollion", re.I),
    re.compile(r"^\s*(//|;|/\*|#)\s*decompiled\s+(by|with|using)\b", re.I | re.M),
    re.compile(r"hex-rays\s+decompiler", re.I),
    re.compile(r"/\*\s*WARNING:\s*(Could not recover|Globals starting with|Removing unreachable|"
               r"Unknown calling convention)", re.I),
]
GHIDRA_NAMES = re.compile(r"\b(FUN|LAB|DAT)_[0-9a-fA-F]{8,}\b")
GHIDRA_TYPES = re.compile(r"\bundefined[1248]?\b")

HEAD_BYTES = 4096
MAX_CONTENT_READS = 300
MAX_LOOKUPS = 40
MAX_ZIP_MEMBERS = 5000
MAX_MATCHES = 5000


class Findings:
    def __init__(self):
        self.refused, self.asked, self.notes = [], [], []

    def add(self, verdict, item, reason):
        (self.refused if verdict == "refuse" else self.asked).append(f"{item}: {reason}")


# --------------------------------------------------------------------------------------------- the checks

class PapyrusNames:
    """Asks sf-papyrus-ref whether a script name is official (`script <name>`: exit 0 found, 1 not found). Names it
    was not asked about (over MAX_LOOKUPS) or gave no clear answer for are kept, so check_command can ask."""

    NOT_FOUND = b"no script by that name"   # what it prints for an unknown name; a crash also exits 1

    def __init__(self, settings, cwd=None):
        self.cmd = None
        folder = settings.get("papyrus_ref")
        if isinstance(folder, str) and folder:
            script = os.path.join(cfg.expand(folder), "sf_papyrus_ref.py")
            if os.path.isfile(script):
                self.cmd = [sys.executable, "-I", script]
        if not self.cmd:
            found = cfg.safe_which(["sf_papyrus_ref.py"], cwd)
            if found:
                self.cmd = [sys.executable, "-I", found]
            else:
                found = cfg.safe_which(["sf-papyrus-ref"], cwd, batch=False)
                if found:
                    self.cmd = [found]
        self.cache, self.missing_used = {}, False
        self.over_limit, self.unanswered = {}, {}   # lower-case name: the name as written

    def is_official(self, name):
        if not self.cmd:
            self.missing_used = True
            return None
        key = name.lower()
        if key in self.cache:
            return self.cache[key]
        if len(self.cache) >= MAX_LOOKUPS:
            self.over_limit[key] = name
            return None
        result = None
        try:
            proc = subprocess.run(self.cmd + ["script", name], capture_output=True, timeout=20)
            if proc.returncode == 0:
                result = True
            elif proc.returncode == 1 and self.NOT_FOUND in proc.stdout:
                result = False
        except (OSError, subprocess.SubprocessError):
            pass
        if result is None:
            self.unanswered[key] = name
        self.cache[key] = result
        return result

    def ask_about_unchecked(self, findings):
        for names, why in ((self.over_limit, f"the guard looks up at most {MAX_LOOKUPS} script names per command; "
                                             "adding and committing the scripts in smaller groups checks them all"),
                           (self.unanswered, "sf-papyrus-ref gave no clear answer; run its script command with that "
                                             "name to see why")):
            if names:
                findings.add("ask", f"{len(names)} .psc name(s) not checked against the official scripts "
                             f"(the first is {next(iter(names.values()))})", why)


def check_name(path, findings, names, shown=None):
    """Checks that need only the file's path. Returns True when it was refused."""
    shown = shown or path
    p = path.replace("\\", "/")
    base = p.rsplit("/", 1)[-1].lower()
    lower = p.lower()
    suffix = os.path.splitext(base)[1]
    if base in OFFICIAL_PLUGINS or OFFICIAL_PLUGIN_RX.match(base):
        findings.add("refuse", shown, "an official Starfield plugin")
    elif OFFICIAL_ARCHIVE_RX.match(base):
        findings.add("refuse", shown, "an official Starfield archive")
    elif base in OFFICIAL_FILES:
        findings.add("refuse", shown, OFFICIAL_FILES[base])
    elif suffix in DATABASE_SUFFIXES:
        findings.add("refuse", shown, DATABASE_SUFFIXES[suffix])
    elif any(part.endswith(".rep") for part in lower.split("/")[:-1]):
        findings.add("refuse", shown, "part of a Ghidra project (.rep folder)")
    elif TRIAGE_REPORT_RX.search(base):
        findings.add("refuse", shown, "an sf-mod-check triage report, which quotes the game's own files; keep "
                     "it outside the repo")
    elif suffix == ".psc" and "scripts/source/base/" in "/" + lower:
        findings.add("refuse", shown, "an official script source (the Creation Kit's Scripts/Source/Base folder)")
    elif suffix == ".psc" and names.is_official(os.path.splitext(p.rsplit("/", 1)[-1])[0]):
        findings.add("refuse", shown, "has the name of an official script (sf-papyrus-ref knows it); if you "
                     "wrote it yourself, give it your mod's prefix")
    else:
        return False
    return True


def check_head(head, findings, shown):
    text = head.decode("utf-8", errors="replace")
    for rx in BANNER_RX:
        if rx.search(text):
            findings.add("ask", shown, "its first lines look like decompiler output")
            return
    if len(GHIDRA_NAMES.findall(text)) >= 2 and GHIDRA_TYPES.search(text):
        findings.add("ask", shown, "its first lines look like Ghidra decompiler output (FUN_/DAT_ names)")


def wants_content(path):
    return os.path.splitext(path.lower())[1] in TEXT_SUFFIXES


def take_read(budget):
    """budget is [files read, files left unread]. True when one more file's first lines may be read; otherwise the
    file is counted as left unread (checked by name only) and False is returned."""
    if budget[0] < MAX_CONTENT_READS:
        budget[0] += 1
        return True
    budget[1] += 1
    return False


def check_zip(source, findings, names, shown, reads):
    """A zip's members (source is a path or a file object): name checks, then the first lines of text members.
    A zip that can't be read is asked about, because its members went unchecked."""
    try:
        with zipfile.ZipFile(source) as z:
            members = z.infolist()
            if len(members) > MAX_ZIP_MEMBERS:
                findings.add("ask", shown, f"the guard checks at most {MAX_ZIP_MEMBERS} files in a zip, so "
                             f"{len(members) - MAX_ZIP_MEMBERS} of its {len(members)} were not checked")
            for info in members[:MAX_ZIP_MEMBERS]:
                member = f"{shown} -> {info.filename}"
                if check_name(info.filename, findings, names, member) or info.is_dir():
                    continue
                if wants_content(info.filename) and take_read(reads):
                    with z.open(info) as f:
                        check_head(f.read(HEAD_BYTES), findings, member)
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as e:
        findings.add("ask", shown, f"it could not be read as a zip ({e}), so its contents were not checked")


def check_local_file(path, findings, names, shown=None, reads=None):
    """A file on disk: name checks, then a zip's members, then the first lines of a text file."""
    shown = shown or path
    if check_name(path, findings, names, shown):
        return
    if path.lower().endswith(".zip") and os.path.isfile(path):
        check_zip(path, findings, names, shown, reads)
        return
    if wants_content(path) and os.path.isfile(path) and take_read(reads):
        try:
            with open(path, "rb") as f:
                check_head(f.read(HEAD_BYTES), findings, shown)
        except OSError:
            pass


# --------------------------------------------------------------------------------------------- git

# The git program, found with cfg.safe_which (never in the working folder or the project, where a cloned repo could
# plant its own git.exe: Windows looks in the current folder before PATH). Set by check_command.
_GIT = {"path": None}


def git_program():
    if not _GIT["path"]:
        raise RuntimeError("git was not found on PATH outside the project folder")
    return _GIT["path"]


def git(repo, *args):
    # stdin closed: a list git would read from standard input must never come from the guard's own input
    proc = subprocess.run([git_program(), "-C", repo, *args], capture_output=True, timeout=60,
                          stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or f"git {args[0]} failed")
    return proc.stdout


def git_blob_head(repo, spec):
    try:
        proc = subprocess.run([git_program(), "-C", repo, "cat-file", "-p", spec], capture_output=True, timeout=30)
        return proc.stdout[:HEAD_BYTES] if proc.returncode == 0 else b""
    except (OSError, subprocess.SubprocessError, RuntimeError):
        return b""


MAX_ZIP_BLOB = 512 * 1024 * 1024


def check_git_zip(repo, spec, findings, names, shown, reads):
    """A zip stored in git (spec such as ':path' or '<commit>:path'): read the blob and check its members."""
    import io
    try:
        size = int(git(repo, "cat-file", "-s", spec).strip() or 0)
        if size > MAX_ZIP_BLOB:
            findings.add("ask", shown, f"a {size // (1024 * 1024)} MB zip, too large for the guard to open")
            return
        check_zip(io.BytesIO(git(repo, "cat-file", "blob", spec)), findings, names, shown, reads)
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as e:
        findings.add("ask", shown, f"the guard could not read this zip from git ({e})")


def zsplit(raw):
    return [x for x in raw.decode("utf-8", errors="replace").split("\0") if x]


COMMIT_VALUE_OPTS = {"-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message",
                     "--author", "--date", "--fixup", "--squash", "-t", "--template", "--cleanup", "--trailer"}
PUSH_VALUE_OPTS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}


def positional(args, value_opts):
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            out.extend(args[i + 1:])
            break
        if a.startswith("-"):
            if a in value_opts:
                i += 1
        else:
            out.append(a)
        i += 1
    return out


def full_pathspec_option(a):
    """git takes a unique shortening of a long option (--pathspec-from=x): spell the pathspec options in full."""
    key, eq, value = a.partition("=")
    for full, unique in (("--pathspec-from-file", "--pathspec-fr"), ("--pathspec-file-nul", "--pathspec-fi")):
        if key.startswith(unique) and full.startswith(key):
            return full + eq + value
    return a


def long_option(a, names):
    """The option of `names` that a long option `a` (no value) spells or shortens (git takes --al for --all), or
    None. A shortening of more than one name counts as the first: git refuses it anyway, so the guard only
    checks more, never less."""
    if not a.startswith("--") or len(a) < 3 or "=" in a:
        return None
    return next((n for n in names if n.startswith(a)), None)


# git add's options that change which files go in. Its short options take no value, so a group (-Af, -fA) is
# read letter by letter.
ADD_FLAGS = {"--all": "-A", "--update": "-u", "--force": "-f", "--no-ignore-removal": "-A"}


def add_flags(args):
    flags = []
    for a in args:
        if a == "--":
            break
        if re.match(r"^-[A-Za-z]+$", a):
            flags += ["-" + ch for ch in a[1:] if ch in "Auf"]
        else:
            full = long_option(a, ADD_FLAGS)
            if full:
                flags.append(ADD_FLAGS[full])
    return list(dict.fromkeys(flags))


def pathspec_file(repo, args):
    """The --pathspec-from-file option of args (spelled in full) as (its words for git, the file's path), or
    ([], None). A list the guard can't read itself (standard input as - or /dev/stdin, or anything that is not
    a plain file) raises, so the caller asks: git would read it from the command's own input. So does a second
    --pathspec-from-file (git uses the last one given)."""
    found = None
    for i, a in enumerate(args):
        if a == "--":
            break
        if a.startswith("--pathspec-from-file="):
            value = a.split("=", 1)[1]
        elif a == "--pathspec-from-file" and i + 1 < len(args):
            value = args[i + 1]
        else:
            continue
        path = cfg.open_path(value, repo)
        if value == "-" or not os.path.isfile(path):
            raise RuntimeError("the file list comes from standard input or something that is not a plain file, "
                               "which the guard can't read")
        if found:
            raise RuntimeError("--pathspec-from-file is given more than once; give one list")
        found = ["--pathspec-from-file=" + path], path
    return found or ([], None)


def files_git_add(repo, args):
    args = [full_pathspec_option(a) for a in args]
    flags = add_flags(args)
    specs = positional(args, {"--chmod", "--pathspec-from-file"})
    # The list of paths in a file, and whether it is NUL-separated, go through to the dry run.
    flags += pathspec_file(repo, args)[0]
    if "--pathspec-file-nul" in args:
        flags.append("--pathspec-file-nul")
    # A dry run that fails raises, so the caller asks instead of guessing from the raw pathspecs.
    out = git(repo, "add", "--dry-run", *flags, "--", *specs).decode("utf-8", errors="replace")
    return [m.group(1) for m in re.finditer(r"^add '(.+)'$", out, re.M)]


MAX_LISTED_SPECS = 5000


def specs_from_file(path, nul):
    """The pathspecs in a --pathspec-from-file list: one per line, or NUL-separated with --pathspec-file-nul.
    A quoted line (git unquotes it) or a longer list raises, so the caller asks."""
    with open(path, "rb") as f:
        raw = f.read(4 * 1024 * 1024 + 1)
    items = [x.decode("utf-8", errors="replace") for x in (raw.split(b"\0") if nul else raw.splitlines())]
    items = [x for x in items if x]
    if len(raw) > 4 * 1024 * 1024 or len(items) > MAX_LISTED_SPECS:
        raise RuntimeError("the file list is too long for the guard to read")
    if not nul and any(x.startswith('"') for x in items):
        raise RuntimeError("the file list has a quoted name, which the guard doesn't read")
    return items


def files_git_commit(repo, args):
    args = [full_pathspec_option(a) for a in args]
    files = zsplit(git(repo, "diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z"))
    short = [a for a in args if re.match(r"^-[A-Za-z]+$", a) and a not in COMMIT_VALUE_OPTS]
    if "--all" in args or any("a" in a[1:] for a in short):
        files += zsplit(git(repo, "diff", "--name-only", "--diff-filter=ACMRT", "-z"))
    specs = positional(args, COMMIT_VALUE_OPTS | {"--pathspec-from-file"})
    # git commit --pathspec-from-file commits the working copies the list names, as pathspecs after -- do.
    _, listed = pathspec_file(repo, args)
    if listed:
        specs += specs_from_file(listed, "--pathspec-file-nul" in args)
    if specs:
        try:
            files += zsplit(git(repo, "diff", "HEAD", "--name-only", "--diff-filter=ACMRT", "-z", "--", *specs))
        except RuntimeError:
            # No HEAD yet (the first commit): every tracked file the pathspecs name goes in.
            files += zsplit(git(repo, "ls-files", "--full-name", "-z", "--", *specs))
    return sorted(set(files))


def revs_git_push(args):
    """(options, revs) for git log: the commits a push would send. Revs that look like options are refused
    by git log itself, because they come after --end-of-options."""
    if "--delete" in args or "-d" in args:
        return [], []
    opts, revs = [], []
    # git takes a unique shortening of a long option (--al, --bra, --mir, --ta, --fol).
    named = {long_option(a, ("--all", "--branches", "--mirror", "--tags", "--follow-tags"))
             for a in args[:args.index("--") if "--" in args else len(args)]}
    if named & {"--all", "--branches", "--mirror"}:
        opts.append("--branches")
    if named & {"--tags", "--follow-tags", "--mirror"}:
        opts.append("--tags")
    specs = positional(args, PUSH_VALUE_OPTS)[1:]
    i = 0
    while i < len(specs):
        spec = specs[i]
        if spec == "tag" and i + 1 < len(specs):       # git push origin tag v1.0
            revs.append("refs/tags/" + specs[i + 1])
            i += 2
            continue
        src = spec.lstrip("+").split(":", 1)[0]
        if src:
            revs.append(src)
        i += 1
    if not opts and not revs:
        revs = ["HEAD"]
    return opts, revs


def commits_git_push(repo, args):
    """(commit, path) for every file added or changed in a commit the push would send."""
    opts, revs = revs_git_push(args)
    return commits_sent(repo, opts, revs)


def commits_sent(repo, opts, revs, new_remote=False):
    """(commit, path) for every file added or changed in the commits of revs that a remote doesn't have yet: those
    no remote-tracking branch holds, or every one of them for a new, empty remote (gh repo create --push)."""
    if not opts and not revs:
        return []
    remote_tips = [] if new_remote else [
        line.strip() for line in git(repo, "for-each-ref", "--format=%(objectname)", "refs/remotes")
        .decode("utf-8", errors="replace").splitlines() if line.strip()]
    out = git(repo, "log", "--format=%x01%H", "--name-only", "--diff-filter=ACMRT", "-z", *opts,
              "--end-of-options", *revs, *("^" + t for t in remote_tips), "--").decode("utf-8", errors="replace")
    pairs, commit = [], None
    for item in out.replace("\n", "\0").split("\0"):
        item = item.strip()
        if not item:
            continue
        if item.startswith("\x01"):
            commit = item[1:]
        elif commit:
            pairs.append((commit, item))
    return pairs


def check_sent(repo, pairs, findings, names, reads):
    """Check the (commit, path) pairs a push sends: names, zips from the commit, and each text file's first lines."""
    seen = set()
    for commit, f in pairs:
        shown = f"{f} (in commit {commit[:9]})"
        if check_name(f, findings, names, shown):
            continue
        if f.lower().endswith(".zip"):
            check_git_zip(repo, f"{commit}:{f}", findings, names, shown, reads)
        elif f not in seen and wants_content(f) and take_read(reads):
            seen.add(f)
            check_head(git_blob_head(repo, f"{commit}:{f}"), findings, shown)


# --------------------------------------------------------------------------------------------- gh

# The options that take a value, per command: release's -d is --draft (no value), gist's -d is --desc (a value).
GH_RELEASE_VALUE_OPTS = {"-R", "--repo", "-t", "--title", "-n", "--notes", "-F", "--notes-file", "--target",
                         "--discussion-category", "--notes-start-tag"}
GH_GIST_VALUE_OPTS = {"-R", "--repo", "-d", "--desc", "-f", "--filename", "-a", "--add", "-r", "--remove"}
GH_REPO_VALUE_OPTS = {"-d", "--description", "-h", "--homepage", "-t", "--team", "-p", "--template", "-g",
                      "--gitignore", "-l", "--license", "-s", "--source", "-r", "--remote"}


def gh_value_opts(args):
    """The value options of the gh command in args, by its first word (gist, repo, else release)."""
    first = positional(args, {"-R", "--repo"})[:1]
    return {"gist": GH_GIST_VALUE_OPTS, "repo": GH_REPO_VALUE_OPTS}.get(first[0] if first else "",
                                                                        GH_RELEASE_VALUE_OPTS)


def gh_option_values(args, short, long):
    """Every value of one gh option, in each form gh takes: -s x, -sx, -s=x, --source x and --source=x."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        if a in (short, long):
            if i + 1 < len(args):
                out.append(args[i + 1])
            i += 2
            continue
        if a.startswith(long + "="):
            out.append(a[len(long) + 1:])
        elif a.startswith(short) and not a.startswith("--") and len(a) > 2:
            out.append(a[3:] if a[2] == "=" else a[2:])
        i += 1
    return out


def gh_flag(args, long):
    """True when a gh true-or-false option is on: --push, or --push=true (not --push=false)."""
    for a in args:
        if a == "--":
            break
        if a == long or (a.startswith(long + "=") and a.split("=", 1)[1].lower() not in ("false", "f", "0")):
            return True
    return False


def gh_subcommand(args):
    """gh's first two words, wherever -R/--repo and other options sit (gh -R o/r release create, gh release -R
    o/r create), with `new` read as `create` (gh accepts it as an alias for release, gist and repo)."""
    sub = positional(args, gh_value_opts(args))[:2]
    if len(sub) == 2 and sub[0] in ("release", "gist", "repo") and sub[1] == "new":
        sub[1] = "create"
    return tuple(sub)


def gh_files(sub, args):
    """The files a gh release or gist command would upload (args: gh's arguments, options anywhere)."""
    pos = positional(args, gh_value_opts(args))
    if sub[0] == "release":
        pos = pos[3:]          # "release", "create|upload" and the tag
        return [p.split("#", 1)[0] for p in pos if p != "-"]
    if sub == ("gist", "edit"):
        # "gist", "edit" and the gist; then the file whose text goes up, and --add's file (read when no file is
        # given, and its name in the gist either way)
        return [p for p in pos[3:] + gh_option_values(args, "-a", "--add") if p != "-"]
    return [p for p in pos[2:] if p != "-"]          # "gist", "create" (only a release file takes a #label)


def gist_reads_stdin(sub, args):
    """True when a gist's text comes from standard input, which the guard can't read: a - file, or gist create
    with no file at all."""
    if "-" in args:
        return True
    return sub == ("gist", "create") and not positional(args, gh_value_opts(args))[2:]


GLOB_CHARS = re.compile(r"[*?\[]")


def expand_files(name, here):
    """A file argument as the shell would expand it: a path, or every match of a wildcard (the name itself when
    nothing matches, as Bash does)."""
    import glob
    # here is escaped, so a [ ] in the folder's own name isn't read as a wildcard
    found = sorted(glob.glob(cfg.open_path(name, glob.escape(here)))) if GLOB_CHARS.search(name) else []
    top = os.path.join(here, "")
    return [(m, m[len(top):] if m.startswith(top) else m) for m in found] or [(cfg.open_path(name, here), name)]


# What a name must have for the "can't find this file" question: an extension, a folder, a variable or a wildcard. A
# loose word of a --notes text with quotes in it has none.
LOOKS_LIKE_A_FILE = re.compile(r"\.\w|[/$*?\[]")


# --------------------------------------------------------------------------------------------- main

def git_global(args, here):
    """Split git's global options from the subcommand; returns (the folder git runs in, subcommand, rest)."""
    repo, i = here, 0
    while i < len(args):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            repo = cfg.open_path(args[i + 1], repo)
            i += 2
        elif a in ("-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--attr-source") \
                and i + 1 < len(args):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            return repo, a, args[i + 1:]
    return repo, "", []


GIT_UPLOADS = ("add", "commit", "push")
GH_UPLOADS = (("release", "create"), ("release", "upload"), ("gist", "create"), ("gist", "edit"))
# What may stand before a command in its part: brackets, a block comment, an assignment ($x = or x=$( ), a keyword, or
# a program that runs the rest, with its options. Lower case only, so a here-document's "If git push fails" is text.
LEAD = re.compile(r"(?:\s+|[({})!&]|<#.*?#>|\$[\w:]+\s*\+?=|(?:[A-Za-z_]\w*=)?\"?\$\(|(?:if|then|else|elif|do|while|until)"
                  r"(?=[\s(])|(?:env|time|command|exec|nohup|sudo|xargs|timeout|nice|winpty)(?=\s)"
                  r"(?:\s+(?:-\S+|\d+\w*|\w+=\S*))*)*", re.S)
QUOTED_OR_BRACE = re.compile(r"\"[^\"]*\"|'[^']*'|\{")
# Programs that take a command as text, and the option it follows (bash -lc, pwsh -Command, cmd /c, wsl --; -Exec is
# PowerShell's -ExecutionPolicy).
SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd", "wsl", "eval", "iex", "invoke-expression"}
SHELL_COMMAND = re.compile(r"(?!-exec)-[a-z]*c|-command|//?c|--", re.I)
SETS_GIT_DIR = re.compile(r"(?:export\s+|\$env:)?(?:\w+=\S*\s+)*(?:GIT_DIR|GIT_WORK_TREE)\s*=", re.I)
USE_PLAIN = "run it as a plain command of its own, with git -C <folder> for another folder"
LOST = ("a cd in brackets or behind a keyword picks its folder, which the guard doesn't follow; put a plain cd before it, "
        "without the brackets")


def plain_command(part):
    """(program, its arguments) without redirections, comments and the brackets at the end that close a group
    opened earlier: `git push)` in (npm test && git push)."""
    ws = argument_words(part)
    while ws and (ws[-1] == '"' or any(ws[-1].endswith(c) and ws[-1].count(c) > ws[-1].count(o)
                                       for o, c in ("()", "{}"))):
        ws[-1:] = [ws[-1][:-1]] if len(ws[-1]) > 1 else []
    return program_and_args(ws)


def inner_commands(part):
    """(program, its arguments) for what a part runs behind LEAD, and after each { outside quotes."""
    starts = [0] + [m.end() for m in QUOTED_OR_BRACE.finditer(part) if m.group() == "{"]
    return [plain_command(part[LEAD.match(part, i).end():]) for i in starts]


def hides_upload(part):
    """True when a part that isn't a plain git or gh command runs one that uploads: (git push), then git commit,
    bash -c 'git push'. Text that only mentions one (echo, a search, a here-document's line) is not a command."""
    for name, args in inner_commands(part):
        if name == "git" and git_global(args, "")[1].rstrip(")}\"") in GIT_UPLOADS:
            return True
        if name == "gh" and (gh_subcommand(args) in GH_UPLOADS
                             or gh_subcommand(args) == ("repo", "create") and gh_flag(args, "--push")):
            return True
        if name in SHELLS:
            at = next((i + 1 for i, a in enumerate(args) if SHELL_COMMAND.fullmatch(a)), 0)
            if any(hides_upload(p) for p in split_command(" ".join(args[at:]))[0]):
                return True
    return False


def alias_text(repo, options, sub):
    """What a git alias stands for (-c alias.x=... among git's own options, else the git config), or ""."""
    key = f"alias.{sub}="
    given = [o[len(key):] for o in options if o.lower().startswith(key.lower())]
    if given:
        return given[-1]
    try:
        return git(repo, "config", "--get", key[:-1]).decode("utf-8", errors="replace")
    except RuntimeError:   # no such alias
        return ""


UNLISTED = "the guard could not list the files it would send"
MISSING = "the guard can't find this file"


def check_command(command, cwd, settings, findings, tool=""):
    """Check the command as written, then as the shell will read it (guard_game.shell_view); one list of findings.
    PowerShell's curly quotes are straightened for both (guard_game.ps_quotes)."""
    command = ps_quotes(command, tool)
    _GIT["path"] = cfg.safe_which(["git"], cwd, batch=False)
    names = PapyrusNames(settings, cwd)   # one lookup cache for both passes
    _check_command_once(command, cwd, findings, names)
    view = shell_view(command, tool)
    if view != command:
        as_written = len(findings.asked)
        _check_command_once(view, cwd, findings, names)
        # The command runs as the shell reads it: when that view could be listed, or its files found, a failure of
        # the words as written (my\ dir split in two) is not a reason to ask.
        earlier, later = findings.asked[:as_written], findings.asked[as_written:]
        for why in (UNLISTED, MISSING):
            if not any(why in a for a in later):
                earlier = [a for a in earlier if why not in a]
        findings.asked[:] = earlier + later
    names.ask_about_unchecked(findings)
    if names.missing_used:
        findings.notes.append("sf-papyrus-ref was not found, so .psc files were checked by folder only")
    for lst in (findings.refused, findings.asked, findings.notes):
        lst[:] = list(dict.fromkeys(lst))


def _check_command_once(command, cwd, findings, names):
    reads, disk_reads = [0, 0], [0, 0]   # [files read, files left unread] (take_read)
    if "comment-quote" in split_command(command)[1]:
        findings.add("ask", "a # comment", "it has an unpaired quote (an apostrophe such as mod's), so the guard "
                     "can't tell where the next line starts; take the quote out of the comment")
    # GIT_DIR was set; how many brackets are open; and how many were at a cd the guard didn't follow, as in
    # (cd x && git push), until its bracket closes.
    git_dir_set, depth, lost_at = False, 0, None
    for part, here in parts_with_cwd(command, cwd):
        name, raw_args = program_and_args(words(part))
        _, args = plain_command(part)
        git_dir_set = git_dir_set or bool(SETS_GIT_DIR.match(part))
        unquoted = re.sub(r"\"[^\"]*\"|'[^']*'", "", part)
        depth += unquoted.count("(") - unquoted.count(")")
        lost = lost_at is not None
        if lost and depth < lost_at:
            lost_at = None
        if name == "git":
            repo, sub, rest = git_global(args, here)
            options = args[:len(args) - len(rest) - 1]
            try:
                if sub in GIT_UPLOADS and (lost or git_dir_set or any(
                        o.split("=", 1)[0] in ("--git-dir", "--work-tree") for o in options)):
                    raise RuntimeError("the command picks the repo in a way the guard doesn't follow; " + USE_PLAIN)
                if sub not in GIT_UPLOADS and RELEVANT.search(part) and RELEVANT.search(
                        "git " + alias_text(repo, options, sub)):
                    findings.add("ask", f"git {sub}", "an alias for a command that adds, commits or pushes, which the "
                                 "guard doesn't check; write the command out")
                if sub in ("add", "commit"):
                    # The guard starts git itself, so /c/... and $PWD/... need the change the shell would make.
                    rest = [cfg.open_path(a, here) if a.startswith(("/", "$")) else a for a in rest]
                    # Git lists files relative to the top folder, wherever in the repo the command runs.
                    top = git(repo, "rev-parse", "--show-toplevel").decode("utf-8", errors="replace").strip()
                    top = top or repo
                if sub == "add":
                    for f in files_git_add(repo, rest):
                        check_local_file(os.path.join(top, f), findings, names, f, reads)
                elif sub == "commit":
                    for f in files_git_commit(repo, rest):
                        if check_name(f, findings, names):
                            continue
                        if f.lower().endswith(".zip"):
                            # The staged copy goes in, or the working copy with -a or a pathspec: check both.
                            check_git_zip(repo, ":" + f, findings, names, f, reads)
                            on_disk = os.path.join(top, f)
                            if os.path.isfile(on_disk):
                                check_zip(on_disk, findings, names, f + " (working copy)", reads)
                        elif wants_content(f) and take_read(reads):
                            check_head(git_blob_head(repo, ":" + f), findings, f)
                            # With -a or a pathspec the working copy goes in, not the staged one: read both.
                            # The working copy has its own budget, so it never crowds out the staged copies.
                            on_disk = os.path.join(top, f)
                            if os.path.isfile(on_disk) and take_read(disk_reads):
                                try:
                                    with open(on_disk, "rb") as fh:
                                        check_head(fh.read(HEAD_BYTES), findings, f + " (working copy)")
                                except OSError:
                                    pass
                elif sub == "push":
                    check_sent(repo, commits_git_push(repo, rest), findings, names, reads)
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                # Fail closed: files that can't be listed can't be checked, so the user decides.
                findings.add("ask", f"git {sub}", f"{UNLISTED} ({e}), so "
                             "nothing was checked")
        elif name == "gh" and gh_subcommand(args) in GH_UPLOADS:
            sub = gh_subcommand(args)
            if lost:
                findings.add("ask", "gh " + " ".join(sub), LOST)
            if sub[0] == "gist" and gist_reads_stdin(sub, raw_args):
                findings.add("ask", "gh gist", "its text comes from standard input, which the guard can't read; "
                             "name the file instead")
            files = gh_files(sub, args)
            must_exist = set() if lost else {f for f in files if LOOKS_LIKE_A_FILE.search(f) and "\n" not in f}
            for f in dict.fromkeys(files + gh_files(sub, raw_args)):
                matches = expand_files(f, here)
                if len(matches) > MAX_MATCHES:
                    findings.add("ask", f, f"the guard checks at most {MAX_MATCHES} files per wildcard, so "
                                 f"{len(matches) - MAX_MATCHES} of its {len(matches)} were not checked")
                for path, shown in matches[:MAX_MATCHES]:
                    check_local_file(path, findings, names, shown, reads)
                    if f in must_exist and not os.path.isfile(path):
                        findings.add("ask", shown, f"{MISSING}, so it was not checked; if this same command makes "
                                     "it, run the upload as a command of its own")
        elif name == "gh" and gh_subcommand(args) == ("repo", "create") and gh_flag(args, "--push"):
            # gh makes the repo, then sends the --source folder's HEAD and every commit before it
            sources = gh_option_values(args, "-s", "--source")
            if not sources:
                continue   # gh refuses --push without --source
            if lost:
                findings.add("ask", "gh repo create --push", LOST)
            repo = cfg.open_path(sources[-1], here)
            try:
                check_sent(repo, commits_sent(repo, [], ["HEAD"], new_remote=True), findings, names, reads)
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                findings.add("ask", "gh repo create --push", f"{UNLISTED} ({e}), so nothing was checked")
        elif name != "gh":
            if hides_upload(part):
                findings.add("ask", "a git or gh command inside another command", "the guard doesn't check it there; "
                             + USE_PLAIN)
            elif (lost_at is None and name not in CD_COMMANDS and not part.rstrip('"').endswith(")")
                  and any(n in CD_COMMANDS for n, _ in inner_commands(part))):
                lost_at = depth
    if reads[1] or disk_reads[1]:   # only when a file was in fact left unread
        findings.notes.append(f"the guard reads the first lines of at most {MAX_CONTENT_READS} text files per "
                              "command; any more were checked by name only")


RELEVANT = re.compile(r"\bgit\b[^;&|\n]*\b(add|commit|push)\b|\bgh\b[^;&|\n]*\b(release|gist|repo)\b", re.I)


def main():
    cfg.use_utf8_stderr()
    try:
        data = cfg.read_hook_input()
        tool, _, cwd, command = cfg.hook_call(data, ("Bash", "PowerShell"))
        if not RELEVANT.search(command) and not RELEVANT.search(shell_view(command, tool)):
            sys.exit(0)
        settings, sources, problems = cfg.load_settings(cwd)
        cfg.log("game-code guard", f"cwd={cwd} command={command!r} papyrus_ref from {sources.get('papyrus_ref')}"
                + (f" problems={problems}" if problems else ""))
        findings = Findings()
        findings.notes.extend(problems)
        check_command(command, cwd, settings, findings, tool)
        cfg.log("game-code guard", f"refused={findings.refused} asked={findings.asked} notes={findings.notes}")
    except SystemExit:
        raise
    except Exception as e:  # fail closed
        cfg.log("game-code guard", f"error {type(e).__name__}: {e}; refused")
        sys.stderr.write("starfield-agent game-code guard: could not check this command "
                         f"({cfg.one_line(f'{type(e).__name__}: {e}')}), so it was refused. Please report it at "
                         "https://github.com/taosecurity/starfield-agent/issues.\n")
        sys.exit(2)

    # File names and notes come from the project: print each on one line, controls escaped.
    note_text = "; ".join(cfg.one_line(n) for n in findings.notes)
    notes = "\nNotes: " + note_text if note_text else ""
    findings.refused = [cfg.one_line(r) for r in findings.refused]
    findings.asked = [cfg.one_line(r) for r in findings.asked]
    if findings.refused:
        sys.stderr.write("starfield-agent game-code guard: refused, because this would share Bethesda's files "
                         "or code:\n- " + "\n- ".join(findings.refused[:20])
                         + ("\n- ..." if len(findings.refused) > 20 else "")
                         + "\nTake these out (git rm --cached, .gitignore, or leave them out of the release), "
                         "then try again. Never bypass this check." + notes + "\n")
        sys.exit(2)
    if findings.asked:
        reason = ("starfield-agent game-code guard: please confirm. These files may hold decompiled game code or "
                  "could not be checked, and game code must never be shared:\n- " + "\n- ".join(findings.asked[:20])
                  + ("\n- ..." if len(findings.asked) > 20 else "") + "\nAllow only if you wrote them yourself." + notes)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": reason}}))
        sys.exit(0)
    if note_text:   # no decision: the command goes through the normal permissions, and the user sees the notes
        print(json.dumps({"systemMessage": "starfield-agent game-code guard: " + note_text}))
    sys.exit(0)


if __name__ == "__main__":
    main()
