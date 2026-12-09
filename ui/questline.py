"""One quest: its lessons, then the miniboss.

The page uses the same chrome as the zone and the quest log: a level header,
cards, and the bottom nav. A quest that was only named offers to begin.
"""

import flet as ft

from generator import GenerationError
from models import (
    DIALOG_XP,
    MINIBOSS_XP,
    XP_PER_LEVEL,
    Questline,
    Session,
    Zone,
    quest_in_log,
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
ERROR = "#FFB4AB"


class QuestlineScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id
        self.writing = False
        self.error: str | None = None

    def build(self) -> ft.Control:
        found = self._found()
        session = self.host.session
        if found is None or session is None:
            return ft.Container(
                padding=24,
                content=ft.Text(
                    "That questline is not in this world.",
                    size=16,
                    color=ON_SURFACE_VARIANT,
                ),
            )
        zone, questline = found
        if not questline.written():
            body = self._unwritten(questline)
        else:
            body = self._written(session, questline)
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(session, zone, questline),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=24),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=body,
                    ),
                ),
                self._nav(),
            ],
        )

    async def write(self) -> None:
        found = self._found()
        session = self.host.session
        if found is None or session is None or self.writing:
            return
        _, questline = found
        if questline.written():
            self.host.refresh()
            return
        self.writing = True
        self.error = None
        self.host.refresh()
        try:
            await self.host.ensure_quest(questline.id)
        except GenerationError as exc:
            self.error = str(exc)
        finally:
            self.writing = False
        self.host.refresh()

    async def open_dialog(self, index: int) -> None:
        found = self._found()
        if found is None:
            self.host.refresh()
            return
        _, questline = found
        if index < 0 or index >= len(questline.dialogs):
            return
        progress = self.host.session.progress  # type: ignore[union-attr]
        if not quest_in_log(questline, progress):
            self.host.toast("Accept this quest before reading it.")
            return
        if index > 0:
            previous = questline.dialogs[index - 1]
            completed = self.host.session.progress.completed_dialog_ids  # type: ignore[union-attr]
            if previous.id not in completed:
                self.host.toast("Read the previous lesson first.")
                return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/{self.questline_id}/dialog/{index}")
        )

    async def open_miniboss(self) -> None:
        found = self._found()
        if found is None:
            self.host.refresh()
            return
        _, questline = found
        completed = self.host.session.progress.completed_dialog_ids  # type: ignore[union-attr]
        unfinished = [
            dialog.id for dialog in questline.dialogs if dialog.id not in completed
        ]
        if unfinished:
            self.host.toast("Finish the teaching dialogs first.")
            return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/{self.questline_id}/boss")
        )

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}"))

    async def _worlds(self) -> None:
        await self.host.go(self.host.play(""))

    async def _quests(self) -> None:
        await self.host.go(self.host.play("/quests"))

    async def _hero(self) -> None:
        await self.host.go(self.host.play("/profile"))

    def _written(self, session: Session, questline: Questline) -> list[ft.Control]:
        completed = set(session.progress.completed_dialog_ids)
        held = quest_in_log(questline, session.progress)
        read = 0
        previous_done = True
        lessons: list[ft.Control] = []
        for index, dialog in enumerate(questline.dialogs, start=1):
            done = dialog.id in completed
            if not held:
                status = "Locked"
            elif done:
                status = "Read"
                read += 1
            elif previous_done:
                status = "Ready"
            else:
                status = "Locked"
            lessons.append(
                self._lesson(index - 1, dialog.npc_name, dialog.lead(), status)
            )
            previous_done = done

        boss = questline.miniboss
        if boss is None:
            return [
                ft.Text(
                    "That quest is not written yet.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                )
            ]
        boss_done = boss.id in session.progress.completed_miniboss_ids
        total = len(questline.dialogs)
        controls: list[ft.Control] = [
            ft.Text(questline.summary, size=14, color=ON_SURFACE_VARIANT),
            self._progress(read, total, boss_done),
            self._section("Lessons", f"{read} of {total} read"),
            *lessons,
            self._section("Miniboss", "Cleared" if boss_done else f"+{MINIBOSS_XP} XP"),
            self._boss(boss.name, boss.intro, ready=previous_done, done=boss_done),
        ]
        speakers = ", ".join(questline.voices())
        if speakers:
            controls.insert(
                1,
                ft.Text(f"With {speakers}", size=12, color=ON_SURFACE_VARIANT),
            )
        return controls

    def _unwritten(self, questline: Questline) -> list[ft.Control]:
        controls: list[ft.Control] = [
            ft.Text(questline.summary, size=14, color=ON_SURFACE_VARIANT),
        ]
        error = self.error or self.host.quest_write_error(questline.id)
        if error:
            controls.append(ft.Text(error, size=14, color=ERROR, selectable=True))
        busy = self.writing or self.host.quest_is_writing(questline.id)
        if busy:
            label = "Preparing…"
        elif error:
            label = "Try again"
        else:
            label = "Begin"
        controls.append(
            self._action(label, bind(self.write), emphasized=True, disabled=busy)
        )
        return controls

    def _progress(self, read: int, lessons: int, boss_done: bool) -> ft.Control:
        beat = read + (1 if boss_done else 0)
        beats = lessons + 1
        if boss_done and read == lessons:
            earned = DIALOG_XP * read + MINIBOSS_XP
            line = f"{earned} XP"
        else:
            remaining = DIALOG_XP * (lessons - read) + (0 if boss_done else MINIBOSS_XP)
            line = f"Beat {beat} of {beats} · {remaining} XP left"
        return ft.Text(line, size=12, color=SECONDARY)

    def _section(self, title: str, aside: str) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.BASELINE,
            controls=[
                ft.Text(
                    title,
                    size=20,
                    weight=ft.FontWeight.W_600,
                    color=ON_SURFACE,
                    expand=True,
                ),
                ft.Text(aside, size=11, color=SECONDARY),
            ],
        )

    def _lesson(
        self, index: int, npc_name: str, preview: str, status: str
    ) -> ft.Control:
        current = status == "Ready"
        lines: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        f"Lesson {index + 1}",
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY if current else ON_SURFACE_VARIANT,
                        expand=True,
                    ),
                    ft.Text(
                        status,
                        size=11,
                        color=PRIMARY if current else ON_SURFACE_VARIANT,
                    ),
                ],
            ),
            ft.Text(npc_name, size=16, weight=ft.FontWeight.W_600, color=ON_SURFACE),
            ft.Text(preview, size=12, color=ON_SURFACE_VARIANT),
        ]
        if status != "Locked":
            label = "Review" if status == "Read" else "Talk"

            async def open_lesson(
                _: ft.ControlEvent, dialog_index: int = index
            ) -> None:
                await self.open_dialog(dialog_index)

            lines.append(
                self._action(label, open_lesson, emphasized=current)
            )
        return self._card(lines, active=current)

    def _boss(self, name: str, intro: str, *, ready: bool, done: bool) -> ft.Control:
        if done:
            status = "Cleared"
        elif ready:
            status = "Ready"
        else:
            status = "Locked"
        lines: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        "Final challenge",
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY if ready and not done else ON_SURFACE_VARIANT,
                        expand=True,
                    ),
                    ft.Text(
                        status,
                        size=11,
                        color=PRIMARY if ready and not done else ON_SURFACE_VARIANT,
                    ),
                ],
            ),
            ft.Text(name, size=16, weight=ft.FontWeight.W_600, color=ON_SURFACE),
            ft.Text(intro, size=12, color=ON_SURFACE_VARIANT),
        ]
        if ready:
            label = "Review" if done else f"Face {name}"
            lines.append(
                self._action(label, bind(self.open_miniboss), emphasized=not done)
            )
        return self._card(lines, active=ready and not done)

    def _card(self, lines: list[ft.Control], *, active: bool) -> ft.Control:
        return ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, PRIMARY if active else OUTLINE_VARIANT),
            content=ft.Column(spacing=12, controls=lines),
        )

    def _action(
        self,
        label: str,
        on_click: Click,
        *,
        emphasized: bool,
        disabled: bool = False,
    ) -> ft.Control:
        color = ON_SURFACE_VARIANT if disabled else ON_SURFACE
        content: list[ft.Control] = [
            ft.Text(label, size=14, weight=ft.FontWeight.W_600, color=color)
        ]
        if emphasized and not disabled:
            content.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=color))
        return ft.Row(
            controls=[
                ft.OutlinedButton(
                    height=44,
                    expand=True,
                    disabled=disabled,
                    style=ft.ButtonStyle(
                        color=color,
                        side=ft.BorderSide(
                            1, OUTLINE if emphasized and not disabled else OUTLINE_VARIANT
                        ),
                        bgcolor=CONTAINER,
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=4,
                        controls=content,
                    ),
                    on_click=None if disabled else on_click,
                )
            ]
        )

    def _header(self, session: Session, zone: Zone, questline: Questline) -> ft.Control:
        level = ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=8,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Text(f"Lv {session.progress.level}", size=12, color=ON_SURFACE),
        )
        title = ft.Column(
            spacing=0,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    zone.name,
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    questline.title,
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
            tooltip="Back to the zone",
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
        return ft.Container(
            padding=ft.Padding.only(left=12, right=4),
            content=ft.Row(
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
            ),
        )

    def _nav(self) -> ft.Control:
        return ft.Container(
            bgcolor=CONTAINER_LOW,
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                controls=[
                    self._nav_item(
                        ft.Icons.MAP, "Worlds", current=True, on_click=bind(self._worlds)
                    ),
                    self._nav_item(
                        ft.Icons.ADJUST,
                        "Quests",
                        current=False,
                        on_click=bind(self._quests),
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

    def _found(self) -> tuple[Zone, Questline] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            return session.find_questline(self.questline_id)
        except KeyError:
            return None
