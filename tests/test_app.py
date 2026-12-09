import asyncio

import flet as ft

from main import PHONE_WIDTH, Bridgeborn, app_view
from models import DIALOG_XP, MINIBOSS_XP, KnownSkill, Questline, Zone
from state import SessionStore
from tests.test_models import _session
from tests.test_state import MemoryPreferences
from ui.characters import CharactersScreen
from ui.dialog import DialogScreen
from ui.forge import ForgeScreen
from ui.lobby import LobbyScreen
from ui.miniboss import MinibossScreen
from ui.npc import NpcScreen
from ui.onboarding import CharacterScreen, GoalScreen, LackScreen, StackScreen
from ui.questline import QuestlineScreen
from ui.quests import QuestsScreen
from ui.road import RoadScreen
from ui.start import StartScreen
from ui.theme import SURFACE
from ui.zones import ZoneScreen, ZonesScreen


class FakePage:
    def __init__(self, width: int) -> None:
        self.width = width
        self.route = "/"
        self.views: list[ft.View] = []
        self.dialogs: list[object] = []
        self.on_route_change = None
        self.on_view_pop = None

    def update(self) -> None:
        return None

    def show_dialog(self, dialog: object) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> object | None:
        if not self.dialogs:
            return None
        return self.dialogs.pop()

    def navigate(self, route: str, **kwargs: object) -> None:
        self.route = route
        if self.on_route_change is not None:
            self.on_route_change(None)

    async def push_route(self, route: str, **kwargs: object) -> None:
        self.navigate(route)


def _app(
    width: int = 900, preferences: MemoryPreferences | None = None
) -> tuple[Bridgeborn, MemoryPreferences]:
    store_preferences = preferences or MemoryPreferences()
    store = SessionStore(store_preferences)  # type: ignore[arg-type]
    app = Bridgeborn(FakePage(width), store)  # type: ignore[arg-type]
    return app, store_preferences


def test_new_player_profile_is_saved_and_restored() -> None:
    app, preferences = _app()

    asyncio.run(app.start())
    assert app.session is None
    assert isinstance(app.screen, LobbyScreen)
    assert app.frame.width == PHONE_WIDTH

    asyncio.run(app.screen.enter())
    assert isinstance(app.screen, StackScreen)
    message = asyncio.run(
        app.screen.save_profile("Ada", " Go, Rust ", " services ", " learn Flet ")
    )
    assert message is None
    assert app.session is not None
    assert app.session.profile.skill_names() == ["Go", "Rust"]
    assert app.roster.active() is not None
    assert app.roster.active().name == "Ada"  # type: ignore[union-attr]
    assert isinstance(app.screen, ForgeScreen)

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert isinstance(restored.screen, LobbyScreen)
    asyncio.run(restored.screen.enter())
    assert isinstance(restored.screen, CharactersScreen)
    assert len(restored.roster.characters) == 1
    asyncio.run(restored.go(f"/characters/{restored.roster.characters[0].id}"))
    assert restored.session is not None
    assert restored.session.profile.goal == "learn Flet"
    assert restored.level_text.value == "Lv 1"
    assert isinstance(restored.screen, ForgeScreen)


def test_a_new_character_saves_levels_a_custom_skill_and_experience() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    assert isinstance(app.screen, LobbyScreen)
    asyncio.run(app.screen.enter())
    app.draft.skills = [
        KnownSkill(name="Python", level="strong"),
        KnownSkill(name="Flet", level="learning"),
    ]
    app.draft.domain = "web APIs"
    app.draft.experience = "three years"
    app.draft.goal = "a project: billing"
    app.draft.name = "Ada"
    asyncio.run(CharacterScreen(app)._next())

    assert app.draft.error is None
    assert app.session is not None
    profile = app.session.profile
    assert profile.skill_names() == ["Python", "Flet"]
    assert profile.skills[0].skill_id == 75
    assert profile.skills[0].level == "strong"
    assert profile.skills[1].skill_id is None
    assert profile.skills[1].level == "learning"
    assert profile.experience == "three years"
    assert profile.goal == "a project: billing"
    assert profile.gaps == []

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert isinstance(restored.screen, LobbyScreen)
    asyncio.run(restored.screen.enter())
    character_id = restored.roster.characters[0].id
    asyncio.run(restored.go(f"/characters/{character_id}/profile"))
    assert isinstance(restored.screen, StartScreen)
    assert restored.session is not None
    saved = restored.session.profile
    assert saved.skills[0].level == "strong"
    assert saved.skills[1].name == "Flet"
    assert saved.skills[1].level == "learning"
    assert saved.experience == "three years"
    message = asyncio.run(restored.screen.save_profile("Ada the second"))
    assert message is None
    assert restored.roster.active() is not None
    assert restored.roster.active().name == "Ada the second"  # type: ignore[union-attr]
    assert restored.session.profile.skills[0].level == "strong"
    assert restored.session.profile.experience == "three years"
    assert restored.session.profile.gaps == []


def test_the_goal_opens_the_lack() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    asyncio.run(app.go("/onboarding"))
    app.draft.goal = "ship APIs"
    asyncio.run(GoalScreen(app)._next())
    assert isinstance(app.screen, LackScreen)
    assert app.path() == "/onboarding/lack"


def _back_button(control: ft.Control) -> ft.OutlinedButton:
    found: list[ft.OutlinedButton] = []

    def walk(node: object) -> None:
        if isinstance(node, ft.OutlinedButton) and "Back" in _button_texts(node):
            found.append(node)
        content = getattr(node, "content", None)
        if content is not None and content is not node:
            walk(content)
        for child in getattr(node, "controls", None) or []:
            walk(child)

    walk(control)
    assert len(found) == 1
    return found[0]


def _button_texts(control: object) -> list[str]:
    found: list[str] = []
    value = getattr(control, "value", None)
    if isinstance(value, str):
        found.append(value)
    content = getattr(control, "content", None)
    if content is not None and content is not control:
        found.extend(_button_texts(content))
    for child in getattr(control, "controls", None) or []:
        found.extend(_button_texts(child))
    return found


def test_skills_back_returns_to_the_character_list() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    assert isinstance(app.screen, LobbyScreen)
    asyncio.run(app.screen.enter())
    assert isinstance(app.screen, StackScreen)
    assert _back_button(app.screen.build()).disabled is True
    assert [view.route for view in app.page.views] == ["/", "/onboarding"]

    asyncio.run(app.screen.save_profile("Ada", "Go", "services", "learn Rust"))
    asyncio.run(app.go("/characters"))
    assert isinstance(app.screen, CharactersScreen)
    asyncio.run(app.screen.open_new())

    assert isinstance(app.screen, StackScreen)
    assert app.path() == "/onboarding"
    assert [view.route for view in app.page.views] == [
        "/",
        "/characters",
        "/onboarding",
    ]
    assert _back_button(app.screen.build()).disabled is False
    asyncio.run(app.screen._back())
    assert isinstance(app.screen, CharactersScreen)
    assert app.path() == "/characters"


def test_two_characters_keep_separate_worlds() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    assert isinstance(app.screen, LobbyScreen)
    asyncio.run(app.screen.enter())
    assert isinstance(app.screen, StackScreen)
    asyncio.run(app.screen.save_profile("Ada", "Go", "services", "learn Rust"))
    app.session.world = _session().world  # type: ignore[union-attr]
    asyncio.run(app.save_session())
    ada = app.roster.active().id  # type: ignore[union-attr]

    asyncio.run(app.go("/characters/new"))
    assert isinstance(app.screen, StackScreen)
    asyncio.run(app.screen.save_profile("Bea", "PHP", "Laravel", "learn Flet"))
    assert app.session is not None
    assert app.session.world is None
    assert app.roster.active() is not None
    assert app.roster.active().name == "Bea"  # type: ignore[union-attr]

    asyncio.run(app.go(f"/characters/{ada}"))
    assert app.session is not None
    assert app.session.world is not None
    assert app.session.world.title == _session().world.title  # type: ignore[union-attr]

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert isinstance(restored.screen, LobbyScreen)
    asyncio.run(restored.screen.enter())
    assert {character.name for character in restored.roster.characters} == {
        "Ada",
        "Bea",
    }
    asyncio.run(restored.go(f"/characters/{ada}"))
    assert restored.session is not None
    assert restored.session.world is not None


def test_a_refresh_on_a_character_route_does_not_drop_them() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    assert isinstance(app.screen, LobbyScreen)
    asyncio.run(app.screen.enter())
    asyncio.run(app.screen.save_profile("Ada", "Go", "services", "learn Rust"))
    character_id = app.roster.characters[0].id
    app.page.route = f"/characters/{character_id}/zone/missing"

    restored, _ = _app(preferences=preferences)
    restored.page.route = f"/characters/{character_id}"
    asyncio.run(restored.start())
    assert isinstance(restored.screen, LobbyScreen)
    assert restored.roster.characters == []

    asyncio.run(restored.screen.enter())

    assert restored.page.route == f"/characters/{character_id}"
    assert restored.roster.active() is not None
    assert restored.roster.active().name == "Ada"
    assert not any(
        getattr(dialog, "content", None) == "That character is not on this device."
        for dialog in restored.page.dialogs
    )


def test_hero_settings_save_keeps_the_world() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]
    asyncio.run(app.go(f"/characters/{character_id}/profile"))

    assert isinstance(app.screen, StartScreen)
    assert app.page.views[-1].appbar is None
    assert [view.route for view in app.page.views] == [
        "/",
        "/characters",
        f"/characters/{character_id}",
        f"/characters/{character_id}/profile",
    ]
    message = asyncio.run(app.screen.save_profile("Ada"))
    assert message is None
    assert app.page.route == f"/characters/{character_id}/profile"
    assert app.roster.active() is not None
    assert app.roster.active().name == "Ada"  # type: ignore[union-attr]
    assert app.session is not None
    assert app.session.profile.skill_names() == ["TypeScript"]
    assert app.session.profile.skills[0].level == "working"
    assert app.session.profile.experience == "Not recorded"
    assert app.session.profile.domain == "frontend web"
    assert app.session.profile.goal == "learn React"
    assert app.session.world is not None


def test_narrow_viewport_is_not_locked_to_the_phone_width() -> None:
    app, _ = _app(width=390)
    asyncio.run(app.start())
    assert app.frame.width is None


def test_generate_without_a_key_stays_on_the_zones_screen(
    monkeypatch,
) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    app, _ = _app()
    asyncio.run(app.start())
    assert isinstance(app.screen, LobbyScreen)
    asyncio.run(app.screen.enter())
    assert isinstance(app.screen, StackScreen)
    asyncio.run(app.screen.save_profile("Ada", "Go", "services", "learn Rust"))
    assert isinstance(app.screen, ForgeScreen)

    asyncio.run(app.screen.generate())

    assert isinstance(app.screen, ForgeScreen)
    assert app.session is not None
    assert app.session.world is None
    assert app.screen.error is not None
    assert "XAI_API_KEY" in app.screen.error
    assert app.screen.generating is False
    assert app.screen.done == -1


def test_leaving_the_forge_screen_stops_its_tips() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    screen = ForgeScreen(app)  # type: ignore[arg-type]
    stopped: list[bool] = []
    screen.stop = lambda: stopped.append(True)  # type: ignore[method-assign]
    app.screen = screen
    asyncio.run(app.go("/"))
    assert stopped == [True]


def test_questline_loop_grants_xp_once_and_reloads() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]
    asyncio.run(app.go(f"/characters/{character_id}"))
    assert isinstance(app.screen, ZonesScreen)

    asyncio.run(app.screen.open_zone("zone-state"))
    assert isinstance(app.screen, ZoneScreen)
    assert app.page.views[-1].appbar is None
    assert [view.route for view in app.page.views] == [
        "/",
        "/characters",
        f"/characters/{character_id}",
        f"/characters/{character_id}/zone/zone-state",
    ]
    asyncio.run(app.screen.open_npc("Nobody"))
    assert app.page.dialogs[-1].content == "That person is not in this zone."  # type: ignore[attr-defined]
    assert isinstance(app.screen, ZoneScreen)

    asyncio.run(app.screen.open_npc("Ada"))
    assert isinstance(app.screen, NpcScreen)
    asyncio.run(app.screen.accept_quest("quest-state"))
    asyncio.run(app.screen.open_quest("quest-state"))
    assert isinstance(app.screen, QuestlineScreen)
    assert app.page.views[-1].appbar is None
    asyncio.run(app.screen.open_dialog(1))
    assert app.page.dialogs[-1].content == "Read the previous lesson first."  # type: ignore[attr-defined]
    assert isinstance(app.screen, QuestlineScreen)

    asyncio.run(app.screen.open_dialog(0))
    assert isinstance(app.screen, DialogScreen)
    lesson = app.page.views[-1]
    assert lesson.appbar is None
    assert lesson.scroll is None
    asyncio.run(app.screen.finish())
    assert isinstance(app.screen, QuestlineScreen)
    asyncio.run(app.screen.open_dialog(1))
    assert isinstance(app.screen, DialogScreen)
    asyncio.run(app.screen.finish())
    assert isinstance(app.screen, QuestlineScreen)
    asyncio.run(app.screen.open_miniboss())
    assert isinstance(app.screen, MinibossScreen)
    boss = app.page.views[-1]
    assert boss.appbar is None
    assert boss.scroll is None
    assert boss.bgcolor == SURFACE
    assert asyncio.run(app.screen.clear()) is True

    assert app.session is not None
    assert app.session.progress.xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert app.level_text.value == "Lv 1"

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert isinstance(restored.screen, LobbyScreen)
    asyncio.run(restored.screen.enter())
    assert restored.session is not None
    assert restored.session.progress.xp == app.session.progress.xp
    assert "quest-state" in restored.session.progress.completed_questline_ids


def test_npc_continue_opens_the_next_lesson() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]
    assert app.session is not None
    app.session.accept_quest("quest-state")
    app.session.complete_dialog("dialog-what")
    asyncio.run(app.save_session())

    asyncio.run(app.go(f"/characters/{character_id}/zone/zone-state/npc/Ada"))
    assert isinstance(app.screen, NpcScreen)
    asyncio.run(app.screen.continue_quest("quest-state"))
    assert isinstance(app.screen, DialogScreen)
    assert app.screen.index == 1


def test_embedded_phone_uses_the_native_view(monkeypatch) -> None:
    monkeypatch.setenv("FLET_PLATFORM", "ios")
    assert app_view() == ft.AppView.FLET_APP

    monkeypatch.setenv("FLET_PLATFORM", "android")
    assert app_view() == ft.AppView.FLET_APP


def test_quest_log_continues_open_work_and_refuses_a_shut_zone() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    assert app.session is not None and app.session.world is not None
    app.session.world.zones.append(
        Zone(
            id="zone-effects",
            name="Effects",
            description="Work after render.",
            min_level=1,
            max_level=4,
            questlines=[
                Questline(
                    id="quest-effect",
                    title="useEffect",
                    summary="Run after render.",
                )
            ],
        )
    )
    app.session.accept_quest("quest-state")
    app.session.complete_dialog("dialog-what")
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]

    asyncio.run(app.go(f"/characters/{character_id}"))
    assert isinstance(app.screen, ZonesScreen)
    asyncio.run(app.screen._quests())
    assert isinstance(app.screen, QuestsScreen)
    assert [view.route for view in app.page.views][-1] == (
        f"/characters/{character_id}/quests"
    )

    asyncio.run(app.screen.open_quest("quest-effect"))
    assert isinstance(app.screen, QuestsScreen)
    assert app.page.dialogs[-1].content == "Finish State to open Effects."  # type: ignore[attr-defined]

    asyncio.run(app.screen.open_quest("quest-state"))
    assert isinstance(app.screen, DialogScreen)
    assert app.screen.index == 1


def test_change_the_road_opens_from_the_quest_log() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]

    asyncio.run(app.go(f"/characters/{character_id}/quests"))
    assert isinstance(app.screen, QuestsScreen)
    asyncio.run(app.screen._open_road())
    assert isinstance(app.screen, RoadScreen)
    assert app.page.route == f"/characters/{character_id}/quests/road"


def test_view_pop_returns_to_the_parent_route() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    character_id = app.roster.active().id  # type: ignore[union-attr]
    asyncio.run(app.go(f"/characters/{character_id}"))
    assert isinstance(app.screen, ZonesScreen)

    asyncio.run(app.screen.open_zone("zone-state"))
    top = app.page.views[-1]
    asyncio.run(app.view_pop(type("Pop", (), {"view": top})()))

    assert app.page.route == f"/characters/{character_id}"
    assert isinstance(app.screen, ZonesScreen)
    assert [view.route for view in app.page.views] == [
        "/",
        "/characters",
        f"/characters/{character_id}",
    ]


def test_browser_is_the_view_when_nothing_is_hosting_the_app(monkeypatch) -> None:
    monkeypatch.delenv("FLET_PLATFORM", raising=False)
    monkeypatch.delenv("BRIDGEBORN_VIEW", raising=False)
    assert app_view() == ft.AppView.WEB_BROWSER
