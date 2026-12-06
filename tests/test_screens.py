from models import PlayerProfile, Roster, Session
from tests.test_models import _session
from ui.dialog import build_dialog
from ui.miniboss import build_miniboss
from ui.questline import build_questline
from ui.start import build_start
from ui.world import build_world
from ui.zones import build_zone_detail, build_zones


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


def test_world_map_offers_entry_only_inside_the_level_band() -> None:
    session = _session()
    assert session.world is not None
    locked = session.world.zones[0].questlines[0].model_copy(deep=True)
    locked.id = "quest-locked"
    locked.dialogs[0].id = "dialog-locked-a"
    locked.dialogs[1].id = "dialog-locked-b"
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
        build_world(session, None, None, False, _noop, _open_zone, _noop, _noop, _noop)
    )
    assert "WORLD MAP" in texts
    assert "0 / 100 XP" in texts
    assert texts.count("Enter Zone") == 1
    assert "Requires Lv 5" in texts


def test_screens_build_without_a_page() -> None:
    session = _session()
    host: Host = _Host(session)  # type: ignore[assignment]
    questline = session.world.zones[0].questlines[0]  # type: ignore[union-attr]
    assert build_start(None, None, _save, None, None) is not None
    assert (
        build_zones(session, None, None, False, _noop, _open_zone, _noop, _noop)
        is not None
    )
    assert (
        build_world(session, None, None, False, _noop, _open_zone, _noop, _noop, _noop)
        is not None
    )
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
        build_world(empty, "Asking Grok…", None, True, _noop, _open_zone, _noop, _noop, _noop)
        is not None
    )
    assert (
        build_zone_detail(session, session.world.zones[0], _open_questline, _noop)  # type: ignore[union-attr]
        is not None
    )  # type: ignore[union-attr]
    assert (
        MinibossScreen(host, session.world.zones[0].id, questline.id).build()
        is not None
    )  # type: ignore[union-attr]
