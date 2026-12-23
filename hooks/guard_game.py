"""starfield-agent guard: keep the agent from changing the game's Data folder, the saves and Plugins.txt.

A Claude Code PreToolUse hook (DESIGN.md section 4.1). It reads the tool call as JSON on stdin and exits 2 with a
reason on stderr to refuse it, or 0 to let the normal permission rules decide.

- Edit, Write, MultiEdit and NotebookEdit: refused when the file is inside a guarded folder or is a guarded file.
- Bash and PowerShell: a command that names a guarded path (or runs with its working folder inside one) is let
  through only when every part of it is a read-only command from the table below and nothing is redirected
  into a file. Everything else that names a guarded path is refused.
- While a settings file is damaged, the guard can't know every guarded folder, so only the plain read-only
  commands and an edit of that file pass.

What is guarded and how to add folders: hooks/sfmod_config.py and the README's "Settings" section.
It never changes anything itself. Standard library only.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfmod_config as cfg  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------
# Read-only commands. A name maps to None (any arguments) or to the set of first words (subcommands) that only
# read. Names are compared in lower case with any folder, ".exe", ".py", ".cmd", ".bat" or ".ps1" removed and
# "_" read as "-", so "python -I sf_papyrus_ref.py check" and "sf-papyrus-ref.cmd check" are the same entry.
# ---------------------------------------------------------------------------------------------------------------
READ_ONLY_PLAIN = {
    # listing and reading
    "ls": None, "dir": None, "gci": None, "get-childitem": None, "cat": None, "type": None, "gc": None,
    "get-content": None, "test-path": None, "get-item": None, "gi": None, "get-itemproperty": None,
    "resolve-path": None, "split-path": None, "file": None, "stat": None, "du": None, "tree": None,
    "head": None, "tail": None, "less": None, "more": None, "wc": None, "grep": None, "rg": None,
    "findstr": None, "select-string": None, "sort": None, "echo": None, "write-output": None,
    # moving around (the guard follows these to know each part's working folder)
    "cd": None, "set-location": None, "sl": None, "pushd": None, "popd": None, "chdir": None, "pwd": None,
    "get-location": None, "push-location": None, "pop-location": None,
    # hashes
    "sha256sum": None, "sha1sum": None, "md5sum": None, "get-filehash": None,
    # PowerShell filters that only shape output
    "select-object": None, "where-object": None, "sort-object": None, "measure-object": None,
    "format-table": None, "format-list": None, "out-null": None, "out-string": None,
}
READ_ONLY_TOOLS = {
    # `edit`, `patch`, `ba2 extract` write files, so they are not listed; `patch check` and `ba2 find`/`ba2 list` only read
    "sf-mod-check": {"check", "conflict", "triage", "release", "diff", "gap", "summary", "overrides", "find", "cell",
                     "scenes", "lines", "text", "voice-lines", "voice-format", "patch check", "ba2 find", "ba2 list",
                     "--version", "--help", "-h"},
    "sf-save-health": {"check", "solo", "--version", "--help", "-h"},
    # `sf-save-reader extract <save> <out.bin>` writes its second file, so it is not listed
    "sf-save-reader": {"dump", "walk", "records", "quests", "compare", "positions", "size", "ships", "outposts",
                       "--version", "--help", "-h"},
    "sf-cut-check": {"find", "scan", "why", "--version", "--help", "-h"},
    "sf-load-order": None,   # its writing options (rules accept's --rules, keep's --orders, --json) are below
    # `creations` keeps its own copy of the game's catalog, in its own folder or where --saved says (below)
    "sf-patch-day": {"dlls", "drift", "scan", "creations", "fingerprint", "--version", "--help", "-h"},
    # sf-pex-tools' own commands (pex_compare.py, ba2_extract.py); `ba2_extract.py extract` writes, so it is not listed
    "pex-compare": {"compare", "dump", "summary", "--version", "--help", "-h"},
    "ba2-extract": {"diff", "list", "where", "--version", "--help", "-h"},
    # `build-local` writes its cache and `html` a site, so they are not listed
    "sf-papyrus-ref": {"check", "script", "lookup", "list", "data", "diff", "compare", "callers",
                       "--version", "--help", "-h"},
    "papyrus-log-check": None,
    "sf-test-plan": {"logs", "check", "compare-builds", "check-build", "--version", "--help", "-h"},
    "sf-log-collector": {"zip", "--version", "--help", "-h"},
}
# Options whose value is where a command writes. A read-only command may read a guarded path, never write to one.
OUTPUT_OPTIONS = {"--out", "-o", "--output", "--log", "--report", "--reports", "--state", "--dest", "--to", "--save",
                  "-outfile", "--json-out", "--html", "--csv"}
# Options that write a file only in one tool or mode: "*" means every mode of that tool. Elsewhere --json is a flag.
TOOL_OUTPUT_OPTIONS = {
    "sf-mod-check": {"patch check": {"--json"}},
    # each rules command writes --json FILE, rules accept writes --rules, keep copies into --orders; elsewhere
    # --json is a flag (from-save, match-saves) and --rules and --orders are read (sort, from-save, match-saves)
    "sf-load-order": {"rules": {"--json"}, "rules accept": {"--rules"}, "keep": {"--orders"}},
    "sf-patch-day": {"creations": {"--saved"}},
}
# Shell words that change files no matter what follows (checked so the message can name them).
WRITERS_PS = re.compile(r"\b(out-file|set-content|add-content|tee-object|new-item|copy-item|move-item|"
                        r"remove-item|rename-item|clear-content)\b", re.I)

# PowerShell script blocks, sub-expressions, static .NET calls and method calls can change files from inside a
# command that is otherwise on the read-only list (Where-Object { $_.Delete() }). Quoted text is removed first,
# so "Program Files (x86)" passes (double-quoted $(...) is refused earlier as command substitution).
CODE_IN_COMMAND = re.compile(r"[{}]|::|\.\w+\s*\(|(^|[\s=,|])\(")

FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

ADVICE = ("Copy the file in yourself or install it with your mod manager; the agent only reads these folders. "
          "To guard more folders or point at a moved install, see the starfield-agent README, \"Settings\".")
FIX_SETTINGS = ("A damaged settings file may name folders to guard, so until it is fixed only plain reading commands "
                "and an Edit or Write of that file pass. Fix it with the user's OK: it is JSON saved as UTF-8, with no "
                "comma after the last entry and each \\ in a path written as \\\\.")


def refuse(message, advice=ADVICE):
    # The message quotes names and commands the agent wrote: print them on one line, controls escaped.
    message = cfg.one_line(message, 1500)
    cfg.log("data guard", "refused: " + message)
    sys.stderr.write("starfield-agent guard: " + message + "\n" + advice + "\n")
    sys.exit(2)


# --------------------------------------------------------------------------------------------- shell parsing

def split_command(command):
    """Split a shell command into parts on ; & && || | and newlines outside quotes.
    Returns (parts, flags); flags holds 'subst' (command substitution), 'redirect' (output to a file) and
    'comment-quote' (a quote opened after any unquoted # runs past the line's end, as with `# the mod's files`, or in a
    PowerShell <# block comment #> runs past a line's end or the #>: the shell ends the comment there, so the guard's
    split of what follows can't be trusted)."""
    parts, flags, buf = [], set(), []
    i, quote, n, comment, block = 0, None, len(command), False, False
    while i < n:
        c = command[i]
        if quote:
            buf.append(c)
            if comment and c == "\n" or block and (c == "\n" or command[i:i + 2] == "#>"):
                flags.add("comment-quote")
            if c == quote:
                quote = None
            elif quote == '"' and c == "$" and command[i + 1:i + 2] == "(":
                flags.add("subst")
            i += 1
            continue
        if c == "<" and command[i + 1:i + 2] == "#":            # PowerShell's <# block comment #>
            block = True
        elif c == "#" and command[i + 1:i + 2] == ">" and command[i - 1:i] != "<":
            block = False
        # Any unquoted # counts, not only one that starts a word: the shells also start a comment after ( or ),
        # and a quote opened after a mid-word # that runs past the line's end is rare enough to refuse or ask.
        if c == "#":
            comment = True
        elif c == "\n":
            comment = False
        if c in "'\"":
            quote = c
            buf.append(c)
        elif c == "\\" and i + 1 < n and command[i + 1] in " \n":
            buf.append("\\ " if command[i + 1] == " " else "")   # kept, so part_is_read_only can see it
            i += 1
        elif c in ";\n|&":
            if c == "&" and buf and buf[-1] == ">":      # 2>&1 and >& are redirections, not separators
                buf.append(c)
            else:
                parts.append("".join(buf))
                buf = []
                if command[i:i + 2] in ("&&", "||"):
                    i += 1
        elif c == "$" and command[i + 1:i + 2] == "(" or c == "`" or c == "<" and command[i + 1:i + 2] == "(":
            flags.add("subst")
            buf.append(c)
        else:
            buf.append(c)
        i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()], flags


# 2>&1 and >&2 copy a stream; >&2evil.esp is Bash's >&word, which writes the file 2evil.esp, so the number must end.
HARMLESS_REDIRECT = re.compile(r"(\d?>&\d+-?(?=$|[\s;&|)<>])|\d?>>?\s*(/dev/null|\$null|nul)(?=$|[\s;&|)]))", re.I)
PS_UNICODE_ESCAPE = re.compile(r"`u\{([0-9A-Fa-f]{1,6})\}")
# PowerShell reads the curly quotes as quotes too: ‘ ’ ‚ ‛ as ' and “ ” „ as ". Bash reads them as plain text.
PS_CURLY_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
                                 "\u201c": '"', "\u201d": '"', "\u201e": '"'})


def ps_quotes(command, tool):
    """A PowerShell command with its curly quotes written as the straight quotes PowerShell reads them as."""
    return command.translate(PS_CURLY_QUOTES) if tool == "PowerShell" else command

# Plain read-only commands that can still write a file, or start another program, through an option: the letters
# of a short-flag group that do, and the long options (or a shortening, three or more characters) that do.
# For sort, the third entry lists the short flags that take no value, the only ones that may come before the o in a
# group (-uo); any other letter ends the check, so PowerShell's sort (Sort-Object) -Property or -Top isn't read as -o.
# tree -R writes 00Tree.html into every folder; rg --pre, rg --hostname-bin and sort --compress-program run a
# program of their own; less -k and --lesskey-* load a lesskey file or text whose #env section can set LESSOPEN.
WRITING_OPTIONS = {"sort": ("o", ("--output", "--compress-program"), "bcCdfghiMmnRrsuVz"), "tree": ("oR", (), None),
                   "less": ("oOk", ("--log-file", "--lesskey-file", "--lesskey-src", "--lesskey-content"), None),
                   "rg": ("", ("--pre", "--hostname-bin"), None)}
# Windows' sort.exe writes its output file with /O or /OUTPUT (any shortening: /o, /ou, /out, ...).
WINDOWS_SORT_OUTPUT = re.compile(r"^/o(u(t(p(u(t)?)?)?)?)?(:|$)", re.I)
# Environment words before a command that make less run a program (LESSOPEN, LESSCLOSE, and the LESSKEY settings
# that load a lesskey file or text whose #env section can set LESSOPEN) or write (LESS="-o x").
LESS_ENV = re.compile(r"^(LESSOPEN|LESSCLOSE|LESSKEY\w*)=")


def writes_with_option(name, arg):
    """True when a sort, tree, less or rg argument is an output option (-o, -oFILE, a group holding o such as -uo,
    --outp=FILE), or one that starts another program (rg --pre, sort --compress-program)."""
    letters, long_names, before = WRITING_OPTIONS[name]
    if name == "sort" and WINDOWS_SORT_OUTPUT.match(arg):
        return True
    if arg.startswith("--"):
        key = arg.split("=", 1)[0].lower()
        return len(key) >= 3 and any(n.startswith(key) for n in long_names)
    if not arg.startswith("-") or len(arg) < 2:
        return False
    for ch in arg[1:]:
        if ch in letters:
            return True
        if before is not None and ch not in before:
            return False
    return False


def has_redirect(part):
    """True when a part sends output into a file (2>&1 and >/dev/null are harmless). Quoted text becomes a _, not
    nothing: Bash joins it to the word before it, so >&2'.esp' writes the file 2.esp."""
    unquoted = re.sub(r"'[^']*'|\"[^\"]*\"", "_", part)
    unquoted = HARMLESS_REDIRECT.sub("", unquoted)
    return ">" in unquoted


def words(part):
    """Split one part into words, keeping quoted text together and removing the quotes. A word may join quoted
    and plain pieces, as the shells do: --out="C:\\My Games\\x" is one word, --out=C:\\My Games\\x. A backslash
    before a space ends the word here (Bash and PowerShell read it differently, so a command with an output
    option and one is refused in part_is_read_only)."""
    out = []
    for m in re.finditer(r"(?:\"[^\"]*\"|'[^']*'|[^\s\"'])+|\S+", part):
        w = re.sub(r"\"([^\"]*)\"|'([^']*)'",
                   lambda q: q.group(1) if q.group(1) is not None else q.group(2), m.group(0))
        out.append(w)
    return out


# A redirection (2>&1, > log.txt) or a # comment; quoted text is matched first, so it is kept. A # with a quote after
# it is kept too: in "Fix \"bug #12\" now" -a it is part of the message, and the -a after it counts.
NOT_ARGUMENTS = re.compile(r"(\"[^\"]*\"|'[^']*')|(?<!\S)#[^\"'\n]*(?=\n|$)|(?:(?<!\S)[\d*])?(?:>>?|<)(?:&\d|\s*(?:\"[^\"]*\"|'[^']*'|"
                           r"[^\s\"'])+)")


def argument_words(part):
    """The words of a part without its redirections and # comments: what the program gets as its arguments."""
    return words(NOT_ARGUMENTS.sub(lambda m: m.group(1) or " ", part))


def output_option(key, extra=()):
    """True when an option names where a command writes. Python's argparse also takes any unique shortening of
    a long option (--lo for --log, --ou for --out), so a long option that starts one of OUTPUT_OPTIONS counts,
    and so does any option named --out... (--out-dir, --outdir, --output-dir). `extra` holds the options that
    write only in this tool or mode (TOOL_OUTPUT_OPTIONS)."""
    key = key.lower()
    if key in OUTPUT_OPTIONS or key.startswith("--out"):
        return True
    if key in extra or (key.startswith("--") and len(key) > 2 and any(o.startswith(key) for o in extra)):
        return True
    if key in ("--json",):   # a real flag of its own (sf-papyrus-ref check --json), not a shortened --json-out
        return False
    return key.startswith("--") and len(key) > 2 and any(o.startswith(key) for o in OUTPUT_OPTIONS
                                                         if o.startswith("--"))


def option_and_value(a):
    """(option, attached value) for one argument: --out=x, and -o with its value attached (-ox, -o"x")."""
    key, _, inline = a.partition("=")
    if not a.startswith("--") and len(a) > 2 and a[:2].lower() == "-o" and not output_option(key):
        return "-o", a[2:]
    return key, inline


# A script's ending, or a folder of the project before the name: ./sort, and .\sort, which runs sort.ps1
SCRIPT = re.compile(r"\.(py|cmd|bat|ps1)$|^(?![\\/~$%]|[a-z]:).*[\\/]", re.I)
PYTHON = re.compile(r"^([^=]*[\\/])?(python3?|py)(\.exe)?$", re.I)


def program_and_args(ws):
    """Skip env assignments, PowerShell's call operator and a Python launcher; return (program, args)."""
    i = 0
    while i < len(ws) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", ws[i]):
        i += 1
    if i < len(ws) and ws[i] in ("&", "."):
        i += 1
    if i < len(ws) and re.match(r"^(python3?|py|python\.exe|py\.exe)$", os.path.basename(ws[i]).lower()):
        i += 1
        while i < len(ws) and ws[i].startswith("-"):
            if ws[i] in ("-m", "-c"):
                break
            i += 2 if ws[i] in ("-X", "-W") else 1
        if i < len(ws) and ws[i] == "-m":
            i += 1
    if i >= len(ws):
        return "", []
    name = re.split(r"[\\/]", ws[i])[-1].lower()
    name = re.sub(r"\.(exe|py|cmd|bat|ps1)$", "", name).replace("_", "-")
    return name, ws[i + 1:]


# Commands that write their report beside their input unless an output option says where.
WRITES_BESIDE_INPUT = {("sf-mod-check", "triage"), ("sf-test-plan", "logs")}
OPTIONS_WITH_VALUE = {"--game", "--out", "--manalyze", "--log"}


def beside_input_reason(name, mode, args, cwd, roots):
    """Why a command in WRITES_BESIDE_INPUT, with no output option, would write into a guarded place (or None)."""
    if (name, mode) == ("sf-test-plan", "logs"):
        return "`sf-test-plan logs` writes its marks file beside the report unless --out names a file"
    # sf-mod-check triage: the report lands in the input's folder.
    rest = args[[a.lower() for a in args].index(mode) + 1:]
    target, skip = "", False
    for a in rest:
        if skip:
            skip = False
        elif a.startswith("-"):
            # argparse takes a shortened long option too (--lo for --log, --ou for --out)
            key = a.lower()
            skip = "=" not in a and (key in OPTIONS_WITH_VALUE or (
                key.startswith("--") and len(key) > 2 and any(o.startswith(key) for o in OPTIONS_WITH_VALUE)))
        else:
            target = a
            break
    if not target:
        return None
    # The report goes into the folder that holds the input, a folder input too (sf-mod-check's DefaultOut).
    # normalized turns a Git Bash /c/... path into c:/... (Windows); the raw target covers case-sensitive systems.
    raw = target if os.path.isabs(target) else os.path.join(cwd or "", target)
    raw_parent = os.path.dirname(os.path.abspath(raw).rstrip("\\/"))
    reason, parent = None, ""
    for normalized in cfg.norm_forms(target, cwd):   # resolved, then as written
        parent = normalized.rstrip("/").rsplit("/", 1)[0] if "/" in normalized.rstrip("/") else ""
        reason = reason or (cfg.guarded_reason(parent, roots) if parent else None)
    if not reason:
        return None
    # Inside a game install sf-mod-check puts the report in the working folder instead (checked on its own). It
    # tests the path as given, links not followed, so the guard does too: the raw folder (case-sensitive systems;
    # normalized is lower-cased) and the as-written form (a Git Bash /c/... path), never the resolved one.
    if any(in_game_install(p) for p in (raw_parent, parent) if p):
        return None
    return (f"`sf-mod-check triage` writes its report into the folder that holds its input, which is in {reason}; "
            "add --out <a folder outside the guarded folders>")


def holds_starfield_esm(folder):
    """True when the folder holds Starfield.esm, its name matched ignoring case (sf-mod-check's HasStarfield)."""
    try:
        if os.path.isfile(os.path.join(folder, "Starfield.esm")):
            return True
        return os.name != "nt" and os.path.isdir(folder) and any(
            n.lower() == "starfield.esm" for n in os.listdir(folder))
    except (OSError, ValueError):
        return False


def in_game_install(folder):
    """sf-mod-check triage's test for a report folder in the game (InstallCheck): the folder, or one above it, holds
    Starfield.esm itself, in Data or in Content/Data. Then it writes the report to the working folder."""
    # A bare drive (c:) is its root: Windows reads c:Data as the Data folder in that drive's current folder.
    here = folder + "/" if os.name == "nt" and len(folder) == 2 and folder[1] == ":" else folder
    while here:
        if any(holds_starfield_esm(f) for f in (here, os.path.join(here, "Data"),
                                                 os.path.join(here, "Content", "Data"))):
            return True
        up = os.path.dirname(here)   # a root (c:/, /) is its own folder above, never a bare drive
        if up == here:
            return False
        here = up
    return False


# What stands before a backtick that starts an assignment's value in Bash: out=` or out="`.
ASSIGNS = re.compile(r"(?:^|[\s;&|(){}])[A-Za-z_]\w*=(\"?)$")
# The start of a text over several lines, where quotes are plain characters: Bash's here-document (<<EOF, <<-'EOF') and
# PowerShell's here-string (@' or @", matched from its quote on). Then a quote and the one that ends its text.
HERE_DOCUMENT = re.compile(r"(?<!<)<<(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([^\s;&|<>()'\"\\]+))")
HERE_STRING = re.compile(r"[\"'][ \t]*\r?\n")
BLOCK_COMMENT = re.compile(r"<#.*?#>", re.S)   # PowerShell's, where a word could start
HERE_DOCUMENT_END = r"\n%s%s\r?(?=\n|$)"   # filled in with the tabs that may come first, and the word
PAIRED = {"'": re.compile(r"'[^']*'"), '"': re.compile(r"\"(?:\\.|[^\"\\])*\"", re.S)}


def shell_view(command, tool):
    """The command as the shell will read it: unquoted escapes applied to plain text (Bash: a backslash;
    PowerShell: a backtick). Quoted text is left as it is, except an escaped quote in "...", which is written as
    "'"'" because words and split_command don't know the escape. Bash's *> is written as * >: there the * is a wildcard,
    not a part of the redirection, as in PowerShell. Bash's out=`...` is written as out=$(...), so both forms get the
    same answers; other backticks stay (in a here-document they are Markdown). A quote inside a here-document or a
    here-string (It's) is left out where it would hide the commands after that text: in a here-document one with no
    second quote to match (after a #, on its own line), in a here-string every one of its own kind, and so in
    "$(cat <<EOF" too. A PowerShell <# block comment #> is written as a space. Never raises."""
    esc = "\\" if tool == "Bash" else "`" if tool == "PowerShell" else ""
    if not esc:
        return command
    plain = "-._:/\\"   # Bash's \\ is one backslash too (left bare: a quoted one would look like an escaped quote)
    out, i, n, quote, in_backticks, comment = [], 0, len(command), None, False, False
    # The here-documents to come, where the text we are in ends, and the quote around it; a $( seen in this "..."
    documents, text_end, text_quote, substitution = [], 0, None, False
    while i < n:
        c = command[i]
        if i < text_end and text_quote and (c == text_quote or c == esc and command[i + 1:i + 2] == text_quote):
            i += 1 if c == text_quote else 2
            continue
        if c == "\n" and documents and quote == documents[0][0]:
            at = i
            for _, dash, word in documents:
                last = re.compile(HERE_DOCUMENT_END % ("\t*" if dash else "", re.escape(word))).search(command, at)
                if last:
                    at, text_end, text_quote = last.end(), last.start(), quote
            documents = []
        # A here-document starts outside quotes, or in "$(cat <<EOF": there its " would end the outer one too early.
        if c == "<" and esc == "\\" and i >= text_end and (not quote or substitution):
            document = HERE_DOCUMENT.match(command, i)
            if document:
                documents.append((quote, document[1], document[2] or document[3] or document[4]))
        if c == "`" and esc == "\\" and quote != "'" and i >= text_end:
            before = None if in_backticks else ASSIGNS.search("".join(out[-80:]))
            if in_backticks or before and before.group(1) == (quote or ""):
                out.append(")" if in_backticks else "$(")
                in_backticks = not in_backticks
                i += 1
                continue
        # PowerShell turns `u{44} into "D", bare or inside "..." (not inside '...').
        uni = PS_UNICODE_ESCAPE.match(command, i) if esc == "`" and c == "`" and quote != "'" else None
        if uni and int(uni.group(1), 16) <= 0x10FFFF and not 0xD800 <= int(uni.group(1), 16) <= 0xDFFF:
            out.append(chr(int(uni.group(1), 16)))
            i = uni.end()
            continue
        if quote:
            if esc == "\\" and quote == '"' and c == "\\" and command[i + 1:i + 2] == "\n":
                i += 2   # Bash drops a backslash-newline inside "..." too (line continuation)
                continue
            if esc == "\\" and quote == '"' and c == "\\" and command[i + 1:i + 3] == "\r\n":
                i += 3
                continue
            if quote == '"' and c == esc and command[i + 1:i + 2] == '"':
                out.append("\"'\"'\"")
                i += 2
                continue
            if esc == "\\" and quote == '"' and c == "\\" and command[i + 1:i + 2] in ("\\", "$", "`"):
                out.append(command[i:i + 2])   # Bash: \\ \$ \` inside "..." are escapes
                i += 2
                continue
            out.append(c)
            if c == quote:
                quote, substitution = None, False
            elif quote == '"' and command[i:i + 2] == "$(":
                substitution = True
            elif esc == "`" and quote == '"' and c == "`" and i + 1 < n:   # PowerShell escapes inside "..." too
                nxt = command[i + 1]
                if nxt not in "`$":   # kept before a backtick or $
                    out.pop()
                out.append(nxt)
                i += 1
            i += 1
            continue
        if esc == "`" and not comment and BLOCK_COMMENT.match(command, i) and command[i - 1:i] in " \t\r\n;&|(){},":
            out.append(" ")
            i = BLOCK_COMMENT.match(command, i).end()
            continue
        comment = c != "\n" and (comment or c == "#" and command[i - 1:i] in " \t\n;&|()")
        if comment and c == esc and command[i + 1:i + 2] in ("\r", "\n"):
            i += 1   # a comment ends with its line, also after # C:\Mods\ (Bash) or # `git status` (PowerShell)
            continue
        if c in "'\"":
            # after any # on its line, as split_command counts them (C# or owner/repo#12 too)
            number_sign = i < text_end and "#" in command[command.rfind("\n", 0, i) + 1:i]
            if i < text_end and not PAIRED[c].match(command, i, command.find("\n", i) if number_sign else text_end):
                i += 1
                continue
            if esc == "`" and command[i - 1:i] == "@" and HERE_STRING.match(command, i):
                text_end, text_quote = command.find("\n" + c + "@", i), c
            quote = c
            out.append(c)
        elif c == esc and i + 1 < n:
            nxt = command[i + 1]
            if nxt == "\n":
                pass
            elif nxt == "\r" and command[i + 2:i + 3] == "\n":
                i += 1
            elif nxt == "\\" and command[i + 2:i + 3] == "\n":
                out.append("\\ ")   # ls C:\\ ends here in Bash; split_command would read on, as below
            elif nxt.isalnum() and nxt.isascii() or nxt in plain:
                out.append(nxt)
            elif nxt == " ":   # Bash's \ and PowerShell's ` before a space both keep the word whole
                out.append('" "')
            else:   # any other escaped character is literal text: quote it so later parsing keeps it in the word
                out.append("\"'\"" if nxt == "'" else "'" + nxt + "'")
            i += 1
        else:
            if c == ">" and esc == "\\" and command[i - 1:i] == "*" and out[-1:] == ["*"]:
                out.append(" ")
            out.append(c)
            if c == "\\" and esc == "`" and command[i + 1:i + 2] == "\n":
                out.append(" ")   # dir C:\ ends here in PowerShell; split_command knows Bash's line continuation
        i += 1
    return "".join(out)


def part_is_read_only(part, cwd, roots):
    """Return None when the part only reads, else the reason it doesn't."""
    if has_redirect(part):
        return "it redirects output into a file"
    m = WRITERS_PS.search(part)
    if m:
        return f"it uses {m.group(1)}, which changes files"
    # $(...) in double quotes is caught as "subst"; the braces of ${env:NAME} hold a name, not code
    unquoted = re.sub(r"'[^']*'|\"[^\"]*\"|\$\{(?:env:[^{}]+|HOME)\}", "", part, flags=re.I)
    if CODE_IN_COMMAND.search(unquoted):
        return "it runs code inside the command (a { } script block, ( ) expression, :: or .Method() call)"
    ws = words(part)
    name, args = program_and_args(ws)
    if name in READ_ONLY_PLAIN:
        if name in WRITING_OPTIONS and any(writes_with_option(name, a) for a in args):
            return f"{name} has an option that writes a file or runs another program"
        env = ws[:len(ws) - len(args) - 1] if name else ws
        # sort.py, .\sort or `python -m tree` is a script of that name, not the command
        if SCRIPT.search(ws[len(env)]) or any(PYTHON.match(w) for w in env):
            return f"it runs a script named {name}, not the {name} command"
        for w in env:
            # less reads LESS option letters with or without a dash (git sets LESS=FRX)
            less_options = [o if o.startswith(("-", "+")) else "-" + o
                            for o in w.split("=", 1)[1].split()] if w.startswith("LESS=") else []
            if LESS_ENV.match(w) or any(writes_with_option("less", o) for o in less_options):
                return f"its {w.split('=', 1)[0]} setting makes less run a program or write a file"
        return None
    if name in READ_ONLY_TOOLS:
        modes = READ_ONLY_TOOLS[name]
        first = next((a for a in args if not a.startswith("-") or a in ("--version", "--help", "-h")), "")
        # two-word modes ("ba2 find") are the first non-option word and the word right after it
        pos = next((i for i, a in enumerate(args) if not a.startswith("-")), len(args))
        two = " ".join(a.lower() for a in args[pos:pos + 2])
        if modes is not None:
            if first.lower() not in modes and two not in modes:
                return f"`{(name + ' ' + first).strip()}` is not one of its read-only modes"
            if first.lower() not in modes:
                first = two
        by_mode = TOOL_OUTPUT_OPTIONS.get(name, {})
        mode_word = next((a.lower() for a in args if not a.startswith("-")), "")
        extra = by_mode.get("*", set()) | by_mode.get(mode_word, set()) | by_mode.get(two, set())
        last_out = ""
        for idx, a in enumerate(args):
            key, inline = option_and_value(a)
            if output_option(key, extra):
                if "\\ " in unquoted:
                    return ("it has an output option and a backslash before a space, which the guard can't read "
                            "the same way in every shell; put paths with spaces in quotes instead")
                value = inline or (args[idx + 1] if idx + 1 < len(args) else "")
                # an empty --out ("" or --out=) falls back to the default beside the report, so it doesn't count;
                # the last --out decides, as argparse does
                named_value = inline if "=" in a else value
                if len(key) > 2 and "--out".startswith(key.lower()):
                    last_out = named_value
                if value and cfg.path_reason(value, cwd, roots):
                    return f"its {key} option points into a guarded folder"
        has_out = bool(last_out.strip())
        if ((name, first.lower()) in WRITES_BESIDE_INPUT and not has_out
                and not any(a in ("--help", "-h", "--version") for a in args)):
            return beside_input_reason(name, first.lower(), args, cwd, roots)
        return None
    return f"'{name or part}' is not on the guard's read-only list"


GLOB_CHARS = re.compile(r"[*?\[]")
CD_COMMANDS = ("cd", "set-location", "sl", "pushd", "push-location", "chdir")
CD_VALUE_OPTIONS = ("-erroraction", "-ea", "-stackname")   # PowerShell's: the next word is not the folder
# Folders that hold a guarded folder: deleting or moving one of them changes the guarded folder too.
PARENT_TAILS = ("/data", "/starfield/data", "/content/data", "/starfield/content/data", "/saves",
                "/starfield/saves", "/plugins.txt")


MOVES = re.compile(r"\b(?:cd|sl|chdir|pushd|popd|(?:set|push|pop)-location)\b", re.I)
# What may stand before a command in its part: brackets, a block comment, a cast, an assignment ($x = or x=$( ), a
# keyword, or a program that runs the rest, with its options. Lower case only, so a here-document's "If git push fails"
# is text.
LEAD = re.compile(r"(?:\s+|[({})!&@]|<#.*?#>|\[[\w.]+\](?=\()|\$[\w:]+\s*\+?=|(?:[A-Za-z_]\w*=)?\"?\$\(|"
                  r"(?:if|then|else|elif|do|while|until)(?=[\s(])|"
                  r"(?:env|time|command|exec|nohup|sudo|xargs|timeout|nice|winpty)(?=\s)"
                  r"(?:\s+(?:-\S+|\d+\w*|\w+=\S*))*)*", re.S)
# A { with a quote after it is data (one-line JSON can hold thousands), not a block.
QUOTED_OR_BRACE = re.compile(r"\"[^\"]*\"|'[^']*'|\{(?!\s*[\"'])")
# The braces of a part, and what gives the block after it a folder of its own: a function's name (its body runs only
# when it is called; the { may start the next line), or a PowerShell command that runs its block somewhere else. A
# plain Invoke-Command isn't one: it runs the block here, and a folder change in it stays.
BLOCKS = re.compile(r"(?P<job>(?<![\w-])(?:start-job|sajb|start-threadjob|(?:invoke-command|icm|foreach-object)"
                    r"(?=.{0,300}?\s-(?:computername|cn|session|hostname|vmname|parallel)\b))(?![\w-]))|"
                    r"(?<![\w:.-])(?:function\s+(?P<ps>[\w:.-]+)(?:\s*\([^{}]{0,300}\))?|(?P<sh>[\w:.-]+)\s*\(\))"
                    r"\s*(?:\{|$)|[{}]", re.I | re.S)


def ends_a_group(word):
    """True when a word ends in a bracket that closes a group opened before it: overwrite) in (rm -r overwrite)."""
    return any(word.endswith(c) and word.count(c) > word.count(o) for o, c in ("()", "{}"))


def plain_command(part):
    """(program, its arguments) without redirections, comments and the brackets at the end that close a group
    opened earlier: `git push)` in (npm test && git push)."""
    ws = argument_words(part)
    while ws and (ws[-1] == '"' or ends_a_group(ws[-1])):
        ws[-1:] = [ws[-1][:-1]] if len(ws[-1]) > 1 else []
    return program_and_args(ws)


# A first word without quotes or a redirection, up to a space or a {. What follows the { is read from there.
PLAIN_WORD = re.compile(r"[^\s\"'<>#{]++(?=[\s{])")


def inner_commands(part, names):
    """(what stands before it, program, its arguments) for what a part runs behind LEAD, and after each { outside
    quotes, when the program is one of `names`. A line of data can hold thousands of { (a minified script), so where
    the first word already shows another program, the rest of the part isn't read."""
    starts = [0] + [m.end() for m in QUOTED_OR_BRACE.finditer(part) if m.group() == "{"]
    leads = {}   # by where the command starts: in { cd x, both the part and its { lead to the same cd
    for m in (LEAD.match(part, i) for i in starts):
        leads.setdefault(m.end(), m.group())
    found = []
    for at, lead in leads.items():
        word = PLAIN_WORD.match(part, at)
        if word:
            bare = word.group().rstrip(")}")   # popd) may close a group opened before it
            first = program_and_args([bare])[0]   # "" for x=1, & and python: the program comes after it
            if not bare or first and first not in names:
                continue
        name, args = plain_command(part[at:])
        if name in names:
            found.append((lead, name, args))
    return found


def here_document_parts(command):
    """{number of a part: number of the part after it} for each here-document that has a folder change in its text: the
    first part of the text, and the first one after its last line. The shell doesn't run that text here."""
    texts, at = {}, 0
    while document := HERE_DOCUMENT.search(command, at):
        at = document.end()
        start = command.find("\n", at)
        if start < 0:
            break
        word = re.escape(document[2] or document[3] or document[4])
        last = re.compile(HERE_DOCUMENT_END % ("\t*" if document[1] else "", word)).search(command, start)
        if last:
            at = last.end()
            if MOVES.search(command, start, last.start()):
                texts[len(split_command(command[:start])[0])] = len(split_command(command[:at])[0])
    return texts


def parts_with_cwd(command, cwd):
    """[(part, working folder for that part)], following cd (and cd -), Set-Location, chdir, and pushd or
    Push-Location with the popd or Pop-Location that goes back. A ) gives back the folder from before its (, and so
    does the } of a function's body or of a block that runs somewhere else (BLOCKS), and the end of a here-document.
    Calling the function makes its folder changes again, from the folder it is called in."""
    parts, _ = split_command(command)
    out, here, before, stack, groups = [], cwd, cwd, [], []
    blocks, functions, header = [], {}, None   # open braces; each function's moves; a name whose { comes next
    moved = []   # the folder changes that count here, as (command, folder)
    texts, after_text = here_document_parts(command), {}   # what to go back to, by the part that comes after the text

    def move(name, folder):
        nonlocal here, before
        if name in ("popd", "pop-location"):
            if not stack:
                return
            here, before = stack.pop(), here
        else:
            if name in ("pushd", "push-location"):
                stack.append(here)
            here, before = cfg.open_path(folder, here) if folder else before, here
        moved.append((name, folder))

    for number, part in enumerate(parts):
        if number in after_text:
            here, before, stack, groups, blocks, moved, functions = after_text[number]
        if number in texts:
            after_text[texts[number]] = here, before, stack[:], groups[:], blocks[:], moved[:], functions.copy()
        out.append((part, here))
        unquoted = re.sub(r"\"[^\"]*\"|'[^']*'", "_", part)   # not "": if ("$x") { is no function named if
        opened = unquoted.count("(") - unquoted.count(")")   # left open by this part (below 0: closed by it)
        groups += [(here, before, len(moved))] * opened
        closed, job, own = [], None, header if unquoted.startswith("{") else None
        header = None
        for m in BLOCKS.finditer(unquoted):
            own = m["ps"] or m["sh"] or own
            if m["job"]:
                job = len(blocks)   # each block at this depth is the job's
            elif m.group() == "}":
                closed += [blocks.pop()] if blocks else []
            elif m.group().endswith("{"):
                blocks.append((here, before, len(moved), own) if own or job == len(blocks) else None)
                own = None
            else:
                header = own
        moves = {*CD_COMMANDS, "popd", "pop-location", *functions}
        for lead, name, args in inner_commands(part, moves) if any(functions.values()) or MOVES.search(part) else []:
            targets = [a for a, earlier in zip(args, ["", *args])
                       if not a.startswith("-") and earlier.lower() not in CD_VALUE_OPTIONS]
            if "(" in lead and opened <= 0:
                continue   # x=$(cd dist): its brackets close in this part
            if name in ("popd", "pop-location"):
                move(name, None)
            elif name in CD_COMMANDS and here and (targets or args == ["-"]):
                move(name, targets[0] if targets else None)
            elif name in functions:
                for step in functions[name]:
                    move(*step)
        for _ in range(min(-opened, len(groups))):
            here, before, kept = groups.pop()
            del moved[kept:]
        for here, before, kept, own in filter(None, closed):
            if own:
                functions[program_and_args([own])[0]] = moved[kept:]
            del moved[kept:]
    return out


def holds_guarded(normalized, roots):
    """A label when a normalized path is a folder that holds a guarded folder (a parent up to two levels up)."""
    if not normalized:
        return None
    base = normalized.rstrip("/")
    for label, rx in cfg.GUARDED_SHAPES:
        if any(rx.search(base + tail) for tail in PARENT_TAILS):
            return f"a folder that holds {label}"
    for label, root in roots:
        if root.startswith(base + "/") and root[len(base) + 1:].count("/") <= 1:
            return f"a folder that holds {label}"
    return None


def word_reasons(word, here, roots):
    """Guarded places one word names: the word as a path (relative words against the part's working folder),
    every match when it holds a wildcard, and a parent of a guarded folder."""
    found = []
    candidates = cfg.norm_forms(word, here)
    if GLOB_CHARS.search(word):
        import glob
        raw = cfg.open_path(word.strip().strip("'\""), glob.escape(here or ""))   # only the word is a pattern
        try:
            candidates += [n for m in glob.glob(raw)[:5000] for n in cfg.norm_forms(m)]
        except (OSError, ValueError, re.error):
            pass
    for n in candidates:
        reason = cfg.guarded_reason(n, roots) or holds_guarded(n, roots)
        if reason:
            found.append(reason)
    return found


# The letters before a Python string (r'\\server\share'), which would look like a part of the path without the quote.
# The end of a folder's name can look the same ("D:/Mods/Plan B"), so the letters stay in the text.
STRING_PREFIX = re.compile(r"(?<![\w.$/\\-])(?:[bfru]|[bf]r|r[bf])(?=[\"'])", re.I)


def named_guarded_paths(command, cwd, roots):
    """Every guarded place the command names, found two ways: each word normalized against the part's working
    folder (folds '..', env vars, Git Bash drives, wildcards), as written and without a redirection or closing
    bracket right after it, and the whole command scanned for the guarded shapes and the settings' folders."""
    found, checked = [], set()   # a long text repeats its words: each is looked up on disk once per folder
    folders = {}
    for part, here in parts_with_cwd(command, cwd):
        if here not in folders:
            folders[here] = cfg.norm_path(here or "")
        plain = argument_words(part)
        for i, w in enumerate(plain):
            while ends_a_group(w):
                w = w[:-1]
            plain[i] = w
        for w in dict.fromkeys(words(part) + plain):
            # --data=<path> and -Path:<path> carry the path after the = or the colon.
            pieces = [m.group(1) for m in re.finditer(r"^-[\w-]+[=:](.+)$", w)]
            if not w.startswith("-"):
                pieces.append(w)
            for piece in pieces:
                if (piece, here) not in checked:
                    checked.add((piece, here))
                    found.extend(word_reasons(piece, here, roots))
                    # More paths in one word: >overwrite/a.txt, Tools,Data and @('Tools','Data'). By name only: a table
                    # or a web page in a here-document holds thousands, too many to look up on disk. A folder that holds
                    # a guarded one doesn't count: code and patterns are full of Path(".") and (.).
                    joined = [p for p in re.split(r"(?<!\s)(?:[,<()]|>&?)+(?!\s)", piece) if p]
                    for name in joined if joined != [piece] else []:
                        n = cfg.norm_path(name, folders[here], resolve=False)
                        found.extend(filter(None, [cfg.guarded_reason(n, roots)]))
    text = cfg.expand(command)
    for version in dict.fromkeys((text, STRING_PREFIX.sub(r"\g<0> ", text))):   # as written, and r'\\..' as r '\\..'
        flat = version.replace("\\ ", " ").replace("\\", "/").replace("\"", "").replace("'", "")
        flat = re.sub(r"/+", "/", flat).lower()
        for label, rx in cfg.GUARDED_SHAPES:
            if rx.search(flat):
                found.append(label)
        for label, root in roots:
            if root and cfg.text_names_root(flat, root):
                found.append(label)
    return sorted(set(found))


# --------------------------------------------------------------------------------------------- checks

def damage_text(damaged):
    return "while a settings file is damaged (" + "; ".join(problem for _, problem in damaged) + ")"


def check_file_tool(tool_input, cwd, roots, damaged):
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not path:
        return
    reason = cfg.path_reason(path, cwd, roots)
    if reason:
        refuse(f"refused to change {path}, because it is in {reason}.")
    if damaged and not any(set(cfg.norm_forms(path, cwd)) & set(cfg.norm_forms(p, cwd)) for p, _ in damaged):
        refuse(f"refused to change {path} {damage_text(damaged)}.", FIX_SETTINGS)


# PowerShell's brackets around one variable in a string: "$($env:LOCALAPPDATA)\Starfield" is "${env:LOCALAPPDATA}\Starfield".
# Bash writes it "\$(\$env:LOCALAPPDATA)" in a double-quoted command for PowerShell. Only these two variables, because
# Bash's $($CMD) runs what CMD holds.
PS_BRACKETS = re.compile(r"\$\(\s*\\?\$(env:\w+|HOME)\s*\)", re.I)
# The two ways PowerShell puts a path together from two parts that stand in the text, with or without brackets around them:
# Join-Path $env:LOCALAPPDATA 'Starfield\Plugins.txt' and $env:LOCALAPPDATA + '\Starfield\Plugins.txt'. The brackets of a
# .Method(a + b) call are the call's own and stay.
QUOTED = r"\\?\"[^\"]*\"|'[^']*'"
JOIN_PART = rf"[ \t]++(?:-(?:Path|ChildPath)[ \t]++)?({QUOTED}|(?:\\?\$\{{[^{{}}]+\}}|[^\s\"'`(){{}}|;,&<>-])[^\s\"'`(){{}}|;,&<>]*+)"
PLUS_PART = rf"({QUOTED}|\\?\$(?:\{{[^{{}}]+\}}|[\w:]++))"
PS_JOINED = re.compile(rf"(?P<open>(?:\$|(?<!\w))\(\s*)?(?:\bJoin-Path{JOIN_PART}{JOIN_PART}(?!{JOIN_PART}|[ \t]+-)|"
                       rf"{PLUS_PART}\s*\+\s*{PLUS_PART})(?(open)\s*\))", re.I)


def join_paths(text):
    """The text with each path that PowerShell puts together (PS_JOINED) written as one quoted word, from the inside
    out: a part can be such a path itself, in brackets."""
    def one_word(m):
        _, a, b, _, c, d = m.groups()
        return '"' + re.sub("[\"']", "", f"{a}\\{b}" if a else c + d).rstrip("\\/") + '"'

    while (joined := PS_JOINED.sub(one_word, text)) != text:   # each round leaves fewer parts, so it ends
        text = joined
    return text


def check_shell(command, cwd, roots, tool, damaged):
    """Check the command as written, then as the shell will read it (shell_view); either one refusing refuses.
    PowerShell's curly quotes are straightened for both: they are quotes there, never plain text.
    When neither names a guarded place, look for one that PowerShell puts together from parts (join_paths), but not in
    a Bash command that doesn't start PowerShell: 'a' + 'b' is another language's text there. When one does, only a
    command that reads gets this far, whatever else it names."""
    command = PS_BRACKETS.sub(r"${\1}", ps_quotes(command, tool))
    texts = list(dict.fromkeys((command, shell_view(command, tool))))
    named = any([_check_shell_once(text, cwd, roots, damaged) for text in texts])   # a list, so both are checked
    if not named and (tool == "PowerShell" or re.search(r"\b(?:powershell|pwsh)\b", command, re.I)):
        for text in dict.fromkeys(map(join_paths, texts)):
            if text not in texts:
                _check_shell_once(text, cwd, roots, damaged)


def _check_shell_once(command, cwd, roots, damaged):
    """Refuse the command, or return whether it names a guarded place (or runs in one) and only reads."""
    if not command.strip():
        return False
    named = named_guarded_paths(command, cwd, roots)
    followed = parts_with_cwd(command, cwd)
    folders = {here: cfg.path_reason(here, None, roots) if here else None for here in {here for _, here in followed}}
    walked = [(part, here, folders[here]) for part, here in followed]
    cwd_reason = next((r for _, _, r in walked if r), None)
    cfg.log("data guard", f"cwd={cwd} command={command!r} named={named} working-folder={cwd_reason}")
    if named or cwd_reason:
        what = "names " + (", ".join(named) if named else f"{cwd_reason} (the working folder)")
        advice = "Commands that name these folders may only read them. " + ADVICE
    elif damaged:
        what, advice = "runs " + damage_text(damaged), FIX_SETTINGS
    else:
        return False
    # A backslash before a quote is an escaped quote in Bash but a plain backslash and a quote in PowerShell, so
    # the guard can't tell where quoted text starts and ends; refuse rather than guess.
    if re.search(r"\\[\"']", command):
        refuse(f"refused a command that {what} and has a backslash before a quote, which the guard can't "
               "read the same way in every shell. Drop the backslash (a folder path needs no trailing \\ before "
               "its closing quote).", advice)
    # PowerShell's backtick before a quote is an escaped quote; the guard's parsers would end the quoted text there.
    if re.search(r"`[\"']", command):
        refuse(f"refused a command that {what} and has a backtick before a quote, which the guard can't "
               "read the same way as PowerShell. Use the other kind of quote around that text instead.", advice)
    parts, flags = split_command(command)
    if "comment-quote" in flags:
        refuse(f"refused a command that {what} and has a # comment with an unpaired quote (an apostrophe "
               "such as mod's), so the guard can't tell where the next line starts. Take the quote out of the "
               "comment, or drop the comment.", advice)
    if "subst" in flags:
        refuse(f"refused a command that {what} and runs a command inside it ($(...), backticks or <(...)), "
               "which the guard can't check.", advice)
    for part, here, _ in walked:
        why = part_is_read_only(part, here, roots)
        if why:
            refuse(f"refused a command that {what}: in the part `{cfg.one_line(part, 300)}`, {why}.", advice)
    # Inside a guarded folder, a tool's default output lands there too, so only the plain commands pass,
    # whether or not the command also names a guarded path.
    for part, _, reason in walked:
        name, _ = program_and_args(words(part))
        if reason and name not in READ_ONLY_PLAIN and name not in CD_COMMANDS:
            refuse(f"refused `{cfg.one_line(part, 300)}`: the working folder is in {reason}, and the tool's default output "
                   "would land there. Run it from your project folder instead.")
        if damaged and name not in READ_ONLY_PLAIN:
            refuse(f"refused `{cfg.one_line(part, 300)}` {damage_text(damaged)}: the tool can write its output into a "
                   "folder that file names.", FIX_SETTINGS)
    return bool(named or cwd_reason)


def main():
    cfg.use_utf8_stderr()
    try:
        data = cfg.read_hook_input()
        tool, tool_input, cwd, text = cfg.hook_call(data, FILE_TOOLS | SHELL_TOOLS, FILE_TOOLS)
        settings, _, _ = cfg.load_settings(cwd)
        roots = cfg.guarded_roots(settings, cwd)
        if tool in FILE_TOOLS:
            check_file_tool(tool_input, cwd, roots, settings["damaged"])
        else:
            check_shell(text, cwd, roots, tool, settings["damaged"])
    except SystemExit:
        raise
    except Exception as e:  # fail closed: a guard that can't read the call refuses it
        sys.stderr.write(f"starfield-agent guard: could not check this call ({cfg.one_line(f'{type(e).__name__}: {e}')}), so it "
                         "was refused. Please report this at https://github.com/taosecurity/starfield-agent/issues "
                         "with the command; to work without the guard meanwhile, run /plugin and disable "
                         "starfield-agent.\n")
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
