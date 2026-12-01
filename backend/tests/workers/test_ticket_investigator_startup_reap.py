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

"""
The worker can start before the backend has migrated the schema (seen after an
image upgrade: UndefinedColumn on investigation_runs). The startup reap retries
instead of giving up on the first error, and finishes before the run loop
starts, so it can never fail this process's own live runs.
"""

import asyncio
from unittest.mock import AsyncMock, patch

from sqlalchemy.exc import ProgrammingError

from app.workers import ticket_investigator as worker


def _run(results, attempts=3):
    calls = iter(results)
    with patch.object(worker, "reap_orphaned_runs", side_effect=lambda: next(calls)) as reap, \
         patch.object(worker.asyncio, "sleep", new=AsyncMock()) as sleep:
        asyncio.run(worker.reap_orphaned_runs_on_startup(attempts=attempts, delay=7))
    return reap, sleep


def test_it_retries_until_the_schema_is_ready():
    reap, sleep = _run([False, False, True])

    assert reap.call_count == 3
    assert sleep.await_count == 2
    sleep.assert_awaited_with(7)


def test_a_first_try_success_does_not_wait():
    reap, sleep = _run([True])

    assert reap.call_count == 1
    sleep.assert_not_awaited()


def test_it_gives_up_after_the_last_attempt_without_a_final_wait():
    with patch.object(worker, "logger") as log:
        reap, sleep = _run([False, False, False])

    assert reap.call_count == 3
    assert sleep.await_count == 2
    assert "gave up" in str(log.error.call_args)


def test_a_schema_that_is_not_ready_is_retried():
    error = ProgrammingError("SELECT ...", {}, Exception("column investigation_runs.connector_status does not exist"))
    with patch.object(worker, "SessionLocal", side_effect=error):
        assert worker.reap_orphaned_runs() is False


def test_any_other_error_is_not_retried():
    """Only a missing table or column is worth waiting for; anything else would
    hold the worker back for minutes on every start."""
    with patch.object(worker, "SessionLocal", side_effect=RuntimeError("permission denied")):
        assert worker.reap_orphaned_runs() is True


def test_the_reap_finishes_before_the_run_loops_start():
    order = []

    async def reap():
        order.append("reap")

    async def loop():
        order.append("loop")

    with patch("app.core.socketio.configure_socketio"), \
         patch.object(worker, "load_extensions"), \
         patch.object(worker, "reap_orphaned_runs_on_startup", side_effect=reap), \
         patch.object(worker, "run_ticket_investigator_loop", side_effect=loop), \
         patch.object(worker, "run_ticket_lifecycle_loop", side_effect=loop):
        asyncio.run(worker.main())

    assert order == ["reap", "loop", "loop"]
