"""Build bin/astra_mesh.dll from the sources in this folder.

    python native/build.py

Uses the Zig toolchain from PyPI (pip install ziglang==0.17.1), so no Visual Studio is needed.
The prebuilt library in bin/ was made with exactly this script.
bin/LICENSES.txt names everything that is built into it and into the gadgets' plugin, which build_gadgets.py makes.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "bin" / "astra_mesh.dll"


# In the order of bin/LICENSES.txt. The compiler puts the last three into everything it makes.
PARTS = [("meshoptimizer 1.3 by Arseny Kapoulkine, https://github.com/zeux/meshoptimizer", "vendor/meshoptimizer/LICENSE.md"),
         ("ufbx by Samuli Raivio, https://github.com/ufbx/ufbx", "vendor/ufbx/LICENSE"),
         ("The plugin interface of VISE by letilav0, https://github.com/letilav0/VISE, and what was learned from VISE Forge by zexrox, https://github.com/zexrox/vise-forge", "gadgets/sdk/LICENSE.txt"),
         ("The start code of mingw-w64, https://www.mingw-w64.org", "vendor/mingw-w64/COPYING"),
         ("Parts of the runtime of Zig, https://ziglang.org", "vendor/zig/LICENSE"),
         ("Parts of the maths of musl by Rich Felker and others, https://musl.libc.org", "vendor/musl/COPYRIGHT")]
SMALL = "Small pieces of LLVM's libc++, https://llvm.org, Apache-2.0 with the LLVM exception, which asks for no notice in programs"


def notices():
    mesh, ufbx, vise, *always = [name for name, _ in PARTS]
    out = ["astra_mesh.dll and astraxo-gadgets.asi are parts of Astra XO Modkit, GPL-3.0-only. Their sources are in the folder native.", "",
           "Built into astra_mesh.dll:", "", mesh, ufbx, *always, SMALL, "", "Built into astraxo-gadgets.asi:", "", vise, *always, SMALL]
    for name, file in PARTS:
        out += ["", "=" * 100, name, "=" * 100, "", (HERE / file).read_text(encoding="utf-8").strip()]
    (OUT.parent / "LICENSES.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def main():
    try:
        import ziglang  # noqa: F401
    except ImportError:
        sys.exit("Install the compiler first:  python -m pip install ziglang==0.17.1")
    OUT.parent.mkdir(exist_ok=True)
    zig = [sys.executable, "-m", "ziglang"]
    common = ["-target", "x86_64-windows-gnu", "-O3", "-DNDEBUG", "-fno-sanitize=undefined", "-fvisibility=hidden"]
    work = HERE / "obj"
    work.mkdir(exist_ok=True)
    objects = []
    sources = [HERE / "astra_mesh.cpp", HERE / "vendor/ufbx/ufbx.c", *sorted((HERE / "vendor/meshoptimizer").glob("*.cpp"))]
    running = []
    for source in sources:
        obj = work / (source.stem + ".o")
        objects.append(str(obj))
        cpp = source.suffix == ".cpp"
        command = [*zig, "c++" if cpp else "cc", *common, *(["-std=c++17", "-fno-exceptions", "-fno-rtti"] if cpp else []),
                   "-c", str(source), "-o", str(obj)]
        running.append((source.name, subprocess.Popen(command)))
        if len(running) >= 4:
            name, process = running.pop(0)
            if process.wait():
                sys.exit(f"{name} failed to compile")
    for name, process in running:
        if process.wait():
            sys.exit(f"{name} failed to compile")
    subprocess.run([*zig, "c++", *common, "-shared", "-s", *objects, "-o", str(OUT)], check=True)
    for extra in (OUT.with_suffix(".lib"), OUT.with_suffix(".pdb")):
        extra.unlink(missing_ok=True)
    notices()
    print(f"{OUT}  {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
