import asyncio

from main import PHONE_WIDTH, Bridgeborn
from models import DIALOG_XP, MINIBOSS_XP
from state import SessionStore
from tests.test_models import _session
from tests.test_state import MemoryPreferences


class FakePage:
    def __init__(self, width: int) -> None:
        self.width = width
        self.dialogs: list[object] = []

    def add(self, control: object) -> None:
        self.added = control

    def update(self) -> None:
        return None

    def show_dialog(self, dialog: object) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self) -> object | None:
        if not self.dialogs:
            return None
        return self.dialogs.pop()


def _app(width: int = 900, preferences: MemoryPreferences | None = None) -> tuple[Bridgeborn, MemoryPreferences]:
    store_preferences = preferences or MemoryPreferences()
    store = SessionStore(store_preferences)  # type: ignore[arg-type]
    app = Bridgeborn(FakePage(width), store)  # type: ignore[arg-type]
    return app, store_preferences


def test_new_player_profile_is_saved_and_restored() -> None:
    app, preferences = _app()

    asyncio.run(app.start())
    assert app.session is None
    assert app.frame.width == PHONE_WIDTH

    message = asyncio.run(app.save_profile(" Go, Rust ", " services ", " learn Flet "))
    assert message is None
    assert app.session is not None
    assert app.session.profile.skills == ["Go", "Rust"]

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert restored.session is not None
    assert restored.session.profile.goal == "learn Flet"
    assert restored.level_text.value == "Lv 1"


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
    asyncio.run(app.save_profile("Go", "services", "learn Rust"))

    asyncio.run(app.generate())

    assert app.session is not None
    assert app.session.world is None
    assert app.error is not None
    assert "XAI_API_KEY" in app.error
    assert app._generating is False


def test_questline_loop_grants_xp_once_and_reloads() -> None:
    app, preferences = _app()
    asyncio.run(app.start())
    app.session = _session()
    asyncio.run(app._save())

    asyncio.run(app.open_zone("zone-state"))
    asyncio.run(app.open_questline("quest-state"))
    asyncio.run(app.open_dialog(1))
    assert app.page.dialogs[-1].content == "Read the previous lesson first."  # type: ignore[attr-defined]

    asyncio.run(app.open_dialog(0))
    asyncio.run(app.finish_dialog())
    asyncio.run(app.open_dialog(1))
    asyncio.run(app.finish_dialog())
    asyncio.run(app.open_miniboss())
    assert asyncio.run(app.clear_miniboss()) is True

    assert app.session is not None
    assert app.session.progress.xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert app.level_text.value == "Lv 1"

    restored, _ = _app(preferences=preferences)
    asyncio.run(restored.start())
    assert restored.session is not None
    assert restored.session.progress.xp == app.session.progress.xp
    assert "quest-state" in restored.session.progress.completed_questline_ids
