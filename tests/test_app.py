import asyncio

import flet as ft

from main import PHONE_WIDTH, Bridgeborn, app_view
from models import DIALOG_XP, MINIBOSS_XP
from state import SessionStore
from tests.test_models import _session
from tests.test_state import MemoryPreferences
from ui.dialog import DialogScreen
from ui.miniboss import MinibossScreen
from ui.questline import QuestlineScreen
from ui.start import StartScreen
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
    assert isinstance(app.screen, StartScreen)
    assert app.frame.width == PHONE_WIDTH

    message = asyncio.run(
        app.screen.save_profile(" Go, Rust ", " services ", " learn Flet ")
    )
    assert message is None
    assert app.session is not None
    assert app.session.profile.skills == ["Go", "Rust"]
    assert isinstance(app.screen, ZonesScreen)

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert restored.session is not None
    assert restored.session.profile.goal == "learn Flet"
    assert restored.level_text.value == "Lv 1"
    assert isinstance(restored.screen, ZonesScreen)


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
    assert isinstance(app.screen, StartScreen)
    asyncio.run(app.screen.save_profile("Go", "services", "learn Rust"))
    assert isinstance(app.screen, ZonesScreen)

    asyncio.run(app.screen.generate())

    assert isinstance(app.screen, ZonesScreen)
    assert app.session is not None
    assert app.session.world is None
    assert app.screen.error is not None
    assert "XAI_API_KEY" in app.screen.error
    assert app.screen.generating is False


def test_questline_loop_grants_xp_once_and_reloads() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    app.route_change()
    assert isinstance(app.screen, ZonesScreen)

    asyncio.run(app.screen.open_zone("zone-state"))
    assert isinstance(app.screen, ZoneScreen)
    assert [view.route for view in app.page.views] == ["/", "/zone/zone-state"]
    asyncio.run(app.screen.open_questline("quest-state"))
    assert isinstance(app.screen, QuestlineScreen)
    asyncio.run(app.screen.open_dialog(1))
    assert app.page.dialogs[-1].content == "Read the previous lesson first."  # type: ignore[attr-defined]
    assert isinstance(app.screen, QuestlineScreen)

    asyncio.run(app.screen.open_dialog(0))
    assert isinstance(app.screen, DialogScreen)
    asyncio.run(app.screen.finish())
    assert isinstance(app.screen, QuestlineScreen)
    asyncio.run(app.screen.open_dialog(1))
    assert isinstance(app.screen, DialogScreen)
    asyncio.run(app.screen.finish())
    assert isinstance(app.screen, QuestlineScreen)
    asyncio.run(app.screen.open_miniboss())
    assert isinstance(app.screen, MinibossScreen)
    assert asyncio.run(app.screen.clear()) is True

    assert app.session is not None
    assert app.session.progress.xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert app.level_text.value == "Lv 1"

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert restored.session is not None
    assert restored.session.progress.xp == app.session.progress.xp
    assert "quest-state" in restored.session.progress.completed_questline_ids


def test_embedded_phone_uses_the_native_view(monkeypatch) -> None:
    monkeypatch.setenv("FLET_PLATFORM", "ios")
    assert app_view() == ft.AppView.FLET_APP

    monkeypatch.setenv("FLET_PLATFORM", "android")
    assert app_view() == ft.AppView.FLET_APP


def test_view_pop_returns_to_the_parent_route() -> None:
    app, _ = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app.save_session())
    app.route_change()
    assert isinstance(app.screen, ZonesScreen)

    asyncio.run(app.screen.open_zone("zone-state"))
    top = app.page.views[-1]
    asyncio.run(app.view_pop(type("Pop", (), {"view": top})()))

    assert app.page.route == "/"
    assert isinstance(app.screen, ZonesScreen)
    assert [view.route for view in app.page.views] == ["/"]


def test_browser_is_the_view_when_nothing_is_hosting_the_app(monkeypatch) -> None:
    monkeypatch.delenv("FLET_PLATFORM", raising=False)
    monkeypatch.delenv("BRIDGEBORN_VIEW", raising=False)
    assert app_view() == ft.AppView.WEB_BROWSER
