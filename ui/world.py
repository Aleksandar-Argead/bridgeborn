"""World map: level, XP, and the zones the player can enter.

The zone screen itself lives in ``ui.zones``. This screen only lists zones and
hands an open one off.
"""

from collections.abc import Awaitable, Callable

import flet as ft

from models import XP_PER_LEVEL, Session, Zone, zone_skills
from ui.widgets import Action, bind

OpenZone = Callable[[str], Awaitable[None]]

SURFACE = "#0E0D0B"
SURFACE_LOW = "#151411"
SURFACE_CONTAINER = "#1C1B17"
SURFACE_HIGH = "#24221D"
ON_SURFACE = "#F2EFE9"
ON_SURFACE_VARIANT = "#A6A197"
PRIMARY = "#C9A465"
SECONDARY = "#5A9E94"
OUTLINE = "#787368"
OUTLINE_VARIANT = "#2C2A24"
ERROR = "#FFB4AB"

DISPLAY = "Instrument Sans"
MONO = "Source Code Pro"
XP_SEGMENTS = 4


def build_world(
    session: Session,
    status: str | None,
    error: str | None,
    generating: bool,
    on_generate: Action,
    on_open_zone: OpenZone,
    on_hero: Action,
    on_quests: Action,
    on_regenerate: Action | None = None,
) -> ft.Control:
    """World map matching the mobile layout: header, zone cards, bottom nav.

    Switching and deleting a character live on the character screen, not here.
    """
    progress = session.progress
    main_controls: list[ft.Control] = [
        _eyebrow("World Map"),
        _display(session.world.title if session.world else "The road ahead"),
    ]
    if status:
        main_controls.append(_body(status, muted=True))
    if error:
        main_controls.append(_body(error, color=ERROR))

    if session.world is None:
        main_controls.append(
            _body(
                "No zones yet. Generation asks Grok for a world and stops if that call fails.",
                muted=True,
            )
        )
        main_controls.append(
            _wide_button(
                "Generate world",
                bind(on_generate),
                emphasized=True,
                disabled=generating,
            )
        )
    else:
        active_id = _active_zone_id(session)
        main_controls.append(
            ft.Column(
                spacing=16,
                controls=[
                    _zone_card(zone, progress.level, zone.id == active_id, session, on_open_zone)
                    for zone in session.world.zones
                ],
            )
        )
        if on_regenerate is not None:
            main_controls.append(
                _wide_button(
                    "Debug: regenerate",
                    bind(on_regenerate),
                    emphasized=False,
                    disabled=generating,
                )
            )

    return ft.Column(
        expand=True,
        spacing=0,
        controls=[
            _header(progress.level, progress.xp),
            ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=16,
                controls=[
                    ft.Container(
                        padding=ft.Padding.only(left=16, right=16, top=24, bottom=24),
                        content=ft.Column(spacing=16, controls=main_controls),
                    )
                ],
            ),
            _bottom_nav(on_quests, on_hero),
        ],
    )


def _header(level: int, xp: int) -> ft.Control:
    into_level = xp % XP_PER_LEVEL
    return ft.Container(
        bgcolor=SURFACE,
        border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
        padding=ft.Padding.symmetric(horizontal=16, vertical=8),
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Row(
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Container(
                                    width=32,
                                    height=32,
                                    border_radius=8,
                                    bgcolor=SURFACE_CONTAINER,
                                    border=ft.Border.all(1, OUTLINE_VARIANT),
                                    alignment=ft.Alignment.CENTER,
                                    content=ft.Icon(ft.Icons.SHIELD, size=18, color=PRIMARY),
                                ),
                                ft.Text(
                                    "Bridgeborn",
                                    size=16,
                                    weight=ft.FontWeight.W_600,
                                    color=ON_SURFACE,
                                    font_family=DISPLAY,
                                ),
                            ],
                        ),
                        _chip(f"Lv {level}", color=ON_SURFACE),
                    ],
                ),
                ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        _xp_bar(into_level),
                        ft.Text(
                            f"{into_level} / {XP_PER_LEVEL} XP",
                            size=11,
                            weight=ft.FontWeight.W_500,
                            color=ON_SURFACE_VARIANT,
                            font_family=MONO,
                        ),
                    ],
                ),
            ],
        ),
    )


def _xp_bar(into_level: int) -> ft.Control:
    filled = into_level / XP_PER_LEVEL * XP_SEGMENTS
    full_segments = int(filled)
    partial = full_segments if filled - full_segments > 0 else None
    segments: list[ft.Control] = []
    for index in range(XP_SEGMENTS):
        if index < full_segments:
            color = SECONDARY
        elif index == partial:
            color = ft.Colors.with_opacity(0.4, SECONDARY)
        else:
            color = SURFACE_HIGH
        segments.append(
            ft.Container(
                expand=True,
                bgcolor=color,
                border_radius=_segment_radius(index),
            )
        )
    return ft.Container(
        expand=True,
        height=10,
        border_radius=99,
        bgcolor=SURFACE_CONTAINER,
        padding=2,
        content=ft.Semantics(
            label=f"Player XP, {into_level} of {XP_PER_LEVEL}",
            content=ft.Row(
                expand=True,
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=segments,
            ),
        ),
    )


def _segment_radius(index: int) -> ft.BorderRadius:
    if index == 0:
        return ft.BorderRadius.only(top_left=99, bottom_left=99, top_right=0, bottom_right=0)
    if index == XP_SEGMENTS - 1:
        return ft.BorderRadius.only(top_left=0, bottom_left=0, top_right=99, bottom_right=99)
    return ft.BorderRadius.all(0)


def _zone_card(
    zone: Zone,
    level: int,
    active: bool,
    session: Session,
    on_open_zone: OpenZone,
) -> ft.Control:
    open_ok = session.closed_reason(zone.id) is None
    done = sum(
        questline.id in session.progress.completed_questline_ids
        for questline in zone.questlines
    )
    total = len(zone.questlines)
    border = PRIMARY if active else OUTLINE_VARIANT

    async def open_zone(_: ft.ControlEvent) -> None:
        await on_open_zone(zone.id)

    header_right: ft.Control
    if open_ok:
        header_right = ft.Text(
            f"{done} / {total} quests",
            size=11,
            weight=ft.FontWeight.W_500,
            color=SECONDARY if active else ON_SURFACE_VARIANT,
            font_family=MONO,
        )
    else:
        header_right = _lock_chip(_lock_label(session, zone, level))

    controls: list[ft.Control] = [
        ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                _chip(
                    f"Lv {zone.min_level}\u2013{zone.max_level}",
                    color=PRIMARY if active else ON_SURFACE,
                ),
                header_right,
            ],
        ),
    ]
    taught = zone_skills(zone)
    if taught:
        controls.append(
            ft.Text(
                ", ".join(taught),
                size=12,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
                font_family=DISPLAY,
            )
        )
    controls.extend(
        [
            ft.Text(
                zone.name,
                size=20,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
                font_family=DISPLAY,
            ),
            _body(zone.description, muted=True, size=14 if open_ok else 12),
        ]
    )
    if open_ok:
        controls.append(
            _wide_button("Enter Zone", open_zone, emphasized=active, trailing=active)
        )

    return ft.Container(
        padding=16,
        border_radius=16,
        bgcolor=SURFACE_LOW,
        border=ft.Border.all(1, border),
        content=ft.Column(spacing=12 if open_ok else 8, controls=controls),
    )


def _lock_label(session: Session, zone: Zone, level: int) -> str:
    reason = session.closed_reason(zone.id) or ""
    if reason.startswith("Finish "):
        previous = reason.removeprefix("Finish ").split(" to open ", 1)[0]
        return f"Finish {previous}"
    if level < zone.min_level:
        return f"Requires Lv {zone.min_level}"
    return f"Up to Lv {zone.max_level}"


def _lock_chip(label: str) -> ft.Control:
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=10, vertical=2),
        border_radius=8,
        bgcolor=SURFACE_CONTAINER,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        content=ft.Row(
            spacing=4,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.LOCK, size=14, color=PRIMARY),
                ft.Text(
                    label,
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                    font_family=DISPLAY,
                ),
            ],
        ),
    )


def _active_zone_id(session: Session) -> str | None:
    """The open zone still in progress, or the first open zone if all are cleared."""
    if session.world is None:
        return None
    allowed = [
        zone for zone in session.world.zones if session.closed_reason(zone.id) is None
    ]
    for zone in allowed:
        if any(
            questline.id not in session.progress.completed_questline_ids
            for questline in zone.questlines
        ):
            return zone.id
    return allowed[0].id if allowed else None


def _bottom_nav(on_quests: Action, on_hero: Action) -> ft.Control:
    return ft.Container(
        bgcolor=SURFACE_LOW,
        border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
        padding=ft.Padding.symmetric(horizontal=16, vertical=8),
        content=ft.Row(
            controls=[
                _nav_item(ft.Icons.MAP, "Worlds", selected=True, on_click=None),
                _nav_item(ft.Icons.ADJUST, "Quests", selected=False, on_click=bind(on_quests)),
                _nav_item(ft.Icons.PERSON, "Hero", selected=False, on_click=bind(on_hero)),
            ],
        ),
    )


def _nav_item(
    icon: ft.IconData,
    label: str,
    *,
    selected: bool,
    on_click: Callable[[ft.ControlEvent], Awaitable[None]] | None,
) -> ft.Control:
    color = PRIMARY if selected else ON_SURFACE_VARIANT
    return ft.Container(
        expand=True,
        on_click=on_click,
        padding=ft.Padding.symmetric(vertical=4),
        content=ft.Column(
            spacing=2,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(icon, size=22, color=color),
                ft.Text(
                    label,
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=color,
                    font_family=DISPLAY,
                ),
            ],
        ),
    )


def _wide_button(
    label: str,
    on_click: Callable[[ft.ControlEvent], Awaitable[None] | None],
    *,
    emphasized: bool,
    trailing: bool = False,
    disabled: bool = False,
) -> ft.Control:
    color = ON_SURFACE if not disabled else ON_SURFACE_VARIANT
    controls: list[ft.Control] = [
        ft.Text(
            label,
            size=14,
            weight=ft.FontWeight.W_600,
            color=color,
            font_family=DISPLAY,
        )
    ]
    if trailing:
        controls.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=color))
    return ft.Container(
        on_click=None if disabled else on_click,
        disabled=disabled,
        border=ft.Border.all(1, OUTLINE if emphasized else OUTLINE_VARIANT),
        border_radius=8,
        bgcolor=SURFACE_CONTAINER,
        padding=ft.Padding.symmetric(horizontal=16, vertical=14),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=4,
            controls=controls,
        ),
    )


def _chip(label: str, *, color: str) -> ft.Control:
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
        border_radius=8,
        bgcolor=SURFACE_CONTAINER,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        content=ft.Text(
            label,
            size=11,
            weight=ft.FontWeight.W_500,
            color=color,
            font_family=MONO,
        ),
    )


def _eyebrow(text: str) -> ft.Text:
    return ft.Text(
        text.upper(),
        size=11,
        weight=ft.FontWeight.W_600,
        color=PRIMARY,
        font_family=DISPLAY,
        style=ft.TextStyle(letter_spacing=1.2),
    )


def _display(text: str) -> ft.Text:
    return ft.Text(
        text,
        size=30,
        weight=ft.FontWeight.W_700,
        color=ON_SURFACE,
        font_family=DISPLAY,
    )


def _body(
    text: str,
    *,
    muted: bool = False,
    size: int = 14,
    color: str | None = None,
) -> ft.Text:
    return ft.Text(
        text,
        size=size,
        selectable=True,
        color=color or (ON_SURFACE_VARIANT if muted else ON_SURFACE),
        font_family=DISPLAY,
    )
