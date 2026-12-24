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

Prompt text an installed extension adds to one widget reply, from what it
knows about this moment of the conversation (what the visitor is showing, for
example). The extension registers a provider from its hooks module
(app.channels.app_hooks.load_extensions); the widget asks the providers just
before the model call, with no database connection held. Without one, a reply
gets nothing extra.

Nothing here may break a reply: a provider that fails or runs past its time is
logged and skipped.
"""

import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable, List, Optional, Tuple

from app.channels.app_hooks import load_extensions
from app.core.logger import get_logger

logger = get_logger(__name__)

# The longest a provider may hold up a reply. A provider that needs a model of
# its own sets its own, shorter limit; this only stops one that hangs.
PROVIDER_TIMEOUT_SECONDS = 90.0


@dataclass(frozen=True)
class TurnInput:
    session_id: str
    org_id: str
    agent_id: str
    customer_id: str
    # The visitor's message this reply answers (sanitised, secrets redacted), or for a
    # turn the page asked for, the model's input naming its events (host_events.py)
    message: str
    # The app events a turn without a visitor message answers, by name
    app_events: Tuple[str, ...] = ()


TurnContextProvider = Callable[[TurnInput], Awaitable[Optional[str]]]

_providers: List[TurnContextProvider] = []


def register(provider: TurnContextProvider) -> None:
    if provider not in _providers:
        _providers.append(provider)


def reset() -> None:
    """Forget every registration (tests)."""
    _providers.clear()


async def _ask(provider: TurnContextProvider, turn: TurnInput) -> Optional[str]:
    try:
        text = await asyncio.wait_for(provider(turn), timeout=PROVIDER_TIMEOUT_SECONDS)
    except Exception as e:
        logger.error(f"Turn context provider {getattr(provider, '__name__', provider)} failed: {e!r}")
        return None
    return text if isinstance(text, str) and text.strip() else None


async def collect(turn: TurnInput) -> Optional[str]:
    """Every provider's text for this reply, joined, or None."""
    load_extensions()
    if not _providers:
        return None
    found = await asyncio.gather(*(_ask(provider, turn) for provider in list(_providers)))
    text = "\n\n".join(part for part in found if part)
    return text or None


def with_turn_context(agent_kwargs: dict, text: Optional[str]) -> dict:
    """The agent's arguments with this reply's extra text added last (it changes
    every turn, so the cached prompt prefix before it holds)."""
    if not text:
        return agent_kwargs
    extra = agent_kwargs.get('extra_context')
    return {**agent_kwargs, 'extra_context': f"{extra}\n\n{text}" if extra else text}
