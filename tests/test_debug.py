import asyncio

from generator import ZONE_CASTS, GenerationError, QuestStub, WorldOutline, ZoneStub
from models import Questline, Session, World, Zone
from tests.test_app import FakePage
from tests.test_models import _session
from tests.test_screens import _Host, _texts
from ui.debug import confirm_regenerate
from ui.zones import ZonesScreen


def _named_world() -> World:
    return World(
        title="Replacement",
        zones=[
            Zone(
                id="zone-new",
                name="New",
                description="A new place.",
                min_level=1,
                max_level=2,
                people=["Mira"],
                questlines=[
                    Questline(
                        id="quest-new",
                        title="New quest",
                        summary="Learn it.",
                        speakers=["Mira"],
                    )
                ],
            )
        ],
    )


def _outline() -> WorldOutline:
    return WorldOutline(
        title="Discarded title",
        zones=[
            ZoneStub(
                id=f"zone-{index}",
                name=f"Place {index}",
                description="A place.",
                min_level=index + 1,
                max_level=index + 2,
                questlines=[
                    QuestStub(
                        id=f"q-{index}",
                        title=f"Quest {index}",
                        summary="Learn it.",
                        speakers=[ZONE_CASTS[index][0]],
                    )
                ],
            )
            for index in range(4)
        ],
    )


def _played(session: Session) -> None:
    session.progress.xp = 140
    session.progress.accepted_questline_ids.append("quest-state")
    session.progress.completed_dialog_ids.append("dialog-what")
    session.progress.completed_questline_ids.append("quest-state")
    session.progress.completed_miniboss_ids.append("boss-state")


def _choices(control: object) -> dict[str, object]:
    """Label to the control that handles a tap, in walk order."""

    found: dict[str, object] = {}
    if getattr(control, "on_click", None) is not None:
        values = [
            text
            for text in _texts(control)
            if text in {"World", "Zones", "Quests", "Lessons", "Cancel"}
        ]
        if len(values) == 1:
            found[values[0]] = control
    content = getattr(control, "content", None)
    if content is not None and content is not control and not isinstance(content, str):
        for label, choice in _choices(content).items():
            found.setdefault(label, choice)
    for child in getattr(control, "controls", None) or []:
        for label, choice in _choices(child).items():
            found.setdefault(label, choice)
    return found


def test_world_map_offers_debug_regeneration() -> None:
    session = _session()
    texts = _texts(ZonesScreen(_Host(session)).build())  # type: ignore[arg-type]
    assert "Debug: regenerate" in texts

    empty = Session(profile=session.profile, world=None)
    texts = _texts(ZonesScreen(_Host(empty)).build())  # type: ignore[arg-type]
    assert "Debug: regenerate" not in texts
    assert "Generate world" in texts


def test_debug_dialog_names_each_layer_and_starts_it() -> None:
    chosen: list[str] = []

    async def start(scope: str) -> None:
        chosen.append(scope)

    page = FakePage(400)
    confirm_regenerate(page, start)  # type: ignore[arg-type]
    dialog = page.dialogs[-1]
    choices = _choices(dialog)
    assert list(choices) == ["World", "Zones", "Quests", "Lessons", "Cancel"]
    copy = " ".join(_texts(dialog))
    assert "Opening lessons follow" in copy
    assert "The title stays" in copy
    assert "current zones" in copy
    assert "already written" in copy

    asyncio.run(choices["World"].on_click(None))  # type: ignore[attr-defined]
    assert chosen == ["world"]
    assert page.dialogs == []


def test_regenerate_world_clears_quest_progress_and_keeps_xp(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def forge(_profile, on_step) -> World:
        await on_step(0)
        await on_step(1)
        await on_step(2)
        return _named_world()

    monkeypatch.setattr("ui.debug.forge_world", forge)
    asyncio.run(screen.regenerate("world"))

    assert session.world is not None
    assert session.world.title == "Replacement"
    assert session.progress.xp == 140
    assert session.progress.completed_questline_ids == []
    assert session.progress.accepted_questline_ids == []
    assert screen.error is None
    assert screen.generating is False
    assert host.abandoned == 1
    assert host.considered == 1
    assert host.toasts == ["World replaced."]


def test_a_failed_forge_leaves_the_world(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def forge(_profile, _on_step) -> World:
        raise GenerationError("Grok did not answer.")

    monkeypatch.setattr("ui.debug.forge_world", forge)
    asyncio.run(screen.regenerate("world"))

    assert session.world is not None
    assert session.world.title == "React"
    assert session.progress.completed_questline_ids == ["quest-state"]
    assert session.progress.xp == 140
    assert screen.error == "Grok did not answer."
    assert host.abandoned == 0
    assert host.considered == 0
    assert host.toasts == []


def test_a_refused_save_puts_the_old_world_back(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    host.saved = False
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def forge(_profile, on_step) -> World:
        await on_step(2)
        return _named_world()

    monkeypatch.setattr("ui.debug.forge_world", forge)
    asyncio.run(screen.regenerate("world"))

    assert session.world is not None
    assert session.world.title == "React"
    assert session.progress.xp == 140
    assert session.progress.completed_dialog_ids == ["dialog-what"]
    assert screen.error is not None
    assert "did not save" in screen.error
    assert host.considered == 1


def test_regenerate_zones_keeps_the_title(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def concepts(_profile) -> list[str]:
        return ["hooks", "state", "effects", "routing"]

    async def outline(_profile, _concepts) -> WorldOutline:
        return _outline()

    monkeypatch.setattr("ui.debug.generate_concepts", concepts)
    monkeypatch.setattr("ui.debug.generate_outline", outline)
    asyncio.run(screen.regenerate("zones"))

    assert session.world is not None
    assert session.world.title == "React"
    assert [zone.name for zone in session.world.zones] == [
        "Place 0",
        "Place 1",
        "Place 2",
        "Place 3",
    ]
    assert [zone.skill for zone in session.world.zones] == [
        "hooks",
        "state",
        "effects",
        "routing",
    ]
    assert session.progress.xp == 140
    assert session.progress.completed_questline_ids == []
    assert host.toasts == ["Zones replaced."]


def test_regenerate_quests_replaces_them_inside_the_zone(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]
    calls: list[str] = []

    async def name(_profile, zone: Zone) -> list[Questline]:
        calls.append(zone.id)
        return [
            Questline(
                id="quest-new",
                title="New quest",
                summary="A new idea.",
                speakers=["Ada"],
            )
        ]

    monkeypatch.setattr("ui.debug.generate_zone_quests", name)
    asyncio.run(screen.regenerate("quests"))

    assert calls == ["zone-state"]
    assert session.world is not None
    zone = session.world.zones[0]
    assert zone.id == "zone-state"
    assert zone.name == "State"
    assert [quest.id for quest in zone.questlines] == ["quest-new"]
    assert session.progress.accepted_questline_ids == []
    assert session.progress.xp == 140
    assert host.abandoned == 1
    assert host.toasts == ["Quests replaced."]


def test_a_refused_quest_save_puts_them_back(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    host.saved = False
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def name(_profile, _zone: Zone) -> list[Questline]:
        return [
            Questline(
                id="quest-new",
                title="New quest",
                summary="A new idea.",
                speakers=["Ada"],
            )
        ]

    monkeypatch.setattr("ui.debug.generate_zone_quests", name)
    asyncio.run(screen.regenerate("quests"))

    assert session.world is not None
    assert [quest.id for quest in session.world.zones[0].questlines] == ["quest-state"]
    assert session.progress.accepted_questline_ids == ["quest-state"]
    assert session.progress.xp == 140
    assert screen.error is not None
    assert "did not save" in screen.error


def test_regenerate_lessons_keeps_the_quest_and_clears_reads(monkeypatch) -> None:
    session = _session()
    assert session.world is not None
    session.world.zones[0].questlines.append(
        Questline(
            id="quest-bare", title="Bare", summary="Not written.", speakers=["Ada"]
        )
    )
    _played(session)
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]
    calls: list[str] = []

    async def rewrite(_profile, _zone: Zone, quest: Questline) -> Questline:
        calls.append(quest.id)
        fresh = quest.model_copy(deep=True)
        fresh.dialogs[0].id = "dialog-fresh-a"
        fresh.dialogs[1].id = "dialog-fresh-b"
        assert fresh.miniboss is not None
        fresh.miniboss.id = "boss-fresh"
        fresh.miniboss.games[0].id = "game-fresh"
        return fresh

    monkeypatch.setattr("ui.debug.generate_quest", rewrite)
    asyncio.run(screen.regenerate("lessons"))

    assert calls == ["quest-state"]
    assert session.world is not None
    _, quest = session.find_questline("quest-state")
    assert quest.title == "useState"
    assert quest.dialogs[0].id == "dialog-fresh-a"
    assert session.progress.accepted_questline_ids == ["quest-state"]
    assert session.progress.completed_dialog_ids == []
    assert session.progress.completed_questline_ids == []
    assert session.progress.completed_miniboss_ids == []
    assert session.progress.xp == 140
    assert host.toasts == ["Lessons rewritten."]


def test_lessons_with_nothing_written_does_not_call_the_model(monkeypatch) -> None:
    session = _session()
    assert session.world is not None
    session.world.zones[0].questlines = [
        Questline(
            id="quest-bare", title="Bare", summary="Not written.", speakers=["Ada"]
        )
    ]
    host = _Host(session)
    screen = ZonesScreen(host)  # type: ignore[arg-type]
    called = False

    async def rewrite(_profile, _zone, _quest) -> Questline:
        nonlocal called
        called = True
        raise AssertionError("no lesson to rewrite")

    monkeypatch.setattr("ui.debug.generate_quest", rewrite)
    asyncio.run(screen.regenerate("lessons"))

    assert called is False
    assert screen.error is None
    assert host.abandoned == 0
    assert host.toasts == ["No lessons have been written yet."]


def test_a_refused_lesson_save_restores_the_read(monkeypatch) -> None:
    session = _session()
    _played(session)
    host = _Host(session)
    host.saved = False
    screen = ZonesScreen(host)  # type: ignore[arg-type]

    async def rewrite(_profile, _zone, quest: Questline) -> Questline:
        fresh = quest.model_copy(deep=True)
        fresh.dialogs[0].id = "dialog-fresh-a"
        fresh.dialogs[1].id = "dialog-fresh-b"
        assert fresh.miniboss is not None
        fresh.miniboss.id = "boss-fresh"
        fresh.miniboss.games[0].id = "game-fresh"
        return fresh

    monkeypatch.setattr("ui.debug.generate_quest", rewrite)
    asyncio.run(screen.regenerate("lessons"))

    _, quest = session.find_questline("quest-state")
    assert quest.dialogs[0].id == "dialog-what"
    assert session.progress.completed_dialog_ids == ["dialog-what"]
    assert session.progress.xp == 140
    assert screen.error is not None
    assert "did not save" in screen.error
