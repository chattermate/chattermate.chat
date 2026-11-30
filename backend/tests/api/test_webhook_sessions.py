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

A webhook's background tasks open their own session_off_loop(). FastAPI runs
them before it tears down a request-scoped dependency, so a webhook route that
kept its session would hold a slot while its own task waited for another: a
burst of webhooks then takes every slot that way and the backend freezes.
"""

import asyncio
import importlib

import httpx
import pytest

import app.main  # noqa: F401 — registers the routers on the app
from app import database
from app.core.application import app
from app.database import close_session, get_db, session_off_loop
from app.repositories.channels import ChannelAccountRepository
from tests.session_db import session_slots_taken

WEBHOOK_MODULES = ["telegram", "slack", "email", "sms", "line", "meta"]


def _routes_with_background_tasks():
    for name in WEBHOOK_MODULES:
        for route in importlib.import_module(f"app.api.webhooks.{name}").router.routes:
            if route.dependant.background_tasks_param_name:
                yield name, route


@pytest.mark.parametrize("name,route", list(_routes_with_background_tasks()),
                         ids=lambda value: value if isinstance(value, str) else ",".join(sorted(value.methods)))
def test_a_webhook_lets_its_session_go_before_its_background_tasks_run(name, route):
    db_dependencies = [d for d in route.dependant.dependencies if d.call is get_db]

    assert db_dependencies, f"{name} {route.path} queues background tasks without a session; update this test"
    assert all(d.scope == "function" for d in db_dependencies), (
        f"{name} {route.path} must use webhook_db, not Depends(get_db)")


@pytest.fixture
def telegram_account(db, test_organization):
    return ChannelAccountRepository(db).create_account(
        organization_id=test_organization.id,
        channel_type="telegram",
        external_account_id="777",
        credentials={"bot_token": "777:token"},
        display_name="@burstbot",
    )


UPDATE = {
    "update_id": 1,
    "message": {
        "message_id": 42,
        "from": {"id": 111, "is_bot": False, "first_name": "Ada"},
        "chat": {"id": 222, "type": "private"},
        "date": 1720000000,
        "text": "hello",
    },
}


@pytest.mark.asyncio
async def test_a_webhook_taking_the_last_slot_still_lets_its_task_get_one(telegram_account, monkeypatch):
    task_got_a_session = asyncio.Event()

    async def process_channel_message(account_id, inbound):
        # what the real task does first: open its own off-loop session
        db = await session_off_loop()
        try:
            task_got_a_session.set()
        finally:
            close_session(db)
    monkeypatch.setattr("app.api.webhooks.telegram.process_channel_message", process_channel_message)

    # Every other slot is held by in-flight requests: the webhook takes the last
    async with session_slots_taken(database.OFF_LOOP_SESSIONS - 1):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await asyncio.wait_for(client.post(
                f"/api/v1/webhooks/telegram/{telegram_account.id}", json=UPDATE,
                headers={"X-Telegram-Bot-Api-Secret-Token": telegram_account.webhook_secret}), 5)

    assert response.status_code == 200
    assert task_got_a_session.is_set()
