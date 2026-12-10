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

import asyncio
import json
from typing import ClassVar, List

from app.channels.base import InboundMessage, SendResult
from app.channels.sms.base import (
    CredentialField, SmsProvider, SmsWebhookRequest,
    inbound, register_provider,
)
from app.core.aws_sns import (
    SUBSCRIPTION_CONFIRMATION, UNSUBSCRIBE_CONFIRMATION, confirm_subscription, valid_sns_url, verify_message,
)
from app.models.channels import ChannelAccount
from app.core.logger import get_logger

logger = get_logger(__name__)

# AWS refused the account's keys: deleted, replaced, or no longer allowed to send
KEYS_REFUSED_CODES = frozenset({"InvalidClientTokenId", "SignatureDoesNotMatch", "ExpiredToken",
                                "AccessDenied", "AuthorizationError"})


def _keys_refused(error: Exception) -> bool:
    # botocore's ClientError, read without importing boto3 for it
    response = getattr(error, "response", None) or {}
    return response.get("Error", {}).get("Code") in KEYS_REFUSED_CODES


class SnsProvider(SmsProvider):
    """AWS SNS / End User Messaging. Outbound via SNS Publish; inbound arrives
    as SNS HTTPS-subscription notifications (two-way SMS → SNS topic)."""

    name: ClassVar[str] = "sns"
    label: ClassVar[str] = "AWS SNS"
    signs_webhook: ClassVar[bool] = True
    credential_fields: ClassVar[List[CredentialField]] = [
        CredentialField("aws_access_key_id", "AWS access key ID"),
        CredentialField("aws_secret_access_key", "AWS secret access key", secret=True),
        CredentialField("region", "AWS region (e.g. us-east-1)"),
        CredentialField("topic_arn", "SNS topic ARN (optional)", optional=True),
    ]

    async def verify_webhook(self, req: SmsWebhookRequest, account: ChannelAccount) -> bool:
        # The customer's own topic, which may still sign with SHA-1 (version 1)
        return await verify_message(req.json_body or {}, topic_arn=self.credentials(account).get("topic_arn"))

    async def handle_control(self, req: SmsWebhookRequest, account: ChannelAccount) -> bool:
        """Auto-confirm the SNS HTTPS subscription by visiting SubscribeURL."""
        body = req.json_body or {}
        if body.get("Type") == SUBSCRIPTION_CONFIRMATION and body.get("SubscribeURL"):
            if not valid_sns_url(body["SubscribeURL"]):
                logger.warning(f"Refusing non-SNS SubscribeURL for account {account.id}")
            elif await confirm_subscription(body):
                logger.info(f"Confirmed SNS subscription for account {account.id}")
            return True
        return body.get("Type") == UNSUBSCRIBE_CONFIRMATION

    def parse_inbound(self, req: SmsWebhookRequest, account: ChannelAccount) -> List[InboundMessage]:
        body = req.json_body or {}
        if body.get("Type") != "Notification":
            return []
        message = body.get("Message")
        try:
            sms = json.loads(message) if isinstance(message, str) else (message or {})
        except (ValueError, TypeError):
            return []
        sender = sms.get("originationNumber", "")
        text = (sms.get("messageBody") or "").strip()
        if not sender or not text:
            return []
        return [inbound(sms.get("destinationNumber", ""), sender, text, body.get("MessageId", ""))]

    async def send(self, account: ChannelAccount, to: str, text: str) -> SendResult:
        creds = self.credentials(account)
        try:
            message_id = await asyncio.to_thread(self._publish, creds, to, text)
            return SendResult(ok=True, external_message_id=message_id)
        except Exception as e:
            logger.error(f"SNS send failed: {e}")
            return SendResult(ok=False, error=str(e), auth_failed=_keys_refused(e))

    @staticmethod
    def _publish(creds: dict, to: str, text: str) -> str:
        import boto3
        client = boto3.client(
            "sns",
            aws_access_key_id=creds["aws_access_key_id"],
            aws_secret_access_key=creds["aws_secret_access_key"],
            region_name=creds.get("region"),
        )
        result = client.publish(PhoneNumber=to, Message=text)
        return result.get("MessageId", "")

    async def validate_credentials(self, phone_number: str, credentials: dict) -> None:
        for key in ("aws_access_key_id", "aws_secret_access_key", "region"):
            if not credentials.get(key):
                raise ValueError("AWS access key, secret, and region are required")


register_provider(SnsProvider())
