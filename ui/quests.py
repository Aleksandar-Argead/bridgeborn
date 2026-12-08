"""The quest log: quests this character has picked up, plus ones still on offer.

The header names the next zone on the road. A zone is done when every one of
its quests is cleared. Rows stay grouped by zone, in that order. Change the
road opens the saved gaps. It does not write anything by itself.

A picked-up quest is in progress or cleared, and can be continued or reviewed.
A quest you can still take is shown at half opacity. It does not open the zone.
It only says who offers it, and where. Quests in a shut zone stay off this list.
"""

import flet as ft

from models import (
    XP_PER_LEVEL,
    NpcStep,
    QuestRecord,
    Session,
    Zone,
    next_road_step,
    quest_log,
    quest_step,
    zone_skills,
)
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
from ui.widgets import Click, bind

XP_SEGMENTS = 4
_STATUS = {
    "in_progress": "In progress",
    "available": "Ready",
    "named": "Ready",
    "cleared": "Cleared",
}
_PICKED_UP = frozenset({"in_progress", "cleared"})


def _shown(records: list[QuestRecord]) -> list[QuestRecord]:
    """Picked-up quests, then ones you can take in a zone that is already open."""

    return [
        record
        for record in records
        if record.status in _PICKED_UP or record.closed is None
    ]


def _pickup_line(record: QuestRecord) -> str:
    # voices() lists the giver first. Later names only speak in the lessons.
    giver = record.speakers[0] if record.speakers else ""
    if giver:
        return f"Pick up from {giver} in {record.zone_name}."
    return f"Pick up in {record.zone_name}."


class QuestsScreen:
    def __init__(self, host: Host) -> None:
        self.host = host

    def build(self) -> ft.Control:
        session = self.host.session
        if session is None or session.world is None:
            return ft.Column(
                controls=[
                    ft.Text(
                        "No world yet.",
                        size=16,
                        color=ON_SURFACE_VARIANT,
                    )
                ]
            )
        records = _shown(quest_log(session))
        cleared = sum(record.status == "cleared" for record in records)
        earned = sum(record.earned_xp for record in records)
        sections = self._sections(session, records)
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(session),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=24),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=[
                            self._summary(cleared, len(records), earned),
                            self._change_road(),
                            *sections,
                        ],
                    ),
                ),
                self._nav(),
            ],
        )

    async def open_quest(self, questline_id: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            await self.host.go(self.host.play(""))
            return
        record = next(
            (item for item in quest_log(session) if item.questline_id == questline_id),
            None,
        )
        if record is None:
            self.host.toast("That quest is not in this world.")
            return
        if record.status not in {"in_progress", "cleared"}:
            if record.closed:
                self.host.toast(record.closed)
            else:
                self.host.toast(_pickup_line(record))
            return
        try:
            _, quest = session.find_questline(questline_id)
        except KeyError:
            self.host.toast("That quest is not in this world.")
            return
        step = quest_step(quest, session.progress)
        if record.status != "in_progress":
            step = NpcStep("questline")
        await self.host.go(self.host.play(self._route(record, step)))

    async def _worlds(self) -> None:
        await self.host.go(self.host.play(""))

    async def _hero(self) -> None:
        await self.host.go(self.host.play("/profile"))

    async def _open_road(self) -> None:
        await self.host.go(self.host.play("/quests/road"))

    def _route(self, record: QuestRecord, step: NpcStep) -> str:
        base = f"/zone/{record.zone_id}/{record.questline_id}"
        if step.kind == "dialog":
            return f"{base}/dialog/{step.index}"
        if step.kind == "boss":
            return f"{base}/boss"
        return base

    def _header(self, session: Session) -> ft.Control:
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
        return ft.Container(
            bgcolor=SURFACE,
            padding=ft.Padding.only(left=16, right=12, top=12, bottom=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(
                                "Quests",
                                size=20,
                                weight=ft.FontWeight.W_600,
                                color=ON_SURFACE,
                            ),
                            level,
                        ],
                    ),
                    ft.Text(
                        next_road_step(session.world, session.progress)
                        if session.world is not None
                        else "",
                        size=14,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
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
        return ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    expand=True,
                    height=12,
                    border_radius=99,
                    bgcolor=CONTAINER,
                    padding=2,
                    content=ft.Row(spacing=4, controls=bars),
                ),
                ft.Text(
                    f"{into} / {XP_PER_LEVEL} XP",
                    size=11,
                    color=ON_SURFACE_VARIANT,
                ),
            ],
        )

    def _summary(self, cleared: int, total: int, earned: int) -> ft.Control:
        noun = "quest" if total == 1 else "quests"
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text(
                    f"{cleared} of {total} {noun} cleared",
                    size=14,
                    weight=ft.FontWeight.W_600,
                    color=ON_SURFACE,
                    expand=True,
                ),
                ft.Text(f"{earned} XP earned", size=12, color=SECONDARY),
            ],
        )

    def _change_road(self) -> ft.Control:
        return ft.OutlinedButton(
            height=44,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            content=ft.Text(
                "Change the road",
                size=14,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            ),
            on_click=bind(self._open_road),
        )

    def _sections(self, session: Session, records: list[QuestRecord]) -> list[ft.Control]:
        by_zone: dict[str, list[QuestRecord]] = {}
        for record in records:
            by_zone.setdefault(record.zone_id, []).append(record)
        sections: list[ft.Control] = []
        world = session.world
        zones = world.zones if world is not None else []
        for zone in zones:
            rows = by_zone.get(zone.id, [])
            if not rows:
                continue
            sections.append(self._zone_heading(zone, rows[0].closed))
            sections.extend(self._card(record) for record in rows)
        if not sections:
            sections.append(
                ft.Text(
                    "Nothing picked up yet. Talk to someone in an open zone.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                )
            )
        return sections

    def _zone_heading(self, zone: Zone, closed: str | None) -> ft.Control:
        skills = zone_skills(zone)
        lines: list[ft.Control] = [
            ft.Text(
                ", ".join(skills) if skills else zone.name,
                size=12,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
            )
        ]
        if skills:
            lines.append(
                ft.Text(zone.name, size=12, color=ON_SURFACE_VARIANT)
            )
        if closed:
            lines.append(ft.Text(closed, size=12, color=ON_SURFACE_VARIANT))
        return ft.Column(spacing=2, controls=lines)

    def _card(self, record: QuestRecord) -> ft.Control:
        current = record.status == "in_progress" and record.closed is None
        speakers = ", ".join(record.speakers)
        lines = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        record.title,
                        size=16,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
                        expand=True,
                    ),
                    ft.Text(
                        _STATUS[record.status],
                        size=11,
                        color=PRIMARY if current else ON_SURFACE_VARIANT,
                    ),
                ],
            ),
        ]
        lines.append(ft.Text(record.summary, size=12, color=ON_SURFACE_VARIANT))
        if speakers:
            lines.append(
                ft.Text(f"With {speakers}", size=12, color=ON_SURFACE_VARIANT)
            )
        offered = record.status not in {"in_progress", "cleared"}
        progress = self._progress_line(record)
        if progress:
            lines.append(ft.Text(progress, size=12, color=SECONDARY))
        if offered:
            lines.append(
                ft.Text(_pickup_line(record), size=12, color=ON_SURFACE_VARIANT)
            )
        elif record.closed is None:
            lines.append(self._open_button(record, active=current))
        return ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            opacity=0.5 if offered else 1,
            border=ft.Border.all(1, PRIMARY if current else OUTLINE_VARIANT),
            content=ft.Column(spacing=8, controls=lines),
        )

    def _progress_line(self, record: QuestRecord) -> str:
        if record.status == "named":
            return ""
        if record.status == "cleared":
            return f"{record.earned_xp} XP"
        if record.beats:
            return (
                f"Beat {record.beat} of {record.beats}"
                f" · {record.remaining_xp} XP left"
            )
        return f"{record.remaining_xp} XP left"

    def _open_button(self, record: QuestRecord, *, active: bool) -> ft.Control:
        label = "Continue" if record.status == "in_progress" else "Review"

        async def open_record(_: ft.ControlEvent) -> None:
            await self.open_quest(record.questline_id)

        content: list[ft.Control] = [
            ft.Text(label, size=14, weight=ft.FontWeight.W_600, color=ON_SURFACE)
        ]
        if active:
            content.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE))
        return ft.OutlinedButton(
            height=44,
            expand=True,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE if active else OUTLINE_VARIANT),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.CENTER,
                spacing=4,
                controls=content,
            ),
            on_click=open_record,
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
                        ft.Icons.ADJUST, "Quests", current=True, on_click=None
                    ),
                    self._nav_item(
                        ft.Icons.PERSON, "Hero", current=False, on_click=bind(self._hero)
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
