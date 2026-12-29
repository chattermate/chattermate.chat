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

"""Parses OUTBOUND_ALLOWED_DATABASES: the internal databases one named
organization's ticket connector may reach under OUTBOUND_URL_POLICY=public_only.

Each entry names the organization, host and port, so allowing the deployment's
own database to its own organization opens it to nobody else.
"""

from typing import FrozenSet, NamedTuple
from urllib.parse import urlsplit
from uuid import UUID


class AllowedDatabase(NamedTuple):
    organization_id: UUID
    host: str
    port: int


def normalize_host(host: str) -> str:
    return host.strip().lower().rstrip(".")


def _parse_entry(entry: str) -> AllowedDatabase:
    try:
        parts = urlsplit(f"//{entry}")
        if parts.path or parts.query or parts.fragment or not parts.hostname or not parts.port:
            raise ValueError("incomplete")
        return AllowedDatabase(UUID(parts.username or ""), normalize_host(parts.hostname), parts.port)
    except ValueError as e:
        raise ValueError(
            f"OUTBOUND_ALLOWED_DATABASES entry {entry!r} must look like "
            "<organization id>@<host>:<port>"
        ) from e


def parse_allowed_databases(value: str) -> FrozenSet[AllowedDatabase]:
    """The comma-separated setting as a set. Raises ValueError on an entry
    that isn't complete, rather than leave it to silently match nothing."""
    return frozenset(_parse_entry(entry.strip()) for entry in value.split(",") if entry.strip())
