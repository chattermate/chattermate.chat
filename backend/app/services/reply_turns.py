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

Which widget conversations have an AI reply being written right now, on this
worker. A reply the page asked for (host_events.py) waits for any other to
finish, so two replies never cross.
"""

import asyncio
import time
from collections import Counter
from contextlib import contextmanager
from typing import Iterator

_writing: Counter = Counter()


@contextmanager
def writing_reply(session_id: str) -> Iterator[None]:
    """Mark the conversation as having a reply under way for the block's length."""
    key = str(session_id)
    _writing[key] += 1
    try:
        yield
    finally:
        _writing[key] -= 1
        if _writing[key] <= 0:
            del _writing[key]


def reply_under_way(session_id: str) -> bool:
    return _writing.get(str(session_id), 0) > 0


# How often a turn waiting for another looks again
_RECHECK_S = 0.2


async def wait_for_reply(session_id: str, timeout_s: float) -> None:
    """Wait (at most timeout_s) for the reply under way to finish, so the next
    turn doesn't cross it. Past the limit the caller goes ahead anyway: a reply
    that never ends must not lock the visitor out."""
    deadline = time.monotonic() + timeout_s
    while reply_under_way(session_id) and time.monotonic() < deadline:
        await asyncio.sleep(_RECHECK_S)
