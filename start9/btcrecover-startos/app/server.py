#!/usr/bin/env python3
"""Web server for the BTCRecover page: login, uploads and a small JSON API.

Started by launcher.py with an open listening socket, without root, without a
network of its own and with a RAM disk as the only place to write to.

Login hands out a bearer token instead of a cookie. All services of a StartOS
server share one host name, and a cookie would be sent to every one of them.
"""

import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import jobs  # noqa: E402
import recipes  # noqa: E402
from runner import harden_process  # noqa: E402

RAM_DIR = os.environ.get("RAM_DIR", "")
PASSWORD_HASH = os.environ.get("UI_PASSWORD_HASH", "")
MAX_JSON = 8 << 20
MAX_UPLOAD = 512 << 20
SESSION_SECONDS = 12 * 3600

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".zip": "application/zip",
}
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class ApiError(Exception):
    def __init__(self, status, code, name=None):
        super().__init__(code)
        self.status, self.body = status, {"error": code, "field": name}


def reaches_network():
    """Asks the kernel for a route. Connecting a UDP socket sends no packet."""
    for family, address in (
        (socket.AF_INET, "192.0.2.1"),
        (socket.AF_INET6, "2001:db8::1"),
    ):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as probe:
                probe.connect((address, 9))
            return True
        except OSError:
            continue
    return False


def available_memory():
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) << 10
    return 0


def swaps_to_disk():
    """Compressed swap inside the memory (zram) is fine, it never leaves it."""
    try:
        with open("/proc/swaps") as f:
            return any(not line.startswith("/dev/zram") for line in f.readlines()[1:])
    except OSError:
        return False


def password_matches(password):
    """Checks against "scrypt:N:r:p:salt:hash" as written by the StartOS action."""
    _, n, r, p, salt, expected = PASSWORD_HASH.split(":")
    actual = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=int(n),
        r=int(r),
        p=int(p),
        maxmem=128 << 20,
        dklen=len(expected) // 2,
    )
    return hmac.compare_digest(actual, bytes.fromhex(expected))


def safe_name(name):
    """Keeps the name recognizable, but safe as an argument for BTCRecover."""
    name = re.sub(r"[^\w.\-]+", "_", name.replace("\\", "/").rsplit("/", 1)[-1])
    return name.lstrip(".-")[-80:] or "file"


class App:
    def __init__(self):
        self.isolated = bool(os.environ.get("NETWORK_ISOLATED")) and not reaches_network()
        self.cpus = len(os.sched_getaffinity(0))
        self.files = {}
        self.job = None
        self.finished_jobs = 0
        self.lock = threading.Lock()
        self._sessions = {}
        self._login_lock = threading.Lock()

    # --- login ---------------------------------------------------------------

    def login(self, body):
        with self._login_lock:
            if not password_matches(str(body.get("password") or "")):
                time.sleep(1)
                raise ApiError(403, "wrong_password")
        token = secrets.token_urlsafe(32)
        self._sessions[token] = time.monotonic() + SESSION_SECONDS
        return {"token": token}

    def logout(self, token):
        self._sessions.pop(token, None)
        return {}

    def authenticated(self, token):
        now = time.monotonic()
        if self._sessions.get(token, 0) < now:
            self._sessions.pop(token, None)
            return False
        self._sessions[token] = now + SESSION_SECONDS
        return True

    # --- state ---------------------------------------------------------------

    def health(self):
        return {"network": self.isolated, "ram": bool(RAM_DIR), "finished": self.finished()}

    def finished(self):
        """Counts long searches that ended on their own. StartOS notifies then."""
        job = self.job
        if job and job.outcome not in (None, "interrupted"):
            return self.finished_jobs + (job.finished - job.started > 300)
        return self.finished_jobs

    def state(self):
        job = self.job
        return {
            "network": self.isolated,
            "ram": bool(RAM_DIR),
            "swap": swaps_to_disk(),
            "cpus": self.cpus,
            "files": [
                {key: item[key] for key in ("id", "name", "size")}
                for item in self.files.values()
            ],
            "job": job.snapshot() if job else None,
        }

    # --- files ---------------------------------------------------------------

    def upload(self, name, stream, size):
        self._require_ram()
        if size > min(MAX_UPLOAD, shutil.disk_usage(RAM_DIR).free - (16 << 20)):
            raise ApiError(413, "file_too_big")
        file_id = secrets.token_hex(8)
        path = os.path.join(RAM_DIR, "files", file_id)
        try:
            with open(path, "wb") as f:
                while size:
                    chunk = stream.read(min(size, 1 << 20))
                    if not chunk:
                        raise ApiError(400, "upload_incomplete")
                    f.write(chunk)
                    size -= len(chunk)
        except BaseException:
            os.unlink(path)
            raise
        original = safe_name(name)
        with self.lock:
            item = {
                "id": file_id,
                "name": self._free_name(original),
                "original": original,
                "size": os.path.getsize(path),
                "path": path,
            }
            self.files[file_id] = item
        return {key: item[key] for key in ("id", "name", "size")}

    def _free_name(self, name):
        taken = {item["name"] for item in self.files.values()}
        taken |= {"derivationpath-lists", "typos"}
        stem, ending = os.path.splitext(name)
        count = 2
        while name in taken:
            name, count = f"{stem}-{count}{ending}", count + 1
        return name

    def delete_file(self, body):
        with self.lock:
            if self.job and self.job.running:
                raise ApiError(409, "job_running")
            item = self.files.pop(body.get("id"), None)
        if item:
            os.unlink(item["path"])
        return {}

    def inspect(self, body):
        """Tells which wallet a file belongs to, without trying any password."""
        item = self.files.get(body.get("id"))
        if not item:
            raise ApiError(404, "file_missing")
        task = {"kind": "inspect", "argv": [item["path"]], "cwd": RAM_DIR}
        deadline = time.monotonic() + 60
        result = jobs.run_task(
            {**task, "memory_limit": self._memory_limit()},
            lambda data: None,
            lambda: deadline if time.monotonic() > deadline else 0,
        )
        kind = result.get("wallet_type")
        return {
            "wallet": kind.removeprefix("Wallet") if kind else None,
            "difficulty": result.get("difficulty"),
        }

    # --- jobs ----------------------------------------------------------------

    def _require_ram(self):
        if not RAM_DIR:
            raise ApiError(503, "no_ram")

    def _memory_limit(self):
        return max(1 << 30, available_memory() // 2)

    def start_job(self, form):
        self._require_ram()
        if not self.isolated and not form.get("allowNetwork"):
            raise ApiError(409, "not_isolated")
        try:
            plan = recipes.build(form, self.files, self.cpus)
        except recipes.FormError as e:
            raise ApiError(422, e.code, e.field) from None
        with self.lock:
            if self.job and self.job.running:
                raise ApiError(409, "job_running")
            self.finished_jobs = self.finished()
            folder = os.path.join(RAM_DIR, "job")
            self.job = jobs.Job(plan, form, folder, self._memory_limit())
            self.job.start()
        return self.state()

    def stop_job(self):
        if self.job:
            self.job.stop()
        return self.state()

    def job_form(self):
        return self.job.form if self.job else {}

    def job_output(self, name):
        path = self.job.outputs().get(name) if self.job else None
        if not path:
            raise ApiError(404, "file_missing")
        return path

    def wipe(self):
        if self.job and self.job.running:
            self.job.kill()
        clear_ram()


def clear_ram():
    if not RAM_DIR:
        return
    for name in os.listdir(RAM_DIR):
        path = os.path.join(RAM_DIR, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.unlink(path)
    os.mkdir(os.path.join(RAM_DIR, "files"), 0o700)


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "btcrecover-ui", ""
    timeout = 60
    app = None
    static = {}

    def log_message(self, *args):
        pass  # file names and paths stay out of the service log

    def _send(self, status, content, kind, extra=()):
        self.send_response(status)
        for name, value in (*HEADERS.items(), *extra):
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _json(self, status, value):
        self._send(status, json.dumps(value).encode(), "application/json")

    def _body_size(self, limit):
        try:
            size = int(self.headers["Content-Length"])
        except (TypeError, ValueError):
            raise ApiError(411, "bad_request") from None
        if not 0 <= size <= limit:
            raise ApiError(413, "file_too_big")
        return size

    def _json_body(self):
        try:
            body = json.loads(self.rfile.read(self._body_size(MAX_JSON)) or b"{}")
        except ValueError:
            raise ApiError(400, "bad_request") from None
        if not isinstance(body, dict):
            raise ApiError(400, "bad_request")
        return body

    def _token(self):
        return (self.headers.get("Authorization") or "").removeprefix("Bearer ")

    def _handle(self, route):
        try:
            route(urlsplit(self.path))
        except ApiError as e:
            self.close_connection = True
            self._json(e.status, e.body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            full = isinstance(e, OSError) and e.errno == errno.ENOSPC
            self.close_connection = True
            self._json(507 if full else 500, {"error": "file_too_big" if full else "server"})

    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def _get(self, url):
        if url.path in self.static:
            return self._send(200, *self.static[url.path])
        if url.path == "/healthz":
            return self._json(200, self.app.health())
        if not self.app.authenticated(self._token()):
            raise ApiError(401, "login")
        if url.path == "/api/state":
            return self._json(200, self.app.state())
        if url.path == "/api/job/form":
            return self._json(200, self.app.job_form())
        if url.path == "/api/job/output":
            path = self.app.job_output(parse_qs(url.query).get("name", [""])[0])
            return self._send_file(path)
        raise ApiError(404, "not_found")

    def _send_file(self, path):
        with open(path, "rb") as f:
            self.send_response(200)
            for name, value in HEADERS.items():
                self.send_header(name, value)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.end_headers()
            shutil.copyfileobj(f, self.wfile)

    def _post(self, url):
        app = self.app
        if url.path == "/api/login":
            return self._json(200, app.login(self._json_body()))
        if not app.authenticated(self._token()):
            raise ApiError(401, "login")
        if url.path == "/api/files":
            name = parse_qs(url.query).get("name", ["file"])[0]
            size = self._body_size(MAX_UPLOAD)
            return self._json(200, app.upload(name, self.rfile, size))
        body = self._json_body()
        if url.path == "/api/wipe":
            app.wipe()
            self._json(200, {})
            self.connection.shutdown(socket.SHUT_WR)
            return self.server.replace_process()
        actions = {
            "/api/logout": lambda: app.logout(self._token()),
            "/api/files/delete": lambda: app.delete_file(body),
            "/api/files/inspect": lambda: app.inspect(body),
            "/api/job": lambda: app.start_job(body),
            "/api/job/stop": app.stop_job,
        }
        if url.path not in actions:
            raise ApiError(404, "not_found")
        return self._json(200, actions[url.path]())


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, listener):
        super().__init__(listener.getsockname(), Handler, bind_and_activate=False)
        self.socket.close()
        self.socket = listener

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), (OSError, SystemExit)):
            traceback.print_exc()  # anything but a visitor who hung up

    def replace_process(self):
        """Starts over in a fresh process image: old inputs leave the memory too."""
        time.sleep(0.2)
        self.socket.set_inheritable(True)
        os.execv(sys.executable, [sys.executable, "-s", os.path.abspath(__file__)])


def load_static():
    folder = os.path.join(HERE, "static")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), "rb") as f:
            kind = STATIC_TYPES[os.path.splitext(name)[1]]
            Handler.static["/" + name] = (f.read(), kind)
    Handler.static["/"] = Handler.static.pop("/index.html")


def main():
    if not PASSWORD_HASH:
        sys.exit("UI_PASSWORD_HASH is not set")
    harden_process()
    clear_ram()
    load_static()
    app = Handler.app = App()
    listener = socket.socket(fileno=int(os.environ["LISTEN_FD"]))
    listener.set_inheritable(False)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"Ready. Network isolation: {app.isolated}, RAM disk: {bool(RAM_DIR)}", flush=True)
    try:
        Server(listener).serve_forever()
    finally:
        app.wipe()


if __name__ == "__main__":
    main()
