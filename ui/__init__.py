"""Flet screens for the Bridgeborn loop.

Each screen owns its controls and the actions that leave it. Leaving a screen
is a route change. The shell in `main.py` rebuilds `page.views` from `page.route`.
"""

from ui.characters import CharactersScreen
from ui.dialog import DialogScreen
from ui.lobby import LobbyScreen
from ui.miniboss import MinibossScreen
from ui.npc import NpcScreen
from ui.onboarding import (
    CharacterScreen,
    DomainScreen,
    GoalScreen,
    LackScreen,
    StackScreen,
)
from ui.questline import QuestlineScreen
from ui.quests import QuestsScreen
from ui.road import RoadScreen
from ui.start import StartScreen
from ui.zones import ZoneScreen, ZonesScreen

__all__ = [
    "CharactersScreen",
    "DialogScreen",
    "LobbyScreen",
    "CharacterScreen",
    "DomainScreen",
    "GoalScreen",
    "LackScreen",
    "StackScreen",
    "MinibossScreen",
    "NpcScreen",
    "QuestlineScreen",
    "QuestsScreen",
    "RoadScreen",
    "StartScreen",
    "ZoneScreen",
    "ZonesScreen",
]
