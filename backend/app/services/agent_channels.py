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

"""Where each of an organization's agents answers besides the website chat:
its messaging channels, and Shopify when it serves a connected store."""

from collections import defaultdict
from typing import Dict, List
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.channels import AgentChannelConfig, ChannelAccount
from app.models.shopify.agent_shopify_config import AgentShopifyConfig
from app.models.shopify.shopify_shop import ShopifyShop

# A connected store isn't a ChannelAccount, so it has no ChannelType
SHOPIFY_CHANNEL = "shopify"


def connected_channels(db: Session, organization_id: UUID) -> Dict[UUID, List[str]]:
    """The channels each agent answers on, sorted by name. An agent with none
    is left out. Switched-off accounts and uninstalled stores don't count."""
    messaging = db.execute(
        select(AgentChannelConfig.agent_id, ChannelAccount.channel_type)
        .join(ChannelAccount, ChannelAccount.id == AgentChannelConfig.channel_account_id)
        .where(ChannelAccount.organization_id == organization_id,
               ChannelAccount.is_active, AgentChannelConfig.is_active)
        .distinct()
    )
    stores = db.execute(
        select(AgentShopifyConfig.agent_id)
        .join(ShopifyShop, ShopifyShop.id == AgentShopifyConfig.shop_id)
        .where(ShopifyShop.organization_id == organization_id,
               ShopifyShop.is_installed, AgentShopifyConfig.enabled)
        .distinct()
    )

    by_agent = defaultdict(set)
    for agent_id, channel in messaging:
        by_agent[agent_id].add(channel)
    # Kept as text there, unlike every other agent_id
    for agent_id in stores.scalars():
        by_agent[UUID(agent_id)].add(SHOPIFY_CHANNEL)
    return {agent_id: sorted(channels) for agent_id, channels in by_agent.items()}
