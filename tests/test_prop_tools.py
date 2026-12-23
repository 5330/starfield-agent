"""Tests for tools/props/sfnif.py and tools/plugin/plugin_records.py. Every file is made here; none is the game's.

tools/props/export_prop.py runs only inside Blender and is not covered here.

Run: python -I tests/test_prop_tools.py   (or through selftest.py)
"""

import contextlib
import io
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "props"), str(ROOT / "tools" / "plugin")]
import plugin_records as pr  # noqa: E402
import sfnif  # noqa: E402

STEAM_DATA = r"C:\Program Files (x86)\Steam\steamapps\common\Starfield\Data"


def made_template():
    """A one-part model with a made-up collision block."""
    blocks = {"BSXFlags": struct.pack("<2I", 1, 66), "bhkNPCollisionObject": struct.pack("<IHII", 0, 128, 3, 0),
              "bhkPhysicsSystem": struct.pack("<I", 8) + b"made up!"}
    head = SimpleNamespace(first_line=b"Gamebryo File Format, Version 20.2.0.7\n",
                           fixed=struct.pack("<IBIII", 0x14020007, 1, 12, 0, 173),
                           export_info=b"\1\0" + struct.pack("<I", 3) + b"\1\0" + b"\1\0", block=blocks.__getitem__)
    return sfnif.build(head, "Made", [part("Made:0", (-1, -2, 0), (1, 2, 3))])


def part(name, lo, hi):
    return {"name": name, "material": "Materials\\Made\\Up.mat", "mesh": "a" * 20 + "\\" + "b" * 20,
            "indices": 36, "verts": 24, "lo": lo, "hi": hi}


def sub(sig, value):
    return sig + struct.pack("<H", len(value)) + value


def record(kind, form_id, body, flags=0):
    return kind + struct.pack("<3I", len(body), flags, form_id) + bytes(8) + body


def group(label, *content, kind=0):
    body = b"".join(content)
    return b"GRUP" + struct.pack("<I", 24 + len(body)) + label + struct.pack("<I", kind) + bytes(8) + body


def thing(name, model=b"Old\\Old.nif\0"):
    return sub(b"EDID", name + b"\0") + sub(b"OBND", bytes(24)) + sub(b"MODL", model) + sub(b"FNAM", b"\0\0")


def made_plugin():
    packed = thing(b"Packed")
    big = sub(b"EDID", b"Big\0") + b"XXXX" + struct.pack("<HI", 4, 70000) + b"DATA\0\0" + bytes(70000)
    return (record(b"TES4", 0, sub(b"HEDR", bytes(12)))
            + group(b"ACTI", record(b"ACTI", 0x01000801, thing(b"First")), record(b"ACTI", 0x01000802, thing(b"Second")),
                    record(b"ACTI", 0x01000803, struct.pack("<I", len(packed)) + zlib.compress(packed), 0x40000))
            + group(b"CELL", group(bytes(4), record(b"CELL", 0x01000804, thing(b"Nested")), kind=2))
            + group(b"MISC", record(b"MISC", 0x01000805, big)))


class Models(unittest.TestCase):
    def test_template_rebuilds_byte_for_byte(self):
        self.assertIsNone(sfnif.check_template(made_template()))

    def test_built_model_reads_back(self):
        data = sfnif.build(sfnif.Nif(made_template()), "Prop", [part("Prop:0", (-1, 0, 0), (1, 1, 1)),
                                                              part("Prop:1", (0, -3, 0.5), (0.5, 0, 4))])
        nif = sfnif.Nif(data)
        self.assertEqual([p["name"] for p in nif.parts()], ["Prop:0", "Prop:1"])
        self.assertEqual(nif.bounds(), ([-1, -3, 0], [1, 1, 4]))
        self.assertEqual(nif.block("bhkPhysicsSystem")[4:], b"made up!")
        self.assertIn("blocks", sfnif.check_template(data))  # two parts, so it can't be a template

    def test_material_id_ignores_case(self):
        self.assertEqual(sfnif.material_id("Materials\\A\\B.mat"), sfnif.material_id("materials\\a\\b.MAT"))
        # a path and number read from a model of the game
        self.assertEqual(sfnif.material_id("Materials\\SetDressing\\Tools\\ToolsKit_Group2.mat"), 0xDF3795E9)

    def test_damaged_model_is_refused(self):
        good = made_template()
        for bad in (b"", b"text\n", good[:60], good[:200], good[:-40], good.replace(b"20.2.0.7", b"20.2.0.8")):
            with self.assertRaises(sfnif.NifError):
                sfnif.Nif(bad)


class Plugins(unittest.TestCase):
    def setUp(self):
        self.data = made_plugin()

    def edit(self, name, model="My\\New.nif"):
        return pr.set_model(self.data, name, model, (-1, -2, 0), (1, 2, 3))

    def test_only_the_named_record_changes(self):
        for name in ("First", "Second", "Packed"):
            with self.subTest(name):
                new = self.edit(name)
                added, removed, changed = pr.diff(self.data, new)
                self.assertEqual((added, removed, [row[2] for row in changed]), ([], [], [name]))
                before, after = pr.Plugin(self.data), pr.Plugin(new)
                for a, b in zip(before.records, after.records):
                    if a.editor_id != name:
                        self.assertEqual((a.header, a.raw), (b.header, b.raw))
                subs = dict(pr.subrecords(after.find(name).body))
                self.assertEqual(subs[b"MODL"], b"My\\New.nif\0")
                self.assertEqual(struct.unpack("<6f", subs[b"OBND"]), (-1, -2, 0, 1, 2, 3))

    def test_long_subrecord_survives_packing(self):
        body = pr.Plugin(self.data).find("Big").body
        self.assertEqual(pr.pack(pr.subrecords(body)), body)

    def test_refusals(self):
        for name, model in (("Nested", "a.nif"), ("Nobody", "a.nif"), ("Big", "a.nif"), ("First", "a.mesh"),
                            ("First", "meshes\\a.nif")):
            with self.subTest(name=name, model=model), self.assertRaises(pr.PluginError):
                self.edit(name, model)

    def test_master_flag_is_one_bit(self):
        new = pr.set_master(self.data)
        self.assertEqual([i for i, (a, b) in enumerate(zip(self.data, new)) if a != b], [8])
        self.assertEqual(pr.set_master(new), new)

    def test_damaged_plugin_is_refused(self):
        for bad in (b"", b"TES4", b"GRUP" + bytes(40), self.data[:-10], self.data[:70]):
            with self.assertRaises(pr.PluginError):
                pr.Plugin(bad)

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pr.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new, nif = (Path(folder) / n for n in ("old.esp", "new.esp", "p.nif"))
            old.write_bytes(self.data)
            nif.write_bytes(made_template())
            args = ("set-model", old, "First", "My/New.nif", "--nif", nif, "--out", new)
            self.assertEqual(self.run_tool(*args)[0], 0)
            self.assertEqual(old.read_bytes(), self.data)
            self.assertEqual(self.run_tool("diff", old, new)[0], 1)
            self.assertEqual(self.run_tool("diff", old, old)[0], 0)
            code, _, err = self.run_tool(*args)
            self.assertEqual(code, 2)
            self.assertIn("already exists", err)
            code, _, err = self.run_tool("set-master", old, "--out", old)
            self.assertEqual((code, old.read_bytes()), (2, self.data))
            code, _, err = self.run_tool("set-master", old, "--out", STEAM_DATA + "\\made-up-name.esm")
            self.assertEqual(code, 2)
            self.assertIn("mod manager", err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
