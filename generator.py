"""World generation through Grok.

The live call is not connected yet. The key is read from the environment at
call time and is never written into the session or the repo.
"""

import os

from models import PlayerProfile, World

XAI_API_KEY_ENV = "XAI_API_KEY"


class GenerationError(Exception):
    """Grok could not return a valid world, or generation is not available."""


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
