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

import asyncio
import functools
import weakref

from app.core.config import settings


class _Places:
    """One event loop's places: a semaphore belongs to the loop that first
    waits on it. Each key's share lives only while someone holds or waits for it."""

    def __init__(self, places: int) -> None:
        self.all = asyncio.Semaphore(places)
        self.share = max(1, places // 2)
        self._per_key: "weakref.WeakValueDictionary[str, asyncio.Semaphore]" = weakref.WeakValueDictionary()

    def for_key(self, key: str) -> asyncio.Semaphore:
        limit = self._per_key.get(key)
        if limit is None:
            limit = self._per_key[key] = asyncio.Semaphore(self.share)
        return limit


_places_per_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Places]" = weakref.WeakKeyDictionary()


def _places() -> _Places:
    loop = asyncio.get_running_loop()
    places = _places_per_loop.get(loop)
    if places is None:
        places = _places_per_loop[loop] = _Places(max(1, settings.MAX_CONCURRENT_CHANNEL_TASKS))
    return places


def channel_task(func):
    """Run a channel webhook's background task once one of the
    MAX_CONCURRENT_CHANNEL_TASKS places is free. A burst of webhooks starts a
    task each, all at once, and each reads and writes as it goes: with no cap
    they used up the connection pool and the rest were refused, so those
    customers never heard back. Waiting here holds nothing.

    The task's first argument (its channel account, or org) may hold at most
    half the places, so one account whose AI provider hangs can't keep every
    other business's messages waiting."""
    @functools.wraps(func)
    async def run(*args, **kwargs):
        places = _places()
        async with places.for_key(str(args[0]) if args else ""):
            async with places.all:
                return await func(*args, **kwargs)
    return run
