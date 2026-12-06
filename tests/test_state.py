import asyncio

import pytest

from models import PlayerProfile, Roster, Session
from state import (
    ROSTER_KEY,
    STORAGE_KEY,
    SessionReadError,
    SessionStore,
    SessionWriteError,
)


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


def _roster() -> Roster:
    roster = Roster()
    roster.add("Ada", _session().profile)
    return roster


def test_roster_round_trip_uses_the_prefixed_key() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()

    asyncio.run(store.save(roster))
    loaded = asyncio.run(store.load())

    assert list(preferences.values) == [ROSTER_KEY]
    assert loaded.characters[0].name == "Ada"
    assert loaded.characters[0].session.profile.goal == "learn Flet"
    assert loaded.characters[0].session.world is None


def test_legacy_session_becomes_the_first_character() -> None:
    preferences = MemoryPreferences()
    preferences.values[STORAGE_KEY] = _session().model_dump_json()
    store = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(store.load())

    assert loaded.active_id == "saved"
    assert loaded.characters[0].name == "PHP"
    assert loaded.characters[0].session.profile.goal == "learn Flet"
    assert STORAGE_KEY in preferences.values

    asyncio.run(store.save(loaded))
    assert STORAGE_KEY not in preferences.values
    assert ROSTER_KEY in preferences.values


def test_corrupt_session_is_an_error_not_a_new_profile() -> None:
    preferences = MemoryPreferences()
    preferences.values[ROSTER_KEY] = "{not json"
    store = SessionStore(preferences)  # type: ignore[arg-type]

    with pytest.raises(SessionReadError):
        asyncio.run(store.load())


def test_failed_write_raises() -> None:
    preferences = MemoryPreferences()
    preferences.fail_writes = True
    store = SessionStore(preferences)  # type: ignore[arg-type]

    with pytest.raises(SessionWriteError):
        asyncio.run(store.save(_roster()))


def test_clear_removes_only_the_app_keys() -> None:
    preferences = MemoryPreferences()
    preferences.values["other.app"] = "keep"
    store = SessionStore(preferences)  # type: ignore[arg-type]
    asyncio.run(store.save(_roster()))
    preferences.values[STORAGE_KEY] = "old"

    asyncio.run(store.clear())

    assert ROSTER_KEY not in preferences.values
    assert STORAGE_KEY not in preferences.values
    assert preferences.values["other.app"] == "keep"
