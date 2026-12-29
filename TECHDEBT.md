# Tech debt

Things left short of how they should be done, newest first. Delete an entry, and its
`TODO(techdebt)` comment in the code, in the commit that fixes it.

## Nothing warns when the bot is swapped out again
- Added: 2026-12-29
- Where: `src/memory_lock.py`, `deployment/docker-compose.yml`
- What was skipped: a check that runs on the server and says when the memory lock is off or
  the bot has pages in swap. The only sign today is one line in the log at startup
  (`Memory locked in RAM` or `Memory not locked`).
- Why: it needs a place to send the warning, and that's a hosting decision.
- Risk: the same problem was fixed once before (3.30.1, swappiness 10) and came back without
  anyone seeing it until slash commands failed. If the `ulimits` lines are lost from the
  compose file on the server, the lock is skipped and the slow first reply returns.
- Fix: show `VmLck` and `VmSwap` from `/proc/self/status` in `/setup`, and log a WARNING
  when a reply is picked up more than 2 seconds late.

## Only /chat, /tldr and /usage answer after Discord stopped waiting
- Added: 2026-12-29
- Where: `src/slash_commands.py` (`register_commands`, `_acknowledge`, `_post_late`)
- What was skipped: the other slash commands still answer with `interaction.response`
  directly. When one reaches the bot more than 3 seconds late, the person sees "The
  application did not respond" and the log gets one WARNING.
- Why: the three commands changed are the ones that failed on the server or call another
  service first. The rest answer from memory or a local file.
- Risk: a late `/memory`, `/note`, `/forget`, `/music` or `/uniloom` gives no answer. With
  the memory locked this should be rare. `/forget`, `/memory` and `/note` also do their
  database work before they acknowledge, so a slow disk can use up the 3 seconds.
- Fix: acknowledge first in those three (private, with `_acknowledge(interaction,
  ephemeral=True)`), then answer with `followup.send`. For the rest, decide per command
  whether a late answer in the channel is wanted, since several of them are private.

## A late slash command was never run against Discord
- Added: 2026-12-29
- Where: `tests/unit/test_slash_commands.py` (the tests from `_late_interaction` down)
- What was skipped: a run of the late path on Discord itself. The tests use a stand-in
  interaction that raises the same error Discord returned on the server (10062).
- Why: a bot can't run a slash command, so it takes a person.
- Risk: something the stand-in gets wrong about Discord (for example whether the channel
  post or the DM is allowed where `/chat` is used as a user-installed app) shows up only
  in real use.
- Fix: after a deploy, pause the bot for 5 seconds while running `/chat hi`
  (`sudo docker pause chronochunk; sleep 5; sudo docker unpause chronochunk`). The answer
  has to arrive in the channel, or in a DM, under a small line that quotes the question.

## The typing indicator starts after the history fetch
- Added: 2026-12-29
- Where: `src/message_processor.py` (`_respond`)
- What was skipped: showing "ChronoChunk is typing" as soon as a message is picked up.
- Why: on a warm bot the history fetch takes about 0.25 seconds, so nobody sees the gap.
  It was 2 to 5 seconds only while the bot was being read back from swap.
- Risk: if the bot is slow again for any reason, a message looks ignored for a few seconds.
- Fix: enter `typing_in_background(message.channel)` before the `history` step.
