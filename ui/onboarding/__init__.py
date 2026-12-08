"""The five onboarding screens, one file each."""

from ui.onboarding.character import CharacterScreen
from ui.onboarding.domain import DomainScreen
from ui.onboarding.goal import GoalScreen
from ui.onboarding.lack import GapEditor, LackScreen
from ui.onboarding.parts import CHARACTER, DOMAIN, GOAL, LACK, STACK
from ui.onboarding.stack import StackScreen

__all__ = [
    "CHARACTER",
    "DOMAIN",
    "GOAL",
    "LACK",
    "STACK",
    "CharacterScreen",
    "DomainScreen",
    "GapEditor",
    "GoalScreen",
    "LackScreen",
    "StackScreen",
]
