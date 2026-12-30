"""
Shows what src/memory_lock.py is for: an idle process next to one that needs the RAM.

Not part of the test run. It needs a container with little memory, swap, and no limit on
locked memory, so run it by hand from the repo root, once with each word:

    for mode in nolock lock; do
      docker run --rm --memory 160m --memory-swap 1g --ulimit memlock=-1:-1 \
        --cap-drop ALL --security-opt no-new-privileges:true --user "$(id -u):$(id -g)" \
        -v "$PWD":/app:ro -w /app chronochunk:test python tests/swap_pressure_check.py $mode
    done

Result on 2026-12-29 (MB), which is the state the live bot was found in:

    nolock  before {'VmRSS': 81, 'VmSwap': 0,  'VmLck': 0}   after {'VmRSS': 24, 'VmSwap': 57, 'VmLck': 0}
    lock    before {'VmRSS': 81, 'VmSwap': 0,  'VmLck': 86}  after {'VmRSS': 81, 'VmSwap': 0,  'VmLck': 86}
"""

import subprocess
import sys

IDLE_MB = 60
NEIGHBOUR_MB = 130

IDLE = f"""
import sys, time
sys.path.insert(0, "/app")
from src.memory_lock import lock_memory
locked = lock_memory() if sys.argv[1] == "lock" else False
blob = bytearray({IDLE_MB} * 1024 * 1024)
for i in range(0, len(blob), 4096):
    blob[i] = 1
print("idle process ready, locked:", locked, flush=True)
time.sleep(600)
"""

NEIGHBOUR = f"""
import time
blob = bytearray({NEIGHBOUR_MB} * 1024 * 1024)
for i in range(0, len(blob), 4096):
    blob[i] = 1
time.sleep(3)
"""


def memory_of(pid: int) -> dict:
    """RAM in use, moved to swap and locked, in MB."""
    with open(f"/proc/{pid}/status") as f:
        fields = dict(line.split(":", 1) for line in f)
    return {key: int(fields[key].split()[0]) // 1024 for key in ("VmRSS", "VmSwap", "VmLck")}


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "nolock"
    idle = subprocess.Popen([sys.executable, "-c", IDLE, mode], stdout=subprocess.PIPE, text=True)
    try:
        assert idle.stdout is not None
        print(idle.stdout.readline().strip())
        print("before the neighbour:", memory_of(idle.pid))
        subprocess.run([sys.executable, "-c", NEIGHBOUR], check=False)
        print("after the neighbour: ", memory_of(idle.pid))
    finally:
        idle.kill()


if __name__ == "__main__":
    main()
