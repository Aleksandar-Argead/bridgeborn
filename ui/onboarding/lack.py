"""The Lack. Fourth onboarding screen, before the hero is named.

One Grok call proposes skills on entry. The player edits that list. Skills
that share a category share a zone, and another category opens another zone.
Next stays closed until at least one skill remains.
"""

from collections.abc import Awaitable, Callable, Collection

import flet as ft
from pydantic import ValidationError

from generator import GenerationError, propose_gaps
from models import PlayerProfile, SkillGap, fallback_gaps, gap_groups, skill_groups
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
from ui.theme import CONTAINER, ON_SURFACE, ON_SURFACE_VARIANT, OUTLINE_VARIANT, PRIMARY
from ui.widgets import notice

class GapEditor:
    """The road, in walk order.

    `gaps` is the starting list and is mutated in place. `locked` is skill
    names that cannot be removed or moved, matched ignoring case. Onboarding
    passes an empty locked set. A later screen can open this with the saved
    road and the names that have to stay. Any other row can be replaced or
    reordered. A locked row also stays at its index: nothing that would shift
    it is allowed.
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
        self.replacing: int | None = None
        self.on_change = on_change

    def ready(self) -> bool:
        """True when the road has at least one skill."""

        return len(self.gaps) >= 1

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
        """Drop one row. False when it is missing, locked, or a later row is locked.

        A later locked row would shift up. That row cannot move, so the
        removal is refused. Replace the skill in place instead.
        """

        if not self._can_remove(index):
            return False
        del self.gaps[index]
        if self.replacing is None:
            return True
        if self.replacing == index:
            self.replacing = None
        elif self.replacing > index:
            self.replacing -= 1
        return True

    def replace(self, index: int, name: str) -> str | None:
        """Put a different skill in an unlocked row. The other rows stay put."""

        if not 0 <= index < len(self.gaps):
            return "That row is not on the road."
        if self._is_locked(index):
            return "That skill stays."
        cleaned = name.strip()
        if not cleaned:
            return "Name the skill."
        gap = SkillGap(name=cleaned)
        for other, existing in enumerate(self.gaps):
            if other == index:
                continue
            same_id = gap.skill_id is not None and existing.skill_id == gap.skill_id
            same_name = existing.name.casefold() == gap.name.casefold()
            if same_id or same_name:
                return "That skill is already on the road."
        self.gaps[index] = gap
        self.replacing = None
        return None

    def move(self, index: int, delta: int) -> None:
        """Swap an unlocked row with the next unlocked row in that direction.

        A locked row stays where it is. The swap skips a locked neighbor
        instead of moving it.
        """

        target = self._toward(index, delta)
        if target is None:
            return
        self.gaps[index], self.gaps[target] = self.gaps[target], self.gaps[index]
        if self.replacing == index:
            self.replacing = target
        elif self.replacing == target:
            self.replacing = index

    def build(self) -> ft.Control:
        groups = gap_groups(self.gaps)
        zone_word = "zone" if len(groups) == 1 else "zones"
        rows: list[ft.Control] = [
            ft.Text(
                f"{len(self.gaps)} skills · {len(groups)} {zone_word}",
                size=12,
                color=ON_SURFACE_VARIANT,
            )
        ]
        for category, grouped in groups:
            rows.append(
                ft.Text(
                    f"{category}: {', '.join(gap.name for gap in grouped)}",
                    size=12,
                    color=ON_SURFACE_VARIANT,
                )
            )
        if self.error:
            rows.append(notice(self.error))
        for index, gap in enumerate(self.gaps):
            rows.append(self._row(index, gap))
        replacing = self._replacing_gap()
        if replacing is not None:
            rows.append(
                ft.Text(
                    f"Replacing {self.replacing + 1}. {replacing.name}.",
                    size=14,
                    color=ON_SURFACE,
                )
            )
        rows.append(
            answer_field(
                "A skill that is not listed",
                "Flet",
                self.custom,
                remember(self._set_custom),
                multiline=False,
            )
        )
        rows.append(
            chip_row([chip("Replace" if replacing is not None else "Add", self._add_custom())])
        )
        for caption, group in skill_groups():
            rows.append(
                chip_row(
                    [chip(f"+ {skill.name}", self._add_graph(skill.name)) for skill in group],
                    caption=caption,
                )
            )
        return ft.Column(spacing=16, controls=rows)

    def _row(self, index: int, gap: SkillGap) -> ft.Control:
        locked = self._is_locked(index)
        buttons = [
            chip("Up", self._move(index, -1), disabled=self._toward(index, -1) is None),
            chip("Down", self._move(index, 1), disabled=self._toward(index, 1) is None),
        ]
        lines: list[ft.Control] = [
            ft.Text(
                f"{index + 1}. {gap.name}",
                size=16,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            )
        ]
        if locked:
            lines.append(ft.Text("This skill stays.", size=12, color=ON_SURFACE_VARIANT))
        else:
            if self._can_remove(index):
                buttons.append(chip("Remove", self._remove(index)))
            # Onboarding has nothing locked, so remove and add are enough.
            # A locked neighbor cannot shift, so that row is replaced in place.
            if self.locked:
                buttons.append(chip("Replace", self._start_replace(index)))
        lines.append(ft.Row(spacing=8, wrap=True, controls=buttons))
        return ft.Container(
            padding=12,
            border_radius=8,
            bgcolor=CONTAINER,
            border=ft.Border.all(1, OUTLINE_VARIANT),
            content=ft.Column(spacing=8, controls=lines),
        )

    def _is_locked(self, index: int) -> bool:
        return (
            0 <= index < len(self.gaps)
            and self.gaps[index].name.casefold() in self.locked
        )

    def _can_remove(self, index: int) -> bool:
        if not 0 <= index < len(self.gaps) or self._is_locked(index):
            return False
        return not any(
            self._is_locked(later) for later in range(index + 1, len(self.gaps))
        )

    def _toward(self, index: int, delta: int) -> int | None:
        """The next unlocked row in that direction, or None when the row cannot move."""

        if delta == 0 or not 0 <= index < len(self.gaps) or self._is_locked(index):
            return None
        step = 1 if delta > 0 else -1
        cursor = index + step
        while 0 <= cursor < len(self.gaps):
            if not self._is_locked(cursor):
                return cursor
            cursor += step
        return None

    def _replacing_gap(self) -> SkillGap | None:
        if self.replacing is None or not 0 <= self.replacing < len(self.gaps):
            return None
        return self.gaps[self.replacing]

    def _take(self, name: str) -> str | None:
        if self.replacing is None:
            return self.add(name)
        return self.replace(self.replacing, name)

    def _set_custom(self, value: str) -> None:
        self.custom = value

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _add_custom(self) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            self.error = self._take(self.custom)
            if self.error is None:
                self.custom = ""
            self._notify()

        return add

    def _add_graph(self, name: str) -> Callable[[], Awaitable[None]]:
        async def add() -> None:
            self.error = self._take(name)
            self._notify()

        return add

    def _start_replace(self, index: int) -> Callable[[], Awaitable[None]]:
        async def start() -> None:
            if self._is_locked(index):
                return
            self.replacing = index
            self.error = None
            self._notify()

        return start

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
                "Pick every skill you still need. Skills in the same group share a zone. "
                "Add, remove, and reorder them. A new group opens another zone.",
            )
        ]
        if self._settled():
            middle.append(self.editor.build())
        else:
            middle.append(self._loading())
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

    def _loading(self) -> ft.Control:
        """Shown while the missing skills are still being proposed."""

        return ft.Column(
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.ProgressRing(width=28, height=28, stroke_width=3, color=PRIMARY),
                ft.Text(
                    "Finding the skills you still need.",
                    size=14,
                    color=ON_SURFACE_VARIANT,
                    text_align=ft.TextAlign.CENTER,
                ),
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
