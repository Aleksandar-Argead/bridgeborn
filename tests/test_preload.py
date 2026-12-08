import asyncio

import pytest

from generator import GenerationError
from models import (
    Choice,
    Miniboss,
    MultipleChoiceGame,
    PlayerProfile,
    Questline,
    Roster,
    Session,
    TeachingDialog,
    World,
    Zone,
)
from preload import QuestPreload, level_two_due, unwritten_at_level
from tests.test_app import _app
from ui.lobby import LobbyScreen


def _quest(quest_id: str, title: str) -> Questline:
    return Questline(
        id=quest_id, title=title, summary=title, speakers=["Mira"]
    )


def _written(quest: Questline) -> Questline:
    speaker = quest.speakers[0]
    return quest.model_copy(
        update={
            "dialogs": [
                TeachingDialog(
                    id=f"{quest.id}-a",
                    npc_name=speaker,
                    paragraphs=["What it is."],
                ),
                TeachingDialog(
                    id=f"{quest.id}-b",
                    npc_name=speaker,
                    paragraphs=["How to use it."],
                ),
            ],
            "miniboss": Miniboss(
                id=f"{quest.id}-boss",
                name="Warden",
                intro="Show what you kept.",
                games=[
                    MultipleChoiceGame(
                        id=f"{quest.id}-game",
                        prompt="Which one?",
                        choices=[
                            Choice(id=f"{quest.id}-yes", text="Yes"),
                            Choice(id=f"{quest.id}-no", text="No"),
                        ],
                        correct_choice_id=f"{quest.id}-yes",
                        explanation="Because.",
                    )
                ],
            ),
        }
    )


def _world() -> Session:
    """Two opening quests at level 1, three at level 2, one past that."""

    return Session(
        profile=PlayerProfile(skills=["Python"], domain="web APIs", goal="learn Go"),
        world=World(
            title="The crossing",
            zones=[
                Zone(
                    id="z1",
                    name="First",
                    description="The start.",
                    min_level=1,
                    max_level=2,
                    questlines=[_quest("q1", "One"), _quest("q2", "Two")],
                ),
                Zone(
                    id="z2",
                    name="Second",
                    description="The next band.",
                    min_level=2,
                    max_level=3,
                    questlines=[
                        _quest("q3", "Three"),
                        _quest("q4", "Four"),
                        _quest("q5", "Five"),
                    ],
                ),
                Zone(
                    id="z3",
                    name="Third",
                    description="Later.",
                    min_level=3,
                    max_level=4,
                    questlines=[_quest("q6", "Six")],
                ),
            ],
        ),
    )


class _Memory:
    def __init__(self, session: Session) -> None:
        self.roster = Roster(
            characters=[],
            active_id=None,
        )
        character = self.roster.add("Ada", session.profile)
        character.session = session
        self.fail = False
        self.refreshed: list[str] = []

    @property
    def character_id(self) -> str:
        character = self.roster.active()
        assert character is not None
        return character.id

    async def commit_quest(
        self, character_id: str, written: Questline, previous: Questline
    ) -> None:
        session = self.roster.find(character_id).session
        _, current = session.find_questline(written.id)
        if current.written():
            return
        session.replace_questline(written)
        if self.fail:
            session.replace_questline(previous)
            raise GenerationError(
                "The quest came back, but this device did not save it."
            )

    def refresh_quest(self, character_id: str, quest_id: str) -> None:
        self.refreshed.append(quest_id)


def test_level_one_is_only_the_opening_band() -> None:
    session = _world()
    assert [quest.id for _, quest in unwritten_at_level(session, 1)] == ["q1", "q2"]
    assert [quest.id for _, quest in unwritten_at_level(session, 2)] == [
        "q1",
        "q2",
        "q3",
        "q4",
        "q5",
    ]
    assert [quest.id for _, quest in unwritten_at_level(session, 3)] == [
        "q3",
        "q4",
        "q5",
        "q6",
    ]
    assert level_two_due(session) is False
    session.progress.completed_questline_ids.extend(["q1", "q2", "q3"])
    assert level_two_due(session) is False
    session.progress.completed_questline_ids.append("q4")
    assert level_two_due(session) is True

    _, first = session.find_questline("q1")
    session.replace_questline(_written(first))
    assert [quest.id for _, quest in unwritten_at_level(session, 1)] == ["q2"]


def test_a_world_writes_level_one_and_not_level_two(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _patch(monkeypatch)

    async def run() -> list[str]:
        app, preferences = _app()
        await app.start()
        app.session = _world()
        await app.save_session()
        character_id = app.roster.active().id  # type: ignore[union-attr]
        await app.go(f"/characters/{character_id}")
        await app.preload.idle()
        restored, _ = _app(preferences=preferences)
        await restored.start()
        assert isinstance(restored.screen, LobbyScreen)
        await restored.screen.enter()
        reloaded = restored.roster.characters[0].session
        assert reloaded.world is not None
        written = {
            quest.id
            for zone in reloaded.world.zones
            for quest in zone.questlines
            if quest.written()
        }
        assert written == {"q1", "q2"}
        return list(calls)

    assert asyncio.run(run()) == ["q1", "q2"]


def test_four_clears_write_level_two_but_not_the_band_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _patch(monkeypatch)

    async def run() -> set[str]:
        host, preload = _preload()
        session = host.roster.active().session  # type: ignore[union-attr]
        session.progress.completed_questline_ids.extend(["q1", "q2", "q3", "q4"])
        preload.consider(host.character_id, session)
        await preload.idle()
        preload.consider(host.character_id, session)
        await preload.idle()
        return set(calls)

    assert asyncio.run(run()) == {"q1", "q2", "q3", "q4", "q5"}


def test_one_quest_is_not_written_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch(monkeypatch)
    gate = asyncio.Event()
    started = asyncio.Event()

    async def hold(
        _profile: PlayerProfile, _zone: Zone, quest: Questline
    ) -> Questline:
        calls.append(quest.id)
        if quest.id == "q1":
            started.set()
            await gate.wait()
        return _written(quest)

    monkeypatch.setattr("preload.generate_quest", hold)

    async def run() -> None:
        host, preload = _preload()
        session = host.roster.active().session  # type: ignore[union-attr]
        preload.consider(host.character_id, session)
        await started.wait()
        joined = asyncio.create_task(preload.ensure(host.character_id, "q1"))
        await asyncio.sleep(0)
        assert calls == ["q1"]
        gate.set()
        await joined
        await preload.idle()
        assert calls == ["q1", "q2"]
        _, quest = session.find_questline("q1")
        assert quest.written() is True

    asyncio.run(run())


def test_a_failed_write_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fail_once(
        _profile: PlayerProfile, _zone: Zone, quest: Questline
    ) -> Questline:
        calls.append(quest.id)
        if calls.count(quest.id) == 1:
            raise GenerationError("Grok did not answer.")
        return _written(quest)

    monkeypatch.setattr("preload.generate_quest", fail_once)

    async def run() -> None:
        host, preload = _preload()
        session = host.roster.active().session  # type: ignore[union-attr]
        preload.consider(host.character_id, session)
        await preload.idle()
        _, quest = session.find_questline("q1")
        assert quest.written() is False
        assert preload.error(host.character_id, "q1") == "Grok did not answer."
        await preload.ensure(host.character_id, "q1")
        _, quest = session.find_questline("q1")
        assert quest.written() is True
        assert calls.count("q1") == 2

    asyncio.run(run())


def test_abandon_cancels_a_write_so_it_can_start_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    gate = asyncio.Event()
    started = asyncio.Event()

    async def hold(
        _profile: PlayerProfile, _zone: Zone, quest: Questline
    ) -> Questline:
        calls.append(quest.id)
        if quest.id == "q1" and calls.count("q1") == 1:
            started.set()
            await gate.wait()
        return _written(quest)

    monkeypatch.setattr("preload.generate_quest", hold)

    async def run() -> None:
        host, preload = _preload()
        session = host.roster.active().session  # type: ignore[union-attr]
        preload.consider(host.character_id, session)
        await started.wait()
        await preload.abandon(host.character_id)
        _, quest = session.find_questline("q1")
        assert quest.written() is False
        assert calls == ["q1"]
        gate.set()
        preload.consider(host.character_id, session)
        await preload.idle()
        _, quest = session.find_questline("q1")
        assert quest.written() is True
        assert calls == ["q1", "q1", "q2"]

    asyncio.run(run())


def test_a_refused_save_puts_the_named_quest_back() -> None:
    async def run() -> None:
        app, preferences = _app()
        await app.start()
        app.session = _world()
        preferences.fail_writes = True
        character_id = app.roster.active().id  # type: ignore[union-attr]
        assert app.session is not None
        _, quest = app.session.find_questline("q1")
        with pytest.raises(GenerationError, match="did not save"):
            await app.commit_quest(character_id, _written(quest), quest)
        _, current = app.session.find_questline("q1")
        assert current.written() is False

    asyncio.run(run())


def _patch(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    async def fake(
        _profile: PlayerProfile, _zone: Zone, quest: Questline
    ) -> Questline:
        calls.append(quest.id)
        return _written(quest)

    monkeypatch.setattr("preload.generate_quest", fake)
    return calls


def _preload() -> tuple[_Memory, QuestPreload]:
    host = _Memory(_world())
    return host, QuestPreload(host)
