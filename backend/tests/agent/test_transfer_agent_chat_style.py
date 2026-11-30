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
Handoff lines are chat messages. Local models (qwen2.5:7b on Ollama) wrapped
every one in a ```markdown fence and wrote it as a letter ("Dear Sam, ...
Best regards") while the agent ran with markdown=True.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.agents.transfer_agent import CHAT_MESSAGE_STYLE, TransferResponseAgent


def _agent():
    with patch('app.agents.transfer_agent.create_model', return_value=MagicMock()), \
         patch('app.agents.transfer_agent.Agent') as agent_cls:
        agent = TransferResponseAgent(api_key="k", model_name="qwen2.5:7b", model_type="OPENAI_COMPATIBLE")
    return agent, agent_cls.call_args.kwargs


def _reply(agent, text):
    agent.agent.arun = AsyncMock(return_value=SimpleNamespace(content=text))
    return asyncio.run(agent.get_transfer_response(
        chat_history=[SimpleNamespace(message_type="user", message="My frame is cracked")],
        business_hours={}, available_agents=1, is_business_hours=True))


def test_the_agent_runs_without_markdown_and_with_the_chat_style_rule():
    _, kwargs = _agent()

    assert kwargs["markdown"] is False
    assert CHAT_MESSAGE_STYLE in kwargs["instructions"]


def test_a_fenced_handoff_line_reaches_the_visitor_unwrapped():
    agent, _ = _agent()

    reply = _reply(agent, "```markdown\nI'll connect you with our team now.\n```")

    assert reply["message"] == "I'll connect you with our team now."
    assert reply["transfer_to_human"] is True


def test_a_plain_handoff_line_is_unchanged():
    agent, _ = _agent()

    assert _reply(agent, "Let me connect you with someone.")["message"] == "Let me connect you with someone."
