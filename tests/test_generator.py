import asyncio

import pytest

from generator import (
    GenerationError,
    QuestStub,
    WorldOutline,
    ZoneStub,
    generate_world,
    map_outline,
)
from models import PlayerProfile, Questline


def _profile() -> PlayerProfile:
    return PlayerProfile(skills=["Python"], domain="web APIs", goal="learn Go")


def test_generate_requires_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    with pytest.raises(GenerationError, match="XAI_API_KEY"):
        asyncio.run(generate_world(_profile()))


def test_generate_does_not_call_out_or_leak_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    with pytest.raises(GenerationError, match="not connected") as caught:
        asyncio.run(generate_world(_profile()))
    assert "secret-value" not in str(caught.value)


def test_an_unnamed_quest_is_valid_without_lessons() -> None:
    quest = Questline(id="quest-later", title="Later", summary="Not written yet.")
    assert quest.written() is False


def test_outline_maps_to_a_world_of_unwritten_quests() -> None:
    world = map_outline(
        WorldOutline(
            title="The crossing",
            zones=[
                ZoneStub(
                    id="zone-one",
                    name="One",
                    description="The first zone.",
                    min_level=1,
                    max_level=2,
                    questlines=[
                        QuestStub(
                            id="quest-one",
                            title="One quest",
                            summary="A named quest.",
                            npc_name="Ada",
                        )
                    ],
                )
            ],
        )
    )
    quest = world.zones[0].questlines[0]
    assert quest.dialogs == []
    assert quest.miniboss is None
    assert quest.written() is False
