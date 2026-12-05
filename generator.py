"""World generation through Grok.

The live calls are not connected yet. The key is read from the environment at
call time and is never written into the session or the repo.

Forging names the world: a bridge from the player's stack to the goal, then
zones and quest titles. Writing a quest is a separate call, made when that
quest is opened. A step is reported only when its query is about to run.
"""

import os
from collections.abc import Awaitable, Callable

from pydantic import Field

from models import Model, PlayerProfile, Questline, World, Zone

XAI_API_KEY_ENV = "XAI_API_KEY"


class GenerationError(Exception):
    """Grok could not return a valid world, or generation is not available."""


FORGE_STEPS = 3


def forge_step_label(profile: PlayerProfile, index: int) -> str:
    skill = profile.skills[0]
    labels = (
        f"Map {skill} toward {profile.goal}",
        "Name the zones and the quests",
        "Map them into one world",
    )
    return labels[index]


class QuestStub(Model):
    """A quest the forge names. Its lessons are written later."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    npc_name: str = Field(min_length=1)


class ZoneStub(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    min_level: int = Field(ge=1)
    max_level: int = Field(ge=1)
    questlines: list[QuestStub] = Field(min_length=1)


class WorldOutline(Model):
    """The small shape a forge call must return. No dialogs, no minibosses."""

    title: str = Field(min_length=1)
    zones: list[ZoneStub] = Field(min_length=1, max_length=2)


def map_outline(outline: WorldOutline) -> World:
    """Turn named zones and quests into a world whose quests are not written yet."""

    return World(
        title=outline.title,
        zones=[
            Zone(
                id=zone.id,
                name=zone.name,
                description=zone.description,
                min_level=zone.min_level,
                max_level=zone.max_level,
                questlines=[
                    Questline(
                        id=quest.id,
                        title=quest.title,
                        summary=quest.summary,
                        npc_name=quest.npc_name,
                    )
                    for quest in zone.questlines
                ],
            )
            for zone in outline.zones
        ],
    )


def _api_key() -> str:
    key = os.environ.get(XAI_API_KEY_ENV, "").strip()
    if not key:
        raise GenerationError(
            "Set XAI_API_KEY in the environment to generate a world. "
            "The key stays out of the app and out of the repo."
        )
    return key


async def generate_bridge(profile: PlayerProfile) -> str:
    """One sentence that ties the player's stack to the goal.

    The outline call uses it so later quests share one bridge. Not connected yet:
    it checks the key and raises. There is no stand-in sentence.
    """
    _api_key()
    raise GenerationError(
        "The bridge call is not connected yet. "
        f"{profile.domain} toward {profile.goal} was not sent to a model."
    )


async def generate_outline(profile: PlayerProfile, bridge: str) -> WorldOutline:
    """Ask for zone and quest titles only. Not connected yet."""
    _api_key()
    raise GenerationError(
        f"The outline call is not connected yet. {bridge} was not sent to a model."
    )


async def generate_quest(
    profile: PlayerProfile, zone: Zone, questline: Questline
) -> Questline:
    """Write one quest's dialogs and miniboss, keeping its id and title.

    Called when the player opens an unwritten quest. Not connected yet.
    """
    _api_key()
    raise GenerationError(
        "The quest call is not connected yet. "
        f"{questline.title} in {zone.name} was not sent to a model."
    )


async def generate_world(profile: PlayerProfile) -> World:
    """Name a world. Lessons are not part of this call."""

    async def ignore(_: int) -> None:
        return None

    return await forge_world(profile, ignore)


async def forge_world(
    profile: PlayerProfile, on_step: Callable[[int], Awaitable[None]]
) -> World:
    """Run the naming queries, then map them into a world of unwritten quests.

    `on_step` is called with the index that is about to run. A query that never
    starts is never reported, so the screen does not mark work that did not happen.
    """
    _api_key()
    await on_step(0)
    bridge = await generate_bridge(profile)
    await on_step(1)
    outline = await generate_outline(profile, bridge)
    await on_step(2)
    return map_outline(outline)
