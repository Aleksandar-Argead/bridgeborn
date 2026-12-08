import asyncio
import json

import pytest

from models import PlayerProfile, Roster, Session
from state import (
    CHARACTERS_KEY,
    ROSTER_KEY,
    STORAGE_KEY,
    SessionReadError,
    SessionStore,
    SessionWriteError,
    world_key,
)
from tests.test_models import _world


class MemoryPreferences:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.writes: list[str] = []
        self.removes: list[str] = []
        self.fail_writes = False

    async def get(self, key: str) -> object | None:
        return self.values.get(key)

    async def set(self, key: str, value: object) -> bool:
        if self.fail_writes:
            return False
        self.values[key] = value
        self.writes.append(key)
        return True

    async def remove(self, key: str) -> bool:
        self.removes.append(key)
        self.values.pop(key, None)
        return True

    async def get_keys(self, key_prefix: str) -> list[str]:
        return [key for key in self.values if key.startswith(key_prefix)]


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

    assert list(preferences.values) == [CHARACTERS_KEY]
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


def test_an_old_profile_without_experience_still_loads() -> None:
    preferences = MemoryPreferences()
    preferences.values[CHARACTERS_KEY] = json.dumps(
        {
            "version": 1,
            "active_id": "ada",
            "characters": [
                {
                    "id": "ada",
                    "name": "Ada",
                    "profile": {
                        "skills": ["Python", "Flet"],
                        "domain": "web APIs",
                        "goal": "learn Go",
                    },
                }
            ],
        }
    )
    store = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(store.load())

    profile = loaded.characters[0].session.profile
    assert loaded.characters[0].name == "Ada"
    assert profile.skill_names() == ["Python", "Flet"]
    assert profile.experience == "Not recorded"
    assert profile.gaps == []
    assert profile.skills[0].skill_id == 75
    assert profile.skills[0].level == "working"
    assert profile.skills[1].skill_id is None
    assert profile.skills[1].level == "working"

    asyncio.run(store.save(loaded))
    assert STORAGE_KEY not in preferences.values
    assert CHARACTERS_KEY in preferences.values
    assert ROSTER_KEY not in preferences.values


def test_parsed_roster_object_still_loads() -> None:
    """Shared preferences returns the JSON object, not the stored string."""

    preferences = MemoryPreferences()
    roster = _roster()
    preferences.values[ROSTER_KEY] = roster.model_dump()
    store = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(store.load())

    assert loaded.characters[0].name == "Ada"
    assert loaded.active_id == roster.active_id


def test_parsed_index_and_world_objects_still_load() -> None:
    """Shared preferences returns each JSON object, not the stored string."""

    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    roster.characters[0].session.world = _world()
    asyncio.run(store.save(roster))
    character_id = roster.characters[0].id
    preferences.values[CHARACTERS_KEY] = json.loads(
        str(preferences.values[CHARACTERS_KEY])
    )
    preferences.values[world_key(character_id)] = json.loads(
        str(preferences.values[world_key(character_id)])
    )
    restored = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(restored.load())

    assert loaded.characters[0].name == "Ada"
    assert loaded.characters[0].session.world is not None
    assert loaded.characters[0].session.world.title == "React"


def test_parsed_legacy_session_object_becomes_a_character() -> None:
    preferences = MemoryPreferences()
    preferences.values[STORAGE_KEY] = _session().model_dump()
    store = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(store.load())

    assert loaded.characters[0].name == "PHP"
    assert loaded.characters[0].session.profile.goal == "learn Flet"


def test_legacy_roster_moves_its_world_to_its_own_key() -> None:
    preferences = MemoryPreferences()
    roster = _roster()
    character = roster.characters[0]
    character.session.world = _world()
    saved = roster.model_dump()
    saved["characters"][0]["avatar"] = "data:image/png;base64,AAAA"
    preferences.values[ROSTER_KEY] = saved
    store = SessionStore(preferences)  # type: ignore[arg-type]

    loaded = asyncio.run(store.load())

    assert loaded.characters[0].session.world is not None
    assert loaded.characters[0].session.world.title == "React"
    assert "avatar" not in loaded.characters[0].model_dump()

    asyncio.run(store.save(loaded))
    assert ROSTER_KEY not in preferences.values
    saved = json.loads(str(preferences.values[CHARACTERS_KEY]))
    assert "zones" not in json.dumps(saved["characters"])
    assert "data:image" not in json.dumps(saved)
    assert world_key(character.id) in preferences.values


def test_world_round_trip_leaves_the_list_without_it() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    roster.characters[0].session.world = _world()

    asyncio.run(store.save(roster))
    preferences.writes.clear()
    roster.characters[0].session.progress.xp = 10
    asyncio.run(store.save(roster))

    assert preferences.writes == [CHARACTERS_KEY]
    loaded = asyncio.run(store.load())
    assert loaded.characters[0].session.world is not None
    assert loaded.characters[0].session.world.title == "React"
    assert loaded.characters[0].session.progress.xp == 10
    preferences.writes.clear()
    asyncio.run(store.save(loaded))
    assert preferences.writes == [CHARACTERS_KEY]


def test_a_changed_world_does_not_rewrite_the_other() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    first = roster.characters[0]
    second = roster.add("Bea", _session().profile)
    first.session.world = _world()
    second.session.world = _world()
    asyncio.run(store.save(roster))
    preferences.writes.clear()

    second.session.world.title = "Vue"
    asyncio.run(store.save(roster))

    assert preferences.writes == [world_key(second.id), CHARACTERS_KEY]


def test_missing_world_key_means_not_forged() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    asyncio.run(store.save(roster))
    preferences.values[world_key(roster.characters[0].id)] = "{not a world"

    loaded = asyncio.run(store.load())

    assert loaded.characters[0].name == "Ada"
    assert loaded.characters[0].session.world is None


def test_deleting_a_character_removes_the_world_after_the_list() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    character = roster.characters[0]
    character.session.world = _world()
    asyncio.run(store.save(roster))
    roster.remove(character.id)
    preferences.writes.clear()

    asyncio.run(store.save(roster))

    assert preferences.writes == [CHARACTERS_KEY]
    assert world_key(character.id) in preferences.removes
    assert world_key(character.id) not in preferences.values
    assert json.loads(str(preferences.values[CHARACTERS_KEY]))["characters"] == []


def test_a_failed_world_write_leaves_the_list_unchanged() -> None:
    preferences = MemoryPreferences()
    store = SessionStore(preferences)  # type: ignore[arg-type]
    roster = _roster()
    asyncio.run(store.save(roster))
    preferences.fail_writes = True
    roster.characters[0].session.world = _world()

    with pytest.raises(SessionWriteError):
        asyncio.run(store.save(roster))

    saved = json.loads(str(preferences.values[CHARACTERS_KEY]))
    assert "zones" not in json.dumps(saved)
    assert world_key(roster.characters[0].id) not in preferences.values


def test_corrupt_session_is_an_error_not_a_new_profile() -> None:
    preferences = MemoryPreferences()
    preferences.values[CHARACTERS_KEY] = "{not json"
    preferences.values[ROSTER_KEY] = _roster().model_dump_json()
    store = SessionStore(preferences)  # type: ignore[arg-type]

    with pytest.raises(SessionReadError):
        asyncio.run(store.load())


def test_non_object_roster_is_an_error() -> None:
    preferences = MemoryPreferences()
    preferences.values[ROSTER_KEY] = ["not", "a", "roster"]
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
    preferences.values[world_key("orphan")] = "{}"

    asyncio.run(store.clear())

    assert CHARACTERS_KEY not in preferences.values
    assert ROSTER_KEY not in preferences.values
    assert STORAGE_KEY not in preferences.values
    assert world_key("orphan") not in preferences.values
    assert preferences.values["other.app"] == "keep"
