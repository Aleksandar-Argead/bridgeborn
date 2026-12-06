"""The four onboarding screens, one file each."""

from ui.onboarding.character import CharacterScreen
from ui.onboarding.domain import DomainScreen
from ui.onboarding.goal import GoalScreen
from ui.onboarding.parts import CHARACTER, DOMAIN, GOAL, STACK
from ui.onboarding.stack import StackScreen

__all__ = [
    "CHARACTER",
    "DOMAIN",
    "GOAL",
    "STACK",
    "CharacterScreen",
    "DomainScreen",
    "GoalScreen",
    "StackScreen",
]
