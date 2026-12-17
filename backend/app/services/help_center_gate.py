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

Extension point: who may read a public help center.

Every help center is public on its own. An installed extension may register an
access gate (from its hooks module, see app.channels.app_hooks.load_extensions)
that makes some of them private: the public site asks it on every request,
hands it the /access/* routes, and asks it for the link staff open from the
dashboard. It also says whether a site is for the org's visitors at all, which
decides whether the chat widget offers it. Without one, every help center is
public and /access/* is a 404.

A gate that fails keeps the site shut, never open. So does an installed
extension that should have registered one and did not.
"""

import importlib.util
import posixpath
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Protocol
from urllib.parse import unquote, urlsplit, urlunsplit

from fastapi import Request
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.models.help_center import HelpCenterSettings
from app.models.user import User

logger = get_logger(__name__)

# The extension module that registers the gate, when one is installed.
EXTENSION_GATE_MODULE = "app.enterprise.help_center_access"
# The dashboard page (frontend router) that signs a member in and opens the
# site through staff_link: where a gate sends a team-only site's visitors.
DASHBOARD_OPEN_PAGE = "/help-center/open"
# The longest page path a sign-in may return to
RETURN_TO_MAX_CHARS = 2048
UNAVAILABLE = "This help center is unavailable right now. Please try again shortly."


@dataclass(frozen=True)
class Decision:
    """The gate's answer for one request. `private`: the site is not public,
    so no shared cache may keep it and no search engine may list it.
    `response`: send this instead of the page (a sign-in redirect, an error)."""
    private: bool = False
    response: Optional[Response] = None


PUBLIC = Decision()


class AccessGate(Protocol):
    def check(self, request: Request, db: Session, row: HelpCenterSettings) -> Decision:
        """Called before every page, Ask AI and feedback request."""

    def is_private(self, db: Session, row: HelpCenterSettings) -> bool:
        """Whether the site is closed to the public (robots, sitemap, dashboard)."""

    async def handle(self, request: Request, db: Session, row: HelpCenterSettings, path: str) -> Response:
        """Serves /access/{path} on the public site (sign-in hand-offs)."""

    def listed_for_visitors(self, db: Session, row: HelpCenterSettings) -> bool:
        """Whether the chat widget may point visitors at the site and suggest
        its articles. False for a site only the org's own team may read."""

    def staff_link(self, db: Session, row: HelpCenterSettings, user: User, site_url: str,
                   return_to: Optional[str] = None) -> str:
        """The URL a staff member opens from the dashboard for a private site,
        landing on `return_to` (a path on the site) when given."""


_gate: Optional[AccessGate] = None


def register(gate: AccessGate) -> None:
    global _gate
    _gate = gate


def reset() -> None:
    """Forget the registration (tests)."""
    global _gate
    _gate = None


@lru_cache(maxsize=1)
def _extension_installed() -> bool:
    try:
        return importlib.util.find_spec(EXTENSION_GATE_MODULE) is not None
    except ModuleNotFoundError:  # parent package absent, or blocked by NO_ENTERPRISE=1
        return False


def _unavailable() -> Decision:
    return Decision(private=True, response=PlainTextResponse(UNAVAILABLE, status_code=503))


def check(request: Request, db: Session, row: HelpCenterSettings) -> Decision:
    if _gate is None:
        if _extension_installed():
            logger.error("Help center access gate is installed but not registered; serving nothing")
            return _unavailable()
        return PUBLIC
    try:
        return _gate.check(request, db, row)
    except Exception:
        logger.exception(f"Help center access gate failed for {row.id}")
        return _unavailable()


def is_private(db: Session, row: HelpCenterSettings) -> bool:
    if _gate is None:
        return _extension_installed()
    try:
        return _gate.is_private(db, row)
    except Exception:
        logger.exception(f"Help center access gate failed for {row.id}")
        return True


async def handle(request: Request, db: Session, row: HelpCenterSettings, path: str) -> Optional[Response]:
    """The extension's response for /access/{path}, or None for a 404."""
    if _gate is None:
        return None
    try:
        return await _gate.handle(request, db, row, path)
    except Exception:
        logger.exception(f"Help center access gate failed for {row.id}")
        return _unavailable().response


def listed_for_visitors(db: Session, row: HelpCenterSettings) -> bool:
    """Whether visitors may be pointed at the site. A gate that fails, or one
    installed but never registered, hides it: better a missing link than a
    team-only site offered to customers."""
    if _gate is None:
        return not _extension_installed()
    listed = getattr(_gate, "listed_for_visitors", None)
    if listed is None:
        # A gate from before team-only sites: everything it guards is for visitors
        return True
    try:
        return listed(db, row)
    except Exception:
        logger.exception(f"Help center access gate failed for {row.id}")
        return False


def staff_link(db: Session, row: HelpCenterSettings, user: User, site_url: str,
               return_to: Optional[str] = None) -> Optional[str]:
    """The URL staff open, or None when the gate failed to make one. A public
    site opens at `return_to` (a path on it, checked by the caller) or its home
    page; the gate checks `return_to` for a private one."""
    if _gate is None or not is_private(db, row):
        return _public_page(site_url, return_to)
    try:
        if return_to is None:
            # The dashboard's own button; also all a gate from before return_to takes
            return _gate.staff_link(db, row, user, site_url)
        return _gate.staff_link(db, row, user, site_url, return_to)
    except Exception:
        logger.exception(f"Help center access gate failed for {row.id}")
        return None


def _public_page(site_url: str, return_to: Optional[str]) -> str:
    """`return_to` on a public site. In path mode it carries the site's own
    /help/{slug} prefix (it came from the site), so it is joined to the origin;
    anywhere else the site is the origin."""
    parts = urlsplit(site_url)
    origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
    return origin + safe_return_path(return_to, parts.path.rstrip("/"))


def safe_return_path(raw: Optional[str], base_path: str) -> str:
    """The same-site path to send someone to after sign-in.

    Only a relative path is accepted, and in path mode only one under this help
    center's own /help/{slug} prefix. Anything else (absolute and
    protocol-relative URLs, backslashes, control characters) falls back to the
    help center's home page, so no sign-in can redirect off the site."""
    home = f"{base_path}/"
    if not raw or len(raw) > RETURN_TO_MAX_CHARS:
        return home
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return home
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        return home
    parts = urlsplit(raw)
    if parts.scheme or parts.netloc:
        return home
    # Judge the path the browser will actually request: /help/acme/../other/
    # resolves outside this help center's prefix.
    path = posixpath.normpath(unquote(parts.path))
    if base_path and path != base_path and not path.startswith(f"{base_path}/"):
        return home
    return raw
