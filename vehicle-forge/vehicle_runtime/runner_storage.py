"""Reuse a verified launcher profile while keeping Forge startup resources isolated."""
import ctypes
import os
import re
from pathlib import Path
import struct
import tempfile
import shutil
import uuid
from contextlib import ExitStack

from project import digest, load, save
from .filesystem import real_place
from .library import ordinary_path
from . import platform_support, runners
from .package_storage import scan, copy_verified


def identity(executable):
    checksum = digest(executable)
    name, _ = runners.HOSTS.get(checksum, (None, 0))
    spec = runners.PROFILES.get(name)
    if spec:
        return spec.profile_id
    local = runners.approval(executable, checksum)
    return local["runner"] if local else None


def is_lmb(executable):
    """LARP More Better keeps settings and saves in its own way, also in a version nobody has listed (Astra XO Modkit)."""
    from . import direct, families
    data = direct.policy(executable)
    return data["kind"] == "lmb" and not families.whole_game(executable) if data else (identity(executable) or "").startswith("lmb-")


def lmb_storage(stock, original_game):
    if not platform_support.IS_WINDOWS:
        return None
    import re
    import tomllib
    root = stock.parent.parent
    path = root / "lmb.toml"
    if not path.is_file():
        return None
    ordinary_path(path)
    config = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    meta = config["meta"]
    game = Path(meta["game_dir"])
    if game.is_file() and game.suffix.lower() == ".exe":
        game = game.parent
    if not game.is_absolute() or game.resolve(strict=True) != original_game.resolve(strict=True):
        raise ValueError("Check the LARP More Better game directory before launching.")
    overrides = config.get("overrides", {})
    data = Path(overrides.get("LARP_DATA_DIR") or root / "data")
    cache = meta.get("cache_dir") or overrides.get("LARP_CACHE_DIR")
    if not cache:
        slot = meta.get("cache_slot", "")
        if slot and not re.fullmatch(r"[a-zA-Z0-9_-]+", slot):
            raise ValueError("Invalid LARP More Better cache slot")
        cache = Path(os.environ["LOCALAPPDATA"]) / "larp-more-better" / ("cache-" + (slot or "v07"))
    cache = Path(cache)
    for folder in (data, cache):
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError("Reconnect LARP More Better data and cache storage.")
        ordinary_path(folder)
        if folder.resolve().is_relative_to(game.resolve()) or game.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Keep LARP More Better data outside GameData.")
    return stock, cache, data, {"lmbConfig": str(path)}


def launcher_storage(executable, original_game):
    """Use launcher paths only when its executable and game match verified inputs."""
    if not platform_support.IS_WINDOWS or not os.environ.get("APPDATA"):
        return None
    try:
        from .launcher_link import config_path, stock_path
        from . import direct
        if direct.policy(executable):
            return direct.window_storage(executable, original_game)
        target = identity(executable)
        if (target or "").startswith("lmb-"):
            stock = stock_path(executable)
            if not stock:
                return None
            return lmb_storage(stock, original_game)
        config = load(config_path(executable))
        paths = config["paths"]
        launcher = Path(paths["larpExe"])
        if not launcher.is_absolute():
            return None
        ordinary_path(launcher)
        from .launcher_link import original
        launcher = original(launcher)
        ordinary_path(launcher)
        if not target or target != identity(launcher):
            return None
        original_game = original_game.resolve(strict=True)
        if Path(paths["gameDir"]).resolve(strict=True) != original_game:
            return None
        cache = Path(paths["cacheDir"])
        data = Path(paths["dataDir"])
        for path in (cache, data):
            if not path.is_absolute():
                return None
            ordinary_path(path)
            if not path.is_dir() or path.is_relative_to(original_game) or original_game.is_relative_to(path):
                return None
        return launcher, cache, data, config
    except (OSError, ValueError, TypeError, KeyError):
        return None


def inventory(folder):
    if not folder.exists():
        return {}
    return {rel.as_posix():digest(path) for path,rel,info in scan(folder,Path()) if info is not None}


def check_previous_saves(private, data, marker):
    title = Path(runners.PROVIDER).parts[1]
    ordinary_path(marker, missing=True)
    local = inventory(private/title/"saves")
    if not local:
        return local
    current = inventory(data/title/"saves")
    if marker.is_file():
        previous = load(marker)
        if previous == {"data":str(data),"privateSaves":local}:
            return local  # The old private copy is unchanged since switching to the shared saves.
    if any(current.get(name) != checksum for name,checksum in local.items()):
        raise ValueError("Studio and the launcher contain different savegames. Back up both save folders and reconcile them with the launcher's save manager before continuing.")
    return local


OWNER = ".vehicleforge-provider.json"


def publish_provider(source, destination):
    """Publish only Forge's managed provider namespace in the canonical data directory."""
    platform_support.require_windows_runner()
    expected = inventory(source)
    if not expected or OWNER in expected:
        raise ValueError("Invalid private startup provider")
    # Create only the path beneath the validated launcher data directory.
    for folder in reversed((destination.parent,*destination.parent.parents)):
        ordinary_path(folder, missing=True)
        if not folder.exists():
            folder.mkdir()
    ordinary_path(destination, missing=True)
    if destination.exists():
        actual = inventory(destination)
        owner = destination/OWNER
        if not owner.is_file():
            raise ValueError("Existing Vise add-on provider belongs to another installation. Back it up and remove that provider before launching through Studio.")
        actual.pop(OWNER)
        if load(owner) != {"schema":1,"files":actual}:
            raise ValueError("Existing Vise add-on provider has changed. Back it up before replacing it.")
        if actual == expected:
            return
    temp = Path(tempfile.mkdtemp(prefix=".forge-provider-",dir=destination.parent))
    pending, backup = temp/"incoming", temp/"previous"
    committed = False
    try:
        for path,rel,info in scan(source,Path()):
            target = pending/rel
            if info is None:
                target.mkdir()
            else:
                copy_verified(path,target)
        if inventory(pending) != expected:
            raise ValueError("Startup provider verification failed")
        save(pending/OWNER,{"schema":1,"files":expected})
        with ExitStack() as transaction:
            if destination.exists():
                def restore():
                    if backup.exists():
                        backup.rename(destination)
                transaction.callback(restore)
                destination.rename(backup)
            def undo():
                if not pending.exists() and destination.exists():
                    destination.rename(pending)
            transaction.callback(undo)
            pending.rename(destination)
            transaction.pop_all()
            committed = True
    finally:
        if committed or not backup.exists():
            # Keep the original managed provider if rollback itself could not finish.
            shutil.rmtree(temp,ignore_errors=True)


SIZES = (3840, 2160), (2560, 1440), (1920, 1080), (1664, 936), (1600, 900), (1280, 720)      # the 16:9 ones a launcher offers


def main_screen():
    """(width, height) of the main screen, or None. In real pixels: Windows tells a program like this one smaller numbers when it shows everything bigger (Astra XO Modkit)."""
    if not platform_support.IS_WINDOWS:
        return None
    mode = ctypes.create_string_buffer(220)         # DEVMODEW, its size at 68 and the picture at 172
    struct.pack_into("<H", mode, 68, len(mode))
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, -1, mode):
        return None
    return struct.unpack_from("<II", mode, 172)


def screen_size(launch):
    """What the launcher makes of the resolution "Auto": the picture is no bigger than the screen. None leaves it to the game.
    Without this the game took its own size, 4K. On a smaller screen that is more than twice the work for nothing, and the graphics memory runs full (Astra XO Modkit)."""
    screen = None if launch.get("ultrawide") is True else main_screen()        # an ultrawide picture has a file of its own
    if not screen:
        return None
    wide, high = max(screen), min(screen)
    own = SIZES[1] if launch.get("console") == "series-s" else SIZES[0]
    if wide >= own[0] and high >= own[1]:
        return None
    return next((f"{w}x{h}" for w, h in SIZES if w <= wide and h <= high), None)


TITLE = "7952987A"                              # the number of the game. Every launcher names its folder of saves after it
UNLOCKERS = "MFGUnlocker.dll", "winmm.dll"
FAMILIES = (("titanrtx", "turing"), ("rtxa", "ampere"), ("rtx2050", "ampere"), ("rtx20", "turing"), ("gtx16", "turing"), ("rtx30", "ampere"), ("rtx40", "ada"), ("rtx50", "blackwell"))


def graphics_card():
    """(maker, family) of the card that draws the game, like ("nvidia", "ada") or ("amd", ""), and ("", "") when nobody knows. The one with the most memory of its own:
    many processors have a small one, too (Astra XO Modkit)."""
    if not platform_support.IS_WINDOWS:
        return "", ""
    pointer, best = ctypes.c_void_p, (0, "", "")

    def call(thing, place, *args, types=()):
        table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(pointer)))[0]
        return ctypes.WINFUNCTYPE(ctypes.c_long, pointer, *types)(table[place])(thing, *args)

    try:
        factory, number = pointer(), uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le                 # IDXGIFactory1
        if ctypes.WinDLL("dxgi").CreateDXGIFactory1(number, ctypes.byref(factory)):
            return "", ""
        for i in range(16):
            card, about = pointer(), ctypes.create_string_buffer(312)                                           # DXGI_ADAPTER_DESC1
            if call(factory, 12, i, ctypes.byref(card), types=(ctypes.c_uint, ctypes.POINTER(pointer))):         # EnumAdapters1
                break
            if not call(card, 10, about, types=(ctypes.c_char_p,)) and not struct.unpack_from("<I", about, 304)[0] & 2:       # GetDesc1, and not Windows' own drawn by the processor
                maker = {0x10DE: "nvidia", 0x1002: "amd", 0x8086: "intel"}.get(struct.unpack_from("<I", about, 256)[0], "")
                best = max(best, (struct.unpack_from("<Q", about, 272)[0], maker, about.raw[:256].decode("utf-16-le", "replace").split("\0")[0]))
            call(card, 2)
        call(factory, 2)
    except (OSError, AttributeError, ValueError):
        return "", ""
    return best[1], family(best[2]) if best[1] == "nvidia" else ""


def family(name):
    """The generation of an NVIDIA card from its name, the way the launchers tell them apart."""
    words = name.lower().split()
    for word, what in (("blackwell", "blackwell"), ("ada", "ada"), ("quadro", "turing")):
        if word in words and "rtx" in name.lower():
            return what
    plain = "".join(words)
    return next((what for word, what in FAMILIES if word in plain), "")


def choices_in_game(data):
    """What the person has set in the menu of the launcher inside the game (F10): {name: value}. Empty when nothing was changed there."""
    try:
        text = (Path(data)/TITLE/"settings.ini").read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return {}
    pairs = (line.partition("=") for line in text.splitlines() if line.strip()[:1] not in ("", "#", ";", "["))
    return {key.strip(): value.strip().lower() for key, _, value in pairs}


def unlocker(folder):
    """The Universal MFG-Unlocker that belongs to the launcher in this folder, or None (Astra XO Modkit). It gives an RTX 20, 30 or 40 more generated pictures,
    and has a menu of its own on Backspace. The launchers fetch it into a folder mfg. Some people put it beside the program by hand, as winmm.dll, and that may be any other mod."""
    for path in (*(folder/"mfg"/name for name in UNLOCKERS), folder/"winmm.dll"):
        try:
            if not path.is_file() or path.stat().st_size > 64 << 20:
                continue
            data = path.read_bytes()
            if path.parent != folder or any(word in data or word.decode().encode("utf-16-le") in data for word in (b"RTX40MFG", b"MFGUnlocker", b"MFG Unlocker", b"MFG-Unlocker")):
                return path
        except (OSError, ValueError):
            continue
    return None


ADDON = "https://github.com/dashdogy/MFG-Unlocker/releases/download/v1.7.3/MFGUnlocker-v1.7.3.zip"         # by dashdogy, MIT. The version both families of launchers trust
ADDON_SIZE, ADDON_PIN = 5365303, "004a22747fd00aa0ea906b5d9a6f2f7ef35578631b7f3849da73cba811cd1222"
ADDON_DLL = "ae31d1d40ad47c017e7a61c94b40ee828475ebc544bf4a84711c70b7fa46db7c"


def addon_home():
    """Where the modkit keeps the add-on somebody got with its button. Never in the person's launcher."""
    import workspace_paths
    from project import HOME
    return workspace_paths.root(HOME)/"Addons"/"MFG-Unlocker-1.7.3"


def our_addon():
    path = addon_home()/"mfg"/UNLOCKERS[0]
    return path if path.is_file() and digest(path) == ADDON_DLL else None


def addon_for(folder):
    """The launcher's own add-on, or the one from the modkit, or None."""
    return unlocker(folder) or our_addon()


def get_addon(say=lambda text: None):
    """Fetch it from its own page. Only when somebody has pressed the button for it."""
    import zipfile
    from .forge_package import download
    target = addon_home()/"mfg"/UNLOCKERS[0]
    if target.is_file() and digest(target) == ADDON_DLL:
        return target
    say("Getting the add-on for frame generation (5 MB)")
    archive = download(ADDON, ADDON_SIZE, ADDON_PIN, addon_home()/ADDON.rsplit("/", 1)[1])
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        file = Path(tmp)/target.name
        with z.open(UNLOCKERS[0]) as src, file.open("xb") as out:
            shutil.copyfileobj(src, out)
        if digest(file) != ADDON_DLL:
            raise ValueError("The add-on for frame generation is not the one it should be.")
        os.replace(file, target)
    archive.unlink(missing_ok=True)
    return target


def beside(launcher, places, folder, file):
    """A folder with graphics files: beside the program, or in bin in the folder of the game, where some people keep them."""
    game = Path(places.get("gameDir") or ".")
    return next((path for path in (launcher.parent/folder, *([game/"bin"/folder] if game.is_absolute() else ())) if (path/file).is_file()), None)


def frame_generation(launch, env, launcher, places, choices, card):
    """What makes the generated pictures. The launcher decides it before every start, by the graphics card and by what was chosen in the game. The add-ons for older
    NVIDIA cards stay where the launcher has them. The two of them crash together, and XeSS takes the place of every other one."""
    maker, kind = card
    generator, rate = choices.get("frame_generator", "default"), choices.get("frame_generation", "off").removesuffix("x")
    many = rate in ("2", "3", "4")
    if generator == "xess" and many:
        env["LARP_XESS_FG"] = rate
    xess, dlss = "LARP_XESS_FG" in env, many and generator in ("default", "dlss")
    if maker not in ("nvidia", ""):
        return
    small = launch.get("dlssInt8")
    small = small if isinstance(small, str) and small not in ("", "off", "auto", "default") else ""
    chosen = Path(launch.get("mfgUnlocker") or ".")
    if chosen.is_absolute() and chosen.is_dir():
        chosen = next((chosen/name for name in UNLOCKERS if (chosen/name).is_file()), chosen)
    game = Path(places.get("gameDir") or ".")
    path = chosen if chosen.is_absolute() and chosen.is_file() else unlocker(launcher.parent) or (unlocker(game/"bin") if game.is_absolute() else None)
    wanted = launch.get("useMfgUnlocker", True) is True or path == launcher.parent/"winmm.dll"          # beside the program it was always on
    if (not path or not wanted) and (ours := our_addon()):
        path, wanted = ours, True                   # somebody got it with the button of the modkit: that was a yes
    ready = not xess and beside(launcher, places, "streamline", "sl.interposer.dll")
    older = kind in ("turing", "ampere", "")
    if path and ready and wanted and not (small and older) and (older and (dlss or choices.get("neural_rendering") != "on") or kind == "ada" and dlss and rate != "2"):
        env["LARP_MFG_UNLOCKER"] = str(real_place(path))
    elif small:
        env["LARP_DLSS_INT8"] = small
        env["LARP_DLSS_INT8_DIR"] = str(beside(launcher, places, "dlss-int8", "dlssg_sm86.dll") or launcher.parent/"dlss-int8")
        if ready and older:
            env["LARP_DLSS_INT8_FG"] = "1"


PRIVATE = {"LARP_" + name for name in ("NO_MODS", "MODS_DIR", "MODS_DIR_ONLY", "DATA_DIR", "CACHE_DIR", "PIPELINE_CACHE_DIR", "CONFIG", "GAME_DIR", "MNK_BINDINGS", "SHADER_REPLACE", "OWNED")}


def own_variables(text):
    """What somebody has written under Settings, Advanced, Environment variables in Vodka Continued 1.1 (`custom_env` in its config.rs): NAME=value; NAME=value (Astra XO Modkit).
    A mistake drops them all, as there. The places of saves and mods stay out: a private copy has its own."""
    found = {}
    for part in filter(None, map(str.strip, text.split(";") if isinstance(text, str) else ())):
        name, _, value = part.partition("=")
        name, value = name.strip().upper(), value.strip()
        if not re.fullmatch(r"LARP_[A-Z0-9_]+", name) or not value or not value.isprintable() or name in found:
            return {}
        found[name] = value
    return {name: value for name, value in found.items() if name not in PRIVATE}


def debug_variables(text):
    """The Debug tab of Tequila: a variable on each line, as players paste it: NAME=1, set NAME=1, export NAME=1, $env:NAME = "1" (debug_vars.rs of its 1.0.0; Astra XO Modkit)."""
    found = {}
    for line in map(str.strip, text.splitlines() if isinstance(text, str) else ()):
        if not line or line.startswith(("#", ";", "//")) or line.lower().startswith("rem "):
            continue
        line = re.sub(r"(?i)^(?:\$env:|set\s+|export\s+)", "", line).strip().rstrip(";")
        if len(line) > 1 and line[0] == line[-1] and line[0] in "\"'":
            line = line[1:-1]
        name, _, value = line.partition("=")
        name, value = name.strip().upper(), value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1].strip()
        if re.fullmatch(r"(?:LARP|TEQUILA)_[A-Z0-9_]+", name) and value and value.isprintable() and name not in PRIVATE:
            found[name] = value
    return found


# What the window of Tequila 1.0.0 decides itself (process.rs): it takes these away from what Windows brings along, and refuses them in its Debug tab
TEQUILA_OWN = frozenset("LARP_" + name for name in """
    ENGINE LOG GAME_DIR CACHE_DIR SHADER_REPLACE DATA_DIR DLSS_PATH FSR_PATH XESS_PATH STREAMLINE_DIR MNK MNK_BINDINGS OVERLAY_THEME XESS_FG MFG_UNLOCKER XEMFG
    OPTISCALER_XEFG OPTISCALER_XEFG_MULT FG_CAMERA FRAME_CAP DISPLAY DLSS_PRESET DLSS_RR_PRESET RR_PRESET DLSS_INT8 DLSS_INT8_DIR DLSS_INT8_FG_ENGINE OWNED RT RR_FORCE
    FOG_FILTER FORCE_RT SUBRENDER_WORKERS LAZY_PIPELINES PERF_OVERLAY HIDE_PIPELINE_BANNER ACHIEVEMENTS ACHIEVEMENT_SIZE ACHIEVEMENT_PLACE ACHIEVEMENT_VOLUME ULTRAWIDE
    NO_TEARING VSYNC ASYNC_COMPUTE WEATHER_FIX STEADY_INDIRECT_LIGHT RT_FAR_OBJECTS SHADOW_FIX PAD_MENU_CHORD DS_TRIGGERS DS_HAPTICS HAPTICS_GAIN_DB HAPTICS_LOG
    DS_SPEAKER DS_SPEAKER_GAIN_DB DS_POLICE_RADIO DS_PS5_FEEL DS_TRIGGER_STRENGTH DS_LIGHTBAR XBOX_LED IMPULSE_TRIGGERS MIP_BIAS KEPT_MIPS_MB TEXTURE_POLICY QUAD_PREWARM
    RAIN_BARRIERS KILLS_GO_ON FSR_FG_MOTION RDNA2_BENT_CONES RDNA2_NIGHT_SHADOWS DSTORAGE_CACHE_GB""".split())


# What the window of Tequila 2.0.0 decides itself besides (MANAGED_LARP_ENV_KEYS in its process.rs, read on 2 January 2027; Astra XO Modkit). Only for that one and newer: an older
# window lets these through from Windows and from its Debug tab
TEQUILA2_OWN = TEQUILA_OWN | frozenset("LARP_" + name for name in """
    ANR_PATH OPTISCALER_FG DS_PHONE_CALLS DS_CAR_FEEL DS_TRIGGER_STYLE DS_ROAD_FEEL DS_KNOCKS TRIGGER_FULL_AT""".split()) | {"TEQUILA_JOURNAL", "TEQUILA_JOURNAL_EVERY", "TEQUILA_JOURNAL_AREAS"}
# The game's own detail settings its window sets with "Console detail" off, each with the value that takes it back (CONSOLE_DETAIL in process.rs of 2.0.0)
CONSOLE_DETAIL = ("MODEL_DETAIL", "PEOPLE_DETAIL", "TEXTURE_DISTANCE", "TEXTURES_AT_SPEED", "RT_TREE_DISTANCE", "TREE_CHANGE", "TREE_FADE", "TREE_FAR_FADE", "LOD_GRADIENT", "FADE_IN")
FAST_STREAM = {"off": None, "8gb": "8", "16gb": "16", "32gb": "32", "full": "full"}         # gdeflate_cache_gb in config.rs of Tequila 2.0.0
PAD_BUTTONS = ("A", "B", "X", "Y", "LB", "RB", "LT", "RT", "LS", "RS", "View", "Menu", "Up", "Down", "Left", "Right")


def tequila_own(native=False):
    """The variables Tequila's window takes away from what Windows brings along: those of 2.0 when this Tequila is 2.0 or newer."""
    return TEQUILA2_OWN if native else TEQUILA_OWN


def _kept(data, key):
    """What the game's own menu keeps in settings.ini for a key it has no row for in the window. The last line counts (kept in native.rs of Tequila 2.0.0)."""
    try:
        lines = (Path(data) / "7952987A/settings.ini").read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except (OSError, TypeError, ValueError):
        return None
    found = [value.strip() for name, sign, value in (line.partition("=") for line in lines) if sign and name.strip() == key]
    return found[-1] if found else None


def tequila2(launch, env, say, places=None, data=None, card=None):
    """What only the window of Tequila 2.0 hands over besides (prepare_command, enginehook_options and fast_stream_folder_env in its process.rs, environment in its native.rs;
    Astra XO Modkit). The same rules: a setting the file does not have, or with a value that window would throw away, stays unsaid, then the program decides.
    Above all the Fast-Stream Cache: the game from the modkit takes the same size and the same folder, so it never fills a second one. Without a folder of its own it lies in
    `gdeflate` in the cache folder, and that is the person's own, too."""
    places, amd = places or {}, (card or ("", ""))[0] == "amd"
    flag = lambda key: launch[key] if isinstance(launch.get(key), bool) else None
    mode = launch.get("gdeflateCacheMode")
    if isinstance(mode, str) and mode in FAST_STREAM:
        size = FAST_STREAM[mode]
        say("PC_GDEFLATE_CACHE", "1" if size else "0")
        say("PC_GDEFLATE_ENCODE", "1" if size else "0")
        if size:
            say("PC_GDEFLATE_GB", size)
            folder = places.get("fastStreamDir")
            if isinstance(folder, str) and folder and Path(folder).is_absolute() and not folder.startswith("\\\\"):
                say("PC_GDEFLATE_DIR", folder)
    for key, names in (("scriptFixes", ("PC_SCRIPT_FIXES", "PC_SCRIPT_TIME_FIX")), ("preinputPacing", ("PC_PREINPUT_PACE",))):
        if flag(key) is not None:
            for name in names:
                say(name, int(flag(key)))
    if flag("amdAgs") is not None:
        say("PC_AMD_AGS", int(flag("amdAgs") and amd))          # on another card the switch shows as off, and is
    for key, name, when, value in (("memoryGovernor", "MEMORY_GOVERNOR", False, "watch"), ("smoothTurns", "PC_TURN_SMOOTH", True, "1"), ("fgFillGaps", "PC_FG_FILL_GAPS", True, "1"),
                                   ("rrWater", "RR_WATER", True, "1"), ("fineHair", "PC_RENDER_HAIR", False, "0"), ("fsrFgMotion", "FSR_FG_MOTION", True, "1"),
                                   ("waterSparkles", "ASYNC_COMPUTE", True, "0"), ("dsKnocks", "DS_KNOCKS", False, "0"), ("fastStartup", "FAST_STARTUP", False, "0")):
        if flag(key) is when:
            say(name, value)
    for key, name in (("steadyLight", "STEADY_INDIRECT_LIGHT"), ("rtFarObjects", "RT_FAR_OBJECTS")):
        if flag(key) is not None:
            say(name, int(flag(key)))
    if flag("rdna2ShadowFix") is False:
        say("RDNA2_BENT_CONES", "0")
        say("RDNA2_NIGHT_SHADOWS", "0")
    if flag("consoleDetail"):
        for name in CONSOLE_DETAIL:
            say(name, "0")
    if launch.get("fogFilter") in ("on", "off"):
        say("FOG_FILTER", "1" if launch["fogFilter"] == "on" else "0")
    if flag("dsCarFeel") and launch.get("dsTriggers") is not False:
        say("DS_CAR_FEEL", "1")
    if flag("dsPhoneCalls") and launch.get("dsSpeaker") == "all":
        say("DS_PHONE_CALLS", "1")
    if launch.get("dsRoadFeel") in ("off", "strong"):
        say("DS_ROAD_FEEL", launch["dsRoadFeel"])
    if launch.get("dsTriggerStyle") == "ps5":
        say("DS_TRIGGER_STYLE", "ps5")
    full = [launch.get(key) for key in ("triggerFullLeft", "triggerFullRight")]
    if all(isinstance(at, str) for at in full):
        full = [min(100, max(20, int(at))) if re.fullmatch(r"\d{1,3}", at) else 100 for at in full]
        if full != [100, 100]:
            say("TRIGGER_FULL_AT", f"{full[0]},{full[1]}")
    # What the classic program took as words, and the native one only as variables
    if launch.get("console") in ("series-x", "series-s"):
        say("CONSOLE", launch["console"])
    for key, name in (("streamBudget", "STREAM_BUDGET_MB"), ("cardBudget", "CARD_BUDGET_MB")):
        if type(launch.get(key)) is int and launch[key] > 0:
            say(name, launch[key])
    if flag("skipIntro") and str(_kept(data, "skip_intro") or "").lower() != "all":
        say("SKIP_INTRO", "on")
    chord = launch.get("padMenuChord")
    if flag("padMenu") and isinstance(chord, str) and chord.strip():
        held = [name.strip().lower() for name in chord.split("+")]
        if all(name in map(str.lower, PAD_BUTTONS) for name in held):
            say("PAD_MENU_CHORD", "+".join(name for name in PAD_BUTTONS if name.lower() in held))


def tequila(launch, language, env, threads=None, native=False, places=None, data=None, card=None):
    """What only Tequila's window hands over (process.rs of its 1.0.0, read on 31 December 2026; Astra XO Modkit). A setting it does not have stays unsaid, then the program decides.
    native: a Tequila 2.0 or newer, which has more of them, see tequila2()."""
    def say(name, value):
        env["LARP_" + name] = str(value)
    # A value its window would throw away (a file written by hand, or half) stays unsaid
    known = lambda key, *values: launch[key] if isinstance(launch.get(key), str) and launch[key] in values else None
    env.pop("LARP_RR_PRESET", None)
    if preset := known("rrPreset", "D", "E", "F"):
        say("RR_PRESET", preset)
        say("DLSS_RR_PRESET", preset)
    if launch.get("mipBias") == "auto":         # said by name here, and the program's own choice is another one
        say("MIP_BIAS", "auto")
    for name, value in (("DISPLAY", known("display", *map(str, range(1, 17)))), ("FRAME_CAP", known("frameCap", "auto", "30", "60", "90", "120", "144", "165", "180", "240")),
                        ("FG_CAMERA", known("fgCamera", "projection")), ("TEXTURE_POLICY", known("texturePolicy", "vram", "full")),
                        ("XBOX_LED", launch["xboxLed"] if isinstance(launch.get("xboxLed"), str) and re.fullmatch("[a-z0-9-]+", launch["xboxLed"]) and launch["xboxLed"] != "auto" else None)):
        if value:
            say(name, value)
    for key, name, on, value in (("sharpShadows","SHADOW_FIX",True,"1"), ("trophies","ACHIEVEMENTS",True,"1"), ("keyboardMouse","MNK",False,"0"), ("xboxTriggers","IMPULSE_TRIGGERS",False,"0"),
                                 ("dsHapticsLog","HAPTICS_LOG",True,"1"), ("amdFoliageFix","KILLS_GO_ON",True,"all"), ("rrForce","RR_FORCE",True,"1"), ("rainBarriers","RAIN_BARRIERS","off","off")):
        if launch.get(key) is on or on == "off" and launch.get(key) == "off":
            say(name, value)
    for key, name in (("weatherFix","WEATHER_FIX"), ("quadPrewarm","QUAD_PREWARM")):
        if isinstance(launch.get(key), bool):
            say(name, int(launch[key]))
    if launch.get("trophies") is True:
        for name, value in (("ACHIEVEMENT_SIZE", known("trophySize", "small", "large")), ("ACHIEVEMENT_PLACE", known("trophyPlace", "top-left", "top-right", "bottom-left", "bottom", "bottom-right")),
                            ("ACHIEVEMENT_VOLUME", {"off": "0", "low": "25", "high": "85"}.get(known("trophyVolume", "off", "low", "high")))):
            if value:
                say(name, value)
    if "dsSpeaker" in launch:
        say("DS_SPEAKER", {"all": "1", "police": "police"}.get(launch["dsSpeaker"], "0"))
    if launch.get("dsPs5Feel") in ("on", "off"):
        say("DS_PS5_FEEL", launch["dsPs5Feel"])
    for key, name in (("dsHapticsGainDb","HAPTICS_GAIN_DB"), ("dsSpeakerGainDb","DS_SPEAKER_GAIN_DB")):
        if type(launch.get(key)) is int:
            say(name, max(-24, min(24, launch[key])))
    threads = threads or os.cpu_count() or 1
    pair = {"x3d": (8, False), "hybrid": (8, False) if threads >= 16 else (5, True), "safe": (5, True)}.get(launch.get("cpuProfile"))       # "auto" and "custom": the program and the two settings decide
    if pair:
        say("SUBRENDER_WORKERS", pair[0])
        env.pop("LARP_ASYNC_COMPUTE", None)
        if not pair[1]:
            say("ASYNC_COMPUTE", 0)
    if isinstance(language, str) and re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", language):
        say("LANGUAGE", language)
    if native:
        tequila2(launch, env, say, places, data, card)
    env.update({name: value for name, value in debug_variables(launch.get("debugVars")).items() if name not in tequila_own(native)})          # the Debug tab has the last word, about the language too


def apply_launcher_settings(config, env, launcher, *, card=None, data=None):
    """Everything the launcher's window hands over when somebody presses Play in it, by the rules of that window (process/environment.rs in Vodka 0.9, and what Vodka
    Continued 1.0 added). Startup and plugin policies stay separate. Left out on purpose: which extra packs somebody owns, mod folders, and the switches for finding crashes.
    data: the folder of the saves, what was chosen inside the game lies there."""
    if "lmbConfig" in config:
        # LARP More Better reads its settings file itself. Every other option set here would override one of them.
        env["LARP_CONFIG"] = config["lmbConfig"]
        apply_runtime_paths(config, env, launcher)
        return
    launch, places = config.get("launch", {}), config.get("paths") or {}
    card = card or graphics_card()
    data = data or places.get("dataDir")
    choices = choices_in_game(data) if data else {}
    automatic = (None, "", "default", "auto")
    for key, name, default in (("rt","LARP_RT","hardware"),
                               ("resolution","LARP_RESOLUTION","default"),
                               ("dlssPreset","LARP_DLSS_PRESET","default"),
                               ("rrPreset","LARP_RR_PRESET","auto"),
                               ("gameLanguage","LARP_GAME_LANGUAGE","auto"),
                               ("subrenderWorkers","LARP_SUBRENDER_WORKERS",None),
                               ("mipBias","LARP_MIP_BIAS",None),
                               ("keptMipsMb","LARP_KEPT_MIPS_MB",None),
                               ("dstorageCacheGb","LARP_DSTORAGE_CACHE_GB",None),
                               ("dsTriggerStrength","LARP_DS_TRIGGER_STRENGTH",None),
                               ("dsLightbar","LARP_DS_LIGHTBAR","dynamic"),
                               ("gameDisplay","LARP_DISPLAY","last")):
        value = launch.get(key,default)
        if key == "resolution" and value in automatic:
            value = screen_size(launch)
        if key == "subrenderWorkers" and value == 0:
            continue                # Auto. Passed on, the program takes its lowest number instead of its own choice (Astra XO Modkit)
        if key in ("dlssPreset", "rrPreset") and card[0] not in ("nvidia", ""):
            continue                # the settings may come from another PC
        if type(value) in (str,int,float) and value not in automatic and (value != default or key == "rt"):
            env[name] = str(value)
    wide = launch.get("ultrawide") is True and launch.get("resolution") in automatic
    for name, value in (("LARP_ULTRAWIDE", wide if isinstance(launch.get("ultrawide", False), bool) else None),
                        ("LARP_LAZY_PIPELINES", launch.get("lazyPipelines", False)),
                        ("LARP_PERF_OVERLAY", launch.get("perfOverlay", False)),
                        ("LARP_RAIN_FIX", launch.get("rainFix"))):              # an older window doesn't know the rain, then the program decides
        if isinstance(value,bool):
            env[name] = "1" if value else "0"
    for key,name,active,value in (("vsync","LARP_VSYNC",True,"1"),
                                  ("asyncCompute","LARP_ASYNC_COMPUTE",False,"0"),
                                  ("hidePipelineBanner","LARP_HIDE_PIPELINE_BANNER",True,"1"),
                                  ("allowTearing","LARP_NO_TEARING",False,"1"),
                                  ("noLetterbox","LARP_NO_LETTERBOX",True,"1"),
                                  ("weatherFix","LARP_WEATHER_FIX",True,"1"),
                                  ("dsTriggers","LARP_DS_TRIGGERS",False,"0"),
                                  ("dsHaptics","LARP_DS_HAPTICS",False,"0"),
                                  ("resizableBar","LARP_RESIZABLE_BAR",False,"off")):          # Vodka Continued 1.1.2
        if launch.get(key) is active:
            env[name] = value
    if launch.get("steadierSound") is True:
        env.update(LARP_AUDIO_BUFFER_MS="150", LARP_AUDIO_MMCSS="1")
    env.update({"native": {"LARP_DUALSENSE": "native", "LARP_DS_SDL": "0"}, "sdl": {"LARP_DUALSENSE": "auto", "LARP_DS_SDL": "1"}}.get(launch.get("dsInput"), {}))
    theme = config.get("theme")
    if isinstance(theme, dict) and isinstance(theme.get("preset"), str) and isinstance(theme.get("colors", {}), dict):
        env["LARP_OVERLAY_THEME"] = ";".join([theme["preset"], *(f"{key}={value}" for key, value in sorted(theme.get("colors", {}).items()))])
    frame_generation(launch, env, launcher, places, choices, card)
    for key,name in (("bindings","LARP_MNK_BINDINGS"),("shaderReplace","LARP_SHADER_REPLACE")):
        path = Path(places.get(key) or ".")
        if key == "bindings" and not (path.is_absolute() and path.is_file()):
            path = Path(places.get("gameDir") or ".")/"bindings.ini"      # where the launcher looks next. Without it the game made itself a new file with the usual keys (Astra XO Modkit)
        if path.is_absolute() and path.exists():
            env[name] = str(real_place(path))
    if "engine" in launch:                          # only Tequila has two ways to play under this name
        from .families import native_only
        tequila(launch, config.get("language"), env, native=native_only(launcher), places=places, data=data, card=card)
    apply_runtime_paths(config, env, launcher)
    for name, value in own_variables(launch.get("customEnv")).items():
        env.setdefault(name, value)                 # its window refuses names it sets itself


def apply_runtime_paths(config, env, launcher):
    # The prepared bridge may live in a different folder from the stock executable.
    # Reuse the stock installation's optional renderer and input dependencies.
    for name,folder,file in (("LARP_DLSS_PATH","dlss","nvngx_dlss.dll"),
                             ("LARP_FSR_PATH","fsr","amd_fidelityfx_loader_dx12.dll"),
                             ("LARP_XESS_PATH","xess","libxess.dll"),
                             ("LARP_STREAMLINE_DIR","streamline","sl.interposer.dll"),
                             ("LARP_SDL_PATH","","SDL3.dll")):
        path = launcher.parent/folder
        if (path/file).is_file():
            env.setdefault(name,str(real_place(path)))
    replacement = launcher.parent/"shader-replace"
    if "lmbConfig" not in config and replacement.is_dir():
        env.setdefault("LARP_SHADER_REPLACE",str(real_place(replacement)))


def lmb_input_library(stock, env):
    dll = stock.with_name("SDL3.dll")
    if dll.is_file():
        if digest(dll) == "66844f10251cc1c10619ed5d8e4e3224f564900ee6d69ba87d63de782addae40":
            env.setdefault("LARP_SDL_PATH", str(stock.parent))


def startup_options(profile, env):
    if profile and profile.startswith("lmb-"):
        # NativeProbe1021 validates the original critical section entry. LMB's
        # default spin fix and optional sync recomp both replace that entry.
        env["LARP_TTAS_SPINFIX"] = "0"
        env["LARP_RECOMP_SYNC"] = "0"
        env.pop("LARP_TUPDATE_JOB_TRACE", None)


def reuse(executable, original_game, env, idle, provider, *, external=False):
    platform_support.require_windows_runner()
    private = Path(env["LARP_DATA_DIR"])
    marker = private.parent/"shared-player-data.json"
    ordinary_path(marker, missing=True)
    from .launcher_link import stock_path
    source = stock_path(executable)
    if source and is_lmb(executable):
        storage = lmb_storage(source, original_game)
        # Fresh portable installs have no lmb.toml yet. Their controller
        # library is still beside the verified stock host, not the ABI build.
        if storage is None:
            lmb_input_library(source, env)
    else:
        storage = launcher_storage(executable, original_game)
    if storage is None:
        if marker.exists():
            raise ValueError("The matching VODKA launcher data is unavailable. Reconnect its storage or restore the matching executable and game paths in the launcher before starting Studio's game.")
        return provider
    launcher, cache, data, config = storage
    idle({"process": launcher.name})
    if private == data:
        raise ValueError("Runner session must retain a separate Forge startup snapshot")
    local = check_previous_saves(private,data,marker)
    shared_provider = data.joinpath(*Path(runners.PROVIDER).parts[1:])
    publish_provider(provider,shared_provider)
    save(marker,{"data":str(data),"privateSaves":local})
    env["LARP_DATA_DIR"] = str(data)
    env["LARP_CACHE_DIR"] = str(cache)
    if external:
        # Keep explicit launcher values, including disabled options. Only
        # supply missing runtime library paths and verified storage.
        apply_runtime_paths(config, env, launcher)
    else:
        apply_launcher_settings(config,env,launcher)
    print("Using existing launcher saves, settings and cache. Forge startup snapshot remains private.",flush=True)
    return shared_provider
