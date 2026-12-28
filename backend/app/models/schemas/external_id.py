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

from typing import Annotated, Any

from pydantic import BeforeValidator

from app.models.customer import EXTERNAL_ID_MAX_LENGTH


def _external_id(value: Any) -> str:
    """The id as given: text, or a whole number taken as text, since many
    systems number their users. Not trimmed: an id that looked up differently
    from how it was stored would never be found again, so surrounding spaces
    are refused instead. So is a blank one, which would make every such person
    a new anonymous customer."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        raise ValueError("must be a string or an integer")
    if (not value or len(value) > EXTERNAL_ID_MAX_LENGTH or value != value.strip()
            or not value.isprintable()):
        raise ValueError(f"must be 1-{EXTERNAL_ID_MAX_LENGTH} printable characters, "
                         "without spaces at either end")
    return value


# A person's id in the business's own system
ExternalId = Annotated[str, BeforeValidator(_external_id)]
