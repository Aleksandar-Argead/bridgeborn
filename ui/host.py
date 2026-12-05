"""What a screen can ask the shell to do.

Screens own their controls and their actions. They do not own the page, the
saved session, or the view stack. Navigation goes through `go`, which changes
`page.route`. The shell rebuilds `page.views` from that route.
"""

from typing import Protocol

import flet as ft

from models import Session


class Screen(Protocol):
    def build(self) -> ft.Control:
        """Return the controls for this screen."""


class Host(Protocol):
    page: ft.Page
    session: Session | None

    async def go(self, route: str) -> None:
        """Push a route. The shell rebuilds the view stack from it."""

    def refresh(self) -> None:
        """Rebuild the screen that is already showing, without changing the route."""

    def toast(self, message: str) -> None:
        """Show a short message without leaving the screen."""

    async def save_session(self) -> bool:
        """Write the current session. Return False when the store refuses."""

    def confirm_clear(self) -> None:
        """Ask before wiping the saved session."""

    async def clear_session(self) -> None:
        """Drop the saved session and return to a blank profile screen."""
