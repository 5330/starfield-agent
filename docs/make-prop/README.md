# A new Starfield prop, made by script

Claude made this tool for my mod and got it into the game without me opening the Creation Kit. This branch turns that into a `make-prop` skill with its tools. Take all of it, part of it or none.

![The tuning driver in Starfield, photo mode](ingame.jpg)

*In Starfield, photo mode, on its first load. It replaced a vanilla screwdriver.*

**Start here:** [the make-prop skill](../../skills/make-prop/SKILL.md), then [tools/props](../../tools/props) and its [example prop](../../tools/props/example_tuning_driver.py).

## How it went

1. **Model.** A Python script builds the tool in Blender with no window open. Claude rendered it, looked at the pictures and fixed what it saw: a cropped tip, lights that looked stuck on, and glow that washed out to white.
2. **Read a real one.** It took the vanilla screwdriver's `.nif` apart and rebuilt it until all 11,275 bytes matched. After that, it could write its own.
3. **Export.** One `.mesh` file for each of the seven materials, all Bethesda's own, so there are no new textures. [Starfield Geometry Bridge](https://github.com/SesamePaste233/StarfieldMeshConverter) writes the mesh files.
4. **Point the record at it.** One record out of 828 changed: its model path and its bounds.
5. **Back up, install, look.** The old plugin was copied first. Then a new game, one console command, and there it was.

| Screen and dial | Tuning fork tip |
|---|---|
| ![Blender render of the screen and dial](dial.jpg) | ![Blender render of the fork tip](tip.jpg) |

## What's inside the model file

The two tools are nearly the same size, so the screwdriver's collision fits.

| Block | Where it comes from |
|---|---|
| `NiNode` | written new: the name and the list of parts |
| `BSXFlags` | copied from the screwdriver |
| `bhkNPCollisionObject` | copied: links the collision to the model |
| `bhkPhysicsSystem` | copied: the collision itself |
| `BSGeometry` | written new, one per material: bounds and the path to the `.mesh` file |
| `NiIntegerExtraData` | written new, one per material: a CRC-32 of the material's lower-case path |
| `BSLightingShaderProperty` | written new, one per material: the `.mat` path |

## What was checked

- The self-test passes, including 10 new tests that use only made-up files.
- This branch's exporter makes the same model files, byte for byte, as the ones seen in the game.
- sf-pex-tools' `model_render.py`, which shares no code with the exporter, reads the prop and draws it (below): 7 parts, 7,904 triangles.
- The guard hook allows the extract command as the skill writes it.

![Four views drawn by model_render.py](model_render.png)

## What isn't proven yet

- The prop has been seen in the game, but using it isn't confirmed yet. That is the real test of the borrowed collision.
- One prop, on one PC, with Blender 5.3.1. The Blender exporter has no automatic test, and packing the result with sf-mod-build hasn't been tried.
- There are no lighter versions for distance, and 7,904 triangles is a lot next to the screwdriver's 354.
- Only simple objects work: one block of collision, nothing that bends or moves.

## Also in this branch

- `tools/plugin/plugin_records.py` lists, shows and compares records, and points one record at a model without touching any other record's bytes.
- The README says what a first build needs beyond Python, and that newer tool versions are fine.

## What else we're building

These are **not in this branch**. They're Python and Papyrus tools from the same mod, and they still need cleaning up before anyone else can use them. Want any of them?

- **New records:** add records to a plugin and leave the groups it doesn't edit byte for byte as they were.
- **Terminals:** write terminal menus and pages, including rows that a script fills in during play.
- **Dialogue:** add lines to a companion's dialogue wheel, answered by the character's own recorded lines, and search the game for lines that fit.
- **Quick start:** a tiny dev plugin that skips the intro, so a new game begins at the New Atlantis spaceport.
- **Test setups:** one console command puts you at the right story stage with the right items, and guided tests show one step at a time on screen.
- **Data tables:** outpost resources and the star map, turned into Papyrus scripts.
- **Watch face:** rebuild the HUD watch from the game's own menu files with a patch.

## Questions for you

1. **Is borrowed collision OK by your rules?** The exported `.nif` carries a block copied from Bethesda's model. This branch contains no such file, and the skill tells the user before a release.
2. **Could the guard let PapyrusCompiler read `Data\Scripts\Source`** when it writes somewhere else? 0.4.4 refuses it.
3. **Would you take an allowlist?** My workflow installs straight into `Data`, so the guard stops every install step. I left the guard alone, because loosening it should be your decision.
4. **Which of the tools above would you want, if any?** I'd clean those up first.
