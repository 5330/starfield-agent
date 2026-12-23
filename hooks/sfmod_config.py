"""Shared settings and path helpers for the starfield-agent hooks (DESIGN.md section 6).

Each key is read from the first place that has it:

1. Environment variables: SFMOD_GAME_DIR, SFMOD_SAVES_DIR, SFMOD_EXTRA_GUARDED (paths separated by ';'),
   SF_PAPYRUS_REF. Then the plugin's own options (Claude Code exports them to hooks as
   CLAUDE_PLUGIN_OPTION_GAME_DIR, CLAUDE_PLUGIN_OPTION_SAVES_DIR, CLAUDE_PLUGIN_OPTION_PAPYRUS_REF).
2. The project's .claude/starfield-agent.json (the project is CLAUDE_PROJECT_DIR, else the hook's cwd). It is
   never trusted for papyrus_ref, which names a program to run (a downloaded project could ship its own file).
3. The user's starfield-agent.json: %APPDATA%\\starfield-agent\\ on Windows, ~/.config/starfield-agent/ elsewhere
   (SFMOD_USER_CONFIG names another file, which the tests use).
   Until 0.2.0 the plugin was called starfield-modding: the old starfield-modding.json next to each new file is
   read too, after both new files and with the same rules. Its guarded folders add up with all the others (so a
   folder is unguarded only by removing it from the old file too), and its other values count only where neither
   new file sets them.
4. Detection: the guarded folders below match any Steam library, Game Pass install, OneDrive Documents and Proton
   prefix by their shape, so no install has to be found first.

Keys: game_dir, saves_dir, extra_guarded (list), papyrus_ref, mod_manager ({"kind", "path"}).
The folder keys (game_dir, saves_dir, extra_guarded) are guarded from every layer together, so no layer can take a
folder away that another guards. Empty values and unfilled ${user_config...} placeholders count as not set.
A damaged settings file may name such folders too, so the Data guard lets only reading through until it is fixed
(settings["damaged"]).
SFMOD_HOOK_LOG names a file that both guards append their reads and decisions to (troubleshooting; off by default).
Standard library only.
"""

import json
import ntpath
import os
import posixpath
import re
import unicodedata
import sys

KEYS = ("game_dir", "saves_dir", "extra_guarded", "papyrus_ref", "mod_manager")

ENV_KEYS = {
    "game_dir": ("SFMOD_GAME_DIR", "CLAUDE_PLUGIN_OPTION_GAME_DIR"),
    "saves_dir": ("SFMOD_SAVES_DIR", "CLAUDE_PLUGIN_OPTION_SAVES_DIR"),
    "extra_guarded": ("SFMOD_EXTRA_GUARDED", "CLAUDE_PLUGIN_OPTION_EXTRA_GUARDED"),
    "papyrus_ref": ("SF_PAPYRUS_REF", "CLAUDE_PLUGIN_OPTION_PAPYRUS_REF"),
}

# Guarded by shape, wherever the install is. Each entry is (label, regex on a normalized path).
# Normalized paths are lower case with forward slashes (see norm_path).
# The end test (?![\w.-]) also works inside a whole command line, where a quote or a space follows the path.
_END = r"(?![\w.-])"
GUARDED_SHAPES = [
    ("the game's Data folder (Steam)", re.compile(r"/steamapps/common/starfield/data" + _END)),
    ("the game's Data folder (Game Pass)", re.compile(r"/xboxgames/starfield/content/data" + _END)),
    ("the Starfield saves folder", re.compile(r"/my games/starfield/saves" + _END)),
    ("the Data folder in Documents (downloaded Creations)", re.compile(r"/my games/starfield/data" + _END)),
    ("the Game Pass save container", re.compile(r"/packages/bethesdasoftworks\.projectgold_")),
    ("the game's Plugins.txt", re.compile(r"/appdata/local/starfield/plugins\.txt" + _END)),
    ("the game's ContentCatalog.txt", re.compile(r"/appdata/local/starfield/contentcatalog\.txt" + _END)),
]


NAME = "starfield-agent"
OLD_NAME = "starfield-modding"   # the plugin's name before 0.2.0; its settings files are still read


def _user_config_paths():
    """The user's settings files, new name first: [starfield-agent.json, the 0.1.0 starfield-modding.json].
    SFMOD_USER_CONFIG replaces both (the tests use it)."""
    override = os.environ.get("SFMOD_USER_CONFIG")
    if override:
        return [override]
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.path.join(os.path.expanduser("~"), ".config")
    return [os.path.join(base, NAME, NAME + ".json"), os.path.join(base, OLD_NAME, OLD_NAME + ".json")]


def project_config_paths(cwd=None):
    """The project's settings files, new name first: [.claude/starfield-agent.json, .claude/starfield-modding.json]."""
    folder = os.path.join(project_dir(cwd), ".claude")
    return [os.path.join(folder, NAME + ".json"), os.path.join(folder, OLD_NAME + ".json")]


def _read_json(path, problems):
    twice = []

    def as_dict(pairs):   # called for each object, the whole file's last; json alone keeps only a key's last value
        names = [name for name, _ in pairs]
        twice[:] = [key for key in GUARD_KEYS if names.count(key) > 1]
        return dict(pairs)

    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f, object_pairs_hook=as_dict)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as e:
        where = ""
        if isinstance(e, json.JSONDecodeError):
            where = f" at line {e.lineno} column {e.colno}"
        elif isinstance(e, OSError) and e.strerror:
            where = f" ({e.strerror})"
        problems.append(one_line(f"could not read settings file {path}: {type(e).__name__}{where}"))
        return {}
    if not isinstance(data, dict):
        problems.append(f"settings file {path} is not a JSON object; ignored")
        return {}
    for key in twice:
        problems.append(one_line(f"{key} is in settings file {path} more than once, and only the last one would count; "
                                 "keep one (extra_guarded can list several folders)"))
    return data


def project_dir(cwd=None):
    return os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()


# Keys that name a program to run. A cloned project could ship its own settings file, so these are read only from
# the environment, the plugin's options and the user's own file, never from the project's file.
UNTRUSTED_IN_PROJECT = ("papyrus_ref",)
# Keys that add guarded folders. Every layer's values are guarded together (settings["guard_paths"]), so a project
# file can add folders but never take away a folder the user's file or the environment guards.
GUARD_KEYS = ("game_dir", "saves_dir", "extra_guarded")


def is_unset(value):
    """Empty values and unfilled placeholders such as ${user_config.papyrus_ref} count as not set."""
    if value is None:
        return True
    if isinstance(value, str):
        v = value.strip()
        return not v or v.startswith("${user_config.")
    return value in ([], {})


def load_settings(cwd=None):
    """Return (settings, sources, problems). sources maps each key to where its value came from.
    settings["guard_paths"] lists (key, path) from every layer, for guarded_roots. settings["damaged"] lists
    (path, problem) for each settings file whose guarded folders could not all be read."""
    problems, damaged = [], []
    # Order: the project's new file, the user's new file, then the 0.1.0 files (project, user). Every file is read,
    # so the old files' guarded folders still add up, and an old file's other values count only where neither new
    # file sets them.
    project_new, project_old = project_config_paths(cwd)
    user_paths = _user_config_paths()
    ordered = [("project file ", project_new), ("user file ", user_paths[0]), ("project file ", project_old)]
    ordered += [("user file ", p) for p in user_paths[1:]]
    project_labels = set()
    layers = []
    for kind, path in ordered:
        label = kind + path
        if kind == "project file ":
            project_labels.add(label)
        known = len(problems)
        data = _read_json(path, problems)
        for key in GUARD_KEYS:
            value = data.get(key)
            many = key == "extra_guarded"
            items = value if many and isinstance(value, list) else [value]
            if not all(isinstance(v, str) or is_unset(v) for v in items):
                problems.append(one_line(f"{key} in settings file {path} must be a folder path in quotes"
                                         + (", or a list of them" if many else "")))
        damaged += [(path, problem) for problem in problems[known:]]
        layers.append((label, data))
    for label, data in layers:
        if label in project_labels:
            for key in UNTRUSTED_IN_PROJECT:
                if not is_unset(data.get(key)):
                    problems.append(f"ignored {key} in {label[len('project file '):]}: it names a program to run, so "
                                    "it is read only from your own settings file, the plugin options or an "
                                    "environment variable")
    settings, sources, guard_paths = {}, {}, []

    def as_list(key, value):
        if key == "extra_guarded":
            items = value.split(";") if isinstance(value, str) else value if isinstance(value, list) else []
            return [p for p in items if isinstance(p, str) and not is_unset(p)]
        return [value] if isinstance(value, str) and not is_unset(value) else []

    for key in KEYS:
        found = []
        for env_name in ENV_KEYS.get(key, ()):
            value = os.environ.get(env_name, "")
            if not is_unset(value):
                found.append(("environment variable " + env_name, value.strip()))
        for label, data in layers:
            if label in project_labels and key in UNTRUSTED_IN_PROJECT:
                continue
            value = data.get(key)
            if not is_unset(value):
                found.append((label, value))
        if not found:
            continue
        label, value = found[0]
        settings[key] = as_list(key, value) if key == "extra_guarded" else value
        sources[key] = label
        if key in GUARD_KEYS:
            for where, v in found:
                for path in as_list(key, v):
                    guard_paths.append((key, path))
                    unfilled = _UNFILLED.search(expand(path, cwd))
                    if unfilled:   # a note, not damage: the file was read, and it says which folder it means
                        problems.append(one_line(f"{key} in {where} holds a variable that isn't filled in "
                                                 f"({unfilled.group(0)}), so that folder isn't guarded"))
    settings["guard_paths"] = guard_paths
    settings["damaged"] = damaged
    return settings, sources, problems


def safe_which(names, cwd=None, batch=True):
    """Find a program on PATH like shutil.which, but never in the current folder (Windows' shutil.which looks
    there first), in a relative PATH entry or inside the project, so a cloned repo can't plant one. A session started
    in the home folder (or above it) blocks only that folder itself, so per-user installs under home stay usable.
    batch=False skips .cmd and .bat files: cmd.exe runs those, and it reads an & in an argument (a file name from a
    cloned repo) as the start of a second command."""
    blocked = [p for p in (cwd, os.getcwd(), os.environ.get("CLAUDE_PROJECT_DIR")) if p]
    blocked = [os.path.normcase(os.path.abspath(p)).rstrip("\\/") for p in blocked]
    home = os.path.normcase(os.path.abspath(os.path.expanduser("~"))).rstrip("\\/")
    whole = [b for b in blocked if not (home == b or home.startswith(b + os.sep))]
    exts = [""]
    if os.name == "nt":
        exts = [""] + [e for e in (os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD").split(";")
                       if e and (batch or e.lower() not in (".bat", ".cmd"))]
    for folder in (os.environ.get("PATH") or "").split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder or not os.path.isabs(folder):
            continue
        normal = os.path.normcase(os.path.abspath(folder)).rstrip("\\/")
        if normal in blocked or any(normal.startswith(b + os.sep) for b in whole):
            continue
        for name in names:
            for ext in exts:
                candidate = os.path.join(folder, name + ext)
                if os.path.isfile(candidate) and (os.name == "nt" or os.access(candidate, os.X_OK)
                                                  or candidate.endswith(".py")):
                    return candidate
    return None


def log(event, detail):
    """Append one line to the troubleshooting log named by SFMOD_HOOK_LOG (off when unset)."""
    path = os.environ.get("SFMOD_HOOK_LOG", "").strip()
    if not path:
        return
    try:
        import datetime
        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{stamp} {event}: {detail}\n")
    except OSError:
        pass


_PS_ENV = re.compile(r"\$env:([A-Za-z_][A-Za-z0-9_]*)", re.I)
_BRACED_ENV = re.compile(r"\$\{(?:env:)?([^{}]+)\}", re.I)   # any name: ${ProgramFiles(x86)}, ${env:LOCALAPPDATA}
_PLAIN_ENV = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_PWD = re.compile(r"\$PWD(?!\w)|\$\{PWD\}", re.I)
# What expand leaves of a variable that isn't set. A plain $NAME counts only at the start: C:\$Recycle.Bin is a folder.
_UNFILLED = re.compile(r"\$\{(?:env:)?\w+\}|%\w+%|\$env:\w+|^\$\w+", re.I)


def expand(text, here=None):
    """Expand ~, %VAR%, $VAR, ${VAR} and PowerShell's $env:VAR and ${env:VAR}. `here` is the folder the command runs
    in at that point (after any cd), which is what $PWD means there; the hook's own PWD variable is the session's
    folder."""
    if here:
        text = _PWD.sub(lambda m: here, text)
    text = _PS_ENV.sub(lambda m: os.environ.get(m.group(1), m.group(0)), text)
    text = _BRACED_ENV.sub(lambda m: os.environ.get(m.group(1), m.group(0)), text)
    if os.name == "nt":
        # ntpath.expandvars leaves out text between two single quotes and all text after a lone % (date +%F), but the
        # shell that runs the command fills the variables in there too. So the lines after it fill in the rest. Only a
        # set variable's name counts between two % signs, so the lone one never pairs up with the next variable's.
        text = ntpath.expandvars(text)
        text = _PLAIN_ENV.sub(lambda m: os.environ.get(m.group(1), m.group(0)), text)
        if "%" in text:
            names = "|".join(map(re.escape, os.environ))
            text = re.sub(f"%({names})%", lambda m: os.environ.get(m.group(1), m.group(0)), text, flags=re.I)
    else:
        text = posixpath.expandvars(text)
    if text.startswith("~"):
        text = os.path.expanduser(text)
    return text


def papyrus_ref_path(value):
    """(path, None) for a papyrus_ref value once its variables are filled in, or (None, a note) when that isn't a
    full path. Such a path would be read from the working folder, where a cloned project could plant a program."""
    path = expand(value.strip().strip("'\""))
    # On Windows a drive's or a network folder's path; C:tools and \tools still depend on the current folder or drive.
    if re.match(r"[A-Za-z]:[\\/]|[\\/]{2}" if os.name == "nt" else "/", path):
        return path, None
    example = r"C:\Tools\sf-papyrus-ref" if os.name == "nt" else "/opt/sf-papyrus-ref"
    return None, one_line(f"the papyrus_ref setting was ignored, because it isn't a full path such as {example}: "
                          + path)


def papyrus_script(path):
    """The sf_papyrus_ref.py that a papyrus_ref path names: the file itself, or the one in that folder."""
    if path.lower().endswith(".py") and os.path.isfile(path):
        return path
    return os.path.join(path, "sf_papyrus_ref.py")


def drive_path(path):
    """A Git Bash (/c/...) or WSL (/mnt/c/...) drive path as C:/...; any other path as it is."""
    m = re.match(r"^/mnt/([a-zA-Z])(/|$)(.*)", path) or re.match(r"^/([a-zA-Z])(/|$)(.*)", path)
    return f"{m.group(1)}:/{m.group(3)}" if m else path


def open_path(name, here):
    """A path from a command as the guard itself can open it: expanded, a Git Bash or WSL drive path turned into
    C:/... on Windows (elsewhere /mnt/c is a real folder), Git Bash's /tmp into the Windows temp folder, and joined to
    `here`, the folder the command runs in."""
    path = expand(name, here)
    if os.name == "nt":
        path = drive_path(path)
        if re.match(r"^/tmp(/|$)", path) and os.environ.get("TEMP"):
            path = os.environ["TEMP"] + path[4:]
    return path if os.path.isabs(path) or re.match(r"^[A-Za-z]:", path) else os.path.join(here, path)


def norm_path(path, cwd=None, resolve=True):
    """Normalize a path for comparison: env vars expanded, Git Bash and WSL drive forms turned into C:,
    made absolute against cwd, links and Windows short (8.3) names resolved in the part of the path that exists
    (unless resolve is False), then '..' folded, forward slashes, lower case."""
    p = drive_path(expand(path.strip().strip("'\""), cwd))
    if not p:
        return ""
    is_abs = bool(re.match(r"^[a-zA-Z]:[\\/]", p)) or p.startswith(("/", "\\"))
    if not is_abs and cwd:
        p = os.path.join(cwd, p)
    # realpath also runs on a file that doesn't exist yet: it resolves the folders above it that do exist, so a new
    # file named through a link or a short name (STARFI~1) is compared in the same long form as the guarded folder.
    native_abs = bool(os.path.splitdrive(p)[0]) if os.name == "nt" else p.startswith("/")
    try:
        if resolve and (native_abs or os.path.exists(p)):
            p = os.path.realpath(p)
    except (OSError, ValueError):
        pass
    p = p.replace("\\", "/")
    if p.startswith("//?/"):
        p = p[4:]
    # normpath folds '..' and repeated slashes, and keeps a UNC path's leading '//'.
    return posixpath.normpath(p).lower()


def guarded_roots(settings, cwd=None):
    """Folders and files guarded because the settings name them: list of (label, normalized path)."""
    roots = []
    if "guard_paths" in settings:
        pairs = settings["guard_paths"]
    else:
        pairs = [(k, settings.get(k)) for k in ("game_dir", "saves_dir")]
        pairs += [("extra_guarded", p) for p in settings.get("extra_guarded") or []]
    for key, path in pairs:
        if not isinstance(path, str) or is_unset(path):
            continue
        label = "a folder in the extra_guarded setting"
        if key == "game_dir":
            label, path = "the game's Data folder (game_dir setting)", os.path.join(path, "Data")
        elif key == "saves_dir":
            label = "the saves folder (saves_dir setting)"
        # as written too: a command's text may name the link that the setting names, and text can't be resolved
        roots += [(label, root) for root in norm_forms(path, cwd)]
    seen, out = set(), []
    for label, root in roots:
        if root and root not in seen:
            seen.add(root)
            out.append((label, root))
    return out


def guarded_reason(normalized, roots):
    """Return a label when a normalized path is inside a guarded folder or is a guarded file, else None."""
    if not normalized:
        return None
    for label, rx in GUARDED_SHAPES:
        if rx.search(normalized):
            return label
    for label, root in roots:
        if normalized == root or normalized.startswith(root.rstrip("/") + "/"):
            return label
    return None


# What may stand right before a path in a command's text: anything that can't be a part of the same path (x="/d/..",
# host:/d/..), a short option with the path attached (-o/d/..), or Bash's default for a variable (${DEST:-/d/..}).
PATH_STARTS = r"(?:^|[^\w.~)}*\]/-]|(?<![\w.-])-\w+|\$\{\w+:?-)"


def text_names_root(flat, root):
    """True when a command's text holds a folder that a setting guards. `flat` is the text in lower case, with single
    forward slashes and no quotes. The root is stored as d:/... or //server/share/..., but Git Bash writes /d/..., WSL
    writes /mnt/d/..., flat has one slash where a network path has two, and ~ is filled in only at a text's start."""
    root = root.replace("'", "")
    if root in flat:
        return True
    ways = []
    if re.match(r"[a-z]:", root):   # a whole drive (d:) needs its slash: cmd /d is an option
        ways.append("(?:/mnt)?/" + root[0] + (re.escape(root[2:]) + _END if root[2:] else "/"))
    elif root.startswith("//"):
        ways.append(re.escape(root[1:]) + _END)
    for home in {h.rstrip("/").replace("'", "") for h in norm_forms("~")}:
        if root.startswith(home + "/"):
            ways.append("~" + re.escape(root[len(home):]) + _END)
    return any(re.search(PATH_STARTS + way, flat) for way in ways)


def norm_forms(path, cwd=None):
    """A path's two normalized forms: links and short names resolved, and as written. A guard checks both: the
    resolved form catches a link into a guarded folder, the written form a guarded shape whose folder is a link
    to another drive (a Steam library moved with a junction)."""
    return [norm_path(path, cwd), norm_path(path, cwd, resolve=False)]


def path_reason(path, cwd, roots):
    """guarded_reason for either normalized form of a path."""
    return next((r for r in (guarded_reason(n, roots) for n in norm_forms(path, cwd)) if r), None)


def read_hook_input():
    """The hook's JSON object from stdin. Empty, damaged or wrongly shaped input raises, so the guard refuses."""
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    if not raw.strip():
        raise ValueError("hook input is empty")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("hook input is not a JSON object")
    return data


def hook_call(data, tools, file_tools=()):
    """Check the shape of a hook call and return (tool name, tool_input, cwd, text). Anything damaged raises
    ValueError, so a guard that can't read the call refuses it instead of letting it through. `text` is the command of
    a shell tool, else the file path of a file tool. A cwd that is missing or null is fine (the guard uses its own)."""
    tool = data.get("tool_name")
    if not isinstance(tool, str) or tool not in tools:
        raise ValueError("hook input has no usable tool_name")
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        raise ValueError("hook input has no tool_input object")
    if tool in file_tools:
        text = tool_input.get("file_path")
        if text is None:
            text = tool_input.get("notebook_path")
    else:
        text = tool_input.get("command")
    if not isinstance(text, str):
        raise ValueError("hook input names no command or file path")
    cwd = data.get("cwd")
    if cwd is not None and not isinstance(cwd, str):
        raise ValueError("hook input has a cwd that is not text")
    return tool, tool_input, cwd or os.getcwd(), text


def one_line(text, limit=400):
    """Text from a command or a path, safe to print on one line: control, format and line-break characters become
    \\uXXXX (a newline as \\n), and a long text is cut with ... so one name can't flood or fake a line."""
    out, size = [], 0
    for ch in str(text):
        if ch == "\n":
            piece = "\\n"
        elif ch == "\r":
            piece = "\\r"
        elif ch == "\t":
            piece = "\\t"
        elif unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp"):
            n = ord(ch)
            piece = f"\\u{n:04x}" if n < 0x10000 else f"\\U{n:08x}"
        else:
            piece = ch
        if size + len(piece) > limit:
            return "".join(out) + "..."
        out.append(piece)
        size += len(piece)
    return "".join(out)


def use_utf8_stderr():
    """Print messages as UTF-8 whatever the console's code page is, so accents and other scripts in a name arrive
    as written (a pipe on Windows would otherwise use the ANSI code page and turn them into ? or \\u escapes)."""
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
