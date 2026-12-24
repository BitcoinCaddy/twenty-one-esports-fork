"""Runs one search at a time and keeps track of it."""

import codecs
import collections
import fcntl
import json
import os
import pty
import re
import selectors
import shutil
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
import tty

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py")
BTCRECOVER_DIR = os.environ.get("BTCRECOVER_DIR", "/opt/btcrecover")
SECONDS_TO_STOP = 20
SECONDS_BETWEEN_LOG_LINES = 300

# What BTCRecover says -> what the web page explains.
HINTS = [
    (r"--max-eta option", "too_large"),
    (r"out of memory|MemoryError|Cannot allocate memory", "memory"),
    (r"unrecognized wallet format|not a recognized wallet", "unknown_wallet"),
    (r"encrypted key data is corrupted|unrecognized encrypted key type", "bad_extract"),
    (r"(is|was) not encrypted|isn't encrypted", "not_encrypted"),
    (r"invalid address|Invalid address|check code mismatch", "bad_address"),
    (r"No MPK or addresses specified", "needs_target"),
    (r"extended public key|master public key", "bad_xpub"),
    (r"guess wordlist language|find wordlist for language", "language"),
    (r"checksum is wrong|words are missing from the mnemonic", "bad_mnemonic"),
    (r"on line \d+", "token_syntax"),
    (r"EOFError|TclError|no display", "wants_input"),
    (r"unrecognized arguments|expected .*argument|arguments? .*required", "bad_args"),
    (r"invalid \w+ value|exited with status 2", "bad_args"),
]


class OutputParser:
    """Reads BTCRecover's terminal output: progress numbers and log lines."""

    COUNTING = re.compile(r"([\d,]+)\s+ETA: .* and counting")
    PROGRESS = re.compile(r"^(\d+) of (\d+) \[")
    OPEN_END = re.compile(r"(\d+)\s+elapsed: ")
    PHASE = re.compile(r"Phase (\d+)/(\d+):")
    WALLET = re.compile(r"^Wallet Type: (?:\w+\.)*(?:Wallet)?(\w+)")
    DIFFICULTY = re.compile(r"^Wallet difficulty: (.+)")
    PLANNED = re.compile(r"Will try ([\d,]+) passwords")
    INTERRUPTED = re.compile(r"Interrupted after finishing password # ([\d,]+)")
    PATH = re.compile(r"derivation path: (\S+)")
    SPEED = re.compile(r"Performance test completed: .*\(([\d.]+) passwords/s\)")
    NOISE = re.compile(
        r"^\s*$|^Duplicate Check Level|^Notice: (Loading|Finished) File"
        r"|^Skipping derivation path|^Pre-start benchmark: "
    )

    def __init__(self):
        self.log = collections.deque(maxlen=400)
        self.activity = "starting"
        self.phase = None
        self.done = self.total = None
        self.searched = False
        self.wallet = self.difficulty = self.path = None
        self.finished_until = self.speed = None
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._rest = ""

    def feed(self, data):
        *lines, rest = (self._rest + self._decoder.decode(data)).split("\n")
        for line in lines:
            *updates, line = line.rstrip("\r").split("\r")
            self._progress(updates)
            self._line(line)
        # Progress lines end in \r and never in \n, so only the tail is kept.
        *updates, self._rest = rest.split("\r")
        self._progress(updates)

    def _progress(self, updates):
        for text in reversed(updates):
            if match := self.PROGRESS.search(text):
                self.activity, self.searched = "searching", True
                self.done, self.total = int(match[1]), int(match[2])
            elif match := self.COUNTING.search(text):
                self.activity, self.total = "counting", None
                self.done = int(match[1].replace(",", ""))
            elif match := self.OPEN_END.search(text):
                self.activity, self.searched = "searching", True
                self.done, self.total = int(match[1]), None
            else:
                continue
            return

    def _line(self, line):
        if match := self.PHASE.search(line):
            self.phase = [int(match[1]), int(match[2])]
            self.activity, self.done, self.total = "starting", None, None
        elif line.startswith("Pre-start benchmark"):
            self.activity = "benchmark" if "completed" not in line else "counting"
        elif line.startswith("Counting passwords"):
            self.activity = "counting"
        elif match := self.PLANNED.search(line):
            self.searched, self.total = True, int(match[1].replace(",", ""))
            self.activity = "searching"
        elif match := self.WALLET.search(line):
            self.wallet = match[1]
        elif match := self.DIFFICULTY.search(line):
            self.difficulty = match[1]
        elif match := self.INTERRUPTED.search(line):
            self.finished_until = int(match[1].replace(",", ""))
        elif match := self.PATH.search(line):
            self.path = match[1]
        elif match := self.SPEED.search(line):
            self.speed = float(match[1])
        elif self.NOISE.search(line):
            return
        self.log.append(line[:2000])


class Speed:
    """Guesses per second over the last minute."""

    def __init__(self):
        self._samples = collections.deque()

    def update(self, done, now):
        if self._samples and done < self._samples[-1][1]:
            self._samples.clear()  # a new phase starts at zero again
        self._samples.append((now, done))
        while self._samples[0][0] < now - 60 and len(self._samples) > 2:
            self._samples.popleft()

    @property
    def value(self):
        if len(self._samples) < 2:
            return None
        (t0, n0), (t1, n1) = self._samples[0], self._samples[-1]
        return (n1 - n0) / (t1 - t0) if t1 > t0 and n1 > n0 else None


def as_utf8(source, target):
    """Links a text file, or rewrites it as UTF-8 if it is something else.

    BTCRecover silently replaces bytes it cannot decode. A list saved by an old
    Windows editor would lose every password with an umlaut without a warning.
    """
    with open(source, "rb") as f:
        utf16 = f.read(2) in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
    if not utf16:
        try:
            with open(source, encoding="utf-8") as f:
                while f.read(1 << 20):
                    pass
            os.symlink(source, target)
            return None
        except UnicodeDecodeError:
            pass
    for encoding in ["utf-16"] if utf16 else ["cp1252", "latin-1"]:
        try:
            with open(source, encoding=encoding, newline="") as old:
                with open(target, "w", encoding="utf-8", newline="") as new:
                    shutil.copyfileobj(old, new, 1 << 20)
            return encoding
        except UnicodeDecodeError:
            continue
    raise UnicodeError("not a text file")


def run_task(task, on_output, should_stop=lambda: 0):
    """Runs runner.py and returns its result.

    Has to stay in the thread that calls it: the kernel ends the child together
    with the thread that started it.
    """
    terminal, child_end = pty.openpty()
    tty.setraw(child_end)
    fcntl.ioctl(child_end, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
    environment = {
        key: os.environ[key]
        for key in ("PATH", "LANG", "HOME", "TMPDIR", "PYTHONDONTWRITEBYTECODE")
        if key in os.environ
    }
    process = subprocess.Popen(
        [sys.executable, "-s", RUNNER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=child_end,
        env={**environment, "BTCRECOVER_DIR": BTCRECOVER_DIR, "COLUMNS": "100"},
        start_new_session=True,
    )
    os.close(child_end)

    def kill_all():
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    output = b""
    asked_to_stop = False
    try:
        process.stdin.write(json.dumps(task).encode())
        process.stdin.close()
        with selectors.DefaultSelector() as selector:
            selector.register(terminal, selectors.EVENT_READ, "terminal")
            selector.register(process.stdout, selectors.EVENT_READ, "result")
            while selector.get_map():
                for key, _ in selector.select(timeout=0.5):
                    try:
                        data = os.read(key.fd, 1 << 16)
                    except OSError:  # EIO: the last process closed the terminal
                        data = b""
                    if not data:
                        selector.unregister(key.fileobj)
                    elif key.data == "terminal":
                        on_output(data)
                    else:
                        output += data
                if process.poll() is not None:
                    kill_all()  # workers left behind keep the terminal open
                requested = should_stop()
                if requested and not asked_to_stop:
                    asked_to_stop = True
                    process.send_signal(signal.SIGINT)
                if requested and time.monotonic() - requested > SECONDS_TO_STOP:
                    kill_all()
    finally:
        kill_all()
        code = process.wait()
        process.stdout.close()
        os.close(terminal)
    try:
        return json.loads(output)
    except ValueError:
        if code == -signal.SIGKILL and not asked_to_stop:
            return {"status": "error", "message": "MemoryError: killed by the system"}
        status = "interrupted" if asked_to_stop else "error"
        return {"status": status, "message": f"process ended with code {code}"}


class Job:
    def __init__(self, plan, form, folder, memory_limit):
        self.plan, self.form, self.folder = plan, form, folder
        self.memory_limit = memory_limit
        self.parser, self.speed = OutputParser(), Speed()
        self.step = 0
        self.checks = []
        self.outcome = self.hint = self.message = self.secret = None
        self.started, self.finished = time.time(), None
        self._stop_requested = 0
        self._inputs = set()
        self._logged = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop_requested = self._stop_requested or time.monotonic()

    def kill(self):
        """Ends the search without waiting for a clean stop."""
        self._stop_requested = time.monotonic() - SECONDS_TO_STOP - 1
        self._thread.join(10)

    @property
    def running(self):
        return self.outcome is None

    def _prepare(self):
        shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(self.folder, mode=0o700)
        # BTCRecover looks for these relative to its working folder.
        for name in ("derivationpath-lists", "typos"):
            os.symlink(os.path.join(BTCRECOVER_DIR, name), self._path(name))
        for name, content in self.plan.texts.items():
            with open(self._path(name), "w", encoding="utf-8", newline="") as f:
                f.write(content)
        for name, source in self.plan.uploads.items():
            os.makedirs(os.path.dirname(self._path(name)), exist_ok=True)
            os.symlink(source, self._path(name))
        for name, source in self.plan.text_uploads.items():
            if encoding := as_utf8(source, self._path(name)):
                self.parser.log.append(f"Converted {name} from {encoding} to UTF-8.")
        self._inputs = set(os.listdir(self.folder))

    def _path(self, name):
        return os.path.join(self.folder, name)

    def _on_output(self, data):
        self.parser.feed(data)
        now = time.monotonic()
        if self.parser.activity == "searching" and self.parser.done is not None:
            self.speed.update(self.parser.done, now)
        if now - self._logged > SECONDS_BETWEEN_LOG_LINES:
            # Only numbers. With these a search can be resumed after a restart.
            self._logged = now
            p = self.parser
            print(f"{self.plan.mode}: {p.activity} {p.done} of {p.total}", flush=True)

    def _run(self):
        print(f"{self.plan.mode}: started", flush=True)
        try:
            self._prepare()
            result = self._run_steps()
        except Exception as e:  # noqa: BLE001 -- a job must always reach an end
            result = {"status": "error", "message": f"{type(e).__name__}: {e}"}
        self._conclude(result)
        print(f"{self.plan.mode}: {self.outcome}", flush=True)

    def _run_steps(self):
        result = {"status": "error"}
        for self.step, step in enumerate(self.plan.steps, 1):
            if self.step > 1:
                log = self.parser.log
                self.parser, self.speed = OutputParser(), Speed()
                self.parser.log.extend(log)
            if step.label:
                self.parser.log.append(f"--- {step.label}")
            task = {
                "kind": step.kind,
                "argv": step.argv,
                "cwd": self.folder,
                "memory_limit": self.memory_limit,
            }
            result = run_task(task, self._on_output, lambda: self._stop_requested)
            if self._stop_requested:
                break
            if step.label:
                found = result.get("password") or result.get("mnemonic")
                passed = found == step.expect if step.expect else bool(self.parser.speed)
                check = {"label": step.label, "ok": passed, "rate": self.parser.speed}
                self.checks.append(check)
        return result

    def _conclude(self, result):
        self.secret = result.get("password") or result.get("mnemonic")
        status, message = result.get("status"), str(result.get("message") or "")
        # An empty passphrase or password is a valid find.
        if status == "found" and self.secret is None:
            self.secret = result.get("password", "")
        if self._stop_requested and status != "found":
            status = "interrupted"
        elif self.plan.mode == "selftest":
            complete = len(self.checks) == len(self.plan.steps)
            passed = complete and all(check["ok"] for check in self.checks)
            status, self.secret = "passed" if passed else "failed", None
        elif status == "interrupted":
            # Nobody stopped it, so BTCRecover ran into an error of its own.
            status = "error"
        if status == "error":
            self.message = message.removeprefix("exited with status ").strip()
            text = "\n".join([message, *list(self.parser.log)[-15:]])
            matches = (hint for pattern, hint in HINTS if re.search(pattern, text))
            self.hint = next(matches, None)
        elif status == "not_found" and not self.parser.searched:
            self.hint = "nothing_searched"
        self.finished = time.time()
        self.outcome = status

    def outputs(self):
        """Files BTCRecover wrote, e.g. a decrypted wallet dump."""
        if self.running or not os.path.isdir(self.folder):
            return {}
        names = sorted(set(os.listdir(self.folder)) - self._inputs)
        paths = {name: self._path(name) for name in names}
        return {name: path for name, path in paths.items() if os.path.isfile(path)}

    def snapshot(self):
        p, rate = self.parser, self.speed.value
        remaining = p.total - p.done if p.total and p.done is not None else None
        return {
            "mode": self.plan.mode,
            "outcome": self.outcome,
            "stopping": self.running and bool(self._stop_requested),
            "step": [self.step, len(self.plan.steps)],
            "activity": p.activity,
            "phase": p.phase,
            "done": p.done,
            "total": p.total,
            "rate": rate,
            "eta": remaining / rate if rate and remaining is not None else None,
            "started": self.started,
            "finished": self.finished,
            "now": time.time(),
            "wallet": p.wallet,
            "difficulty": p.difficulty,
            "path": p.path if self.outcome == "found" else None,
            "secret": self.secret,
            "hint": self.hint,
            "message": self.message,
            "resumeAt": p.finished_until if self.plan.resumable else None,
            "resumable": self.plan.resumable,
            "checks": self.checks,
            "outputs": [
                {"name": name, "size": os.path.getsize(path)}
                for name, path in self.outputs().items()
            ],
            "log": list(p.log),
        }
