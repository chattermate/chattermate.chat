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

import ssl
from unittest.mock import MagicMock, patch

import pytest

from app.knowledge.tls_check import certificate_names_another_host


def _verification_error(code: int, message: str) -> ssl.SSLCertVerificationError:
    error = ssl.SSLCertVerificationError(1, f"certificate verify failed: {message}")
    error.verify_code = code
    error.verify_message = message
    return error


def _handshake_raising(error):
    context = MagicMock()
    context.wrap_socket.side_effect = error
    return patch('app.knowledge.tls_check.ssl.create_default_context', return_value=context)


@pytest.fixture(autouse=True)
def no_network():
    with patch('app.knowledge.tls_check.socket.create_connection') as connect:
        yield connect


def test_a_certificate_for_another_host_is_detected():
    with _handshake_raising(_verification_error(62, "Hostname mismatch")):
        assert certificate_names_another_host("https://lanterntech.com/about") is True


@pytest.mark.parametrize("code, message", [
    (10, "certificate has expired"),
    (18, "self-signed certificate"),
])
def test_other_certificate_problems_are_not_counted(code, message):
    """Those sites can still be read with checks off, so they aren't the cause."""
    with _handshake_raising(_verification_error(code, message)):
        assert certificate_names_another_host("https://example.com") is False


def test_a_valid_certificate_is_not_counted():
    with _handshake_raising(None):
        assert certificate_names_another_host("https://example.com") is False


def test_an_unreachable_host_is_not_counted(no_network):
    no_network.side_effect = OSError("connection refused")
    assert certificate_names_another_host("https://example.com") is False


def test_plain_http_is_never_probed(no_network):
    assert certificate_names_another_host("http://example.com") is False
    no_network.assert_not_called()
