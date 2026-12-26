# Vehicle Forge in Astra XO Modkit

The folder `vehicle-forge` holds parts of [Vehicle Forge](https://github.com/zexrox/vehicle-forge) by zexrox, GPL-3.0-only, at
revision `08246b9cc8b062ef3d542cd7403f879e65134fc0` from 24 December 2026. It is its own program: Astra XO Modkit starts it
as a separate process and does not import it. Only the files that program needs are here, plus our own `run.py` that drives it.
Every file is byte for byte the same as upstream, except for these. They were changed in December 2026 for Astra XO Modkit.

| File in `vehicle-forge` | What changed |
| --- | --- |
| `compiler/complex_drawable.py` | Can use detail levels that keep the shape. Parts exported in tiny units no longer count as flat |
| `compiler/glb_geometry.py` | Reads numbers in one call, about ten times faster, with the same result |
| `compiler/light_assignments.py` | Reads each part and picture once instead of once per lamp, and takes cars that bring their burning lamps as surfaces of their own |
| `compiler/vehicle_lighting.py` | Faster search for lamps, with the same result |
| `studio/fit_scene.py`, `studio/import_rules.py` | Two helpers moved to `studio/scene_arrays.py`, so that measuring a car needs no window parts |
| `studio/scene_arrays.py` | New: those two helpers |
| `vehicle_runtime/library.py` | Only the one function that the garage needs |
| `run.py` | New, and ours: the command-line bridge (GPL-3.0-only) that lets Astra XO Modkit run this program as a separate process |
