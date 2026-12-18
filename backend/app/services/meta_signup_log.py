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

Why a one-click Meta signup didn't connect, for the operator: each failure is
logged with its workspace, channel, way in and the reason the person was
shown (never a token or code), and raised as an ops alert, so a customer stuck
in signup shows up without anyone having to ask.
"""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import HTTPException

from app.core.logger import get_logger
from app.services.ops_alert import alert_ops

logger = get_logger(__name__)

ALERT_KIND = "meta_signup_failed"
# A status that isn't a customer's dead end: they choose a number (409 NumberChoice)
CHOOSING = 409


async def signup_failed(organization_id: object, channel: str, path: str, reason: str) -> None:
    detail = f"Meta signup failed: org={organization_id} channel={channel} path={path} reason={reason}"
    await alert_ops(ALERT_KIND, detail)


@asynccontextmanager
async def logged(organization_id: object, channel: str, path: str) -> AsyncIterator[None]:
    """Log and alert on the signup's failure (an HTTPException with the person's reason), then let it through."""
    try:
        yield
    except HTTPException as e:
        if e.status_code != CHOOSING:
            await signup_failed(organization_id, channel, path, str(e.detail))
        raise
