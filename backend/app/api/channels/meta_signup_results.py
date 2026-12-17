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

Where Meta's login popup leaves its result for a page that can't hear it in
the browser (see services/meta_signup_relay). No sign-in: the callback page
calls it from Meta's window, which has none.
"""

import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field, ValidationError

from app.core.config import is_throwaway_environment
from app.services import meta_signup_relay
from app.services.public_rate_limit import allow_request
from app.utils.client_ip import forwarded_client_ip, is_loopback

router = APIRouter()

# A person signs in a few times at most; more is someone guessing
DELIVERIES_PER_MINUTE = 20


def _over_limit(request: Request) -> bool:
    ip = forwarded_client_ip(request)
    # A test run signs in from this machine many times a minute (as the enterprise limiter allows)
    if is_throwaway_environment() and is_loopback(ip):
        return False
    return not allow_request(f"meta_signup_result:{ip}", DELIVERIES_PER_MINUTE, 60)


class SignupResultIn(BaseModel):
    code: Optional[str] = Field(None, max_length=meta_signup_relay.MAX_CODE_LENGTH)
    error: Optional[str] = Field(None, max_length=meta_signup_relay.MAX_ERROR_LENGTH)


class SignupResultOut(BaseModel):
    # Where the login's page wants people sent back, when it said
    back: Optional[str] = None


@router.post("/signup-results/{state}", response_model=SignupResultOut)
async def deliver_signup_result(
    request: Request,
    state: str = Path(..., pattern=meta_signup_relay.STATE_PATTERN),
):
    """Keep a login's result for the page that started it.

    A POST with JSON sent as text/plain needs no CORS preflight, so the
    callback page can send it with keepalive and close at once."""
    if _over_limit(request):
        raise HTTPException(status_code=429, detail="Too many requests")
    try:
        result = SignupResultIn.model_validate(json.loads(await request.body() or b"{}"))
    except (ValueError, ValidationError):
        raise HTTPException(status_code=400, detail="Not a login result")
    if not result.code and not result.error:
        raise HTTPException(status_code=400, detail="Not a login result")
    return SignupResultOut(back=meta_signup_relay.deliver(state, result.code, result.error))
