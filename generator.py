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
ZONE_COUNT = 4
CAST_SIZE = 10

# Ten people per zone, in zone order. The model names quests. It does not name
# people. A quest may only send the player to talk to someone on its zone's list.
ZONE_CASTS: tuple[tuple[str, ...], ...] = (
    (
        "Mira",
        "Calder",
        "Nia",
        "Oren",
        "Sable",
        "Jun",
        "Petra",
        "Hollis",
        "Vesper",
        "Bram",
    ),
    (
        "Idris",
        "Lumen",
        "Cass",
        "Rowe",
        "Nyx",
        "Torin",
        "Elspeth",
        "Quill",
        "Maren",
        "Soren",
    ),
    ("Anwen", "Brigg", "Cleo", "Dax", "Esme", "Faro", "Gwen", "Hart", "Ivo", "Joss"),
    ("Kira", "Lark", "Moss", "Nell", "Opal", "Pax", "Rhee", "Shae", "Tam", "Ulric"),
)


def forge_step_label(profile: PlayerProfile, index: int) -> str:
    skill = profile.skills[0]
    labels = (
        f"Name four concepts from {skill} toward {profile.goal}",
        "Name four zones and the quests in each",
        "Seat the prewritten cast and map the world",
    )
    return labels[index]


class QuestStub(Model):
    """A quest the forge names. Its lessons are written later."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    speakers: list[str] = Field(min_length=1)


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
    zones: list[ZoneStub] = Field(min_length=ZONE_COUNT, max_length=ZONE_COUNT)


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
                people=list(cast),
                questlines=[
                    Questline(
                        id=quest.id,
                        title=quest.title,
                        summary=quest.summary,
                        speakers=_cast_speakers(quest.speakers, cast, quest.title),
                    )
                    for quest in zone.questlines
                ],
            )
            for zone, cast in zip(outline.zones, ZONE_CASTS, strict=True)
        ],
    )


def _cast_speakers(speakers: list[str], cast: tuple[str, ...], title: str) -> list[str]:
    chosen = [name for name in speakers if name in cast]
    if not chosen:
        raise GenerationError(f"{title} named nobody from that zone's cast.")
    return chosen


def _api_key() -> str:
    key = os.environ.get(XAI_API_KEY_ENV, "").strip()
    if not key:
        raise GenerationError(
            "Set XAI_API_KEY in the environment to generate a world. "
            "The key stays out of the app and out of the repo."
        )
    return key


async def generate_concepts(profile: PlayerProfile) -> list[str]:
    """Four concept names, one per zone, from the stack toward the goal.

    Not connected yet. There is no stand-in list.
    """
    _api_key()
    raise GenerationError(
        "The concept call is not connected yet. "
        f"{profile.domain} toward {profile.goal} was not sent to a model."
    )


async def generate_outline(profile: PlayerProfile, concepts: list[str]) -> WorldOutline:
    """Name four zones and the quests in each. People stay off this call."""
    _api_key()
    raise GenerationError(
        "The zone call is not connected yet. "
        f"{', '.join(concepts)} was not sent to a model."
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
    concepts = await generate_concepts(profile)
    await on_step(1)
    outline = await generate_outline(profile, concepts)
    await on_step(2)
    return map_outline(outline)
