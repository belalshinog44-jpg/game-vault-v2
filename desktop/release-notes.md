# Version 2.4.3: the window looks like the site

- The window now uses the site's own typeface and colours, with the same rounded cards and spacing, so the program and the site look like one thing.
- One card does one job: what you are playing now and today's time in the top card, your last sessions under it.
- The PC key field is out of the main window. It lives in Settings, and once a key works you never see it again.
- The save folder is found for you and shown as a single line. The picker only shows up when the folder was not found.
- Fewer buttons: minimise, exit, Settings, and the site.

# Version 2.4.2: your saves go up again, and only when they change

- The save folder is uploaded after a session again, through the site's own save storage: it is signed with your PC key, stored with the rest of your saves, and shows on the game page like a save uploaded from the browser.
- It only uploads when something in the folder actually changed. If the game did not write a new save, nothing is sent, so it costs you nothing in data.
- If the site refuses the key (you revoked it, for example), the program says so once and stops trying with it.
- Revoking a PC key on the site now really stops it: the site used to keep accepting a revoked key for saves and for the green dot.

# Version 2.4.1: counting that holds up, and an updater that comes back

- The updater opened the new build too early, while the old one was still running. Windows could then turn the new one away as "already running" and you were left with nothing open. The new build now waits for the old one to close, then starts.
- If the program stopped without closing properly (a crash, a power cut, a laptop that shut down), the next start counted the whole time it was closed as playtime. A session now ends at the last signal the program sent, so the hours are the real ones.
- The green dot no longer sends a "stopped playing" signal every two minutes while you are not playing. It sends one when the game closes.
- The save folder card now says where a save file is uploaded: the site, from the game page, where you are signed in. The program was trying to upload the folder after every session with a key the site does not accept, so it failed every time and showed an error.
- A session the site refuses is dropped instead of blocking the queue forever; a network failure still keeps it and retries.
- Settings are written safely when the window and the counter save at the same moment.
- With two games open at once the window shows the newest one, and the recent list stays at 200 rows.

# Version 2.4: your friends see you are playing

- While a game is running the program sends one short signal to the site, and one more when the game closes. The site shows a green dot next to your name with the game you are on, on your profile and on the players list.
- The signal goes at most once every two minutes, so it costs almost nothing from your data.
- If the program stops without saying goodbye (a crash, a closed laptop, a power cut), the dot disappears on its own three minutes after the last signal. Nobody stays green forever.
- Everything else works the same: playtime, save uploads, the theme from your account, and the self-updater.

# Version 2.3.1: the program updates itself

- There is an update check inside the program now. It asks GitHub for the newest published version at most once every 30 minutes, and it does not touch the network when it does not need to.
- The version line at the bottom of the window (`v2.3.1 · update`) is a button. Click it and it tells you whether a newer build exists or you are on the latest one.
- When a newer build exists, the program shows its version and what changed, and you decide whether to update. It downloads the new exe, checks its size and SHA-256, replaces itself and opens again.
- Your settings, your PC key and your theme are not touched during an update, because all of them live outside the exe.
- If the download or the swap fails, the old build stays exactly as it is and the window says plainly that the update did not go through.

# Version 2.3: sharper game detection and save folders on their own

**Game detection**

- Not every fullscreen program counts as a game any more. The tracker recognizes a game by:
  1. it being inside a launcher library (Steam, Epic, GOG, Ubisoft, Rockstar, EA, Battle.net, Xbox),
  2. its exe being a known game executable,
  3. game engine markers inside its folder (Unity, Unreal, Steam).
- A fullscreen video, a media player or a browser is not counted as playtime.
- If a game is still missed, the game detection screen has a switch that counts any fullscreen app as a game, and you can add the game's folder in the settings.

**Save folders**

- The program now finds the save folder by itself: Documents, My Games, Saved Games, AppData (Roaming / Local / LocalLow), Steam user data, and inside the game's install folder.
- It picks the folder that holds real, recent save files (sav / save / profile and similar), and it does not guess when it is not sure.
- The new game detection screen (at the bottom of the window) shows the libraries it found and how it recognized each game.

The theme still works the same way: the program takes your account theme from the site.

# Version 2.2: the program uses your site theme

- The program has the same ten themes as the site, with the same colors: dark, light, glass, midnight, forest, sunset, ocean, paper, graphite, neon.
- The theme you picked on the site is the one the program uses. It reads your account theme when it starts, and if you change it on the site while the program is running, the program changes within seconds without a restart.
- A small line in the settings shows the current theme and whether it is in sync with the site.

The file name stays `GameLockerTracker.exe` so the download link keeps working.

# Version 2.1: the new name

- The program is called Checkpoint now, like the site: window title, tray icon and the heading inside the window. The version number is shown at the bottom of the window (v2.1) so you can tell which build you are on.

The file name is still `GameLockerTracker.exe` so the download link keeps working.

# Version 2.0: a real program with a window

- The program is a real program with a window now, not a script: one file, `GameLockerTracker.exe`, that you double click, with no Python and no black console window.
- The window has: connection status (connected / needs a key), the game running now and its time, today's time on this PC, the last 6 sessions, the PC key field with a test connection button, and "Open with Windows" (optional).

Same as before: it finds the game by itself, starts counting when the game opens, and sends one session with its hours to the site when the game closes. If the network is down, the session waits and uploads on its own.

Setup: download the exe, get a key from the site settings, paste it, click save. Details are in the README in this folder.

Note: on first run Windows may warn that the publisher is unknown: More info, then Run anyway. The file is built on GitHub from the program's own source.
