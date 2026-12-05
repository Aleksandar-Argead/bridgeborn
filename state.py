"""Persist the roster in Flet shared preferences.

On web that store is browser local storage. On iOS and Android it is the app's
own preferences. One JSON string under a prefixed key keeps this app's data
apart from other Flet apps. Removal deletes only that key; shared-preferences
clear() would wipe every Flet app for this user.

An older build saved one session under `bridgeborn.session`. Loading still
reads that key and turns it into the first character, so a refresh does not
drop a world that was saved before characters existed.

`SharedPreferences` is a page service. Calling `get` before the client has
mounted that service waits ten seconds and then raises. `attach` registers it
and yields, so the mount message goes out before the first read.
"""

import asyncio

import flet as ft
from pydantic import ValidationError

from models import Character, Roster, Session

ROSTER_KEY = "bridgeborn.roster"
STORAGE_KEY = "bridgeborn.session"


class SessionReadError(Exception):
    """Stored session text is missing a shape the app can load."""


class SessionWriteError(Exception):
    """The client store refused the write."""


class SessionStore:
    def __init__(self, preferences: ft.SharedPreferences | None = None) -> None:
        self._preferences = preferences or ft.SharedPreferences()

    async def attach(self, page: ft.Page) -> None:
        """Register the store with this page, then let that registration flush."""

        if not isinstance(self._preferences, ft.SharedPreferences):
            return
        if self._preferences.page is None:
            page._services.register_service(self._preferences)
        page.update()
        await asyncio.sleep(0)

    async def load(self) -> Roster:
        raw = await self._preferences.get(ROSTER_KEY)
        if isinstance(raw, str) and raw != "":
            return self._roster(raw)
        if raw not in (None, ""):
            raise SessionReadError("Saved characters could not be read.")
        legacy = await self._preferences.get(STORAGE_KEY)
        if legacy is None or legacy == "":
            return Roster()
        if not isinstance(legacy, str):
            raise SessionReadError("Saved session could not be read.")
        try:
            session = Session.model_validate_json(legacy)
        except ValidationError as exc:
            raise SessionReadError("Saved session could not be read.") from exc
        name = session.profile.skills[0]
        return Roster(
            characters=[Character(id="saved", name=name, session=session)],
            active_id="saved",
        )

    async def save(self, roster: Roster) -> None:
        saved = await self._preferences.set(ROSTER_KEY, roster.model_dump_json())
        if not saved:
            raise SessionWriteError("This device did not save the characters.")
        await self._preferences.remove(STORAGE_KEY)

    async def clear(self) -> None:
        await self._preferences.remove(ROSTER_KEY)
        await self._preferences.remove(STORAGE_KEY)

    def _roster(self, raw: str) -> Roster:
        try:
            return Roster.model_validate_json(raw)
        except ValidationError as exc:
            raise SessionReadError("Saved characters could not be read.") from exc
