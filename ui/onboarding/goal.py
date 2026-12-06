"""Goal. Third onboarding screen."""

from collections.abc import Awaitable, Callable

import flet as ft

from ui.host import Host
from ui.onboarding.parts import (
    CHARACTER,
    DOMAIN,
    answer_field,
    chip,
    chip_row,
    remember,
    step_copy,
    step_error,
    step_footer,
    step_header,
    zone_preview,
)

GOAL_CHIPS = (
    ("React and Hooks", "Build production React apps with Hooks"),
    ("PyTorch and MLOps", "PyTorch and MLOps engineer"),
    ("dbt and Snowflake", "Analytics engineer with dbt and Snowflake"),
)


class GoalScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        chips = [chip(label, self._choose(value)) for label, value in GOAL_CHIPS]
        draft = self.host.draft
        middle: list[ft.Control] = [
            step_copy(
                "Step 3 · Destiny",
                "What is your goal?",
                "Name the stack, role, or domain you want to master.",
            ),
            chip_row(chips, caption="Popular goals"),
            answer_field(
                "Target goal",
                "React and TypeScript frontend engineer",
                draft.goal,
                remember(self._set_goal),
            ),
            zone_preview(draft.skills, draft.goal),
        ]
        bottom: list[ft.Control] = [
            step_error(draft.error),
            step_footer(2, on_back=self._back, on_next=self._next),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                step_header(3),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16),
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

    def _set_goal(self, value: str) -> None:
        self.host.draft.goal = value

    def _choose(self, value: str) -> Callable[[], Awaitable[None]]:
        async def choose() -> None:
            self.host.draft.goal = value
            self.host.refresh()

        return choose

    async def _back(self) -> None:
        self.host.draft.error = None
        await self.host.go(DOMAIN)

    async def _next(self) -> None:
        if not self.host.draft.goal.strip():
            self.host.draft.error = "Name the goal."
            self.host.refresh()
            return
        self.host.draft.error = None
        await self.host.go(CHARACTER)
