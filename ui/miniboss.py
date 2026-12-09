"""The miniboss.

The page uses the same chrome as the lesson: a level header, a gold-framed
card that fills the screen, and one action pinned at the bottom. The card
scrolls when the question is long. Until the challenge is cleared, the action
is a quiet way back to the quest. Clearing it emphasizes that same return.
"""

import flet as ft

from models import (
    MINIBOSS_XP,
    XP_PER_LEVEL,
    Miniboss,
    MultipleChoiceGame,
    ProgressionError,
    Questline,
    Session,
    Zone,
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


class MinibossScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id
        self._view: ft.Control | None = None

    def build(self) -> ft.Control:
        self._view = None
        found = self._found()
        session = self.host.session
        if found is None or session is None:
            return self._missing()
        zone, questline, miniboss = found
        already_cleared = miniboss.id in session.progress.completed_miniboss_ids
        solved = {game.id for game in miniboss.games} if already_cleared else set()
        feedbacks = {
            game.id: ft.Text(
                "",
                size=14,
                selectable=True,
                color=ON_SURFACE,
                visible=False,
            )
            for game in miniboss.games
        }
        choice_rows: dict[str, list[tuple[ft.OutlinedButton, ft.Text, str]]] = {}
        status = ft.Text(
            "Cleared" if already_cleared else "",
            size=11,
            color=SECONDARY,
            visible=already_cleared,
        )
        leave = self._bar("Back to the quest", bind(self._back), emphasized=False)
        done = self._bar("Back to the quest", bind(self._back), emphasized=True)
        leave.visible = not already_cleared
        done.visible = already_cleared

        def show_solved(game: MultipleChoiceGame) -> None:
            feedback = feedbacks[game.id]
            feedback.value = game.explanation
            feedback.color = ON_SURFACE
            feedback.visible = True
            for button, label, choice_id in choice_rows.get(game.id, []):
                button.disabled = True
                correct = choice_id == game.correct_choice_id
                label.color = ON_SURFACE if correct else ON_SURFACE_VARIANT
                button.style = _choice_style(correct=correct)

        def reopen(game: MultipleChoiceGame, message: str) -> None:
            feedback = feedbacks[game.id]
            feedback.value = message
            feedback.color = ERROR
            feedback.visible = True
            for button, label, _choice_id in choice_rows.get(game.id, []):
                button.disabled = False
                label.color = ON_SURFACE
                button.style = _choice_style(correct=False)

        async def choose(game: MultipleChoiceGame, choice_id: str) -> None:
            if game.id in solved:
                return
            feedback = feedbacks[game.id]
            if choice_id != game.correct_choice_id:
                feedback.value = "Not quite. Try another answer."
                feedback.color = ERROR
                feedback.visible = True
                self._paint()
                return
            solved.add(game.id)
            show_solved(game)
            if len(solved) != len(miniboss.games):
                self._paint()
                return
            saved = await self.clear()
            if not saved:
                solved.remove(game.id)
                reopen(game, "That win was not saved. Try the answer again.")
                self._paint()
                return
            status.value = "Cleared"
            status.visible = True
            leave.visible = False
            done.visible = True
            self._paint()

        lines: list[ft.Control] = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        "Final challenge",
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY,
                    ),
                    status,
                ],
            ),
            ft.Text(
                miniboss.name,
                size=20,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            ),
            ft.Text(
                miniboss.intro,
                size=16,
                selectable=True,
                color=ON_SURFACE_VARIANT,
            ),
        ]
        for index, game in enumerate(miniboss.games):
            if index:
                lines.append(ft.Container(height=1, bgcolor=OUTLINE_VARIANT))
            if not isinstance(game, MultipleChoiceGame):
                lines.append(
                    ft.Text(
                        "This challenge type is not playable yet.",
                        size=16,
                        selectable=True,
                        color=ERROR,
                    )
                )
                continue
            if len(miniboss.games) > 1:
                lines.append(
                    ft.Text(
                        f"Question {index + 1}",
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color=PRIMARY,
                    )
                )
            lines.append(
                ft.Text(
                    game.prompt,
                    size=16,
                    weight=ft.FontWeight.W_600,
                    selectable=True,
                    color=ON_SURFACE,
                )
            )
            buttons: list[tuple[ft.OutlinedButton, ft.Text, str]] = []
            choice_rows[game.id] = buttons
            for choice in game.choices:

                async def pick(
                    _: ft.ControlEvent,
                    current: MultipleChoiceGame = game,
                    picked: str = choice.id,
                ) -> None:
                    await choose(current, picked)

                label = ft.Text(
                    choice.text,
                    expand=True,
                    size=14,
                    weight=ft.FontWeight.W_600,
                    color=ON_SURFACE,
                    text_align=ft.TextAlign.CENTER,
                )
                button = ft.OutlinedButton(
                    expand=True,
                    style=_choice_style(correct=False),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.CENTER,
                        controls=[label],
                    ),
                    on_click=pick,
                )
                buttons.append((button, label, choice.id))
                lines.append(ft.Row(controls=[button]))
            lines.append(feedbacks[game.id])
            if game.id in solved:
                show_solved(game)

        view = self._frame(
            session,
            zone,
            questline,
            [self._card(lines)],
            leave,
            done,
        )
        self._view = view
        return view

    def _paint(self) -> None:
        """Send the challenge to the screen.

        The XP toast updates only the dialog. Flet counts that as this click's
        update and will not repaint the challenge unless it is asked.
        """

        view = self._view
        if view is None or not _on_page(view):
            return
        view.update()

    async def clear(self) -> bool:
        miniboss = self._miniboss()
        if miniboss is None or self.host.session is None:
            return False
        # Progress only. A quest written in the background lives on this same
        # session, and putting the whole session back would drop it.
        progress = self.host.session.progress.model_copy(deep=True)
        try:
            gained = self.host.session.complete_miniboss(miniboss.id)
        except ProgressionError as exc:
            self.host.toast(str(exc))
            return False
        except KeyError:
            self.host.toast("That miniboss is not in this world.")
            return False
        if not await self.host.save_session():
            self.host.session.progress = progress
            self.host.refresh()
            return False
        self.host.consider_preload()
        if gained:
            self.host.toast(f"+{MINIBOSS_XP} XP")
        return True

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}/{self.questline_id}"))

    def _miniboss(self) -> Miniboss | None:
        found = self._found()
        if found is None:
            return None
        return found[2]

    def _found(self) -> tuple[Zone, Questline, Miniboss] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            zone, questline = session.find_questline(self.questline_id)
        except KeyError:
            return None
        if zone.id != self.zone_id or questline.miniboss is None:
            return None
        return zone, questline, questline.miniboss

    def _missing(self) -> ft.Control:
        return ft.Container(
            padding=24,
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Text(
                        "That miniboss is not in this world.",
                        size=16,
                        selectable=True,
                        color=ON_SURFACE_VARIANT,
                    ),
                    self._action(
                        "Back to the quest", bind(self._back), emphasized=False
                    ),
                ],
            ),
        )

    def _frame(
        self,
        session: Session,
        zone: Zone,
        questline: Questline,
        body: list[ft.Control],
        leave: ft.Control,
        done: ft.Control,
    ) -> ft.Control:
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(session, zone, questline),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=24),
                    content=ft.Column(expand=True, spacing=16, controls=body),
                ),
                leave,
                done,
            ],
        )

    def _card(self, lines: list[ft.Control]) -> ft.Control:
        return ft.Container(
            expand=True,
            padding=16,
            border_radius=16,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, PRIMARY),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=lines,
            ),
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


def _on_page(control: ft.Control) -> bool:
    current: ft.Control | None = control
    while current is not None:
        if isinstance(current, ft.Page):
            return True
        current = current.parent
    return False


def _choice_style(*, correct: bool) -> ft.ButtonStyle:
    return ft.ButtonStyle(
        color=ON_SURFACE,
        side=ft.BorderSide(1, SECONDARY if correct else OUTLINE_VARIANT),
        bgcolor=CONTAINER,
        padding=ft.Padding.symmetric(horizontal=16, vertical=14),
        shape=ft.RoundedRectangleBorder(radius=8),
    )
