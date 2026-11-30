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

# One per event loop: a semaphore belongs to the loop that first waits on it
_slots_per_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def _slots() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    slots = _slots_per_loop.get(loop)
    if slots is None:
        slots = _slots_per_loop[loop] = asyncio.Semaphore(max(1, settings.MAX_CONCURRENT_CHANNEL_TASKS))
    return slots


def channel_task(func):
    """Run a channel webhook's background task once one of the
    MAX_CONCURRENT_CHANNEL_TASKS places is free. A burst of webhooks starts a
    task each, all at once, and each reads and writes as it goes: with no cap
    they used up the connection pool and the rest were refused, so those
    customers never heard back. Waiting here holds nothing."""
    @functools.wraps(func)
    async def run(*args, **kwargs):
        async with _slots():
            return await func(*args, **kwargs)
    return run
