# Vehicle Forge in Astra XO Modkit

This folder (`engine` in the tables below) is [Vehicle Forge](https://github.com/zexrox/vehicle-forge) by zexrox, GPL-3.0-only, at revision
`08246b9cc8b062ef3d542cd7403f879e65134fc0` from 24 December 2026. Every file is byte for byte the same as there, except for
the ones below. They were changed for Astra XO Modkit from 24 December 2026 on. The tables say why, the last section names every single one with its day.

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
| `studio/gta5_convert.py` | A GTA 5 car whose file has no wheels of its own for the back gets those of the front there, as in GTA 5. Before, its hubs at the back were guessed. A wheel taken from the other side is turned half around, or its rim would show its back. Liveries: the second diffuse picture of a paint (signs of the dictionary by their number, or the files a carcols.meta names VMT_LIVERY_MOD) is written beside the model as `skin-*.png` and listed in `extras.liveries`. Those files are no cars of their own any more. A car without a livery comes out to the byte as before. Tuning parts (29 December 2026): every other visibleMods entry of the car's kits (labels from a `.lua` or `.gxt2`, else the kind and a number) goes through the same reader as a piece of its own, on the joint its `bone` names (the other half of a `linkedModels` pair on the joint across), with `gta5Mod` beside it, listed in `extras.tuning`; parts whose file is missing or empty in `extras.unread`. A part that has the very same material as the car shares it. Pieces only a lower detail level has come along (`extras.lowerOnly`), a coarser copy of what is drawn already does not. Child drawables with only lower levels are read too. Tuning parts are no cars of their own any more. The `sirenSettings` a car's carvariations.meta names are read from its carcols.meta (`siren_settings`: beats a minute, colour and sequence of each lamp) for the police lights of the modkit |
| `studio/gta5_archive.py` | Also reads `.lua` and `.gxt2` files, where mods name their liveries and tuning parts |
| `tools/setup_sources.py` | Takes the in-game menu from `tools/companion`. Asks for a launcher's version by its number when no branch leads to it any more |
| `tools/managed_git.py` | Says so when a source page is closed |
| `tests/test_donor_deformation.py`, `tests/test_emitter_layout.py` | Tests for the changes above |
| `vehicle_runtime/library.py` | A car can be taken out of the game although another installed one is damaged or outdated. Before, one bad car blocked every way out |
| `vehicle_runtime/direct.py`, `families.py`, `core.py`, `processes.py`, `tight_pack.py` | Ours. The original launcher in a private copy with cars, who is who among the launchers, a small helper for it, the question what runs right now without `tasklist.exe`, and the start file packed on all cores |
| `vehicle_runtime/forge_package.py`, `stock_vfs.py`, `layered_startup.py` | From Vehicle Forge `b1e9ac99`: the package with the in-game part (shortened from `player.py`, since 31 December 2026 all of it from VISE 1.2.2), the cars as loose files, and what is added to the game's list. The last two are unchanged. Since 30 December 2026 it comes along in `tools/ingame/ingame-parts.zip` and nothing is fetched, and `download` has a second way through Windows |
| `studio/runner_setup.py`, `vehicle_runtime/compatibility.py`, `game_environment.py` | Say “in-game part” where a person reads it |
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
| `studio/build_worker.py`, `vehicle_runtime/reference_host.py` | One job reads the fingerprint of a file once while its path, size, date and file number stay the same (`remember_digests`). A start of the game read every installed car four times. `verified_snapshot` takes `library.digest`, so it gets the same one. Each job is a process of its own, so its first look still reads every byte |
| `vehicle_runtime/runner_dependencies.py` | `runtime_errors` checks each folder above the launcher's shader files once per call, not once for each of the hundreds of files. Every file is still checked itself |
| `vehicle_runtime/families.py`, `direct.py` | Ours. What a look into a program finds (its word, whether it is only a window) is kept in `program-looks.json` in the engine's home, by path, size and date, and `LOOKS` plus the code of the look. The first question about the launchers took ten seconds with 13 of them. The search for the word reads only the places where its endings stand, with the same answers. Fingerprints are never kept there |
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
| `compiler/detail.py` | Detail levels that keep the shape, made with meshoptimizer. Since the closed edition it takes the part reducer from `compiler/astra_reduce.py` beside it, no longer from the modkit |
| `compiler/astra_reduce.py` | The part reducer of Astra XO Modkit for the far versions, and its bridge to `bin/astra_mesh.dll`. Its source, with meshoptimizer and ufbx (MIT), is in `native/` of the download |
| `studio/scene_arrays.py` | The two helpers from `studio/viewport.py` |
| `tests/test_prepared_lamps.py` | Tests for the prepared lamps |
| `tools/companion/` | The source of the in-game menu Vise Forge with the frame rate fix, see its README |
| `tools/vehicle-texture-dictionary.exe` | The picture encoder, built by `tools/make_encoder.py` from the unchanged source in `compiler/texture_dictionary`, with its licences next to it |

## The program around it (closed edition)

In the closed edition Vehicle Forge is a program of its own in the folder `vehicle-forge`. The modkit never loads it into its own
process and it never loads the modkit; they talk over files and the command line. These files of ours are part of Vehicle Forge
there, GPL-3.0-only like it:

| File | What it is |
| --- | --- |
| `run.py` | The command line: one command with a JSON file in and out, `serve` for many questions over one line of JSON each way, `menu`, `setup` |
| `answers.py` | The list of engine functions `serve` answers by name, nothing else can be asked |
| `astra_menu.py` | Builds the quick in-game menu from `tools/companion` and swaps it in a launcher prepared with the original Vehicle Forge |
| `astra_setup.py` | The setup window in the modkit's colours. What only the modkit knows it asks `python -m modkit.setup_help` |
| `studio/launcher_play.py`, `vehicle_runtime/reference_host.py` | Ask the modkit as a program (`python -m modkit.words`, `python -m modkit.ingame before-start`) instead of loading it |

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

## Every changed file

Counted from the day the engine came into this project (25 December 2026). What was changed the day before is in the table above. Made by a program, so that nothing is left out.

| File | | Last change | What it does |
| --- | --- | --- | --- |
| `compiler/anchors.py` | new | 2026-12-30 | The model of a car that bends in a crash |
| `compiler/astra_reduce.py` | new | 2026-12-29 | reduce_part(): indices of a simplified part. |
| `compiler/automotive.py` | changed | 2026-12-29 |  |
| `compiler/build_events.py` | changed | 2026-12-29 |  |
| `compiler/collision.py` | new | 2026-12-29 | The invisible shape of a car |
| `compiler/complex_drawable.py` | changed | 2026-12-30 |  |
| `compiler/dents.py` | new | 2026-12-30 | Where every corner of a car lies in the cage the game bends when it hits something (Astra XO Modkit, GPL-3.0-only). |
| `compiler/detail.py` | changed | 2026-12-29 |  |
| `compiler/donor_deformation.py` | changed | 2026-12-29 |  |
| `compiler/emitter_layout.py` | changed | 2026-12-29 |  |
| `compiler/exhaust_pose.py` | new | 2026-12-28 | Where the game lets a car breathe out (Astra XO Modkit). |
| `compiler/finishes.py` | new | 2026-12-29 | The finishes of the game, by their names (Astra XO Modkit). |
| `compiler/foremost.py` | new | 2026-12-29 | How the parts of a car lie in its file (Astra XO Modkit, GPL-3.0-only). |
| `compiler/game_resources.py` | changed | 2026-12-28 |  |
| `compiler/glb_geometry.py` | changed | 2026-12-29 |  |
| `compiler/handling_catalog.py` | changed | 2026-12-31 |  |
| `compiler/handling_info.py` | changed | 2026-12-25 |  |
| `compiler/joint_pose.py` | changed | 2026-12-31 |  |
| `compiler/local_game_resources.py` | changed | 2026-12-28 |  |
| `compiler/meshlet_buffer.py` | changed | 2026-12-29 |  |
| `compiler/native_materials.py` | changed | 2026-12-30 |  |
| `compiler/native_palette.py` | changed | 2026-12-27 |  |
| `compiler/native_preflight.py` | changed | 2026-12-31 |  |
| `compiler/own_lamps.py` | new | 2027-01-01 | Astra XO Modkit |
| `compiler/panels.py` | changed | 2026-12-29 |  |
| `compiler/patience.py` | new | 2026-12-29 | A virus scanner looks into every new file for a moment, and as long as it does Windows lets nobody move the folder (Astra XO Modkit, GPL-3.0-only). |
| `compiler/position_buffer.py` | changed | 2026-12-29 |  |
| `compiler/reference_data.py` | changed | 2026-12-28 |  |
| `compiler/running_gear.py` | new | 2026-12-30 | The wheels a car really rolls on, and the joints it really turns (Astra XO Modkit). |
| `compiler/seat_group.py` | changed | 2026-12-31 |  |
| `compiler/snug.py` | new | 2026-12-29 | The invisible shapes of a car lie on what one sees of it (Astra XO Modkit, GPL-3.0-only). |
| `compiler/surface_frame.py` | changed | 2026-12-29 |  |
| `compiler/under_joints.py` | new | 2026-12-30 | The joints of the suspension of the game's cars |
| `compiler/vehicle_glass.py` | changed | 2026-12-29 |  |
| `compiler/vehicle_lighting.py` | changed | 2026-12-29 |  |
| `compiler/vehicle_paint.py` | changed | 2026-12-29 |  |
| `compiler/vertex_attributes.py` | changed | 2026-12-29 |  |
| `compiler/wear.py` | new | 2026-12-29 | Where every spot of a car lies on its map for dirt, water and damage (Astra XO Modkit, GPL-3.0-only). |
| `compiler/wheel_assembly.py` | new | 2026-12-27 | Which joint carries an imported wheel, and which of the donor's own wheel parts it replaces. |
| `compiler/wheel_part.py` | new | 2027-01-01 | A wheel by itself, for the cars of the game (Astra XO Modkit, GPL-3.0-only). |
| `docs/MICROSOFT-RUNTIME.txt` | new | 2026-12-27 |  |
| `research/component_catalog.py` | changed | 2026-12-29 |  |
| `research/import_reference_vehicle.py` | changed | 2026-12-29 |  |
| `research/startup_family.py` | changed | 2026-12-31 |  |
| `research/startup_package.py` | changed | 2026-12-31 |  |
| `studio/build_worker.py` | changed | 2027-01-01 |  |
| `studio/gta5_archive.py` | changed | 2026-12-31 |  |
| `studio/gta5_convert.py` | changed | 2026-12-31 |  |
| `studio/launcher_play.py` | changed | 2026-12-29 |  |
| `studio/project.py` | changed | 2027-01-01 |  |
| `studio/runner_setup.py` | changed | 2026-12-30 |  |
| `tests/test_anchors.py` | new | 2026-12-30 | Everything that hangs in the damage cage of a finished car is where the cage says, like in the Phoenix |
| `tests/test_bike_joints.py` | new | 2027-01-01 | The joints of a motorbike (Astra XO Modkit) |
| `tests/test_collision.py` | new | 2026-12-29 | Walls, bullets and people hit the shape of the car that is drawn, not the Phoenix's (Astra XO Modkit). |
| `tests/test_dents.py` | new | 2026-12-30 | Every vertex of a car has a place of its own in the cage the game bends in a crash (Astra XO Modkit). |
| `tests/test_donor_deformation.py` | changed | 2026-12-29 |  |
| `tests/test_donor_profiles.py` | changed | 2026-12-25 |  |
| `tests/test_exhaust_pose.py` | new | 2026-12-28 | Smoke, flames and nitrous out of the car's own pipes |
| `tests/test_fast_geometry.py` | new | 2026-12-29 | The geometry of a car is made for whole arrays at once since 29 December 2026 (Astra XO Modkit). |
| `tests/test_foremost.py` | new | 2026-12-29 | A car lies in its file in groups of at most 30 parts, what one sees most of first (Astra XO Modkit) |
| `tests/test_frame_bits.py` | new | 2026-12-28 | The normal of every corner says which way the picture runs over the surface. |
| `tests/test_game_environment.py` | changed | 2026-12-28 |  |
| `tests/test_game_files.py` | new | 2026-12-28 | Which files are the game's, and what counts as a link (Astra XO Modkit). |
| `tests/test_gta5_import.py` | changed | 2026-12-31 |  |
| `tests/test_handling_catalog.py` | changed | 2026-12-29 |  |
| `tests/test_lamp_table.py` | new | 2026-12-29 | The table of lamps every car has beside its joints, component_catalog.place_lamps. |
| `tests/test_launch_prepared.py` | changed | 2026-12-31 |  |
| `tests/test_launcher_link.py` | changed | 2026-12-27 |  |
| `tests/test_marks.py` | new | 2026-12-29 | Bullet holes, scratches and paint stay on a car of ours (Astra XO Modkit). |
| `tests/test_neutral_materials.py` | new | 2026-12-28 | Our materials are neutral at every distance. |
| `tests/test_occupant_targets.py` | changed | 2026-12-29 |  |
| `tests/test_own_lamps.py` | new | 2027-01-01 | Lamps of our own in the game's own tables, own_lamps. |
| `tests/test_own_wheels.py` | new | 2026-12-27 | Imported wheels |
| `tests/test_panels.py` | changed | 2026-12-29 |  |
| `tests/test_patience.py` | new | 2026-12-29 | A finished car is moved to its place although a virus scanner still looks into it |
| `tests/test_private_handling.py` | changed | 2026-12-25 |  |
| `tests/test_runner_storage.py` | changed | 2026-12-31 |  |
| `tests/test_running_gear.py` | new | 2026-12-30 | The wheels a car rolls on and the joints it turns |
| `tests/test_smooth_light.py` | new | 2026-12-28 | The light on a car is smooth, its glass has its colour and its lamps their power (Astra XO Modkit). |
| `tests/test_snug.py` | new | 2026-12-29 | The invisible shapes of a car lie on what one sees of it (snug.py) |
| `tests/test_staging.py` | changed | 2027-01-01 |  |
| `tests/test_texture_jobs.py` | new | 2026-12-29 | The picture converters run side by side (build_events.start_tool). |
| `tests/test_vehicle_glass.py` | changed | 2026-12-29 |  |
| `tests/test_wear.py` | new | 2026-12-29 | The map for dirt, water and damage |
| `tests/test_wheel_orientation.py` | changed | 2026-12-27 |  |
| `tools/build_runner.py` | changed | 2026-12-27 |  |
| `tools/ingame/LICENSES.txt` | new | 2026-12-31 |  |
| `tools/ingame/astraxo-first.cpp` | new | 2026-12-31 |  |
| `tools/ingame/astraxo-first.dll` | new | 2026-12-31 |  |
| `tools/ingame/ingame-parts.zip` | new | 2026-12-30 |  |
| `tools/runner_dependencies.py` | changed | 2026-12-27 |  |
| `tools/setup_sources.py` | changed | 2026-12-27 |  |
| `vehicle_runtime/compatibility.py` | changed | 2026-12-30 |  |
| `vehicle_runtime/core.py` | new | 2026-12-27 | The few helpers that the files taken over from Vehicle Forge's newer runtime ask for (Astra XO Modkit). |
| `vehicle_runtime/direct.py` | new | 2027-01-01 | The original launcher, exactly as it is, with cars (Astra XO Modkit). |
| `vehicle_runtime/families.py` | new | 2027-01-01 | Who is who among the launchers, and where each keeps its saves and settings (Astra XO Modkit). |
| `vehicle_runtime/filesystem.py` | changed | 2026-12-28 |  |
| `vehicle_runtime/forge_package.py` | new | 2026-12-31 | What brings cars into the game |
| `vehicle_runtime/game_environment.py` | changed | 2026-12-30 |  |
| `vehicle_runtime/game_files.py` | new | 2026-12-28 | Which files are GTA VI, and where they really lie (Astra XO Modkit). |
| `vehicle_runtime/launcher_link.py` | changed | 2026-12-30 |  |
| `vehicle_runtime/layered_startup.py` | new | 2026-12-30 | Additive XML instructions for the official VISE VFS patch engine. |
| `vehicle_runtime/library.py` | changed | 2026-12-30 |  |
| `vehicle_runtime/local_pairing.py` | changed | 2026-12-28 |  |
| `vehicle_runtime/package_storage.py` | changed | 2026-12-27 |  |
| `vehicle_runtime/platform_support.py` | changed | 2026-12-28 |  |
| `vehicle_runtime/processes.py` | new | 2026-12-31 | Which programs run right now, asked from Windows itself (Astra XO Modkit). |
| `vehicle_runtime/reference_host.py` | changed | 2027-01-01 |  |
| `vehicle_runtime/runner_dependencies.py` | changed | 2027-01-01 |  |
| `vehicle_runtime/runner_storage.py` | changed | 2026-12-31 |  |
| `vehicle_runtime/runners.py` | changed | 2026-12-28 |  |
| `vehicle_runtime/shared_game.py` | changed | 2026-12-27 |  |
| `vehicle_runtime/startup.py` | changed | 2027-01-01 |  |
| `vehicle_runtime/stock_vfs.py` | new | 2026-12-30 | Experimental transport for an already verified Vehicle Forge startup snapshot. |
| `vehicle_runtime/tight_pack.py` | new | 2027-01-01 | Packs the game's list of all vehicles into the room it has, within seconds (Astra XO Modkit). |
