"""The /help menu. Built in one place so the slash command and a typed /help show the same thing."""
from typing import List

import discord

from config.config import Config
from src.tools.documents import MAX_FILES_PER_REPLY
from src.version import __version__
from src.setup_info import span as _span
from src.message_context import (
    MAX_FILE_BYTES, MAX_FILE_CHARS, MAX_FILES, MAX_IMAGE_BYTES, MAX_IMAGES, MAX_PDF_PAGES, RECENT_FILE_CHARS,
    RECENT_MAX_FILES, RECENT_MAX_IMAGES, RECENT_POST_MINUTES, RECENT_POSTS, TLDR_FILE_CHARS, TLDR_MAX_FILES,
    TLDR_MAX_IMAGES,
)

MB = 1024 * 1024


PRIVACY_URL = "https://github.com/Mykal-Steele/ChronoChunk/blob/main/PRIVACY.md"

def _window(seconds: int) -> str:
    """A rate limit window in words: 'a day', 'an hour' or 'every 30 min'."""
    if seconds == 86400:
        return "a day"
    if seconds == 3600:
        return "an hour"
    return f"every {seconds // 60} min"


def limit_lines() -> List[str]:
    """The bot's limits in its own voice, read from the settings that enforce them."""
    chat_count, chat_window = Config.RATE_LIMITS["chat"]
    file_count, file_window = Config.RATE_LIMITS["file"]
    tldr_count, tldr_window = Config.RATE_LIMITS["tldr"]
    pdf_count, pdf_window = Config.RATE_LIMITS["pdf"]
    web_count, web_window = Config.RATE_LIMITS["web"]
    course_count, course_window = Config.RATE_LIMITS["course"]
    return [
        f"Images: PNG, JPG or WebP, up to {MAX_IMAGE_BYTES // MB} MB each. Files: PDF, MD, TXT and code files, up to {MAX_FILE_BYTES // MB} MB each",
        f"I read up to {MAX_IMAGES} images and {MAX_FILES} files per message",
        f"PDFs: the first {MAX_PDF_PAGES} pages. I look at every slide, so tables, charts and diagrams count. The first look at a big deck takes up to a minute",
        f"Long text files get cut at {MAX_FILE_CHARS:,} characters",
        f"Stuff posted right before ur message: the last {RECENT_POSTS} messages, {RECENT_POST_MINUTES} min old at most, "
        f"{RECENT_MAX_IMAGES} images and {RECENT_MAX_FILES} file (cut at {RECENT_FILE_CHARS:,} characters)",
        f"`/tldr`: 5 to 200 messages, plus the newest {TLDR_MAX_IMAGES} images and {TLDR_MAX_FILES} files in them "
        f"(each cut at {TLDR_FILE_CHARS:,} characters). {tldr_count} recaps {_window(tldr_window)}",
        f"Chat: {chat_count} messages {_window(chat_window)}. Files I make: {file_count} {_window(file_window)}, "
        f"{MAX_FILES_PER_REPLY} per reply",
        f"New PDFs I read in full: {pdf_count} {_window(pdf_window)}. Web lookups: {web_count} {_window(web_window)}. "
        f"Course searches: {course_count} {_window(course_window)}. `/usage` shows what u have left",
        "Cant read yet: GIFs, videos, voice messages, Word, Excel and PowerPoint files",
    ]


def build_music_help_embed() -> discord.Embed:
    """/help music: how to play, every music command, and the limits from the settings that enforce them."""
    per_user, window = Config.RATE_LIMITS["music"]
    per_guild, guild_window = Config.RATE_LIMITS["music_guild"]
    controls, control_window = Config.RATE_LIMITS["music_control"]
    playing = [
        "Join a voice channel first, then `/music <song or link>`",
        "A YouTube link, a Spotify track link, or just words: `/music never gonna give you up`, `/music sad lofi for studying`",
        "A playlist link only plays its first song",
        "`/relate` adds a song like the one playing, picked from YouTube's mix",
        "I cant start songs from chat. Ask me in chat and I'll point u to `/music`",
    ]
    control = [
        "`/queue` what's playing and what's next",
        "`/skip`, `/pause`, `/resume` the song playing now",
        "`/volume <0-100>` how loud I am",
        "`/stop` stop, clear the queue and leave voice",
        "Skip, pause, resume, volume and stop need Manage Server, so one person cant skip everyone's songs",
    ]
    limits = [
        f"{per_user} songs per person {_window(window)}, {per_guild} per server {_window(guild_window)}"
        if guild_window != window else f"{per_user} songs per person and {per_guild} per server {_window(window)}",
        f"{controls} controls per person {_window(control_window)}",
        f"{Config.MUSIC_MAX_QUEUE_PER_GUILD} songs in the queue, {Config.MUSIC_MAX_SONGS_PER_USER} from one person",
        f"I leave voice after {_span(Config.MUSIC_ALONE_SECONDS)} with nobody else in the channel, "
        f"or after {_span(Config.MUSIC_IDLE_SECONDS)} with nothing playing. A long song never gets cut off",
    ]
    return _page("ChronoChunk music", "How music works, my g", [("Playing", playing), ("Controls", control), ("Limits", limits)])


def _bullets(lines: List[str]) -> str:
    return "\n".join(line if line.startswith("- ") else f"- {line}" for line in lines)


def _page(title: str, description: str, fields: List[tuple]) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=0x9B59B6)
    for name, lines in fields:
        embed.add_field(name=name, value=_bullets(lines), inline=False)
    # A footer shows no formatting, so no backticks in it
    embed.set_footer(text=f"ChronoChunk v{__version__} | /help goes back to the start")
    return embed


def build_help_embed() -> discord.Embed:
    """The start page: how to talk to the bot, the commands people use most, and where the rest is."""
    embed = discord.Embed(
        title="ChronoChunk",
        description=("Yo my g. U dont need commands for most stuff: reply to one of my messages, ping me, "
                     "or start a message with `/` and say what u want, like `/explain this` or `/write an email to my prof`"),
        color=0x9B59B6,
    )
    embed.add_field(name="The main ones", value=_bullets([
        "`/chat <message>` talk to me from the command list",
        "Reply to any message with `/` and what u want (`/summarize`, `/read this`) and I read it and whatever is attached",
        "`/tldr <count>` catch up on what was said here",
        "`/music <song>` play something in ur voice channel",
        "`/usage` what u have left today",
    ]), inline=False)
    embed.add_field(name="I remember stuff", value=_bullets([
        "Tell me to remember something or note a link and I keep it, then just ask for it later in normal words",
        "`/memory` shows what I know about u",
    ]), inline=False)
    embed.add_field(name="More help", value=_bullets([
        "`/help memory` notes, private notes, how I learn, seeing and deleting what I know",
        "`/help files` images, PDFs, links, making docs and diagrams, searching the web",
        "`/help courses` class slides, recordings and due dates",
        "`/help music` all the music commands and who can control them",
        "`/help limits` how much u can do and what I cant read yet",
        "`/help uniloom` using ur Uniloom board through me",
    ]), inline=False)
    embed.add_field(name="Other commands", value=_bullets([
        "`/info` or `/mydata` the facts I picked up about u. `/forget` deletes everything about u",
        "`/game`, `/guess`, `/end` a number guessing game. `/good-boy` a smiley face",
        "`/changelog` what changed in each version of me. `/model` which AI I'm on. `/setup` how I'm set up",
        "`/stats` what I used so far. `/code` my source code. `/privacy` what I keep about u",
    ]), inline=False)
    embed.add_field(name="Ur data", value=_bullets(_data_lines()), inline=False)
    embed.set_footer(text=f"ChronoChunk v{__version__}")
    return embed


def _data_lines() -> List[str]:
    return [
        "What u teach me is kept with ur name and shared with every server I'm in, unless u make it a private note",
        f"I keep what's said in server channels for {Config.CHANNEL_LOG_KEEP_DAYS} days, and ur last 20 messages to me",
        "What u send me goes to the AI model to answer. `/help memory` has the rest and how to delete it",
        f"The full list is at <{PRIVACY_URL}>",
    ]


def build_privacy_embed() -> discord.Embed:
    """/privacy: what the bot saves, what it does not, who else gets it, and how to delete it. Kept in line with PRIVACY.md."""
    chan = Config.CHANNEL_LOG_KEEP_DAYS
    reply = Config.REPLY_LOG_KEEP_DAYS
    return _page("Privacy", "What I save, what I dont, and how to delete it. This is a short version of the full policy", [
        ("What I save about u (until u run `/forget`)", [
            "Ur Discord user ID and display name",
            "Ur last 20 messages to me and my answers",
            "Short facts I pick up, like \"likes hiking\", and the topics u talk about",
            "What u teach me, with ur name, the server, the channel and the time. This is shared with every server I'm in",
            "Lessons on how u want me to act, like \"keep it short\"",
        ]),
        ("What I save from server channels", [
            f"Every message in channels I can read, even from people who never talk to me, with name, channel and time. Deleted after {chan} days",
            "A short summary of each busy channel day, written by the AI each night. Kept after the messages are deleted",
            f"Ur reactions on my replies, for {chan} days",
        ]),
        ("Kept only for a while", [
            f"An encrypted log of each reply: the message, the recent chat, any file or web text I read, and my answer. Deleted after {reply} days",
            "Page descriptions of a PDF, for 7 days after last use, with no filename and nothing about who sent it",
            "Times of ur recent requests, for up to a day, to enforce the limits",
            "Course mode lookups, in memory only, for an hour",
        ]),
        ("What I dont save", [
            "The images, PDFs and files themselves, only the text I read from them",
            "DMs are not added to the channel log (ur last 20 messages to me are still kept)",
            "The plain server log does not record what u wrote",
            "Ur Uniloom password. If u connect Uniloom I keep encrypted sign-in tokens only",
            "Grades or who handed in what. Course files are the same for everyone",
        ]),
        ("Who else gets it", [
            "The AI provider (Google Gemini) gets ur message, the recent chat, ur saved facts and any file u point me at, on every answer",
            "Tavily gets ur search words, YouTube and Spotify get ur song searches",
            "Encrypted nightly backups go to Cloudflare R2 and are deleted after 30 days",
        ]),
        ("See or delete it", [
            "`/mydata` shows what I have on u, only u see it. `/memory` lists what I remember, `/memory delete:<code>` deletes one",
            "`/forget` deletes everything about u, `/forget <text>` deletes one fact",
            "Deleted stuff is gone from my database at once, from server backups after 7 days, and from R2 within 37 days",
            f"Full policy: <{PRIVACY_URL}>",
        ]),
    ])


def _memory_page() -> discord.Embed:
    days = Config.CHANNEL_LOG_KEEP_DAYS
    return _page("How my memory works", "I remember what people tell me, across every server I'm in. Heres how it works and how to clean it up", [
        ("Teaching me", [
            "Just say it: `remember the exam moved to tuesday` or `btw im vegetarian`. I keep who told me, when and where",
            "If u correct something I swap the old one out. What u say about urself only u can correct, though a server manager can still delete it",
            "Ask about it later in any server, in ur own words, and I'll tell u who said it",
        ]),
        ("Notes", [
            "`note down this link, its for my korean presentation` and I keep it",
            "Or use `/note` with the link, then pick only me or anyone",
            "If u dont say who can see it, I ask: public (anyone can ask me for it) or private (only u)",
            "Say it up front to skip the question: `save this privately: ...` or `remember this for everyone: ...`",
            "To get it back just ask: `whats the link for my korean presentation`",
            "Private notes only come back in a DM with me, since everyone in a channel can read my reply",
        ]),
        ("Did it save?", [
            "When I really save something, my reply ends with a small grey line like `saved as m12` or `saved as m12 (private)`",
            "No line means nothing got saved, even if I said noted. Just ask again",
        ]),
        ("How I act with u", [
            "Tell me what u want: `stop roasting me`, `keep it short`, `talk to me in thai`. I stick to it in every server",
            "A rule for the whole server (`keep answers short here`) only counts in that server, and it cant be about a person",
            "I also learn from 👍 and 👎 on my replies. I go through those once a night",
        ]),
        ("What I keep from chats", [
            f"I keep what's said in server channels for {days} days. DMs are not kept this way",
            "Each night I write every busy channel's day down in a few lines, so I can tell u what happened on the 3rd",
            "I only bring those up in the same server, for people who can see that channel",
        ]),
        ("Seeing and deleting", [
            "`/memory` shows what u taught me, what others told me about u, how u asked me to act and the days ur in. Only u see it",
            "Every item has a code like m12, l3 or d5. `/memory delete:m12` deletes that one",
            "`/memory view:server` shows what I learned in this server (needs Manage Server). Managers can delete stuff from their own server",
            "`/forget` deletes everything about u at once. `/forget <text>` deletes one fact. `/info` shows the facts I picked up",
        ]),
    ])


def _files_page() -> discord.Embed:
    return _page("Files, links and the web", "I can read stuff, write stuff and look things up", [
        ("Reading", [
            "Reply to a message with `/` and what u want, like `/read this` or `/summarize`. I read the message and whats attached",
            "Images, PDFs (the pictures inside them too) and MD, TXT or code files. Attach one to ur own `/` message and I read that too",
            "Something was just posted? No need to reply, just type `/explain this`. `/recent-posts off` stops that in a channel (needs Manage Channel)",
            "Paste a link to a Discord message and I read that message and its files",
        ]),
        ("Catching up", [
            "`/tldr <count>` sums up the last messages here (50 by default, up to 200), pictures and files included",
            "`/tldr <count> <question>` asks about them or makes something from them: `/tldr 60 what did we decide`",
        ]),
        ("Writing", [
            "Ask for an email, report, proposal or notes and I write it properly, no slang",
            "Say PDF or DOCX (`/make this a pdf`) and I attach the file. Ask for a diagram or flowchart and I send a picture",
        ]),
        ("The web", [
            "Give me a link and what u want (`/sum up https://...`) and I open the page",
            "Ask about something recent or say look it up and I search the web, with links to where I got it",
            "I cant log in to sites, so pages behind a login or paywall mostly come back empty",
        ]),
        ("Talking in a channel", [
            "Pinging me works the same as starting with `/`",
            "Right after someone talks to me I might jump in on other messages for a bit. `/join-in off` stops that in a channel",
        ]),
    ])


def _courses_page() -> discord.Embed:
    return _page("Course material", "I can look things up in ur class slides, lecture recordings and assignments", [
        ("Asking", [
            "End a message with `-c`: `/what did the ai lecture say about search -c`. A course code works too: `-csc340`",
            "After that just keep chatting. Course mode stays on for u for an hour, and I look things up when I need to",
            "`/whats due this week -c` lists assignments with due dates and time left",
        ]),
        ("What I have", [
            "`/courses` shows which courses I have, how much of each, and when they were last synced",
            "If `/courses` says I have none, course search is off for now and `-c` wont find anything",
        ]),
    ])


def _uniloom_page() -> discord.Embed:
    return _page("Uniloom", "Uniloom is a project tracker. Connect ur account and I can read and plan ur work there for u", [
        ("Connecting", [
            "Just ask me something about it, like `whats left on my uniloom board`. The first time I give u a Connect Uniloom button",
            "The button gives u a sign-in link only u can see. Sign in, allow ChronoChunk, and I answer what u asked",
            "`/uniloom connect` does the same without asking anything. `/uniloom status` says who I'm connected as",
            "U need to have signed in on the Uniloom website once first",
        ]),
        ("Using it", [
            "Ask in normal words: `whats on TG-12`, `make a slice for the login page under TG-4`, `what am i assigned`",
            "I look things up straight away. A change waits until u press do it under my message, and cancel stops it",
            "I can do what ur account can do in Uniloom, except moving things to Ready or Done. Thats for people on the website",
        ]),
        ("Whose it is", [
            "I only use ur account when u ask me. If someone else asks, I use theirs, never urs",
            "Only u can press ur buttons. My answers show in the channel like any other message, so others can see what changed",
            "`/uniloom disconnect` signs me out. `/forget` does too, along with everything else",
            "I keep ur sign-in encrypted. It runs out after 30 days without use, then I just ask u to connect again",
        ]),
    ])


def _limits_page() -> discord.Embed:
    return _page("Limits", "So nobody burns through everything. `/usage` shows what u have left", [
        ("Limits", limit_lines()),
    ])


# Each /help page by its topic word, for the slash command and for typed '/help <topic>'
TOPICS = {
    "memory": _memory_page,
    "files": _files_page,
    "courses": _courses_page,
    "music": build_music_help_embed,
    "limits": _limits_page,
    "uniloom": _uniloom_page,
}


def build_topic_help(topic: str) -> discord.Embed:
    return TOPICS[topic]()
