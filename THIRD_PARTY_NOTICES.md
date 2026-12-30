# Licences of all parts

Astra XO Modkit is GPL-3.0-only, see [LICENSE](LICENSE). It contains and uses the work of others. Who they are is in
[CREDITS.md](CREDITS.md). This file says which licence covers what, and where its text is.

## Inside this repository and the download

| Part | Where | Licence | Text |
| --- | --- | --- | --- |
| Vehicle Forge, © 2026 zexrox | `engine` | GPL-3.0-only | `engine/LICENSE`. Our changes: [UPSTREAM.md](UPSTREAM.md). Its own notices: `engine/THIRD_PARTY_NOTICES.md` |
| Code adapted from SixNG | `engine/compiler/texture_dictionary/src` | GPL-3.0-only | `engine/LICENSE` |
| Code adapted from OpenRage | `engine/compiler` | MIT | `engine/compiler/OpenRage-LICENSE.txt` |
| Patches for the launchers | `engine/tools/runner-patches` | GPL-3.0-or-later | `engine/tools/runner-patches/LICENSE` |
| Vise Forge, VISE, Dear ImGui and Kerosene | `engine/tools/companion/vise-forge.bundle` | MIT | `engine/tools/companion/LICENSES.txt` |
| Vise Forge, © 2026 zexrox, and VISE, © 2026 letilav0, unchanged files, with what is built into them | `engine/tools/ingame/ingame-parts.zip` | MIT, parts of Microsoft's runtime under its own terms | `engine/tools/ingame/LICENSES.txt`, also inside the file |
| 53 Rust packages and the start code of mingw-w64 and GCC in the picture encoder | `engine/tools/vehicle-texture-dictionary.exe` | MIT, Apache-2.0, BSD, Zlib and others | `engine/tools/vehicle-texture-dictionary-LICENSES.txt` |
| meshoptimizer, ufbx, the start code of mingw-w64, and parts of Zig's runtime and of musl | `native/vendor`, `bin/astra_mesh.dll` | MIT, ZPL-2.1 | `bin/LICENSES.txt` |
| The plugin interface of VISE, © 2026 letilav0 and zexrox, the start code of mingw-w64, and parts of Zig's runtime and of musl | `native/gadgets/sdk`, `bin/astraxo-gadgets.asi` | MIT, ZPL-2.1 | `native/gadgets/sdk/LICENSE.txt`, `bin/LICENSES.txt` |
| three.js, Preact, Signals and htm | `web/vendor` | MIT, Apache-2.0 | `web/vendor/LICENSES.txt` |
| The typefaces Archivo and Onest | `web/fonts` | OFL-1.1 | `web/fonts/Archivo-OFL.txt`, `web/fonts/Onest-OFL.txt` |
| The 24 showroom cars of other makers | `showroom` | CC BY 4.0 | [creativecommons.org/licenses/by/4.0](https://creativecommons.org/licenses/by/4.0/). Makers, sources and changes: [CREDITS.md](CREDITS.md) |
| The example car Kiri ’86, only in the repository | `engine/examples/kiri86` | CC BY 4.0 | `engine/examples/kiri86/README.md` |

The look and the name come from Astra XO by JazzBuzz (https://github.com/jazzbuzz/astraxo-gta6-save-editor) - Discord: https://discord.gg/vmpcVMerAN

## Fetched on your PC, not part of the download

Each package brings its own licence text. The versions and fingerprints of Python, its packages and Qt are in `tools/python.lock` and `tools/setup.lock`.

| Part | When | Licence |
| --- | --- | --- |
| Python | First start | PSF-2.0 |
| NumPy | First start | BSD-3-Clause and others |
| Pillow | First start | MIT-CMU |
| pywebview | First start | BSD-3-Clause |
| bottle, clr_loader, mmh3, pythonnet | First start | MIT |
| cffi | First start | MIT-0 |
| pycparser, zstandard | First start | BSD-3-Clause |
| typing_extensions | First start | PSF-2.0 |
| DracoPy with Google's Draco, zopfli | First start | Apache-2.0 |
| Qt for Python (PySide6 Essentials, Shiboken) | When you open the launcher setup | LGPL-3.0-only, or GPL |
| The .NET SDK by Microsoft, CodeWalker by dexyfex, and SharpDX by Alexandre Mutel, which CodeWalker uses | When you add the first GTA 5 car mod | MIT, CodeWalker's own terms, and MIT |
| The source of your launcher and its build tools | When you prepare a launcher | Their own terms |

No file of GTA VI or any other game is in this repository or in the download.
