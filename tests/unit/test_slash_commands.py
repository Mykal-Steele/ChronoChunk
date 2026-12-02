"""Unit tests for the Discord app commands that use the AI: /chat, /tldr and /usage."""
from types import SimpleNamespace

import discord
import pytest
from unittest.mock import AsyncMock, MagicMock

from src.ai_response_handler import Reply
from src.document_builder import BuiltFile
from src.message_handler import MessageHandler
from src.rate_limiter import RateLimiter
from src.slash_commands import SlashCommandManager
from tests.fakes import fake_attachment, fake_author, fake_channel, fake_message, make_png


@pytest.fixture
async def commands(mock_bot_user):
    """Register the AI app commands on a fake bot and hand back the callbacks."""
    registered = {}

    def command(**kwargs):
        def register(func):
            registered[kwargs["name"]] = func
            return func
        return register

    bot = MagicMock()
    bot.user = mock_bot_user
    bot.tree.command = command
    bot.rate_limiter = RateLimiter()
    bot.message_processor.sync_channel_history = AsyncMock()
    bot.command_handler.summarize_channel = AsyncMock(return_value=Reply("alex wants lunch"))
    bot.command_handler.usage_summary = MagicMock(return_value="ai budget: $0.10 of $15.00 used this cycle")

    user_data_manager = MagicMock()
    user_data_manager.load_user_data = MagicMock(return_value={"username": "Kruskal", "facts": []})
    user_data_manager.add_conversation = AsyncMock()

    ai_handler = MagicMock()
    ai_handler.generate_reply = AsyncMock(return_value=Reply("yo what's good"))

    manager = SlashCommandManager(bot=bot, game_manager=MagicMock(), user_data_manager=user_data_manager,
                                  ai_handler=ai_handler, message_handler=MessageHandler(bot=None),
                                  music_manager=MagicMock())
    await manager._register_chat_command()
    await manager._register_tldr_command()
    await manager._register_usage_command()
    await manager._register_help_command()
    await manager._register_recent_posts_command()
    await manager._register_note_command()
    return registered, bot, ai_handler, user_data_manager


def _interaction():
    interaction = MagicMock()
    interaction.user = fake_author("Kruskal", 1)
    interaction.channel = fake_channel([])
    interaction.channel_id = interaction.channel.id
    interaction.guild = None
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


async def test_a_chat_call_in_a_server_is_kept_in_the_channel_log(commands, database):
    # So the night can learn "keep answers short from now on" sent with /chat, like a typed call
    from datetime import datetime, timezone
    registered, _, _, _ = commands
    interaction = _interaction()
    interaction.id = 777
    interaction.created_at = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)
    interaction.channel.name = "chat"
    interaction.channel.guild = SimpleNamespace(id=1280, name="cs-kmutt")

    await registered["chat"](interaction, "keep answers short from now on", None)

    rows = database.query("SELECT author_id, author_name, content, is_bot FROM channel_messages WHERE message_id = '777'")
    assert [tuple(r) for r in rows] == [("1", "Kruskal", "/chat keep answers short from now on", 0)]


async def test_a_chat_call_that_hit_the_limit_is_not_kept(commands, database):
    from src.exceptions import RateLimitError
    registered, bot, _, _ = commands
    bot.rate_limiter = MagicMock()
    bot.rate_limiter.check_rate_limit.side_effect = RateLimitError(retry_after=60)
    from datetime import datetime, timezone
    interaction = _interaction()
    interaction.id = 778
    interaction.created_at = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)
    interaction.channel.name = "chat"
    interaction.channel.guild = SimpleNamespace(id=1280, name="cs-kmutt")

    await registered["chat"](interaction, "keep answers short from now on", None)

    assert database.query("SELECT 1 FROM channel_messages") == []


async def test_chat_answers_through_the_followup(commands):
    registered, bot, ai_handler, user_data_manager = commands
    interaction = _interaction()

    await registered["chat"](interaction, "hello", None)

    assert ai_handler.generate_reply.call_args[0][0] == "hello"
    assert interaction.followup.send.call_args[0][0] == "yo what's good"
    bot.message_processor.sync_channel_history.assert_awaited_once_with(interaction.channel)
    user_data_manager.add_conversation.assert_awaited_once()


async def test_chat_reads_an_attached_image(commands):
    registered, _, ai_handler, _ = commands
    image = fake_attachment("proof.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, "image/png")

    await registered["chat"](_interaction(), "what does this say", image)

    kwargs = ai_handler.generate_reply.call_args[1]
    assert "image: proof.png" in kwargs["attached_context"]
    assert len(kwargs["images"]) == 1
    assert kwargs["allow_files"] is True


async def test_chat_reads_an_attached_text_file(commands):
    registered, _, ai_handler, _ = commands
    notes = fake_attachment("notes.md", b"# Plan\nship friday", "text/markdown")

    await registered["chat"](_interaction(), "summarize", notes)

    assert "ship friday" in ai_handler.generate_reply.call_args[1]["attached_context"]


async def test_chat_uploads_files_the_ai_made(commands):
    registered, _, ai_handler, _ = commands
    ai_handler.generate_reply = AsyncMock(return_value=Reply("here u go", [BuiltFile("plan.docx", b"PK data")]))
    interaction = _interaction()

    await registered["chat"](interaction, "write a plan as docx", None)

    uploads = interaction.followup.send.call_args[1]["files"]
    assert [upload.filename for upload in uploads] == ["plan.docx"]


async def test_chat_is_rate_limited_per_user(commands):
    registered, bot, ai_handler, _ = commands
    bot.rate_limiter._limits = {"chat": (1, 600), "file": (1, 600), "default": (1, 600)}
    await registered["chat"](_interaction(), "one", None)
    blocked = _interaction()

    await registered["chat"](blocked, "two", None)

    assert ai_handler.generate_reply.call_count == 1
    assert "slow down" in blocked.response.send_message.call_args[0][0]
    blocked.response.defer.assert_not_called()


async def test_chat_answers_never_ping(commands):
    registered, _, _, _ = commands
    interaction = _interaction()
    await registered["chat"](interaction, "hello", None)
    allowed = interaction.followup.send.call_args[1]["allowed_mentions"]
    assert allowed.everyone is False and allowed.users is False


async def test_tldr_sums_up_the_channel_with_the_given_count(commands):
    registered, bot, _, _ = commands
    interaction = _interaction()

    await registered["tldr"](interaction, 80)

    bot.command_handler.summarize_channel.assert_awaited_once_with(interaction.channel, "Kruskal", "1", 80, prompt="")
    assert interaction.followup.send.call_args[0][0] == "alex wants lunch"


async def test_tldr_prompt_is_passed_on_and_its_file_is_attached(commands):
    registered, bot, _, _ = commands
    bot.command_handler.summarize_channel.return_value = Reply("here u go", [BuiltFile("design.pdf", b"%PDF")])
    interaction = _interaction()

    await registered["tldr"](interaction, 60, " make a pdf of the design ")

    bot.command_handler.summarize_channel.assert_awaited_once_with(
        interaction.channel, "Kruskal", "1", 60, prompt="make a pdf of the design")
    assert interaction.followup.send.call_args[0][0] == "here u go"
    assert [f.filename for f in interaction.followup.send.call_args[1]["files"]] == ["design.pdf"]


async def test_usage_shows_the_budget_line(commands):
    registered, _, _, _ = commands
    interaction = _interaction()

    await registered["usage"](interaction)

    assert "ai budget" in interaction.response.send_message.call_args[0][0]
    # their own numbers, asked for by their id, and shown to everyone in the channel (2026-11-27)
    bot = commands[1]
    bot.command_handler.usage_summary.assert_called_once_with(str(interaction.user.id))
    assert not interaction.response.send_message.call_args[1].get("ephemeral", False)


# ── /help ─────────────────────────────────────────────────────────────────────

def _embed_text(embed) -> str:
    parts = [embed.title or "", embed.description or "", embed.footer.text or ""]
    for field in embed.fields:
        parts += [field.name, field.value]
    return "\n".join(parts)


async def test_help_states_the_real_limits(commands):
    from config.config import Config
    from src import message_context
    registered, _, _, _ = commands
    interaction = _interaction()

    # The limits have their own page since the help was split (2026-11-19)
    await registered["help"](interaction, "limits")

    embed = interaction.response.send_message.call_args[1]["embed"]
    limits = next(field.value for field in embed.fields if field.name == "Limits")
    assert f"up to {message_context.MAX_IMAGES} images and {message_context.MAX_FILES} files per message" in limits
    assert "tables, charts and diagrams count" in limits
    assert f"the first {message_context.MAX_PDF_PAGES} pages" in limits and "120,000 characters" in limits
    assert f"the newest {message_context.TLDR_MAX_IMAGES} images and {message_context.TLDR_MAX_FILES} files" in limits
    assert f"{Config.RATE_LIMITS['tldr'][0]} recaps an hour" in limits
    assert f"Chat: {Config.RATE_LIMITS['chat'][0]} messages every 30 min" in limits
    assert f"Files I make: {Config.RATE_LIMITS['file'][0]} a day, 5 per reply" in limits
    # Every sentence starts with a capital since #69
    assert "Course searches: " in limits


async def test_help_has_no_swearing_and_fits_discords_limits(commands):
    import re
    registered, _, _, _ = commands
    interaction = _interaction()

    await registered["help"](interaction)

    embed = interaction.response.send_message.call_args[1]["embed"]
    text = _embed_text(embed)
    assert not re.search(r"\b(shit|fuck\w*|bitch|damn|ass|hell|crap|wtf|piss\w*)\b", text, re.IGNORECASE)
    assert "my g" in embed.description  # still sounds like the bot
    assert all(len(field.value) <= 1024 for field in embed.fields)
    assert len(text) <= 6000


# ── /recent-posts ─────────────────────────────────────────────────────────────

async def test_recent_posts_can_be_switched_off_by_someone_who_manages_the_channel(commands, channel_settings):
    registered, _, _, _ = commands
    interaction = _interaction()
    interaction.guild = MagicMock()
    interaction.permissions.manage_channels = True

    await registered["recent-posts"](interaction, False)

    assert channel_settings.reads_recent_posts(interaction.channel_id) is False
    assert "wont look at pics and files" in interaction.response.send_message.call_args[0][0]

    await registered["recent-posts"](interaction, True)
    assert channel_settings.reads_recent_posts(interaction.channel_id) is True


async def test_recent_posts_switch_is_refused_without_the_permission(commands, channel_settings):
    registered, _, _, _ = commands
    interaction = _interaction()
    interaction.guild = MagicMock()
    interaction.permissions.manage_channels = False

    await registered["recent-posts"](interaction, False)

    assert channel_settings.reads_recent_posts(interaction.channel_id) is True
    assert interaction.response.send_message.call_args[1]["ephemeral"] is True


async def test_chat_reads_a_just_posted_image_only_while_the_switch_is_on(commands, channel_settings):
    registered, bot, ai_handler, _ = commands
    posted = fake_message(fake_author("Alex", 777), "", attachments=[fake_attachment("shot.png", make_png(), "image/png")])
    bot.message_processor.sync_channel_history = AsyncMock(return_value=[posted])

    interaction = _interaction()
    await registered["chat"](interaction, "what is this", None)
    assert "POSTED IN THIS CHANNEL RIGHT BEFORE" in ai_handler.generate_reply.call_args[1]["attached_context"]
    assert len(ai_handler.generate_reply.call_args[1]["images"]) == 1

    channel_settings.set_reads_recent_posts(interaction.channel_id, False)
    await registered["chat"](interaction, "and now", None)
    assert ai_handler.generate_reply.call_args[1]["attached_context"] == ""
    assert ai_handler.generate_reply.call_args[1]["images"] == []


async def test_help_shows_the_version(commands):
    from src.version import __version__
    registered, _, _, _ = commands
    interaction = _interaction()

    await registered["help"](interaction)

    assert f"ChronoChunk v{__version__}" in interaction.response.send_message.call_args[1]["embed"].footer.text


async def test_info_and_forget_answer_only_to_the_person_who_asked(mock_bot_user):
    registered = {}
    bot = MagicMock()
    bot.user = mock_bot_user
    bot.tree.command = lambda **kwargs: (lambda func: registered.setdefault(kwargs["name"], func))
    user_data_manager = MagicMock()
    user_data_manager.get_user_summary = MagicMock(return_value="a\nb\nc\nd\nlikes cats")
    manager = SlashCommandManager(bot=bot, game_manager=MagicMock(), user_data_manager=user_data_manager,
                                  ai_handler=MagicMock(), message_handler=MessageHandler(bot=None),
                                  music_manager=MagicMock())
    await manager._register_info_command()
    await manager._register_mydata_command()
    await manager._register_forget_command()

    for name in ("info", "mydata", "forget"):
        interaction = _interaction()
        await registered[name](interaction)
        assert interaction.response.send_message.call_args[1]["ephemeral"] is True, name
    user_data_manager.forget_user.assert_called_once_with("1")


async def test_chat_answers_before_it_saves_the_conversation(commands):
    registered, bot, ai_handler, user_data_manager = commands
    order = []
    interaction = _interaction()
    interaction.followup.send = AsyncMock(side_effect=lambda *a, **k: order.append("answer"))
    user_data_manager.add_conversation = AsyncMock(side_effect=lambda *a, **k: order.append("save"))
    await registered["chat"](interaction, "yo")
    assert order == ["answer", "save"]


async def test_chat_answer_survives_a_failed_save(commands):
    registered, bot, ai_handler, user_data_manager = commands
    interaction = _interaction()
    user_data_manager.add_conversation = AsyncMock(side_effect=OSError("disk full"))
    await registered["chat"](interaction, "yo")
    assert interaction.followup.send.await_count == 1



# ── /note and where commands may run ─────────────────────────────────────────

def _group_dm_interaction():
    interaction = _interaction()
    interaction.channel = SimpleNamespace(id=9, guild=None, type=discord.ChannelType.group, name=None)
    interaction.channel_id = 9
    interaction.response.send_message = AsyncMock()
    return interaction


async def test_note_saves_what_they_typed(commands):
    registered, bot, ai_handler, user_data_manager = commands
    interaction = _group_dm_interaction()

    await registered["note"](interaction, "the korean presentation link is x", "private")

    from src.memory_store import MemoryStore
    (memory,) = MemoryStore().recall("korean presentation", viewer_id="1")
    assert memory.content == "the korean presentation link is x"
    assert memory.private
    assert interaction.response.send_message.call_args[1]["ephemeral"] is True


async def test_note_keeps_a_public_note_public(commands):
    registered, bot, ai_handler, user_data_manager = commands
    interaction = _group_dm_interaction()

    await registered["note"](interaction, "the exam moved to tuesday", "public")

    from src.memory_store import MemoryStore
    (memory,) = MemoryStore().recall("exam moved")
    assert not memory.private


async def test_note_says_a_private_note_is_only_read_in_a_dm(commands):
    registered, bot, ai_handler, user_data_manager = commands
    interaction = _group_dm_interaction()

    await registered["note"](interaction, "my korean presentation link", "private")

    answer = interaction.response.send_message.call_args[0][0]
    assert "saved as m1" in answer and "DM" in answer


def test_every_command_is_installable_by_a_user_and_usable_in_group_dms():
    """Discord keeps whatever a command was created with, so the tree has to ask for all of it."""
    from discord import app_commands
    from src.slash_commands import allow_every_context

    client = SimpleNamespace(http=MagicMock(), _connection=SimpleNamespace(_command_tree=None))
    tree = app_commands.CommandTree(client)
    allow_every_context(tree)

    @tree.command(name="probe", description="probe")
    async def probe(interaction):
        pass

    payload = tree.get_commands()[0].to_dict(tree)
    assert payload["contexts"] == [0, 1, 2]
    assert payload["integration_types"] == [0, 1]
