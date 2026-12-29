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

import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor, wait
from importlib.machinery import ModuleSpec
from unittest.mock import MagicMock

import pytest

from app.core.auth import _resolve_pat_user
from app.core.enterprise_hooks import forget_loaded_hooks

PACKAGES = ("app.enterprise", "app.enterprise.services")
RESOLVER_MODULE = "app.enterprise.services.pat"
TOKEN = "cmat_token"
TIMEOUT = 5  # seconds; only reached when something hangs
HEAD_START = 0.2  # seconds the second caller gets to answer too early


class SlowResolverImport:
    """Finds and loads RESOLVER_MODULE, holding its import open until released."""

    def __init__(self, resolver):
        self.resolver = resolver
        self.started = threading.Event()
        self.release = threading.Event()

    def find_spec(self, fullname, path=None, target=None):
        return ModuleSpec(fullname, self) if fullname == RESOLVER_MODULE else None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        self.started.set()
        assert self.release.wait(TIMEOUT)
        module.resolve_pat_user = self.resolver


class MissingEnterprise:
    """The community edition: nothing under app.enterprise, counting the attempts."""

    def __init__(self):
        self.attempts = 0

    def find_spec(self, fullname, path=None, target=None):
        if fullname != PACKAGES[0]:
            return None
        self.attempts += 1
        raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)


@pytest.fixture(autouse=True)
def not_loaded_yet(monkeypatch):
    """As just after a restart, whichever edition the tests run in."""
    for name in (*PACKAGES, RESOLVER_MODULE):
        # Set before deleting, so teardown also drops what the test imports
        monkeypatch.setitem(sys.modules, name, None)
        del sys.modules[name]
    forget_loaded_hooks()
    yield
    forget_loaded_hooks()


def _install(monkeypatch, finder):
    monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])


def test_a_token_arriving_during_the_first_import_is_resolved(monkeypatch):
    user, db = object(), MagicMock()
    resolver = MagicMock(return_value=user)
    for name in PACKAGES:
        package = types.ModuleType(name)
        package.__path__ = []
        monkeypatch.setitem(sys.modules, name, package)
    slow_import = SlowResolverImport(resolver)
    _install(monkeypatch, slow_import)

    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(_resolve_pat_user, TOKEN, db)
            assert slow_import.started.wait(TIMEOUT)
            second = pool.submit(_resolve_pat_user, TOKEN, db)
            wait([second], timeout=HEAD_START)
        finally:
            slow_import.release.set()
        assert first.result(TIMEOUT) is user
        assert second.result(TIMEOUT) is user

    resolver.assert_called_with(TOKEN, db)


def test_community_edition_has_no_token_user_and_looks_only_once(monkeypatch):
    missing = MissingEnterprise()
    _install(monkeypatch, missing)

    assert [_resolve_pat_user(TOKEN, MagicMock()) for _ in range(3)] == [None] * 3
    assert missing.attempts == 1
