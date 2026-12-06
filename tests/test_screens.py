from models import PlayerProfile, Session
from tests.test_models import _session
from ui.dialog import build_dialog
from ui.miniboss import build_miniboss
from ui.questline import build_questline
from ui.start import build_start
from ui.world import build_world
from ui.zones import build_zone_detail, build_zones


async def _noop() -> None:
    return None


async def _save(skills: str, domain: str, goal: str) -> str | None:
    return None


async def _open_zone(_: str) -> None:
    return None


async def _open_questline(_: str) -> None:
    return None


async def _open_dialog(_: int) -> None:
    return None


async def _cleared() -> bool:
    return True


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
    assert (
        build_zones(empty, "Asking Grok…", None, True, _noop, _open_zone, _noop, _noop)
        is not None
    )
    assert (
        build_world(empty, "Asking Grok…", None, True, _noop, _open_zone, _noop, _noop, _noop)
        is not None
    )
    assert (
        build_zone_detail(session, session.world.zones[0], _open_questline, _noop)  # type: ignore[union-attr]
        is not None
    )
    assert build_questline(questline, session.progress, _open_dialog, _noop, _noop) is not None
    assert (
        build_dialog(questline.dialogs[0], 0, 2, False, _noop, _noop) is not None
    )
    assert build_miniboss(questline.miniboss, False, _cleared, _noop) is not None
