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

What an error can say in a log without quoting what a person or the AI wrote.
"""

import traceback

from pydantic import ValidationError

from app.utils.secret_redaction import HIDDEN

# Groq repeats the reply it rejected in this last field of its error
_REJECTED_REPLY_FIELD = "failed_generation"


def error_outline(error: Exception) -> str:
    """The kind of error, and for a validation error which fields failed and why.

    str(ValidationError) quotes the rejected values, and other parsing errors may
    too, so log this wherever the input was a chat message or an AI reply.
    """
    kind = type(error).__name__
    if not isinstance(error, ValidationError):
        return kind
    fields = ", ".join(
        f"{'.'.join(map(str, detail['loc'])) or 'input'} ({detail['type']})"
        for detail in error.errors(include_url=False, include_context=False, include_input=False)
    )
    return f"{kind}: {fields}"


def provider_error(error: Exception) -> str:
    """An AI provider's error in its own words, less any reply text it repeats."""
    if isinstance(error, ValidationError):
        return error_outline(error)
    said, field, _reply = str(error).partition(_REJECTED_REPLY_FIELD)
    return f"{said}{field} {HIDDEN}" if field else said


def error_trace(error: Exception) -> str:
    """Where the error came from. A full traceback would end with its message."""
    return "".join(traceback.format_tb(error.__traceback__))
