"""World generation through Grok.

The live call is not connected yet. The key is read from the environment at
call time and is never written into the session or the repo.

Forging is several queries, then a map of those answers into one world.
`forge_world` reports a step only when that query is about to run. A step
that was never reported did not happen.
"""

import os
from collections.abc import Awaitable, Callable

from models import PlayerProfile, World

XAI_API_KEY_ENV = "XAI_API_KEY"


class GenerationError(Exception):
    """Grok could not return a valid world, or generation is not available."""


FORGE_STEPS = 4


def forge_step_label(profile: PlayerProfile, index: int) -> str:
    skill = profile.skills[0]
    labels = (
        f"Map {skill} toward {profile.goal}",
        "Chart the zones and their level bands",
        "Write the topics, questlines, and beats",
        "Map them into one world",
    )
    return labels[index]


def _api_key() -> str:
    key = os.environ.get(XAI_API_KEY_ENV, "").strip()
    if not key:
        raise GenerationError(
            "Set XAI_API_KEY in the environment to generate a world. "
            "The key stays out of the app and out of the repo."
        )
    return key


async def generate_world(profile: PlayerProfile) -> World:
    """Return a structured world for this profile.

    When the call is connected it will ask Grok for a World, parse that model,
    retry once, and then raise GenerationError. There is no silent stand-in world.
    """
    _api_key()
    raise GenerationError(
        "World generation is not connected yet. "
        f"{profile.domain} toward {profile.goal} was not sent to a model."
    )


async def forge_world(
    profile: PlayerProfile, on_step: Callable[[int], Awaitable[None]]
) -> World:
    """Run the forging queries in order and map them into a world.

    `on_step` is called with the index that is about to run. Later queries join
    here. Until they are connected, the first step is reported and then this
    raises, so the screen does not mark work that never ran.
    """
    _api_key()
    await on_step(0)
    return await generate_world(profile)
