"""Persist the session in Flet shared preferences.

On web that store is browser local storage. One JSON string under a prefixed
key keeps this app's data apart from other Flet apps. Removal deletes only
that key; shared-preferences clear() would wipe every Flet app for this user.
"""

import flet as ft
from pydantic import ValidationError

from models import Session

STORAGE_KEY = "bridgeborn.session"


class SessionReadError(Exception):
    """Stored session text is missing a shape the app can load."""


class SessionWriteError(Exception):
    """The client store refused the write."""


class SessionStore:
    def __init__(self, preferences: ft.SharedPreferences | None = None) -> None:
        self._preferences = preferences or ft.SharedPreferences()

    async def load(self) -> Session | None:
        raw = await self._preferences.get(STORAGE_KEY)
        if raw is None or raw == "":
            return None
        if not isinstance(raw, str):
            raise SessionReadError("Saved session could not be read.")
        try:
            return Session.model_validate_json(raw)
        except ValidationError as exc:
            raise SessionReadError("Saved session could not be read.") from exc

    async def save(self, session: Session) -> None:
        saved = await self._preferences.set(STORAGE_KEY, session.model_dump_json())
        if not saved:
            raise SessionWriteError("The browser did not save the session.")

    async def clear(self) -> None:
        await self._preferences.remove(STORAGE_KEY)
