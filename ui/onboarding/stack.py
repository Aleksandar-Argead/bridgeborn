"""Current stack. First onboarding screen."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import parse_skill_list
from ui.host import Host
from ui.onboarding.parts import (
    DOMAIN,
    answer_field,
    chip,
    chip_row,
    remember,
    save_character,
    step_copy,
    step_error,
    step_footer,
    step_header,
)

SKILL_CHIPS = ("JavaScript", "Python", "SQL", "DOM events", "REST APIs")


class StackScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        chips = [chip(f"+ {label}", self._add(label)) for label in SKILL_CHIPS]
        middle: list[ft.Control] = [
            step_copy(
                "Step 1 · Origin",
                "What do you already know?",
                "Your current stack anchors new concepts in things you already understand.",
            ),
            chip_row(chips, caption="Quick add"),
            answer_field(
                "Current skills and stack",
                "JavaScript, DOM events, REST APIs",
                self.host.draft.skills,
                remember(self._set_skills),
            ),
        ]
        bottom: list[ft.Control] = [
            step_error(self.host.draft.error),
            step_footer(0, on_back=self._back, on_next=self._next),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                step_header(1),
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

    async def save_profile(
        self, name_raw: str, skills_raw: str, domain: str, goal: str
    ) -> str | None:
        return await save_character(self.host, name_raw, skills_raw, domain, goal)

    def _set_skills(self, value: str) -> None:
        self.host.draft.skills = value

    def _add(self, skill: str) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            current = parse_skill_list(self.host.draft.skills)
            if skill not in current:
                current.append(skill)
            self.host.draft.skills = ", ".join(current)
            self.host.refresh()

        return add

    async def _back(self) -> None:
        return None

    async def _next(self) -> None:
        if not parse_skill_list(self.host.draft.skills):
            self.host.draft.error = "Add at least one skill."
            self.host.refresh()
            return
        self.host.draft.error = None
        await self.host.go(DOMAIN)
