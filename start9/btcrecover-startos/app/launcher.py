#!/usr/bin/env python3
"""Container entry point: builds the sandbox, then becomes the web server.

Root is only needed for the first few milliseconds:

1. mount a private tmpfs, so seeds, passwords and wallets never touch a disk,
2. open the listening socket in the container's network,
3. move into an empty network namespace: from here on neither the web server
   nor BTCRecover can open a connection to anywhere,
4. drop root and exec the server, which keeps the already open socket as its
   only link to the outside.

Steps 1 and 3 can fail on an unusual host. The server is told what worked and
refuses to start searches (or asks first) instead of pretending.
"""

import ctypes
import os
import pwd
import socket
import sys

PORT = int(os.environ.get("PORT", "8080"))
USER = "btcrecover"
RAM_DIR = "/ram"
MAX_RAM_DISK = 1 << 30

MS_NOSUID, MS_NODEV, MS_NOEXEC = 0x2, 0x4, 0x8
MS_REC, MS_PRIVATE = 0x4000, 0x40000
PR_SET_NO_NEW_PRIVS = 38

libc = ctypes.CDLL(None, use_errno=True)
libc.mount.argtypes = (
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_ulong,
    ctypes.c_char_p,
)


def mount(source, target, kind, flags, options=None):
    if libc.mount(source, target.encode(), kind, flags, options):
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), target)


def total_memory():
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")


def is_tmpfs(path):
    """Checks the mount table instead of trusting that a mount call worked."""
    best, kind = "", ""
    with open("/proc/self/mountinfo") as table:
        for line in table:
            left, right = line.split(" - ", 1)
            point = left.split()[4]
            inside = path == point or path.startswith(point.rstrip("/") + "/")
            if inside and len(point) >= len(best):
                best, kind = point, right.split()[0]
    return kind == "tmpfs"


def private_ram(user):
    """Returns a folder that only exists in memory, or None."""
    owner = f"uid={user.pw_uid},gid={user.pw_gid},mode=0700"
    size = min(total_memory() // 4, MAX_RAM_DISK)
    flags = MS_NOSUID | MS_NODEV | MS_NOEXEC
    try:
        os.unshare(os.CLONE_NEWNS)
        mount(b"none", "/", None, MS_REC | MS_PRIVATE)
        for path, limit in ((RAM_DIR, size), ("/dev/shm", 64 << 20)):
            os.makedirs(path, exist_ok=True)
            mount(b"tmpfs", path, b"tmpfs", flags, f"size={limit},{owner}".encode())
    except OSError as e:
        print(f"Could not mount a private RAM disk: {e}", flush=True)
    if is_tmpfs(RAM_DIR):
        return RAM_DIR
    if is_tmpfs("/dev/shm"):
        fallback = "/dev/shm/btcrecover"
        os.makedirs(fallback, mode=0o700, exist_ok=True)
        os.chown(fallback, user.pw_uid, user.pw_gid)
        return fallback
    return None


def cut_network():
    try:
        os.unshare(os.CLONE_NEWNET)
        return True
    except OSError as e:
        print(f"Could not enter an empty network namespace: {e}", flush=True)
        return False


def drop_root(user):
    os.setgroups([])
    os.setresgid(user.pw_gid, user.pw_gid, user.pw_gid)
    os.setresuid(user.pw_uid, user.pw_uid, user.pw_uid)
    libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)


def main():
    os.umask(0o077)
    user = pwd.getpwnam(USER)
    ram_dir = private_ram(user)

    listener = socket.create_server(("0.0.0.0", PORT), backlog=64)
    os.set_inheritable(listener.fileno(), True)

    isolated = cut_network()
    drop_root(user)

    server = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")
    environment = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "HOME": ram_dir or "/nonexistent",
        "TMPDIR": ram_dir or "/nonexistent",
        "PYTHONDONTWRITEBYTECODE": "1",
        "UI_PASSWORD_HASH": os.environ.get("UI_PASSWORD_HASH", ""),
        "RAM_DIR": ram_dir or "",
        "NETWORK_ISOLATED": "1" if isolated else "",
        "LISTEN_FD": str(listener.fileno()),
    }
    os.chdir("/")
    os.execve(sys.executable, [sys.executable, "-s", server], environment)


if __name__ == "__main__":
    main()
