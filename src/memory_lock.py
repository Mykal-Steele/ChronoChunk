"""
Keeps the bot's memory in RAM.

The bot sits idle for hours, and on a 1 GB machine the kernel moves an idle program to the
swap file whenever something else needs room (the nightly package check is enough). The
next message then waits while the bot is read back from disk, one page at a time. On the
live VM that was about 1,250 disk reads before /usage could answer and 6,250 before a chat
reply (2026-12-29), so a slash command missed Discord's 3 seconds and a typed message took
half a minute. vm.swappiness only makes this rarer. A lock rules it out.
"""

import ctypes
import ctypes.util
import errno
import logging
import os
import resource
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# From <sys/mman.h> on Linux
MCL_CURRENT = 1
MCL_FUTURE = 2
MCL_ONFAULT = 4


def _load_libc() -> Any:
    return ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)


def lock_memory(libc: Any = None, limit: Optional[int] = None, last_error: Callable[[], int] = ctypes.get_errno) -> bool:
    """
    Ask the kernel never to move this process to swap or drop its code from the page cache.
    True when the lock is in place. Anything that stops it is logged and the bot runs as
    before, so a machine that cannot lock still starts.

    Pages are locked as they are first used (MCL_ONFAULT), so memory the bot only reserved
    stays free. Programs the bot starts, such as ffmpeg and pandoc, are not locked.
    """
    if limit is None:
        limit = resource.getrlimit(resource.RLIMIT_MEMLOCK)[0]
    if limit != resource.RLIM_INFINITY:
        # With a limit, every allocation past it would fail once MCL_FUTURE is set
        logger.warning(
            f"Memory not locked: the memlock limit is {limit} bytes, it has to be unlimited "
            "(ulimits in deployment/docker-compose.yml). A quiet bot can be swapped out."
        )
        return False
    try:
        if libc is None:
            libc = _load_libc()
        mlockall = libc.mlockall
    except OSError, AttributeError:
        logger.info("Memory not locked: this system has no mlockall")
        return False
    if mlockall(MCL_CURRENT | MCL_FUTURE | MCL_ONFAULT) != 0:
        code = last_error()
        name = errno.errorcode.get(code, str(code))
        logger.warning(f"Memory not locked: mlockall failed with {name} ({os.strerror(code)}). A quiet bot can be swapped out.")
        return False
    logger.info("Memory locked in RAM, the bot cannot be swapped out")
    return True
