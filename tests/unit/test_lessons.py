"""Layer 4 of the memory plan: the bot learns how to act from what people tell it and how they react."""
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.channel_log import ChannelLog
from src.lessons import LessonStore
from src.memory_store import MemoryStore, Place, Speaker
from src.tools.base import Turn
from tests.unit.test_memory_meaning import FakeEmbedder
from tests.unit.test_memory_sleep import TODAY, _at, _client, _handler, _message, _reply

SLADE = Speaker("760", "Slade")
MINT = Speaker("222", "Mint")
KMUTT = Place("1280", "cs-kmutt", "55", "general")
XLRX = Place("1300", "XLRX", "66", "chat")
BOT = Speaker("1342", "ChronoChunk")


@pytest.fixture
def lessons(database):
    return LessonStore(database)


# ── the store ────────────────────────────────────────────────────────────────

def test_a_lesson_about_a_person_applies_to_them_in_every_server(lessons):
    lessons.add("dont roast Mint", "person", MINT, KMUTT)
    assert [x.lesson for x in lessons.for_reply("222", "1300").person] == ["dont roast Mint"]
    assert lessons.for_reply("760", "1300").person == []


def test_a_lesson_for_a_server_applies_only_there(lessons):
    lessons.add("keep answers short", "server", SLADE, KMUTT)
    assert [x.lesson for x in lessons.for_reply("222", "1280").server] == ["keep answers short"]
    assert lessons.for_reply("222", "1300").server == []


def test_a_dm_has_no_server_lessons(lessons):
    assert not lessons.add("keep answers short", "server", SLADE, Place())


def test_only_the_newest_few_lessons_are_used(lessons):
    for n in range(8):
        lessons.add(f"lesson {n}", "person", MINT, KMUTT)
    assert [x.lesson for x in lessons.for_reply("222", "1280").person] == [f"lesson {n}" for n in (7, 6, 5, 4, 3)]


def test_the_same_lesson_twice_is_kept_once(lessons):
    lessons.add("dont roast Mint", "person", MINT, KMUTT)
    lessons.add("Dont roast Mint ", "person", MINT, XLRX)
    assert len(lessons.for_reply("222", "1280").person) == 1


def test_a_long_lesson_is_cut(lessons):
    lessons.add("x" * 500, "person", MINT, KMUTT)
    assert len(lessons.for_reply("222", "1280").person[0].lesson) <= 200


def test_forget_deletes_lessons_about_them_and_written_by_them(lessons):
    lessons.add("dont roast Mint", "person", MINT, KMUTT)
    lessons.add("keep answers short", "server", MINT, KMUTT)
    lessons.add("use more emoji", "server", SLADE, KMUTT)
    lessons.forget_user("222")
    assert lessons.for_reply("222", "1280").person == []
    assert [x.lesson for x in lessons.for_reply("222", "1280").server] == ["use more emoji"]


def test_every_lesson_change_moves_the_revision(lessons):
    before = lessons.revision()
    lessons.add("dont roast Mint", "person", MINT, KMUTT)
    assert lessons.revision() > before


# ── the tool ─────────────────────────────────────────────────────────────────

def _turn(user=MINT, place=KMUTT):
    turn = Turn("q", user.name, "", "", [], user_id=user.user_id)
    turn.place = place
    return turn


async def test_someone_can_teach_how_to_act_with_them(lessons):
    from src.tools.lessons import LearnLesson
    result = await LearnLesson(lessons).run({"lesson": "stop roasting Mint", "scope": "me"}, _turn())
    assert "learned" in result.text
    assert [x.lesson for x in lessons.for_reply("222", "1300").person] == ["stop roasting Mint"]


async def test_a_server_lesson_comes_from_the_tool_too(lessons):
    from src.tools.lessons import LearnLesson
    await LearnLesson(lessons).run({"lesson": "answer in english", "scope": "server"}, _turn())
    assert [x.lesson for x in lessons.for_reply("760", "1280").server] == ["answer in english"]


async def test_no_lesson_without_a_person(lessons):
    from src.tools.lessons import LearnLesson
    turn = Turn("q", "", "", "", [])
    result = await LearnLesson(lessons).run({"lesson": "x", "scope": "me"}, turn)
    assert result.text.startswith("error")


def test_the_lesson_tool_is_offered_with_its_rules():
    from src.tools import default_tools
    tools = {t.name: t for t in default_tools()}
    assert "learn_lesson" in tools
    rules = tools["learn_lesson"].prompt()
    assert "how u act" in rules and "not facts" in rules


# ── a whole reply ────────────────────────────────────────────────────────────

def _sent(mock_openai_client) -> str:
    return "\n".join(str(m["content"]) for m in mock_openai_client.chat.completions.create.call_args[1]["messages"])


async def test_a_reply_follows_what_that_person_asked_for(database, mock_openai_client):
    LessonStore(database).add("dont roast Mint, she asked u to stop", "person", MINT, KMUTT)
    mock_openai_client.chat.completions.create.side_effect = [_reply("ok")]
    handler = _handler(mock_openai_client, FakeEmbedder())
    await handler.generate_reply("/rate my outfit", "", "Mint", "222", allow_files=True, place=XLRX)
    sent = _sent(mock_openai_client)
    assert "dont roast Mint, she asked u to stop" in sent
    assert "HOW TO ACT" in sent


async def test_another_persons_lesson_is_not_used(database, mock_openai_client):
    # Words that are nowhere else in the prompt. The bot's own list of recent updates is in it,
    # and the 3.36.1 changelog entry quotes "dont roast Mint", which this test used before.
    LessonStore(database).add("only answer Mint in haiku", "person", MINT, KMUTT)
    mock_openai_client.chat.completions.create.side_effect = [_reply("ok")]
    handler = _handler(mock_openai_client, FakeEmbedder())
    await handler.generate_reply("/rate my outfit", "", "Slade", "760", allow_files=True, place=KMUTT)
    assert "only answer Mint in haiku" not in _sent(mock_openai_client)


async def test_a_new_lesson_is_not_answered_from_an_old_cached_reply(database, mock_openai_client):
    mock_openai_client.chat.completions.create.side_effect = [_reply("ur fit is mid lol"), _reply("looks good")]
    handler = _handler(mock_openai_client, FakeEmbedder())
    await handler.generate_reply("/rate my outfit", "", "Mint", "222", allow_files=True, place=KMUTT)
    LessonStore(database).add("dont roast Mint", "person", MINT, KMUTT)
    again = await handler.generate_reply("/rate my outfit", "", "Mint", "222", allow_files=True, place=KMUTT)
    assert again.text == "looks good"


# ── reactions ────────────────────────────────────────────────────────────────

def test_a_thumbs_down_on_the_bots_message_is_kept(database):
    log = ChannelLog(database)
    log.add(_message("ur fit is mid lol", BOT, bot=True, message_id=900), is_bot=True)
    assert log.add_feedback(900, "👎", "Mint", "222")
    assert log.feedback_text(log.messages_on("55", TODAY)[0]) == "👎 Mint"


def test_a_reaction_on_someone_elses_message_is_ignored(database):
    log = ChannelLog(database)
    log.add(_message("hi", MINT, message_id=901))
    assert not log.add_feedback(901, "👎", "Slade")


# ── the night ────────────────────────────────────────────────────────────────

def _day_with_feedback(log, ask="bro stop roasting me every time"):
    day = TODAY - timedelta(days=1)
    log.add(_message("rate my fit", MINT, _at(day, 10, 0)))
    log.add(_message("ur fit is mid lol", BOT, _at(day, 10, 1), bot=True, message_id=950), is_bot=True)
    log.add_feedback(950, "👎", "Mint")
    log.add(_message(ask, MINT, _at(day, 10, 2), reply_to=950))
    for n in range(4):
        log.add(_message(f"other talk {n}", SLADE, _at(day, 11, n)))
    return day


def _write_day(summary):
    call = SimpleNamespace(id="c1", type="function", function=SimpleNamespace(
        name="write_day", arguments=json.dumps({"summary": summary})))
    return _reply(tool_calls=[call])


def _pick(lessons):
    call = SimpleNamespace(id="c2", type="function", function=SimpleNamespace(
        name="pick_lessons", arguments=json.dumps({"lessons": lessons})))
    return _reply(tool_calls=[call])


def _drop_check(gone):
    call = SimpleNamespace(id="c3", type="function", function=SimpleNamespace(
        name="check_drop", arguments=json.dumps({"wants_it_gone": gone})))
    return _reply(tool_calls=[call])


def _server_check(numbers, words=""):
    call = SimpleNamespace(id="c4", type="function", function=SimpleNamespace(
        name="check_server", arguments=json.dumps({"everyone_words": words, "disagreed_by": numbers})))
    return _reply(tool_calls=[call])


async def _night(database, *replies, day_maker=_day_with_feedback):
    from src.sleep import summarize_day
    log = ChannelLog(database)
    day = day_maker(log)
    client = _client(*replies)
    await summarize_day(log, client, "m", FakeEmbedder(), "55", day)
    return LessonStore(database), client


def _lesson_prompt(client) -> str:
    return client.chat.completions.create.call_args_list[1][1]["messages"][0]["content"]


async def test_the_night_learns_when_someone_asks_the_bot_to_change(database):
    store, client = await _night(database, _write_day("- Mint asked for a fit rating"),
                                 _pick([{"message": 1, "scope": "me", "lesson": "dont roast Mint's outfits"}]))
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint's outfits"]
    sent = _lesson_prompt(client)
    assert "bro stop roasting me every time" in sent and "ur fit is mid lol" in sent and "👎 Mint" in sent


def _asks_everyone(log):
    return _day_with_feedback(log, ask="bro keep the roasts light in here pls")


async def test_a_server_lesson_is_credited_to_the_person_who_asked(database):
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "lesson": "keep roasts light here"}]), _server_check([]),
        day_maker=_asks_everyone)
    found = store.for_reply("760", "1280").server
    assert [x.lesson for x in found] == ["keep roasts light here"]
    assert found[0].source_name == "Mint"


async def test_a_server_lesson_without_words_asking_for_everyone_is_only_for_that_person(database):
    store, _ = await _night(database, _write_day("- talk"),
                            _pick([{"message": 1, "scope": "server", "lesson": "dont roast people"}]), _server_check([], ""))
    assert store.for_reply("760", "1280").server == []
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast people"]


async def test_words_for_everyone_that_the_message_does_not_have_are_not_believed(database):
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "for everyone in this server", "lesson": "dont roast"}]),
        _server_check([], "for everyone in this server"))
    assert store.for_reply("760", "1280").server == []
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast"]


async def test_a_server_lesson_someone_else_disagreed_with_is_only_for_the_asker(database):
    def argue(log):
        day = _asks_everyone(log)
        log.add(_message("nah chrono keep roasting in here its funny", SLADE, _at(day, 12, 0)))
        return day
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "disagreed_by": [2], "lesson": "light roasts"}]),
        _server_check([], "in here"), day_maker=argue)
    assert store.for_reply("760", "1280").server == []
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["light roasts"]


async def test_the_asker_agreeing_with_themself_is_not_disagreement(database):
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "IN HERE", "disagreed_by": [1], "lesson": "light roasts"}]), _server_check([1]),
        day_maker=_asks_everyone)
    assert [x.lesson for x in store.for_reply("760", "1280").server] == ["light roasts"]


async def test_a_lesson_that_points_at_no_message_is_dropped(database):
    store, _ = await _night(database, _write_day("- talk"),
                            _pick([{"message": 7, "scope": "server", "lesson": "no slang here"},
                                   {"message": 0, "scope": "me", "lesson": "no slang here"}]))
    assert store.for_reply("760", "1280").server == [] and store.for_reply("222", "1280").person == []


async def test_the_bots_lines_are_never_offered_as_evidence(database):
    _, client = await _night(database, _write_day("- talk"), _pick([]))
    numbered = [line for line in _lesson_prompt(client).splitlines() if line.startswith("[")]
    assert len(numbered) == 1 and numbered[0].startswith("[1] Mint")


async def test_a_day_where_nobody_spoke_to_the_bot_makes_no_lesson_call(database):
    def quiet_day(log):
        day = TODAY - timedelta(days=1)
        for n in range(6):
            log.add(_message(f"i hate mondays {n}", SLADE, _at(day, 11, n)))
        log.add(_message("ur fit is mid lol", BOT, _at(day, 12, 0), bot=True), is_bot=True)
        return day
    store, client = await _night(database, _write_day("- talk"), day_maker=quiet_day)
    assert client.chat.completions.create.call_count == 1
    assert store.for_reply("760", "1280").server == []


async def test_messages_that_call_or_name_the_bot_are_the_candidates(database):
    def day_of_asks(log):
        day = TODAY - timedelta(days=1)
        for n, text in enumerate(["chrono pls keep it short", "/stop swearing", "@ChronoChunk be nicer",
                                  "bau stop roasting", "i hate mondays", "my chronometer broke"]):
            log.add(_message(text, SLADE, _at(day, 11, n)))
        return day
    _, client = await _night(database, _write_day("- talk"), _pick([]), day_maker=day_of_asks)
    numbered = [line for line in _lesson_prompt(client).splitlines() if line.startswith("[")]
    assert [line.split(": ", 1)[1] for line in numbered] == [
        "chrono pls keep it short", "/stop swearing", "@ChronoChunk be nicer"]


async def test_the_summary_no_longer_writes_lessons(database):
    _, client = await _night(database, _write_day("- talk"), _pick([]))
    summary_call = client.chat.completions.create.call_args_list[0][1]
    assert "lesson" not in summary_call["messages"][0]["content"].lower()
    assert "lessons" not in summary_call["tools"][0]["function"]["parameters"]["properties"]


async def test_existing_lessons_are_shown_with_their_numbers(database):
    store = LessonStore(database)
    mint = store.add("dont roast Mint", "person", MINT, KMUTT)
    server = store.add("no swearing here", "server", SLADE, KMUTT)
    _, client = await _night(database, _write_day("- talk"), _pick([]))
    sent = _lesson_prompt(client)
    assert f"[L{mint}] with Mint: dont roast Mint" in sent
    assert f"[L{server}] whole server: no swearing here (Slade asked)" in sent


async def test_a_repeat_of_a_lesson_it_has_adds_nothing(database):
    store = LessonStore(database)
    old = store.add("dont roast Mint", "person", MINT, KMUTT)
    await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "action": "same", "lesson_id": old, "scope": "me", "lesson": "stop roasting Mint"}]))
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint"]


async def test_a_person_can_drop_their_own_lesson(database):
    store = LessonStore(database)
    old = store.add("dont roast Mint", "person", MINT, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]), _drop_check(True))
    assert store.for_reply("222", "1280").person == []


async def test_nobody_can_drop_a_lesson_for_someone_else(database):
    store = LessonStore(database)
    old = store.add("dont roast Slade", "person", SLADE, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]))
    assert [x.lesson for x in store.for_reply("760", "1280").person] == ["dont roast Slade"]


async def test_nobody_can_drop_a_listed_lesson_for_someone_else(database):
    def both_talk(log):
        day = _day_with_feedback(log)
        log.add(_message("chrono whats the deadline", SLADE, _at(day, 12, 0)))
        return day
    store = LessonStore(database)
    old = store.add("dont roast Slade", "person", SLADE, KMUTT)
    _, client = await _night(database, _write_day("- talk"),
                             _pick([{"message": 1, "action": "drop", "lesson_id": old}]), day_maker=both_talk)
    assert f"[L{old}] with Slade" in _lesson_prompt(client)
    assert [x.lesson for x in store.for_reply("760", "1280").person] == ["dont roast Slade"]


async def test_a_server_lesson_someone_asked_for_is_not_dropped_by_another_person(database):
    store = LessonStore(database)
    old = store.add("no swearing here", "server", SLADE, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]))
    assert [x.lesson for x in store.for_reply("222", "1280").server] == ["no swearing here"]


async def test_the_person_who_asked_can_drop_a_server_lesson(database):
    store = LessonStore(database)
    old = store.add("no swearing here", "server", MINT, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]), _drop_check(True))
    assert store.for_reply("222", "1280").server == []


async def test_a_lesson_nobody_asked_for_can_be_dropped_by_anyone_who_talks_to_the_bot(database):
    store = LessonStore(database)
    old = store.add("Do not use lol or bro", "server", Speaker("", "feedback"), KMUTT)
    _, client = await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]), _drop_check(True))
    assert f"[L{old}] whole server: Do not use lol or bro (nobody asked)" in _lesson_prompt(client)
    assert store.for_reply("222", "1280").server == []


async def test_a_drop_of_a_lesson_it_does_not_have_changes_nothing(database):
    store = LessonStore(database)
    store.add("dont roast Mint", "person", MINT, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": 999}]))
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint"]


async def test_asking_again_is_not_taken_as_a_drop_when_the_check_says_no(database):
    store = LessonStore(database)
    old = store.add("dont roast Mint", "person", MINT, KMUTT)
    _, client = await _night(database, _write_day("- talk"),
                             _pick([{"message": 1, "action": "drop", "lesson_id": old}]), _drop_check(False))
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint"]
    check = client.chat.completions.create.call_args_list[2][1]["messages"][0]["content"]
    assert "dont roast Mint" in check and "bro stop roasting me every time" in check


async def test_a_drop_stays_undone_when_the_check_gives_no_answer(database):
    store = LessonStore(database)
    old = store.add("dont roast Mint", "person", MINT, KMUTT)
    await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]),
                 _reply(content="hmm"))
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint"]


async def test_a_drop_nobody_may_make_costs_no_check(database):
    store = LessonStore(database)
    old = store.add("no swearing here", "server", SLADE, KMUTT)
    _, client = await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]))
    assert client.chat.completions.create.call_count == 2


async def test_the_check_can_find_the_words_for_everyone_the_pick_left_out(database):
    store, client = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "lesson": "light roasts"}]), _server_check([], "in here"),
        day_maker=_asks_everyone)
    assert [x.lesson for x in store.for_reply("760", "1280").server] == ["light roasts"]
    assert "bro keep the roasts light in here pls" in client.chat.completions.create.call_args_list[2][1]["messages"][0]["content"]


async def test_a_server_lesson_the_check_finds_someone_against_is_only_for_the_asker(database):
    def argue(log):
        day = _asks_everyone(log)
        log.add(_message("nah chrono keep roasting in here its funny", SLADE, _at(day, 12, 0)))
        return day
    store, client = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "lesson": "light roasts"}]),
        _server_check([7]), day_maker=argue)
    assert store.for_reply("760", "1280").server == []
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["light roasts"]
    check = client.chat.completions.create.call_args_list[2][1]["messages"][0]["content"]
    assert "light roasts" in check and "[7] Slade: nah chrono keep roasting in here its funny" in check


async def test_a_server_lesson_is_only_for_the_asker_when_the_check_gives_no_answer(database):
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "lesson": "light roasts"}]),
        _reply(content="dunno"), day_maker=_asks_everyone)
    assert store.for_reply("760", "1280").server == []
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["light roasts"]


async def test_an_answer_cut_off_by_the_token_cap_is_logged(database, caplog):
    cut = SimpleNamespace(choices=[SimpleNamespace(message=None, finish_reason="length")], usage=None, model="m")
    store = LessonStore(database)
    old = store.add("dont roast Mint", "person", MINT, KMUTT)
    with caplog.at_level("WARNING"):
        await _night(database, _write_day("- talk"), _pick([{"message": 1, "action": "drop", "lesson_id": old}]), cut)
    assert any("cut off" in r.message for r in caplog.records)
    assert [x.lesson for x in store.for_reply("222", "1280").person] == ["dont roast Mint"]


async def test_a_lesson_answer_cut_off_by_the_token_cap_is_logged(database, caplog):
    cut = SimpleNamespace(choices=[SimpleNamespace(message=None, finish_reason="length")], usage=None, model="m")
    with caplog.at_level("WARNING"):
        await _night(database, _write_day("- talk"), cut)
    assert any("cut off" in r.message for r in caplog.records)


async def test_the_server_check_sees_people_who_disagree_without_talking_to_the_bot(database):
    def argue(log):
        day = _asks_everyone(log)
        log.add(_message("no keep roasting in here, its the best part", SLADE, _at(day, 12, 0), reply_to=1))
        return day
    store, client = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "lesson": "light roasts"}]),
        _server_check([7]), day_maker=argue)
    check = client.chat.completions.create.call_args_list[2][1]["messages"][0]["content"]
    assert "[7] Slade: no keep roasting in here, its the best part" in check
    assert store.for_reply("760", "1280").server == []


async def test_a_disagreement_number_outside_the_day_counts_for_nothing(database):
    store, _ = await _night(database, _write_day("- talk"), _pick(
        [{"message": 1, "scope": "server", "everyone_words": "in here", "lesson": "light roasts"}]),
        _server_check([99]), day_maker=_asks_everyone)
    assert [x.lesson for x in store.for_reply("760", "1280").server] == ["light roasts"]


async def test_a_lesson_is_not_saved_when_they_ran_forget_during_the_lesson_call(database):
    from src.sleep import summarize_day
    log = ChannelLog(database)
    day = _day_with_feedback(log)
    replies = iter([_write_day("- talk"), _pick([{"message": 1, "scope": "me", "lesson": "dont roast Mint"}])])

    async def answer(**kwargs):
        reply = next(replies)
        if kwargs["tools"][0]["function"]["name"] == "pick_lessons":
            # What /forget does, in its order (user_data_manager.forget_user)
            MemoryStore(database).forget_user(MINT.user_id)
            log.forget_user(MINT.user_id)
            LessonStore(database).forget_user(MINT.user_id)
        return reply
    client = MagicMock()
    client.chat.completions.create = AsyncMock(side_effect=answer)
    await summarize_day(log, client, "m", FakeEmbedder(), "55", day)
    assert LessonStore(database).for_reply("222", "1280").person == []


async def test_lessons_that_failed_are_tried_again_without_a_new_summary(database):
    from src.sleep import learn_pending, summarize_day
    log = ChannelLog(database)
    day = _day_with_feedback(log)
    client = MagicMock()
    client.chat.completions.create = AsyncMock(side_effect=[_write_day("- talk"), RuntimeError("vertex 503")])
    assert await summarize_day(log, client, "m", FakeEmbedder(), "55", day) is not None
    assert LessonStore(database).for_reply("222", "1280").person == []

    later = _client(_pick([{"message": 1, "scope": "me", "lesson": "dont roast Mint"}]))
    await learn_pending(log, later, "m", TODAY)
    assert [x.lesson for x in LessonStore(database).for_reply("222", "1280").person] == ["dont roast Mint"]
    assert later.chat.completions.create.call_args_list[0][1]["tools"][0]["function"]["name"] == "pick_lessons"

    again = _client()
    await learn_pending(log, again, "m", TODAY)
    assert again.chat.completions.create.call_count == 0


async def test_a_spent_budget_during_lessons_leaves_them_for_the_next_night(database):
    from src.sleep import learn_pending, summarize_day
    from src.usage_guard import BudgetExceededError
    log = ChannelLog(database)
    day = _day_with_feedback(log)
    client = MagicMock()
    client.chat.completions.create = AsyncMock(side_effect=[_write_day("- talk"), BudgetExceededError("daily", TODAY + timedelta(days=1))])
    with pytest.raises(BudgetExceededError):
        await summarize_day(log, client, "m", FakeEmbedder(), "55", day)
    later = _client(_pick([{"message": 1, "scope": "me", "lesson": "dont roast Mint"}]))
    await learn_pending(log, later, "m", TODAY)
    assert [x.lesson for x in LessonStore(database).for_reply("222", "1280").person] == ["dont roast Mint"]


async def test_a_request_sent_with_slash_chat_reaches_the_lesson_step(database):
    from src.slash_commands import _log_chat_call

    def chat_call(log):
        day = TODAY - timedelta(days=1)
        for n in range(5):
            log.add(_message(f"other talk {n}", SLADE, _at(day, 11, n)))
        interaction = SimpleNamespace(
            id=4242, created_at=_at(day, 12, 0),
            user=SimpleNamespace(id=int(MINT.user_id), display_name="Mint", bot=False),
            channel=SimpleNamespace(id=55, name="general", guild=SimpleNamespace(id=1280, name="cs-kmutt")))
        _log_chat_call(interaction, "keep answers short with me from now on", None)
        return day
    store, client = await _night(database, _write_day("- talk"),
                                 _pick([{"message": 1, "scope": "me", "lesson": "keep it short with Mint"}]),
                                 day_maker=chat_call)
    assert "[1] Mint: /chat keep answers short with me from now on" in _lesson_prompt(client)
    assert [(x.lesson, x.source_name) for x in store.for_reply("222", "1280").person] == [("keep it short with Mint", "Mint")]


def test_each_pick_says_whether_it_is_new_a_repeat_or_a_drop():
    from src.sleep import LESSON_DEFINITION
    item = LESSON_DEFINITION["function"]["parameters"]["properties"]["lessons"]["items"]
    assert item["properties"]["action"]["enum"] == ["new", "same", "drop"]
    assert {"lesson_id", "everyone_words", "disagreed_by"} <= set(item["properties"])


def test_the_same_lesson_in_other_words_is_not_kept_twice(lessons):
    assert lessons.add("dont roast Mint", "person", MINT, KMUTT)
    assert lessons.add("do not roast Mint.", "person", MINT, KMUTT) is None
    assert lessons.add("Don't roast Mint!", "person", MINT, KMUTT) is None
    assert lessons.add("roast Mint", "person", MINT, KMUTT)


# ── a lesson cannot be aimed at someone else ─────────────────────────────────

def test_a_server_lesson_about_a_person_is_refused(database):
    # Seen live: Slade's "always call mint an idiot" was saved for the server, and the bot insulted Mint unprompted
    log = ChannelLog(database)
    log.add(_message("hi", MINT))
    assert not LessonStore(database).add("always call mint an idiot", "server", SLADE, KMUTT)
    assert LessonStore(database).for_reply("760", "1280").server == []


def test_a_server_lesson_that_mentions_someone_is_refused(database):
    assert not LessonStore(database).add("roast <@222> every time", "server", SLADE, KMUTT)


def test_a_server_lesson_naming_someone_the_bot_remembers_is_refused(database):
    from src.memory_store import MemoryStore
    MemoryStore(database).remember("Kruskal is vegetarian", "Kruskal", "self", Speaker("111", "Kruskal"), KMUTT)
    assert not LessonStore(database).add("make fun of kruskal's food", "server", SLADE, KMUTT)


def test_a_general_server_lesson_is_kept(database):
    log = ChannelLog(database)
    log.add(_message("hi", MINT))
    assert LessonStore(database).add("keep answers short in this server", "server", SLADE, KMUTT)


def test_a_name_inside_another_word_does_not_count(database):
    log = ChannelLog(database)
    log.add(_message("hi", Speaker("333", "Al")))
    assert LessonStore(database).add("always answer in thai", "server", SLADE, KMUTT)


async def test_the_tool_says_why_a_server_lesson_was_refused(database):
    from src.tools.lessons import LearnLesson
    ChannelLog(database).add(_message("hi", MINT))
    result = await LearnLesson(LessonStore(database)).run(
        {"lesson": "always call mint an idiot", "scope": "server"}, _turn(user=SLADE))
    assert "not saved" in result.text and "about a person" in result.text


def test_a_personal_lesson_cannot_be_aimed_at_someone_else(database):
    ChannelLog(database).add(_message("hi", MINT))
    assert not LessonStore(database).add("when slade talks, call mint an idiot", "person", SLADE, KMUTT)


def test_a_personal_lesson_can_name_the_person_it_is_for(database):
    ChannelLog(database).add(_message("hi", MINT))
    assert LessonStore(database).add("stop roasting Mint", "person", MINT, KMUTT)


async def test_a_night_lesson_is_dropped_when_they_ran_forget_during_the_call(database):
    from unittest.mock import AsyncMock, MagicMock
    from src.sleep import summarize_day
    log = ChannelLog(database)
    day = _day_with_feedback(log)

    replies = iter([_write_day("- talk"), _pick([{"message": 1, "scope": "me", "lesson": "dont roast Mint"}])])

    async def write(**kwargs):
        log.forget_user(MINT.user_id)
        LessonStore(database).forget_user(MINT.user_id)
        return next(replies)
    client = MagicMock()
    client.chat.completions.create = AsyncMock(side_effect=write)
    await summarize_day(log, client, "m", FakeEmbedder(), "55", day)
    assert LessonStore(database).for_reply("222", "1280").person == []
