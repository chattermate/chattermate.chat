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

customization_metadata keys an installed extension owns. Each is checked when a
customization is saved and has its say in what visitors are served. Without an
extension a key is stored and served as written: the open-source widget reads
none of them.
"""

from typing import Any, Dict, Mapping, Optional, Protocol

from sqlalchemy.orm import Session

from app.core.logger import get_logger

logger = get_logger(__name__)


class MetadataKey(Protocol):
    # Set on a key saved through its own endpoint, by its own screen
    # (saved_apart): a save of the whole customization leaves it as it is.

    def validate(self, value: Any) -> Any:
        """The value to store, or ValueError; None drops the key."""

    def serve(self, db: Session, agent: Any, value: Any) -> Any:
        """What visitors get, or None to leave the key out."""


try:
    from app.enterprise.services.customization_keys import KEYS as _installed
except ImportError:
    _installed = {}


def validate_metadata(metadata: Dict, keys: Optional[Mapping[str, MetadataKey]] = None) -> Dict:
    """The metadata with each owned key checked. Changes it in place."""
    for key, owner in (_installed if keys is None else keys).items():
        if key not in metadata:
            continue
        value = owner.validate(metadata[key])
        if value is None:
            metadata.pop(key)
        else:
            metadata[key] = value
    return metadata


def keep_saved_apart(stored: Optional[Dict], incoming: Optional[Dict],
                     keys: Optional[Mapping[str, MetadataKey]] = None) -> Optional[Dict]:
    """The metadata to store with each key that has its own endpoint as it was:
    the page that saves the rest may hold an old copy of it."""
    apart = [key for key, owner in (_installed if keys is None else keys).items()
             if getattr(owner, "saved_apart", False)]
    if not any(key in (stored or {}) or key in (incoming or {}) for key in apart):
        return incoming
    kept = {key: stored[key] for key in apart if key in (stored or {})}
    return {**{key: value for key, value in (incoming or {}).items() if key not in apart}, **kept}


def for_visitors(db: Session, agent: Any, metadata: Dict,
                 keys: Optional[Mapping[str, MetadataKey]] = None) -> Dict:
    """The metadata with each owned key as its extension serves it (a copy). A
    failing extension leaves its key out: it must never stop a chat from opening."""
    served = dict(metadata)
    for key, owner in (_installed if keys is None else keys).items():
        if key not in served:
            continue
        try:
            # A savepoint: a failed lookup must not leave the request's session unusable
            with db.begin_nested():
                value = owner.serve(db, agent, served[key])
        except Exception:
            logger.exception("Serving customization_metadata.%s failed for agent %s", key, getattr(agent, 'id', None))
            value = None
        if value is None:
            served.pop(key)
        else:
            served[key] = value
    return served
