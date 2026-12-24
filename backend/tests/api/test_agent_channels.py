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

from uuid import UUID, uuid4

import pytest

from app.models.agent import Agent, AgentType
from app.models.channels import AgentChannelConfig, ChannelAccount
from app.models.organization import Organization
from app.models.shopify.agent_shopify_config import AgentShopifyConfig
from app.models.shopify.shopify_shop import ShopifyShop
# The agent API's own test app and fixtures
from tests.api.test_agent import client, test_permissions, test_role, test_user  # noqa: F401

CHANNELS_URL = "/api/agents/channels"


@pytest.fixture
def add_agent(db, test_user):
    def add(organization_id: UUID = None) -> Agent:
        agent = Agent(name=f"agent-{uuid4()}", agent_type=AgentType.CUSTOMER_SUPPORT, instructions=["Help"],
                      organization_id=organization_id or test_user.organization_id)
        db.add(agent)
        db.commit()
        return agent
    return add


def _connect(db, agent: Agent, channel: str, account_on: bool = True, config_on: bool = True) -> None:
    account = ChannelAccount(id=uuid4(), organization_id=agent.organization_id, channel_type=channel,
                             external_account_id=str(uuid4()), encrypted_credentials="x",
                             webhook_secret="x", is_active=account_on)
    db.add(account)
    db.flush()
    db.add(AgentChannelConfig(agent_id=agent.id, channel_account_id=account.id, is_active=config_on))
    db.commit()


def _serve_store(db, agent: Agent, installed: bool = True, enabled: bool = True) -> None:
    shop = ShopifyShop(shop_domain=f"{uuid4()}.myshopify.com", is_installed=installed,
                       organization_id=agent.organization_id)
    db.add(shop)
    db.flush()
    db.add(AgentShopifyConfig(id=str(uuid4()), agent_id=str(agent.id), shop_id=shop.id, enabled=enabled))
    db.commit()


def _channels(client) -> dict:
    response = client.get(CHANNELS_URL)
    assert response.status_code == 200, response.text
    return response.json()


def test_each_agent_gets_its_own_channels_once_and_sorted(client, db, add_agent):
    store_agent, bare = add_agent(), add_agent()
    for channel in ("whatsapp", "instagram", "whatsapp"):
        _connect(db, store_agent, channel)
    _serve_store(db, store_agent)

    assert _channels(client) == {str(store_agent.id): ["instagram", "shopify", "whatsapp"]}
    assert str(bare.id) not in _channels(client)


@pytest.mark.parametrize("switched_off", [{"account_on": False}, {"config_on": False}])
def test_a_switched_off_channel_is_not_connected(client, db, add_agent, switched_off):
    _connect(db, add_agent(), "telegram", **switched_off)
    assert _channels(client) == {}


@pytest.mark.parametrize("not_serving", [{"installed": False}, {"enabled": False}])
def test_a_store_it_does_not_serve_is_not_connected(client, db, add_agent, not_serving):
    _serve_store(db, add_agent(), **not_serving)
    assert _channels(client) == {}


def test_another_organizations_agents_are_left_out(client, db, add_agent):
    other = Organization(id=uuid4(), name="Other", domain="other.example", timezone="UTC")
    db.add(other)
    db.commit()
    theirs = add_agent(other.id)
    _connect(db, theirs, "whatsapp")
    _serve_store(db, theirs)

    assert _channels(client) == {}
