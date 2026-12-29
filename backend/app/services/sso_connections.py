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

Single sign-on an organization set up for itself, rather than the operator
for the whole install: "people with an address on our domain sign in with our
own directory". The community edition has none; an installed enterprise module
provides them through

    app.enterprise.services.sso_connections
        discover(db, domain) -> Optional[ConnectionOffer]
        provider_for(db, connection_id) -> Optional[Provider]
        admit(db, connection_id, user, identity) -> None   (raises SsoError)

The login page asks discover() which sign-in an e-mail domain uses, and starts
it with ?connection=<id>. The sign-in then runs the ordinary flow
(app.api.sso) against the connection's own provider, and admit() decides
whether the account it linked may use this connection at all, before anything
is committed.
"""

import re
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app.core.enterprise_hooks import EnterpriseHookBroken, enterprise_hook
from app.core.logger import get_logger
from app.models.user import User
from app.services.sso import SsoIdentity
from app.services.sso_providers import Provider, SsoError

logger = get_logger(__name__)

_HOOK = "app.enterprise.services.sso_connections"
# Connection ids are UUIDs; anything else is refused before it reaches a query
# or the state cookie.
_ID_PATTERN = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
# A host name as DNS allows it: labels of letters, digits and inner hyphens.
_DOMAIN_PATTERN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


@dataclass(frozen=True)
class ConnectionOffer:
    """What the login page is told about a domain's sign-in: which button to
    show and what to start it with."""
    id: str
    provider_key: str
    label: str
    # The organization lets only this sign-in in (admins aside): the page
    # then offers nothing else, and keeps the password for admins only.
    required: bool = False


def valid_id(value: Optional[str]) -> bool:
    return bool(value) and bool(_ID_PATTERN.match(value))


def normalize_domain(value: Optional[str]) -> Optional[str]:
    """`value` as a lower-case host name, or None when it can't be one."""
    domain = (value or "").strip().lower().rstrip(".")
    return domain if _DOMAIN_PATTERN.match(domain) else None


def _hook(name: str):
    """The enterprise function, None when nothing installed offers
    connections. Raises EnterpriseHookBroken when it is installed but broken."""
    return enterprise_hook(_HOOK, name)


def discover(db: Session, domain: Optional[str]) -> Optional[ConnectionOffer]:
    """The sign-in people with an address on `domain` use, if any. Fails open
    to None: the login page then just offers what it always does."""
    domain = normalize_domain(domain)
    if domain is None:
        return None
    try:
        find = _hook("discover")
        return find(db, domain) if find else None
    except EnterpriseHookBroken as e:
        logger.error(f"Organization sign-in lookup is unavailable: {e}")
    except Exception:
        logger.exception("Organization sign-in lookup failed")
    return None


def provider_for(db: Session, connection_id: Optional[str]) -> Optional[Provider]:
    """The provider a connection signs in with, or None when there is no such
    connection (removed, switched off, or no enterprise module)."""
    if not valid_id(connection_id):
        return None
    try:
        build = _hook("provider_for")
    except EnterpriseHookBroken as e:
        logger.error(f"Organization sign-in is unavailable: {e}")
        return None
    return build(db, connection_id) if build else None


def admit(db: Session, connection_id: str, user: User, identity: SsoIdentity) -> None:
    """Raise SsoError unless `user` may sign in through this connection with
    `identity`. Fails closed: a connection whose rules can't be loaded admits
    no one, since those rules are all that keep its directory to its own team."""
    try:
        check = _hook("admit")
    except EnterpriseHookBroken as e:
        logger.error(f"Organization sign-in rules failed to load: {e}")
        check = None
    if check is None:
        raise SsoError("sign_in_refused", f"no rules for connection {connection_id}")
    check(db, connection_id, user, identity)
