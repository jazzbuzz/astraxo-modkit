"""What brings cars into the game: files of VISE by letilav0 (Astra XO Modkit).

Since 0.99.9 they come with the modkit, in tools/ingame/ingame-parts.zip (tools/make_ingame_parts.py of the modkit makes it; VISE is MIT, the notices lie in it).
So the setup needs no internet for them. Only when that file is gone or damaged, the package is fetched from its makers' page, as before.
The exact file with its size and fingerprint is named below. Nothing else is ever taken, and nothing of it is run here.

Up to 0.99.12 one file, the part that puts cars on the game's list (vise-vfs.asi), came from Vise Forge by zexrox: VISE's own could not read the game's list of vehicles
(read_stock_base in fidevice_hook.cpp). VISE took his repair over in 1.2.1, so everything is one version again, and that version knows the launchers with a native program, too.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import ssl
import stat
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile

from .runner_selection import executable_architecture

VERSION = "0.9.10-forge.1"          # the name copies of launchers carry since 0.98.0 (direct.SCOPE). It stays, or nobody's copy would be known any more
VISE = "1.2.2"
VISE_ASSET = f"VISE-Runner-Bundle-{VISE}-windows-x64.zip"
VISE_URL = f"https://github.com/letilav0/VISE/releases/download/v{VISE}/{VISE_ASSET}"
VISE_PIN = "06f92c6684e45f3eb51930889db33a2e8033fbecb0dd18bd5c2ab4086c249cdd"
VISE_SIZE = 19569618
COMPONENTS = {
    "plugins/vise-menu.asi": "86f99490b0fba2d9e6a101ab8466478aa1923494486e96dd6968b8d673ce7109",
    "plugins/vise-vfs.asi": "d143925cc244fe4201f402201348c50ff61c713034af8b404c506adb28b62a9f",
    "profiles/1.0.2.1.json": "4f13109f83f8010214a173d26952297ba84e72fde2ea01d2e1ecb859873f2be4",
    "profiles/natives.1.0.2.1.json": "2ae5631f14f1c71ba3309ec6371226841128af288c10c6068c3819b2e24e15fd",
    "vise_core.dll": "a6651556d28a47e885c646d39a0126f80bf26df468030cbd034b14ec56a455a9",
    "xinput1_4.dll": "f8a26120ae1c9b181015f38b3100db9c3caef97576c24a3360761a4e44a3a9e6",
    "plugins/locales/ar.json": "66ecd0ba3d0cee021580d7a21b15a9a84f988b34c95bcf3a60d52b2c0576a4bf",
    "plugins/locales/de.json": "713efb08ff039b54e177d136fb170e0e902d06c2eb1da429f889fcd8485c7f74",
    "plugins/locales/es.json": "2c74f3d44f264c105e75ca031be5257588d1826401a603da1bd6bdf0b2cb19a5",
    "plugins/locales/fr.json": "6a51088d39a5ed02d51fd2bce2de5612ba34846f3f2419361e73fd5283a1380b",
    "plugins/locales/ko-KR.json": "f1fcf4f1f645699759b65ff2b1e241f3e13b9ff852c1976f7b7c155ba5728c38",
    "plugins/locales/pt-BR.json": "84b9a11de8f146f9fdca51e776c5bf9e9d732aa093ff53de6019e0480f30a5f6",
    "plugins/locales/ru.json": "841ad2d97385af01c42a49c7ffaf82aebcedaada4058ca5f43553c0e21c47a97",
    "plugins/locales/tr.json": "18398af0eee447717fa5a582731e94a7016bc9981ad02778112d2683a9e70abe",
    "plugins/locales/vi.json": "d5d45c5f32d2ef5f8e116582d044fdd82de46645c357e10e7d3bef220b8b0cbb",
    "plugins/locales/zh-CN.json": "b325283d5c19ebb2896f8b0e9037a2dad4a0e353a51a3ffd81cfccf30b1b114b",
    "plugins/locales/zh-TW.json": "c3541fd09e24452ab89f187eae707cdefeaea3bd628f450c6ec3a6445bfe7476",
}
# Coroq and Kelvaroq start VISE through a file of its own instead of the controller library. The archive VISE makes for these two
# (HOOK_ASSET) holds exactly the files above and this one.
WAY_IN = "xinput1_4.dll"
HOOK = "vise_kelvaroq_hook.dll"
HOOK_ASSET = f"VISE-Kelvaroq-{VISE}-windows-x64.zip"
HOOK_PIN = "d12ded5f90dd76b638289a5aa0053d5eeac0b92f1b7847b43423a27f37479bc6"
# These two start the game while VISE is still loading, and the lists of the player's cars came too late: a car with driving data of its own ended the game (0.99.14 and 0.99.15). This file of ours stands
# behind HOOK and lets the game wait until VISE has loaded its plugins. Its source lies beside it, tools/make_ingame_parts.py of the modkit builds it.
FIRST = "astraxo-first.dll"
FIRST_PIN = "ece0c1bc38b040004dfb4afb537da62e633b5a633a6b89d03862b3295554b617"
HOOKED_BEFORE = {**{name: pin for name, pin in COMPONENTS.items() if name != WAY_IN}, HOOK: HOOK_PIN}
HOOKED = {**HOOKED_BEFORE, FIRST: FIRST_PIN}
NOTICES = ("licenses/VISE.txt", "licenses/vicehook.txt", "licenses/Kerosene.txt", "licenses/s21carloader.txt", "licenses/vicerpf-core.txt")
# What copies of an earlier modkit were made with. They drive, too, until the next start makes a new copy: from 0.98.0, and from 0.99.0 to 0.99.12
FORGE = {
    "plugins/vise-menu.asi": "3de0d73f2ad719492d2231ea414b5fae8f878810403d35077d6e6662f0247ef1",
    "plugins/vise-vfs.asi": "9184affdf4bd2584243f56e93aaedf4dea9746460cf06468f4c7e8de4d9eaa8a",
    "profiles/1.0.2.1.json": "4716aff968e8541f5920d983673c901961a6a1db96353110e928ff70d6bdfa22",
    "profiles/natives.1.0.2.1.json": "2ae5631f14f1c71ba3309ec6371226841128af288c10c6068c3819b2e24e15fd",
    "vise_core.dll": "7c41d341c95614daae4b85c40b3d7fb64c19e9fa7baa7e34300c80b0018e26ce",
    "xinput1_4.dll": "df1a2b45d6f24e0ad941d335ce9285f0763f9a6d9220a19fcdab23f2463183c4",
}
NEWER = {
    "plugins/vise-menu.asi": "26b18a5b927102213e28ec044816856e6d1a951aa2f92fcde96198ab1d495f3c",
    "profiles/1.0.2.1.json": "4f13109f83f8010214a173d26952297ba84e72fde2ea01d2e1ecb859873f2be4",
    "vise_core.dll": "bbb8b306ed886cd30922f2fbd83bc285bdf7997b7f33a95a947345b541e2b18e",
    "xinput1_4.dll": "becf31bd59b90ee0764557aaa37fadec53ccfe14efe8cea48cc243e7b7837d23",
    "plugins/locales/de.json": "713efb08ff039b54e177d136fb170e0e902d06c2eb1da429f889fcd8485c7f74",
    "plugins/locales/es.json": "2c74f3d44f264c105e75ca031be5257588d1826401a603da1bd6bdf0b2cb19a5",
    "plugins/locales/fr.json": "6a51088d39a5ed02d51fd2bce2de5612ba34846f3f2419361e73fd5283a1380b",
    "plugins/locales/ko-KR.json": "f1fcf4f1f645699759b65ff2b1e241f3e13b9ff852c1976f7b7c155ba5728c38",
    "plugins/locales/pt-BR.json": "84b9a11de8f146f9fdca51e776c5bf9e9d732aa093ff53de6019e0480f30a5f6",
    "plugins/locales/ru.json": "841ad2d97385af01c42a49c7ffaf82aebcedaada4058ca5f43553c0e21c47a97",
    "plugins/locales/tr.json": "41523d312c94a3b706306fab565dc0957707e35d6b6cb8e6b6cfccc48f960c4b",
    "plugins/locales/vi.json": "d5d45c5f32d2ef5f8e116582d044fdd82de46645c357e10e7d3bef220b8b0cbb",
    "plugins/locales/zh-CN.json": "33e0b5506b59f00ece71622fc23c8eed210385d837ffdc3d16569d35d56cb1fe",
    "plugins/locales/zh-TW.json": "c3541fd09e24452ab89f187eae707cdefeaea3bd628f450c6ec3a6445bfe7476",
}
BEFORE = {**FORGE, **NEWER}
PARTS = Path(__file__).resolve().parents[1] / "tools" / "ingame" / "ingame-parts.zip"          # exactly COMPONENTS, HOOK and NOTICES
PARTS_PIN = "5a333698aaca030872d7538b2db9a52549c894da662598f7e5447b40007315c2"
STOPPED = "Setup cancelled. Your profile is unchanged."


def set_of(listed):
    """The complete set a copy was made with: the one of today, or one of an earlier modkit. That drives, too, until the next start makes a new copy."""
    return next((s for s in (COMPONENTS, HOOKED, HOOKED_BEFORE, BEFORE, FORGE) if s.items() <= listed.items()), COMPONENTS)


def parts_for(hook):
    """What a launcher gets beside it today. hook: it is one that starts VISE through HOOK."""
    return HOOKED if hook else COMPONENTS


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path):
    if path.resolve() != path or path.is_symlink() or path.is_junction():
        raise ValueError("Select an ordinary local folder without links.")
    if path.exists() and not path.is_dir() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("A linked or special file cannot be used.")


def exact(path, expected):
    regular(path)
    return (path.is_file() and digest(path) == expected
            and (path.suffix.lower() not in (".dll", ".asi", ".exe") or executable_architecture(path) == "x64"))


def check_entries(z, root):
    seen = set()
    for entry in z.infolist():
        name = entry.orig_filename
        parts = name.rstrip("/").split("/")
        reserved = getattr(os.path, "isreserved", lambda p: PureWindowsPath(p).is_reserved())
        if (name != entry.filename or "\\" in name or ":" in name or parts[0] != root
                or any(p in ("", ".", "..") or p.endswith((" ", ".")) or reserved(p) for p in parts)
                or PurePosixPath(name).is_absolute() or name.casefold().rstrip("/") in seen
                or stat.S_ISLNK(entry.external_attr >> 16) or entry.external_attr & 0x400 or entry.flag_bits & 1):
            raise ValueError("Unsafe or duplicate path in the archive.")
        seen.add(name.casefold().rstrip("/"))


def _save(response, file, cancelled, limit, told=lambda done: None):
    with file.open("xb") as out:
        while chunk := response.read(256 * 1024):
            if cancelled():
                raise InterruptedError(STOPPED)
            if out.tell() + len(chunk) > limit:
                raise ValueError("Unexpected download size.")
            out.write(chunk)
            told(out.tell())


def _with_windows(file, cancelled, url, limit, told):
    """Windows knows more certificates than Python. Only this address and only https."""
    exe = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    if not exe.is_file():
        raise ValueError("Windows could not verify the download. Check date and time of this PC.")
    args = [str(exe), "-q", "--proto", "=https", "--proto-redir", "=https", "--location", "--max-redirs", "5", "--fail", "--silent",
            "--connect-timeout", "15", "--max-time", "1800", "--max-filesize", str(limit), url]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            _save(proc.stdout, file, cancelled, limit, told)
            if proc.wait(timeout=10):
                raise ValueError("Windows could not download " + file.name + " securely. Check the connection and try again.")
        finally:
            if proc.poll() is None:
                proc.kill()


def download(url, size, pin, target, cancelled=lambda: False, told=lambda done: None):
    """One file from GitHub, whole and with exactly this fingerprint, or none."""
    regular(target.parent)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size == size and digest(target) == pin:
        return target
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        file = Path(tmp) / target.name
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                if not response.url.startswith("https://"):
                    raise ValueError("Secure download unavailable.")
                _save(response, file, cancelled, size, told)
        except (InterruptedError, urllib.error.HTTPError):
            raise                       # stopped by the person, or the page itself says no
        except (OSError, http.client.HTTPException) as exc:
            if os.name != "nt":
                raise
            file.unlink(missing_ok=True)
            try:                        # a proxy, a certificate, a filter in the network: Windows often gets through where Python doesn't
                _with_windows(file, cancelled, url, size, told)
            except ValueError:
                if isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
                    raise
                raise exc from None     # the first one says better what is wrong
        if cancelled():
            raise InterruptedError(STOPPED)
        if file.stat().st_size != size or digest(file) != pin:
            raise ValueError("The download arrived damaged. Try again.")
        os.replace(file, target)
    return target


def fetch(cache, progress=lambda text: None, cancelled=lambda: False):
    """The file that came with the modkit. Without it the package of its makers, from here if it was fetched before."""
    if PARTS.is_file() and digest(PARTS) == PARTS_PIN:
        return PARTS
    target = cache / VISE_PIN[:16] / VISE_ASSET
    if not (target.is_file() and target.stat().st_size == VISE_SIZE):
        progress(f"Downloading the part that loads cars ({VISE_SIZE / 1024**2:.1f} MB)…")
    return download(VISE_URL, VISE_SIZE, VISE_PIN, target, cancelled)


def extract(source, stage, hook=False):
    """What came with the modkit, or the same files out of the package of its makers."""
    if source.name != VISE_ASSET:
        return _parts(source, stage, hook)
    if hook:                            # the file for Coroq and Kelvaroq is not in it
        raise ValueError("The part that loads cars is damaged. Install Astra XO Modkit again.")
    if not exact(source, VISE_PIN):
        raise ValueError("The package of the part that loads cars is damaged. Try again.")
    root = VISE_ASSET[:-4]
    with zipfile.ZipFile(source) as z:
        check_entries(z, root)
        for key in (*COMPONENTS, *NOTICES):
            item = z.getinfo(root + "/" + key)
            if item.file_size > 16 * 1024 * 1024:
                raise ValueError("Unexpected component size.")
            dest = stage / key
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.unlink(missing_ok=True)
            with z.open(item) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if key in COMPONENTS and not exact(dest, COMPONENTS[key]):
                raise ValueError("The package of the part that loads cars is incompatible.")


def _parts(source, stage, hook):
    wanted = parts_for(hook)
    if digest(source) != PARTS_PIN:
        raise ValueError("The part that loads cars is damaged. Install Astra XO Modkit again.")
    with zipfile.ZipFile(source) as z:
        if set(z.namelist()) != {*COMPONENTS, HOOK, *NOTICES}:
            raise ValueError("The part that loads cars is damaged. Install Astra XO Modkit again.")
        for key in (*wanted, *NOTICES):
            dest = stage / key
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.unlink(missing_ok=True)
            with (source.with_name(FIRST).open("rb") if key == FIRST else z.open(key)) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if key in wanted and not exact(dest, wanted[key]):
                raise ValueError("The part that loads cars did not arrive whole. A virus scanner may have taken a file away.")
