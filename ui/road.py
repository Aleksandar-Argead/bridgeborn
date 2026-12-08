"""Change the road from the quest log.

The Lack editor opens on the saved gaps. Cleared skills stay locked.
Nothing is written until the player confirms the sheet on this screen.
Cancel returns to the log. A road that is still one skill per zone renames
only the zones whose skill changed. Any other road keeps a finished zone's
group, and names or drops zones for groups that appeared or left.
XP stays where it is.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import flet as ft

from generator import GenerationError, cast_for, name_zone, rename_zone
from models import (
    Progress,
    Session,
    SkillGap,
    World,
    Zone,
    gap_groups,
    road_name,
    skill_category,
    zone_cleared,
    zone_skills,
)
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
    """The sentences the player reads before a road change is written."""

    world = session.world
    if world is None or not gaps:
        return (
            "Choose at least one skill.",
            "No zone is leaving.",
            "The XP you already earned stays.",
            "",
        )
    if not _one_to_one(world.zones, gaps):
        return _grouped_sheet(session, gaps)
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
    if not gaps:
        return "Choose at least one skill."
    if not _one_to_one(world.zones, gaps):
        return await _change_grouped(host, gaps)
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
                name
                for zone in session.world.zones
                if zone_cleared(zone, session.progress.completed_questline_ids)
                for name in zone_skills(zone)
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
        if not self.editor.ready():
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


def _one_to_one(zones: list[Zone], gaps: list[SkillGap]) -> bool:
    """True when each zone still holds one skill and the list is the same length."""

    return len(zones) == len(gaps) and all(len(zone_skills(zone)) <= 1 for zone in zones)


def _same_names(left: list[str], right: list[str]) -> bool:
    return [name.casefold() for name in left] == [name.casefold() for name in right]


def _zone_category(zone: Zone) -> str:
    names = zone_skills(zone)
    if not names:
        return "Other skills"
    return skill_category(names[0])


@dataclass
class _Step:
    action: str
    zone: Zone | None
    names: list[str]


def _pull_zone(pool: list[Zone], category: str, names: list[str]) -> Zone | None:
    exact: Zone | None = None
    fuzzy: Zone | None = None
    for zone in pool:
        if _zone_category(zone) != category:
            continue
        if _same_names(zone_skills(zone), names):
            exact = zone
            break
        if fuzzy is None:
            fuzzy = zone
    chosen = exact or fuzzy
    if chosen is not None:
        pool.remove(chosen)
    return chosen


def _group_plan(
    zones: list[Zone], gaps: list[SkillGap], completed: list[str]
) -> tuple[str | None, list[_Step]]:
    """Match the new groups to the zones that already exist.

    A finished zone keeps its skills. Anything else in its category can be
    renamed onto it. A group with no zone is created. A zone with no group
    is dropped, unless that zone is already finished.
    """

    pool = list(zones)
    steps: list[_Step] = []
    for category, grouped in gap_groups(gaps):
        names = [gap.name for gap in grouped]
        zone = _pull_zone(pool, category, names)
        if zone is None:
            steps.append(_Step("create", None, names))
            continue
        if _same_names(zone_skills(zone), names):
            steps.append(_Step("keep", zone, names))
            continue
        if zone_cleared(zone, completed):
            return "A finished zone has to stay.", []
        steps.append(_Step("rename", zone, names))
    for zone in pool:
        if zone_cleared(zone, completed):
            return "A finished zone has to stay.", []
        steps.append(_Step("drop", zone, zone_skills(zone)))
    return None, steps


def _grouped_sheet(session: Session, gaps: list[SkillGap]) -> tuple[str, str, str, str]:
    world = session.world
    if world is None:
        return (
            "Choose at least one skill.",
            "No zone is leaving.",
            "The XP you already earned stays.",
            "",
        )
    completed = session.progress.completed_questline_ids
    error, steps = _group_plan(world.zones, gaps, completed)
    if error:
        return (error, "No zone is leaving.", "The XP you already earned stays.", "")
    staying = [
        road_name(step.zone)
        for step in steps
        if step.action == "keep"
        and step.zone is not None
        and zone_cleared(step.zone, completed)
    ]
    leaving = [
        road_name(step.zone)
        for step in steps
        if step.action in {"rename", "drop"} and step.zone is not None
    ]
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
    return (done, leave, "The XP you already earned stays.", _grouped_next(steps, completed))


def _grouped_next(steps: list[_Step], completed: list[str]) -> str:
    for step in steps:
        if step.action == "drop":
            continue
        if step.action == "keep" and step.zone is not None:
            if zone_cleared(step.zone, completed):
                continue
            return f"Next: {road_name(step.zone)}"
        if step.names:
            return f"Next: {', '.join(step.names)}"
    return "The road is finished."


async def _change_grouped(host: Host, gaps: list[SkillGap]) -> str | None:
    session = host.session
    if session is None or session.world is None:
        return "There is no world yet."
    world = session.world
    completed = session.progress.completed_questline_ids
    error, steps = _group_plan(world.zones, gaps, completed)
    if error:
        return error
    keep_ids = [
        step.zone.id
        for step in steps
        if step.action == "keep" and step.zone is not None
    ]
    if keep_ids == [zone.id for zone in world.zones] and all(
        step.action == "keep" for step in steps
    ):
        return None

    previous_world = world.model_copy(deep=True)
    previous_gaps = [gap.model_copy() for gap in session.profile.gaps]
    previous_progress = session.progress.model_copy(deep=True)
    abandoned = False
    try:
        built: list[Zone] = []
        used_ids = {zone.id for zone in world.zones}
        used_people = {name for zone in world.zones for name in zone.people}
        position = 0
        for step in steps:
            if step.action == "drop":
                continue
            if step.action == "keep" and step.zone is not None:
                built.append(step.zone)
            elif step.action == "rename" and step.zone is not None:
                built.append(
                    await rename_zone(
                        session.profile, step.zone, step.names[0], step.names
                    )
                )
            else:
                people = _fresh_people(position, used_people)
                zone_id = _new_zone_id(skill_category(step.names[0]), used_ids)
                used_ids.add(zone_id)
                created = await name_zone(
                    session.profile,
                    step.names,
                    zone_id=zone_id,
                    people=people,
                    min_level=position + 1,
                    max_level=position + 2,
                )
                used_people.update(created.people)
                built.append(created)
            position += 1
        if _zone_ids_collide(built):
            raise GenerationError(
                "A renamed quest came back with an id this world already uses."
            )
        await host.abandon_quest_writes()
        abandoned = True
        session.profile.gaps = [gap.model_copy() for gap in gaps]
        for step in steps:
            if step.action in {"rename", "drop"} and step.zone is not None:
                _drop_zone_progress(session.progress, step.zone)
        world.zones = built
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


def _fresh_people(index: int, used: set[str]) -> list[str]:
    start = max(index, 0)
    for offset in range(start, start + 8):
        cast = list(cast_for(offset))
        if not any(name in used for name in cast):
            return cast
    return [f"{name} {index + 2}" for name in cast_for(0)]


def _new_zone_id(category: str, used: set[str]) -> str:
    raw = "".join(ch.lower() if ch.isalnum() else "-" for ch in category)
    slug = "-".join(part for part in raw.split("-") if part) or "zone"
    base = f"zone-{slug}"
    candidate = base
    number = 2
    while candidate in used:
        candidate = f"{base}-{number}"
        number += 1
    return candidate


def _zone_ids_collide(zones: list[Zone]) -> bool:
    ids: list[str] = []
    for zone in zones:
        ids.append(zone.id)
        for quest in zone.questlines:
            ids.append(quest.id)
            ids.extend(dialog.id for dialog in quest.dialogs)
            if quest.miniboss is not None:
                ids.append(quest.miniboss.id)
                ids.extend(game.id for game in quest.miniboss.games)
    return len(ids) != len(set(ids))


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
