import asyncio

import flet as ft
import pytest

from generator import GenerationError
from models import (
    DialogBlock,
    KnownSkill,
    PlayerProfile,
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
from ui.forge import ForgeScreen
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
from ui.start import StartScreen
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


def test_forge_screen_carries_the_chosen_skills() -> None:
    session = _session()
    session.profile.gaps = [
        SkillGap(name=name) for name in ("Hooks", "State", "Effects", "Routing")
    ]
    texts = _texts(ForgeScreen(_Host(session)).build())  # type: ignore[arg-type]
    assert "Carry the four skills: Hooks, State, Effects, Routing" in texts
    assert not any("concept" in text.casefold() for text in texts)
    assert "Name four zones and the quests in each" in texts
    assert "Seat the prewritten cast and map the world" in texts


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
    assert any("A road is four skills." in text for text in texts)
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
    assert _next_button(screen.build()).disabled is True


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


def test_lack_next_stays_blocked_until_four_and_saves_that_order() -> None:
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
    for count in (0, 1, 2, 3, 5, 6):
        host.draft.gaps = [SkillGap(name=f"Extra {index}") for index in range(count)]
        screen.editor.gaps = host.draft.gaps
        assert _next_button(screen.build()).disabled is True
        asyncio.run(screen._next())
        assert gone == []

    host.draft.gaps = []
    screen.editor.gaps = host.draft.gaps
    assert screen.editor.add("Flask") is None
    assert screen.editor.add("Django") is None
    assert screen.editor.add("Pandas") is None
    assert screen.editor.add("NumPy") is None
    assert screen.editor.add("Bridgeborn") is None
    assert "5. Bridgeborn" in _texts(screen.build())
    assert "+ FastAPI" in _texts(screen.build())
    assert _next_button(screen.build()).disabled is True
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
    assert "Begin" in texts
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
