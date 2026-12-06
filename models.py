"""Game models shared by storage, generation, and the UI.

XP for this first slice is fixed: 10 for a teaching dialog, 40 for a miniboss,
and a new level every 100 XP. A zone can be entered only when the player's
level sits inside that zone's range.
"""

import secrets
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


class TeachingDialog(Model):
    id: str = Field(min_length=1)
    npc_name: str = Field(min_length=1)
    paragraphs: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    familiarity_anchor: str | None = None

    @field_validator("familiarity_anchor")
    @classmethod
    def blank_anchor_is_absent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class Miniboss(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    intro: str = Field(min_length=1)
    games: list[MiniGame] = Field(min_length=1)


class Questline(Model):
    """A named quest. Dialogs and the miniboss are absent until it is written.

    A forge call only names the quest. Writing it is a later call, made when the
    player opens it, so quests they never play are never sent to a model.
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


class Zone(Model):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    min_level: int = Field(ge=1)
    max_level: int = Field(ge=1)
    questlines: list[Questline] = Field(min_length=1)
    people: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def level_range_is_ordered(self) -> Self:
        if self.max_level < self.min_level:
            raise ValueError("max_level is below min_level")
        return self

    def allows(self, level: int) -> bool:
        return self.min_level <= level <= self.max_level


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


class PlayerProfile(Model):
    skills: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    domain: str = Field(min_length=1)
    goal: str = Field(min_length=1)


class Progress(Model):
    level: int = Field(default=1, ge=1)
    xp: int = Field(default=0, ge=0)
    completed_dialog_ids: list[str] = Field(default_factory=list)
    completed_questline_ids: list[str] = Field(default_factory=list)
    completed_miniboss_ids: list[str] = Field(default_factory=list)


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

        Zone order is the unlock order. The first zone opens with the world.
        Each later zone opens when every quest in the previous one is cleared,
        and only while the player's level is inside the zone's band.
        """

        world = self._require_world()
        for index, zone in enumerate(world.zones):
            if zone.id != zone_id:
                continue
            if index > 0:
                previous = world.zones[index - 1]
                unfinished = any(
                    quest.id not in self.progress.completed_questline_ids
                    for quest in previous.questlines
                )
                if unfinished:
                    return f"Finish {previous.name} to open {zone.name}."
            if not zone.allows(self.progress.level):
                return f"{zone.name} is outside your level."
            return None
        raise KeyError(zone_id)

    def find_zone(self, zone_id: str) -> Zone:
        for zone in self._require_world().zones:
            if zone.id == zone_id:
                return zone
        raise KeyError(zone_id)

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

    def complete_dialog(self, dialog_id: str) -> bool:
        """Mark a dialog read. Return True only the first time it grants XP."""
        self._dialog(dialog_id)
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

    def _questline_for_miniboss(self, miniboss_id: str) -> Questline:
        for zone in self._require_world().zones:
            for questline in zone.questlines:
                if (
                    questline.miniboss is not None
                    and questline.miniboss.id == miniboss_id
                ):
                    return questline
        raise KeyError(miniboss_id)


def parse_skill_list(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


class Character(Model):
    """One player. The world, the quests, and the progress belong to them alone."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    session: Session
    avatar: str | None = None

    def portrait(self) -> str:
        """The saved DiceBear portrait, or its URL if it was not fetched yet."""

        return self.avatar or portrait_url(self.name)


def portrait_url(name: str) -> str:
    seed = quote(name.strip() or "hero")
    return f"https://api.dicebear.com/11.x/lorelei/svg?seed={seed}"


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

    def add(
        self, name: str, profile: PlayerProfile, avatar: str | None = None
    ) -> Character:
        """Open a new character. Their world starts empty."""
        taken = {character.id for character in self.characters}
        character_id = secrets.token_hex(4)
        while character_id in taken:
            character_id = secrets.token_hex(4)
        character = Character(
            id=character_id,
            name=name.strip(),
            session=Session(profile=profile),
            avatar=avatar,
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
