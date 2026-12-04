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

import json
import re
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from jsonschema import SchemaError
from jsonschema.validators import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
# Reuse the ORM enum so the API contract can never drift from the DB.
from app.models.agent_action import ActionConfirmPolicy
from app.utils.text_template import LEFTOVER_BRACES, TEMPLATE_VARIABLE

# Same shape the model sees as a tool name, so no translation is needed.
ACTION_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
EMPTY_PARAMETERS: Dict[str, Any] = {"type": "object", "properties": {}}
# Where a Markdown link points: "[text](url" inline, "[ref]: url" as a reference.
# A reference may sit in a quote or list item ("> [1]: url", "- [1]: url").
LINK_TARGET_PATTERN = re.compile(r"\]\(\s*<?([^\s)>]*)|^(?:[\s>*+-]|\d+[.)])*\[[^\]]+\]:\s*<?(\S*?)>?(?:\s|$)", re.MULTILINE)
SAFE_LINK_PATTERN = re.compile(r"^https?://", re.IGNORECASE)
# A tag or comment; "a < b" and the "<https://...>" autolink are not.
HTML_TAG_PATTERN = re.compile(r"<(?!https?://)[a-zA-Z!/?]", re.IGNORECASE)
# Stands in for each {{ctx.x}} while a confirm text is saved. The page's real
# value is checked when the card is sent (app/services/confirm_text.py).
CONTEXT_VALUE_STAND_IN = "https://context.example"


def validate_parameters_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Reject anything that is not a small, valid JSON Schema for an object.

    The model receives this schema as a tool definition, and the widget and the
    server both check arguments against it, so it must be well formed.
    """
    if len(json.dumps(schema)) > settings.ACTION_SCHEMA_MAX_BYTES:
        raise ValueError(f"Argument schema is larger than {settings.ACTION_SCHEMA_MAX_BYTES} bytes")
    if schema.get("type") != "object":
        raise ValueError('Argument schema must have "type": "object"')
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"Argument schema is not valid JSON Schema: {exc.message}") from exc
    return schema


def _length_problem(text: str) -> Optional[str]:
    if len(text) > settings.ACTION_CONFIRM_TEXT_MAX_CHARS:
        return f"Confirm text must be at most {settings.ACTION_CONFIRM_TEXT_MAX_CHARS} characters"
    return None


def _markdown_problem(text: str) -> Optional[str]:
    """Why the text isn't plain Markdown with http(s) links only, or None."""
    if HTML_TAG_PATTERN.search(text):
        return "Confirm text can't contain HTML; use Markdown links like [terms](https://example.com/terms)"
    for match in LINK_TARGET_PATTERN.finditer(text):
        target = match.group(1) if match.group(1) is not None else match.group(2)
        if not SAFE_LINK_PATTERN.match(target or ""):
            return "Links in the confirm text must start with http:// or https://"
    return None


def confirm_text_problem(text: str) -> Optional[str]:
    """Why a confirm card's text can't be shown, or None: the usual checks."""
    return _length_problem(text) or _markdown_problem(text)


def validate_confirm_text(text: Optional[str]) -> Optional[str]:
    """The confirm card's text: plain Markdown, short, links to http(s) only.
    It may use the page's context as {{ctx.name}}, e.g. a per-country terms
    link. The widget sanitises it again; this keeps a bad value from being saved."""
    if text is None:
        return None
    text = text.strip()
    if not text:
        return None
    if any(source != "ctx" for source, _ in TEMPLATE_VARIABLE.findall(text)):
        raise ValueError("Confirm text can only use values from the page context, like {{ctx.terms_url}}")
    if LEFTOVER_BRACES.search(TEMPLATE_VARIABLE.sub("", text)):
        raise ValueError("Write page context values as {{ctx.name}}: lowercase letters, digits and underscores")
    # The length counts the text as written; the page's values are checked when sent
    problem = _length_problem(text) or _markdown_problem(TEMPLATE_VARIABLE.sub(CONTEXT_VALUE_STAND_IN, text))
    if problem:
        raise ValueError(problem)
    return text


class AgentActionFields(BaseModel):
    name: str
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=1000)
    parameters: Dict[str, Any] = Field(default_factory=lambda: dict(EMPTY_PARAMETERS))
    confirm: ActionConfirmPolicy = ActionConfirmPolicy.NEVER
    # Shown on the confirm card above its buttons (Markdown links allowed).
    confirm_text: Optional[str] = None
    timeout_s: int = Field(default_factory=lambda: settings.ACTION_TIMEOUT_DEFAULT_S, ge=1)
    sensitive_form: bool = False
    enabled: bool = True


class AgentActionWrite(AgentActionFields):
    """Validation for what an admin submits. Responses skip it, so lowering a
    limit in settings never breaks reading rows saved under the old one."""

    @field_validator("name")
    @classmethod
    def _valid_name(cls, value: str) -> str:
        if not ACTION_NAME_PATTERN.match(value):
            raise ValueError("Use lowercase letters, digits and underscores, starting with a letter (max 64)")
        return value

    @field_validator("label", "description")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Must not be blank")
        return value

    @field_validator("parameters")
    @classmethod
    def _valid_parameters(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        return validate_parameters_schema(value)

    @field_validator("confirm_text")
    @classmethod
    def _valid_confirm_text(cls, value: Optional[str]) -> Optional[str]:
        return validate_confirm_text(value)

    @field_validator("timeout_s")
    @classmethod
    def _timeout_cap(cls, value: int) -> int:
        if value > settings.ACTION_TIMEOUT_MAX_S:
            raise ValueError(f"Timeout must be at most {settings.ACTION_TIMEOUT_MAX_S} seconds")
        return value


class AgentActionCreate(AgentActionWrite):
    pass


class AgentActionUpdate(AgentActionWrite):
    """Full replace: the edit form always sends every field."""
    pass


class AgentActionResponse(AgentActionFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: UUID
    last_registered_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AgentActionModelView(BaseModel):
    """Exactly what the model is told about the action."""
    name: str
    description: str
    parameters: Dict[str, Any]
