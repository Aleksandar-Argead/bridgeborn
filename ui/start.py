"""Profile screen: skills, domain, and goal."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import PlayerProfile
from ui.widgets import Action, bind, body, heading, notice, primary_button, screen, text_button

SaveProfile = Callable[[str, str, str], Awaitable[str | None]]


def build_start(
    profile: PlayerProfile | None,
    error: str | None,
    on_save: SaveProfile,
    on_back: Action | None,
    on_clear: Action | None,
) -> ft.Control:
    skills = ft.TextField(
        label="Skills you have",
        hint_text="TypeScript, React",
        value=", ".join(profile.skills) if profile else "",
        text_size=16,
    )
    domain = ft.TextField(
        label="Domain you know",
        hint_text="Frontend web",
        value=profile.domain if profile else "",
        text_size=16,
    )
    goal = ft.TextField(
        label="Goal",
        hint_text="Learn enough Rust to ship a small service",
        value=profile.goal if profile else "",
        multiline=True,
        min_lines=2,
        max_lines=4,
        text_size=16,
    )
    error_text = notice(error or "")
    error_text.visible = bool(error)

    async def save(_: ft.ControlEvent) -> None:
        message = await on_save(skills.value, domain.value, goal.value)
        error_text.value = message or ""
        error_text.visible = bool(message)

    controls: list[ft.Control] = [
        heading("Bridgeborn"),
        body("A zone, a conversation, a miniboss. Then the next level."),
    ]
    if profile is not None:
        controls.append(body("Saving updates your profile. The world stays.", muted=True))
    controls.extend([skills, domain, goal, error_text])
    controls.append(
        primary_button("Save profile" if profile else "Enter the world", save)
    )
    if on_back is not None:
        controls.append(text_button("Back to zones", bind(on_back)))
    if on_clear is not None:
        controls.append(text_button("Clear the unreadable session", bind(on_clear)))
    return screen(*controls)
