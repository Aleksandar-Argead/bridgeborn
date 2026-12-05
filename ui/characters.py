"""The character list. Each character keeps a world of their own."""

import flet as ft

from ui.host import Host
from ui.widgets import bind, body, card, heading, primary_button, screen, text_button


class CharactersScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.load_error = load_error

    def build(self) -> ft.Control:
        controls: list[ft.Control] = [
            heading("Characters"),
            body("Each character keeps their own world, quests, and progress."),
        ]
        if self.load_error:
            controls.append(body(self.load_error))
            controls.append(
                text_button("Clear the unreadable save", bind(self.host.clear_session))
            )
        if not self.host.roster.characters and not self.load_error:
            controls.append(body("No characters yet.", muted=True))
        for character in self.host.roster.characters:
            session = character.session
            world = session.world.title if session.world else "No world yet"
            controls.append(
                card(
                    ft.Text(character.name, size=20, weight=ft.FontWeight.W_600),
                    body(
                        f"Level {session.progress.level} · {session.profile.goal}",
                        muted=True,
                    ),
                    body(world, muted=True),
                    on_click=self._open(character.id),
                )
            )
            controls.append(
                text_button(
                    f"Delete {character.name}", bind(self._delete(character.id))
                )
            )
        controls.append(primary_button("New character", bind(self.open_new)))
        return screen(*controls)

    async def open_new(self) -> None:
        await self.host.go("/characters/new")

    def _open(self, character_id: str):
        async def open_character(_: ft.ControlEvent) -> None:
            await self.host.go(f"/characters/{character_id}")

        return open_character

    def _delete(self, character_id: str):
        def confirm() -> None:
            self.host.confirm_delete(character_id)

        return confirm
