# Checkpoint

A small site for PC players: keep your game save files in one place, track what you finished and how long you played, and find people to play with.

Live site: https://belalshinog44-jpg.github.io/game-vault-v2/

The site itself is in Arabic. The docs in this repo are in English.

## What the site does

Not a store, and not a big platform. A simple place for three things.

**Save files.** Every PC game has a file with your progress, and that's the file you lose when the machine gets formatted or the game gets deleted to free up space. You upload it, write its name, a short description and your play hours, and set who can download it: your friends only, or anyone. So if a friend is stuck at a hard part in a game you finished, he downloads your file and continues from where you got to instead of starting it over.

**Your games.** Mark a game as finished, as on your wishlist, or as online and you play it with people. Rate it with stars and write what you think of it. The site checks the Steam price of every game on a wishlist twice a day and puts a notification in the bell when one drops. Games with no Steam page are skipped.

**People.** A "Looking for players" page shows who's playing the same game and wants people to play with, with the contact they put there themselves. Profiles show playtime, the save files someone uploaded and their posts. Posts work like any social place: you write, you vote on what you like, and you comment on what you don't.

## Why I made it

The idea came from something missing. Save files get lost between formats, Windows reinstalls, and games deleted for space, and when you come back to a game months later you don't remember where you stopped or where the file went. And there was no one place to see what you and your friends are playing and what you've finished. So instead of keeping on telling myself I wish something like that existed, I made the thing itself.

I play on PC myself, and I know that when a player finishes a big game he likes someone to know he finished it. The site does that in a simple way: badges that show up on their own based on your real activity and your playtime, not something you buy or pay for.

## How it was made

One person made this site, me. No company behind it, no team, no funding. I picked the look, the features and the name, and AI (Instinct) helped me write the code and fix the bugs. The Windows playtime tracker was made the same way.

The name comes from games: the point you save at, and if you lose you go back to it. The site is the same idea, a place to come back to.

## Signing up

Username and password, that's it. No email, and no phone number or date of birth. Pick a name, set a password of at least 6 characters, and you're in. Everything on the site goes by the name you chose.

Because there's no email, there's no automatic password recovery. If you forget the password there's no button that sends it to you: message me and I'll take a look, and if there's no way to confirm the account is yours, the honest answer is a new account. The login screen says the same thing.

## Privacy

No email at signup, and no personal tracking. No analytics tools that put code on you and follow you across other sites, no ads, and no selling data.

One thing, so it's complete: the site counts visits. When someone opens a page, it records on its own the time of the visit, which page was opened, the link it came from, and the browser type. No name, no IP address is stored, and nothing that ties a visit to a person. That log is only written, and nobody can read it from the site. Its aim is one thing: to know how many people are coming to the site, so I know whether it's working.

## Where your data is stored

Accounts, posts and small files are stored on Supabase, and large save files on Backblaze B2. Nothing is sent to anyone else.

You set who sees each save file. "Friends only" means only your accepted friends can download it, and "Anyone" means anyone inside the site can download it. Any file you delete is gone right away. Want your whole account deleted? Ask me and I'll delete it.

## The playtime tracker

A small Windows app. You open the game, the app starts counting, and when you close the game it sends the session to the site, so your playtime shows on your profile without you counting anything yourself. It can also upload the game's save file after the session if you set it up that way. It connects to your account with a key you get from Settings on the site, never asks for your password, and runs in the background. While a game is running it also tells the site, so your name shows a green dot with the game you are on. If it stops without saying goodbye, the dot clears itself after three minutes.

Source is in `desktop/gametracker.py`; GitHub Actions builds it into an exe and publishes it on the releases page.

## Status

Beta, and the site says so next to its name. Something might be off, a page might be slow, a game cover might be wrong. If that happens, write a post on the site or tell me. Every change is logged in [CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE).

Made by one hand in Mansoura.
