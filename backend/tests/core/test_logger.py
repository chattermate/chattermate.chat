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

App loggers follow LOG_LEVEL, and an org's AI key never reaches the logs.
"""

import logging
import uuid
from unittest.mock import MagicMock

import pytest

from app.core import logger as app_logger
from app.services import workflow_execution
from app.services.workflow_execution import WorkflowExecutionService


def _fresh_logger(monkeypatch, level):
    if level is None:
        monkeypatch.delenv("LOG_LEVEL", raising=False)
    else:
        monkeypatch.setenv("LOG_LEVEL", level)
    return app_logger.get_logger(f"test.logger.{uuid.uuid4()}")


@pytest.mark.parametrize("value, expected", [
    ("info", logging.INFO),
    ("DEBUG", logging.DEBUG),
    (" warning ", logging.WARNING),
    ("error", logging.ERROR),
])
def test_logger_follows_log_level(monkeypatch, value, expected):
    assert _fresh_logger(monkeypatch, value).level == expected


@pytest.mark.parametrize("value", [None, "", "loud"])
def test_logger_defaults_to_info(monkeypatch, value):
    assert _fresh_logger(monkeypatch, value).level == logging.INFO


@pytest.mark.asyncio
async def test_form_submission_never_logs_the_api_key(monkeypatch, caplog):
    secret = "sk-test-do-not-log-123"
    monkeypatch.setattr(workflow_execution.logger, "level", logging.DEBUG)
    service = WorkflowExecutionService(db=MagicMock())
    service.session_repo = MagicMock()
    service.session_repo.get_session.return_value = None

    with caplog.at_level(logging.DEBUG):
        result = await service.submit_form(
            session_id="s1", form_data={"email": "a@b.c"}, workflow_id=uuid.uuid4(),
            api_key=secret,
        )

    assert result.success is False
    assert caplog.records, "the debug lines should still be captured"
    assert secret not in caplog.text
