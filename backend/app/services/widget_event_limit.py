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

The limit for widget events that are not chat: what the widget sends by itself as
a visitor browses (page loads, page state, journeys) and reads of past chats.
They never count towards the agent's own limits (socket_rate_limit), which are
the visitor's allowance of messages. An event over this limit is dropped quietly.
"""

from app.services.public_rate_limit import allow_request

WINDOW_SECONDS = 60
# Each bucket, per conversation. High enough for an app that reports every click,
# low enough that a loop can't flood the database.
EVENTS_PER_MINUTE = 120

# Pages syncing where the visitor is, apart from what moves a journey on: a page
# that syncs often must not cost the visitor a finished step or a Skip
JOURNEY_SYNC_EVENTS = 'journey_sync'
JOURNEY_STEP_EVENTS = 'journey_step'
PAGE_ACTIONS_EVENTS = 'page_actions'
PAGE_CONTEXT_EVENTS = 'page_context'
ACTION_APPROVED_EVENTS = 'action_approved'
CHAT_LOAD_EVENTS = 'chat_load'
WORKFLOW_LOAD_EVENTS = 'workflow_load'
HISTORY_EVENTS = 'history'
SUGGESTION_EVENTS = 'suggestions'


def allow_widget_event(session: dict, bucket: str, per_minute: int = EVENTS_PER_MINUTE) -> bool:
    """True if this conversation may send another event of `bucket` this minute."""
    return allow_request(f"{bucket}:{session.get('session_id')}", per_minute, WINDOW_SECONDS)
