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

The files of a reply, on a messaging channel.

A channel that shows the kind of file itself gets the file (the adapter's
media_limits says which). Any other, and any the platform turns down, goes to
the customer as a link in the text, so a file is never silently lost.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.channels import ChannelAdapter, SendResult
from app.channels.base import OutboundMedia
from app.core.config import settings
from app.core.logger import get_logger
from app.models.channels import ChannelAccount, ChannelConversation
from app.repositories.file_attachment import FileAttachmentRepository
from app.services.file_storage import public_url
from app.services.shared_file_links import shared_file_link

logger = get_logger(__name__)


@dataclass(frozen=True)
class OutboundFile:
    media: OutboundMedia
    size: int
    # The address a customer opens, any time soon
    link: str

    @property
    def as_text(self) -> str:
        return f"{self.media.filename}: {self.link}"


def _absolute(url: str) -> str:
    """A platform fetches the file from outside, so a local link needs our host."""
    return url if "://" in url else f"{settings.BACKEND_URL.rstrip('/')}{url}"


def message_files(db: Session, message_id: int) -> List[OutboundFile]:
    """The files stored on a message, ready to send."""
    return [
        OutboundFile(
            media=OutboundMedia(url=_absolute(public_url(attachment.file_url)),
                                content_type=attachment.content_type, filename=attachment.filename),
            size=attachment.file_size,
            link=shared_file_link(attachment.id),
        )
        for attachment in FileAttachmentRepository(db).get_attachments_by_chat_history(message_id)
    ]


def split_files(adapter: ChannelAdapter, files: List[OutboundFile]) -> Tuple[List[OutboundFile], List[OutboundFile]]:
    """The files the channel shows itself, and those that go as links."""
    shown = [file for file in files if file.size <= adapter.media_limits.get(file.media.content_type, -1)]
    return shown, [file for file in files if file not in shown]


def reply_with_links(adapter: ChannelAdapter, text: str, files: List[OutboundFile]) -> Optional[str]:
    """The message to send for a reply with these files' links under it, or None
    without any, or when they don't fit. The links join the text once it is
    formatted: a channel's formatting must not change an address."""
    if not files:
        return None
    parts = [adapter.format_outbound(text)] if text.strip() else []
    return _if_it_fits(adapter, "\n\n".join([*parts, _links(files)]))


def link_messages(adapter: ChannelAdapter, files: List[OutboundFile]) -> List[str]:
    """The files' links as messages of their own: one, or one each when they
    don't fit together."""
    if not files:
        return []
    together = _if_it_fits(adapter, _links(files))
    return [together] if together else [file.as_text for file in files]


def _links(files: List[OutboundFile]) -> str:
    return "\n".join(file.as_text for file in files)


def _if_it_fits(adapter: ChannelAdapter, text: str) -> Optional[str]:
    limit = adapter.max_text_length
    return text if limit is None or len(text) <= limit else None


async def send_file(adapter: ChannelAdapter, account: ChannelAccount, conversation: ChannelConversation,
                    file: OutboundFile) -> SendResult:
    """Deliver one file, as a link when the platform won't take it."""
    result = await adapter.send_media(account, conversation, file.media)
    if result.ok or result.auth_failed:
        return result
    logger.warning(f"{adapter.channel_type} didn't take a {file.media.content_type}, sending its link: {result.error}")
    return await adapter.send_text(account, conversation, file.as_text)
