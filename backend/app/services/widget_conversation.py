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
Opening a conversation for a widget visitor: when the widget connects, and when
something the visitor sends over HTTP needs one.
"""

import uuid
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.agent_shopify_config_repository import AgentShopifyConfigRepository
from app.repositories.session_to_agent import SessionToAgentRepository
from app.services import conversation_token


def start_conversation(db: Session, agent_id: UUID | str, customer_id: UUID | str,
                       organization_id: UUID | str, scope: str) -> str:
    """Open a new widget conversation and return its id. The channel is stamped
    now, the way the messaging channels do: an agent wired to a Shopify store is
    serving that storefront, and the inbox labels the conversation accordingly.
    Still a widget surface — see WIDGET_CHANNELS."""
    session_id = str(uuid.uuid4())
    shopify_config = AgentShopifyConfigRepository(db).get_agent_shopify_config(str(agent_id))
    SessionToAgentRepository(db).create_session(
        session_id=session_id,
        agent_id=agent_id,
        customer_id=customer_id,
        organization_id=organization_id,
        channel='shopify' if shopify_config and shopify_config.enabled else 'web',
        conversation_key=conversation_token.session_key_for_scope(scope)
    )
    return session_id
