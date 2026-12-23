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

A kind of file chat attachments don't take by themselves, added by an installed
extension (rich_media.py): its types, its own size limit, and how its content is
checked. Kept apart from file_upload_service so both sides can import it.
"""

from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping


@dataclass(frozen=True)
class FileKind:
    # Its name among an agent's allowed file types (Agent.allowed_attachment_types)
    category: str
    # How a refusal calls it, before "file"
    label: str
    # Extension, with its dot -> MIME type
    types: Mapping[str, str]
    max_bytes: int
    # Whether the bytes are a file of that MIME type
    matches: Callable[[bytes, str], bool]

    def has(self, content_type: str) -> bool:
        return content_type in self.types.values()

    def for_clients(self) -> Dict[str, Any]:
        """What a composer needs to offer it (schemas/chat.FileKindInfo, and the
        widget's start-up data)."""
        return {"category": self.category, "types": dict(self.types), "max_bytes": self.max_bytes}
