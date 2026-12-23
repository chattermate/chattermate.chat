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

Ask AI over the help center: the same checks for the public site's visitors and
for the team reading it in the dashboard.
"""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.error_handlers import ClientSafeHTTPException
from app.database import release_connection
from app.models.help_center import HelpCenterSettings
from app.repositories.ai_config import AIConfigRepository
from app.services.ai_access import plan_allows_ai
from app.services.help_center_public import answer_question, ask_available
from app.services.public_rate_limit import allow_request

ASK_LIMIT_PER_MINUTE = 10
ASK_LIMIT_PER_DAY = 100
ASK_AI_PAUSED = "AI answers are paused right now. Please contact the team, or browse the articles here."


async def ask_help_center(db: Session, row: HelpCenterSettings, question: str, asker: str) -> str:
    """The answer to `question`, or an HTTP error. `asker` keys the rate limit:
    the visitor's IP on the public site, the user on the dashboard."""
    if not ask_available(row):
        raise HTTPException(status_code=404, detail="AI answers are not enabled")
    if not allow_request(f"ask:{asker}:1m", ASK_LIMIT_PER_MINUTE, 60) or not allow_request(
        f"ask:{asker}:1d", ASK_LIMIT_PER_DAY, 86400
    ):
        raise HTTPException(status_code=429, detail="Too many questions — please try again later.")
    organization_id, agent_id = row.organization_id, row.agent_id
    ai_config = AIConfigRepository(db).get_active_config(organization_id)
    if ai_config and not plan_allows_ai(db, organization_id, ai_config.model_type):
        return ASK_AI_PAUSED
    # answer_question manages its own short sessions around the slow LLM call;
    # this request's session lets its connection go first, or it would hold one
    # for the whole wait for a slot and the answer
    release_connection(db)
    answer = await answer_question(organization_id, agent_id, question)
    if not answer:
        raise ClientSafeHTTPException(status_code=503, detail="Could not answer right now — please try again.")
    return answer
