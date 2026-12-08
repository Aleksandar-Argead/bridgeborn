"""Talking to one person in a zone.

The screen is the conversation: who they are, the quests they offer, and
lessons they have already given. Unread lessons stay on the quest, so asking
does not skip the reading that grants XP. No portrait — text only.
"""

import flet as ft

from models import (
    XP_PER_LEVEL,
    NpcLesson,
    NpcQuestOffer,
    NpcTopic,
    NpcVisit,
    Questline,
    Session,
    Zone,
    npc_visit,
    quest_giver,
    quest_in_log,
    quest_step,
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
)
from ui.widgets import bind


class NpcScreen:
    def __init__(self, host: Host, zone_id: str, name: str) -> None:
        self.host = host
        self.zone_id = zone_id
        self.name = name
        self.open_topics: set[str] = set()

    def build(self) -> ft.Control:
        found = self._visit()
        if found is None:
            return ft.Column(
                controls=[
                    ft.Text(
                        "That person is not in this zone.",
                        size=16,
                        color=ON_SURFACE_VARIANT,
                    )
                ]
            )
        session, visit = found
        into = session.progress.xp % XP_PER_LEVEL
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(session, into),
                ft.Column(
                    expand=True,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=24,
                    controls=[
                        self._greeting(visit),
                        self._dealings(visit),
                    ],
                ),
            ],
        )

    async def open_quest(self, questline_id: str) -> None:
        if not self._owns(questline_id):
            return
        await self.host.go(self.host.play(f"/zone/{self.zone_id}/{questline_id}"))

    async def accept_quest(self, questline_id: str) -> None:
        found = self._owns(questline_id)
        session = self.host.session
        if not found or session is None:
            return
        progress = session.progress.model_copy(deep=True)
        try:
            session.accept_quest(questline_id)
        except KeyError:
            self.host.toast("That questline is not in this world.")
            return
        if not await self.host.save_session():
            session.progress = progress
            self.host.refresh()
            return
        self.host.refresh()

    async def open_lesson(self, questline_id: str, index: int) -> None:
        found = self._speaks(questline_id, index)
        if not found:
            return
        _, quest = found
        progress = self.host.session.progress  # type: ignore[union-attr]
        if not quest_in_log(quest, progress):
            self.host.toast("Accept this quest before reading it.")
            return
        previous = quest.dialogs[index - 1].id if index > 0 else None
        if previous is not None and previous not in progress.completed_dialog_ids:
            self.host.toast("Read the previous lesson first.")
            return
        base = f"/zone/{self.zone_id}/{questline_id}"
        await self.host.go(self.host.play(f"{base}/dialog/{index}"))

    async def continue_quest(self, questline_id: str) -> None:
        found = self._owns(questline_id)
        if not found:
            return
        _, quest = found
        step = quest_step(quest, self.host.session.progress)  # type: ignore[union-attr]
        base = f"/zone/{self.zone_id}/{questline_id}"
        if step.kind == "dialog":
            await self.host.go(self.host.play(f"{base}/dialog/{step.index}"))
            return
        if step.kind == "boss":
            await self.host.go(self.host.play(f"{base}/boss"))
            return
        await self.host.go(self.host.play(base))

    async def back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}"))

    def _header(self, session: Session, into: int) -> ft.Control:
        zone = session.find_zone(self.zone_id)
        world = session.world.title if session.world is not None else ""
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.IconButton(
                                icon=ft.Icons.CHEVRON_LEFT,
                                icon_size=22,
                                icon_color=ON_SURFACE,
                                tooltip="Back to the zone",
                                on_click=bind(self.back),
                            ),
                            ft.Column(
                                spacing=0,
                                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[
                                    ft.Text(
                                        f"{world} · {zone.name}",
                                        size=11,
                                        weight=ft.FontWeight.W_600,
                                        color=PRIMARY,
                                        text_align=ft.TextAlign.CENTER,
                                    ),
                                    ft.Text(
                                        self.name,
                                        size=14,
                                        weight=ft.FontWeight.W_600,
                                        color=ON_SURFACE,
                                        text_align=ft.TextAlign.CENTER,
                                    ),
                                ],
                            ),
                            ft.Container(
                                padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                                border_radius=8,
                                bgcolor=CONTAINER,
                                border=ft.Border.all(1, OUTLINE_VARIANT),
                                content=ft.Text(
                                    f"Lv {session.progress.level}",
                                    size=12,
                                    color=ON_SURFACE,
                                ),
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            _xp_track(into),
                            ft.Text(
                                f"{into} / {XP_PER_LEVEL} XP",
                                size=11,
                                color=ON_SURFACE_VARIANT,
                            ),
                        ],
                    ),
                ],
            ),
        )

    def _greeting(self, visit: NpcVisit) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.only(left=16, right=16, top=24),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Container(
                                width=40,
                                height=40,
                                border_radius=20,
                                alignment=ft.Alignment.CENTER,
                                bgcolor=CONTAINER,
                                border=ft.Border.all(1, PRIMARY),
                                content=ft.Text(
                                    visit.name[:1].upper(),
                                    size=16,
                                    weight=ft.FontWeight.W_600,
                                    color=PRIMARY,
                                ),
                            ),
                            ft.Column(
                                spacing=0,
                                controls=[
                                    ft.Text(
                                        visit.name,
                                        size=12,
                                        weight=ft.FontWeight.W_600,
                                        color=PRIMARY,
                                    ),
                                    ft.Text(
                                        visit.role,
                                        size=16,
                                        weight=ft.FontWeight.W_600,
                                        color=ON_SURFACE,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Text(
                        f"“{visit.greeting}”",
                        size=12,
                        color=ON_SURFACE_VARIANT,
                        selectable=True,
                    ),
                ],
            ),
        )

    def _dealings(self, visit: NpcVisit) -> ft.Control:
        controls: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        "Quests & Topics",
                        size=20,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
                    ),
                    ft.Text(_dealings_count(visit), size=12, color=SECONDARY),
                ],
            )
        ]
        controls.extend(self._quest_card(offer) for offer in visit.quests)
        controls.extend(self._lesson(lesson) for lesson in visit.lessons)
        controls.extend(self._topic(topic) for topic in visit.topics)
        return ft.Container(
            padding=ft.Padding.only(left=16, right=16, bottom=24),
            content=ft.Column(spacing=16, controls=controls),
        )

    def _quest_card(self, offer: NpcQuestOffer) -> ft.Control:
        current = offer.status == "in_progress"
        marker = {"in_progress": "?", "cleared": "✓"}.get(offer.status, "!")
        if offer.status == "in_progress":
            label = f"In Progress · Beat {offer.beat} of {offer.beats}"
            action = "Continue Quest"
            go = self._continue(offer.questline_id)
        elif offer.status == "available":
            label = "Available Quest"
            action = "Accept Quest"
            go = self._accept(offer.questline_id)
        elif offer.status == "named":
            label = "Available Quest"
            action = "Accept Quest"
            go = self._accept(offer.questline_id)
        else:
            label = "Cleared"
            action = "Review"
            go = self._open(offer.questline_id)
        heading = [
            ft.Container(
                width=32,
                height=32,
                border_radius=16,
                alignment=ft.Alignment.CENTER,
                bgcolor=CONTAINER,
                border=ft.Border.all(1, PRIMARY if current else OUTLINE_VARIANT),
                content=ft.Text(
                    marker,
                    size=16,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                ),
            ),
            ft.Column(
                spacing=2,
                expand=True,
                controls=[
                    ft.Text(
                        label,
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY,
                    ),
                    ft.Text(
                        offer.title,
                        size=16,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
                    ),
                ],
            ),
        ]
        if offer.xp:
            heading.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    border_radius=8,
                    bgcolor=CONTAINER,
                    border=ft.Border.all(1, OUTLINE_VARIANT),
                    content=ft.Text(
                        f"+{offer.xp} XP",
                        size=11,
                        color=PRIMARY if current else ON_SURFACE_VARIANT,
                    ),
                )
            )
        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, PRIMARY if current else OUTLINE_VARIANT),
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=heading,
                    ),
                    _action(action, go, emphasized=current),
                ],
            ),
        )

    def _topic(self, topic: NpcTopic) -> ft.Control:
        open_now = topic.dialog_id in self.open_topics
        controls: list[ft.Control] = [
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                border_radius=12,
                bgcolor=CONTAINER_LOW,
                border=ft.Border.all(1, OUTLINE_VARIANT),
                on_click=bind(self._toggle(topic.dialog_id)),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Row(
                            spacing=8,
                            expand=True,
                            controls=[
                                ft.Icon(
                                    ft.Icons.CHAT_BUBBLE_OUTLINE,
                                    size=18,
                                    color=ON_SURFACE_VARIANT,
                                ),
                                ft.Text(
                                    topic.prompt,
                                    size=14,
                                    weight=ft.FontWeight.W_600,
                                    color=ON_SURFACE,
                                    expand=True,
                                ),
                            ],
                        ),
                        ft.Icon(
                            ft.Icons.EXPAND_LESS if open_now else ft.Icons.EXPAND_MORE,
                            size=18,
                            color=ON_SURFACE_VARIANT,
                        ),
                    ],
                ),
            )
        ]
        if open_now:
            controls.append(
                ft.Container(
                    padding=16,
                    border_radius=12,
                    bgcolor=CONTAINER,
                    border=ft.Border.all(1, OUTLINE_VARIANT),
                    content=ft.Text(
                        topic.answer,
                        size=12,
                        color=ON_SURFACE_VARIANT,
                        selectable=True,
                    ),
                )
            )
        return ft.Column(spacing=8, controls=controls)

    def _lesson(self, lesson: NpcLesson) -> ft.Control:
        ready = lesson.state == "ready"
        title = f"Lesson {lesson.index + 1}"
        lines: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        title,
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY if ready else ON_SURFACE_VARIANT,
                        expand=True,
                    ),
                    ft.Text(
                        {"ready": "Ready", "read": "Read", "locked": "Locked"}[
                            lesson.state
                        ],
                        size=11,
                        color=PRIMARY if ready else ON_SURFACE_VARIANT,
                    ),
                ],
            ),
            ft.Text(
                lesson.quest_title,
                size=16,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            ),
            ft.Text(lesson.preview, size=12, color=ON_SURFACE_VARIANT),
        ]
        if lesson.state == "ready":
            lines.append(_action("Talk", self._talk(lesson), emphasized=True))
        elif lesson.state == "read":
            lines.append(_action("Review", self._talk(lesson), emphasized=False))
        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, PRIMARY if ready else OUTLINE_VARIANT),
            content=ft.Column(spacing=12, controls=lines),
        )

    def _talk(self, lesson: NpcLesson):
        async def open_lesson() -> None:
            await self.open_lesson(lesson.questline_id, lesson.index)

        return open_lesson

    def _toggle(self, dialog_id: str):
        async def toggle() -> None:
            if dialog_id in self.open_topics:
                self.open_topics.remove(dialog_id)
            else:
                self.open_topics.add(dialog_id)
            self.host.refresh()

        return toggle

    def _accept(self, questline_id: str):
        async def accept_quest() -> None:
            await self.accept_quest(questline_id)

        return accept_quest

    def _open(self, questline_id: str):
        async def open_quest() -> None:
            await self.open_quest(questline_id)

        return open_quest

    def _continue(self, questline_id: str):
        async def continue_quest() -> None:
            await self.continue_quest(questline_id)

        return continue_quest

    def _visit(self) -> tuple[Session, NpcVisit] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            zone = session.find_zone(self.zone_id)
        except KeyError:
            return None
        visit = npc_visit(zone, self.name, session.progress)
        if visit is None:
            return None
        return session, visit

    def _owns(self, questline_id: str) -> tuple[Zone, Questline] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            zone, quest = session.find_questline(questline_id)
        except KeyError:
            self.host.toast("That questline is not in this world.")
            return None
        if zone.id != self.zone_id or quest_giver(quest) != self.name:
            self.host.toast("That quest is not theirs.")
            return None
        return zone, quest

    def _speaks(self, questline_id: str, index: int) -> tuple[Zone, Questline] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            zone, quest = session.find_questline(questline_id)
        except KeyError:
            self.host.toast("That questline is not in this world.")
            return None
        if (
            zone.id != self.zone_id
            or not 0 <= index < len(quest.dialogs)
            or quest.dialogs[index].npc_name != self.name
        ):
            self.host.toast("That lesson is not theirs.")
            return None
        return zone, quest


def _xp_track(into: int) -> ft.Control:
    slots = 4
    fraction = 0.0 if into <= 0 else min(into / XP_PER_LEVEL, 1.0)
    cells: list[ft.Control] = []
    for index in range(slots):
        start = index / slots
        end = (index + 1) / slots
        if fraction >= end:
            color: str = SECONDARY
            opacity = 1.0
        elif fraction > start:
            color = SECONDARY
            opacity = 0.4
        else:
            color = CONTAINER_HIGH
            opacity = 1.0
        cells.append(
            ft.Container(expand=True, height=4, bgcolor=color, opacity=opacity)
        )
    return ft.Container(
        expand=True,
        height=8,
        border_radius=999,
        bgcolor=CONTAINER,
        padding=2,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        content=ft.Row(spacing=2, controls=cells),
    )


def _dealings_count(visit: NpcVisit) -> str:
    if visit.quests:
        count = len(visit.quests)
        return "1 quest" if count == 1 else f"{count} quests"
    count = len(visit.lessons)
    if count == 1:
        return "1 lesson"
    return f"{count} lessons"


def _action(label: str, on_click, *, emphasized: bool) -> ft.Control:
    return ft.Row(
        controls=[
            ft.OutlinedButton(
                height=44,
                expand=True,
                style=ft.ButtonStyle(
                    color=ON_SURFACE,
                    side=ft.BorderSide(1, OUTLINE if emphasized else OUTLINE_VARIANT),
                    bgcolor=CONTAINER,
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=4,
                    controls=[
                        ft.Text(label, size=14, weight=ft.FontWeight.W_600),
                        ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE)
                        if emphasized
                        else ft.Container(),
                    ],
                ),
                on_click=bind(on_click),
            )
        ]
    )
