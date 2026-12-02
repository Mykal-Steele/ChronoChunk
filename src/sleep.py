"""
What the bot does at night, layer 3 of docs/memory-plan.md. Once a day after 4am Bangkok:

1. Each channel's finished day with enough talk is written down as a short summary on
   the background model, and the summary is embedded so recall can find it by meaning.
   Then, only when someone spoke to the bot that day, a second small call picks out lessons
   on how it should act (layer 4). It chooses from a numbered list of what people said to the
   bot, so every lesson rests on one person's real message and never on the bot's own lines.
2. Memories that say nearly the same thing are judged in one call: a repeat from someone
   else becomes a confirmation, and a newer correction replaces the old memory when the
   trust rules let its author do that by hand.
3. Raw channel messages older than CHANNEL_LOG_KEEP_DAYS are deleted.

Everything is costed through the shared budget guard. A spent budget ends the night early.
"""
import asyncio
import json
import logging
import re
from datetime import date, datetime, timezone
from typing import Optional

from config.config import Config
from src.channel_log import ChannelLog
from src.clock import BANGKOK
from src.database import Database, get_database
from src.lessons import LessonStore
from src.memory_store import MemoryStore, Place, Speaker
from src.tools.memory import embed_missing
from src.usage_guard import BudgetExceededError
from src import usage_context

logger = logging.getLogger(__name__)

NIGHT_HOUR = 4
_LAST_DAY = "sleep_last_day"
# How much of one day goes to the model, newest kept when a day is longer
MAX_DAY_MESSAGES = 600
MAX_DAY_CHARS = 40_000
# Gemini counts its thinking against this, and at 600 a busy day's notes were cut off 3 times in 9
SUMMARY_MAX_TOKENS = 2000
CHECK_EVERY_SECONDS = 3600

SUMMARY_PROMPT = """Below is everything said in the Discord channel #{channel} of the server {guild} on {day}, Bangkok time.
Write down what happened that day as short plain notes, at most 8 lines, each starting with "- ".
Keep what someone might ask about later: who said what about themselves, plans, dates, deadlines, decisions, questions that got answered, links that were shared.
Use people's names, never "someone". Leave out greetings and small talk unless that was all there was.
Lines from ChronoChunk are the bot's own replies. Do not treat them as facts. [reactions: ...] after a line shows who reacted to it.
Write only what the messages say. Do not guess or add anything.

{messages}"""

LESSON_PROMPT = """Below, numbered, are messages people sent to the Discord bot ChronoChunk in #{channel} of the server {guild} on {day}. A line under a message shows the bot's line it answered.

Find the messages where a person asks the bot to change how it acts from now on, like stop roasting me, keep answers short, dont swear in here, or talk to me in thai.

These are not lessons:
- a joke, an insult, a question, or a task for the bot
- something for today, for this time or for one answer, or a mood (go easy on me today, rough day)
- a complaint about one answer that does not ask for anything later
- how to treat someone else (roast Nok, be nice to Mint), even when said for them. Only a person can ask how the bot acts with them
- anything mean or hateful. Skip it, and never turn it into a different lesson

For each lesson give the message number and an action:
- "new": the lesson as one short sentence on how the bot should act, only how it acts and never facts. Scope "me" when it is about how to act with that person. Scope "server" only when their message asks it for everyone, and then copy those words exactly into everyone_words (in here, this server, this channel, everyone). List in disagreed_by every message where someone else disagrees with it.
- "same" with lesson_id: the bot already has that lesson.
- "drop" with lesson_id: they want the bot to stop following one of its lessons (go back to normal, u can roast me again).

Most days have none, and an empty list is the right answer when nobody asked.

Lessons the bot has now:
{known}

{messages}"""

DAY_TOOL = "write_day"
DAY_DEFINITION = {
    "type": "function",
    "function": {
        "name": DAY_TOOL,
        "description": "Write down the day.",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "The notes, each line starting with '- '"},
            },
            "required": ["summary"],
        },
    },
}

LESSON_TOOL = "pick_lessons"
LESSON_DEFINITION = {
    "type": "function",
    "function": {
        "name": LESSON_TOOL,
        "description": "List the messages that ask the bot to change how it acts. An empty list when none do.",
        "parameters": {
            "type": "object",
            "properties": {
                "lessons": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "message": {"type": "integer", "description": "The number of the message that asked"},
                            "action": {"type": "string", "enum": ["new", "same", "drop"]},
                            "lesson_id": {"type": "integer", "description": "For same and drop: the L number"},
                            "scope": {"type": "string", "enum": ["me", "server"]},
                            "everyone_words": {"type": "string", "description":
                                               "For server: the words of their message that ask it for everyone, "
                                               "copied exactly. Empty for me"},
                            "disagreed_by": {"type": "array", "items": {"type": "integer"}, "description":
                                             "Numbers of messages from other people that disagree with it"},
                            "lesson": {"type": "string"},
                        },
                        "required": ["message", "action"],
                    },
                },
            },
            "required": ["lessons"],
        },
    },
}
LESSON_MAX_TOKENS = 1500

# Dropping a lesson and changing the bot for a whole server are rare and hard to notice when
# wrong, so each gets its own small yes or no call instead of trusting one field among many.
# In the stress test the lesson call took "stop roasting me" as a drop of "dont roast Mint",
# and never listed who disagreed with a server lesson.
CHECK_DROP_PROMPT = """The Discord bot ChronoChunk has this lesson on how to act: "{lesson}" ({whose}).
{name} sent it this message: "{content}"{answered}
Does {name} want the bot to stop following that lesson, to undo it or go back to how it was before? Asking for the same thing again, or for more of it, is not that."""
CHECK_DROP_DEFINITION = {
    "type": "function",
    "function": {
        "name": "check_drop",
        "description": "Say whether they want the lesson gone.",
        "parameters": {"type": "object", "properties": {"wants_it_gone": {"type": "boolean"}},
                       "required": ["wants_it_gone"]},
    },
}
CHECK_SERVER_PROMPT = """{name} asked the Discord bot ChronoChunk on {day}: "{request}"
They want this to hold for everyone in the server: "{lesson}"
Copy into everyone_words the words of their message that ask it for everyone (in here, this server, this channel, everyone), or leave it empty when it does not ask for everyone.
Below, numbered, is what people said in the channel that day. List in disagreed_by the numbers of the messages where someone else disagrees with it or asks for the opposite, whoever they were talking to. An empty list when nobody does.

{messages}"""
CHECK_SERVER_DEFINITION = {
    "type": "function",
    "function": {
        "name": "check_server",
        "description": "Give the words that ask for everyone and the messages that disagree.",
        "parameters": {"type": "object",
                       "properties": {"everyone_words": {"type": "string"},
                                      "disagreed_by": {"type": "array", "items": {"type": "integer"}}},
                       "required": ["disagreed_by"]},
    },
}
CHECK_MAX_TOKENS = 500
# The newest messages to the bot that one day's lesson call reads
MAX_LESSON_CANDIDATES = 80
# What people call the bot. "chronometer" does not count, a whole word is needed
BOT_NAMES = re.compile(r"(?<![\w@])@?(chronochunk|chrono)(?!\w)", re.IGNORECASE)

JUDGE_TOOL = "judge_memory_pairs"
JUDGE_PROMPT = """Each numbered pair below is two things people told a Discord bot, older first.
For each pair decide:
- same: both say the same thing
- newer_corrects: the newer one changes or corrects the older one (a new date, a new room, a changed fact)
- different: they are about different things, or both can be true
When unsure, say different.

{pairs}"""
JUDGE_DEFINITION = {
    "type": "function",
    "function": {
        "name": JUDGE_TOOL,
        "description": "Give the verdict for every numbered pair.",
        "parameters": {
            "type": "object",
            "properties": {
                "pairs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "pair": {"type": "integer"},
                            "verdict": {"type": "string", "enum": ["same", "newer_corrects", "different"]},
                        },
                        "required": ["pair", "verdict"],
                    },
                },
            },
            "required": ["pairs"],
        },
    },
}


def _local_time(created_at: str) -> str:
    return datetime.fromisoformat(created_at).astimezone(BANGKOK).strftime("%H:%M")


def _day_name(day: date) -> str:
    return f"{day:%A} {day.day} {day:%b} {day.year}"


async def summarize_day(log: ChannelLog, client, model: str, embedder, channel_id: str, day: date) -> Optional[int]:
    """Write one channel's day down and keep it. Returns the summary's id, or None when nothing came back."""
    every = log.messages_on(channel_id, day)
    rows = every[-MAX_DAY_MESSAGES:]
    if not rows:
        return None
    lines = [f"{_local_time(r['created_at'])} {r['author_name']}{' (the bot)' if r['is_bot'] else ''}: {r['content']}"
             + (f" [reactions: {ChannelLog.feedback_text(r)}]" if r["feedback"] else "") for r in rows]
    text = "\n".join(lines)[-MAX_DAY_CHARS:]
    first = rows[0]
    prompt = SUMMARY_PROMPT.format(channel=first["channel_name"], guild=first["guild_name"], day=_day_name(day),
                                   messages=text)
    with usage_context.feature("sleep"):
        response = await client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}], tools=[DAY_DEFINITION],
            tool_choice={"type": "function", "function": {"name": DAY_TOOL}},
            max_completion_tokens=SUMMARY_MAX_TOKENS, reasoning_effort="low")
    summary = _day_answer(response)
    place = Place(first["guild_id"], first["guild_name"], first["channel_id"], first["channel_name"])
    if not summary:
        logger.warning(f"Empty summary for channel {channel_id} on {day}")
        return None
    # Everyone who spoke that day, so /forget finds the summary even when their messages were cut from the prompt
    people = [r["author_id"] for r in every if not r["is_bot"]]
    # Saved only if no message it was written from was deleted during the call, by /forget or in Discord
    episode_id = log.save_episode(place, day, summary, people, written_from=[r["message_id"] for r in rows])
    if episode_id is None:
        logger.info(f"The day of {channel_id} on {day} changed while it was written down, trying again next night")
        return None
    # Lessons only once the day is known to be unchanged, so /forget during the call is not undone
    await _learn_day(log, client, model, episode_id, every, place, day)
    if embedder is not None:
        try:
            vector, _ = await embedder.embed(summary, "document")
            log.set_episode_embedding(episode_id, vector, embedder.model)
        except BudgetExceededError:
            raise
        except Exception as e:
            # Embedded on a later night
            logger.warning(f"Could not embed the summary of {channel_id} on {day}: {e}")
    return episode_id


async def _learn_day(log: ChannelLog, client, model: str, episode_id: int, rows, place: Place, day: date) -> None:
    """
    The lesson step of one written-down day. It is marked done only when it finished, so a
    failed call or a spent budget leaves it for the next night, without writing the day again.
    """
    try:
        await learn_lessons(log, client, model, rows, place, day)
    except BudgetExceededError:
        raise
    except Exception as e:
        logger.warning(f"The lessons of {place.channel_id} on {day} failed, trying again next night: {e!r}")
        return
    log.mark_lessons_done(episode_id)


async def learn_pending(log: ChannelLog, client, model: str, today: date) -> None:
    """Finish the lesson step of every day written down before whose lessons did not get done."""
    for row in log.lessons_pending():
        day = date.fromisoformat(row["day"])
        rows = log.messages_on(row["channel_id"], day)
        if not rows:
            # The day's messages are gone, pruned or forgotten, so there is nothing left to learn from
            log.mark_lessons_done(row["id"])
            continue
        first = rows[0]
        place = Place(first["guild_id"], first["guild_name"], first["channel_id"], first["channel_name"])
        await _learn_day(log, client, model, row["id"], rows, place, day)


def _tool_arguments(response, name: str) -> Optional[dict]:
    """The arguments of the named tool call in a response, or None."""
    choice = response.choices[0]
    if getattr(choice, "finish_reason", None) == "length":
        # Gemini counts its thinking against the cap, so a low cap can leave no answer at all
        logger.warning(f"The {name} answer was cut off by the token cap")
    calls = getattr(choice.message, "tool_calls", None) or []
    for call in calls if isinstance(calls, list) else []:
        if call.function.name != name:
            continue
        try:
            data = json.loads(call.function.arguments)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
    return None


def _day_answer(response) -> str:
    """The summary from the write_day call. A plain text answer is taken as the summary."""
    data = _tool_arguments(response, DAY_TOOL)
    if data is not None:
        return str(data.get("summary") or "").strip()
    return (getattr(response.choices[0].message, "content", None) or "").strip()


def to_the_bot(rows, bot_lines: dict) -> list:
    """
    The messages people sent to the bot that day: a slash call, a reply to one of its
    lines, or its name. Only these can teach it a lesson, so a lesson always
    rests on one person's own message and never on what the bot said.
    """
    return [r for r in rows if not r["is_bot"] and (
        r["content"].lstrip().startswith("/") or (r["reply_to"] and r["reply_to"] in bot_lines)
        or BOT_NAMES.search(r["content"]))]


def _plain(text: str) -> str:
    return " ".join(str(text).lower().split())


def _someone_else(numbers, source, asked: list) -> bool:
    """Whether any of these message numbers is from someone other than who sent source."""
    return any(isinstance(n, int) and 1 <= n <= len(asked) and asked[n - 1]["author_id"] != source["author_id"]
               for n in (numbers if isinstance(numbers, list) else []))


async def _ask(client, model: str, prompt: str, definition: dict) -> Optional[dict]:
    """One small forced tool call. None when it fails or answers in some other way, so the caller stays careful."""
    name = definition["function"]["name"]
    try:
        with usage_context.feature("sleep"):
            response = await client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": prompt}], tools=[definition],
                tool_choice={"type": "function", "function": {"name": name}},
                max_completion_tokens=CHECK_MAX_TOKENS, reasoning_effort="low")
    except BudgetExceededError:
        raise
    except Exception as e:
        logger.warning(f"The {name} call failed, so nothing changes: {e}")
        return None
    return _tool_arguments(response, name)


async def _wants_it_gone(client, model: str, row, source, answered) -> bool:
    whose = f"for how it acts with {row['source_name']}" if row["scope"] == "person" else "for the whole server"
    line = f'\n(It was answering the bot\'s line: "{answered["content"][:300]}")' if answered is not None else ""
    prompt = CHECK_DROP_PROMPT.format(lesson=row["lesson"], whose=whose, name=source["author_name"],
                                      content=source["content"], answered=line)
    data = await _ask(client, model, prompt, CHECK_DROP_DEFINITION)
    return bool(data) and data.get("wants_it_gone") is True


async def _for_the_server(client, model: str, item: dict, lesson: str, source, rows, day: date) -> bool:
    """
    Whether a lesson may be for the whole server. The message itself has to ask for everyone,
    in words copied out of it by the pick or by a second small call, and nobody else that day
    may have spoken against it, to the bot or to anyone. One person cannot change the bot for
    everyone when others disagree, so then it is only theirs.
    """
    people = [r for r in rows if not r["is_bot"]]
    numbered = "\n".join(f"[{n}] {r['author_name']}: {r['content']}" for n, r in enumerate(people, 1))
    prompt = CHECK_SERVER_PROMPT.format(day=_day_name(day), name=source["author_name"], request=source["content"],
                                        lesson=lesson, messages=numbered[-MAX_DAY_CHARS:])
    data = await _ask(client, model, prompt, CHECK_SERVER_DEFINITION)
    if data is None or not isinstance(data.get("disagreed_by"), list) or _someone_else(data["disagreed_by"], source, people):
        return False
    said = _plain(source["content"])
    copied = [_plain(w) for w in (item.get("everyone_words"), data.get("everyone_words")) if isinstance(w, str)]
    return any(w and w in said for w in copied)


def _known_line(row) -> str:
    """One lesson the bot has, as the night's lesson call sees it."""
    if row["scope"] == "person":
        return f"[L{row['id']}] with {row['source_name']}: {row['lesson']}"
    asked = f"{row['source_name']} asked" if row["source_id"] else "nobody asked"
    return f"[L{row['id']}] whole server: {row['lesson']} ({asked})"


def _may_drop(row, asker: Speaker) -> bool:
    """
    A lesson about a person is theirs to drop, and a server lesson belongs to whoever asked
    for it. One that nobody asked for, like the ones the night made up before 3.36.1, anyone
    who talks to the bot may drop.
    """
    if row["scope"] == "person":
        return row["target_id"] == asker.user_id
    return not row["source_id"] or row["source_id"] == asker.user_id


async def learn_lessons(log: ChannelLog, client, model: str, rows, place: Place, day: date) -> int:
    """Pick the lessons people asked for that day and keep them. Returns how many were kept."""
    # A /forget after this moment wins over a lesson picked from that person's message
    started_at = datetime.now(timezone.utc)
    replied = [r["reply_to"] for r in rows if r["reply_to"] and not r["is_bot"]]
    marks = ",".join("?" * len(replied))
    bot_lines = {r["message_id"]: r for r in log.db.query(
        f"SELECT * FROM channel_messages WHERE is_bot = 1 AND message_id IN ({marks})", tuple(replied))} if replied else {}
    asked = to_the_bot(rows, bot_lines)[-MAX_LESSON_CANDIDATES:]
    if not asked:
        return 0
    lines = []
    for n, r in enumerate(asked, 1):
        lines.append(f"[{n}] {r['author_name']}: {r['content']}")
        answered = bot_lines.get(r["reply_to"])
        if answered is not None:
            reactions = ChannelLog.feedback_text(answered) if answered["feedback"] else ""
            lines.append(f'    (answering the bot\'s line: "{answered["content"][:300]}"'
                         + (f" [reactions: {reactions}]" if reactions else "") + ")")
    lessons = LessonStore(log.db)
    people = sorted({r["author_id"] for r in asked})
    marks = ",".join("?" * len(people))
    known = {r["id"]: r for r in log.db.query(
        f"SELECT * FROM lessons WHERE (scope = 'person' AND target_id IN ({marks})) "
        "OR (scope = 'server' AND target_id = ?) ORDER BY id", (*people, place.guild_id))}
    prompt = LESSON_PROMPT.format(channel=place.channel_name, guild=place.guild_name, day=_day_name(day),
                                  known="\n".join(_known_line(k) for k in known.values()) or "(none yet)",
                                  messages="\n".join(lines)[-MAX_DAY_CHARS:])
    with usage_context.feature("sleep"):
        response = await client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}], tools=[LESSON_DEFINITION],
            tool_choice={"type": "function", "function": {"name": LESSON_TOOL}},
            max_completion_tokens=LESSON_MAX_TOKENS, reasoning_effort="low")
    picked = (_tool_arguments(response, LESSON_TOOL) or {}).get("lessons") or []
    kept = 0
    for item in picked if isinstance(picked, list) else []:
        if not isinstance(item, dict):
            continue
        number, lesson = item.get("message"), str(item.get("lesson") or "")
        if not isinstance(number, int) or not 1 <= number <= len(asked):
            logger.info(f"Dropped a night lesson in {place.channel_id} that points at no message: {lesson!r}")
            continue
        source = asked[number - 1]
        asker = Speaker(source["author_id"], source["author_name"])
        action = item.get("action") or "new"
        if action == "same":
            continue
        if action == "drop":
            old = known.get(item.get("lesson_id"))
            if old is None or not _may_drop(old, asker):
                logger.info(f"Kept lesson {item.get('lesson_id')!r} in {place.channel_id}: {asker.name} cannot drop it")
                continue
            if not await _wants_it_gone(client, model, old, source, bot_lines.get(source["reply_to"])):
                logger.info(f"Kept lesson l{old['id']} in {place.channel_id}: the check says {asker.name} did not ask to drop it")
                continue
            lessons.delete(old["id"])
            logger.info(f"Dropped lesson l{old['id']} {old['lesson']!r} in {place.channel_id}, {asker.name} asked")
            continue
        scope = "person"
        if item.get("scope") == "server":
            if not _someone_else(item.get("disagreed_by"), source, asked) and \
                    await _for_the_server(client, model, item, lesson, source, rows, day):
                scope = "server"
            else:
                logger.info(f"Kept a lesson in {place.channel_id} for {asker.name} only, not the whole server: {lesson!r}")
        if lessons.add(lesson, scope, asker, place, started_at=started_at):
            kept += 1
            logger.info(f"Learned a {scope} lesson in {place.channel_id} from {asker.name}: {lesson!r}")
    return kept


def _verdicts(response) -> dict:
    calls = getattr(response.choices[0].message, "tool_calls", None) or []
    for call in calls if isinstance(calls, list) else []:
        if call.function.name != JUDGE_TOOL:
            continue
        try:
            items = json.loads(call.function.arguments).get("pairs") or []
        except (ValueError, AttributeError):
            return {}
        return {int(i["pair"]): i.get("verdict") for i in items if isinstance(i, dict) and "pair" in i}
    return {}


async def tidy_memories(store: MemoryStore, client, model: str, embedding_model: str) -> dict:
    """Judge close pairs of memories in one call and apply the verdicts. Returns what was done."""
    pairs = store.pairs_to_tidy(embedding_model)
    result = {"checked": 0, "merged": 0, "settled": 0}
    if not pairs:
        return result
    listed = "\n".join(
        f"{n}. older ({older.source_name}, {older.created_at:%d %b}): {older.content}\n"
        f"   newer ({newer.source_name}, {newer.created_at:%d %b}): {newer.content}"
        for n, (older, newer) in enumerate(pairs, 1))
    with usage_context.feature("sleep"):
        response = await client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": JUDGE_PROMPT.format(pairs=listed)}],
            tools=[JUDGE_DEFINITION], tool_choice={"type": "function", "function": {"name": JUDGE_TOOL}},
            max_completion_tokens=200 + 30 * len(pairs), reasoning_effort="low")
    verdicts = _verdicts(response)
    if not verdicts:
        logger.warning("The memory judge gave no usable verdicts")
        return result
    for n, (older, newer) in enumerate(pairs, 1):
        verdict = verdicts.get(n)
        if verdict not in ("same", "newer_corrects", "different"):
            continue
        result["checked"] += 1
        store.pair_checked(older.id, newer.id)
        if verdict == "same" and store.merge(older, newer):
            result["merged"] += 1
        elif verdict == "newer_corrects" and store.settle(older, newer):
            result["settled"] += 1
    return result


def due(database: Database, now: Optional[datetime] = None) -> bool:
    """True once a day, from NIGHT_HOUR Bangkok time on."""
    local = (now or datetime.now(timezone.utc)).astimezone(BANGKOK)
    return local.hour >= NIGHT_HOUR and database.get_meta(_LAST_DAY) != local.date().isoformat()


async def sleep_once(database: Database, client, model: str, embedder, today: date) -> dict:
    """One night: summaries, then tidying, then pruning. Marks the day done even when the budget ran out."""
    log, store = ChannelLog(database), MemoryStore(database)
    result = {"summaries": 0, "merged": 0, "settled": 0, "pruned": 0}
    try:
        for channel_id, day in log.days_to_summarize(today):
            if await summarize_day(log, client, model, embedder, channel_id, day) is not None:
                result["summaries"] += 1
        await learn_pending(log, client, model, today)
        if embedder is not None:
            await embed_missing(store, embedder)
            for row in log.missing_episode_embeddings(embedder.model):
                vector, _ = await embedder.embed(row["summary"], "document")
                log.set_episode_embedding(row["id"], vector, embedder.model)
            tidied = await tidy_memories(store, client, model, embedder.model)
            result["merged"], result["settled"] = tidied["merged"], tidied["settled"]
    except BudgetExceededError as e:
        logger.warning(f"The night stopped early, the budget is spent: {e}")
    except Exception as e:
        logger.error(f"The night stopped early: {e!r}")
    result["pruned"] = log.prune(today, Config.CHANNEL_LOG_KEEP_DAYS)
    database.set_meta(_LAST_DAY, today.isoformat())
    return result


async def run_nightly(handler) -> None:
    """Check every hour, and run the night once it is due. handler is the bot's AIResponseHandler."""
    while True:
        try:
            database = get_database()
            now = datetime.now(timezone.utc)
            if due(database, now):
                model = Config.AI_BACKGROUND_DEPLOYMENT or handler.deployment
                result = await sleep_once(database, handler.ai_client, model, handler.memory_embedder,
                                          now.astimezone(BANGKOK).date())
                logger.info(f"Night done: {result}")
        except Exception as e:
            logger.error(f"Nightly memory job failed: {e!r}")
        await asyncio.sleep(CHECK_EVERY_SECONDS)
