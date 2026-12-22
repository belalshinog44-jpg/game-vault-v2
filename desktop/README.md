# Checkpoint playtime tracker (Windows)

One file, no installer: `GameLockerTracker.exe` counts how long you play each game on your PC and sends that time to your Checkpoint account. It needs no Python and no admin rights.

The time it sends shows up on your profile on the Checkpoint site: <https://belalshinog44-jpg.github.io/game-vault-v2/>

## What it does

- **Finds the game by itself.** When a program opens, the tracker decides whether it is a game by checking your launcher libraries (Steam, Epic, GOG, Ubisoft, Rockstar, EA, Battle.net, Xbox), a list of known game executables, and game engine files inside the folder (Unity, Unreal, Steam). A random fullscreen window is not counted as a game. If one of your games is still missed, the game detection screen has a switch that counts any fullscreen app, and you can add the game's folder yourself.
- **Counts the session.** It looks at the running programs every few seconds and starts counting when a game opens. Sessions shorter than 30 seconds are dropped. If the same game reopens within 90 seconds, it continues the same session instead of starting a new one.
- **Sends the session to your account.** When the game closes, the session (game name, start, end, seconds) goes to the site with your PC key, so the playtime lands on your profile.
- **Works offline.** If the network is down, sessions wait in a local queue and upload on their own once the connection is back. Closing the program does not lose them.
- **Shows the save folder.** The tracker finds the game's save folder on its own (Documents, My Games, Saved Games, AppData Roaming / Local / LocalLow, Steam user data, the game's install folder) or you pick the folder in the window, so you know where the files are. Uploading a save file is done from the game page on the site, where you are signed in.
- **Follows your site theme.** All ten site themes are built in. The one you picked on the site is used by the program, and it changes while the program is running.
- **Tray and autostart.** The minimize button sends the window to the tray and the tracker keeps counting. "Open with Windows" starts it with the PC.

## Install and run

1. Download `GameLockerTracker.exe` from the latest release on this repo (tag `tracker-v2`).
2. On the site: open your profile, then Settings, then playtime tracking, then create a new PC key. Copy the key; it starts with `gl_`.
3. Run the exe. Windows may say "Windows protected your PC" because the file is not signed with a paid publisher certificate: click More info, then Run anyway.
4. Paste the key into the PC key field and click Save. The status line should say the connection works.
5. Leave it running and open a game. When you close the game the time shows in the program, and a moment later on your profile.

There is nothing to install and nothing to set up outside the program. Keep the exe wherever you like. It keeps its own files in `%LOCALAPPDATA%\GameLockerPlaytime\`:

| File | What it holds |
| --- | --- |
| `config.json` | Settings, theme and your PC key |
| `queue.json` | Sessions waiting to upload |
| `history.json` | Recent sessions shown in the window |
| `active.json` | The session in progress, so a crash does not lose it |
| `tracker.log` | Log, rotated at 1 MB |

Set the `GAMELOCKER_HOME` environment variable to use a different folder.

## Settings and the PC key

Everything is in the program window: the PC key field with Save and Test connection, the "Open with Windows" checkbox, the save folder picker for the game that is running, the game detection screen, and the version line at the bottom.

The PC key is the only link between the program and your account. You create it on the site and paste it into the program, and it is stored in `config.json`. Each PC gets its own key. Revoking a key on the site stops uploads from that PC, and you can create a new key for another computer.

## Self-update

The version line at the bottom of the window (`v2.3.1 · update`) is a button.

- At most once every 30 minutes, the program asks GitHub for `version.json` from the `tracker-v2` release and compares it with its own version. Clicking the version line checks right away.
- If there is a newer build, the program shows its version and what changed, and you choose whether to update.
- On update it downloads the new exe, checks its size and SHA-256 from `version.json`, replaces itself and opens again. Your settings, PC key and theme are not touched, because they live outside the exe.
- If the download or the swap fails, the running build stays as it is and the window says the update did not go through.

## If a game is not counted

- Open the game detection screen in the window: it shows the launcher libraries it found and how it recognized each game.
- Turn on the switch that counts any fullscreen app as a game, or add the game's folder.
- Read the log at `%LOCALAPPDATA%\GameLockerPlaytime\tracker.log`.
- Check the key: the site Settings page shows whether a key was revoked.

## Build

The exe is built by GitHub Actions from `desktop/gametracker.py` (see `.github/workflows/build-tracker.yml`) with PyInstaller, and published on the `tracker-v2` release. The program is free, and the source is in this repo.
