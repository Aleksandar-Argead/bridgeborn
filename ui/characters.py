"""Character select. Each hero keeps a world of their own.

The layout follows the select screen: a header, a list of hero cards, and a
create action pinned to the bottom. Avatars are initials, not remote images.
"""

from collections.abc import Awaitable, Callable

import flet as ft

from models import Character
from ui.host import Host
from ui.theme import (
    CONTAINER,
    CONTAINER_LOW,
    ON_SURFACE,
    ON_SURFACE_VARIANT,
    OUTLINE,
    OUTLINE_VARIANT,
    PRIMARY,
)
from ui.widgets import notice


class CharactersScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.load_error = load_error

    def build(self) -> ft.Control:
        characters = self.host.roster.characters
        count = len(characters)
        label = "1 Hero" if count == 1 else f"{count} Heroes"
        cards: list[ft.Control] = []
        if self.load_error:
            cards.append(notice(self.load_error))
            cards.append(
                ft.TextButton(
                    content="Clear the unreadable save",
                    on_click=self._clear_save,
                )
            )
        if not characters and not self.load_error:
            cards.append(
                ft.Text(
                    "No heroes yet. Forge the first one.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                )
            )
        active_id = self.host.roster.active_id
        for character in characters:
            cards.append(self._hero(character, selected=character.id == active_id))

        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(label),
                ft.Column(
                    expand=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=16,
                    controls=[
                        ft.Text(
                            "CHARACTER SELECT",
                            size=11,
                            weight=ft.FontWeight.W_600,
                            color=PRIMARY,
                        ),
                        ft.Text(
                            "Choose your Hero",
                            size=30,
                            weight=ft.FontWeight.W_700,
                            color=ON_SURFACE,
                        ),
                        ft.Text(
                            "Resume an existing questline or forge a new character.",
                            size=14,
                            color=ON_SURFACE_VARIANT,
                        ),
                        *cards,
                    ],
                ),
                self._footer(),
            ],
        )

    def _header(self, label: str) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=self._header_sides(label),
            ),
        )

    def _hero(self, character: Character, *, selected: bool) -> ft.Control:
        session = character.session
        world = (
            session.world.title if session.world is not None else session.profile.domain
        )
        border_color = PRIMARY if selected else OUTLINE_VARIANT
        enter = ft.OutlinedButton(
            height=44,
            expand=True,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE if selected else OUTLINE_VARIANT),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=4,
                controls=[
                    ft.Text("Enter World", size=14, weight=ft.FontWeight.W_600),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE)
                    if selected
                    else ft.Container(),
                ],
            ),
            on_click=self._open(character.id),
        )
        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, border_color),
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=self._hero_heading(
                            character, world, selected=selected
                        ),
                    ),
                    ft.Row(controls=self._enter_row(enter)),
                ],
            ),
        )

    def _avatar(self, name: str, *, selected: bool) -> ft.Control:
        initial = name.strip()[:1].upper() or "?"
        return ft.Container(
            width=48,
            height=48,
            alignment=ft.Alignment.CENTER,
            border_radius=24,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, PRIMARY if selected else OUTLINE_VARIANT),
            content=ft.Text(
                initial,
                size=18,
                weight=ft.FontWeight.W_600,
                color=PRIMARY if selected else ON_SURFACE,
            ),
        )

    def _footer(self) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            bgcolor=CONTAINER_LOW,
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(controls=self._create_row()),
        )

    def _header_sides(self, label: str) -> list[ft.Control]:
        mark: list[ft.Control] = [
            ft.Container(
                width=32,
                height=32,
                alignment=ft.Alignment.CENTER,
                border_radius=8,
                bgcolor=CONTAINER,
                border=ft.Border.all(1, OUTLINE_VARIANT),
                content=ft.Icon(ft.Icons.SHIELD_ROUNDED, size=18, color=PRIMARY),
            ),
            ft.Text(
                "Bridgeborn",
                size=16,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            ),
        ]
        sides: list[ft.Control] = [
            ft.Row(spacing=8, controls=mark),
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                border_radius=8,
                bgcolor=CONTAINER,
                border=ft.Border.all(1, OUTLINE_VARIANT),
                content=ft.Text(label, size=12, color=ON_SURFACE),
            ),
        ]
        return sides

    def _hero_heading(
        self, character: Character, world: str, *, selected: bool
    ) -> list[ft.Control]:
        session = character.session
        identity: list[ft.Control] = [
            self._avatar(character.name, selected=selected),
            ft.Column(
                spacing=0,
                controls=[
                    ft.Text(
                        character.name,
                        size=20,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
                    ),
                    ft.Text(world, size=12, color=ON_SURFACE_VARIANT),
                ],
            ),
        ]
        level: list[ft.Control] = [
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                border_radius=8,
                bgcolor=CONTAINER,
                border=ft.Border.all(1, OUTLINE_VARIANT),
                content=ft.Text(
                    f"Lv {session.progress.level}",
                    size=12,
                    color=PRIMARY if selected else ON_SURFACE,
                ),
            ),
            ft.IconButton(
                icon=ft.Icons.DELETE_OUTLINE,
                icon_size=18,
                icon_color=ON_SURFACE_VARIANT,
                tooltip=f"Delete {character.name}",
                on_click=self._delete(character.id),
            ),
        ]
        return [
            ft.Row(spacing=12, controls=identity),
            ft.Row(spacing=4, controls=level),
        ]

    def _enter_row(self, enter: ft.OutlinedButton) -> list[ft.Control]:
        return [enter]

    def _create_row(self) -> list[ft.Control]:
        return [
            ft.OutlinedButton(
                height=44,
                expand=True,
                style=ft.ButtonStyle(
                    color=ON_SURFACE,
                    side=ft.BorderSide(1, OUTLINE_VARIANT),
                    bgcolor=CONTAINER,
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=6,
                    controls=[
                        ft.Icon(ft.Icons.ADD, size=18, color=PRIMARY),
                        ft.Text(
                            "Create New Character",
                            size=14,
                            weight=ft.FontWeight.W_600,
                        ),
                    ],
                ),
                on_click=self.open_new,
            )
        ]

    async def open_new(self) -> None:
        await self.host.go("/characters/new")

    async def _clear_save(self) -> None:
        await self.host.clear_session()

    def _open(self, character_id: str) -> Callable[[], Awaitable[None]]:
        async def open_character() -> None:
            await self.host.go(f"/characters/{character_id}")

        return open_character

    def _delete(self, character_id: str) -> Callable[[], Awaitable[None]]:
        async def confirm() -> None:
            self.host.confirm_delete(character_id)

        return confirm
