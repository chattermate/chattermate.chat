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

Keeps the values in a request's address out of the server's request lines. An
address can carry a webhook's token, a sign-in code, an email or a search, so
only the names are written: /people?search=[hidden].
"""

import logging
import re

from app.utils.secret_redaction import HIDDEN

# uvicorn's loggers: HTTP requests, and WebSocket connections
_REQUEST_LOGGERS = ("uvicorn.access", "uvicorn.error")
_QUERY_VALUE = re.compile(r"=[^&]+")


def _without_values(arg):
    """A log argument, with its query values hidden when it is an address."""
    if not isinstance(arg, str) or not arg.startswith("/"):
        return arg
    path, mark, query = arg.partition("?")
    return f"{path}{mark}{_QUERY_VALUE.sub(f'={HIDDEN}', query)}"


def hide_query_values(record: logging.LogRecord) -> bool:
    """A logging filter: rewrites the line, never drops it."""
    if isinstance(record.args, tuple):
        record.args = tuple(map(_without_values, record.args))
    return True


def install_request_log_filter() -> None:
    for name in _REQUEST_LOGGERS:
        logging.getLogger(name).addFilter(hide_query_values)
