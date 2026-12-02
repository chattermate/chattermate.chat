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

Whether a site's HTTPS certificate was issued for some other host.

Queued crawls run with certificate checks off so self-signed and expired
certificates still get read. That also hides the case where the domain points
at a server that doesn't host it: lanterntech.com answers with a
*.wordpress.com certificate and WordPress's 403 page, which read as our
crawler being blocked. One verified handshake after a failed page tells the
two apart.
"""

import socket
import ssl
from urllib.parse import urlparse

# OpenSSL's X509_V_ERR_HOSTNAME_MISMATCH
_HOSTNAME_MISMATCH = 62
_HANDSHAKE_TIMEOUT_SECONDS = 5.0


def certificate_names_another_host(url: str) -> bool:
    """True only when the certificate served for `url` is valid but issued for
    a different hostname. An expired or self-signed certificate, or a host we
    could not reach, is False: those sites may still be read with checks off,
    so they are no evidence the failure was the certificate's.
    """
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme != 'https' or not host:
        return False

    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        with socket.create_connection((host, parsed.port or 443), timeout=_HANDSHAKE_TIMEOUT_SECONDS) as sock:
            with context.wrap_socket(sock, server_hostname=host):
                return False
    except ssl.SSLCertVerificationError as error:
        return error.verify_code == _HOSTNAME_MISMATCH
    except (OSError, ValueError):
        return False
