"""Profile screen: skills, domain, and goal."""

import flet as ft
from pydantic import ValidationError

from models import PlayerProfile, Session, parse_skill_list
from ui.host import Host
from ui.widgets import bind, body, heading, notice, primary_button, screen, text_button


class StartScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.load_error = load_error

    def build(self) -> ft.Control:
        profile = self.host.session.profile if self.host.session else None
        skills = ft.TextField(
            label="Skills you have",
            hint_text="TypeScript, React",
            value=", ".join(profile.skills) if profile else "",
            text_size=16,
        )
        domain = ft.TextField(
            label="Domain you know",
            hint_text="Frontend web",
            value=profile.domain if profile else "",
            text_size=16,
        )
        goal = ft.TextField(
            label="Goal",
            hint_text="Learn enough Rust to ship a small service",
            value=profile.goal if profile else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
            text_size=16,
        )
        error_text = notice(self.load_error or "")
        error_text.visible = bool(self.load_error)

        async def save(_: ft.ControlEvent) -> None:
            message = await self.save_profile(skills.value, domain.value, goal.value)
            error_text.value = message or ""
            error_text.visible = bool(message)

        controls: list[ft.Control] = [
            heading("Bridgeborn"),
            body("A zone, a conversation, a miniboss. Then the next level."),
        ]
        if profile is not None:
            controls.append(
                body("Saving updates your profile. The world stays.", muted=True)
            )
        controls.extend([skills, domain, goal, error_text])
        controls.append(
            primary_button("Save profile" if profile else "Enter the world", save)
        )
        if self.host.session is not None:
            controls.append(text_button("Back to zones", bind(self._back)))
        if self.load_error:
            controls.append(
                text_button(
                    "Clear the unreadable session", bind(self.host.clear_session)
                )
            )
        return screen(*controls)

    async def save_profile(self, skills_raw: str, domain: str, goal: str) -> str | None:
        skills = parse_skill_list(skills_raw)
        domain = domain.strip()
        goal = goal.strip()
        if not skills or not domain or not goal:
            return "Enter at least one skill, the domain you know, and a goal."
        try:
            profile = PlayerProfile(skills=skills, domain=domain, goal=goal)
        except ValidationError:
            return "That profile is missing something. Check the three fields."
        if self.host.session is None:
            self.host.session = Session(profile=profile)
        else:
            self.host.session.profile = profile
        if not await self.host.save_session():
            return "This device did not save the session."
        self.load_error = None
        await self._back()
        return None

    async def _back(self) -> None:
        await self.host.go("/")
