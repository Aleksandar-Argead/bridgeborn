"""Forge a world for a character who does not have one yet.

The step list is the plan. A step is active only while that query runs, and
done only after it returns. Try again continues from the step that stopped.
Finished steps, and opening quests that were already written, are not run
again. Selecting the character opens this screen until a world is saved.
Leaving it drops that progress, because nothing is saved until the forge
finishes.

A loading tip sits under the title. The lines are fixed, shuffled once, and
shown one at a time. The shell starts the rotation when the screen is shown
and stops it when the screen is left.
"""

import asyncio
import random

import flet as ft

from generator import (
    FORGE_STEPS,
    ForgeWork,
    GenerationError,
    forge_step_label,
    forge_world,
)
from ui.host import Host
from ui.onboarding.parts import step_error
from ui.theme import (
    CONTAINER,
    CONTAINER_HIGH,
    CONTAINER_LOW,
    ON_SURFACE,
    ON_SURFACE_VARIANT,
    OUTLINE_VARIANT,
    PRIMARY,
    SECONDARY,
    SURFACE,
)

TIP_SECONDS = 5
FORGE_TIPS = (
    "Speak with a person in a zone before their quest will join your log.",
    "A lesson pays 10 XP. The miniboss that ends a quest pays 40.",
    "A level comes every 100 XP. You can return to a zone you have outgrown.",
    "Clear every quest in a zone before the next one on the road will open.",
    (
        "The opening quests are written while the realm is forged. "
        "Later ones wait until you reach them."
    ),
    "Accept a quest and it leaves the giver. It waits on your log after that.",
    "The miniboss will not face you until every lesson in the quest is read.",
    "Each hero keeps a realm of their own. A new character forges another world.",
    "The road is the skills you still lack. Skills that belong together share a zone.",
    "Nothing is saved until the forge finishes. Try again runs only the step that stopped.",
    "Not everyone in a zone has a quest. Some are only there to be met.",
    "When a new idea sits close to a skill you know, the lesson says so.",
    "Don't stand in the merge conflict.",
    "A cleared quest can be read again. The XP is not paid twice.",
    "What you already know stays fixed. The road of skills you lack can still change.",
    "Quests in a shut zone stay off the log until that zone can be entered.",
    "Bring the skills you already have. The realm is cut to fit them.",
    "The quest log names the next zone that is not yet cleared.",
)


class ForgeScreen:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.generating = False
        self.active = -1
        self.done = -1
        self.error: str | None = None
        self.work = ForgeWork()
        self._order = list(range(len(FORGE_TIPS)))
        random.shuffle(self._order)
        self._cursor = 0
        self._tip_line: ft.Text | None = None
        self._stopped = asyncio.Event()
        self._rotating = False

    def build(self) -> ft.Control:
        session = self.host.session
        character = self.host.roster.active()
        if session is None or character is None:
            return ft.Text("No character is open.", color=ON_SURFACE)
        profile = session.profile
        skill = profile.skill_names()[0]
        percent = 0 if self.active < 0 else int((self.done + 1) / FORGE_STEPS * 100)
        if self.generating:
            badge = f"Forging · {percent}%"
        elif self.error:
            badge = "Stopped"
        elif self.active < 0:
            badge = "Not started"
        else:
            badge = f"Forging · {percent}%"
        middle: list[ft.Control] = [
            ft.Text(
                "WORLD GENERATION",
                size=11,
                weight=ft.FontWeight.W_600,
                color=PRIMARY,
            ),
            ft.Text(
                "Forging your realm",
                size=30,
                weight=ft.FontWeight.W_700,
                color=ON_SURFACE,
            ),
            ft.Text(
                f"Tailoring quests for {skill} toward {profile.goal}.",
                size=14,
                color=ON_SURFACE_VARIANT,
            ),
            self._tip(),
            self._bar(),
            self._steps(profile),
        ]
        bottom: list[ft.Control] = [
            self._hero(character.name, character.portrait(), profile.domain),
            step_error(self.error),
            self._button(),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                self._header(badge),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=16),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=middle,
                    ),
                ),
                ft.Column(spacing=8, controls=bottom),
            ],
        )

    async def generate(self) -> None:
        session = self.host.session
        if session is None or session.world is not None or self.generating:
            return
        self.generating = True
        self.error = None
        self.host.refresh()

        async def on_step(index: int) -> None:
            self.done = index - 1
            self.active = index
            self.host.refresh()

        try:
            world = await forge_world(session.profile, on_step, self.work)
        except GenerationError as exc:
            self.error = str(exc)
            if self.active >= 0:
                resumed = self.work.resume_at()
                self.active = resumed
                self.done = resumed - 1
        else:
            session.world = world
            if not await self.host.save_session():
                session.world = None
                self.error = "The world came back, but this device did not save it."
            else:
                self.done = FORGE_STEPS - 1
                self.generating = False
                await self.host.go(self.host.play(""))
                return
        finally:
            self.generating = False
        self.host.refresh()

    def current_tip(self) -> str:
        return FORGE_TIPS[self._order[self._cursor]]

    async def start(self) -> None:
        """Show the next loading tip every few seconds, until the screen is left."""

        if self._rotating or self._stopped.is_set():
            return
        self._rotating = True
        try:
            while not self._stopped.is_set():
                try:
                    await asyncio.wait_for(self._stopped.wait(), TIP_SECONDS)
                except TimeoutError:
                    if not self._stopped.is_set():
                        self._advance_tip()
                else:
                    return
        finally:
            self._rotating = False

    def stop(self) -> None:
        """Stop the loading tips. The shell calls this when the screen is left."""

        self._stopped.set()

    def _advance_tip(self) -> None:
        count = len(self._order)
        if count < 2:
            return
        self._cursor += 1
        if self._cursor >= count:
            previous = self._order[-1]
            random.shuffle(self._order)
            if self._order[0] == previous:
                self._order.append(self._order.pop(0))
            self._cursor = 0
        self._paint_tip()

    def _paint_tip(self) -> None:
        line = self._tip_line
        if line is None:
            return
        line.value = self.current_tip()
        try:
            page = line.page
        except RuntimeError:
            self.host.refresh()
            return
        page.update(line)

    def _tip(self) -> ft.Control:
        self._tip_line = ft.Text(
            self.current_tip(),
            size=13,
            italic=True,
            color=ON_SURFACE_VARIANT,
        )
        return ft.Column(
            spacing=2,
            controls=[
                ft.Text(
                    "Tip",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                ),
                self._tip_line,
            ],
        )

    def _header(self, badge: str) -> ft.Control:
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
            ft.Text(
                "Bridgeborn", size=16, weight=ft.FontWeight.W_600, color=ON_SURFACE
            ),
        ]
        sides: list[ft.Control] = [
            ft.Row(spacing=8, controls=mark),
            ft.Container(
                padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                border_radius=8,
                bgcolor=CONTAINER,
                border=ft.Border.all(1, OUTLINE_VARIANT),
                content=ft.Text(badge, size=12, color=PRIMARY),
            ),
        ]
        return ft.Container(
            bgcolor=SURFACE,
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=sides,
            ),
        )

    def _bar(self) -> ft.Control:
        bars: list[ft.Control] = []
        for index in range(FORGE_STEPS):
            radius = ft.BorderRadius.only(
                top_left=99 if index == 0 else 0,
                bottom_left=99 if index == 0 else 0,
                top_right=99 if index == FORGE_STEPS - 1 else 0,
                bottom_right=99 if index == FORGE_STEPS - 1 else 0,
            )
            if index <= self.done:
                color = SECONDARY
            elif index == self.active and self.generating:
                color = PRIMARY
            else:
                color = CONTAINER_HIGH
            bars.append(
                ft.Container(expand=True, height=8, border_radius=radius, bgcolor=color)
            )
        label = (
            "Not started"
            if self.active < 0
            else f"Step {self.active + 1} of {FORGE_STEPS}"
        )
        percent = 0 if self.done < 0 else int((self.done + 1) / FORGE_STEPS * 100)
        ends: list[ft.Control] = [
            ft.Text(label, size=12, color=ON_SURFACE_VARIANT),
            ft.Text(f"{percent}%", size=12, color=SECONDARY),
        ]
        return ft.Column(
            spacing=6,
            controls=[
                ft.Row(spacing=6, controls=bars),
                ft.Row(alignment=ft.MainAxisAlignment.SPACE_BETWEEN, controls=ends),
            ],
        )

    def _steps(self, profile) -> ft.Control:
        rows: list[ft.Control] = []
        for index in range(FORGE_STEPS):
            rows.append(self._step(index, forge_step_label(profile, index)))
        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=CONTAINER_LOW,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Column(spacing=8, controls=rows),
        )

    def _step(self, index: int, label: str) -> ft.Control:
        if index <= self.done:
            icon, color, status, border = (
                ft.Icons.CHECK_CIRCLE,
                SECONDARY,
                "Done",
                OUTLINE_VARIANT,
            )
        elif index == self.active and self.generating:
            icon, color, status, border = ft.Icons.AUTORENEW, PRIMARY, "Active", PRIMARY
        elif index == self.active and self.error:
            icon, color, status, border = (
                ft.Icons.ERROR_OUTLINE,
                PRIMARY,
                "Stopped",
                PRIMARY,
            )
        else:
            icon, color, status, border = (
                ft.Icons.RADIO_BUTTON_UNCHECKED,
                ON_SURFACE_VARIANT,
                "Queued",
                OUTLINE_VARIANT,
            )
        sides: list[ft.Control] = [
            ft.Row(
                spacing=8,
                expand=True,
                controls=[
                    ft.Icon(icon, size=18, color=color),
                    ft.Text(
                        label,
                        size=12,
                        color=ON_SURFACE if status != "Queued" else color,
                    ),
                ],
            ),
            ft.Text(status, size=12, color=color),
        ]
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            border_radius=8,
            bgcolor=CONTAINER_HIGH if status == "Active" else CONTAINER,
            border=ft.Border.all(1, border),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=sides,
            ),
        )

    def _hero(self, name: str, src: str, domain: str) -> ft.Control:
        return ft.Row(
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Container(
                    width=28,
                    height=28,
                    border_radius=14,
                    clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                    content=ft.Image(src=src, width=28, height=28, fit=ft.BoxFit.COVER),
                ),
                ft.Text(
                    f"Hero: {name} · Domain: {domain}",
                    size=12,
                    color=ON_SURFACE_VARIANT,
                ),
            ],
        )

    def _button(self) -> ft.Control:
        if self.generating:
            label = "Forging…"
        elif self.error:
            label = "Try again"
        else:
            label = "Generate world"
        return ft.Container(
            bgcolor=CONTAINER_LOW,
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                controls=[
                    ft.OutlinedButton(
                        content=ft.Text(
                            label,
                            size=14,
                            weight=ft.FontWeight.W_600,
                            color=ON_SURFACE,
                        ),
                        height=44,
                        expand=True,
                        disabled=self.generating,
                        style=ft.ButtonStyle(
                            side=ft.BorderSide(1, OUTLINE_VARIANT),
                            bgcolor=CONTAINER,
                            shape=ft.RoundedRectangleBorder(radius=8),
                        ),
                        on_click=self.generate,
                    )
                ]
            ),
        )
