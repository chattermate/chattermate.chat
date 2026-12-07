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
"""

# Postgres text can't hold a NUL character. A path or query parameter carrying
# one (%00) reaches the database as an id or a filter and fails the query,
# which comes back as a 500. No real client sends one, so it is refused up front.

from urllib.parse import unquote_to_bytes

from fastapi import FastAPI
from starlette.responses import JSONResponse

NUL_IN_URL = "The URL contains a NUL character"


def query_has_nul(query_string: bytes) -> bool:
    """Whether the raw query string, once percent-decoded, holds a NUL byte."""
    return b"\x00" in unquote_to_bytes(query_string)


def url_has_nul(scope) -> bool:
    """Whether the request's decoded path or query string holds a NUL byte."""
    return "\x00" in scope.get("path", "") or query_has_nul(scope.get("query_string", b""))


class RejectNulUrlMiddleware:
    """Answers 400 for any request whose decoded path or query holds a NUL byte.

    Pure ASGI, like NoIndexHeaderMiddleware: it never touches the body, so
    streaming responses pass through untouched.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and url_has_nul(scope):
            response = JSONResponse({"detail": NUL_IN_URL}, status_code=400)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def install_request_guards(app: FastAPI) -> None:
    """Register the request checks that run before any route."""
    app.add_middleware(RejectNulUrlMiddleware)
