# ChronoChunk Discord Bot

A Discord bot with a personality. It chats, remembers things about the people it talks to, reads images and files, writes documents, searches the web and plays music. The AI runs on Azure OpenAI: gpt-6-luna for chat and gpt-5-nano for background jobs, or any other deployment you name in the settings.

## Features

- Chat in the bot's own voice, with memory of who it is talking to
- Uses the server's own emoji in chat, knows what each one shows, and never sends one that would show up broken
- Reacts to a message with an emoji now and then, on top of its reply
- Reads images, PDFs, text and code files, and sums up a channel with `/tldr`
- Writes PDFs, Word files and diagrams
- Opens web links and searches the web
- Answers questions about your university courses from the slides, lecture recordings and assignments
- Plays music in a voice channel
- A number guessing game
- A spending cap on the AI, and limits per user

## Setup

The bot runs in Docker. You need a Discord bot token and a model that speaks the OpenAI Chat Completions API: Gemini on Google Vertex AI, Azure OpenAI, or any other OpenAI-compatible service. `AI_PROVIDER` picks which one, see [Choosing the AI provider](#choosing-the-ai-provider).

1. Clone the repo:

```bash
git clone https://github.com/Mykal-Steele/ChronoChunk.git
cd ChronoChunk
```

2. Create a `.env` file:

```
DISCORD_TOKEN=your_discord_token
AI_PROVIDER=vertex
VERTEX_PROJECT=your-google-cloud-project
TAVILY_API_KEY=your_tavily_key
```

`TAVILY_API_KEY` is optional. Without it the bot opens ordinary web pages but cannot search, and cannot read PDF links or pages that need JavaScript.

3. In the Discord developer portal, turn on the Message Content and Server Members intents for the bot.

4. Build and run:

```bash
docker build -t chronochunk .
docker run -d --name chronochunk --env-file .env chronochunk
```

On a laptop with `AI_PROVIDER=vertex`, run this instead of the `docker run` above, because the container cannot see the Google credentials `gcloud` keeps on your machine. Create them once with `gcloud auth application-default login`. The file is passed in read-only, and the container runs as user 1000, so that user has to be able to read it. If you already started the first command, remove that container with `docker rm -f chronochunk` first:

```bash
docker run -d --name chronochunk --env-file .env \
  -v ~/.config/gcloud/application_default_credentials.json:/gcloud/adc.json:ro \
  -e GOOGLE_APPLICATION_CREDENTIALS=/gcloud/adc.json chronochunk
```

On a Google Cloud VM none of this is needed: the bot signs in as the VM's service account.

To run it on a server and keep its data between rebuilds, use `deployment/docker-compose.yml`. The comments at the top of that file say where each file goes. `deployment/cloud-init.yml` sets up a fresh Ubuntu VM for it.

The bot runs inside the container as user 1000, not root. The folders mounted for `user_data`, `logs` and `state` must belong to that user: `sudo chown -R 1000:1000 data`.

## Where it runs

The live bot runs on one small Google Cloud VM, inside Google's free tier. It ran on an Azure VM until November 2026. Type `/setup` in Discord to see the same facts from the running bot, with the values it is using right now.

| What | Value |
| --- | --- |
| Host | Google Cloud VM `chronochunk`, type `e2-micro` (1 GiB of RAM), zone `us-central1-a`, Ubuntu 24.04, project `adorio`. Runs as the service account `chronochunk-bot`, which may only call Vertex AI |
| Swap | 2 GiB, because image builds need more than 1 GiB. The bot locks its own memory in RAM (`src/memory_lock.py`, allowed by `ulimits: memlock: -1` in the compose file), so the kernel cannot move it to the swap file while it sits idle. Before that, the first command after a quiet stretch waited while the bot was read back from disk, and slash commands timed out. `vm.swappiness` is 10 (in `/etc/sysctl.d/90-chronochunk.conf`), which made that rarer but did not stop it |
| Runs in | Docker Compose, from `deployment/docker-compose.yml`. One container named `chronochunk`. |
| Container limits | 640 MB of memory, 256 processes, user 1000, no Linux capabilities. It restarts by itself unless stopped. |
| Health check | `http://localhost:8080/health` once a minute. `/status` on the same port gives the version and uptime as JSON. |
| Chat model | Gemini `gemini-3.1-flash-lite` on Vertex AI, reasoning `low`. It also picks facts out of messages after the answer is sent |
| Heavy model | `gemini-3.8-flash`, for study sets, detailed answers, rewrites and documents |
| Safety filters | Every adjustable Gemini safety category is set to `OFF` |
| Data | One SQLite file, `state/chronochunk.db`, kept on the host so a rebuild does not touch it |
| Backups | A copy of that file in `state/backups` at startup and once a day. The newest 7 are kept. They are on the same disk, so they do not cover losing the VM. |
| Deploys from | The `main` branch |

### Folders on the server

Everything is under `/opt/chronochunk`:

- `app/` is a git checkout of `main`. The image is built from it.
- `docker-compose.yml` is a copy of `deployment/docker-compose.yml`. Copy it again when that file changes.
- `.env` holds the secrets. It is not in the repo.
- `data/user_data`, `data/logs` and `data/state` are mounted into the container and belong to user 1000.

### Settings

Secrets go in `.env` on the server:

| Name | What it is |
| --- | --- |
| `DISCORD_TOKEN` | The bot's Discord token |
| `TAVILY_API_KEY` | Key for web search. Optional. |

Vertex needs no key: the bot signs in as the VM's service account. Only for `AI_PROVIDER=azure` do `AZURE_OPENAI_KEY` and `AZURE_OPENAI_ENDPOINT` go here, and only for `AI_PROVIDER=openai` do `AI_API_KEY` and `AI_BASE_URL`.

These are set in `docker-compose.yml`, which wins over `.env`:

| Name | Value on the server |
| --- | --- |
| `AI_PROVIDER` | `vertex` |
| `VERTEX_PROJECT` | `adorio` |
| `AI_CHAT_MODEL` | `gemini-3.1-flash-lite` |
| `AI_HEAVY_MODEL` | `gemini-3.8-flash` |
| `AI_CHAT_REASONING_EFFORT` | `low` |
| `EMBEDDING_DEPLOYMENT` | `text-embedding-3-small` |

Everything else uses the default from `config/config.py` unless `.env` sets it:

| Name | Default | What it does |
| --- | --- | --- |
| `AI_MONTHLY_BUDGET_USD` | 20 | The bot stops calling the model past this much in a billing month |
| `AI_DAILY_BUDGET_USD` | 2.50 | The same, per day |
| `AI_BUDGET_RESET_DAY` | 14 | Day of the month the billing month starts |
| `AI_USER_DAILY_BUDGET_USD` | 0.50 | What one person may use in a day |
| `AI_USER_WEEKLY_BUDGET_USD` | 1.50 | What one person may use over 7 days |
| `AI_UNLIMITED_USER_IDS` | empty | Discord user ids the two limits above skip, separated by commas |
| `AI_REQUEST_TIMEOUT_SECONDS` | 90 | Hard deadline for one chat reply |
| `AI_FILE_REQUEST_TIMEOUT_SECONDS` | 180 | Hard deadline for a reply that may build files |
| `AI_MODEL_TIMEOUT_SECONDS` | 45 | Timeout for one model call; retries are kept to one |
| `AI_MAX_CONCURRENT_REQUESTS` | 4 | Replies that may call the model at the same time |
| `AI_MAX_QUEUED_REQUESTS` | 20 | Replies that may wait for a model slot before the rest are turned away |
| `AI_QUEUE_WAIT_SECONDS` | 10 | How long a reply waits for a slot before it is turned away |
| `AI_MAX_MODEL_CALLS_PER_REPLY` | 24 | Model calls one reply may make |
| `AI_MAX_REPLY_COST_USD` | 0.25 | Model spend one reply may reach |
| `MUSIC_REQUESTS_PER_USER` | 15 | Songs one person may request per 10 minutes |
| `MUSIC_REQUESTS_PER_GUILD` | 40 | Songs one server may request per 10 minutes |
| `MUSIC_CONTROLS_PER_USER` | 60 | Skips, pauses, volume changes and so on one person may use per 10 minutes |
| `MUSIC_MAX_QUEUE_PER_GUILD` | 25 | Songs one server may queue |
| `MUSIC_MAX_SONGS_PER_USER` | 8 | Songs one person may have queued |
| `MUSIC_IDLE_SECONDS` | 600 | The bot leaves voice after this long with nothing playing and no music commands |
| `MUSIC_ALONE_SECONDS` | 600 | The bot leaves voice after this long with nobody else in the channel |
| `PDF_PAGE_NOTES` | `auto` | `auto`, `on` or `off`: whether the bot describes PDF pages from pictures of them |
| `PDF_NOTES_KEEP_DAYS` | 7 | Days a PDF's page descriptions are kept |
| `LOG_RETENTION_DAYS` | 30 | Days a log file is kept |
| `REPLY_LOG_PATH` | `state/replies.sqlite3` | Local encrypted SQLite copy of each reply, for tracing a bad answer |
| `REPLY_LOG_KEEP_DAYS` | 30 | Days a reply log row is kept |
| `REPLY_LOG_KEY` | empty | Fernet key for the reply log. When empty, a key is made at `REPLY_LOG_KEY_PATH` |
| `REPLY_LOG_KEY_PATH` | `state/reply_log.key` | Where the generated reply-log key is kept, mode 0600 |
| `JOIN_IN_SECONDS` | 30 | Seconds after a call in which the bot may answer a message nobody addressed to it. 0 turns it off. |
| `JOIN_IN_CHANCE` | 0.5 | How likely the bot is to take that chance, from 0 to 1. It is decided once per call, before the model is asked. |
| `COURSES_FILE` | `state/courses.db` | The course material the bot searches. See [Course material](#course-material). |
| `TEST_BOT_ID`, `TEST_CHANNEL_ID` | empty | For testing the live bot: the one other bot it answers, and the one channel it answers it in. Both must be set. |

The message, file, PDF, web, course search and recap limits are in `RATE_LIMITS` in the same file.

### Choosing the AI provider

The bot talks to its model through the OpenAI Chat Completions API, so moving between providers is a settings change. `src/ai_provider.py` reads these and builds the one client every part of the bot uses.

| `AI_PROVIDER` | Also set | Notes |
| --- | --- | --- |
| `vertex` | `VERTEX_PROJECT`, optional `VERTEX_LOCATION` (default `global`) | Gemini on Google Vertex AI. Signs in with Google's default credentials: the VM's service account on Google Cloud, or `gcloud auth application-default login` on a laptop. Every adjustable safety filter is sent as `OFF`. |
| `azure` | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_KEY` | Azure OpenAI. This is the default when `AI_PROVIDER` is not set, so an old `.env` keeps working. |
| `openai` | `AI_BASE_URL`, `AI_API_KEY` | Any other service with an OpenAI-compatible API. |

Course search embeds questions with `EMBEDDING_DEPLOYMENT` (`text-embedding-3-small`), an OpenAI model that Vertex does not serve. On Vertex the course library would have to be embedded again with a Vertex embedding model of the same length, so for now course search tells people it could not search. The live server has no course library yet, so nothing calls it.

To go back to Azure, set the Azure endpoint and key in `.env` and use the commented Azure block in `deployment/docker-compose.yml` instead of the Vertex one. The model names (`AI_CHAT_MODEL`, `AI_HEAVY_MODEL`, `AI_BACKGROUND_MODEL`) work the same way for every provider.

### Backups off the server

The bot copies its database to `state/backups` at startup and once a day, but those copies sit on the VM's own disk. The Azure shutdown in November 2026 lost everything that way, so a nightly job also uploads them to the Cloudflare R2 bucket `chronochunk-backups`, with a copy of the reply log and its key, encrypted on the VM before they leave. R2 deletes them after 30 days.

| Piece | Where |
|---|---|
| Upload script | `deployment/backup/chronochunk-backup`, installed at `/usr/local/bin/chronochunk-backup` |
| Timer | `deployment/backup/chronochunk-backup.timer` and `.service`, daily at 04:00 UTC |
| rclone config | `/etc/chronochunk/rclone.conf` on the VM, root only, mode 600. Template: `deployment/backup/rclone.conf.example`. It holds the R2 token and the encryption password in a form rclone can reverse, so it can decrypt every backup on its own. Treat it like the password |
| Encryption password and salt | Kept off the VM by the owner. Without them the backups cannot be read |

How to restore is in `docs/memory-plan.md`.

### Deploying a change

1. Merge the pull request into `main`.
2. If `deployment/docker-compose.yml` changed, copy it to `/opt/chronochunk/docker-compose.yml` on the server.
3. Run the update script on the server. It pulls `main`, rebuilds the image and restarts the container:

```bash
ssh oakar@146.148.72.172 /opt/chronochunk/update.sh
```

After a restart the log has to say `Memory locked in RAM`. If it says `Memory not locked`, the line gives the reason, and the usual one is a `docker-compose.yml` on the server without the `ulimits` lines. To check a running bot, `VmLck` should be close to `VmRSS` and `VmSwap` should be 0:

```bash
ssh oakar@146.148.72.172 'sudo grep -E "VmRSS|VmLck|VmSwap" /proc/$(sudo docker inspect -f "{{.State.Pid}}" chronochunk)/status'
```

4. Check it came back: `docker logs --tail 50 chronochunk`, or `/setup` in Discord, which shows the new version and a fresh uptime.
5. Check the reply log started too: `docker logs chronochunk | grep "Reply log ready"`, then `docker compose exec bot python -m src.reply_log --tail 1`.

### Setting up a new server

1. Create the VM with the first-boot file. It installs Docker, adds the swap file, makes the folders and clones the repo. On Google Cloud, with a service account that has the Vertex AI User role:

```bash
gcloud compute instances create chronochunk --project adorio --zone us-central1-a \
  --machine-type e2-micro --image-family ubuntu-2404-lts-amd64 --image-project ubuntu-os-cloud \
  --boot-disk-size 30GB --boot-disk-type pd-standard \
  --service-account chronochunk-bot@adorio.iam.gserviceaccount.com --scopes cloud-platform \
  --metadata-from-file user-data=deployment/cloud-init.yml --metadata "ssh-keys=oakar:$(cat ~/.ssh/id_ed25519.pub)"
```

`e2-micro` in us-west1, us-central1 or us-east1 with a 30 GB standard disk is inside Google's free tier. Any other Ubuntu VM works too: pass the same file as its cloud-init user data.

2. Copy `deployment/docker-compose.yml` and `deployment/update.sh` to `/opt/chronochunk/`, and create `/opt/chronochunk/.env` with the secrets above.
3. Give the data folders to the container's user: `sudo chown -R 1000:1000 /opt/chronochunk/data`.
4. Start it: `cd /opt/chronochunk && docker compose up -d --build`.
5. Set up the nightly backup to R2. The owner supplies the R2 token and the encryption password and salt:

```bash
cd /opt/chronochunk/app
sudo apt-get install -y rclone
sudo install -m 755 deployment/backup/chronochunk-backup /usr/local/bin/chronochunk-backup
sudo install -m 644 deployment/backup/chronochunk-backup.service deployment/backup/chronochunk-backup.timer /etc/systemd/system/
sudo install -d -m 700 /etc/chronochunk
# write /etc/chronochunk/rclone.conf from deployment/backup/rclone.conf.example, then:
sudo chmod 600 /etc/chronochunk/rclone.conf
sudo systemctl daemon-reload && sudo systemctl enable --now chronochunk-backup.timer
sudo systemctl start chronochunk-backup.service && sudo journalctl -u chronochunk-backup.service -n 5
```

The last line should end with "backup done". Without this step the new server has no backups off its own disk.

## Commands

Slash commands:

- `/chat <message>` - Talk to the bot. You can attach an image or a file.
- `/tldr <count>` - Sum up the last messages in the channel (default 50, max 200). It also looks at the newest images and files posted in them.
- `/tldr <count> <request>` - Ask about those messages or have the bot make something from them, for example `/tldr 60 what is the best option?` or `/tldr 55 make a pdf of the design discussed here`
- `/info` or `/mydata` - See what the bot has stored about you. Only you see the answer.
- `/help` - How to use the bot. `/help memory`, `/help files`, `/help courses`, `/help music` and `/help limits` explain one topic each.
- `/memory` - See what the bot remembers about you, and `/memory delete:m12` deletes one thing. `/memory view:server` shows a server manager what it learned in their server.
- `/note <text> <visibility>` - Save a link or note from a command, then ask for it later in normal words. `visibility` is `private` (only you, and only in a DM) or `public` (anyone can ask). Works in servers, DMs and group DMs.
- `/forget` - Delete everything the bot has stored about you. `/forget <text>` deletes one fact.
- `/game <max>`, `/guess <number>`, `/end` - The number guessing game
- `/usage` - What you have left today: messages, PDFs, files, web lookups, course searches and your AI limit. Only you see the answer.
- `/courses` - The course material the bot can search: each course, how much it holds (slides, lecture recordings, assignments), its newest slides and lecture recording, and the time of the last sync
- `/model` - Which AI model the bot is running on
- `/setup` - Where the bot runs and the settings it runs with, for developers
- `/stats` - Everything the bot has used so far: AI calls, tokens and cost, by day, by job and by model
- `/recent-posts on|off` - Turn reading of just-posted images and files on or off in a channel (needs Manage Channels)
- `/join-in on|off` - Turn the bot's joining in on messages nobody sent to it on or off in a channel (needs Manage Channels)
- `/uniloom connect|status|disconnect` - Sign the bot in to your Uniloom account so it can read and plan your work there for you. Changes wait for you to press do it. `/help uniloom` explains it
- `/changelog` - What changed in each version, five versions a page with buttons to flip. `/changelog version:3.27.0` shows one version in full.
- `/code` - Link to this repository
- The music commands are listed under [Music commands](#music-commands).

For 30 seconds after someone calls the bot in a channel, it may also answer a message there that nobody addressed to it, when it fits the conversation. When several people talk to it at once, its answer pings the person it is for.

You can also type to the bot without picking a slash command. A message that starts with `/`, a ping, or a reply to one of its messages is chat. After a call the bot may also answer the next message nobody sent to it, within 30 seconds, on a coin flip, and without any course lookup. `/tldr`, `/usage`, `/model`, `/setup`, `/stats`, `/courses` and `/help` work typed as well.

## Reading messages and files

Reply to any message and start your reply with `/`, for example `/read this` or `/summarize`. The bot reads the message you replied to and answers about it. This works for:

- text messages and link previews
- images (png, jpg, webp)
- PDFs: the text, plus a description the bot writes of each page from a picture of it, so tables, charts, diagrams and scanned pages are read too
- markdown, text and code files

You can also attach a file or image to your own `/` message. Pinging the bot works the same as starting with `/`. The `/chat` command takes an optional file too.

You do not have to reply to something that was just posted. If your message points at nothing, the bot reads the images and files from the last 5 messages (up to 30 minutes old), so dropping a screenshot and then typing `/explain this` works. Pasting a link to a Discord message makes the bot read that message's files and images too.

Reading recent posts means other people's images and files go to the model when someone chats right after them. Someone who can manage a channel can turn that off there with `/recent-posts off`. Replies, attachments and `/tldr` keep working.

Limits (also shown by `/help limits`):

- Images up to 5 MB each, files up to 15 MB each.
- 3 images and 4 files per message.
- PDFs are read up to 400 pages. Long text files are cut at 120,000 characters.
- The first question about a PDF takes longer, up to a minute for a long slide deck, while the bot looks at every page. Later questions about the same file are quick, for anyone, for 7 days after it was last used (`PDF_NOTES_KEEP_DAYS`). Set `PDF_PAGE_NOTES` to `off` in `.env` to skip this and read only the text and the first 10 pictures, or to `on` to describe every page of every PDF.
- From recent posts: the last 5 messages, 30 minutes old at most, 2 images and 1 file (cut at 12,000 characters).
- `/tldr`: 5 to 200 messages, plus the newest 6 images and 3 files in them (each cut at 6,000 characters), and 6 recaps per hour per user.
- GIFs, videos, voice messages and Word, Excel or PowerPoint files are not read.

The numbers live at the top of `src/message_context.py` and in `RATE_LIMITS` in `config/config.py`. `/help limits` reads them from there.

## Writing, documents and diagrams

Ask for an email, a proposal, a report, a cover letter or meeting notes and the bot writes it in clean professional English (or the language you asked in). Chat keeps the bot's usual personality. Work text does not.

- Ask for a file and it attaches one: `/write a one page proposal for X as a pdf`, `/turn this into meeting notes as docx`.
- Formats are PDF, DOCX and Markdown. Say "one page" and a PDF is fitted to one page when the text allows it.
- Ask for a diagram or flowchart and it sends a rendered image. Diagrams inside documents are rendered too.
- Diagrams are rendered by the public service mermaid.ink, so the diagram text leaves your server. When mermaid.ink is down, the public service kroki.io is used instead.
- A flowchart that comes out as a wide strip is drawn the other way round so the text stays readable.

How documents are written is set by the Markdown files in `skills/`. Edit them to change the voice or the rules:

- `skills/writer.md` - the writer's role and output format
- `skills/business-writing.md` - structure for emails, proposals, reports and other documents
- `skills/no-ai-tells.md` - words and patterns the writer must never use

## The web

The bot can open links and search the web.

- Give it a link with a request and it reads the page: `/sum up https://example.com/article`.
- Ask about something recent, or tell it to look something up, and it searches: `/search the latest on X`. The answer ends with the links it used.
- Ask for a file in the same message and the document is written from what it found: `/search X and make a one page pdf`.
- Search uses [Tavily](https://tavily.com). Put the key in `.env` as `TAVILY_API_KEY`. Without a key the bot cannot search, and it opens ordinary pages only: PDF links and pages that need JavaScript are read through Tavily.
- A page is downloaded from the bot's own server. When that fails or the page comes back nearly empty, Tavily reads it instead. That covers PDFs and most pages that need JavaScript.
- One reply makes at most 6 lookups. A long page comes back in parts of about 12,000 characters, and the bot asks for the next part only when it needs it. The numbers are at the top of `src/web_tools.py` and `src/tools/web.py`.
- Links to the server itself, private networks and the cloud metadata address are refused.
- The bot cannot log in to sites. Pages behind a login or a paywall mostly come back empty.

## Course material

The bot can answer questions about your university courses from the slides, lecture recordings and assignments of the semester.

- A message that needs the course material is recognised by a routing call before the answer. It reads the message, the one you replied to, the recent chat, and the list of courses and the kinds of material they hold, then decides. A clear class question works without a flag: `/what did the lecture say about heuristic search in the ai class`.
- A flag at the very end is still the sure way to say a message is about a course. `-course`, or `-c`, names the class in your own words; a course code names it directly: `/what is a heuristic -csc340`. A `-c` anywhere else is just text. Small typos in a course name are fine.
- With `-c` and no class named, every course is searched: `/whats due this week -c`.
- A flag turns course mode on for you in that channel for an hour. After it you just keep chatting: `/and what about week 6`. The bot keeps what it looked up, answers from that when it can, and searches again only when it needs something new. A message that is not about class gets a normal answer. Without a flag the bot still checks each message; a rewrite, roleplay or ordinary chat does not bring the material in, and when it cannot tell it asks for the flag.
- `COURSE_SESSION_SECONDS` sets how long course mode stays on (3600).
- The bot looks the material up before it answers, answers from what it found, and ends with the deck and page, the lecture and time, or the assignment, plus the link.
- When the material has no answer, the bot says it could not find one. When it only found something near the topic, it says so and gives the closest thing. It does not answer course facts from memory.
- Ask for a file in the same message and the document is written from what it found: `/make a one page pdf on what the class covered about agents -csc340`.
- Ask when something is due or what was assigned and the answer comes with the list of the course's assignments: the due time in Bangkok time, the days left and the points. Past assignments stay in the list. What one assignment asks for is found by the same search as slides and lectures.
- An assignment is stored as material of its course. The bot does not know who has done, handed in or been graded on anything, and it never says so.
- The assignment list holds what was posted in the Assignments tab of each class team. Work a teacher only gave in class is not in it.
- `/courses` lists the courses it holds, the date of the newest slides and lecture recording of each, and when they were last synced. Ask the bot how up to date it is, or which lecture is the latest it has, and it answers from the same dates.
- The material comes from the course sync in [`sync/`](sync/README.md). It runs on a PC, writes one file, `courses.db`, and uploads it to `data/state` on the server. The bot opens the new file on the next question, with no restart. With no file there, the bot has no course search.
- The search runs in English, and material in Thai is translated when it is synced. For a question in another language the bot searches again with the topic in English.
- A question is embedded with the `text-embedding-3-small` deployment, which is the model the sync embeds the material with. A file embedded with another model is not searched, and the log says so.
- One reply looks the material up at most 3 times in chat or a normal course reply, 6 times for a detailed explanation and 10 times for a study request, the lookup for the message included. A normal lookup returns up to 6 passages, at most 2 from one deck or recording; study requests search wider and also start from a course outline. The numbers are at the top of `src/tools/courses.py` and `src/course_store.py`.

## Privacy

The bot keeps a small record of each person it talks to: their last 20 messages to it, its answers, and facts it picked up. `/info` shows yours and `/forget` deletes it. [PRIVACY.md](PRIVACY.md) lists everything that is stored and which outside services receive your messages.

## AI budget and limits

The bot stops calling the model when it reaches its spending cap, and starts again when the cap resets.

| Setting | Default | Meaning |
|---|---|---|
| `AI_MONTHLY_BUDGET_USD` | 20 | Hard cap per billing cycle |
| `AI_DAILY_BUDGET_USD` | 2.50 | Hard cap per day |
| `AI_BUDGET_RESET_DAY` | 14 | Day of the month the cycle restarts |
| `AI_CHAT_MODEL` | depends on the provider | The chat model. `gemini-3.1-flash-lite` on Vertex, `gpt-5-mini` otherwise. On Azure the old name `AZURE_OPENAI_DEPLOYMENT` still works |
| `AI_HEAVY_MODEL` | empty | A stronger model for study sets, detailed answers, rewrites and documents. Empty uses the chat model |
| `AI_USER_DAILY_BUDGET_USD` | 0.50 | What one person may spend per day |
| `AI_USER_WEEKLY_BUDGET_USD` | 1.50 | What one person may spend over any 7 days |
| `AI_UNLIMITED_USER_IDS` | empty | Discord user ids, separated by commas, with no personal limit |
| `AI_REQUEST_TIMEOUT_SECONDS` | 90 | Hard deadline for one chat reply |
| `AI_FILE_REQUEST_TIMEOUT_SECONDS` | 180 | Hard deadline when the reply may build files |
| `AI_MAX_CONCURRENT_REQUESTS` | 4 | Replies allowed to call the model at once |
| `AI_MAX_QUEUED_REQUESTS` | 20 | Replies allowed to wait for a slot |
| `AI_MAX_MODEL_CALLS_PER_REPLY` | 24 | Model calls one reply may make |
| `AI_MAX_REPLY_COST_USD` | 0.25 | Model spend one reply may reach |
| `AI_CHAT_REASONING_EFFORT` | low | Reasoning effort for chat replies. Must be `none` for gpt-6-luna and gpt-5.6-luna, which do not take tool calls with reasoning on. On Vertex, `none` and `minimal` are sent as `low`, the lightest level Gemini accepts |
| `AI_STUDY_REASONING_EFFORT` | medium | Reasoning for study material, when the reply has no tools. If tools are offered on a model that needs `none`, the chat setting wins |
| `AI_BACKGROUND_MODEL` | empty | A cheaper model for picking facts out of messages. Empty uses the chat model. On Azure the old name `AZURE_OPENAI_BACKGROUND_DEPLOYMENT` still works |
| `AI_MEMORY_EMBEDDING_MODEL` | `gemini-embedding-2` on Vertex, `text-embedding-3-small` elsewhere | The model that embeds memories, so recall finds them by meaning. After a change, old memories are embedded again when the bot starts |
| `CHANNEL_LOG_KEEP_DAYS` | 30 | How long every server message is kept for the nightly summaries. The summaries stay after that |
| `AI_MEMORY_EMBEDDING_LOCATION` | global | The Vertex region for memory embeddings. Only the global region has `gemini-embedding-2` |
| `AI_COURSE_CHECK_DEPLOYMENT` | empty | The model for the routing call that decides whether a message needs course material. Empty uses the chat model |
| `AI_COURSE_CHECK_REASONING_EFFORT` | chat setting | Reasoning effort for the routing call. Production's chat setting is `none`, which its tool-calling model requires |

Set these in `.env`. Costs are estimated from token counts and each model's price, and kept in the database, one row per day and model. `/usage` shows the current totals. Each reply also writes one log line with the images and files it read, the number of model calls and the estimated cost. The $20 monthly cap is the hard backstop; the personal caps are sized so three heavy users for a few days a month stay well under it.

Per user, the bot answers 50 messages per 30 minutes, makes 30 files per day (up to 5 per reply), reads 30 new PDFs in full per day, makes 20 web lookups per day and searches the course material 120 times per day. `/usage` shows each person what they have left.

## Music commands

The bot plays music in the voice channel you are in. A Spotify link is looked up by its title and artist and played from YouTube.

- `/music <link or search>` - Play music from YouTube or Spotify
- `/skip` - Skip to the next song
- `/pause` - Pause the current song
- `/resume` - Resume playback
- `/stop` - Stop playback and leave the voice channel
- `/queue` - Show the current queue
- `/volume <0-100>` - Set the volume
- `/relate` - Play a song related to the current one (YouTube recommendations)
- `/help music` - How music works, who can control it, and the limits

`/skip`, `/pause`, `/resume`, `/stop` and `/volume` need the Manage Server permission. A server may queue 25 songs, and one person may have 8 in the queue. One person may request 15 songs and use 60 controls per 10 minutes, and a server 40 songs. `MUSIC_MAX_QUEUE_PER_GUILD`, `MUSIC_MAX_SONGS_PER_USER`, `MUSIC_REQUESTS_PER_USER`, `MUSIC_REQUESTS_PER_GUILD` and `MUSIC_CONTROLS_PER_USER` in `.env` change them.

The bot leaves voice after 10 minutes with nobody else in the channel, or 10 minutes with nothing playing and no music commands. A song that is still playing never counts as idle, so a long one is not cut off. `MUSIC_ALONE_SECONDS` and `MUSIC_IDLE_SECONDS` change the two times. Any YouTube link works (watch, playlist, Shorts, `music.youtube.com`, the mobile site), and a playlist plays its first song.

Examples:

- `/music https://www.youtube.com/watch?v=dQw4w9WgXcQ` - Play from YouTube URL
- `/music https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT` - Play from Spotify URL
- `/music lofi beats` - Search and play
- `/relate` - Get a related song to the currently playing one

## Development

- The version number is in `src/version.py`. Every change is listed in [CHANGELOG.md](CHANGELOG.md). Change both in the same commit and tag it, for example `git tag v3.0.0`.
- Tests run in the test stage of the bot's Docker image:

```bash
docker build --target test -t chronochunk:dev .
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD":/app -w /app chronochunk:dev python -m pytest tests/unit tests/integration -q -p no:cacheprovider
```

- The same image has the linter and the type checker. Their settings are in `pyproject.toml`:

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/app -w /app chronochunk:dev ruff check .
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/app -w /app chronochunk:dev pyright
```

- GitHub Actions runs the linter, the type checker and the tests on every pull request and on every push to `main` (`.github/workflows/tests.yml`).
- Changes are made on a branch, such as `feature/web-search` or `fix/spotify-links`, and reach `main` through a pull request once the tests pass. The server runs `main`.
- Packages are pinned. `requirements.in` lists what the bot imports and `requirements.txt` is built from it. To change a version, edit `requirements.in` and run the command at the top of that file. `requirements-dev.in` works the same way for the test packages.
- Data is in two SQLite files: `state/chronochunk.db` for the bot's memory and `state/replies.sqlite3` for the encrypted reply log. To look inside: `sqlite3 state/chronochunk.db ".tables"`. The schema is the `MIGRATIONS` list in `src/database.py`. To change it, add a new entry at the end. The reply log is not included in the database backups below.
- The bot copies that file to `state/backups/chronochunk-<day>.db` at startup and once a day, and keeps 7 copies. To go back to one: stop the bot, delete `state/chronochunk.db-wal` and `state/chronochunk.db-shm` if they exist, copy the backup over `state/chronochunk.db`, and start the bot.
- Logs go to `logs/chronochunk.log`. A new file starts each day and files older than 30 days are deleted.
- Every answer also writes an encrypted row to `state/replies.sqlite3`: who and where, the message, the conversation history, the attached context, the routing answer, every tool call and what it returned, the reply, files, sources, model, reasoning effort, cost and latency. Rows older than `REPLY_LOG_KEEP_DAYS` are deleted. The payload is a Fernet token; the database stores only a keyed user hash and non-text metadata. Set `REPLY_LOG_KEY` or keep the generated `state/reply_log.key` (mode 0600) to read it.
- Read the reply log on the server with the built-in command:
  ```bash
  docker compose exec bot python -m src.reply_log --tail 20
  docker compose exec bot python -m src.reply_log --tail 20 --json
  docker compose exec bot python -m src.reply_log --user 123456789 --tail 50
  ```
  The file and key live in the mounted `state/` folder, so they survive a rebuild. On startup the log prints `Reply log ready at ...`; if that line is missing, the bot says why and keeps answering without the debug log.
- Every answer writes an `Answered <name> in ...` line to the log with the seconds each step took: history, context, model and tools, and send. Start there when a reply was slow.

### Project structure

```
ChronoChunk/
├── run.py                     # Starts the bot
├── config/
│   ├── config.py              # Settings and limits
│   └── ai_config.py           # The bot's personality prompt
├── skills/                    # Rules the document writer follows
├── src/
│   ├── bot.py                 # Wires the parts together
│   ├── message_processor.py   # Decides which messages get an answer
│   ├── message_handler.py     # Channel history and context
│   ├── message_context.py     # Reads replies, images and files
│   ├── pdf_notes.py           # Describes PDF pages from pictures of them
│   ├── ai_response_handler.py # Talks to the model and runs the reply loop
│   ├── tools/                 # What the model can do: one file per group of tools
│   │   ├── base.py            # The interface every tool implements
│   │   ├── documents.py       # create_document and create_diagram
│   │   ├── web.py             # open_url and web_search
│   │   └── courses.py         # search_course, the lookup for a course message, and /courses
│   ├── document_builder.py    # Turns Markdown into PDF, DOCX and diagram images
│   ├── web_tools.py           # Fetches pages and calls the search service
│   ├── course_store.py        # The course material file and its search
│   ├── course_scope.py        # The -c, -course and -csc340 flags: is a message about a course, and which
│   ├── course_need.py         # The routing call that decides whether a reply needs the course material
│   ├── course_retrieval.py    # One lookup: passages, the dated assignment list, and how good the match is
│   ├── course_session.py      # Course mode: what was looked up for a person, kept for an hour
│   ├── slash_commands.py      # Slash commands
│   ├── command_handler.py     # Typed /tldr, /usage, /courses and /help
│   ├── database.py            # The SQLite database and its schema
│   ├── user_store.py          # What is stored about each user
│   ├── user_data_manager.py   # Picks facts about users out of what they say
│   ├── legacy_import.py       # One-time copy of the old JSON files into the database
│   ├── usage_guard.py         # AI spending cap
│   ├── rate_limiter.py        # Limits per user
│   ├── music_manager.py       # Music
│   ├── game_manager.py        # Guessing game
│   └── web_server.py          # Health check page
├── sync/                      # Collects the course material on a PC
├── tests/
├── deployment/                # Docker Compose and VM setup
├── requirements.in            # Packages the bot imports
└── requirements.txt           # Every package, pinned
```

## Contributing

1. Fork the repo
2. Create feature branch (`git checkout -b feature/cool-new-thing`)
3. Commit changes (`git commit -am 'Added some cool new thing'`)
4. Push branch (`git push origin feature/cool-new-thing`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
