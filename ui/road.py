"""Change the road from the quest log.

The Lack editor opens on the saved four gaps. Cleared skills stay locked.
Nothing is written until the player confirms the sheet on this screen.
Cancel returns to the log. Confirm renames only the zones whose skill
changed, drops that zone's old quest progress, and leaves XP where it is.
"""

import logging
from collections.abc import Awaitable, Callable

import flet as ft

from generator import ZONE_COUNT, GenerationError, rename_zone
from models import Progress, Session, SkillGap, World, Zone, road_name, zone_cleared
from ui.host import Host
from ui.onboarding.lack import GapEditor
from ui.theme import (
    CONTAINER,
    ON_SURFACE,
    ON_SURFACE_VARIANT,
    OUTLINE,
    OUTLINE_VARIANT,
    SURFACE,
)
from ui.widgets import bind, notice

log = logging.getLogger("bridgeborn.road")
Action = Callable[[], Awaitable[None]]


def road_sheet(session: Session, gaps: list[SkillGap]) -> tuple[str, str, str, str]:
    """The four sentences the player reads before a road change is written."""

    world = session.world
    if world is None or len(world.zones) != len(gaps):
        return (
            "The road is four skills.",
            "No zone is leaving.",
            "The XP you already earned stays.",
            "",
        )
    completed = session.progress.completed_questline_ids
    staying: list[str] = []
    leaving: list[str] = []
    for zone, gap in zip(world.zones, gaps, strict=True):
        same = zone.skill.casefold() == gap.name.casefold()
        if zone_cleared(zone, completed) and same:
            staying.append(road_name(zone))
        elif not same:
            leaving.append(road_name(zone))
    if not staying:
        done = "No finished zone has to stay."
    elif len(staying) == 1:
        done = f"{staying[0]} stays. It is already done."
    else:
        done = f"{_names(staying)} stay. They are already done."
    if len(leaving) == 1:
        leave = f"{leaving[0]} is leaving. Its quests leave the log."
    elif leaving:
        leave = f"{_names(leaving)} are leaving. Their quests leave the log."
    else:
        leave = "No zone is leaving."
    return (
        done,
        leave,
        "The XP you already earned stays.",
        _next_line(world.zones, completed, gaps),
    )


async def change_road(host: Host, gaps: list[SkillGap]) -> str | None:
    """Write one confirmed road. Return the error to show, or None.

    Level and XP stay. A failed call, or a save the device refuses, puts the
    previous world, gaps, and progress back.
    """

    session = host.session
    if session is None or session.world is None:
        return "There is no world yet."
    world = session.world
    if len(world.zones) != ZONE_COUNT or len(gaps) != ZONE_COUNT:
        return "The road is four skills."
    completed = session.progress.completed_questline_ids
    for zone, gap in zip(world.zones, gaps, strict=True):
        if (
            zone_cleared(zone, completed)
            and zone.skill.casefold() != gap.name.casefold()
        ):
            return "A finished skill has to stay where it is."
    changes = [
        (index, zone, gap)
        for index, (zone, gap) in enumerate(zip(world.zones, gaps, strict=True))
        if zone.skill.casefold() != gap.name.casefold()
    ]
    if not changes:
        return None

    previous_world = world.model_copy(deep=True)
    previous_gaps = [gap.model_copy() for gap in session.profile.gaps]
    previous_progress = session.progress.model_copy(deep=True)
    abandoned = False
    try:
        fresh: list[tuple[int, Zone]] = []
        for index, zone, gap in changes:
            fresh.append((index, await rename_zone(session.profile, zone, gap.name)))
        if _ids_collide(world, fresh):
            raise GenerationError(
                "A renamed quest came back with an id this world already uses."
            )
        await host.abandon_quest_writes()
        abandoned = True
        session.profile.gaps = [gap.model_copy() for gap in gaps]
        for index, renamed in fresh:
            _drop_zone_progress(session.progress, world.zones[index])
            world.zones[index] = renamed
        if not await host.save_session():
            raise GenerationError(
                "The road came back, but this device did not save it."
            )
    except GenerationError as exc:
        session.world = previous_world
        session.profile.gaps = previous_gaps
        _restore_progress(session, previous_progress)
        if abandoned:
            host.consider_preload()
        log.error("road change stopped: %s", exc)
        return str(exc)
    log.info("road changed: %s", ", ".join(gap.name for gap in gaps))
    return None


class RoadScreen:
    """The saved road, then the sheet that says what confirming will do."""

    def __init__(self, host: Host) -> None:
        self.host = host
        self.sheet = False
        self.error: str | None = None
        self.busy = False
        session = host.session
        gaps: list[SkillGap] = []
        locked: list[str] = []
        if session is not None and session.world is not None:
            gaps = [gap.model_copy() for gap in session.profile.gaps]
            locked = [
                zone.skill
                for zone in session.world.zones
                if zone.skill
                and zone_cleared(zone, session.progress.completed_questline_ids)
            ]
        self.editor = GapEditor(gaps, locked, on_change=host.refresh)

    def build(self) -> ft.Control:
        session = self.host.session
        if session is None or session.world is None:
            return ft.Text("No world yet.", size=16, color=ON_SURFACE_VARIANT)
        if self.sheet:
            body: list[ft.Control] = [
                self._title(
                    "Before this happens",
                    "Nothing is written until you confirm.",
                ),
                *[
                    ft.Text(line, size=16, color=ON_SURFACE)
                    for line in road_sheet(session, self.editor.gaps)
                    if line
                ],
            ]
            primary = "Confirm"
            action = self.confirm
            enabled = not self.busy
        else:
            body = [
                self._title(
                    "Change the road",
                    "Finished skills stay put. Replace or reorder the others.",
                ),
                self.editor.build(),
            ]
            if len(session.world.zones) != ZONE_COUNT:
                body.append(
                    ft.Text(
                        "This road is not four zones.",
                        size=14,
                        color=ON_SURFACE_VARIANT,
                    )
                )
            primary = "Review the change"
            action = self.review
            enabled = self._can_review() and not self.busy
        if self.busy:
            body.append(
                ft.Text("Renaming that zone…", size=14, color=ON_SURFACE_VARIANT)
            )
        if self.error:
            body.append(notice(self.error))
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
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
                self._actions(primary, action, enabled=enabled),
            ],
        )

    async def review(self) -> None:
        if self.busy or not self._can_review():
            return
        self.sheet = True
        self.error = None
        self.host.refresh()

    async def confirm(self) -> None:
        if self.busy or not self.sheet:
            return
        self.busy = True
        self.error = None
        self.host.refresh()
        try:
            self.error = await change_road(self.host, list(self.editor.gaps))
        finally:
            self.busy = False
        if self.error is None:
            await self.host.go(self.host.play("/quests"))
            return
        self.host.refresh()

    async def cancel(self) -> None:
        if self.busy:
            return
        await self.host.go(self.host.play("/quests"))

    def _can_review(self) -> bool:
        session = self.host.session
        if session is None or session.world is None:
            return False
        if len(session.world.zones) != ZONE_COUNT or not self.editor.ready():
            return False
        current = [gap.name.casefold() for gap in session.profile.gaps]
        edited = [gap.name.casefold() for gap in self.editor.gaps]
        return edited != current

    def _title(self, title: str, summary: str) -> ft.Control:
        return ft.Column(
            spacing=6,
            controls=[
                ft.Text(title, size=28, weight=ft.FontWeight.W_600, color=ON_SURFACE),
                ft.Text(summary, size=14, color=ON_SURFACE_VARIANT),
            ],
        )

    def _actions(
        self,
        primary: str,
        on_primary: Action,
        *,
        enabled: bool,
    ) -> ft.Control:
        return ft.Container(
            bgcolor=SURFACE,
            padding=ft.Padding.only(left=16, right=16, top=8, bottom=16),
            border=ft.Border.only(top=ft.BorderSide(1, OUTLINE_VARIANT)),
            content=ft.Row(
                spacing=8,
                controls=[
                    self._button("Cancel", self.cancel, strong=False, disabled=self.busy),
                    self._button(primary, on_primary, strong=True, disabled=not enabled),
                ],
            ),
        )

    def _button(
        self,
        label: str,
        action: Action,
        *,
        strong: bool,
        disabled: bool,
    ) -> ft.Control:
        return ft.OutlinedButton(
            expand=True,
            height=48,
            disabled=disabled,
            style=ft.ButtonStyle(
                color=ON_SURFACE,
                side=ft.BorderSide(1, OUTLINE if strong else OUTLINE_VARIANT),
                bgcolor=CONTAINER,
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
            content=ft.Text(
                label,
                size=14,
                weight=ft.FontWeight.W_600,
                color=ON_SURFACE,
            ),
            on_click=bind(action),
        )


def _names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def _next_line(zones: list[Zone], completed: list[str], gaps: list[SkillGap]) -> str:
    """The quest log's next line after this road is written."""

    for zone, gap in zip(zones, gaps, strict=True):
        if zone.skill.casefold() != gap.name.casefold():
            return f"Next: {gap.name}"
        if not zone_cleared(zone, completed):
            return f"Next: {road_name(zone)}"
    return "The road is finished."


def _ids_collide(world: World, fresh: list[tuple[int, Zone]]) -> bool:
    by_index = {index: zone for index, zone in fresh}
    chosen = [
        by_index.get(index, zone) for index, zone in enumerate(world.zones)
    ]
    ids: list[str] = []
    for zone in chosen:
        ids.append(zone.id)
        for quest in zone.questlines:
            ids.append(quest.id)
            ids.extend(dialog.id for dialog in quest.dialogs)
            if quest.miniboss is not None:
                ids.append(quest.miniboss.id)
                ids.extend(game.id for game in quest.miniboss.games)
    return len(ids) != len(set(ids))


def _drop_zone_progress(progress: Progress, zone: Zone) -> None:
    """Forget this zone's quests, dialogs, and minibosses. XP stays."""

    quest_ids = {quest.id for quest in zone.questlines}
    dialog_ids = {dialog.id for quest in zone.questlines for dialog in quest.dialogs}
    boss_ids = {
        quest.miniboss.id for quest in zone.questlines if quest.miniboss is not None
    }
    progress.accepted_questline_ids = [
        item for item in progress.accepted_questline_ids if item not in quest_ids
    ]
    progress.completed_questline_ids = [
        item for item in progress.completed_questline_ids if item not in quest_ids
    ]
    progress.completed_dialog_ids = [
        item for item in progress.completed_dialog_ids if item not in dialog_ids
    ]
    progress.completed_miniboss_ids = [
        item for item in progress.completed_miniboss_ids if item not in boss_ids
    ]


def _restore_progress(session: Session, progress: Progress) -> None:
    current = session.progress
    current.level = progress.level
    current.xp = progress.xp
    current.accepted_questline_ids = list(progress.accepted_questline_ids)
    current.completed_dialog_ids = list(progress.completed_dialog_ids)
    current.completed_questline_ids = list(progress.completed_questline_ids)
    current.completed_miniboss_ids = list(progress.completed_miniboss_ids)
