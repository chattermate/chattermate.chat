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

Where each lead-capture field goes in the agent's reply.

Email, name, company and phone each have their own response field. Every other
field an agent is set to collect ("Team size", "Preferred demo time") goes in
lead_extra as {key, value}. Told only to "collect" those, models made up fields
of their own (lead_preferred_demo_time): Groq rejects a json-tool call with
unknown fields, and on other providers the values were silently dropped.
"""

from typing import Any, Dict, Iterable, List, Optional

# Config field key -> the ChatResponse field the agent reports it in
STANDARD_LEAD_SLOTS = {
    'email': 'lead_email',
    'name': 'lead_name',
    'company': 'lead_company',
    'phone': 'lead_phone',
}

LEAD_EXTRA_INSTRUCTION = (
    " Report every other detail in lead_extra, one item per detail, using the key shown in "
    "[key: ...] next to it, e.g. {\"key\": \"team_size\", \"value\": \"about 40 people\"}. "
    "Never add response fields of your own for them (such as lead_team_size). When a detail "
    "lists options, its value must be one of them, copied exactly: map the visitor's answer to "
    "the option it falls in (\"about 30 people\" -> \"11-50\"), never their own words."
)


def is_custom_field(field: Dict[str, Any]) -> bool:
    """A configured field with no response field of its own."""
    return field.get('key') not in STANDARD_LEAD_SLOTS


def describe_lead_field(field: Dict[str, Any]) -> Optional[str]:
    """How the prompt names a configured field, or None when it isn't collected.

    A custom field carries its key, so the agent can report it in lead_extra.
    """
    if not field.get('enabled', True):
        return None
    key = field.get('key')
    label = field.get('label') or key
    if not label:
        return None
    options = field_options(field)
    if options:
        label = f"{label} (exactly one of: {' | '.join(options)})"
    if key and is_custom_field(field):
        label = f"{label} [key: {key}]"
    return label


def field_options(field: Dict[str, Any]) -> List[str]:
    """The values a field allows; empty when it takes free text."""
    return [str(o).strip() for o in (field.get('options') or []) if str(o).strip()]


def fit_to_options(fields: Iterable[Dict[str, Any]], values: Dict[str, Any]) -> Dict[str, Any]:
    """Keep a value for a field with options only when it is one of them.

    Matching ignores case and surrounding spaces and stores the option as
    configured, so "11-50 " becomes "11-50". A value that is none of the options
    ("about 30 people") is dropped: those fields feed CRM picklists and filters.
    """
    allowed = {field.get('key'): field_options(field) for field in fields if field.get('key')}
    fitted = {}
    for key, value in values.items():
        options = allowed.get(key)
        if not options:
            fitted[key] = value
            continue
        wanted = str(value).strip().casefold()
        match = next((o for o in options if o.casefold() == wanted), None)
        if match is not None:
            fitted[key] = match
    return fitted


def has_custom_fields(fields: Iterable[Dict[str, Any]]) -> bool:
    return any(field.get('key') and is_custom_field(field) and describe_lead_field(field)
               for field in fields)


def lead_extra_values(response) -> Dict[str, str]:
    """The custom-field values a reply reported, by key."""
    values = {}
    for item in getattr(response, 'lead_extra', None) or []:
        key = getattr(item, 'key', None)
        value = getattr(item, 'value', None)
        if key and value:
            values[key] = value
    return values
