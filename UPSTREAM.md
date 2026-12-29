# Vehicle Forge in this repository

The folder `engine` is [Vehicle Forge](https://github.com/zexrox/vehicle-forge) by zexrox, GPL-3.0-only, at revision
`08246b9cc8b062ef3d542cd7403f879e65134fc0` from 24 December 2026. Every file is byte for byte the same as there, except for
the ones below. They were changed from 24 to 27 December 2026 for Astra XO Modkit.

## Changed files

| File in `engine` | What changed |
| --- | --- |
| `compiler/complex_drawable.py` | Uses the detail levels of `compiler/detail.py` when a project asks for them, also when a middle or far version vanishes because everything in it is smaller than the allowed error. Parts exported in tiny units no longer count as flat. Imports get proper damage records, see the next row. Imported wheels: see “The wheel corrections” |
| `compiler/native_materials.py`, `compiler/automotive.py` | Clean materials, and a new role `film` for a picture on a window. See “The materials” |
| `compiler/donor_deformation.py` | Body, glass and lamps take their damage records from their own joint of the donor. Before, they could inherit those of a door and swing with it after a light impact (found by T3ddyGrahams, [pull request 29](https://github.com/zexrox/vehicle-forge/pull/29)). The search is faster, with the same result |
| `compiler/complex_drawable.py`, `research/import_reference_vehicle.py`, `research/startup_package.py` | Every corner gets the eight bytes that belong to its material (`CORNERS`), not those of the donor's first corner, which made the light flat. The version for across the street is a lighter one (`detail.lower`). Every package says how it was built (`LOOK`) |
| `compiler/dents.py` (new), `compiler/donor_deformation.py` | Every corner has its own place in the damage cage. Before, it was the one of the nearest corner of the donor |
| `compiler/automotive.py`, `compiler/native_materials.py`, `compiler/vehicle_lighting.py` | A new role `lamp`: the glass of a lamp hangs on its joint and says which lamp it is, so that the game can switch it |
| `compiler/glb_geometry.py` | Reads numbers in one call, about ten times faster, with the same result |
| `compiler/light_assignments.py` | Reads each part and picture once instead of once per lamp. New: `prepared()` for cars that bring their burning lamps as surfaces of their own |
| `compiler/emitter_layout.py` | Takes the places of such prepared lamps |
| `compiler/material_pixels.py`, `compiler/vehicle_lighting.py` | Faster search for lamps, with the same result |
| `research/import_reference_vehicle.py` | Uses `prepared()` |
| `studio/viewport.py`, `fit_scene.py`, `import_rules.py`, `occupant_pose.py`, `offline_passenger.py` | Two helpers moved to `studio/scene_arrays.py`, so that measuring a car no longer needs Qt and OpenGL |
| `studio/gta5_convert.py` | A GTA 5 car whose file has no wheels of its own for the back gets those of the front there, as in GTA 5. Before, its hubs at the back were guessed. A wheel taken from the other side is turned half around, or its rim would show its back. Liveries: the second diffuse picture of a paint (signs of the dictionary by their number, or the files a carcols.meta names VMT_LIVERY_MOD) is written beside the model as `skin-*.png` and listed in `extras.liveries`. Those files are no cars of their own any more. A car without a livery comes out to the byte as before |
| `studio/gta5_archive.py` | Also reads `.lua` files, where FiveM mods name their liveries |
| `tools/setup_sources.py` | Takes the in-game menu from `tools/companion`. Asks for a launcher's version by its number when no branch leads to it any more |
| `tools/managed_git.py` | Says so when a source page is closed |
| `tests/test_donor_deformation.py`, `tests/test_emitter_layout.py` | Tests for the changes above |
| `vehicle_runtime/library.py` | A car can be taken out of the game although another installed one is damaged or outdated. Before, one bad car blocked every way out |
| `vehicle_runtime/direct.py`, `families.py`, `core.py`, `processes.py`, `tight_pack.py` | Ours. The original launcher in a private copy with cars, who is who among the launchers, a small helper for it, the question what runs right now without `tasklist.exe`, and the start file packed on all cores |
| `vehicle_runtime/forge_package.py`, `stock_vfs.py`, `layered_startup.py` | From Vehicle Forge `b1e9ac99`: the package of Vise Forge (shortened from `player.py`) with the newer core and menu of VISE 1.2.0 over it, the cars as loose files, and what is added to the game's list. The last two are unchanged |
| `vehicle_runtime/startup.py`, `runners.py`, `reference_host.py`, `runner_storage.py`, `game_environment.py`, `tools/build_runner.py` | Know the private copies, and ask `processes.py` what runs |
| `vehicle_runtime/runner_storage.py` | Hands over everything the launcher's own window does, by the rules in the source of Vodka 0.9: settings, budgets, frame generation by the graphics card. “Auto” means the same as there. The keys come from the file the launcher uses |
| `vehicle_runtime/game_environment.py`, `shared_game.py` | What a launcher writes beside the game, `bindings.ini` with the keys for example, is not a change of the game. The view gets a copy of the newest one before every start |
| `vehicle_runtime/game_files.py` (new) | Says which files are GTA VI. The game always has the same version here, so they are known. A launcher in the folder of the game with its saves, zips, pictures and tools are none of them: they don't go into the view and are not guarded. Links are followed, to folders and to single files, also to another drive |
| `vehicle_runtime/game_environment.py` | The view follows the folder. A file that was replaced gets its place again before the start (`mend`). A view that was deleted, or one of a folder the game has left, is made anew by the setup (`lost`, `release`), and the old one leaves the drive (`sweep`). Only names inside our own views are ever taken away, never a file of the person, and never its protection against writing (`unname` in `filesystem.py`) |
| `vehicle_runtime/filesystem.py`, `library.py` | Only a real link is a link (`leads_away`). Files in OneDrive, compressed ones and a drive that is connected as a folder carry the same mark in Windows and were refused |
| `vehicle_runtime/platform_support.py`, `studio/project.py`, `compiler/game_resources.py` | The engine's own folder may lie behind a link, for example when AppData was moved to another drive (`engine_home`) |
| `compiler/game_resources.py`, `local_game_resources.py`, `reference_data.py` | Any folder will do that has the game in it, or that lies in the game (`title_files`). A single big file may lie on another drive behind a link |
| `compiler/native_preflight.py` | A car may have no brake calipers, or none in the far tier. Only the four wheels have to be there |
| `studio/build_worker.py` | Makes no Play command and no window of LARP More Better for a private copy, the modkit starts those |
| `vehicle_runtime/launcher_link.py` | The helper behind the launcher's Play button remembers where it was made. It is made again when that place or the helper itself is gone |
| `vehicle_runtime/runners.py` | A damaged note about the chosen launcher, or a launcher that was removed, no longer blocks choosing another one |
| `vehicle_runtime/runner_storage.py` | “Start the game” works with a LARP More Better that was used before. It stopped with an error, because that launcher keeps its settings in a file of its own |
| `vehicle_runtime/reference_host.py` | Before the game starts, `modkit/ingame.py` may put the gadgets' plugin and their list into the prepared launcher, and the cars into the list of another menu. When that fails, the game starts without them |
| `studio/launcher_play.py` | Its message window uses the plain words of `modkit/words.py` |
| `.gitignore` | Lets Git keep the picture encoder, the only `.exe` that comes along |

## The materials

A new material is a copy of a native one, and the first native one of a family can be trim of the dashboard. Its bump picture, its dirt and its shine
(`fresnel` .75) were on every part of every car, and the colours looked washed out on the owner's photos of 27 December 2026. In
`compiler/native_materials.py` every copy now gets `fresnel` 0, `bumpiness` 0, a flat bump picture of our own and the pair of dirt and noise pictures that
the reference car wears on its clean parts (`neutral_overlay`). zexrox had corrected the same in his `main` at `b1e9ac99`, with `select_template` and
`neutral_auxiliary`. He also has real bump pictures and the game's own paint in two layers, which are not here yet. When you take over his version, take his file.

The role `film` is ours. The glass of the game (`standard_vehicle_glass`) draws no picture, so a picture on a window goes to `standard_vehicle`, which leaves
out what is see-through, and far away to the glass, because the far material would draw its empty parts. `modkit/garage/cutouts.py` prepares the picture.
`tests/test_neutral_materials.py` tests all of this.

## The wheel corrections

On 27 December 2026 the owner's car stood in the game with three wheels. zexrox had corrected the same things the night before. These parts of his
`main` at `b1e9ac99` are taken over, the rest of that version is not:

- `compiler/meshlet_buffer.py` and `compiler/native_palette.py` are his files. A joint above 255 needs two bytes, and bit 17 of the mesh header has to say so.
  Before, the front right wheel (joint 258) and the windshield (275) of every car, and every piece of its far version, were read from the wrong joint.
- `compiler/donor_deformation.py`: `wheel_bindings()`. Wheels and calipers own their damage records. Before, they belonged to the passenger door.
- `compiler/wheel_assembly.py` is new here and holds two functions of his file of that name. Right wheels roll with their spacer, on their socket they rolled backwards.
- `compiler/complex_drawable.py`: uses all that, and keeps each wheel round and centred on its own hub.
- `compiler/native_preflight.py`: his checks of the header, the owners and the joints, for packages that say `meshletJointRevision` 1. Older ones stay installed.
- `research/startup_family.py`, `startup_package.py`, `import_reference_vehicle.py`, `vehicle_runtime/startup.py`: the rims, tyres and brakes of the game car leave
  where a car brings its own. He finds out by their shape which ones those are. Here `modkit/garage/bake.py` names them in `config.wheel_components`.
- `tests/test_own_wheels.py` and a part of `tests/test_wheel_orientation.py` test it.

When you take over his next version, take his files. Then only `wheel_components` has to be handed to his `wheel_assembly.plan()`, because he stops the build for
wheels whose brakes don't fit, and somebody who plays with the sizes should get the car anyway.

## Added files

| File in `engine` | What it is |
| --- | --- |
| `compiler/detail.py` | Detail levels that keep the shape, made with meshoptimizer |
| `studio/scene_arrays.py` | The two helpers from `studio/viewport.py` |
| `tests/test_prepared_lamps.py` | Tests for the prepared lamps |
| `tools/companion/` | The source of the in-game menu Vise Forge with the frame rate fix, see its README |
| `tools/vehicle-texture-dictionary.exe` | The picture encoder, built by `tools/make_encoder.py` from the unchanged source in `compiler/texture_dictionary`, with its licences next to it |

## Left out

`research/historical`, `.github`, `.portwatch` and `AGENTS.md`. The modkit does not use them.

The download leaves out some more that only developers need: the engine's tests, example cars and screenshots. The list is in `tools/release.py`.

## How the modkit uses the engine

Everything goes through `modkit/engine.py`. A car is a normal Vehicle Forge project in the same folder, with one extra
part called `modkit` that the classic Studio ignores. For a build, `Car.prepare()` writes a copy with paint, decals,
parts, wheels and lamps worked into the 3D model, and hands it to the engine's own worker. The setup window for the launcher is the
one of Vehicle Forge.

## Taking over a new version

Git brings the changes of a newer Vehicle Forge into the folder and keeps ours. In the folder of this repository:

```
git fetch https://github.com/zexrox/vehicle-forge main
git diff --binary --output=new.patch 08246b9cc8b062ef3d542cd7403f879e65134fc0 FETCH_HEAD -- . :!research/historical :!.github :!.portwatch :!AGENTS.md
git apply --3way --directory=engine new.patch
```

The long number is the revision at the top of this file. `git apply` ends with an error when something could not be merged by itself.
That is normal: `git status` lists those files as `UU`, with both versions marked inside. Remove `new.patch` afterwards.

Then:

1. Solve the conflicts in the files above. If zexrox has fixed the same thing, take that version.
2. Run `tools/test_engine.py` and the tests in `tests`.
3. If `compiler/texture_dictionary` changed, run `tools/make_encoder.py`.
4. If Vise Forge got its own fix for the frame rate, or is not needed any more, remove `tools/companion` and the change in
   `tools/setup_sources.py`, and look at `modkit/menu.py`.
5. Write the new revision at the top of this file and into the command above.
