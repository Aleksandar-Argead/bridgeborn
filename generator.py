"""World generation through Grok.

The key is read from the environment, or from a local `.env`, at call time. It
is never written into the session, the request body, or an error string.

Forging groups the chosen skills into zones, then asks for those zones and
their quest titles. The quests a level 1 player can enter are written before
the forge returns, so the first zone is ready to play. Later quests stay
separate calls: level 2 starts once four are cleared, and anything past that
is written when the player opens it. A step is reported only when its query
is about to run. A failed call raises `GenerationError` and does not invent a
stand-in world. The same forge keeps every step that already returned, so the
next try runs only the step that stopped, and only the opening quests that are
still unwritten. A world that cannot be seated is named again. A response with
no JSON, a refusal, a failed or incomplete status, or an empty skill list is
that same failure.

Each step and each Grok call is logged. The API key is never written to a log
line, including when a failure message would otherwise repeat it.
"""

import asyncio
import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TypeVar

from pydantic import Field, ValidationError

from models import (
    DialogBlock,
    Miniboss,
    Model,
    MultipleChoiceGame,
    PlayerProfile,
    Questline,
    SkillGap,
    TeachingDialog,
    World,
    Zone,
    gap_groups,
    skill_graph,
)

XAI_API_KEY_ENV = "XAI_API_KEY"
XAI_MODEL_ENV = "XAI_MODEL"
XAI_URL = "https://api.x.ai/v1/responses"
DEFAULT_MODEL = "grok-4.7"
XAI_TIMEOUT = 90
ModelT = TypeVar("ModelT", bound=Model)
log = logging.getLogger("bridgeborn.generator")


class GenerationError(Exception):
    """Grok could not return a valid world, or generation is not available."""


FORGE_STEPS = 4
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


def cast_for(index: int) -> tuple[str, ...]:
    """Ten people for this zone. The first zones use the prewritten casts.

    A later zone reuses a cast with a generation mark so the names stay unique.
    """

    if index < 0:
        index = 0
    if index < len(ZONE_CASTS):
        return ZONE_CASTS[index]
    generation = index // len(ZONE_CASTS) + 1
    base = ZONE_CASTS[index % len(ZONE_CASTS)]
    return tuple(f"{name} {generation}" for name in base)


def forge_step_label(profile: PlayerProfile, index: int) -> str:
    groups = gap_groups(profile.gaps)
    if groups:
        flat = [gap.name for _, grouped in groups for gap in grouped]
        count = len(groups)
        zone_word = "zone" if count == 1 else "zones"
        first = (
            f"Carry {len(flat)} skills across {count} {zone_word}: "
            + ", ".join(flat)
        )
        second = f"Name {count} {zone_word} and the quests in each"
    else:
        first = "Carry the chosen skills"
        second = "Name the zones and the quests in each"
    labels = (
        first,
        second,
        "Seat the prewritten cast and map the world",
        "Write the opening quests",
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
    zones: list[ZoneStub] = Field(min_length=1)


def _normalize_groups(
    concepts: list[str] | list[list[str]] | None,
) -> list[list[str]] | None:
    """Zone skill lists. A flat list is one skill per zone, the old shape."""

    if concepts is None:
        return None
    if not concepts:
        return []
    first = concepts[0]
    if isinstance(first, str):
        return [[name] for name in concepts]  # type: ignore[misc]
    return [list(group) for group in concepts]  # type: ignore[union-attr]


def map_outline(
    outline: WorldOutline, concepts: list[str] | list[list[str]] | None = None
) -> World:
    """Turn named zones and quests into a world whose quests are not written yet.

    `concepts` are the skills in each zone, in zone order. A flat list is one
    skill per zone. The model names the place. It does not get to rename or
    drop a skill. An outline mapped without concepts, such as a world saved
    before the road, leaves the skills blank.
    """

    groups = _normalize_groups(concepts)
    if groups is not None and len(groups) != len(outline.zones):
        raise GenerationError("The named zones do not match the skill groups.")
    zones: list[Zone] = []
    for index, zone in enumerate(outline.zones):
        cast = cast_for(index)
        names = [] if groups is None else groups[index]
        zones.append(
            Zone(
                id=zone.id,
                name=zone.name,
                skill=names[0] if names else "",
                skills=list(names),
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
        )
    return World(title=outline.title, zones=zones)


def _cast_speakers(speakers: list[str], cast: tuple[str, ...], title: str) -> list[str]:
    chosen = [name for name in speakers if name in cast]
    if not chosen:
        raise GenerationError(f"{title} named nobody from that zone's cast.")
    return chosen


def _load_env_file() -> None:
    """Read a local `.env` into the process if the variable is not already set.

    `python main.py` does not load that file on its own. An existing environment
    variable wins, so a shell export is not overwritten.
    """

    if os.environ.get(XAI_API_KEY_ENV, "").strip():
        return
    path = Path(__file__).resolve().parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip()
        value = value.strip().strip("'").strip('"')
        if name and name not in os.environ:
            os.environ[name] = value


def _api_key() -> str:
    _load_env_file()
    key = os.environ.get(XAI_API_KEY_ENV, "").strip()
    if not key:
        raise GenerationError(
            "Set XAI_API_KEY in the environment to generate a world. "
            "The key stays out of the app and out of the repo."
        )
    return key


class WrittenChoice(Model):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class WrittenGame(Model):
    """One multiple-choice trial. A dedicated shape, so the schema has no union."""

    id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    choices: list[WrittenChoice] = Field(min_length=2, max_length=4)
    correct_choice_id: str = Field(min_length=1)
    explanation: str = Field(min_length=1)

    def as_game(self, quest_id: str) -> MultipleChoiceGame:
        return MultipleChoiceGame(
            id=_scoped_id(quest_id, self.id),
            prompt=self.prompt,
            choices=[{"id": choice.id, "text": choice.text} for choice in self.choices],
            correct_choice_id=self.correct_choice_id,
            explanation=self.explanation,
        )


class WrittenDialog(Model):
    id: str = Field(min_length=1)
    npc_name: str = Field(min_length=1)
    paragraphs: list[DialogBlock] = Field(min_length=1, max_length=6)
    familiarity_anchor: str = ""

    def as_dialog(self, quest_id: str) -> TeachingDialog:
        return TeachingDialog(
            id=_scoped_id(quest_id, self.id),
            npc_name=self.npc_name,
            paragraphs=self.paragraphs,
            familiarity_anchor=self.familiarity_anchor or None,
        )


class WrittenBoss(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    intro: str = Field(min_length=1)
    game: WrittenGame


class WrittenQuest(Model):
    """Dialogs and one miniboss for a quest the forge already named."""

    dialogs: list[WrittenDialog] = Field(min_length=2, max_length=3)
    miniboss: WrittenBoss


async def generate_concepts(profile: PlayerProfile) -> list[list[str]]:
    """The chosen skills, grouped into zones. This does not call the model.

    Skills that share a graph category share a zone. An empty road is a
    GenerationError. Any other length is allowed.
    """

    groups = gap_groups(profile.gaps)
    if not groups:
        raise GenerationError(
            "Choose at least one skill before a world is forged."
        )
    concepts = [[gap.name for gap in grouped] for _, grouped in groups]
    log.info(
        "carrying skills: %s",
        "; ".join(", ".join(names) for names in concepts),
    )
    return concepts


def _reject_zone_count(outline: WorldOutline, count: int) -> None:
    if len(outline.zones) != count:
        raise GenerationError(
            f"Grok named {len(outline.zones)} zones, not {count}."
        )


async def generate_outline(
    profile: PlayerProfile, concepts: list[str] | list[list[str]]
) -> WorldOutline:
    """Name one zone per skill group, and the quests in each. People stay off this call."""

    groups = _normalize_groups(concepts) or []
    if not groups:
        raise GenerationError("Choose at least one skill before the zones are named.")
    count = len(groups)
    zone_word = "zone" if count == 1 else "zones"
    skill_lines = "\n".join(
        f"{index + 1}. {', '.join(names)}" for index, names in enumerate(groups)
    )
    bands = ", ".join(f"{index + 1}-{index + 2}" for index in range(count))
    speakers = "\n".join(
        f"Zone {index + 1} ({', '.join(names)}) may only use: "
        f"{', '.join(cast_for(index))}."
        for index, names in enumerate(groups)
    )
    log.info(
        "naming zones for %s",
        "; ".join(", ".join(names) for names in groups),
    )
    outline = await _complete(
        WorldOutline,
        "world_outline",
        (
            f"Name a world of exactly {count} {zone_word}, in the order given. "
            "Each line is one zone and the skills that share it. Do not rename a "
            "skill, drop one, split a zone, or change their order. Name only a "
            "short fantasy place, a one-sentence description, and one to three "
            "quests that teach that zone's skills. A quest is a title, a "
            "one-sentence summary of what it teaches, and the people the player "
            "will talk to. Do not write dialogs. Ids are short unique slugs. "
            "Level bands rise across the zones and do not overlap: "
            f"{bands}. "
            "speakers must be copied from that zone's allowed list. Do not invent "
            "people."
        ),
        (
            f"World for someone who knows {', '.join(profile.skill_names())} "
            f"in {profile.domain} and wants {profile.goal}.\n"
            f"Zones, in order:\n{skill_lines}\n{speakers}"
        ),
        accept=lambda proposal: _reject_zone_count(proposal, count),
    )
    _log_outline(outline)
    return outline


def _log_outline(outline: WorldOutline) -> None:
    zones = "; ".join(
        f"{zone.name} ({len(zone.questlines)} quests)" for zone in outline.zones
    )
    log.info("named world %r: %s", outline.title, zones)


class ZoneQuestList(Model):
    """Quest titles for one zone that already exists. No dialogs."""

    questlines: list[QuestStub] = Field(min_length=1, max_length=3)


async def generate_zone_quests(profile: PlayerProfile, zone: Zone) -> list[Questline]:
    """Name this zone's quests again. People and the zone itself stay."""

    cast = tuple(zone.people)
    if not cast:
        raise GenerationError(f"{zone.name} has nobody to give its quests.")
    log.info("naming quests in %s", zone.name)
    result = await _complete(
        ZoneQuestList,
        "zone_quests",
        (
            "Name one to three quests for this one zone. A quest is a title, a "
            "one-sentence summary of what it teaches, and the people the player "
            "will talk to. Do not write dialogs. Ids are short unique slugs. "
            "speakers must be copied from the allowed list. Do not invent people."
        ),
        (
            f"Player knows {', '.join(profile.skill_names())} in {profile.domain}.\n"
            f"Goal: {profile.goal}.\n"
            f"Zone: {zone.name}. {zone.description}\n"
            f"Allowed speakers: {', '.join(cast)}."
        ),
    )
    try:
        quests = [
            Questline(
                id=_scoped_id(zone.id, quest.id),
                title=quest.title,
                summary=quest.summary,
                speakers=_cast_speakers(quest.speakers, cast, quest.title),
            )
            for quest in result.questlines
        ]
    except GenerationError:
        log.error("quests for %s named nobody on its cast", zone.name)
        raise
    if len({quest.id for quest in quests}) != len(quests):
        raise GenerationError(f"{zone.name} named two quests with the same id.")
    log.info("named %s quests in %s", len(quests), zone.name)
    return quests


class RenamedPlace(Model):
    """A new place and unwritten quest titles for one zone. No dialogs."""

    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    questlines: list[QuestStub] = Field(min_length=1, max_length=3)


async def rename_zone(
    profile: PlayerProfile,
    zone: Zone,
    skill: str,
    skills: list[str] | None = None,
) -> Zone:
    """Rename this zone's place and its quest titles for a new skill group.

    The people, the id, and the level band stay. The quests come back
    unwritten. This call does not write their lessons. `skills` is the whole
    group; `skill` is the name used when the group is a single skill.
    """

    taught = [name.strip() for name in (skills if skills is not None else [skill]) if name.strip()]
    if not taught:
        taught = [skill]
    shown = ", ".join(taught)
    cast = tuple(zone.people)
    if not cast:
        raise GenerationError(f"{zone.name} has nobody to give its quests.")
    log.info("renaming %s for %s", zone.name, shown)
    result = await _complete(
        RenamedPlace,
        "renamed_zone",
        (
            "Rename one zone's place and its quest titles for the skills it "
            "teaches now. Those skill names are fixed. Do not rename one, drop "
            "one, or invent a different one. Return a short fantasy place name, "
            "a one-sentence description, and one to three quests. A quest is a "
            "title, a one-sentence summary of what it teaches, and the people "
            "the player will talk to. Do not write dialogs or a miniboss. Ids "
            "are short unique slugs. speakers must be copied from the allowed "
            "list. Do not invent people."
        ),
        (
            f"Player knows {', '.join(profile.skill_names())} in {profile.domain}.\n"
            f"Goal: {profile.goal}.\n"
            f"The skill this zone teaches now: {shown}.\n"
            f"The place it replaces: {zone.name}. {zone.description}\n"
            f"Allowed speakers: {', '.join(cast)}."
        ),
    )
    try:
        quests = [
            Questline(
                id=_scoped_id(zone.id, quest.id),
                title=quest.title,
                summary=quest.summary,
                speakers=_cast_speakers(quest.speakers, cast, quest.title),
            )
            for quest in result.questlines
        ]
    except GenerationError:
        log.error("rename of %s named nobody on its cast", zone.name)
        raise
    if len({quest.id for quest in quests}) != len(quests):
        raise GenerationError(f"{zone.name} named two quests with the same id.")
    log.info("renamed %s to %s with %s quests", zone.name, result.name, len(quests))
    return zone.model_copy(
        update={
            "name": result.name,
            "description": result.description,
            "skill": taught[0],
            "skills": taught,
            "questlines": quests,
        }
    )


async def name_zone(
    profile: PlayerProfile,
    skills: list[str],
    *,
    zone_id: str,
    people: list[str],
    min_level: int,
    max_level: int,
) -> Zone:
    """Name a new zone for one group of skills. Its quests come back unwritten."""

    taught = [name.strip() for name in skills if name.strip()]
    if not taught:
        raise GenerationError("A new zone needs at least one skill.")
    cast = tuple(people)
    if not cast:
        raise GenerationError("A new zone has nobody to give its quests.")
    shown = ", ".join(taught)
    log.info("naming a zone for %s", shown)
    result = await _complete(
        RenamedPlace,
        "named_zone",
        (
            "Name one new zone for a group of skills that share it. The skill "
            "names are fixed. Do not rename one, drop one, or invent a different "
            "skill. Return a short fantasy place name, a one-sentence description, "
            "and one to three quests that teach those skills. A quest is a title, "
            "a one-sentence summary, and the people the player will talk to. Do "
            "not write dialogs or a miniboss. Ids are short unique slugs. "
            "speakers must be copied from the allowed list. Do not invent people."
        ),
        (
            f"Player knows {', '.join(profile.skill_names())} in {profile.domain}.\n"
            f"Goal: {profile.goal}.\n"
            f"Skills this zone teaches: {shown}.\n"
            f"Allowed speakers: {', '.join(cast)}."
        ),
    )
    try:
        quests = [
            Questline(
                id=_scoped_id(zone_id, quest.id),
                title=quest.title,
                summary=quest.summary,
                speakers=_cast_speakers(quest.speakers, cast, quest.title),
            )
            for quest in result.questlines
        ]
    except GenerationError:
        log.error("new zone for %s named nobody on its cast", shown)
        raise
    if len({quest.id for quest in quests}) != len(quests):
        raise GenerationError("A new zone named two quests with the same id.")
    log.info("named %s with %s quests", result.name, len(quests))
    return Zone(
        id=zone_id,
        name=result.name,
        skill=taught[0],
        skills=taught,
        description=result.description,
        min_level=min_level,
        max_level=max_level,
        people=list(cast),
        questlines=quests,
    )


async def generate_quest(
    profile: PlayerProfile, zone: Zone, questline: Questline
) -> Questline:
    """Write one quest's dialogs and miniboss, keeping its id, title, and speakers."""
    allowed = questline.speakers or list(zone.people)
    if not allowed:
        raise GenerationError(f"{questline.title} has nobody to talk to.")
    log.info(
        "writing quest %r in %s; speakers: %s",
        questline.title,
        zone.name,
        ", ".join(allowed),
    )
    written = await _complete(
        WrittenQuest,
        "quest",
        (
            "Write one teaching quest. Two or three dialogs, then one miniboss. "
            "Each dialog is two to six blocks from one speaker, in reading order. "
            "A block with an empty language is one or two short sentences. "
            "A block with a language is a code block: language is a short tag such "
            "as python, go, ts, or sql, and text is only the code, at most twelve "
            "lines, with no backticks and no sentence around it. The first block is "
            "prose. When the lesson is syntax, an API, or a command, include one "
            "code block and explain it in the prose around it. Do not put code "
            "inside a prose block. "
            "familiarity_anchor is one sentence that ties the new idea to a skill "
            "the player already has. Use an empty string when there is no honest "
            "anchor. "
            "npc_name must be copied from the allowed speakers. Do not invent people. "
            "The miniboss is one multiple-choice question with three or four choices. "
            "correct_choice_id must be one of those choice ids. Teach the goal, using "
            "the player's domain for the examples. Ids are short unique slugs."
        ),
        (
            f"Player knows {', '.join(profile.skill_names())} in {profile.domain}.\n"
            f"Goal: {profile.goal}.\n"
            f"Zone: {zone.name}. {zone.description}\n"
            f"Quest: {questline.title}. {questline.summary}\n"
            f"Allowed speakers: {', '.join(allowed)}."
        ),
    )
    try:
        seated = _seat_quest(questline, written)
    except GenerationError as exc:
        log.error("quest %r could not be seated: %s", questline.title, exc)
        raise
    boss = seated.miniboss.name if seated.miniboss is not None else "none"
    log.info(
        "wrote quest %r: %s dialogs, miniboss %r",
        seated.title,
        len(seated.dialogs),
        boss,
    )
    return seated


def _seat_quest(questline: Questline, written: WrittenQuest) -> Questline:
    """Keep the name the forge already saved. The model cannot rename the quest."""

    try:
        return questline.model_copy(
            update={
                "dialogs": [
                    dialog.as_dialog(questline.id) for dialog in written.dialogs
                ],
                "miniboss": Miniboss(
                    id=_scoped_id(questline.id, written.miniboss.id),
                    name=written.miniboss.name,
                    intro=written.miniboss.intro,
                    games=[written.miniboss.game.as_game(questline.id)],
                ),
            }
        )
    except ValidationError as exc:
        raise GenerationError(
            f"{questline.title} came back in a shape this game cannot play."
        ) from exc


def _scoped_id(quest_id: str, raw: str) -> str:
    slug = raw.strip().replace(" ", "-")
    if slug.startswith(f"{quest_id}-"):
        return slug
    return f"{quest_id}-{slug}"


async def _complete(
    model: type[ModelT],
    schema_name: str,
    instructions: str,
    prompt: str,
    *,
    accept: Callable[[ModelT], None] | None = None,
    reasoning: str | None = None,
) -> ModelT:
    """Ask Grok for one structured answer. One retry, then a visible error.

    `accept` rejects a parsed answer for that same retry. Callers that omit it
    are unchanged. `reasoning` sets `reasoning.effort` when the call should not
    use the model's default. Omit it to leave that default in place.
    """

    key = _api_key()
    model_name = os.environ.get(XAI_MODEL_ENV, "").strip() or DEFAULT_MODEL
    body: dict[str, object] = {
        "model": model_name,
        "instructions": instructions,
        "input": prompt,
        "text": {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "schema": _strict_schema(model),
                "strict": True,
            }
        },
    }
    if reasoning is not None:
        body["reasoning"] = {"effort": reasoning}
    log.debug("grok prompt for %s (%s chars): %s", schema_name, len(prompt), prompt)
    last = "Grok did not return a usable answer."
    for attempt in range(1, 3):
        started = time.perf_counter()
        log.info(
            "grok %s attempt %s, model %s, reasoning %s",
            schema_name,
            attempt,
            model_name,
            reasoning or "default",
        )
        try:
            payload = await asyncio.to_thread(_post, key, body)
            parsed = model.model_validate(_output_json(payload))
            if accept is not None:
                accept(parsed)
        except GenerationError as exc:
            last = _safe(str(exc), key)
            log.warning(
                "grok %s attempt %s failed after %.2fs: %s",
                schema_name,
                attempt,
                time.perf_counter() - started,
                last,
            )
            continue
        except ValidationError:
            last = "Grok returned an answer this game cannot use."
            log.warning(
                "grok %s attempt %s failed after %.2fs: %s",
                schema_name,
                attempt,
                time.perf_counter() - started,
                last,
            )
            continue
        log.info(
            "grok %s attempt %s ok in %.2fs",
            schema_name,
            attempt,
            time.perf_counter() - started,
        )
        return parsed
    log.error("grok %s stopped: %s", schema_name, last)
    raise GenerationError(last)


def _post(key: str, body: dict[str, object]) -> dict[str, object]:
    request = urllib.request.Request(
        XAI_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "Bridgeborn",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=XAI_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise GenerationError(f"Grok refused the call ({exc.code}).") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GenerationError("Grok did not answer.") from exc
    if not isinstance(payload, dict):
        raise GenerationError("Grok returned something that was not an answer.")
    return payload


def _output_json(payload: dict[str, object]) -> dict[str, object]:
    """The first JSON object in the response's text.

    No text, a refusal, or a failed or incomplete response is an empty
    generation. Text that is not a JSON object is the wrong shape. A usable
    object is kept even when the status says the response was cut short.
    """

    texts, refused = _candidate_texts(payload)
    for text in texts:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise GenerationError(_no_answer(payload, texts, refused))


def _candidate_texts(payload: dict[str, object]) -> tuple[list[str], bool]:
    """Message text, and whether the model refused. Reasoning is not an answer."""

    texts: list[str] = []
    refused = False
    output = payload.get("output")
    if isinstance(output, list):
        for item in output:
            if not isinstance(item, dict) or item.get("type") == "reasoning":
                continue
            if item.get("type") == "refusal":
                refused = True
            content = item.get("content")
            if isinstance(content, str):
                texts.append(content)
                continue
            if not isinstance(content, list):
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "refusal":
                    refused = True
                    continue
                text = part.get("text")
                if isinstance(text, str):
                    texts.append(text)
    if not any(text.strip() for text in texts) and isinstance(
        payload.get("output_text"), str
    ):
        texts.append(payload["output_text"])
    return texts, refused


def _no_answer(payload: dict[str, object], texts: list[str], refused: bool) -> str:
    """Why this response cannot be used. Blank text is not a generated answer."""

    if any(text.strip() for text in texts):
        return "Grok did not return the expected shape."
    if refused:
        return "Grok refused to generate an answer."
    status = payload.get("status")
    if status == "failed":
        return "Grok failed and did not generate an answer."
    if status == "incomplete":
        return "Grok stopped before it generated an answer."
    return "Grok did not generate an answer."


def _strict_schema(model: type[Model]) -> dict[str, object]:
    """A schema xAI can enforce: no $ref, no extra properties, every field required."""

    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def inline(node: object) -> object:
        if isinstance(node, list):
            return [inline(item) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            node = {**defs[ref.removeprefix("#/$defs/")], **node}
            node.pop("$ref", None)
        # Pydantic puts these on the schema object itself. They are not fields.
        # The properties map must not be cleaned this way: its keys are field
        # names, and two of those names are title and description. Dropping them
        # leaves required pointing at fields the schema no longer has, and xAI
        # rejects that request with 400.
        node.pop("title", None)
        node.pop("description", None)
        node.pop("default", None)
        properties = node.get("properties")
        if isinstance(properties, dict):
            node["additionalProperties"] = False
            node["required"] = list(properties)
            node["properties"] = {
                name: inline(schema) for name, schema in properties.items()
            }
        return {
            key: value if key == "properties" else inline(value)
            for key, value in node.items()
        }

    schema = inline(raw)
    if not isinstance(schema, dict):
        raise GenerationError("The response schema could not be prepared.")
    return schema


def _safe(message: str, key: str) -> str:
    if key and key in message:
        return "Grok did not return a usable answer."
    return message


class GapProposal(Model):
    """Skill ids the player still needs. Ids only, no names.

    An empty list is not a proposal. The caller rejects it and retries.
    """

    skill_ids: list[int]


def _reject_unusable_gaps(proposal: GapProposal, forbidden: set[int]) -> None:
    """A proposal needs one real id, and none the player already has at strong."""

    if not proposal.skill_ids:
        raise GenerationError("Grok did not propose any skills.")
    known = {skill.id for skill in skill_graph()}
    for skill_id in proposal.skill_ids:
        if skill_id not in known:
            raise GenerationError("Grok proposed a skill that is not in the graph.")
        if skill_id in forbidden:
            raise GenerationError(
                "Grok proposed a skill you already have at strong."
            )


def _gaps_from_ids(skill_ids: list[int]) -> list[SkillGap]:
    by_id = {skill.id: skill for skill in skill_graph()}
    gaps: list[SkillGap] = []
    seen: set[int] = set()
    for skill_id in skill_ids:
        if skill_id in seen:
            continue
        seen.add(skill_id)
        skill = by_id[skill_id]
        gaps.append(SkillGap(name=skill.name, skill_id=skill.id))
    return gaps


async def propose_gaps(profile: PlayerProfile) -> list[SkillGap]:
    """One Grok call for the skills this player still needs.

    The list may be longer or shorter than four. Ids that are not in
    skills.json, or that the player already has at level strong, are rejected
    and the call is retried once.

    Reasoning stays at low. This is a catalog lookup, and the player edits the
    list. grok-4.7 cannot turn reasoning off: `none` is a 400, so low is the
    fastest effort that call accepts. Other calls keep the model's default.
    """

    forbidden = {
        skill.skill_id
        for skill in profile.skills
        if skill.level == "strong" and skill.skill_id is not None
    }
    log.info(
        "proposing gaps toward %s; strong ids %s",
        profile.goal,
        ", ".join(str(skill_id) for skill_id in sorted(forbidden)) or "none",
    )
    catalog = "\n".join(f"{skill.id} {skill.name}" for skill in skill_graph())
    known = "\n".join(
        f"{skill.name}, level {skill.level}"
        + (
            f", id {skill.skill_id}"
            if skill.skill_id is not None
            else ", not in the graph"
        )
        for skill in profile.skills
    )
    result = await _complete(
        GapProposal,
        "gaps",
        (
            "Choose the skills this player still needs to learn. Return their "
            "ids from the catalog and nothing else. Return at least one id. "
            "The list may be longer or shorter than four. Do not return an id "
            "that is not in the catalog. Do not return a skill the player "
            "already has at level strong. Do not invent skills."
        ),
        (
            f"Goal: {profile.goal}.\n"
            f"Domain: {profile.domain}.\n"
            f"Experience: {profile.experience}.\n"
            f"Skills they already have:\n{known}\n"
            f"Catalog of id and name:\n{catalog}"
        ),
        accept=lambda proposal: _reject_unusable_gaps(proposal, forbidden),
        reasoning="low",
    )
    gaps = _gaps_from_ids(result.skill_ids)
    log.info("proposed gaps: %s", ", ".join(gap.name for gap in gaps) or "none")
    return gaps


async def generate_world(profile: PlayerProfile) -> World:
    """Name a world and write the quests a level 1 player can enter."""

    async def ignore(_: int) -> None:
        return None

    return await forge_world(profile, ignore)


class ForgeWork:
    """Steps one forge has already finished. A retry continues from the first gap.

    The screen keeps this across Try again. A one-shot forge leaves it behind,
    so a failed call there still keeps nothing. The outline is dropped when the
    cast cannot be seated, because mapping that same answer would fail again.
    """

    def __init__(self) -> None:
        self.concepts: list[list[str]] | None = None
        self.outline: WorldOutline | None = None
        self.world: World | None = None

    def resume_at(self) -> int:
        """Index of the step a retry runs. Earlier steps already returned."""

        if self.concepts is None:
            return 0
        if self.world is not None:
            return 3
        if self.outline is None:
            return 1
        return 2


def _unwritten_opening(world: World) -> list[tuple[Zone, Questline]]:
    """Quests a level 1 player can enter that do not have lessons yet."""

    return [
        (zone, quest)
        for zone in world.zones
        if zone.allows(1)
        for quest in zone.questlines
        if not quest.written()
    ]


async def write_opening_quests(profile: PlayerProfile, world: World) -> None:
    """Write every quest a level 1 player can enter. Later zones stay unnamed.

    The calls run together. A quest that returns is kept, so a later try writes
    only the ones that failed. This function does not save the world.
    """

    pending = _unwritten_opening(world)
    if not pending:
        return
    log.info("writing %s opening quests", len(pending))
    results = await asyncio.gather(
        *(generate_quest(profile, zone, quest) for zone, quest in pending),
        return_exceptions=True,
    )
    by_zone: dict[str, dict[str, Questline]] = {}
    failure: BaseException | None = None
    for (zone, stub), result in zip(pending, results, strict=True):
        if isinstance(result, BaseException):
            log.error("opening quest %r failed: %s", stub.title, result)
            if failure is None:
                failure = result
            continue
        by_zone.setdefault(zone.id, {})[result.id] = result
    for zone in world.zones:
        replacements = by_zone.get(zone.id)
        if replacements is None:
            continue
        zone.questlines = [
            replacements.get(quest.id, quest) for quest in zone.questlines
        ]
    if failure is not None:
        raise failure


async def forge_world(
    profile: PlayerProfile,
    on_step: Callable[[int], Awaitable[None]],
    work: ForgeWork | None = None,
) -> World:
    """Name the world, then write the quests a level 1 player can enter.

    `on_step` is called with the index that is about to run. A query that never
    starts is never reported, so the screen does not mark work that did not happen.
    Pass the same `work` to continue a forge that stopped. Steps it already holds
    are not run again, and opening quests that were written stay written. A failed
    opening quest still raises: nothing is returned, and nothing is saved, until
    every one of them has been written.
    """
    held = work if work is not None else ForgeWork()
    log.info(
        "forge start: skills %s, domain %s, goal %s",
        ", ".join(profile.skill_names()),
        profile.domain,
        profile.goal,
    )
    resuming = held.resume_at()
    if resuming:
        log.info("forge continues from step %s", resuming + 1)
    try:
        _api_key()
        concepts = held.concepts
        if concepts is None:
            await on_step(0)
            log.info("forge step 1: %s", forge_step_label(profile, 0))
            concepts = await generate_concepts(profile)
            held.concepts = concepts
        world = held.world
        if world is None:
            if held.outline is None:
                await on_step(1)
                log.info("forge step 2: %s", forge_step_label(profile, 1))
                held.outline = await generate_outline(profile, concepts)
            await on_step(2)
            log.info("forge step 3: %s", forge_step_label(profile, 2))
            outline = held.outline
            assert outline is not None
            try:
                world = map_outline(outline, concepts)
            except GenerationError:
                held.outline = None
                raise
            held.world = world
        if _unwritten_opening(world):
            await on_step(3)
            log.info("forge step 4: %s", forge_step_label(profile, 3))
            await write_opening_quests(profile, world)
    except GenerationError as exc:
        log.error("forge stopped: %s", exc)
        raise
    log.info(
        "forge mapped %r: %s zones, %s quests",
        world.title,
        len(world.zones),
        sum(len(zone.questlines) for zone in world.zones),
    )
    return world
