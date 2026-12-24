#!/usr/bin/env python3
"""Runs exactly one BTCRecover task in a process of its own.

The task arrives as JSON on stdin, so seeds, passwords and keys never appear in
the process list. The result leaves as one JSON object on stdout. Everything
BTCRecover prints goes to stderr, which the server connects to a pseudo
terminal: BTCRecover only shows its progress line on a terminal.
"""

import ctypes
import json
import os
import resource
import signal
import sys
import traceback

BTCRECOVER_DIR = os.environ.get("BTCRECOVER_DIR", "/opt/btcrecover")

PR_SET_PDEATHSIG = 1
PR_SET_DUMPABLE = 4

libc = ctypes.CDLL(None, use_errno=True)


def harden_process():
    """No core dumps and no access for debuggers. Also used by the server."""
    libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def be_a_good_neighbour(memory_limit):
    """Ends together with the server and yields to the other services."""
    libc.prctl(PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0)
    if memory_limit:
        # Hitting this limit ends the search with a clear message. Without it the
        # kernel would pick a process to kill, maybe one of another service.
        resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
    try:
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass
    os.nice(19)


def run(task):
    sys.path.insert(0, BTCRECOVER_DIR)
    os.chdir(task["cwd"])
    kind, argv = task["kind"], task["argv"]

    if kind == "inspect":
        from btcrecover.mcp_server import inspect_wallet_tool

        info = inspect_wallet_tool(argv[0])
        info.pop("wallet_path", None)
        return info

    from btcrecover import api

    sys.argv = ["seedrecover.py" if kind == "seed" else "btcrecover.py"]
    recover = api.recover_seed if kind == "seed" else api.recover_password
    return recover(argv, quiet=True).to_dict()


def main():
    task = json.load(sys.stdin)
    with open(os.devnull) as devnull:
        os.dup2(devnull.fileno(), 0)
    be_a_good_neighbour(task.get("memory_limit"))
    harden_process()
    try:
        result = run(task)
    except KeyboardInterrupt:
        result = {"status": "interrupted"}
    except BaseException as e:  # noqa: BLE001 -- every failure must reach the UI
        traceback.print_exc()
        result = {"status": "error", "message": f"{type(e).__name__}: {e}"}
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
