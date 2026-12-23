"""Read and write a static Starfield model (.nif): one node, any number of external .mesh parts, one collision block.

  python -I sfnif.py info <file.nif>             parts, materials, mesh files and bounds
  python -I sfnif.py check-template <file.nif>   can this model lend its collision? (rebuilds it and compares bytes)

A template is a model with one mesh part and one simple collision block, about the size and shape of the new prop.
build() copies its collision, header text and BSXFlags; the rest is written new. 1 unit is 1 metre and Z is up.

Exit code 0 OK, 1 the template can't be used, 2 unreadable.
"""

import struct
import sys
import zlib
from pathlib import Path

NONE = 0xFFFFFFFF
IDENTITY = struct.pack("<13f", 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 1)  # translation, rotation, scale
TEMPLATE_BLOCKS = ["NiNode", "BSXFlags", "bhkNPCollisionObject", "bhkPhysicsSystem", "BSGeometry",
                   "NiIntegerExtraData", "BSLightingShaderProperty"]
SPHERE, PARTS = 76, 129  # offsets in a BSGeometry block: bounds, and the first mesh entry


class NifError(Exception):
    pass


def u32(data, at):
    return struct.unpack_from("<I", data, at)[0]


class Nif:
    def __init__(self, data):
        try:
            self._read(data)
        except (struct.error, IndexError, ValueError, UnicodeDecodeError) as e:
            raise NifError(f"not a Starfield model this tool can read ({e})") from None

    def _read(self, data):
        def string(at):
            n = u32(data, at)
            if at + 4 + n > len(data):
                raise ValueError("a string runs past the file")
            return data[at + 4:at + 4 + n].decode("latin1"), at + 4 + n

        at = data.index(b"\n") + 1
        self.first_line = data[:at]
        if not self.first_line.startswith(b"Gamebryo File Format, Version 20.2.0.7"):
            raise ValueError("wrong first line")
        self.fixed = data[at:at + 17]  # version, byte order, user version, block count, Bethesda version
        if u32(data, at + 13) < 172:
            raise ValueError("an older game's model")
        count = u32(data, at + 9)
        at += 17
        start = at
        at += 1 + data[at] + 4
        for _ in range(2):
            at += 1 + data[at]
        self.export_info = data[start:at]
        types, n = [], struct.unpack_from("<H", data, at)[0]
        at += 2
        for _ in range(n):
            name, at = string(at)
            types.append(name)
        index = struct.unpack_from(f"<{count}H", data, at)
        at += 2 * count
        sizes = struct.unpack_from(f"<{count}I", data, at)
        at += 4 * count
        n = u32(data, at)
        at += 8
        self.strings = []
        for _ in range(n):
            name, at = string(at)
            self.strings.append(name)
        at += 4 + 4 * u32(data, at)
        self.blocks = []
        for t, size in zip(index, sizes):
            if at + size > len(data):
                raise ValueError("a block runs past the file")
            self.blocks.append((types[t & 0x7FFF], data[at:at + size]))
            at += size

    def block(self, kind):
        for name, body in self.blocks:
            if name == kind:
                return body
        raise NifError(f"no {kind} block")

    def parts(self):
        """One dict per BSGeometry block, in the form build() takes."""
        out = []
        for kind, b in self.blocks:
            if kind != "BSGeometry":
                continue
            if b[PARTS - 1] != 1:
                raise NifError("a part without an external .mesh file")
            indices, verts, flags, n = struct.unpack_from("<4I", b, PARTS)
            shader = self.blocks[u32(b, SPHERE + 44)][1]
            extra = self.blocks[u32(b, 8)][1]
            out.append({"name": self.strings[u32(b, 0)], "material": self.strings[u32(shader, 0)],
                        "mesh": b[PARTS + 16:PARTS + 16 + n].decode("latin1"), "indices": indices, "verts": verts,
                        "flags": flags, "sphere": struct.unpack_from("<4f", b, SPHERE),
                        "box": struct.unpack_from("<6f", b, SPHERE + 16), "xform": b[20:72],
                        "material_id": u32(extra, 4)})
        return out

    def bounds(self):
        parts = self.parts()
        if any(p["xform"] != IDENTITY for p in parts):
            raise NifError("a part is moved or turned inside the model, so its bounds need the node's transform")
        lo = [min(p["box"][i] - p["box"][i + 3] for p in parts) for i in range(3)]
        hi = [max(p["box"][i] + p["box"][i + 3] for p in parts) for i in range(3)]
        return lo, hi


def material_id(path):
    """The MaterialID number: CRC-32 of the lower-case path, without the usual inversions."""
    return zlib.crc32(path.lower().encode("latin1"), NONE) ^ NONE


def build(template, name, parts, node_xform=IDENTITY):
    """parts: dicts with name, material (Materials\\...\\x.mat), mesh (path below geometries, no .mesh), indices,
    verts, lo and hi. The dicts from Nif.parts() work too."""
    strings, blocks = [], []

    def s(text):
        if text not in strings:
            strings.append(text)
        return strings.index(text)

    children = [4 + 3 * k for k in range(len(parts))]
    blocks.append(("NiNode", struct.pack("<5I", s(name), 1, 1, NONE, 14) + node_xform
                   + struct.pack(f"<{2 + len(children)}I", 2, len(children), *children)))
    blocks.append(("BSXFlags", struct.pack("<I", s("BSX")) + template.block("BSXFlags")[4:]))
    for kind in ("bhkNPCollisionObject", "bhkPhysicsSystem"):
        blocks.append((kind, template.block(kind)))
    for k, p in zip(children, parts):
        if "box" in p:
            sphere, box = p["sphere"], p["box"]
        else:
            centre = [(a + b) / 2 for a, b in zip(p["lo"], p["hi"])]
            half = [(b - a) / 2 for a, b in zip(p["lo"], p["hi"])]
            sphere, box = (*centre, sum(x * x for x in half) ** 0.5), (*centre, *half)
        path = p["mesh"].encode("latin1")
        blocks.append(("BSGeometry", struct.pack("<5I", s(p["name"]), 1, k + 1, NONE, 14) + p.get("xform", IDENTITY)
                       + struct.pack("<I10f3I", NONE, *sphere, *box, NONE, k + 2, NONE)
                       + b"\1" + struct.pack("<4I", p["indices"], p["verts"], p.get("flags", 64), len(path))
                       + path + b"\0\0\0"))
        blocks.append(("NiIntegerExtraData", struct.pack(
            "<2I", s("MaterialID"), p.get("material_id", material_id(p["material"])))))
        blocks.append(("BSLightingShaderProperty", struct.pack("<3I", s(p["material"]), 0, NONE)))

    types = list(dict.fromkeys(kind for kind, _ in blocks))
    fixed = bytearray(template.fixed)
    struct.pack_into("<I", fixed, 9, len(blocks))
    out = bytearray(template.first_line + fixed + template.export_info + struct.pack("<H", len(types)))
    for kind in types:
        out += struct.pack("<I", len(kind)) + kind.encode("latin1")
    out += b"".join(struct.pack("<H", types.index(kind)) for kind, _ in blocks)
    out += b"".join(struct.pack("<I", len(body)) for _, body in blocks)
    out += struct.pack("<2I", len(strings), max(map(len, strings)))
    for text in strings:
        out += struct.pack("<I", len(text)) + text.encode("latin1")
    return bytes(out + struct.pack("<I", 0) + b"".join(body for _, body in blocks) + struct.pack("<2I", 1, 0))


def check_template(data):
    """None when the model can lend its collision, else the reason it can't."""
    nif = Nif(data)
    kinds = [kind for kind, _ in nif.blocks]
    if kinds != TEMPLATE_BLOCKS:
        return "its blocks are " + ", ".join(kinds) + "; this tool needs " + ", ".join(TEMPLATE_BLOCKS)
    node = nif.block("NiNode")
    if build(nif, nif.strings[u32(node, 0)], nif.parts(), node[20:72]) != data:
        return "rebuilding it gave different bytes, so it holds something this tool doesn't know"
    return None


def main(argv):
    if len(argv) != 2 or argv[0] not in ("info", "check-template"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        data = Path(argv[1]).read_bytes()
        if argv[0] == "check-template":
            reason = check_template(data)
            print(f"RESULT: {'NOT USABLE, ' + reason if reason else 'OK, rebuilt byte for byte'}")
            return 1 if reason else 0
        nif = Nif(data)
        for p in nif.parts():
            print(f"{p['name']}: {p['indices'] // 3} triangles, {p['verts']} vertices, {p['material']}")
            print(f"  geometries\\{p['mesh']}.mesh")
        lo, hi = nif.bounds()
        print("size in cm: " + " x ".join(f"{(b - a) * 100:.1f}" for a, b in zip(lo, hi)))
        return 0
    except (NifError, OSError) as e:
        print(f"sfnif: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
