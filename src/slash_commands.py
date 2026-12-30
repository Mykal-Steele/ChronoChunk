import asyncio
import io
import re
from datetime import datetime, timezone
from types import SimpleNamespace
import logging
import discord
from config.config import Config
from src import changelog
from src.memory_control import about_me, about_server, delete_item
from src.memory_store import MemoryStore, Speaker, place_of
from discord import app_commands
from typing import Optional
from src import usage_context
from src.ai_response_handler import AIResponseHandler
from src.exceptions import RateLimitError
from src.gemini_proxy import fetch_allowance
from src.game_manager import GameManager
from src.help_menu import TOPICS, build_help_embed, build_privacy_embed, build_topic_help
from src.channel_log import ChannelLog
from src.channel_settings import get_channel_settings
from src.conversation import Conversation
from src.message_context import gather_context, resolve_message_link
from src.message_handler import MessageHandler
from src.message_processor import MessageProcessor, NO_PINGS, give_first_use_role
from src.server_emoji import NO_EMOJI, QUIET_REPLIES, asked_about_emoji, render, usable_emoji, used_custom_emoji
from src.stats import stats_summary
from src.tools.courses import courses_summary
from src.timing import Stopwatch
from src.user_data_manager import UserDataManager
from src.uniloom.service import get_uniloom
from src.uniloom.views import send_sign_in_link

# Setup logging
logger = logging.getLogger(__name__)

# What Discord answers to anything sent for a command it has given up on. A command has to
# be acknowledged within 3 seconds of being sent, and nothing can be sent for it afterwards.
UNKNOWN_INTERACTION = 10062
# How much of what someone typed is repeated when the answer goes out as a normal message
QUESTION_CHARS = 200
# What Discord reads as formatting, a link or a mention
_MARKUP_CHARS = re.compile(r"([\\`*_~|<>\[\]])")


def _dropped(error: BaseException) -> bool:
    """True when Discord had stopped waiting for the command."""
    return isinstance(error, discord.NotFound) and error.code == UNKNOWN_INTERACTION


def _command_name(interaction) -> str:
    return str(getattr(getattr(interaction, "command", None), "name", None) or "command")


def _age(interaction) -> str:
    """How long ago the command was sent, by Discord's clock and this machine's."""
    sent_at = getattr(interaction, "created_at", None)
    if not isinstance(sent_at, datetime):
        return "an unknown time"
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    return f"{(datetime.now(timezone.utc) - sent_at).total_seconds():.1f}s"


def _quoted(typed: str) -> str:
    """What someone typed, cut down to fit one small line above a late answer."""
    text = " ".join(typed.split())
    if len(text) > QUESTION_CHARS:
        text = text[:QUESTION_CHARS].rstrip() + "…"
    # So a code fence, a link or a ping in it is shown as typed and cannot change the answer below
    return _MARKUP_CHARS.sub(r"\\\1", text)


def allow_every_context(tree) -> None:
    """
    Let every command run in servers, the bot's DM and group DMs, and be installed by a
    server or by a person's account. Discord keeps whatever a command was created with, so
    this has to be set before the tree syncs. Without it the commands stay guild-install
    only and never show up in a group DM or a DM with someone else.
    """
    tree.allowed_contexts = app_commands.AppCommandContext(guild=True, dm_channel=True, private_channel=True)
    tree.allowed_installs = app_commands.AppInstallationType(guild=True, user=True)


def _log_chat_call(interaction, message: str, file) -> None:
    """
    Keep a /chat call in the channel log, as everyone in the channel saw it, so the night can
    read it with the rest of the day and learn from it like a typed call. The interaction's id
    stands in for a message id. A DM has no server, so it is not kept, like any DM.
    """
    text = f"/chat {message}" + (f" [attached: {file.filename}]" if file is not None else "")
    call = SimpleNamespace(id=interaction.id, channel=interaction.channel, author=interaction.user,
                           created_at=interaction.created_at, reference=None, content=text)
    try:
        ChannelLog().add(call, text=text)
    except Exception as e:
        # The answer matters more than the log
        logger.warning(f"Could not keep a /chat call in the channel log: {e}")


class SlashCommandManager:
    """Handles registration and execution of slash commands"""
    
    def __init__(self, bot, *, game_manager: GameManager, user_data_manager: UserDataManager,
                 ai_handler: AIResponseHandler, message_handler: MessageHandler, music_manager=None):
        """The rate limiter is the bot's shared one, read from bot.rate_limiter when a command runs."""
        self.bot = bot
        self.game_manager = game_manager
        self.user_data_manager = user_data_manager
        self.ai_handler = ai_handler
        self.message_handler = message_handler
        
        # Initialize music manager
        if music_manager is None:
            from src.music_manager import MusicManager
            self.music_manager = MusicManager()
        else:
            self.music_manager = music_manager

    async def _music_allowed(self, interaction: discord.Interaction, action: str = "music") -> bool:
        """Apply the shared rate limiter before doing any music work."""
        limiter = getattr(self.bot, "rate_limiter", None)
        if not limiter:
            return True
        try:
            # The person's own cap first: a rejected retry must not spend the guild's budget.
            limiter.check_rate_limit(str(interaction.user.id), action)
            if action == "music" and interaction.guild_id is not None:
                limiter.check_rate_limit(f"guild:{interaction.guild_id}", "music_guild")
        except RateLimitError as e:
            await interaction.response.send_message(
                f"slow down a bit, try again in {max(1, round(e.retry_after))} sec", ephemeral=True)
            return False
        return True

    async def _music_controller(self, interaction: discord.Interaction) -> bool:
        """Only a server manager may change what everyone is listening to."""
        permissions = getattr(interaction.user, "guild_permissions", None)
        if not getattr(permissions, "manage_guild", False):
            await interaction.response.send_message(
                "only a server manager can control the music", ephemeral=True)
            return False
        return await self._music_allowed(interaction, "music_control")

    async def _acknowledge(self, interaction: discord.Interaction, **options) -> bool:
        """
        Tell Discord the command arrived and an answer is coming. False when Discord had
        already stopped waiting, which it does 3 seconds after the command was sent. The
        answer then has to reach them as a normal message (_post_late).
        """
        try:
            await interaction.response.defer(**options)
            return True
        except discord.NotFound as e:
            if not _dropped(e):
                raise
        logger.warning(f"/{_command_name(interaction)} from {interaction.user.display_name} reached the bot "
                       f"{_age(interaction)} after it was sent. Discord had dropped it, so the answer goes "
                       "out as a normal message")
        return False

    async def _post_late(self, interaction: discord.Interaction, did: str, text: str, files=None) -> bool:
        """
        Get the answer to a command Discord gave up on to the person anyway. First as a
        normal message in the channel. The command never showed there, so a small first line
        says who did what, and it pings them, because what they are looking at is Discord's
        error. Where the bot cannot post, such as a group DM it was only installed into, the
        answer goes to their own DMs. False when neither worked.
        """
        name = _command_name(interaction)

        def uploads() -> dict:
            # An upload can only be sent once, so each try gets its own
            if not files:
                return {}
            return {"files": [discord.File(io.BytesIO(f.data), filename=f.filename) for f in files]}

        async def post(send, first_line: str, pings: discord.AllowedMentions) -> None:
            chunks = MessageProcessor._split_text(f"{first_line}\n{text}")
            await send(chunks[0], allowed_mentions=pings, **uploads())
            for chunk in chunks[1:]:
                await send(chunk, allowed_mentions=NO_PINGS)

        in_channel = getattr(interaction.channel, "send", None)
        if in_channel is not None:
            try:
                only_them = discord.AllowedMentions(everyone=False, roles=False, users=[interaction.user])
                await post(in_channel, f"-# {interaction.user.mention} {did}", only_them)
                return True
            except discord.HTTPException as e:
                logger.warning(f"Could not post the late answer to /{name} in channel {interaction.channel_id}, "
                               f"trying their DMs: {e}")
        try:
            await post(interaction.user.send,
                       f"-# i was too slow for Discord where u ran that, so the answer is here. u {did}", NO_PINGS)
            return True
        except discord.HTTPException as e:
            logger.warning(f"Could not send the late answer to /{name} to {interaction.user.display_name} "
                           f"by DM either, so it is lost: {e}")
            return False

    async def _answer(self, interaction: discord.Interaction, acknowledged: bool, did: str, text: str,
                      files=None, custom_emoji: bool = True, listing: bool = False) -> Optional[str]:
        """
        Send an AI answer the way the command can still take it: as its own response when
        Discord is waiting for one, as a normal message when it gave up. Returns the text as the
        chat history should keep it, or None when nobody could be shown the answer.
        """
        if acknowledged:
            return await self._send_followup(interaction, text, files, custom_emoji=custom_emoji, listing=listing)
        # A normal message, so only the emoji a normal message may use here
        emoji = usable_emoji(interaction.channel, self.bot.guilds) if interaction.channel is not None else NO_EMOJI
        shown = render(text, emoji, custom_allowed=custom_emoji, listing=listing)
        return shown.plain if await self._post_late(interaction, did, shown.text, files) else None

    async def _say_it_failed(self, interaction: discord.Interaction, text: str, private: bool = False) -> None:
        """Tell the person their command failed, if Discord still takes an answer for it. Never raises."""
        try:
            if interaction.response.is_done():
                if private:
                    await interaction.followup.send(text, ephemeral=True)
                else:
                    await interaction.followup.send(text)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except discord.HTTPException as e:
            logger.warning(f"Could not tell {interaction.user.display_name} that "
                           f"/{_command_name(interaction)} failed: {e}")

    async def on_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        """Every error a command did not handle itself ends up here (the tree's on_error)."""
        cause = getattr(error, "original", error)
        if _dropped(cause):
            # Nothing can be sent for this command any more. The age says whether the bot was slow.
            logger.warning(f"/{_command_name(interaction)} from {interaction.user.display_name} got no answer: "
                           f"Discord had dropped it by the time the bot answered, {_age(interaction)} after it was sent")
            return
        logger.error(f"/{_command_name(interaction)} failed: {cause!r}", exc_info=cause)
        await self._say_it_failed(interaction, "something broke on my end, try again?", private=True)

    async def register_commands(self):
        """Register all slash commands with Discord"""
        try:
            # discord.py only logs an unhandled command error unless the tree is given a handler
            self.bot.tree.error(self.on_command_error)
            # TODO(techdebt): only /chat, /tldr and /usage answer after Discord stopped waiting

            # Every command, this one and all later ones, works in servers, the bot's DM
            # and group DMs, and can be installed to a person's account as well as a server
            allow_every_context(self.bot.tree)

            # Clear existing commands
            self.bot.tree.clear_commands(guild=None)
            
            # Register all commands
            await self._register_good_boy_command()
            await self._register_info_command()
            await self._register_mydata_command()
            await self._register_game_command()
            await self._register_guess_command()
            await self._register_end_command()
            await self._register_forget_command()
            await self._register_memory_command()
            await self._register_changelog_command()
            await self._register_uniloom_command()
            await self._register_code_command()
            await self._register_chat_command()
            await self._register_tldr_command()
            await self._register_usage_command()
            await self._register_model_command()
            await self._register_setup_command()
            await self._register_stats_command()
            await self._register_courses_command()
            await self._register_recent_posts_command()
            await self._register_note_command()
            await self._register_join_in_command()
            await self._register_help_command()  # Make sure this line is here
            
            # Register music commands
            await self._register_music_command()
            await self._register_skip_command()
            await self._register_pause_command()
            await self._register_resume_command()
            await self._register_stop_command()
            await self._register_queue_command()
            await self._register_volume_command()
            await self._register_relate_command()
            
            # Sync the commands with Discord - force sync to update
            await self.bot.tree.sync()
            
            logger.info("Slash commands registered!")
        
        except Exception as e:
            logger.error(f"Error registering slash commands: {e}")
            logger.exception("Slash command registration failed")
    
    async def _register_good_boy_command(self):
        """Register the good-boy command"""
        @self.bot.tree.command(name="good-boy", description="Get a smiley face")
        async def good_boy(interaction: discord.Interaction):
            await interaction.response.send_message(":)")
    
    async def _send_user_summary(self, interaction: discord.Interaction) -> None:
        """Answer /info and /mydata. Only the person who asked sees it, because it lists personal facts."""
        try:
            summary = self.user_data_manager.get_user_summary(str(interaction.user.id), interaction.user.display_name)
            if "I don't have any information" in summary:
                summary = "i dont know much about u yet. talk to me a bit and ill pick things up"
            await interaction.response.send_message(summary, ephemeral=True)
        except Exception as e:
            logger.error(f"Error showing user data: {e}")
            await interaction.response.send_message("couldnt get ur data right now, try again in a bit", ephemeral=True)

    async def _register_info_command(self):
        """Register the info command"""
        @self.bot.tree.command(name="info", description="See what information the bot has about you")
        async def info(interaction: discord.Interaction):
            await self._send_user_summary(interaction)

    async def _register_mydata_command(self):
        """Register the mydata command (alias for info)"""
        @self.bot.tree.command(name="mydata", description="See what information the bot has about you (alias for /info)")
        async def mydata(interaction: discord.Interaction):
            await self._send_user_summary(interaction)

    async def _register_game_command(self):
        """Register the game command"""
        @self.bot.tree.command(name="game", description="Start a number guessing game")
        @app_commands.describe(max_range="Maximum number for the guessing game (default: 100)")
        async def game(interaction: discord.Interaction, max_range: int = 100):
            user_id = str(interaction.user.id)
            
            try:
                # Convert user_id to int as expected by the GameManager
                user_id_int = int(user_id) if user_id.isdigit() else 0
                success, response = self.game_manager.start_game(user_id_int, max_range)
                await interaction.response.send_message(response)
            except Exception as e:
                logger.error(f"Error handling game command: {e}")
                await interaction.response.send_message("Couldn't start the game right now")
    
    async def _register_guess_command(self):
        """Register the guess command"""
        @self.bot.tree.command(name="guess", description="Make a guess in the current game")
        @app_commands.describe(number="Your guess")
        async def guess(interaction: discord.Interaction, number: int):
            user_id = str(interaction.user.id)
            
            try:
                # Convert user_id to int as expected by the GameManager
                user_id_int = int(user_id) if user_id.isdigit() else 0
                success, response = self.game_manager.make_guess(user_id_int, number)
                await interaction.response.send_message(response)
            except Exception as e:
                logger.error(f"Error handling guess command: {e}")
                await interaction.response.send_message("Couldn't process your guess right now")
    
    async def _register_end_command(self):
        """Register the end command"""
        @self.bot.tree.command(name="end", description="End the current game")
        async def end(interaction: discord.Interaction):
            user_id = str(interaction.user.id)
            
            try:
                # Convert user_id to int as expected by the GameManager
                user_id_int = int(user_id) if user_id.isdigit() else 0
                success, response = self.game_manager.end_game(user_id_int)
                await interaction.response.send_message(response)
            except Exception as e:
                logger.error(f"Error handling end command: {e}")
                await interaction.response.send_message("Couldn't end the game right now")
    
    async def _register_forget_command(self):
        """Register the forget command"""
        @self.bot.tree.command(name="forget", description="Forget specific information about you")
        @app_commands.describe(fact="The fact to forget (leave empty to forget everything)")
        async def forget(interaction: discord.Interaction, fact: Optional[str] = None):
            user_id = str(interaction.user.id)
            username = interaction.user.display_name
            
            try:
                if not fact:
                    # Signed out of Uniloom here first, so nothing can use the sign-in after this
                    uniloom = get_uniloom()
                    try:
                        signed_in = uniloom.take_account(user_id)
                    except Exception as e:
                        # forget_user still deletes the row. Only revoking at uniAuth is lost
                        logger.warning(f"Could not take the Uniloom sign-in for /forget: {e!r}")
                        signed_in = None
                    # Clear all user data. forget_user opens and writes sqlite, so keep it
                    # off the event loop; the reply log may be locked by a background write.
                    await asyncio.to_thread(self.user_data_manager.forget_user, user_id)
                    await interaction.response.send_message("bet, wiped all your data. fresh start 💀", ephemeral=True)
                    # Then cancelled at uniAuth, which takes a moment, after they have their answer
                    if signed_in is not None:
                        await uniloom.revoke(signed_in)
                else:
                    # Try to remove specific fact
                    result = self.user_data_manager.remove_fact(user_id, fact, username)
                    if result:
                        await interaction.response.send_message("bet, forgot that 👍", ephemeral=True)
                    else:
                        await interaction.response.send_message("couldnt find anything about that to forget, try different words?", ephemeral=True)
            except Exception as e:
                logger.error(f"Error handling forget command: {e}")
                await interaction.response.send_message("couldnt clear ur data right now, try again in a bit", ephemeral=True)
    
    async def _register_code_command(self):
        """Register the code command"""
        @self.bot.tree.command(name="code", description="Get a link to the bot's source code")
        async def code(interaction: discord.Interaction):
            await interaction.response.send_message("check out my code here: https://github.com/Mykal-Steele/ChronoChunk")
    
    def _usable_emoji(self, interaction: discord.Interaction):
        """The server emoji an answer to this slash command may use."""
        if interaction.channel is None:
            return NO_EMOJI
        return usable_emoji(interaction.channel, self.bot.guilds, via_interaction=True)

    async def _send_followup(self, interaction: discord.Interaction, text: str, files=None,
                             custom_emoji: bool = True, listing: bool = False) -> str:
        """
        Send an answer to a slash command, splitting long text. files are BuiltFile
        objects. Emoji names in the text become server emoji the bot can use here, and
        any other is taken out. listing is for an answer to someone who asked about the
        emoji, which may show several. Returns the text as the chat history should keep it.
        """
        shown = render(text, self._usable_emoji(interaction), custom_allowed=custom_emoji, listing=listing)
        chunks = MessageProcessor._split_text(shown.text) or [""]
        uploads = [discord.File(io.BytesIO(f.data), filename=f.filename) for f in (files or [])]
        if uploads:
            await interaction.followup.send(chunks[0], allowed_mentions=NO_PINGS, files=uploads)
        else:
            await interaction.followup.send(chunks[0], allowed_mentions=NO_PINGS)
        for chunk in chunks[1:]:
            await interaction.followup.send(chunk, allowed_mentions=NO_PINGS)
        return shown.plain

    async def _register_chat_command(self):
        """Register the chat command"""
        @self.bot.tree.command(name="chat", description="Chat with ChronoChunk")
        @app_commands.describe(
            message="What you want to say to ChronoChunk",
            file="An image (5 MB max), PDF or text file (15 MB max) for ChronoChunk to read"
        )
        async def chat(interaction: discord.Interaction, message: str, file: Optional[discord.Attachment] = None):
            user_id = str(interaction.user.id)
            usage_context.set_user(user_id)
            username = interaction.user.display_name
            channel_id = str(interaction.channel_id)
            rate_limiter = getattr(self.bot, "rate_limiter", None)
            watch = Stopwatch(getattr(interaction, "created_at", None))
            # Held while this answer is written, so answers in one channel come out in order
            held_lock = None
            # None until Discord has been told the command arrived. False when it had given up.
            acknowledged: Optional[bool] = None

            try:
                if rate_limiter:
                    try:
                        rate_limiter.check_rate_limit(user_id, "chat")
                    except RateLimitError as e:
                        minutes = max(1, round(e.retry_after / 60))
                        await interaction.response.send_message(
                            f"slow down, u hit the message limit. try again in about {minutes} min", ephemeral=True
                        )
                        return

                # The answer takes longer than Discord waits, so say one is coming
                acknowledged = await self._acknowledge(interaction, thinking=True)
                _log_chat_call(interaction, message, file)
                # /chat is a call like any other, so the bot may join in afterwards
                conversation = getattr(getattr(self.bot, "message_processor", None), "conversation", None)
                session_start = None
                if isinstance(conversation, Conversation):
                    conversation.called(channel_id, user_id, getattr(interaction, "created_at", None))
                    session_start = conversation.session_start(channel_id)
                
                # Get user data for context
                user_data = self.user_data_manager.load_user_data(user_id, username)
                
                # Build context from what is really in the channel right now
                processor = getattr(self.bot, "message_processor", None)
                recent = []
                if isinstance(processor, MessageProcessor):
                    lock = processor.channel_lock(channel_id)
                    await lock.acquire()
                    held_lock = lock
                with watch.step("history"):
                    if processor and interaction.channel:
                        recent = await processor.sync_channel_history(interaction.channel)
                    conversation_history = self.message_handler.build_conversation_context(
                        channel_id, user_data, query=message, session_start=session_start)

                # Resolve any Discord message links — keep original for clean history storage
                original_message = message
                with watch.step("context"):
                    enriched_message, linked = await resolve_message_link(self.bot, message)

                # Read the attached image or file and a linked message. With neither,
                # what was posted in the channel just before is read, unless that
                # was switched off for this channel.
                if not get_channel_settings().reads_recent_posts(channel_id):
                    recent = []
                # Files made, PDFs read in full, web lookups and course searches each count against a daily limit per user
                file_gate = pdf_gate = web_gate = course_gate = None
                if rate_limiter:
                    file_gate = lambda: rate_limiter.check_rate_limit(user_id, "file")
                    pdf_gate = lambda: rate_limiter.check_rate_limit(user_id, "pdf")
                    web_gate = lambda: rate_limiter.check_rate_limit(user_id, "web")
                    course_gate = lambda: rate_limiter.check_rate_limit(user_id, "course")
                with watch.step("context"):
                    attached = await gather_context([file] if file else [], bot_user_id=self.bot.user.id,
                                                    linked=linked, recent=recent, pdf_gate=pdf_gate)

                # The model always knows the server's emoji. This reply may show one only when
                # none of the bot's last few replies here had one.
                custom_emoji = not any(used_custom_emoji(text) for text in
                                       self.message_handler.recent_bot_replies(channel_id, QUIET_REPLIES))
                emoji = self._usable_emoji(interaction)
                with watch.step("model and tools"):
                    reply = await self.ai_handler.generate_reply(
                        enriched_message, conversation_history, username, user_id,
                        attached_context=attached.text, images=attached.images,
                        allow_files=True, file_gate=file_gate, web_gate=web_gate, course_gate=course_gate,
                        emoji_prompt=emoji.prompt(), session_key=f"{channel_id}:{user_id}",
                        history_age=self.message_handler.latest_message_age(channel_id),
                        place=place_of(interaction.channel, interaction.user)
                    )
                # The emoji are worked out here too, so the history keeps what is really sent
                listing = asked_about_emoji(message)
                ai_response = render(reply.text, self._usable_emoji(interaction), custom_allowed=custom_emoji,
                                     listing=listing).plain

                # Update channel history with original (clean) user message
                self.message_handler.update_channel_history(
                    channel_id=channel_id,
                    user_id=user_id,
                    username=username,
                    content=original_message,
                    is_bot=False
                )
                
                # The answer goes out first. Saving the conversation also extracts facts,
                # which is another model call they should not have to wait for.
                with watch.step("send"):
                    kept = await self._answer(interaction, acknowledged, f"asked: {_quoted(original_message)}",
                                              ai_response, reply.files, custom_emoji=custom_emoji, listing=listing)
                if kept is None:
                    # Nobody saw the answer, so it is not part of the conversation
                    return
                # Update channel history with bot response, now that somebody has seen it
                if not reply.ok:
                    self.message_handler.not_answers.append(ai_response)
                self.message_handler.update_channel_history(
                    channel_id=channel_id,
                    user_id=str(self.bot.user.id),
                    username="ChronoChunk",
                    content=ai_response,
                    is_bot=True,
                    reply_to=username,
                    reply_to_id=user_id
                )
                logger.info(f"Answered {username} in {watch.summary()}")
                # The answer is out, so the next one in this channel may start
                if held_lock is not None:
                    held_lock.release()
                    held_lock = None

                await give_first_use_role(interaction.guild, interaction.user.id)
                try:
                    await self.user_data_manager.add_conversation(user_id, original_message, ai_response, username)
                except Exception as e:
                    logger.error(f"Could not save the conversation for {user_id}: {e}")

            except Exception as e:
                logger.error(f"Error handling chat command: {e}")
                if acknowledged is False:
                    await self._post_late(interaction, f"asked: {_quoted(message)}",
                                          "something went wrong on my end, try again?")
                else:
                    await self._say_it_failed(interaction, "something went wrong on my end, try again?")
            finally:
                if held_lock is not None:
                    held_lock.release()

    async def _register_tldr_command(self):
        """Register the tldr command"""
        @self.bot.tree.command(name="tldr", description="Sum up the recent messages in this channel, or ask about them")
        @app_commands.describe(
            count="How many messages to read, 5 to 200 (default 50)",
            prompt="What to do with them instead of a recap, like 'what did we decide' or 'make a pdf of the plan'"
        )
        async def tldr(interaction: discord.Interaction, count: Optional[int] = 50, prompt: Optional[str] = None):
            usage_context.set_user(interaction.user.id)
            acknowledged: Optional[bool] = None
            try:
                acknowledged = await self._acknowledge(interaction, thinking=True)
                reply = await self.bot.command_handler.summarize_channel(
                    interaction.channel, interaction.user.display_name, str(interaction.user.id), count or 50,
                    prompt=(prompt or "").strip()
                )
                await self._answer(interaction, acknowledged, "ran /tldr", reply.text, reply.files, custom_emoji=False)
            except Exception as e:
                logger.error(f"Error handling tldr command: {e}")
                if acknowledged is False:
                    await self._post_late(interaction, "ran /tldr", "couldnt sum that up, try again?")
                else:
                    await self._say_it_failed(interaction, "couldnt sum that up, try again?")

    async def _register_recent_posts_command(self):
        """Register the switch for reading just-posted images and files in a channel"""
        @self.bot.tree.command(name="recent-posts",
                               description="Turn my reading of just-posted images and files on or off in this channel")
        @app_commands.describe(enabled="on: i look at what was posted right before a message. off: only replies, attachments and /tldr")
        @app_commands.default_permissions(manage_channels=True)
        async def recent_posts(interaction: discord.Interaction, enabled: bool):
            # Discord hides the command from people without the permission. This covers the rest.
            permissions = getattr(interaction, "permissions", None)
            if interaction.guild and not getattr(permissions, "manage_channels", False):
                await interaction.response.send_message(
                    "only someone who can manage this channel can change that", ephemeral=True)
                return
            get_channel_settings().set_reads_recent_posts(interaction.channel_id, enabled)
            if enabled:
                answer = "aight, in this channel i look at pics and files posted right before a message again"
            else:
                answer = ("aight, in this channel i wont look at pics and files unless someone replies to them, "
                          "attaches them or runs `/tldr`")
            await interaction.response.send_message(answer)

    async def _register_changelog_command(self):
        """What changed in each version, newest first, with buttons to flip the pages"""
        @self.bot.tree.command(name="changelog", description="What changed in each version of me, newest first")
        @app_commands.describe(version="A version number, like 3.27.0, to see everything that changed in it")
        async def changelog_command(interaction: discord.Interaction, version: Optional[str] = None):
            if version:
                await interaction.response.send_message(embed=changelog.embed_for(changelog.full_version(version)))
                return
            view = changelog.ChangelogView(changelog.pages(changelog.read_versions()))
            await interaction.response.send_message(embed=view.embed(), view=view)
            # Kept so the buttons can be switched off when they stop working
            view.message = await interaction.original_response()

    async def _register_uniloom_command(self):
        """Connect, check or disconnect the person's Uniloom account (docs/uniloom-plan.md)"""
        @self.bot.tree.command(name="uniloom", description="Connect your Uniloom account so I can use it for you")
        @app_commands.describe(action="connect: sign in. status: who im connected as. disconnect: sign me out")
        @app_commands.choices(action=[app_commands.Choice(name="connect", value="connect"),
                                      app_commands.Choice(name="status", value="status"),
                                      app_commands.Choice(name="disconnect", value="disconnect")])
        async def uniloom_command(interaction: discord.Interaction, action: str = "status"):
            uniloom = get_uniloom()
            user_id = str(interaction.user.id)
            if not uniloom.enabled:
                await interaction.response.send_message("Uniloom isnt set up on this bot yet", ephemeral=True)
                return
            if action == "connect":
                await send_sign_in_link(interaction, uniloom)
                return
            if action == "disconnect":
                await interaction.response.defer(ephemeral=True, thinking=True)
                was = await uniloom.disconnect(user_id)
                await interaction.followup.send("signed out of Uniloom" if was else "u werent connected to Uniloom",
                                                ephemeral=True)
                return
            account = uniloom.account(user_id)
            if account is None:
                text = "not connected. `/uniloom connect` signs u in, or just ask me something about Uniloom"
            else:
                text = (f"connected to Uniloom as {account.name or 'ur account'}. i only use it when u ask me, "
                        "and changes wait for u to press do it. `/uniloom disconnect` signs me out")
            await interaction.response.send_message(text, ephemeral=True)

    async def _register_memory_command(self):
        """What the bot knows about you, or what it learned in this server, and deleting one thing (memory plan, layer 5)"""
        @self.bot.tree.command(name="memory", description="See what I remember about you, or delete one thing")
        @app_commands.describe(view="me: what i know about u. server: what i learned here (needs Manage Server)",
                               delete="The code of one thing to delete, like m12, l3 or d5, from /memory")
        @app_commands.choices(view=[app_commands.Choice(name="me", value="me"),
                                    app_commands.Choice(name="server", value="server")])
        async def memory(interaction: discord.Interaction, view: Optional[str] = None, delete: Optional[str] = None):
            user = interaction.user
            permissions = getattr(user, "guild_permissions", None)
            is_admin = bool(interaction.guild) and bool(getattr(permissions, "manage_guild", False))
            guild_id = str(interaction.guild_id or "")
            try:
                if delete:
                    answer = await asyncio.to_thread(delete_item, delete, str(user.id), guild_id, is_admin, user.display_name)
                elif view == "server":
                    if not is_admin:
                        answer = "only someone with manage server can see what i learned in this server"
                    else:
                        answer = await asyncio.to_thread(about_server, guild_id)
                else:
                    answer = await asyncio.to_thread(about_me, str(user.id), user.display_name)
            except Exception as e:
                logger.error(f"Error handling memory command: {e}")
                answer = "couldnt read my memory right now, try again in a bit"
            await interaction.response.send_message(answer, ephemeral=True)

    async def _register_note_command(self):
        """Save a link or note from a command, so it also works where the bot only gets interactions"""
        @self.bot.tree.command(name="note", description="Save a note or a link so you can ask for it later")
        @app_commands.describe(text="What to save, such as a link or a reminder",
                               visibility="Who can get it back: only you, or anyone who asks")
        @app_commands.choices(visibility=[app_commands.Choice(name="only me", value="private"),
                                          app_commands.Choice(name="anyone", value="public")])
        async def note(interaction: discord.Interaction, text: str, visibility: str):
            user = interaction.user
            name = user.display_name
            private = visibility != "public"
            content = text.strip()
            if not content:
                await interaction.response.send_message("there is nothing to save", ephemeral=True)
                return
            try:
                saved = await asyncio.to_thread(
                    MemoryStore().remember, content, name, "self",
                    Speaker(str(user.id), name), place_of(interaction.channel, user), private=private)
            except Exception as e:
                logger.error(f"Error saving a note: {e}")
                await interaction.response.send_message("couldnt save that right now, try again in a bit",
                                                        ephemeral=True)
                return
            if saved.memory_id is None:
                answer = saved.note or "couldnt save that"
            elif saved.note.startswith("already knew"):
                answer = f"i already had that as m{saved.memory_id}"
            elif private:
                answer = (f"saved as m{saved.memory_id} (private). ask for it in a DM with me, "
                          "not in a group, since everyone there reads my reply")
            else:
                answer = f"saved as m{saved.memory_id} (public). anyone can ask me for it"
            await interaction.response.send_message(answer, ephemeral=True)

    async def _register_join_in_command(self):
        """Register the switch for answering messages nobody addressed to the bot in a channel"""
        @self.bot.tree.command(name="join-in",
                               description="Turn my joining in on messages nobody sent to me on or off in this channel")
        @app_commands.describe(enabled="on: right after someone talks to me i may answer other messages too. off: only when called")
        @app_commands.default_permissions(manage_channels=True)
        async def join_in(interaction: discord.Interaction, enabled: bool):
            # Discord hides the command from people without the permission. This covers the rest.
            permissions = getattr(interaction, "permissions", None)
            if interaction.guild and not getattr(permissions, "manage_channels", False):
                await interaction.response.send_message(
                    "only someone who can manage this channel can change that", ephemeral=True)
                return
            get_channel_settings().set_joins_in(interaction.channel_id, enabled)
            if enabled:
                answer = "aight, in this channel i might jump in for a bit after someone talks to me"
            else:
                answer = "aight, in this channel i only talk when someone calls me"
            await interaction.response.send_message(answer)

    async def _register_usage_command(self):
        """Register the usage command"""
        @self.bot.tree.command(name="usage", description="See how much of the AI budget is used")
        async def usage(interaction: discord.Interaction):
            summary = self.bot.command_handler.usage_summary
            user_id = str(interaction.user.id)
            # Discord hears first in both setups, since a late answer needs the same path either way
            acknowledged = await self._acknowledge(interaction)
            if Config.UNILOOM_GEMINI_PROXY_URL and Config.UNILOOM_GEMINI_PROXY_KEY:
                # What is left of the allowance Uniloom replies are paid from. The proxy can take
                # most of the 3 seconds Discord waits, which is why Discord was told first.
                text = summary(user_id, await fetch_allowance(
                    Config.UNILOOM_GEMINI_PROXY_URL, Config.UNILOOM_GEMINI_PROXY_KEY))
            else:
                text = summary(user_id)
            if acknowledged:
                await interaction.followup.send(text)
            else:
                await self._post_late(interaction, "ran /usage", text)
    
    async def _register_model_command(self):
        """Register the model command"""
        @self.bot.tree.command(name="model", description="See which AI model the bot is running on")
        async def model(interaction: discord.Interaction):
            await interaction.response.send_message(self.bot.command_handler.model_summary())

    async def _register_setup_command(self):
        """Register the setup command"""
        @self.bot.tree.command(name="setup", description="See where the bot runs and the settings it runs with")
        async def setup(interaction: discord.Interaction):
            await interaction.response.send_message(self.bot.command_handler.setup_summary())

    async def _register_stats_command(self):
        """Register the stats command"""
        @self.bot.tree.command(name="stats", description="See everything the bot has used so far")
        async def stats(interaction: discord.Interaction):
            await interaction.response.send_message(stats_summary())

    async def _register_courses_command(self):
        """Register the courses command"""
        @self.bot.tree.command(name="courses", description="See the course material the bot can search")
        async def courses(interaction: discord.Interaction):
            await interaction.response.send_message(courses_summary())

    async def _register_music_command(self):
        """Register the music command"""
        @self.bot.tree.command(name="music", description="Play music from YouTube or Spotify")
        @app_commands.describe(query="YouTube/Spotify URL or search term")
        async def music(interaction: discord.Interaction, query: str):
            usage_context.set_user(interaction.user.id)
            # Only a server member has a voice state. In a DM there is none. Checked before
            # the limiter, so a request that cannot play does not spend the guild's budget.
            voice = getattr(interaction.user, "voice", None)
            if not voice or not interaction.guild_id:
                await interaction.response.send_message("yo, u gotta be in a voice channel to play music")
                return
            if not await self._music_allowed(interaction, "music"):
                return
            
            # Join the user's voice channel
            voice_channel = voice.channel
            
            try:
                # Defer response for longer processing
                await interaction.response.defer(thinking=True)
                
                # Join the voice channel
                await self.music_manager.join_voice_channel(voice_channel)
                
                # Play the music
                success, response = await self.music_manager.play(
                    interaction.guild_id, 
                    query, 
                    interaction.user.display_name,
                    str(interaction.user.id),
                )
                
                await interaction.followup.send(response)
                
            except Exception as e:
                logger.error(f"Error in music command: {e}")
                await interaction.followup.send("couldnt play that, something went wrong on my end")

    async def _register_skip_command(self):
        """Register the skip command"""
        @self.bot.tree.command(name="skip", description="Skip to the next song in queue")
        @app_commands.default_permissions(manage_guild=True)
        async def skip(interaction: discord.Interaction):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
            if not await self._music_controller(interaction):
                return

            success, response = await self.music_manager.skip(interaction.guild_id)
            await interaction.response.send_message(response)

    async def _register_pause_command(self):
        """Register the pause command"""
        @self.bot.tree.command(name="pause", description="Pause the current song")
        @app_commands.default_permissions(manage_guild=True)
        async def pause(interaction: discord.Interaction):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
            if not await self._music_controller(interaction):
                return

            success, response = await self.music_manager.pause(interaction.guild_id)
            await interaction.response.send_message(response)

    async def _register_resume_command(self):
        """Register the resume command"""
        @self.bot.tree.command(name="resume", description="Resume playback")
        @app_commands.default_permissions(manage_guild=True)
        async def resume(interaction: discord.Interaction):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
            if not await self._music_controller(interaction):
                return

            success, response = await self.music_manager.resume(interaction.guild_id)
            await interaction.response.send_message(response)

    async def _register_stop_command(self):
        """Register the stop command"""
        @self.bot.tree.command(name="stop", description="Stop playback and clear the queue")
        @app_commands.default_permissions(manage_guild=True)
        async def stop(interaction: discord.Interaction):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
            if not await self._music_controller(interaction):
                return
            
            # Clear the queue
            self.music_manager.clear_queue(interaction.guild_id)
            
            # Leave the voice channel
            success = await self.music_manager.leave_voice_channel(interaction.guild_id)
            
            await interaction.response.send_message(
                "aight, stopped the music n left the channel" if success else "im not even playing anything rn"
            )

    async def _register_queue_command(self):
        """Register the queue command"""
        @self.bot.tree.command(name="queue", description="Show the current queue")
        async def queue(interaction: discord.Interaction):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
                
            # Get the current song
            current_song = self.music_manager.get_current_song(interaction.guild_id)
            
            # Get the queue
            queue = self.music_manager.get_queue(interaction.guild_id)
            
            if not current_song and not queue:
                await interaction.response.send_message("the queue is empty, add something with /music")
                return
            
            response = []
            if current_song:
                response.append(f"**Now Playing:** {current_song}")
                
            if queue:
                response.append("\n**Up Next:**")
                for i, song in enumerate(queue, 1):
                    if i > 10:  # Limit to 10 songs
                        remaining = len(queue) - 10
                        response.append(f"*...and {remaining} more*")
                        break
                    response.append(f"{i}. {song}")
            
            await interaction.response.send_message("\n".join(response))

    async def _register_volume_command(self):
        """Register the volume command"""
        @self.bot.tree.command(name="volume", description="Set the volume (0-100)")
        @app_commands.default_permissions(manage_guild=True)
        @app_commands.describe(level="Volume level (0-100)")
        async def volume(interaction: discord.Interaction, level: int):
            if not interaction.guild_id:
                await interaction.response.send_message("this only works in servers not dms")
                return
            if not await self._music_controller(interaction):
                return
                
            try:
                volume = max(0, min(100, level)) / 100.0  # Clamp to 0-100 and convert to 0.0-1.0
                success, response = await self.music_manager.set_volume(interaction.guild_id, volume)
                await interaction.response.send_message(response)
            except Exception as e:
                logger.error(f"Error in volume command: {e}")
                await interaction.response.send_message("couldnt change the volume, something went wrong on my end")
    
    async def _register_help_command(self):
        """Register the help command"""
        @self.bot.tree.command(name="help", description="How to use me, or pick a topic for more")
        @app_commands.describe(topic=", ".join(TOPICS))
        @app_commands.choices(topic=[app_commands.Choice(name=name, value=name) for name in TOPICS])
        async def help(interaction: discord.Interaction, topic: Optional[str] = None):
            embed = build_topic_help(topic) if topic in TOPICS else build_help_embed()
            await interaction.response.send_message(embed=embed)

        @self.bot.tree.command(name="privacy", description="What I keep about you and how to delete it")
        async def privacy(interaction: discord.Interaction):
            await interaction.response.send_message(embed=build_privacy_embed())

    async def _register_relate_command(self):
        """Register the relate command"""
        @self.bot.tree.command(name="relate", description="Play a song related to the current one based on YouTube recommendations")
        async def relate(interaction: discord.Interaction):
            usage_context.set_user(interaction.user.id)
            if not getattr(interaction.user, "voice", None) or not interaction.guild_id:
                await interaction.response.send_message("yo, u gotta be in a voice channel to play related music")
                return
            if not await self._music_allowed(interaction, "music"):
                return
            
            try:
                # Defer response for longer processing
                await interaction.response.defer(thinking=True)
                
                # Get a related song
                success, response = await self.music_manager.get_related_song(
                    interaction.guild_id,
                    interaction.user.display_name,
                    str(interaction.user.id),
                )
                
                await interaction.followup.send(response)
                
            except Exception as e:
                logger.error(f"Error in relate command: {e}")
                await interaction.followup.send("couldnt find a related song, something went wrong on my end")