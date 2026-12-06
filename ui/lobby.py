"""The first screen. It reads the save, then opens the route that was waiting."""

import flet as ft

from ui.host import Host
from ui.widgets import body, screen


class LobbyScreen:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.opening = False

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
                    body(
                        "Opening your save…"
                        if self.opening
                        else "Tap anywhere to enter",
                        muted=True,
                    ),
                ],
            )
        )

    async def enter(self) -> None:
        if self.opening:
            return
        self.opening = True
        self.host.refresh()
        if not self.host.roster_ready():
            await self.host.load_roster()
        waiting = self.host.path()
        await self.host.go(self.host.entry() if waiting == "/" else waiting)
