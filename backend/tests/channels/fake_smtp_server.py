"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

A real SMTP server on localhost whose replies a test scripts, so smtplib runs
the whole conversation (greeting, login, sender, recipient, data, body).
"""

import socketserver
import threading
from typing import Dict, List, Optional

# What each step answers unless a test scripts otherwise
DEFAULT_REPLIES = {"auth": "235 ok", "mail": "250 ok", "rcpt": "250 ok", "data": "354 go", "end": "250 queued"}


class FakeSMTPServer:
    """`replies` overrides a step's reply ("452 daily limit reached"); `drop_at`
    closes the connection when that step arrives, without answering."""

    def __init__(self, replies: Optional[Dict[str, str]] = None, drop_at: Optional[str] = None):
        self.replies = {**DEFAULT_REPLIES, **(replies or {})}
        self.drop_at = drop_at
        self.messages: List[str] = []
        self.connections = 0
        server = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                server.connections += 1
                self._say("220 fake ESMTP")
                while True:
                    line = self.rfile.readline().decode("utf-8", "replace").rstrip("\r\n")
                    if not line:
                        return
                    command = line.split(" ", 1)[0].upper()
                    if command == "EHLO":
                        self._say("250-fake\r\n250 AUTH PLAIN")
                    elif command in ("AUTH", "MAIL", "RCPT"):
                        step = {"AUTH": "auth", "MAIL": "mail", "RCPT": "rcpt"}[command]
                        if not self._step(step):
                            return
                    elif command == "DATA":
                        if not self._step("data"):
                            return
                        if not server.replies["data"].startswith("354"):
                            continue
                        body = self._read_body()
                        if server.drop_at == "end":
                            return
                        if self._reply("end") and server.replies["end"].startswith("250"):
                            server.messages.append(body)
                    elif command == "QUIT":
                        self._say("221 bye")
                        return
                    else:
                        self._say("250 ok")

            def _say(self, text):
                self.wfile.write(text.encode() + b"\r\n")

            def _reply(self, step):
                self._say(server.replies[step])
                return True

            def _step(self, step):
                """False when the script drops the connection at this step."""
                if server.drop_at == step:
                    return False
                return self._reply(step)

            def _read_body(self):
                lines = []
                while True:
                    line = self.rfile.readline().decode("utf-8", "replace")
                    if line.rstrip("\r\n") == "." or not line:
                        return "".join(lines)
                    lines.append(line)

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def config(self, **extra) -> dict:
        """An open_smtp config for this server (no TLS, the login only when asked for)."""
        return {"host": "127.0.0.1", "port": self.port, "username": "", "password": "",
                "from_email": "assistant@example.com", "use_ssl": False, **extra}

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
