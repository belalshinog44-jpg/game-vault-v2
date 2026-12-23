# Changelog

Every change to the site is logged here with its date, newest at the top. Dates are Cairo time. Things that don't make a difference to you as a visitor aren't listed, like reordering code files and cleaning up old file versions.

## 2026-12-23 (Wednesday)

- The game tag on a post sits inside the card under the title now, instead of hanging off the left edge.
- A picture in a post shows up now: it appears on the post page and as a small thumbnail on the card in the list, instead of an empty grey box.
- Posting a picture works again: a post with a picture was being refused with a permission error, because every picture was saved under the same key in the database, so the second one collided with the first and the database turned it down. Each post now keeps its picture under its own key.
- A reply now shows who it answers: it sits under that comment, indented one level, with a small strip at its top saying «رد على فلان» and a cut of what they wrote. Tapping the strip takes you to the original comment.
- Replies stay one level deep: a reply to a reply keeps the same indent, and its strip names the person it actually answers.
- The up and down arrows are two separate buttons with a gap between them, instead of one joined unit, on the post list and on a post.
- The buttons under a comment are smaller now, so the comment text stays the loudest thing in the row.
- Every post in the list and every comment now sits in its own rounded frame instead of being split by a thin line.
- Buttons on a post and its comments now share one frame: the up and down arrows, the reply arrow, the comment count and the delete X all look the same, in the same size, everywhere on the site.
- Replying to a comment happens in the one writing box under the post: it tells you which comment you are replying to, and you can cancel the reply from the same box. No second box opens inside the comments.
- The post page and its comments are laid out again: the post text shows under the title, and each comment is one tidy block, with the picture, name and date on one line, the comment under it, and one row for the vote and the reply.
- The posts list is laid out the way you asked: the poster's small picture at the top right, the title in a big line next to it (cut off if it runs longer), the first line of the post under it in small type, then the up and down arrows with the comment count beside them.
- A post page opens with the poster's picture and exact name in small type at the top right, the title big, the post text in a middle size, a thin line where the text ends, and the up and down buttons under that line a little smaller than the ones on the list.
- Each comment shows the picture and exact name small at the top right, the comment in a clear font, the up and down arrows, and an arrow button that opens the reply box.
- The «البوستات» tab at the bottom has a posts icon instead of a house.

## 2026-12-22 (Tuesday)

- A game page shows the first two reviews; tapping the «الآراء» header opens the rest and tapping it again closes them. The number stays on the header.
- Covers on the games page and on a game's page are sharp now: they come from Steam at a much bigger size than the small picture before, and a game with no picture there keeps the old one.
- The game page reads like a Letterboxd page: the picture across the top, your rating out of five stars, «لعبتها» or «اتفرجت عليها», one box for your review, and the reviews under it.
- A game card now shows the whole cover picture instead of a strip cut out of the middle of it.
- The Settings button is off the profile page: the gear at the top already opens it, so the profile is one button instead of two.
- The Friends tab on your profile lists your friends now: picture, name and username, and a tap on the row opens their profile. Remove is on the row itself, and an empty tab says «لسه مفيش أصدقاء» instead of showing nothing.
- The small line at the bottom of the page now sits at the bottom of the screen when there is little on the page, instead of floating in the middle. On a long page it stays after the content.
- Posts have a new shape: one calm list with a hairline between posts, the vote column on the side, a two-line title and one quiet line of details under it. A small picture shows only when the post has one.
- The post page is rebuilt the same way: title, author, body, picture, one action row, then the comments with a single box at the bottom.
- The new-post sheet is three things: a title, a body, and one row with the game picker and the picture button, then one button to publish.
- The share-profile button on other people's profiles is gone.
- Picking a theme now changes the page straight away instead of after the sheet closes.
- A profile link now opens the right profile: a link with a username in it looks the name up first, instead of opening an empty profile page.
- File sizes read the right way round everywhere now: the image and file preview in the new-post sheet, the file line on the upload sheet, the attachment button on a post and the file space row all show «6 KB» instead of «KB 6».
- The feed row got tight: it is only as tall as the post needs, the vote arrows and the score sit together inside the card with room from the edge, the score shows its sign in the right place, and the author, age and comment count read as one small line instead of floating pills. A post with a picture gets a fixed small thumbnail on the side.
- The post list reads like a feed now: one compact row per post, the title first, the author, age and comment count under it, votes on the side, and a small picture when the post has one. Tap the row to open the post.
- On a game page the cover fills the width of the screen, and tapping it opens it full screen like a post image.
- Save files are one compact row each now: the save name and its game. Tap a row to see the size, date, play hours and the buttons; one row opens at a time. The game page list matches.
- The long hash line is gone from save cards.
- A save with no known size no longer shows a «0 B» label.
- Replying to a comment no longer leaves two comment boxes on screen: the bottom box steps aside until you send the reply or close it.
- Post images keep their detail: they are saved at a higher resolution and quality.
- Tapping an image opens it full screen, with zoom and a close button.
- Content from a deleted account no longer shows: posts, comments, reviews and notifications from a player whose account is gone are hidden.
- Deleting a post from its own page closes that page, instead of leaving the deleted post on screen.
- Archived save files stay reachable from your profile, in an «Archived» section with a restore button.
- File sizes and times read in the right order in Arabic («59 KB», not «KB 59»).
- The «share profile» button is gone, and sign out moved into Settings, so the profile page is one less button to scan.
- English mode got the details too: times, playtime, device keys, badges, the brand name and the download label all read in English, not a mix.
- Settings is one tidy window now: sections down one side, and only the settings for the chosen section on the other, so nothing sits crowded on top of everything else.
- An Arabic/English switch for the whole site, on the sign-in screen and at the top of Settings. It remembers the choice on your device, and Arabic stays the default.
- Playtime app 2.4.1: the update now opens the new build after the old one closes, so the program no longer ends up closed after updating itself.
- Playtime app 2.4.1: a session that ended without a clean close (a crash or a power cut) is counted to its last signal instead of counting the time the program was closed.
- Playtime app 2.4.1: the app no longer tries to upload the save folder by itself; that never worked. Save files are uploaded from the game page on the site.

- Settings now has a single form for suggestions or complaints. It sends an email and keeps a private copy.
- If a save file is still over 6 MB after compression, you can request an exception. An approval covers one upload for that player and game.
- «بيلعب دلوقتي»: نقطة خضرا جنب اسم اللاعب وهو بيلعب، ومعاها اسم اللعبة، في البروفايل وصفحة اللاعبين. لو البرنامج قفل أو الجهاز نام، النقطة بتختفي لوحدها بعد ٣ دقايق.
- إشعار في الجرس لما سعر لعبة في قائمة أمنياتك ينزل على ستيم. الموقع بيبص على الأسعار مرتين في اليوم، والألعاب اللي ملهاش سعر على ستيم بتتخطى.
- برنامج وقت اللعب 2.4: بيبعت للموقع إنك بتلعب دلوقتي، وبطّله لما تقفل اللعبة.
- Search on the games page got smarter, and the surface got calmer: narrower cards, less detail.
- The search field now types Latin left to right, like any search field you're used to.
- Old images and file versions that had piled up in the site files were removed, so the site loads lighter.
- The write-up about the site and this changelog now live here on GitHub, in README.md and CHANGELOG.md, instead of as separate pages on the site.
- MIT license for the project, so the code is open for anyone to read.

## 2026-12-21 (Monday)

- New look: calmer surface, smaller bottom bar, and the + post button moved up into the header.
- A title field for posts, and the ten themes are back.
- Mobile fixes: the bottom bar was cutting the end of the page, scrolling on the game page, and the save files card.
- Playtime app 2.2: it uses the site's themes (all ten), the theme you pick syncs with your account, and the window opens at the height of the content without getting cut.
- App 2.3: game detection is more accurate (launchers and engines, plus a known list), save folders are detected on their own, and there's a screen showing what it found.
- App 2.3.1: the app updates itself (checks for the update, downloads it, replaces itself safely).
- A private visit counter, counting visits with nothing about the visitor.
- One build at a time on GitHub, so the release files don't get mixed up.

## 2026-12-18 (Friday)

- The site was named Checkpoint.
- Save files over 6 MB are stored on Backblaze B2 instead of being rejected.
- "Looking for players" page instead of chat, and contact methods moved to the profile.
- Ten themes from one button, and a skeleton loading look.
- Playtime: a key per device, and per-game hours on the profile and the game page.
- A real Windows app with an interface, built into an exe at build time.
- Reddit-style posts: votes, nested comments, sorting.
- Discord-style profile: banner, picture, tabs, and badges with six levels.
- A tour for a new visitor.
- Login is username and password only, no email.
- Game cover images reviewed one by one on Steam.
- Fixes in the dialogs, scrolling, the bottom bar, and playtime that was being counted wrong.

## 2026-12-13 (Sunday)

- Version seven on Supabase: chat, save files on the profile, and choosing who can download the file.

## 2026-12-10 (Thursday)

- Updated version (v5): improvements to the look, the tabs and save files.

## 2026-11-27 (Friday)

- First version of the site: game list, sign up and login, save files, friends, posts, ratings.
