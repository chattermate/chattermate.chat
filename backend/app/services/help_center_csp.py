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

The Content-Security-Policy of the public help center's pages.

It limits what the page may frame: our own chat widget, and whatever the article's
embeds need (rich_media.py). The sanitizer already keeps any other frame out of an
article; this is the browser refusing one too.
"""

from typing import Iterable

from app.core.config import settings
from app.services.widget_embed_policy import origin_of


def page_security_policy(embed_origins: Iterable[str] = ()) -> str:
    # The widget is framed from the API, which may send it on to its own host
    widget_origins = [origin_of(url) for url in (settings.BACKEND_URL, settings.FRONTEND_URL, settings.WIDGET_FRAME_URL)]
    frames = dict.fromkeys([*embed_origins, *(origin for origin in widget_origins if origin)])
    return f"frame-src 'self' {' '.join(frames)}; object-src 'none'; base-uri 'self'"
