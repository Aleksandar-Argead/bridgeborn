import asyncio

import pytest

from models import PlayerProfile, Session
from state import STORAGE_KEY, SessionReadError, SessionStore, SessionWriteError


class MemoryPreferences:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.fail_writes = False

    async def get(self, key: str) -> object | None:
        return self.values.get(key)

    async def set(self, key: str, value: object) -> bool:
        if self.fail_writes:
            return False
        self.values[key] = value
        return True

    async def remove(self, key: str) -> bool:
        self.values.pop(key, None)
        return True


def _session() -> Session:
    return Session(
        profile=PlayerProfile(skills=["PHP"], domain="Laravel", goal="learn Flet")
    )


def test_session_round_trip_uses_the_prefixed_key() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    session = _session()

    asyncio.run(store.save(session))
    loaded = asyncio.run(store.load())

    assert list(preferences.values) == [STORAGE_KEY]
    assert loaded is not None
    assert loaded.profile == session.profile
    assert loaded.world is None


def test_corrupt_session_is_an_error_not_a_new_profile() -> None:
    preferences = MemoryPreferences()
    preferences.values[STORAGE_KEY] = "{not json"
    store = SessionStore(preferences)  # type: ignore[arg-type]

    with pytest.raises(SessionReadError):
        asyncio.run(store.load())


def test_failed_write_raises() -> None:
    preferences = MemoryPreferences()
    preferences.fail_writes = True
    store = SessionStore(preferences)  # type: ignore[arg-type]

    with pytest.raises(SessionWriteError):
        asyncio.run(store.save(_session()))


def test_clear_removes_only_the_session_key() -> None:
    preferences = MemoryPreferences()
    preferences.values["other.app"] = "keep"
    store = SessionStore(preferences)  # type: ignore[arg-type]
    asyncio.run(store.save(_session()))

    asyncio.run(store.clear())

    assert STORAGE_KEY not in preferences.values
    assert preferences.values["other.app"] == "keep"
