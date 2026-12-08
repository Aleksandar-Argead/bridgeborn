"""Zone list and the questlines inside one zone."""

from urllib.parse import quote

import flet as ft

from generator import GenerationError, generate_world
from models import XP_PER_LEVEL, Encounter, Session, Zone, npc_visit
from ui.debug import Scope, confirm_regenerate, run_regenerate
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
    SECONDARY_MUTED,
    SURFACE,
)
from ui.widgets import Click, bind, body, notice, screen
from ui.world import build_world

XP_SEGMENTS = 4
_STATUS_LABEL = {
    "in_progress": "? In Progress",
    "replay": "Replay",
}


class ZonesScreen:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.status: str | None = None
        self.error: str | None = None
        self.generating = False

    def build(self) -> ft.Control:
        session = self.host.session
        if session is None:
            return screen(body("No profile yet."))
        return build_world(
            session,
            self.status,
            self.error,
            self.generating,
            self.generate,
            self.open_zone,
            self._edit_profile,
            self._quests,
            self.ask_regenerate,
        )

    async def ask_regenerate(self) -> None:
        if self.generating:
            return
        session = self.host.session
        if session is None or session.world is None:
            return
        confirm_regenerate(self.host.page, self.regenerate)

    async def regenerate(self, scope: Scope) -> None:
        if self.generating:
            return
        session = self.host.session
        if session is None or session.world is None:
            return
        self.generating = True
        self.error = None
        self.status = "Regenerating…"
        self.host.refresh()

        async def on_status(text: str) -> None:
            self.status = text
            self.host.refresh()

        try:
            self.error = await run_regenerate(self.host, scope, on_status)
        finally:
            self.generating = False
            self.status = None
            self.host.refresh()

    async def generate(self) -> None:
        session = self.host.session
        if session is None or session.world is not None or self.generating:
            return
        self.generating = True
        self.status = "Asking Grok…"
        self.error = None
        self.host.refresh()
        try:
            world = await generate_world(session.profile)
        except GenerationError as exc:
            self.error = str(exc)
        else:
            session.world = world
            if not await self.host.save_session():
                session.world = None
                self.error = "The world came back, but this device did not save it."
            else:
                self.host.consider_preload()
        finally:
            self.generating = False
            self.status = None
        self.host.refresh()

    async def open_zone(self, zone_id: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            self.host.refresh()
            return
        try:
            zone = session.find_zone(zone_id)
        except KeyError:
            self.host.toast("That zone is not in this world.")
            return
        closed = session.closed_reason(zone_id)
        if closed:
            self.host.toast(closed)
            return
        await self.host.go(self.host.play(f"/zone/{zone_id}"))

    async def _edit_profile(self) -> None:
        await self.host.go(self.host.play("/profile"))

    async def _quests(self) -> None:
        session = self.host.session
        if session is None or session.world is None:
            self.host.toast("Generate a world to see its quests.")
            return
        await self.host.go(self.host.play("/quests"))


class ZoneScreen:
    """Everyone in one zone. A quest title opens that person."""

    def __init__(self, host: Host, zone_id: str) -> None:
        self.host = host
        self.zone_id = zone_id

    def build(self) -> ft.Control:
        found = self._zone()
        if found is None:
            return screen(body("That zone is not in this world."))
        session, zone = found
        encounters = session.encounters(zone.id)
        closed = session.closed_reason(zone.id)
        cards: list[ft.Control] = []
        if closed:
            cards.append(notice(closed))
        if not encounters:
            cards.append(
                ft.Text(
                    "Nobody is here.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                )
            )
        for encounter in encounters:
            cards.append(self._person(encounter, open_ok=closed is None))
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(session, zone),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=24),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=[
                            self._title(zone.name, len(encounters)),
                            *cards,
                        ],
                    ),
                ),
                self._nav(),
            ],
        )

    async def open_npc(self, name: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            await self.host.go(self.host.play(""))
            return
        try:
            zone = session.find_zone(self.zone_id)
        except KeyError:
            self.host.toast("That zone is not in this world.")
            return
        closed = session.closed_reason(zone.id)
        if closed:
            self.host.toast(closed)
            return
        if npc_visit(zone, name, session.progress) is None:
            self.host.toast("That person is not in this zone.")
            return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/npc/{quote(name, safe='')}")
        )

    async def open_questline(self, questline_id: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            await self.host.go(self.host.play(""))
            return
        try:
            zone, _ = session.find_questline(questline_id)
        except KeyError:
            self.host.toast("That questline is not in this world.")
            return
        closed = session.closed_reason(zone.id)
        if closed:
            self.host.toast(closed)
            return
        await self.host.go(self.host.play(f"/zone/{zone.id}/{questline_id}"))

    async def _back(self) -> None:
        await self.host.go(self.host.play(""))

    async def _hero(self) -> None:
        await self.host.go(self.host.play("/profile"))

    async def _open_quests(self) -> None:
        await self.host.go(self.host.play("/quests"))

    def _header(self, session: Session, zone: Zone) -> ft.Control:
        level = ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=8,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Text(
                f"Lv {session.progress.level}",
                size=12,
                color=ON_SURFACE,
            ),
        )
        title = ft.Column(
            spacing=0,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    f"Lv {zone.min_level}–{zone.max_level} Zone",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    zone.name,
                    size=14,
                    weight=ft.FontWeight.W_600,
                    color=ON_SURFACE,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
        )
        back = ft.IconButton(
            icon=ft.Icons.CHEVRON_LEFT,
            icon_size=22,
            icon_color=ON_SURFACE,
            tooltip="Back to the world",
            on_click=bind(self._back),
        )
        return ft.Container(
            bgcolor=SURFACE,
            padding=ft.Padding.only(left=4, right=12, top=4, bottom=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Container(
                                width=72,
                                alignment=ft.Alignment.CENTER_LEFT,
                                content=back,
                            ),
                            ft.Container(expand=True, content=title),
                            ft.Container(
                                width=72,
                                alignment=ft.Alignment.CENTER_RIGHT,
                                content=level,
                            ),
                        ],
                    ),
                    self._xp(session),
                ],
            ),
        )

    def _xp(self, session: Session) -> ft.Control:
        into = session.progress.xp % XP_PER_LEVEL
        span = XP_PER_LEVEL / XP_SEGMENTS
        bars: list[ft.Control] = []
        for index in range(XP_SEGMENTS):
            start = index * span
            radius = ft.BorderRadius.only(
                top_left=99 if index == 0 else 0,
                bottom_left=99 if index == 0 else 0,
                top_right=99 if index == XP_SEGMENTS - 1 else 0,
                bottom_right=99 if index == XP_SEGMENTS - 1 else 0,
            )
            if into >= start + span:
                color = SECONDARY
            elif into > start:
                color = SECONDARY_MUTED
            else:
                color = CONTAINER_HIGH
            bars.append(
                ft.Container(expand=True, height=8, border_radius=radius, bgcolor=color)
            )
        track = ft.Container(
            expand=True,
            height=12,
            border_radius=99,
            bgcolor=CONTAINER,
            padding=2,
            content=ft.Row(spacing=4, controls=bars),
        )
        label = ft.Text(
            f"{into} / {XP_PER_LEVEL} XP",
            size=11,
            color=ON_SURFACE_VARIANT,
        )
        return ft.Container(
            padding=ft.Padding.only(left=12, right=4),
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[track, label],
            ),
        )

    def _title(self, zone_name: str, nearby: int) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.BASELINE,
            controls=[
                ft.Text(
                    f"People in {zone_name}",
                    size=20,
                    weight=ft.FontWeight.W_600,
                    color=ON_SURFACE,
                    expand=True,
                ),
                ft.Text(f"{nearby} nearby", size=11, color=SECONDARY),
            ],
        )

    def _person(self, encounter: Encounter, *, open_ok: bool) -> ft.Control:
        primary = encounter.talks[0] if encounter.talks else None
        gives = any(point.kind == "quest" for point in encounter.talks)
        active = any(point.status == "in_progress" for point in encounter.talks)
        border = PRIMARY if active else OUTLINE_VARIANT
        if primary is None:
            mark: ft.Control = ft.Icon(
                ft.Icons.CHAT_BUBBLE_OUTLINE, size=18, color=ON_SURFACE_VARIANT
            )
            status, blurb = "Here", "Nothing to ask them yet."
            status_color = ON_SURFACE_VARIANT
        elif not gives:
            blurb = primary.blurb
            if active:
                mark = ft.Text(
                    "?",
                    size=16,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                )
                status, status_color = "Talk", PRIMARY
            else:
                mark = ft.Icon(
                    ft.Icons.CHAT_BUBBLE_OUTLINE, size=18, color=ON_SURFACE_VARIANT
                )
                status = "Replay" if primary.status == "replay" else ""
                status_color = ON_SURFACE_VARIANT
        else:
            mark = ft.Text(
                "?" if active else "!",
                size=16,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
            )
            status = _STATUS_LABEL.get(primary.status, "")
            blurb = primary.blurb
            status_color = PRIMARY if active else ON_SURFACE_VARIANT
        buttons = self._actions(encounter, open_ok=open_ok)
        badge = ft.Container(
            width=40,
            height=40,
            alignment=ft.Alignment.CENTER,
            border_radius=20,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, border),
            content=mark,
        )
        name_row: list[ft.Control] = [
            ft.Text(
                encounter.person,
                size=16,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
                expand=True,
            )
        ]
        if status:
            name_row.append(ft.Text(status, size=11, color=status_color))
        identity: list[ft.Control] = [
            badge,
            ft.Row(
                expand=True,
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=name_row,
            ),
        ]
        body: list[ft.Control] = [
            ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=identity,
            ),
            ft.Text(blurb, size=12, color=ON_SURFACE_VARIANT),
            *buttons,
        ]
        return ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, border),
            content=ft.Column(spacing=16, controls=body),
        )

    def _actions(self, encounter: Encounter, *, open_ok: bool) -> list[ft.Control]:
        """A quest title for each quest this person gives, then one Talk
        when they speak in a lesson of a quest they do not give.
        """

        buttons: list[ft.Control] = []
        talked = False
        for point in encounter.talks:
            if point.kind == "talk":
                if talked:
                    continue
                talked = True
                label = "Talk"
                active = any(
                    item.kind == "talk" and item.status == "in_progress"
                    for item in encounter.talks
                )
            else:
                label = point.label
                active = point.status == "in_progress"
            buttons.append(
                self._talk_button(
                    encounter.person,
                    label,
                    open_ok=open_ok,
                    active=active,
                )
            )
        return buttons

    def _talk_button(
        self, name: str, title: str, *, open_ok: bool, active: bool
    ) -> ft.Control:
        async def talk(_: ft.ControlEvent) -> None:
            await self.open_npc(name)

        return ft.Row(
            controls=[
                ft.OutlinedButton(
                    height=44,
                    expand=True,
                    disabled=not open_ok,
                    style=ft.ButtonStyle(
                        color=ON_SURFACE,
                        side=ft.BorderSide(1, OUTLINE if active else OUTLINE_VARIANT),
                        bgcolor=CONTAINER,
                        shape=ft.RoundedRectangleBorder(radius=8),
                        padding=ft.Padding.symmetric(horizontal=16),
                    ),
                    content=ft.Row(
                        tight=True,
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(
                                title,
                                size=14,
                                weight=ft.FontWeight.W_600,
                                color=ON_SURFACE,
                                expand=True,
                                max_lines=1,
                                no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Icon(
                                ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE
                            ),
                        ],
                    ),
                    on_click=talk if open_ok else None,
                )
            ]
        )

    def _nav(self) -> ft.Control:
        worlds = self._nav_item(
            ft.Icons.MAP, "Worlds", current=True, on_click=bind(self._back)
        )
        quests = self._nav_item(
            ft.Icons.ADJUST, "Quests", current=False, on_click=bind(self._open_quests)
        )
        hero = self._nav_item(
            ft.Icons.PERSON, "Hero", current=False, on_click=bind(self._hero)
        )
        return ft.Container(
            bgcolor=CONTAINER_LOW,
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(controls=[worlds, quests, hero]),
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
                    ft.Text(
                        label, size=11, weight=ft.FontWeight.W_600, color=color
                    ),
                ],
            ),
        )

    def _zone(self) -> tuple[Session, Zone] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            return session, session.find_zone(self.zone_id)
        except KeyError:
            return None
