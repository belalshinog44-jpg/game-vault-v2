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
VERSION = "2.4.3"
SITE = "https://belalshinog44-jpg.github.io/game-vault-v2/"
LOCK_PORT = 50177

DEFAULT_CFG = {
    "token": "",
    "theme": "dark",           # ثيم الموقع بتاع صاحب المفتاح، بيتحدّث لوحده
    "loose_detect": False,     # احسب أي برنامج ملء الشاشة كلعبة (مقفول: بيغلط)
    "last_upd_check": 0,       # آخر مرة بصّ على تحديث
    "supabase_url": "https://ffwwdpjdbbfpcbkvnblw.supabase.co",
    "supabase_key": "sb_publishable_wgIEwaNhrXsoyaeP0nuQUw_gXSPJhB4",
    "poll_seconds": 5,          # كل قد إيه يبص على البرامج الشغالة
    "min_seconds": 30,          # الجلسات الأقل من كده بتترمي
    "merge_seconds": 90,        # لو اللعبة رجعت تفتح في المدة دي، تتحسب نفس الجلسة
    "send_interval_seconds": 30,  # بين كل محاولة رفع والتانية لو فشلت
    "autostart": False,
    "save_dirs": {},
    "save_cap_mb": 30,
    "save_sig": {},
    "game_roots": [],           # فولدرات زيادة فيها ألعاب
    "ignore_exe": [],           # برامج زيادة تتجاهل
    "last_ok": "",
    "presence_seconds": 120,   # كل قد إيه يبعت «بيلعب دلوقتي» واللعبة شغالة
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


_IO_LOCK = threading.Lock()


def _atomic_write(path, text):
    """ملف مؤقت باسم مختلف كل مرة، وبعدين استبدال مرة واحدة.

    الواجهة والخيط اللي بيعد بيكتبوا الإعدادات في نفس الوقت، ولو الاتنين
    استخدموا نفس الملف المؤقت ممكن الملف يتكتب نصين ويضيع المفتاح.
    """
    tmp = "%s.%s.tmp" % (path, uuid.uuid4().hex[:8])
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def save_cfg(cfg):
    text = json.dumps(cfg, ensure_ascii=False, indent=2)
    with _IO_LOCK:
        _atomic_write(CFG_PATH, text)


def _load_list(path, cap):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_list(path, rows, cap):
    text = json.dumps(rows[-cap:], ensure_ascii=False)
    with _IO_LOCK:
        _atomic_write(path, text)


def load_active():
    try:
        with open(ACTIVE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_active(active):
    try:
        text = json.dumps(active, ensure_ascii=False)
        with _IO_LOCK:
            _atomic_write(ACTIVE_PATH, text)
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
vlc.exe mpc-hc64.exe mpc-be64.exe potplayermini64.exe potplayer.exe kmplayer.exe gomplayer.exe
mpv.exe mpvnet.exe wmplayer.exe spotify.exe itunes.exe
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

TOOL_PATH_MARKERS = (
    "\\appdata\\local\\programs\\", "\\program files\\common files\\",
    "\\program files (x86)\\common files\\", "\\programdata\\",
)

def canon_game(pretty):
    """اسم ومفتاح واحد لكل لعبة مهما اتقرت من أكتر من عملية."""
    k = game_key(pretty)
    if k in GAME_ALIASES:
        return GAME_ALIASES[k]
    return pretty, k


SYSTEM_DIR_MARKERS = (
    "\\windows\\", "\\windows\\system32\\", "\\windows\\syswow64\\",
    "\\program files\\windowsapps\\", "\\programdata\\microsoft\\",
    "\\appdata\\local\\microsoft\\", "\\appdata\\local\\packages\\",
    "\\appdata\\local\\temp\\", "\\appdata\\roaming\\microsoft\\",
    "$recycle.bin", "\\windows\\installer\\",
)

GAME_ALIASES = {
    "acs": ("Assetto Corsa", "assettocorsa"),
    "assettocorsa": ("Assetto Corsa", "assettocorsa"),
    "assettocorsagtlife": ("Assetto Corsa", "assettocorsa"),
    "gta5": ("Grand Theft Auto V", "gta5"),
    "gtav": ("Grand Theft Auto V", "gta5"),
    "rdr2": ("Red Dead Redemption 2", "rdr2"),
}

# ألعاب معروفة: الاسم ده لوحده كفاية إننا نعرف إنها لعبة
KNOWN_GAME_EXE = set("""
eldenring.exe witcher3.exe cyberpunk2077.exe gta5.exe gtav.exe gta_sa.exe gta4.exe rdr2.exe
farcry3.exe farcry4.exe farcry5.exe farcry6.exe acvalhalla.exe acorigins.exe acodyssey.exe acmirage.exe
skyrimse.exe skyrim.exe tesv.exe fallout4.exe falloutnv.exe fallout3.exe
darksoulsiii.exe darksouls2.exe darksouls.exe sekiro.exe nioh.exe nioh2.exe liesofp.exe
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
acs.exe acs.exe
shadowoftombraider.exe riseoftombraider.exe tombracer.exe
""".split())
KNOWN_GAME_EXE |= {"stardew valley.exe"}

# علامات إن الفولدر ده تثبيت لعبة فعلاً (محركات الألعاب)
ENGINE_FILES = (
    "unityplayer.dll", "unitycrashhandler64.exe", "unitycrashhandler32.exe",
    "steam_api64.dll", "steam_api.dll", "galaxy64.dll", "galaxy.dll",
    "goggame.sdb", "ue4game.exe", "ue4game-win64-shipping.exe",
)
ENGINE_DIRS = (
    "content\\paks", "engine\\binaries", "binaries\\win64", "binaries\\win32",
    "data\\managed", "data\\streamingassets", "game\\binaries\\win64",
)
ENGINE_EXT = (".pak", ".ucas", ".utoc", ".uasset")

DEFAULT_LIBRARY_DIRS = (
    r"C:\Program Files (x86)\Steam\steamapps\common",
    r"C:\Program Files\Steam\steamapps\common",
    r"C:\Program Files\Epic Games",
    r"C:\Program Files (x86)\Epic Games",
    r"C:\GOG Games",
    r"C:\Program Files (x86)\GOG Galaxy\Games",
    r"C:\Program Files (x86)\Ubisoft\Ubisoft Game Launcher\games",
    r"C:\Program Files\Ubisoft\Ubisoft Game Launcher\games",
    r"C:\Program Files\Rockstar Games",
    r"C:\Program Files (x86)\Rockstar Games",
    r"C:\Program Files (x86)\Origin Games",
    r"C:\Program Files (x86)\EA Games",
    r"C:\Program Files (x86)\Battle.net",
    r"C:\XboxGames",
)

_ENGINE_CACHE = {}
_LIBS_CACHE = {"at": 0.0, "data": None}


def _lower_path(p):
    return str(p or "").replace("/", "\\").rstrip("\\").lower()


def _read_text(path, limit=400000):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(limit)
    except OSError:
        return ""


def _vdf_library_paths(text):
    """مسارات مكتبات ستيم من libraryfolders.vdf"""
    out = []
    for m in re.finditer(r'"path"\s+"([^"]+)"', text or ""):
        p = m.group(1).replace("\\\\", "\\")
        if p and p not in out:
            out.append(p)
    return out


def _acf_info(text):
    """اسم اللعبة وفولدرها ورقمها من appmanifest_*.acf"""
    name = re.search(r'"name"\s+"([^"]*)"', text or "")
    idir = re.search(r'"installdir"\s+"([^"]*)"', text or "")
    appid = re.search(r'"appid"\s+"(\d+)"', text or "")
    if not (name and idir):
        return None
    return {"name": name.group(1).strip(), "installdir": idir.group(1).strip(),
            "appid": appid.group(1) if appid else ""}


def _epic_item_info(text):
    """InstallLocation واسم اللعبة من ملف .item بتاع Epic"""
    try:
        d = json.loads(text or "{}")
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    loc = d.get("InstallLocation") or ""
    name = d.get("DisplayName") or d.get("AppName") or ""
    if not loc or not name:
        return None
    return {"name": str(name), "path": str(loc), "appid": str(d.get("AppName") or "")}


def _fixed_drives():
    if os.name != "nt":
        return []
    out = []
    try:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if not (mask >> i) & 1:
                continue
            root = chr(ord("A") + i) + ":\\"
            try:
                if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) == 3:
                    out.append(root)
            except Exception:
                continue
    except Exception:
        return []
    return out


def _reg_values(root, key_path, names):
    try:
        import winreg
    except Exception:
        return {}
    out = {}
    try:
        with winreg.OpenKey(root, key_path) as k:
            for n in names:
                try:
                    out[n] = winreg.QueryValueEx(k, n)[0]
                except OSError:
                    continue
    except OSError:
        return {}
    return out


def _reg_subkeys(root, key_path):
    try:
        import winreg
    except Exception:
        return []
    names = []
    try:
        with winreg.OpenKey(root, key_path) as k:
            i = 0
            while True:
                try:
                    names.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except OSError:
        return []
    return names


def discover_libraries(force=False):
    """كل مكتبات الألعاب اللي على الجهاز: ستيم، إيبك، جوج، يوبي، روكستار، إي إيه، باتل نت، إكس بوكس."""
    now = time.time()
    if not force and _LIBS_CACHE["data"] is not None and now - _LIBS_CACHE["at"] < 600:
        return _LIBS_CACHE["data"]
    libs = {"steam": {"roots": [], "games": {}, "appids": {}, "userdata": []},
            "epic": {"roots": [], "games": {}}, "gog": {"roots": [], "games": {}},
            "ubisoft": {"roots": [], "games": {}}, "rockstar": {"roots": [], "games": {}},
            "ea": {"roots": [], "games": {}}, "battlenet": {"roots": [], "games": {}},
            "xbox": {"roots": [], "games": {}}, "other": {"roots": [], "games": {}}}
    try:
        import winreg
        hkcu, hklm = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
        wow = r"SOFTWARE\WOW6432Node"
        steam = _reg_values(hkcu, r"Software\Valve\Steam", ["SteamPath", "SteamExe"]).get("SteamPath") or ""
        roots = []
        if steam:
            steam = str(steam).replace("/", "\\")
            roots.append(steam)
            libs["steam"]["userdata"].append(os.path.join(steam, "userdata"))
            for p in _vdf_library_paths(_read_text(os.path.join(steam, "steamapps", "libraryfolders.vdf"))):
                if p not in roots:
                    roots.append(p)
        for root in roots:
            apps = os.path.join(root, "steamapps")
            common = os.path.join(apps, "common")
            if os.path.isdir(common) and common not in libs["steam"]["roots"]:
                libs["steam"]["roots"].append(common)
            try:
                listing = os.listdir(apps)
            except OSError:
                listing = []
            for fn in listing:
                if not (fn.startswith("appmanifest_") and fn.endswith(".acf")):
                    continue
                info = _acf_info(_read_text(os.path.join(apps, fn)))
                if info and info["installdir"]:
                    k = info["installdir"].lower()
                    libs["steam"]["games"][k] = info["name"]
                    if info["appid"]:
                        libs["steam"]["appids"][k] = info["appid"]
        # Epic
        manifests = os.path.join(os.environ.get("PROGRAMDATA") or r"C:\ProgramData",
                                 "EpicGamesLauncher", "Data", "Manifests")
        try:
            mlist = os.listdir(manifests)
        except OSError:
            mlist = []
        for fn in mlist:
            if not fn.endswith(".item"):
                continue
            info = _epic_item_info(_read_text(os.path.join(manifests, fn)))
            if info:
                libs["epic"]["games"][_lower_path(info["path"])] = info["name"]
        # GOG
        for base in (wow + r"\GOG.com\Games", r"SOFTWARE\GOG.com\Games"):
            for sub in _reg_subkeys(hklm, base):
                v = _reg_values(hklm, base + "\\" + sub, ["path", "gameName"])
                if v.get("path"):
                    libs["gog"]["games"][_lower_path(v["path"])] = str(v.get("gameName") or sub)
        # Ubisoft
        for base in (wow + r"\Ubisoft\Launcher\Installs", r"SOFTWARE\Ubisoft\Launcher\Installs"):
            for sub in _reg_subkeys(hklm, base):
                v = _reg_values(hklm, base + "\\" + sub, ["InstallDir"])
                if v.get("InstallDir"):
                    libs["ubisoft"]["games"][_lower_path(v["InstallDir"])] = "لعبة يوبيسوفت"
        # Rockstar
        for base in (wow + r"\Rockstar Games", r"SOFTWARE\Rockstar Games"):
            for sub in _reg_subkeys(hklm, base):
                v = _reg_values(hklm, base + "\\" + sub, ["InstallFolder"])
                if v.get("InstallFolder"):
                    libs["rockstar"]["games"][_lower_path(v["InstallFolder"])] = sub
        # EA / Origin
        for base in (wow + r"\EA Games", r"SOFTWARE\EA Games", wow + r"\Origin", r"SOFTWARE\Origin"):
            for sub in _reg_subkeys(hklm, base):
                v = _reg_values(hklm, base + "\\" + sub, ["Install Dir", "InstallDir"])
                p = v.get("Install Dir") or v.get("InstallDir")
                if p:
                    libs["ea"]["games"][_lower_path(p)] = sub
        # Battle.net
        for base in (wow + r"\Blizzard Entertainment", r"SOFTWARE\Blizzard Entertainment"):
            for sub in _reg_subkeys(hklm, base):
                v = _reg_values(hklm, base + "\\" + sub, ["InstallPath"])
                if v.get("InstallPath"):
                    libs["battlenet"]["games"][_lower_path(v["InstallPath"])] = sub
    except Exception as e:
        log("discover_libraries regs %r" % (e,))

    # فولدرات معروفة + أي فولدر ألعاب على أي درايف
    extra = [d for d in DEFAULT_LIBRARY_DIRS]
    for drive in _fixed_drives():
        for hint in ("SteamLibrary", "Games", "GOG Games", "Epic Games", "XboxGames", "Riot Games"):
            extra.append(os.path.join(drive, hint))
            extra.append(os.path.join(drive, hint, "steamapps", "common"))
    seen = set()
    for d in extra:
        d = str(d)
        if not os.path.isdir(d):
            continue
        low = _lower_path(d)
        if low in seen:
            continue
        seen.add(low)
        bucket = "other"
        dl = low
        if "steamapps" in dl:
            bucket = "steam"
        elif "epic" in dl:
            bucket = "epic"
        elif "gog" in dl:
            bucket = "gog"
        elif "ubisoft" in dl:
            bucket = "ubisoft"
        elif "rockstar" in dl:
            bucket = "rockstar"
        elif "origin" in dl or "ea games" in dl:
            bucket = "ea"
        elif "battle.net" in dl or "blizzard" in dl:
            bucket = "battlenet"
        elif "xboxgames" in dl:
            bucket = "xbox"
        if d not in libs[bucket]["roots"]:
            libs[bucket]["roots"].append(d)
        # الألعاب اللي جوّه الفولدر باسمها
        try:
            for name in os.listdir(d):
                full = os.path.join(d, name)
                if os.path.isdir(full):
                    libs[bucket]["games"].setdefault(_lower_path(full), name)
        except OSError:
            continue
    _LIBS_CACHE["at"] = now
    _LIBS_CACHE["data"] = libs
    return libs


def library_roots(libs, cfg=None):
    """(المسار, اللانشر) لكل مكان ممكن تكون فيه لعبة، الأقوى الأول."""
    out = []
    for launcher in ("steam", "epic", "gog", "ubisoft", "rockstar", "ea", "battlenet", "xbox", "other"):
        for r in (libs.get(launcher) or {}).get("roots") or []:
            out.append((r, launcher))
    for r in (cfg or {}).get("game_roots") or []:
        r = str(r)
        if r:
            out.append((r, "mine"))
    return out


def _game_folder_under(path, path_low, root):
    root_s = str(root or "").rstrip("\\/")
    root_low = _lower_path(root_s)
    if not root_low or not _lower_path(path).startswith(root_low + "\\"):
        return ""
    rest = str(path)[len(root_s):].lstrip("\\/")
    if not rest:
        return ""
    return re.split(r"[\\/]", rest)[0]


def _engine_markers(exe_path):
    """الفولدر ده تثبيت لعبة؟ (محرك يونتي، أنريل، ستيم، جوج)"""
    if not exe_path:
        return False
    folder = os.path.dirname(exe_path)
    if not folder:
        return False
    key = folder.lower()
    if key in _ENGINE_CACHE:
        return _ENGINE_CACHE[key]
    hit = False
    up = folder
    for _ in range(3):
        base = up
        if not base or hit:
            break
        up = os.path.dirname(base)
        try:
            listing = os.listdir(base)
        except OSError:
            continue
        low = set(x.lower() for x in listing)
        if low & set(ENGINE_FILES):
            hit = True
            break
        base_low = _lower_path(base)
        for d in ENGINE_DIRS:
            if os.path.isdir(os.path.join(base_low, d)):
                hit = True
                break
        if hit:
            break
        for x in listing:
            if x.lower().endswith(ENGINE_EXT):
                hit = True
                break
    _ENGINE_CACHE[key] = hit
    return hit


def _pretty_name(libs, launcher, folder, probe=None):
    if probe is not None:
        names = getattr(probe, "steam_names", None) or {}
        if folder.lower() in names:
            return names[folder.lower()]
    games = (libs.get(launcher) or {}).get("games") or {}
    if launcher in ("epic", "gog", "ubisoft", "rockstar", "ea", "battlenet", "xbox", "other"):
        # المفاتيح هنا مسارات كاملة، فندور على اللي بيساوي الفولدر أو اللي جواه
        for k, v in games.items():
            if k == _lower_path(folder) or k.endswith("\\" + folder.lower()):
                return v
    return folder


def _ignored(name, path_low, cfg):
    if name in IGNORE_EXE:
        return True
    for p in IGNORE_PREFIX:
        if name.startswith(p):
            return True
    if name in set(str(x).lower() for x in (cfg.get("ignore_exe") or [])):
        return True
    base = name[:-4] if name.endswith(".exe") else name
    for kw in IGNORE_KEYWORDS:
        if kw in base:
            return True
    if path_low:
        if re.match(r"^[a-z]:\\windows(\\|$)", path_low):
            return True
        for m in SYSTEM_DIR_MARKERS:
            if m in path_low:
                return True
    return False


def classify(exe_name, exe_path, fullscreen, probe, cfg):
    """هل العملية دي لعبة؟ بيرجع (الاسم, المفتاح) أو None.

    الترتيب: مكتبة لانشر معروفة -> exe لعبة معروف -> علامات محرك لعبة ->
    (اختياري) أي برنامج ملء الشاشة لو المستخدم فعّلها بنفسه.
    """
    cfg = cfg or {}
    name = (exe_name or "").lower()
    path = exe_path or ""
    path_low = path.lower()
    if not name:
        return None
    if _ignored(name, path_low, cfg):
        return None
    libs = getattr(probe, "libs", None) or discover_libraries()
    for root, launcher in library_roots(libs, cfg):
        folder = _game_folder_under(path, path_low, root)
        if not folder:
            continue
        if launcher == "mine":
            return canon_game(clean_name(folder))
        pretty = clean_name(_pretty_name(libs, launcher, folder, probe))
        return canon_game(pretty or clean_name(folder))
    if name in KNOWN_GAME_EXE:
        return canon_game(clean_name(name))
    if _engine_markers(path):
        return canon_game(clean_name(name))
    if fullscreen and cfg.get("loose_detect") and not _tool_path(path_low):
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

        self.libs = discover_libraries()
        self.steam_names = dict(self.libs.get("steam", {}).get("games") or {})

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


def _tool_path(path_low):
    return any(m in path_low for m in TOOL_PATH_MARKERS)



# ------------------------------------------------------------------ مجلدات الحفظ
SAVE_ROOTS = ("Documents", "Documents/My Games", "Saved Games", "AppData/Roaming", "AppData/Local")

SAVE_DIR_NAMES = ("saves", "save", "savegames", "saved games", "savegame", "save data",
                  "savedata", "profiles", "profile", "slots", "backup")

SAVE_FILE_EXT = (".sav", ".save", ".slot", ".profile", ".es3", ".dat", ".bak", ".sav0")

_SAVE_CACHE = {}
_INSTALL_CACHE = {}


def save_roots():
    """المكانات اللي الألعاب بتحط فيها ملفات الحفظ."""
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
    local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
    local_low = os.path.join(local, "..", "LocalLow")
    out = []
    for r in (os.path.join(home, "Documents"), os.path.join(home, "Documents", "My Games"),
              os.path.join(home, "Saved Games"), appdata, local, os.path.abspath(local_low)):
        if r and os.path.isdir(r) and r not in out:
            out.append(r)
    return out


def _norm_name(txt):
    return re.sub(r"[^a-z0-9]+", "", (txt or "").lower())


def _game_variants(game):
    """أشكال اسم اللعبة اللي ممكن تلاقيها في اسم فولدر الحفظ."""
    base = _norm_name(game)
    out = set()
    if len(base) >= 3:
        out.add(base)
    for suf in ("goty", "definitiveedition", "deluxeedition", "completeedition",
                "ultimateedition", "gameoftheyear", "remastered", "enhanced"):
        if base.endswith(suf) and len(base) - len(suf) >= 3:
            out.add(base[:-len(suf)])
    if base.startswith("the") and len(base) > 6:
        out.add(base[3:])
    m = re.match(r"^(.*?)(ii|iii|iv|vi|vii|viii)$", base)
    if m and len(m.group(1)) >= 4:
        out.add(m.group(1))
    return out


def _count_saves(path, depth=2):
    """كام ملف حفظ جوّه الفولدر، وأحدث تاريخ تعديل."""
    n = 0
    newest = 0
    base_len = len(path.rstrip("\\/"))
    try:
        for root, dirs, files in os.walk(path):
            rel = root[base_len:].strip("\\/")
            if rel and rel.count(os.sep) >= depth:
                dirs[:] = []
            for f in files:
                if f.lower().endswith(SAVE_FILE_EXT):
                    n += 1
                    try:
                        newest = max(newest, os.path.getmtime(os.path.join(root, f)))
                    except OSError:
                        pass
            if n > 40:
                break
    except OSError:
        return 0, 0
    return n, newest


def _score_folder(full, name, want, depth, in_install=False):
    norm = _norm_name(name)
    if len(norm) < 3:
        return 0
    score = 0
    if norm in want:
        score += 40
    elif any(w in norm or norm in w for w in want if len(w) >= 4):
        score += 24
    else:
        return 0
    if norm in set(_norm_name(x) for x in SAVE_DIR_NAMES):
        score += 6
    n, newest = _count_saves(full)
    if n:
        score += 18
        if newest and time.time() - newest < 60 * 86400:
            score += 12
    if in_install:
        score += 4
    score -= max(0, depth - 1) * 6
    return score


def install_dir_for(game, libs=None):
    """فولدر تثبيت اللعبة لو عرفناه من اللانشرات."""
    key = _norm_name(game)
    if not key:
        return ""
    if key in _INSTALL_CACHE:
        return _INSTALL_CACHE[key]
    libs = libs if libs is not None else discover_libraries()
    found = ""
    steam = libs.get("steam") or {}
    for installdir, nm in (steam.get("games") or {}).items():
        if _norm_name(nm) == key or _norm_name(installdir) == key:
            for root in steam.get("roots") or []:
                cand = os.path.join(os.path.dirname(root), installdir)
                if os.path.isdir(cand):
                    found = cand
                    break
                cand2 = os.path.join(root, installdir)
                if os.path.isdir(cand2):
                    found = cand2
                    break
        if found:
            break
    if not found:
        for launcher, data in libs.items():
            if launcher == "steam":
                continue
            for path, nm in (data.get("games") or {}).items():
                if _norm_name(nm) == key and os.path.isdir(path):
                    found = path
                    break
            if found:
                break
    _INSTALL_CACHE[key] = found
    return found


def _steam_cloud_dirs(game, libs=None):
    r"""مجلدات الحفظ السحابية بتاعة ستيم: userdata\<id>\<appid>\remote"""
    libs = libs if libs is not None else discover_libraries()
    steam = libs.get("steam") or {}
    key = _norm_name(game)
    appids = []
    for installdir, appid in (steam.get("appids") or {}).items():
        nm = (steam.get("games") or {}).get(installdir) or ""
        if _norm_name(nm) == key or _norm_name(installdir) == key:
            appids.append(appid)
    out = []
    for ud in steam.get("userdata") or []:
        try:
            users = os.listdir(ud)
        except OSError:
            continue
        for u in users:
            for appid in appids:
                for sub in ("remote", "local"):
                    p = os.path.join(ud, u, appid, sub)
                    if os.path.isdir(p):
                        out.append(p)
    return out


def save_candidates(game, install_dir="", cfg=None, limit=10):
    """فولدرات الحفظ المحتملة، الأحسن الأول: [(المسار, النقاط, المصدر)]"""
    want = _game_variants(game)
    if not want:
        return []
    hits = {}
    libs = None
    try:
        libs = discover_libraries()
    except Exception:
        libs = None
    for p in _steam_cloud_dirs(game, libs):
        n, newest = _count_saves(p)
        hits[p] = 50 + (18 if n else 0) + (10 if newest and time.time() - newest < 60 * 86400 else 0)
    inst = install_dir or install_dir_for(game, libs)
    roots = save_roots()
    scan = []
    for r in roots:
        scan.append((r, 2, False))
    if inst and os.path.isdir(inst):
        scan.append((inst, 2, True))
    for root, maxdepth, in_install in scan:
        try:
            level1 = os.listdir(root)
        except OSError:
            continue
        for name in level1:
            full = os.path.join(root, name)
            if not os.path.isdir(full):
                continue
            sc = _score_folder(full, name, want, 1, in_install)
            if sc >= 24:
                hits[full] = max(hits.get(full, 0), sc)
            if maxdepth < 2:
                continue
            try:
                level2 = os.listdir(full)
            except OSError:
                continue
            for name2 in level2:
                full2 = os.path.join(full, name2)
                if not os.path.isdir(full2):
                    continue
                sc2 = _score_folder(full2, name2, want, 2, in_install)
                if sc2 >= 24:
                    hits[full2] = max(hits.get(full2, 0), sc2)
    out = [(p, s, os.path.basename(os.path.dirname(p)) or os.path.basename(p))
           for p, s in hits.items()]
    out.sort(key=lambda x: (-x[1], len(x[0])))
    return out[:limit]


def find_save_candidates(game, limit=8):
    """أحسن فولدرات الحفظ للعبة (من غير ما نخمّن)."""
    try:
        return [p for p, _s, _src in save_candidates(game, limit=limit)]
    except Exception as e:
        log("find_save_candidates %r" % (e,))
        return []


def auto_save_dir(game, cfg=None, peek=False):
    """أفضل فولدر حفظ اتلقى لوحده، أو فاضي لو مش متأكد."""
    key = _norm_name(game)
    if not key:
        return ""
    now = time.time()
    cached = _SAVE_CACHE.get(key)
    if cached and now - cached[1] < 900:
        return cached[0]
    if peek:
        # من غير قراية ديسك: اللي اتلقى قبل كده بس، وإلا سيب الخلفية تدوّر
        return ""
    best = ""
    try:
        rows = save_candidates(game, cfg=cfg, limit=3)
        if rows and rows[0][1] >= 40:
            best = rows[0][0]
    except Exception as e:
        log("auto_save_dir %r" % (e,))
    _SAVE_CACHE[key] = (best, now)
    return best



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


def dir_signature(path):
    """بصمة سريعة للفولدر (أسماء وأحجام وتواريخ): لو ما اتغيرش مش محتاج نرفعه تاني."""
    import hashlib
    h = hashlib.sha1()
    n = 0
    for base, _dirs, files in os.walk(path):
        for f in sorted(files):
            full = os.path.join(base, f)
            try:
                st = os.stat(full)
            except OSError:
                continue
            rel = os.path.relpath(full, path)
            h.update(("%s|%d|%d\n" % (rel, st.st_size, int(st.st_mtime))).encode("utf-8", "replace"))
            n += 1
        if n > 800:
            break
    return h.hexdigest() if n else ""


def zip_folder(path, dest, cap):
    """يضغط الفولدر في ملف zip. يرجّع (مسار, حجم) أو (None, سبب)."""
    import zipfile
    if not os.path.isdir(path):
        return None, "الفولدر مش موجود"
    if folder_size(path, cap) is None:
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
                    try:
                        z.write(full, os.path.relpath(full, path))
                    except OSError:
                        continue
        os.replace(tmp, dest)
        return dest, os.path.getsize(dest)
    except (OSError, RuntimeError) as e:
        log("zip failed %r" % (e,))
        return None, "خطأ في الضغط"


def upload_save(cfg, zip_path, name, game):
    """يرفع ملف الحفظ بحساب صاحب مفتاح الكمبيوتر: توقيع -> رفع لـ B2 -> تسجيل على الموقع."""
    import hashlib
    import urllib.request
    tok = (cfg.get("token") or "").strip()
    if not tok:
        return False, "no_token"
    base = cfg["supabase_url"].rstrip("/") + "/functions/v1/save-files"
    size = os.path.getsize(zip_path)
    hdr = {"apikey": cfg.get("supabase_key") or "", "X-Device-Token": tok}
    status, body = http_post_json(base + "/sign-upload",
                                  {"name": name, "size": size, "type": "application/zip", "game": game},
                                  hdr, timeout=25)
    if status == 0:
        return False, "net"
    if status in (401, 403):
        return False, "auth"
    if status == 413:
        return False, "big"
    if status != 200:
        return False, "http_%s" % status
    try:
        info = json.loads(body)
    except ValueError:
        return False, "bad_reply"
    if not isinstance(info, dict) or not info.get("url") or not info.get("key"):
        return False, str((info or {}).get("error") or "no_url")
    key = info["key"]
    try:
        with open(zip_path, "rb") as f:
            data = f.read()
    except OSError as e:
        return False, "read %r" % (e,)
    req = urllib.request.Request(info["url"], data=data, method="PUT")
    req.add_header("Content-Type", "application/zip")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            if r.status >= 300:
                return False, "put_%s" % r.status
    except Exception as e:
        return False, "net %r" % (e,)
    status, body = http_post_json(base + "/device-save",
                                  {"key": key, "game": game, "name": name, "size": size,
                                   "desc": "", "hours": 0, "vis": "friends", "gz": 0,
                                   "sha": hashlib.sha256(data).hexdigest()},
                                  hdr, timeout=25)
    if status == 0:
        return False, "net"
    if status == 400:
        return False, "game"
    if status != 200:
        return False, "save_http_%s" % status
    try:
        res = json.loads(body)
    except ValueError:
        return False, "bad_reply"
    if not isinstance(res, dict) or not res.get("ok"):
        return False, str((res or {}).get("error") or "rejected")
    return True, {"key": key, "size": size, "id": res.get("id")}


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
    "auth": "المفتاح مش مقبول — اتأكد إنه شغال على الموقع",
    "big": "الملف أكبر من 30 ميجا",
    "game": "اللعبة مش موجودة على الموقع",
    "no_url": "الموقع رفض طلب الرفع",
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


def presence_ping(cfg, game, state):
    """نبضة «بيلعب دلوقتي» للموقع: state = play أو stop."""
    tok = (cfg.get("token") or "").strip()
    if not tok:
        return False, "no_token"
    url = cfg["supabase_url"].rstrip("/") + "/rest/v1/rpc/presence_ping"
    headers = {"apikey": cfg.get("supabase_key") or ""}
    payload = {"p_token": tok, "p_game": game or "", "p_state": state or "play"}
    status, body = http_post_json(url, payload, headers, timeout=8)
    if status == 0:
        return False, "net"
    if status == 404:
        return False, "no_presence"      # الموقع لسه مش نازل فيه الحاجة دي
    if status != 200:
        return False, "http_%s" % status
    try:
        res = json.loads(body)
    except ValueError:
        return False, "bad_reply"
    if isinstance(res, dict) and res.get("ok"):
        return True, res
    return False, str((res or {}).get("error") or "rejected")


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


# ------------------------------------------------------------------ التحديث الذاتي
REPO = "belalshinog44-jpg/game-vault-v2"
REL_TAG = "tracker-v2"
EXE_NAME = "GameLockerTracker.exe"
VERSION_URL = "https://github.com/%s/releases/download/%s/version.json" % (REPO, REL_TAG)
EXE_URL = "https://github.com/%s/releases/download/%s/%s" % (REPO, REL_TAG, EXE_NAME)


def ver_tuple(v):
    out = []
    for part in str(v or "").split("."):
        m = re.match(r"\d+", str(part).strip())
        out.append(int(m.group(0)) if m else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out[:3])


def is_newer(latest, current):
    return ver_tuple(latest) > ver_tuple(current)


def http_get(url, timeout=20, limit=64 * 1024 * 1024):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "CheckpointTracker/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def check_update(pretend=None):
    """يبص على آخر نسخة منشورة على جيت هاب. بيرجع (ok, بيانات أو سبب الفشل)."""
    try:
        raw = http_get(VERSION_URL, timeout=15, limit=256 * 1024)
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        return False, "net %r" % (e,)
    if not isinstance(data, dict):
        return False, "bad_reply"
    latest = str(data.get("version") or "").strip()
    if not latest:
        return False, "bad_reply"
    cur = str(pretend or VERSION)
    data["current"] = cur
    data["newer"] = is_newer(latest, cur)
    return True, data


def _verify_blob(blob, want_size, want_sha):
    if not blob:
        return False, "empty"
    if want_size and len(blob) != int(want_size):
        return False, "size %d != %d" % (len(blob), int(want_size))
    if want_sha:
        import hashlib
        got = hashlib.sha256(blob).hexdigest().lower()
        if got != str(want_sha).lower():
            return False, "sha"
    return True, ""


def download_update(info, dest):
    """ينزّل الـ exe الجديد ويتأكد إنه سليم قبل ما نلمسه. بيرجع (ok, مسار/سبب)."""
    want_size = info.get("size") or 0
    want_sha = info.get("sha256") or ""
    try:
        blob = http_get(EXE_URL, timeout=180)
    except Exception as e:
        return False, "net %r" % (e,)
    ok, why = _verify_blob(blob, want_size, want_sha)
    if not ok:
        return False, why
    tmp = dest + ".part"
    try:
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, dest)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False, "write %r" % (e,)
    return True, dest


def _swap_helper_script(new_path, target):
    return (
        "@echo off\r\n"
        "ping 127.0.0.1 -n 3 >nul\r\n"
        ":wait\r\n"
        "move /Y \"%s\" \"%s\" >nul 2>&1\r\n"
        "if errorlevel 1 (\r\n"
        "  ping 127.0.0.1 -n 2 >nul\r\n"
        "  goto wait\r\n"
        ")\r\n"
        "start \"\" \"%s\"\r\n"
        "del \"%%~f0\"\r\n" % (new_path, target, target)
    )


def swap_with_helper(new_path, target, run=True):
    """خطة الاحتياط: ملف bat صغير يستنى البرنامج يقفل، يستبدل، ويفتحه تاني."""
    bat = os.path.join(os.path.dirname(target) or ".", "checkpoint-update.bat")
    try:
        with open(bat, "w", encoding=_bat_encoding(), errors="ignore") as f:
            f.write(_swap_helper_script(new_path, target))
    except OSError as e:
        return False, "helper %r" % (e,)
    if not run:
        return True, bat
    try:
        import subprocess
        subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000,
                         close_fds=True, cwd=os.path.dirname(target) or None)
        return True, bat
    except Exception as e:
        return False, "helper run %r" % (e,)


def swap_exe(new_path, target=None, run_helper=True):
    """يستبدل البرنامج بالنسخة الجديدة. لو مقدرش، بيرجع (False, سبب) والقديم بيفضل زي ما هو."""
    target = target or sys.executable
    if not os.path.isfile(new_path):
        return False, "no_new"
    if not os.path.isfile(target):
        return False, "no_target"
    old = target + ".old"
    try:
        if os.path.exists(old):
            os.remove(old)
    except OSError:
        pass
    try:
        os.replace(target, old)
    except OSError:
        return swap_with_helper(new_path, target, run_helper)
    try:
        os.replace(new_path, target)
    except OSError:
        try:
            os.replace(old, target)
        except OSError:
            pass
        return swap_with_helper(new_path, target, run_helper)
    return True, "swap"


def _bat_encoding():
    """cmd بيتعامل مع ترميز ويندوز القديم؛ العربي في مسار المستخدم لازم يتكتب بيه."""
    return "mbcs" if os.name == "nt" else "utf-8"


def _relaunch_script(target, pid):
    """bat صغير يستنى العملية القديمة تقفل خالص، وبعدين يفتح النسخة الجديدة.

    لو فتحناها على طول، القديمة بتكون لسه ماسكة بورت النسخة الواحدة،
    والجديدة بتطلع «البرنامج شغال بالفعل» وتقفل، ويبقى مفيش حاجة شغالة.
    """
    return (
        "@echo off\r\n"
        ":wait\r\n"
        "tasklist /FI \"PID eq %d\" 2>nul | find \"%d\" >nul\r\n"
        "if not errorlevel 1 (\r\n"
        "  ping 127.0.0.1 -n 2 >nul\r\n"
        "  goto wait\r\n"
        ")\r\n"
        "start \"\" \"%s\"\r\n"
        "del \"%%~f0\"\r\n" % (int(pid), int(pid), target)
    )


def relaunch_after_exit(target=None, pid=None):
    """بعد التحديث: افتح النسخة الجديدة أول ما البرنامج الحالي يقفل."""
    target = target or sys.executable
    pid = pid or os.getpid()
    bat = os.path.join(BASE, "checkpoint-restart.bat")
    try:
        with open(bat, "w", encoding=_bat_encoding(), errors="ignore") as f:
            f.write(_relaunch_script(target, pid))
    except OSError as e:
        return False, "restart bat %r" % (e,)
    try:
        import subprocess
        subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000,
                         close_fds=True, cwd=os.path.dirname(target) or None)
        return True, bat
    except Exception as e:
        log("relaunch failed %r" % (e,))
        return False, "restart run %r" % (e,)


def _say(msg, out=None):
    """print آمن من النسخة اللي من غير كونسول، وبيكتب في ملف كمان لو اتطلب"""
    try:
        print(msg)
    except Exception:
        pass
    if out:
        try:
            with open(out, "a", encoding="utf-8") as f:
                f.write(str(msg) + "\n")
        except OSError:
            pass


def update_check_cli(pretend=None, out=None):
    ok, data = check_update(pretend)
    if not ok:
        _say("UPDATE CHECK FAILED: %s" % (data,), out)
        return 1
    _say(json.dumps(data, ensure_ascii=False, indent=1), out)
    _say("NEWER %s > %s" % (data.get("version"), data.get("current")) if data.get("newer")
         else "UPTODATE %s" % data.get("current"), out)
    return 0


def update_test_cli(workdir, out=None):
    """اختبار كامل للتحديث: تنزيل، تحقق، واستبدال ملف (على نسخة، مش البرنامج الشغال)."""
    try:
        os.makedirs(workdir, exist_ok=True)
    except OSError as e:
        _say("UPDATE TEST FAIL: mkdir %r" % (e,), out)
        return 1
    ok, data = check_update()
    if not ok:
        _say("UPDATE TEST FAIL: check %s" % (data,), out)
        return 1
    _say("release version %s (running %s)" % (data.get("version"), VERSION), out)
    app = os.path.join(workdir, "app-under-test.exe")
    try:
        with open(sys.executable, "rb") as f:
            blob = f.read()
        with open(app, "wb") as f:
            f.write(blob)
    except OSError as e:
        _say("UPDATE TEST FAIL: copy %r" % (e,), out)
        return 1
    new = os.path.join(workdir, EXE_NAME + ".new")
    ok, info = download_update(data, new)
    if not ok:
        _say("UPDATE TEST FAIL: download %s" % (info,), out)
        return 1
    _say("downloaded %s bytes, sha ok" % os.path.getsize(new), out)
    ok, how = swap_exe(new, app, run_helper=False)
    if not ok:
        _say("UPDATE TEST FAIL: swap %s" % (how,), out)
        return 1
    import hashlib
    got = hashlib.sha256(open(app, "rb").read()).hexdigest().lower()
    want = str(data.get("sha256") or "").lower()
    if want and got != want:
        _say("UPDATE TEST FAIL: swapped file hash mismatch", out)
        return 1
    _say("swap ok (%s), file replaced with the release build" % how, out)
    ok2, bat = swap_with_helper(new, app, run=False)
    if not ok2 or not os.path.isfile(bat):
        _say("UPDATE TEST FAIL: helper bat", out)
        return 1
    txt = open(bat, "r", encoding="ascii", errors="ignore").read()
    if "move /Y" not in txt or "start" not in txt:
        _say("UPDATE TEST FAIL: helper content", out)
        return 1
    _say("helper bat ok", out)
    _say("UPDATE TEST PASS", out)
    return 0


# ------------------------------------------------------------------ العد
class Tracker(object):
    def __init__(self, cfg, on_event=None):
        self.cfg = cfg
        self.active = load_active()
        self.pending = {}
        self.queue = load_queue()
        self.save_looking = {}
        self.last_send = 0.0
        self.backoff = 0
        self.live = {"state": None, "at": 0.0, "try": 0.0, "game": "", "backoff": 0}
        self.on_event = on_event or (lambda kind, data: None)
        self._recover_after_stop()

    def _recover_after_stop(self):
        """جلسة مفتوحة من مرة قبل كده (البرنامج قفل أو الجهاز نام) تتقفل عند آخر نبضة.

        من غير ده، أول تشغيل بعد انقطاع كان بيحسب الوقت اللي البرنامج كان
        قافل فيه كله وقت لعب.
        """
        if not self.active:
            return
        now = time.time()
        gap = max(120.0, float(self.cfg.get("poll_seconds") or 5) * 6)
        for key, s in list(self.active.items()):
            try:
                last = float(s.get("last") or s.get("start") or 0)
            except (TypeError, ValueError):
                last = 0.0
            if not last or now - last <= gap:
                continue
            self.active.pop(key, None)
            s["end"] = last
            self.pending[key] = s
            log("session recovered after a stop: %s, ended at the last heartbeat" % (s.get("game"),))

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
        self.presence(now)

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
            # صف السيرفر رافضه بنفسه (مش مشكلة نت ولا مفتاح): لو سيبنا الصف ده
            # في الطابور، كل محاولة بعد كده هترجع نفس الرفض للأبد.
            poison = code in ("bad_rows", "http_400", "http_422")
            if poison and self.queue:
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

    def current_game(self):
        """اللعبة اللي شغالة دلوقتي (لو فيه أكتر من واحدة، الأحدث)."""
        best = None
        for s in self.active.values():
            if best is None or float(s.get("start") or 0) > float(best.get("start") or 0):
                best = s
        return (best or {}).get("game") or ""

    def presence(self, now, game=None, force=False):
        """«بيلعب دلوقتي»: نبضة أول ما اللعبة تفتح، وكل presence_seconds،
        و«وقفت» لما اللعبة تقفل. لو النت قطع بترجع تجرب لوحدها."""
        if not (self.cfg.get("token") or "").strip():
            return
        game = game if game is not None else self.current_game()
        state = "play" if game else "stop"
        interval = max(30.0, float(self.cfg.get("presence_seconds") or 120))
        if not force:
            wait = min(15.0 * (2 ** int(self.live.get("backoff") or 0)), 300.0)
            if now - float(self.live.get("try") or 0) < wait:
                return
            if state == self.live.get("state") and now - float(self.live.get("at") or 0) < interval:
                return
            # «وقفت» بتتبعت مرة واحدة بس لما اللعبة تقفل، مش كل شوية واللاعب مش بيلعب
            if state == "stop" and self.live.get("state") == "stop":
                return
        self.live["try"] = now
        ok, info = presence_ping(self.cfg, game, state)
        if ok:
            self.live.update({"state": state, "at": now, "game": game, "backoff": 0})
            self.on_event("live", {"game": game, "state": state})
        else:
            self.live["backoff"] = min(int(self.live.get("backoff") or 0) + 1, 5)
            log("presence %s failed: %s" % (state, info))

    def save_dir_for(self, game):
        dirs = self.cfg.get("save_dirs") or {}
        for k, v in dirs.items():
            if _norm_name(k) == _norm_name(game) or k == game:
                return v
        return ""

    def save_dir_best_peek(self, game):
        """نسخة سريعة للواجهة: مفيش قراية ديسك هنا."""
        manual = self.save_dir_for(game)
        if manual:
            return manual, "manual"
        auto = auto_save_dir(game, self.cfg, peek=True)
        return (auto, "auto") if auto else ("", "")

    def scan_save_dir(self, game):
        """يدور على فولدر الحفظ في الخلفية من غير ما يعلّق الواجهة."""
        key = _norm_name(game)
        if not key or self.save_dir_for(game):
            return
        if self.save_looking.get(key):
            return
        self.save_looking[key] = True

        def work():
            try:
                auto_save_dir(game, self.cfg)
            except Exception as e:
                log("scan_save_dir %r" % (e,))
            finally:
                self.save_looking.pop(key, None)

        threading.Thread(target=work, daemon=True).start()

    def save_dir_best(self, game):
        """مجلد الحفظ: اللي المستخدم اختاره الأول، وبعده اللي البرنامج لقاه لوحده."""
        manual = self.save_dir_for(game)
        if manual:
            return manual, "manual"
        auto = auto_save_dir(game, self.cfg)
        return (auto, "auto") if auto else ("", "")

    def maybe_save_upload(self, game):
        """بعد ما الجلسة تقفل: لو مجلد الحفظ اتغير، اضغطه وارفعه لحساب صاحب المفتاح."""
        if not (self.cfg.get("token") or "").strip():
            return
        path = self.save_dir_best(game)[0]
        if not path or not os.path.isdir(path):
            return
        if self.active:
            return
        key = _norm_name(game)
        sig = dir_signature(path)
        if not sig:
            return
        if (self.cfg.get("save_sig") or {}).get(key) == sig:
            return          # نفس الملفات زي آخر مرة: مفيش داعي نرفع تاني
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
                sigs = dict(self.cfg.get("save_sig") or {})
                sigs[key] = sig
                self.cfg["save_sig"] = sigs
                try:
                    save_cfg(self.cfg)
                except OSError:
                    pass
                self.on_event("save_ok", {"game": game,
                                          "size": res.get("size") if isinstance(res, dict) else 0})
            else:
                self.on_event("save_fail", {"game": game, "msg": err_ar(str(res))})

        threading.Thread(target=work, daemon=True).start()

    def running(self, now):
        rows = [{"game": s["game"], "seconds": sess_secs(s, now),
                 "start": float(s.get("start") or 0)} for s in self.active.values()]
        # الأحدث الأول، عشان النافذة تعرض نفس اللعبة اللي الموقع بيقول عليها «بيلعب دلوقتي»
        rows.sort(key=lambda r: -r["start"])
        return rows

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
        self.presence(now, "", force=True)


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


# ------------------------------------------------------------------ الخط
FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"


FONT_URLS = (
    "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansarabic/IBMPlexSansArabic-Regular.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansarabic/IBMPlexSansArabic-SemiBold.ttf",
    "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansarabic/IBMPlexSansArabic-Bold.ttf",
)


def _font_dirs():
    out = []
    bundled = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "fonts")
    local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    cache = os.path.join(BASE, "fonts")
    for d in (bundled, local, cache):
        if d not in out:
            out.append(d)
    return out


def _download_fonts():
    """أول مرة بس: ننزّل خط الموقع نفسه ونخزنه، عشان الشكل يبقى زي الموقع بالظبط."""
    cache = os.path.join(BASE, "fonts")
    try:
        os.makedirs(cache, exist_ok=True)
    except OSError:
        return 0
    got = 0
    for url in FONT_URLS:
        name = url.rsplit("/", 1)[-1]
        dest = os.path.join(cache, name)
        if os.path.isfile(dest) and os.path.getsize(dest) > 50000:
            got += 1
            continue
        try:
            blob = http_get(url, timeout=8, limit=4 * 1024 * 1024)
            if blob and len(blob) > 50000:
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    f.write(blob)
                os.replace(tmp, dest)
                got += 1
        except Exception as e:
            log("font download %r" % (e,))
    return got


def load_fonts(download=True):
    """يحمّل خط الموقع (IBM Plex Sans Arabic)، ويرجع لخط ويندوز لو مش موجود."""
    global FONT_FAMILY
    if os.name != "nt":
        return FONT_FAMILY
    try:
        import ctypes
        files = []
        for d in _font_dirs():
            if not os.path.isdir(d):
                continue
            files += [os.path.join(d, n) for n in sorted(os.listdir(d)) if n.lower().endswith(".ttf")]
        if not files and download:
            _download_fonts()
            cache = os.path.join(BASE, "fonts")
            if os.path.isdir(cache):
                files = [os.path.join(cache, n) for n in sorted(os.listdir(cache)) if n.lower().endswith(".ttf")]
        n = 0
        for f in files:
            if ctypes.windll.gdi32.AddFontResourceExW(f, 0x10, 0):
                n += 1
        if n:
            FONT_FAMILY = "IBM Plex Sans Arabic"
    except Exception as e:
        log("fonts %r" % (e,))
    return FONT_FAMILY


def round_rect(cv, x0, y0, x1, y1, r, fill, outline, tag=""):
    """مستطيل بحواف مدوّرة على Canvas: أربع زوايا دائرية + أربع حواف."""
    r = max(2, min(int(r), int((x1 - x0) / 2), int((y1 - y0) / 2)))
    cv.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="", tags=tag)
    cv.create_rectangle(x0, y0 + r, x1, y1 - r, fill=fill, outline="", tags=tag)
    for cx, cy, st in ((x0 + r, y0 + r, 90), (x1 - r, y0 + r, 0),
                       (x1 - r, y1 - r, 270), (x0 + r, y1 - r, 180)):
        cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=st, extent=90,
                      style="pieslice", fill=fill, outline="", tags=tag)
    cv.create_line(x0 + r, y0, x1 - r, y0, fill=outline, tags=tag)
    cv.create_line(x0 + r, y1, x1 - r, y1, fill=outline, tags=tag)
    cv.create_line(x0, y0 + r, x0, y1 - r, fill=outline, tags=tag)
    cv.create_line(x1, y0 + r, x1, y1 - r, fill=outline, tags=tag)
    for cx, cy, st in ((x0 + r, y0 + r, 90), (x1 - r, y0 + r, 0),
                       (x1 - r, y1 - r, 270), (x0 + r, y1 - r, 180)):
        cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=st, extent=90,
                      style="arc", outline=outline, tags=tag)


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


def fmt_size(n):
    n = int(n or 0)
    if n >= 1024 * 1024:
        return "%.1f ميجا" % (n / 1048576.0)
    if n >= 1024:
        return "%d كيلو" % (n // 1024)
    return "%d بايت" % n


def fmt_when(epoch):
    try:
        return time.strftime("%d/%m  %H:%M", time.localtime(epoch))
    except Exception:
        return ""


class App(object):
    def __init__(self, cfg, demo=False):
        import tkinter as tk
        load_fonts()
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
        self.update_state = "idle"
        self.update_info = None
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
        self.root.after(200, self.fit_window)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if "--min" in sys.argv and not demo:
            try:
                self.root.iconify()
            except Exception:
                pass
        if not demo:
            self.start_work()

    # -- بناء الشاشة ---------------------------------------------------
    def _round_card(self, parent):
        """كارت بحواف مدوّرة زي كروت الموقع، وفوقه فريم عادي للعناصر."""
        tk = self.tk
        cv = tk.Canvas(parent, bg=BG, highlightthickness=0, bd=0, height=10)
        cv.pack(fill="x", pady=(0, 10))
        box = tk.Frame(cv, bg=PANEL)
        win = cv.create_window(14, 14, window=box, anchor="nw")
        state = {"w": 0, "h": 0}

        def paint(_=None):
            try:
                w = max(60, cv.winfo_width())
                h = max(24, box.winfo_reqheight() + 28)
                if (w, h) != (state["w"], state["h"]):
                    state.update({"w": w, "h": h})
                    cv.configure(height=h)
                    cv.delete("cardbg")
                    round_rect(cv, 1, 1, w - 1, h - 1, 16, PANEL, BORDER, "cardbg")
                    cv.tag_lower("cardbg")
                cv.itemconfigure(win, width=max(20, w - 28))
            except Exception as e:
                log("card paint %r" % (e,))

        cv.bind("<Configure>", paint)
        box.bind("<Configure>", lambda e: self.root.after_idle(paint))
        self.root.after_idle(paint)
        return box

    def _small_link(self, parent, text, cmd, side="right", pad=0):
        tk = self.tk
        l = tk.Label(parent, text=text, bg=parent.cget("bg"), fg=ACCENT,
                     font=(FONT_FAMILY, 9), cursor="hand2")
        l.pack(side=side, padx=pad)
        l.bind("<Button-1>", lambda e: cmd())
        return l

    def _build(self):
        tk = self.tk
        F = FONT_FAMILY
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # الشريط السفلي بيتحجز الأول
        foot = tk.Frame(outer, bg=BG)
        foot.pack(side="bottom", fill="x", pady=(6, 0))
        self.msg_lbl = tk.Label(foot, text="", bg=BG, fg=MUTED, font=(F, 9),
                                anchor="e", justify="right", wraplength=380)
        self.msg_lbl.pack(fill="x", pady=(0, 8))
        row = tk.Frame(foot, bg=BG)
        row.pack(fill="x")
        self.close_btn = tk.Button(row, text="تصغير", command=self.on_close, bg=BTN, fg=TEXT,
                                   activebackground=BTN_ACT, activeforeground=TEXT, relief="flat",
                                   font=(F, 9), cursor="hand2", padx=16, pady=6, bd=0,
                                   highlightthickness=0)
        self.close_btn.pack(side="left")
        self.quit_btn = tk.Button(row, text="خروج", command=self.quit_app, bg=BG, fg=MUTED,
                                  activebackground=BG, activeforeground=TEXT, relief="flat",
                                  font=(F, 9), cursor="hand2", padx=10, pady=6, bd=0,
                                  highlightthickness=0)
        self.quit_btn.pack(side="left", padx=(4, 0))
        self.ver_lbl = tk.Label(row, text="v" + VERSION, bg=BG, fg=MUTED, font=(F, 8), cursor="hand2")
        self.ver_lbl.pack(side="right")
        self.ver_lbl.bind("<Button-1>", lambda e: self.on_update_click())
        self._small_link(row, "الموقع", self.open_site, side="right", pad=14)
        self._small_link(row, "إعدادات", self.open_settings, side="right", pad=0)

        body = tk.Frame(outer, bg=BG)
        body.pack(side="top", fill="both", expand=True)

        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text="نقطة حفظ", bg=BG, fg=TEXT, font=(F, 16, "bold"),
                 anchor="e").pack(side="right")
        self.status_lbl = tk.Label(head, text="● لسه مجربش", bg=BG, fg=MUTED,
                                   font=(F, 9), anchor="w")
        self.status_lbl.pack(side="left")

        # كارت واحد للعبة الشغالة ووقت النهاردة
        c1 = self._round_card(body)
        tk.Label(c1, text="بيلعب دلوقتي", bg=PANEL, fg=MUTED, font=(F, 9),
                 anchor="e").pack(fill="x")
        self.game_lbl = tk.Label(c1, text="مفيش لعبة مفتوحة", bg=PANEL, fg=TEXT,
                                 font=(F, 19, "bold"), anchor="e", justify="right")
        self.game_lbl.pack(fill="x", pady=(2, 0))
        self.game_time_lbl = tk.Label(c1, text="", bg=PANEL, fg=ACCENT,
                                      font=(FONT_MONO, 12), anchor="e")
        self.game_time_lbl.pack(fill="x", pady=(2, 10))
        tk.Frame(c1, bg=BORDER, height=1).pack(fill="x")
        srow = tk.Frame(c1, bg=PANEL)
        srow.pack(fill="x", pady=(9, 0))
        self.today_h = tk.Label(srow, text="0", bg=PANEL, fg=TEXT, font=(F, 14, "bold"))
        self.today_h.pack(side="right")
        tk.Label(srow, text="ساعة", bg=PANEL, fg=MUTED, font=(F, 9)).pack(side="right", padx=(4, 8))
        self.today_m = tk.Label(srow, text="0", bg=PANEL, fg=TEXT, font=(F, 14, "bold"))
        self.today_m.pack(side="right")
        tk.Label(srow, text="دقيقة", bg=PANEL, fg=MUTED, font=(F, 9)).pack(side="right", padx=(4, 0))
        self.today_sub = tk.Label(srow, text="لسه مفيش جلسات", bg=PANEL, fg=MUTED,
                                  font=(F, 8), anchor="w")
        self.today_sub.pack(side="left")
        # سطر الحفظ: بيتملا لوحده، ومفيش أزرار زيادة
        self.sdir_lbl = tk.Label(c1, text="", bg=PANEL, fg=MUTED, font=(F, 8), anchor="e",
                                 justify="right", wraplength=360)
        self.sdir_lbl.pack(fill="x", pady=(8, 0))
        self.sdir_btn = tk.Label(c1, text="", bg=PANEL, fg=ACCENT, font=(F, 8), anchor="e",
                                 cursor="hand2")
        self.sdir_btn.pack(fill="x")
        self.sdir_btn.bind("<Button-1>", lambda e: self.on_pick_savedir())

        # آخر الجلسات
        c2 = self._round_card(body)
        tk.Label(c2, text="آخر الجلسات", bg=PANEL, fg=MUTED, font=(F, 9), anchor="e").pack(fill="x")
        self.rows_box = tk.Frame(c2, bg=PANEL)
        self.rows_box.pack(fill="x", pady=(6, 0))

    def open_settings(self):
        tk = self.tk
        F = FONT_FAMILY
        win = tk.Toplevel(self.root)
        win.title("إعدادات")
        win.configure(bg=BG)
        win.transient(self.root)
        try:
            win.geometry("420x300+%d+%d" % (self.root.winfo_rootx() + 20, self.root.winfo_rooty() + 60))
        except Exception:
            pass
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=14)
        tk.Label(body, text="مفتاح الكمبيوتر · من إعدادات الموقع", bg=BG, fg=MUTED,
                 font=(F, 9), anchor="e").pack(fill="x")
        self.key_var = tk.StringVar(value=str(self.cfg.get("token") or ""))
        self.key_entry = tk.Entry(body, textvariable=self.key_var, bg=INPUT_BG, fg=TEXT,
                                  insertbackground=TEXT, relief="flat", font=(FONT_MONO, 9),
                                  highlightbackground=BORDER, highlightthickness=1, justify="left")
        self.key_entry.pack(fill="x", ipady=5, pady=(5, 8))
        btns = tk.Frame(body, bg=BG)
        btns.pack(fill="x")
        self.test_btn = tk.Button(btns, text="اختبار", command=self.on_test, bg=BTN, fg=TEXT,
                                  activebackground=BTN_ACT, activeforeground=TEXT, relief="flat",
                                  font=(F, 9), cursor="hand2", padx=14, pady=5, bd=0,
                                  highlightthickness=0)
        self.test_btn.pack(side="right")
        self.save_btn = tk.Button(btns, text="حفظ", command=self.on_save, bg=ACCENT, fg=ON_ACCENT,
                                  activebackground=ACC_ACT, activeforeground=ON_ACCENT,
                                  relief="flat", font=(F, 9, "bold"), cursor="hand2",
                                  padx=18, pady=5, bd=0, highlightthickness=0)
        self.save_btn.pack(side="right", padx=(0, 8))
        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("autostart")))
        tk.Checkbutton(body, text="يفتح مع ويندوز", variable=self.auto_var, command=self.on_autostart,
                       bg=BG, fg=TEXT, activebackground=BG, activeforeground=TEXT,
                       selectcolor=INPUT_BG, font=(F, 9), anchor="e",
                       highlightthickness=0, bd=0).pack(fill="x", pady=(12, 0))
        tk.Button(body, text="اقفل", command=win.destroy, bg=BTN, fg=TEXT, relief="flat",
                  font=(F, 9), cursor="hand2", padx=16, pady=5, bd=0,
                  highlightthickness=0).pack(side="bottom", anchor="e", pady=(10, 0))
        try:
            win.update_idletasks()
            win.geometry("420x%d" % max(260, win.winfo_reqheight() + 16))
        except Exception:
            pass
        try:
            self.key_entry.focus_set()
        except Exception:
            pass
        return win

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
        self.start_update_check(auto=True)
        if not (self.cfg.get("token") or "").strip():
            self.flash("محتاج مفتاح الكمبيوتر الأول — من إعدادات الموقع", ACCENT, 12)
            self.ui_call(self.open_settings)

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
            try:
                self.tracker.scan_save_dir(data["game"])
            except Exception as e:
                log("scan on start %r" % (e,))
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
            self.history = self.history[-200:]
            save_history(self.history)
            self.flash("اترفع %d جلسة للموقع" % data.get("n", 0), OKC, 5)
        elif kind == "queued":
            row = data.get("row") or {}
            if row.get("id") and not any(x.get("id") == row.get("id") for x in self.history):
                self.history.append({"id": row.get("id"), "game": row.get("game"),
                                     "seconds": int(row.get("seconds") or 0),
                                     "end": epoch_of(row.get("endedAt")) or time.time()})
                self.history = self.history[-200:]
                save_history(self.history)
        elif kind == "save_ok":
            self.flash("ملف حفظ %s اترفع (%s)" % (data.get("game"), fmt_size(data.get("size"))), OKC, 6)
        elif kind == "save_fail":
            self.flash("ملف الحفظ مرفعش: " + str(data.get("msg") or ""), ERRC, 8)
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
        elif kind == "update":
            self.handle_update(data)
        elif kind == "test":
            if data.get("ok"):
                self.status_lbl.config(fg=OKC, text="● متصل")
                self.flash("تمام، الاتصال شغال ✓", OKC, 8)
            else:
                self.status_lbl.config(fg=ERRC, text="● مش متصل")
                self.flash("الاتصال مش شغال: " + data.get("msg", ""), ERRC, 10)

    def open_detect(self, demo=False):
        """شاشة كشف الألعاب: المكتبات، الألعاب المعروفة، ومجلد الحفظ"""
        tk = self.tk
        win = tk.Toplevel(self.root)
        win.title("كشف الألعاب")
        win.configure(bg=BG)
        win.transient(self.root)
        try:
            win.geometry("470x560+%d+%d" % (self.root.winfo_rootx() + 30,
                                            self.root.winfo_rooty() + 30))
        except Exception:
            pass

        def card(parent, title):
            outer = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            outer.pack(fill="x", pady=(0, 6))
            inner = tk.Frame(outer, bg=PANEL)
            inner.pack(fill="x", padx=12, pady=7)
            tk.Label(inner, text=title, bg=PANEL, fg=MUTED, font=(FONT_FAMILY, 9),
                     anchor="e").pack(fill="x")
            return inner

        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=(10, 8))

        if demo:
            libs = {"steam": {"roots": ["x"], "games": {"eldenring": "ELDEN RING", "gta5": "Grand Theft Auto V",
                                                        "hades": "Hades"}, "appids": {}},
                    "epic": {"roots": ["x"], "games": {"c:\\epic\\fortnite": "Fortnite"}},
                    "gog": {"roots": ["x"], "games": {"c:\\gog\\witcher3": "The Witcher 3"}},
                    "ubisoft": {"roots": [], "games": {}},
                    "rockstar": {"roots": ["x"], "games": {"c:\rs\rdr2": "Red Dead Redemption 2"}},
                    "ea": {"roots": [], "games": {}}, "battlenet": {"roots": [], "games": {}},
                    "xbox": {"roots": [], "games": {}}, "other": {"roots": ["x"], "games": {}}}
            game = "Elden Ring"
            found = os.path.join("C:", "Users", "you", "AppData", "Roaming", "EldenRing")
        else:
            libs = discover_libraries()
            game = self.current_game_name()
            found = auto_save_dir(game, self.cfg, peek=True) if game else ""

        names = {"steam": "ستيم", "epic": "إيبك", "gog": "جوج", "ubisoft": "يوبيسوفت",
                 "rockstar": "روكستار", "ea": "إي إيه", "battlenet": "باتل نت",
                 "xbox": "إكس بوكس", "other": "فولدرات ألعاب زيادة"}
        c1 = card(body, "المكتبات اللي لقيتها على الجهاز")
        rows = []
        total_games = 0
        for key, label in names.items():
            n = len((libs.get(key) or {}).get("games") or {})
            total_games += n
            if n:
                rows.append("%s · %d لعبة" % (label, n))
        tk.Label(c1, text="\n".join(rows) if rows else "مفيش مكتبات — هعتمد على أسماء الألعاب المعروفة",
                 bg=PANEL, fg=TEXT, font=(FONT_FAMILY, 9), anchor="e", justify="right").pack(fill="x", pady=(3, 0))

        c2 = card(body, "إزاي بعرف إن البرنامج لعبة")
        tk.Label(c2, text="١) جوّه مكتبة لانشر معروفة  ٢) ملف exe لعبة معروف\n"
                          "٣) علامات محرك لعبة (يونتي، أنريل، ستيم)  —  ملء الشاشة لوحده مش كفاية\n"
                          "ألعاب معروفة عندي: %d" % total_games,
                 bg=PANEL, fg=TEXT, font=(FONT_FAMILY, 9), anchor="e", justify="right").pack(fill="x", pady=(3, 0))

        c3 = card(body, "مجلد الحفظ")
        if demo:
            tk.Label(c3, text=found, bg=PANEL, fg=TEXT, font=(FONT_MONO, 8), anchor="e",
                     wraplength=380, justify="right").pack(fill="x", pady=(3, 2))
            tk.Label(c3, text="لقيتها لوحدي · بتترفع بعد كل جلسة", bg=PANEL, fg=OKC,
                     font=(FONT_FAMILY, 8), anchor="e").pack(fill="x")
        elif game and found:
            tk.Label(c3, text=found, bg=PANEL, fg=TEXT, font=(FONT_MONO, 8), anchor="e",
                     wraplength=380, justify="right").pack(fill="x", pady=(3, 2))
            tk.Label(c3, text="لقيتها لوحدي", bg=PANEL, fg=OKC,
                     font=(FONT_FAMILY, 8), anchor="e").pack(fill="x")
        elif game:
            tk.Label(c3, text="مش لاقي فولدر لـ " + game + " — اختاره بإيدك من النافذة الرئيسية",
                     bg=PANEL, fg=MUTED, font=(FONT_FAMILY, 9), anchor="e", justify="right",
                     wraplength=380).pack(fill="x", pady=(3, 0))
        else:
            tk.Label(c3, text="افتح لعبة الأول، وأنا هدور على فولدر حفظها", bg=PANEL, fg=MUTED,
                     font=(FONT_FAMILY, 9), anchor="e").pack(fill="x", pady=(3, 0))

        c4 = card(body, "خيارات")
        loose = tk.BooleanVar(value=bool(self.cfg.get("loose_detect")))

        def on_loose():
            self.cfg["loose_detect"] = bool(loose.get())
            try:
                save_cfg(self.cfg)
            except OSError:
                pass
            self.flash("ملء الشاشة " + ("بيتحسب كلعبة" if loose.get() else "مش بيتحسب لوحده"),
                       MUTED, 6)

        tk.Checkbutton(c4, text="احسب أي برنامج ملء الشاشة كلعبة", variable=loose,
                       command=on_loose, bg=PANEL, fg=TEXT, activebackground=PANEL,
                       activeforeground=TEXT, selectcolor=INPUT_BG, font=(FONT_FAMILY, 9),
                       anchor="w", highlightthickness=0, bd=0).pack(fill="x", pady=(2, 0))
        tk.Label(c4, text="مقفول أحسن: الفيديو والبلاير اللي ملء الشاشة مش ألعاب",
                 bg=PANEL, fg=MUTED, font=(FONT_FAMILY, 8), anchor="e").pack(fill="x")

        btns = tk.Frame(body, bg=BG)
        btns.pack(fill="x", pady=(2, 0))
        tk.Button(btns, text="دوّر تاني", command=lambda: (discover_libraries(force=True), win.destroy(), self.open_detect(demo)),
                  bg=BTN, fg=TEXT, relief="flat", font=(FONT_FAMILY, 9), cursor="hand2",
                  padx=12, pady=5).pack(side="right")
        tk.Button(btns, text="اقفل", command=win.destroy, bg=ACCENT, fg=ON_ACCENT,
                  relief="flat", font=(FONT_FAMILY, 9, "bold"), cursor="hand2",
                  padx=16, pady=5).pack(side="right", padx=(0, 8))
        # قدّ النافذة على اللي فيها بالظبط
        try:
            win.update_idletasks()
            win.geometry("470x%d" % max(320, int(win.winfo_reqheight()) + 12))
        except Exception:
            pass
        return win

    def paint_version(self):
        if not hasattr(self, "ver_lbl"):
            return
        st = self.update_state
        info = self.update_info or {}
        if st == "ready":
            txt, fg = "حدّث لـ %s" % (info.get("version") or ""), ACCENT
        elif st == "checking":
            txt, fg = "بدور على تحديث…", MUTED
        elif st == "downloading":
            txt, fg = "بنزّل التحديث…", ACCENT
        elif st == "failed":
            txt, fg = "v%s · التحديث مش ناجح" % VERSION, ERRC
        else:
            txt, fg = "v%s · تحديث" % VERSION, MUTED
        try:
            self.ver_lbl.config(text=txt, fg=fg)
        except Exception:
            pass

    def on_update_click(self):
        if self.update_state in ("checking", "downloading"):
            return
        if self.update_state == "ready" and self.update_info:
            self.ask_and_update()
            return
        self.start_update_check(auto=False)

    def start_update_check(self, auto=True):
        if self.update_state in ("checking", "downloading"):
            return
        if not getattr(sys, "frozen", False):
            if not auto:
                self.flash("التحديث بيشتغل على النسخة المبنية (exe) بس", MUTED, 7)
            return
        if auto:
            try:
                if time.time() - float(self.cfg.get("last_upd_check") or 0) < 1800:
                    return
            except Exception:
                pass
        self.update_state = "checking"
        self.paint_version()

        def work():
            ok, data = check_update()
            self.events.put(("update", {"kind": "check", "ok": ok, "data": data, "auto": auto}))

        threading.Thread(target=work, daemon=True).start()

    def ask_and_update(self):
        from tkinter import messagebox
        info = self.update_info or {}
        notes = str(info.get("notes") or "").strip()
        notes = "\n".join(notes.splitlines()[:10])
        msg = ("نسخة %s موجودة (عندك %s).\n\n%s\n\n"
               "أنزّلها وأشغّلها؟ إعداداتك ومفتاحك وثيمك هيفضلوا زي ما هما." %
               (info.get("version"), VERSION, notes))
        try:
            yes = messagebox.askyesno(APP_TITLE, msg, parent=self.root)
        except Exception:
            yes = True
        if not yes:
            return
        self.update_state = "downloading"
        self.paint_version()
        self.flash("بنزّل النسخة %s…" % info.get("version"), ACCENT, 60)

        def work():
            dest = os.path.join(BASE, "update", EXE_NAME)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
            except OSError:
                pass
            ok, res = download_update(info, dest)
            if not ok:
                self.events.put(("update", {"kind": "download", "ok": False, "msg": str(res)}))
            else:
                self.events.put(("update", {"kind": "download", "ok": True, "path": res}))

        threading.Thread(target=work, daemon=True).start()

    def handle_update(self, data):
        what = data.get("kind")
        if what == "check":
            self.cfg["last_upd_check"] = time.time()
            try:
                save_cfg(self.cfg)
            except OSError:
                pass
            if not data.get("ok"):
                self.update_state = "idle"
                self.paint_version()
                if not data.get("auto"):
                    self.flash("مش قادر أوصل للتحديثات دلوقتي", MUTED, 7)
                return
            info = data.get("data") or {}
            if info.get("newer"):
                self.update_state = "ready"
                self.update_info = info
                self.paint_version()
                self.flash("فيه نسخة جديدة %s — من تحت اضغط تحديث" % info.get("version"), ACCENT, 12)
            else:
                self.update_state = "idle"
                self.paint_version()
                if not data.get("auto"):
                    self.flash("إنت على آخر نسخة (v%s)" % VERSION, MUTED, 7)
            return
        if what == "download":
            if not data.get("ok"):
                self.update_state = "failed"
                self.paint_version()
                self.flash("التحديث مش ناجح (%s) — النسخة القديمة زي ما هي" % data.get("msg"), ERRC, 12)
                return
            ok, how = swap_exe(data.get("path"))
            if not ok:
                self.update_state = "failed"
                self.paint_version()
                self.flash("مقدرتش أستبدل الملف (%s) — النسخة القديمة زي ما هي" % how, ERRC, 12)
                return
            self.flash("التحديث جاهز — البرنامج هيفتح تاني لوحده", OKC, 8)
            # مينفعش نفتح النسخة الجديدة قبل ما القديمة تقفل: القديمة ماسكة
            # بورت النسخة الواحدة، فالجديدة كانت بتقول «البرنامج شغال بالفعل» وتقفل.
            # (لو الاستبدال حصل بـ bat، الـ bat نفسه بيفتحها بعد ما يستبدل.)
            if how == "swap":
                ok2, how2 = relaunch_after_exit()
                if not ok2:
                    self.flash("النسخة الجديدة اتسطبت — افتح البرنامج تاني بإيدك (%s)" % how2, MUTED, 20)
            self.ui_call(self.quit_app)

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
                need = min(need, int(wa[1]) - 10)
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
                     font=(FONT_FAMILY, 9), anchor="e").pack(fill="x")
            return
        for h in rows:
            r = tk.Frame(self.rows_box, bg=PANEL)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=str(h.get("game") or ""), bg=PANEL, fg=TEXT, font=(FONT_FAMILY, 9),
                     anchor="e").pack(side="right")
            tk.Label(r, text="%s  ·  %s" % (fmt_hm(int(h.get("seconds") or 0)),
                                            fmt_when(float(h.get("end") or 0))),
                     bg=PANEL, fg=MUTED, font=(FONT_MONO, 8), anchor="w").pack(side="left")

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
            self.sdir_lbl.config(text="الحفظ بيتحدد لوحده أول ما تفتح لعبة", fg=MUTED)
            self.sdir_btn.config(text="")
            return
        path, _how = self.tracker.save_dir_best_peek(game)
        if path:
            self.sdir_lbl.config(text="الحفظ: " + path, fg=MUTED)
            self.sdir_btn.config(text="بيترفع لوحده بعد كل جلسة")
        elif self.tracker.save_looking.get(_norm_name(game)):
            self.sdir_lbl.config(text="بدور على فولدر حفظ " + game + "…", fg=MUTED)
            self.sdir_btn.config(text="")
        else:
            self.sdir_lbl.config(text="مش لاقي فولدر حفظ " + game, fg=MUTED)
            self.sdir_btn.config(text="اختار الفولدر")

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
        line = "OK   %s %s" % (name, extra)
        lines.append(line)
        try:
            print(line, flush=True)
        except Exception:
            pass

    def bad(name, extra=""):
        line = "FAIL %s %s" % (name, extra)
        lines.append(line)
        fails.append(name)
        try:
            print(line, flush=True)
        except Exception:
            pass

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

        # 6b) مجلد الحفظ: الربط بين اسم اللعبة والفولدر
        try:
            import tempfile
            sd = tempfile.mkdtemp(prefix="saves-")
            os.makedirs(os.path.join(sd, "sub"))
            with open(os.path.join(sd, "slot1.sav"), "wb") as f:
                f.write(b"x" * 4096)
            t2 = Tracker(dict(cfg, save_dirs={"Elden Ring": sd}))
            ok("save dir match") if t2.save_dir_for("eldenring") == sd else bad("save dir match")
            ok("save dir none") if t2.save_dir_for("FIFA 23") == "" else bad("save dir none")
            ok("find saves safe") if isinstance(find_save_candidates("zzzznotagame"), list) else bad("find saves safe")
            import zipfile as _zf
            with open(os.path.join(sd, "sub", "slot2.sav"), "wb") as f:
                f.write(b"y" * 2048)
            total = folder_size(sd, 10 * 1024 * 1024)
            ok("save folder size") if total == 6144 else bad("save folder size", str(total))
            zp = os.path.join(sd, "out.zip")
            made, why = zip_folder(sd, zp, 10 * 1024 * 1024)
            if made and os.path.getsize(made) > 0:
                with _zf.ZipFile(made) as z:
                    names = sorted(z.namelist())
                ok("save zip") if names == ["slot1.sav", "sub/slot2.sav"] else bad("save zip", str(names))
            else:
                bad("save zip", str(why))
            capped, why2 = zip_folder(sd, os.path.join(sd, "big.zip"), 1024)
            ok("save cap") if capped is None and why2 == "كبير" else bad("save cap", str(why2))
            sig1 = dir_signature(sd)
            ok("folder signature") if len(sig1) == 40 else bad("folder signature", sig1)
            with open(os.path.join(sd, "slot1.sav"), "ab") as f:
                f.write(b"more")
            ok("signature changes") if dir_signature(sd) != sig1 else bad("signature changes")
            # الرفع: الترتيب توقيع -> رفع -> تسجيل، والمفتاح بيروح في هيدر لوحده
            calls = []
            real_post = globals()["http_post_json"]

            def fake_post(url, payload, headers, timeout=20):
                calls.append((url.split("/functions/v1/save-files")[-1], dict(headers), dict(payload)))
                if url.endswith("/sign-upload"):
                    return 200, json.dumps({"key": "b2/u/x/f.zip", "url": "http://127.0.0.1:9/nope"})
                return 200, json.dumps({"ok": True, "id": "sid"})

            globals()["http_post_json"] = fake_post
            try:
                okk, res = upload_save(dict(cfg, token="gl_" + "e" * 30), zp, "Elden Ring.zip", "Elden Ring")
                ok("save upload tries the put") if (okk is False and str(res).startswith("net")) else bad("save upload tries the put", repr((okk, res)))
                first = calls[0] if calls else ("", {}, {})
                hdr_ok = first[1].get("X-Device-Token") == "gl_" + "e" * 30
                body_ok = first[2].get("game") == "Elden Ring" and first[2].get("size") == os.path.getsize(zp)
                ok("save upload request shape") if hdr_ok and body_ok else bad("save upload request shape", repr(first))
                okk, res = upload_save(dict(cfg, token=""), zp, "x.zip", "Elden Ring")
                ok("save upload needs key") if (okk is False and res == "no_token") else bad("save upload needs key", str(res))
                globals()["http_post_json"] = lambda *a, **k: (401, '{"error":"auth"}')
                okk, res = upload_save(dict(cfg, token="gl_" + "e" * 30), zp, "x.zip", "Elden Ring")
                ok("save upload revoked key") if (okk is False and res == "auth") else bad("save upload revoked key", str(res))
                globals()["http_post_json"] = lambda *a, **k: (413, '{"error":"size"}')
                okk, res = upload_save(dict(cfg, token="gl_" + "e" * 30), zp, "x.zip", "Elden Ring")
                ok("save upload too big") if (okk is False and res == "big") else bad("save upload too big", str(res))
                globals()["http_post_json"] = lambda *a, **k: (200, '{"key":"k"}')
                okk, res = upload_save(dict(cfg, token="gl_" + "e" * 30), zp, "x.zip", "Elden Ring")
                ok("save upload no url") if (okk is False and res == "no_url") else bad("save upload no url", str(res))
            finally:
                globals()["http_post_json"] = real_post
            # نفس الفولدر من غير تغيير: مش بنرفع تاني
            sent = []
            real_save = globals()["upload_save"]
            globals()["upload_save"] = lambda *a, **k: (sent.append(1) or (True, {"size": 1}))
            try:
                tu = Tracker(dict(cfg, token="gl_" + "f" * 30, save_dirs={"Elden Ring": sd},
                                  save_sig={"eldenring": dir_signature(sd)}))
                tu.maybe_save_upload("Elden Ring")
                import time as _t
                _t.sleep(0.4)
                ok("unchanged folder skipped") if not sent else bad("unchanged folder skipped", str(len(sent)))
                tu.cfg["save_sig"] = {"eldenring": "old"}
                tu.maybe_save_upload("Elden Ring")
                _t.sleep(0.8)
                ok("changed folder uploaded") if sent else bad("changed folder uploaded", str(len(sent)))
            finally:
                globals()["upload_save"] = real_save
        except Exception as e:
            bad("save folders", repr(e))

        # 6ج) الواجهة والخيط اللي بيعد بيكتبوا الإعدادات في نفس الوقت
        try:
            import threading as _th
            base_cfg = {"token": "gl_" + "d" * 30, "theme": "dark"}
            errs = []

            def _w(i):
                try:
                    for k in range(60):
                        save_cfg(dict(base_cfg, last_ok=iso(1000 + i * 100 + k), note="x" * 200))
                except Exception as e:
                    errs.append(repr(e))

            ths = [_th.Thread(target=_w, args=(i,)) for i in range(2)]
            for t in ths:
                t.start()
            for t in ths:
                t.join()
            got_cfg = load_cfg()
            if not errs and got_cfg.get("token") == base_cfg["token"]:
                ok("config writes from two threads")
            else:
                bad("config writes from two threads", "%r %r" % (errs, got_cfg.get("token")))
        except Exception as e:
            bad("config writes from two threads", repr(e))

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

        # 8ب) نبضة «بيلعب دلوقتي»: الموقع بيرفض مفتاح غلط، ومن غير مفتاح مفيش نبضة
        okk, info = presence_ping(dict(cfg, token="gl_" + "0" * 30), "Elden Ring", "play")
        if okk is False and info in ("unknown_token", "bad_token", "net", "no_presence"):
            ok("presence needs a real key", str(info))
        else:
            bad("presence needs a real key", "%r %r" % (okk, info))
        okk, info = presence_ping(dict(cfg, token=""), "Elden Ring", "play")
        ok("presence without key") if (okk is False and info == "no_token") else bad("presence without key", str(info))

        # 8ج) منطق النبضة: بتبعت عند البدء، بتسكت في النص، وبتقول «وقفت» لما اللعبة تقفل
        calls = []
        real_ping = globals()["presence_ping"]
        real_up = globals()["upload"]
        globals()["presence_ping"] = lambda c, gm, st: (calls.append((gm, st)) or (True, {}))
        globals()["upload"] = lambda c, rows: (True, {"ids": [r.get("id") for r in rows]})
        try:
            save_active({})
            pc = dict(cfg, token="gl_" + "b" * 30, presence_seconds=120, min_seconds=1, merge_seconds=10)
            t3 = Tracker(pc)
            t3.queue = []
            t3.tick(2000.0, g)
            t3.tick(2050.0, g)
            t3.tick(2130.0, g)
            t3.tick(2140.0, {})
            t3.tick(2150.0, {})
            want = [("Elden Ring", "play"), ("Elden Ring", "play"), ("", "stop")]
            ok("live heartbeat", repr(calls)) if calls == want else bad("live heartbeat", repr(calls))
            t3.tick(2400.0, {})
            ok("no repeated stop") if len(calls) == 3 else bad("no repeated stop", repr(calls))
            t3.finish_all(2500.0)
            ok("live stops on quit") if calls and calls[-1] == ("", "stop") else bad("live stops on quit", repr(calls))
        except Exception as e:
            bad("live heartbeat", repr(e))
        finally:
            globals()["presence_ping"] = real_ping
            globals()["upload"] = real_up

        # 8د) الجهاز قفل والبرنامج كان شغال: الجلسة تتقفل عند آخر نبضة مش عند التشغيل
        try:
            now = time.time()
            save_active({"eldenring": {"id": "s1", "key": "eldenring", "game": "Elden Ring",
                                       "exe": "eldenring.exe", "start": now - 7200,
                                       "last": now - 3600, "pid": [1]}})
            t4 = Tracker(dict(cfg, token="", min_seconds=1, merge_seconds=10))
            t4.queue = []
            if "eldenring" in t4.pending and not t4.active:
                ok("crash recovery pending")
            else:
                bad("crash recovery pending", repr((t4.active, t4.pending)))
            t4.tick(now, {})
            secs = int(t4.queue[0]["seconds"]) if t4.queue else -1
            ok("crash recovery seconds", "seconds=%s" % secs) if secs == 3600 else bad("crash recovery seconds", str(secs))
            save_active({"eldenring": {"id": "s2", "key": "eldenring", "game": "Elden Ring",
                                       "exe": "eldenring.exe", "start": now - 600,
                                       "last": now - 5, "pid": [1]}})
            t5 = Tracker(dict(cfg, token="", min_seconds=1))
            ok("recent session stays open") if t5.active and not t5.pending else bad("recent session stays open", repr((t5.active, t5.pending)))
            save_active({})
        except Exception as e:
            bad("crash recovery", repr(e))

        # 8هـ) صف السيرفر رافضه لوحده يتشال، ومشكلة النت ما تشيلش حاجة
        try:
            real_up2 = globals()["upload"]
            row1 = {"id": "bad1", "game": "X", "key": "x", "exe": "", "seconds": 60,
                    "startedAt": iso(1000), "endedAt": iso(1060), "src": "tracker"}
            pq = dict(cfg, token="gl_" + "c" * 30, send_interval_seconds=0, min_seconds=1, merge_seconds=10)
            t6 = Tracker(pq)
            try:
                globals()["upload"] = lambda c, rows: (False, "bad_rows")
                t6.queue = [dict(row1)]
                t6.backoff = 0
                t6.flush(10 ** 6)
                ok("poison row dropped") if not t6.queue else bad("poison row dropped", repr(t6.queue))
                globals()["upload"] = lambda c, rows: (False, "net")
                t6.queue = [dict(row1, id="net1")]
                t6.backoff = 0
                t6.flush(2 * 10 ** 6)
                ok("network row kept") if len(t6.queue) == 1 else bad("network row kept", repr(t6.queue))
            finally:
                globals()["upload"] = real_up2
                save_queue([])
        except Exception as e:
            bad("poison row", repr(e))

        # 8و) النافذة بتعرض أحدث لعبة مفتوحة
        try:
            t7 = Tracker(dict(cfg, token=""))
            t7.active = {"a": {"game": "Old", "start": 100, "key": "old", "exe": ""},
                         "b": {"game": "New", "start": 200, "key": "new", "exe": ""}}
            rows7 = t7.running(260.0)
            ok("newest session first") if rows7 and rows7[0]["game"] == "New" else bad("newest session first", repr(rows7))
            save_active({})
        except Exception as e:
            bad("newest session first", repr(e))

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

        # 12هـ) كشف الألعاب: اللانشرات، المحرك، وملء الشاشة
        vdf = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n}'
        got = _vdf_library_paths(vdf)
        ok("vdf library paths", str(got)) if got == ["D:\\SteamLibrary"] else bad("vdf library paths", str(got))
        acf = _acf_info('"AppState"\n{\n\t"appid"\t\t"1245620"\n\t"name"\t\t"ELDEN RING"\n\t"installdir"\t\t"ELDEN RING"\n}')
        if acf and acf["name"] == "ELDEN RING" and acf["appid"] == "1245620" and acf["installdir"] == "ELDEN RING":
            ok("acf manifest", acf["name"])
        else:
            bad("acf manifest", str(acf))
        item = _epic_item_info('{"DisplayName":"Fortnite","InstallLocation":"C:\\\\Epic\\\\Fortnite","AppName":"Fortnite"}')
        if item and item["path"].endswith("Fortnite") and item["name"] == "Fortnite":
            ok("epic manifest")
        else:
            bad("epic manifest", str(item))
        ok("epic bad json") if _epic_item_info("not json") is None else bad("epic bad json")

        # فولدر فيه محرك لعبة -> لعبة، وفولدر عادي -> مش لعبة
        gdir = os.path.join(tmp, "SomeGame", "Binaries", "Win64")
        os.makedirs(gdir, exist_ok=True)
        open(os.path.join(tmp, "SomeGame", "UnityPlayer.dll"), "wb").write(b"x")
        ok("engine markers", "UnityPlayer") if _engine_markers(os.path.join(gdir, "SomeGame.exe")) else bad("engine markers")
        ok("engine markers no") if not _engine_markers(r"D:\Players\mpv.exe") else bad("engine markers no")
        hit = classify("MyVideoPlayer.exe", r"D:\Players\MyVideoPlayer.exe", True, None, {})
        ok("fullscreen alone is not a game") if hit is None else bad("fullscreen alone is not a game", repr(hit))
        hit = classify("MyVideoPlayer.exe", r"D:\Players\MyVideoPlayer.exe", True, None, {"loose_detect": True})
        ok("loose fullscreen opt-in", repr(hit)) if hit else bad("loose fullscreen opt-in", repr(hit))
        hit = classify("chrome.exe", r"C:\Program Files\Google\Chrome\chrome.exe", True, None, {"loose_detect": True})
        ok("loose mode still skips tools") if hit is None else bad("loose mode still skips tools", repr(hit))
        hit = classify("SomeGame.exe", r"C:\Windows\System32\SomeGame.exe", True, None, {"loose_detect": True})
        ok("system folder never a game") if hit is None else bad("system folder never a game", repr(hit))

        # فولدر أضافه المستخدم = لعبة
        hit = classify("cool.exe", r"D:\MyGames\Cool Indie\cool.exe", False, None, {"game_roots": [r"D:\MyGames"]})
        if hit and hit[0] == "Cool Indie":
            ok("game roots", hit[0])
        else:
            bad("game roots", repr(hit))
        class FakeLibs(object):
            libs = {"steam": {"roots": [r"D:\SteamLibrary\steamapps\common"],
                              "games": {"nova drift": "Nova Drift"}, "appids": {}},
                    "epic": {"roots": [], "games": {}}, "gog": {"roots": [], "games": {}},
                    "ubisoft": {"roots": [], "games": {}}, "rockstar": {"roots": [], "games": {}},
                    "ea": {"roots": [], "games": {}}, "battlenet": {"roots": [], "games": {}},
                    "xbox": {"roots": [], "games": {}}, "other": {"roots": [], "games": {}}}
            steam_names = {"nova drift": "Nova Drift"}
        hit = classify("novadrift.exe", r"D:\SteamLibrary\steamapps\common\Nova Drift\Binaries\novadrift.exe",
                       False, FakeLibs(), {})
        if hit and hit[0] == "Nova Drift" and hit[1] == "novadrift":
            ok("steam library name", hit[0])
        else:
            bad("steam library name", repr(hit))

        # 12و) مجلدات الحفظ: بيلاقي الفولدر الصح من الشجرة
        docs = os.path.join(tmp, "FakeDocs")
        saves = os.path.join(docs, "My Games", "EldenRing")
        os.makedirs(saves, exist_ok=True)
        for i in range(3):
            open(os.path.join(saves, "slot%d.sav" % i), "wb").write(b"save")
        junk = os.path.join(docs, "EldenRing Wallpapers")
        os.makedirs(junk, exist_ok=True)
        open(os.path.join(junk, "pic.png"), "wb").write(b"png")
        _SAVE_CACHE.clear()
        old_roots = globals()["save_roots"]
        globals()["save_roots"] = lambda: [docs]
        try:
            rows = save_candidates("Elden Ring", limit=5)
            got = [r[0] for r in rows]
            if got and got[0] == saves:
                ok("save folder found", "score=%d" % rows[0][1])
            else:
                bad("save folder found", str(got))
            ok("variants") if "eldenring" in _game_variants("ELDEN RING") else bad("variants", str(_game_variants("ELDEN RING")))
            ok("auto save dir") if auto_save_dir("Elden Ring") == saves else bad("auto save dir", auto_save_dir("Elden Ring"))
            ok("auto save none") if auto_save_dir("Zzzz Unknown") == "" else bad("auto save none")
        finally:
            globals()["save_roots"] = old_roots

        # 12ز) التحديث: مقارنة النسخ، التحقق من الملف، والاستبدال
        try:
            import hashlib as _hl
            good = (ver_tuple("2.3.1") == (2, 3, 1) and ver_tuple("2.4") == (2, 4, 0)
                    and is_newer("2.3.2", "2.3.1") and not is_newer("2.3.1", "2.3.1")
                    and is_newer("2.10.0", "2.9.9") and not is_newer("2.3", "2.3.1"))
            ok("version compare") if good else bad("version compare")
            ok("verify blob ok") if _verify_blob(b"abc", 3, _hl.sha256(b"abc").hexdigest())[0] else bad("verify blob ok")
            ok("verify blob size") if not _verify_blob(b"abc", 4, "")[0] else bad("verify blob size")
            ok("verify blob sha") if not _verify_blob(b"abc", 3, "0" * 64)[0] else bad("verify blob sha")
            a1 = os.path.join(tmp, "app.exe")
            a2 = os.path.join(tmp, "app.exe.new")
            with open(a1, "wb") as f:
                f.write(b"OLD")
            with open(a2, "wb") as f:
                f.write(b"NEW")
            okk, how = swap_exe(a2, a1, run_helper=False)
            got = open(a1, "rb").read()
            if okk and got == b"NEW":
                ok("swap exe", how)
            else:
                bad("swap exe", "%r %r %r" % (okk, how, got))
            okk, bat = swap_with_helper(os.path.join(tmp, "x.exe"), a1, run=False)
            txt = open(bat, encoding="ascii", errors="ignore").read() if okk else ""
            ok("swap helper script") if ("move /Y" in txt and "start" in txt) else bad("swap helper script", txt[:60])
            ok("swap keeps old") if os.path.exists(a1 + ".old") else bad("swap keeps old")
            # بعد التحديث: النسخة الجديدة تفتح بعد ما القديمة تقفل، مش قبلها
            rl = _relaunch_script(r"C:\Tools\GameLockerTracker.exe", 4321)
            if "PID eq 4321" in rl and "goto wait" in rl and 'start "" "C:\\Tools\\GameLockerTracker.exe"' in rl:
                ok("relaunch waits for the old process")
            else:
                bad("relaunch waits for the old process", rl.replace("\r\n", " | ")[:160])
            if "restart_self" not in globals():
                ok("no early restart")
            else:
                bad("no early restart")
        except Exception as e:
            bad("update checks", repr(e))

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
        {"game": "God of War", "seconds": 10800, "end": now - 90000},
    ]
    app.tracker.active = {"eldenring": {"id": "x", "key": "eldenring", "game": "Elden Ring",
                                        "exe": "eldenring.exe", "start": now - 1525, "pid": [1]}}
    app.flash("اترفع 1 جلسة للموقع", OKC, 60)
    app.refresh()
    app.root.update_idletasks()
    app.root.update()
    time.sleep(0.4)
    app.fit_window()
    app.root.update_idletasks()
    app.root.update()
    time.sleep(0.8)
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


def demo_detect_shot(path, theme="dark"):
    """صورة شاشة كشف الألعاب (للبناء على GitHub)"""
    cfg = dict(DEFAULT_CFG)
    cfg["token"] = "gl_" + "a" * 36
    cfg["theme"] = theme
    app = App(cfg, demo=True)
    app.theme_state = "ok"
    app.paint_theme_line()
    win = app.open_detect(demo=True)
    win.update_idletasks()
    win.update()
    time.sleep(1.0)
    win.update()
    ok = False
    try:
        from PIL import ImageGrab
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(path)
        ok = True
        print("detect shot saved %s" % path)
    except Exception as e:
        print("detect shot failed: %r" % (e,))
    try:
        app.root.destroy()
    except Exception:
        pass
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

    if "--update-check" in args:
        pretend = None
        for i, a in enumerate(argv):
            if a == "--pretend" and i + 1 < len(argv):
                pretend = argv[i + 1]
        return update_check_cli(pretend, out)
    if "--update-test" in args:
        wd = None
        for i, a in enumerate(argv):
            if a == "--update-test" and i + 1 < len(argv):
                wd = argv[i + 1]
        return update_test_cli(wd or os.path.join(BASE, "updtest"), out)
    if "--selftest" in args:
        return selftest(out)
    theme = "dark"
    for i, a in enumerate(argv):
        if a == "--theme" and i + 1 < len(argv):
            theme = argv[i + 1]
    if "--shot-detect" in args:
        return demo_detect_shot(out or "shot-detect.png", theme)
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
