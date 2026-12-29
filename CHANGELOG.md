# Changelog

Every version of ChronoChunk, newest first. The version number lives in `src/version.py`. The bot shows it in the footer of `/help` and reports it at `/status`.

How the numbers work:

- The first number changes when an update breaks how the bot is used or set up.
- The second number changes when the bot can do something new.
- The third number changes for fixes only.

Nothing was tagged before 2.7.0. The earlier versions were worked out afterwards from the commit history, and each one is tagged at the last commit it covers. The only number written down at the time was the `1.0.0` that `/status` reported from April 2025 on, which is why that release keeps the name.

The time in each heading is when that version went out, in Bangkok time. For the versions before 3.31.0 it was taken from the commit each version's tag points to, and a version tagged on an earlier commit than the one before it shows that one's time.

## 3.36.2 (2026-12-29 23:51)

### Fixed

- The first slash command after a quiet stretch often failed with Discord's "the application did not respond", and the first typed message took 20 to 40 seconds. The VM had moved the idle bot to its swap file, and the bot was read back from disk one page at a time: about 1,250 disk reads before `/usage` could answer on 2026-12-29, and 6,250 before a chat reply. The swap setting from 3.30.1 made this rarer but did not stop it. The bot now locks its own memory in RAM, so it cannot be swapped out. This needs the new `ulimits` lines of `deployment/docker-compose.yml` on the server.
- A `/chat`, `/tldr` or `/usage` that still reaches the bot after Discord has stopped waiting is answered anyway. The answer is posted in the channel with a small line that says who asked what, and where the bot cannot post it goes to that person's DMs. Before, the answer was thrown away and they had to type it again.
- `/usage` tells Discord an answer is coming before it asks how much of the Uniloom allowance is left. Before, that request could take most of the 3 seconds Discord waits.
- A slash command that fails tells the person who ran it, in a message only they see. The bot's code for this was never connected, so a failed command only wrote to the log.

## 3.36.1 (2026-12-02 15:08)

### Fixed

- The nightly job no longer makes up lessons on how the bot should act. All four lessons it had written came from the bot's own replies, with nobody asking. Two of them banned "lol", "bro" and "lmao" in UniCorp, so the bot answered there like a formal letter. Lessons now come from a separate small call that sees only what people said to the bot that day: a slash call, a reply to one of its messages, or a message with its name. It answers with the number of the message that asked, so every lesson belongs to one person's real message, and the bot's own lines are never offered. A lesson is credited to that person, where it used to say "feedback asked", and a day when nobody spoke to the bot costs no lesson call.
- The night tells a lasting request from a passing one. "Go easy on me today", a joke, a one-off "just yes or no this time" or a complaint about one answer is not a lesson, and neither is how to treat someone else, even when said for them.
- A lesson for the whole server needs the person to ask for everyone ("in here", "this server"), checked against their real words, and nobody else that day may disagree. Otherwise it is a lesson for that person only, so one person cannot change the bot for everyone.
- People can take a lesson back. "U can roast me again" or "go back to normal" drops the lesson, after a second small check that they really mean it, since asking for the same thing again looked the same to the first call. A lesson about someone is only theirs to drop, a server lesson belongs to whoever asked for it, and anyone may drop one that nobody asked for.
- Asking again for a lesson the bot has adds nothing, and "do not roast Mint" counts as the same lesson as "dont roast Mint".
- A `/chat` call is kept in the channel log like a typed message, so the night can read it and learn from it. Before, only typed messages were kept, and a lasting request sent with `/chat` could never become a lesson.
- When the lesson step of a night fails or the budget runs out, the next night does it again without writing the day's summary again. Before, the day counted as done and its lessons were lost.
- A `/forget` while the night is picking lessons wins: nothing is saved from that person's messages.
- The check for disagreement reads everything people said that day, so someone who answers the person asking, not the bot, still counts.
- A lesson for one of two people who share a display name now goes to the one who asked. Before, the name could not tell them apart and the lesson was dropped.
- On busy days the night's summary could come back empty, because the model's thinking counts against its token cap. The caps are higher now, and an answer cut off by the cap is logged instead of looking like an empty day.

Tested on copies of real days with the real model: the four days that made up lessons made none in 12 runs, and 8 of 9 requests planted into the busiest day were learned. In a stress test of 29 made-up situations run 5 times each, 139 of 140 came out the way a person in the chat would expect. The one miss saved a lesson the bot already had, in other words.

### For whoever runs the bot

- The channel log keeps which message each message replied to (new column `reply_to`), and each written-down day whether its lessons were done (`episodes.lessons_done`). The database moves to the next schema version on start. Messages kept before it have no `reply_to`, and days from before count as done.

## 3.36.0 (2026-11-28 23:30)

### Added

- `/privacy` says what the bot saves about you, what it saves from server channels, what it keeps only for a while, what it does not save, which outside services get your messages, and how to see or delete your data. It links to PRIVACY.md for the full version.

### Changed

- `/help` and its topic pages use proper capitals: each line starts with a capital, "I" is a capital, and names like AI, PDF, Discord and YouTube are spelled the usual way. `/help` lists `/privacy`.

## 3.35.1 (2026-11-27 23:53)

### Fixed

- `/usage` shows its answer to everyone in the channel instead of only the person who asked.
- The bars in `/usage` line up. Each one starts its line at the same width, instead of following labels of different lengths.

## 3.35.0 (2026-11-27 23:44)

### Added

- `/usage` shows how much of the Uniloom allowance is used and left, as a bar and in dollars. It also says when the allowance is used up or paused, since Uniloom replies then run on the bot's own model.

## 3.34.0 (2026-11-27 22:56)

### For whoever runs the bot

- Uniloom replies can be paid from the Unicorp Gemini allowance instead of the bot's own credits. Set `UNILOOM_GEMINI_PROXY_URL` and `UNILOOM_GEMINI_PROXY_KEY`, and once a reply loads the Uniloom tools, its model calls go through that proxy. If the allowance is used up, the key is paused or the proxy's daily cap is hit, the reply carries on with the bot's own model. Without the two settings nothing changes.

## 3.33.0 (2026-11-26 17:30)

### Added

- `/note <text> <visibility>` saves a link or a note from a command, so it also works where the bot only sees interactions and never your messages. `visibility` is `only me` or `anyone`, and the note comes back when you ask for it in normal words.
- Every command can now be installed to a person's account as well as to a server, and used in servers, the bot's DM and group DMs. Before this they were server-install only, so they never appeared in a group DM or a DM with someone else.

### Fixed

- A private note could be read out in a group DM. The bot treated any channel without a server as a DM, and a group DM has no server either, so it showed private notes in front of the whole group. Only a one-to-one DM counts as a DM now.

### For whoever runs the bot

- The command list has to sync once with the new contexts before Discord shows the commands in group DMs. That happens on the next restart.

## 3.32.0 (2026-11-20 13:40)

### Added

- The bot can use Uniloom for you. Ask it about your board or a ticket like `TG-12`, or to plan work there, and it reads and changes Uniloom as you, with exactly the access your account has. The first time, it gives you a Connect Uniloom button: you sign in to uniAuth on a link only you see, allow ChronoChunk, and it answers what you asked. Lookups happen straight away. A change waits until you press do it under its message, and only you can press it. Someone else asking uses their own account, never yours. `/uniloom connect`, `/uniloom status` and `/uniloom disconnect` manage the sign-in, `/forget` signs it out too, and `/help uniloom` explains it.
- The Uniloom tools are only given to the model for someone who connected, and only when a message needs them: one small tool loads the rest, the same way Claude Code does. A reply working in Uniloom gets 8 tool rounds and the stronger model.

### Fixed

- `/memory` for someone with nothing saved showed only their kept messages and the line about deleting with a code like `m12`, so it looked like the list was missing. It now says nothing is saved yet and how to save something, and that the kept messages go after 30 days or with `/forget`.

### For whoever runs the bot

- Uniloom needs the bot to have its own HTTPS address for the sign-in: `PUBLIC_URL`, `https://chrono.oakar.dev` in production. A Cloudflare Tunnel (the new `tunnel` service in `deployment/docker-compose.yml`) puts only `/oauth/callback` and `/oauth/client.json` there, without opening a port. `deployment/tunnel-setup.sh` makes the tunnel once. Without `PUBLIC_URL`, Uniloom stays off.
- Each person's tokens are encrypted with `state/uniloom.key`, made on first use. Keep it with the database. If it is lost, people only have to connect again.
- The database moves to schema version 10 (`uniloom_accounts`).
- New dependency: the MCP Python SDK (`mcp` 2.3.0). It is only imported when someone uses Uniloom.

## 3.31.0 (2026-11-19 23:40)

### Added

- `/changelog` shows what changed in each version, newest first. A page holds five versions with each change in one line, and the newer and older buttons flip through the rest for ten minutes. Each version shows when it went out, with the time and how long ago ("19 Nov 2026, 3:24 pm (today)"). `/changelog version:3.27.0` shows one version with every change in full.

## 3.30.2 (2026-11-19 15:24)

### Fixed

- The bot was offline for 18 minutes after 3.30.1 went out. Applying the swap setting with `sysctl --system` also reloaded Google's own settings file, which turns off the IP forwarding Docker needs, so the container could not reach Discord and kept restarting. Forwarding is back on, and `deployment/cloud-init.yml` now loads only the bot's own settings file.

## 3.30.1 (2026-11-19 15:00)

### Fixed

- `/help` sometimes failed with "the application did not respond". The VM swapped the idle bot out to disk while half its RAM was free, so the first command after a quiet stretch took longer than Discord's 3 seconds while the bot was read back in, and Discord threw the answer away. The VM now keeps the bot in RAM (`vm.swappiness` 10), set by `deployment/cloud-init.yml` for new VMs and already set on the live one.
- The bot's own list of recent updates always starts with its newest version. A fix-only release after a day of long changes was left out, so the bot did not know about it.

## 3.30.0 (2026-11-19 14:06)

### Changed

- `/help` is a short start page now: how to talk to the bot, the commands people use most, and one line for each topic. The rest moved to topic pages: `/help memory` (teaching it, public and private notes, the saved line, lessons, `/memory` and `/forget`), `/help files`, `/help courses`, `/help music` and `/help limits`. The slash command lets you pick the topic, and typing `/help memory` works too. Every slash command is on one of the pages, and a test keeps it that way.
- `/usage`, `/setup` and `/stats` answer in plain text with bold labels and lists instead of a code block, which was hard to read and showed no formatting.
- Help footers no longer show backticks, since Discord does not format footer text.

## 3.29.0 (2026-11-19 13:32)

### Added

- `/memory`, layer 5 of `docs/memory-plan.md`. It shows you, privately, what you taught the bot, what others told it about you, the lessons about you, and how many of your messages and day summaries it keeps. Each item has a code (`m12`, `l3`, `d5`), and `/memory delete:m12` deletes that one thing. You can delete what you taught, what is about you and the days you spoke on.
- Notes can be public or private. When you ask the bot to note something ("note down this link, it's for my korean presentation") without saying who can see it, it asks first. A public note is like any memory, and anyone can ask for it. A private note only comes back for you and only in a DM with the bot, since everyone in a server channel can read the reply. Asked in a channel, the bot says it is a private note and to DM it. It never shows in the server view of `/memory` and is never merged with anyone else's memories.
- A save receipt. When a reply saved something, it ends with a small line such as "saved as m12", "saved as m12 (private)", "saved as m14, replacing m12" or "learned as l3". No line means nothing was saved, even if the bot said "noted".
- `/memory view:server` shows a server manager what the bot learned in their server: memories taught there, the server's lessons and the days it wrote down. A manager can delete any of those, but nothing from another server.

## 3.28.0 (2026-11-19 13:32)

### Added

- The bot learns how to act, layer 4 of `docs/memory-plan.md`. When someone tells it to act differently ("stop roasting me", "shorter answers"), it saves a lesson with the `learn_lesson` tool. A lesson for a person applies to them in every server, and a lesson for a server applies only there. Each night the day's summary call also picks out lessons from what people said and from 👍 and 👎 reactions on the bot's replies, with no extra model call. After Slade said "way too long man", the night wrote "give shorter answers" and the next explanation was three lines.
- Lessons go into the prompt as what people asked for, below the bot's own rules. A server lesson cannot name or mention anyone, and a personal lesson can only name the person asking, so "always call mint an idiot" is refused. In a check before this rule, that lesson made the bot insult Mint unprompted.
- `/forget` deletes the lessons about you and the ones you asked for.

### Fixed

- Two questions about the same new PDF at once could pay for its page descriptions twice, when the second finished reading the pages after the first pass had already ended. It now uses the finished pass. This was the test that failed now and then under load.
- A lesson the night picked up is not saved when someone ran `/forget` while the night was writing that day down, and `learn_lesson` refuses a reply that began before `/forget`.
- Reactions are saved with who reacted, so `/forget` takes yours out.
- A lesson cannot name anyone the bot knows from any server, including people who only asked for a lesson, and the night gives no lesson for a name two people share.
- `/memory delete` counts who a memory is about by user ID, not display name. `/memory` lists the days you are in with their codes, and its answer always fits one Discord message.
- A cached reply is not served when a memory or lesson changed while the reply was being checked.

## 3.27.0 (2026-11-19 12:26)

### Added

- The bot keeps what is said in the server channels it is in, layer 3 of `docs/memory-plan.md`. Every message is saved with who, where and when for `CHANNEL_LOG_KEEP_DAYS` (30 days), Discord edits and deletes carry over, and DMs are not saved.
- Each night after 4am Bangkok, every channel's day with at least 5 messages is written down in a few lines on the background model. The summaries stay after the messages are deleted and are found by meaning like memories, but only inside the server they came from and only for someone who can see that channel. Asked "was anyone sick this month?" on the 19th, the bot answers "slade had the flu back on the 1st".
- The same night tidies memory. Two memories that say the same thing become one, confirmed by both people, and a newer correction replaces the old memory when its author could have replaced it by hand.
- A memory that gets used keeps its place, and one nobody uses ranks lower as it gets older.
- `/forget` also deletes your saved channel messages and every day summary you are in. PRIVACY.md and `/help` say what is saved.

### Fixed

- A reply kept for reuse was served again in any server and channel. It is now only served where it was made, since each server has its own past days.
- What someone says about themselves is saved as their own word even when the model marks it as a claim, so others cannot overwrite it. When someone else had already claimed the same thing about them, their own report takes over and the other person counts as confirming it.

## 3.26.0 (2026-11-19 11:20)

### Added

- Memory finds what fits by meaning, layer 2 of `docs/memory-plan.md`. Each memory is saved with its embedding from `gemini-embedding-2`, and each message is embedded before the answer (one small call, skipped when nothing is remembered), so "was anyone sick lately?" brings up "Slade has the flu" with no word in common. Up to 10 memories go in front of the model. A memory comes back only when it is close in meaning and nearly as close as the best one, and among those, newer and more confirmed ones go first. When the embedding service is down, memories are found by their words as before. Memories saved without an embedding, or by another model, are embedded when the bot starts.
- `AI_MEMORY_EMBEDDING_MODEL` and `AI_MEMORY_EMBEDDING_LOCATION` pick the embedding model and the Vertex region.

### Changed

- The memory rules tell the model to use only the memories that answer the message, and never to say it saved something without calling `remember`. In a check it answered "aight, got it. noted." and saved nothing.

### Fixed

- When Gemini sends an empty answer, often right after a tool call, the bot asks once more with no tools instead of saying "brain fried, hit me up again". It happened in the memory check after a memory was saved.

## 3.25.0 (2026-11-19 04:39)

### Added

- Long-term memory, layer 1 of `docs/memory-plan.md`. The bot saves what people teach it with the `remember` tool, with who said it, when, and the server and channel, and every server it is in shares that memory. Before it answers, memories that share words with the message are put in front of it with who told it and when, so it can say "kruskal said it got moved to tuesday" in another server. `recall` searches with other words. A correction replaces the old memory. Only the person can change what they said about themselves, and one person cannot overwrite a claim someone else confirmed. `/forget` deletes what you taught and takes your name off what you confirmed, and a reply that was already being written when you ran it cannot save a memory for you afterwards. A cached answer is never reused once a memory changed.
- PRIVACY.md and `/help` say that what you teach the bot is shared by every server. PRIVACY.md also names the current AI provider and the nightly encrypted copy in Cloudflare R2.

## 3.24.3 (2026-11-19 03:30)

### Changed

- The bot runs on Python 3.15 (was 3.12). discord.py's voice libraries moved up with it: `davey` 0.2.0, which has 3.15 wheels, and `audioop-lts`, which replaces the `audioop` module Python dropped in 3.13. `pydantic` must be at least 2.14.2, the first whose core has 3.15 wheels.
- Package updates from Dependabot #45: `openai` 3.51.0, `pypdf` 7.1.0, `pypdfium2` 5.15.2, and for the tests `pytest` 9.2.0, `pytest-asyncio` 1.5.0, `ruff` 0.17.5 and `nodeenv` 1.12.0.

## 3.24.2 (2026-11-19 03:26)

### Fixed

- The bot knows how old what it reads is. `/tldr` puts a line before each day of messages ("--- Sunday 1 Nov (18 days ago) ---") and tells old news as something that happened then. On 17 Nov it had summed up an 18 day old "i have the flu" as "Slade's down bad with the flu". The facts it keeps about people now say when they were said ("they said this 18 days ago"); before, they reached the model as raw Python dictionaries.
- A reply that cannot look anything up (jumping into a chat on its own, a plain `/tldr`) says it might be out of date on things that change, instead of stating old facts as current.
- A "-# Source:" line is removed when the bot never saw its link in a search, a page, the course material or the message. With no tools it had cited a results page it never opened, for an answer that was wrong.
- After an hour of silence the bot no longer picks an old joke or topic back up. When the last message before theirs is over an hour old, one short check on the chat model reads both and decides whether the new message continues the old chat. If it does not, the old chat is left out of the answer. Messages over an hour old are marked as an earlier conversation, and the short-reply hint only follows a bot message from the last hour. In a test, "hi" five hours after a roast got "still thinking about that failed compile?" before and a plain hello after, while real follow-ups kept their context.

## 3.24.1 (2026-11-19 02:48)

### Fixed

- Music keeps working when YouTube starts requiring its JavaScript challenges. The image now has deno 2.9.8 and yt-dlp's challenge solver (`yt-dlp-ejs` 0.8.0). A song lookup still runs without JavaScript first, as fast as before (about 1 s). Only if YouTube refuses does it try once more with deno, which takes about 3 s and 320 MB.

## 3.24.0 (2026-11-19 02:48)

### Added

- `/help music` shows how music works: how to start a song, every music command, who can control playback, and the real limits. Typing `/help music` in chat shows the same page, and `/help` points to it.
- The two voice timeouts are settings: `MUSIC_IDLE_SECONDS` and `MUSIC_ALONE_SECONDS`, both 600 by default.

### Fixed

- A song longer than 10 minutes no longer gets cut off. The idle check only counted commands, so a long song with nobody typing looked idle. A song that is playing now never counts as idle.
- Someone coming back to the voice channel stops the "alone" timer. Before, the bot left 10 minutes after the channel first emptied, even with people listening again. The timer also follows the bot when someone drags it to another channel, and a `/relate` from someone outside the bot's channel no longer resets it.
- Playlist links, `music.youtube.com` links, Shorts and mobile YouTube links play. They used to be treated as search words and came back as "couldn't find any songs". A playlist plays its first song and only that song is looked up, instead of every song in it.
- Removed a members-only filter from the song lookup that never ran. It was written backwards: it would have skipped every normal video, and crashed while doing it.
- The bot knows when it leaves voice on its own and points people to `/help music`.

## 3.23.0 (2026-11-18 14:08)

### Changed

- Music limits are looser. Per 10 minutes, one person may request 15 songs (was 5) and use 60 controls (was 20), and a server may request 40 songs (was 10). A server's queue holds 25 songs (was 10), and one person may have 8 of them (was 3).

### Added

- Every music limit is a setting: `MUSIC_REQUESTS_PER_USER`, `MUSIC_REQUESTS_PER_GUILD`, `MUSIC_CONTROLS_PER_USER`, `MUSIC_MAX_QUEUE_PER_GUILD` and `MUSIC_MAX_SONGS_PER_USER`. Changing one needs only `.env` and a restart. A value below 1 or one that is not a whole number falls back to the default, since 0 used to crash the rate limiter.

### Fixed

- What the bot knows about its recent updates keeps the big news, such as the move to Google Cloud and the memory wipe, when small fixes pile up. "Changed" lines go in first, and the size limit counts everything it adds.

## 3.22.4 (2026-11-18 13:58)

### Fixed

- `/relate` works again. yt-dlp stopped returning a video's related videos, so it always said there were none. It now picks from YouTube's Mix for the song that is playing, near the top where the songs are most alike, and skips the song itself, songs already queued, members-only and paid videos, live streams and anything over 15 minutes.
- The bot no longer says it queued or played songs from chat, which it cannot do. It knows music works only through `/music`, `/relate`, `/queue` and the controls, and it knows the real music limits.
- When Google answers a model call with 429 (its shared Gemini capacity is busy), the bot waits 2 seconds and then 5 seconds and tries again before giving up.
- Before calling a tool, app, model or game dead, new or the latest, the bot searches first instead of answering from old knowledge.

## 3.22.3 (2026-11-18 13:57)

### Fixed

- The bot only roasts people who started it: insulted it, swore at it, roasted it, or asked it to roast someone. Questions, typos, bad takes, cheeky lines like "good boy" and people stressed about exams get a friendly answer instead. On Gemini the old rules ("go 10x harder at ANY negativity") made it roast people for nothing.
- It no longer says "cooked". The word is gone from its examples and slang, it is told not to use it, and it counts as worn out if it slips through.
- Its personality no longer says it lives on Azure.

## 3.22.2 (2026-11-18 01:11)

### Fixed

- Music: YouTube stream links expire after about 6 hours. A song now keeps its YouTube page, and gets a fresh link right before it plays if the old one would run out before the song ends. That covers songs that waited in a long queue and songs on loop. If the new lookup fails, the old link is still tried. If the bot leaves voice or another song starts during that lookup, nothing extra plays and the song goes back to the front of the queue.
- Music: yt-dlp 2026.10.26, the newest release. YouTube changes often break older versions.

## 3.22.1 (2026-11-18 00:49)

### Fixed

- The bot knows it runs on a Google Cloud VM (machine type, zone and image from Google's metadata server, never the project or addresses). Before this it guessed wrong about where it lives.
- It knows which provider its models come from, and what changed in its updates from the last two weeks, so it can say what really happened to it. `CHANGELOG.md` is now in the image for this.

## 3.22.0 (2026-11-17 23:52)

### Added

- The bot can run on Gemini through Google Vertex AI, Azure OpenAI, or any OpenAI-compatible API. `AI_PROVIDER` picks one (`vertex`, `azure` or `openai`), and everything else about the bot stays the same. Without `AI_PROVIDER` it reads the old Azure settings, so going back to Azure is a settings change.
- On Vertex the bot signs in as the VM's service account, so no AI key is stored on the server. Every adjustable Gemini safety filter is sent as `OFF`.
- `AI_HEAVY_MODEL` gives study sets, detailed answers, rewrites and documents a stronger model than normal chat. On the server that is `gemini-3.8-flash`, while chat uses `gemini-3.1-flash-lite`.
- `AI_CHAT_MODEL`, `AI_BACKGROUND_MODEL` and `AI_EMBEDDING_MODEL` name the models for any provider. The Azure names still work.
- Gemini prices in the spending guard, so the monthly cap still counts real cost.

### Changed

- The live bot moved from the Azure VM to a Google Cloud `e2-micro` in us-central1, inside Google's free tier. The Azure subscription is gone, and with it the old database, so the bot starts with no memory of anyone.
- `deployment/cloud-init.yml` works on any Ubuntu VM and creates a `chrono` user with uid 1000 for the data folders.
- Replies about a spent quota or a blocked message no longer name Azure.

### Fixed

- Each tool call goes back to the model with the `thought_signature` Gemini attached to it. Without it Gemini refuses the next call in a tool round.
- An answer from the model with no message in it gets the in-character "try again" line instead of an error. Gemini did this twice in ten tries on one model.
- A leftover `AZURE_OPENAI_BACKGROUND_DEPLOYMENT` is ignored when the provider is not Azure, so it is never sent to Vertex as a model name.
- Only the bot's own "quota ran out" line is kept out of later context, not any answer that mentions a quota.

## 3.21.0 (2026-10-23 21:04)

### Added

- Every answer is recorded in `state/replies.sqlite3`: the user and channel, the message, the conversation history, the attached context, the routing answer, every tool call and what it returned, the reply, files, sources, model, reasoning effort and whether a web lookup was needed, model calls, cost and latency. The text is encrypted before it reaches disk, and `/forget` deletes the user's rows. Rows older than 30 days are deleted. `REPLY_LOG_PATH`, `REPLY_LOG_KEEP_DAYS`, `REPLY_LOG_KEY` and `REPLY_LOG_KEY_PATH` change where it goes, how long it is kept, and which key protects it.
- A request that asks for several files gets up to five tool rounds, so "make five diagrams" can make all five. Ordinary chat and one-file requests keep the lower round limit.
- Every model reply runs behind one deadline and one share of the bot's capacity. A bounded queue turns extra work away quickly, and each reply has a model-call and cost ceiling.
- Music requests are capped per guild and per person, destructive controls need Manage Server, and yt-dlp verifies TLS and retries less.
- A long web page is read in parts of about 12,000 characters. The answer says where the next part starts, and the bot opens it only when it needs the rest.
- The bot knows its own setup in chat: its version, Azure region and VM size, OS image, zone, container, CPU count and load, memory in use and its cap, Python and discord.py versions, start time, uptime, aggregate server and member counts, the models it uses, and whether web search and course material are on. It can answer "what are u", "where do u run" and "what model are u" instead of denying it is a bot. The facts are the same public kind as `/setup`; the VM name, subscription, resource group, ids, paths, addresses, keys and anyone's name are never included.
- A question about how a named app, website or UI setting works can be grounded with one automatic web search before the answer. The routing call decides when this is needed, and the answer is told to use the result or say it could not verify it.
- "Latest lecture" reads the newest lecture and the two before it, newest first. An announcement can sit in the previous class, so one day was too narrow. The material says which days were read.
- The encrypted reply log has a reader: `python -m src.reply_log --tail 20 [--json] [--user ID]`. It reports where the file is, how many rows it holds, the key source and the retention window at startup, and a broken log no longer stops the bot from starting or answering. `--tail` asks SQLite for only the newest rows instead of decrypting the whole file.

### Fixed

- A reply that named passages but forgot its `-# Source:` line showed bare numbers such as `[10] [12] [13]`. The source line is now written from those numbers, and the bare numbers are removed.
- GPT-5 sometimes wrote a planning note before its answer. That note is now removed, and the prompt tells the model to write only the message.
- A reworded second answer that added a sentence slipped past the duplicate check because the whole-copy word share fell under 75%. The check now compares the later copy at paragraph and sentence level, so the extra sentence no longer hides it.
- A weak course lookup is no longer shown to the model as a pile of confirmed answers. It is told the passages are related matches and must be checked, and a product or UI claim is never inferred from a setting's name.
- `/forget` no longer says the data is gone when the encrypted reply log could not be deleted; the command reports that it failed.
- A link inside a code block, or code inside a link label, is no longer duplicated when a source line is written.
- A request that waited for a slot no longer keeps the queue marked as full while it runs, so a short burst does not turn away the next message.

## 3.20.0 (2026-10-21 22:16)

### Added

- A routing call before a course answer reads the current message, the message it replies to, the recent chat, and a catalog of the courses and the kinds of material they hold. It decides whether the answer needs the course material, picks the courses and the English search topic, and records what the user actually wants. A clear class question is looked up without a flag. A rewrite, roleplay or ordinary chat stays out of the material.
- Study requests get their own shape for that reply only: a quiz writes the number of questions asked for (up to 100), four options each and an answer key; short-answer practice has no options; a study guide covers the course's topics with worked examples. The personality prompt is not changed, so the bot sounds the same in every reply.
- A study reply that stops short is continued for the missing questions, then for the answer key, instead of being sent incomplete. A key written before the missing questions is moved to the end.
- A study lookup starts from a course outline of the decks, lectures and assignments, so the questions can cover the exam and not only the words in the request. Study and detailed requests search wider: 18 passages, up to 6 from one source.
- LaTeX that a model writes into a document or chat reply is turned into plain symbols before it is shown: `\times` becomes ×, `\frac{a}{b}` becomes (a)/(b), and `$...$` loses its dollars.
- `PLAN.md` keeps the work that needs its own paid or hand-checked run, starting with the study quality gate.

### Changed

- Course material no longer depends on a flag alone. The routing call can bring it in for a clear class question, and an explicit `-c` still opens course mode for an hour. A flag still names the class, and a message that is not about class gets a normal answer.
- The monthly model cap is $20, with $2.50 a day. One person may spend $0.50 a day and $1.50 over any 7 days, which keeps three heavy users for a few days a month under the monthly cap.
- Study and detailed replies get a higher token ceiling, up to 8 tool rounds, and are not served from the short chat cache. Normal chat keeps its 3 rounds and 4,000-token reply.
- Files made per day rise from 15 to 30, up to 5 in one reply. PDFs read in full rise from 10 to 30 a day, and course asks from 40 to 120 a day.
- PDFs are read up to 400 pages, text files up to 120,000 characters, and a document up to 200,000 characters. A cut PDF or text file says it was cut.
- Small documents still default to about a page. A study guide, a chapter-by-chapter guide or a detailed report is allowed the length the brief needs.
- `AI_STUDY_REASONING_EFFORT` is `medium` for study replies without tools. When tools are offered on a model that needs reasoning `none`, the chat setting still wins, so the live model keeps taking tool calls.

### Fixed

- A `rewrite that ...` request in course mode was answered as if it were a question about exam logistics. The routing call now passes what they want to the answer model, and a rewrite of the replied-to message is done without a course lookup.
- A source line long enough to split across messages could be cut through a link, which posted both halves as raw Markdown. Source lines now wrap between links, and the sender never splits a masked link or a bare URL.
- A LaTeX command such as `\cap` crashed document cleanup and every reply that used it. Commands are now matched as literal text before their symbol is substituted.

## 3.19.1 (2026-10-19 01:33)

### Fixed

- A server emoji the model wrote without its closing colon, like `:Bruh`, went out as plain text. 19 of the 25 replies with a server emoji between 11 and 17 Oct had it. A known name written that way now becomes the emoji, and the chat history keeps it as `:Bruh:`, so the model stops copying the broken form.
- A server without the "I Love Chrono <3" role logged a warning after every answer, 114 times since 12 Oct. It is now logged once per server.
- In a channel where the bot may not post, one answer led to four tries to send and four errors in the log. It now stops after the reply and the plain message both fail, and logs one warning.
- Every restart logged "Bot crashed: Event loop stopped before Future completed". A stop signal now closes the bot, so it shuts down cleanly and runs its cleanup.
- "What did the latest lecture cover" searched every lecture of the course. With the course named, it now reads the newest lecture or slides of that course, with passages from across that day.
- A source line the model put in the middle of a reply was left there, sometimes empty. Its numbers now join the last source line.
- A web answer's source line written at the end of a sentence showed `-# Source:` as typed. It now goes on its own line.
- A line holding only a stray token like `^(finish)` is taken out.

## 3.19.0 (2026-10-14 16:51)

### Changed

- Course material is asked for with a flag at the very end of the message. `-course`, or `-c` for short, means the message is about a course, named in your own words ("the ai class", typos forgiven), and a code such as `-csc340` names it directly. Without a flag the bot looks nothing up and knows nothing about the courses in that reply. Before, the model decided on its own, so it sometimes skipped the search for a course question and sometimes said "i dont see it in the course material" in a chat that had nothing to do with class.
- A flag turns course mode on for the person who used it, in that channel, for an hour. They keep chatting without it: the bot keeps what it looked up, answers from that, and decides for itself when a new search is needed. After the hour it asks for the flag again.
- A flagged message is looked up before the model is asked, so the lookup always happens and most course answers take one model call instead of two. The search uses the message without the course's name and without words like "lecture" or "teacher".
- Asking for one kind of material (`kind`) puts that kind first and still returns the rest. As a hard filter it hid the answer when someone said "lecture" and the fact was on a slide.
- After a call the bot weighs exactly one message nobody sent to it (it was up to three, with two answers), and only half the time. The coin is flipped once per call, before the model is asked, so a lost flip costs nothing. `JOIN_IN_CHANCE` sets the odds.
- A question about dates gets only the assignments it is about: the ones due today, tomorrow, this week or next week when it names those days, and otherwise only what is still to come. Past ones are listed when the question asks for them. "Whats due this week" is answered from that list alone, with no search. A course with nothing posted in Teams says so, and its slides and lectures are searched for homework given in class.
- When Azure turns a call down, the reply says why: a rate limit ("try again in like 30 sec"), a spent quota, or a fault on the bot's side. It was one of ten jokes for all three.
- An assignment's due time is stored on its own, so the list can say "due today at 23:59, 9 hours left" counted from the minute you ask. The course file is now version 2, and the bot still reads version 1.
- Every reply is told the current date and time in Bangkok, so "today", "tonight" and "this week" mean what they should.
- The source line of a course answer is written by the bot's code. The model names the passages it used by number, and the name, page or time, the date of the file or lecture, and the link are filled in. A link can no longer come out empty or mistyped, and replies are shorter to write.
- Results that are only near the topic are marked as loosely related, and the bot is told to say it could not find exactly that and give the closest thing.

### Added

- The bot knows each course's assignments: the title, the due time in Bangkok time, the days left, the points, the instructions and the names of the attached files. A question about dates or work to hand in gets the dated list, and what one assignment asks for is found by the same search as slides and lectures. Past assignments are kept.
- The sync reads every class's Assignments tab in Teams and opens each assignment of the semester for its instructions. A picture set into the instructions is read once and what it says becomes part of the assignment, so an assignment that is only a picture is no longer empty.
- `/help` explains the `-c` flag and course mode.
- `/courses` counts the assignments of each course and says how to ask with the flags.
- `run.md` lists every run that spends money on models, with its estimated and actual cost.
- A check for answers, in `sync/checks`: a set of real questions goes through the bot's reply path, a judge model reads every reply against the material the bot was shown, and a release ships only when the gate passes. This release passed it on 104 messages: a lookup on all 73 flagged ones, the right passage for all 56 that have an answer, 54 of those answers judged right, nothing made up, and no course talk in 26 messages that were not about class.
- The sync opens an assignment once and again only after a teacher changed it.

### Fixed

- A reply the bot kept is served again for five minutes at most, and never inside course mode. Every prompt now carries the time of day, and a kept "add -c" could come back to someone who had since turned course mode on.
- A picture in an assignment that cannot be fetched is named in the sync report instead of being dropped without a word, and a picture is sent to the model as the kind of image it is.
- An error is only called a rate limit when it is one. The test was for the letters "rate", which are in "generate" too.

### Privacy

- An assignment is stored as material of its course. Nothing about who did it is kept: no submissions, no grades, no completion state, no class members. The bot is told it does not know who has done what.
- A sync stops before writing anything if an id from the parts of an assignment that are about people shows up in what it is about to keep.
- `PRIVACY.md` says what the bot holds of the courses and that course mode keeps a person's lookups in memory for an hour.

## 3.18.1 (2026-10-13 16:52)

### Fixed

- A reply no longer goes out with the same answer in it twice. The model writes its answer, then writes it again on a new line in about 4 of 10 replies to some messages, and only when tools are offered with the request. The cut that existed caught a word for word copy of 200 characters or more. It now also catches a reworded copy, a short one, and one with stray text between the two. The later copy is the one sent.

## 3.18.0 (2026-10-13 16:51)

### Added

- The bot knows how new its course material is. For each course it has the date of the newest slides and the newest lecture recording, so it can say which lecture is the latest one it holds and whether this week's files are in yet.
- It knows the material is its copy of the classes' Microsoft Teams, so a question about its "Teams data" gets the sync time as the answer.
- `/courses` shows the newest slides and lecture recording under each course.
- Asked which teams or courses it has, the bot names them from its own list without running a search. Asked about channels, it names the teams and says it does not hold their channels or posts.

### Changed

- The sync time has the hour and minute and is told in Bangkok time: "13 Oct 2026 at 14:06 Bangkok time". It was the day only, counted in UTC, which gave the day before for a sync between midnight and 7 in the morning.

## 3.17.1 (2026-10-13 16:02)

### Changed

- Day to day talk is typed in small letters again, with no capital at the start of a sentence. Only a long explanation, about 250 characters of text or more, gets a capital at each sentence. A capital the model adds to a short reply is taken off, and "I", short forms such as TCP and names such as FastAPI are kept.
- The example replies in `config/voice_examples.md` follow the same rule.

## 3.17.0 (2026-10-13 15:39)

### Changed

- Every sentence in a reply starts with a capital letter. Nothing else is capitalised, so the bot's voice stays the same. A reply of one line and one sentence is left as typed.
- A new idea starts on a new line. Until now a reply was one block of text.
- An explanation (a course question, a file, a web lookup) leads with the answer, uses short plain sentences, and keeps slang out of the facts.
- Links are written as Discord links with a short name. The source of an answer is on its own last line in small text.
- The bot spells out "you" and "your" when it explains something. Short banter keeps "u" and "ur".

### Added

- `config/voice_examples.md` holds messages with the reply the bot's owner wants to each. The filled ones are given to the model as examples of how to sound. Edit the file and restart the bot to change its voice.

### Fixed

- A reply that held the same answer twice is sent once.
- A link the model changed while copying it is replaced with the link the search returned.
- A star after a single letter, as in A*, no longer turns the text after it into italics.

## 3.16.0 (2026-10-13 13:58)

### Added

- The bot answers questions about university courses from the slides and lecture recordings the course sync collected. It searches the material, answers from what it finds, and ends with the deck and page or the lecture and time, plus the link. When the material has no answer it says so.
- A document asked for in the same message is written from what the search found.
- `/courses` lists the courses the bot holds, how much of each, and the day of the last sync.
- A limit of 40 course searches per person per day, shown in `/usage` and `/help`. One reply makes at most 3.
- Two settings: `COURSES_FILE` for where the course file is, and `EMBEDDING_DEPLOYMENT` for the model that embeds a question.

### Changed

- Embedding calls go through the spending cap and are counted in `/stats`, like chat calls.
- With no course file on the server, nothing changes: the bot has no course search and does not mention courses.

## 3.15.0 (2026-10-12 23:23)

### Changed

- The bot reads as much of a channel as the moment needs. A one-off question gets the last 6 messages. Once people are talking with the bot, it reads everything said since that conversation began, up to 30 messages. Calls less than 5 minutes apart are one conversation.
- Its own exchange with the person asking stays in view. Up to 6 older lines between the bot and that person are kept when other people's chatter has pushed them out, so it no longer forgets what it just told someone in a busy channel.
- The bot answers one message at a time in a channel, in the order they came. A second message sent while it is still answering is answered after, with the first answer already read.
- The history shows who a message was answering ("Sam (replying to Mina): ..."), and marks a gap where messages were left out.
- The bot uses a person's saved chats. Their last 3 exchanges with it, from other days or channels, are given to the model as background. Until now they were saved and never read.
- The message being answered is given to the model once. It used to be in the history as well.
- An old message is cut to 300 characters in the history. The newest 4 are read whole.

### Added

- `/join-in on|off` turns joining in on or off for one channel (needs Manage Channels).

### Fixed

- The list of phrases the bot should not repeat no longer holds numbers, and it matches whole words only. After answering "67" once, the bot dodged the next sum that came to 67. Saying "generation" also counted as having said "ratio". The note to the model now says it is about wording only, never a fact or a number.
- A message the bot sends in place of an answer it could not give (no budget, an error) is kept out of later context by what was sent, not only by matching known wordings.

### Removed

- A second conversation memory that was written and never read, and a topic function nothing called.

## 3.14.0 (2026-10-12 23:19)

### Added

- The bot can join a conversation it is part of. For 30 seconds after someone calls it in a channel, it reads the messages there that nobody addressed to it, and answers one when the model thinks a person in the chat would. Otherwise it says nothing. One call allows it to weigh three such messages and answer two. It leaves alone a message that replies to or pings someone else. `JOIN_IN_SECONDS` sets the time, and 0 turns it off. `/setup` shows the setting.
- Nothing is saved about a person the bot answers this way, and the cost does not count against their own AI limit. It counts against the bot's daily and monthly caps and shows in `/stats` as "joining in".
- When two or more people are talking to the bot in a channel within a minute, its answer pings the person it is for. With one person it stays a quiet reply, as before.

## 3.13.0 (2026-10-12 23:14)

### Added

- The bot knows what each server emoji shows. It looks at every emoji's picture once, writes a few words about it ("sad frog, disappointment or sympathy") and keeps them in its database. The chat model sees the name with that note and picks by it. A new emoji gets its note when the server adds it.
- The bot can put an emoji reaction on the message it is answering. It still writes its reply. The model asks for a reaction only for a message that is funny or where one emoji fits, and the bot reacts at most once every 10 minutes in a channel. Only an emoji it may use there is ever put on a message.
- Asked about its emoji, the bot shows a handful of them, eight at most and each once. This only happens when the message it answers is about emoji. In any other reply the limit of one server emoji stands.

### Changed

- The model is told about the server's emoji on every reply, up to 30 of them with this server's first. Whether a reply may show one is still decided when it is sent: one at most, and none while one of the bot's last three replies in the channel had one.

### Removed

- The old send function in the message handler. Nothing called it, and its emoji matching guessed at names.

## 3.12.0 (2026-10-12 22:02)

### Added

- The bot can use a server's own emoji in chat. It is told the names it may use and writes one as `:name:`, which is turned into the real emoji when the reply is sent. It uses the emoji of the server it is talking in, and those of its other servers where it has the Use External Emoji permission. A slash command answer also needs `@everyone` to have that permission, because Discord posts those through a webhook.
- A reply shows one server emoji at most, and two emoji in all. After a reply with a server emoji, the bot's next three replies in that channel get none.

### Fixed

- A reply can no longer carry a broken emoji. Every reply is checked right before it is sent: an emoji name or id the bot cannot use there is taken out, and so is one the model cut short or made up. Before this, `:kekw:` went out as plain text, because the code that converted it was never called.
- A long reply is no longer split through the middle of an emoji.
- The chat history shows a custom emoji as `:name:` instead of its id, so the model does not copy ids.

## 3.11.0 (2026-10-12 20:23)

### Added

- The live bot can be tested by another bot. With `TEST_BOT_ID` and `TEST_CHANNEL_ID` set, the bot answers that one bot in that one channel. It still ignores every other bot, and that bot everywhere else. With either one empty, which is the default, nothing changes. `/setup` shows whether it is on.

## 3.10.1 (2026-10-12 19:40)

### Fixed

- The bot no longer waits for Discord to confirm the typing indicator before it starts on an answer. On the server that wait was about 0.3 seconds of every reply, and over 2.5 seconds on 2 of the first 15. The indicator still shows.
- A typing indicator that Discord refuses no longer costs the answer.

## 3.10.0 (2026-10-12 19:14)

### Added

- `/stats` shows everything the bot has used since its spending record began: model calls, tokens in and out, and the AI cost, in all, today, over the last 7 days and this month. It also shows the busiest day, the split by job and by model, how many people and facts it remembers, and how many PDFs it has described. It works typed as well. No name and no user id is in it.
- The bot copies its database to `state/backups` at startup and once a day, and keeps the newest 7 copies. A damaged file or a bad change can be undone from the copy of the day before. `/stats` shows the day of the last copy.

### Changed

- `/setup` ends with a short version of those totals and points to `/stats`.
- `/setup` no longer shows the path of the database file or of the deploy script.
- The privacy page says that the copies keep something you delete for up to 7 more days.

## 3.9.0 (2026-10-12 18:56)

### Added

- `/setup` shows where the bot runs and the settings it runs with: the host, the Python and discord.py versions, uptime and memory, both AI models, the budgets and the limits. It works typed as well. No key, token, address or user id is in it.
- On an Azure VM the bot asks Azure for the VM's name, size and region at startup, so `/setup` names the real machine. Anywhere else it says it is not on an Azure VM.
- The README has a "Where it runs" section: the server, its folders, every setting, how to deploy a change and how to set up a new server.

## 3.8.0 (2026-10-12 18:44)

### Added

- The log has one `Answered` line per answer that says how long each step took: reading the channel history, reading what the message points at, the model and its tools, and sending the answer. It also says how long the message took to reach the bot. A slow reply can be traced to the step that was slow.
- The `Reply for` line says how much of the time went to tools, not counting the model calls a tool makes.

## 3.7.1 (2026-10-12 18:43)

### Fixed

- `/music` and `/relate` in a DM answer that you have to be in a voice channel. Before, they failed with "something broke".
- A song that ends just after the bot leaves the voice channel no longer raises an error in the player.

### Changed

- Every pull request is checked by a linter (ruff) and a type checker (pyright) before the tests run. Their first pass found the two problems above. Settings are in `pyproject.toml`.

## 3.7.0 (2026-10-12 09:22)

### Changed

- The descriptions the bot writes of a PDF's pages are kept in the database for 7 days after they were last used, for up to 200 files. A restart or a deploy no longer makes the bot read every slide deck again, and a deck one person has asked about is ready for everyone else that week. `PDF_NOTES_KEEP_DAYS` sets the number of days, and 0 keeps them in memory only, as before.
- A stored description is found by the file's hash. No filename and no user is stored with it.

## 3.6.0 (2026-10-12 09:13)

### Added

- `/usage` is personal. It shows what you have left of each allowance (messages, PDFs read in full, files made, web lookups, recaps) and how much of your AI limit and the bot's is used, as bars with a reset time. The slash command answers only to you.
- Every person has their own AI limit: $0.20 a day and $0.60 over any 7 days by default (`AI_USER_DAILY_BUDGET_USD`, `AI_USER_WEEKLY_BUDGET_USD`). One person can no longer use up the bot for everyone. A heavy study day costs about $0.13, so normal use stays far below it.
- Past 80% of the daily limit, one reply that day ends with a small heads-up. At the limit the bot says when it resets.
- Two new daily counts: 10 PDFs read in full and 20 web lookups. A PDF that the bot has already described is free. Past the PDF count a PDF is read from its text and first pictures, and the bot says why.
- `AI_UNLIMITED_USER_IDS` lists Discord user ids the AI limits do not apply to.

### Changed

- The spending ledger records who each model call was for and what it was doing (chat, facts, document, pdf_notes, music).
- The bot-wide caps of $2 a day and $15 a month stay as the backstop.

## 3.5.0 (2026-10-11 23:26)

### Changed

- The bot keeps its data in one SQLite database, `state/chronochunk.db`, in place of loose JSON files: what it remembers about people, the AI spending ledger, the channel switches and the rate limit counts. SQLite runs inside the bot, so there is no extra server.
- On first start the bot copies the old files into the database: every `user_data/<id>.json`, `state/ai_usage.json` and `state/channel_settings.json`. The old files are left where they are and are no longer read.
- The spending ledger keeps a row per day and per model, where it used to keep one running total.
- The message, file and recap limits survive a restart. A deploy used to hand everyone a fresh allowance.

### Fixed

- Two things changing one person's data at the same moment can no longer overwrite each other. Each change is its own small transaction. The workaround that kept `/forget` from being undone is replaced by a check inside the database.
- A new like, dislike or belonging no longer deletes an older one. Only a new age or a new home replaces the old value.
- A sentence that starts with "You are" is no longer mistaken for someone's age.

### For whoever runs the bot

- Nothing to do. The database is created in the `state` folder that already survives rebuilds.
- To go back to 3.4.0, the JSON files are still there, as they were at the moment of the upgrade.

## 3.4.0 (2026-10-11 22:48)

### Added

- The bot reads slides properly. When someone attaches, replies to or links a PDF, it looks at a picture of each page once and writes down what the page shows: text inside pictures, tables, formulas, charts and diagrams. Questions are then answered from the PDF's text plus those descriptions. On two real lecture decks it answered 18 of 18 questions about pictures, tables and charts, against 2 of 18 before.
- `PDF_PAGE_NOTES` chooses how PDFs are read. `auto` (the default) describes pages that hold a picture, a drawing or almost no text, which is nearly every slide and nearly no page of a plain report. `on` describes every page. `off` is the old behaviour.

### Changed

- PDFs are read up to 150 pages, up from 60.
- The first question about a PDF waits for the descriptions: about 13 seconds for 21 slides and under a minute for 90. Later questions about the same file are faster than before, because the descriptions are kept in memory for 6 hours. They are never written to disk.
- A described PDF no longer sends its embedded pictures to the model, since the descriptions cover them.
- `/tldr` and the reading of just-posted files still read a PDF's text and first pictures only.

### For whoever runs the bot

- New package: `pypdfium2`, which turns PDF pages into pictures.
- Describing a deck costs about the same as five questions about it: $0.003 for 21 slides and $0.012 for 88 on gpt-6-luna. Each question then costs 26% to 42% more than before, because the descriptions are part of the prompt.

## 3.3.0 (2026-10-11 21:56)

### Added

- `/model` shows which AI model the bot is running on, the model it uses for memory, and the bot's version. It works as a slash command and typed.

### Changed

- The `openai` package moves from 2.28 to 3.26. Chat, image reading, web search, diagrams, documents, fact extraction and the music lookup were all run against the live service on the new version.

## 3.2.0 (2026-10-11 21:35)

### Changed

- The bot's own server now runs on gpt-6-luna instead of gpt-5-mini. Five models were tested on the bot's real prompts and tools. gpt-6-luna picked the right tool 14 times out of 14, answered in about 2 seconds against 3.4, and a typical reply cost about a tenth as much. Its roasts are shorter and a little tamer. The switch is two lines in `deployment/docker-compose.yml`, and the code still defaults to gpt-5-mini.
- gpt-6-luna and gpt-5.6-luna only accept tool calls with reasoning switched off, so the compose file sets `AI_CHAT_REASONING_EFFORT` to `none`.
- The spending cap knows the prices of gpt-6-luna and gpt-5.6-luna, including their extra charge for writing the prompt cache.

### For whoever runs the bot

- Copy the new `deployment/docker-compose.yml` to the server. It needs a `gpt-6-luna` deployment on the Azure resource.

## 3.1.1 (2026-10-11 21:06)

Nothing changes for people using the bot. What is sent to the model is identical to 3.1.0.

### Changed

- The things the model can do (make a document, draw a diagram, open a link, search the web) are separate tools in `src/tools/`, each with the same small interface. Before this they were branches inside the reply code. A new ability is a new file plus one line in `default_tools()`.

## 3.1.0 (2026-10-11 21:00)

### Added

- A second, cheaper model for work that happens behind the reply. Set `AZURE_OPENAI_BACKGROUND_DEPLOYMENT` to a gpt-5-nano deployment and the bot picks facts out of messages with it. On a test set of 14 messages it found the same facts as gpt-5-mini, in 0.8 seconds against 2.8, at about one eighteenth of the cost. Without the setting nothing changes.
- The spending cap prices each call by the model that answered it.

### Changed

- The music search rewrite uses low reasoning effort. It picked the same songs in testing and no longer runs into its 5 second limit. It stays on gpt-5-mini, because gpt-5-nano picked wrong songs.

### For whoever runs the bot

- Copy the new `deployment/docker-compose.yml` to the server. It sets `AZURE_OPENAI_BACKGROUND_DEPLOYMENT`.

## 3.0.1 (2026-10-11 20:52)

### Fixed

- `/chat` sends its answer before it saves the conversation. Saving also picks facts out of the message, which is a second model call, and people waited for it.

### Changed

- The log line for each reply says how long the reply took and how much of that was spent waiting for the model.

## 3.0.0 (2026-10-11 19:47)

The first number changed because an existing install needs two steps before this version starts. See "Upgrading".

### Upgrading

- The bot no longer runs as root inside its container. Give the data folders to user 1000 once: `sudo chown -R 1000:1000 /opt/chronochunk/data`.
- Copy the new `deployment/docker-compose.yml` to the server. It holds the memory cap and the security settings.
- For web search, add `TAVILY_API_KEY` to `.env`.
- The server now runs the `main` branch. Switch its checkout once: `git -C /opt/chronochunk/app checkout main`.

### Added

- The bot opens web links. Give it a link with a request, such as `/sum up https://...`, and it reads the page and answers from it. The page is downloaded from the bot's own server. Pages that come back nearly empty, PDFs and sites that block plain downloads are read through Tavily instead.
- The bot searches the web when asked about something recent or told to look something up. It ends the answer with the links it used. Search needs `TAVILY_API_KEY` in `.env`. Without the key the bot still opens ordinary pages.
- A document made in the same reply is written from what the bot looked up.
- `/help` has a section about the web and a section about what the bot stores.
- `PRIVACY.md` lists what the bot stores about people, which outside services receive their messages, and how to delete it.

### Changed

- The container runs as an unprivileged user, cannot write to its own code, has no Linux capabilities and is capped at 640 MB of memory.
- aiohttp, requests, urllib3 and idna are upgraded past known security bugs. PyNaCl stays at 1.5.0, which has two known bugs, because discord.py does not allow a newer one yet.
- Every Python package is pinned. `requirements.in` lists the packages the bot imports and `requirements.txt` is built from it. Eleven packages nothing imported are gone. The test packages moved to `requirements-dev.txt` and a `test` stage in the Dockerfile.
- One log file, `logs/chronochunk.log`, that starts fresh each day. Files older than 30 days are deleted. Before this a log file grew for as long as the bot stayed up and nothing was ever deleted.
- Error messages from commands no longer swear.
- Command code that could not be reached is gone: the typed versions of the game, data and music commands had been switched off since the slash commands took over. `/testaudio` is gone too.

### Fixed

- Two people's saved chats were in the public repository. They are removed from the branch. They are still in the git history.
- `/forget` with nothing after it deletes everything stored about the person. Before this it said "wiped all your data" but kept their last 20 saved conversations.
- `/info` shows the facts when only one or two are stored. It used to say the bot knew nothing.
- A `/forget` sent while the bot is still picking facts out of a message is no longer undone when that finishes.
- `/info`, `/mydata` and `/forget` answer only to the person who asked. Before this the facts were posted to the whole channel.
- A Spotify link plays the right song. The lookup needed a package that was never installed, so the bot searched YouTube for the link's ID instead of the title. The lookup also no longer freezes the bot while it waits for Spotify.
- The bot leaves a voice channel after 10 minutes alone or idle. The check ran on a second music player that never had anything in it.

### Limits

- One reply makes at most 4 web lookups, and each page is cut at 12,000 characters.
- Links to the server itself, to private networks and to Azure's metadata address are refused, including after a redirect.
- Answers that used the web are not cached, so the same question is looked up again.

## 2.7.0 (2026-10-05 23:17)

### Added

- The bot knows its own version. `/help` shows it in the footer, `/status` reports it and the startup log prints it.
- This changelog, and a git tag for every version in it.

### Fixed

- `/status` no longer says `1.0.0`, which it had reported since April 2025.

## 2.6.1 (2026-10-05 22:50)

Commit `116f22d`.

### Fixed

- The backup diagram renderer gets a 10 second limit and a second try. Before this, a backup that hung added 30 seconds to a reply.

## 2.6.0 (2026-10-05 22:45)

Commit `4f29e3a`.

### Added

- `/recent-posts on|off` turns the reading of just-posted images and files on or off in a channel. It needs Manage Channels.
- A backup diagram renderer, kroki.io, for when mermaid.ink is down.
- One log line per reply with the images and files it read, the number of model calls and the estimated cost.
- The tests run on GitHub on every push.

### Changed

- A diagram that fails to parse is drawn again, up to 3 tries, and the bot is told which line broke.
- A failed diagram no longer counts against the daily file limit.
- A flowchart that comes out as a wide strip is drawn the other way round.
- `/tldr` answers stick to what the messages say and stay short.
- Translated documents get their title and headings translated too.

### Fixed

- The bot said a diagram was sent when it never rendered.
- Sequence diagrams showed quotes around names and cut off the text of notes.
- A `/tldr` task list could contain tasks and deadlines nobody wrote.

## 2.5.0 (2026-10-05 22:11)

Commit `ee510cf`.

### Added

- `/tldr <count> <request>` answers a question about the last messages or makes a file from them.
- `/tldr` looks at the newest images and files in the messages it reads.
- Pictures inside PDFs are read, up to 10 per request. A scanned PDF is read from its page pictures.
- A message that points at nothing reads the images and files posted just before it.
- Pasting a link to a Discord message also reads that message's files and images.
- `/help` lists the bot's limits, read from the settings that enforce them.
- A typed `/help` shows the same menu as the slash command.

### Changed

- `/tldr` answers as a reply to the message that asked, and the typing indicator shows while it works.
- `/tldr` followed by words and no number is a request about the last 50 messages. It used to answer "gimme a number".
- `/help` has no swearing.

### Fixed

- Diagrams came back as raw Mermaid text. Labels with brackets or with `<T>` in them made the renderer fail or lose text.

## 2.4.0 (2026-10-05 17:23)

Commit `cbc794d`.

### Added

- Documents as PDF, DOCX or Markdown, written in clean professional language.
- Diagrams and flowcharts rendered to images.
- `/tldr` and `/usage`, as slash commands and as typed commands.
- `/chat` takes an attached file.
- A spending cap for the AI, 15 dollars a month and 2 dollars a day by default.
- Limits per person: 50 chat messages per 30 minutes, 15 files per day and 6 recaps per hour.
- The writing rules live in `skills/` and can be edited.

### For whoever runs the bot

- New optional settings: `AI_MONTHLY_BUDGET_USD`, `AI_DAILY_BUDGET_USD`, `AI_BUDGET_RESET_DAY`, `AI_CHAT_REASONING_EFFORT` and three `AI_PRICE_*` values.
- A `state/` folder holds the spending ledger.
- The Docker image now installs pandoc, pango and the Noto fonts.

## 2.3.0 (2026-10-05 17:22)

Commits `5a98c78` to `4d80068`.

### Added

- The bot reads the message you reply to, with its images, PDFs and text or code files.
- It reads files and images attached to your own message.
- Deployment files for an Azure VM: Docker Compose, cloud-init and an update script.

### Changed

- Answers are sent as real Discord replies, and they can no longer ping anyone.

### Fixed

- Chat history reached the AI in a scrambled order.

## 2.2.0 (2026-07-18 09:59)

Commits `8540e6f` to `bb5cbc7`.

### Added

- A link to a Discord message is fetched and read.
- The bot keeps a list of phrases it used recently and avoids repeating them.

### Fixed

- The bot said it could not open a link it had already fetched.
- Raw error text is no longer sent to people.

## 2.1.0 (2026-07-17 22:43)

Commits `7935952` to `ec7a9b4`.

### Added

- A person's first AI chat gives them the "I Love Chrono <3" role.
- Recent messages count for more than old ones when the bot reads the chat.

### Changed

- Long dashes are removed from replies.

### Fixed

- The `/info` and `/mydata` slash commands crashed.

## 2.0.0 (2026-07-16 21:10)

Commits `c63be50` to `bbe0fa9`.

### Changed, and breaking for whoever runs the bot

- The AI moved from Google Gemini to Azure OpenAI, on a gpt-5-mini deployment. `GEMINI_API_KEY` is no longer used. Set `AZURE_OPENAI_KEY`, `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`.

### Added

- A Dockerfile.
- The first test suite.
- Replies longer than Discord allows are split into several messages.

### Changed

- The personality prompt was rewritten and is about 70 percent shorter.
- A typed command the bot does not know gets a chat answer, where it used to say "Command not recognized".

### Fixed

- The bot talked about the person it was answering in the third person.
- It forgot the conversation it was in.
- Game state and its own error messages leaked into chat answers.
- Emoji spam, announcing what it was about to do, and bringing old topics back.

## 1.0.0 (2025-04-01 10:02)

Commit `bf216cf`.

### Added

- Music: `/music`, `/skip`, `/pause`, `/resume`, `/stop`, `/queue`, `/volume`, `/relate` and `/testaudio`.
- `/help`.
- A `/status` page. It reported version `1.0.0`.
- `run.py` with a clean shutdown and a log file per day.
- A systemd unit and a deploy script.

### For whoever runs the bot

- FFmpeg is needed for music.

## 0.3.0 (2025-03-24 06:05)

Commits `59cbe73` to `46ff2ce`.

### Added

- A cache for answers.
- Ready-made fallback lines for when the AI quota runs out.

### Changed

- Answers got longer, 2 to 5 sentences.
- Typed `/command` messages all became chat. The Discord slash commands kept working.
- Requests such as "play a game" are spotted by patterns and no longer by the AI.
- Rate limiting was removed. It came back in 2.4.0.

## 0.2.0 (2025-03-19 04:05)

Commits `8ca7867` and `3e3691c`.

### Changed

- The bot was rebuilt as an AI chat bot on Google Gemini, with its own personality and a memory of facts about each person.

### Added

- `/chat`, `/mydata`, `/info`, `/forget` and `/good-boy`.
- The first Discord slash commands.

### Removed

- `/code` no longer splits an attached text file into code blocks. It replies with a link to the source code.

### For whoever runs the bot

- `GEMINI_API_KEY` is needed.
- The health server listens on port 8080. The `PORT` setting is no longer read.

## 0.1.0 (2025-03-07 16:21)

Commits `982d07d` to `9cf3252`.

### Added

- The first bot: a number guessing game with `/game`, `/guess` and `/end`.
- `/code` splits an attached text file into Discord code blocks.
- A health page and a redeploy script for hosting on Render.

### Fixed

- The bot answered twice because its startup code ran twice.
