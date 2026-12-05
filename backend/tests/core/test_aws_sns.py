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

SNS signature checks, with a certificate made for the test.
"""

import base64
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from app.core import aws_sns

TOPIC = "arn:aws:sns:eu-west-1:123:inbound-mail"
CERT_URL = "https://sns.eu-west-1.amazonaws.com/SimpleNotificationService-x.pem"


@pytest.fixture(scope="module")
def signer():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return key, cert.public_bytes(serialization.Encoding.PEM)


def signed(key, version="2", **fields):
    body = {"Type": "Notification", "MessageId": "m-1", "TopicArn": TOPIC, "Message": "{}",
            "Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "SignatureVersion": version, "SigningCertURL": CERT_URL, **fields}
    algorithm = hashes.SHA256() if version == "2" else hashes.SHA1()
    signature = key.sign(aws_sns.string_to_sign(body).encode(), padding.PKCS1v15(), algorithm)
    return {**body, "Signature": base64.b64encode(signature).decode()}


async def verify(signer, body, **kwargs):
    with patch("app.core.aws_sns.fetch_cert", AsyncMock(return_value=signer[1])):
        return await aws_sns.verify_message(body, **kwargs)


@pytest.mark.asyncio
async def test_genuine_message(signer):
    assert await verify(signer, signed(signer[0]), topic_arn=TOPIC, require_v2=True,
                        max_age=timedelta(hours=1)) is True


@pytest.mark.asyncio
async def test_tampered_message(signer):
    body = {**signed(signer[0]), "Message": '{"forged": true}'}
    assert await verify(signer, body) is False


@pytest.mark.asyncio
async def test_other_topic(signer):
    assert await verify(signer, signed(signer[0], TopicArn="arn:aws:sns:eu-west-1:999:x"), topic_arn=TOPIC) is False


@pytest.mark.asyncio
async def test_sha1_refused_when_v2_required(signer):
    body = signed(signer[0], version="1")
    assert await verify(signer, body) is True
    assert await verify(signer, body, require_v2=True) is False


@pytest.mark.asyncio
async def test_replayed_message(signer):
    old = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    assert await verify(signer, signed(signer[0], Timestamp=old), max_age=timedelta(hours=1)) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://evil.s3.amazonaws.com/c.pem", "http://sns.eu-west-1.amazonaws.com/c.pem",
                                 "https://sns.amazonaws.com.evil.com/c.pem"])
async def test_certificate_must_come_from_sns(signer, url):
    assert await verify(signer, signed(signer[0], SigningCertURL=url)) is False


@pytest.mark.asyncio
async def test_unknown_type_or_version(signer):
    assert await verify(signer, signed(signer[0], version="3")) is False
    assert await verify(signer, {**signed(signer[0]), "Type": "Other"}) is False


@pytest.mark.asyncio
async def test_subscription_confirmed_only_at_sns():
    assert await aws_sns.confirm_subscription({"Type": "SubscriptionConfirmation",
                                               "SubscribeURL": "https://evil.example.com/x"}) is False
    assert await aws_sns.confirm_subscription({"Type": "Notification", "SubscribeURL": CERT_URL}) is False
