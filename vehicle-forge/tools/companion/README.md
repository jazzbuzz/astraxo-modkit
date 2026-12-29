# In-game menu, with the frame rate fix

The game loads cars through **Vise Forge**, the in-game menu by zexrox (<https://github.com/zexrox/vise-forge>, MIT).
It is based on **VISE** by letilav0 (<https://github.com/letilav0/VISE>, MIT).

In the version Vehicle Forge uses, the menu searches every vehicle in the game for lamps, again and again. With only one
add-on car installed that cost one player about a third of the frame rate
([issue 15](https://github.com/zexrox/vise-forge/issues/15)). This folder has the same menu with two changes:

| File | What it does | By |
| --- | --- | --- |
| `1-reuse-checked-ranges.patch` | Checks each piece of memory once per search, not for every vehicle | T3ddyGrahams, [pull request 22](https://github.com/zexrox/vise-forge/pull/22) |
| `2-known-cars-first.patch` | Looks at the add-ons it already knows first, and at an eighth of all vehicles for new ones | Astra XO Modkit |

`vise-forge.bundle` is the source of Vise Forge at the revision named in `companion.json`, with both patches applied, as
one Git commit. The setup reads it like a normal repository, so this part needs no download.

Both patches pass the tests of the menu. In a test program the search needs about a fifth of the memory lookups. The
second one has not been measured in the running game yet.

## Not in here

The tables of game functions, people and clothes are not part of Vise Forge's repository, and not part of this copy.
The setup gets them from VISE's own repository, exactly as Vehicle Forge does. See `THIRD_PARTY_NOTICES.md` in the bundle.

## Licences

Vise Forge and both patches: MIT, © 2026 zexrox and the authors named above. VISE: MIT, © 2026 letilav0. All licence
files (`LICENSE`, `LICENSE.upstream`, `LICENSE.imgui.txt`, `LICENSE.kerosene`) are inside the bundle, and all texts together are in `LICENSES.txt` next to this file. To look at it:

    git clone vise-forge.bundle vise-forge

## Changing it

Change a patch, or `revision` in `companion.json`, then run this with a clone of Vise Forge:

    python tools/make_companion.py <clone of vise-forge>

The same input always gives the same bundle. Once Vise Forge has its own fix, this folder can go, and
`engine/tools/setup_sources.py` can download the menu again.
