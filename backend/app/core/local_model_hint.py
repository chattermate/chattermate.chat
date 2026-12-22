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

# A local OpenAI-compatible server (Ollama, llama.cpp, LM Studio) needs
# JSON_TOOL_OUTPUT_PROVIDERS=OPENAI_COMPATIBLE. Without it the model never
# searches the knowledge base and answers from its own head, with no error
# anywhere, so say so in the log. Hosted gateways (OpenRouter and the like)
# work either way, which is why this looks at where the base URL points.

import ipaddress
from typing import Optional
from urllib.parse import urlparse

from app.core.logger import get_logger
from app.core.model_catalog import structured_output_via_tool

logger = get_logger(__name__)

OPENAI_COMPATIBLE = "OPENAI_COMPATIBLE"
# Names that only resolve on the machine or the Docker network
_LOCAL_HOSTNAMES = {"localhost", "host.docker.internal", "gateway.docker.internal"}
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")

LOCAL_MODEL_HINT = (
    "The AI model is an OpenAI-compatible server on a local or private address ({base_url}). "
    "Set JSON_TOOL_OUTPUT_PROVIDERS=OPENAI_COMPATIBLE in the backend .env and restart, or "
    "local models (Ollama, llama.cpp, LM Studio) won't search the knowledge base and will "
    "answer without it."
)

_warned: set = set()


def is_local_address(base_url: Optional[str]) -> bool:
    """A loopback, private or link-local address, a Docker-only name, or a
    single-label host (a compose service such as `ollama`)."""
    host = (urlparse(base_url or "").hostname or "").lower()
    if not host:
        return False
    if host in _LOCAL_HOSTNAMES or host.endswith(_LOCAL_SUFFIXES) or "." not in host:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def local_model_hint(model_type: Optional[str], base_url: Optional[str]) -> Optional[str]:
    """The hint for this AI config, or None when it doesn't apply."""
    if (model_type or "").upper() != OPENAI_COMPATIBLE or structured_output_via_tool(OPENAI_COMPATIBLE):
        return None
    if not is_local_address(base_url):
        return None
    return LOCAL_MODEL_HINT.format(base_url=base_url)


def warn_if_local_model_needs_json_tool(model_type: Optional[str], base_url: Optional[str]) -> None:
    """Log the hint once per base URL for the life of the process."""
    hint = local_model_hint(model_type, base_url)
    if hint and base_url not in _warned:
        _warned.add(base_url)
        logger.warning(hint)
