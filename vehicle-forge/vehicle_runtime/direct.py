"""The original launcher, exactly as it is, with cars (Astra XO Modkit).

A private copy of the launcher's own program files, beside it the files of VISE (forge_package.py) and a folder "mods" with the cars.
The original is only read, nothing is built, and no tool is needed. How cars reach the game that way is zexrox's work
(Vehicle Forge b1e9ac99: stock_player.py, stock_vfs.py, layered_startup.py). He drove with the original VODKA 0.9.0 and LARP
More Better 0.8.1. VISE hooks into the game, not into the launcher, so any launcher of that kind can have such a copy.
One that nobody has driven with yet says so.

All copies share one entry on Vehicle Forge's list, see use(). The cars, the private view of the game and the settings
belong to that entry. So another launcher, or a new version of the same one, takes them all over within a moment.

Trust lies in the note below LocalRunnerApprovals, made when the person prepared the copy: every file of it with its
fingerprint, bound to the place. A copy with a changed or missing file is made again before it starts, see mend(). What a
person adds to it, plugins or scripts for the in-game menu, is theirs: it stays, and it comes along to the next copy.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

from . import families, processes
from . import forge_package as forge
from .game_files import everything
from .compatibility import BUILD, HOSTS, PROFILES
from .package_storage import copy_verified, require_space, scan
from .stock_vfs import VFS_OPTIONS

SCOPE = "vise-forge-" + forge.VERSION                      # the name zexrox gives this way in multi-host.json
DRIVEN = {"815b6ab5012f08f1cb6d917ce56204da7303aa794b2c5ef74b22354ab74ecb87",           # VODKA 0.9.0 and LARP More Better 0.8.1:
          "b5c223483973cadf346830588501bda7d236e008aa8fbc70b55db7ea39efda3d"}           # zexrox drove with exactly these two
FOLDERS = ("D3D12", "dlss", "dlssnr", "dlss-nr-compat", "fsr", "xess", "streamline", "shader-replace", "presets", "legal", "licenses")
HOOK_FOLDERS = ("manifest", "mfg-unlocker", "mfg-unlocker-1.8.1", "dlss-int8")                   # what Coroq and Kelvaroq keep beside their engine, too
HOOK_NOTES = {"build.json", "engine-switches.txt"}
GAME_FOLDERS = ("bin/dlss", "bin/fsr", "bin/xess", "bin/streamline")          # LARP More Better from 0.9 on: the game lies above the folder its launcher was in
GAME_NOTES = {"static_byte_patches.json", "larp-manifest.json", "larp-manifest.sha256", "release-manifest.json"}
# Files other mods put beside a launcher. The copy has its own ways in, and two of them would trip over each other.
STRANGERS = {"xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll", "dinput8.dll", "dsound.dll", "version.dll", "winmm.dll", "winhttp.dll", "wininet.dll",
             "dxgi.dll", "d3d11.dll", "d3d12.dll", "opengl32.dll", "vise_core.dll", "vicehook.dll"}
GADGETS = "plugins/astraxo-gadgets.asi"                    # modkit/ingame.py puts it there before the game starts, and looks after it
ADDED = ("plugins", "scripts", "packages", "MFG-Unlocker") # where people put mods and where the in-game menus keep their settings
SETTINGS = ("vise.ini", "lmb.toml", "lmb-from.txt", "RTX40MFG-UI.ini")        # theirs, too: beside the program
LIBRARY = (("dlss", "nvngx_dlss.dll"), ("fsr", "amd_fidelityfx_loader_dx12.dll"), ("xess", "libxess.dll"), ("streamline", "sl.interposer.dll"))
CARS = ("mods", "forge-layer.json")                        # made by stock_vfs.py, checked by it at every start
PLACE = "launcher"                                         # the folder of a copy. Not one of the names the engine looks for by itself
LIMIT = 3 << 30


def suits(exe):
    """Can this program take cars this way?"""
    return bool(word(exe))


def word(exe):
    """The word in front of its folders when this program can take cars, else "". Only a look into the file, kept on the drive while it
    and what lies beside it stay the same (families.looked)."""
    exe = Path(exe)
    if not exe.is_file():
        return ""
    return families.looked("word", exe, ("SDL3.dll", *families.GAMES.values(), families.TEQUILA_NATIVE[0]), lambda: _word(exe))


def _word(exe):
    from .runner_selection import executable_architecture
    try:
        if exe.suffix.lower() != ".exe" or families.WINDOWS.search(exe.stem) or families.is_window(exe) or not 1 << 20 < exe.stat().st_size < 512 << 20 or executable_architecture(exe) != "x64":
            return ""
        if library := families.whole_game(exe):          # no words to look for: it is the game itself
            return "LARP" if _asks(library.read_bytes()) else ""
        data = exe.read_bytes()
        if families.native_only(exe):           # Tequila 2.0: its words are the same, but only its native library loads what lies beside tequila.exe
            library = exe.parent / families.TEQUILA_NATIVE[0]
            return families.word(data, exe.stem) if library.is_file() and _asks(library.read_bytes()) else ""
        # It starts a game from the command line, and it loads the controller library that lies beside it, by itself or through SDL. That is the way in.
        if b"--execute" not in data and not any(mark in data for mark in families.NATIVE) or not _asks(data) and not ((exe.parent / "SDL3.dll").is_file() and _asks((exe.parent / "SDL3.dll").read_bytes())):
            return ""
    except OSError:
        return ""
    return families.word(data, exe.stem)


def parts(name):
    """The files of VISE that go beside a launcher with this word."""
    return forge.parts_for(name in families.HOOKS)


def _asks(data):
    if b"xinput1_4" in data or "xinput1_4".encode("utf-16-le") in data:          # as most programs write it: no copy of the whole program in small letters
        return True
    data = data.lower()
    return b"xinput1_4" in data or "xinput1_4".encode("utf-16-le") in data


def program_files(exe):
    """{name in the copy: file} of what the launcher needs to run. Its saves, caches, settings and mods stay out, and so does everything the packages bring
    themselves: who has put VISE into the launcher has its notices there already, and the setup stopped with "File exists" up to 0.99.3."""
    root, found, hook, whole = exe.parent, {exe.name: exe}, word(exe) in families.HOOKS, bool(families.whole_game(exe))
    for path in sorted(root.iterdir()):
        name = path.name.lower()
        if path.is_file() and (path.suffix.lower() == ".dll" and name not in STRANGERS or hook and name in HOOK_NOTES or whole and name in GAME_NOTES):
            found[path.name] = path
    for folder in (*FOLDERS, *(HOOK_FOLDERS if hook else ()), *(GAME_FOLDERS if whole else ()), *(["native"] if (root / VODKA_NATIVE).is_file() else [])):          # what Tequila has in a folder of this name was made there, see bring_made
        if (root / folder).is_dir():
            for path, rel, info in everything(root / folder, folder):
                if info is not None:
                    found[rel.as_posix()] = path
    if families.native_only(exe):                   # Tequila 2.0 brings its native program in its zip: that is part of the launcher. What it makes there on the PC is not, see bring_made
        for path, rel, info in everything(root / "native", "native") if (root / "native").is_dir() else ():
            if info is not None and _shipped(rel):
                found[rel.as_posix()] = path
    for folder, mark in LIBRARY:                    # some people keep these in the folder of the game, and the launcher looks there next
        if f"{folder}/{mark}" not in found and (other := _bin_of_the_game(exe)) and (other / folder / mark).is_file():
            for path, rel, info in everything(other / folder, folder):
                if info is not None:
                    found.setdefault(rel.as_posix(), path)
    ours = {name.lower() for name in (*forge.COMPONENTS, forge.HOOK, forge.FIRST, *forge.NOTICES)}
    found = {name: path for name, path in found.items() if name.lower() not in ours}
    if sum(p.stat().st_size for p in found.values()) > LIMIT:
        raise ValueError("The launcher's folder is unexpectedly large.")
    return found


def _shipped(rel):
    """A file of Tequila's `native` folder that comes in its zip: its libraries and programs, and Microsoft's runtime in D3D12. Its tequila.exe there is the game, made on the PC
    from the player's own files, and the pack, the pipelines and the logs are made there, too. Other mods somebody put in there stay out, as beside the launcher (Astra XO Modkit)."""
    parts = [part.lower() for part in rel.parts]
    if len(parts) == 3 and parts[1] == "d3d12":
        return True
    return len(parts) == 2 and Path(parts[1]).suffix in (".dll", ".exe") and parts[1] != "tequila.exe" and parts[1] not in STRANGERS


def _bin_of_the_game(exe):
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
        game = Path(json.loads(families.window_settings(exe).read_text(encoding="utf-8-sig"))["paths"]["gameDir"])
        return game / "bin" if game.is_absolute() else None


# ------------------------------------------------------------------ the note

def _note(exe):
    from .local_pairing import approval_path
    path = approval_path(exe)
    return path.with_name(path.stem + "-direct.json")


def policy(exe, fingerprint=None):
    """What was agreed for this copy, or None. Never read from the copy itself."""
    exe = Path(exe)
    try:
        path = _note(exe)
        if not path.is_file() or path.stat().st_size > 1 << 20:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["schema"], data["scope"], data["titleBuild"], data["path"]) != (1, SCOPE, BUILD, str(exe.resolve())):
            return None
        if fingerprint is not None and data["host"] != fingerprint or data["files"].get(exe.name) != data["host"]:
            return None
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def trouble(exe, data=None):
    """Names of files that are gone or were changed since the copy was made. Every byte is read, that takes about a second. The cars are checked by stock_vfs.py."""
    exe = Path(exe)
    data = data or policy(exe) or {}
    return [name for name, expected in (data.get("files") or {"": ""}).items() if not (exe.parent / name).is_file() or forge.digest(exe.parent / name) != expected]


# ------------------------------------------------------------------ making one

def describe(stock, fingerprint):
    """(profile name in Vehicle Forge or "", kind, version) of an original launcher. The kind says how it keeps saves and settings."""
    from .local_pairing import RUNNER_PROFILES
    name, _ = HOSTS.get(fingerprint, (None, 0))
    target, root = PROFILES[name].profile_id if name in PROFILES else "", _lmb_root(stock, stock)
    lmb = target.startswith("lmb-") or stock.name.lower().startswith("larp") and ((root / "larp-launcher.exe").is_file() or (stock.parent / "version.json").is_file())
    return target, "lmb" if lmb else "vodka" if families.window_settings(stock) else "other", RUNNER_PROFILES[target][2].split(" ")[0] if target else ""


def unfinished(stock):
    """The files a Tequila 2.0 still lacks to play, [] for every other launcher. Its update is not finished while one is missing."""
    stock = Path(stock)
    return [name for name in families.TEQUILA_NATIVE if not (stock.parent / name).is_file()] if families.native_only(stock) else []


def prepare(stock, progress=lambda text: None, cancelled=lambda: False, name="", version="", saves=None, like=None):
    """Make the copy. Returns the program in it, ready for use(). name and version are what people call it.
    saves: the folder of a newer LARP More Better that can't take cars. This one plays with the saves of that one.
    like: a copy whose launcher is another version by now. The new one is made from its files, and only the parts from GitHub are today's."""
    import workspace_paths
    from project import HOME
    from .platform_support import require_windows_runner
    from .reference_host import idle
    require_windows_runner()
    stock = Path(stock).resolve(strict=not like)
    source = Path(like).resolve(strict=True) if like else stock
    if missing := unfinished(source):
        # An update that is not finished: the window of 1.1.0 leaves out files it does not know, and the one of 2.0 fetches them at its first start. The copy in use stays as it is
        raise ValueError(f"Your Tequila is not complete yet ({', '.join(missing)} is missing). Open Tequila once and let it finish its update, then try again.")
    if not suits(source):
        raise ValueError("This launcher can't load cars.")
    idle({"process": stock.name})
    fingerprint = forge.digest(source)
    was = policy(like, fingerprint) if like else {}
    target, kind, known = (was["runner"], was["kind"], was["version"]) if like else describe(stock, fingerprint)
    builds = workspace_paths.root(HOME) / "RunnerBuilds"
    builds.mkdir(parents=True, exist_ok=True)
    files = program_files(source)
    require_space(builds, sum(p.stat().st_size for p in files.values()) + (64 << 20), "the copy of the launcher")
    package = forge.fetch(workspace_paths.root(HOME) / "VISE", progress, cancelled)
    final = builds / f"direct-{kind}-{time.time_ns()}"
    with tempfile.TemporaryDirectory(dir=builds, prefix=".direct-") as tmp:
        stage = Path(tmp) / "copy" / PLACE
        stage.mkdir(parents=True)
        progress("Copying your launcher…")
        for file, path in files.items():
            if cancelled():
                raise InterruptedError(forge.STOPPED)
            (stage / file).parent.mkdir(parents=True, exist_ok=True)
            copy_verified(path, stage / file)
        progress("Adding the in-game menu and the part that loads cars…")
        forge.extract(package, stage, word(source) in families.HOOKS)
        (stage / "vise-vfs.ini").write_text(VFS_OPTIONS + "enable_xml_patches=true\n", encoding="ascii")
        listing = {rel.as_posix(): forge.digest(path) for path, rel, info in scan(stage, Path(".")) if info is not None}
        (stage / "vise.ini").write_text("[vise]\n# The modkit looks after the version, so VISE needs no reminder over the game.\nupdate_reminder = false\n", encoding="ascii")
        os.utime(stage / "vise.ini", (1, 1))            # not on the list, the person may change it. And the one from the copy before is always newer, see _hand_over
        if listing[stock.name] != fingerprint:
            raise ValueError("The launcher changed while it was copied. Try again.")
        os.replace(stage.parent, final)
    exe = final / PLACE / stock.name
    note = _note(exe)
    note.parent.mkdir(parents=True, exist_ok=True)
    data = dict(schema=1, scope=SCOPE, titleBuild=BUILD, path=str(exe.resolve()), host=fingerprint, runner=target, kind=kind, word=word(source), name=name, version=version or known,
                original=str(stock), portable=was["portable"] if like else kind == "vodka" and families.beside(stock), saves=str(saves) if saves else "", driven=fingerprint in DRIVEN, made=time.time_ns(), files=listing)
    with tempfile.NamedTemporaryFile("w", dir=note.parent, delete=False, encoding="utf-8") as out:
        json.dump(data, out)
    os.replace(out.name, note)
    if policy(exe, fingerprint) != data or trouble(exe, data):
        shutil.rmtree(final, ignore_errors=True)
        note.unlink(missing_ok=True)
        raise ValueError("The copy could not be verified. A virus scanner may have taken a file away.")
    return exe


# ------------------------------------------------------------------ one entry on the list, any launcher behind it

def profile():
    """The entry all private copies share, or None before the first one."""
    from . import runners
    found = []
    for key in runners.profiles():
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            if key != runners.REFERENCE and policy(runners.executable(key)):
                found.append(key)
    return min(found, key=lambda key: (not (runners.directory(key) / "multi-host.json").is_file(), key != runners.active()), default=None)


def is_copy(key):
    """Does this entry work with a private copy of an original launcher?"""
    from . import runners
    try:
        return key != runners.REFERENCE and policy(runners.executable(key)) is not None
    except (OSError, ValueError, KeyError, TypeError):
        return False


def use(exe):
    """Work with this copy from now on. The first one gets an entry on the list, every other one takes that entry over: with the cars, the view of the game
    and what was set in the in-game menu. Returns the key of the entry."""
    from . import launcher_link, runners
    from .core import load, save
    from .library import locked
    from .reference_host import idle
    exe, data = Path(exe), policy(exe)
    if not data or trouble(exe, data):
        raise ValueError("This copy of your launcher is damaged. Make it again.")
    processes.stop_behind()
    key = profile()
    if key is None:
        key = runners.add(exe)
        record = runners.directory(key) / "runner.json"
        save(record, dict(load(record), originalRunner=data["original"]))
        return key
    home = runners.directory(key)
    with locked():
        before, config = runners.executable(key), home / "multi-host.json"
        for name in {before.name, exe.name}:
            idle({"process": name})
        if before != exe:
            _hand_over(before.parent, exe.parent, (policy(before) or {}).get("files") or {})
        record = dict(load(home / "runner.json"), executable=str(exe), originalRunner=data["original"])
        record.pop("label", None)
        save(home / "runner.json", record)
        if config.is_file():
            save(config, dict(load(config), process=exe.name))
        launcher_link.follow(key, Path(data["original"]))
    return key


def settle(key):
    """A power cut between the two notes of use() leaves the name of the launcher before. The first note counts."""
    from . import runners
    from .core import load, save
    exe, config = runners.executable(key), runners.directory(key) / "multi-host.json"
    if policy(exe) and config.is_file() and load(config).get("process") != exe.name:
        save(config, dict(load(config), process=exe.name))


def _hand_over(old, new, listed):
    """What belongs to the person or to the cars moves on to the next copy. listed: the files that came with the old one."""
    if not old.is_dir():
        return
    listed = {name.lower() for name in listed}      # Coroq brings a folder mfg-unlocker along, and Windows takes that for the MFG-Unlocker of the person
    ours = {"lmb.toml", "lmb-from.txt"} if families.whole_game(new / "larp.exe") else set()          # made here for an older one. From 0.9 on the game would read it, and stay black
    theirs = [*((old / name, Path(name)) for name in SETTINGS if name not in ours), *((path, rel) for folder in ADDED if (old / folder).is_dir() for path, rel, info in everything(old / folder, folder) if info is not None)]
    for path, rel in theirs:
        name, target = rel.as_posix(), new / rel
        if path.is_file() and name.lower() not in listed and name != GADGETS and (not target.exists() or target.stat().st_mtime_ns < path.stat().st_mtime_ns):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)              # with its date: on the way back the newer one counts
    if all((old / name).exists() and not (new / name).exists() for name in CARS):
        os.replace(old / CARS[0], new / CARS[0])
        os.replace(old / CARS[1], new / CARS[1])


def copies():
    """Every copy that was made here: [(program, its note), ...], the newest first."""
    found = []
    for path in _note(Path.cwd() / "x.exe").parent.glob("*-direct.json"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            exe = Path(json.loads(path.read_text(encoding="utf-8"))["path"])
            if (data := policy(exe)) and exe.is_file():
                found.append((exe, data))
    return sorted(found, key=lambda row: -row[1].get("made", 0))


def current(stock, saves=None):
    """A copy that has exactly what the launcher has today, or None. After an update of the launcher, or of VISE, there is none."""
    stock = Path(stock)
    rows = [(exe, data) for exe, data in copies() if data["original"] == str(stock) and (data.get("saves") or "") == str(saves or "") and parts(data.get("word")).items() <= data["files"].items()]
    if rows:
        here = {name: forge.digest(path) for name, path in program_files(stock).items()}
        for exe, data in rows:
            extra = {*parts(data.get("word")), *forge.NOTICES, "vise-vfs.ini"}
            if {name: value for name, value in data["files"].items() if name not in extra} == here and not trouble(exe, data):
                return exe
    return None


def tidy(keep=()):
    """Delete copies nobody needs any more: of a launcher that is gone, or that is another version by now. The one in use stays, and so does everything in `keep`."""
    from . import runners
    from .library import locked
    key, seen, gone = profile(), set(), []
    if key is None:
        return []                                   # nobody can tell which one is in use
    stay = {runners.executable(key), *map(Path, keep)}
    with locked():
        for exe, data in copies():
            whose = (data["original"], data.get("saves") or "")
            fresh = whose not in seen and same_program(exe, data["original"])
            if fresh:
                seen.add(whose)
            if fresh or exe in stay or exe.parent.name != PLACE or not exe.parent.parent.name.startswith("direct-"):
                continue
            shutil.rmtree(exe.parent.parent, ignore_errors=True)
            if not exe.exists():
                forget(exe)
                _note(exe).unlink(missing_ok=True)
                gone.append(exe)
    return gone


def same_program(copy, stock):
    """The copy and the launcher it was made from are one and the same program."""
    data = policy(copy)
    try:
        return bool(data) and Path(data["original"]) == Path(stock) and forge.digest(Path(stock)) == data["host"]
    except OSError:
        return False


# ------------------------------------------------------------------ the person's own saves and settings

def mend(key):
    """Before a start: a copy that lost a file, or has a changed one, is made again. Libraries the launcher has fetched since (DLSS, FSR, XeSS) come along.
    Only from the version the copy was made of. A copy an earlier modkit made has the in-game menu that stopped the game again and again: it gets today's, whatever
    became of the launcher. Without internet it goes on as it is. Returns the program to start."""
    from . import runners
    exe = runners.executable(key)
    data = policy(exe)
    if not data:
        raise ValueError("This copy was not made here.")
    stock, bad = Path(data["original"]), trouble(exe, data)
    same = same_program(exe, stock)
    fresh = {name for name in program_files(stock) if name not in data["files"]} if same else set()
    if not parts(data.get("word")).items() <= data["files"].items():
        fresh.add(f"VISE {forge.VISE}")
    if bad and not same:
        raise ValueError(f"The copy of your launcher is damaged ({', '.join(bad[:3])}), and the launcher itself is another version by now. Choose it again in the list of your launchers, at the top of the garage.")
    if bad or fresh:
        print("Making the copy of your launcher again: " + ", ".join(sorted([*bad, *fresh])[:6]), flush=True)
        try:
            use(prepare(stock, lambda text: print(text, flush=True), name=data.get("name", ""), version=data["version"], saves=data.get("saves"), like=None if same else exe))
        except (OSError, ValueError) as exc:
            if bad:
                raise
            print("The new parts stay out this time:", exc, flush=True)          # the copy itself is whole
        with contextlib.suppress(OSError, ValueError):
            tidy()
        exe = runners.executable(key)
    return exe


def _folder(path, what):
    """A folder of the launcher. It makes it at its first start, and so do we, as long as the drive is there."""
    path = Path(path)
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise ValueError(f"The launcher keeps {what} in a place that can't be used: {path}. Set another one in the launcher.")
    if not path.is_dir():
        if not Path(path.anchor).exists():
            raise ValueError(f"The drive with {what} is not connected: {path}")
        path.mkdir(parents=True, exist_ok=True)
    return path


def storage(exe):
    """(original launcher, cache, saves, settings) of the person's own launcher, wherever it keeps them today. Nothing of the cars is ever written there.
    Every version of Vodka shares one place, LARP More Better has one in its own folder, and the others say it in a variable or have their usual place."""
    data = policy(exe)
    if not data:
        raise ValueError("This copy was not made here.")
    stock, settings = Path(data["original"]), {}
    if data["kind"] == "lmb":
        home = _lmb_root(stock, exe)
        root = Path(data["saves"]) if data.get("saves") else home
        if not root.is_dir():
            raise ValueError(f"The folder of your LARP More Better is gone, and your saves were in there: {root}. Bring it back, or choose another launcher.")
        meta, own = _toml(root)
        saves = own.get("LARP_DATA_DIR") or root / "data"
        if data.get("saves"):                       # the shaders of the newer one don't fit, and it has settings this one doesn't know
            meta, own = _toml(home)
        slot = str(meta.get("cache_slot") or "v07")             # a new 0.9 keeps the old name, too. Only one that was updated has a new folder (managed_cache_dir in its frontier.rs)
        if not re.fullmatch("[a-zA-Z0-9_-]+", slot):
            raise ValueError("Invalid LARP More Better cache slot")
        cache = meta.get("cache_dir") or own.get("LARP_CACHE_DIR") or Path(os.environ["LOCALAPPDATA"]) / "larp-more-better" / ("cache-" + slot)
        if families.whole_game(exe):
            cache = _baked(home)[0] or cache
        if path := _lmb_settings(exe, data, home, Path(saves)):
            settings = {"lmbConfig": str(path)}
    elif data["kind"] == "vodka":
        if data.get("portable") and not stock.parent.is_dir():
            raise ValueError(f"The folder of your launcher is gone, and your saves were in there: {stock.parent}. Bring it back, or choose another launcher.")
        path = families.window_settings(stock)
        settings = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        places = settings.get("paths") or {}
        saves, cache = places.get("dataDir") or path.parent / "data", places.get("cacheDir") or path.parent / "cache"
    else:
        name = data.get("word") or "LARP"
        saves = families.saves_of(stock, name)
        cache = families.cache_of(stock, name, saves)
    return stock, _folder(cache, "its cache"), _folder(saves, "your saves"), settings


def _lmb_root(stock, exe):
    """The folder of LARP More Better itself: above its bin, or, from 0.9 on, the one with the game's program in it. exe: the launcher or our copy of it, whichever is there."""
    return stock.parent if families.whole_game(exe) else stock.parent.parent


def _config(root):
    import tomllib
    path = root / "lmb.toml"
    return tomllib.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


def _toml(root):
    """(meta, overrides) of LARP More Better's settings, both empty when it was never opened."""
    config = _config(root)
    return config.get("meta") or {}, config.get("overrides") or {}


def _baked(root):
    """(folder, switches) of the shaders somebody has made beforehand in the window of LARP More Better 0.9, when they were made for the settings of today, else (None, {})."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):
        made = json.loads((root / "moonshot-setup.json").read_text(encoding="utf-8-sig"))["shaders"]
        config, folder = _config(root), root / "cache/baked"
        screen = config.get("display") or {}
        own = {key.strip().upper(): str(value).strip() for key, value in (config.get("overrides") or {}).items()}
        bright = (own["LARP_HDR"] == "1" if own.get("LARP_HDR") else bool(screen.get("hdr"))) and own.get("LARP_HDR_JOIN") != "0" and (own.get("LARP_HDR_TONEMAP") or str(screen.get("hdr_tonemap"))).lower() != "off"
        if made["mode"] == "local-pack" and bool(made["key"]["settings"]["hdr"]) == bright and all((folder / "shaders" / name).is_file() for name in ("shaders.data", "shaders.index")):
            switches = {key: str(value) for key, value in (made.get("switches") or {}).items() if re.fullmatch("LARP_[A-Z0-9_]+", key)}
            if table := made["key"]["mode"].get("tune_table"):
                switches["LARP_SHADER_TUNE_JSON"] = str(root / table)
            return folder, switches
    return None, {}


def _lmb_settings(exe, data, root, saves):
    """The settings file for a copy of LARP More Better. Its own when somebody has opened that version. Otherwise one that lies beside the copy: made from the settings of
    the newer version, and made again when they change there. What is changed inside the game stays in it. For somebody new it is nearly empty, and that means what this launcher
    takes by itself for the graphics card. Without a file the program doesn't load NVIDIA's Streamline, which its own window uses for the generated pictures, and the players of
    the newer version had lost everything they had set. Up to 0.98.2 there was none, and what somebody chose inside the game went into settings.ini beside the saves: that comes along,
    in the part of the file where this launcher itself had it before."""
    from .runner_storage import choices_in_game, main_screen
    own, mine, note = root / "lmb.toml", exe.parent / "lmb.toml", exe.parent / "lmb-from.txt"
    if own.is_file():
        return own
    if families.whole_game(exe):                # its own window writes that file before it makes the game. Without one the game takes what fits the PC
        return None
    newer = Path(data["saves"]) / "lmb.toml" if data.get("saves") else None
    if newer and newer.is_file():
        text = newer.read_bytes().decode("utf-8-sig", "replace")
        mark = hashlib.sha256(text.encode()).hexdigest()
        if not mine.is_file() or not note.is_file() or note.read_text(encoding="ascii", errors="replace").strip() != mark:
            _write(mine, lmb_for_the_copy(text))
            _write(note, mark + "\n")
    elif not mine.is_file():
        chosen, screen = choices_in_game(saves), main_screen()
        size = re.fullmatch(r"(\d{3,5})x(\d{3,5})", chosen.get("resolution", ""))
        if size and screen and (int(size[1]) > screen[0] or int(size[2]) > screen[1]):
            del chosen["resolution"]                # bigger than the screen: its own window takes that back, too
        rows = [f"{name} = '{value}'" for name, value in sorted(chosen.items()) if re.fullmatch(r"[a-z0-9_]{1,60}", name) and re.fullmatch(r"[\w .,:%+-]{1,60}", value)]
        _write(mine, "[meta]\nschema_version = 1\n" + ("\n[graphics.game]\n" + "\n".join(rows) + "\n" if rows else ""))
    return mine


STAY = {"CONFIG", "DATA_DIR", "CACHE_DIR", "PIPELINE_CACHE_DIR", "MODS_DIR", "NO_MODS", "GAME_DIR", "HOST_NAME", "SHADER_REPLACE", "SKIP_PIPELINES"}


def lmb_for_the_copy(text):
    """The settings of a newer LARP More Better for the version that can take cars. It skips what it doesn't know. Places of the newer version and its shaders stay out."""
    kept, part = [], ""
    for line in text.splitlines():
        words = line.strip()
        if words.startswith("["):
            part = words.strip("[] ").lower()
        name, _, value = words.partition("=")
        name = name.strip().strip("\"'")
        if part == "meta" and name in ("cache_dir", "cache_slot", "game_dir") or part == "overrides" and (name.upper().removeprefix("LARP_") in STAY or re.search(r"[A-Za-z]:[\\/]|\\\\", value)):
            continue
        kept.append(line)
    return "\n".join(kept) + "\n"


def _write(path, text):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8", newline="\n") as out:
        out.write(text)
    os.replace(out.name, path)


def window_storage(exe, game):
    """The same for the launcher's own Play button (launcher_link.py), or None when that can't start this game. Its settings may name any version of it."""
    from .launcher_link import config_path, original
    from .library import ordinary_path
    if policy(exe)["kind"] != "vodka" or not config_path(exe).is_file():
        return None
    stock, cache, saves, settings = storage(exe)
    if Path(settings["paths"]["gameDir"]).resolve(strict=True) != game.resolve(strict=True):
        return None
    launcher = Path(settings["paths"]["larpExe"])
    ordinary_path(launcher)
    return original(launcher), cache, saves, settings


# ------------------------------------------------------------------ starting it

def environment(inherited, name="LARP"):
    """A clean start: nothing of another session, and no switch that keeps mods out. name: the word in front of the launcher's own variables."""
    off = {"VISE_DISABLE_BOOTSTRAP", "VISE_XINPUT_NO_BOOTSTRAP", "LARP_NO_MODS", name + "_NO_MODS"}
    if any(key.upper() in off and value not in ("0", "") for key, value in inherited.items()):
        raise ValueError("Turn off Clean Launch to play with add-ons.")
    folders = {f"{w}_{n}" for w in ("LARP", name) for n in ("CONFIG", "DATA_DIR", "CACHE_DIR", "PIPELINE_CACHE_DIR", "MODS_DIR", "ENGINE", "MODS", "LOAD_DLLS")}
    clean = {k: v for k, v in inherited.items() if not k.upper().startswith(("VISE_", "VEHICLE_FORGE_", "VEHICLE_SDK_")) and k.upper() not in folders}
    if name.startswith("SUSPECT"):          # its window lets nothing of another edition or an older start through (not_inherited in its engine.rs)
        clean = {k: v for k, v in clean.items() if not k.upper().startswith(("SUSPECT_", "VICTORY_"))}
    clean["LARP_ENGINE"] = "classic"        # Tequila has two ways to play behind the same words, and takes the one somebody chose in the game last. The cars come in with this one
    return clean


def lay_cars(exe, provider, index):
    """The cars as loose files beside the copy. That folder is only for them. When something else lies in it, that moves aside, so nothing gets lost and the game starts."""
    from .stock_vfs import prepare_launch
    layer, note = (exe.parent / name for name in CARS)
    for path in (layer / "stream/addon").glob("*_ride.zcd"):            # how somebody sits on a motorbike: made anew after this, by pose_files() in modkit/ingame.py
        path.unlink()
    try:
        prepare_launch(exe.parent, provider, index)
        return
    except ValueError as exc:
        if not layer.exists() and not note.exists():
            raise
        print("The folder of the cars is made anew:", exc, flush=True)
    ours = {}
    with contextlib.suppress(OSError, ValueError):
        ours = json.loads(note.read_text(encoding="utf-8"))
    aside = exe.parent / time.strftime("mods-kept-%Y%m%d-%H%M%S")
    if layer.exists():
        layer.rename(aside)
    note.unlink(missing_ok=True)
    prepare_launch(exe.parent, provider, index)
    for path in sorted(aside.rglob("*"), key=lambda p: -len(p.parts)) if aside.is_dir() else ():         # only what is not ours is kept
        with contextlib.suppress(OSError):
            rel = path.relative_to(aside)
            if path.is_dir():
                path.rmdir()
            elif rel.parts[0] == ".vise_cache" or ours.get(rel.as_posix()) == forge.digest(path):
                path.unlink()
    with contextlib.suppress(OSError):
        aside.rmdir()


GRAPHICS, GAMES = r"Software\Microsoft\DirectX\UserGpuPreferences", r"System\GameConfigStore\Children"


def _in_windows(key, name):
    import winreg
    with contextlib.suppress(OSError):
        return winreg.QueryValueEx(key, name)[0]


def like_in_windows(stock, exe, kind):
    """Windows keeps two things by the place of a program: which graphics card it gets on a PC with two of them, and that it is a game (game mode, and with some Ryzens the half of
    the processor with the big cache). The copy lies in another place, so it gets what the person's launcher has there. LARP More Better sets both before every start
    of its own, and so do we for its copies. What somebody has set for the copy itself stays."""
    if os.name != "nt" or os.environ.get("ASTRAXO_QUIET"):
        return
    import winreg
    user, both = winreg.HKEY_CURRENT_USER, winreg.KEY_READ | winreg.KEY_SET_VALUE
    wish = "GpuPreference=2;" if kind == "lmb" else None
    with contextlib.suppress(OSError):
        with winreg.OpenKey(user, GRAPHICS) as key:
            wish = None if _in_windows(key, str(exe)) else _in_windows(key, str(stock)) or wish
    with contextlib.suppress(OSError):
        if isinstance(wish, str):
            with winreg.CreateKeyEx(user, GRAPHICS, 0, both) as key:
                winreg.SetValueEx(key, str(exe), 0, winreg.REG_SZ, wish)
    flags, known = 0x11 if kind == "lmb" else None, False
    with contextlib.suppress(OSError):
        with winreg.OpenKey(user, GAMES) as games:
            for name in [winreg.EnumKey(games, i) for i in range(winreg.QueryInfoKey(games)[0])]:
                with contextlib.suppress(OSError), winreg.OpenKey(games, name) as game:
                    place = str(_in_windows(game, "MatchedExeFullPath") or "").lower()
                    known = known or place == str(exe).lower()
                    if place == str(stock).lower() and isinstance(_in_windows(game, "Flags"), int):
                        flags = _in_windows(game, "Flags")
    with contextlib.suppress(OSError):
        if flags is not None and not known:
            with winreg.CreateKeyEx(user, f"{GAMES}\\AstraXOModkit-{exe.parent.parent.name}", 0, both) as game:
                winreg.SetValueEx(game, "MatchedExeFullPath", 0, winreg.REG_SZ, str(exe))
                winreg.SetValueEx(game, "Flags", 0, winreg.REG_DWORD, flags)


def forget(exe):
    """The copy is deleted, so is what Windows knows about it."""
    if os.name != "nt":
        return
    import winreg
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, GRAPHICS, 0, winreg.KEY_SET_VALUE) as key:
        winreg.DeleteValue(key, str(exe))
    with contextlib.suppress(OSError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{GAMES}\\AstraXOModkit-{exe.parent.parent.name}")


def _menu_of_the_unlocker(source, target):
    """The add-on for more generated pictures keeps its settings beside the program. The newest ones count. After the launcher's own start its menu stays closed until somebody
    presses Backspace, and so it does here."""
    for name in ("MFG-Unlocker/RTX40MFG-UI.ini", "RTX40MFG-UI.ini"):
        theirs, mine = source / name, target / name
        if theirs.is_file() and (not mine.is_file() or mine.stat().st_mtime_ns < theirs.stat().st_mtime_ns):
            mine.parent.mkdir(exist_ok=True)
            shutil.copy2(theirs, mine)
    path = target / "RTX40MFG-UI.ini"
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines() if path.is_file() else []
    if not any(re.fullmatch(r"\s*FirstLaunchMenuShown\s*=\s*1\s*", line, re.I) for line in lines):
        lines = [line for line in lines if not re.match(r"\s*FirstLaunchMenuShown\s*=", line, re.I)]
        at = next((i + 1 for i, line in enumerate(lines) if line.strip().lower() == "[overlay]"), None)
        if at is None:
            lines, at = [*lines, "[Overlay]"], len(lines) + 1
        lines.insert(at, "FirstLaunchMenuShown=1")
        _write(path, "\n".join(lines) + "\n")


def _roomy(path):
    """LARP More Better asks Windows for big pieces of memory, except on a PC with 16 GB or less, or when somebody has chosen the small way."""
    import ctypes
    import tomllib
    way = "auto"
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError):
        way = str(tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))["graphics"]["low_memory"]).lower()
    if way != "auto" or os.name != "nt":
        return way in ("off", "auto", "false")
    memory = ctypes.create_string_buffer(64)
    memory[0:4] = (64).to_bytes(4, "little")
    return bool(ctypes.windll.kernel32.GlobalMemoryStatusEx(memory)) and int.from_bytes(memory.raw[8:16], "little") > 16 << 30


LIBRARIES = ("DLSS_PATH", "FSR_PATH", "XESS_PATH", "STREAMLINE_DIR", "SDL_PATH", "SHADER_REPLACE")
MAKING = {"making", "logs"}             # folders inside `native` a launcher works in. What is finished lies beside them
UNFINISHED = re.compile(r"preparing\..+|.+\.part")           # its mark that it is at work right now, which each copy needs for itself, and files it has not finished


def bring_made(source, target, wanted=None, link=True):
    """What a launcher has made out of the player's own game to play it as a program of its own: the shaders for this card, and that program. It takes half an hour the first time, so
    the private copy takes over what is there already. On the same drive a file gets a second name instead of a second copy: a launcher never writes into a finished one, it makes a
    new one and puts it in its place. What the copy has made anew itself stays. Returns how many files came."""
    came = 0
    if not source.is_dir():
        return 0
    for path, rel, info in everything(source, "."):
        if info is None or rel.parts and rel.parts[0].lower() in MAKING or UNFINISHED.fullmatch(rel.name.lower()) or wanted and not wanted(rel):
            continue
        there = target / rel
        with contextlib.suppress(OSError):
            if there.stat().st_mtime_ns >= info[1]:
                continue
        fresh = there.with_name(".new-" + there.name)
        there.parent.mkdir(parents=True, exist_ok=True)
        fresh.unlink(missing_ok=True)
        try:
            if not link:
                raise OSError("a settings file: what is changed in the game does not change the person's own")
            os.link(path, fresh)
        except OSError:                     # another drive, or one without second names
            shutil.copy2(path, fresh)
        os.replace(fresh, there)
        came += 1
    return came


def whole_start(exe, stock, env, game, config):
    """LARP More Better from 0.9 on and FUNK 3 have no program in front of the game any more. Their window starts the game's own program and says everything in variables (launch.rs of
    LARP More Better 0.9.1, START.cmd and launcher.rs of FUNK 3.1), and so do we. What they made out of the game stays where it is or gets a second name, never a second copy."""
    env["LARP_GAME_DIR"], here = str(game), exe.parent
    if families.is_funk(exe):
        env.setdefault("LARP_DSTORAGE_CACHE_GB", "15")
        bring_made(stock.parent, here, lambda rel: len(rel.parts) == 1 and rel.name.lower().startswith("render."))
        bring_made(stock.parent.parent, here.parent, lambda rel: rel.as_posix().lower() in ("env.ini", "options.ini", "fidelity.txt") or rel.parts[0].lower() == "locales", link=False)
        return Alone([str(exe), "-skipToIIS"])
    root = stock.parent
    settings, folder_and_switches = _config(root), _baked(root)
    graphics, packs = settings.get("graphics") or {}, root / "packs"
    for key, value in (settings.get("overrides") or {}).items():
        key = key.strip().upper()
        if re.fullmatch("LARP_[A-Z0-9_]+", key) and key[5:] not in STAY:
            if str(value):
                env[key] = str(value)
            else:
                env.pop(key, None)
    env.update(folder_and_switches[1])
    env.update(LARP_SHADER_PACK_ONLY="0", LARP_PROGRESS_FILE=str(here / "logs/prewarm-progress.json"))
    (here / "logs").mkdir(exist_ok=True)
    if config:
        env["LARP_CONFIG"] = config
    if packs.is_dir() and all((here / name).is_file() for name in ("dstorage.dll", "dstoragecore.dll")):
        env.update(LARP_TTPF_PACKS=str(packs), LARP_PC_DSTORAGE="1")
    for key, name, file in (("STREAMLINE_DIR", "streamline", "sl.interposer.dll"), ("FSR_PATH", "fsr", "amd_fidelityfx_loader_dx12.dll"), ("XESS_PATH", "xess", "libxess.dll"),
                            ("DLSS_PATH", "dlss", "nvngx_dlss.dll"), ("DLSS_PATH", "streamline", "nvngx_dlss.dll")):
        if (here / "bin" / name / file).is_file():
            env.setdefault("LARP_" + key, str(here / "bin" / name))
    if str(graphics.get("prewarm_tier") or "full") != "full":
        env["LARP_PREWARM_TIER"] = str(graphics["prewarm_tier"])
    if graphics.get("compile_speed") in ("max", "high", "low"):
        env["LARP_PIPELINE_WORKERS"] = graphics["compile_speed"]
    return Alone([str(exe), "-skipToIIS"])


class Alone(list):
    """A whole command line, with another program than the copy's first one in front."""


VODKA_NATIVE = "native/vodka-native.exe"


def vodka_native(exe, launch, env, cache, game, maker):
    """Vodka Continued with its native renderer, the way its window starts it (process/native.rs of 1.1.5): another program with the same settings. What it makes out of the game lies
    below the shaders of the person's own launcher, so nothing is made twice. It takes VISE only when somebody names both files by their sums."""
    env.update(LARP_CONSOLE="series-s" if launch.get("console") == "series-s" else "series-x", VODKA_NATIVE_ROOT=str(cache / "native"),
               VODKA_NATIVE_VISE=":".join(forge.digest(exe.parent / name).upper() for name in ("xinput1_4.dll", "vise_core.dll")))
    words = Alone([str(exe.parent / VODKA_NATIVE), "play", str(game), "--hosted"])
    if maker == "nvidia":
        words.append("--nvidia")
    if launch.get("prepareMode") == "full" and not launch.get("lazyPipelines"):
        words.append("--warmup-learned")
    if launch.get("skipIntro") is False:
        words += ["--intro", "show"]
    for key, name in (("streamBudget", "LARP_STREAM_BUDGET_MB"), ("cardBudget", "LARP_CARD_BUDGET_MB")):
        if type(launch.get(key)) is int and launch[key] > 0:
            env[name] = str(launch[key])
            if key == "cardBudget":
                words += ["--card-budget", str(launch[key])]
    return words


def attach(exe, env, *, external=False, game=None):
    """Give this start the person's own saves, cache and settings. Returns what the launcher's own window would add to the command line, or a whole command line (Alone).
    external: that window starts the game itself and has passed all of it on already."""
    from .runner_storage import addon_for, apply_launcher_settings, apply_runtime_paths, graphics_card, tequila_own
    data = policy(exe)
    only = families.native_only(exe)                            # Tequila 2.0: nothing but the native way
    stock, cache, saves, settings = storage(exe)
    name, mine, words = data.get("word") or "LARP", {}, []
    launch, home = settings.get("launch") or {}, Path(data["saves"]) / "bin" if data.get("saves") else stock.parent        # home: where the person's own launcher keeps its add-ons
    if data["kind"] == "lmb" and families.whole_game(exe):
        home = stock.parent / "bin"
    if external:
        pass
    elif data["kind"] == "other":
        switches, words = families.last_start(stock, name)
        env.update(switches)
        words = [*families.own_words(stock, name, saves), *words]
        mine.update({"LARP_" + key: str(path) for key, path in families.own_files(stock, name).items()})
        if (stock.parent / "bindings.ini").is_file():           # the person's own keys lie beside the program. The copy would make itself a new file with the usual ones
            mine["LARP_MNK_BINDINGS"] = str(stock.parent / "bindings.ini")
    else:
        if "engine" in launch:                                  # Tequila's window takes these away from what Windows brings along
            for key in [key for key in env if key.upper() in tequila_own(only) and key.upper() != "LARP_ENGINE"]:
                del env[key]
        if launch.get("engine") == "native" or only:            # what was chosen in Tequila's window. If this PC can't, it starts the classic way by itself. From 2.0 on there is
            mine["LARP_ENGINE"] = "native"                      # no other, also when an old settings file still says "classic" (config.rs of 2.0.0)
        if settings or data["kind"] == "vodka":                 # a Vodka nobody has opened yet has the usual settings
            apply_launcher_settings(settings, mine, stock, data=saves)
        if data["kind"] == "vodka":
            mine["LARP_LOG"], env["NO_COLOR"] = "info", "1"
    if data["kind"] == "lmb" and not external:
        if (path := settings.get("lmbConfig")) and _roomy(path):
            env.setdefault("MIMALLOC_ALLOW_LARGE_OS_PAGES", "1")
        with contextlib.suppress(OSError, ValueError):
            launch = {"console": "series-s" if str(_toml(Path(path).parent)[0].get("console")).lower() == "series-s" else "series-x"} if path else {}
    if not external and data["kind"] != "vodka":
        path = addon_for(home)
        maker, card = graphics_card()
        if path and maker in ("nvidia", "") and card in ("turing", "ampere", ""):          # an RTX 40 has a way of its own in these launchers, an RTX 50 needs none
            mine["LARP_MFG_UNLOCKER_DLL"] = str(path)           # whether it is used stands in the settings of these launchers, except beside the program: there it was always on
            if path.parent == home:
                mine["LARP_MFG_UNLOCKER"] = "1"
    if not external:
        with contextlib.suppress(OSError):
            if mine.get("LARP_MFG_UNLOCKER_DLL") or mine.get("LARP_MFG_UNLOCKER"):
                _menu_of_the_unlocker(home, exe.parent)
        like_in_windows(stock, exe, data["kind"])
        program = exe.read_bytes() if launch else b""
        for flag, key in (("--console", "console"), ("--stream-budget", "streamBudget"), ("--card-budget", "cardBudget")):
            value = launch.get(key)
            if type(value) in (str, int) and families.checked(flag, str(value)) and (str(value) if key == "console" else flag).encode() in program:
                words += [flag, str(value)]
    for part in LIBRARIES:                          # graphics libraries come from the copy, which was checked, not from somewhere else
        env.pop(f"{name}_{part}", None)
        mine.pop("LARP_" + part, None)
    apply_runtime_paths({"lmbConfig": ""} if data["kind"] == "lmb" else {}, mine, exe)
    if name in families.HOOKS:
        mine["LARP_LOAD_DLLS"] = ";".join(str(exe.parent / name) for name in (forge.HOOK, forge.FIRST) if (exe.parent / name).is_file())           # its way to start VISE, and the game waits for it. What the person lists there for the launcher's own start stays out: two loaders get in each other's way
        if game:                                                        # they bring a list of the shaders the game really draws with. Without the folder they don't know the build, leave the list alone and make ten times as many before the first start goes on
            mine["LARP_GAME_DIR"] = str(game)
        for key, folder in (("DLSS_PATH", "streamline"), ("FSR_PATH", "fsr")):
            if (exe.parent / folder).is_dir():
                mine["LARP_" + key] = str(exe.parent / folder)          # all of NVIDIA's files lie in one folder there
    if name in families.NATIVE.values() or mine.get("LARP_ENGINE") == "native" or only:
        listed = {key.lower() for key in data["files"]}         # what came with the copy and was checked stays: after an update of Tequila its new libraries would not fit this tequila.exe
        bring_made(stock.parent / "native", exe.parent / "native", lambda rel: ("native/" + rel.as_posix()).lower() not in listed)
    if name == "SUSPECT_NATIVE":
        mine.update(LARP_HOME=str(stock.parent / "home"), LARP_UPDATE_CHECK="0")
    mine.update(LARP_DATA_DIR=str(saves), LARP_CACHE_DIR=str(cache))
    for key in ("LARP_DATA_DIR", "LARP_CACHE_DIR"):
        env.pop(key, None)
    env.update({name + key[4:]: value for key, value in mine.items()})
    print("Using the saves, settings and cache of your own launcher.", flush=True)
    if game and not external and families.whole_game(exe):
        return whole_start(exe, stock, env, game, settings.get("lmbConfig"))
    if not external and game and launch.get("renderer") == "native" and (exe.parent / VODKA_NATIVE).is_file():
        if b"VODKA_NATIVE_VISE" in (exe.parent / VODKA_NATIVE).read_bytes():
            return vodka_native(exe, launch, env, Path(cache), Path(game), graphics_card()[0])
        print("Native of this Vodka Continued is too old for cars, so the game starts with the other renderer. An update of your launcher brings the new one.", flush=True)
    return words
