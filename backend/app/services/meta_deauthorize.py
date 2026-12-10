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

When a person removes our app from their Facebook or Instagram settings, Meta
calls us: the accounts they connected have lost access, so flag them now rather
than when the next reply fails.
"""

from typing import Optional

from sqlalchemy.orm import Session

from app.channels.meta_base import parse_signed_request
from app.core.config import settings
from app.core.logger import get_logger
from app.models.channels import ChannelAccount, ChannelType
from app.repositories.channels import ChannelAccountRepository
from app.repositories.channels.accounts import meta_login
from app.services.channel_send_problems import record_access_lost

logger = get_logger(__name__)

APP_REMOVED = "The app was removed in the settings of the {product} account that connected this channel."


def handle_deauthorize(db: Session, signed_request: str) -> bool:
    """Flag every account connected by the person who removed our app. False
    when the request isn't signed by one of our apps.

    Only our own secrets count, never a customer's own app's: a customer could
    sign a request naming anyone. Which secret signed it says which login it is
    about, as an id means nothing outside the app it was issued for."""
    recognized = False
    for app_secret, channel_type, product in (
        (settings.META_APP_SECRET, ChannelType.MESSENGER.value, "Facebook"),
        (settings.INSTAGRAM_APP_SECRET, ChannelType.INSTAGRAM.value, "Instagram"),
    ):
        data = parse_signed_request(signed_request, app_secret)
        if data is None or not data.get("user_id"):
            continue
        recognized = True
        _flag_accounts(db, channel_type, str(data["user_id"]), _issued_at(data),
                       APP_REMOVED.format(product=product))
    return recognized


def _flag_accounts(db: Session, channel_type: str, user_id: str,
                   issued_at: Optional[float], error: str) -> None:
    accounts = ChannelAccountRepository(db).list_connected_by(channel_type, user_id)
    logger.info(f"Meta app removed by the person behind {len(accounts)} {channel_type} account(s)")
    for account in accounts:
        if not _reconnected_since(account, issued_at):
            record_access_lost(db, account, error)


def _reconnected_since(account: ChannelAccount, issued_at: Optional[float]) -> bool:
    """Whether the account no longer rests on the login that was removed: the
    login is newer (a late callback; without the removal's time, take it as
    current), or gone (reconnected another way since the accounts were read)."""
    login = meta_login(account)
    if login is None:
        return True
    return issued_at is not None and issued_at < login["at"]


def _issued_at(data: dict) -> Optional[float]:
    value = data.get("issued_at")
    return value if isinstance(value, (int, float)) and value > 0 else None
