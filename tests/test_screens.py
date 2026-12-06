from models import PlayerProfile, Roster, Session
from tests.test_models import _session
from ui.dialog import DialogScreen
from ui.forge import ForgeScreen
from ui.host import Host, OnboardingDraft
from ui.miniboss import MinibossScreen
from ui.npc import NpcScreen
from ui.onboarding import CharacterScreen, DomainScreen, GoalScreen, StackScreen
from ui.questline import QuestlineScreen
from ui.start import StartScreen
from ui.zones import ZoneScreen, ZonesScreen


class _Host:
    def __init__(self, session: Session | None = None) -> None:
        self.roster = Roster()
        self.session = session
        if session is not None:
            character = self.roster.add(session.profile.skills[0], session.profile)
            character.session = session
        self.draft = OnboardingDraft()
        self.toasts: list[str] = []

    def play(self, suffix: str) -> str:
        character = self.roster.active()
        if character is None:
            return "/onboarding"
        return f"/characters/{character.id}{suffix}"

    def entry(self) -> str:
        if self.roster.characters:
            return "/characters"
        return "/onboarding"

    async def go(self, route: str) -> None:
        return None

    def refresh(self) -> None:
        return None

    def toast(self, message: str) -> None:
        self.toasts.append(message)

    async def save_session(self) -> bool:
        return True

    def confirm_delete(self, character_id: str) -> None:
        return None

    async def clear_session(self) -> None:
        return None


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
    session.complete_dialog("dialog-what")
    npc = NpcScreen(played, session.world.zones[0].id, "Ada")  # type: ignore[union-attr]
    npc.open_topics.add("dialog-what")
    assert npc.build() is not None
