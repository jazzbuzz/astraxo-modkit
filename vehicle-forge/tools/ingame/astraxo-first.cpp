// Astra XO Modkit. GPL-3.0-only.
//
// astraxo-first.dll, for Coroq and Kelvaroq only. tools/make_ingame_parts.py builds it.
//
// These two launchers call each file of COROQ_LOAD_DLLS once, wait until the call has returned, and then the game takes its first step. The file of VISE that stands there only starts a
// thread, which loads VISE and its plugins while the game is running already. But the game reads its lists of vehicles in its very first moments. So the lists of the player's cars came too
// late there: a car showed itself, but its driving data was missing, and a car with driving data of its own ended the game (31 December 2026).
// This file stands behind the one of VISE. Its call returns when VISE has loaded its plugins, and then everything is in its place as with every other launcher. It changes nothing in the game,
// and it never waits for good: without VISE, or when something is wrong with it, the game starts all the same.
// It is made without any library: the few calls of Windows it needs are written down here.
using DWORD = unsigned long;
using HANDLE = void *;
#define KERNEL32 extern "C" __declspec(dllimport)
KERNEL32 int __stdcall DisableThreadLibraryCalls(HANDLE);
KERNEL32 HANDLE __stdcall CreateFileW(const wchar_t *, DWORD, DWORD, void *, DWORD, DWORD, HANDLE);
KERNEL32 int __stdcall ReadFile(HANDLE, void *, DWORD, DWORD *, void *);
KERNEL32 int __stdcall CloseHandle(HANDLE);
KERNEL32 DWORD __stdcall GetModuleFileNameW(HANDLE, wchar_t *, DWORD);
KERNEL32 HANDLE __stdcall GetModuleHandleW(const wchar_t *);
KERNEL32 unsigned long long __stdcall GetTickCount64();
KERNEL32 void __stdcall Sleep(DWORD);

static HANDLE self;
static wchar_t place[32768];
static char text[1 << 18];

extern "C" int __stdcall DllMain(HANDLE module, DWORD why, void *) {
    if (why == 1) {                         // it was just loaded
        self = module;
        DisableThreadLibraryCalls(module);
    }
    return 1;
}

// Does VISE's own log say that it is through with its plugins?
static bool through() {
    static const char words[] = "plugin directory load complete";
    const HANDLE file = CreateFileW(place, 0x80000000u, 7, nullptr, 3, 0, nullptr);          // to read, while others read and write it, only when it is there
    if (file == reinterpret_cast<HANDLE>(-1LL)) return false;
    DWORD got = 0;
    const int ok = ReadFile(file, text, sizeof text, &got, nullptr);
    CloseHandle(file);
    if (!ok) return false;
    const DWORD n = sizeof words - 1;
    for (DWORD i = 0; i + n <= got; ++i) {
        DWORD k = 0;
        while (k < n && text[i + k] == words[k]) ++k;
        if (k == n) return true;
    }
    return false;
}

static int wait() {
    DWORD n = GetModuleFileNameW(self, place, 32000);
    while (n && place[n - 1] != L'\\') --n;
    const wchar_t log[] = {L'v', L'i', L's', L'e', L'.', L'l', L'o', L'g', 0};
    for (int i = 0; i < 9; ++i) place[n + i] = log[i];
    const auto start = GetTickCount64();
    for (;;) {
        const auto gone = GetTickCount64() - start;
        if (gone > 30000 || (gone > 8000 && !GetModuleHandleW(L"vise_core.dll"))) return 0;
        // The plugin that swaps files is in memory, so the log is the one of this start and not of the last one
        if (GetModuleHandleW(L"vise-vfs.asi") && through()) return 0;
        Sleep(10);
    }
}

extern "C" __declspec(dllexport) int coroq_on_title_mapped(const void *) { return wait(); }
extern "C" __declspec(dllexport) int kelvaroq_on_title_mapped(const void *) { return wait(); }
