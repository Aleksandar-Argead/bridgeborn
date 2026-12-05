from models import PlayerProfile, Session
from tests.test_models import _session
from ui.dialog import DialogScreen
from ui.host import Host
from ui.miniboss import MinibossScreen
from ui.questline import QuestlineScreen
from ui.start import StartScreen
from ui.zones import ZoneScreen, ZonesScreen


class _Host:
    def __init__(self, session: Session | None = None) -> None:
        self.session = session
        self.toasts: list[str] = []

    async def go(self, route: str) -> None:
        return None

    def refresh(self) -> None:
        return None

    def toast(self, message: str) -> None:
        self.toasts.append(message)

    async def save_session(self) -> bool:
        return True

    def confirm_clear(self) -> None:
        return None

    async def clear_session(self) -> None:
        return None


def test_screens_build_without_a_page() -> None:
    session = _session()
    host: Host = _Host(session)  # type: ignore[assignment]
    questline = session.world.zones[0].questlines[0]  # type: ignore[union-attr]
    assert StartScreen(_Host()).build() is not None  # type: ignore[arg-type]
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
