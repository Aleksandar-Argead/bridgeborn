"""Persist characters in Flet shared preferences.

On web that store is browser local storage. On iOS and Android it is the app's
own preferences. Keys are prefixed so this app's data stays apart from other
Flet apps. Removal deletes only those keys; shared-preferences clear() would
wipe every Flet app for this user.

`bridgeborn.characters` is the list: id, name, profile, and progress, plus
which character is open. A portrait is derived from the name, not stored.
An older `avatar` value, URL or embedded image, is ignored. Each world lives
under `bridgeborn.world.<id>`. A missing world key means that character is not
forged yet. The client may hand a value back as text or as the object it
already parsed; both are the same save.

Shared preferences cannot update two keys together. A world is written first,
then the list. A character is removed from the list before their world key is
deleted, so a crash leaves an unused world key rather than a character whose
world disappeared. A lesson changes progress only, and does not rewrite a world
that is already stored.

Older builds saved everything under `bridgeborn.roster`, and before that one
session under `bridgeborn.session`. Loading still reads those and keeps the
worlds, so a refresh does not drop a character saved before this split. The
next successful save moves them to the new keys.

`SharedPreferences` is a page service. The web client does not mount a service
that arrives in the first page patch, so `get` waits ten seconds and raises.
`ready` mounts it on a later update, after the page is already showing, and
only then reads.
"""

import asyncio
from typing import Literal, TypeVar

import flet as ft
from pydantic import Field, ValidationError, model_validator

from models import (
    Character,
    Model,
    PlayerProfile,
    Progress,
    Roster,
    Session,
    World,
)

ModelT = TypeVar("ModelT", bound=Model)

CHARACTERS_KEY = "bridgeborn.characters"
ROSTER_KEY = "bridgeborn.roster"
STORAGE_KEY = "bridgeborn.session"
WORLD_PREFIX = "bridgeborn.world."


def world_key(character_id: str) -> str:
    return f"{WORLD_PREFIX}{character_id}"


class StoredCharacter(Model):
    """One character as stored in the list. The world is a different key."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    profile: PlayerProfile
    progress: Progress = Field(default_factory=Progress)

    @model_validator(mode="before")
    @classmethod
    def drop_stored_avatar(cls, data: object) -> object:
        """Older lists stored a portrait. The image now comes from the name."""

        if isinstance(data, dict) and "avatar" in data:
            return {key: value for key, value in data.items() if key != "avatar"}
        return data


class CharacterIndex(Model):
    """The character list saved on this device."""

    version: Literal[1] = 1
    active_id: str | None = None
    characters: list[StoredCharacter] = Field(default_factory=list)


class SessionReadError(Exception):
    """A stored character list or session is present, but not a shape the app can load."""


class SessionWriteError(Exception):
    """The client store refused the write."""


class SessionStore:
    def __init__(self, preferences: ft.SharedPreferences | None = None) -> None:
        self._preferences = preferences or ft.SharedPreferences()
        self._loaded_ids: set[str] = set()
        self._worlds: dict[str, str] = {}

    async def ready(self, page: ft.Page) -> None:
        """Mount the store after the page is showing, then let that update leave."""

        preferences = self._preferences
        if not isinstance(preferences, ft.SharedPreferences):
            return
        if preferences.parent is None:
            page._services.register_service(preferences)
        page.update()
        await asyncio.sleep(0)

    async def load(self) -> Roster:
        raw = await self._read(CHARACTERS_KEY)
        if not _absent(raw):
            roster = await self._from_index(raw)
            self._remember(roster, persisted=True)
            return roster
        legacy = await self._read(ROSTER_KEY)
        if not _absent(legacy):
            roster = self._stored(legacy, Roster, "Saved characters could not be read.")
            self._remember(roster, persisted=False)
            return roster
        older = await self._read(STORAGE_KEY)
        if _absent(older):
            roster = Roster()
            self._remember(roster, persisted=True)
            return roster
        session = self._stored(older, Session, "Saved session could not be read.")
        name = session.profile.skill_names()[0]
        roster = Roster(
            characters=[Character(id="saved", name=name, session=session)],
            active_id="saved",
        )
        self._remember(roster, persisted=False)
        return roster

    async def save(self, roster: Roster) -> None:
        """Write changed worlds, then the list, then drop worlds for removed characters.

        The world snapshots update only after the list write succeeds. A failed
        list write leaves the previous list in place and retries the world next time.
        """

        current = {character.id for character in roster.characters}
        written: list[tuple[str, str]] = []
        for character in roster.characters:
            world = character.session.world
            if world is None:
                continue
            dumped = world.model_dump_json()
            if self._worlds.get(character.id) == dumped:
                continue
            await self._write(world_key(character.id), dumped)
            written.append((character.id, dumped))
        await self._write(CHARACTERS_KEY, _index(roster).model_dump_json())
        for character_id, dumped in written:
            self._worlds[character_id] = dumped
        for gone in self._loaded_ids - current:
            await self._preferences.remove(world_key(gone))
            self._worlds.pop(gone, None)
        self._loaded_ids = current
        await self._preferences.remove(ROSTER_KEY)
        await self._preferences.remove(STORAGE_KEY)

    async def clear(self) -> None:
        for character_id in self._loaded_ids:
            await self._preferences.remove(world_key(character_id))
        for key in await self._keys(WORLD_PREFIX):
            await self._preferences.remove(key)
        await self._preferences.remove(CHARACTERS_KEY)
        await self._preferences.remove(ROSTER_KEY)
        await self._preferences.remove(STORAGE_KEY)
        self._loaded_ids = set()
        self._worlds = {}

    def _remember(self, roster: Roster, *, persisted: bool) -> None:
        """Record which worlds are already stored, so a later save can skip them.

        A legacy save is not persisted in the new keys yet, so its worlds stay
        dirty and the next save copies them across.
        """

        self._loaded_ids = {character.id for character in roster.characters}
        self._worlds = {}
        if not persisted:
            return
        for character in roster.characters:
            world = character.session.world
            if world is not None:
                self._worlds[character.id] = world.model_dump_json()

    async def _from_index(self, raw: object) -> Roster:
        index = self._stored(raw, CharacterIndex, "Saved characters could not be read.")
        characters: list[Character] = []
        for stored in index.characters:
            characters.append(
                Character(
                    id=stored.id,
                    name=stored.name,
                    session=Session(
                        profile=stored.profile,
                        progress=stored.progress,
                        world=await self._load_world(stored.id),
                    ),
                )
            )
        try:
            return Roster(characters=characters, active_id=index.active_id)
        except ValidationError as exc:
            raise SessionReadError("Saved characters could not be read.") from exc

    async def _load_world(self, character_id: str) -> World | None:
        """The stored world, or None when it is missing or unreadable.

        An unreadable world does not block the other characters. The next forge
        writes this key again.
        """

        raw = await self._read(world_key(character_id))
        if _absent(raw):
            return None
        try:
            return self._stored(raw, World, "Saved world could not be read.")
        except SessionReadError:
            return None

    async def _write(self, key: str, value: str) -> None:
        saved = await self._preferences.set(key, value)
        if not saved:
            raise SessionWriteError("This device did not save the characters.")

    async def _keys(self, prefix: str) -> list[str]:
        get_keys = getattr(self._preferences, "get_keys", None)
        if get_keys is None:
            return []
        keys = await get_keys(prefix)
        return list(keys)

    async def _read(self, key: str) -> object:
        try:
            return await self._preferences.get(key)
        except RuntimeError as exc:
            raise SessionReadError("Saved characters could not be read.") from exc

    def _stored(self, raw: object, model: type[ModelT], message: str) -> ModelT:
        """Load JSON text, or the object shared preferences already parsed.

        Anything else, including a value of the wrong shape, stays a read error.
        An empty store is handled by the caller. Treating a parsed object as
        corrupt blocked every later write, including a new character.
        """

        try:
            if isinstance(raw, str):
                return model.model_validate_json(raw)
            if isinstance(raw, dict):
                return model.model_validate(raw)
        except ValidationError as exc:
            raise SessionReadError(message) from exc
        raise SessionReadError(message)


def _index(roster: Roster) -> CharacterIndex:
    return CharacterIndex(
        active_id=roster.active_id,
        characters=[
            StoredCharacter(
                id=character.id,
                name=character.name,
                profile=character.session.profile,
                progress=character.session.progress,
            )
            for character in roster.characters
        ],
    )


def _absent(raw: object) -> bool:
    """True when this key has no save. A parsed object is never absent."""

    return raw is None or raw == ""
