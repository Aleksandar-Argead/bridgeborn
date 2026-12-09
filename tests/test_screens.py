import asyncio

import flet as ft
import pytest

from generator import GenerationError
from models import (
    Choice,
    DialogBlock,
    KnownSkill,
    Miniboss,
    MultipleChoiceGame,
    PlayerProfile,
    Progress,
    Questline,
    Roster,
    Session,
    SkillGap,
    TeachingDialog,
    World,
    Zone,
)
from tests.test_models import _session
from ui.dialog import DialogScreen
from ui.forge import FORGE_TIPS, ForgeScreen
from ui.host import Host, OnboardingDraft
from ui.miniboss import MinibossScreen
from ui.npc import NpcScreen
from ui.onboarding import (
    CHARACTER,
    CharacterScreen,
    DomainScreen,
    GapEditor,
    GoalScreen,
    LackScreen,
    StackScreen,
)
from ui.questline import QuestlineScreen
from ui.quests import QuestsScreen
from ui.road import RoadScreen, road_sheet
from ui.start import StartScreen
from ui.theme import CONTAINER_LOW, PRIMARY, SECONDARY
from ui.world import MONO, build_world
from ui.zones import ZoneScreen, ZonesScreen


class _Host:
    def __init__(self, session: Session | None = None) -> None:
        self.roster = Roster()
        self.session = session
        if session is not None:
            character = self.roster.add(session.profile.skill_names()[0], session.profile)
            character.session = session
        self.draft = OnboardingDraft()
        self.toasts: list[str] = []
        self.writing: set[str] = set()
        self.write_error: str | None = None
        self.abandoned = 0
        self.considered = 0
        self.saved = True
        self.page = None

    def play(self, suffix: str) -> str:
        character = self.roster.active()
        if character is None:
            return "/onboarding"
        return f"/characters/{character.id}{suffix}"

    def entry(self) -> str:
        if self.roster.characters:
            return "/characters"
        return "/onboarding"

    def path(self) -> str:
        return "/"

    def roster_ready(self) -> bool:
        return True

    async def load_roster(self) -> None:
        return None

    async def go(self, route: str) -> None:
        return None

    def refresh(self) -> None:
        return None

    def toast(self, message: str) -> None:
        self.toasts.append(message)

    async def save_session(self) -> bool:
        return self.saved

    def quest_is_writing(self, questline_id: str) -> bool:
        return questline_id in self.writing

    def quest_write_error(self, questline_id: str) -> str | None:
        return self.write_error

    async def ensure_quest(self, questline_id: str) -> Questline:
        raise GenerationError("This test host does not write quests.")

    def consider_preload(self) -> None:
        self.considered += 1

    async def abandon_quest_writes(self) -> None:
        self.abandoned += 1

    def confirm_delete(self, character_id: str) -> None:
        return None

    async def clear_session(self) -> None:
        return None


def _texts(control: object) -> list[str]:
    found: list[str] = []
    value = getattr(control, "value", None)
    if isinstance(value, str):
        found.append(value)
    content = getattr(control, "content", None)
    if content is not None and content is not control:
        found.extend(_texts(content))
    for child in getattr(control, "controls", None) or []:
        found.extend(_texts(child))
    return found


def _controls(control: object, kind: type) -> list[object]:
    found: list[object] = []
    if isinstance(control, kind):
        found.append(control)
    content = getattr(control, "content", None)
    if content is not None and content is not control:
        found.extend(_controls(content, kind))
    for child in getattr(control, "controls", None) or []:
        found.extend(_controls(child, kind))
    return found


def _lesson_column(control: ft.Control) -> ft.Column:
    """The scrolling column that holds the lesson text."""

    columns = [
        column
        for column in _controls(control, ft.Column)
        if isinstance(column, ft.Column)
        and "Call the hook at the top of the component." in _texts(column)
        and column.scroll == ft.ScrollMode.AUTO
    ]
    assert len(columns) == 1
    return columns[0]


async def _noop() -> None:
    return None


async def _open_zone(_: str) -> None:
    return None


def test_world_map_offers_entry_only_inside_the_level_band() -> None:
    session = _session()
    assert session.world is not None
    session.progress.completed_questline_ids.append(
        session.world.zones[0].questlines[0].id
    )
    locked = session.world.zones[0].questlines[0].model_copy(deep=True)
    locked.id = "quest-locked"
    locked.dialogs[0].id = "dialog-locked-a"
    locked.dialogs[1].id = "dialog-locked-b"
    assert locked.miniboss is not None
    locked.miniboss.id = "boss-locked"
    locked.miniboss.games[0].id = "game-locked"
    session.world.zones.append(
        session.world.zones[0].model_copy(
            deep=True,
            update={
                "id": "zone-locked",
                "name": "Async Bastion",
                "description": "Race conditions.",
                "min_level": 5,
                "max_level": 7,
                "questlines": [locked],
            },
        )
    )

    texts = _texts(
        build_world(
            session,
            None,
            None,
            False,
            _noop,
            _open_zone,
            _noop,
            _noop,
        )
    )
    assert "Characters" not in texts
    assert "Delete this character" not in texts
    assert "WORLD MAP" in texts
    assert "0 / 100 XP" in texts
    assert texts.count("Enter Zone") == 1
    assert "Requires Lv 5" in texts
    assert "Up to Lv" not in " ".join(texts)


def test_world_map_still_offers_a_zone_the_player_has_outgrown() -> None:
    session = _session()
    assert session.world is not None
    session.world.zones[0].max_level = 1
    session.progress.xp = 100
    session.progress.level = 2
    texts = _texts(
        build_world(
            session,
            None,
            None,
            False,
            _noop,
            _open_zone,
            _noop,
            _noop,
        )
    )
    assert texts.count("Enter Zone") == 1
    assert "Up to Lv 1" not in texts


def test_zone_card_shows_the_skill_and_an_old_place_alone() -> None:
    session = _session()
    assert session.world is not None
    session.world.zones[0].skill = "Hooks"
    session.world.zones[0].name = "Ashledger"
    session.world.zones.append(
        Zone(
            id="zone-plain",
            name="Old Fen",
            description="A place with no skill stored.",
            min_level=1,
            max_level=4,
            questlines=[
                Questline(
                    id="quest-plain",
                    title="Later",
                    summary="Not written.",
                    speakers=["Ada"],
                )
            ],
        )
    )
    texts = _texts(
        build_world(
            session,
            None,
            None,
            False,
            _noop,
            _open_zone,
            _noop,
            _noop,
        )
    )
    assert "Hooks" in texts
    assert "Ashledger" in texts
    assert texts.count("Old Fen") == 1


def test_a_forge_that_generates_nothing_stops_on_that_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = Session(
        profile=PlayerProfile(
            skills=["Python"],
            domain="web APIs",
            experience="three years",
            goal="learn Go",
            gaps=[SkillGap(name="Hooks")],
        )
    )

    async def forge(_profile: PlayerProfile, on_step, work=None) -> World:
        await on_step(0)
        await on_step(1)
        if work is not None:
            work.concepts = [["Hooks"]]
        raise GenerationError("Grok did not generate an answer.")

    monkeypatch.setattr("ui.forge.forge_world", forge)
    screen = ForgeScreen(_Host(session))  # type: ignore[arg-type]
    asyncio.run(screen.generate())
    texts = _texts(screen.build())

    assert screen.active == 1
    assert screen.done == 0
    assert screen.generating is False
    assert session.world is None
    assert "Grok did not generate an answer." in texts
    assert "Stopped" in texts
    assert "Done" in texts
    assert "Try again" in texts
    assert "Forging ·" not in texts
    assert "Forging…" not in texts
    assert "Queued" in texts


def test_try_again_continues_from_the_step_that_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = Session(
        profile=PlayerProfile(
            skills=["Python"],
            domain="web APIs",
            experience="three years",
            goal="learn Go",
            gaps=[SkillGap(name="Hooks")],
        )
    )
    screen = ForgeScreen(_Host(session))  # type: ignore[arg-type]
    seen: list[object] = []

    async def forge(_profile: PlayerProfile, on_step, work=None) -> World:
        seen.append(work)
        if len(seen) == 1:
            await on_step(0)
            await on_step(1)
            if work is not None:
                work.concepts = [["Hooks"]]
            raise GenerationError("Grok did not answer.")
        assert screen.done == 0
        assert screen.active == 1
        assert screen.generating is True
        await on_step(1)
        raise GenerationError("still down")

    monkeypatch.setattr("ui.forge.forge_world", forge)
    asyncio.run(screen.generate())
    assert screen.done == 0
    assert screen.active == 1
    asyncio.run(screen.generate())

    assert seen[0] is seen[1]
    assert screen.done == 0
    assert screen.active == 1
    assert "still down" in _texts(screen.build())


def test_forge_screen_carries_the_chosen_skills() -> None:
    session = _session()
    session.profile.gaps = [
        SkillGap(name=name) for name in ("Hooks", "State", "Effects", "Routing")
    ]
    texts = _texts(ForgeScreen(_Host(session)).build())  # type: ignore[arg-type]
    assert "Carry 4 skills across 1 zone: Hooks, State, Effects, Routing" in texts
    assert not any("concept" in text.casefold() for text in texts)
    assert "Name 1 zone and the quests in each" in texts
    assert "Seat the prewritten cast and map the world" in texts
    assert "Write the opening quests" in texts


def test_forge_screen_shows_one_loading_tip() -> None:
    texts = _texts(ForgeScreen(_Host(_session())).build())  # type: ignore[arg-type]
    shown = [tip for tip in FORGE_TIPS if tip in texts]
    assert len(shown) == 1
    assert texts.count("Tip") == 1
    tip_at = texts.index("Tip")
    assert texts[tip_at + 1] == shown[0]


def test_forge_tips_rotate_when_the_interval_elapses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    screen = ForgeScreen(_Host(_session()))  # type: ignore[arg-type]
    screen.build()
    line = screen._tip_line
    assert line is not None
    first = screen.current_tip()
    refreshes: list[str] = []

    def refresh() -> None:
        refreshes.append(screen.current_tip())
        screen.stop()

    screen.host.refresh = refresh  # type: ignore[method-assign]
    monkeypatch.setattr("ui.forge.TIP_SECONDS", 0)
    asyncio.run(screen.start())

    assert refreshes == [screen.current_tip()]
    assert screen.current_tip() != first
    assert screen.current_tip() in FORGE_TIPS
    assert line.value == screen.current_tip()


def test_stopping_the_forge_screen_keeps_the_current_tip() -> None:
    async def scenario() -> None:
        screen = ForgeScreen(_Host(_session()))  # type: ignore[arg-type]
        first = screen.current_tip()
        task = asyncio.create_task(screen.start())
        await asyncio.sleep(0)
        screen.stop()
        await asyncio.wait_for(task, timeout=1)
        assert screen.current_tip() == first

    asyncio.run(scenario())


def test_one_pass_of_forge_tips_shows_each_line_once() -> None:
    screen = ForgeScreen(_Host(_session()))  # type: ignore[arg-type]
    seen = [screen.current_tip()]
    for _ in range(len(FORGE_TIPS) - 1):
        screen._advance_tip()
        seen.append(screen.current_tip())
    assert len(set(seen)) == len(FORGE_TIPS)


def test_a_new_pass_of_forge_tips_does_not_open_on_the_line_just_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    screen = ForgeScreen(_Host(_session()))  # type: ignore[arg-type]
    screen._order = [0, 1]
    screen._cursor = 1

    def shuffle(order: list[int]) -> None:
        order[:] = [1, 0]

    monkeypatch.setattr("ui.forge.random.shuffle", shuffle)
    screen._advance_tip()
    assert screen.current_tip() == FORGE_TIPS[0]


def test_quest_log_names_the_next_unfinished_zone() -> None:
    zones = [
        Zone(
            id=f"zone-{index}",
            name=place,
            skill=skill,
            description="A place on the road.",
            min_level=1,
            max_level=9,
            questlines=[
                Questline(
                    id=f"quest-{index}",
                    title=f"Lesson {index}",
                    summary="One idea.",
                    speakers=["Mira"],
                )
            ],
        )
        for index, (skill, place) in enumerate(
            [
                ("Hooks", "Ashledger"),
                ("", "Old Fen"),
                ("Effects", "Cinder"),
                ("Routing", "Last Gate"),
            ]
        )
    ]
    session = Session(
        profile=PlayerProfile(skills=["Python"], domain="web", goal="learn React"),
        world=World(title="The road", zones=zones),
    )
    host: Host = _Host(session)  # type: ignore[assignment]
    texts = _texts(QuestsScreen(host).build())
    assert "Next: Hooks" in texts
    assert "Lesson 0" in texts
    assert "Lesson 1" not in texts
    assert "Pick up from Mira in Ashledger." in texts
    assert "Continue" not in texts
    assert "Review" not in texts

    session.progress.completed_questline_ids.append("quest-0")
    texts = _texts(QuestsScreen(host).build())
    assert "Next: Old Fen" in texts
    assert "Review" in texts
    assert "Pick up from Mira in Old Fen." in texts
    assert "Continue" not in texts
    headings = [
        text
        for text in texts
        if text in {"Hooks", "Ashledger", "Old Fen", "Effects", "Cinder"}
    ]
    assert headings == ["Hooks", "Ashledger", "Old Fen"]

    session.accept_quest("quest-1")
    texts = _texts(QuestsScreen(host).build())
    assert "Continue" in texts
    assert "Pick up from Mira in Old Fen." not in texts

    session.progress.completed_questline_ids = [f"quest-{index}" for index in range(4)]
    texts = _texts(QuestsScreen(host).build())
    assert "The road is finished." in texts
    assert not any(text.startswith("Next:") for text in texts)
    places = [
        text
        for text in texts
        if text
        in {
            "Hooks",
            "Ashledger",
            "Old Fen",
            "Effects",
            "Cinder",
            "Routing",
            "Last Gate",
        }
    ]
    assert places == [
        "Hooks",
        "Ashledger",
        "Old Fen",
        "Effects",
        "Cinder",
        "Routing",
        "Last Gate",
    ]


def test_character_settings_lists_the_open_profile() -> None:
    screen = StartScreen(_Host(_session()))  # type: ignore[arg-type]
    built = screen.build()
    texts = _texts(built)
    fields = _controls(built, ft.TextField)
    assert "HERO PROFILE" in texts
    assert "Character Settings" in texts
    assert "TypeScript" in texts
    assert "TypeScript · working" in texts
    assert "Not recorded" in texts
    assert "Experience" in texts
    assert "frontend web" in texts
    assert "learn React" in texts
    assert "Save Changes" in texts
    assert "Switch Character" in texts
    assert "Hero" in texts
    assert [field.value for field in fields] == ["TypeScript"]


def test_origin_cycles_a_graph_skill_and_keeps_a_custom_one() -> None:
    host = _Host()
    screen = StackScreen(host)
    asyncio.run(screen.add_named("Python"))
    asyncio.run(screen.add_named("Flet"))
    asyncio.run(screen._cycle("Python")())
    texts = _texts(screen.build())
    assert host.draft.skills[0].skill_id == 75
    assert host.draft.skills[0].level == "strong"
    assert host.draft.skills[1].skill_id is None
    assert host.draft.skills[1].level == "working"
    assert "Python · strong" in texts
    assert "Flet · working" in texts
    assert "+ Python" in texts
    assert "+ FastAPI" in texts


def test_realm_will_not_continue_without_experience() -> None:
    host = _Host()
    labels = [field.label for field in _controls(DomainScreen(host).build(), ft.TextField)]
    assert "Experience" in labels
    host.draft.domain = "Fintech"
    screen = DomainScreen(host)
    asyncio.run(screen._next())
    assert host.draft.error == "Add your experience."
    host.draft.experience = "Three years"
    asyncio.run(screen._next())
    assert host.draft.error is None


def test_destiny_says_the_goal_can_be_a_role_a_project_or_a_stack() -> None:
    texts = _texts(GoalScreen(_Host()).build())
    assert "It can be a role, a project, or a new stack." in texts


def test_hero_shows_each_skill_level_and_experience_as_text() -> None:
    session = _session()
    session.profile = PlayerProfile(
        skills=[
            KnownSkill(name="Python", level="strong"),
            KnownSkill(name="Flet", level="learning"),
        ],
        domain="web APIs",
        experience="three years",
        goal="a project: billing",
    )
    built = StartScreen(_Host(session)).build()  # type: ignore[arg-type]
    texts = _texts(built)
    fields = _controls(built, ft.TextField)
    assert "Python · strong" in texts
    assert "Flet · learning" in texts
    assert "three years" in texts
    assert "web APIs" in texts
    assert "a project: billing" in texts
    assert [field.value for field in fields] == ["Python"]


def _next_button(control: ft.Control) -> ft.OutlinedButton:
    buttons = [
        button
        for button in _controls(control, ft.OutlinedButton)
        if isinstance(button, ft.OutlinedButton) and "Next" in _texts(button)
    ]
    assert len(buttons) == 1
    return buttons[0]


def test_a_failed_gap_call_shows_the_error_and_the_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(_profile: object) -> list[object]:
        raise GenerationError("Grok did not answer.")

    monkeypatch.setattr("ui.onboarding.lack.propose_gaps", fail)
    host = _Host()
    host.draft.skills = [KnownSkill(name="Git", level="working")]
    host.draft.domain = "tools"
    host.draft.experience = "a year"
    host.draft.goal = "Python"
    screen = LackScreen(host)
    asyncio.run(screen.start())

    texts = _texts(screen.build())
    assert host.draft.error == "Grok did not answer."
    assert "Grok did not answer." in texts
    assert any("same group share a zone" in text for text in texts)
    assert "Step 4 of 5" in texts
    assert [gap.name for gap in screen.editor.gaps] == [
        "FastAPI",
        "Django",
        "Pandas",
        "NumPy",
        "Flask",
        "LangChain",
    ]
    assert "1. FastAPI" in texts
    assert _next_button(screen.build()).disabled is False


def test_a_gap_call_is_dropped_when_the_goal_changes_mid_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = _Host()
    host.draft.skills = [KnownSkill(name="Git", level="working")]
    host.draft.domain = "tools"
    host.draft.experience = "a year"
    host.draft.goal = "Python"
    calls = {"count": 0}

    async def fail(profile: PlayerProfile) -> list[SkillGap]:
        calls["count"] += 1
        if profile.goal == "Python":
            host.draft.goal = "Rust"
        raise GenerationError("Grok did not answer.")

    monkeypatch.setattr("ui.onboarding.lack.propose_gaps", fail)
    screen = LackScreen(host)
    asyncio.run(screen.start())

    assert calls["count"] == 2
    assert host.draft.goal == "Rust"
    assert host.draft.gaps_for == "Rust"
    assert host.draft.gaps == []
    assert host.draft.error == "Grok did not answer."
    assert "1. FastAPI" not in _texts(screen.build())


def test_lack_shows_a_loading_state_while_gaps_are_proposed() -> None:
    host = _Host()
    host.draft.goal = "Python"
    host.draft.proposing = True
    screen = LackScreen(host)
    built = screen.build()
    texts = _texts(built)
    assert "Finding the skills you still need." in texts
    assert len(_controls(built, ft.ProgressRing)) == 1
    assert "A skill that is not listed" not in texts
    assert _next_button(built).disabled is True

    host.draft.proposing = False
    host.draft.gaps_for = "Python"
    host.draft.gaps = [SkillGap(name="FastAPI")]
    settled = screen.build()
    settled_texts = _texts(settled)
    assert "Finding the skills you still need." not in settled_texts
    assert _controls(settled, ft.ProgressRing) == []
    assert "1. FastAPI" in settled_texts
    assert _next_button(settled).disabled is False


def test_lack_next_needs_one_skill_and_saves_that_order() -> None:
    host = _Host()
    host.draft.skills = [KnownSkill(name="Python", level="strong")]
    host.draft.domain = "web APIs"
    host.draft.experience = "three years"
    host.draft.goal = "ship APIs"
    host.draft.name = "Ada"
    host.draft.gaps_for = "ship APIs"
    screen = LackScreen(host)
    gone: list[str] = []

    async def go(route: str) -> None:
        gone.append(route)

    host.go = go  # type: ignore[method-assign]
    host.draft.gaps = []
    screen.editor.gaps = host.draft.gaps
    assert _next_button(screen.build()).disabled is True
    asyncio.run(screen._next())
    assert gone == []
    for count in (1, 2, 3, 5, 6):
        host.draft.gaps = [SkillGap(name=f"Extra {index}") for index in range(count)]
        screen.editor.gaps = host.draft.gaps
        assert _next_button(screen.build()).disabled is False

    host.draft.gaps = []
    screen.editor.gaps = host.draft.gaps
    assert screen.editor.add("Flask") is None
    assert screen.editor.add("Django") is None
    assert screen.editor.add("Pandas") is None
    assert screen.editor.add("NumPy") is None
    assert screen.editor.add("Bridgeborn") is None
    assert "5. Bridgeborn" in _texts(screen.build())
    assert "+ FastAPI" in _texts(screen.build())
    assert _next_button(screen.build()).disabled is False
    assert screen.editor.remove(3) is True
    texts = _texts(screen.build())
    assert not any(text[:1].isdigit() and text.endswith("NumPy") for text in texts)
    assert "4. Bridgeborn" in texts
    screen.editor.move(0, 1)
    assert [gap.name for gap in screen.editor.gaps] == [
        "Django",
        "Flask",
        "Pandas",
        "Bridgeborn",
    ]
    assert _next_button(screen.build()).disabled is False
    asyncio.run(screen._next())
    assert gone == [CHARACTER]
    asyncio.run(CharacterScreen(host)._next())  # type: ignore[arg-type]
    character = host.roster.active()
    assert character is not None
    assert [gap.name for gap in character.session.profile.gaps] == [
        "Django",
        "Flask",
        "Pandas",
        "Bridgeborn",
    ]
    assert character.session.profile.gaps[0].skill_id == 57
    assert character.session.profile.gaps[1].skill_id == 58
    assert character.session.profile.gaps[3].skill_id is None


def test_a_locked_gap_cannot_be_removed_and_a_typed_match_keeps_its_id() -> None:
    editor = GapEditor(
        [SkillGap(name="Django"), SkillGap(name="Flask")],
        locked={"django"},
    )
    assert editor.remove(0) is False
    assert [gap.name for gap in editor.gaps] == ["Django", "Flask"]
    assert editor.remove(1) is True
    assert "Remove" not in _texts(editor.build())
    assert editor.add("Django") == "That skill is already on the road."
    assert editor.add("react.js") is None
    assert editor.gaps[-1].name == "react.js"
    assert editor.gaps[-1].skill_id == 9


def test_screens_build_without_a_page() -> None:
    session = _session()
    host: Host = _Host(session)  # type: ignore[assignment]
    questline = session.world.zones[0].questlines[0]  # type: ignore[union-attr]
    assert StartScreen(_Host()).build() is not None  # type: ignore[arg-type]
    assert ForgeScreen(_Host()).build() is not None  # type: ignore[arg-type]
    host = _Host()  # type: ignore[arg-type]
    assert StackScreen(host).build() is not None
    assert DomainScreen(host).build() is not None
    assert GoalScreen(host).build() is not None
    assert LackScreen(host).build() is not None
    assert CharacterScreen(host).build() is not None
    zones = ZonesScreen(host)
    assert zones.build() is not None
    zones.status = "Asking Grok…"
    zones.generating = True
    empty = Session(
        profile=PlayerProfile(skills=["Go"], domain="services", goal="learn Rust")
    )
    empty_zones = ZonesScreen(_Host(empty))  # type: ignore[arg-type]
    assert empty_zones.build() is not None
    assert ZoneScreen(host, session.world.zones[0].id).build() is not None  # type: ignore[union-attr]
    assert (
        QuestlineScreen(host, session.world.zones[0].id, questline.id).build()
        is not None
    )  # type: ignore[union-attr]
    assert (
        DialogScreen(host, session.world.zones[0].id, questline.id, 0).build()
        is not None
    )  # type: ignore[union-attr]
    assert (
        MinibossScreen(host, session.world.zones[0].id, questline.id).build()
        is not None
    )  # type: ignore[union-attr]
    played: Host = _Host(session)  # type: ignore[assignment]
    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")
    npc = NpcScreen(played, session.world.zones[0].id, "Ada")  # type: ignore[union-attr]
    npc.open_topics.add("dialog-what")
    assert npc.build() is not None
    quests = QuestsScreen(played)
    texts = _texts(quests.build())
    assert "1 of 1 quests cleared" not in texts
    assert "In progress" in texts
    assert "Beat 1 of 3 · 50 XP left" in texts
    assert "10 XP earned" in texts


def test_quest_info_matches_the_zone_chrome() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    quest = zone.questlines[0]
    host: Host = _Host(session)  # type: ignore[assignment]
    locked = _texts(QuestlineScreen(host, zone.id, quest.id).build())
    assert "Talk" not in locked
    assert "Ready" not in locked
    assert locked.count("Locked") >= 2
    session.accept_quest(quest.id)
    texts = _texts(QuestlineScreen(host, zone.id, quest.id).build())
    assert "useState" in texts
    assert "Hold a value across renders." in texts
    assert "With Ada" in texts
    assert "Lessons" in texts
    assert "Lesson 1" in texts
    assert "Ready" in texts
    assert "Talk" in texts
    assert "Lesson 2" in texts
    assert "Locked" in texts
    assert "State Warden" in texts
    assert "Beat 0 of 3 · 60 XP left" in texts
    assert "0 / 100 XP" in texts
    assert "Worlds" in texts
    assert "Quests" in texts
    assert "Hero" in texts


def test_unnamed_quest_info_offers_to_write_it() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    zone.questlines[0] = Questline(
        id="quest-later",
        title="useEffect",
        summary="Run after render.",
        speakers=["Ada"],
    )
    host = _Host(session)
    host.write_error = "Grok did not answer."
    texts = _texts(QuestlineScreen(host, zone.id, "quest-later").build())  # type: ignore[arg-type]
    assert "useEffect" in texts
    assert "Run after render." in texts
    assert "Grok did not answer." in texts
    assert "Try again" in texts
    assert "Begin" not in texts
    assert "Write this quest" not in texts
    assert "Lessons" not in texts


def test_a_quest_being_written_says_preparing() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    zone.questlines[0] = Questline(
        id="quest-later",
        title="useEffect",
        summary="Run after render.",
        speakers=["Ada"],
    )
    host = _Host(session)
    host.writing.add("quest-later")
    texts = _texts(QuestlineScreen(host, zone.id, "quest-later").build())  # type: ignore[arg-type]
    assert "Preparing…" in texts
    assert "Begin" not in texts
    assert "Lessons" not in texts


def test_zone_card_shows_the_quest_only_for_its_giver() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    zone.people = ["Ada", "Bea"]
    quest = zone.questlines[0]
    quest.speakers = ["Ada", "Bea"]
    quest.dialogs[1].npc_name = "Bea"
    host: Host = _Host(session)  # type: ignore[assignment]

    texts = _texts(ZoneScreen(host, zone.id).build())
    assert texts.count("useState") == 1
    assert "Talk" not in texts
    assert "Accept Quest" in _texts(NpcScreen(host, zone.id, "Ada").build())

    bea = _texts(NpcScreen(host, zone.id, "Bea").build())
    assert "View Quest" not in bea
    assert "Continue Quest" not in bea
    assert "Talk" not in bea
    assert "Locked" not in bea

    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")
    ready = _texts(NpcScreen(host, zone.id, "Bea").build())
    assert "Talk" in ready
    assert "Call the hook at the top of the component." in ready
    assert "View Quest" not in ready

    zone_after = _texts(ZoneScreen(host, zone.id).build())
    assert "useState" not in zone_after
    ada = _texts(NpcScreen(host, zone.id, "Ada").build())
    assert "View Quest" not in ada
    assert "Continue Quest" not in ada
    assert "Review" in ada


def test_lesson_finishes_by_reading() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    quest = zone.questlines[0]
    host: Host = _Host(session)  # type: ignore[assignment]
    screen = DialogScreen(host, zone.id, quest.id, 1)

    locked = _texts(screen.build())
    assert "Accept this quest before reading it." in locked
    assert "Back to the quest" in locked
    assert "Finish Reading" not in locked
    assert "Back without saving" not in locked

    session.accept_quest(quest.id)
    reading = screen.build()
    texts = _texts(reading)
    assert "Finish Reading" in texts
    assert "Back without saving" not in texts
    assert "Mark as read" not in texts
    assert "Lesson 2 of 2" in texts
    assert "Ada" in texts
    assert "Call the hook at the top of the component." in texts
    assert "Like a variable that must be declared up front." in texts
    assert "You will receive" not in texts
    assert "You received" not in texts
    assert "+10 XP" not in texts
    assert "useState" in texts
    assert "0 / 100 XP" in texts
    lesson = _lesson_column(reading)
    assert lesson.scroll == ft.ScrollMode.AUTO
    assert lesson.expand
    card = next(
        box
        for box in _controls(reading, ft.Container)
        if getattr(box, "content", None) is lesson
    )
    assert card.expand
    assert "Worlds" not in texts
    assert _controls(reading, ft.IconButton) == []

    session.complete_dialog("dialog-how")
    again = _texts(screen.build())
    assert "Finish Reading" in again
    assert "You received" not in again
    assert "You will receive" not in again
    assert "Back without saving" not in again


def _back_bars(control: ft.Control) -> list[ft.Container]:
    return [
        box
        for box in _controls(control, ft.Container)
        if isinstance(box, ft.Container)
        and box.bgcolor == CONTAINER_LOW
        and "Back to the quest" in _texts(box)
    ]


def test_miniboss_uses_the_lesson_chrome() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    quest = zone.questlines[0]
    host: Host = _Host(session)  # type: ignore[assignment]
    screen = MinibossScreen(host, zone.id, quest.id)
    playing = screen.build()
    texts = _texts(playing)
    assert "Final challenge" in texts
    assert "State Warden" in texts
    assert "Show what you kept." in texts
    assert "Which hook stores state?" in texts
    assert "useState" in texts
    assert "useMemo" in texts
    assert "Lv 1" in texts
    assert "0 / 100 XP" in texts
    assert "Back to the quest" in texts
    assert "Cleared" not in texts
    assert "Not quite. Try another answer." not in texts
    assert "useState keeps a value across renders." not in texts
    assert "Worlds" not in texts
    assert "Quests" not in texts
    assert "Hero" not in texts
    assert _controls(playing, ft.IconButton) == []

    challenge = [
        column
        for column in _controls(playing, ft.Column)
        if isinstance(column, ft.Column)
        and "Which hook stores state?" in _texts(column)
        and column.scroll == ft.ScrollMode.AUTO
    ]
    assert len(challenge) == 1
    assert challenge[0].expand
    card = next(
        box
        for box in _controls(playing, ft.Container)
        if getattr(box, "content", None) is challenge[0]
    )
    assert isinstance(card, ft.Container)
    assert card.expand
    assert card.border == ft.Border.all(1, PRIMARY)

    bars = _back_bars(playing)
    assert len(bars) == 2
    quiet = [bar for bar in bars if not _controls(bar, ft.Icon)]
    emphasized = [bar for bar in bars if _controls(bar, ft.Icon)]
    assert len(quiet) == 1 and quiet[0].visible is True
    assert len(emphasized) == 1 and emphasized[0].visible is False

    session.accept_quest(quest.id)
    session.complete_dialog("dialog-what")
    session.complete_dialog("dialog-how")
    wrong = next(
        button
        for button in _controls(playing, ft.OutlinedButton)
        if _texts(button) == ["useMemo"]
    )
    asyncio.run(wrong.on_click(None))  # type: ignore[arg-type]
    assert "Not quite. Try another answer." in _texts(playing)
    assert host.toasts == []

    right = next(
        button
        for button in _controls(playing, ft.OutlinedButton)
        if _texts(button) == ["useState"]
    )
    asyncio.run(right.on_click(None))  # type: ignore[arg-type]
    assert host.toasts == ["+40 XP"]
    assert "boss-state" in session.progress.completed_miniboss_ids
    assert "useState keeps a value across renders." in _texts(playing)
    assert "Cleared" in _texts(playing)
    assert quiet[0].visible is False
    assert emphasized[0].visible is True
    assert wrong.disabled is True
    assert right.disabled is True
    assert right.style is not None
    assert right.style.side == ft.BorderSide(1, SECONDARY)

    review = _texts(screen.build())
    assert "Cleared" in review
    assert "useState keeps a value across renders." in review
    assert "Back to the quest" in review


def test_an_answer_paints_the_miniboss_on_the_first_click(monkeypatch) -> None:
    """The XP toast consumes the click's auto-update, so the screen must paint itself."""

    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    quest = zone.questlines[0]
    host: Host = _Host(session)  # type: ignore[assignment]
    screen = MinibossScreen(host, zone.id, quest.id)
    playing = screen.build()
    session.accept_quest(quest.id)
    session.complete_dialog("dialog-what")
    session.complete_dialog("dialog-how")
    painted: list[ft.Control] = []

    def update(self: ft.Control) -> None:
        painted.append(self)

    monkeypatch.setattr(ft.Control, "update", update)
    monkeypatch.setattr("ui.miniboss._on_page", lambda _control: True)

    wrong = next(
        button
        for button in _controls(playing, ft.OutlinedButton)
        if _texts(button) == ["useMemo"]
    )
    asyncio.run(wrong.on_click(None))  # type: ignore[arg-type]
    assert painted == [playing]
    assert "Not quite. Try another answer." in _texts(playing)

    painted.clear()
    right = next(
        button
        for button in _controls(playing, ft.OutlinedButton)
        if _texts(button) == ["useState"]
    )
    asyncio.run(right.on_click(None))  # type: ignore[arg-type]
    assert painted == [playing]
    assert host.toasts == ["+40 XP"]
    assert "useState keeps a value across renders." in _texts(playing)
    assert right.disabled is True

    painted.clear()
    asyncio.run(right.on_click(None))  # type: ignore[arg-type]
    assert painted == []


def test_a_lesson_draws_code_apart_from_the_sentence() -> None:
    session = _session()
    assert session.world is not None
    zone = session.world.zones[0]
    quest = zone.questlines[0]
    quest.dialogs[1] = TeachingDialog(
        id="dialog-how",
        npc_name="Ada",
        familiarity_anchor="Like a variable that must be declared up front.",
        paragraphs=[
            "Call the hook at the top of the component.",
            DialogBlock(language="tsx", text="const [n, setN] = useState(0);"),
        ],
    )
    host: Host = _Host(session)  # type: ignore[assignment]

    quest_texts = _texts(QuestlineScreen(host, zone.id, quest.id).build())
    assert "Call the hook at the top of the component." in quest_texts
    assert "const [n, setN] = useState(0);" not in quest_texts

    session.accept_quest(quest.id)
    reading = DialogScreen(host, zone.id, quest.id, 1).build()
    texts = _texts(reading)
    assert "const [n, setN] = useState(0);" in texts
    assert "tsx" in texts
    code = [
        item
        for item in _controls(reading, ft.Text)
        if getattr(item, "value", None) == "const [n, setN] = useState(0);"
    ]
    prose = [
        item
        for item in _controls(reading, ft.Text)
        if getattr(item, "value", None) == "Call the hook at the top of the component."
    ]
    assert len(code) == 1
    assert code[0].font_family == MONO
    assert code[0].no_wrap is True
    assert prose[0].font_family != MONO
    sample = next(
        row
        for row in _controls(reading, ft.Row)
        if code[0] in (getattr(row, "controls", None) or [])
    )
    assert sample.scroll == ft.ScrollMode.AUTO


def _written_quest(quest_id: str, title: str) -> Questline:
    return Questline(
        id=quest_id,
        title=title,
        summary="One idea.",
        speakers=["Mira"],
        dialogs=[
            TeachingDialog(
                id=f"{quest_id}-a", npc_name="Mira", paragraphs=["First."]
            ),
            TeachingDialog(
                id=f"{quest_id}-b", npc_name="Mira", paragraphs=["Second."]
            ),
        ],
        miniboss=Miniboss(
            id=f"{quest_id}-boss",
            name="Warden",
            intro="Show it.",
            games=[
                MultipleChoiceGame(
                    id=f"{quest_id}-game",
                    prompt="Pick.",
                    choices=[
                        Choice(id=f"{quest_id}-yes", text="Yes"),
                        Choice(id=f"{quest_id}-no", text="No"),
                    ],
                    correct_choice_id=f"{quest_id}-yes",
                    explanation="Yes.",
                )
            ],
        ),
    )


def _road_session() -> Session:
    """Four zones. Hooks and State are cleared. Effects is the one to replace."""

    skills = ["Hooks", "Effects", "State", "Routing"]
    places = ["Ashledger", "Old Fen", "Cinder", "Last Gate"]
    zones: list[Zone] = []
    for index, (skill, place) in enumerate(zip(skills, places, strict=True)):
        quest_id = f"quest-{skill.casefold()}"
        if skill == "Routing":
            quests = [
                Questline(
                    id=quest_id,
                    title="Routes",
                    summary="One idea.",
                    speakers=["Mira"],
                )
            ]
        else:
            quests = [_written_quest(quest_id, f"Learn {skill}")]
        zones.append(
            Zone(
                id=f"zone-{index}",
                name=place,
                skill=skill,
                description=f"Learn {skill}.",
                min_level=1,
                max_level=9,
                people=["Mira", "Calder"],
                questlines=quests,
            )
        )
    return Session(
        profile=PlayerProfile(
            skills=["Python"],
            domain="frontend web",
            experience="three years",
            goal="learn React",
            gaps=[SkillGap(name=skill) for skill in skills],
        ),
        progress=Progress(
            xp=200,
            completed_questline_ids=["quest-hooks", "quest-state"],
            completed_dialog_ids=[
                "quest-hooks-a",
                "quest-hooks-b",
                "quest-state-a",
                "quest-state-b",
                "quest-effects-a",
            ],
            completed_miniboss_ids=[
                "quest-hooks-boss",
                "quest-state-boss",
                "quest-effects-boss",
            ],
            accepted_questline_ids=["quest-effects", "quest-routing"],
        ),
        world=World(title="The road", zones=zones),
    )


def _renamed(zone: Zone, skill: str) -> Zone:
    return zone.model_copy(
        update={
            "name": "Context Fen",
            "description": "A quieter marsh.",
            "skill": skill,
            "skills": [skill],
            "questlines": [
                Questline(
                    id=f"{zone.id}-context",
                    title="Hold the context",
                    summary="One idea.",
                    speakers=["Mira"],
                )
            ],
        }
    )


def test_a_cleared_skill_cannot_be_removed() -> None:
    session = _road_session()
    host: Host = _Host(session)  # type: ignore[assignment]
    assert "Change the road" in _texts(QuestsScreen(host).build())
    assert "Change the road" not in _texts(StartScreen(host).build())

    screen = RoadScreen(host)
    editor = screen.editor
    assert [gap.name for gap in editor.gaps] == [
        "Hooks",
        "Effects",
        "State",
        "Routing",
    ]
    assert editor.remove(0) is False
    assert editor.replace(0, "Context") == "That skill stays."
    editor.move(0, 1)
    editor.move(1, -1)
    assert [gap.name for gap in editor.gaps] == [
        "Hooks",
        "Effects",
        "State",
        "Routing",
    ]
    locked = editor._row(0, editor.gaps[0])
    assert "Remove" not in _texts(locked)
    assert "Replace" not in _texts(locked)
    assert "This skill stays." in _texts(locked)
    assert editor.remove(1) is False
    assert editor.replace(1, "Context") is None
    assert [gap.name for gap in editor.gaps] == [
        "Hooks",
        "Context",
        "State",
        "Routing",
    ]
    assert [gap.name for gap in session.profile.gaps] == [
        "Hooks",
        "Effects",
        "State",
        "Routing",
    ]


def test_confirming_one_replacement_leaves_the_other_zones_and_the_xp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _road_session()
    assert session.world is not None
    host: Host = _Host(session)  # type: ignore[assignment]
    gone: list[str] = []

    async def go(route: str) -> None:
        gone.append(route)

    host.go = go  # type: ignore[method-assign]
    calls: list[tuple[str, str, tuple[str, ...]]] = []

    async def rename(profile: PlayerProfile, zone: Zone, skill: str) -> Zone:
        calls.append((zone.id, skill, tuple(zone.people)))
        return _renamed(zone, skill)

    monkeypatch.setattr("ui.road.rename_zone", rename)
    screen = RoadScreen(host)
    assert screen.editor.replace(1, "Context") is None
    kept = [
        session.world.zones[index].model_dump()
        for index in (0, 2, 3)
    ]
    sheet = road_sheet(session, screen.editor.gaps)
    assert sheet == (
        "Hooks and State stay. They are already done.",
        "Effects is leaving. Its quests leave the log.",
        "The XP you already earned stays.",
        "Next: Context",
    )
    asyncio.run(screen.review())
    assert sheet[3] in _texts(screen.build())
    asyncio.run(screen.confirm())

    assert calls == [("zone-1", "Context", ("Mira", "Calder"))]
    assert gone == [host.play("/quests")]
    assert host.abandoned == 1
    assert host.considered == 0
    assert session.progress.xp == 200
    assert session.progress.level == 3
    assert [gap.name for gap in session.profile.gaps] == [
        "Hooks",
        "Context",
        "State",
        "Routing",
    ]
    assert [session.world.zones[index].model_dump() for index in (0, 2, 3)] == kept
    replaced = session.world.zones[1]
    assert replaced.skill == "Context"
    assert replaced.name == "Context Fen"
    assert replaced.people == ["Mira", "Calder"]
    assert replaced.id == "zone-1"
    assert [quest.written() for quest in replaced.questlines] == [False]
    assert "quest-effects" not in {quest.id for quest in replaced.questlines}
    assert session.progress.completed_questline_ids == ["quest-hooks", "quest-state"]
    assert session.progress.accepted_questline_ids == ["quest-routing"]
    assert "quest-effects-a" not in session.progress.completed_dialog_ids
    assert "quest-hooks-a" in session.progress.completed_dialog_ids
    assert "quest-effects-boss" not in session.progress.completed_miniboss_ids
    assert "quest-state-boss" in session.progress.completed_miniboss_ids
    assert session.closed_reason("zone-2") is None
    assert "Next: Context" in _texts(QuestsScreen(host).build())


def test_a_failed_road_call_leaves_the_old_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _road_session()
    assert session.world is not None
    host: Host = _Host(session)  # type: ignore[assignment]
    gone: list[str] = []

    async def go(route: str) -> None:
        gone.append(route)

    host.go = go  # type: ignore[method-assign]

    async def rename(profile: PlayerProfile, zone: Zone, skill: str) -> Zone:
        raise GenerationError("Grok did not answer.")

    monkeypatch.setattr("ui.road.rename_zone", rename)
    before = session.world.model_dump()
    gaps = [gap.name for gap in session.profile.gaps]
    screen = RoadScreen(host)
    assert screen.editor.replace(1, "Context") is None
    asyncio.run(screen.review())
    asyncio.run(screen.confirm())

    assert session.world.model_dump() == before
    assert [gap.name for gap in session.profile.gaps] == gaps
    assert session.progress.xp == 200
    assert session.progress.completed_questline_ids == ["quest-hooks", "quest-state"]
    assert "quest-effects" in session.progress.accepted_questline_ids
    assert screen.error == "Grok did not answer."
    assert "Grok did not answer." in _texts(screen.build())
    assert gone == []
    assert host.abandoned == 0
    assert host.considered == 0


def test_a_refused_road_save_puts_the_old_zone_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _road_session()
    assert session.world is not None
    host: Host = _Host(session)  # type: ignore[assignment]
    host.saved = False

    async def rename(profile: PlayerProfile, zone: Zone, skill: str) -> Zone:
        return _renamed(zone, skill)

    monkeypatch.setattr("ui.road.rename_zone", rename)
    before = session.world.model_dump()
    screen = RoadScreen(host)
    assert screen.editor.replace(1, "Context") is None
    asyncio.run(screen.review())
    asyncio.run(screen.confirm())

    assert session.world.model_dump() == before
    assert [gap.name for gap in session.profile.gaps] == [
        "Hooks",
        "Effects",
        "State",
        "Routing",
    ]
    assert session.progress.xp == 200
    assert session.progress.completed_dialog_ids == [
        "quest-hooks-a",
        "quest-hooks-b",
        "quest-state-a",
        "quest-state-b",
        "quest-effects-a",
    ]
    assert screen.error is not None
    assert "did not save" in screen.error
    assert host.abandoned == 1
    assert host.considered == 1


def test_cancel_writes_nothing() -> None:
    session = _road_session()
    assert session.world is not None
    host: Host = _Host(session)  # type: ignore[assignment]
    gone: list[str] = []
    saves = 0

    async def go(route: str) -> None:
        gone.append(route)

    async def save() -> bool:
        nonlocal saves
        saves += 1
        return True

    host.go = go  # type: ignore[method-assign]
    host.save_session = save  # type: ignore[method-assign]
    before = session.world.model_dump()
    screen = RoadScreen(host)
    assert screen.editor.replace(1, "Context") is None
    asyncio.run(screen.review())
    assert "Effects is leaving. Its quests leave the log." in _texts(screen.build())
    asyncio.run(screen.cancel())

    assert saves == 0
    assert host.abandoned == 0
    assert session.world.model_dump() == before
    assert [gap.name for gap in session.profile.gaps] == [
        "Hooks",
        "Effects",
        "State",
        "Routing",
    ]
    assert session.progress.xp == 200
    assert gone == [host.play("/quests")]


def test_a_new_group_opens_another_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(
        id="zone-python",
        name="The marsh",
        skill="FastAPI",
        skills=["FastAPI", "Django"],
        description="APIs.",
        min_level=1,
        max_level=2,
        people=["Mira", "Calder"],
        questlines=[
            Questline(
                id="quest-api",
                title="Routes",
                summary="One idea.",
                speakers=["Mira"],
            )
        ],
    )
    session = Session(
        profile=PlayerProfile(
            skills=["Python"],
            domain="web",
            experience="three years",
            goal="ship APIs",
            gaps=[SkillGap(name="FastAPI"), SkillGap(name="Django")],
        ),
        world=World(title="The road", zones=[zone]),
    )
    host: Host = _Host(session)  # type: ignore[assignment]
    calls: list[list[str]] = []

    async def name(
        profile: PlayerProfile,
        skills: list[str],
        *,
        zone_id: str,
        people: list[str],
        min_level: int,
        max_level: int,
    ) -> Zone:
        calls.append(skills)
        return Zone(
            id=zone_id,
            name="Script Fen",
            skill=skills[0],
            skills=list(skills),
            description="A new place.",
            min_level=min_level,
            max_level=max_level,
            people=list(people),
            questlines=[
                Questline(
                    id=f"{zone_id}-hooks",
                    title="Hooks",
                    summary="One idea.",
                    speakers=[people[0]],
                )
            ],
        )

    monkeypatch.setattr("ui.road.name_zone", name)
    screen = RoadScreen(host)
    assert screen.editor.add("React.js") is None
    asyncio.run(screen.review())
    asyncio.run(screen.confirm())

    assert calls == [["React.js"]]
    assert session.world is not None
    assert [list(zone.skills) for zone in session.world.zones] == [
        ["FastAPI", "Django"],
        ["React.js"],
    ]
    assert session.world.zones[0].name == "The marsh"
    assert session.world.zones[0].id == "zone-python"


def test_a_finished_group_does_not_take_another_skill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    zone = Zone(
        id="zone-python",
        name="The marsh",
        skill="FastAPI",
        skills=["FastAPI", "Django"],
        description="APIs.",
        min_level=1,
        max_level=9,
        people=["Mira"],
        questlines=[_written_quest("quest-api", "Routes")],
    )
    session = Session(
        profile=PlayerProfile(
            skills=["Python"],
            domain="web",
            experience="three years",
            goal="ship APIs",
            gaps=[SkillGap(name="FastAPI"), SkillGap(name="Django")],
        ),
        progress=Progress(completed_questline_ids=["quest-api"]),
        world=World(title="The road", zones=[zone]),
    )
    host: Host = _Host(session)  # type: ignore[assignment]

    async def name(*_args: object, **_kwargs: object) -> Zone:
        raise AssertionError("a finished zone must not open a call")

    monkeypatch.setattr("ui.road.name_zone", name)
    screen = RoadScreen(host)
    assert screen.editor.add("Flask") is None
    asyncio.run(screen.review())
    asyncio.run(screen.confirm())

    assert screen.error == "A finished zone has to stay."
    assert session.world is not None
    assert [list(item.skills) for item in session.world.zones] == [
        ["FastAPI", "Django"]
    ]
