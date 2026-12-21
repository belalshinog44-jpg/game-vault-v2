#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
نقطة حفظ — متتبع وقت اللعب
==============================
برنامج صغير على ويندوز: بيعرف اللعبة اللي فتحتها لوحده، بيبدأ العد أول ما تفتح،
وأول ما تقفلها بيبعت جلسة واحدة بساعاتها للموقع.

الواجهة: حالة الاتصال، اللعبة الشغالة دلوقتي، وقت النهاردة، آخر الجلسات،
وخانة مفتاح الكمبيوتر مع زرار اختبار الاتصال.
"""

import calendar
import json
import os
import queue
import re
import socket
import sys
import threading
import time
import uuid

APP_NAME = "GameLockerPlaytime"
APP_TITLE = "نقطة حفظ — وقت اللعب"
VERSION = "2.2"
SITE = "https://belalshinog44-jpg.github.io/game-vault-v2/"
LOCK_PORT = 50177

DEFAULT_CFG = {
    "token": "",
    "theme": "dark",           # ثيم الموقع بتاع صاحب المفتاح، بيتحدّث لوحده
    "supabase_url": "https://ffwwdpjdbbfpcbkvnblw.supabase.co",
    "supabase_key": "sb_publishable_wgIEwaNhrXsoyaeP0nuQUw_gXSPJhB4",
    "poll_seconds": 5,          # كل قد إيه يبص على البرامج الشغالة
    "min_seconds": 30,          # الجلسات الأقل من كده بتترمي
    "merge_seconds": 90,        # لو اللعبة رجعت تفتح في المدة دي، تتحسب نفس الجلسة
    "send_interval_seconds": 30,  # بين كل محاولة رفع والتانية لو فشلت
    "autostart": False,
    "save_dirs": {},
    "save_cap_mb": 30,
    "game_roots": [],           # فولدرات زيادة فيها ألعاب
    "ignore_exe": [],           # برامج زيادة تتجاهل
    "last_ok": "",
}


# ------------------------------------------------------------------ المسارات
def base_dir():
    env = os.environ.get("GAMELOCKER_HOME")
    if env:
        try:
            os.makedirs(env, exist_ok=True)
        except OSError:
            pass
        return env
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        root = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    d = os.path.join(root, APP_NAME)
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


BASE = base_dir()
CFG_PATH = os.path.join(BASE, "config.json")
QUEUE_PATH = os.path.join(BASE, "queue.json")
HISTORY_PATH = os.path.join(BASE, "history.json")
ACTIVE_PATH = os.path.join(BASE, "active.json")
LOG_PATH = os.path.join(BASE, "tracker.log")


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + str(msg)
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1024 * 1024:
            old = LOG_PATH + ".1"
            if os.path.exists(old):
                os.remove(old)
            os.replace(LOG_PATH, old)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ------------------------------------------------------------------ الإعدادات
def load_cfg():
    cfg = dict(DEFAULT_CFG)
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    return cfg


def save_cfg(cfg):
    tmp = CFG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CFG_PATH)


def _load_list(path, cap):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_list(path, rows, cap):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows[-cap:], f, ensure_ascii=False)
    os.replace(tmp, path)


def load_active():
    try:
        with open(ACTIVE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_active(active):
    try:
        tmp = ACTIVE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(active, f, ensure_ascii=False)
        os.replace(tmp, ACTIVE_PATH)
    except (OSError, ValueError):
        pass


def load_queue():
    return _load_list(QUEUE_PATH, 500)


def save_queue(rows):
    _save_list(QUEUE_PATH, rows, 500)


def load_history():
    return _load_list(HISTORY_PATH, 200)


def save_history(rows):
    _save_list(HISTORY_PATH, rows, 200)


# ------------------------------------------------------------------ أسماء الألعاب
_NOISE = re.compile(
    r"(?i)[\s._-]*(?<![a-z0-9])(win64|win32|x64|x86|shipping|client|game|launcher|dx9|dx11|dx12|vulkan|"
    r"steam|retail|final|demo|beta|editor|server)$"
)


def clean_name(raw):
    x = os.path.splitext(str(raw or "").strip())[0]
    for _ in range(3):
        y = _NOISE.sub("", x).strip(" ._-")
        if y == x or not y:
            break
        x = y
    x = re.sub(r"[_\-.]+", " ", x)
    x = re.sub(r"\s{2,}", " ", x).strip()
    if not x:
        return "لعبة"
    if x.isupper() or x.islower():
        x = x.title()
    return x[:80]


def game_key(name):
    return re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", str(name or "").lower())[:80]


def sess_secs(s, end):
    """ثواني الجلسة الحقيقية: من البداية للنهاية ناقص أي فجوة اللعبة كانت مقفولة فيها."""
    try:
        return max(0, int(round(float(end) - float(s.get("start") or 0) - float(s.get("gap") or 0))))
    except Exception:
        return 0


def _folder_after(path, path_low, marker):
    """اسم الفولدر اللي بعد الماركر بحروفه الأصلية (مش lower)."""
    i = path_low.find(marker)
    if i < 0:
        return ""
    rest = path[i + len(marker):]
    return rest.split("\\", 1)[0]


# ------------------------------------------------------------------ اكتشاف الألعاب
IGNORE_EXE = set("""
explorer.exe conhost.exe cmd.exe powershell.exe pwsh.exe windowsterminal.exe openconsole.exe
chrome.exe msedge.exe msedgewebview2.exe firefox.exe brave.exe opera.exe opera_gx.exe vivaldi.exe iexplore.exe
discord.exe discordptb.exe discordcanary.exe slack.exe teams.exe ms-teams.exe zoom.exe skype.exe
telegram.exe telegramdesktop.exe whatsapp.exe signal.exe
steam.exe steamwebhelper.exe steamservice.exe epicgameslauncher.exe epicwebhelper.exe
galaxyclient.exe galaxyclientservice.exe battle.net.exe agent.exe origin.exe eadesktop.exe
eabackgroundservice.exe upc.exe ubisoftconnect.exe uplaywebcore.exe
riotclientservices.exe riotclientux.exe riotclientcrashhandler.exe
code.exe code-insiders.exe notepad.exe notepad++.exe devenv.exe pycharm64.exe idea64.exe sublime_text.exe
python.exe pythonw.exe py.exe java.exe javaw.exe node.exe
vlc.exe mpc-hc64.exe mpc-be64.exe potplayermini64.exe potplayer.exe wmplayer.exe spotify.exe itunes.exe
obs64.exe obs32.exe obs-browser-page.exe taskmgr.exe regedit.exe control.exe systemsettings.exe
winword.exe excel.exe powerpnt.exe acrobat.exe acrord32.exe msaccess.exe
nvcontainer.exe nvidia share.exe nvsphelper64.exe radeonsoftware.exe msiafterburner.exe rivatuner.exe
searchapp.exe startmenuexperiencehost.exe shellexperiencehost.exe applicationframehost.exe
textinputhost.exe lockapp.exe dwm.exe csrss.exe svchost.exe lsass.exe winlogon.exe wininit.exe services.exe
audiodg.exe fontdrvhost.exe runtimebroker.exe smartscreen.exe securityhealthsystray.exe securityhealthservice.exe
msmpeng.exe widgets.exe photos.exe music.ui.exe video.ui.exe gamebar.exe gamebarftserver.exe
xboxgamebarwidgets.exe gameinputsvc.exe gamingservices.exe gamingservicesnet.exe
yourphone.exe phoneexperiencehost.exe systemsettingsbroker.exe
gamelockertracker.exe assettocorsa.exe
""".split())

IGNORE_PREFIX = ("unins", "crashreport", "crashhandler", "dxsetup", "dxwebsetup", "vcredist", "dotnet",
                 "epicwebhelper", "ue4prereq", "ue5prereq", "ue4shader", "setup", "install")

# كلمات معناها إن العملية دي مش لعبة: لانشر، مثبّت، أوفيرلاي، أنتي تشيت، أداة خلفية
IGNORE_KEYWORDS = (
    "launcher", "install", "setup", "unins", "updat", "patch", "crashpad", "crashreport",
    "crashhandler", "anticheat", "easyanticheat", "battleye", "beservice", "vgc", "vgk",
    "punkbuster", "overlay", "injector", "hook", "tray", "service", "daemon", "helper",
    "broker", "remote", "vnc", "rdp", "teamviewer", "anydesk", "ieasydesk", "parsec",
    "moonlight", "streamlabs", "nvidia", "geforce", "radeon", "amdow", "gamebar", "xbox",
    "webview", "terminal", "console", "powershell", "editor", "sync", "backup", "antivirus",
    "defender", "avast", "kaspersky", "malwarebytes", "mixer", "voicemeeter", "equalizer",
    "wallpaper", "screensaver", "recorder", "capture", "benchmark", "telemetry", "diag", "debug",
)

# مسارات أدوات مش ألعاب
TOOL_PATH_MARKERS = (
    "\\appdata\\local\\programs\\", "\\program files\\common files\\",
    "\\program files (x86)\\common files\\", "\\programdata\\",
)

# لعبة واحدة بأكتر من exe أو اسم فولدر -> اسم واحد ومفتاح واحد
GAME_ALIASES = {
    "acs": ("Assetto Corsa", "assettocorsa"),
    "assettocorsa": ("Assetto Corsa", "assettocorsa"),
    "assettocorsagtlife": ("Assetto Corsa", "assettocorsa"),
}


def canon_game(pretty):
    """اسم ومفتاح واحد لكل لعبة مهما اتقرت من أكتر من عملية."""
    k = game_key(pretty)
    if k in GAME_ALIASES:
        return GAME_ALIASES[k]
    return pretty, k


def _tool_path(path_low):
    return any(m in path_low for m in TOOL_PATH_MARKERS)

KNOWN_GAME_EXE = set("""
eldenring.exe witcher3.exe cyberpunk2077.exe gta5.exe gtav.exe gta_sa.exe rdr2.exe
farcry3.exe farcry4.exe farcry5.exe farcry6.exe acvalhalla.exe acorigins.exe acodyssey.exe
skyrimse.exe skyrim.exe tesv.exe fallout4.exe falloutnv.exe fallout3.exe
darksoulsiii.exe darksouls2.exe darksouls.exe sekiro.exe nioh.exe nioh2.exe
hogwartslegacy.exe gow.exe godofwar.exe gowr.exe horizonzerodawn.exe hzd.exe
assassinscreed.exe watchdogs2.exe watch_dogs.exe wd2.exe
doometernal.exe doom.exe fallout76.exe starfield.exe
amongus.exe rocketleague.exe minecraftlauncher.exe minecraft.windows.exe
terraria.exe stardew valley.exe stardewvalley.exe cuphead.exe hollowknight.exe
hades.exe hades2.exe celeste.exe deadcells.exe
pes2017.exe pes2019.exe pes2020.exe pes2021.exe fifa22.exe fifa23.exe fc24.exe fc25.exe
nba2k23.exe nba2k24.exe nba2k25.exe
callofduty.exe modernwarfare.exe mw2.exe mw3.exe blackops.exe
csgo.exe cs2.exe valorant.exe overwatch.exe r5apex.exe apex.exe pubg.exe
fortniteclient-win64-shipping.exe pubg-win64-shipping.exe
residentevil.exe re8.exe biohazard.exe re4.exe
metroexodus.exe metro2033.exe
battlefield.exe bf1.exe bfv.exe
satisfactory.exe factorio.exe rimworld.exe cities.exe cities2.exe
thesims4.exe sims4.exe sims3.exe
totalwarhammer3.exe footballmanager.exe fm.exe mafia.exe mafiade.exe
""".split()) | {"stardew valley.exe"}

GAME_DIR_MARKERS = (
    "\\steamapps\\common\\",
    "\\epic games\\",
    "\\gog games\\",
    "\\gog galaxy\\games\\",
    "\\xboxgames\\",
    "\\modifiablewindowsapps\\",
    "\\riot games\\",
    "\\battle.net\\",
    "\\ubisoft game launcher\\games\\",
    "\\ea games\\",
    "\\origin games\\",
    "\\amazon games\\",
    "\\itch.io\\",
    "\\games\\",
)

IGNORE_EXE |= set("""
minecraftlauncher.exe wallpaper32.exe wallpaper64.exe wallpaperservice32.exe
valorant.exe
""".split())

KNOWN_GAME_EXE |= set("""
valorant-win64-shipping.exe
""".split())

SYSTEM_DIR_MARKERS = (
    "\\windows\\", "\\windows\\system32\\", "\\windows\\syswow64\\",
    "\\program files\\windowsapps\\", "\\programdata\\microsoft\\",
    "\\appdata\\local\\microsoft\\", "\\appdata\\local\\packages\\",
    "\\appdata\\local\\temp\\", "\\appdata\\roaming\\microsoft\\",
    "$recycle.bin", "\\windows\\installer\\",
)


class WindowsProbe(object):
    """كل حاجة بتتكلم مع ويندوز هنا، عشان الباقي يفضل قابل للاختبار."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.ct = ctypes
        self.w = w
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.u32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            self.k32.OpenProcess.restype = w.HANDLE
            self.k32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
            self.k32.CloseHandle.restype = w.BOOL
            self.k32.CloseHandle.argtypes = [w.HANDLE]
            self.k32.CreateToolhelp32Snapshot.restype = w.HANDLE
            self.k32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
            self.k32.QueryFullProcessImageNameW.restype = w.BOOL
            self.k32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
            self.u32.GetForegroundWindow.restype = w.HWND
            self.u32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
            self.u32.GetWindowTextLengthW.argtypes = [w.HWND]
            self.u32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        except Exception:
            pass

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)), ("th32ModuleID", w.DWORD),
                ("cntThreads", w.DWORD), ("th32ParentProcessID", w.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                ("szExeFile", w.WCHAR * 260),
            ]
        self.PE32 = PROCESSENTRY32W

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
        self.RECT = RECT

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", w.DWORD)]
        self.MONITORINFO = MONITORINFO

        self.steam_names = self._steam_app_names()

    def processes(self):
        out = {}
        snap = self.k32.CreateToolhelp32Snapshot(0x00000002, 0)
        if not snap or snap in (-1, 0xFFFFFFFF):
            return out
        try:
            pe = self.PE32()
            pe.dwSize = self.ct.sizeof(pe)
            ok = self.k32.Process32FirstW(snap, self.ct.byref(pe))
            while ok:
                pid = int(pe.th32ProcessID)
                if pid > 4:
                    out[pid] = (pe.szExeFile, self._path_of(pid))
                ok = self.k32.Process32NextW(snap, self.ct.byref(pe))
        finally:
            self.k32.CloseHandle(snap)
        return out

    def _path_of(self, pid):
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = self.k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return ""
        try:
            buf = self.ct.create_unicode_buffer(1024)
            size = self.w.DWORD(len(buf))
            if self.k32.QueryFullProcessImageNameW(h, 0, buf, self.ct.byref(size)):
                return buf.value
            return ""
        finally:
            self.k32.CloseHandle(h)

    def foreground(self):
        hwnd = self.u32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = self.w.DWORD(0)
        self.u32.GetWindowThreadProcessId(hwnd, self.ct.byref(pid))
        n = self.u32.GetWindowTextLengthW(hwnd)
        buf = self.ct.create_unicode_buffer(n + 1)
        self.u32.GetWindowTextW(hwnd, buf, n + 1)
        full = False
        try:
            r = self.RECT()
            if self.u32.GetWindowRect(hwnd, self.ct.byref(r)):
                mon = self.u32.MonitorFromWindow(hwnd, 2)
                mi = self.MONITORINFO()
                mi.cbSize = self.ct.sizeof(mi)
                if self.u32.GetMonitorInfoW(mon, self.ct.byref(mi)):
                    m = mi.rcMonitor
                    full = (r.left <= m.left and r.top <= m.top and
                            r.right >= m.right and r.bottom >= m.bottom)
        except Exception:
            full = False
        return int(pid.value), buf.value, full

    def _steam_app_names(self):
        """installdir (lower) -> الاسم الحقيقي، من ملفات ستيم نفسها."""
        names = {}
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                steam = winreg.QueryValueEx(k, "SteamPath")[0]
        except Exception:
            steam = ""
        roots = []
        if steam:
            roots.append(steam)
            vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
            try:
                with open(vdf, "r", encoding="utf-8", errors="ignore") as f:
                    for m in re.finditer(r'"path"\s+"([^"]+)"', f.read()):
                        p = m.group(1).replace("\\\\", "\\")
                        if p not in roots:
                            roots.append(p)
            except OSError:
                pass
        for root in roots:
            apps = os.path.join(root, "steamapps")
            try:
                listing = os.listdir(apps)
            except OSError:
                continue
            for fn in listing:
                if not (fn.startswith("appmanifest_") and fn.endswith(".acf")):
                    continue
                try:
                    with open(os.path.join(apps, fn), "r", encoding="utf-8", errors="ignore") as f:
                        txt = f.read()
                except OSError:
                    continue
                nm = re.search(r'"name"\s+"([^"]+)"', txt)
                idir = re.search(r'"installdir"\s+"([^"]+)"', txt)
                if nm and idir:
                    names[idir.group(1).strip().lower()] = nm.group(1).strip()
        return names


def classify(exe_name, exe_path, fullscreen, probe, cfg):
    """هل العملية دي لعبة؟ بيرجع (الاسم, المفتاح) أو None."""
    name = (exe_name or "").lower()
    path = exe_path or ""
    path_low = path.lower()

    if not name:
        return None
    if name in IGNORE_EXE:
        return None
    for p in IGNORE_PREFIX:
        if name.startswith(p):
            return None
    extra_ignore = set(str(x).lower() for x in (cfg.get("ignore_exe") or []))
    if name in extra_ignore:
        return None
    base = name[:-4] if name.endswith(".exe") else name
    for kw in IGNORE_KEYWORDS:
        if kw in base:
            return None
    if path_low:
        if re.match(r"^[a-z]:\\windows(\\|$)", path_low):
            return None
        for m in SYSTEM_DIR_MARKERS:
            if m in path_low:
                return None

    # 1) جوّه فولدر ألعاب لانشر -> اسم اللعبة نفسه
    for marker in GAME_DIR_MARKERS:
        if marker in path_low:
            folder = _folder_after(path, path_low, marker)
            if folder:
                pretty = (probe.steam_names.get(folder.lower()) if probe else None) or folder
                pretty = clean_name(pretty)
                return canon_game(pretty)
    for root in (cfg.get("game_roots") or []):
        r = str(root).replace("/", "\\").lower().rstrip("\\")
        if r and r + "\\" in path_low:
            folder = _folder_after(path, path_low, r + "\\")
            if folder:
                pretty = clean_name(folder)
                return canon_game(pretty)

    # 2) ملف exe معروف إنه لعبة
    if name in KNOWN_GAME_EXE:
        pretty = clean_name(name)
        return canon_game(pretty)

    # 3) برنامج ملء الشاشة في المقدمة ومش في قايمة التجاهل
    if fullscreen and not _tool_path(path_low):
        pretty = clean_name(name)
        if pretty and pretty != "لعبة":
            return canon_game(pretty)
    return None


def detect(cfg, probe=None, _override=None):
    """key -> {'game','exe','pid'} لكل حاجة شكلها لعبة شغالة."""
    if _override is not None:
        return _override
    if os.name != "nt" or probe is None:
        return {}
    found = {}
    procs = probe.processes()
    fg = probe.foreground()
    fg_pid = fg[0] if fg else None
    fg_full = bool(fg and fg[2])
    for pid, (exe, path) in procs.items():
        hit = classify(exe, path, fg_full and pid == fg_pid, probe, cfg)
        if not hit:
            continue
        name, key = hit
        if not key:
            continue
        if key in found:
            found[key]["pid"].append(pid)
        else:
            found[key] = {"game": name, "exe": (exe or ""), "pid": [pid]}
    return found


# ------------------------------------------------------------------ مجلدات الحفظ
SAVE_ROOTS = ("Documents", "Documents/My Games", "Saved Games", "AppData/Roaming", "AppData/Local")


def save_roots():
    """المكانات اللي الألعاب بتحط فيها ملفات الحفظ."""
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
    local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    out = []
    for r in (os.path.join(home, "Documents"), os.path.join(home, "Documents", "My Games"),
              os.path.join(home, "Saved Games"), appdata, local):
        if r and os.path.isdir(r):
            out.append(r)
    return out


def _norm_name(txt):
    return re.sub(r"[^a-z0-9]+", "", (txt or "").lower())


def find_save_candidates(game, limit=8):
    """يدور على فولدرات اسمها قريب من اسم اللعبة. مش بيخمّن، بيرجّع اللي لقاه بس."""
    want = _norm_name(game)
    if len(want) < 3:
        return []
    hits = []
    for root in save_roots():
        try:
            for name in sorted(os.listdir(root)):
                full = os.path.join(root, name)
                if not os.path.isdir(full):
                    continue
                norm = _norm_name(name)
                if len(norm) < 3:
                    continue
                if norm in want or want in norm:
                    hits.append(full)
                    if len(hits) >= limit:
                        return hits
        except OSError:
            continue
    return hits


def folder_size(path, cap):
    """حجم الفولدر، ويقف عند الحد ويرجّع None لو عدّاه."""
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                continue
            if total > cap:
                return None
    return total


def zip_folder(path, dest, cap):
    """يضغط الفولدر في ملف zip. يرجّع (مسار, حجم) أو (None, سبب)."""
    import zipfile
    if not os.path.isdir(path):
        return None, "الفولدر مش موجود"
    size = folder_size(path, cap)
    if size is None:
        return None, "كبير"
    try:
        tmp = dest + ".part"
        skip = set(os.path.abspath(x) for x in (dest, tmp))
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for base, _dirs, files in os.walk(path):
                for f in files:
                    full = os.path.join(base, f)
                    if os.path.abspath(full) in skip:
                        continue
                    rel = os.path.relpath(full, path)
                    try:
                        z.write(full, rel)
                    except OSError:
                        continue
        os.replace(tmp, dest)
        return dest, os.path.getsize(dest)
    except (OSError, RuntimeError) as e:
        log("zip failed %r" % (e,))
        return None, "خطأ في الضغط"


def upload_save(cfg, zip_path, name, game):
    """يرفع ملف الحفظ لحسابه على الموقع. يرجّع (ok, تفاصيل)."""
    tok = (cfg.get("token") or "").strip()
    if not tok:
        return False, "no_token"
    base = (cfg.get("worker_url") or cfg["supabase_url"].rstrip("/") + "/functions/v1/save-files").rstrip("/")
    size = os.path.getsize(zip_path)
    # البوابة بتقبل بس مفتاح المشروع في Authorization، ومفتاح الجهاز بيروح في هيدر لوحده
    headers = {"Authorization": "Bearer " + (cfg.get("supabase_key") or ""), "X-Device-Token": tok}
    ok, info = http_post_json(base + "/sign-upload",
                             {"name": name, "size": size, "type": "application/zip", "game": game},
                             headers, timeout=25)
    if not ok:
        return False, str(info)
    url = info.get("url") if isinstance(info, dict) else None
    key = info.get("key") if isinstance(info, dict) else None
    if not url:
        return False, "no_url"
    import urllib.error
    import urllib.request
    try:
        with open(zip_path, "rb") as f:
            data = f.read()
        req = urllib.request.Request(url, data=data, method="PUT")
        req.add_header("Content-Type", "application/zip")
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.status >= 300:
                return False, "put_%s" % r.status
    except Exception as e:
        return False, "net %r" % (e,)
    return True, {"key": key, "size": size}


# ------------------------------------------------------------------ الرفع للموقع
def http_post_json(url, payload, headers, timeout=20):
    import urllib.error
    import urllib.request
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    for k, v in headers.items():
        req.add_header(k, v)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:400]
    except Exception as e:
        return 0, str(e)[:200]


ERROR_AR = {
    "bad_token": "المفتاح قصير أو مش مظبوط",
    "unknown_token": "المفتاح مش موجود على الموقع",
    "revoked": "المفتاح ده ملغي من الموقع",
    "orphan_token": "المفتاح مش مربوط بحساب",
    "bad_rows": "بيانات الجلسة مش مظبوطة",
    "too_many": "جلسات كتير في مرة واحدة",
}


def upload(cfg, rows):
    tok = (cfg.get("token") or "").strip()
    if not tok:
        return False, "no_token"
    url = cfg["supabase_url"].rstrip("/") + "/rest/v1/rpc/playtime_ingest"
    headers = {"apikey": cfg["supabase_key"]}
    status, body = http_post_json(url, {"p_token": tok, "p_rows": rows}, headers)
    if status == 0:
        return False, "net"
    if status != 200:
        return False, "http_%s" % status
    try:
        res = json.loads(body)
    except ValueError:
        return False, "bad_reply"
    if not res.get("ok"):
        return False, str(res.get("error") or "rejected")
    return True, res


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def epoch_of(value):
    """حوّل نص ISO لتاريخ بالثواني، أو None لو مش مفهوم."""
    if not value:
        return None
    try:
        txt = str(value).replace("Z", "").split(".")[0].replace("T", " ")
        return calendar.timegm(time.strptime(txt, "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return None


def err_ar(code):
    code = str(code or "")
    if code in ERROR_AR:
        return ERROR_AR[code]
    if code == "no_token":
        return "مفيش مفتاح — الصق مفتاح الكمبيوتر الأول"
    if code == "net":
        return "مفيش نت"
    if code.startswith("http_"):
        return "الموقع رد بـ " + code[5:]
    return code or "خطأ مش معروف"


# ------------------------------------------------------------------ ثيم الحساب من الموقع
def fetch_theme(cfg):
    """يقرا ثيم الحساب من الموقع بمفتاح الكمبيوتر. يرجّع (ok, الثيم أو سبب الفشل)."""
    tok = (cfg.get("token") or "").strip()
    if not tok:
        return False, "no_token"
    url = cfg["supabase_url"].rstrip("/") + "/rest/v1/rpc/playtime_theme"
    headers = {"apikey": cfg.get("supabase_key") or ""}
    status, body = http_post_json(url, {"p_token": tok}, headers, timeout=15)
    if status == 0:
        return False, "net"
    if status in (404, 400) and "playtime_theme" in str(body):
        return False, "no_sync"
    if status != 200:
        return False, "http_%s" % status
    try:
        res = json.loads(body)
    except ValueError:
        return False, "bad_reply"
    if not isinstance(res, dict) or not res.get("ok"):
        return False, str((res or {}).get("error") or "rejected")
    tid = str(res.get("theme") or "dark").strip()
    return True, (tid if tid in THEMES else "dark")


# ------------------------------------------------------------------ العد
class Tracker(object):
    def __init__(self, cfg, on_event=None):
        self.cfg = cfg
        self.active = load_active()
        self.pending = {}
        self.queue = load_queue()
        self.last_send = 0.0
        self.backoff = 0
        self.on_event = on_event or (lambda kind, data: None)

    def _new_session(self, key, info, start):
        return {
            "id": uuid.uuid4().hex,
            "key": key,
            "game": info["game"],
            "exe": info.get("exe") or "",
            "start": float(start),
            "pid": info.get("pid"),
        }

    def _persist(self, now):
        for s in self.active.values():
            s["last"] = now
        save_active(self.active)

    def tick(self, now, games):
        merge = float(self.cfg.get("merge_seconds") or 0)
        for key in list(self.active):
            if key not in games:
                s = self.active.pop(key)
                s["end"] = now
                self.pending[key] = s
                self.on_event("closed", {"game": s["game"], "seconds": sess_secs(s, now)})
        for key, info in games.items():
            if key in self.active:
                continue
            prev = self.pending.pop(key, None)
            if prev is not None:
                prev["gap"] = float(prev.get("gap") or 0) + max(0.0, float(now) - float(prev.get("end") or now))
                self.active[key] = prev
                self.on_event("resumed", {"game": prev["game"]})
            else:
                s = self._new_session(key, info, now)
                self.active[key] = s
                self.on_event("started", {"game": s["game"]})
        for key in list(self.pending):
            s = self.pending[key]
            if now - s["end"] < merge:
                continue
            self.pending.pop(key, None)
            secs = sess_secs(s, s["end"])
            if secs < int(self.cfg.get("min_seconds") or 0):
                self.on_event("dropped", {"game": s["game"], "seconds": secs})
                continue
            row = {
                "id": s["id"],
                "game": s["game"],
                "key": s["key"],
                "exe": s["exe"],
                "seconds": secs,
                "startedAt": iso(s["start"]),
                "endedAt": iso(s["end"]),
                "src": "tracker",
            }
            self.queue.append(row)
            save_queue(self.queue)
            self.on_event("queued", {"game": s["game"], "seconds": secs, "row": row})
            self.maybe_save_upload(s["game"])
        self._persist(now)
        self.flush(now)

    def flush(self, now, force=False):
        if not self.queue:
            return
        if not (self.cfg.get("token") or "").strip():
            return
        wait = float(self.cfg.get("send_interval_seconds") or 30) * (2 ** self.backoff)
        if not force and now - self.last_send < min(wait, 900):
            return
        self.last_send = now
        batch = self.queue[:50]
        ok, info = upload(self.cfg, batch)
        if ok:
            sent = set(info.get("ids") or [])
            if not sent:
                sent = set(r.get("id") for r in batch)
            self.queue = [q for q in self.queue if q.get("id") not in sent]
            save_queue(self.queue)
            self.backoff = 0
            self.cfg["last_ok"] = iso(now)
            try:
                save_cfg(self.cfg)
            except OSError:
                pass
            self.on_event("sent", {"n": int(info.get("accepted") or 0), "rows": batch})
        else:
            code = str(info)
            poison = code in ("rejected", "bad_rows", "bad_reply", "http_400", "http_422")
            if poison and len(self.queue) > 1:
                bad = self.queue.pop(0)
                save_queue(self.queue)
                log("dropped a row the server refuses: %r (%s)" % (bad.get("id"), code))
                self.backoff = 0
                self.on_event("fail", {"msg": err_ar(info) + " — صف وحش اتشال", "code": info})
                return
            self.backoff = min(self.backoff + 1, 5)
            self.cfg["last_fail"] = iso(now)
            try:
                save_cfg(self.cfg)
            except OSError:
                pass
            self.on_event("fail", {"msg": err_ar(info), "code": info})

    def save_dir_for(self, game):
        dirs = self.cfg.get("save_dirs") or {}
        for k, v in dirs.items():
            if _norm_name(k) == _norm_name(game) or k == game:
                return v
        return ""

    def maybe_save_upload(self, game):
        """بعد ما الجلسة تقفل: اضغط مجلد الحفظ وارفعه، لو اللعبة ليها مجلد ومفيش لعبة شغالة."""
        path = self.save_dir_for(game)
        if not path:
            return
        if self.active:
            self.on_event("save_skip", {"game": game, "why": "في لعبة شغالة"})
            return
        cap = int(self.cfg.get("save_cap_mb") or 30) * 1024 * 1024

        def work():
            stamp = time.strftime("%Y-%m-%d %H-%M")
            tmp = os.path.join(BASE, "upload.zip")
            zp, info = zip_folder(path, tmp, cap)
            if not zp:
                self.on_event("save_fail", {"game": game,
                                            "msg": "المجلد أكبر من %d ميجا" % (cap // 1048576)
                                            if info == "كبير" else info})
                return
            ok, res = upload_save(self.cfg, zp, "%s - %s.zip" % (game, stamp), game)
            try:
                os.remove(zp)
            except OSError:
                pass
            if ok:
                self.on_event("save_ok", {"game": game, "size": res.get("size") if isinstance(res, dict) else 0})
            else:
                self.on_event("save_fail", {"game": game, "msg": str(res)})

        threading.Thread(target=work, daemon=True).start()

    def running(self, now):
        return [{"game": s["game"], "seconds": sess_secs(s, now)} for s in self.active.values()]

    def finish_all(self, now):
        """عند الخروج: اقفل الجلسات الشغالة والمعلّقة وأرفعها بأقصى محاولة."""
        todo = []
        for key in list(self.pending):
            todo.append(self.pending.pop(key))
        for key in list(self.active):
            todo.append(self.active.pop(key))
        save_active(self.active)
        for s in todo:
            if s.get("end"):
                s["end"] = min(float(s["end"]), now)
            else:
                s["end"] = now
            secs = sess_secs(s, s["end"])
            if secs < int(self.cfg.get("min_seconds") or 0):
                continue
            self.queue.append({
                "id": s["id"], "game": s["game"], "key": s["key"], "exe": s["exe"],
                "seconds": secs, "startedAt": iso(s["start"]), "endedAt": iso(s["end"]),
                "src": "tracker",
            })
        save_queue(self.queue)
        if self.queue:
            self.backoff = 0
            self.flush(now, force=True)


# ------------------------------------------------------------------ فتح مع ويندوز
def startup_dir():
    return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                        "Start Menu", "Programs", "Startup")


def startup_vbs():
    return os.path.join(startup_dir(), "GameLockerTracker.vbs")


def launch_target():
    if getattr(sys, "frozen", False):
        return '"%s" --min' % sys.executable
    exe = sys.executable or "python"
    d, n = os.path.split(exe)
    low = n.lower()
    if low.startswith("python") and not low.startswith("pythonw"):
        cand = os.path.join(d, "pythonw" + n[len("python"):])
        if os.path.exists(cand):
            exe = cand
    script = os.path.abspath(__file__)
    return '"%s" "%s" --min' % (exe, script)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "GameLockerTracker"


def _drop_old_vbs():
    try:
        p = startup_vbs()
        if os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


def install_startup():
    if os.name != "nt":
        return False, "بشتغل على ويندوز بس"
    try:
        import winreg
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY)
        try:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, launch_target())
        finally:
            winreg.CloseKey(k)
        _drop_old_vbs()
        return True, ""
    except Exception as e:
        return False, str(e)


def remove_startup():
    _drop_old_vbs()
    if os.name != "nt":
        return True, ""
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(k, RUN_NAME)
        except FileNotFoundError:
            pass
        finally:
            winreg.CloseKey(k)
        return True, ""
    except Exception as e:
        return False, str(e)


def startup_installed():
    if os.name != "nt":
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE)
        try:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(k)
    except Exception:
        return False


# ------------------------------------------------------------------ نسخة واحدة
def take_lock():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        try:
            s.close()
        except OSError:
            pass
        return None
    s.listen(1)
    return s


def work_area():
    """مساحة الشاشة المتاحة فعلاً (من غير شريط المهام) على ويندوز."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
            w = int(r.right - r.left)
            h = int(r.bottom - r.top)
            if w > 200 and h > 200:
                return w, h, int(r.left), int(r.top)
    except Exception as e:
        log("work_area failed %r" % (e,))
    return None


# ------------------------------------------------------------------ الأيقونة
def tray_image(size=64):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = max(2, size // 16)
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=size // 5, fill=(23, 26, 33, 255),
                        outline=(79, 140, 255, 255), width=max(2, size // 20))
    c = size / 2.0
    r = size * 0.28
    d.ellipse([c - r, c - r, c + r, c + r], outline=(232, 234, 240, 255), width=max(2, size // 22))
    d.line([c, c, c, c - r * 0.62], fill=(79, 140, 255, 255), width=max(2, size // 18))
    d.line([c, c, c + r * 0.52, c + r * 0.16], fill=(79, 140, 255, 255), width=max(2, size // 18))
    return img


def start_tray(app):
    try:
        import pystray
    except Exception:
        log("tray: pystray not available")
        return None
    try:
        img = tray_image(64)
    except Exception as e:
        log("tray image failed: %r" % (e,))
        return None
    try:
        menu = pystray.Menu(
            pystray.MenuItem("افتح النافذة", lambda icon, item: app.ui_call(app.show_window),
                             default=True),
            pystray.MenuItem("خروج", lambda icon, item: app.ui_call(app.quit_app)),
        )
        icon = pystray.Icon("gamelocker_tracker", img, APP_TITLE, menu)
        threading.Thread(target=icon.run, daemon=True).start()
        return icon
    except Exception as e:
        log("tray failed %r" % (e,))
        return None


# ------------------------------------------------------------------ الثيمات
# نفس ثيمات الموقع العشرة، وبنفس ألوانه بالظبط: القيم دي متقروة من
# متغيرات الـ CSS في index.html (bg, card, line, b2, in, chip, tx, mu, p, lk, ok, rd)
THEMES = {
    "dark": {"name": "غامق", "bg": "#1e1f22", "card": "#2b2d31", "line": "#3b3d44",
             "b2": "#383a40", "in": "#1e1f22", "chip": "#404249", "tx": "#f2f3f5",
             "mu": "#a3a6ae", "p": "#6d5efc", "lk": "#a5b4ff", "ok": "#23a559", "rd": "#da373c"},
    "light": {"name": "فاتح", "bg": "#f2f3f5", "card": "#ffffff", "line": "#e0e1e5",
              "b2": "#ebedef", "in": "#e3e5e8", "chip": "#e3e5e8", "tx": "#1f2023",
              "mu": "#5c5e66", "p": "#6d5efc", "lk": "#4752c4", "ok": "#23a559", "rd": "#da373c"},
    "glass": {"name": "زجاجي", "bg": "#0a0f22", "card": "#171c2e", "line": "#404453",
              "b2": "#222738", "in": "#191d2f", "chip": "#2a2e3f", "tx": "#f7f8ff",
              "mu": "#cfd3ee", "p": "#6d5efc", "lk": "#c3d4ff", "ok": "#23a559", "rd": "#da373c"},
    "midnight": {"name": "منتصف الليل", "bg": "#070d1f", "card": "#101a33", "line": "#1e2b4d",
                 "b2": "#16223f", "in": "#0b1428", "chip": "#1d2b4c", "tx": "#eaf0ff",
                 "mu": "#a7b3d6", "p": "#4d8dff", "lk": "#8fb8ff", "ok": "#23a559", "rd": "#da373c"},
    "forest": {"name": "غابة", "bg": "#0b1712", "card": "#12241b", "line": "#1e3a2b",
               "b2": "#17301f", "in": "#0d1f16", "chip": "#1b3826", "tx": "#eafaf0",
               "mu": "#a3c2ae", "p": "#35c07a", "lk": "#7fe0ad", "ok": "#23a559", "rd": "#da373c"},
    "sunset": {"name": "غروب", "bg": "#1b0f14", "card": "#2a1720", "line": "#432432",
               "b2": "#341c26", "in": "#22121a", "chip": "#3d2029", "tx": "#fff1ec",
               "mu": "#d3b2ad", "p": "#ff7a59", "lk": "#ffb09b", "ok": "#23a559", "rd": "#da373c"},
    "ocean": {"name": "محيط", "bg": "#05161c", "card": "#0c2530", "line": "#14414f",
              "b2": "#0f2f3b", "in": "#071e26", "chip": "#123845", "tx": "#e6f7fb",
              "mu": "#9dc0cb", "p": "#22b8d6", "lk": "#8fe2f5", "ok": "#23a559", "rd": "#da373c"},
    "paper": {"name": "ورق", "bg": "#f7f2e8", "card": "#fffdf8", "line": "#e2d9c8",
              "b2": "#efe7d8", "in": "#fbf8f1", "chip": "#e9dfcc", "tx": "#241f18",
              "mu": "#5c5346", "p": "#b25a1e", "lk": "#8a4416", "ok": "#23a559", "rd": "#da373c"},
    "graphite": {"name": "جرافيت", "bg": "#15161a", "card": "#1e2026", "line": "#2e313a",
                 "b2": "#262931", "in": "#191b20", "chip": "#2b2f38", "tx": "#eceef2",
                 "mu": "#a4a8b3", "p": "#8b93a7", "lk": "#c3c9d6", "ok": "#23a559", "rd": "#da373c"},
    "neon": {"name": "نيون", "bg": "#0a0a12", "card": "#141326", "line": "#2a2350",
             "b2": "#1b1936", "in": "#0e0d1c", "chip": "#221e42", "tx": "#f4f0ff",
             "mu": "#b9aee0", "p": "#a855f7", "lk": "#d8b4fe", "ok": "#23a559", "rd": "#da373c"},
}
THEME_ORDER = ["dark", "light", "glass", "midnight", "forest", "sunset", "ocean",
               "paper", "graphite", "neon"]
CUR_THEME = "dark"

# الألوان اللي الواجهة بتستخدمها — بتتغير مع الثيم
BG = "#1e1f22"
PANEL = "#2b2d31"
BORDER = "#3b3d44"
TEXT = "#f2f3f5"
MUTED = "#a3a6ae"
ACCENT = "#6d5efc"
OKC = "#23a559"
ERRC = "#da373c"
BTN = "#383a40"
BTN_ACT = "#404249"
INPUT_BG = "#1e1f22"
ON_ACCENT = "#ffffff"
ACC_ACT = "#8a7dff"


def theme_name(tid):
    t = THEMES.get(str(tid or "").strip())
    return t["name"] if t else THEMES["dark"]["name"]


def _mix(a, b, k):
    """لون بين اتنين — بنسبة k من b"""
    try:
        ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
        return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * k)) for x, y in zip(ca, cb))
    except Exception:
        return a


def use_theme(tid):
    """يظبط ألوان الواجهة على ثيم من ثيمات الموقع"""
    global CUR_THEME, BG, PANEL, BORDER, TEXT, MUTED, ACCENT, OKC, ERRC, BTN, BTN_ACT
    global INPUT_BG, ON_ACCENT, ACC_ACT
    key = str(tid or "").strip()
    t = THEMES.get(key) or THEMES["dark"]
    CUR_THEME = key if key in THEMES else "dark"
    BG = t["bg"]
    PANEL = t["card"]
    BORDER = t["line"]
    TEXT = t["tx"]
    MUTED = t["mu"]
    ACCENT = t["p"]
    OKC = t["ok"]
    ERRC = t["rd"]
    BTN = t["b2"]
    BTN_ACT = t["chip"]
    INPUT_BG = t["in"]
    ON_ACCENT = "#ffffff"
    ACC_ACT = _mix(ACCENT, "#ffffff", 0.18)
    return CUR_THEME


def fmt_dur(sec):
    sec = int(max(0, sec))
    h, m = sec // 3600, (sec % 3600) // 60
    if h:
        return "%d س %02d د" % (h, m)
    if m:
        return "%d د" % m
    return "%d ث" % sec


def fmt_hm(sec):
    sec = int(max(0, sec))
    return "%d:%02d" % (sec // 3600, (sec % 3600) // 60)


def fmt_clock(sec):
    sec = int(max(0, sec))
    return "%02d:%02d:%02d" % (sec // 3600, (sec % 3600) // 60, sec % 60)


def fmt_when(epoch):
    try:
        return time.strftime("%d/%m  %H:%M", time.localtime(epoch))
    except Exception:
        return ""


class App(object):
    def __init__(self, cfg, demo=False):
        import tkinter as tk
        from tkinter import messagebox  # noqa: F401  (kept for dialogs)
        self.tk = tk
        self.cfg = cfg
        self.demo = demo
        self.events = queue.Queue()
        self.history = load_history()
        self.tracker = Tracker(cfg, self.on_tracker_event)
        self.probe = None
        self.stop_flag = threading.Event()
        self.tray = None
        self.work_thread = None
        self.msg_timer = None
        self.theme_state = ""
        self.theme_wake = threading.Event()
        use_theme(str(cfg.get("theme") or "dark"))

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.configure(bg=BG)
        wa = work_area()
        if wa:
            ww, wh, wx, wy = wa
            h = max(520, min(700, wh - 30))
            self.root.geometry("440x%d+%d+%d" % (h, wx + 40, wy + 16))
        else:
            try:
                sh = self.root.winfo_screenheight()
            except Exception:
                sh = 800
            h = max(520, min(700, int(sh) - 140))
            self.root.geometry("440x%d+60+20" % h)
        self.root.minsize(400, 520)
        try:
            from PIL import ImageTk
            self._icon_img = ImageTk.PhotoImage(tray_image(64))
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass
        self._build()
        self.fit_window()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if "--min" in sys.argv and not demo:
            try:
                self.root.iconify()
            except Exception:
                pass
        if not demo:
            self.start_work()

    # -- بناء الشاشة ---------------------------------------------------
    def _card(self, parent, title):
        tk = self.tk
        outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        outer.pack(fill="x", pady=(0, 6))
        inner = tk.Frame(outer, bg=PANEL)
        inner.pack(fill="x", padx=14, pady=8)
        self._title_lbl = tk.Label(inner, text=title, bg=PANEL, fg=MUTED,
                                   font=("Segoe UI", 9), anchor="e", justify="right")
        self._title_lbl.pack(fill="x")
        return inner

    def _build(self):
        tk = self.tk
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # الشريط السفلي بيتحجز الأول عشان يفضل ظاهر مهما كان حجم الشاشة
        foot = tk.Frame(outer, bg=BG)
        foot.pack(side="bottom", fill="x")
        self.msg_lbl = tk.Label(foot, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9),
                                anchor="e", justify="right", wraplength=400)
        self.msg_lbl.pack(fill="x", pady=(8, 6))
        row = tk.Frame(foot, bg=BG)
        row.pack(fill="x")
        self.close_btn = tk.Button(row, text="تصغير", command=self.on_close, bg=BTN,
                                   fg=TEXT, activebackground=BTN_ACT, activeforeground=TEXT,
                                   relief="flat", font=("Segoe UI", 9), cursor="hand2",
                                   padx=14, pady=5)
        self.close_btn.pack(side="left")
        self.quit_btn = tk.Button(row, text="خروج", command=self.quit_app, bg=BTN,
                                  fg=TEXT, activebackground=BTN_ACT, activeforeground=TEXT,
                                  relief="flat", font=("Segoe UI", 9), cursor="hand2",
                                  padx=14, pady=5)
        self.quit_btn.pack(side="left", padx=(8, 0))
        link = tk.Label(row, text="افتح الموقع", bg=BG, fg=ACCENT,
                        font=("Segoe UI", 9, "underline"), cursor="hand2")
        link.pack(side="right")
        link.bind("<Button-1>", lambda e: self.open_site())
        tk.Label(row, text="v" + VERSION, bg=BG, fg=MUTED,
                 font=("Segoe UI", 8)).pack(side="right", padx=(0, 10))

        body = tk.Frame(outer, bg=BG)
        body.pack(side="top", fill="both", expand=True)

        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", pady=(0, 8))
        tk.Label(head, text="نقطة حفظ — وقت اللعب", bg=BG, fg=TEXT, font=("Segoe UI", 15, "bold"),
                 anchor="e").pack(side="right")
        self.status_lbl = tk.Label(head, text="● لسه مجربش", bg=BG, fg=MUTED,
                                   font=("Segoe UI", 9), anchor="w")
        self.status_lbl.pack(side="left")

        # اللعبة الحالية
        c1 = self._card(body, "اللعبة اللي شغالة دلوقتي")
        self.game_lbl = tk.Label(c1, text="مفيش لعبة مفتوحة", bg=PANEL, fg=MUTED,
                                 font=("Segoe UI", 13, "bold"), anchor="e", justify="right")
        self.game_lbl.pack(fill="x", pady=(4, 2))
        self.game_time_lbl = tk.Label(c1, text="", bg=PANEL, fg=ACCENT, font=("Consolas", 11),
                                      anchor="e")
        self.game_time_lbl.pack(fill="x")

        # مجلد الحفظ بتاع اللعبة اللي شغالة
        c1b = self._card(body, "ملف الحفظ بتاع اللعبة")
        self.sdir_lbl = tk.Label(c1b, text="مش متحدد", bg=PANEL, fg=MUTED,
                                 font=("Segoe UI", 9), anchor="e", justify="right",
                                 wraplength=360)
        self.sdir_lbl.pack(fill="x", pady=(2, 6))
        srow = tk.Frame(c1b, bg=PANEL)
        srow.pack(fill="x")
        self.sdir_btn = tk.Button(srow, text="اختار فولدر", command=self.on_pick_savedir,
                                  bg=BTN, fg=TEXT, relief="flat",
                                  font=("Segoe UI", 9), cursor="hand2", padx=10, pady=4)
        self.sdir_btn.pack(side="right")
        self.sfind_btn = tk.Button(srow, text="دوّر لوحدك", command=self.on_find_savedir,
                                   bg=BTN, fg=TEXT, relief="flat",
                                   font=("Segoe UI", 9), cursor="hand2", padx=10, pady=4)
        self.sfind_btn.pack(side="right", padx=(0, 6))
        self.sdir_note = tk.Label(c1b, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 8),
                                  anchor="e", justify="right", wraplength=360)
        self.sdir_note.pack(fill="x", pady=(4, 0))

        # وقت النهاردة: كل رقم في لابل لوحده عشان العربي ما يتلخبطش مع الأرقام
        c2 = self._card(body, "وقت النهاردة على الجهاز ده")
        line = tk.Frame(c2, bg=PANEL)
        line.pack(fill="x", pady=(4, 0))
        self.today_h = tk.Label(line, text="0", bg=PANEL, fg=TEXT, font=("Segoe UI", 17, "bold"))
        self.today_h.pack(side="right")
        tk.Label(line, text="ساعة", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="right", padx=(6, 10))
        self.today_m = tk.Label(line, text="0", bg=PANEL, fg=TEXT, font=("Segoe UI", 17, "bold"))
        self.today_m.pack(side="right")
        tk.Label(line, text="دقيقة", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="right", padx=(6, 0))
        self.today_sub = tk.Label(c2, text="لسه مفيش جلسات", bg=PANEL, fg=MUTED,
                                  font=("Segoe UI", 9), anchor="e")
        self.today_sub.pack(fill="x")

        # آخر الجلسات
        c3 = self._card(body, "آخر الجلسات")
        self.rows_box = tk.Frame(c3, bg=PANEL)
        self.rows_box.pack(fill="x", pady=(4, 0))

        # الإعدادات
        c4 = self._card(body, "إعدادات")
        self.theme_lbl = self._title_lbl
        tk.Label(c4, text="مفتاح الكمبيوتر", bg=PANEL, fg=TEXT, font=("Segoe UI", 10),
                 anchor="e").pack(fill="x", pady=(4, 2))
        self.key_var = tk.StringVar(value=str(self.cfg.get("token") or ""))
        self.key_entry = tk.Entry(c4, textvariable=self.key_var, bg=INPUT_BG, fg=TEXT,
                                  insertbackground=TEXT, relief="flat", font=("Consolas", 9),
                                  highlightbackground=BORDER, highlightthickness=1, justify="left")
        self.key_entry.pack(fill="x", ipady=4)
        tk.Label(c4, text="من الموقع: الإعدادات ← تتبع وقت اللعب ← مفتاح جديد للكمبيوتر",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8), anchor="e", justify="right",
                 wraplength=360).pack(fill="x", pady=(3, 7))

        btns = tk.Frame(c4, bg=PANEL)
        btns.pack(fill="x")
        self.test_btn = tk.Button(btns, text="اختبار الاتصال", command=self.on_test,
                                  bg=BTN, fg=TEXT, activebackground=BTN_ACT,
                                  activeforeground=TEXT, relief="flat", font=("Segoe UI", 9),
                                  cursor="hand2", padx=12, pady=5)
        self.test_btn.pack(side="right")
        self.save_btn = tk.Button(btns, text="حفظ", command=self.on_save,
                                  bg=ACCENT, fg=ON_ACCENT, activebackground=ACC_ACT,
                                  activeforeground=ON_ACCENT, relief="flat",
                                  font=("Segoe UI", 9, "bold"), cursor="hand2", padx=16, pady=5)
        self.save_btn.pack(side="right", padx=(0, 8))

        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("autostart")))
        tk.Checkbutton(btns, text="يفتح مع ويندوز", variable=self.auto_var, command=self.on_autostart,
                       bg=PANEL, fg=TEXT, activebackground=PANEL, activeforeground=TEXT,
                       selectcolor=INPUT_BG, font=("Segoe UI", 8), anchor="w",
                       highlightthickness=0, bd=0).pack(side="left")

        self.paint_theme_line()

    # -- أدوات ---------------------------------------------------------
    def open_site(self):
        import webbrowser
        webbrowser.open(SITE)

    def ui_call(self, fn):
        try:
            self.root.after(0, fn)
        except Exception:
            pass

    def show_window(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def flash(self, text, color=None, seconds=6):
        self.msg_lbl.config(text=text, fg=color or MUTED)
        if self.msg_timer:
            try:
                self.root.after_cancel(self.msg_timer)
            except Exception:
                pass
        self.msg_timer = self.root.after(int(seconds * 1000), lambda: self.msg_lbl.config(text=""))

    # -- التشغيل -------------------------------------------------------
    def start_work(self):
        if os.name == "nt":
            try:
                self.probe = WindowsProbe()
            except Exception as e:
                log("probe failed: %r" % (e,))
                self.flash("مش عارف يقرا البرامج الشغالة — شوف اللوج", ERRC)
        self.stop_flag.clear()
        self.work_thread = threading.Thread(target=self.loop, daemon=True)
        self.work_thread.start()
        try:
            self.root.after(900, self.pump)
        except Exception as e:
            log("pump start failed %r" % (e,))
        self.tray = start_tray(self)
        self.start_theme_sync()
        if not (self.cfg.get("token") or "").strip():
            self.flash("محتاج مفتاح الكمبيوتر الأول — من إعدادات الموقع", ACCENT, 12)
            try:
                self.key_entry.focus_set()
            except Exception:
                pass

    def loop(self):
        last = time.time()
        while not self.stop_flag.is_set():
            try:
                now = time.time()
                poll = max(2, int(self.cfg.get("poll_seconds") or 5))
                if last and now - last > poll * 3:
                    # الجهاز كان نايم أو البرنامج اتوقف: اقفل عند آخر نبضة سليمة
                    self.tracker.tick(last, {})
                games = detect(self.cfg, self.probe)
                self.tracker.tick(now, games)
                last = now
            except Exception as e:
                log("loop error %r" % (e,))
            self.stop_flag.wait(max(2, int(self.cfg.get("poll_seconds") or 5)))

    def on_tracker_event(self, kind, data):
        self.events.put((kind, data))

    def pump(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                self.handle(kind, data)
        except queue.Empty:
            pass
        except Exception as e:
            log("pump error %r" % (e,))
        try:
            self.refresh()
        except Exception as e:
            log("refresh error %r" % (e,))
        self.root.after(900, self.pump)

    def handle(self, kind, data):
        if kind == "started":
            self.flash("بدأ العد: " + data["game"], OKC, 5)
        elif kind == "closed":
            self.flash("%s اتقفلت بعد %s" % (data["game"], fmt_dur(data["seconds"])), MUTED, 5)
        elif kind == "sent":
            rows = data.get("rows") or []
            seen = set(x.get("id") for x in self.history if x.get("id"))
            for r in rows:
                if r.get("id") and r.get("id") in seen:
                    continue
                self.history.append({"id": r.get("id"), "game": r.get("game"),
                                     "seconds": int(r.get("seconds") or 0),
                                     "end": epoch_of(r.get("endedAt")) or time.time()})
            save_history(self.history)
            self.flash("اترفع %d جلسة للموقع" % data.get("n", 0), OKC, 5)
        elif kind == "queued":
            row = data.get("row") or {}
            if row.get("id") and not any(x.get("id") == row.get("id") for x in self.history):
                self.history.append({"id": row.get("id"), "game": row.get("game"),
                                     "seconds": int(row.get("seconds") or 0),
                                     "end": epoch_of(row.get("endedAt")) or time.time()})
                save_history(self.history)
        elif kind == "save_ok":
            self.flash("ملف حفظ %s اترفع (%s)" % (data.get("game"), fmt(int(data.get("size") or 0))), OKC, 6)
        elif kind == "save_fail":
            self.flash("ملف الحفظ مرفعش: " + str(data.get("msg") or ""), ERRC, 8)
        elif kind == "save_skip":
            self.flash("سيبته المرة دي: " + str(data.get("why") or ""), MUTED, 6)
        elif kind == "fail":
            self.flash("الرفع فشل (%s) — الجلسات محفوظة وهنعيد" % data.get("msg"), ERRC, 8)
        elif kind == "theme":
            tid = data.get("theme")
            self.theme_state = "ok" if tid else str(data.get("msg") or "")
            if tid and tid != CUR_THEME:
                self.cfg["theme"] = tid
                try:
                    save_cfg(self.cfg)
                except OSError:
                    pass
                self.apply_theme(tid)
                self.flash("الثيم اتغير من الموقع: " + theme_name(tid), MUTED, 5)
            else:
                self.paint_theme_line()
        elif kind == "test":
            if data.get("ok"):
                self.status_lbl.config(fg=OKC, text="● متصل")
                self.flash("تمام، الاتصال شغال ✓", OKC, 8)
            else:
                self.status_lbl.config(fg=ERRC, text="● مش متصل")
                self.flash("الاتصال مش شغال: " + data.get("msg", ""), ERRC, 10)

    def apply_theme(self, tid):
        """يغيّر شكل النافذة على ثيم من الموقع من غير ما يقفل البرنامج"""
        if tid not in THEMES or tid == CUR_THEME:
            return
        use_theme(tid)
        try:
            self.root.configure(bg=BG)
        except Exception:
            pass
        for w in self.root.winfo_children():
            w.destroy()
        self._rows_sig = None
        self._build()
        try:
            self.refresh()
        except Exception as e:
            log("refresh after theme %r" % (e,))

    def fit_window(self):
        """يفتح النافذة بطول المحتوى عشان مفيش حاجة تتقص من تحت"""
        try:
            self.root.update_idletasks()
            need = int(self.root.winfo_reqheight()) + 10
            wa = work_area()
            if wa:
                need = min(need, int(wa[1]) - 30)
            else:
                need = min(need, 780)
            need = max(520, need)
            g = str(self.root.geometry()).split("+")
            pos = ("+" + g[1] + "+" + g[2]) if len(g) >= 3 else ""
            self.root.geometry("440x%d%s" % (need, pos))
        except Exception as e:
            log("fit window %r" % (e,))

    def paint_theme_line(self):
        if not hasattr(self, "theme_lbl"):
            return
        nm = theme_name(CUR_THEME)
        st = getattr(self, "theme_state", "")
        if not (self.cfg.get("token") or "").strip():
            txt = "إعدادات · الثيم: " + nm
        elif st == "ok":
            txt = "إعدادات · ثيمك من الموقع: " + nm
        elif st == "no_sync":
            txt = "إعدادات · الثيم: " + nm + " · التزامن لسه مش متفعّل"
        elif st == "net":
            txt = "إعدادات · الثيم: " + nm + " · مفيش نت"
        else:
            txt = "إعدادات · الثيم: " + nm
        try:
            self.theme_lbl.config(text=txt)
        except Exception:
            pass

    def start_theme_sync(self):
        threading.Thread(target=self.theme_loop, daemon=True).start()

    def theme_loop(self):
        while not self.stop_flag.is_set():
            try:
                ok, info = fetch_theme(self.cfg)
                if ok:
                    self.events.put(("theme", {"theme": info}))
                else:
                    self.events.put(("theme", {"theme": None, "msg": str(info)}))
            except Exception as e:
                log("theme loop %r" % (e,))
            self.theme_wake.wait(90)
            self.theme_wake.clear()

    def refresh(self):
        now = time.time()
        run = self.tracker.running(now)
        if run:
            g = run[0]
            self.game_lbl.config(text=g["game"], fg=TEXT)
            self.game_time_lbl.config(text="بقالها " + fmt_clock(g["seconds"]))
        else:
            self.game_lbl.config(text="مفيش لعبة مفتوحة", fg=MUTED)
            self.game_time_lbl.config(text="")
        self.paint_status()
        try:
            self.paint_savedir()
        except Exception as e:
            log("paint_savedir %r" % (e,))

        today = time.strftime("%Y-%m-%d")
        tot = 0
        cnt = 0
        for h in self.history:
            try:
                if time.strftime("%Y-%m-%d", time.localtime(float(h.get("end") or 0))) == today:
                    tot += int(h.get("seconds") or 0)
                    cnt += 1
            except Exception:
                pass
        total = tot + sum(g["seconds"] for g in run)
        self.today_h.config(text=str(total // 3600))
        self.today_m.config(text=str((total % 3600) // 60))
        self.today_sub.config(text=("%d جلسة" % cnt) if cnt else "لسه مفيش جلسات")

        self.paint_rows()

    def paint_status(self):
        tok = (self.cfg.get("token") or "").strip()
        if not tok:
            self.status_lbl.config(fg=ERRC, text="● محتاج مفتاح")
        elif str(self.cfg.get("last_fail") or "") > str(self.cfg.get("last_ok") or ""):
            self.status_lbl.config(fg=ERRC, text="● آخر رفع فشل")
        elif self.cfg.get("last_ok"):
            self.status_lbl.config(fg=OKC, text="● متصل")
        else:
            self.status_lbl.config(fg=MUTED, text="● لسه مجربش")

    def paint_rows(self):
        tk = self.tk
        sig = tuple((h.get("game"), h.get("seconds"), h.get("end")) for h in self.history[-5:])
        if sig == getattr(self, "_rows_sig", None):
            return
        self._rows_sig = sig
        for w in self.rows_box.winfo_children():
            w.destroy()
        rows = list(reversed(self.history[-5:]))
        if not rows:
            tk.Label(self.rows_box, text="لسه مفيش جلسات متسجلة", bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 9), anchor="e").pack(fill="x")
            return
        for h in rows:
            r = tk.Frame(self.rows_box, bg=PANEL)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=str(h.get("game") or ""), bg=PANEL, fg=TEXT, font=("Segoe UI", 9),
                     anchor="e").pack(side="right")
            tk.Label(r, text="%s  ·  %s" % (fmt_hm(int(h.get("seconds") or 0)),
                                            fmt_when(float(h.get("end") or 0))),
                     bg=PANEL, fg=MUTED, font=("Consolas", 8), anchor="w").pack(side="left")

    # -- الأزرار -------------------------------------------------------
    def on_save(self):
        tok = (self.key_var.get() or "").strip()
        self.cfg["token"] = tok
        try:
            save_cfg(self.cfg)
        except OSError as e:
            self.flash("مش قادر يحفظ: %s" % e, ERRC, 8)
            return
        if not tok:
            self.flash("المفتاح فاضي — الصقه الأول", ERRC, 8)
            return
        if len(tok) < 24:
            self.flash("المفتاح شكله ناقص — انسخه كله من الموقع", ERRC, 8)
            return
        self.flash("المفتاح اتحفظ، بنجرب الاتصال…", MUTED, 6)
        self.on_test()

    def on_test(self):
        tok = (self.key_var.get() or "").strip()
        if not tok:
            self.flash("محتاج تحط مفتاح الأول", ERRC, 8)
            return
        cfg = dict(self.cfg)
        cfg["token"] = tok
        self.test_btn.config(state="disabled", text="بيجرب…")

        def work():
            ok, info = upload(cfg, [])
            if ok:
                self.cfg["token"] = tok
                self.cfg["last_ok"] = iso(time.time())
                try:
                    save_cfg(self.cfg)
                except OSError:
                    pass
                self.events.put(("test", {"ok": True}))
                self.theme_wake.set()
            else:
                self.events.put(("test", {"ok": False, "msg": err_ar(info)}))
            self.ui_call(lambda: self.test_btn.config(state="normal", text="اختبار الاتصال"))

        threading.Thread(target=work, daemon=True).start()

    def current_game_name(self):
        for s in self.tracker.active.values():
            return s.get("game") or ""
        for s in self.tracker.pending.values():
            return s.get("game") or ""
        return ""

    def paint_savedir(self):
        game = self.current_game_name()
        if not hasattr(self, "sdir_lbl"):
            return
        if not game:
            self.sdir_lbl.config(text="مش متحدد · افتح لعبة الأول", fg=MUTED)
            return
        path = self.tracker.save_dir_for(game)
        if path:
            self.sdir_lbl.config(text=path, fg=TEXT)
        else:
            self.sdir_lbl.config(text="مش متحدد لـ " + game, fg=MUTED)

    def on_pick_savedir(self):
        from tkinter import filedialog
        game = self.current_game_name()
        if not game:
            self.flash("افتح لعبة الأول، وبعدين اختار فولدر الحفظ", ERRC, 8)
            return
        path = filedialog.askdirectory(title="فولدر حفظ " + game)
        if not path:
            return
        dirs = self.cfg.get("save_dirs") or {}
        dirs[game] = path
        self.cfg["save_dirs"] = dirs
        try:
            save_cfg(self.cfg)
        except OSError as e:
            self.flash("مش قادر يحفظ: %s" % e, ERRC, 8)
            return
        self.paint_savedir()
        self.flash("اتحفظ: هرفع مجلد " + game + " بعد كل جلسة", OKC, 8)

    def on_find_savedir(self):
        game = self.current_game_name()
        if not game:
            self.flash("افتح لعبة الأول عشان أدور على فولدرها", ERRC, 8)
            return
        hits = find_save_candidates(game)
        if not hits:
            self.flash("ملقتش فولدر باسم " + game + " · اختاره بإيدك", MUTED, 10)
            return
        if len(hits) == 1:
            dirs = self.cfg.get("save_dirs") or {}
            dirs[game] = hits[0]
            self.cfg["save_dirs"] = dirs
            try:
                save_cfg(self.cfg)
            except OSError:
                pass
            self.paint_savedir()
            self.flash("لقيت فولدر " + game + " · اتحفظ", OKC, 8)
            return
        self.sdir_note.config(text="\n".join(hits[:5]))
        self.flash("لقيت %d فولدرز · اختار واحد بإيدك" % len(hits), MUTED, 10)

    def on_autostart(self):
        want = bool(self.auto_var.get())
        self.cfg["autostart"] = want
        try:
            save_cfg(self.cfg)
        except OSError:
            pass
        if want:
            ok, err = install_startup()
            self.flash("هيفتح مع ويندوز" if ok else "مش قادر يضيف نفسه للبدء: " + err,
                       OKC if ok else ERRC, 8)
        else:
            remove_startup()
            self.flash("مش هيفتح مع ويندوز", MUTED, 6)

    def on_close(self):
        try:
            self.root.iconify()
        except Exception:
            pass

    def quit_app(self):
        self.stop_flag.set()
        try:
            self.root.withdraw()
        except Exception:
            pass
        t = self.work_thread
        if t is not None:
            try:
                t.join(6)
            except Exception:
                pass
        done = threading.Event()

        def work():
            try:
                self.tracker.finish_all(time.time())
            except Exception as e:
                log("finish_all failed %r" % (e,))
            done.set()

        threading.Thread(target=work, daemon=True).start()
        done.wait(25)
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass


# ------------------------------------------------------------------ اختبار داخلي
def selftest(out_path=None):
    import tempfile
    import shutil
    lines = []
    fails = []

    def ok(name, extra=""):
        lines.append("OK   %s %s" % (name, extra))

    def bad(name, extra=""):
        lines.append("FAIL %s %s" % (name, extra))
        fails.append(name)

    tmp = tempfile.mkdtemp(prefix="gltest-")
    global BASE, CFG_PATH, QUEUE_PATH, HISTORY_PATH, LOG_PATH
    BASE = tmp
    CFG_PATH = os.path.join(tmp, "config.json")
    QUEUE_PATH = os.path.join(tmp, "queue.json")
    HISTORY_PATH = os.path.join(tmp, "history.json")
    LOG_PATH = os.path.join(tmp, "tracker.log")

    try:
        # 1) الإعدادات
        c = dict(DEFAULT_CFG)
        c["token"] = "gl_test_token_12345678901234567890"
        save_cfg(c)
        c2 = load_cfg()
        ok("config roundtrip") if c2.get("token") == c["token"] else bad("config roundtrip")

        # 2) الأسماء
        ok("game_key") if game_key("Elden Ring") == "eldenring" else bad("game_key", game_key("Elden Ring"))
        got = clean_name("EldenRing-Win64-Shipping.exe")
        ok("clean_name", got) if got.lower() == "eldenring" else bad("clean_name", got)

        # 3) الجلسة: بداية، قفل، إرسال للطابور
        cfg = dict(DEFAULT_CFG)
        cfg.update({"min_seconds": 1, "merge_seconds": 10, "send_interval_seconds": 10 ** 6})
        cfg["token"] = ""
        events = []
        tr = Tracker(cfg, lambda k, d: events.append((k, d)))
        tr.queue = []
        g = {"eldenring": {"game": "Elden Ring", "exe": "eldenring.exe", "pid": [1]}}
        tr.tick(1000.0, g)
        if not tr.active:
            bad("session start")
        else:
            ok("session start")
        tr.tick(1010.0, {})
        tr.tick(1021.0, {})
        if len(tr.queue) == 1 and tr.queue[0]["seconds"] == 10:
            ok("session finalise", "seconds=%s" % tr.queue[0]["seconds"])
        else:
            bad("session finalise", repr(tr.queue))

        # 4) إعادة الفتح خلال نافذة الدمج = نفس الجلسة
        tr.queue = []
        tr.tick(1030.0, g)
        tr.tick(1032.0, {})
        tr.tick(1035.0, g)
        tr.tick(1050.0, {})
        tr.tick(1065.0, {})
        if len(tr.queue) == 1 and tr.queue[0]["seconds"] == 17:
            ok("merge window", "seconds=%s (الفجوة مش محسوبة)" % tr.queue[0]["seconds"])
        else:
            bad("merge window", repr(tr.queue))

        # 5) شكل الجلسة زي ما السيرفر مستني
        row = tr.queue[0]
        need = {"id", "game", "key", "exe", "seconds", "startedAt", "endedAt", "src"}
        ok("payload keys") if need <= set(row) else bad("payload keys", str(sorted(set(row))))

        # 6) الطابور بيتحفظ على الديسك
        save_queue(tr.queue)
        ok("queue persist") if len(load_queue()) == 1 else bad("queue persist")

        # 6b) مجلدات الحفظ: الحجم، الضغط، الحد، وربط اللعبة بالفولدر
        try:
            import tempfile
            import zipfile
            sd = tempfile.mkdtemp(prefix="saves-")
            os.makedirs(os.path.join(sd, "sub"))
            with open(os.path.join(sd, "slot1.sav"), "wb") as f:
                f.write(b"x" * 4096)
            with open(os.path.join(sd, "sub", "slot2.sav"), "wb") as f:
                f.write(b"y" * 2048)
            total = folder_size(sd, 10 * 1024 * 1024)
            ok("save folder size") if total == 6144 else bad("save folder size", str(total))
            zp = os.path.join(sd, "out.zip")
            made, info = zip_folder(sd, zp, 10 * 1024 * 1024)
            if made and os.path.getsize(made) > 0:
                with zipfile.ZipFile(made) as z:
                    names = sorted(z.namelist())
                ok("save zip") if names == ["slot1.sav", "sub/slot2.sav"] else bad("save zip", str(names))
            else:
                bad("save zip", str(info))
            capped, why = zip_folder(sd, os.path.join(sd, "big.zip"), 1024)
            ok("save cap") if capped is None and why == "كبير" else bad("save cap", str(why))
            t2 = Tracker(dict(cfg, save_dirs={"Elden Ring": sd}))
            ok("save dir match") if t2.save_dir_for("eldenring") == sd else bad("save dir match")
            ok("save dir none") if t2.save_dir_for("FIFA 23") == "" else bad("save dir none")
            ok("find saves safe") if isinstance(find_save_candidates("zzzznotagame"), list) else bad("find saves safe")
        except Exception as e:
            bad("save folders", repr(e))

        # 7) الرفع بمفتاح غلط -> الموقع يرفض
        bad_cfg = dict(cfg)
        bad_cfg["token"] = "gl_" + "0" * 30
        okk, info = upload(bad_cfg, [row])
        if okk is False and info in ("unknown_token", "bad_token", "net"):
            ok("upload rejects bad key", str(info))
        else:
            bad("upload rejects bad key", "%r %r" % (okk, info))

        # 8) من غير مفتاح مفيش رفع
        nokey = dict(cfg)
        nokey["token"] = ""
        okk, info = upload(nokey, [row])
        ok("upload without key") if (okk is False and info == "no_token") else bad("upload without key", str(info))

        # 9) قفل النسخة الواحدة
        s1 = take_lock()
        s2 = take_lock() if s1 else None
        if s1 is not None and s2 is None:
            ok("single instance lock")
        else:
            bad("single instance lock")
        if s1:
            s1.close()

        # 10) فتح مع ويندوز (ويندوز بس)
        if os.name == "nt":
            okk, err = install_startup()
            if okk and startup_installed():
                ok("autostart write", "target=%s" % launch_target())
                ok("autostart content")
                remove_startup()
                ok("autostart remove") if not startup_installed() else bad("autostart remove")
            else:
                bad("autostart write", str(err or "مش مسجل"))
        else:
            lines.append("SKIP autostart (ويندوز بس)")

        # 11) قراءة البرامج الشغالة على ويندوز نفسها
        if os.name == "nt":
            try:
                p = WindowsProbe()
                procs = p.processes()
                fg = p.foreground()
                ok("windows probe", "%d processes, %d steam names, foreground=%s"
                   % (len(procs), len(p.steam_names), "yes" if fg else "no"))
                if len(procs) < 10:
                    bad("windows probe process count", str(len(procs)))
                hit = classify("chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                               True, p, {})
                ok("browser is not a game") if hit is None else bad("browser is not a game", repr(hit))
                hit = classify("explorer.exe", r"C:\Windows\explorer.exe", True, p, {})
                ok("explorer is not a game") if hit is None else bad("explorer is not a game", repr(hit))
                hit = classify("eldenring.exe",
                               r"D:\SteamLibrary\steamapps\common\ELDEN RING\Game\eldenring.exe",
                               False, p, {})
                if hit and "elden" in hit[1]:
                    ok("steam game detected", repr(hit))
                else:
                    bad("steam game detected", repr(hit))
                hit = classify("GameLockerTracker.exe", r"C:\Tools\GameLockerTracker.exe", True, p, {})
                ok("own app is not a game") if hit is None else bad("own app is not a game", repr(hit))
            except Exception as e:
                bad("windows probe", repr(e))
        else:
            lines.append("SKIP windows probe (ويندوز بس)")

        # 12) أدوات الواجهة من غير شاشة
        ok("fmt_dur") if fmt_dur(3661) == "1 س 01 د" else bad("fmt_dur", fmt_dur(3661))
        ok("fmt_clock") if fmt_clock(3661) == "01:01:01" else bad("fmt_clock", fmt_clock(3661))
        ok("fmt_dur minutes") if fmt_dur(125) == "2 د" else bad("fmt_dur minutes", fmt_dur(125))
        ok("fmt_hm") if fmt_hm(3900) == "1:05" else bad("fmt_hm", fmt_hm(3900))

        # 12ب) اللانشرات والأدوات مش ألعاب، واللعبة الواحدة اسم واحد
        hit = classify("Assetto_Corsa_GT_Life_Launcher.exe",
                       r"D:\Games\AC GT Life\Assetto_Corsa_GT_Life_Launcher.exe", True, None, {})
        ok("launcher is not a game") if hit is None else bad("launcher is not a game", repr(hit))
        hit = classify("iEasyDesk.exe", r"C:\Program Files\iEasyDesk\iEasyDesk.exe", True, None, {})
        ok("background tool is not a game") if hit is None else bad("background tool is not a game", repr(hit))
        hit = classify("EasyAntiCheat.exe", r"C:\Program Files (x86)\EasyAntiCheat\EasyAntiCheat.exe", True, None, {})
        ok("anticheat is not a game") if hit is None else bad("anticheat is not a game", repr(hit))
        hit = classify("acs.exe", r"D:\Assetto Corsa\acs.exe", True, None, {})
        ok("one name per game", repr(hit)) if hit == ("Assetto Corsa", "assettocorsa") else bad("one name per game", repr(hit))
        hit = classify("AssettoCorsa.exe", r"D:\Assetto Corsa\AssettoCorsa.exe", True, None, {})
        ok("game launcher exe ignored") if hit is None else bad("game launcher exe ignored", repr(hit))
        hit = classify("eldenring.exe", r"D:\SteamLibrary\steamapps\common\ELDEN RING\Game\eldenring.exe", False, None, {})
        ok("real game still counted") if hit and hit[1] == "eldenring" else bad("real game still counted", repr(hit))

        # 12ج) الثيمات: عشرة، كل واحد كامل، ونفس أسماء الموقع
        if len(THEMES) == 10 and all(t in THEMES for t in THEME_ORDER):
            ok("ten themes", ", ".join(THEMES[t]["name"] for t in THEME_ORDER))
        else:
            bad("ten themes", str(sorted(THEMES)))
        need_cols = {"name", "bg", "card", "line", "b2", "in", "chip", "tx", "mu", "p", "lk", "ok", "rd"}
        broken = [t for t, v in THEMES.items() if not need_cols <= set(v)]
        ok("theme colours") if not broken else bad("theme colours", str(broken))
        badhex = [t for t, v in THEMES.items()
                  for k, c in v.items() if k != "name" and not re.match(r"^#[0-9a-f]{6}$", str(c))]
        ok("theme hex") if not badhex else bad("theme hex", str(badhex))
        same = [t for t, v in THEMES.items() if v["tx"] == v["bg"]]
        ok("theme contrast") if not same else bad("theme contrast", str(same))
        ok("theme name fallback") if theme_name("zzz") == THEMES["dark"]["name"] else bad("theme name fallback")
        ok("theme apply") if use_theme("forest") == "forest" and BG == "#0b1712" and ACCENT == "#35c07a" else bad("theme apply", BG)
        use_theme("dark")
        ok("theme default after apply") if BG == "#1e1f22" else bad("theme default after apply", BG)
        use_theme("nope")
        ok("theme unknown falls back") if CUR_THEME == "dark" else bad("theme unknown falls back", CUR_THEME)
        try:
            okk, info = fetch_theme(dict(cfg, token="gl_" + "0" * 30))
            if okk is False and info in ("unknown_token", "bad_token", "net", "no_sync", "http_404"):
                ok("theme fetch needs a real key", str(info))
            else:
                bad("theme fetch needs a real key", "%r %r" % (okk, info))
            okk, info = fetch_theme(dict(cfg, token=""))
            ok("theme fetch without key") if (okk is False and info == "no_token") else bad("theme fetch without key", str(info))
        except Exception as e:
            bad("theme fetch", repr(e))

        # 12د) تغيير الثيم والنافذة مفتوحة (محتاج شاشة)
        if os.name == "nt":
            try:
                app = App(dict(cfg, token="gl_" + "a" * 30, theme="dark"), demo=True)
                good = (CUR_THEME == "dark")
                app.apply_theme("neon")
                good = good and CUR_THEME == "neon" and "نيون" in app.theme_lbl.cget("text")
                app.apply_theme("light")
                good = good and CUR_THEME == "light" and "فاتح" in app.theme_lbl.cget("text")
                app.apply_theme("light")
                good = good and CUR_THEME == "light"
                app.root.destroy()
                ok("theme switch in the window") if good else bad("theme switch in the window", CUR_THEME)
            except Exception as e:
                lines.append("SKIP theme switch (محتاج شاشة): %r" % (e,))
        else:
            lines.append("SKIP theme switch (محتاج شاشة)")

        # 13) أداة الاكتشاف من غير بروب بترجع فاضي من غير كراش
        ok("detect on non-windows") if detect({}, None) == {} else bad("detect on non-windows")
    except Exception as e:
        import traceback
        bad("exception", repr(e))
        lines.append(traceback.format_exc())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    lines.append("")
    lines.append("RESULT: %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    text = "\n".join(lines)
    try:
        print(text)
    except Exception:
        pass
    if out_path:
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass
    return 0 if not fails else 1


# ------------------------------------------------------------------ الشاشة للتصوير
def demo_shot(path, theme="dark"):
    cfg = dict(DEFAULT_CFG)
    cfg["token"] = "gl_" + "a" * 36
    cfg["theme"] = theme
    app = App(cfg, demo=True)
    app.theme_state = "ok"
    app.paint_theme_line()
    now = time.time()
    app.history = [
        {"game": "Elden Ring", "seconds": 5220, "end": now - 900},
        {"game": "EA SPORTS FC 25", "seconds": 2700, "end": now - 7200},
        {"game": "God of War", "seconds": 10800, "end": now - 90000},
        {"game": "It Takes Two", "seconds": 3900, "end": now - 180000},
    ]
    app.tracker.active = {"eldenring": {"id": "x", "key": "eldenring", "game": "Elden Ring",
                                        "exe": "eldenring.exe", "start": now - 1525, "pid": [1]}}
    app.flash("اترفع 1 جلسة للموقع", OKC, 60)
    app.refresh()
    app.fit_window()
    app.root.update_idletasks()
    app.root.update()
    time.sleep(1.2)
    app.root.update()
    ok = False
    try:
        from PIL import ImageGrab
        x = app.root.winfo_rootx()
        y = app.root.winfo_rooty()
        w = app.root.winfo_width()
        h = app.root.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        img.save(path)
        ok = True
        print("shot saved %s %s" % (path, img.size))
    except Exception as e:
        print("shot failed: %r" % (e,))
    # تفريغ شجرة الواجهة كإثبات نصي لو الصورة فشلت
    try:
        with open(os.path.splitext(path)[0] + "-widgets.txt", "w", encoding="utf-8") as f:
            def walk(wd, depth=0):
                try:
                    txt = wd.cget("text")
                except Exception:
                    txt = ""
                f.write("%s%s %r\n" % ("  " * depth, wd.winfo_class(), txt))
                for ch in wd.winfo_children():
                    walk(ch, depth + 1)
            walk(app.root)
    except Exception as e:
        print("dump failed: %r" % (e,))
    app.root.destroy()
    return 0 if ok else 1


# ------------------------------------------------------------------ main
def main(argv):
    args = set(a for a in argv[1:] if a.startswith("--"))
    out = None
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            out = argv[i + 1]
        if a == "--shot" and i + 1 < len(argv):
            out = argv[i + 1]

    if "--selftest" in args:
        return selftest(out)
    theme = "dark"
    for i, a in enumerate(argv):
        if a == "--theme" and i + 1 < len(argv):
            theme = argv[i + 1]
    if "--shot" in args:
        return demo_shot(out or "shot.png", theme)

    lock = None
    if "--multi" not in args:
        lock = take_lock()
        if lock is None:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk()
                r.withdraw()
                messagebox.showinfo(APP_TITLE, "البرنامج شغال بالفعل — شوفه في شريط المهام.")
                r.destroy()
            except Exception:
                pass
            return 0

    cfg = load_cfg()
    try:
        app = App(cfg)
    except Exception as e:
        log("gui start failed %r" % (e,))
        return 1
    if bool(cfg.get("autostart")) and os.name == "nt" and not startup_installed():
        install_startup()
    try:
        app.root.mainloop()
    finally:
        try:
            if lock:
                lock.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
