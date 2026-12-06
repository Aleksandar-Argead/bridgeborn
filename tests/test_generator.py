import asyncio

import pytest

from generator import (
    ZONE_CASTS,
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


def test_outline_maps_to_four_zones_with_a_fixed_cast() -> None:
    def stub(index: int) -> ZoneStub:
        return ZoneStub(
            id=f"zone-{index}",
            name=f"Zone {index}",
            description="A named zone.",
            min_level=1,
            max_level=2,
            questlines=[
                QuestStub(
                    id=f"quest-{index}",
                    title=f"Quest {index}",
                    summary="A named quest.",
                    speakers=[ZONE_CASTS[index][0], "Nobody"],
                )
            ],
        )

    world = map_outline(
        WorldOutline(title="The crossing", zones=[stub(index) for index in range(4)])
    )

    assert len(world.zones) == 4
    assert world.zones[0].people[0] == "Mira"
    assert len(world.zones[0].people) == 10
    quest = world.zones[0].questlines[0]
    assert quest.speakers == ["Mira"]
    assert quest.written() is False
