"""Zone list and the questlines inside one zone."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import Session, Zone
from ui.widgets import Action, bind, body, card, heading, notice, primary_button, screen, text_button

OpenZone = Callable[[str], Awaitable[None]]
OpenQuestline = Callable[[str], Awaitable[None]]


def build_zones(
    session: Session,
    status: str | None,
    error: str | None,
    generating: bool,
    on_generate: Action,
    on_open_zone: OpenZone,
    on_edit_profile: Action,
    on_clear: Action,
) -> ft.Control:
    profile = session.profile
    progress = session.progress
    controls: list[ft.Control] = [
        heading(session.world.title if session.world else "The road ahead"),
        body(
            f"Level {progress.level} · {progress.xp} XP · "
            f"{session.xp_to_next_level()} XP to the next level"
        ),
        body(
            f"From {profile.domain} toward {profile.goal}. "
            f"Skills: {', '.join(profile.skills)}.",
            muted=True,
        ),
    ]
    if status:
        controls.append(body(status))
    if error:
        controls.append(notice(error))

    if session.world is None:
        controls.append(
            body("No zones yet. Generation asks Grok for a world and stops if that call fails.")
        )
        controls.append(
            primary_button(
                "Generate world",
                bind(on_generate),
                disabled=generating,
            )
        )
    else:
        for zone in session.world.zones:
            controls.append(_zone_card(zone, progress.level, on_open_zone))

    controls.append(text_button("Edit profile", bind(on_edit_profile)))
    controls.append(text_button("Start over", bind(on_clear)))
    return screen(*controls)


def build_zone_detail(
    session: Session,
    zone: Zone,
    on_open_questline: OpenQuestline,
    on_back: Action,
) -> ft.Control:
    controls: list[ft.Control] = [
        heading(zone.name),
        body(zone.description),
        body(
            f"Level {zone.min_level}–{zone.max_level}",
            muted=True,
        ),
    ]
    if not zone.allows(session.progress.level):
        controls.append(
            notice(
                f"Your level is {session.progress.level}. "
                f"This zone opens from {zone.min_level} to {zone.max_level}."
            )
        )
    for questline in zone.questlines:
        done = questline.id in session.progress.completed_questline_ids
        status = "Cleared" if done else "Open"

        async def open_questline(_: ft.ControlEvent, questline_id: str = questline.id) -> None:
            await on_open_questline(questline_id)

        controls.append(
            card(
                ft.Text(questline.title, size=20, weight=ft.FontWeight.W_600),
                body(questline.summary),
                body(status, muted=True),
                on_click=open_questline if zone.allows(session.progress.level) else None,
            )
        )
    controls.append(text_button("Back to zones", bind(on_back)))
    return screen(*controls)


def _zone_card(zone: Zone, level: int, on_open_zone: OpenZone) -> ft.Control:
    open_ok = zone.allows(level)
    status = (
        f"{len(zone.questlines)} questlines"
        if open_ok
        else f"Locked · level {zone.min_level}–{zone.max_level}"
    )

    async def open_zone(_: ft.ControlEvent) -> None:
        await on_open_zone(zone.id)

    tile = card(
        ft.Text(zone.name, size=20, weight=ft.FontWeight.W_600),
        body(zone.description),
        body(f"Level {zone.min_level}–{zone.max_level} · {status}", muted=True),
        on_click=open_zone if open_ok else None,
    )
    if not open_ok:
        tile.opacity = 0.55
    return tile
