"""Who is who among the launchers, and where each keeps its saves and settings (Astra XO Modkit).

Nearly every launcher that plays GTA VI on the PC comes from the same program, LARP. They start the game with the same words,
`NAME.exe run GAME --execute`, and take their folders from variables with a word of their own in front: LARP_DATA_DIR for
Vodka, JAXE_DATA_DIR for Jaxe. That word stands in the program itself, so one nobody has heard of works, too.

The names of the programs and the folders many of them use were collected by VISE (letilav0, MIT) and by gta6-save-to-anything
(Noamb15, MIT). Saves are only looked for here, never opened.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import threading

NAMES = {"vodka": "Vodka", "pascalvodka": "PascalVODKA", "tequila": "Tequila", "jaxe": "Jaxe", "larp": "LARP", "larpcity": "LarpCity", "larp-city": "LarpCity", "larp-amd": "LARP AMD",
         "larp-dilih": "DILIH", "dilih": "DILIH", "minixs": "MiniXS", "gimzzy": "GIMZZY", "gimmzy": "GIMZZY", "revictory": "ReVIctory", "victory": "VIctory", "justcity": "JustCity",
         "darlinglucia": "DarlingLucia", "oceandrive": "OceanDrive", "suspect": "Suspect", "suspect-classic": "Suspect Classic", "suspect-native": "Suspect Native", "victory-suspect": "VIctory Suspect", "funk": "FUNK", "coroq": "Coroq",
         "coroq-engine": "Coroq", "kelvaroq": "Kelvaroq", "kelvaroq-engine": "Kelvaroq", "darner": "Darner", "kittygasm": "KittyGasm", "xmem": "xmem", "revive-runtime": "Project ReVIve"}
STEMS = (*NAMES, "sousa", "darner", "kestrel-next", "clancy", "palmline", "yotikz", "leonida", "leila", "bandaid", "foxhound", "vesper", "thanos", "aura", "ditto", "everclear", "larpslop",
         "anachronic")
SURE = re.compile(r"(?:pascal)?vodka[\w .+-]*\.exe", re.I)            # these are launchers for certain, the other names could be anything
# vodka-continued.exe, jaxe-rx6000.exe, tequila2.exe: a known name, alone or with something behind it
PROGRAM = re.compile(r"(?:%s)(?:(?:[-_ .+]|\d)[\w .+-]*)?\.exe|%s" % ("|".join(sorted(map(re.escape, STEMS), key=len, reverse=True)), SURE.pattern), re.I)
WINDOWS = re.compile(r"launcher|setup|install|update|crash|convert|baker|unins", re.I)     # their windows and tools
VODKA_LIKE = {"tequila": "app.tequila.launcher"}        # launchers with a window like Vodka's keep its settings below %APPDATA% under a name like this
VODKA = "app.skuza.vodka"
MADE = {"native", "radv"}               # folders inside a launcher with programs it makes or keeps for itself, with the same names: tequila.exe is the game there, Jaxe has a second one for AMD's open driver
ENGINE = re.compile(r"(?:kelva|co)roq-engine\.exe|suspect-native\.exe", re.I)              # only these keep the launcher itself in there, their windows lie one folder above
NATIVE = {b"darner_native.dll": "DARNER", b"suspect_native.dll": "SUSPECT_NATIVE"}      # programs that know no other way than the native one, and the word in front of their folders. They take
#                                       the same command line without spelling it out: `run GAME --execute` stands in the tests of Darner's main.rs, and Suspect Native is made from it
GAMES = {"larp.exe": "larp_runtime.dll", "funk.exe": "hustler_game.dll"}           # programs that are the whole game, and the library of the launcher behind them, see whole_game
LATER = {"tequila.exe", "darner.exe", "suspect-native.exe"}         # these go on making shaders behind a closed game, see processes.py
HOOKS = ("COROQ", "KELVAROQ")            # they name what they load in COROQ_LOAD_DLLS, and VISE has a file for that (forge_package.HOOK)
# Tequila from 2.0.0 on has no Classic any more: tequila.exe always makes and starts the game as a program of its own, out of what its zip brings in `native`
# (SHIPPED in launcher/src-tauri/src/native.rs of 2.0.0). Only that library still loads the controller library beside tequila.exe (ROOT_PROXIES in
# native/crates/tequila-pc/src/mods.rs). Its 2.0.0-legacy, and every version before, still has both ways and reads LARP_ENGINE (Astra XO Modkit).
TEQUILA_NATIVE = ("native/tequila_native.dll", "native/tequila-native.exe", "native/D3D12/D3D12Core.dll")
_WORD = re.compile(rb"([A-Z][A-Z0-9]{1,18})_(DATA|CACHE|GAME)_DIR")
_ENDS = (b"_DATA_DIR", b"_CACHE_DIR", b"_GAME_DIR")             # how every match of _WORD ends
_PLAIN = re.compile(r"[A-Za-z0-9_.,:+-]{1,64}")
LOOKS = 1               # raise it when what a look into a program searches for changes: every look on the drive is made again
KEEP = 400              # looks kept on the drive, the newest ones


# ------------------------------------------------------------------ looks into programs, kept on the drive

_looks, _guard = None, threading.Lock()


def _stamp(path):
    try:
        s = os.stat(path)
        return [s.st_size, s.st_mtime_ns]
    except OSError:
        return None


def _rules():
    """What a look depends on besides the program: LOOKS, and the code that looks. So a forgotten LOOKS can't leave a wrong answer behind."""
    here = Path(__file__).parent
    sign = hashlib.sha256(str(LOOKS).encode())
    for name in ("families.py", "direct.py", "runner_selection.py"):
        try:
            sign.update((here / name).read_bytes())
        except OSError:
            sign.update(name.encode())
    return sign.hexdigest()[:16]


def _store():
    from project import HOME
    return Path(HOME) / "program-looks.json"


def _load():
    """The looks on the drive. A missing or damaged file, or one of other rules, is an empty one."""
    try:
        data = json.loads(_store().read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("rules") == _rules() and isinstance(data.get("found"), dict):
            return data["found"]
    except (OSError, ValueError):
        pass
    return {}


def _keep(key, answer):
    """Write one new look. Another process may have written its own meanwhile: those stay. The file is replaced in one step, so a reader never sees half of it."""
    _looks[key] = answer
    found = {**_load(), **_looks}
    found = dict(list(found.items())[-KEEP:])
    try:
        store = _store()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=store.parent, prefix=".looks-", suffix=".tmp", delete=False) as f:
            json.dump({"rules": _rules(), "found": found}, f)
        try:
            os.replace(f.name, store)
        finally:
            Path(f.name).unlink(missing_ok=True)
    except OSError:
        pass            # somebody reads it right now, or the drive is full: it is looked at again next time


def looked(kind, exe, beside, look):
    """What look() finds in this program, remembered on the drive while the program and the files beside it that the look reads stay the same.
    A look reads the whole program: with 13 launchers the first question after every start took ten seconds. Only looks are kept here, never fingerprints."""
    global _looks
    exe = Path(exe)
    stamp = _stamp(exe)
    if stamp is None:
        return look()
    key = json.dumps([kind, str(exe), stamp, [_stamp(exe.parent / name) for name in beside]])
    with _guard:
        if _looks is None:
            _looks = _load()
        if key in _looks:
            return _looks[key]
    answer = look()
    with _guard:
        _keep(key, answer)
    return answer


def whole_game(exe):
    """The library of the launcher behind a program that is the whole game, else None. LARP More Better from 0.9 on and FUNK 3 make such a program on each PC, out of the player's
    own files. It takes no words like `run GAME`: the folders and everything else stand in variables, and what a launcher knows is in that library."""
    exe = Path(exe)
    name = GAMES.get(exe.name.lower())
    return exe.parent / name if name and (exe.parent / name).is_file() else None


def native_only(exe):
    """Is this a Tequila that knows only the native way, 2.0.0 or newer? Its program names its native library, and no longer the variable that chose between the two ways.
    Only a look into the program, kept on the drive like the others (Astra XO Modkit)."""
    exe = Path(exe)
    return exe.suffix.lower() == ".exe" and exe.is_file() and looked("native-only", exe, TEQUILA_NATIVE[:1], lambda: _native_only(exe))


def _native_only(exe):
    try:
        data = exe.read_bytes() if exe.stat().st_size < 512 << 20 else b""
    except OSError:
        return False
    return b"tequila_native.dll" in data and b"LARP_ENGINE" not in data and b"LARP_DATA_DIR" in data


def is_funk(exe):
    return Path(exe).name.lower() == "funk.exe"


def is_window(exe):
    """Is this only the window of a launcher? The owner had renamed vodka-continued-launcher.exe to Vodka.exe, and it was taken for a launcher of its own.
    The program that runs the game writes into a console. Its window does not, and shows a page like a browser."""
    return looked("window", exe, (), lambda: _is_window(Path(exe)))


def _is_window(exe):
    try:
        with exe.open("rb") as f:
            head = f.read(4096)
        at = struct.unpack_from("<I", head, 60)[0]
        return head[at:at + 4] == b"PE\0\0" and struct.unpack_from("<H", head, at + 92)[0] == 2 and b"webview2" in exe.read_bytes().lower()
    except (OSError, struct.error):
        return False


def title(path):
    """What people call this program: "Vodka Continued" for vodka-continued.exe."""
    if is_funk(path) and whole_game(path):          # its older versions are launchers of another kind
        return "FUNK 3"
    stem = Path(path).stem
    return NAMES.get(stem.lower()) or (" ".join(NAMES.get(w.lower(), w.capitalize()) for w in re.split(r"[-_ ]+", stem) if w) if PROGRAM.fullmatch(Path(path).name) else stem)


def word(data, stem=""):
    """The word in front of its folders, "LARP" for most of them, or "" when it has none."""
    for mark, name in NATIVE.items():
        if mark in data and (name + "_DATA_DIR").encode() in data:
            return name
    found = {"DATA": set(), "CACHE": set(), "GAME": set()}
    for name, what in _words(data):
        name = name.decode()
        # Texts lie in the program without a gap: LARP_CACHE_DIRLARP_DATA_DIR
        found[what.decode()].add(name[3:] if name.startswith("DIR") and len(name) > 5 else name)
    both = found["DATA"] & (found["CACHE"] | found["GAME"])
    short = re.sub("[^A-Z0-9]", "", stem.upper())
    return min(both, key=lambda w: (not short.startswith(w), w != "LARP", len(w), w), default="")


def _words(data):
    """_WORD.findall(data), the same answer, but the regular expression only reads the few places where one of its endings stands.
    Across a whole program it took a third of a second. A name has at most 19 letters, so a match lies within 19 bytes before its ending."""
    spots = []
    for end in _ENDS:
        at = data.find(end)
        while at >= 0:
            spots.append((max(0, at - 19), at + len(end)))
            at = data.find(end, at + 1)
    found, start, stop = [], 0, -1
    for a, b in sorted(spots):
        if a <= stop:           # two places that touch are read as one, as the whole program would be
            stop = max(stop, b)
            continue
        if stop >= 0:
            found += _WORD.findall(data, start, stop)
        start, stop = a, b
    if stop >= 0:
        found += _WORD.findall(data, start, stop)
    return found


# ------------------------------------------------------------------ settings and saves

def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.stat().st_size <= 1 << 22 else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def beside(stock):
    """A portable Vodka keeps everything in its own folder."""
    return (stock.parent / "launcher-config.json").is_file() or (stock.parent / "vodka-portable.txt").is_file()


def window_settings(stock):
    """The settings file of a launcher with a window like Vodka's, there or not, or None for the other launchers. The one that names this program counts, whoever made it."""
    if beside(stock):
        return stock.parent / "launcher-config.json"
    roaming = Path(os.environ["APPDATA"])
    for path in sorted(roaming.glob("app.*/launcher-config.json")):
        try:
            if path.parent.name != VODKA and Path(_read(path)["paths"]["larpExe"]) == stock:
                return path
        except (KeyError, TypeError):
            continue
    stem = stock.stem.lower()
    if SURE.fullmatch(stock.name):
        return roaming / VODKA / "launcher-config.json"
    return next((roaming / folder / "launcher-config.json" for name, folder in VODKA_LIKE.items() if stem.startswith(name)), None)


def _played(folder):
    """When somebody saved the game in this folder last, or 0."""
    best = 0
    try:
        for title_ in folder.iterdir():
            if re.fullmatch("[0-9A-Fa-f]{8}", title_.name) and (title_ / "saves").is_dir():
                best = max(best, 1, *(p.stat().st_mtime for p in (title_ / "saves").glob("*/*")))
    except OSError:
        pass
    return best


def saves_of(stock, prefix):
    """The folder where a launcher without such a window keeps its saves: what Windows was told, or the place where somebody played last, or the one it takes by itself."""
    if is_funk(stock):
        return _funk(stock, "DATA_DIR", "data")
    if home := _home_with_versions(stock):          # Suspect's window listens to nobody else
        return home / "data"
    if prefix == "SUSPECT_NATIVE":              # nor does it for this one (native.rs)
        return stock.parent / "home/data"
    if told := os.environ.get(prefix + "_DATA_DIR"):
        return Path(told)
    if prefix in HOOKS:
        return _place(stock, prefix, "data")
    if prefix == "DARNER":
        return _darner("DATA_DIR", "data")
    local, stem = Path(os.environ["LOCALAPPDATA"]), stock.stem.lower()
    names = dict.fromkeys((prefix.lower(), stem, re.split("[-_ ]", stem)[0]))
    places = [*(local / name / "data" for name in names), stock.parent / "data", stock.parent.parent / "data"]
    best = max(places, key=_played)
    return best if _played(best) else places[0]


def _funk(stock, name, usual):
    """The saves or the shaders of FUNK 3: a folder named in env.ini beside its START.cmd, or the place of Hustler, which it is made from (folder_path in its launcher.rs)."""
    home, told = stock.parent.parent, ""
    try:
        for line in (home / "env.ini").read_text(encoding="utf-8-sig", errors="replace").splitlines():
            key, sign, value = line.partition("=")
            if sign and key.strip().upper() == "LARP_" + name:
                told = value.strip().strip('"')
    except OSError:
        pass
    return home / told if told else Path(os.environ["LOCALAPPDATA"]) / "Hustler" / usual


def _darner(name, usual):
    """The saves or the shaders of Darner: Windows says so, or somebody picked a folder in its menu (F1, Tools), which stands in folders.txt, or they lie in the usual place."""
    home = Path(os.environ["LOCALAPPDATA"]) / "darner"
    try:
        rows = dict(line.split("=", 1) for line in (home / "folders.txt").read_text(encoding="utf-8-sig").splitlines() if "=" in line and not line.lstrip().startswith(("#", ";")))
    except (OSError, ValueError):
        rows = {}
    rows = {key.strip(): value.strip().strip('"') for key, value in rows.items()}
    for key, more in (("DARNER_" + name, ""), ("DARNER_HOME", usual)):
        told = os.environ.get(key) or rows.get(key) or ""
        if told and Path(told).is_absolute():
            return Path(told) / more
    return home / usual


def _home_with_versions(stock):
    """Suspect keeps every version of itself in versions\\v3.2.1 of one folder, and the saves, the settings and the shaders beside that. The whole folder may lie anywhere."""
    home = stock.parent.parent.parent
    return home if stock.parent.parent.name.lower() == "versions" and (home / "data").is_dir() else None


def _older(stock):
    """Up to 2.0.0-beta Suspect kept its settings in an .ini and its shaders in suspect-cache (LAST_INI in its dialect.rs)."""
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-(.+))?", stock.parent.name.lower())
    number = tuple(map(int, found.groups()[:3])) if found else (9,)
    return number < (2, 0, 0) or number == (2, 0, 0) and (found[4] or "z") <= "beta"


def cache_of(stock, prefix, saves):
    """The folder with the shaders of a launcher without a window like Vodka's. A new one costs the person many minutes."""
    if is_funk(stock):
        return _funk(stock, "CACHE_DIR", "cache")
    if home := _home_with_versions(stock):          # a folder chosen in its window stands in a note, as ...\\suspect-cache. This program takes the one beside it
        name = "suspect-cache" if _older(stock) else "suspect-cache-2"
        try:
            chosen = Path((home / "cache-folder.txt").read_text(encoding="utf-8-sig").strip())
            if chosen.is_absolute() and chosen.name == "suspect-cache" and chosen.parent.is_dir():
                return chosen.with_name(name)
        except (OSError, ValueError):
            pass
        return home / name
    if prefix == "SUSPECT_NATIVE":              # native_cache_in in its cachesize.rs
        own = stock.parent / "home/cache-next"
        holds = lambda folder: folder.is_dir() and any(folder.iterdir())
        try:
            chosen = Path((stock.parent.parent / "cache-folder.txt").read_text(encoding="utf-8-sig").strip())
            chosen = chosen.with_name("suspect-cache-native") if chosen.is_absolute() and chosen.name else None
            return chosen if chosen and chosen.parent.is_dir() and (holds(chosen) or not holds(own)) else own
        except (OSError, ValueError):
            return own
    if told := os.environ.get(prefix + "_CACHE_DIR"):
        return Path(told)
    if prefix in HOOKS:
        return _place(stock, prefix, "cache")
    if prefix == "DARNER":
        return _darner("CACHE_DIR", "cache-next")
    return saves.parent / "cache"


def _own_window(stock, prefix):
    """(folder, settings, folder of the big files) of Coroq or Kelvaroq. Their window keeps its settings in a file without an ending. A folder named portable beside it holds
    everything instead of the PC (docs/settings.md of Coroq 1.6.1)."""
    name, portable = prefix.capitalize(), stock.parent.parent / "portable"
    roaming, local = (portable / "Roaming", portable / "Local") if portable.is_dir() else (Path(os.environ["APPDATA"]), Path(os.environ["LOCALAPPDATA"]))
    return roaming / name, _read(roaming / name / "settings"), local / name


def _place(stock, prefix, what):
    """The saves or the shaders: of the player who is chosen in the window, or the folder set there, or the usual one."""
    _, chosen, local = _own_window(stock, prefix)
    told = chosen.get(what)
    if what == "data" and chosen.get("profile"):            # PlayerProfiles.cs: the saves of a player lie in a folder data of theirs
        rows = chosen.get("profiles")
        own = next((p.get("folder") for p in (rows if isinstance(rows, list) else ()) if isinstance(p, dict) and p.get("id") == chosen["profile"]), None)
        told = str(Path(own) / "data") if isinstance(own, str) and own else told
    return Path(told) if isinstance(told, str) and Path(told).is_absolute() else local / what


def own_files(stock, prefix):
    """{"GRAPHICS_FILE": path, …}: the picture and the keys somebody has set in Coroq or Kelvaroq. Each game has a folder of its own there, the one changed last counts."""
    if prefix not in HOOKS:
        return {}
    home, _, _ = _own_window(stock, prefix)
    found = {}
    for key, name in (("GRAPHICS_FILE", "graphics.json"), ("KEYS_FILE", "overlay.toml")):
        files = [p for p in (*home.glob("games/*/" + name), home / name) if p.is_file()]
        if files:
            found[key] = max(files, key=lambda p: (p.parent != home, p.stat().st_mtime))
    return found


def own_words(stock, prefix, saves):
    """What a launcher without such a window puts behind --execute itself: its settings file and the console it plays."""
    if prefix in HOOKS:
        chosen = _own_window(stock, prefix)[1]
        rows = (("--console", chosen.get("console") or "series-x"), ("--stream-budget", chosen.get("streamBudget") or ""), ("--card-budget", chosen.get("cardBudget") or ""))
        return [word for flag, value in rows if checked(flag, str(value)) for word in (flag, str(value))]
    home = _home_with_versions(stock)
    path = home / "data/suspect.toml" if home else None
    if not path or not path.is_file() or _older(stock):
        return []
    words = ["--config", str(path)]
    try:
        import tomllib
        console = str((tomllib.loads(path.read_text(encoding="utf-8-sig")).get("meta") or {}).get("console") or "")
        if checked("--console", console):
            words += ["--console", console]
    except (OSError, ValueError, AttributeError):
        pass
    return words


def last_start(stock, prefix):
    """(switches, words of the command line) of the last normal start, from the note Jaxe writes for each one: logs\\settings-*.txt. Only plain values, no paths."""
    notes = [p for folder in (stock.parent.parent, stock.parent) for p in (folder / "logs").glob("settings-*.txt")] if (stock.parent.parent / "logs").is_dir() or (stock.parent / "logs").is_dir() else []
    switches, words = {}, []
    for note in sorted(notes, key=lambda p: p.name)[-1:]:
        try:
            lines = note.read_text(encoding="utf-8-sig", errors="replace").splitlines() if note.stat().st_size <= 1 << 20 else []
        except OSError:
            return {}, []
        for line in lines:
            name, sign, value = line.partition("=")
            if sign and re.fullmatch(re.escape(prefix) + "_[A-Z0-9_]+", name) and _PLAIN.fullmatch(value) and not re.search(r"_(?:DIR|PATH|DLL|FILE|HOST|SCRIPT|SESSION|PROFILE|NO_MODS|IDENTITIES)$", name):
                switches[name] = value
            if line.startswith("command: "):
                parts = line[9:].split()
                words = [w for pair in zip(parts[::2], parts[1::2]) for w in pair if checked(*pair)]
    return switches, words


CONSOLE = re.compile(r"(?:series|ps5)[a-z0-9-]{0,12}")


def checked(flag, value):
    """The few words a launcher's window puts behind --execute."""
    return bool(flag == "--console" and CONSOLE.fullmatch(value) or flag in ("--stream-budget", "--card-budget") and re.fullmatch(r"\d{1,6}", value))
