"""Character. Fourth onboarding screen."""

import asyncio
import base64
import urllib.error
import urllib.request

import flet as ft

from models import portrait_url
from ui.host import Host
from ui.onboarding.parts import (
    GOAL,
    answer_field,
    remember,
    save_character,
    step_copy,
    step_error,
    step_footer,
    step_header,
    zone_preview,
)
from ui.theme import ON_SURFACE_VARIANT, PRIMARY


class CharacterScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        draft = self.host.draft
        middle: list[ft.Control] = [
            step_copy(
                "Step 4 · Hero",
                "Name your hero",
                "This character keeps this world. The others stay their own.",
            ),
            self._portrait(),
            answer_field(
                "Hero name",
                "Ada",
                draft.name,
                remember(self._set_name),
                multiline=False,
            ),
            zone_preview(draft.skills, draft.goal),
            ft.Text(
                "A portrait is generated from the name and saved with the character.",
                size=12,
                color=ON_SURFACE_VARIANT,
                text_align=ft.TextAlign.CENTER,
            ),
        ]
        bottom: list[ft.Control] = [
            step_error(draft.error),
            step_footer(3, on_back=self._back, on_next=self._next, last=True),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                step_header(4),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=middle,
                    ),
                ),
                ft.Column(spacing=8, controls=bottom),
            ],
        )

    def _portrait(self) -> ft.Control:
        return ft.Container(
            width=96,
            height=96,
            border_radius=48,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            border=ft.Border.all(1, PRIMARY),
            alignment=ft.Alignment.CENTER,
            content=ft.Image(
                src=portrait_url(self.host.draft.name),
                width=96,
                height=96,
                fit=ft.BoxFit.COVER,
            ),
        )

    def _set_name(self, value: str) -> None:
        self.host.draft.name = value

    async def _back(self) -> None:
        self.host.draft.error = None
        await self.host.go(GOAL)

    async def _next(self) -> None:
        draft = self.host.draft
        if not draft.name.strip():
            draft.error = "Name this character."
            self.host.refresh()
            return
        try:
            draft.avatar = await asyncio.to_thread(_portrait_data, draft.name)
        except OSError, urllib.error.URLError:
            draft.error = "The portrait could not be fetched. Try again."
            self.host.refresh()
            return
        message = await save_character(
            self.host, draft.name, draft.skills, draft.domain, draft.goal
        )
        if message:
            draft.error = message
            self.host.refresh()


def _portrait_data(name: str) -> str:
    request = urllib.request.Request(
        portrait_url(name), headers={"User-Agent": "Bridgeborn"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        data = response.read()
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
