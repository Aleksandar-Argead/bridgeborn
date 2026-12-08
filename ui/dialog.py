"""One teaching dialog.

The page uses the same chrome as the quest: a level header, a gold-framed
reading, and one action pinned at the bottom. Finish Reading saves the lesson
and leaves. There is no way to step back and drop the read.
"""

import flet as ft

from models import (
    DIALOG_XP,
    XP_PER_LEVEL,
    ProgressionError,
    Questline,
    Session,
    TeachingDialog,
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


class DialogScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str, index: int) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id
        self.index = index

    def build(self) -> ft.Control:
        found = self._found()
        session = self.host.session
        if found is None or session is None:
            return self._missing()
        zone, questline, dialog = found
        progress = session.progress
        already_read = dialog.id in progress.completed_dialog_ids
        if not already_read and not quest_in_log(questline, progress):
            return self._frame(
                session,
                zone,
                questline,
                [self._note("Accept this quest before reading it.")],
                self._bar("Back to the quest", bind(self._back), emphasized=False),
            )
        return self._frame(
            session,
            zone,
            questline,
            [self._reading(questline, dialog, already_read=already_read)],
            self._bar("Finish Reading", bind(self.finish), emphasized=True),
        )

    async def finish(self) -> None:
        found = self._found()
        if found is None or self.host.session is None:
            await self._back()
            return
        _, _, dialog = found
        # Progress only. A quest written in the background lives on this same
        # session, and putting the whole session back would drop it.
        progress = self.host.session.progress.model_copy(deep=True)
        try:
            gained = self.host.session.complete_dialog(dialog.id)
        except ProgressionError as exc:
            self.host.toast(str(exc))
            return
        except KeyError:
            self.host.toast("That lesson is not in this world.")
            return
        if not await self.host.save_session():
            self.host.session.progress = progress
            self.host.refresh()
            return
        if gained:
            self.host.toast(f"+{DIALOG_XP} XP")
        await self._back()

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}/{self.questline_id}"))

    def _found(self) -> tuple[Zone, Questline, TeachingDialog] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            zone, questline = session.find_questline(self.questline_id)
        except KeyError:
            return None
        if zone.id != self.zone_id or not 0 <= self.index < len(questline.dialogs):
            return None
        return zone, questline, questline.dialogs[self.index]

    def _missing(self) -> ft.Control:
        return ft.Container(
            padding=24,
            content=ft.Column(
                spacing=16,
                controls=[
                    self._note("That lesson is not in this world."),
                    self._action("Back to the quest", bind(self._back), emphasized=False),
                ],
            ),
        )

    def _frame(
        self,
        session: Session,
        zone: Zone,
        questline: Questline,
        body: list[ft.Control],
        bar: ft.Control,
    ) -> ft.Control:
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
                bar,
            ],
        )

    def _reading(
        self, questline: Questline, dialog: TeachingDialog, *, already_read: bool
    ) -> ft.Control:
        lines: list[ft.Control] = [
            ft.Text(
                f"Lesson {self.index + 1} of {len(questline.dialogs)}",
                size=11,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
            ),
            self._speaker(dialog.npc_name),
        ]
        if dialog.familiarity_anchor:
            lines.append(
                ft.Text(
                    dialog.familiarity_anchor,
                    size=14,
                    italic=True,
                    selectable=True,
                    color=ON_SURFACE_VARIANT,
                )
            )
        lines.extend(
            ft.Text(paragraph, size=16, selectable=True, color=ON_SURFACE)
            for paragraph in dialog.paragraphs
        )
        lines.append(self._reward(already_read))
        return ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, PRIMARY),
            content=ft.Column(spacing=12, controls=lines),
        )

    def _speaker(self, name: str) -> ft.Control:
        return ft.Row(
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
                        name[:1].upper(),
                        size=16,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY,
                    ),
                ),
                ft.Text(name, size=16, weight=ft.FontWeight.W_600, color=ON_SURFACE),
            ],
        )

    def _reward(self, already_read: bool) -> ft.Control:
        if already_read:
            label, amount, color = "You received", f"{DIALOG_XP} XP", ON_SURFACE_VARIANT
        else:
            label, amount, color = "You will receive", f"+{DIALOG_XP} XP", SECONDARY
        return ft.Column(
            spacing=4,
            controls=[
                ft.Container(height=1, bgcolor=OUTLINE_VARIANT),
                ft.Text(label, size=11, weight=ft.FontWeight.W_600, color=PRIMARY),
                ft.Text(amount, size=14, weight=ft.FontWeight.W_600, color=color),
            ],
        )

    def _note(self, text: str) -> ft.Control:
        return ft.Text(text, size=16, selectable=True, color=ON_SURFACE_VARIANT)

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
        return ft.Container(
            bgcolor=SURFACE,
            padding=ft.Padding.only(left=4, right=12, top=12, bottom=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Row(
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Container(width=72),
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

    def _bar(self, label: str, on_click: Click, *, emphasized: bool) -> ft.Control:
        return ft.Container(
            bgcolor=CONTAINER_LOW,
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=self._action(label, on_click, emphasized=emphasized),
        )

    def _action(self, label: str, on_click: Click, *, emphasized: bool) -> ft.Control:
        content: list[ft.Control] = [
            ft.Text(label, size=14, weight=ft.FontWeight.W_600, color=ON_SURFACE)
        ]
        if emphasized:
            content.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=18, color=ON_SURFACE))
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
                        controls=content,
                    ),
                    on_click=on_click,
                )
            ]
        )
