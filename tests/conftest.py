from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest


def make_namespace(personal=None, other=None, shared=None):
    return SimpleNamespace(personal=personal, other=other, shared=shared)


class FakeClient:
    """Duck-typed stand-in for IMAPClient used by discovery and CLI tests."""

    def __init__(
        self,
        *,
        folders: list[tuple[Any, Any, str]] | None = None,
        subscriptions: list[tuple[Any, Any, str]] | None = None,
        capabilities: tuple[str, ...] = ("IMAP4rev1", "NAMESPACE", "SPECIAL-USE"),
        namespace: Any = None,
        namespace_error: Exception | None = None,
        lsub_error: Exception | None = None,
        statuses: dict[str, dict[Any, Any]] | None = None,
        status_errors: dict[str, Exception] | None = None,
        fallback_listing: list[tuple[Any, Any, str]] | None = None,
    ) -> None:
        self.folders = folders or []
        self.subscriptions = subscriptions or []
        self._capabilities = capabilities
        self.namespace_value = namespace
        self.namespace_error = namespace_error
        self.lsub_error = lsub_error
        self.statuses = statuses or {}
        self.status_errors = status_errors or {}
        self.fallback_listing = fallback_listing
        self.status_calls: list[tuple[str, tuple[str, ...]]] = []
        self.list_calls: list[tuple[str, str]] = []
        self.logged_out = False

    def capabilities(self):
        return tuple(item.encode("ascii") for item in self._capabilities)

    def namespace(self):
        if self.namespace_error is not None:
            raise self.namespace_error
        return self.namespace_value

    def list_folders(self, directory="", pattern="*"):
        self.list_calls.append((directory, pattern))
        if pattern == "%" and self.fallback_listing is not None:
            return list(self.fallback_listing)
        return list(self.folders)

    def list_sub_folders(self, directory="", pattern="*"):
        if self.lsub_error is not None:
            raise self.lsub_error
        return list(self.subscriptions)

    def folder_status(self, folder, what=None):
        self.status_calls.append((folder, tuple(what or ())))
        if folder in self.status_errors:
            raise self.status_errors[folder]
        return dict(self.statuses.get(folder, {}))

    def logout(self):
        self.logged_out = True

    def login(self, username, password):
        self.logged_in = (username, password)


@pytest.fixture
def make_client():
    return FakeClient


@pytest.fixture
def namespace_factory():
    return make_namespace
