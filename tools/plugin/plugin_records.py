"""Small, byte-exact edits to a Starfield plugin (.esp or .esm), standard library only.

  python -I plugin_records.py list <plugin> [TYPE]
  python -I plugin_records.py show <plugin> <EditorID>
  python -I plugin_records.py diff <old plugin> <new plugin>
  python -I plugin_records.py set-model <plugin> <EditorID> <model path> --nif <file.nif> --out <new plugin>
  python -I plugin_records.py set-master <plugin> --out <new .esm>

set-model points one record at a model (MODL) and copies the model's bounds into OBND. A record that isn't edited
keeps its exact bytes. The input is never changed: --out must be a new file, outside the folders the plugin guards.
Records inside nested groups (cells, quests, worldspaces) can be listed, shown and compared, not edited.

Exit code 0 done (diff: identical), 1 diff found differences, 2 refused or unreadable.
"""

import argparse
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT / "hooks"), str(ROOT / "tools" / "props")]
import sfmod_config as cfg  # noqa: E402

COMPRESSED, MASTER = 0x40000, 0x1
HEAD = 24  # record and group headers are both 24 bytes


class PluginError(Exception):
    pass


def subrecords(body):
    out, at, big = [], 0, None
    while at < len(body):
        if at + 6 > len(body):
            raise PluginError("a subrecord header is cut short")
        sig, size = body[at:at + 4], struct.unpack_from("<H", body, at + 4)[0]
        at += 6
        if big is not None:
            size, big = big, None
        if at + size > len(body):
            raise PluginError(f"subrecord {sig!r} runs past its record")
        if sig == b"XXXX":  # the next subrecord is over 64 KB; its size is here
            big = struct.unpack_from("<I", body, at)[0]
        else:
            out.append([sig, body[at:at + size]])
        at += size
    return out


def pack(subs):
    out = bytearray()
    for sig, value in subs:
        if len(value) > 0xFFFF:
            out += b"XXXX" + struct.pack("<HI", 4, len(value)) + sig + b"\0\0" + value
        else:
            out += sig + struct.pack("<H", len(value)) + value
    return bytes(out)


class Record:
    def __init__(self, data, at, end, path):
        self.at, self.path = at, path
        size, self.flags, self.form_id = struct.unpack_from("<3I", data, at + 4)
        self.end = at + HEAD + size
        if self.end > end:
            raise PluginError(f"the record at {at} runs past its group")
        self.type = data[at:at + 4].decode("latin1")
        self.header = data[at:at + HEAD]
        self.raw = data[at + HEAD:self.end]

    @property
    def body(self):
        if not self.flags & COMPRESSED:
            return self.raw
        try:
            return zlib.decompress(self.raw[4:])
        except zlib.error as e:
            raise PluginError(f"record {self.form_id:08X} can't be unpacked: {e}") from None

    @property
    def editor_id(self):
        for sig, value in subrecords(self.body):
            if sig == b"EDID":
                return value.rstrip(b"\0").decode("latin1")
        return ""


class Plugin:
    def __init__(self, data):
        if data[:4] != b"TES4" or len(data) < HEAD:
            raise PluginError("not a plugin (no TES4 header)")
        self.data = data
        self.records = []
        start = HEAD + struct.unpack_from("<I", data, 4)[0]
        if start > len(data):
            raise PluginError("the TES4 header runs past the file")
        self._walk(start, len(data), ())

    def _walk(self, at, end, groups):
        while at < end:
            if at + HEAD > end:
                raise PluginError(f"a header at {at} is cut short")
            if self.data[at:at + 4] == b"GRUP":
                size = struct.unpack_from("<I", self.data, at + 4)[0]
                if size < HEAD or at + size > end:
                    raise PluginError(f"the group at {at} has a wrong size")
                if len(groups) > 32:
                    raise PluginError("groups are nested too deep")
                self._walk(at + HEAD, at + size, groups + (at,))
                at += size
            else:
                record = Record(self.data, at, end, groups)
                self.records.append(record)
                at = record.end

    def find(self, editor_id):
        hits = [r for r in self.records if r.editor_id.lower() == editor_id.lower()]
        if len(hits) != 1:
            raise PluginError(f"{len(hits)} records have the EditorID {editor_id!r}")
        return hits[0]

    def replace(self, record, subs):
        """The plugin's bytes with one record's subrecords replaced and its group's size fixed."""
        if len(record.path) != 1:
            raise PluginError(f"{record.type} {record.editor_id} is in a nested group; this tool doesn't edit those")
        body = pack(subs)
        header = bytearray(record.header)
        struct.pack_into("<2I", header, 4, len(body), record.flags & ~COMPRESSED)
        out = bytearray(self.data)
        out[record.at:record.end] = header + body
        group = record.path[0]
        size = struct.unpack_from("<I", self.data, group + 4)[0]
        struct.pack_into("<I", out, group + 4, size + len(header) + len(body) - (record.end - record.at))
        return bytes(out)


def set_model(data, editor_id, model, lo, hi):
    if not model.lower().endswith(".nif") or model.lower().startswith(("meshes\\", "meshes/")):
        raise PluginError("give the model path below meshes, such as MyMod\\MyProp.nif")
    plugin = Plugin(data)
    record = plugin.find(editor_id)
    subs = subrecords(record.body)
    for sig, value in ((b"MODL", model.replace("/", "\\").encode("latin1") + b"\0"),
                       (b"OBND", struct.pack("<6f", *lo, *hi))):
        hits = [s for s in subs if s[0] == sig]
        if len(hits) != 1:
            raise PluginError(f"{editor_id} has {len(hits)} {sig.decode()} subrecords, not one")
        if sig == b"OBND" and len(hits[0][1]) != 24:
            raise PluginError(f"{editor_id} has an OBND of {len(hits[0][1])} bytes, not 24")
        hits[0][1] = value
    return plugin.replace(record, subs)


def set_master(data):
    Plugin(data)
    out = bytearray(data)
    struct.pack_into("<I", out, 8, struct.unpack_from("<I", data, 8)[0] | MASTER)
    return bytes(out)


def diff(old, new):
    """(added, removed, changed) lists of (type, FormID, EditorID)."""
    a, b = ({(r.type, r.form_id): r for r in Plugin(d).records} for d in (old, new))

    def row(r):
        return r.type, r.form_id, r.editor_id
    return ([row(r) for k, r in b.items() if k not in a], [row(r) for k, r in a.items() if k not in b],
            [row(r) for k, r in b.items() if k in a and (a[k].body, a[k].flags) != (r.body, r.flags)])


def write_new(path, data):
    """Write a file that doesn't exist yet, outside the folders the guard hook protects."""
    path = Path(path)
    settings, _, _ = cfg.load_settings()
    reason = cfg.path_reason(str(path.absolute()), None, cfg.guarded_roots(settings))
    if reason:
        raise PluginError(f"{path} is in {reason}. Write to a project folder and install it with your mod manager")
    try:
        with open(path, "xb") as f:
            f.write(data)
    except FileExistsError:
        raise PluginError(f"{path} already exists; name a new file") from None


def text(value):
    plain = value.rstrip(b"\0")
    if plain and all(32 <= c < 127 for c in plain):
        return plain.decode("ascii")
    return value[:40].hex(" ") + (" ..." if len(value) > 40 else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list")
    p.add_argument("plugin")
    p.add_argument("type", nargs="?")
    p = sub.add_parser("show")
    p.add_argument("plugin")
    p.add_argument("editor_id")
    p = sub.add_parser("diff")
    p.add_argument("plugin")
    p.add_argument("new")
    p = sub.add_parser("set-model")
    p.add_argument("plugin")
    p.add_argument("editor_id")
    p.add_argument("model")
    p.add_argument("--nif", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("set-master")
    p.add_argument("plugin")
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        data = Path(args.plugin).read_bytes()
        if args.command == "list":
            for r in Plugin(data).records:
                if not args.type or r.type == args.type.upper():
                    print(f"{r.type} {r.form_id:08X} {r.editor_id}")
        elif args.command == "show":
            r = Plugin(data).find(args.editor_id)
            print(f"{r.type} {r.form_id:08X} {r.editor_id}")
            for sig, value in subrecords(r.body):
                print(f"  {sig.decode('latin1')} [{len(value)}] {text(value)}")
        elif args.command == "diff":
            groups = diff(data, Path(args.new).read_bytes())
            for name, rows in zip(("added", "removed", "changed"), groups):
                for kind, form_id, editor_id in rows:
                    print(f"{name} {kind} {form_id:08X} {editor_id}")
            print("RESULT: {} added, {} removed, {} changed".format(*map(len, groups)))
            return 1 if any(groups) else 0
        elif args.command == "set-model":
            import sfnif
            lo, hi = sfnif.Nif(Path(args.nif).read_bytes()).bounds()
            write_new(args.out, set_model(data, args.editor_id, args.model, lo, hi))
            print(f"RESULT: OK, {args.editor_id} uses {args.model} in {args.out}")
        else:
            write_new(args.out, set_master(data))
            print(f"RESULT: OK, {args.out} has the master flag")
    except (PluginError, OSError, struct.error, ValueError) as e:
        print(f"plugin_records: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
