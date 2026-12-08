"""Character settings. The Hero tab.

Name belongs to the open character and can change. Skills, experience, domain,
and goal are fixed after onboarding. The world was forged from the skill names,
the domain, and the goal. The portrait is loaded from a DiceBear URL, not
stored on the character. Saving updates the name and leaves the profile and
the world alone. Switching characters leaves this screen for the roster.
"""

import flet as ft

from models import KnownSkill, portrait_url
from ui.host import Host
from ui.theme import (
    CONTAINER,
    CONTAINER_LOW,
    ON_SURFACE,
    ON_SURFACE_VARIANT,
    OUTLINE,
    OUTLINE_VARIANT,
    PRIMARY,
    SECONDARY,
)
from ui.widgets import Click, bind

ERROR = "#FFB4AB"
PORTRAITS = (
    ("Aldric", portrait_url("Aldric")),
    ("Seren", portrait_url("Seren")),
    ("Kaelen", portrait_url("Kaelen")),
)


class StartScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.load_error = load_error
        self.picked: str | None = None
        self.preview = ft.Image(src="", width=64, height=64, fit=ft.BoxFit.COVER)
        self.choices: list[ft.Container] = []
        self.status = ft.Text(
            "Only the name is saved. Skills, experience, domain, and goal stay fixed.",
            size=12,
            color=ON_SURFACE_VARIANT,
            text_align=ft.TextAlign.CENTER,
        )

    def build(self) -> ft.Control:
        character = self.host.roster.active() if self.host.session else None
        profile = character.session.profile if character else None
        current = character.portrait() if character else portrait_url("hero")
        shown = self.picked or current
        self.preview.src = shown
        name = self._input(character.name if character else "", multiline=False)
        domain = profile.domain if profile else ""
        experience = profile.experience if profile else ""
        skills = profile.skills if profile else []
        goal = profile.goal if profile else ""
        if self.load_error:
            self.status.value = self.load_error
            self.status.color = ERROR

        async def save(_: ft.ControlEvent) -> None:
            message = await self.save_profile(name.value or "")
            self._set_status(
                message or "Character profile updated.",
                color=ERROR if message else SECONDARY,
            )

        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=24),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=24,
                        controls=[
                            self._title(),
                            self._identity(name, shown),
                            self._path(domain, experience, skills, goal),
                            self._actions(save),
                        ],
                    ),
                ),
                self._nav(),
            ],
        )

    async def save_profile(self, name_raw: str) -> str | None:
        name = name_raw.strip()
        if not name:
            return "Name the character."
        character = self.host.roster.active()
        if self.host.session is None or character is None:
            return "That character is no longer on this device."
        character.name = name
        if not await self.host.save_session():
            return "This device did not save the character."
        self.load_error = None
        return None

    async def _worlds(self) -> None:
        await self.host.go(self.host.play(""))

    async def _quests(self) -> None:
        session = self.host.session
        if session is None or session.world is None:
            self.host.toast("Generate a world to see its quests.")
            return
        await self.host.go(self.host.play("/quests"))

    async def _switch(self) -> None:
        await self.host.go("/characters")

    def _title(self) -> ft.Control:
        return ft.Column(
            spacing=4,
            controls=[
                ft.Text(
                    "HERO PROFILE",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                ),
                ft.Text(
                    "Character Settings",
                    size=30,
                    weight=ft.FontWeight.W_700,
                    color=ON_SURFACE,
                ),
            ],
        )

    def _identity(self, name: ft.TextField, shown: str) -> ft.Control:
        self.choices = [
            self._portrait_choice(label, url, selected=url == shown)
            for label, url in PORTRAITS
        ]
        return self._card(
            ft.Row(
                spacing=16,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(
                        width=64,
                        height=64,
                        border_radius=32,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        border=ft.Border.all(1, PRIMARY),
                        content=self.preview,
                    ),
                    ft.Column(
                        spacing=4,
                        expand=True,
                        controls=[
                            ft.Text(
                                "Avatar Photo",
                                size=11,
                                weight=ft.FontWeight.W_600,
                                color=ON_SURFACE_VARIANT,
                            ),
                            ft.Row(spacing=8, controls=list(self.choices)),
                        ],
                    ),
                ],
            ),
            self._labeled("Character Name", name),
        )

    def _portrait_choice(self, label: str, url: str, *, selected: bool) -> ft.Container:
        async def pick(_: ft.ControlEvent) -> None:
            self.picked = url
            self.preview.src = url
            for choice, (_, choice_url) in zip(self.choices, PORTRAITS, strict=True):
                choice.border = ft.Border.all(
                    1, PRIMARY if choice_url == url else OUTLINE_VARIANT
                )
                if choice.page is not None:
                    choice.update()
            if self.preview.page is not None:
                self.preview.update()

        return ft.Container(
            width=36,
            height=36,
            padding=2,
            border_radius=18,
            border=ft.Border.all(1, PRIMARY if selected else OUTLINE_VARIANT),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            on_click=pick,
            tooltip=f"Select {label} avatar",
            content=ft.Image(src=url, width=32, height=32, fit=ft.BoxFit.COVER),
        )

    def _path(
        self, domain: str, experience: str, skills: list[KnownSkill], goal: str
    ) -> ft.Control:
        return self._card(
            self._fixed("Current Domain", domain),
            self._fixed("Experience", experience),
            self._skills(skills),
            self._fixed("Target Goal", goal),
        )

    def _skills(self, skills: list[KnownSkill]) -> ft.Control:
        lines: list[ft.Control] = [
            ft.Text(
                "Current Skills",
                size=12,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
            )
        ]
        if not skills:
            lines.append(ft.Text("-", size=14, color=ON_SURFACE))
        else:
            lines.extend(
                ft.Text(f"{skill.name} · {skill.level}", size=14, color=ON_SURFACE)
                for skill in skills
            )
        return ft.Column(spacing=4, controls=lines)

    def _actions(self, save: Click) -> ft.Control:
        return ft.Column(
            spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                self._button("Save Changes", save, emphasized=True),
                self._button("Switch Character", bind(self._switch), emphasized=False),
                self.status,
            ],
        )

    def _nav(self) -> ft.Control:
        return ft.Container(
            bgcolor=CONTAINER_LOW,
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                controls=[
                    self._nav_item(
                        ft.Icons.MAP, "Worlds", current=False, on_click=bind(self._worlds)
                    ),
                    self._nav_item(
                        ft.Icons.ADJUST,
                        "Quests",
                        current=False,
                        on_click=bind(self._quests),
                    ),
                    self._nav_item(
                        ft.Icons.PERSON, "Hero", current=True, on_click=None
                    ),
                ]
            ),
        )

    def _nav_item(
        self,
        icon: ft.IconData,
        label: str,
        *,
        current: bool,
        on_click: Click | None,
    ) -> ft.Control:
        color = PRIMARY if current else ON_SURFACE_VARIANT
        return ft.Container(
            expand=True,
            on_click=on_click,
            padding=ft.Padding.symmetric(vertical=4),
            content=ft.Column(
                spacing=2,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(icon, size=22, color=color),
                    ft.Text(label, size=11, weight=ft.FontWeight.W_600, color=color),
                ],
            ),
        )

    def _card(self, *controls: ft.Control) -> ft.Control:
        return ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Column(spacing=16, controls=list(controls)),
        )

    def _labeled(self, label: str, field: ft.TextField) -> ft.Control:
        return ft.Column(
            spacing=4,
            controls=[
                ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=PRIMARY),
                field,
            ],
        )

    def _fixed(self, label: str, value: str) -> ft.Control:
        return ft.Column(
            spacing=4,
            controls=[
                ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=PRIMARY),
                ft.Text(value or "-", size=14, color=ON_SURFACE),
            ],
        )

    def _input(self, value: str, *, multiline: bool = True) -> ft.TextField:
        return ft.TextField(
            value=value,
            multiline=multiline,
            min_lines=2 if multiline else 1,
            max_lines=4 if multiline else 1,
            text_size=14,
            color=ON_SURFACE,
            bgcolor=CONTAINER,
            border_radius=8,
            content_padding=ft.Padding.symmetric(horizontal=14, vertical=10),
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, OUTLINE_VARIANT)
                ),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, PRIMARY)
                ),
            },
        )

    def _button(self, label: str, on_click: Click, *, emphasized: bool) -> ft.Control:
        return ft.Container(
            on_click=on_click,
            border=ft.Border.all(1, OUTLINE if emphasized else OUTLINE_VARIANT),
            border_radius=8,
            bgcolor=CONTAINER,
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Text(
                        label, size=14, weight=ft.FontWeight.W_600, color=ON_SURFACE
                    )
                ],
            ),
        )

    def _set_status(self, message: str, *, color: str) -> None:
        self.status.value = message
        self.status.color = color
        if self.status.page is not None:
            self.status.update()
