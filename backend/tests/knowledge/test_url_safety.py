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

import ipaddress
from unittest.mock import MagicMock, patch

import pytest

from app.knowledge import url_safety
from app.knowledge.url_safety import (
    BlockedHostError,
    guard_url,
    is_blocked_host,
    is_public_ip,
    resolves_to_blocked_host,
    safe_get,
)


def test_is_blocked_host_literal_ips():
    assert is_blocked_host("http://169.254.169.254/latest/meta-data/")  # cloud metadata
    assert is_blocked_host("http://127.0.0.1/x")
    assert is_blocked_host("http://10.0.0.5/x")
    assert is_blocked_host("http://192.168.1.1/x")
    assert is_blocked_host("http://localhost/x")
    assert not is_blocked_host("https://site.com/x")
    assert not is_blocked_host("https://8.8.8.8/x")  # public IP allowed


def test_resolves_to_blocked_host_when_hostname_maps_to_internal_ip():
    # Attacker domain whose A record points at the metadata IP (DNS rebinding).
    with patch.object(
        url_safety.socket, "getaddrinfo",
        return_value=[(2, 1, 6, "", ("169.254.169.254", 0))],
    ):
        assert resolves_to_blocked_host("http://imds.attacker.com/latest/meta-data/")


def test_resolves_to_blocked_host_allows_public_resolution():
    with patch.object(
        url_safety.socket, "getaddrinfo",
        return_value=[(2, 1, 6, "", ("93.184.216.34", 0))],
    ):
        assert not resolves_to_blocked_host("https://example.com/x")


def test_resolves_to_blocked_host_unresolvable_is_not_blocked():
    import socket as _socket
    with patch.object(url_safety.socket, "getaddrinfo", side_effect=_socket.gaierror):
        assert not resolves_to_blocked_host("https://nope.invalid/x")


def _redirect_response(location, url="https://site.com/start"):
    resp = MagicMock()
    resp.is_redirect = True
    resp.headers = {"location": location}
    resp.url = url
    return resp


def _ok_response():
    resp = MagicMock()
    resp.is_redirect = False
    return resp


def test_safe_get_blocks_redirect_to_internal_ip():
    # A public URL 302-redirects to the metadata IP; safe_get must refuse the hop.
    client = MagicMock()
    client.get.return_value = _redirect_response("http://169.254.169.254/")
    with patch.object(url_safety, "resolves_to_blocked_host", side_effect=lambda u: "169.254" in u):
        with pytest.raises(BlockedHostError):
            safe_get(client, "https://site.com/start")


def test_safe_get_follows_safe_redirect():
    client = MagicMock()
    client.get.side_effect = [
        _redirect_response("https://site.com/final"),
        _ok_response(),
    ]
    with patch.object(url_safety, "resolves_to_blocked_host", return_value=False):
        resp = safe_get(client, "https://site.com/start")
    assert resp.is_redirect is False
    assert client.get.call_count == 2


def test_guard_url_raises_on_blocked():
    with patch.object(url_safety, "resolves_to_blocked_host", return_value=True):
        with pytest.raises(BlockedHostError):
            guard_url("http://127.0.0.1/x")


@pytest.mark.parametrize("address,public", [
    ("8.8.8.8", True),
    ("2001:4860:4860::8888", True),
    ("100.64.1.1", False),        # carrier-grade NAT
    ("192.0.2.1", False),         # documentation range
    ("::ffff:10.0.0.1", False),   # IPv4-mapped private
    ("::ffff:8.8.8.8", True),     # IPv4-mapped public
    ("224.0.0.1", False),         # multicast
    ("fd00::1", False),           # unique local
    ("64:ff9b::a9fe:a9fe", False),  # NAT64 to the metadata address
    ("64:ff9b::808:808", True),     # NAT64 to a public address
    ("::7f00:1", False),            # IPv4-compatible loopback
    ("2002:a9fe:a9fe::", False),    # 6to4 to link-local
    ("2002:808:808::", True),       # 6to4 to a public address
    ("fec0::1", False),             # deprecated site-local
    ("::1", False),
])
def test_is_public_ip(address, public):
    assert is_public_ip(ipaddress.ip_address(address)) is public


class TestLegacyNumericHosts:
    """inet_aton spellings are judged by the address they mean, the same on
    every C library (macOS reads 0177.0.0.1 as 177.0.0.1, glibc as 127.0.0.1)."""

    @pytest.mark.parametrize("host, address", [
        ("2130706433", "127.0.0.1"),
        ("0x7f000001", "127.0.0.1"),
        ("0177.0.0.1", "127.0.0.1"),
        ("0x7f.1", "127.0.0.1"),
        ("127.1", "127.0.0.1"),
        ("0xa9fea9fe", "169.254.169.254"),
        ("0300.0250.1.1", "192.168.1.1"),
        ("0x", "0.0.0.0"),
    ])
    def test_parsed(self, host, address):
        assert str(url_safety.legacy_ipv4(host)) == address

    @pytest.mark.parametrize("host", [
        "example.com", "256.1.1.1", "08.1.1.1", "1.2.3.4.5", "1..1", "4294967296", "",
    ])
    def test_not_numeric(self, host):
        assert url_safety.legacy_ipv4(host) is None

    @pytest.mark.parametrize("url", [
        "http://2130706433/", "http://0177.0.0.1/", "http://0x7f.1/", "http://0xa9fea9fe/latest",
        "http://127.0.0.1./", "http://localhost./",
    ])
    def test_blocked_without_resolving(self, url):
        with patch.object(url_safety.socket, "getaddrinfo") as resolver:
            assert url_safety.is_blocked_host(url) is True
        resolver.assert_not_called()

    def test_public_numeric_host_is_not_blocked(self):
        assert url_safety.is_blocked_host("http://134744072/") is False  # 8.8.8.8

    @pytest.mark.parametrize("host", ["1" * 5000, "0x" + "f" * 5000, "07" * 3000, "1.1.1." + "9" * 5000])
    def test_a_huge_numeric_host_is_not_an_address(self, host):
        assert url_safety.legacy_ipv4(host) is None
        assert url_safety.resolves_to_blocked_host(f"http://{host}/") is False


class TestAmbiguousHosts:
    """URLs a browser opens at a different host than urlparse reports."""

    @pytest.mark.parametrize("url", [
        "http://127.0.0.1\\@example.com/", "http://127.0.0.1\\.example.com/", "http://\\127.0.0.1/",
        "http:\\\\127.0.0.1/", "http://%31%32%37.0.0.1/", "HTTP:/127.0.0.1/", "https:///127.0.0.1/",
        "http:127.0.0.1", "http://",
    ])
    def test_refused_without_resolving(self, url):
        with patch.object(url_safety.socket, "getaddrinfo") as resolver, \
                pytest.raises(url_safety.BlockedHostError):
            url_safety.guard_url(url)
        resolver.assert_not_called()

    @pytest.mark.parametrize("url", [
        "https://example.com/a%20b?q=100%25", "https://example.com/a\\b", "https://us%40er:p@example.com/",
        "https://b\u00fccher.example/", "//example.com", "example.com",
    ])
    def test_ordinary_urls_are_not_refused(self, url):
        assert url_safety.is_blocked_host(url) is False
