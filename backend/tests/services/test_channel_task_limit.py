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

import pytest

from app.core.config import settings
from app.services import channel_chat, channel_status, channel_task_limit, slack_events, ticket_email_reply
from app.services.channel_task_limit import channel_task


@pytest.mark.parametrize("task", [
    channel_chat.process_channel_message,
    channel_chat.process_channel_interaction,
    channel_status.process_status_event,
    slack_events.deliver_home_welcome,
    slack_events.handle_assistant_thread_started,
    slack_events.publish_agent_home,
    ticket_email_reply.record_ticket_email_reply,
], ids=lambda task: task.__name__)
def test_every_channel_webhook_task_queues_for_a_place(task):
    # wrapped by channel_task: its runner's code, around the original
    assert task.__code__ is channel_task(lambda: None).__code__
    assert task.__wrapped__.__name__ == task.__name__


@pytest.mark.asyncio
async def test_a_burst_runs_a_few_at_a_time_and_the_rest_wait_their_turn(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CONCURRENT_CHANNEL_TASKS", 2)
    channel_task_limit._slots_per_loop.clear()
    running, finished, go = [], [], asyncio.Event()

    @channel_task
    async def handle(i):
        running.append(i)
        await go.wait()
        finished.append(i)

    tasks = [asyncio.create_task(handle(i)) for i in range(5)]
    await asyncio.sleep(0.05)
    assert running == [0, 1]  # the rest queue, holding nothing

    go.set()
    await asyncio.wait_for(asyncio.gather(*tasks), 5)
    assert sorted(finished) == [0, 1, 2, 3, 4]  # every one still runs


@pytest.mark.asyncio
async def test_a_failing_task_gives_its_place_back(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CONCURRENT_CHANNEL_TASKS", 1)
    channel_task_limit._slots_per_loop.clear()

    @channel_task
    async def fail():
        raise RuntimeError("boom")

    @channel_task
    async def succeed():
        return "ran"

    with pytest.raises(RuntimeError):
        await fail()
    assert await asyncio.wait_for(succeed(), 5) == "ran"
