"""Current stack. First onboarding screen."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import KnownSkill, parse_skill_list, skill_groups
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


class StackScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        draft = self.host.draft
        middle: list[ft.Control] = [
            step_copy(
                "Step 1 · Origin",
                "What do you already know?",
                "Pick from the graph, or type a skill that is not listed. "
                "Tap a chosen skill to cycle learning, working, and strong.",
            ),
        ]
        if draft.skills:
            chosen: list[ft.Control] = []
            for skill in draft.skills:
                chosen.append(
                    chip(f"{skill.name} · {skill.level}", self._cycle(skill.name))
                )
                chosen.append(chip("×", self._remove(skill.name)))
            middle.append(chip_row(chosen, caption="Your skills"))
        middle.append(
            answer_field(
                "A skill that is not listed",
                "Flet",
                draft.custom_skill,
                remember(self._set_custom),
                multiline=False,
            )
        )
        middle.append(chip_row([chip("Add", self._add_custom())]))
        for caption, group in skill_groups():
            middle.append(
                chip_row(
                    [
                        chip(f"+ {skill.name}", self._add_graph(skill.name))
                        for skill in group
                    ],
                    caption=caption,
                )
            )
        bottom: list[ft.Control] = [
            step_error(draft.error),
            step_footer(
                0,
                on_back=self._back,
                on_next=self._next,
                back_disabled=not self.host.roster.characters,
            ),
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
        self,
        name_raw: str,
        skills_raw: str,
        domain: str,
        goal: str,
        experience: str = "Not recorded",
    ) -> str | None:
        skills = [
            KnownSkill(name=part, level="working")
            for part in parse_skill_list(skills_raw)
        ]
        return await save_character(
            self.host, name_raw, skills, domain, experience, goal
        )

    def _set_custom(self, value: str) -> None:
        self.host.draft.custom_skill = value

    def _already(self, skill: KnownSkill) -> bool:
        for chosen in self.host.draft.skills:
            if skill.skill_id is not None and chosen.skill_id == skill.skill_id:
                return True
            if chosen.name.casefold() == skill.name.casefold():
                return True
        return False

    async def add_named(self, name: str) -> bool:
        """Add a graph skill or a typed name. False when blank or already chosen."""

        cleaned = name.strip()
        if not cleaned:
            return False
        skill = KnownSkill(name=cleaned, level="working")
        if self._already(skill):
            return False
        self.host.draft.skills.append(skill)
        self.host.draft.error = None
        return True

    def _add_graph(self, name: str) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            await self.add_named(name)
            self.host.refresh()

        return add

    def _add_custom(self) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            name = self.host.draft.custom_skill
            if not name.strip():
                self.host.draft.error = "Name the skill."
                self.host.refresh()
                return
            if await self.add_named(name):
                self.host.draft.custom_skill = ""
            else:
                self.host.draft.error = "That skill is already listed."
            self.host.refresh()

        return add

    def _cycle(self, name: str) -> Callable[[], Awaitable[None]]:
        async def cycle() -> None:
            folded = name.casefold()
            self.host.draft.skills = [
                skill.cycled() if skill.name.casefold() == folded else skill
                for skill in self.host.draft.skills
            ]
            self.host.refresh()

        return cycle

    def _remove(self, name: str) -> Callable[[], Awaitable[None]]:
        async def remove() -> None:
            folded = name.casefold()
            self.host.draft.skills = [
                skill
                for skill in self.host.draft.skills
                if skill.name.casefold() != folded
            ]
            self.host.refresh()

        return remove

    async def _back(self) -> None:
        if not self.host.roster.characters:
            return None
        self.host.draft.error = None
        await self.host.go("/characters")

    async def _next(self) -> None:
        if not self.host.draft.skills:
            self.host.draft.error = "Add at least one skill."
            self.host.refresh()
            return
        self.host.draft.error = None
        await self.host.go(DOMAIN)
