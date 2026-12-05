"""Launch only disposable loopback instances for integration tests."""
import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


class Instance:
    def __init__(self, home):
        self.home = home
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.env = dict(os.environ, TRACKER_HOME=str(home), TRACKER_ORIGIN=self.origin)
        self.proc = None

    def cli(self, *args):
        return subprocess.check_output(
            [sys.executable, "-m", "tracker", *map(str, args)],
            env=self.env,
            cwd=ROOT,
            text=True,
        ).strip()

    def start(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "tracker", "serve", "--port", str(self.port)],
            env=self.env,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(150):
            if self.proc.poll() is not None:
                raise RuntimeError("Server exited during startup")
            try:
                if self.request("/ui/session")[:2] == (200, {"signed_in": False}):
                    return
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("Server readiness timed out")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=5)

    def request(
        self,
        path,
        method="GET",
        data=None,
        *,
        token=None,
        cookie=None,
        origin=None,
        host=None,
    ):
        headers = {
            "Origin": self.origin if origin is None else origin,
            "Content-Type": "application/json",
        }
        if token:
            headers["Authorization"] = "Bearer " + token
        if cookie:
            headers["Cookie"] = cookie
        if host:
            headers["Host"] = host
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=12)
        try:
            conn.request(
                method, path, None if data is None else json.dumps(data), headers
            )
            response = conn.getresponse()
            raw = response.read()
            return response.status, json.loads(raw), response.getheader("Set-Cookie")
        finally:
            conn.close()

    def login(self):
        code = self.cli("login-code")
        status, _, cookie = self.request("/ui/login", "POST", {"code": code})
        assert status == 200
        return cookie.split(";")[0]
