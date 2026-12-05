"""The first screen. A mark in the middle, then onboarding or the character list."""

import flet as ft

from ui.host import Host
from ui.widgets import body, screen


class LobbyScreen:
    def __init__(self, host: Host) -> None:
        self.host = host

    def build(self) -> ft.Control:
        return screen(
            ft.Column(
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=20,
                expand=True,
                controls=[
                    ft.Icon(ft.Icons.API_ROUNDED, size=120, color=ft.Colors.AMBER),
                    ft.Text("Bridgeborn", size=32, weight=ft.FontWeight.W_600),
                    body("Tap anywhere to enter", muted=True),
                ],
            )
        )

    async def enter(self) -> None:
        await self.host.go(self.host.entry())
