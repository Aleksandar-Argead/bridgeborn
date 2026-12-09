"""Game models shared by storage, generation, and the UI.

XP for this first slice is fixed: 10 for a teaching dialog, 40 for a miniboss,
and a new level every 100 XP. A zone can be entered only when the player's
level sits inside that zone's range.
"""

import json
import re
import secrets
import textwrap
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing_extensions import Self

DIALOG_XP = 10
MINIBOSS_XP = 40
XP_PER_LEVEL = 100


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Choice(Model):
    id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class MiniGameBase(Model):
    id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


class MultipleChoiceGame(MiniGameBase):
    """The one mini-game type in this slice. More kinds join the union later."""

    kind: Literal["multiple_choice"] = "multiple_choice"
    choices: list[Choice] = Field(min_length=2)
    correct_choice_id: str = Field(min_length=1)
    explanation: str = Field(min_length=1)

    @model_validator(mode="after")
    def correct_choice_is_listed(self) -> Self:
        ids = [choice.id for choice in self.choices]
        if len(ids) != len(set(ids)):
            raise ValueError("choice ids must be unique")
        if self.correct_choice_id not in ids:
            raise ValueError("correct_choice_id is not one of the choices")
        return self


MiniGame = Annotated[MultipleChoiceGame, Field(discriminator="kind")]

_LANGUAGE = re.compile(r"^[a-z0-9#+.-]{1,32}$")
_FENCE = re.compile(
    r"^```[ \t]*([a-zA-Z0-9#+.-]*)[ \t]*\r?\n(.*?)\r?\n?```[ \t]*$",
    re.DOTALL,
)


def _code_text(text: str) -> str:
    """Drop the shared indent and any blank edges. Internal lines stay."""

    return textwrap.dedent(text.replace("\t", "    ")).strip("\n")


def _block_parts(text: str, language: str) -> tuple[str, str]:
    language = language.strip().lower().replace(" ", "")
    fenced = _FENCE.fullmatch(text.strip())
    if fenced is not None:
        tagged = fenced.group(1).strip().lower().replace(" ", "")
        if language or tagged:
            language = language or tagged
            text = fenced.group(2)
    if language and _LANGUAGE.fullmatch(language) is None:
        raise ValueError("language must be a short tag such as python or ts")
    cleaned = _code_text(text) if language else text.strip()
    if not cleaned:
        raise ValueError("a lesson block cannot be blank")
    return cleaned, language


class DialogBlock(Model):
    """One piece of a lesson, in reading order.

    An empty language is prose. Any other language is a code sample, and
    `text` is only the code. A paragraph that is nothing but a fenced block
    is read as code, so a saved sentence stays a sentence.
    """

    text: str = Field(min_length=1)
    language: str = ""

    @model_validator(mode="before")
    @classmethod
    def plain_paragraph_is_prose(cls, data: object) -> object:
        if isinstance(data, str):
            return {"text": data, "language": ""}
        if isinstance(data, BaseModel):
            dumped = data.model_dump()
            text = dumped.get("text", "")
            language = dumped.get("language", "")
            if isinstance(text, str) and isinstance(language, str):
                return {"text": text, "language": language}
        return data

    @model_validator(mode="after")
    def normalize(self) -> Self:
        self.text, self.language = _block_parts(self.text, self.language)
        return self


class TeachingDialog(Model):
    """One lesson. `paragraphs` runs in reading order, prose and code mixed.

    A lesson saved before code blocks is a list of strings. Those load as prose.
    """

    id: str = Field(min_length=1)
    npc_name: str = Field(min_length=1)
    paragraphs: list[DialogBlock] = Field(min_length=1)
    familiarity_anchor: str | None = None

    @field_validator("familiarity_anchor")
    @classmethod
    def blank_anchor_is_absent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def lead(self) -> str:
        """The first sentence. A code sample is not a preview."""

        for block in self.paragraphs:
            if not block.language:
                return block.text
        return self.paragraphs[0].text


class Miniboss(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    intro: str = Field(min_length=1)
    games: list[MiniGame] = Field(min_length=1)


class Questline(Model):
    """A named quest. Dialogs and the miniboss are absent until it is written.

    A forge call names the quest, then writes the lessons a level 1 player can
    enter before the world is saved. Level 2 lessons start once four quests are
    cleared. Later quests are written when the player opens them, so a quest
    they never reach is never sent to a model.
    """

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    npc_name: str | None = None
    speakers: list[str] = Field(default_factory=list)
    dialogs: list[TeachingDialog] = Field(default_factory=list)
    miniboss: Miniboss | None = None

    @model_validator(mode="after")
    def content_is_complete_or_absent(self) -> Self:
        if not self.dialogs and self.miniboss is None:
            return self
        if self.miniboss is None or not 2 <= len(self.dialogs) <= 3:
            raise ValueError("a written questline needs 2 or 3 dialogs and a miniboss")
        if self.speakers and any(
            dialog.npc_name not in self.speakers for dialog in self.dialogs
        ):
            raise ValueError("a written quest can only speak with its chosen people")
        return self

    def written(self) -> bool:
        return bool(self.dialogs) and self.miniboss is not None

    def voices(self) -> list[str]:
        """People this quest can send the player to, in offer order.

        A forged quest names its speakers. A hand-built one may only name them
        on the dialogs.
        """

        source = self.speakers or [dialog.npc_name for dialog in self.dialogs]
        if not source and self.npc_name:
            source = [self.npc_name]
        seen: list[str] = []
        for name in source:
            if name not in seen:
                seen.append(name)
        return seen


OfferStatus = Literal["in_progress", "quest", "replay"]


TalkKind = Literal["quest", "talk"]


@dataclass(frozen=True)
class TalkPoint:
    """One thing to do with this person.

    `quest` is a quest they give. `talk` is a lesson they speak in a quest
    someone else gives. Cleared quests stay, as replays.
    """

    questline_id: str
    label: str
    status: OfferStatus
    blurb: str
    kind: TalkKind = "quest"


@dataclass(frozen=True)
class Encounter:
    """One person in a zone. `talks` is empty when they have nothing to say."""

    person: str
    talks: tuple[TalkPoint, ...] = ()


def quest_speakers(quest: Questline) -> list[str]:
    """People named on this quest, giver first.

    A forge result names speakers before the lessons exist. A written quest
    also speaks through its dialogs, and an older quest may only have npc_name.
    """

    names: list[str] = []

    def add(name: str | None) -> None:
        if name and name not in names:
            names.append(name)

    for name in quest.speakers:
        add(name)
    for dialog in quest.dialogs:
        add(dialog.npc_name)
    add(quest.npc_name)
    return names


def quest_giver(quest: Questline) -> str | None:
    """The person who gives this quest. Later voices only speak in its lessons.

    Offer order is the forged speaker list, then the dialog speakers, then
    `npc_name`. The first of those gives the quest.
    """

    voices = quest.voices()
    return voices[0] if voices else None


class Zone(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    skill: str = ""
    skills: list[str] = Field(default_factory=list)
    description: str = Field(min_length=1)
    min_level: int = Field(ge=1)
    max_level: int = Field(ge=1)
    questlines: list[Questline] = Field(min_length=1)
    people: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def fill_missing_skill(cls, data: object) -> object:
        """A world saved before the road has no skill. Leave it unlabeled.

        `skills` is every skill this zone teaches. A save from before zones
        were groups stores one `skill`, and that name becomes the only entry.
        """

        if not isinstance(data, dict):
            return data
        updated = dict(data)
        skill = updated.get("skill")
        if isinstance(skill, str) and skill.strip():
            updated["skill"] = skill.strip()
        else:
            updated["skill"] = ""
        skills = updated.get("skills")
        if not isinstance(skills, list):
            updated["skills"] = [updated["skill"]] if updated["skill"] else []
        else:
            cleaned = [
                item.strip()
                for item in skills
                if isinstance(item, str) and item.strip()
            ]
            updated["skills"] = cleaned
            if not updated["skill"] and cleaned:
                updated["skill"] = cleaned[0]
        return updated

    @model_validator(mode="after")
    def level_range_is_ordered(self) -> Self:
        if self.max_level < self.min_level:
            raise ValueError("max_level is below min_level")
        return self

    def allows(self, level: int) -> bool:
        """True when `level` sits inside this band.

        Entry is wider. `Session.closed_reason` still lets a player return
        after they have passed `max_level`. Preload uses this check to decide
        which quests belong to a level.
        """

        return self.min_level <= level <= self.max_level


def zone_cleared(zone: Zone, completed_ids: list[str]) -> bool:
    """True when every quest in this zone is cleared."""

    done = set(completed_ids)
    return all(quest.id in done for quest in zone.questlines)


class World(Model):
    title: str = Field(min_length=1)
    zones: list[Zone] = Field(min_length=1)

    @model_validator(mode="after")
    def ids_are_unique(self) -> Self:
        ids: list[str] = []
        for zone in self.zones:
            ids.append(zone.id)
            for questline in zone.questlines:
                ids.append(questline.id)
                ids.extend(dialog.id for dialog in questline.dialogs)
                if questline.miniboss is not None:
                    ids.append(questline.miniboss.id)
                    ids.extend(game.id for game in questline.miniboss.games)
        if len(ids) != len(set(ids)):
            raise ValueError("ids must be unique across the world")
        return self


SkillLevel = Literal["learning", "working", "strong"]
SKILL_LEVELS: tuple[SkillLevel, ...] = ("learning", "working", "strong")


def next_skill_level(level: SkillLevel) -> SkillLevel:
    """learning, then working, then strong, then learning again."""

    index = SKILL_LEVELS.index(level)
    return SKILL_LEVELS[(index + 1) % len(SKILL_LEVELS)]


@dataclass(frozen=True)
class GraphSkill:
    """One node in skills.json. A parent is a category, not a prerequisite."""

    id: int
    name: str
    parent_id: int | None


@lru_cache(maxsize=1)
def skill_graph() -> tuple[GraphSkill, ...]:
    """Every skill in skills.json, in file order."""

    text = Path(__file__).with_name("skills.json").read_text(encoding="utf-8")
    payload = json.loads(text)
    return tuple(
        GraphSkill(id=item["id"], name=item["name"], parent_id=item["parent_id"])
        for item in payload
    )


@lru_cache(maxsize=1)
def _skills_by_name() -> dict[str, GraphSkill]:
    return {skill.name.casefold(): skill for skill in skill_graph()}


def _find_skill(name: str) -> GraphSkill | None:
    return _skills_by_name().get(name.strip().casefold())


def _bind_graph_name(data: object) -> object:
    """Store the skills.json id when the name matches, ignoring case."""

    if not isinstance(data, dict):
        return data
    name = data.get("name")
    if not isinstance(name, str):
        return data
    cleaned = name.strip()
    found = _find_skill(cleaned)
    bound = dict(data)
    bound["name"] = cleaned
    bound["skill_id"] = None if found is None else found.id
    return bound


@lru_cache(maxsize=1)
def skill_groups() -> tuple[tuple[str, tuple[GraphSkill, ...]], ...]:
    """Skills grouped under each root category.

    A parent is a category, not a prerequisite. The parent is still a skill
    the player can know, so it is listed first in its group. Roots with no
    children share the last group.
    """

    children: dict[int, list[GraphSkill]] = {}
    roots: list[GraphSkill] = []
    for skill in skill_graph():
        if skill.parent_id is None:
            roots.append(skill)
        else:
            children.setdefault(skill.parent_id, []).append(skill)

    def walk(skill: GraphSkill) -> list[GraphSkill]:
        found = [skill]
        for child in children.get(skill.id, []):
            found.extend(walk(child))
        return found

    groups: list[tuple[str, tuple[GraphSkill, ...]]] = []
    loose: list[GraphSkill] = []
    for root in roots:
        if root.id in children:
            groups.append((root.name, tuple(walk(root))))
        else:
            loose.append(root)
    if loose:
        groups.append(("Other skills", tuple(loose)))
    return tuple(groups)


class KnownSkill(Model):
    """One skill the player already has, and how solid it is.

    skill_id is the skills.json id when the name matches, ignoring case.
    A name that is not in the graph stays custom, with skill_id left unset.
    """

    name: str = Field(min_length=1)
    skill_id: int | None = None
    level: SkillLevel = "working"

    @model_validator(mode="before")
    @classmethod
    def bind_graph_id(cls, data: object) -> object:
        return _bind_graph_name(data)

    def cycled(self) -> Self:
        """The same skill at the next level."""

        return self.model_copy(update={"level": next_skill_level(self.level)})


OTHER_SKILLS = "Other skills"


def skill_category(name: str) -> str:
    """The root category for this skill, or Other skills when it has none.

    A parent in the graph is a category. The root is that category when it
    has children. A root with no children, and a name that is not in the
    graph, share Other skills. That is the same split as skill_groups.
    """

    by_id = {skill.id: skill for skill in skill_graph()}
    node = _find_skill(name)
    if node is None:
        return OTHER_SKILLS
    seen: set[int] = set()
    while node.parent_id is not None and node.id not in seen:
        seen.add(node.id)
        parent = by_id.get(node.parent_id)
        if parent is None:
            break
        node = parent
    if any(skill.parent_id == node.id for skill in skill_graph()):
        return node.name
    return OTHER_SKILLS


class SkillGap(Model):
    """One skill the road will teach.

    skill_id is the skills.json id when the name matches, ignoring case.
    A typed name that is not in the graph stays custom, with skill_id unset.
    """

    name: str = Field(min_length=1)
    skill_id: int | None = None

    @model_validator(mode="before")
    @classmethod
    def bind_graph_id(cls, data: object) -> object:
        return _bind_graph_name(data)


def gap_groups(gaps: list[SkillGap]) -> list[tuple[str, list[SkillGap]]]:
    """Group the road by category, in the order each category first appears.

    Skills inside a group stay in the order the player listed them. One group
    is one zone. A later group is a later zone, not another skill on its own.
    """

    order: list[str] = []
    buckets: dict[str, list[SkillGap]] = {}
    for gap in gaps:
        category = skill_category(gap.name)
        if category not in buckets:
            order.append(category)
            buckets[category] = []
        buckets[category].append(gap)
    return [(category, buckets[category]) for category in order]


class PlayerProfile(Model):
    """The brief a world is forged from.

    skills used to be a list of strings. Those saves still open: each name is
    matched to the graph at level working, and a missing experience becomes
    "Not recorded". gaps is the road chosen on the Lack step. A save from
    before that step has no gaps and loads as an empty list.
    """

    skills: list[KnownSkill] = Field(min_length=1)
    domain: str = Field(min_length=1)
    experience: str = Field(min_length=1)
    goal: str = Field(min_length=1)
    gaps: list[SkillGap] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_profile(cls, data: object) -> object:
        """Turn a list of skill names into KnownSkill, and fill experience."""

        if not isinstance(data, dict):
            return data
        updated = dict(data)
        skills = updated.get("skills")
        if (
            isinstance(skills, list)
            and skills
            and all(isinstance(item, str) for item in skills)
        ):
            updated["skills"] = [
                {"name": item.strip(), "level": "working"}
                for item in skills
                if item.strip()
            ]
        if "experience" not in updated or updated.get("experience") is None:
            updated["experience"] = "Not recorded"
        if updated.get("gaps") is None:
            updated["gaps"] = []
        return updated

    @field_validator("experience")
    @classmethod
    def experience_is_written(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("experience is required")
        return cleaned

    def skill_names(self) -> list[str]:
        """Names in the order the player listed them. The forge uses these."""

        return [skill.name for skill in self.skills]


def fallback_gaps(profile: PlayerProfile) -> list[SkillGap]:
    """Graph skills to offer when the model call fails.

    The goal is matched to a skill name, ignoring case. A match uses that
    node's direct children. Otherwise the children of the player's known graph
    skills are used, in the order those skills were listed. Skills they already
    have are dropped. An empty result stays empty: nothing is invented.
    """

    def children(skill_id: int) -> list[GraphSkill]:
        return [skill for skill in skill_graph() if skill.parent_id == skill_id]

    goal = _find_skill(profile.goal)
    if goal is not None:
        nodes = children(goal.id)
    else:
        nodes = []
        seen_parents: set[int] = set()
        for known in profile.skills:
            if known.skill_id is None or known.skill_id in seen_parents:
                continue
            seen_parents.add(known.skill_id)
            nodes.extend(children(known.skill_id))

    have_ids = {skill.skill_id for skill in profile.skills if skill.skill_id is not None}
    have_names = {skill.name.casefold() for skill in profile.skills}
    gaps: list[SkillGap] = []
    seen: set[int] = set()
    for node in nodes:
        if node.id in seen or node.id in have_ids or node.name.casefold() in have_names:
            continue
        seen.add(node.id)
        gaps.append(SkillGap(name=node.name, skill_id=node.id))
    return gaps


class Progress(Model):
    level: int = Field(default=1, ge=1)
    xp: int = Field(default=0, ge=0)
    accepted_questline_ids: list[str] = Field(default_factory=list)
    completed_dialog_ids: list[str] = Field(default_factory=list)
    completed_questline_ids: list[str] = Field(default_factory=list)
    completed_miniboss_ids: list[str] = Field(default_factory=list)


NpcQuestStatus = Literal["cleared", "in_progress", "available", "named"]


@dataclass(frozen=True)
class NpcQuestOffer:
    """One quest this person can talk about, in the order the zone listed it."""

    questline_id: str
    title: str
    summary: str
    status: NpcQuestStatus
    beat: int
    beats: int
    xp: int


@dataclass(frozen=True)
class NpcTopic:
    """A lesson this person already gave. Unread lessons stay on the quest."""

    dialog_id: str
    prompt: str
    blocks: tuple[DialogBlock, ...]


LessonState = Literal["ready", "read", "locked"]


@dataclass(frozen=True)
class NpcLesson:
    """A lesson this person speaks in a quest they do not give."""

    questline_id: str
    index: int
    quest_title: str
    preview: str
    state: LessonState


@dataclass(frozen=True)
class NpcVisit:
    name: str
    role: str
    greeting: str
    quests: tuple[NpcQuestOffer, ...]
    topics: tuple[NpcTopic, ...]
    lessons: tuple[NpcLesson, ...] = ()


@dataclass(frozen=True)
class NpcStep:
    """The next screen for a quest: its page, the next lesson, or the miniboss."""

    kind: Literal["questline", "dialog", "boss"]
    index: int = 0


@dataclass(frozen=True)
class QuestRecord:
    """One quest on the log, with the progress already stored on the character."""

    zone_id: str
    zone_name: str
    questline_id: str
    title: str
    summary: str
    status: NpcQuestStatus
    beat: int
    beats: int
    earned_xp: int
    remaining_xp: int
    closed: str | None
    speakers: tuple[str, ...]


def people_in(zone: Zone) -> list[str]:
    """Everyone you can talk to here: the seated cast, then anyone a quest names."""

    names: list[str] = []

    def add(name: str) -> None:
        if name not in names:
            names.append(name)

    for name in zone.people:
        add(name)
    for quest in zone.questlines:
        for name in quest_speakers(quest):
            add(name)
    return names


def npc_visit(zone: Zone, name: str, progress: Progress) -> NpcVisit | None:
    """What this person can offer. None when they are not in the zone.

    A quest is listed only for the person who gives it, and only until the
    player accepts it. Someone who speaks in its lessons gets those lessons,
    not the quest. Once a quest is accepted, the giver does too.
    """

    if name not in people_in(zone):
        return None
    offers = [
        _quest_offer(quest, progress)
        for quest in zone.questlines
        if quest_giver(quest) == name and not _quest_taken(quest, progress)
    ]
    offers.sort(key=lambda offer: _STATUS_ORDER[offer.status])
    lessons = _lessons(zone, name, progress)
    return NpcVisit(
        name=name,
        role=_role(zone, offers, lessons),
        greeting=_greeting(zone, offers, lessons),
        quests=tuple(offers),
        topics=tuple(_topics(zone, name, progress)),
        lessons=tuple(lessons),
    )


def quest_step(quest: Questline, progress: Progress) -> NpcStep:
    """Where Continue goes. View always opens the quest page instead."""

    if not quest.written():
        return NpcStep("questline")
    for index, dialog in enumerate(quest.dialogs):
        if dialog.id not in progress.completed_dialog_ids:
            return NpcStep("dialog", index)
    if (
        quest.miniboss is not None
        and quest.miniboss.id not in progress.completed_miniboss_ids
    ):
        return NpcStep("boss")
    return NpcStep("questline")


_STATUS_ORDER: dict[NpcQuestStatus, int] = {
    "in_progress": 0,
    "available": 1,
    "named": 2,
    "cleared": 3,
}


def _quest_offer(quest: Questline, progress: Progress) -> NpcQuestOffer:
    status = _quest_status(quest, progress)
    beat, beats = _beats(quest, progress)
    return NpcQuestOffer(
        questline_id=quest.id,
        title=quest.title,
        summary=quest.summary,
        status=status,
        beat=beat,
        beats=beats,
        xp=0 if status in {"cleared", "named"} else _remaining_xp(quest, progress),
    )


def _quest_status(quest: Questline, progress: Progress) -> NpcQuestStatus:
    if quest.id in progress.completed_questline_ids:
        return "cleared"
    if quest.id in progress.accepted_questline_ids:
        return "in_progress"
    if not quest.written():
        return "named"
    started = any(
        dialog.id in progress.completed_dialog_ids for dialog in quest.dialogs
    )
    boss_done = (
        quest.miniboss is not None
        and quest.miniboss.id in progress.completed_miniboss_ids
    )
    if started or boss_done:
        return "in_progress"
    return "available"


def _quest_taken(quest: Questline, progress: Progress) -> bool:
    """True once this quest is the player's, not only an offer.

    Accepting it from the giver puts it on the log. A lesson already read, or
    a quest already cleared, counts too, so an older save is not locked out.
    Until then the giver still offers it, and nobody can read its lessons.
    """

    return _quest_status(quest, progress) in {"in_progress", "cleared"}


def quest_in_log(quest: Questline, progress: Progress) -> bool:
    """True when reading this quest is allowed.

    The log also lists quests still on offer. Those are not the player's yet.
    """

    return _quest_taken(quest, progress)


def _beats(quest: Questline, progress: Progress) -> tuple[int, int]:
    if not quest.written() or quest.miniboss is None:
        return 0, 0
    beat = sum(dialog.id in progress.completed_dialog_ids for dialog in quest.dialogs)
    if quest.miniboss.id in progress.completed_miniboss_ids:
        beat += 1
    return beat, len(quest.dialogs) + 1


def _remaining_xp(quest: Questline, progress: Progress) -> int:
    if not quest.written() or quest.miniboss is None:
        return 0
    xp = DIALOG_XP * sum(
        dialog.id not in progress.completed_dialog_ids for dialog in quest.dialogs
    )
    if quest.miniboss.id not in progress.completed_miniboss_ids:
        xp += MINIBOSS_XP
    return xp


def _earned_xp(quest: Questline, progress: Progress) -> int:
    if not quest.written() or quest.miniboss is None:
        return 0
    xp = DIALOG_XP * sum(
        dialog.id in progress.completed_dialog_ids for dialog in quest.dialogs
    )
    if quest.miniboss.id in progress.completed_miniboss_ids:
        xp += MINIBOSS_XP
    return xp


def _role(
    zone: Zone, offers: list[NpcQuestOffer], lessons: list[NpcLesson]
) -> str:
    for status in ("in_progress", "available", "named", "cleared"):
        for offer in offers:
            if offer.status == status:
                return offer.title
    for lesson in lessons:
        if lesson.state != "read":
            return lesson.quest_title
    if lessons:
        return lessons[0].quest_title
    return zone.name


def _greeting(
    zone: Zone, offers: list[NpcQuestOffer], lessons: list[NpcLesson]
) -> str:
    for offer in offers:
        if offer.status == "in_progress":
            return f"You are partway through {offer.title}. {offer.summary}"
    for offer in offers:
        if offer.status == "available":
            return offer.summary
    for offer in offers:
        if offer.status == "named":
            return f"{offer.summary} The lesson is written when you open it."
    if any(offer.status == "cleared" for offer in offers):
        return f"You already finished what I teach in {zone.name}."
    ready = next((lesson for lesson in lessons if lesson.state == "ready"), None)
    if ready is not None:
        return ready.preview
    if any(lesson.state == "locked" for lesson in lessons):
        return f"Come back when you are further along in {lessons[0].quest_title}."
    if lessons:
        return f"We already talked through {lessons[0].quest_title}."
    return f"I have nothing to teach in {zone.name} yet."


def _lessons(zone: Zone, name: str, progress: Progress) -> list[NpcLesson]:
    """Lessons this person speaks in a quest the player has already accepted.

    Nothing here is readable until that quest is on the log.
    """

    read = set(progress.completed_dialog_ids)
    lessons: list[NpcLesson] = []
    for quest in zone.questlines:
        if not _quest_taken(quest, progress):
            continue
        for index, dialog in enumerate(quest.dialogs):
            if dialog.npc_name != name:
                continue
            if dialog.id in read:
                state: LessonState = "read"
            elif all(item.id in read for item in quest.dialogs[:index]):
                state = "ready"
            else:
                state = "locked"
            lessons.append(
                NpcLesson(
                    questline_id=quest.id,
                    index=index,
                    quest_title=quest.title,
                    preview=dialog.lead(),
                    state=state,
                )
            )
    return lessons


def _topics(zone: Zone, name: str, progress: Progress) -> list[NpcTopic]:
    topics: list[NpcTopic] = []
    completed = set(progress.completed_dialog_ids)
    for quest in zone.questlines:
        if quest_giver(quest) != name or _quest_taken(quest, progress):
            continue
        theirs = [dialog for dialog in quest.dialogs if dialog.npc_name == name]
        for dialog in theirs:
            if dialog.id not in completed:
                continue
            if len(theirs) == 1:
                prompt = f"Ask: {quest.title}"
            else:
                number = quest.dialogs.index(dialog) + 1
                prompt = f"Ask: {quest.title}, lesson {number}"
            blocks: list[DialogBlock] = []
            if dialog.familiarity_anchor:
                blocks.append(DialogBlock(text=dialog.familiarity_anchor))
            blocks.extend(dialog.paragraphs)
            topics.append(
                NpcTopic(
                    dialog_id=dialog.id,
                    prompt=prompt,
                    blocks=tuple(blocks),
                )
            )
    return topics


class ProgressionError(Exception):
    """The player tried to advance out of order."""


class Session(Model):
    profile: PlayerProfile
    progress: Progress = Field(default_factory=Progress)
    world: World | None = None

    @model_validator(mode="after")
    def level_matches_xp(self) -> Self:
        self.progress.level = 1 + self.progress.xp // XP_PER_LEVEL
        return self

    def xp_to_next_level(self) -> int:
        return XP_PER_LEVEL - (self.progress.xp % XP_PER_LEVEL)

    def closed_reason(self, zone_id: str) -> str | None:
        """Why this zone is shut, or None when it can be entered.

        A cleared zone stays enterable, even when an earlier zone was replaced
        and is no longer cleared. Sequential unlock applies only to a zone
        that is not yet cleared: it opens when the previous zone is cleared.
        The first zone has no previous gate. A zone below the player's level
        stays shut, including one that is already cleared. Passing the top of
        the band does not shut it, so a zone they have outgrown stays open.
        """

        world = self._require_world()
        completed = self.progress.completed_questline_ids
        level = self.progress.level
        for index, zone in enumerate(world.zones):
            if zone.id != zone_id:
                continue
            if not zone_cleared(zone, completed) and index > 0:
                previous = world.zones[index - 1]
                if not zone_cleared(previous, completed):
                    return f"Finish {previous.name} to open {zone.name}."
            if level < zone.min_level:
                return f"{zone.name} is outside your level."
            return None
        raise KeyError(zone_id)

    def find_zone(self, zone_id: str) -> Zone:
        for zone in self._require_world().zones:
            if zone.id == zone_id:
                return zone
        raise KeyError(zone_id)

    def encounters(self, zone_id: str) -> list[Encounter]:
        """Everyone in this zone, whether or not a quest names them.

        The quest itself is only on the person who gives it, and only until
        the player accepts it. A cleared or accepted quest leaves their card.
        Talk points for its lessons appear only after it is on the log,
        including for the giver. People the cast lists and no quest uses are
        still here, with nothing to talk about. Someone already in a lesson
        is listed first.
        """

        zone = self.find_zone(zone_id)
        cleared = set(self.progress.completed_questline_ids)
        read = set(self.progress.completed_dialog_ids)
        talks: dict[str, list[tuple[tuple[int, int, int], TalkPoint]]] = {}
        order: list[str] = []

        def ensure(name: str) -> None:
            if name not in talks:
                talks[name] = []
                order.append(name)

        for name in zone.people:
            ensure(name)
        for quest_index, questline in enumerate(zone.questlines):
            giver = quest_giver(questline) or "Someone"
            for person in questline.voices():
                ensure(person)
            ensure(giver)
            taken = _quest_taken(questline, self.progress)
            if not taken:
                status, blurb = _offer(questline, read, cleared)
                talks[giver].append(
                    (
                        (_OFFER_RANK[status], 0, quest_index),
                        TalkPoint(
                            questline_id=questline.id,
                            label=questline.title,
                            status=status,
                            blurb=blurb,
                            kind="quest",
                        ),
                    )
                )
            if taken:
                for person in questline.voices():
                    talked = _lesson_talk(questline, person, read, cleared)
                    if talked is None:
                        continue
                    talks[person].append(
                        ((_OFFER_RANK[talked.status], 1, quest_index), talked)
                    )
        ranked: list[tuple[tuple[int, int], Encounter]] = []
        for index, name in enumerate(order):
            ordered = tuple(
                item[1] for item in sorted(talks[name], key=lambda item: item[0])
            )
            rank = _OFFER_RANK[ordered[0].status] if ordered else len(_OFFER_RANK)
            ranked.append(((rank, index), Encounter(person=name, talks=ordered)))
        return [item[1] for item in sorted(ranked, key=lambda item: item[0])]

    def replace_questline(self, questline: Questline) -> None:
        """Swap a named quest for the written one, keeping its id."""

        for zone in self._require_world().zones:
            for index, current in enumerate(zone.questlines):
                if current.id == questline.id:
                    zone.questlines[index] = questline
                    return
        raise KeyError(questline.id)

    def find_questline(self, questline_id: str) -> tuple[Zone, Questline]:
        for zone in self._require_world().zones:
            for questline in zone.questlines:
                if questline.id == questline_id:
                    return zone, questline
        raise KeyError(questline_id)

    def accept_quest(self, questline_id: str) -> bool:
        """Put this quest on the log. Return True only the first time."""

        _, quest = self.find_questline(questline_id)
        if _quest_taken(quest, self.progress):
            return False
        self.progress.accepted_questline_ids.append(quest.id)
        return True

    def complete_dialog(self, dialog_id: str) -> bool:
        """Mark a dialog read. Return True only the first time it grants XP."""
        self._dialog(dialog_id)
        quest = self._questline_for_dialog(dialog_id)
        if not _quest_taken(quest, self.progress):
            raise ProgressionError("Accept this quest before reading it.")
        if dialog_id in self.progress.completed_dialog_ids:
            return False
        self.progress.completed_dialog_ids.append(dialog_id)
        self._grant_xp(DIALOG_XP)
        return True

    def complete_miniboss(self, miniboss_id: str) -> bool:
        """Mark a miniboss beaten after its dialogs. Return True the first time."""
        questline = self._questline_for_miniboss(miniboss_id)
        unfinished = [
            dialog.id
            for dialog in questline.dialogs
            if dialog.id not in self.progress.completed_dialog_ids
        ]
        if unfinished:
            raise ProgressionError("Finish the teaching dialogs first.")
        if miniboss_id in self.progress.completed_miniboss_ids:
            return False
        self.progress.completed_miniboss_ids.append(miniboss_id)
        if questline.id not in self.progress.completed_questline_ids:
            self.progress.completed_questline_ids.append(questline.id)
        self._grant_xp(MINIBOSS_XP)
        return True

    def _grant_xp(self, amount: int) -> None:
        if amount < 0:
            raise ValueError("XP cannot be negative")
        self.progress.xp += amount
        self.progress.level = 1 + self.progress.xp // XP_PER_LEVEL

    def _require_world(self) -> World:
        if self.world is None:
            raise ProgressionError("There is no world yet.")
        return self.world

    def _dialog(self, dialog_id: str) -> TeachingDialog:
        for zone in self._require_world().zones:
            for questline in zone.questlines:
                for dialog in questline.dialogs:
                    if dialog.id == dialog_id:
                        return dialog
        raise KeyError(dialog_id)

    def _questline_for_dialog(self, dialog_id: str) -> Questline:
        for zone in self._require_world().zones:
            for questline in zone.questlines:
                for dialog in questline.dialogs:
                    if dialog.id == dialog_id:
                        return questline
        raise KeyError(dialog_id)

    def _questline_for_miniboss(self, miniboss_id: str) -> Questline:
        for zone in self._require_world().zones:
            for questline in zone.questlines:
                if (
                    questline.miniboss is not None
                    and questline.miniboss.id == miniboss_id
                ):
                    return questline
        raise KeyError(miniboss_id)


def zone_skills(zone: Zone) -> list[str]:
    """The skills this zone teaches. An old save has the single skill, or none."""

    names = [name.strip() for name in zone.skills if name.strip()]
    if names:
        return names
    if zone.skill.strip():
        return [zone.skill.strip()]
    return []


def road_name(zone: Zone) -> str:
    """The skills this zone teaches, or the place when none were stored."""

    names = zone_skills(zone)
    if not names:
        return zone.name
    return ", ".join(names)


def next_road_step(world: World, progress: Progress) -> str:
    """The first zone that is not done, or that the road is finished.

    A zone is done when every one of its quests is cleared. The name is the
    skill, and the place only when the zone was saved with no skill.
    """

    for zone in world.zones:
        if not zone_cleared(zone, progress.completed_questline_ids):
            return f"Next: {road_name(zone)}"
    return "The road is finished."


def quest_log(session: Session) -> list[QuestRecord]:
    """Every quest in world order, including ones in a zone that is still shut.

    Progress is the dialogs and minibosses already saved. A quest that was only
    named has no beats yet. `closed` is why its zone cannot be entered, or None.
    """

    world = session.world
    if world is None:
        return []
    records: list[QuestRecord] = []
    for zone in world.zones:
        closed = session.closed_reason(zone.id)
        for quest in zone.questlines:
            offer = _quest_offer(quest, session.progress)
            records.append(
                QuestRecord(
                    zone_id=zone.id,
                    zone_name=zone.name,
                    questline_id=quest.id,
                    title=quest.title,
                    summary=quest.summary,
                    status=offer.status,
                    beat=offer.beat,
                    beats=offer.beats,
                    earned_xp=_earned_xp(quest, session.progress),
                    remaining_xp=offer.xp,
                    closed=closed,
                    speakers=tuple(quest.voices()),
                )
            )
    return records


_OFFER_RANK: dict[OfferStatus, int] = {"in_progress": 0, "quest": 1, "replay": 2}


def _lesson_talk(
    questline: Questline, person: str, read: set[str], cleared: set[str]
) -> TalkPoint | None:
    """A talk point for someone who speaks a lesson but does not give the quest.

    None when this quest has no lesson of theirs yet. The line under their name
    is the lesson that is waiting, or the last one they already gave.
    """

    theirs = [
        (index, dialog)
        for index, dialog in enumerate(questline.dialogs)
        if dialog.npc_name == person
    ]
    if not theirs:
        return None
    pending = [dialog for dialog in questline.dialogs if dialog.id not in read]
    unread = [dialog for _, dialog in theirs if dialog.id not in read]
    if questline.id in cleared or not pending or not unread:
        status: OfferStatus = "replay"
        blurb = theirs[-1][1].lead()
    elif pending[0].npc_name == person:
        started = any(dialog.id in read for dialog in questline.dialogs)
        status = "in_progress" if started else "quest"
        blurb = pending[0].lead()
    else:
        status = "quest"
        blurb = unread[0].lead()
    return TalkPoint(
        questline_id=questline.id,
        label="Talk",
        status=status,
        blurb=blurb,
        kind="talk",
    )


def _offer(
    questline: Questline, read: set[str], cleared: set[str]
) -> tuple[OfferStatus, str]:
    """How this quest should be introduced, and the line under the person's name.

    A cleared quest stays available. Playing it again does not grant XP.
    """

    if questline.id in cleared:
        return "replay", questline.summary
    if not questline.written():
        return "quest", questline.summary
    pending = [dialog for dialog in questline.dialogs if dialog.id not in read]
    if not pending:
        boss = questline.miniboss
        if boss is None:
            return "quest", questline.summary
        return "in_progress", boss.intro
    if len(pending) == len(questline.dialogs):
        return "quest", questline.summary
    return "in_progress", pending[0].lead()


def parse_skill_list(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


class Character(Model):
    """One player. The world, the quests, and the progress belong to them alone."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    session: Session

    @model_validator(mode="before")
    @classmethod
    def drop_stored_avatar(cls, data: object) -> object:
        """Older saves stored a portrait. The image now comes from the name."""

        if isinstance(data, dict) and "avatar" in data:
            return {key: value for key, value in data.items() if key != "avatar"}
        return data

    def portrait(self) -> str:
        """The portrait URL derived from this name."""

        return portrait_url(self.name)


def portrait_url(name: str) -> str:
    seed = quote(name.strip() or "hero")
    return f"https://api.dicebear.com/11.x/lorelei/png?seed={seed}"


class Roster(Model):
    """Every character saved on this device, and which one is open."""

    characters: list[Character] = Field(default_factory=list)
    active_id: str | None = None

    @model_validator(mode="after")
    def ids_are_unique_and_active_is_listed(self) -> Self:
        ids = [character.id for character in self.characters]
        if len(ids) != len(set(ids)):
            raise ValueError("character ids must be unique")
        if self.active_id is not None and self.active_id not in ids:
            self.active_id = None
        return self

    def active(self) -> Character | None:
        if self.active_id is None:
            return None
        return self.find(self.active_id)

    def find(self, character_id: str) -> Character:
        for character in self.characters:
            if character.id == character_id:
                return character
        raise KeyError(character_id)

    def add(self, name: str, profile: PlayerProfile) -> Character:
        """Open a new character. Their world starts empty."""
        taken = {character.id for character in self.characters}
        character_id = secrets.token_hex(4)
        while character_id in taken:
            character_id = secrets.token_hex(4)
        character = Character(
            id=character_id,
            name=name.strip(),
            session=Session(profile=profile),
        )
        self.characters.append(character)
        self.active_id = character.id
        return character

    def remove(self, character_id: str) -> None:
        self.characters = [
            character for character in self.characters if character.id != character_id
        ]
        if self.active_id == character_id:
            self.active_id = None
