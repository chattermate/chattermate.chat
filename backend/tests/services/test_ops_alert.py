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

Ops alerts: emailed at most once an hour per kind, only when an address is set.
"""

import asyncio
from unittest.mock import patch

from app.services import ops_alert


class OnceRedis:
    def __init__(self):
        self.keys = set()

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.keys:
            return None
        self.keys.add(key)
        return True


def alert_twice(to):
    """Two alerts of one kind and one of another; the emails sent."""
    sent = []
    with patch.object(ops_alert.settings, "OPS_ALERT_EMAIL", to), \
            patch.object(ops_alert, "get_redis", return_value=OnceRedis()), \
            patch.object(ops_alert, "_send", side_effect=sent.append):
        asyncio.run(ops_alert.alert_ops("gmail-change", "first"))
        asyncio.run(ops_alert.alert_ops("gmail-change", "second"))
        asyncio.run(ops_alert.alert_ops("other-kind", "third"))
    return sent


def test_alerts_are_only_logged_without_an_address():
    assert alert_twice("") == []


def test_one_alert_an_hour_per_kind():
    sent = alert_twice("ops@example.com")
    assert [m["Subject"] for m in sent] == ["[ChatterMate alert] gmail-change", "[ChatterMate alert] other-kind"]
    assert sent[0]["To"] == "ops@example.com" and "first" in sent[0].get_content()


def test_a_failed_send_does_not_raise():
    with patch.object(ops_alert.settings, "OPS_ALERT_EMAIL", "ops@example.com"), \
            patch.object(ops_alert, "get_redis", return_value=None), \
            patch.object(ops_alert, "_send", side_effect=OSError("smtp down")):
        asyncio.run(ops_alert.alert_ops("gmail-change", "detail"))
