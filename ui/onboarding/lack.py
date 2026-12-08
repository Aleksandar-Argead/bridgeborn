"""The Lack. Fourth onboarding screen, before the hero is named.

The road is four skills. One Grok call proposes them on entry. The player
edits that list, and Next stays closed until four remain.
"""

from collections.abc import Awaitable, Callable, Collection

import flet as ft
from pydantic import ValidationError

from generator import GenerationError, propose_gaps
from models import PlayerProfile, SkillGap, fallback_gaps, skill_groups
from ui.host import Host
from ui.onboarding.parts import (
    CHARACTER,
    GOAL,
    answer_field,
    chip,
    chip_row,
    remember,
    step_copy,
    step_error,
    step_footer,
    step_header,
)
from ui.theme import CONTAINER, ON_SURFACE, ON_SURFACE_VARIANT, OUTLINE_VARIANT
from ui.widgets import notice

ROAD_LENGTH = 4


class GapEditor:
    """The road, in walk order.

    `gaps` is the starting list and is mutated in place. `locked` is skill
    names that cannot be removed, matched ignoring case. Onboarding passes an
    empty locked set. A later screen can open this with the saved road and
    the names that have to stay.
    """

    def __init__(
        self,
        gaps: list[SkillGap],
        locked: Collection[str] = (),
        *,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.gaps = gaps
        self.locked = {name.strip().casefold() for name in locked if name.strip()}
        self.custom = ""
        self.error: str | None = None
        self.on_change = on_change

    def ready(self) -> bool:
        """True when the road has exactly four skills."""

        return len(self.gaps) == ROAD_LENGTH

    def add(self, name: str) -> str | None:
        """Append a graph skill or a typed name. Return an error, or None."""

        cleaned = name.strip()
        if not cleaned:
            return "Name the skill."
        gap = SkillGap(name=cleaned)
        for existing in self.gaps:
            same_id = gap.skill_id is not None and existing.skill_id == gap.skill_id
            same_name = existing.name.casefold() == gap.name.casefold()
            if same_id or same_name:
                return "That skill is already on the road."
        self.gaps.append(gap)
        return None

    def remove(self, index: int) -> bool:
        """Drop one row. False when it is missing or its name is locked."""

        if not 0 <= index < len(self.gaps):
            return False
        if self.gaps[index].name.casefold() in self.locked:
            return False
        del self.gaps[index]
        return True

    def move(self, index: int, delta: int) -> None:
        """Swap a row with the one `delta` places away. A locked name can move."""

        target = index + delta
        if (
            delta == 0
            or not 0 <= index < len(self.gaps)
            or not 0 <= target < len(self.gaps)
        ):
            return
        self.gaps[index], self.gaps[target] = self.gaps[target], self.gaps[index]

    def build(self) -> ft.Control:
        rows: list[ft.Control] = [
            ft.Text(
                f"{len(self.gaps)} of {ROAD_LENGTH}",
                size=12,
                color=ON_SURFACE_VARIANT,
            )
        ]
        if self.error:
            rows.append(notice(self.error))
        for index, gap in enumerate(self.gaps):
            rows.append(self._row(index, gap))
        rows.append(
            answer_field(
                "A skill that is not listed",
                "Flet",
                self.custom,
                remember(self._set_custom),
                multiline=False,
            )
        )
        rows.append(chip_row([chip("Add", self._add_custom())]))
        for caption, group in skill_groups():
            rows.append(
                chip_row(
                    [chip(f"+ {skill.name}", self._add_graph(skill.name)) for skill in group],
                    caption=caption,
                )
            )
        return ft.Column(spacing=16, controls=rows)

    def _row(self, index: int, gap: SkillGap) -> ft.Control:
        locked = gap.name.casefold() in self.locked
        buttons = [
            chip("Up", self._move(index, -1), disabled=index == 0),
            chip(
                "Down",
                self._move(index, 1),
                disabled=index == len(self.gaps) - 1,
            ),
        ]
        if not locked:
            buttons.append(chip("Remove", self._remove(index)))
        return ft.Container(
            padding=12,
            border_radius=8,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Text(
                        f"{index + 1}. {gap.name}",
                        size=16,
                        weight=ft.FontWeight.W_600,
                        color=ON_SURFACE,
                    ),
                    ft.Row(spacing=8, wrap=True, controls=buttons),
                ],
            ),
        )

    def _set_custom(self, value: str) -> None:
        self.custom = value

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _add_custom(self) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            self.error = self.add(self.custom)
            if self.error is None:
                self.custom = ""
            self._notify()

        return add

    def _add_graph(self, name: str) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            self.error = self.add(name)
            self._notify()

        return add

    def _remove(self, index: int) -> Callable[[], Awaitable[None]]:
        async def remove() -> None:
            if self.remove(index):
                self.error = None
            self._notify()

        return remove

    def _move(self, index: int, delta: int) -> Callable[[], Awaitable[None]]:
        async def move() -> None:
            self.move(index, delta)
            self._notify()

        return move


class LackScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.editor = GapEditor(host.draft.gaps, set(), on_change=host.refresh)
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        draft = self.host.draft
        if self.editor.gaps is not draft.gaps:
            self.editor.gaps = draft.gaps
        middle: list[ft.Control] = [
            step_copy(
                "Step 4 · The Lack",
                "What are you missing?",
                "A road is four skills. Add, remove, and reorder them. "
                "This order is the order of the zones.",
            )
        ]
        if self._settled():
            middle.append(self.editor.build())
        else:
            middle.append(
                ft.Text(
                    "Finding the skills you still need.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                )
            )
        bottom: list[ft.Control] = [
            step_error(draft.error),
            step_footer(
                3,
                on_back=self._back,
                on_next=self._next,
                next_disabled=not self._can_advance(),
            ),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                step_header(4),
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

    def _settled(self) -> bool:
        draft = self.host.draft
        return draft.gaps_for == draft.goal.strip() and not draft.proposing

    def _can_advance(self) -> bool:
        return self._settled() and self.editor.ready()

    async def start(self) -> None:
        """Propose once per goal. A failed call keeps its error and the graph list."""

        draft = self.host.draft
        goal = draft.goal.strip()
        if draft.proposing or draft.gaps_for == goal:
            return
        draft.proposing = True
        draft.error = None
        self.host.refresh()
        applied = False
        try:
            try:
                profile = PlayerProfile(
                    skills=list(draft.skills),
                    domain=draft.domain,
                    experience=draft.experience,
                    goal=goal,
                )
            except ValidationError:
                gaps = []
                error = "Add a skill, experience, a domain, and a goal first."
            else:
                try:
                    gaps = await propose_gaps(profile)
                    error = None
                except GenerationError as exc:
                    gaps = fallback_gaps(profile)
                    error = str(exc)
            if draft.goal.strip() == goal:
                self._use(gaps, error)
                applied = True
        finally:
            draft.proposing = False
            if applied:
                draft.gaps_for = goal
            self.host.refresh()
        if not draft.proposing and draft.gaps_for != draft.goal.strip():
            await self.start()

    def _use(self, gaps: list[SkillGap], error: str | None) -> None:
        self.host.draft.gaps = list(gaps)
        self.editor.gaps = self.host.draft.gaps
        self.editor.error = None
        self.host.draft.error = error

    async def _back(self) -> None:
        self.host.draft.gaps = [gap.model_copy() for gap in self.editor.gaps]
        self.host.draft.error = None
        await self.host.go(GOAL)

    async def _next(self) -> None:
        if not self._can_advance():
            return
        self.host.draft.gaps = [gap.model_copy() for gap in self.editor.gaps]
        self.host.draft.error = None
        await self.host.go(CHARACTER)
