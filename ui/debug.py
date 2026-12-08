"""Regenerate a world that is already on screen.

The forge and the preload stay as they are. These calls are opt-in from a
debug button: world, zones, and quests name new content, and the existing
preload writes the opening lessons. Lessons rewrites only lessons that were
already written, so a quest the player never opened is still not paid for.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Literal

import flet as ft

from generator import (
    GenerationError,
    forge_world,
    generate_concepts,
    generate_outline,
    generate_quest,
    generate_zone_quests,
    map_outline,
)
from models import Progress, Questline, Session, World, Zone
from ui.host import Host
from ui.theme import CONTAINER, ON_SURFACE, OUTLINE_VARIANT

Scope = Literal["world", "zones", "quests", "lessons"]
Status = Callable[[str], Awaitable[None]]
log = logging.getLogger("bridgeborn.debug")


def confirm_regenerate(
    page: ft.Page, start: Callable[[Scope], Awaitable[None]]
) -> None:
    """Ask which layer to replace. The choice closes the dialog, then runs."""

    def press(scope: Scope) -> Callable[[ft.ControlEvent], Awaitable[None]]:
        async def handle(_: ft.ControlEvent) -> None:
            page.pop_dialog()
            await start(scope)

        return handle

    async def cancel(_: ft.ControlEvent) -> None:
        page.pop_dialog()

    page.show_dialog(
        ft.AlertDialog(
            modal=True,
            title="Regenerate",
            content=ft.Column(
                spacing=8,
                controls=[
                    ft.Text(
                        "Level and XP stay. Progress that no longer matches is cleared.\n\n"
                        "World — a new title, zones, and quests. Opening lessons follow.\n"
                        "Zones — new zones and quests. The title stays.\n"
                        "Quests — new quests in the current zones.\n"
                        "Lessons — rewrite lessons that are already written.",
                        size=16,
                    ),
                    _choice("World", press("world")),
                    _choice("Zones", press("zones")),
                    _choice("Quests", press("quests")),
                    _choice("Lessons", press("lessons")),
                    _choice("Cancel", cancel),
                ],
            ),
        )
    )


def _choice(
    label: str, on_click: Callable[[ft.ControlEvent], Awaitable[None]]
) -> ft.Control:
    """One full-width choice. A dialog's action row would crush five labels."""

    return ft.Container(
        on_click=on_click,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        border_radius=8,
        bgcolor=CONTAINER,
        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
        content=ft.Text(
            label,
            size=14,
            weight=ft.FontWeight.W_600,
            color=ON_SURFACE,
            text_align=ft.TextAlign.CENTER,
        ),
    )


async def run_regenerate(host: Host, scope: Scope, on_status: Status) -> str | None:
    """Replace one layer. Return the error to show, or None when it worked.

    Level and XP stay. Quest progress that referred to something that was
    replaced is dropped. A failed call before the save puts the old content back.
    """

    session = host.session
    if session is None or session.world is None:
        return "There is no world to regenerate."
    log.info("regenerate %s", scope)
    try:
        if scope == "world":
            await _world(host, session, on_status)
        elif scope == "zones":
            await _zones(host, session, on_status)
        elif scope == "quests":
            await _quests(host, session, on_status)
        elif scope == "lessons":
            await _lessons(host, session, on_status)
        else:
            return "That is not something this game can regenerate."
    except GenerationError as exc:
        log.error("regenerate %s stopped: %s", scope, exc)
        return str(exc)
    log.info("regenerate %s done", scope)
    return None


async def _world(host: Host, session: Session, on_status: Status) -> None:
    labels = (
        "Carrying the four skills…",
        "Naming zones and quests…",
        "Mapping the world…",
    )

    async def on_step(index: int) -> None:
        await on_status(labels[index])

    world = await forge_world(session.profile, on_step)
    await _swap_world(host, session, world)
    host.toast("World replaced.")


async def _zones(host: Host, session: Session, on_status: Status) -> None:
    current = _world_of(session)
    await on_status("Carrying the four skills…")
    concepts = await generate_concepts(session.profile)
    await on_status("Naming zones and quests…")
    outline = await generate_outline(session.profile, concepts)
    fresh = map_outline(outline, concepts)
    fresh.title = current.title
    await _swap_world(host, session, fresh)
    host.toast("Zones replaced.")


async def _quests(host: Host, session: Session, on_status: Status) -> None:
    current = _world_of(session)
    replacements: list[tuple[Zone, list[Questline]]] = []
    for zone in current.zones:
        await on_status(f"Naming quests in {zone.name}…")
        replacements.append((zone, await generate_zone_quests(session.profile, zone)))
    ids = [quest.id for _, quests in replacements for quest in quests]
    if len(ids) != len(set(ids)):
        raise GenerationError("Two quests came back with the same id.")
    await host.abandon_quest_writes()
    previous = [(zone, list(zone.questlines)) for zone, _ in replacements]
    progress = _snapshot(session)
    try:
        for zone, quests in previous:
            for quest in quests:
                _drop_quest(session, quest)
        for zone, quests in replacements:
            zone.questlines = quests
        if not await host.save_session():
            raise GenerationError(
                "The quests came back, but this device did not save them."
            )
    except GenerationError:
        for zone, quests in previous:
            zone.questlines = quests
        _restore_progress(session, progress)
        raise
    finally:
        host.consider_preload()
    host.toast("Quests replaced.")


async def _lessons(host: Host, session: Session, on_status: Status) -> None:
    current = _world_of(session)
    targets = [
        (zone, quest)
        for zone in current.zones
        for quest in zone.questlines
        if quest.written()
    ]
    if not targets:
        host.toast("No lessons have been written yet.")
        return
    await host.abandon_quest_writes()
    try:
        for zone, quest in targets:
            await on_status(f"Rewriting {quest.title}…")
            written = await generate_quest(session.profile, zone, quest)
            progress = _snapshot(session)
            _release_reads(session, quest)
            session.replace_questline(written)
            if await host.save_session():
                continue
            session.replace_questline(quest)
            _restore_progress(session, progress)
            raise GenerationError(
                f"{quest.title} came back, but this device did not save it."
            )
    finally:
        host.consider_preload()
    host.toast("Lessons rewritten.")


async def _swap_world(host: Host, session: Session, world: World) -> None:
    """Stop the old lesson writes, store this world, and preload what it opened."""

    await host.abandon_quest_writes()
    previous = session.world
    progress = _snapshot(session)
    try:
        session.world = world
        _clear_quest_progress(session)
        if not await host.save_session():
            session.world = previous
            _restore_progress(session, progress)
            raise GenerationError(
                "The world came back, but this device did not save it."
            )
    finally:
        host.consider_preload()


def _world_of(session: Session) -> World:
    if session.world is None:
        raise GenerationError("There is no world to regenerate.")
    return session.world


def _snapshot(session: Session) -> Progress:
    return session.progress.model_copy(deep=True)


def _restore_progress(session: Session, progress: Progress) -> None:
    current = session.progress
    current.level = progress.level
    current.xp = progress.xp
    current.accepted_questline_ids = list(progress.accepted_questline_ids)
    current.completed_dialog_ids = list(progress.completed_dialog_ids)
    current.completed_questline_ids = list(progress.completed_questline_ids)
    current.completed_miniboss_ids = list(progress.completed_miniboss_ids)


def _clear_quest_progress(session: Session) -> None:
    progress = session.progress
    progress.accepted_questline_ids = []
    progress.completed_dialog_ids = []
    progress.completed_questline_ids = []
    progress.completed_miniboss_ids = []


def _drop_quest(session: Session, quest: Questline) -> None:
    """Forget this quest entirely. XP stays."""

    _release_reads(session, quest)
    progress = session.progress
    progress.accepted_questline_ids = [
        item for item in progress.accepted_questline_ids if item != quest.id
    ]


def _release_reads(session: Session, quest: Questline) -> None:
    """Forget reads and the clear. Leave acceptance, so a taken quest stays taken."""

    dialog_ids = {dialog.id for dialog in quest.dialogs}
    boss = quest.miniboss.id if quest.miniboss is not None else None
    progress = session.progress
    progress.completed_questline_ids = [
        item for item in progress.completed_questline_ids if item != quest.id
    ]
    progress.completed_dialog_ids = [
        item for item in progress.completed_dialog_ids if item not in dialog_ids
    ]
    if boss is None:
        return
    progress.completed_miniboss_ids = [
        item for item in progress.completed_miniboss_ids if item != boss
    ]
