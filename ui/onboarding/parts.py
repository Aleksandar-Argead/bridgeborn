"""Reusable pieces for the onboarding screens.

A screen composes these. It does not inherit a base screen.
"""

from collections.abc import Awaitable, Callable

import flet as ft
from pydantic import ValidationError

from models import KnownSkill, PlayerProfile
from ui.host import Host
from ui.theme import (
    CONTAINER,
    CONTAINER_HIGH,
    CONTAINER_LOW,
    ON_SURFACE,
    ON_SURFACE_VARIANT,
    OUTLINE,
    OUTLINE_VARIANT,
    PRIMARY,
    SECONDARY,
    SURFACE,
)
from ui.widgets import notice

STEPS = 5
STACK = "/onboarding"
DOMAIN = "/onboarding/domain"
GOAL = "/onboarding/goal"
LACK = "/onboarding/lack"
CHARACTER = "/onboarding/character"
ROUTES = (STACK, DOMAIN, GOAL, LACK, CHARACTER)


def step_error(message: str | None) -> ft.Control:
    if not message:
        return ft.Container()
    return notice(message)


def step_header(step: int) -> ft.Control:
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
        ft.Text("Bridgeborn", size=16, weight=ft.FontWeight.W_600, color=ON_SURFACE),
    ]
    sides: list[ft.Control] = [
        ft.Row(spacing=8, controls=mark),
        ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=8,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Text(f"Step {step} of {STEPS}", size=12, color=ON_SURFACE),
        ),
    ]
    return ft.Container(
        bgcolor=SURFACE,
        padding=ft.Padding.only(left=16, right=16, top=12, bottom=12),
        border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
        content=ft.Column(
            spacing=12,
            controls=[
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=sides),
                step_bar(step),
            ],
        ),
    )


def step_bar(step: int) -> ft.Control:
    bars: list[ft.Control] = []
    for index in range(STEPS):
        radius = ft.BorderRadius.only(
            top_left=99 if index == 0 else 0,
            bottom_left=99 if index == 0 else 0,
            top_right=99 if index == STEPS - 1 else 0,
            bottom_right=99 if index == STEPS - 1 else 0,
        )
        bars.append(
            ft.Container(
                expand=True,
                height=8,
                border_radius=radius,
                bgcolor=SECONDARY if index < step else CONTAINER_HIGH,
            )
        )
    return ft.Row(spacing=6, controls=bars)


def step_copy(eyebrow: str, title: str, summary: str) -> ft.Control:
    return ft.Column(
        spacing=6,
        controls=[
            ft.Text(title, size=30, weight=ft.FontWeight.W_700, color=ON_SURFACE),
            ft.Text(summary, size=14, color=ON_SURFACE_VARIANT),
        ],
    )


def answer_field(
    label: str,
    hint: str,
    value: str,
    on_change: Callable[[ft.Event[ft.TextField]], None],
    *,
    multiline: bool = True,
) -> ft.Control:
    return ft.Container(
        padding=16,
        border_radius=12,
        bgcolor=CONTAINER_LOW,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        content=ft.TextField(
            label=label,
            hint_text=hint,
            value=value,
            multiline=multiline,
            min_lines=4 if multiline else 1,
            max_lines=6 if multiline else 1,
            text_size=14,
            border={
                ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, OUTLINE_VARIANT)
                ),
                ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                    side=ft.BorderSide(1, PRIMARY)
                ),
            },
            bgcolor=CONTAINER,
            color=ON_SURFACE,
            label_style=ft.TextStyle(color=PRIMARY, size=12),
            on_change=on_change,
        ),
    )


def chip(
    label: str,
    on_click: Callable[[], Awaitable[None]],
    *,
    disabled: bool = False,
) -> ft.Control:
    return ft.OutlinedButton(
        content=ft.Text(label, size=12, color=ON_SURFACE),
        height=36,
        disabled=disabled,
        style=ft.ButtonStyle(
            side=ft.BorderSide(1, OUTLINE_VARIANT),
            bgcolor=CONTAINER,
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
        ),
        on_click=on_click,
    )


def chip_row(chips: list[ft.Control], *, caption: str | None = None) -> ft.Control:
    controls: list[ft.Control] = []
    if caption:
        controls.append(ft.Text(caption, size=12, color=ON_SURFACE_VARIANT))
    controls.append(ft.Row(wrap=True, spacing=8, run_spacing=8, controls=chips))
    return ft.Column(spacing=8, controls=controls)


def zone_preview(skills: list[KnownSkill], goal: str) -> ft.Control:
    origin = skills[0].name if skills else "your current stack"
    target = goal.strip() or "your goal"
    return ft.Container(
        padding=12,
        border_radius=8,
        bgcolor=CONTAINER,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        content=ft.Column(
            spacing=4,
            controls=[
                ft.Text(
                    "ZONE PREVIEW", size=11, weight=ft.FontWeight.W_600, color=SECONDARY
                ),
                ft.Text(
                    f"Bridge: {origin} → {target}", size=12, color=ON_SURFACE_VARIANT
                ),
            ],
        ),
    )


def step_footer(
    step: int,
    *,
    on_back: Callable[[], Awaitable[None]],
    on_next: Callable[[], Awaitable[None]],
    last: bool = False,
    next_disabled: bool = False,
    back_disabled: bool | None = None,
) -> ft.Control:
    dots: list[ft.Control] = [
        ft.Container(
            width=8,
            height=8,
            border_radius=4,
            bgcolor=PRIMARY if index == step else CONTAINER_HIGH,
        )
        for index in range(STEPS)
    ]
    sides: list[ft.Control] = [
        ft.OutlinedButton(
            content=ft.Row(
                spacing=4,
                controls=[
                    ft.Icon(ft.Icons.CHEVRON_LEFT, size=18, color=ON_SURFACE),
                    ft.Text("Back", size=14, weight=ft.FontWeight.W_600),
                ],
            ),
            height=44,
            disabled=(step == 0) if back_disabled is None else back_disabled,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE_VARIANT),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            on_click=on_back,
        ),
        ft.Row(spacing=6, controls=dots),
        ft.OutlinedButton(
            content=ft.Row(
                spacing=4,
                controls=[
                    ft.Text(
                        "Begin Journey" if last else "Next",
                        size=14,
                        weight=ft.FontWeight.W_600,
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE),
                ],
            ),
            height=44,
            disabled=next_disabled,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            on_click=on_next,
        ),
    ]
    return ft.Container(
        bgcolor=CONTAINER_LOW,
        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
        border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
        content=ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=sides),
    )


def remember(setter: Callable[[str], None]) -> Callable[[ft.Event[ft.TextField]], None]:
    def on_change(event: ft.Event[ft.TextField]) -> None:
        setter(event.control.value or "")

    return on_change


async def save_character(
    host: Host,
    name_raw: str,
    skills: list[KnownSkill],
    domain: str,
    experience: str,
    goal: str,
) -> str | None:
    draft = host.draft
    draft.name = name_raw.strip()
    draft.skills = list(skills)
    draft.domain = domain.strip()
    draft.experience = experience.strip()
    draft.goal = goal.strip()
    if (
        not draft.skills
        or not draft.domain
        or not draft.experience
        or not draft.goal
        or not draft.name
    ):
        return (
            "Name the character, then enter a skill, experience, a domain, and a goal."
        )
    try:
        profile = PlayerProfile(
            skills=draft.skills,
            domain=draft.domain,
            experience=draft.experience,
            goal=draft.goal,
            gaps=draft.gaps,
        )
    except ValidationError:
        return "That profile is missing something. Check the fields."
    host.roster.add(draft.name, profile)
    if not await host.save_session():
        host.roster.remove(host.roster.active_id or "")
        return "This device did not save the character."
    draft.clear()
    await host.go(host.play(""))
    return None
