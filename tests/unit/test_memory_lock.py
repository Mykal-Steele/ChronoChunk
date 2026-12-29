"""The bot asks the kernel to keep its memory in RAM, so a quiet bot is not read back from disk."""

import errno
import logging
import resource
import subprocess
import sys

import pytest

from src import memory_lock
from src.memory_lock import MCL_CURRENT, MCL_FUTURE, MCL_ONFAULT, lock_memory

UNLIMITED = resource.RLIM_INFINITY


class FakeLibc:
    """Stands in for the C library: records the mlockall call and answers as told."""

    def __init__(self, result=0, error=0):
        self.calls = []
        self.result = result
        self.error = error

    def mlockall(self, flags):
        self.calls.append(flags)
        return self.result


def test_it_locks_what_is_loaded_and_whatever_is_loaded_later():
    # On 2026-12-29 the live bot had 111 MB in the swap file and 23 MB in RAM. Reading it
    # back cost about 1,250 disk reads before /usage could answer, and Discord gave up at 3s.
    libc = FakeLibc()

    assert lock_memory(libc=libc, limit=UNLIMITED) is True

    assert libc.calls == [MCL_CURRENT | MCL_FUTURE | MCL_ONFAULT]


def test_pages_are_locked_when_first_used_not_all_at_once():
    # Without MCL_ONFAULT every mapping is filled at once, each thread's 8 MB stack
    # included, and the bot would hold hundreds of MB of a 1 GB machine for nothing
    libc = FakeLibc()

    lock_memory(libc=libc, limit=UNLIMITED)

    assert libc.calls[0] & MCL_ONFAULT


@pytest.mark.parametrize("limit", [0, 65536, 8 * 1024 * 1024])
def test_it_does_nothing_while_locked_memory_has_a_limit(limit, caplog):
    # MCL_FUTURE with a limit makes every later allocation past the limit fail, so the
    # bot would crash some hours in. Docker's default is 8 MB (seen on the VM, 2026-12-29).
    libc = FakeLibc()

    with caplog.at_level(logging.WARNING):
        assert lock_memory(libc=libc, limit=limit) is False

    assert libc.calls == []
    assert "memlock" in caplog.text


def test_a_refusal_from_the_kernel_is_logged_and_the_bot_still_starts(caplog):
    libc = FakeLibc(result=-1)

    with caplog.at_level(logging.WARNING):
        assert lock_memory(libc=libc, limit=UNLIMITED, last_error=lambda: errno.EPERM) is False

    assert "EPERM" in caplog.text


def test_a_system_without_mlockall_is_not_an_error():
    # Windows and macOS, where the bot is only ever run by hand
    assert lock_memory(libc=object(), limit=UNLIMITED) is False


def test_the_limit_is_read_from_the_process_when_not_given(monkeypatch):
    libc = FakeLibc()
    monkeypatch.setattr(memory_lock.resource, "getrlimit", lambda which: (4096, 4096))

    assert lock_memory(libc=libc) is False
    assert libc.calls == []


def test_the_kernel_really_pins_the_pages_when_the_limit_allows():
    """
    The real call, in a process of its own so the test run is not locked with it. It needs
    `--ulimit memlock=-1:-1` on the container, which is what deployment/docker-compose.yml
    gives the bot and what CI passes to the test run.
    """
    if resource.getrlimit(resource.RLIMIT_MEMLOCK)[0] != UNLIMITED:
        pytest.skip("locked memory is limited here, run the container with --ulimit memlock=-1:-1")
    script = (
        "from src.memory_lock import lock_memory\n"
        "locked = lock_memory()\n"
        "blob = bytearray(32 * 1024 * 1024)\n"  # memory asked for after the lock
        "for i in range(0, len(blob), 4096): blob[i] = 1\n"
        "status = dict(line.split(':', 1) for line in open('/proc/self/status'))\n"
        "print(locked, int(status['VmLck'].split()[0]), int(status['VmRSS'].split()[0]))\n"
    )

    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True).stdout.split()

    locked, vm_lck_kb, vm_rss_kb = out[0], int(out[1]), int(out[2])
    assert locked == "True"
    # The 32 MB touched after the lock is pinned, and so is nearly everything else in RAM
    assert vm_lck_kb >= 32 * 1024
    assert vm_lck_kb >= 0.9 * vm_rss_kb


def test_the_bot_locks_its_memory_before_it_connects(monkeypatch):
    from src import bot as bot_module

    order = []
    fake_bot = type("FakeBot", (), {"run": lambda self, *a, **k: order.append("run")})
    monkeypatch.setattr(bot_module, "DISCORD_TOKEN", "token")
    monkeypatch.setattr(bot_module, "ChronoChunk", fake_bot)
    monkeypatch.setattr(bot_module, "lock_memory", lambda: order.append("lock"))

    bot_module.main()

    assert order == ["lock", "run"]


def test_the_container_may_lock_as_much_memory_as_it_has():
    # Docker gives a container 8 MB of lockable memory unless the compose file says otherwise
    import re

    with open("deployment/docker-compose.yml") as f:
        text = f.read()
    # The bot's service only: the tunnel has no reason to lock anything
    bot_service = text.split("\n  tunnel:")[0]

    assert re.search(r"\n    ulimits:\n      memlock: -1\n", bot_service)
