"""What a screen can ask the shell to do.

Screens own their controls and their actions. They do not own the page, the
saved roster, or the view stack. The roster is the source of truth: each
character holds their own world and progress, and a screen only reads the
character the current route opened.
"""

from dataclasses import dataclass, field
from typing import Protocol

import flet as ft

from models import KnownSkill, Questline, Roster, Session, SkillGap


@dataclass
class OnboardingDraft:
    """Answers collected across the five onboarding screens."""

    skills: list[KnownSkill] = field(default_factory=list)
    custom_skill: str = ""
    domain: str = ""
    experience: str = ""
    goal: str = ""
    gaps: list[SkillGap] = field(default_factory=list)
    gaps_for: str | None = None
    proposing: bool = False
    name: str = ""
    error: str | None = None

    def clear(self) -> None:
        self.skills = []
        self.custom_skill = ""
        self.domain = ""
        self.experience = ""
        self.goal = ""
        self.gaps = []
        self.gaps_for = None
        self.proposing = False
        self.name = ""
        self.error = None


class Screen(Protocol):
    def build(self) -> ft.Control:
        """Return the controls for this screen."""


class Host(Protocol):
    page: ft.Page
    roster: Roster
    session: Session | None
    draft: OnboardingDraft

    def play(self, suffix: str) -> str:
        """A route under the character this screen is playing, or onboarding if none."""

    def entry(self) -> str:
        """Where the lobby goes: onboarding, or the character list."""

    def path(self) -> str:
        """The route in the address bar, before it has been interpreted."""

    def roster_ready(self) -> bool:
        """Whether the save has been read. The lobby does that read."""

    async def load_roster(self) -> None:
        """Read the save into memory. Does not change the route."""

    async def go(self, route: str) -> None:
        """Push a route. The shell rebuilds the view stack from it."""

    def refresh(self) -> None:
        """Rebuild the screen that is already showing, without changing the route."""

    def toast(self, message: str) -> None:
        """Show a short message without leaving the screen."""

    async def save_session(self) -> bool:
        """Write the character list, and any world that changed.

        Return False when the store refuses.
        """

    def quest_is_writing(self, questline_id: str) -> bool:
        """Whether this quest's lessons are being written right now."""

    def quest_write_error(self, questline_id: str) -> str | None:
        """Why the last write of this quest failed, or None."""

    async def ensure_quest(self, questline_id: str) -> Questline:
        """Write this quest if it has no lessons yet.

        Join a preload that is already running instead of starting a second call.
        """

    def consider_preload(self) -> None:
        """Start any quest writes this character should have in flight."""

    async def abandon_quest_writes(self) -> None:
        """Stop this character's lesson writes so a regeneration can replace them."""

    def confirm_delete(self, character_id: str) -> None:
        """Ask before deleting one character. The others stay."""

    async def clear_session(self) -> None:
        """Drop the saved roster and return to the character list."""
